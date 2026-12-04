use crate::{
    canonical,
    json::{self, Value},
};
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

/// Defaults are the declaration's own bounds, with no agreement floor when absent.
pub fn policy(value: &Value) -> Option<(i64, i64)> {
    let Value::Object(fields) = value else {
        return None;
    };
    let mut runs = 1;
    let mut percent = 0;
    for (field, value) in fields {
        match (field.as_str(), value) {
            ("min_runs", Value::Number(n)) if (1..=MAX_EXACT_INTEGER).contains(n) => runs = *n,
            ("min_agree_percent", Value::Number(n)) if (1..=100).contains(n) => percent = *n,
            _ => return None,
        }
    }
    Some((runs, percent))
}

pub fn policy_violations(
    (runs, agree): (i64, i64),
    floor: Option<(i64, i64)>,
) -> Vec<&'static str> {
    let Some((minimum, percent)) = floor else {
        return vec!["invalid_policy"];
    };
    let mut violations = Vec::new();
    if runs < minimum {
        violations.push("min_runs");
    }
    if i128::from(agree) * 100 < i128::from(runs) * i128::from(percent) {
        violations.push("min_agree_percent");
    }
    violations
}

pub struct Sample {
    slots: BTreeMap<i64, bool>,
    observed: i64,
    passed: i64,
    inconsistent: bool,
    runs: i64,
    agree: i64,
}

impl Sample {
    fn new((runs, agree): (i64, i64)) -> Self {
        Self {
            slots: BTreeMap::new(),
            observed: 0,
            passed: 0,
            inconsistent: false,
            runs,
            agree,
        }
    }

    fn observe(&mut self, slot: i64, outcome: &str) {
        if (1..=self.runs).contains(&slot) && matches!(outcome, "passed" | "failed") {
            let passed = outcome == "passed";
            let previous = self.slots.insert(slot, passed);
            if previous.is_none() {
                self.observed += 1;
                self.passed += i64::from(passed);
            }
            self.inconsistent |= previous.is_some_and(|earlier| earlier != passed);
        }
    }

    fn verdict(&self) -> &'static str {
        if self.inconsistent {
            "conflict"
        } else if self.observed == self.runs {
            if self.passed >= self.agree {
                "passed"
            } else {
                "failed"
            }
        } else {
            "pending"
        }
    }
}

pub struct SampleReport {
    pub verdict: &'static str,
    pub details: Value,
}

pub fn project_sample(
    target: Option<String>,
    declaration: Option<(i64, i64)>,
    ledger: &[(String, Value)],
    trusted_writer: impl Fn(&str) -> bool,
) -> SampleReport {
    let mut sample = Sample::new(declaration.unwrap_or((1, 1)));
    let mut assignments = BTreeMap::new();
    let mut receipts = BTreeMap::new();
    if let Some(target) = &target {
        for (kind, body) in ledger {
            let Value::Object(fields) = body else {
                continue;
            };
            let Some(writer) = body.text("writer").filter(|writer| trusted_writer(writer)) else {
                continue;
            };
            if kind == "sample-assignment"
                && fields.len() == 3
                && body.text("target") == Some(target.as_str())
            {
                if let Some(Value::Number(slot)) = body.opt("slot") {
                    if (1..=sample.runs).contains(slot) {
                        assignments.insert(canonical::identity(body), (writer, *slot));
                    }
                }
            } else if kind == "sample-result" && fields.len() == 4 {
                let Some((assigned_writer, slot)) =
                    body.text("assignment").and_then(|id| assignments.get(id))
                else {
                    continue;
                };
                let (Some(receipt), Some(outcome @ ("passed" | "failed"))) = (
                    body.text("receipt").filter(|value| is_receipt(value)),
                    body.text("verdict"),
                ) else {
                    continue;
                };
                if *assigned_writer != writer {
                    continue;
                }
                let previous = receipts.insert(receipt, *slot);
                sample.inconsistent |= previous.is_some_and(|earlier| earlier != *slot);
                sample.observe(*slot, outcome);
            }
        }
    }
    let verdict = sample.verdict();
    let conflict = verdict == "conflict";
    let completed = if conflict {
        Vec::new()
    } else {
        sample.slots.keys().copied().map(Value::Number).collect()
    };
    let details = json::object(vec![
        (
            "target",
            target.map_or(Value::Null, |value| json::string(&value)),
        ),
        ("completed", Value::Array(completed)),
        (
            "runs",
            Value::Number(if conflict { 0 } else { sample.observed }),
        ),
        (
            "agree",
            Value::Number(if conflict { 0 } else { sample.passed }),
        ),
        ("verdict", json::string(verdict)),
    ]);
    SampleReport { verdict, details }
}

fn is_receipt(value: &str) -> bool {
    value.strip_prefix("sha256:").is_some_and(|digest| {
        digest.len() == 64
            && digest
                .bytes()
                .all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
    })
}

pub fn run(scenario: &Value) -> Result<Vec<Value>, String> {
    let declaration = scenario
        .opt("declaration")
        .and_then(declaration)
        .ok_or_else(|| "varying sample needs a valid runs and agreement declaration".to_owned())?;
    let mut sample = Sample::new(declaration);
    let mut published = None;
    let pending = report(0, 0, "pending");
    let mut answers = Vec::new();
    for step in scenario.get("steps").array() {
        let action = step.opt("do").unwrap_or(&Value::Null);
        if published.is_none() {
            if let Some(reply) = action.opt("observe") {
                if let (Some(Value::Number(slot)), Some(outcome)) =
                    (reply.opt("slot"), reply.text("outcome"))
                {
                    sample.observe(*slot, outcome);
                }
            } else if matches!(action.opt("summarize"), Some(Value::Object(_))) {
                match sample.verdict() {
                    "pending" => {}
                    "conflict" => published = Some(report(0, 0, "conflict")),
                    terminal => published = Some(report(sample.observed, sample.passed, terminal)),
                }
            }
        }
        answers.push(published.as_ref().unwrap_or(&pending).clone());
    }
    Ok(answers)
}
