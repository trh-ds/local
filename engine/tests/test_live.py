"""Live checks: a real `python -m orvix_engine` process (as the shell starts it) and a real model.

Skipped unless ORVIX_CHECK_MODEL is set.
  Mac (MLX):    scripts/mac-check.sh  (downloads the model and sets the env vars)
  Linux (dev):  ORVIX_CHECK_MODEL=qwen3:4b uv run pytest tests/test_live.py  (needs Ollama)

Tests run in file order and share one engine; the last ones stop and restart it.
Timings and other facts go into the JUnit report through record_property.
"""

import json
import os
import platform
import re
import secrets
import select
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

MODEL = os.environ.get("ORVIX_CHECK_MODEL", "")
MODELS_DIR = os.environ.get("ORVIX_CHECK_MODELS_DIR", "")  # MLX: holds <org>__<name>/
pytestmark = pytest.mark.skipif(not MODEL, reason="live checks need ORVIX_CHECK_MODEL")

NO_THINK = " /no_think"  # Qwen3 switch for short replies; just text to other models
LONG = "Count from 1 to 3000, one number per line." + NO_THINK
ON_APPLE_SILICON = sys.platform == "darwin" and platform.machine() == "arm64"
Json = dict[str, Any]
Record = Callable[[str, object], None]


# --------------------------------------------------------------------------- engine process


class EngineProcess:
    def __init__(self, data_dir: Path, n: int) -> None:
        self.token = secrets.token_hex(32)
        self.stderr_path = data_dir / f"engine-{n}.stderr.log"
        env = {**os.environ, "ORVIX_DATA_DIR": str(data_dir), "ORVIX_TOKEN": self.token}
        t0 = time.monotonic()
        with self.stderr_path.open("w") as err:
            self.proc = subprocess.Popen(
                [sys.executable, "-m", "orvix_engine"],
                env=env,
                stdout=subprocess.PIPE,
                stderr=err,
                text=True,
            )
        assert self.proc.stdout is not None
        self.stdout = self.proc.stdout
        ready, _, _ = select.select([self.stdout], [], [], 90)
        self.ready_line = self.stdout.readline() if ready else ""
        self.startup_s = round(time.monotonic() - t0, 2)
        m = re.fullmatch(r'ORVIX_ENGINE_READY \{"port": (\d+)\}\n', self.ready_line)
        if not m:
            self.proc.kill()
            raise AssertionError(
                f"no valid ready line within 90 s, got {self.ready_line!r}\n{self.stderr_tail()}"
            )
        self.base_url = f"http://127.0.0.1:{m[1]}"
        self.http = self.client()

    def client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=httpx.Timeout(10, read=300),
        )

    def stderr_tail(self, n: int = 25) -> str:
        lines = self.stderr_path.read_text(errors="replace").splitlines()[-n:]
        return "engine stderr (last lines):\n" + "\n".join(lines)

    def rss_mb(self) -> float:
        out = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(self.proc.pid)], capture_output=True, text=True
        ).stdout.strip()
        return round(int(out or 0) / 1024, 1)

    def terminate(self, timeout: float = 30) -> tuple[float, int | None, str]:
        """SIGTERM, like the shell. Returns (seconds to exit, exit code, other stdout output)."""
        self.http.close()
        t0 = time.monotonic()
        self.proc.send_signal(signal.SIGTERM)
        try:
            code: int | None = self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
            code = None
        return round(time.monotonic() - t0, 2), code, self.stdout.read()


@dataclass
class Live:
    data_dir: Path
    engine: EngineProcess | None = None
    starts: int = 0
    notes: Json = field(default_factory=dict[str, Any])

    def start(self) -> EngineProcess:
        self.starts += 1
        self.engine = EngineProcess(self.data_dir, self.starts)
        return self.engine

    @property
    def e(self) -> EngineProcess:
        """The running engine; fails with its stderr if it died."""
        assert self.engine is not None, "engine is not running"
        code = self.engine.proc.poll()
        if code is not None:
            raise AssertionError(f"engine exited with code {code}\n{self.engine.stderr_tail()}")
        return self.engine


