"""Build static showcase_bundle.json for the Pipeline Observability & Operator Sandbox.

Outputs:
    frontend/public/data/showcase_bundle.json

Contains 4 top-level blocks:
    1. lineage_dag       - Enriched 5-column ETL/Forensics/Risk/Serving DAG
    2. audit_telemetry   - Staggered anomaly interceptions, dynamic KPIs, compliance metadata
    3. pit_snapshots     - True Point-in-Time backward-adjusted checkpoints & T+1 gate isolation
    4. operator_series   - Full 120D raw+adjusted OHLCV, corporate actions, flows & ref operators
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

try:
    from .synthetic_market import (
        BROKERS,
        N_DAYS,
        SEED,
        TICKER_CONFIGS,
        TICKERS,
        SyntheticMarketBundle,
        apply_pit_backward_adjustment,
        generate_synthetic_market,
    )
    from .operators import compute_all_operators
except ImportError:
    from synthetic_market import (  # type: ignore[no-redef]
        BROKERS,
        N_DAYS,
        SEED,
        TICKER_CONFIGS,
        TICKERS,
        SyntheticMarketBundle,
        apply_pit_backward_adjustment,
        generate_synthetic_market,
    )
    from operators import compute_all_operators  # type: ignore[no-redef]


_DAG_NODE_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "port_mi_index",
        "label": "MI_INDEX Daily OHLCV",
        "layer": "DATA_PORT",
        "status": "HEALTHY_WITH_ALERTS",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 0, "y": 0},
        "storage_path": "processed/mi_index/{market}/{YYYYMMDD}.parquet",
        "partition_strategy": "Daily Parquet Partition by Market (TSE/OTC) & Trade Date",
        "sla": "T+0 15:30 Post-Market Sync",
        "schema": [
            {"name": "date", "type": "date32", "nullable": False, "desc": "Trading date (YYYY-MM-DD)"},
            {"name": "symbol", "type": "string", "nullable": False, "desc": "Synthetic ticker (^SYN_\\d{2}$)"},
            {"name": "open", "type": "float64", "nullable": False, "desc": "Raw session open price"},
            {"name": "high", "type": "float64", "nullable": False, "desc": "Raw session high price"},
            {"name": "low", "type": "float64", "nullable": False, "desc": "Raw session low price"},
            {"name": "close", "type": "float64", "nullable": False, "desc": "Raw session close price"},
            {
                "name": "volume",
                "type": "int64",
                "nullable": False,
                "desc": "int64 — lots (1,000 shares; converted from TWSE raw share counts with odd-lot truncation)",
            },
            {"name": "is_imputed", "type": "bool", "nullable": False, "desc": "True when upstream bar is frozen/imputed"},
        ],
    },
    {
        "id": "port_t86",
        "label": "T86 Institutional Flows",
        "layer": "DATA_PORT",
        "status": "DEGRADED",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 0, "y": 140},
        "storage_path": "processed/t86/{market}/{YYYYMMDD}.parquet",
        "partition_strategy": "Daily Parquet Partition; Auto-Reconciles total_net = F + T + D",
        "sla": "T+0 16:30 Institutional Net-Flow Sync",
        "schema": [
            {"name": "date", "type": "date32", "nullable": False, "desc": "Trading date"},
            {"name": "symbol", "type": "string", "nullable": False, "desc": "Synthetic ticker"},
            {"name": "foreign_net", "type": "int64", "nullable": False, "desc": "Foreign investor net lots"},
            {"name": "trust_net", "type": "int64", "nullable": False, "desc": "Investment trust net lots"},
            {"name": "dealer_net", "type": "int64", "nullable": False, "desc": "Proprietary dealer net lots"},
            {"name": "total_net", "type": "int64", "nullable": False, "desc": "Reconciled integer sum"},
            {"name": "is_t86_imputed", "type": "bool", "nullable": False, "desc": "True when T86 feed missing (gate blocked)"},
        ],
    },
    {
        "id": "port_credit_sbl",
        "label": "Margin / Short / SBL (融資融券與借券)",
        "layer": "DATA_PORT",
        "status": "HEALTHY",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 0, "y": 280},
        "storage_path": "processed/credit_sbl/{market}/{YYYYMMDD}.parquet",
        "partition_strategy": "Daily Parquet Partition; Tracks Margin Balance & SBL Short Quota",
        "sla": "T+0 17:15 Margin & SBL Sync",
        "schema": [
            {"name": "date", "type": "date32", "nullable": False, "desc": "Trading date"},
            {"name": "symbol", "type": "string", "nullable": False, "desc": "Synthetic ticker"},
            {"name": "margin_balance", "type": "int64", "nullable": False, "desc": "Margin financing balance (lots)"},
            {"name": "short_balance", "type": "int64", "nullable": False, "desc": "Margin short balance (lots)"},
            {"name": "sbl_short_balance", "type": "int64", "nullable": False, "desc": "SBL short balance (lots)"},
        ],
    },
    {
        "id": "port_etf_flows",
        "label": "ETF Constituents & Fund Flows",
        "layer": "DATA_PORT",
        "status": "HEALTHY",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 0, "y": 420},
        "storage_path": "processed/etf_flows/{YYYYMMDD}.parquet",
        "partition_strategy": "Daily Parquet Partition; Passive Rebalance & Creation/Redemption Basket",
        "sla": "T+0 18:00 ETF Constituents & Flow Sync",
        "schema": [
            {"name": "date", "type": "date32", "nullable": False, "desc": "Trading date"},
            {"name": "symbol", "type": "string", "nullable": False, "desc": "Constituent ticker"},
            {"name": "etf_weight_pct", "type": "float64", "nullable": False, "desc": "Aggregate passive ETF weight (%)"},
            {"name": "passive_flow_lots", "type": "int64", "nullable": False, "desc": "Passive creation/redemption net lots"},
        ],
    },
    {
        "id": "port_bsr_chips",
        "label": "BSR Broker Chips (Hive)",
        "layer": "DATA_PORT",
        "status": "HEALTHY",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 0, "y": 560},
        "storage_path": "chips/standard/symbol={SYMBOL}/year={YYYY}/date={YYYYMMDD}/data.parquet",
        "partition_strategy": "3-Level Hive Partition (symbol / year / date) + Annual Merged Tier",
        "sla": "T+0 19:30 Broker Branch Partition Sync",
        "schema": [
            {"name": "date", "type": "date32", "nullable": False, "desc": "Trading date"},
            {"name": "symbol", "type": "string", "nullable": False, "desc": "Synthetic ticker"},
            {"name": "broker_id", "type": "string", "nullable": False, "desc": "Synthetic broker (^BRK_\\d{2}$)"},
            {"name": "buy_lots", "type": "int64", "nullable": False, "desc": "Branch buy volume (lots)"},
            {"name": "sell_lots", "type": "int64", "nullable": False, "desc": "Branch sell volume (lots)"},
            {"name": "net_lots", "type": "int64", "nullable": False, "desc": "buy_lots - sell_lots"},
            {"name": "vwap", "type": "float64", "nullable": False, "desc": "Branch execution VWAP"},
            {"name": "is_warrant_hedge", "type": "bool", "nullable": False, "desc": "Warrant market-maker noise filter flag"},
            {"name": "is_day_trade", "type": "bool", "nullable": False, "desc": "Intraday round-trip noise filter flag"},
        ],
    },
    {
        "id": "port_dividends",
        "label": "Corporate Actions & Dividends",
        "layer": "DATA_PORT",
        "status": "HEALTHY",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 0, "y": 700},
        "storage_path": "events/dividends/year={YYYY}/all_events.parquet",
        "partition_strategy": "Annual Consolidated Event Table (Immutable Append)",
        "sla": "T-1 08:30 Ex-Date Corporate Action Schedule",
        "schema": [
            {"name": "ex_date", "type": "date32", "nullable": False, "desc": "Ex-dividend / ex-rights effective date"},
            {"name": "symbol", "type": "string", "nullable": False, "desc": "Synthetic ticker"},
            {"name": "cash_dividend", "type": "float64", "nullable": False, "desc": "Cash dividend per share"},
            {"name": "stock_dividend", "type": "float64", "nullable": False, "desc": "Stock dividend per share (par=10)"},
            {"name": "split_ratio", "type": "float64", "nullable": False, "desc": "1 + stock_dividend / 10"},
            {"name": "ref_price", "type": "float64", "nullable": False, "desc": "T-1 closing reference price"},
            {"name": "price_adj_factor", "type": "float64", "nullable": False, "desc": "(ref_price - cash_div) / (ref_price * split_ratio)"},
            {"name": "vol_adj_factor", "type": "float64", "nullable": False, "desc": "split_ratio (conserves split turnover)"},
        ],
    },
    {
        "id": "node_pit_adjuster",
        "label": "PIT Backward Adjuster & Fallback",
        "layer": "TRANSFORM",
        "status": "VERIFIED_CAUSAL",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 340, "y": 140},
        "storage_path": "memory://pit_adjusted_frame",
        "partition_strategy": "In-Memory Causal Slice [0 .. T] Applying Only Events <= T",
        "sla": "Deterministic < 15ms / Symbol",
        "schema": [
            {"name": "adj_close", "type": "float64", "nullable": False, "desc": "PIT backward-adjusted close"},
            {"name": "adj_volume", "type": "float64", "nullable": False, "desc": "Split-conserving adjusted volume"},
            {"name": "adj_factor", "type": "float64", "nullable": False, "desc": "Cumulative PIT price multiplier"},
            {"name": "is_imputed", "type": "bool", "nullable": False, "desc": "True when upstream OHLC or T86 feed imputed"},
        ],
    },
    {
        "id": "node_fifo_cost_wall",
        "label": "Broker FIFO Cost-Wall Forensics (主力成本牆鑑識)",
        "layer": "FORENSICS",
        "status": "VERIFIED_CAUSAL",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 340, "y": 560},
        "storage_path": "memory://broker_fifo_inventory",
        "partition_strategy": "Per-Branch FIFO Queue Ledger (Clean Non-Hedge Branches Only)",
        "sla": "Causal Daily Cost-Basis Reconciliation",
        "schema": [
            {"name": "broker_id", "type": "string", "nullable": False, "desc": "Synthetic broker branch"},
            {"name": "fifo_avg_cost", "type": "float64", "nullable": True, "desc": "Remaining inventory FIFO cost basis"},
            {"name": "cost_wall_lots", "type": "int64", "nullable": False, "desc": "Active inventory clustered near cost wall"},
        ],
    },
    {
        "id": "node_operator_engine",
        "label": "Vectorized Operator Engine",
        "layer": "COMPUTE",
        "status": "VERIFIED_CAUSAL",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 680, "y": 320},
        "storage_path": "memory://causal_factor_matrix",
        "partition_strategy": "Strictly Trailing shift(1) Windows; Null Warmup (Zero .fillna(0))",
        "sla": "Pure Math · Zero Side Effects",
        "schema": [
            {"name": "rolling_zscore", "type": "float64", "nullable": True, "desc": "Trailing [T-W..T-1] ddof=1 Z-Score"},
            {"name": "bsr_conc", "type": "float64", "nullable": True, "desc": "Clean Top-5 BSR concentration (%)"},
            {"name": "passive_sell_exhaustion", "type": "float64", "nullable": True, "desc": "Trailing baseline sell-pressure decay"},
        ],
    },
    {
        "id": "node_dual_window_breaker",
        "label": "Dual-Window H1+H2 Breaker & Liquidity Guard",
        "layer": "RISK_CONTROL",
        "status": "ARMED_CAUSAL",
        "telemetry_mode": "STREAM_GUARD",
        "position": {"x": 1020, "y": 320},
        "storage_path": "risk/circuit_breaker/{YYYYMMDD}.parquet",
        "partition_strategy": "Dual-Window H1+H2 Audit + PIVOT_REQUIRED Circuit Breaker & Thin-Liquidity Isolation",
        "sla": "Pre-Signal Risk Gate (< 5ms)",
        "schema": [
            {"name": "h1_h2_regime_ok", "type": "bool", "nullable": False, "desc": "Dual-window structural consistency flag"},
            {"name": "circuit_breaker_state", "type": "string", "nullable": False, "desc": "NOMINAL / PIVOT_REQUIRED / HALTED"},
            {"name": "thin_liquidity_isolated", "type": "bool", "nullable": False, "desc": "True when ADV falls below liquidity floor"},
        ],
    },
    {
        "id": "node_signal_audit",
        "label": "T+1 Execution & Compliance Gate",
        "layer": "SERVING",
        "status": "GATE_PASSED",
        "telemetry_mode": "BATCH_AUDIT_GATE",
        "position": {"x": 1360, "y": 320},
        "storage_path": "serving/signals/{YYYYMMDD}.parquet",
        "partition_strategy": "Daily Serving Parquet + Gate Audit Report (reports/t1_execution_gate.json)",
        "sla": "T+1 Next-Open Execution Isolation",
        "schema": [
            {"name": "signal_date", "type": "date32", "nullable": False, "desc": "Information cutoff date T"},
            {"name": "execution_date", "type": "date32", "nullable": False, "desc": "Earliest tradable session T+1"},
            {"name": "gate_blocked", "type": "bool", "nullable": False, "desc": "True when imputed feed or >5σ anomaly freezes entry"},
            {"name": "gate_block_reason", "type": "string", "nullable": True, "desc": "Machine-readable block code"},
        ],
    },
]

_DAG_EDGES: List[Dict[str, str]] = [
    {"id": "e1", "source": "port_mi_index", "target": "node_pit_adjuster", "label": "Raw OHLCV"},
    {"id": "e2", "source": "port_t86", "target": "node_pit_adjuster", "label": "Institutional Flows"},
    {"id": "e3", "source": "port_credit_sbl", "target": "node_pit_adjuster", "label": "Margin & SBL"},
    {"id": "e4", "source": "port_etf_flows", "target": "node_pit_adjuster", "label": "ETF Flows"},
    {"id": "e5", "source": "port_dividends", "target": "node_pit_adjuster", "label": "Split & Div Factors"},
    {"id": "e6", "source": "port_bsr_chips", "target": "node_fifo_cost_wall", "label": "Clean BSR Lots"},
    {"id": "e7", "source": "node_pit_adjuster", "target": "node_operator_engine", "label": "PIT Adjusted Frame"},
    {"id": "e8", "source": "node_fifo_cost_wall", "target": "node_operator_engine", "label": "FIFO Cost-Wall"},
    {"id": "e9", "source": "node_operator_engine", "target": "node_dual_window_breaker", "label": "Causal Factors"},
    {"id": "e10", "source": "node_dual_window_breaker", "target": "node_signal_audit", "label": "H1+H2 Verified Signals"},
    {"id": "e11", "source": "port_mi_index", "target": "node_signal_audit", "label": ">5σ Volume Audit"},
]


def _json_num(val: Any) -> Optional[float]:
    """Convert scalar to finite float or None (JSON null); never emit NaN/Inf."""
    if val is None or pd.isna(val):
        return None
    fval = float(val)
    return fval if math.isfinite(fval) else None


def _build_lineage_dag(audit_logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    anomalies_by_node: Dict[str, List[str]] = {}
    for log in audit_logs:
        anomalies_by_node.setdefault(log["port_id"], []).append(log["event_id"])
        anomalies_by_node.setdefault(log["target_node"], []).append(log["event_id"])

    nodes = []
    for tpl in _DAG_NODE_TEMPLATES:
        node = dict(tpl)
        node["anomaly_ids"] = anomalies_by_node.get(node["id"], [])
        if node["id"] == "port_t86":
            node["status"] = "DEGRADED" if node["anomaly_ids"] else "HEALTHY"
        nodes.append(node)
    return {"nodes": nodes, "edges": list(_DAG_EDGES)}


def _build_daily_record(
    row: pd.Series,
    irow: pd.Series,
    orow: pd.Series,
    sub_b: pd.DataFrame,
) -> Dict[str, Any]:
    """Assemble one daily bar record combining raw/adjusted OHLCV, flows, operators, and gate flags."""
    sell_sum = float(sub_b[sub_b["net_lots"] < 0]["net_lots"].abs().sum())
    nets = sorted(sub_b["net_lots"].tolist())
    top5_buy = float(sum(x for x in nets[-5:] if x > 0))
    top5_sell = float(sum(-x for x in nets[:5] if x < 0))
    raw_vol = int(row["raw_volume"])
    raw_daily_conc = round(((top5_buy - top5_sell) / raw_vol) * 100.0, 6) if raw_vol > 0 else 0.0

    return {
        "day_index": int(row["day_index"]),
        "date": str(row["date"]),
        "raw_open": float(row["raw_open"]),
        "raw_high": float(row["raw_high"]),
        "raw_low": float(row["raw_low"]),
        "raw_close": float(row["raw_close"]),
        "raw_volume": raw_vol,
        "open": float(row["raw_open"]),
        "high": float(row["raw_high"]),
        "low": float(row["raw_low"]),
        "close": float(row["raw_close"]),
        "volume": raw_vol,
        "adj_open": float(row["adj_open"]),
        "adj_high": float(row["adj_high"]),
        "adj_low": float(row["adj_low"]),
        "adj_close": float(row["adj_close"]),
        "adj_volume": float(row["adj_volume"]),
        "adj_factor": float(row["adj_factor"]),
        "vol_adj_factor": float(row["vol_adj_factor"]),
        "foreign_net": int(irow["foreign_net"]),
        "trust_net": int(irow["trust_net"]),
        "dealer_net": int(irow["dealer_net"]),
        "total_net": int(irow["total_net"]),
        "raw_daily_conc": raw_daily_conc,
        "daily_sell_pressure": round(sell_sum, 2),
        "rolling_zscore": _json_num(orow["rolling_zscore"]),
        "bsr_conc": _json_num(orow["bsr_conc"]),
        "passive_sell_exhaustion": _json_num(orow["passive_sell_exhaustion"]),
        "ma10": _json_num(orow["ma10"]),
        "ma20": _json_num(orow["ma20"]),
        "is_ex_div": bool(row["is_ex_div"]),
        "is_imputed": bool(row["is_imputed"]),
        "ohlc_imputed": bool(row["ohlc_imputed"]),
        "is_t86_imputed": bool(row["is_t86_imputed"]),
        "is_fallback": bool(row["is_fallback"]),
        "is_vol_anomaly": bool(row["is_vol_anomaly"]),
        "gate_blocked": bool(row["gate_blocked"]),
        "gate_block_reason": row["gate_block_reason"],
    }


def _build_ticker_operator_series(
    ticker: str,
    df_ohlcv: pd.DataFrame,
    df_inst: pd.DataFrame,
    df_brk: pd.DataFrame,
    corp_actions: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Assemble full 120D raw+adjusted OHLCV, corporate actions, ref operators, and broker profiles."""
    df_ops = compute_all_operators(df_ohlcv, df_brk, z_window=20, bsr_window=10)
    clean_brk = df_brk[(~df_brk["is_warrant_hedge"]) & (~df_brk["is_day_trade"])]
    daily_records = [
        _build_daily_record(
            df_ohlcv.iloc[idx],
            df_inst.iloc[idx],
            df_ops.iloc[idx],
            clean_brk[clean_brk["date"] == str(df_ohlcv.iloc[idx]["date"])],
        )
        for idx in range(N_DAYS)
    ]

    brk_summary = (
        df_brk.groupby("broker_id", as_index=False)
        .agg(
            total_buy=("buy_lots", "sum"),
            total_sell=("sell_lots", "sum"),
            net_lots=("net_lots", "sum"),
            avg_vwap=("vwap", "mean"),
            is_warrant_hedge=("is_warrant_hedge", "max"),
        )
        .sort_values("net_lots", ascending=False)
    )
    broker_profiles = [
        {
            "broker_id": str(r["broker_id"]),
            "total_buy": int(r["total_buy"]),
            "total_sell": int(r["total_sell"]),
            "net_lots": int(r["net_lots"]),
            "avg_vwap": round(float(r["avg_vwap"]), 2),
            "is_warrant_hedge": bool(r["is_warrant_hedge"]),
        }
        for _, r in brk_summary.iterrows()
    ]

    return {
        "symbol": ticker,
        "trading_days": N_DAYS,
        "corporate_actions": corp_actions,
        "operator_ref_w20": {
            "z_window": 20,
            "bsr_window": 10,
            "rolling_zscore": [_json_num(v) for v in df_ops["rolling_zscore"].tolist()],
            "bsr_conc": [_json_num(v) for v in df_ops["bsr_conc"].tolist()],
            "passive_sell_exhaustion": [_json_num(v) for v in df_ops["passive_sell_exhaustion"].tolist()],
        },
        "series": daily_records,
        "broker_profiles": broker_profiles,
    }


