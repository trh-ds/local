# `pat-` rules

Each section below is one rule; its id is the anchor (`#<rule-id>`).

---

<a id="pat-at-bindings"></a>

<!-- rule: pat-at-bindings -->

# pat-at-bindings

> Use `@` bindings to capture a value while matching it against a pattern

## Why It Matters

The `name @ pattern` syntax binds the matched value to `name` and simultaneously tests it against `pattern` in a single arm. Without `@`, you either re-access the original expression (verbose) or add a guard that repeats the condition and re-extracts the value (redundant). `@` bindings make the constraint and the binding a single, readable unit.

## Bad

```rust
fn classify(n: u32) -> String {
    match n {
        1..=9 => format!("single digit: {n}"), // fine here — n is Copy and in scope
        10..=99 => {
            let tens = n; // no real benefit; contrived but shows the pattern
            format!("two digits: {tens}")
        }
        _ => String::from("large"),
    }
}

// More revealing: nested struct field — must re-access after matching range
#[derive(Debug)]
enum Command {
    Move { x: i32, y: i32 },
}

fn validate_move(cmd: &Command) {
    match cmd {
        Command::Move { x, y } if *x >= 0 && *x <= 100 => {
            // x is already bound, so this is fine, but the guard duplicates the range
            println!("valid move to x={x}, y={y}");
        }
        _ => println!("invalid command"),
    }
}
```

## Good

```rust
fn classify(n: u32) -> String {
    match n {
        id @ 1..=9 => format!("single digit: {id}"),
        id @ 10..=99 => format!("two digits: {id}"),
        _ => String::from("large"),
    }
}

// Nested struct field with @ binding
#[derive(Debug)]
enum Command {
    Move { x: i32, y: i32 },
}

fn validate_move(cmd: &Command) {
    match cmd {
        Command::Move { x: x_pos @ 0..=100, y } => {
            println!("valid move to x={x_pos}, y={y}");
        }
        _ => println!("invalid command"),
    }
}
```

`x: x_pos @ 0..=100` destructures the `x` field, checks that it falls in `0..=100`, and binds the value to `x_pos` — all in one expression.

## Binding an Enum Variant While Inspecting Its Payload

```rust
#[derive(Debug, Clone)]
enum Packet {
    Data(Vec<u8>),
    Control(u8),
}

fn log_data(packet: &Packet) {
    match packet {
        whole @ Packet::Data(bytes) if !bytes.is_empty() => {
            println!("non-empty packet: {whole:?}");
        }
        Packet::Data(_) => println!("empty data packet"),
        Packet::Control(code) => println!("control: {code}"),
    }
}
```

`whole` captures the entire `Packet::Data(...)` value while the guard checks the payload — no need to reconstruct the variant for logging.

## Notes

- `@` bindings work in all pattern positions: `match`, `if let`, `while let`, `let ... else`, and function parameters.
- Clippy lint `clippy::bind_instead_of_map` is unrelated but similarly reduces redundant re-access patterns.

## See Also

