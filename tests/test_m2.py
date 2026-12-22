"""M2 acceptance examples. No personal data."""

import json
from dataclasses import replace

import pandas as pd
import pytest

from spendsense import classify, ledger


@pytest.fixture(scope="module")
def ws():
    from spendsense import workspace

    return workspace


@pytest.fixture(scope="module")
def model():
    return classify.load_model()


def statement(name, lines):
    data = "Date,Description,Amount,Reference\n" + "\n".join(
        "2026-06-01," + line for line in lines
    )
    frame = ledger.read_csv(data.encode())
    raw, errors = ledger.parse_rows(
        frame, ledger.suggest_mapping(frame), name, name + ".csv"
    )
    assert not errors
    return raw


def spend(book):
    df = book.current
    return -df.loc[df.kind.isin(["expense", "refund"]), "amount"].sum()


def test_coverage_cash_edit_undo_and_replace(ws, model):
    bank = statement("Bank", ["Card payment,-5000,C1", "Wallet load,-1000,W1"])
    book = ws.stage(None, bank, model)
    assert ws.unmatched(book.current) == 600000
    other = pd.concat(
        [
            statement("Card", ["Card payment,5000,C1", "Netflix,-649,N1"]),
            statement("Wallet", ["Wallet load,1000,W1", "Uber,-150,U1"]),
        ]
    )
    book = ws.stage(book, other, model)
    assert ws.unmatched(book.current) == 0 and spend(book) == 79900
    assert len(ws.stage(book, other, model).base) == 6
    cash = book.cash("2026-06-02", "Lunch", 25000, "Dining")
    assert spend(cash) == 104900
    edited = cash.cash("2026-06-02", "Lunch", 25005, "Dining", cash.history[-1][1])
    assert spend(edited) == 104905
    assert spend(edited.undo()) == 104900 and spend(cash.undo()) == 79900
    with pytest.raises(ValueError):
        ws.stage(None, bank.iloc[:0], model)
    candidate = ws.stage(None, bank, model)
    assert spend(cash) == 104900 and len(candidate.base) == 2


def test_restore_replay_and_privacy(ws, model, tmp_path, monkeypatch, caplog):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    raw = statement("Bank123456789", ["Swiggy,-450.07,", "Swiggy,-450.07,"])
    raw["password"] = "HiddenPassword"
    raw["raw_row"] = "RawUploadMarker"
    raw["receipt"] = "ReceiptImageMarker"
    book = ws.stage(None, raw, model)
    first, second = book.base.id
    book = book.review(second, "duplicate", "Dining").cash(
        "2026-06-01", "Cafe", 12345, "Dining"
    )
    book = replace(book, budgets={"Dining": 500005}, dismissed=["TestDismissal"])
    book = book.review(first, "expense", "Shopping")
    extra = statement("Bank123456789", ["Uber,-1.01,ABC"])
    book = ws.stage(book, extra, model)
    data = ws.dump(book)
    for marker in (
        "HiddenPassword",
        "RawUploadMarker",
        "ReceiptImageMarker",
        "123456789",
    ):
        assert marker.encode() not in data and marker not in caplog.text
    restored = ws.restore(data, model)
    assert spend(restored) == 57453
    assert restored.budgets == book.budgets and restored.dismissed == book.dismissed
    assert restored.history == book.history
    assert ws.dump(restored) == data
    assert restored.current.set_index("id").at[first, "category"] == "Shopping"
    assert restored.undo().current.set_index("id").at[first, "category"] == "Dining"
    assert spend(restored.undo().undo().undo()) == 90115
    assert not list(tmp_path.iterdir())


def test_reject_invalid_without_mutation(ws, model):
    book = ws.stage(None, statement("Bank", ["Cafe,-1.01,R"]), model)
    data = ws.dump(book)
    obj = json.loads(data)
    row = obj["sources"][0]
    for patch in (
        {"version": 2},
        {"sources": [row, row]},
        {"sources": [dict(row, amount=1.2)]},
        {"history": [["review", "missing", "expense", "Dining", ""]]},
        {"transactions": []},
        {"budgets": {"Dining": True}},
        {"password": "x"},
    ):
        with pytest.raises(ValueError):
            ws.restore(json.dumps(dict(obj, **patch)).encode(), model)
    with pytest.raises(ValueError):
        ws.restore(b"{", model)
    assert ws.dump(book) == data


def test_sample_append_and_cancel():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file("../app.py", default_timeout=30).run()

    def click(label):
        next(b for b in app.button if label in b.label).click().run()
        assert not app.exception

    click("Import data")
    click("Import and replace")
    click("Import data")
    assert any("Append" in b.label for b in app.button)
    click("Append")
    assert len(app.session_state["current"]) == 13
    assert app.session_state["current"].spent.sum() == 5798
    click("Import data")
    click("Cancel import")
    assert app.session_state["current"].spent.sum() == 5798


def test_append_requests_review_when_new_pair_contradicts_decision(ws, model):
    bank = statement("Bank", ["Card payment,-5000,C1"])
    book = ws.stage(None, bank, model)
    uid = book.base.id.item()
    book = book.review(uid, "expense", "Other")
    book = ws.stage(book, statement("Card", ["Card payment,5000,C1"]), model)
    assert book.current.set_index("id").at[uid, "flag"] == "transfer"
    assert ws.restore(ws.dump(book), model).current.flag.eq("transfer").any()
    assert book.review(uid, "transfer", "Other").current.kind.eq("transfer").all()


def test_app_reference_in_description_matches_explicit_reference(ws, model):
    a = statement("Bank", ["UPI/DR/123456789012/Swiggy,-450,"])
    b = statement("Bank", ["Paid to Swiggy,-450,123456789012"])
    book = ws.stage(ws.stage(None, a, model), b, model)
    assert spend(book) == 45000
    assert b"123456789012" not in ws.dump(book)


def test_cash_without_bank_statements(ws, model):
    book = ws.Book().cash("2026-06-01", "Cafe", 1155, "Dining")
    restored = ws.restore(ws.dump(book), model)
    assert spend(restored) == 1155
    assert restored.undo().replay()[0].empty


def test_snapshot_has_one_event_with_two_evidence_links(ws, model):
    bank = statement("Bank", ["UPI/Swiggy,-450,TR1"])
    app = statement("Bank", ["Paid to Swiggy,-450,TR1"])
    book = ws.stage(ws.stage(None, bank, model), app, model)
    obj = json.loads(ws.dump(book))
    assert len(obj["transactions"]) == 1
    assert set(obj["transactions"][0]["source_ids"]) == set(book.base.id)
    obj["transactions"][0]["source_ids"].pop()
    with pytest.raises(ValueError):
        ws.restore(json.dumps(obj).encode(), model)
