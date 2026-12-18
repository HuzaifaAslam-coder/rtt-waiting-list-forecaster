"""Forecasting models shared by the Day 3 notebook and the Streamlit app.

Every model takes a monthly history (pd.Series with a MonthStart index) and a horizon h,
and returns h monthly forecasts.
"""
import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from config import COVID_START, RECOVERY_START

REC = pd.Timestamp(RECOVERY_START)


def future_index(hist: pd.Series, h: int) -> pd.DatetimeIndex:
    return pd.date_range(hist.index[-1] + pd.offsets.MonthBegin(), periods=h, freq="MS")


def naive(hist, h, **_):
    """Next month = this month."""
    return pd.Series(hist.iloc[-1], index=future_index(hist, h))


def drift(hist, h, **_):
    """Continue the average monthly change of the last 24 months."""
    step = (hist.iloc[-1] - hist.iloc[-25]) / 24
    return pd.Series(hist.iloc[-1] + step * np.arange(1, h + 1), index=future_index(hist, h))


def ets(hist, h, **_):
    """Damped additive trend + additive monthly seasonality, recovery period only."""
    train = hist[hist.index >= REC]
    fit = ExponentialSmoothing(train, trend="add", damped_trend=True, seasonal="add",
                               seasonal_periods=12, initialization_method="estimated").fit()
    return pd.Series(fit.forecast(h).values, index=future_index(hist, h))


def add_flows(df: pd.DataFrame) -> pd.DataFrame:
    """Add the implied removals flow: what the list lost beyond reported completions."""
    f = df[["total_waiting", "new_periods", "completed_total"]].copy()
    f["implied_removals"] = (f["new_periods"] - f["completed_total"]) - f["total_waiting"].diff()
    f["removal_rate"] = f["implied_removals"] / f["total_waiting"].shift()
    return f


def flow_forecast(series: pd.Series, h: int, growth_cap: float = 0.10) -> pd.Series:
    """Same month last year x recent annual growth (keeps seasonality and trend)."""
    s = series.dropna()
    g = np.clip(s.iloc[-12:].sum() / s.iloc[-24:-12].sum() - 1, -growth_cap, growth_cap)
    idx = future_index(s, h)
    base = [s.loc[d - pd.DateOffset(years=1)] if (d - pd.DateOffset(years=1)) in s.index
            else s.iloc[-12 + (k % 12)] for k, d in enumerate(idx)]
    years = np.array([1 + (d - s.index[-1]).days // 366 for d in idx])
    return pd.Series(np.array(base) * (1 + g) ** years, index=idx)


def stock_flow(hist, h, flows=None, completions_uplift=0.0, removal_rate=None, referrals_change=0.0):
    """List(t+1) = List(t) + referrals - completions - removal_rate * List(t)."""
    f = flows.loc[:hist.index[-1]]
    ref = flow_forecast(f["new_periods"], h) * (1 + referrals_change)
    comp = flow_forecast(f["completed_total"], h) * (1 + completions_uplift)
    if removal_rate is None:
        removal_rate = f["removal_rate"].iloc[-12:].mean()
    level, out = hist.iloc[-1], []
    for r, c in zip(ref, comp):
        level = level + r - c - removal_rate * level
        out.append(level)
    return pd.Series(out, index=ref.index)


def removal_rates(flows: pd.DataFrame) -> tuple[float, float]:
    """(recent 12-month mean, pre-COVID median) removal rate."""
    recent = flows["removal_rate"].iloc[-12:].mean()
    pre = flows.loc[flows.index < COVID_START, "removal_rate"].median()
    return float(recent), float(pre)


GM_MODELS = {"Naive": naive, "Drift": drift, "ETS": ets}
