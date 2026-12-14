import { request } from "./client";

export type PaperDataset = {
  id: string;
  request: { start: number; end: number };
  finalized_end: number;
  observations: number;
  exchange: string;
};

export type PaperExecution = "historical_paper_replay" | "live_paper";

type SessionFields = {
  id: string;
  start: number;
  cursor: number;
  status: "paused" | "playing" | "completed" | "archived";
  speed: number;
  datasets: Record<string, string>;
  market: Record<string, { close: number }> | null;
  last_error: string | null;
};

export type HistoricalPaperSession = SessionFields & {
  execution_mode: "historical_paper_replay";
  end: number;
};
export type LivePaperSession = SessionFields & {
  execution_mode: "live_paper";
  end: null;
};
export type PaperSession = HistoricalPaperSession | LivePaperSession;

export type LiveFeedState = {
  enabled: boolean;
  session_id: string | null;
  state:
    | "disabled"
    | "idle"
    | "connecting"
    | "connected"
    | "gap"
    | "data_unavailable"
    | "reconnecting"
    | "recovering";
  missing_candle_open: number | null;
};

export type LiveMarket = LiveFeedState & {
  as_of: number | null;
  prices: Record<string, number>;
  series: Record<string, { ts: number; value: number }[]>;
};

export type PaperMark = {
  ts: number;
  equity: number;
  realized_pnl: number;
  unrealized_pnl: number;
  contracts: number;
  close: number;
  exposure_notional: number;
  periodic_return: number | null;
};

export type PaperInstance = {
  strategy_id?: string;
  execution_mode: PaperExecution;
  id: string;
  strategy_instance_id: string;
  name: string;
  source_type: string;
  instrument: string;
  status: "subscribed" | "running" | "paused" | "stopping" | "stopped";
  allocated_capital: number;
  released: boolean;
  latest: PaperMark | null;
  config: Record<string, number>;
  last_evaluated: number | null;
  last_action?: string;
  latest_signal: { side: string; ts: number } | null;
};

export type PaperDetail = {
  instance: PaperInstance;
  session: PaperSession | null;
  equity: PaperMark[];
  lifecycle: {
    ts: number | null;
    action: string;
    status: string;
    policy: string | null;
  }[];
  orders: {
    ts: number;
    side: string;
    status: string;
    id: number;
    eligible_open_ts?: number;
  }[];
  signals: { ts: number; side: string }[];
  fills: {
    ts: number;
    order_id: number;
    contracts: number;
    side: string;
    price: number;
    fee: number;
    recorded_at?: number;
  }[];
  costs: { fees: number; slippage: number };
  return_observation_count: number;
};

export type PaperAccount = {
  execution_mode: PaperExecution;
  equity: number;
  initial_capital: number;
  unallocated: number;
  allocated_capital: number;
  active_strategy_equity: number;
  realized_pnl: number;
  unrealized_pnl: number;
  fees: number;
  transaction_costs: number;
  active_strategies: number;
  manual_reserved?: number;
  manual_equity?: number;
  positions: {
    strategy_instance_id: string;
    name: string;
    strategy_id?: string;
    instrument: string;
    contracts: number;
    notional: number;
    unrealized_pnl: number;
  }[];
};

export type ManualIntent = {
  symbol: "BTCUSD" | "ETHUSD";
  side: "buy" | "sell";
  contracts: number;
};

export type StressRow = {
  label: string;
  pnl_before: number;
  pnl_after: number;
  strategy_pnl: Record<string, number>;
};

export type Exposure = {
  strategy_id: string;
  by_underlying: Record<
    string,
    {
      dollar_delta: number;
      dollar_gamma: number;
      dollar_vega: number;
      theta: number;
    }
  >;
};

export type HistoricalShocks = {
  rows: {
    date: string;
    spot_return: number;
    trend_pnl: number;
    options_pnl: number;
  }[];
  capital: number;
  trend_better_days: number;
  trend_worst_pnl: number | null;
  options_worst_pnl: number | null;
};

