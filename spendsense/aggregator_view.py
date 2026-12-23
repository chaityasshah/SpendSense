"""Session-isolated Account Aggregator Simulation."""

from dataclasses import replace
from time import monotonic

import streamlit as st

from . import aggregator as aa
from .views import money

KEY = "aa_simulation"


def render(state, model):
    st.title("Account Aggregator · Simulation")
    st.info(
        "Simulation only · Setu provider verification pending. No bank connection, credentials or personal data."
    )
    st.caption(
        "Purpose: spending analysis. Read-only access to fictional INR transactions, dates, descriptions, amounts and references. Access lasts 10 minutes from request. No payments or exports."
    )
    grant = state.get(KEY)
    if grant is None:
        with st.form("simulation_scope"):
            accounts = st.multiselect(
                "Simulation accounts", aa.ACCOUNTS, default=list(aa.ACCOUNTS)
            )
            left, right = st.columns(2)
            start = left.date_input(
                "From", aa.START, min_value=aa.START, max_value=aa.END
            )
            end = right.date_input(
                "Through", aa.END, min_value=aa.START, max_value=aa.END
            )
            if st.form_submit_button("Request Simulation consent", type="primary"):
                try:
                    state[KEY] = aa.request(accounts, start, end, monotonic())
                except ValueError as exc:
                    st.error(str(exc))
                    return
                st.rerun()
        return

    status = grant.status(monotonic())
    if status == "Expired" and grant.state != "Expired":
        grant = state[KEY] = replace(grant, state="Expired", book=None)
    st.subheader(f"Simulation consent · {status}")
    st.write(
        f"{', '.join(grant.accounts)} · {grant.start:%d %b %Y} through {grant.end:%d %b %Y} inclusive"
    )
    st.caption(
        "Retrieval uses only this scope. Revoking, starting over or clearing the session discards these Simulation results. Expiry is checked on each interaction."
    )
    if status == "Pending":
        st.write(
            "Act as the account holder. Approval permits retrieval but does not fetch any data."
        )
        approve, deny = st.columns(2)
        yes = approve.button("Approve Simulation access", type="primary")
        no = deny.button("Deny Simulation access")
        if yes or no:
            try:
                state[KEY] = grant.decide(yes, monotonic())
            except ValueError as exc:
                st.error(str(exc))
                return
            st.rerun()
    elif status == "Approved":
        outage = st.checkbox("Simulation outage", key="aa_outage")
        col1, col2, col3 = st.columns(3)
        if col2.button("Revoke Simulation access"):
            state[KEY] = grant.revoke()
            st.rerun()
        if col3.button("Expire Simulation now"):
            state[KEY] = replace(grant, expires=monotonic(), book=None)
            st.rerun()
        if col1.button("Fetch Simulation records", type="primary"):
            try:
                updated = grant.fetch(model(), monotonic(), outage=outage)
            except (ConnectionError, ValueError) as exc:
                st.error(str(exc))
            else:
                if updated.book is None:
                    st.info("No Simulation records in the selected period.")
                elif updated.book is grant.book:
                    st.info("Already fetched. No duplicate rows added.")
                else:
                    st.success("Simulation records retrieved and reconciled.")
                grant = state[KEY] = updated
        if grant.book is not None:
            rows = grant.book.current
            st.subheader("Simulation results")
            cols = st.columns(3)
            cols[0].metric("Source rows", len(grant.book.sources))
            cols[1].metric("Net spending", money(rows.spent.sum()))
            cols[2].metric("Income", money(rows.earned.sum()))
            st.caption(
                "Provisional totals. Duplicate copies and matched transfers are excluded. Flagged payments may need review. Your main workspace is unchanged."
            )
            preview = rows[
                ["date", "account", "merchant", "amount", "kind", "flag"]
            ].copy()
            preview["amount"] = preview.amount.map(lambda v: money(v / 100))
            st.dataframe(preview, hide_index=True)
    else:
        st.warning(
            "Simulation access is closed. No records are available. Request new consent to continue."
        )
    if st.button("Start new Simulation"):
        state.pop(KEY, None)
        state.pop("aa_outage", None)
        st.rerun()
