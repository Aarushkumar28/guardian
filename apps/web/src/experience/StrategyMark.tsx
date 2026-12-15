import { identity } from "./strategyIdentity";
export function StrategyMark({ id }: { id: string }) {
  const style = identity(id);
  return (
    <span
      className="strategy-mark"
      style={{ color: style.color }}
      aria-hidden="true"
    >
      {style.symbol}
    </span>
  );
}
