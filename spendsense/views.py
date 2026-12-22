"""Presentation helpers. Inputs are already filtered to the selected accounts."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from . import classify, everyday, recurring
from .forecast import forecast

PURPLE = "#6154E7"
TEAL = "#0Caa91"
COLORS = [PURPLE, TEAL, "#FFA54E", "#5494EC", "#EF718B", "#98A4C0"]


def money(x):
    return f"{'−' if x < 0 else ''}₹{abs(x):,.2f}".removesuffix(".00")


def chart(fig, height=260):
    fig.update_layout(
        height=height,
        margin=dict(t=18, b=32, l=52, r=14),
        font=dict(family="Arial", size=12, color="#556078"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.02, x=1, xanchor="right", yanchor="bottom"),
    )
    fig.update_yaxes(
        gridcolor="#E2E5F0", zeroline=False, tickprefix="₹", tickformat="~s"
    )
    fig.update_xaxes(showgrid=False)
    st.plotly_chart(
        fig, theme=None, config={"displayModeBar": False, "scrollZoom": False}
    )


def lines(frame, height=265):
    fig = go.Figure()
    for i, col in enumerate(frame):
        color = COLORS[i]
        fig.add_scatter(
            x=frame.index.astype(str),
            y=frame[col],
            name=col,
            mode="lines+markers",
            line=dict(color=color, width=3, shape="spline", smoothing=0.65),
            marker=dict(size=7, line=dict(width=1, color="white")),
            fill="tozeroy" if i == 0 else None,
            fillcolor="rgba(97,84,231,.065)",
            hovertemplate="₹%{y:,.2f}<extra>" + col + "</extra>",
        )
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(rangemode="tozero")
    chart(fig, height)


def display_rows(df, full=False):
    out = pd.DataFrame(
        {
            "Date": df.date.dt.strftime("%d %b %Y"),
            "Merchant": df.merchant,
            "Category": df.category,
            "Account": df.account,
            "Amount": (df.amount / 100).map(money),
        }
    )
    if full:
        if "balance" in df and df.balance.notna().any():
            out["Balance"] = df.balance.map(
                lambda x: money(x / 100) if pd.notna(x) else "—"
            )
        out["Type"] = df.kind.str.title()
        out["Review"] = df.flag.str.title()
        out["Reference"] = df.reference
        out["Description"] = df.description
    st.dataframe(out, hide_index=True, width="stretch", row_height=42)


def stats(history, month, comparable):
    prev = history.loc[month - 1] if comparable else None
    values = history.loc[:month].tail(9).copy()
    values["rate"] = values.savings / values.income.replace(0, float("nan")) * 100
    cards = [
        ("income", "Income", "south_west", "green"),
        ("spend", "Spending", "north_east", "orange"),
        ("savings", "Net savings", "savings", "violet"),
        ("rate", "Savings rate", "donut_large", "blue"),
    ]
    if values.income.iloc[-1] <= 0:
        cards = cards[:-1]
    for box, (key, label, icon, color) in zip(
        st.columns(len(cards)), cards, strict=True
    ):
        value = values[key].iloc[-1]
        delta = None
        if prev is not None:
            old = values[key].iloc[-2]
            if pd.notna(old) and pd.notna(value):
                if key == "rate":
                    delta = f"{value - old:+.1f} pts"
                elif old:
                    delta = f"{(value - old) / abs(old):+.1%}"
        show = (
            "—"
            if pd.isna(value)
            else f"{value:.1f}%"
            if key == "rate"
            else money(value)
        )
        box.metric(
            f":{color}[:material/{icon}:]  {label}",
            show,
            delta,
            border=True,
            delta_color="inverse" if key == "spend" else "normal",
            help="Change from the prior calendar month across the selected accounts. Savings rate requires income.",
        )


def overview(df, month, history, categories, go_to, monthly, complete):
    now = df[df.month == month]
    comparable = {month, month - 1} <= complete
    stats(history, month, comparable)
    estimate = forecast(monthly) if month in complete else None
    top = categories.loc[month]
    avg = money(now.spent.sum() / month.days_in_month) if month in complete else "—"
    with st.container(horizontal=True):
        st.badge(f"{now.kind.ne('duplicate').sum():,} transactions", color="blue")
        st.badge(f"Daily average · {avg}", color="gray")
        if (top > 0).any():
            st.badge(f"Top category · {top.idxmax()}", color="orange")
        if estimate and estimate["total"] is not None:
            st.badge(f"Next month · {money(estimate['total'])}", color="violet")
        else:
            st.badge("Next month · insufficient history", color="gray")
    left, right = st.columns([1.44, 1])
    with left.container(border=True):
        title, control = st.columns([3, 2], vertical_alignment="center")
        title.subheader("Cash flow")
        size = control.segmented_control(
            "Months",
            ["6M", "1Y"],
            default="6M",
            required=True,
            label_visibility="collapsed",
        )
        last = history.loc[:month].tail(6 if size == "6M" else 12)
        series = last[["income", "spend"]].rename(
            columns={"income": "Income", "spend": "Spending"}
        )
        series = series.reindex(pd.period_range(series.index.min(), month, freq="M"))
        series.index = series.index.strftime("%b %y")
        lines(series)
    with right.container(border=True):
        st.subheader("Spending by category")
        amounts = categories.loc[month]
        amounts = amounts[amounts > 0].sort_values(ascending=False)
        if len(amounts) > 6:
            amounts = pd.concat(
                [amounts.iloc[:5], pd.Series({"Remaining": amounts.iloc[5:].sum()})]
            )
        if not amounts.empty:
            fig = go.Figure(
                go.Pie(
                    labels=amounts.index,
                    values=amounts,
                    hole=0.75,
                    sort=False,
                    textinfo="none",
                    marker=dict(colors=COLORS, line=dict(width=3, color="#F6F7FB")),
                    hovertemplate="%{label}<br>₹%{value:,.2f} · %{percent}<extra></extra>",
                )
            )
            fig.update_layout(
                annotations=[
                    dict(
                        text="<b>" + money(now.spent.sum()) + "</b><br>Net spending",
                        font_size=14,
                        x=0.29,
                        y=0.5,
                        xanchor="center",
                        yanchor="middle",
                        showarrow=False,
                    )
                ]
            )
            fig.update_traces(domain=dict(x=[0, 0.58]))
            chart_donut(fig, amounts)
            if (categories.loc[month] < 0).any():
                st.caption("Chart excludes categories with net credits.")
        else:
            st.info("No positive category spending to display.")
    left, right = st.columns([1.44, 1])
    with left.container(border=True):
        a, b = st.columns([3, 1], vertical_alignment="center")
        a.subheader("Recent transactions")
        if b.button(
            "View all",
            type="tertiary",
            icon=":material/arrow_forward:",
            icon_position="right",
        ):
            go_to("Transactions")
        display_rows(now[now.kind != "duplicate"].head(6))
    with right.container(border=True):
        st.subheader("Spending insights")
        for i, (name, amount) in enumerate(amounts.head(3).items()):
            old = categories.loc[month - 1, name] if comparable else None
            detail = f"{money(amount)} spent this month."
            if (
                old is not None
                and old > 0
                and abs(amount - old) >= 100
                and abs(amount - old) >= old * 0.10
            ):
                detail = f"{money(abs(amount - old))} {'more' if amount >= old else 'less'} than {(month - 1).strftime('%B')} ({abs(amount - old) / old:.0%})."
            if st.button(
                f"{name}   ·   {money(amount)}",
                icon=":material/chevron_right:",
                key="ins" + str(i),
                type="tertiary",
            ):
                go_to("Transactions", name)
            st.caption(detail)
        if amounts.empty:
            st.caption("Select a month with expenses to see insights.")


def chart_donut(fig, amounts):
    # Annotations keep the value legend aligned independently of slice size.
    fig.update_layout(
        showlegend=False,
        height=265,
        margin=dict(t=0, b=0, l=0, r=0),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#29334D", family="Arial"),
    )
    for i, (name, value) in enumerate(amounts.items()):
        y = 0.5 + (len(amounts) - 1 - 2 * i) * 0.065
        fig.add_annotation(
            x=0.59,
            y=y,
            xanchor="left",
            showarrow=False,
            text=f"<span style='color:{COLORS[i]}'>●</span>  {name}",
            font_size=12,
        )
        fig.add_annotation(
            x=1,
            y=y,
            xanchor="right",
            showarrow=False,
            text=f"<b>{value / amounts.sum():.0%}</b>",
        )
    st.plotly_chart(fig, theme=None, config={"displayModeBar": False})


def insights(df, month, history, categories, complete, records):
    now = df[df.month == month]
    patterns(df, month, history, categories, complete)
    a, b = st.columns(2)
    for box, field, title in [
        (a, "merchant", "Top merchants"),
        (b, "account", "By account"),
    ]:
        with box.container(border=True):
            st.subheader(title)
            top = (
                now[now.kind.isin(["expense", "refund"])]
                .groupby(field)
                .spent.sum()
                .nlargest(8)
                .sort_values()
            )
            fig = go.Figure(
                go.Bar(
                    x=top.values,
                    y=top.index,
                    orientation="h",
                    marker_color=PURPLE,
                    hovertemplate="%{y} · ₹%{x:,.2f}<extra></extra>",
                )
            )
            fig.update_yaxes(visible=True)
            fig.update_layout(yaxis_type="category")
            fig.update_yaxes(tickprefix="")
            fig.update_layout(
                height=290,
                margin=dict(t=5, b=30, r=15, l=85),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                xaxis_tickprefix="₹",
            )
            st.plotly_chart(fig, theme=None, config={"displayModeBar": False})
    a, b = st.columns([1.5, 1])
    with a.container(border=True):
        st.subheader("Daily spending")
        days = pd.date_range(month.start_time, month.end_time)
        daily = now.groupby("date").spent.sum().reindex(days)
        coverage = everyday.coverage_days(records, days[0], days[-1])
        daily.loc[coverage] = daily.loc[coverage].fillna(0)
        grid = pd.DataFrame(
            {
                "week": (days.day - 1 + days[0].weekday()) // 7,
                "day": days.weekday,
                "spend": daily.values,
                "number": days.day,
            }
        )
        mat = grid.pivot(index="week", columns="day", values="spend")
        nums = grid.pivot(index="week", columns="day", values="number")
        fig = go.Figure(
            go.Heatmap(
                z=mat.values,
                text=nums.fillna("").values,
                texttemplate="%{text}",
                x=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                colorscale=["#ECEAFE", PURPLE],
                xgap=5,
                ygap=5,
                showscale=False,
                hoverongaps=False,
                hovertemplate="Day %{text} · ₹%{z:,.2f}<extra></extra>",
            )
        )
        fig.update_yaxes(visible=False, autorange="reversed")
        chart(fig, 230)
        st.caption(
            f"Average per calendar day · {money(daily.mean())} including days without records"
            if month in complete
            else "Partial month. Blank dates have no imported records."
        )
    with b.container(border=True):
        st.subheader("Savings history")
        lines(
            history.loc[:month, ["savings"]]
            .tail(12)
            .rename(columns={"savings": "Net savings"})
        )


def forecasts(monthly):
    f = forecast(monthly)
    if f["total"] is None:
        st.info(f["note"])
        return
    a, b, c = st.columns(3)
    a.metric("Estimate · " + f["target_month"], money(f["total"]), border=True)
    b.metric("History", str(f["months"]) + " months", border=True)
    c.metric(
        "Mean absolute error",
        money(f["mae"]) if f["mae"] is not None else "—",
        border=True,
    )
    st.write("**Selected method**", f["method"])
    if not f["method_mae"]:
        st.caption(
            "Last-month baseline MAE unavailable until a second complete month is observed."
        )
    else:
        st.dataframe(
            [
                {
                    "Method": name,
                    "MAE": money(error),
                    "Months scored": len(f["backtest"]),
                }
                for name, error in f["method_mae"].items()
            ],
            hide_index=True,
        )
    st.caption(
        "Target is monthly purchases less posted refunds. Predictions are floored at zero. Subscription projections are excluded."
    )
    st.caption(f["note"])
    if f["validation_mae"]:
        st.caption(
            "Method chosen by lowest historical error on the validation months. The test months are used for reporting when a holdout is available."
        )
    if f["breakdown"]:
        st.subheader("Expected spending")
        current = monthly.iloc[-1]
        rest = current.sum() - sum(current.get(k, 0) for k in f["breakdown"])
        st.dataframe(
            [
                {
                    "Category": k,
                    "Last month": money(current.get(k, rest)),
                    "Estimate": money(v),
                    "Historical error": money(f["category_mae"][k])
                    if k in f["category_mae"]
                    else "—",
                }
                for k, v in f["breakdown"].items()
            ],
            hide_index=True,
        )
    if not f["backtest"].empty:
        st.subheader("Actual vs predicted")
        lines(
            f["backtest"]
            .set_index("month")
            .rename(
                columns={
                    "actual": "Actual",
                    "predicted": "Forecast",
                    "baseline": "Last month",
                }
            )
        )
        st.caption(
            (
                "Held-out test months"
                if f["is_holdout"]
                else "Rolling historical estimates"
            )
            + f" · Last-month baseline error {money(f['baseline_mae'])}. Lower is better."
        )
    with st.expander("How estimates are selected"):
        st.write(
            "The app compares last month, a three-month average and, with enough history, ridge regression. Each estimate uses only earlier months. Category estimates need six complete months, spending in at least two of the last three and total absolute errors within 25% of spending over those three months."
        )
        if f["validation_mae"]:
            st.table(
                [
                    {"Method": k, "Validation error": money(v)}
                    for k, v in f["validation_mae"].items()
                ]
            )


def model_report():
    report = classify.metrics()
    st.caption(
        f"{report['rows']} synthetic purchase examples · {report['classes']} classes · TF-IDF and logistic regression"
    )
    name = st.segmented_control(
        "Evaluation",
        ["Grouped descriptions", "Unfamiliar merchants"],
        default="Grouped descriptions",
        required=True,
    )
    test = report["grouped" if name == "Grouped descriptions" else "unseen"]
    st.write(
        f"{test['n']} examples evaluated before manual review. {test['review_rate']:.1%} flagged by the model."
    )
    st.table(
        [
            {
                "Method": name,
                **{
                    k.replace("_", " ").title(): f"{test[key][k]:.3f}"
                    for k in ["precision", "recall", "macro_f1"]
                },
            }
            for key, name in [
                ("model", "Logistic regression"),
                ("baseline", "Keyword rules"),
            ]
        ]
    )
    from .benchmark import evaluate_pairs

    st.subheader("Reconciliation accuracy")
    st.caption(
        "17 labelled synthetic pairs. Only automatic decisions count as detections. Ambiguous true matches left for review reduce recall."
    )
    pairs = pd.DataFrame(evaluate_pairs())
    for name in ("Precision", "Recall"):
        pairs[name] = pairs[name].map(lambda value: f"{value:.1%}")
    st.table(pairs)
    st.subheader("Confusion matrix")
    st.caption(
        "Rows are known categories. Columns are predictions. Scroll to inspect all classes."
    )
    st.dataframe(
        pd.DataFrame(
            test["model"]["confusion"], columns=report["labels"], index=report["labels"]
        )
    )
    st.info(
        "Synthetic performance may not carry over to real statements. Descriptions below the confidence threshold are sent to review. The same classifier runs on both the full demo and CSV imports."
    )


def home(local, reset, navigate):
    st.badge("SpendSense    /    Personal finance", color="violet")
    st.title("Where did your money go?")
    st.write(
        "Bring UPI, card and wallet activity together. Check what counted, compare months and see what you might spend next."
    )
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader(":material/insights:  Explore 36 months")
        st.write(
            "Four fictional accounts, monthly subscriptions and a pair of ₹450 lunch charges to investigate."
        )
        st.button("Start fresh demo", type="primary", on_click=reset, args=("Demo",))
        st.caption("Replaces the active session with synthetic data.")
    with right.container(border=True):
        st.subheader(":material/description:  Compare statements")
        st.write(
            "Map three sample CSV layouts and check the imported totals before accepting them."
        )
        if st.button("Choose statements", icon=":material/upload_file:"):
            navigate("Import data")
        st.caption(
            "Local imports enabled."
            if local
            else "Only bundled examples are available in demo mode."
        )
    st.subheader("Follow one payment")
    st.write(
        "Open Review center and check the two Swiggy rows. Confirm a duplicate and look for a ₹450 drop in spending on Overview. Use Undo to restore both charges."
    )


def review_stats(df, base):
    st.subheader("Review workload")
    a, b, c = st.columns(3)
    a.metric("Initially flagged", f"{base.flag.ne('').mean():.1%}")
    b.metric("Still pending", f"{df.flag.ne('').mean():.1%}")
    c.metric("Reviewed rows", int(df.edited.sum()))
    st.caption(
        f"Across {len(df):,} source rows, including duplicate, transfer, refund and category flags. Each row counts once."
    )


def settings(state, local, reset):
    st.title("Session settings")
    st.write(
        "Local imports enabled on this computer."
        if local
        else "Synthetic demo only. Personal uploads are disabled."
    )
    st.caption(
        "Only the synthetic history and trained classifier are shared. Imports and decisions stay in this session. Clearing it leaves your original files untouched."
    )
    if "base" in state:
        review_stats(state.current, state.base)
        grouped = state.current.groupby("account").agg(
            Records=("id", "size"), First=("date", "min"), Latest=("date", "max")
        )
        st.dataframe(grouped)
        st.write(f"{len(state.actions)} saved decisions in this session.")
    st.button("Reset to synthetic demo", on_click=reset, args=("Demo",))
    st.button("Clear all session data", on_click=reset, args=("Empty",), type="primary")


def patterns(df, month, history, categories, complete):
    now = df[df.month == month]
    current = categories.loc[month]
    compare = {month, month - 1} <= complete
    with st.container(border=True):
        st.subheader("What changed?")
        if month in complete:
            daily = (
                now.groupby("date")
                .spent.sum()
                .reindex(pd.date_range(month.start_time, month.end_time), fill_value=0)
            )
            weekend = daily.index.dayofweek >= 5
            a, b = daily[weekend].mean(), daily[~weekend].mean()
            st.write(
                f"Spending averaged **{money(a)}** per weekend day and **{money(b)}** per weekday."
            )
        if compare:
            prior = history.loc[month - 1]
            latest = history.loc[month]
            if prior.income > 0 and latest.income > 0:
                st.write(
                    f"Your savings rate went from **{prior.savings / prior.income:.1%}** to **{latest.savings / latest.income:.1%}**."
                )
            explanations = {
                name: change
                for name in current.index
                if (change := recurring.explain(df, month, name))
            }
            if explanations:
                choice = st.selectbox(
                    "Explain category",
                    sorted(explanations, key=lambda k: -abs(explanations[k].delta)),
                )
                change = explanations[choice]
                direction = "increased" if change.delta > 0 else "decreased"
                st.write(
                    f"**{choice} {direction} by {money(abs(change.delta) / 100)}** ({change.delta / change.previous:+.1%})."
                )
                for name, value in change.drivers:
                    movement = "more" if value > 0 else "less"
                    st.text(
                        f"You spent {money(abs(value) / 100)} {movement} at {name}."
                    )
                if change.rest:
                    remaining = (
                        "Other restaurants" if choice == "Dining" else "Other merchants"
                    )
                    movement = "more" if change.rest > 0 else "less"
                    st.text(
                        f"You spent {money(abs(change.rest) / 100)} {movement} at {remaining.lower()} combined."
                    )
                for period, count, total in zip(
                    [month - 1, month],
                    change.counts,
                    [change.previous, change.current],
                    strict=True,
                ):
                    label = period.strftime("%B %Y")
                    if count:
                        average = round(total / count)
                        residual = total - count * average
                        adjustment = (
                            f" + ({money(residual / 100)} rounding)" if residual else ""
                        )
                        st.write(
                            f"{label} · {count} payments × {money(average / 100)} average{adjustment} = **{money(total / 100)}**"
                        )
                    else:
                        st.write(f"{label} · No payments")
                    with st.expander(f"See {choice} payments for {label}"):
                        display_rows(
                            df[
                                df.category.eq(choice)
                                & df.month.eq(period)
                                & df.kind.isin(["expense", "refund"])
                            ],
                            True,
                        )
            else:
                st.caption(
                    "No category with prior spending changed by both INR 100 and 10%."
                )
            st.caption(
                "Compared with the previous complete month. Net payments include refunds as credits."
            )
        else:
            st.caption(
                "Month-to-month changes need two consecutive months of coverage."
            )
        if month in complete:
            with st.expander("Compare weekend and weekday purchases"):
                day_type = st.radio(
                    "Day group", ["Weekend", "Weekday"], horizontal=True
                )
                display_rows(
                    now[
                        now.spent.ne(0)
                        & (now.date.dt.dayofweek.ge(5) == (day_type == "Weekend"))
                    ]
                )
