import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { BrokerProfile, DailyRecord } from '../types';

interface Props {
  symbol: string;
  series: DailyRecord[];
  brokers: BrokerProfile[];
}

type OperatorKey = 'rolling_zscore' | 'bsr_conc' | 'passive_sell_exhaustion';

function computeLiveOperator(
  series: DailyRecord[],
  op: OperatorKey,
  windowSize: number
): number[] {
  const n = series.length;
  const out = new Array<number>(n).fill(0);

  if (op === 'rolling_zscore') {
    const minP = Math.max(3, Math.floor(windowSize / 2));
    for (let i = 0; i < n; i++) {
      const start = Math.max(0, i - windowSize + 1);
      const count = i - start + 1;
      if (count < minP) continue;
      let sum = 0;
      for (let j = start; j <= i; j++) sum += series[j].adj_close;
      const mean = sum / count;
      let varSum = 0;
      for (let j = start; j <= i; j++) varSum += (series[j].adj_close - mean) ** 2;
      const std = Math.sqrt(varSum / count);
      out[i] = std > 1e-9 ? Number(((series[i].adj_close - mean) / std).toFixed(4)) : 0;
    }
    return out;
  }

  if (op === 'bsr_conc') {
    for (let i = 0; i < n; i++) {
      const start = Math.max(0, i - windowSize + 1);
      let sum = 0;
      for (let j = start; j <= i; j++) sum += series[j].raw_daily_conc;
      out[i] = Number((sum / (i - start + 1)).toFixed(4));
    }
    return out;
  }

  // passive_sell_exhaustion
  const rawExh = new Array<number>(n).fill(0);
  const minP = Math.max(3, Math.floor(windowSize / 2));
  for (let i = 0; i < n; i++) {
    const start = Math.max(0, i - windowSize + 1);
    const count = i - start + 1;
    if (count < minP) continue;
    let sum = 0;
    for (let j = start; j <= i; j++) sum += series[j].daily_sell_pressure;
    const baseline = sum / count;
    if (baseline > 1e-9) {
      rawExh[i] = Math.max(-2, Math.min(2, 1 - series[i].daily_sell_pressure / baseline));
    }
  }
  for (let i = 0; i < n; i++) {
    const start = Math.max(0, i - 2);
    let sum = 0;
    for (let j = start; j <= i; j++) sum += rawExh[j];
    out[i] = Number((sum / (i - start + 1)).toFixed(4));
  }
  return out;
}

