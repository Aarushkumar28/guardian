import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { money } from "./format";
import { UsageBar } from "./components/DeskUI";
import { actionSentence, auditSentence, strategyName } from "./language";
it("formats whole dollars and rejects nonfinite facts", () => {
  expect(money(3844.69)).toBe("$3,845");
  expect(money(NaN)).toBe("Unavailable");
  expect(
    actionSentence({ kind: "scale", strategy_id: "A", facts: { used: NaN } }),
  ).not.toContain("NaN");
});
it("keeps an over-limit bar red with a visible limit marker and actual value", () => {
  render(<UsageBar id="A" utilisation={2.19} level="red" />);
  expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe(
    "219",
  );
  expect(screen.getByText("Limit")).toBeTruthy();
  expect(screen.getByRole("progressbar").classList.contains("usage-red")).toBe(
    true,
  );
});
it("uses validated templates instead of raw explanations and event codes", () => {
  expect(strategyName("A")).toBe("BTC daily strangle");
  expect(
    actionSentence({ kind: "pause_entries", strategy_id: "A", facts: {} }),
  ).toContain("Pause new entries");
  expect(
    auditSentence({ type: "gate_decision", payload: { size: Infinity } }),
  ).not.toMatch(/gate_decision|Infinity/);
});
