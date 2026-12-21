"""Independent ground truth for a small synthetic reconciliation stress test."""

import pandas as pd

from .ledger import reconcile


def cases():
    """Positive, ambiguous and negative pairs. Only confirmed links score as hits."""
    rows = []
    expected = {"duplicate": set(), "transfer": set()}

    def pair(a, b, truth=None, offset=0):
        first = len(rows)
        date = pd.Timestamp("2025-01-02") + pd.Timedelta(days=first * 4)
        for i, (account, amount, note, ref) in enumerate((a, b)):
            rows.append(
                dict(
                    id=str(first + i),
                    date=date + pd.Timedelta(days=i * offset),
                    account=account,
                    amount=amount * 100,
                    description=note,
                    reference=ref,
                    source="test",
                )
            )
        if truth:
            expected[truth].add((str(first), str(first + 1)))

    lunch = ("A", -450, "UPI/Swiggy", "R1")
    pair(lunch, lunch, "duplicate")
    pair(lunch, ("A", -450, "Swiggy payment", "R1"), "duplicate")
    pair(lunch, ("A", -450, "Swiggy", "R2"))
    pair(lunch, ("A", -450, "DMart", "R1"))
    pair(lunch, ("B", -450, "Swiggy", "R1"))
    pair(lunch, ("A", 450, "Swiggy refund", "R1"))
    pair(lunch, ("A", -450, "UPI/Swiggy", ""), "duplicate")
    pair(("A", 900, "Deposit", "X"), ("A", 900, "Deposit", "X"), "duplicate")
    pair(("A", -200, "Tea", ""), ("A", -200, "Tea", ""))
    transfer = ("A", -10000, "NEFT", "F1")
    pair(transfer, ("B", 10000, "IMPS", "F1"), "transfer")
    pair(transfer, ("B", 10000, "Deposit", "F1"), "transfer", 2)
    pair(transfer, ("B", 10000, "Deposit", ""), "transfer")
    pair(("A", -500, "Self transfer", ""), ("B", 500, "Self transfer", ""), "transfer")
    pair(("A", -10000, "Household", "D"), ("B", 10000, "Salary", "D"))
    pair(transfer, ("A", 10000, "NEFT", "F1"))
    pair(transfer, ("B", 9900, "IMPS", "F1"))
    pair(transfer, ("B", 10000, "Salary", "PAY"))
    return pd.DataFrame(rows), expected


def evaluate_pairs():
    records, expected = cases()
    output = reconcile(records)
    results = []
    for kind, truth in expected.items():
        found = {
            tuple(sorted((r.id, r.related), key=int))
            for r in output.itertuples()
            if r.kind == kind and r.related
        }
        hits = len(truth & found)
        results.append(
            {
                "Detection": kind.title(),
                "True matches": hits,
                "False matches": len(found - truth),
                "Missed": len(truth - found),
                "Precision": hits / len(found) if found else 0.0,
                "Recall": hits / len(truth),
            }
        )
    return results
