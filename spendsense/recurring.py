"""Read-only recurring charge estimates and exact category differences in paise."""

import re
from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from statistics import median, median_high

import pandas as pd

from .classify import merchant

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


TERM = re.compile(r"\b(\d{1,3})\s*(?:/|of)\s*(\d{1,3})\b", re.IGNORECASE)
LOAN = re.compile(
    r"\b(?:emi|instal{1,2}ment|loan|finance|financing|bnpl|pay later)\b", re.IGNORECASE
)
INSTALMENT = "instalment / recurring bill"


def alias(text):
    if TERM.search(text):
        text = TERM.sub("", text)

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
    next_date: pd.Timestamp | None
    confidence: str
    flags: tuple
    split: bool = False

    @property
    def key(self):
        return self.merchant.casefold() + (f"#{self.amount}" if self.split else "")

    @property
    def monthly(self):
        return costs(self.amount, self.frequency)[0]

    @property
    def annual(self):
        return costs(self.amount, self.frequency)[1]


def cadence(dates):
    gaps = [(b - a).days for a, b in pairwise(dates)]
    # Fit one calendar grid. Early and late debits can compensate, but
    # continuously drifting intervals cannot accumulate without a bound.
    for name, period, limit in (
        ("Weekly", 7, 2),
        ("Monthly", 30.44, 5),
        ("Annual", 365, 10),
    ):
        if name == "Annual":
            if all(abs(g - 365) <= 10 or abs(g - 730) <= 10 for g in gaps):
                skipped = sum(g > 500 for g in gaps)
                if skipped <= 1 and skipped < len(gaps):
                    return name, limit, skipped
            continue
        if min(gaps) < period - 2 * limit - 1 or max(gaps) > 2 * period + 2 * limit + 1:
            continue
        steps = [2 if g >= (12 if name == "Weekly" else 46) else 1 for g in gaps]
        skipped = steps.count(2)
        if skipped > 1:
            continue
        offsets = [0]
        elapsed = 0
        for step, dt in zip(steps, dates[1:], strict=True):
            elapsed += step
            target = dates[0] + (
                pd.Timedelta(days=7 * elapsed)
                if name == "Weekly"
                else pd.DateOffset(months=elapsed)
            )
            offsets.append((dt - target).days)
        center = median(offsets)
        if max(offsets) - min(offsets) > 2 * limit:
            continue
        # A short history offers less evidence. Require a tight cluster,
        # allowing an isolated delayed debit as more observations accumulate.
        if name == "Monthly" and len(dates) == 3 and max(offsets) - min(offsets) > 5:
            continue
        if sum(abs(d - center) for d in offsets) / len(offsets) > (
            2.25 if name == "Monthly" else 1.6
        ):
            continue
        if abs(offsets[-1]) > limit + 1 and len(dates) == 3:
            continue
        return name, limit, skipped
    return None


def plans(groups):
    """Split only interleaved, independently recurring exact price bands."""
    for name, rows in sorted(groups.items()):
        rows.sort(key=lambda r: r.date)
        bands = defaultdict(list)
        for row in rows:
            bands[row.amount].append(row)
        if (
            len(bands) > 1
            and all(len(b) >= 3 for b in bands.values())
            and max(b[0].date for b in bands.values())
            < min(b[-1].date for b in bands.values())
            and all(cadence([r.date for r in b]) for b in bands.values())
        ):
            for amount in sorted(bands):
                yield name, bands[amount], True
        else:
            yield name, rows, False


def instalment(rows):
    if len({r.amount for r in rows}) != 1:
        return None
    terms = [TERM.search(r.description) for r in rows]
    if all(terms):
        numbers = [int(t[1]) for t in terms]
        totals = {int(t[2]) for t in terms}
        if (
            len(totals) == 1
            and 0 < numbers[0]
            and numbers[-1] <= min(totals)
            and all(b - a in (1, 2) for a, b in pairwise(numbers))
        ):
            return (
                "Final instalment"
                if numbers[-1] == min(totals)
                else f"Instalment {numbers[-1]} of {min(totals)}"
            )
    if all(LOAN.search(r.description) for r in rows):
        return "Term unknown"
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
    for name, rows, split in plans(groups):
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
        term = instalment(rows)
        bill = (
            bool(term)
            or bool(BILL.search(name))
            or (name not in ALIASES and categories <= {"Bills", "Rent", "Utilities"})
        )
        if (
            not bill
            and name not in ALIASES
            and categories <= {"Dining", "Shopping", "Groceries", "Transport"}
        ):
            continue
        flags = [term] if term else []
        if len(set(amounts)) > 1:
            flags.append("Price changed")
        if skipped:
            flags.append("Skipped renewal")
        if CANCEL.search(rows[-1].description):
            flags.append("Cancellation")
        anchor = median_high([d.day for d in dates])
        expected = renewal(dates[-1], frequency, anchor)
        if frequency == "Weekly":
            # Estimate the usual weekday from offsets around the last charge.
            residuals = [((d - dates[-1]).days + 3) % 7 - 3 for d in dates]
            expected += pd.Timedelta(days=median_high(residuals))
        if term == "Final instalment":
            expected = None
        elif as_of is not None and (as_of - expected).days > tolerance:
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
                INSTALMENT if term else "Bill" if bill else "Subscription",
                amounts[-1],
                frequency,
                dates[-1],
                expected,
                confidence,
                tuple(flags),
                split,
            )
        )
    return result


@dataclass(frozen=True)
class Change:
    previous: int
    current: int
    counts: tuple
    drivers: list
    rest: int

    @property
    def delta(self):
        return self.current - self.previous


def explain(df, month, category):
    """Net payments, including refunds as negative spend. No per-row rounding."""
    selected = df[
        df.category.eq(category)
        & df.month.isin([month - 1, month])
        & df.kind.isin(["expense", "refund"])
    ]
    counts = [0, 0]
    totals = [0, 0]
    changes = defaultdict(int)
    for row in selected.itertuples():
        i = int(row.month == month)
        value = -int(row.amount)
        counts[i] += 1
        totals[i] += value
        changes[alias(row.merchant)] += value if i else -value
    old, new = totals
    delta = new - old
    if old <= 0 or abs(delta) < 10000 or abs(delta) * 10 < old:
        return None
    ranked = sorted(changes.items(), key=lambda item: (-abs(item[1]), item[0]))
    drivers = [
        (name, value) for name, value in ranked[:3] if abs(value) * 4 >= abs(delta)
    ]
    if not drivers and ranked:
        drivers = ranked[:1]
    if sum(changes.values()) != delta:
        raise ValueError("Merchant amounts do not match the category change.")
    return Change(old, new, tuple(counts), drivers, delta - sum(v for _, v in drivers))
