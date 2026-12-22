"""Tune with validation only. Reuse cached baseline predictions for the one test comparison."""

import hashlib
import json
import sys
from itertools import product
from pathlib import Path

import pandas as pd

from scripts.evaluate import baseline, scores, split
from scripts.kaggle_study import LOCAL, ROLL, fingerprint, load, metrics, write
from scripts.transfer import augmented, groups, proposals, template
from spendsense import classify as c

FREEZE = "kaggle_selection.json"
RESULT = "kaggle_result.json"


def training(train):
    # Assign only training examples to fine purchase classes. Where ambiguous,
    # prefer an existing compatible keyword or model label over the default.
    defaults = {"Food": "Dining", "Travel": "Travel", "Shopping": "Shopping"}
    data = train.copy()
    data["category"] = [
        next((x for x in (k, m) if ROLL.get(x) == y), defaults[y])
        for k, m, y in zip(data.keyword, data.original, data.Label, strict=True)
    ]
    data["text"] = data.base
    data["normalized"] = data.text.map(c.normalize)
    return data


def cleaned(text):
    import re

    return re.split(r"\s*\|\s*ref\s*:", text, maxsplit=1, flags=re.IGNORECASE)[
        0
    ].strip()


def predict(model, texts, clean, fallback):
    values = texts.map(cleaned) if clean else texts
    pred = proposals(model, pd.DataFrame({"text": values}))
    if fallback:
        return [
            baseline(c.normalize(t)) if v == "Other" else v
            for t, v in zip(values, pred, strict=True)
        ]
    return pred


def choose(train, val):
    trials = []
    for weight in (0, 1, 2, 4):
        model = augmented(c.training_rows(), training(train), weight)
        for clean, fallback in product((True, False), (False, True)):
            pred = predict(model, val.text, clean, fallback)
            trials.append(
                {
                    "weight": weight,
                    "clean": clean,
                    "fallback": fallback,
                    "f1": metrics(val, pred)["f1"],
                    "equal": metrics(val, pred, equal=True)["f1"],
                }
            )
    # Resolve ties with fewer external rows, metadata removal and no fallback.
    best = max(
        trials,
        key=lambda t: (
            t["f1"],
            t["equal"],
            -t["weight"],
            t["clean"],
            not t["fallback"],
        ),
    )
    return {"trials": trials, "best": best}


def guard(train, choice):
    dev, unseen = split(c.training_rows())
    # Do not derive training labels from a classifier exposed to the unseen merchants.
    eligible, _ = split(train)
    keys = groups(
        pd.concat([eligible.base, unseen.text], ignore_index=True).map(template)
    )
    eligible = eligible.loc[
        ~pd.Series(keys[: len(eligible)], index=eligible.index).isin(
            keys[len(eligible) :]
        )
    ].copy()
    original = c.fit(dev)
    eligible["original"] = proposals(original, eligible)
    candidate = augmented(dev, training(eligible), choice["weight"])
    pred = predict(candidate, unseen.text, choice["clean"], choice["fallback"])
    return {
        "n": len(unseen),
        "before": scores(unseen.category, proposals(original, unseen))["macro_f1"],
        "after": scores(unseen.category, pred)["macro_f1"],
    }


def frozen_score(train, test, choice):
    model = augmented(c.training_rows(), training(train), choice["weight"])
    prediction = predict(model, test.text, choice["clean"], choice["fallback"])
    result = {}
    for method, pred in [
        ("before", test.original),
        ("keyword", test.keyword),
        ("after", prediction),
    ]:
        result[method] = metrics(test, pred)
        result[method]["equal"] = metrics(test, pred, equal=True)["f1"]
        result[method]["strict"] = metrics(test, pred, strict=True)["f1"]
    return result


def run(score=False):
    rows, _ = load()
    audit = json.loads((c.DATA / "kaggle_baseline.json").read_text())
    if fingerprint(rows) != audit["fingerprint"]:
        raise ValueError("Benchmark inputs changed.")
    path = LOCAL / "study_predictions.csv"
    rows[["original", "keyword"]] = pd.read_csv(path)
    files = [
        Path(__file__),
        Path(__file__).with_name("kaggle_study.py"),
        Path(__file__).with_name("transfer.py"),
        Path(__file__).with_name("evaluate.py"),
        Path(c.__file__),
        c.SOURCE,
        path,
    ]
    freeze = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    train = rows[rows.part == "train"]
    if not score:
        selection = choose(train, rows[rows.part == "validation"])
        write(FREEZE, dict(selection, hashes=freeze, split=audit["fingerprint"]))
        print(selection)
        return
    locked = json.loads((c.DATA / FREEZE).read_text())
    if (
        locked["hashes"] != freeze
        or locked["split"] != fingerprint(rows)
        or (c.DATA / RESULT).exists()
    ):
        raise ValueError("Already scored or freeze mismatch.")
    choice = locked["best"]
    report = {
        "unseen": guard(train, choice),
        "test": frozen_score(train, rows[rows.part == "test"], choice),
    }
    write(RESULT, report)
    print(report)


if __name__ == "__main__":
    run(sys.argv[1:] == ["--score"])
