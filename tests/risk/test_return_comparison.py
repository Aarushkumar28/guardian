"""Independent numeric references for observed-return analytics."""

import math

import pytest

from guardian_risk.return_comparison import (
    ReturnBar,
    aggregate,
    align,
    coefficient,
    rolling,
)


@pytest.mark.parametrize(
    ("left", "right", "method", "expected"),
    [
        ([1, 2, 3], [2, 4, 6], "pearson", 1),
        ([1, 2, 3], [6, 4, 2], "pearson", -1),
        ([1, 2, 3], [1, 3, 2], "pearson", 0.5),
        ([1, 1, 3, 4], [4, 3, 2, 1], "spearman", -0.9486832980505138),
        ([1, 2, 3], [1, 4, 9], "spearman", 1),
    ],
)
def test_reference_coefficients(left, right, method, expected):
    assert coefficient(left, right, method, minimum=3).value == pytest.approx(expected)


def test_structured_unavailable_and_nonfinite():
    assert coefficient([0, 0, 0], [1, 2, 3], "pearson", minimum=3).reason == "constant"
    assert coefficient([1, 2], [2, 3], "spearman", minimum=3).reason == "insufficient"
    assert coefficient([1, math.inf, 3], [2, 3, 4], "pearson", minimum=3).reason == "invalid"


def test_complete_utc_periods_only_and_real_zero():
    data = [ReturnBar(t, 0.01 if t < 3600 else 0, 100) for t in range(0, 7201, 300)]
    out = aggregate(data, 3600)
    assert out[3600] == pytest.approx(1.01**11 - 1)
    assert out[7200] == 0
    assert aggregate([b for b in data if b.ts != 1800], 3600) == {7200: 0}
    assert aggregate([ReturnBar(300, 0.1, 0), ReturnBar(600, 0.1, 100)], 300) == {}
    with pytest.raises(ValueError, match="duplicate"):
        aggregate([*data, data[0]], 3600)


def test_asymmetric_alignment_and_rolling_gaps():
    rows = align({300: 0, 600: 1, 900: 2, 1500: -4}, {600: 6, 900: 3, 1200: 3, 1500: 1})
    assert rows == [(600, 1, 6), (900, 2, 3), (1500, -4, 1)]
    points = rolling(rows, "pearson", 2, 300)
    assert points == [(900, pytest.approx(-1)), (1500, None)]
    series = [(300, 1, 1), (600, 2, 2), (900, 3, 1)]
    assert rolling(series[:2], "pearson", 2, 300) == rolling(series, "pearson", 2, 300)[:1]
