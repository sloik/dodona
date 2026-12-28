//! Versions of tools, and the constraints on them (docs/configuration.md, "Version
//! constraints"; decision 0092). Numbers are compared by their digits, whatever
//! their length: no integer type holds every number that a version may have.
use std::cmp::Ordering;

/// The numbers of a version, each without the zeros in front of it, so that `""`
/// is zero. None where the text is no version.
fn numbers(version: &str) -> Option<Vec<&str>> {
    let digits = |n: &str| !n.is_empty() && n.bytes().all(|b| b.is_ascii_digit());
    version
        .split('.')
        .map(|n| digits(n).then(|| n.trim_start_matches('0')))
        .collect()
}

/// Whether the first version is the earlier or the later one. A number that one of
/// them lacks is zero.
fn order(one: &[&str], other: &[&str]) -> Ordering {
    let number = |at: usize| {
        let (here, there) = (one.get(at).unwrap_or(&""), other.get(at).unwrap_or(&""));
        here.len().cmp(&there.len()).then_with(|| here.cmp(there))
    };
    (0..one.len().max(other.len()))
        .map(number)
        .find(|o| o.is_ne())
        .unwrap_or(Ordering::Equal)
}

/// Whether a constraint accepts what a site gives as a tool's version. `>=` and a
/// version stands for that one and every later one, and all of them have to be
/// accepted. Nothing outside the grammar is accepted, and nothing outside it accepts.
pub fn accepts(constraint: &str, version: &str) -> bool {
    let floor = version.strip_prefix(">=");
    let Some(lowest) = numbers(floor.unwrap_or(version)) else {
        return false;
    };
    constraint.split(',').all(|clause| {
        let fits = |operator: &str, wanted: fn(Ordering) -> bool| {
            clause
                .strip_prefix(operator)
                .and_then(numbers)
                .is_some_and(|limit| wanted(order(&lowest, &limit)))
        };
        fits(">=", Ordering::is_ge)
            || (floor.is_none() && (fits("=", Ordering::is_eq) || fits("<", Ordering::is_lt)))
    })
}
