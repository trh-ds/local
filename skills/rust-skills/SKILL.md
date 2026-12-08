---
name: rust-skills
description: >
  Rust rules for writing, reviewing, and refactoring Rust code. Use when
  editing .rs files or Cargo.toml, fixing borrow-checker, lifetime, or Send
  errors, designing a crate's public API, writing async or unsafe code, or
  tuning performance.
license: MIT
metadata:
  author: leonardomso
  version: "1.7.0"
  sources:
    - Rust API Guidelines
    - Rust Performance Book
    - Rust 2024 Edition Guide
    - The Rustonomicon
    - Microsoft Pragmatic Rust Guidelines (selected; see references/)
    - ripgrep, tokio, serde, polars, axum, cargo codebases
---

# Rust Skills

268 rules across 26 categories for idiomatic, safe, and fast Rust. Current for Rust 1.100 (2024 edition). This file is the index; each rule is a section of `rules/<prefix>.md` (the part of the id before the first `-`), anchored by its id.

## How to use

1. Find the task in the table below. It names the categories to scan. A task that spans several rows uses all of them.
2. In the index, read the summaries in those categories. Open the rule file for every rule that bears on the code in front of you.
3. Apply the rules. When two rules pull in different directions, the higher-impact category wins: CRITICAL > HIGH > MEDIUM > LOW.
4. When reviewing, report each finding with its rule id (for example `own-slice-over-vec`) and the fix.

Done when every rule you opened is either applied or skipped for a stated reason.

In this copy, the 268 per-rule files of upstream are merged into one file per category (e.g. `own-slice-over-vec` is in `rules/own.md`). Upstream: https://github.com/leonardomso/rust-skills

## Task → categories

| Task | Categories |
|------|-----------|
| New function | `own-`, `err-`, `name-`, `pat-` |
| New struct or public API | `api-`, `type-`, `trait-`, `conv-`, `doc-` |
| Error handling | `err-`, `api-`, `pat-` |
| Borrow-checker or lifetime errors | `own-`, `closure-` |
| Async code | `async-`, `own-` |
| Threads, locks, atomics | `conc-`, `own-`, `async-` |
| Unsafe code or FFI | `unsafe-`, `type-`, `test-` |
| Conversions and parsing | `conv-`, `api-` |
| Serialization (serde) | `serde-`, `type-`, `api-` |
| Numeric / arithmetic | `num-`, `type-` |
| Macros / code generation | `macro-` |
| Closures / callbacks | `closure-`, `type-` |
| Collections | `coll-`, `mem-`, `perf-` |
| Logging / observability | `obs-`, `err-` |
| Tests and benchmarks | `test-`, `perf-` |
| Memory use | `mem-`, `own-`, `perf-` |
| Performance tuning | `perf-`, `opt-`, `mem-` |
| Cargo.toml, workspace, CI setup | `proj-`, `lint-`, `opt-`, `perf-release-profile` |
| Code review | every category the code touches, then `anti-` |

## Index

### 1. Ownership & Borrowing (CRITICAL)

