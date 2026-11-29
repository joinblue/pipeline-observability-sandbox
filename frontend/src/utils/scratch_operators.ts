import { CorporateAction, DailyRecord } from '../types';

export const EPSILON = 1e-12;

export type OperatorKey = 'rolling_zscore' | 'bsr_conc' | 'passive_sell_exhaustion';

export interface OperatorUiConfig {
  key: OperatorKey;
  label: string;
  allowShort: boolean;
  defaultWindow: number;
  defaultThreshold: number;
  minThreshold: number;
  maxThreshold: number;
  stepThreshold: number;
}

export const OPERATOR_CONFIGS: Record<OperatorKey, OperatorUiConfig> = {
  rolling_zscore: {
    key: 'rolling_zscore',
    label: 'Rolling Z-Score (shift(1), ddof=1)',
    allowShort: true,
    defaultWindow: 20,
    defaultThreshold: 1.5,
    minThreshold: 0.5,
    maxThreshold: 3.5,
    stepThreshold: 0.1,
  },
  bsr_conc: {
    key: 'bsr_conc',
    label: 'BSR Chip Concentration (%)',
    allowShort: false,
    defaultWindow: 10,
    defaultThreshold: 4.0,
    minThreshold: 1.0,
    maxThreshold: 7.0,
    stepThreshold: 0.25,
  },
  passive_sell_exhaustion: {
    key: 'passive_sell_exhaustion',
    label: 'Passive Selling Exhaustion (shift(1))',
    allowShort: true,
    defaultWindow: 10,
    defaultThreshold: 0.35,
    minThreshold: 0.1,
    maxThreshold: 1.0,
    stepThreshold: 0.05,
  },
};

export interface PitAdjustedRecord {
  day_index: number;
  date: string;
  raw_open: number;
  raw_high: number;
  raw_low: number;
  raw_close: number;
  raw_volume: number;
  adj_open: number;
  adj_high: number;
  adj_low: number;
  adj_close: number;
  adj_volume: number;
  adj_factor: number;
  vol_adj_factor: number;
  gate_blocked: boolean;
  gate_block_reason: string | null;
  is_ex_div: boolean;
}

export interface TradeSignal {
  index: number;
  day_index: number;
  date: string;
  direction: 'LONG' | 'SHORT';
  value: number;
  price: number;
}

export interface GateSuppressedSignal {
  index: number;
  day_index: number;
  date: string;
  direction: 'LONG' | 'SHORT';
  value: number;
  price: number;
  reason: string;
}

export interface SignalEvaluation {
  rawLongCount: number;
  rawShortCount: number;
  rawTotalCount: number;
  executableTrades: TradeSignal[];
  executableLongCount: number;
  executableShortCount: number;
  cooldownSuppressedCount: number;
  gateSuppressed: GateSuppressedSignal[];
  evalCount: number;
  unsettledCount: number;
  hitCount: number;
  longEvalCount: number;
  longHitCount: number;
  shortEvalCount: number;
  shortHitCount: number;
  hitRateDisplay: string;
  longHitRateDisplay: string;
  shortHitRateDisplay: string;
}

export function roundTo(val: number, decimals: number): number {
  return Number(val.toFixed(decimals));
}

export function formatHitRate(hits: number, total: number): string {
  if (total <= 0) return '—';
  return `${((hits / total) * 100).toFixed(1)}%`;
}

export function isGateBlocked(
  record: Pick<DailyRecord, 'gate_blocked' | 'is_imputed' | 'is_t86_imputed' | 'is_vol_anomaly'>
): boolean {
  return Boolean(
    record.gate_blocked || record.is_imputed || record.is_t86_imputed || record.is_vol_anomaly
  );
}

/**
 * Strictly trailing causal Z-score: (x_T - mean_{T-W..T-1}) / std_{T-W..T-1} (ddof=1).
 * Matches showcase_exporter/operators.py compute_rolling_zscore.
 * Emits null for warmup (i < window) and zero-variance regimes (std < 1e-12).
 */
