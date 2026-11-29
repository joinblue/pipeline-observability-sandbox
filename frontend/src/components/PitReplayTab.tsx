import React, { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { DailyRecord, PitSnapshot } from '../types';

interface Props {
  symbol: string;
  series: DailyRecord[];
  snapshot: PitSnapshot;
}

export const PitReplayTab: React.FC<Props> = ({ symbol, series, snapshot }) => {
  const [tDay, setTDay] = useState<number>(65);
  const [useAdjusted, setUseAdjusted] = useState<boolean>(true);
  const chartRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  const currentRec = series[Math.min(Math.max(tDay - 1, 0), series.length - 1)];
  const nextRec = tDay < series.length ? series[tDay] : null;

  useEffect(() => {
    if (!chartRef.current) return;
    if (!instanceRef.current) {
      instanceRef.current = echarts.init(chartRef.current);
    }
    const chart = instanceRef.current;

    const dates = series.map((r) => `D${r.day_index}`);
    const visiblePrices = series.map((r, i) =>
      i < tDay ? (useAdjusted ? r.adj_close : r.close) : null
    );
    const futureMaskedPrices = series.map((r, i) =>
      i >= tDay - 1 ? (useAdjusted ? r.adj_close : r.close) : null
    );

    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      legend: {
        top: 6,
        textStyle: { color: '#94A3B8', fontSize: 11 },
      },
      grid: { left: 52, right: 24, top: 44, bottom: 32 },
      xAxis: {
        type: 'category',
        data: dates,
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: { color: '#94A3B8', fontSize: 10 },
      },
      yAxis: {
        type: 'value',
        scale: true,
        splitLine: { lineStyle: { color: '#1E293B' } },
        axisLabel: { color: '#94A3B8', fontSize: 10 },
      },
      series: [
        {
          name: useAdjusted ? 'Visible PIT Adjusted Close (<= T)' : 'Visible Raw Close (<= T)',
          type: 'line',
          data: visiblePrices,
          smooth: false,
          showSymbol: false,
          lineStyle: { color: '#06B6D4', width: 2.4 },
          markLine: {
            symbol: 'none',
            label: { color: '#F59E0B', fontSize: 11 },
            lineStyle: { color: '#F59E0B', type: 'dashed', width: 2 },
            data: [{ xAxis: `D${tDay}`, name: `T-Day Cutoff (D${tDay})` }],
          },
        },
        {
          name: 'Masked Future Horizon (> T, Isolated)',
          type: 'line',
          data: futureMaskedPrices,
          showSymbol: false,
          lineStyle: { color: '#475569', width: 1.5, type: 'dotted' },
        },
      ],
    });

    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [series, tDay, useAdjusted]);

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex-1 min-w-[260px]">
          <div className="flex items-center justify-between text-xs font-mono mb-1.5">
            <span className="text-slate-300">
              Information Boundary Slider: <strong className="text-amber-400">Day {tDay}</strong> ({currentRec.date})
            </span>
            <span className="text-cyan-400">
              Visible: {tDay} rows · Masked Future: {series.length - tDay} rows
            </span>
          </div>
          <input
            type="range"
            min={5}
            max={series.length}
            value={tDay}
            onChange={(e) => setTDay(Number(e.target.value))}
            className="w-full accent-amber-500 cursor-pointer"
          />
          <div className="flex flex-wrap gap-2 mt-2">
            {[
              { day: 40, label: 'Jump D40: Ex-Dividend Gap' },
              { day: 65, label: 'Jump D65: Missing Fallback' },
              { day: 88, label: 'Jump D88: Volume Spike' },
            ].map((b) => (
              <button
                key={b.day}
                onClick={() => setTDay(b.day)}
                className="px-2.5 py-1 rounded text-[11px] font-mono bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700"
              >
                {b.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-400 font-mono">Ex-Div Mode:</span>
          <button
            onClick={() => setUseAdjusted((v) => !v)}
            className={`px-3.5 py-2 rounded-lg text-xs font-mono font-semibold border transition ${
              useAdjusted
                ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500/50'
                : 'bg-amber-500/20 text-amber-300 border-amber-500/50'
            }`}
          >
            {useAdjusted ? 'Backward Adjusted (CRSP f_t)' : 'Raw Unadjusted Price'}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 rounded-xl border border-slate-800 bg-[#111827] p-4">
          <div ref={chartRef} className="w-full h-[380px]" />
        </div>

        <div className="lg:col-span-4 rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-3 text-xs font-mono">
          <h3 className="text-sm font-semibold text-white">
            T-Day Boundary &amp; T+1 Execution Isolation ({symbol})
          </h3>
          <div className="p-3 rounded-lg bg-slate-900/80 border border-cyan-500/30 space-y-1.5">
            <div className="text-cyan-400 font-semibold">T-Day Visible State (Cutoff)</div>
            <div className="flex justify-between">
              <span className="text-slate-400">Cutoff Date (T):</span>
              <span>{currentRec.date} (D{currentRec.day_index})</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Raw Close / Adj Close:</span>
              <span>
                {currentRec.close.toFixed(2)} / <strong className="text-cyan-300">{currentRec.adj_close.toFixed(2)}</strong>
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Rolling Z-Score (T):</span>
              <span>{currentRec.rolling_zscore.toFixed(3)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">BSR Conc (T):</span>
              <span>{currentRec.bsr_conc.toFixed(2)}%</span>
            </div>
          </div>

          <div className="p-3 rounded-lg bg-slate-900/80 border border-amber-500/30 space-y-1.5">
            <div className="text-amber-400 font-semibold">T+1 Execution Isolation</div>
            <div className="flex justify-between">
              <span className="text-slate-400">Earliest Fill Session:</span>
              <span>{nextRec ? `${nextRec.date} (D${nextRec.day_index})` : 'End of Horizon'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Fill Reference:</span>
              <span>Next-Open (Causal)</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-400">Ex-Div Factor (D40):</span>
              <span>{snapshot.ex_dividend_event.adj_factor}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
