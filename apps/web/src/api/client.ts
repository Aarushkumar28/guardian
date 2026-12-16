import type {
  AuditEvent,
  Prices,
  PreflightResult,
  PaperInput,
  PaperEntry,
  Budget,
  Collisions,
  Health,
  Intervention,
  Items,
  Order,
  Portfolio,
  Rank,
  Replay,
  Settings,
  Verification,
} from "./types";

export class ApiError extends Error {
  constructor(
    public code: string,
    public status: number,
  ) {
    super(code);
    this.name = "ApiError";
  }
}
export function liveMarketSelected(): boolean {
  return new URLSearchParams(window.location.search).get("market") === "live";
}

export async function request<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
  signal?: AbortSignal,
): Promise<T> {
  const scoped =
    /^\/(historical-paper|paper-portfolio|decision-explorer|trading-bot|intelligence|marketplace|backtests)(?:[/?]|$)/.test(
      path,
    );
  const params = new URLSearchParams(window.location.search);
  const rehearsal = params.get("rehearsal");
  const rehearsalRoute =
    scoped || /^\/experience\/(?!historical-library\b)/.test(path);
  const liveExperience = /^\/experience\/(?!historical-library\b)/.test(path);
  const prefix =
    rehearsal && params.get("market") === "replay" && rehearsalRoute
      ? `/api/timeline/runs/${encodeURIComponent(rehearsal)}`
      : (scoped || liveExperience) && liveMarketSelected()
        ? "/api/live"
        : "/api";
  const response = await fetch(`${prefix}${path}`, {
    method,
    signal,
    headers:
      body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  let data: Record<string, unknown>;
  try {
    data = await response.json();
  } catch {
    throw new ApiError("invalid_response", response.status);
  }
  if (!response.ok)
    throw new ApiError(
      typeof data.code === "string" ? data.code : "request_failed",
      response.status,
    );
  if (data?.simulated !== true)
    throw new ApiError("unlabelled_data", response.status);
  return data as T;
}
export const api = {
  prices: (symbol: string, end: number, signal?: AbortSignal) =>
    request<Prices>(
      `/prices?symbol=${encodeURIComponent(symbol)}&end_tick=${end}`,
      undefined,
      "GET",
      signal,
    ),
  preflight: (
    body: Pick<PaperInput, "symbol" | "side" | "size">,
    signal?: AbortSignal,
  ) => request<PreflightResult>("/preflight", body, "POST", signal),
  paperOrders: (signal?: AbortSignal) =>
    request<Items<PaperEntry>>("/paper-orders", undefined, "GET", signal),
  placePaper: (body: PaperInput) => request<PaperEntry>("/paper-orders", body),
  health: (signal?: AbortSignal) =>
    request<Health>("/health", undefined, "GET", signal),
  portfolio: (signal?: AbortSignal) =>
    request<Portfolio>("/portfolio", undefined, "GET", signal),
  replay: (signal?: AbortSignal) =>
    request<Replay>("/replay", undefined, "GET", signal),
  settings: (signal?: AbortSignal) =>
    request<Settings>("/settings", undefined, "GET", signal),
  collisions: (signal?: AbortSignal) =>
    request<Collisions>("/collisions", undefined, "GET", signal),
  rank: (signal?: AbortSignal) =>
    request<Rank>("/rank", undefined, "GET", signal),
  budget: (multiplier: number, signal?: AbortSignal) =>
    request<Budget>(
      `/budget?multiplier=${multiplier}`,
      undefined,
      "GET",
      signal,
    ),
  interventions: (signal?: AbortSignal) =>
    request<Items<Intervention>>("/interventions", undefined, "GET", signal),
  orders: (signal?: AbortSignal) =>
    request<Items<Order>>("/orders", undefined, "GET", signal),
  audit: (type: string, signal?: AbortSignal) =>
    request<Items<AuditEvent>>(
      `/audit?limit=1000${type ? `&type=${encodeURIComponent(type)}` : ""}`,
      undefined,
      "GET",
      signal,
    ),
  verify: () => request<Verification>("/audit/verify"),
  control: (action: string, body: unknown = {}) =>
    request<Replay>(`/replay/${action}`, body),
  decide: (id: string, approve: boolean, note: string) =>
    request<Intervention>(
      `/interventions/${encodeURIComponent(id)}/${approve ? "approve" : "reject"}`,
      { note },
    ),
  updateSettings: (
    body: Pick<Settings, "enforcement_mode" | "preauth_max_reduction_pct">,
  ) => request<Settings>("/settings", body, "PUT"),
  kill: (enabled: boolean, reason: string) =>
    request<Settings>(
      enabled ? "/kill" : "/unkill",
      enabled ? { reason } : { note: reason },
    ),
};
export function errorText(error: unknown): string {
  if (!(error instanceof ApiError))
    return "Could not reach Guardian. Check the local API and retry.";
  const messages: Record<string, string> = {
    override_confirmation_required:
      "Review and explicitly confirm this over-limit paper order.",
    idempotency_conflict:
      "This request key was used for a different order. Review the paper ledger.",
    low_confidence:
      "Not enough confidence in this risk estimate to place a paper order.",
    insufficient_stress_coverage:
      "Insufficient stress coverage. Paper entry is blocked.",
    expired_instrument:
      "This replay contract has expired. Choose a current instrument.",
    no_mark: "A model price is unavailable. No paper fill was recorded.",
    unsupported_instrument:
      "This instrument cannot be priced by the current replay.",
    kill_switch: "The kill switch is on. No action was executed.",
    invalid_state:
      "This proposal is no longer open. Refresh to see its current status.",
    already_executed: "This proposal was already executed.",
    incomplete_dataset:
      "This dataset contains missing or invalid candles. Choose a complete dataset.",
    dataset_not_found:
      "The historical dataset is unavailable. Refresh the strategy and choose a dataset.",
    incompatible_dataset:
      "The dataset instrument or interval does not match the strategy.",
    invalid_backtest_range:
      "Choose an aligned UTC period within the finalized dataset.",
    insufficient_backtest_bars:
      "The period is too short for the selected EMA warm-up.",
    dataset_integrity_mismatch:
      "The historical dataset checksum differs from its manifest. Ingest a verified dataset.",
    backtest_not_found:
      "This backtest run could not be found. Run the backtest again.",
    aligned_datasets_required:
      "Select complete BTCUSD and ETHUSD datasets that cover one shared five-minute period.",
    insufficient_paper_capital:
      "This allocation exceeds unallocated paper capital.",
    invalid_strategy_config:
      "Check the strategy parameters and their allowed ranges.",
    invalid_paper_range:
      "Choose aligned UTC boundaries inside both historical datasets.",
    paper_session_required:
      "Create a paper session in My Strategies before starting a strategy.",
    paper_market_waiting:
      "Wait for the first finalized candle before placing a paper order.",
    paper_quote_stale:
      "The live quote is stale. Check again after the Delta feed recovers.",
    paper_sell_exceeds_position:
      "Select a sell size at or below the open manual position.",
    live_paper_disabled: "Live paper trading is disabled in the API settings.",
    live_market_data_unavailable:
      "Delta public market data is unavailable. Try again shortly.",
    live_market_controls_unavailable:
      "Live paper time is driven by finalized Delta candles.",
    paper_session_has_exposure:
      "Stop the current strategies and close open positions before creating another session.",
    paper_no_next_candle:
      "This session has ended. The retained position remains marked at the final observation.",
    paper_market_gap:
      "A required historical candle is missing. No positions or fills were changed.",
    rehearsal_not_found:
      "This replay session expired. Return to your workspace and start it again.",
    rehearsal_completed:
      "This replay has ended. Choose Play again to restart from the beginning.",
    stale_paper_cursor:
      "The market session has advanced. Refresh its current observation and try again.",
    stale_paper_session:
      "The active market session changed. Refresh and try again.",
    invalid_paper_transition:
      "This action is unavailable in the current strategy or session state.",
    subscription_request_conflict:
      "The previous subscription request used different inputs. Refresh before retrying.",
    invalid_draft_values:
      "Draft fields must contain finite, valid JSON values.",
    draft_too_large: "Shorten the draft rules or description before saving.",
    custom_config_is_immutable:
      "Edit and publish a new version to change the strategy rules.",
    custom_version_required: "Select a published custom strategy version.",
    custom_version_not_found: "This published version could not be found.",
    custom_draft_not_found: "This strategy draft could not be found.",
    comparison_requires_two: "Select two strategy or asset return series.",
    comparison_duplicate_selection:
      "Choose each strategy only once for the matrix.",
    comparison_dataset_missing:
      "Import a complete observed five-minute dataset.",
    invalid_return_observations:
      "A return series contains invalid or duplicate timestamps.",
    incompatible_execution_mode:
      "Select return series with the matching execution mode.",
    inactive_run: "This proposal belongs to an earlier replay run.",
    snapshot_changed:
      "The positions have rolled since this proposal. Review a current proposal.",
    manual_review_not_executable:
      "MANUAL needs human review and cannot be executed.",
    auto_not_authorized: "Auto is not authorized by the server.",
    below_lot_step: "The requested size is below the configured lot step.",
    unlabelled_data:
      "The API returned data without a simulated label. It was not displayed.",
    tick_out_of_range: "That tick is outside this replay. Choose another tick.",
  };
  return (
    messages[error.code] ?? `Request failed (${error.code}). Refresh and retry.`
  );
}
