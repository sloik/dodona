// A complete index maps each declared reference to the definitions it names.
use crate::json::{self, Value};
use std::collections::{BTreeMap, BTreeSet};

fn named_lists<'a>(
    input: &'a Value,
    field: &str,
) -> Result<BTreeMap<&'a str, &'a [Value]>, String> {
    let error = || format!("{field} must map names to lists of names");
    let Some(Value::Object(items)) = input.opt(field) else {
        return Err(error());
    };
    let mut result = BTreeMap::new();
    for (name, item) in items {
        let Value::Array(list) = item else {
            return Err(error());
        };
        if name.is_empty()
            || list
                .iter()
                .any(|v| !matches!(v, Value::String(s) if !s.is_empty()))
        {
            return Err(error());
        }
        result.insert(name.as_str(), list.as_slice());
    }
    Ok(result)
}

pub fn run(input: &Value) -> Result<Vec<Value>, String> {
    let index = named_lists(input, "index")?;
    let intents = named_lists(input, "intents")?;
    let Some(Value::Array(steps)) = input.opt("steps") else {
        return Err("steps must be a list".to_owned());
    };
    let mut claimants = BTreeMap::<&str, BTreeSet<&str>>::new();
    for (intent, references) in intents {
        for reference in references {
            let name = reference.str();
            let definitions = index
                .get(name)
                .ok_or_else(|| format!("the definition index has no entry for {name}"))?;
            for definition in *definitions {
                claimants
                    .entry(definition.str())
                    .or_default()
                    .insert(intent);
            }
        }
    }
    let mut collisions: Vec<_> = claimants
        .into_iter()
        .filter_map(|(definition, intents)| (intents.len() > 1).then_some(definition))
        .collect();
    collisions.sort_by(|a, b| json::key_order(a, b));
    let visible = Value::Array(collisions.iter().map(|name| json::string(name)).collect());

    let (mut published, mut working) = (false, false);
    let mut reports = Vec::new();
    for step in steps {
        if !working {
            if let Some(Value::Object(action)) = step.opt("do") {
                if matches!(action.as_slice(), [(verb, Value::Object(_))] if verb == "publish") {
                    published = true;
                } else if matches!(action.as_slice(), [(verb, Value::Object(_))] if verb == "start")
                    && (collisions.is_empty() || published)
                {
                    working = true;
                }
            }
        }
        reports.push(json::object(vec![
            ("published", Value::Bool(published)),
            (
                "collisions",
                if published {
                    visible.clone()
                } else {
                    Value::Array(Vec::new())
                },
            ),
            ("working", Value::Bool(working)),
        ]));
    }
    Ok(reports)
}
