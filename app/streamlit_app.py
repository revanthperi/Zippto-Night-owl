"""Zippto Night Owl dashboard: are late-night orders making or losing money?"""
import os
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Zippto Night Owl", page_icon="🦉", layout="wide")
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# Colours (validated categorical slots 1-3; red only marks a loss)
NIGHT, DAY = "#257de0", "#f47230"
FREE, CONTROL = "#00b894", "#8a8a8a"
LOSS, NEUTRAL = "#ec4647", "#9dc8f7"
LAUNCH_WEEK = 9
STORE_NIGHT_COST = 2300


@st.cache_data
def load():
    o = pd.read_parquet(f"{DATA}/orders_dash.parquet")
    o["slot"] = o.is_night.map({True: "Night", False: "Day"})
    o["order_date"] = pd.to_datetime(o.order_date)
    return (o, pd.read_csv(f"{DATA}/assigned_users.csv"), pd.read_csv(f"{DATA}/stores.csv"),
            pd.read_csv(f"{DATA}/answers.csv"), pd.read_csv(f"{DATA}/data_quality_log.csv"),
            pd.read_csv(f"{DATA}/experiment_results.csv"), pd.read_csv(f"{DATA}/experiment_weekly_lift.csv"))


orders, assigned, stores, answers, dq, exp_res, exp_week = load()


def inr(x):
    """Indian style: crore (1e7) and lakh (1e5)."""
    if abs(x) >= 1e7:
        return f"₹{x / 1e7:,.2f} cr"
    if abs(x) >= 1e5:
        return f"₹{x / 1e5:,.1f} L"
    return f"₹{x:,.0f}"


def rs(x, dec=0):
    """Rupees with the minus sign in front: -₹21.52, not ₹-21.52."""
    return f"{'-' if x < 0 else ''}₹{abs(x):,.{dec}f}"


def style(fig, height=330, ytitle=None):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=40, b=10), plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)", hovermode="x unified",
                      legend=dict(orientation="h", y=1.12, x=0), yaxis_title=ytitle)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.15)", zerolinecolor="rgba(128,128,128,0.5)")
    return fig


def launch_line(fig):
    fig.add_vline(x=LAUNCH_WEEK - 0.5, line_dash="dot", line_color="#8a8a8a",
                  annotation_text="Night launch", annotation_position="top left")
    return fig


# ---------------- Filters ----------------
st.sidebar.title("🦉 Filters")
cities = sorted(orders.city.unique())
f_city = st.sidebar.multiselect("City", cities, default=cities)
bands = sorted(orders.hour_band.unique())
f_band = st.sidebar.multiselect("Hour band (IST)", bands, default=bands,
                                help="1 Night = 00:00-04:00 IST, the window this analysis is about.")
f_week = st.sidebar.slider("Week (week 9 = night launch, 28 Sep 2026)", 1, 16, (1, 16))
groups = ["free_delivery", "control"]
f_group = st.sidebar.multiselect("Experiment group", groups, default=groups,
                                 help="Night delivery fee: free_delivery Rs 0, control Rs 25. Assigned 28 Sep 2026.")
st.sidebar.caption("Delivered orders after cleaning (duplicates, test orders and refund rows handled; "
                   "all times in IST). Margin = contribution margin per order, including night store cost.")

if not (f_city and f_band and f_group):
    st.warning("Pick at least one city, hour band and experiment group.")
    st.stop()

df = orders[orders.city.isin(f_city) & orders.hour_band.isin(f_band) & orders.week.between(*f_week)
            & orders.experiment_group.isin(f_group)]
if df.empty:
    st.warning("No orders match these filters.")
    st.stop()

# ---------------- Header and KPIs ----------------
st.title("Zippto Night Owl: are late-night orders making or losing money?")
st.caption("Night = orders placed 00:00-04:00 IST. Night delivery launched in 4 cities on 28 Sep 2026 (week 9).")

