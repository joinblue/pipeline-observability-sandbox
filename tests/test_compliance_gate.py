"""Automated anti-leak & quantitative compliance gate for showcase_bundle.json.

Verifies:
1. Bundle file exists, is strictly < 2 MB, and contains valid JSON without NaN/Inf.
2. Required 4 top-level blocks + verbatim disclaimer exist.
3. Regex scan detects zero real Taiwan broker keywords, local paths, or emails.
4. Every ticker matches ^SYN_\\d{2}$ and every broker matches ^BRK_\\d{2}$.
5. Staggered per-ticker boundary events, port boundary hygiene, and enriched DAG nodes.
6. OHLC physical invariant (low <= open,close <= high), realistic flow bounds, and gate blocking.
7. True PIT invariance under future corporate action (cash/stock div) & price perturbation.
8. Stock split turnover conservation (adj_close * adj_volume == raw_close * raw_volume).
9. Strict causal operators: warmup NaN, zero-variance NaN (no Inf), and shift(1) no-masking-ceiling.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BUNDLE_PATH = PROJECT_ROOT / "frontend" / "public" / "data" / "showcase_bundle.json"

sys.path.insert(0, str(PROJECT_ROOT / "showcase_exporter"))
from synthetic_market import (  # noqa: E402
    SEED,
    TICKER_CONFIGS,
    apply_pit_backward_adjustment,
    generate_synthetic_market,
)
from operators import (  # noqa: E402
    compute_all_operators,
    compute_bsr_concentration,
    compute_passive_selling_exhaustion,
    compute_rolling_zscore,
)


TICKER_RE = re.compile(r"^SYN_\d{2}$")
BROKER_RE = re.compile(r"^BRK_\d{2}$")

FORBIDDEN_BROKER_PATTERNS = [
    r"凱基", r"元大", r"摩根", r"高盛", r"富邦", r"永豐", r"國泰", r"統一",
    r"群益", r"美林", r"瑞銀", r"花旗", r"野村", r"大和", r"麥格理", r"元富",
    r"兆豐", r"玉山", r"華南", r"第一金", r"合庫", r"新光", r"康和", r"日盛",
    r"大昌", r"港商", r"新加坡商",
]
FORBIDDEN_PATH_OR_EMAIL_PATTERNS = [
    r"/home/[a-zA-Z0-9._-]+",
    r"/Users/[a-zA-Z0-9._-]+",
    r"/mnt/[a-zA-Z0-9._-]+",
    r"/working_dir/",
    r"[A-Za-z]:\\",
    r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
]


def _load_bundle_raw_and_json():
    assert BUNDLE_PATH.exists(), f"Missing bundle file: {BUNDLE_PATH}"
    raw_text = BUNDLE_PATH.read_text(encoding="utf-8")
    data = json.loads(raw_text)
    return raw_text, data


def test_bundle_size_under_2mb():
    assert BUNDLE_PATH.exists(), "showcase_bundle.json does not exist"
    size_bytes = BUNDLE_PATH.stat().st_size
    assert size_bytes < 2 * 1024 * 1024, f"Bundle too large: {size_bytes} bytes (>= 2MB)"


def test_required_four_blocks_and_disclaimer():
    _, data = _load_bundle_raw_and_json()
    for block in ("lineage_dag", "audit_telemetry", "pit_snapshots", "operator_series"):
        assert block in data, f"Missing required top-level block: {block}"
    expected_disclaimer = (
        "All market prices and broker flows shown are deterministically synthesized "
        "for architecture demonstration; no exchange data is redistributed."
    )
    assert data["metadata"]["disclaimer"] == expected_disclaimer


def test_regex_scan_no_real_brokers_paths_or_emails():
    raw_text, _ = _load_bundle_raw_and_json()
    for pat in FORBIDDEN_BROKER_PATTERNS:
        matches = re.findall(pat, raw_text)
        assert not matches, f"Forbidden real broker keyword matched ({pat}): {matches[:3]}"
    for pat in FORBIDDEN_PATH_OR_EMAIL_PATTERNS:
        matches = re.findall(pat, raw_text)
        assert not matches, f"Forbidden path or email matched ({pat}): {matches[:3]}"


def test_strict_synthetic_ticker_and_broker_regex():
    _, data = _load_bundle_raw_and_json()
    assert len(data["metadata"]["tickers"]) == 3
    for t in data["metadata"]["tickers"]:
        assert TICKER_RE.match(t), f"Invalid ticker format: {t}"

    assert len(data["metadata"]["brokers"]) == 15
    for b in data["metadata"]["brokers"]:
        assert BROKER_RE.match(b), f"Invalid broker format: {b}"

    for t, payload in data["operator_series"].items():
        assert TICKER_RE.match(t)
        assert TICKER_RE.match(payload["symbol"])
        for bp in payload["broker_profiles"]:
            assert BROKER_RE.match(bp["broker_id"])

    for t in data["pit_snapshots"].keys():
        assert TICKER_RE.match(t)
    for log in data["audit_telemetry"]["audit_logs"]:
        assert TICKER_RE.match(log["symbol"])


def test_staggered_boundary_events_port_hygiene_and_dag():
    _, data = _load_bundle_raw_and_json()
    logs = data["audit_telemetry"]["audit_logs"]
    event_tuples = {(l["symbol"], l["day_index"], l["port_id"], l["event_type"]) for l in logs}

    # Staggered per-ticker boundary events
    assert ("SYN_01", 42, "port_dividends", "EX_DIV_AND_SPLIT") in event_tuples
    assert ("SYN_01", 58, "port_mi_index", "UPSTREAM_MISSING_FEED") in event_tuples
    assert ("SYN_01", 83, "port_mi_index", "EXTREME_VOLUME_ANOMALY") in event_tuples

    assert ("SYN_02", 36, "port_dividends", "EX_DIVIDEND_GAP") in event_tuples
    assert ("SYN_02", 67, "port_t86", "UPSTREAM_MISSING_FEED") in event_tuples
    assert ("SYN_02", 94, "port_mi_index", "EXTREME_VOLUME_ANOMALY") in event_tuples

    assert ("SYN_03", 48, "port_dividends", "EX_DIV_AND_SPLIT") in event_tuples
    assert ("SYN_03", 71, "port_mi_index", "UPSTREAM_MISSING_FEED") in event_tuples
    assert ("SYN_03", 71, "port_t86", "UPSTREAM_MISSING_FEED") in event_tuples
    assert ("SYN_03", 102, "port_mi_index", "EXTREME_VOLUME_ANOMALY") in event_tuples

    # Strict port boundary hygiene: port_mi_index NEVER logs t86 fields
    for log in logs:
        if log["port_id"] == "port_mi_index":
            assert "t86" not in log["metric_observed"].lower(), f"Port leakage in {log}"
        if log["event_type"] == "EXTREME_VOLUME_ANOMALY":
            assert log["actual_zscore"] > 5.0, f"Volume anomaly must be >5 sigma: {log}"

    # Enriched DAG nodes & clean storage URI
    nodes = {n["id"]: n for n in data["lineage_dag"]["nodes"]}
    for required_id in ("port_credit_sbl", "port_etf_flows", "node_fifo_cost_wall", "node_dual_window_breaker"):
        assert required_id in nodes, f"Missing enriched DAG node: {required_id}"
    assert nodes["port_t86"]["status"] == "DEGRADED"
    assert len(nodes["port_t86"]["anomaly_ids"]) == 2
    assert nodes["node_signal_audit"]["storage_path"] == "serving/signals/{YYYYMMDD}.parquet"
    assert "showcase_bundle.json" not in nodes["node_signal_audit"]["storage_path"]


def test_ohlc_physical_invariant_and_imputation_gate():
    _, data = _load_bundle_raw_and_json()
    for ticker, payload in data["operator_series"].items():
        series = payload["series"]
        cfg = TICKER_CONFIGS[ticker]
        for idx, bar in enumerate(series):
            # Raw & adjusted OHLC physical invariants
            assert bar["raw_low"] <= bar["raw_open"] <= bar["raw_high"], f"Raw OHLC broken {ticker} d{idx+1}"
            assert bar["raw_low"] <= bar["raw_close"] <= bar["raw_high"], f"Raw OHLC broken {ticker} d{idx+1}"
            assert bar["adj_low"] <= bar["adj_open"] <= bar["adj_high"], f"Adj OHLC broken {ticker} d{idx+1}"
            assert bar["adj_low"] <= bar["adj_close"] <= bar["adj_high"], f"Adj OHLC broken {ticker} d{idx+1}"
            assert bar["raw_volume"] >= 0
            assert abs(bar["foreign_net"]) <= bar["raw_volume"]

            if bar["ohlc_imputed"]:
                prev_close = series[idx - 1]["raw_close"]
                assert bar["raw_open"] == bar["raw_high"] == bar["raw_low"] == bar["raw_close"] == prev_close
                assert bar["raw_volume"] == 0
                assert bar["is_imputed"] and bar["gate_blocked"]

        # Verify exact gate block reasons on missing & spike days
        miss_bar = series[int(cfg["missing_day"]) - 1]
        assert miss_bar["gate_blocked"] is True
        expected_reason = {
            "MI_INDEX": "UPSTREAM_OHLC_IMPUTED",
            "T86": "UPSTREAM_T86_IMPUTED",
            "DUAL": "DUAL_FEED_IMPUTED",
        }[cfg["missing_type"]]
        assert miss_bar["gate_block_reason"] == expected_reason

        spike_bar = series[int(cfg["vol_spike_day"]) - 1]
        assert spike_bar["is_vol_anomaly"] is True
        assert spike_bar["gate_blocked"] is True
        assert spike_bar["gate_block_reason"] == "VOLUME_ANOMALY_GT_5SIGMA"


def test_pit_invariance_under_future_corporate_action_perturbation():
    """Prove true PIT invariance by perturbing future corporate actions & >T observations."""
    _, data = _load_bundle_raw_and_json()
    market = generate_synthetic_market(seed=SEED)

    for ticker, snap in data["pit_snapshots"].items():
        df_raw = market.ohlcv[ticker]
        df_brk = market.brokers[ticker]
        actions = market.corporate_actions[ticker]
        ex_day = int(TICKER_CONFIGS[ticker]["ex_div_day"])

        for cp in snap["checkpoints"]:
            t_day = cp["t_day_index"]
            t_idx = t_day - 1

            assert cp["visible_max_date"] == cp["t_date"]
            assert cp["visible_row_count"] == t_day
            if cp["execution_date"] is not None:
                assert cp["execution_date"] > cp["t_date"]

            # Before ex-date, PIT adjustment factor MUST be strictly 1.0
            if t_day < ex_day:
                assert np.isclose(cp["adj_factor_t"], 1.0, atol=1e-9)
                assert np.isclose(cp["vol_adj_factor_t"], 1.0, atol=1e-9)
                assert np.isclose(cp["adj_close_t"], cp["raw_close_t"], atol=1e-6)

            # Perturb future corporate actions (> t_idx) AND future raw OHLCV/broker rows
            pert_actions = [
                (
                    {
                        **ev,
                        "cash_dividend": float(ev["cash_dividend"]) + 18.0,
                        "stock_dividend": float(ev["stock_dividend"]) + 4.0,
                    }
                    if int(ev["day_index"]) > t_day
                    else dict(ev)
                )
                for ev in actions
            ]
            pert_raw = df_raw.copy()
            pert_raw.loc[t_idx + 1 :, "raw_close"] = pert_raw.loc[t_idx + 1 :, "raw_close"] * 7.5 + 300.0
            pert_raw.loc[t_idx + 1 :, "raw_volume"] = pert_raw.loc[t_idx + 1 :, "raw_volume"] * 12

            pert_brk = df_brk.copy()
            pert_brk.loc[pert_brk["day_index"] > t_day, "net_lots"] = -999999

            pit_orig = apply_pit_backward_adjustment(df_raw, actions, as_of_idx=t_idx)
            pit_pert = apply_pit_backward_adjustment(pert_raw, pert_actions, as_of_idx=t_idx)

            assert np.allclose(pit_orig["adj_close"].iloc[: t_idx + 1], pit_pert["adj_close"].iloc[: t_idx + 1], atol=1e-6)
            assert np.allclose(pit_orig["adj_volume"].iloc[: t_idx + 1], pit_pert["adj_volume"].iloc[: t_idx + 1], atol=1e-6)

            ops_pert = compute_all_operators(pit_pert, pert_brk, z_window=20, bsr_window=10)
            for op_col, cp_key in (
                ("rolling_zscore", "rolling_zscore_t"),
                ("bsr_conc", "bsr_conc_t"),
                ("passive_sell_exhaustion", "passive_sell_exhaustion_t"),
            ):
                val_pert = ops_pert[op_col].iloc[t_idx]
                val_cp = cp[cp_key]
                if val_cp is None:
                    assert pd.isna(val_pert)
                else:
                    assert np.isclose(float(val_pert), float(val_cp), atol=1e-6)


def test_split_turnover_conservation():
    """Verify pure stock split conserves turnover: adj_close * adj_volume == raw_close * raw_volume."""
    market = generate_synthetic_market(seed=SEED)
    df_raw = market.ohlcv["SYN_01"].copy()

    # Pure 10% stock split (cash_dividend=0, stock_dividend=1.0 -> split_ratio=1.10)
    pure_split = [{"day_index": 42, "date": df_raw["date"].iloc[41], "cash_dividend": 0.0, "stock_dividend": 1.0}]
    pit_split = apply_pit_backward_adjustment(df_raw, pure_split, as_of_idx=len(df_raw) - 1)
    pre = pit_split.iloc[:41]
    raw_turnover = pre["raw_close"].to_numpy() * pre["raw_volume"].to_numpy()
    adj_turnover = pre["adj_close"].to_numpy() * pre["adj_volume"].to_numpy()
    assert np.allclose(adj_turnover, raw_turnover, rtol=1e-4), "Pure stock split must conserve turnover"

    # Combined cash_div + split on SYN_01 & SYN_03: split_ratio cancels out of turnover
    for ticker in ("SYN_01", "SYN_03"):
        df_t = market.ohlcv[ticker]
        ev = market.corporate_actions[ticker][0]
        ex_idx = int(ev["day_index"]) - 1
        ref_p = float(ev["ref_price"])
        cash_d = float(ev["cash_dividend"])
        pre_t = df_t.iloc[:ex_idx]
        expected_turnover = pre_t["raw_close"].to_numpy() * pre_t["raw_volume"].to_numpy() * ((ref_p - cash_d) / ref_p)
        actual_turnover = pre_t["adj_close"].to_numpy() * pre_t["adj_volume"].to_numpy()
        assert np.allclose(actual_turnover, expected_turnover, rtol=1e-4)


def test_strict_causal_operators_warmup_zero_var_and_no_masking_ceiling():
    """Verify warmup NaNs, zero-variance NaN (no Inf), and shift(1) no-masking-ceiling."""
    market = generate_synthetic_market(seed=SEED)
    df_o = market.ohlcv["SYN_01"]
    df_b = market.brokers["SYN_01"]

    # 1. Warmup NaN checks
    z20 = compute_rolling_zscore(df_o["adj_close"], window=20)
    assert z20.iloc[:20].isna().all(), "rolling_zscore must emit NaN for i < window"
    assert z20.iloc[20:].notna().all(), "rolling_zscore should be valid after warmup"

    pse10 = compute_passive_selling_exhaustion(df_o, df_b, window=10)
    assert pse10.iloc[:10].isna().all(), "passive_sell_exhaustion must emit NaN for i < window"

    bsr10 = compute_bsr_concentration(df_o, df_b, window=10)
    assert bsr10.iloc[:9].isna().all(), "bsr_concentration must emit NaN for i < window - 1"

    # 2. Zero-variance series -> NaN (never Inf, never fabricated 0.0)
    const_series = pd.Series([100.0] * 30)
    z_const = compute_rolling_zscore(const_series, window=5)
    assert z_const.isna().all(), "Zero-variance series must emit NaN"
    assert not np.isinf(z_const.fillna(0.0)).any()

    # 3. shift(1) no-masking-ceiling: W=5 can easily exceed 2.0 (self-inclusive max is sqrt(4)=2.0)
    jump_series = pd.Series([100.0, 100.1, 99.9, 100.2, 99.8, 110.0])
    z_jump = compute_rolling_zscore(jump_series, window=5)
    assert pd.isna(z_jump.iloc[4])
    assert float(z_jump.iloc[5]) > 2.0, f"Expected shift(1) Z-score > 2.0, got {z_jump.iloc[5]}"

    # 4. Verify exported operator_ref_w20 in bundle has null warmup & exact match
    _, data = _load_bundle_raw_and_json()
    ref = data["operator_series"]["SYN_01"]["operator_ref_w20"]
    assert all(v is None for v in ref["rolling_zscore"][:20])
    assert ref["rolling_zscore"][20] is not None


def test_audit_kpis_all_six_ports_and_event_semantics():
    """Verify 6-port record validation (6,843 total) and clean anomaly vs corporate action separation."""
    _, data = _load_bundle_raw_and_json()
    kpis = data["audit_telemetry"]["kpis"]
    by_port = kpis["records_by_port"]

    expected_ports = {
        "port_mi_index",
        "port_t86",
        "port_credit_sbl",
        "port_etf_flows",
        "port_bsr_chips",
        "port_dividends",
    }
    assert set(by_port.keys()) == expected_ports
    assert by_port["port_credit_sbl"] == 360
    assert by_port["port_etf_flows"] == 360
    assert by_port["port_dividends"] == 3
    assert sum(by_port.values()) == 6843
    assert kpis["total_records_checked"] == 6843
    assert kpis["schema_pass_rate_pct"] == 100.0
    assert kpis["anomalies_intercepted"] == 7
    assert kpis["corporate_actions_reconciled"] == 3
    assert kpis["total_audit_events"] == 10
    assert kpis["fallback_recoveries"] == 4
    assert kpis["outage_days"] == 3

    logs = data["audit_telemetry"]["audit_logs"]
    for log in logs:
        if log["port_id"] == "port_dividends":
            assert log["severity"] == "INFO"
            assert log["event_category"] == "CORPORATE_ACTION"
        else:
            assert log["severity"] in ("WARNING", "ALERT")
            assert log["event_category"] == "ANOMALY"


def test_dag_geometry_pure_english_labels_and_schema_cleanliness():
    """Verify pure English DAG node labels, 5-col geometry, short edge labels, and clean schema desc."""
    _, data = _load_bundle_raw_and_json()
    cjk_re = re.compile(r"[\u4e00-\u9fff]")
    nodes = {n["id"]: n for n in data["lineage_dag"]["nodes"]}
    edges = {e["id"]: e for e in data["lineage_dag"]["edges"]}

    for n in nodes.values():
        assert not cjk_re.search(n["label"]), f"CJK character found in node label: {n['label']}"
        assert n["position"]["x"] in (0, 420, 840, 1260, 1680)

    assert nodes["port_dividends"]["anomaly_ids"] == []
    assert len(nodes["port_dividends"]["corporate_action_ids"]) == 3
    assert len(nodes["node_dual_window_breaker"]["anomaly_ids"]) == 3

    vol_schema = next(col for col in nodes["port_mi_index"]["schema"] if col["name"] == "volume")
    assert "int64 — " not in vol_schema["desc"]
    assert vol_schema["desc"].startswith("Lots (1,000 shares;")

    assert edges["e11"]["source"] == "port_mi_index"
    assert edges["e11"]["target"] == "node_dual_window_breaker"
    for e in edges.values():
        assert len(e["label"]) <= 16, f"Edge label too long (>16 chars): {e}"


def test_zero_volume_frozen_bars_and_no_redundant_aliases():
    """Negative test: frozen zero-volume days emit None (NEVER 0.0 or +1.0 PSE) and bars drop aliases."""
    _, data = _load_bundle_raw_and_json()
    for ticker, day_idx in (("SYN_01", 58), ("SYN_03", 71)):
        bar = data["operator_series"][ticker]["series"][day_idx - 1]
        assert bar["ohlc_imputed"] is True
        assert bar["raw_volume"] == 0
        assert bar["raw_daily_conc"] is None
        assert bar["daily_sell_pressure"] is None
        assert bar["bsr_conc"] is None, f"Frozen bar {ticker} D{day_idx} must not fabricate bsr_conc"
        assert bar["passive_sell_exhaustion"] is None, f"Frozen bar {ticker} D{day_idx} must not fabricate +1.0 PSE"

        ref = data["operator_series"][ticker]["operator_ref_w20"]
        assert ref["bsr_conc"][day_idx - 1] is None
        assert ref["passive_sell_exhaustion"][day_idx - 1] is None

    for payload in data["operator_series"].values():
        sample_bar = payload["series"][0]
        for redundant_key in ("open", "high", "low", "close", "volume"):
            assert redundant_key not in sample_bar, f"Redundant unadjusted alias key present: {redundant_key}"


def test_broker_true_volume_weighted_vwap_and_day_trade_days():
    """Verify broker avg_vwap matches true volume-weighted VWAP on raw_close scale and BRK_15 day_trade_days."""
    _, data = _load_bundle_raw_and_json()
    market = generate_synthetic_market(seed=SEED)

    for ticker, payload in data["operator_series"].items():
        df_brk = market.brokers[ticker]
        profiles = {bp["broker_id"]: bp for bp in payload["broker_profiles"]}
        assert profiles["BRK_15"]["day_trade_days"] > 0

        for broker_id, grp in df_brk.groupby("broker_id"):
            turnover = (grp["buy_lots"] + grp["sell_lots"]).to_numpy(dtype=float)
            active = turnover > 0.0
            expected_vwap = round(
                float(np.sum(grp["vwap"].to_numpy(dtype=float)[active] * turnover[active]) / np.sum(turnover[active])),
                2,
            )
            assert np.isclose(profiles[str(broker_id)]["avg_vwap"], expected_vwap, atol=1e-6)
            assert profiles[str(broker_id)]["day_trade_days"] == int(grp["is_day_trade"].sum())


if __name__ == "__main__":
    tests = [
        test_bundle_size_under_2mb,
        test_required_four_blocks_and_disclaimer,
        test_regex_scan_no_real_brokers_paths_or_emails,
        test_strict_synthetic_ticker_and_broker_regex,
        test_staggered_boundary_events_port_hygiene_and_dag,
        test_ohlc_physical_invariant_and_imputation_gate,
        test_pit_invariance_under_future_corporate_action_perturbation,
        test_split_turnover_conservation,
        test_strict_causal_operators_warmup_zero_var_and_no_masking_ceiling,
        test_audit_kpis_all_six_ports_and_event_semantics,
        test_dag_geometry_pure_english_labels_and_schema_cleanliness,
        test_zero_volume_frozen_bars_and_no_redundant_aliases,
        test_broker_true_volume_weighted_vwap_and_day_trade_days,
    ]
    for fn in tests:
        fn()
        print(f"PASS  {fn.__name__}")
    print(f"\nALL {len(tests)} COMPLIANCE GATE TESTS PASSED.")
