"""Automated anti-leak compliance gate for showcase_bundle.json (pytest-compatible).

Verifies:
1. Bundle file exists and is strictly < 2 MB.
2. Required 4 top-level blocks + verbatim disclaimer exist.
3. Regex scan detects zero real Taiwan broker keywords, zero local absolute paths,
   and zero personal email addresses.
4. Every ticker strictly matches ^SYN_\\d{2}$ and every broker matches ^BRK_\\d{2}$.
5. All 3 injected engineering boundary events (Day 40, Day 65, Day 88) are logged.
6. Point-in-Time (PIT) snapshots have mathematically verified ZERO lookahead leakage:
   perturbing all observations > T does not change any operator output at day T.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BUNDLE_PATH = PROJECT_ROOT / "frontend" / "public" / "data" / "showcase_bundle.json"

sys.path.insert(0, str(PROJECT_ROOT / "showcase_exporter"))
from synthetic_market import SEED, generate_synthetic_market  # noqa: E402
from operators import compute_all_operators  # noqa: E402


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

    # Metadata lists
    assert len(data["metadata"]["tickers"]) == 3
    for t in data["metadata"]["tickers"]:
        assert TICKER_RE.match(t), f"Invalid ticker format: {t}"

    assert len(data["metadata"]["brokers"]) == 15
    for b in data["metadata"]["brokers"]:
        assert BROKER_RE.match(b), f"Invalid broker format: {b}"

    # Operator series keys and broker profiles
    for t, payload in data["operator_series"].items():
        assert TICKER_RE.match(t), f"Invalid operator_series key: {t}"
        assert TICKER_RE.match(payload["symbol"]), f"Invalid symbol field: {payload['symbol']}"
        for bp in payload["broker_profiles"]:
            assert BROKER_RE.match(bp["broker_id"]), f"Invalid broker_id: {bp['broker_id']}"

    # PIT snapshots & audit logs
    for t in data["pit_snapshots"].keys():
        assert TICKER_RE.match(t), f"Invalid pit_snapshots key: {t}"
    for log in data["audit_telemetry"]["audit_logs"]:
        assert TICKER_RE.match(log["symbol"]), f"Invalid audit log symbol: {log['symbol']}"


def test_injected_boundary_events_present():
    _, data = _load_bundle_raw_and_json()
    logs = data["audit_telemetry"]["audit_logs"]
    event_pairs = {(l["symbol"], l["day_index"], l["event_type"]) for l in logs}
    for ticker in ("SYN_01", "SYN_02", "SYN_03"):
        assert (ticker, 40, "EX_DIVIDEND_GAP") in event_pairs
        assert (ticker, 65, "UPSTREAM_MISSING_FEED") in event_pairs
        assert (ticker, 88, "EXTREME_VOLUME_ANOMALY") in event_pairs


def test_pit_snapshots_anti_lookahead_verification():
    """Prove T-day operators depend strictly on <= T observations by perturbing > T."""
    _, data = _load_bundle_raw_and_json()
    market = generate_synthetic_market(seed=SEED)

    for ticker, snap in data["pit_snapshots"].items():
        df_ohlcv = market.ohlcv[ticker]
        df_brk = market.brokers[ticker]

        for cp in snap["checkpoints"]:
            t_day = cp["t_day_index"]
            t_idx = t_day - 1

            # 1. Temporal boundary contract
            assert cp["visible_max_date"] == cp["t_date"]
            assert cp["visible_row_count"] == t_day
            if cp["execution_date"] is not None:
                assert cp["execution_date"] > cp["t_date"], "T+1 execution must be strictly after T"

            # 2. Perturb all future (> T) prices and broker flows aggressively
            perturbed_ohlcv = df_ohlcv.copy()
            perturbed_ohlcv.loc[t_idx + 1 :, "adj_close"] = perturbed_ohlcv.loc[t_idx + 1 :, "adj_close"] * 9.75 + 500.0
            perturbed_ohlcv.loc[t_idx + 1 :, "volume"] = perturbed_ohlcv.loc[t_idx + 1 :, "volume"] * 15

            perturbed_brk = df_brk.copy()
            perturbed_brk.loc[perturbed_brk["day_index"] > t_day, "net_lots"] = -999999

            # Recompute operators on perturbed full series and inspect day T
            ops_perturbed = compute_all_operators(perturbed_ohlcv, perturbed_brk, z_window=20, bsr_window=10)

            assert np.isclose(
                float(ops_perturbed["rolling_zscore"].iloc[t_idx]),
                float(cp["rolling_zscore_t"]),
                atol=1e-6,
            ), f"Lookahead detected in rolling_zscore for {ticker} day {t_day}"

            assert np.isclose(
                float(ops_perturbed["bsr_conc"].iloc[t_idx]),
                float(cp["bsr_conc_t"]),
                atol=1e-6,
            ), f"Lookahead detected in bsr_conc for {ticker} day {t_day}"

            assert np.isclose(
                float(ops_perturbed["passive_sell_exhaustion"].iloc[t_idx]),
                float(cp["passive_sell_exhaustion_t"]),
                atol=1e-6,
            ), f"Lookahead detected in passive_sell_exhaustion for {ticker} day {t_day}"


if __name__ == "__main__":
    tests = [
        test_bundle_size_under_2mb,
        test_required_four_blocks_and_disclaimer,
        test_regex_scan_no_real_brokers_paths_or_emails,
        test_strict_synthetic_ticker_and_broker_regex,
        test_injected_boundary_events_present,
        test_pit_snapshots_anti_lookahead_verification,
    ]
    for fn in tests:
        fn()
        print(f"PASS  {fn.__name__}")
    print(f"\nALL {len(tests)} COMPLIANCE GATE TESTS PASSED.")
