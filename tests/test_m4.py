"""M4 uses only invented INR descriptions, payments and merchants."""

import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from spendsense import analysis, classify, ledger, workspace


@pytest.fixture
def rec():
    from spendsense import recurring

    return recurring


@pytest.fixture(scope="module")
def model():
    return classify.load_model()


@pytest.mark.parametrize(
    "text,name",
    [
        ("UPI/DR/612300001122/NETFLIX INDIA/netflix@axis/AutoPay", "Netflix"),
        ("ACH D-Netflix Entertainment Services India Pvt Ltd-009876", "Netflix"),
        ("POS 445566 NETFLIX.COM MUMBAI IN", "Netflix"),
        ("UPI-AUTOPAY-SPOTIFY INDIA-spotify@hdfcbank-612300001122", "Spotify"),
        ("SI / YOUTUBE PREMIUM / GOOGLE INDIA / 839012", "YouTube Premium"),
        ("UPI/DR/612300001122/SWIGGY/swiggy@icici", "Swiggy"),
    ],
)
def test_synthetic_descriptions(rec, text, name):
    assert rec.alias(text) == name


def series(
    name="Netflix",
    dates=("2025-01-06", "2025-02-06", "2025-03-06"),
    amounts=(64900, 64900, 64900),
):
    return pd.DataFrame(
        {
            "date": pd.to_datetime(dates),
            "amount": [-v for v in amounts],
            "description": name,
            "merchant": name,
            "kind": "expense",
            "category": "Entertainment",
        }
    )


def test_netflix(rec):
    (item,) = rec.detect(series())
    assert (item.merchant, item.amount, item.frequency, item.monthly, item.annual) == (
        "Netflix",
        64900,
        "Monthly",
        64900,
        778800,
    )
    assert item.last == pd.Timestamp("2025-03-06") and item.next_date == pd.Timestamp(
        "2025-04-06"
    )
    assert item.confidence and not item.flags


def test_exclusions(rec):
    assert not rec.detect(
        series("Ravi Cafe", ("2025-01-01", "2025-01-04", "2025-02-19"))
    )
    for name in ("Zomato", "Swiggy"):
        assert not rec.detect(series(name))
    for name in ("Apartment rent", "Electricity"):
        assert rec.detect(series(name))[0].kind == "Bill"
    for kind in ("income", "duplicate", "transfer", "refund"):
        assert not rec.detect(series().assign(kind=kind))


def test_reviews(rec):
    assert "Price changed" in rec.detect(series(amounts=(64900, 64900, 74900)))[0].flags
    assert (
        "Skipped renewal"
        in rec.detect(series(dates=("2025-01-06", "2025-02-06", "2025-04-06")))[0].flags
    )
    assert "Overdue" in rec.detect(series(), pd.Timestamp("2025-04-15"))[0].flags
    df = series()
    df.loc[2, "description"] = "Netflix mandate cancelled"
    assert "Cancellation" in rec.detect(df)[0].flags


def raw(name, start, stop):
    data = "Date,Description,Amount,Reference\n" + "".join(
        f"2025-0{i}-06,UPI/Netflix,-649,R{i}\n" for i in range(start, stop)
    )
    frame = ledger.read_csv(data.encode())
    return ledger.parse_rows(frame, ledger.suggest_mapping(frame), "Bank", name)[0]


def test_reversed_overlap_and_repeat(rec, model):
    a, b = raw("a", 1, 3), raw("b", 2, 4)
    for first, second in ((a, b), (b, a)):
        book = workspace.stage(None, first, model)
        for batch in (second, first, second):
            book = workspace.stage(book, batch, model)
            assert rec.detect(book.current) == rec.detect(series())


@pytest.mark.parametrize("status", ["Confirmed", "Edited", "Dismissed", "Cancelled"])
def test_decision_restore_and_forecast_inputs(model, status):
    from spendsense import recurring

    book = workspace.stage(None, raw("a", 1, 4), model)
    original = analysis.summaries(book.current)
    (item,) = recurring.detect(book.current)
    changed = book.decide(item.key, status, 69901, "Monthly")
    encoded = workspace.dump(changed)
    del book, changed
    restored = workspace.restore(encoded, model)
    assert restored.subscriptions[item.key] == [status, 69901, "Monthly"]
    for a, b in zip(original, analysis.summaries(restored.current), strict=True):
        pd.testing.assert_frame_equal(a, b)
    bad = json.loads(encoded)
    bad["subscriptions"][item.key][1] = 0
    with pytest.raises(ValueError):
        workspace.restore(json.dumps(bad).encode(), model)


