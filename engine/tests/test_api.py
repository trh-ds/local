import asyncio
import json
import socket
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from orvix_core.db import connect
from orvix_core.settings import Settings
from orvix_engine.app import create_app
from orvix_engine.deps import Engine
from orvix_engine.inference.fake import FakeBackend
from orvix_engine.store.repositories import conversations as repo

from .conftest import TOKEN, sse_data

pytestmark = pytest.mark.anyio


async def new_conversation(client: httpx.AsyncClient) -> str:
    r = await client.post("/orvix/conversations", json={})
    assert r.status_code == 201
    return r.json()["id"]


def chat_body(conversation_id: str | None = None, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": "fake-model",
        "stream": True,
        "messages": [{"role": "user", "content": "Say hello"}],
        **extra,
    }
    if conversation_id:
        body["conversation_id"] = conversation_id
    return body


async def wait_for(cond: Any) -> None:
    async with asyncio.timeout(5):
        while not cond():  # noqa: ASYNC110 - polls state set by other threads
            await asyncio.sleep(0.01)


async def test_auth(client: httpx.AsyncClient) -> None:
    assert (await client.get("/orvix/health", headers={"Authorization": ""})).status_code == 401
    bad = {"Authorization": "Bearer " + "x" * 64}
    assert (await client.get("/v1/models", headers=bad)).status_code == 401
    r = await client.get("/orvix/health")
    assert r.json() == {"status": "ok", "backend": "fake", "model": None, "adapter": None}