export function computeRollingZScore(
  values: readonly number[],
  window = 20
): (number | null)[] {
  if (window < 2) {
    throw new RangeError(`window must be >= 2 for ddof=1 sample std, got ${window}`);
  }
  const n = values.length;
  const out: (number | null)[] = new Array(n).fill(null);

  for (let i = window; i < n; i++) {
    let sum = 0;
    for (let j = i - window; j < i; j++) {
      sum += values[j];
    }
    const mean = sum / window;

    let varSum = 0;
    for (let j = i - window; j < i; j++) {
      const diff = values[j] - mean;
      varSum += diff * diff;
    }
    const std = Math.sqrt(varSum / (window - 1));
    if (!Number.isFinite(std) || std < EPSILON) continue;

    const z = (values[i] - mean) / std;
    if (!Number.isFinite(z)) continue;
    out[i] = roundTo(z, 6);
  }
  return out;
}

/**
 * Causal BSR Top-5 clean broker net concentration (F_BSR_Conc, %).
 * Matches showcase_exporter/operators.py compute_bsr_concentration:
 * - If i < window - 1 or series[i].raw_daily_conc === null -> null (frozen/zero-volume day).
 * - Otherwise arithmetic mean of non-null raw_daily_conc in [i - window + 1 .. i].
 */
export function computeBsrConcentration(
  series: readonly Pick<DailyRecord, 'raw_daily_conc'>[],
  window = 10
): (number | null)[] {
  if (window < 1) {
    throw new RangeError(`window must be >= 1, got ${window}`);
  }
  const n = series.length;
  const out: (number | null)[] = new Array(n).fill(null);

  for (let i = window - 1; i < n; i++) {
    const current = series[i].raw_daily_conc;
    if (current === null || !Number.isFinite(current)) continue;

    let sum = 0;
    let count = 0;
    for (let j = i - window + 1; j <= i; j++) {
      const val = series[j].raw_daily_conc;
      if (val !== null && Number.isFinite(val)) {
        sum += val;
        count++;
      }
    }
    if (count === 0) continue;
    const avg = sum / count;
    out[i] = Number.isFinite(avg) ? roundTo(avg, 6) : null;
  }
  return out;
}

/**
 * Causal Passive Selling Exhaustion (F_PSE) against trailing [T-W..T-1] baseline.
 * Matches showcase_exporter/operators.py compute_passive_selling_exhaustion:
 * - If i < window or series[i].daily_sell_pressure === null -> null (frozen/zero-volume day).
 * - Baseline is arithmetic mean of non-null daily_sell_pressure in [i - window .. i - 1].
 * - Emits null when baseline is null or < 1e-12; otherwise clips to [-2, 2].
 */
export function computePassiveSellExhaustion(
  series: readonly Pick<DailyRecord, 'daily_sell_pressure'>[],
  window = 10
): (number | null)[] {
  if (window < 1) {
    throw new RangeError(`window must be >= 1, got ${window}`);
  }
  const n = series.length;
  const out: (number | null)[] = new Array(n).fill(null);

  for (let i = window; i < n; i++) {
    const current = series[i].daily_sell_pressure;
    if (current === null || !Number.isFinite(current)) continue;

    let sum = 0;
    let count = 0;
    for (let j = i - window; j < i; j++) {
      const val = series[j].daily_sell_pressure;
      if (val !== null && Number.isFinite(val)) {
        sum += val;
        count++;
      }
    }
    if (count === 0) continue;
    const baseline = sum / count;
    if (!Number.isFinite(baseline) || baseline < EPSILON) continue;

    const ratio = 1.0 - current / baseline;
    if (!Number.isFinite(ratio)) continue;
    const clipped = Math.max(-2.0, Math.min(2.0, ratio));
    out[i] = roundTo(clipped, 6);
  }
  return out;
}

export function computeOperatorByKey(
  series: readonly DailyRecord[],
  op: OperatorKey,
  windowSize: number
): (number | null)[] {
  if (op === 'rolling_zscore') {
    return computeRollingZScore(
      series.map((r) => r.adj_close),
      windowSize
    );
  }
  if (op === 'bsr_conc') {
    return computeBsrConcentration(series, windowSize);
  }
  return computePassiveSellExhaustion(series, windowSize);
}

/**
 * Dynamic Point-in-Time (PIT) backward adjustment as-of tDay.
 * Zero lookahead: strictly applies only corporate actions with event.day_index <= tDay.
 * Returns only visible bars (day_index <= tDay).
 */
