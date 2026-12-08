# `async-` rules

Each section below is one rule; its id is the anchor (`#<rule-id>`).

---

<a id="async-async-fn-bounds"></a>

<!-- rule: async-async-fn-bounds -->

# async-async-fn-bounds

> Use `AsyncFn`/`AsyncFnMut`/`AsyncFnOnce` bounds instead of `F: Fn() -> Fut, Fut: Future`

## Why It Matters

The `AsyncFn`, `AsyncFnMut`, and `AsyncFnOnce` traits stabilized in Rust 1.85 (February 2025). They let you express higher-order async function bounds in a single, readable constraint — and, critically, they handle lifetime capture correctly. The old two-generic pattern `F: Fn() -> Fut, Fut: Future<Output = T>` cannot accept `async ||` closures that borrow from their environment, because the future's lifetime is not linked to the closure's call. `AsyncFn` solves this structurally.

## Bad

```rust
use std::future::Future;

// two-generic pattern: verbose, and cannot accept async closures
// that borrow from their environment across the call
async fn retry<F, Fut, T, E>(times: usize, f: F) -> Result<T, E>
where
    F: Fn() -> Fut,
    Fut: Future<Output = Result<T, E>>,
{
    let mut last_err;
    let mut i = 0;
    loop {
        match f().await {
            Ok(v) => return Ok(v),
            Err(e) => {
                last_err = e;
                i += 1;
                if i >= times {
                    return Err(last_err);
                }
            }
        }
    }
}
```

## Good

```rust
// AsyncFn bound: concise, correct lifetime semantics, accepts async closures
async fn retry<F, T, E>(times: usize, f: F) -> Result<T, E>
where
    F: AsyncFn() -> Result<T, E>,
{
    let mut last_err;
    let mut i = 0;
    loop {
        match f().await {
            Ok(v) => return Ok(v),
            Err(e) => {
                last_err = e;
                i += 1;
                if i >= times {
                    return Err(last_err);
                }
            }
        }
    }
}

// callers can pass plain async functions or async closures
async fn fetch_data() -> Result<String, std::io::Error> {
    Ok("data".to_owned())
}

async fn example() {
    // async function reference
    let _ = retry(3, fetch_data).await;

    // async closure (impossible with the old F: Fn() -> Fut pattern
    // when the closure borrows a local across calls)
    let prefix = "prefix".to_owned();
    let _ = retry(3, async || {
        Ok::<_, std::io::Error>(format!("{prefix}-data"))
    })
    .await;
}
```

## The Three Variants

| Bound | Receiver | Use when |
|---|---|---|
| `AsyncFn()` | `&self` | callable multiple times, no mutation |
| `AsyncFnMut()` | `&mut self` | callable multiple times, may mutate captured state |
| `AsyncFnOnce()` | `self` | callable exactly once, may consume captured state |

These mirror `Fn` / `FnMut` / `FnOnce` semantics, so the same rules apply: prefer `AsyncFn` first; fall back to `AsyncFnMut` or `AsyncFnOnce` when needed.

## Key Points

- `AsyncFn()` desugars the bound `F: AsyncFn<(), Output = T>` — the call syntax mirrors `Fn()`.
- Plain `async fn` items (not closures) automatically implement `AsyncFn` when their signature matches.
- `AsyncFn` is in `std::ops` but the traits are brought in scope automatically in the 2024 edition; in older editions you may need `use std::ops::AsyncFn;`.
- The compiler still infers `Send`-ness from the closure body; if you need `Send` futures (Tokio multi-threaded), add `+ Send` to the bound or use a `Send` wrapper.

## See Also

