"""M1 acceptance tests, with only synthetic source records."""

import pandas as pd
import pytest

from spendsense import analysis, classify, ledger


@pytest.fixture(scope="module")
def model():
    return classify.load_model()


def source(name, label, ref="123456789012", account="HDFC", extra=""):
    data = f"Date,Description,Amount,Reference\n2026-06-10,{label},-450,{ref}\n{extra}"
    frame = ledger.read_csv(data.encode())
    rows, errors = ledger.parse_rows(
        frame, ledger.suggest_mapping(frame), account, name
    )
    assert not errors
    return rows


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("overlap", [False, True])
def test_one_purchase_with_all_evidence(model, reverse, overlap):
    files = [source("bank.csv", "UPI/SWIGGY"), source("app.csv", "Paid to Swiggy")]
    if overlap:
        files.append(
            source("month.csv", "UPI/SWIGGY", extra="2026-06-11,Uber,-250,TX2")
        )
    raw = pd.concat(files[::-1] if reverse else files, ignore_index=True)
    before = raw.copy()
    rows = analysis.reviewed(analysis.prepare(raw, model), [])
    pd.testing.assert_frame_equal(raw, before)
    assert rows.spent.sum() == (700 if overlap else 450)
    evidence = rows[rows.amount == -45000]
    assert set(evidence.source) == set(raw.source)
    assert evidence.transaction_id.nunique() == 1
    tx = analysis.transactions(rows)
    assert len(tx) == (2 if overlap else 1)
    assert tx.loc[tx.amount == -45000, "merchant"].item() == "Swiggy"
    assert "raw_row" not in tx
    assert tx.amount.sum() == (-70000 if overlap else -45000)


def test_two_orders(model):
    raw = pd.concat(
        [source("a", "UPI/SWIGGY"), source("b", "Paid to Swiggy", "222222222222")]
    )
    rows = analysis.reviewed(analysis.prepare(raw, model), [])
    assert rows.spent.sum() == 900 and not rows.flag.eq("duplicate").any()
    assert len(analysis.transactions(rows)) == 2


@pytest.mark.parametrize("account,ref", [("HDFC", ""), ("UPI app", "123456789012")])
def test_uncertain_pair_review_and_undo(model, account, ref):
    raw = pd.concat(
        [source("bank", "UPI/SWIGGY"), source("app", "Paid to Swiggy", ref, account)]
    )
    base = analysis.prepare(raw, model)
    rows = analysis.reviewed(base, [])
    assert rows.spent.sum() == 900
    uid = rows.loc[rows.flag == "duplicate", "id"].item()
    result = analysis.reviewed(base, [(uid, "duplicate", "Dining")])
    assert result.spent.sum() == 450 and result.transaction_id.nunique() == 1
    pd.testing.assert_frame_equal(analysis.reviewed(base, []), rows)


def test_m1_privacy(model, tmp_path, monkeypatch, caplog, capsys):
    import pickle
    import tempfile

    from streamlit.testing.v1 import AppTest

    marker = "PrivateMarker981"
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    first = AppTest.from_file("../app.py", default_timeout=30).run()
    first.session_state["mode"] = "Local"
    first.session_state["base"] = analysis.prepare(source("bank", marker), model)
    first.run()
    assert not first.exception
    assert marker in first.session_state["current"].description.values
    second = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not second.exception
    for key in ("base", "current"):
        assert marker.encode() not in pickle.dumps(second.session_state[key])
    assert marker.encode() not in pickle.dumps(model)
    assert marker not in caplog.text + "".join(capsys.readouterr())
    assert not any(
        marker.encode() in f.read_bytes() for f in tmp_path.rglob("*") if f.is_file()
    )
