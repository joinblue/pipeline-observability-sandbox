"""Deterministic synthetic market generator (seed=42) for architecture demonstration.

STRICT COMPLIANCE:
- Generates 100% synthetic OHLCV, institutional flows, and 15 synthetic broker branches.
- Zero real exchange data, zero real stock tickers, zero real broker names.
- Staggered per-ticker engineering boundary events:
    * SYN_01: Ex-Div+Split Day 42 (cash=3.5, stock=1.0 -> 1.10x), MI_INDEX missing Day 58, Vol spike Day 83 (~6.8x)
    * SYN_02: Ex-Div Day 36 (cash=2.2, stock=0.0 -> 1.00x), T86 missing Day 67, Vol spike Day 94 (~7.4x)
    * SYN_03: Ex-Div+Split Day 48 (cash=4.0, stock=0.5 -> 1.05x), Dual feed missing Day 71, Vol spike Day 102 (~9.2x)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd

try:
    from .scratch_market_ports import (
        generate_broker_rows,
        generate_credit_sbl,
        generate_etf_flows,
        generate_institutional_flows,
    )
except ImportError:
    from scratch_market_ports import (  # type: ignore[no-redef]
        generate_broker_rows,
        generate_credit_sbl,
        generate_etf_flows,
        generate_institutional_flows,
    )


TICKERS = ["SYN_01", "SYN_02", "SYN_03"]
BROKERS = [f"BRK_{i:02d}" for i in range(1, 16)]
N_DAYS = 120
SEED = 42

TICKER_CONFIGS: Dict[str, Dict[str, Any]] = {
    "SYN_01": {
        "p0": 120.0,
        "drift": 0.0012,
        "vol": 0.018,
        "base_v": 4200,
        "ex_div_day": 42,
        "cash_dividend": 3.5,
        "stock_dividend": 1.0,
        "missing_day": 58,
        "missing_type": "MI_INDEX",
        "vol_spike_day": 83,
        "vol_spike_mult": 6.8,
    },
    "SYN_02": {
        "p0": 85.0,
        "drift": 0.0005,
        "vol": 0.022,
        "base_v": 6800,
        "ex_div_day": 36,
        "cash_dividend": 2.2,
        "stock_dividend": 0.0,
        "missing_day": 67,
        "missing_type": "T86",
        "vol_spike_day": 94,
        "vol_spike_mult": 7.4,
    },
    "SYN_03": {
        "p0": 210.0,
        "drift": -0.0003,
        "vol": 0.016,
        "base_v": 2900,
        "ex_div_day": 48,
        "cash_dividend": 4.0,
        "stock_dividend": 0.5,
        "missing_day": 71,
        "missing_type": "DUAL",
        "vol_spike_day": 102,
        "vol_spike_mult": 9.2,
    },
}


@dataclass
class SyntheticMarketBundle:
    dates: List[str]
    ohlcv: Dict[str, pd.DataFrame]
    institutional: Dict[str, pd.DataFrame]
    credit_sbl: Dict[str, pd.DataFrame]
    etf_flows: Dict[str, pd.DataFrame]
    brokers: Dict[str, pd.DataFrame]
    dividends: List[Dict[str, Any]]
    corporate_actions: Dict[str, List[Dict[str, Any]]]
    audit_logs: List[Dict[str, Any]]


def _generate_trading_dates(n_days: int = N_DAYS) -> List[str]:
    dates = pd.bdate_range(start="2026-01-05", periods=n_days)
    return [d.strftime("%Y-%m-%d") for d in dates]


def apply_pit_backward_adjustment(
    df_raw: pd.DataFrame,
    corporate_actions: List[Dict[str, Any]],
    as_of_idx: int,
) -> pd.DataFrame:
    """Apply true Point-in-Time (PIT) backward adjustment using only events <= as_of_idx.

    For each corporate action with 0-indexed event_idx <= as_of_idx, bars < event_idx get:
        price_factor  = (ref_price - cash_dividend) / (ref_price * split_ratio)
        volume_factor = split_ratio
    """
    n_rows = len(df_raw)
    price_mult = np.ones(n_rows, dtype=float)
    vol_mult = np.ones(n_rows, dtype=float)

    raw_open = df_raw["raw_open"].to_numpy(dtype=float)
    raw_high = df_raw["raw_high"].to_numpy(dtype=float)
    raw_low = df_raw["raw_low"].to_numpy(dtype=float)
    raw_close = df_raw["raw_close"].to_numpy(dtype=float)
    raw_volume = df_raw["raw_volume"].to_numpy(dtype=float)

    for ev in corporate_actions:
        ev_idx = int(ev["day_index"]) - 1
        if ev_idx <= 0 or ev_idx > as_of_idx or ev_idx >= n_rows:
            continue
        cash_div = float(ev.get("cash_dividend", 0.0))
        stock_div = float(ev.get("stock_dividend", 0.0))
        split_ratio = 1.0 + (stock_div / 10.0)
        ref_price = float(raw_close[ev_idx - 1])
        if ref_price <= 0.0 or split_ratio <= 0.0:
            continue
        price_factor = (ref_price - cash_div) / (ref_price * split_ratio)
        price_mult[:ev_idx] *= price_factor
        vol_mult[:ev_idx] *= split_ratio

    out = df_raw.copy()
    out["adj_open"] = np.round(raw_open * price_mult, 4)
    out["adj_high"] = np.round(raw_high * price_mult, 4)
    out["adj_low"] = np.round(raw_low * price_mult, 4)
    out["adj_close"] = np.round(raw_close * price_mult, 4)
    out["adj_volume"] = np.round(raw_volume * vol_mult, 4)
    out["adj_factor"] = np.round(price_mult, 6)
    out["vol_adj_factor"] = np.round(vol_mult, 6)
    return out


def _build_corp_action_records(
    ticker: str,
    ex_idx: int,
    div_date: str,
    cash_div: float,
    stock_div: float,
    split_ratio: float,
    ref_price: float,
    ex_ref_price: float,
    price_factor: float,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Build dividend table entry, corporate action entry, and ex-date audit log."""
    div_record = {
        "symbol": ticker,
        "ex_date": div_date,
        "day_index": ex_idx + 1,
        "cash_dividend": round(cash_div, 2),
        "stock_dividend": round(stock_div, 2),
        "split_ratio": split_ratio,
        "ref_price": ref_price,
        "ex_ref_price": round(ex_ref_price, 2),
        "price_adj_factor": round(price_factor, 6),
        "vol_adj_factor": round(split_ratio, 6),
    }
    corp_action = {
        "day_index": ex_idx + 1,
        "date": div_date,
        "cash_dividend": round(cash_div, 2),
        "stock_dividend": round(stock_div, 2),
        "split_ratio": split_ratio,
        "ref_price": ref_price,
        "price_factor": round(price_factor, 6),
        "volume_factor": round(split_ratio, 6),
    }
    audit_log = {
        "event_id": f"AUD_{ticker}_D{ex_idx + 1}",
        "day_index": ex_idx + 1,
        "date": div_date,
        "symbol": ticker,
        "port_id": "port_dividends",
        "target_node": "node_pit_adjuster",
        "event_category": "CORPORATE_ACTION",
        "event_type": "EX_DIV_AND_SPLIT" if stock_div > 0 else "EX_DIVIDEND_GAP",
        "severity": "INFO",
        "status": "ADJUSTED_BACKWARD_PROPORTIONAL",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "metric_observed": (
            f"cash_div={cash_div:.2f}, stock_div={stock_div:.2f} "
            f"(split={split_ratio:.2f}x, p_fac={price_factor:.4f}, v_fac={split_ratio:.2f})"
        ),
        "action_taken": (
            "Applied PIT backward adjustment p_fac=(P_ref-D)/(P_ref*R) & "
            "v_fac=R preserving return invariance and split turnover conservation."
        ),
    }
    return div_record, corp_action, audit_log


