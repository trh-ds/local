---
name: orvix-frontend
description: Project conventions for the orvix local React UI (apps/desktop/src) - a Vite + React 19 + TypeScript SPA inside the Tauri webview; the typed engine client in lib/api.ts, streaming chat over SSE with fetch, the TanStack Query vs Zustand split, Tauri invoke/events, shadcn/ui + Tailwind v4, Recharts on the Learning screen, and capturing usage signals. Use when editing anything under apps/desktop/src. Load vercel-react-best-practices, vercel-composition-patterns, react-query, shadcn and tailwind-design-system alongside.
---

# orvix frontend (React 19 + TS in Tauri)

A single-page app in the system WebView. No server rendering, no Next.js.

## What to ignore from the general React skills

`vercel-react-best-practices` targets React and Next.js. Skip every `server-*` rule, anything about RSC, Server Actions, `next/*` APIs, or hydration. Use `React.lazy` + `Suspense` where it says `next/dynamic`. Everything about re-renders, bundle size, async waterfalls and client patterns applies.

## Layout

```
src/
  main.tsx            QueryClientProvider, router, theme
  routes/             chat, models, connectors, learning, settings (one folder per screen)
  components/
    ui/               shadcn components (source we own; edit via the shadcn CLI conventions)
    chat/ models/ learning/ ...   feature components
  stores/             Zustand stores (UI state only)
  lib/
    api.ts            the only module that talks to the engine
    api-types.ts      generated from the engine's OpenAPI schema; never hand-edit
    tauri.ts          typed wrappers over invoke() and listen()
    query-keys.ts     query key factory
```

Use the router already in `package.json`; if none is set up yet, use TanStack Router (type-safe, pairs with TanStack Query). Screens: Chat, Models, Connectors, Learning, Settings.

## Talking to the engine (`lib/api.ts`)

- Get `{ base_url, token }` once from `invoke('engine_info')` (cache the promise; refetch on the `engine://status` restarted event). Every request sets `Authorization: Bearer <token>`.
- Types: generate `api-types.ts` with `openapi-typescript` from the engine's `/openapi.json` (`pnpm gen:api`). Endpoints are typed functions (`listModels()`, `sendSignal()`, ...); components never call `fetch` directly.
- Non-2xx -> throw `ApiError { status, code, message }`. 401 means the engine restarted: refresh `engine_info` once, then retry once.

## Streaming chat

- `EventSource` cannot send headers, so stream with `fetch` + `response.body` and parse SSE with `eventsource-parser`. Stop button = `AbortController.abort()`; also call `/orvix/chat/{turn_id}/stop` so the engine frees the GPU at once.
- Read `X-Orvix-Turn-Id` from the response headers before reading the body; signals need it.
- Do not set React state per token. Append chunks to a ref and flush to state once per animation frame (`requestAnimationFrame`).
- Markdown: render finished blocks memoized and only re-render the last, growing block. Load shiki lazily and highlight only completed code blocks; plain `<pre>` while a block is still streaming.
- Tool calls: render `awaiting_approval` events as an inline card with Approve / Deny (`POST /orvix/chat/{turn_id}/approve`).

## State: Query vs Zustand

- **TanStack Query owns all engine data** (models, conversations, turns, connectors, learning stats, settings). Keys come from `query-keys.ts` (`qk.conversations.detail(id)`). After a mutation, invalidate or `setQueryData`; never copy query data into Zustand.
- **Zustand owns UI-only state**: active conversation id, composer draft, sidebar open, the in-flight stream buffer. Small stores per feature, selectors with `useShallow` when picking several fields, no derived data stored.
- Engine pushes (download progress, learning status) arrive by SSE and update the query cache with `setQueryData`.

## Tauri

- `invoke` from `@tauri-apps/api/core`, `listen` from `@tauri-apps/api/event`. Wrap both in `lib/tauri.ts` with typed command names and payloads.
- Every `listen` in a `useEffect` must return the `unlisten` cleanup (the promise resolves to it; handle the unmount-before-resolve race).
- Secrets go in once through `set_api_key` / `set_connector_secret` and are never read back; show "Key saved" from `has_api_key`.

## Signals from the UI

These are the app's training signal, so wire them carefully and only when consent is on and the chat's "never learn from this" toggle is off (both come from settings / the conversation query):

- Copy button on a reply -> `sendSignal({turn_id, kind: "copy"})`.
- Edit reply -> inline editor; on save -> `kind: "edit"` with the edited text.
- Regenerate -> new completion request with `regenerate_of: <turn_id>` (the engine records the signal).
- Thumbs up/down if shown -> `thumbs_up` / `thumbs_down`.

Fire-and-forget with retry; signals must never block or break the chat UI.

## UI

- shadcn/ui components and Tailwind v4 (CSS-first `@theme`, semantic tokens like `bg-background`, `text-muted-foreground`; `cn()` for conditional classes). Dark mode follows the system.
- Chat header shows the adapter badge, for example "Qwen3-8B · v7", from the active model + adapter query.
- Learning screen: shadcn `chart` (Recharts) for win rate vs base per adapter version and eval scores; rollback button per retired version with a confirm dialog.
- Keyboard: Enter sends, Shift+Enter newline, Esc stops generation, Cmd+K focuses the conversation search.

## Quality bar

TypeScript `strict`, no `any`, no non-null assertions on API data. ESLint with `react-hooks`. Tests with Vitest + Testing Library; mock the engine with MSW and Tauri with `mockIPC` from `@tauri-apps/api/mocks`. Test the stream parser, the signal wiring and the approval flow.
