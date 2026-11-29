# Pipeline Observability & Operator Sandbox

Pure-static, GitHub Pages-ready quantitative ETL pipeline observability & causal operator sandbox built on 100% deterministic synthetic data (`seed=42`).

## Compliance Guarantee
- Zero real TWSE/TPEx historical prices, zero real tickers, zero real broker branch names, zero private Parquet reads.
- Automated anti-leak compliance gate (`tests/test_compliance_gate.py`) enforces size `< 2MB`, regex hygiene, `^SYN_\d{2}$` / `^BRK_\d{2}$` naming, and Point-in-Time (PIT) zero-lookahead invariance.

## Quickstart (Local Verification & Preview)

```bash
# Phase 1: Regenerate deterministic synthetic bundle (seed=42)
python3 showcase_exporter/build_bundle.py

# Phase 2: Run automated compliance gate
pytest -v tests/test_compliance_gate.py
# (or without pytest: python3 tests/test_compliance_gate.py)

# Phase 3: Build & preview React + Vite + Tailwind + ECharts + React Flow frontend
cd frontend
npm install
npm run build
npm run preview
```
