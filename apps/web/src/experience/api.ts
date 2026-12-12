import { useQuery } from "@tanstack/react-query";
import { request } from "../api/client";
import type { PaperAccount, PaperInstance } from "../api/paper";
import type { BacktestConfig } from "../api/marketplace";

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
  price: number;
  change: number;
  candles: Bar[];
  spark: number[];
};
type Frame = {
  as_of: number;
  state: string;
  speed: number;
  observed: boolean;
  assets: Record<string, Asset>;
  account: PaperAccount;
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
};
export type Cut = {
  snapshot_id: string;
  before: number;
  after: number;
  cuts: Record<string, number>;
};
export const experience = {
  frame: (signal?: AbortSignal) =>
    request<Frame>("/experience/market", undefined, "GET", signal),
  control: (action: "play" | "pause" | "speed", speed?: number) =>
    request("/experience/control", { action, speed }),
  catalog: () => request<{ items: Listing[] }>("/experience/catalog"),
  relationships: () =>
    request<{
      pairs: {
        left: string;
        right: string;
        value: number | null;
        count: number;
      }[];
    }>("/experience/relationships"),
  activate: (body: {
    strategy_id: string;
    version?: string;
    capital: number;
    config: Record<string, number>;
    request_id: string;
    snapshot_id: string;
  }) => request<PaperInstance>("/experience/activate", body),
  previewCut: () =>
    request<{ suggestion: Cut | null }>("/experience/reduction/preview", {}),
  approveCut: (snapshot_id: string) =>
    request<{ fills: unknown[] }>("/experience/reduction/approve", {
      snapshot_id,
    }),
};
export function useFrame() {
  return useQuery({
    queryKey: ["experience", "frame"],
    queryFn: ({ signal }) => experience.frame(signal),
    refetchInterval: 650,
    staleTime: 350,
  });
}
export const cash = (n: number) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: n < 1 && n > 0 ? 4 : 2,
    maximumFractionDigits: n < 1 && n > 0 ? 4 : 2,
  }).format(n);
export const pct = (n: number) =>
  new Intl.NumberFormat("en-US", {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(n);
export const clock = (ts: number) =>
  new Date(ts * 1000).toISOString().slice(11, 16);
export const assetName = (symbol: string) => symbol.replace(/USD$/, "");
