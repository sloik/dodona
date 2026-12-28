use std::collections::HashSet;
use std::fmt::Write;

#[derive(Clone, Debug)]
pub enum Value {
    Null,
    Bool(bool),
    Number(i64),
    String(String),
    Array(Vec<Value>),
    Object(Vec<(String, Value)>),
}
impl Value {
    pub fn get(&self, key: &str) -> &Value {
        self.opt(key).unwrap()
    }
    pub fn opt(&self, key: &str) -> Option<&Value> {
        if let Value::Object(v) = self {
            v.iter().find(|(k, _)| k == key).map(|(_, v)| v)
        } else {
            None
        }
    }
    /// The string under a key, if there is one. Steps are read with this, so
    /// that one carrying a name or value of the wrong sort changes nothing.
    pub fn text(&self, key: &str) -> Option<&str> {
        match self.opt(key) {
            Some(Value::String(s)) => Some(s),
            _ => None,
        }
    }
    pub fn opt_mut(&mut self, key: &str) -> Option<&mut Value> {
        if let Value::Object(v) = self {
            v.iter_mut().find(|(k, _)| k == key).map(|(_, v)| v)
        } else {
            None
        }
    }
    pub fn str(&self) -> &str {
        if let Value::String(s) = self {
            s
        } else {
            panic!("expected string")
        }
    }
    pub fn array(&self) -> &[Value] {
        if let Value::Array(a) = self {
            a
        } else {
            panic!("expected array")
        }
    }
    pub fn object(&self) -> &[(String, Value)] {
        if let Value::Object(o) = self {
            o
        } else {
            panic!("expected object")
        }
    }
    pub fn number(&self) -> i64 {
        if let Value::Number(n) = self {
            *n
        } else {
            panic!("expected number")
        }
    }
}
/// The order the canonical encoding puts keys in: by UTF-16 code units.
pub fn key_order(a: &str, b: &str) -> std::cmp::Ordering {
    a.encode_utf16().cmp(b.encode_utf16())
}
/// Whether texts stand in that order, each of them once.
pub fn sorted_once<S: AsRef<str>>(texts: &[S]) -> bool {
    texts.windows(2).all(|pair| key_order(pair[0].as_ref(), pair[1].as_ref()).is_lt())
}
pub fn string(s: &str) -> Value {
    Value::String(s.into())
}
pub fn object(v: Vec<(&str, Value)>) -> Value {
    Value::Object(v.into_iter().map(|(k, v)| (k.into(), v)).collect())
}

pub fn encode(v: &Value) -> String {
    fn write(v: &Value, out: &mut String) {
        match v {
            Value::Null => out.push_str("null"),
            Value::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
            Value::Number(n) => {
                write!(out, "{n}").unwrap();
            }
            Value::String(s) => {
                out.push('"');
                for c in s.chars() {
                    match c {
                        '"' => out.push_str("\\\""),
                        '\\' => out.push_str("\\\\"),
                        '\u{8}' => out.push_str("\\b"),
                        '\t' => out.push_str("\\t"),
                        '\n' => out.push_str("\\n"),
                        '\u{c}' => out.push_str("\\f"),
                        '\r' => out.push_str("\\r"),
                        c if c < ' ' => {
                            write!(out, "\\u{:04x}", c as u32).unwrap();
                        }
                        c => out.push(c),
                    }
                }
                out.push('"');
            }
            Value::Array(a) => {
                out.push('[');
                for (i, x) in a.iter().enumerate() {
                    if i > 0 {
                        out.push(',')
                    }
                    write(x, out);
                }
                out.push(']');
            }
            Value::Object(o) => {
                let mut entries: Vec<_> = o.iter().collect();
                entries.sort_by(|a, b| key_order(&a.0, &b.0));
                out.push('{');
                for (i, (k, v)) in entries.iter().enumerate() {
                    if i > 0 {
                        out.push(',')
                    }
                    write(&Value::String(k.clone()), out);
                    out.push(':');
                    write(v, out);
                }
                out.push('}');
            }
        }
    }
    let mut out = String::new();
    write(v, &mut out);
    out
}

/// How deep a command's input may nest, as the wire counts it: the outermost
/// object or array is the first level, and a string, number or literal adds
/// none (protocol/canonical-encoding.md, Depth).
pub const DEPTH: usize = 64;
/// How deep the input of `scenario` and `states` may nest: a judged scenario
/// carries whole ledger entries of up to `DEPTH` levels inside its steps.
pub const SCENARIO_DEPTH: usize = 128;