per_cust = df.groupby("customer_id").size()
k = st.columns(6)
k[0].metric("Orders", f"{len(df):,}")
k[1].metric("GMV", inr(df.gmv.sum()), help="Gross merchandise value: basket value before discounts and refunds.")
k[2].metric("AOV", f"₹{df.gmv.mean():,.0f}", help="Average order value = GMV / orders.")
k[3].metric("Margin per order", rs(df.cm.mean(), 2),
            help="Contribution margin: 22% of (GMV - discount) + delivery fee - rider - packaging - night store cost.")
k[4].metric("Repeat rate", f"{(per_cust >= 2).mean() * 100:,.1f}%",
            help="Share of customers in this selection with 2 or more orders in it.")
k[5].metric("On-time", f"{df.on_time.mean() * 100:,.1f}%", help="Delivered within the promised minutes.")

tabs = st.tabs(["Overview", "Unit economics", "Experiment", "Drill-down", "12 answers", "Data quality"])

# ---------------- Overview ----------------
with tabs[0]:
    wk = df.groupby(["week", "slot"]).agg(orders=("cm", "size"), cm=("cm", "mean"), aov=("gmv", "mean"),
                                         on_time=("on_time", "mean")).reset_index()
    c1, c2 = st.columns(2)
    for col, metric, title, fmt in [(c1, "orders", "Orders per week", ",.0f"),
                                    (c2, "cm", "Margin per order (₹) per week", ",.1f")]:
        fig = go.Figure()
        for slot, colr in [("Night", NIGHT), ("Day", DAY)]:
            d = wk[wk.slot == slot]
            if not d.empty:
                fig.add_scatter(x=d.week, y=d[metric], name=slot, mode="lines+markers", line=dict(color=colr, width=2),
                                marker=dict(size=8), hovertemplate=f"%{{y:{fmt}}}")
        if metric == "cm":
            fig.add_hline(y=0, line_color="rgba(128,128,128,0.6)")
        if metric == "orders":
            fig.update_yaxes(rangemode="tozero")
        col.subheader(title)
        col.plotly_chart(launch_line(style(fig)), width="stretch")
    c3, c4 = st.columns(2)
    for col, metric, title, fmt, mult in [(c3, "aov", "AOV (₹) per week", ",.0f", 1),
                                          (c4, "on_time", "On-time % per week", ".1f", 100)]:
        fig = go.Figure()
        for slot, colr in [("Night", NIGHT), ("Day", DAY)]:
            d = wk[wk.slot == slot]
            if not d.empty:
                fig.add_scatter(x=d.week, y=d[metric] * mult, name=slot, mode="lines+markers",
                                line=dict(color=colr, width=2), marker=dict(size=8), hovertemplate=f"%{{y:{fmt}}}")
        col.subheader(title)
        col.plotly_chart(launch_line(style(fig)), width="stretch")

