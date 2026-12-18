"""NHS RTT waiting list forecaster: Streamlit app.

Run locally:  streamlit run app.py
"""
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from config import GM_TRUSTS, STANDARD_18W  # noqa: E402
from models import GM_MODELS, add_flows, removal_rates, stock_flow  # noqa: E402

DATA = ROOT / "data" / "processed"
H = 12
BLUE, ORANGE, GREY = "#257de0", "#f47230", "#666666"

st.set_page_config(page_title="NHS RTT waiting list forecaster", layout="wide")


@st.cache_data
def load():
    eng = pd.read_csv(DATA / "england_monthly.csv", parse_dates=["month"]).set_index("month").asfreq("MS")
    gm = pd.read_csv(DATA / "gm_trusts_monthly.csv", parse_dates=["month"])
    fc = pd.read_csv(DATA / "forecast_england.csv", parse_dates=[0], index_col=0)
    gm_best = pd.read_csv(DATA / "forecast_gm_trusts.csv")
    return eng, gm, fc, gm_best


eng, gm, fc, gm_best = load()
y = eng["total_waiting"]
flows = add_flows(eng)
recent_rate, pre_rate = removal_rates(flows)
latest = eng.index[-1]


def fmt_m(v):
    return f"{v / 1e6:.2f}m"


def line_chart(hist: pd.DataFrame, fut: pd.DataFrame | None = None, band: pd.DataFrame | None = None,
               y_title: str = "Pathways waiting", y_labels: str = "format(datum.value / 1e6, '.1f') + 'm'"):
    """Actual line, optional forecast lines and an 80% band, with hover tooltips."""
    layers = []
    if band is not None:
        layers.append(alt.Chart(band).mark_area(opacity=0.2, color=BLUE).encode(
            x="month:T", y=alt.Y("lo80:Q", title=y_title), y2="hi80:Q",
            tooltip=[alt.Tooltip("month:T", format="%b %Y"),
                     alt.Tooltip("lo80:Q", format=",.0f", title="80% band low"),
                     alt.Tooltip("hi80:Q", format=",.0f", title="80% band high")]))
    data = hist if fut is None else pd.concat([hist, fut])
    domain = list(dict.fromkeys(data["series"]))
    palette = [GREY, BLUE, ORANGE, "#00b894", "#f2a600"][:len(domain)]
    layers.append(alt.Chart(data).mark_line(strokeWidth=2).encode(
        x=alt.X("month:T", title=None),
        y=alt.Y("value:Q", title=y_title, scale=alt.Scale(zero=False), axis=alt.Axis(labelExpr=y_labels)),
        color=alt.Color("series:N", scale=alt.Scale(domain=domain, range=palette),
                        legend=alt.Legend(orient="top", title=None, labelLimit=400)),
        tooltip=[alt.Tooltip("month:T", format="%b %Y"), "series:N",
                 alt.Tooltip("value:Q", format=",.0f", title="pathways")]))
    return alt.layer(*layers).properties(height=360).interactive(bind_y=False)


def long(s: pd.Series, name: str) -> pd.DataFrame:
    return pd.DataFrame({"month": s.index, "value": s.values, "series": name})


# ---------------------------------------------------------------- header --
st.title("NHS waiting list forecaster")
st.caption(f"NHS England Referral to Treatment (RTT) data, April 2016 to {latest:%B %Y}. "
           "Forecasts, scenarios and Greater Manchester trusts. "
           "[Code and method](https://github.com/HuzaifaAslam-coder/rtt-waiting-list-forecaster)")

last = eng.iloc[-1]
c1, c2, c3, c4 = st.columns(4)
c1.metric("England waiting list", fmt_m(last.total_waiting),
          f"{last.total_waiting / eng.loc['2020-02-01', 'total_waiting'] - 1:+.0%} vs Feb 2020",
          delta_color="inverse")
c2.metric("Waiting under 18 weeks", f"{last.pct_within_18w:.1%}",
          f"{(last.pct_within_18w - STANDARD_18W) * 100:+.1f} pts vs 92% standard", delta_color="normal")
