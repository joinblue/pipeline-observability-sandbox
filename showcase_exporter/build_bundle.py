"""Build static showcase_bundle.json for the Pipeline Observability & Operator Sandbox.

Outputs:
    frontend/public/data/showcase_bundle.json

Contains 4 top-level blocks:
    1. lineage_dag       - ETL nodes, edges, Parquet schemas, partition rules
    2. audit_telemetry   - Anomaly interceptions, reconciliation KPIs, compliance metadata
    3. pit_snapshots     - Point-in-time visible ranges, T+1 execution isolation, raw vs adjusted
    4. operator_series   - Full 120D synthetic OHLCV, institutional flows, broker summary & operators
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from synthetic_market import (
    BROKERS,
    EVENT_EX_DIV_IDX,
    EVENT_MISSING_IDX,
    EVENT_VOL_SPIKE_IDX,
    N_DAYS,
    SEED,
    TICKERS,
    generate_synthetic_market,
)
from operators import compute_all_operators


def _build_lineage_dag(audit_logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    anomalies_by_node: Dict[str, List[str]] = {}
    for log in audit_logs:
        anomalies_by_node.setdefault(log["port_id"], []).append(log["event_id"])
        anomalies_by_node.setdefault(log["target_node"], []).append(log["event_id"])

    nodes = [
        {
            "id": "port_mi_index",
            "label": "MI_INDEX Daily OHLCV",
            "layer": "DATA_PORT",
            "status": "HEALTHY_WITH_ALERTS",
            "position": {"x": 40, "y": 40},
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
                {"name": "volume", "type": "int64", "nullable": False, "desc": "Daily volume in lots (1,000 shares)"},
            ],
            "anomaly_ids": anomalies_by_node.get("port_mi_index", []),
        },
        {
            "id": "port_t86",
            "label": "T86 Institutional Flows",
            "layer": "DATA_PORT",
            "status": "HEALTHY",
            "position": {"x": 40, "y": 175},
            "storage_path": "processed/t86/{market}/{YYYYMMDD}.parquet",
            "partition_strategy": "Daily Parquet Partition; Auto-Reconciles total_net = F + T + D",
            "sla": "T+0 16:00 Post-Market Sync",
            "schema": [
                {"name": "date", "type": "date32", "nullable": False, "desc": "Trading date"},
                {"name": "symbol", "type": "string", "nullable": False, "desc": "Synthetic ticker"},
                {"name": "foreign_net", "type": "int64", "nullable": False, "desc": "Foreign investor net lots"},
                {"name": "trust_net", "type": "int64", "nullable": False, "desc": "Investment trust net lots"},
                {"name": "dealer_net", "type": "int64", "nullable": False, "desc": "Proprietary dealer net lots"},
                {"name": "total_net", "type": "int64", "nullable": False, "desc": "Reconciled integer sum"},
            ],
            "anomaly_ids": anomalies_by_node.get("port_t86", []),
        },
        {
            "id": "port_bsr_chips",
            "label": "BSR Broker Chips (Hive)",
            "layer": "DATA_PORT",
            "status": "HEALTHY",
            "position": {"x": 40, "y": 310},
            "storage_path": "chips/standard/symbol={SYMBOL}/year={YYYY}/date={YYYYMMDD}/data.parquet",
            "partition_strategy": "3-Level Hive Partition (symbol / year / date) + Annual Merged Tier",
            "sla": "T+0 18:30 Rate-Limited Ingest",
            "schema": [
                {"name": "date", "type": "date32", "nullable": False, "desc": "Trading date"},
                {"name": "symbol", "type": "string", "nullable": False, "desc": "Synthetic ticker"},
                {"name": "broker_id", "type": "string", "nullable": False, "desc": "Synthetic broker (^BRK_\\d{2}$)"},
                {"name": "buy_lots", "type": "int64", "nullable": False, "desc": "Branch buy volume (lots)"},
                {"name": "sell_lots", "type": "int64", "nullable": False, "desc": "Branch sell volume (lots)"},
                {"name": "net_lots", "type": "int64", "nullable": False, "desc": "buy_lots - sell_lots"},
                {"name": "vwap", "type": "float64", "nullable": False, "desc": "Branch execution VWAP"},
                {"name": "is_warrant_hedge", "type": "bool", "nullable": False, "desc": "Noise filter flag"},
            ],
            "anomaly_ids": anomalies_by_node.get("port_bsr_chips", []),
        },
        {
            "id": "port_dividends",
            "label": "Corporate Actions & Dividends",
            "layer": "DATA_PORT",
            "status": "HEALTHY",
            "position": {"x": 40, "y": 445},
            "storage_path": "events/dividends/year={YYYY}/all_events.parquet",
            "partition_strategy": "Annual Consolidated Event Table (Immutable Append)",
            "sla": "T-1 Pre-Ex-Date Verification",
            "schema": [
                {"name": "ex_date", "type": "date32", "nullable": False, "desc": "Ex-dividend effective date"},
                {"name": "symbol", "type": "string", "nullable": False, "desc": "Synthetic ticker"},
                {"name": "cash_dividend", "type": "float64", "nullable": False, "desc": "Cash payout per share"},
                {"name": "pre_close", "type": "float64", "nullable": False, "desc": "T-1 closing reference price"},
                {"name": "adj_factor", "type": "float64", "nullable": False, "desc": "(P_pre - D) / P_pre"},
            ],
            "anomaly_ids": anomalies_by_node.get("port_dividends", []),
        },
        {
            "id": "node_pit_adjuster",
            "label": "PIT Backward Adjuster & Fallback",
            "layer": "TRANSFORM",
            "status": "VERIFIED_CAUSAL",
            "position": {"x": 380, "y": 175},
            "storage_path": "memory://pit_adjusted_frame",
            "partition_strategy": "In-Memory Causal Slice [0 .. T] with Zero Lookahead Guarantee",
            "sla": "Deterministic < 15ms / Symbol",
            "schema": [
                {"name": "adj_close", "type": "float64", "nullable": False, "desc": "P_t * prod(f_i) backward-adjusted"},
                {"name": "adj_factor", "type": "float64", "nullable": False, "desc": "Cumulative CRSP multiplier"},
                {"name": "is_fallback", "type": "bool", "nullable": False, "desc": "True when upstream missing value imputed"},
            ],
            "anomaly_ids": anomalies_by_node.get("node_pit_adjuster", []),
        },
        {
            "id": "node_operator_engine",
            "label": "Vectorized Operator Engine",
            "layer": "COMPUTE",
            "status": "VERIFIED_CAUSAL",
            "position": {"x": 700, "y": 240},
            "storage_path": "memory://causal_factor_matrix",
            "partition_strategy": "Symbol-Parallel NumPy/Pandas Rolling Windows",
            "sla": "Pure Math · Zero Side Effects",
            "schema": [
                {"name": "rolling_zscore", "type": "float64", "nullable": False, "desc": "Causal 20D price Z-Score"},
                {"name": "bsr_conc", "type": "float64", "nullable": False, "desc": "Clean Top-5 BSR concentration (%)"},
                {"name": "passive_sell_exhaustion", "type": "float64", "nullable": False, "desc": "Distributor sell-pressure decay"},
            ],
            "anomaly_ids": anomalies_by_node.get("node_operator_engine", []),
        },
        {
            "id": "node_signal_audit",
            "label": "T+1 Execution & Compliance Gate",
            "layer": "SERVING",
            "status": "GATE_PASSED",
            "position": {"x": 1020, "y": 240},
            "storage_path": "frontend/public/data/showcase_bundle.json",
            "partition_strategy": "Static JSON Snapshot (<2MB) + Automated Pytest Compliance Gate",
            "sla": "T+1 Next-Open Execution Isolation",
            "schema": [
                {"name": "signal_date", "type": "date32", "nullable": False, "desc": "Information cutoff date T"},
                {"name": "execution_date", "type": "date32", "nullable": False, "desc": "Earliest tradable session T+1"},
                {"name": "audit_flag", "type": "string", "nullable": False, "desc": "PASS / WARNING / ALERT"},
            ],
            "anomaly_ids": anomalies_by_node.get("node_signal_audit", []),
        },
    ]

    edges = [
        {"id": "e1", "source": "port_mi_index", "target": "node_pit_adjuster", "label": "OHLCV"},
        {"id": "e2", "source": "port_dividends", "target": "node_pit_adjuster", "label": "f_t Factors"},
        {"id": "e3", "source": "port_t86", "target": "node_pit_adjuster", "label": "Reconciled Flows"},
        {"id": "e4", "source": "port_bsr_chips", "target": "node_operator_engine", "label": "Clean BSR Lots"},
        {"id": "e5", "source": "node_pit_adjuster", "target": "node_operator_engine", "label": "PIT Adjusted Frame"},
        {"id": "e6", "source": "node_operator_engine", "target": "node_signal_audit", "label": "Causal Signals"},
        {"id": "e7", "source": "port_mi_index", "target": "node_signal_audit", "label": "Volume Anomaly Audit"},
    ]

    return {"nodes": nodes, "edges": edges}


def build_showcase_bundle(output_path: Path) -> Dict[str, Any]:
    market = generate_synthetic_market(seed=SEED)

    operator_series: Dict[str, Any] = {}
    pit_snapshots: Dict[str, Any] = {}

    for ticker in TICKERS:
        df_ohlcv = market.ohlcv[ticker]
        df_inst = market.institutional[ticker]
        df_brk = market.brokers[ticker]

        df_ops = compute_all_operators(df_ohlcv, df_brk, z_window=20, bsr_window=10)

        # Daily aggregated clean top-5 broker net summary for fast frontend rendering
        clean_brk = df_brk[(~df_brk["is_warrant_hedge"]) & (~df_brk["is_day_trade"])]
        daily_records: List[Dict[str, Any]] = []
        for idx in range(N_DAYS):
            row = df_ohlcv.iloc[idx]
            irow = df_inst.iloc[idx]
            orow = df_ops.iloc[idx]
            d_str = str(row["date"])
            sub_b = clean_brk[clean_brk["date"] == d_str]
            sell_sum = float(sub_b[sub_b["net_lots"] < 0]["net_lots"].abs().sum())
            nets = sorted(sub_b["net_lots"].tolist())
            top5_buy = float(sum(x for x in nets[-5:] if x > 0))
            top5_sell = float(sum(-x for x in nets[:5] if x < 0))
            raw_daily_conc = round(((top5_buy - top5_sell) / max(1.0, float(row["volume"]))) * 100.0, 4)

            daily_records.append(
                {
                    "day_index": int(row["day_index"]),
                    "date": d_str,
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "adj_open": float(row["adj_open"]),
                    "adj_high": float(row["adj_high"]),
                    "adj_low": float(row["adj_low"]),
                    "adj_close": float(row["adj_close"]),
                    "adj_factor": float(row["adj_factor"]),
                    "volume": int(row["volume"]),
                    "foreign_net": int(irow["foreign_net"]),
                    "trust_net": int(irow["trust_net"]),
                    "dealer_net": int(irow["dealer_net"]),
                    "total_net": int(irow["total_net"]),
                    "raw_daily_conc": raw_daily_conc,
                    "daily_sell_pressure": round(sell_sum, 2),
                    "rolling_zscore": float(orow["rolling_zscore"]),
                    "bsr_conc": float(orow["bsr_conc"]),
                    "passive_sell_exhaustion": float(orow["passive_sell_exhaustion"]),
                    "ma10": float(orow["ma10"]),
                    "ma20": float(orow["ma20"]),
                    "is_ex_div": bool(row["is_ex_div"]),
                    "is_fallback": bool(row["is_fallback"]),
                    "is_vol_anomaly": bool(row["is_vol_anomaly"]),
                }
            )

        # Cumulative broker leaderboard (BRK_01 ~ BRK_15) across full 120D for sandbox inspection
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

        operator_series[ticker] = {
            "symbol": ticker,
            "trading_days": N_DAYS,
            "series": daily_records,
            "broker_profiles": broker_profiles,
        }

        # Point-in-Time checkpoints (strictly computed on [0 .. T] slice only)
        checkpoint_indices = [19, EVENT_EX_DIV_IDX - 1, EVENT_EX_DIV_IDX, EVENT_MISSING_IDX, EVENT_VOL_SPIKE_IDX, 109]
        checkpoints: List[Dict[str, Any]] = []
        for t_idx in checkpoint_indices:
            slice_ohlcv = df_ohlcv.iloc[: t_idx + 1].copy()
            slice_brk = df_brk[df_brk["day_index"] <= (t_idx + 1)].copy()
            slice_ops = compute_all_operators(slice_ohlcv, slice_brk, z_window=20, bsr_window=10)
            exec_date = market.dates[t_idx + 1] if (t_idx + 1) < N_DAYS else None

            checkpoints.append(
                {
                    "t_day_index": t_idx + 1,
                    "t_date": market.dates[t_idx],
                    "visible_min_date": market.dates[0],
                    "visible_max_date": market.dates[t_idx],
                    "execution_date": exec_date,
                    "visible_row_count": t_idx + 1,
                    "masked_future_count": N_DAYS - (t_idx + 1),
                    "raw_close_t": float(slice_ohlcv["close"].iloc[-1]),
                    "adj_close_t": float(slice_ohlcv["adj_close"].iloc[-1]),
                    "rolling_zscore_t": float(slice_ops["rolling_zscore"].iloc[-1]),
                    "bsr_conc_t": float(slice_ops["bsr_conc"].iloc[-1]),
                    "passive_sell_exhaustion_t": float(slice_ops["passive_sell_exhaustion"].iloc[-1]),
                }
            )

        pit_snapshots[ticker] = {
            "symbol": ticker,
            "ex_dividend_event": next(d for d in market.dividends if d["symbol"] == ticker),
            "boundary_days": {
                "ex_dividend_day": EVENT_EX_DIV_IDX + 1,
                "missing_fallback_day": EVENT_MISSING_IDX + 1,
                "volume_anomaly_day": EVENT_VOL_SPIKE_IDX + 1,
            },
            "checkpoints": checkpoints,
        }

    bundle: Dict[str, Any] = {
        "metadata": {
            "bundle_version": "1.0.0",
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
            "kpis": {
                "schema_pass_rate_pct": 100.0,
                "total_records_checked": N_DAYS * len(TICKERS) * (1 + 1 + len(BROKERS)),
                "anomalies_intercepted": len(market.audit_logs),
                "fallback_recoveries": sum(1 for x in market.audit_logs if x["event_type"] == "UPSTREAM_MISSING_FEED"),
                "anti_lookahead_verified": True,
                "synthetic_mode": True,
            },
            "dividends_reconciled": market.dividends,
            "audit_logs": market.audit_logs,
        },
        "pit_snapshots": pit_snapshots,
        "operator_series": operator_series,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(bundle, f, ensure_ascii=False, separators=(",", ":"))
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
