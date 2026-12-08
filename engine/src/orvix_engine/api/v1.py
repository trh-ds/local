"""OpenAI-compatible API. Extension fields: conversation_id, regenerate_of."""

import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, Response
from fastapi.sse import EventSourceResponse, format_sse_event
from pydantic import BaseModel, Field

from orvix_core.db import Database, new_id
from orvix_core.schemas import Role
from orvix_engine import chat
from orvix_engine.deps import EngineDep
from orvix_engine.inference import ChatJob, ChatMessage, Delta
from orvix_engine.store.repositories import conversations as repo
from orvix_engine.worker import QueueFull

router = APIRouter(prefix="/v1", tags=["v1"])


class TextPart(BaseModel):
    type: Literal["text"]
    text: str


class Message(BaseModel):
    role: Role
    content: str | list[TextPart] | None = None

    def text(self) -> str:
        if isinstance(self.content, list):
            return "".join(p.text for p in self.content)
        return self.content or ""


class ChatCompletionRequest(BaseModel):
    """Unknown OpenAI fields (tools, n, stop, ...) are accepted and ignored for now."""

    model: str | None = None
    messages: list[Message] = Field(min_length=1)
    stream: bool = False
    temperature: float = Field(default=0.7, ge=0, le=2)
    top_p: float = Field(default=0.95, gt=0, le=1)
    max_tokens: int = Field(default=4096, ge=1, le=32768)
    conversation_id: str | None = None
    regenerate_of: str | None = None


class ModelCard(BaseModel):
    id: str
    object: Literal["model"] = "model"
    created: int = 0
    owned_by: str = "local"


class ModelList(BaseModel):
    object: Literal["list"] = "list"
    data: list[ModelCard]


@router.get("/models")
async def list_models(engine: EngineDep) -> ModelList:
    names = await asyncio.to_thread(engine.backend.list_models)
    return ModelList(data=[ModelCard(id=n) for n in names])


@router.post("/chat/completions")
async def chat_completions(req: ChatCompletionRequest, engine: EngineDep) -> Response:
    model = req.model or engine.backend.loaded_model
    if not model:
        raise HTTPException(400, "no model given and none loaded")
    messages = [ChatMessage(m.role, m.text()) for m in req.messages]
    plan = None
    if req.conversation_id:
        plan = await asyncio.to_thread(
            _plan_turn, engine.db, req.conversation_id, req.regenerate_of, messages
        )

    turn_id = new_id()
    cancel = threading.Event()
    job = ChatJob(model, messages, req.temperature, req.top_p, req.max_tokens)
    try:
        q = chat.start(
            worker=engine.worker,
            backend=engine.backend,
            db=engine.db,
            job=job,
            turn_id=turn_id,
            plan=plan,
            cancel=cancel,
        )
    except QueueFull:
        raise HTTPException(429, "engine busy", headers={"Retry-After": "2"}) from None
    engine.active[turn_id] = cancel
    headers = {"X-Orvix-Turn-Id": turn_id}
    completion_id, created = f"chatcmpl-{turn_id}", int(time.time())

    def done() -> None:
        cancel.set()  # no-op when finished; stops the worker when the client went away
        engine.active.pop(turn_id, None)

    if not req.stream:
        try:
            text: list[str] = []
            final = Delta()
            async for item in chat.items(q):
                if isinstance(item, Exception):
                    raise HTTPException(502, f"inference failed: {item}")
                text.append(item.text)
                final = item
        finally:
            done()
        body: dict[str, Any] = {
            "id": completion_id,
            "object": "chat.completion",
            "created": created,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "".join(text)},
                    "finish_reason": final.finish_reason,
                }
            ],
        }
        if (usage := _usage(final)) is not None:
            body["usage"] = usage
        return JSONResponse(body, headers=headers)

    async def events() -> AsyncIterator[bytes]:
        try:
            first = True
            async for item in chat.items(q):
                if isinstance(item, Exception):
                    yield _sse(
                        {"error": {"message": f"inference failed: {item}", "type": "server_error"}}
                    )
                    break
                delta: dict[str, str] = {"role": "assistant"} if first else {}
                first = False
                if item.text:
                    delta["content"] = item.text
                chunk: dict[str, Any] = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": model,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": item.finish_reason}],
                }
                if item.finish_reason and (usage := _usage(item)) is not None:
                    chunk["usage"] = usage
                yield _sse(chunk)
            yield format_sse_event(data_str="[DONE]")
        finally:
            done()

    return EventSourceResponse(events(), headers=headers)


def _plan_turn(
    db: Database, conversation_id: str, regenerate_of: str | None, messages: list[ChatMessage]
) -> chat.TurnPlan:
    conn = db.conn
    if repo.get_conversation(conn, conversation_id) is None:
        raise HTTPException(404, "conversation not found")
    if regenerate_of:
        old = repo.get_turn(conn, regenerate_of)
        if old is None or old.conversation_id != conversation_id or old.role != "assistant":
            raise HTTPException(404, "regenerate_of is not an assistant turn in this conversation")
        return chat.TurnPlan(conversation_id, None, old.parent_turn_id)
    if messages[-1].role != "user":
        raise HTTPException(400, "the last message must be from the user")
    return chat.TurnPlan(conversation_id, messages[-1].content, None)


def _usage(d: Delta) -> dict[str, int] | None:
    if d.prompt_tokens is None or d.completion_tokens is None:
        return None
    return {
        "prompt_tokens": d.prompt_tokens,
        "completion_tokens": d.completion_tokens,
        "total_tokens": d.prompt_tokens + d.completion_tokens,
    }


def _sse(obj: dict[str, Any]) -> bytes:
    return format_sse_event(data_str=json.dumps(obj))
