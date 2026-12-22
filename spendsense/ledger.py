"""Reconcile statement rows without deleting source records or changing amounts."""

from __future__ import annotations

import re
from collections import defaultdict

import pandas as pd

from .imports import infer_dayfirst, parse_rows, read_csv, suggest_mapping

__all__ = ["infer_dayfirst", "parse_rows", "read_csv", "reconcile", "suggest_mapping"]

_REFERENCE = re.compile(
    r"\b(?:upi(?:[-/](?:dr|cr))?|utr|rrn|ref(?:erence)?|txn\s*id)[\s:/#-]+(\d{9,18})\b"
    r"|\b(\d{12})[-/]upi\b",
    re.IGNORECASE,
)
_REFUND = re.compile(
    r"\b(?:refund(?:ed)?|reversal|reversed|chargeback|revert(?:ed)?)\b", re.IGNORECASE
)
_OWN = re.compile(
    r"\b(?:self|own (?:account|a/c)|internal transfer|transfer between accounts|"
    r"(?:credit card|card|cc) (?:bill |auto )?(?:pay(?:ment)?|repayment)|"
    r"wallet (?:top ?up|load|recharge))\b",
    re.IGNORECASE,
)
_MOVE = re.compile(r"\b(?:transfer|imps|neft|rtgs|trf|tfr|xfer)\b", re.IGNORECASE)


def _reference(row: dict) -> str:
    explicit = str(row["reference"]).strip().upper()
    if explicit not in {
        "",
        "-",
        "N/A",
        "NA",
        "NAN",
        "NONE",
        "NULL",
        "<NA>",
    } and explicit.strip("0"):
        return explicit
    # Avoid treating arbitrary amounts, card suffixes or UPI addresses as references.
    match = _REFERENCE.search(row["description"])
    return (match[1] or match[2]) if match else ""


