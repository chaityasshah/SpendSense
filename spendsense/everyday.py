"""Calendar summaries, recurring monthly limits and robust purchase comparisons.
Amounts in this module are integer paise. No forecast or subscription rows enter it.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import groupby
from statistics import median

import pandas as pd

from . import recurring
from .workspace import CASH


def coverage_days(records, start, end):
    """Intersect statement coverage for selected accounts, without filling gaps."""
    index = pd.date_range(start, end)
    covered = pd.Series(True, index=index)
    accounts = records[records.account != CASH]
    if accounts.empty:
        return ~covered
    if "covered_from" not in accounts:
        # Synthetic demo months are generated in full.
        return pd.Series(index.to_period("M").isin(accounts.month), index=index)
    for _, group in accounts.groupby("account"):
        good = group[~group.incomplete]
        spans = good.groupby("statement" if "statement" in good else "source").agg(
            first=("covered_from", "min"), last=("covered_to", "max")
        )
        present = pd.Series(False, index=index)
        for first, last in spans.itertuples(index=False, name=None):
            present.loc[first:last] = True
        covered &= present
    return covered


def totals(rows):
    gross = -int(rows.loc[rows.kind.eq("expense"), "amount"].sum())
    refunds = int(rows.loc[rows.kind.eq("refund"), "amount"].sum())
    income = int(rows.loc[rows.kind.eq("income"), "amount"].sum())
    net = gross - refunds
    savings = income - net
    return {
        "gross": gross,
        "refunds": refunds,
        "net": net,
        "income": income,
        "savings": savings,
        "rate": savings * 100 / income if income > 0 else None,
    }


def summary(records, end, period):
    end = pd.Timestamp(end).normalize()
    start = {
        "Today": end,
        "This week": end - pd.Timedelta(days=end.weekday()),
        "This month": end.replace(day=1),
    }[period]
    days = coverage_days(records, start, end)
    rows = records[records.date.between(start, end) & records.kind.ne("duplicate")]
    seen = days | days.index.isin(rows.date)
    metrics = totals(rows)
    if not seen.any():
        metrics = dict.fromkeys(metrics)
    daily = {day: totals(group)["net"] for day, group in rows.groupby("date")}
    values = {d: daily.get(d, 0) if seen[d] else None for d in days.index}
    last = records.date.max()
    if "covered_to" in records:
        last = max(last, records.loc[~records.incomplete, "covered_to"].max())
    else:
        last = last.to_period("M").end_time.normalize()
    pace = None
    if period == "This month" and days.all() and end.day < end.days_in_month:
        pace = round(metrics["net"] * end.days_in_month / end.day)
    return dict(
        **metrics,
        pace=pace,
        stale=bool(last < end),
        latest=last,
        partial=not days.all(),
        days=values,
        covered=days,
        start=start,
        end=end,
    )


@dataclass(frozen=True)
class Budget:
    spent: int
    used: float
    remaining: int
    allowance: int | None
    status: str


def budgets(records, end, limits, thresholds):
    """Limits repeat monthly. Today's payments count, allowance begins tomorrow."""
    rows = records[records.date.between(end.replace(day=1), end)]
    remaining_days = end.days_in_month - end.day
    results = {}
    for name, limit in limits.items():
        spent = totals(rows if name == "Overall" else rows[rows.category == name])[
            "net"
        ]
        remaining = limit - spent
        used = spent * 100 / limit
        if remaining < 0:
            status = "Over budget"
        elif remaining == 0:
            status = "Limit reached"
        elif used >= thresholds[1]:
            status = "High warning"
        elif used >= thresholds[0]:
            status = "Warning"
        else:
            status = "On track"
        allowance = max(0, remaining) // remaining_days if remaining_days else None
        results[name] = Budget(spent, used, remaining, allowance, status)
    return results


@dataclass(frozen=True)
class AlertRule:
    minimum_paise: int = 10000
    excess_percent: int = 100
    variation: float = 4.5

    def matches(self, amount, typical, mad):
        return amount - typical >= max(
            self.minimum_paise,
            typical * self.excess_percent / 100,
            self.variation * mad,
        )


ORIGINAL_RULE = AlertRule()
ACTIVE_RULE = AlertRule(minimum_paise=10000, excess_percent=140, variation=5.5)


def unusual(records, dismissed, *, rule=ACTIVE_RULE):
    """Compare to up to 30 prior purchases. Do not learn from same-day peers."""
    history = defaultdict(lambda: deque(maxlen=30))
    hidden = set(dismissed)
    flags = []
    purchases = records[records.kind.eq("expense") & records.amount.lt(0)].sort_values(
        ["date", "id"]
    )
    for _, group in groupby(purchases.itertuples(), key=lambda r: r.date):
        pending = []
        for row in group:
            name = recurring.alias(row.merchant)
            amount = -int(row.amount)
            merchant = history[("merchant", name)]
            category = history[("category", row.category)]
            pending.append((merchant, category, amount))
            if row.id in hidden:
                continue
            if len(merchant) >= 5 and name != "Unknown":
                sample, basis = merchant, "merchant"
            elif len(category) >= 7:
                sample, basis = category, "category"
            else:
                continue
            typical = median(sample)
            mad = median(abs(n - typical) for n in sample)
            if rule.matches(amount, typical, mad):
                flags.append(
                    {
                        "id": row.id,
                        "date": row.date,
                        "merchant": name,
                        "category": row.category,
                        "amount": amount,
                        "median": typical,
                        "mad": mad,
                        "basis": basis,
                        "count": len(sample),
                    }
                )
        for merchant, category, amount in pending:
            merchant.append(amount)
            category.append(amount)
    return flags