export function computePitAdjustedSeries(
  series: readonly DailyRecord[],
  corporateActions: readonly CorporateAction[],
  tDay: number
): PitAdjustedRecord[] {
  const activeActions = corporateActions.filter((a) => a.day_index <= tDay);
  const visible: PitAdjustedRecord[] = [];

  for (const r of series) {
    if (r.day_index > tDay) break;

    let priceFactor = 1.0;
    let volFactor = 1.0;
    for (const action of activeActions) {
      if (r.day_index < action.day_index) {
        priceFactor *= action.price_factor;
        volFactor *= action.volume_factor;
      }
    }

    visible.push({
      day_index: r.day_index,
      date: r.date,
      raw_open: r.raw_open,
      raw_high: r.raw_high,
      raw_low: r.raw_low,
      raw_close: r.raw_close,
      raw_volume: r.raw_volume,
      adj_open: roundTo(r.raw_open * priceFactor, 4),
      adj_high: roundTo(r.raw_high * priceFactor, 4),
      adj_low: roundTo(r.raw_low * priceFactor, 4),
      adj_close: roundTo(r.raw_close * priceFactor, 4),
      adj_volume: roundTo(r.raw_volume * volFactor, 2),
      adj_factor: roundTo(priceFactor, 6),
      vol_adj_factor: roundTo(volFactor, 6),
      gate_blocked: isGateBlocked(r),
      gate_block_reason: r.gate_block_reason,
      is_ex_div: r.is_ex_div && r.day_index <= tDay,
    });
  }
  return visible;
}

/**
 * Evaluate operator signals with upstream compliance gate enforcement and
 * configurable cooldown state machine (T+1 Open -> T+5 Close forward evaluation).
 */
export function evaluateSignals(
  series: readonly DailyRecord[],
  values: readonly (number | null)[],
  threshold: number,
  cooldownDays = 5,
  allowShort = true
): SignalEvaluation {
  let rawLongCount = 0;
  let rawShortCount = 0;
  let cooldownSuppressedCount = 0;
  let lastExecIndex = -Infinity;

  const executableTrades: TradeSignal[] = [];
  const gateSuppressed: GateSuppressedSignal[] = [];

  for (let i = 0; i < series.length; i++) {
    const val = values[i];
    if (val === null || !Number.isFinite(val)) continue;

    const isLong = val >= threshold;
    const isShort = allowShort && val <= -threshold;
    if (!isLong && !isShort) continue;

    const direction: 'LONG' | 'SHORT' = isLong ? 'LONG' : 'SHORT';
    if (isLong) rawLongCount++;
    else rawShortCount++;

    const rec = series[i];
    if (isGateBlocked(rec)) {
      gateSuppressed.push({
        index: i,
        day_index: rec.day_index,
        date: rec.date,
        direction,
        value: val,
        price: rec.adj_close,
        reason: rec.gate_block_reason ?? 'UPSTREAM_COMPLIANCE_GATE_BLOCKED',
      });
      continue;
    }

    if (i - lastExecIndex < cooldownDays) {
      cooldownSuppressedCount++;
      continue;
    }

    lastExecIndex = i;
    executableTrades.push({
      index: i,
      day_index: rec.day_index,
      date: rec.date,
      direction,
      value: val,
      price: rec.adj_close,
    });
  }

  let longEvalCount = 0;
  let longHitCount = 0;
  let shortEvalCount = 0;
  let shortHitCount = 0;

  for (const trade of executableTrades) {
    if (trade.index + 5 >= series.length) continue;
    const entryOpen = series[trade.index + 1].adj_open;
    const exitClose = series[trade.index + 5].adj_close;
    if (trade.direction === 'LONG') {
      longEvalCount++;
      if (exitClose > entryOpen) longHitCount++;
    } else {
      shortEvalCount++;
      if (exitClose < entryOpen) shortHitCount++;
    }
  }

  const evalCount = longEvalCount + shortEvalCount;
  const unsettledCount = executableTrades.length - evalCount;
  const hitCount = longHitCount + shortHitCount;
  const executableLongCount = executableTrades.filter((t) => t.direction === 'LONG').length;
  const executableShortCount = executableTrades.length - executableLongCount;

  return {
    rawLongCount,
    rawShortCount,
    rawTotalCount: rawLongCount + rawShortCount,
    executableTrades,
    executableLongCount,
    executableShortCount,
    cooldownSuppressedCount,
    gateSuppressed,
    evalCount,
    unsettledCount,
    hitCount,
    longEvalCount,
    longHitCount,
    shortEvalCount,
    shortHitCount,
    hitRateDisplay: formatHitRate(hitCount, evalCount),
    longHitRateDisplay: formatHitRate(longHitCount, longEvalCount),
    shortHitRateDisplay: allowShort ? formatHitRate(shortHitCount, shortEvalCount) : 'N/A (Long-Only)',
  };
}

