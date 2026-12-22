"""Small invented inputs only. No downloaded data in CI."""

import pandas as pd

from scripts.transfer import audit, metrics, partition, prepare


def test_grouped():
    data = pd.DataFrame(
        {
            "text": [
                "UPI Coffee Corner Ref 123",
                "Coffee Corner ref 456",
                "Coffee Corners",
                "Insurance",
                "Delivery",
                "Metro",
                "Bakery",
                "Electricity",
                "School",
                "Haircut",
                "Rent",
                "Unknown",
            ],
            "category": ["Food"] * 11 + ["Cash"],
        }
    )
    rows, missing = prepare(data, {"Food": "Dining"})
    assert missing == {"Cash": 1}
    assert rows.group.iloc[:3].nunique() == 1
    parts = partition(rows)
    assert len(parts) == 3
    assert sum(map(len, parts)) == 11
    assert sum(p.group.nunique() for p in parts) == rows.group.nunique()


def test_report_uses_supported_classes_and_counts_other():
    result = metrics(["Dining", "Dining", "Bills"], ["Dining", "Other", "Bills"])
    assert result["classes"]["Dining"]["recall"] == 0.5
    assert round(result["macro_f1"], 3) == 0.833
    assert result["confusion"]["Dining"]["Other"] == 1


def test_keyword_unknown_and_template_weights():
    data = pd.DataFrame(
        {
            "text": ["UPI Pizza ref 111", "UPI Pizza ref 222", "Xyzzy"],
            "category": ["Food"] * 3,
        }
    )
    rows, _ = prepare(data, {"Food": "Dining"})
    report = audit(rows)
    assert report["templates"] == 2
    assert (
        report["keyword"]["macro_f1"] > report["keyword_template_weighted"]["macro_f1"]
    )


def test_experiment_dry_run(caplog, capsys, tmp_path, monkeypatch):
    from scripts.transfer import compare_once, select, unseen_check

    monkeypatch.chdir(tmp_path)
    texts = [
        "Cafe",
        "Bistro",
        "Lunch",
        "Bakery",
        "Supper",
        "Dinner",
        "Petrol",
        "Bus",
        "Metro",
        "Cab",
        "Taxi",
        "Parking",
    ]
    rows, _ = prepare(
        pd.DataFrame({"text": texts, "category": ["Food"] * 6 + ["Ride"] * 6}),
        {"Food": "Dining", "Ride": "Transport"},
    )
    audit(rows)
    train, val, test = partition(rows)
    weight, validation = select(train, val)
    assert validation[weight] == max(validation.values())
    assert set(unseen_check(train, weight)) == {"original", "candidate"}
    result = compare_once(train, test, weight)
    assert result["original"] == metrics(test.category, test.current)
    assert not list(tmp_path.iterdir())
    assert "Bistro" not in caplog.text + "".join(capsys.readouterr())