# ---------------- Unit economics ----------------
with tabs[1]:
    st.markdown("**How one order's margin is built**, average per order in the current selection.")
    c1, c2 = st.columns(2)
    for col, slot in [(c1, "Night"), (c2, "Day")]:
        d = df[df.slot == slot]
        col.subheader(f"{slot} order")
        if d.empty:
            col.info(f"No {slot.lower()} orders in this selection.")
            continue
        steps = [("Goods margin (22%)", d.goods_margin.mean()), ("Delivery fee", d.delivery_fee.mean()),
                 ("Rider", -d.rider_cost.mean()), ("Packaging", -d.packaging_cost.mean()),
                 ("Night store", -d.store_cost.mean())]
        steps = [s_ for s_ in steps if abs(s_[1]) > 0.005]
        fig = go.Figure(go.Waterfall(
            x=[s[0] for s in steps] + ["Margin"], y=[s[1] for s in steps] + [0],
            measure=["relative"] * len(steps) + ["total"],
            text=[f"{v:+.1f}" for _, v in steps] + [f"{d.cm.mean():.2f}"], textposition="outside",
            increasing=dict(marker=dict(color=NEUTRAL)), decreasing=dict(marker=dict(color=LOSS)),
            totals=dict(marker=dict(color=NIGHT if slot == "Night" else DAY)), connector=dict(line=dict(width=1, color="#bbb")),
            hovertemplate="%{x}: ₹%{y:.2f}<extra></extra>"))
        style(fig, 360, "₹ per order").update_layout(hovermode="closest", showlegend=False)
        col.plotly_chart(fig, width="stretch")
        col.caption(f"{len(d):,} orders · total margin {inr(d.cm.sum())}")

    c3, c4 = st.columns(2)
    hb = df.groupby("hour_band").agg(cm=("cm", "mean"), orders=("cm", "size")).reset_index()
    fig = go.Figure(go.Bar(x=hb.hour_band, y=hb.cm, marker_color=[LOSS if v < 0 else NEUTRAL for v in hb.cm],
                           text=[f"₹{v:.1f}" for v in hb.cm], textposition="outside",
                           customdata=hb.orders, hovertemplate="%{x}<br>₹%{y:.2f} per order<br>%{customdata:,} orders<extra></extra>"))
    c3.subheader("Margin per order by hour band")
    c3.plotly_chart(style(fig, ytitle="₹ per order").update_layout(hovermode="closest"), width="stretch")

    night = df[df.is_night]
    if not night.empty:
        cn = night.groupby("city").agg(cm=("cm", "mean"), orders=("cm", "size"),
                                       vcm=("net_revenue", "mean"), rider=("rider_cost", "mean")).reset_index()
        cn["vcm"] = cn.vcm - cn.rider - 7
        sn = night.groupby("city").apply(lambda g: g[["store_id", "order_date"]].drop_duplicates().shape[0],
                                         include_groups=False).rename("store_nights")
        cn = cn.join(sn, on="city")
        cn["per_store_night"] = cn.orders / cn.store_nights
        cn["breakeven"] = STORE_NIGHT_COST / cn.vcm
        cn = cn.sort_values("cm")
        fig = go.Figure(go.Bar(x=cn.city, y=cn.cm, marker_color=[LOSS if v < 0 else NEUTRAL for v in cn.cm],
                               text=[f"₹{v:.1f}" for v in cn.cm], textposition="outside",
                               hovertemplate="%{x}: ₹%{y:.2f} per night order<extra></extra>"))
        c4.subheader("Night margin per order by city")
        c4.plotly_chart(style(fig, ytitle="₹ per night order").update_layout(hovermode="closest"), width="stretch")

        st.subheader("Break-even: orders each store needs per night")
        st.caption("Each night-enabled store costs ₹2,300 a night. Break-even orders = 2,300 / margin per order before store cost.")
        fig = go.Figure()
        fig.add_bar(x=cn.city, y=cn.per_store_night, name="Actual orders per store-night", marker_color=NIGHT,
                    hovertemplate="%{x}: %{y:.1f} orders<extra></extra>")
        fig.add_scatter(x=cn.city, y=cn.breakeven, name="Break-even", mode="markers",
                        marker=dict(symbol="line-ew", size=40, line=dict(width=3, color=LOSS)),
                        hovertemplate="%{x}: break-even %{y:.1f} orders<extra></extra>")
        st.plotly_chart(style(fig, 320, "Orders per store-night").update_layout(hovermode="closest"), width="stretch")

