use crate::{
    acts::{self, text},
    assurance, canonical, evidence, host,
    intent::{self, Criterion},
    json::{self, Value},
    varying,
};
use std::collections::{BTreeMap, BTreeSet};
type Ledger = [(String, Value)];
fn list(v: Option<&Value>) -> &[Value] {
    match v {
        Some(Value::Array(a)) => a,
        _ => &[],
    }
}
fn sorted(v: &Value) -> Value {
    let mut a = v.array().to_vec();
    a.sort_by(|x, y| json::key_order(x.str(), y.str()));
    Value::Array(a)
}
const SCHEDULE_FIELDS: [&str; 2] = ["condition", "limit_days"];
const SCOPE_FIELDS: [&str; 2] = ["configuration", "scopes"];
/// In a check's name: what stands before the last one is the check that it is planted in (decision 0104 rule 2).
const DEFECT_MARK: &str = "::defect:";
/// What the answer of an obligation is about (decision 0099). A `check` and a `conformance` looked at code.
pub(crate) const KINDS: [&str; 4] = ["check", "specification", "build", "conformance"];
const CODE_KINDS: [&str; 2] = ["check", "conformance"];
/// The capability under which each kind is checked (decision 0100, rule 1). Nobody puts a build to a check yet.
const CHECKED_UNDER: [(&str, &str); 3] = [("check", "obligation.check"), ("specification", "obligation.check"), ("conformance", "conformance.check")];
/// What a file can be to an obligation that names it: part of the specification, of what ties the two sides, or of what is judged.
pub(crate) const ROLES: [&str; 3] = ["specified_by", "mapping", "targets"];
/// The evidence links that a criterion can declare not applicable. The first is the only one that a status rule reads.
pub(crate) const LINKS: [&str; 3] = ["specification-code", "code-runs", "runs-world"];

/// The capabilities under which a check can be asked for, each once.
pub(crate) fn checking() -> BTreeSet<&'static str> {
    CHECKED_UNDER.iter().map(|(_, capability)| *capability).collect()
}

/// The capability under which this obligation is checked, if its kind is checked at all.
pub(crate) fn checked_under(obligation: &Value) -> Option<&'static str> {
    let kind = text(obligation, "kind")?;
    CHECKED_UNDER.iter().find(|(checked, _)| *checked == kind).map(|(_, capability)| *capability)
}

/// Whether an obligation compares code with its specification.
pub(crate) fn compares(obligation: &Value) -> bool {
    text(obligation, "kind") == Some("conformance")
}

fn criterion_view(criterion: &Value, gate: Option<&str>) -> Value {
    let mut fields = vec![
        ("words", json::string(text(criterion, "words").unwrap_or(""))),
        ("gate", gate.map_or_else(|| criterion.get("gate").clone(), json::string)),
        ("checked_by", sorted(criterion.get("checked_by"))),
    ];
    if let Some(varying) = criterion.opt("varying") {
        fields.push(("varying", varying.clone()));
    }
    // Decision 0048: a scoped criterion's baseline binds the judged project and the authored scopes.
    for key in SCOPE_FIELDS {
        if let Some(value) = criterion.opt(key) {
            fields.push((key, value.clone()));
        }
    }
    fields.extend(SCHEDULE_FIELDS.into_iter().filter_map(|key| criterion.opt(key).map(|value| (key, value.clone()))));
    // Issue 249: the links the owner declares not applicable are part of what the owner
    // confirms, exactly as given. Decision 0099 says what one of them changes.
    if let Some(declared) = criterion.opt("not_applicable") {
        fields.push(("not_applicable", declared.clone()));
    }
    json::object(fields)
}

/// The kind that a check's preimage gives, if it gives one that is text.
fn kind_of(check: &Value) -> Option<&str> {
    text(check.opt("preimage")?, "kind")
}

/// What these checks are, and the ones that they are planted in, wherever their names don't say it. `defects` gives for each
/// the check it is planted in, or null for no planted defect (decision 0104). `kinds` gives the kind of each that isn't
/// `check`, or null where its preimage gives none that is text (decision 0099). Of a check that the project doesn't have they
/// say nothing. A field that would be empty is left out, so a goal with nothing but checks of code that are what their names
/// say keeps the baseline it had before.
fn checks_unsaid<'a>(names: impl Iterator<Item = &'a Value>, obligations: &'a Value) -> Vec<(&'static str, Value)> {
    let mut defects = Vec::new();
    let mut kinds = Vec::new();
    let mut seen = BTreeSet::new();
    let mut left: Vec<&str> = names.map(Value::str).collect();
    while let Some(name) = left.pop() {
        let Some(check) = obligations.opt(name).filter(|_| seen.insert(name)) else { continue };
        let of = text(check, "defect_of");
        // What the name says: everything before the last mark, or no planted defect where it holds none.
        if of != name.rsplit_once(DEFECT_MARK).map(|(told, _)| told) {
            defects.push((name.to_owned(), of.map_or(Value::Null, json::string)));
        }
        let kind = kind_of(check);
        if kind != Some("check") {
            kinds.push((name.to_owned(), kind.map_or(Value::Null, json::string)));
        }
        left.extend(of);
    }
    let defects = (!defects.is_empty()).then_some(("defects", Value::Object(defects)));
    let kinds = (!kinds.is_empty()).then_some(("kinds", Value::Object(kinds)));
    defects.into_iter().chain(kinds).collect()
}

/// Decision 0099 rule 3: a criterion has a check that isn't one of code, and none that looked at code. A planted defect
/// shows that its check notices a mistake, not that the code has none. Of a check that the project doesn't have nobody
/// knows it.
fn no_look_at_code(checked_by: &[Value], obligations: &Value) -> bool {
    let checks: Vec<&Value> = checked_by.iter().filter_map(|name| obligations.opt(name.str())).collect();
    let of_code = |check: &Value| kind_of(check).is_some_and(|kind| CODE_KINDS.contains(&kind));
    checks.iter().any(|check| !of_code(check)) && !checks.iter().any(|check| of_code(check) && text(check, "defect_of").is_none())
}

/// Whether a link that a criterion declares not applicable is the one from the specification to the code.
pub(crate) fn is_code_link(link: &Value) -> bool {
    matches!(link, Value::String(link) if link == LINKS[0])
}

fn baseline(i: &Value, obligations: &Value) -> String {
    let criteria = Value::Object(
        i.get("criteria").object().iter()
            .map(|(name, criterion)| (name.clone(), criterion_view(criterion, None)))
            .collect(),
    );
    let checks = i.get("criteria").object().iter().flat_map(|(_, criterion)| criterion.get("checked_by").array());
    let mut fields = vec![
        ("owner", i.get("owner").clone()),
        // The intent as written; the empty string when the scenario gives none.
        ("words", json::string(text(i, "words").unwrap_or(""))),
        ("children", sorted(i.get("children"))),
        ("criteria", criteria),
    ];
    fields.extend(checks_unsaid(checks, obligations));
    canonical::identity(&json::object(fields))
}
const MAX_EXACT_SECOND: i64 = 9_007_199_254_740_991;

pub(crate) fn whole_second(value: &Value) -> Option<i64> {
    match value {
        Value::Number(seconds) if (0..=MAX_EXACT_SECOND).contains(seconds) => Some(*seconds),
        _ => None,
    }
}

fn first_delivery<'a>(ledger: &'a Ledger, authority: Option<(usize, &(String, Value))>,
                      intent: &str, baseline: &str) -> Option<(usize, &'a Value, i64)> {
    let (at, (_, confirmation)) = authority?;
    let confirmation = canonical::identity(confirmation);
    ledger.iter().enumerate().skip(at + 1).find_map(|(index, (kind, record))| {
        if kind != "delivery" || !matches!(record, Value::Object(fields) if fields.len() == 4)
            || record.text("intent") != Some(intent) || record.text("baseline") != Some(baseline)
            || record.text("confirmation") != Some(confirmation.as_str())
        {
            return None;
        }
        Some((index, record, record.opt("delivered_at").and_then(whole_second)?))
    })
}

/// The state of a deferred criterion's schedule. Its due date has to be a second that can be written down exactly. Where no
/// delivery has happened yet, that is tried from the earliest time one can still have, and no due date is reported (decision
/// 0075). `first` is the first delivery on record, `delivered` the same unless it is dated after the report.
fn deferred_schedule(criterion: &Value, first: Option<i64>, delivered: Option<i64>, as_of: Option<i64>,
                     maximum: Option<i64>) -> (&'static str, Value) {
    let days = criterion.opt("limit_days").and_then(whole_second).filter(|days| *days > 0);
    let valid = criterion.text("condition").is_some_and(|words| !words.is_empty()) && days.is_some();
    let blocked = days.zip(maximum).is_some_and(|(days, maximum)| days > maximum);
    let start = first.or(as_of).unwrap_or(0);
    let last = days.and_then(|days| days.checked_mul(86400)?.checked_add(start)).filter(|second| *second <= MAX_EXACT_SECOND);
    let state = match (valid, blocked, last, delivered, as_of) {
        (false, ..) => "invalid_schedule",
        (_, true, ..) => "policy_blocked",
        (_, _, None, ..) => "invalid_schedule",
        (_, _, _, None, _) => "unrecorded",
        (_, _, _, _, None) => "clock_missing",
        (_, _, Some(deadline), _, Some(now)) if now > deadline => "overdue",
        _ => "pending",
    };
    let due = last.filter(|_| valid && !blocked && delivered.is_some());
    (state, json::object(vec![
        ("state", json::string(state)),
        ("delivered_at", delivered.map_or(Value::Null, Value::Number)),
        ("due_at", due.map_or(Value::Null, Value::Number)),
    ]))
}

struct ObservationScope<'a> {
    intent: &'a Value,
    name: &'a str,
    baseline: &'a str,
    criterion: &'a str,
    binding: &'a Value,
    grant: Option<usize>,
}

