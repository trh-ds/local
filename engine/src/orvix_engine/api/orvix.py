from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from orvix_engine.deps import EngineDep

router = APIRouter(prefix="/orvix", tags=["orvix"])


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    backend: str
    model: str | None
    adapter: str | None  # adapters arrive in step 3


@router.get("/health")
async def health(engine: EngineDep) -> Health:
    return Health(backend=engine.backend.name, model=engine.backend.loaded_model, adapter=None)


@router.post("/chat/{turn_id}/stop", status_code=204)
async def stop_generation(turn_id: str, engine: EngineDep) -> None:
    cancel = engine.active.get(turn_id)
    if cancel is None:
        raise HTTPException(404, "no generation in progress for this turn")
    cancel.set()