@pytest.fixture(scope="module")
def live(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Live]:
    env_dir = os.environ.get("ORVIX_CHECK_DATA")
    data = Path(env_dir) if env_dir else tmp_path_factory.mktemp("live")
    data.mkdir(parents=True, exist_ok=True)
    if MODELS_DIR and not (data / "models").exists():
        (data / "models").symlink_to(MODELS_DIR, target_is_directory=True)
    live = Live(data)
    live.start()
    yield live
    if live.engine and live.engine.proc.poll() is None:
        live.engine.terminate()


# --------------------------------------------------------------------------- helpers


def body(content: str, **extra: Any) -> Json:
    return {
        "model": MODEL,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0,
        "max_tokens": 128,
        **extra,
    }


def reply(r: httpx.Response) -> str:
    assert r.status_code == 200, f"HTTP {r.status_code}: {r.text[:300]}"
    return r.json()["choices"][0]["message"]["content"]


def strip_think(text: str) -> str:
    return re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.DOTALL).strip()


def new_conversation(e: EngineProcess, **fields: Any) -> str:
    r = e.http.post("/orvix/conversations", json=fields)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def turns(e: EngineProcess, cid: str) -> list[Json]:
    r = e.http.get(f"/orvix/conversations/{cid}/turns")
    assert r.status_code == 200, r.text
    return r.json()


def wait_until(cond: Callable[[], bool], timeout: float, what: str) -> None:
    deadline = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < deadline, f"timed out after {timeout} s waiting for: {what}"
        time.sleep(0.05)


@dataclass
class Streamed:
    status: int = 0
    turn_id: str | None = None
    chunks: list[Json] = field(default_factory=list[Json])
    text: str = ""
    finish: str | None = None
    usage: Json | None = None
    error: Json | None = None
    done: bool = False
    ttft: float | None = None
    total: float = 0.0
    body: str = ""


def stream(
    client: httpx.Client,
    req: Json,
    *,
    on_headers: Callable[[str | None], None] | None = None,
    on_content: Callable[[int], None] | None = None,
    hang_up_after: int | None = None,
) -> Streamed:
    """POST a streaming chat and parse the SSE; optionally hang up after N content chunks."""
    s = Streamed()
    t0 = time.monotonic()
    n = 0
    with client.stream("POST", "/v1/chat/completions", json={**req, "stream": True}) as r:
        s.status, s.turn_id = r.status_code, r.headers.get("x-orvix-turn-id")
        if on_headers:
            on_headers(s.turn_id)
        if r.status_code != 200:
            s.body = r.read().decode()
            return s
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            data = line.removeprefix("data: ")
            if data == "[DONE]":
                s.done = True
                break
            chunk = json.loads(data)
            if "error" in chunk:
                s.error = chunk["error"]
                continue
            s.chunks.append(chunk)
            choice = chunk["choices"][0]
            if content := choice["delta"].get("content"):
                s.ttft = s.ttft or time.monotonic() - t0
                s.text += content
                n += 1
                if on_content:
                    on_content(n)
            if choice["finish_reason"]:
                s.finish, s.usage = choice["finish_reason"], chunk.get("usage")
            if hang_up_after and n >= hang_up_after:
                break  # leaving the `with` closes the connection mid-stream
    s.total = time.monotonic() - t0
    return s


