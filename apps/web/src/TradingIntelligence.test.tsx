import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Intelligence } from "./screens/Intelligence";
import { TradingBot } from "./screens/TradingBot";
import type { BotConfig } from "./api/tradingBot";

vi.mock("./components/ComparisonChart", () => ({
  ComparisonChart: ({ label }: { label: string }) => (
    <div role="img" aria-label={label} />
  ),
}));

const config: BotConfig = {
  schema_version: 1,
  name: "New independent bot",
  description: "",
  instrument: "BTCUSD",
  timeframe: "5m",
  indicators: [{ id: "price", kind: "close", period: null }],
  entry: { left: "price", operator: "above", right: 1 },
  exit: { left: "price", operator: "below", right: 1 },
  execution: {
    initial_capital: 10000,
    allocation: 0.25,
    fee_bps: 5,
    slippage_bps: 2,
  },
};
const metadata = [
  {
    id: "market",
    name: "AlphaTrend BTC",
    instrument: "BTCUSD",
    source: "MARKETPLACE",
    end: 1781398800,
    available: 32,
  },
  {
    id: "custom",
    name: "My Bot",
    instrument: "BTCUSD",
    source: "CUSTOM",
    end: 1781398800,
    available: 32,
  },
];
const response = (value: Record<string, unknown>) =>
  new Response(JSON.stringify({ simulated: true, ...value }));

function mount(node: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{node}</QueryClientProvider>,
  );
}
afterEach(() => vi.unstubAllGlobals());

it("validates a declarative draft and saves a backend version", async () => {
  let saved = { ...config };
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/templates"))
      return response({ templates: { ema: config } });
    if (url.endsWith("/validate"))
      return response({
        valid: false,
        errors: [{ field: "entry", message: "Choose a supported rule" }],
      });
    if (url.endsWith("/versions"))
      return response({
        valid: true,
        errors: [],
        warmup_bars: 1,
        definition: {
          strategy_version: "1",
          name: saved.name,
          configuration: saved,
        },
      });
    if (url.endsWith("/datasets") || url.includes("/eligible"))
      return response({ items: [] });
    if (url.endsWith("/session")) return response({ id: null });
    if (init?.body) {
      saved = JSON.parse(String(init.body));
      return response({ strategy_id: "custom-1", draft: saved, versions: [] });
    }
    return response({ items: [] });
  });
  vi.stubGlobal("fetch", fetch);
  mount(<TradingBot onCompare={vi.fn()} />);
  fireEvent.click(
    await screen.findByRole("button", { name: "Create algorithm" }),
  );
  fireEvent.change(screen.getByLabelText("Strategy name"), {
    target: { value: "My configured rules" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Validate rules" }));
  expect(await screen.findByText(/Choose a supported rule/)).toBeTruthy();
  fireEvent.click(
    screen.getByRole("button", { name: "Save validated version" }),
  );
  expect(
    await screen.findByText("My configured rules · Version 1"),
  ).toBeTruthy();
  expect(saved.name).toBe("My configured rules");
});

it("requests correlation methods and windows and opens the chosen matrix pair", async () => {
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.includes("/eligible")) return response({ items: metadata });
    const input = JSON.parse(String(init?.body)) as {
      ids: string[];
      method: string;
      days: number | null;
      mode: string;
    };
    const coeff = {
      value: input.mode === "paper" ? null : 0.125,
      count: 32,
      reason: input.mode === "paper" ? "insufficient" : null,
    };
    if (url.endsWith("/matrix"))
      return response({
        strategies: metadata,
        matrix: [
          [{ value: 1, count: 32 }, coeff],
          [coeff, { value: 1, count: 32 }],
        ],
      });
    return response({
      strategies: input.ids.map((id) =>
        metadata.find((item) => id === item.id),
      ),
      mode: input.mode,
      frequency: "1h",
      pearson: coeff,
      spearman: { ...coeff, value: input.mode === "paper" ? null : -0.25 },
      count: 32,
      expected: 32,
      required: 30,
      coverage: 1,
      start: 1781395200,
      end: 1781398800,
      normalized_equity: [{ ts: 1781398800, left: 100, right: 100 }],
      rolling: [[1781398800, 0.125]],
      rolling_window: 24,
      exposure: { available: false },
    });
  });
  vi.stubGlobal("fetch", fetch);
  mount(<Intelligence />);
  expect(await screen.findByText("0.125")).toBeTruthy();
  expect(
    screen.getByRole("checkbox", {
      name: /AlphaTrend BTC.*32 observations.*market/,
    }),
  ).toBeTruthy();
  expect(screen.getByRole("img", { name: "Rolling correlation" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Correlation method"), {
    target: { value: "spearman" },
  });
  fireEvent.change(screen.getByLabelText("Comparison window"), {
    target: { value: "7" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Calculate matrix" }));
  const table = await screen.findByRole("table");
  fireEvent.click(
    within(table).getByRole("button", {
      name: /Compare My Bot and AlphaTrend BTC/,
    }),
  );
  expect(
    fetch.mock.calls.some(
      ([path, init]) =>
        path.endsWith("/matrix") &&
        String(init?.body).includes('"days":7') &&
        String(init?.body).includes('"method":"spearman"'),
    ),
  ).toBe(true);
  fireEvent.change(screen.getByLabelText("Comparison mode"), {
    target: { value: "paper" },
  });
  expect(await screen.findByText(/Insufficient return history/)).toBeTruthy();
});
