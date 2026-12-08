import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, closing

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from orvix_core.db import Database, connect
from orvix_core.settings import Settings
from orvix_engine.api import orvix, orvix_conversations, v1
from orvix_engine.deps import Engine, require_token
from orvix_engine.inference import InferenceBackend, default_backend
from orvix_engine.store import migrate
from orvix_engine.worker import GpuWorker

CORS_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "http://localhost:1420"]


def create_app(
    settings: Settings, backend: InferenceBackend | None = None, ready_port: int | None = None
) -> FastAPI:
    """ready_port: print the shell's ready line once startup is done (only __main__ sets it)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with closing(connect(settings.db_path)) as conn:
            migrate(conn)
        worker = GpuWorker()
        worker.start()
        engine = Engine(
            settings, Database(settings.db_path), backend or default_backend(settings), worker
        )
        app.state.engine = engine
        if ready_port is not None:
            print(f"ORVIX_ENGINE_READY {json.dumps({'port': ready_port})}", flush=True)
        try:
            yield
        finally:
            for cancel in engine.active.values():
                cancel.set()
            await asyncio.to_thread(worker.stop)
            engine.db.close()

    app = FastAPI(
        title="orvix engine",
        lifespan=lifespan,
        dependencies=[Depends(require_token)],
        # Served nothing unauthenticated; the UI generates types from app.openapi() offline.
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["X-Orvix-Turn-Id"],
    )
    app.include_router(v1.router)
    app.include_router(orvix.router)
    app.include_router(orvix_conversations.router)
    return app
