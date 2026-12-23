"""Account Aggregator Simulation. Fixed synthetic sources, no network or credentials."""

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pandas as pd

from . import ledger, workspace

ACCOUNTS = ("HDFC", "ICICI")
START = date(2026, 6, 1)
END = date(2026, 6, 30)
LIFETIME = 600
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def request(accounts, start, end, now):
    accounts = tuple(accounts)
    if (
        not accounts
        or not set(accounts).issubset(ACCOUNTS)
        or len(set(accounts)) != len(accounts)
    ):
        raise ValueError("Choose at least one listed Simulation account.")
    if not START <= start <= end <= END:
        raise ValueError("Choose an ordered date range within June 2026.")
    return Consent(accounts, start, end, now + LIFETIME)


@dataclass(frozen=True)
class Consent:
    accounts: tuple[str, ...]
    start: date
    end: date
    expires: float
    state: str = "Pending"
    book: workspace.Book | None = None

    def status(self, now):
        if self.state in {"Pending", "Approved"} and now >= self.expires:
            return "Expired"
        return self.state

    def decide(self, approve, now):
        if self.status(now) != "Pending":
            raise ValueError("This Simulation request is closed. Start a new request.")
        return replace(self, state="Approved" if approve else "Denied")

    def revoke(self):
        if self.state != "Approved":
            raise ValueError("Only approved Simulation access can be revoked.")
        return replace(self, state="Revoked", book=None)

    def fetch(self, model, now, *, outage=False):
        if self.status(now) != "Approved":
            raise ValueError("Active Simulation consent required.")
        if outage:
            raise ConnectionError(
                "Simulation outage. No changes made. Turn off the outage and retry."
            )
        frames = []
        for account in self.accounts:
            if account not in ACCOUNTS:
                raise ValueError("Unknown Simulation account.")
            try:
                data = (EXAMPLES / (account.lower() + ".csv")).read_bytes()
            except OSError:
                raise ConnectionError(
                    "Simulation unavailable. Check bundled example files and retry."
                ) from None
            frame = ledger.read_csv(data)
            source = f"Simulation {account}"
            raw, errors = ledger.parse_rows(
                frame, ledger.suggest_mapping(frame), account, source
            )
            if errors:
                raise ValueError("Invalid Simulation data. Previous results unchanged.")
            raw = raw.loc[raw.date.dt.date.between(self.start, self.end)].copy()
            raw["covered_from"] = pd.Timestamp(self.start)
            raw["covered_to"] = pd.Timestamp(self.end)
            raw["statement"] = f"{source}/{self.start}/{self.end}"
            frames.append(raw)
        batch = pd.concat(frames, ignore_index=True)
        if batch.empty:
            return replace(self, book=None)
        return replace(self, book=workspace.stage(self.book, batch, model))
