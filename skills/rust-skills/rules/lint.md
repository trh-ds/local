# `lint-` rules

Each section below is one rule; its id is the anchor (`#<rule-id>`).

---

<a id="lint-build-warnings"></a>

<!-- rule: lint-build-warnings -->

# lint-build-warnings

> Deny warnings in CI with `build.warnings` instead of `RUSTFLAGS=-Dwarnings`

## Why It Matters

`RUSTFLAGS="-D warnings"` changes the compiler flags for every crate, including dependencies, build scripts and proc macros. A new warning in a dependency, or a newer toolchain adding a lint, then breaks your build for reasons you cannot fix. It also invalidates caches shared with builds that use different flags. Cargo's `build.warnings` setting (stable since Rust 1.97) applies only to lint warnings from your own workspace packages.

## Bad

```bash
# Changes the flags for all crates and fails on warnings from anywhere
RUSTFLAGS="-D warnings" cargo build
cargo clippy -- -D warnings
```

## Good

```toml
# .cargo/config.toml
[build]
warnings = "deny"
```

```bash
# Or only in CI, with an environment variable
CARGO_BUILD_WARNINGS=deny cargo clippy --workspace --all-targets
CARGO_BUILD_WARNINGS=deny cargo doc --workspace --no-deps
```

The levels are `"warn"` (default), `"allow"` and `"deny"`. With `deny`, a crate that has lint warnings fails with `warnings are denied by build.warnings configuration`. Add `--keep-going` to see the warnings of all crates in one run.

## Notes

