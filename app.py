"""Streamlit entry point. The deployed default only exposes synthetic data."""

import hashlib
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from spendsense import analysis, classify, demo, ledger, views
from spendsense.imports import account_hint
from spendsense.views import money

st.set_page_config(
    page_title="SpendSense",
    page_icon=":material/account_balance_wallet:",
    layout="wide",
)
ROOT = Path(__file__).resolve().parent
LOCAL = (
    os.environ.get("SPENDSENSE_LOCAL") == "1"
    and st.get_option("server.address") == "127.0.0.1"
)
TODAY = pd.Timestamp.today().to_period("M")
s = st.session_state


@st.cache_resource(show_spinner=False)
def model():
    return classify.load_model()


@st.cache_data(show_spinner=False)
def synthetic(end):
    # Only this generated dataset enters Streamlit's shared data cache.
    return analysis.prepare(demo.demo_history(pd.Period(end, freq="M")), model())


def reset(mode):
    token = s.get("generation", 0) + 1
    s.clear()
    s.generation = token
    s.page = "Overview" if mode == "Demo" else "Import data"
    s.mode = mode
    s.actions = []
    if mode == "Demo":
        s.base = synthetic(str(TODAY - 1))


def navigate(page, category=None):
    s.page = page
    s.focus = category
    st.rerun()


def import_data():
    st.title("Import statements")
    st.caption(
        "Map a batch of CSVs, preview the results and replace the current workspace."
    )
    local = (
        LOCAL
        and st.radio("Source", ["Sample files", "Personal files"], horizontal=True)
        == "Personal files"
    )
    if local:
        st.info(
            "These files are processed on this computer. Use account nicknames. Clear the session when finished."
        )
        uploaded = st.file_uploader(
            "Choose UTF-8 statements",
            type="csv",
            accept_multiple_files=True,
            key=f"files{s.generation}",
        )
        if len(uploaded) > 8 or sum(f.size for f in uploaded) > 12 * 1024**2:
            st.error("Choose up to eight files totalling 12 MiB.")
            return
        items = [(f.name, f.getvalue()) for f in uploaded]
    else:
        opts = sorted((ROOT / "examples").glob("*.csv"))
        chosen = st.multiselect(
            "Try the three supported layouts",
            opts,
            default=opts,
            format_func=lambda p: p.name,
        )
        items = [(p.name, p.read_bytes()) for p in chosen]
        if not LOCAL:
            st.caption(
                "Demo mode accepts bundled examples only. Use the local launcher for your own statements."
            )
    valid = []
    file_hashes = {}
    unresolved = []
    bad = 0
    for i, (name, content) in enumerate(items):
        digest = hashlib.sha256(content).hexdigest()
        if digest in file_hashes:
            st.info(
                f"File {i + 1} is identical to file {file_hashes[digest]}. Only the first copy will be imported."
            )
            continue
        file_hashes[digest] = i + 1
        key = str(i) + digest[:12]
        try:
            frame = ledger.read_csv(content)
        except ValueError as exc:
            st.error(str(exc))
            return
        with st.expander(f"File {i + 1} · {name}", expanded=i == 0):
            st.dataframe(frame.head(4), hide_index=True)
            mapping = ledger.suggest_mapping(frame)
            boxes = st.columns(3)
            options = ["", *frame.columns]
            for j, (field, col) in enumerate(mapping.items()):
                mapping[field] = boxes[j % 3].selectbox(
                    field.title(),
                    options,
                    index=options.index(col),
                    format_func=lambda x: x or "Unused",
                    key=key + field,
                )
            hint = account_hint(frame, mapping, name)
            acc = st.text_input(
                "Account nickname",
                value=hint,
                key=key + "acc" + hint,
                help="Use one nickname per account, even if you upload overlapping statements.",
            )
            if not mapping["account"]:
                st.caption(
                    "No account ID mapped. Check the suggested nickname against other statements."
                )
            inferred = (
                ledger.infer_dayfirst(frame, mapping["date"])
                if mapping["date"]
                else None
            )
            order = st.radio(
                "Numeric date order",
                ["Day first", "Month first"],
                horizontal=True,
                index=1 if inferred is False else 0,
                key=key + "order",
            )
            if inferred is None:
                st.caption(
                    "Confirm the date order above. ISO dates use year-month-day."
                )
            reverse = False
            if mapping["amount"] and not mapping["direction"]:
                reverse = st.checkbox(
                    "Positive amounts are purchases", key=key + "reverse"
                )
            parsed, errors = ledger.parse_rows(
                frame, mapping, acc, name, order == "Day first", reverse
            )
            if errors:
                st.warning(f"{len(errors)} issue(s). Invalid rows will be skipped.")
                st.text("\n".join(errors[:12]))
                bad += len(errors)
            if not parsed.empty:
                parsed["statement"] = key
                # Cross-file reference matches are evidence for a suggestion, not proof of ownership.
                if valid and not mapping["account"]:
                    shared = ["date", "amount", "reference", "description"]
                    earlier = pd.concat(valid, ignore_index=True)
                    overlap = (
                        parsed.loc[parsed.reference.ne(""), shared]
                        .drop_duplicates()
                        .merge(
                            earlier[shared + ["account"]].drop_duplicates(), on=shared
                        )
                    )
                    choices = sorted(set(overlap.account) - {acc.strip()})
                    if choices:
                        selected = st.radio(
                            "Matching payments found. Which account owns this file?",
                            [*choices, acc.strip()],
                            index=None,
                            key=key + "match",
                            format_func=lambda value, original=acc.strip(): (
                                f"Separate account · {value}"
                                if value == original
                                else f"Combine with {value}"
                            ),
                        )
                        if not selected:
                            unresolved.append(str(i + 1))
                            st.warning(
                                "Choose an account before importing these overlapping records."
                            )
                            continue
                        parsed["account"] = selected
                valid.append(parsed)
                st.write(
                    f"{len(parsed):,} rows · Out {money(-parsed.amount.clip(upper=0).sum() / 100)} · In {money(parsed.amount.clip(lower=0).sum() / 100)}"
                )
                preview = parsed[["date", "description", "amount"]].head(4).copy()
                preview["amount"] = preview.amount.map(lambda x: money(x / 100))
                if parsed.balance.notna().any():
                    preview["Balance"] = parsed.balance.head(4).map(
                        lambda v: money(v / 100) if pd.notna(v) else "—"
                    )
                st.dataframe(preview, hide_index=True)
    if unresolved:
        st.warning(
            "Expand file "
            + ", ".join(unresolved)
            + " to confirm the account for matching payments."
        )
        return
    if not items or len(valid) != len(file_hashes):
        st.caption("Each selected file needs at least one valid transaction.")
        return
    if bad:
        st.caption(
            "Files with rejected rows cannot establish complete months for forecasting."
        )
    if bad and not st.checkbox("Continue without invalid rows"):
        return
    if sum(map(len, valid)) > 20000:
        st.error("Import up to 20,000 rows per batch.")
        return
    if st.button(
        "Import and replace workspace", type="primary", icon=":material/file_upload:"
    ):
        new = analysis.prepare(pd.concat(valid, ignore_index=True), model())
        reset("Local" if local else "Sample")
        s.base = new
        navigate("Overview")