fn close_deferred<'a>(
    ledger: &'a Ledger,
    policy: &Value,
    scope: ObservationScope,
    delivered: (usize, i64),
    deadline: i64,
    now: i64,
) -> Option<(i64, usize, &'a Value)> {
    let (index, delivered_at) = delivered;
    let required = floor(policy, "close-deferred");
    let source_applies = |grade| match policy.opt("deferred_observation_source") {
        None => true,
        Some(Value::String(source)) if source == "declared" => true,
        Some(Value::String(source)) if source == "attested" => grade >= 2,
        _ => false,
    };
    let after = index.max(scope.grant.unwrap_or(index));
    agreed(&ledger[after + 1..], "close-deferred")
        .enumerate()
        .filter_map(|(order, act)| {
            let at = act.opt("observed_at").and_then(whole_second)?;
            if at < delivered_at || at > deadline || at > now
                || sub(act, "lineage", "intent") != Some(scope.name)
                || sub(act, "lineage", "kind") != Some("close-deferred")
                || sub(act, "actor", "id").is_none_or(str::is_empty)
                || sub(act, "worker", "id").is_none()
                || sub(act, "worker", "id") != scope.intent.text("worker")
                || acts::malformed(act)
            {
                return None;
            }
            let target = canonical::identity(&json::object(vec![
                ("intent", json::string(scope.name)),
                ("baseline", json::string(scope.baseline)),
                ("criterion", json::string(scope.criterion)),
                ("criterion_identity", scope.binding.get("criterion_identity").clone()),
                ("delivery", scope.binding.get("delivery").clone()),
                ("grant", scope.binding.get("grant").clone()),
                ("observed_at", Value::Number(at)),
            ]));
            if act.text("target") != Some(&target) {
                return None;
            }
            let grade = level(act, policy, scope.intent);
            (grade >= required && source_applies(grade)).then_some((at, grade, act, order))
        })
        .max_by_key(|(at, grade, _, order)| (*grade, std::cmp::Reverse((*at, *order))))
        .map(|(at, grade, act, _)| (at, grade, act))
}

fn sample_declaration(plan: &Value) -> Option<(i64, i64)> {
    if plan.text("binding").is_some_and(|binding| !binding.is_empty()) && plan.object().len() == 3 {
        varying::declaration(&json::object(vec![("runs", plan.get("runs").clone()),
                                                 ("agree", plan.get("agree").clone())]))
    } else {
        varying::declaration(plan)
    }
}

fn needs_sample(criterion: &Value, obligation: &str) -> bool {
    match criterion.opt("varying") {
        Some(Value::Object(fields)) => fields.iter().any(|(name, _)| name == obligation),
        Some(_) => true,
        None => false,
    }
}
/// Whether an evidence entry is a record at all. One that is not counts for
/// nothing and is not counted as rejected either. A pass that states how far it
/// looked without saying that it finished is none (decision 0080).
fn is_record(body: &Value) -> bool {
    ["obligation", "platform", "writer", "core_key"]
        .iter()
        .all(|f| text(body, f).is_some())
        && matches!(body.opt("preimage"), Some(Value::Object(_)))
        && text(body, "verdict").is_some_and(|v| evidence::VERDICTS.contains(&v))
        && !is_unfinished_pass(body)
}
fn is_unfinished_pass(body: &Value) -> bool {
    text(body, "verdict") == Some("passed")
        && body.opt("reach").is_some_and(|reach| !matches!(reach.opt("finished"), Some(Value::Bool(true))))
}
/// The key an evidence record stands under, or none if the record is rejected:
/// it must state the core key of its own preimage.
fn stated_key(body: &Value) -> Option<String> {
    let key = canonical::core_key(body.opt("preimage")?).ok()?;
    (text(body, "core_key") == Some(key.as_str())).then_some(key)
}
/// Whether an evidence record counts for the obligation `name`, whose key as things stand is `key`.
fn counts(body: &Value, name: &str, key: Option<&str>, own: &Value, policy: &Value) -> bool {
    let writer = text(body, "writer");
    text(body, "obligation") == Some(name)
        && key.is_some()
        && stated_key(body).as_deref() == key
        && text(body, "platform").is_some()
        && text(body, "platform") == text(own, "platform")
        && writer.is_some_and(|writer| trusted_writer(writer, own, policy))
}

fn trusted_writer(writer: &str, own: &Value, policy: &Value) -> bool {
    text(own, "writer") == Some(writer)
        || list(policy.opt("trusted_writers")).iter().any(|w| matches!(w, Value::String(s) if s == writer))
}
/// A stable word for why a check has no answer (protocol/ledger.md): it starts with a
/// lowercase ASCII letter and uses only lowercase letters, digits and hyphens.
pub(crate) fn is_reason(reason: &str) -> bool {
    reason.as_bytes().split_first().is_some_and(|(first, rest)| {
        first.is_ascii_lowercase()
            && rest.iter().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || *c == b'-')
    })
}

/// How far a result says it looked (decision 0080): exactly whether the search was finished,
/// and what the provider states about it, as names with whole numbers or strings.
pub(crate) fn is_reach(value: &Value) -> bool {
    matches!(value, Value::Object(fields) if fields.len() == 2)
        && matches!(value.opt("finished"), Some(Value::Bool(_)))
        && matches!(value.opt("stated"), Some(Value::Object(stated))
            if stated.iter().all(|(_, v)| matches!(v, Value::Number(_) | Value::String(_))))
}

/// What a result or a provider takes for granted (decision 0093, rule 2): a list of texts,
/// none of them empty.
pub(crate) fn takes_for_granted(value: &Value) -> bool {
    matches!(value, Value::Array(texts)
        if texts.iter().all(|text| matches!(text, Value::String(t) if !t.is_empty())))
}

/// What an executor says about how far it kept a run apart (decision 0094), the weakest word first.
pub(crate) const ISOLATION: [&str; 3] = ["none", "best-effort", "enforced"];

/// Where a word stands among them. A missing or unknown one promises nothing.
pub(crate) fn isolation_rank(word: Option<&Value>) -> usize {
    let is = |known: &&str| matches!(word, Some(Value::String(word)) if word == known);
    ISOLATION.iter().position(is).unwrap_or(0)
}

/// Whether an entry has the shape of one that explains a missing verdict: `unsupported`
/// (decision 0042) has six fields, `undecided` (decision 0080) eight.
fn explains(kind: &str, body: &Value) -> bool {
    let says = |field, words: [&str; 2]| text(body, field).is_some_and(|word| words.contains(&word));
    let fields = if let Value::Object(fields) = body { fields.len() } else { 0 };
    text(body, "reason").is_some_and(is_reason)
        && match kind {
            "unsupported" => fields == 6,
            "undecided" => {
                fields == 8 && says("outcome", ["error", "unavailable"]) && says("by", ["host", "provider"])
            }
            _ => false,
        }
}

/// The entry that says why `name` has no verdict, as its kind and body: the latest of either
/// kind for its current key, by this writer on this platform.
pub(crate) fn latest_explanation<'a>(
    entries: impl DoubleEndedIterator<Item = (&'a str, &'a Value)>,
    name: &str,
    key: &str,
    own: &Value,
) -> Option<(&'a str, &'a Value)> {
    entries.rev().find(|(kind, body)| {
        explains(kind, body)
            && text(body, "obligation") == Some(name)
            && text(body, "writer").is_some()
            && text(body, "writer") == text(own, "writer")
            && text(body, "platform").is_some()
            && text(body, "platform") == text(own, "platform")
            && stated_key(body).as_deref() == Some(key)
    })
}

/// How far the result looked that an obligation shows: the reach of the latest record that
/// gives its level, word for word, or that none is stated (decision 0080).
fn stated_reach(counting: &[&Value]) -> Value {
    // Of several at the strongest level, `max_by_key` gives the last.
    let shown = counting.iter().max_by_key(|b| stated_level(b));
    let reach = shown.and_then(|b| b.opt("reach")).filter(|reach| is_reach(reach));
    reach.cloned().unwrap_or_else(|| json::string("not-stated"))
}
/// What the results that count take for granted (decision 0093, rule 3): every text in their
/// own lists, sorted, each once, and whether each of them has a list. One of another shape
/// says nothing.
fn granted(counting: &[&Value]) -> Value {
    let lists: Vec<&Value> = counting
        .iter()
        .filter_map(|b| b.opt("trusted_base"))
        .filter(|list| takes_for_granted(list))
        .collect();
    let mut items: Vec<Value> = lists.iter().flat_map(|list| list.array()).cloned().collect();
    items.sort_by(|x, y| json::key_order(x.str(), y.str()));
    items.dedup_by(|x, y| x.str() == y.str());
    json::object(vec![
        ("items", Value::Array(items)),
        ("stated", Value::Bool(lists.len() == counting.len())),
    ])
}
/// What the records that a pass has its level from say about their strength (decision 0097, rule 5): each class with
/// its rank once, the strongest rank first, and those of one rank by class. A record that gives no such pair adds nothing.
fn strengths(deciding: &[&Value]) -> Value {
    let pair = |b: &&Value| {
        let strength = b.opt("strength")?;
        let word = text(strength, "rank")?;
        Some((host::RANKS.iter().position(|known| *known == word)?, text(strength, "class")?.to_owned()))
    };
    let mut stated: Vec<(usize, String)> = deciding.iter().filter_map(pair).collect();
    stated.sort_by(|(rank, class), (other, name)| other.cmp(rank).then_with(|| json::key_order(class, name)));
    stated.dedup();
    let shown = |(rank, class): (usize, String)| {
        json::object(vec![("class", Value::String(class)), ("rank", json::string(host::RANKS[rank]))])
    };
    Value::Array(stated.into_iter().map(shown).collect())
}
/// A string inside an object inside the record, such as `actor.id`.
fn sub<'a>(r: &'a Value, field: &str, name: &str) -> Option<&'a str> {
    r.opt(field).and_then(|f| text(f, name))
}
/// The least separation at which an act of this kind counts.
fn floor(policy: &Value, kind: &str) -> usize {
    acts::floor(policy.opt("floors"), kind)
}
/// The level an evidence record states, on the assurance scale. One that states
/// none, or something not on the scale, is `asserted`.
fn stated_level(body: &Value) -> usize {
    text(body, "level").and_then(assurance::rank).unwrap_or(1)
}
/// The level shown for an obligation from its status and the levels of the records that decide it.
fn obligation_level(status: &str, levels: impl Iterator<Item = usize>) -> usize {
    if status == "passed" {
        levels.max().unwrap_or(0)
    } else {
        0
    }
}
/// The level shown for a criterion: the weakest among its obligations, `none` if it has none.
fn criterion_level(levels: impl Iterator<Item = usize>) -> usize {
    levels.min().unwrap_or(0)
}
/// The level shown for an intent, and the criterion it rests on: the weakest among
/// all criteria, soft ones included, and the first criterion in sorted order at that level.
fn headline<'a>(criteria: &[(&'a str, &Criterion, usize)]) -> (usize, Option<&'a str>) {
    let level = criteria.iter().map(|(_, _, l)| *l).min().unwrap_or(0);
    let criterion = criteria
        .iter()
        .filter(|(_, _, l)| *l == level)
        .map(|(name, _, _)| *name)
        .min_by(|a, b| json::key_order(a, b));
    (level, criterion)
}
#[derive(Default)]
struct AmendmentEffects<'a> {
    criteria: BTreeMap<&'a str, Value>,
    criterion_sources: BTreeMap<&'a str, usize>,
    tickets: BTreeSet<&'a str>,
    applied: BTreeMap<usize, usize>,
    resolved: usize,
}

