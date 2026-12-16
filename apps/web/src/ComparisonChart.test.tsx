import { render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ComparisonChart } from "./components/ComparisonChart";

const chart = vi.hoisted(() => {
  const view = {
    setVisibleLogicalRange: vi.fn(),
    getVisibleRange: vi.fn(),
    scrollPosition: vi.fn(),
  };
  const plot = { applyOptions: vi.fn(), setData: vi.fn(), update: vi.fn() };
  const api = {
    addSeries: () => plot,
    timeScale: () => view,
    subscribeCrosshairMove: vi.fn(),
    remove: vi.fn(),
  };
  return { view, plot, create: vi.fn(() => api) };
});
vi.mock("lightweight-charts", () => ({
  ColorType: { Solid: "solid" },
  LineStyle: { Dashed: "dashed" },
  LineSeries: "line",
  createChart: chart.create,
}));

it("keeps the viewport and updates the tail when new equity marks arrive", () => {
  const one = { ts: 300, value: 50000 },
    two = { ts: 600, value: 50001 };
  const build = (points: (typeof one)[]) => (
    <ComparisonChart
      unit="equity"
      label="Equity"
      series={[{ label: "Book", color: "#008774", points }]}
    />
  );
  const screen = render(build([one, two]));
  screen.rerender(build([one, two, { ts: 900, value: 50002 }]));
  expect(chart.create).toHaveBeenCalledTimes(1);
  expect(chart.view.setVisibleLogicalRange).toHaveBeenCalledTimes(1);
  expect(chart.plot.setData).toHaveBeenCalledTimes(1);
  expect(chart.plot.update).toHaveBeenLastCalledWith({
    time: 900,
    value: 50002,
  });
});
