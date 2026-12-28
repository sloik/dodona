use crate::{
    intent::GATES,
    json::{self, Value},
};
use std::collections::BTreeMap;
/// The assurance scale, weakest first.
pub const SCALE: [&str; 6] = [
    "none", "asserted", "observed", "sampled", "bounded", "proven",
];
pub fn rank(level: &str) -> Option<usize> {
    SCALE.iter().position(|l| *l == level)
}
/// What a policy's `min_shown` asks of each gate that it names, as ranks on the scale (decision 0097), or `None` where
/// it can't be read: it is no object, or it holds another gate or a level that isn't on the scale.
pub fn level_by_gate(value: Option<&Value>) -> Option<BTreeMap<&'static str, usize>> {
    let levels = match value {
        None => return Some(BTreeMap::new()),
        Some(Value::Object(levels)) => levels,
        Some(_) => return None,
    };
    let read = |(gate, level): &(String, Value)| match level {
        Value::String(level) => Some((*GATES.iter().find(|known| *known == gate)?, rank(level)?)),
        _ => None,
    };
    levels.iter().map(read).collect()
}
fn is(v: &Value, status: &str) -> bool {
    matches!(v, Value::String(s) if s == status)
}
fn judge(links: &Value, defects: &Value) -> (&'static str, &'static str) {
    let shown = ["spec-to-code", "code-to-runs", "runs-to-world"]
        .iter()
        .map(|key| {
            let value = links
                .opt(key)
                .and_then(|v| {
                    if let Value::String(s) = v {
                        Some(s.as_str())
                    } else {
                        None
                    }
                })
                .unwrap_or("none");
            // A level that does not exist reports nothing.
            rank(value).unwrap_or(0)
        })
        .min()
        .unwrap();
    let non_vacuous = if defects.object().is_empty() {
        "none-planted"
    } else if defects.object().iter().all(|(_, v)| is(v, "passed")) {
        "shown"
    } else {
        "not-shown"
    };
    (SCALE[shown], non_vacuous)
}
pub fn run(input: &Value) -> Vec<Value> {
    input
        .get("steps")
        .array()
        .iter()
        .map(|s| {
            let j = s.get("do").get("judge");
            let (shown, non_vacuous) = judge(j.get("links"), j.get("defects"));
            json::object(vec![
                ("shown", json::string(shown)),
                ("non_vacuous", json::string(non_vacuous)),
            ])
        })
        .collect()
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rules() {
        let v = json::parse(br#"{"a":"passed"}"#).unwrap();
        let l = json::parse(
            br#"{"spec-to-code":"proven","code-to-runs":"bounded","runs-to-world":"sampled"}"#,
        )
        .unwrap();
        assert_eq!(judge(&l, &v), ("sampled", "shown"));
        let e = json::parse(br#"{}"#).unwrap();
        assert_eq!(judge(&e, &e), ("none", "none-planted"));
        let u = json::parse(br#"{"a":"unknown"}"#).unwrap();
        assert_eq!(judge(&l, &u).1, "not-shown");
        assert_eq!(rank("none"), Some(0));
        assert!(rank("proven") > rank("bounded"));
        assert_eq!(rank("made-up"), None);
        let odd = json::parse(br#"{"spec-to-code":"made-up","code-to-runs":7}"#).unwrap();
        assert_eq!(
            judge(&odd, &json::parse(br#"{"a":7}"#).unwrap()),
            ("none", "not-shown")
        );
    }
    #[test]
    fn a_level_by_gate_is_read_whole_or_not_at_all() {
        let read = |text: &str| level_by_gate(Some(&json::parse(text.as_bytes()).unwrap()));
        assert_eq!(level_by_gate(None), Some(BTreeMap::new()));
        assert_eq!(read("{}"), Some(BTreeMap::new()));
        assert_eq!(
            read(r#"{"deferred":"asserted","hard":"proven","soft":"none"}"#),
            Some(BTreeMap::from([("deferred", 1), ("hard", 5), ("soft", 0)]))
        );
        for odd in [
            "null",
            "[]",
            r#""bounded""#,
            r#"{"hard":"exhaustive"}"#,
            r#"{"hard":"Bounded"}"#,
            r#"{"hard":null}"#,
            r#"{"hard":4}"#,
            r#"{"Hard":"bounded"}"#,
            r#"{"hard":"bounded","open":"bounded"}"#,
        ] {
            assert_eq!(read(odd), None, "{odd}");
        }
    }
}
