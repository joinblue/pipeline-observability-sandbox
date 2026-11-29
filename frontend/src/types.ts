export interface SchemaField {
  name: string;
  type: string;
  nullable: boolean;
  desc: string;
}

export type DagNodeLayer =
  | 'DATA_PORT'
  | 'TRANSFORM'
  | 'FORENSICS'
  | 'COMPUTE'
  | 'RISK_CONTROL'
  | 'SERVING';

export interface DagNodeSpec {
  id: string;
  label: string;
  layer: DagNodeLayer;
  status: string;
  telemetry_mode: string;
  position: { x: number; y: number };
  storage_path: string;
  partition_strategy: string;
  sla: string;
  schema: SchemaField[];
  anomaly_ids: string[];
  corporate_action_ids: string[];
}

export interface DagEdgeSpec {
  id: string;
  source: string;
  target: string;
  label: string;
}

export interface AuditLog {
  event_id: string;
  event_category: 'ANOMALY' | 'CORPORATE_ACTION' | string;
  day_index: number;
  date: string;
  symbol: string;
  port_id: string;
  target_node: string;
  event_type: string;
  severity: 'INFO' | 'WARNING' | 'ALERT';
  status: string;
  telemetry_mode?: string;
  metric_observed: string;
  action_taken: string;
  prior_20d_mean?: number;
  prior_20d_std?: number;
  actual_multiplier?: number;
  actual_zscore?: number;
}

export interface CorporateAction {
  day_index: number;
  date: string;
  cash_dividend: number;
  stock_dividend: number;
  split_ratio: number;
  ref_price: number;
  price_factor: number;
  volume_factor: number;
}

export interface ExDividendEvent {
  symbol: string;
  ex_date: string;
  day_index: number;
  cash_dividend: number;
  stock_dividend: number;
  split_ratio: number;
  ref_price: number;
  ex_ref_price: number;
  price_adj_factor: number;
  vol_adj_factor: number;
}

export interface OperatorRefW20 {
  z_window: number;
  bsr_window: number;
  rolling_zscore: (number | null)[];
  bsr_conc: (number | null)[];
  passive_sell_exhaustion: (number | null)[];
}

export interface DailyRecord {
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
  foreign_net: number;
  trust_net: number;
  dealer_net: number;
  total_net: number;
  raw_daily_conc: number | null;
  daily_sell_pressure: number | null;
  rolling_zscore: number | null;
  bsr_conc: number | null;
  passive_sell_exhaustion: number | null;
  ma10: number | null;
  ma20: number | null;
  is_ex_div: boolean;
  is_imputed: boolean;
  ohlc_imputed: boolean;
  is_t86_imputed: boolean;
  is_fallback: boolean;
  is_vol_anomaly: boolean;
  gate_blocked: boolean;
  gate_block_reason: string | null;
}

export interface BrokerProfile {
  broker_id: string;
  total_buy: number;
  total_sell: number;
  net_lots: number;
  avg_vwap: number;
  is_warrant_hedge: boolean;
  day_trade_days: number;
}

export interface TickerOperatorSeries {
  symbol: string;
  trading_days: number;
  corporate_actions: CorporateAction[];
  operator_ref_w20: OperatorRefW20;
  series: DailyRecord[];
  broker_profiles: BrokerProfile[];
}

export interface PitCheckpoint {
  t_day_index: number;
  t_date: string;
  visible_min_date: string;
  visible_max_date: string;
  execution_date: string | null;
  visible_row_count: number;
  masked_future_count: number;
  raw_close_t: number;
  raw_volume_t: number;
  adj_close_t: number;
  adj_volume_t: number;
  adj_factor_t: number;
  vol_adj_factor_t: number;
  rolling_zscore_t: number | null;
  bsr_conc_t: number | null;
  passive_sell_exhaustion_t: number | null;
  gate_blocked_t: boolean;
  gate_block_reason_t: string | null;
}

export interface PitSnapshot {
  symbol: string;
  ex_dividend_event: ExDividendEvent;
  corporate_actions: CorporateAction[];
  boundary_days: {
    ex_dividend_day: number;
    missing_fallback_day: number;
    missing_feed_type: string;
    volume_anomaly_day: number;
  };
  checkpoints: PitCheckpoint[];
}

export interface ShowcaseBundle {
  metadata: {
    bundle_version: string;
    mode: string;
    seed: number;
    tickers: string[];
    brokers: string[];
    trading_days: number;
    disclaimer: string;
  };
  lineage_dag: {
    nodes: DagNodeSpec[];
    edges: DagEdgeSpec[];
  };
  audit_telemetry: {
    kpis: {
      schema_pass_rate_pct: number;
      total_records_checked: number;
      records_by_port: Record<string, number>;
      anomalies_intercepted: number;
      corporate_actions_reconciled: number;
      total_audit_events?: number;
      fallback_recoveries: number;
      outage_days: number;
      anti_lookahead_verified: boolean;
      synthetic_mode: boolean;
    };
    dividends_reconciled?: ExDividendEvent[];
    audit_logs: AuditLog[];
  };
  pit_snapshots: Record<string, PitSnapshot>;
  operator_series: Record<string, TickerOperatorSeries>;
}
