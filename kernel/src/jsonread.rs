//! Reading one JSON text from a provider or an executor, at any depth, without
//! recursion, so that a line nested a million deep is read whole and costs no stack.
//!
//! Read strictly (a check), the canonical encoding's refusals hold at every depth.
//! A text that is not JSON is `not-json`, whatever else is wrong with it. Otherwise
//! the first fault in reading order counts (rule 10 there): `duplicate-key`,
//! `not-an-integer` (a fraction, an exponent, or an integer beyond 2^53 - 1) or
//! `invalid-string` (half of a UTF-16 pair). Read loosely (a session), any valid JSON is accepted: a
//! number that is not such an integer reads as null, a repeated key keeps its last
//! value, and half a pair becomes U+FFFD. Either way the depth is measured, and
//! nothing deeper than `KEPT` is kept: a container below that reads as null.
use crate::json::Value;
use std::collections::{HashMap, HashSet};

/// How deep values are kept.
pub const KEPT: usize = 64;

enum Frame {
    Array {
        items: Vec<Value>,
        kept: bool,
    },
    Object {
        /// The members kept, in order; a member a later repeat of its key replaced
        /// is `None` until the object closes.
        fields: Vec<Option<(String, Value)>>,
        /// Where each kept key's member is in `fields`, so that a repeat is found
        /// in one look and the time to read an object grows with its size.
        at: HashMap<String, usize>,
        keys: HashSet<String>,
        key: String,
        kept: bool,
    },
}

/// The value of a JSON text, and how deeply it nests.
pub fn parse(text: &str, strict: bool) -> Result<(Value, usize), &'static str> {
    members(text, strict).map(|(v, deepest, _)| (v, deepest))
}

type ParsedMembers = (Value, usize, Vec<(String, usize)>);

/// The value of a JSON text, how deeply it nests, and, when it is an object, how
/// deeply the text nests under each of its members, counted from the object
/// itself as the first level. A member whose value holds no list or object is
/// not listed. Measured on the text, so it holds below `KEPT` too.
pub fn members(text: &str, strict: bool) -> Result<ParsedMembers, &'static str> {
    let mut p = Parser {
        s: text,
        pos: 0,
        strict,
        fault: None,
    };
    let mut stack: Vec<Frame> = Vec::new();
    let mut deepest = 0;
    let mut under: Vec<(String, usize)> = Vec::new();
    loop {
        p.ws();
        let mut value = match p.peek() {
            Some(open @ (b'{' | b'[')) => {
                p.pos += 1;
                let kept = stack.len() < KEPT;
                deepest = deepest.max(stack.len() + 1);
                if let Some(Frame::Object { key, .. }) = stack.first() {
                    match under.last_mut() {
                        Some((k, d)) if *k == *key => *d = (*d).max(stack.len() + 1),
                        _ => under.push((key.clone(), stack.len() + 1)),
                    }
                }
                p.ws();
                if open == b'[' {
                    if p.take(b']') {
                        empty(kept, false)
                    } else {
                        stack.push(Frame::Array {
                            items: Vec::new(),
                            kept,
                        });
                        continue;
                    }
                } else if p.take(b'}') {
                    empty(kept, true)
                } else {
                    let mut keys = HashSet::new();
                    let key = p.key(&mut keys)?;
                    stack.push(Frame::Object {
                        fields: Vec::new(),
                        at: HashMap::new(),
                        keys,
                        key,
                        kept,
                    });
                    continue;
                }
            }
            Some(b'"') => Value::String(p.string()?),
            Some(b't') => p.literal("true", Value::Bool(true))?,
            Some(b'f') => p.literal("false", Value::Bool(false))?,
            Some(b'n') => p.literal("null", Value::Null)?,
            Some(b'-' | b'0'..=b'9') => p.number()?,
            _ => return Err("not-json"),
        };
        // A value is complete: give it to the container it is in, and close every
        // container that ends after it.
        loop {
            let frame = match stack.last_mut() {
                None => {
                    p.ws();
                    if p.pos != p.s.len() {
                        return Err("not-json");
                    }
                    return match p.fault {
                        Some(reason) => Err(reason),
                        None => Ok((value, deepest, under)),
                    };
                }
                Some(f) => f,
            };
            match frame {
                Frame::Array { items, kept } => {
                    if *kept {
                        items.push(value);
                    }
                }
                Frame::Object {
                    fields,
                    at,
                    key,
                    kept,
                    ..
                } => {
                    if *kept {
                        // A repeated key keeps its last value, in the last place.
                        let key = std::mem::take(key);
                        if let Some(earlier) = at.insert(key.clone(), fields.len()) {
                            fields[earlier] = None;
                        }
                        fields.push(Some((key, value)));
                    }
                }
            }
            p.ws();
            if p.take(b',') {
                if let Frame::Object { keys, key, .. } = frame {
                    p.ws();
                    *key = p.key(keys)?;
                }
                break;
            }
            let close = match frame {
                Frame::Array { .. } => b']',
                Frame::Object { .. } => b'}',
            };
            if !p.take(close) {
                return Err("not-json");
            }
            value = match stack.pop() {
                Some(Frame::Array { items, kept: true }) => Value::Array(items),
                Some(Frame::Object {
                    fields, kept: true, ..
                }) => Value::Object(fields.into_iter().flatten().collect()),
                _ => Value::Null,
            };
        }
    }
}

