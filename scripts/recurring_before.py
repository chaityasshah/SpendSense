"""Read-only recurring charge estimates and exact category differences in paise."""

import re
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from statistics import median, median_high

import pandas as pd

from spendsense.classify import merchant

FREQUENCIES = {"Weekly": 52, "Monthly": 12, "Annual": 1}
STATUSES = ("Confirmed", "Edited", "Dismissed", "Cancelled")
ALIASES = {
    "Netflix": r"netflix",
    "Spotify": r"spotify",
    "YouTube Premium": r"youtube[\s*_-]*(?:premium|music)|yt premium",
    "Amazon Prime": r"amazon[\s*_-]*prime",
    "Hotstar": r"(?:jio)?hotstar",
    "Swiggy": r"swiggy",
    "Zomato": r"zomato",
}
PATTERNS = [
    (name, re.compile(r"\b(?:" + pattern + r")\b", re.IGNORECASE))
    for name, pattern in ALIASES.items()
]
CANCEL = re.compile(
    r"\b(?:cancel(?:led|ed|lation)?|revoked|terminated)\b", re.IGNORECASE
)
BILL = re.compile(
    r"\b(?:rent|electricity|water bill|bescom|utility|gas bill|postpaid|broadband)\b",
    re.IGNORECASE,
)
SHOP = re.compile(
    r"\b(?:swiggy|zomato|flipkart|dmart|blinkit|bigbasket|zepto|myntra)\b",
    re.IGNORECASE,
)


def alias(text):
    for name, pattern in PATTERNS:
        if pattern.search(text):
            return name
    label = merchant(text)
    label = re.sub(
        r"\b(?:autopay|mandate|subscription|recurring|monthly|annual|si|nach|upi|id [a-f0-9]{24})\b",
        " ",
        label,
        flags=re.IGNORECASE,
    )
    return " ".join(label.split()).title() or "Unknown"


def costs(amount, frequency):
    annual = amount * FREQUENCIES[frequency]
    return (annual + 6) // 12, annual


def renewal(last, frequency, anchor=None):
    if frequency == "Weekly":
        return last + pd.Timedelta(days=7)
    target = last + pd.DateOffset(months=1 if frequency == "Monthly" else 12)
    return target.replace(
        day=min(anchor or last.day, monthrange(target.year, target.month)[1])
    )


@dataclass(frozen=True)
class Suggestion:
    merchant: str
    kind: str
    amount: int
    frequency: str
    last: pd.Timestamp
    next_date: pd.Timestamp
    confidence: str
    flags: tuple

    @property
    def key(self):
        return self.merchant.casefold()

    @property
    def monthly(self):
        return costs(self.amount, self.frequency)[0]

    @property
    def annual(self):
        return costs(self.amount, self.frequency)[1]


def cadence(dates):
    gaps = [(b - a).days for a, b in pairwise(dates)]
    for name, period, tolerance in (
        ("Weekly", 7, 2),
        ("Monthly", 30, 4),
        ("Annual", 365, 10),
    ):
        normal = sum(abs(gap - period) <= tolerance for gap in gaps)
        skipped = sum(abs(gap - 2 * period) <= tolerance for gap in gaps)
        if normal and normal + skipped == len(gaps) and skipped <= 1:
            return name, tolerance, skipped
    return None


def detect(df, as_of=None):
    """Use posted debits only. A coverage date can expose an overdue charge."""
    groups = defaultdict(list)
    for row in df.itertuples():
        if (
            row.kind != "expense"
            or row.amount >= 0
            or (as_of is not None and row.date > as_of)
        ):
            continue
        name = alias(row.description)
        if name.casefold() in {
            "unknown",
            "payment",
            "transfer",
            "debit",
            "purchase",
            "card",
            "pos",
        } or SHOP.search(name):
            continue
        groups[name].append(row)
    result = []
    for name, rows in sorted(groups.items()):
        if len(rows) < 3:
            continue
        rows.sort(key=lambda r: r.date)
        dates = [r.date for r in rows]
        timing = cadence(dates)
        if not timing:
            continue
        frequency, tolerance, skipped = timing
        amounts = [-int(r.amount) for r in rows]
        middle = median(amounts)
        # Keep a single price step on a recognized plan for manual review,
        # even when it exceeds the normal 35% variation limit.
        stepped = (
            name in ALIASES
            and sum(a != b for a, b in pairwise(amounts)) == 1
            and max(amounts) <= 2 * min(amounts)
        )
        if not stepped and any(abs(v - middle) > 0.35 * middle for v in amounts):
            continue
        categories = {r.category for r in rows}
        bill = bool(BILL.search(name)) or (
            name not in ALIASES and categories <= {"Bills", "Rent", "Utilities"}
        )
        if (
            not bill
            and name not in ALIASES
            and categories <= {"Dining", "Shopping", "Groceries", "Transport"}
        ):
            continue
        flags = []
        if len(set(amounts)) > 1:
            flags.append("Price changed")
        if skipped:
            flags.append("Skipped renewal")
        if CANCEL.search(rows[-1].description):
            flags.append("Cancellation")
        anchor = median_high([d.day for d in dates])
        expected = renewal(dates[-1], frequency, anchor)
        if as_of is not None and (as_of - expected).days > tolerance:
            flags.append("Overdue")
        confidence = (
            "Review"
            if flags
            else "High"
            if len(rows) >= 4 or name in ALIASES
            else "Medium"
        )
        result.append(
            Suggestion(
                name,
                "Bill" if bill else "Subscription",
                amounts[-1],
                frequency,
                dates[-1],
                expected,
                confidence,
                tuple(flags),
            )
        )
    return result
