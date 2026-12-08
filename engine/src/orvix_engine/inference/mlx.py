# pyright: basic
# mlx / mlx_lm are untyped and only installed on darwin arm64; imports stay inside methods.
"""Apple Silicon backend (mlx-lm). Untested on Linux: run the `mac` tests on a real Mac."""

import gc
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from orvix_engine.inference import ChatJob, Delta


class MLXBackend:
    name = "mlx"

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self.loaded_model: str | None = None
        self._model: Any = None
        self._tokenizer: Any = None

    def list_models(self) -> list[str]:
        """Installed snapshots: <data>/models/<org>__<name>/ -> "<org>/<name>"."""
        if not self.models_dir.is_dir():
            return []
        return sorted(
            p.name.replace("__", "/", 1)
            for p in self.models_dir.iterdir()
            if (p / "config.json").is_file()
        )

    def load(self, model: str) -> None:
        from mlx_lm import load  # pyright: ignore[reportMissingImports]

        if model not in self.list_models():  # also rejects path tricks in the id
            raise ValueError(f"model {model!r} is not installed")
        self.unload()
        self._model, self._tokenizer = load(str(self.models_dir / model.replace("/", "__", 1)))
        self.loaded_model = model

    def unload(self) -> None:
        import mlx.core as mx  # pyright: ignore[reportMissingImports]

        self._model = self._tokenizer = None
        self.loaded_model = None
        gc.collect()
        mx.clear_cache()

    def stream_chat(self, job: ChatJob, cancel: threading.Event) -> Iterator[Delta]:
        from mlx_lm import stream_generate  # pyright: ignore[reportMissingImports]
        from mlx_lm.sample_utils import make_sampler  # pyright: ignore[reportMissingImports]

        messages = [{"role": m.role, "content": m.content} for m in job.messages]
        prompt = self._tokenizer.apply_chat_template(messages, add_generation_prompt=True)
        last = None
        for r in stream_generate(
            self._model,
            self._tokenizer,
            prompt,
            max_tokens=job.max_tokens,
            sampler=make_sampler(temp=job.temperature, top_p=job.top_p),
        ):
            if cancel.is_set():
                return
            last = r
            if r.text:
                yield Delta(text=r.text)
        if last is not None:
            yield Delta(
                finish_reason=last.finish_reason or "stop",
                prompt_tokens=last.prompt_tokens,
                completion_tokens=last.generation_tokens,
            )