- [`own-borrow-over-clone`](rules/own.md#own-borrow-over-clone) - Borrow with `&T` and clone only to store, send across threads, or share via `Arc`
- [`own-slice-over-vec`](rules/own.md#own-slice-over-vec) - Take `&[T]`, `&str`, and `&Path` in parameters, not `&Vec<T>`, `&String`, or `&PathBuf`
- [`own-cow-conditional`](rules/own.md#own-cow-conditional) - Use `Cow<'a, T>` for conditional ownership
- [`own-arc-shared`](rules/own.md#own-arc-shared) - Use `Arc<T>` for thread-safe shared ownership
- [`own-rc-single-thread`](rules/own.md#own-rc-single-thread) - Use `Rc<T>` for shared ownership in single-threaded contexts
- [`own-refcell-interior`](rules/own.md#own-refcell-interior) - Use `RefCell<T>` for interior mutability in single-threaded code
- [`own-mutex-interior`](rules/own.md#own-mutex-interior) - Use `Mutex<T>` for interior mutability across threads
- [`own-rwlock-readers`](rules/own.md#own-rwlock-readers) - Use `RwLock<T>` when reads significantly outnumber writes
- [`own-copy-small`](rules/own.md#own-copy-small) - Implement `Copy` for small, simple types
- [`own-clone-explicit`](rules/own.md#own-clone-explicit) - Use explicit `Clone` for types where copying has meaningful cost
- [`own-move-large`](rules/own.md#own-move-large) - Move large types instead of copying; use `Box` if moves are expensive
- [`own-lifetime-elision`](rules/own.md#own-lifetime-elision) - Rely on lifetime elision rules; add explicit lifetimes only when required

### 2. Error Handling (CRITICAL)

- [`err-thiserror-lib`](rules/err.md#err-thiserror-lib) - Use `thiserror` for library error types
- [`err-anyhow-app`](rules/err.md#err-anyhow-app) - Use `anyhow` for application error handling
- [`err-result-over-panic`](rules/err.md#err-result-over-panic) - Return `Result<T, E>` for recoverable errors; panic only for bugs and unrecoverable state
- [`err-context-chain`](rules/err.md#err-context-chain) - Add context with `.context()` or `.with_context()`
- [`err-no-unwrap-prod`](rules/err.md#err-no-unwrap-prod) - Propagate errors with `?` or `expect` a documented invariant; keep `unwrap()` out of production paths
- [`err-expect-bugs-only`](rules/err.md#err-expect-bugs-only) - Reserve `expect()` for violated invariants that indicate bugs; return `Result` for user input, I/O, network, and database failures
- [`err-question-mark`](rules/err.md#err-question-mark) - Use `?` operator for clean propagation
- [`err-from-impl`](rules/err.md#err-from-impl) - Implement `From<E>` for error conversions to enable `?` operator
- [`err-source-chain`](rules/err.md#err-source-chain) - Preserve error chains with `#[source]` or `source()` method
- [`err-lowercase-msg`](rules/err.md#err-lowercase-msg) - Start error messages lowercase, no trailing punctuation
- [`err-custom-type`](rules/err.md#err-custom-type) - Define custom error types for domain-specific failures

### 3. Memory Optimization (CRITICAL)

- [`mem-with-capacity`](rules/mem.md#mem-with-capacity) - Use `with_capacity()` when size is known
- [`mem-smallvec`](rules/mem.md#mem-smallvec) - Use `SmallVec` for usually-small collections
- [`mem-arrayvec`](rules/mem.md#mem-arrayvec) - Use `ArrayVec<T, N>` for fixed-capacity collections that never heap-allocate
- [`mem-box-large-variant`](rules/mem.md#mem-box-large-variant) - Box large enum variants to reduce overall enum size
- [`mem-boxed-slice`](rules/mem.md#mem-boxed-slice) - Use `Box<[T]>` instead of `Vec<T>` for fixed-size heap data
- [`mem-thinvec`](rules/mem.md#mem-thinvec) - Use `ThinVec<T>` for nullable collections with minimal overhead
- [`mem-clone-from`](rules/mem.md#mem-clone-from) - Use `clone_from()` to reuse allocations when repeatedly cloning
- [`mem-reuse-collections`](rules/mem.md#mem-reuse-collections) - Clear and reuse collections instead of creating new ones in loops
- [`mem-avoid-format`](rules/mem.md#mem-avoid-format) - Use string literals or `&'static str` where the text is fixed; reserve `format!()` for text that varies
- [`mem-write-over-format`](rules/mem.md#mem-write-over-format) - Write into a reused buffer with `write!()` instead of calling `format!()` in loops and hot paths
- [`mem-arena-allocator`](rules/mem.md#mem-arena-allocator) - Use arena allocators for batch allocations
- [`mem-zero-copy`](rules/mem.md#mem-zero-copy) - Use zero-copy patterns with slices and `Bytes`
- [`mem-compact-string`](rules/mem.md#mem-compact-string) - Use compact string types for memory-constrained string storage
- [`mem-smaller-integers`](rules/mem.md#mem-smaller-integers) - Use appropriately-sized integers to reduce memory footprint
- [`mem-assert-type-size`](rules/mem.md#mem-assert-type-size) - Use static assertions to guard against accidental type size growth
- [`mem-take-replace`](rules/mem.md#mem-take-replace) - Use `mem::take` / `mem::replace` to move a value out of a `&mut` without cloning
- [`mem-drop-order`](rules/mem.md#mem-drop-order) - Know and control drop order: struct fields drop top-to-bottom, locals in reverse
- [`mem-allocator-api`](rules/mem.md#mem-allocator-api) - Use the stable `Allocator` trait with `Vec::new_in` and `Box::new_in` to control where a collection allocates
- [`mem-global-allocator`](rules/mem.md#mem-global-allocator) - For allocation-heavy applications, try a different global allocator and keep it only if benchmarks improve
- [`mem-shrink-to-fit`](rules/mem.md#mem-shrink-to-fit) - Call `shrink_to_fit()` on large, long-lived collections that were built by pushing

### 4. Unsafe Code (CRITICAL)

- [`unsafe-safety-comment`](rules/unsafe.md#unsafe-safety-comment) - Write a `// SAFETY:` comment above every `unsafe` block and a `# Safety` section in every `unsafe fn`.
- [`unsafe-minimize-scope`](rules/unsafe.md#unsafe-minimize-scope) - Keep `unsafe` blocks as small as possible — mark only the operation that requires unsafety, not the surrounding safe code.
- [`unsafe-miri-ci`](rules/unsafe.md#unsafe-miri-ci) - Run `cargo miri test` in CI for every crate that contains `unsafe` code.
- [`unsafe-maybeuninit`](rules/unsafe.md#unsafe-maybeuninit) - Use `MaybeUninit<T>` for uninitialized memory; never use `mem::uninitialized()` or `mem::zeroed()` for types with validity invariants.
- [`unsafe-extern-block`](rules/unsafe.md#unsafe-extern-block) - In Rust 2024, wrap `extern` blocks in `unsafe extern { }` and annotate each item as `safe` or `unsafe`.
- [`unsafe-send-sync-manual`](rules/unsafe.md#unsafe-send-sync-manual) - Document the invariants when manually implementing `Send` or `Sync`; prefer letting the compiler derive them automatically.
- [`unsafe-no-mangle-unsafe`](rules/unsafe.md#unsafe-no-mangle-unsafe) - In Rust 2024, write `#[unsafe(no_mangle)]`, `#[unsafe(export_name = "...")]`, and `#[unsafe(link_section = "...")]` — not the bare attribute forms.
- [`unsafe-sound-abstractions`](rules/unsafe.md#unsafe-sound-abstractions) - Keep every safe function sound: no input to it may cause undefined behavior. Mark functions `unsafe` only when the caller must uphold a UB-relevant invariant

### 5. API Design (HIGH)

- [`api-builder-pattern`](rules/api.md#api-builder-pattern) - Use Builder pattern for complex construction
- [`api-builder-must-use`](rules/api.md#api-builder-must-use) - Mark builder methods with `#[must_use]` to prevent silent drops
- [`api-newtype-safety`](rules/api.md#api-newtype-safety) - Use newtypes to prevent mixing semantically different values
- [`api-typestate`](rules/api.md#api-typestate) - Use typestate pattern to encode state machine invariants in the type system
- [`api-sealed-trait`](rules/api.md#api-sealed-trait) - Use sealed traits to prevent external implementations while allowing use
- [`api-extension-trait`](rules/api.md#api-extension-trait) - Use extension traits to add methods to external types
- [`api-parse-dont-validate`](rules/api.md#api-parse-dont-validate) - Parse into validated types at boundaries
- [`api-impl-into`](rules/api.md#api-impl-into) - Accept `impl Into<T>` for flexible APIs, implement `From<T>` for conversions
- [`api-impl-asref`](rules/api.md#api-impl-asref) - Use `AsRef<T>` when you only need to borrow the inner data
- [`api-must-use`](rules/api.md#api-must-use) - Mark types and functions with `#[must_use]` when ignoring results is likely a bug
- [`api-non-exhaustive`](rules/api.md#api-non-exhaustive) - Use `#[non_exhaustive]` on public enums and structs for forward compatibility
- [`api-from-not-into`](rules/api.md#api-from-not-into) - Implement `From<T>`, not `Into<U>` - From gives you Into for free
- [`api-default-impl`](rules/api.md#api-default-impl) - Implement `Default` for types with sensible default values
- [`api-common-traits`](rules/api.md#api-common-traits) - Implement standard traits (Debug, Clone, PartialEq, etc.) for public types
- [`api-serde-optional`](rules/api.md#api-serde-optional) - Make serde a feature flag, not a hard dependency for library crates
- [`api-impl-fromiterator`](rules/api.md#api-impl-fromiterator) - Implement `FromIterator` and `Extend` for collection types, and `IntoIterator` for all three reference forms
- [`api-operator-overload`](rules/api.md#api-operator-overload) - Overload operators only when the semantics are natural and unsurprising
- [`api-avoid-statics`](rules/api.md#api-avoid-statics) - Pass correctness-relevant state explicitly instead of keeping it in a library's `static` items
- [`api-dont-leak-types`](rules/api.md#api-dont-leak-types) - Prefer `std` types in public APIs; expose third-party types only when they give a clear benefit
- [`api-impl-rangebounds`](rules/api.md#api-impl-rangebounds) - Accept `impl RangeBounds<T>` for range parameters instead of separate bounds or a concrete `Range`
- [`api-no-glob-reexports`](rules/api.md#api-no-glob-reexports) - Re-export items one by one, not with `pub use module::*`
- [`api-sans-io`](rules/api.md#api-sans-io) - Take `impl Read`/`impl Write` (or their async counterparts) instead of files or paths for one-shot I/O
- [`api-types-send`](rules/api.md#api-types-send) - Make public types and the futures they produce `Send`, and assert it so it stays that way

### 6. Async/Await (HIGH)

- [`async-tokio-runtime`](rules/async.md#async-tokio-runtime) - Configure Tokio runtime appropriately for your workload
- [`async-no-lock-await`](rules/async.md#async-no-lock-await) - Release `Mutex`/`RwLock` guards before `.await`: take what you need, drop the lock, do the async work, then lock briefly to write back
- [`async-spawn-blocking`](rules/async.md#async-spawn-blocking) - Use `spawn_blocking` for CPU-intensive work
- [`async-tokio-fs`](rules/async.md#async-tokio-fs) - Use `tokio::fs` instead of `std::fs` in async code
- [`async-cancellation-token`](rules/async.md#async-cancellation-token) - Use `CancellationToken` for graceful shutdown and task cancellation
- [`async-join-parallel`](rules/async.md#async-join-parallel) - Use `join!` or `try_join!` for concurrent independent futures
- [`async-try-join`](rules/async.md#async-try-join) - Use `try_join!` for concurrent fallible operations with early return on error
- [`async-select-racing`](rules/async.md#async-select-racing) - Use `select!` to race futures and handle the first to complete
- [`async-bounded-channel`](rules/async.md#async-bounded-channel) - Use bounded channels to apply backpressure and prevent unbounded memory growth
- [`async-mpsc-queue`](rules/async.md#async-mpsc-queue) - Use `mpsc` channels for async message queues between tasks
- [`async-broadcast-pubsub`](rules/async.md#async-broadcast-pubsub) - Use `broadcast` channel for pub/sub where all subscribers receive all messages
- [`async-watch-latest`](rules/async.md#async-watch-latest) - Use `watch` channel for sharing the latest value with multiple observers
- [`async-oneshot-response`](rules/async.md#async-oneshot-response) - Use `oneshot` channel for request-response patterns
- [`async-joinset-structured`](rules/async.md#async-joinset-structured) - Use `JoinSet` for managing dynamic collections of spawned tasks
- [`async-clone-before-await`](rules/async.md#async-clone-before-await) - Clone the `Arc` handle, not its contents, before moving it into a spawned task; keep owned handles across `.await` and borrow after it
- [`async-fn-in-trait`](rules/async.md#async-fn-in-trait) - Use native `async fn` in traits (stable 1.75) instead of the `async_trait` macro
- [`async-async-fn-bounds`](rules/async.md#async-async-fn-bounds) - Use `AsyncFn`/`AsyncFnMut`/`AsyncFnOnce` bounds instead of `F: Fn() -> Fut, Fut: Future`
- [`async-cancel-safety`](rules/async.md#async-cancel-safety) - Ensure futures used in `tokio::select!` branches are cancellation-safe
- [`async-future-size`](rules/async.md#async-future-size) - Track the size of futures on hot paths and keep large values out of their state machines
- [`async-yield-points`](rules/async.md#async-yield-points) - Add `yield_now().await` points to long CPU-bound loops in async code so they do not starve other tasks

### 7. Concurrency (HIGH)

- [`conc-rayon-par-iter`](rules/conc.md#conc-rayon-par-iter) - Use rayon's `par_iter()` for CPU-bound data parallelism
- [`conc-scoped-threads`](rules/conc.md#conc-scoped-threads) - Use `std::thread::scope` to borrow stack data across threads
- [`conc-atomic-ordering`](rules/conc.md#conc-atomic-ordering) - Use the weakest correct memory `Ordering` for every atomic operation
- [`conc-thread-local`](rules/conc.md#conc-thread-local) - Prefer `thread_local!` with `Cell`/`RefCell` over `static mut`

### 8. Compiler Optimization (HIGH)

- [`opt-inline-small`](rules/opt.md#opt-inline-small) - Use `#[inline]` for small hot functions
- [`opt-inline-always-rare`](rules/opt.md#opt-inline-always-rare) - Use `#[inline(always)]` sparingly—only for critical hot paths proven by profiling
- [`opt-inline-never-cold`](rules/opt.md#opt-inline-never-cold) - Move error, panic, and fallback paths into `#[cold]` `#[inline(never)]` functions so hot code stays small
- [`opt-likely-hint`](rules/opt.md#opt-likely-hint) - Use code structure to hint at likely branches; use intrinsics on nightly
- [`opt-lto-release`](rules/opt.md#opt-lto-release) - Enable LTO in release builds
- [`opt-codegen-units`](rules/opt.md#opt-codegen-units) - Set `codegen-units = 1` for maximum optimization in release builds
- [`opt-pgo-profile`](rules/opt.md#opt-pgo-profile) - Use Profile-Guided Optimization (PGO) for maximum performance
- [`opt-target-cpu`](rules/opt.md#opt-target-cpu) - Use `target-cpu=native` for maximum performance on known deployment targets
- [`opt-bounds-check`](rules/opt.md#opt-bounds-check) - Use iterators and patterns that eliminate bounds checks in hot paths
- [`opt-simd-portable`](rules/opt.md#opt-simd-portable) - Use portable SIMD for vectorized operations across architectures
- [`opt-cache-friendly`](rules/opt.md#opt-cache-friendly) - Organize data for cache-efficient access patterns

### 9. Numeric & Arithmetic Safety (HIGH)

- [`num-overflow-explicit`](rules/num.md#num-overflow-explicit) - Handle integer overflow explicitly: `checked_`/`saturating_`/`wrapping_`/`overflowing_`
- [`num-cast-try-from`](rules/num.md#num-cast-try-from) - Convert numbers with `From` for widening and `TryFrom` for narrowing; keep `as` for casts you know are lossless or intentionally truncating
- [`num-float-compare`](rules/num.md#num-float-compare) - Compare floats with a tolerance and order them with `total_cmp`; `==` on computed floats is almost always wrong
- [`num-saturating-clamp`](rules/num.md#num-saturating-clamp) - Bound values with `clamp` and saturating arithmetic
- [`num-nonzero`](rules/num.md#num-nonzero) - Use `NonZero*` types to forbid zero and unlock the niche optimization

### 10. Type Safety (MEDIUM)

- [`type-newtype-ids`](rules/type.md#type-newtype-ids) - Wrap IDs in newtypes: `UserId(u64)`
- [`type-newtype-validated`](rules/type.md#type-newtype-validated) - Use newtypes to enforce validation at construction time
- [`type-enum-states`](rules/type.md#type-enum-states) - Use enums for mutually exclusive states
- [`type-option-nullable`](rules/type.md#type-option-nullable) - Use `Option<T>` for values that might not exist
- [`type-result-fallible`](rules/type.md#type-result-fallible) - Use `Result<T, E>` for operations that can fail
- [`type-phantom-marker`](rules/type.md#type-phantom-marker) - Use `PhantomData` to express type relationships without runtime cost
- [`type-never-diverge`](rules/type.md#type-never-diverge) - Use `!` (never type) for functions that never return
- [`type-generic-bounds`](rules/type.md#type-generic-bounds) - Add trait bounds only where needed, prefer where clauses for readability
- [`type-no-stringly`](rules/type.md#type-no-stringly) - Model fixed value sets as enums and semantic values as validated newtypes, and parse strings once at the boundary
- [`type-repr-transparent`](rules/type.md#type-repr-transparent) - Use `#[repr(transparent)]` for newtypes in FFI contexts
- [`type-deref-coercion`](rules/type.md#type-deref-coercion) - Implement `Deref`/`DerefMut` only for smart-pointer and transparent wrapper types
- [`type-display-vs-debug`](rules/type.md#type-display-vs-debug) - Use `Display` for user-facing output and `Debug` for diagnostics; never swap them
- [`type-numeric-fmt`](rules/type.md#type-numeric-fmt) - Implement `LowerHex`, `UpperHex`, `Octal`, and `Binary` for numeric newtypes

### 11. Trait & Generics Design (MEDIUM)

- [`trait-associated-type-vs-generic`](rules/trait.md#trait-associated-type-vs-generic) - Use an associated type when each impl has exactly one output type; use a generic parameter when a type can implement the trait for many input types
- [`trait-blanket-impl`](rules/trait.md#trait-blanket-impl) - Use a blanket impl `impl<T: Bound> Trait for T` to give behaviour to every type that satisfies a bound
- [`trait-coherence-newtype`](rules/trait.md#trait-coherence-newtype) - Respect the orphan rule; wrap a foreign type in a newtype to implement a foreign trait on it
- [`trait-default-methods`](rules/trait.md#trait-default-methods) - Define a trait in terms of a few required methods plus defaulted ones built on top of them
- [`trait-dyn-vs-generic`](rules/trait.md#trait-dyn-vs-generic) - Default to generics and `impl Trait`; use `dyn Trait` only for mixed types, runtime choice, or plug-ins
- [`trait-object-safety`](rules/trait.md#trait-object-safety) - Keep a trait dyn-compatible (object-safe) when you need `dyn Trait`

### 12. Conversions (MEDIUM)

- [`conv-tryfrom-fallible`](rules/conv.md#conv-tryfrom-fallible) - Implement `TryFrom` for fallible conversions instead of ad-hoc conversion functions
- [`conv-fromstr-parsing`](rules/conv.md#conv-fromstr-parsing) - Implement `FromStr` to enable `str::parse` for string-to-type conversions
- [`conv-asmut-mutable`](rules/conv.md#conv-asmut-mutable) - Accept `impl AsMut<T>` for flexible mutable borrowed inputs instead of concrete mutable references

### 13. Const & Compile-Time (MEDIUM)

- [`const-block`](rules/const.md#const-block) - Use inline `const { }` blocks for compile-time evaluation and assertions
- [`const-fn`](rules/const.md#const-fn) - Make functions `const fn` when they can run at compile time
- [`const-generics`](rules/const.md#const-generics) - Parameterize over values with const generics `<const N: usize>`
- [`const-vs-static`](rules/const.md#const-vs-static) - Use `const` for an inlined value and `static` for a single addressed instance

### 14. Serde (MEDIUM)

- [`serde-rename-all`](rules/serde.md#serde-rename-all) - Match the external naming convention with `#[serde(rename_all = ...)]`
- [`serde-default-compat`](rules/serde.md#serde-default-compat) - Use `#[serde(default)]` for optional and backward-compatible fields
- [`serde-skip-empty`](rules/serde.md#serde-skip-empty) - Omit empty fields with `skip_serializing_if`
- [`serde-flatten`](rules/serde.md#serde-flatten) - Inline nested structs or capture extra keys with `#[serde(flatten)]`
- [`serde-enum-representation`](rules/serde.md#serde-enum-representation) - Choose enum tagging deliberately: externally, internally, adjacently tagged, or untagged
- [`serde-deny-unknown-fields`](rules/serde.md#serde-deny-unknown-fields) - Reject unexpected keys with `#[serde(deny_unknown_fields)]`
- [`serde-custom-with`](rules/serde.md#serde-custom-with) - Customize a field's (de)serialization with `with` / `serialize_with` / `deserialize_with`
- [`serde-try-from-validate`](rules/serde.md#serde-try-from-validate) - Validate while deserializing with `#[serde(try_from = "Raw")]`

### 15. Pattern Matching (MEDIUM)

- [`pat-let-else`](rules/pat.md#pat-let-else) - Use `let ... else` for early-return pattern extraction
- [`pat-matches-macro`](rules/pat.md#pat-matches-macro) - Use `matches!()` for boolean pattern tests
- [`pat-if-let-chains`](rules/pat.md#pat-if-let-chains) - Use `if let` chains to combine pattern bindings and conditions
- [`pat-exhaustive-enum`](rules/pat.md#pat-exhaustive-enum) - Match owned enums exhaustively; avoid catch-all `_` that hides new variants
- [`pat-at-bindings`](rules/pat.md#pat-at-bindings) - Use `@` bindings to capture a value while matching it against a pattern

### 16. Macros (MEDIUM)

- [`macro-prefer-functions`](rules/macro.md#macro-prefer-functions) - Reach for a macro only when a function or generic cannot express it
- [`macro-rules-hygiene`](rules/macro.md#macro-rules-hygiene) - Rely on `macro_rules!` hygiene and use `$crate` for paths to your crate's items
- [`macro-fragment-specifiers`](rules/macro.md#macro-fragment-specifiers) - Capture with precise fragment specifiers, not raw `:tt`, where you can
- [`macro-export-crate-path`](rules/macro.md#macro-export-crate-path) - Export declarative macros with `#[macro_export]` and a clean import path
- [`macro-private-helpers`](rules/macro.md#macro-private-helpers) - Hide macro-generated helper items behind a `#[doc(hidden)] pub mod __private`
- [`macro-proc-two-crate`](rules/macro.md#macro-proc-two-crate) - Put procedural macros in a dedicated `proc-macro = true` crate and re-export from the facade
- [`macro-proc-syn-quote`](rules/macro.md#macro-proc-syn-quote) - Build procedural macros with `syn`, `quote`, and `proc-macro2`
- [`macro-proc-error-spans`](rules/macro.md#macro-proc-error-spans) - Report proc-macro errors as spanned compile errors, never by panicking
- [`macro-cfg-select`](rules/macro.md#macro-cfg-select) - Use `cfg_select!` (stable since Rust 1.95) to pick one compile-time branch instead of stacked `#[cfg]` or the `cfg-if` crate
- [`macro-pin-impl-crate`](rules/macro.md#macro-pin-impl-crate) - Pin a companion proc-macro crate to your crate's exact version with `=x.y.z`

### 17. Closures (MEDIUM)

- [`closure-fn-trait-bounds`](rules/closure.md#closure-fn-trait-bounds) - Require the least restrictive `Fn` trait a callback needs (`FnOnce` ⊇ `FnMut` ⊇ `Fn`)
- [`closure-impl-fn-return`](rules/closure.md#closure-impl-fn-return) - Return closures as `impl Fn`/`FnMut`/`FnOnce`, not `Box<dyn Fn>`
- [`closure-move-capture`](rules/closure.md#closure-move-capture) - Use `move` for closures that outlive the current scope; clone before `move` to keep the original
- [`closure-static-vs-dyn`](rules/closure.md#closure-static-vs-dyn) - Accept `impl Fn` (generic) for hot callbacks; use `&dyn Fn`/`Box<dyn Fn>` to cut code size or to store them
- [`closure-disjoint-capture`](rules/closure.md#closure-disjoint-capture) - Capture only what you use; lean on edition-2021 disjoint closure captures

### 18. Collections (MEDIUM)

- [`coll-binaryheap`](rules/coll.md#coll-binaryheap) - Use `BinaryHeap` for a priority queue or repeated max-extraction
- [`coll-map-choice`](rules/coll.md#coll-map-choice) - Pick the map by access pattern: `HashMap` (fast, unordered), `BTreeMap` (sorted / range queries), `IndexMap` (insertion order)
- [`coll-seq-choice`](rules/coll.md#coll-seq-choice) - Default to `Vec`; use `VecDeque` for queue/deque behaviour; avoid `LinkedList`
- [`coll-set-membership`](rules/coll.md#coll-set-membership) - Use `HashSet`/`BTreeSet` for membership tests and dedup, not linear `Vec::contains`

### 19. Naming Conventions (MEDIUM)

- [`name-types-camel`](rules/name.md#name-types-camel) - Use `UpperCamelCase` for types, traits, and enum names
- [`name-variants-camel`](rules/name.md#name-variants-camel) - Use `UpperCamelCase` for enum variants
- [`name-funcs-snake`](rules/name.md#name-funcs-snake) - Use `snake_case` for functions, methods, variables, and modules
- [`name-consts-screaming`](rules/name.md#name-consts-screaming) - Use `SCREAMING_SNAKE_CASE` for constants and statics
- [`name-lifetime-short`](rules/name.md#name-lifetime-short) - Use short, conventional lifetime names: `'a`, `'b`, `'de`, `'src`
- [`name-type-param-single`](rules/name.md#name-type-param-single) - Use single uppercase letters for type parameters: `T`, `E`, `K`, `V`
- [`name-as-free`](rules/name.md#name-as-free) - Use the `as_` prefix for free, borrowed-to-borrowed conversions
- [`name-to-expensive`](rules/name.md#name-to-expensive) - Use `to_` prefix for expensive conversions that allocate or compute
- [`name-into-ownership`](rules/name.md#name-into-ownership) - Use `into_` prefix for ownership-consuming conversions
- [`name-no-get-prefix`](rules/name.md#name-no-get-prefix) - Omit get_ prefix for simple getters
- [`name-is-has-bool`](rules/name.md#name-is-has-bool) - Use `is_`, `has_`, `can_`, `should_` prefixes for boolean-returning methods
- [`name-iter-method`](rules/name.md#name-iter-method) - Name iterator methods `iter()`, `iter_mut()`, and `into_iter()`, and implement `IntoIterator` for owned, `&`, and `&mut`
- [`name-iter-type-match`](rules/name.md#name-iter-type-match) - Name iterator types after their source method
- [`name-acronym-word`](rules/name.md#name-acronym-word) - Treat acronyms as words in identifiers: `HttpServer`, not `HTTPServer`
- [`name-crate-no-rs`](rules/name.md#name-crate-no-rs) - Name crates for what they do, without a `-rs` or `-rust` suffix
- [`name-weasel-words`](rules/name.md#name-weasel-words) - Name types for what they do; replace `Service`, `Manager`, `Factory`, and similar empty words with a specific noun

### 20. Testing (MEDIUM)

- [`test-cfg-test-module`](rules/test.md#test-cfg-test-module) - Put unit tests in `#[cfg(test)] mod tests { }` within each module
- [`test-use-super`](rules/test.md#test-use-super) - Use `use super::*;` in test modules to access parent module items
- [`test-integration-dir`](rules/test.md#test-integration-dir) - Put integration tests in the `tests/` directory
- [`test-descriptive-names`](rules/test.md#test-descriptive-names) - Use descriptive test names that explain what is being tested
- [`test-arrange-act-assert`](rules/test.md#test-arrange-act-assert) - Structure tests with clear Arrange, Act, Assert sections
- [`test-proptest-properties`](rules/test.md#test-proptest-properties) - Use proptest for property-based testing
- [`test-mockall-mocking`](rules/test.md#test-mockall-mocking) - Use mockall for trait mocking
- [`test-mock-traits`](rules/test.md#test-mock-traits) - Use traits for dependencies to enable mocking in tests
- [`test-fixture-raii`](rules/test.md#test-fixture-raii) - Use RAII pattern (Drop trait) for automatic test cleanup
- [`test-tokio-async`](rules/test.md#test-tokio-async) - Use `#[tokio::test]` for async tests
- [`test-should-panic`](rules/test.md#test-should-panic) - Use `#[should_panic]` to test that code panics as expected
- [`test-criterion-bench`](rules/test.md#test-criterion-bench) - Use `criterion` for benchmarking
- [`test-doctest-examples`](rules/test.md#test-doctest-examples) - Keep documentation examples as executable doctests
- [`test-loom-concurrency`](rules/test.md#test-loom-concurrency) - Use `loom` to exhaustively test lock-free and concurrent code
- [`test-snapshot-testing`](rules/test.md#test-snapshot-testing) - Use snapshot testing (insta) for complex or serialized output
- [`test-no-tautological`](rules/test.md#test-no-tautological) - Test properties and independently known values, not a restatement of the code under test
- [`test-utils-feature-gated`](rules/test.md#test-utils-feature-gated) - Put mocks, fake data, and safety-check overrides behind a `test-util` feature

### 21. Documentation (MEDIUM)

- [`doc-all-public`](rules/doc.md#doc-all-public) - Document all public items with `///` doc comments
- [`doc-module-inner`](rules/doc.md#doc-module-inner) - Use `//!` for module-level documentation
- [`doc-examples-section`](rules/doc.md#doc-examples-section) - Include `# Examples` with runnable code
- [`doc-errors-section`](rules/doc.md#doc-errors-section) - Give every fallible public function an `# Errors` section that lists each failure condition and links the error variants
- [`doc-panics-section`](rules/doc.md#doc-panics-section) - Include `# Panics` section for functions that can panic
- [`doc-safety-section`](rules/doc.md#doc-safety-section) - Include `# Safety` section for unsafe functions
- [`doc-question-mark`](rules/doc.md#doc-question-mark) - Use `?` in examples, not `.unwrap()`
- [`doc-hidden-setup`](rules/doc.md#doc-hidden-setup) - Use `# ` prefix to hide example setup code
- [`doc-intra-links`](rules/doc.md#doc-intra-links) - Link types, methods, and modules in doc comments with intra-doc links such as [`Type`] and [`Self::method`]
- [`doc-cargo-metadata`](rules/doc.md#doc-cargo-metadata) - Fill `Cargo.toml` metadata for published crates
- [`doc-crate-readme`](rules/doc.md#doc-crate-readme) - Unify the README and crate root docs with `#![doc = include_str!("../README.md")]`
- [`doc-alias-suggestions`](rules/doc.md#doc-alias-suggestions) - Add `#[doc(alias = "...")]` so users and rustc find an item under the name they expect
- [`doc-first-sentence`](rules/doc.md#doc-first-sentence) - Make the first sentence of a doc comment a short, one-line summary of about 15 words or fewer

### 22. Observability (MEDIUM)

- [`obs-tracing-over-log`](rules/obs.md#obs-tracing-over-log) - Use `tracing` for structured, span-aware diagnostics instead of `println!` or bare `log`
- [`obs-library-facade`](rules/obs.md#obs-library-facade) - Libraries emit through the tracing/log facade and never install a subscriber
- [`obs-structured-fields`](rules/obs.md#obs-structured-fields) - Record structured key-value fields, not values interpolated into the message string
- [`obs-instrument-spans`](rules/obs.md#obs-instrument-spans) - Use `#[tracing::instrument]` and spans to attach context to async tasks and requests
- [`obs-levels-filter`](rules/obs.md#obs-levels-filter) - Use log levels meaningfully and filter with `EnvFilter` / `RUST_LOG`
- [`obs-error-chain`](rules/obs.md#obs-error-chain) - Log errors with their full source chain, and log each error exactly once
- [`obs-no-sensitive-data`](rules/obs.md#obs-no-sensitive-data) - Redact or skip secrets and PII before they reach a log; never log them raw
- [`obs-log-overhead`](rules/obs.md#obs-log-overhead) - Keep telemetry on hot paths cheap: no allocation per event and no per-item events in inner loops

### 23. Performance Patterns (MEDIUM)

- [`perf-iter-over-index`](rules/perf.md#perf-iter-over-index) - Iterate with `iter()`, `iter_mut()`, `zip` and adapters instead of indexing in a `0..len` loop
- [`perf-iter-lazy`](rules/perf.md#perf-iter-lazy) - Keep iterators lazy, collect only when needed
- [`perf-collect-once`](rules/perf.md#perf-collect-once) - Chain iterator adapters and collect once at the end, or not at all
- [`perf-entry-api`](rules/perf.md#perf-entry-api) - Use entry API for map insert-or-update
- [`perf-drain-reuse`](rules/perf.md#perf-drain-reuse) - Use drain to reuse allocations
- [`perf-extend-batch`](rules/perf.md#perf-extend-batch) - Use extend for batch insertions
- [`perf-chain-avoid`](rules/perf.md#perf-chain-avoid) - Use a single iterator or an explicit loop in hot loops; `chain` adds a branch per item
- [`perf-collect-into`](rules/perf.md#perf-collect-into) - Use collect_into for reusing containers
- [`perf-black-box-bench`](rules/perf.md#perf-black-box-bench) - Use black_box in benchmarks
- [`perf-release-profile`](rules/perf.md#perf-release-profile) - Optimize release profile settings
- [`perf-profile-first`](rules/perf.md#perf-profile-first) - Profile under a realistic workload, then optimize only the measured hot spot
- [`perf-ahash`](rules/perf.md#perf-ahash) - Use a faster hasher (`ahash` / `FxHashMap`) when DoS resistance is not needed
- [`perf-io-buffering`](rules/perf.md#perf-io-buffering) - Wrap `Read`/`Write` in `BufReader`/`BufWriter` for many small operations

### 24. Project Structure (LOW)

- [`proj-lib-main-split`](rules/proj.md#proj-lib-main-split) - Keep `main.rs` minimal, logic in `lib.rs`
- [`proj-mod-by-feature`](rules/proj.md#proj-mod-by-feature) - Organize modules by feature, not type
- [`proj-flat-small`](rules/proj.md#proj-flat-small) - Keep small projects flat
- [`proj-mod-rs-dir`](rules/proj.md#proj-mod-rs-dir) - Use mod.rs for multi-file modules
- [`proj-pub-crate-internal`](rules/proj.md#proj-pub-crate-internal) - Use pub(crate) for internal APIs
- [`proj-pub-super-parent`](rules/proj.md#proj-pub-super-parent) - Use pub(super) for parent-only visibility
- [`proj-pub-use-reexport`](rules/proj.md#proj-pub-use-reexport) - Use pub use for clean public API
- [`proj-prelude-module`](rules/proj.md#proj-prelude-module) - Create prelude module for common imports
- [`proj-bin-dir`](rules/proj.md#proj-bin-dir) - Put multiple binaries in src/bin/
- [`proj-workspace-large`](rules/proj.md#proj-workspace-large) - Use workspaces for large projects
- [`proj-workspace-deps`](rules/proj.md#proj-workspace-deps) - Use workspace dependency inheritance for consistent versions across crates
- [`proj-feature-additive`](rules/proj.md#proj-feature-additive) - Design Cargo features to be strictly additive
- [`proj-msrv-declare`](rules/proj.md#proj-msrv-declare) - Declare `rust-version` (MSRV) in Cargo.toml and test it in CI
- [`proj-build-rs-minimal`](rules/proj.md#proj-build-rs-minimal) - Keep `build.rs` minimal, deterministic, and idempotent
- [`proj-dependency-cooldown`](rules/proj.md#proj-dependency-cooldown) - Set a minimum publish age so the resolver skips brand-new dependency versions

### 25. Clippy & Linting (LOW)

- [`lint-pedantic-selective`](rules/lint.md#lint-pedantic-selective) - Enable clippy::pedantic selectively
- [`lint-missing-docs`](rules/lint.md#lint-missing-docs) - Warn on missing documentation for public items
- [`lint-unsafe-doc`](rules/lint.md#lint-unsafe-doc) - Require documentation for unsafe blocks
- [`lint-cargo-metadata`](rules/lint.md#lint-cargo-metadata) - Enable clippy::cargo for published crates
- [`lint-rustfmt-check`](rules/lint.md#lint-rustfmt-check) - Run cargo fmt --check in CI
- [`lint-workspace-lints`](rules/lint.md#lint-workspace-lints) - Configure lints at workspace level for consistent enforcement
- [`lint-cfg-check`](rules/lint.md#lint-cfg-check) - Enable `unexpected_cfgs` and declare known cfgs to catch feature-gate typos
- [`lint-clippy-nursery-selected`](rules/lint.md#lint-clippy-nursery-selected) - Enable high-value `clippy::nursery` lints selectively, not the whole group
- [`lint-build-warnings`](rules/lint.md#lint-build-warnings) - Deny warnings in CI with `build.warnings` instead of `RUSTFLAGS=-Dwarnings`
- [`lint-cargo-lints`](rules/lint.md#lint-cargo-lints) - Configure Cargo's own lints in `[lints.cargo]` and deny unused dependencies
- [`lint-expect-over-allow`](rules/lint.md#lint-expect-over-allow) - Use `#[expect(lint, reason = "...")]` instead of `#[allow]` when overriding a lint for one item
- [`lint-clippy-groups`](rules/lint.md#lint-clippy-groups) - Keep clippy's default groups on — `correctness` at deny; `suspicious`, `style`, `complexity`, and `perf` at warn — set them once in `[lints.clippy]`, and fail CI on their warnings

### 26. Anti-patterns (REFERENCE)

- [`anti-empty-catch`](rules/anti.md#anti-empty-catch) - Handle, propagate, or log every error; make an intentional discard explicit and commented
- [`anti-over-abstraction`](rules/anti.md#anti-over-abstraction) - Start concrete; add generics or traits when a second real use case appears

Common mistakes and the rule that fixes each:

| Symptom | Fix |
|---------|-----|
| `.unwrap()` in production code | [`err-no-unwrap-prod`](rules/err.md#err-no-unwrap-prod) |
| `expect()` on a recoverable error | [`err-expect-bugs-only`](rules/err.md#err-expect-bugs-only) |
| Panicking on expected failures | [`err-result-over-panic`](rules/err.md#err-result-over-panic) |
| `.clone()` to quiet the borrow checker | [`own-borrow-over-clone`](rules/own.md#own-borrow-over-clone) |
| `&String` / `&Vec<T>` parameters | [`own-slice-over-vec`](rules/own.md#own-slice-over-vec) |
| A lock guard held across `.await` | [`async-no-lock-await`](rules/async.md#async-no-lock-await) |
| Index loops where an iterator fits | [`perf-iter-over-index`](rules/perf.md#perf-iter-over-index) |
| Collecting between iterator steps | [`perf-collect-once`](rules/perf.md#perf-collect-once) |
| `format!` in a hot path | [`mem-write-over-format`](rules/mem.md#mem-write-over-format), [`mem-avoid-format`](rules/mem.md#mem-avoid-format) |
| Optimizing without a profile | [`perf-profile-first`](rules/perf.md#perf-profile-first) |
| Strings where an enum or newtype fits | [`type-no-stringly`](rules/type.md#type-no-stringly) |
| `Box<dyn Trait>` where `impl Trait` works | [`trait-dyn-vs-generic`](rules/trait.md#trait-dyn-vs-generic) |
