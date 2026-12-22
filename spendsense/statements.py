"""Local-only adapters. Never cache documents, passwords or extracted rows."""

import csv
import logging
import re
from datetime import datetime
from io import BytesIO, StringIO
from zipfile import ZipFile

import pandas as pd

from .imports import MAX_BYTES, MAX_ROWS, _money, read_csv, suggest_mapping

# Library diagnostics can include document bytes. Return reviewed messages instead.
_pdf_log = logging.getLogger("pypdf")
_pdf_log.addHandler(logging.NullHandler())
_pdf_log.propagate = False


class Problem(ValueError):
    """Only fixed, user-safe messages may cross the parser boundary."""


def _bound(data):
    if not data or len(data) > MAX_BYTES:
        raise Problem("Choose a non-empty statement up to 5 MiB.")


def _workbook(data):
    from openpyxl import load_workbook

    _bound(data)
    try:
        with ZipFile(BytesIO(data)) as z:
            if (
                len(z.infolist()) > 500
                or sum(i.file_size for i in z.infolist()) > 32 * 1024**2
            ):
                raise Problem("Workbook too large. Export one sheet as UTF-8 CSV.")
        return load_workbook(
            BytesIO(data), read_only=True, data_only=True, keep_links=False
        )
    except Problem:
        raise
    except Exception:  # noqa: BLE001 - never propagate third-party errors with statement values
        raise Problem(
            "Workbook corrupt or encrypted. Save an unlocked .xlsx or CSV."
        ) from None


def sheets(data):
    book = _workbook(data)
    try:
        if not book.worksheets:
            raise Problem("No worksheet found. Choose another workbook.")
        return [sheet.title for sheet in book.worksheets]
    finally:
        book.close()


def _excel(data, sheet):
    book = _workbook(data)
    try:
        ws = book.worksheets[sheet]
        if (ws.max_column or 0) > 100 or (ws.max_row or 0) > MAX_ROWS + 100:
            raise Problem("Select a smaller sheet with up to 100 columns.")
        out = StringIO()
        writer = csv.writer(out)
        ws.reset_dimensions()
        for n, row in enumerate(ws.iter_rows(values_only=True)):
            if n >= MAX_ROWS + 100 or len(row) > 100 or out.tell() > MAX_BYTES:
                raise Problem("Sheet too large. Split the statement and retry.")
            writer.writerow(
                [v.date().isoformat() if isinstance(v, datetime) else v for v in row]
            )
        return out.getvalue()
    except Problem:
        raise
    except Exception:  # noqa: BLE001 - never propagate third-party errors with statement values
        raise Problem(
            "Sheet corrupt or missing. Check the sheet number or save as CSV."
        ) from None
    finally:
        book.close()


def _table(text, header):
    lines = text.splitlines(keepends=True)
    if not header:
        header = 1
        for n, line in enumerate(lines[:50], 1):
            delim = max(",;\t|", key=line.count)
            if not 2 <= line.count(delim) < 100:
                continue
            cols = next(csv.reader([line], delimiter=delim))
            m = suggest_mapping(pd.DataFrame(columns=cols))
            if m["date"] and (m["amount"] or m["debit"] or m["credit"]):
                header = n
                break
    if not 1 <= header <= len(lines):
        raise Problem("Choose the row containing the column headings.")
    try:
        frame = read_csv("".join(lines[header - 1 :]).encode())
    except ValueError as exc:
        raise Problem(str(exc) + " Check the header row.") from None
    frame.attrs["header"] = header
    return frame


def _paise(text):
    mag, sign = _money(text)
    return mag * (sign or 1)


