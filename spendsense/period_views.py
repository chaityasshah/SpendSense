"""Calendar and monthly budget panels for Streamlit."""

from dataclasses import replace
from decimal import Decimal, DecimalException

import pandas as pd
import streamlit as st

from . import classify, everyday, workspace
from .views import display_rows, money


def rupees(paise):
    return "No data" if paise is None else money(paise / 100)


def prefs(state):
    return state.get("book", state.get("demo_choices", workspace.Book()))


def save(state, book):
    if "book" in state:
        state.book = book
    else:
        state.demo_choices = book
    st.rerun()


def reference_day(state):
    if state.mode == "Demo":
        return state.current.date.max().to_period("M").end_time.normalize()
    return pd.Timestamp.today().normalize()


def notices(report):
    if report["stale"]:
        st.warning(
            f"Stale records · Latest activity or coverage ends {report['latest']:%d %b %Y}."
        )
    if report["partial"]:
        st.caption(
            "Partial coverage · Totals use recorded activity only. Missing dates are not treated as zero."
        )


def breakdown(info):
    st.caption(
        f"Purchases {rupees(info['gross'])}  −  refunds {rupees(info['refunds'])}  =  net spending {rupees(info['net'])}"
    )


def budget_rows(state, end, info):
    book = prefs(state)
    if not book.budgets:
        st.caption("Set a monthly limit on the Budgets page.")
        return
    if info["net"] is None:
        st.info("No data for this month. Budget usage is unavailable.")
        return
    rows = everyday.budgets(state.current, end, book.budgets, book.thresholds)
    st.caption(
        "All accounts · Limits reset on the first of each month. Daily allowance starts tomorrow."
    )
    for name, budget in rows.items():
        left = rupees(abs(budget.remaining)) + (
            " over budget" if budget.remaining < 0 else " left"
        )
        message = f"{name} · {budget.used:.1f}% used · {left}"
        if budget.allowance is not None and not info["partial"]:
            message += f" · {rupees(budget.allowance)}/day"
        if budget.status in ("Over budget", "Limit reached", "High warning"):
            st.error(f"{budget.status} · {message}")
        elif budget.status == "Warning":
            st.warning(message)
        else:
            st.write(message)
        st.progress(
            max(0.0, min(1.0, budget.used / 100)),
            text=f"{rupees(budget.spent)} of {rupees(book.budgets[name])}",
        )


def budget_page(state):
    st.title("Budgets")
    book = prefs(state)
    day = reference_day(state)
    month = st.selectbox(
        "Budget month",
        sorted(set(state.current.month) | {day.to_period("M")}, reverse=True),
        format_func=lambda m: m.strftime("%B %Y"),
    )
    end = min(day, month.end_time.normalize())
    if end < month.start_time:
        st.info("No data for a future month.")
        return
    info = everyday.summary(state.current, end, "This month")
    if state.mode == "Demo":
        st.caption(f"Synthetic demo · As of {day:%d %b %Y}")
    notices(info)
    with st.container(border=True):
        name = st.selectbox(
            "Monthly limit",
            list(dict.fromkeys(["Overall", *classify.CATEGORIES, *book.budgets])),
        )
        with st.form("limits-" + name + "-" + str(book.budgets.get(name))):
            value = st.text_input(
                "Limit (INR)",
                value=f"{book.budgets[name] / 100:.2f}" if name in book.budgets else "",
                max_chars=16,
            )
            st.caption("Warning thresholds apply to all budgets.")
            a, b = st.columns(2)
            low = a.number_input("First warning (%)", 1, 99, int(book.thresholds[0]))
            high = b.number_input("Second warning (%)", 2, 100, int(book.thresholds[1]))
            submit = st.form_submit_button("Save budget", type="primary")
            remove = st.form_submit_button(
                "Remove limit", disabled=name not in book.budgets
            )
            if remove:
                save(
                    state,
                    replace(
                        book,
                        budgets={k: v for k, v in book.budgets.items() if k != name},
                    ),
                )
            if submit:
                try:
                    amount = Decimal(value) * 100
                    if (
                        not amount.is_finite()
                        or not 0 < amount <= 10**14
                        or amount != int(amount)
                        or low >= high
                    ):
                        raise ValueError
                    save(
                        state,
                        replace(
                            book,
                            budgets={**book.budgets, name: int(amount)},
                            thresholds=(low, high),
                        ),
                    )
                except (ValueError, DecimalException):
                    st.error(
                        "Use a positive limit with at most two decimal places and two increasing thresholds."
                    )
    budget_rows(state, end, info)
    if info["pace"] is not None:
        st.write(f"Current month at this pace · **{rupees(info['pace'])}**")
    elif end.day < end.days_in_month:
        st.caption("Pace needs coverage from the start of this month through today.")


def observations(state, df, start, end):
    book = prefs(state)
    found = [
        r
        for r in everyday.unusual(df[df.date <= end], book.dismissed)
        if r["date"] >= start
    ]
    if not found:
        return
    with st.expander(f"Unusual purchases · {len(found)}"):
        st.caption(
            "Spending observations only. Typical variation is the median distance from the median price."
        )
        for r in reversed(found):
            basis = r["merchant"] if r["basis"] == "merchant" else r["category"]
            st.text(f"{r['date']:%d %b} · {r['merchant']} · {rupees(r['amount'])}")
            st.text(
                f"Across {r['count']} earlier {basis} payments, the median was {rupees(r['median'])} and typical variation was {rupees(r['mad'])}."
            )
            if st.button("Dismiss observation", key="hide_" + r["id"]):
                save(state, replace(book, dismissed=[*book.dismissed, r["id"]]))


def period_panel(state, df, period):
    end = reference_day(state)
    info = everyday.summary(df, end, period)
    start = info["start"]
    st.caption(
        ("Synthetic clock · " if state.mode == "Demo" else "")
        + f"{start:%d %b %Y} to {end:%d %b %Y}"
    )
    notices(info)
    if info["net"] is None:
        st.info("No data for this period.")
        return
    values = [
        ("Income", rupees(info["income"])),
        ("Spending", rupees(info["net"])),
        ("Net savings", rupees(info["savings"])),
    ]
    if info["rate"] is not None:
        values.append(("Savings rate", f"{info['rate']:.1f}%"))
    for column, (label, value) in zip(st.columns(len(values)), values, strict=True):
        column.metric(label, value, border=True)
    breakdown(info)
    if period == "This month":
        if info["pace"] is not None:
            st.write(f"Current month at this pace · **{rupees(info['pace'])}**")
        if state.account == "All accounts":
            budget_rows(state, end, info)
    observations(state, df, start, end)
    if period != "Today":
        st.subheader("Daily spending")
        st.dataframe(
            [
                {
                    "Date": d.strftime("%a %d %b"),
                    "Net spending": rupees(value),
                    "Coverage": "Covered"
                    if info["covered"][d]
                    else ("No data" if value is None else "Partial"),
                }
                for d, value in info["days"].items()
            ],
            hide_index=True,
            width="stretch",
        )
    st.subheader("Payments")
    display_rows(df[df.date.between(start, end) & df.kind.isin(["expense", "refund"])])
