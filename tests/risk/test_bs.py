"""Tests for vectorised Black-Scholes pricing and greeks."""

from __future__ import annotations

import numpy as np
import pytest
from numpy.testing import assert_allclose

from guardian_risk.bs import Greeks, bs_greeks, bs_price, intrinsic_value

SPOT = np.array([90.0, 100.0, 110.0])
STRIKE = np.array([100.0, 100.0, 100.0])
TAU = np.array([1.0, 0.5, 0.25])
SIGMA = np.array([0.2, 0.3, 0.4])
RATE = np.array([0.05, 0.04, 0.03])
DIVIDEND = np.array([0.01, 0.02, 0.0])


def test_known_call_price() -> None:
    price = bs_price(100.0, 100.0, 1.0, 0.2, 0.05)
    assert_allclose(price, 10.45058357, rtol=1e-8)


def test_put_call_parity_with_dividend() -> None:
    call = bs_price(SPOT, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "call")
    put = bs_price(SPOT, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "put")
    parity = SPOT * np.exp(-DIVIDEND * TAU) - STRIKE * np.exp(-RATE * TAU)
    assert_allclose(call - put, parity, rtol=1e-10, atol=1e-10)


def test_greeks_match_finite_differences() -> None:
    h_spot = 1e-3
    h_sigma = 1e-5
    h_tau = 1e-5
    greeks = bs_greeks(SPOT, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "call")

    up = bs_price(SPOT + h_spot, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "call")
    down = bs_price(SPOT - h_spot, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "call")
    assert_allclose(greeks.delta, (up - down) / (2 * h_spot), rtol=1e-6, atol=1e-7)

    delta_up = bs_greeks(SPOT + h_spot, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "call").delta
    delta_down = bs_greeks(SPOT - h_spot, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "call").delta
    assert_allclose(greeks.gamma, (delta_up - delta_down) / (2 * h_spot), rtol=1e-4, atol=1e-5)

    vega_up = bs_price(SPOT, STRIKE, TAU, SIGMA + h_sigma, RATE, DIVIDEND, "call")
    vega_down = bs_price(SPOT, STRIKE, TAU, SIGMA - h_sigma, RATE, DIVIDEND, "call")
    assert_allclose(greeks.vega, (vega_up - vega_down) / (2 * h_sigma), rtol=1e-5, atol=1e-5)

    theta_up = bs_price(SPOT, STRIKE, TAU + h_tau, SIGMA, RATE, DIVIDEND, "call")
    theta_down = bs_price(SPOT, STRIKE, TAU - h_tau, SIGMA, RATE, DIVIDEND, "call")
    assert_allclose(greeks.theta, -(theta_up - theta_down) / (2 * h_tau), rtol=1e-4, atol=1e-4)


def test_put_greeks_match_finite_differences() -> None:
    h_spot = 1e-3
    greeks = bs_greeks(SPOT, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "put")
    up = bs_price(SPOT + h_spot, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "put")
    down = bs_price(SPOT - h_spot, STRIKE, TAU, SIGMA, RATE, DIVIDEND, "put")
    assert_allclose(greeks.delta, (up - down) / (2 * h_spot), rtol=1e-6, atol=1e-7)


def test_scalar_inputs_return_arrays() -> None:
    price = bs_price(100.0, 100.0, 1.0, 0.2, 0.05, 0.0, "put")
    greeks = bs_greeks(100.0, 100.0, 1.0, 0.2, 0.05)
    assert isinstance(price, np.ndarray)
    assert price.shape == ()
    assert isinstance(greeks, Greeks)
    assert greeks.delta.shape == ()


def test_expiry_returns_intrinsic_and_zero_greeks() -> None:
    call = bs_price(SPOT, STRIKE, 0.0, SIGMA, RATE)
    put = bs_price(SPOT, STRIKE, 0.0, SIGMA, RATE, kind="put")
    assert_allclose(call, np.maximum(SPOT - STRIKE, 0.0))
    assert_allclose(put, np.maximum(STRIKE - SPOT, 0.0))
    greeks = bs_greeks(SPOT, STRIKE, 0.0, SIGMA, RATE, kind="call")
    assert_allclose(greeks.gamma, 0.0)
    assert_allclose(greeks.vega, 0.0)
    assert_allclose(greeks.theta, 0.0)


def test_intrinsic_value() -> None:
    assert_allclose(intrinsic_value(SPOT, STRIKE, "call"), np.maximum(SPOT - STRIKE, 0.0))
    assert_allclose(intrinsic_value(SPOT, STRIKE, "put"), np.maximum(STRIKE - SPOT, 0.0))


def test_invalid_kind_rejected() -> None:
    with pytest.raises(ValueError, match="kind"):
        bs_price(100.0, 100.0, 1.0, 0.2, 0.05, kind="straddle")


def test_negative_volatility_rejected() -> None:
    with pytest.raises(ValueError, match="sigma"):
        bs_price(100.0, 100.0, 1.0, -0.2, 0.05)
