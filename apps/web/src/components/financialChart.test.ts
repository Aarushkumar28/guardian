import { describe, expect, it } from "vitest";
import { appendable, defaultViewport, equityBounds } from "./financialChart";

describe("financial chart viewport", () => {
  it("leaves context around sparse data without adding observations", () => {
    expect(defaultViewport(2)).toEqual({ from: -22, to: 4 });
    expect(defaultViewport(300, 96)).toEqual({ from: 204, to: 302 });
  });
  it("pads small equity fluctuations around their own scale", () => {
    expect(equityBounds(49998, 50002, 50000)).toEqual({
      minValue: 49875,
      maxValue: 50125,
    });
    expect(equityBounds(48000, 52000, 50000)).toEqual({
      minValue: 48000,
      maxValue: 52000,
    });
  });
  it("can update the tail in place but replaces earlier revisions and rolling windows", () => {
    const [first, last, next] = [
      { time: "2026-12-01", value: 10 },
      { time: "2026-12-02", value: 11 },
      { time: "2026-12-03", value: 12 },
    ];
    expect(
      appendable([first, last], [first, { ...last, value: 11.5 }, next]),
    ).toBe(true);
    expect(appendable([first, last], [{ ...first, value: 8 }, last])).toBe(
      false,
    );
    expect(appendable([first, last], [last, next])).toBe(false);
  });
});
