"""Reproducible fictional INR activity. No customer data or network calls."""

from calendar import monthrange
from random import Random

import pandas as pd

ACCOUNTS = ("HDFC Bank", "ICICI Bank", "SBI Card")
# Each category samples its merchants independently. Amounts below are in rupees.
SHOPS = {
    "Dining": (["Swiggy", "Zomato", "Third Wave Coffee", "Domino's Pizza"], 12, 490),
    "Groceries": (["BigBasket", "DMart", "Blinkit", "Zepto"], 7, 800),
    "Transport": (["Uber", "Ola", "Indian Oil", "Namma Metro"], 10, 340),
    "Shopping": (["Myntra", "Amazon", "Flipkart", "Westside"], 4, 1250),
    "Entertainment": (["BookMyShow", "PVR Cinemas", "Spotify"], 3, 470),
    "Health": (["Apollo Pharmacy", "Netmeds"], 2, 540),
    "Bills": (["Airtel", "BESCOM", "Jio Fiber"], 3, 820),
}


def demo_history(end: pd.Period) -> pd.DataFrame:
    """Return 36 complete months, with review cases in the final month."""
    rng = Random(176)
    rows = []
    for n, month in enumerate(pd.period_range(end=end, periods=36, freq="M")):
        last = monthrange(month.year, month.month)[1]
        bank, savings, card = ACCOUNTS

        def add(
            day,
            merchant,
            rupees,
            category,
            account=bank,
            ref=None,
            note=None,
            start=month.start_time,
        ):
            uid = f"demo-{len(rows):05d}"
            rows.append(
                dict(
                    id=uid,
                    date=start + pd.Timedelta(days=day - 1),
                    amount=round(rupees * 100),
                    account=account,
                    reference=uid if ref is None else ref,
                    source=f"{account} · demo",
                    description=note or f"UPI/{merchant}",
                    demo_category=category,
                    demo_merchant=merchant,
                )
            )

        add(
            1,
            "Salary",
            59000 + (n // 12) * 3800 + rng.randrange(0, 12500, 100),
            "Income",
            note="Salary credit",
        )
        add(
            3,
            "Apartment rent",
            -14500 - 800 * (n // 12),
            "Rent",
            note="NEFT/MONTHLY RENT",
        )
        add(
            6,
            "Netflix",
            -649,
            "Entertainment",
            card,
            note="Netflix monthly subscription",
        )
        add(
            12,
            "Savings transfer",
            -10000,
            "Transfer",
            bank,
            f"OWN{n}",
            "Self transfer to ICICI",
        )
        add(
            12,
            "Savings transfer",
            10000,
            "Transfer",
            savings,
            f"OWN{n}",
            "Self transfer from HDFC",
        )
        factor = rng.uniform(0.76, 1.22) * (1 + n / 200)
        for category, (stores, count, average) in SHOPS.items():
            for _ in range(count):
                value = round(average * factor * rng.uniform(0.44, 1.57))
                add(
                    rng.randint(1, last - 2),
                    rng.choice(stores),
                    -value,
                    category,
                    rng.choice([bank, savings, card, bank]),
                )
        if month.month in (5, 10):
            add(19, "IndiGo", -rng.randint(4500, 10400), "Travel", card)
        if n % 4 == 1:
            add(
                23,
                "Freelance project",
                rng.randint(3200, 9800),
                "Income",
                savings,
                note="NEFT/Freelance Payment Received",
            )
        # Bank-funded wallet loads are transfers. Count the actual wallet purchase once.
        add(7, "Wallet load", -500, "Transfer", bank, f"WALLET{n}", "Wallet top up")
        add(
            7,
            "Wallet load",
            500,
            "Transfer",
            "Paytm Wallet",
            f"WALLET{n}",
            "Wallet load",
        )
        add(
            9,
            "Namma Metro",
            -420,
            "Transport",
            "Paytm Wallet",
            note="Wallet/Namma Metro",
        )
        if n == 35:
            for _ in range(2):
                add(10, "Swiggy", -450, "Dining", ref="")
            add(16, "Amazon", -1250, "Shopping", card, "ORDER70")
            add(20, "Amazon", 150, "Shopping", card, "ORDER70", "Amazon refund")
            add(last - 2, "Flipkart", -1999, "Shopping", card)
            add(last - 1, "Uber", -320, "Transport", savings)
            add(last - 1, "BigBasket", -1340, "Groceries")
            add(last, "Swiggy", -582, "Dining")
    return pd.DataFrame(rows)
