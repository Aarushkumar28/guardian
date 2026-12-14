import { describe, it, expect } from "vitest";
import { exposureGroups } from "./exposureGroups";
describe("marked exposure flow", () => {
  it("separates opposite positions and excludes flat positions before identifying collisions", () => {
    const rows = [100, 50, -75, 0].map((notional, i) => ({
      notional,
      name: "Strategy " + i,
      strategy_instance_id: String(i),
      contracts: Math.sign(notional),
      instrument: "BTCUSD",
      unrealized_pnl: 0,
    }));
    expect(
      exposureGroups(rows).map(([name, p]) => [
        name,
        p.length,
        p.reduce((v, s) => v + Math.abs(s.notional), 0),
      ]),
    ).toEqual([
      ["BTC long", 2, 150],
      ["BTC short", 1, 75],
    ]);
  });
});
