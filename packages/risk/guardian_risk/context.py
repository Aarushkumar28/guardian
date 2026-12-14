"""Shared scenario/P&L context and an explicit P&L cache.

Snapshot and preview must agree on ES before/after. They do that by sharing a
``RiskContext``: one scenario set, one base P&L matrix, and a candidate reprice
that only touches the candidate columns. The cache is an explicit object, not
module-level mutable state, so callers choose its lifetime.

Nothing here uses the wall clock or unseeded randomness.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

import numpy as np

from guardian_risk.models import MarketState, Position
from guardian_risk.regime import (
    RegimeObservation,
    RegimeState,
    RuleBasedRegime,
    classify_series,
)
from guardian_risk.scenarios import (
    ScenarioHistory,
    ScenarioSet,
    bootstrap_scenarios,
)
from guardian_risk.tail import PnLMatrix, VarEs, build_pnl_matrix, var_es

DEFAULT_K = 3_000
DEFAULT_HORIZON_DAYS = 2.0
DEFAULT_HISTORY_ROWS = 600


def synthetic_history(
    seed: int,
    market: MarketState,
    rows: int = DEFAULT_HISTORY_ROWS,
) -> tuple[ScenarioHistory, list[RegimeState]]:
    """Seeded proxy history with correlated BTC/ETH moves and IV up on sells.

    This is simulated market data. It exists so the default call needs no
    external feed; callers can pass real or replay history instead.
    """
    rng = np.random.default_rng(seed)
    common = rng.normal(0.0, 0.025, rows)
    eth = 0.7 * common + 0.3 * rng.normal(0.0, 0.02, rows)
    d_iv_btc = -1.5 * common + rng.normal(0.0, 0.01, rows)
    d_iv_eth = -1.5 * eth + rng.normal(0.0, 0.01, rows)
    shocks = np.column_stack([common, eth, d_iv_btc, d_iv_eth]).astype(np.float64)
    detector = RuleBasedRegime()
    observations = [
        RegimeObservation(
            realised_vol=float(abs(common[index]) * np.sqrt(252)),
            iv_level=market.atm_iv["BTC"],
            iv_change=float(d_iv_btc[index]),
        )
        for index in range(rows)
    ]
    return ScenarioHistory(shocks=shocks), classify_series(detector, observations)


def regimes_from_shocks(
    shocks: np.ndarray,
    market: MarketState,
) -> list[RegimeState]:
    """Classify history rows using the rule-based detector."""
    detector = RuleBasedRegime()
    observations = [
        RegimeObservation(
            realised_vol=float(abs(shocks[index, 0]) * np.sqrt(252)),
            iv_level=market.atm_iv["BTC"],
            iv_change=float(shocks[index, 2]),
        )
        for index in range(shocks.shape[0])
    ]
    return classify_series(detector, observations)


def scenario_set_for(
    seed: int,
    market: MarketState,
    *,
    k: int = DEFAULT_K,
    horizon_days: float = DEFAULT_HORIZON_DAYS,
    history: ScenarioHistory | None = None,
    history_regimes: Sequence[RegimeState] | None = None,
) -> ScenarioSet:
    """Build the seeded scenario set used by snapshot and preview."""
    if history is None:
        history, generated = synthetic_history(seed, market)
        regimes: Sequence[RegimeState] = generated
    else:
        regimes = (
            history_regimes
            if history_regimes is not None
            else regimes_from_shocks(history.shocks, market)
        )
    return bootstrap_scenarios(
        history,
        k=k,
        seed=seed,
        horizon_days=horizon_days,
        regimes=regimes,
    )


def _book_payload(positions: Iterable[Position]) -> str:
    rows = sorted(
        (position.model_dump(mode="json") for position in positions),
        key=lambda row: (
            str(row.get("strategy_id")),
            str(row["instrument"]["symbol"]),
            float(row["size"]),
            float(row["avg_price"]),
        ),
    )
    return json.dumps({"positions": rows}, sort_keys=True, default=str)


def book_signature(positions: Iterable[Position]) -> str:
    """Stable SHA-256 over the book, independent of input order."""
    return hashlib.sha256(_book_payload(positions).encode()).hexdigest()


def market_signature(market: MarketState) -> str:
    """Stable SHA-256 over spot, IV, rate and timestamp.

    The P&L matrix depends on the market as well as the book and scenarios, so
    the cache key must include it. Hashing the whole serialised state means a
    change to any pricing input forces a miss instead of a stale hit.
    """
    payload = json.dumps(market.model_dump(mode="json"), sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def scenario_signature(scenarios: ScenarioSet) -> str:
    """Stable SHA-256 over shocks, labels, regimes and horizon."""
    digest = hashlib.sha256()
    digest.update(np.ascontiguousarray(scenarios.shocks, dtype=np.float64).tobytes())
    digest.update(
        repr(
            (
                scenarios.horizon_days,
                scenarios.labels,
                tuple(str(regime) for regime in scenarios.regimes),
                scenarios.source,
            )
        ).encode()
    )
    return digest.hexdigest()


@dataclass
class RiskCache:
    """Bounded P&L cache keyed by book hash, market hash, seed and scenario digest."""

    max_entries: int = 8
    _store: dict[str, PnLMatrix] = field(default_factory=dict)
    hits: int = 0
    misses: int = 0

    def __post_init__(self) -> None:
        if self.max_entries <= 0:
            raise ValueError("max_entries must be positive")

    def get(self, key: str) -> PnLMatrix | None:
        value = self._store.get(key)
        if value is None:
            self.misses += 1
            return None
        self.hits += 1
        return value

    def put(self, key: str, value: PnLMatrix) -> None:
        if key not in self._store and len(self._store) >= self.max_entries:
            oldest = next(iter(self._store))
            del self._store[oldest]
        self._store[key] = value

    def clear(self) -> None:
        self._store.clear()
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        return len(self._store)


@dataclass(frozen=True)
class RiskContext:
    """One book, one scenario set and one base P&L matrix."""

    positions: tuple[Position, ...]
    market: MarketState
    scenarios: ScenarioSet
    pnl: PnLMatrix
    seed: int
    cache_key: str

    @property
    def strategy_ids(self) -> tuple[str, ...]:
        return self.pnl.strategy_ids

    def es(self, confidence: float = 0.95) -> VarEs:
        return var_es(self.pnl.losses(), confidence)

    def with_candidate(self, candidate: Iterable[Position]) -> PnLMatrix:
        """Base P&L plus candidate columns, repricing only the candidate.

        P&L is additive across positions, so candidate columns are computed on
        the candidate book alone and added to the base matrix. A candidate that
        reuses an existing strategy id adds to that column.
        """
        cand = list(candidate)
        if not cand:
            return self.pnl
        candidate_pnl = build_pnl_matrix(cand, self.market, self.scenarios)
        strategy_ids = tuple(sorted(set(self.pnl.strategy_ids) | set(candidate_pnl.strategy_ids)))
        column_of = {strategy_id: index for index, strategy_id in enumerate(strategy_ids)}
        values = np.zeros((len(self.scenarios), len(strategy_ids)), dtype=np.float64)
        for source in (self.pnl, candidate_pnl):
            for index, strategy_id in enumerate(source.strategy_ids):
                values[:, column_of[strategy_id]] += source.values[:, index]
        return PnLMatrix(
            values=values,
            strategy_ids=strategy_ids,
            scenario_labels=self.pnl.scenario_labels,
            horizon_days=self.pnl.horizon_days,
        )


def build_context(
    book: Iterable[Position],
    market: MarketState,
    seed: int,
    *,
    k: int = DEFAULT_K,
    horizon_days: float = DEFAULT_HORIZON_DAYS,
    scenarios: ScenarioSet | None = None,
    history: ScenarioHistory | None = None,
    history_regimes: Sequence[RegimeState] | None = None,
    cache: RiskCache | None = None,
) -> RiskContext:
    """Build a context, reusing a cached base P&L matrix when possible."""
    if seed < 0:
        raise ValueError("seed must be non-negative")
    if k <= 0:
        raise ValueError("k must be positive")
    if horizon_days <= 0:
        raise ValueError("horizon_days must be positive")

    positions = tuple(book)
    if scenarios is None:
        scenarios = scenario_set_for(
            seed,
            market,
            k=k,
            horizon_days=horizon_days,
            history=history,
            history_regimes=history_regimes,
        )
    cache_key = (
        f"{book_signature(positions)}:{market_signature(market)}:{seed}:"
        f"{scenario_signature(scenarios)}"
    )
    pnl = cache.get(cache_key) if cache is not None else None
    if pnl is None:
        pnl = build_pnl_matrix(positions, market, scenarios)
        if cache is not None:
            cache.put(cache_key, pnl)
    return RiskContext(
        positions=positions,
        market=market,
        scenarios=scenarios,
        pnl=pnl,
        seed=seed,
        cache_key=cache_key,
    )


__all__ = [
    "DEFAULT_HISTORY_ROWS",
    "DEFAULT_HORIZON_DAYS",
    "DEFAULT_K",
    "RiskCache",
    "RiskContext",
    "book_signature",
    "build_context",
    "market_signature",
    "regimes_from_shocks",
    "scenario_set_for",
    "scenario_signature",
    "synthetic_history",
]
