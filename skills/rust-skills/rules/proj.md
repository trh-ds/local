# `proj-` rules

Each section below is one rule; its id is the anchor (`#<rule-id>`).

---

<a id="proj-bin-dir"></a>

<!-- rule: proj-bin-dir -->

# proj-bin-dir

> Put multiple binaries in src/bin/

## Why It Matters

When a crate produces multiple binaries, placing them in `src/bin/` keeps the project organized. Each file becomes a separate binary target automatically, without manual `Cargo.toml` configuration.

## Bad

```
my-project/
├── Cargo.toml        # Complex [[bin]] sections for each binary
├── src/
│   ├── main.rs       # Which binary is this?
│   ├── server.rs     # Is this a module or binary?
│   ├── cli.rs        # Unclear
│   └── lib.rs
```

```toml
# Cargo.toml - verbose and error-prone
[[bin]]
name = "server"
path = "src/server.rs"

[[bin]]
name = "cli"
path = "src/cli.rs"
```

## Good

```
my-project/
├── Cargo.toml        # Clean, no [[bin]] needed
├── src/
│   ├── lib.rs        # Shared library code
│   └── bin/
│       ├── server.rs # Binary: my-project-server (or just server)
│       └── cli.rs    # Binary: my-project-cli (or just cli)
```

Each file in `src/bin/` automatically becomes a binary named after the file.

## Running Binaries

```bash
# Run specific binary
cargo run --bin server
cargo run --bin cli

# Build specific binary
cargo build --bin server

# Build all binaries
cargo build --bins
```

## Pattern: Binary with Multiple Files

For complex binaries, use directories:

```
src/
├── lib.rs
└── bin/
    ├── server/
    │   ├── main.rs      # Entry point
    │   ├── config.rs    # Server-specific module
    │   └── handlers.rs
    └── cli/
        ├── main.rs
        └── commands.rs
```

## Pattern: Shared Library Code

```rust
// src/lib.rs - Shared code
pub mod config;
pub mod database;
pub mod models;

// src/bin/server.rs - Server binary
use my_project::{config, database, models};

fn main() {
    let config = config::load();
    let db = database::connect(&config);
    // ...
}

// src/bin/cli.rs - CLI binary
use my_project::{config, models};

fn main() {
    let config = config::load();
    // CLI logic using shared code
}
```

## Binary Naming

| File Path | Binary Name |
|-----------|-------------|
| `src/main.rs` | `my-project` (crate name) |
| `src/bin/server.rs` | `server` |
| `src/bin/my-cli.rs` | `my-cli` |
| `src/bin/server/main.rs` | `server` |

## Explicit Configuration

When you need custom settings:

```toml
[[bin]]
name = "my-server"
path = "src/bin/server.rs"
required-features = ["server"]

[[bin]]
name = "my-cli"
path = "src/bin/cli.rs"
```

## Pattern: Default Binary

```toml
# src/main.rs is the default binary
# Additional binaries in src/bin/

[package]
name = "my-tool"
default-run = "my-tool"  # Or specify another
```

## See Also

