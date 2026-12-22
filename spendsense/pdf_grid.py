"""Read horizontal, positioned text tables using the page's own heading anchors."""

import itertools
import re
from bisect import bisect_right

import pandas as pd

from .imports import MAX_ROWS, _money, suggest_mapping

_DATE = re.compile(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{2,4}")
_PAGE = re.compile(r"\bPage\s*(\d+)\s*(?:of|/)\s*(\d+)", re.IGNORECASE)
_REQUIRED = {"date", "description", "balance", "debit", "credit"}


class GridError(ValueError):
    """Only prewritten messages may be displayed to the uploader."""


def _tokens(page):
    tokens = []

    def visitor(text, cm, tm, _font, _size):
        # Transform each baseline into page space. Ignore angled watermarks.
        if not text.strip() or abs(tm[0] * cm[1] + tm[1] * cm[3]) > 0.01:
            return
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        tokens.append((x, y, text.strip()))

    text = page.extract_text(visitor_text=visitor)
    if not text.strip():
        raise GridError("Unsupported scanned page. Export a text PDF or CSV.")
    if len(text) > 500000:
        raise GridError("Oversized PDF page. Supply a CSV.")
    return tokens


def _head(tokens):
    lines = {}
    for x, y, text in tokens:
        lines.setdefault(round(y), []).append((x, text))
    for y, line in sorted(lines.items(), reverse=True):
        if len(line) < len(_REQUIRED):
            continue
        names = [t for _, t in line]
        mapping = suggest_mapping(pd.DataFrame(columns=names))
        if all(mapping[k] for k in _REQUIRED):
            columns = sorted(
                (x, k) for x, t in line for k, v in mapping.items() if t == v
            )
            if len(columns) == len(line) and len({k for _, k in columns}) == len(
                columns
            ):
                return y, columns
    raise GridError("Unknown PDF template. Use CSV or Excel with one row per payment.")


def _money_string(value):
    value = "".join(value.split()).upper()
    if value.endswith(("DR", "CR")):
        value = ("-" if value.endswith("DR") else "") + value[:-2]
    return value


def _metadata(tokens, top, meta):
    for x, y, text in tokens:
        if y <= top:
            continue
        if re.search(
            r"\b(?:USD|EUR|GBP|CAD|AUD|AED|JPY)\b|[$\u20ac\u00a3]", text, re.IGNORECASE
        ):
            raise GridError("Only INR statements are supported.")
        field = text.lower().strip(":")
        if field in {"opening balance", "closing balance"}:
            below = [(y - b, t) for a, b, t in tokens if abs(a - x) < 4 and top < b < y]
            if below:
                amount, sign = _money(_money_string(min(below)[1]))
                value = amount * (sign or 1)
                if meta.setdefault(field, value) != value:
                    raise GridError(
                        "Conflicting balance metadata. Check statement pages."
                    )
        period = re.fullmatch(
            r"(\d{2}-\d{2}-\d{4})\s+to\s+(\d{2}-\d{2}-\d{4})", text, re.IGNORECASE
        )
        if period and meta.setdefault("period", period.groups()) != period.groups():
            raise GridError("Conflicting statement periods. Check the page order.")


def read_grid(reader):
    records = []
    meta = {}
    for number, page in enumerate(reader.pages, 1):
        tokens = _tokens(page)
        top, columns = _head(tokens)
        footers = [(y, m) for _, y, t in tokens if (m := _PAGE.search(t))]
        if len(footers) != 1 or tuple(map(int, footers[0][1].groups())) != (
            number,
            len(reader.pages),
        ):
            raise GridError("Missing or out-of-order PDF page. Download all pages.")
        _metadata(tokens, top, meta)
        starts = [x for x, _ in columns]
        fields = [k for _, k in columns]
        cells = {k: [] for k in fields}
        for x, y, text in tokens:
            if footers[0][0] + 2 < y < top - 2:
                col = bisect_right(starts, x + 2) - 1
                if col >= 0:
                    cells[fields[col]].append((-y, text))
        dates = sorted(cells["date"])
        if not dates or any(not _DATE.fullmatch("".join(t.split())) for _, t in dates):
            raise GridError("Incomplete PDF date column. Check page layout or use CSV.")
        # Descriptions may start slightly above a centred date and wrap below it.
        starts = [a for a, _ in dates]
        cuts = [a + 0.75 * (b - a) for a, b in itertools.pairwise(starts)]
        rows = [{k: [] for k in fields} for _ in dates]
        for field, values in cells.items():
            for y, text in sorted(values):
                rows[bisect_right(cuts, y)][field].append(text)
        for row in rows:
            record = {k: " ".join(v) for k, v in row.items()}
            for field in ("balance", "credit", "debit"):
                record[field] = _money_string(record[field])
            record["date"] = "".join(record["date"].split())
            if (
                not record["balance"]
                or not record["description"]
                or len(records) >= MAX_ROWS
            ):
                raise GridError(
                    "Missing PDF cells or oversized file. Supply a complete CSV."
                )
            records.append(record)
    frame = pd.DataFrame(records).fillna("")
    if "period" in meta:
        frame["Statement Start"], frame["Statement End"] = meta.pop("period")
    frame.attrs.update(meta, positioned=True)
    return frame
