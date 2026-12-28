use crate::json::{self, Value};
use std::cmp::Ordering;
use std::io::{self, Read};

pub fn answer(input: &[u8]) -> Value {
    match json::parse(input) {
        Ok(v) => {
            let text = json::encode(&v);
            json::object(vec![
                ("canonical", json::string(&text)),
                ("sha256", json::string(&sha256(text.as_bytes()))),
            ])
        }
        Err(reason) => json::object(vec![("refused", json::string(reason))]),
    }
}
/// The identity of a value: the hash of its canonical encoding.
pub fn identity(v: &Value) -> String {
    format!("sha256:{}", sha256(json::encode(v).as_bytes()))
}
/// Bytes from lowercase hexadecimal digits, two per byte. Anything else is refused:
/// a sign, an uppercase digit, an odd number of digits.
pub fn unhex(s: &str) -> Option<Vec<u8>> {
    let digit = |b: u8| b.is_ascii_digit() || (b'a'..=b'f').contains(&b);
    if !s.len().is_multiple_of(2) || !s.bytes().all(digit) {
        return None;
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).ok())
        .collect()
}
fn hex_digest(digest: [u8; 32]) -> String {
    digest.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn sha256(input: &[u8]) -> String {
    hex_digest(digest(input))
}

pub fn sha256_reader(input: impl Read) -> io::Result<String> {
    digest_reader(input).map(hex_digest)
}

pub fn digest(input: &[u8]) -> [u8; 32] {
    digest_reader(input).expect("a byte slice is readable")
}

fn compress(h: &mut [u32; 8], chunk: &[u8; 64]) {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];
    let mut w = [0u32; 64];
    for (i, &part) in chunk.as_chunks::<4>().0.iter().enumerate() {
        w[i] = u32::from_be_bytes(part)
    }
    for i in 16..64 {
        let a = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
        let b = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16]
            .wrapping_add(a)
            .wrapping_add(w[i - 7])
            .wrapping_add(b);
    }
    let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut z] = *h;
    for i in 0..64 {
        let s = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
        let ch = (e & f) ^ (!e & g);
        let t = z
            .wrapping_add(s)
            .wrapping_add(ch)
            .wrapping_add(K[i])
            .wrapping_add(w[i]);
        let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
        let maj = (a & b) ^ (a & c) ^ (b & c);
        z = g;
        g = f;
        f = e;
        e = d.wrapping_add(t);
        d = c;
        c = b;
        b = a;
        a = t.wrapping_add(s0).wrapping_add(maj);
    }
    for (x, y) in h.iter_mut().zip([a, b, c, d, e, f, g, z]) {
        *x = x.wrapping_add(y)
    }
}

