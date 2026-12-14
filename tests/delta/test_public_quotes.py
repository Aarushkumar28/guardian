from guardian_delta.live import PublicQuotes


def test_public_quotes_keep_independent_event_clocks_and_expire() -> None:
    quotes = PublicQuotes(("BTCUSD",))
    trade = {"type": "trades", "sy": "BTCUSD", "ts": 100000010, "t": 100000000, "p": "12.5"}
    quotes.observe(trade)
    quotes.observe({**trade, "t": 99900000, "p": "15"})
    quotes.observe({**trade, "p": "8"})
    quotes.observe({**trade, "t": 100000005, "p": "NaN"})
    quotes.observe({**trade, "sy": "ETHUSD"})
    quotes.observe({"type": "funding_rate", "sy": "BTCUSD", "ts": 99000000, "fr": "-0.01"})
    assert quotes.snapshot(101)["BTCUSD"] == {
        "last_trade": {"value": 12.5, "timestamp_us": 100000000},
        "funding_rate": {"value": -0.01, "timestamp_us": 99000000},
    }
    assert "last_trade" not in quotes.snapshot(160)["BTCUSD"]
