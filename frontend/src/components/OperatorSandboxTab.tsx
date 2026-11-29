import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { BrokerProfile, DailyRecord, OperatorRefW20 } from '../types';
import {
  computeMaxDrift,
  computeOperatorByKey,
  evaluateSignals,
  formatSandboxTooltip,
  OPERATOR_CONFIGS,
  OperatorKey,
} from '../utils/scratch_operators';

interface Props {
  symbol: string;
  series: DailyRecord[];
  brokers: BrokerProfile[];
  operatorRef: OperatorRefW20;
}

const COOLDOWN_OPTIONS = [1, 3, 5, 10] as const;
const GATE_X_SYMBOL =
  'path://M2,0 L5,3 L8,0 L10,2 L7,5 L10,8 L8,10 L5,7 L2,10 L0,8 L3,5 L0,2 Z';

export const OperatorSandboxTab: React.FC<Props> = ({
  symbol,
  series,
  brokers,
  operatorRef,
}) => {
  const [operator, setOperator] = useState<OperatorKey>('rolling_zscore');
  const [windowSize, setWindowSize] = useState<number>(20);
  const [threshold, setThreshold] = useState<number>(1.5);
  const [cooldownDays, setCooldownDays] = useState<number>(5);
  const chartRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);

  const opConfig = OPERATOR_CONFIGS[operator];

  const values = useMemo(
    () => computeOperatorByKey(series, operator, windowSize),
    [series, operator, windowSize]
  );

  const evalResult = useMemo(
    () => evaluateSignals(series, values, threshold, cooldownDays, opConfig.allowShort),
    [series, values, threshold, cooldownDays, opConfig.allowShort]
  );

  const activeRefDrift = useMemo(() => {
    if (operator === 'rolling_zscore' && windowSize === operatorRef.z_window) {
      return computeMaxDrift(values, operatorRef.rolling_zscore);
    }
    if (operator === 'bsr_conc' && windowSize === operatorRef.bsr_window) {
      return computeMaxDrift(values, operatorRef.bsr_conc);
    }
    if (operator === 'passive_sell_exhaustion' && windowSize === operatorRef.bsr_window) {
      return computeMaxDrift(values, operatorRef.passive_sell_exhaustion);
    }
    return null;
  }, [operator, windowSize, values, operatorRef]);

  useEffect(() => {
    if (!chartRef.current || series.length === 0) return;
    if (!instanceRef.current) {
      instanceRef.current = echarts.init(chartRef.current);
    }
    const chart = instanceRef.current;

    const dates = series.map((r) => `D${r.day_index}`);
    const prices = series.map((r) => r.adj_close);
    const warmupEndIdx = Math.min(
      series.length - 1,
      operator === 'bsr_conc' ? Math.max(0, windowSize - 2) : Math.max(0, windowSize - 1)
    );

    const longPoints = evalResult.executableTrades
      .filter((t) => t.direction === 'LONG')
      .map((t) => [t.index, t.price]);
    const shortPoints = evalResult.executableTrades
      .filter((t) => t.direction === 'SHORT')
      .map((t) => [t.index, t.price]);
    const blockedPoints = evalResult.gateSuppressed.map((g) => ({
      value: [g.index, g.price],
      reason: g.reason,
    }));

    const yAxisBase = {
      type: 'value' as const,
      scale: true,
      splitLine: { lineStyle: { color: '#3a352d', type: 'dashed' as const } },
      axisLabel: { color: '#b5a998', fontSize: 10 },
    };

    const markLineThresholds = opConfig.allowShort
      ? [{ yAxis: threshold }, { yAxis: -threshold }]
      : [{ yAxis: threshold }];

    chart.setOption(
      {
        backgroundColor: 'transparent',
        tooltip: {
          trigger: 'axis',
          backgroundColor: '#161412',
          borderColor: '#463f35',
          textStyle: { color: '#f2eadf', fontSize: 11, fontFamily: 'JetBrains Mono, monospace' },
          formatter: (params: unknown) => {
            const list = Array.isArray(params) ? params : [params];
            const first = list[0] as { dataIndex?: number } | undefined;
            const idx = typeof first?.dataIndex === 'number' ? first.dataIndex : -1;
            return idx >= 0 ? formatSandboxTooltip(idx, series, values, operator, evalResult) : '';
          },
        },
        legend: { top: 2, textStyle: { color: '#b5a998', fontSize: 10 } },
        axisPointer: { link: [{ xAxisIndex: 'all' }] },
        grid: [
          { left: 54, right: 20, top: 32, height: '44%' },
          { left: 54, right: 20, top: '61%', height: '30%' },
        ],
        xAxis: [
          { type: 'category', data: dates, gridIndex: 0, axisLabel: { show: false }, axisLine: { lineStyle: { color: '#463f35' } } },
          { type: 'category', data: dates, gridIndex: 1, axisLine: { lineStyle: { color: '#463f35' } }, axisLabel: { color: '#b5a998', fontSize: 10 } },
        ],
        yAxis: [{ ...yAxisBase, gridIndex: 0 }, { ...yAxisBase, gridIndex: 1 }],
        series: [
          { name: `${symbol} Adj Close`, type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: prices, showSymbol: false, lineStyle: { color: '#68b5b0', width: 2 } },
          { name: 'Executable Long', type: 'scatter', xAxisIndex: 0, yAxisIndex: 0, data: longPoints, symbol: 'triangle', symbolSize: 10, itemStyle: { color: '#56ad96' } },
          ...(opConfig.allowShort
            ? [{ name: 'Executable Short', type: 'scatter', xAxisIndex: 0, yAxisIndex: 0, data: shortPoints, symbol: 'triangle', symbolRotate: 180, symbolSize: 10, itemStyle: { color: '#e8b45a' } }]
            : []),
          { name: 'SUPPRESSED / BLOCKED BY GATE', type: 'scatter', xAxisIndex: 0, yAxisIndex: 0, data: blockedPoints, symbol: GATE_X_SYMBOL, symbolSize: 12, itemStyle: { color: '#d9534f' } },
          {
            name: operator,
            type: 'line',
            xAxisIndex: 1,
            yAxisIndex: 1,
            data: values,
            connectNulls: false,
            showSymbol: false,
            lineStyle: { color: '#f3c878', width: 2 },
            markLine: {
              symbol: 'none',
              lineStyle: { color: '#68b5b0', type: 'dashed' },
              label: { color: '#b5a998', fontSize: 10 },
              data: markLineThresholds,
            },
            markArea: {
              silent: true,
              data: [
                [
                  {
                    name: 'WARMUP / NaN',
                    xAxis: dates[0],
                    itemStyle: { color: 'rgba(120, 110, 96, 0.22)' },
                    label: { color: '#b5a998', fontSize: 10, fontFamily: 'JetBrains Mono, monospace', position: 'insideTop' },
                  },
                  { xAxis: dates[warmupEndIdx] },
                ],
              ],
            },
          },
        ],
      },
      true
    );

    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [series, values, evalResult, threshold, operator, symbol, windowSize, opConfig.allowShort]);

  return (
    <div className="space-y-4">
      <div className="rounded-xl netark-section-card p-4 grid grid-cols-1 md:grid-cols-4 gap-4">
        <div>
          <label className="text-xs font-mono text-parchment-muted block mb-1.5">Operator</label>
          <select
            value={operator}
            onChange={(e) => {
              const next = e.target.value as OperatorKey;
              const cfg = OPERATOR_CONFIGS[next];
              setOperator(next);
              setWindowSize(cfg.defaultWindow);
              setThreshold(cfg.defaultThreshold);
            }}
            className="w-full bg-rock-code border border-rock-border rounded-lg px-3 py-2 text-xs font-mono text-gold-bright focus:outline-none focus:border-gold-warm"
          >
            {Object.values(OPERATOR_CONFIGS).map((cfg) => (
              <option key={cfg.key} value={cfg.key}>
                {cfg.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="text-xs font-mono text-parchment-muted flex justify-between mb-1.5">
            <span>Causal Window</span>
            <span className="text-gold-bright">{windowSize}D</span>
          </label>
          <input
            type="range"
            min={5}
            max={40}
            value={windowSize}
            onChange={(e) => setWindowSize(Number(e.target.value))}
            className="w-full accent-patina-bright cursor-pointer"
          />
        </div>

        <div>
          <label className="text-xs font-mono text-parchment-muted flex justify-between mb-1.5">
            <span>Signal Threshold ({opConfig.allowShort ? '±' : '+'})</span>
            <span className="text-gold-bright">{threshold.toFixed(2)}</span>
          </label>
          <input
            type="range"
            min={opConfig.minThreshold}
            max={opConfig.maxThreshold}
            step={opConfig.stepThreshold}
            value={threshold}
            onChange={(e) => setThreshold(Number(e.target.value))}
            className="w-full accent-gold-warm cursor-pointer"
          />
        </div>

        <div>
          <label className="text-xs font-mono text-parchment-muted block mb-1.5">
            Cooldown State Machine
          </label>
          <div className="grid grid-cols-4 gap-1.5 font-mono text-xs">
            {COOLDOWN_OPTIONS.map((cd) => (
              <button
                key={cd}
                onClick={() => setCooldownDays(cd)}
                className={`py-1.5 rounded border transition ${
                  cooldownDays === cd
                    ? 'netark-tab-active font-semibold'
                    : 'bg-rock-code text-parchment-muted border-rock-border hover:bg-rock-hover'
                }`}
              >
                {cd}D
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 font-mono">
        <div className="rounded-lg netark-kpi-card p-3">
          <div className="text-[11px] text-parchment-muted">Raw Exceedances</div>
          <div className="text-xl font-bold text-parchment mt-1">{evalResult.rawTotalCount}</div>
          <div className="text-[10px] text-parchment-muted mt-0.5">
            L:{evalResult.rawLongCount} · S:{opConfig.allowShort ? evalResult.rawShortCount : 'N/A (Long-Only)'}
          </div>
        </div>

        <div className="rounded-lg netark-kpi-card p-3">
          <div className="text-[11px] text-parchment-muted">Executable Trades ({cooldownDays}D CD)</div>
          <div className="text-xl font-bold text-patina-bright mt-1">
            {evalResult.executableTrades.length}
          </div>
          <div className="text-[10px] text-parchment-muted mt-0.5">
            L:{evalResult.executableLongCount} · S:{opConfig.allowShort ? evalResult.executableShortCount : 'N/A'} · Deduped:{evalResult.cooldownSuppressedCount}
          </div>
        </div>

        <div className="rounded-lg netark-kpi-card p-3">
          <div className="text-[11px] text-parchment-muted">Gate-Suppressed Signals</div>
          <div className="text-xl font-bold text-danger-red mt-1">
            {evalResult.gateSuppressed.length}
          </div>
          <div className="text-[10px] text-parchment-muted mt-0.5">
            {evalResult.gateSuppressed.length > 0 ? 'BLOCKED BY GATE' : 'Zero Gate Collisions'}
          </div>
        </div>

        <div className="rounded-lg netark-kpi-card p-3">
          <div className="text-[11px] text-parchment-muted">T+5 Forward Hit Rate</div>
          <div className="text-xl font-bold text-verified mt-1">{evalResult.hitRateDisplay}</div>
          <div className="text-[10px] text-parchment-muted mt-0.5">
            L:{evalResult.longHitRateDisplay} · S:{evalResult.shortHitRateDisplay}
          </div>
          <div className="text-[10px] text-parchment-muted">
            N={evalResult.evalCount} settled
            {evalResult.unsettledCount > 0 ? ` · ${evalResult.unsettledCount} open tail` : ''}
          </div>
        </div>

        <div className="rounded-lg netark-kpi-card p-3">
          <div className="text-[11px] text-parchment-muted">Python ↔ JS Max Drift</div>
          <div className="text-xl font-bold text-gold-bright mt-1">
            {activeRefDrift === null ? '—' : Number.isFinite(activeRefDrift) ? activeRefDrift.toExponential(1) : 'ERR'}
          </div>
          <div
            className={`text-[10px] mt-0.5 ${
              activeRefDrift === null ? 'text-parchment-muted' : activeRefDrift < 1e-5 ? 'text-verified' : 'text-danger-red'
            }`}
          >
            {activeRefDrift !== null
              ? `Ref W=${windowSize} · ${activeRefDrift < 1e-5 ? 'PARITY < 1e-5' : 'DRIFT ALERT'}`
              : `Custom Window (W=${windowSize} · JS Causal Engine)`}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 rounded-xl netark-section-card p-4">
          <div ref={chartRef} className="w-full h-[430px]" />
        </div>

        <div className="lg:col-span-4 rounded-xl netark-section-card p-4 max-h-[462px] overflow-y-auto">
          <h4 className="text-xs font-mono uppercase tracking-wider text-parchment-muted mb-2">
            120D Cumulative Broker Net Flows (BRK_01 ~ BRK_15 · Vol-Weighted Raw VWAP)
          </h4>
          <table className="w-full text-xs font-mono">
            <thead className="text-parchment-muted border-b border-rock-border">
              <tr>
                <th className="py-1.5 text-left">Broker</th>
                <th className="py-1.5 text-right">Net Lots</th>
                <th className="py-1.5 text-right">VWAP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rock-border/60">
              {brokers.map((b) => (
                <tr key={b.broker_id} className="hover:bg-rock-hover/40">
                  <td className="py-1.5 text-patina-bright">
                    {b.broker_id}
                    {b.is_warrant_hedge && (
                      <span className="ml-1.5 text-[10px] text-archived">[Hedge]</span>
                    )}
                    {b.day_trade_days > 0 && (
                      <span className="ml-1.5 text-[10px] text-gold-bright">
                        [Day-Trade: {b.day_trade_days}d]
                      </span>
                    )}
                  </td>
                  <td
                    className={`py-1.5 text-right ${
                      b.net_lots >= 0 ? 'text-gold-bright' : 'text-danger-red'
                    }`}
                  >
                    {b.net_lots >= 0 ? `+${b.net_lots}` : b.net_lots}
                  </td>
                  <td className="py-1.5 text-right text-parchment">{b.avg_vwap.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