fn digest_reader(mut input: impl Read) -> io::Result<[u8; 32]> {
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
        0x5be0cd19,
    ];
    let mut data = [0; 8192];
    let mut length = 0u64;
    let mut pending = 0;
    loop {
        let read = match input.read(&mut data[pending..]) {
            Ok(0) => break,
            Ok(read) => read,
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
            Err(error) => return Err(error),
        };
        length = length.wrapping_add(read as u64);
        let buffered = pending + read;
        let (blocks, tail) = data[..buffered].as_chunks::<64>();
        for block in blocks {
            compress(&mut h, block);
        }
        pending = tail.len();
        data.copy_within(buffered - pending..buffered, 0);
    }
    let padded = if pending < 56 { 64 } else { 128 };
    data[pending..padded].fill(0);
    data[pending] = 0x80;
    data[padded - 8..padded].copy_from_slice(&length.wrapping_mul(8).to_be_bytes());
    for block in data[..padded].as_chunks::<64>().0 {
        compress(&mut h, block);
    }
    let mut out = [0u8; 32];
    for (i, v) in h.iter().enumerate() {
        out[i * 4..i * 4 + 4].copy_from_slice(&v.to_be_bytes());
    }
    Ok(out)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn hashes_a_stream_across_partial_blocks() {
        let bytes: Vec<u8> = (0..121).collect();
        let stream = (&bytes[..31]).chain(&bytes[31..]);
        assert_eq!(
            sha256_reader(stream).unwrap(),
            "335a461692b30bba1d647cc71604e88e676c90e4c22455d0b8c83f4bd7c8ac9b"
        );
    }

    #[test]
    fn hashes() {
        assert_eq!(
            sha256(b""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
        assert_eq!(
            sha256(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }
}

/// The fields a core-key preimage has. Any other is refused.
const PREIMAGE: [&str; 4] = ["obligation", "kind", "inputs", "provider"];
/// The fields a record's inputs have. Any other is refused, except a name that
/// starts with `x-`, which the record schema allows there and nowhere else.
const INPUTS: [&str; 9] = [
    "specified_by",
    "targets",
    "closure",
    "artifacts",
    "tools",
    "config",
    "declared",
    "expect",
    "mapping",
];
/// The fields of a preimage's provider, of an entry of its tools and of an entry of its artifacts.
const PROVIDER: [&str; 3] = ["name", "version", "protocol"];
const TOOL: [&str; 2] = ["name", "digest"];
const ARTIFACT: [&str; 2] = ["artifact", "produced_by_core_key"];
/// An object that has a field outside `known` and not allowed by `open`.
fn has_unknown(v: Option<&Value>, known: &[&str], open: fn(&str) -> bool) -> bool {
    match v {
        Some(Value::Object(fields)) => fields
            .iter()
            .any(|(k, _)| !known.contains(&k.as_str()) && !open(k)),
        _ => false,
    }
}
/// The fields a preimage has that its definition closes, at every level it closes them.
fn unknown_field(v: &Value) -> bool {
    let closed = |_: &str| false;
    let inputs = v.opt("inputs");
    let entries = |name: &str, known: &[&str]| match inputs.and_then(|i| i.opt(name)) {
        Some(Value::Array(a)) => a.iter().any(|e| has_unknown(Some(e), known, closed)),
        _ => false,
    };
    has_unknown(Some(v), &PREIMAGE, closed)
        || has_unknown(inputs, &INPUTS, |k| k.starts_with("x-"))
        || has_unknown(v.opt("provider"), &PROVIDER, closed)
        || entries("tools", &TOOL)
        || entries("artifacts", &ARTIFACT)
}
/// The arrays in a preimage's inputs that are sets.
const SETS: [&str; 5] = ["specified_by", "targets", "closure", "declared", "mapping"];
/// The core key of an evidence record from its preimage, or why it has none.
/// Every set holds texts only, sorted as the canonical encoding sorts keys, with no
/// repeats.
pub fn core_key(v: &Value) -> Result<String, &'static str> {
    if !matches!(v, Value::Object(_)) {
        return Err("not-an-object");
    }
    let inputs = v.opt("inputs");
    if v.opt("platform").is_some() || inputs.is_some_and(|i| i.opt("platform").is_some()) {
        return Err("platform-in-core-key");
    }
    let unknown = unknown_field(v);
    if unknown {
        return Err("unknown-field");
    }
    for name in SETS {
        if let Some(Value::Array(a)) = inputs.and_then(|i| i.opt(name)) {
            let texts = a.iter().all(|m| matches!(m, Value::String(_)));
            let sorted = texts && a.windows(2).all(|w| match (&w[0], &w[1]) {
                (Value::String(x), Value::String(y)) => json::key_order(x, y) == Ordering::Less,
                _ => false,
            });
            if !sorted {
                return Err("unsorted-set");
            }
        }
    }
    Ok(identity(v))
}
pub fn key(v: &Value) -> Value {
    match core_key(v) {
        Ok(k) => json::object(vec![("core_key", json::string(&k))]),
        Err(reason) => json::object(vec![("refused", json::string(reason))]),
    }
}
#[cfg(test)]
mod key_tests {
    use super::*;
    #[test]
    fn rejects_non_sets_and_platform() {
        let v = json::parse(br#"{"inputs":{"targets":["b","a"]}}"#).unwrap();
        assert_eq!(key(&v).get("refused").str(), "unsorted-set");
        let v = json::parse(br#"{"inputs":{"targets":["a","a"]}}"#).unwrap();
        assert_eq!(core_key(&v), Err("unsorted-set"));
        let v = json::parse(br#"{"inputs":{"platform":{}}}"#).unwrap();
        assert_eq!(key(&v).get("refused").str(), "platform-in-core-key");
        let v = json::parse(br#"{"platform":"p"}"#).unwrap();
        assert_eq!(core_key(&v), Err("platform-in-core-key"));
        // A preimage is an object, and a set holds texts only, also when it has one member (issue 530).
        for text in ["[]", "0", "null", "\"x\""] {
            let v = json::parse(text.as_bytes()).unwrap();
            assert_eq!(core_key(&v), Err("not-an-object"), "{text}");
        }
        for set in ["[null]", "[1]", r#"["a",1]"#, r#"[["a"],["b"]]"#] {
            let text = format!(r#"{{"inputs":{{"targets":{set}}}}}"#);
            let v = json::parse(text.as_bytes()).unwrap();
            assert_eq!(core_key(&v), Err("unsorted-set"), "{set}");
        }
    }
    #[test]
    fn keys_what_it_accepts() {
        let v = json::parse(br#"{"inputs":{"targets":["a","b"]}}"#).unwrap();
        assert_eq!(core_key(&v), Ok(identity(&v)));
        assert_eq!(
            identity(&json::parse(b"{}").unwrap()),
            "sha256:44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"
        );
        // Sets are ordered by UTF-16 code units, as the canonical encoding orders keys.
        let v = json::parse("{\"inputs\":{\"closure\":[\"\u{1f600}\",\"\u{ff5e}\"]}}".as_bytes())
            .unwrap();
        assert!(core_key(&v).is_ok());
        for set in SETS {
            for members in [r#"["b","a"]"#, r#"["a","a"]"#, r#"["a",1]"#] {
                let text = format!(r#"{{"inputs":{{"{set}":{members}}}}}"#);
                let v = json::parse(text.as_bytes()).unwrap();
                assert_eq!(core_key(&v), Err("unsorted-set"), "{text}");
            }
        }
        let v = json::parse(br#"{"inputs":{},"extra":1}"#).unwrap();
        assert_eq!(core_key(&v), Err("unknown-field"));
        let v = json::parse(br#"{"inputs":{"platform":null}}"#).unwrap();
        assert_eq!(core_key(&v), Err("platform-in-core-key"));
        // Every level the definition closes is closed (issue 227); only the
        // inputs are open, and only to names that start with `x-`.
        for text in [
            r#"{"x-note":1}"#,
            r#"{"inputs":{"bogus":1}}"#,
            r#"{"inputs":{"X-note":1}}"#,
            r#"{"inputs":{"x":1}}"#,
            r#"{"provider":{"name":"p","extra":1}}"#,
            r#"{"provider":{"x-note":1}}"#,
            r#"{"inputs":{"tools":[{"name":"t","digest":"d"},{"name":"u","extra":1}]}}"#,
            r#"{"inputs":{"tools":[{"x-note":1}]}}"#,
            r#"{"inputs":{"artifacts":[{"artifact":"a","produced_by_core_key":"k","extra":1}]}}"#,
            r#"{"inputs":{"artifacts":[{"x-note":1}]}}"#,
        ] {
            let v = json::parse(text.as_bytes()).unwrap();
            assert_eq!(core_key(&v), Err("unknown-field"), "{text}");
        }
        for text in [
            r#"{"inputs":{"x-note":1,"x-":{"anything":[1]}}}"#,
            r#"{"provider":{"name":"p","version":"1","protocol":"0.2"}}"#,
            r#"{"inputs":{"tools":[{"name":"t","digest":"d"}],"artifacts":[{"artifact":"a","produced_by_core_key":"k"}]}}"#,
            r#"{"inputs":{"specified_by":[],"targets":[],"closure":[],"config":"c","declared":[],"expect":"holds","mapping":[]}}"#,
        ] {
            let v = json::parse(text.as_bytes()).unwrap();
            assert_eq!(core_key(&v), Ok(identity(&v)), "{text}");
        }
        // A platform keeps its own reason beside an unknown field.
        let v = json::parse(br#"{"inputs":{"platform":1,"bogus":1}}"#).unwrap();
        assert_eq!(core_key(&v), Err("platform-in-core-key"));
        let v = json::parse(br#"{"platform":null}"#).unwrap();
        assert_eq!(core_key(&v), Err("platform-in-core-key"));
    }
    #[test]
    fn hexadecimal() {
        assert_eq!(unhex("00ff1a"), Some(vec![0, 255, 26]));
        assert_eq!(unhex("00FF"), None);
        assert_eq!(unhex(""), Some(vec![]));
        assert_eq!(unhex("abc"), None);
        assert_eq!(unhex("+a"), None);
        assert_eq!(unhex("zz"), None);
        assert_eq!(unhex("\u{e9}"), None);
    }
}
