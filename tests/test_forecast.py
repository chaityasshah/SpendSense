import numpy as np
import pandas as pd
import pytest

from spendsense.forecast import forecast


def history(**categories):
    frame = pd.DataFrame(categories)
    frame.index = pd.period_range("2023-01", periods=len(frame), freq="M")
    return frame


def test_empty_or_uncovered_latest_month_has_no_forecast():
    for data in (pd.DataFrame(), history(Food=[100] * 8 + [np.nan])):
        result = forecast(data)
        assert result["total"] is None
        assert not result["breakdown"]
        assert result["mae"] is None
        assert list(result["backtest"]) == ["month", "actual", "predicted", "baseline"]
        assert result["backtest"].empty


@pytest.mark.parametrize(
    "amounts,expected",
    [
        ([23.45], 23.45),
        ([10, 20], 20),
        ([0, 10, 10], 10),
        ([100, 50, 20, 30, 40], 40),
    ],
)
def test_short_histories_use_simple_estimates_only(amounts, expected):
    result = forecast(history(Food=amounts))
    assert result["total"] == expected
    assert not result["breakdown"]
    assert not result["is_holdout"]
    assert bool(result["validation_mae"]) == (len(amounts) >= 4)


def test_explicit_and_omitted_missing_months_break_history_but_zeros_count():
    data = history(Food=[500] * 9 + [np.nan, 0, 10, 20])
    for sample in (data, data.dropna().sort_index(ascending=False)):
        result = forecast(sample)
        assert result["months"] == 3
        assert result["total"] == 20
        assert result["target_month"] == "2024-02"
        assert "gap" in result["note"]


def test_actual_zero_expenses_are_covered_and_not_eligible_for_a_category():
    result = forecast(history(Food=[0] * 36))
    assert result["months"] == 36
    assert result["total"] == result["mae"] == 0
    assert result["breakdown"] == {}
    assert result["method"] == "Last month"


def test_sparse_expenses_are_only_in_the_remainder():
    data = history(
        Groceries=[4500] * 6,
        Food=[3200] * 6,
        Transport=[2000] * 6,
        Travel=[0] * 5 + [2300],
    )
    result = forecast(data)
    assert result["total"] == 12000
    assert result["breakdown"] == {
        "Groceries": 4500,
        "Food": 3200,
        "Transport": 2000,
        "Remaining estimated spending": 2300,
    }
    assert result["category_mae"] == {"Groceries": 0, "Food": 0, "Transport": 0}


def test_exactly_25_percent_error_passes_but_one_extra_paisa_fails():
    # Three rolling errors are 0, 0 and 100 against 400 rupees of spending.
    result = forecast(history(Food=[100] * 5 + [200]))
    assert result["breakdown"] == {"Food": 200}
    assert result["category_mae"] == {"Food": 33.33}
    assert forecast(history(Food=[100] * 5 + [200.01]))["breakdown"] == {}


def test_no_breakdown_when_reliable_category_exceeds_total():
    data = history(Food=[100] * 5 + [160], Other=[30, 0] * 3)
    result = forecast(data)
    assert result["total"] == 130
    assert result["breakdown"] == result["category_mae"] == {}
    assert "exceed" in result["note"]


def test_demo_validation_uses_months_19_to_30_and_test_uses_31_to_36():
    data = history(Food=[100] * 18 + [220] * 12 + [230, 240, 260, 225, 220, 205])
    result = forecast(data)
    test = result["backtest"]
    assert result["is_holdout"]
    assert result["validation_mae"]["Last month"] == 10
    assert result["validation_mae"]["Three-month average"] == 20
    assert "Ridge regression" in result["validation_mae"]
    assert test.month.tolist() == list(data.index[-6:].astype(str))
    assert test.actual.tolist() == data.Food.tail(6).tolist()
    assert test.baseline.tolist() == data.Food.iloc[-7:-1].tolist()
    assert result["mae"] == round((test.predicted - test.actual).abs().mean(), 2)
    assert result["baseline_mae"] == round(
        (test.baseline - test.actual).abs().mean(), 2
    )


def test_annual_pattern_selects_ridge_and_holdout_cannot_change_method():
    data = history(Food=500 + 300 * np.sin(2 * np.pi * np.arange(36) / 12))
    before = forecast(data)
    assert before["method"] == "Ridge regression"
    assert before["mae"] < before["baseline_mae"]
    data.iloc[32:, 0] = 50000
    after = forecast(data)
    assert after["method"] == before["method"]
    assert after["validation_mae"] == before["validation_mae"]
    # A shock in month 33 cannot affect forecasts up to and including month 33.
    assert before["backtest"].predicted[:3].equals(after["backtest"].predicted[:3])
    assert before["backtest"].predicted.iloc[3] != after["backtest"].predicted.iloc[3]


def test_short_history_replays_past_decisions_without_future_information():
    data = history(Food=[100, 300] * 8)
    result = forecast(data)
    assert result["method"] == "Three-month average"
    assert not result["is_holdout"]
    for t, prediction in enumerate(result["backtest"].predicted, start=10):
        assert forecast(data.iloc[:t])["total"] == prediction


def test_reject_duplicated_periods_and_non_monthly_indices():
    data = history(Food=[100, 200])
    with pytest.raises(ValueError):
        forecast(pd.concat([data, data]))
    with pytest.raises(ValueError):
        forecast(data.reset_index(drop=True))
