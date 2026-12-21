from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from spendsense import analysis, classify, ledger


def click(app, label):
    next(b for b in app.button if b.label.startswith(label)).click().run()
    assert not app.exception


def test_views():
    app = AppTest.from_file(str(Path("app.py").resolve()), default_timeout=30).run()
    assert len(app.metric) == 4 and not app.exception
    before = app.metric[1].value
    for label in [
        "Home",
        "Session settings",
        "Insights",
        "Forecast",
        "Model report",
        "Transactions",
        "Review center",
    ]:
        click(app, label)
    app.selectbox(
        key=next(b.key for b in app.selectbox if b.label == "Treatment")
    ).select("duplicate").run()
    click(app, "Save decision")
    click(app, "Overview")
    assert app.metric[1].value != before
    click(app, "Undo last decision")
    assert app.metric[1].value == before
    click(app, "Import data")
    assert not app.get("file_uploader")
    click(app, "Import and replace")
    assert app.metric[1].value == "₹5,798"
    click(app, "Clear session")
    assert "base" not in app.session_state and "current" not in app.session_state
    click(app, "Load full demo")
    assert len(app.metric) == 4


def test_samples_and_labels():
    frames = []
    for file in Path("examples").glob("*.csv"):
        raw = ledger.read_csv(file.read_bytes())
        df, errors = ledger.parse_rows(
            raw, ledger.suggest_mapping(raw), file.stem, file.name
        )
        assert not errors
        frames.append(df)
    base = analysis.prepare(pd.concat(frames, ignore_index=True), classify.load_model())
    result = analysis.reviewed(base, [])
    assert result.earned.sum() == 50000
    assert result.spent.sum() == 5798
    assert (result.kind == "transfer").sum() == 2
    assert (result.kind == "duplicate").sum() == 1
    assert (
        result[result.kind == "refund"].category.iloc[0]
        == result[result.amount == -125000].category.iloc[0]
    )
    assert classify.metrics()["grouped"]["model"]["macro_f1"] > 0
