"""Live paper finalization, recovery, lifecycle, and execution causality."""

import asyncio
import json
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from test_historical_paper import END, START, STEP, Tape, post

from guardian_api import live_paper
from guardian_api.catalog import Catalog
from guardian_api.custom_rules import templates
from guardian_api.custom_store import CustomStore
from guardian_api.historical_paper import PaperDesk
from guardian_api.live_paper import LiveFeed
from guardian_api.main import create_app
from guardian_api.market_data import HistoryWindow, MarketStore, ingest
from guardian_api.settings import Settings
from guardian_api.unified_paper import read_book, risk_view
from guardian_delta.live import CandleProgress, candle_update


def update(symbol: str, cutoff: int, published: int | None = None) -> dict[str, object]:
    return {
        "type": "candlestick_5m",
        "res": "5m",
        "sy": symbol,
        "cst": cutoff * 1_000_000,
        "ts": (cutoff + 1 if published is None else published) * 1_000_000,
    }


def test_boundary_requires_both_symbols_and_rejects_stale_or_malformed_updates() -> None:
    observed = CandleProgress()
    previous = START - STEP
    for symbol, ts in (("BTCUSD", START), ("ETHUSD", previous), ("BTCUSD", previous)):
        sample = candle_update(update(symbol, ts))
        assert sample is not None
        observed.observe(sample)
    assert observed.boundary == previous
    assert candle_update(update("MARK:BTCUSD", START)) is None
    assert candle_update(update("ETHUSD", START + 1)) is None
    assert candle_update(update("ETHUSD", START, previous)) is None
    assert not observed.fresh(START + 1)


class GappedTape(Tape):
    missing: int | None = None
    parallel: Barrier | None = None

    def page(self, symbol: str, resolution: str, start: int, stop: int) -> list[object]:
        if self.parallel is not None and symbol == "BTCUSD":
            self.parallel.wait(timeout=5)
        return [
            row
            for row in super().page(symbol, resolution, start, stop)
            if not (isinstance(row, dict) and symbol == "ETHUSD" and row["time"] == self.missing)
        ][::-1]


