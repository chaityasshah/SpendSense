"""Bounded, in-memory statement parsing. Money is always stored in integer paise."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date

import pandas as pd

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 20_000
RAW_COLUMNS = [
    "id",
    "date",
    "description",
    "amount",
    "account",
    "source",
    "reference",
    "row",
    "raw_row",
    "balance",
    "covered_from",
    "covered_to",
]

# Prefer specific names over generic names (for instance Txn Date over Date).
_ALIASES = {
    "currency": ("currency", "currency code", "txn currency"),
    "status": ("status", "payment status", "transaction status"),
    "account": (
        "account number",
        "account no",
        "account id",
        "account",
        "a/c no",
        "acct no",
        "card number",
        "card no",
    ),
    "balance": (
        "running balance",
        "closing balance",
        "available balance",
        "account balance",
        "balance",
        "bal",
    ),
    "start": ("statement start", "period start", "from date", "start date"),
    "end": ("statement end", "period end", "to date", "end date"),
    "date": (
        "transaction date",
        "txn date",
        "trans date",
        "date",
        "posting date",
        "posted date",
        "transaction date time",
        "value date",
        "date time",
    ),
    "description": (
        "description",
        "narration",
        "particulars",
        "transaction details",
        "transaction description",
        "txn description",
        "details",
        "remarks",
        "merchant",
        "payee",
        "paid to / from",
        "paid to",
        "paid by",
        "merchant name",
        "to from",
        "memo",
        "transaction remarks",
    ),
    "debit": (
        "debit",
        "withdrawal",
        "withdrawals",
        "dr",
        "money out",
        "paid out",
        "debits",
        "withdraw",
        "debit dr",
        "dr amount",
    ),
    "credit": (
        "credit",
        "deposit",
        "deposits",
        "cr",
        "money in",
        "paid in",
        "credits",
        "credit cr",
        "cr amount",
    ),
    "amount": (
        "amount",
        "amt",
        "signed amount",
        "transaction amount",
        "txn amount",
        "value",
        "net amount",
        "transaction value",
    ),
    "direction": (
        "dr cr",
        "cr dr",
        "debit credit",
        "credit debit",
        "d c",
        "direction",
        "transaction type",
        "txn type",
        "type",
        "dr cr flag",
        "dr cr indicator",
    ),
    "reference": (
        "upi transaction id",
        "utr",
        "utr number",
        "utr no",
        "rrn",
        "transaction id",
        "txn id",
        "reference",
        "reference id",
        "ref",
        "ref no",
        "reference number",
        "reference no",
        "txn ref no",
        "chq ref no",
        "cheque ref no",
        "chq no ref no",
        "ref number",
        "upi reference number",
        "upi ref no",
        "transaction reference",
    ),
}


def read_csv(data: bytes) -> pd.DataFrame:
    """Read text without pandas guessing identifiers, nulls, dates or currencies."""
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Choose a non-empty CSV file up to 5 MiB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Save the statement as a UTF-8 CSV and try again.") from None
    if not text.strip() or "\x00" in text:
        raise ValueError("Expected a text CSV file with a header and transactions.")

    header = text.lstrip().splitlines()[0]
    delimiter = max(",;\t|", key=header.count)
    reader = csv.reader(
        io.StringIO(text.lstrip(), newline=""), delimiter=delimiter, strict=True
    )
    records = []
    try:
        names = [name.strip() for name in next(reader)]
        if not 3 <= len(names) <= 100:
            raise ValueError(
                "Use a header row with 3–100 columns, including date, description and amount."
            )
        if not all(names) or len(set(names)) != len(names):
            raise ValueError("Give every CSV column a distinct, non-empty heading.")
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if len(row) != len(names):
                raise ValueError(
                    f"Line {reader.line_num} has the wrong number of columns. "
                    "Quote values that contain commas."
                )
            if len(records) >= MAX_ROWS:
                raise ValueError("Use at most 20,000 transactions per file.")
            records.append(row)
    except csv.Error:
        raise ValueError(
            f"Invalid CSV quoting or field length near line {reader.line_num}."
        ) from None
    if not records:
        raise ValueError("The CSV has headings but no transactions.")
    return pd.DataFrame(records, columns=names, dtype="str")


def _header_key(name: str) -> str:
    # "Withdrawal Amt. (INR)" and "withdrawal" have the same meaning.
    cleaned = re.sub(r"[^a-z0-9]", "", name.lower())
    cleaned = re.sub(r"(?:inr|rupees|rs)$", "", cleaned)
    return re.sub(r"(?<=\w)(?:amount|amt)$", "", cleaned)


def suggest_mapping(frame: pd.DataFrame) -> dict[str, str]:
    """Return CSV column names. An empty choice needs a user mapping or is optional."""
    columns = {_header_key(name): name for name in reversed(frame.columns)}
    mapping = {}
    for key, aliases in _ALIASES.items():
        mapping[key] = next(
            (columns[_header_key(a)] for a in aliases if _header_key(a) in columns), ""
        )
    if mapping["debit"] and mapping["credit"]:
        mapping["amount"] = mapping["direction"] = ""
    elif mapping["amount"]:
        mapping["debit"] = mapping["credit"] = ""
    return mapping


_DATE = re.compile(r"(\d{1,4})[-/. ]([a-zA-Z]{3,9}|\d{1,2})[-/. ](\d{1,4})")
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def infer_dayfirst(frame: pd.DataFrame, date_column: str) -> bool | None:
    """Infer DD/MM vs MM/DD only when a day above 12 resolves the ambiguity."""
    if date_column not in frame:
        return None
    choices = set()
    for value in frame[date_column]:
        match = _DATE.match(str(value).strip())
        if not match or len(match[1]) == 4 or not match[2].isdigit():
            continue
        first, second = int(match[1]), int(match[2])
        if 13 <= first <= 31 and 1 <= second <= 12:
            choices.add(True)
        elif 13 <= second <= 31 and 1 <= first <= 12:
            choices.add(False)
    return choices.pop() if len(choices) == 1 else None


def _date(value: str, dayfirst: bool) -> pd.Timestamp:
    value = re.sub(r"[T ]\d{1,2}:\d{2}.*$", "", value.strip())
    match = _DATE.fullmatch(value)
    if not match:
        raise ValueError("Use a date like 31/01/2025 or 2025-01-31.")
    first, middle, last = match.groups()
    try:
        if middle.isalpha():
            month = _MONTHS.index(middle.lower()[:3]) + 1
        else:
            month = int(middle)
        if len(first) == 4:
            year, day = int(first), int(last)
        else:
            if len(last) not in (2, 4):
                raise ValueError
            year, day = int(last) + (2000 if len(last) == 2 else 0), int(first)
            if not dayfirst and middle.isdigit():
                day, month = month, day
        if not 1900 <= year <= 2199:
            raise ValueError
        return pd.Timestamp(date(year, month, day))
    except ValueError:
        raise ValueError(
            "Invalid date. Check the calendar date and day/month order."
        ) from None


_CURRENCY = re.compile(r"^(?:₹|inr|rs\.?)\s*|\s*(?:₹|inr|rs\.?)$", re.I)
_PRICE = re.compile(
    r"(\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.(\d{1,2}))?"
)


def _money(text: str) -> tuple[int, int]:
    """Return magnitude in paise and explicit sign (-1, +1 or 0 for unsigned)."""
    if text.lower() in {"", "-", "—", "na", "n/a"}:
        return 0, 0
    text = _CURRENCY.sub("", text)
    sign = 0
    if text.startswith("(") and text.endswith(")"):
        sign, text = -1, text[1:-1].strip()
    elif text.startswith(("-", "−", "+")):
        sign, text = (1 if text[0] == "+" else -1), text[1:].strip()
    number = _PRICE.fullmatch(_CURRENCY.sub("", text))
    if not number or len(number[1].replace(",", "")) > 12:
        raise ValueError("Enter a rupee amount with at most two decimal places.")
    return int(number[1].replace(",", "")) * 100 + int(
        (number[2] or "").ljust(2, "0")
    ), sign


def _amount(fields: dict[str, str], mapping: dict[str, str], reverse: bool) -> int:
    if mapping.get("amount"):
        value, sign = _money(fields["amount"])
        if mapping.get("direction"):
            direction = re.sub(r"[^a-z]", "", fields["direction"].lower())
            if direction in {
                "dr",
                "d",
                "debit",
                "debited",
                "withdrawal",
                "out",
                "expense",
                "paid",
                "sent",
            }:
                expected = -1
            elif direction in {
                "cr",
                "c",
                "credit",
                "credited",
                "deposit",
                "in",
                "income",
                "received",
            }:
                expected = 1
            else:
                raise ValueError("Unknown transaction type. Use DR or CR.")
            if sign and sign != expected:
                raise ValueError("Signed amount conflicts with DR/CR.")
            return expected * value
        return value * (sign or 1) * (-1 if reverse else 1)
    debit, debit_sign = _money(fields["debit"])
    credit, credit_sign = _money(fields["credit"])
    if debit and credit:
        raise ValueError("Both debit and credit contain an amount.")
    if (debit and debit_sign == 1) or (credit and credit_sign == -1):
        raise ValueError("Signed amount conflicts with debit/credit column.")
    return credit - debit


def parse_rows(
    frame: pd.DataFrame,
    mapping: dict[str, str],
    account: str,
    source: str,
    dayfirst: bool = True,
    reverse: bool = False,
) -> tuple[pd.DataFrame, list[str]]:
    """Normalize valid transactions, keeping their source evidence for review.

    reverse applies only to signed amounts, e.g. cards that show charges as positive.
    Errors contain record numbers and explanations, never personal values.
    """
    valid, errors = [], []
    mapping = {key: mapping.get(key, "") for key in _ALIASES}
    chosen = [col for col in mapping.values() if col]
    split = mapping["debit"] or mapping["credit"]
    if not account.strip() or not source.strip():
        errors.append("Enter the account and statement name.")
    if not mapping["date"] or not mapping["description"]:
        errors.append("Choose the date and description columns.")
    if not (mapping["amount"] or split):
        errors.append("Choose amount or the debit and credit columns.")
    if split and (mapping["amount"] or mapping["direction"]):
        errors.append(
            "Use either debit/credit columns or an amount with optional DR/CR."
        )
    if len(set(chosen)) != len(chosen) or not set(chosen).issubset(frame.columns):
        errors.append("Select a different valid column for each field.")
    if errors:
        return pd.DataFrame(columns=RAW_COLUMNS), errors

    account, source = account.strip(), source.strip()
    if mapping["account"] and frame[mapping["account"]].str.strip().nunique() > 1:
        return pd.DataFrame(columns=RAW_COLUMNS), [
            "This statement has multiple account IDs. Split it into one file per account."
        ]
    if bool(mapping["start"]) != bool(mapping["end"]):
        return pd.DataFrame(columns=RAW_COLUMNS), [
            "Map both statement dates or leave both unused."
        ]
    for record, row in enumerate(frame.fillna("").to_dict("records"), start=2):
        fields = {
            field: str(row[col]).strip() if col else ""
            for field, col in mapping.items()
        }
        try:
            if fields["currency"].casefold() not in {"", "inr", "rs", "rs.", "\u20b9"}:
                raise ValueError("Non-INR currency. Supply INR transactions only.")
            if fields["status"].casefold() not in {
                "",
                "success",
                "successful",
                "completed",
                "paid",
                "settled",
                "processed",
            }:
                raise ValueError(
                    "Unconfirmed payment status. Check the completed export."
                )
            when = _date(fields["date"], dayfirst)
            value = _amount(fields, mapping, reverse)
            balance = None
            if fields["balance"].lower() not in ("", "-", "—", "na", "n/a"):
                mag, sign = _money(fields["balance"])
                balance = mag * (sign or 1)
            start = _date(fields["start"], dayfirst) if fields["start"] else when
            end = _date(fields["end"], dayfirst) if fields["end"] else when
            if not start <= when <= end:
                raise ValueError("Transaction outside statement dates.")
            if not value:
                raise ValueError("Missing or zero amount.")
            if not fields["description"]:
                raise ValueError("Missing description.")
        except ValueError as exc:
            errors.append(f"Row {record}: {exc}")
            continue
        evidence = json.dumps(row, ensure_ascii=False, default=str)
        key = json.dumps([account, source, record, evidence], ensure_ascii=False)
        uid = hashlib.sha256(key.encode()).hexdigest()[:24]
        valid.append(
            (
                uid,
                when,
                fields["description"],
                value,
                account,
                source,
                fields["reference"],
                record,
                evidence,
                balance,
                start,
                end,
            )
        )
    parsed = pd.DataFrame(valid, columns=RAW_COLUMNS)
    parsed["incomplete"] = bool(errors)
    return parsed, errors


def account_hint(frame, mapping, filename):
    """Stable label across filenames. Do not expose full account numbers in charts."""
    col = mapping.get("account")
    if col and frame[col].nunique() == 1:
        token = re.sub(r"[^a-z0-9]", "", str(frame[col].iloc[0]).casefold())
        if token:
            return (
                "Account •"
                + token[-4:]
                + " · "
                + hashlib.sha256(token.encode()).hexdigest()[:6]
            )
    from pathlib import Path

    return Path(filename).stem.strip().upper()