fn empty(kept: bool, object: bool) -> Value {
    match (kept, object) {
        (false, _) => Value::Null,
        (true, false) => Value::Array(Vec::new()),
        (true, true) => Value::Object(Vec::new()),
    }
}

struct Parser<'a> {
    s: &'a str,
    pos: usize,
    strict: bool,
    /// The first fault of a text that is JSON so far, when it is read strictly.
    /// Reading goes on after it, because the text can still turn out not to be JSON.
    fault: Option<&'static str>,
}
impl Parser<'_> {
    fn note(&mut self, reason: &'static str) {
        self.fault.get_or_insert(reason);
    }
    fn peek(&self) -> Option<u8> {
        self.s.as_bytes().get(self.pos).copied()
    }
    fn ws(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\n' | b'\r' | b'\t')) {
            self.pos += 1;
        }
    }
    fn take(&mut self, b: u8) -> bool {
        let found = self.peek() == Some(b);
        if found {
            self.pos += 1;
        }
        found
    }
    fn literal(&mut self, word: &str, v: Value) -> Result<Value, &'static str> {
        if !self.s[self.pos..].starts_with(word) {
            return Err("not-json");
        }
        self.pos += word.len();
        Ok(v)
    }
    /// An object's key and the colon after it. When reading strictly, a key seen
    /// before in the same object is a fault where it is written again, before its value.
    fn key(&mut self, keys: &mut HashSet<String>) -> Result<String, &'static str> {
        if self.peek() != Some(b'"') {
            return Err("not-json");
        }
        let key = self.string()?;
        if !keys.insert(key.clone()) && self.strict {
            self.note("duplicate-key");
        }
        self.ws();
        if !self.take(b':') {
            return Err("not-json");
        }
        Ok(key)
    }
    fn hex(&mut self) -> Result<u32, &'static str> {
        let digits = self.s.get(self.pos..self.pos + 4).ok_or("not-json")?;
        if !digits.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err("not-json");
        }
        self.pos += 4;
        u32::from_str_radix(digits, 16).map_err(|_| "not-json")
    }
    fn half_pair(&mut self) -> char {
        if self.strict {
            self.note("invalid-string");
        }
        '\u{fffd}'
    }
    fn string(&mut self) -> Result<String, &'static str> {
        self.pos += 1;
        let mut out = String::new();
        loop {
            let c = self.s[self.pos..].chars().next().ok_or("not-json")?;
            self.pos += c.len_utf8();
            match c {
                '"' => return Ok(out),
                '\\' => {
                    let e = self.peek().ok_or("not-json")?;
                    self.pos += 1;
                    out.push(match e {
                        b'"' => '"',
                        b'\\' => '\\',
                        b'/' => '/',
                        b'b' => '\u{8}',
                        b'f' => '\u{c}',
                        b'n' => '\n',
                        b'r' => '\r',
                        b't' => '\t',
                        b'u' => {
                            let n = self.hex()?;
                            if (0xd800..=0xdbff).contains(&n) {
                                let rest = &self.s[self.pos..];
                                let low = if rest.starts_with("\\u") {
                                    let at = self.pos;
                                    self.pos += 2;
                                    let low = self.hex()?;
                                    if (0xdc00..=0xdfff).contains(&low) {
                                        Some(low)
                                    } else {
                                        self.pos = at;
                                        None
                                    }
                                } else {
                                    None
                                };
                                match low {
                                    Some(low) => char::from_u32(
                                        0x10000 + ((n - 0xd800) << 10) + (low - 0xdc00),
                                    )
                                    .ok_or("invalid-string")?,
                                    None => self.half_pair(),
                                }
                            } else if (0xdc00..=0xdfff).contains(&n) {
                                self.half_pair()
                            } else {
                                char::from_u32(n).ok_or("invalid-string")?
                            }
                        }
                        _ => return Err("not-json"),
                    });
                }
                c if c < ' ' => return Err("not-json"),
                c => out.push(c),
            }
        }
    }
    fn digits(&mut self) -> usize {
        let start = self.pos;
        while matches!(self.peek(), Some(b'0'..=b'9')) {
            self.pos += 1;
        }
        self.pos - start
    }
    fn number(&mut self) -> Result<Value, &'static str> {
        let start = self.pos;
        self.take(b'-');
        match self.peek() {
            Some(b'0') => self.pos += 1,
            Some(b'1'..=b'9') => {
                self.digits();
            }
            _ => return Err("not-json"),
        }
        let integer_end = self.pos;
        let mut integer = true;
        if self.take(b'.') {
            integer = false;
            if self.digits() == 0 {
                return Err("not-json");
            }
        }
        if matches!(self.peek(), Some(b'e' | b'E')) {
            integer = false;
            self.pos += 1;
            if matches!(self.peek(), Some(b'+' | b'-')) {
                self.pos += 1;
            }
            if self.digits() == 0 {
                return Err("not-json");
            }
        }
        let n = self.s[start..integer_end]
            .parse::<i64>()
            .ok()
            .filter(|n| integer && n.unsigned_abs() <= 9007199254740991);
        match n {
            Some(n) => Ok(Value::Number(n)),
            None if self.strict => {
                self.note("not-an-integer");
                Ok(Value::Null)
            }
            None => Ok(Value::Null),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json;
    fn strict(s: &str) -> Result<String, &'static str> {
        parse(s, true).map(|(v, _)| json::encode(&v))
    }
    fn loose(s: &str) -> Result<String, &'static str> {
        parse(s, false).map(|(v, _)| json::encode(&v))
    }
    #[test]
    fn reads_what_the_strict_parser_reads() {
        for s in [
            r#"{"a":[1,-2,{"b":null}],"c":"x\u00e9\ud83d\ude00\n","d":true,"e":false,"f":{}}"#,
            "[]",
            "\"\"",
            "0",
            " [ 1 , 2 ] ",
            r#"{"z":1,"a":2}"#,
        ] {
            assert_eq!(
                strict(s),
                Ok(json::encode(&json::parse(s.as_bytes()).unwrap())),
                "{s}"
            );
        }
        for s in [
            "{",
            "[1,]",
            "{\"a\"}",
            "{\"a\":1,}",
            "01",
            "1.",
            "\"\\x\"",
            "[1 2]",
            "tru",
            "{} x",
            "",
            "\"a",
        ] {
            assert_eq!(strict(s), Err("not-json"), "{s}");
            assert_eq!(loose(s), Err("not-json"), "{s}");
        }
    }
    #[test]
    fn strict_refusals_at_any_depth() {
        assert_eq!(strict(r#"{"x":{"a":1,"a":2}}"#), Err("duplicate-key"));
        assert_eq!(strict(r#"{"x":[1.0]}"#), Err("not-an-integer"));
        assert_eq!(strict("1e3"), Err("not-an-integer"));
        assert_eq!(strict("9007199254740992"), Err("not-an-integer"));
        assert_eq!(strict("-9007199254740991"), Ok("-9007199254740991".into()));
        assert_eq!(strict("99999999999999999999999"), Err("not-an-integer"));
        assert_eq!(strict(r#"["\ud800"]"#), Err("invalid-string"));
        assert_eq!(strict(r#""\udc00""#), Err("invalid-string"));
        assert_eq!(strict(r#""\ud800\u0041""#), Err("invalid-string"));
        // Not JSON, whatever was wrong before; otherwise the first fault (issue 530).
        assert_eq!(strict(r#"{"a":1,"a":2"#), Err("not-json"));
        assert_eq!(strict(r#"["\ud800", x]"#), Err("not-json"));
        assert_eq!(strict("[1.5] x"), Err("not-json"));
        assert_eq!(strict(r#"{"a":1,"a":1.5}"#), Err("duplicate-key"));
        assert_eq!(strict(r#"[1.5,"\ud800"]"#), Err("not-an-integer"));
        assert_eq!(strict(r#"["\ud800",1.5]"#), Err("invalid-string"));
    }
    #[test]
    fn loose_reading() {
        assert_eq!(
            loose(r#"{"v":1.5,"w":1,"w":2}"#),
            Ok(r#"{"v":null,"w":2}"#.into())
        );
        assert_eq!(loose(r#""\ud800A""#), Ok("\"\u{fffd}A\"".into()));
        assert_eq!(loose(r#""\ud800\u0041""#), Ok("\"\u{fffd}A\"".into()));
    }
    #[test]
    fn depth_without_recursion() {
        let deep = |n: usize| format!("{}{}", "[".repeat(n), "]".repeat(n));
        assert_eq!(parse(&deep(64), true).unwrap().1, 64);
        assert_eq!(parse(&deep(65), true).unwrap().1, 65);
        let (v, d) = parse(&deep(1_000_000), false).unwrap();
        assert_eq!(d, 1_000_000);
        drop(v);
        assert_eq!(parse("{}", true).unwrap().1, 1);
        assert_eq!(parse("1", true).unwrap().1, 0);
        // Nothing below the kept depth is kept, so a deep value costs no stack to drop.
        let (v, _) = parse(&deep(70), true).unwrap();
        let mut level = &v;
        let mut kept = 0;
        while let Value::Array(a) = level {
            kept += 1;
            match a.first() {
                Some(next) => level = next,
                None => break,
            }
        }
        assert_eq!(kept, KEPT);
        // A key repeated after a deep part is still found: the line is read whole.
        let text = format!(
            r#"{{"body":{}1{},"body":{{}}}}"#,
            r#"{"x":"#.repeat(65),
            "}".repeat(65)
        );
        assert_eq!(parse(&text, true).unwrap_err(), "duplicate-key");
    }
    #[test]
    fn a_wide_object_is_read_in_time_that_grows_with_its_size() {
        // Issue 210: each member was put in place by removing any earlier one of
        // the same key from all earlier members, so 80,000 distinct keys took
        // about 6.4 s in a release build and about 34 s in a test build. Issue
        // 256: an absolute bound also fails on a slow machine with no defect,
        // so growth is judged against the same read at an eighth of the size,
        // on the same machine: one read of 80,000 keys may take twice as
        // long as eight reads of 10,000 (twice the linear growth, for noise),
        // where searching every earlier member for each key takes about four
        // times as long as those eight reads. The pair is repeated until one
        // pair is within the bound or two are outside it, so one pause by
        // the machine decides nothing and a defect is refused without a third
        // slow pair. The absolute bound
        // stays only as a backstop against a read that is slow at every size
        // alike, ten times the old one.
        let wide = |keys: usize| {
            format!(
                "{{{}}}",
                (0..keys)
                    .map(|n| format!(r#""k{n}":{n}"#))
                    .collect::<Vec<_>>()
                    .join(",")
            )
        };
        for strict in [true, false] {
            let read = |text: &str, keys: usize| {
                let start = std::time::Instant::now();
                let (v, _) = parse(text, strict).unwrap();
                let took = start.elapsed();
                assert_eq!(v.object().len(), keys);
                took
            };
            let small_text = wide(10_000);
            let text = wide(80_000);
            // One pair: eight reads of the small object, then one of the large, so
            // both sides span about the same time and a busy machine slows both.
            let mut pair = (std::time::Duration::ZERO, std::time::Duration::MAX);
            let mut outside = 0;
            while outside < 2 {
                let start = std::time::Instant::now();
                for _ in 0..8 {
                    read(&small_text, 10_000);
                }
                let small = start.elapsed();
                let large = read(&text, 80_000);
                if large.as_secs_f64() / small.as_secs_f64()
                    < pair.1.as_secs_f64() / pair.0.as_secs_f64()
                {
                    pair = (small, large);
                }
                if large < (small * 2 + std::time::Duration::from_millis(100))
                    .min(std::time::Duration::from_secs(30))
                {
                    break;
                }
                outside += 1;
            }
            let (small, large) = pair;
            let bound = (small * 2 + std::time::Duration::from_millis(100))
                .min(std::time::Duration::from_secs(30));
            assert!(
                large < bound,
                "strict={strict}: eight reads of 10,000 keys took {small:?}, 80,000 took {large:?}, bound {bound:?}"
            );
        }
        // Read loosely, a repeated key keeps its last value in its last place.
        let (v, _) = parse(r#"{"a":1,"b":2,"a":3}"#, false).unwrap();
        let order: Vec<&str> = v.object().iter().map(|(k, _)| k.as_str()).collect();
        assert_eq!(order, ["b", "a"]);
        assert_eq!(json::encode(&v), r#"{"a":3,"b":2}"#);
    }
    #[test]
    fn depth_under_each_member() {
        let (_, d, under) = members(r#"{"a":1,"b":[[]],"c":{"x":{}},"d":"s"}"#, true).unwrap();
        assert_eq!(d, 3);
        assert_eq!(under, vec![("b".to_owned(), 3), ("c".to_owned(), 3)]);
        assert!(members("[[[]]]", true).unwrap().2.is_empty());
        assert!(members("{}", true).unwrap().2.is_empty());
        // Measured on the text, below the kept depth too, and with no recursion.
        let deep = |n: usize| format!("{}{}", "[".repeat(n), "]".repeat(n));
        let text = format!(r#"{{"body":{},"kind":"k","z":[]}}"#, deep(1_000_000));
        let (v, d, under) = members(&text, true).unwrap();
        assert_eq!(d, 1_000_001);
        assert_eq!(under, vec![("body".to_owned(), 1_000_001), ("z".to_owned(), 2)]);
        assert_eq!(v.text("kind"), Some("k"));
    }
}
