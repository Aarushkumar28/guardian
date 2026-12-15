import type { PaperInstance } from "../api/paper";

const styles = [
  { color: "#3c679f", symbol: "◆" },
  { color: "#7958a0", symbol: "●" },
  { color: "#8c652f", symbol: "▲" },
  { color: "#496d78", symbol: "■" },
  { color: "#85577d", symbol: "✦" },
  { color: "#5264a0", symbol: "⬟" },
];
const featured = [
  "btc-momentum",
  "alpha-trend-eth",
  "btc-mean-reversion",
  "btc-breakout",
];
export function identity(key: string) {
  const known = featured.indexOf(key);
  const hash = Array.from(key).reduce(
    (n, c) => (31 * n + c.charCodeAt(0)) >>> 0,
    0,
  );
  return styles[known < 0 ? hash % styles.length : known];
}
export function definition(instances: PaperInstance[], id: string) {
  return (
    instances.find((s) => s.strategy_instance_id === id)?.strategy_id ?? id
  );
}
