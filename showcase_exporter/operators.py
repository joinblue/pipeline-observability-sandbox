"""Pure mathematical, strictly causal vectorized quant operators.

Every operator at index T strictly uses observations in slice [0 .. T] only.
Zero future information leakage by construction.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_rolling_zscore(series: pd.Series, window: int = 20) -> pd.Series:
    """Causal rolling Z-score: (x_t - mean_{t-w+1..t}) / std_{t-w+1..t}."""
    mean = series.rolling(window=window, min_periods=max(3, window // 2)).mean()
    std = series.rolling(window=window, min_periods=max(3, window // 2)).std(ddof=0)
    z = (series - mean) / std.replace(0.0, np.nan)
    return z.fillna(0.0).round(4)


def compute_bsr_concentration(
    df_ohlcv: pd.DataFrame,
    df_brokers: pd.DataFrame,
    window: int = 10,
) -> pd.Series:
    """Causal BSR Top-5 clean broker net concentration (F_BSR_Conc, %).

    Filters out warrant-hedge and day-trade noise branches before computing daily
    Top-5 net buy sum minus Top-5 net sell sum divided by daily volume, then
    applies a strictly causal rolling mean.
    """
    clean = df_brokers[(~df_brokers["is_warrant_hedge"]) & (~df_brokers["is_day_trade"])]
    daily_conc = []
    vol_by_date = dict(zip(df_ohlcv["date"], df_ohlcv["volume"]))

    for d in df_ohlcv["date"]:
        sub = clean[clean["date"] == d]
        vol = max(1, float(vol_by_date[d]))
        if sub.empty:
            daily_conc.append(0.0)
            continue
        nets = np.sort(sub["net_lots"].to_numpy(dtype=float))
        top5_buy = float(np.sum(np.maximum(nets[-5:], 0.0)))
        top5_sell = float(np.sum(np.maximum(-nets[:5], 0.0)))
        daily_conc.append(((top5_buy - top5_sell) / vol) * 100.0)

    s = pd.Series(daily_conc, index=df_ohlcv.index, dtype=float)
    return s.rolling(window=window, min_periods=1).mean().round(4)


def compute_passive_selling_exhaustion(
    df_ohlcv: pd.DataFrame,
    df_brokers: pd.DataFrame,
    window: int = 10,
) -> pd.Series:
    """Causal Passive Selling Exhaustion (F_PSE) indicator.

    Measures the decay of net selling pressure from distributor branches relative
    to their trailing rolling baseline, scaled by causal price stabilization.
    Higher positive values indicate seller exhaustion (supply drying up).
    """
    clean = df_brokers[(~df_brokers["is_warrant_hedge"]) & (~df_brokers["is_day_trade"])]
    sell_pressure = []
    for d in df_ohlcv["date"]:
        sub = clean[clean["date"] == d]
        if sub.empty:
            sell_pressure.append(0.0)
            continue
        neg = sub[sub["net_lots"] < 0]["net_lots"].abs().sum()
        sell_pressure.append(float(neg))

    sp = pd.Series(sell_pressure, index=df_ohlcv.index, dtype=float)
    baseline = sp.rolling(window=window, min_periods=max(3, window // 2)).mean()
    # Exhaustion ratio: 1 - (current_sell / trailing_baseline), clipped to [-2, 2]
    ratio = 1.0 - (sp / baseline.replace(0.0, np.nan))
    exhaustion = ratio.replace([np.inf, -np.inf], np.nan).fillna(0.0).clip(-2.0, 2.0)
    return exhaustion.rolling(window=3, min_periods=1).mean().round(4)


def compute_all_operators(
    df_ohlcv: pd.DataFrame,
    df_brokers: pd.DataFrame,
    z_window: int = 20,
    bsr_window: int = 10,
) -> pd.DataFrame:
    """Compute all causal operators on dividend-adjusted close series."""
    out = pd.DataFrame(index=df_ohlcv.index)
    out["rolling_zscore"] = compute_rolling_zscore(df_ohlcv["adj_close"], window=z_window)
    out["bsr_conc"] = compute_bsr_concentration(df_ohlcv, df_brokers, window=bsr_window)
    out["passive_sell_exhaustion"] = compute_passive_selling_exhaustion(
        df_ohlcv, df_brokers, window=bsr_window
    )
    out["ma10"] = df_ohlcv["adj_close"].rolling(window=10, min_periods=1).mean().round(2)
    out["ma20"] = df_ohlcv["adj_close"].rolling(window=20, min_periods=1).mean().round(2)
    return out