def _words(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _merchant(text: str) -> str:
    text = re.sub(r"^paid\s+to\s+", "", text.strip(), flags=re.IGNORECASE)
    ignored = {
        "upi",
        "pos",
        "payment",
        "purchase",
        "credit",
        "debit",
        "ref",
        "dr",
        "cr",
        "card",
        "txn",
        "transaction",
        "for",
        "from",
        "to",
    }
    return " ".join(
        word
        for word in _words(_REFUND.sub("", text)).split()
        if word not in ignored and not word.isdigit()
    )


def _mark(row: dict, reason: str, *, kind="", flag="", other=None):
    if kind:
        row["kind"] = kind
    row["flag"] = flag
    row["reason"] = reason
    row["related"] = other["id"] if other else ""


def _duplicates(rows: list[dict]) -> None:
    # Keep a candidate with no reference separately. A missing reference should
    # never make two *different* known references look like a confirmed match.
    seen_id, seen_ref, same_text, missing_ref = {}, {}, {}, {}
    cross_account = {}
    for row in rows:
        uid = row["id"]
        key = (row["_account"], row["date"], row["amount"])
        ref = row["_ref"]
        merchant = _merchant(row["description"])
        text_key = (
            *key,
            merchant or _words(row["description"]),
            bool(_REFUND.search(row["description"])),
        )
        if uid in seen_id:
            original, count = seen_id[uid]
            seen_id[uid] = original, count + 1
            row["id"] = f"{uid}-{count + 1}"
            _mark(
                row,
                "The same statement row was imported twice.",
                kind="duplicate",
                other=original,
            )
            continue
        seen_id[uid] = row, 1
        if ref:
            match = seen_ref.get((*key, ref))
            match_across = cross_account.setdefault(
                (row["date"], row["amount"], ref), row
            )
            if match and (
                merchant != _merchant(match["description"])
                or (
                    not merchant
                    and _words(row["description"]) != _words(match["description"])
                )
                or bool(_REFUND.search(row["description"]))
                != bool(_REFUND.search(match["description"]))
            ):
                _mark(
                    row,
                    "Reference matches but descriptions differ. Both count until reviewed.",
                    flag="duplicate",
                    other=match,
                )
                continue
            if match:
                _mark(
                    row,
                    "Same account, date, amount, direction and transaction reference.",
                    kind="duplicate",
                    other=match,
                )
                continue
            seen_ref[(*key, ref)] = row
            if match_across["_account"] != row["_account"]:
                _mark(
                    row,
                    "Matching reference across different account names. Check for overlapping files.",
                    flag="duplicate",
                    other=match_across,
                )
                continue
        match = (missing_ref if ref else same_text).get(text_key)
        if match:
            _mark(
                row,
                "Same account, day, description and amount. Both count until reviewed.",
                flag="duplicate",
                other=match,
            )
        same_text.setdefault(text_key, row)
        if not ref:
            missing_ref.setdefault(text_key, row)


def _refunds(rows: list[dict]) -> None:
    """Match a credit to an earlier purchase, allowing several partial refunds."""
    by_reference = defaultdict(list)
    by_merchant = defaultdict(list)
    remaining = {}
    for row in sorted(rows, key=lambda r: (r["date"], r["amount"])):
        if row["kind"] == "duplicate":
            continue
        account, ref = row["_account"], row["_ref"]
        merchant = _merchant(row["description"])
        if row["amount"] < 0:
            remaining[row["id"]] = -row["amount"]
            if ref:
                by_reference[(account, ref)].append(row)
            if merchant:
                by_merchant[(account, merchant)].append(row)
            continue

        candidates = by_reference.get((account, ref), []) if ref else []
        labelled = _REFUND.search(row["description"])
        if not labelled and not candidates:
            continue
        if not candidates:
            candidates = by_merchant.get((account, merchant), [])
        # A merchant is weaker evidence than an explicit reference. Do not
        # guess which purchase was refunded if several still qualify.
        options = []
        for purchase in reversed(candidates):
            if (row["date"] - purchase["date"]).days > 180:
                break
            if remaining[purchase["id"]] >= row["amount"]:
                options.append(purchase)
                if len(options) > 1:
                    break
        if labelled:
            row["kind"] = "refund"
        if row["flag"]:  # A possible duplicate needs to be resolved first.
            continue
        if len(options) == 1 and labelled:
            purchase = options[0]
            remaining[purchase["id"]] -= row["amount"]
            _mark(
                row,
                "Refund matched to a purchase. This reduces spending.",
                other=purchase,
            )
        elif labelled:
            _mark(
                row,
                "Refund recorded. Check the category as no unique purchase matched.",
                flag="refund",
            )
        elif len(options) == 1:
            _mark(
                row,
                "Credit shares a purchase reference. Check if this was a refund.",
                flag="refund",
                other=options[0],
            )


def _transfers(rows: list[dict]) -> None:
    """Match opposite signed amounts between owned accounts within two days."""
    credits = defaultdict(list)
    debits = []
    for row in rows:
        if row["flag"] or row["kind"] not in {"income", "expense"}:
            continue
        text = _words(row["description"])
        row["_own"] = bool(_OWN.search(text))
        row["_move"] = row["_own"] or bool(_MOVE.search(text))
        if row["amount"] > 0:
            credits[(row["date"], row["amount"])].append(row)
        else:
            debits.append(row)

    # Evaluate both sides before recording any matches. A single deposit
    # cannot confirm two equally plausible debits.
    proposals = []
    demand = defaultdict(int)
    for debit in debits:
        possible = []
        confirmed = []
        for offset in (0, 1, -1, 2, -2):
            day = debit["date"] + pd.Timedelta(days=offset)
            matches = credits.get((day, -debit["amount"]), ())
            # A large group of identical credits is too ambiguous to auto-match.
            if len(matches) > 100:
                confirmed = []
                possible = []
                if debit["_move"]:
                    _mark(
                        debit,
                        "Several credits could match. Check for an internal transfer.",
                        flag="transfer",
                    )
                break
            for credit in matches:
                if credit["_account"] == debit["_account"]:
                    continue
                both_refs = debit["_ref"] and credit["_ref"]
                if (
                    (
                        both_refs
                        and debit["_ref"] == credit["_ref"]
                        and (debit["_move"] or credit["_move"])
                    )
                    or debit["_own"]
                    and credit["_own"]
                    and not both_refs
                ):
                    confirmed.append(credit)
                elif debit["_move"] or credit["_move"]:
                    possible.append(credit)
        if debit["flag"]:
            continue
        if confirmed:
            for credit in confirmed:
                demand[credit["id"]] += 1
        proposals.append((debit, confirmed, possible))

    for debit, confirmed, possible in proposals:
        if len(confirmed) == 1 and demand[confirmed[0]["id"]] == 1:
            credit = confirmed[0]
            reason = "Matched opposite entries across your accounts. Excluded from income and spending."
            _mark(debit, reason, kind="transfer", other=credit)
            _mark(credit, reason, kind="transfer", other=debit)
        else:
            choices = confirmed or [c for c in possible if not demand[c["id"]]]
            if choices:
                _mark(
                    debit,
                    "Possible transfer between accounts. Check both entries.",
                    flag="transfer",
                    other=choices[0] if len(choices) == 1 else None,
                )

    for row in rows:
        if row.get("_own") and not row["flag"] and not row["related"]:
            _mark(
                row,
                "Possible unmatched transfer. Check whether the other account is included.",
                flag="transfer",
            )


def reconcile(raw: pd.DataFrame) -> pd.DataFrame:
    """Return one result per source row, in source order. Leave raw data intact."""
    columns = [*raw.columns, "kind", "flag", "related", "reason"]
    rows = raw.to_dict("records")
    for row in rows:
        row["_account"] = row["account"].casefold().strip()
        row["_ref"] = _reference(row)
        row["kind"] = "expense" if row["amount"] < 0 else "income"
        row["related"] = row["flag"] = row["reason"] = ""
    _duplicates(rows)
    _refunds(rows)
    _transfers(rows)
    # Only include the source columns and public decisions, never working keys.
    return pd.DataFrame(rows, columns=columns)
