---
name: orvix-architecture
description: Entry point for the orvix local app (this repo, orvixapp / orvix-local) - points to ARCHITECTURE.md (processes, contracts, routes, invariants, roadmap), says which skill to load for each folder, holds the starting SQLite schema, and lists the dev commands. Use before any non-trivial change in this repo, when deciding where new code goes, or when a change crosses the shell / engine / trainer boundary.
---

# orvix local: start here

1. Read `ARCHITECTURE.md` at the repo root. It is the source of truth for what we are building, the three processes, every contract (env vars, ready line, HTTP routes, shell commands, exit codes, adapter format), the invariants, and the roadmap. If code disagrees with it, fix one of them in the same change.
2. Load the skill for the area you are working on (table below).
3. The starting database schema is in [references/schema.md](references/schema.md); once migrations exist, they win.

## Which skill to load

| Working on | Load |
|---|---|
| `apps/desktop/src-tauri/**`: process supervision, training gate, tray, Keychain | `orvix-shell`, then `tauri-v2`, `rust-skills` |
| `apps/desktop/src/**` | `orvix-frontend`, then `vercel-react-best-practices`, `vercel-composition-patterns`, `react-query`, `shadcn`, `tailwind-design-system` |
| `engine/**/api`, `inference`, `models`, `signals`, `store` | `orvix-engine`, then `fastapi`, `async-python-patterns`, `python-type-safety`, `mlx-dev` |
| `engine/**/judge` | `orvix-judge` |
| `engine/**/orvix_trainer` | `orvix-trainer`, `mlx-dev` |
| `engine/**/mcp`, Connectors screen | `orvix-mcp-client` |
| Python deps, envs, running anything Python | `uv` |
| Python tests | `python-testing-patterns` |

## Commands

```bash
# engine (from engine/)
uv sync                      # install
uv run pytest                # tests (Linux: fake/Ollama backend)
uv run ruff check --fix && uv run ruff format
uv run pyright               # strict type check
ORVIX_CHECK_MODEL=qwen3:4b uv run pytest tests/test_live.py   # live checks via Ollama

# on an Apple Silicon Mac (from the repo root): setup + all tests + a report to paste back
./scripts/mac-check.sh

# desktop (from apps/desktop/)
pnpm install
pnpm tauri dev               # shell + UI; spawns the engine
pnpm lint && pnpm typecheck
cargo clippy --manifest-path src-tauri/Cargo.toml --all-targets -- -D warnings
cargo test  --manifest-path src-tauri/Cargo.toml
```

Done means: tests pass, lint/type checks are clean, and any contract that changed is updated in `ARCHITECTURE.md`.
