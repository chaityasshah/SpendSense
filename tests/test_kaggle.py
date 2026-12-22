"""Invented examples only. Never access the one-shot test data in CI."""

import pandas as pd

from scripts.kaggle_candidate import cleaned, training
from scripts.kaggle_study import group_split, metrics


def test_mapping_and_unmapped_predictions():
    sample = pd.DataFrame({"Label": ["Food", "Shopping", "Travel"], "group": [0, 1, 2]})
    pred = ["Groceries", "Other", "Transport"]
    result = metrics(sample, pred)
    assert result["f1"] == 2 / 3 and result["matrix"][1][-1] == 1
    assert metrics(sample, pred, strict=True)["f1"] == 0


def test_disjoint_and_deterministic():
    sample = pd.DataFrame(
        {
            "Label": ["Food"] * 14 + ["Travel"] * 14 + ["Shopping"] * 10,
            "group": [j // 2 for j in range(38)],
        }
    )
    sample["part"] = group_split(sample)
    assert sample.groupby("group").part.nunique().max() == 1
    assert sample.groupby("part").group.nunique().to_dict() == {
        "test": 5,
        "train": 9,
        "validation": 5,
    }
    assert sample.part.equals(group_split(sample))


def test_clean_and_train_labels():
    assert cleaned("Store | REF:abc123 | Amount: INR 100") == "Store"
    assert cleaned("Shop | Branch") == "Shop | Branch"
    frame = pd.DataFrame(
        {
            "keyword": ["Other"],
            "original": ["Dining"],
            "Label": ["Shopping"],
            "base": ["Shop"],
        }
    )
    assert training(frame).category.tolist() == ["Shopping"]
