"""M4 presentation. Estimates never enter the ledger."""

from decimal import Decimal, DecimalException

import pandas as pd
import streamlit as st

from . import recurring, workspace
from .views import money


def show(state):
    st.title("Subscriptions")
    records = state.current
    end = records.date.max()
    if "covered_to" in records:
        through = records.loc[~records.incomplete, "covered_to"].max()
        if pd.notna(through):
            end = max(end, through)
    book = state.get("book", state.get("demo_choices", workspace.Book()))
    suggestions = recurring.detect(records, end)
    st.caption(
        f"All accounts through {end:%d %b %Y}. Estimates only. These renewals never change spending or forecasts."
    )
    if records.flag.eq("duplicate").any():
        st.caption(
            "Possible duplicates can affect patterns. Review them first for a clearer estimate."
        )
    active = []
    excluded = []
    bills = []
    for item in suggestions:
        status, amount, freq = book.subscriptions.get(
            item.key, ("Suggested", item.amount, item.frequency)
        )
        if status == "Confirmed":
            amount, freq = item.amount, item.frequency
        due = (
            item.next_date
            if freq == item.frequency
            else recurring.renewal(item.last, freq)
        )
        monthly, annual = recurring.costs(amount, freq)
        row = {
            "Merchant": item.merchant,
            "Charge": money(amount / 100),
            "Frequency": freq,
            "Last paid": item.last.strftime("%d %b %Y"),
            "Expected": due.strftime("%d %b %Y") if due is not None else "Complete",
            "Monthly": money(monthly / 100),
            "Annual": money(annual / 100),
            "Confidence": item.confidence,
            "Review": ", ".join(item.flags) or "None",
            "Decision": status,
        }
        if item.kind != "Subscription":
            row["Type"] = item.kind
            row["Annual"] = row["Monthly"] = "Excluded"
            bills.append(row)
        elif status in ("Dismissed", "Cancelled") or (
            "Cancellation" in item.flags and status == "Suggested"
        ):
            excluded.append((item, row))
        else:
            active.append((item, row, annual))
    annual = sum(entry[2] for entry in active)
    left, right = st.columns(2)
    left.metric("Estimated monthly cost", money((annual + 6) // 12 / 100), border=True)
    right.metric("Estimated annual cost", money(annual / 100), border=True)
    st.caption(
        "Includes likely and confirmed subscriptions at the latest or edited price. Weekly estimates use 52 payments per year. Missing data can look like a missed renewal."
    )
    if active:
        st.dataframe([entry[1] for entry in active], hide_index=True, width="stretch")
    else:
        st.info(
            "No active subscriptions found. A suggestion needs at least three similar payments."
        )
    if bills:
        with st.expander("Recurring bills · excluded from subscription totals"):
            st.dataframe(bills, hide_index=True, width="stretch")
    if excluded:
        with st.expander(
            "Dismissed or cancelled · excluded from totals", expanded=True
        ):
            st.dataframe([row for _, row in excluded], hide_index=True, width="stretch")
    choices = [(i, r) for i, r, _ in active] + excluded
    if not choices:
        return
    st.subheader("Review a suggestion")
    labels = {
        i.key: (f"{i.merchant} ({money(i.amount / 100)})" if i.split else i.merchant)
        for i, _ in choices
    }
    selected = st.selectbox("Recurring merchant", list(labels), format_func=labels.get)
    item, row = next(pair for pair in choices if pair[0].key == selected)
    status, amount, freq = book.subscriptions.get(
        item.key, ("Suggested", item.amount, item.frequency)
    )
    if item.flags:
        st.warning("Check this renewal · " + ", ".join(item.flags))
    st.text(
        f"{item.merchant} · {row['Decision']} · Last charge {money(item.amount / 100)}"
    )

    def decide(decision, price, period):
        updated = book.decide(item.key, decision, price, period)
        if "book" in state:
            state.book = updated
        else:
            state.demo_choices = updated
        st.rerun()

    a, b, c = st.columns(3)
    if a.button("Confirm", help="Use the detected frequency and latest charge."):
        decide("Confirmed", item.amount, item.frequency)
    if b.button("Dismiss"):
        decide("Dismissed", amount, freq)
    if c.button("Mark cancelled"):
        decide("Cancelled", amount, freq)
    with (
        st.expander("Edit renewal estimate"),
        st.form("renewal-" + workspace.token((item.key, status, amount, freq))),
    ):
        value = st.text_input("Charge (INR)", value=f"{amount / 100:.2f}", max_chars=16)
        options = list(recurring.FREQUENCIES)
        cycle = st.selectbox("Frequency", options, index=options.index(freq))
        if st.form_submit_button("Save estimate"):
            try:
                price = Decimal(value) * 100
                if (
                    not price.is_finite()
                    or price != int(price)
                    or not 0 < price <= 10**14
                ):
                    raise ValueError
                decide("Edited", int(price), cycle)
            except (DecimalException, ValueError):
                st.error("Enter a positive amount with at most two decimal places.")
    with st.expander("See posted charges"):
        paid = records[records.kind.eq("expense")]
        linked = paid[paid.description.map(recurring.alias).eq(item.merchant)]
        if item.split:
            linked = linked[linked.amount.eq(-item.amount)]
        st.dataframe(
            linked[["date", "merchant", "account"]].assign(
                Charge=linked.amount.map(lambda n: money(-n / 100))
            ),
            hide_index=True,
        )