def _build_ticker_pit_snapshots(
    ticker: str,
    dates: List[str],
    df_ohlcv: pd.DataFrame,
    df_brk: pd.DataFrame,
    corp_actions: List[Dict[str, Any]],
    div_event: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute true PIT checkpoints strictly applying only corporate actions <= t_idx."""
    cfg = TICKER_CONFIGS[ticker]
    ex_idx = int(cfg["ex_div_day"]) - 1
    miss_idx = int(cfg["missing_day"]) - 1
    spike_idx = int(cfg["vol_spike_day"]) - 1
    checkpoint_indices = sorted({24, ex_idx - 1, ex_idx, miss_idx, spike_idx, 109})

    checkpoints: List[Dict[str, Any]] = []
    for t_idx in checkpoint_indices:
        pit_frame = apply_pit_backward_adjustment(df_ohlcv, corp_actions, as_of_idx=t_idx)
        slice_ohlcv = pit_frame.iloc[: t_idx + 1].copy()
        slice_brk = df_brk[df_brk["day_index"] <= (t_idx + 1)].copy()
        slice_ops = compute_all_operators(slice_ohlcv, slice_brk, z_window=20, bsr_window=10)
        last_row = slice_ohlcv.iloc[-1]
        exec_date = dates[t_idx + 1] if (t_idx + 1) < N_DAYS else None

        checkpoints.append(
            {
                "t_day_index": t_idx + 1,
                "t_date": dates[t_idx],
                "visible_min_date": dates[0],
                "visible_max_date": dates[t_idx],
                "execution_date": exec_date,
                "visible_row_count": t_idx + 1,
                "masked_future_count": N_DAYS - (t_idx + 1),
                "raw_close_t": float(last_row["raw_close"]),
                "raw_volume_t": int(last_row["raw_volume"]),
                "adj_close_t": float(last_row["adj_close"]),
                "adj_volume_t": float(last_row["adj_volume"]),
                "adj_factor_t": float(last_row["adj_factor"]),
                "vol_adj_factor_t": float(last_row["vol_adj_factor"]),
                "rolling_zscore_t": _json_num(slice_ops["rolling_zscore"].iloc[-1]),
                "bsr_conc_t": _json_num(slice_ops["bsr_conc"].iloc[-1]),
                "passive_sell_exhaustion_t": _json_num(slice_ops["passive_sell_exhaustion"].iloc[-1]),
                "gate_blocked_t": bool(last_row["gate_blocked"]),
                "gate_block_reason_t": last_row["gate_block_reason"],
            }
        )

    return {
        "symbol": ticker,
        "ex_dividend_event": div_event,
        "corporate_actions": corp_actions,
        "boundary_days": {
            "ex_dividend_day": ex_idx + 1,
            "missing_fallback_day": miss_idx + 1,
            "missing_feed_type": str(cfg["missing_type"]),
            "volume_anomaly_day": spike_idx + 1,
        },
        "checkpoints": checkpoints,
    }


def _compute_dynamic_kpis(market: SyntheticMarketBundle) -> Dict[str, Any]:
    """Dynamically compute schema pass rate and PIT anti-lookahead verification status."""
    total_checks = 0
    passed_checks = 0
    anti_lookahead_ok = True

    for ticker in TICKERS:
        df_o = market.ohlcv[ticker]
        df_i = market.institutional[ticker]
        df_b = market.brokers[ticker]
        actions = market.corporate_actions[ticker]

        ohlc_ok = (
            (df_o["raw_low"] <= df_o["raw_open"])
            & (df_o["raw_low"] <= df_o["raw_close"])
            & (df_o["raw_open"] <= df_o["raw_high"])
            & (df_o["raw_close"] <= df_o["raw_high"])
            & (df_o["raw_volume"] >= 0)
        )
        t86_ok = (df_i["foreign_net"] + df_i["trust_net"] + df_i["dealer_net"]) == df_i["total_net"]
        brk_ok = (df_b["buy_lots"] - df_b["sell_lots"]) == df_b["net_lots"]

        total_checks += len(ohlc_ok) + len(t86_ok) + len(brk_ok)
        passed_checks += int(ohlc_ok.sum()) + int(t86_ok.sum()) + int(brk_ok.sum())

        pre_ex_idx = int(TICKER_CONFIGS[ticker]["ex_div_day"]) - 2
        perturbed_actions = [
            {**ev, "cash_dividend": float(ev["cash_dividend"]) + 25.0, "stock_dividend": float(ev["stock_dividend"]) + 5.0}
            for ev in actions
        ]
        pit_orig = apply_pit_backward_adjustment(df_o, actions, as_of_idx=pre_ex_idx)
        pit_pert = apply_pit_backward_adjustment(df_o, perturbed_actions, as_of_idx=pre_ex_idx)
        if not np.allclose(pit_orig["adj_close"].iloc[: pre_ex_idx + 1], pit_pert["adj_close"].iloc[: pre_ex_idx + 1]):
            anti_lookahead_ok = False
        if not np.allclose(pit_orig["adj_volume"].iloc[: pre_ex_idx + 1], pit_pert["adj_volume"].iloc[: pre_ex_idx + 1]):
            anti_lookahead_ok = False

    pass_rate = round((passed_checks / max(1, total_checks)) * 100.0, 4)
    return {
        "schema_pass_rate_pct": pass_rate,
        "total_records_checked": total_checks,
        "anomalies_intercepted": len(market.audit_logs),
        "fallback_recoveries": sum(1 for x in market.audit_logs if x["event_type"] == "UPSTREAM_MISSING_FEED"),
        "anti_lookahead_verified": anti_lookahead_ok,
        "synthetic_mode": True,
    }


def build_showcase_bundle(output_path: Path) -> Dict[str, Any]:
    market = generate_synthetic_market(seed=SEED)
    operator_series: Dict[str, Any] = {}
    pit_snapshots: Dict[str, Any] = {}

    for ticker in TICKERS:
        df_ohlcv = market.ohlcv[ticker]
        df_inst = market.institutional[ticker]
        df_brk = market.brokers[ticker]
        corp_actions = market.corporate_actions[ticker]
        div_event = next(d for d in market.dividends if d["symbol"] == ticker)

        operator_series[ticker] = _build_ticker_operator_series(ticker, df_ohlcv, df_inst, df_brk, corp_actions)
        pit_snapshots[ticker] = _build_ticker_pit_snapshots(
            ticker, market.dates, df_ohlcv, df_brk, corp_actions, div_event
        )

    bundle: Dict[str, Any] = {
        "metadata": {
            "bundle_version": "2.0.0",
            "mode": "SYNTHETIC_DETERMINISTIC",
            "seed": SEED,
            "tickers": TICKERS,
            "brokers": BROKERS,
            "trading_days": N_DAYS,
            "disclaimer": (
                "All market prices and broker flows shown are deterministically synthesized "
                "for architecture demonstration; no exchange data is redistributed."
            ),
        },
        "lineage_dag": _build_lineage_dag(market.audit_logs),
        "audit_telemetry": {
            "kpis": _compute_dynamic_kpis(market),
            "dividends_reconciled": market.dividends,
            "audit_logs": market.audit_logs,
        },
        "pit_snapshots": pit_snapshots,
        "operator_series": operator_series,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return bundle


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    out_file = root / "frontend" / "public" / "data" / "showcase_bundle.json"
    result = build_showcase_bundle(out_file)
    size_kb = out_file.stat().st_size / 1024.0
    print(
        f"[OK] Generated {out_file.name} ({size_kb:.1f} KB) | "
        f"tickers={result['metadata']['tickers']} | "
        f"anomalies={result['audit_telemetry']['kpis']['anomalies_intercepted']}"
    )