/// One JSON text read strictly, as the canonical encoding writes it, nested no
/// deeper than `DEPTH`.
pub fn parse(bytes: &[u8]) -> Result<Value, &'static str> {
    parse_within(bytes, DEPTH)
}

/// One JSON text read strictly, nested no deeper than `limit`. The text is read
/// whole and without recursion. Bytes that are not UTF-8 and a text that is not
/// JSON are `not-json`, whatever else is wrong with them. Then the first fault in
/// reading order counts, and only then is a text deeper than `limit` refused as
/// `too-deep` (protocol/canonical-encoding.md, rule 10). Nothing below `limit` is
/// kept, so a value too deep is never built.
pub fn parse_within(bytes: &[u8], limit: usize) -> Result<Value, &'static str> {
    let s = std::str::from_utf8(bytes).map_err(|_| "not-json")?;
    let mut p = Parser {
        s,
        pos: 0,
        fault: None,
    };
    let (v, deepest) = p.read(limit)?;
    if let Some(reason) = p.fault {
        return Err(reason);
    }
    if deepest > limit {
        return Err("too-deep");
    }
    Ok(v)
}

/// An object or array that is open while the text is read.
enum Open {
    Array(Vec<Value>),
    Object {
        fields: Vec<(String, Value)>,
        /// Every key of the object so far, so that a repeat is found in one look.
        keys: HashSet<String>,
        /// The key of the member being read.
        key: String,
    },
}

