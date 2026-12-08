---
name: orvix-mcp-client
description: Project conventions for MCP connectors in orvix local (engine/mcp and the Connectors screen) - connecting to MCP servers as a client with the official Python SDK v2 (`mcp.Client`, stdio and Streamable HTTP), keeping sessions alive, exposing server tools to the worker model, the tool-call loop, approvals, timeouts, secrets, and recording tool results as signals. Use when editing engine/mcp, adding connector types, or changing how the model calls tools. This app is an MCP client; it does not build MCP servers.
---

# orvix MCP client

The engine connects to MCP servers the user adds (files, GitHub, Gmail, ...), lists their tools, offers them to the worker model, runs the calls the model makes, and feeds results back. Tool outcomes are also free ground truth for the judges.

## SDK

Python SDK `mcp` v2 (pin the minor version in `pyproject.toml`). Use the high-level `Client`:

```python
from mcp import Client, StdioServerParameters

# stdio server (local command)
params = StdioServerParameters(command="npx", args=["-y", "@modelcontextprotocol/server-filesystem", str(root)],
                               env={"SOME_TOKEN": token}, cwd=None)
async with Client(params, read_timeout_seconds=30, client_info=CLIENT_INFO) as client:
    tools = (await client.list_tools()).tools          # tool.name, tool.description, tool.input_schema
    result = await client.call_tool("read_file", {"path": "notes.md"})
    # result.content (list of content blocks), result.structured_content, result.is_error

# remote server: a URL string means Streamable HTTP
async with Client("https://example.com/mcp") as client: ...
```

- v2 negotiates the protocol version itself (`mode="auto"`); leave it unless a server needs `mode="legacy"`.
- v2 caches list results by server hints (`cache=CacheConfig()` default). Call `list_tools(cache_mode=...)` to force a refresh when the user presses "Refresh tools".
- Do not use v1 examples (`ClientSession` + `stdio_client` context-manager pairs) for new code; `Client` wraps them.

## Connection manager (`engine/mcp/manager.py`)

- One long-lived `Client` per enabled connector, owned by a supervisor task on the engine's event loop, using an `AsyncExitStack`. Do not open a new connection per tool call.
- States: `connecting`, `ready`, `error` (with message), `disabled`. Expose them at `GET /orvix/connectors`; the UI shows them on the Connectors screen.
- Reconnect with backoff (1, 2, 4 ... 60 s) on failure. A crashed stdio server must not crash the engine: catch, log, mark `error`.
- On engine shutdown, close every client (this terminates stdio subprocesses).
- Connector config is stored in `connectors.config` with env var **names** only, never values.
- Secret values: the shell is the only Keychain owner (a different binary reading the app's Keychain items triggers macOS prompts). The UI calls the shell command `set_connector_secret(connector_id, var, value)`; the shell stores it in Keychain and pushes it to the engine with `PUT /orvix/internal/connector-secrets/{connector_id}` (bearer token, loopback only). After every engine start, the shell pushes all connector secrets again. The engine keeps them in memory only and builds the stdio `env` / HTTP auth headers from them at connect time. Never write secret values to SQLite, logs, or responses.

## Tools to the model

- Namespace tool names as `<connector_slug>__<tool_name>` (models and chat templates break on dots and slashes; keep `[a-zA-Z0-9_]`, <= 64 chars). Keep a map back to `(connector_id, tool_name)`.
- Convert each tool to the OpenAI `tools` format: `{"type": "function", "function": {"name", "description", "parameters": tool.input_schema}}`. Truncate descriptions to ~1,000 characters. Offer at most ~30 tools per request; if more are enabled, pick by connector the user mentioned or recently used.
- Small local models handle few tools well. Prefer fewer, clearer tools over many.

## Tool-call loop

```
generate -> parse tool calls (family parser) -> for each call: validate args against input_schema (jsonschema)
  -> approval? -> call_tool with timeout -> tool message back -> generate again   (max 8 rounds)
```

- Validate arguments with `jsonschema` before calling. Invalid args go back to the model as a tool error message, not to the server.
- Approval: read-only tools may auto-run if the user allowed it per connector; anything that writes, sends or deletes needs a click in the UI (`awaiting_approval` event on the chat SSE stream, resumed by `POST /orvix/chat/{turn_id}/approve`). Tool annotations (`readOnlyHint`, `destructiveHint`) are hints from the server, not guarantees; default to asking.
- Timeout each call (default 60 s); on timeout, report a tool error to the model.
- Tool results to the model: text blocks joined; images and binary content summarised as `[image: <mime>, <size>]` unless the model supports them; cap at ~8k tokens with a truncation note.
- Record every call in the turn's `tool_calls` JSON (name, args, duration, is_error; not full results), and record `tool_success` / `tool_error` signals (respecting consent and the per-chat learn flag).

## Security

- Content returned by tools is untrusted data. It goes in `tool` messages only, never into the system prompt, and never changes approval settings.
- stdio servers run as the user. Show the exact command and args when the user adds one; never auto-install a server from a tool result or model output.
- Streamable HTTP servers: HTTPS only (allow `http://127.0.0.1` / `localhost` for local dev servers).

## Tests

Use an in-process server in tests: `Client` accepts an `MCPServer` instance directly, so build a tiny server with two tools (one read-only, one destructive) and test listing, namespacing, argument validation, approval gating, timeout, error results and signal recording without subprocesses.
