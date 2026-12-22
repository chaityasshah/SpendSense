"""Session-local source records and a replayable, versioned edit history."""

import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from datetime import date
from uuid import uuid4

import pandas as pd

from . import analysis, classify, ledger, recurring
from .imports import MAX_ROWS

LIMIT = 32 * 1024**2
CASH = "Cash (manual)"
FIELDS = {
    "id",
    "date",
    "description",
    "amount",
    "account",
    "reference",
    "statement",
    "covered_from",
    "covered_to",
    "incomplete",
    "row",
    "balance",
}
INVALID = "Invalid session data. Check the file format, amounts and record links."


def check(ok):
    if not ok:
        raise ValueError(INVALID)


def text(value, limit=512):
    check(
        isinstance(value, str)
        and 0 < len(value) <= limit
        and value.strip()
        and value.isprintable()
    )
    value.encode("utf8")
    return value


def day(value):
    parsed = date.fromisoformat(text(value, 10))
    check(parsed.isoformat() == value and 1900 <= parsed.year <= 2199)
    return pd.Timestamp(parsed)


def paise(value):
    check(type(value) is int and 0 < abs(value) <= 10**14)
    return value


def token(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:24]


def masked(value):
    # Keep recognizable nicknames but never write long numeric identifiers.
    return re.sub(r"\d{6,}", lambda m: "ID-" + token(m[0]), " ".join(value.split()))


def parsed(raw):
    if "statement" not in raw:
        raw = raw.copy()
        raw["statement"] = raw.groupby("source").id.transform(
            lambda ids: token("|".join(ids))
        )
    for item in raw.to_dict("records"):
        ref = ledger._reference(item)
        yield {
            "id": item["id"],
            "account": masked(item["account"]),
            "statement": token(item.get("statement", item["source"])),
            "row": int(item["row"]),
            "date": item["date"].date().isoformat(),
            # The reference already has its own opaque field. Leaving a token
            # in the narration would make two spellings of the merchant differ.
            "description": masked(
                item["description"].replace(ref, " ")
                if ref and ref.isdigit() and len(ref) >= 9
                else item["description"]
            )
            or "Unknown",
            "reference": token(ref) if ref else "",
            "amount": int(item["amount"]),
            "balance": None if pd.isna(item["balance"]) else int(item["balance"]),
            "covered_from": item["covered_from"].date().isoformat(),
            "covered_to": item["covered_to"].date().isoformat(),
            "incomplete": bool(item["incomplete"]),
        }


def prepare(records, model):
    check(isinstance(records, list) and len(records) <= MAX_ROWS)
    ids = set()
    rows = []
    for r in records:
        check(isinstance(r, dict) and set(r) == FIELDS)
        for k in ("id", "statement"):
            check(re.fullmatch("[a-f0-9]{24}", text(r[k], 24)))
        check(r["id"] not in ids)
        ids.add(r["id"])
        check(
            r["reference"] == ""
            or re.fullmatch("[a-f0-9]{24}", text(r["reference"], 24))
        )
        check(text(r["account"]) != CASH)
        text(r["description"], 4096)
        paise(r["amount"])
        check(type(r["row"]) is int and 1 <= r["row"] <= MAX_ROWS + 1)
        check(type(r["incomplete"]) is bool)
        if r["balance"] is not None:
            check(type(r["balance"]) is int and abs(r["balance"]) <= 10**14)
        start, when, end = [day(r[k]) for k in ("covered_from", "date", "covered_to")]
        check(start <= when <= end)
        rows.append(
            dict(
                r,
                date=when,
                covered_from=start,
                covered_to=end,
                source="Statement " + r["statement"][:8],
            )
        )
    if not rows:
        return pd.DataFrame()
    return analysis.prepare(pd.DataFrame(rows), model)


def unmatched(current):
    """Provisional outflow requiring the other side of a transfer."""
    return int(
        -current.loc[current.flag.eq("transfer") & current.amount.lt(0), "amount"].sum()
    )


