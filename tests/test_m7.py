"""Consent and retrieval acceptance tests. Synthetic records only."""

from datetime import date

import pytest

from spendsense import aggregator as aa
from spendsense import classify

START = date(2026, 6, 1)
END = date(2026, 6, 30)


@pytest.fixture(scope="module")
def model():
    return classify.load_model()


def pending():
    return aa.request(("HDFC", "ICICI"), START, END, now=100)


def test_invalid_scope():
    for accounts, start, end in [
        ((), START, END),
        (("Unknown",), START, END),
        (("HDFC",), END, START),
    ]:
        with pytest.raises(ValueError):
            aa.request(accounts, start, end, now=100)


def test_consent_lifecycle(model):
    request = pending()
    approved = request.decide(True, 101)
    denied = request.decide(False, 101)
    for grant in (request, denied, approved.revoke()):
        with pytest.raises(ValueError):
            grant.fetch(model, 102)
    with pytest.raises(ValueError):
        denied.decide(True, 103)
    with pytest.raises(ValueError):
        request.decide(True, request.expires)
    with pytest.raises(ValueError):
        approved.fetch(model, approved.expires)
    with pytest.raises(ValueError):
        approved.revoke().decide(True, 103)


def test_repeated_retrieval_and_outage(model):
    grant = pending().decide(True, 101)
    with pytest.raises(ConnectionError):
        grant.fetch(model, 102, outage=True)
    assert grant.book is None
    loaded = grant.fetch(model, 103)
    assert len(loaded.book.sources) == 10
    assert (loaded.book.current.kind == "transfer").sum() == 2
    assert (loaded.book.current.kind == "duplicate").sum() == 1
    assert loaded.book.current.spent.sum() == 4049
    again = loaded.fetch(model, 104)
    assert again.book is loaded.book
    with pytest.raises(ConnectionError):
        again.fetch(model, 105, outage=True)
    assert len(again.book.sources) == 10
    revoked = again.revoke()
    assert revoked.book is None
    with pytest.raises(ValueError):
        revoked.fetch(model, 106)


def test_scoped_dates_and_accounts(model):
    grant = aa.request(("ICICI",), date(2026, 6, 13), date(2026, 6, 13), now=100)
    rows = grant.decide(True, 101).fetch(model, 102).book.current
    assert len(rows) == 1 and rows.amount.item() == -60000
    assert rows.account.item() == "ICICI"
    assert rows.covered_from.item() == rows.covered_to.item()


def test_empty_and_reversed_scope(model):
    empty = aa.request(("HDFC",), date(2026, 6, 2), date(2026, 6, 2), 100)
    assert empty.decide(True, 101).fetch(model, 102).book is None
    with pytest.raises(ValueError):
        aa.request(("HDFC", "HDFC"), START, END, 100)


def test_simulation_isolation_and_reset():
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    path = str(Path("cloud_demo.py").resolve())
    first = AppTest.from_file(path, default_timeout=60).run()
    second = AppTest.from_file(path, default_timeout=60).run()

    def click(label, app=first):
        next(btn for btn in app.button if btn.label == label).click().run()
        assert not app.exception and not app.get("file_uploader")

    original = first.metric[1].value
    click("AA Simulation")
    click("Request Simulation consent")
    click("Deny Simulation access")
    assert not any("Fetch" in b.label for b in first.button)
    click("Start new Simulation")
    click("Request Simulation consent")
    click("Approve Simulation access")
    click("Fetch Simulation records")
    assert first.metric[0].value == "10"
    click("Fetch Simulation records")
    assert first.metric[0].value == "10"
    click("AA Simulation", second)
    assert "aa_simulation" not in second.session_state
    first.checkbox(key="aa_outage").check().run()
    click("Fetch Simulation records")
    assert first.error and first.metric[0].value == "10"
    click("Revoke Simulation access")
    assert not first.metric
    click("Start new Simulation")
    click("Request Simulation consent")
    click("Approve Simulation access")
    click("Expire Simulation now")
    assert first.session_state["aa_simulation"].state == "Expired"
    click("Overview")
    assert first.metric[1].value == original
    click("Clear session")
    assert "aa_simulation" not in first.session_state
