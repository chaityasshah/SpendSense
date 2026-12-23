"""Streamlit entry point. The deployed default only exposes synthetic data."""

import hashlib
import os
from decimal import Decimal, DecimalException
from pathlib import Path

import pandas as pd
import streamlit as st

from spendsense import (
    analysis,
    classify,
    demo,
    everyday,
    ledger,
    period_views,
    statements,
    subscriptions,
    views,
    workspace,
)
from spendsense.imports import account_hint
from spendsense.views import money

st.set_page_config(
    page_title="SpendSense",
    page_icon=":material/account_balance_wallet:",
    layout="wide",
)
ROOT = Path(__file__).resolve().parent
LOCAL = (
    not globals().get("SYNTHETIC_ONLY", False)
    and os.environ.get("SPENDSENSE_LOCAL") == "1"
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
    if page != "Scan receipts":
        s.pop("ocr_result", None)
    s.page = page
    s.focus = category
    st.rerun()


def install(book, mode, *, fresh=False):
    # Validate and replay completely before discarding the current view.
    base, actions = book.replay()
    if fresh or base.empty:
        reset(mode if not base.empty else "Empty")
    if not base.empty:
        s.book = book
        s.base = base
        s.actions = actions
        s.mode = mode
        s.pop("period", None)
        s.pop("account", None)
        navigate("Overview")
    st.rerun()


def session_files():
    if not LOCAL:
        return
    st.subheader("Session backup")
    if "book" in s:
        st.warning(
            "Sensitive financial data. This JSON includes parsed payments and your edits. Keep it private. Clearing the session will not delete your download."
        )
        try:
            data = workspace.dump(s.book)
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.download_button(
                "Export session JSON",
                data,
                file_name="spendsense-session-v1.json",
                mime="application/json",
                on_click="ignore",
            )
    else:
        st.caption(
            "Import statements or add cash to enable export. You can restore a saved session below."
        )
    upload = st.file_uploader(
        "Restore session JSON", type="json", key=f"backup{s.generation}"
    )
    if upload is not None:
        st.caption("Restore replaces this workspace, including any unsaved changes.")
        if st.button("Confirm restore and replace"):
            try:
                candidate = workspace.restore(upload.getvalue(), model())
            except ValueError as exc:
                st.error(str(exc))
            else:
                install(candidate, "Local", fresh=True)


def cash_form():
    if not LOCAL or s.mode == "Demo":
        return
    with st.expander("Add or edit cash"):
        book = s.get("book", workspace.Book())
        cash = (
            {}
            if "current" not in s
            else {
                r.id: r for r in s.current.itertuples() if r.account == workspace.CASH
            }
        )
        uid = st.selectbox(
            "Cash entry",
            ["", *cash],
            format_func=lambda k: (
                f"{cash[k].merchant} · {money(-cash[k].amount / 100)}"
                if k
                else "New purchase"
            ),
        )
        row = cash.get(uid)
        with st.form(f"cash-{s.generation}-{uid}-{len(book.history)}"):
            when = st.date_input(
                "Purchase date",
                value=row.date.date() if row else "today",
                min_value=pd.Timestamp("1900-01-01"),
                max_value=pd.Timestamp("2199-12-31"),
            )
            merchant = st.text_input(
                "Cash merchant", value=row.merchant if row else "", max_chars=256
            )
            value = st.text_input(
                "Cash amount (INR)",
                value=f"{-row.amount / 100:.2f}" if row else "",
                max_chars=16,
            )
            cats = classify.CATEGORIES
            category = st.selectbox(
                "Cash category",
                cats,
                index=cats.index(row.category)
                if row and row.category in cats
                else len(cats) - 1,
            )
            if st.form_submit_button("Save cash purchase"):
                try:
                    amount = Decimal(value.strip()) * 100
                    if (
                        not amount.is_finite()
                        or not 0 < amount <= 10**14
                        or amount != int(amount)
                    ):
                        raise ValueError
                    updated = book.cash(
                        when.isoformat(),
                        merchant.strip(),
                        int(amount),
                        category,
                        uid or None,
                    )
                    install(updated, "Sample" if s.mode == "Sample" else "Local")
                except (DecimalException, ValueError, OverflowError):
                    st.error(
                        "Enter a merchant and positive rupee amount with up to two decimal places."
                    )


def import_data():
    st.title("Import statements")
    st.caption(
        "Preview statements before importing. Append keeps decisions. Replace clears existing records and edits."
    )
    local = (
        LOCAL
        and st.radio("Source", ["Sample files", "Personal files"], horizontal=True)
        == "Personal files"
    )
    mode = "Local" if local else "Sample"
    prior = s.get("book") if s.mode == mode else None
    if "base" in s and st.button("Cancel import"):
        navigate("Overview")
    if local and s.mode == "Empty":
        cash_form()
    if local:
        st.info(
            "These files are processed on this computer. Use account nicknames. Clear the session when finished."
        )
        uploaded = st.file_uploader(
            "Choose CSV, Excel or text PDF statements",
            type=["csv", "xlsx", "pdf"],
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
        ext = Path(name).suffix.lower()
        header = sheet = 0
        password = ""
        try:
            if ext == ".xlsx":
                names = statements.sheets(content)
                sheet = st.selectbox(
                    f"File {i + 1} worksheet",
                    range(len(names)),
                    format_func=names.__getitem__,
                    key=key + "sheet",
                )
                key += f"-{sheet}-"
                digest = hashlib.sha256(f"{digest}:{sheet}".encode()).hexdigest()
            if local and ext in {".xlsx", ".csv"}:
                header = st.number_input(
                    f"File {i + 1} header row (0 for automatic)",
                    0,
                    20100,
                    0,
                    key=key + "header",
                )
                key += str(header)
            if ext == ".pdf":
                password = st.text_input(
                    f"File {i + 1} PDF password (if required)",
                    type="password",
                    key=key + "password",
                )
            frame = statements.read_statement(
                content, ext, sheet=sheet, header=header, password=password
            )
        except ValueError as exc:
            st.error(f"File {i + 1} - {exc} Your workspace is unchanged.")
            return
        if prior and any(
            r["statement"] == workspace.token(digest) for r in prior.sources
        ):
            st.info(
                f"File {i + 1} already imported. Append skips it. Replace resets the workspace."
            )
        with st.expander(f"File {i + 1} · {name}", expanded=i == 0):
            if "header" in frame.attrs:
                st.caption(
                    f"Header row {frame.attrs['header']}. Row numbers below start at 2 after the header."
                )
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
                help="For UPI exports use the same nickname as the bank account that funded the payment.",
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
                st.text("\n".join(errors))
                bad += len(errors)
            if not parsed.empty:
                try:
                    for warning in statements.checks(frame, parsed, errors):
                        st.warning(warning)
                    if "summary" in frame.attrs:
                        st.caption(
                            "PDF row count, debits and credits match the summary."
                        )
                except ValueError as exc:
                    st.error(str(exc))
                    return
                parsed["statement"] = digest
                # Cross-file reference matches are evidence for a suggestion, not proof of ownership.
                if valid and not mapping["account"]:
                    shared = ["date", "amount", "reference"]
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
                        original_account = acc.strip()
                        selected = st.radio(
                            "Matching payments found. Which account owns this file?",
                            [*choices, acc.strip()],
                            index=None,
                            key=key + "match",
                            format_func=lambda value, original=original_account: (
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
                preview = parsed[["date", "description", "amount", "reference"]].copy()
                preview["amount"] = preview.amount.map(lambda x: money(x / 100))
                if parsed.balance.notna().any():
                    preview["Balance"] = parsed.balance.map(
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
    if local:
        st.caption(
            "Positive amounts normally count as money in. For a card with positive charges, select Positive amounts are purchases. Give UPI payments and their bank account the same nickname."
        )
        confirmation = hashlib.sha256(
            repr(
                [
                    (
                        df.statement.iloc[0],
                        df.account.iloc[0],
                        tuple(df.amount),
                        tuple(df.date),
                    )
                    for df in valid
                ]
            ).encode()
        ).hexdigest()
        if not st.checkbox(
            "I checked date order, signs, funding accounts and warnings",
            key="checked" + confirmation,
        ):
            return
    append = prior is not None and st.button("Append to workspace", type="primary")
    replace_all = st.button(
        "Import and replace workspace", icon=":material/file_upload:"
    )
    if append or replace_all:
        try:
            candidate = workspace.stage(
                prior if append else None, pd.concat(valid, ignore_index=True), model()
            )
        except ValueError:
            st.error(
                "Could not import this batch. Check identifiers, dates, amounts and the 20,000-row session limit. Your previous data is unchanged."
            )
            return
        install(candidate, mode, fresh=True)


def editor(df, uid):
    row = df[df.id == uid].iloc[0]
    st.subheader("Transaction detail")
    for entry in s.book.history if "book" in s else []:
        if entry[:2] == ["receipt", uid]:
            st.text(f"Receipt linked: {entry[3]} on {entry[2]}")
    st.text(f"{row.description}   ·   {money(row.amount / 100)}")
    st.caption(row.reason or "Select a category or change how this row counts.")
    if pd.notna(row.confidence):
        st.caption(f"Original model score · {row.confidence:.0%}")
    if row.related:
        st.caption("Related record")
        views.display_rows(df[df.id == row.related])
    with st.expander("Source evidence"):
        linked = df[df.transaction_id == row.transaction_id]
        for _, record in linked.iterrows():
            st.text(record.source)
            st.text(record.get("raw_row", record.description))
    if row.account == workspace.CASH:
        st.caption("Use Add or edit cash on Overview to correct this purchase.")
        return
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
        if "book" in s:
            install(s.book.review(uid, kind, category), s.mode)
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
            ("Budgets", "savings"),
            ("Insights", "monitoring"),
            ("Subscriptions", "event_repeat"),
            ("Forecast", "query_stats"),
            ("Review center", "fact_check"),
            ("Import data", "upload_file"),
            ("AA Simulation", "account_balance"),
            ("Model report", "model_training"),
            ("Session settings", "settings"),
        ]
        if LOCAL:
            pages.insert(-2, ("Scan receipts", "document_scanner"))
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
                not in (
                    "Home",
                    "Scan receipts",
                    "AA Simulation",
                    "Import data",
                    "Model report",
                    "Session settings",
                ),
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
        if "book" in s and s.book.history:
            label = (
                "Undo cash entry"
                if s.book.history[-1][0] == "cash"
                else "Undo receipt link"
                if s.book.history[-1][0] == "receipt"
                else "Undo last decision"
            )
            if st.button(label, icon=":material/undo:"):
                install(s.book.undo(), s.mode)
        elif s.actions and st.button("Undo last decision", icon=":material/undo:"):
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
    if s.page == "AA Simulation":
        from spendsense.aggregator_view import render

        render(s, model)
        return
    if s.page == "Session settings":
        session_files()
        views.settings(s, LOCAL, reset)
        return
    if LOCAL and s.page == "Scan receipts":
        from spendsense.scan_view import render

        render(s, install, model)
        return
    if s.page == "Import data":
        import_data()
        return
    if s.page == "Budgets":
        period_views.budget_page(s)
        return
    if s.page == "Subscriptions":
        subscriptions.show(s)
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
    if s.page == "Overview":
        scope = st.radio(
            "Overview period",
            ["Selected month", "Today", "This week", "This month"],
            horizontal=True,
        )
        if scope != "Selected month":
            if df.flag.ne("").any():
                st.caption("Provisional totals. Some transactions still need review.")
            cash_form()
            period_views.period_panel(s, df, scope)
            return
    events = analysis.transactions(df)
    history, categories = analysis.summaries(events if not events.empty else df)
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
    if "book" in s:
        missing = workspace.unmatched(df[df.month == month])
        if missing:
            st.warning(
                f"{money(missing / 100)} in possible transfers. Check for missing card, wallet or bank statements. Totals are provisional until reviewed."
            )
        with st.expander("Account coverage and gaps"):
            for name, group in df.groupby("account"):
                if name == workspace.CASH:
                    st.text("Cash covers entered purchases only.")
                    continue
                gaps = analysis.coverage(group, categories).isna().all(axis=1)
                st.text(
                    f"{name} · {group.covered_from.min():%d %b %Y} to {group.covered_to.max():%d %b %Y} · Latest activity {group.date.max():%d %b %Y}"
                )
                if gaps.any():
                    st.text(
                        "Partial or missing months: "
                        + ", ".join(map(str, gaps[gaps].index))
                    )
    covered = (
        analysis.coverage(df[df.account != workspace.CASH], categories)
        if (df.account != workspace.CASH).any()
        else categories * float("nan")
    )
    monthly = covered.loc[: min(month, TODAY - 1)]
    complete = set(covered.dropna().index) if len(covered.columns) else set()
    complete = {m for m in complete if m < TODAY}
    if month not in complete:
        st.caption(
            "Partial or missing coverage. Monthly comparisons and forecasts require full dates for each account."
        )
    if s.page == "Overview":
        cash_form()
        snapshot = everyday.summary(
            df,
            min(
                month.end_time.normalize(),
                max(month.start_time, period_views.reference_day(s)),
            ),
            "This month",
        )
        if s.mode != "Demo" and snapshot["latest"] < pd.Timestamp.today().normalize():
            st.caption(f"Stale records through {snapshot['latest']:%d %b %Y}.")
        period_views.breakdown(everyday.totals(events[events.month == month]))
        views.overview(events, month, history, categories, navigate, monthly, complete)
        period_views.observations(s, df, month.start_time, month.end_time)
    elif s.page == "Transactions":
        transactions(df, month, False)
    elif s.page == "Insights":
        views.insights(events, month, history, categories, complete, df)
    else:
        if s.mode != "Demo":
            st.caption(
                "Only closed months with statement dates spanning the full month for each account qualify. Map Statement Start and Statement End when transaction dates alone leave gaps."
            )
        if month >= TODAY:
            st.info(
                "The selected month has not closed. The estimate below starts after the most recent closed month in this selection."
            )
        st.caption(f"Recorded amounts for {month.strftime('%B %Y')}")
        period_views.breakdown(everyday.totals(events[events.month == month]))
        views.forecasts(monthly)


main()
