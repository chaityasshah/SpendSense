"""The dedicated hosted entry point stays synthetic even with local settings."""

from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest


def test_cloud_never_offers_personal_import(monkeypatch):
    monkeypatch.setenv("SPENDSENSE_LOCAL", "1")
    original = st.get_option
    monkeypatch.setattr(
        st,
        "get_option",
        lambda name: "127.0.0.1" if name == "server.address" else original(name),
    )
    app = AppTest.from_file(
        str(Path("cloud_demo.py").resolve()), default_timeout=30
    ).run()

    def visit(label):
        next(b for b in app.button if b.label.startswith(label)).click().run()
        assert not app.exception
        assert not app.get("file_uploader")
        assert not any(b.label == "Scan receipts" for b in app.button)
        assert all("Personal files" not in radio.options for radio in app.radio)

    assert not app.exception and len(app.metric) == 4
    visit("AA Simulation")
    visit("Import data")
    visit("Import and replace")
    visit("Session settings")
    visit("Clear session")
    visit("AA Simulation")
    visit("Import data")
    visit("Load full demo")


def test_shared_caches_are_limited_to_demo_and_model():
    import ast

    cached = []
    for path in [
        Path("app.py"),
        Path("cloud_demo.py"),
        *Path("spendsense").glob("*.py"),
    ]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.FunctionDef):
                for decorator in node.decorator_list:
                    if ast.unparse(decorator).startswith("st.cache"):
                        cached.append(
                            (path.name, node.name, [a.arg for a in node.args.args])
                        )
    assert sorted(cached) == [("app.py", "model", []), ("app.py", "synthetic", ["end"])]


def test_recruiter_links():
    import re

    root = Path(__file__).resolve().parents[1]
    for page in [root / "README.md", *(root / "docs").glob("*.md")]:
        for link in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8-sig")):
            if not link.startswith(("https://", "http://", "#")):
                assert (page.parent / link).is_file(), link
