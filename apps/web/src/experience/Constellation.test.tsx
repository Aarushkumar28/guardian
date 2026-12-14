import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Constellation } from "./Constellation";
import type { GuardianSnapshot, Relationships } from "./api";

describe("Strategy Constellation", () => {
  it.each([2, 3, 4, 6, 8])(
    "lays out %i strategies and inspects nodes and pairs",
    (count) => {
      const strategies = Array.from({ length: count }, (_, i) => ({
        id: String(i),
        strategy_instance_id: String(i),
        name: "Strategy " + i,
        instrument: i % 2 ? "BTCUSD" : "ETHUSD",
        source_type: "MARKETPLACE",
        status: "running",
        allocated_capital: 100,
      }));
      const names = Object.fromEntries(strategies.map((s) => [s.id, s.name]));
      const book = {
        names,
        instances: strategies,
        account: { positions: [] },
      } as unknown as GuardianSnapshot;
      const pairs = strategies.flatMap((a, i) =>
        strategies
          .slice(i + 1)
          .map((b) => ({
            left: a.id,
            right: b.id,
            value: i === 0 ? -0.5 : null,
            count: i === 0 ? 80 : 3,
            reason: i === 0 ? null : "insufficient",
          })),
      );
      const history: Relationships = {
        pairs,
        start: 1,
        end: 2,
        window: 30,
        method: "pearson",
      };
      const chooseNode = vi.fn(),
        choosePair = vi.fn();
      const client = new QueryClient();
      client.setQueryData(["experience", "catalog"], { items: [] });
      const view = (b: GuardianSnapshot) => (
        <QueryClientProvider client={client}>
          <Constellation
            book={b}
            strategies={b.instances}
            history={history}
            error={false}
            chooseNode={chooseNode}
            choosePair={choosePair}
            inspector={null}
          />
        </QueryClientProvider>
      );
      const { container, rerender } = render(view(book));
      const nodes = container.querySelectorAll(".sc-node");
      expect(
        new Set([...nodes].map((n) => n.getAttribute("transform"))).size,
      ).toBe(count);
      fireEvent.click(nodes[0]);
      expect(chooseNode).toHaveBeenCalled();
      fireEvent.keyDown(container.querySelector(".sc-edge")!, { key: "Enter" });
      expect(choosePair).toHaveBeenCalled();
      if (count <= 6) {
        expect(container.querySelectorAll(".sc-edge")).toHaveLength(
          (count * (count - 1)) / 2,
        );
        expect(screen.getAllByText("-0.50").length).toBeGreaterThan(0);
      }
      if (count >= 3 && count <= 6)
        expect(screen.getAllByText("N/A").length).toBeGreaterThan(0);
      rerender(view({ ...book, instances: book.instances.slice(0, 1) }));
      expect(container.querySelectorAll(".sc-edge")).toHaveLength(0);
    },
  );
});