- [proj-lib-main-split](./proj.md#proj-lib-main-split) - Keep main.rs minimal
- [proj-workspace-large](./proj.md#proj-workspace-large) - Workspace for larger projects
- [proj-flat-small](./proj.md#proj-flat-small) - Simple project structure

---

<a id="proj-build-rs-minimal"></a>

<!-- rule: proj-build-rs-minimal -->

# proj-build-rs-minimal

> Keep `build.rs` minimal, deterministic, and idempotent

## Why It Matters

Build scripts run on every Cargo invocation that touches their crate. Cargo decides whether to re-run a build script based on `cargo::rerun-if-changed` and `cargo::rerun-if-env-changed` directives: if you emit none, Cargo re-runs the script on every build; if you emit overly broad ones, you force unnecessary recompiles. Non-determinism (timestamps, UUIDs, network fetches) breaks reproducible builds, caching, and offline workflows. Parsing `rustc --version` strings to detect capabilities is fragile; the `autocfg` crate performs capability probes safely by compiling small snippets against the actual toolchain.

## Bad

```rust
// build.rs — overly broad, non-deterministic, network-dependent
use std::process::Command;

fn main() {
    // re-runs on every build because no rerun directives are emitted
    // (Cargo default: re-run if ANY file changes)

    // fragile: parses version string instead of probing capability
    let output = Command::new("rustc").arg("--version").output().unwrap();
    let version = String::from_utf8(output.stdout).unwrap();
    if version.contains("1.8") {
        println!("cargo::rustc-cfg=has_feature");
    }

    // network access breaks offline/reproducible builds
    let _resp = reqwest::blocking::get("https://example.com/schema.json").unwrap();
}
```

## Good

```rust
// build.rs — narrow directives, capability probe via autocfg, no network
fn main() {
    // Only re-run when these specific files change
    println!("cargo::rerun-if-changed=build.rs");
    println!("cargo::rerun-if-changed=src/generated.rs");
    println!("cargo::rerun-if-env-changed=MY_BUILD_FLAG");

    // Probe actual compiler capability instead of parsing version strings
    let ac = autocfg::new();
    // Emit cfg if the compiler supports the feature we need
    ac.emit_has_type("std::collections::BTreeMap");

    // Conditional cfg from env var
    if std::env::var("MY_BUILD_FLAG").is_ok() {
        println!("cargo::rustc-cfg=my_feature");
    }
}
```

```toml
[build-dependencies]
autocfg = "1"
```

## Guidelines

- Always emit at least `println!("cargo::rerun-if-changed=build.rs")` so the script only re-runs when it or its tracked inputs change.
- List every file the script reads: source files, schema files, code-gen templates. Missing a file means stale output; listing too many causes spurious rebuilds.
- Never make network calls. Download assets in advance and check them into the repo or use a `vendored` feature that ships them.
- Prefer `autocfg` or `rustversion` crates over parsing `rustc --version` for conditional compilation.
- Keep build scripts short. If codegen is complex, extract it into a library crate used by `build.rs`, not into `build.rs` itself.
- Avoid writing outside `OUT_DIR` (the directory Cargo provides for build output); writing elsewhere breaks sandboxed build environments.

## See Also

- [proj-feature-additive](proj.md#proj-feature-additive) - design features to be strictly additive
- [lint-cfg-check](lint.md#lint-cfg-check) - catch cfg typos with unexpected_cfgs

---

<a id="proj-dependency-cooldown"></a>

<!-- rule: proj-dependency-cooldown -->

# proj-dependency-cooldown

> Set a minimum publish age so the resolver skips brand-new dependency versions

## Why It Matters

Malicious or broken releases are usually yanked within hours or days. A dependency cooldown makes the resolver ignore versions published more recently than a chosen age, so `cargo update` and `cargo add` do not pull in a release the moment it appears. Cargo supports this since Rust 1.100 (RFC 3923). Versions already in `Cargo.lock` are not affected.

## Bad

```bash
# Pulls whatever was published a minute ago
cargo update
```

## Good

```toml
# .cargo/config.toml
[registry]
global-min-publish-age = "7 days"   # all registries

[resolver]
incompatible-publish-age = "deny"   # default: ignore too-new versions
```

With this config, `cargo update` reports that it locked packages "as of 7 days ago" and skips newer versions. Accepted units are seconds, minutes, hours, days, weeks and months. `"0"` allows everything.

Per-registry values override the global one:

```toml
[registries.my-registry]
min-publish-age = "0"   # trust the internal registry immediately
```

## Taking a Fix Immediately

When a security fix was published today, bypass the cooldown for that one update:

```bash
# one-off: allow new versions
cargo update --config resolver.incompatible-publish-age='"allow"' -p vulnerable-crate
# or pin a specific version
cargo update -p vulnerable-crate --precise 1.2.4
```

## Related Supply-Chain Defaults

- Commit `Cargo.lock` for binaries and use `--locked` in CI so builds use exactly what you reviewed.
- Since Rust 1.100, `cargo install` uses the lockfile packaged in the `.crate` by default, so `cargo install --locked` is now a no-op. Older toolchains still need `--locked`.
- Combine with MSRV-aware resolution. See [proj-msrv-declare](proj.md#proj-msrv-declare).

## Notes

- The check needs the registry index to carry publish times. The setting is ignored for registries that do not support it.
- Versions already recorded in `Cargo.lock` stay selectable, so the cooldown never forces a downgrade.

## See Also

- [proj-msrv-declare](proj.md#proj-msrv-declare) - MSRV-aware resolver
- [lint-cargo-lints](lint.md#lint-cargo-lints) - find unused dependencies
- [proj-workspace-deps](proj.md#proj-workspace-deps) - one place for dependency versions

---

<a id="proj-feature-additive"></a>

<!-- rule: proj-feature-additive -->

# proj-feature-additive

> Design Cargo features to be strictly additive

## Why It Matters

Cargo unifies features across the dependency graph: if any crate in the build enables a feature, every consumer of that crate gets it. A feature that removes or changes existing behavior will break crates that depend on the baseline behavior the moment a third dependency enables it. Features must only add capability — new trait impls, additional dependencies, optional integrations — never subtract. Mutually exclusive features are an anti-pattern in the Cargo model.

## Bad

```toml
[features]
# "no_std" disables std — enabling it REMOVES behavior
no_std = []

[dependencies]
# and somewhere in lib.rs:
# #[cfg(not(feature = "no_std"))]
# use std::collections::HashMap;
```

```rust
// lib.rs — toggling off std via a feature is non-additive
#[cfg(not(feature = "no_std"))]
use std::vec::Vec;

#[cfg(feature = "no_std")]
use alloc::vec::Vec;
```

## Good

```toml
[features]
# "std" ADDS std support; no_std is the baseline
default = ["std"]
std = []

# Optional integrations — purely additive
serde = ["dep:serde"]
tokio = ["dep:tokio"]

[dependencies]
serde = { version = "1", optional = true }
tokio = { version = "1", optional = true }
```

```rust,ignore
// lib.rs (a library-crate root, so it cannot build as a binary) — std is opt-in, no_std is the default baseline
#![cfg_attr(not(feature = "std"), no_std)]

#[cfg(not(feature = "std"))]
extern crate alloc;

#[cfg(feature = "std")]
use std::vec::Vec;

#[cfg(not(feature = "std"))]
use alloc::vec::Vec;
```

## Rules for Additive Features

- A feature may add new items, trait impls, or dependencies — never gate-away existing ones.
- If you ship a `no_std` crate, make `std` a feature in `default`, not the other way around.
- Mutually exclusive features (e.g. `backend-a` vs `backend-b`) cannot be enforced by Cargo; emit a compile-time error via `compile_error!` if both are set, and document the limitation clearly.
- Use `dep:` syntax (`dep:serde`) to keep optional dependency names out of the feature namespace.

## See Also

- [api-serde-optional](api.md#api-serde-optional) - gate Serialize/Deserialize behind a feature flag
- [proj-workspace-deps](proj.md#proj-workspace-deps) - use workspace dependency inheritance
- [lint-cfg-check](lint.md#lint-cfg-check) - catch feature-gate typos with unexpected_cfgs
- [test-utils-feature-gated](test.md#test-utils-feature-gated) - Gate test utilities behind a feature

---

<a id="proj-flat-small"></a>

<!-- rule: proj-flat-small -->

# proj-flat-small

> Keep small projects flat

## Why It Matters

Over-organizing small projects adds navigation overhead without benefit. A project with 5-10 files doesn't need nested directories. Start flat, add structure only when complexity demands it.

## Bad

```
src/
├── core/
│   └── mod.rs           # Just re-exports
├── domain/
│   ├── mod.rs
│   └── models/
│       ├── mod.rs
│       └── user.rs      # 50 lines
├── infrastructure/
│   ├── mod.rs
│   └── database/
│       ├── mod.rs
│       └── connection.rs # 30 lines
├── application/
│   ├── mod.rs
│   └── services/
│       └── mod.rs       # Empty
└── main.rs
```

## Good

```
src/
├── main.rs
├── lib.rs
├── config.rs
├── database.rs
├── user.rs
└── error.rs
```

## When to Add Structure

| File Count | Structure |
|------------|-----------|
| < 10 files | Flat in `src/` |
| 10-20 files | Group by feature |
| 20+ files | Feature folders with submodules |

## Progressive Structuring

### Stage 1: Flat

```
src/
├── main.rs
├── config.rs
├── user.rs
└── database.rs
```

### Stage 2: Logical Groups

```
src/
├── main.rs
├── config.rs
├── user.rs
├── order.rs        # Getting bigger
├── order_item.rs   # Related to order
└── database.rs
```

### Stage 3: Feature Folders

```
src/
├── main.rs
├── config.rs
├── user.rs
├── order/          # Now complex enough
│   ├── mod.rs
│   ├── model.rs
│   └── item.rs
└── database.rs
```

## Signs You Need More Structure

- Files exceed 300-500 lines
- Related files are hard to identify
- You're adding `_` prefixes for grouping (`user_model.rs`, `user_service.rs`)
- New team members get lost
- Same concepts repeated in file names

## Signs of Over-Structure

- Folders with 1-2 files
- `mod.rs` files that only re-export
- Deep nesting for simple concepts
- More lines in module declarations than code

## Example: CLI Tool

```
src/
├── main.rs         # Argument parsing, entry point
├── commands.rs     # CLI subcommands
├── config.rs       # Configuration loading
└── output.rs       # Formatting, printing
```

Not:

```
src/
├── cli/
│   └── commands/
│       └── mod.rs
├── config/
│   └── mod.rs
└── presentation/
    └── output/
        └── mod.rs
```

## See Also

- [proj-mod-by-feature](./proj.md#proj-mod-by-feature) - Feature organization
- [proj-lib-main-split](./proj.md#proj-lib-main-split) - Lib/main separation
- [proj-mod-rs-dir](./proj.md#proj-mod-rs-dir) - Multi-file modules

---

<a id="proj-lib-main-split"></a>

<!-- rule: proj-lib-main-split -->

# proj-lib-main-split

> Keep `main.rs` minimal, logic in `lib.rs`

## Why It Matters

Putting your logic in `lib.rs` makes it testable, reusable, and keeps `main.rs` as a thin entry point. Integration tests can only access your library crate, not binary code in `main.rs`.

## Bad

```rust
// src/main.rs - everything here
fn main() {
    let args = parse_args();
    let config = load_config(&args.config_path).unwrap();
    let db = connect_database(&config.db_url).unwrap();
    
    // Hundreds of lines of application logic...
    // All untestable from integration tests!
}

fn parse_args() -> Args { /* ... */ }
fn load_config(path: &str) -> Result<Config, Error> { /* ... */ }
fn connect_database(url: &str) -> Result<Db, Error> { /* ... */ }
// ... more functions that can't be tested
```

## Good

```rust
// src/main.rs - thin entry point
use my_app::{run, Config};

fn main() -> anyhow::Result<()> {
    let config = Config::from_env()?;
    run(config)
}

// src/lib.rs - all the logic
pub mod config;
pub mod database;
pub mod handlers;

pub use config::Config;

pub fn run(config: Config) -> anyhow::Result<()> {
    let db = database::connect(&config.db_url)?;
    let app = handlers::build_app(db);
    app.run()
}
```

## With CLI Arguments

```rust
// src/main.rs
use clap::Parser;
use my_app::{run, Args};

fn main() -> anyhow::Result<()> {
    let args = Args::parse();
    run(args)
}

// src/lib.rs
use clap::Parser;

#[derive(Parser, Debug)]
#[command(name = "myapp", version, about)]
pub struct Args {
    #[arg(short, long)]
    pub config: PathBuf,
    
    #[arg(short, long, default_value = "info")]
    pub log_level: String,
}

pub fn run(args: Args) -> anyhow::Result<()> {
    // All application logic here - testable!
}
```

## Project Structure

```
my_app/
├── Cargo.toml
├── src/
│   ├── main.rs       # Entry point only
│   ├── lib.rs        # Library root, re-exports
│   ├── config.rs     # Configuration
│   ├── database.rs   # Database connection
│   └── handlers/     # Request handlers
│       ├── mod.rs
│       └── users.rs
└── tests/
    └── integration.rs  # Can access lib.rs!
```

## Testing Benefits

```rust
// tests/integration.rs - can test everything!
use my_app::{Config, run, database};

#[test]
fn test_database_connection() {
    let config = Config::test_config();
    let db = database::connect(&config.db_url).unwrap();
    assert!(db.is_connected());
}

#[test]
fn test_full_workflow() {
    let config = Config::test_config();
    // Test the actual run function
    assert!(my_app::run(config).is_ok());
}
```

## Dead `pub` Items in Binaries

Nothing outside a binary crate can use its `pub` items, so `pub` there does not make them reachable and `dead_code` historically stayed silent about them. Since Rust 1.97, the allow-by-default lint `dead_code_pub_in_binary` reports unused `pub` items in binary crates. Turn it on in `main.rs`-only crates, or move reusable code into `lib.rs` where `pub` means public API.

```rust
#![warn(dead_code_pub_in_binary)]

pub fn unused_helper() {}  // warning: function is never used

fn main() {}
```

## Multiple Binaries

```rust
// src/lib.rs - shared code
pub mod core;
pub mod utils;

// src/bin/server.rs
use my_app::core::Server;

fn main() -> anyhow::Result<()> {
    Server::new()?.run()
}

// src/bin/cli.rs
use my_app::core::Client;

fn main() -> anyhow::Result<()> {
    let client = Client::new()?;
    client.execute_command()
}
```

## See Also

- [proj-bin-dir](proj.md#proj-bin-dir) - Put multiple binaries in src/bin/
- [proj-mod-by-feature](proj.md#proj-mod-by-feature) - Organize modules by feature
- [test-integration-dir](test.md#test-integration-dir) - Integration tests in tests/

---

<a id="proj-mod-by-feature"></a>

<!-- rule: proj-mod-by-feature -->

# proj-mod-by-feature

> Organize modules by feature, not type

## Why It Matters

Feature-based organization keeps related code together, making navigation intuitive and changes localized. Type-based organization (all handlers in one folder, all models in another) scatters related code across the codebase, making features harder to understand and modify.

## Bad

```
src/
├── controllers/
│   ├── user_controller.rs
│   ├── order_controller.rs
│   └── product_controller.rs
├── models/
│   ├── user.rs
│   ├── order.rs
│   └── product.rs
├── services/
│   ├── user_service.rs
│   ├── order_service.rs
│   └── product_service.rs
└── repositories/
    ├── user_repository.rs
    ├── order_repository.rs
    └── product_repository.rs
```

## Good

```
src/
├── user/
│   ├── mod.rs           # Re-exports public items
│   ├── model.rs         # User struct, types
│   ├── repository.rs    # Database operations
│   ├── service.rs       # Business logic
│   └── handler.rs       # HTTP handlers
├── order/
│   ├── mod.rs
│   ├── model.rs
│   ├── repository.rs
│   ├── service.rs
│   └── handler.rs
├── product/
│   ├── mod.rs
│   ├── model.rs
│   ├── repository.rs
│   └── handler.rs
└── lib.rs
```

## Benefits

| Aspect | Type-Based | Feature-Based |
|--------|------------|---------------|
| Finding code | Search across folders | One folder per feature |
| Adding feature | Touch 4+ folders | Create one folder |
| Understanding feature | Jump between folders | Everything in one place |
| Deleting feature | Hunt through codebase | Delete one folder |
| Code ownership | Unclear | Clear feature owners |

## Module Structure

```rust
// src/user/mod.rs
mod model;
mod repository;
mod service;
mod handler;

// Re-export public API
pub use model::{User, UserId, CreateUserRequest};
pub use handler::router;
pub(crate) use service::UserService;
```

## Shared Code

```
src/
├── user/
├── order/
├── shared/              # Cross-cutting concerns
│   ├── mod.rs
│   ├── database.rs      # Connection pool
│   ├── error.rs         # Common error types
│   └── middleware.rs    # Auth, logging
└── lib.rs
```

## When to Flatten

Small modules don't need deep nesting:

```
src/
├── user/
│   ├── mod.rs           # Contains User struct + simple functions
│   └── repository.rs    # Only if complex enough
├── config.rs            # Simple enough for single file
└── lib.rs
```

## Hybrid Approach

For larger features, nest further by concern:

```
src/
├── billing/
│   ├── mod.rs
│   ├── invoice/
│   │   ├── mod.rs
│   │   ├── model.rs
│   │   └── service.rs
│   ├── payment/
│   │   ├── mod.rs
│   │   ├── model.rs
│   │   └── processor.rs
│   └── shared.rs
```

## See Also

- [proj-flat-small](./proj.md#proj-flat-small) - Keep small projects flat
- [proj-pub-use-reexport](./proj.md#proj-pub-use-reexport) - Clean public API
- [proj-lib-main-split](./proj.md#proj-lib-main-split) - Lib/main separation

---

<a id="proj-mod-rs-dir"></a>

<!-- rule: proj-mod-rs-dir -->

# proj-mod-rs-dir

> Use mod.rs for multi-file modules

## Why It Matters

Rust offers two styles for multi-file modules. The `mod.rs` style is clearer for larger modules and aligns with how most Rust projects are structured. Choose one style consistently.

## Two Styles

### Style 1: mod.rs (Recommended for larger modules)

```
src/
├── user/
│   ├── mod.rs          # Module root
│   ├── model.rs
│   └── repository.rs
└── lib.rs
```

```rust
// src/lib.rs
mod user;  // Looks for user/mod.rs or user.rs

// src/user/mod.rs
mod model;
mod repository;
pub use model::User;
```

### Style 2: Adjacent file (Recommended for smaller modules)

```
src/
├── user.rs             # Module root
├── user/
│   ├── model.rs
│   └── repository.rs
└── lib.rs
```

```rust
// src/lib.rs
mod user;  // Looks for user.rs, then user/ for submodules

// src/user.rs
mod model;
mod repository;
pub use model::User;
```

## When to Use Each

| Scenario | Recommendation |
|----------|----------------|
| Simple module (1-3 submodules) | Adjacent file (`user.rs` + `user/`) |
| Complex module (4+ submodules) | `mod.rs` style (`user/mod.rs`) |
| Deep nesting | `mod.rs` at each level |
| Library with public modules | Consistent style throughout |

## mod.rs Benefits

- Clear that `user/` is a module directory
- All module code inside the folder
- Easier to move/rename entire modules
- Common in large codebases (tokio, serde)

## Adjacent File Benefits

- Module declaration outside directory
- Can see module's interface without entering folder
- Matches Rust 2018+ default lint preference
- Good for small modules with few submodules

## Example: Complex Module

```
src/
├── database/
│   ├── mod.rs          # Main module, re-exports
│   ├── connection.rs   # Connection pool
│   ├── migrations.rs   # Schema migrations
│   ├── queries/        # Sub-module for queries
│   │   ├── mod.rs
│   │   ├── user.rs
│   │   └── order.rs
│   └── error.rs
└── lib.rs
```

```rust
// src/database/mod.rs
mod connection;
mod migrations;
mod queries;
mod error;

pub use connection::Pool;
pub use error::DatabaseError;
pub use queries::{UserQueries, OrderQueries};
```

## Consistency Rule

Pick one style for your project and stick with it:

```toml
# Cargo.toml
[lints.clippy]
mod_module_files = "warn"  # Enforces mod.rs style
# OR
self_named_module_files = "warn"  # Enforces adjacent style
```

## See Also

- [proj-flat-small](./proj.md#proj-flat-small) - Keep small projects flat
- [proj-mod-by-feature](./proj.md#proj-mod-by-feature) - Feature organization
- [proj-pub-use-reexport](./proj.md#proj-pub-use-reexport) - Re-export patterns

---

<a id="proj-msrv-declare"></a>

<!-- rule: proj-msrv-declare -->

# proj-msrv-declare

> Declare `rust-version` (MSRV) in Cargo.toml and test it in CI

## Why It Matters

Setting `package.rust-version` causes Cargo to emit a clear, actionable error when the installed toolchain is too old, instead of a cryptic type or feature error deep inside your code. The resolver is MSRV-aware by default with `resolver = "3"` (the default for edition 2024): it avoids dependency versions whose own `rust-version` exceeds yours, preventing accidental MSRV breakage from transitive upgrades. Edition 2024 itself needs Rust 1.85, so that is the lowest MSRV for a 2024 crate. Without a declared MSRV, you have no contract with downstream users and no CI gate to catch regressions.

## Bad

```toml
[package]
name = "my-crate"
version = "0.1.0"
edition = "2021"
# no rust-version — users get cryptic errors on old toolchains,
# and nothing prevents a dep bump from silently raising the floor
```

## Good

```toml
[package]
name = "my-crate"
version = "0.1.0"
edition = "2024"
rust-version = "1.85"  # oldest toolchain you commit to supporting (edition 2024 needs 1.85)

[workspace]
resolver = "3"  # default for edition 2024; enables MSRV-aware dep resolution
```

CI job pinning the MSRV toolchain (GitHub Actions example):

```yaml
# .github/workflows/msrv.yml
- name: Install MSRV toolchain
  uses: dtolnay/rust-toolchain@master
  with:
    toolchain: "1.85"

- name: Check MSRV
  run: cargo check --all-features --locked
```

## MSRV-Aware Resolution

With resolver 3, `cargo add` and `cargo update` pick the newest dependency versions that fit your `rust-version`. The behaviour is controlled by `resolver.incompatible-rust-versions` in `.cargo/config.toml`:

```toml
# .cargo/config.toml
[resolver]
incompatible-rust-versions = "fallback"  # prefer compatible versions, allow others if none fit
```

Use `"allow"` to ignore `rust-version` while resolving. A one-off `cargo update --ignore-rust-version` or `cargo update --precise` overrides the check. Declaring `rust-version` also lets clippy's `incompatible_msrv` lint (in `clippy::suspicious`) flag std APIs newer than your MSRV.

## Choosing and Maintaining MSRV

- Pick the oldest stable toolchain your users are realistically running (check distro packages, embedded targets, corporate freeze windows).
- Do not go lower than needed — a lower MSRV widens the set of eligible dependency versions and can force you onto older, buggier releases.
- When you bump MSRV, treat it as a semver-minor change (for libraries) and document it in your changelog.
- Run `cargo msrv` (the `cargo-msrv` tool) to find the actual floor automatically.

## See Also

- [proj-workspace-deps](proj.md#proj-workspace-deps) - use workspace dependency inheritance
- [proj-dependency-cooldown](proj.md#proj-dependency-cooldown) - delay adopting freshly published dependency versions
- [lint-cargo-metadata](lint.md#lint-cargo-metadata) - warn on missing Cargo.toml metadata
- [doc-cargo-metadata](doc.md#doc-cargo-metadata) - fill Cargo.toml metadata fields

---

<a id="proj-prelude-module"></a>

<!-- rule: proj-prelude-module -->

# proj-prelude-module

> Create prelude module for common imports

## Why It Matters

A `prelude` module collects the most commonly used types and traits for glob import. Users write `use my_crate::prelude::*` instead of many individual imports. This follows the pattern established by `std::prelude`.

## Bad

```rust
// Users must import everything individually
use my_crate::Client;
use my_crate::Config;
use my_crate::Error;
use my_crate::Request;
use my_crate::Response;
use my_crate::traits::Handler;
use my_crate::traits::Middleware;
use my_crate::types::Method;
```

## Good

```rust
// src/lib.rs
pub mod prelude {
    pub use crate::{
        Client,
        Config,
        Error,
        Request,
        Response,
    };
    pub use crate::traits::{Handler, Middleware};
    pub use crate::types::Method;
}

// Users write:
use my_crate::prelude::*;
```

## What to Include

| Include | Don't Include |
|---------|---------------|
| Core types users always need | Rarely-used types |
| Common traits | Implementation details |
| Error types | Internal helpers |
| Extension traits | Feature-gated items (usually) |
| Type aliases | Everything |

## Example: Web Framework Prelude

```rust
pub mod prelude {
    // Core request/response
    pub use crate::{Request, Response, Body};
    
    // Error handling
    pub use crate::Error;
    
    // Common traits
    pub use crate::traits::{FromRequest, IntoResponse};
    
    // Routing
    pub use crate::Router;
    
    // HTTP types
    pub use crate::http::{Method, StatusCode};
}
```

## Example: Database Library Prelude

```rust
pub mod prelude {
    // Connection and pool
    pub use crate::{Connection, Pool};
    
    // Query building
    pub use crate::query::{Query, Select, Insert, Update, Delete};
    
    // Traits for custom types
    pub use crate::traits::{FromRow, ToSql};
    
    // Error type
    pub use crate::Error;
}
```

## Pattern: Tiered Preludes

```rust
// Minimal prelude
pub mod prelude {
    pub use crate::{Client, Config, Error};
}

// Full prelude for power users
pub mod full_prelude {
    pub use crate::prelude::*;
    pub use crate::advanced::*;
    pub use crate::extensions::*;
}
```

## Pattern: Feature-Gated Prelude Items

```rust
pub mod prelude {
    pub use crate::{Client, Error};
    
    #[cfg(feature = "async")]
    pub use crate::async_client::AsyncClient;
    
    #[cfg(feature = "serde")]
    pub use crate::serde::{Serialize, Deserialize};
}
```

## Guidelines

1. **Be conservative** - Only include truly common items
2. **Avoid conflicts** - Don't include names that might clash (e.g., `Error`)
3. **Document it** - List what's included in module docs
4. **Stay stable** - Removing items is breaking change

## Documenting the Prelude

```rust
//! Common imports for convenient glob importing.
//!
//! # Usage
//!
//! ```
//! use my_crate::prelude::*;
//! ```
//!
//! # Contents
//!
//! This prelude re-exports:
//! - [`Client`] - The main API client
//! - [`Config`] - Client configuration
//! - [`Error`] - Error type
pub mod prelude {
    // ...
}
```

## See Also

- [proj-pub-use-reexport](./proj.md#proj-pub-use-reexport) - Re-export patterns
- [api-extension-trait](./api.md#api-extension-trait) - Extension traits
- [doc-module-inner](./doc.md#doc-module-inner) - Module documentation

---

<a id="proj-pub-crate-internal"></a>

<!-- rule: proj-pub-crate-internal -->

# proj-pub-crate-internal

> Use pub(crate) for internal APIs

## Why It Matters

`pub(crate)` exposes items within the crate but hides them from external users. This creates clear boundaries between public API and internal implementation, preventing accidental breakage and reducing public API surface.

## Bad

```rust
// Everything public - users depend on internals
pub mod internal {
    pub struct InternalState {
        pub buffer: Vec<u8>,    // Implementation detail exposed
        pub dirty: bool,
    }
    
    pub fn process_internal(state: &mut InternalState) {
        // Users can call this, creating coupling
    }
}

pub struct Widget {
    pub state: internal::InternalState,  // Exposed!
}
```

## Good

```rust
// Internal module with crate visibility
pub(crate) mod internal {
    pub(crate) struct InternalState {
        pub(crate) buffer: Vec<u8>,
        pub(crate) dirty: bool,
    }
    
    pub(crate) fn process_internal(state: &mut InternalState) {
        // Only callable within crate
    }
}

pub struct Widget {
    state: internal::InternalState,  // Private field
}

impl Widget {
    pub fn new() -> Self {
        Self {
            state: internal::InternalState {
                buffer: Vec::new(),
                dirty: false,
            }
        }
    }
    
    pub fn do_something(&mut self) {
        internal::process_internal(&mut self.state);
    }
}
```

## Visibility Levels

| Visibility | Accessible From |
|------------|-----------------|
| `pub` | Everywhere |
| `pub(crate)` | Current crate only |
| `pub(super)` | Parent module only |
| `pub(in path)` | Specific module path |
| (private) | Current module only |

## Pattern: Internal Module

```rust
// src/lib.rs
mod internal;  // Private module
pub mod api;   // Public API

// src/internal.rs
pub(crate) struct Helper;
pub(crate) fn helper_function() -> Helper { Helper }

// src/api.rs
use crate::internal::{Helper, helper_function};

pub struct PublicType {
    helper: Helper,  // Uses internal type, but field is private
}
```

## Pattern: Test Visibility

```rust
pub struct Parser {
    // Private implementation
    state: ParserState,
}

// Expose for testing but not public API
#[cfg(test)]
pub(crate) fn debug_state(&self) -> &ParserState {
    &self.state
}

// Or use a dedicated test helper
#[doc(hidden)]
pub mod __test_helpers {
    pub use super::ParserState;
}
```

## Pattern: Feature Module Internals

```rust
// src/user/mod.rs
mod repository;  // Private
mod service;     // Private

pub use service::UserService;  // Only export the public API

// repository and service are pub(crate) internally
// so other modules in crate can use them if needed
```

## Benefits

| Approach | API Stability | Flexibility |
|----------|---------------|-------------|
| All `pub` | Any change breaks users | None |
| `pub(crate)` internals | Only `pub` items matter | Can refactor freely |
| Private | Maximum encapsulation | Limits crate flexibility |

## See Also

- [proj-pub-super-parent](./proj.md#proj-pub-super-parent) - Parent-only visibility
- [proj-pub-use-reexport](./proj.md#proj-pub-use-reexport) - Clean re-exports
- [api-non-exhaustive](./api.md#api-non-exhaustive) - Future-proof structs
- [api-no-glob-reexports](api.md#api-no-glob-reexports) - Re-export items individually

---

<a id="proj-pub-super-parent"></a>

<!-- rule: proj-pub-super-parent -->

# proj-pub-super-parent

> Use pub(super) for parent-only visibility

## Why It Matters

`pub(super)` exposes items only to the immediate parent module. This is useful for helper functions and types that submodules share but shouldn't be visible to the rest of the crate.

## Bad

```rust
// src/parser/mod.rs
pub mod lexer;
pub mod ast;

// src/parser/lexer.rs
pub fn internal_helper() {  // Visible to entire crate!
    // Helper only needed by lexer and ast
}

pub(crate) struct Token {  // Visible to entire crate
    // Only parser submodules need this
}
```

## Good

```rust
// src/parser/mod.rs
pub mod lexer;
pub mod ast;

// Shared types for parser submodules only
pub(super) enum TokenKind { Ident }
pub(super) struct Span { start: usize, end: usize }
pub(super) struct Ast;

pub(super) struct Token {
    pub(super) kind: TokenKind,
    pub(super) span: Span,
}

pub(super) fn shared_helper() -> Token {
    // Only visible in parser/*
    Token { kind: TokenKind::Ident, span: Span { start: 0, end: 0 } }
}

// src/parser/lexer.rs
use super::{shared_helper, Token};

pub fn lex(input: &str) -> Vec<Token> {
    let _ = input;
    vec![shared_helper()]
}

// src/parser/ast.rs
use super::{Ast, Token};

pub fn parse(tokens: Vec<Token>) -> Ast {
    let _ = tokens;
    Ast
}
```

## Visibility Hierarchy

```
src/
├── lib.rs           # crate root
├── parser/
│   ├── mod.rs       # pub(super) items visible here
│   ├── lexer.rs     # can use pub(super) from mod.rs
│   └── ast.rs       # can use pub(super) from mod.rs
└── codegen.rs       # CANNOT see pub(super) parser items
```

## Pattern: Layered Visibility

```rust
// src/database/mod.rs
mod connection;
mod query;
mod pool;

// Only this module's children can see
pub(super) struct RawConnection { /* ... */ }

// Entire crate can see
pub(crate) struct Pool { /* ... */ }

// Everyone can see
pub struct Database { /* ... */ }
```

## Pattern: Test Helpers

```rust
// src/parser/mod.rs
mod lexer;
mod ast;

#[cfg(test)]
mod tests {
    use super::*;
    
    // Test helper visible only to parser module's tests
    pub(super) fn make_test_token() -> Token {
        Token { kind: TokenKind::Test, span: Span::dummy() }
    }
}

// src/parser/lexer.rs
#[cfg(test)]
mod tests {
    use super::super::tests::make_test_token;
    // ...
}
```

## Comparison

| Visibility | Scope | Use Case |
|------------|-------|----------|
| `pub` | Everywhere | Public API |
| `pub(crate)` | Crate-wide | Internal shared utilities |
| `pub(super)` | Parent module | Submodule helpers |
| `pub(in path)` | Specific path | Precise control |
| (private) | Current module | Implementation details |

## When to Use pub(super)

- Helper functions shared between sibling modules
- Types used by submodules but not the rest of crate
- Implementation details of a module group
- Test utilities for a module tree

## See Also

- [proj-pub-crate-internal](./proj.md#proj-pub-crate-internal) - Crate visibility
- [proj-pub-use-reexport](./proj.md#proj-pub-use-reexport) - Re-export patterns
- [proj-mod-by-feature](./proj.md#proj-mod-by-feature) - Feature organization

---

<a id="proj-pub-use-reexport"></a>

<!-- rule: proj-pub-use-reexport -->

# proj-pub-use-reexport

> Use pub use for clean public API

## Why It Matters

`pub use` re-exports items from submodules at the current module level. This creates a flat, ergonomic public API while keeping internal organization flexible. Users import from one place; you can reorganize internals without breaking their code.

## Bad

```rust
// lib.rs - Deep module paths exposed
pub mod error;
pub mod config;
pub mod client;
pub mod types;

// Users must write:
use my_crate::error::MyError;
use my_crate::config::Config;
use my_crate::client::http::HttpClient;
use my_crate::types::request::Request;
```

## Good

```rust
// lib.rs - Flat public API
mod error;
mod config;
mod client;
mod types;

pub use error::MyError;
pub use config::Config;
pub use client::http::HttpClient;
pub use types::request::Request;

// Users write:
use my_crate::{Config, HttpClient, MyError, Request};
```

## Pattern: Selective Re-export

```rust
// src/lib.rs
mod internal;

// Only re-export what users need
pub use internal::{
    PublicStruct,
    PublicTrait,
    public_function,
};

// Keep implementation details hidden
// internal::helper_function is NOT exported
```

## Pattern: Rename on Re-export

```rust
mod v1 {
    pub struct Client { /* old implementation */ }
}

mod v2 {
    pub struct Client { /* new implementation */ }
}

// Re-export with clear names
pub use v2::Client;
pub use v1::Client as LegacyClient;
```

## Pattern: Prelude Module

```rust
// src/lib.rs
pub mod prelude {
    pub use crate::{
        Config,
        Client,
        Error,
        Request,
        Response,
    };
}

// Users can glob import common items
use my_crate::prelude::*;
```

## Pattern: Feature-Gated Re-exports

```rust
// src/lib.rs
mod core;
mod serde_impl;
mod async_impl;

pub use core::*;

#[cfg(feature = "serde")]
pub use serde_impl::*;

#[cfg(feature = "async")]
pub use async_impl::*;
```

## Comparison: Module Structure vs Public API

```rust
// Internal structure (complex)
src/
├── transport/
│   ├── http/
│   │   └── client.rs    // HttpClient
│   └── grpc/
│       └── client.rs    // GrpcClient
├── auth/
│   └── token.rs         // Token
└── lib.rs

// Public API (flat)
pub use transport::http::client::HttpClient;
pub use transport::grpc::client::GrpcClient;
pub use auth::token::Token;

// Users see:
my_crate::HttpClient
my_crate::GrpcClient
my_crate::Token
```

## Re-export External Types

```rust
// Re-export dependencies users will need
pub use bytes::Bytes;
pub use http::{Method, StatusCode};

// Now users don't need to depend on these crates directly
```

## Glob Re-exports

Use sparingly:

```rust
// OK for internal modules
pub use internal::*;

// Careful with external crates - pollutes namespace
pub use serde::*;  // Usually too broad
```

## See Also

- [proj-prelude-module](./proj.md#proj-prelude-module) - Prelude pattern
- [proj-pub-crate-internal](./proj.md#proj-pub-crate-internal) - Internal visibility
- [api-non-exhaustive](./api.md#api-non-exhaustive) - API stability
- [api-dont-leak-types](api.md#api-dont-leak-types) - Keep third-party types out of public APIs
- [api-no-glob-reexports](api.md#api-no-glob-reexports) - Re-export items individually

---

<a id="proj-workspace-deps"></a>

<!-- rule: proj-workspace-deps -->

# proj-workspace-deps

> Use workspace dependency inheritance for consistent versions across crates

## Why It Matters

Multi-crate workspaces often have dependency version drift—different crates using different versions of the same dependency. Workspace dependency inheritance (Rust 1.64+) lets you declare dependencies once in the workspace `Cargo.toml` and inherit them in member crates, ensuring consistency.

## Bad

```toml
# crate-a/Cargo.toml
[dependencies]
serde = "1.0.150"
tokio = "1.25"

# crate-b/Cargo.toml
[dependencies]
serde = "1.0.188"  # Different version!
tokio = "1.32"     # Different version!

# Version drift leads to:
# - Larger binaries (multiple versions)
# - Compilation time increase
# - Subtle behavior differences
```

## Good

```toml
# Root Cargo.toml
[workspace]
members = ["crate-a", "crate-b", "crates/core"]
resolver = "3"  # default for the 2024 edition; use "2" for 2021

[workspace.dependencies]
serde = { version = "1.0", features = ["derive"] }
tokio = { version = "1.32", features = ["rt-multi-thread"] }
thiserror = "2"
criterion = "0.8"                       # dev- and build-dependencies work too
my-core = { path = "crates/core", version = "0.1" }  # internal crates too

# crate-a/Cargo.toml
[dependencies]
serde.workspace = true
tokio = { workspace = true, features = ["net"] }  # workspace features plus local ones
my-core.workspace = true

[dev-dependencies]
criterion.workspace = true

# crate-b/Cargo.toml
[dependencies]
serde.workspace = true
thiserror.workspace = true
```

The same sharing works for package metadata with `[workspace.package]` (`version.workspace = true`, `edition.workspace = true`, `license.workspace = true`).

## Optional Dependencies

`optional` is not allowed in `[workspace.dependencies]`. Set it in the member:

```toml
# Root Cargo.toml
[workspace.dependencies]
serde = "1.0"

# crate-a/Cargo.toml
[dependencies]
serde = { workspace = true, optional = true }

[features]
serde = ["dep:serde"]
```

## Turning Off Inherited Default Features

Since Rust 1.99, a member on edition 2024 or later can override an inherited dependency's `default-features`:

```toml
# crate-a/Cargo.toml (edition = "2024")
[dependencies]
serde = { workspace = true, default-features = false }  # honored on edition 2024+
```

On earlier editions, `default-features = false` next to `workspace = true` is ignored with a warning.

## Finding Unused Entries

Cargo's `unused_workspace_dependencies` lint (warn by default since Rust 1.100) reports `[workspace.dependencies]` entries that no member uses. See [lint-cargo-lints](lint.md#lint-cargo-lints).

## See Also

- [proj-lib-main-split](./proj.md#proj-lib-main-split) - Workspace structure
- [api-serde-optional](./api.md#api-serde-optional) - Optional dependencies
- [lint-workspace-lints](./lint.md#lint-workspace-lints) - Workspace lints
- [lint-cargo-lints](./lint.md#lint-cargo-lints) - Find unused dependencies
- [proj-dependency-cooldown](./proj.md#proj-dependency-cooldown) - Delay brand-new versions
- [macro-pin-impl-crate](macro.md#macro-pin-impl-crate) - Pin companion proc-macro crates

---

<a id="proj-workspace-large"></a>

<!-- rule: proj-workspace-large -->

# proj-workspace-large

> Use workspaces for large projects

## Why It Matters

Cargo workspaces manage multiple related crates under one repository. They share a single `Cargo.lock`, build cache, and can be versioned together. For large projects, workspaces improve build times, enforce modularity, and simplify dependency management.

## Bad

```
# Separate repositories for each crate
my-app-core/
my-app-cli/
my-app-server/
my-app-common/

# Each has its own Cargo.lock
# Dependencies may drift
# Cross-crate development is painful
```

## Good

```
my-app/
├── Cargo.toml          # Workspace root
├── Cargo.lock          # Shared lock file
├── crates/
│   ├── core/
│   │   ├── Cargo.toml
│   │   └── src/
│   ├── cli/
│   │   ├── Cargo.toml
│   │   └── src/
│   ├── server/
│   │   ├── Cargo.toml
│   │   └── src/
│   └── common/
│       ├── Cargo.toml
│       └── src/
└── README.md
```

## Workspace Cargo.toml

```toml
# Root Cargo.toml
[workspace]
resolver = "3"  # default for the 2024 edition; use "2" for 2021
members = [
    "crates/core",
    "crates/cli",
    "crates/server",
    "crates/common",
]

# Shared dependencies - all crates use same versions
[workspace.dependencies]
tokio = { version = "1.0", features = ["full"] }
serde = { version = "1.0", features = ["derive"] }
tracing = "0.1"
anyhow = "1.0"

# Shared lints
[workspace.lints.rust]
unsafe_code = "forbid"

[workspace.lints.clippy]
all = "warn"
```

## Member Crate Cargo.toml

```toml
# crates/core/Cargo.toml
[package]
name = "my-app-core"
version = "0.1.0"
edition = "2021"

[dependencies]
# Inherit from workspace
tokio = { workspace = true }
serde = { workspace = true }

# Crate-specific dependencies
uuid = "1.0"

# Internal dependency
my-app-common = { path = "../common" }

[lints]
workspace = true  # Inherit workspace lints
```

## When to Use Workspaces

| Scenario | Recommendation |
|----------|----------------|
| Single binary/library | No workspace needed |
| Library + CLI | Maybe, depends on size |
| Multiple related crates | Yes |
| Shared internal libraries | Yes |
| Microservices mono-repo | Yes |
| Plugin architecture | Yes |

## Benefits

| Aspect | Single Crate | Workspace |
|--------|--------------|-----------|
| Build cache | Crate only | Shared across all |
| Dependency versions | Per-crate | Synchronized |
| Compile times | Full rebuild | Incremental |
| Modularity | Files/modules | Crate boundaries |
| Publishing | Single crate | Independent |

## Commands

```bash
# Build all crates
cargo build --workspace

# Build specific crate
cargo build -p my-app-core

# Test all crates
cargo test --workspace

# Run specific binary
cargo run -p my-app-cli

# Check all
cargo check --workspace
```

## Pattern: Virtual Workspace

Root Cargo.toml is workspace-only (no `[package]`):

```toml
[workspace]
members = ["crates/*"]

[workspace.dependencies]
# ...
```

## Pattern: Crate Interdependencies

```toml
# crates/server/Cargo.toml
[dependencies]
my-app-core = { path = "../core" }
my-app-common = { path = "../common" }
```

## See Also

- [proj-workspace-deps](./proj.md#proj-workspace-deps) - Workspace dependencies
- [proj-bin-dir](./proj.md#proj-bin-dir) - Multiple binaries
- [proj-lib-main-split](./proj.md#proj-lib-main-split) - Lib/main separation