async def test_cors_preflight_needs_no_token(client: httpx.AsyncClient) -> None:
    r = await client.options(
        "/v1/chat/completions",
        headers={
            "Authorization": "",
            "Origin": "tauri://localhost",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "tauri://localhost"
    r = await client.get("/orvix/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


async def test_models(client: httpx.AsyncClient) -> None:
    r = await client.get("/v1/models")
    assert r.json()["data"][0]["id"] == "fake-model"


async def test_stream_chat_persists_turns(client: httpx.AsyncClient, engine: Engine) -> None:
    cid = await new_conversation(client)
    r = await client.post("/v1/chat/completions", json=chat_body(cid))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    turn_id = r.headers["x-orvix-turn-id"]

    data = sse_data(r.text)
    assert data[-1] == "[DONE]"
    chunks = [json.loads(d) for d in data[:-1]]
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)
    assert chunks[0]["choices"][0]["delta"]["role"] == "assistant"
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
    assert text == "Hello there, friend."
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    assert chunks[-1]["usage"]["completion_tokens"] == 3

    turns = (await client.get(f"/orvix/conversations/{cid}/turns")).json()
    user, assistant = turns
    assert (user["role"], user["content"], user["parent_turn_id"]) == ("user", "Say hello", None)
    assert assistant["id"] == turn_id
    assert assistant["parent_turn_id"] == user["id"]
    assert (assistant["content"], assistant["finish_reason"]) == (text, "stop")
    assert assistant["gen_params"] == {"temperature": 0.7, "top_p": 0.95, "max_tokens": 4096}
    conv = (await client.get(f"/orvix/conversations/{cid}")).json()
    assert conv["title"] == "Say hello"

    # A follow-up turn hangs off the previous reply.
    body = chat_body(cid, stream=False)
    body["messages"] += [
        {"role": "assistant", "content": text},
        {"role": "user", "content": [{"type": "text", "text": "again"}]},
    ]
    r = await client.post("/v1/chat/completions", json=body)
    turns = (await client.get(f"/orvix/conversations/{cid}/turns")).json()
    assert [t["content"] for t in turns][2:] == ["again", text]
    assert turns[2]["parent_turn_id"] == turn_id
    # Deleting a conversation removes its whole turn tree.
    assert (await client.delete(f"/orvix/conversations/{cid}")).status_code == 204
    assert (await client.get(f"/orvix/conversations/{cid}/turns")).status_code == 404


async def test_non_stream_without_conversation_persists_nothing(
    client: httpx.AsyncClient, engine: Engine
) -> None:
    r = await client.post("/v1/chat/completions", json=chat_body(stream=False, max_tokens=2))
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["choices"][0]["message"] == {"role": "assistant", "content": "Hello there,"}
    assert body["choices"][0]["finish_reason"] == "length"
    assert engine.db.conn.execute("SELECT count(*) FROM turns").fetchone()[0] == 0


async def test_regenerate_makes_a_sibling(client: httpx.AsyncClient) -> None:
    cid = await new_conversation(client)
    first = (await client.post("/v1/chat/completions", json=chat_body(cid))).headers
    r = await client.post(
        "/v1/chat/completions", json=chat_body(cid, regenerate_of=first["x-orvix-turn-id"])
    )
    assert r.status_code == 200
    user, a1, a2 = (await client.get(f"/orvix/conversations/{cid}/turns")).json()
    assert a1["parent_turn_id"] == a2["parent_turn_id"] == user["id"]

    r = await client.post("/v1/chat/completions", json=chat_body(cid, regenerate_of=user["id"]))
    assert r.status_code == 404


async def test_bad_requests(client: httpx.AsyncClient) -> None:
    r = await client.post("/v1/chat/completions", json=chat_body("nope"))
    assert r.status_code == 404
    cid = await new_conversation(client)
    body = chat_body(cid, messages=[{"role": "assistant", "content": "hi"}])
    assert (await client.post("/v1/chat/completions", json=body)).status_code == 400
    body = chat_body(model=None)
    assert (await client.post("/v1/chat/completions", json=body)).status_code == 400
    body = chat_body(model="missing", stream=False)
    assert (await client.post("/v1/chat/completions", json=body)).status_code == 502


async def test_stop_saves_partial_turn(
    client: httpx.AsyncClient, engine: Engine, backend: FakeBackend
) -> None:
    cid = await new_conversation(client)
    backend.gate.clear()
    task = asyncio.create_task(client.post("/v1/chat/completions", json=chat_body(cid)))
    await wait_for(backend.paused.is_set)
    (turn_id,) = engine.active
    assert (await client.post(f"/orvix/chat/{turn_id}/stop")).status_code == 204

    chunks = [json.loads(d) for d in sse_data((await task).text)[:-1]]
    assert chunks[-1]["choices"][0]["finish_reason"] == "cancelled"
    assistant = repo.get_turn(engine.db.conn, turn_id)
    assert assistant is not None
    assert (assistant.content, assistant.finish_reason) == ("Hello", "cancelled")
    assert (await client.post(f"/orvix/chat/{turn_id}/stop")).status_code == 404


async def test_full_queue_returns_429(
    client: httpx.AsyncClient, engine: Engine, backend: FakeBackend
) -> None:
    backend.gate.clear()
    running = [asyncio.create_task(client.post("/v1/chat/completions", json=chat_body()))]
    await wait_for(backend.paused.is_set)
    running += [
        asyncio.create_task(client.post("/v1/chat/completions", json=chat_body())) for _ in range(4)
    ]
    await wait_for(lambda: len(engine.active) == 5)  # 1 generating + 4 waiting

    r = await client.post("/v1/chat/completions", json=chat_body())
    assert r.status_code == 429
    assert r.headers["retry-after"] == "2"
    backend.gate.set()
    assert [t.status_code for t in await asyncio.gather(*running)] == [200] * 5


async def test_conversation_crud(client: httpx.AsyncClient) -> None:
    cid = await new_conversation(client)
    r = await client.patch(f"/orvix/conversations/{cid}", json={"title": "Plans", "learn": False})
    assert (r.json()["title"], r.json()["learn"]) == ("Plans", False)
    r = await client.patch(f"/orvix/conversations/{cid}", json={"learn": None})
    assert r.status_code == 422
    assert [c["id"] for c in (await client.get("/orvix/conversations")).json()] == [cid]
    assert (await client.delete(f"/orvix/conversations/{cid}")).status_code == 204
    assert (await client.get(f"/orvix/conversations/{cid}")).status_code == 404
    assert (await client.patch(f"/orvix/conversations/{cid}", json={})).status_code == 404


def test_ready_line_and_disconnect_cancels(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Real server: the ready line, then a client that hangs up mid-stream."""
    backend = FakeBackend()
    backend.gate.clear()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    port: int = sock.getsockname()[1]
    app = create_app(Settings(data_dir=tmp_path, token=TOKEN), backend=backend, ready_port=port)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started:
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert capsys.readouterr().out == f'ORVIX_ENGINE_READY {{"port": {port}}}\n'

        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", headers={"Authorization": f"Bearer {TOKEN}"}
        ) as c:
            cid = c.post("/orvix/conversations", json={}).json()["id"]
            with c.stream("POST", "/v1/chat/completions", json=chat_body(cid)) as r:
                turn_id = r.headers["x-orvix-turn-id"]
                for line in r.iter_lines():
                    if "Hello" in line:
                        break  # hang up after the first token

        with closing(connect(tmp_path / "orvix.db")) as conn:
            deadline = time.monotonic() + 5
            while (turn := repo.get_turn(conn, turn_id)) is None:
                assert time.monotonic() < deadline, "assistant turn never saved"
                time.sleep(0.02)
        assert (turn.content, turn.finish_reason) == ("Hello", "cancelled")
    finally:
        server.should_exit = True
        thread.join(10)
