import { readFileSync } from "node:fs";
import { render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PriceChart } from "./components/PriceChart";
const chart = vi.hoisted(() => ({
  data: vi.fn(),
  markers: vi.fn(),
  remove: vi.fn(),
  detach: vi.fn(),
  series: vi.fn(),
}));
vi.mock("lightweight-charts", () => ({
  ColorType: { Solid: "solid" },
  LineSeries: "line-only",
  createChart: () => ({
    addSeries: (kind: string, options: unknown) => {
      chart.series(kind, options);
      return { setData: chart.data };
    },
    timeScale: () => ({ setVisibleLogicalRange: () => {} }),
    remove: chart.remove,
  }),
  createSeriesMarkers: (_series: unknown, markers: unknown) => {
    chart.markers(markers);
    return { detach: chart.detach };
  },
}));
it("uses a line with no OHLC fields, markers on daily points only, and cleans up", () => {
  const points = [false, false, false, true].map((daily_point, i) => ({
    simulated: true as const,
    tick_index: i,
    ts: new Date(Date.UTC(2026, 0, 5, 6 * (i + 1))).toISOString(),
    price: 100 + i,
    daily_point,
  }));
  const view = render(<PriceChart points={points} />);
  expect(chart.series).toHaveBeenCalledWith(
    "line-only",
    expect.objectContaining({
      pointMarkersVisible: false,
      crosshairMarkerVisible: false,
    }),
  );
  expect(chart.data.mock.calls[0][0]).toHaveLength(4);
  expect(Object.keys(chart.data.mock.calls[0][0][0]).sort()).toEqual([
    "time",
    "value",
  ]);
  expect(chart.markers.mock.calls[0][0]).toHaveLength(1);
  expect(chart.markers.mock.calls[0][0][0].time).toBe(
    Date.parse(points[3].ts) / 1000,
  );
  view.unmount();
  expect(chart.detach).toHaveBeenCalled();
  expect(chart.remove).toHaveBeenCalled();
});

it("bounds auto-sized chart hosts and keeps table spacing off chart cells", () => {
  const stylesheet = document.createElement("style");
  stylesheet.textContent = readFileSync("src/index.css", "utf8").replace(
    '@import "tailwindcss";',
    "",
  );
  document.head.appendChild(stylesheet);
  const fixture = document.createElement("div");
  fixture.innerHTML = `
    <div class="price-chart">
      <div class="tv-lightweight-charts">
        <table><tbody><tr><td id="chart-cell"></td></tr></tbody></table>
      </div>
    </div>
    <div class="equity-chart"></div>
    <table><tbody><tr><td id="data-cell"></td></tr></tbody></table>
  `;
  document.body.appendChild(fixture);
  try {
    expect(
      getComputedStyle(fixture.querySelector(".price-chart")!).height,
    ).toBe("380px");
    expect(
      getComputedStyle(fixture.querySelector(".equity-chart")!).height,
    ).toBe("12rem");
    expect(
      getComputedStyle(fixture.querySelector("#chart-cell")!).paddingTop,
    ).toBe("0px");
    expect(
      getComputedStyle(fixture.querySelector("#data-cell")!).paddingTop,
    ).toBe("0.76rem");
  } finally {
    fixture.remove();
    stylesheet.remove();
  }
});