- [async-fn-in-trait](async.md#async-fn-in-trait) - native async fn in trait definitions
- [async-tokio-runtime](async.md#async-tokio-runtime) - use Tokio for production async runtime

---

<a id="async-bounded-channel"></a>

<!-- rule: async-bounded-channel -->

# async-bounded-channel

> Use bounded channels to apply backpressure and prevent unbounded memory growth

## Why It Matters

Unbounded channels grow without limit when producers outpace consumers. In production, this leads to memory exhaustion. Bounded channels apply backpressure—producers wait when the channel is full, naturally throttling the system. This prevents OOM and makes resource usage predictable.

## Bad

```rust
use tokio::sync::mpsc;

// Unbounded channel - can grow forever
let (tx, mut rx) = mpsc::unbounded_channel::<Message>();

// Fast producer, slow consumer = unbounded memory growth
tokio::spawn(async move {
    loop {
        let msg = generate_message();
        tx.send(msg).unwrap();  // Never blocks, never fails (until OOM)
    }
});

tokio::spawn(async move {
    while let Some(msg) = rx.recv().await {
        slow_process(msg).await;  // Can't keep up
    }
});
// Memory grows unboundedly until crash
```

## Good

```rust
use tokio::sync::mpsc;

// Bounded channel - backpressure when full
let (tx, mut rx) = mpsc::channel::<Message>(100);  // Max 100 items

// Producer waits when channel full
tokio::spawn(async move {
    loop {
        let msg = generate_message();
        // Blocks if channel is full - natural backpressure
        tx.send(msg).await.unwrap();
    }
});

tokio::spawn(async move {
    while let Some(msg) = rx.recv().await {
        slow_process(msg).await;
    }
});
// Memory usage capped at ~100 messages

struct Message;
fn generate_message() -> Message { Message }
async fn slow_process(_msg: Message) {}
```

## Choosing Buffer Size

```rust
use tokio::sync::mpsc;

// Too small: frequent blocking, reduced throughput
let (tx, rx) = mpsc::channel::<Item>(1);

// Too large: delayed backpressure, memory waste
let (tx, rx) = mpsc::channel::<Item>(1_000_000);

// Guidelines:
// - Start with expected burst size
// - Measure actual usage in production
// - Err on the smaller side initially

// Small items, high throughput
let (tx, rx) = mpsc::channel::<u64>(1000);

// Large items, moderate throughput
let (tx, rx) = mpsc::channel::<LargeStruct>(100);

// Low latency requirement
let (tx, rx) = mpsc::channel::<Command>(10);

struct Item;
struct LargeStruct;
struct Command;
```

## Handling Full Channel

```rust
use tokio::sync::mpsc::{self, error::TrySendError};
use tokio::time::{timeout, Duration};

let (tx, mut rx) = mpsc::channel::<Message>(100);
let msg = Message;

// Option 1: Wait indefinitely (default)
tx.send(msg.clone()).await?;

// Option 2: Try send, fail if full
match tx.try_send(msg.clone()) {
    Ok(()) => println!("Sent"),
    Err(TrySendError::Full(msg)) => {
        println!("Channel full, dropping message");
    }
    Err(TrySendError::Closed(msg)) => {
        println!("Receiver dropped");
    }
}

// Option 3: Timeout
match timeout(Duration::from_secs(1), tx.send(msg.clone())).await {
    Ok(Ok(())) => println!("Sent"),
    Ok(Err(_)) => println!("Channel closed"),
    Err(_) => println!("Timeout - channel full for too long"),
}

// Option 4: send with permit reservation
let permit = tx.reserve().await?;
permit.send(msg);  // Guaranteed to succeed

#[derive(Clone)]
struct Message;
```

## Channel Types

```rust
use tokio::sync::{broadcast, mpsc, oneshot, watch};

// mpsc: many producers, single consumer
let (tx, rx) = mpsc::channel::<Message>(100);
let tx2 = tx.clone();  // Can clone sender

// oneshot: single value, one producer, one consumer
let (tx, rx) = oneshot::channel::<Response>();
let response = Response;
tx.send(response);  // Can only send once

// broadcast: multiple consumers, each gets all messages
let (tx, _) = broadcast::channel::<Event>(100);
let mut rx1 = tx.subscribe();
let mut rx2 = tx.subscribe();

// watch: single latest value, multiple consumers
let initial = State;
let (tx, rx) = watch::channel::<State>(initial);
// Receivers see latest value, not all values

struct Message;
struct Response;
#[derive(Clone)]
struct Event;
struct State;
```

## Worker Pool Pattern

```rust
use std::sync::Arc;
use tokio::sync::{mpsc, Mutex};

async fn process_with_workers(items: Vec<Item>) {
    let (tx, rx) = mpsc::channel(100);
    let rx = Arc::new(Mutex::new(rx));

    // Spawn worker pool
    let workers: Vec<_> = (0..4).map(|_| {
        let rx = rx.clone();
        tokio::spawn(async move {
            loop {
                let item = {
                    let mut rx = rx.lock().await;
                    rx.recv().await
                };
                match item {
                    Some(item) => process(item).await,
                    None => break,
                }
            }
        })
    }).collect();

    // Send items
    for item in items {
        tx.send(item).await.unwrap();
    }
    drop(tx);  // Signal workers to stop

    futures::future::join_all(workers).await;
}

struct Item;
async fn process(_item: Item) {}
```

## See Also

- [async-mpsc-queue](./async.md#async-mpsc-queue) - Multi-producer patterns
- [async-oneshot-response](./async.md#async-oneshot-response) - Request-response pattern
- [async-watch-latest](./async.md#async-watch-latest) - Latest-value broadcasting

---

<a id="async-broadcast-pubsub"></a>

<!-- rule: async-broadcast-pubsub -->

# async-broadcast-pubsub

> Use `broadcast` channel for pub/sub where all subscribers receive all messages

## Why It Matters

Unlike `mpsc` where one consumer receives each message, `broadcast` delivers each message to all subscribers. This is ideal for event broadcasting, real-time notifications, or when multiple components need to react to the same events independently.

## Bad

```rust
use tokio::sync::mpsc;

// mpsc only delivers to ONE consumer
let (tx, mut rx) = mpsc::channel::<Event>(100);

// Only one of these receives each message!
let mut rx2 = ???;  // Can't clone receiver
```

## Good

```rust
use tokio::sync::broadcast;

// broadcast delivers to ALL subscribers
let (tx, _) = broadcast::channel::<Event>(100);

// Each subscriber gets ALL messages
let mut rx1 = tx.subscribe();
let mut rx2 = tx.subscribe();

tokio::spawn(async move {
    while let Ok(event) = rx1.recv().await {
        handle_in_logger(event);
    }
});

tokio::spawn(async move {
    while let Ok(event) = rx2.recv().await {
        handle_in_metrics(event);
    }
});

// Both subscribers receive this
tx.send(Event::UserLogin { user_id: 42 })?;
```

## Broadcast Semantics

```rust
use tokio::sync::broadcast;

let (tx, mut rx1) = broadcast::channel::<i32>(16);
let mut rx2 = tx.subscribe();

tx.send(1)?;
tx.send(2)?;

// Both receive all messages
assert_eq!(rx1.recv().await?, 1);
assert_eq!(rx1.recv().await?, 2);
assert_eq!(rx2.recv().await?, 1);
assert_eq!(rx2.recv().await?, 2);
```

## Handling Lagging Receivers

```rust
use tokio::sync::broadcast::{self, error::RecvError};

let (tx, mut rx) = broadcast::channel::<Event>(16);

loop {
    match rx.recv().await {
        Ok(event) => {
            process(event);
        }
        Err(RecvError::Lagged(count)) => {
            // Receiver couldn't keep up, missed `count` messages
            log::warn!("Missed {} events", count);
            // Continue receiving new messages
        }
        Err(RecvError::Closed) => {
            break;  // All senders dropped
        }
    }
}
```

## Event Bus Pattern

```rust
use tokio::sync::broadcast;

#[derive(Clone, Debug)]
enum AppEvent {
    UserLoggedIn { user_id: u64 },
    OrderCreated { order_id: u64 },
    SystemShutdown,
}

struct EventBus {
    tx: broadcast::Sender<AppEvent>,
}

impl EventBus {
    fn new() -> Self {
        let (tx, _) = broadcast::channel(1000);
        EventBus { tx }
    }
    
    fn publish(&self, event: AppEvent) {
        // Ignore error if no subscribers
        let _ = self.tx.send(event);
    }
    
    fn subscribe(&self) -> broadcast::Receiver<AppEvent> {
        self.tx.subscribe()
    }
}

// Usage
let bus = EventBus::new();

// Logger subscribes
let mut log_rx = bus.subscribe();
tokio::spawn(async move {
    while let Ok(event) = log_rx.recv().await {
        log::info!("Event: {:?}", event);
    }
});

// Metrics subscribes
let mut metrics_rx = bus.subscribe();
tokio::spawn(async move {
    while let Ok(event) = metrics_rx.recv().await {
        record_metric(&event);
    }
});

// Publish events
bus.publish(AppEvent::UserLoggedIn { user_id: 42 });
```

## Broadcast vs Watch

```rust
// broadcast: subscribers get ALL messages
// Good for: events, logs, notifications
let (tx, _) = broadcast::channel::<Event>(100);

// watch: subscribers get LATEST value only
// Good for: config changes, state updates
let (tx, _) = watch::channel(initial_state);

// If subscriber is slow:
// - broadcast: they receive old messages (or lag)
// - watch: they skip to latest (no history)
```

## Clone Requirement

```rust
// broadcast requires Clone because message is cloned to each receiver
use tokio::sync::broadcast;

#[derive(Clone)]  // Required for broadcast
struct Event {
    data: String,
}

let (tx, _) = broadcast::channel::<Event>(100);

// For non-Clone types, wrap in Arc
use std::sync::Arc;

let (tx, _) = broadcast::channel::<Arc<LargeNonClone>>(100);
```

## See Also

- [async-mpsc-queue](./async.md#async-mpsc-queue) - Single-consumer channels
- [async-watch-latest](./async.md#async-watch-latest) - Latest-value only
- [async-bounded-channel](./async.md#async-bounded-channel) - Buffer sizing

---

<a id="async-cancel-safety"></a>

<!-- rule: async-cancel-safety -->

# async-cancel-safety

> Ensure futures used in `tokio::select!` branches are cancellation-safe

## Why It Matters

`tokio::select!` polls multiple futures concurrently and, the moment one branch completes, it **drops every other branch** — including any state those futures held. A future that was halfway through reading bytes into a local buffer, or halfway through draining a channel into a `Vec`, loses that progress silently. This is not a compiler error; it compiles fine and the bug only surfaces under concurrent load. Tokio documents which of its primitives are cancellation-safe; everything else must be treated with care.

## Bad

```rust
use tokio::io::{AsyncReadExt, BufReader};
use tokio::net::TcpStream;
use tokio::sync::mpsc;

// Non-cancel-safe: `read_exact` owns an internal buffer inside the future.
// If select! drops this branch, the partially-read bytes are gone.
async fn bad_example(stream: &mut BufReader<TcpStream>, rx: &mut mpsc::Receiver<u8>) {
    let mut buf = [0u8; 1024];
    tokio::select! {
        // BUG: if the `recv` branch fires first, the bytes already read
        // into buf inside `read_exact` are silently discarded
        result = stream.read_exact(&mut buf) => {
            println!("read {} bytes", result.unwrap());
        }
        msg = rx.recv() => {
            println!("got message: {:?}", msg);
        }
    }
}
```

## Good

```rust
use tokio::io::{AsyncReadExt, BufReader};
use tokio::net::TcpStream;
use tokio::sync::mpsc;

// Cancel-safe: the buffer lives OUTSIDE the select loop.
// If the recv branch fires, buf retains whatever was already read,
// and the next iteration continues filling it.
async fn good_example(
    stream: &mut BufReader<TcpStream>,
    rx: &mut mpsc::Receiver<u8>,
) -> std::io::Result<()> {
    let mut buf = [0u8; 1024];
    let mut filled = 0;

    loop {
        tokio::select! {
            n = stream.read(&mut buf[filled..]) => {
                // `read` (not `read_exact`) is cancel-safe: it either
                // reads some bytes or returns immediately with 0.
                filled += n?;
                if filled == buf.len() {
                    println!("buffer full: {:?}", &buf[..]);
                    filled = 0;
                }
            }
            msg = rx.recv() => {
                println!("got message: {:?}", msg);
            }
        }
    }
}
```

## What Is and Is Not Cancel-Safe

| Operation | Cancel-safe? | Notes |
|---|---|---|
| `mpsc::Receiver::recv()` | Yes | drops nothing on cancel |
| `broadcast::Receiver::recv()` | Yes | position tracked in receiver |
| `watch::Receiver::changed()` | Yes | no data consumed on cancel |
| `oneshot::Receiver` | Yes | message remains in channel |
| `tokio::time::sleep` | Yes | timer resets cleanly |
| `AsyncRead::read()` | Yes | partial reads surfaced to caller |
| `AsyncRead::read_exact()` | **No** | partially filled buffer is lost |
| `AsyncRead::read_to_end()` | **No** | accumulation is inside the future |
| `Mutex::lock()` | Yes | lock not acquired if dropped |
| collecting into a `Vec` inside a future | **No** | partial state is inside the future |

## Patterns for Non-Cancel-Safe Operations

1. **Move state outside `select!`** — keep the accumulation buffer or partial result as a local variable in the surrounding scope, not inside the future passed to `select!`.

2. **Use a pinned future held across iterations** — pin the future once and reuse it:

```rust
use std::pin::pin;
use tokio::io::AsyncReadExt;

async fn pinned_read_example<R: AsyncReadExt + Unpin>(mut reader: R) {
    let mut buf = vec![0u8; 64];
    // pin the future so it survives across select iterations
    let read_fut = pin!(reader.read_to_end(&mut buf));
    // ... use read_fut inside select! across multiple iterations
    // When the future completes it won't be cancelled mid-way
    let _ = read_fut.await;
}
```

3. **Use `tokio_util::io::poll_read_buf`** or similar cancel-safe adapters from `tokio-util`.

4. **Wrap in a `JoinHandle`** — spawn the operation as a task; the task keeps running even if `select!` drops the handle, and the handle itself is cancel-safe.

## See Also

- [async-select-racing](async.md#async-select-racing) - use `tokio::select!` for racing/timeouts
- [async-bounded-channel](async.md#async-bounded-channel) - use bounded channels for backpressure
- [async-no-lock-await](async.md#async-no-lock-await) - never hold locks across `.await`

---

<a id="async-cancellation-token"></a>

<!-- rule: async-cancellation-token -->

# async-cancellation-token

> Use `CancellationToken` for graceful shutdown and task cancellation

## Why It Matters

Dropping a `JoinHandle` doesn't cancel the task—it just detaches it. For graceful shutdown, you need explicit cancellation. `tokio_util::sync::CancellationToken` provides a cooperative cancellation mechanism that tasks can check and respond to, enabling clean resource cleanup.

## Bad

```rust
// Dropping the handle doesn't stop the task
let handle = tokio::spawn(async {
    loop {
        do_work().await;
    }
});

drop(handle);  // Task continues running in background!

// A bool flag is not async-aware
let running = Arc::new(AtomicBool::new(true));

tokio::spawn({
    let running = running.clone();
    async move {
        while running.load(Ordering::Relaxed) {
            do_work().await; // the flag is only checked between calls
        }
    }
});

running.store(false, Ordering::Relaxed); // waits for the current do_work()
```

## Good

```rust
use std::time::Duration;
use tokio_util::sync::CancellationToken;

async fn do_work() {
    tokio::time::sleep(Duration::from_millis(10)).await;
}

async fn cleanup() {}

#[tokio::main]
async fn main() -> Result<(), tokio::task::JoinError> {
    let token = CancellationToken::new();

    let handle = tokio::spawn({
        let token = token.clone(); // cheap, Arc-based clone
        async move {
            loop {
                tokio::select! {
                    _ = token.cancelled() => {
                        cleanup().await;
                        break;
                    }
                    _ = do_work() => {}
                }
            }
        }
    });

    token.cancel();
    handle.await // the task finishes cleanly
}
```

Other calls: `token.is_cancelled()` (non-blocking check), `token.cancelled().await` (wait), `token.child_token()`.

## Hierarchical Cancellation

A child token is cancelled when its parent is, but cancelling a child does not touch the parent. Give each connection or subtask a child token so one shutdown signal reaches all of them.

```rust
use tokio::io::{AsyncReadExt, BufReader};
use tokio::net::{TcpListener, TcpStream};
use tokio_util::sync::CancellationToken;

async fn run_server(shutdown: CancellationToken) -> std::io::Result<()> {
    let listener = TcpListener::bind("0.0.0.0:8080").await?;

    loop {
        tokio::select! {
            _ = shutdown.cancelled() => break,
            result = listener.accept() => {
                let (socket, _) = result?;
                tokio::spawn(handle_connection(socket, shutdown.child_token()));
            }
        }
    }
    Ok(())
}

async fn handle_connection(socket: TcpStream, token: CancellationToken) {
    let mut reader = BufReader::new(socket);
    let mut buf = [0u8; 1024];
    loop {
        tokio::select! {
            _ = token.cancelled() => break,
            n = reader.read(&mut buf) => match n {
                Ok(0) | Err(_) => break,
                Ok(_) => { /* handle data */ }
            },
        }
    }
}
```

## Graceful Shutdown

Trigger the token from a signal handler, then wait for tasks with a deadline.

```rust
use std::time::Duration;
use tokio::task::JoinSet;
use tokio_util::sync::CancellationToken;

async fn worker(token: CancellationToken) {
    token.cancelled().await;
}

#[tokio::main]
async fn main() {
    let shutdown = CancellationToken::new();

    let trigger = shutdown.clone();
    tokio::spawn(async move {
        tokio::signal::ctrl_c().await.expect("failed to listen for ctrl+c");
        trigger.cancel();
    });

    let mut tasks = JoinSet::new();
    tasks.spawn(worker(shutdown.child_token()));
    tasks.spawn(worker(shutdown.child_token()));

    shutdown.cancelled().await;

    // Give tasks 30 seconds to finish their cleanup
    let drain = async { while tasks.join_next().await.is_some() {} };
    let _ = tokio::time::timeout(Duration::from_secs(30), drain).await;
}
```

## DropGuard

`drop_guard()` cancels the token when the guard is dropped, so an early return or panic still stops the tasks.

```rust
use tokio_util::sync::CancellationToken;

#[tokio::main]
async fn main() {
    let token = CancellationToken::new();
    let guard = token.clone().drop_guard();

    let task = tokio::spawn({
        let token = token.clone();
        async move { token.cancelled().await }
    });

    drop(guard); // calls token.cancel()
    task.await.unwrap();
}
```

## See Also

- [async-joinset-structured](./async.md#async-joinset-structured) - Managing multiple tasks
- [async-select-racing](./async.md#async-select-racing) - select! for cancellation
- [async-tokio-runtime](./async.md#async-tokio-runtime) - Runtime setup and shutdown

---

<a id="async-clone-before-await"></a>

<!-- rule: async-clone-before-await -->

# async-clone-before-await

> Clone the `Arc` handle, not its contents, before moving it into a spawned task; keep owned handles across `.await` and borrow after it

## Why It Matters

"Clone before `.await`" is easy to over-apply. Three different constraints get confused:

1. **`tokio::spawn` needs a `'static` future.** A task can't borrow the caller's locals, so it must own what it uses. The fix is `Arc::clone(&data)`, an O(1) refcount bump, moved into the `async move` block. It is not a deep copy of the data.
2. **An owned `Arc<T>` already lives across `.await`.** If an `async fn` owns `data: Arc<Data>`, the handle keeps the allocation alive through every suspension point. Deep-cloning `data.items` first adds an O(n) copy and makes every suspended future bigger, and it buys nothing.
3. **Whether a future is `Send` depends on what it holds, not on cloning.** Anything live across an `.await` is stored in the future. A `!Send` value such as `Rc<T>` or `std::sync::MutexGuard<T>` makes the whole future `!Send`. Cloning an `Rc` gives you another `!Send` `Rc`. To fix it, drop the value before the `.await` or use a `Send` type. A plain `&T` borrowed from an owned `Arc<T>` is fine when `T: Sync`.

Deep-copying the contents is right only when you need a snapshot that won't see later changes. That is a consistency decision, so label it as one.

## Bad

```rust
use std::rc::Rc;
use std::sync::Arc;

struct Data {
    items: Vec<u64>,
}

// BAD 1: the spawned task borrows the caller's local — not 'static
fn spawn_worker(data: &Data) {
    tokio::spawn(async move {
        tokio::task::yield_now().await;
        println!("{}", data.items.len()); // error: borrowed data escapes
    });
}

// BAD 2: O(n) deep copy "to be safe" even though the Arc is already owned
async fn process(data: Arc<Data>) {
    let items = data.items.clone(); // copies the whole Vec, held across the await
    tokio::task::yield_now().await;
    println!("{}", items.len());
}

// BAD 3: cloning an Rc does not make the future Send
async fn not_send() {
    let rc = Rc::new(vec![1, 2, 3]);
    let rc2 = Rc::clone(&rc); // still Rc, still !Send
    tokio::task::yield_now().await;
    println!("{rc2:?}");
}
// tokio::spawn(not_send()); // error[E0277]: `Rc<Vec<i32>>` cannot be sent between threads safely
```

## Good

```rust
use std::sync::Arc;

struct Data {
    items: Vec<u64>,
}

// Clone the handle (O(1)) and move it into the task
fn spawn_worker(data: &Arc<Data>) -> tokio::task::JoinHandle<usize> {
    let data = Arc::clone(data);
    tokio::spawn(async move {
        tokio::task::yield_now().await;
        data.items.len() // the task owns its handle; no copy of `items`
    })
}

// The owned Arc already survives the await: no clone at all
async fn process(data: Arc<Data>) -> u64 {
    tokio::task::yield_now().await;
    data.items.iter().sum() // borrow after the await
}
```

## Fix Ladder

Use the cheapest option that works:

```rust
use std::sync::Arc;

struct LargeData {
    small_field: String,
    blob: Vec<u8>,
}

// 1. Best: keep the owned Arc across the await, borrow after it
async fn zero_copy(data: Arc<LargeData>) -> usize {
    tokio::task::yield_now().await;
    data.small_field.len() + data.blob.len()
}

// 2. Need only a small piece and want the big allocation freed during a long
//    wait? Extract the piece, then drop the handle before suspending
async fn extract_part(data: Arc<LargeData>) -> usize {
    let small = data.small_field.clone();
    drop(data); // the last handle going away frees `blob` before the await
    tokio::task::yield_now().await;
    small.len()
}

// 3. Deep clone only for snapshot semantics — e.g. you must act on exactly the
//    value you validated even if a writer swaps it meanwhile. Consider
//    `arc_swap::ArcSwap` for that instead of copying per task.
```

## The Send Problem

`Rc` uses non-atomic refcounts, so it is `!Send` whether or not you clone it. Use `Arc` if shared ownership has to cross an `.await`, or keep the `Rc` in a block that ends before the await:

```rust
use std::rc::Rc;
use std::sync::Arc;

// Arc<T> is Send + Sync when T: Send + Sync
async fn with_arc() -> usize {
    let shared = Arc::new(vec![1, 2, 3]);
    tokio::task::yield_now().await;
    shared.len()
}

// Scope the !Send value so it is dropped before the suspension point
async fn with_scoped_rc() -> usize {
    let len = {
        let rc = Rc::new(vec![1, 2, 3]);
        rc.len()
    }; // `rc` dropped here
    tokio::task::yield_now().await;
    len
}

fn assert_send<F: Send>(_: F) {}

fn check() {
    assert_send(with_arc());
    assert_send(with_scoped_rc());
}
```

`Rc` held across `.await` is fine only on single-threaded executors (`LocalSet`, `spawn_local`, a current-thread runtime with `!Send` tasks).

## Spawn Pattern

Write `Arc::clone(&shared)` rather than `shared.clone()` so readers can see it is a refcount bump and not a deep copy:

```rust
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};

struct SharedState {
    hits: AtomicU64,
}

async fn fan_out() {
    let shared = Arc::new(SharedState { hits: AtomicU64::new(0) });
    let mut tasks = tokio::task::JoinSet::new();

    for _ in 0..10 {
        let shared = Arc::clone(&shared); // O(1) handle per task
        tasks.spawn(async move {
            tokio::task::yield_now().await;
            shared.hits.fetch_add(1, Ordering::Relaxed);
        });
    }
    tasks.join_all().await;
}
```

## MutexGuard Across Await

A `std::sync::MutexGuard` is `!Send`, so holding one across `.await` makes the future `!Send`. A `tokio::sync::Mutex` guard is `Send`, but holding it across I/O makes every other task wait. Take what you need inside a block so the guard is dropped before the await:

```rust
use std::sync::{Arc, Mutex};

struct Counter {
    value: u64,
    label: String,
}

async fn bump(mutex: Arc<Mutex<Counter>>) -> String {
    let label = {
        let mut guard = mutex.lock().expect("counter mutex poisoned");
        guard.value += 1;
        guard.label.clone() // copy out only what is needed after unlocking
    }; // guard dropped here: the future stays Send

    tokio::task::yield_now().await;
    label
}
```

## See Also

- [async-no-lock-await](async.md#async-no-lock-await) - Lock guards across await
- [own-arc-shared](own.md#own-arc-shared) - Arc usage patterns
- [own-borrow-over-clone](own.md#own-borrow-over-clone) - Borrow instead of deep-cloning
- [async-joinset-structured](async.md#async-joinset-structured) - Managing spawned tasks
- [async-future-size](async.md#async-future-size) - Keep hot futures small

---

<a id="async-fn-in-trait"></a>

<!-- rule: async-fn-in-trait -->

# async-fn-in-trait

> Use native `async fn` in traits (stable 1.75) instead of the `async_trait` macro

## Why It Matters

Since Rust 1.75, you can write `async fn` directly inside trait definitions (AFIT — async functions in traits). This eliminates the `#[async_trait]` proc-macro dependency and removes the hidden `Box<dyn Future>` allocation it inserts on every call. Fewer allocations, no macro expansion overhead, and no extra crate to audit. Before migrating, know its two caveats: such traits are not dyn-compatible, and their futures are not guaranteed to be `Send`.

## Bad

```rust
// requires async_trait crate; boxes every future on the heap
use async_trait::async_trait;

#[async_trait]
trait Repo {
    async fn get(&self, id: u64) -> anyhow::Result<String>;
    async fn save(&self, value: String) -> anyhow::Result<()>;
}

struct PgRepo;

#[async_trait]
impl Repo for PgRepo {
    async fn get(&self, id: u64) -> anyhow::Result<String> {
        Ok(format!("row-{id}"))
    }

    async fn save(&self, value: String) -> anyhow::Result<()> {
        let _ = value;
        Ok(())
    }
}
```

## Good

```rust
// native async fn in traits — no macro, no boxing
trait Repo {
    async fn get(&self, id: u64) -> anyhow::Result<String>;
    async fn save(&self, value: String) -> anyhow::Result<()>;
}

struct PgRepo;

impl Repo for PgRepo {
    async fn get(&self, id: u64) -> anyhow::Result<String> {
        Ok(format!("row-{id}"))
    }

    async fn save(&self, value: String) -> anyhow::Result<()> {
        let _ = value;
        Ok(())
    }
}
```

## Caveats

**Caveat 1: not dyn-compatible.** A trait with a native `async fn` is not dyn-compatible (object-safe), because each method returns an opaque `impl Future`. You cannot write `Box<dyn Repo>` with the definition above. Dynamic dispatch needs the future type erased into a `Pin<Box<dyn Future>>`. You can do that in two ways:

- Keep `#[async_trait]` for traits used as `dyn Trait`. It boxes every returned future.
- Write a small boxed-future adapter trait by hand and blanket-implement it for every type that implements the native trait. Callers that know the concrete type still get the unboxed version.

```rust
use std::future::Future;
use std::pin::Pin;

// native trait; `+ Send` on the future lets the adapter below box it as Send
trait Repo: Send + Sync {
    fn get(&self, id: u64) -> impl Future<Output = anyhow::Result<String>> + Send;
}

// dyn-compatible twin: the future is type-erased and boxed
trait DynRepo: Send + Sync {
    fn get(&self, id: u64) -> Pin<Box<dyn Future<Output = anyhow::Result<String>> + Send + '_>>;
}

impl<T: Repo> DynRepo for T {
    fn get(&self, id: u64) -> Pin<Box<dyn Future<Output = anyhow::Result<String>> + Send + '_>> {
        Box::pin(Repo::get(self, id))
    }
}

struct PgRepo;

impl Repo for PgRepo {
    async fn get(&self, id: u64) -> anyhow::Result<String> {
        Ok(format!("row-{id}"))
    }
}

fn make_repo() -> Box<dyn DynRepo> {
    Box::new(PgRepo) // generic code can still use `Repo` directly, unboxed
}
```

The `trait-variant` crate does **not** make a trait dyn-compatible. `#[trait_variant::make(RepoSend: Send)]` generates a `RepoSend` whose methods return `impl Future<Output = _> + Send`. That fixes `Send` (Caveat 2), but the return type is still opaque, so `Box<dyn RepoSend>` is rejected just like `Box<dyn Repo>`. Being `Send` and being dyn-compatible are separate properties.

**Caveat 2: futures are not `Send` by default.** On a multi-threaded Tokio runtime, spawned tasks need `Send` futures. A generic caller can't tell whether the future from a native `async fn` in a trait is `Send`. If you need `Send`, either:

- Use `#[trait_variant::make(TraitNameSend: Send)]` from the `trait-variant` crate to generate a `Send`-bounded variant for static dispatch.
- Write the method in desugared form with an explicit bound: `fn get(&self, id: u64) -> impl Future<Output = anyhow::Result<String>> + Send`.

```rust
use std::future::Future;

// explicit Send bound on the returned future
trait Repo {
    fn get(&self, id: u64) -> impl Future<Output = anyhow::Result<String>> + Send;
}

struct PgRepo;

impl Repo for PgRepo {
    // implementors can still write `async fn`
    async fn get(&self, id: u64) -> anyhow::Result<String> {
        Ok(format!("row-{id}"))
    }
}

fn spawn_get<R: Repo + Send + Sync + 'static>(repo: std::sync::Arc<R>) {
    tokio::spawn(async move { repo.get(1).await });
}
```

## When to Use Each Approach

| Scenario | Recommended approach |
|---|---|
| Static dispatch only (generics, `impl Trait`) | Native `async fn` in trait |
| Need `dyn Trait` | `#[async_trait]`, or a hand-written boxed-future adapter trait |
| Multi-threaded Tokio, spawned tasks, static dispatch | `trait-variant` `Send` variant or explicit `-> impl Future + Send` |
| Multi-threaded Tokio **and** `dyn Trait` | `#[async_trait]` (boxes futures as `Send` by default) |
| Single-threaded runtime / `LocalSet` | Native `async fn` in trait (no `Send` needed) |

## See Also

- [trait-dyn-vs-generic](trait.md#trait-dyn-vs-generic) - prefer `impl Trait` over `Box<dyn Trait>` when possible
- [async-async-fn-bounds](async.md#async-async-fn-bounds) - use `AsyncFn` bounds for higher-order async functions
- [async-tokio-runtime](async.md#async-tokio-runtime) - use Tokio for production async runtime

---

<a id="async-future-size"></a>

<!-- rule: async-future-size -->

# async-future-size

> Track the size of futures on hot paths and keep large values out of their state machines

## Why It Matters

An `async fn` compiles to a state machine. Its arguments and every local that lives across an `.await` are stored inside it, so a large argument or buffer makes every future of that type large. Big futures cost memcpy work when they are created, moved, boxed, or spawned, and they inflate the size of any future that awaits them. This only matters for functions called very often or spawned in large numbers, so measure first and fix the hot ones.

## Bad

```rust
// The 16 KiB array is a parameter, so it lives inside the future
async fn handle(buf: [u8; 16 * 1024]) -> usize {
    tokio::task::yield_now().await;
    buf.iter().filter(|&&b| b == b'\n').count()
}
```

## Good

```rust
use std::future::Future;

// Do the synchronous work before the async block; only the result is captured
fn handle(raw: &[u8]) -> impl Future<Output = usize> + use<> {
    let lines = raw.iter().filter(|&&b| b == b'\n').count();
    async move {
        tokio::task::yield_now().await;
        lines
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn handle_future_stays_small() {
        let fut = handle(b"a\nb\n");
        // Pick the limit from the first measurement, then guard against growth
        assert!(std::mem::size_of_val(&fut) <= 64);
    }
}
```

## Ways to Shrink a Future

- Pass large inputs by reference or as `Box<T>`/`Vec<T>` instead of by value.
- Drop big locals (or end their scope) before the next `.await`. A value with a destructor stays alive until the end of its scope.
- Move synchronous setup out of the `async` body, as above.
- Box a rarely used, large sub-future so it does not widen the common case.

## See Also

- [mem-assert-type-size](mem.md#mem-assert-type-size) - Guard type sizes with static assertions
- [mem-box-large-variant](mem.md#mem-box-large-variant) - Box large variants to shrink the whole
- [own-move-large](own.md#own-move-large) - Moving large values is not free
- [async-clone-before-await](async.md#async-clone-before-await) - What to hold across await points
- Source: Microsoft Pragmatic Rust Guidelines, M-ASYNC-STACK-SIZE

---

<a id="async-join-parallel"></a>

<!-- rule: async-join-parallel -->

# async-join-parallel

> Use `join!` or `try_join!` for concurrent independent futures

## Why It Matters

Awaiting futures sequentially takes the sum of their durations. `join!` runs futures concurrently, taking only as long as the slowest one. For independent operations like multiple API calls or parallel file reads, this can dramatically reduce latency.

## Bad

```rust
async fn fetch_data() -> (User, Posts, Comments) {
    // Sequential: 300ms total (100 + 100 + 100)
    let user = fetch_user().await;        // 100ms
    let posts = fetch_posts().await;      // 100ms  
    let comments = fetch_comments().await; // 100ms
    
    (user, posts, comments)
}

async fn read_configs() -> Result<(Config, Settings)> {
    // Sequential: 20ms + 20ms = 40ms
    let config = fs::read_to_string("config.toml").await?;
    let settings = fs::read_to_string("settings.json").await?;
    
    Ok((parse_config(&config)?, parse_settings(&settings)?))
}
```

## Good

```rust
use anyhow::Result;
use tokio::{fs, join, try_join};

async fn fetch_data() -> (User, Posts, Comments) {
    // Concurrent: ~100ms total (max of all three)
    let (user, posts, comments) = join!(
        fetch_user(),
        fetch_posts(),
        fetch_comments(),
    );

    (user, posts, comments)
}

async fn read_configs() -> Result<(Config, Settings)> {
    // Concurrent: ~20ms total
    let (config_str, settings_str) = try_join!(
        fs::read_to_string("config.toml"),
        fs::read_to_string("settings.json"),
    )?;

    Ok((parse_config(&config_str)?, parse_settings(&settings_str)?))
}

struct User;
struct Posts;
struct Comments;
struct Config;
struct Settings;
async fn fetch_user() -> User { User }
async fn fetch_posts() -> Posts { Posts }
async fn fetch_comments() -> Comments { Comments }
fn parse_config(_s: &str) -> Result<Config> { Ok(Config) }
fn parse_settings(_s: &str) -> Result<Settings> { Ok(Settings) }
```

## join! vs try_join!

```rust
use tokio::{join, try_join};

let future_a = async { 1 };
let future_b = async { 2 };
let future_c = async { 3 };
let fallible_a = async { Ok::<_, std::io::Error>(1) };
let fallible_b = async { Ok::<_, std::io::Error>(2) };
let fallible_c = async { Ok::<_, std::io::Error>(3) };

// join! - all futures run to completion, returns tuple
let (a, b, c) = join!(future_a, future_b, future_c);

// try_join! - short-circuits on first error
let (a, b, c) = try_join!(fallible_a, fallible_b, fallible_c)?;
// If fallible_b fails, returns Err immediately
// Other futures may still be running (cancellation is async)
```

## futures::join_all for Dynamic Collections

```rust
use anyhow::Result;
use futures::future::{join_all, try_join_all};

async fn fetch_all_users(ids: &[u64]) -> Vec<User> {
    let futures: Vec<_> = ids.iter()
        .map(|id| fetch_user(*id))
        .collect();

    join_all(futures).await
}

// With fallible futures
async fn try_fetch_all_users(ids: &[u64]) -> Result<Vec<User>> {
    let futures: Vec<_> = ids.iter()
        .map(|id| try_fetch_user(*id))
        .collect();

    try_join_all(futures).await
}

struct User { id: u64 }
async fn fetch_user(id: u64) -> User { User { id } }
async fn try_fetch_user(id: u64) -> Result<User> { Ok(User { id }) }
```

## Limiting Concurrency

```rust
use std::sync::Arc;
use anyhow::Result;
use futures::future::join_all;
use futures::stream::{self, StreamExt};
use tokio::sync::Semaphore;

async fn fetch_with_limit(ids: &[u64]) -> Vec<Result<User>> {
    stream::iter(ids)
        .map(|id| fetch_user(*id))
        .buffer_unordered(10)  // Max 10 concurrent requests
        .collect()
        .await
}

// Or with tokio::sync::Semaphore
async fn fetch_with_semaphore(ids: &[u64]) -> Vec<Result<User>> {
    let semaphore = Arc::new(Semaphore::new(10));

    let futures: Vec<_> = ids.iter().map(|id| {
        let semaphore = semaphore.clone();
        async move {
            let _permit = semaphore.acquire().await.unwrap();
            fetch_user(*id).await
        }
    }).collect();

    join_all(futures).await
}

struct User { id: u64 }
async fn fetch_user(id: u64) -> Result<User> { Ok(User { id }) }
```

## When NOT to Use join!

```rust
use std::sync::Arc;
use anyhow::Result;
use tokio::join;
use tokio::sync::Mutex;

// ❌ Dependent futures - must be sequential
async fn create_and_populate() -> Result<()> {
    let db = create_database().await?;   // Must complete first
    populate_tables(&db).await?;          // Depends on db
    Ok(())
}

// ❌ Short-circuiting logic
async fn find_first() -> Option<Data> {
    // Want to stop when one succeeds
    // Use select! instead
    None
}

// ❌ Shared mutable state
async fn bad_shared_state() {
    let counter = Arc::new(Mutex::new(0));
    // This might work but can cause contention
    join!(
        increment(counter.clone()),
        increment(counter.clone()),
    );
}

struct Db;
struct Data;
async fn create_database() -> Result<Db> { Ok(Db) }
async fn populate_tables(_db: &Db) -> Result<()> { Ok(()) }
async fn increment(counter: Arc<Mutex<u32>>) { *counter.lock().await += 1; }
```

## See Also

- [async-try-join](./async.md#async-try-join) - Error handling in concurrent futures
- [async-select-racing](./async.md#async-select-racing) - Racing futures
- [async-joinset-structured](./async.md#async-joinset-structured) - Dynamic task sets

---

<a id="async-joinset-structured"></a>

<!-- rule: async-joinset-structured -->

# async-joinset-structured

> Use `JoinSet` for managing dynamic collections of spawned tasks

## Why It Matters

When spawning a variable number of tasks, collecting `JoinHandle`s in a `Vec` and using `join_all` works but lacks flexibility. `JoinSet` provides a better abstraction: add/remove tasks dynamically, get results as they complete, and abort all on drop. It's the idiomatic way to manage task collections.

## Bad

```rust
// Manual handle management
let mut handles: Vec<JoinHandle<Result<Data>>> = Vec::new();

for url in urls {
    handles.push(tokio::spawn(fetch(url)));
}

// Wait for all, in order (not as they complete)
let results = futures::future::join_all(handles).await;

// No easy way to cancel all, handle errors progressively, or add more tasks
```

## Good

```rust
use tokio::task::JoinSet;

let urls = vec!["https://example.com".to_string()];
let mut set = JoinSet::new();

for url in urls {
    set.spawn(fetch(url.clone()));
}

// Process results as they complete
while let Some(result) = set.join_next().await {
    match result {
        Ok(Ok(data)) => process(data),
        Ok(Err(e)) => log::error!("Task failed: {}", e),
        Err(e) => log::error!("Task panicked: {}", e),
    }
}
// All tasks done, set is empty

struct Data;
async fn fetch(_url: String) -> anyhow::Result<Data> { Ok(Data) }
fn process(_data: Data) {}
```

## Dynamic Task Addition

```rust
use tokio::sync::mpsc;
use tokio::task::{JoinError, JoinSet};

async fn worker_pool(mut rx: mpsc::Receiver<Task>) {
    let mut set = JoinSet::new();
    let max_concurrent = 10;

    loop {
        tokio::select! {
            // Accept new tasks if under limit
            Some(task) = rx.recv(), if set.len() < max_concurrent => {
                set.spawn(process_task(task));
            }

            // Process completed tasks
            Some(result) = set.join_next() => {
                handle_result(result);
            }

            // Exit when no tasks and channel closed
            else => break,
        }
    }
}

struct Task;
async fn process_task(_task: Task) -> u32 { 0 }
fn handle_result(_result: Result<u32, JoinError>) {}
```

## Abort on Drop

```rust
use tokio::task::JoinSet;

async fn early_exit() {
    let mut set = JoinSet::new();
    set.spawn(long_running_task());
    set.spawn(another_task());

    // Early exit
    return;
}  // JoinSet dropped here - all tasks are aborted!

// Explicit abort
async fn explicit_abort() {
    let mut set = JoinSet::new();
    set.spawn(task());
    set.abort_all();  // Cancel all tasks
}

async fn long_running_task() {}
async fn another_task() {}
async fn task() {}
```

## Error Handling Pattern

```rust
use tokio::task::JoinSet;

async fn fetch_all(urls: &[String]) -> Vec<Result<Data, Error>> {
    let mut set = JoinSet::new();
    let mut results = Vec::new();

    for url in urls {
        set.spawn(fetch(url.clone()));
    }

    while let Some(join_result) = set.join_next().await {
        let result = match join_result {
            Ok(task_result) => task_result,
            Err(join_error) => {
                if join_error.is_panic() {
                    Err(Error::TaskPanicked)
                } else {
                    Err(Error::TaskCancelled)
                }
            }
        };
        results.push(result);
    }

    results
}

struct Data;
enum Error { TaskPanicked, TaskCancelled }
async fn fetch(_url: String) -> Result<Data, Error> { Ok(Data) }
```

## With Cancellation

```rust
use tokio::task::JoinSet;
use tokio_util::sync::CancellationToken;

async fn run_workers(shutdown: CancellationToken) {
    let mut set = JoinSet::new();

    for i in 0..4 {
        let token = shutdown.child_token();
        set.spawn(async move {
            loop {
                tokio::select! {
                    _ = token.cancelled() => break,
                    _ = do_work(i) => {}
                }
            }
        });
    }

    // Wait for shutdown
    shutdown.cancelled().await;

    // Abort remaining tasks
    set.abort_all();

    // Wait for all to finish (drain aborted tasks)
    while set.join_next().await.is_some() {}
}

async fn do_work(_worker: u32) {}
```

## Spawning with Context

```rust
use tokio::task::JoinSet;

let urls = vec!["https://example.com".to_string()];
let mut results: Vec<Option<Result<Data, Error>>> = urls.iter().map(|_| None).collect();
let mut set: JoinSet<(usize, Result<Data, Error>)> = JoinSet::new();

for (index, url) in urls.iter().enumerate() {
    let url = url.clone();
    set.spawn(async move {
        (index, fetch(&url).await)
    });
}

// Results include their index
while let Some(result) = set.join_next().await {
    if let Ok((index, data)) = result {
        results[index] = Some(data);
    }
}

struct Data;
struct Error;
async fn fetch(_url: &str) -> Result<Data, Error> { Ok(Data) }
```

## JoinSet vs join_all

| Feature | JoinSet | join_all |
|---------|---------|----------|
| Add tasks dynamically | Yes | No |
| Results as-completed | Yes | No (all at once) |
| Abort all on drop | Yes | No |
| Cancel individual | Yes | No |
| Memory efficient | Yes | Pre-allocates |

## See Also

- [async-join-parallel](./async.md#async-join-parallel) - Static concurrent futures
- [async-cancellation-token](./async.md#async-cancellation-token) - Cancellation patterns
- [async-try-join](./async.md#async-try-join) - Error handling in joins

---

<a id="async-mpsc-queue"></a>

<!-- rule: async-mpsc-queue -->

# async-mpsc-queue

> Use `mpsc` channels for async message queues between tasks

## Why It Matters

`tokio::sync::mpsc` (multi-producer, single-consumer) is the workhorse channel for async Rust. It provides async send/receive, backpressure via bounded capacity, and efficient cloning of senders. It's the default choice for task-to-task communication.

## Bad

```rust
use std::sync::mpsc;  // Wrong! Blocks the async runtime

let (tx, rx) = std::sync::mpsc::channel();

tokio::spawn(async move {
    tx.send("hello").unwrap();  // Might block
});

tokio::spawn(async move {
    let msg = rx.recv().unwrap();  // BLOCKS the executor thread!
});
```

## Good

```rust
use tokio::sync::mpsc;

let (tx, mut rx) = mpsc::channel::<String>(100);

tokio::spawn(async move {
    tx.send("hello".to_string()).await.unwrap();
});

tokio::spawn(async move {
    while let Some(msg) = rx.recv().await {
        println!("Received: {}", msg);
    }
});
```

## Sender Cloning

```rust
use tokio::sync::mpsc;

let (tx, mut rx) = mpsc::channel::<Event>(100);

// Multiple producers
for i in 0..10 {
    let tx = tx.clone();  // Cheap clone
    tokio::spawn(async move {
        tx.send(Event { source: i }).await.unwrap();
    });
}

// Drop original sender so channel closes when all clones dropped
drop(tx);

// Consumer
while let Some(event) = rx.recv().await {
    process(event);
}
// Loop exits when all senders dropped

struct Event { source: u32 }
fn process(_event: Event) {}
```

## Message Handler Pattern

```rust
use std::collections::HashMap;
use tokio::sync::{mpsc, oneshot};

enum Command {
    Get { key: String, reply: oneshot::Sender<Option<Value>> },
    Set { key: String, value: Value },
    Delete { key: String },
}

async fn run_store(mut commands: mpsc::Receiver<Command>) {
    let mut store = HashMap::new();

    while let Some(cmd) = commands.recv().await {
        match cmd {
            Command::Get { key, reply } => {
                let _ = reply.send(store.get(&key).cloned());
            }
            Command::Set { key, value } => {
                store.insert(key, value);
            }
            Command::Delete { key } => {
                store.remove(&key);
            }
        }
    }
}

// Usage
async fn client(tx: mpsc::Sender<Command>) -> Option<Value> {
    let (reply_tx, reply_rx) = oneshot::channel();

    tx.send(Command::Get {
        key: "foo".to_string(),
        reply: reply_tx
    }).await.unwrap();

    reply_rx.await.unwrap()
}

#[derive(Clone)]
struct Value;
```

## Graceful Shutdown

```rust
use tokio::sync::mpsc;
use tokio_util::sync::CancellationToken;

async fn worker(mut rx: mpsc::Receiver<Task>, shutdown: CancellationToken) {
    loop {
        tokio::select! {
            _ = shutdown.cancelled() => {
                // Drain remaining messages
                while let Ok(task) = rx.try_recv() {
                    process(task).await;
                }
                break;
            }
            Some(task) = rx.recv() => {
                process(task).await;
            }
            else => break,  // Channel closed
        }
    }
}

struct Task;
async fn process(_task: Task) {}
```

## WeakSender for Optional Producers

```rust
use tokio::sync::mpsc;

type Message = String;

let (tx, mut rx) = mpsc::channel::<Message>(100);
let weak = tx.downgrade();  // Doesn't keep channel alive

tokio::spawn(async move {
    // Strong sender - keeps channel alive
    tx.send("from strong".into()).await.unwrap();
});

tokio::spawn(async move {
    // Weak sender - may fail if strong senders dropped
    if let Some(tx) = weak.upgrade() {
        tx.send("from weak".into()).await.unwrap();
    }
});
```

## Permit Pattern

```rust
use tokio::sync::mpsc;

let (tx, _rx) = mpsc::channel::<String>(100);

// Reserve slot before preparing message
let permit = tx.reserve().await?;

// Now we have guaranteed capacity
let message = expensive_to_create_message();
permit.send(message);  // Never fails

// Useful when message creation is expensive
// and you don't want to create it if channel is full

fn expensive_to_create_message() -> String { "message".to_string() }
```

## See Also

- [async-bounded-channel](./async.md#async-bounded-channel) - Why bounded channels
- [async-oneshot-response](./async.md#async-oneshot-response) - Request-response with oneshot
- [async-broadcast-pubsub](./async.md#async-broadcast-pubsub) - Multiple consumers

---

<a id="async-no-lock-await"></a>

<!-- rule: async-no-lock-await -->

# async-no-lock-await

> Release `Mutex`/`RwLock` guards before `.await`: take what you need, drop the lock, do the async work, then lock briefly to write back

## Why It Matters

Holding a lock across an `.await` point can cause deadlocks and severely hurt performance. The task may be suspended while holding the lock, blocking all other tasks waiting for it - potentially indefinitely. With `std::sync::Mutex` it is worse: the guard is not `Send`, and another task polled on the same thread that tries to lock it blocks the runtime thread.

## Bad

```rust
use tokio::sync::Mutex;

async fn bad_update(state: &Mutex<State>) {
    let mut guard = state.lock().await;
    
    // BAD: Lock held across await!
    let data = fetch_from_network().await;
    
    guard.value = data;
}  // Lock finally released

// This can deadlock or starve other tasks

// WORSE: std::sync::Mutex guard held across await
async fn bad_std_mutex(data: &std::sync::Mutex<Vec<i32>>) {
    let mut guard = data.lock().unwrap();
    do_async_work().await;  // Guard held while suspended!
    guard.push(42);
}
```

## Good

```rust
use tokio::sync::Mutex;

async fn good_update(state: &Mutex<State>) {
    // Fetch data BEFORE taking the lock
    let data = fetch_from_network().await;
    
    // Lock only for the quick update
    let mut guard = state.lock().await;
    guard.value = data;
}  // Lock released immediately

// Alternative: Clone data out, process, then update
async fn good_update_v2(state: &Mutex<State>) {
    // Extract what we need
    let id = {
        let guard = state.lock().await;
        guard.id.clone()
    };  // Lock released!
    
    // Do async work without lock
    let data = fetch_by_id(id).await;
    
    // Quick update
    state.lock().await.value = data;
}
```

## The Problem Visualized

```rust
// Task A:
let guard = mutex.lock().await;    // Acquires lock
expensive_io().await;              // Suspended, still holding lock!
// ... many milliseconds pass ...
drop(guard);                       // Finally releases

// Task B, C, D:
let guard = mutex.lock().await;    // All blocked waiting for A!
```

## Patterns for Extraction

```rust
use tokio::sync::Mutex;

// Pattern 1: Clone out, process, update
async fn pattern_clone(state: &Mutex<State>) {
    let config = state.lock().await.config.clone();
    let result = process_with_io(&config).await;
    state.lock().await.result = result;
}

// Pattern 2: Compute closure, apply
async fn pattern_closure(state: &Mutex<State>) {
    let update = compute_update().await;
    
    state.lock().await.apply(update);
}

// Pattern 3: Message passing
async fn pattern_message(
    state: &Mutex<State>,
    tx: mpsc::Sender<Update>,
) {
    let update = compute_update().await;
    tx.send(update).await.unwrap();
}

// Separate task handles updates
async fn state_manager(
    state: Arc<Mutex<State>>,
    mut rx: mpsc::Receiver<Update>,
) {
    while let Some(update) = rx.recv().await {
        state.lock().await.apply(update);
    }
}
```

## Using RwLock

```rust
use tokio::sync::RwLock;

async fn read_heavy(state: &RwLock<State>) {
    // Multiple readers OK, but still don't hold across await
    let value = {
        let guard = state.read().await;
        guard.value.clone()
    };
    
    // Process without lock
    let result = process(value).await;
    
    // Write lock for update
    state.write().await.result = result;
}
```

## What Can Cross an Await

| Held across `.await` | Verdict |
|----------------------|---------|
| `std::sync::Mutex`/`RwLock` guard | No: can deadlock, and the future is not `Send` |
| `tokio::sync::Mutex`/`RwLock` guard | Allowed, but blocks every other task wanting the lock |
| Owned values, `Arc<T>` | Yes |
| References | Depends on lifetime |

## std::sync::Mutex vs tokio::sync::Mutex

Prefer `std::sync::Mutex` for work that does not span an `.await`: it is simpler and faster. Reach for `tokio::sync::Mutex` only when the lock must be held across an `.await` (rare; usually a sign to redesign).

```rust
// Quick, non-awaiting operation: std Mutex is fine
async fn quick_update(state: &std::sync::Mutex<State>) {
    state.lock().unwrap().counter += 1;  // No await inside lock scope
}
```

## Detection

```toml
# Cargo.toml
[lints.clippy]
await_holding_lock = "deny"
await_holding_refcell_ref = "deny"
```

## See Also

- [async-spawn-blocking](async.md#async-spawn-blocking) - Use spawn_blocking for CPU work
- [own-mutex-interior](own.md#own-mutex-interior) - Mutex usage
- [async-clone-before-await](async.md#async-clone-before-await) - Clone data before await
- [api-types-send](api.md#api-types-send) - Make public types and futures Send

---

<a id="async-oneshot-response"></a>

<!-- rule: async-oneshot-response -->

# async-oneshot-response

> Use `oneshot` channel for request-response patterns

## Why It Matters

When one task needs to send a request and wait for exactly one response, `oneshot` is the perfect fit. It's a single-use channel optimized for this pattern—no buffering, no clone overhead. Combined with `mpsc`, it enables clean actor-style message passing.

## Bad

```rust
// Using mpsc for single response - wasteful
let (tx, mut rx) = mpsc::channel::<Response>(1);
send_request().await;
let response = rx.recv().await.unwrap();
// Channel persists, could accidentally receive more

// Using shared state - complex
let result = Arc::new(Mutex::new(None));
send_request(result.clone()).await;
while result.lock().await.is_none() {
    tokio::time::sleep(Duration::from_millis(10)).await;  // Polling!
}
```

## Good

```rust
use tokio::sync::oneshot;

let (tx, rx) = oneshot::channel::<Response>();

// Send request with reply channel
send_request(Request { data, reply: tx }).await;

// Wait for response
let response = rx.await?;

// Channel is consumed - can't accidentally reuse
```

## Request-Response Pattern

```rust
use tokio::sync::{mpsc, oneshot};

enum Request {
    Get {
        key: String,
        reply: oneshot::Sender<Option<Value>>,
    },
    Set {
        key: String,
        value: Value,
        reply: oneshot::Sender<bool>,
    },
}

// Service handler
async fn service(mut rx: mpsc::Receiver<Request>) {
    let mut store = HashMap::new();
    
    while let Some(req) = rx.recv().await {
        match req {
            Request::Get { key, reply } => {
                let value = store.get(&key).cloned();
                let _ = reply.send(value);  // Ignore if receiver dropped
            }
            Request::Set { key, value, reply } => {
                store.insert(key, value);
                let _ = reply.send(true);
            }
        }
    }
}

// Client
async fn get_value(tx: &mpsc::Sender<Request>, key: &str) -> Option<Value> {
    let (reply_tx, reply_rx) = oneshot::channel();
    
    tx.send(Request::Get {
        key: key.to_string(),
        reply: reply_tx,
    }).await.ok()?;
    
    reply_rx.await.ok()?
}
```

## With Timeout

```rust
use tokio::time::{timeout, Duration};

async fn request_with_timeout(
    tx: &mpsc::Sender<Request>,
    key: &str,
) -> Result<Value, Error> {
    let (reply_tx, reply_rx) = oneshot::channel();
    
    tx.send(Request::Get {
        key: key.to_string(),
        reply: reply_tx,
    }).await.map_err(|_| Error::ServiceDown)?;
    
    timeout(Duration::from_secs(5), reply_rx)
        .await
        .map_err(|_| Error::Timeout)?
        .map_err(|_| Error::ServiceDown)?
        .ok_or(Error::NotFound)
}
```

## Error Handling

```rust
use tokio::sync::oneshot;

let (tx, rx) = oneshot::channel::<String>();

// Sender dropped without sending
drop(tx);
match rx.await {
    Ok(value) => println!("Got: {}", value),
    Err(oneshot::error::RecvError { .. }) => {
        println!("Sender dropped");
    }
}

// Receiver dropped before send
let (tx, rx) = oneshot::channel::<String>();
drop(rx);
match tx.send("hello".to_string()) {
    Ok(()) => println!("Sent"),
    Err(value) => println!("Receiver dropped, value: {}", value),
}
```

## Closed Detection

```rust
// Check if receiver is still waiting
let (tx, rx) = oneshot::channel::<i32>();

// In producer
if tx.is_closed() {
    println!("Receiver already gone, skip expensive computation");
} else {
    let result = expensive_computation();
    tx.send(result).ok();
}

// Async wait for close
let tx_clone = tx.clone();  // Note: can't actually clone, just showing concept
tokio::select! {
    _ = tx.closed() => println!("Receiver dropped"),
    result = compute() => { tx.send(result).ok(); }
}
```

## Response Type Wrapper

```rust
// Standardize request-response pattern
struct RpcRequest<Req, Res> {
    request: Req,
    reply: oneshot::Sender<Res>,
}

impl<Req, Res> RpcRequest<Req, Res> {
    fn new(request: Req) -> (Self, oneshot::Receiver<Res>) {
        let (tx, rx) = oneshot::channel();
        (RpcRequest { request, reply: tx }, rx)
    }
    
    fn respond(self, response: Res) {
        let _ = self.reply.send(response);
    }
}

// Usage
let (req, rx) = RpcRequest::new(GetUser { id: 42 });
tx.send(req).await?;
let user = rx.await?;
```

## See Also

- [async-mpsc-queue](./async.md#async-mpsc-queue) - Pair with oneshot for request-response
- [async-bounded-channel](./async.md#async-bounded-channel) - Channel sizing
- [async-select-racing](./async.md#async-select-racing) - Timeout patterns

---

<a id="async-select-racing"></a>

<!-- rule: async-select-racing -->

# async-select-racing

> Use `select!` to race futures and handle the first to complete

## Why It Matters

Sometimes you need the first result from multiple futures—timeout vs operation, cancellation vs work, or competing alternatives. `tokio::select!` lets you race futures and handle whichever completes first, while properly cancelling the others.

## Bad

```rust
// Can't express "whichever finishes first"
async fn fetch_with_fallback() -> Data {
    match fetch_primary().await {
        Ok(data) => data,
        Err(_) => fetch_fallback().await.unwrap(),  // Sequential, not racing
    }
}

// Manual timeout is error-prone
async fn fetch_with_timeout() -> Option<Data> {
    let start = Instant::now();
    loop {
        if start.elapsed() > Duration::from_secs(5) {
            return None;
        }
        // How do we check timeout while awaiting?
    }
}
```

## Good

```rust
use std::time::Duration;
use tokio::select;

async fn fetch_with_timeout() -> Result<Data, Error> {
    select! {
        result = fetch_data() => result,
        _ = tokio::time::sleep(Duration::from_secs(5)) => {
            Err(Error::Timeout)
        }
    }
}

async fn fetch_with_fallback() -> Data {
    select! {
        result = fetch_primary() => {
            match result {
                Ok(data) => data,
                Err(_) => fetch_fallback().await.unwrap()
            }
        }
        _ = tokio::time::sleep(Duration::from_secs(1)) => {
            // Primary too slow, use fallback
            fetch_fallback().await.unwrap()
        }
    }
}

struct Data;
#[derive(Debug)]
enum Error { Timeout, Failed }
async fn fetch_data() -> Result<Data, Error> { Ok(Data) }
async fn fetch_primary() -> Result<Data, Error> { Ok(Data) }
async fn fetch_fallback() -> Result<Data, Error> { Ok(Data) }
```

## select! Syntax

```rust
use tokio::select;
use tokio::sync::mpsc;

async fn syntax(mut channel: mpsc::Receiver<u32>, should_receive: bool) {
    select! {
        // Pattern = future => handler
        result = async_operation() => {
            // Handle result
            println!("Got: {:?}", result);
        }

        // Can bind with pattern matching
        Ok(data) = fallible_operation() => {
            process(data);
        }

        // Conditional branches with if guards
        msg = channel.recv(), if should_receive => {
            handle_message(msg);
        }

        // else branch for when all futures are disabled
        else => {
            println!("All branches disabled");
        }
    }
}

async fn async_operation() -> u32 { 1 }
async fn fallible_operation() -> Result<String, String> { Ok(String::new()) }
fn process(_data: String) {}
fn handle_message(_msg: Option<u32>) {}
```

## Cancellation Behavior

```rust
use tokio::select;

async fn select_example() {
    select! {
        _ = operation_a() => {
            println!("A completed first");
            // operation_b() is dropped/cancelled
        }
        _ = operation_b() => {
            println!("B completed first");
            // operation_a() is dropped/cancelled
        }
    }
}

// Futures are cancelled at their next .await point
// For immediate cancellation, futures must be cancel-safe

async fn operation_a() {}
async fn operation_b() {}
```

## Biased Selection

```rust
use tokio::select;
use tokio::sync::mpsc;

async fn prioritized(
    mut high_priority: mpsc::Receiver<u32>,
    mut low_priority: mpsc::Receiver<u32>,
) {
    // By default, select! randomly picks when multiple are ready
    // Use biased mode for deterministic priority
    select! {
        biased;  // Check branches in order

        msg = high_priority.recv() => handle_high(msg),
        msg = low_priority.recv() => handle_low(msg),
    }
    // Without biased, both channels have equal chance
    // when both have messages ready
}

fn handle_high(_msg: Option<u32>) {}
fn handle_low(_msg: Option<u32>) {}
```

## Loop with select!

```rust
use tokio::select;
use tokio::sync::mpsc;
use tokio_util::sync::CancellationToken;

async fn event_loop(
    mut commands: mpsc::Receiver<Command>,
    shutdown: CancellationToken,
) {
    loop {
        select! {
            _ = shutdown.cancelled() => {
                println!("Shutting down");
                break;
            }
            Some(cmd) = commands.recv() => {
                process_command(cmd).await;
            }
            else => {
                // commands channel closed
                break;
            }
        }
    }
}

struct Command;
async fn process_command(_cmd: Command) {}
```

## Racing Multiple of Same Type

```rust
use anyhow::Result;

// Race multiple servers for fastest response
async fn fastest_response(servers: &[String]) -> Result<Response> {
    let futures = servers.iter()
        .map(|s| Box::pin(fetch_from(s)))  // select_all requires Unpin futures
        .collect::<Vec<_>>();

    // select! requires static branches, use select_all for dynamic
    let (result, _index, _remaining) =
        futures::future::select_all(futures).await;

    result
}

struct Response;
async fn fetch_from(_server: &str) -> Result<Response> { Ok(Response) }
```

## Common Patterns

```rust
use std::time::Duration;
use tokio::select;
use tokio::time::sleep;
use tokio_util::sync::CancellationToken;

use Error::{Cancelled, Timeout};

async fn patterns(
    cancel_token: CancellationToken,
    shutdown: CancellationToken,
) -> Result<(), Error> {
    // Timeout
    let timed: Result<(), Error> = select! {
        result = operation() => result,
        _ = sleep(Duration::from_secs(5)) => Err(Timeout),
    };

    // Cancellation
    let cancelled: Result<(), Error> = select! {
        result = operation() => result,
        _ = cancel_token.cancelled() => Err(Cancelled),
    };

    // Interval with cancellation
    let mut interval = tokio::time::interval(Duration::from_secs(1));
    loop {
        select! {
            _ = shutdown.cancelled() => break,
            _ = interval.tick() => {
                do_periodic_work().await;
            }
        }
    }

    timed.and(cancelled)
}

#[derive(Debug)]
enum Error { Timeout, Cancelled }
async fn operation() -> Result<(), Error> { Ok(()) }
async fn do_periodic_work() {}
```

## See Also

- [async-cancellation-token](./async.md#async-cancellation-token) - Cancellation patterns
- [async-join-parallel](./async.md#async-join-parallel) - All futures, not racing
- [async-bounded-channel](./async.md#async-bounded-channel) - Channel operations in select

---

<a id="async-spawn-blocking"></a>

<!-- rule: async-spawn-blocking -->

# async-spawn-blocking

> Use `spawn_blocking` for CPU-intensive work

## Why It Matters

Async runtimes like Tokio use a small number of threads to handle many tasks. CPU-intensive or blocking operations on these threads starve other tasks. `spawn_blocking` moves such work to a dedicated thread pool.

## Bad

```rust
// BAD: Blocks the async runtime thread
async fn process_image(data: &[u8]) -> ProcessedImage {
    // CPU-intensive work on async thread!
    let resized = resize_image(data);      // Blocks!
    let compressed = compress(resized);     // Blocks!
    compressed
}

// BAD: Synchronous file I/O in async context
async fn read_large_file(path: &Path) -> Vec<u8> {
    std::fs::read(path).unwrap()  // Blocks the runtime!
}
```

## Good

```rust
use std::path::{Path, PathBuf};
use tokio::task;

// GOOD: Offload CPU work to blocking pool
async fn process_image(data: Vec<u8>) -> ProcessedImage {
    task::spawn_blocking(move || {
        let resized = resize_image(&data);
        compress(resized)
    })
    .await
    .expect("spawn_blocking failed")
}

// GOOD: Use async file I/O
async fn read_large_file(path: &Path) -> tokio::io::Result<Vec<u8>> {
    tokio::fs::read(path).await
}

// GOOD: Or spawn_blocking for unavoidable sync I/O
async fn read_with_sync_lib(path: PathBuf) -> Vec<u8> {
    task::spawn_blocking(move || {
        sync_library::read_file(&path)
    })
    .await
    .unwrap()
}

struct ProcessedImage(Vec<u8>);
fn resize_image(data: &[u8]) -> Vec<u8> { data.to_vec() }
fn compress(data: Vec<u8>) -> ProcessedImage { ProcessedImage(data) }
mod sync_library {
    pub fn read_file(path: &std::path::Path) -> Vec<u8> { std::fs::read(path).unwrap() }
}
```

## What Counts as Blocking

```text
// CPU-intensive operations
- Cryptographic operations (hashing, encryption)
- Image/video processing
- Compression/decompression
- Complex parsing
- Mathematical computations

// Blocking I/O
- std::fs operations
- Synchronous database drivers
- Synchronous HTTP clients
- Thread::sleep

// Example thresholds (rough guidelines):
// < 10µs: OK on async thread
// 10µs - 1ms: Consider spawn_blocking
// > 1ms: Definitely spawn_blocking
```

## Practical Examples

```rust
use std::io::Write;
use tokio::task;

// Password hashing (CPU-intensive)
async fn hash_password(password: String) -> String {
    task::spawn_blocking(move || {
        bcrypt::hash(password, bcrypt::DEFAULT_COST).unwrap()
    })
    .await
    .unwrap()
}

// JSON parsing of large documents
async fn parse_large_json(data: String) -> serde_json::Value {
    task::spawn_blocking(move || {
        serde_json::from_str(&data).unwrap()
    })
    .await
    .unwrap()
}

// Compression
async fn compress_data(data: Vec<u8>) -> Vec<u8> {
    task::spawn_blocking(move || {
        let mut encoder = flate2::write::GzEncoder::new(
            Vec::new(),
            flate2::Compression::default(),
        );
        encoder.write_all(&data).unwrap();
        encoder.finish().unwrap()
    })
    .await
    .unwrap()
}
```

## spawn_blocking vs spawn

```rust
// spawn: Runs async code on runtime threads
tokio::spawn(async {
    // Async code here
    some_async_operation().await;
});

// spawn_blocking: Runs sync code on blocking thread pool
tokio::task::spawn_blocking(|| {
    // Synchronous, possibly CPU-intensive code
    heavy_computation();
});

// spawn_blocking returns JoinHandle that can be awaited
let result = tokio::task::spawn_blocking(|| {
    expensive_sync_operation()
}).await?;

async fn some_async_operation() {}
fn heavy_computation() {}
fn expensive_sync_operation() -> u64 { 42 }
```

## Rayon for Parallel CPU Work

```rust
use tokio::task;

// For parallel CPU work, consider Rayon inside spawn_blocking
async fn parallel_process(items: Vec<Item>) -> Vec<Output> {
    task::spawn_blocking(move || {
        use rayon::prelude::*;
        items.par_iter()
            .map(|item| cpu_intensive_transform(item))
            .collect()
    })
    .await
    .unwrap()
}

struct Item;
struct Output;
fn cpu_intensive_transform(_item: &Item) -> Output { Output }
```

## See Also

- [async-tokio-fs](async.md#async-tokio-fs) - Use tokio::fs for async file I/O
- [async-no-lock-await](async.md#async-no-lock-await) - Don't hold locks across await
- [async-yield-points](async.md#async-yield-points) - Yield in long CPU-bound async loops

---

<a id="async-tokio-fs"></a>

<!-- rule: async-tokio-fs -->

# async-tokio-fs

> Use `tokio::fs` instead of `std::fs` in async code

## Why It Matters

`std::fs` operations are blocking—they stop the current thread until the syscall completes. In async code, this blocks the executor thread, preventing it from running other tasks. `tokio::fs` wraps filesystem operations in `spawn_blocking`, keeping the executor responsive.

## Bad

```rust
async fn process_files(paths: &[PathBuf]) -> Result<Vec<String>> {
    let mut contents = Vec::new();
    
    for path in paths {
        // BLOCKS the entire executor thread!
        let data = std::fs::read_to_string(path)?;
        contents.push(data);
    }
    
    Ok(contents)
}

// While reading a file, NO other tasks can run on this thread
```

## Good

```rust
use std::io::Result;
use std::path::PathBuf;
use tokio::fs;

async fn process_files(paths: &[PathBuf]) -> Result<Vec<String>> {
    let mut contents = Vec::new();

    for path in paths {
        // Non-blocking: allows other tasks to run
        let data = fs::read_to_string(path).await?;
        contents.push(data);
    }

    Ok(contents)
}

// Even better: concurrent reads
async fn process_files_concurrent(paths: &[PathBuf]) -> Result<Vec<String>> {
    let futures: Vec<_> = paths.iter()
        .map(|path| fs::read_to_string(path))
        .collect();

    futures::future::try_join_all(futures).await
}
```

## tokio::fs API

```rust
use tokio::fs;

// Reading
let contents = fs::read_to_string("file.txt").await?;
let bytes = fs::read("file.bin").await?;

// Writing
fs::write("output.txt", "contents").await?;

// File operations
let file = fs::File::open("file.txt").await?;
let file = fs::File::create("new.txt").await?;

// Directory operations
fs::create_dir("new_dir").await?;
fs::create_dir_all("nested/dir/path").await?;
fs::remove_dir("empty_dir").await?;
fs::remove_dir_all("dir_with_contents").await?;

// Metadata
let metadata = fs::metadata("file.txt").await?;
let canonical = fs::canonicalize("./relative").await?;

// Rename/remove
fs::rename("old.txt", "new.txt").await?;
fs::remove_file("file.txt").await?;

// Read directory
let mut entries = fs::read_dir("some_dir").await?;
while let Some(entry) = entries.next_entry().await? {
    println!("{}", entry.path().display());
}
```

## Async File I/O

```rust
use tokio::fs::File;
use tokio::io::{AsyncReadExt, AsyncWriteExt, AsyncBufReadExt, BufReader};

// Read with buffer
let mut file = File::open("large.bin").await?;
let mut buffer = vec![0u8; 4096];
let bytes_read = file.read(&mut buffer).await?;

// Read all
let mut contents = Vec::new();
file.read_to_end(&mut contents).await?;

// Write
let mut file = File::create("output.bin").await?;
file.write_all(b"data").await?;
file.flush().await?;

// Buffered line reading
let file = File::open("lines.txt").await?;
let reader = BufReader::new(file);
let mut lines = reader.lines();

while let Some(line) = lines.next_line().await? {
    println!("{}", line);
}
```

## When std::fs is Acceptable

```rust
// Startup/initialization (before async runtime)
fn main() {
    let config = std::fs::read_to_string("config.toml")
        .expect("config file required");

    tokio::runtime::Runtime::new()
        .unwrap()
        .block_on(run_with_config(config));
}

async fn run_with_config(_config: String) {}
```

```rust
// Single-threaded current_thread runtime (less impact)
#[tokio::main(flavor = "current_thread")]
async fn main() {
    // Still prefer tokio::fs, but impact is lower
}

// When file operations are rare and quick
// (e.g., reading small config once per hour)
```

## Performance Considerations

```rust
use tokio::fs;

let entries: Vec<std::fs::DirEntry> = std::fs::read_dir(".")?.collect::<Result<_, _>>()?;

// tokio::fs uses spawn_blocking internally
// For many small files, the overhead adds up

// Batch operations when possible
let paths: Vec<_> = entries.iter()
    .map(|e| e.path())
    .collect();

let contents = futures::future::try_join_all(
    paths.iter().map(|p| fs::read_to_string(p))
).await?;

// For heavy I/O, consider memory-mapped files
// (requires unsafe or mmap crate)
```

## See Also

- [async-spawn-blocking](./async.md#async-spawn-blocking) - How tokio::fs works internally
- [async-tokio-runtime](./async.md#async-tokio-runtime) - Runtime configuration
- [err-context-chain](./err.md#err-context-chain) - Adding path context to IO errors

---

<a id="async-tokio-runtime"></a>

<!-- rule: async-tokio-runtime -->

# async-tokio-runtime

> Configure Tokio runtime appropriately for your workload

## Why It Matters

Tokio's default multi-threaded runtime isn't always optimal. CPU-bound work needs different configuration than IO-bound work. Incorrect configuration leads to poor performance, blocked workers, or resource exhaustion. Understanding runtime options lets you tune for your specific use case.

## Bad

```rust
// Default runtime for everything - not optimal
#[tokio::main]
async fn main() {
    // CPU-heavy work on async executor starves IO tasks
    for data in datasets {
        let result = heavy_computation(data).await;
    }
}

// Single-threaded when multi-threaded is needed
#[tokio::main(flavor = "current_thread")]
async fn main() {
    // Can't utilize multiple cores for concurrent tasks
    for _ in 0..1000 {
        tokio::spawn(async { /* IO work */ });
    }
}
```

## Good

```rust
use futures::future::join_all;

// Multi-threaded for concurrent IO (default)
#[tokio::main]
async fn main() {
    let urls = vec!["https://example.com".to_string()];

    // Good for many concurrent network connections
    let handles: Vec<_> = urls.iter()
        .map(|url| tokio::spawn(fetch(url.clone())))
        .collect();

    join_all(handles).await;
}

async fn fetch(url: String) -> usize { url.len() }
```

```rust
// Current-thread for single-threaded scenarios
#[tokio::main(flavor = "current_thread")]
async fn main() {
    // Good for single-connection clients, simpler debugging
    let client = Client::new();
    client.run().await;
}

struct Client;
impl Client {
    fn new() -> Self { Client }
    async fn run(&self) {}
}
```

```rust
// Custom configuration
#[tokio::main(worker_threads = 4)]
async fn main() {
    // Limit to 4 worker threads
}
```

```rust
// Or manual setup for more control
fn main() {
    let runtime = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(4)
        .enable_all()
        .thread_name("my-worker")
        .build()
        .unwrap();

    runtime.block_on(async_main());
}

async fn async_main() {}
```

## Runtime Types

| Runtime | Use Case | Configuration |
|---------|----------|---------------|
| Multi-thread | IO-bound, many connections | `#[tokio::main]` (default) |
| Current-thread | CLI tools, tests, single connection | `flavor = "current_thread"` |
| Custom | Fine-tuned performance | `Builder::new_*()` |

## Worker Thread Tuning

```rust
use tokio::runtime::Builder;

// std::thread::available_parallelism() is stable since Rust 1.59
// and respects cgroup CPU quotas (unlike the unmaintained num_cpus crate)
let parallelism = std::thread::available_parallelism()
    .map(|n| n.get())
    .unwrap_or(1);

// IO-bound: more threads than cores can help
let io_runtime = Builder::new_multi_thread()
    .worker_threads(parallelism * 2)  // IO can benefit from oversubscription
    .max_blocking_threads(32)         // For spawn_blocking calls
    .enable_io()
    .enable_time()
    .build()?;

// CPU-bound: match core count
let cpu_runtime = Builder::new_multi_thread()
    .worker_threads(parallelism)      // No benefit from more than cores
    .build()?;
```

## Multiple Runtimes

```rust
use std::future::Future;
use tokio::runtime::{Builder, Runtime};

// Separate runtimes for different workloads
struct App {
    io_runtime: Runtime,
    cpu_runtime: Runtime,
}

impl App {
    fn new() -> Self {
        Self {
            io_runtime: Builder::new_multi_thread()
                .worker_threads(8)
                .thread_name("io-worker")
                .build()
                .unwrap(),
            cpu_runtime: Builder::new_multi_thread()
                .worker_threads(4)
                .thread_name("cpu-worker")
                .build()
                .unwrap(),
        }
    }

    fn spawn_io<F>(&self, future: F)
    where F: Future + Send + 'static, F::Output: Send + 'static
    {
        self.io_runtime.spawn(future);
    }

    fn spawn_cpu<F>(&self, task: F)
    where F: FnOnce() + Send + 'static
    {
        self.cpu_runtime.spawn_blocking(task);
    }
}
```

## Runtime in Tests

```rust
// Single test runtime
#[tokio::test]
async fn test_single() {
    assert!(true);
}

// Multi-threaded test
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn test_concurrent() {
    let (tx, rx) = tokio::sync::oneshot::channel();
    tokio::spawn(async move { tx.send(42).unwrap() });
    assert_eq!(rx.await.unwrap(), 42);
}

// Custom runtime in test
#[test]
fn test_with_custom_runtime() {
    let rt = Builder::new_current_thread().build().unwrap();
    rt.block_on(async {
        // test code
    });
}
```

## See Also

- [async-spawn-blocking](./async.md#async-spawn-blocking) - Handling blocking code
- [async-no-lock-await](./async.md#async-no-lock-await) - Avoiding lock issues
- [async-joinset-structured](./async.md#async-joinset-structured) - Managing spawned tasks
- [async-yield-points](async.md#async-yield-points) - Yield in long CPU-bound async loops

---

<a id="async-try-join"></a>

<!-- rule: async-try-join -->

# async-try-join

> Use `try_join!` for concurrent fallible operations with early return on error

## Why It Matters

When running multiple fallible operations concurrently, `try_join!` returns `Err` as soon as any future fails, without waiting for the others. This provides fail-fast behavior while still running operations in parallel. For many operations, use `futures::future::try_join_all`.

## Bad

```rust
// Sequential - slow and no early return benefit
async fn fetch_all() -> Result<(A, B, C)> {
    let a = fetch_a().await?;  // If this fails, we wait for nothing
    let b = fetch_b().await?;  // But if this fails, we waited for A
    let c = fetch_c().await?;
    Ok((a, b, c))
}

// join! ignores errors
async fn fetch_all() -> (Result<A>, Result<B>, Result<C>) {
    let (a, b, c) = join!(fetch_a(), fetch_b(), fetch_c());
    // All complete even if first one failed
    (a, b, c)  // Now we have to handle three Results
}
```

## Good

```rust
use anyhow::Result;
use futures::future::try_join_all;
use tokio::try_join;

async fn fetch_all() -> Result<(A, B, C)> {
    // Concurrent AND fail-fast
    let (a, b, c) = try_join!(
        fetch_a(),
        fetch_b(),
        fetch_c(),
    )?;

    Ok((a, b, c))
}

// For dynamic collections
async fn fetch_users(ids: &[u64]) -> Result<Vec<User>> {
    let futures: Vec<_> = ids.iter()
        .map(|id| fetch_user(*id))
        .collect();

    try_join_all(futures).await
}

struct A;
struct B;
struct C;
struct User { id: u64 }
async fn fetch_a() -> Result<A> { Ok(A) }
async fn fetch_b() -> Result<B> { Ok(B) }
async fn fetch_c() -> Result<C> { Ok(C) }
async fn fetch_user(id: u64) -> Result<User> { Ok(User { id }) }
```

## Error Handling Patterns

```rust
use anyhow::Result;
use futures::TryFutureExt;
use futures::future::try_join_all;
use tokio::try_join;

#[derive(Debug, thiserror::Error)]
enum Error {
    #[error(transparent)]
    Io(#[from] std::io::Error),
}

// Different error types - need common error type
async fn mixed_operations() -> Result<(A, B), Error> {
    let (a, b) = try_join!(
        fetch_a().map_err(Error::from),  // Convert errors
        fetch_b().map_err(Error::from),
    )?;
    Ok((a, b))
}

// Collect all results, then handle errors
async fn all_or_nothing(ids: &[u64]) -> Result<Vec<User>> {
    try_join_all(ids.iter().map(|id| fetch_user(*id))).await
}

// Collect successes, log failures
async fn best_effort(ids: &[u64]) -> Vec<User> {
    let results = futures::future::join_all(
        ids.iter().map(|id| fetch_user(*id))
    ).await;

    results.into_iter()
        .filter_map(|r| match r {
            Ok(user) => Some(user),
            Err(e) => {
                log::warn!("Failed to fetch user: {}", e);
                None
            }
        })
        .collect()
}

struct A;
struct B;
struct User { id: u64 }
async fn fetch_a() -> Result<A, std::io::Error> { Ok(A) }
async fn fetch_b() -> Result<B, std::io::Error> { Ok(B) }
async fn fetch_user(id: u64) -> Result<User> { Ok(User { id }) }
```

## Cancellation Behavior

```rust
use anyhow::Result;
use tokio::try_join;

#[derive(Debug, thiserror::Error)]
#[error("fetch failed")]
struct Error;

// try_join! cancels remaining futures on error
async fn with_cancellation() -> Result<()> {
    // If fetch_a() fails, fetch_b() and fetch_c() are dropped
    // But "dropped" != "immediately stopped"
    // They stop at their next .await point

    try_join!(
        async {
            fetch_a().await?;
            cleanup_a().await;  // May not run if other future fails
            Ok::<_, Error>(())
        },
        async {
            fetch_b().await?;
            cleanup_b().await;  // May not run if other future fails
            Ok::<_, Error>(())
        },
    )?;

    Ok(())
}

// For guaranteed cleanup, use Drop guards or explicit handling

async fn fetch_a() -> Result<(), Error> { Ok(()) }
async fn fetch_b() -> Result<(), Error> { Ok(()) }
async fn cleanup_a() {}
async fn cleanup_b() {}
```

## With Timeout

```rust
use futures::TryFutureExt;
use tokio::time::{timeout, Duration};
use tokio::try_join;

async fn fetch_with_timeout() -> Result<(A, B), Error> {
    timeout(
        Duration::from_secs(10),
        async { try_join!(fetch_a(), fetch_b()) }
    )
    .await
    .map_err(|_| Error::Timeout)?
}

// Per-operation timeout
async fn individual_timeouts() -> Result<(A, B), Error> {
    try_join!(
        timeout(Duration::from_secs(5), fetch_a())
            .map_err(|_| Error::Timeout)
            .and_then(|r| async { r }),
        timeout(Duration::from_secs(5), fetch_b())
            .map_err(|_| Error::Timeout)
            .and_then(|r| async { r }),
    )
}

#[derive(Debug)]
enum Error { Timeout }
struct A;
struct B;
async fn fetch_a() -> Result<A, Error> { Ok(A) }
async fn fetch_b() -> Result<B, Error> { Ok(B) }
```

## try_join! vs FuturesUnordered

```rust
use anyhow::Result;
use futures::stream::{FuturesUnordered, StreamExt};
use tokio::try_join;

async fn run() -> Result<()> {
    // try_join!: wait for all, fail fast
    let (a, b, c) = try_join!(fetch(1), fetch(2), fetch(3))?;

    // FuturesUnordered: process as they complete
    let mut futures = FuturesUnordered::new();
    futures.push(fetch(1));
    futures.push(fetch(2));
    futures.push(fetch(3));

    while let Some(result) = futures.next().await {
        match result {
            Ok(data) => process(data),
            Err(e) => return Err(e),  // Can fail fast manually
        }
    }
    Ok(())
}

async fn fetch(id: u64) -> Result<u64> { Ok(id) }
fn process(_data: u64) {}
```

## See Also

- [async-join-parallel](./async.md#async-join-parallel) - Non-fallible concurrent futures
- [async-select-racing](./async.md#async-select-racing) - First-to-complete semantics
- [err-question-mark](./err.md#err-question-mark) - Error propagation

---

<a id="async-watch-latest"></a>

<!-- rule: async-watch-latest -->

# async-watch-latest

> Use `watch` channel for sharing the latest value with multiple observers

## Why It Matters

`watch` is optimized for scenarios where receivers only care about the most recent value, not the history of changes. Unlike `broadcast`, slow receivers don't lag—they simply skip intermediate values. This is perfect for configuration, state, or status that should always reflect the current situation.

## Bad

```rust
// Using broadcast when only latest value matters
let (tx, _) = broadcast::channel::<Config>(100);

// Receivers might process stale configs if they're slow
// And they waste time processing intermediate values

// Using mpsc with buffered stale values
let (tx, mut rx) = mpsc::channel::<Status>(100);
// Receiver might process outdated statuses
```

## Good

```rust
use tokio::sync::watch;

let (tx, rx) = watch::channel(Config::default());

// Multiple observers
let rx1 = rx.clone();
let rx2 = rx.clone();

// Observer 1: waits for changes
tokio::spawn(async move {
    let mut rx = rx1;
    while rx.changed().await.is_ok() {
        let config = rx.borrow();
        apply_config(&*config);
    }
});

// Observer 2: also sees all changes
tokio::spawn(async move {
    let mut rx = rx2;
    while rx.changed().await.is_ok() {
        let config = rx.borrow();
        log_config_change(&*config);
    }
});

// Update the value
tx.send(Config::new())?;
```

## watch Semantics

```rust
use tokio::sync::watch;

let (tx, mut rx) = watch::channel("initial");

// Immediate read - no waiting
assert_eq!(*rx.borrow(), "initial");

// Wait for change
tx.send("updated")?;
rx.changed().await?;
assert_eq!(*rx.borrow(), "updated");

// Multiple rapid updates - receiver sees latest
tx.send("v1")?;
tx.send("v2")?;
tx.send("v3")?;
rx.changed().await?;
assert_eq!(*rx.borrow(), "v3");  // Skipped v1, v2
```

## Configuration Reload Pattern

```rust
use tokio::sync::watch;
use std::sync::Arc;

#[derive(PartialEq)]
struct AppConfig {
    log_level: Level,
    max_connections: usize,
}

async fn config_watcher(tx: watch::Sender<Arc<AppConfig>>) {
    loop {
        tokio::time::sleep(Duration::from_secs(60)).await;
        
        if let Ok(new_config) = reload_config_from_disk() {
            // Only notifies if value actually changed
            tx.send_if_modified(|current| {
                if **current != new_config {
                    *current = Arc::new(new_config);
                    true
                } else {
                    false
                }
            });
        }
    }
}

async fn worker(mut config_rx: watch::Receiver<Arc<AppConfig>>) {
    loop {
        tokio::select! {
            _ = config_rx.changed() => {
                let config = config_rx.borrow().clone();
                reconfigure(&config);
            }
            _ = do_work() => {}
        }
    }
}
```

## State Machine Updates

```rust
#[derive(Clone, PartialEq)]
enum ConnectionState {
    Disconnected,
    Connecting,
    Connected,
    Error(String),
}

struct Connection {
    state_tx: watch::Sender<ConnectionState>,
    state_rx: watch::Receiver<ConnectionState>,
}

impl Connection {
    async fn wait_connected(&mut self) -> Result<(), Error> {
        loop {
            let state = self.state_rx.borrow().clone();
            match state {
                ConnectionState::Connected => return Ok(()),
                ConnectionState::Error(e) => return Err(Error::Connection(e)),
                _ => {
                    self.state_rx.changed().await?;
                }
            }
        }
    }
}
```

## Borrow vs Clone

```rust
use tokio::sync::watch;

let (tx, rx) = watch::channel(vec![1, 2, 3]);

// borrow() returns Ref - must not hold across await
{
    let data = rx.borrow();
    println!("{:?}", *data);
}  // Ref dropped here

// For use across await, clone the data
let data = rx.borrow().clone();
some_async_operation().await;
use_data(&data);  // Safe

// Or use borrow_and_update() to mark as seen
let data = rx.borrow_and_update().clone();
```

## watch vs broadcast vs mpsc

| Feature | watch | broadcast | mpsc |
|---------|-------|-----------|------|
| Receivers | Multiple | Multiple | Single |
| Message delivery | Latest only | All messages | All messages |
| Slow receiver | Skips to latest | Lags/misses | Backpressure |
| Clone required | No | Yes | No |
| Best for | Config, status | Events | Work queues |

## See Also

- [async-broadcast-pubsub](./async.md#async-broadcast-pubsub) - When history matters
- [async-mpsc-queue](./async.md#async-mpsc-queue) - Work queue patterns
- [async-cancellation-token](./async.md#async-cancellation-token) - Related pattern

---

<a id="async-yield-points"></a>

<!-- rule: async-yield-points -->

# async-yield-points

> Add `yield_now().await` points to long CPU-bound loops in async code so they do not starve other tasks

## Why It Matters

An async task only gives up its thread at an `.await` that returns `Pending`. A loop that does CPU work without I/O never reaches one, so every other task on that worker waits until the loop ends. Yield at regular intervals so the runtime can schedule other work. Pick an interval where the cost of a task switch is small compared with the work done between yields; tens of microseconds of work per yield is a reasonable starting point.

## Bad

```rust
async fn checksum_all(blobs: &[Vec<u8>]) -> u64 {
    let mut total = 0u64;
    // No await point: this task holds its worker thread until the loop ends
    for blob in blobs {
        total = total.wrapping_add(checksum(blob));
    }
    total
}

fn checksum(bytes: &[u8]) -> u64 {
    bytes.iter().map(|&b| u64::from(b)).sum()
}
```

## Good

```rust
use tokio::task::yield_now;

const ITEMS_PER_YIELD: usize = 64;

async fn checksum_all(blobs: &[Vec<u8>]) -> u64 {
    let mut total = 0u64;
    for (i, blob) in blobs.iter().enumerate() {
        total = total.wrapping_add(checksum(blob));
        // Hand the thread back every so often
        if (i + 1) % ITEMS_PER_YIELD == 0 {
            yield_now().await;
        }
    }
    total
}

fn checksum(bytes: &[u8]) -> u64 {
    bytes.iter().map(|&b| u64::from(b)).sum()
}
```

## Notes

- A loop that already awaits I/O on each iteration yields on its own; add explicit yields only for CPU-bound stretches.
- If one unit of work can take milliseconds or more, move it to a blocking thread instead. See [async-spawn-blocking](async.md#async-spawn-blocking).
- Tune `ITEMS_PER_YIELD` by measuring, not by guessing. Yielding too often wastes time on task switches.

## See Also

- [async-spawn-blocking](async.md#async-spawn-blocking) - Move heavy CPU work off the async workers
- [async-tokio-runtime](async.md#async-tokio-runtime) - Runtime configuration and worker threads
- [conc-rayon-par-iter](conc.md#conc-rayon-par-iter) - Data parallelism for CPU-bound work
- Source: Microsoft Pragmatic Rust Guidelines, M-YIELD-POINTS
