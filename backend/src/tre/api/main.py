"""FastAPI app.  Run:  uv run uvicorn tre.api.main:app --reload   (docs at /docs)"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from tre import __version__
from tre.api.errors import install_error_handlers
from tre.api.routers import accounts, auth, health, market, orders
from tre.api.ws import routes as ws_routes
from tre.api.ws.hub import PriceHub
from tre.clock import Clock
from tre.config import Settings, get_settings
from tre.logging_config import setup_logging
from tre.wiring import build_services, close_services


def create_app(settings: Settings | None = None, *, clock: Clock | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(settings.log_level, settings.log_json)
        services = build_services(settings, clock=clock)
        hub = PriceHub(
            services.redis,
            services.keys,
            settings.symbols,
            max_rate=settings.ws_max_updates_per_sec,
            max_events=settings.ws_event_queue_size,
        )
        await hub.start()
        app.state.services = services
        app.state.hub = hub
        try:
            yield
        finally:
            await hub.stop()
            await close_services(services)

    app = FastAPI(title="Trading & Risk Engine", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    for router in (health.router, auth.router, accounts.router, orders.router, market.router):
        app.include_router(router, prefix="/api")
    app.include_router(ws_routes.router)
    return app


app = create_app()
