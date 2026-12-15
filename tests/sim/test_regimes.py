"""Registered EWMA regime rules, warm-up, and causal rolling baseline."""

import numpy as np

from guardian_risk.regime import RegimeState
from guardian_sim.regimes import realised_regimes


def test_registered_ewma_baseline_and_dwell() -> None:
    warm = np.full(14, 0.01)
    returns = np.array([0.01, 0.05, 0.001, 0.001, 0.001, 0.001])
    result = realised_regimes(returns, warm)
    assert result.simulated
    assert np.isclose(result.vol[0], 0.01 * np.sqrt(365))
    assert np.isclose(result.vol[1] ** 2, 0.5 * (0.01**2 + 0.05**2) * 365)
    assert np.isclose(result.baseline[1], 0.01 * np.sqrt(365))
    assert result.labels[1] == RegimeState.STRESS
    assert result.labels[2] == RegimeState.STRESS
    assert result.labels[-1] != RegimeState.STRESS
    extended = realised_regimes(np.r_[returns, 0.9], warm)
    np.testing.assert_array_equal(extended.vol[:-1], result.vol)
    assert extended.labels[:-1] == result.labels


def test_warmup_required_and_constant_tape_normal() -> None:
    import pytest

    with pytest.raises(ValueError, match="14"):
        realised_regimes(np.array([0.01]), np.zeros(13))
    result = realised_regimes(np.full(50, 0.01), np.full(14, 0.01))
    assert set(result.labels) == {RegimeState.NORMAL}
    assert all(np.isclose(x, 0.01 * np.sqrt(365)) for x in result.baseline)
