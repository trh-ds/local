---
name: orvix-engine
description: Project conventions for the orvix local Python engine (engine/) - FastAPI OpenAI-compatible /v1 API with SSE streaming, bearer-token auth, the InferenceBackend interface (MLX on Mac, Ollama on Linux dev), running mlx-lm safely on one GPU worker thread, LoRA adapter hot-swap, the HF model manager with RAM-fit check, signal logging and SQLite access. Use when editing engine/api, engine/inference, engine/models, engine/signals or engine/store. Load fastapi, mlx-dev, async-python-patterns and python-type-safety alongside.
---

# orvix engine (Python, FastAPI, mlx-lm)

Always-on local server. It serves chat, records signals, scores turns with Laya, and runs MCP tools. It never trains. Contracts with the shell (env vars, ready line, auth, routes) are in `ARCHITECTURE.md` section 8.

## Stack and style

- Python 3.12, one uv project in `engine/` (`uv add`, `uv run`; never pip). `src/` layout: `orvix_engine`, `orvix_trainer`, shared `orvix_core` (db, schemas, redaction).
- Pydantic v2 models for every request, response and DB row crossing a boundary; `pydantic-settings` for env config (`ORVIX_DATA_DIR`, `ORVIX_TOKEN`, ...).
- Full type hints, pyright strict, ruff (lint + format). `Protocol` for interfaces, `dataclass(slots=True, frozen=True)` for internal values.
- Logging: stdlib `logging` to stderr / `<data>/logs/engine.log`. Never log message text, tool arguments or secrets at INFO; IDs and sizes only.
- Never print to stdout except the single `ORVIX_ENGINE_READY {...}` line.

## Startup

```python
# orvix_engine/__main__.py (outline)
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.bind(("127.0.0.1", 0)); sock.listen(128)
port = sock.getsockname()[1]
config = uvicorn.Config(create_app(settings, port), log_config=None, lifespan="on")
asyncio.run(uvicorn.Server(config).serve(sockets=[sock]))
```

In the FastAPI `lifespan`: open the DB and apply migrations, start the GPU worker, restore the last active model + adapter (lazily, in the background), then print `ORVIX_ENGINE_READY {"port": N}` with `flush=True`. On shutdown: cancel in-flight generations, stop the worker, unload models, close the DB. Install a SIGTERM handler via uvicorn's normal shutdown; finish within 10 s.

Middleware: CORS (only `tauri://localhost`, `http://tauri.localhost`, the Vite dev origin), then auth: `Authorization: Bearer` compared with `secrets.compare_digest`; skip only `OPTIONS` preflights. 401 otherwise.

## The GPU worker (most important rule)

MLX is not safe to call from several threads, and the event loop must never block. So:

- One `GpuWorker` thread owns every MLX call (load, generate, unload, adapter swap) and also runs Laya scoring, so the two never compete for the GPU. It consumes jobs from a `queue.Queue`. This mirrors what `mlx_lm.server` does.
- Async endpoints submit a job and read results from an `asyncio.Queue`, fed with `loop.call_soon_threadsafe(q.put_nowait, item)`.
- Each generation job carries a `threading.Event` for cancellation, checked between tokens. Set it when the client disconnects (the SSE generator gets `asyncio.CancelledError` / `GeneratorExit`) or on `/orvix/chat/{id}/stop`.
- One generation at a time. If more than 4 jobs are waiting, return 429 with `Retry-After`.
- Laya jobs have lower priority than generation (use `queue.PriorityQueue`).

## InferenceBackend

```python
class InferenceBackend(Protocol):
    name: str
    def load(self, model: ModelRef, adapter: AdapterRef | None) -> LoadedInfo: ...
    def set_adapter(self, adapter: AdapterRef | None) -> None: ...
    def unload(self) -> None: ...
    def stream_chat(self, req: ChatJob, cancel: threading.Event) -> Iterator[Delta]: ...
    def count_tokens(self, messages: list[ChatMessage], tools: list[ToolSpec] | None) -> int: ...
```

- `MLXBackend` (darwin arm64). Import `mlx`, `mlx_lm` inside the module, and import the module only when `platform.system() == "Darwin"` and `platform.machine() == "arm64"`.
- `OllamaBackend` (Linux dev): streams from `http://127.0.0.1:11434/api/chat`. Adapters are a no-op there; training is Mac-only.
- `FakeBackend` (tests): yields scripted deltas.

## mlx-lm usage (MLXBackend)

```python
from mlx_lm import load, stream_generate
from mlx_lm.sample_utils import make_sampler, make_logits_processors

model, tokenizer = load(str(model_dir), adapter_path=str(adapter_dir) if adapter_dir else None)
prompt = tokenizer.apply_chat_template(messages, tools=tools or None, add_generation_prompt=True)
for r in stream_generate(model, tokenizer, prompt, max_tokens=max_tokens,
                         sampler=make_sampler(temp=temp, top_p=top_p),
                         logits_processors=make_logits_processors(repetition_penalty=rep) if rep else None):
    if cancel.is_set(): break
    emit(Delta(text=r.text, finish_reason=r.finish_reason))   # r.prompt_tokens, r.generation_tokens, r.generation_tps, r.peak_memory
```

