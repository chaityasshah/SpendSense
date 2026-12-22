"""Expense categorization. Only the bundled, synthetic training set enters fit()."""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline, make_pipeline
from threadpoolctl import threadpool_limits

DATA = Path(__file__).resolve().parents[1] / "data"
SOURCE = DATA / "synthetic_indian_transactions.csv"

# Deposits, pay, transfers, investing, cash withdrawals and loan repayments
# need transaction context. They are outside the purchase model.
LABELS = {
    "Eating Out": "Dining",
    "Groceries": "Groceries",
    "Transportation & Gas": "Transport",
    "Shopping & Clothing": "Shopping",
    "Utilities": "Bills",
    "Entertainment & Subscriptions": "Entertainment",
    "Hospital & Medical": "Health",
    "Medicine & Pharmacy": "Health",
    "Rent & Mortgage": "Rent",
    "Travel": "Travel",
    "Education": "Education",
    "Kids Activities": "Education",
    "Insurance": "Insurance",
    "Personal Care": "Personal Care",
    "Fees & Interest": "Fees",
}
CATEGORIES = [*dict.fromkeys(LABELS.values()), "Other"]
REVIEW_THRESHOLD = 0.60

_BANK_PREFIX = re.compile(
    r"^(?:imps-\d+-[^-]+-[^-]+-|neft dr-[^-]+-[^-]+-|ach/tp ach\s+|"
    r"(?:upi|pos|card|emi|debit card|neft|imps|ach)[\s:/_-]+(?:dr[\s:/_-]+)?)",
    re.IGNORECASE,
)
_CITY = re.compile(
    r"(?:BANGALORE|MUMBAI|DELHI|PUNE|HYDERABAD|GURGAON|CHENNAI)(?: IN)?$"
)
_GENERIC = {"payment", "recharge", "india", "upi", "store", "debit", "purchase"}
_DETAILS = re.compile(
    r"(?:[/\s-][\w.]+@[\w.]+.*|[/\s-]ref[#: ]*\d+.*|[/\s-](?:payment|upi)/.*)$",
    re.IGNORECASE,
)


def merchant(description: str) -> str:
    """Best-effort display label. The source row remains unchanged."""
    value = _BANK_PREFIX.sub("", description.strip()[:512])
    value = re.sub(r"^paid\s+to\s+", "", value, flags=re.IGNORECASE)
    value = _DETAILS.sub("", value)
    value = re.sub(r"(?<!\w)\d{3,}(?!\w)", " ", value)
    value = _CITY.sub("", value.strip())
    value = re.sub(r"[\s/:|_-]+", " ", value).strip()
    return value.title() if value.isupper() else value or "Unknown"


def normalize(description: str) -> str:
    tokens = re.findall(r"[^\W_]+", merchant(description).casefold())
    return " ".join(word for word in tokens if word not in _GENERIC)


def training_rows() -> pd.DataFrame:
    rows = pd.read_csv(SOURCE)
    rows["category"] = rows["category"].map(LABELS)
    rows = rows.dropna(subset=["category"]).reset_index(drop=True)
    rows["normalized"] = rows["text"].map(normalize)
    return rows


# Merchant-free context examples used only during fitting. They supplement
# the small training folds without memorizing brand names from the test set.
CONTEXT = {
    "Dining": "restaurant cafe meal takeaway|food delivery lunch dinner|coffee tea snacks bakery",
    "Groceries": "fruit vegetables supermarket|grocery groceries essentials",
    "Transport": "fuel petrol diesel pump|public transport metro cab ride|taxi fare parking bus",
    "Shopping": "clothes apparel footwear|online shopping retail order",
    "Health": "clinic hospital treatment|chemist pharmacy medicines|doctor consultation",
    "Education": "school college admission|tuition class course training",
    "Entertainment": "music movies cinema|streaming subscription tickets",
    "Travel": "flight booking airline|hotel travel holiday",
    "Rent": "monthly apartment rent|housing mortgage",
    "Personal Care": "beauty haircut salon|spa wellness",
    "Insurance": "policy premium insurance|life cover",
    "Bills": "utility bill electricity water|broadband mobile internet",
    "Fees": "bank service fee|interest penalty charges",
}


def fit(rows: pd.DataFrame) -> Pipeline:
    features = FeatureUnion(
        [
            ("words", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("characters", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))),
        ]
    )
    model = make_pipeline(
        features, LogisticRegression(C=30, max_iter=400, random_state=42)
    )
    # A small sparse training set is faster with a single BLAS thread.
    extra = [
        (normalize(sentence), label)
        for label, phrases in CONTEXT.items()
        for sentence in phrases.split("|")
    ]
    rows = pd.concat(
        [rows, pd.DataFrame(extra, columns=["normalized", "category"])],
        ignore_index=True,
    )
    with threadpool_limits(limits=1, user_api="blas"):
        return model.fit(rows["normalized"], rows["category"])


def load_model() -> Pipeline:
    return fit(training_rows())


def predict(model: Pipeline, descriptions: list[str]) -> pd.DataFrame:
    """Return a proposal per purchase. Scores are uncalibrated model probabilities."""
    if len(descriptions) == 0:
        return pd.DataFrame(
            {
                "category": pd.Series(dtype=str),
                "confidence": pd.Series(dtype=float),
                "review": pd.Series(dtype=bool),
                "merchant": pd.Series(dtype=str),
            }
        )
    labels = [merchant(text) for text in descriptions]
    normalized = [normalize(text) for text in descriptions]
    features = model[0].transform(normalized)
    probabilities = model[1].predict_proba(features)
    confidence = probabilities.max(axis=1)
    # Unknown strings can share a stray trigram with a known merchant.
    # With no recognized word, give the user an explicit fallback to review.
    word_count = len(model[0].named_transformers.words.vocabulary_)
    has_word = features[:, :word_count].getnnz(axis=1) > 0
    category = np.where(has_word, model.classes_[probabilities.argmax(axis=1)], "Other")
    confidence = np.where(has_word, confidence, 0.0)
    return pd.DataFrame(
        {
            "category": category,
            "confidence": confidence,
            "review": confidence < REVIEW_THRESHOLD,
            "merchant": labels,
        }
    )


def metrics() -> dict:
    """Read the reproducible evaluation without doing any training or inference."""
    return json.loads(
        (DATA / "classification_metrics.json").read_text(encoding="utf-8")
    )
