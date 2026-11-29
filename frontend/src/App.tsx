import React, { useEffect, useState } from 'react';
import { DagTopologyTab } from './components/DagTopologyTab';
import { PitReplayTab } from './components/PitReplayTab';
import { OperatorSandboxTab } from './components/OperatorSandboxTab';
import { ShowcaseBundle } from './types';

type TabId = 'dag' | 'pit' | 'sandbox';

const TABS: Array<{ id: TabId; label: string }> = [
  { id: 'dag', label: 'Tab 1 · ETL & Data Ports' },
  { id: 'pit', label: 'Tab 2 · Point-in-Time Audit' },
  { id: 'sandbox', label: 'Tab 3 · Operator Sandbox' },
];

export default function App() {
  const [bundle, setBundle] = useState<ShowcaseBundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>('dag');
  const [symbol, setSymbol] = useState<string>('SYN_01');

  useEffect(() => {
    fetch('./data/showcase_bundle.json')
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data: ShowcaseBundle) => setBundle(data))
      .catch((err) => setError(String(err)));
  }, []);

  if (error) {
    return (
      <div className="min-h-screen bg-rock-dark text-danger-red flex items-center justify-center font-mono text-sm">
        Failed to load showcase_bundle.json: {error}
      </div>
    );
  }

  if (!bundle) {
    return (
      <div className="min-h-screen bg-rock-dark text-gold-bright flex items-center justify-center font-mono text-sm">
        Loading NEXUS Pipeline Observability Telemetry...
      </div>
    );
  }

  const kpis = bundle.audit_telemetry.kpis;
  const activeSeries = bundle.operator_series[symbol];
  const activePit = bundle.pit_snapshots[symbol];

  return (
    <div className="min-h-screen text-parchment flex flex-col">
      {/* Fixed Top Pipeline Health KPI Bar */}
      <header className="sticky top-0 z-30 netark-topbar backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-2.5 w-2.5 rounded-full bg-gold-bright shadow-[0_0_12px_rgba(243,200,120,0.75)]" />
            <div>
              <h1 className="text-base font-serif font-semibold tracking-wide text-parchment">
                Pipeline Observability &amp; Operator Sandbox
              </h1>
              <p className="text-[11px] font-mono text-parchment-muted">
                NEXUS Deterministic Quant ETL Architecture · Bundle v{bundle.metadata.bundle_version} · Seed{' '}
                {bundle.metadata.seed}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
            <span className="px-2.5 py-1 rounded-md bg-verified/15 text-verified border border-verified/40">
              Schema Pass: {kpis.schema_pass_rate_pct.toFixed(1)}% ({kpis.total_records_checked.toLocaleString()} ·{' '}
              {Object.keys(kpis.records_by_port ?? {}).length} Ports)
            </span>
            <span className="px-2.5 py-1 rounded-md bg-warn-gold/15 text-gold-bright border border-gold-warm/45">
              Anomalies: {kpis.anomalies_intercepted} · Corp Actions: {kpis.corporate_actions_reconciled}
            </span>
            <span className="px-2.5 py-1 rounded-md bg-rock-card text-parchment border border-rock-border">
              Fallback: {kpis.fallback_recoveries} ({kpis.outage_days} Outage Days)
            </span>
            <span className="px-2.5 py-1 rounded-md bg-patina/20 text-patina-bright border border-patina-bright/40">
              Anti-Lookahead: {kpis.anti_lookahead_verified ? 'VERIFIED' : 'PENDING'}
            </span>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-5 space-y-5">
        {/* Tabs + Ticker Selector */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rock-border pb-3">
          <nav className="flex flex-wrap gap-2">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setActiveTab(t.id)}
                className={`px-3.5 py-2 rounded-lg text-xs font-mono transition border ${
                  activeTab === t.id
                    ? 'netark-tab-active font-semibold'
                    : 'bg-rock-panel text-parchment-muted border-rock-border hover:bg-rock-hover hover:text-parchment'
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2 font-mono text-xs">
            <span className="text-parchment-muted">Synthetic Ticker:</span>
            {bundle.metadata.tickers.map((t) => (
              <button
                key={t}
                onClick={() => setSymbol(t)}
                className={`px-2.5 py-1 rounded border transition ${
                  symbol === t
                    ? 'bg-patina/25 text-patina-bright border-patina-bright/60 font-semibold'
                    : 'bg-rock-panel text-parchment-muted border-rock-border hover:bg-rock-hover hover:text-parchment'
                }`}
              >
                {t}
              </button>
            ))}
          </div>
        </div>

        {activeTab === 'dag' && (
          <DagTopologyTab
            nodes={bundle.lineage_dag.nodes}
            edges={bundle.lineage_dag.edges}
            auditLogs={bundle.audit_telemetry.audit_logs}
            recordsByPort={kpis.records_by_port}
          />
        )}
        {activeTab === 'pit' && activeSeries && activePit && (
          <PitReplayTab
            symbol={symbol}
            series={activeSeries.series}
            corporateActions={activeSeries.corporate_actions}
            snapshot={activePit}
          />
        )}
        {activeTab === 'sandbox' && activeSeries && (
          <OperatorSandboxTab
            symbol={symbol}
            series={activeSeries.series}
            brokers={activeSeries.broker_profiles}
            operatorRef={activeSeries.operator_ref_w20}
          />
        )}
      </main>

      <footer className="border-t border-rock-border bg-rock-code py-3 px-4 text-center text-[11px] font-mono text-parchment-muted">
        {bundle.metadata.disclaimer}
      </footer>
    </div>
  );
}
