export interface RiskConfig {
  initial_capital_inr: number;
  mode: string;
  data_provider: string;
  risk_free_rate: number;
  max_daily_loss_pct: number;
  max_drawdown_limit_pct: number;
  max_single_position_pct: number;
  max_sector_exposure_pct: number;
  max_portfolio_var_99_pct: number;
  default_risk_per_trade_pct: number;
  slippage_bps: number;
  require_approval: boolean;
}

export interface Quote {
  symbol: string;
  ltp: number;
  prev_close: number;
  open: number;
  high: number;
  low: number;
  volume: number;
  change: number;
  change_pct: number;
  timestamp: string;
  source: string;
}

export interface Position {
  symbol: string;
  name: string;
  sector: string;
  segment: string;
  quantity: number;
  avg_price: number;
  ltp: number;
  market_value: number;
  weight_pct: number;
  unrealized_pnl: number;
  unrealized_pnl_pct: number;
  day_pnl: number;
  beta: number;
  component_var_pct: number;
  stop_loss: number | null;
  target: number | null;
}

export interface CostBreakdown {
  turnover: number;
  brokerage: number;
  stt: number;
  exchange_txn: number;
  sebi_fee: number;
  stamp_duty: number;
  gst: number;
  dp_charges?: number;
  slippage: number;
  total_charges: number;
  total_bps: number;
}

export interface RiskCheckItem {
  rule: string;
  passed: boolean;
  detail: string;
  severity: string;
}

export interface Order {
  order_id: string;
  symbol: string;
  side: 'BUY' | 'SELL';
  segment: string;
  quantity: number;
  order_type: string;
  price: number;
  estimated_value: number;
  status: 'PENDING_APPROVAL' | 'FILLED' | 'REJECTED' | 'CANCELLED';
  rationale: string;
  stop_loss: number | null;
  target: number | null;
  cost_breakdown: CostBreakdown | null;
  risk_checks: RiskCheckItem[];
  created_at: string;
  rejection_reason: string | null;
}

export interface Signal {
  signal_id: string;
  symbol: string;
  name: string;
  sector: string;
  segment: string;
  action: string;
  horizon: string;
  composite_score: number;
  momentum_score: number;
  mean_reversion_score: number;
  trend_score: number;
  quality_vol_score: number;
  ltp: number;
  entry: number;
  stop_loss: number;
  target: number;
  risk_reward: number;
  rsi_14: number;
  atr_14: number;
  z_score_20: number;
  suggested_qty: number;
  confidence_pct: number;
  regime_aligned: boolean;
  rationale: string;
  conviction_tier?: string;
  gates_passed?: number;
  gates_total?: number;
  win_prob_pct?: number;
  expected_value_inr?: number;
  estimated_cost_inr?: number;
  target_after_cost_inr?: number;
  risk_inr?: number;
  affordable_10k?: boolean;
  supertrend_dir?: string;
  adx_14?: number;
  macd_hist?: number;
  whatsapp_trigger?: boolean;
  filter_reasons?: string[];
}

export interface RegimeState {
  label: string;
  display_name: string;
  confidence_pct: number;
  nifty_level: number;
  nifty_trend_20_50_pct: number;
  realized_vol_20d_pct: number;
  india_vix: number;
  market_breadth_pct: number;
  recommended_exposure_pct: number;
  strategy_bias: string;
  description: string;
}

export interface StressScenario {
  id: string;
  name: string;
  category: string;
  description: string;
  nifty_shock_pct: number;
  vix_shock_pts: number;
  rate_shock_bps: number;
  portfolio_impact_inr: number;
  portfolio_impact_pct: number;
  worst_position: string;
  worst_position_impact_inr: number;
  best_hedge: string;
  best_hedge_impact_inr: number;
  survival_status: string;
  probability_tier?: string;
  duration_est?: string;
  affected_sectors?: string[];
  beneficiary_sectors?: string[];
  historical_analog?: string;
  playbook?: string;
}

export interface RiskSnapshot {
  nav_inr: number;
  cash_inr: number;
  invested_inr: number;
  gross_exposure_pct: number;
  realized_pnl_inr: number;
  unrealized_pnl_inr: number;
  total_pnl_inr: number;
  total_pnl_pct: number;
  day_pnl_inr: number;
  day_pnl_pct: number;
  var_95_1d_inr: number;
  var_95_1d_pct: number;
  var_99_1d_inr: number;
  var_99_1d_pct: number;
  var_99_mc_inr: number;
  var_99_mc_pct: number;
  cvar_99_1d_inr: number;
  cvar_99_1d_pct: number;
  var_99_10d_inr: number;
  portfolio_vol_ann_pct: number;
  portfolio_beta: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  calmar_ratio: number;
  max_drawdown_pct: number;
  current_drawdown_pct: number;
  diversification_ratio: number;
  sector_exposures: Record<string, number>;
  factor_exposures: Record<string, number>;
  circuit_breaker_triggered: boolean;
  alerts: string[];
}

