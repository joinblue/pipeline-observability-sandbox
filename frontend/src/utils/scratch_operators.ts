import { CorporateAction, DailyRecord } from '../types';

export const EPSILON = 1e-12;

export type OperatorKey = 'rolling_zscore' | 'bsr_conc' | 'passive_sell_exhaustion';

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
 * Matches showcase_exporter/operators.py compute_bsr_concentration.
 * Strictly warmup-aware rolling mean (min_periods=window -> null for i < window - 1).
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
    let sum = 0;
    for (let j = i - window + 1; j <= i; j++) {
      sum += series[j].raw_daily_conc;
    }
    const avg = sum / window;
    out[i] = Number.isFinite(avg) ? roundTo(avg, 6) : null;
  }
  return out;
}

/**
 * Causal Passive Selling Exhaustion (F_PSE) against trailing [T-W..T-1] baseline.
 * Matches showcase_exporter/operators.py compute_passive_selling_exhaustion.
 * Emits null for warmup (i < window) or when trailing baseline < 1e-12.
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
    let sum = 0;
    for (let j = i - window; j < i; j++) {
      sum += series[j].daily_sell_pressure;
    }
    const baseline = sum / window;
    if (!Number.isFinite(baseline) || baseline < EPSILON) continue;

    const ratio = 1.0 - series[i].daily_sell_pressure / baseline;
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
  cooldownDays = 5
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
    const isShort = val <= -threshold;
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
    hitCount,
    longEvalCount,
    longHitCount,
    shortEvalCount,
    shortHitCount,
    hitRateDisplay: formatHitRate(hitCount, evalCount),
    longHitRateDisplay: formatHitRate(longHitCount, longEvalCount),
    shortHitRateDisplay: formatHitRate(shortHitCount, shortEvalCount),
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