fn timing_value(field: &str, value: &str) -> Option<Value> {
    let parsed = crate::wire::strict(value).ok()?;
    if json::encode(&parsed) != value {
        return None;
    }
    match (field, &parsed) {
        (_, Value::Null) => Some(parsed),
        ("condition", Value::String(condition)) if !condition.is_empty() => Some(parsed),
        ("limit_days", Value::Number(days)) if whole_second(&parsed).is_some() && *days > 0 => Some(parsed),
        _ => None,
    }
}

fn has_schedule(criterion: &Value) -> bool {
    SCHEDULE_FIELDS.iter().any(|key| criterion.opt(key).is_some())
}

fn valid_schedule_change(before: &Value, current: &Value) -> bool {
    if text(current, "gate") != Some("deferred") {
        return !has_schedule(current);
    }
    if !has_schedule(current) {
        return text(before, "gate") == Some("deferred") && !has_schedule(before);
    }
    current.text("condition").is_some_and(|text| !text.is_empty())
        && current.opt("limit_days").and_then(whole_second).is_some_and(|days| days > 0)
}

fn criterion_changes<'a>(
    delta: &'a Value,
    intent: Option<&Value>,
    effective: &BTreeMap<&str, Value>,
) -> Option<BTreeMap<&'a str, Value>> {
    let changes = list(delta.opt("changes"));
    if changes.is_empty() {
        return None;
    }
    let mut edits = BTreeMap::new();
    let mut seen = BTreeSet::new();
    for change in changes {
        let Value::Object(fields) = change else {
            return None;
        };
        if fields.len() != 3 {
            return None;
        }
        let (criterion, field) = text(change, "what")?.strip_prefix("criteria/")?.split_once('/')?;
        let from = text(change, "from")?;
        let to = text(change, "to")?;
        if criterion.is_empty() || from == to || !seen.insert((criterion, field)) {
            return None;
        }
        let (previous, replacement) = match field {
            "gate" if intent::GATES.contains(&from) && intent::GATES.contains(&to) => {
                (json::string(from), json::string(to))
            }
            field if SCHEDULE_FIELDS.contains(&field) => (timing_value(field, from)?, timing_value(field, to)?),
            _ => return None,
        };
        // A historical declaration can be judged for shape without applying it to today's baseline.
        if let Some(intent) = intent {
            let original = intent.get("criteria").opt(criterion)?;
            let current = edits.entry(criterion).or_insert_with(|| {
                effective.get(criterion).cloned().unwrap_or_else(|| criterion_view(original, None))
            });
            if json::encode(current.opt(field).unwrap_or(&Value::Null)) != json::encode(&previous) {
                return None;
            }
            if let Value::Object(fields) = current {
                fields.retain(|(key, _)| key != field);
                if !matches!(replacement, Value::Null) {
                    fields.push((field.to_owned(), replacement));
                }
            }
        }
    }
    if let Some(intent) = intent {
        for (criterion, current) in &edits {
            let before = effective.get(criterion).unwrap_or_else(|| intent.get("criteria").get(criterion));
            if !valid_schedule_change(before, current) {
                return None;
            }
        }
    }
    Some(edits)
}

fn retained_amendment<'a>(kind: &str, record: &'a Value) -> Option<&'a Value> {
    if kind == "act" && text(record, "kind") == Some("grant-amendment") {
        return record.opt("amendment");
    }
    None
}

fn amendment_count(proposals: &[Value], ledger: &Ledger) -> usize {
    let retained: BTreeSet<_> = ledger.iter().filter_map(|(kind, record)| {
        let delta = retained_amendment(kind, record)?;
        Some((text(record, "ticket"), canonical::identity(delta)))
    }).collect();
    retained.len() + proposals.iter().filter(|delta| {
        !retained.contains(&(text(delta, "ticket"), canonical::identity(delta)))
    }).count()
}

fn exact_grant_target(base: &str, delta: &Value) -> String {
    canonical::identity(&json::object(vec![
        ("baseline", json::string(base)),
        ("amendment", delta.clone()),
    ]))
}

fn history_confirmation(record: &Value, name: &str, intent: &Value, policy: &Value) -> bool {
    let target_digest = text(record, "target")
        .and_then(|target| target.strip_prefix("sha256:"))
        .filter(|digest| digest.len() == 64);
    target_digest.and_then(canonical::unhex).is_some()
        && text(record, "ticket").is_some_and(|ticket| !ticket.is_empty())
        && !acts::malformed(record)
        && sub(record, "lineage", "intent") == Some(name)
        && sub(record, "lineage", "kind") == Some("confirm-baseline")
        && sub(record, "actor", "id") == text(intent, "owner")
        && sub(record, "worker", "id") == text(intent, "worker")
        && level(record, policy, intent) >= floor(policy, "confirm-baseline")
}

fn amendment_effects<'a>(
    ledger: &'a Ledger,
    name: &str,
    intent: &Value,
    base: &str,
    policy: &Value,
) -> AmendmentEffects<'a> {
    let mut effects = AmendmentEffects::default();
    for (index, (kind, r)) in ledger.iter().enumerate() {
        let Some(delta) = retained_amendment(kind, r) else {
            continue;
        };
        let Some(ticket) = text(r, "ticket").filter(|ticket| !ticket.is_empty()) else {
            continue;
        };
        effects.tickets.insert(ticket);
        if text(delta, "ticket") != Some(ticket)
            || text(delta, "intent") != Some(name)
            || !matches!(delta, Value::Object(fields) if fields.len() == 6)
            || !text(delta, "name").is_some_and(|s| !s.is_empty())
            || text(delta, "reason").is_none()
            || !text(intent, "owner").is_some_and(|id| !id.is_empty())
            || !text(intent, "worker").is_some_and(|id| !id.is_empty())
            || text(delta, "granted_by") != text(intent, "owner")
            || !matches!(text(r, "result"), Some("agreed" | "refused"))
        {
            continue;
        }
        let closes = ledger.iter().filter(|(kind, record)| {
            kind == "act"
                && text(record, "kind") == Some("grant-amendment")
                && text(record, "ticket") == Some(ticket)
                && matches!(text(record, "result"), Some("agreed" | "refused"))
        });
        if closes.count() != 1
            || acts::malformed(r)
            || sub(r, "lineage", "intent") != Some(name)
            || sub(r, "lineage", "kind") != Some("grant-amendment")
            || sub(r, "actor", "id") != text(intent, "owner")
            || sub(r, "worker", "id") != text(intent, "worker")
        {
            continue;
        }
        let target = exact_grant_target(base, delta);
        if text(r, "target") != Some(target.as_str()) {
            let new_confirmation = agreed(&ledger[index + 1..], "confirm-baseline").any(|record| {
                text(record, "target") == Some(base) && history_confirmation(record, name, intent, policy)
            });
            let old_confirmation = agreed(&ledger[..index], "confirm-baseline").any(|record| {
                history_confirmation(record, name, intent, policy)
                    && text(record, "target").is_some_and(|earlier| {
                        earlier != base && text(r, "target") == Some(exact_grant_target(earlier, delta).as_str())
                    })
            });
            if new_confirmation && old_confirmation && criterion_changes(delta, None, &BTreeMap::new()).is_some() {
                effects.resolved += 1;
            }
            continue;
        }
        let had_confirmation = confirmations(&ledger[..index], name, intent, base, policy)
            .into_iter()
            .any(|grade| grade >= floor(policy, "confirm-baseline"));
        if !had_confirmation {
            continue;
        }
        let Some(changes) = criterion_changes(delta, Some(intent), &effects.criteria) else {
            continue;
        };
        effects.resolved += 1;
        let grade = level(r, policy, intent);
        if text(r, "result") == Some("agreed") && grade >= floor(policy, "grant-amendment") {
            effects.criterion_sources.extend(changes.keys().map(|name| (*name, index)));
            effects.criteria.extend(changes);
            effects.applied.insert(index, grade);
        }
    }
    effects
}

/// Agreed exceptions, with the self-graded records first and the rest in ledger order.
fn exceptions(
    ledger: &Ledger,
    name: &str,
    intent: &Value,
    policy: &Value,
    effects: &AmendmentEffects,
) -> Value {
    let owner = text(intent, "owner");
    let floor = floor(policy, "grant-amendment");
    let (mut counted, mut below) = (0, 0);
    let mut records = Vec::new();
    for (index, (kind, r)) in ledger.iter().enumerate() {
        if kind != "act"
            || text(r, "kind") != Some("grant-amendment")
            || text(r, "result") != Some("agreed")
            || sub(r, "lineage", "intent") != Some(name)
        {
            continue;
        }
        let actor = sub(r, "actor", "id");
        let separation = level(r, policy, intent);
        let by_owner = owner.is_some() && actor == owner;
        let counts = if r.opt("amendment").is_some()
            || text(r, "ticket").is_some_and(|ticket| effects.tickets.contains(ticket))
        {
            effects.applied.contains_key(&index)
        } else {
            by_owner && separation >= floor
        };
        if counts {
            counted += 1;
        } else {
            below += 1;
        }
        let label = |value: Option<&str>| value.map_or(Value::Null, json::string);
        records.push((
            separation,
            json::object(vec![
                ("ticket", label(text(r, "ticket"))),
                ("target", label(text(r, "target"))),
                ("actor", label(actor)),
                ("separation", json::string(acts::LEVELS[separation])),
                ("counted", Value::Bool(counts)),
            ]),
        ));
    }
    records.sort_by_key(|(separation, _)| *separation != 0);
    json::object(vec![
        ("counted", count(counted)),
        ("below_floor", count(below)),
        (
            "records",
            Value::Array(records.into_iter().map(|(_, record)| record).collect()),
        ),
    ])
}
/// The level of an act record for an intent: graded as any act, but `self` when it is not about the intent's worker.
fn level(r: &Value, policy: &Value, intent: &Value) -> usize {
    let worker = sub(r, "worker", "id");
    if worker.is_none() || worker != text(intent, "worker") {
        0
    } else {
        acts::grade(r, policy).level
    }
}
fn agreed<'a>(ledger: &'a Ledger, kind: &'a str) -> impl Iterator<Item = &'a Value> {
    ledger
        .iter()
        .filter(move |(k, r)| {
            k == "act" && text(r, "kind") == Some(kind) && text(r, "result") == Some("agreed")
        })
        .map(|(_, r)| r)
}
/// The levels of the agreed acts that would confirm the intent but for the floor.
fn confirmations(
    ledger: &Ledger,
    name: &str,
    intent: &Value,
    base: &str,
    policy: &Value,
) -> Vec<usize> {
    agreed(ledger, "confirm-baseline")
        .filter_map(|record| confirmation_grade(record, name, intent, base, policy))
        .collect()
}