export interface BrokerInfo {
  id: string;
  name: string;
  status: string;
  configured?: boolean;
  cost: string;
  env_vars: string;
  missing_env_vars?: string[];
  notes: string;
}

export interface MarketSession {
  exchange: string;
  status: string;
  label: string;
  is_open: boolean;
  ist_time: string;
  weekday: string;
}

export interface DataStatus {
  provider: string;
  source_label: string;
  live_count: number;
  simulated_count: number;
  total_symbols: number;
  india_vix: number;
  last_synced_ist: string | null;
  last_bar_date: string | null;
  last_error: string | null;
  market_session: MarketSession;
}

export interface StorageStats {
  engine: string;
  db_file: string;
  size_kb: number;
  counts: {
    holdings: number;
    orders: number;
    equity_points: number;
    signal_journal: number;
    alerts?: number;
  };
}

export interface AlertChannel {
  id: string;
  name: string;
  configured: boolean;
  cost: string;
  env_vars: string;
}

export interface AlertStatus {
  cost: string;
  priority_channel?: string;
  whatsapp_mode?: string;
  whatsapp_numbers_masked?: string[];
  whatsapp_count?: number;
  only_a_plus?: boolean;
  min_signal_score: number;
  cooldown_minutes: number;
  channels: AlertChannel[];
}

export interface AlertHistoryEntry {
  id: number;
  fired_at_ist: string;
  level: string;
  category: string;
  title: string;
  message: string;
  symbol: string | null;
  channels: string;
  delivered_ok: boolean;
  wa_link?: string | null;
}

export interface ExitTrigger {
  symbol: string;
  trigger_type: string;
  urgency: string;
  recommended_action: string;
  ltp: number;
  level: number;
  pnl_pct: number;
  message: string;
  whatsapp_priority: boolean;
}

export interface PrivacyStatus {
  local_only_binding: boolean;
  bind_host: string;
  pin_lock_enabled: boolean;
  secrets_storage: string;
  database_storage: string;
}

export interface GlobalPreviewSymbol {
  symbol: string;
  yahoo_symbol: string;
  name: string;
  market: string;
  currency: string;
  sector: string;
}

export interface SignalJournalEntry {
  id: number;
  logged_at_ist: string;
  regime_label: string;
  symbol: string;
  action: string;
  composite_score: number;
  ltp: number;
  entry: number;
  stop_loss: number;
  target: number;
  risk_reward: number;
  confidence_pct: number;
  rationale: string;
}

export interface DashboardPayload {
  timestamp_ist: string;
  data_source: string;
  mode: string;
  config: RiskConfig;
  regime: RegimeState;
  risk: RiskSnapshot;
  positions: Position[];
  quotes: Record<string, Quote>;
  signals: Signal[];
  exit_triggers?: ExitTrigger[];
  stress_tests: StressScenario[];
  correlation: { symbols: string[]; matrix: number[][] };
  equity_curve: { idx: number; nav_inr: number }[];
  pending_orders: Order[];
  orders: Order[];
  alerts: { id: string; level: string; title: string; message: string; symbol?: string }[];
  brokers: BrokerInfo[];
  data_status?: DataStatus;
  market_session?: MarketSession;
  storage?: StorageStats;
  signal_journal?: SignalJournalEntry[];
  alert_status?: AlertStatus;
  alert_history?: AlertHistoryEntry[];
  privacy?: PrivacyStatus;
  global_preview?: GlobalPreviewSymbol[];
  iv_metrics?: { india_vix: number; iv_rank: number; iv_percentile: number; vix_52w_low: number; vix_52w_high: number };
  us_session?: MarketSession;
  auto_scanner?: { enabled: boolean; interval_sec: number; runs: number; last_run_ist: string | null };
  broker_safety?: { dry_run: boolean; max_live_order_inr: number; idempotency_enabled: boolean };
  macro_events?: { event: string; date: string; days_away: string; impact: string; guidance: string }[];
  journal_stats?: {
    total_filled_orders: number;
    closed_round_trips: number;
    win_rate_pct: number;
    profit_factor: number;
    realized_net_pnl_inr: number;
    total_fees_paid_inr: number;
    by_sector: { sector: string; pnl_inr: number }[];
    monthly_pnl: { month: string; pnl_inr: number }[];
    round_trips: { symbol: string; sector: string; qty: number; entry: number; exit: number; fees_inr: number; net_pnl_inr: number; closed_at: string }[];
  };
}

