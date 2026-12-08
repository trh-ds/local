"""Linux dev backend: streams from a local Ollama. Adapters and training are Mac-only."""

import json
import threading
from collections.abc import Iterator
from typing import Any

import httpx

from orvix_engine.inference import ChatJob, Delta


class OllamaBackend:
    name = "ollama"

    def __init__(self, base_url: str, client: httpx.Client | None = None) -> None:
        self.loaded_model: str | None = None
        self._client = client or httpx.Client(
            base_url=base_url, timeout=httpx.Timeout(10, read=300)
        )

    def list_models(self) -> list[str]:
        r = self._client.get("/api/tags")
        r.raise_for_status()
        return [m["name"] for m in r.json()["models"]]

    def load(self, model: str) -> None:
        if model not in self.list_models():
            raise ValueError(f"model {model!r} is not installed")
        self.loaded_model = model  # Ollama itself loads it on the first request

    def unload(self) -> None:
        if self.loaded_model:
            self._client.post("/api/generate", json={"model": self.loaded_model, "keep_alive": 0})
        self.loaded_model = None

    def stream_chat(self, job: ChatJob, cancel: threading.Event) -> Iterator[Delta]:
        body: dict[str, Any] = {
            "model": job.model,
            "messages": [{"role": m.role, "content": m.content} for m in job.messages],
            "stream": True,
            "options": {
                "temperature": job.temperature,
                "top_p": job.top_p,
                "num_predict": job.max_tokens,
            },
        }
        thinking = False
        with self._client.stream("POST", "/api/chat", json=body) as r:
            if r.is_error:
                r.read()
                raise RuntimeError(f"ollama {r.status_code}: {r.text[:200]}")
            for line in r.iter_lines():
                if cancel.is_set():
                    return  # closing the stream makes Ollama stop generating
                if not line:
                    continue
                chunk = json.loads(line)
                msg = chunk.get("message", {})
                # Ollama splits reasoning out; put it back inline to match MLX output.
                text = ""
                if msg.get("thinking"):
                    text += ("" if thinking else "<think>") + msg["thinking"]
                    thinking = True
                if msg.get("content"):
                    text += ("</think>" if thinking else "") + msg["content"]
                    thinking = False
                if chunk.get("done"):
                    if thinking:
                        text += "</think>"
                    if text:
                        yield Delta(text=text)
                    yield Delta(
                        finish_reason="length" if chunk.get("done_reason") == "length" else "stop",
                        prompt_tokens=chunk.get("prompt_eval_count"),
                        completion_tokens=chunk.get("eval_count"),
                    )
                    return
                if text:
                    yield Delta(text=text)
