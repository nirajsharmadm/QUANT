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