export interface IndicatorPoint {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema9: number;
  ema21: number;
  ema50: number;
  ema200: number;
  supertrend: number;
  st_dir: number;
  bb_upper: number;
  bb_lower: number;
  vwap: number;
  rsi: number;
  macd: number;
  macd_signal: number;
  macd_hist: number;
  stoch_k: number;
  adx: number;
}

export interface IndicatorResponse {
  symbol: string;
  ltp: number;
  verdict: string;
  summary: {
    moving_averages: { buy: number; neutral: number; sell: number };
    oscillators: { buy: number; neutral: number; sell: number };
    total_buy: number;
    total_neutral: number;
    total_sell: number;
  };
  latest: Record<string, number | string | boolean>;
  pivots: {
    standard: { pp: number; r1: number; r2: number; r3: number; s1: number; s2: number; s3: number };
    camarilla: { r4: number; r3: number; s3: number; s4: number };
  };
  support_resistance: {
    support_20d: number;
    resistance_20d: number;
    high_52w: number;
    low_52w: number;
    dist_from_52w_high_pct: number;
  };
  patterns: { name: string; bias: string; meaning: string }[];
  series: IndicatorPoint[];
}

export interface DepthLevel {
  level: number;
  price: number;
  qty: number;
  orders: number;
}

export interface DepthResponse {
  symbol: string;
  ltp: number;
  spread: number;
  total_bid_qty: number;
  total_ask_qty: number;
  imbalance_pct: number;
  pressure: string;
  bids: DepthLevel[];
  asks: DepthLevel[];
}

export interface CostPreviewResponse {
  symbol: string;
  segment: string;
  price: number;
  quantity: number;
  side_cost: CostBreakdown;
  round_trip_total_inr: number;
  breakeven_move_pct: number;
}

export interface OptionChainRow {
  strike: number;
  is_atm: boolean;
  ce_iv_pct: number;
  ce_oi: number;
  ce_price: number;
  ce_delta: number;
  ce_gamma: number;
  ce_theta: number;
  ce_vega: number;
  pe_iv_pct: number;
  pe_oi: number;
  pe_price: number;
  pe_delta: number;
  pe_gamma: number;
  pe_theta: number;
  pe_vega: number;
}

export interface OptionSkewPoint {
  strike: number;
  ce_iv_pct: number;
  pe_iv_pct: number;
  iv_skew_pct: number;
  ce_oi_lakhs: number;
  pe_oi_lakhs: number;
}

export interface OptionChainResponse {
  symbol: string;
  spot: number;
  atm_strike: number;
  max_pain_strike?: number;
  lot_size: number;
  days_to_expiry: number;
  base_iv_pct: number;
  pcr_oi: number;
  skew_series?: OptionSkewPoint[];
  chain: OptionChainRow[];
}

export interface IntradayScannerRow {
  symbol: string;
  name: string;
  sector: string;
  ltp: number;
  day_change_pct: number;
  ret_5d_pct: number;
  z_score_20: number;
  atr_pct: number;
  vol_ratio_5_20: number;
  range_expansion: number;
  setup: string;
  bias: string;
  heat_score: number;
}

export interface PayoffResponse {
  spot: number;
  lot_size: number;
  max_profit_inr: number;
  max_loss_inr: number;
  breakevens: number[];
  net_greeks: { delta: number; gamma: number; theta_per_day: number; vega_per_1pct: number };
  curve: { underlying: number; pnl_inr: number }[];
}

export interface OptimizerResponse {
  method: string;
  expected_return_pct: number;
  expected_vol_pct: number;
  expected_sharpe: number;
  allocations: {
    symbol: string;
    name: string;
    sector: string;
    weight_pct: number;
    risk_contribution_pct: number;
    expected_return_pct: number;
    annual_vol_pct: number;
  }[];
}

export interface BacktestResponse {
  strategy: string;
  lookback: number;
  top_n: number;
  initial_capital_inr: number;
  final_equity_inr: number;
  benchmark_final_inr: number;
  total_return_pct: number;
  cagr_pct: number;
  benchmark_cagr_pct: number;
  alpha_pct: number;
  annual_vol_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  calmar_ratio: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  total_costs_inr: number;
  trade_count: number;
  curve: { date: string; strategy_inr: number; benchmark_inr: number; drawdown_pct: number }[];
}