/**
 * Computes maximum absolute numerical drift between JS and Python reference series.
 * Returns Infinity if nullity mismatches at any index.
 */
export function computeMaxDrift(
  jsValues: readonly (number | null)[],
  pyValues: readonly (number | null)[]
): number {
  const len = Math.min(jsValues.length, pyValues.length);
  let maxDrift = 0;
  for (let i = 0; i < len; i++) {
    const a = jsValues[i];
    const b = pyValues[i];
    if (a === null && b === null) continue;
    if (a === null || b === null) return Number.POSITIVE_INFINITY;
    const diff = Math.abs(a - b);
    if (diff > maxDrift) maxDrift = diff;
  }
  return maxDrift;
}

/**
 * Custom HTML formatter for the Tab 3 Operator Sandbox ECharts tooltip.
 * Shows Date, Adj Close, Operator value (or WARMUP / NaN), Trade Action, and Gate Block Reason.
 */
export function formatSandboxTooltip(
  index: number,
  series: readonly DailyRecord[],
  values: readonly (number | null)[],
  operator: OperatorKey,
  evalResult: SignalEvaluation
): string {
  const rec = series[index];
  if (!rec) return '';
  const opVal = values[index];
  const trade = evalResult.executableTrades.find((t) => t.index === index);
  const suppressed = evalResult.gateSuppressed.find((g) => g.index === index);
  const blocked = isGateBlocked(rec);
  const gateReason = suppressed?.reason ?? rec.gate_block_reason ?? (blocked ? 'UPSTREAM_COMPLIANCE_GATE_BLOCKED' : null);

  const lines: string[] = [
    `<div style="font-weight:600;color:#f3c878;margin-bottom:4px">D${rec.day_index} · ${rec.date}</div>`,
    `<div>Adj Close: <strong style="color:#68b5b0">${rec.adj_close.toFixed(2)}</strong></div>`,
    `<div>${operator}: <strong style="color:#f2eadf">${opVal !== null && Number.isFinite(opVal) ? opVal.toFixed(4) : 'WARMUP / NaN'}</strong></div>`,
  ];

  if (trade) {
    const color = trade.direction === 'LONG' ? '#56ad96' : '#e8b45a';
    lines.push(`<div>Trade Action: <strong style="color:${color}">EXECUTABLE ${trade.direction}</strong></div>`);
  } else if (suppressed) {
    lines.push(`<div>Trade Action: <strong style="color:#d9534f">SUPPRESSED ${suppressed.direction}</strong></div>`);
  } else {
    lines.push(`<div>Trade Action: <span style="color:#b5a998">—</span></div>`);
  }

  if (gateReason) {
    lines.push(
      `<div style="margin-top:3px;color:#d9534f">Gate Block Reason: <strong>${gateReason}</strong></div>`
    );
  }
  return lines.join('');
}

export function computeSnappedYBounds(values: readonly (number | null)[]): { yMin: number; yMax: number } {
  const activeNums = values.filter((v): v is number => v !== null);
  const minVal = Math.min(...activeNums);
  const maxVal = Math.max(...activeNums);
  const pad = Math.max((maxVal - minVal) * 0.08, 1.0);
  return { yMin: Math.floor(minVal - pad), yMax: Math.ceil(maxVal + pad) };
}

export function getEdgeSafeLabelAlign(dayIndex: number): 'left' | 'right' | 'center' {
  if (dayIndex <= 15) return 'left';
  if (dayIndex >= 105) return 'right';
  return 'center';
}

export function computePreExPvSummary(
  preExBar: Pick<PitAdjustedRecord, 'raw_close' | 'raw_volume' | 'adj_close' | 'adj_volume'>
): { rawPV: number; adjPV: number; deltaPct: string } {
  const rawPV = preExBar.raw_close * preExBar.raw_volume;
  const adjPV = preExBar.adj_close * preExBar.adj_volume;
  const deltaPct = rawPV > 0 ? (((adjPV - rawPV) / rawPV) * 100).toFixed(1) : '0.0';
  return { rawPV: Math.round(rawPV), adjPV: Math.round(adjPV), deltaPct };
}
