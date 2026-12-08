"""Test backend: yields scripted deltas."""

import threading
from collections.abc import Iterator

from orvix_engine.inference import ChatJob, Delta


class FakeBackend:
    name = "fake"

    def __init__(
        self, reply: str = "Hello there, friend.", models: list[str] | None = None
    ) -> None:
        self.reply = reply
        self.models = models or ["fake-model"]
        self.loaded_model: str | None = None
        self.jobs: list[ChatJob] = []
        # Tests clear this to hold generation after the first token, then set it to release.
        self.gate = threading.Event()
        self.gate.set()
        self.paused = threading.Event()  # set while held at the gate

    def list_models(self) -> list[str]:
        return self.models

    def load(self, model: str) -> None:
        if model not in self.models:
            raise ValueError(f"unknown model {model!r}")
        self.loaded_model = model

    def unload(self) -> None:
        self.loaded_model = None

    def stream_chat(self, job: ChatJob, cancel: threading.Event) -> Iterator[Delta]:
        self.jobs.append(job)
        words = self.reply.split(" ")
        for i, word in enumerate(words[: job.max_tokens]):
            if cancel.is_set():
                return
            yield Delta(text=word if i == 0 else " " + word)
            while not self.gate.wait(0.01):
                self.paused.set()
                if cancel.is_set():
                    return
        yield Delta(
            finish_reason="length" if job.max_tokens < len(words) else "stop",
            prompt_tokens=sum(len(m.content.split()) for m in job.messages),
            completion_tokens=min(len(words), job.max_tokens),
        )