fn confirmation_grade(record: &Value, name: &str, intent: &Value, base: &str, policy: &Value) -> Option<usize> {
    let owner = text(intent, "owner");
    (sub(record, "lineage", "intent") == Some(name)
        && text(record, "target") == Some(base)
        && owner.is_some()
        && sub(record, "actor", "id") == owner)
        .then(|| level(record, policy, intent))
}
/// The highest level among the agreed acts matching one criterion with one obligation.
fn match_check(
    ledger: &Ledger,
    name: &str,
    criterion: &str,
    obligation: &Value,
    obligations: &Value,
    intent: &Value,
    policy: &Value,
) -> usize {
    let mut fields = vec![
        ("intent", json::string(name)),
        ("criterion", json::string(criterion)),
        ("obligation", obligation.clone()),
    ];
    fields.extend(checks_unsaid(std::iter::once(obligation), obligations));
    let target = canonical::identity(&json::object(fields));
    agreed(ledger, "match-check")
        .filter(|r| text(r, "target") == Some(target.as_str()))
        .map(|r| level(r, policy, intent))
        .max()
        .unwrap_or(0)
}
/// The separation report from the level of each act there must be, the confirmation first.
fn separation(levels: &[(&str, usize)]) -> Value {
    let weakest = levels.iter().map(|(_, x)| *x).min().unwrap_or(0);
    let kind = levels
        .iter()
        .find(|(_, x)| *x == weakest)
        .map_or("confirm-baseline", |(k, _)| k);
    let apart = levels.iter().filter(|(_, x)| *x >= 2).count();
    json::object(vec![
        ("weakest", json::string(acts::LEVELS[weakest])),
        ("act", json::string(kind)),
        ("apart_or_better", Value::Number(apart as i64)),
        ("of", Value::Number(levels.len() as i64)),
        ("independence_verified", Value::Bool(weakest >= 2)),
    ])
}
/// Whether a criterion fails its project: one of its obligations is failed or in conflict, and
/// its gate is hard or deferred. A soft criterion never does (decision 0050 row 1).
fn fails_project<'a>(gate: &str, mut verdicts: impl Iterator<Item = &'a str>) -> bool {
    matches!(gate, "hard" | "deferred") && verdicts.any(|s| matches!(s, "failed" | "conflict"))
}
/// Project status from each required intent: its status and whether a hard or deferred check
/// failed, or nothing if there is no such intent.
fn project(required: &[Option<(&str, bool)>]) -> &'static str {
    if required.is_empty() {
        "nothing-required"
    } else if required.iter().any(|r| matches!(r, Some((_, true)))) {
        "failed"
    } else if required
        .iter()
        .all(|r| matches!(r, Some(("delivered" | "fulfilled", _))))
    {
        "passed"
    } else {
        "unknown"
    }
}
/// The gate a `set_gate` step names, if the project has that intent and criterion.
fn gate_of<'a>(intents: &'a mut Value, step: &Value) -> Option<&'a mut Value> {
    intents
        .opt_mut(step.text("intent")?)?
        .opt_mut("criteria")?
        .opt_mut(step.text("criterion")?)?
        .opt_mut("gate")
}
fn count(n: usize) -> Value {
    Value::Number(n as i64)
}

#[derive(Default)]
struct Subtree {
    hard: usize,
    soft: usize,
    deferred: usize,
    deferred_open: usize,
    overdue: bool,
    met: usize,
    uncovered: bool,
    unguarded: bool,
    open: bool,
    failed: bool,
    complete: bool,
}

impl Subtree {
    fn include(&mut self, child: &Self) {
        self.hard += child.hard;
        self.soft += child.soft;
        self.deferred += child.deferred;
        self.deferred_open += child.deferred_open;
        self.overdue |= child.overdue;
        self.met += child.met;
        self.uncovered |= child.uncovered;
        self.unguarded |= child.unguarded;
        self.open |= child.open;
        self.failed |= child.failed;
    }

    fn status(&self, confirmed: bool, minimum: i64) -> &'static str {
        if !confirmed {
            "draft"
        } else if self.uncovered {
            "uncovered"
        } else if self.unguarded || (self.hard as i64) < minimum {
            "unguarded"
        } else if !self.complete || self.open {
            "open"
        } else if self.overdue {
            "overdue"
        } else if self.deferred_open > 0 {
            "delivered"
        } else {
            "fulfilled"
        }
    }
}

// A postorder of the defined intents, from leaves toward their roots. The native
// reader refuses competing parents and cycles. For a direct scenario only fold
// the linked intents that can be reached from the leaves.
fn tree_order(intents: &Value) -> (BTreeMap<&str, &str>, Vec<&str>) {
    let mut parents = BTreeMap::new();
    let mut remaining: BTreeMap<_, _> = intents
        .object()
        .iter()
        .map(|(name, _)| (name.as_str(), 0))
        .collect();
    for (name, intent) in intents.object() {
        for child in list(intent.opt("children")).iter().filter_map(|v| match v {
            Value::String(s) => Some(s.as_str()),
            _ => None,
        }) {
            if remaining.contains_key(child) && !parents.contains_key(child) {
                parents.insert(child, name.as_str());
                *remaining.get_mut(name.as_str()).unwrap() += 1;
            }
        }
    }
    let mut order: Vec<_> = remaining
        .iter()
        .filter_map(|(name, n)| (*n == 0).then_some(*name))
        .collect();
    let mut next = 0;
    while let Some(child) = order.get(next) {
        if let Some(parent) = parents.get(child) {
            let left = remaining.get_mut(parent).unwrap();
            *left -= 1;
            if *left == 0 {
                order.push(parent);
            }
        }
        next += 1;
    }
    (parents, order)
}

/// The report after the last step alone, which is all a project's status reads (step 10).
pub fn last(v: &Value) -> Result<Option<Value>, String> {
    Ok(reports(v, true)?.pop())
}

pub fn run(v: &Value) -> Result<Vec<Value>, String> {
    reports(v, false)
}