def test_gap_reconnect_restart_and_concurrent_replay_do_not_double_fill(tmp_path: Path) -> None:
    paper_path = tmp_path / "paper.db"
    market = MarketStore(tmp_path / "market.db")
    paper = PaperDesk(market, paper_path)
    paper.recover()
    now = [float(START - 1)]
    tape = GappedTape()
    feed = LiveFeed(paper, enabled=True, reader=tape, clock=lambda: now[0])
    session = feed.start()
    key = session["id"]
    assert session["start"] == START and session["end"] is None
    subscription = paper.subscribe("alpha-trend-btc", 10000, {"fast": 2, "slow": 3}, "live")
    sub_id = subscription["id"]
    paper.control_strategy(sub_id, "start", None, now=int(now[0]))
    ingest(
        Tape(),
        market,
        HistoryWindow("BTCUSD", "5m", START, END),
        now=datetime.fromtimestamp(END, UTC),
    )
    store = CustomStore(paper.store, market)
    template = templates()["ema"]
    for indicator, period in zip(template["indicators"], (2, 3), strict=True):
        indicator["period"] = period
    bot = store.save(template)["strategy_id"]
    assert store.publish(bot)["valid"]
    custom = paper.subscribe(
        bot, 10000, {}, "custom-live", version="1", session_id=key, now=int(now[0])
    )
    progress = CandleProgress()

    def tick(index: int, grace: int = 10, symbols: tuple[str, ...] = ("BTCUSD", "ETHUSD")) -> None:
        cutoff = START + index * STEP
        now[0] = float(cutoff + grace)
        for symbol in symbols:
            sample = candle_update(update(symbol, cutoff))
            assert sample is not None
            progress.observe(sample)
        feed.synchronize(key, progress)

    tick(1, symbols=("BTCUSD",))
    assert paper.session()["cursor"] == START
    tick(1, grace=1)
    assert paper.session()["cursor"] == START
    tick(1)
    tick(2)
    tick(3)
    tick(4)  # The crossing is evaluated after candle 3 closes.
    snapshot = paper.detail(sub_id)
    assert len(snapshot["signals"]) == 1
    assert snapshot["orders"][0]["eligible_open_ts"] == START + 5 * STEP
    assert not snapshot["fills"]

    tape.missing = START + 4 * STEP
    tick(6)  # No crossing the first missing ETH interval even with newer observations.
    assert paper.session()["cursor"] == START + 4 * STEP
    assert feed.status()["state"] == "gap"
    assert not paper.detail(sub_id)["fills"]

    paper = PaperDesk(market, paper_path)
    paper.recover()
    feed = LiveFeed(paper, enabled=True, reader=tape, clock=lambda: now[0])
    progress = CandleProgress()
    tape.missing = None
    for symbol in ("BTCUSD", "ETHUSD"):
        sample = candle_update(update(symbol, START + 6 * STEP))
        assert sample is not None
        progress.observe(sample)
    tape.parallel = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(feed.synchronize, key, progress) for _ in range(2)]
        assert all(result.result(timeout=8) for result in results)
    tape.parallel = None
    assert feed.status()["state"] == "connected"
    detail = paper.detail(sub_id)
    assert [fill["ts"] for fill in detail["fills"]] == [START + 5 * STEP]
    assert detail["fills"][0]["reference_open"] == 9
    assert detail["fills"][0]["execution_mode"] == "live_paper"
    custom_detail = paper.detail(custom["id"])
    assert custom_detail["instance"]["source_type"] == "CUSTOM"
    assert [(f["ts"], f["price"]) for f in custom_detail["fills"]] == [
        (detail["fills"][0]["ts"], detail["fills"][0]["price"])
    ]
    tick(6)
    assert paper.detail(sub_id) == detail
    assert len(paper.account_history(key)) == 6
    assert abs(paper.account()["reconciliation_error"]) < 1e-8

    account = paper.account()
    assert feed.valuation()["available"] is False
    original = account["positions"][0]["mark"]
    timestamp = int(now[0] * 1_000_000)
    feed.quotes.observe(
        {
            "type": "ticker",
            "sy": "BTCUSD",
            "ts": timestamp,
            "d": [{"s": "BTCUSD", "m": original * 1.1}],
        }
    )
    marked = feed.valuation()
    assert marked["available"] and marked["market_timestamp_us"] == timestamp
    gross = sum(pos["notional"] for pos in account["positions"])
    assert marked["gross_exposure"] == pytest.approx(gross * 1.1)
    assert marked["equity"] == pytest.approx(account["equity"] + gross * 0.1)
    assert marked["snapshot_id"] == feed.valuation()["snapshot_id"]
    assert marked["es95"] > 0
    assert paper.account() == account

    before_start = paper.subscribe("alpha-trend-eth", 2000, {}, "late-live")
    paper.control_strategy(before_start["id"], "start", None, now=int(now[0]))

    # The request can happen after the currently open interval began.
    paper.control_strategy(sub_id, "stop", "close", now=int(now[0]))
    tick(7)
    assert len(paper.detail(sub_id)["fills"]) == 1
    assert not paper.detail(before_start["id"])["equity"]
    tick(8)
    assert [mark["ts"] for mark in paper.detail(before_start["id"])["equity"]] == [START + 8 * STEP]
    assert [fill["ts"] for fill in paper.detail(sub_id)["fills"]] == [
        START + 5 * STEP,
        START + 7 * STEP,
    ]


def test_live_api_is_opt_in_and_keeps_comparison_modes_separate(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, GUARDIAN_DB_PATH=tmp_path / "desk.db")
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        assert client.get("/live-paper/status").json()["enabled"] is False
        assert client.post("/live-paper/session").status_code == 409

    path = tmp_path / "historical-paper.db"
    paper = PaperDesk(MarketStore(settings.market_db_path), path)
    paper.recover()
    session = LiveFeed(paper, enabled=True, reader=Tape(), clock=lambda: START - 1).start()
    sub = paper.subscribe("alpha-trend-btc", 10000, {"fast": 2, "slow": 3}, "live-test")
    paper.control_strategy(sub["id"], "start", None)
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        assert client.get("/historical-paper/session").json()["id"] == session["id"]
        assert client.get("/intelligence/eligible?mode=paper").json()["items"] == []
        assert [
            item["id"] for item in client.get("/intelligence/eligible?mode=live").json()["items"]
        ] == [sub["id"]]
        pair = post(client, "/intelligence/pair", {"mode": "live", "ids": [sub["id"], sub["id"]]})
        assert pair["pearson"]["reason"] == "insufficient"
        assert (
            client.post(
                "/intelligence/pair", json={"mode": "paper", "ids": [sub["id"], sub["id"]]}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/historical-paper/session/control",
                json={"action": "step", "session_id": session["id"], "cursor": START},
            ).status_code
            == 409
        )