def editor(df, uid):
    row = df[df.id == uid].iloc[0]
    st.subheader("Transaction detail")
    st.text(f"{row.description}   ·   {money(row.amount / 100)}")
    st.caption(row.reason or "Select a category or change how this row counts.")
    if pd.notna(row.confidence):
        st.caption(f"Original model score · {row.confidence:.0%}")
    if row.related:
        st.caption("Related record")
        views.display_rows(df[df.id == row.related])
    with st.expander("Source evidence"):
        st.text(row.source)
        st.text(row.get("raw_row", row.description))
    types = ["expense"] if row.amount < 0 else ["income", "refund"]
    types += ["transfer", "duplicate"]
    a, b = st.columns(2)
    token = uid + str(len(s.actions))
    kind = a.selectbox(
        "Treatment",
        types,
        index=types.index(row.kind),
        key="kind" + token,
        format_func=str.title,
    )
    cats = classify.CATEGORIES
    category = b.selectbox(
        "Purchase category",
        cats,
        index=cats.index(row.category) if row.category in cats else len(cats) - 1,
        disabled=kind not in ("expense", "refund"),
        key="cat" + token,
    )
    if row.related and (row.flag == "transfer" or row.kind == "transfer"):
        st.caption("Confirming or reversing this transfer updates both sides.")
    if st.button("Save decision", type="primary", icon=":material/check:"):
        s.actions.append((uid, kind, category))
        st.rerun()


