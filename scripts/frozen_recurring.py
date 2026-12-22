"""Generate a new synthetic challenge only after detector and evaluator freeze."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from random import Random

import pandas as pd

from scripts.evaluate_recurring import dataset
from scripts.recurring_score import compare

FREEZE = Path("data/recurring_freeze.json")
RESULTS = Path("data/recurring_scores.json")


def new_set(seed, repeats):
    rng = Random(seed)
    inputs, truth = {}, {}
    # Schedule type, merchant, number of actual subscription plans.
    cases = [
        ("monthly shifts", "Cinema Studio", 1),
        ("weekly shifts", "Daily News", 1),
        ("annual shifts", "Secure Drive", 1),
        ("skipped month", "Art Academy", 1),
        ("amount variation", "Language App", 1),
        ("price increase", "Podcast Plus", 1),
        ("overlap fixed", "Music Pass", 2),
        ("overlap variable", "Cloud Storage", 2),
        ("numbered EMI", "Metro Bank", 0),
        ("lender", "Town Finance", 0),
        ("unmarked instalment", "Atlas Services", 0),
        ("utility bill", "Electricity", 0),
        ("irregular purchases", "Town Store", 0),
        ("irregular meals", "Zomato", 0),
        ("same amount drifting", "Office Canteen", 0),
    ]
    for case, name, plans in cases:
        for _ in range(repeats):
            key = len(inputs)
            start = pd.Timestamp(2015, rng.randint(1, 12), rng.randint(5, 16))
            n = rng.randint(4, 8)
            base = rng.randint(120, 1200) * 100
            rows = []
            labels = []
            for plan in range(max(plans, 1)):
                amounts = set()
                price = base * (1 + plan)
                days = 0
                for i in range(n + 1):
                    title = name
                    category = "Other"
                    amount = price
                    step = i + int(case == "skipped month" and i >= 2)
                    when = start + pd.DateOffset(months=step, days=10 * plan)
                    delay = rng.choice([-1, 0, 0, 0, 1])
                    if case == "monthly shifts":
                        delay = rng.choice([-4, -2, 0, 0, 1, 3, 5])
                    elif case == "weekly shifts":
                        when = start + pd.Timedelta(weeks=i)
                        delay = rng.choice([-2, -1, 0, 0, 1, 2])
                    elif case == "annual shifts":
                        when = start + pd.DateOffset(years=i)
                        delay = rng.randint(-5, 5)
                    elif case == "skipped month":
                        delay = rng.randint(-3, 3)
                    elif case in (
                        "amount variation",
                        "overlap variable",
                        "utility bill",
                    ):
                        amount = price * rng.randint(90, 110) // 100
                    elif case == "price increase" and i >= n // 2:
                        amount = price * 123 // 100
                    elif case == "numbered EMI":
                        title = f"{name} EMI {i + 1:02d}/{n:02d}"
                    elif case in (
                        "irregular purchases",
                        "irregular meals",
                        "same amount drifting",
                    ):
                        days += (
                            rng.randint(4, 45)
                            if case != "same amount drifting"
                            else rng.randint(18, 40)
                        )
                        when = start + pd.Timedelta(days=days)
                        if case != "same amount drifting":
                            amount = rng.choice(
                                [base, base, base, rng.randint(50, 900) * 100]
                            )
                        if case == "irregular meals":
                            category = "Dining"
                    when += pd.Timedelta(days=delay)
                    if i == n:
                        if plans:
                            labels.append((amounts, when))
                        break
                    amounts.add(amount)
                    rows.append(
                        (
                            when,
                            -amount,
                            category,
                            "expense",
                            rng.choice(["POS ", "UPI/", ""]) + title,
                        )
                    )
            rng.shuffle(rows)
            inputs[key] = pd.DataFrame(
                rows, columns=["date", "amount", "category", "kind", "description"]
            )
            truth[key] = (case, labels)
    return inputs, truth


def digest(path):
    return hashlib.sha256(Path(path).read_text(encoding="utf8").encode()).hexdigest()


def run():
    if RESULTS.exists():
        raise SystemExit(
            "Frozen scores already recorded. Read data/recurring_scores.json."
        )
    config = json.loads(FREEZE.read_text())
    for path, value in config["sha256_utf8_lf"].items():
        if digest(path) != value:
            raise SystemExit(f"Frozen input changed: {path}")
    old, answers = dataset()
    old_truth = {
        key: (case, [(set(-old[key].amount), due)] if positive else [])
        for key, (case, positive, due) in answers.items()
    }
    fresh, labels = new_set(config["seed"], config["per_group"])
    results = {
        "generator_sha256": digest(__file__),
        "original": compare(old, old_truth),
        "frozen": compare(fresh, labels),
        "scored_utc": datetime.now(UTC).isoformat(),
    }
    with RESULTS.open("x") as out:
        json.dump(results, out, indent=2)
    for group in ("original", "frozen"):
        for method, rows in results[group].items():
            print(group, method, dict(rows["All"]))


if __name__ == "__main__":
    run()
