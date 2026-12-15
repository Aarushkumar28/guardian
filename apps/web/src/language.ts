import { money, percent } from "./format";
// Demo configuration: labels identify simulated strategies, not exchange attribution.
export const STRATEGY_LABELS: Record<string, string> = {
  A: "BTC daily strangle",
  B: "ETH weekend strangle",
  C: "BTC option seller",
  D: "BTC trend strategy",
  E: "BTC long volatility",
  MANUAL: "Manual BTC perp",
};
export function strategyName(id: string): string {
  return STRATEGY_LABELS[id] ?? "Unidentified strategy";
}
export function plainCode(value: string): string {
  return value.replaceAll("_", " ");
}
export function actionName(
  kind: string,
  facts: Record<string, unknown> = {},
): string {
  const scale = facts.scale;
  if (kind === "scale")
    return typeof scale === "number" &&
      Number.isFinite(scale) &&
      scale >= 0 &&
      scale <= 1
      ? `Cut size by ${percent(1 - scale)}`
      : "Review size reduction";
  if (kind === "pause_entries") return "Pause new entries";
  return "Review manually";
}
export function actionSentence(p: {
  kind: string;
  strategy_id: string;
  facts: Record<string, unknown>;
}): string {
  const used = p.facts.used,
    limit = p.facts.budget;
  const detail =
    typeof used === "number" &&
    Number.isFinite(used) &&
    typeof limit === "number" &&
    Number.isFinite(limit)
      ? ` Risk used: ${money(used)} of a ${money(limit)} risk limit.`
      : " Risk figures unavailable; review details before acting.";
  return `${actionName(p.kind, p.facts)} for ${strategyName(p.strategy_id)}.${detail}${p.facts.coverage_valid === false ? " Insufficient stress coverage." : ""}`;
}
export function auditSentence(row: {
  type: string;
  payload: Record<string, unknown>;
}): string {
  const labels: Record<string, string> = {
    gate_decision: "An order check was recorded. No order was sent.",
    order: "A simulated reduction was recorded.",
    kill_switch: "The kill switch setting changed.",
    replay_control: "Demo playback changed.",
    intervention: "A suggested action was recorded.",
    settings: "Account settings changed.",
  };
  return labels[row.type] ?? "An account activity was recorded.";
}
