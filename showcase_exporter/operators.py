"""Pure mathematical, strictly causal vectorized quant operators.

Every operator at index T strictly uses observations in slice [0 .. T] only.
- Baseline comparison operators (rolling_zscore, passive_sell_exhaustion) use
  strictly trailing [T-W .. T-1] baselines via shift(1) to eliminate self-inclusion
  masking ceilings.
- Zero .fillna(0.0) fabrication: warmup windows and zero-variance / zero-baseline
  regimes explicitly emit NaN (serialized as JSON null).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

EPSILON = 1e-12


def compute_rolling_zscore(series: pd.Series, window: int = 20) -> pd.Series:
    """Strictly trailing causal Z-score: (x_T - mean_{T-W..T-1}) / std_{T-W..T-1} (ddof=1).

    Emits NaN for i < window (insufficient prior observations) and when std < 1e-12.
    """
    if window < 2:
        raise ValueError(f"window must be >= 2 for ddof=1 sample std, got {window}")
    shifted = series.astype(float).shift(1)
    mean = shifted.rolling(window=window, min_periods=window).mean()
    std = shifted.rolling(window=window, min_periods=window).std(ddof=1)
    safe_std = std.where(std >= EPSILON, np.nan)
    z = (series.astype(float) - mean) / safe_std
    return z.replace([np.inf, -np.inf], np.nan).round(6)


def compute_bsr_concentration(
    df_ohlcv: pd.DataFrame,
    df_brokers: pd.DataFrame,
    window: int = 10,
) -> pd.Series:
    """Causal BSR Top-5 clean broker net concentration (F_BSR_Conc, %).

    Filters out warrant-hedge and day-trade noise branches, computes daily
    (Top-5 net buy - Top-5 net sell) / volume * 100, and applies a causal
    rolling mean over [i - window + 1 .. i].

    NaN / frozen-bar contract (mirrored 1:1 by TypeScript scratch_operators.ts):
    - On frozen/zero-volume days (vol <= 0 or ohlc_imputed) or missing broker data,
      daily_conc[i] = NaN (never fabricated 0.0).
    - Warmup: i < window - 1 -> NaN.
    - Frozen current bar: daily_conc[i] is NaN -> output[i] = NaN.
    - Valid bar i >= window - 1: arithmetic mean of non-NaN daily_conc values
      in [i - window + 1 .. i] (prevents frozen days from polluting the window with 0.0).
    """
    clean = df_brokers[(~df_brokers["is_warrant_hedge"]) & (~df_brokers["is_day_trade"])]
    vol_col = "raw_volume" if "raw_volume" in df_ohlcv.columns else "volume"
    vol_by_date = dict(zip(df_ohlcv["date"], df_ohlcv[vol_col]))
    imp_by_date = (
        dict(zip(df_ohlcv["date"], df_ohlcv["ohlc_imputed"]))
        if "ohlc_imputed" in df_ohlcv.columns
        else {}
    )
    daily_conc = []

    for d in df_ohlcv["date"]:
        sub = clean[clean["date"] == d]
        vol = float(vol_by_date[d])
        if sub.empty or vol <= 0.0 or bool(imp_by_date.get(d, False)):
            daily_conc.append(np.nan)
            continue
        nets = np.sort(sub["net_lots"].to_numpy(dtype=float))
        top5_buy = float(np.sum(np.maximum(nets[-5:], 0.0)))
        top5_sell = float(np.sum(np.maximum(-nets[:5], 0.0)))
        daily_conc.append(((top5_buy - top5_sell) / vol) * 100.0)

    s = pd.Series(daily_conc, index=df_ohlcv.index, dtype=float)
    rolled = s.rolling(window=window, min_periods=1).mean()
    if window > 1:
        rolled.iloc[: window - 1] = np.nan
    rolled = rolled.where(s.notna(), np.nan)
    return rolled.round(6)


def compute_passive_selling_exhaustion(
    df_ohlcv: pd.DataFrame,
    df_brokers: pd.DataFrame,
    window: int = 10,
) -> pd.Series:
    """Causal Passive Selling Exhaustion (F_PSE) against trailing [T-W .. T-1] baseline.

    Measures 1 - (sell_pressure_T / trailing_mean_{T-W..T-1}), clipped to [-2.0, 2.0].

    NaN / frozen-bar contract (mirrored 1:1 by TypeScript scratch_operators.ts):
    - On frozen/zero-volume days (vol <= 0 or ohlc_imputed) or missing broker data,
      sell_pressure[i] = NaN (never fabricated 0.0 -> never fabricates +1.0 PSE).
    - Warmup: i < window -> NaN.
    - Trailing baseline: arithmetic mean of non-NaN sell_pressure values in
      [i - window .. i - 1]; NaN if no valid values or baseline < EPSILON.
    - Frozen current bar: sell_pressure[i] is NaN -> output[i] = NaN.
    """
    clean = df_brokers[(~df_brokers["is_warrant_hedge"]) & (~df_brokers["is_day_trade"])]
    vol_col = "raw_volume" if "raw_volume" in df_ohlcv.columns else "volume"
    vol_by_date = dict(zip(df_ohlcv["date"], df_ohlcv[vol_col]))
    imp_by_date = (
        dict(zip(df_ohlcv["date"], df_ohlcv["ohlc_imputed"]))
        if "ohlc_imputed" in df_ohlcv.columns
        else {}
    )
    sell_pressure = []
    for d in df_ohlcv["date"]:
        sub = clean[clean["date"] == d]
        vol = float(vol_by_date[d])
        if sub.empty or vol <= 0.0 or bool(imp_by_date.get(d, False)):
            sell_pressure.append(np.nan)
            continue
        neg = sub[sub["net_lots"] < 0]["net_lots"].abs().sum()
        sell_pressure.append(float(neg))

    sp = pd.Series(sell_pressure, index=df_ohlcv.index, dtype=float)
    baseline = sp.shift(1).rolling(window=window, min_periods=1).mean()
    baseline.iloc[:window] = np.nan
    safe_baseline = baseline.where(baseline >= EPSILON, np.nan)
    ratio = 1.0 - (sp / safe_baseline)
    exhaustion = ratio.replace([np.inf, -np.inf], np.nan).clip(-2.0, 2.0)
    return exhaustion.round(6)


# Concise aliases matching specification signatures
rolling_zscore = compute_rolling_zscore
bsr_concentration = compute_bsr_concentration
passive_sell_exhaustion = compute_passive_selling_exhaustion


def compute_all_operators(
    df_ohlcv: pd.DataFrame,
    df_brokers: pd.DataFrame,
    z_window: int = 20,
    bsr_window: int = 10,
) -> pd.DataFrame:
    """Compute all causal operators on PIT-adjusted close series."""
    out = pd.DataFrame(index=df_ohlcv.index)
    out["rolling_zscore"] = compute_rolling_zscore(df_ohlcv["adj_close"], window=z_window)
    out["bsr_conc"] = compute_bsr_concentration(df_ohlcv, df_brokers, window=bsr_window)
    out["passive_sell_exhaustion"] = compute_passive_selling_exhaustion(
        df_ohlcv, df_brokers, window=bsr_window
    )
    out["ma10"] = df_ohlcv["adj_close"].rolling(window=10, min_periods=10).mean().round(4)
    out["ma20"] = df_ohlcv["adj_close"].rolling(window=20, min_periods=20).mean().round(4)
    return out
