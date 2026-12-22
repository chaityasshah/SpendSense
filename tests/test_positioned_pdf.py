"""Independent of provider names. Optional third-party development pairs are local only."""

import csv
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from reportlab.pdfgen.canvas import Canvas

from spendsense import ledger, statements


def imported(data):
    frame = statements.read_statement(data, "pdf")
    rows, errors = ledger.parse_rows(
        frame, ledger.suggest_mapping(frame), "Test", "test.pdf"
    )
    assert not errors
    assert not statements.checks(frame, rows, errors)
    return rows


@pytest.mark.parametrize(
    "stem", ["astra-premier-checking-jan-2026", "meridian-salary-account-feb-2026"]
)
def test_development_pdf(stem):
    base = Path("samples_thirdparty") / stem
    if not base.with_suffix(".pdf").exists():
        pytest.skip("Local development pair unavailable")
    with base.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as key:
        expected = list(csv.DictReader(key))
    rows = imported(base.with_suffix(".pdf").read_bytes())
    assert len(rows) == len(expected)
    for row, item in zip(rows.itertuples(), expected, strict=True):
        amount = Decimal(item["deposit"] or 0) - Decimal(item["withdrawal"] or 0)
        matches = [
            row.date.strftime("%d-%m-%Y") == item["date"],
            row.description == item["description"],
            row.amount == amount * 100,
            row.balance == Decimal(item["balance"]) * 100,
        ]
        assert all(matches)


def grid(pages=1):
    buf = BytesIO()
    doc = Canvas(buf)
    doc.drawString(30, 760, "Transaction history")
    doc.drawString(30, 730, "Opening balance")
    doc.drawString(30, 710, "INR 300.00")
    doc.drawString(300, 730, "Closing balance")
    doc.drawString(300, 710, "INR 279.95")
    for x, h, a, b in [
        (40, "Txn Date", "14-01-2026", "15-01-2026"),
        (155, "Narration", "Corner", "Credit"),
        (320, "Debit", "30.05", ""),
        (410, "Credit", "", "10.00"),
        (490, "Balance", "269.95", "279.95"),
    ]:
        doc.drawString(x, 640, h)
        doc.drawString(x, 596, a)
        doc.drawString(x, 550, b)
    doc.drawString(155, 584, "Shop")
    doc.drawString(40, 28, f"Page 1 of {pages}")
    doc.save()
    return buf.getvalue()


def test_generic_shifted_columns():
    rows = imported(grid())
    assert rows.amount.tolist() == [-3005, 1000]
    assert rows.description.tolist() == ["Corner Shop", "Credit"]


def test_missing_grid_page():
    with pytest.raises(ValueError, match="page"):
        imported(grid(2))


def test_grid_privacy(tmp_path, monkeypatch, caplog, capsys):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    imported(grid())
    with pytest.raises(ValueError, match="page"):
        imported(grid(2))
    assert "Corner" not in caplog.text + "".join(capsys.readouterr())
    assert not any(f.is_file() for f in tmp_path.rglob("*"))
