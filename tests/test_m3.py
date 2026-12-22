"""M3 pass tests. Every example is synthetic."""

import hashlib

import pandas as pd
import pytest

from scripts.import_fixtures import MESSY, SIGNED, excel, layouts, pdf
from spendsense import classify, ledger, workspace


def parse(data, suffix="csv", **kwargs):
    from spendsense.statements import checks, read_statement

    frame = read_statement(data, suffix, **kwargs)
    mapping = ledger.suggest_mapping(frame)
    rows, errors = ledger.parse_rows(
        frame,
        mapping,
        "Main",
        "Test." + suffix,
        ledger.infer_dayfirst(frame, mapping["date"]) is not False,
    )
    rows["statement"] = hashlib.sha256(data).hexdigest()
    return rows, errors, checks(frame, rows, errors)


@pytest.mark.parametrize(
    "name,ext,data,opts", list(layouts()), ids=[x[0] for x in layouts()]
)
def test_equivalence(name, ext, data, opts):
    rows, errors, warnings = parse(data, ext, **opts)
    assert not errors and not warnings
    assert rows.description.tolist() == ["Test market", "Test credit"]
    assert rows.date.dt.strftime("%Y-%m-%d").tolist() == ["2025-01-14", "2025-01-15"]
    assert rows.amount.tolist() == [-45007, 10001]
    assert rows.reference.tolist() == ["000123456789", "000123456790"]
    assert rows.amount.sum() == -35006
    if ext == "pdf":
        assert rows.covered_from.min() == pd.Timestamp("2025-01-01")


def test_messy():
    rows, errors, _warnings = parse(MESSY.encode())
    assert len(rows) == 2 and len(errors) == 1 and rows.incomplete.all()
    assert parse(excel(), "xlsx", sheet=1)[0].amount.sum() == -35006
    assert (
        "balance" in str(parse(SIGNED.replace("649.94", "649.92").encode())[2]).lower()
    )
    for field, value in [("Currency", "USD"), ("Status", "Failed")]:
        rows, errors, _ = parse(
            f"Date,Description,Amount,{field}\n2025-01-01,A,5,{value}".encode()
        )
        assert rows.empty and errors


@pytest.mark.parametrize(
    "kwargs,reason",
    [
        ({"password": "Secret"}, "password"),
        ({"pages": 1}, "page"),
        ({"blank": True}, "scanned"),
        ({"unknown": True}, "template"),
        ({"count": 3}, "summary"),
        ({"debits": "450.01"}, "summary"),
    ],
)
def test_invalid_pdf(kwargs, reason, caplog):
    for password in ("", "WrongSecret"):
        with pytest.raises(ValueError, match=reason):
            parse(pdf(**kwargs), "pdf", password=password)
    assert "Secret" not in caplog.text


@pytest.mark.parametrize("ext", ["pdf", "xlsx"])
def test_corrupt(ext, caplog):
    with pytest.raises(ValueError, match="corrupt"):
        parse(b"PrivateMarker", ext)
    assert "PrivateMarker" not in caplog.text


def test_overlap_and_password():
    model = classify.load_model()
    book = None
    for name, ext, data, opts in layouts():
        if name in {"Signed", "Google Pay", "Encrypted bank"}:
            raw, _, _ = parse(data, ext, **opts)
            for _ in range(2):
                book = workspace.stage(book, raw, model)
                assert book.current.transaction_id.nunique() == 2
                assert round(book.current.spent.sum() * 100) == 45007
                assert round(book.current.earned.sum() * 100) == 10001
    assert "SyntheticSecret" not in str(workspace.dump(book))


def test_earlier_only():
    from scripts.rolling_evidence import demo_history, rolling

    history = demo_history()
    original = rolling(history)
    assert len(original) == 25
    history.iloc[11:] += 50000
    pd.testing.assert_series_equal(original.iloc[0, :-1], rolling(history).iloc[0, :-1])


def test_import_privacy(tmp_path, monkeypatch, caplog, capsys):
    import pickle
    import tempfile

    secret = "PdfPassMarker981"
    sample = pdf(password=secret)
    spreadsheet = excel()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    model = classify.load_model()
    for data, ext, opts in [
        (sample, "pdf", {"password": secret}),
        (spreadsheet, "xlsx", {"sheet": 1}),
    ]:
        raw, errors, warnings = parse(data, ext, **opts)
        assert not errors and not warnings
        book = workspace.stage(None, raw, model)
        assert secret.encode() not in pickle.dumps(book)
        assert secret not in str(workspace.dump(book))
    for marker in [secret, "Test market", "000123456789"]:
        assert marker.encode() not in pickle.dumps(model)
        assert marker not in caplog.text + "".join(capsys.readouterr())
        assert all(
            marker.encode() not in p.read_bytes()
            for p in tmp_path.rglob("*")
            if p.is_file()
        )


def test_header_override_currency_and_large_total():
    from spendsense.statements import read_statement

    data = ("Intro\n" * 51 + SIGNED).encode()
    assert parse(data, header=52)[0].amount.sum() == -35006
    with pytest.raises(ValueError, match="INR"):
        read_statement(SIGNED.replace("Amount", "Amount (USD)").encode(), "csv")
    assert "Large total" in str(parse(SIGNED.replace("450.07", "10000000").encode())[2])


def test_reverse_order_balance():
    header, debit, credit = SIGNED.splitlines()
    assert not parse(f"{header}\n{credit}\n{debit}".encode())[2]
