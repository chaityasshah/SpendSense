"""One-month spending forecasts for consecutive months of reviewed expenses."""

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

_METHODS = ("Last month", "Three-month average", "Ridge regression")
_REMAINDER = "Remaining estimated spending"
_TEST_COLUMNS = ["month", "actual", "predicted", "baseline"]


def _covered_suffix(monthly):
    """Missing data breaks history. A covered month of zero spending counts."""
    if monthly.empty:
        return monthly
    index = monthly.index
    if not isinstance(index, pd.PeriodIndex) or index.freqstr != "M" or index.hasnans:
        raise ValueError("Use a monthly PeriodIndex for spending history.")
    if index.has_duplicates or monthly.columns.has_duplicates:
        raise ValueError("Each month and category must appear only once.")

    ordered = monthly.sort_index()
    amounts = ordered.to_numpy(dtype=float, na_value=np.nan)
    missing = np.flatnonzero(~np.isfinite(amounts).all(axis=1))
    gaps = np.flatnonzero(np.diff(ordered.index.asi8) != 1)
    start = max(missing.max(initial=-1), gaps.max(initial=-1)) + 1
    return ordered.iloc[start:]


def _candidates(values, *, all_origins=False):
    """At position t, every prediction uses only rows strictly before t.

    Axis 1 holds methods and axis 2 holds the overall total, then categories.
    Only the latest 12 validation and six test months need historical fits.
    """
    n, series = values.shape
    estimates = np.zeros((n + 1, len(_METHODS), series))
    estimates[1:, 0] = values
    for t in range(3 if all_origins else max(3, n - 18), n + 1):
        estimates[t, 1] = values[t - 3 : t].mean(axis=0)

    # Fit a gradual trend and an annual cycle for all series in one call.
    years = np.arange(n + 1) / 12
    phase = 2 * np.pi * years
    calendar = np.column_stack((years, np.sin(phase), np.cos(phase)))
    for t in range(11 if all_origins else max(12, n - 18), n + 1):
        model = Ridge(alpha=1.0).fit(calendar[:t], values[:t])
        estimates[t, 2] = model.predict(calendar[t : t + 1])[0]
    # All amounts stay in whole paise until presentation.
    return np.rint(np.maximum(0, estimates))


def _select(values, estimates, stop):
    """Choose a method per series without seeing month stop or anything later."""
    if stop < 4:
        return np.zeros(values.shape[1], dtype=int), {}

    # Require at least one annual cycle for Ridge and six comparisons with it.
    count = 3 if stop >= 18 else 2
    start = max(stop - 12, 12 if count == 3 else 3)
    observed = values[start:stop, None, :]
    errors = np.abs(estimates[start:stop, :count] - observed).mean(axis=0)
    scores = {
        name: round(float(error) / 100, 2)
        for name, error in zip(_METHODS, errors[:, 0])
    }
    # argmin prefers the simplest method in a tie.
    return errors.argmin(axis=0), scores


def _categories(names, values, prediction, errors):
    """Use the total as the anchor and show only reliable category estimates."""
    if len(values) < 6:
        return {}, {}, "Category estimates need six consecutive complete months."

    actual = values[-3:, 1:]
    active = (actual > 0).sum(axis=0) >= 2
    accurate = 4 * errors[-3:, 1:].sum(axis=0) <= actual.sum(axis=0)
    eligible = active & accurate & (prediction[1:] > 0) & (names != _REMAINDER)
    if not eligible.any():
        return {}, {}, "No category passed both the spending and accuracy checks."

    remaining = prediction[0] - prediction[1:][eligible].sum()
    if remaining < 0:
        return (
            {},
            {},
            "Category estimates exceed the total, so only the total is shown.",
        )

    breakdown = {}
    category_mae = {}
    for i in np.flatnonzero(eligible):
        name = names[i]
        breakdown[name] = float(prediction[i + 1]) / 100
        category_mae[name] = round(float(errors[:, i + 1].mean()) / 100, 2)
    if remaining > 0:
        breakdown[_REMAINDER] = float(remaining) / 100

    return (
        breakdown,
        category_mae,
        (
            "Each listed category had spending in at least two of the last three months "
            "and total absolute error of at most 25% of spending over those months."
        ),
    )


def forecast(monthly: pd.DataFrame) -> dict:
    """Estimate spending for the month following the last supplied period.

    The caller supplies one row per month and one column per expense category
    in rupees, with the same accounts throughout. Mark gaps with NaN, including
    partial months. Exclude an ongoing month when estimating from closed months.
    """
    history = _covered_suffix(monthly)
    n = len(history)
    result = {
        "total": None,
        "method": "Insufficient history",
        "breakdown": {},
        "note": "At least one complete month of spending history is needed.",
        "months": n,
        "target_month": None,
        "backtest": pd.DataFrame(columns=_TEST_COLUMNS),
        "mae": None,
        "baseline_mae": None,
        "category_mae": {},
        "method_mae": {},
        "validation_mae": {},
        "is_holdout": False,
    }
    if not n:
        return result

    expenses = np.rint(history.to_numpy(dtype=float) * 100)
    values = np.column_stack((expenses.sum(axis=1), expenses))
    estimates = _candidates(values)
    columns = np.arange(values.shape[1])
    # For a 36-month demo, compare months 19–30 and freeze the winners for
    # months 31–36. Refit each winner as new observations become available.
    holdout = n >= 24
    cutoff = n - 6 if holdout else n
    methods, scores = _select(values, estimates, cutoff)
    prediction = estimates[n, methods, columns]

    # Score every available prior forecast up to six, keeping at least
    # three earlier observations for the category eligibility window.
    start = max(1 if n <= 3 else 3, n - 6)
    previous = np.empty_like(values[start:])
    for i, t in enumerate(range(start, n)):
        # With short histories, replay the decision available at each date.
        selected = methods if holdout else _select(values, estimates, t)[0]
        previous[i] = estimates[t, selected, columns]
    errors = np.abs(previous - values[start:])
    if len(errors):
        actual = values[start:, 0]
        baseline = estimates[start:n, 0, 0]
        result["backtest"] = pd.DataFrame(
            {
                "month": history.index[start:].astype(str),
                "actual": actual / 100,
                "predicted": previous[:, 0] / 100,
                "baseline": baseline / 100,
            }
        )
        result["method_mae"] = {
            name: round(
                float(np.abs(estimates[start:n, index, 0] - actual).mean()) / 100, 2
            )
            for index, name in enumerate(_METHODS)
            if start >= (1, 3, 12)[index] and (index != 2 or n >= 18)
        }
        result["mae"] = round(float(errors[:, 0].mean()) / 100, 2)
        result["baseline_mae"] = round(float(np.abs(baseline - actual).mean()) / 100, 2)

    breakdown, category_mae, note = _categories(
        history.columns, values, prediction, errors
    )
    if len(monthly) > n:
        note = f"Only the latest {n} complete months after a gap were used. " + note
    if n < 6:
        note = "This is a rough estimate based on limited history. " + note
    result.update(
        total=float(prediction[0]) / 100,
        method=_METHODS[methods[0]],
        breakdown=breakdown,
        note=note,
        target_month=str(history.index[-1] + 1),
        is_holdout=holdout,
        category_mae=category_mae,
        validation_mae=scores,
    )
    return result