- [pat-exhaustive-enum](pat.md#pat-exhaustive-enum) - match enums exhaustively to catch new variants
- [type-enum-states](type.md#type-enum-states) - use enums for mutually exclusive states

---

<a id="pat-exhaustive-enum"></a>

<!-- rule: pat-exhaustive-enum -->

# pat-exhaustive-enum

> Match owned enums exhaustively; avoid catch-all `_` that hides new variants

## Why It Matters

A `_ =>` wildcard arm silently absorbs any variant added to an enum you own, converting what should be a compile-time error into a silent runtime no-op. Exhaustive matches let the compiler act as a checklist: add a variant, get a build failure everywhere it is unhandled. Reserve `_` and `..` for **foreign** `#[non_exhaustive]` enums, where the language requires a catch-all, and document why it is necessary.

## Bad

```rust
#[derive(Debug)]
enum Status {
    Active,
    Pending,
    Closed,
}

fn describe(s: &Status) -> &'static str {
    match s {
        Status::Active => "active",
        _ => "inactive", // hides Status::Pending silently; adding a new variant goes unnoticed
    }
}
```

If `Status::Suspended` is later added, `describe` compiles and silently returns `"inactive"` for it — a logic bug the compiler never catches.

## Good

```rust
#[derive(Debug)]
enum Status {
    Active,
    Pending,
    Closed,
}

fn describe(s: &Status) -> &'static str {
    match s {
        Status::Active => "active",
        Status::Pending => "pending",
        Status::Closed => "closed",
        // Adding Status::Suspended now causes a compile error here — intended.
    }
}
```

## Grouping Variants with `|`

When several variants share the same handling, list them explicitly rather than falling back to `_`:

```rust
fn is_terminal(s: &Status) -> bool {
    match s {
        Status::Closed | Status::Pending => true,
        Status::Active => false,
    }
}
```

## When `_` Is Required: Foreign `#[non_exhaustive]` Enums

External crates may mark enums `#[non_exhaustive]`, which means the compiler *forces* a wildcard. Document the intent:

```rust
// From a hypothetical external crate:
// #[non_exhaustive]
// pub enum TheirEvent { Click, Hover, /* ... future variants */ }

fn handle_event(event: &some_crate::TheirEvent) {
    match event {
        some_crate::TheirEvent::Click => { /* ... */ }
        some_crate::TheirEvent::Hover => { /* ... */ }
        // required by #[non_exhaustive]; intentionally a no-op for unknown variants
        _ => {}
    }
}
```

## Clippy Lint

`clippy::wildcard_enum_match_arm` (part of `clippy::restriction`) warns when a wildcard arm in a match on a non-`#[non_exhaustive]` enum could be replaced with explicit variants. Enabling it catches drift over time.

## See Also

- [api-non-exhaustive](api.md#api-non-exhaustive) - use `#[non_exhaustive]` for future-proof enums in public APIs
- [type-enum-states](type.md#type-enum-states) - use enums for mutually exclusive states
- [pat-matches-macro](pat.md#pat-matches-macro) - boolean pattern tests with `matches!()`

---

<a id="pat-if-let-chains"></a>

<!-- rule: pat-if-let-chains -->

# pat-if-let-chains

> Use `if let` chains to combine pattern bindings and conditions

## Why It Matters

If-let chains (stabilized in Rust 1.88 under the 2024 edition) let you write a single `if` header that binds multiple patterns and tests arbitrary boolean conditions, all with `&&`. Without chains, each additional binding requires another level of nesting, pushing the happy-path body further right and forcing the reader to track multiple scopes. With chains, all preconditions read left-to-right at the same indentation level.

## Prerequisite

If-let chains require the **2024 edition**. Set it in `Cargo.toml`:

```toml
[package]
edition = "2024"
```

## Bad

```rust
fn handle(input: Option<String>, limit: Option<u32>) -> Option<String> {
    if let Some(s) = input {
        if let Ok(n) = s.trim().parse::<u32>() {
            if let Some(max) = limit {
                if n <= max {
                    return Some(format!("valid: {n}"));
                }
            }
        }
    }
    None
}
```

## Good

```rust
fn handle(input: Option<String>, limit: Option<u32>) -> Option<String> {
    if let Some(s) = input
        && let Ok(n) = s.trim().parse::<u32>()
        && let Some(max) = limit
        && n <= max
    {
        return Some(format!("valid: {n}"));
    }
    None
}
```

Each `&&` clause is evaluated in order; short-circuit semantics still apply, so later clauses only run if earlier ones succeed.

## Mixing Patterns and Boolean Guards

Chains can freely interleave `let` bindings with plain boolean expressions:

```rust
struct Config {
    debug: bool,
    timeout: Option<u64>,
}

fn effective_timeout(cfg: &Config) -> Option<u64> {
    if cfg.debug
        && let Some(t) = cfg.timeout
        && t > 0
    {
        Some(t)
    } else {
        None
    }
}
```

## `if let` Guards on Match Arms

Since Rust 1.95, a `match` arm guard can also be an `if let`, so an arm can bind a second pattern without a nested `match`. Guards that use `if let` do not count toward exhaustiveness, so keep a fallback arm.

```rust
fn double_small(input: Option<&str>) -> i32 {
    match input {
        Some(s) if let Ok(n) = s.trim().parse::<i32>() && n < 100 => n * 2,
        Some(_) => 0,
        None => -1,
    }
}
```

## When to Prefer `let ... else`

Use `let ... else` when the goal is early return on failure; use if-let chains when you have a richer condition that combines multiple optional bindings with a positive body to execute.

## See Also

- [pat-let-else](pat.md#pat-let-else) - early-return pattern extraction without nesting
- [pat-matches-macro](pat.md#pat-matches-macro) - boolean pattern tests with `matches!()`

---

<a id="pat-let-else"></a>

<!-- rule: pat-let-else -->

# pat-let-else

> Use `let ... else` for early-return pattern extraction

## Why It Matters

`let ... else` (stable since Rust 1.65) binds a pattern in the success path or diverges in the `else` branch. It keeps the happy path at the top indentation level and eliminates rightward drift that accumulates when nesting multiple `if let` blocks. The `else` block must diverge via `return`, `continue`, `break`, or a macro like `panic!` or `bail!`.

## Bad

```rust
fn process(input: Option<String>) -> Option<u32> {
    if let Some(s) = input {
        if let Ok(n) = s.trim().parse::<u32>() {
            if n > 0 {
                return Some(n * 2);
            } else {
                return None;
            }
        } else {
            return None;
        }
    } else {
        return None;
    }
}
```

## Good

```rust
fn process(input: Option<String>) -> Option<u32> {
    let Some(s) = input else { return None; };
    let Ok(n) = s.trim().parse::<u32>() else { return None; };
    if n == 0 {
        return None;
    }
    Some(n * 2)
}
```

Multiple extractions stay flat, each guarding against one failure mode before the next line runs.

## Using with `anyhow` / `bail!`

The `else` block can use any diverging expression, including macros:

```rust
use anyhow::{bail, Result};

fn get_id(map: &std::collections::HashMap<String, u64>, key: &str) -> Result<u64> {
    let Some(&id) = map.get(key) else {
        bail!("key '{}' not found", key);
    };
    Ok(id)
}
```

## Notes

- The bound variable is in scope **after** the `let` statement, not inside the `else` block.
- Prefer `?` when the `else` branch would just propagate an error; `let ... else` shines when the divergence is a `return`, `continue`, or `break`.
- Clippy lint `clippy::manual_let_else` flags patterns that can be converted.

## See Also

- [err-question-mark](err.md#err-question-mark) - use `?` for error propagation
- [err-no-unwrap-prod](err.md#err-no-unwrap-prod) - avoid `.unwrap()` in production code
- [pat-exhaustive-enum](pat.md#pat-exhaustive-enum) - match enums exhaustively

---

<a id="pat-matches-macro"></a>

<!-- rule: pat-matches-macro -->

# pat-matches-macro

> Use `matches!()` for boolean pattern tests

## Why It Matters

`matches!(value, Pattern)` is the idiomatic way to ask "does this value match a pattern?" in a boolean context. Spelling it out as a `match` that returns `true`/`false` is noisy and distracts the reader from the intent. Clippy flags the verbose form with `clippy::match_like_matches_macro`. The macro also supports optional guards, making it useful for range checks and filtered option tests without introducing a binding.

## Bad

```rust
enum Status {
    Active,
    Pending,
    Closed,
}

fn is_active(s: &Status) -> bool {
    match s {
        Status::Active => true,
        _ => false,
    }
}

fn is_small_digit(n: u32) -> bool {
    match n {
        1..=9 => true,
        _ => false,
    }
}

fn is_positive(opt: Option<i32>) -> bool {
    match opt {
        Some(v) if v > 0 => true,
        _ => false,
    }
}
```

## Good

```rust
enum Status {
    Active,
    Pending,
    Closed,
}

fn is_active(s: &Status) -> bool {
    matches!(s, Status::Active)
}

fn is_small_digit(n: u32) -> bool {
    matches!(n, 1..=9)
}

fn is_positive(opt: Option<i32>) -> bool {
    matches!(opt, Some(v) if v > 0)
}
```

## Combining Multiple Variants

`matches!` accepts alternation with `|`, making multi-variant checks concise:

```rust
fn is_terminal(s: &Status) -> bool {
    matches!(s, Status::Closed | Status::Pending)
}
```

## Good for `is_*` Helper Methods

`matches!` pairs especially well with the `is_`/`has_`/`can_` naming convention for boolean predicate methods:

```rust
impl Status {
    pub fn is_active(&self) -> bool {
        matches!(self, Self::Active)
    }

    pub fn is_terminal(&self) -> bool {
        matches!(self, Self::Closed | Self::Pending)
    }
}
```

## Asserting a Match in Tests

For tests, `assert_matches!` (and `debug_assert_matches!`) — stabilized in Rust 1.96 — checks a value against a pattern and panics with the value's `Debug` output on failure, which is more informative than `assert!(matches!(...))`. They are not in the prelude, so import the macros from the `std` root (`use std::{assert_matches, debug_assert_matches};`):

```rust
use std::{assert_matches, debug_assert_matches};

fn main() {
    let result = "42".parse::<i32>();
    assert_matches!(result, Ok(n) if n == 42);
    debug_assert_matches!(result, Ok(_));
}
```

## Notes

- Enable `#![warn(clippy::match_like_matches_macro)]` (included in `clippy::style`) to catch existing verbose patterns automatically.
- When you need to bind the matched value or branch on it further, a real `match` or `if let` is still the right tool.

## See Also

- [pat-exhaustive-enum](pat.md#pat-exhaustive-enum) - match enums exhaustively instead of using catch-all arms
- [name-is-has-bool](name.md#name-is-has-bool) - use `is_`, `has_`, `can_` prefixes for boolean methods