def test_socket_disconnect_reopens_with_new_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        paper = PaperDesk(MarketStore(tmp_path / "market.db"), tmp_path / "paper.db")
        paper.recover()
        now = [float(START - 1)]
        feed = LiveFeed(paper, enabled=True, reader=Tape(), clock=lambda: now[0])
        feed.start()
        attempts = 0
        connected = asyncio.Event()

        class Socket:
            def __init__(self, frames: list[dict[str, object]]) -> None:
                self.frames = frames

            async def recv(self) -> str:
                if self.frames:
                    return json.dumps(self.frames.pop(0))
                if attempts == 1:
                    raise OSError("fixture socket disconnected")
                connected.set()
                await asyncio.Future()
                raise AssertionError("unreachable")

        @asynccontextmanager
        async def socket() -> AsyncIterator[Socket]:
            nonlocal attempts
            attempts += 1
            cutoff = START + (STEP if attempts == 1 else STEP * 2)
            now[0] = float(cutoff + 10)
            if attempts == 1:
                yield Socket([update("BTCUSD", cutoff)])
            else:
                assert feed.status()["state"] == "reconnecting"
                assert paper.session()["cursor"] == START
                yield Socket([update("ETHUSD", cutoff), update("BTCUSD", cutoff)])

        monkeypatch.setattr(live_paper, "subscribed_candles", socket)
        monkeypatch.setattr(live_paper, "RETRY_SECONDS", 0)
        task = asyncio.create_task(feed.run())
        try:
            await asyncio.wait_for(connected.wait(), timeout=3)
            assert attempts == 2
            assert paper.session()["cursor"] == START + 2 * STEP
            assert feed.status()["state"] == "connected"
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())


def test_dashboard_reads_the_same_four_finalized_marks_as_the_ledger(tmp_path: Path) -> None:
    paper = PaperDesk(MarketStore(tmp_path / "market.db"), tmp_path / "paper.db")
    paper.recover()
    symbols = ("BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD")
    now = [float(START - 1)]
    feed = LiveFeed(paper, enabled=True, reader=Tape(), clock=lambda: now[0], symbols=symbols)
    session = feed.start()
    cutoff = START + STEP
    now[0] = cutoff + 8
    progress = CandleProgress(symbols=symbols)
    for symbol in symbols[:-1]:
        sample = candle_update(update(symbol, cutoff))
        assert sample is not None
        progress.observe(sample)
    feed.synchronize(session["id"], progress)
    assert feed.market_snapshot()["as_of"] is None
    sample = candle_update(update(symbols[-1], cutoff))
    assert sample is not None
    progress.observe(sample)
    feed.synchronize(session["id"], progress)
    market = feed.market_snapshot()
    assert market["as_of"] == cutoff
    assert market["prices"] == {
        symbol: bar["close"] for symbol, bar in paper.session()["market"].items()
    }
    assert all(market["series"][symbol][-1]["ts"] == cutoff for symbol in symbols)
    with paper.store.open() as db:
        risk = risk_view(read_book(db, int(now[0])))
    assert risk["quotes"] == market["prices"]
    assert risk["market_as_of"] == market["as_of"]
    assert risk["quote_status"] is None


def test_live_session_does_not_replace_experience_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = LiveFeed.start

    def start(feed: LiveFeed) -> dict[str, object]:
        feed.reader = Tape()
        feed.clock = lambda: START - 1
        return original(feed)

    monkeypatch.setattr(LiveFeed, "start", start)
    settings = Settings(
        _env_file=None,
        GUARDIAN_DB_PATH=tmp_path / "desk.db",
        GUARDIAN_MARKET_DB_PATH=tmp_path / "market.db",
        GUARDIAN_MARKET_EXPERIENCE=True,
        GUARDIAN_LIVE_PAPER_ENABLED=True,
    )
    with TestClient(create_app(settings, catalog=Catalog(k=20))) as client:
        client.post("/experience/control", json={"action": "pause"}).raise_for_status()
        replay = client.get("/experience/market").json()
        live = client.post("/live-paper/session").raise_for_status().json()
        assert live["id"] != replay["session_id"]
        assert client.get("/live/historical-paper/session").json()["id"] == live["id"]
        assert client.get("/historical-paper/session").json()["id"] == replay["session_id"]
        path = "/live/historical-paper/subscriptions"
        client.post(
            path,
            json={
                "strategy_id": "btc-momentum",
                "allocated_capital": 1000,
                "request_id": "live-catalog-regression",
            },
        ).raise_for_status()
        for prefix, subscribed in (("/live", True), ("", False)):
            items = client.get(prefix + "/marketplace").raise_for_status().json()["items"]
            assert (
                next(i for i in items if i["strategy_id"] == "btc-momentum")["subscribed"]
                is subscribed
            )
        assert client.get("/experience/market").json() == replay