class Background:
    """A streaming chat on its own thread and connection."""

    def __init__(self, e: EngineProcess, req: Json, *, chunks: int = 3, hang_up: bool = False):
        self.result: Streamed | None = None
        self.error: BaseException | None = None
        self.turn_id: str | None = None
        self.headers = threading.Event()  # response headers arrived (request accepted)
        self.content = threading.Event()  # `chunks` content chunks arrived

        def on_headers(turn_id: str | None) -> None:
            self.turn_id = turn_id
            self.headers.set()

        def on_content(n: int) -> None:
            if n >= chunks:
                self.content.set()

        def run() -> None:
            try:
                with e.client() as c:
                    self.result = stream(
                        c,
                        req,
                        on_headers=on_headers,
                        on_content=on_content,
                        hang_up_after=chunks if hang_up else None,
                    )
            except BaseException as ex:
                self.error = ex
            finally:
                self.headers.set()
                self.content.set()

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def join(self, timeout: float = 60) -> Streamed:
        self.thread.join(timeout)
        if self.error:
            raise self.error
        assert self.result is not None, f"stream still running after {timeout} s"
        return self.result


def stop(e: EngineProcess, turn_id: str | None) -> int:
    return e.http.post(f"/orvix/chat/{turn_id}/stop").status_code


# --------------------------------------------------------------------------- checks


def test_01_startup_prints_ready_line(live: Live, record_property: Record) -> None:
    e = live.e
    record_property("startup_s", e.startup_s)
    assert e.startup_s < 30, "engine took over 30 s to start"


def test_02_auth_required(live: Live) -> None:
    e = live.e
    with httpx.Client(base_url=e.base_url) as anon:
        assert anon.get("/orvix/health").status_code == 401
        bad = {"Authorization": "Bearer " + "0" * 64}
        assert anon.get("/v1/models", headers=bad).status_code == 401
        assert anon.post("/v1/chat/completions", json=body("hi"), headers=bad).status_code == 401
    assert e.http.get("/orvix/health").status_code == 200


