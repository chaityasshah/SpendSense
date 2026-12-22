"""4% synthetic prevalence study. Selection and one-shot evaluation are separate."""

import json
from itertools import product
from pathlib import Path

from scripts.evaluate_m5 import cases
from spendsense.everyday import ACTIVE_RULE, ORIGINAL_RULE, AlertRule, unusual

VALIDATION = (613009, (1200, 1200, 50, 50))
TEST = (309871, (2400, 2400, 100, 100))
RESULT = Path(__file__).resolve().parents[1] / "data" / "alert_test.json"


def score(truth, predictions):
    tp = fp = fn = tn = 0
    for positive, flag in zip(truth, predictions, strict=True):
        tp += int(positive and flag)
        fp += int(not positive and flag)
        fn += int(positive and not flag)
        tn += int(not positive and not flag)
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": tp / max(1, tp + fp),
        "recall": tp / max(1, tp + fn),
        "false_per_100": 100 * fp / len(truth),
        "f_half": 5 * tp / max(1, 5 * tp + fn + 4 * fp),
    }


def tune():
    # All candidates are stricter subsets of the original rule, so compute
    # the original detector's historical statistics once per validation probe.
    truth, probes = [], []
    for rows, _, positive in cases(*VALIDATION):
        truth.append(positive)
        probes.append(
            next(
                (
                    v
                    for v in unusual(rows, [], rule=ORIGINAL_RULE)
                    if v["id"] == "probe"
                ),
                None,
            )
        )
    choices = []
    for minimum, percent, mad in product(
        (100, 250, 500), (100, 115, 125, 140, 150, 165, 180, 200), (4.5, 5.5, 7)
    ):
        rule = AlertRule(minimum * 100, percent, mad)
        flags = [
            bool(p and rule.matches(p["amount"], p["median"], p["mad"])) for p in probes
        ]
        metrics = score(truth, flags)
        if metrics["recall"] >= 0.65:
            choices.append((rule, metrics))
    return max(choices, key=lambda item: item[1]["f_half"])


def frozen():
    if ACTIVE_RULE == ORIGINAL_RULE or RESULT.exists():
        raise RuntimeError(
            "Select a rule first. Already scored results must be read from disk."
        )
    labels = []
    predictions = {"before": [], "after": []}
    for rows, _, positive in cases(*TEST):
        labels.append(positive)
        for key, rule in [("before", ORIGINAL_RULE), ("after", ACTIVE_RULE)]:
            predictions[key].append(
                any(v["id"] == "probe" for v in unusual(rows, [], rule=rule))
            )
    result = {k: score(labels, v) for k, v in predictions.items()}
    with RESULT.open("x", encoding="utf8") as f:
        json.dump(
            {
                "synthetic": True,
                "test": TEST,
                "rule": vars(ACTIVE_RULE),
                "results": result,
            },
            f,
            indent=2,
        )
    return result


if __name__ == "__main__":
    import sys

    print(frozen() if sys.argv[1:] == ["--score"] else tune())
