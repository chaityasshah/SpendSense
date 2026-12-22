"""Reproducible synthetic series benchmark. No account or customer data."""

from collections import Counter
from random import Random

import pandas as pd

from spendsense.recurring import detect


def dataset(seed=2074, per_group=12):
    """Return past payments separately from labels and unseen renewal dates."""
    rng = Random(seed)
    inputs = {}
    answers = {}
    # Scenario controls never enter payment columns. No detector calls in generation.
    scenarios = [
        ("monthly", True, "Entertainment", "Sound Nest", 12, 1),
        ("weekly", True, "Other", "Paper Club", 52, 1),
        ("annual", True, "Other", "Cloud Shelf", 1, 2),
        ("price change", True, "Entertainment", "Stream Pass", 12, 1),
        ("skipped month", True, "Other", "Study Circle", 12, 1),
        ("delayed debit", True, "Other", "Studio Pass", 12, 4),
        ("irregular shopping", False, "Shopping", "Local Store", 12, 8),
        ("irregular meals", False, "Dining", "Corner Cafe", 52, 3),
        ("food orders", False, "Dining", "Swiggy", 52, 1),
        ("rent", False, "Rent", "Monthly Rent", 12, 1),
        ("electricity", False, "Bills", "City Electricity", 12, 2),
        ("monthly instalment", False, "Other", "Home Finance", 12, 1),
        ("occasional transfer", False, "Other", "Local Services", 12, 11),
    ]
    for scenario, positive, category, name, cycles, jitter in scenarios:
        for _ in range(per_group):
            ident = len(inputs)
            start = pd.Timestamp(2018, rng.randint(1, 12), rng.randint(6, 24))
            n = rng.randint(3, 7)
            price = rng.randint(99, 1500) * 100
            rows = []
            for i in range(n + 1):
                offset = i + int(scenario == "skipped month" and i >= 2)
                step = (
                    pd.DateOffset(weeks=offset)
                    if cycles == 52
                    else pd.DateOffset(months=offset * (12 // cycles))
                )
                when = start + step + pd.Timedelta(days=rng.randint(-jitter, jitter))
                if i == n:
                    answers[ident] = (scenario, positive, when if positive else None)
                    break
                charge = price
                if scenario == "price change" and i >= n - 1:
                    charge = price * 115 // 100
                if scenario in ("irregular shopping", "irregular meals", "electricity"):
                    charge = rng.randint(50, 1500) * 100
                rows.append(
                    (
                        when,
                        -charge,
                        category,
                        "expense",
                        rng.choice(["POS ", "UPI/", ""]) + name,
                    )
                )
            inputs[ident] = pd.DataFrame(
                rows, columns=["date", "amount", "category", "kind", "description"]
            )
    return inputs, answers


def evaluate():
    inputs, answers = dataset()
    predictions = {
        key: [s for s in detect(rows) if s.kind == "Subscription"]
        for key, rows in inputs.items()
    }
    results = {}
    for key, (scenario, positive, next_date) in answers.items():
        row = results.setdefault(scenario, Counter())
        row["N"] += 1
        matches = predictions[key]
        if positive and matches:
            row["TP"] += 1
            row["days"] += abs((matches[0].next_date - next_date).days)
        elif positive:
            row["FN"] += 1
        elif matches:
            row["FP"] += 1
        else:
            row["TN"] += 1
    results["All"] = sum(results.values(), Counter())
    return results


def table(results):
    lines = [
        "| Synthetic series | Count | TP | FP | FN | TN | Precision | Recall | Date MAE (days) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for scenario, row in results.items():
        tp, fp, fn, tn = [row[k] for k in ("TP", "FP", "FN", "TN")]
        precision = f"{tp / (tp + fp):.1%}" if tp + fp else "-"
        recall = f"{tp / (tp + fn):.1%}" if tp + fn else "-"
        mae = f"{row['days'] / tp:.2f}" if tp else "-"
        lines.append(
            f"| {scenario} | {row['N']} | {tp} | {fp} | {fn} | {tn} | {precision} | {recall} | {mae} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    print(table(evaluate()))
