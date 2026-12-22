"""Synthetic detector checks. Never load the reserved score set during tests."""

import pandas as pd

from spendsense import everyday


def probe(amount):
    return pd.DataFrame(
        {
            "id": list("abcdefgh"),
            "date": pd.date_range("2026-01-01", periods=8),
            "merchant": "Cafe",
            "category": "Dining",
            "kind": "expense",
            "amount": [-50000] * 7 + [-amount],
        }
    )


def test_previous_rule_and_production():
    assert everyday.unusual(probe(100000), [], rule=everyday.ORIGINAL_RULE)
    assert not everyday.unusual(probe(100000), [])
    assert everyday.unusual(probe(300000), [])
    assert not everyday.unusual(probe(300000), ["h"])


def test_zero_predictions_and_counting():
    from scripts.alert_experiment import score

    assert score([True, False], [False, False])["recall"] == 0
    assert score([True, False], [True, True])["false_per_100"] == 50
