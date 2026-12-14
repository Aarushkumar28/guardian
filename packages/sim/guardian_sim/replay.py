"""Causal simulated replay: dated fills, daily P&L and deterministic risk calls."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from time import perf_counter

import numpy as np

from guardian_risk.collision import DatedPnL, collision_report, empirical_collision
from guardian_risk.context import RiskCache
from guardian_risk.ledger import exposure_vectors
from guardian_risk.models import CollisionReport, MarketState, Position, PreviewResult, ShockReplay
from guardian_risk.preview import rank_candidates
from guardian_risk.scenarios import ScenarioHistory, build_scenarios
from guardian_risk.snapshot import RiskSnapshot, snapshot
from guardian_sim.clock import ReplayClock
from guardian_sim.market import PRESETS, generate_market_path, market_state
from guardian_sim.strategies import StrategySimulation, mark


@dataclass(frozen=True)
class ReplayTick:
    """A simulated tick with a base book, candidate books and measured runtime."""

    index: int
    market: MarketState
    book: tuple[Position, ...]
    candidates: dict[str, tuple[Position, ...]]
    snapshot: RiskSnapshot
    elapsed_ms: float
    simulated: bool = True


class Replay:
    """Lazy replay; seek reuses immutable captured ticks, never future observations."""

    def __init__(self, preset: str = "calm_to_spike", seed: int = 42, k: int = 3000) -> None:
        self.path = generate_market_path(preset, seed)
        self.seed = seed
        self.k = k
        self.clock = ReplayClock(length=len(self.path) * 4)
        self.account = StrategySimulation()
        self.cache = RiskCache()
        self.ticks: list[ReplayTick] = []
        self._daily: dict[str, list[float]] = {s: [] for s in ("A", "B", "C", "D", "E", "MANUAL")}
        self._previous_equity = dict.fromkeys(self._daily, 0.0)
        # Separate seeded prehistory, ending before the replay begins. No future tape.
        warm_preset = replace(
            PRESETS[preset],
            days=60,
            spike_day=None,
            start_date=self.path.dates[0] - timedelta(days=60),
        )
        self._warm = generate_market_path(warm_preset, seed + 1000)
        self._mtm: dict[str, list[float]] = {s: [] for s in self._daily}
        self._active: dict[str, list[bool]] = {s: [] for s in self._daily}
        self._last_level_change = 0
        self.budget: float | None = None
        self.warnings: list[dict[str, object]] = []
        self.simulated = True

    def _next(self) -> ReplayTick:
        started = perf_counter()
        index = len(self.ticks)
        day, quarter = divmod(index, 4)
        market = market_state(self.path, day, (quarter + 1) / 4)
        held = {
            s: [
                p.model_copy(deep=True)
                for p in self.account.positions
                if (p.strategy_id or "MANUAL") == s
            ]
            for s in self._daily
        }
        for strategy, positions_before in held.items():
            previous_market = self.ticks[-1].market if self.ticks else market
            self._mtm[strategy].append(
                sum(
                    p.size
                    * p.instrument.multiplier
                    * (mark(p.instrument, market) - mark(p.instrument, previous_market))
                    for p in positions_before
                )
            )
        past = np.concatenate((self._warm.returns["BTC"], self.path.returns["BTC"][:day]))
        self.account.step(market, day, self.path.dates[day], past)
        for strategy in self._daily:
            now = any((p.strategy_id or "MANUAL") == strategy for p in self.account.positions)
            self._active[strategy].append(bool(held[strategy]) and now)
        # Copy positions: subsequent fills cannot mutate captured books.
        positions = [p.model_copy(deep=True) for p in self.account.positions]
        book = tuple(p for p in positions if p.strategy_id in ("A", "B", None))
        candidates = {s: tuple(p for p in positions if p.strategy_id == s) for s in ("C", "D", "E")}
        shocks = np.vstack((self._warm.shocks, self.path.shocks[:day]))
        regimes = self._warm.regimes + self.path.regimes[:day]
        previous = self.ticks[-1].snapshot.ladder.level if self.ticks else None
        scenarios = build_scenarios(ScenarioHistory(shocks), self.k, self.seed, 2.0, regimes)
        if self.budget is None:
            initial = snapshot(
                book,
                market,
                self.seed,
                k=self.k,
                scenarios=scenarios,
                history_regimes=regimes,
                cache=self.cache,
            )
            self.budget = max(initial.report.es95 * 2, 1.0)
        result = snapshot(
            book,
            market,
            self.seed,
            total_budget=self.budget,
            previous_ladder=previous,
            min_dwell_ticks=4,
            ticks_in_level=index - self._last_level_change,
            k=self.k,
            scenarios=scenarios,
            history_regimes=regimes,
            cache=self.cache,
        )
        if self.ticks:
            old = self.ticks[-1]
            old_gross = sum(
                abs(p.size) * p.instrument.multiplier * old.market.spot[p.instrument.underlying]
                for p in old.book
            )
            gross = sum(
                abs(p.size) * p.instrument.multiplier * market.spot[p.instrument.underlying]
                for p in book
            )
            if (
                old_gross > 0
                and abs(gross / old_gross - 1) < 0.05
                and result.report.es95 < 0.25 * old.snapshot.report.es95
            ):
                counterfactual = snapshot(
                    book, old.market, self.seed, scenarios=scenarios, total_budget=self.budget
                )
                losses = result.context.pnl.losses()
                raw = float(np.sort(losses)[-result.tail_size :].mean())
                self.warnings.append(
                    {
                        "simulated": True,
                        "index": index,
                        "ts": market.ts.isoformat(),
                        "kind": "ES_DROP_DIAGNOSTIC",
                        "previous_es95": old.snapshot.report.es95,
                        "current_es95": result.report.es95,
                        "raw_tail_mean": raw,
                        "gross_change_pct": gross / old_gross - 1,
                        "iv_change": {
                            u: market.atm_iv[u] - old.market.atm_iv[u] for u in market.atm_iv
                        },
                        "remaining_life_days": {
                            "previous": [
                                (p.instrument.expiry - old.market.ts).total_seconds() / 86400
                                for p in old.book
                                if p.instrument.expiry
                            ],
                            "current": [
                                (p.instrument.expiry - market.ts).total_seconds() / 86400
                                for p in book
                                if p.instrument.expiry
                            ],
                        },
                        "coverage_valid": result.report.coverage_valid,
                        "current_book_previous_market_es95": counterfactual.report.es95,
                        "current_book_current_market_es95": result.report.es95,
                        "counterfactual_note": (
                            "same current book/scenarios; previous vs current market "
                            "includes time and price changes"
                        ),
                    }
                )
        tick = ReplayTick(
            index, market, book, candidates, result, (perf_counter() - started) * 1000
        )
        if result.ladder.level != previous:
            self._last_level_change = index
        self.ticks.append(tick)
        if quarter == 3:
            equity = self.account.equity(market)
            for strategy, value in equity.items():
                self._daily[strategy].append(value - self._previous_equity[strategy])
            self._previous_equity = equity
        return tick

    def at(self, index: int) -> ReplayTick:
        """Build through an index once, or return the previously captured tick."""
        if not 0 <= index < self.clock.length:
            raise ValueError("tick outside replay")
        while len(self.ticks) <= index:
            self._next()
        return self.ticks[index]

    def current(self) -> ReplayTick:
        return self.at(self.clock.index)

    def finish(self) -> None:
        self.at(self.clock.length - 1)

    @property
    def daily(self) -> DatedPnL:
        """Daily close-to-close net P&L, including flat days and execution costs."""
        count = len(self._daily["A"])
        return DatedPnL(self.path.dates[:count], self._daily, self.path.regimes[:count])

    @property
    def intraday(self) -> DatedPnL:
        """Six-hour MTM changes on starting holdings, excluding fees and flat endpoints."""
        return DatedPnL(
            tuple(t.market.ts for t in self.ticks[1:]),
            {s: values[1:] for s, values in self._mtm.items()},
            tuple(self.path.regimes[t.index // 4] for t in self.ticks[1:]),
            active={s: values[1:] for s, values in self._active.items()},
        )

    @property
    def empirical_days(self) -> DatedPnL:
        """Daily MTM sums; every four active six-hour intervals required per strategy."""
        count = len(self.ticks) // 4
        return DatedPnL(
            self.path.dates[:count],
            {s: [sum(v[i * 4 : (i + 1) * 4]) for i in range(count)] for s, v in self._mtm.items()},
            self.path.regimes[:count],
            active={
                s: [all(v[i * 4 : (i + 1) * 4]) for i in range(count)]
                for s, v in self._active.items()
            },
        )

    @property
    def structural(self) -> CollisionReport:
        """Structural hypothetical correlations at peak; observed-day n is N/A."""
        tick = self.peak_exposure_tick
        candidates = list(tick.candidates["C"] + tick.candidates["D"])
        pnl = tick.snapshot.context.with_candidate(candidates)
        return collision_report(
            pnl,
            tick.snapshot.context.scenarios.regimes,
            exposure_vectors(list(tick.book) + candidates, tick.market),
        )

    @property
    def collision(self) -> CollisionReport:
        return empirical_collision(self.empirical_days, seed=self.seed, block_length=2)

    @property
    def peak_exposure_tick(self) -> ReplayTick:
        """Largest base gross underlying notional in the entire pre-spike prefix."""
        self.at(self.path.spike_index * 4 - 1)
        return max(
            self.ticks[: self.path.spike_index * 4],
            key=lambda tick: sum(
                abs(p.size) * p.instrument.multiplier * tick.market.spot[p.instrument.underlying]
                for p in tick.book
            ),
        )

    @property
    def spike_tick(self) -> ReplayTick:
        return self.at(self.path.spike_index * 4 + 3)

    def previews(self, tick: ReplayTick | None = None) -> list[PreviewResult]:
        """Add the three worst base-book dated losses to each spike-time preview.

        This retrospective comparison uses each candidate's actual independent
        daily fill/position stream, including fees, not a fitted hedge proxy.
        """
        self.finish()
        tick = tick or self.peak_exposure_tick
        base_loss = -np.sum([self._daily[s] for s in ("A", "B", "MANUAL")], axis=0)
        worst = np.argsort(-base_loss, kind="stable")[:3]
        results = []
        ranked = rank_candidates(
            tick.book,
            tick.candidates,
            tick.market,
            self.seed,
            base=tick.snapshot.context,
            allocation=50_000,
        )
        for preview in ranked:
            candidate = preview.candidate_id
            shocks = [
                ShockReplay(
                    day=self.path.dates[int(i)],
                    loss_without=float(base_loss[i]),
                    loss_with=float(base_loss[i] - self._daily[candidate][i]),
                )
                for i in worst
            ]
            results.append(preview.model_copy(update={"shock_replay": shocks}))
        return results
