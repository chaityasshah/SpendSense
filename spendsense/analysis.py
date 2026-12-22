"""Keep original records intact and replay session decisions before every report."""

import duckdb
import pandas as pd

from . import classify, ledger


def prepare(raw, model=None):
    df = ledger.reconcile(raw)
    df["confidence"] = float("nan")
    if model is None:
        model = classify.load_model()
    if not df.empty:
        df["merchant"] = df.description.map(classify.merchant)
        df["category"] = "Other"
        purchases = df.kind.eq("expense")
        guesses = classify.predict(model, df.loc[purchases, "description"].tolist())
        guesses.index = df.index[purchases]
        for col in ["merchant", "category", "confidence"]:
            df.loc[purchases, col] = guesses[col]
        unsure = guesses.index[guesses.review & df.loc[purchases, "flag"].eq("")]
        df.loc[unsure, "flag"] = "category"
        df.loc[unsure, "reason"] = "Low model confidence. Check this purchase category."
    if "demo_merchant" in df:
        df["merchant"] = df.demo_merchant
    return df


def reviewed(base, actions):
    df = base.copy().set_index("id", drop=False)
    df["edited"] = False
    for uid, kind, category in actions:
        targets = [uid]
        other = df.at[uid, "related"]
        if other in df.index:
            paired = (
                df.at[uid, "kind"] == "transfer"
                and df.at[other, "kind"] == "transfer"
                and df.at[other, "related"] == uid
            )
            accepting = (
                df.at[uid, "flag"] == "transfer"
                and kind == "transfer"
                and df.at[other, "kind"] == "income"
                and df.at[other, "amount"] == -df.at[uid, "amount"]
            )
            if paired or accepting:
                df.at[other, "related"] = uid
                targets.append(other)
        for key in targets:
            choice = kind
            if key != uid and kind != "transfer":
                choice = "income" if df.at[key, "amount"] > 0 else "expense"
            df.loc[key, ["kind", "flag", "edited", "reason"]] = [
                choice,
                "",
                True,
                "Reviewed in this session.",
            ]
        df.at[uid, "category"] = category
    for key, row in df[df.kind.eq("refund") & ~df.edited].iterrows():
        if row.related in df.index:
            df.at[key, "category"] = df.at[row.related, "category"]
    for kind in ["income", "transfer", "duplicate"]:
        df.loc[df.kind.eq(kind), "category"] = kind.title()
    # Keep the source IDs for review. Linked copies share a transaction ID.
    df["transaction_id"] = df.id
    linked = df.kind.eq("duplicate") & df.related.isin(df.index)
    df.loc[linked, "transaction_id"] = df.loc[linked, "related"]
    df["month"] = df.date.dt.to_period("M")
    df["spent"] = -df.amount.where(df.kind.isin(["expense", "refund"]), 0) / 100
    df["earned"] = df.amount.where(df.kind.eq("income"), 0) / 100
    return df.reset_index(drop=True).sort_values("date", ascending=False, kind="stable")


def transactions(records):
    """One contributing row per transaction, without raw statement payloads."""
    return records.loc[records.kind.ne("duplicate")].drop(
        columns=["raw_row", "source", "row", "statement"], errors="ignore"
    )


def summaries(df):
    rows = df[["date", "category", "kind", "amount"]]
    with duckdb.connect(config={"max_temp_directory_size": "0B", "threads": 2}) as con:
        con.register("ledger", rows)
        totals = con.sql("""
            SELECT strftime(date, '%Y-%m') AS period, category,
              sum(CASE WHEN kind IN ('expense','refund') THEN -amount ELSE 0 END)/100 AS spend,
              sum(CASE WHEN kind = 'income' THEN amount ELSE 0 END)/100 AS income
            FROM ledger GROUP BY 1,2 ORDER BY 1
        """).df()
    totals.index = pd.PeriodIndex(totals.pop("period"), freq="M")
    series = totals.groupby(level=0)[["income", "spend"]].sum()
    series["savings"] = series.income - series.spend
    categories = totals.pivot(columns="category", values="spend").fillna(0)
    categories = categories.loc[:, categories.ne(0).any()]
    return series, categories


def coverage(df, categories):
    """Gaps remain NaN. Require records for each selected account in a month."""
    periods = pd.period_range(categories.index.min(), categories.index.max(), freq="M")
    result = categories.reindex(periods)
    counts = df.groupby("month").account.nunique().reindex(periods, fill_value=0)
    result.loc[counts.lt(df.account.nunique())] = float("nan")
    if "covered_from" in df:
        # An activity date does not establish coverage before or after that date.
        # Merge adjacent statement spans without bridging gaps between files.
        for _, account in df.groupby("account"):
            spans = account.groupby(
                "statement" if "statement" in account else "source"
            ).agg(
                start=("covered_from", "min"),
                end=("covered_to", "max"),
                bad=("incomplete", "any"),
            )
            merged = []
            for item in spans.sort_values("start").itertuples():
                if item.bad:
                    continue
                if merged and item.start <= merged[-1][1] + pd.Timedelta(days=1):
                    merged[-1][1] = max(merged[-1][1], item.end)
                else:
                    merged.append([item.start, item.end])
            for period in periods:
                if not any(
                    start <= period.start_time and end >= period.end_time.normalize()
                    for start, end in merged
                ):
                    result.loc[period] = float("nan")
    return result
