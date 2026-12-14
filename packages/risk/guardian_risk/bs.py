"""Vectorised Black-Scholes pricing and greeks.

All functions are pure: no network, clock or randomness. Inputs may be scalars
or NumPy arrays and broadcast together. Returned values are always arrays.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

import numpy as np
from numpy.typing import NDArray
from scipy.stats import norm

FloatArray = NDArray[np.float64]
FloatInput = float | FloatArray
OptionKind = Literal["call", "put"]


@dataclass(frozen=True)
class Greeks:
    """Option sensitivities in Black-Scholes units.

    delta = dV/dS, gamma = d2V/dS2, vega = dV/dsigma (per 1.0 vol),
    theta = dV/dt (per year, negative for long options), rho = dV/dr.
    """

    delta: FloatArray
    gamma: FloatArray
    vega: FloatArray
    theta: FloatArray
    rho: FloatArray


def _validate_kind(kind: str) -> OptionKind:
    if kind not in ("call", "put"):
        raise ValueError(f"kind must be 'call' or 'put', got {kind!r}")
    return cast(OptionKind, kind)


def _as_array(value: FloatInput, name: str) -> FloatArray:
    array = np.asarray(value, dtype=np.float64)
    if np.any(np.isnan(array)):
        raise ValueError(f"{name} contains NaN")
    return array


def _prepare(
    spot: FloatInput,
    strike: FloatInput,
    tau: FloatInput,
    sigma: FloatInput,
    rate: FloatInput,
    dividend: FloatInput,
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray, FloatArray, FloatArray]:
    inputs = [
        _as_array(spot, "spot"),
        _as_array(strike, "strike"),
        _as_array(tau, "tau"),
        _as_array(sigma, "sigma"),
        _as_array(rate, "rate"),
        _as_array(dividend, "dividend"),
    ]
    if np.any(inputs[0] <= 0):
        raise ValueError("spot must be positive")
    if np.any(inputs[1] <= 0):
        raise ValueError("strike must be positive")
    if np.any(inputs[2] < 0):
        raise ValueError("tau must be non-negative")
    if np.any(inputs[3] < 0):
        raise ValueError("sigma must be non-negative")
    broadcast = np.broadcast_arrays(*inputs)
    spot_a, strike_a, tau_a, sigma_a, rate_a, div_a = (
        cast(FloatArray, broadcast[index]) for index in range(6)
    )
    return spot_a, strike_a, tau_a, sigma_a, rate_a, div_a


def _d1_d2(
    spot: FloatArray,
    strike: FloatArray,
    tau: FloatArray,
    sigma: FloatArray,
    rate: FloatArray,
    dividend: FloatArray,
) -> tuple[FloatArray, FloatArray]:
    safe_tau = np.maximum(tau, 1e-12)
    safe_sigma = np.maximum(sigma, 1e-12)
    sqrt_tau = np.sqrt(safe_tau)
    d1 = (np.log(spot / strike) + (rate - dividend + 0.5 * sigma**2) * safe_tau) / (
        safe_sigma * sqrt_tau
    )
    d2 = d1 - safe_sigma * sqrt_tau
    return cast(FloatArray, d1), cast(FloatArray, d2)


def bs_price(
    spot: FloatInput,
    strike: FloatInput,
    tau: FloatInput,
    sigma: FloatInput,
    rate: FloatInput = 0.0,
    dividend: FloatInput = 0.0,
    kind: str = "call",
) -> FloatArray:
    """Black-Scholes price.

    call = S e^{-q tau} N(d1) - K e^{-r tau} N(d2)
    put  = K e^{-r tau} N(-d2) - S e^{-q tau} N(-d1)
    with d1 = (ln(S/K) + (r - q + sigma^2/2) tau) / (sigma sqrt(tau)),
    d2 = d1 - sigma sqrt(tau). At tau = 0 the intrinsic value is returned.
    """
    option_kind = _validate_kind(kind)
    spot_a, strike_a, tau_a, sigma_a, rate_a, div_a = _prepare(
        spot, strike, tau, sigma, rate, dividend
    )
    d1, d2 = _d1_d2(spot_a, strike_a, tau_a, sigma_a, rate_a, div_a)
    discount_r = np.exp(-rate_a * tau_a)
    discount_q = np.exp(-div_a * tau_a)
    if option_kind == "call":
        value = spot_a * discount_q * norm.cdf(d1) - strike_a * discount_r * norm.cdf(d2)
    else:
        value = strike_a * discount_r * norm.cdf(-d2) - spot_a * discount_q * norm.cdf(-d1)
    intrinsic = intrinsic_value(spot_a, strike_a, option_kind)
    return cast(FloatArray, np.where(tau_a <= 0, intrinsic, value))


def bs_greeks(
    spot: FloatInput,
    strike: FloatInput,
    tau: FloatInput,
    sigma: FloatInput,
    rate: FloatInput = 0.0,
    dividend: FloatInput = 0.0,
    kind: str = "call",
) -> Greeks:
    """Black-Scholes greeks in standard units (vega per 1.0 vol, theta per year).

    delta_call = e^{-q tau} N(d1)
    delta_put  = -e^{-q tau} N(-d1)
    gamma      = e^{-q tau} n(d1) / (S sigma sqrt(tau))
    vega       = S e^{-q tau} n(d1) sqrt(tau)
    theta_call = -S e^{-q tau} n(d1) sigma / (2 sqrt(tau))
                 - r K e^{-r tau} N(d2) + q S e^{-q tau} N(d1)
    theta_put  = -S e^{-q tau} n(d1) sigma / (2 sqrt(tau))
                 + r K e^{-r tau} N(-d2) - q S e^{-q tau} N(-d1)
    rho_call   = K tau e^{-r tau} N(d2)
    rho_put    = -K tau e^{-r tau} N(-d2)
    """
    option_kind = _validate_kind(kind)
    spot_a, strike_a, tau_a, sigma_a, rate_a, div_a = _prepare(
        spot, strike, tau, sigma, rate, dividend
    )
    d1, d2 = _d1_d2(spot_a, strike_a, tau_a, sigma_a, rate_a, div_a)
    sqrt_tau = np.sqrt(np.maximum(tau_a, 1e-12))
    pdf_d1 = norm.pdf(d1)
    discount_r = np.exp(-rate_a * tau_a)
    discount_q = np.exp(-div_a * tau_a)

    if option_kind == "call":
        delta_raw = discount_q * norm.cdf(d1)
        theta_raw = (
            -spot_a * discount_q * pdf_d1 * sigma_a / (2 * sqrt_tau)
            - rate_a * strike_a * discount_r * norm.cdf(d2)
            + div_a * spot_a * discount_q * norm.cdf(d1)
        )
        rho_raw = strike_a * tau_a * discount_r * norm.cdf(d2)
    else:
        delta_raw = -discount_q * norm.cdf(-d1)
        theta_raw = (
            -spot_a * discount_q * pdf_d1 * sigma_a / (2 * sqrt_tau)
            + rate_a * strike_a * discount_r * norm.cdf(-d2)
            - div_a * spot_a * discount_q * norm.cdf(-d1)
        )
        rho_raw = -strike_a * tau_a * discount_r * norm.cdf(-d2)

    gamma_raw = discount_q * pdf_d1 / (spot_a * np.maximum(sigma_a, 1e-12) * sqrt_tau)
    vega_raw = spot_a * discount_q * pdf_d1 * sqrt_tau

    live = tau_a > 0
    if option_kind == "call":
        expiry_delta = (spot_a > strike_a).astype(np.float64)
    else:
        expiry_delta = -(spot_a < strike_a).astype(np.float64)
    delta = np.where(live, delta_raw, expiry_delta)
    zero = np.zeros_like(delta_raw)
    return Greeks(
        delta=cast(FloatArray, delta),
        gamma=cast(FloatArray, np.where(live, gamma_raw, zero)),
        vega=cast(FloatArray, np.where(live, vega_raw, zero)),
        theta=cast(FloatArray, np.where(live, theta_raw, zero)),
        rho=cast(FloatArray, np.where(live, rho_raw, zero)),
    )


def intrinsic_value(spot: FloatInput, strike: FloatInput, kind: str = "call") -> FloatArray:
    """Intrinsic value: max(S - K, 0) for calls, max(K - S, 0) for puts."""
    option_kind = _validate_kind(kind)
    spot_a, strike_a = np.broadcast_arrays(_as_array(spot, "spot"), _as_array(strike, "strike"))
    spot_b = cast(FloatArray, spot_a)
    strike_b = cast(FloatArray, strike_a)
    if option_kind == "call":
        return cast(FloatArray, np.maximum(spot_b - strike_b, 0.0))
    return cast(FloatArray, np.maximum(strike_b - spot_b, 0.0))


__all__ = ["Greeks", "bs_greeks", "bs_price", "intrinsic_value"]