- Pass `max_tokens=-1` only with an explicit stop rule; default from settings.
- Tool calls: render tools through the chat template; parse the model's tool-call output with the parser for that model family (keep parsers in `inference/tool_parsers/`, one per family, each with tests on recorded outputs).
- Adapter hot-swap for LoRA adapters: `mlx_lm.tuner.utils.remove_lora_layers(model)` then `load_adapters(model, path)`. `remove_lora_layers` only strips `LoRALinear`, so for DoRA (or anything unexpected) do a full `load(model_dir, adapter_path=...)`. Keep a test that a swapped model produces the same greedy tokens as a fresh load.
- After unload: drop all references, `gc.collect()`, `mx.clear_cache()`.
- `stream_generate` already handles the Metal wired-memory limit; do not set it yourself.

## Model manager

- Downloads with `huggingface_hub.snapshot_download(repo_id, local_dir=<data>/models/<org>__<name>, allow_patterns=["*.safetensors", "*.json", "tokenizer*", "*.jinja", "*.txt"])` in a background thread; report progress through `/orvix/models/downloads` (SSE).
- RAM-fit check before download and before load: weights bytes (sum of safetensors sizes from `HfApi().model_info(repo, files_metadata=True)`) + KV cache for the configured context (2 x layers x kv_heads x head_dim x ctx x bytes per element) + 1.5 GB overhead, compared with `mx.device_info()["max_recommended_working_set_size"]`. Refuse with a clear reason; show the numbers.
- Only MLX-format repos on Mac (for example `mlx-community/*`); keep a short curated list per RAM tier (16 GB: 3-4B 4-bit, 32 GB: 7-9B, 64 GB+: 14-32B/MoE), marked "verify on real machines".

## /v1 API (OpenAI-compatible)

- `POST /v1/chat/completions`: request model mirrors OpenAI (`model`, `messages`, `stream`, `temperature`, `top_p`, `max_tokens`, `tools`, `tool_choice`) plus optional extension fields `conversation_id`, `regenerate_of` (turn id). Unknown fields are ignored, not errors.
- Streaming uses FastAPI's native SSE (`from fastapi.sse import EventSourceResponse`; see the `fastapi` skill): each chunk is `{"id", "object": "chat.completion.chunk", "created", "model", "choices": [{"index": 0, "delta": {...}, "finish_reason": null}]}`, the last chunk carries `finish_reason` and `usage`, then a final raw `[DONE]` data line.
- Before streaming starts, create the user turn and reserve the assistant turn id; return it in the `X-Orvix-Turn-Id` header. Write the assistant turn when generation ends, including when cancelled (`finish_reason: "cancelled"`).
- `GET /v1/models` lists installed models.
- App routes live under `/orvix/*` in separate routers (`api/orvix_models.py`, `api/orvix_signals.py`, ...). Use `APIRouter`, `Annotated[..., Depends(...)]` dependencies for DB, settings and the worker.

## Signals

- `POST /orvix/signals` with `{turn_id, kind, payload}` for UI events: `copy` (+1), `edit` (payload has the edited text; creates a correction pair), `thumbs_*`.
- The engine records server-side signals itself: `regenerate` (-1 on the old turn when `regenerate_of` is set), `tool_error` / `tool_success` from MCP results, `correction` when the judge flags the next user turn as "no, I meant...".
- Before writing any signal, check consent and `conversations.learn`; if either is off, drop it silently.
- After an assistant turn is saved, enqueue Laya scoring (see `orvix-judge`). Scoring writes a `judgments` row; it never blocks the response.

## SQLite

- stdlib `sqlite3`, one connection per thread, opened with `PRAGMA journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`. From async code, call the repository through `run_in_threadpool` / `asyncio.to_thread`.
- All SQL lives in `store/repositories/*.py`, parameterised only. Write transactions are short; no network or GPU work inside one.
- Migrations: numbered `.sql` files in `store/migrations/` applied in order at startup, each in one transaction with its `PRAGMA user_version` bump. Never edit an applied migration; add a new one.

## Tests

- `pytest` + `httpx.AsyncClient(transport=ASGITransport(app=app))` with `FakeBackend` and a temp data dir. Cover: auth, SSE chunk format, cancellation on disconnect, turn persistence, consent gating of signals, 429 on a full queue.
- Live checks (`tests/test_live.py`) start a real `python -m orvix_engine` and talk to a real model; they are skipped unless `ORVIX_CHECK_MODEL` is set. Linux: `ORVIX_CHECK_MODEL=qwen3:4b uv run pytest tests/test_live.py` (Ollama). Mac: `scripts/mac-check.sh`, which also writes a report. Run it on a real Mac before merging anything that touches `MLXBackend`.
