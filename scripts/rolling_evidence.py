"""Additional evaluations, independent of the production selection rules."""

import numpy as np
import pandas as pd

from scripts.evaluate_m5 import cases, demo_history, evaluate_flags
from spendsense.forecast import _METHODS, _candidates


def rolling(history):
    if history.isna().any().any() or not history.index.equals(
        pd.period_range(history.index[0], periods=len(history), freq="M")
    ):
        raise ValueError("Consecutive complete months required")
    actual = np.rint(history.to_numpy() * 100).sum(axis=1)
    predictions = _candidates(actual[:, None], all_origins=True)[11 : len(actual), :, 0]
    return (
        pd.DataFrame(predictions, columns=_METHODS, index=history.index[11:]).assign(
            actual=actual[11:]
        )
        / 100
    )


def report():
    frame = rolling(demo_history())
    errors = frame.drop(columns="actual").sub(frame.actual, axis=0).abs().mean()
    lines = [
        "| Rolling method | Months | MAE (INR) | Improvement vs previous month |",
        "|---|---:|---:|---:|",
    ]
    for name, error in errors.items():
        lines.append(
            f"| {name} | {len(frame)} | {error:,.2f} | {1 - error / errors.iloc[0]:.2%} |"
        )
    lines += [
        "",
        "| Synthetic prevalence | Purchases | TP | FP | FN | Precision | Recall | False alarms per 100 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, inputs in [
        ("Balanced (50%)", cases()),
        ("Low prevalence (4%)", cases(84722, (480, 480, 20, 20))),
    ]:
        stats = evaluate_flags(inputs)["All"]
        n = sum(stats.values())
        tp, fp, fn = stats["TP"], stats["FP"], stats["FN"]
        lines.append(
            f"| {name} | {n} | {tp} | {fp} | {fn} | {tp / (tp + fp):.1%} | {tp / (tp + fn):.1%} | {100 * fp / n:.2f} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