c3.metric("Waiting over 52 weeks", f"{last.over_52w:,.0f}")
c4.metric(f"Forecast {fc.index[-1]:%b %Y}", fmt_m(fc['forecast'].iloc[-1]),
          help="Stock-flow model, bias-adjusted. Band from backtest errors.")
c4.caption(f"80% band {fmt_m(fc['lo80'].iloc[-1])} to {fmt_m(fc['hi80'].iloc[-1])}")

tab1, tab2, tab3, tab4 = st.tabs(["Forecast", "Scenarios", "Greater Manchester", "About"])

# -------------------------------------------------------------- forecast --
with tab1:
    st.subheader("England waiting list: 12-month forecast")
    start = st.slider("Show history from", 2016, latest.year - 1, 2021, key="hist_from")
    hist = long(y.loc[f"{start}-01-01":], "Actual")
    joint = pd.concat([y.iloc[-1:], fc["forecast"]])
    band = fc.reset_index().rename(columns={fc.index.name or "index": "month"})
    band = band.rename(columns={band.columns[0]: "month"})
    st.altair_chart(line_chart(hist, long(joint, "Forecast (stock-flow, bias-adjusted)"), band),
                    width="stretch")
    st.markdown(
        f"The **stock-flow model** was the most accurate in a rolling backtest (mean error 1.34% over 1-12 months, "
        f"against 1.97% for a naive forecast). The shaded area is an **80% band** built from the model's real "
        f"backtest errors. The central line is adjusted for the model's typical past bias.")
    with st.expander("Forecast table"):
        st.dataframe((fc[["forecast", "lo80", "hi80", "lo90", "hi90"]] / 1e6).round(2)
                     .rename(columns=lambda c: f"{c} (m)").rename(index=lambda d: d.strftime("%b %Y")))

# ------------------------------------------------------------- scenarios --
with tab2:
    st.subheader("What would change the list?")
    st.markdown(
        "The waiting list is a stock: **referrals** come in, **completed treatments** go out, and some pathways are "
        "**removed** without reported treatment (validation, treatment elsewhere, no longer needed). "
        "Move the sliders to change each flow over the next 12 months.")
    s1, s2, s3 = st.columns(3)
    comp = s1.slider("Extra treatment activity (completions)", -5, 15, 5, format="%d%%") / 100
    refs = s2.slider("Change in referrals", -10, 10, 0, format="%d%%") / 100
    lo_rate = min(2.0, round(recent_rate * 100, 1))
    rate = s3.slider("Removal rate (% of list per month)", lo_rate, 8.0, round(recent_rate * 100, 1), 0.1,
                     help=f"Recent: {recent_rate:.2%}. Before COVID: {pre_rate:.2%}.") / 100

    base = stock_flow(y, H, flows=flows)
    scen = stock_flow(y, H, flows=flows, completions_uplift=comp, removal_rate=rate, referrals_change=refs)
    diff = scen.iloc[-1] - base.iloc[-1]
    m1, m2, m3 = st.columns(3)
    m1.metric(f"Baseline, {base.index[-1]:%b %Y}", fmt_m(base.iloc[-1]))
    m2.metric(f"Your scenario, {scen.index[-1]:%b %Y}", fmt_m(scen.iloc[-1]),
              f"{diff / 1e3:+,.0f}k vs baseline", delta_color="inverse")
    m3.metric("Change from today", f"{scen.iloc[-1] / y.iloc[-1] - 1:+.1%}")

    hist = long(y.loc["2023-01-01":], "Actual")
    lines = pd.concat([long(pd.concat([y.iloc[-1:], base]), "Baseline (current trends)"),
                       long(pd.concat([y.iloc[-1:], scen]), "Your scenario")])
    st.altair_chart(line_chart(hist, lines), width="stretch")
    st.caption("Scenarios use the stock-flow model without bias adjustment: read them as the difference each change "
               "makes, not exact levels. Removals are inferred from the data, so large changes are illustrative.")