def test_exact_change(rec):
    df = pd.DataFrame(
        {
            "month": pd.PeriodIndex(["2025-01"] * 2 + ["2025-02"] * 3, freq="M"),
            "merchant": ["Swiggy", "Cafe", "SWIGGY", "Swiggy", "Cafe"],
            "amount": [-50001, -25002, -95000, -50001, -50002],
            "category": "Dining",
            "kind": "expense",
        }
    )
    month = df.month.iloc[-1]
    change = rec.explain(df, month, "Dining")
    assert (change.previous, change.current, change.delta) == (75003, 195003, 120000)
    assert change.drivers == [("Swiggy", 95000)] and change.rest == 25000
    assert change.counts == (2, 3)
    assert sum(v for _, v in change.drivers) + change.rest == change.delta
    assert (
        rec.explain(
            df.assign(amount=[-50001, -25002, -10, -50001, -25002]), month, "Dining"
        )
        is None
    )
    assert (
        rec.explain(
            df.assign(amount=[-5000000, -25002, -50000, -5000000, -25002]),
            month,
            "Dining",
        )
        is None
    )


def test_subscriptions_ui():
    app = AppTest.from_file("../app.py", default_timeout=30).run()

    def click(label):
        assert any(b.label == label for b in app.button), label
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception

    click("Subscriptions")
    assert any("7,788" in m.value for m in app.metric)
    before = app.session_state["current"].spent.sum()
    click("Dismiss")
    assert before == app.session_state["current"].spent.sum()
    assert all("7,788" not in m.value for m in app.metric)


def test_large_permanent_price_change_and_calendar(rec):
    history = series(
        dates=("2025-01-31", "2025-02-28", "2025-03-31", "2025-04-30"),
        amounts=(19900, 19900, 19900, 29900),
    )
    (item,) = rec.detect(history)
    assert "Price changed" in item.flags and item.amount == 29900
    assert item.next_date == pd.Timestamp("2025-05-31")
    assert not rec.detect(series(amounts=(19900, 59000, 24900)))


def test_cadences_and_costs(rec):
    for dates, cycle, annual in [
        (("2025-01-01", "2025-01-08", "2025-01-15"), "Weekly", 5200),
        (("2023-02-28", "2024-02-29", "2025-02-28"), "Annual", 100),
    ]:
        (item,) = rec.detect(series("Club", dates, (100,) * 3))
        assert item.frequency == cycle and item.annual == annual
        assert item.monthly == (annual + 6) // 12


def test_label_isolation_and_accounting():
    from scripts.evaluate_recurring import dataset, evaluate

    samples, truth = dataset()
    for key, frame in samples.items():
        assert set(frame) == {"date", "amount", "description", "category", "kind"}
        if truth[key][1]:
            assert frame.date.max() < truth[key][-1]
    totals = evaluate()["All"]
    assert totals["TP"] + totals["FP"] + totals["TN"] + totals["FN"] == len(samples)
    assert totals["TP"] + totals["FN"] == sum(label[1] for label in truth.values())


def test_private_suggestions_stay_in_one_session(model, tmp_path, monkeypatch, caplog):
    import pickle
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    marker = "Uniquecheckmerchant"
    df = raw("bank", 1, 4)
    df["description"] = marker
    book = workspace.stage(None, df, model).decide(
        marker.lower(), "Edited", 12300, "Annual"
    )
    a = AppTest.from_file("../app.py", default_timeout=30).run()
    a.session_state["book"] = book
    a.session_state["base"] = book.base
    a.session_state["mode"] = "Local"
    a.session_state["page"] = "Subscriptions"
    a.run()
    assert not a.exception
    assert marker in str(a.dataframe[0].value)
    b = AppTest.from_file("../app.py", default_timeout=30).run()
    next(btn for btn in b.button if btn.label == "Subscriptions").click().run()
    assert "book" not in b.session_state
    assert marker not in str(b.dataframe[0].value)
    assert marker.lower() not in caplog.text.lower()
    assert marker.lower().encode() not in pickle.dumps(model).lower()
    assert not any(
        marker.lower().encode() in f.read_bytes().lower()
        for f in tmp_path.rglob("*")
        if f.is_file()
    )


def test_insights_both_periods_and_refunds(model):
    data = b"""Date,Description,Amount,Reference,Statement Start,Statement End
2025-01-02,Swiggy,-500,A,2025-01-01,2025-02-28
2025-01-03,Zomato,-250,B,2025-01-01,2025-02-28
2025-02-04,Swiggy,-1450,C,2025-01-01,2025-02-28
2025-02-05,Zomato,-600,D,2025-01-01,2025-02-28
2025-02-06,Zomato refund,100,D,2025-01-01,2025-02-28"""
    frame = ledger.read_csv(data)
    rows, errors = ledger.parse_rows(
        frame, ledger.suggest_mapping(frame), "Bank", "bank.csv"
    )
    assert not errors
    app = AppTest.from_file("../app.py", default_timeout=30).run()
    app.session_state["base"] = analysis.prepare(rows, model)
    app.session_state["page"] = "Insights"
    app.run()
    assert not app.exception
    assert any("Dining increased by \u20b91,200" in m.value for m in app.markdown)
    assert any("950 more at Swiggy" in m.value for m in app.text)
    assert any("250 more at other restaurants" in m.value for m in app.text)
    links = [x for x in app.expander if "Dining payments" in x.label]
    assert len(links) == 2
    assert [len(x.dataframe[0].value) for x in links] == [2, 3]
