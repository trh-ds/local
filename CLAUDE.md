# orvix local

Open-source Mac app that runs local models and improves its own model from everyday use (the orvixlabs loop: signals -> judges -> dataset -> LoRA -> eval gate -> better owned model).

@ARCHITECTURE.md

## Working rules

- Read the relevant skill before writing code: `skills/orvix-architecture` says which one for each folder.
- Never break the invariants in ARCHITECTURE.md section 9.
- MVP is P0 only. Do not build P1/P2 features unless asked.
- I develop on Linux. Keep MLX behind `InferenceBackend` and macOS-only Rust behind `#[cfg(target_os = "macos")]`; everything must run (with stubs) on Linux.
- If you change a contract (env vars, routes, exit codes, schema, adapter format), update ARCHITECTURE.md in the same change.
- Done means: tests pass, `ruff` + `pyright` / `clippy` / `tsc` clean.
