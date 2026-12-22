"""Streamlit Community Cloud entry point. Ignore local upload settings."""

from pathlib import Path
from runpy import run_path

run_path(str(Path(__file__).with_name("app.py")), init_globals={"SYNTHETIC_ONLY": True})
