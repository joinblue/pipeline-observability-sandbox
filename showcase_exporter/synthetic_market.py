"""Deterministic synthetic market generator (seed=42) for architecture demonstration.

STRICT COMPLIANCE:
- Generates 100% synthetic OHLCV, institutional flows, and 15 synthetic broker branches.
- Zero real exchange data, zero real stock tickers, zero real broker names.
- Injects 3 documented engineering boundary events:
    * Day 40 (index 39): Ex-dividend gap (triggers backward proportional adjustment)
    * Day 65 (index 64): Upstream missing feed (triggers PIT fallback & audit warning)
    * Day 88 (index 87): Extreme volume spike (triggers audit anomaly alert)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd


TICKERS = ["SYN_01", "SYN_02", "SYN_03"]
BROKERS = [f"BRK_{i:02d}" for i in range(1, 16)]
N_DAYS = 120
SEED = 42

# 1-indexed engineering boundary event days -> 0-indexed array positions
EVENT_EX_DIV_IDX = 39      # Day 40
EVENT_MISSING_IDX = 64     # Day 65
EVENT_VOL_SPIKE_IDX = 87   # Day 88


@dataclass
class SyntheticMarketBundle:
    dates: List[str]
    ohlcv: Dict[str, pd.DataFrame]
    institutional: Dict[str, pd.DataFrame]
    brokers: Dict[str, pd.DataFrame]
    dividends: List[Dict[str, Any]]
    audit_logs: List[Dict[str, Any]]


def _generate_trading_dates(n_days: int = N_DAYS) -> List[str]:
    dates = pd.bdate_range(start="2026-01-05", periods=n_days)
    return [d.strftime("%Y-%m-%d") for d in dates]


def generate_synthetic_market(seed: int = SEED) -> SyntheticMarketBundle:
    """Deterministically generate 3 synthetic tickers x 120 trading days."""
    rng = np.random.default_rng(seed)
    dates = _generate_trading_dates(N_DAYS)

    base_configs = {
        "SYN_01": {"p0": 120.0, "drift": 0.0012, "vol": 0.018, "base_v": 4200, "div": 6.0},
        "SYN_02": {"p0": 85.0, "drift": 0.0005, "vol": 0.022, "base_v": 6800, "div": 4.2},
        "SYN_03": {"p0": 210.0, "drift": -0.0003, "vol": 0.016, "base_v": 2900, "div": 10.5},
    }

    ohlcv_map: Dict[str, pd.DataFrame] = {}
    inst_map: Dict[str, pd.DataFrame] = {}
    broker_map: Dict[str, pd.DataFrame] = {}
    dividends: List[Dict[str, Any]] = []
    audit_logs: List[Dict[str, Any]] = []

    for ticker in TICKERS:
        cfg = base_configs[ticker]
        # Synthetic regime wave + stochastic returns
        t = np.arange(N_DAYS)
        regime_wave = 0.0025 * np.sin(2 * np.pi * t / 45.0 + (TICKERS.index(ticker) * 1.1))
        daily_ret = cfg["drift"] + regime_wave + rng.normal(0.0, cfg["vol"], size=N_DAYS)
        daily_ret = np.clip(daily_ret, -0.085, 0.085)

        # True economic (dividend-adjusted) close path
        econ_close = np.empty(N_DAYS, dtype=float)
        econ_close[0] = cfg["p0"]
        for i in range(1, N_DAYS):
            econ_close[i] = econ_close[i - 1] * (1.0 + daily_ret[i])

        # Raw close before Day 40 ex-dividend adjustment
        # On Day 40 (idx 39), cash dividend D drops raw price; prior prices were higher by 1/f_t
        div_cash = cfg["div"]
        pre_close_raw = round(float(econ_close[EVENT_EX_DIV_IDX - 1]), 2)
        # Ensure clean factor f_t = (P_pre - D) / P_pre
        adj_factor_40 = (pre_close_raw - div_cash) / pre_close_raw

        raw_close = econ_close.copy()
        # Days 0..38 carry pre-dividend scale; Day 39 onward is post-dividend raw price
        raw_close[EVENT_EX_DIV_IDX:] = econ_close[EVENT_EX_DIV_IDX:] * adj_factor_40

        # Build raw OHLC around raw_close
        intraday_spread = np.abs(rng.normal(0.012, 0.005, size=N_DAYS))
        raw_open = np.empty(N_DAYS, dtype=float)
        raw_open[0] = raw_close[0] * (1.0 + rng.normal(0.0, 0.004))
        for i in range(1, N_DAYS):
            gap = rng.normal(0.0, 0.005)
            raw_open[i] = raw_close[i - 1] * (1.0 + gap)
        # Explicitly reflect ex-dividend reference gap on Day 40 open
        raw_open[EVENT_EX_DIV_IDX] = (raw_close[EVENT_EX_DIV_IDX - 1] - div_cash) * (
            1.0 + rng.normal(0.0, 0.004)
        )

        raw_high = np.maximum(raw_open, raw_close) * (1.0 + intraday_spread * 0.7)
        raw_low = np.minimum(raw_open, raw_close) * (1.0 - intraday_spread * 0.7)

        # Volume (lots)
        base_vol = cfg["base_v"] * np.exp(rng.normal(0.0, 0.32, size=N_DAYS))
        volume = np.maximum(300, np.round(base_vol)).astype(int)

        # --- Inject Boundary Event #1: Day 40 Ex-Dividend Gap ---
        div_date = dates[EVENT_EX_DIV_IDX]
        dividends.append(
            {
                "symbol": ticker,
                "ex_date": div_date,
                "day_index": EVENT_EX_DIV_IDX + 1,
                "cash_dividend": round(div_cash, 2),
                "stock_dividend": 0.0,
                "pre_close": round(float(raw_close[EVENT_EX_DIV_IDX - 1]), 2),
                "ref_price": round(float(raw_close[EVENT_EX_DIV_IDX - 1] - div_cash), 2),
                "adj_factor": round(float(adj_factor_40), 6),
            }
        )
        audit_logs.append(
            {
                "event_id": f"AUD_{ticker}_D40",
                "day_index": EVENT_EX_DIV_IDX + 1,
                "date": div_date,
                "symbol": ticker,
                "port_id": "port_dividends",
                "target_node": "node_pit_adjuster",
                "event_type": "EX_DIVIDEND_GAP",
                "severity": "INFO",
                "status": "ADJUSTED_BACKWARD_PROPORTIONAL",
                "metric_observed": f"raw_gap=-{div_cash:.2f} (adj_factor={adj_factor_40:.4f})",
                "action_taken": "Applied CRSP proportional backward adjustment f_t=(P_pre-D)/P_pre preserving return invariance.",
            }
        )

        # --- Inject Boundary Event #2: Day 65 Upstream Missing Value (Fallback) ---
        missing_date = dates[EVENT_MISSING_IDX]
        raw_close_with_nan = raw_close.copy()
        raw_close_with_nan[EVENT_MISSING_IDX] = np.nan
        # Deterministic PIT causal fallback: carry forward T-1 close, flag audit warning
        fallback_close = float(raw_close[EVENT_MISSING_IDX - 1])
        raw_close[EVENT_MISSING_IDX] = fallback_close
        raw_open[EVENT_MISSING_IDX] = fallback_close
        raw_high[EVENT_MISSING_IDX] = fallback_close
        raw_low[EVENT_MISSING_IDX] = fallback_close
        volume[EVENT_MISSING_IDX] = int(round(float(np.median(volume[EVENT_MISSING_IDX - 5 : EVENT_MISSING_IDX]))))

        audit_logs.append(
            {
                "event_id": f"AUD_{ticker}_D65",
                "day_index": EVENT_MISSING_IDX + 1,
                "date": missing_date,
                "symbol": ticker,
                "port_id": "port_mi_index",
                "target_node": "node_pit_adjuster",
                "event_type": "UPSTREAM_MISSING_FEED",
                "severity": "WARNING",
                "status": "FALLBACK_CAUSAL_FFILL",
                "metric_observed": "null_fields=['close','t86_foreign_net']",
                "action_taken": "Triggered causal PIT fallback (T-1 close carry-forward + zero-imputed institutional net); zero future leakage.",
            }
        )

        # --- Inject Boundary Event #3: Day 88 Extreme Volume Spike ---
        spike_date = dates[EVENT_VOL_SPIKE_IDX]
        prior_20d_mean = float(np.mean(volume[EVENT_VOL_SPIKE_IDX - 20 : EVENT_VOL_SPIKE_IDX]))
        spike_vol = int(round(prior_20d_mean * 8.6))
        volume[EVENT_VOL_SPIKE_IDX] = spike_vol
        audit_logs.append(
            {
                "event_id": f"AUD_{ticker}_D88",
                "day_index": EVENT_VOL_SPIKE_IDX + 1,
                "date": spike_date,
                "symbol": ticker,
                "port_id": "port_mi_index",
                "target_node": "node_signal_audit",
                "event_type": "EXTREME_VOLUME_ANOMALY",
                "severity": "ALERT",
                "status": "FLAGGED_FOR_AUDIT_REVIEW",
                "metric_observed": f"volume={spike_vol} lots (8.60x 20D mean {prior_20d_mean:.0f})",
                "action_taken": "Raised VOLUME_ZSCORE_ANOMALY alert (>5 sigma) and logged to audit_telemetry without dropping causal continuity.",
            }
        )

        # Compute cumulative proportional backward adjustment factor strictly
        adj_mult = np.ones(N_DAYS, dtype=float)
        adj_mult[:EVENT_EX_DIV_IDX] = adj_factor_40

        df_ohlcv = pd.DataFrame(
            {
                "date": dates,
                "day_index": np.arange(1, N_DAYS + 1),
                "symbol": ticker,
                "open": np.round(raw_open, 2),
                "high": np.round(raw_high, 2),
                "low": np.round(raw_low, 2),
                "close": np.round(raw_close, 2),
                "adj_open": np.round(raw_open * adj_mult, 2),
                "adj_high": np.round(raw_high * adj_mult, 2),
                "adj_low": np.round(raw_low * adj_mult, 2),
                "adj_close": np.round(raw_close * adj_mult, 2),
                "adj_factor": np.round(adj_mult, 6),
                "volume": volume,
                "is_fallback": [i == EVENT_MISSING_IDX for i in range(N_DAYS)],
                "is_vol_anomaly": [i == EVENT_VOL_SPIKE_IDX for i in range(N_DAYS)],
                "is_ex_div": [i == EVENT_EX_DIV_IDX for i in range(N_DAYS)],
            }
        )
        ohlcv_map[ticker] = df_ohlcv

        # --- Synthetic Three Institutional Flows (T86) ---
        # Correlated gently with return + persistent waves, integer lots reconciled
        ret_series = pd.Series(df_ohlcv["adj_close"]).pct_change().fillna(0.0).to_numpy()
        foreign_net = np.round(ret_series * volume * 8.5 + rng.normal(0, cfg["base_v"] * 0.08, N_DAYS)).astype(int)
        trust_net = np.round(0.35 * foreign_net + rng.normal(0, cfg["base_v"] * 0.04, N_DAYS)).astype(int)
        dealer_net = np.round(rng.normal(0, cfg["base_v"] * 0.03, N_DAYS)).astype(int)

        # Day 65 missing institutional flow -> zero-imputed fallback
        foreign_net[EVENT_MISSING_IDX] = 0
        trust_net[EVENT_MISSING_IDX] = 0
        dealer_net[EVENT_MISSING_IDX] = 0
        total_net = foreign_net + trust_net + dealer_net

        inst_map[ticker] = pd.DataFrame(
            {
                "date": dates,
                "day_index": np.arange(1, N_DAYS + 1),
                "symbol": ticker,
                "foreign_net": foreign_net,
                "trust_net": trust_net,
                "dealer_net": dealer_net,
                "total_net": total_net,
                "reconciled": True,
            }
        )

        # --- Synthetic 15 Broker Branches (BRK_01 ~ BRK_15) ---
        # BRK_01~BRK_05 act as smart accumulators, BRK_06~BRK_10 as passive distributors, BRK_11~BRK_15 as noise/hedgers
        broker_rows: List[Dict[str, Any]] = []
        for i in range(N_DAYS):
            vol_i = int(volume[i])
            close_i = float(df_ohlcv["adj_close"].iloc[i])
            trend_bias = 1.0 if ret_series[i] >= 0 else -1.0
            for b_idx, brk in enumerate(BROKERS):
                if b_idx < 5:
                    # Core accumulators
                    net = int(round(rng.normal(0.018 * vol_i * (1 + 0.4 * trend_bias), 0.022 * vol_i)))
                    is_hedge = False
                elif b_idx < 10:
                    # Passive distributors (exhaustion modeled via decaying sell pressure wave)
                    decay = max(0.25, 1.0 - 0.55 * np.sin(np.pi * (i % 35) / 35.0))
                    net = int(round(rng.normal(-0.015 * vol_i * decay, 0.018 * vol_i)))
                    is_hedge = False
                else:
                    # Noise / warrant hedge branches
                    net = int(round(rng.normal(0.0, 0.012 * vol_i)))
                    is_hedge = bool(b_idx >= 13)

                if i == EVENT_MISSING_IDX:
                    net = 0
                base_turn = max(5, int(round(abs(net) + rng.uniform(0.01, 0.04) * vol_i)))
                buy_lots = max(0, base_turn + max(net, 0))
                sell_lots = max(0, base_turn + max(-net, 0))
                net_lots = buy_lots - sell_lots
                broker_rows.append(
                    {
                        "date": dates[i],
                        "day_index": i + 1,
                        "symbol": ticker,
                        "broker_id": brk,
                        "buy_lots": buy_lots,
                        "sell_lots": sell_lots,
                        "net_lots": net_lots,
                        "vwap": round(close_i * (1.0 + rng.normal(0.0, 0.003)), 2),
                        "is_warrant_hedge": is_hedge,
                        "is_day_trade": bool(b_idx == 14 and (i % 4 == 0)),
                    }
                )
        broker_map[ticker] = pd.DataFrame(broker_rows)

    return SyntheticMarketBundle(
        dates=dates,
        ohlcv=ohlcv_map,
        institutional=inst_map,
        brokers=broker_map,
        dividends=dividends,
        audit_logs=audit_logs,
    )
