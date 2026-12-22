"""Offline third-party synthetic benchmark. Only aggregates leave the local study."""

import hashlib
import json
from pathlib import Path
from random import Random

import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_fscore_support

from scripts.evaluate import baseline
from scripts.transfer import groups, proposals, template
from spendsense import classify as c

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "samples_thirdparty" / "kaggle"
LABELS = ["Food", "Shopping", "Travel"]
ROLL = {
    "Dining": "Food",
    "Groceries": "Food",
    "Shopping": "Shopping",
    "Transport": "Travel",
    "Travel": "Travel",
}
STRICT = {"Dining": "Food", "Shopping": "Shopping", "Travel": "Travel"}
SEED = 491703


def group_split(rows):
    if rows.groupby("group").Label.nunique().max() != 1:
        raise ValueError("Conflicting labels require review before assigning groups.")
    rng = Random(SEED)
    assignment = {}
    for label in LABELS:
        ids = sorted(rows.loc[rows.Label == label, "group"].unique())
        rng.shuffle(ids)
        n = max(1, round(len(ids) * 0.25))
        if len(ids) <= 2 * n:
            raise ValueError("Insufficient independent groups")
        for i, g in enumerate(ids):
            assignment[g] = "test" if i < n else "validation" if i < 2 * n else "train"
    return rows.group.map(assignment)


def load():
    frames = []
    for source in ("train", "test"):
        path = LOCAL / f"financial_transaction_{source}.csv"
        frames.append(
            pd.read_csv(path, usecols=["Transaction_Text", "Label"]).assign(
                source=source
            )
        )
    all_rows = pd.concat(frames, ignore_index=True).rename(
        columns={"Transaction_Text": "text"}
    )
    if all_rows.isna().any().any():
        raise ValueError("Inspect missing data")
    rows = all_rows[all_rows.Label.isin(LABELS)].copy().reset_index(drop=True)
    rows["base"] = rows.text.str.split("|", regex=False).str[0].str.strip()
    rows["group"] = groups(rows.base.map(template))
    rows["part"] = group_split(rows)
    rows["normalized"] = rows.text.map(c.normalize)
    return rows, all_rows.loc[
        ~all_rows.Label.isin(LABELS), "Label"
    ].value_counts().to_dict()


def metrics(rows, pred, *, equal=False, strict=False):
    mapped = [(STRICT if strict else ROLL).get(x, "Outside") for x in pred]
    weights = 1 / rows.groupby("group").group.transform("size") if equal else None
    p, r, f, _ = precision_recall_fscore_support(
        rows.Label, mapped, labels=LABELS, zero_division=0, sample_weight=weights
    )
    result = {"f1": float(f.mean()), "precision": p.tolist(), "recall": r.tolist()}
    if not equal:
        result["matrix"] = (
            pd.crosstab(rows.Label.to_numpy(), np.array(mapped))
            .reindex(index=LABELS, columns=LABELS + ["Outside"], fill_value=0)
            .values.tolist()
        )
    return result


def fingerprint(rows):
    return hashlib.sha256(
        pd.util.hash_pandas_object(
            rows[["text", "Label", "group", "part"]], index=False
        ).values.tobytes()
    ).hexdigest()


def audit(rows, ignored):
    # The existing model and keyword baseline consume unmodified narrations.
    rows["original"] = proposals(c.load_model(), rows)
    rows["keyword"] = rows.normalized.map(baseline)
    report = {
        "excluded": ignored,
        "n": len(rows),
        "labels": LABELS,
        "exact_duplicates": int(rows.text.duplicated().sum()),
        "normalized": rows.normalized.nunique(),
        "templates": rows.base.nunique(),
        "groups": rows.group.nunique(),
        "shared": int((rows.groupby("group").source.nunique() == 2).sum()),
        "split": rows.groupby("part").group.agg(["size", "nunique"]).to_dict("index"),
        "fingerprint": fingerprint(rows),
        "seed": SEED,
    }
    for method in ["original", "keyword"]:
        report[method] = metrics(rows, rows[method])
        report[method]["equal"] = metrics(rows, rows[method], equal=True)["f1"]
        report[method]["strict"] = metrics(rows, rows[method], strict=True)["f1"]
        report[method]["fine"] = (
            pd.crosstab(rows.Label, rows[method]).reindex(index=LABELS).to_dict("list")
        )
    # Keep only integer row positions and existing class predictions locally for paired scoring.
    rows[["original", "keyword"]].to_csv(
        LOCAL / "study_predictions.csv", index=False, mode="x"
    )
    return report


def write(name, obj):
    with (c.DATA / name).open("x", encoding="utf8") as f:
        json.dump(obj, f, indent=2, allow_nan=False)


if __name__ == "__main__":
    data, excluded = load()
    result = audit(data, excluded)
    write("kaggle_baseline.json", result)
    print(result)
