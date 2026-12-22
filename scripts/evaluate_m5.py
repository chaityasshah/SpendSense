"""Repeatable M5 evidence. Synthetic histories only. No personal data."""

from collections import Counter
from random import Random

import pandas as pd

from spendsense import analysis, demo, everyday
from spendsense.forecast import forecast


def cases(seed=51423, counts=(60,60,60,60)):
    """One pre-labelled final observation per history. No label column in inputs."""
    rng = Random(seed)
    for count,(label, positive, low, high) in zip(counts,[
        ("Typical", False, 0.6, 1.4),
        ("Variable", False, 1.2, 2.2),
        ("Moderate spike", True, 1.8, 2.8),
        ("Large spike", True, 3, 6),
    ],strict=True):
        for index in range(count):
            center = rng.randint(80, 2000) * 100
            size = rng.randint(8, 24)
            scale = rng.uniform(0.08, 0.50)
            history = [
                max(100, round(rng.gauss(center, scale * center))) for _ in range(size)
            ]
            probe = round(center * rng.uniform(low, high))
            merchants = ["Cafe"] * size + ["New Cafe" if index % 2 else "Cafe"]
            yield (
                pd.DataFrame(
                    {
                        "id": [str(i) for i in range(size)] + ["probe"],
                        "merchant": merchants,
                        "category": "Dining",
                        "kind": "expense",
                        "date": pd.date_range("2024-01-01", periods=size + 1),
                        "amount": [-value for value in [*history, probe]],
                    }
                ),
                label,
                positive,
            )


def evaluate_flags(samples=None):
    results = {}
    for rows, label, positive in (cases() if samples is None else samples):
        predicted = any(item["id"] == "probe" for item in everyday.unusual(rows, [], rule=everyday.ORIGINAL_RULE))
        key = (
            ("TP" if predicted else "FN") if positive else ("FP" if predicted else "TN")
        )
        results.setdefault(label, Counter())[key] += 1
    results["All"] = sum(results.values(), Counter())
    return results


def demo_history():
    entries = demo.demo_history(pd.Period("2026-11", "M"))
    ledger = analysis.reviewed(analysis.prepare(entries), [])
    _, categories = analysis.summaries(ledger)
    return analysis.coverage(ledger, categories)

def demo_forecast():
    return forecast(demo_history())


def report():
    result = demo_forecast()
    baseline = result["baseline_mae"]
    lines = ["| Method | MAE (INR) | Change vs baseline (INR) |", "|---|---:|---:|"]
    for method, mae in result["method_mae"].items():
        lines.append(f"| {method} | {mae:,.2f} | {mae - baseline:+,.2f} |")
    lines.extend(
        [
            "",
            f"Selected on earlier validation months: **{result['method']}**.",
            "",
            "| Synthetic probe | TP | FP | FN | TN | Precision | Recall |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, row in evaluate_flags().items():
        tp, fp, fn, tn = [row[k] for k in ("TP", "FP", "FN", "TN")]
        precision = f"{tp / (tp + fp):.1%}" if tp + fp else "-"
        recall = f"{tp / (tp + fn):.1%}" if tp + fn else "-"
        lines.append(f"| {name} | {tp} | {fp} | {fn} | {tn} | {precision} | {recall} |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
