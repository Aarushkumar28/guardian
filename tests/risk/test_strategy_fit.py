import numpy as np
import pytest

from guardian_risk.strategy_fit import Fit, effective_bets, portfolio_fit, verdict


def test_known_matrices() -> None:
    for rho, expected in [
        (0, 2),
        (0.09, 2 / (1 + 0.09**2)),
        (0.72, 2 / (1 + 0.72**2)),
        (1, 1),
        (-1, 1),
    ]:
        assert effective_bets(np.array([[1, rho], [rho, 1]])) == pytest.approx(expected)


def test_verdict_boundaries() -> None:
    assert verdict(0.6) == "Same bet"
    assert verdict(0.3) == "Partly overlaps"
    assert verdict(-0.5) == "Different"


def test_common_days_allocation_and_tail() -> None:
    hours = {3600 * i: (-0.001 if i % 3 else 0.0001) for i in range(1, 721)}
    book = {"Trend": (1000.0, hours)}
    result = portfolio_fit(book, (500, hours), as_of=720 * 3600)
    assert result.days == 30
    assert result.before_bets == pytest.approx(1)
    assert result.after_bets == pytest.approx(1)
    expected = 500 * (1 - 0.999**32 * 1.0001**16)
    assert result.incremental_es == pytest.approx(expected)
    assert result.windows == 29
    early = portfolio_fit(book, (500, hours), as_of=719 * 3600)
    assert early.days == 29
    assert early.incremental_es is None
    assert early.overlap_verdict == "Needs 1 more day of history"


def test_full_window_benefit_and_sizing() -> None:
    hours = {3600 * i: (-0.001 if i % 3 else 0.0001) for i in range(1, 4321)}
    book = {"Trend": (1000.0, hours)}

    def fit(capital: float, budget: float) -> Fit:
        return portfolio_fit(
            book,
            (capital, hours),
            as_of=max(hours),
            portfolio_limit=100,
            budget_pct=budget,
        )

    result = fit(2000, 25)
    assert result.windows == 179 and result.recent_windows == 29
    assert result.diversification_benefit == pytest.approx(0, abs=1e-12)
    assert result.equal_risk_combined_es == pytest.approx(2 * result.before_es)
    assert result.standalone_es == pytest.approx(2 * result.before_es)
    amounts = [fit(2000, b).suggested_capital for b in (5, 10, 25)]
    assert amounts == sorted(amounts)
    losses = [fit(x, 25).incremental_es for x in amounts]
    assert losses == sorted(losses)
    assert 24.99 < losses[-1] <= 25
    assert fit(amounts[-1] + 0.01, 25).incremental_es > 25
    assert result.equal_risk_added_es == pytest.approx(result.before_es)


def test_benefit_accounts_for_losses_on_different_days() -> None:
    left = {3600 * i: (-0.01 if i <= 48 else 0.00001) for i in range(1, 721)}
    right = {3600 * i: (-0.01 if i > 672 else 0.00001) for i in range(1, 721)}
    result = portfolio_fit({"Trend": (1000.0, left)}, (1000.0, right), as_of=max(left))
    assert result.before_es == pytest.approx(result.standalone_es)
    assert 0 < result.diversification_benefit < 1
    assert result.diversification_benefit == pytest.approx(
        1 - result.after_es / (result.before_es + result.standalone_es)
    )


def test_shock_evidence_uses_only_complete_shared_days() -> None:
    from guardian_risk.strategy_fit import strategy_shock_results

    baseline = {3600 * i: 0.001 for i in range(1, 49)}
    candidate = {3600 * i: -0.001 for i in range(1, 48)}
    result = strategy_shock_results({"Trend": (1000, baseline)}, (500, candidate), [86400, 172800])
    assert len(result) == 1
    assert result[0].day_end == 86400
    assert result[0].current_pnl == pytest.approx(1000 * (1.001**24 - 1))
    assert result[0].candidate_pnl == pytest.approx(500 * (0.999**24 - 1))


def test_paper_suggestion_caps_and_fallbacks() -> None:
    from guardian_risk.strategy_fit import paper_size

    history = {3600 * i: (-0.001 if i % 7 else 0.0001) for i in range(1, 4321)}
    end = max(history)
    baseline = {"Trend": (1000.0, history)}
    fit = portfolio_fit(baseline, (250, history), as_of=end, portfolio_limit=1000)
    size = paper_size(fit, 250, 600)
    assert size.suggested == 300
    assert size.maximum > size.suggested
    assert fit.overlap_observations == 4320
    initial = portfolio_fit({}, (250, history), as_of=end, portfolio_limit=1000)
    assert initial.after_bets == 1
    assert paper_size(initial, 250, 300).suggested == 150
    flat = portfolio_fit(baseline, (250, dict.fromkeys(history, 0.0)), as_of=end)
    assert paper_size(flat, 250, 600).suggested is None
    assert flat.diversification_benefit is None
