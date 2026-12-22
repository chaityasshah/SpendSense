"""Compare generated layouts with an independently specified answer key."""

from scripts.import_fixtures import DIRECTION, MESSY, SIGNED, excel, layouts
from spendsense import ledger, statements

EXPECTED = [
    ("2025-01-14", "Test market", -45007, "000123456789"),
    ("2025-01-15", "Test credit", 10001, "000123456790"),
]


def extract(ext, data, opts):
    frame = statements.read_statement(data, ext, **opts)
    mapping = ledger.suggest_mapping(frame)
    dayfirst = ledger.infer_dayfirst(frame, mapping["date"]) is not False
    rows, errors = ledger.parse_rows(
        frame, mapping, "Synthetic", "Fixture." + ext, dayfirst
    )
    warnings = statements.checks(frame, rows, errors)
    if warnings:
        raise ValueError("Unexpected reconciliation warning")
    return [
        (str(r.date.date()), r.description, r.amount, r.reference)
        for r in rows.itertuples()
    ], len(errors)


def report():
    lines = [
        "| Synthetic v1 layout | File | Exact rows | Exact totals (files) |",
        "|---|---|---:|---:|",
    ]
    for name, ext, data, opts in layouts():
        rows, rejected = extract(ext, data, opts)
        matches = sum(a == b for a, b in zip(rows, EXPECTED))
        totals = [sum(x[2] for x in rows if (x[2] < 0) == neg) for neg in (True, False)]
        lines.append(
            f"| {name} | {ext} | {matches}/{max(len(rows) + rejected, len(EXPECTED))} | {int(totals == [-45007, 10001])}/1 |"
        )
    cases = [
        ("csv", MESSY.encode(), {}),
        ("csv", ("Title\n\n" + SIGNED).encode(), {}),
        ("csv", DIRECTION.encode(), {}),
        ("xlsx", excel(), {"sheet": 1}),
    ]
    rejected = total = 0
    for ext, data, opts in cases:
        rows, n = extract(ext, data, opts)
        if rows != EXPECTED:
            raise ValueError("Unexpected messy fixture result")
        rejected += n
        total += len(rows) + n
    lines += [
        "",
        f"Messy set rejected {rejected}/{total} rows ({rejected / total:.1%}) across four files. All {total - rejected} valid rows matched.",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
