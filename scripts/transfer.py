"""Offline categorizer evaluation. Accept an explicit crosswalk and in-memory text/category columns only."""

import re

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics import precision_recall_fscore_support
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import normalize as unit_length

from scripts.evaluate import baseline, scores, split
from spendsense import classify as c


def template(text):
    words = re.sub(r"\b\w*\d\w*\b", " ", c.normalize(text))
    return " ".join(words.split()) or "empty"


def groups(keys):
    """Join linked variants transitively, ignoring labels. Bound the similarity matrix size."""
    ids, unique = pd.factorize(keys, sort=True)
    parent = list(range(len(unique)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    features = unit_length(
        CountVectorizer(
            analyzer="char_wb", ngram_range=(3, 4), binary=True
        ).fit_transform(unique)
    )
    transpose = features.T.tocsr()
    for start in range(0, len(unique), 128):
        batch = (features[start : start + 128] @ transpose).tocoo()
        for i, j in zip(
            batch.row[batch.data >= 0.85], batch.col[batch.data >= 0.85], strict=True
        ):
            if start + i < j:
                parent[root(j)] = root(start + i)
    return np.array([root(i) for i in ids])


def prepare(data, mapping):
    if set(mapping.values()) - set(c.CATEGORIES[:-1]):
        raise ValueError(
            "Map only supported purchase classes. Omit unsupported labels."
        )
    rows = data[["text", "category"]].copy()
    if (
        rows.text.isna().any()
        or not rows.text.map(lambda t: isinstance(t, str) and bool(t.strip())).all()
    ):
        raise ValueError("Resolve missing narrations before scoring.")
    missing = (
        rows.loc[~rows.category.isin(mapping), "category"]
        .fillna("(missing)")
        .value_counts()
        .to_dict()
    )
    rows["category"] = rows.category.map(mapping)
    rows = rows.dropna().reset_index(drop=True)
    if rows.empty:
        raise ValueError("No mapped transactions.")
    rows["normalized"] = rows.text.map(c.normalize)
    rows["group"] = groups(rows.text.map(template))
    return rows, missing


def partition(rows):
    def divide(data, fraction, seed):
        splitter = GroupShuffleSplit(n_splits=1, test_size=fraction, random_state=seed)
        left, right = next(splitter.split(data, groups=data.group))
        return data.iloc[left].copy(), data.iloc[right].copy()

    dev, test = divide(rows, 0.2, 491703)
    train, val = divide(dev, 0.25, 591703)
    return train, val, test


def metrics(truth, predicted, weights=None):
    labels = sorted(set(truth))
    p, r, f, s = precision_recall_fscore_support(
        truth, predicted, labels=labels, sample_weight=weights, zero_division=0
    )
    result = {
        "macro_f1": float(f.mean()),
        "classes": {
            label: {
                "precision": float(p[i]),
                "recall": float(r[i]),
                "support": float(s[i]),
            }
            for i, label in enumerate(labels)
        },
    }
    if weights is None:
        result["confusion"] = (
            pd.crosstab(pd.Series(list(truth)), pd.Series(list(predicted)))
            .reindex(index=labels, columns=c.CATEGORIES, fill_value=0)
            .to_dict("index")
        )
    return result


def proposals(model, rows):
    return c.predict(model, rows.text.tolist()).category.to_numpy()


def audit(rows):
    """Cache predictions in memory so the frozen baseline needs no second pass."""
    rows["current"] = proposals(c.load_model(), rows)
    rows["keyword"] = rows.normalized.map(baseline)
    sizes = rows.groupby("group").group.transform("size")
    result = {
        "templates": rows.group.nunique(),
        "rows": len(rows),
        "repeated_rows": int((sizes > 1).sum()),
        "mixed_label_groups": int((rows.groupby("group").category.nunique() > 1).sum()),
    }
    for key in ("current", "keyword"):
        result[key] = metrics(rows.category, rows[key])
        result[key + "_template_weighted"] = metrics(
            rows.category, rows[key], 1 / sizes
        )
    return result


def augmented(source, external, weight):
    # Cap repetition of each template per class. No validation/test rows enter fitting.
    examples = external.drop_duplicates(["group", "category"])
    return c.fit(pd.concat([source, *([examples] * weight)], ignore_index=True))


def select(train, validation):
    source = c.training_rows()
    results = {0: metrics(validation.category, validation.current)["macro_f1"]}
    for weight in (1, 2, 4):
        predicted = proposals(augmented(source, train, weight), validation)
        results[weight] = metrics(validation.category, predicted)["macro_f1"]
    return max(results, key=results.get), results


def unseen_check(train, weight):
    dev, unseen = split(c.training_rows())
    eligible, _ = split(train)
    keys = groups(
        pd.concat([eligible.text, unseen.text], ignore_index=True).map(template)
    )
    eligible = eligible.loc[~np.isin(keys[: len(eligible)], keys[len(eligible) :])]
    return {
        name: scores(unseen.category, proposals(model, unseen))["macro_f1"]
        for name, model in [
            ("original", c.fit(dev)),
            ("candidate", augmented(dev, eligible, weight)),
        ]
    }


def compare_once(train, test, weight):
    """Call only after freezing the split and selected weight. Return aggregates only."""
    candidate = augmented(c.training_rows(), train, weight)
    after = proposals(candidate, test) if weight else test.current
    return {
        name: metrics(test.category, values)
        for name, values in [
            ("original", test.current),
            ("keyword", test.keyword),
            ("candidate", after),
        ]
    }