export type PaperRisk = {
  session_id?: string | null;
  snapshot_id: string;
  fill_count: number;
  account: PaperAccount;
  market_as_of: number | null;
  quote_status: string | null;
  quotes: Partial<Record<ManualIntent["symbol"], number>>;
  execution_mode?: PaperExecution | null;
  drawdown?: number | null;
  report: {
    es95: number;
    var95: number;

    ci_low: number;
    ci_high: number;
    contributions: Record<string, number>;
    confidence: string;
  } | null;
  ladder_level: string | null;
  budget: number;
  horizon_days: number;
  exposures?: Exposure[];
  overlap?: {
    left: string;
    right: string;
    overlap: number;
    short_volatility: boolean;
    factors?: Record<string, number | null>;
  }[];
};

export type ManualCheck = {
  multiplier?:number; order_notional?:number; resulting_contracts?:number;
  snapshot_id: string;
  es_before: number;
  es_after: number;
  delta_usd: number;
  delta_pct: number | null;
  needs_override: boolean;
  stress?: StressRow[];
  fill_price: number;
  fee: number;
};

export type ManualReceipt = ManualIntent & {
  id: string;
  fill_price: number;
  fee: number;
  ts: number;
  after_trade_es95: number;
};

export const PAPER_QUERY = ["historical-paper"] as const;
export const PAPER_UI = {
  riskPollMs: 5_000,
  currencyDigits: 2,
  feeDigits: 4,
  speeds: [1, 10, 30, 60],
  historyRows: 50,
  dayBars: 288,
  candleSeconds: 300,
};

export const paperApi = {
  historicalShocks: (signal?: AbortSignal) =>
    request<HistoricalShocks>(
      "/paper-portfolio/historical-shocks",
      undefined,
      "GET",
      signal,
    ),
  risk: (signal?: AbortSignal) =>
    request<PaperRisk>("/paper-portfolio/risk", undefined, "GET", signal),
  manualPreflight: (body: ManualIntent) =>
    request<ManualCheck>("/paper-portfolio/preflight", body),
  manualFills: (signal?: AbortSignal) =>
    request<{ items: ManualReceipt[] }>(
      "/paper-portfolio/orders",
      undefined,
      "GET",
      signal,
    ),
  manualOrder: (
    body: ManualIntent & {
      snapshot_id: string;
      idempotency_key: string;
      confirm_override: boolean;
    },
  ) => request<ManualReceipt>("/paper-portfolio/orders", body),
  subscriptions: (signal?: AbortSignal) =>
    request<{ items: PaperInstance[] }>(
      "/historical-paper/subscriptions",
      undefined,
      "GET",
      signal,
    ),
  subscribe: (body: {
    strategy_id: string;
    allocated_capital: number;
    config: Record<string, number>;
    request_id: string;
  }) => request<PaperInstance>("/historical-paper/subscriptions", body),
  liveMarket: (signal?: AbortSignal) =>
    request<LiveMarket>("/live-paper/market", undefined, "GET", signal),
  liveStatus: (signal?: AbortSignal) =>
    request<LiveFeedState>("/live-paper/status", undefined, "GET", signal),
  startLive: () =>
    request<LivePaperSession>("/live-paper/session", undefined, "POST"),
  session: (signal?: AbortSignal) =>
    request<PaperSession | { id: null }>(
      "/historical-paper/session",
      undefined,
      "GET",
      signal,
    ),
  datasets: (signal?: AbortSignal) =>
    request<{ items: Record<string, PaperDataset[]> }>(
      "/historical-paper/datasets",
      undefined,
      "GET",
      signal,
    ),
  startSession: (body: {
    datasets: Record<string, string>;
    start: number;
    end: number;
  }) => request<PaperSession>("/historical-paper/sessions", body),
  sessionControl: (
    id: string,
    action: "play" | "pause" | "step" | "speed",
    options: { cursor?: number; count?: number; speed?: number } = {},
  ) =>
    request<PaperSession>("/historical-paper/session/control", {
      session_id: id,
      action,
      ...options,
    }),
  strategyControl: (
    id: string,
    action: "start" | "pause" | "resume" | "stop",
    policy?: "retain" | "close",
  ) =>
    request<PaperInstance>(
      `/historical-paper/subscriptions/${encodeURIComponent(id)}/control`,
      { action, policy },
    ),
  account: (signal?: AbortSignal) =>
    request<PaperAccount>(
      "/historical-paper/account",
      undefined,
      "GET",
      signal,
    ),
  detail: (id: string, signal?: AbortSignal) =>
    request<PaperDetail>(
      `/historical-paper/subscriptions/${encodeURIComponent(id)}`,
      undefined,
      "GET",
      signal,
    ),
};
