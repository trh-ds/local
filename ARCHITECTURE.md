# Architecture: orvix local

> Working name. Candidate product name: **Whet by Orvix** (not final).
> This file is the source of truth for how the system fits together. If code or a skill disagrees with it, fix one of them in the same change.

---

## 1. What we are building

An open-source macOS app (Apple Silicon) for chatting with local models, like the Claude app, that **improves its own model from everyday use**. Nobody labels anything: the app reads normal usage (regenerate, edit, copy, "no, I meant...", tool errors), judges turns automatically, builds training data, trains a LoRA adapter while the Mac is idle, and promotes it only if it beats the current one on evals.

**Why it exists.** It is the public demo of the orvixlabs loop: production failures -> evals -> training data -> a better *owned* model, carried forward across base models. It is not a separate company.

**Pitch:** "It learns from how you use it. You never have to label anything."

**MVP (P0, 4-6 weeks):** chat + MLX model manager, signal capture, Laya + small LLM judge, auto dataset + LoRA training, eval gate + rollback, MCP connectors.

**Non-goals for the MVP:** cloud sync, accounts, Windows/Intel Macs, team features, a memory/RAG system, image or voice input, training on Linux.

---

## 2. The learning loop

```
            ┌──────────────────────────── better worker model ◄────────────────┐
            ▼                                                                   │
  Worker model (chat, tools) ──► signals (regenerate, edit, copy,               │
                                  correction, tool error/success)               │
            │                                                                   │
            ▼                                                                   │
  Laya, Tier 1 (every turn, ~50 ms) ──sure──► judgments                         │
            │ unsure / code / factual / long / conflicts with a signal          │
            ▼                                                                   │
  Small LLM judge, Tier 2 (idle batch) + ground truth (+ opt-in API key)        │
            │                                                                   │
            ▼                                                                   │
  Eligibility rule (>= 2 independent sources agree, never Laya alone)          │
            │                                                                   │
            ▼                                                                   │
  Auto dataset: SFT + DPO rows, PII redacted, + replay data                     │
            │                                                                   │
            ▼                                                                   │
  LoRA training (mlx-lm-lora, idle + on AC) ──► eval gate ──pass──► promote ────┘
                                                    │
                                                    └──fail──► keep current adapter (rollback is always possible)
```

---

## 3. Models

| Role | Model | Where it runs | When |
|---|---|---|---|
| **Worker** | User-chosen MLX instruct model + current LoRA adapter | Engine, GPU worker thread (mlx-lm) | Always, for chat and tool calls |
| **Judge, Tier 1** | Laya, classic ModernBERT checkpoint `convaiinnovations/laya` (322-421M; 512-token English window, 1,024 multilingual) | Engine, GPU worker thread (PyTorch MPS) | Every assistant turn, after it is saved |
| **Judge, Tier 2** | 7-8B instruct, 4-bit (3B is too noisy). On 16 GB Macs: the worker model with a strict rubric prompt | Trainer process (mlx-lm) | Idle batch only, never while chat is live |
| *Optional* | User's frontier API key | Trainer, over HTTPS | Opt-in, hard cases only, redacted text only |

