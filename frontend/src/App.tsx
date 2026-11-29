import React, { useEffect, useState } from 'react';
import { DagTopologyTab } from './components/DagTopologyTab';
import { PitReplayTab } from './components/PitReplayTab';
import { OperatorSandboxTab } from './components/OperatorSandboxTab';
import { ShowcaseBundle } from './types';

type TabId = 'dag' | 'pit' | 'sandbox';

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
      <div className="min-h-screen bg-[#0B0F17] text-rose-400 flex items-center justify-center font-mono text-sm">
        Failed to load showcase_bundle.json: {error}
      </div>
    );
  }

  if (!bundle) {
    return (
      <div className="min-h-screen bg-[#0B0F17] text-cyan-400 flex items-center justify-center font-mono text-sm">
        Loading Pipeline Observability Telemetry...
      </div>
    );
  }

  const kpis = bundle.audit_telemetry.kpis;
  const activeSeries = bundle.operator_series[symbol];
  const activePit = bundle.pit_snapshots[symbol];

  return (
    <div className="min-h-screen bg-[#0B0F17] text-slate-100 flex flex-col">
      {/* Fixed Top Pipeline Health KPI Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-800 bg-[#0B0F17]/95 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="h-2.5 w-2.5 rounded-full bg-amber-400 shadow-[0_0_10px_#F59E0B]" />
            <div>
              <h1 className="text-sm font-semibold tracking-wide text-white">
                Pipeline Observability &amp; Operator Sandbox
              </h1>
              <p className="text-[11px] font-mono text-slate-400">
                Deterministic Quant ETL Architecture Showcase · Seed {bundle.metadata.seed}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
            <span className="px-2.5 py-1 rounded-md bg-emerald-500/15 text-emerald-300 border border-emerald-500/40">
              Schema Pass Rate: {kpis.schema_pass_rate_pct.toFixed(1)}%
            </span>
            <span className="px-2.5 py-1 rounded-md bg-amber-500/15 text-amber-300 border border-amber-500/40">
              SYNTHETIC MODE · SEED={bundle.metadata.seed}
            </span>
            <span className="px-2.5 py-1 rounded-md bg-cyan-500/15 text-cyan-300 border border-cyan-500/40">
              Anti-Lookahead: {kpis.anti_lookahead_verified ? 'VERIFIED' : 'PENDING'}
            </span>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-5 space-y-5">
        {/* Tabs + Ticker Selector */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
          <nav className="flex flex-wrap gap-2">
            {[
              { id: 'dag' as TabId, label: 'Tab 1 · ETL & Data Ports' },
              { id: 'pit' as TabId, label: 'Tab 2 · Point-in-Time Audit' },
              { id: 'sandbox' as TabId, label: 'Tab 3 · Operator Sandbox' },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setActiveTab(t.id)}
                className={`px-3.5 py-2 rounded-lg text-xs font-mono transition border ${
                  activeTab === t.id
                    ? 'bg-amber-500/15 text-amber-300 border-amber-500/50'
                    : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-slate-200'
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2 font-mono text-xs">
            <span className="text-slate-400">Synthetic Ticker:</span>
            {bundle.metadata.tickers.map((t) => (
              <button
                key={t}
                onClick={() => setSymbol(t)}
                className={`px-2.5 py-1 rounded border ${
                  symbol === t
                    ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/50'
                    : 'bg-slate-900 text-slate-400 border-slate-800'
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
          />
        )}
        {activeTab === 'pit' && (
          <PitReplayTab symbol={symbol} series={activeSeries.series} snapshot={activePit} />
        )}
        {activeTab === 'sandbox' && (
          <OperatorSandboxTab
            symbol={symbol}
            series={activeSeries.series}
            brokers={activeSeries.broker_profiles}
          />
        )}
      </main>

      <footer className="border-t border-slate-800 bg-[#080C12] py-3 px-4 text-center text-[11px] font-mono text-slate-400">
        {bundle.metadata.disclaimer}
      </footer>
    </div>
  );
}
