export type Level = "green" | "amber" | "red";
export interface Simulated {
  simulated: true;
}
export interface Health extends Simulated {
  warm: boolean;
  replay_loaded: boolean;
  kill_switch: boolean;
  enforcement_mode: string;
}
export interface Replay extends Simulated {
  run_id: string;
  preset: string;
  tick_index: number;
  status: "playing" | "paused";
  speed: number;
}
export interface Settings extends Simulated {
  kill_switch: boolean;
  kill_reason?: string;
  enforcement_mode: "off" | "suggest" | "auto";
  preauth_max_reduction_pct: number;
  paused_entries: string[];
}
export interface Usage {
  id: string;
  budget: number;
  used: number;
  utilisation: number;
  level?: Level;
}
export interface Strategy extends Usage {
  label: string;
  is_manual: boolean;
  allocation: number | null;
  allocation_note: string;
  position_count: number;
  gross_notional: number;
}
export interface Portfolio extends Simulated {
  positions?: {
    instrument: {
      symbol: string;
      underlying: string;
      kind: string;
      expiry: string | null;
    };
    size: number;
    strategy_id: string | null;
  }[];
  run_id: string;
  tick_index: number;
  ts: string;
  ladder_level: Level;
  book: {
    es95: number;
    var95: number;
    ci_low: number;
    ci_high: number;
    confidence: string;
    coverage_valid: boolean;
    coverage_note: string;
    k: number;
    warnings: Record<string, unknown>[];
  };
  strategies: Strategy[];
}
export interface Pair {
  a: string;
  b: string;
  method?: "empirical" | "structural";
  rho_calm: number;
  rho_stress: number;
  jump: number;
  rho_calm_ci: [number, number] | null;
  rho_stress_ci: [number, number] | null;
  jump_ci: [number, number] | null;
  n_calm: number | null;
  n_normal: number | null;
  n_stress: number | null;
  low_confidence: boolean | null;
  headline_eligible?: boolean;
  score: number;
  reason: string;
}
export interface Collisions extends Simulated {
  empirical: Pair[];
  structural: Pair[];
  structural_as_of: string;
  source_history_days: Record<string, number>;
}
export interface Shock extends Simulated {
  day: string;
  loss_without: number;
  loss_with: number;
}
export interface Preview extends Simulated {
  candidate_id: string;
  rank: number;
  allocation: number;
  es_before: number;
  es_after: number;
  delta_usd: number;
  delta_pct: number | null;
  pct_suppressed: boolean;
  collisions: Pair[];
  model_limitation: boolean;
  model_limitation_note: string;
  shock_replay: Shock[];
}
export interface Rank extends Simulated {
  items: Preview[];
}
export interface LeadTime {
  episode_start: string;
  peak_loss_day: string;
  amber: { ts: string; hours_before_peak_close: number } | null;
  red: { ts: string; hours_before_peak_close: number } | null;
}
export interface Budget extends Simulated {
  multiplier: number;
  total_budget: number;
  strategies: Usage[];
  lead_time: LeadTime[];
  lead_time_note: string;
}
export interface Order extends Simulated {
  id: string;
  client_order_id: string;
  strategy_id: string;
  symbol: string;
  side: string;
  size: number;
  filled_size: number;
  price: number;
  reduce_only: boolean;
  status: string;
  position_before: number;
  position_after: number;
  reconciled: boolean;
}
export interface Intervention extends Simulated {
  id: string;
  run_id: string;
  tick_index: number;
  kind: string;
  strategy_id: string;
  status: string;
  level: Level;
  explanation: string;
  explanation_source: string;
  facts: Record<string, unknown>;
  decision_note: string;
  order_ids?: string[];
  after_action?: {
    es95: number;
    level: Level;
    scope: string;
    strategies: Usage[];
  };
}
export interface Items<T> extends Simulated {
  items: T[];
}
export interface AuditEvent extends Simulated {
  id: number;
  ts: string;
  tick_index: number;
  type: string;
  actor: string;
  rule_id: string;
  payload: Record<string, unknown>;
  hash: string;
  prev_hash: string;
}
export interface Verification extends Simulated {
  valid: boolean;
  count: number;
  head_hash?: string;
  broken_at?: number;
}
export interface Tick {
  run_id: string;
  tick_index: number;
  timestamp?: string;
  es95: number;
  ladder_level: Level;
}
export interface StreamEvent extends Simulated {
  seq: number;
  type: string;
  ts: string;
  payload: Record<string, unknown>;
}

export interface PricePoint {
  simulated: true;
  tick_index: number;
  ts: string;
  price: number;
  daily_point: boolean;
}
export interface Prices extends Simulated {
  items: PricePoint[];
  caption: string;
  step_hours: number;
  series_kind: "line";
}
export interface PaperInput {
  symbol: string;
  side: "buy" | "sell";
  size: number;
  run_id: string;
  tick_index: number;
  idempotency_key: string;
  confirm_override: boolean;
}
export interface PreflightResult extends Simulated {
  advisory: true;
  forwarded: false;
  run_id: string;
  tick_index: number;
  ts: string;
  symbol: string;
  side: "buy" | "sell";
  requested_size: number;
  verdict: "fits" | "too_big" | "blocked";
  reason_code: string;
  es_before: number;
  es_after: number | null;
  delta_usd: number | null;
  percent: number | null;
  pct_suppressed: boolean;
  largest_fitting_size: number;
  coverage_valid: boolean;
  confidence: string;
  overlap: {
    strategy_id: string;
    structural: Pair;
    empirical: null;
    n_calm: null;
    n_normal: null;
    n_stress: null;
    n_unit: "days";
  }[];
  limit_usage_before: {
    strategy_id: string;
    used_usd: number;
    limit_usd: number;
    utilisation: number;
  }[];
  limit_usage_after:
    | {
        strategy_id: string;
        used_usd: number;
        limit_usd: number;
        utilisation: number;
      }[]
    | null;
  ladder_before: string;
  ladder_after: string | null;
}
export interface PaperEntry extends Simulated {
  id: string;
  run_id: string;
  tick_index: number;
  ts: string;
  symbol: string;
  side: "buy" | "sell";
  size: number;
  fill_price: number;
  override: boolean;
  after_trade: { es95: number; note: string };
}
