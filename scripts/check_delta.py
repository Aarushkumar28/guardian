#!/usr/bin/env python3
"""Read-only probe of Delta Exchange's India testnet public endpoints.

The probe records:
  (a) whether option tickers expose mark price, implied volatility and greeks;
  (b) which BTC and ETH option chains and expiries exist;
  (c) testnet liquidity at the top of book and from the L2 orderbook endpoint;
  (d) rate-limit headers and any 429s observed on a small public burst.

It never sends credentials, never places orders and never writes to Delta.
If the network or an endpoint is unavailable, the affected section is marked
``unverified`` with the reason instead of failing the whole run.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

Json = dict[str, Any]
DEFAULT_BASE_URL = "https://cdn-ind.testnet.deltaex.org"
FOCUS_UNDERLYINGS = ("BTC", "ETH")
GREEK_KEYS = ("delta", "gamma", "vega", "theta")


@dataclass(frozen=True)
class Fetched:
    status: int | None
    latency_ms: float
    payload: Json | None
    error: str | None
    headers: dict[str, str]


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)


def fetch(client: httpx.Client, path: str) -> Fetched:
    """GET a public path and return a structured, non-throwing result."""
    started = time.perf_counter()
    try:
        response = client.get(path)
    except httpx.HTTPError as exc:
        return Fetched(
            status=None,
            latency_ms=_elapsed_ms(started),
            payload=None,
            error=f"{type(exc).__name__}: {exc}",
            headers={},
        )

    latency_ms = _elapsed_ms(started)
    headers = dict(response.headers)
    if response.status_code != 200:
        return Fetched(
            status=response.status_code,
            latency_ms=latency_ms,
            payload=None,
            error=f"HTTP {response.status_code}",
            headers=headers,
        )
    try:
        payload = response.json()
    except ValueError as exc:
        return Fetched(
            status=response.status_code,
            latency_ms=latency_ms,
            payload=None,
            error=f"invalid JSON: {exc}",
            headers=headers,
        )
    if not isinstance(payload, dict):
        return Fetched(
            status=response.status_code,
            latency_ms=latency_ms,
            payload=None,
            error="unexpected JSON shape (not an object)",
            headers=headers,
        )
    if payload.get("success") is False:
        return Fetched(
            status=response.status_code,
            latency_ms=latency_ms,
            payload=None,
            error=f"API error: {payload.get('error')}",
            headers=headers,
        )
    return Fetched(
        status=response.status_code,
        latency_ms=latency_ms,
        payload=payload,
        error=None,
        headers=headers,
    )


def _result_list(fetched: Fetched) -> list[Json]:
    if fetched.payload is None:
        return []
    result = fetched.payload.get("result")
    if not isinstance(result, list):
        return []
    return [item for item in result if isinstance(item, dict)]


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _is_option(item: Json) -> bool:
    return "options" in str(item.get("contract_type", ""))


def _product_underlying(product: Json) -> str | None:
    underlying = product.get("underlying_asset")
    if isinstance(underlying, dict):
        symbol = underlying.get("symbol")
        if isinstance(symbol, str) and symbol:
            return symbol
    return None


def _expiry(product: Json) -> str | None:
    settlement = product.get("settlement_time")
    if isinstance(settlement, str) and len(settlement) >= 10:
        return settlement[:10]
    return None


def _option_side(product: Json) -> str:
    contract_type = str(product.get("contract_type", ""))
    if contract_type.startswith("call"):
        return "calls"
    if contract_type.startswith("put"):
        return "puts"
    return "other"


def check_option_metadata(option_tickers: list[Json], fetch_error: str | None) -> Json:
    """Check whether option tickers carry mark price, IV and greeks."""
    counts = {"mark_price": 0, "mark_iv": 0, "quotes_iv": 0, "greeks": 0}
    sampled: list[str] = []
    for ticker in option_tickers:
        if ticker.get("mark_price") is not None:
            counts["mark_price"] += 1
        if ticker.get("mark_vol") is not None:
            counts["mark_iv"] += 1
        quotes = ticker.get("quotes")
        if isinstance(quotes, dict) and quotes.get("mark_iv") is not None:
            counts["quotes_iv"] += 1
        greeks = ticker.get("greeks")
        if isinstance(greeks, dict) and all(key in greeks for key in GREEK_KEYS):
            counts["greeks"] += 1
        if len(sampled) < 3 and ticker.get("symbol") is not None:
            sampled.append(str(ticker["symbol"]))

    total = len(option_tickers)
    if total == 0:
        return {
            "status": "unverified",
            "reason": fetch_error or "no option tickers returned",
            "counts": counts,
            "tickers": total,
        }

    coverage = {key: round(value / total * 100, 1) for key, value in counts.items()}
    complete = all(counts[key] > 0 for key in ("mark_price", "mark_iv", "greeks"))
    return {
        "status": "verified" if complete else "partial",
        "tickers": total,
        "counts": counts,
        "coverage_pct": coverage,
        "sample_symbols": sampled,
        "exposes_mark_price": counts["mark_price"] > 0,
        "exposes_iv": counts["mark_iv"] > 0 or counts["quotes_iv"] > 0,
        "exposes_greeks": counts["greeks"] > 0,
    }


def check_chains(option_products: list[Json], fetch_error: str | None) -> Json:
    """List BTC and ETH option chains and expiries from the product feed."""
    chains: dict[str, dict[str, dict[str, int]]] = {}
    for product in option_products:
        underlying = _product_underlying(product)
        expiry = _expiry(product)
        if underlying is None or expiry is None:
            continue
        side = _option_side(product)
        bucket = chains.setdefault(underlying, {}).setdefault(
            expiry, {"calls": 0, "puts": 0, "other": 0}
        )
        bucket[side] += 1

    def summarise(underlying: str) -> Json | None:
        expiries = chains.get(underlying)
        if not expiries:
            return None
        rows: list[Json] = []
        contracts = 0
        for expiry in sorted(expiries):
            counts = expiries[expiry]
            calls = counts["calls"]
            puts = counts["puts"]
            other = counts["other"]
            contracts += calls + puts + other
            rows.append(
                {
                    "expiry": expiry,
                    "calls": calls,
                    "puts": puts,
                    "other": other,
                }
            )
        return {"contracts": contracts, "expiry_count": len(rows), "expiries": rows}

    focus = {underlying: summarise(underlying) for underlying in FOCUS_UNDERLYINGS}
    complete = all(focus[underlying] is not None for underlying in FOCUS_UNDERLYINGS)
    return {
        "status": "verified" if complete else "unverified",
        "reason": None if complete else (fetch_error or "BTC or ETH option chain missing"),
        "underlyings": focus,
        "other_underlyings": sorted(set(chains) - set(FOCUS_UNDERLYINGS)),
    }


def _best_quoted(candidates: list[Json]) -> Json | None:
    scored: list[tuple[float, float, Json]] = []
    for ticker in candidates:
        quotes = ticker.get("quotes")
        if not isinstance(quotes, dict):
            continue
        bid = _as_float(quotes.get("best_bid"))
        ask = _as_float(quotes.get("best_ask"))
        if bid is None or ask is None or bid <= 0 or ask <= bid:
            continue
        mid = (bid + ask) / 2
        spread_bps = (ask - bid) / mid * 10_000
        bid_size = _as_float(quotes.get("bid_size")) or 0.0
        ask_size = _as_float(quotes.get("ask_size")) or 0.0
        scored.append((spread_bps, -(bid_size + ask_size), ticker))
    if not scored:
        return None
    return min(scored, key=lambda item: (item[0], item[1]))[2]


def _top_of_book(ticker: Json) -> Json:
    quotes = ticker.get("quotes")
    book = quotes if isinstance(quotes, dict) else {}
    bid = _as_float(book.get("best_bid"))
    ask = _as_float(book.get("best_ask"))
    bid_size = _as_float(book.get("bid_size"))
    ask_size = _as_float(book.get("ask_size"))
    spread_bps: float | None = None
    if bid is not None and ask is not None and bid <= ask and (bid + ask) > 0:
        spread_bps = round((ask - bid) / ((ask + bid) / 2) * 10_000, 2)
    return {
        "status": "verified" if bid is not None and ask is not None else "unverified",
        "symbol": str(ticker.get("symbol", "")),
        "best_bid": bid,
        "best_ask": ask,
        "spread_bps": spread_bps,
        "bid_size": bid_size,
        "ask_size": ask_size,
        "top_of_book_contracts": round((bid_size or 0.0) + (ask_size or 0.0), 4),
        "mark_price": _as_float(ticker.get("mark_price")),
        "mark_iv": _as_float(ticker.get("mark_vol")),
    }


def _level(level: object) -> tuple[float | None, float | None]:
    if isinstance(level, dict):
        return _as_float(level.get("price")), _as_float(level.get("size"))
    if isinstance(level, list | tuple) and len(level) >= 2:
        return _as_float(level[0]), _as_float(level[1])
    return None, None


def _sum_levels(levels: object) -> tuple[float, float]:
    if not isinstance(levels, list):
        return 0.0, 0.0
    size_total = 0.0
    notional_total = 0.0
    for level in levels[:5]:
        price, size = _level(level)
        if size is None:
            continue
        size_total += size
        if price is not None:
            notional_total += price * size
    return round(size_total, 6), round(notional_total, 2)


def _summarise_l2(fetched: Fetched) -> Json:
    if fetched.payload is None:
        return {
            "status": "unverified",
            "http_status": fetched.status,
            "reason": fetched.error or "no payload",
        }
    result = fetched.payload.get("result")
    if not isinstance(result, dict):
        return {
            "status": "unverified",
            "http_status": fetched.status,
            "reason": "unexpected orderbook shape",
        }
    bid_size, bid_notional = _sum_levels(result.get("buy") or result.get("bids"))
    ask_size, ask_notional = _sum_levels(result.get("sell") or result.get("asks"))
    return {
        "status": "verified",
        "http_status": fetched.status,
        "bid_size_top5": bid_size,
        "ask_size_top5": ask_size,
        "bid_notional_top5": bid_notional,
        "ask_notional_top5": ask_notional,
    }


def check_liquidity(
    client: httpx.Client,
    option_tickers: list[Json],
    fetch_error: str | None,
) -> Json:
    """Measure testnet depth via top-of-book quotes and the L2 endpoint."""
    if not option_tickers:
        return {
            "status": "unverified",
            "reason": fetch_error or "no option tickers returned",
        }

    underlyings: dict[str, Json] = {}
    for underlying in FOCUS_UNDERLYINGS:
        candidates = [
            ticker
            for ticker in option_tickers
            if ticker.get("underlying_asset_symbol") == underlying
        ]
        best = _best_quoted(candidates)
        if best is None:
            underlyings[underlying] = {
                "status": "unverified",
                "reason": f"no bid/ask quotes for {underlying} options",
            }
            continue
        top = _top_of_book(best)
        symbol = str(best.get("symbol", ""))
        top["l2_orderbook"] = _summarise_l2(fetch(client, f"/v2/l2orderbook/{symbol}"))
        underlyings[underlying] = top

    quoted = any(book.get("status") == "verified" for book in underlyings.values())
    l2_ok = all(
        isinstance(book.get("l2_orderbook"), dict)
        and book["l2_orderbook"].get("status") == "verified"
        for book in underlyings.values()
    )
    if not quoted:
        status = "unverified"
    elif l2_ok:
        status = "verified"
    else:
        status = "partial"
    return {
        "status": status,
        "note": (
            "Top-of-book comes from the ticker quotes. L2 orderbook depth is probed "
            "separately and marked unverified when the endpoint is unavailable."
        ),
        "underlyings": underlyings,
    }


def check_rate_limits(client: httpx.Client, requests: int) -> Json:
    """Observe public-endpoint rate-limit headers and 429s on a small burst."""
    statuses: list[int | None] = []
    errors: list[str] = []
    rate_headers: dict[str, str] = {}
    cache_headers: dict[str, str] = {}
    for _ in range(requests):
        fetched = fetch(client, "/v2/tickers")
        statuses.append(fetched.status)
        if fetched.error is not None:
            errors.append(fetched.error)
        for key, value in fetched.headers.items():
            lower = key.lower()
            if "ratelimit" in lower or "rate-limit" in lower or lower == "retry-after":
                rate_headers[key] = value
            if lower in {"cache-control", "age", "x-cache"} and key not in cache_headers:
                cache_headers[key] = value

    reachable = any(status is not None for status in statuses)
    return {
        "status": "verified" if reachable else "unverified",
        "requests_sent": requests,
        "http_statuses": statuses,
        "limited": 429 in statuses,
        "rate_limit_headers": rate_headers,
        "cache_headers": cache_headers,
        "errors": errors[:3],
        "note": (
            "No public rate-limit headers were advertised."
            if not rate_headers
            else "Rate-limit headers observed on public responses."
        ),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--rate-limit-requests", type=int, default=6)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--require-verified",
        action="store_true",
        help="Exit non-zero unless every check is verified.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    base_url = str(args.base_url).rstrip("/")
    timeout = float(args.timeout)
    burst = max(1, int(args.rate_limit_requests))
    generated_at = datetime.now(UTC).isoformat()

    with httpx.Client(
        base_url=base_url,
        timeout=timeout,
        follow_redirects=True,
        headers={
            "Accept": "application/json",
            "User-Agent": "guardian-check-delta/0.1 (read-only probe)",
        },
    ) as client:
        products_fetch = fetch(client, "/v2/products")
        tickers_fetch = fetch(client, "/v2/tickers")
        option_products = [
            product for product in _result_list(products_fetch) if _is_option(product)
        ]
        option_tickers = [ticker for ticker in _result_list(tickers_fetch) if _is_option(ticker)]

        checks = {
            "option_tickers": check_option_metadata(option_tickers, tickers_fetch.error),
            "chains": check_chains(option_products, products_fetch.error),
            "liquidity": check_liquidity(client, option_tickers, tickers_fetch.error),
            "rate_limits": check_rate_limits(client, burst),
        }

    report: Json = {
        "generated_at": generated_at,
        "base_url": base_url,
        "mode": "read-only public endpoints; no credentials sent",
        "network": {
            "products_reachable": products_fetch.status == 200,
            "tickers_reachable": tickers_fetch.status == 200,
            "products_latency_ms": products_fetch.latency_ms,
            "tickers_latency_ms": tickers_fetch.latency_ms,
            "errors": [
                error for error in (products_fetch.error, tickers_fetch.error) if error is not None
            ],
        },
        "checks": checks,
    }

    text = json.dumps(report, indent=2, sort_keys=True)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)

    if args.require_verified:
        statuses = [check.get("status") for check in checks.values()]
        if any(status != "verified" for status in statuses):
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
