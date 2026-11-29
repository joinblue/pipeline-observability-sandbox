export interface SchemaField {
  name: string;
  type: string;
  nullable: boolean;
  desc: string;
}

export interface DagNodeSpec {
  id: string;
  label: string;
  layer: 'DATA_PORT' | 'TRANSFORM' | 'COMPUTE' | 'SERVING';
  status: string;
  position: { x: number; y: number };
  storage_path: string;
  partition_strategy: string;
  sla: string;
  schema: SchemaField[];
  anomaly_ids: string[];
}

export interface DagEdgeSpec {
  id: string;
  source: string;
  target: string;
  label: string;
}

export interface AuditLog {
  event_id: string;
  day_index: number;
  date: string;
  symbol: string;
  port_id: string;
  target_node: string;
  event_type: string;
  severity: 'INFO' | 'WARNING' | 'ALERT';
  status: string;
  metric_observed: string;
  action_taken: string;
}

export interface DailyRecord {
  day_index: number;
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  adj_open: number;
  adj_high: number;
  adj_low: number;
  adj_close: number;
  adj_factor: number;
  volume: number;
  foreign_net: number;
  trust_net: number;
  dealer_net: number;
  total_net: number;
  raw_daily_conc: number;
  daily_sell_pressure: number;
  rolling_zscore: number;
  bsr_conc: number;
  passive_sell_exhaustion: number;
  ma10: number;
  ma20: number;
  is_ex_div: boolean;
  is_fallback: boolean;
  is_vol_anomaly: boolean;
}

export interface BrokerProfile {
  broker_id: string;
  total_buy: number;
  total_sell: number;
  net_lots: number;
  avg_vwap: number;
  is_warrant_hedge: boolean;
}

export interface TickerOperatorSeries {
  symbol: string;
  trading_days: number;
  series: DailyRecord[];
  broker_profiles: BrokerProfile[];
}

export interface PitSnapshot {
  symbol: string;
  ex_dividend_event: {
    symbol: string;
    ex_date: string;
    day_index: number;
    cash_dividend: number;
    pre_close: number;
    ref_price: number;
    adj_factor: number;
  };
  boundary_days: {
    ex_dividend_day: number;
    missing_fallback_day: number;
    volume_anomaly_day: number;
  };
  checkpoints: Array<{
    t_day_index: number;
    t_date: string;
    visible_min_date: string;
    visible_max_date: string;
    execution_date: string | null;
    visible_row_count: number;
    masked_future_count: number;
    raw_close_t: number;
    adj_close_t: number;
    rolling_zscore_t: number;
    bsr_conc_t: number;
    passive_sell_exhaustion_t: number;
  }>;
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
      anomalies_intercepted: number;
      fallback_recoveries: number;
      anti_lookahead_verified: boolean;
      synthetic_mode: boolean;
    };
    audit_logs: AuditLog[];
  };
  pit_snapshots: Record<string, PitSnapshot>;
  operator_series: Record<string, TickerOperatorSeries>;
}