def validate_decision(key, decision):
    check(text(key, 4096) == key.casefold())
    check(isinstance(decision, list) and len(decision) == 3)
    status, amount, freq = decision
    check(
        status in recurring.STATUSES
        and paise(amount) > 0
        and freq in recurring.FREQUENCIES
    )


@dataclass(frozen=True)
class Book:
    sources: list = field(default_factory=list)
    base: pd.DataFrame = field(default_factory=pd.DataFrame)
    history: list = field(default_factory=list)
    budgets: dict = field(default_factory=dict)
    dismissed: list = field(default_factory=list)

    subscriptions: dict = field(default_factory=dict)
    thresholds: tuple[int, int] = (80, 100)

    def decide(self, key, status, amount, frequency):
        decision = [status, amount, frequency]
        validate_decision(key, decision)
        return replace(self, subscriptions={**self.subscriptions, key: decision})

    def review(self, uid, kind, category):
        link = self.base.loc[self.base.id == uid, "related"].item()
        return replace(
            self, history=[*self.history, ["review", uid, kind, category, link]]
        )

    def cash(self, when, merchant, amount, category, uid=None):
        return replace(
            self,
            history=[
                *self.history,
                ["cash", uid or uuid4().hex, when, masked(merchant), amount, category],
            ],
        )

    def undo(self):
        return replace(self, history=self.history[:-1])

    def replay(self):
        check(isinstance(self.history, list) and len(self.history) <= MAX_ROWS)
        amounts = {} if self.base.empty else dict(zip(self.base.id, self.base.amount))
        links = {} if self.base.empty else dict(zip(self.base.id, self.base.related))
        base = self.base
        cash = {}
        actions = []
        attached = set()
        for action in self.history:
            check(isinstance(action, list) and len(action) in (5, 6))
            op, uid, *args = action
            text(uid, 32)

            if op == "receipt":
                check(len(args) == 3 and uid not in attached)
                when, merchant, amount = args
                day(when)
                text(merchant, 256)
                check(paise(amount) > 0)
                booked = cash[uid]["amount"] if uid in cash else amounts.get(uid)
                check(booked == -amount)
                attached.add(uid)
            elif op == "review":
                check(len(args) == 3 and uid in amounts)
                kind, category, original_link = args
                check(
                    original_link == ""
                    or (original_link in amounts and original_link != uid)
                )
                allowed = ["expense"] if amounts[uid] < 0 else ["income", "refund"]
                check(kind in [*allowed, "transfer", "duplicate"])
                check(category in classify.CATEGORIES)
                if links[uid] != original_link:
                    # Replaying a decision against a different partner could
                    # silently reclassify the new account's deposit as income.
                    if base is self.base:
                        base = base.copy()
                    row = base.id == uid
                    if (
                        base.loc[row, "kind"].item() == "transfer"
                        and kind != "transfer"
                    ):
                        pair = base.id.isin([uid, links[uid]])
                        base.loc[pair & base.amount.lt(0), "kind"] = "expense"
                        base.loc[pair & base.amount.gt(0), "kind"] = "income"
                        base.loc[row, "flag"] = "transfer"
                    if not base.loc[row, "flag"].item():
                        base.loc[row, "flag"] = (
                            "transfer" if kind == "transfer" else "category"
                        )
                    base.loc[row, "reason"] = (
                        "New evidence changed the linked payment. Review the earlier decision."
                    )
                    continue
                actions.append((uid, kind, category))
            else:
                check(
                    op == "cash"
                    and len(args) == 4
                    and re.fullmatch("[a-f0-9]{32}", uid)
                )
                when, merchant, amount, category = args
                check(category in classify.CATEGORIES)
                when = day(when)
                check(paise(amount) > 0)
                text(merchant, 4096)
                cash[uid] = {
                    "id": uid,
                    "date": when,
                    "amount": -amount,
                    "description": merchant,
                    "merchant": merchant,
                    "category": category,
                    "account": CASH,
                    "source": "Manual entry",
                    "reference": "",
                    "statement": uid,
                    "covered_from": when,
                    "covered_to": when,
                    "incomplete": True,
                    "balance": None,
                    "kind": "expense",
                    "related": "",
                    "flag": "",
                    "reason": "Manually entered cash purchase.",
                    "confidence": float("nan"),
                }
        if cash:
            return pd.concat(
                [base, pd.DataFrame(cash.values())], ignore_index=True
            ), actions
        return base, actions

    @property
    def current(self):
        base, actions = self.replay()
        check(not base.empty)
        return analysis.reviewed(base, actions)


