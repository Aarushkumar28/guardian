import { request } from "./client";

export type Mode = "backtest" | "paper" | "live" | "asset";
export type Method = "pearson" | "spearman";
export type Frequency = "5m" | "1h" | "1d";
export type CompareSeed = {
  mode: Exclude<Mode, "asset">;
  id: string;
  otherId?: string;
};
export type Candidate = {
  id: string;
  name: string;
  source: string;
  instrument: string;
  available: number;
  strategy_id?: string;
  version?: string;
  start: number | null;
  end: number | null;
  status?: string;
  session_id?: string | null;
};
export type AnalysisInput = {
  mode: Mode;
  frequency: Frequency;
  days: number | null;
  method: Method;
  rolling_window: number;
  ids: string[];
};
export type Coefficient = {
  value: number | null;
  count: number;
  reason: string | null;
};
export type Exposure = {
  available: boolean;
  observations?: number;
  as_of?: number;
  shared_instruments?: string[];
  signed_notional?: number[];
  notional_to_equity?: (number | null)[];
  direction?: string[];
  exposed_seconds?: number[];
  simultaneous_seconds?: number;
  simultaneous_losses?: number;
  same_direction_observations?: number;
  underlying_gross_share?: Record<string, number>;
};
export type Pair = {
  mode: Mode;
  frequency: Frequency;
  strategies: Candidate[];
  pearson: Coefficient;
  effective_bets?: number | null;
  spearman: Coefficient;
  count: number;
  required: number;
  expected: number;
  coverage: number | null;
  start: number | null;
  end: number | null;
  rolling_window: number;
  normalized_equity: { ts: number; left: number; right: number }[];
  rolling: [number, number | null][];
  exposure: Exposure;
};
export type Matrix = {
  strategies: Candidate[];
  matrix: Coefficient[][];
  common_observations?: number;
  effective_bets?: number | null;
};
export const intelligence = {
  eligible: (mode: Mode, signal?: AbortSignal) =>
    request<{ items: Candidate[] }>(
      `/intelligence/eligible?mode=${mode}`,
      undefined,
      "GET",
      signal,
    ),
  pair: (input: AnalysisInput, signal?: AbortSignal) =>
    request<Pair>("/intelligence/pair", input, "POST", signal),
  matrix: (input: AnalysisInput, signal?: AbortSignal) =>
    request<Matrix>("/intelligence/matrix", input, "POST", signal),
};
export const INTELLIGENCE_UI = {
  windows: [7, 30, 90],
  defaultDays: 30,
  pairSize: 2,
  shortId: 8,
  matrixLimit: 8,
  matrixDefault: 4,
  hours: 3600,
  rolling5m: [24, 72, 288],
  rollingHourly: [24, 72, 168],
  rollingDaily: [7, 14, 30],
};
