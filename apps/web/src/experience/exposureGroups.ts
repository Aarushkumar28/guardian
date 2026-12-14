import { assetName, type GuardianSnapshot } from "./api";
type Position = GuardianSnapshot["account"]["positions"][number];
export function exposureGroups(positions: Position[]) {
  const groups = new Map<string, Position[]>();
  for (const p of positions.filter((p) => p.notional !== 0)) {
    const key = assetName(p.instrument) + (p.notional > 0 ? " long" : " short");
    groups.set(key, [...(groups.get(key) ?? []), p]);
  }
  return [...groups].sort((a, b) => a[0].localeCompare(b[0]));
}