/// The report after each step, or with `last_only` after the last step alone. Every step
/// is applied either way, and a report reads only what the steps so far have made, never
/// another report, so leaving the earlier reports unbuilt changes nothing in the last.
fn reports(v: &Value, last_only: bool) -> Result<Vec<Value>, String> {
    let mut obligations = v.get("obligations").clone();
    let mut intents = v.get("intents").clone();
    let policy = v.get("policy");
    let own = v.get("self");
    let as_of = v.opt("as_of").and_then(whole_second);
    let match_floor = floor(policy, "match-check");
    let non_vacuity_minimum = matches!(policy.opt("non_vacuity"), Some(Value::Bool(true)));
    let asked = policy.opt("min_isolation");
    // Read as `none`, a minimum that is no word of the scale would ask for nothing (decision 0094).
    if asked.is_some_and(|value| !matches!(value, Value::String(word) if ISOLATION.contains(&word.as_str()))) {
        return Err("min_isolation is not none, best-effort or enforced".into());
    }
    let isolation_minimum = isolation_rank(asked);
    // Read as `none`, a level that isn't on the scale would ask for nothing either (decision 0097).
    let levels_asked = assurance::level_by_gate(policy.opt("min_shown"))
        .ok_or("min_shown maps hard, soft and deferred to levels of the scale")?;
    let floor = floor(policy, "confirm-baseline");
    let maximum = policy.opt("max_deferred_days").and_then(whole_second).filter(|days| *days > 0);
    let sampling_floor = policy.opt("varying").map_or(Some((1, 0)), varying::policy);
    let min = intent::hard_gate_floor(policy)?;
    let (parents, tree_order) = tree_order(v.get("intents"));
    let amendments = list(v.opt("amendments"));
    let mut ledger: Vec<(String, Value)> = Vec::new();
    let mut out = Vec::new();
    let steps = v.get("steps").array();
    for (index, step) in steps.iter().enumerate() {
        let a = step.get("do");
        if let Some(x) = a.opt("append") {
            if let (Some(kind), Some(body)) = (x.text("kind"), x.opt("body")) {
                ledger.push((kind.into(), body.clone()));
            }
        }
        // A change to an obligation, or a gate, that is not there has nothing to act on.
        if let Some(x) = a.opt("change") {
            let o = x.text("obligation").and_then(|o| obligations.opt_mut(o));
            let preimage = o.and_then(|o| o.opt_mut("preimage"));
            if let (Some(p), Some(to)) = (preimage, x.opt("preimage")) {
                *p = to.clone();
            }
        }
        if let Some(x) = a.opt("set_gate") {
            let to = x.text("to").filter(|g| intent::GATES.contains(g));
            if let (Some(g), Some(to)) = (gate_of(&mut intents, x), to) {
                *g = json::string(to);
            }
        }
        if last_only && index + 1 < steps.len() {
            continue;
        }
        let evidence = || {
            ledger
                .iter()
                .filter(|(k, b)| k == "evidence" && is_record(b))
        };
        let rejected = evidence().filter(|(_, b)| stated_key(b).is_none()).count();
        let mut statuses: BTreeMap<&str, (&'static str, usize)> = BTreeMap::new();
        let mut isolated: BTreeMap<&str, usize> = BTreeMap::new();
        let mut obligations_out = Vec::new();
        for (name, o) in obligations.object() {
            let key = o.opt("preimage").and_then(|p| canonical::core_key(p).ok());
            let counting: Vec<&Value> = evidence()
                .map(|(_, b)| b)
                .filter(|b| counts(b, name, key.as_deref(), own, policy))
                .collect();
            let status = evidence::status(counting.iter().filter_map(|b| text(b, "verdict")));
            // Decision 0094 rule 5: of a pass, those that reach the isolation minimum decide which level
            // and which reach is shown, where there are any.
            let enough = |b: &&Value| status == "passed" && isolation_rank(b.opt("isolation")) >= isolation_minimum;
            let reaching: Vec<&Value> = counting.iter().copied().filter(enough).collect();
            let deciding = if reaching.is_empty() { &counting } else { &reaching };
            let level = obligation_level(status, deciding.iter().map(|b| stated_level(b)));
            statuses.insert(name, (status, level));
            let mut f = vec![("status", json::string(status))];
            if status == "unknown" {
                let entries = ledger.iter().map(|(kind, body)| (kind.as_str(), body));
                match key.as_deref().and_then(|key| latest_explanation(entries, name, key, own)) {
                    Some(("unsupported", body)) => {
                        f.push(("reason", json::string("unsupported")));
                        f.push(("unsupported_reason", body.get("reason").clone()));
                    }
                    Some((_, body)) => {
                        let why = vec![("reason", body.get("reason").clone()), ("by", body.get("by").clone())];
                        f.push(("reason", body.get("outcome").clone()));
                        f.push(("undecided", json::object(why)));
                    }
                    None => f.push(("reason", json::string("never-run"))),
                }
            } else if status != "conflict" {
                f.push(("reach", stated_reach(deciding)));
            }
            if status == "passed" {
                f.push(("strength", strengths(deciding)));
            }
            if status != "unknown" {
                f.push(("trusted_base", granted(&counting)));
                // Decision 0094 rule 4: the strongest word among the results that count.
                let strongest = counting.iter().map(|b| isolation_rank(b.opt("isolation"))).max().unwrap_or(0);
                isolated.insert(name, strongest);
                f.push(("isolation", json::string(ISOLATION[strongest])));
            }
            obligations_out.push((name.clone(), json::object(f)));
        }
        // Decision 0055 rule 4: non_vacuous for every obligation that is not itself a
        // planted defect, from the obligations whose defect_of names it. A planted defect
        // obligation carries no non_vacuous: it is the showing, and is not asked for
        // defects of its own.
        // Decision 0094 rule 5: nor does the pass of one that is below the isolation minimum show anything.
        let isolated_enough = |name: &str| isolated.get(name).is_some_and(|level| *level >= isolation_minimum);
        let mut non_vacuous: BTreeMap<&str, &'static str> = BTreeMap::new();
        for (name, o) in obligations.object() {
            if text(o, "defect_of").is_some() {
                continue;
            }
            let defects: Vec<(&str, &str)> = obligations
                .object()
                .iter()
                .filter(|(_, other)| text(other, "defect_of") == Some(name.as_str()))
                .filter_map(|(other, _)| statuses.get(other.as_str()).map(|(status, _)| (other.as_str(), *status)))
                .collect();
            non_vacuous.insert(
                name,
                if defects.is_empty() {
                    "none-planted"
                } else if defects.iter().all(|(other, status)| *status == "passed" && isolated_enough(other)) {
                    "shown"
                } else {
                    "not-shown"
                },
            );
        }
        for (name, entry) in &mut obligations_out {
            if let (Some(value), Value::Object(fields)) = (non_vacuous.get(name.as_str()), entry) {
                fields.push(("non_vacuous".to_owned(), json::string(value)));
            }
        }
        // With the non-vacuity minimum on, a passed obligation counts for a criterion only
        // when it is shown; a planted defect obligation is not held back. Nor does a pass
        // below the isolation minimum count. A sample holds only results that reached it
        // (decision 0094 rule 7), so there the check's own results decide nothing.
        let held_back = |o: &Value, status: &str, sampled: bool| {
            let vacuous = || non_vacuous.get(o.str()).is_some_and(|value| *value != "shown");
            status == "passed" && ((non_vacuity_minimum && vacuous()) || (!sampled && !isolated_enough(o.str())))
        };
        let mut details = Vec::new();
        let mut totals = BTreeMap::new();
        let mut scheduled_known = false;
        let mut deferred_unresolved = false;
        let mut varying_known = false;
        let mut varying_unresolved = false;
        let amendment_total = amendment_count(amendments, &ledger);
        let mut pending = amendment_total;
        for (name, i) in intents.object() {
            let base = baseline(i, &obligations);
            let confirmations = confirmations(&ledger, name, i, &base, policy);
            let confirmed = confirmations.iter().any(|l| *l >= floor);
            let effects = amendment_effects(&ledger, name, i, &base, policy);
            pending -= effects.resolved;
            let mut levels = vec![(
                "confirm-baseline",
                confirmations.into_iter().max().unwrap_or(0),
            )];
            let mut criteria = Vec::new();
            let mut shown = Vec::new();
            let mut check_levels = Vec::new();
            let mut no_code_checked = Vec::new();
            let mut below_minimum = Vec::new();
            let mut varying_samples = Vec::new();
            let mut schedules = Vec::new();
            let mut observation_levels = Vec::new();
            let mut overdue = false;
            let mut failed = false;
            let confirmation = || ledger.iter().enumerate().find(|(_, (kind, body))| {
                kind == "act" && text(body, "kind") == Some("confirm-baseline")
                    && text(body, "result") == Some("agreed")
                    && confirmation_grade(body, name, i, &base, policy).is_some_and(|grade| grade >= floor)
            });
            let confirmation = confirmation();
            let selected = first_delivery(&ledger, confirmation, name, &base);
            let delivery = selected.filter(|(_, _, at)| as_of.is_none_or(|now| *at <= now));
            for (cn, original) in i.get("criteria").object() {
                let changed = effects.criteria.get(cn.as_str());
                let c = changed.unwrap_or(original);
                let grant = effects.criterion_sources.get(cn.as_str()).copied();
                // Only an observation that meets its schedule closes a deferred criterion. One that
                // states no schedule has none to meet, and stays open (decision 0050 row 10).
                let live_schedule = text(c, "gate") == Some("deferred");
                let mut observed = false;
                let mut can_be_met = false;
                scheduled_known |= live_schedule || text(original, "gate") == Some("deferred");
                if live_schedule {
                    let (state, mut details) = deferred_schedule(c, selected.map(|(_, _, at)| at), delivery.map(|(_, _, at)| at), as_of, maximum);
                    can_be_met = !matches!(state, "invalid_schedule" | "policy_blocked");
                    if let Some((_, (_, confirmed))) = confirmation {
                        let binding = json::object(vec![
                            ("confirmation", json::string(&canonical::identity(confirmed))),
                            ("criterion_identity", json::string(&canonical::identity(&criterion_view(c, None)))),
                            ("delivery", selected.map_or(Value::Null, |(_, record, _)| json::string(&canonical::identity(record)))),
                            ("grant", grant.map_or(Value::Null, |idx| json::string(&canonical::identity(&ledger[idx].1)))),
                        ]);
                        let observation = delivery.zip(as_of).zip(details.opt("due_at").and_then(whole_second))
                            .and_then(|(((index, _, delivered), now), deadline)| close_deferred(
                                &ledger, policy, ObservationScope {
                                    intent: i, name, baseline: &base, criterion: cn, binding: &binding, grant,
                                }, (index, delivered), deadline, now,
                            ));
                        if let Some((at, grade, act)) = observation {
                            *details.opt_mut("state").expect("schedule has a state") = json::string("observed");
                            if let Value::Object(fields) = &mut details {
                                fields.extend([
                                    ("observed_at".into(), Value::Number(at)),
                                    ("observer".into(), json::string(sub(act, "actor", "id").expect("named observer"))),
                                    ("observation".into(), json::string(&canonical::identity(act))),
                                    ("separation".into(), json::string(acts::LEVELS[grade])),
                                ]);
                            }
                            observed = true;
                            observation_levels.push(("close-deferred", grade));
                        }
                        if let Value::Object(fields) = &mut details {
                            fields.push(("binding".into(), binding));
                        }
                    }
                    overdue |= !observed && state == "overdue";
                    schedules.push((cn.clone(), details));
                }
                deferred_unresolved |= live_schedule && !observed;
                let checked_by = c.get("checked_by").array();
                // Decision 0055 rule 3: any pairing below the match-check floor caps the criterion.
                let mut match_below = false;
                for o in checked_by {
                    let best = match_check(&ledger, name, cn, o, &obligations, i, policy);
                    match_below |= best < match_floor;
                    levels.push(("match-check", best));
                }
                let mut samples = BTreeMap::new();
                if let Some(plans) = c.opt("varying") {
                    varying_known = true;
                    let authorized = confirmation;
                    let start = authorized.map_or(ledger.len(), |(idx, _)| idx.max(grant.unwrap_or(idx)) + 1);
                    for o in checked_by.iter().filter(|o| needs_sample(c, o.str())) {
                        let obligation = o.str();
                        let declaration = plans.opt(obligation).and_then(sample_declaration);
                        let violations = declaration.map_or_else(Vec::new, |value| varying::policy_violations(value, sampling_floor));
                        let target = authorized.and_then(|(_, (_, confirmed))| {
                            declaration?;
                            if !violations.is_empty() {
                                return None;
                            }
                            let key = canonical::core_key(obligations.opt(obligation)?.opt("preimage")?).ok()?;
                            let effective = criterion_view(c, None);
                            let mut binding = vec![
                                ("intent", json::string(name)),
                                ("baseline", json::string(&base)),
                                ("criterion", json::string(cn)),
                                ("criterion_identity", json::string(&canonical::identity(&effective))),
                                ("obligation", o.clone()),
                                ("core_key", json::string(&key)),
                                ("platform", json::string(text(own, "platform")?)),
                                ("confirmation", json::string(&canonical::identity(confirmed))),
                                ("grant", grant.map_or(Value::Null, |idx| json::string(&canonical::identity(&ledger[idx].1)))),
                            ];
                            // Decision 0094 rule 7: with a minimum, a result from before it is one of another sample.
                            if isolation_minimum > 0 {
                                binding.push(("min_isolation", json::string(ISOLATION[isolation_minimum])));
                            }
                            Some(canonical::identity(&json::object(binding)))
                        });
                        let mut sample = varying::project_sample(target, declaration, &ledger[start..],
                            |writer| !writer.is_empty() && trusted_writer(writer, own, policy));
                        if !violations.is_empty() {
                            if let Value::Object(fields) = &mut sample.details {
                                fields.push(("policy_violations".to_owned(), Value::Array(violations.into_iter().map(json::string).collect())));
                            }
                        }
                        varying_unresolved |= sample.verdict == "pending";
                        samples.insert(obligation, sample);
                    }
                    varying_unresolved |= samples.is_empty();
                }
                // An obligation the project does not have is never passed, and shows nothing.
                let found = |o: &Value| {
                    if let Some(sample) = samples.get(o.str()) {
                        match sample.verdict {
                            "pending" => ("unknown", 0),
                            "passed" => ("passed", assurance::rank("sampled").unwrap_or(0)),
                            terminal => (terminal, 0),
                        }
                    } else {
                        *statuses.get(o.str()).unwrap_or(&("unknown", 0))
                    }
                };
                // Read from the checks themselves: an open or closed observation hides no failure.
                let gate = intent::gate_as_read(c.opt("gate"));
                failed |= fails_project(gate, checked_by.iter().map(|o| found(o).0));
                let of = |o: &Value| {
                    if live_schedule {
                        return ("unknown", 0);
                    }
                    let (status, level) = found(o);
                    // Held back by a minimum, it counts as not passed for the criterion
                    // and shows no level for it; its own status, non_vacuous and isolation
                    // in the report say which it is.
                    if held_back(o, status, samples.contains_key(o.str())) {
                        ("unknown", 0)
                    } else {
                        (status, level)
                    }
                };
                let mut criterion = Criterion {
                    gate: gate.into(),
                    // A schedule that an observation can meet covers a criterion that nothing checks; without one it is uncovered (decision 0075).
                    checks: if live_schedule && (can_be_met || !checked_by.is_empty()) {
                        vec![if observed { "passed" } else { "unknown" }.to_owned()]
                    } else {
                        checked_by.iter().map(|o| of(o).0.to_owned()).collect()
                    },
                    below: false,
                };
                // The level that each of its checks reaches for it, before anything below allows the criterion less (decision 0100,
                // rule 9). An observation gives a deferred criterion its level, so the report says it of none of those.
                let reaches: BTreeMap<&str, usize> = checked_by.iter().map(|o| (o.str(), of(o).1)).collect();
                if !live_schedule {
                    check_levels.push((cn.clone(), json::object(reaches.iter()
                        .map(|(name, reached)| (*name, json::string(assurance::SCALE[*reached])))
                        .collect())));
                }
                let level = if observed { assurance::rank("asserted").unwrap_or(0) }
                    else { criterion_level(reaches.values().copied()) };
                let reached = if changed.is_some() || match_below {
                    level.min(1)
                } else {
                    level
                };
                // After all of that, a criterion that nobody looked at code for shows `none`, unless its owner has confirmed
                // that it is about the specification itself. The report names it with the level that it has otherwise
                // (decision 0099).
                let no_code = !live_schedule && no_look_at_code(checked_by, &obligations);
                let declared = confirmed && list(c.opt("not_applicable")).iter().any(is_code_link);
                if no_code {
                    no_code_checked.push((cn.clone(), json::object(vec![
                        ("level", json::string(assurance::SCALE[reached])),
                        ("declared", Value::Bool(declared)),
                    ])));
                }
                let shows = if no_code && !declared { 0 } else { reached };
                shown.push((cn.as_str(), shows));
                // A criterion that has what its gate calls for is met at the level that the policy asks of that gate, compared
                // with the one that the report shows. Below it the report says what keeps it there: each check that reaches
                // less for it, and each rule that allows it less whatever its checks reach. Of one that lacks something
                // else the report says that already (decision 0097).
                let asked = levels_asked.get(gate).copied().unwrap_or(0);
                criterion.below = shows < asked;
                if criterion.passing() && criterion.below {
                    let weaker = reaches.iter().filter(|(_, reached)| !live_schedule && **reached < asked);
                    let sampled = !live_schedule && checked_by.iter().any(|o| needs_sample(c, o.str()));
                    let rules = [
                        ("exception", "asserted", changed.is_some()),
                        ("match-check", "asserted", match_below),
                        ("observation", "asserted", live_schedule),
                        ("varying", "sampled", sampled),
                        ("no-code-checked", "none", no_code && !declared),
                    ];
                    let capped_by = rules.iter()
                        .filter(|(_, allowed, holds)| *holds && assurance::rank(allowed) < Some(asked))
                        .map(|(word, ..)| json::string(word));
                    below_minimum.push((cn.clone(), json::object(vec![
                        ("level", json::string(assurance::SCALE[shows])),
                        ("asked", json::string(assurance::SCALE[asked])),
                        ("checks", json::object(weaker
                            .map(|(name, reached)| (*name, json::string(assurance::SCALE[*reached])))
                            .collect())),
                        ("capped_by", Value::Array(capped_by.collect())),
                    ])));
                }
                criteria.push(criterion);
                if !samples.is_empty() {
                    varying_samples.push((cn.clone(), Value::Object(samples.into_iter()
                        .map(|(name, sample)| (name.to_owned(), sample.details))
                        .collect())));
                }
            }
            levels.extend(
                effects
                    .applied
                    .values()
                    .map(|grade| ("grant-amendment", *grade)),
            );
            levels.extend(observation_levels);
            let shown: Vec<_> = shown
                .iter()
                .zip(&criteria)
                .map(|((name, level), c)| (*name, c, *level))
                .collect();
            let (shown_level, shown_criterion) = headline(&shown);
            let gates = |gate: &str| criteria.iter().filter(|c| c.gate == gate).count();
            // Its observation alone closes a deferred criterion, whatever level that gives it.
            let deferred_open = criteria
                .iter()
                .filter(|c| c.gate == "deferred" && !c.passing())
                .count();
            let met = criteria.iter().filter(|c| c.met()).count();
            let subtotal = Subtree {
                hard: gates("hard"),
                soft: gates("soft"),
                deferred: gates("deferred"),
                deferred_open,
                overdue,
                met,
                uncovered: criteria.iter().any(|c| c.checks.is_empty()),
                unguarded: false,
                open: !confirmed || criteria.iter().any(|c| c.gate == "hard" && !c.met()),
                failed,
                complete: false,
            };
            totals.insert(name.as_str(), subtotal);
            details.push((
                name,
                confirmed,
                vec![
                    ("baseline", json::string(&base)),
                    ("criterion_levels", json::object(shown.iter().map(|(id, _, level)| {
                        (*id, json::string(assurance::SCALE[*level]))
                    }).collect())),
                    ("check_levels", Value::Object(check_levels)),
                    (
                        "shown",
                        json::object(vec![
                            ("level", json::string(assurance::SCALE[shown_level])),
                            (
                                "weakest_criterion",
                                shown_criterion.map_or(Value::Null, json::string),
                            ),
                        ]),
                    ),
                    ("exceptions", exceptions(&ledger, name, i, policy, &effects)),
                    ("separation", separation(&levels)),
                ].into_iter().chain((!effects.criteria.is_empty()).then_some((
                    "amended_criteria", Value::Object(effects.criteria.into_iter().map(|(name, criterion)| (name.to_owned(), criterion)).collect()),
                ))).chain((!schedules.is_empty()).then_some(
                    ("deferred_schedule", Value::Object(schedules)),
                )).chain((!varying_samples.is_empty()).then_some(
                    ("varying_samples", Value::Object(varying_samples)),
                )).chain((!no_code_checked.is_empty()).then_some(
                    ("no_code_checked", Value::Object(no_code_checked)),
                )).chain((!below_minimum.is_empty()).then_some(
                    ("below_minimum", Value::Object(below_minimum)),
                )).collect::<Vec<_>>(),
            ));
        }
        // Only a root uses the policy's full floor. Any subtree with no hard
        // gate blocks its ancestors, even when the root total meets the floor.
        for name in &tree_order {
            let mut subtotal = totals.remove(name).unwrap();
            subtotal.complete = true;
            subtotal.unguarded |= subtotal.hard == 0;
            if let Some(parent) = parents.get(name) {
                totals.get_mut(parent).unwrap().include(&subtotal);
            }
            totals.insert(name, subtotal);
        }
        let mut reports = BTreeMap::new();
        let mut intents_out = Vec::new();
        for (name, confirmed, mut fields) in details {
            let subtotal = &totals[name.as_str()];
            let minimum = if parents.contains_key(name.as_str()) {
                1
            } else {
                min
            };
            let status = subtotal.status(confirmed, minimum);
            reports.insert(name.as_str(), (status, subtotal.failed));
            fields.extend([
                ("status", json::string(status)),
                (
                    "gates",
                    json::object(vec![
                        ("hard", count(subtotal.hard)),
                        ("soft", count(subtotal.soft)),
                        ("deferred", count(subtotal.deferred)),
                        ("deferred_open", count(subtotal.deferred_open)),
                    ]),
                ),
                (
                    "score",
                    json::object(vec![
                        ("met", count(subtotal.met)),
                        (
                            "of",
                            count(subtotal.hard + subtotal.soft + subtotal.deferred),
                        ),
                    ]),
                ),
            ]);
            intents_out.push((name.clone(), json::object(fields)));
        }
        let required: Vec<_> = list(policy.opt("required"))
            .iter()
            .map(|r| match r {
                Value::String(name) => reports.get(name.as_str()).copied(),
                _ => None,
            })
            .collect();
        let mut project_fields = vec![("status", json::string(project(&required)))];
        if scheduled_known {
            project_fields.push(("deferred_unresolved", Value::Bool(deferred_unresolved)));
        }
        if varying_known {
            project_fields.push(("varying_unresolved", Value::Bool(varying_unresolved)));
        }
        if amendment_total > 0 {
            project_fields.push(("amendments_pending", count(pending)));
        }
        out.push(json::object(vec![
            ("obligations", Value::Object(obligations_out)),
            ("intents", Value::Object(intents_out)),
            ("project", json::object(project_fields)),
            ("rejected", count(rejected)),
        ]));
    }
    Ok(out)
}
#[cfg(test)]
mod tests {
    use super::*;
    fn value(s: &str) -> Value {
        json::parse(s.as_bytes()).unwrap()
    }
    // No check in these tests is a planted defect.
    fn baseline(i: &Value) -> String {
        super::baseline(i, &value("{}"))
    }
    #[test]
    fn baseline_sorts_sets() {
        let a = value(
            r#"{"owner":"o","children":["z","a"],"criteria":{"c":{"gate":"hard","checked_by":["b","a"]}}}"#,
        );
        let b = value(
            r#"{"owner":"o","children":["a","z"],"criteria":{"c":{"gate":"hard","checked_by":["a","b"]}}}"#,
        );
        assert_eq!(baseline(&a), baseline(&b));
        let soft = value(
            r#"{"owner":"o","children":["a","z"],"criteria":{"c":{"gate":"soft","checked_by":["a","b"]}}}"#,
        );
        assert_ne!(baseline(&a), baseline(&soft));
        // Rewording a criterion changes it; no words is the empty string.
        let worded = |words: &str| {
            value(&format!(
                r#"{{"owner":"o","children":["a","z"],"criteria":{{"c":{{{words}"gate":"hard","checked_by":["a","b"]}}}}}}"#
            ))
        };
        assert_eq!(baseline(&a), baseline(&worded(r#""words":"","#)));
        assert_ne!(baseline(&a), baseline(&worded(r#""words":"it works","#)));
        assert_eq!(
            baseline(&value(
                r#"{"owner":"o","children":[],"criteria":{"c":{"gate":"hard","checked_by":[]}}}"#
            )),
            canonical::identity(&value(
                r#"{"owner":"o","words":"","children":[],"criteria":{"c":{"words":"","gate":"hard","checked_by":[]}}}"#
            ))
        );
        let reworded = value(
            r#"{"owner":"o","words":"do it","children":["a","z"],"criteria":{"c":{"gate":"hard","checked_by":["a","b"]}}}"#,
        );
        assert_ne!(baseline(&a), baseline(&reworded));
        assert_eq!(
            baseline(&value(r#"{"owner":"o","children":[],"criteria":{}}"#)),
            canonical::identity(&value(
                r#"{"owner":"o","words":"","children":[],"criteria":{}}"#
            ))
        );
        // The worker is not part of what the owner confirms.
        let with_worker = value(
            r#"{"owner":"o","worker":"w","children":["a","z"],"criteria":{"c":{"gate":"hard","checked_by":["a","b"]}}}"#,
        );
        assert_eq!(baseline(&a), baseline(&with_worker));
    }
    #[test]
    fn records_that_count() {
        let pre = value(r#"{"inputs":{"targets":["a"]}}"#);
        let key = canonical::core_key(&pre).unwrap();
        let own = value(r#"{"writer":"me","platform":"p"}"#);
        let policy = value(r#"{"trusted_writers":["friend"]}"#);
        let record = |writer: &str, platform: &str, core_key: &str| {
            json::object(vec![
                ("obligation", json::string("o")),
                ("preimage", pre.clone()),
                ("core_key", json::string(core_key)),
                ("platform", json::string(platform)),
                ("writer", json::string(writer)),
            ])
        };
        let good = record("me", "p", &key);
        assert_eq!(stated_key(&good).as_deref(), Some(key.as_str()));
        assert!(counts(&good, "o", Some(&key), &own, &policy));
        assert!(counts(
            &record("friend", "p", &key),
            "o",
            Some(&key),
            &own,
            &policy
        ));
        assert!(!counts(
            &record("stranger", "p", &key),
            "o",
            Some(&key),
            &own,
            &policy
        ));
        assert!(!counts(
            &record("me", "q", &key),
            "o",
            Some(&key),
            &own,
            &policy
        ));
        assert!(!counts(&good, "other", Some(&key), &own, &policy));
        assert!(!counts(&good, "o", Some("sha256:00"), &own, &policy));
        assert!(!counts(&good, "o", None, &own, &policy));
        // A record that states another key than its preimage's is rejected, whatever the key.
        let wrong = record("me", "p", "sha256:00");
        assert_eq!(stated_key(&wrong), None);
        assert!(!counts(&wrong, "o", Some("sha256:00"), &own, &policy));
        // A preimage that cannot be keyed has no key to state.
        let unkeyable = json::object(vec![
            ("preimage", value(r#"{"inputs":{"targets":["b","a"]}}"#)),
            (
                "core_key",
                json::string(&canonical::identity(&value(
                    r#"{"inputs":{"targets":["b","a"]}}"#,
                ))),
            ),
        ]);
        assert_eq!(stated_key(&unkeyable), None);
        assert_eq!(stated_key(&value("{}")), None);
        assert!(!counts(&value("{}"), "o", Some(&key), &own, &policy));
        // What is not a record.
        let whole = |verdict: &str| {
            let mut r = good.clone();
            if let Value::Object(f) = &mut r {
                f.push(("verdict".into(), json::string(verdict)));
            }
            r
        };
        assert!(is_record(&whole("passed")) && is_record(&whole("failed")));
        assert!(!is_record(&whole("error")) && !is_record(&good));
        for field in ["obligation", "platform", "writer", "core_key", "preimage"] {
            let mut r = whole("passed");
            if let Value::Object(f) = &mut r {
                f.retain(|(k, _)| k != field);
            }
            assert!(!is_record(&r), "{field}");
        }
        assert!(!is_record(&json::string("text")) && !is_record(&Value::Null));
        // A field of the wrong type counts as lacking.
        for (field, wrong) in [("preimage", "[]"), ("preimage", "null"), ("writer", "7")] {
            let mut r = whole("passed");
            if let Value::Object(f) = &mut r {
                f.retain(|(k, _)| k != field);
                f.push((field.into(), value(wrong)));
            }
            assert!(!is_record(&r), "{field} {wrong}");
        }
        // A pass that states how far it looked must say that it finished; a failure stands whatever it says.
        let looked = |verdict: &str, reach: &str| {
            let mut r = whole(verdict);
            if let Value::Object(f) = &mut r {
                f.push(("reach".into(), value(reach)));
            }
            is_record(&r)
        };
        assert!(looked("passed", r#"{"finished":true,"stated":{}}"#));
        for reach in [r#"{"finished":false,"stated":{}}"#, r#"{"finished":1}"#, "{}", "null"] {
            assert!(!looked("passed", reach) && looked("failed", reach), "{reach}");
        }
    }
    #[test]
    fn reasons_and_reach() {
        assert!(is_reason("no-build-2") && is_reason("a"));
        for bad in ["", "No", "2nd", "-a", "a b", "a_b", "\u{e9}"] {
            assert!(!is_reason(bad), "{bad}");
        }
        for good in [r#"{"finished":true,"stated":{}}"#, r#"{"stated":{"depth":40,"states":"all"},"finished":false}"#] {
            assert!(is_reach(&value(good)), "{good}");
        }
        for bad in [
            "{}",
            "null",
            "[]",
            r#"{"finished":true}"#,
            r#"{"finished":"yes","stated":{}}"#,
            r#"{"finished":true,"stated":[]}"#,
            r#"{"finished":true,"stated":{"a":true}}"#,
            r#"{"finished":true,"stated":{"a":null}}"#,
            r#"{"finished":true,"stated":{},"more":1}"#,
        ] {
            assert!(!is_reach(&value(bad)), "{bad}");
        }
    }
    fn act(kind: &str, result: &str, target: &str, actor: &str, worker: &str) -> (String, Value) {
        (
            "act".into(),
            value(&format!(
                r#"{{"kind":"{kind}","result":"{result}","target":"{target}","lineage":{{"intent":"i"}},
                    "actor":{{"id":"{actor}","session":"s2"}},"worker":{{"id":"{worker}","session":"s1"}}}}"#
            )),
        )
    }
    #[test]
    fn acts_for_an_intent() {
        let intent = value(
            r#"{"owner":"o","worker":"w","children":[],"criteria":{"c":{"gate":"hard","checked_by":["ob"]}}}"#,
        );
        let policy = value(r#"{"attestors":{},"makes":[]}"#);
        let base = baseline(&intent);
        let good = act("confirm-baseline", "agreed", &base, "o", "w");
        assert_eq!(level(&good.1, &policy, &intent), 1);
        let ledger = vec![
            good,
            act("confirm-baseline", "refused", &base, "o", "w"),
            act("confirm-baseline", "agreed", "sha256:00", "o", "w"),
            act("confirm-baseline", "agreed", &base, "someone", "w"),
            act("match-check", "agreed", &base, "o", "w"),
            ("evidence".into(), value("{}")),
            ("act".into(), value("{}")),
            // About another worker: it would confirm, at `self`.
            act("confirm-baseline", "agreed", &base, "o", "x"),
        ];
        assert_eq!(confirmations(&ledger, "i", &intent, &base, &policy), [1, 0]);
        assert!(confirmations(&ledger, "j", &intent, &base, &policy).is_empty());
        assert!(confirmations(&ledger, "i", &intent, "sha256:11", &policy).is_empty());
        let (ob, checks) = (json::string("ob"), value(r#"{"ob":{"preimage":{"kind":"check"}}}"#));
        assert_eq!(match_check(&ledger, "i", "c", &ob, &checks, &intent, &policy), 0);
        let target = canonical::identity(&value(
            r#"{"intent":"i","criterion":"c","obligation":"ob"}"#,
        ));
        let ledger = vec![
            act("match-check", "agreed", &target, "o", "x"),
            act("match-check", "agreed", &target, "checker", "w"),
            act("match-check", "refused", &target, "checker", "w"),
        ];
        assert_eq!(match_check(&ledger, "i", "c", &ob, &checks, &intent, &policy), 1);
        assert_eq!(match_check(&ledger, "i", "d", &ob, &checks, &intent, &policy), 0);
        assert_eq!(match_check(&ledger[..1], "i", "c", &ob, &checks, &intent, &policy), 0);
    }
    #[test]
    fn levels_shown() {
        assert_eq!(stated_level(&value(r#"{"level":"bounded"}"#)), 4);
        assert_eq!(stated_level(&value(r#"{"level":"none"}"#)), 0);
        assert_eq!(stated_level(&value(r#"{"level":"made-up"}"#)), 1);
        assert_eq!(stated_level(&value(r#"{"level":5}"#)), 1);
        assert_eq!(stated_level(&value("{}")), 1);
        assert_eq!(obligation_level("passed", [2, 4, 1].into_iter()), 4);
        assert_eq!(obligation_level("passed", [].into_iter()), 0);
        for other in ["failed", "conflict", "unknown"] {
            assert_eq!(obligation_level(other, [5].into_iter()), 0);
        }
        assert_eq!(criterion_level([3, 2, 5].into_iter()), 2);
        assert_eq!(criterion_level([].into_iter()), 0);
        let c = |gate: &str| Criterion {
            gate: gate.into(),
            checks: Vec::new(),
            below: false,
        };
        let (hard, soft) = (c("hard"), c("soft"));
        assert_eq!(
            headline(&[("b", &hard, 3), ("a", &hard, 4)]),
            (3, Some("b"))
        );
        assert_eq!(
            headline(&[("b", &hard, 3), ("a", &soft, 3)]),
            (3, Some("a"))
        );
        assert_eq!(
            headline(&[("b", &hard, 5), ("a", &soft, 1)]),
            (1, Some("a"))
        );
        assert_eq!(headline(&[]), (0, None));
    }
    #[test]
    fn strengths_shown() {
        let of = |texts: &[&str]| {
            let records: Vec<Value> = texts.iter().map(|text| value(text)).collect();
            json::encode(&strengths(&records.iter().collect::<Vec<_>>()))
        };
        let (weak, strong) = (r#"{"strength":{"class":"b","rank":"sampled"}}"#, r#"{"strength":{"class":"z","rank":"bounded","note":"n"}}"#);
        assert_eq!(of(&[]), "[]");
        assert_eq!(
            of(&[weak, strong, weak, r#"{"strength":{"class":"a","rank":"sampled"}}"#]),
            r#"[{"class":"z","rank":"bounded"},{"class":"a","rank":"sampled"},{"class":"b","rank":"sampled"}]"#
        );
        for silent in ["{}", r#"{"strength":"bounded"}"#, r#"{"strength":{"class":"a"}}"#, r#"{"strength":{"rank":"bounded"}}"#,
                       r#"{"strength":{"class":7,"rank":"bounded"}}"#, r#"{"strength":{"class":"a","rank":"proven"}}"#] {
            assert_eq!(of(&[silent]), "[]", "{silent}");
        }
        assert_eq!(of(&[r#"{"strength":{"class":"","rank":"documented"}}"#]), r#"[{"class":"","rank":"documented"}]"#);
    }
    #[test]
    fn floors() {
        let policy = value(r#"{"floors":{"confirm-baseline":"apart"}}"#);
        assert_eq!(floor(&policy, "confirm-baseline"), 2);
        assert_eq!(floor(&policy, "grant-amendment"), 1);
        // A kind policy leaves out has its own default, with or without `floors` (decision 0077).
        for policy in [value("{}"), value(r#"{"floors":{}}"#)] {
            let read = |kind| floor(&policy, kind);
            assert_eq!(read("confirm-baseline"), 1);
            assert_eq!(read("close-deferred"), 1);
            assert_eq!(read("grant-amendment"), 1);
            assert_eq!(read("change-policy"), 1);
            assert_eq!(read("match-check"), 0);
        }
        // A floor that policy states is read as it stands.
        let stated = value(r#"{"floors":{"grant-amendment":"apart","change-policy":"self"}}"#);
        assert_eq!([floor(&stated, "grant-amendment"), floor(&stated, "change-policy")], [2, 0]);
    }
    #[test]
    fn exceptions_counted_and_not() {
        let intent = value(r#"{"owner":"o","worker":"w","children":[],"criteria":{}}"#);
        let policy = |floor: &str| {
            value(&format!(
                r#"{{"floors":{{"grant-amendment":"{floor}"}},"attestors":{{}},"makes":[]}}"#
            ))
        };
        let ledger = vec![
            act("grant-amendment", "agreed", "t", "o", "w"),
            act("grant-amendment", "refused", "t", "o", "w"),
            act("grant-amendment", "agreed", "t", "w", "w"),
            act("grant-amendment", "agreed", "t", "someone", "w"),
            act("grant-amendment", "agreed", "t", "o", "x"),
            act("confirm-baseline", "agreed", "t", "o", "w"),
            ("evidence".into(), value("{}")),
        ];
        let counts = |records: &Ledger, name, floor| {
            let report = exceptions(
                records,
                name,
                &intent,
                &policy(floor),
                &AmendmentEffects::default(),
            );
            (
                report.get("counted").number(),
                report.get("below_floor").number(),
            )
        };
        assert_eq!(counts(&ledger, "i", "helper"), (1, 3));
        assert_eq!(counts(&ledger, "i", "self"), (2, 2));
        assert_eq!(counts(&ledger, "i", "apart"), (0, 4));
        assert_eq!(counts(&ledger, "j", "self"), (0, 0));
        assert_eq!(counts(&ledger[1..2], "i", "self"), (0, 0));
    }
    #[test]
    fn separation_report() {
        let text = |levels: &[(&str, usize)]| json::encode(&separation(levels));
        assert_eq!(
            text(&[("confirm-baseline", 1), ("match-check", 1)]),
            r#"{"act":"confirm-baseline","apart_or_better":0,"independence_verified":false,"of":2,"weakest":"helper"}"#
        );
        assert_eq!(
            text(&[
                ("confirm-baseline", 3),
                ("match-check", 2),
                ("match-check", 0)
            ]),
            r#"{"act":"match-check","apart_or_better":2,"independence_verified":false,"of":3,"weakest":"self"}"#
        );
    }
    #[test]
    fn project_status() {
        assert_eq!(project(&[]), "nothing-required");
        assert_eq!(
            project(&[Some(("delivered", false)), Some(("fulfilled", false))]),
            "passed"
        );
        assert_eq!(
            project(&[Some(("delivered", false)), Some(("open", false))]),
            "unknown"
        );
        assert_eq!(
            project(&[Some(("open", true)), Some(("fulfilled", false))]),
            "failed"
        );
        // A required intent the project does not have is not delivered.
        assert_eq!(project(&[Some(("fulfilled", false)), None]), "unknown");
    }
    #[test]
    fn failures_behind_a_gate() {
        let fails = |gate: &str, verdicts: &[&str]| fails_project(gate, verdicts.iter().copied());
        assert!(fails("hard", &["failed"]));
        assert!(fails("hard", &["passed", "conflict"]));
        assert!(fails("deferred", &["failed"]));
        assert!(fails("deferred", &["unknown", "conflict"]));
        assert!(!fails("hard", &["unknown", "passed"]));
        assert!(!fails("deferred", &["unknown"]));
        assert!(!fails("soft", &["failed", "conflict"]));
        assert!(!fails("hard", &[]));
    }
    /// A ledger of `entries` evidence records spread over twenty obligations, then the
    /// closing step that names nothing, as a project's status gives the rules.
    fn long_ledger(entries: usize) -> Value {
        let obligations = (0..20)
            .map(|n| format!(r#""o{n:02}":{{"preimage":{{"inputs":{{"targets":["a","b","c"]}}}}}}"#))
            .collect::<Vec<_>>()
            .join(",");
        let mut steps = (0..entries)
            .map(|n| {
                format!(
                    r#"{{"do":{{"append":{{"kind":"evidence","body":{{"obligation":"o{:02}","platform":"p","writer":"k","core_key":"sha256:00","preimage":{{"inputs":{{"targets":["a","b","c","d{n}"]}}}},"verdict":"passed"}}}}}}}}"#,
                    n % 20
                )
            })
            .collect::<Vec<_>>();
        steps.push(r#"{"do":{}}"#.to_owned());
        value(&format!(
            r#"{{"self":{{"writer":"k","platform":"p"}},
                "policy":{{"min_hard_gates":1,"required":["i"],"trusted_writers":[],"floors":{{"confirm-baseline":"helper"}},"attestors":{{}},"makes":[]}},
                "obligations":{{{obligations}}},
                "intents":{{"i":{{"owner":"o","worker":"w","children":[],"criteria":{{"c":{{"gate":"hard","checked_by":["o00"]}}}}}}}},
                "steps":[{}]}}"#,
            steps.join(",")
        ))
    }
    #[test]
    fn the_last_report_is_the_report_after_every_step() {
        for entries in [0, 1, 7, 40] {
            let v = long_ledger(entries);
            let every = run(&v).unwrap();
            assert_eq!(
                last(&v).unwrap().map(|r| json::encode(&r)),
                every.last().map(json::encode),
                "{entries} entries"
            );
        }
        let mut none = long_ledger(0);
        if let Value::Object(fields) = &mut none {
            for (name, field) in fields.iter_mut() {
                if name == "steps" {
                    *field = Value::Array(vec![]);
                }
            }
        }
        assert!(run(&none).unwrap().is_empty() && last(&none).unwrap().is_none());
    }
    #[test]
    fn the_last_report_is_run_at_every_step_of_every_status_case() {
        // The kit's status cases hold every kind of step: gates set, obligations changed,
        // acts, deliveries, samples, amendments and clocks. For each prefix of each case,
        // the report built after its last step alone must be the report run gives there.
        let folder = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../conformance/kernel/status");
        let mut cases = 0;
        let mut steps_checked = 0;
        for entry in std::fs::read_dir(&folder).unwrap() {
            let path = entry.unwrap().path();
            if path.extension().and_then(|e| e.to_str()) != Some("json") {
                continue;
            }
            let case = json::parse(&std::fs::read(&path).unwrap()).unwrap();
            let every = run(&case).unwrap();
            let steps = case.get("steps").array().to_vec();
            assert_eq!(every.len(), steps.len(), "{}", path.display());
            for (k, report) in every.iter().enumerate() {
                let mut prefix = case.clone();
                if let Value::Object(fields) = &mut prefix {
                    for (name, field) in fields.iter_mut() {
                        if name == "steps" {
                            *field = Value::Array(steps[..=k].to_vec());
                        }
                    }
                }
                assert_eq!(
                    last(&prefix).unwrap().map(|r| json::encode(&r)),
                    Some(json::encode(report)),
                    "{} after step {k}",
                    path.display()
                );
                steps_checked += 1;
            }
            cases += 1;
        }
        assert!(cases >= 80 && steps_checked >= 400, "{cases} cases, {steps_checked} steps");
    }
    #[test]
    fn the_last_report_grows_with_the_ledger_not_its_square() {
        // Issue: a project's status read its one report from a report built after every
        // step, so 1,848 records took 100 s. The large ledger is eight times the small;
        // eight reads of the small one must take as long as one read of the large.
        let small_ledger = long_ledger(100);
        let large_ledger = long_ledger(800);
        let read = |v: &Value| {
            let start = std::time::Instant::now();
            assert!(last(v).unwrap().is_some());
            start.elapsed()
        };
        let mut pair = (std::time::Duration::ZERO, std::time::Duration::MAX);
        let mut outside = 0;
        while outside < 2 {
            let start = std::time::Instant::now();
            for _ in 0..8 {
                read(&small_ledger);
            }
            let small = start.elapsed();
            let large = read(&large_ledger);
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
            "eight reads of 100 records took {small:?}, 800 took {large:?}, bound {bound:?}"
        );
    }
    #[test]
    fn steps_with_nothing_to_act_on() {
        let scenario = value(
            r#"{"self":{"writer":"k","platform":"p"},
                "policy":{"min_hard_gates":1,"required":["i","missing"],"trusted_writers":[],"floors":{"confirm-baseline":"helper"},"attestors":{},"makes":[]},
                "obligations":{"ob":{"preimage":{"inputs":{}}}},
                "intents":{"i":{"owner":"o","worker":"w","children":[],"criteria":{"c":{"gate":"deferred","checked_by":[]},"d":{"gate":"hard","checked_by":["nowhere"]}}}},
                "steps":[{"do":{"change":{"obligation":"gone","preimage":{}}}},
                         {"do":{"set_gate":{"intent":"gone","criterion":"c","to":"hard"}}},
                         {"do":{"set_gate":{"intent":"i","criterion":"gone","to":"hard"}}},
                         {"do":{"append":{"kind":"other","body":{}}}},
                         {"do":{"set_gate":{"intent":"i","criterion":"c","to":"made-up"}}},
                         {"do":{"append":{"kind":"evidence","body":{"verdict":"made-up"}}}},
                         {"do":{"append":{"kind":7,"body":{}}}},
                         {"do":{"change":{"obligation":7,"preimage":{}}}},
                         {"do":{"append":{"kind":"evidence","body":{"verdict":"passed"}}}},
                         {"do":{"append":{"kind":"evidence","body":"text"}}},
                         {"do":{"append":{"kind":"act","body":7}}},
                         {"do":{"append":{"kind":"evidence","body":{"obligation":"ob","platform":"p","writer":"k","core_key":"sha256:00","preimage":{"inputs":{}},"verdict":"passed"}}}}]}"#,
        );
        let results = run(&scenario).unwrap();
        assert_eq!(results.len(), 12);
        for r in &results[1..11] {
            assert_eq!(json::encode(r), json::encode(&results[0]));
        }
        let results = &results[7..];
        let last = json::encode(&results[4]);
        assert_eq!(
            json::encode(&results[0]).replace(r#""rejected":0"#, ""),
            last.replace(r#""rejected":1"#, "")
        );
        let i = results[4].get("intents").get("i");
        assert_eq!(
            json::encode(i.get("gates")),
            r#"{"deferred":1,"deferred_open":1,"hard":1,"soft":0}"#
        );
        assert_eq!(json::encode(i.get("score")), r#"{"met":0,"of":2}"#);
        let intent = scenario.get("intents").get("i");
        assert_eq!(i.get("baseline").str(), baseline(intent));
        assert_eq!(results[4].get("project").get("status").str(), "unknown");
    }
}
