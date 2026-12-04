use crate::json::{self, Value};
use std::collections::BTreeMap;

const MAX_EXACT_INTEGER: i64 = 9_007_199_254_740_991;

fn report(runs: i64, agree: i64, verdict: &str) -> Value {
    json::object(vec![
        ("runs", Value::Number(runs)),
        ("agree", Value::Number(agree)),
        ("verdict", json::string(verdict)),
    ])
}

pub fn declaration(value: &Value) -> Option<(i64, i64)> {
    let Value::Object(fields) = value else {
        return None;
    };
    if fields.len() != 2 {
        return None;
    }
    let (Some(Value::Number(runs)), Some(Value::Number(agree))) =
        (value.opt("runs"), value.opt("agree"))
    else {
        return None;
    };
    ((1..=MAX_EXACT_INTEGER).contains(runs) && (1..=*runs).contains(agree))
        .then_some((*runs, *agree))
}

pub fn run(scenario: &Value) -> Result<Vec<Value>, String> {
    let (runs, agree) = scenario
        .opt("declaration")
        .and_then(declaration)
        .ok_or_else(|| "varying sample needs a valid runs and agreement declaration".to_owned())?;
    let mut slots = BTreeMap::new();
    let mut observed = 0;
    let mut passed = 0;
    let mut inconsistent = false;
    let mut published = None;
    let pending = report(0, 0, "pending");
    let mut answers = Vec::new();
    for step in scenario.get("steps").array() {
        let action = step.opt("do").unwrap_or(&Value::Null);
        if published.is_none() {
            if let Some(reply) = action.opt("observe") {
                match (reply.opt("slot"), reply.opt("outcome")) {
                    (Some(Value::Number(slot)), Some(Value::String(outcome)))
                        if (1..=runs).contains(slot)
                            && matches!(outcome.as_str(), "passed" | "failed") =>
                    {
                        let previous = slots.insert(*slot, outcome);
                        if previous.is_none() {
                            observed += 1;
                            passed += i64::from(outcome == "passed");
                        }
                        inconsistent |= previous.is_some_and(|earlier| earlier != outcome);
                    }
                    _ => {}
                }
            } else if matches!(action.opt("summarize"), Some(Value::Object(_))) {
                if inconsistent {
                    published = Some(report(0, 0, "conflict"));
                } else if observed == runs {
                    let verdict = if passed >= agree { "passed" } else { "failed" };
                    published = Some(report(observed, passed, verdict));
                }
            }
        }
        answers.push(published.as_ref().unwrap_or(&pending).clone());
    }
    Ok(answers)
}
