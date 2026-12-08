"""InferenceBackend: the only place model runtimes are touched.

Every method is called from the GPU worker thread only (MLX is not thread-safe),
except list_models, which must not touch the runtime.
"""

import platform
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from orvix_core.settings import Settings


@dataclass(slots=True, frozen=True)
class ChatMessage:
    role: str
    content: str


@dataclass(slots=True, frozen=True)
class ChatJob:
    model: str
    messages: list[ChatMessage]
    temperature: float
    top_p: float
    max_tokens: int


@dataclass(slots=True, frozen=True)
class Delta:
    """A piece of generated text; the last one carries finish_reason and token counts."""

    text: str = ""
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class InferenceBackend(Protocol):
    name: str
    loaded_model: str | None

    def list_models(self) -> list[str]: ...
    def load(self, model: str) -> None: ...
    def unload(self) -> None: ...

    def stream_chat(self, job: ChatJob, cancel: threading.Event) -> Iterator[Delta]:
        """Yield text deltas, then one final delta with finish_reason ("stop" or "length").

        Check `cancel` between tokens; when it is set, stop and return without a final delta.
        Reasoning text, if the model produces it, is inline as <think>...</think>.
        """
        ...


def default_backend(settings: Settings) -> InferenceBackend:
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        from orvix_engine.inference.mlx import MLXBackend

        return MLXBackend(settings.data_dir / "models")
    from orvix_engine.inference.ollama import OllamaBackend

    return OllamaBackend(settings.ollama_url)
