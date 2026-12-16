import { useQuery } from "@tanstack/react-query";
import { liveMarketSelected, request } from "../api/client";
import type { PaperAccount, PaperInstance, PaperRisk } from "../api/paper";
import type { BacktestConfig, BookFit } from "../api/marketplace";

export type Page =
  "Markets" | "Marketplace" | "Build a bot" | "My strategies" | "Guardian";
export type Bar = {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
};
export type Asset = {
  price: number | null;
  change: number | null;
  candles: Bar[];
  raw_candles?: Bar[];
  spark: number[];
};
export type Frame = {
  as_of: number;
  scenario_curve?: { ts: number; value: number; drawdown: number }[];
  market_returns?: Record<string, number>;
  scenario?: string;
  start?: number;
  end?: number;
  fills?: number;
  signals?: number;
  risk_checkpoints?: { ts: number; es95: number; level: string }[];
  overlap_events?: {
    ts: number;
    instrument: string;
    strategies: number;
    gross: number;
  }[];
  risk_events?: { ts: number; loss: number }[];
  state: string;
  speed: number;
  observed: boolean;
  assets: Record<string, Asset>;
  account: PaperAccount;
  stopped?: PaperInstance[];
  instances: PaperInstance[];
  activity: {
    id: string;
    name: string;
    symbol: string;
    price: number;
    side: string;
    ts: number;
  }[];
};
export type Listing = {
  id: string;
  name: string;
  category: string;
  symbol: string;
  description: string;
  defaults: BacktestConfig;
  spark: { equity: number }[];
  return: number;
  max_drawdown?: number;
};
export type ReductionKind = "trim" | "close";
export type Cut = {
  kind: ReductionKind;
  snapshot_id: string;
  before: number;
  after: number;
  cuts: Record<string, number>;
  gross_before: number;
  gross_after: number;
  estimated_cost: number;
  reason?: string;

  percent?: number;
  target?: string;
  net_before: number;
  net_after: number;
  market_as_of?: number;
  marks?: Record<string, number>;
};
export type Receipt = {
  fills: {
    strategy?: string;
    order_id: number;
    contracts: number;
    price: number;
    fee: number;
    slippage_cost: number;
    ts: number;
  }[];
  actual_es: number;
  actual_gross: number;
  actual_net?: number;
  actual_cost?: number;
  entries_paused?: string[];
  executed_at?: number;
  proposal?: Cut;
  snapshot_id: string;
};
export type Research = {
  id: string;
  metrics: {
    total_return: number;
    max_drawdown: number;
    completed_trades: number;
    win_rate: number | null;
  };
  returns: number[];
  volatility: number | null;
  sharpe: number | null;
  equity: { ts: number; value: number }[];
};
export const experience = {
  reset: () => request<{ session_id: string }>("/experience/reset", {}),
  frame: (signal?: AbortSignal) =>
    request<Frame>("/experience/market", undefined, "GET", signal),
  control: (action: "play" | "pause" | "speed", speed?: number) =>
    request("/experience/control", { action, speed }),
  catalog: () => request<{ items: Listing[] }>("/experience/catalog"),
  guardian: () => request<GuardianSnapshot>("/experience/guardian"),
  history: () =>
    request<GuardianSnapshot>("/experience/guardian?full_history=true"),
  relationships: (
    method = "pearson",
    window = 30,
    left?: string,
    right?: string,
    minutes = 60,
    days = 7,
  ) =>
    request<Relationships>(
      "/experience/relationships?" +
        new URLSearchParams({
          method,
          ...(liveMarketSelected() ? { live_portfolio: "true" } : {}),
          window: String(window),
          minutes: String(minutes),
          days: String(days),
          ...(left && right ? { left, right } : {}),
        }),
    ),
  shock: (symbol: string, move: number, cut?: Cut, second?: number) =>
    request<{
      snapshot_id: string;
      pnl: number;
      rows: Record<string, number>;
      budget: number;
      exposure: number;
      remaining_equity: number;
      mark: number | null;
      mitigated_pnl: number | null;
    }>(
      "/experience/shock?" +
        new URLSearchParams({
          symbol,
          move: String(move),
          ...(cut ? { kind: cut.kind, revision: cut.snapshot_id } : {}),
          ...(cut?.percent ? { percent: String(cut.percent) } : {}),
          ...(cut?.target ? { target: cut.target } : {}),
          ...(second !== undefined ? { second_move: String(second) } : {}),
        }),
    ),
  shockPresets: () =>
    request<{ presets: Record<string, [number, number]> }>(
      "/experience/shock-presets",
    ),
  fit: (body: {
    strategy_id: string;
    version?: string;
    capital: number;
    config: Record<string, number>;
  }) =>
    request<
      BookFit & {
        composition?: {
          current: Record<string, number>;
          proposed: Record<string, number>;
        };
        hourly_volatility?: {
          before: number | null;
          after: number | null;
          count: number;
        };
        historical_relationships?: {
          name: string;
          value: number | null;
          count: number;
        }[];
      }
    >("/experience/fit", body),
  activate: (body: {
    strategy_id: string;
    version?: string;
    capital: number;
    config: Record<string, number>;
    request_id: string;
    snapshot_id: string;
  }) => request<PaperInstance>("/experience/activate", body),
  historicalStress: (day: number) =>
    request<{ rows: Record<string, number | null> }>(
      `/experience/historical-stress?day=${day}`,
    ),
  cutOptions: () =>
    request<{ snapshot_id: string; as_of: number | null; options: Cut[] }>(
      "/experience/reduction/options",
    ),
  previewCut: (revision: string, percent: number, target: string) =>
    request<{ suggestion: Cut | null }>(
      "/experience/reduction/quote?" +
        new URLSearchParams({
          revision,
          percent: String(percent),
          ...(target ? { target } : {}),
        }),
    ),
  approveCut: (cut: Cut) =>
    request<Receipt>("/experience/reduction/approve", {
      snapshot_id: cut.snapshot_id,
      kind: cut.kind,
      percent: cut.percent,
      target: cut.target,
    }),
  analytics: () =>
    request<{
      count: number;
      snapshot_id?: string;
      distribution: { start: number; body: number; tail: number }[];
    }>("/experience/analytics"),
  research: () =>
    request<{ items: Research[]; start: number; end: number }>(
      "/experience/research",
    ),
  audit: () => request<{ items: Receipt[] }>("/experience/reduction/audit"),
};
export function useFrame<T = Frame>(
  select?: (frame: Frame) => T,
  enabled = true,
) {
  return useQuery({
    queryKey: ["experience", "frame"],
    queryFn: ({ signal }) => experience.frame(signal),
    select,
    enabled,
    refetchInterval: 650,
    staleTime: 350,
  });
}
const usd = (digits: number) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
const dollars = usd(2);
const fractionalDollars = usd(4);
const percent = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: 1,
});
export const cash = (n: number) =>
  (n !== 0 && Math.abs(n) < 1 ? fractionalDollars : dollars).format(n);
export const pct = (n: number) => percent.format(n);
export const clock = (ts: number) =>
  new Date(ts * 1000).toISOString().slice(11, 16);
export const assetName = (symbol: string) => symbol.replace(/USD$/, "");

export type GuardianSnapshot = PaperRisk & {
  down_shocks: Record<string, number>;
  instances: PaperInstance[];
  names: Record<string, string>;
  curve: { ts: number; equity: number; drawdown: number }[];
  events: { ts: number; id: string; strategy: string; description: string }[];
};
export type Relationship = {
  left: string;
  right: string;
  value: number | null;
  count: number;
  reason: string | null;
  equity?: { ts: number; left: number; right: number }[];
  returns?: [number, number, number][];
  joint_losses?: number;
  downside?: { value: number | null; count: number };
  rolling?: [number, number | null][];
};
export type Relationships = {
  pairs: Relationship[];
  start: number;
  end: number;
  method: string;
  window: number;
};
