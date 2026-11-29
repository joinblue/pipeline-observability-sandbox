import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { CorporateAction, DailyRecord, PitSnapshot } from '../types';
import {
  computePitAdjustedSeries,
  computePreExPvSummary,
  computeRollingZScore,
  computeSnappedYBounds,
  getEdgeSafeLabelAlign,
} from '../utils/scratch_operators';

interface Props {
  symbol: string;
  series: DailyRecord[];
  corporateActions: CorporateAction[];
  snapshot: PitSnapshot;
}

export const PitReplayTab: React.FC<Props> = ({
  symbol,
  series,
  corporateActions,
  snapshot,
}) => {
  const [tDay, setTDay] = useState<number>(snapshot.boundary_days.ex_dividend_day);
  const [useAdjusted, setUseAdjusted] = useState<boolean>(true);
  const chartRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    setTDay(snapshot.boundary_days.ex_dividend_day);
  }, [symbol, snapshot.boundary_days.ex_dividend_day]);

  const visiblePit = useMemo(
    () => computePitAdjustedSeries(series, corporateActions, tDay),
    [series, corporateActions, tDay]
  );

  const pitZScores = useMemo(
    () =>
      computeRollingZScore(
        visiblePit.map((r) => r.adj_close),
        20
      ),
    [visiblePit]
  );

  const currentPit = visiblePit[visiblePit.length - 1];
  const currentRef = series[Math.min(Math.max(tDay - 1, 0), series.length - 1)];
  const nextRec = tDay < series.length ? series[tDay] : null;
  const pitZAtT = pitZScores[pitZScores.length - 1] ?? null;

  const exEvent = snapshot.ex_dividend_event;
  const isExEventRevealed = tDay >= exEvent.day_index;
  const preExBar = useMemo(
    () => (isExEventRevealed ? visiblePit.find((r) => r.day_index === exEvent.day_index - 1) : null),
    [isExEventRevealed, visiblePit, exEvent.day_index]
  );

  useEffect(() => {
    if (!chartRef.current || visiblePit.length === 0) return;
    if (!instanceRef.current) {
      instanceRef.current = echarts.init(chartRef.current);
    }
    const chart = instanceRef.current;

    const dates = series.map((r) => `D${r.day_index}`);
    const visibleValues: (number | null)[] = series.map((r, idx) => {
      if (idx >= visiblePit.length) return null;
      const bar = visiblePit[idx];
      return useAdjusted ? bar.adj_close : bar.raw_close;
    });

    // Strict Zero-Lookahead Y-axis bounds derived ONLY from visible 1..tDay bars, snapped to clean integers
    const { yMin, yMax } = computeSnappedYBounds(visibleValues);
    const gateBlockedPoints = visiblePit
      .filter((r) => r.gate_blocked)
      .map((r) => ({
        value: [r.day_index - 1, useAdjusted ? r.adj_close : r.raw_close],
        reason: r.gate_block_reason ?? 'GATE_BLOCKED',
      }));

    const labelBase = { backgroundColor: '#161412', padding: [3, 6], borderRadius: 4, fontSize: 10 };
    const markLineData: Array<Record<string, unknown>> = [
      {
        xAxis: `D${tDay}`,
        name: 'T Cutoff',
        lineStyle: { color: '#f3c878', type: 'dashed', width: 2 },
        label: { ...labelBase, position: 'insideEndTop', align: getEdgeSafeLabelAlign(tDay), formatter: `T Post-Market Cutoff (D${tDay})`, color: '#f3c878' },
      },
    ];

    if (nextRec) {
      markLineData.push({
        xAxis: `D${nextRec.day_index}`,
        name: 'T+1 Open',
        lineStyle: { color: '#68b5b0', type: 'dotted', width: 1.8 },
        label: { ...labelBase, position: 'insideStartBottom', align: getEdgeSafeLabelAlign(nextRec.day_index), formatter: `T+1 Earliest Legal Execution (D${nextRec.day_index} Next Open)`, color: '#68b5b0' },
      });
    }

    const markAreaData = tDay < series.length
      ? [[
          {
            name: 'MASKED FUTURE HORIZON (> T · ZERO LOOKAHEAD)',
            xAxis: `D${tDay + 1}`,
            itemStyle: { color: 'rgba(22, 20, 18, 0.72)' },
            label: { color: '#b5a998', fontSize: 11, fontFamily: 'JetBrains Mono, monospace', position: 'insideTop', distance: 14 },
          },
          { xAxis: `D${series.length}` },
        ]]
      : [];

    chart.setOption(
      {
        backgroundColor: 'transparent',
        tooltip: {
          trigger: 'axis',
          backgroundColor: '#161412',
          borderColor: '#463f35',
          textStyle: { color: '#f2eadf', fontSize: 11, fontFamily: 'JetBrains Mono, monospace' },
        },
        legend: {
          top: 4,
          textStyle: { color: '#b5a998', fontSize: 11 },
        },
        grid: { left: 56, right: 24, top: 44, bottom: 32 },
        xAxis: {
          type: 'category',
          data: dates,
          axisLine: { lineStyle: { color: '#463f35' } },
          axisLabel: { color: '#b5a998', fontSize: 10 },
        },
        yAxis: {
          type: 'value',
          min: yMin,
          max: yMax,
          splitLine: { lineStyle: { color: '#3a352d', type: 'dashed' } },
          axisLabel: { color: '#b5a998', fontSize: 10 },
        },
        series: [
          {
            name: useAdjusted ? 'PIT Backward-Adjusted Close (<= T)' : 'Raw Unadjusted Close (<= T)',
            type: 'line',
            data: visibleValues,
            smooth: false,
            showSymbol: false,
            lineStyle: { color: useAdjusted ? '#68b5b0' : '#d99f4e', width: 2.4 },
            areaStyle: {
              color: useAdjusted ? 'rgba(104, 181, 176, 0.08)' : 'rgba(217, 159, 78, 0.08)',
            },
            markLine: { symbol: 'none', data: markLineData },
            markArea: { silent: true, data: markAreaData },
          },
          {
            name: 'Gate-Blocked Day (<= T)',
            type: 'scatter',
            data: gateBlockedPoints,
            symbol: 'diamond',
            symbolSize: 8,
            itemStyle: { color: '#d9534f', borderColor: '#161412', borderWidth: 1 },
          },
        ],
      },
      true
    );

    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [series, visiblePit, tDay, useAdjusted, nextRec]);

  if (!currentPit || !currentRef) return null;

  const zDrift =
    pitZAtT !== null && currentRef.rolling_zscore !== null
      ? Math.abs(pitZAtT - currentRef.rolling_zscore)
      : null;

  const jumpButtons = [
    { day: Math.max(5, snapshot.boundary_days.ex_dividend_day - 1), label: `D${snapshot.boundary_days.ex_dividend_day - 1}: Pre-Ex (No Lookahead)` },
    { day: snapshot.boundary_days.ex_dividend_day, label: `D${snapshot.boundary_days.ex_dividend_day}: Ex-Div/Split` },
    { day: snapshot.boundary_days.missing_fallback_day, label: `D${snapshot.boundary_days.missing_fallback_day}: ${snapshot.boundary_days.missing_feed_type} Fallback` },
    { day: snapshot.boundary_days.volume_anomaly_day, label: `D${snapshot.boundary_days.volume_anomaly_day}: >5σ Vol Spike` },
  ];

  return (
    <div className="space-y-4">
      <div className="rounded-xl netark-section-card p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex-1 min-w-[260px]">
          <div className="flex items-center justify-between text-xs font-mono mb-1.5">
            <span className="text-parchment-muted">
              Information Boundary Slider: <strong className="text-gold-bright">Day {tDay}</strong> ({currentPit.date})
            </span>
            <span className="text-patina-bright">
              Visible: {tDay} bars · Masked Future: {series.length - tDay} bars
            </span>
          </div>
          <input
            type="range"
            min={5}
            max={series.length}
            value={tDay}
            onChange={(e) => setTDay(Number(e.target.value))}
            className="w-full accent-gold-warm cursor-pointer"
          />
          <div className="flex flex-wrap gap-2 mt-2">
            {jumpButtons.map((b) => (
              <button
                key={b.label}
                onClick={() => setTDay(b.day)}
                className={`px-2.5 py-1 rounded text-[11px] font-mono border transition ${
                  tDay === b.day
                    ? 'netark-tab-active'
                    : 'bg-rock-card hover:bg-rock-hover text-gold-bright border-rock-border'
                }`}
              >
                {b.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-xs text-parchment-muted font-mono">Price Mode:</span>
          <button
            onClick={() => setUseAdjusted((v) => !v)}
            className={`px-3.5 py-2 rounded-lg text-xs font-mono font-semibold border transition ${
              useAdjusted
                ? 'bg-patina/20 text-patina-bright border-patina-bright/50'
                : 'bg-gold-warm/20 text-gold-bright border-gold-warm/50'
            }`}
          >
            {useAdjusted ? 'PIT Backward Adjusted' : 'Raw Unadjusted Price'}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 rounded-xl netark-section-card p-4">
          <div ref={chartRef} className="w-full h-[400px]" />
        </div>

        <div className="lg:col-span-4 rounded-xl netark-section-card p-4 space-y-3 text-xs font-mono">
          <h3 className="text-sm font-serif font-semibold text-parchment">
            PIT Boundary &amp; T+1 Isolation ({symbol})
          </h3>

          <div className="p-3 rounded-lg bg-rock-card border border-rock-border space-y-1.5">
            <div className="text-gold-bright font-semibold">T Post-Market Cutoff State</div>
            <div className="flex justify-between">
              <span className="text-parchment-muted">Cutoff Date (T):</span>
              <span>{currentPit.date} (D{currentPit.day_index})</span>
            </div>
            <div className="flex justify-between">
              <span className="text-parchment-muted">Raw / PIT Adj Close:</span>
              <span>
                {currentPit.raw_close.toFixed(2)} /{' '}
                <strong className="text-patina-bright">{currentPit.adj_close.toFixed(2)}</strong>
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-parchment-muted">PIT Z-Score (W=20):</span>
              <span className="text-parchment">
                {pitZAtT !== null ? pitZAtT.toFixed(4) : 'WARMUP (null)'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-parchment-muted">
                {tDay < exEvent.day_index ? 'Scale Invariance:' : 'PIT ↔ Ref Parity:'}
              </span>
              <span className="text-verified">
                {zDrift !== null ? `Δ=${zDrift.toExponential(1)}` : '—'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-parchment-muted">Execution Gate (T):</span>
              <span className={currentPit.gate_blocked ? 'text-danger-red font-semibold' : 'text-verified'}>
                {currentPit.gate_blocked ? currentPit.gate_block_reason ?? 'BLOCKED' : 'CLEAR'}
              </span>
            </div>
          </div>

          <div className="p-3 rounded-lg bg-rock-card border border-rock-border space-y-1.5">
            <div className="text-patina-bright font-semibold">T+1 Earliest Legal Execution</div>
            <div className="flex justify-between">
              <span className="text-parchment-muted">Next Session Fill:</span>
              <span>{nextRec ? `${nextRec.date} (D${nextRec.day_index})` : 'End of Horizon'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-parchment-muted">Execution Rule:</span>
              <span>T+1 Next Open (Causal)</span>
            </div>
          </div>

          <div className="p-3 rounded-lg bg-rock-code border border-rock-border space-y-1.5">
            <div className="text-warn-gold font-semibold">
              Corporate Action &amp; Share-Split Volume Adjustment
            </div>
            {!isExEventRevealed ? (
              <div className="text-parchment-muted">
                [CONCEALED — FUTURE EVENT &gt; T] No corporate actions revealed up to D{tDay}. Historical
                adj_factor locked at <strong className="text-verified">1.000000</strong>.
              </div>
            ) : (
              <>
                <div className="flex justify-between gap-2">
                  <span className="text-parchment-muted">Ex-Date (D{exEvent.day_index}):</span>
                  <span className="text-right">
                    Cash {exEvent.cash_dividend.toFixed(2)} · Stock{' '}
                    {exEvent.stock_dividend > 0
                      ? `${exEvent.stock_dividend.toFixed(2)} NTD (+${Math.round((exEvent.split_ratio - 1) * 100)}% split)`
                      : '0.00 (no split)'}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-parchment-muted">Price / Vol Factor:</span>
                  <span className="text-gold-bright">
                    {exEvent.price_adj_factor.toFixed(6)} / {exEvent.vol_adj_factor.toFixed(2)}x
                  </span>
                </div>
                {preExBar && (() => {
                  const { rawPV, adjPV, deltaPct } = computePreExPvSummary(preExBar);
                  return (
                    <div className="pt-1 border-t border-rock-border/70 space-y-0.5">
                      <div className="flex justify-between gap-2">
                        <span className="text-parchment-muted">D{preExBar.day_index} P×V (Raw → Adj):</span>
                        <span className="text-patina-bright">
                          {rawPV.toLocaleString()} → {adjPV.toLocaleString()}
                        </span>
                      </div>
                      <div className="text-[10px] text-parchment-muted text-right">
                        ({deltaPct}% cash div yield; {exEvent.split_ratio.toFixed(2)}x split conserved)
                      </div>
                    </div>
                  );
                })()}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
