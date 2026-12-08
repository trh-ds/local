# `own-` rules

Each section below is one rule; its id is the anchor (`#<rule-id>`).

---

<a id="own-arc-shared"></a>

<!-- rule: own-arc-shared -->

# own-arc-shared

> Use `Arc<T>` for thread-safe shared ownership

## Why It Matters

`Arc` (Atomic Reference Counted) provides shared ownership across threads. Unlike `Rc`, its reference count is updated atomically, making it safe for concurrent access. Use it when multiple threads need to read the same data.

`Arc` only makes the *handle* shareable. `Arc<T>` is `Send` and `Sync` only when `T: Send + Sync`, so `Arc<RefCell<T>>` or `Arc<Rc<T>>` still can't cross threads. For shared mutation, put a thread-safe type inside: `Arc<Mutex<T>>`, `Arc<RwLock<T>>`, or atomics.

## Bad

```rust
use std::rc::Rc;
use std::thread;

let data = Rc::new(vec![1, 2, 3]);
let data_clone = Rc::clone(&data);

// ERROR: Rc cannot be sent between threads safely
thread::spawn(move || {
    println!("{:?}", data_clone);
});
```

## Good

```rust
use std::sync::Arc;
use std::thread;

let data = Arc::new(vec![1, 2, 3]);
let data_clone = Arc::clone(&data);

thread::spawn(move || {
    println!("{:?}", data_clone);  // Safe!
});

println!("{:?}", data);  // Original still accessible
```

## Arc with Mutex for Mutable Shared State

```rust
use std::sync::{Arc, Mutex};
use std::thread;

let counter = Arc::new(Mutex::new(0));
let mut handles = vec![];

for _ in 0..10 {
    let counter = Arc::clone(&counter);
    let handle = thread::spawn(move || {
        let mut num = counter.lock().unwrap();
        *num += 1;
    });
    handles.push(handle);
}

for handle in handles {
    handle.join().unwrap();
}

println!("Result: {}", *counter.lock().unwrap());
```

## Arc vs Rc Decision Tree

```
Need shared ownership?
├── No → Use owned value or references
└── Yes → Will it cross thread boundaries?
    ├── No → Use Rc<T> (cheaper, no atomic ops)
    └── Yes → Use Arc<T>
        └── Need mutation?
            ├── No → Arc<T> is enough
            └── Yes → Arc<Mutex<T>> or Arc<RwLock<T>>
```

## Common Patterns

```rust
use std::sync::Arc;

// Shared configuration (read-only)
struct AppConfig {
    database_url: String,
    max_connections: u32,
}

fn setup_workers(config: Arc<AppConfig>) {
    for i in 0..4 {
        let config = Arc::clone(&config);
        std::thread::spawn(move || {
            println!("Worker {} using db: {}", i, config.database_url);
        });
    }
}

// Shared cache with interior mutability
use std::sync::RwLock;
use std::collections::HashMap;

type Cache = Arc<RwLock<HashMap<String, String>>>;

fn get_cached(cache: &Cache, key: &str) -> Option<String> {
    cache.read().unwrap().get(key).cloned()
}

fn set_cached(cache: &Cache, key: String, value: String) {
    cache.write().unwrap().insert(key, value);
}
```

## Performance Considerations

```rust
// Arc::clone is cheap - just increments atomic counter
let a = Arc::new(large_data);
let b = Arc::clone(&a);  // Fast! No data copied

// But atomic operations have overhead vs Rc
// Use Rc in single-threaded contexts for better performance

// Avoid cloning Arc in hot loops if possible
// Bad:
for item in items {
    let arc = Arc::clone(&shared);  // Atomic op each iteration
    process(arc, item);
}

// Better: Clone once outside loop if possible
let arc = Arc::clone(&shared);
for item in items {
    process(&arc, item);  // Pass reference
}
```

## See Also

