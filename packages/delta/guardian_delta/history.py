"""Public Delta India historical transport used only by the ingestion command."""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx

from guardian_delta.live import WORKSPACE_SYMBOLS

DELTA_INDIA = "https://api.india.delta.exchange"
CANDLE_PATH = "/v2/history/candles"


class DeltaReadError(ValueError):
    """The public API did not return usable data."""


class DeltaHistory:
    source_endpoint = DELTA_INDIA + CANDLE_PATH

    def __init__(
        self,
        http: httpx.Client,
        *,
        page_size: int = 1999,
        attempts: int = 4,
        wait: Callable[[float], None] = time.sleep,
    ) -> None:
        if not 1 <= page_size <= 2000 or attempts < 1:
            raise ValueError("invalid history page size or attempts")
        self.http = http
        self.page_size = page_size
        self.attempts = attempts
        self.wait = wait

    def _get(self, path: str, params: dict[str, str | int] | None = None) -> object:
        for attempt in range(self.attempts):
            delay = float(2**attempt)
            try:
                response = self.http.get(path, params=params)
            except httpx.TransportError as exc:
                if attempt + 1 == self.attempts:
                    raise DeltaReadError(
                        f"Delta transport failed after {self.attempts} attempts"
                    ) from exc
            else:
                status = response.status_code
                if status == 200:
                    try:
                        body = response.json()
                    except ValueError as exc:
                        raise DeltaReadError("invalid Delta JSON") from exc
                    if isinstance(body, dict) and body.get("success") is True and "result" in body:
                        return body["result"]
                    raise DeltaReadError("Delta response did not contain a successful result")
                if (status not in (408, 429) and status < 500) or attempt + 1 == self.attempts:
                    raise DeltaReadError(f"Delta returned HTTP {status}")
                if status == 429:
                    reset = response.headers.get("X-RATE-LIMIT-RESET", "")
                    if reset.isascii() and reset.isdecimal() and len(reset) <= 12:
                        delay = max(delay, int(reset) / 1000)
            if delay > 300:
                raise DeltaReadError("Delta retry delay exceeds five minutes")
            self.wait(delay)
        raise AssertionError("request loop exhausted")

    def product(self, symbol: str) -> object:
        if symbol not in WORKSPACE_SYMBOLS:
            raise DeltaReadError("unsupported public perpetual")
        return self._get(f"/v2/products/{symbol}")

    def page(self, symbol: str, resolution: str, start: int, stop: int) -> list[object]:
        rows = self._get(
            CANDLE_PATH,
            {
                "symbol": symbol,
                "resolution": resolution,
                "start": start,
                "end": stop - 1,
            },
        )
        if not isinstance(rows, list):
            raise DeltaReadError("Delta candles must be an array")
        return rows