def test_03_cors(live: Live) -> None:
    e = live.e
    with httpx.Client(base_url=e.base_url) as anon:
        pre = anon.options(
            "/v1/chat/completions",
            headers={
                "Origin": "tauri://localhost",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
    assert pre.status_code == 200, "preflight from the app must pass without a token"
    assert pre.headers.get("access-control-allow-origin") == "tauri://localhost"
    r = e.http.get("/orvix/health", headers={"Origin": "http://tauri.localhost"})
    assert r.headers.get("access-control-allow-origin") == "http://tauri.localhost"
    assert "x-orvix-turn-id" in r.headers.get("access-control-expose-headers", "").lower()
    r = e.http.get("/orvix/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers, "foreign origin must not be allowed"


def test_04_model_listed_and_backend(live: Live, record_property: Record) -> None:
    e = live.e
    ids = [m["id"] for m in e.http.get("/v1/models").json()["data"]]
    health = e.http.get("/orvix/health").json()
    record_property("backend", health["backend"])
    record_property("models_seen", ", ".join(ids))
    assert MODEL in ids, f"{MODEL} not in /v1/models: {ids}"
    assert health["model"] is None, "nothing should be loaded before the first chat"
    if ON_APPLE_SILICON:
        assert health["backend"] == "mlx", "Apple Silicon must use the MLX backend"


def test_05_first_chat_loads_model(live: Live, record_property: Record) -> None:
    e = live.e
    t0 = time.monotonic()
    r = e.http.post(
        "/v1/chat/completions", json=body("Reply with exactly one word: pong" + NO_THINK)
    )
    record_property("first_reply_s_incl_model_load", round(time.monotonic() - t0, 2))
    text = reply(r)
    out = r.json()
    record_property("reply", strip_think(text)[:80])
    record_property("rss_mb_after_load", e.rss_mb())
    assert text.strip(), "the model generated nothing"
    assert out["choices"][0]["finish_reason"] in ("stop", "length")
    assert out["usage"]["completion_tokens"] > 0
    assert e.http.get("/orvix/health").json()["model"] == MODEL
    assert e.http.get("/orvix/conversations").json() == [], "a stateless call must save nothing"


def test_06_greedy_is_deterministic(live: Live) -> None:
    e = live.e
    req = body("Write one sentence about the sea." + NO_THINK, max_tokens=40)
    a = reply(e.http.post("/v1/chat/completions", json=req))
    b = reply(e.http.post("/v1/chat/completions", json=req))
    assert a == b, f"temperature 0 gave different replies:\n{a!r}\n{b!r}"


def test_07_stream_format_and_persistence(live: Live, record_property: Record) -> None:
    e = live.e
    cid = new_conversation(e)
    s = stream(e.http, body("Name three colors, comma separated." + NO_THINK, conversation_id=cid))
    assert s.status == 200, s.body
    assert s.error is None, s.error
    assert s.done, "stream did not end with [DONE]"
    assert s.chunks[0]["choices"][0]["delta"].get("role") == "assistant"
    assert all(c["object"] == "chat.completion.chunk" for c in s.chunks)
    assert all(c["id"] == f"chatcmpl-{s.turn_id}" for c in s.chunks)
    assert s.finish in ("stop", "length")
    assert s.usage and s.usage["completion_tokens"] > 0, "last chunk must carry usage"
    assert s.ttft is not None
    record_property("ttft_s", round(s.ttft, 3))
    record_property("tokens_per_s", round(s.usage["completion_tokens"] / (s.total - s.ttft), 1))

    user, assistant = turns(e, cid)
    assert (user["role"], user["parent_turn_id"]) == ("user", None)
    assert assistant["id"] == s.turn_id, "X-Orvix-Turn-Id must be the saved assistant turn"
    assert assistant["parent_turn_id"] == user["id"]
    assert assistant["content"] == s.text, "saved reply differs from streamed reply"
    assert assistant["finish_reason"] == s.finish
    assert assistant["model_id"] == MODEL
    assert assistant["completion_tokens"] == s.usage["completion_tokens"]
    conv = e.http.get(f"/orvix/conversations/{cid}").json()
    assert conv["title"] == user["content"][:80]


def test_08_follow_up_uses_history(live: Live, record_property: Record) -> None:
    e = live.e
    cid = new_conversation(e)
    first_msg = {"role": "user", "content": "My name is Zorblat. Just reply OK." + NO_THINK}
    first = reply(
        e.http.post(
            "/v1/chat/completions",
            json=body("", conversation_id=cid, max_tokens=1024) | {"messages": [first_msg]},
        )
    )
    # 1024 tokens: room for thinking models that ignore /no_think to finish thinking.
    follow = body("", conversation_id=cid, max_tokens=1024) | {
        "messages": [
            first_msg,
            {"role": "assistant", "content": first},
            {"role": "user", "content": "What is my name? One word." + NO_THINK},
        ]
    }
    full = reply(e.http.post("/v1/chat/completions", json=follow))
    answer = strip_think(full)
    record_property("answer", answer[:80])
    t = turns(e, cid)
    assert [x["role"] for x in t] == ["user", "assistant", "user", "assistant"]
    assert t[2]["parent_turn_id"] == t[1]["id"], "new user turn must hang off the last reply"
    assert t[3]["parent_turn_id"] == t[2]["id"]
    # Thinking counts too: the point is that the history reached the model.
    assert "zorblat" in full.lower(), f"model did not use the history: {full[-300:]!r}"


def test_09_regenerate_makes_sibling(live: Live) -> None:
    e = live.e
    cid = new_conversation(e)
    r1 = e.http.post(
        "/v1/chat/completions", json=body("Say a random fruit." + NO_THINK, conversation_id=cid)
    )
    reply(r1)
    old = r1.headers["x-orvix-turn-id"]
    r2 = e.http.post(
        "/v1/chat/completions",
        json=body("Say a random fruit." + NO_THINK, conversation_id=cid, regenerate_of=old),
    )
    reply(r2)
    user, a1, a2 = turns(e, cid)
    assert a1["id"] == old and a2["id"] == r2.headers["x-orvix-turn-id"]
    assert a1["parent_turn_id"] == a2["parent_turn_id"] == user["id"], "must be siblings"
    bad = body("x", conversation_id=cid, regenerate_of=user["id"])
    assert e.http.post("/v1/chat/completions", json=bad).status_code == 404


def test_10_max_tokens_gives_length(live: Live) -> None:
    e = live.e
    r = e.http.post("/v1/chat/completions", json=body(LONG, max_tokens=5))
    reply(r)
    out = r.json()
    assert out["choices"][0]["finish_reason"] == "length"
    assert out["usage"]["completion_tokens"] <= 5


def test_11_stop_route_cancels_and_saves_partial(live: Live, record_property: Record) -> None:
    e = live.e
    cid = new_conversation(e)
    bg = Background(e, body(LONG, conversation_id=cid, max_tokens=3000))
    assert bg.content.wait(120), "no tokens within 120 s"
    t0 = time.monotonic()
    assert stop(e, bg.turn_id) == 204
    s = bg.join(30)
    took = round(time.monotonic() - t0, 2)
    record_property("stop_to_stream_end_s", took)
    assert s.done and s.finish == "cancelled", f"finish={s.finish} done={s.done}"
    (assistant,) = [t for t in turns(e, cid) if t["role"] == "assistant"]
    assert assistant["finish_reason"] == "cancelled"
    assert assistant["content"] == s.text, "saved partial reply differs from what was streamed"
    assert stop(e, bg.turn_id) == 404, "stopping a finished turn must 404"
    assert took < 5, "stop took over 5 s"


def test_12_client_hang_up_cancels_and_saves(live: Live, record_property: Record) -> None:
    e = live.e
    cid = new_conversation(e)
    s = Background(e, body(LONG, conversation_id=cid, max_tokens=3000), hang_up=True).join(120)
    t0 = time.monotonic()

    def saved() -> bool:
        return any(t["role"] == "assistant" for t in turns(e, cid))

    wait_until(saved, 15, "assistant turn saved after the client hung up")
    record_property("saved_after_hang_up_s", round(time.monotonic() - t0, 2))
    (assistant,) = [t for t in turns(e, cid) if t["role"] == "assistant"]
    assert assistant["finish_reason"] == "cancelled", "generation kept running after hang-up"
    assert assistant["content"].startswith(s.text)


def test_13_full_queue_returns_429(live: Live) -> None:
    e = live.e
    running = Background(e, body(LONG, max_tokens=3000), chunks=1)
    assert running.content.wait(120), "first request produced no tokens"
    queued = [Background(e, body(LONG, max_tokens=3000), chunks=1) for _ in range(4)]
    for q in queued:
        assert q.headers.wait(30), "a queued request got no response headers"
    try:
        try:
            r = e.http.post("/v1/chat/completions", json=body("hi", max_tokens=5), timeout=10)
        except httpx.TimeoutException:
            raise AssertionError("6th request was queued instead of rejected with 429") from None
        assert r.status_code == 429, f"6th request: HTTP {r.status_code}, want 429"
        assert r.headers.get("retry-after") == "2"
    finally:
        for b in [running, *queued]:
            stop(e, b.turn_id)
    results = [b.join(60) for b in [running, *queued]]
    assert all(x.done for x in results), "a stopped stream did not end with [DONE]"
    reply(e.http.post("/v1/chat/completions", json=body("Say hi" + NO_THINK, max_tokens=16)))


def test_14_api_stays_responsive_while_generating(live: Live, record_property: Record) -> None:
    e = live.e
    bg = Background(e, body(LONG, max_tokens=3000))
    assert bg.content.wait(120)
    latencies: list[float] = []
    try:
        for _ in range(5):
            t0 = time.monotonic()
            assert e.http.get("/orvix/health").status_code == 200
            assert e.http.get("/orvix/conversations").status_code == 200
            latencies.append(time.monotonic() - t0)
            time.sleep(0.1)
    finally:
        stop(e, bg.turn_id)
        bg.join(30)
    record_property("max_api_latency_during_generation_ms", round(max(latencies) * 1000))
    assert max(latencies) < 1.0, "the event loop is blocked while the model generates"


def test_15_unknown_model_is_a_clean_error(live: Live) -> None:
    e = live.e
    for bad in ("not-a/real-model", "../../../etc/passwd"):
        r = e.http.post("/v1/chat/completions", json=body("hi", model=bad))
        assert r.status_code == 502, f"{bad}: HTTP {r.status_code}"
        assert "not installed" in r.text, r.text
    s = stream(e.http, body("hi", model="not-a/real-model"))
    assert s.error and "not installed" in s.error["message"], s.error
    assert s.done, "an error stream must still end with [DONE]"
    assert e.http.get("/orvix/health").json()["model"] == MODEL, "bad request unloaded the model"
    reply(e.http.post("/v1/chat/completions", json=body("Say hi" + NO_THINK, max_tokens=16)))


def test_16_bad_requests_are_rejected(live: Live) -> None:
    e = live.e
    cid = new_conversation(e)
    image = [{"type": "image_url", "image_url": {"url": "http://x/y.png"}}]
    cases: list[tuple[str, Json, int]] = [
        ("empty messages", body("x") | {"messages": []}, 422),
        ("temperature 5", body("x", temperature=5), 422),
        ("max_tokens 0", body("x", max_tokens=0), 422),
        ("image input", body("x") | {"messages": [{"role": "user", "content": image}]}, 422),
        ("unknown role", body("x") | {"messages": [{"role": "robot", "content": "x"}]}, 422),
        ("unknown conversation", body("x", conversation_id="nope"), 404),
        (
            "last message not from user",
            body("x", conversation_id=cid) | {"messages": [{"role": "assistant", "content": "x"}]},
            400,
        ),
        ("regenerate_of unknown turn", body("x", conversation_id=cid, regenerate_of="nope"), 404),
    ]
    wrong: list[str] = []
    for name, req, want in cases:
        got = e.http.post("/v1/chat/completions", json=req).status_code
        if got != want:
            wrong.append(f"{name}: HTTP {got}, want {want}")
    got = e.http.post(
        "/v1/chat/completions", content=b"{not json", headers={"content-type": "application/json"}
    ).status_code
    if got != 422:
        wrong.append(f"malformed JSON: HTTP {got}, want 422")
    assert not wrong, "; ".join(wrong)
    assert turns(e, cid) == [], "rejected requests must not save turns"


def test_17_unicode_round_trip(live: Live) -> None:
    e = live.e
    cid = new_conversation(e)
    text = "Привет 👋 你好, café — répète «oui»." + NO_THINK
    reply(e.http.post("/v1/chat/completions", json=body(text, conversation_id=cid, max_tokens=24)))
    user = turns(e, cid)[0]
    assert user["content"] == text
    assert e.http.get(f"/orvix/conversations/{cid}").json()["title"] == text[:80]


def test_18_long_prompt(live: Live, record_property: Record) -> None:
    e = live.e
    lines = [f"Line {i}: the code word is w{i * 7919 % 10007}." for i in range(1, 201)]
    question = "What is the code word on line 137? Reply with just the code word." + NO_THINK
    t0 = time.monotonic()
    r = e.http.post(
        "/v1/chat/completions", json=body("\n".join(lines) + "\n\n" + question, max_tokens=512)
    )
    took = time.monotonic() - t0
    answer = strip_think(reply(r))
    prompt_tokens = r.json()["usage"]["prompt_tokens"]
    record_property("prompt_tokens", prompt_tokens)
    record_property("seconds", round(took, 2))
    record_property("answer_correct", f"w{137 * 7919 % 10007}" in answer)
    record_property("rss_mb", e.rss_mb())
    assert prompt_tokens > 2000, f"prompt looks truncated: {prompt_tokens} tokens"


def test_19_extra_openai_fields_are_ignored(live: Live) -> None:
    e = live.e
    tool = {"type": "function", "function": {"name": "f", "parameters": {"type": "object"}}}
    req = body("Say hi" + NO_THINK, max_tokens=16) | {
        "tools": [tool],
        "tool_choice": "auto",
        "n": 1,
        "stop": ["\n\n\n"],
        "stream_options": {"include_usage": True},
        "presence_penalty": 0,
        "user": "someone",
    }
    reply(e.http.post("/v1/chat/completions", json=req))


def test_20_conversation_crud_and_cascade(live: Live) -> None:
    e = live.e
    cid = new_conversation(e, title="Trip", learn=False)
    c = e.http.get(f"/orvix/conversations/{cid}").json()
    assert (c["title"], c["learn"]) == ("Trip", False)
    c = e.http.patch(f"/orvix/conversations/{cid}", json={"title": "Trip 2"}).json()
    assert (c["title"], c["learn"]) == ("Trip 2", False), "PATCH changed a field it was not sent"
    assert e.http.patch(f"/orvix/conversations/{cid}", json={"learn": None}).status_code == 422
    assert e.http.get("/orvix/conversations").json()[0]["id"] == cid, "list must be newest first"
    reply(e.http.post("/v1/chat/completions", json=body("hi" + NO_THINK, conversation_id=cid)))
    assert e.http.delete(f"/orvix/conversations/{cid}").status_code == 204
    assert e.http.get(f"/orvix/conversations/{cid}").status_code == 404
    assert e.http.get(f"/orvix/conversations/{cid}/turns").status_code == 404
    assert e.http.delete(f"/orvix/conversations/{cid}").status_code == 404
    with closing(sqlite3.connect(live.data_dir / "orvix.db")) as db:
        left = db.execute("SELECT count(*) FROM turns WHERE conversation_id = ?", (cid,))
        assert left.fetchone()[0] == 0, "turns left behind after delete"


def test_21_thinking_is_inline_and_closed(live: Live, record_property: Record) -> None:
    e = live.e
    r = e.http.post(
        "/v1/chat/completions",
        json=body("What is 17 * 3? Think briefly, then answer.", max_tokens=1024),
    )
    text = reply(r)
    seen = "<think>" in text
    record_property("thinking_seen", seen)
    record_property("answer", strip_think(text)[:80])
    if seen and r.json()["choices"][0]["finish_reason"] == "stop":
        assert "</think>" in text, "reasoning opened with <think> but never closed"
        assert text.index("<think>") < text.index("</think>")


def test_22_sigterm_when_idle(live: Live, record_property: Record) -> None:
    e = live.e
    live.notes["conversations"] = len(e.http.get("/orvix/conversations").json())
    took, code, extra = e.terminate()
    record_property("shutdown_s", took)
    record_property("exit_code", code)
    assert code in (0, -signal.SIGTERM), f"exit code {code}\n{e.stderr_tail()}"
    assert took < 10, f"shutdown took {took} s"
    assert extra == "", f"engine printed more than the ready line on stdout: {extra[:200]!r}"


def test_23_restart_keeps_history(live: Live, record_property: Record) -> None:
    e = live.start()
    record_property("startup_s", e.startup_s)
    assert len(e.http.get("/orvix/conversations").json()) == live.notes["conversations"]
    assert e.http.get("/orvix/health").json()["model"] is None
    with closing(sqlite3.connect(live.data_dir / "orvix.db")) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1


def test_24_sigterm_during_generation(live: Live, record_property: Record) -> None:
    e = live.e
    cid = new_conversation(e)
    bg = Background(e, body(LONG, conversation_id=cid, max_tokens=3000))
    assert bg.content.wait(180), "no tokens within 180 s (includes model load)"
    took, code, _ = e.terminate()
    bg.thread.join(30)
    record_property("shutdown_s", took)
    record_property("exit_code", code)
    assert code in (0, -signal.SIGTERM), f"exit code {code}\n{e.stderr_tail()}"
    assert took < 12, f"shutdown with a live generation took {took} s"
    with closing(sqlite3.connect(live.data_dir / "orvix.db")) as db:
        row = db.execute(
            "SELECT finish_reason FROM turns WHERE conversation_id = ? AND role = 'assistant'",
            (cid,),
        ).fetchone()
    assert row is not None, "the interrupted reply was not saved"
    record_property("saved_finish_reason", row[0])
