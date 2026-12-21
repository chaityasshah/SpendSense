"""Regression tests based on the original architecture audit."""

from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from spendsense import analysis, classify, demo, ledger
from spendsense.benchmark import evaluate_pairs
from spendsense.forecast import forecast
from spendsense.imports import account_hint


@pytest.fixture(scope="module")
def model():
    return classify.load_model()


def parse(text, name="one.csv"):
    frame = ledger.read_csv(text.encode())
    mapping = ledger.suggest_mapping(frame)
    return ledger.parse_rows(frame, mapping, account_hint(frame, mapping, name), name)


def reports(raw, model):
    df = analysis.reviewed(analysis.prepare(raw, model), [])
    history, categories = analysis.summaries(df)
    return df, history, forecast(analysis.coverage(df, categories))


def test_account_and_balance_across_renamed_exports(model):
    data = "Date,Description,Amount,Reference,Account No,Running Balance\n2026-06-01,Swiggy,-450,TR1,00112233,-9.50"
    a, _ = parse(data)
    b, _ = parse(data + "\n2026-06-30,Uber,-100,R2,00112233,-109.50", "second.csv")
    df, summary, _ = reports(pd.concat([a, b]), model)
    assert df.account.nunique() == 1
    assert "00112233" not in df.account.iloc[0]
    assert a.balance.iloc[0] == -950
    assert df.kind.eq("duplicate").sum() == 1
    assert summary.spend.iloc[0] == 550


def test_conflicting_merchants_are_not_silently_merged(model):
    a, _ = parse(
        "Date,Description,Amount,Reference\n2026-06-01,Swiggy,-450,TR1\n2026-06-01,DMart,-450,TR1"
    )
    df, _, _ = reports(a, model)
    assert df.spent.sum() == 900
    assert df.flag.eq("duplicate").sum() == 1


def test_renamed_file_missing_account_gets_review():
    data = "Date,Narration,Amount,Reference\n2026-06-01,Swiggy,-450,TR1"
    a, _ = parse(data)
    b, _ = parse(data, "two.csv")
    df = ledger.reconcile(pd.concat([a, b]))
    assert df.flag.tolist() == ["", "duplicate"]


def test_no_forecast_from_one_day_or_gaps(model):
    a, _ = parse("Date,Narration,Amount\n2026-06-01,Swiggy,-450")
    assert reports(a, model)[2]["total"] is None
    b, _ = parse("Date,Narration,Amount\n2026-06-30,Swiggy,-450", "two.csv")
    b["account"] = a.account.iloc[0]
    assert reports(pd.concat([a, b]), model)[2]["total"] is None


def test_declared_coverage_and_skipped_rows(model):
    data = "Date,Narration,Amount,Statement Start,Statement End\n2026-06-10,Swiggy,-450,2026-06-01,2026-06-30"
    a, _ = parse(data)
    assert reports(a, model)[2]["total"] == 450
    b, errors = parse(data + "\n2026-07-12,Uber,-450,2026-06-01,2026-06-30")
    assert errors and reports(b, model)[2]["total"] is None


def test_transfer_review_and_reverse(model):
    a, _ = parse("Date,Narration,Amount\n2026-06-10,NEFT,-450")
    b, _ = parse("Date,Narration,Amount\n2026-06-10,Deposit,450", "two.csv")
    base = analysis.prepare(pd.concat([a, b]), model)
    confirm = (a.id.iloc[0], "transfer", "Other")
    paired = analysis.reviewed(base, [confirm])
    assert paired.kind.eq("transfer").all() and paired.spent.sum() == 0
    reverse = (b.id.iloc[0], "income", "Other")
    result = analysis.reviewed(base, [confirm, reverse])
    assert result.spent.sum() == 450 and result.earned.sum() == 450


def test_model_on_demo_and_reproducible_forecasts(model):
    rows = demo.demo_history(pd.Period("2026-11"))
    rows["demo_category"] = "Bogus"
    df, history, f = reports(rows, model)
    assert "Bogus" not in df.category.values
    assert len(history) == 36 and df.account.nunique() == 4
    assert df.loc[df.kind == "expense", "confidence"].notna().all()
    assert f["is_holdout"] and len(f["backtest"]) == 6
    assert sum(f["breakdown"].values()) == pytest.approx(f["total"])


def test_benchmark_includes_misses():
    for item in evaluate_pairs():
        assert item["True matches"] == 3
        assert item["False matches"] == 0
        assert item["Missed"] == 1
        assert item["Precision"] == 1 and item["Recall"] == 0.75


def test_session_isolation_and_clear():
    path = str(Path("app.py").resolve())
    first = AppTest.from_file(path, default_timeout=30).run()
    second = AppTest.from_file(path, default_timeout=30).run()
    uid = first.session_state["base"].query("flag=='duplicate'").id.iloc[0]
    first.session_state["actions"] = [(uid, "duplicate", "Dining")]
    first.run()
    second.run()
    assert not first.exception and not second.exception
    assert second.session_state["actions"] == []
    assert (
        second.session_state["current"].spent.sum()
        - first.session_state["current"].spent.sum()
        == 450
    )
    next(b for b in first.button if b.label == "Clear session").click().run()
    assert "current" not in first.session_state
    second.run()
    assert not second.exception and "current" in second.session_state
