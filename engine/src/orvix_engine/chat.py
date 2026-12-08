"""One chat turn: generate on the GPU worker, stream deltas to async code, persist the turns.

Persistence happens on the worker thread, after generation, so a client that disconnects
or a stop request can never skip writing the assistant turn.
"""

import asyncio
import contextlib
import logging
import threading
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass

from orvix_core.db import Database, new_id
from orvix_engine.inference import ChatJob, Delta, InferenceBackend
from orvix_engine.store.repositories import conversations as repo
from orvix_engine.worker import GpuWorker

log = logging.getLogger(__name__)

Item = Delta | Exception | None  # None ends the stream


@dataclass(slots=True, frozen=True)
class TurnPlan:
    """Where a turn is saved. Without one (no conversation_id) nothing is persisted."""

    conversation_id: str
    user_content: str | None  # saved as a new user turn; None when regenerating
    regenerate_parent: str | None  # the regenerated turn's parent: the new reply is its sibling


def start(
    *,
    worker: GpuWorker,
    backend: InferenceBackend,
    db: Database,
    job: ChatJob,
    turn_id: str,
    plan: TurnPlan | None,
    cancel: threading.Event,
) -> asyncio.Queue[Item]:
    """Queue the turn on the GPU worker (raises QueueFull) and return the queue it streams into."""
    loop = asyncio.get_running_loop()
    out: asyncio.Queue[Item] = asyncio.Queue()

    def put(item: Item) -> None:
        with contextlib.suppress(RuntimeError):  # event loop already closed (shutdown)
            loop.call_soon_threadsafe(out.put_nowait, item)

    def run() -> None:
        try:
            if cancel.is_set():  # client gave up while queued: nothing to save
                return
            parent = _save_user_turn(db, plan)
            if backend.loaded_model != job.model:
                backend.load(job.model)
            parts: list[str] = []
            final: Delta | None = None
            for d in backend.stream_chat(job, cancel):
                parts.append(d.text)
                if d.finish_reason:
                    final = d
                put(d)
            if final is None:
                final = Delta(finish_reason="cancelled")
                put(final)
            if plan:
                repo.insert_turn(
                    db.conn,
                    turn_id=turn_id,
                    conversation_id=plan.conversation_id,
                    parent_turn_id=parent,
                    role="assistant",
                    content="".join(parts),
                    model_id=job.model,
                    gen_params={
                        k: v for k, v in asdict(job).items() if k not in ("model", "messages")
                    },
                    prompt_tokens=final.prompt_tokens,
                    completion_tokens=final.completion_tokens,
                    finish_reason=final.finish_reason,
                )
        except Exception as e:
            log.exception("generation failed (turn %s)", turn_id)
            put(e)
        finally:
            put(None)

    worker.submit_generation(run)
    return out


def _save_user_turn(db: Database, plan: TurnPlan | None) -> str | None:
    """Insert the user turn (unless regenerating) and return the assistant turn's parent."""
    if plan is None:
        return None
    if plan.user_content is None:
        return plan.regenerate_parent
    # ponytail: parent = latest turn; if the UI ever continues from an older branch, send it.
    conn = db.conn
    user_id = new_id()
    repo.insert_turn(
        conn,
        turn_id=user_id,
        conversation_id=plan.conversation_id,
        parent_turn_id=repo.latest_turn_id(conn, plan.conversation_id),
        role="user",
        content=plan.user_content,
    )
    return user_id


async def items(q: asyncio.Queue[Item]) -> AsyncIterator[Delta | Exception]:
    while (item := await q.get()) is not None:
        yield item