# ---------------- Experiment ----------------
with tabs[2]:
    st.markdown("**Free night delivery (₹0) vs control (₹25)**, since launch. "
                "Per *assigned* user = divided by every user in the group, including those who never ordered.")
    exp = df[df.is_night & df.since_launch]
    denom = assigned[assigned.city.isin(f_city)].groupby("experiment_group").assigned_users.sum()
    ew = exp.groupby(["week", "experiment_group"]).size().unstack(fill_value=0)
    fig = go.Figure()
    for g, colr in [("free_delivery", FREE), ("control", CONTROL)]:
        if g in ew and g in f_group:
            fig.add_scatter(x=ew.index, y=ew[g] / denom[g] * 1000, name=g, mode="lines+markers",
                            line=dict(color=colr, width=2), marker=dict(size=8), hovertemplate="%{y:.1f}")
    c1, c2 = st.columns(2)
    c1.subheader("Night orders per 1,000 assigned users, by week")
    c1.plotly_chart(style(fig, ytitle="per 1,000 users"), width="stretch")

    fig = go.Figure(go.Scatter(x=exp_week.week, y=exp_week.lift_pct, mode="lines+markers", line=dict(color=FREE, width=2),
                               marker=dict(size=8), name="Lift",
                               error_y=dict(type="data", symmetric=False, array=exp_week.lift_ci_high - exp_week.lift_pct,
                                            arrayminus=exp_week.lift_pct - exp_week.lift_ci_low, color=FREE),
                               hovertemplate="Week %{x}: %{y:.1f}%<extra></extra>"))
    fig.add_hline(y=0, line_color="rgba(128,128,128,0.6)")
    c2.subheader("Lift fades: novelty effect (all cities, 95% CI)")
    c2.plotly_chart(style(fig, ytitle="Lift in night orders per user (%)").update_layout(hovermode="closest"), width="stretch")

    if set(f_group) == set(groups):
        t = exp.groupby("experiment_group").agg(night_orders=("cm", "size"), aov=("gmv", "mean"), cm=("cm", "mean"))
        t["assigned_users"] = denom
        t["night_orders_per_user"] = t.night_orders / t.assigned_users
        conv = exp.groupby("experiment_group").customer_id.nunique() / denom
        st.subheader("This selection")
        m = st.columns(4)
        lift = t.loc["free_delivery", "night_orders_per_user"] / t.loc["control", "night_orders_per_user"] - 1
        m[0].metric("Night orders / assigned user", f"{t.loc['free_delivery', 'night_orders_per_user']:.3f}",
                    f"{lift * 100:+.1f}% vs control ({t.loc['control', 'night_orders_per_user']:.3f})")
        m[1].metric("Conversion (any night order)", f"{conv['free_delivery'] * 100:.1f}%",
                    f"{(conv['free_delivery'] - conv['control']) * 100:+.2f} pp vs control")
        m[2].metric("Night AOV", f"₹{t.loc['free_delivery', 'aov']:.0f}",
                    f"₹{t.loc['free_delivery', 'aov'] - t.loc['control', 'aov']:+.0f} vs control")
        m[3].metric("Margin per night order", rs(t.loc['free_delivery', 'cm'], 1),
                    f"₹{t.loc['free_delivery', 'cm'] - t.loc['control', 'cm']:+.1f} vs control")
    st.subheader("Full readout with significance (all cities, weeks 9-16)")
    show = exp_res.copy()
    for c in ["control", "free_delivery", "difference", "ci95_low", "ci95_high"]:
        show[c] = show[c].round(3)
    show["lift_pct"] = show.lift_pct.round(1)
    show["p_value"] = show.p_value.map(lambda p: "<0.001" if p < 0.001 else f"{p:.3f}")
    st.dataframe(show, hide_index=True, width="stretch")
    st.caption("Randomisation checks pass (50/50 split p = 0.34, cities and pre-launch behaviour balanced). "
               "Free delivery raises frequency, not conversion; the lift fades to about zero by week 16, "
               "and every free order gives up the ₹25 fee.")

