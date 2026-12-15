from guardian_api.experience import Recording


def test_public_recording_runs_without_external_data_and_labels_its_source() -> None:
    recording = Recording(synthetic=True)
    assert recording.synthetic
    assert recording.source_endpoint == "guardian:synthetic"
    assert recording.archive is None
    assert all(len(bars) == len(recording.bars["BTCUSD"]) for bars in recording.bars.values())


def test_public_deployment_does_not_read_delta_recordings_without_permission() -> None:
    from pathlib import Path

    from guardian_api.settings import Settings

    settings = Settings(
        _env_file=None,
        GUARDIAN_PUBLIC_DEPLOYMENT=True,
        GUARDIAN_DELTA_DISTRIBUTION_AUTHORIZED=False,
        GUARDIAN_RECORDINGS_DIR=Path("/missing-private-market-data"),
    )
    assert Recording.configured(settings).synthetic


def test_scenario_runs_use_only_prior_completed_bars_for_warmup() -> None:
    from guardian_api.experience import scenario_replay, scenario_windows

    tape = Recording(synthetic=True)
    _, windows = scenario_windows(tape)
    window = windows[0]
    run = scenario_replay(tape, window, 1000, "btc-breakout")
    assert run["simulated"] and not run["observed"]
    assert window["start"] < run["start"] < run["end"]
    assert run["frames"][0]["time"] > run["start"]
    assert all(fill["ts"] >= run["start"] for fill in run["fills"])
    assert run == scenario_replay(tape, window, 1000, "btc-breakout")


def test_experiment_uses_same_path_and_records_the_next_open_reduction() -> None:
    from guardian_api.experience import scenario_replay, scenario_windows

    tape = Recording(synthetic=True)
    _, windows = scenario_windows(tape)
    found = False
    for window in windows:
        off = scenario_replay(tape, window, 10000, "btc-breakout")
        for frame in off["frames"][:-1]:
            if frame["contracts"] < 2:
                continue
            on = scenario_replay(tape, window, 10000, "btc-breakout", trim_at=frame["time"])
            fill = on["intervention"]["fill"]
            if fill is None:
                continue
            found = True
            assert fill["side"] == "sell" and fill["ts"] == frame["time"]
            assert fill["contracts"] <= frame["contracts"] // 2
            assert fill["fee"] > 0
            assert [f for f in off["frames"] if f["time"] <= fill["ts"]] == [
                f for f in on["frames"] if f["time"] <= fill["ts"]
            ]
            break
    assert found


def test_regime_comparison_counts_flat_intervals_without_confusing_them_with_missing() -> None:
    from guardian_api.experience import compare_regimes

    rows = compare_regimes(Recording(synthetic=True), "btc-breakout", "btc-mean-reversion", 10000)
    assert all(row["aligned"]["count"] > row["rho"]["count"] for row in rows)
    assert all(0 <= row["joint_loss_frequency"] <= 1 for row in rows)


def test_two_strategy_arms_reconcile_and_require_collision() -> None:
    import pytest

    from guardian_api.desk import DeskError
    from guardian_api.experience import scenario_portfolio, scenario_windows

    tape = Recording(synthetic=True)
    _, windows = scenario_windows(tape)
    for window in windows:
        off = scenario_portfolio(tape, window, 20000, "btc-breakout", "btc-momentum")
        for frame in off["frames"][:-1]:
            if min(frame["strategies"].values()) < 2:
                continue
            on = scenario_portfolio(
                tape, window, 20000, "btc-breakout", "btc-momentum", trim_at=frame["time"]
            )
            assert sum(row["pnl"] for row in on["strategy_results"]) == pytest.approx(
                on["frames"][-1]["equity"] - 20000
            )
            assert all(
                receipt["fill"] is None or receipt["fill"]["ts"] == frame["time"]
                for receipt in on["interventions"]
            )
            assert any(receipt["fill"] for receipt in on["interventions"])
            with pytest.raises(DeskError, match="scenario_collision_required"):
                scenario_portfolio(
                    tape, window, 20000, "btc-breakout", "btc-momentum", trim_at=off["start"]
                )
            return
    pytest.fail("No synthetic collision in the fixed fixture")


def test_public_live_default_requires_explicit_distribution_authorization() -> None:
    from guardian_api.settings import Settings

    settings = Settings(
        _env_file=None,
        GUARDIAN_PUBLIC_DEPLOYMENT=True,
        GUARDIAN_MARKET_EXPERIENCE=True,
        GUARDIAN_LIVE_WORKSPACE=True,
        GUARDIAN_LIVE_MARKET_DEFAULT=True,
    )
    assert not settings.starts_in_live_market
    authorized = settings.model_copy(update={"delta_distribution_authorized": True})
    assert authorized.starts_in_live_market
