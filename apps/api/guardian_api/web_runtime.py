"""Serve the built browser and its API from one host and one process."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from starlette.staticfiles import StaticFiles

from guardian_api.main import app as api_app


def hosted_app(api: FastAPI, assets: Path) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with api.router.lifespan_context(api):
            yield

    web = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    web.mount("/api", api)
    web.mount("/", StaticFiles(directory=assets, html=True, check_dir=False))
    return web


app = hosted_app(api_app, Path("/app/web"))
local_app = hosted_app(api_app, Path("apps/web/dist"))