**Laya notes.** Zero-shot it is weak (0.362 on typed decisions vs 0.766 fine-tuned, author's numbers) and over-confident as shipped. It is triage only, with per-question thresholds fitted on our seed set. Since laya 0.5, `laya.Agent()` with no argument loads a *different* engine (a 0.8B LLM reader, "vega"), so always load the classic checkpoint by name and pin the laya version.

**Hardware tiers (verify on real machines):**

| Unified memory | Worker model | Training | Tier-2 judge |
|---|---|---|---|
| 16 GB | 3-4B 4-bit | QLoRA, SFT only (DPO only for 3-4B) | worker model + rubric |
| 32 GB | 7-9B | LoRA, SFT + DPO | 7-8B 4-bit |
| 64 GB+ | 14-32B / MoE | LoRA, SFT + DPO | 7-8B 4-bit |

Never load all three models at once. On 16 GB, the engine unloads the worker before the trainer starts.

---

## 4. System overview

```
┌──────────────────────── macOS app bundle ────────────────────────┐
│  Tauri 2 shell (Rust)                 React 19 UI (WebView)      │
│  - window, tray, auto-update          - Chat, Models, Connectors,│
│  - spawns/stops engine + trainer        Learning, Settings       │
│  - idle / power / thermal monitor     - talks to engine via HTTP │
│  - Keychain (secrets)                 - talks to shell via invoke│
└───────┬───────────────────────────────────────────┬──────────────┘
        │ spawn, SIGTERM, env                       │ HTTP + SSE, bearer token
        ▼                                           ▼
┌──────────────────────── Engine (Python, always on) ──────────────┐
│ FastAPI: /v1 (OpenAI-compatible) + /orvix/* app routes           │
│ GPU worker thread: mlx-lm inference, adapter swap, Laya scoring  │
│ Model manager (HF downloads, RAM-fit check) · MCP client         │
│ Signal logger · SQLite owner (migrations)                        │
└───────┬──────────────────────────────────────────────────────────┘
        │ shared SQLite (WAL) + adapters/ folder
        ▼
┌──────────────────────── Trainer (Python, idle only) ─────────────┐
│ judge batch -> dataset build -> mlx-lm-lora subprocess ->        │
│ adapter config fix -> eval gate -> promote / reject              │
└──────────────────────────────────────────────────────────────────┘
```

| Process | Owns | Never does |
|---|---|---|
| Shell | lifecycle of the other processes, machine monitoring, Keychain, tray, updates | ML work, writing SQLite, giving secrets to JS |
| UI | every screen, usage signals from clicks | reading the DB, reading secrets back |
| Engine | chat, model management, signals, Laya, MCP, DB migrations | training, running the Tier-2 judge during chat |
| Trainer | Tier-2 judging, datasets, training, evals, promotion | serving chat, running while the user is active |

---

## 5. Components

### 5.1 Shell (`apps/desktop/src-tauri`, Rust)
- **EngineSupervisor**: first launch runs bundled `uv sync --frozen` into `<data>/venv`, then starts `<data>/venv/bin/python -m orvix_engine` directly (no `uv run`, so signals reach Python). Reads the ready line, restarts on crash with backoff (1 s ... 60 s, give up after 5 failures in 10 min).
- **TrainerSupervisor**: starts `python -m orvix_trainer` when the training gate opens; SIGTERM -> 20 s -> SIGKILL; acts on exit codes.
- **SystemMonitor** (macOS impl + Linux stub): idle seconds (IOKit HIDIdleTime), AC power, thermal state and low-power mode (NSProcessInfo), free disk. Polled every 30 s.
- **Secrets**: `keyring` crate (Keychain). No command ever returns a secret to the UI.
- **Tray**: status ("Qwen3-8B · v7", "Learning...", "Engine stopped"), Open, Pause learning, Quit. Closing the window hides it; the engine keeps running.
- Processes run with `tokio::process`, own process group, `kill_on_drop`.

### 5.2 UI (`apps/desktop/src`, React 19 + TypeScript)
- Vite SPA, no server rendering. shadcn/ui + Tailwind v4, Zustand (UI-only state), TanStack Query (all engine data), react-markdown + shiki, Recharts (via shadcn `chart`).
- `lib/api.ts` is the only engine client; types generated from the engine's OpenAPI schema.
- Chat streams with `fetch` + SSE parsing (EventSource cannot send headers); token updates batched per animation frame.
- Screens: **Chat** (adapter badge "Qwen3-8B · v7", copy/edit/regenerate, tool approval cards), **Models** (download, load, RAM fit), **Connectors** (MCP servers, status), **Learning** (win rate vs base per version, eval results, rollback), **Settings** (consent, API key, training policy).

### 5.3 Engine (`engine/`, Python 3.12, FastAPI)
- **GPU worker**: one thread owns every MLX call and Laya scoring, fed by a priority queue (generation > scoring). Async endpoints never touch MLX directly. One generation at a time; > 4 waiting -> 429.
- **InferenceBackend** interface: `MLXBackend` (Mac), `OllamaBackend` (Linux dev), `FakeBackend` (tests).
- **mlx-lm**: `load(model, adapter_path=...)`, `stream_generate` with `make_sampler`. LoRA hot-swap = `remove_lora_layers` + `load_adapters`; DoRA or anything else = full reload.
- **Model manager**: `snapshot_download` from Hugging Face (MLX-format repos), RAM-fit check against `mx.device_info()["max_recommended_working_set_size"]` before download and load.
- **MCP client**: Python SDK v2 `mcp.Client`, one long-lived connection per connector, tools namespaced `<connector>__<tool>`, JSON-schema validation of arguments, approval for anything that writes, max 8 tool rounds per turn.
- **Signal logger**: UI signals + server-side signals (regenerate, tool success/error, correction). Dropped silently if consent is off or the chat has learning off.

### 5.4 Judges (`engine/judge/`)
- **Laya questions** (one forward pass): `addresses_request`, `follows_instructions`, `unwarranted_refusal` (noul), `turn_kind` (choice: code/factual/tool/writing/chit-chat); `user_correcting` scored on the next user message.
- **Clipping**: user tail <= 128 tokens; reply head 192 + tail 160 tokens. Clipped turns also go to Tier 2.
- **Tier 2**: pairwise with order swap (must agree both ways), yes/no checklists per turn kind, reference-based when a user edit exists. Greedy decoding, strict JSON, one retry, else `unsure`.
- **Ground truth** beats judges: MCP tool success/failure; opt-in sandboxed Python execution for code turns.
- **Eligibility rule**: verdict not `unsure` AND >= 2 independent sources agree (user signal, ground truth, LLM judge, API, Laya). Laya alone never qualifies. User edits are the strongest signal.

### 5.5 Trainer (`engine/trainer/`, `python -m orvix_trainer`)
1. preflight (schema version, disk, enough new data, lock file)
2. judge batch -> `judgments`
3. dataset build: SFT rows `{"messages": [...]}` (multi-turn OK); DPO rows `{"system", "prompt", "chosen", "rejected"}` (single-turn only), redacted, split 90/10 by conversation, + replay
4. train: `python -m mlx_lm_lora.train --config config.yaml` as a subprocess; **fresh LoRA on the base model each cycle** (no stacking); `fuse: false` (backend default is true); SFT, then DPO resuming the SFT adapter when there are enough pairs
5. **adapter config fix**: add `fine_tune_type` to `adapter_config.json` (mlx-lm-lora omits it, mlx-lm needs it), then test-load with `mlx_lm.load`
6. eval gate: personal suite (pairwise win rate >= 0.55 over >= 20 decided pairs) AND regression suite (>= active - 0.02, no category drop > 0.05)
7. promote in one transaction, or mark `rejected`

### 5.6 Storage
`~/Library/Application Support/orvix-local/` (Linux dev: `$XDG_DATA_HOME/orvix-local/`), passed to Python as `ORVIX_DATA_DIR`:

```
orvix.db          SQLite, WAL, foreign keys, STRICT tables
models/           HF snapshots (<org>__<name>/)
adapters/<id>/    adapters.safetensors, adapter_config.json
datasets/<run>/   train.jsonl, valid.jsonl, config.yaml
evals/            seed sets, regression suite, results
logs/             engine.log, trainer.log (rotated)
venv/             Python env built by uv on first launch
```

---

## 6. Key flows

**First launch.** Shell starts -> `uv sync` builds the venv (progress shown) -> engine starts -> consent screen (learning on/off, explained plainly) -> Models screen suggests a model for this Mac's RAM -> download -> chat.

**Chat turn.**
1. UI `POST /v1/chat/completions` (`stream: true`, `conversation_id`, optional `regenerate_of`).
2. Engine saves the user turn, reserves the assistant turn id (`X-Orvix-Turn-Id` header), queues a job on the GPU worker.
3. Tokens stream as OpenAI-style SSE chunks; tool calls pause for approval if needed, run through MCP, and generation resumes.
4. On finish or cancel, the assistant turn is saved; Laya scoring is queued at low priority.

**Signals.** Copy / edit / thumbs come from the UI (`POST /orvix/signals`); regenerate, tool results and corrections are recorded by the engine. All respect consent and the per-chat toggle.

**Learning cycle.** Shell sees idle >= 10 min + AC + thermal OK + enough new signals -> (16 GB: tells engine to unload) -> starts trainer -> trainer runs the pipeline -> exit 0 -> shell calls `POST /orvix/adapters/reload` -> UI badge goes "v7" -> "v8". If the user returns, unplugs, or the Mac heats up: SIGTERM, exit 12, nothing changes.

**Rollback.** Learning screen -> pick an older version -> `POST /orvix/adapters/{id}/activate` -> swap in one transaction -> engine reloads.

---

## 7. Data model

Tables: `settings`, `projects`, `conversations` (incl. `learn` flag), `turns` (with `parent_turn_id` for regenerations), `signals`, `judgments`, `dataset_items` (the exact redacted training row), `adapters` (status: training/candidate/active/retired/rejected; one active per base model), `eval_runs`, `connectors` (env var *names* only).

Migrations in `engine/src/orvix_engine/store/migrations/NNNN_name.sql` are the source of truth; the schema version is SQLite's `PRAGMA user_version`. The annotated starting DDL is in `skills/orvix-architecture/references/schema.md`.

Write ownership: engine writes chat, signals, Laya judgments, connectors, settings; trainer writes LLM/ground-truth judgments, dataset items, adapters, eval runs.

---

## 8. Interfaces and contracts

**Shell -> engine environment:** `ORVIX_DATA_DIR`, `ORVIX_TOKEN` (random 32-byte hex per launch; the engine refuses fewer than 16 chars), `ORVIX_LOG_LEVEL`. Linux dev only: `ORVIX_OLLAMA_URL` (default `http://127.0.0.1:11434`).
**Ready line:** the engine binds `127.0.0.1:0` and prints exactly one stdout line: `ORVIX_ENGINE_READY {"port": N}`. All other output goes to stderr/logs.
**Auth:** every request carries `Authorization: Bearer <token>`. CORS allows only `tauri://localhost`, `http://tauri.localhost` and the Vite dev origin `http://localhost:1420`, and exposes `X-Orvix-Turn-Id`. The engine serves no docs or OpenAPI route; generate UI types from `create_app(...).openapi()`.

**Chat completions:** with `conversation_id`, the engine saves the user turn (parent = the conversation's latest turn) and the assistant turn (also when stopped: `finish_reason: "cancelled"`); with `regenerate_of`, no user turn is saved and the new reply is a sibling of the old one. Without `conversation_id` the call is stateless: nothing is saved and nothing is learned. Reasoning text is inline as `<think>...</think>` on every backend. Errors after streaming starts arrive as one `{"error": {...}}` chunk, then `[DONE]`.

**Engine HTTP surface:**

| Route | Purpose |
|---|---|
| `GET /v1/models`, `POST /v1/chat/completions` | OpenAI-compatible chat (SSE when streaming) |
| `GET /orvix/health` | liveness + loaded model/adapter |
| `GET /orvix/models`, `POST /orvix/models/download`, `GET /orvix/models/downloads` (SSE), `POST /orvix/models/load`, `POST /orvix/models/unload` | model manager |
| `/orvix/conversations` (CRUD), `GET /orvix/conversations/{id}/turns` | history |
| `POST /orvix/chat/{turn_id}/stop`, `POST /orvix/chat/{turn_id}/approve` | stop generation, approve a tool call |
| `POST /orvix/signals` | UI signals |
| `/orvix/connectors` (CRUD), `POST /orvix/connectors/{id}/refresh`, `PUT /orvix/internal/connector-secrets/{id}` | MCP connectors; secrets pushed by the shell, kept in memory |
| `GET /orvix/learning/stats`, `GET /orvix/learning/pending`, `GET /orvix/learning/events` (SSE) | Learning screen, training gate |
| `GET /orvix/adapters`, `POST /orvix/adapters/reload`, `POST /orvix/adapters/{id}/activate` | versions, reload, rollback |
| `GET/PUT /orvix/settings` | consent, policy, preferences |

**Shell commands (invoke):** `engine_info -> {base_url, token}`, `engine_restart`, `training_status`, `training_policy_get/set`, `set_api_key`, `has_api_key`, `delete_api_key`, `set_connector_secret`, `delete_connector_secret`, `open_logs_folder`. **Events:** `engine://status`, `trainer://status`.

**Shell -> trainer:** env `ORVIX_DATA_DIR`, plus `ORVIX_JUDGE_API_KEY` only if opted in. Exit codes: `0` promoted, `10` gate failed, `11` not enough data, `12` interrupted, other = error.

**Adapter format:** mlx-lm layout (`adapters.safetensors` + `adapter_config.json` with `fine_tune_type`, `num_layers`, `lora_parameters`). Anything the engine cannot load with `mlx_lm.load` is rejected.

---

## 9. Invariants (never break these)

1. Never hold all three models in memory at once.
2. Never train on Laya scores alone; eligibility needs two agreeing sources.
3. No adapter goes live without passing both eval suites; every promotion is reversible.
4. Nothing is learned without setup consent; "never learn from this" chats produce no signals, judgments or dataset items.
5. PII is redacted before anything enters `dataset_items` or leaves the machine.
6. Default is fully local; the API key is opt-in, judge-only, trainer-only.
7. MLX is called from exactly one thread; the event loop never blocks.
8. The trainer never runs while the user is active, on battery, or when the Mac is hot.
9. Secrets never reach the UI, SQLite, logs or URLs.
10. Tool output is untrusted data: it never enters the system prompt or changes approval settings.

---

## 10. Privacy and security
- All data stays in the data dir; no telemetry in the MVP.
- Loopback only (`127.0.0.1`), per-launch bearer token, strict CORS and CSP (`connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:*`).
- MCP stdio servers run as the user: show the exact command before adding; HTTPS only for remote servers; approval for anything that writes, sends or deletes.
- Optional code execution for ground truth runs sandboxed: temp dir, no network, 10 s timeout, Python snippets only.

---

## 11. Platform and development
- **Developed on Linux (ASUS F15), shipped on Apple Silicon.** MLX imports are lazy and behind `InferenceBackend`; on Linux the engine uses Ollama and training is unavailable. macOS-only Rust lives behind `#[cfg(target_os = "macos")]` with stubs.
- **CI:** GitHub Actions macOS runners build, sign and notarize (tauri-action; Apple certificate + notary secrets; updater signing key). The engine ships as a bundle resource with `pyproject.toml` + `uv.lock`; the venv is never bundled.
- **Still needed:** a real or rented Apple Silicon Mac to test inference, training, memory tiers and signing.
- **Mac check:** `scripts/mac-check.sh` sets the engine up on an Apple Silicon Mac (uv sync, MLX/Metal check), picks an MLX chat model already installed there (Hugging Face cache, LM Studio or any folder Spotlight indexes; nothing is downloaded; Ollama and GGUF models are reported but not usable), runs the unit tests and the live checks in `engine/tests/test_live.py` against a real engine process and model, and writes a report to paste back.
- **Known heavy dependency:** Laya pulls in PyTorch (hundreds of MB), downloaded into the venv on first launch. Later: convert Laya to ONNX/CoreML.

---

## 12. Repo layout

```
orvix-local/
├── ARCHITECTURE.md          this file
├── CLAUDE.md                agent entry point (imports this file)
├── skills/                  Claude Code skills (.claude/skills -> ../skills)
├── apps/desktop/
│   ├── src-tauri/           Rust shell: lib.rs, engine.rs, trainer.rs, monitor/, secrets.rs, tray.rs, commands.rs
│   └── src/                 React UI: routes/, components/{ui,chat,...}/, stores/, lib/{api,api-types,tauri,query-keys}.ts
├── engine/                  one uv project
│   ├── src/orvix_core/      db, schemas, redaction, settings
│   ├── src/orvix_engine/    api/, inference/, models/, mcp/, signals/, judge/{laya,llm,questions,rubrics}.py, store/
│   ├── src/orvix_trainer/   pipeline, dataset, train, evals, promote
│   └── tests/
├── evals/                   judge seed set, regression suite (app-shipped)
└── .github/workflows/       macOS build, sign, notarize
```

---

## 13. Tech stack

| Layer | Choice |
|---|---|
| Shell | Tauri 2, Rust (2024 edition), tokio, keyring, tray-icon, tauri-plugin-updater |
| UI | React 19, TypeScript (strict), Vite, Tailwind v4, shadcn/ui, Zustand 5, TanStack Query 5, react-markdown, shiki, Recharts |
| Engine | Python 3.12, uv, FastAPI (native SSE), Pydantic v2, uvicorn, mlx / mlx-lm, huggingface_hub, mcp (SDK v2), laya (pinned, classic checkpoint), sqlite3 |
| Trainer | mlx-lm-lora (subprocess, YAML config), mlx-lm for evals |
| Quality | pytest, ruff, pyright strict · cargo clippy, cargo test · Vitest, Testing Library, MSW |

---

## 14. Roadmap

**P0 (MVP):** chat + MLX model manager · signal capture · Laya + small LLM judge · auto dataset + LoRA training · eval gate + rollback · MCP connectors.
**P1:** memory vs weights split (facts -> memory/RAG, behaviour -> weights) · weekly "what I learned" screen · base-model migration (retrain on the stored dataset when a new base ships) · adapter export (Ollama/GGUF).
**P2 (bridge to orvixlabs B2B):** team mode (pooled opt-in data, trained centrally, deployed in the customer's VPC) · frontier key as teacher.

**Build order (P0):**

| Step | Scope | Done when |
|---|---|---|
| 1 | Engine inference + `/v1` + SQLite + chat UI | a streamed chat works end to end on Linux (Ollama) and on a Mac (MLX), turns persisted |
| 2 | Signals + Laya + Learning screen (scores only) | copy/edit/regenerate recorded; every turn gets a Laya judgment; Learning screen shows them |
| 3 | Trainer: judge batch -> dataset -> LoRA -> eval gate -> promote/rollback | an idle cycle on a Mac produces v2, it passes or is rejected correctly, rollback works |
| 4 | MCP connectors, tray, signing/notarization, open-source release | a signed, notarized build installs cleanly and connects to a filesystem MCP server |

---

## 15. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Judge drift / reward hacking | eval gate + real user signals; never train on Laya alone; judge precision tracked on a seed set |
| Forgetting | fresh adapter on base each cycle + replay data + regression suite |
| Thin data | implicit signals from normal use; minimum-data threshold before training |
| 16 GB RAM | never 3 models at once; judge only in the idle batch; worker unloaded before training |
| Laya weak zero-shot | triage only, fitted thresholds, Tier 2 for anything unsure |
| No Mac for development | InferenceBackend abstraction, Linux stubs, CI on macOS runners; rent a Mac for steps 1 and 3 |

---

## 16. Open decisions

- Product name (candidate: Whet by Orvix).
- UI router (default if unset: TanStack Router).
- Whether to move Tier 1 to Laya's newer "vega" engine later (73k-token context, built-in calibrated auto/review routing; costs a 0.8B model in memory).
- Exact curated model list per RAM tier (needs real-machine testing).

---

## 17. Where to look

Claude Code skills in `skills/` hold the detailed conventions. Start with `orvix-architecture`; it routes to `orvix-shell`, `orvix-frontend`, `orvix-engine`, `orvix-judge`, `orvix-trainer`, `orvix-mcp-client`, and the framework skills (tauri-v2, rust-skills, fastapi, mlx-dev, uv, shadcn, react-query, ...).

---

## 18. Glossary

| Term | Meaning |
|---|---|
| Worker model | the model the user chats with |
| Adapter | LoRA weights on top of the base model; versions shown as v1, v2, ... |
| Signal | implicit feedback from usage (copy, edit, regenerate, correction, tool result) |
| Judgment | a verdict on a turn from Laya, the LLM judge, ground truth or the API |
| Eligible | a judged turn allowed into training (two agreeing sources) |
| Replay | older training items mixed into each run to prevent forgetting |
| Eval gate | personal + regression suites a candidate must pass to go live |
| Promote / rollback | make an adapter active / make an older one active again |
| Training gate | the shell's idle + AC + thermal + data conditions for starting the trainer |