def transactions(df, month, review):
    if review:
        subset = df[df.flag.ne("")].sort_values(
            "flag",
            key=lambda col: col.map(
                {"duplicate": 0, "transfer": 1, "refund": 2, "category": 3}
            ),
            kind="stable",
        )
        if subset.empty:
            st.success("All caught up. No pending reviews.")
            return
        st.caption(
            "Across all dates and accounts. Possible duplicates count until confirmed."
        )
        group = st.selectbox(
            "Review type", ["All", *sorted(subset.flag.unique())], format_func=str.title
        )
        if group != "All":
            subset = subset[subset.flag == group]
    else:
        a, b, c = st.columns([2, 1, 1])
        text = a.text_input("Merchant or reference", placeholder="Search transactions")
        cats = ["All", *sorted(df.category.unique())]
        cat = b.selectbox(
            "Category", cats, index=cats.index(s.focus) if s.get("focus") in cats else 0
        )
        period = c.toggle("All months")
        subset = df if period else df[df.month == month]
        if cat != "All":
            subset = subset[subset.category == cat]
        if text:
            subset = subset[
                (
                    subset.description + " " + subset.reference + " " + subset.merchant
                ).str.contains(text, case=False, regex=False)
            ]
    if subset.empty:
        st.info("No matching records.")
        return
    st.caption(
        f"{len(subset):,} records · Net spending {money(subset.spent.sum())} · Income {money(subset.earned.sum())}"
    )
    page = (
        st.number_input("Page", 1, (len(subset) + 49) // 50, 1)
        if len(subset) > 50
        else 1
    )
    rows = subset.iloc[50 * (page - 1) : 50 * page]
    views.display_rows(rows, True)
    labels = {
        r.id: f"{i}. {r.date:%d %b %Y} · {r.merchant} · {money(r.amount / 100)} · {r.account}  {r.flag}"
        for i, r in enumerate(rows.itertuples(), 1)
    }
    uid = st.selectbox("Inspect or correct a row", list(labels), format_func=labels.get)
    editor(s.current, uid)


def main():
    if "mode" not in s:
        reset("Demo")
    if "base" in s:
        s.current = analysis.reviewed(s.base, s.actions)
    with st.sidebar:
        st.title(":violet[:material/account_balance_wallet:] SpendSense")
        st.caption("PERSONAL FINANCE")
        pages = [
            ("Home", "home"),
            ("Overview", "grid_view"),
            ("Transactions", "receipt_long"),
            ("Insights", "monitoring"),
            ("Forecast", "query_stats"),
            ("Review center", "fact_check"),
            ("Import data", "upload_file"),
            ("Model report", "model_training"),
            ("Session settings", "settings"),
        ]
        for title, icon in pages:
            count = (
                int(s.current.flag.ne("").sum())
                if title == "Review center" and "current" in s
                else 0
            )
            if st.button(
                title + (f"  ·  {count}" if count else ""),
                icon=f":material/{icon}:",
                width="stretch",
                type="primary" if s.page == title else "tertiary",
                disabled="base" not in s
                and title
                not in ("Home", "Import data", "Model report", "Session settings"),
            ):
                navigate(title)
        st.divider()
        st.badge(
            {
                "Demo": "Synthetic demo",
                "Sample": "Synthetic sample",
                "Local": "Personal · local",
                "Empty": "No data",
            }[s.mode],
            color="violet",
        )
        if s.actions and st.button("Undo last decision", icon=":material/undo:"):
            s.actions.pop()
            st.rerun()
        if s.mode != "Demo":
            st.button("Load full demo", on_click=reset, args=("Demo",), width="stretch")
        st.button(
            "Clear session",
            icon=":material/delete_outline:",
            on_click=reset,
            args=("Empty",),
            width="stretch",
        )
        st.caption("Session only · Changes disappear on reset or reload.")
    if s.page == "Home":
        views.home(LOCAL, reset, navigate)
        return
    if s.page == "Session settings":
        views.settings(s, LOCAL, reset)
        return
    if s.page == "Import data":
        import_data()
        return
    if s.page == "Model report":
        st.title(s.page)
        views.model_report()
        if "current" in s:
            views.review_stats(s.current, s.base)
        if st.button("Explore forecast accuracy", disabled="current" not in s):
            navigate("Forecast")
        return
    if s.page == "Review center":
        st.title(s.page)
        transactions(s.current, None, True)
        return
    df = s.current
    a, b, c = st.columns([2.6, 1.35, 1.25], vertical_alignment="center")
    a.title(s.page)
    accounts = ["All accounts", *sorted(df.account.unique())]
    acct = b.selectbox(
        "Account",
        accounts,
        index=accounts.index(s.get("account")) if s.get("account") in accounts else 0,
        label_visibility="collapsed",
    )
    s.account = acct
    if acct != "All accounts":
        df = df[df.account == acct]
    history, categories = analysis.summaries(df)
    months = history.index[::-1].tolist()
    month = c.selectbox(
        "Through month",
        months,
        format_func=lambda m: m.strftime("%B %Y"),
        index=months.index(s.get("period")) if s.get("period") in months else 0,
        label_visibility="collapsed",
    )
    s.period = month
    pending = int(df.loc[df.month <= month, "flag"].ne("").sum())
    message = "Synthetic data" if s.mode != "Local" else "Local statements"
    if pending:
        message += f"   ·   Provisional totals   ·   {pending} pending in Review center"
    if s.mode != "Demo":
        message += "   ·   Totals reflect imported rows only. Missing accounts can distort savings."
    st.caption(message)
    covered = analysis.coverage(df, categories)
    monthly = covered.loc[: min(month, TODAY - 1)]
    complete = set(covered.dropna().index) if len(covered.columns) else set()
    complete = {m for m in complete if m < TODAY}
    if month not in complete:
        st.caption(
            "Partial or missing coverage. Monthly comparisons and forecasts require full dates for each account."
        )
    if s.page == "Overview":
        views.overview(df, month, history, categories, navigate, monthly, complete)
    elif s.page == "Transactions":
        transactions(df, month, False)
    elif s.page == "Insights":
        views.insights(df, month, history, categories, complete)
    else:
        if s.mode != "Demo":
            st.caption(
                "Only closed months with statement dates spanning the full month for each account qualify. Map Statement Start and Statement End when transaction dates alone leave gaps."
            )
        if month >= TODAY:
            st.info(
                "The selected month has not closed. The estimate below starts after the most recent closed month in this selection."
            )
        views.forecasts(monthly)


main()