struct Parser<'a> {
    s: &'a str,
    pos: usize,
    /// The first fault of a text that is JSON so far. Reading goes on after it,
    /// because the text can still turn out not to be JSON.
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
        if self.peek() == Some(b) {
            self.pos += 1;
            true
        } else {
            false
        }
    }
    /// The value of the whole text and how deep it nests. Open objects and arrays
    /// are kept on a list, not on the stack; one deeper than `limit` keeps nothing
    /// and closes as null.
    fn read(&mut self, limit: usize) -> Result<(Value, usize), &'static str> {
        // Each open container, and whether its members are kept.
        let mut open: Vec<(Open, bool)> = Vec::new();
        let mut deepest = 0;
        loop {
            self.ws();
            let mut value = match self.peek() {
                Some(b @ (b'[' | b'{')) => {
                    self.pos += 1;
                    let kept = open.len() < limit;
                    deepest = deepest.max(open.len() + 1);
                    self.ws();
                    if b == b'[' {
                        if !self.take(b']') {
                            open.push((Open::Array(Vec::new()), kept));
                            continue;
                        }
                        Value::Array(Vec::new())
                    } else {
                        if !self.take(b'}') {
                            let mut keys = HashSet::new();
                            let key = self.key(&mut keys)?;
                            let fields = Vec::new();
                            open.push((Open::Object { fields, keys, key }, kept));
                            continue;
                        }
                        Value::Object(Vec::new())
                    }
                }
                Some(b'"') => Value::String(self.string()?),
                Some(b't') => self.literal("true", Value::Bool(true))?,
                Some(b'f') => self.literal("false", Value::Bool(false))?,
                Some(b'n') => self.literal("null", Value::Null)?,
                Some(b'-' | b'0'..=b'9') => self.number()?,
                _ => return Err("not-json"),
            };
            // A value is complete: give it to the container it is in, and close
            // every container that ends after it.
            loop {
                let Some((container, kept)) = open.last_mut() else {
                    self.ws();
                    if self.pos != self.s.len() {
                        return Err("not-json");
                    }
                    return Ok((value, deepest));
                };
                match container {
                    Open::Array(items) if *kept => items.push(value),
                    Open::Object { fields, key, .. } if *kept => {
                        fields.push((std::mem::take(key), value))
                    }
                    _ => {}
                }
                self.ws();
                if self.take(b',') {
                    if let Open::Object { keys, key, .. } = container {
                        self.ws();
                        *key = self.key(keys)?;
                    }
                    break;
                }
                let close = match container {
                    Open::Array(_) => b']',
                    Open::Object { .. } => b'}',
                };
                if !self.take(close) {
                    return Err("not-json");
                }
                value = match open.pop() {
                    Some((Open::Array(items), true)) => Value::Array(items),
                    Some((Open::Object { fields, .. }, true)) => Value::Object(fields),
                    _ => Value::Null,
                };
            }
        }
    }
    /// An object's key and the colon after it. A key seen before in the same
    /// object is a fault where it is written again, before its value.
    fn key(&mut self, keys: &mut HashSet<String>) -> Result<String, &'static str> {
        if self.peek() != Some(b'"') {
            return Err("not-json");
        }
        let k = self.string()?;
        if !keys.insert(k.clone()) {
            self.note("duplicate-key");
        }
        self.ws();
        if !self.take(b':') {
            return Err("not-json");
        }
        Ok(k)
    }
    fn literal(&mut self, s: &str, v: Value) -> Result<Value, &'static str> {
        if self.s[self.pos..].starts_with(s) {
            self.pos += s.len();
            Ok(v)
        } else {
            Err("not-json")
        }
    }
    fn hex(&mut self) -> Result<u32, &'static str> {
        let mut n = 0;
        for _ in 0..4 {
            let b = self.peek().ok_or("not-json")?;
            self.pos += 1;
            n = n * 16 + (b as char).to_digit(16).ok_or("not-json")?;
        }
        Ok(n)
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
                    match e {
                        b'"' => out.push('"'),
                        b'\\' => out.push('\\'),
                        b'/' => out.push('/'),
                        b'b' => out.push('\u{8}'),
                        b'f' => out.push('\u{c}'),
                        b'n' => out.push('\n'),
                        b'r' => out.push('\r'),
                        b't' => out.push('\t'),
                        b'u' => {
                            let mut n = self.hex()?;
                            if (0xd800..=0xdbff).contains(&n)
                                && self.s[self.pos..].starts_with("\\u")
                            {
                                let after = self.pos;
                                self.pos += 2;
                                let low = self.hex()?;
                                if (0xdc00..=0xdfff).contains(&low) {
                                    n = 0x10000 + ((n - 0xd800) << 10) + (low - 0xdc00);
                                } else {
                                    self.pos = after; // no pair: the next escape stands for itself
                                }
                            }
                            // What is no character now is half of a pair.
                            out.push(char::from_u32(n).unwrap_or_else(|| {
                                self.note("invalid-string");
                                '\u{fffd}'
                            }));
                        }
                        _ => return Err("not-json"),
                    }
                }
                c if c < ' ' => return Err("not-json"),
                c => out.push(c),
            }
        }
    }
    fn number(&mut self) -> Result<Value, &'static str> {
        let start = self.pos;
        self.take(b'-');
        match self.peek() {
            Some(b'0') => {
                self.pos += 1;
            }
            Some(b'1'..=b'9') => {
                while matches!(self.peek(), Some(b'0'..=b'9')) {
                    self.pos += 1
                }
            }
            _ => return Err("not-json"),
        }
        let integer_end = self.pos;
        let mut fractional = false;
        if self.take(b'.') {
            fractional = true;
            let start = self.pos;
            while matches!(self.peek(), Some(b'0'..=b'9')) {
                self.pos += 1
            }
            if start == self.pos {
                return Err("not-json");
            }
        }
        if matches!(self.peek(), Some(b'e' | b'E')) {
            fractional = true;
            self.pos += 1;
            if matches!(self.peek(), Some(b'+' | b'-')) {
                self.pos += 1
            }
            let start = self.pos;
            while matches!(self.peek(), Some(b'0'..=b'9')) {
                self.pos += 1
            }
            if start == self.pos {
                return Err("not-json");
            }
        }
        if fractional {
            self.note("not-an-integer");
            return Ok(Value::Number(0));
        }
        let n = self.s[start..integer_end].parse::<i64>().ok();
        let Some(n) = n.filter(|n| n.unsigned_abs() <= 9007199254740991) else {
            self.note("integer-out-of-range");
            return Ok(Value::Number(0));
        };
        Ok(Value::Number(n))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn refusals() {
        for (s, r) in [
            ("{", "not-json"),
            ("1.0", "not-an-integer"),
            ("9007199254740992", "integer-out-of-range"),
            ("{\"x\":1,\"x\":2}", "duplicate-key"),
            ("\"\\ud800\"", "invalid-string"),
            // Not JSON, whatever was wrong before (issue 530).
            ("[1.5,tru]", "not-json"),
            ("[1.5] x", "not-json"),
            (r#"{"a":1,"a":2"#, "not-json"),
            (r#"["\ud83d"#, "not-json"),
            (r#"["\ud83d\u12g4"]"#, "not-json"),
            // Otherwise the first fault in reading order.
            (r#"{"a":1,"a":1.5}"#, "duplicate-key"),
            (r#"{"a":1.5,"a":1}"#, "not-an-integer"),
            (r#"["\ud83d",1.5]"#, "invalid-string"),
            (r#"["\ud83d\ud83d\ude00"]"#, "invalid-string"),
            ("[9007199254740992,1.5]", "integer-out-of-range"),
        ] {
            assert_eq!(parse(s.as_bytes()).unwrap_err(), r, "{s}");
        }
        assert_eq!(parse(b"{\"a\":1,\"a\":\"\xff\"}").unwrap_err(), "not-json");
    }
    #[test]
    fn fields() {
        let mut v = parse(br#"{"a":{"b":1}}"#).unwrap();
        assert!(v.opt("x").is_none());
        assert_eq!(v.text("a"), None);
        assert_eq!(parse(br#"{"a":"b"}"#).unwrap().text("a"), Some("b"));
        assert_eq!(Value::Null.text("a"), None);
        assert!(v.opt_mut("x").is_none());
        *v.opt_mut("a").unwrap().opt_mut("b").unwrap() = Value::Number(2);
        assert_eq!(encode(&v), r#"{"a":{"b":2}}"#);
        assert!(Value::Null.opt_mut("a").is_none());
    }
    #[test]
    fn depth() {
        let deep = |n: usize| format!("{}1{}", "[".repeat(n), "]".repeat(n));
        assert!(parse(deep(64).as_bytes()).is_ok());
        assert_eq!(parse(deep(65).as_bytes()).unwrap_err(), "too-deep");
        assert!(parse_within(deep(128).as_bytes(), SCENARIO_DEPTH).is_ok());
        assert_eq!(
            parse_within(deep(129).as_bytes(), SCENARIO_DEPTH).unwrap_err(),
            "too-deep"
        );
        // Read whole and without recursion: refused, not a stack overflow.
        assert_eq!(parse(deep(100_000).as_bytes()).unwrap_err(), "too-deep");
        let objects = format!("{}1{}", r#"{"a":"#.repeat(100_000), "}".repeat(100_000));
        assert_eq!(parse(objects.as_bytes()).unwrap_err(), "too-deep");
        // Depth is judged after every other reason, wherever that is in the text.
        let repeated = format!(r#"{{"a":1,"a":2,"b":{}}}"#, deep(64));
        assert_eq!(parse(repeated.as_bytes()).unwrap_err(), "duplicate-key");
        let late = format!(r#"[{},{{"a":1,"a":2}}]"#, deep(100));
        assert_eq!(parse(late.as_bytes()).unwrap_err(), "duplicate-key");
        assert_eq!(
            parse(format!("{},", deep(100)).as_bytes()).unwrap_err(),
            "not-json"
        );
        assert_eq!(
            parse(format!("[{},1.5]", deep(100)).as_bytes()).unwrap_err(),
            "not-an-integer"
        );
        // Kept to the limit and no deeper, so what is read is whole.
        let v = parse(deep(64).as_bytes()).unwrap();
        assert_eq!(encode(&v), deep(64));
    }
    #[test]
    fn a_wide_object_is_read_in_time_that_grows_with_its_size() {
        // Issue 210: each key was compared with every earlier one, so 80,000
        // distinct keys took about 6.5 s in a release build and about 27 s in a
        // test build. Read with a set of the keys seen, they take a small part
        // of a second. Issue 256: an absolute bound also fails on a slow
        // machine with no defect, so growth is judged against the same read
        // at an eighth of the size, on the same machine: one read of 80,000
        // keys may take twice as long as eight reads of 10,000 (twice the
        // linear growth, for noise), where comparing every key with every
        // earlier one takes about eight times as long as those eight reads.
        // The pair is repeated until one pair is within the bound or two are
        // outside it, so one pause by the machine decides nothing and a
        // defect is refused without a third slow pair.
        // The absolute bound stays only as a backstop against a read that is
        // slow at every size alike, ten times the old one.
        let wide = |keys: usize| {
            format!(
                "{{{}}}",
                (0..keys)
                    .map(|n| format!(r#""k{n}":{n}"#))
                    .collect::<Vec<_>>()
                    .join(",")
            )
        };
        let read = |text: &str, keys: usize| {
            let start = std::time::Instant::now();
            let v = parse(text.as_bytes()).unwrap();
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
            "eight reads of 10,000 keys took {small:?}, 80,000 took {large:?}, bound {bound:?}"
        );
        let repeated = format!("{},\"k0\":0}}", &text[..text.len() - 1]);
        assert_eq!(parse(repeated.as_bytes()).unwrap_err(), "duplicate-key");
    }
    #[test]
    fn utf16_order() {
        assert_eq!(
            encode(&parse("{\"～\":1,\"😀\":2}".as_bytes()).unwrap()),
            "{\"😀\":2,\"～\":1}"
        );
    }
}
