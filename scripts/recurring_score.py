"""One-to-one plan scoring. Future dates are only accessed after prediction."""

from collections import Counter
from statistics import median
import pandas as pd

from scripts import recurring_before
from spendsense import recurring


def naive(frame):
    dates = {}
    for r in frame.itertuples():
        if r.kind == "expense" and r.amount < 0:
            dates.setdefault((recurring.alias(r.description), -r.amount), []).append(
                r.date
            )
    estimates = []
    for (_, price), values in dates.items():
        if len(values) >= 3:
            ordered = sorted(values)
            intervals = [
                (b - a).days for a, b in zip(ordered, ordered[1:], strict=False)
            ]
            estimates.append(
                (price, ordered[-1] + pd.Timedelta(days=round(median(intervals))))
            )
    return estimates


def predict(method, frame):
    if method == "Naive":
        return naive(frame)
    detector = recurring_before if method == "Before" else recurring
    return [
        (item.amount, item.next_date)
        for item in detector.detect(frame)
        if item.kind == "Subscription"
    ]


def score(predictions, truth):
    # One merchant per case. For simultaneous plans, price bands are disjoint.
    # A plan can be matched by an observed price only once. Never match by future date.
    results = {}
    for key, (scenario, plans) in truth.items():
        counter = results.setdefault(scenario, Counter())
        unmatched = list(plans)
        counter["cases"] += 1
        counter["positives"] += len(plans)
        for amount, due in predictions[key]:
            match = next((p for p in unmatched if amount in p[0]), None)
            if match is None:
                counter["FP"] += 1
                continue
            unmatched.remove(match)
            counter["TP"] += 1
            counter["days"] += abs((due - match[1]).days)
        counter["FN"] += len(unmatched)
    results["All"] = sum(results.values(), Counter())
    return results


def compare(inputs, truth):
    predictions = {
        method: {k: predict(method, v) for k, v in inputs.items()}
        for method in ("Naive", "Before", "After")
    }
    return {method: score(rows, truth) for method, rows in predictions.items()}
