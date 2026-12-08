import secrets
import threading
from dataclasses import dataclass, field
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request

from orvix_core.db import Database
from orvix_core.settings import Settings
from orvix_engine.inference import InferenceBackend
from orvix_engine.worker import GpuWorker


@dataclass(slots=True)
class Engine:
    settings: Settings
    db: Database
    backend: InferenceBackend
    worker: GpuWorker
    active: dict[str, threading.Event] = field(default_factory=dict[str, threading.Event])
    """Cancel events of in-flight generations, by assistant turn id."""


def get_engine(request: Request) -> Engine:
    return cast(Engine, request.app.state.engine)


EngineDep = Annotated[Engine, Depends(get_engine)]


def require_token(request: Request, engine: EngineDep) -> None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(
        token.encode(), engine.settings.token.encode()
    ):
        raise HTTPException(401, "missing or invalid token", headers={"WWW-Authenticate": "Bearer"})
