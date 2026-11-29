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
    from .scratch_dag_spec import DAG_EDGES, DAG_NODE_TEMPLATES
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
    from scratch_dag_spec import DAG_EDGES, DAG_NODE_TEMPLATES  # type: ignore[no-redef]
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


def _json_num(val: Any) -> Optional[float]:
    """Convert scalar to finite float or None (JSON null); never emit NaN/Inf."""
    if val is None or pd.isna(val):
        return None
    fval = float(val)
    return fval if math.isfinite(fval) else None


def _build_lineage_dag(audit_logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    anomalies_by_node: Dict[str, List[str]] = {}
    corp_actions_by_node: Dict[str, List[str]] = {}
    for log in audit_logs:
        target_map = corp_actions_by_node if log.get("event_category") == "CORPORATE_ACTION" else anomalies_by_node
        target_map.setdefault(log["port_id"], []).append(log["event_id"])
        target_map.setdefault(log["target_node"], []).append(log["event_id"])

    nodes = []
    for tpl in DAG_NODE_TEMPLATES:
        node = dict(tpl)
        node["anomaly_ids"] = anomalies_by_node.get(node["id"], [])
        node["corporate_action_ids"] = corp_actions_by_node.get(node["id"], [])
        if node["id"] == "port_t86":
            node["status"] = "DEGRADED" if node["anomaly_ids"] else "HEALTHY"
        nodes.append(node)
    return {"nodes": nodes, "edges": list(DAG_EDGES)}


def _build_daily_record(
    row: pd.Series,
    irow: pd.Series,
    orow: pd.Series,
    sub_b: pd.DataFrame,
) -> Dict[str, Any]:
    """Assemble one daily bar record combining raw/adjusted OHLCV, flows, operators, and gate flags."""
    raw_vol = int(row["raw_volume"])
    is_frozen = raw_vol <= 0 or bool(row["ohlc_imputed"]) or sub_b.empty
    if is_frozen:
        raw_daily_conc: Optional[float] = None
        daily_sell_pressure: Optional[float] = None
    else:
        sell_sum = float(sub_b[sub_b["net_lots"] < 0]["net_lots"].abs().sum())
        nets = sorted(sub_b["net_lots"].tolist())
        top5_buy = float(sum(x for x in nets[-5:] if x > 0))
        top5_sell = float(sum(-x for x in nets[:5] if x < 0))
        raw_daily_conc = round(((top5_buy - top5_sell) / raw_vol) * 100.0, 6)
        daily_sell_pressure = round(sell_sum, 2)

    return {
        "day_index": int(row["day_index"]),
        "date": str(row["date"]),
        "raw_open": float(row["raw_open"]),
        "raw_high": float(row["raw_high"]),
        "raw_low": float(row["raw_low"]),
        "raw_close": float(row["raw_close"]),
        "raw_volume": raw_vol,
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
        "daily_sell_pressure": daily_sell_pressure,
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


def _build_broker_profiles(df_brk: pd.DataFrame) -> List[Dict[str, Any]]:
    """Aggregate broker profiles with true volume-weighted VWAP over active trading days."""
    profiles: List[Dict[str, Any]] = []
    for broker_id, grp in df_brk.groupby("broker_id", sort=False):
        total_buy = int(grp["buy_lots"].sum())
        total_sell = int(grp["sell_lots"].sum())
        net_lots = int(grp["net_lots"].sum())
        turnover_lots = (grp["buy_lots"] + grp["sell_lots"]).to_numpy(dtype=float)
        active_mask = turnover_lots > 0.0
        if np.any(active_mask):
            vwap_arr = grp["vwap"].to_numpy(dtype=float)[active_mask]
            w_arr = turnover_lots[active_mask]
            weighted_vwap = float(np.sum(vwap_arr * w_arr) / np.sum(w_arr))
        else:
            weighted_vwap = float(grp["vwap"].mean())
        profiles.append(
            {
                "broker_id": str(broker_id),
                "total_buy": total_buy,
                "total_sell": total_sell,
                "net_lots": net_lots,
                "avg_vwap": round(weighted_vwap, 2),
                "is_warrant_hedge": bool(grp["is_warrant_hedge"].max()),
                "day_trade_days": int(grp["is_day_trade"].sum()),
            }
        )
    profiles.sort(key=lambda x: x["net_lots"], reverse=True)
    return profiles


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
        "broker_profiles": _build_broker_profiles(df_brk),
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


def _validate_ticker_ports_and_pit(
    ticker: str,
    market: SyntheticMarketBundle,
    records_by_port: Dict[str, int],
) -> tuple[int, bool]:
    """Validate 5 daily ports + PIT invariance for one ticker; return (passed_count, pit_ok)."""
    df_o = market.ohlcv[ticker]
    df_i = market.institutional[ticker]
    df_c = market.credit_sbl[ticker]
    df_e = market.etf_flows[ticker]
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
    credit_ok = (df_c["margin_balance"] >= 0) & (df_c["short_balance"] >= 0) & (df_c["sbl_short_balance"] >= 0)
    etf_ok = (df_e["etf_weight_pct"] >= 0.0) & (df_e["etf_weight_pct"] <= 100.0) & df_e["passive_flow_lots"].notna()
    brk_ok = (
        ((df_b["buy_lots"] - df_b["sell_lots"]) == df_b["net_lots"])
        & (df_b["buy_lots"] >= 0)
        & (df_b["sell_lots"] >= 0)
    )

    records_by_port["port_mi_index"] += len(ohlc_ok)
    records_by_port["port_t86"] += len(t86_ok)
    records_by_port["port_credit_sbl"] += len(credit_ok)
    records_by_port["port_etf_flows"] += len(etf_ok)
    records_by_port["port_bsr_chips"] += len(brk_ok)
    passed = int(ohlc_ok.sum()) + int(t86_ok.sum()) + int(credit_ok.sum()) + int(etf_ok.sum()) + int(brk_ok.sum())

    pre_ex_idx = int(TICKER_CONFIGS[ticker]["ex_div_day"]) - 2
    perturbed_actions = [
        {**ev, "cash_dividend": float(ev["cash_dividend"]) + 25.0, "stock_dividend": float(ev["stock_dividend"]) + 5.0}
        for ev in actions
    ]
    pit_orig = apply_pit_backward_adjustment(df_o, actions, as_of_idx=pre_ex_idx)
    pit_pert = apply_pit_backward_adjustment(df_o, perturbed_actions, as_of_idx=pre_ex_idx)
    pit_ok = bool(
        np.allclose(pit_orig["adj_close"].iloc[: pre_ex_idx + 1], pit_pert["adj_close"].iloc[: pre_ex_idx + 1])
        and np.allclose(pit_orig["adj_volume"].iloc[: pre_ex_idx + 1], pit_pert["adj_volume"].iloc[: pre_ex_idx + 1])
    )
    return passed, pit_ok


def _compute_dynamic_kpis(market: SyntheticMarketBundle) -> Dict[str, Any]:
    """Dynamically compute schema pass rate across all 6 ports and PIT anti-lookahead status."""
    records_by_port: Dict[str, int] = {
        "port_mi_index": 0,
        "port_t86": 0,
        "port_credit_sbl": 0,
        "port_etf_flows": 0,
        "port_bsr_chips": 0,
        "port_dividends": 0,
    }
    passed_checks = 0
    anti_lookahead_ok = True

    for ticker in TICKERS:
        t_passed, t_pit_ok = _validate_ticker_ports_and_pit(ticker, market, records_by_port)
        passed_checks += t_passed
        if not t_pit_ok:
            anti_lookahead_ok = False

    for div in market.dividends:
        records_by_port["port_dividends"] += 1
        div_ok = (
            float(div["cash_dividend"]) >= 0.0
            and float(div["stock_dividend"]) >= 0.0
            and float(div["split_ratio"]) > 0.0
            and float(div["ref_price"]) > 0.0
            and float(div["price_adj_factor"]) > 0.0
            and float(div["vol_adj_factor"]) > 0.0
        )
        if div_ok:
            passed_checks += 1

    total_checks = sum(records_by_port.values())
    pass_rate = round((passed_checks / max(1, total_checks)) * 100.0, 4)
    anomalies_count = sum(1 for x in market.audit_logs if x["severity"] in ("WARNING", "ALERT"))
    corp_actions_count = sum(1 for x in market.audit_logs if x["severity"] == "INFO")
    missing_logs = [x for x in market.audit_logs if x["event_type"] == "UPSTREAM_MISSING_FEED"]
    outage_days = len({(x["symbol"], x["day_index"]) for x in missing_logs})

    return {
        "schema_pass_rate_pct": pass_rate,
        "total_records_checked": total_checks,
        "records_by_port": records_by_port,
        "anomalies_intercepted": anomalies_count,
        "corporate_actions_reconciled": corp_actions_count,
        "total_audit_events": len(market.audit_logs),
        "fallback_recoveries": len(missing_logs),
        "outage_days": outage_days,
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