# ----------------------------------------------------- Greater Manchester --
with tab3:
    st.subheader("Greater Manchester acute trusts")
    names = {GM_TRUSTS[c].replace(" NHS FT", ""): c for c in GM_TRUSTS if c in set(gm["trust_code"])}
    pick = st.selectbox("Trust", list(names), index=list(names).index("Northern Care Alliance")
                        if "Northern Care Alliance" in names else 0)
    code = names[pick]
    t = gm[gm["trust_code"] == code].set_index("month").asfreq("MS")
    s = t["total_waiting"]
    row = gm_best[gm_best["trust"] == pick]
    model_name = row["best model"].iloc[0] if len(row) else "Naive"
    f = GM_MODELS[model_name](s, H)

    lt = t.iloc[-1]
    g1, g2, g3, g4 = st.columns(4)
    g1.metric("Waiting list", f"{lt.total_waiting:,.0f}")
    g2.metric("Under 18 weeks", f"{lt.pct_within_18w:.0%}",
              f"{(lt.pct_within_18w - last.pct_within_18w) * 100:+.0f} pts vs England")
    g3.metric("Over 52 weeks", f"{lt.over_52w:,.0f}")
    g4.metric(f"Forecast {f.index[-1]:%b %Y}", f"{f.iloc[-1]:,.0f}", f"{f.iloc[-1] / s.iloc[-1] - 1:+.1%}",
              delta_color="inverse")
    st.altair_chart(line_chart(long(s.loc["2019-01-01":], "Actual"),
                               long(pd.concat([s.iloc[-1:], f]), f"Forecast ({model_name})"),
                               y_labels="format(datum.value / 1e3, ',.0f') + 'k'"),
                    width="stretch")
    st.caption(f"Best model for this trust in the backtest: **{model_name}**. Trust forecasts are less accurate than "
               "England's (2.5-10% error), so treat them as a direction. Before October 2021 the trust series "
               "include the hospitals that later merged into it.")

    latest_gm = gm[gm["month"] == gm["month"].max()].copy()
    latest_gm["Trust"] = latest_gm["trust_code"].map(GM_TRUSTS).str.replace(" NHS FT", "")
    st.dataframe(latest_gm[["Trust", "total_waiting", "pct_within_18w", "over_52w"]]
                 .sort_values("pct_within_18w")
                 .rename(columns={"total_waiting": "Waiting", "pct_within_18w": "Under 18 weeks",
                                  "over_52w": "Over 52 weeks"})
                 .style.format({"Waiting": "{:,.0f}", "Under 18 weeks": "{:.0%}", "Over 52 weeks": "{:,.0f}"}),
                 hide_index=True, width="stretch")

# ----------------------------------------------------------------- about --
with tab4:
    st.markdown(f"""
**Data:** NHS England Referral to Treatment (RTT) waiting times, monthly full CSV files, April 2016 to {latest:%B %Y}.
Open Government Licence v3.0. Incomplete pathways are summed across commissioners for each trust; missing trust-months
are filled by carrying the last value forward, as NHS England does for its published estimates.

**Models:** six models were compared in a rolling backtest from April 2024 (naive, drift, exponential smoothing,
seasonal ARIMA with a COVID term, an average of three, and a stock-flow model). The stock-flow model was most accurate.

**Limitations:** about four years of post-COVID data; removals are inferred as a balancing figure; recent totals
include carried-forward figures for trusts that did not report; policy changes are not modelled.

See the [model card](https://github.com/HuzaifaAslam-coder/rtt-waiting-list-forecaster/blob/main/docs/model_card.md)
and the [README](https://github.com/HuzaifaAslam-coder/rtt-waiting-list-forecaster) for details.

Built by Huzaifa Aslam · [LinkedIn](https://linkedin.com/in/huzaifa-aslam-data) ·
[GitHub](https://github.com/HuzaifaAslam-coder)
""")