def _pdf(data, password):
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted and (not password or not reader.decrypt(password)):
        raise Problem("Missing or wrong PDF password. Enter it locally and try again.")
    if not 1 <= len(reader.pages) <= 100:
        raise Problem(
            "Check the missing pages or split this PDF into at most 100 pages."
        )
    from .pdf_grid import GridError, read_grid

    first = reader.pages[0].extract_text().strip().splitlines()
    if first and not (
        re.fullmatch(
            r"(?:bank|card|credit card) statement", first[0].strip(), re.IGNORECASE
        )
        and any(
            re.match(
                r"(?:Date|Txn Date|Transaction Date)\s*(?:\||\s{2,})",
                line.strip(),
                re.IGNORECASE,
            )
            for line in first
        )
    ):
        try:
            return read_grid(reader)
        except GridError as exc:
            raise Problem(str(exc)) from None
    records = []
    columns = None
    meta = {}
    summary = None
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text()
        if not text.strip():
            raise Problem(
                "Unsupported scanned or image-only page. Use local Scan receipts for simple signed tables, or supply a text PDF or CSV."
            )
        if len(text) > 500000:
            raise Problem("Oversized PDF page. Try CSV.")
        lines = [line.rstrip() for line in text.splitlines() if line.strip()]
        if not re.fullmatch(
            r"(?:bank|card|credit card) statement", lines[0].strip(), re.IGNORECASE
        ):
            raise Problem(
                "Unknown PDF template. Use CSV or Excel with one row per payment."
            )
        if lines[-1].strip() != f"Page {number} of {len(reader.pages)}":
            raise Problem(
                "Incomplete or out-of-order page numbers. Download all pages again."
            )
        started = False
        before = len(records)
        for raw in lines[1:-1]:
            line = raw.strip()
            if found := re.fullmatch(
                r"Summary:\s*(\d+) rows\s*\|\s*Debits:\s*([\d,.]+)\s*\|\s*Credits:\s*([\d,.]+)",
                line,
                re.IGNORECASE,
            ):
                if summary or number != len(reader.pages) or raw != lines[-2]:
                    raise Problem(
                        "Unexpected PDF summary. Download the complete statement."
                    )
                summary = (int(found[1]), _paise(found[2]), _paise(found[3]))
                continue
            if found := re.fullmatch(
                r"(Opening balance|Closing balance|Statement period|Currency):\s*(.+)",
                line,
                re.IGNORECASE,
            ):
                key = found[1].lower()
                if meta.setdefault(key, found[2]) != found[2]:
                    raise Problem(
                        "Conflicting PDF metadata. Export one statement at a time."
                    )
                continue
            cells = [
                v.strip() for v in re.split(r"\|" if "|" in line else r"\s{2,}", line)
            ]
            if not started:
                m = suggest_mapping(pd.DataFrame(columns=cells))
                if (
                    not (
                        m["date"]
                        and m["description"]
                        and (m["amount"] or m["debit"] or m["credit"])
                    )
                    or (columns and cells != columns)
                    or len(cells) != len(set(cells))
                ):
                    raise Problem(
                        "Unknown PDF table template. Use CSV with matching headers."
                    )
                columns = cells
                desc = cells.index(m["description"])
                started = True
            elif len(cells) == len(columns):
                records.append(cells)
            elif (
                len(cells) == 1
                and raw.startswith(" ")
                and len(records) > before
                and not re.match(r"\d", line)
            ):
                records[-1][desc] += " " + line
            else:
                raise Problem(
                    "Partial PDF row or unknown template. Export a complete CSV."
                )
        if len(records) == before or len(records) > MAX_ROWS:
            raise Problem("Missing page data or over 20,000 rows. Check the export.")
    if not summary:
        raise Problem("Missing PDF summary. Export all pages or use CSV.")
    if meta.get("currency", "INR").upper() != "INR":
        raise Problem("Only INR statements are supported.")
    frame = pd.DataFrame(records, columns=columns)
    if "statement period" in meta:
        start, end = re.split(
            r"\s+to\s+", meta["statement period"], flags=re.IGNORECASE
        )
        frame["Statement Start"] = start
        frame["Statement End"] = end
    frame.attrs["summary"] = summary
    for field in ("opening balance", "closing balance"):
        if field in meta:
            frame.attrs[field] = _paise(meta[field])
    return frame


def read_statement(data, suffix, *, sheet=0, header=0, password=""):
    _bound(data)
    ext = suffix.lower().lstrip(".")
    try:
        if ext == "pdf":
            frame = _pdf(data, password)
        elif ext in {"csv", "xlsx"}:
            frame = _table(
                _excel(data, sheet) if ext == "xlsx" else data.decode("utf-8-sig"),
                header,
            )
        else:
            raise Problem("Choose a CSV, .xlsx or text PDF statement.")
        if any(
            re.search(r"\b(?:usd|eur|gbp|aed|jpy|cad|aud)\b|[$€£]", c, re.IGNORECASE)
            for c in frame.columns
        ):
            raise Problem("Non-INR heading detected. Supply INR amounts only.")
        return frame
    except Problem:
        raise
    except Exception:  # noqa: BLE001 - never propagate third-party errors with statement values
        raise Problem(
            "File corrupt or unsupported. Download a fresh copy or use UTF-8 CSV."
        ) from None


def checks(frame, rows, errors):
    """Reconcile before stage(). Never silently import a partial PDF."""
    if frame.attrs.get("positioned") and errors:
        raise Problem(
            "Incomplete PDF rows. Check date order and amounts or supply a complete CSV."
        )
    warnings = []
    debit = -int(rows.amount.clip(upper=0).sum())
    credit = int(rows.amount.clip(lower=0).sum())
    meta = frame.attrs
    if "summary" in meta and (errors or meta["summary"] != (len(rows), debit, credit)):
        raise Problem(
            "PDF summary mismatch. Check rejected rows, signs, page count and totals. Use CSV if needed."
        )
    if rows.empty:
        return warnings
    if max(debit, credit) >= 1000000000:
        warnings.append("Large total (at least INR 1 crore). Verify units and signs.")
    if (
        "opening balance" in meta
        and "closing balance" in meta
        and meta["opening balance"] + credit - debit != meta["closing balance"]
    ):
        warnings.append(
            "Opening and closing balances conflict with the payment totals."
        )
    if rows.balance.notna().any():

        def consistent(r):
            if not r.date.is_monotonic_increasing or r.balance.isna().any():
                return False
            if (
                "opening balance" in meta
                and r.balance.iloc[0] - r.amount.iloc[0] != meta["opening balance"]
            ):
                return False
            if (
                "closing balance" in meta
                and r.balance.iloc[-1] != meta["closing balance"]
            ):
                return False
            return r.balance.diff().iloc[1:].eq(r.amount.iloc[1:]).all()

        if not (consistent(rows) or consistent(rows.iloc[::-1])):
            warnings.append(
                "Running balance conflict or missing value. Check the row order, missing payments and signs."
            )
    return warnings
