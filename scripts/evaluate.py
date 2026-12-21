"""Run from the repository root with python -m scripts.evaluate."""

import json

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import StratifiedGroupKFold

from spendsense.classify import (
    CATEGORIES,
    DATA,
    REVIEW_THRESHOLD,
    SOURCE,
    fit,
    predict,
    training_rows,
)

# Reserve all narrations mentioning these merchants or fee types. This list
# defines a fixed stress test, independent of grouped cross-validation.
HOLDOUT = (
    "Faasos",
    "Chai Point",
    "Zepto",
    "Star Bazaar",
    "Rapido",
    "Namma Metro",
    "Zara",
    "Nykaa Fashion",
    "Tata Power",
    "JioHotstar",
    "Fortis Healthcare",
    "Netmeds",
    "NoBroker",
    "Cleartrip",
    "Coursera",
    "Kidzee",
    "Bajaj Allianz",
    "Lakme Salon",
    "Late Payment Fee",
)

# A transparent first-match baseline. None of the reserved brand names are
# added to these lists. No label match is scored as an error.
KEYWORDS = {
    "Rent": "rent landlord housing mortgage",
    "Insurance": "insurance policy lic",
    "Fees": "charges overdraft penalty gst",
    "Groceries": "groceries grocery supermarket instamart blinkit bigbasket dmart",
    "Dining": "swiggy zomato pizza restaurant lunch coffee dinner cafe food",
    "Transport": "petrol petroleum cab cabs fuel uber ola metro ride irctc fastag",
    "Travel": "hotel travel flight airlines train ticket air makemytrip airbnb",
    "Bills": "utility electricity water airtel internet bescom bses fiber",
    "Health": "health hospital hospitals healthcare pharmacy medical medicines doctor",
    "Entertainment": "spotify netflix cinemas movie movies video music subscription",
    "Education": "school college course tuition exam semester class udemy",
    "Personal Care": "spa haircut gym salon",
    "Shopping": "amazon shopping flipkart myntra fashion clothes outfit",
}


def baseline(text: str) -> str:
    tokens = set(text.split())
    for label, words in KEYWORDS.items():
        if tokens.intersection(words.split()):
            return label
    return "Other"


def split(rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    reserved = rows.text.str.contains("|".join(HOLDOUT), case=False)
    return rows.loc[~reserved].reset_index(drop=True), rows.loc[reserved].reset_index(
        drop=True
    )


def scores(truth, predictions) -> dict:
    # Other has no positive source examples. Include its column for missed
    # predictions, but average only across the 13 supported purchase classes.
    precision, recall, f1, _ = precision_recall_fscore_support(
        truth, predictions, labels=CATEGORIES[:-1], average="macro", zero_division=0
    )
    return {
        "precision": float(precision),
        "recall": float(recall),
        "macro_f1": float(f1),
        "confusion": confusion_matrix(truth, predictions, labels=CATEGORIES).tolist(),
    }


def report(rows: pd.DataFrame, proposals: pd.DataFrame) -> dict:
    truth = rows.category
    auto = ~proposals.review
    return {
        "n": len(rows),
        "model": scores(truth, proposals.category),
        "baseline": scores(truth, rows.normalized.map(baseline)),
        "review_rate": float(proposals.review.mean()),
        "auto_n": int(auto.sum()),
        "auto_accuracy": float((truth[auto] == proposals.category[auto]).mean())
        if auto.any()
        else None,
    }


def evaluate() -> dict:
    rows = training_rows()
    dev, unseen = split(rows)
    folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    proposals = []
    for train, test in folds.split(dev, dev.category, dev.normalized):
        model = fit(dev.iloc[train])
        predictions = predict(model, dev.iloc[test].text.tolist())
        predictions.index = test
        proposals.append(predictions)
    grouped = pd.concat(proposals).sort_index()
    assert np.array_equal(grouped.index, dev.index)

    return {
        "source_rows": len(pd.read_csv(SOURCE)),
        "rows": len(rows),
        "classes": rows.category.nunique(),
        "labels": CATEGORIES,
        "threshold": REVIEW_THRESHOLD,
        "grouped": report(dev, grouped),
        "unseen": report(unseen, predict(fit(dev), unseen.text.tolist())),
    }


if __name__ == "__main__":
    result = evaluate()
    path = DATA / "classification_metrics.json"
    path.write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    for key in ("grouped", "unseen"):
        summary = result[key]
        print(
            f"{key} ({summary['n']} rows): model F1 {summary['model']['macro_f1']:.3f}, "
            f"keyword F1 {summary['baseline']['macro_f1']:.3f}, "
            f"review {summary['review_rate']:.1%}"
        )
