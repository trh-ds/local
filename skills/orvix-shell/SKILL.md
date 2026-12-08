---
name: orvix-shell
description: Project conventions for the orvix local Tauri 2 shell (apps/desktop/src-tauri) - supervising the Python engine and trainer processes, the idle/power/thermal monitor that gates training, Keychain secrets, tray status, window close behaviour, CSP for talking to the local engine, and macOS signing. Use when editing src-tauri, adding a Tauri command, or touching process lifecycle. Load tauri-v2 and rust-skills alongside for framework and language rules.
---

# orvix shell (Tauri 2, Rust)

The shell is a supervisor, not an app server. It starts and stops processes, watches the machine, keeps secrets, and gives the UI two things: where the engine is, and native features. Contracts it must honour are in `ARCHITECTURE.md` section 8.

## Module layout (`src-tauri/src/`)

```
main.rs        thin: calls orvix_desktop_lib::run()
lib.rs         Builder: plugins, managed state, setup(), invoke_handler, run-event handling
engine.rs      EngineSupervisor: env bootstrap (uv sync), spawn, readiness, restart with backoff, shutdown
trainer.rs     TrainerSupervisor: start when IdleGate says yes, SIGTERM on stop, exit-code handling
monitor/       SystemMonitor trait; macos.rs (real), stub.rs (Linux dev, configurable fake)
secrets.rs     Keychain via `keyring`
tray.rs        TrayIconBuilder, status text, menu
commands.rs    every #[tauri::command]; thin wrappers over the modules above
error.rs       AppError (thiserror) + Serialize impl for commands
```

## Process supervision

- Use `tokio::process::Command`, not the shell plugin, for engine and trainer: you need SIGTERM, process groups and stdout line reading. Set `.process_group(0)` (unix) and `.kill_on_drop(true)`. Stop = `libc::kill(-pgid, SIGTERM)` (or `nix::sys::signal::killpg`), wait up to 20 s, then SIGKILL.
- `uv` is bundled as a sidecar (`bundle.externalBin: ["binaries/uv"]`, files named `uv-aarch64-apple-darwin` etc.). Use it only for `uv sync --frozen` into `<data>/venv` (`UV_PROJECT_ENVIRONMENT`, `UV_PYTHON_INSTALL_DIR` under the data dir). Then run `<data>/venv/bin/python -m orvix_engine` directly, so signals go straight to Python. Resolve the bundled uv path from the directory of `std::env::current_exe()`; verify on a built `.app` once, since dev and bundle layouts differ.
- Read engine stdout line by line; the first line starting `ORVIX_ENGINE_READY ` carries `{"port": N}`. Time out after 60 s on first boot (venv build) and 20 s after. Forward stderr to `<data>/logs/engine.log` (size-rotated).
- Crash policy: restart with exponential backoff (1 s, 2 s, 4 s ... max 60 s), give up after 5 failures in 10 minutes, and show the error in the UI via an event (`engine://status`).
- Per-launch token: 32 random bytes from `getrandom`, hex-encoded, passed only through env. Never log it, never put it in a URL.
- App exit: handle `RunEvent::ExitRequested` / `RunEvent::Exit`; stop the trainer first, then the engine, each with the SIGTERM -> wait -> SIGKILL sequence. Do not block the main thread; spawn on `tauri::async_runtime`.

## Training gate (monitor)

`SystemMonitor` returns a snapshot every 30 s: `idle_secs`, `on_ac`, `thermal` (nominal/fair/serious/critical), `low_power_mode`, `free_disk_bytes`.

- macOS: idle from IOKit `HIDIdleTime` (the `user-idle` crate, or `ioreg -c IOHIDSystem` as fallback); AC power from IOKit power sources (or `pmset -g batt`); thermal state and low-power mode from `NSProcessInfo` via `objc2-foundation`.
- Linux dev: `stub.rs` returns values from env/config so you can force "idle + on AC" while developing.

Start training only when all hold: idle >= 10 min, on AC, thermal nominal or fair, not low-power, >= 10 GB free, and the engine reports enough new signals (`GET /orvix/learning/pending`). Stop (SIGTERM) when: unplugged, thermal >= serious, low-power on, or the user comes back (idle < 30 s). Before starting on a 16 GB Mac, call the engine's `/orvix/models/unload`; after the trainer exits, reload.

Keep all thresholds in one `TrainingPolicy` struct with defaults; the Settings screen can change them later.

## Secrets

- `keyring` crate (v3) with features `apple-native` (macOS) and `sync-secret-service` (Linux dev). Service name = app identifier, user = provider name (`anthropic`, `openai`).
- Commands exposed to JS: `set_api_key(provider, key)`, `has_api_key(provider) -> bool`, `delete_api_key(provider)`, `set_connector_secret(connector_id, var, value)`, `delete_connector_secret(...)`. There is **no** command that returns a secret to the UI.
- The judge API key reaches only the trainer, through its environment, and only if the user opted in. Connector secrets (user = `mcp:<connector_id>:<VAR>`) are pushed to the engine's memory with `PUT /orvix/internal/connector-secrets/{connector_id}` when set and after every engine start (see `orvix-mcp-client`).

## Commands and errors

- Every command returns `Result<T, AppError>`; `AppError` is a `thiserror` enum with a manual `Serialize` that emits `{ "kind": "...", "message": "..." }`. No `String` errors, no `unwrap()` outside tests and `main`.
- Commands: `engine_info -> { base_url, token }`, `engine_restart`, `training_status`, `training_policy_get/set`, the secret commands, `open_logs_folder`. Register each in `generate_handler!` and give the UI only the capabilities it needs in `capabilities/default.json`.
- Long-lived status goes UI-ward as events (`engine://status`, `trainer://status`), not polling commands.

## Window, tray, CSP

- Closing the window hides it (`WindowEvent::CloseRequested` -> `api.prevent_close()` + `window.hide()`); quitting is from the tray menu or Cmd+Q. The engine keeps running while hidden.
- Tray (`tauri` feature `tray-icon`, `TrayIconBuilder`): status line ("Qwen3-8B · v7", "Learning...", "Engine stopped"), Open, Pause learning, Quit.
- CSP in `tauri.conf.json` must allow the engine: `connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:*`. Keep `default-src 'self'`; no remote origins.

## Build and release

- CI on GitHub Actions macOS runners with `tauri-apps/tauri-action`; secrets `APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID`, plus `TAURI_SIGNING_PRIVATE_KEY` for updater artifacts. The uv sidecar is signed with the app.
- The engine source ships as a bundle resource (`bundle.resources`) with its `pyproject.toml` and `uv.lock`; the venv itself is never bundled.

## Checks before you finish

`cargo clippy --all-targets -- -D warnings`, `cargo test`, and run `pnpm tauri dev` on Linux with the stub monitor to see the engine start, the ready line parsed, and shutdown leave no orphan Python processes (`pgrep -f orvix_engine`).