def stage(previous, raw, model):
    """None means replace. Never mutate the active session while validating."""
    check(not raw.empty)
    previous = previous or Book()
    existing = {r["statement"] for r in previous.sources}
    additions = [r for r in parsed(raw) if r["statement"] not in existing]
    if not additions:
        return previous
    sources = previous.sources + additions
    base = prepare(sources, model)
    # Original evidence stays local. Restored rows have parsed evidence only.
    if "raw_row" in raw:
        evidence = dict(zip(raw.id, raw.raw_row))
        if "raw_row" in previous.base:
            evidence.update(zip(previous.base.id, previous.base.raw_row))
        base["raw_row"] = base.id.map(evidence).fillna(base.description)
    return replace(previous, sources=sources, base=base)


def transactions(book):
    fields = [
        "id",
        "transaction_id",
        "amount",
        "kind",
        "category",
        "related",
        "account",
        "merchant",
        "date",
    ]
    records = book.current
    links = {}
    for key, uid in zip(records.transaction_id, records.id, strict=True):
        links.setdefault(key, []).append(uid)
    frame = analysis.transactions(records)[fields].copy()
    frame["source_ids"] = frame.transaction_id.map(links)
    frame["date"] = frame.date.dt.strftime("%Y-%m-%d")
    return frame.to_dict("records")


def dump(book):
    payload = {
        "version": 1,
        "sources": book.sources,
        "history": book.history,
        "budgets": book.budgets,
        "dismissed": book.dismissed,
        "subscriptions": book.subscriptions,
        "thresholds": book.thresholds,
        "transactions": transactions(book),
    }
    data = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    if len(data) > LIMIT:
        raise ValueError("Session exceeds the 32 MiB export limit.")
    return data


def unique_keys(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs))
    return result


def restore(data, model):
    """Build a separate candidate and verify the financial snapshot by replay."""
    try:
        check(0 < len(data) <= LIMIT)
        obj = json.loads(data.decode("utf8"), object_pairs_hook=unique_keys)
        check(
            isinstance(obj, dict)
            and set(obj) - {"subscriptions", "thresholds"}
            == {"version", "sources", "transactions", "history", "budgets", "dismissed"}
        )
        if type(obj["version"]) is not int or obj["version"] != 1:
            raise ValueError("Unsupported session version. Choose a version 1 export.")
        check(isinstance(obj["budgets"], dict) and isinstance(obj["dismissed"], list))
        for key, value in obj["budgets"].items():
            text(key)
            check(paise(value) > 0)
        for suggestion in obj["dismissed"]:
            text(suggestion)
        # Accept original M2 snapshots with no subscription decisions.
        thresholds = obj.get("thresholds", [80, 100])
        check(
            isinstance(thresholds, list)
            and len(thresholds) == 2
            and all(type(t) is int for t in thresholds)
            and 0 < thresholds[0] < thresholds[1] <= 100
        )
        choices = obj.get("subscriptions", {})
        check(isinstance(choices, dict) and len(choices) <= MAX_ROWS)
        for key, decision in choices.items():
            validate_decision(key, decision)
        base = prepare(obj["sources"], model)
        book = Book(
            obj["sources"],
            base,
            obj["history"],
            obj["budgets"],
            obj["dismissed"],
            choices,
            tuple(thresholds),
        )
        check(isinstance(obj["transactions"], list))
        for row in obj["transactions"]:
            check(isinstance(row, dict))
            paise(row["amount"])
        check(transactions(book) == obj["transactions"])
        return book
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        RecursionError,
    ) as exc:
        if str(exc).startswith("Unsupported session version"):
            raise
        raise ValueError(INVALID) from None