- Only warnings that are lints are affected. Other warnings, and warnings from dependencies, are left as they are.
- Do not put `warnings = "deny"` in a committed `.cargo/config.toml` that local developers also use if you want them to experiment freely. Prefer the environment variable in the CI workflow.
- For finer control, deny specific lints in `[workspace.lints]`. See [lint-workspace-lints](lint.md#lint-workspace-lints).

## See Also

- [lint-workspace-lints](lint.md#lint-workspace-lints) - lint levels in Cargo.toml
- [lint-clippy-groups](lint.md#lint-clippy-groups) - correctness lints and CI
- [lint-cargo-lints](lint.md#lint-cargo-lints) - Cargo's own lints

---

<a id="lint-cargo-lints"></a>

<!-- rule: lint-cargo-lints -->

# lint-cargo-lints

> Configure Cargo's own lints in `[lints.cargo]` and deny unused dependencies

## Why It Matters

Since Rust 1.100, Cargo emits some of its warnings as lints that you control in a `[lints.cargo]` table, the same way you control `[lints.rust]` and `[lints.clippy]`. The new `cargo::unused_dependencies` lint finds dependencies that are declared but never used, a check that previously needed an external tool such as `cargo-udeps` or `cargo-machete`. Unused dependencies slow builds and widen your supply-chain surface.

## Bad

```toml
[package]
name = "my-app"
version = "0.1.0"
edition = "2024"

[dependencies]
serde = "1"
itoa = "1"   # nothing in src/ uses this, and no one notices
```

## Good

```toml
[package]
name = "my-app"
version = "0.1.0"
edition = "2024"

[dependencies]
serde = "1"

[lints.cargo]
unused_dependencies = "deny"
```

Running `cargo check` now fails with:

```text
error: unused dependency `itoa`
  = note: `cargo::unused_dependencies` is set to `deny` in `[lints]`
help: consider removing the dependency on `itoa`
```

## Workspaces

```toml
# Root Cargo.toml
[workspace.lints.cargo]
unused_dependencies = "deny"
unused_workspace_dependencies = "warn"
unused_workspace_package_fields = "warn"

# member/Cargo.toml
[lints]
workspace = true
```

The key is the lint name without the `cargo::` prefix. Lints can also be grouped (`cargo::correctness`, `cargo::style`, `cargo::suspicious`, `cargo::pedantic`, `cargo::restriction`) and given a `priority`, like clippy groups.

## Useful Lints

| Lint | Default | What it reports |
|------|---------|-----------------|
| `unused_dependencies` | warn | Dependency declared but never used |
| `unused_workspace_dependencies` | warn | `[workspace.dependencies]` entry no member uses |
| `unused_workspace_package_fields` | warn | `[workspace.package]` field no member inherits |
| `missing_lints_inheritance` | warn | `[workspace.lints]` exists but a member has no `[lints]` |
| `blanket_hint_mostly_unused` | warn | `hint-mostly-unused` applied to every dependency |
| `non_kebab_case_bins` / `_features` / `_packages` | allow | Naming convention checks |

## Notes

- `unused_dependencies` only checks `[dependencies]` and `[build-dependencies]` of the selected packages. `[dev-dependencies]` are not checked, and `cargo check --bin foo` skips `[dependencies]` entirely, so run a plain `cargo check` (or `--workspace`) in CI.
- A dependency added only to activate a feature of a transitive dependency is reported as a false positive. Move it under `[target.'cfg(false)'.dependencies]`.
- These lints are separate from `clippy::cargo`, which checks manifest metadata. See [lint-cargo-metadata](lint.md#lint-cargo-metadata).

## See Also

- [lint-workspace-lints](lint.md#lint-workspace-lints) - share lint levels across a workspace
- [proj-workspace-deps](proj.md#proj-workspace-deps) - workspace dependency inheritance
- [lint-cargo-metadata](lint.md#lint-cargo-metadata) - clippy's manifest metadata lints
- [lint-build-warnings](lint.md#lint-build-warnings) - fail CI on warnings

---

<a id="lint-cargo-metadata"></a>

<!-- rule: lint-cargo-metadata -->

# lint-cargo-metadata

> Enable clippy::cargo for published crates

## Why It Matters

The `clippy::cargo` lint group checks Cargo.toml for issues that affect publishing and dependency management. For crates intended for crates.io, these checks help ensure a professional, well-configured package.

## Configuration

```toml
# Cargo.toml
[lints.clippy]
cargo = "warn"
```

Or in code:

```rust
#![warn(clippy::cargo)]
```

## What It Catches

### Missing Metadata

```toml
# WARN: missing package.description
# WARN: missing package.license or package.license-file
# WARN: missing package.repository
[package]
name = "my-crate"
version = "0.1.0"
```

### Dependency Issues

```toml
# WARN: feature used but not defined
# WARN: dependency version not specified
[dependencies]
serde = "*"  # Bad: any version
tokio = { git = "..." }  # WARN for published crates
```

### Feature Issues

```toml
# WARN: negative_feature_names
[features]
no-std = []  # Should be: std = [] (opt-out vs opt-in)

# WARN: redundant_feature_names
[features]
default = ["feature-a"]
feature-a = []  # Feature name matches crate name
```

## Notable Lints

| Lint | Issue |
|------|-------|
| `cargo_common_metadata` | Missing description/license/repository |
| `multiple_crate_versions` | Same crate at different versions |
| `negative_feature_names` | Features like `no-std` instead of `std` |
| `redundant_feature_names` | Feature same as crate name |
| `wildcard_dependencies` | Using `*` for version |

## Complete Cargo.toml

```toml
[package]
name = "my-crate"
version = "0.1.0"
edition = "2021"
rust-version = "1.70"

# Required for cargo lint satisfaction
description = "A short description of what this crate does"
license = "MIT OR Apache-2.0"
repository = "https://github.com/user/my-crate"

# Recommended
documentation = "https://docs.rs/my-crate"
readme = "README.md"
keywords = ["keyword1", "keyword2"]
categories = ["category-slug"]

[dependencies]
# Specific versions, not wildcards
serde = "1.0"
tokio = { version = "1.0", features = ["full"] }

[features]
default = ["std"]
std = []  # Opt-out, not no-std opt-in

[lints.clippy]
cargo = "warn"
```

## Multiple Crate Versions

```
# WARN: multiple versions of `syn` in dependency tree
# syn v1.0.109
# syn v2.0.48
```

Fix by updating dependencies or using `[patch]`:

```toml
[patch.crates-io]
old-dep = { git = "...", branch = "syn-2" }
```

## When to Disable

For internal/unpublished crates:

```toml
[lints.clippy]
cargo = "allow"  # Not publishing, metadata not needed
```

Or selectively:

```toml
[lints.clippy]
cargo = "warn"
multiple_crate_versions = "allow"  # Acceptable in this project
```

## See Also

- [doc-cargo-metadata](./doc.md#doc-cargo-metadata) - Cargo.toml metadata
- [proj-workspace-deps](./proj.md#proj-workspace-deps) - Workspace dependencies
- [lint-clippy-groups](./lint.md#lint-clippy-groups) - Correctness lints

---

<a id="lint-cfg-check"></a>

<!-- rule: lint-cfg-check -->

# lint-cfg-check

> Enable `unexpected_cfgs` and declare known cfgs to catch feature-gate typos

## Why It Matters

A typo in a cfg expression — `#[cfg(feature = "serde_")]` instead of `"serde"`, or `#[cfg(tokio_unstable)]` with no declaration — compiles silently and produces dead code or an always-disabled feature. The `unexpected_cfgs` lint (stabilized in Rust 1.80) flags any cfg name or value not known to the compiler. Cargo automatically teaches the compiler about your declared feature names; for custom cfgs (well-known ones like `tokio_unstable`, or your own) you must declare them via `check-cfg` in the `[lints.rust]` table. This catches bugs at compile time that would otherwise be invisible.

## Bad

```rust
// Typo: "serde_" will never match the "serde" feature.
// Compiles with no warning — the block is silently dead.
#[cfg(feature = "serde_")]
impl serde::Serialize for MyType {}

// Custom cfg used without declaration — also silently ignored.
#[cfg(tokio_unstable)]
pub fn experimental() {}
```

## Good

```toml
# Cargo.toml — declare custom cfgs in the lints table
[lints.rust]
unexpected_cfgs = { level = "warn", check-cfg = [
    'cfg(tokio_unstable)',
    'cfg(coverage_nightly)',
] }
```

```rust
// Now "serde_" typo → compiler warning: unexpected `cfg` condition value
// and tokio_unstable is a known cfg, so it compiles cleanly.
#[cfg(feature = "serde")]      // correct
impl serde::Serialize for MyType {}

#[cfg(tokio_unstable)]         // declared above — no warning
pub fn experimental() {}
```

## Workspace Projects

Configure the lint once at the workspace level and inherit it in member crates:

```toml
# Cargo.toml (workspace root)
[workspace.lints.rust]
unexpected_cfgs = { level = "warn", check-cfg = [
    'cfg(tokio_unstable)',
] }

# member/Cargo.toml
[lints]
workspace = true
```

## `cfg_select!`

`cfg_select!` (stable since Rust 1.95) replaces most uses of the `cfg-if` crate. It is also checked against `unexpected_cfgs`, and the `unreachable_cfg_select_predicates` lint (part of `unused`) flags arms that can never be selected.

```rust
cfg_select! {
    unix => {
        fn platform() -> &'static str { "unix" }
    }
    windows => {
        fn platform() -> &'static str { "windows" }
    }
    _ => {
        fn platform() -> &'static str { "other" }
    }
}
```

## Notes

- Feature names (`feature = "serde"`, `feature = "std"`) are registered automatically by Cargo — you do not need to list them in `check-cfg`.
- Values in `check-cfg` entries must be quoted cfg expressions: `'cfg(name)'` or `'cfg(name, values("v1", "v2"))'`.
- The lint fires at `warn` level; promote to `deny` in CI if you want hard failures.

## See Also

- [lint-workspace-lints](lint.md#lint-workspace-lints) - configure lints at workspace level
- [proj-feature-additive](proj.md#proj-feature-additive) - design features to be strictly additive
- [lint-clippy-groups](lint.md#lint-clippy-groups) - enable suspicious lint group
- [test-utils-feature-gated](test.md#test-utils-feature-gated) - Gate test utilities behind a feature

---

<a id="lint-clippy-groups"></a>

<!-- rule: lint-clippy-groups -->

# lint-clippy-groups

> Keep clippy's default groups on — `correctness` at deny; `suspicious`, `style`, `complexity`, and `perf` at warn — set them once in `[lints.clippy]`, and fail CI on their warnings

## Why It Matters

Clippy turns on five lint groups by default, and each catches a different class of problem. `correctness` flags code that is outright wrong. `suspicious` flags code that is very likely a bug. `style` flags code that isn't idiomatic, `complexity` flags code that could be simpler, and `perf` flags code that does needless work. All five are on by default, but warnings scroll past unless CI treats them as failures. Blanket `#![allow(clippy::all)]` attributes switch off the bug-finding groups along with the style ones. Writing the levels once in `Cargo.toml` makes them visible, applies them to every target, and keeps one place to change them.

## Bad

```rust
// lib.rs: blanket allows hide real bugs along with the noise
#![allow(clippy::all)]
#![allow(clippy::correctness)]

// CI: `cargo build` only, so clippy never runs
```

## Good

```toml
# Cargo.toml (or [workspace.lints.clippy] plus `[lints] workspace = true`)
[lints.clippy]
correctness = { level = "deny", priority = -1 }
suspicious  = { level = "warn", priority = -1 }
style       = { level = "warn", priority = -1 }
complexity  = { level = "warn", priority = -1 }
perf        = { level = "warn", priority = -1 }
```

```bash
# CI: run clippy on every target and fail on any warning from this workspace
CARGO_BUILD_WARNINGS=deny cargo clippy --all-targets --all-features
```

`priority = -1` lets individual lint entries in the same table override their group. Without it, clippy reports `lint_groups_priority`. Override a single lint for one item with `#[expect(clippy::lint, reason = "...")]`, not a blanket allow.

## What Each Group Catches

Group membership as of clippy 1.100; run `cargo clippy -- -W help` to list the current members.

| Group | Default | Catches | Examples |
|---|---|---|---|
| `correctness` | deny | Code that is wrong or does nothing | `eq_op` (`x == x`), `never_loop`, `iter_next_loop`, `absurd_extreme_comparisons`, `almost_swapped`, `suspicious_splitn`, `modulo_one` |
| `suspicious` | warn | Code that is very likely a bug | `await_holding_lock`, `suspicious_arithmetic_impl`, `suspicious_map`, `mutable_key_type`, `redundant_locals` |
| `style` | warn | Non-idiomatic code | `len_zero`, `needless_return`, `question_mark`, `single_match`, `ptr_arg`, `new_without_default`, `iter_nth` |
| `complexity` | warn | Code that could be simpler | `bind_instead_of_map`, `bool_comparison`, `clone_on_copy`, `filter_next`, `manual_flatten`, `needless_lifetimes`, `too_many_arguments` |
| `perf` | warn | Needless work or allocation | `manual_retain`, `iter_overeager_cloned`, `large_enum_variant`, `useless_vec`, `slow_vector_initialization`, `expect_fun_call` |

Before and after for a few of them:

```rust
// style::len_zero, style::question_mark, style::needless_return
fn first_even_before(v: &[i32]) -> Option<i32> {
    if v.len() == 0 {
        return None;
    }
    let first = match v.iter().find(|x| *x % 2 == 0) {
        Some(x) => x,
        None => return None,
    };
    return Some(*first);
}

fn first_even(v: &[i32]) -> Option<i32> {
    v.iter().copied().find(|x| x % 2 == 0)
}

// complexity::bind_instead_of_map, complexity::filter_next
fn bump(x: Option<i32>) -> Option<i32> {
    x.map(|n| n + 1) // not: x.and_then(|n| Some(n + 1))
}

fn first_long<'a>(words: &[&'a str]) -> Option<&'a str> {
    words.iter().copied().find(|w| w.len() > 3) // not: .filter(..).next()
}

// perf::manual_retain
fn keep_positive(mut v: Vec<i32>) -> Vec<i32> {
    v.retain(|x| *x > 0); // not: v.into_iter().filter(|x| *x > 0).collect()
    v
}
```

The groups that stay off by default (`pedantic`, `nursery`, `restriction`, `cargo`) are opinionated or noisy. Opt into individual lints from them instead of whole groups.

## See Also

- [lint-workspace-lints](lint.md#lint-workspace-lints) - Configure lints once at the workspace level
- [lint-build-warnings](lint.md#lint-build-warnings) - Deny warnings in CI with `build.warnings`
- [lint-expect-over-allow](lint.md#lint-expect-over-allow) - Override a lint for one item with `#[expect]`
- [lint-pedantic-selective](lint.md#lint-pedantic-selective) - Pick pedantic lints one by one
- [lint-clippy-nursery-selected](lint.md#lint-clippy-nursery-selected) - Pick nursery lints one by one
- [lint-cargo-metadata](lint.md#lint-cargo-metadata) - The `clippy::cargo` group for published crates

---

<a id="lint-clippy-nursery-selected"></a>

<!-- rule: lint-clippy-nursery-selected -->

# lint-clippy-nursery-selected

> Enable high-value `clippy::nursery` lints selectively, not the whole group

## Why It Matters

The `clippy::nursery` group contains lints that are correct and useful but still being refined — their suggestions may be noisy or have edge cases that haven't been polished yet. Enabling the entire group (`#![warn(clippy::nursery)]`) floods you with false positives and creates churn as nursery lints graduate or change. Cherry-picking individual lints gives you the signal without the noise. Several nursery lints are especially valuable: `significant_drop_tightening` catches lock guards held longer than necessary (use `clippy::await_holding_lock` for guards held across `.await`), `redundant_clone` flags clones that could be moves, and `use_self` keeps type names DRY inside impl blocks.

## Bad

```toml
# Cargo.toml — enables every nursery lint, including noisy ones
[lints.clippy]
nursery = "warn"
```

## Good

```toml
# Cargo.toml — selectively enable high-value nursery lints
[lints.clippy]
# Catches lock/guard held longer than necessary
significant_drop_tightening = "warn"
# Flags .clone() calls that could be avoided by moving
redundant_clone = "warn"
# Replace TypeName with Self inside impl blocks
use_self = "warn"
# Branches of an if/match that start or end with the same code
branches_sharing_code = "warn"
# Avoid eagerly evaluating function calls in unwrap_or / or / map_or
or_fun_call = "warn"
```

```rust
// significant_drop_tightening example — lint fires here:
fn process(state: &Mutex<Vec<u32>>) -> usize {
    let guard = state.lock().unwrap();
    let len = guard.len();
    drop(guard);          // lint suggests dropping earlier, before the return
    expensive_work();
    len
}

// use_self example — lint fires here:
impl MyStruct {
    fn new() -> MyStruct {   // should be -> Self
        MyStruct { value: 0 }
    }
}

// Correct:
impl MyStruct {
    fn new() -> Self {
        Self { value: 0 }
    }
}
```

## Suggested Starter Set

| Lint | What it catches |
|------|----------------|
| `significant_drop_tightening` | Guards/locks held longer than needed |
| `redundant_clone` | `.clone()` where a move suffices |
| `use_self` | Type name repeated inside `impl` block |
| `branches_sharing_code` | Identical code at the start or end of every branch |
| `or_fun_call` | `unwrap_or(expensive())` → `unwrap_or_else(expensive)` |

Start with this set. Add more only after reviewing what they flag in your codebase.

## See Also

- [lint-pedantic-selective](lint.md#lint-pedantic-selective) - same strategy for clippy::pedantic
- [lint-clippy-groups](lint.md#lint-clippy-groups) - enable the performance lint group
- [async-no-lock-await](async.md#async-no-lock-await) - don't hold locks across `.await`

---

<a id="lint-expect-over-allow"></a>

<!-- rule: lint-expect-over-allow -->

# lint-expect-over-allow

> Use `#[expect(lint, reason = "...")]` instead of `#[allow]` when overriding a lint for one item

## Why It Matters

An `#[allow]` stays in the code forever, even after the code it excused is fixed or deleted. `#[expect]` (stable since Rust 1.81) does the same job, but warns when the lint no longer fires, so stale overrides get removed. The `reason` string tells a reviewer why the exception exists. Keep `#[allow]` for generated code and macro output, where the lint may fire in some expansions and not in others.

## Bad

```rust
// Never revisited, even if the function starts using I/O
#[allow(clippy::unused_async)]
pub async fn ping_server() {}

#[allow(dead_code)]
fn helper() {}
```

## Good

```rust
#[expect(clippy::unused_async, reason = "signature is fixed; I/O arrives later")]
pub async fn ping_server() {}

#[expect(dead_code, reason = "used by the upcoming importer")]
fn helper() {}
```

## Notes

- If an `#[expect]` stops matching, the compiler reports `unfulfilled_lint_expectations`. Delete the attribute.
- Project-wide lint levels belong in `[lints]` in `Cargo.toml`, not in scattered attributes. See [lint-workspace-lints](lint.md#lint-workspace-lints).

## See Also

- [lint-workspace-lints](lint.md#lint-workspace-lints) - Configure lints in one place
- [lint-clippy-groups](lint.md#lint-clippy-groups) - Enable clippy style lints
- [lint-pedantic-selective](lint.md#lint-pedantic-selective) - Choose pedantic lints deliberately
- Source: Microsoft Pragmatic Rust Guidelines, M-LINT-OVERRIDE-EXPECT

---

<a id="lint-missing-docs"></a>

<!-- rule: lint-missing-docs -->

# lint-missing-docs

> Warn on missing documentation for public items

## Why It Matters

The `missing_docs` lint ensures all public API items are documented. For libraries, documentation IS the user interface. Missing docs mean users can't understand your API without reading source code.

## Configuration

```rust
// In lib.rs
#![warn(missing_docs)]
```

Or in `Cargo.toml`:

```toml
[lints.rust]
missing_docs = "warn"
```

For strict enforcement:

```rust
#![deny(missing_docs)]
```

## What It Catches

```rust
#![warn(missing_docs)]

pub struct User {  // WARN: missing documentation for a struct
    pub name: String,  // WARN: missing documentation for a field
    pub age: u32,      // WARN: missing documentation for a field
}

pub fn process() { }  // WARN: missing documentation for a function

pub trait Handler {  // WARN: missing documentation for a trait
    fn handle(&self);  // WARN: missing documentation for a method
}
```

## Good

```rust
#![warn(missing_docs)]

//! User management module.

/// Represents a registered user in the system.
pub struct User {
    /// The user's display name.
    pub name: String,
    /// The user's age in years.
    pub age: u32,
}

/// Processes pending user requests.
///
/// # Examples
///
/// ```
/// process();
/// ```
pub fn process() { }

/// Handler trait for request processing.
pub trait Handler {
    /// Handle an incoming request.
    fn handle(&self);
}
```

## Private Items

`missing_docs` only applies to `pub` items. Private items don't trigger warnings:

```rust
#![warn(missing_docs)]

struct Internal { }  // No warning - private

pub struct Public { }  // WARN - public, needs docs
```

## Allow for Specific Items

```rust
#![warn(missing_docs)]

/// Documented module.
pub mod api {
    /// Documented struct.
    pub struct Config { }
    
    #[allow(missing_docs)]
    pub mod internal {
        // Internal API, docs not required
        pub struct Helper { }
    }
}
```

## Gradual Adoption

For existing codebases, start with `warn` and fix incrementally:

```rust
// Phase 1: Warn, fix critical items
#![warn(missing_docs)]

// Phase 2: After cleanup, deny
#![deny(missing_docs)]
```

## Combining with doc Attributes

```rust
#![warn(missing_docs)]
#![warn(rustdoc::broken_intra_doc_links)]
#![warn(rustdoc::private_intra_doc_links)]
```

## Workspace Configuration

```toml
# In workspace Cargo.toml
[workspace.lints.rust]
missing_docs = "warn"

# Member crates inherit
[lints]
workspace = true
```

## What to Document

| Item | Doc Focus |
|------|-----------|
| Structs | Purpose, usage example |
| Struct fields | What it represents |
| Enums | When to use each variant |
| Functions | What it does, params, return |
| Traits | Contract and expectations |
| Modules | What the module provides |

## See Also

- [doc-all-public](./doc.md#doc-all-public) - Documentation patterns
- [lint-unsafe-doc](./lint.md#lint-unsafe-doc) - Unsafe documentation
- [doc-examples-section](./doc.md#doc-examples-section) - Adding examples

---

<a id="lint-pedantic-selective"></a>

<!-- rule: lint-pedantic-selective -->

# lint-pedantic-selective

> Enable clippy::pedantic selectively

## Why It Matters

The `clippy::pedantic` group contains opinionated lints that aren't universally applicable. Enabling it wholesale produces noise; selectively enabling useful pedantic lints improves code quality without false positives.

## Bad

```rust
// Too noisy - will fight you constantly
#![warn(clippy::pedantic)]
```

## Good

```toml
# Cargo.toml - cherry-pick useful pedantic lints
[lints.clippy]
# Enable pedantic as baseline
pedantic = "warn"

# Disable noisy ones
missing_errors_doc = "allow"      # Document errors separately
missing_panics_doc = "allow"      # Document panics separately
module_name_repetitions = "allow" # Allow Foo::FooError pattern
too_many_lines = "allow"          # Function length varies
must_use_candidate = "allow"      # Too many suggestions
```

## Recommended Pedantic Lints

| Lint | Why Enable |
|------|-----------|
| `doc_markdown` | Catch unmarked code in docs |
| `match_wildcard_for_single_variants` | Explicit variant matching |
| `semicolon_if_nothing_returned` | Consistent semicolons |
| `string_add_assign` | Use `+=` for string concatenation |
| `unnested_or_patterns` | Simplify match patterns |
| `unused_self` | Catch methods that should be functions |
| `used_underscore_binding` | Warn on using `_var` |
| `wildcard_imports` | Avoid glob imports |

## Often Disabled

| Lint | Why Disable |
|------|-------------|
| `missing_errors_doc` | Handle with `#[doc]` policy |
| `missing_panics_doc` | Handle with `#[doc]` policy |
| `module_name_repetitions` | Sometimes intentional |
| `must_use_candidate` | Too aggressive |
| `too_many_lines` | Arbitrary threshold |
| `struct_excessive_bools` | Valid for config structs |

## Full Configuration

```toml
# Cargo.toml
[lints.clippy]
# Start with pedantic
pedantic = "warn"

# Keep these
doc_markdown = "warn"
match_wildcard_for_single_variants = "warn"
semicolon_if_nothing_returned = "warn"
unused_self = "warn"
wildcard_imports = "warn"

# Disable these
missing_errors_doc = "allow"
missing_panics_doc = "allow"
module_name_repetitions = "allow"
must_use_candidate = "allow"
too_many_lines = "allow"
similar_names = "allow"
struct_excessive_bools = "allow"
```

## Alternative: Explicit Opt-in

```toml
# Only enable specific lints, not the group
[lints.clippy]
# From pedantic, only these:
doc_markdown = "warn"
semicolon_if_nothing_returned = "warn"
unused_self = "warn"
wildcard_imports = "warn"
```

## Module-Level Overrides

```rust
// Allow specific lint for a module
#![allow(clippy::module_name_repetitions)]

// Or for specific items
#[allow(clippy::too_many_arguments)]
fn complex_function(/* many args */) { }
```

## Team Consensus

Pedantic lints are style choices. Agree as a team:

1. Enable `pedantic` as baseline
2. Run `cargo clippy` on codebase
3. Discuss each warning category
4. Disable ones that don't fit your style
5. Document decisions in `clippy.toml`

## See Also

- [lint-clippy-groups](./lint.md#lint-clippy-groups) - Style warnings
- [lint-expect-over-allow](lint.md#lint-expect-over-allow) - Prefer #[expect] over #[allow]

---

<a id="lint-rustfmt-check"></a>

<!-- rule: lint-rustfmt-check -->

# lint-rustfmt-check

> Run cargo fmt --check in CI

## Why It Matters

Consistent formatting eliminates style debates and makes diffs cleaner. Running `cargo fmt --check` in CI ensures all code follows the same format. This catches formatting issues before merge, not after.

## CI Configuration

### GitHub Actions

```yaml
name: CI

on: [push, pull_request]

jobs:
  fmt:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: dtolnay/rust-toolchain@stable
        with:
          components: rustfmt
      - run: cargo fmt --all --check
```

### GitLab CI

```yaml
fmt:
  image: rust:latest
  script:
    - rustup component add rustfmt
    - cargo fmt --all --check
```

### Pre-commit Hook

```bash
#!/bin/sh
# .git/hooks/pre-commit
cargo fmt --all --check
```

## Configuration

Create `rustfmt.toml` for custom settings:

```toml
# rustfmt.toml (stable options only)
max_width = 100
use_small_heuristics = "Max"
reorder_imports = true
```

`cargo fmt` reads the edition from `Cargo.toml`, so you do not need an `edition` key in `rustfmt.toml`.

## Common Options

| Option | Default | Description |
|--------|---------|-------------|
| `max_width` | 100 | Maximum line width |
| `tab_spaces` | 4 | Spaces per indent |
| `use_small_heuristics` | "Default" | Layout heuristics |
| `reorder_imports` | true | Sort `use` items |

## Running Locally

```bash
# Check formatting (doesn't modify files)
cargo fmt --all --check

# Apply formatting
cargo fmt --all

# Format specific file
cargo fmt -- src/main.rs

# Check with verbose output
cargo fmt --all --check -- --verbose
```

## Workspace Formatting

```bash
# Format all workspace members
cargo fmt --all

# Format specific package
cargo fmt -p my-package
```

## Ignoring Files

In `rustfmt.toml`:

```toml
# Skip generated files
ignore = [
    "src/generated/*",
    "build.rs",
]
```

Or in code:

```rust
#[rustfmt::skip]
mod generated_code;

#[rustfmt::skip]
const MATRIX: [[i32; 4]; 4] = [
    [1, 0, 0, 0],
    [0, 1, 0, 0],
    [0, 0, 1, 0],
    [0, 0, 0, 1],
];
```

## Nightly Features

Some options require nightly:

```toml
# rustfmt.toml (nightly only)
unstable_features = true
imports_granularity = "Crate"
group_imports = "StdExternalCrate"
wrap_comments = true
format_code_in_doc_comments = true
```

```bash
# Use nightly rustfmt
cargo +nightly fmt
```

## IDE Integration

Most IDEs format on save. Configure to use project `rustfmt.toml`:

```json
// VS Code settings.json
{
  "rust-analyzer.rustfmt.extraArgs": ["--config-path", "./rustfmt.toml"]
}
```

## See Also

- [lint-clippy-groups](./lint.md#lint-clippy-groups) - Style lints
- [lint-pedantic-selective](./lint.md#lint-pedantic-selective) - Pedantic lints
- [name-funcs-snake](./name.md#name-funcs-snake) - Naming conventions

---

<a id="lint-unsafe-doc"></a>

<!-- rule: lint-unsafe-doc -->

# lint-unsafe-doc

> Require documentation for unsafe blocks

## Why It Matters

The `undocumented_unsafe_blocks` lint ensures every unsafe block has a `// SAFETY:` comment explaining why the operation is sound. Unsafe code is the source of most memory safety bugs—documenting invariants catches mistakes and helps reviewers.

## Configuration

```rust
#![warn(clippy::undocumented_unsafe_blocks)]
```

Or in `Cargo.toml`:

```toml
[lints.clippy]
undocumented_unsafe_blocks = "warn"
```

For strict enforcement:

```toml
[lints.clippy]
undocumented_unsafe_blocks = "deny"
```

## Bad

```rust
pub fn read_data(ptr: *const u8, len: usize) -> &[u8] {
    unsafe {
        std::slice::from_raw_parts(ptr, len)  // WARN: undocumented
    }
}

impl Buffer {
    pub fn get_unchecked(&self, index: usize) -> &u8 {
        unsafe { self.data.get_unchecked(index) }  // WARN
    }
}
```

## Good

```rust
/// # Safety
///
/// - `ptr` must be valid for reads of `len` bytes and properly aligned
/// - the memory must be initialized
/// - no mutable references to this memory may exist for `'a`
pub unsafe fn read_data<'a>(ptr: *const u8, len: usize) -> &'a [u8] {
    // SAFETY: the caller upholds the contract documented above.
    unsafe { std::slice::from_raw_parts(ptr, len) }
}

struct Buffer {
    data: Vec<u8>,
}

impl Buffer {
    /// # Safety
    ///
    /// `index` must be less than `self.data.len()`.
    pub unsafe fn get_unchecked(&self, index: usize) -> &u8 {
        debug_assert!(index < self.data.len(), "index out of bounds");
        // SAFETY: the caller guarantees `index` is in bounds.
        unsafe { self.data.get_unchecked(index) }
    }
}
```

## SAFETY Comment Format

```rust
// SAFETY: <explanation of why this is sound>
unsafe {
    // ...
}
```

The comment should explain:
1. **What invariants are upheld** - preconditions that make this safe
2. **Why the invariants hold** - how you know they're satisfied
3. **What could go wrong** - if invariants are violated

## Examples by Category

### Pointer Operations

```rust
// SAFETY: ptr was obtained from Box::into_raw, so it's valid
// and properly aligned. We're taking back ownership.
let boxed = unsafe { Box::from_raw(ptr) };
```

### Unchecked Operations

```rust
// SAFETY: We just checked that i < self.len() above.
// The bounds check cannot be elided by the optimizer
// because len() is not inlined.
unsafe { self.data.get_unchecked(i) }
```

### FFI Calls

```rust
// SAFETY: libc::getenv is safe to call with a null-terminated
// string. We ensure null termination with CString::new.
// The returned pointer is valid for the lifetime of the environment.
let value = unsafe { libc::getenv(key.as_ptr()) };
```

### Trait Implementations

```rust
// SAFETY: MyType contains no pointers or interior mutability,
// and all bit patterns are valid MyType values.
unsafe impl Send for MyType {}
unsafe impl Sync for MyType {}
```

## Related Lints

```toml
[lints.clippy]
undocumented_unsafe_blocks = "warn"
# Also consider:
multiple_unsafe_ops_per_block = "warn"  # restriction group: one unsafe operation per block
```

## See Also

- [doc-safety-section](./doc.md#doc-safety-section) - `# Safety` in docs
- [lint-clippy-groups](./lint.md#lint-clippy-groups) - Correctness lints
- [type-repr-transparent](./type.md#type-repr-transparent) - FFI safety

---

<a id="lint-workspace-lints"></a>

<!-- rule: lint-workspace-lints -->

# lint-workspace-lints

> Configure lints at workspace level for consistent enforcement

## Why It Matters

Without centralized lint configuration, each crate develops its own standards (or none). Workspace-level lints (Rust 1.74+) ensure consistent code quality across all crates. Denied lints catch issues in CI before they reach production.

## Bad

```toml
# crate-a/Cargo.toml - strict
[lints.clippy]
unwrap_used = "deny"

# crate-b/Cargo.toml - lenient
# No lint config

# crate-c/Cargo.toml - different
[lints.clippy]
unwrap_used = "warn"

# Inconsistent enforcement, some issues slip through
```

## Good

```toml
# Root Cargo.toml
[workspace.lints.rust]
unsafe_code = "deny"
missing_docs = "warn"

[workspace.lints.clippy]
# Correctness
unwrap_used = "deny"
expect_used = "warn"
panic = "deny"

# Style
needless_pass_by_value = "warn"
redundant_clone = "warn"

[workspace.lints.cargo]
unused_dependencies = "deny"

[workspace.lints.rustdoc]
broken_intra_doc_links = "deny"

# crate-a/Cargo.toml
[lints]
workspace = true

# crate-b/Cargo.toml
[lints]
workspace = true
```

## Recommended Lint Configuration

```toml
# Root Cargo.toml
[workspace.lints.rust]
# Safety
unsafe_code = "deny"
missing_debug_implementations = "warn"

# Quality
unused_results = "warn"
unused_qualifications = "warn"

[workspace.lints.clippy]
# === Correctness (deny) ===
correctness = { level = "deny", priority = -1 }

# === Suspicious (deny) ===
suspicious = { level = "deny", priority = -1 }

# === Style (warn) ===
style = { level = "warn", priority = -1 }

# === Complexity (warn) ===
complexity = { level = "warn", priority = -1 }

# === Perf (warn) ===
perf = { level = "warn", priority = -1 }

# === Pedantic (selective) ===
# Not all pedantic lints are useful
doc_markdown = "warn"
needless_pass_by_value = "warn"
redundant_closure_for_method_calls = "warn"
semicolon_if_nothing_returned = "warn"

# === Nursery (selective) ===
useless_let_if_seq = "warn"

# === Restriction (selective) ===
cognitive_complexity = "warn"
unwrap_used = "deny"
expect_used = "warn"
dbg_macro = "warn"
print_stdout = "warn"  # Use logging instead
todo = "warn"

[workspace.lints.cargo]
# Cargo's own lints (stable since Rust 1.100), see lint-cargo-lints
unused_dependencies = "warn"
unused_workspace_dependencies = "warn"

[workspace.lints.rustdoc]
broken_intra_doc_links = "deny"
private_intra_doc_links = "warn"
```

A `[workspace.lints]` table is not inherited automatically. Every member needs `[lints] workspace = true` (or an explicit empty `[lints]` table). The `cargo::missing_lints_inheritance` lint (warn by default since Rust 1.100) flags members that forget.

## Per-Crate Overrides

```toml
# crate-with-binary/Cargo.toml
[lints]
workspace = true

# Binary entry point can use unwrap
[lints.clippy]
unwrap_used = "allow"

# test-utils/Cargo.toml
[lints]
workspace = true

# Test utilities can print
[lints.clippy]
print_stdout = "allow"
```

## CI Integration

```yaml
# .github/workflows/ci.yml
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: dtolnay/rust-toolchain@stable
        with:
          components: clippy
      
      - name: Clippy
        run: cargo clippy --workspace --all-targets
        env:
          CARGO_BUILD_WARNINGS: deny

      - name: Rustdoc
        run: cargo doc --workspace --no-deps
        env:
          CARGO_BUILD_WARNINGS: deny
```

`build.warnings = "deny"` (stable since Rust 1.97) fails the build on lint warnings from your own packages only. Unlike `-D warnings` in `RUSTFLAGS`, it does not touch the compiler flags and it ignores warnings from dependencies. See [lint-build-warnings](lint.md#lint-build-warnings).

## Lint Categories

```toml
# Category-level configuration
[workspace.lints.clippy]
# All lints in category at once
correctness = { level = "deny", priority = -1 }
suspicious = { level = "deny", priority = -1 }
style = { level = "warn", priority = -1 }
complexity = { level = "warn", priority = -1 }
perf = { level = "warn", priority = -1 }
pedantic = { level = "warn", priority = -1 }

# Then override specific lints (higher priority)
missing_errors_doc = "allow"  # Override pedantic
```

## See Also

- [lint-clippy-groups](./lint.md#lint-clippy-groups) - Critical lints
- [proj-workspace-deps](./proj.md#proj-workspace-deps) - Workspace configuration
- [lint-cargo-lints](./lint.md#lint-cargo-lints) - `[lints.cargo]` table
- [lint-build-warnings](./lint.md#lint-build-warnings) - deny warnings in CI with `build.warnings`
- [err-no-unwrap-prod](./err.md#err-no-unwrap-prod) - unwrap lints
- [lint-expect-over-allow](lint.md#lint-expect-over-allow) - Prefer #[expect] over #[allow]