def _simulate_raw_ohlcv_and_corp_action(
    ticker: str,
    t_pos: int,
    cfg: Dict[str, Any],
    dates: List[str],
    rng: np.random.Generator,
) -> Tuple[Dict[str, np.ndarray], Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Generate raw OHLCV arrays alongside ex-dividend/split corporate action metadata."""
    ex_idx = int(cfg["ex_div_day"]) - 1
    t = np.arange(N_DAYS)
    regime_wave = 0.0025 * np.sin(2.0 * np.pi * t / 45.0 + (t_pos * 1.1))
    daily_ret = np.clip(cfg["drift"] + regime_wave + rng.normal(0.0, cfg["vol"], size=N_DAYS), -0.085, 0.085)

    econ_close = np.empty(N_DAYS, dtype=float)
    econ_close[0] = float(cfg["p0"])
    for i in range(1, N_DAYS):
        econ_close[i] = econ_close[i - 1] * (1.0 + daily_ret[i])

    cash_div = float(cfg["cash_dividend"])
    stock_div = float(cfg["stock_dividend"])
    split_ratio = round(1.0 + (stock_div / 10.0), 6)
    ref_price = round(float(econ_close[ex_idx - 1]), 2)
    ex_ref_price = round((ref_price - cash_div) / split_ratio, 4)
    price_factor = (ref_price - cash_div) / (ref_price * split_ratio)

    raw_close = econ_close.copy()
    raw_close[ex_idx - 1] = ref_price
    raw_close[ex_idx:] = econ_close[ex_idx:] * price_factor

    intraday_spread = np.abs(rng.normal(0.012, 0.005, size=N_DAYS))
    raw_open = np.empty(N_DAYS, dtype=float)
    raw_open[0] = raw_close[0] * (1.0 + rng.normal(0.0, 0.004))
    for i in range(1, N_DAYS):
        raw_open[i] = raw_close[i - 1] * (1.0 + rng.normal(0.0, 0.005))
    raw_open[ex_idx] = ex_ref_price * (1.0 + rng.normal(0.0, 0.004))

    raw_open = np.round(raw_open, 2)
    raw_close = np.round(raw_close, 2)
    raw_high = np.maximum(np.round(np.maximum(raw_open, raw_close) * (1.0 + intraday_spread * 0.7), 2), np.maximum(raw_open, raw_close))
    raw_low = np.minimum(np.round(np.minimum(raw_open, raw_close) * (1.0 - intraday_spread * 0.7), 2), np.minimum(raw_open, raw_close))

    base_vol = cfg["base_v"] * np.exp(rng.normal(0.0, 0.30, size=N_DAYS))
    base_vol[ex_idx:] = base_vol[ex_idx:] * split_ratio
    raw_volume = np.maximum(300, np.round(base_vol)).astype(int)

    div_record, corp_action, audit_log = _build_corp_action_records(
        ticker, ex_idx, dates[ex_idx], cash_div, stock_div, split_ratio, ref_price, ex_ref_price, price_factor
    )
    arrays = {
        "raw_open": raw_open,
        "raw_high": raw_high,
        "raw_low": raw_low,
        "raw_close": raw_close,
        "raw_volume": raw_volume,
    }
    return arrays, div_record, corp_action, audit_log


def _make_missing_feed_log(
    ticker: str,
    miss_idx: int,
    missing_date: str,
    suffix: str,
    port_id: str,
    status: str,
    metric_observed: str,
    action_taken: str,
) -> Dict[str, Any]:
    return {
        "event_id": f"AUD_{ticker}_D{miss_idx + 1}_{suffix}",
        "day_index": miss_idx + 1,
        "date": missing_date,
        "symbol": ticker,
        "port_id": port_id,
        "target_node": "node_pit_adjuster",
        "event_category": "ANOMALY",
        "event_type": "UPSTREAM_MISSING_FEED",
        "severity": "WARNING",
        "status": status,
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "metric_observed": metric_observed,
        "action_taken": action_taken,
    }


def _inject_missing_feed_event(
    ticker: str,
    cfg: Dict[str, Any],
    dates: List[str],
    arrays: Dict[str, np.ndarray],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[str | None], List[Dict[str, Any]]]:
    """Inject staggered MI_INDEX / T86 / DUAL missing-feed event with strict port hygiene."""
    miss_idx = int(cfg["missing_day"]) - 1
    miss_type = str(cfg["missing_type"])
    missing_date = dates[miss_idx]

    ohlc_imputed = np.zeros(N_DAYS, dtype=bool)
    t86_imputed = np.zeros(N_DAYS, dtype=bool)
    gate_blocked = np.zeros(N_DAYS, dtype=bool)
    gate_reason: List[str | None] = [None] * N_DAYS
    logs: List[Dict[str, Any]] = []

    if miss_type in ("MI_INDEX", "DUAL"):
        prev_close = float(arrays["raw_close"][miss_idx - 1])
        arrays["raw_open"][miss_idx] = prev_close
        arrays["raw_high"][miss_idx] = prev_close
        arrays["raw_low"][miss_idx] = prev_close
        arrays["raw_close"][miss_idx] = prev_close
        arrays["raw_volume"][miss_idx] = 0
        ohlc_imputed[miss_idx] = True
        logs.append(
            _make_missing_feed_log(
                ticker,
                miss_idx,
                missing_date,
                "MI",
                "port_mi_index",
                "FROZEN_BAR_GATE_BLOCKED",
                "null_fields=['open','high','low','close','volume']",
                (
                    "Froze bar to T-1 close (O=H=L=C=prev_close, vol=0) preserving OHLC invariant; "
                    "flagged is_imputed=True & blocked T+1 Execution Gate."
                ),
            )
        )

    if miss_type in ("T86", "DUAL"):
        t86_imputed[miss_idx] = True
        logs.append(
            _make_missing_feed_log(
                ticker,
                miss_idx,
                missing_date,
                "T86",
                "port_t86",
                "DEGRADED_GATE_BLOCKED",
                "null_fields=['foreign_net','trust_net','dealer_net']",
                (
                    "Flagged is_t86_imputed=True (zero-filled placeholder) and froze T+1 Execution Gate "
                    "to prevent treating missing institutional feed as zero-flow signal."
                ),
            )
        )

    gate_blocked[miss_idx] = True
    reason_map = {
        "MI_INDEX": "UPSTREAM_OHLC_IMPUTED",
        "T86": "UPSTREAM_T86_IMPUTED",
        "DUAL": "DUAL_FEED_IMPUTED",
    }
    gate_reason[miss_idx] = reason_map[miss_type]
    return ohlc_imputed, t86_imputed, gate_blocked, gate_reason, logs


def _inject_volume_spike_event(
    ticker: str,
    cfg: Dict[str, Any],
    dates: List[str],
    raw_volume: np.ndarray,
    gate_blocked: np.ndarray,
    gate_reason: List[str | None],
) -> Dict[str, Any]:
    """Inject staggered >5 sigma volume spike with dynamically computed trailing 20D stats."""
    spike_idx = int(cfg["vol_spike_day"]) - 1
    prior_20d = raw_volume[spike_idx - 20 : spike_idx].astype(float)
    prior_20d_mean = float(np.mean(prior_20d))
    prior_20d_std = float(np.std(prior_20d, ddof=1))
    spike_vol = int(round(prior_20d_mean * float(cfg["vol_spike_mult"])))
    raw_volume[spike_idx] = spike_vol

    actual_mult = spike_vol / max(1e-9, prior_20d_mean)
    actual_zscore = (spike_vol - prior_20d_mean) / max(1e-9, prior_20d_std)
    gate_blocked[spike_idx] = True
    gate_reason[spike_idx] = "VOLUME_ANOMALY_GT_5SIGMA"

    return {
        "event_id": f"AUD_{ticker}_D{spike_idx + 1}",
        "day_index": spike_idx + 1,
        "date": dates[spike_idx],
        "symbol": ticker,
        "port_id": "port_mi_index",
        "target_node": "node_dual_window_breaker",
        "event_category": "ANOMALY",
        "event_type": "EXTREME_VOLUME_ANOMALY",
        "severity": "ALERT",
        "status": "GATE_BLOCKED_AUDIT_REVIEW",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "metric_observed": (
            f"volume={spike_vol} lots ({actual_mult:.2f}x trailing 20D mean {prior_20d_mean:.0f}, "
            f"std={prior_20d_std:.1f}, z={actual_zscore:.2f}σ)"
        ),
        "action_taken": (
            "Triggered VOLUME_ANOMALY_GT_5SIGMA gate freeze (>5σ trailing 20D) "
            "while preserving causal series continuity."
        ),
        "prior_20d_mean": round(prior_20d_mean, 2),
        "prior_20d_std": round(prior_20d_std, 2),
        "actual_multiplier": round(actual_mult, 4),
        "actual_zscore": round(actual_zscore, 4),
    }


def generate_synthetic_market(seed: int = SEED) -> SyntheticMarketBundle:
    """Deterministically generate 3 synthetic tickers x 120 trading days with staggered anomalies."""
    rng = np.random.default_rng(seed)
    rng_aux = np.random.default_rng(seed + 1000)
    dates = _generate_trading_dates(N_DAYS)

    ohlcv_map: Dict[str, pd.DataFrame] = {}
    inst_map: Dict[str, pd.DataFrame] = {}
    credit_sbl_map: Dict[str, pd.DataFrame] = {}
    etf_flows_map: Dict[str, pd.DataFrame] = {}
    broker_map: Dict[str, pd.DataFrame] = {}
    dividends: List[Dict[str, Any]] = []
    corp_actions_map: Dict[str, List[Dict[str, Any]]] = {}
    audit_logs: List[Dict[str, Any]] = []

    for t_pos, ticker in enumerate(TICKERS):
        cfg = TICKER_CONFIGS[ticker]
        ex_idx = int(cfg["ex_div_day"]) - 1
        spike_idx = int(cfg["vol_spike_day"]) - 1

        arrays, div_rec, corp_act, div_log = _simulate_raw_ohlcv_and_corp_action(ticker, t_pos, cfg, dates, rng)
        dividends.append(div_rec)
        corp_actions_map[ticker] = [corp_act]
        audit_logs.append(div_log)

        ohlc_imp, t86_imp, gate_blk, gate_rsn, miss_logs = _inject_missing_feed_event(ticker, cfg, dates, arrays)
        audit_logs.extend(miss_logs)
        audit_logs.append(_inject_volume_spike_event(ticker, cfg, dates, arrays["raw_volume"], gate_blk, gate_rsn))

        is_imputed = ohlc_imp | t86_imp
        df_raw = pd.DataFrame(
            {
                "date": dates,
                "day_index": np.arange(1, N_DAYS + 1),
                "symbol": ticker,
                "raw_open": arrays["raw_open"],
                "raw_high": arrays["raw_high"],
                "raw_low": arrays["raw_low"],
                "raw_close": arrays["raw_close"],
                "raw_volume": arrays["raw_volume"],
                "is_imputed": is_imputed,
                "ohlc_imputed": ohlc_imp,
                "is_t86_imputed": t86_imp,
                "is_fallback": is_imputed,
                "is_vol_anomaly": [i == spike_idx for i in range(N_DAYS)],
                "is_ex_div": [i == ex_idx for i in range(N_DAYS)],
                "gate_blocked": gate_blk,
                "gate_block_reason": gate_rsn,
            }
        )
        df_ohlcv = apply_pit_backward_adjustment(df_raw, corp_actions_map[ticker], as_of_idx=N_DAYS - 1)
        ohlcv_map[ticker] = df_ohlcv

        ret_series = pd.Series(df_ohlcv["adj_close"]).pct_change().fillna(0.0).to_numpy()
        inst_map[ticker] = generate_institutional_flows(
            ticker, cfg, dates, ret_series, arrays["raw_volume"], t86_imp, rng
        )
        broker_map[ticker] = generate_broker_rows(
            ticker, BROKERS, dates, arrays["raw_close"], ret_series, arrays["raw_volume"], rng
        )
        credit_sbl_map[ticker] = generate_credit_sbl(ticker, cfg, dates, rng_aux)
        etf_flows_map[ticker] = generate_etf_flows(ticker, cfg, dates, arrays["raw_volume"], rng_aux)

    return SyntheticMarketBundle(
        dates=dates,
        ohlcv=ohlcv_map,
        institutional=inst_map,
        credit_sbl=credit_sbl_map,
        etf_flows=etf_flows_map,
        brokers=broker_map,
        dividends=dividends,
        corporate_actions=corp_actions_map,
        audit_logs=audit_logs,
    )
