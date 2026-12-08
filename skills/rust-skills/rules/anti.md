# `anti-` rules

Each section below is one rule; its id is the anchor (`#<rule-id>`).

---

<a id="anti-empty-catch"></a>

<!-- rule: anti-empty-catch -->

# anti-empty-catch

> Handle, propagate, or log every error; make an intentional discard explicit and commented

## Why It Matters

Empty error handling (`if let Err(_) = ...`, `let _ = result`, `.ok()`) silently discards errors. Failures go unnoticed, bugs hide, and debugging becomes impossible. Every error deserves acknowledgment—even if just logging.

## Bad

```rust
// Silently ignores errors
let _ = write_to_file(data);

// Discards error completely
if let Err(_) = send_notification() {
    // Nothing - error vanishes
}

// Converts Result to Option, losing error info
let value = risky_operation().ok();

// Match with empty arm
match database.save(record) {
    Ok(_) => println!("saved"),
    Err(_) => {}  // Silent failure
}

// Ignored in loop
for item in items {
    let _ = process(item);  // Failures unnoticed
}
```

## Good

```rust
// Log the error
if let Err(e) = write_to_file(data) {
    error!("failed to write file: {}", e);
}

// Propagate if possible
send_notification()?;

// Or handle explicitly
match send_notification() {
    Ok(_) => info!("notification sent"),
    Err(e) => warn!("notification failed: {}", e),
}

// Collect errors in batch operations
let (successes, failures): (Vec<_>, Vec<_>) = items
    .into_iter()
    .map(process)
    .partition(Result::is_ok);

if !failures.is_empty() {
    warn!("{} items failed to process", failures.len());
}

// Explicit documentation when ignoring
// Intentionally ignored: cleanup failure is not critical
let _ = cleanup_temp_file();  // Add comment explaining why
```

## Acceptable Ignoring (Documented)

```rust
// Close errors often ignored, but document it
// INTENTIONAL: TCP close errors are not actionable
let _ = stream.shutdown(Shutdown::Both);

// Mutex poisoning recovery
// INTENTIONAL: We'll reset the state anyway
let guard = mutex.lock().unwrap_or_else(|e| e.into_inner());
```

## Pattern: Collect and Report

```rust
fn process_batch(items: Vec<Item>) -> BatchResult {
    let mut errors = Vec::new();
    
    for item in items {
        if let Err(e) = process_item(&item) {
            errors.push((item.id, e));
        }
    }
    
    if errors.is_empty() {
        BatchResult::AllSucceeded
    } else {
        BatchResult::PartialFailure(errors)
    }
}
```

## Pattern: Best-Effort Operations

```rust
// Metrics/telemetry can fail without affecting main flow
fn report_metric(name: &str, value: f64) {
    if let Err(e) = metrics_client.record(name, value) {
        // Log but don't propagate - metrics are not critical
        debug!("failed to record metric {}: {}", name, e);
    }
}
```

## Clippy Lint

```toml
[lints.clippy]
let_underscore_drop = "warn"
ignored_unit_patterns = "warn"
```

## Decision Guide

| Situation | Action |
|-----------|--------|
| Critical operation | `?` or handle explicitly |
| Non-critical, debugging needed | Log the error |
| Truly ignorable (rare) | `let _ =` with comment |
| Batch operation | Collect errors, report |

## See Also

- [err-result-over-panic](./err.md#err-result-over-panic) - Proper error handling
- [err-context-chain](./err.md#err-context-chain) - Adding context
- [err-no-unwrap-prod](./err.md#err-no-unwrap-prod) - Unwrap issues

---

<a id="anti-over-abstraction"></a>

<!-- rule: anti-over-abstraction -->

# anti-over-abstraction

> Start concrete; add generics or traits when a second real use case appears

## Why It Matters

Generics and traits are powerful but come at a cost: compile times, binary size, and cognitive load. Over-abstraction—making everything generic "for flexibility"—often adds complexity without benefit. Start concrete; generalize when you have real use cases.

## Bad

```rust
// Overly generic for a simple function
fn add<T, U, R>(a: T, b: U) -> R
where
    T: Into<R>,
    U: Into<R>,
    R: std::ops::Add<Output = R>,
{
    a.into() + b.into()
}

// Just call add(1, 2) - why make it this complex?

// Trait explosion
trait Readable {}
trait Writable {}
trait ReadWritable: Readable + Writable {}
trait AsyncReadable {}
trait AsyncWritable {}
trait AsyncReadWritable: AsyncReadable + AsyncWritable {}

// Abstract factory pattern (Java flashback)
trait Factory<T> {
    fn create(&self) -> T;
}
trait FactoryFactory<F: Factory<T>, T> {
    fn create_factory(&self) -> F;
}
```

## Good

```rust
// Concrete implementation - clear and simple
fn add_i32(a: i32, b: i32) -> i32 {
    a + b
}

// Generic when actually needed (e.g., library code)
fn add<T: std::ops::Add<Output = T>>(a: T, b: T) -> T {
    a + b
}

// Simple traits for actual polymorphism needs
trait Storage {
    fn save(&self, key: &str, value: &[u8]) -> Result<(), Error>;
    fn load(&self, key: &str) -> Result<Vec<u8>, Error>;
}

// Concrete types first
struct FileStorage { path: PathBuf }
struct MemoryStorage { data: HashMap<String, Vec<u8>> }
```

## Signs of Over-Abstraction

| Sign | Symptom |
|------|---------|
| Single implementation | Generic trait with only one impl |
| Type parameter soup | `T, U, V, W` everywhere |
| Marker traits | Traits with no methods |
| Deep trait bounds | `where T: A + B + C + D + E` |
| Phantom generics | Type parameters not used meaningfully |

## When to Generalize

Generalize when:
- You have 2+ concrete types that share behavior
- You're writing library code for public consumption
- Performance requires static dispatch
- The abstraction simplifies the API

Don't generalize when:
- You "might need it later" (YAGNI)
- Only one type will ever implement it
- It makes code harder to understand

## Rule of Three

Wait until you have three similar concrete implementations before abstracting:

```rust
use std::io;

// Version 1: Just FileStorage
struct FileStorage { /* ... */ }

// Version 2: Added MemoryStorage, similar interface
struct MemoryStorage { /* ... */ }

// Version 3: Now Redis too - time to abstract
trait Storage {
    fn save(&self, key: &str, value: &[u8]) -> io::Result<()>;
    fn load(&self, key: &str) -> io::Result<Vec<u8>>;
}
```

## Prefer Concrete Types in Private Code

```rust
struct Order;
struct PostgresDb;
trait Storage {}

// Internal function - concrete type is fine
fn process_orders(db: &PostgresDb, orders: Vec<Order>) { }

// Public API - might benefit from abstraction
pub fn process_orders_generic<S: Storage>(storage: &S, orders: Vec<Order>) { }
```

## See Also

- [type-generic-bounds](./type.md#type-generic-bounds) - Minimal bounds
- [api-sealed-trait](./api.md#api-sealed-trait) - Controlled extension
- [trait-dyn-vs-generic](./trait.md#trait-dyn-vs-generic) - When Box<dyn> is wrong
