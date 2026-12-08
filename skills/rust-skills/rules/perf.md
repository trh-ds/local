# `perf-` rules

Each section below is one rule; its id is the anchor (`#<rule-id>`).

---

<a id="perf-ahash"></a>

<!-- rule: perf-ahash -->

# perf-ahash

> Use a faster hasher (`ahash` / `FxHashMap`) when DoS resistance is not needed

## Why It Matters

Rust's default `HashMap` uses SipHash-1-3, which is DoS-resistant (hash flooding attacks on external input are not viable) but roughly 2–4× slower than non-cryptographic hashers on typical integer and short-string keys. For internal maps keyed by compiler-generated IDs, integer handles, or other trusted data, switching to a faster hasher can meaningfully reduce CPU time in hot map-heavy code. The wrong choice here is a security bug, not just a performance one — never use a non-DoS-resistant hasher for maps keyed by untrusted external input (user-supplied strings, network data, file paths from untrusted sources).

## Bad

```rust
use std::collections::HashMap;

// Using the default SipHash hasher for compiler-internal integer keys —
// DoS resistance is wasted cost here.
fn build_id_map(ids: &[(u32, String)]) -> HashMap<u32, String> {
    ids.iter().cloned().collect()
}
```

## Good

```rust
// ahash: randomized seed per process, DoS-resistant, ~2x faster than SipHash.
// Good default replacement for most use cases.
use ahash::AHashMap;

fn build_id_map_ahash(ids: &[(u32, String)]) -> AHashMap<u32, String> {
    ids.iter().cloned().collect()
}

// FxHashMap (rustc-hash): fastest option, but uses a predictable hash function.
// Only for trusted integer or pointer keys where hash flooding is not a concern
// (e.g., compiler internals, in-process caches keyed by integer IDs).
use rustc_hash::FxHashMap;

type NodeMap<V> = FxHashMap<u32, V>;

fn build_node_map(nodes: &[(u32, String)]) -> NodeMap<String> {
    let mut map = NodeMap::with_capacity_and_hasher(
        nodes.len(),
        Default::default(),
    );
    map.extend(nodes.iter().cloned());
    map
}

// Convenient type aliases to avoid repeating the hasher parameter
use std::collections::HashMap;
use rustc_hash::FxBuildHasher;

type FastMap<K, V> = HashMap<K, V, FxBuildHasher>;

fn fast_map_example() -> FastMap<u32, u64> {
    FastMap::with_capacity_and_hasher(64, FxBuildHasher)
}
```

## Hasher Selection Guide

| Hasher | Crate | DoS-resistant | Speed | Use when |
|--------|-------|--------------|-------|----------|
| `SipHash-1-3` | std (default) | Yes | Baseline | Keys from untrusted external input |
| `ahash` | `ahash` | Yes (randomized) | ~2× faster | General-purpose replacement; safe default upgrade |
| `FxHash` | `rustc-hash` | No | Fastest | Trusted integer/pointer keys, compiler internals |
| `gxhash` | `gxhash` | Optional | Very fast (SIMD) | Throughput-critical, homogeneous key types |

## Key Points

- **Profile first**: switch hashers only after confirming map operations appear in profiler output.
- `ahash::AHashMap` is a drop-in replacement for `HashMap` and is the safest upgrade — it uses a random per-process seed.
- `FxHashMap` is what rustc uses internally; it is predictable, so never expose it to externally-supplied keys.
- Pass `with_capacity` when the final size is known — it applies regardless of hasher choice.

## See Also

