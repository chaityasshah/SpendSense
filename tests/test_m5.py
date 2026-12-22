"""M5 acceptance checks. Paise except for the existing forecast API."""

import json
from dataclasses import replace

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from spendsense import analysis, classify, ledger, workspace
from spendsense.forecast import forecast


@pytest.fixture
def daily():
    from spendsense import everyday

    return everyday


@pytest.fixture(scope="module")
def model():
    return classify.load_model()


def history(values):
    return pd.DataFrame(
        {"Dining": values},
        index=pd.period_range("2023-01", periods=len(values), freq="M"),
    )


def test_method_boundary_and_mae():
    assert forecast(history([10, 20, 30]))["total"] == 30
    assert forecast(history([10, 20]))["mae"] == 10
    assert forecast(history([10, 20, 30, 20]))["method"] == "Three-month average"
    assert forecast(history([10, 20, 30, 30]))["method"] == "Last month"
    assert forecast(history([10, 20, 30, 30, 30]))["total"] == 30
    for n in [4, 5, 6, 17, 18, 23, 24, 36]:
        result = forecast(history([10] * n))
        assert result["method"] == "Last month"
        assert ("Ridge regression" in result["validation_mae"]) == (n >= 18)
        assert result["is_holdout"] == (n >= 24)
        assert result["baseline_mae"] == result["mae"] == 0


def test_prediction_cannot_see_actual_or_future():
    data = history([10, 20, 30, 20, 80] * 7)
    before = forecast(data)
    data.iloc[-3:] = 99999
    after = forecast(data)
    assert (
        before["backtest"]
        .predicted.iloc[:4]
        .equals(after["backtest"].predicted.iloc[:4])
    )
    assert before["method"] == after["method"]
    assert set(before["method_mae"]) == {
        "Last month",
        "Three-month average",
        "Ridge regression",
    }
    assert before["method_mae"]["Last month"] == before["baseline_mae"]


def book(model):
    csv = b"""Date,Description,Amount,Reference,Statement Start,Statement End
2026-06-01,Swiggy,-4100,D1,2026-06-01,2026-06-20
2026-06-01,Swiggy,-4100,D1,2026-06-01,2026-06-20
2026-06-02,Self transfer,-100,T1,2026-06-01,2026-06-20"""
    frame = ledger.read_csv(csv)
    raw, errors = ledger.parse_rows(
        frame, ledger.suggest_mapping(frame), "Bank", "bank.csv"
    )
    assert not errors
    return workspace.stage(None, raw, model).review(raw.id.iloc[2], "transfer", "Other")


def test_budget_correction_rollover_and_overrun(daily, model):
    b = book(model)
    today = pd.Timestamp("2026-06-20")
    limits = {"Overall": 500000, "Dining": 500000, "Shopping": 400000}
    rows = daily.budgets(b.current, today, limits, (80, 100))
    overall = rows["Overall"]
    assert (overall.used, overall.remaining, overall.allowance, overall.status) == (
        82,
        90000,
        9000,
        "Warning",
    )
    assert rows["Dining"].spent == 410000
    moved = b.review(b.base.id.iloc[0], "expense", "Shopping")
    rows = daily.budgets(moved.current, today, limits, (85, 100))
    assert rows["Overall"].spent == 410000 and rows["Overall"].status == "On track"
    assert rows["Dining"].spent == 0 and rows["Shopping"].remaining == -10000
    assert rows["Shopping"].status == "Over budget" and rows["Shopping"].allowance == 0
    assert (
        daily.budgets(b.current, today, {"Overall": 410000}, (80, 100))[
            "Overall"
        ].status
        == "Limit reached"
    )
    assert (
        daily.budgets(b.current, pd.Timestamp("2026-07-01"), limits, (80, 100))[
            "Overall"
        ].spent
        == 0
    )


def test_period_coverage_no_income_and_net(daily, model):
    b = book(model)
    today = pd.Timestamp("2026-06-20")
    result = daily.summary(b.current, today, "This month")
    assert result["gross"] == result["net"] == 410000
    assert result["rate"] is None and result["savings"] == -410000
    assert result["pace"] == 615000
    assert daily.summary(b.current, today, "Today")["net"] == 0
    assert daily.summary(b.current, today, "This week")["net"] == 0
    later = pd.Timestamp("2026-06-23")
    assert daily.summary(b.current, later, "Today")["net"] is None
    partial = daily.summary(b.current, later, "This month")
    assert partial["stale"] and partial["pace"] is None
    df = b.current.copy()
    df.loc[df.kind == "transfer", ["kind", "amount"]] = ["refund", 10000]
    result = daily.summary(df, today, "This month")
    assert (result["gross"], result["refunds"], result["net"]) == (
        410000,
        10000,
        400000,
    )


def test_outlier_history_and_dismissal(daily):
    df = pd.DataFrame(
        {
            "id": list("abcdefgh"),
            "date": pd.date_range("2026-04-01", periods=8),
            "amount": [-10000, -10500, -9800, -10000, -10100, -9900, -10000, -90000],
            "merchant": "Cafe",
            "kind": "expense",
            "category": "Dining",
        }
    )
    assert not daily.unusual(df.iloc[[0, 1, 7]], [])
    (flag,) = daily.unusual(df, [])
    assert flag["id"] == "h" and flag["median"] == 10000 and flag["mad"] > 0
    assert not daily.unusual(df, ["h"])
    df.loc[7, "merchant"] = "New Cafe"
    assert daily.unusual(df, [])[0]["basis"] == "category"


def test_preferences_roundtrip(model):
    b = book(model)
    b = replace(
        b,
        budgets={"Overall": 500000, "Dining": 300001},
        thresholds=(70, 95),
        dismissed=[b.base.id.iloc[0]],
    )
    payload = workspace.dump(b)
    del b
    restored = workspace.restore(payload, model)
    assert restored.budgets == {"Overall": 500000, "Dining": 300001}
    assert restored.thresholds == (70, 95)
    assert restored.dismissed == [restored.base.id.iloc[0]]
    for bad in [[90, 80], [0, 99], [80, 101], [True, 100]]:
        with pytest.raises(ValueError):
            workspace.restore(
                json.dumps(dict(json.loads(payload), thresholds=bad)).encode(), model
            )


def test_plan_renewals_do_not_enter_forecast(model):
    csv = "Date,Description,Amount,Reference\n" + "".join(
        f"2025-0{i}-01,Netflix,-649,R{i}\n" for i in range(1, 7)
    )
    frame = ledger.read_csv(csv.encode())
    raw, _ = ledger.parse_rows(frame, ledger.suggest_mapping(frame), "Bank", "card.csv")
    original = workspace.stage(None, raw, model)
    for b in [original, original.decide("netflix", "Edited", 99900, "Monthly")]:
        result = forecast(analysis.summaries(b.current)[1])
        assert result["total"] == sum(result["breakdown"].values()) == 649


def test_overview_period_and_budgets_ui():
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    assert any(b.label == "Budgets" for b in app.button)
    assert any(r.label == "Overview period" for r in app.radio)
