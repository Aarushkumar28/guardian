import type { BookFit } from "./marketplace";
import { request } from "./client";
import type { Backtest, MarketData } from "./marketplace";

export type IndicatorKind =
  "close" | "ema" | "sma" | "rsi" | "momentum" | "bollinger";
export type Operator = "crosses_above" | "crosses_below" | "above" | "below";
export type IndicatorRule = {
  id: string;
  kind: IndicatorKind;
  period: number | null;
  band?: "lower" | "middle" | "upper" | null;
  deviations?: number | null;
};
export type Condition = {
  left: string;
  operator: Operator;
  right: string | number;
};
export type BotConfig = {
  schema_version: number;
  name: string;
  description: string;
  instrument: "BTCUSD" | "ETHUSD";
  timeframe: "5m";
  indicators: IndicatorRule[];
  entry: Condition;
  exit: Condition;
  execution: {
    initial_capital: number;
    allocation: number;
    fee_bps: number;
    slippage_bps: number;
  };
};
export type BotVersion = {
  strategy_version: string;
  name: string;
  instrument: string;
  configuration_hash: string;
  source_type: "CUSTOM";
  configuration: BotConfig;
};
export type BotDraft = {
  strategy_id: string;
  draft: BotConfig;
  versions: BotVersion[];
  updated_at: string;
};
export type Validation = {
  valid: boolean;
  errors: { field: string; message: string }[];
  warmup_bars?: number;
  rules?: { entry: string; exit: string };
  definition?: BotVersion;
};
const path = (id: string) => `/trading-bot/${encodeURIComponent(id)}`;
const versionPath = (id: string, version: string) =>
  `${path(id)}/versions/${encodeURIComponent(version)}`;

export const botApi = {
  list: (signal?: AbortSignal) =>
    request<{ items: BotDraft[] }>("/trading-bot", undefined, "GET", signal),
  templates: (signal?: AbortSignal) =>
    request<{ templates: Record<string, BotConfig> }>(
      "/trading-bot/templates",
      undefined,
      "GET",
      signal,
    ),
  save: (id: string | null, config: BotConfig) =>
    request<BotDraft>(
      id ? path(id) : "/trading-bot",
      config,
      id ? "PUT" : "POST",
    ),
  validate: (config: BotConfig) =>
    request<Validation>("/trading-bot/validate", config),
  publish: (id: string) => request<Validation>(`${path(id)}/versions`, {}),
  datasets: (id: string, version: string, signal?: AbortSignal) =>
    request<{ items: MarketData[] }>(
      `${versionPath(id, version)}/datasets`,
      undefined,
      "GET",
      signal,
    ),
  run: (
    id: string,
    version: string,
    input: { dataset_id: string; start: number; end: number },
  ) => request<Backtest>(`${versionPath(id, version)}/backtests`, input),
  fit: (id: string, version: string, allocated_capital: number) =>
    request<BookFit>(`/trading-bot/${id}/versions/${version}/fit`, { allocated_capital }),
  activate: (
    id: string,
    version: string,
    input: {
      allocated_capital: number;
      session_id: string;
      request_id: string;
    },
  ) =>
    request<{ id: string; status: string }>(
      `${versionPath(id, version)}/activate`,
      input,
    ),
};
export const BOT_UI = {
  indicatorLimit: 8,
  defaultPeriod: 20,
  defaultDeviations: 2,
  minCash: 1,
  nameLength: 80,
  descriptionLength: 400,
};
