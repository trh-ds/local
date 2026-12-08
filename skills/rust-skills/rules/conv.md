# `conv-` rules

Each section below is one rule; its id is the anchor (`#<rule-id>`).

---

<a id="conv-asmut-mutable"></a>

<!-- rule: conv-asmut-mutable -->

# conv-asmut-mutable

> Accept `impl AsMut<T>` for flexible mutable borrowed inputs instead of concrete mutable references

## Why It Matters

`AsMut<T>` is the mutable mirror of `AsRef<T>`. Accepting `impl AsMut<[u8]>` instead of `&mut Vec<u8>` lets callers pass `&mut Vec<u8>`, `&mut [u8]`, or `&mut [u8; N]` arrays without any conversion overhead. This widens the function's usefulness without changing its implementation or runtime cost. Reserve it for genuinely generic write targets — not every `&mut T` parameter needs this treatment.

## Bad

```rust
// Only accepts &mut Vec<u8>; arrays and slices are excluded
fn fill_zeros(buf: &mut Vec<u8>) {
    for b in buf.iter_mut() {
        *b = 0;
    }
}

fn main() {
    let mut data = vec![1u8, 2, 3];
    fill_zeros(&mut data);

    // Compile error — cannot pass &mut [u8; 3] or &mut [u8]
    // let mut arr = [1u8, 2, 3];
    // fill_zeros(&mut arr);
}
```

## Good

```rust
// Accepts Vec<u8>, [u8; N], &mut [u8] — any type that lends &mut [u8]
fn fill_zeros(mut buf: impl AsMut<[u8]>) {
    for b in buf.as_mut().iter_mut() {
        *b = 0;
    }
}

fn verify(mut buf: impl AsMut<[u8]>) -> bool {
    buf.as_mut().iter().all(|&b| b == 0)
}

fn main() {
    let mut vec_buf = vec![1u8, 2, 3];
    fill_zeros(&mut vec_buf);
    assert!(verify(&mut vec_buf));

    let mut arr_buf = [1u8, 2, 3, 4];
    fill_zeros(&mut arr_buf);
    assert!(verify(&mut arr_buf));

    let mut slice_buf = [5u8, 6, 7];
    fill_zeros(slice_buf.as_mut());
    assert!(verify(slice_buf.as_mut()));
}
```

## When Not to Use

- If the function only ever receives `&mut SomeConcreteType`, keep the concrete type — generics add compile time and cognitive overhead for no gain.
- Avoid combining `AsMut` with `AsRef` on the same parameter unless the API genuinely needs both read and write access.
- Don't use `AsMut` as a substitute for a trait that captures domain semantics; name the abstraction properly.

## See Also

