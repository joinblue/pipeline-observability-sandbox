"""Auxiliary synthetic port generators (T86, Credit/SBL, ETF Flows, BSR Broker Chips).

All records are 100% deterministically synthesized for architecture demonstration.
"""

from __future__ import annotations

from typing import Any, Dict, List
import numpy as np
import pandas as pd


def generate_institutional_flows(
    ticker: str,
    cfg: Dict[str, Any],
    dates: List[str],
    ret_series: np.ndarray,
    raw_volume: np.ndarray,
    t86_imputed: np.ndarray,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Generate reconciled T86 institutional flows realistically bounded relative to daily volume."""
    n_days = len(dates)
    raw_f = ret_series * raw_volume * 6.5 + rng.normal(0.0, cfg["base_v"] * 0.06, n_days)
    raw_t = 0.30 * raw_f + rng.normal(0.0, cfg["base_v"] * 0.03, n_days)
    raw_d = rng.normal(0.0, cfg["base_v"] * 0.02, n_days)

    foreign_net = np.round(np.clip(raw_f, -0.35 * raw_volume, 0.35 * raw_volume)).astype(int)
    trust_net = np.round(np.clip(raw_t, -0.15 * raw_volume, 0.15 * raw_volume)).astype(int)
    dealer_net = np.round(np.clip(raw_d, -0.10 * raw_volume, 0.10 * raw_volume)).astype(int)

    zero_mask = t86_imputed | (raw_volume == 0)
    foreign_net[zero_mask] = 0
    trust_net[zero_mask] = 0
    dealer_net[zero_mask] = 0

    return pd.DataFrame(
        {
            "date": dates,
            "day_index": np.arange(1, n_days + 1),
            "symbol": ticker,
            "foreign_net": foreign_net,
            "trust_net": trust_net,
            "dealer_net": dealer_net,
            "total_net": foreign_net + trust_net + dealer_net,
            "is_t86_imputed": t86_imputed,
            "reconciled": True,
        }
    )


def generate_credit_sbl(
    ticker: str,
    cfg: Dict[str, Any],
    dates: List[str],
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Generate synthetic Margin / Short / SBL daily balances matching port_credit_sbl schema."""
    n_days = len(dates)
    base_v = float(cfg["base_v"])
    margin_bal = np.maximum(0, np.round(base_v * 3.5 + np.cumsum(rng.normal(0.0, base_v * 0.08, n_days)))).astype(int)
    short_bal = np.maximum(0, np.round(base_v * 0.45 + np.cumsum(rng.normal(0.0, base_v * 0.02, n_days)))).astype(int)
    sbl_bal = np.maximum(0, np.round(base_v * 0.80 + np.cumsum(rng.normal(0.0, base_v * 0.03, n_days)))).astype(int)
    return pd.DataFrame(
        {
            "date": dates,
            "day_index": np.arange(1, n_days + 1),
            "symbol": ticker,
            "margin_balance": margin_bal,
            "short_balance": short_bal,
            "sbl_short_balance": sbl_bal,
        }
    )


def generate_etf_flows(
    ticker: str,
    cfg: Dict[str, Any],
    dates: List[str],
    raw_volume: np.ndarray,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Generate synthetic ETF constituent weights and passive flows matching port_etf_flows schema."""
    n_days = len(dates)
    base_weight = 1.8 if ticker == "SYN_01" else (1.2 if ticker == "SYN_02" else 2.6)
    weights = np.clip(base_weight + np.cumsum(rng.normal(0.0, 0.02, n_days)), 0.1, 15.0)
    raw_flow = rng.normal(0.0, cfg["base_v"] * 0.04, n_days)
    passive_lots = np.round(np.clip(raw_flow, -0.15 * raw_volume, 0.15 * raw_volume)).astype(int)
    passive_lots[raw_volume <= 0] = 0
    return pd.DataFrame(
        {
            "date": dates,
            "day_index": np.arange(1, n_days + 1),
            "symbol": ticker,
            "etf_weight_pct": np.round(weights, 4),
            "passive_flow_lots": passive_lots,
        }
    )


def _generate_broker_day(
    ticker: str,
    brokers: List[str],
    date_str: str,
    day_idx: int,
    vol_i: int,
    raw_close_i: float,
    trend_bias: float,
    rng: np.random.Generator,
) -> List[Dict[str, Any]]:
    """Generate 15 broker branch records for one day on raw price & raw volume scale."""
    if vol_i <= 0:
        return [
            {
                "date": date_str,
                "day_index": day_idx + 1,
                "symbol": ticker,
                "broker_id": brk,
                "buy_lots": 0,
                "sell_lots": 0,
                "net_lots": 0,
                "vwap": round(raw_close_i, 2),
                "is_warrant_hedge": bool(b_idx >= 13),
                "is_day_trade": False,
            }
            for b_idx, brk in enumerate(brokers)
        ]

    raw_buys = np.zeros(len(brokers), dtype=float)
    raw_sells = np.zeros(len(brokers), dtype=float)
    for b_idx in range(len(brokers)):
        if b_idx < 5:
            net = rng.normal(0.015 * vol_i * (1.0 + 0.35 * trend_bias), 0.018 * vol_i)
        elif b_idx < 10:
            decay = max(0.25, 1.0 - 0.55 * np.sin(np.pi * (day_idx % 35) / 35.0))
            net = rng.normal(-0.012 * vol_i * decay, 0.015 * vol_i)
        else:
            net = rng.normal(0.0, 0.010 * vol_i)
        base_turn = max(2.0, abs(net) + rng.uniform(0.008, 0.025) * vol_i)
        raw_buys[b_idx] = max(0.0, base_turn + max(net, 0.0))
        raw_sells[b_idx] = max(0.0, base_turn + max(-net, 0.0))

    max_agg = 0.85 * float(vol_i)
    buy_scale = min(1.0, max_agg / max(1.0, float(raw_buys.sum())))
    sell_scale = min(1.0, max_agg / max(1.0, float(raw_sells.sum())))

    rows: List[Dict[str, Any]] = []
    for b_idx, brk in enumerate(brokers):
        buy_lots = int(np.floor(raw_buys[b_idx] * buy_scale))
        sell_lots = int(np.floor(raw_sells[b_idx] * sell_scale))
        rows.append(
            {
                "date": date_str,
                "day_index": day_idx + 1,
                "symbol": ticker,
                "broker_id": brk,
                "buy_lots": buy_lots,
                "sell_lots": sell_lots,
                "net_lots": buy_lots - sell_lots,
                "vwap": round(raw_close_i * (1.0 + rng.normal(0.0, 0.003)), 2),
                "is_warrant_hedge": bool(b_idx >= 13),
                "is_day_trade": bool(b_idx == 14 and (day_idx % 4 == 0)),
            }
        )
    return rows


def generate_broker_rows(
    ticker: str,
    brokers: List[str],
    dates: List[str],
    raw_close: np.ndarray,
    ret_series: np.ndarray,
    raw_volume: np.ndarray,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Generate 15 broker branches x N_DAYS on consistent raw_close / raw_volume scale."""
    broker_rows: List[Dict[str, Any]] = []
    for i, date_str in enumerate(dates):
        trend_bias = 1.0 if ret_series[i] >= 0 else -1.0
        broker_rows.extend(
            _generate_broker_day(
                ticker, brokers, date_str, i, int(raw_volume[i]), float(raw_close[i]), trend_bias, rng
            )
        )
    return pd.DataFrame(broker_rows)