export const OperatorSandboxTab: React.FC<Props> = ({ symbol, series, brokers }) => {
  const [operator, setOperator] = useState<OperatorKey>('rolling_zscore');
  const [windowSize, setWindowSize] = useState<number>(20);
  const [threshold, setThreshold] = useState<number>(1.5);
  const chartRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  const values = useMemo(
    () => computeLiveOperator(series, operator, windowSize),
    [series, operator, windowSize]
  );

  const stats = useMemo(() => {
    let longCount = 0;
    let shortCount = 0;
    let hitCount = 0;
    let evalCount = 0;
    values.forEach((v, i) => {
      if (v >= threshold) {
        longCount++;
        if (i + 5 < series.length) {
          evalCount++;
          if (series[i + 5].adj_close > series[i].adj_close) hitCount++;
        }
      } else if (v <= -threshold) {
        shortCount++;
      }
    });
    return {
      longCount,
      shortCount,
      densityPct: (((longCount + shortCount) / series.length) * 100).toFixed(1),
      hitRatePct: evalCount > 0 ? ((hitCount / evalCount) * 100).toFixed(1) : 'N/A',
    };
  }, [values, threshold, series]);

  useEffect(() => {
    if (!chartRef.current) return;
    if (!instanceRef.current) instanceRef.current = echarts.init(chartRef.current);
    const chart = instanceRef.current;

    const dates = series.map((r) => `D${r.day_index}`);
    const prices = series.map((r) => r.adj_close);
    const longPoints = series
      .map((r, i) => (values[i] >= threshold ? [i, r.adj_close] : null))
      .filter(Boolean);

    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: { trigger: 'axis' },
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      grid: [
        { left: 52, right: 20, top: 24, height: '46%' },
        { left: 52, right: 20, top: '62%', height: '28%' },
      ],
      xAxis: [
        { type: 'category', data: dates, gridIndex: 0, axisLabel: { show: false } },
        {
          type: 'category',
          data: dates,
          gridIndex: 1,
          axisLabel: { color: '#94A3B8', fontSize: 10 },
        },
      ],
      yAxis: [
        { type: 'value', scale: true, gridIndex: 0, splitLine: { lineStyle: { color: '#1E293B' } }, axisLabel: { color: '#94A3B8', fontSize: 10 } },
        { type: 'value', scale: true, gridIndex: 1, splitLine: { lineStyle: { color: '#1E293B' } }, axisLabel: { color: '#94A3B8', fontSize: 10 } },
      ],
      series: [
        {
          name: `${symbol} Adj Close`,
          type: 'line',
          xAxisIndex: 0,
          yAxisIndex: 0,
          data: prices,
          showSymbol: false,
          lineStyle: { color: '#06B6D4', width: 2 },
        },
        {
          name: 'Long Trigger',
          type: 'scatter',
          xAxisIndex: 0,
          yAxisIndex: 0,
          data: longPoints,
          symbolSize: 8,
          itemStyle: { color: '#F59E0B' },
        },
        {
          name: operator,
          type: 'line',
          xAxisIndex: 1,
          yAxisIndex: 1,
          data: values,
          showSymbol: false,
          lineStyle: { color: '#F59E0B', width: 2 },
          markLine: {
            symbol: 'none',
            lineStyle: { color: '#06B6D4', type: 'dashed' },
            data: [{ yAxis: threshold }, { yAxis: -threshold }],
          },
        },
      ],
    });

    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [series, values, threshold, operator, symbol]);

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 grid grid-cols-1 md:grid-cols-3 gap-4">
        <div>
          <label className="text-xs font-mono text-slate-400 block mb-1.5">Operator</label>
          <select
            value={operator}
            onChange={(e) => {
              const next = e.target.value as OperatorKey;
              setOperator(next);
              setThreshold(next === 'rolling_zscore' ? 1.5 : next === 'bsr_conc' ? 4.0 : 0.35);
            }}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs font-mono text-cyan-300"
          >
            <option value="rolling_zscore">Rolling Z-Score (Price)</option>
            <option value="bsr_conc">BSR Chip Concentration (%)</option>
            <option value="passive_sell_exhaustion">Passive Selling Exhaustion</option>
          </select>
        </div>
        <div>
          <label className="text-xs font-mono text-slate-400 flex justify-between mb-1.5">
            <span>Causal Window</span>
            <span className="text-amber-400">{windowSize}D</span>
          </label>
          <input
            type="range"
            min={5}
            max={40}
            value={windowSize}
            onChange={(e) => setWindowSize(Number(e.target.value))}
            className="w-full accent-cyan-400"
          />
        </div>
        <div>
          <label className="text-xs font-mono text-slate-400 flex justify-between mb-1.5">
            <span>Signal Threshold (±)</span>
            <span className="text-amber-400">{threshold.toFixed(2)}</span>
          </label>
          <input
            type="range"
            min={0.2}
            max={operator === 'bsr_conc' ? 12.0 : 3.0}
            step={0.1}
            value={threshold}
            onChange={(e) => setThreshold(Number(e.target.value))}
            className="w-full accent-amber-500"
          />
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 font-mono">
        <div className="rounded-lg border border-slate-800 bg-[#111827] p-3">
          <div className="text-[11px] text-slate-400">Long Triggers (&gt;= +Th)</div>
          <div className="text-xl font-bold text-amber-400 mt-1">{stats.longCount}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-[#111827] p-3">
          <div className="text-[11px] text-slate-400">Short Triggers (&lt;= -Th)</div>
          <div className="text-xl font-bold text-cyan-400 mt-1">{stats.shortCount}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-[#111827] p-3">
          <div className="text-[11px] text-slate-400">Signal Density</div>
          <div className="text-xl font-bold text-slate-100 mt-1">{stats.densityPct}%</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-[#111827] p-3">
          <div className="text-[11px] text-slate-400">T+5 Synthetic Hit Rate</div>
          <div className="text-xl font-bold text-emerald-400 mt-1">{stats.hitRatePct}%</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 rounded-xl border border-slate-800 bg-[#111827] p-4">
          <div ref={chartRef} className="w-full h-[420px]" />
        </div>
        <div className="lg:col-span-4 rounded-xl border border-slate-800 bg-[#111827] p-4 max-h-[452px] overflow-y-auto">
          <h4 className="text-xs font-mono uppercase tracking-wider text-slate-400 mb-2">
            Synthetic Broker Net Flows (BRK_01 ~ BRK_15)
          </h4>
          <table className="w-full text-xs font-mono">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-1.5 text-left">Broker</th>
                <th className="py-1.5 text-right">Net Lots</th>
                <th className="py-1.5 text-right">VWAP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {brokers.map((b) => (
                <tr key={b.broker_id}>
                  <td className="py-1.5 text-cyan-300">
                    {b.broker_id}
                    {b.is_warrant_hedge && (
                      <span className="ml-1.5 text-[10px] text-slate-500">[Hedge]</span>
                    )}
                  </td>
                  <td
                    className={`py-1.5 text-right ${
                      b.net_lots >= 0 ? 'text-amber-400' : 'text-rose-400'
                    }`}
                  >
                    {b.net_lots >= 0 ? `+${b.net_lots}` : b.net_lots}
                  </td>
                  <td className="py-1.5 text-right text-slate-300">{b.avg_vwap.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