- [api-impl-asref](api.md#api-impl-asref) - the read-only counterpart for borrowed inputs
- [own-slice-over-vec](own.md#own-slice-over-vec) - prefer `&[T]` over `&Vec<T>` for immutable slices

---

<a id="conv-fromstr-parsing"></a>

<!-- rule: conv-fromstr-parsing -->

# conv-fromstr-parsing

> Implement `FromStr` to enable `str::parse` for string-to-type conversions

## Why It Matters

`FromStr` is the single standard hook for parsing a `&str` into a typed value. Implementing it unlocks the idiomatic `.parse::<T>()` call, integrates with CLI argument parsers (clap, argh), and is the expected interface for serde string-deserializable types. A bespoke `fn parse_foo(s: &str)` forces callers to learn a private name and breaks generic code that constrains `T: FromStr`.

## Bad

```rust
#[derive(Debug)]
enum Color { Red, Green, Blue }

// Callers must know this private name; no `.parse()` support
fn parse_color(s: &str) -> Result<Color, String> {
    match s {
        "red"   => Ok(Color::Red),
        "green" => Ok(Color::Green),
        "blue"  => Ok(Color::Blue),
        other   => Err(format!("unknown color: {other}")),
    }
}

fn main() {
    let c = parse_color("red").unwrap();
}
```

## Good

```rust
use std::str::FromStr;
use std::fmt;

#[derive(Debug, PartialEq)]
enum Color { Red, Green, Blue }

#[derive(Debug)]
struct ParseColorError(String);

impl fmt::Display for ParseColorError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "unknown color: {}", self.0)
    }
}

impl std::error::Error for ParseColorError {}

impl FromStr for Color {
    type Err = ParseColorError;

    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "red"   => Ok(Color::Red),
            "green" => Ok(Color::Green),
            "blue"  => Ok(Color::Blue),
            other   => Err(ParseColorError(other.to_owned())),
        }
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    // Standard idiom — works with clap, config parsers, etc.
    let c: Color = "green".parse()?;
    assert_eq!(c, Color::Green);
    Ok(())
}
```

## Notes

- Use a concrete `Err` type, not `String`, so callers can pattern-match on parse failures.
- `FromStr` pairs naturally with `Display`: if you can parse it in, you should be able to print it out.
- For infallible string conversions (e.g., wrapping a `String` in a newtype), consider `From<&str>` or `From<String>` instead.
- CLI crates like `clap` detect `FromStr` automatically via the `value_parser` attribute macro.

## See Also

- [conv-tryfrom-fallible](conv.md#conv-tryfrom-fallible) - `TryFrom` for fallible non-string conversions
- [type-newtype-validated](type.md#type-newtype-validated) - newtypes for validated data like `Email`, `Url`
- [api-parse-dont-validate](api.md#api-parse-dont-validate) - parse into validated types at boundaries

---

<a id="conv-tryfrom-fallible"></a>

<!-- rule: conv-tryfrom-fallible -->

# conv-tryfrom-fallible

> Implement `TryFrom` for fallible conversions instead of ad-hoc conversion functions

## Why It Matters

`TryFrom`/`TryInto` is the standard trait pair for conversions that can fail. Implementing `TryFrom<T>` automatically provides `TryInto` for callers (API Guidelines C-CONV-TRAITS), enabling ergonomic `.try_into()?` at call sites. It integrates naturally with the `?` operator, ecosystem crates, and generic bounds that constrain `T: TryFrom<U>`. Ad-hoc conversion functions scatter the conversion surface and deprive callers of these benefits.

## Bad

```rust
use std::io;

struct Port(u16);

// Bespoke function — callers must know its name, can't use `.try_into()`
fn port_from_u32(n: u32) -> Result<Port, String> {
    if n > u16::MAX as u32 {
        return Err(format!("port {} out of range", n));
    }
    Ok(Port(n as u16))
}

fn main() {
    let p = port_from_u32(8080).unwrap();
}
```

## Good

```rust
use std::fmt;

#[derive(Debug)]
struct Port(u16);

#[derive(Debug)]
struct PortError(u32);

impl fmt::Display for PortError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "port {} is out of range (0–65535)", self.0)
    }
}

impl std::error::Error for PortError {}

impl TryFrom<u32> for Port {
    type Error = PortError;

    fn try_from(value: u32) -> Result<Self, Self::Error> {
        u16::try_from(value)
            .map(Port)
            .map_err(|_| PortError(value))
    }
}

fn accept_port(n: u32) -> Result<Port, PortError> {
    // Callers use the standard `.try_into()?` idiom
    n.try_into()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let p: Port = 8080_u32.try_into()?;
    println!("port: {}", p.0);
    Ok(())
}
```

## Notes

- Implement `TryFrom`, not `TryInto`; the blanket impl provides `TryInto` automatically (mirrors the `From`/`Into` relationship).
- Use a concrete error type, not `String` or `Box<dyn Error>`, so callers can match on it.
- When the conversion is truly infallible, implement `From` instead.

## Infallible Conversions

Every `From` impl also gives a `TryFrom` impl whose error type is `Infallible`. Since Rust 1.100 `Infallible` is an alias of the never type `!`, so the `Err` case is statically impossible and you can destructure irrefutably.

```rust
fn main() {
    let Ok(wide) = u64::try_from(5_u32);
    assert_eq!(wide, 5);
}
```

## See Also

- [api-from-not-into](api.md#api-from-not-into) - implement `From`, not `Into`, for the same reason
- [conv-fromstr-parsing](conv.md#conv-fromstr-parsing) - standard hook for string→type parsing
- [type-never-diverge](type.md#type-never-diverge) - `!` and `Infallible` as an impossible error type
- [api-parse-dont-validate](api.md#api-parse-dont-validate) - parse into validated types at boundaries