# ---------------- Drill-down ----------------
with tabs[3]:
    st.markdown("**Drill down:** city → store → night by night.")
    c1, c2 = st.columns([1, 2])
    city = c1.selectbox("City", f_city)
    dc = df[df.city == city]
    store_tab = dc.groupby("store_id").agg(
        orders=("cm", "size"), night_orders=("is_night", "sum"), gmv=("gmv", "sum"), margin=("cm", "sum"),
        on_time_pct=("on_time", "mean")).reset_index()
    nn = dc[dc.is_night].groupby("store_id").agg(night_margin_per_order=("cm", "mean"),
                                                 store_nights=("order_date", "nunique"))
    store_tab = store_tab.join(nn, on="store_id").merge(stores[["store_id", "night_enabled"]], on="store_id")
    store_tab["night_orders_per_store_night"] = store_tab.night_orders / store_tab.store_nights
    store_tab["on_time_pct"] *= 100
    store_tab = store_tab.drop(columns="store_nights").sort_values("night_margin_per_order")
    c2.dataframe(store_tab.round(1), hide_index=True, width="stretch",
                 column_config={"store_id": "Store", "orders": "Orders", "night_orders": "Night orders",
                                "gmv": st.column_config.NumberColumn("GMV (₹)", format="%,.0f"),
                                "margin": st.column_config.NumberColumn("Margin (₹)", format="%,.0f"),
                                "on_time_pct": "On-time %", "night_enabled": "Night store",
                                "night_margin_per_order": "Night margin / order (₹)",
                                "night_orders_per_store_night": "Night orders / store-night"})
    c2.caption("Blank night columns = store not open at night. Sorted by night margin per order, worst first.")

    night_stores = store_tab[store_tab.night_enabled].store_id.tolist()
    if night_stores and dc.is_night.any():
        store = c1.selectbox("Night store", night_stores)
        ds = dc[(dc.store_id == store) & dc.is_night].groupby("order_date").agg(orders=("cm", "size"), cm=("cm", "mean")).reset_index()
        d1, d2 = st.columns(2)
        fig = go.Figure(go.Bar(x=ds.order_date, y=ds.orders, marker_color=NIGHT, hovertemplate="%{x|%d %b}: %{y} orders<extra></extra>"))
        d1.subheader(f"{store}: night orders per night")
        d1.plotly_chart(style(fig, 280).update_layout(hovermode="closest"), width="stretch")
        fig = go.Figure(go.Bar(x=ds.order_date, y=ds.cm, marker_color=[LOSS if v < 0 else NEUTRAL for v in ds.cm],
                               hovertemplate="%{x|%d %b}: ₹%{y:.1f} per order<extra></extra>"))
        d2.subheader(f"{store}: margin per night order")
        d2.plotly_chart(style(fig, 280).update_layout(hovermode="closest"), width="stretch")

    hr = dc.groupby("hour_ist").agg(orders=("cm", "size"), cm=("cm", "mean")).reset_index()
    h1, h2 = st.columns(2)
    fig = go.Figure(go.Bar(x=hr.hour_ist, y=hr.orders, marker_color=[NIGHT if h < 4 else DAY for h in hr.hour_ist],
                           hovertemplate="%{x}:00 — %{y:,} orders<extra></extra>"))
    h1.subheader(f"{city}: orders by hour (blue = night)")
    h1.plotly_chart(style(fig, 280).update_layout(hovermode="closest"), width="stretch")
    fig = go.Figure(go.Bar(x=hr.hour_ist, y=hr.cm, marker_color=[LOSS if v < 0 else NEUTRAL for v in hr.cm],
                           hovertemplate="%{x}:00 — ₹%{y:.1f} per order<extra></extra>"))
    h2.subheader(f"{city}: margin per order by hour")
    h2.plotly_chart(style(fig, 280).update_layout(hovermode="closest"), width="stretch")

# ---------------- Answers and data quality ----------------
with tabs[4]:
    st.markdown("**The 12 business questions** on cleaned, delivered orders. Not affected by the filters.")
    st.dataframe(answers, hide_index=True, width="stretch", height=480,
                 column_config={"query": st.column_config.TextColumn("query", width="large")})
with tabs[5]:
    st.markdown("**Data-quality log:** every issue, rows affected and the fix, with counts before and after.")
    st.dataframe(dq, hide_index=True, width="stretch")

st.caption("Source code and notebooks: see the GitHub repository. Built with Python, DuckDB and Streamlit.")
