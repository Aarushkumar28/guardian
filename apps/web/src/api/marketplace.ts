import type { StressRow } from "./paper";
import { request } from "./client";
import { ONE } from "../constants";

export type Strategy = {
  strategy_id: string;
  strategy_version: string;
  name: string;
  source_type: string;
  instrument: string;
  resolution: string;
  indicator: string;
  entry: string;
  exit: string;
  sizing: string;
  warmup_bars: number;
  category: string;
  backtest?: PreviousRun | null;
  subscribed?: boolean;
  creator?: string;
};

export type MarketData = {
  id: string;
  exchange: string;
  request: { start: number; end: number };
  finalized_end: number;
  observations: number;
  expected: number;
  validation_failures: number;
  missing: [number, number][];
  retrieved_at: string;
  contract: {
    multiplier: number;
    lot: number;
    tick: number;
    settlement: string;
  };
};

export type BacktestConfig = Record<string, number> & {
  initial_capital: number;
  allocation: number;
  fee_bps: number;
  slippage_bps: number;
};

export type BacktestInput = {
  dataset_id: string;
  start: number;
  end: number;
  config: BacktestConfig;
};

export type Metrics = {
  initial_equity: number;
  ending_equity: number;
  net_pnl: number;
  total_return: number;
  max_drawdown: number;
  completed_trades: number;
  win_rate: number | null;
  fees: number;
  slippage_cost: number;
  transaction_costs: number;
  realized_pnl: number;
  unrealized_pnl: number;
  exposure_seconds: number;
  exposure_fraction: number;
  return_observations: number;
  annualized_volatility: number | null;
  sharpe: number | null;
};

export type PreviousRun = {
  run_id: string;
  start: number;
  end: number;
  total_return: number;
  max_drawdown: number;
  dataset_id?: string;
  sparkline?: EquityPoint[];
};

export type Backtest = {
  run_id: string;
  start: number;
  end: number;
  counts: { equity: number };
  metrics: Metrics;
  return_frequency: string;
  funding: "excluded";
};

export type EquityPoint = { ts: number; equity: number };

export type Trade = {
  entry_ts: number;
  exit_ts: number;
  contracts: number;
  entry_price: number;
  exit_price: number;
  net_pnl: number;
};

export type Fill = {
  order_id: number;
  ts: number;
  side: "buy" | "sell";
  contracts: number;
  price: number;
  fee: number;
};

export const MARKET_UI = {
  maxChartPoints: 1440,
  isoMinuteEnd: 16,
  hourSeconds: 3600,
  hundredth: 0.01,
  percentDigits: 2,
};

export type FitIntent = {
  strategy_id: string;
  allocated_capital: number;
  config: BacktestConfig;
};

type FitAccount = {
  snapshot_id: string;
  allocated_capital: number;
  unallocated: number;
  can_reserve: boolean;
  limit: number;
  market_as_of: number | null;
};

export type BookFit = FitAccount &
  (
    | {
        status: "estimated";
        es_before: number;
        es_after: number;
        delta_usd: number;
        contracts: number;
        notional: number;
        stress?: StressRow[];
      }
    | {
        status:
          | "paper_session_required"
          | "paper_market_waiting"
          | "paper_quote_stale"
          | "market_not_in_session"
          | "below_minimum_lot"
          | "insufficient_stress_coverage";
      }
  );

export const marketplace = {
  subscriptionFit: (id: string, version?: string) =>
    request<{
      available: boolean;
      overlap_verdict: string;
      overlaps: Record<string, number>;
      before_bets: number | null;
      after_bets: number | null;
      strategy_count: number;
      shock_days: {
        day_end: number;
        current_pnl: number;
        candidate_pnl: number;
      }[];
      equal_risk_scale: number | null;
      equal_risk_added_es: number | null;
      risk_note: string | null;
      suggested_capital: number | null;
      suggested_pct: number | null;
      subscribe_capital?: number | null;
      max_capital?: number | null;
      sizing_note?: string;
      days: number;
      overlap_observations: number;
      recent_observations: number;
      recent_verdict: string | null;
      standalone_es: number | null;
      diversification_benefit: number | null;
      equal_risk_combined_es: number | null;
      before_es: number | null;
      after_es: number | null;
      recent_before_es: number | null;
      recent_after_es: number | null;
      windows: number;
      recent_windows: number;
      recent_window_note: string | null;
      window_note: string | null;
      budget_pct: number;
      end: number;
    }>(
      `/paper-portfolio/subscription-fit/${encodeURIComponent(id)}${version ? `?version=${encodeURIComponent(version)}` : ""}`,
      undefined,
      "GET",
    ),
  fits: (signal?: AbortSignal) =>
    request<{ items: Record<string, BookFit> }>(
      "/paper-portfolio/marketplace-fit",
      undefined,
      "GET",
      signal,
    ),
  fit: (body: FitIntent) =>
    request<BookFit>("/paper-portfolio/marketplace-fit", body),
  catalogue: (signal?: AbortSignal) =>
    request<{ items: Strategy[] }>("/marketplace", undefined, "GET", signal),
  detail: (id: string, signal?: AbortSignal) =>
    request<{
      strategy: Strategy;
      defaults: BacktestConfig;
      datasets: MarketData[];
      backtest?: PreviousRun | null;
    }>(`/marketplace/${encodeURIComponent(id)}`, undefined, "GET", signal),
  run: (id: string, body: BacktestInput) =>
    request<Backtest>(`/marketplace/${encodeURIComponent(id)}/backtests`, body),
  summary: (id: string) =>
    request<Backtest>(`/backtests/${encodeURIComponent(id)}`),
  equity: (id: string, stride: number) =>
    request<{ items: EquityPoint[] }>(
      `/backtests/${encodeURIComponent(id)}/equity?stride=${stride}`,
    ),
  trades: (id: string) =>
    request<{ items: Trade[]; fills: Fill[] }>(
      `/backtests/${encodeURIComponent(id)}/trades`,
    ),
};

export type Result = {
  run: Backtest;
  points: EquityPoint[];
  trades: Trade[];
  fills: Fill[];
  stride: number;
};

export async function fetchBacktestResult(run: Backtest): Promise<Result> {
  const stride = Math.max(
    ONE,
    Math.ceil(run.counts.equity / MARKET_UI.maxChartPoints),
  );
  const [equity, trades] = await Promise.all([
    marketplace.equity(run.run_id, stride),
    marketplace.trades(run.run_id),
  ]);
  return {
    run,
    points: equity.items,
    trades: trades.items,
    fills: trades.fills,
    stride,
  };
}
