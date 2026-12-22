"""Synthetic M4 regression cases. No benchmark holdout data."""

import pandas as pd
import pytest

from spendsense.recurring import detect


def charges(dates, names="Movie Club", amount=-50000):
    return pd.DataFrame(
        dict(
            date=pd.to_datetime(dates),
            description=names,
            kind="expense",
            amount=amount,
            category="Other",
        )
    )


def test_instalments_and_final_payment():
    names = [f"UPI/Orbit Bank EMI {i:02}/06" for i in (4, 5, 6)]
    (item,) = detect(charges(["2025-01-01", "2025-02-01", "2025-03-01"], names))
    assert item.kind == "instalment / recurring bill"
    assert item.next_date is None
    assert "Final instalment" in item.flags


def test_finance_hint_and_no_term_inference():
    dates = ["2025-01-06", "2025-02-06", "2025-03-06"]
    (item,) = detect(charges(dates, "City Finance"))
    assert item.kind == "instalment / recurring bill"
    assert "Term unknown" in item.flags
    assert detect(charges(dates, "Movie Club"))[0].kind == "Subscription"


@pytest.mark.parametrize(
    "dates,frequency",
    [
        (["2025-01-10", "2025-02-15", "2025-03-08", "2025-04-10"], "Monthly"),
        (["2025-01-03", "2025-01-12", "2025-01-15", "2025-01-24"], "Weekly"),
    ],
)
def test_early_late(dates, frequency):
    (item,) = detect(charges(dates))
    assert item.frequency == frequency


@pytest.mark.parametrize(
    "dates",
    [
        ["2025-01-01", "2025-01-04", "2025-01-07", "2025-01-10"],
        ["2025-01-01", "2025-01-23", "2025-02-14", "2025-03-08"],
        ["2025-01-01", "2025-02-12", "2025-02-17", "2025-04-17"],
    ],
)
def test_irregular(dates):
    assert not detect(charges(dates))


def test_overlapping_fixed_plans():
    one = charges(["2025-01-01", "2025-02-01", "2025-03-01"])
    two = charges(["2025-01-10", "2025-02-10", "2025-03-10"], amount=-20000)
    plans = detect(pd.concat([one, two]))
    assert {p.amount for p in plans} == {50000, 20000}
    assert len({p.key for p in plans}) == 2


def test_completed_emi_excluded_from_both_totals():
    from streamlit.testing.v1 import AppTest

    from spendsense import classify, ledger, workspace

    csv = "Date,Description,Amount,Reference\n" + "".join(
        f"2025-0{i}-05,Orbit Bank EMI {i:02}/03,-3000,E{i}\n"
        f"2025-0{i}-06,Netflix,-649,N{i}\n"
        for i in range(1, 4)
    )
    frame = ledger.read_csv(csv.encode())
    rows, errors = ledger.parse_rows(
        frame, ledger.suggest_mapping(frame), "Bank", "bank.csv"
    )
    assert not errors
    book = workspace.stage(None, rows, classify.load_model())
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    app.session_state["base"] = book.base
    app.session_state["book"] = book
    app.session_state["mode"] = "Local"
    app.session_state["page"] = "Subscriptions"
    app.run()
    assert not app.exception
    assert [m.value for m in app.metric] == ["\u20b9649", "\u20b97,788"]
    assert app.dataframe[1].value["Type"].item() == "instalment / recurring bill"
    assert app.dataframe[1].value["Expected"].item() == "Complete"
    assert app.session_state["current"].spent.sum() == 10947
