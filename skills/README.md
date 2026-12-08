# Project skills (Claude Code)

Claude Code loads these skills when it runs inside `orvixapp/` (through `.claude/skills -> ../skills`). Each skill's `description` decides when it is used; the body loads only then.

The big picture lives in `ARCHITECTURE.md` at the repo root (imported by `CLAUDE.md`). Start with **`orvix-architecture`**: it points there and says which other skill to load for each area.

## Project skills (written for this repo)

| Skill | Covers |
|---|---|
| `orvix-architecture` | Entry point: points to `ARCHITECTURE.md`, skill routing, dev commands, SQLite schema (`references/schema.md`) |
| `orvix-shell` | Tauri shell: process supervision, training gate, Keychain, tray, CSP, signing |
| `orvix-engine` | FastAPI `/v1` API, GPU worker thread, `InferenceBackend`, mlx-lm, model manager, signals, SQLite |
| `orvix-judge` | Laya Tier 1, LLM judge Tier 2, ground truth, API escalation, training eligibility rule |
| `orvix-trainer` | Dataset rows, replay, mlx-lm-lora runs, adapter config fix, eval gate, promote/rollback |
| `orvix-mcp-client` | MCP Python SDK v2 client, tool loop, approvals, connector secrets |
| `orvix-frontend` | React SPA conventions, engine client, SSE streaming, Query vs Zustand, signals UI |

## Framework and language skills (third-party, vendored)

| Skill | Source | License | Notes |
|---|---|---|---|
| `tauri-v2` | nodnarbnitram/claude-code-extensions | MIT | |
| `rust-skills` | leonardomso/rust-skills v1.7.0 | MIT | 268 per-rule files merged into one file per category; links rewritten |
| `fastapi` | tiangolo/fastapi (official, ships inside the package) | MIT | |
| `uv` | astral-sh/claude-code-plugins (official) | Apache-2.0 | |
| `mlx-dev` | ettrickshepherd/mlx-dev-skill | MIT | |
| `shadcn` | shadcn-ui/ui (official) | MIT | evals and agent configs removed |
| `vercel-react-best-practices` | vercel-labs/agent-skills | MIT | per-rule files removed; full text is in `AGENTS.md` |
| `vercel-composition-patterns` | vercel-labs/agent-skills | MIT | same as above |
| `react-query` | umxr/react-query-skills (TkDodo's guides) | MIT (per README) | |
| `tailwind-design-system` | wshobson/agents | MIT | |
| `python-type-safety` | wshobson/agents | MIT | |
| `async-python-patterns` | wshobson/agents | MIT | |
| `python-testing-patterns` | wshobson/agents | MIT | |

Vendored on 2026-12-08. To update one, replace its folder from the source repo and re-apply the note in the last column. Maintainer files (`CLAUDE.md`, `AGENTS.md` meant for contributors, changelogs, eval suites) are left out on purpose: a `CLAUDE.md` inside a skill folder would be loaded as instructions for this repo.

Not vendored, on purpose: the `mlx-lm-lora` repo's own skill drives its MCP training server, not code that calls the library, so `orvix-trainer` covers it instead. Anthropic's `mcp-builder` is for building servers; this app is a client.

## Adding a skill

```
skills/
└── <skill-name>/
    ├── SKILL.md          # required
    ├── references/       # optional: longer docs SKILL.md links to
    └── scripts/          # optional: helper scripts
```

```markdown
---
name: <skill-name>
description: <what it covers and when Claude should use it>
---

# <Title>

<Instructions, conventions, examples.>
```

`name` must match the folder name: lowercase, digits and hyphens only. Keep `SKILL.md` short and move detail into `references/`. Update the routing table in `orvix-architecture` when you add one.