- [perf-entry-api](perf.md#perf-entry-api) - avoid redundant lookups with the entry API
- [perf-profile-first](perf.md#perf-profile-first) - profile before optimizing
- [mem-with-capacity](mem.md#mem-with-capacity) - pre-allocate collections when size is known

---

<a id="perf-black-box-bench"></a>

<!-- rule: perf-black-box-bench -->

# perf-black-box-bench

> Use black_box in benchmarks

## Why It Matters

The compiler aggressively optimizes code, potentially eliminating computations whose results aren't used. In benchmarks, this can lead to measuring nothing instead of the actual code. `std::hint::black_box()` prevents the compiler from optimizing away values, ensuring accurate measurements.

## Bad

```rust
use criterion::{criterion_group, criterion_main, Criterion};
use std::hint::black_box;

fn benchmark_bad(c: &mut Criterion) {
    c.bench_function("compute", |b| {
        b.iter(|| {
            let result = expensive_computation(42);
            // Result unused - compiler may eliminate the call!
        });
    });
}

fn benchmark_also_bad(c: &mut Criterion) {
    let input = 42;  // Constant - compiler may precompute
    
    c.bench_function("compute", |b| {
        b.iter(|| {
            expensive_computation(input)
            // Return value may still be optimized away
        });
    });
}
```

## Good

```rust
use criterion::{criterion_group, criterion_main, Criterion};
use std::hint::black_box;

fn benchmark_good(c: &mut Criterion) {
    c.bench_function("compute", |b| {
        b.iter(|| {
            // black_box on input prevents constant folding
            let result = expensive_computation(black_box(42));
            // black_box on output prevents dead code elimination
            black_box(result)
        });
    });
}

// Or simpler with Criterion's built-in support
fn benchmark_simpler(c: &mut Criterion) {
    c.bench_function("compute", |b| {
        b.iter(|| expensive_computation(black_box(42)))
    });
}
```

## What black_box Does

| Without black_box | With black_box |
|-------------------|----------------|
| Input may be constant-folded | Input treated as unknown |
| Result may be eliminated | Result must be computed |
| Loops may be optimized away | Each iteration runs |
| Functions may be inlined | Call semantics preserved |

## Standard Library Usage

```rust
use std::hint::black_box;

fn main() {
    // In std since Rust 1.66
    let result = black_box(compute_something(black_box(input)));
}
```

## Criterion's black_box

Older Criterion versions re-export `black_box`; current versions deprecate `criterion::black_box` in favor of `std::hint::black_box`. Import it from `std::hint` so the code works with every version:

```rust
use std::hint::black_box;
```

## Pattern: Benchmark with Setup

```rust
fn benchmark_with_setup(c: &mut Criterion) {
    c.bench_function("process_data", |b| {
        // Setup outside iter - not measured
        let data = generate_test_data(1000);
        
        b.iter(|| {
            // black_box the input reference
            let result = process(black_box(&data));
            black_box(result)
        });
    });
}
```

## Pattern: Benchmark Multiple Inputs

```rust
fn benchmark_sizes(c: &mut Criterion) {
    let mut group = c.benchmark_group("scaling");
    
    for size in [100, 1000, 10000] {
        let data = generate_data(size);
        
        group.bench_with_input(
            BenchmarkId::from_parameter(size),
            &data,
            |b, data| {
                b.iter(|| process(black_box(data)))
            },
        );
    }
    group.finish();
}
```

## Common Mistakes

```rust
// WRONG: black_box inside loop does nothing useful
for _ in 0..1000 {
    black_box(());  // Doesn't help
    compute();
}

// RIGHT: black_box the computation result
for _ in 0..1000 {
    black_box(compute());
}

// WRONG: Only blocking output, not input
let x = 42;  // Constant, may be optimized
black_box(expensive(x));

// RIGHT: Block both
black_box(expensive(black_box(42)));
```

## See Also

- [test-criterion-bench](./test.md#test-criterion-bench) - Using Criterion
- [perf-profile-first](./perf.md#perf-profile-first) - Profile before optimize
- [perf-release-profile](./perf.md#perf-release-profile) - Release settings

---

<a id="perf-chain-avoid"></a>

<!-- rule: perf-chain-avoid -->

# perf-chain-avoid

> Use a single iterator or an explicit loop in hot loops; `chain` adds a branch per item

## Why It Matters

`Iterator::chain()` adds overhead for checking which iterator is active on every `.next()` call. In hot loops, this branch prediction overhead can impact performance. For performance-critical code, prefer single iterators or pre-combined collections.

## Bad

```rust
// Chain in hot inner loop
fn process_hot_path(a: &[i32], b: &[i32]) -> i64 {
    let mut sum = 0i64;
    
    // Called millions of times
    for _ in 0..1_000_000 {
        for x in a.iter().chain(b.iter()) {  // Branch every iteration
            sum += *x as i64;
        }
    }
    sum
}

// Chaining multiple small slices in tight loop
fn combine_results(parts: &[&[u8]]) -> Vec<u8> {
    let mut result = Vec::new();
    for part in parts {
        for byte in std::iter::once(&0u8).chain(part.iter()) {
            result.push(*byte);
        }
    }
    result
}
```

## Good

```rust
// Separate loops - branch-free inner loops
fn process_hot_path(a: &[i32], b: &[i32]) -> i64 {
    let mut sum = 0i64;
    
    for _ in 0..1_000_000 {
        for x in a {
            sum += *x as i64;
        }
        for x in b {
            sum += *x as i64;
        }
    }
    sum
}

// Pre-combine outside hot loop
fn combine_results(parts: &[&[u8]]) -> Vec<u8> {
    let mut result = Vec::new();
    for part in parts {
        result.push(0u8);
        result.extend_from_slice(part);
    }
    result
}
```

## When Chain Is Fine

Chain is perfectly acceptable when:

```rust
// One-time iteration, not in hot path
fn collect_all(a: Vec<i32>, b: Vec<i32>) -> Vec<i32> {
    a.into_iter().chain(b).collect()
}

// Lazy evaluation with short-circuit
fn find_in_either<'a>(a: &'a [Item], b: &'a [Item], target: i32) -> Option<&'a Item> {
    a.iter().chain(b.iter()).find(|x| x.id == target)
}

// Small number of elements
fn get_prefixes() -> impl Iterator<Item = &'static str> {
    ["Mr.", "Mrs.", "Dr."].iter().copied()
        .chain(["Prof."].iter().copied())
}
```

## Alternative Patterns

### Pre-allocate and Extend

```rust
fn merge_slices(slices: &[&[i32]]) -> Vec<i32> {
    let total: usize = slices.iter().map(|s| s.len()).sum();
    let mut result = Vec::with_capacity(total);
    for slice in slices {
        result.extend_from_slice(slice);
    }
    result
}
```

### Use append for Vecs

```rust
fn combine_vecs(mut a: Vec<i32>, mut b: Vec<i32>) -> Vec<i32> {
    a.append(&mut b);  // Moves elements, no reallocation if a has capacity
    a
}
```

### Flatten Instead of Chain

```rust
// Instead of: a.iter().chain(b.iter()).chain(c.iter())
let all = [a, b, c];
for item in all.iter().flat_map(|slice| slice.iter()) {
    process(item);
}
```

## Performance Impact

| Pattern | Per-Item Overhead |
|---------|-------------------|
| Single iterator | None |
| `chain(a, b)` | 1 branch per item |
| `chain(a, b, c)` | 2 branches per item |
| Nested chains | Compounds |
| Separate loops | None (but code duplication) |

## See Also

- [perf-iter-over-index](./perf.md#perf-iter-over-index) - Prefer iterators
- [perf-extend-batch](./perf.md#perf-extend-batch) - Batch insertions
- [opt-cache-friendly](./opt.md#opt-cache-friendly) - Cache-friendly patterns

---

<a id="perf-collect-into"></a>

<!-- rule: perf-collect-into -->

# perf-collect-into

> Use collect_into for reusing containers

## Why It Matters

`collect_into()` allows collecting iterator results into an existing collection, reusing its allocation. This avoids the allocation that `collect()` would make for a new collection.

> **Note:** `collect_into` is currently **nightly-only** (requires `#![feature(iter_collect_into)]`, tracking issue [#94780](https://github.com/rust-lang/rust/issues/94780)). On stable Rust, use `extend()` instead — see the Stable Alternative section below.

## Bad

```rust
// Allocates new Vec each time
fn process_batches(batches: Vec<Vec<i32>>) -> Vec<Vec<i32>> {
    batches.into_iter()
        .map(|batch| {
            batch.into_iter()
                .filter(|x| *x > 0)
                .collect::<Vec<_>>()  // New allocation per batch
        })
        .collect()
}

// Can't reuse cleared buffer
fn filter_loop(data: &[Vec<i32>]) {
    for batch in data {
        let filtered: Vec<_> = batch.iter()
            .filter(|&&x| x > 0)
            .copied()
            .collect();  // New allocation each iteration
        process(&filtered);
    }
}
```

## Good (Stable: extend)

```rust
// Stable approach: reuse buffer with extend
fn filter_loop(data: &[Vec<i32>]) {
    let mut buffer = Vec::new();
    
    for batch in data {
        buffer.clear();  // Keep allocation
        buffer.extend(
            batch.iter()
                .filter(|&&x| x > 0)
                .copied()
        );
        process(&buffer);
    }
}
```

## Nightly: collect_into

```rust
#![feature(iter_collect_into)]

// Reuse buffer with collect_into (nightly only)
fn filter_loop_nightly(data: &[Vec<i32>]) {
    let mut buffer = Vec::new();
    
    for batch in data {
        buffer.clear();  // Keep allocation
        batch.iter()
            .filter(|&&x| x > 0)
            .copied()
            .collect_into(&mut buffer);
        process(&buffer);
    }
}

```

## Stable Alternative: extend

On stable Rust, `extend()` is equivalent and idiomatic:

```rust
fn reuse_buffer(data: &[Vec<i32>]) {
    let mut buffer = Vec::new();
    
    for batch in data {
        buffer.clear();
        buffer.extend(batch.iter().filter(|&&x| x > 0).copied());
        process(&buffer);
    }
}
```

## Pattern: Transform and Reuse

```rust
fn transform_batches(batches: &[Vec<RawData>]) -> Vec<ProcessedData> {
    let mut temp = Vec::new();
    let mut all_results = Vec::new();
    
    for batch in batches {
        temp.clear();
        batch.iter()
            .map(ProcessedData::from)
            .collect_into(&mut temp);
        
        // Process temp, append to results
        all_results.extend(temp.drain(..).filter(|p| p.is_valid()));
    }
    
    all_results
}
```

## Supported Collections

`collect_into()` works with any type implementing `Extend`:

```rust
use std::collections::{HashSet, HashMap, VecDeque};

let mut vec = Vec::new();
let mut set = HashSet::new();
let mut deque = VecDeque::new();

(0..10).collect_into(&mut vec);
(0..10).collect_into(&mut set);
(0..10).collect_into(&mut deque);
```

## Comparison

| Method | Allocation | Buffer Reuse |
|--------|------------|--------------|
| `.collect()` | New each time | No |
| `.collect_into(&mut buf)` | Reuses buffer | Yes |
| `buf.extend(iter)` | Reuses buffer | Yes |

## See Also

- [perf-drain-reuse](./perf.md#perf-drain-reuse) - Drain for reuse
- [mem-reuse-collections](./mem.md#mem-reuse-collections) - Collection reuse
- [perf-extend-batch](./perf.md#perf-extend-batch) - Batch extensions

---

<a id="perf-collect-once"></a>

<!-- rule: perf-collect-once -->

# perf-collect-once

> Chain iterator adapters and collect once at the end, or not at all

## Why It Matters

Each `.collect()` allocates a new collection and ends the lazy pipeline, so a chain with intermediate collections costs extra memory, extra passes, and lost short-circuiting. Keep the chain lazy and collect only at the end.

## Bad

```rust
// Three allocations, three passes
fn process_users(users: Vec<User>) -> Vec<String> {
    let active: Vec<_> = users.into_iter()
        .filter(|u| u.is_active)
        .collect();

    let verified: Vec<_> = active.into_iter()
        .filter(|u| u.is_verified)
        .collect();

    verified.into_iter()
        .map(|u| u.name)
        .collect()
}

// Collecting just to count, check, or sum
fn count_valid(items: &[Item]) -> usize {
    items.iter()
        .filter(|i| i.is_valid())
        .collect::<Vec<_>>()  // Unnecessary!
        .len()
}
```

## Good

```rust
struct User { is_active: bool, is_verified: bool, name: String }
struct Item { value: i64, valid: bool }
impl Item {
    fn is_valid(&self) -> bool { self.valid }
}

// One allocation, one pass
fn process_users(users: Vec<User>) -> Vec<String> {
    users.into_iter()
        .filter(|u| u.is_active)
        .filter(|u| u.is_verified)
        .map(|u| u.name)
        .collect()
}

// No allocation needed
fn count_valid(items: &[Item]) -> usize {
    items.iter().filter(|i| i.is_valid()).count()
}

// Short-circuits, no allocation
fn has_valid_items(items: &[Item]) -> bool {
    items.iter().any(|i| i.is_valid())
}

fn sum_valid(items: &[Item]) -> i64 {
    items.iter().filter(|i| i.is_valid()).map(|i| i.value).sum()
}
```

## Methods That Avoid Collecting

| Instead of collecting to... | Use |
|-----------------------------|-----|
| Check if empty / get first | `.next()` or `.next().is_some()` |
| Check if any / all match | `.any(pred)` / `.all(pred)` |
| Find first match | `.find(pred)` |
| Count elements | `.count()` |
| Sum elements | `.sum()` |
| Get last | `.last()` |

## Pattern: Deferred Collection

Return the iterator and let the caller decide.

```rust
struct RawData { ok: bool }
struct ProcessedData;
impl From<RawData> for ProcessedData {
    fn from(_: RawData) -> Self { ProcessedData }
}

fn prepare_data(raw: Vec<RawData>) -> impl Iterator<Item = ProcessedData> {
    raw.into_iter()
        .filter(|d| d.ok)
        .map(ProcessedData::from)
}
```

## When Intermediate Collection Is Needed

```rust
// Iterating more than once
let items: Vec<_> = data.iter()
    .filter(|x| x.is_valid())
    .collect();
let count = items.len();
for item in &items {
    process(item);
}

// Sorting or random access (needs a concrete collection)
let mut sorted: Vec<_> = data.iter()
    .filter(|x| x.is_active)
    .collect();
sorted.sort_by_key(|x| x.priority);
```

When you must collect, pre-allocate with `Vec::with_capacity` and `extend`.

## See Also

- [perf-iter-lazy](./perf.md#perf-iter-lazy) - Keep iterators lazy
- [mem-with-capacity](./mem.md#mem-with-capacity) - Pre-allocate collections
- [perf-iter-over-index](./perf.md#perf-iter-over-index) - Iterator patterns

---

<a id="perf-drain-reuse"></a>

<!-- rule: perf-drain-reuse -->

# perf-drain-reuse

> Use drain to reuse allocations

## Why It Matters

`drain()` removes elements from a collection while keeping its allocated capacity. This allows reusing the same allocation across iterations, avoiding repeated allocate/deallocate cycles in loops.

## Bad

```rust
// Allocates new Vec every iteration
fn process_batches(data: Vec<Item>) {
    let mut remaining = data;
    
    while !remaining.is_empty() {
        let batch: Vec<_> = remaining.drain(..100.min(remaining.len())).collect();
        process_batch(batch);
        // remaining keeps its capacity - good
        // but batch allocates new every time - bad
    }
}

// Clears and reallocates
fn reuse_buffer() {
    for _ in 0..1000 {
        let mut buffer = Vec::new();  // Allocates each iteration
        fill_buffer(&mut buffer);
        process(&buffer);
    }
}
```

## Good

```rust
// Reuses allocation with drain
fn process_batches(mut data: Vec<Item>) {
    let mut batch = Vec::with_capacity(100);
    
    while !data.is_empty() {
        batch.extend(data.drain(..100.min(data.len())));
        process_batch(&batch);
        batch.clear();  // Keeps capacity
    }
}

// Reuses buffer across iterations
fn reuse_buffer() {
    let mut buffer = Vec::new();
    
    for _ in 0..1000 {
        buffer.clear();  // Keeps capacity
        fill_buffer(&mut buffer);
        process(&buffer);
    }
}
```

## Drain Methods

| Collection | Method | Behavior |
|------------|--------|----------|
| `Vec<T>` | `.drain(range)` | Remove range, shift remaining |
| `Vec<T>` | `.drain(..)` | Remove all (like clear) |
| `VecDeque<T>` | `.drain(range)` | Remove range |
| `String` | `.drain(range)` | Remove char range |
| `HashMap<K,V>` | `.drain()` | Remove all entries |
| `HashSet<T>` | `.drain()` | Remove all elements |

## Pattern: Batch Processing

```rust
fn process_in_chunks(mut items: Vec<Item>, chunk_size: usize) {
    while !items.is_empty() {
        let chunk: Vec<_> = items.drain(..chunk_size.min(items.len())).collect();
        process_chunk(chunk);
    }
}
```

## Pattern: Transfer Between Collections

```rust
// Move all elements without reallocation
fn transfer_all(src: &mut Vec<Item>, dst: &mut Vec<Item>) {
    dst.extend(src.drain(..));
    // src is now empty but keeps capacity
}

// Move matching elements
fn transfer_matching(src: &mut Vec<Item>, dst: &mut Vec<Item>, predicate: impl Fn(&Item) -> bool) {
    let matching: Vec<_> = src.drain(..).filter(predicate).collect();
    dst.extend(matching);
}
```

## Pattern: HashMap Drain

```rust
use std::collections::HashMap;

fn process_and_clear(map: &mut HashMap<String, Value>) {
    // Process all entries, clearing the map
    for (key, value) in map.drain() {
        process(key, value);
    }
    // map is now empty but keeps capacity
}
```

## drain vs clear vs take

| Operation | Elements | Capacity | Returns |
|-----------|----------|----------|---------|
| `.clear()` | Removed | Kept | Nothing |
| `.drain(..)` | Removed | Kept | Iterator |
| `std::mem::take()` | Moved out | Reset to 0 | Owned collection |

```rust
// clear: just empty
vec.clear();

// drain: empty and iterate
for item in vec.drain(..) {
    process(item);
}

// take: swap with empty, get ownership
let old_vec = std::mem::take(&mut vec);
```

## See Also

- [mem-reuse-collections](./mem.md#mem-reuse-collections) - Reusing collections
- [perf-extend-batch](./perf.md#perf-extend-batch) - Batch insertions
- [mem-with-capacity](./mem.md#mem-with-capacity) - Pre-allocation

---

<a id="perf-entry-api"></a>

<!-- rule: perf-entry-api -->

# perf-entry-api

> Use entry API for map insert-or-update

## Why It Matters

The entry API performs a single lookup for insert-or-update operations. Without it, you lookup twice: once to check existence, once to insert. For `HashMap` and `BTreeMap`, the entry API is both faster and more idiomatic.

## Bad

```rust
use std::collections::HashMap;

// Double lookup: contains_key + insert
fn increment(map: &mut HashMap<String, u32>, key: String) {
    if map.contains_key(&key) {
        *map.get_mut(&key).unwrap() += 1;
    } else {
        map.insert(key, 1);
    }
}

// Double lookup with get + insert
fn get_or_insert(map: &mut HashMap<String, Vec<i32>>, key: String) -> &mut Vec<i32> {
    if !map.contains_key(&key) {
        map.insert(key.clone(), Vec::new());
    }
    map.get_mut(&key).unwrap()
}

// Triple lookup pattern
fn update_or_default(map: &mut HashMap<String, Config>, key: &str, value: i32) {
    match map.get(key) {
        Some(config) => {
            let mut new_config = config.clone();
            new_config.value = value;
            map.insert(key.to_string(), new_config);
        }
        None => {
            map.insert(key.to_string(), Config::default());
        }
    }
}
```

## Good

```rust
use std::collections::HashMap;
use std::collections::hash_map::Entry;

// Single lookup with entry
fn increment(map: &mut HashMap<String, u32>, key: String) {
    *map.entry(key).or_insert(0) += 1;
}

// Single lookup, returns mutable reference
fn get_or_insert(map: &mut HashMap<String, Vec<i32>>, key: String) -> &mut Vec<i32> {
    map.entry(key).or_insert_with(Vec::new)
}

// Single lookup with and_modify
fn update_or_default(map: &mut HashMap<String, Config>, key: String, value: i32) {
    map.entry(key)
        .and_modify(|config| config.value = value)
        .or_insert_with(Config::default);
}
```

## Entry API Methods

| Method | Behavior |
|--------|----------|
| `.or_insert(val)` | Insert `val` if empty |
| `.or_insert_with(f)` | Insert `f()` if empty (lazy) |
| `.or_default()` | Insert `Default::default()` if empty |
| `.and_modify(f)` | Apply `f` if occupied |
| `.or_insert_with_key(f)` | Insert `f(&key)` if empty |

## Pattern: Count Occurrences

```rust
fn word_count(text: &str) -> HashMap<&str, usize> {
    let mut counts = HashMap::new();
    for word in text.split_whitespace() {
        *counts.entry(word).or_insert(0) += 1;
    }
    counts
}
```

## Pattern: Group By

```rust
fn group_by_category(items: Vec<Item>) -> HashMap<Category, Vec<Item>> {
    let mut groups: HashMap<Category, Vec<Item>> = HashMap::new();
    for item in items {
        groups.entry(item.category.clone())
            .or_default()
            .push(item);
    }
    groups
}
```

## Pattern: Complex Entry Logic

```rust
match map.entry(key) {
    Entry::Occupied(mut entry) => {
        let value = entry.get_mut();
        if should_update(value) {
            *value = new_value;
        }
    }
    Entry::Vacant(entry) => {
        entry.insert(default_value);
    }
}
```

## Performance

| Pattern | Lookups | Hash Computations |
|---------|---------|-------------------|
| `contains_key` + `insert` | 2 | 2 |
| `get` + `insert` | 2 | 2 |
| `entry().or_insert()` | 1 | 1 |

## See Also

- [perf-extend-batch](./perf.md#perf-extend-batch) - Batch insertions
- [mem-with-capacity](./mem.md#mem-with-capacity) - Pre-allocate maps
- [perf-drain-reuse](./perf.md#perf-drain-reuse) - Reuse map allocations
- [coll-map-choice](./coll.md#coll-map-choice) - Pick the right map type

---

<a id="perf-extend-batch"></a>

<!-- rule: perf-extend-batch -->

# perf-extend-batch

> Use extend for batch insertions

## Why It Matters

`extend()` can pre-allocate capacity for the incoming elements and insert them in a single operation. Individual `push()` calls may trigger multiple reallocations as the collection grows. For adding multiple elements, `extend()` is both faster and clearer.

## Bad

```rust
// Multiple potential reallocations
fn collect_results(sources: Vec<Source>) -> Vec<Outcome> {
    let mut results = Vec::new();
    
    for source in sources {
        for result in source.get_results() {
            results.push(result);  // May reallocate
        }
    }
    results
}

// Loop with push for known data
fn build_list() -> Vec<i32> {
    let mut list = Vec::new();
    for i in 0..1000 {
        list.push(i);  // Many reallocations
    }
    list
}

// Appending another collection
fn combine(mut a: Vec<i32>, b: Vec<i32>) -> Vec<i32> {
    for item in b {
        a.push(item);
    }
    a
}
```

## Good

```rust
struct Outcome;
struct Source;
impl Source {
    fn get_results(&self) -> Vec<Outcome> { Vec::new() }
}

// Single extend with size hint
fn collect_results(sources: Vec<Source>) -> Vec<Outcome> {
    let mut results = Vec::new();
    
    for source in sources {
        results.extend(source.get_results());
    }
    results
}

// Direct collection from iterator
fn build_list() -> Vec<i32> {
    (0..1000).collect()
}

// Extend for combining
fn combine(mut a: Vec<i32>, b: Vec<i32>) -> Vec<i32> {
    a.extend(b);
    a
}
```

## Extend with Capacity

For best performance, combine with `reserve()`:

```rust
struct Item;

fn merge_all(chunks: Vec<Vec<Item>>) -> Vec<Item> {
    // Calculate total size
    let total: usize = chunks.iter().map(|c| c.len()).sum();
    
    let mut result = Vec::with_capacity(total);
    for chunk in chunks {
        result.extend(chunk);
    }
    result
}
```

## Extend Methods

| Method | Description |
|--------|-------------|
| `.extend(iter)` | Add all elements from iterator |
| `.extend_from_slice(&[T])` | Add from slice (for `Copy` types) |
| `.append(&mut Vec)` | Move all from another Vec |

## Pattern: Building Strings

```rust
// Bad: multiple allocations
fn build_message_push(parts: &[&str]) -> String {
    let mut result = String::new();
    for part in parts {
        result.push_str(part);  // May reallocate
    }
    result
}

// Good: extend with known parts
fn build_message_reserved(parts: &[&str]) -> String {
    let total_len: usize = parts.iter().map(|s| s.len()).sum();
    let mut result = String::with_capacity(total_len);
    for part in parts {
        result.push_str(part);
    }
    result
}

// Better: collect/join
fn build_message_concat(parts: &[&str]) -> String {
    parts.concat()  // or parts.join("")
}
```

## HashMap/HashSet Extend

```rust
use std::collections::{HashMap, HashSet};

struct Item { id: u32 }

// Extend from iterator of tuples
fn merge_maps(mut base: HashMap<String, i32>, other: HashMap<String, i32>) -> HashMap<String, i32> {
    base.extend(other);  // Moves entries from other
    base
}

// Extend from iterator
let items = vec![Item { id: 1 }, Item { id: 2 }];
let mut set = HashSet::new();
set.extend(items.iter().map(|i| i.id));
```

## Performance

| Operation | Allocations | Complexity |
|-----------|-------------|------------|
| N × `push()` | O(log N) | O(N) amortized |
| `extend(iter)` | O(1)* | O(N) |
| `with_capacity` + `extend` | 1 | O(N) |

*When iterator provides accurate `size_hint()`

## See Also

- [mem-with-capacity](./mem.md#mem-with-capacity) - Pre-allocation
- [perf-drain-reuse](./perf.md#perf-drain-reuse) - Reusing allocations
- [mem-reuse-collections](./mem.md#mem-reuse-collections) - Collection reuse

---

<a id="perf-io-buffering"></a>

<!-- rule: perf-io-buffering -->

# perf-io-buffering

> Wrap `Read`/`Write` in `BufReader`/`BufWriter` for many small operations

## Why It Matters

Every unbuffered read or write to a file or socket is a syscall. Calling `read()` byte-by-byte or line-by-line without buffering can issue millions of syscalls per second, each with kernel-transition overhead that dwarfs the actual data transfer. `BufReader` and `BufWriter` batch those operations into large internal buffer reads and writes, cutting syscall count by orders of magnitude. This is one of the highest-impact, lowest-effort performance fixes available for IO-heavy code.

## Bad

```rust
use std::fs::File;
use std::io::{Read, Write};

// Every read call goes to the OS — catastrophic for line-by-line processing
fn count_lines_slow(path: &str) -> std::io::Result<usize> {
    let file = File::open(path)?;
    let mut count = 0usize;
    let mut byte = [0u8; 1];
    loop {
        match file.read(&mut byte) { // one syscall per byte
            Ok(0) => break,
            Ok(_) => {
                if byte[0] == b'\n' {
                    count += 1;
                }
            }
            Err(e) => return Err(e),
        }
    }
    Ok(count)
}

// Writing many small records without buffering — each write is a syscall
fn write_records_slow(path: &str, records: &[String]) -> std::io::Result<()> {
    let mut file = File::create(path)?;
    for record in records {
        file.write_all(record.as_bytes())?; // one syscall per record
        file.write_all(b"\n")?;             // another syscall
    }
    Ok(())
}
```

## Good

```rust
use std::fs::File;
use std::io::{self, BufRead, BufReader, BufWriter, Write};

// BufReader batches OS reads; lines() iterates safely without extra allocation per line
fn count_lines_fast(path: &str) -> io::Result<usize> {
    let file = File::open(path)?;
    let reader = BufReader::new(file);
    let mut count = 0usize;
    for line in reader.lines() {
        line?; // propagate IO errors
        count += 1;
    }
    Ok(count)
}

// BufWriter batches writes; explicit flush() surfaces errors that drop() would swallow
fn write_records_fast(path: &str, records: &[String]) -> io::Result<()> {
    let file = File::create(path)?;
    let mut writer = BufWriter::new(file);
    for record in records {
        writer.write_all(record.as_bytes())?;
        writer.write_all(b"\n")?;
    }
    writer.flush()?; // MUST flush explicitly — drop() swallows flush errors
    Ok(())
}

// Custom buffer size when the default 8 KiB isn't optimal
fn process_large_file(path: &str) -> io::Result<()> {
    let file = File::open(path)?;
    let reader = BufReader::with_capacity(64 * 1024, file); // 64 KiB buffer
    for line in reader.lines() {
        let _line = line?;
        // process...
    }
    Ok(())
}
```

## Key Points

- `BufWriter::flush()?` must be called explicitly. When a `BufWriter` is dropped, it attempts to flush, but any resulting error is **silently discarded**. Always flush before the writer goes out of scope.
- The default buffer size for both `BufReader` and `BufWriter` is 8 KiB. For sequential reads of large files, a larger buffer (32–512 KiB) can improve throughput by reducing the number of `read` syscalls further.
- `BufReader` implements `BufRead`, which provides `lines()`, `read_line()`, and `read_until()` — use these instead of reading bytes manually.
- Network streams (`TcpStream`, etc.) benefit equally from buffering, since each `write` on an unbuffered stream may send a tiny TCP segment.
- If you wrap a type that is already internally buffered (e.g., `tokio::io::BufWriter` in async code), adding another layer is redundant.

## See Also

- [mem-with-capacity](mem.md#mem-with-capacity) - pre-size buffers when the final size is known
- [perf-profile-first](perf.md#perf-profile-first) - confirm IO is the bottleneck before tuning
- [api-sans-io](api.md#api-sans-io) - Take impl Read/Write instead of paths

---

<a id="perf-iter-lazy"></a>

<!-- rule: perf-iter-lazy -->

# perf-iter-lazy

> Keep iterators lazy, collect only when needed

## Why It Matters

Rust iterators are lazy—they compute values on demand. This enables single-pass processing, avoids intermediate allocations, and allows short-circuiting. Calling `.collect()` too early forces evaluation and allocates unnecessarily.

## Bad

```rust
// Collects intermediate results unnecessarily
fn process(data: Vec<i32>) -> Vec<i32> {
    let filtered: Vec<_> = data.into_iter()
        .filter(|x| *x > 0)
        .collect();  // Unnecessary allocation
    
    let mapped: Vec<_> = filtered.into_iter()
        .map(|x| x * 2)
        .collect();  // Another unnecessary allocation
    
    mapped.into_iter()
        .take(10)
        .collect()
}

// Collects before checking existence
fn has_positive(data: &[i32]) -> bool {
    let positives: Vec<_> = data.iter()
        .filter(|&&x| x > 0)
        .collect();  // Allocates entire filtered result
    
    !positives.is_empty()
}
```

## Good

```rust
// Single chain, single collect
fn process(data: Vec<i32>) -> Vec<i32> {
    data.into_iter()
        .filter(|x| *x > 0)
        .map(|x| x * 2)
        .take(10)
        .collect()
}

// Short-circuits on first match
fn has_positive(data: &[i32]) -> bool {
    data.iter().any(|&x| x > 0)
}
```

## Lazy Iterator Methods

These methods return iterators (lazy):

| Method | Description |
|--------|-------------|
| `.filter()` | Keep matching elements |
| `.map()` | Transform elements |
| `.take(n)` | Limit to n elements |
| `.skip(n)` | Skip first n elements |
| `.zip()` | Pair with another iterator |
| `.chain()` | Concatenate iterators |
| `.flat_map()` | Map and flatten |
| `.enumerate()` | Add index |

## Consuming Methods

These methods consume the iterator (evaluate immediately):

| Method | Description |
|--------|-------------|
| `.collect()` | Gather into collection |
| `.for_each()` | Execute side effect |
| `.count()` | Count elements |
| `.sum()` | Sum elements |
| `.fold()` | Accumulate value |
| `.any()` | Check if any match |
| `.all()` | Check if all match |
| `.find()` | Find first match |

## Short-Circuit Benefits

```rust
// Without lazy: processes ALL items
let found: Vec<_> = items.iter()
    .filter(|x| expensive_check(x))
    .collect();
let result = found.first();

// With lazy: stops at first match
let result = items.iter()
    .find(|x| expensive_check(x));
```

## Pattern: Process Without Collecting

```rust
// Print all matches without allocating
data.iter()
    .filter(|x| x.is_valid())
    .for_each(|x| println!("{}", x));

// Count without collecting
let count = data.iter()
    .filter(|x| x.is_valid())
    .count();

// Sum without intermediate collection
let total: i64 = data.iter()
    .filter(|x| x.is_valid())
    .map(|x| x.value as i64)
    .sum();
```

## See Also

- [perf-collect-once](./perf.md#perf-collect-once) - Single collect
- [perf-iter-over-index](./perf.md#perf-iter-over-index) - Prefer iterators

---

<a id="perf-iter-over-index"></a>

<!-- rule: perf-iter-over-index -->

# perf-iter-over-index

> Iterate with `iter()`, `iter_mut()`, `zip` and adapters instead of indexing in a `0..len` loop

## Why It Matters

Iterators are the idiomatic way to traverse collections in Rust. They remove per-access bounds checks, let the compiler auto-vectorize, and rule out off-by-one errors. Manual indexing (`for i in 0..len`) often blocks these optimizations.

## Bad

```rust
// Manual indexing - bounds checked every iteration
fn sum_squares(data: &[i32]) -> i64 {
    let mut sum = 0i64;
    for i in 0..data.len() {
        sum += (data[i] as i64) * (data[i] as i64);
    }
    sum
}

// Index-based iteration with multiple collections
fn dot_product(a: &[f64], b: &[f64]) -> f64 {
    let mut sum = 0.0;
    for i in 0..a.len().min(b.len()) {
        sum += a[i] * b[i];
    }
    sum
}

// Mutating with indices
fn double_values(data: &mut [i32]) {
    for i in 0..data.len() {
        data[i] *= 2;
    }
}
```

## Good

```rust
// Iterator - bounds checks eliminated, SIMD-friendly
fn sum_squares(data: &[i32]) -> i64 {
    data.iter()
        .map(|&x| (x as i64) * (x as i64))
        .sum()
}

// Zip - handles length mismatch automatically
fn dot_product(a: &[f64], b: &[f64]) -> f64 {
    a.iter()
        .zip(b.iter())
        .map(|(&x, &y)| x * y)
        .sum()
}

// Mutable iteration
fn double_values(data: &mut [i32]) {
    for x in data.iter_mut() {
        *x *= 2;
    }
}
```

## Common Conversions

| Index Pattern | Iterator Pattern |
|---------------|------------------|
| `for i in 0..v.len() { v[i] }` | `for x in &v` |
| `for i in 0..v.len() { v[i] *= 2 }` | `for x in &mut v { *x *= 2 }` |
| `for i in 0..a.len() { a[i] + b[i] }` | `a.iter().zip(&b)` |
| `v[0]` | `v.first()` |
| `v[v.len() - 1]` | `v.last()` |

## When Indexing Is Needed

Use an index when you need it as a value or the access is not sequential. Prefer `enumerate()` when you only need the index alongside each item.

```rust
// Need the index for output or processing
fn print_all(data: &[i32]) {
    for (i, value) in data.iter().enumerate() {
        println!("Index {}: {}", i, value);
    }
}

// Non-sequential access
fn interleave(data: &mut [i32]) {
    let mid = data.len() / 2;
    for i in 0..mid {
        data.swap(i * 2, mid + i);
    }
}
```

## Performance Comparison

| Pattern | Bounds Checks | SIMD Potential |
|---------|---------------|----------------|
| `for i in 0..len` | Every access | Limited |
| `for &x in slice` / `.iter().enumerate()` | None | High / Medium |
| `get_unchecked` | None (unsafe) | High, but needs `unsafe` |

## Iterator Advantages

```rust
// Chaining operations - single pass
let result: Vec<_> = data.iter()
    .filter(|x| **x > 0)
    .map(|x| x * 2)
    .collect();

// Early termination optimized
let found = data.iter().any(|&x| x == target);

// Parallel iteration (with rayon)
use rayon::prelude::*;
let sum: i64 = data.par_iter().map(|&x| x as i64).sum();
```

## See Also

- [perf-iter-lazy](./perf.md#perf-iter-lazy) - Keep iterators lazy
- [opt-bounds-check](./opt.md#opt-bounds-check) - Bounds check elimination
- [conc-rayon-par-iter](./conc.md#conc-rayon-par-iter) - Parallelize data-parallel loops

---

<a id="perf-profile-first"></a>

<!-- rule: perf-profile-first -->

# perf-profile-first

> Profile under a realistic workload, then optimize only the measured hot spot

## Why It Matters

Intuition about performance is often wrong. The code you think is slow frequently isn't, while actual bottlenecks hide in unexpected places. Profiling shows you exactly where time is spent, preventing wasted effort on optimizations that don't matter.

## Bad

```rust
// Optimizing without measuring
fn process(data: &[Item]) -> Vec<Output> {
    // "I bet this clone is slow..."
    let cloned: Vec<_> = data.iter().cloned().collect();

    // Actually, 99% of time is spent here:
    cloned.iter().map(expensive_computation).collect()
}

// Unsafe "for speed" with no evidence; iterators already elide bounds checks
fn sum(data: &[i32]) -> i32 {
    let mut sum = 0;
    for i in 0..data.len() {
        sum += unsafe { *data.get_unchecked(i) };
    }
    sum
}
```

## Good

```rust
use rayon::prelude::*;

#[derive(Clone)]
struct Item(u64);
struct Output(u64);

fn expensive_computation(item: &Item) -> Output {
    Output((0..item.0).sum())
}

// 1. Profile: `cargo flamegraph --bin myapp`
// 2. The flamegraph shows expensive_computation takes 95% of the time
// 3. Optimize only that part
fn process(data: &[Item]) -> Vec<Output> {
    // The clone is 1% of the time: leave it alone
    let cloned: Vec<_> = data.iter().cloned().collect();
    cloned.par_iter().map(expensive_computation).collect()
}

// Start simple; trust the compiler until a profile says otherwise
fn sum(data: &[i32]) -> i32 {
    data.iter().sum()
}
```

## Profiling Tools

```bash
# Flamegraph (cross-platform start): writes flamegraph.svg
cargo install flamegraph
cargo flamegraph --bin myapp -- <args>

# Linux perf
perf record -g cargo run --release
perf report

# macOS Instruments
cargo install cargo-instruments
cargo instruments -t time --release    # CPU
cargo instruments -t alloc --release   # allocations
```

Use DHAT (`dhat::Profiler::new_heap()` with `dhat::Alloc` as the global allocator) for heap profiles, and [test-criterion-bench](test.md#test-criterion-bench) for micro-benchmarks.

Rust 1.97 made the v0 symbol mangling scheme the default. Old profilers and debuggers may fail to demangle `_R...` symbols. Update them (and `rustfilt`) if names in a flamegraph look garbled.

In a flamegraph, width is time spent. Look for wide bars, `malloc`/`free` (allocation heavy), `memcpy` (copying), and functions you did not expect.

## Common Findings

| Finding | Fix |
|---------|-----|
| Slow `HashMap` operations | Non-crypto hasher, see [perf-ahash](perf.md#perf-ahash) |
| String allocation in a hot loop | Pre-allocate with capacity, use `&str` |
| `clone` in a hot path | Use references or `Cow` |
| Bounds checks visible in profile | Use iterators, see [perf-iter-over-index](perf.md#perf-iter-over-index) |
| Lock contention | Shrink the critical section, use `RwLock`, or partition data |

## Optimization Workflow

1. Write correct, simple code first.
2. Write benchmarks for hot paths.
3. Profile under realistic load.
4. Find the real bottleneck (the top ~10% of time).
5. Optimize one thing.
6. Measure again to verify the gain.
7. Repeat if still slow.

Keep the optimization only if the numbers justify it, and record them next to the code:

```rust
/// Lookup table for fast character classification.
///
/// # Performance
///
/// Benchmarked with criterion (benches/char_class.rs):
/// - Table lookup: 2.3ns/op
/// - Match statement: 8.7ns/op
///
/// Justified for the parser hot path (called 10M+ times).
static CHAR_CLASS: [u8; 256] = [0; 256];
```

## Common Premature Optimizations

| Premature | Reality |
|-----------|---------|
| `#[inline(always)]` everywhere | Compiler usually knows better |
| `unsafe` for bounds check removal | Iterators do this safely |
| Custom allocator | Default is usually fine; benchmark first |
| Object pooling | Allocator is fast enough |
| Manual SIMD | Auto-vectorization often works |

The Rust Performance Book: "The biggest performance improvements often come from changes to algorithms or data structures, rather than low-level optimizations."

## See Also

- [opt-lto-release](opt.md#opt-lto-release) - Enable LTO for release builds
- [test-criterion-bench](test.md#test-criterion-bench) - Use criterion for benchmarking
- [opt-inline-small](opt.md#opt-inline-small) - Inline guidelines
- [mem-global-allocator](mem.md#mem-global-allocator) - Benchmark an alternative global allocator

---

<a id="perf-release-profile"></a>

<!-- rule: perf-release-profile -->

# perf-release-profile

> Optimize release profile settings

## Why It Matters

The default release profile prioritizes compile speed over runtime performance. For production binaries, tuning the release profile can yield significant performance improvements (10-40% in some cases) at the cost of longer compile times.

## Default Profile

```toml
[profile.release]
opt-level = 3
debug = false
lto = false
codegen-units = 16
```

## Optimized Profile

```toml
[profile.release]
opt-level = 3          # Maximum optimization
lto = "fat"            # Full link-time optimization
codegen-units = 1      # Better optimization, slower compile
panic = "abort"        # Smaller binary, no unwinding
strip = true           # Remove symbols
```

The `release` profile already uses `opt-level = 3`. Set it explicitly only when you want to document the choice.

## Built-in Profiles

Cargo has the built-in profiles `dev`, `release`, `test`, `bench`, and (since Rust 1.99) `debug`. For now `debug` inherits from `dev` with no changes. It is the profile meant for debugger-oriented builds, so you can tune `dev` for fast iteration without losing a debugging profile (`cargo build --profile debug`).

Incremental compilation is off by default when the `CI` environment variable is set (since Rust 1.99). Do not set `CARGO_INCREMENTAL=1` in CI: it fills the cache with data that is rarely reused.

## Profile Options

| Option | Values | Effect |
|--------|--------|--------|
| `opt-level` | 0-3, "s", "z" | Optimization level |
| `lto` | false, "thin", "fat" | Link-time optimization |
| `codegen-units` | 1-256 | Parallel compilation units |
| `panic` | "unwind", "abort" | Panic behavior |
| `strip` | true, false, "symbols", "debuginfo", "none" | Binary stripping |
| `debug` | true, false, 0-2 | Debug info level |

## Optimization Levels

| Level | Description | Use Case |
|-------|-------------|----------|
| `0` | No optimization | Debug builds |
| `1` | Basic optimization | Fast compile |
| `2` | Most optimizations | Balanced |
| `3` | All optimizations | Maximum performance |
| `"s"` | Optimize for size | Embedded |
| `"z"` | Minimize size | Smallest binary |

## LTO Options

| Option | Compile Time | Performance | Binary Size |
|--------|--------------|-------------|-------------|
| `false` | Fast | Baseline | Larger |
| `"thin"` | Medium | Good | Smaller |
| `"fat"` | Slow | Best | Smallest |

## Finding Build Artifacts

The final binary is still copied to `target/<profile>/<name>`. Since Rust 1.100, Cargo uses a new layout for intermediate files, and that layout is not a stable interface. Do not scrape `target/` for `.rlib`, `.d` or test binaries. Use `cargo build --message-format=json` and read the `filenames` / `executable` fields, or `cargo test --no-run --message-format=json`.

## Custom Profiles

```toml
# Fast release builds for development
[profile.release-dev]
inherits = "release"
lto = false
codegen-units = 16

# Maximum performance for production
[profile.release-prod]
inherits = "release"
lto = "fat"
codegen-units = 1
strip = true

# Profiling with symbols
[profile.profiling]
inherits = "release"
debug = true
strip = false
```

Use with: `cargo build --profile release-prod`

## Dev Dependencies Optimization

Speed up tests and dev builds:

```toml
[profile.dev]
opt-level = 0

# Optimize dependencies even in dev
[profile.dev.package."*"]
opt-level = 3
```

## Benchmarking Profile

```toml
[profile.bench]
inherits = "release"
debug = true      # For profiling
strip = false     # Keep symbols for flamegraphs
lto = "fat"       # Consistent with release-prod
```

## Size vs Speed Trade-offs

```toml
# Smallest binary
[profile.min-size]
inherits = "release"
opt-level = "z"
lto = "fat"
codegen-units = 1
panic = "abort"
strip = true

# Balance size and speed
[profile.balanced]
inherits = "release"
opt-level = "s"
lto = "thin"
```

## Workspace Configuration

```toml
# In workspace Cargo.toml
[profile.release]
lto = "fat"
codegen-units = 1

# Override for specific package
[profile.release.package.fast-compile-lib]
lto = false
codegen-units = 16
```

## See Also

- [opt-lto-release](./opt.md#opt-lto-release) - LTO details
- [opt-codegen-units](./opt.md#opt-codegen-units) - Codegen units
- [opt-pgo-profile](./opt.md#opt-pgo-profile) - Profile-guided optimization
- [mem-global-allocator](mem.md#mem-global-allocator) - Benchmark an alternative global allocator
