"""Server-side authenticated reads against the Delta India demo environment."""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import Any, Literal, TypedDict

import httpx
from fastapi import APIRouter, Header, Response

from guardian_api.desk import DeskError
from guardian_api.settings import Settings

DEMO_ORIGIN = "https://cdn-ind.testnet.deltaex.org"


class Connection(TypedDict):
    state: Literal["disabled", "unconfigured", "unverified", "verified"]
    read_endpoints: list[str]
    checked_at: str | None


class DeltaDemo:
    """Sign the exact path, query and body that will go over the wire."""

    def __init__(self, settings: Settings, client: httpx.Client) -> None:
        self.settings = settings
        self.client = client

    def call(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
        authenticated: bool = True,
    ) -> Any:
        settings = self.settings
        if settings.public_deployment or settings.mode != "testnet":
            raise DeskError(404, "delta_demo_disabled")
        if method != "GET" and not settings.delta_demo_orders:
            raise DeskError(403, "delta_demo_orders_disabled")
        query = "?" + str(httpx.QueryParams(params)) if params else ""
        content = json.dumps(body, separators=(",", ":"), allow_nan=False) if body else ""
        headers = {"User-Agent": "Guardian-Demo", "Content-Type": "application/json"}
        if authenticated:
            key, secret = settings.delta_api_key, settings.delta_api_secret
            if not key or not secret:
                raise DeskError(503, "delta_demo_unconfigured")
            timestamp = str(int(datetime.now(UTC).timestamp()))
            signature = hmac.new(
                secret.get_secret_value().encode(),
                (method + timestamp + path + query + content).encode(),
                hashlib.sha256,
            ).hexdigest()
            headers.update(
                {"api-key": key.get_secret_value(), "timestamp": timestamp, "signature": signature}
            )
        try:
            response = self.client.request(
                method, DEMO_ORIGIN + path + query, headers=headers, content=content
            )
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise DeskError(502, "delta_demo_response_unknown") from exc
        if (
            response.is_success
            and isinstance(payload, dict)
            and payload.get("success") is True
            and "result" in payload
        ):
            return payload["result"]
        if (
            response.status_code in (400, 401, 403, 404, 422)
            and isinstance(payload, dict)
            and payload.get("success") is False
        ):
            error = payload.get("error")
            code = error.get("code") if isinstance(error, dict) else None
            if response.status_code in (401, 403) or code in {
                "insufficient_margin",
                "insufficient_balance",
                "invalid_order_size",
                "invalid_limit_price",
                "invalid_product",
                "reduce_only_order_would_increase_position",
            }:
                raise DeskError(response.status_code, "delta_demo_exchange_rejected")
            raise DeskError(response.status_code, "delta_demo_exchange_unconfirmed")
        raise DeskError(502, "delta_demo_response_unknown")


def authorize_demo(settings: Settings, authorization: str | None) -> None:
    if settings.public_deployment or settings.mode != "testnet":
        raise DeskError(404, "delta_demo_disabled")
    secret = settings.delta_demo_access_token
    if secret is None or not hmac.compare_digest(
        (authorization or "").encode(), ("Bearer " + secret.get_secret_value()).encode()
    ):
        raise DeskError(401, "delta_demo_access_required")


def demo_connection(settings: Settings, client: httpx.Client) -> Connection:
    """Verify actual read access without exposing exchange responses or credentials."""
    status: Connection = {"state": "disabled", "read_endpoints": [], "checked_at": None}
    if settings.public_deployment or settings.mode != "testnet":
        return status
    key, secret = settings.delta_api_key, settings.delta_api_secret
    if not key or not secret:
        status["state"] = "unconfigured"
        return status
    status["state"] = "unverified"
    for name, path in (
        ("balances", "/v2/wallet/balances"),
        ("positions", "/v2/positions/margined"),
        ("orders", "/v2/orders"),
        ("fills", "/v2/fills"),
    ):
        try:
            DeltaDemo(settings, client).call("GET", path)
        except DeskError:
            continue
        status["state"] = "verified"
        status["read_endpoints"].append(name)
        status["checked_at"] = datetime.now(UTC).isoformat()
    return status


def delta_demo_router(settings: Settings) -> APIRouter:
    routes = APIRouter(prefix="/delta-demo", tags=["Delta testnet"])

    @routes.get("/connection")
    def connection(
        response: Response, authorization: str | None = Header(default=None)
    ) -> Connection:
        response.headers["Cache-Control"] = "no-store"
        if settings.mode == "testnet" and not settings.public_deployment:
            authorize_demo(settings, authorization)
        with httpx.Client(timeout=3, follow_redirects=False, trust_env=False) as client:
            return demo_connection(settings, client)

    return routes
