import json
import threading
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from orvix_core.db import connect, new_id
from orvix_engine.inference import ChatJob, ChatMessage
from orvix_engine.inference.ollama import OllamaBackend
from orvix_engine.store import migrate
from orvix_engine.worker import GpuWorker, QueueFull


def test_new_id_is_a_sortable_ulid() -> None:
    a = new_id()
    b = new_id()
    assert len(a) == 26
    assert set(a) <= set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")
    assert a[:10] <= b[:10]  # timestamp part


def test_migrate_is_idempotent(tmp_path: Path) -> None:
    with closing(connect(tmp_path / "x.db")) as conn:
        assert migrate(conn) == 1
        assert migrate(conn) == 1
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"conversations", "turns", "signals", "judgments", "adapters"} <= tables


def test_worker_rejects_when_too_many_wait() -> None:
    worker = GpuWorker(max_waiting=2)  # not started: everything waits
    worker.submit_generation(lambda: None)
    worker.submit_generation(lambda: None)
    with pytest.raises(QueueFull):
        worker.submit_generation(lambda: None)


def test_worker_runs_jobs_on_one_thread() -> None:
    worker = GpuWorker()
    seen: list[str] = []
    done = threading.Event()
    worker.start()

    def record() -> None:
        seen.append(threading.current_thread().name)

    def boom() -> None:
        raise RuntimeError("boom")  # logged, worker keeps going

    worker.submit_generation(record)
    worker.submit_generation(boom)
    worker.submit_generation(record)
    worker.submit_generation(done.set)
    assert done.wait(5)
    worker.stop()
    assert seen == ["gpu-worker", "gpu-worker"]


def test_ollama_puts_thinking_inline() -> None:
    lines = [
        {"message": {"content": "", "thinking": "Hmm"}, "done": False},
        {"message": {"content": "", "thinking": " ok"}, "done": False},
        {"message": {"content": "Hi"}, "done": False},
        {"message": {"content": "!"}, "done": False},
        {
            "message": {"content": ""},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 5,
            "eval_count": 4,
        },
    ]
    body = "\n".join(json.dumps(x) for x in lines)
    client = httpx.Client(
        base_url="http://ollama",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text=body)),
    )
    job = ChatJob("m", [ChatMessage("user", "hi")], 0.7, 0.95, 64)
    deltas = list(OllamaBackend("http://ollama", client).stream_chat(job, threading.Event()))
    assert "".join(d.text for d in deltas) == "<think>Hmm ok</think>Hi!"
    assert (deltas[-1].finish_reason, deltas[-1].prompt_tokens, deltas[-1].completion_tokens) == (
        "stop",
        5,
        4,
    )


def test_ollama_closes_unfinished_thinking() -> None:
    lines = [
        {"message": {"content": "", "thinking": "Hmm"}, "done": False},
        {"message": {"content": ""}, "done": True, "done_reason": "length"},
    ]
    body = "\n".join(json.dumps(x) for x in lines)
    client = httpx.Client(
        base_url="http://ollama",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text=body)),
    )
    job = ChatJob("m", [ChatMessage("user", "hi")], 0.7, 0.95, 1)
    deltas = list(OllamaBackend("http://ollama", client).stream_chat(job, threading.Event()))
    assert "".join(d.text for d in deltas) == "<think>Hmm</think>"
    assert deltas[-1].finish_reason == "length"
