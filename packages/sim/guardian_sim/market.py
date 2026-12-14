"""Seeded synthetic markets for the Guardian replay.

The model is deliberately small and deterministic: one log-variance process per
underlying, correlated BTC/ETH return shocks, jumps whose intensity rises with
the variance state, and an explicit stress level that lifts correlation and
vol-of-vol. Strategy correlation is never hard-coded; any collision in the
replay is emergent from the two return series.

ATM IV is a function of the variance state plus a negative skew term, and
regime labels are classified from the vol state with hysteresis. Every preset
is simulated data and says so through the ``simulated`` flag on the objects it
produces. Nothing here reads the wall clock or a network.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Final

import numpy as np
from numpy.typing import NDArray

from guardian_risk.models import MarketState
from guardian_risk.regime import RegimeState
from guardian_sim.regimes import realised_regimes

FloatArray = NDArray[np.float64]
TRADING_DAYS: Final = 365
DEFAULT_RATE: Final = 0.04
INTRADAY_HOURS: Final = (10, 12, 14, 16)


@dataclass(frozen=True)
class MarketPreset:
    """Parameters for one synthetic market scenario.

    Volatility thresholds are expressed as multiples of the preset's base
    annual vol, so a preset reads the same whatever level it starts from.
    """

    name: str
    description: str
    days: int
    start_date: date
    btc_vol: float
    eth_vol: float
    btc_drift: float = 0.05
    eth_drift: float = 0.03
    rho_calm: float = 0.55
    rho_stress: float = 0.90
    base_jump_prob: float = 0.015
    stress_jump_prob: float = 0.12
    jump_mean_btc: float = -0.012
    jump_mean_eth: float = -0.016
    jump_std: float = 0.025
    vol_vol: float = 0.12
    mean_reversion: float = 0.06
    spike_day: int | None = None
    spike_vol_multiple: float = 3.0
    regime_decay: float = 0.04
    spike_return_btc: float = -0.070
    spike_return_eth: float = -0.090
    calm_enter: float = 1.05
    calm_exit: float = 1.15
    stress_enter: float = 1.50
    stress_exit: float = 1.35
    simulated: bool = True

    def __post_init__(self) -> None:
        if self.days < 10:
            raise ValueError("a preset needs at least 10 trading days")
        if self.btc_vol <= 0 or self.eth_vol <= 0:
            raise ValueError("base volatilities must be positive")
        if not 0.0 <= self.rho_calm < self.rho_stress < 1.0:
            raise ValueError("correlations must satisfy 0 <= calm < stress < 1")
        if self.spike_day is not None and not 0 <= self.spike_day < self.days:
            raise ValueError("spike_day must lie inside the preset window")
        if self.spike_vol_multiple <= 1.0:
            raise ValueError("spike_vol_multiple must exceed 1")
        if self.regime_decay <= 0:
            raise ValueError("regime_decay must be positive")
        if not 0.0 < self.calm_enter < self.calm_exit < self.stress_exit < self.stress_enter:
            raise ValueError("regime bands must increase: calm_enter < calm_exit < exit < enter")


@dataclass(frozen=True)
class MarketPath:
    """One realised synthetic path, in trading-day order."""

    preset: MarketPreset
    seed: int
    dates: tuple[date, ...]
    spot: dict[str, FloatArray]
    atm_iv: dict[str, FloatArray]
    annual_vol: dict[str, FloatArray]
    returns: dict[str, FloatArray]
    shocks: FloatArray
    regimes: tuple[RegimeState, ...]
    spike_index: int
    rate: float = DEFAULT_RATE
    simulated: bool = True

    def __len__(self) -> int:
        return len(self.dates)


PRESETS: dict[str, MarketPreset] = {
    "calm_to_spike": MarketPreset(
        name="calm_to_spike",
        description="Calm BTC/ETH tape with a vol-and-spot regime shift about three weeks in.",
        days=70,
        start_date=date(2026, 1, 5),
        btc_vol=0.38,
        eth_vol=0.52,
        spike_day=21,
        spike_vol_multiple=3.0,
        spike_return_btc=-0.070,
        spike_return_eth=-0.090,
        mean_reversion=0.035,
    ),
    "volmageddon_2018": MarketPreset(
        name="volmageddon_2018",
        description="February 2018 style short-vol unwind: a fast two-day vol shock.",
        days=45,
        start_date=date(2018, 2, 1),
        btc_vol=0.45,
        eth_vol=0.62,
        spike_day=2,
        spike_vol_multiple=2.2,
        spike_return_btc=-0.035,
        spike_return_eth=-0.050,
        mean_reversion=0.12,
        stress_enter=1.40,
        stress_exit=1.25,
    ),
    "covid_march_2020": MarketPreset(
        name="covid_march_2020",
        description="March 2020 style cross-asset crash with a sustained vol regime.",
        days=45,
        start_date=date(2020, 2, 24),
        btc_vol=0.35,
        eth_vol=0.50,
        spike_day=5,
        spike_vol_multiple=3.6,
        spike_return_btc=-0.120,
        spike_return_eth=-0.150,
        rho_calm=0.50,
        rho_stress=0.92,
        mean_reversion=0.04,
    ),
}


PRESETS["long_run"] = replace(
    PRESETS["calm_to_spike"],
    name="long_run",
    days=150,
    description="Three 50-day simulated volatility episodes with continuous prices.",
)


def list_presets() -> tuple[str, ...]:
    """Preset names in a stable order for the Compare screen."""
    return tuple(PRESETS)


def _trading_days(start: date, count: int) -> tuple[date, ...]:
    days: list[date] = []
    current = start
    while len(days) < count:
        days.append(current)
        current += timedelta(days=1)
    return tuple(days)


def _regime(
    vol_ratio: float,
    previous: RegimeState | None,
    preset: MarketPreset,
) -> RegimeState:
    """Classify the vol state with asymmetric entry and exit bands."""
    if previous is RegimeState.STRESS:
        return RegimeState.STRESS if vol_ratio >= preset.stress_exit else RegimeState.NORMAL
    if previous is RegimeState.CALM:
        return RegimeState.CALM if vol_ratio <= preset.calm_exit else RegimeState.NORMAL
    if vol_ratio >= preset.stress_enter:
        return RegimeState.STRESS
    if vol_ratio <= preset.calm_enter:
        return RegimeState.CALM
    return RegimeState.NORMAL


def _correlation(stress_level: float, preset: MarketPreset) -> float:
    blend = float(np.clip(stress_level, 0.0, 1.0))
    return preset.rho_calm + (preset.rho_stress - preset.rho_calm) * blend


def _stress_level(annual_vol: float, base_vol: float) -> float:
    return max(annual_vol / base_vol - 1.0, 0.0)


def _generate_market_path(
    preset: str | MarketPreset,
    seed: int,
) -> MarketPath:
    """Generate one seeded path.

    Each underlying has a log-variance state that mean-reverts to a target
    variance. On ``spike_day`` the variance and its target both jump by
    ``spike_vol_multiple`` and a return shock is applied, so a spike becomes a
    persistent regime shift rather than a single print. Correlation and
    vol-of-vol rise with the current stress level.
    """
    if seed < 0:
        raise ValueError("seed must be non-negative")
    if isinstance(preset, str):
        try:
            chosen = PRESETS[preset]
        except KeyError as error:
            raise ValueError(f"unknown preset {preset!r}") from error
    else:
        chosen = preset

    if chosen.name == "long_run" and chosen.spike_day is not None:
        return _long_run(chosen, seed)

    rng = np.random.default_rng(seed)
    dates = _trading_days(chosen.start_date, chosen.days)
    count = len(dates)
    base_vol = 0.5 * (chosen.btc_vol + chosen.eth_vol)
    base_variance = {"BTC": chosen.btc_vol**2, "ETH": chosen.eth_vol**2}
    variance = dict(base_variance)
    spot = {"BTC": 100_000.0, "ETH": 4_000.0}
    spot_path = {"BTC": np.empty(count), "ETH": np.empty(count)}
    annual_vol = {"BTC": np.empty(count), "ETH": np.empty(count)}
    atm_iv = {"BTC": np.empty(count), "ETH": np.empty(count)}
    returns = {"BTC": np.empty(count), "ETH": np.empty(count)}
    regimes: list[RegimeState] = []
    previous_regime: RegimeState | None = None

    for index in range(count):
        if index == chosen.spike_day:
            variance = {
                key: value * chosen.spike_vol_multiple**2 for key, value in variance.items()
            }
        regime_lift = 1.0
        if chosen.spike_day is not None and index >= chosen.spike_day:
            regime_lift = 1.0 + (chosen.spike_vol_multiple**2 - 1.0) * float(
                np.exp(-chosen.regime_decay * (index - chosen.spike_day))
            )
        target_variance = {key: value * regime_lift for key, value in base_variance.items()}

        level = 0.5 * (float(np.sqrt(variance["BTC"])) + float(np.sqrt(variance["ETH"]))) / base_vol
        stress_level = max(level - 1.0, 0.0)
        vol_of_vol = chosen.vol_vol * (1.0 + 1.5 * min(stress_level, 1.5))
        rho = _correlation(stress_level, chosen)
        common = float(rng.normal())
        independent = float(rng.normal())
        z_btc = common
        z_eth = rho * common + float(np.sqrt(max(1.0 - rho**2, 0.0))) * independent
        jump_prob = chosen.base_jump_prob + (chosen.stress_jump_prob - chosen.base_jump_prob) * min(
            stress_level, 1.0
        )

        for underlying in ("BTC", "ETH"):
            log_variance = float(np.log(variance[underlying]))
            log_variance += chosen.mean_reversion * (
                float(np.log(target_variance[underlying])) - log_variance
            )
            log_variance += vol_of_vol * float(rng.normal())
            variance[underlying] = float(np.exp(log_variance))

        v_btc = variance["BTC"]
        v_eth = variance["ETH"]
        daily_btc = v_btc / TRADING_DAYS
        daily_eth = v_eth / TRADING_DAYS
        jump_btc = (
            float(rng.normal(chosen.jump_mean_btc, chosen.jump_std))
            if rng.random() < jump_prob
            else 0.0
        )
        jump_eth = (
            float(rng.normal(chosen.jump_mean_eth, chosen.jump_std))
            if rng.random() < jump_prob
            else 0.0
        )
        r_btc = (
            chosen.btc_drift / TRADING_DAYS
            - 0.5 * daily_btc
            + float(np.sqrt(daily_btc)) * z_btc
            + jump_btc
        )
        r_eth = (
            chosen.eth_drift / TRADING_DAYS
            - 0.5 * daily_eth
            + float(np.sqrt(daily_eth)) * z_eth
            + jump_eth
        )
        if index == chosen.spike_day:
            r_btc += chosen.spike_return_btc
            r_eth += chosen.spike_return_eth

        spot["BTC"] *= float(np.exp(r_btc))
        spot["ETH"] *= float(np.exp(r_eth))
        spot_path["BTC"][index] = spot["BTC"]
        spot_path["ETH"][index] = spot["ETH"]
        returns["BTC"][index] = r_btc
        returns["ETH"][index] = r_eth

        for underlying, r_value, v_value in (
            ("BTC", r_btc, v_btc),
            ("ETH", r_eth, v_eth),
        ):
            recent_spot = float(np.mean(spot_path[underlying][max(index - 19, 0) : index + 1]))
            vol = float(np.sqrt(v_value))
            annual_vol[underlying][index] = vol
            skew = 0.65 * max(-r_value, 0.0) + 0.08 * max(1.0 - spot[underlying] / recent_spot, 0.0)
            atm_iv[underlying][index] = float(np.clip(vol * 1.08 + skew, 0.12, 3.0))

        state_vol = 0.5 * (annual_vol["BTC"][index] + annual_vol["ETH"][index])
        previous_regime = _regime(float(state_vol) / base_vol, previous_regime, chosen)
        regimes.append(previous_regime)

    d_iv = {key: np.zeros(count) for key in ("BTC", "ETH")}
    for underlying in ("BTC", "ETH"):
        d_iv[underlying][1:] = np.diff(atm_iv[underlying])

    shocks = np.column_stack([returns["BTC"], returns["ETH"], d_iv["BTC"], d_iv["ETH"]]).astype(
        np.float64
    )
    resolved_spike = (
        chosen.spike_day if chosen.spike_day is not None else int(np.argmax(annual_vol["BTC"]))
    )
    return MarketPath(
        preset=chosen,
        seed=seed,
        dates=dates,
        spot={key: np.asarray(value, dtype=np.float64) for key, value in spot_path.items()},
        atm_iv={key: np.asarray(value, dtype=np.float64) for key, value in atm_iv.items()},
        annual_vol={key: np.asarray(value, dtype=np.float64) for key, value in annual_vol.items()},
        returns={key: np.asarray(value, dtype=np.float64) for key, value in returns.items()},
        shocks=shocks,
        regimes=tuple(regimes),
        spike_index=resolved_spike,
        rate=DEFAULT_RATE,
    )


def generate_market_path(preset: str | MarketPreset, seed: int) -> MarketPath:
    """Generate unchanged prices then apply registered rolling labels with 14 warm days."""
    path = _generate_market_path(preset, seed)
    warm = _generate_market_path(
        replace(
            path.preset,
            name="regime_warmup",
            days=14,
            spike_day=None,
            start_date=path.dates[0] - timedelta(days=14),
        ),
        seed + 2000,
    )
    labels = realised_regimes(path.returns["BTC"], warm.returns["BTC"])
    return replace(path, regimes=labels.labels)


def _long_run(preset: MarketPreset, seed: int) -> MarketPath:
    """Three fixed 50-day cycles; unchanged model parameters, seeds seed+i.

    Vol state resets at cycle boundaries; spot remains continuous. This is a
    designed statistics preset, not a fit or a reconstruction of market history.
    """
    episodes = [
        _generate_market_path(
            replace(
                preset,
                name="long_run_episode",
                days=50,
                start_date=preset.start_date + timedelta(days=50 * i),
            ),
            seed + i,
        )
        for i in range(3)
    ]
    returns = {u: np.concatenate([p.returns[u] for p in episodes]) for u in ("BTC", "ETH")}
    spot = {
        u: initial * np.exp(np.cumsum(returns[u]))
        for u, initial in (("BTC", 100_000.0), ("ETH", 4_000.0))
    }
    iv = {u: np.concatenate([p.atm_iv[u] for p in episodes]) for u in spot}
    vol = {u: np.concatenate([p.annual_vol[u] for p in episodes]) for u in spot}
    shocks = np.column_stack(
        [
            returns["BTC"],
            returns["ETH"],
            np.diff(iv["BTC"], prepend=iv["BTC"][0]),
            np.diff(iv["ETH"], prepend=iv["ETH"][0]),
        ]
    )
    return MarketPath(
        preset,
        seed,
        tuple(d for p in episodes for d in p.dates),
        spot,
        iv,
        vol,
        returns,
        shocks,
        tuple(r for p in episodes for r in p.regimes),
        episodes[0].spike_index,
    )


def market_state(path: MarketPath, index: int, fraction: float = 1.0) -> MarketState:
    """Build a market state at an intraday fraction of one trading day.

    ``fraction`` 1.0 is the daily close; smaller values interpolate spot in log
    space and IV linearly from the previous close. The timestamp changes with
    every fraction, so a cache keyed on the market state never reuses a tick.
    """
    if not 0 <= index < len(path.dates):
        raise ValueError("index must lie inside the path")
    if not 0.0 < fraction <= 1.0:
        raise ValueError("fraction must lie in (0, 1]")
    if fraction == 1.0:
        spot = {key: float(values[index]) for key, values in path.spot.items()}
        iv = {key: float(values[index]) for key, values in path.atm_iv.items()}
    else:
        spot = {}
        iv = {}
        for underlying in ("BTC", "ETH"):
            previous = (
                float(path.spot[underlying][index - 1])
                if index > 0
                else float(path.spot[underlying][0] / np.exp(path.returns[underlying][0]))
            )
            current = float(path.spot[underlying][index])
            spot[underlying] = previous * float(
                np.exp(fraction * float(np.log(current / previous)))
            )
            previous_iv = (
                float(path.atm_iv[underlying][index - 1])
                if index > 0
                else float(path.atm_iv[underlying][0])
            )
            current_iv = float(path.atm_iv[underlying][index])
            iv[underlying] = previous_iv + fraction * (current_iv - previous_iv)
    ts = datetime.combine(path.dates[index], time(), tzinfo=UTC) + timedelta(days=fraction)
    return MarketState(ts=ts, spot=spot, atm_iv=iv, rate=path.rate)


__all__ = [
    "PRESETS",
    "MarketPath",
    "MarketPreset",
    "generate_market_path",
    "list_presets",
    "market_state",
]