- [own-rc-single-thread](own.md#own-rc-single-thread) - Use Rc for single-threaded sharing
- [own-mutex-interior](own.md#own-mutex-interior) - Use Mutex for interior mutability
- [async-clone-before-await](async.md#async-clone-before-await) - Clone the Arc handle, not its contents
- [conc-scoped-threads](conc.md#conc-scoped-threads) - Borrow stack data instead of Arc
- [unsafe-send-sync-manual](unsafe.md#unsafe-send-sync-manual) - Document manual Send/Sync impls
- [api-types-send](api.md#api-types-send) - Make public types and futures Send

---

<a id="own-borrow-over-clone"></a>

<!-- rule: own-borrow-over-clone -->

# own-borrow-over-clone

> Borrow with `&T` and clone only to store, send across threads, or share via `Arc`

## Why It Matters

Cloning a heap-owning value (`String`, `Vec`, `HashMap`, a struct containing them) allocates and copies its contents, while borrowing is free. Not every clone is expensive: `Arc::clone`/`Rc::clone` only bump a reference count and `Copy` types are bitwise copies, so the target here is *needless deep* clones. Unnecessary clones can significantly impact performance, especially in hot paths or with large data structures.

## Bad

```rust
fn process(data: &String) {
    let local = data.clone();  // Unnecessary allocation!
    println!("{}", local);
}

fn count_words(text: &String) -> usize {
    let owned = text.clone();  // Why clone just to read?
    owned.split_whitespace().count()
}

// Clone in a loop - multiplied cost
fn process_all(items: &[String]) {
    for item in items {
        let copy = item.clone();  // N allocations!
        handle(&copy);
    }
}

// Clone just to compare or iterate
if input.clone() == expected { /* ... */ }
for item in items.clone() { process(&item); }

// Getter that forces an allocation
fn get_name(&self) -> String {
    self.name.clone()
}
```

## Good

```rust
fn process(data: &str) {  // Accept &str, more flexible
    println!("{}", data);  // No allocation needed
}

fn count_words(text: &str) -> usize {
    text.split_whitespace().count()  // Just borrow
}

// Borrow in a loop - zero allocations
fn process_all(items: &[String]) {
    for item in items {
        handle(item);  // Pass reference
    }
}

// Compare and iterate by reference
if input == expected { /* ... */ }
for item in &items { process(item); }

// Return a reference when the caller only reads
fn get_name(&self) -> &str {
    &self.name
}
```

## When Clone Is Acceptable

```rust
// 1. Need owned data for storage
struct Cache {
    data: HashMap<String, String>,
}

impl Cache {
    fn insert(&mut self, key: &str, value: &str) {
        // Clone needed - we're storing owned data
        self.data.insert(key.to_string(), value.to_string());
    }
}

// 2. Need to send across threads
fn spawn_worker(data: &Config) {
    let owned = data.clone();  // Clone needed for 'static
    std::thread::spawn(move || {
        use_config(owned);
    });
}

// 3. Moving into a spawned task: clone the Arc handle, not the data
let shared = Arc::clone(&data);
tokio::spawn(async move { use_data(shared).await });

// 4. Copy types (no heap allocation)
let x: i32 = 42;
let y = x;  // Copy, not clone - this is fine
```

## Alternatives to Clone

| Instead of | Use |
|------------|-----|
| `s.clone()` for reading | `&s` |
| `vec.clone()` for iteration | `&vec` or `vec.iter()` |
| Clone for shared ownership | `Arc<T>` |
| Clone in a hot loop | Hoist it outside the loop |
| Clone only on some paths | `Cow` (see [own-cow-conditional](own.md#own-cow-conditional)) |

Clippy catches many of these:

```toml
[lints.clippy]
clone_on_copy = "warn"
clone_on_ref_ptr = "warn"
redundant_clone = "warn"
```

## Evidence

From ripgrep's codebase - uses `Cow` to avoid clones:
```rust
// https://github.com/BurntSushi/ripgrep/blob/master/crates/globset/src/pathutil.rs
pub(crate) fn file_name<'a>(path: &Cow<'a, [u8]>) -> Option<Cow<'a, [u8]>> {
    match *path {
        Cow::Borrowed(path) => Cow::Borrowed(&path[last_slash..]),
        Cow::Owned(ref path) => Cow::Owned(path.clone()),
    }
}
```

## See Also

- [own-slice-over-vec](own.md#own-slice-over-vec) - Accept slices instead of references to collections
- [own-cow-conditional](own.md#own-cow-conditional) - Use Cow for conditional ownership
- [own-arc-shared](own.md#own-arc-shared) - Shared ownership
- [mem-clone-from](mem.md#mem-clone-from) - Reuse allocations when cloning
- [mem-take-replace](mem.md#mem-take-replace) - Move out of &mut without cloning

---

<a id="own-clone-explicit"></a>

<!-- rule: own-clone-explicit -->

# own-clone-explicit

> Use explicit `Clone` for types where copying has meaningful cost

## Why It Matters

Unlike `Copy` which is implicit and "free," `Clone` requires an explicit `.clone()` call, signaling that duplication has a cost. This makes heap allocations and deep copies visible in code, helping developers reason about performance. Types with heap data (`String`, `Vec`, `Box`) should implement `Clone` but not `Copy`.

## Bad

```rust
// `Copy` on a 4 KiB buffer: every assignment and by-value call silently
// copies 4096 bytes, and nothing at the call site shows it
#[derive(Clone, Copy)]
struct Frame {
    pixels: [u8; 4096],
}

fn checksum(frame: Frame) -> u32 {
    frame.pixels.iter().map(|&b| u32::from(b)).sum()
}

fn render(frame: Frame) {
    let a = checksum(frame); // 4 KiB copy
    let b = checksum(frame); // another 4 KiB copy
    let _ = (a, b);
}
```

## Good

```rust
// `Clone` only: duplication now needs a visible `.clone()`
#[derive(Clone)]
struct Frame {
    pixels: Box<[u8; 4096]>,
}

// Doesn't need ownership: borrow instead
fn checksum(frame: &Frame) -> u32 {
    frame.pixels.iter().map(|&b| u32::from(b)).sum()
}

// Needs ownership: take it by value
fn archive(frame: Frame) -> Vec<Frame> {
    vec![frame]
}

fn render(frame: Frame) -> Vec<Frame> {
    let _sum = checksum(&frame);      // no copy at all
    let kept = archive(frame.clone()); // explicit: "I know this allocates"
    let _ = checksum(&frame);         // still usable because we cloned
    kept
}

fn finish(frame: Frame) -> Vec<Frame> {
    archive(frame) // caller is done with it: just move, no clone
}
```

At a call site, the cheapest correct option wins: borrow if the callee only reads, move if the caller no longer needs the value, and write `.clone()` only when both sides need their own copy.

## Custom Clone Implementation

For types with mixed cheap/expensive fields, implement `Clone` manually:

```rust
#[derive(Debug)]
struct Document {
    id: u64,              // Cheap to copy
    content: String,      // Expensive to clone
    metadata: Metadata,   // Moderate cost
}

impl Clone for Document {
    fn clone(&self) -> Self {
        Self {
            id: self.id,
            content: self.content.clone(),
            metadata: self.metadata.clone(),
        }
    }
    
    // Optimization: reuse existing allocations
    fn clone_from(&mut self, source: &Self) {
        self.id = source.id;
        self.content.clone_from(&source.content); // Reuses capacity
        self.metadata.clone_from(&source.metadata);
    }
}
```

## clone_from Optimization

`clone_from` can reuse existing allocations:

```rust
let mut buffer = String::with_capacity(1000);

// Bad: drops old allocation, creates new one
buffer = source.clone();

// Good: reuses existing capacity if sufficient
buffer.clone_from(&source);
```

## Derive vs Manual Clone

```rust
// Derive when all fields need cloning
#[derive(Clone)]
struct Simple {
    data: Vec<u8>,
    name: String,
}

// Manual when you need special behavior
struct CachedValue {
    value: i32,
    cache: RefCell<Option<ExpensiveComputation>>,
}

impl Clone for CachedValue {
    fn clone(&self) -> Self {
        Self {
            value: self.value,
            cache: RefCell::new(None), // Don't clone cache, let it rebuild
        }
    }
}
```

## When to Avoid Clone

```rust
use std::borrow::Cow;
use std::sync::Arc;

struct MyType;

// Instead of cloning, consider:

// 1. References
fn process_ref(data: &MyType) { } // Borrow instead of clone

// 2. Cow for conditional cloning
fn process_cow(data: Cow<'_, str>) { } // Clone only if mutation needed

// 3. Arc for shared ownership
fn share(expensive_data: MyType) {
    let shared = Arc::new(expensive_data);
    let handle = shared.clone(); // Cheap: just increments counter
}

// 4. Passing by value when caller is done with it
fn consume(data: MyType) { } // Caller moves, no clone
```

## See Also

- [own-copy-small](./own.md#own-copy-small) - When implicit Copy is appropriate
- [own-cow-conditional](./own.md#own-cow-conditional) - Avoiding clones with Cow
- [mem-clone-from](./mem.md#mem-clone-from) - Optimizing repeated clones

---

<a id="own-copy-small"></a>

<!-- rule: own-copy-small -->

# own-copy-small

> Implement `Copy` for small, simple types

## Why It Matters

Types that implement `Copy` are implicitly duplicated on assignment instead of moved. This eliminates the need for explicit `.clone()` calls and makes the code more ergonomic. For small types (roughly ≤16 bytes), copying is as fast or faster than passing a pointer. Rust itself puts no size limit on `Copy` (a `[u8; 1024]` is `Copy`); the size bands below are performance heuristics, and value semantics matter as much as size.

## Bad

```rust
// Small type without Copy - requires explicit clone
#[derive(Clone, Debug)]
struct Point {
    x: f64,
    y: f64,
}

fn distance(p1: Point, p2: Point) -> f64 {
    ((p2.x - p1.x).powi(2) + (p2.y - p1.y).powi(2)).sqrt()
}

let origin = Point { x: 0.0, y: 0.0 };
let target = Point { x: 3.0, y: 4.0 };

let d1 = distance(origin.clone(), target.clone()); // Tedious
let d2 = distance(origin.clone(), target.clone()); // Every use needs clone
// origin and target still usable but verbose
```

## Good

```rust
// Small type with Copy - implicit duplication
#[derive(Clone, Copy, Debug)]
struct Point {
    x: f64,
    y: f64,
}

fn distance(p1: Point, p2: Point) -> f64 {
    ((p2.x - p1.x).powi(2) + (p2.y - p1.y).powi(2)).sqrt()
}

let origin = Point { x: 0.0, y: 0.0 };
let target = Point { x: 3.0, y: 4.0 };

let d1 = distance(origin, target); // Implicitly copied
let d2 = distance(origin, target); // Still works!
// origin and target remain valid
```

## Copy Requirements

A type can implement `Copy` only if:
1. All fields implement `Copy`
2. No custom `Drop` implementation
3. No heap-allocated data (`String`, `Vec`, `Box`, etc.)

```rust
// ✅ Can be Copy
#[derive(Clone, Copy)]
struct Color {
    r: u8,
    g: u8,
    b: u8,
    a: u8,
}

// ❌ Cannot be Copy - contains String
#[derive(Clone)]
struct Person {
    name: String,  // String is not Copy
    age: u32,
}

// ❌ Cannot be Copy - has Drop
struct FileHandle {
    fd: i32,
}
impl Drop for FileHandle {
    fn drop(&mut self) { /* close file */ }
}
```

## Size Guidelines

Heuristics, not language rules — measure if it matters:

| Size | Recommendation |
|------|----------------|
| ≤ 16 bytes | Implement `Copy` |
| 17-64 bytes | Consider `Copy`, benchmark if critical |
| > 64 bytes | Probably don't, prefer references |

```rust
use std::mem::size_of;

#[derive(Clone, Copy)]
struct SmallId(u64); // 8 bytes ✅

#[derive(Clone, Copy)]
struct Rect { x: f32, y: f32, w: f32, h: f32 } // 16 bytes ✅

#[derive(Clone)] // No Copy - 72 bytes
struct Transform {
    matrix: [[f64; 3]; 3], // 72 bytes, too large
}
```

## Common Copy Types

Standard library types that are `Copy`:
- All primitives: `i32`, `f64`, `bool`, `char`, etc.
- Shared references: `&T` (note: `&mut T` is NOT `Copy` — copying a mutable reference would alias it, so it is reborrowed instead)
- Raw pointers: `*const T`, `*mut T`
- Function pointers: `fn(T) -> U`
- Tuples of `Copy` types: `(i32, f64)`
- Arrays of `Copy` types: `[u8; 32]`
- `Option<T>` where `T: Copy`
- `PhantomData<T>`

## See Also

- [own-clone-explicit](./own.md#own-clone-explicit) - When Clone without Copy is appropriate
- [type-newtype-ids](./type.md#type-newtype-ids) - Newtype pattern often uses Copy

---

<a id="own-cow-conditional"></a>

<!-- rule: own-cow-conditional -->

# own-cow-conditional

> Use `Cow<'a, T>` for conditional ownership

## Why It Matters

`Cow` (Clone-on-Write) lets you avoid allocations when you *might* need to own data but usually don't. It holds either a borrowed reference or an owned value, cloning only when mutation is needed.

## Bad

```rust
// Always allocates, even when input doesn't need modification
fn normalize_path(path: &str) -> String {
    if path.contains("//") {
        path.replace("//", "/")  // Allocation needed
    } else {
        path.to_string()  // Unnecessary allocation!
    }
}

// Always clones the error message
fn format_error(code: u32) -> String {
    match code {
        404 => "Not Found".to_string(),      // Unnecessary!
        500 => "Internal Error".to_string(), // Unnecessary!
        _ => format!("Error {}", code),      // This one needs allocation
    }
}
```

## Good

```rust
use std::borrow::Cow;

// Only allocates when needed
fn normalize_path(path: &str) -> Cow<'_, str> {
    if path.contains("//") {
        Cow::Owned(path.replace("//", "/"))  // Allocate
    } else {
        Cow::Borrowed(path)  // Zero-cost borrow
    }
}

// Static strings stay borrowed
fn format_error(code: u32) -> Cow<'static, str> {
    match code {
        404 => Cow::Borrowed("Not Found"),      // No allocation
        500 => Cow::Borrowed("Internal Error"), // No allocation
        _ => Cow::Owned(format!("Error {}", code)), // Allocate only for unknown
    }
}
```

## Real-World Example from ripgrep

```rust
// https://github.com/BurntSushi/ripgrep/blob/master/crates/globset/src/pathutil.rs
pub(crate) fn file_name<'a>(path: &Cow<'a, [u8]>) -> Option<Cow<'a, [u8]>> {
    let last_slash = path.rfind_byte(b'/').map(|i| i + 1).unwrap_or(0);
    match *path {
        Cow::Borrowed(path) => Some(Cow::Borrowed(&path[last_slash..])),
        Cow::Owned(ref path) => {
            let mut path = path.clone();
            path.drain_bytes(..last_slash);
            Some(Cow::Owned(path))
        }
    }
}
```

## Clone-on-Write Pattern

Two methods turn a `Cow` into something you can change, and they do different things:

- `to_mut(&mut self) -> &mut B::Owned` keeps the `Cow`. If it is `Borrowed`, it clones the data into `Owned` once and returns a mutable reference. If it is already `Owned`, it just returns the reference.
- `into_owned(self) -> B::Owned` consumes the `Cow` and returns the owned value. It clones if `Borrowed` and moves if `Owned`.

```rust
use std::borrow::Cow;

// to_mut: mutate in place, converting to Owned only when needed
fn censor(mut text: Cow<'_, str>) -> Cow<'_, str> {
    if text.contains("bad_word") {
        let s = text.to_mut(); // clones only if `text` was Borrowed
        *s = s.replace("bad_word", "***");
    }
    text // unchanged input passes through still Borrowed
}

// into_owned: you need a plain String at the end regardless
fn into_message(text: Cow<'_, str>) -> String {
    text.into_owned() // moves if Owned, clones if Borrowed
}

fn demo() {
    let clean = censor(Cow::Borrowed("hello world"));
    assert!(matches!(clean, Cow::Borrowed(_))); // no allocation on this path

    let dirty = censor(Cow::Borrowed("hello bad_word"));
    assert_eq!(dirty, "hello ***"); // allocated only here
    let _owned: String = into_message(dirty);
}
```

`Cow` removes allocations on the paths that leave data unchanged. It does not make the changing path free, so measure if a hot path changes most of its inputs.

## Cow with Collections

```rust
use std::borrow::Cow;

// Mixed borrowed/owned in a collection
fn collect_errors<'a>(
    static_errors: &[&'static str],
    dynamic_errors: Vec<String>,
) -> Vec<Cow<'a, str>> {
    let mut errors: Vec<Cow<str>> = Vec::new();
    
    // Static strings - no allocation
    for &e in static_errors {
        errors.push(Cow::Borrowed(e));
    }
    
    // Dynamic strings - take ownership
    for e in dynamic_errors {
        errors.push(Cow::Owned(e));
    }
    
    errors
}
```

## When to Use Cow

| Situation | Use Cow? |
|-----------|----------|
| Usually borrow, sometimes own | Yes |
| Always need owned data | No, just use owned type |
| Always borrow | No, just use reference |
| Hot path, avoiding all allocations | Yes |
| Returning static strings or formatted | Yes |

## See Also

- [own-borrow-over-clone](own.md#own-borrow-over-clone) - Prefer borrowing over cloning
- [mem-avoid-format](mem.md#mem-avoid-format) - Avoid format! when possible

---

<a id="own-lifetime-elision"></a>

<!-- rule: own-lifetime-elision -->

# own-lifetime-elision

> Rely on lifetime elision rules; add explicit lifetimes only when required

## Why It Matters

Rust's lifetime elision rules handle most common borrowing patterns automatically. Adding explicit lifetimes where they're not needed clutters code without adding clarity. However, understanding when elision applies helps you know when explicit lifetimes are truly necessary.

## Bad

```rust
// Unnecessary explicit lifetimes - elision handles these
fn first_word<'a>(s: &'a str) -> &'a str {
    s.split_whitespace().next().unwrap_or("")
}

fn get_name<'a>(person: &'a Person) -> &'a str {
    &person.name
}

impl<'a> Display for Wrapper<'a> {
    fn fmt<'b>(&'b self, f: &'b mut Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}
```

## Good

```rust
use std::fmt::{self, Display, Formatter};

struct Person { name: String }
struct Wrapper<'a>(&'a str);

// Let elision do its job
fn first_word(s: &str) -> &str {
    s.split_whitespace().next().unwrap_or("")
}

fn get_name(person: &Person) -> &str {
    &person.name
}

impl Display for Wrapper<'_> {
    fn fmt(&self, f: &mut Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}
```

## The Three Elision Rules

1. **Each input reference gets its own lifetime:**
   ```rust
   fn foo(x: &str, y: &str) {}
   // becomes
   fn foo_explicit<'a, 'b>(x: &'a str, y: &'b str) {}
   ```

2. **One input reference → output gets same lifetime:**
   ```rust
   fn foo(x: &str) -> &str { x }
   // becomes  
   fn foo_explicit<'a>(x: &'a str) -> &'a str { x }
   ```

3. **Method with `&self`/`&mut self` → output gets self's lifetime:**
   ```rust
   struct S(String);
   impl S {
       fn foo(&self, x: &str) -> &str { &self.0 }
       // becomes
       fn foo_explicit<'a, 'b>(&'a self, x: &'b str) -> &'a str { &self.0 }
   }
   ```

## When Explicit Lifetimes ARE Required

```rust
// Multiple input references, output could come from either
fn longest<'a>(x: &'a str, y: &'a str) -> &'a str {
    if x.len() > y.len() { x } else { y }
}

// Struct holding references
struct Parser<'input> {
    source: &'input str,
    position: usize,
}

struct Cache;

// Multiple distinct lifetimes needed
struct Context<'s, 'c> {
    source: &'s str,
    cache: &'c mut Cache,
}

// Static lifetime for constants
fn get_default() -> &'static str {
    "default"
}
```

## Anonymous Lifetime `'_`

Use `'_` to let the compiler infer while being explicit about the presence of a lifetime:

```rust
use std::borrow::Cow;

struct Parser<'a> { source: &'a str }
struct Token;
struct Ast<'a>(&'a str);
struct Error;

// In struct definitions
impl Iterator for Parser<'_> {
    type Item = Token;
    fn next(&mut self) -> Option<Self::Item> { None }
}

// In function signatures where it adds clarity
fn parse(input: &str) -> Result<Ast<'_>, Error> { Ok(Ast(input)) }

// Especially useful in trait bounds
fn process(data: &impl AsRef<str>) -> Cow<'_, str> { Cow::Borrowed(data.as_ref()) }
```

## Common Patterns

```rust
struct Person { name: String }

// ✅ Elision works
fn trim(s: &str) -> &str { s.trim() }
fn first(v: &[i32]) -> Option<&i32> { v.first() }
impl Person {
    fn name(&self) -> &str { &self.name }
}

// ❌ Elision fails - multiple inputs, ambiguous output:
// fn pick(a: &str, b: &str, first: bool) -> &str   // Error E0106!

// ✅ Fixed with explicit lifetime
fn pick<'a>(a: &'a str, b: &'a str, first: bool) -> &'a str {
    if first { a } else { b }
}
```

## See Also

- [own-borrow-over-clone](./own.md#own-borrow-over-clone) - Prefer borrowing to avoid ownership issues
- [api-impl-asref](./api.md#api-impl-asref) - Generic borrowing with AsRef

---

<a id="own-move-large"></a>

<!-- rule: own-move-large -->

# own-move-large

> Move large types instead of copying; use `Box` if moves are expensive

## Why It Matters

In Rust, "moving" a value means copying its bytes to a new location and invalidating the old one. For large types (hundreds of bytes), this memcpy can be expensive. Boxing large types reduces move cost to copying a single pointer (8 bytes), making moves cheap regardless of the actual data size.

## Bad

```rust
// Large struct moved repeatedly = expensive memcpy each time
struct GameState {
    board: [[Cell; 100]; 100],  // 10,000 cells
    history: [Move; 1000],       // 1,000 moves
    players: [Player; 4],        // Player data
    // Total: potentially tens of KB
}

fn process_state(state: GameState) -> GameState {
    // Moving ~40KB+ of data
    let mut new_state = state;  // Memcpy here
    new_state.apply_rules();
    new_state  // Memcpy on return
}

let state = GameState::new();
let state = process_state(state);  // Two large memcpys
```

## Good

```rust
#[derive(Clone, Copy)]
struct Cell(u8);
struct Move;
struct Player;
struct LargeStruct([u8; 4096]);

// Box reduces move cost to 8 bytes
struct GameState {
    board: Box<[[Cell; 100]; 100]>,  // Pointer to heap
    history: Vec<Move>,               // Already heap-allocated
    players: [Player; 4],
}

impl GameState {
    fn apply_rules(&mut self) {}
}

fn process_state(mut state: GameState) -> GameState {
    // Moving just pointers + small inline data
    state.apply_rules();
    state  // Cheap move
}

// Or use Box at call site for one-off cases
fn process_large(state: Box<LargeStruct>) -> Box<LargeStruct> {
    // 8-byte move regardless of LargeStruct size
    state
}
```

## When to Box

| Type Size | Move Frequency | Recommendation |
|-----------|----------------|----------------|
| < 128 bytes | Any | Don't box |
| 128-512 bytes | Rare | Probably don't box |
| 128-512 bytes | Frequent | Consider boxing |
| > 512 bytes | Any | Box or use references |
| > 4KB | Any | Definitely box |

## Stack vs Heap Tradeoffs

```rust
// Stack: fast allocation, limited size, moves copy bytes
struct StackHeavy {
    data: [u8; 4096],  // 4KB on stack
}

// Heap: allocation cost, unlimited size, moves copy pointer
struct HeapLight {
    data: Box<[u8; 4096]>,  // 8 bytes on stack, 4KB on heap
}

// Measure with size_of
use std::mem::size_of;
assert_eq!(size_of::<StackHeavy>(), 4096);
assert_eq!(size_of::<HeapLight>(), 8);
```

## Alternative: References

When you don't need ownership transfer, use references:

```rust
// Best: no move at all
fn analyze_state(state: &GameState) -> Analysis {
    // Borrows state, no copying
    compute_analysis(state)
}

// Mutable borrow for in-place modification
fn update_state(state: &mut GameState) {
    state.tick();
}
```

## Pattern: Builder Returns Boxed

```rust
impl LargeConfig {
    pub fn builder() -> ConfigBuilder {
        ConfigBuilder::default()
    }
}

impl ConfigBuilder {
    // Return boxed to avoid large move
    pub fn build(self) -> Box<LargeConfig> {
        Box::new(LargeConfig {
            // ... fields from builder
        })
    }
}
```

## Profile First

Don't prematurely optimize. Use tools to identify if moves are actually a bottleneck:

```rust
// Check type sizes
println!("Size of GameState: {}", std::mem::size_of::<GameState>());

// Profile with cargo flamegraph or perf to find hot memcpys
```

## See Also

- [own-copy-small](./own.md#own-copy-small) - Cheap types should be Copy
- [mem-box-large-variant](./mem.md#mem-box-large-variant) - Boxing enum variants
- [perf-profile-first](./perf.md#perf-profile-first) - Measure before optimizing

---

<a id="own-mutex-interior"></a>

<!-- rule: own-mutex-interior -->

# own-mutex-interior

> Use `Mutex<T>` for interior mutability across threads

## Why It Matters

When you need shared mutable state across threads, `Mutex<T>` provides safe interior mutability with synchronization. Unlike `RefCell`, `Mutex` is `Send + Sync` and uses OS-level locking to ensure only one thread can access the data at a time.

## Bad

```rust
use std::cell::RefCell;
use std::sync::Arc;

// RefCell is !Sync - this won't compile
let shared = Arc::new(RefCell::new(vec![]));

// ERROR: RefCell cannot be shared between threads safely
std::thread::spawn({
    let shared = shared.clone();
    move || shared.borrow_mut().push(1)
});
```

## Good

```rust
use std::sync::{Arc, Mutex};

let shared = Arc::new(Mutex::new(vec![]));

let handles: Vec<_> = (0..10).map(|i| {
    let shared = shared.clone();
    std::thread::spawn(move || {
        let mut data = shared.lock().unwrap();
        data.push(i);
    })
}).collect();

for handle in handles {
    handle.join().unwrap();
}

println!("{:?}", shared.lock().unwrap()); // All values present
```

## Mutex Poisoning

If a thread panics while holding a lock, the mutex becomes "poisoned":

```rust
use std::sync::{Arc, Mutex};

let mutex = Arc::new(Mutex::new(0));

// Handle poisoning gracefully
match mutex.lock() {
    Ok(guard) => println!("Value: {}", *guard),
    Err(poisoned) => {
        // Recover the data anyway
        let guard = poisoned.into_inner();
        println!("Recovered value: {}", *guard);
    }
}

// Or ignore poisoning (use with caution)
let guard = mutex.lock().unwrap_or_else(|e| e.into_inner());
```

## Consider parking_lot::Mutex

`parking_lot::Mutex` is a popular alternative with a different API:

```rust
use parking_lot::Mutex;
use std::sync::Arc;

let shared = Arc::new(Mutex::new(vec![]));

// No poisoning, no Result to unwrap
let mut data = shared.lock();
data.push(42);
// Lock automatically released when guard drops
```

How it differs from `std::sync::Mutex`:
- No poisoning: `lock()` returns the guard directly instead of a `LockResult`, so it is not a drop-in replacement; call sites change
- Its raw lock is one byte. `std`'s size depends on platform, toolchain, and `T` (for example, `size_of::<std::sync::Mutex<()>>()` is 8 on Linux x86_64 today), so measure with `size_of` on your targets instead of assuming
- Eventual fairness, plus `MutexGuard::unlock_fair` when you need a strict hand-off
- Performance under contention differs by platform and workload; `std` has used futex-based locks on Linux since Rust 1.62. Benchmark before switching for speed alone

## When to Use What

| Type | Threading | Overhead | Use Case |
|------|-----------|----------|----------|
| `RefCell<T>` | Single | Minimal | Interior mutability, same thread |
| `Mutex<T>` | Multi | Locking | Shared mutable state across threads |
| `RwLock<T>` | Multi | Locking | Many readers, few writers |
| `parking_lot::Mutex` | Multi | Locking | No poisoning, `lock()` returns the guard directly |

## See Also

- [own-rwlock-readers](./own.md#own-rwlock-readers) - When reads dominate writes
- [own-refcell-interior](./own.md#own-refcell-interior) - Single-threaded alternative
- [async-no-lock-await](./async.md#async-no-lock-await) - Avoiding locks across await points
- [conc-atomic-ordering](./conc.md#conc-atomic-ordering) - Lock-free alternative for simple state

---

<a id="own-rc-single-thread"></a>

<!-- rule: own-rc-single-thread -->

# own-rc-single-thread

> Use `Rc<T>` for shared ownership in single-threaded contexts

## Why It Matters

`Rc<T>` (Reference Counted) provides shared ownership without the atomic overhead of `Arc<T>`. In single-threaded code, `Rc` is faster because it uses non-atomic reference counting. Using `Arc` when you don't need thread-safety wastes CPU cycles on unnecessary synchronization.

## Bad

```rust
use std::sync::Arc;

// Single-threaded application using Arc unnecessarily
fn build_tree() -> Arc<Node> {
    let root = Arc::new(Node::new("root"));
    let child1 = Arc::new(Node::new("child1"));
    let child2 = Arc::new(Node::new("child2"));
    
    // All in same thread, but paying atomic overhead
    root.add_child(child1.clone());
    root.add_child(child2.clone());
    root
}
```

Atomic operations have measurable overhead even without contention.

## Good

```rust
use std::rc::Rc;

// Single-threaded: use Rc for zero atomic overhead
fn build_tree() -> Rc<Node> {
    let root = Rc::new(Node::new("root"));
    let child1 = Rc::new(Node::new("child1"));
    let child2 = Rc::new(Node::new("child2"));
    
    root.add_child(child1.clone());
    root.add_child(child2.clone());
    root
}

// Compiler enforces single-thread: Rc is !Send + !Sync
// Attempting to send across threads = compile error
```

## Decision Guide

| Scenario | Use |
|----------|-----|
| Single-threaded, shared ownership | `Rc<T>` |
| Multi-threaded, shared ownership | `Arc<T>` |
| Single owner | Plain ownership or `Box<T>`; add `Rc` only when a second owner actually appears |
| Library type that callers may share across threads | `Arc<T>` (an `Rc` field would make your type `!Send`/`!Sync`) |
| Library type that is single-threaded by design | `Rc<T>` is fine; document that the type is `!Send` |

## Breaking Cycles with Weak

`Rc` never frees a value caught in a reference cycle — the strong count never reaches zero, so it leaks. Use `Weak<T>` for back-references (a child pointing at its parent): a `Weak` does not keep the value alive and is upgraded to an `Rc` only when needed.

```rust
use std::rc::{Rc, Weak};
use std::cell::RefCell;

struct Node {
    parent: RefCell<Weak<Node>>,        // back-reference: does not own the parent
    children: RefCell<Vec<Rc<Node>>>,
}

let parent = Rc::new(Node {
    parent: RefCell::new(Weak::new()),
    children: RefCell::new(vec![]),
});
let child = Rc::new(Node {
    parent: RefCell::new(Rc::downgrade(&parent)),
    children: RefCell::new(vec![]),
});
parent.children.borrow_mut().push(Rc::clone(&child));

// upgrade() yields Option<Rc<Node>> — None once the parent is dropped
let _maybe_parent: Option<Rc<Node>> = child.parent.borrow().upgrade();
```

## Key Points

- Prefer `Rc::clone(&x)` to `x.clone()`: it makes the cheap refcount bump explicit and visually distinct from a deep clone.
- `Rc<T>` gives shared *immutable* access; pair it with `RefCell<T>` (`Rc<RefCell<T>>`) for shared mutability in single-threaded code.
- `Rc::strong_count(&x)` / `Rc::weak_count(&x)` inspect the counts — handy in tests.
- `Rc` is `!Send` and `!Sync`, so the compiler rejects sending it across threads; switch to `Arc` (with `Mutex`/`RwLock`) at a thread boundary.

## See Also

- [own-arc-shared](./own.md#own-arc-shared) - When you need thread-safe sharing
- [own-refcell-interior](./own.md#own-refcell-interior) - Combining Rc with interior mutability
- [conc-thread-local](./conc.md#conc-thread-local) - Per-thread state in single-threaded-style code
- [mem-drop-order](./mem.md#mem-drop-order) - Drop order matters for cyclic/`Weak` structures
- [api-types-send](api.md#api-types-send) - Make public types and futures Send

---

<a id="own-refcell-interior"></a>

<!-- rule: own-refcell-interior -->

# own-refcell-interior

> Use `RefCell<T>` for interior mutability in single-threaded code

## Why It Matters

Rust's borrow checker enforces rules at compile time, but sometimes you need to mutate data through a shared reference. `RefCell<T>` moves borrow checking to runtime, allowing mutation through `&self`. This is essential for patterns like caches, lazy initialization, and observer patterns where compile-time borrowing is too restrictive.

## Bad

```rust
struct Cache {
    // Requires &mut self to update, breaking shared reference patterns
    data: HashMap<String, String>,
}

impl Cache {
    fn get_or_compute(&mut self, key: &str) -> &str {
        // Caller needs &mut Cache, can't share cache reference
        if !self.data.contains_key(key) {
            self.data.insert(key.to_string(), expensive_compute(key));
        }
        &self.data[key]
    }
}
```

This forces exclusive access even for logically shared operations.

## Good

```rust
use std::cell::RefCell;
use std::collections::HashMap;

struct Cache {
    data: RefCell<HashMap<String, String>>,
}

fn expensive_compute(key: &str) -> String { key.to_uppercase() }

impl Cache {
    fn new() -> Self {
        Cache { data: RefCell::new(HashMap::new()) }
    }

    fn get_or_compute(&self, key: &str) -> String {
        // Can mutate through &self
        let mut data = self.data.borrow_mut();
        if !data.contains_key(key) {
            data.insert(key.to_string(), expensive_compute(key));
        }
        data[key].clone()
    }
}

fn main() {
    // Multiple references can coexist
    let cache = Cache::new();
    let ref1 = &cache;
    let ref2 = &cache;
    ref1.get_or_compute("key1");
    ref2.get_or_compute("key2");
}
```

## Common Pattern: Rc<RefCell<T>>

```rust
use std::rc::Rc;
use std::cell::RefCell;

struct AppState { count: i32 }
impl AppState {
    fn increment(&mut self) { self.count += 1; }
    fn decrement(&mut self) { self.count -= 1; }
}

// Shared mutable state in single-threaded code
type SharedState = Rc<RefCell<AppState>>;

fn create_handlers(state: SharedState) -> Vec<Box<dyn Fn()>> {
    vec![
        Box::new({
            let state = state.clone();
            move || state.borrow_mut().increment()
        }),
        Box::new({
            let state = state.clone();
            move || state.borrow_mut().decrement()
        }),
    ]
}
```

## Runtime Panics

`RefCell` panics if you violate borrowing rules at runtime:

```rust
use std::cell::RefCell;

let cell = RefCell::new(5);
let borrow1 = cell.borrow();
let borrow2 = cell.borrow_mut(); // PANIC: already borrowed
```

Use `try_borrow()` and `try_borrow_mut()` for fallible borrowing.

## Cell for Copy Types

For simple `Copy` values, `Cell<T>` is lighter than `RefCell<T>` — no runtime borrow flags, no panics. You `get()`/`set()`/`replace()` the value instead of borrowing it:

```rust
use std::cell::Cell;

struct Counter {
    count: Cell<u32>,
}

impl Counter {
    fn bump(&self) {
        self.count.set(self.count.get() + 1); // mutate through &self; no borrow-tracking panics (the `+ 1` can still overflow)
    }
}
```

## See Also

- [own-rc-single-thread](./own.md#own-rc-single-thread) - Combining with Rc for shared ownership
- [own-mutex-interior](./own.md#own-mutex-interior) - Thread-safe alternative
- [conc-thread-local](./conc.md#conc-thread-local) - `thread_local!` with `Cell`/`RefCell` for per-thread state

---

<a id="own-rwlock-readers"></a>

<!-- rule: own-rwlock-readers -->

# own-rwlock-readers

> Use `RwLock<T>` when reads significantly outnumber writes

## Why It Matters

`Mutex<T>` allows only one thread to access data at a time, even for reads. `RwLock<T>` allows multiple concurrent readers OR one exclusive writer. For read-heavy workloads, this dramatically improves throughput by eliminating unnecessary serialization of read operations.

## Bad

```rust
use std::sync::{Arc, Mutex};

// Configuration rarely changes but is read constantly
let config = Arc::new(Mutex::new(Config::load()));

// Every read blocks other reads unnecessarily
fn get_setting(config: &Mutex<Config>, key: &str) -> String {
    let guard = config.lock().unwrap();
    guard.get(key).to_string()
}

// 100 threads reading = serialized, one at a time
```

## Good

```rust
use std::sync::{Arc, RwLock};

// Multiple readers can proceed concurrently
let config = Arc::new(RwLock::new(Config::load()));

fn get_setting(config: &RwLock<Config>, key: &str) -> String {
    let guard = config.read().unwrap(); // Multiple threads can hold read lock
    guard.get(key).to_string()
}

fn update_setting(config: &RwLock<Config>, key: &str, value: &str) {
    let mut guard = config.write().unwrap(); // Exclusive access for writes
    guard.set(key, value);
}

// 100 threads reading = parallel execution
```

## parking_lot::RwLock

Prefer `parking_lot::RwLock` for better performance:

```rust
use parking_lot::RwLock;
use std::sync::Arc;

let data = Arc::new(RwLock::new(HashMap::new()));

// Read - no unwrap needed
let value = data.read().get("key").cloned();

// Write
data.write().insert("key".to_string(), "value".to_string());

// Upgradeable read lock (unique to parking_lot)
let upgradeable = data.upgradable_read();
if upgradeable.get("key").is_none() {
    let mut write = parking_lot::RwLockUpgradableReadGuard::upgrade(upgradeable);
    write.insert("key".to_string(), "default".to_string());
}
```

## When RwLock Hurts

RwLock has overhead for tracking readers. It can be slower than Mutex when:

| Scenario | Better Choice |
|----------|---------------|
| Writes are frequent (>20% of operations) | `Mutex` |
| Lock held very briefly | `Mutex` |
| Single-threaded | `RefCell` |
| Reads dominate, lock held longer | `RwLock` |

## Fairness and Write Starvation

`std::sync::RwLock` does not promise a priority policy; it depends on the OS implementation. A steady stream of readers may starve a waiting writer on some platforms, and a waiting writer may block new readers on others. `parking_lot::RwLock` documents a task-fair policy that avoids both reader and writer starvation. If fairness matters, pick a lock that documents the policy you need.

## Downgrading a Write Lock

`RwLockWriteGuard::downgrade` (stable since Rust 1.92) turns a write guard into a read guard atomically, so no other writer can get in between. This is about atomicity, not fairness. It lets you publish a value and then keep reading it without a window where another writer can change it:

```rust
use std::sync::{RwLock, RwLockWriteGuard};

fn refresh_and_read(lock: &RwLock<Vec<u32>>) -> usize {
    let mut writer = lock.write().expect("lock poisoned");
    writer.push(42);
    // atomically become a reader: other readers may now enter, writers may not
    let reader = RwLockWriteGuard::downgrade(writer);
    reader.len()
}
```

## Real-World Pattern: Cached Computation

```rust
use parking_lot::RwLock;
use std::sync::Arc;

struct CachedData {
    cache: RwLock<Option<ExpensiveResult>>,
}

impl CachedData {
    fn get(&self) -> ExpensiveResult {
        // Fast path: read lock
        if let Some(cached) = self.cache.read().as_ref() {
            return cached.clone();
        }
        
        // Slow path: compute and cache
        let result = compute_expensive();
        *self.cache.write() = Some(result.clone());
        result
    }
}
```

## See Also

- [own-mutex-interior](./own.md#own-mutex-interior) - When writes are frequent
- [async-no-lock-await](./async.md#async-no-lock-await) - RwLock in async contexts

---

<a id="own-slice-over-vec"></a>

<!-- rule: own-slice-over-vec -->

# own-slice-over-vec

> Take `&[T]`, `&str`, and `&Path` in parameters, not `&Vec<T>`, `&String`, or `&PathBuf`

## Why It Matters

`&[T]` accepts slices from arrays, vectors, and sub-ranges; `&str` accepts `String`, literals, and substrings. `&Vec<T>` and `&String` accept only the owned type, which forces callers to allocate (`arr.to_vec()`, `"x".to_string()`) just to call you. Deref coercion turns `&Vec<T>` into `&[T]` and `&String` into `&str` for free, so the slice form costs callers nothing.

## Bad

```rust
// Only accepts &Vec
fn sum(numbers: &Vec<i32>) -> i32 {
    numbers.iter().sum()
}

// Only accepts &String
fn greet(name: &String) {
    println!("Hello, {}", name);
}

// Same for &mut
fn double(numbers: &mut Vec<i32>) {
    for n in numbers.iter_mut() {
        *n *= 2;
    }
}

// Callers must allocate or are rejected:
// sum(&[1, 2, 3]);       // ERROR: expected &Vec<i32>
// greet("world");        // ERROR: expected &String
```

## Good

```rust
use std::path::{Path, PathBuf};

fn sum(numbers: &[i32]) -> i32 {
    numbers.iter().sum()
}

fn greet(name: &str) {
    println!("Hello, {}", name);
}

fn double(numbers: &mut [i32]) {
    for n in numbers.iter_mut() {
        *n *= 2;
    }
}

// Paths: &Path accepts &PathBuf via deref coercion
fn read_config(path: &Path) -> usize {
    path.as_os_str().len()
}

fn main() {
    let vec = vec![1, 2, 3];
    let arr = [4, 5, 6];
    sum(&vec);          // &Vec<i32> coerces to &[i32]
    sum(&arr);          // array
    sum(&vec[0..2]);    // sub-slice

    let string = String::from("Alice");
    greet(&string);     // &String coerces to &str
    greet("Bob");       // literal

    let mut nums = vec![1, 2, 3];
    double(&mut nums);

    read_config(&PathBuf::from("app.toml"));
    read_config(Path::new("app.toml"));
}
```

The same swap applies to other owned wrappers:

| Instead of | Take |
|------------|------|
| `&Vec<T>` | `&[T]` |
| `&String` | `&str` |
| `&PathBuf` | `&Path` |
| `&OsString` | `&OsStr` |
| `&Box<T>` | `&T` |

Clippy's `ptr_arg` lint (on by default) flags these:

```toml
[lints.clippy]
ptr_arg = "warn"
```

## Generic Inputs

Use `AsRef` when callers hold many types (`&str`, `String`, `&Path`, `Vec<u8>`) and you want to accept all of them.

```rust
use std::path::Path;

fn process(input: impl AsRef<str>) -> usize {
    input.as_ref().len()
}

fn checksum(data: impl AsRef<[u8]>) -> u32 {
    data.as_ref().iter().map(|&b| u32::from(b)).sum()
}

fn open(path: impl AsRef<Path>) -> bool {
    path.as_ref().exists()
}
```

## When to Take the Owned Type

Take `&Vec<T>`/`&String` only for methods slices lack (`capacity`, `push`). Take the owned value itself when you store it.

```rust
fn might_grow(v: &mut Vec<i32>) {
    v.push(42);  // Slices can't push
}

struct Logger {
    prefix: String,  // Needs to own the string
}

impl Logger {
    // Caller decides to clone or move
    fn new(prefix: String) -> Self {
        Self { prefix }
    }

    // Or accept anything convertible
    fn with_prefix(prefix: impl Into<String>) -> Self {
        Self { prefix: prefix.into() }
    }
}
```

## See Also

- [api-impl-asref](api.md#api-impl-asref) - Accept `impl AsRef<T>` for maximum flexibility
- [own-borrow-over-clone](own.md#own-borrow-over-clone) - Prefer borrowing over cloning
- [api-impl-rangebounds](api.md#api-impl-rangebounds) - Accept impl RangeBounds for ranges
