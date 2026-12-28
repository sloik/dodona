//! The status of a whole project (conformance/README.md, "How a project's
//! status is judged"; decision 0034).
//!
//!     dodona-kernel status < INPUT.json
//!
//! The command reads the project file, asks the providers the site names for
//! the obligations and the intents, reads the ledgers and the policy it is
//! given, and builds the status scenario J it judges. Its report is the last
//! result `status::run` gives for J: the same code as the `scenario` command,
//! so the report cannot say anything J does not. It runs nothing.
//!
//! The steps are numbered as in the contract. The first rule broken gives the
//! reason, and nothing after it is done: no provider is started before the
//! project file and every claimed file have been read. Every answer, a refusal
//! included, is one JSON object and the exit status is 0.
use crate::canonical;
use crate::fields;
use crate::host;
use crate::json::{self, key_order, sorted_once, Value};
use crate::ledger;
use crate::proc::{self, Ending, Tree};
use crate::session::{hello, manifest_ok};
use crate::status;
use crate::varying;
use crate::versions;
use crate::wire::{self, Log, Peer};
use std::cmp::Ordering;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

/// What this command serves.
const SERVED: [&str; 3] = ["definition.index", "obligation.enumerate", "intent.index"];
/// Any number of bindings may check a file. All else that is served reads it for one binding (decision 0101).
const SHARED: &str = "obligation.enumerate";
/// The separation levels a floor may name.
const LEVELS: [&str; 6] = [
    "self",
    "helper",
    "apart",
    "tested",
    "cross-make",
    "credentialed",
];
/// The kinds of act a floor may be given for.
const FLOOR_KINDS: [&str; 5] = [
    "confirm-baseline",
    "match-check",
    "grant-amendment",
    "close-deferred",
    "change-policy",
];
/// The longest deadline the input may give: a day.
const MAX_DEADLINE_MS: i64 = 86_400_000;
/// How much of a provider's standard error is kept.
const MAX_LOG: usize = 65536;

/// Why the project gets no report: the reason the contract names, and words for a person.
#[derive(Debug)]
struct Stop {
    reason: &'static str,
    detail: String,
}
type Step<T> = Result<T, Stop>;
fn stop<T>(reason: &'static str, detail: impl Into<String>) -> Step<T> {
    Err(Stop {
        reason,
        detail: detail.into(),
    })
}

/// The answer to one input: a report, or a refusal. Never anything else.
pub fn answer(input: &[u8]) -> Value {
    match run(input) {
        Ok(v) => v,
        Err(s) => json::object(vec![
            ("refused", json::string(s.reason)),
            ("detail", json::string(&s.detail)),
        ]),
    }
}

/// The answer of the run command (conformance/README.md, "How a project's run
/// is judged"): the status command's report after the project's unrecorded
/// checks were run and their verdicts recorded, with `counts`; or a refusal,
/// in the status command's form. Never anything else.
pub fn run_answer(input: &[u8]) -> Value {
    match run_input::run_native(input) {
        Ok(v) => v,
        Err(s) => json::object(vec![
            ("refused", json::string(s.reason)),
            ("detail", json::string(&s.detail)),
        ]),
    }
}

// Small readers of JSON that never panic.

/// A list of strings, or None.
fn strings(v: Option<&Value>) -> Option<Vec<String>> {
    match v {
        Some(Value::Array(a)) => a
            .iter()
            .map(|x| match x {
                Value::String(s) => Some(s.clone()),
                _ => None,
            })
            .collect(),
        _ => None,
    }
}
fn is_object(v: Option<&Value>) -> bool {
    matches!(v, Some(Value::Object(_)))
}
fn list(v: Option<&Value>) -> Option<&[Value]> {
    match v {
        Some(Value::Array(a)) => Some(a),
        _ => None,
    }
}
/// A string that is there and not empty.
fn named(v: &Value, field: &str) -> bool {
    v.text(field).is_some_and(|s| !s.is_empty())
}
fn order(a: &str, b: &str) -> Ordering {
    key_order(a, b)
}
/// Sorted as the canonical encoding sorts keys, each member once.
fn sort_set(mut items: Vec<String>) -> Vec<String> {
    items.sort_by(|a, b| order(a, b));
    items.dedup();
    items
}
/// An object with these fields of another one.
fn fields_of(v: &Value, fields: &[&str]) -> Value {
    json::object(fields.iter().map(|k| (*k, v.get(k).clone())).collect())
}
/// JSON values as a set: each distinct value, told apart by its canonical text, once,
/// sorted by that text as the canonical encoding sorts keys.
fn canonical_set(values: &[Value]) -> Value {
    let mut members: Vec<(String, Value)> = values
        .iter()
        .map(|v| (json::encode(v), v.clone()))
        .collect();
    members.sort_by(|a, b| order(&a.0, &b.0));
    members.dedup_by(|a, b| a.0 == b.0);
    Value::Array(members.into_iter().map(|(_, v)| v).collect())
}
fn texts(items: &[String]) -> Value {
    Value::Array(items.iter().map(|s| json::string(s)).collect())
}
/// An object with its members in the order the canonical encoding writes them.
fn sorted_object(mut members: Vec<(String, Value)>) -> Value {
    members.sort_by(|a, b| order(&a.0, &b.0));
    Value::Object(members)
}

/// Relative: not empty, not starting with `/`, no `\`, no `:` and no NUL, and no
/// segment that is empty, `.` or `..`.
fn relative(p: &str) -> bool {
    !p.is_empty()
        && !p.starts_with('/')
        && !p.contains('\\')
        && !p.contains(':')
        && !p.contains('\0')
        && p.split('/').all(|s| !matches!(s, "" | "." | ".."))
}

/// Whether some step of `rel` under `root` is a link (a junction counts as one).
/// A step that cannot be looked at is left to whatever reads the path.
fn link_on_the_way(root: &Path, rel: &str) -> bool {
    let mut here = root.to_path_buf();
    rel.split('/').any(|part| {
        here.push(part);
        fs::symlink_metadata(&here).is_ok_and(|m| m.file_type().is_symlink())
    })
}

/// A regular file under `root`, reached without a link at any step.
fn plain_file(root: &Path, rel: &str) -> bool {
    !link_on_the_way(root, rel)
        && fs::symlink_metadata(root.join(rel)).is_ok_and(|m| m.file_type().is_file())
}

fn file_identity(bytes: &[u8]) -> String {
    format!("sha256:{}", canonical::sha256(bytes))
}

// Step 1. The input.

struct Provider {
    command: Vec<String>,
    /// CODE: a digest of the provider's own files, keyed by their paths.
    code: String,
}
struct Input {
    root: PathBuf,
    project: String,
    policy_source: String,
    policy_comparison: Option<Value>,
    /// The reference policy, where the request holds it: it alone says which act approves a change (decision 0074).
    reference_policy: Option<Value>,
    /// The line the site read the reference policy from (decision 0055 rule 1), as the request names it.
    reference_line: Option<String>,
    /// The line the policy names as its reference: its `reference`, or `main` when it leaves it out.
    policy_reference: String,
    ledgers: Vec<String>,
    owner_ledger: String,
    as_of: Option<i64>,
    platform: String,
    /// The site's platform object exactly as given: a check is started on it.
    /// Read by the run command only, which is not served yet.
    #[allow(dead_code)]
    platform_given: Value,
    writer: String,
    runner: String,
    /// The site's tools as `{"name", "version", "digest"}`, the form a check is
    /// started with.
    tools: Value,
    providers: Vec<(String, Provider)>,
    deadline_ms: u64,
    /// Where every session notes what it sends a provider and reads from one:
    /// set by the run command when it keeps a transcript, never by `status`.
    recorder: Option<Recorder>,
    required: Vec<String>,
    min_hard_gates: i64,
    varying_policy: Option<Value>,
    max_deferred_days: Option<i64>,
    deferred_observation_source: Option<Value>,
    non_vacuity: Option<Value>,
    min_isolation: Option<Value>,
    min_shown: Option<Value>,
    floors: Value,
    not_applied: Vec<String>,
}
impl Input {
    fn provider(&self, name: &str) -> Option<&Provider> {
        self.providers
            .iter()
            .find(|(n, _)| n == name)
            .map(|(_, p)| p)
    }
}

/// One JSON object alone on standard input, read as a check reads a message.
fn framed(input: &[u8]) -> Option<Value> {
    let body = input.strip_suffix(b"\n").unwrap_or(input);
    if !(body.starts_with(b"{") && body.ends_with(b"}")) {
        return None;
    }
    let v = wire::strict(std::str::from_utf8(body).ok()?).ok()?;
    matches!(v, Value::Object(_)).then_some(v)
}

fn is_policy_identity(value: &Value) -> bool {
    matches!(value, Value::String(id) if id.strip_prefix("sha256:").is_some_and(|hex| {
        hex.len() == 64 && hex.bytes().all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    }))
}

/// The policy as the site hands it over, or why it cannot be read.
fn policy_problem(p: &Value) -> Option<&'static str> {
    let fields = match p {
        Value::Object(o) => o,
        _ => return Some("the policy is not an object"),
    };
    let expected = ["required", "min_hard_gates", "floors", "not_applied"];
    let sampling = p.opt("varying");
    let maximum = p.opt("max_deferred_days");
    let observing = p.opt("deferred_observation_source");
    let approving = p.opt("change_policy_source");
    let authored = p.opt("authored_identity");
    let non_vacuity = p.opt("non_vacuity");
    let isolation = p.opt("min_isolation");
    let shown = p.opt("min_shown");
    let reference = p.opt("reference");
    let optional = [sampling, maximum, observing, approving, authored, non_vacuity, isolation, shown, reference].into_iter().flatten().count();
    if fields.len() != expected.len() + optional || !expected.iter().all(|k| p.opt(k).is_some()) {
        return Some(
            "the policy must hold exactly required, min_hard_gates, floors and not_applied",
        );
    }
    if maximum.is_some_and(|value| !status::whole_second(value).is_some_and(|days| days > 0)) {
        return Some("policy.max_deferred_days is not a positive whole number");
    }
    let no_source = |value: &Value| !matches!(value, Value::String(name) if matches!(name.as_str(), "declared" | "attested" | "checked"));
    if observing.is_some_and(no_source) {
        return Some("policy.deferred_observation_source is not declared, attested or checked");
    }
    if approving.is_some_and(no_source) {
        return Some("policy.change_policy_source is not declared, attested or checked");
    }
    if authored.is_some_and(|value| !is_policy_identity(value)) {
        return Some("policy.authored_identity is not a SHA-256 identity");
    }
    if non_vacuity.is_some_and(|value| !matches!(value, Value::Bool(_))) {
        return Some("policy.non_vacuity is not true or false");
    }
    if isolation.is_some_and(|value| !matches!(value, Value::String(word) if status::ISOLATION.contains(&word.as_str()))) {
        return Some("policy.min_isolation is not none, best-effort or enforced");
    }
    if crate::assurance::level_by_gate(shown).is_none() {
        return Some("policy.min_shown maps hard, soft and deferred to levels of the scale");
    }
    if reference.is_some_and(|value| !matches!(value, Value::String(_))) {
        return Some("policy.reference is not a string");
    }
    if sampling.is_some_and(|value| varying::policy(value).is_none()) {
        return Some("policy.varying has invalid sampling floors");
    }
    if strings(p.opt("required")).is_none() {
        return Some("policy.required is not a list of strings");
    }
    if !matches!(p.opt("min_hard_gates"), Some(Value::Number(n)) if *n >= 0) {
        return Some("policy.min_hard_gates is not a whole number of at least 0");
    }
    let floors_ok = match p.opt("floors") {
        Some(Value::Object(f)) => f.iter().all(|(k, v)| {
            FLOOR_KINDS.contains(&k.as_str())
                && matches!(v, Value::String(l) if LEVELS.contains(&l.as_str()))
        }),
        _ => false,
    };
    if !floors_ok {
        return Some("policy.floors does not map kinds of act to levels on the scale");
    }
    match strings(p.opt("not_applied")) {
        Some(n) if sorted_once(&n) => None,
        _ => Some("policy.not_applied is not a sorted list of strings, each once"),
    }
}

fn compare_policy(policy: &Value, reference: &Value) -> Step<Value> {
    let identity = canonical::identity(policy);
    let comparison = match reference {
        Value::Null => "unavailable",
        Value::String(value) if is_policy_identity(reference) => {
            if identity == *value { "same" } else { "differs" }
        }
        _ => return stop("bad-input", "reference_policy_identity needs a SHA-256 identity or null"),
    };
    let mut told = vec![
        ("judged_identity", json::string(&identity)),
        ("reference_identity", reference.clone()),
        ("comparison", json::string(comparison)),
    ];
    if comparison == "differs" {
        // Decision 0084: what an approval of this change has to name. Both policies are in it, so it says which one is replaced.
        let change = json::object(vec![("policy", json::string(&identity)), ("replaces", reference.clone())]);
        told.push(("change_identity", json::string(&canonical::identity(&change))));
    }
    Ok(json::object(told))
}

fn read_input(input: &[u8]) -> Step<Input> {
    let bad = |why: &str| stop("bad-input", why);
    let v = match framed(input) {
        Some(v) => v,
        None => return bad("the input is not one JSON object alone, read strictly"),
    };
    let as_of = match v.opt("as_of") {
        None => None,
        Some(value) => match status::whole_second(value) {
            Some(seconds) => Some(seconds),
            None => return bad("as_of is not a whole UTC second"),
        },
    };
    let text = |k: &str| v.text(k).map(str::to_owned);
    let site = v.opt("site").filter(|s| is_object(Some(s)));
    let (root, project, policy_source, owner_ledger, ledgers, site) = match (
        text("root"),
        text("project"),
        text("policy_source"),
        text("owner_ledger"),
        strings(v.opt("ledgers")),
        site,
    ) {
        (Some(r), Some(p), Some(s), Some(o), Some(l), Some(site)) => (r, p, s, o, l, site),
        _ => return bad("the input does not have the shape the contract gives"),
    };
    if !relative(&project) || !relative(&owner_ledger) || !ledgers.iter().all(|l| relative(l)) {
        return bad("project, owner_ledger and every ledger must be relative paths");
    }
    let platform = site.opt("platform").filter(|p| is_object(Some(p)));
    let (os, arch) = match platform.map(|p| (p.text("os"), p.text("arch"))) {
        Some((Some(os), Some(arch))) => (os, arch),
        _ => return bad("site.platform needs a string os and arch"),
    };
    // Every run has to name this platform and may hold no such field, so no
    // check could be answered (decision 0103).
    if let Some(unread) =
        platform.and_then(|p| fields::first_unknown("next.platform", "site.platform", p))
    {
        return bad(&unread);
    }
    let (writer, runner) = match (site.text("writer"), site.text("runner")) {
        (Some(w), Some(r)) => (w.to_owned(), r.to_owned()),
        _ => return bad("site.writer and site.runner must be strings"),
    };
    let tools = match list(site.opt("tools")) {
        Some(t)
            if t.iter().all(|t| {
                is_object(Some(t))
                    && ["name", "version", "digest"]
                        .iter()
                        .all(|k| t.text(k).is_some())
            }) =>
        {
            t
        }
        _ => {
            return bad(
                "site.tools must be a list of objects with a string name, version and digest",
            )
        }
    };
    let tools = Value::Array(
        tools
            .iter()
            .map(|t| fields_of(t, &["name", "version", "digest"]))
            .collect(),
    );
    // The whole object, as the site gives it: a platform may say more than its
    // os and arch (protocol/common.schema.json: `libc`, `emulated_on`).
    let platform_given = platform.cloned().unwrap_or(Value::Null);
    let mut providers = Vec::new();
    match site.opt("providers") {
        Some(Value::Object(ps)) => {
            for (name, p) in ps {
                // No argument a program is given can hold a NUL.
                let command = strings(p.opt("command"))
                    .filter(|c| !c.is_empty() && !c.iter().any(|a| a.contains('\0')));
                match (is_object(Some(p)), command, strings(p.opt("code"))) {
                    (true, Some(command), Some(code)) => providers.push((name.clone(), command, code)),
                    _ => return stop("bad-input", format!("provider {name}: needs a non-empty list of strings command and a list of strings code")),
                }
            }
        }
        _ => return bad("site.providers is not an object"),
    }
    let deadline_ms = match site.opt("deadline_ms") {
        Some(Value::Number(n)) if (1..=MAX_DEADLINE_MS).contains(n) => *n as u64,
        _ => return bad("site.deadline_ms is not a whole number from 1 to 86,400,000"),
    };
    let policy = v.opt("policy").unwrap_or(&Value::Null);
    if let Some(why) = policy_problem(policy) {
        return bad(why);
    }
    let reference_line = match v.opt("reference_line") {
        None => None,
        Some(Value::String(line)) => Some(line.clone()),
        Some(_) => return bad("reference_line is not a string"),
    };
    let policy_comparison = v.opt("reference_policy_identity")
        .map(|reference| compare_policy(policy, reference))
        .transpose()?;
    // Decision 0074: the policy that identity names, in the form the judged one has.
    let reference_policy = v.opt("reference_policy").cloned();
    if let Some(reference) = &reference_policy {
        if let Some(why) = policy_problem(reference) {
            return stop("bad-input", format!("the reference policy: {why}"));
        }
        if v.text("reference_policy_identity") != Some(canonical::identity(reference).as_str()) {
            return bad("reference_policy is not the policy reference_policy_identity names");
        }
    }
    let root = PathBuf::from(root);
    if !fs::metadata(&root).is_ok_and(|m| m.is_dir()) {
        return bad("root is not a directory");
    }
    for (name, _, code) in &providers {
        if sort_set(code.clone()).len() != code.len() {
            return stop(
                "bad-input",
                format!("provider {name}: a code path listed twice"),
            );
        }
        if let Some(rel) = code
            .iter()
            .find(|rel| !relative(rel) || !plain_file(&root, rel))
        {
            return stop("bad-input", format!(
                "provider {name}: code path {rel:?} is not a regular file under root reached without a link"
            ));
        }
    }
    // Then every provider's code is read, before any provider is started.
    let mut read = Vec::new();
    for (name, command, code) in providers {
        let mut files = Vec::new();
        for rel in &code {
            match fs::read(root.join(rel)) {
                Ok(bytes) => files.push((rel.clone(), json::string(&canonical::sha256(&bytes)))),
                Err(e) => return stop("unreadable-file", format!("provider {name}: {rel}: {e}")),
            }
        }
        let digest = canonical::identity(&sorted_object(files));
        let code = digest["sha256:".len()..][..16].to_owned();
        read.push((name, Provider { command, code }));
    }
    Ok(Input {
        root,
        project,
        policy_source,
        policy_comparison,
        reference_policy,
        reference_line,
        policy_reference: policy.text("reference").unwrap_or(DEFAULT_REFERENCE).to_owned(),
        ledgers,
        owner_ledger,
        as_of,
        platform: format!("{os}/{arch}"),
        platform_given,
        writer,
        runner,
        tools,
        providers: read,
        deadline_ms,
        recorder: None,
        required: strings(policy.opt("required")).unwrap_or_default(),
        min_hard_gates: policy.get("min_hard_gates").number(),
        varying_policy: policy.opt("varying").cloned(),
        max_deferred_days: policy.opt("max_deferred_days").and_then(status::whole_second),
        deferred_observation_source: policy.opt("deferred_observation_source").cloned(),
        non_vacuity: policy.opt("non_vacuity").cloned(),
        min_isolation: policy.opt("min_isolation").cloned(),
        min_shown: policy.opt("min_shown").cloned(),
        floors: policy.get("floors").clone(),
        not_applied: strings(policy.opt("not_applied")).unwrap_or_default(),
    })
}

// Step 2. The project file, in the subset of TOML a kernel reads.

enum Toml {
    Text(String),
    List(Vec<String>),
}
/// One table of the project file: its keys in the order given.
type Table = Vec<(String, Toml)>;

struct Binding {
    name: String,
    provider: String,
    capabilities: Vec<String>,
    patterns: Vec<String>,
}
impl Binding {
    fn serves(&self, capability: &str) -> bool {
        self.capabilities.iter().any(|c| c == capability)
    }
}

/// A string in double quotes holding no `"` or `\`, at the start of `s`, and what follows it.
fn quoted(s: &str) -> Option<(String, &str)> {
    let rest = s.strip_prefix('"')?;
    let end = rest.find('"')?;
    let inside = &rest[..end];
    (!inside.contains('\\')).then(|| (inside.to_owned(), &rest[end + 1..]))
}

/// A value: a string, or a list on the same line of strings, with any spaces
/// after `[`, before `]` and around each comma; then nothing, spaces, or one
/// or more spaces and a comment.
fn toml_value(s: &str) -> Option<Toml> {
    let (value, rest) = if s.starts_with('"') {
        let (text, rest) = quoted(s)?;
        (Toml::Text(text), rest)
    } else {
        let mut rest = s.strip_prefix('[')?.trim_start_matches(' ');
        let mut items = Vec::new();
        if let Some(after) = rest.strip_prefix(']') {
            rest = after;
        } else {
            loop {
                let (item, after) = quoted(rest)?;
                items.push(item);
                rest = after.trim_start_matches(' ');
                if let Some(after) = rest.strip_prefix(',') {
                    rest = after.trim_start_matches(' ');
                } else {
                    rest = rest.strip_prefix(']')?;
                    break;
                }
            }
        }
        (Toml::List(items), rest)
    };
    let tail = rest.trim_start_matches(' ');
    let ends_well = tail.is_empty() || (tail.starts_with('#') && rest.starts_with(' '));
    ends_well.then_some(value)
}

/// A character no line of the project file may hold.
fn forbidden(c: char) -> bool {
    c <= '\u{1f}' || ('\u{7f}'..='\u{9f}').contains(&c)
}

/// One segment of a match pattern: `*`, ranges `[a-b]` of two printable ASCII
/// characters other than `/ : [ \ ]` with `a` no later than `b`, and any other
/// character but `[`, `]`, `\` and `/`.
fn pattern_segment(seg: &str) -> bool {
    // Two stars next to each other are a whole segment, or no pattern.
    if seg.contains("**") {
        return seg == "**";
    }
    let end = |c: char| ('\u{21}'..='\u{7e}').contains(&c) && !"/:[\\]".contains(c);
    let chars: Vec<char> = seg.chars().collect();
    let mut i = 0;
    while i < chars.len() {
        match chars[i] {
            '[' => {
                let ok = i + 4 < chars.len()
                    && end(chars[i + 1])
                    && chars[i + 2] == '-'
                    && end(chars[i + 3])
                    && chars[i + 4] == ']'
                    && chars[i + 1] <= chars[i + 3];
                if !ok {
                    return false;
                }
                i += 5;
            }
            ']' | '\\' | '/' | ':' => return false,
            _ => i += 1,
        }
    }
    true
}
/// A match pattern: a relative path whose segments are pattern segments.
fn pattern_ok(p: &str) -> bool {
    relative(p) && p.split('/').all(pattern_segment)
}

/// What the later steps use of the project file.
struct Project {
    bindings: Vec<Binding>,
    /// The name and the constraint of each `[[tool]]`.
    tools: Vec<(String, String)>,
    name: Option<String>,
}

fn read_project(raw: &[u8]) -> Step<Project> {
    let bad = |why: String| stop("bad-project", why);
    let text = match std::str::from_utf8(raw) {
        Ok(t) => t,
        Err(_) => return bad("the project file is not UTF-8".into()),
    };
    if text.starts_with('\u{feff}') {
        return bad("the project file starts with a byte-order mark".into());
    }
    #[derive(PartialEq)]
    enum Here {
        Nowhere,
        Single(&'static str),
        Binding,
        Platform,
        Tool,
    }
    let mut here = Here::Nowhere;
    let (mut project, mut policy): (Option<Table>, Option<Table>) = (None, None);
    let mut bindings: Vec<Table> = Vec::new();
    let (mut platforms, mut tools): (Vec<Table>, Vec<Table>) = (Vec::new(), Vec::new());
    for (number, line) in text.split('\n').enumerate() {
        let number = number + 1;
        if line.chars().any(forbidden) {
            return bad(format!(
                "line {number}: a carriage return, tab or control character"
            ));
        }
        let content = line.trim_start_matches(' ');
        if content.is_empty() || content.starts_with('#') {
            continue;
        }
        match line {
            "[project]" | "[policy]" => {
                let slot = if line == "[project]" {
                    &mut project
                } else {
                    &mut policy
                };
                if slot.is_some() {
                    return bad(format!("line {number}: {line} is given twice"));
                }
                *slot = Some(Vec::new());
                here = Here::Single(if line == "[project]" {
                    "project"
                } else {
                    "policy"
                });
                continue;
            }
            "[[binding]]" => {
                bindings.push(Vec::new());
                here = Here::Binding;
                continue;
            }
            "[[platform]]" => {
                platforms.push(Vec::new());
                here = Here::Platform;
                continue;
            }
            "[[tool]]" => {
                tools.push(Vec::new());
                here = Here::Tool;
                continue;
            }
            _ => {}
        }
        let key_end = line
            .find(|c: char| !(c.is_ascii_lowercase() || c == '_'))
            .unwrap_or(line.len());
        let key = &line[..key_end];
        let value = line[key_end..].strip_prefix(" = ").and_then(toml_value);
        let value = match value {
            Some(v) if !key.is_empty() => v,
            _ => {
                return bad(format!(
                    "line {number}: not in the subset of TOML a kernel reads"
                ))
            }
        };
        let table = match here {
            Here::Nowhere => None,
            Here::Single("project") => project.as_mut(),
            Here::Single(_) => policy.as_mut(),
            Here::Binding => bindings.last_mut(),
            Here::Platform => platforms.last_mut(),
            Here::Tool => tools.last_mut(),
        };
        match table {
            Some(t) if !t.iter().any(|(k, _)| k == key) => t.push((key.to_owned(), value)),
            _ => {
                return bad(format!(
                    "line {number}: a key before any header, or given twice"
                ))
            }
        }
    }
    let mut out: Vec<Binding> = Vec::new();
    for table in bindings {
        let get = |k: &str| table.iter().find(|(key, _)| key == k).map(|(_, v)| v);
        let binding = match (get("name"), get("provider"), get("capabilities"), get("match")) {
            (Some(Toml::Text(n)), Some(Toml::Text(p)), Some(Toml::List(c)), None) => {
                (n, p, c, Vec::new())
            }
            (Some(Toml::Text(n)), Some(Toml::Text(p)), Some(Toml::List(c)), Some(Toml::List(m))) => {
                (n, p, c, m.clone())
            }
            _ => {
                return bad(
                    "a binding needs a string name and provider and a list of capabilities, and match is a list"
                        .into(),
                )
            }
        };
        if let Some(p) = binding.3.iter().find(|p| !pattern_ok(p)) {
            return bad(format!(
                "binding {}: the match pattern {p:?} is outside the pattern language",
                binding.0
            ));
        }
        out.push(Binding {
            name: binding.0.clone(),
            provider: binding.1.clone(),
            capabilities: binding.2.clone(),
            patterns: binding.3,
        });
    }
    for (i, b) in out.iter().enumerate() {
        if out[..i].iter().any(|a| a.name == b.name) {
            return bad(format!("two bindings are named {}", b.name));
        }
    }
    let mut declared = Vec::new();
    for table in tools {
        let get = |k: &str| table.iter().find(|(key, _)| key == k).map(|(_, v)| v);
        match (get("name"), get("constraint")) {
            (Some(Toml::Text(name)), Some(Toml::Text(constraint))) => {
                declared.push((name.clone(), constraint.clone()));
            }
            _ => return bad("a tool needs a name and a constraint, both text".into()),
        }
    }
    // The project's name selects a scoped criterion's patterns (decision 0048).
    let name = project.as_ref().and_then(|t| t.iter().find(|(k, _)| k == "name")).and_then(|(_, v)| match v {
        Toml::Text(n) => Some(n.clone()),
        _ => None,
    });
    Ok(Project {
        bindings: out,
        tools: declared,
        name,
    })
}

// Step 4. Files a binding claims.

/// One file found under the root: its path from the root, and where it is.
struct Found {
    rel: String,
    /// False when some segment of the path is not UTF-8: no name the protocol carries.
    utf8: bool,
    path: PathBuf,
}

/// Every regular file under `root`, reached without a link at any step, with
/// no segment `.git`. Entries are told apart by what the listing says of them,
/// never by following them. A folder that cannot be listed is `unreadable-file`.
fn regular_files(root: &Path) -> Step<Vec<Found>> {
    let unreadable =
        |p: &Path, e: std::io::Error| stop("unreadable-file", format!("{}: {e}", p.display()));
    let mut found = Vec::new();
    let mut todo = vec![(root.to_path_buf(), String::new(), true)];
    while let Some((here, rel, utf8)) = todo.pop() {
        let entries = match fs::read_dir(&here) {
            Ok(e) => e,
            Err(e) => return unreadable(&here, e),
        };
        for entry in entries {
            let entry = match entry {
                Ok(e) => e,
                Err(e) => return unreadable(&here, e),
            };
            let name = entry.file_name();
            if name == ".git" {
                continue;
            }
            let kind = match entry.file_type() {
                Ok(k) => k,
                Err(e) => return unreadable(&entry.path(), e),
            };
            let text = name.to_str();
            let child_rel = if rel.is_empty() {
                name.to_string_lossy().into_owned()
            } else {
                format!("{rel}/{}", name.to_string_lossy())
            };
            let child_utf8 = utf8 && text.is_some();
            if kind.is_symlink() {
                continue;
            } else if kind.is_dir() {
                todo.push((entry.path(), child_rel, child_utf8));
            } else if kind.is_file() {
                found.push(Found {
                    rel: child_rel,
                    utf8: child_utf8,
                    path: entry.path(),
                });
            }
        }
    }
    Ok(found)
}

/// A star: a run of any length, the empty run included, so every place after
/// one that is reached is reached too.
fn run_on(reach: &mut [bool]) {
    let mut seen = false;
    for r in reach.iter_mut() {
        seen |= *r;
        *r = seen;
    }
}

/// One segment of a path against one segment of a pattern: `*` is any run of
/// characters, `[a-b]` one character from `a` to `b`, anything else itself.
/// `[` opens a range only when the five characters of one are left.
///
/// It takes time in proportion to the pattern's length times the name's,
/// however many stars there are (issue 208): `reach[j]` says whether the
/// pattern read so far matches the first `j` characters of the name.
fn segment_matches(pattern: &[char], name: &[char]) -> bool {
    let mut reach = vec![false; name.len() + 1];
    reach[0] = true;
    let mut rest = pattern;
    while let Some(&first) = rest.first() {
        if first == '*' {
            run_on(&mut reach);
            rest = &rest[1..];
            continue;
        }
        let (low, high, width) = match rest {
            ['[', low, _, high, _, ..] => (*low, *high, 5),
            _ => (first, first, 1),
        };
        for j in (1..reach.len()).rev() {
            reach[j] = reach[j - 1] && low <= name[j - 1] && name[j - 1] <= high;
        }
        reach[0] = false;
        rest = &rest[width..];
    }
    reach[name.len()]
}
/// A path against a pattern, segment by segment: `**` stands for any number of
/// whole segments, none included, and every other segment for one that matches it.
fn matches(pattern: &str, rel: &str) -> bool {
    let parts: Vec<Vec<char>> = rel.split('/').map(|part| part.chars().collect()).collect();
    // reach[j]: the pattern's segments so far match the first j segments of the path.
    let mut reach = vec![false; parts.len() + 1];
    reach[0] = true;
    for segment in pattern.split('/') {
        if segment == "**" {
            run_on(&mut reach);
            continue;
        }
        let segment: Vec<char> = segment.chars().collect();
        for j in (1..reach.len()).rev() {
            reach[j] = reach[j - 1] && segment_matches(&segment, &parts[j - 1]);
        }
        reach[0] = false;
    }
    reach[parts.len()]
}

#[cfg(test)]
mod pattern_tests {
    use super::*;

    /// The pattern language as a plain recursion, the way it is defined.
    fn defined(pattern: &[char], name: &[char]) -> bool {
        match pattern.first() {
            None => name.is_empty(),
            Some('*') => (0..=name.len()).any(|i| defined(&pattern[1..], &name[i..])),
            Some('[') if pattern.len() >= 5 => {
                !name.is_empty()
                    && pattern[1] <= name[0]
                    && name[0] <= pattern[3]
                    && defined(&pattern[5..], &name[1..])
            }
            Some(c) => name.first() == Some(c) && defined(&pattern[1..], &name[1..]),
        }
    }
    fn chars(s: &str) -> Vec<char> {
        s.chars().collect()
    }
    #[test]
    fn agrees_with_the_definition() {
        let tokens = ["*", "a", "b", "[a-b]", "[b-b]", "[", "[a-"];
        let mut names = vec![String::new()];
        for _ in 0..5 {
            let longer: Vec<String> = names
                .iter()
                .flat_map(|n| ["a", "b", "["].map(|c| format!("{n}{c}")))
                .collect();
            names.extend(longer.into_iter().filter(|n| n.len() <= 5));
            names.sort();
            names.dedup();
        }
        let mut patterns = vec![String::new()];
        for _ in 0..4 {
            let next: Vec<String> = patterns
                .iter()
                .flat_map(|p| tokens.map(|t| format!("{p}{t}")))
                .collect();
            patterns.extend(next);
            patterns.sort();
            patterns.dedup();
        }
        for p in &patterns {
            for n in &names {
                assert_eq!(
                    segment_matches(&chars(p), &chars(n)),
                    defined(&chars(p), &chars(n)),
                    "{p:?} against {n:?}"
                );
            }
        }
    }
    /// The same for a whole path: `**` stands for any number of its segments.
    fn path_defined(pattern: &[&str], parts: &[&str]) -> bool {
        match pattern.first() {
            None => parts.is_empty(),
            Some(&"**") => (0..=parts.len()).any(|i| path_defined(&pattern[1..], &parts[i..])),
            Some(segment) => {
                !parts.is_empty()
                    && defined(&chars(segment), &chars(parts[0]))
                    && path_defined(&pattern[1..], &parts[1..])
            }
        }
    }
    /// Every list of one to `most` of these segments.
    fn lists(segments: &[&'static str], most: usize) -> Vec<Vec<&'static str>> {
        let mut all: Vec<Vec<&str>> = vec![Vec::new()];
        let mut last = all.clone();
        for _ in 0..most {
            last = last
                .iter()
                .flat_map(|list| segments.iter().map(|s| [&list[..], &[*s]].concat()))
                .collect();
            all.extend(last.clone());
        }
        all.into_iter().filter(|list| !list.is_empty()).collect()
    }
    #[test]
    fn two_stars_agree_with_the_definition() {
        let paths = lists(&["a", "b", "ab"], 5);
        for pattern in lists(&["**", "a", "*", "*b"], 4) {
            for path in &paths {
                assert_eq!(
                    matches(&pattern.join("/"), &path.join("/")),
                    path_defined(&pattern, path),
                    "{pattern:?} against {path:?}"
                );
            }
        }
    }
    #[test]
    fn two_stars_are_a_whole_segment() {
        for ok in ["**", "**/a", "a/**", "a/**/b", "**/**", "*a*", "*[*-*]*"] {
            assert!(pattern_ok(ok), "{ok}");
        }
        for bad in [
            "a**", "**a", "a/b**c", "***", "a/***/b", "**[a-b]", "[a-b]**",
        ] {
            assert!(!pattern_ok(bad), "{bad}");
        }
    }
    #[test]
    fn many_stars_answer_at_once() {
        // Issue 208: thirteen stars against 45 letters never finished.
        let (stars, name) = ("*a".repeat(13), format!("m/{}", "a".repeat(45)));
        let started = std::time::Instant::now();
        assert!(!matches(&format!("m/{stars}*b"), &name));
        assert!(matches(&format!("m/{stars}*"), &name));
        let (folders, path) = ("**/a/".repeat(13), "a/".repeat(45));
        assert!(!matches(&format!("{folders}b"), &format!("{path}c")));
        assert!(matches(&format!("{folders}b"), &format!("{path}b")));
        let long = format!("{}b", "a".repeat(400));
        assert!(segment_matches(&chars(&"*".repeat(500)), &chars(&long)));
        assert!(!segment_matches(
            &chars(&format!("{}c", "*a".repeat(200))),
            &chars(&"a".repeat(400))
        ));
        assert!(started.elapsed() < std::time::Duration::from_secs(5));
    }
}

/// The files a binding claims, each `{"path", "identity"}`, sorted by path.
/// A claimed file that cannot be read is `unreadable-file`.
fn claimed(files: &[Found], patterns: &[String]) -> Step<Vec<(String, String)>> {
    let mut out = Vec::new();
    for f in files {
        if !patterns.iter().any(|p| matches(p, &f.rel)) {
            continue;
        }
        if !f.utf8 {
            return stop(
                "unreadable-file",
                format!("{}: a name that is not UTF-8", f.rel),
            );
        }
        match fs::read(&f.path) {
            Ok(bytes) => out.push((f.rel.clone(), file_identity(&bytes))),
            Err(e) => return stop("unreadable-file", format!("{}: {e}", f.rel)),
        }
    }
    out.sort_by(|a, b| order(&a.0, &b.0));
    Ok(out)
}
fn file_refs(files: &[(String, String)]) -> Value {
    Value::Array(
        files
            .iter()
            .map(|(p, i)| {
                json::object(vec![
                    ("path", json::string(p)),
                    ("identity", json::string(i)),
                ])
            })
            .collect(),
    )
}

// Steps 5 and 7. A session with a provider, as in a check.

/// Every message sent to a provider and read from one, in order, each as
/// `{"to": "provider" or "kernel", "message"}`: what a run's transcript holds.
type Recorder = std::rc::Rc<std::cell::RefCell<Vec<Value>>>;

/// A session owns its connection: the ids of its requests count from 1 on it
/// alone, and however it is left, by `close` or by being dropped on a refusal,
/// `shutdown` is sent once and every process the provider started is ended.
/// Only `close` says whether that ending was confirmed (proc.rs): a caller
/// that reports it closes the session itself.
struct Session {
    peer: Peer,
    log: Log,
    manifest: Value,
    wait: Duration,
    deadline_ms: u64,
    ids: RequestIds,
    /// How the session's ending went, once it was closed.
    ended: Option<Ending>,
    /// The run's recorder, if it keeps a transcript. Noting a message never
    /// changes what is sent or how an answer is judged.
    recorder: Option<Recorder>,
}
/// The ids of one session's requests: "1", "2" and on, never shared with another session.
struct RequestIds {
    next: u64,
}
impl RequestIds {
    fn new() -> RequestIds {
        RequestIds { next: 1 }
    }
    fn take(&mut self) -> String {
        let id = self.next.to_string();
        self.next += 1;
        id
    }
}
impl Drop for Session {
    fn drop(&mut self) {
        // Dropped on a refusal, which stands whatever the teardown; a caller
        // that reports the ending has closed the session already.
        let _ = self.close();
    }
}
impl Session {
    /// Start the binding's provider in `root`, say hello, and read its manifest. What
    /// that takes for granted in all its results is added to `granted` (decision 0093 rule 5).
    fn open(input: &Input, binding: &Binding, granted: &mut Vec<Value>) -> Step<Session> {
        // Step 3 has made sure the site has this provider.
        let command = match input.provider(&binding.provider) {
            Some(p) => &p.command,
            None => return stop("no-provider", binding.provider.clone()),
        };
        let s = Self::open_command(input, command, &binding.provider, Some(&binding.provider))?;
        let items = sort_set(strings(s.manifest.opt("trusted_base")).unwrap_or_default());
        granted.push(json::object(vec![
            ("binding", json::string(&binding.name)),
            ("provider", json::string(&binding.provider)),
            ("items", texts(&items)),
        ]));
        Ok(s)
    }

    fn open_command(input: &Input, command: &[String], subject: &str, expected_name: Option<&str>) -> Step<Self> {
        let mut s = Self::start(input, command, subject)?;
        match s.greet(expected_name) {
            Ok(()) => Ok(s),
            Err(reason) => {
                // The reason the session broke with stands, whatever the teardown.
                let _ = s.close();
                s.not_opened(reason, subject)
            }
        }
    }
    /// The refusal of a session whose provider was not greeted, for `reason`. The words
    /// name a field in its manifest that nobody knows (decision 0103).
    fn not_opened<T>(&self, reason: &'static str, subject: &str) -> Step<T> {
        match fields::unknown("manifest", &self.manifest) {
            Some(what) if reason == "bad-manifest" => stop(reason, format!("{subject}: {what}")),
            _ => stop(reason, subject.to_owned()),
        }
    }

    /// Start `command` in `root` as a session's provider, before `hello`.
    fn start(input: &Input, command: &[String], subject: &str) -> Step<Self> {
        let tree = Tree::spawn(
            Command::new(&command[0])
                .args(&command[1..])
                .current_dir(&input.root)
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped()),
        );
        let mut tree = match tree {
            Ok(t) => t,
            // A provider that could not be confined to a tree of its own has been ended.
            Err(e) => {
                let why = if proc::unconfined(&e) {
                    "not confined"
                } else {
                    "not started"
                };
                return stop(
                    "provider-not-started",
                    format!("{}: {why}: {e}", subject),
                );
            }
        };
        let log = match tree.child.stderr.take() {
            Some(stderr) => Log::drain(stderr, MAX_LOG),
            None => return stop("provider-not-started", subject.to_owned()),
        };
        Ok(Self::on(input, Peer::new(tree, host::MAX_LINE, true), log))
    }

    /// A session on `peer`, before `hello`.
    fn on(input: &Input, mut peer: Peer, log: Log) -> Self {
        // A provider closed by a project is given its whole moment to exit on
        // its own after `shutdown`, even if it first writes a late answer: a
        // session refused at its deadline is closed while that answer may
        // still be on its way. The late answer is never read as one.
        peer.wait_out_grace();
        Session {
            peer,
            log,
            manifest: Value::Null,
            wait: Duration::from_millis(input.deadline_ms),
            deadline_ms: input.deadline_ms,
            ids: RequestIds::new(),
            ended: None,
            recorder: input.recorder.clone(),
        }
    }
    fn greet(&mut self, expected_name: Option<&str>) -> Result<(), &'static str> {
        self.send_and_note(
            &hello(host::MAX_LINE, self.deadline_ms),
        )?;
        let m = self.peer.read(Instant::now() + self.wait)?;
        self.note("kernel", &m);
        self.manifest = m.opt("manifest").cloned().unwrap_or(Value::Null);
        if !manifest_ok(&m) || host::manifest(&m).is_none() {
            return Err("bad-manifest");
        }
        let manifest = &self.manifest;
        let strings = ["name", "version", "protocol"]
            .iter()
            .all(|k| manifest.text(k).is_some());
        if !strings || manifest.text("protocol") != Some("0.2") {
            return Err("bad-manifest");
        }
        if expected_name.is_some_and(|name| manifest.text("name") != Some(name)) {
            return Err("provider-mismatch");
        }
        Ok(())
    }
    /// The request this session sends next, with its own id: "1" for the first.
    fn request(&mut self, capability: &str, body: Value) -> (String, Value) {
        let id = self.ids.take();
        let request = json::object(vec![
            ("type", json::string("request")),
            ("id", json::string(&id)),
            ("deadline_ms", Value::Number(self.deadline_ms as i64)),
            ("capability", json::string(capability)),
            ("body", body),
        ]);
        (id, request)
    }
    /// One request and the raw reply with its request id checked.
    fn reply(&mut self, capability: &str, body: Value) -> Result<Value, &'static str> {
        let (id, request) = self.request(capability, body);
        self.peer.send(&request, Instant::now() + self.wait)?;
        self.note("provider", &request);
        let a = self.peer.read(Instant::now() + self.wait)?;
        self.note("kernel", &a);
        if a.text("id") != Some(id.as_str()) {
            return Err("wrong-id");
        }
        Ok(a)
    }

    fn ask(&mut self, capability: &str, body: Value) -> Result<Value, &'static str> {
        let a = self.reply(capability, body)?;
        if a.text("type") == Some("error") {
            return Err("provider-error");
        }
        if a.text("type") != Some("result") || !is_object(a.opt("body")) {
            return Err("unexpected");
        }
        if a.text("capability") != Some(capability) {
            return Err("wrong-capability");
        }
        Ok(a.get("body").clone())
    }
    /// What this provider lists for `binding`: one request, and its answer, which holds
    /// the fields that the protocol names for it and no others (decision 0103).
    fn ask_index(&mut self, binding: &Binding, capability: &str, body: Value) -> Step<Value> {
        let answer = match self.ask(capability, body) {
            Ok(answer) => answer,
            Err(reason) => return stop(reason, format!("{}: {capability}", binding.provider)),
        };
        match fields::unknown(capability, &answer) {
            None => Ok(answer),
            Some(what) => stop("bad-answer", format!("binding {}: {what}", binding.name)),
        }
    }
    /// `shutdown`, a second to exit, and every process the provider started
    /// ended, and whether that is confirmed (proc.rs). What it writes after
    /// its answer is not read. Once only: a second call, or the drop after a
    /// `close`, does nothing more, and answers as the first did.
    fn close(&mut self) -> Ending {
        if let Some(ended) = &self.ended {
            return ended.clone();
        }
        let _ = self.peer.shutdown(Instant::now() + wire::SHUTDOWN_GRACE);
        // `shutdown` is the one message the wire layer sends itself: noted
        // only if it was written whole, and after it was.
        note_shutdown(self.recorder.as_ref(), self.peer.said_shutdown());
        self.peer.end();
        self.log.settle();
        let ended = self.peer.ending();
        self.ended = Some(ended.clone());
        ended
    }
    fn send_and_note(&mut self, message: &Value) -> Result<(), &'static str> {
        self.peer.send(message, Instant::now() + self.wait)?;
        self.note("provider", message);
        Ok(())
    }
    /// Note a message sent (`to` "provider") or read (`to` "kernel"), if the
    /// run keeps a transcript.
    fn note(&self, to: &str, message: &Value) {
        note_to(self.recorder.as_ref(), to, message);
    }
}

/// The one place a transcript entry is made. A message is noted once it was
/// written whole to a provider (`to` "provider") or read whole from one as a
/// message (`to` "kernel", noted before it is judged), never before; so the
/// entries are in the order the messages crossed the wire, over every session.
/// A send that failed or a line that is no message is not noted.
fn note_to(recorder: Option<&Recorder>, to: &str, message: &Value) {
    if let Some(r) = recorder {
        r.borrow_mut().push(json::object(vec![
            ("to", json::string(to)),
            ("message", message.clone()),
        ]));
    }
}

/// Note the `shutdown` the wire layer sent, if it was written whole.
fn note_shutdown(recorder: Option<&Recorder>, said: bool) {
    if said {
        note_to(recorder, "provider", &json::object(vec![("type", json::string("shutdown"))]));
    }
}

/// Ask one binding's provider one thing, and end the session whatever the answer.
fn consult(
    input: &Input,
    binding: &Binding,
    capability: &str,
    body: Value,
    granted: &mut Vec<Value>,
) -> Step<(Value, Value)> {
    let s = Session::open(input, binding, granted)?;
    asked_once(s, binding, capability, body)
}

/// One request on an open session, then the session closed. An answer read
/// stands only if the provider is confirmed gone (proc.rs); otherwise the
/// command is refused with `teardown`. A reason the session broke with stands.
fn asked_once(
    mut s: Session,
    binding: &Binding,
    capability: &str,
    body: Value,
) -> Step<(Value, Value)> {
    let answer = s.ask_index(binding, capability, body);
    let ended = s.close();
    let answer = answer?;
    match ended {
        Ok(()) => Ok((answer, std::mem::replace(&mut s.manifest, Value::Null))),
        Err(teardown) => stop("teardown", format!("{}: {capability}: {teardown}", binding.provider)),
    }
}

/// Ask one binding's provider one thing, and keep the session open if the
/// answer came: for the run command, whose checks go to the provider that
/// enumerated. On a broken session it is closed before the refusal, as
/// `consult` closes it; dropped later, on any refusal, it is closed then.
fn consult_and_keep(
    input: &Input,
    binding: &Binding,
    capability: &str,
    body: Value,
    granted: &mut Vec<Value>,
) -> Step<(Value, Session)> {
    let mut s = Session::open(input, binding, granted)?;
    match s.ask_index(binding, capability, body) {
        Ok(answer) => Ok((answer, s)),
        Err(refused) => {
            // The reason the session broke with stands, whatever the teardown.
            let _ = s.close();
            Err(refused)
        }
    }
}

/// The served bindings that list `capability`, sorted by name.
fn listing<'a>(bindings: &'a [Binding], capability: &str) -> Vec<&'a Binding> {
    let mut out: Vec<&Binding> = bindings.iter().filter(|b| b.serves(capability)).collect();
    out.sort_by(|a, b| order(&a.name, &b.name));
    out
}

// Steps 5 and 6. Obligations and their keys.

struct Obligations {
    /// name -> {"preimage": P}, in the order found. Moved into J by `snapshot`.
    found: Vec<(String, Value)>,
    /// Every obligation as {"binding", "name"}, sorted by binding and then name.
    listed: Vec<(String, String)>,
    not_checkable: Vec<String>,
    /// What each provider refused, with its own words for it (decision 0082 rule 1).
    refused: Vec<Value>,
    /// Which tools the checks of a binding are not given, and why (decision 0092).
    not_given: Vec<Value>,
    /// For the run command only (empty for `status`): the session of each
    /// binding that lists a capability to check with, kept open, sorted by binding.
    kept: Vec<Kept>,
    /// For the run command only: what each listed obligation's check is
    /// started with, in the order found.
    checks: Vec<Checkable>,
}

/// A session kept open after `obligation.enumerate` for the checks of its
/// binding (run step 5), with what its manifest declared then. Dropping it
/// closes the session.
#[allow(dead_code)]
struct Kept {
    binding: String,
    session: Session,
    /// The capabilities to check with that the binding lists and the manifest
    /// offers; a check that would be asked for under another one is counted as
    /// refused (run step 11).
    checks_under: Vec<&'static str>,
    /// The tools the manifest declares, as the host checks read them.
    declared: Vec<String>,
    /// The class and rank the manifest declares for each of them.
    strengths: host::Strengths,
}

/// What a check of one obligation is started with (run step 11), as it was
/// measured in steps 4 to 6, so that what is checked is what was keyed.
#[allow(dead_code)]
struct Checkable {
    binding: String,
    name: String,
    /// The obligation as enumerated, with its `binding` and without `inputs`.
    obligation: Value,
    /// F: each file its check may read, with the identity it was keyed with.
    inputs: Files,
    /// The site's tools the manifest names, `{"name", "version", "digest"}`, in the site's order.
    tools: Value,
    /// The site's platform object exactly as given.
    platform: Value,
    /// The preimage of step 6, which a recorded verdict carries.
    preimage: Value,
}

#[allow(dead_code)]
impl Checkable {
    /// The body of the request that starts the check, as the host checks give it.
    fn start(&self) -> Value {
        json::object(vec![
            ("op", json::string("start")),
            ("obligation", self.obligation.clone()),
            ("inputs", file_refs(&self.inputs)),
            ("tools", self.tools.clone()),
            ("platform", self.platform.clone()),
        ])
    }
    /// What the host check rules judge each run and the final against.
    fn given(&self, declared: &[String], ceiling: &host::Ceiling) -> host::Given {
        host::Given {
            obligation: self.obligation.clone(),
            inputs: self.inputs.to_vec(),
            tools: self
                .tools
                .array()
                .iter()
                .map(|t| (t.get("name").str().to_owned(), t.get("digest").str().to_owned()))
                .collect(),
            platform: self.platform.clone(),
            declared: declared.to_vec(),
            ceiling: ceiling.clone(),
        }
    }
}

/// The obligation as a check is started with it: as enumerated, without
/// `inputs`, with `binding`, and with its targets also where it left them out.
fn as_checked(o: &Value, binding: &str, inputs: &[(String, String)]) -> Value {
    let mut members: Vec<(String, Value)> = o
        .object()
        .iter()
        .filter(|(k, _)| k != "inputs" && k != "binding" && k != "targets")
        .cloned()
        .collect();
    members.push(("binding".to_owned(), json::string(binding)));
    members.push(("targets".to_owned(), texts(&targets_of(o, inputs))));
    sorted_object(members)
}

/// The capabilities to check with that a binding lists and its provider's manifest (the `manifest` object) offers.
fn checks_under(binding: &Binding, manifest: &Value) -> Vec<&'static str> {
    let offered = list(manifest.opt("capabilities")).unwrap_or_default();
    let taken = |capability: &&str| binding.serves(capability) && offered.iter().any(|c| c.text("capability") == Some(*capability));
    status::checking().into_iter().filter(taken).collect()
}

fn obligation_shaped(o: &Value) -> bool {
    is_object(Some(o))
        && named(o, "name")
        && o.text("kind").is_some_and(|kind| status::KINDS.contains(&kind))
        && strings(o.opt("specified_by")).is_some()
        && o.opt("targets").is_none_or(|t| strings(Some(t)).is_some())
        && o.text("expect").is_some()
        && is_object(o.opt("config"))
        && o.opt("defect_of")
            .is_none_or(|d| matches!(d, Value::String(_)))
}

/// Files with their identities, sorted by path. Obligations that may read the
/// same files share one list.
type Files = std::sync::Arc<Vec<(String, String)>>;

/// What an obligation targets: the files it names or, where it leaves `targets`
/// out, each of its inputs that has no other role (decisions 0086 and 0100).
fn targets_of(o: &Value, inputs: &[(String, String)]) -> Vec<String> {
    strings(o.opt("targets")).unwrap_or_else(|| {
        let named: BTreeSet<String> = host::lists_of(o).into_iter().flat_map(|(_, files)| files).collect();
        let paths = inputs.iter().map(|(p, _)| p.clone());
        paths.filter(|p| !named.contains(p)).collect()
    })
}

/// The files that an obligation names in each role, also those that it targets without saying so.
fn lists_of(o: &Value, inputs: &[(String, String)]) -> host::Lists {
    let mut lists = host::lists_of(o);
    if o.opt("targets").is_none() {
        lists.push(("targets", targets_of(o, inputs)));
    }
    lists
}

/// What a key holds for a list of files: the identity of the list, sorted and
/// each member once (decision 0086).
fn set_digest(members: Vec<String>) -> Value {
    json::string(&canonical::identity(&texts(&sort_set(members))))
}

/// The digest of files by name and content: renaming or swapping two is a change.
fn closure_of(files: &[(String, String)]) -> Value {
    let one = |(p, i): &(String, String)| {
        canonical::identity(&json::object(vec![
            ("path", json::string(p)),
            ("identity", json::string(i)),
        ]))
    };
    set_digest(files.iter().map(one).collect())
}

/// The site's tools that a check of this binding is given, in the site's order: those
/// the provider's manifest names, less each one that a constraint rules out, the
/// provider's own or the project's (decision 0092). What did so goes to `ruled_out`.
fn tools_given(
    input: &Input,
    binding: &str,
    manifest: &Value,
    declared: &[(String, String)],
    ruled_out: &mut Vec<Value>,
) -> Vec<Value> {
    let mut given = Vec::new();
    for tool in input.tools.array() {
        let (name, version) = (tool.get("name").str(), tool.get("version").str());
        let named = |t: &&Value| t.text("name") == Some(name);
        let entries: Vec<&Value> = manifest.get("tools").array().iter().filter(named).collect();
        if entries.is_empty() {
            continue; // pinned for another provider, so it changes no key of this one
        }
        // A tool that stands in the project has no version of its own (decision 0088).
        let provider = entries
            .iter()
            .filter(|t| t.opt("in_project").is_none())
            .filter_map(|t| t.text("constraint"))
            .map(|constraint| (constraint, "provider"));
        let project = declared
            .iter()
            .filter(|(n, _)| n == name)
            .map(|(_, constraint)| (constraint.as_str(), "project"));
        let against: Vec<Value> = provider
            .chain(project)
            .filter(|(constraint, _)| !versions::accepts(constraint, version))
            .map(|(constraint, by)| {
                json::object(vec![
                    ("binding", json::string(binding)),
                    ("tool", json::string(name)),
                    ("version", json::string(version)),
                    ("constraint", json::string(constraint)),
                    ("by", json::string(by)),
                ])
            })
            .collect();
        if against.is_empty() {
            given.push(tool.clone());
        }
        ruled_out.extend(against);
    }
    given
}

/// Steps 5 and 6. With `keep` (the run command), the session of a binding
/// that lists a capability to check with stays open, and what each check is
/// started with is kept; without it (the status command), every session is ended
/// as soon as its answer is read, before the answer is judged.
fn obligations(
    input: &Input,
    project: &Project,
    claims: &[(String, Vec<(String, String)>)],
    keep: bool,
    granted: &mut Vec<Value>,
) -> Step<Obligations> {
    let mut out = Obligations {
        found: Vec::new(),
        listed: Vec::new(),
        not_checkable: Vec::new(),
        refused: Vec::new(),
        not_given: Vec::new(),
        kept: Vec::new(),
        checks: Vec::new(),
    };
    // Planted defects whose check their own binding rejects: name, check, binding.
    let mut without_check: Vec<(String, String, String)> = Vec::new();
    for binding in listing(&project.bindings, "obligation.enumerate") {
        let files: &[(String, String)] = claims
            .iter()
            .find(|(n, _)| *n == binding.name)
            .map_or(&[], |(_, f)| f);
        let body = json::object(vec![
            ("binding", json::string(&binding.name)),
            ("definitions", Value::Array(vec![])),
            ("files", file_refs(files)),
        ]);
        // A session kept here is closed when it is dropped, on every refusal below.
        let checked = status::checking().into_iter().any(|capability| binding.serves(capability));
        let (answer, manifest, session) = if keep && checked {
            let (answer, s) = consult_and_keep(input, binding, "obligation.enumerate", body, granted)?;
            (answer, s.manifest.clone(), Some(s))
        } else {
            let (answer, manifest) = consult(input, binding, "obligation.enumerate", body, granted)?;
            (answer, manifest, None)
        };
        let bad = |why: &str| stop("bad-answer", format!("binding {}: {why}", binding.name));
        // Each rule over every obligation of the answer before the next rule.
        let items = match list(answer.opt("obligations")) {
            Some(items) => items,
            None => return bad("obligations is not a list"),
        };
        let rejected = match answer.opt("rejected") {
            None => &[][..],
            Some(r) => match list(Some(r)) {
                Some(r)
                    if r.iter()
                        .all(|x| is_object(Some(x)) && x.text("name").is_some()) =>
                {
                    r
                }
                _ => return bad("rejected is not a list of objects each with a string name"),
            },
        };
        if !items.iter().all(obligation_shaped) {
            return bad("an obligation does not have the shape the contract gives");
        }
        // Decision 0100.
        if let Some(o) = items.iter().find(|o| !host::mapping_fits_the_kind(o)) {
            let (name, kind) = (o.get("name").str(), o.get("kind").str());
            return bad(&format!(
                "{name} is of the kind `{kind}`. An obligation names at least one file in `mapping` if it is a `conformance` check, and has no such field otherwise"
            ));
        }
        // Decision 0102.
        let unclear = |o: &&Value| o.text("expect") != Some(if o.opt("defect_of").is_some() { "violated" } else { "holds" });
        if let Some(o) = items.iter().find(unclear) {
            let (name, expect) = (o.get("name").str(), o.get("expect").str());
            return bad(&format!("{name} expects `{expect}`. It must be `violated` with a `defect_of`, and `holds` without one"));
        }
        let known: BTreeMap<&str, &str> = files
            .iter()
            .map(|(p, i)| (p.as_str(), i.as_str()))
            .collect();
        let with_identity = |p: String| known.get(p.as_str()).map(|i| (p.clone(), (*i).to_owned()));
        // Without `inputs` its check may read every file the request listed (decision 0086).
        let every: Files = Files::new(files.to_vec());
        let mut read: Vec<Files> = Vec::with_capacity(items.len());
        for o in items {
            let inputs = match o.opt("inputs") {
                None => Some(every.clone()),
                given => strings(given)
                    .filter(|i| sorted_once(i))
                    .and_then(|i| i.into_iter().map(with_identity).collect::<Option<_>>())
                    .map(Files::new),
            };
            match inputs {
                Some(inputs) => read.push(inputs),
                None => {
                    let name = o.get("name").str();
                    return stop("bad-inputs", format!("{name}: `inputs` is no sorted list of files that its binding claims, or holds one twice"));
                }
            }
        }
        // Decision 0100.
        for (o, inputs) in items.iter().zip(&read) {
            if let Some(fault) = host::fault_of_lists(o, &lists_of(o, inputs)) {
                return stop("bad-inputs", format!("{}: {fault}", o.get("name").str()));
            }
        }
        for (o, inputs) in items.iter().zip(&read) {
            let given = |p: &String| inputs.binary_search_by(|(q, _)| order(q, p)).is_ok();
            if !host::lists_of(o).iter().all(|(_, files)| files.iter().all(given)) {
                return stop("unknown-file", o.get("name").str().to_owned());
            }
        }
        // Decision 0102: a planted defect is of another obligation of this answer. If the
        // answer rejects that one, the defect shows nothing.
        let names: BTreeSet<&str> = items.iter().map(|o| o.get("name").str()).collect();
        let rejected_names: BTreeSet<&str> = rejected.iter().map(|r| r.get("name").str()).collect();
        for o in items {
            let (name, by) = (o.get("name").str(), &binding.name);
            let of = match o.text("defect_of") {
                Some(of) if !names.contains(of) => of,
                _ => continue,
            };
            if !rejected_names.contains(of) {
                return stop("unknown-obligation", format!("{name} is a planted defect of {of}, and binding {by} gives no such check"));
            }
            without_check.push((name.to_owned(), of.to_owned(), by.clone()));
        }
        let provider = input.provider(&binding.provider).map_or("", |p| &p.code);
        // As a check is started with them, and without their versions, as a key holds them.
        let given = tools_given(input, &binding.name, &manifest, &project.tools, &mut out.not_given);
        let tools = Value::Array(given.iter().map(|t| fields_of(t, &["name", "digest"])).collect());
        let given = Value::Array(given);
        let version = format!(
            "{}+{}+{}",
            manifest.get("version").str(),
            provider,
            input.runner
        );
        // The files' contents alone, for `specified_by` and `targets`.
        let contents = |paths: &[String]| {
            set_digest(paths.iter().filter_map(|p| known.get(p.as_str())).map(|i| (*i).to_owned()).collect())
        };
        let mut every_closure = None; // worked out once, for all that may read every file
        for (o, inputs) in items.iter().zip(&read) {
            let name = o.get("name").str();
            if let Some((first, _)) = out.listed.iter().find(|(_, n)| n == name) {
                let by = if *first == binding.name {
                    format!("twice by {first}")
                } else {
                    format!("by {first} and by {}", binding.name)
                };
                return stop("duplicate-obligation", format!("{name} is given {by}"));
            }
            let closure = if Files::ptr_eq(inputs, &every) {
                every_closure.get_or_insert_with(|| closure_of(&every)).clone()
            } else {
                closure_of(inputs)
            };
            // A planted defect's key also says whose check it must break (decision 0102).
            let mut question = vec![("binding", json::string(&binding.name)), ("name", json::string(name))];
            question.extend(o.text("defect_of").map(|of| ("defect_of", json::string(of))));
            // The key of a conformance check names each file in its role, so two files with the same text can't change
            // places unseen (decision 0100, rule 5).
            let compares = status::compares(o);
            let lists = lists_of(o, inputs);
            let in_its_role = |paths: &[String]| {
                if compares {
                    closure_of(&paths.iter().cloned().filter_map(with_identity).collect::<Vec<_>>())
                } else {
                    contents(paths)
                }
            };
            let mut read: Vec<(&str, Value)> = lists.iter().map(|(role, files)| (*role, in_its_role(files))).collect();
            read.extend([
                ("closure", closure),
                ("tools", tools.clone()),
                ("config", json::string(&canonical::identity(o.get("config")))),
                ("expect", o.get("expect").clone()),
            ]);
            let preimage = json::object(vec![
                (
                    "obligation",
                    json::string(&canonical::identity(&json::object(question))),
                ),
                ("kind", o.get("kind").clone()),
                ("inputs", json::object(read)),
                (
                    "provider",
                    json::object(vec![
                        ("name", manifest.get("name").clone()),
                        ("version", json::string(&version)),
                        ("protocol", manifest.get("protocol").clone()),
                    ]),
                ),
            ]);
            if keep {
                out.checks.push(Checkable {
                    binding: binding.name.clone(),
                    name: name.to_owned(),
                    obligation: as_checked(o, &binding.name, inputs),
                    inputs: inputs.clone(),
                    tools: given.clone(),
                    platform: input.platform_given.clone(),
                    preimage: preimage.clone(),
                });
            }
            // Decision 0055 rule 4: a planted defect names the obligation it guards, and
            // the status rules read it from what is judged.
            let mut found = vec![("preimage", preimage)];
            if let Some(defect_of) = o.text("defect_of") {
                found.push(("defect_of", json::string(defect_of)));
            }
            // Decision 0100 rule 8: which code was compared with which specification, and through what. The key has only
            // digests of these.
            if compares {
                found.extend(lists.iter().map(|(role, files)| (*role, texts(files))));
            }
            out.found.push((name.to_owned(), json::object(found)));
            out.listed.push((binding.name.clone(), name.to_owned()));
        }
        out.not_checkable
            .extend(rejected.iter().map(|r| r.get("name").str().to_owned()));
        // Decision 0082 rule 1: the provider's own words, unchanged. Nothing here reads them.
        out.refused.extend(rejected.iter().map(|r| {
            let mut why = vec![
                ("binding", json::string(&binding.name)),
                ("name", r.get("name").clone()),
            ];
            why.extend(
                ["code", "detail"]
                    .into_iter()
                    .filter_map(|key| r.text(key).map(|words| (key, json::string(words)))),
            );
            json::object(why)
        }));
        if let Some(session) = session {
            // `greet` has read the manifest with `host::manifest`, so it has this shape.
            let (declared, strengths) = host::manifest(&json::object(vec![(
                "manifest",
                session.manifest.clone(),
            )]))
            .unwrap_or_default();
            out.kept.push(Kept {
                binding: binding.name.clone(),
                checks_under: checks_under(binding, &session.manifest),
                declared,
                strengths,
                session,
            });
        }
    }
    for (name, of, by) in &without_check {
        if let Some((giver, _)) = out.listed.iter().find(|(_, given)| given == of) {
            let why = format!("{name} is a planted defect of {of}, which binding {by} rejects and binding {giver} gives");
            return stop("unknown-obligation", why);
        }
    }
    // From one planted defect to the next, the names must come to a check (decision 0102).
    let planted: BTreeMap<&str, &str> = out
        .found
        .iter()
        .filter_map(|(name, o)| Some((name.as_str(), o.text("defect_of")?)))
        .collect();
    let mut settled: BTreeSet<&str> = BTreeSet::new();
    for (first, _) in &out.found {
        let mut walk = BTreeSet::new();
        let mut name = first.as_str();
        while let Some(next) = planted.get(name).filter(|_| !settled.contains(name)) {
            if !walk.insert(name) {
                let why = format!("following `defect_of` from {name} leads back to it, and never to a check");
                return stop("unknown-obligation", why);
            }
            name = next;
        }
        settled.append(&mut walk);
    }
    // A planted defect is about the same thing as the check it is planted in. Nobody knows what one is about that its
    // provider rejects (decision 0099).
    let kinds: BTreeMap<&str, &str> =
        out.found.iter().filter_map(|(name, o)| Some((name.as_str(), o.get("preimage").text("kind")?))).collect();
    for (name, _) in &out.found {
        let kind = kinds[name.as_str()];
        let Some((of, its)) = planted.get(name.as_str()).and_then(|of| Some((of, *kinds.get(of)?))) else { continue };
        if its != kind {
            let why = format!("{name} is of the kind `{kind}`, and {of}, in which it is planted, is of the kind `{its}`");
            return stop("bad-answer", why);
        }
    }
    out.listed
        .sort_by(|a, b| order(&a.0, &b.0).then_with(|| order(&a.1, &b.1)));
    out.not_checkable = sort_set(std::mem::take(&mut out.not_checkable));
    Ok(out)
}

// Step 7. Intents.

fn person(v: Option<&Value>) -> bool {
    is_object(v) && v.is_some_and(|p| p.text("id").is_some())
}
/// Read declared sample plans, keyed by the globally unique obligation name.
fn varying_links(links: &[Value]) -> Option<Vec<(String, Value)>> {
    let mut varying = BTreeMap::new();
    for link in links {
        let binding = link.text("binding")?;
        let name = link.text("obligation")?;
        let Some(plan) = link.opt("varying") else {
            continue;
        };
        let (runs, agree) = varying::declaration(plan)?;
        let declaration = (binding, runs, agree);
        if varying.insert(name, declaration).is_some_and(|prior| prior != declaration) {
            return None;
        }
    }
    Some(varying.into_iter().map(|(name, (binding, runs, agree))| {
        (name.to_owned(), json::object(vec![
            ("binding", json::string(binding)), ("runs", Value::Number(runs)), ("agree", Value::Number(agree)),
        ]))
    }).collect())
}
/// The links that a criterion declares not applicable (decision 0099): at least one, each of them known and there once.
fn is_declaration(links: &Value) -> bool {
    let known = |links: &[String]| links.iter().all(|link| status::LINKS.contains(&link.as_str()));
    let once = |links: &[String]| (1..links.len()).all(|k| !links[..k].contains(&links[k]));
    strings(Some(links)).is_some_and(|links| !links.is_empty() && known(&links) && once(&links))
}
fn criterion_shaped(c: &Value) -> bool {
    is_object(Some(c))
        && named(c, "id")
        && c.text("statement").is_some()
        && c.text("gate").is_some()
        && list(c.opt("links")).is_some_and(|links| varying_links(links).is_some())
        && scoped_links_shaped(c)
        && c.opt("not_applicable").is_none_or(is_declaration)
}
/// Decision 0048: a scoped criterion maps project names to distinct patterns, and each of its links names the
/// authored patterns it matched, all from those scopes. A criterion without scopes carries no link patterns.
/// Decision 0082: only it may name the authored patterns that matched nothing; for a scoped one the links say it already.
fn scoped_links_shaped(c: &Value) -> bool {
    let links = list(c.opt("links")).unwrap_or(&[]);
    let once = |items: &[String]| (1..items.len()).all(|k| !items[..k].contains(&items[k]));
    let distinct = |items: &[String]| !items.is_empty() && once(items);
    let Some(scopes) = c.opt("scopes") else {
        return c.opt("unmatched").is_none_or(|u| {
            strings(Some(u)).is_some_and(|p| once(&p) && p.iter().all(|x| !x.is_empty()))
        }) && !links.iter().any(|l| l.opt("patterns").is_some());
    };
    if c.opt("unmatched").is_some() {
        return false;
    }
    let Value::Object(members) = scopes else { return false };
    let mut declared: Vec<String> = Vec::new();
    for (name, patterns) in members.iter() {
        match strings(Some(patterns)) {
            Some(p) if !name.is_empty() && distinct(&p) && p.iter().all(|x| !x.is_empty()) => declared.extend(p),
            _ => return false,
        }
    }
    !members.is_empty()
        && links.iter().all(|l| {
            strings(l.opt("patterns")).is_some_and(|p| distinct(&p) && p.iter().all(|x| declared.contains(x)))
        })
}
fn intent_shaped(i: &Value) -> bool {
    is_object(Some(i))
        && named(i, "name")
        && i.text("text").is_some()
        && person(i.opt("owner"))
        && (i.opt("worker").is_none() || person(i.opt("worker")))
        && list(i.opt("children")).is_some_and(|c| {
            c.iter()
                .all(|c| matches!(c, Value::String(s) if !s.is_empty()))
        })
        && list(i.opt("criteria")).is_some_and(|c| c.iter().all(criterion_shaped))
        && i.opt("touches")
            .is_none_or(|t| strings(Some(t)).is_some_and(|refs| refs.iter().all(|r| !r.is_empty())))
}

struct IndexedDefinition {
    binding: String,
    name: String,
    files: Vec<String>,
}

fn definition_shaped(definition: &Value) -> bool {
    named(definition, "name")
        && definition.text("identity").is_some_and(|identity| {
            identity.strip_prefix("sha256:").is_some_and(|hex| {
                hex.len() == 64
                    && hex
                        .bytes()
                        .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
            })
        })
        && matches!(
            definition.text("granularity"),
            Some("file" | "module" | "definition")
        )
        && strings(definition.opt("depends_on")).is_some()
        && strings(definition.opt("files")).is_some_and(|files| !files.is_empty())
}

fn definitions(
    input: &Input,
    bindings: &[Binding],
    claims: &[(String, Vec<(String, String)>)],
    granted: &mut Vec<Value>,
) -> Step<Option<Vec<IndexedDefinition>>> {
    let selected = listing(bindings, "definition.index");
    if selected.is_empty() {
        return Ok(None);
    }
    let mut indexed = Vec::new();
    for binding in selected {
        let name = &binding.name;
        let files: &[(String, String)] = claims
            .iter()
            .find(|(b, _)| b == name)
            .map_or(&[], |(_, f)| f);
        let request = json::object(vec![
            ("binding", json::string(name)),
            ("files", file_refs(files)),
        ]);
        let (answer, _) = consult(input, binding, "definition.index", request, granted)?;
        let definitions =
            list(answer.opt("definitions")).filter(|items| items.iter().all(definition_shaped));
        let rejected = list(answer.opt("rejected"))
            .filter(|items| items.iter().all(|item| named(item, "path")));
        let (Some(definitions), Some(rejected)) = (definitions, rejected) else {
            return stop(
                "bad-answer",
                format!("binding {name}: malformed definition index"),
            );
        };
        let names: BTreeSet<_> = definitions.iter().map(|d| d.get("name").str()).collect();
        let claimed: BTreeSet<_> = files.iter().map(|(file, _)| file.as_str()).collect();
        let represented: BTreeSet<_> = definitions
            .iter()
            .flat_map(|d| d.get("files").array().iter().map(Value::str))
            .collect();
        if names.len() != definitions.len() || !represented.is_subset(&claimed) {
            return stop(
                "bad-answer",
                format!("binding {name}: duplicate definition or unclaimed file"),
            );
        }
        if !rejected.is_empty() || represented != claimed {
            return stop(
                "definition-index-incomplete",
                format!("binding {name}: some claimed files have no complete definition index"),
            );
        }
        for definition in definitions {
            indexed.push(IndexedDefinition {
                binding: name.clone(),
                name: definition.get("name").str().to_owned(),
                files: strings(definition.opt("files")).unwrap_or_default(),
            });
        }
    }
    indexed.sort_by(|a, b| order(&a.binding, &b.binding).then_with(|| order(&a.name, &b.name)));
    Ok(Some(indexed))
}

fn touch_report(
    definitions: &[IndexedDefinition],
    touches: &BTreeMap<String, Vec<String>>,
) -> Value {
    let mut unresolved: BTreeSet<(&str, &str)> = touches
        .iter()
        .flat_map(|(intent, references)| {
            references
                .iter()
                .map(move |reference| (intent.as_str(), reference.as_str()))
        })
        .collect();
    let mut collisions = Vec::new();
    for definition in definitions {
        let mut claimants = BTreeSet::new();
        for (intent, references) in touches {
            for reference in references {
                let prefix = if reference.ends_with('/') {
                    reference.clone()
                } else {
                    format!("{reference}/")
                };
                if reference == &definition.name
                    || definition
                        .files
                        .iter()
                        .any(|file| file == reference || file.starts_with(&prefix))
                {
                    claimants.insert(intent.as_str());
                    unresolved.remove(&(intent.as_str(), reference.as_str()));
                }
            }
        }
        if claimants.len() > 1 {
            let mut claimants: Vec<_> = claimants.into_iter().collect();
            claimants.sort_by(|a, b| order(a, b));
            collisions.push(json::object(vec![
                ("binding", json::string(&definition.binding)),
                ("definition", json::string(&definition.name)),
                (
                    "intents",
                    Value::Array(claimants.into_iter().map(json::string).collect()),
                ),
            ]));
        }
    }
    let mut unresolved: Vec<_> = unresolved.into_iter().collect();
    unresolved.sort_by(|a, b| order(a.0, b.0).then_with(|| order(a.1, b.1)));
    json::object(vec![
        ("collisions", Value::Array(collisions)),
        (
            "unresolved",
            Value::Array(
                unresolved
                    .into_iter()
                    .map(|(intent, reference)| {
                        json::object(vec![
                            ("intent", json::string(intent)),
                            ("reference", json::string(reference)),
                        ])
                    })
                    .collect(),
            ),
        ),
    ])
}

struct Intents {
    /// id -> the intent as status scenarios take it, sorted by id.
    judged: Vec<(String, Value)>,
    touches: BTreeMap<String, Vec<String>>,
    /// A scoped criterion has no scope for this project, or a pattern of its scope matches nothing (decision 0048).
    unknown_scope: bool,
    unresolved_scope: bool,
    /// Decision 0082 rule 2: an unscoped criterion with a check also has a pattern that matches nothing.
    unmatched: bool,
    /// Every pattern that matches no obligation of this project: {"intent", "criterion", "pattern"}.
    missing: Vec<Value>,
    /// Authored deltas, in provider and reply order. Status judges their owner acts.
    amendments: Vec<Value>,
}

/// Files their provider refused, for a person: each path, then the provider's own code and words, which nobody
/// else knows (issue 486).
fn refused_files(rejected: &[Value]) -> String {
    let told = |entry: &Value| {
        let path = entry.text("path").unwrap_or_default();
        let said: Vec<&str> = ["code", "detail"]
            .iter()
            .filter_map(|key| entry.text(key))
            .filter(|word| !word.is_empty())
            .collect();
        if said.is_empty() {
            path.to_string()
        } else {
            format!("{path} ({})", said.join(": "))
        }
    };
    rejected.iter().map(told).collect::<Vec<_>>().join(", ")
}

#[cfg(test)]
mod refused_files_tests {
    use super::*;

    /// The words tools/check_repo.py asks of the reference and the second kernel (RefusedIntentTests).
    #[test]
    fn a_refusal_keeps_what_the_provider_said() {
        let rejected = [
            json::object(vec![
                ("path", json::string("intents/1.md")),
                ("code", json::string("table-differs")),
                ("detail", json::string("the table is not what the front matter says")),
            ]),
            json::object(vec![
                ("path", json::string("intents/2.md")),
                ("code", json::string("read-more-than-one-way")),
            ]),
            json::object(vec![
                ("path", json::string("intents/3.md")),
                ("detail", json::string("no word for it")),
            ]),
            json::object(vec![("path", json::string("intents/4.md"))]),
            json::object(vec![
                ("path", json::string("intents/5.md")),
                ("code", Value::Array(vec![])),
                ("detail", json::string("")),
            ]),
        ];
        assert_eq!(
            refused_files(&rejected),
            "intents/1.md (table-differs: the table is not what the front matter says), \
             intents/2.md (read-more-than-one-way), intents/3.md (no word for it), \
             intents/4.md, intents/5.md"
        );
    }
}

fn intents(
    input: &Input,
    bindings: &[Binding],
    claims: &[(String, Vec<(String, String)>)],
    listed: &[(String, String)],
    require_touches: bool,
    project_name: Option<&str>,
    granted: &mut Vec<Value>,
) -> Step<Intents> {
    let mut answers: Vec<Value> = Vec::new();
    let mut authored = Vec::new();
    let obligations = Value::Array(
        listed
            .iter()
            .map(|(b, n)| {
                json::object(vec![
                    ("binding", json::string(b)),
                    ("name", json::string(n)),
                ])
            })
            .collect(),
    );
    for binding in listing(bindings, "intent.index") {
        let files: &[(String, String)] = claims
            .iter()
            .find(|(n, _)| *n == binding.name)
            .map_or(&[], |(_, f)| f);
        let body = json::object(vec![
            ("binding", json::string(&binding.name)),
            ("files", file_refs(files)),
            ("obligations", obligations.clone()),
        ]);
        let (answer, _) = consult(input, binding, "intent.index", body, granted)?;
        let rejected = match answer.opt("rejected") {
            None => Some(&[][..]),
            Some(r) => {
                list(Some(r)).filter(|r| r.iter().all(|x| is_object(Some(x)) && named(x, "path")))
            }
        };
        let amendments = match answer.opt("amendments") {
            None => Some(&[][..]),
            Some(value) => list(Some(value)),
        };
        let items = list(answer.opt("intents"));
        let (items, rejected, amendments) = match (items, rejected, amendments) {
            (Some(i), Some(r), Some(a)) if i.iter().all(|it| intent_shaped(it)
                && (!require_touches || it.opt("touches").is_some())) => (i, r, a),
            _ => {
                return stop(
                    "bad-answer",
                    format!(
                        "binding {}: the answer does not have the shape the contract gives",
                        binding.name
                    ),
                )
            }
        };
        if !rejected.is_empty() {
            return stop("intent-unreadable", refused_files(rejected));
        }
        answers.extend(items.iter().cloned());
        authored.extend(amendments.iter().cloned());
    }
    // Over the intents of every binding, each rule over every intent before the next.
    for i in &answers {
        let ids: Vec<&str> = i
            .get("criteria")
            .array()
            .iter()
            .map(|c| c.get("id").str())
            .collect();
        if (1..ids.len()).any(|k| ids[..k].contains(&ids[k])) {
            return stop("duplicate-criterion", i.get("name").str().to_owned());
        }
    }
    for i in &answers {
        for c in i.get("criteria").array() {
            for l in c.get("links").array() {
                let (b, o) = (l.get("binding").str(), l.get("obligation").str());
                if !listed.iter().any(|(lb, lo)| lb == b && lo == o) {
                    return stop(
                        "unknown-link",
                        format!(
                            "{} criterion {}: {b}/{o}",
                            i.get("name").str(),
                            c.get("id").str()
                        ),
                    );
                }
            }
        }
    }
    let names: Vec<&str> = answers.iter().map(|i| i.get("name").str()).collect();
    if let Some(k) = (1..names.len()).find(|&k| names[..k].contains(&names[k])) {
        return stop("duplicate-intent", names[k].to_owned());
    }
    let children = |i: &Value| sort_set(strings(i.opt("children")).unwrap_or_default());
    let mut parent: Vec<(String, String)> = Vec::new();
    for i in &answers {
        for child in children(i) {
            if parent.iter().any(|(c, _)| *c == child) {
                return stop("two-parents", child);
            }
            parent.push((child, i.get("name").str().to_owned()));
        }
    }
    let parent_of = |n: &str| parent.iter().find(|(c, _)| c == n).map(|(_, p)| p.as_str());
    for name in &names {
        let mut seen = vec![*name];
        let mut here = *name;
        while let Some(p) = parent_of(here) {
            if seen.contains(&p) {
                return stop("intent-cycle", (*name).to_owned());
            }
            seen.push(p);
            here = p;
        }
    }
    let (unknown_scope, unresolved_scope) = (std::cell::Cell::new(false), std::cell::Cell::new(false));
    let (unmatched, missing) = (std::cell::Cell::new(false), std::cell::RefCell::new(Vec::new()));
    let judged = answers
        .iter()
        .map(|i| {
            let criteria = i
                .get("criteria")
                .array()
                .iter()
                .map(|c| {
                    // Decision 0048: only the judged project's scope earns credit, and every pattern in it must resolve.
                    let all_links = c.get("links").array();
                    let scopes = c.opt("scopes");
                    let mut lost = strings(c.opt("unmatched")).unwrap_or_default();
                    if !lost.is_empty() && !all_links.is_empty() {
                        unmatched.set(true);
                    }
                    let active: Option<Vec<String>> = scopes.and_then(|s| match (s, project_name) {
                        (Value::Object(members), Some(name)) => members.iter().find(|(k, _)| k == name).and_then(|(_, p)| strings(Some(p))),
                        _ => None,
                    });
                    let links: Vec<&Value> = match (scopes, &active) {
                        (None, _) => all_links.iter().collect(),
                        (Some(_), None) => {
                            unknown_scope.set(true);
                            Vec::new()
                        }
                        (Some(_), Some(active)) => {
                            let matched = |l: &Value| strings(l.opt("patterns")).unwrap_or_default();
                            lost = active.iter().filter(|p| !all_links.iter().any(|l| matched(l).contains(p))).cloned().collect();
                            if !lost.is_empty() {
                                unresolved_scope.set(true);
                            }
                            all_links.iter().filter(|l| matched(l).iter().any(|p| active.contains(p))).collect()
                        }
                    };
                    missing.borrow_mut().extend(lost.iter().map(|pattern| {
                        json::object(vec![
                            ("intent", i.get("name").clone()),
                            ("criterion", c.get("id").clone()),
                            ("pattern", json::string(pattern)),
                        ])
                    }));
                    let checked_by = sort_set(
                        links
                            .iter()
                            .map(|l| l.get("obligation").str().to_owned())
                            .collect(),
                    );
                    let mut fields = vec![
                        ("words", c.get("statement").clone()),
                        ("gate", c.get("gate").clone()),
                        ("checked_by", texts(&checked_by)),
                    ];
                    fields.extend(["condition", "limit_days"].into_iter().filter_map(|key| c.opt(key).map(|value| (key, value.clone()))));
                    let kept: Vec<Value> = links.iter().map(|l| (*l).clone()).collect();
                    let varying = varying_links(&kept).expect("validated intent links");
                    if !varying.is_empty() {
                        fields.push(("varying", sorted_object(varying)));
                    }
                    // Issue 249: carried into the baseline the owner confirms, each distinct
                    // member once, sorted by its canonical text. Decision 0099 says what one of them changes.
                    if let Some(Value::Array(declared)) = c.opt("not_applicable") {
                        fields.push(("not_applicable", canonical_set(declared)));
                    }
                    if let Some(Value::Object(members)) = scopes {
                        fields.push(("configuration", json::string(project_name.unwrap_or(""))));
                        fields.push(("scopes", sorted_object(members.iter().map(|(name, p)| {
                            (name.clone(), texts(&sort_set(strings(Some(p)).unwrap_or_default())))
                        }).collect())));
                    }
                    (c.get("id").str().to_owned(), json::object(fields))
                })
                .collect();
            let worker = i.opt("worker").and_then(|w| w.text("id")).unwrap_or("");
            (
                i.get("name").str().to_owned(),
                json::object(vec![
                    ("owner", i.get("owner").get("id").clone()),
                    ("worker", json::string(worker)),
                    ("children", texts(&children(i))),
                    ("words", i.get("text").clone()),
                    ("criteria", sorted_object(criteria)),
                ]),
            )
        })
        .collect();
    let mut judged: Vec<(String, Value)> = judged;
    judged.sort_by(|a, b| order(&a.0, &b.0));
    let touches = answers.iter().map(|intent| {
        (intent.get("name").str().to_owned(), strings(intent.opt("touches")).unwrap_or_default())
    }).collect();
    Ok(Intents {
        judged,
        touches,
        unknown_scope: unknown_scope.get(),
        unresolved_scope: unresolved_scope.get(),
        unmatched: unmatched.get(),
        missing: missing.into_inner(),
        amendments: authored,
    })
}

// Step 8. Ledgers.

#[derive(PartialEq)]
enum Where {
    Present,
    /// Nothing there, and every folder on the way could be entered.
    Absent,
    /// A link to nothing at some step, a folder on the way that cannot be
    /// entered, or anything else in the way: never read as no entries.
    Unreadable,
}
fn ledger_state(root: &Path, rel: &str) -> Where {
    let mut here = root.to_path_buf();
    for part in rel.split('/') {
        here.push(part);
        match fs::metadata(&here) {
            Ok(_) => {}
            Err(e) if e.kind() == ErrorKind::NotFound => {
                return match fs::symlink_metadata(&here) {
                    Err(e) if e.kind() == ErrorKind::NotFound => Where::Absent,
                    _ => Where::Unreadable,
                }
            }
            Err(_) => return Where::Unreadable,
        }
    }
    Where::Present
}

/// Whether two paths are one file, as the operating system identifies files.
#[cfg(unix)]
fn same_file(a: &Path, b: &Path) -> bool {
    use std::os::unix::fs::MetadataExt;
    match (fs::metadata(a), fs::metadata(b)) {
        (Ok(a), Ok(b)) => a.dev() == b.dev() && a.ino() == b.ino(),
        _ => false,
    }
}
/// Whether the handles identify the same file on Windows.
#[cfg(windows)]
fn same_file(a: &Path, b: &Path) -> bool {
    file_id::same(a, b).unwrap_or_else(|| {
        match (fs::canonicalize(a), fs::canonicalize(b)) {
            (Ok(a), Ok(b)) => a == b,
            _ => false,
        }
    })
}

#[cfg(windows)]
#[allow(unsafe_code)]
mod file_id {
    use std::fs::{File, OpenOptions};
    use std::os::windows::fs::OpenOptionsExt;
    use std::os::windows::io::AsRawHandle;
    use std::path::Path;

    const FILE_FLAG_BACKUP_SEMANTICS: u32 = 0x0200_0000;
    const FILE_ID_INFO: i32 = 18;

    #[repr(C)]
    #[derive(PartialEq, Eq)]
    struct FileIdInfo {
        volume: u64,
        file: [u8; 16],
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn GetFileInformationByHandleEx(
            file: *mut std::ffi::c_void,
            class: i32,
            info: *mut std::ffi::c_void,
            size: u32,
        ) -> i32;
    }

    fn id(file: &File) -> Option<FileIdInfo> {
        let mut info = FileIdInfo { volume: 0, file: [0; 16] };
        // SAFETY: file owns the live handle and info holds writable storage of
        // the documented FILE_ID_INFO layout and size for the duration of the call.
        let ok = unsafe {
            GetFileInformationByHandleEx(
                file.as_raw_handle(),
                FILE_ID_INFO,
                (&mut info as *mut FileIdInfo).cast(),
                std::mem::size_of::<FileIdInfo>() as u32,
            )
        };
        (ok != 0).then_some(info)
    }

    pub fn same(a: &Path, b: &Path) -> Option<bool> {
        let open = |path: &Path| {
            OpenOptions::new()
                .access_mode(0)
                .custom_flags(FILE_FLAG_BACKUP_SEMANTICS)
                .open(path)
                .ok()
        };
        // Keep both handles open for the entire comparison.
        let (a, b) = (open(a)?, open(b)?);
        Some(id(&a)? == id(&b)?)
    }
}

/// Without a file index in the standard library, the same file is the same
/// path once every link is resolved. A hard link is not recognised.
#[cfg(not(any(unix, windows)))]
fn same_file(a: &Path, b: &Path) -> bool {
    match (fs::canonicalize(a), fs::canonicalize(b)) {
        (Ok(a), Ok(b)) => a == b,
        _ => false,
    }
}

struct Read {
    entries: Vec<Value>,
    torn: bool,
    absent: bool,
}
fn read_ledger(root: &Path, rel: &str) -> Step<Read> {
    match ledger_state(root, rel) {
        Where::Unreadable => {
            return stop(
                "unreadable-file",
                format!("{rel}: a link to nothing or a folder that cannot be entered on the way"),
            )
        }
        Where::Absent => {
            return Ok(Read {
                entries: vec![],
                torn: false,
                absent: true,
            })
        }
        Where::Present => {}
    }
    let path = root.join(rel);
    match fs::metadata(&path) {
        Ok(m) if m.is_file() => {}
        Ok(_) => return stop("corrupt-ledger", format!("{rel} is not a file")),
        Err(e) => return stop("unreadable-file", format!("{rel}: {e}")),
    }
    // Read as `ledger-read` reads: strictly, as the ledger format requires.
    let path_text = match path.to_str() {
        Some(t) => t,
        None => {
            return stop(
                "unreadable-file",
                format!("{rel}: a path that is not UTF-8"),
            )
        }
    };
    let read = match ledger::read(&json::object(vec![("ledger", json::string(path_text))])) {
        Ok(r) => r,
        Err(e) => return stop("unreadable-file", format!("{rel}: {e}")),
    };
    match (read.opt("entries"), read.opt("torn"), read.opt("at")) {
        (Some(Value::Array(entries)), Some(Value::Bool(torn)), _) => Ok(Read {
            entries: entries.clone(),
            torn: *torn,
            absent: false,
        }),
        (_, _, at) => stop(
            "corrupt-ledger",
            format!("{rel}, line {}", at.map_or_else(String::new, json::encode)),
        ),
    }
}

struct Ledgers {
    /// The entries read, in order: acts from the owner's ledger, then everything else from the others.
    entries: Vec<Value>,
    torn: bool,
    /// Ledgers the site names, not the owner's, that do not exist.
    absent: bool,
}
fn ledgers(input: &Input) -> Step<Ledgers> {
    let root = &input.root;
    let owner = &input.owner_ledger;
    if link_on_the_way(root, owner) {
        return stop("owner-ledger-link", owner.clone());
    }
    let state = ledger_state(root, owner);
    if state == Where::Unreadable {
        return stop(
            "unreadable-file",
            format!("{owner}: a folder on its way cannot be entered"),
        );
    }
    if state == Where::Present && !fs::metadata(root.join(owner)).is_ok_and(|m| m.is_file()) {
        return stop(
            "owner-ledger-link",
            format!("{owner} is not a regular file"),
        );
    }
    let mut sources: Vec<(&str, bool)> = Vec::new();
    let mut seen: Vec<PathBuf> = Vec::new();
    if state == Where::Present {
        sources.push((owner, true));
        seen.push(root.join(owner));
    }
    // A file already read, the owner's ledger included, however its path is spelt, is not read again.
    for rel in &input.ledgers {
        let path = root.join(rel);
        let present = ledger_state(root, rel) == Where::Present;
        if present && seen.iter().any(|s| same_file(&path, s)) {
            continue;
        }
        sources.push((rel, false));
        if present {
            seen.push(path);
        }
    }
    let mut out = Ledgers {
        entries: Vec::new(),
        torn: false,
        absent: false,
    };
    for (rel, is_owner) in sources {
        let read = read_ledger(root, rel)?;
        out.absent |= read.absent && !is_owner;
        out.torn |= read.torn;
        // Owner acts and delivery times come from the owner's ledger alone.
        out.entries.extend(
            read.entries
                .into_iter()
                .filter(|e| matches!(e.text("kind"), Some("act" | "delivery")) == is_owner),
        );
    }
    Ok(out)
}

// Step 11. Coverage.

fn coverage(intents: &[(String, Value)], floor: i64, report: &Value) -> Value {
    let floor = floor.max(1);
    let children = |name: &str| -> Vec<String> {
        intents
            .iter()
            .find(|(n, _)| n == name)
            .and_then(|(_, i)| strings(i.opt("children")))
            .unwrap_or_default()
    };
    let parent_of = |name: &str| -> Option<&str> {
        intents
            .iter()
            .find(|(_, i)| children_of(i).iter().any(|c| c == name))
            .map(|(n, _)| n.as_str())
    };
    let root_of = |name: &str| -> String {
        let mut here = name;
        while let Some(p) = parent_of(here) {
            here = p;
        }
        here.to_owned()
    };
    let gates = report.get("intents");
    let below = |name: &str| gates.opt(name).map_or(0, |intent| intent.get("gates").get("hard").number());
    let own = |name: &str| {
        let unique: BTreeSet<_> = children(name).into_iter().collect();
        below(name) - unique.iter().map(|child| below(child)).sum::<i64>()
    };
    let mut each = Vec::new();
    let mut thinnest: Vec<(String, (String, i64))> = Vec::new();
    for (name, _) in intents {
        let root = root_of(name);
        let subtree = below(name);
        let tree = below(&root);
        each.push((
            name.clone(),
            json::object(vec![
                ("own_hard", Value::Number(own(name))),
                ("subtree_hard", Value::Number(subtree)),
                ("root", json::string(&root)),
                ("tree_hard", Value::Number(tree)),
                ("floor", Value::Number(floor)),
                (
                    "floor_met_only_over_tree",
                    Value::Bool(*name != root && subtree < floor && tree >= floor),
                ),
            ]),
        ));
        // `intents` is sorted, so the first on a tie is kept.
        match thinnest.iter_mut().find(|(r, _)| *r == root) {
            Some((_, best)) if own(name) < best.1 => *best = (name.clone(), own(name)),
            Some(_) => {}
            None => thinnest.push((root, (name.clone(), own(name)))),
        }
    }
    json::object(vec![
        ("intents", sorted_object(each)),
        (
            "thinnest",
            sorted_object(
                thinnest
                    .into_iter()
                    .map(|(r, (n, _))| (r, json::string(&n)))
                    .collect(),
            ),
        ),
    ])
}
fn children_of(i: &Value) -> Vec<String> {
    strings(i.opt("children")).unwrap_or_default()
}

// The whole command.

/// What the status command reads of a project and judges, steps 2 to 10. The
/// run command plans from the same, so the two read a project one way.
struct Snapshot {
    not_served: Vec<(String, String)>,
    obligations: Obligations,
    /// What each provider that was asked takes for granted in all its results (decision 0093).
    granted: Vec<Value>,
    intents: Intents,
    touch_collisions: Option<Value>,
    read: Ledgers,
    /// J, the status scenario of step 10.
    judged: Value,
    /// The last result the status rules give for J.
    report: Value,
}

/// Steps 2 to 10, on an input step 1 has read. `keep` is for the run command
/// (see `obligations`); the status command passes false.
fn snapshot(input: &Input, keep: bool) -> Step<Snapshot> {
    let root = &input.root;
    // Step 2.
    if !plain_file(root, &input.project) {
        return stop(
            "bad-project",
            "the project file is not a regular file reached without a link",
        );
    }
    let project = match fs::read(root.join(&input.project)) {
        Ok(p) => p,
        Err(e) => return stop("unreadable-file", format!("{}: {e}", input.project)),
    };
    let project = read_project(&project)?;
    let bindings = &project.bindings;
    // Step 3.
    let mut not_served: Vec<(String, String)> = bindings
        .iter()
        .flat_map(|b| {
            b.capabilities
                .iter()
                .filter(|c| !SERVED.contains(&c.as_str()))
                .map(|c| (b.name.clone(), c.clone()))
        })
        .collect();
    not_served.sort_by(|a, b| order(&a.0, &b.0).then_with(|| order(&a.1, &b.1)));
    not_served.dedup();
    let served: Vec<&Binding> = bindings
        .iter()
        .filter(|b| SERVED.iter().any(|c| b.serves(c)))
        .collect();
    if let Some(b) = served
        .iter()
        .find(|b| input.provider(&b.provider).is_none())
    {
        return stop("no-provider", format!("binding {}: {}", b.name, b.provider));
    }
    // Step 4. First every served binding's files are claimed, then overlaps are looked for.
    let mut claims: Vec<(String, Vec<(String, String)>)> = Vec::new();
    if !served.is_empty() {
        let files = regular_files(root)?;
        for b in &served {
            claims.push((b.name.clone(), claimed(&files, &b.patterns)?));
        }
    }
    for capability in SERVED.into_iter().filter(|c| *c != SHARED) {
        let mut owners: Vec<(&str, &str)> = Vec::new();
        for (b, (name, files)) in served.iter().zip(&claims) {
            if !b.serves(capability) {
                continue;
            }
            for (path, _) in files {
                if let Some((_, other)) = owners.iter().find(|(p, _)| p == path) {
                    return stop(
                        "overlapping-bindings",
                        format!("{path} is claimed by {other} and {name} for {capability}"),
                    );
                }
                owners.push((path, name));
            }
        }
    }
    let mut granted = Vec::new();
    let definitions = definitions(input, bindings, &claims, &mut granted)?;
    // Steps 5 and 6.
    let mut obligations = obligations(input, &project, &claims, keep, &mut granted)?;
    // Step 7.
    let intents = intents(
        input,
        bindings,
        &claims,
        &obligations.listed,
        definitions.is_some(),
        project.name.as_deref(),
        &mut granted,
    )?;
    let touch_collisions = definitions.as_ref().map(|index| touch_report(index, &intents.touches));
    // Step 8.
    let read = ledgers(input)?;
    // Step 9.
    let mut policy_fields = vec![
        ("min_hard_gates", Value::Number(input.min_hard_gates.max(1))),
        ("required", texts(&input.required)),
        ("trusted_writers", Value::Array(vec![])),
        ("floors", input.floors.clone()),
        ("attestors", Value::Object(vec![])),
        ("makes", Value::Array(vec![])),
    ];
    policy_fields.extend(input.varying_policy.iter().cloned().map(|value| ("varying", value)));
    policy_fields.extend(input.max_deferred_days.map(|days| ("max_deferred_days", Value::Number(days))));
    policy_fields.extend(input.deferred_observation_source.iter().cloned()
        .map(|value| ("deferred_observation_source", value)));
    policy_fields.extend(input.non_vacuity.iter().cloned().map(|value| ("non_vacuity", value)));
    policy_fields.extend(input.min_isolation.iter().cloned().map(|value| ("min_isolation", value)));
    policy_fields.extend(input.min_shown.iter().cloned().map(|value| ("min_shown", value)));
    let policy = json::object(policy_fields);
    // Step 10.
    let steps = steps_of(&read.entries);
    let mut fields = vec![
        ("kind", json::string("status")),
        ("name", json::string("this-project")),
        (
            "self",
            json::object(vec![
                ("writer", json::string(&input.writer)),
                ("platform", json::string(&input.platform)),
            ]),
        ),
        ("policy", policy),
        // Moved, not copied: nothing reads `found` after J is made.
        ("obligations", sorted_object(std::mem::take(&mut obligations.found))),
        ("intents", sorted_object(intents.judged.clone())),
        ("steps", steps),
    ];
    fields.extend(input.as_of.map(|seconds| ("as_of", Value::Number(seconds))));
    if !intents.amendments.is_empty() {
        fields.push(("amendments", Value::Array(intents.amendments.clone())));
    }
    let judged = json::object(fields);
    // The report is what the status rules give for J, and nothing else.
    let report = final_report(&judged)?;
    Ok(Snapshot {
        not_served,
        obligations,
        granted,
        intents,
        touch_collisions,
        read,
        judged,
        report,
    })
}

/// Step 10 provides a final result even when the ledger is empty.
fn final_report(judged: &Value) -> Step<Value> {
    match status::last(judged) {
        Ok(Some(report)) => Ok(report),
        // The judged policy's floor is a whole number by construction, so an
        // error here is as unavailable as no report at all.
        _ => stop("status-unavailable", "the judged project produced no final report"),
    }
}

/// The steps of J (step 10): one `append` for each entry read, in order, and
/// then one step that names nothing, so a project with an empty ledger has a
/// report too.
fn steps_of(entries: &[Value]) -> Value {
    let mut steps: Vec<Value> = entries
        .iter()
        .map(|e| {
            json::object(vec![(
                "do",
                json::object(vec![(
                    "append",
                    json::object(vec![
                        ("kind", e.get("kind").clone()),
                        ("body", e.get("body").clone()),
                    ]),
                )]),
            )])
        })
        .collect();
    steps.push(json::object(vec![(
        "do",
        json::object(vec![(
            "set_gate",
            json::object(vec![
                ("intent", json::string("")),
                ("criterion", json::string("")),
                ("to", json::string("hard")),
            ]),
        )]),
    )]));
    Value::Array(steps)
}

fn run(raw: &[u8]) -> Step<Value> {
    // Step 1.
    let input = read_input(raw)?;
    let snapshot = snapshot(&input, false)?;
    Ok(output(&input, snapshot))
}

fn required_tree_has_undefined_child(required: &[String], intents: &[(String, Value)]) -> bool {
    let children: BTreeMap<_, _> = intents
        .iter()
        .map(|(name, intent)| (name.as_str(), children_of(intent)))
        .collect();
    let mut seen = BTreeSet::new();
    let mut todo: Vec<&str> = required
        .iter()
        .map(String::as_str)
        .filter(|name| children.contains_key(name))
        .collect();
    while let Some(name) = todo.pop() {
        if seen.insert(name) {
            let Some(next) = children.get(name) else {
                return true;
            };
            todo.extend(next.iter().map(String::as_str));
        }
    }
    false
}

/// The line a policy names as its reference when it leaves `reference` out (protocol/policy.schema.json).
const DEFAULT_REFERENCE: &str = "main";

/// Decision 0055 rule 1: the policy was not compared, for real, with the reference on the line it names: the
/// site read its reference from another line or names none, or the comparison is unavailable, whether the
/// reference identity is null or not given at all.
fn not_compared(input: &Input) -> bool {
    input.reference_line.as_deref() != Some(input.policy_reference.as_str())
        || input
            .policy_comparison
            .as_ref()
            .is_none_or(|c| c.text("comparison") == Some("unavailable"))
}

/// Decision 0055 rule 2: the policy differs from its reference and the owner's ledger holds no agreed
/// `change-policy` act whose target is the identity of the change, at or above the `change-policy` floor. The reference
/// policy alone says what that floor is and how the act is graded, and without one no act counts (decision 0074).
/// A later act that agrees to another change, or refuses this one, ends the approval at any level (decision 0084).
/// Read only when rule 1 holds nothing back: one request gives at most one of the two.
fn change_uncounted(input: &Input, entries: &[Value]) -> bool {
    let Some(comparison) = input
        .policy_comparison
        .as_ref()
        .filter(|c| c.text("comparison") == Some("differs"))
    else {
        return false;
    };
    let Some(reference) = &input.reference_policy else {
        return true;
    };
    // A policy in this form names no attestor, so an act's facts are declared, and a floor that asks for better is not reached.
    if reference.text("change_policy_source").is_some_and(|source| source != "declared") {
        return true;
    }
    let floor = crate::acts::floor(reference.opt("floors"), "change-policy");
    let mut approved = false;
    for entry in entries.iter().filter(|entry| entry.text("kind") == Some("act")) {
        let body = entry.get("body");
        if body.text("kind") != Some("change-policy") {
            continue;
        }
        let this_change = body.text("target") == comparison.text("change_identity");
        match body.text("result") {
            // An act that agrees to this change once more takes nothing back.
            Some("agreed") => approved = this_change && (approved || crate::acts::grade(body, reference).level >= floor),
            Some("refused") if this_change => approved = false,
            _ => {}
        }
    }
    !approved
}

/// A deferred gate in the report whose clock has not started or cannot run, so that it can neither close nor
/// become overdue (decision 0055, rule 5). A `pending` gate, with a recorded delivery and time left, is not one;
/// an `overdue` one is judged by the status rules.
fn clock_unresolved(report: &Value) -> bool {
    let Some(Value::Object(intents)) = report.opt("intents") else {
        return false;
    };
    intents.iter().any(|(_, intent)| match intent.opt("deferred_schedule") {
        Some(Value::Object(schedules)) => schedules.iter().any(|(_, schedule)| {
            matches!(schedule.text("state"), Some("unrecorded" | "clock_missing" | "policy_blocked" | "invalid_schedule"))
        }),
        _ => false,
    })
}

/// Whether a criterion declares what no status rule reads: a schedule although its gate isn't deferred, or links that don't
/// apply. The rules read one such declaration: the link to the code alone, on a criterion that the report names because
/// nobody looked at code for it (decision 0099 rule 8).
fn declares_unread(criterion: &Value, named: bool) -> bool {
    let scheduled = criterion.opt("condition").is_some() || criterion.opt("limit_days").is_some();
    if scheduled && criterion.text("gate") != Some("deferred") {
        return true;
    }
    criterion.opt("not_applicable").is_some_and(|links| !(named && links.array().iter().all(status::is_code_link)))
}

fn any_unread(intents: &[(String, Value)], report: &Value) -> bool {
    intents.iter().any(|(id, intent)| {
        let named = report.opt("intents").and_then(|all| all.opt(id)?.opt("no_code_checked"));
        intent.get("criteria").object().iter().any(|(name, criterion)| {
            declares_unread(criterion, named.is_some_and(|criteria| criteria.opt(name).is_some()))
        })
    })
}

/// Step 11 and the answer, from what steps 2 to 10 read and judged. The run
/// command's report (its step 14) is made here too, from a snapshot judged
/// again after the ledgers are read again.
fn output(input: &Input, snapshot: Snapshot) -> Value {
    let Snapshot {
        not_served,
        obligations,
        granted,
        intents,
        touch_collisions,
        read,
        judged,
        report,
    } = snapshot;
    // Step 11.
    let coverage = coverage(&intents.judged, input.min_hard_gates, &report);
    // What could hide a failure the report does not show, in the contract's order and words.
    let doubts: Vec<&str> = [
        (!input.not_applied.is_empty(), "policy no status rule applies"),
        (
            required_tree_has_undefined_child(&input.required, &intents.judged),
            "a required intent has an undefined descendant",
        ),
        (
            !obligations.not_checkable.is_empty(),
            "obligations the provider could not make into checks",
        ),
        (intents.unknown_scope, "a scoped criterion declares no scope for this project"),
        (intents.unresolved_scope, "a scoped check pattern matches no obligation in this project"),
        (intents.unmatched, "a check pattern matches no obligation, though its criterion has a check"),
        (clock_unresolved(&report), "a deferred gate's clock has not started or cannot run"),
        (
            matches!(report.get("project").opt("varying_unresolved"), Some(Value::Bool(true))),
            "runs that must agree are not complete",
        ),
        (any_unread(&intents.judged, &report), "a criterion declares what no status rule reads"),
        (not_compared(input), "the policy was not compared with the reference it names"),
        (
            !not_compared(input) && change_uncounted(input, &read.entries),
            "the policy differs from its reference and no change of policy counts",
        ),
        (
            report.get("project").opt("amendments_pending").is_some_and(|n| n.number() > 0),
            "an authored amendment has no native status judgement",
        ),
        (read.torn, "a ledger ends in an entry cut short"),
        (read.absent, "a ledger the site names does not exist"),
    ]
    .into_iter()
    .filter_map(|(holds, words)| holds.then_some(words))
    .collect();
    let stated = report
        .opt("project")
        .and_then(|p| p.text("status"))
        .unwrap_or("unknown")
        .to_owned();
    let project_status =
        if !doubts.is_empty() && matches!(stated.as_str(), "passed" | "nothing-required") {
            "unknown"
        } else {
            stated.as_str()
        };
    let mut fields = vec![
        ("judged", judged),
        ("report", report),
        ("coverage", coverage),
        ("policy_source", json::string(&input.policy_source)),
        (
            "ledger",
            json::object(vec![
                ("entries", Value::Number(read.entries.len() as i64)),
                ("torn", Value::Bool(read.torn)),
            ]),
        ),
        (
            "not_served",
            Value::Array(
                not_served
                    .iter()
                    .map(|(b, c)| {
                        json::object(vec![
                            ("binding", json::string(b)),
                            ("capability", json::string(c)),
                        ])
                    })
                    .collect(),
            ),
        ),
        ("not_checkable", texts(&obligations.not_checkable)),
        ("not_checkable_why", canonical_set(&obligations.refused)),
        ("not_matched", canonical_set(&intents.missing)),
        ("not_given", canonical_set(&obligations.not_given)),
        ("trusted_base", canonical_set(&granted)),
        ("policy_not_applied", texts(&input.not_applied)),
        (
            "project_doubts",
            Value::Array(doubts.into_iter().map(json::string).collect()),
        ),
        ("project_status", json::string(project_status)),
    ];
    if let Some(comparison) = &input.policy_comparison {
        fields.push(("policy_comparison", comparison.clone()));
    }
    if let Some(touches) = touch_collisions {
        fields.push(("touch_collisions", touches));
    }
    json::object(fields)
}

#[cfg(test)]
mod run_cli_tests {
    use super::*;

    // The probe is this test program, run in the case's temporary project.
    // A relative marker avoids modifying process-wide environment from a test.
    #[test]
    #[ignore = "the probe a run test starts; not a test of its own"]
    fn leave_a_mark() {
        assert!(Path::new("probe-root").is_file());
        fs::write("probe-started", b"started").unwrap();
    }
    fn probe() -> Vec<String> {
        vec![
            std::env::current_exe().unwrap().to_str().unwrap().to_owned(),
            "--ignored".to_owned(),
            "--exact".to_owned(),
            "project_status::run_cli_tests::leave_a_mark".to_owned(),
            "--quiet".to_owned(),
        ]
    }
    fn strings_of(items: &[String]) -> Value {
        Value::Array(items.iter().map(|s| json::string(s)).collect())
    }
    fn v(s: &str) -> Value {
        json::parse(s.as_bytes()).unwrap()
    }
    fn scratch(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("dodona-run-cli-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }
    /// A status input for `root`, its one provider started as `provider`.
    fn status_input(root: &Path, provider: &[String]) -> Vec<(String, Value)> {
        let site = json::object(vec![
            ("platform", v(r#"{"os":"linux","arch":"x86_64"}"#)),
            ("writer", json::string("w")),
            ("runner", json::string("r")),
            ("tools", Value::Array(vec![])),
            (
                "providers",
                json::object(vec![(
                    "p",
                    json::object(vec![("command", strings_of(provider)), ("code", Value::Array(vec![]))]),
                )]),
            ),
            ("deadline_ms", Value::Number(5000)),
        ]);
        vec![
            ("root", json::string(root.to_str().unwrap())),
            ("project", json::string("dodona.toml")),
            ("site", site),
            ("policy", v(r#"{"required":[],"min_hard_gates":1,"floors":{},"not_applied":[]}"#)),
            ("policy_source", json::string("test")),
            ("ledgers", v(r#"["l/run.ledger"]"#)),
            ("owner_ledger", json::string("records/owner.ledger")),
        ]
        .into_iter()
        .map(|(k, v)| (k.to_owned(), v))
        .collect()
    }
    fn bytes(fields: &[(String, Value)]) -> Vec<u8> {
        json::encode(&Value::Object(fields.to_vec())).into_bytes()
    }

    #[test]
    fn a_run_refused_at_step_1_starts_no_process() {
        let root = scratch("refused");
        let mark = root.join("probe-started");
        fs::write(root.join("probe-root"), b"").unwrap();
        // Control: the probe leaves a mark when started in the project.
        let p = probe();
        assert!(std::process::Command::new(&p[0])
            .args(&p[1..])
            .current_dir(&root)
            .status()
            .unwrap()
            .success());
        assert!(mark.exists());
        fs::remove_file(&mark).unwrap();
        // A project whose one binding would start the probe as its provider.
        fs::write(
            root.join("dodona.toml"),
            "[[binding]]\nname = \"b\"\nprovider = \"p\"\ncapabilities = [\"obligation.enumerate\"]\nmatch = [\"*.txt\"]\n",
        )
        .unwrap();
        fs::write(root.join("a.txt"), b"a").unwrap();
        // Step 1 refuses: the run's ledger is not one of `ledgers`.
        let mut fields = status_input(&root, &p);
        fields.push(("ledger".to_owned(), json::string("l/other.ledger")));
        fields.push(("executor".to_owned(), strings_of(&p)));
        let answer = run_answer(&bytes(&fields));
        assert_eq!(answer.text("refused"), Some("bad-input"));
        assert_eq!(answer.object().len(), 2);
        assert!(answer.text("detail").is_some());
        // Neither the provider nor the executor was started.
        assert!(!mark.exists());
        // Input that is not JSON at all is refused the same way, never a crash.
        assert_eq!(run_answer(b"not json").text("refused"), Some("bad-input"));
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn a_run_with_nothing_to_check_reports_as_status_does_and_starts_nothing() {
        let root = scratch("nothing");
        let mark = root.join("probe-started");
        fs::write(root.join("probe-root"), b"").unwrap();
        let p = probe();
        // A project with no binding: nothing to enumerate, nothing to check.
        fs::write(root.join("dodona.toml"), "[project]\nname = \"empty\"\n").unwrap();
        let status = status_input(&root, &p);
        let mut fields = status.clone();
        fields.push(("ledger".to_owned(), json::string("l/run.ledger")));
        fields.push(("executor".to_owned(), strings_of(&p)));
        fields.push(("transcript".to_owned(), json::string("t.json")));
        let answer = run_answer(&bytes(&fields));
        assert!(answer.opt("refused").is_none(), "{}", json::encode(&answer));
        // Every count is 0, and no executor and no provider was started.
        for (_, n) in answer.get("counts").object() {
            assert_eq!(n.number(), 0);
        }
        assert!(!mark.exists());
        // Nothing to record: no ledger written.
        assert!(!root.join("l").exists());
        assert!(answer.get("not_answered").array().is_empty());
        // The report is what `status` reports straight afterwards.
        let mut of_the_run = answer.clone();
        if let Value::Object(f) = &mut of_the_run {
            f.retain(|(k, _)| k != "counts" && k != "not_answered");
        }
        assert_eq!(json::encode(&of_the_run), json::encode(&answer_of(&bytes(&status))));
        // The transcript is a new file holding every message: none here.
        assert_eq!(fs::read(root.join("t.json")).unwrap(), b"[]");
        let _ = fs::remove_dir_all(&root);
    }
    fn answer_of(input: &[u8]) -> Value {
        answer(input)
    }

    /// The status command's sessions (`consult`): the provider is a stand-in
    /// process whose answers are scripted, and `proc::testing::unconfirm`
    /// makes its ending unconfirmed.
    #[test]
    fn a_status_answer_is_teardown_when_its_provider_is_not_confirmed_gone() {
        let root = scratch("consult-torn");
        let input = match read_input(&bytes(&status_input(&root, &probe()))) {
            Ok(input) => input,
            Err(s) => panic!("refused: {} {}", s.reason, s.detail),
        };
        let reply =
            b"{\"type\":\"result\",\"id\":\"1\",\"capability\":\"intent.index\",\"body\":{}}\n";
        let binding = Binding { name: "b".into(), provider: "p".into(), capabilities: vec![], patterns: vec![] };
        let ask = |role: &str, script: &[u8]| {
            let tree = proc::testing::tree(role);
            let peer = Peer::scripted(tree, script, Default::default(), host::MAX_LINE, true);
            let session = Session::on(&input, peer, Log::drain(std::io::empty(), 0));
            asked_once(session, &binding, "intent.index", json::object(vec![]))
        };
        assert!(ask("consult-good", reply).is_ok());
        let _planted = proc::testing::unconfirm("stand-in-consult-torn");
        let refused = ask("consult-torn", reply).err().unwrap();
        assert_eq!(refused.reason, "teardown");
        assert!(
            refused.detail.starts_with("p: intent.index: "),
            "{}",
            refused.detail
        );
        // A reason the session broke with stands, whatever the teardown.
        let broke = ask("consult-torn", b"{\"type\":\"error\",\"id\":\"1\"}\n");
        assert_eq!(broke.err().unwrap().reason, "provider-error");
        let _ = fs::remove_dir_all(&root);
    }
}

mod resumable_executor;

/// The run command (conformance/README.md, "How a project's run is judged"):
/// its input, plan, checks, batches, record, report and transcript. `main`
/// reaches it through `run_answer` alone.
#[cfg_attr(not(test), allow(dead_code))]
mod run_input {
    use super::*;
    use crate::unicode;
    use crate::unicode_tables::FOLD;

    /// The status command's input, with what the run command takes beyond it.
    pub(super) struct RunInput {
        pub(super) status: Input,
        /// The ledger verdicts are appended to: one of `status.ledgers`.
        pub(super) ledger: String,
        pub(super) executor: Vec<String>,
        pub(super) output_reader: Option<Vec<String>>,
        pub(super) ledger_writer: Option<Vec<String>>,
        pub(super) transcript: Option<String>,
        pub(super) batch_wait_floor: Duration,
        pub(super) check_retries: usize,
        pub(super) submission_executor: Option<String>,
        pub(super) resumable_executor: bool,
    }

    /// Full case folding, one character at a time, with no normalization.
    fn casefold(s: &str) -> String {
        let mut out = String::new();
        for c in s.chars() {
            match FOLD.binary_search_by_key(&(c as u32), |x| x.0) {
                Ok(i) => out.extend(FOLD[i].1.iter().filter_map(|&v| char::from_u32(v))),
                Err(_) => out.push(c),
            }
        }
        out
    }

    /// A path as a disk that ignores case and Unicode normalization compares
    /// names: the NFC of the case-folded NFC.
    fn disk_name(p: &str) -> String {
        unicode::nfc(&casefold(&unicode::nfc(p)))
    }

    /// Step 1 of the run command. The run's own fields are checked first,
    /// before the status command's checks of step 1, and so before any file
    /// is read or any provider started; those of them that look at files only
    /// when `root` is a directory. Every rule broken is `bad-input`.
    pub(super) fn read(raw: &[u8]) -> Step<RunInput> {
        let bad = |why: &str| stop("bad-input", why);
        let v = match framed(raw) {
            Some(v) => v,
            None => return bad("the input is not one JSON object alone, read strictly"),
        };
        // A status field of the wrong type is the status checks' to refuse:
        // here it only names nothing.
        let ledgers = strings(v.opt("ledgers")).unwrap_or_default();
        let owner = v.text("owner_ledger");
        let ledger = match v.text("ledger") {
            Some(l) if relative(l) => l.to_owned(),
            _ => return bad("ledger must be a relative path"),
        };
        if !ledgers.contains(&ledger) {
            return bad("ledger must be one of ledgers, so that what this run records the next run reads");
        }
        // An entry holds no time, so the ledger read last counts as the latest, and what this run says has to be in it (decision 0080).
        if ledgers.iter().position(|listed| *listed == ledger) != Some(ledgers.len() - 1) {
            return bad("ledger must stand once in ledgers, at the end: the last one read says what happened last");
        }
        if owner.is_some_and(|o| disk_name(o) == disk_name(&ledger)) {
            return bad("ledger is the owner's ledger, as a disk that ignores case and normalization compares names");
        }
        let executor = match strings(v.opt("executor")) {
            Some(e) if !e.is_empty() && !e.iter().any(|a| a.contains('\0')) => e,
            _ => return bad("executor must be a non-empty list of strings, none holding a NUL"),
        };
        let output_reader = match v.opt("output_reader") {
            None => None,
            Some(given) => match strings(Some(given)) {
                Some(c) if !c.is_empty() && !c.iter().any(|a| a.contains('\0')) => Some(c),
                _ => return bad("output_reader must be a non-empty list of strings, none holding a NUL"),
            },
        };
        let ledger_writer = match v.opt("ledger_writer") {
            None => None,
            Some(given) => match strings(Some(given)) {
                Some(c) if !c.is_empty() && !c.iter().any(|a| a.contains('\0')) => Some(c),
                _ => return bad("ledger_writer must be a non-empty list of strings, none holding a NUL"),
            },
        };
        let batch_wait_floor = match v.opt("batch_wait_floor_ms") {
            None => Duration::ZERO,
            Some(Value::Number(n)) if (1..=MAX_DEADLINE_MS).contains(n) => Duration::from_millis(*n as u64),
            _ => return bad("batch_wait_floor_ms must be an integer from 1 to 86400000"),
        };
        let check_retries = match v.opt("check_retries") {
            None => 0,
            Some(Value::Number(n)) if (0..=8).contains(n) => *n as usize,
            _ => return bad("check_retries must be an integer from 0 to 8"),
        };
        let submission_executor = match v.opt("submission_executor") {
            None => None,
            Some(Value::String(id)) if id.strip_prefix("sha256:").is_some_and(|digest| {
                digest.len() == 64 && digest.bytes().all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c))
            }) => Some(id.clone()),
            Some(_) => return bad("submission_executor must be a SHA-256 identity"),
        };
        let resumable_executor = match v.opt("executor_transport") {
            None => false,
            Some(Value::String(mode)) if mode == "session" && submission_executor.is_some() => true,
            Some(_) => return bad("executor_transport must be session and requires submission_executor"),
        };
        if resumable_executor && ledger_writer.is_none() {
            return bad("executor_transport session requires ledger_writer");
        }
        let transcript = match v.opt("transcript") {
            None => None,
            Some(Value::String(t)) if relative(t) => Some(t.clone()),
            Some(_) => return bad("transcript must be a relative path"),
        };
        // A disk that drops the dots and spaces a name ends in would take such a
        // path for another: the ledger and the owner's ledger always, and, when
        // a transcript is written, every path it must not land on. Judged on the
        // spelling alone, before any file is looked at.
        let aliased = |p: &str| {
            relative(p) && p.split('/').any(|s| s.ends_with('.') || s.ends_with(' '))
        };
        let mut spelt: Vec<&str> = vec![ledger.as_str()];
        spelt.extend(owner);
        if let Some(t) = &transcript {
            spelt.push(t.as_str());
            spelt.extend(ledgers.iter().map(String::as_str));
            spelt.extend(v.text("project"));
        }
        if let Some(p) = spelt.into_iter().find(|p| aliased(p)) {
            return stop(
                "bad-input",
                format!("{p:?}: a segment ends in a dot or a space, which a disk may take for another name"),
            );
        }
        if let Some(t) = &transcript {
            let name = disk_name(t);
            let taken = ledgers
                .iter()
                .map(String::as_str)
                .chain(owner)
                .flat_map(|l| [l.to_owned(), format!("{l}.lock")])
                .chain(v.text("project").map(str::to_owned))
                .any(|p| disk_name(&p) == name);
            if taken {
                return bad("transcript names a ledger, a ledger's lock or the project file");
            }
        }
        let root = v
            .text("root")
            .map(PathBuf::from)
            .filter(|r| fs::metadata(r).is_ok_and(|m| m.is_dir()));
        if let Some(root) = root {
            if link_on_the_way(&root, &ledger) {
                return bad("ledger is reached through a link");
            }
            if owner.is_some_and(|o| relative(o) && same_file(&root.join(&ledger), &root.join(o))) {
                return bad("ledger is the owner's ledger, as the operating system identifies files");
            }
            if let Some(t) = &transcript {
                if link_on_the_way(&root, t) {
                    return bad("transcript is reached through a link");
                }
                let path = root.join(t);
                // No step below root is a link (above), so this follows none.
                let folder = path.parent().unwrap_or(root.as_path());
                if !fs::metadata(folder).is_ok_and(|m| m.is_dir()) {
                    return bad("transcript's folder is not there");
                }
                match fs::symlink_metadata(&path) {
                    Err(e) if e.kind() == ErrorKind::NotFound => {}
                    _ => return bad("transcript is there already, or cannot be looked at"),
                }
            }
        }
        let status = read_input(raw)?;
        Ok(RunInput {
            status,
            ledger,
            executor,
            output_reader,
            ledger_writer,
            transcript,
            batch_wait_floor,
            check_retries,
            submission_executor,
            resumable_executor,
        })
    }

    /// What step 10 plans and what the counts of step 14 will be made from.
    pub(super) struct Plan {
        /// Listed checks without a current verdict or unsupported reason, and those that passed below the
        /// policy's isolation minimum (decision 0094 rule 6).
        pub(super) to_check: Vec<(String, String)>,
        /// Listed obligations whose current verdict can be reused.
        pub(super) reused: Vec<(String, String)>,
        /// Listed obligations skipped because their exact key is unsupported.
        pub(super) known_unsupported: usize,
        /// How many obligations the providers listed. A name both listed and
        /// rejected is listed; a name only rejected is not one.
        pub(super) obligations: usize,
        /// How many names are not checkable, those both listed and rejected included.
        pub(super) not_checkable: usize,
        samples: BTreeMap<String, (String, i64)>,
    }

    /// One pending target per obligation in canonical intent and criterion order.
    fn planned_samples(report: &Value) -> BTreeMap<String, (String, i64)> {
        let mut samples = BTreeMap::new();
        let mut intents: Vec<_> = report.opt("intents").map(|value| value.object().iter().collect()).unwrap_or_default();
        intents.sort_by(|(a, _), (b, _)| order(a, b));
        for (_, intent) in intents {
            let Some(varying) = intent.opt("varying_samples") else { continue };
            let mut criteria: Vec<_> = varying.object().iter().collect();
            criteria.sort_by(|(a, _), (b, _)| order(a, b));
            for (_, links) in criteria {
                for (name, sample) in links.object() {
                    let Some(target) = sample.text("target") else { continue };
                    if sample.text("verdict") != Some("pending") { continue; }
                    let mut slot = 1;
                    for completed in sample.get("completed").array() {
                        if completed.number() != slot { break; }
                        slot += 1;
                    }
                    samples.entry(name.clone()).or_insert_with(|| (target.to_owned(), slot));
                }
            }
        }
        samples
    }

    /// Step 10 uses the statuses and reasons already judged by the status rules.
    /// Both lists are sorted by binding and then name. `minimum` is the rank of the
    /// policy's isolation minimum: a pass below it is no current verdict.
    pub(super) fn plan(listed: &[(String, String)], not_checkable: &[String], report: &Value, minimum: usize) -> Plan {
        let mut sorted = listed.to_vec();
        sorted.sort_by(|a, b| order(&a.0, &b.0).then_with(|| order(&a.1, &b.1)));
        let mut plan = Plan {
            to_check: Vec::new(),
            reused: Vec::new(),
            known_unsupported: 0,
            obligations: listed.len(),
            not_checkable: not_checkable.len(),
            samples: planned_samples(report),
        };
        for (binding, name) in sorted {
            let item = report.opt("obligations").and_then(|obligations| obligations.opt(&name));
            if plan.samples.contains_key(&name) && item.and_then(|item| item.text("reason")) != Some("unsupported") {
                plan.to_check.push((binding, name));
                continue;
            }
            let isolated = crate::status::isolation_rank(item.and_then(|item| item.opt("isolation")));
            match item.and_then(|item| item.text("status")) {
                Some("passed") if isolated < minimum => plan.to_check.push((binding, name)),
                Some("passed" | "failed" | "conflict") => plan.reused.push((binding, name)),
                Some("unknown") if item.and_then(|item| item.text("reason")) == Some("unsupported") => {
                    plan.known_unsupported += 1;
                }
                _ => plan.to_check.push((binding, name)),
            }
        }
        plan
    }

    /// Steps 1 to 10 of the run command: the run's input, the project as the
    /// status command reads it with the sessions of step 5 kept for checks,
    /// and the plan. Every kept session, that of a binding with nothing to
    /// check included, stays open in the snapshot for the whole run (step 11):
    /// when each is shut down is part of what a transcript records. They are
    /// closed by `finish` before anything is recorded (step 13), or, on a
    /// refusal before then, as the snapshot is dropped. Not served: nothing
    /// after step 10 is done.
    pub(super) fn prepare(raw: &[u8]) -> Step<(RunInput, Snapshot, Plan, Option<host::DirectoryReader>)> {
        let mut input = read(raw)?;
        let reader = input.output_reader.as_deref()
            .map(|command| host::DirectoryReader::start(command, &input.status.root)).transpose()
            .or_else(|reason| stop(reason, "the configured backend did not open the project root"))?;
        // Every session from here notes its messages, if a transcript is kept.
        if input.transcript.is_some() {
            input.status.recorder = Some(Recorder::default());
        }
        let snapshot = snapshot(&input.status, true)?;
        let plan = plan(
            &snapshot.obligations.listed,
            &snapshot.obligations.not_checkable,
            &snapshot.report,
            crate::status::isolation_rank(input.status.min_isolation.as_ref()),
        );
        Ok((input, snapshot, plan, reader))
    }

    // Step 11. Checks, up to where a run is handed to the executor.

    /// One connection to a provider as checks use it: each request carries the
    /// connection's own next id, and each message read has its own deadline.
    /// A kept `Session` is one; tests give a scripted one.
    pub(super) trait Channel {
        /// Send a request with this body under a capability to check with; the id it carried.
        fn send_check(&mut self, capability: &str, body: Value) -> Result<String, &'static str>;
        /// The next message, read strictly.
        fn read(&mut self) -> Result<Value, &'static str>;
        /// End the connection and everything its provider started, and say
        /// whether that is confirmed (proc.rs). Once: asked again, the same.
        fn close(&mut self) -> Ending;
    }

    impl Channel for Session {
        fn send_check(&mut self, capability: &str, body: Value) -> Result<String, &'static str> {
            let (id, request) = self.request(capability, body);
            self.peer.send(&request, Instant::now() + self.wait)?;
            self.note("provider", &request);
            Ok(id)
        }
        fn read(&mut self) -> Result<Value, &'static str> {
            let m = self.peer.read(Instant::now() + self.wait)?;
            self.note("kernel", &m);
            Ok(m)
        }
        fn close(&mut self) -> Ending {
            Session::close(self)
        }
    }

    /// The reasons that say a session itself broke: every check on it is in
    /// doubt, so the whole run is refused with the reason and nothing is recorded.
    pub(super) const SESSION_BROKE: [&str; 14] = [
        "deadline",
        "closed",
        "framing",
        "too-long",
        "encoding",
        "malformed",
        "not-an-integer",
        "duplicate-key",
        "too-deep",
        "wrong-id",
        "wrong-capability",
        "unexpected",
        "provider-error",
        // A session whose teardown cannot be confirmed (decision 0051, proc.rs). This
        // host learns it only as it closes the kept sessions, at the start of step 13
        // (`finish`), which refuses the run with it; it is listed so that the list is
        // the contract's.
        "teardown",
    ];

    /// The capability under which a check is asked for on its binding's session, or None where
    /// that session can't take it: the binding doesn't list the capability for its kind, the
    /// manifest doesn't offer it, or nobody puts that kind to a check yet (decision 0100, rule 1).
    /// Then the obligation is counted as `refused`, and nothing is sent.
    pub(super) fn asked_under(checks_under: &[&str], check: &Checkable) -> Option<&'static str> {
        status::checked_under(&check.obligation).filter(|capability| checks_under.contains(capability))
    }

    /// One check under way: what the host rules judge it against, and its runs.
    pub(super) struct Check {
        pub(super) binding: String,
        /// The one that each of its requests names, and each answer to them.
        capability: &'static str,
        given: host::Given,
        /// The obligation and inputs as the check was started: a run key is made from them.
        obligation: Value,
        inputs: Value,
        /// The id of the `start` request: each `run.result` names it.
        pub(super) start_id: String,
        /// The id of the request whose answer is awaited.
        awaited: String,
        /// How many runs have been handed on.
        pub(super) runs: usize,
    }

    /// What a final may state beside its verdict that its evidence keeps word for word: how
    /// far it looked and what it takes for granted (decisions 0080 and 0093).
    const STATED: [&str; 2] = ["reach", "trusted_base"];
    /// Those of them that a final states, each with its name.
    type Stated = Vec<(&'static str, Value)>;

    /// What one answer to a check gives.
    #[derive(Debug)]
    pub(super) enum Answer {
        /// A run for the executor, numbered from 1, with its key.
        Run {
            number: usize,
            run_key: String,
            run: Value,
        },
        /// A verdict from a `final` that every rule accepts, with the final's
        /// `strength` as the provider gave it (null when it gave none). For
        /// `passed` and `failed`, `host::final_verdict` has bounded it by the
        /// manifest's class and rank; step 13 records it with the verdict.
        /// `stated` is what it states of [`STATED`], as given. `said` is the
        /// final's `reason` as the provider wrote it, where it gives no verdict
        /// (decision 0082 rule 3).
        Verdict { verdict: String, strength: Value, stated: Stated, reason: Option<String>, said: Option<String> },
        /// The check ends with no verdict, and is counted as `refused`.
        Refused(&'static str),
    }
    /// Runs are the same when their canonical encodings are.
    impl PartialEq for Answer {
        fn eq(&self, other: &Answer) -> bool {
            match (self, other) {
                (
                    Answer::Run { number: a, run_key: k, run: r },
                    Answer::Run { number: b, run_key: l, run: s },
                ) => a == b && k == l && json::encode(r) == json::encode(s),
                (
                    Answer::Verdict { verdict: a, strength: s, stated: p, reason: x, said: v },
                    Answer::Verdict { verdict: b, strength: t, stated: q, reason: y, said: w },
                ) => {
                    let text = |stated: &Stated| json::encode(&json::object(stated.clone()));
                    a == b && x == y && v == w && json::encode(s) == json::encode(t) && text(p) == text(q)
                }
                (Answer::Refused(a), Answer::Refused(b)) => a == b,
                _ => false,
            }
        }
    }

    /// Start the check of `c` on `ch`, as the host checks start one, under
    /// `capability`, for which `ceiling` holds. An error is a session that broke,
    /// which refuses the whole run.
    pub(super) fn start(
        ch: &mut dyn Channel,
        c: &Checkable,
        capability: &'static str,
        declared: &[String],
        ceiling: &host::Ceiling,
    ) -> Result<Check, &'static str> {
        let body = c.start();
        let id = ch.send_check(capability, body.clone())?;
        Ok(Check {
            binding: c.binding.clone(),
            capability,
            given: c.given(declared, ceiling),
            obligation: body.get("obligation").clone(),
            inputs: body.get("inputs").clone(),
            start_id: id.clone(),
            awaited: id,
            runs: 0,
        })
    }

    /// Read and judge the answer to the request the check awaits: the host
    /// checks' rules, in their order. `root` is where attachments are found.
    pub(super) fn answer(
        ch: &mut dyn Channel,
        check: &mut Check,
        root: &Path,
    ) -> Result<Answer, &'static str> {
        let a = ch.read()?;
        if let Some(fault) = crate::session::answer_fault(&a, &check.awaited, check.capability) {
            return Err(fault);
        }
        let body = a.opt("body");
        if !is_object(body) {
            return Err("unexpected");
        }
        let run = match body.and_then(host::shape) {
            Some(host::Shape::Next(run)) => run,
            Some(host::Shape::Final(f)) => {
                return Ok(match host::final_verdict(&check.given, check.runs, f, root) {
                    Ok(verdict) => Answer::Verdict {
                        reason: f.text("reason").filter(|reason| {
                            verdict == "unsupported" && crate::status::is_reason(reason)
                        }).map(str::to_owned),
                        said: f.text("reason").filter(|_| verdict != "passed" && verdict != "failed").map(str::to_owned),
                        verdict,
                        strength: f.opt("strength").cloned().unwrap_or(Value::Null),
                        stated: STATED.iter().filter_map(|k| Some((*k, f.opt(k)?.clone()))).collect(),
                    },
                    Err(reason) => Answer::Refused(reason),
                })
            }
            None => return Ok(Answer::Refused("neither-or-both")),
        };
        if let Some(fault) = host::run_fault(&check.given, check.runs, run) {
            return Ok(Answer::Refused(fault));
        }
        check.runs += 1;
        Ok(Answer::Run {
            number: check.runs,
            run_key: host::run_key(&check.obligation, &check.inputs, check.runs, run),
            run: run.clone(),
        })
    }

    /// Pass an executor's report for run `number` back to the check's provider,
    /// on the same session, under the session's next id.
    pub(super) fn pass_back(
        ch: &mut dyn Channel,
        check: &mut Check,
        number: usize,
        report: Value,
    ) -> Result<(), &'static str> {
        let body = json::object(vec![
            ("op", json::string("run.result")),
            ("check", json::string(&check.start_id)),
            ("run", Value::Number(number as i64)),
            ("report", report),
        ]);
        check.awaited = ch.send_check(check.capability, body)?;
        Ok(())
    }

    // Steps 11 and 12 together: the checks of the plan, and the batches their runs form.

    /// What an executor did with one batch, as far as the process goes. The
    /// answer it printed is judged by `fates`.
    pub(super) enum Batch {
        /// It could not start, exited with a status other than 0, or printed
        /// no first line that can be read strictly as one object.
        Failed,
        /// It was not done within the wait.
        TimedOut,
        /// The object it printed as its first line.
        Answered(Value),
        /// What each run came to, in the batch's order, from an executor on the
        /// session transport (resumable_executor.rs). This kernel makes it from
        /// the answers it asked for; nothing an executor prints becomes one.
        Each(Vec<Fate>),
        /// Its first line feed did not come within `host::REPORT_CAP` bytes:
        /// it answered and broke the format (issue 211).
        TooLong,
        /// Its processes could not be confirmed gone (proc.rs; decision
        /// 0051), whatever it answered.
        Teardown,
    }

    /// The site's executor, given one batch, `{"runs": [...]}`, and how long it
    /// may take. The real one starts the executor command in `root`; tests give
    /// a scripted one.
    pub(super) trait Executor {
        fn prepare(&mut self, _runs: &Value) -> Step<()> {
            Ok(())
        }
        fn batch(&mut self, runs: &Value, wait: Duration) -> Step<Batch>;
    }

    /// What a batch gives one of its runs: a verdict that ends its check, with
    /// the host's reason for it (decision 0080), or a report to read as the host
    /// checks read one.
    #[derive(Clone, Debug)]
    pub(super) enum Fate {
        Verdict(&'static str, &'static str),
        Report(Value),
    }

    /// Step 12, for each run of a batch, given by its key in the batch's order.
    /// The batch as a whole first: an executor not confirmed gone, `error`
    /// with the reason `teardown` for every run, which no automatic retry takes
    /// (`ended_by_teardown`); not answered in time, `error` for every run;
    /// failed, or an answer that is not an object with `ended` true and a list
    /// `reports`, `unavailable` for every run; an item that is not an object
    /// with a string `run_key` of the batch and a `report`, or a key given
    /// twice, `error` for every run. Then each run: no report, `error` for its
    /// own check. A report is judged by `host::report_fault`.
    pub(super) fn fates(batch: &Batch, keys: &[String]) -> Vec<Fate> {
        let all = |v, why| -> Vec<Fate> { keys.iter().map(|_| Fate::Verdict(v, why)).collect() };
        let answer = match batch {
            Batch::Teardown => return all("error", "teardown"),
            Batch::TimedOut => return all("error", "batch-timed-out"),
            Batch::TooLong => return all("error", "batch-report-mismatch"),
            Batch::Failed => return all("unavailable", "executor-unavailable"),
            Batch::Each(each) => return each.clone(),
            Batch::Answered(a) => a,
        };
        let reports = match (answer.opt("ended"), list(answer.opt("reports"))) {
            (Some(Value::Bool(true)), Some(r)) if is_object(Some(answer)) => r,
            _ => return all("unavailable", "executor-unavailable"),
        };
        let mut seen: Vec<&str> = Vec::new();
        for item in reports {
            let key = item.text("run_key");
            let fits = is_object(Some(item))
                && item.opt("report").is_some()
                && key.is_some_and(|k| keys.iter().any(|x| x == k) && !seen.contains(&k));
            if !fits {
                return all("error", "batch-report-mismatch");
            }
            seen.extend(key);
        }
        keys.iter()
            .map(|k| {
                let report = reports
                    .iter()
                    .find(|r| r.text("run_key") == Some(k.as_str()))
                    .map(|r| r.get("report"));
                match report {
                    Some(r) => Fate::Report(r.clone()),
                    None => Fate::Verdict("error", "run-missing"),
                }
            })
            .collect()
    }

    /// One binding's session as the checks use it, with what its manifest declared.
    pub(super) struct Lane<'a> {
        pub(super) binding: String,
        pub(super) channel: &'a mut dyn Channel,
        pub(super) checks_under: Vec<&'static str>,
        pub(super) declared: Vec<String>,
        pub(super) strengths: host::Strengths,
    }

    /// How a planned check ended.
    #[derive(Debug)]
    pub(super) enum Ended {
        /// A verdict, from the provider's `final` or from the executor, with
        /// the final's strength as the rules accepted it (null otherwise), what
        /// it states of [`STATED`] and its own words for giving no verdict (`said`).
        /// `reason` is why there is none: the host's own (`by_host`), or that of
        /// a provider that does not support the check (decision 0042).
        Verdict { verdict: String, strength: Value, stated: Stated, reason: Option<String>, said: Option<String> },
        /// No verdict: counted as `refused`.
        Refused(&'static str),
    }
    impl Ended {
        /// An ending no final gave, with the host's reason if it has one.
        fn by_host(verdict: &str, reason: Option<&str>) -> Ended {
            let reason = reason.map(str::to_owned);
            Ended::Verdict { verdict: verdict.to_owned(), strength: Value::Null, stated: vec![], reason, said: None }
        }
    }

    /// One planned check, ended: everything step 13 records it from.
    pub(super) struct Finished {
        pub(super) binding: String,
        pub(super) name: String,
        /// How many runs were handed to the executor.
        pub(super) runs: usize,
        pub(super) receipts: Vec<Value>,
        /// The rank of the weakest word that a report of its runs gives about their isolation:
        /// a check is kept apart only as far as that (decision 0094 rule 3).
        pub(super) isolation: usize,
        pub(super) ended: Ended,
    }

    /// A check with a run waiting for the next batch.
    struct Open {
        plan: usize,
        lane: usize,
        check: Check,
        number: usize,
        run_key: String,
        run: Value,
    }

    /// How each planned check ended, with how many runs it had; none while it is open.
    type Endings = [Option<(Ended, usize)>];

    /// What one answer leaves: the check, still open, or how it ended, kept in `ended`.
    fn settle(answer: Answer, plan: usize, lane: usize, check: Check, ended: &mut Endings) -> Option<Open> {
        let how = match answer {
            Answer::Run { number, run_key, run } => return Some(Open { plan, lane, check, number, run_key, run }),
            Answer::Verdict { verdict, strength, stated, reason, said } => Ended::Verdict { verdict, strength, stated, reason, said },
            Answer::Refused(reason) => Ended::Refused(reason),
        };
        ended[plan] = Some((how, check.runs));
        None
    }

    type ReadIdentity<'a> = dyn FnMut(&str) -> Option<String> + 'a;

    /// Steps 11 and 12: take every planned check, in the plan's order, on its
    /// binding's own session, each started and its first answer read before
    /// the next is started; send the runs all open checks ask for as one batch,
    /// in the order the checks were started; pass each report back in that
    /// order, reading each provider's answer before the next report is sent;
    /// and again, until no check is open. The host rules bound each check to
    /// eight runs. An error is a session that broke: the whole run is refused
    /// with it, nothing more is sent, and nothing is recorded. An excluded retry
    /// leaves an empty result slot so its previous outcome stays in place.
    fn schedule_round(
        lanes: &mut [Lane],
        to_check: &[(String, String)],
        checks: &[Checkable],
        executor: &mut dyn Executor,
        (root, batch_wait_floor, assignments): (&Path, Duration, &BTreeMap<String, String>),
        mut reader: Option<&mut host::DirectoryReader>,
        mut retry_identity: Option<&mut ReadIdentity<'_>>,
    ) -> Step<Vec<Option<Finished>>> {
        let session_broke = |reason| Stop { reason, detail: "a session broke during the checks".to_owned() };
        let mut ended: Vec<Option<(Ended, usize)>> = to_check.iter().map(|_| None).collect();
        let mut receipts = vec![Vec::new(); to_check.len()];
        let mut isolated = vec![Vec::new(); to_check.len()];
        let mut open: Vec<Open> = Vec::new();
        for (i, (binding, name)) in to_check.iter().enumerate() {
            let lane = lanes.iter().position(|l| &l.binding == binding);
            let checkable = checks.iter().find(|c| &c.binding == binding && &c.name == name);
            let taken = lane.zip(checkable).and_then(|(l, c)| Some((l, c, asked_under(&lanes[l].checks_under, c)?)));
            let Some((l, c, capability)) = taken else {
                ended[i] = Some((Ended::Refused("check-not-offered"), 0));
                continue;
            };
            if retry_identity.as_deref_mut().is_some_and(|read| !inputs_still_match(c, read)) {
                continue;
            }
            let lane = &mut lanes[l];
            let ceiling = lane.strengths.get(capability).cloned();
            let mut check = start(&mut *lane.channel, c, capability, &lane.declared, &ceiling).map_err(session_broke)?;
            let a = answer(&mut *lane.channel, &mut check, root).map_err(session_broke)?;
            open.extend(settle(a, i, l, check, &mut ended));
        }
        while !open.is_empty() {
            for active in &mut open {
                if let Some(assignment) = assignments.get(&to_check[active.plan].1) {
                    active.run_key = canonical::identity(&json::object(vec![
                        ("assignment", json::string(assignment)),
                        ("run_key", json::string(&active.run_key)),
                    ]));
                }
            }
            let runs = Value::Array(
                open.iter()
                    .map(|o| {
                        json::object(vec![
                            ("number", Value::Number(o.number as i64)),
                            ("run_key", json::string(&o.run_key)),
                            ("run", o.run.clone()),
                        ])
                    })
                    .collect(),
            );
            let wait = open
                .iter()
                .map(|o| host::executor_wait(&o.run))
                .max()
                .unwrap_or_default()
                .max(batch_wait_floor);
            let keys: Vec<String> = open.iter().map(|o| o.run_key.clone()).collect();
            let request = json::object(vec![("runs", runs)]);
            executor.prepare(&request)?;
            let batch = executor.batch(&request, wait)?;
            let mut next = Vec::new();
            for (mut o, fate) in std::mem::take(&mut open).into_iter().zip(fates(&batch, &keys)) {
                let report = match fate {
                    Fate::Verdict(v, why) => {
                        ended[o.plan] = Some((Ended::by_host(v, Some(why)), o.check.runs));
                        continue;
                    }
                    Fate::Report(r) => r,
                };
                // Read as the host checks read a report, before the provider sees it.
                if let Some((v, why)) = host::report_fault(root, &o.run, Some(&report), reader.as_deref_mut()) {
                    ended[o.plan] = Some((Ended::by_host(v, Some(why)), o.check.runs));
                    continue;
                }
                let mut fields = vec![
                    ("number", Value::Number(o.number as i64)),
                    ("key", json::string(&o.run_key)),
                    ("report", json::string(&canonical::identity(&report))),
                ];
                if let Some(identity) = report.opt("captured_output").and_then(|output| output.text("identity")) {
                    fields.push(("output", json::string(identity)));
                }
                if let Some(status @ Value::Number(_)) = report.opt("exit_status") {
                    fields.push(("exit_status", status.clone()));
                }
                let receipt = json::object(fields);
                isolated[o.plan].push(crate::status::isolation_rank(report.opt("isolation")));
                let channel = &mut *lanes[o.lane].channel;
                pass_back(channel, &mut o.check, o.number, report).map_err(session_broke)?;
                receipts[o.plan].push(receipt);
                let a = answer(channel, &mut o.check, root).map_err(session_broke)?;
                next.extend(settle(a, o.plan, o.lane, o.check, &mut ended));
            }
            open = next;
        }
        Ok(to_check
            .iter()
            .zip(ended)
            .zip(receipts.into_iter().zip(isolated))
            .map(|(((binding, name), e), (receipts, isolated))| {
                let isolation = isolated.into_iter().min().unwrap_or(0);
                e.map(|(ended, runs)| Finished { binding: binding.clone(), name: name.clone(), runs, receipts, isolation, ended })
            })
            .collect())
    }

    #[cfg(test)]
    fn schedule(
        lanes: &mut [Lane],
        to_check: &[(String, String)],
        checks: &[Checkable],
        executor: &mut dyn Executor,
        root: &Path,
        batch_wait_floor: Duration,
        reader: Option<&mut host::DirectoryReader>,
    ) -> Step<Vec<Finished>> {
        schedule_round(lanes, to_check, checks, executor, (root, batch_wait_floor, &BTreeMap::new()), reader, None)
            .map(|ends| ends.into_iter().flatten().collect())
    }

    // Step 12. The site's executor, run as a process.

    use std::io::{Read as IoRead, Write as IoWrite};
    use std::sync::mpsc;

    /// A started executor as a batch waits for it: whether it has exited, and
    /// if so whether with status 0; and ending it with all it started, and
    /// whether that is confirmed.
    pub(super) trait Started {
        fn exit_status(&mut self) -> Option<bool>;
        fn end_tree(&mut self) -> Ending;
    }
    impl Started for Tree {
        fn exit_status(&mut self) -> Option<bool> {
            match self.child.try_wait() {
                Ok(Some(status)) => Some(status.success()),
                Ok(None) => None,
                Err(_) => Some(false),
            }
        }
        fn end_tree(&mut self) -> Ending {
            self.end();
            self.ending()
        }
    }

    /// What an executor that exited and closed its output answered: one JSON
    /// object, read strictly, as its first line, ended by a line feed alone,
    /// with no byte-order mark. Anything else, or a status other than 0, is
    /// `Failed`, which the batch reads as `unavailable`.
    pub(super) fn judge_output(success: bool, line: Option<&[u8]>) -> Batch {
        let line = match (success, line) {
            (true, Some(l)) => l,
            _ => return Batch::Failed,
        };
        if line.is_empty() || line.ends_with(b"\r") || line.starts_with(b"\xEF\xBB\xBF") {
            return Batch::Failed;
        }
        match std::str::from_utf8(line).ok().map(wire::strict) {
            Some(Ok(v @ Value::Object(_))) => Batch::Answered(v),
            _ => Batch::Failed,
        }
    }

    /// Give a started executor its input and wait, under one deadline for all
    /// of it, for both its own exit and the end of its output. Writing the
    /// input and reading the output run beside the wait, so neither can hold
    /// it past `until`: an executor that does not read, or a process it
    /// started that keeps its output open, ends the batch as `TimedOut`. On
    /// every way out the executor is ended with everything it started, and
    /// nothing else; one not confirmed gone is `Teardown`, whatever it answered.
    pub(super) fn await_batch(
        started: &mut dyn Started,
        stdin: Option<Box<dyn IoWrite + Send>>,
        stdout: Box<dyn IoRead + Send>,
        input: Vec<u8>,
        until: Instant,
    ) -> Batch {
        await_batch_reaped(started, stdin, stdout, input, until, REAP_LIMIT).0
    }

    /// How long, once the executor's own group or job has been ended, the
    /// threads that wrote its input and read its output are waited for. Ending
    /// the group or job closes every end of the two pipes its processes held,
    /// so each thread then finishes at once: its write fails or its read ends.
    /// One still blocked after this means a process that left the group or job
    /// holds a pipe, which the contract puts beyond what a host can promise to
    /// end; waiting for it could last for ever, so the thread is left to finish
    /// on its own. It owns only its pipe end and a sender nobody reads.
    const REAP_LIMIT: Duration = Duration::from_secs(2);

    /// Wait up to `limit` for every worker, and join each that has finished.
    /// Whether all of them were joined.
    fn reap(workers: Vec<std::thread::JoinHandle<()>>, limit: Duration) -> bool {
        let until = Instant::now() + limit;
        while workers.iter().any(|w| !w.is_finished()) && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(2));
        }
        let mut all = true;
        for w in workers {
            if w.is_finished() {
                let _ = w.join();
            } else {
                all = false;
            }
        }
        all
    }

    /// `await_batch`, and whether every worker thread was joined.
    ///
    /// A batch is answered only when, all observed no later than `until`:
    /// the whole input was written and the executor's input closed; the
    /// executor exited; and its output ended. A write that fails is `Failed`
    /// (the executor did not get its batch, whatever it printed); anything not
    /// all observed by `until` is `TimedOut`, even if it happened while the
    /// wait was between two looks.
    fn await_batch_reaped(
        started: &mut dyn Started,
        stdin: Option<Box<dyn IoWrite + Send>>,
        stdout: Box<dyn IoRead + Send>,
        input: Vec<u8>,
        until: Instant,
        limit: Duration,
    ) -> (Batch, bool) {
        let mut workers = Vec::new();
        let (wtx, wrx) = mpsc::channel();
        match stdin {
            Some(mut w) => workers.push(std::thread::spawn(move || {
                let written = w.write_all(&input).and_then(|_| w.flush()).is_ok();
                // Dropped before the receipt, so the executor has seen its input end.
                drop(w);
                let _ = wtx.send(written);
            })),
            // No way to give the input: the receipt can never come.
            None => drop(wtx),
        }
        let (otx, orx) = mpsc::channel();
        workers.push(std::thread::spawn(move || {
            let _ = otx.send(host::first_line(stdout));
        }));
        let mut written: Option<bool> = None;
        let mut status: Option<bool> = None;
        let mut line: Option<Option<Vec<u8>>> = None;
        let outcome = loop {
            if written.is_none() {
                match wrx.try_recv() {
                    Ok(ok) => written = Some(ok),
                    // No input to give, or a writer that ended without a receipt.
                    Err(mpsc::TryRecvError::Disconnected) => written = Some(false),
                    Err(mpsc::TryRecvError::Empty) => {}
                }
            }
            if status.is_none() {
                status = started.exit_status();
            }
            if line.is_none() {
                match orx.try_recv() {
                    // Read no further: the executor is ended below.
                    Ok(host::FirstLine::TooLong) => break Batch::TooLong,
                    Ok(host::FirstLine::Line(mut l)) => {
                        l.pop(); // its line feed
                        line = Some(Some(l));
                    }
                    Ok(host::FirstLine::Unended) => line = Some(None),
                    Err(mpsc::TryRecvError::Disconnected) => line = Some(None),
                    Err(mpsc::TryRecvError::Empty) => {}
                }
            }
            // What was seen counts only if it was seen by the deadline.
            let seen_at = Instant::now();
            if seen_at > until {
                break Batch::TimedOut;
            }
            if written == Some(false) {
                break Batch::Failed;
            }
            if let (Some(true), Some(success), Some(l)) = (written, status, &line) {
                break judge_output(success, l.as_deref());
            }
            std::thread::sleep(Duration::from_millis(5).min(until - seen_at));
        };
        // An executor not confirmed gone gives every check of the batch `error`
        // with the reason `teardown`, whatever it answered (decision 0051).
        let outcome = match started.end_tree() {
            Ok(()) => outcome,
            Err(_) => Batch::Teardown,
        };
        (outcome, reap(workers, limit))
    }

    /// The executor command, started once per batch in `root`, in a process
    /// group (Unix) or job (Windows) of its own.
    pub(super) struct Native<'a> {
        pub(super) command: &'a [String],
        pub(super) root: &'a Path,
        pub(super) journal: Option<(&'a RunInput, &'a str)>,
    }
    impl Executor for Native<'_> {
        fn prepare(&mut self, runs: &Value) -> Step<()> {
            let Some((run, executor)) = self.journal else { return Ok(()); };
            let records: Vec<_> = runs.get("runs").array().iter()
                .map(|request| resumable_executor::preparation(executor, request, None))
                .collect();
            write_submissions(run, records)
        }

        fn batch(&mut self, runs: &Value, wait: Duration) -> Step<Batch> {
            let until = Instant::now() + wait;
            let (program, args) = match self.command.split_first() {
                Some(p) => p,
                None => return Ok(Batch::Failed),
            };
            let spawned = Tree::spawn(
                Command::new(program)
                    .args(args)
                    .current_dir(self.root)
                    .stdin(Stdio::piped())
                    .stdout(Stdio::piped())
                    .stderr(Stdio::null()),
            );
            // One that cannot start, or could not be confined and has been
            // ended, answers nothing: `unavailable`.
            let mut tree = match spawned {
                Ok(t) => t,
                Err(_) => return Ok(Batch::Failed),
            };
            let stdin = tree
                .child
                .stdin
                .take()
                .map(|w| Box::new(w) as Box<dyn IoWrite + Send>);
            // No output to read is no answer, and the executor is still ended there.
            let stdout: Box<dyn IoRead + Send> = match tree.child.stdout.take() {
                Some(r) => Box::new(r),
                None => Box::new(std::io::empty()),
            };
            let input = json::encode(runs).into_bytes();
            Ok(await_batch(&mut tree, stdin, Box::new(stdout), input, until))
        }
    }

    pub(super) fn submission_ledger(run: &RunInput) -> Step<Read> {
        let root = &run.status.root;
        if !still_permitted(root, &run.ledger, &run.status.owner_ledger) {
            return stop("ledger-not-written", format!("{}: no longer a ledger this run may write", run.ledger));
        }
        read_ledger(root, &run.ledger).or_else(|error| stop("ledger-not-written", error.detail))
    }

    pub(super) fn write_submissions(run: &RunInput, bodies: Vec<Value>) -> Step<()> {
        let root = &run.status.root;
        let owner = &run.status.owner_ledger;
        if !still_permitted(root, &run.ledger, owner) {
            return stop("ledger-not-written", format!("{}: no longer a ledger this run may write", run.ledger));
        }
        let records = bodies.into_iter().map(|body| ("submission", body)).collect::<Vec<_>>();
        record(root, &run.ledger, owner, &records, LEDGER_WAIT, writer_for(run))?;
        Ok(())
    }

    // Step 13. What a run records.

    /// The level an evidence record states, from the rank of the final's
    /// strength, read as the host checks read it.
    pub(super) fn level_of(strength: &Value) -> Option<&'static str> {
        match strength.text("rank")? {
            "documented" => Some("asserted"),
            "sampled" => Some("sampled"),
            "bounded" => Some("bounded"),
            "exhaustive" => Some("proven"),
            _ => None,
        }
    }

    fn inputs_still_match(check: &Checkable, identity_of: &mut dyn FnMut(&str) -> Option<String>) -> bool {
        check.inputs.iter().all(|(path, id)| identity_of(path).as_deref() == Some(id.as_str()))
    }

    /// What the ledger says of a check that ended without a verdict, as the
    /// entry's kind and its own fields: `unsupported` (decision 0042),
    /// `undecided` (decision 0080), or nothing, for a check that never started,
    /// and one whose executor could not be confirmed gone. A provider's words
    /// are its reason only if they are a stable word.
    fn explanation(e: &Ended) -> Option<(&'static str, Vec<(&'static str, Value)>)> {
        let undecided = |outcome: &str, reason: &str, by: &str| {
            Some(("undecided", vec![("outcome", json::string(outcome)), ("reason", json::string(reason)), ("by", json::string(by))]))
        };
        match e {
            Ended::Refused("check-not-offered") => None,
            Ended::Refused(reason) => undecided("error", reason, "host"),
            Ended::Verdict { .. } if ended_by_teardown(e) => None,
            Ended::Verdict { verdict, reason, said, .. } => match (verdict.as_str(), reason, said) {
                ("unsupported", reason, _) => {
                    let reason = reason.as_deref().unwrap_or("no-reason-given");
                    Some(("unsupported", vec![("reason", json::string(reason))]))
                }
                (outcome, Some(reason), _) => undecided(outcome, reason, "host"),
                (outcome, None, Some(word)) if crate::status::is_reason(word) => undecided(outcome, word, "provider"),
                (outcome, None, _) => undecided(outcome, "no-reason-given", "host"),
            },
        }
    }

    /// Prepare the entries that keep each verdict, or why a check has none, in
    /// check order. One stands only while every input still has the identity
    /// under which the check ran: the key of a check whose inputs changed no
    /// longer names what was checked, so nothing is kept under it.
    pub(super) fn records(
        finished: &mut [Finished],
        checks: &[Checkable],
        platform: &str,
        writer: &str,
        identity_of: &mut dyn FnMut(&str) -> Option<String>,
    ) -> Vec<(&'static str, Value)> {
        let mut bodies = Vec::new();
        for f in finished.iter_mut() {
            let (kind, extra) = match &f.ended {
                Ended::Verdict { verdict, strength, stated, .. } if verdict == "passed" || verdict == "failed" => {
                    let Some(level) = level_of(strength) else {
                        f.ended = Ended::by_host("error", None);
                        continue;
                    };
                    let mut fields = vec![
                        ("verdict", json::string(verdict)),
                        ("strength", strength.clone()),
                        ("level", json::string(level)),
                    ];
                    fields.extend(stated.iter().cloned());
                    fields.push(("isolation", json::string(crate::status::ISOLATION[f.isolation])));
                    fields.push(("runs", Value::Array(f.receipts.clone())));
                    ("evidence", fields)
                }
                without => match explanation(without) {
                    Some(says) => says,
                    None => continue,
                },
            };
            let checkable = checks.iter().find(|c| c.binding == f.binding && c.name == f.name);
            let Some(c) = checkable.filter(|c| inputs_still_match(c, identity_of)) else {
                // A check without an answer keeps the outcome it had.
                if kind != "undecided" {
                    f.ended = Ended::by_host("error", None);
                }
                continue;
            };
            let mut fields = vec![
                ("obligation", json::string(&f.name)),
                ("preimage", c.preimage.clone()),
                ("core_key", json::string(&canonical::identity(&c.preimage))),
                ("platform", json::string(platform)),
                ("writer", json::string(writer)),
            ];
            fields.extend(extra);
            bodies.push((kind, json::object(fields)));
        }
        bodies
    }

    /// The identity of a file under `root` as it is now, following links, as
    /// an input is read again before recording.
    pub(super) fn reread(root: &Path) -> impl FnMut(&str) -> Option<String> + '_ {
        // Looked at before it is opened: a pipe or a device could block a read,
        // and is no file a check read; it is unreadable.
        move |path: &str| {
            let path = root.join(path);
            if !fs::metadata(&path).is_ok_and(|m| m.is_file()) {
                return None;
            }
            fs::read(&path).ok().map(|bytes| file_identity(&bytes))
        }
    }

    /// How long the run waits for the ledger's lock.
    pub(super) const LEDGER_WAIT: Duration = Duration::from_secs(60);

    /// Append the evidence and scheduling records to the run's ledger, all
    /// in one append. With none, nothing is touched. Any failure is
    /// `ledger-not-written`, after which nothing is done: nothing was written,
    /// and the next run checks those obligations again.
    ///
    /// Once the ledger's lock is held, `still_permitted` is asked again before
    /// the ledger is read: a ledger that has become the owner's, or is now
    /// reached through a link, is not written. A write that fails is undone
    /// under the same lock; one whose undoing cannot be confirmed says so in
    /// the detail.
    pub(super) fn record(
        root: &Path,
        ledger: &str,
        owner: &str,
        bodies: &[(&str, Value)],
        wait: Duration,
        writer: Option<crate::ledger::RecoverableWriter<'_>>,
    ) -> Step<Vec<String>> {
        if bodies.is_empty() {
            return Ok(Vec::new());
        }
        let path = root.join(ledger);
        let Some(text) = path.to_str() else {
            return stop("ledger-not-written", format!("{ledger}: a path that is not UTF-8"));
        };
        let permitted = || still_permitted(root, ledger, owner);
        let entries = bodies.iter().map(|(kind, body)| (*kind, body));
        let result = match writer {
            Some(writer) => crate::ledger::append_recoverable_if(writer, entries, wait, &permitted),
            None => crate::ledger::append_kinds_if(text, entries, wait, &permitted),
        };
        result.or_else(|e| {
            let refusal = not_written(ledger, e);
            stop(refusal.reason, refusal.detail)
        })
    }

    /// The refusal for an append to `ledger` that did not complete. A writer
    /// that confirmed the append and then could not be confirmed gone refuses
    /// the run with `teardown`, what it appended staying (decision 0051);
    /// anything else is `ledger-not-written`.
    pub(super) fn not_written(ledger: &str, e: crate::ledger::NotWritten) -> Stop {
        let (reason, why) = match e {
            crate::ledger::NotWritten::Teardown(d) => {
                ("teardown", format!("its entries were appended; {d}"))
            }
            crate::ledger::NotWritten::Unconfirmed(d) => (
                "ledger-not-written",
                format!("{d}; the ledger may hold part of this run's entries"),
            ),
            other => ("ledger-not-written", format!("{other:?}")),
        };
        Stop {
            reason,
            detail: format!("{ledger}: {why}"),
        }
    }

    /// A check that ended because its batch executor could not be confirmed
    /// gone (step 12): a result of its own, which no automatic retry takes,
    /// since the processes of that attempt may still be running against the
    /// same inputs. Only the host gives that reason: a provider's words for an
    /// `error` are kept as `said`.
    pub(super) fn ended_by_teardown(e: &Ended) -> bool {
        matches!(e, Ended::Verdict { verdict, reason: Some(reason), .. } if verdict == "error" && reason == "teardown")
    }

    fn writer_for(run: &RunInput) -> Option<crate::ledger::RecoverableWriter<'_>> {
        run.ledger_writer
            .as_deref()
            .map(|command| crate::ledger::RecoverableWriter {
                root: &run.status.root,
                ledger: &run.ledger,
                command,
                deadline: Duration::from_millis(run.status.deadline_ms),
            })
    }

    // Steps 11 to 14 together.

    /// Whether the run's ledger is still one it may write, checked again just
    /// before the write, with the checks step 1 made: reached without a link,
    /// and not the owner's ledger by name or, where both exist, as one file.
    /// Between this and the append nothing more is looked at: a link made in
    /// that moment is not seen.
    ///
    /// The owner's ledger is walked the same way. That is the status
    /// command's own rule for it (step 8: reached without a link at any step,
    /// a regular file if it exists, unreadable if a folder on its way cannot
    /// be entered), which step 14 applies again after the write; this only
    /// makes the run refuse before writing rather than after.
    fn still_permitted(root: &Path, ledger: &str, owner: &str) -> bool {
        disk_name(ledger) != disk_name(owner)
            && !link_on_the_way(root, ledger)
            && absent_or_regular(root, ledger)
            && absent_or_regular(root, owner)
            && surely_distinct(&root.join(ledger), &root.join(owner))
    }

    /// `rel` walked from `root` one step at a time, following no link: every
    /// step but the last a folder, and the last a regular file; or the walk
    /// ending, plainly, at a step that is not there, so nothing is there. A
    /// link or anything else at any step, or a step that cannot be looked at
    /// for any other reason, and the answer is no: a ledger is not written.
    fn absent_or_regular(root: &Path, rel: &str) -> bool {
        let steps: Vec<&str> = rel.split('/').collect();
        let mut here = root.to_path_buf();
        for (i, step) in steps.iter().enumerate() {
            here.push(step);
            match fs::symlink_metadata(&here) {
                Ok(m) if i + 1 == steps.len() => return m.file_type().is_file(),
                Ok(m) if m.file_type().is_dir() => {}
                Ok(_) => return false,
                Err(e) => return e.kind() == ErrorKind::NotFound,
            }
        }
        false
    }

    /// Whether two paths are surely not one file: one of them is plainly not
    /// there, or both are and the system says they are different files. If
    /// either cannot be looked at for another reason, no.
    fn surely_distinct(a: &Path, b: &Path) -> bool {
        let acceptable = |observed: &std::io::Result<fs::Metadata>| match observed {
            Ok(metadata) => metadata.is_file(),
            Err(error) => error.kind() == ErrorKind::NotFound,
        };
        let (left, right) = (fs::metadata(a), fs::metadata(b));
        if !acceptable(&left) || !acceptable(&right) {
            return false;
        }
        let (Ok(left), Ok(right)) = (left, right) else {
            return true;
        };
        #[cfg(unix)]
        {
            use std::os::unix::fs::MetadataExt;
            (left.dev(), left.ino()) != (right.dev(), right.ino())
        }
        #[cfg(windows)]
        {
            let _ = (left, right);
            file_id::same(a, b) == Some(false)
        }
        #[cfg(not(any(unix, windows)))]
        {
            let _ = (left, right);
            false
        }
    }

    /// Steps 11 to 13: every planned check on its binding's session, the runs
    /// to the executor in batches, and the verdicts that stand appended to the
    /// run's ledger. A session that breaks refuses the run before anything is
    /// written. The re-reading of inputs is `identity_of` (`reread` in a run).
    fn book_samples(run: &RunInput, plan: &Plan, checks: &[Checkable], lanes: &[Lane]) -> Step<BTreeMap<String, String>> {
        let mut assignments = BTreeMap::new();
        if plan.samples.is_empty() {
            return Ok(assignments);
        }
        let input = &run.status;
        let root = input.root.as_path();
        if !still_permitted(root, &run.ledger, &input.owner_ledger) {
            return stop("ledger-not-written", format!("{}: no longer a ledger this run may write", run.ledger));
        }
        let mut bookings = Vec::new();
        for (binding, name) in &plan.to_check {
            let Some((target, slot)) = plan.samples.get(name) else { continue };
            let takes = |check: &Checkable| lanes.iter().any(|lane| &lane.binding == binding && asked_under(&lane.checks_under, check).is_some());
            if !checks.iter().any(|check| &check.binding == binding && &check.name == name && takes(check)) {
                continue;
            }
            let body = json::object(vec![
                ("target", json::string(target)),
                ("slot", Value::Number(*slot)),
                ("writer", json::string(&input.writer)),
            ]);
            let identity = canonical::identity(&body);
            bookings.push(("sample-assignment", body));
            assignments.insert(name.clone(), identity);
        }
        record(root, &run.ledger, &input.owner_ledger, &bookings, LEDGER_WAIT, writer_for(run))?;
        Ok(assignments)
    }

    /// The result of a sample that this evidence is, if it was booked as one. What a sample is taken for includes
    /// the policy's isolation minimum, so a pass below it is none. A failure is one (decision 0094 rule 7).
    fn sample_result(body: &Value, assignments: &BTreeMap<String, String>, minimum: usize) -> Option<Value> {
        let assignment = assignments.get(body.text("obligation")?)?;
        let runs = body.opt("runs")?;
        let verdict = body.text("verdict")?;
        let counts = verdict == "failed" || crate::status::isolation_rank(body.opt("isolation")) >= minimum;
        if runs.array().is_empty() || !counts {
            return None;
        }
        let receipt = canonical::identity(&json::object(vec![
            ("assignment", json::string(assignment)),
            ("runs", runs.clone()),
        ]));
        Some(json::object(vec![
            ("assignment", json::string(assignment)),
            ("writer", json::string(body.text("writer")?)),
            ("receipt", json::string(&receipt)),
            ("verdict", json::string(verdict)),
        ]))
    }

    pub(super) fn finish(
        run: &RunInput,
        plan: &Plan,
        checks: &[Checkable],
        lanes: &mut [Lane],
        executor: &mut dyn Executor,
        identity_of: &mut dyn FnMut(&str) -> Option<String>,
        mut reader: Option<&mut host::DirectoryReader>,
    ) -> Step<Vec<Finished>> {
        let input = &run.status;
        let root = input.root.as_path();
        let assignments = book_samples(run, plan, checks, lanes)?;
        let mut check_round = |names: &[(String, String)], retry_identity: Option<&mut ReadIdentity<'_>>| {
            schedule_round(lanes, names, checks, executor, (root, run.batch_wait_floor, &assignments), reader.as_deref_mut(), retry_identity)
        };
        let mut finished: Vec<_> = check_round(&plan.to_check, None)?.into_iter().flatten().collect();
        let mut eligible: Vec<_> = (0..finished.len()).collect();
        for _ in 0..run.check_retries {
            let (positions, names): (Vec<_>, Vec<_>) = eligible.into_iter().filter_map(|index| {
                let item = &finished[index];
                let retryable = matches!(&item.ended, Ended::Verdict { verdict, .. } if verdict == "error" || verdict == "unavailable")
                    && !ended_by_teardown(&item.ended);
                retryable.then(|| (index, (item.binding.clone(), item.name.clone())))
            }).unzip();
            if names.is_empty() {
                break;
            }
            eligible = positions.into_iter().zip(check_round(&names, Some(&mut *identity_of))?)
                .filter_map(|(index, replacement)| {
                    finished[index] = replacement?;
                    Some(index)
                }).collect();
        }
        // Step 13 begins by ending every kept session and the output reader,
        // each in turn whatever came before it: one not confirmed gone refuses
        // the run, naming the first, before anything is recorded (decision 0051).
        let mut unconfirmed = None;
        for lane in lanes.iter_mut() {
            if let Err(teardown) = lane.channel.close() {
                unconfirmed.get_or_insert(format!("binding {}: {teardown}", lane.binding));
            }
        }
        if let Some(reader) = reader {
            if let Err(teardown) = reader.close() {
                unconfirmed.get_or_insert(format!("the output reader: {teardown}"));
            }
        }
        if let Some(detail) = unconfirmed {
            return stop("teardown", detail);
        }
        let mut bodies = Vec::new();
        let minimum = crate::status::isolation_rank(input.min_isolation.as_ref());
        for (kind, body) in records(&mut finished, checks, &input.platform, &input.writer, identity_of) {
            let sample = (kind == "evidence").then(|| sample_result(&body, &assignments, minimum)).flatten();
            bodies.push((kind, body));
            if let Some(sample) = sample {
                bodies.push(("sample-result", sample));
            }
        }
        if !bodies.is_empty() && !still_permitted(root, &run.ledger, &input.owner_ledger) {
            return stop(
                "ledger-not-written",
                format!("{}: no longer a ledger this run may write", run.ledger),
            );
        }
        record(root, &run.ledger, &input.owner_ledger, &bodies, LEDGER_WAIT, writer_for(run))?;
        // A check ended by a batch executor not confirmed gone leaves the run
        // unfinished: what else it reached is recorded above, and the run then
        // refuses, naming that check.
        let torn: Vec<String> = finished
            .iter()
            .filter(|f| ended_by_teardown(&f.ended))
            .map(|f| format!("{}/{}", f.binding, f.name))
            .collect();
        if !torn.is_empty() {
            return stop(
                "teardown",
                format!(
                    "{}: its batch executor could not be confirmed gone; not retried, nothing recorded for it",
                    torn.join(", ")
                ),
            );
        }
        Ok(finished)
    }

    /// The counts of step 14. Reuse, known unsupported and checks sum to obligations.
    /// The verdicts and refusals sum to checks.
    pub(super) fn counts(plan: &Plan, finished: &[Finished]) -> Value {
        let verdicts = |v: &str| {
            finished
                .iter()
                .filter(|f| matches!(&f.ended, Ended::Verdict { verdict, .. } if verdict == v))
                .count()
        };
        let refused = finished
            .iter()
            .filter(|f| matches!(f.ended, Ended::Refused(_)))
            .count();
        let n = |k: usize| Value::Number(k as i64);
        json::object(vec![
            ("obligations", n(plan.obligations)),
            ("reused", n(plan.reused.len())),
            ("known_unsupported", n(plan.known_unsupported)),
            ("checked", n(plan.to_check.len())),
            ("passed", n(verdicts("passed"))),
            ("failed", n(verdicts("failed"))),
            ("error", n(verdicts("error"))),
            ("unavailable", n(verdicts("unavailable"))),
            ("unsupported", n(verdicts("unsupported"))),
            ("refused", n(refused)),
            ("not_checkable", n(plan.not_checkable)),
        ])
    }

    /// `not_answered` (decision 0082 rule 3): each check of this run without a
    /// verdict, under the outcome `counts` has for it. A check that was refused,
    /// or that its run or the report of it ended, gives the host's reason. One
    /// that its provider's own final ended gives that final's words under a name
    /// of their own, so that nothing a provider says can stand as the host's.
    /// `records` drops either where the host changed the outcome because a file
    /// had changed.
    pub(super) fn not_answered(finished: &[Finished]) -> Value {
        let entries: Vec<Value> = finished
            .iter()
            .filter_map(|f| {
                let (ended, why) = match &f.ended {
                    Ended::Refused(reason) => ("refused", Some(("reason", *reason))),
                    Ended::Verdict { verdict, .. } if verdict == "passed" || verdict == "failed" => return None,
                    Ended::Verdict { verdict, reason, said, .. } => {
                        let words = said.as_deref().map(|words| ("provider_reason", words));
                        (verdict.as_str(), words.or(reason.as_deref().map(|reason| ("reason", reason))))
                    }
                };
                let mut fields = vec![
                    ("binding", json::string(&f.binding)),
                    ("name", json::string(&f.name)),
                    ("ended", json::string(ended)),
                ];
                fields.extend(why.map(|(key, words)| (key, json::string(words))));
                Some(json::object(fields))
            })
            .collect();
        canonical_set(&entries)
    }

    /// Step 14's reading: the ledgers read again as in step 8, and J judged
    /// again with their entries. Nothing is asked of a provider. A refusal here
    /// leaves what step 13 appended where it is.
    pub(super) fn rejudge(input: &Input, mut s: Snapshot) -> Step<Snapshot> {
        let read = ledgers(input)?;
        if let Some(steps) = s.judged.opt_mut("steps") {
            *steps = steps_of(&read.entries);
        }
        s.report = final_report(&s.judged)?;
        s.read = read;
        Ok(s)
    }

    /// Steps 11 to 14 on what `prepare` gave. The sessions kept in the
    /// snapshot stay open until the checks are done, and are closed by
    /// `finish` before anything is recorded, or as the snapshot is dropped on
    /// a refusal before then.
    pub(super) fn complete(
        run: &RunInput,
        mut snapshot: Snapshot,
        plan: &Plan,
        executor: &mut dyn Executor,
        reader: Option<&mut host::DirectoryReader>,
    ) -> Step<Value> {
        let root = run.status.root.clone();
        let finished = {
            let mut lanes: Vec<Lane> = snapshot
                .obligations
                .kept
                .iter_mut()
                .map(|k| Lane {
                    binding: k.binding.clone(),
                    channel: &mut k.session,
                    checks_under: k.checks_under.clone(),
                    declared: k.declared.clone(),
                    strengths: k.strengths.clone(),
                })
                .collect();
            let mut now = reread(&root);
            finish(run, plan, &snapshot.obligations.checks, &mut lanes, executor, &mut now, reader)?
        };
        let counts = counts(plan, &finished);
        let not_answered = not_answered(&finished);
        let snapshot = rejudge(&run.status, snapshot)?;
        // Every kept session was closed in `finish`, its `shutdown` noted,
        // before the transcript is written.
        let mut answer = output(&run.status, snapshot);
        if let Value::Object(fields) = &mut answer {
            fields.push(("counts".to_owned(), counts));
            fields.push(("not_answered".to_owned(), not_answered));
        }
        if let (Some(rel), Some(recorder)) = (&run.transcript, &run.status.recorder) {
            let messages = recorder.borrow().clone();
            write_transcript(&run.status.root, rel, &messages)?;
        }
        Ok(answer)
    }

    /// Write the transcript as a new file: never over one that is there, and
    /// not through a link. It comes after the verdicts are recorded, so a
    /// transcript that cannot be written is `transcript-not-written` and the
    /// verdicts stay recorded. A file this made and could not finish is removed.
    pub(super) fn write_transcript(root: &Path, rel: &str, messages: &[Value]) -> Step<()> {
        let not_written = |why: String| stop("transcript-not-written", format!("{rel}: {why}"));
        if link_on_the_way(root, rel) {
            return not_written("now reached through a link".to_owned());
        }
        let path = root.join(rel);
        let mut f = match fs::OpenOptions::new().write(true).create_new(true).open(&path) {
            Ok(f) => f,
            Err(e) => return not_written(e.to_string()),
        };
        let text = json::encode(&Value::Array(messages.to_vec()));
        match f.write_all(text.as_bytes()).and_then(|_| f.sync_all()) {
            Ok(()) => Ok(()),
            Err(e) => {
                drop(f);
                let _ = fs::remove_file(&path);
                not_written(e.to_string())
            }
        }
    }

    /// A whole run with the site's executor, writing the transcript when the
    /// input names one: what `run_answer` answers.
    pub(super) fn run_native(raw: &[u8]) -> Step<Value> {
        let (run, snapshot, plan, mut reader) = prepare(raw)?;
        if run.resumable_executor {
            let identity = run.submission_executor.as_deref().expect("session input has an executor identity");
            let mut executor = resumable_executor::Resumable { run: &run, identity };
            return complete(&run, snapshot, &plan, &mut executor, reader.as_mut());
        }
        let mut executor = Native {
            command: &run.executor,
            root: &run.status.root,
            journal: run.submission_executor.as_deref().map(|executor| (&run, executor)),
        };
        complete(&run, snapshot, &plan, &mut executor, reader.as_mut())
    }

    #[cfg(test)]
    mod record_tests {
        use super::*;

        const A: &str = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        const B: &str = "sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
        const OWNER: &str = "records/owner.ledger";

        fn v(s: &str) -> Value {
            json::parse(s.as_bytes()).unwrap()
        }
        fn checkable(name: &str, inputs: &[(&str, &str)]) -> Checkable {
            Checkable {
                binding: "t".to_owned(),
                name: name.to_owned(),
                obligation: Value::Object(vec![]),
                inputs: Files::new(inputs.iter().map(|(p, i)| (p.to_string(), i.to_string())).collect()),
                tools: Value::Array(vec![]),
                platform: Value::Object(vec![]),
                preimage: v(&format!(r#"{{"obligation":"key-of-{name}","kind":"check"}}"#)),
            }
        }
        fn ended(name: &str, e: Ended) -> Finished {
            let receipt = json::object(vec![
                ("number", Value::Number(1)),
                ("key", json::string(A)),
                ("report", json::string(B)),
            ]);
            Finished { binding: "t".to_owned(), name: name.to_owned(), runs: 1, receipts: vec![receipt], isolation: 1, ended: e }
        }
        fn verdict(v: &str, strength: Value) -> Ended {
            Ended::Verdict { verdict: v.to_owned(), strength, stated: vec![], reason: None, said: None }
        }
        /// What a provider's own final leaves that gives no verdict.
        fn said(v: &str, words: Option<&str>) -> Ended {
            let words = words.map(str::to_owned);
            let reason = words.clone().filter(|w| v == "unsupported" && crate::status::is_reason(w));
            Ended::Verdict { verdict: v.to_owned(), strength: Value::Null, stated: vec![], reason, said: words }
        }
        /// Decisions 0080 and 0082 rule 3. The kit judges the same through whole runs; here each ending stands alone.
        #[test]
        fn an_ending_without_a_verdict_says_who_gave_its_reason() {
            let finished = vec![
                ended("o1", verdict("passed", Value::Null)),
                ended("o2", said("unsupported", Some("no-build"))),
                ended("o3", Ended::Refused("bad-verdict")),
                ended("o4", said("error", Some("teardown"))),
                ended("o5", said("unavailable", None)),
                ended("o6", verdict("failed", Value::Null)),
                ended("o7", Ended::by_host("error", Some("timed-out"))),
            ];
            let expected = v(r#"[{"binding":"t","ended":"error","name":"o4","provider_reason":"teardown"},
                {"binding":"t","ended":"error","name":"o7","reason":"timed-out"},
                {"binding":"t","ended":"refused","name":"o3","reason":"bad-verdict"},
                {"binding":"t","ended":"unavailable","name":"o5"},
                {"binding":"t","ended":"unsupported","name":"o2","provider_reason":"no-build"}]"#);
            assert_eq!(json::encode(&not_answered(&finished)), json::encode(&expected));
        }
        /// Decision 0080. Two of these endings no kit case brings about: a batch that is not answered in
        /// time takes a minute, and an executor that cannot be confirmed gone needs a broken system.
        #[test]
        fn why_a_check_has_no_answer_is_recorded_unless_it_never_started_or_may_still_run() {
            let left = |e: Ended, now: &str| {
                let (mut finished, checks) = (vec![ended("o1", e)], [checkable("o1", &[("a.txt", A)])]);
                let bodies = records(&mut finished, &checks, "linux/x86_64", "w", &mut files(&[("a.txt", Some(now))]));
                let whose = |body: &Value| ["obligation", "platform", "writer"].map(|f| body.text(f).unwrap().to_owned());
                let fields = |kind: &str| if kind == "unsupported" { 6 } else { 8 };
                assert!(bodies.iter().all(|(kind, body)| whose(body) == ["o1", "linux/x86_64", "w"] && body.object().len() == fields(kind)));
                let says = bodies.iter().map(|(kind, body)| {
                    let words = ["outcome", "reason", "by"].iter().filter_map(|field| body.text(field));
                    std::iter::once(*kind).chain(words).collect::<Vec<_>>().join(" ")
                });
                (verdict_of(&finished[0]).to_owned(), says.collect::<Vec<_>>())
            };
            for (e, ends, says) in [
                (Ended::by_host("error", Some("batch-timed-out")), "error", "undecided error batch-timed-out host"),
                (Ended::by_host("unavailable", Some("executor-unavailable")), "unavailable", "undecided unavailable executor-unavailable host"),
                (Ended::Refused("bad-final"), "bad-final", "undecided error bad-final host"),
                (said("error", Some("too-many-states")), "error", "undecided error too-many-states provider"),
                (said("error", Some("Too many states.")), "error", "undecided error no-reason-given host"),
                (said("error", None), "error", "undecided error no-reason-given host"),
                // The host's words from a provider are the provider's, and mean nothing of what they mean for the host.
                (said("error", Some("teardown")), "error", "undecided error teardown provider"),
                (said("error", Some("check-not-offered")), "error", "undecided error check-not-offered provider"),
                (Ended::by_host("error", Some("teardown")), "error", ""),
                (Ended::Refused("check-not-offered"), "check-not-offered", ""),
                (said("unsupported", Some("no-build")), "unsupported", "unsupported no-build"),
                (said("unsupported", Some("No.")), "unsupported", "unsupported no-reason-given"),
            ] {
                let says: Vec<String> = [says].iter().filter(|s| !s.is_empty()).map(|s| s.to_string()).collect();
                assert_eq!(left(e, A), (ends.to_owned(), says));
            }
            // The key of a check whose file changed no longer names what was checked. How it ended stands as it was counted.
            assert_eq!(left(Ended::Refused("bad-final"), B), ("bad-final".to_owned(), vec![]));
            assert_eq!(left(Ended::by_host("unavailable", Some("executor-unavailable")), B), ("unavailable".to_owned(), vec![]));
            assert_eq!(left(said("unsupported", Some("No.")), B), ("error".to_owned(), vec![]));
        }
        /// Every check of the scripted run: two verdicts, two endings that leave no entry, and two unsupported ones without a reason.
        fn run() -> (Vec<Finished>, Vec<Checkable>) {
            let finished = vec![
                ended("o1", verdict("passed", v(r#"{"class":"model","rank":"bounded","note":"n"}"#))),
                ended("o2", verdict("failed", v(r#"{"class":"model","rank":"documented"}"#))),
                ended("o3", Ended::Refused("check-not-offered")),
                ended("o4", Ended::by_host("error", Some("teardown"))),
                ended("o5", verdict("unsupported", Value::Null)),
                ended("o6", verdict("unsupported", Value::Null)),
            ];
            let checks = ["o1", "o2", "o3", "o4", "o5", "o6"]
                .iter()
                .map(|n| checkable(n, &[("a.txt", A), ("b.txt", B)]))
                .collect();
            (finished, checks)
        }
        /// The files as they are now.
        fn files<'a>(now: &'a [(&'a str, Option<&'a str>)]) -> impl FnMut(&str) -> Option<String> + 'a {
            move |path: &str| {
                now.iter()
                    .find(|(p, _)| *p == path)
                    .and_then(|(_, i)| i.map(str::to_owned))
            }
        }
        fn verdict_of(f: &Finished) -> &str {
            match &f.ended {
                Ended::Verdict { verdict, .. } => verdict,
                Ended::Refused(r) => r,
            }
        }
        fn scratch(name: &str) -> PathBuf {
            let dir = std::env::temp_dir().join(format!("dodona-record-{}-{name}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            dir
        }
        fn read_back(path: &Path) -> Value {
            let asked = json::object(vec![("ledger", json::string(path.to_str().unwrap()))]);
            crate::ledger::read(&asked).unwrap()
        }

        #[test]
        fn only_final_passed_and_failed_verdicts_become_evidence() {
            let (mut finished, checks) = run();
            let mut now = files(&[("a.txt", Some(A)), ("b.txt", Some(B))]);
            let bodies = records(&mut finished, &checks, "linux/x86_64", "w", &mut now);
            assert_eq!(bodies.iter().map(|(kind, _)| *kind).collect::<Vec<_>>(), ["evidence", "evidence", "unsupported", "unsupported"]);
            let (first, second) = (&bodies[0].1, &bodies[1].1);
            assert_eq!(first.text("obligation"), Some("o1"));
            assert_eq!(second.text("obligation"), Some("o2"));
            // The key the check was measured under, and its own identity.
            assert_eq!(json::encode(first.get("preimage")), json::encode(&checks[0].preimage));
            assert_eq!(first.text("core_key"), Some(canonical::identity(&checks[0].preimage).as_str()));
            assert_eq!(first.text("platform"), Some("linux/x86_64"));
            assert_eq!(first.text("writer"), Some("w"));
            assert_eq!(first.text("verdict"), Some("passed"));
            // The provider's strength exactly, and the level read from its rank.
            assert_eq!(first.get("strength").text("note"), Some("n"));
            assert_eq!(first.text("level"), Some("bounded"));
            assert_eq!(second.text("verdict"), Some("failed"));
            assert_eq!(second.text("level"), Some("asserted"));
            // Exactly these fields.
            let fields: Vec<&str> = first.object().iter().map(|(k, _)| k.as_str()).collect();
            assert_eq!(
                fields,
                ["obligation", "preimage", "core_key", "platform", "writer", "verdict", "strength", "level", "isolation", "runs"]
            );
            assert_eq!(first.text("isolation"), Some("best-effort"));
            assert_eq!(json::encode(first.get("runs")), json::encode(&Value::Array(finished[0].receipts.clone())));
            // Nothing else changed its verdict.
            let left: Vec<&str> = finished.iter().map(verdict_of).collect();
            assert_eq!(left, ["passed", "failed", "check-not-offered", "error", "unsupported", "unsupported"]);
        }

        #[test]
        fn an_input_changed_or_unreadable_since_the_check_is_an_error_and_is_not_recorded() {
            let (mut finished, checks) = run();
            // b.txt changed: neither verdict stands.
            let mut changed = files(&[("a.txt", Some(A)), ("b.txt", Some(A))]);
            assert!(records(&mut finished, &checks, "p", "w", &mut changed).is_empty());
            assert_eq!(verdict_of(&finished[0]), "error");
            assert_eq!(verdict_of(&finished[1]), "error");
            assert!(matches!(&finished[0].ended, Ended::Verdict { strength: Value::Null, .. }));
            // a.txt cannot be read.
            let (mut finished, checks) = run();
            let mut gone = files(&[("a.txt", None), ("b.txt", Some(B))]);
            assert!(records(&mut finished, &checks, "p", "w", &mut gone).is_empty());
            assert_eq!(verdict_of(&finished[0]), "error");
            // With nothing to record, nothing is touched: not even the ledger's folder.
            let root = scratch("nothing");
            assert_eq!(record(&root, "l/run.ledger", OWNER, &[], Duration::from_millis(10), None).ok(), Some(vec![]));
            assert!(!root.join("l").exists());
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn verdicts_are_appended_in_one_append_under_one_lock() {
            let (mut finished, checks) = run();
            let mut now = files(&[("a.txt", Some(A)), ("b.txt", Some(B))]);
            let bodies = records(&mut finished, &checks, "linux/x86_64", "w", &mut now);
            let root = scratch("two");
            let ids = match record(&root, "l/run.ledger", OWNER, &bodies, Duration::from_millis(100), None) {
                Ok(ids) => ids,
                Err(s) => panic!("{} {}", s.reason, s.detail),
            };
            let read = read_back(&root.join("l/run.ledger"));
            let entries = read.get("entries").array();
            assert_eq!(entries.len(), 4);
            assert!(matches!(read.get("torn"), Value::Bool(false)));
            for (entry, (kind, body)) in entries.iter().zip(&bodies) {
                assert_eq!(entry.text("kind"), Some(*kind));
                assert_eq!(json::encode(entry.get("body")), json::encode(body));
            }
            // Chained in order, and the identities given back are theirs.
            assert_eq!(entries[1].text("previous"), Some(canonical::identity(&entries[0]).as_str()));
            assert_eq!(ids, entries.iter().map(canonical::identity).collect::<Vec<_>>());
            // The lock was released.
            assert!(!root.join("l/run.ledger.lock").exists());
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn a_torn_ending_is_cut_off_and_older_entries_keep_their_order() {
            let root = scratch("torn");
            let ledger = root.join("run.ledger");
            let path = ledger.to_str().unwrap();
            let first = crate::ledger::append_entries(path, "note", &[v(r#"{"n":1}"#)], Duration::ZERO).unwrap();
            let mut bytes = fs::read(&ledger).unwrap();
            bytes.extend_from_slice(b"dodona1 99 abc {\"previ");
            fs::write(&ledger, &bytes).unwrap();
            assert!(matches!(read_back(&ledger).get("torn"), Value::Bool(true)));
            record(&root, "run.ledger", OWNER, &[("unsupported", v(r#"{"n":2}"#)), ("evidence", v(r#"{"n":3}"#))], Duration::ZERO, None).ok().unwrap();
            let read = read_back(&ledger);
            let entries = read.get("entries").array();
            assert!(matches!(read.get("torn"), Value::Bool(false)));
            assert_eq!(entries.len(), 3);
            assert_eq!(canonical::identity(&entries[0]), first[0]);
            assert_eq!(entries[0].text("kind"), Some("note"));
            assert_eq!(entries[1].text("previous"), Some(first[0].as_str()));
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn a_corrupt_ledger_is_not_written() {
            let root = scratch("corrupt");
            let ledger = root.join("run.ledger");
            fs::write(&ledger, b"garbage\n").unwrap();
            let got = record(&root, "run.ledger", OWNER, &[("evidence", v("{}"))], Duration::ZERO, None);
            assert_eq!(got.err().map(|s| s.reason), Some("ledger-not-written"));
            assert_eq!(fs::read(&ledger).unwrap(), b"garbage\n");
            assert!(!root.join("run.ledger.lock").exists());
            assert_eq!(
                crate::ledger::append_entries(ledger.to_str().unwrap(), "evidence", &[v("{}")], Duration::ZERO),
                Err(crate::ledger::NotWritten::Corrupt(1))
            );
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn a_lock_held_by_another_is_waited_for_and_left_alone() {
            let root = scratch("locked");
            let lock = root.join("run.ledger.lock");
            fs::write(&lock, b"").unwrap();
            let begun = Instant::now();
            let got = record(&root, "run.ledger", OWNER, &[("evidence", v("{}"))], Duration::from_millis(50), None);
            assert_eq!(got.err().map(|s| s.reason), Some("ledger-not-written"));
            assert!(begun.elapsed() >= Duration::from_millis(50));
            // Nothing written, and the other holder's lock still there.
            assert!(!root.join("run.ledger").exists());
            assert!(lock.exists());
            let _ = fs::remove_dir_all(&root);
        }

        /// A disk standing in for the ledger file, failing as it is told.
        struct Disk {
            data: Vec<u8>,
            /// An append writes only this many bytes and then fails.
            short_write: Option<usize>,
            /// How many syncs fail, from the first.
            failing_syncs: usize,
            /// Cutting the file fails once anything has been appended.
            cut_fails_after_write: bool,
            wrote: bool,
        }
        impl crate::ledger::LedgerFile for Disk {
            fn set_len(&mut self, len: u64) -> std::io::Result<()> {
                if self.wrote && self.cut_fails_after_write {
                    return Err(std::io::ErrorKind::Other.into());
                }
                self.data.truncate(len as usize);
                Ok(())
            }
            fn append(&mut self, bytes: &[u8]) -> std::io::Result<()> {
                self.wrote = true;
                match self.short_write {
                    Some(k) => {
                        self.data.extend_from_slice(&bytes[..k.min(bytes.len())]);
                        Err(std::io::ErrorKind::WriteZero.into())
                    }
                    None => {
                        self.data.extend_from_slice(bytes);
                        Ok(())
                    }
                }
            }
            fn sync(&mut self) -> std::io::Result<()> {
                if self.failing_syncs > 0 {
                    self.failing_syncs -= 1;
                    return Err(std::io::ErrorKind::Other.into());
                }
                Ok(())
            }
        }
        /// A ledger of one whole entry and a torn ending.
        fn disk() -> Disk {
            Disk {
                data: b"AAA\nTORN".to_vec(),
                short_write: None,
                failing_syncs: 0,
                cut_fails_after_write: false,
                wrote: false,
            }
        }
        const LINES: &[u8] = b"L1\nL2\n";

        #[test]
        fn a_write_that_fails_leaves_none_of_its_entries() {
            use crate::ledger::{write_lines, NotWritten};
            // Control: a write that succeeds cuts the torn ending and adds both lines.
            let mut ok = disk();
            assert_eq!(write_lines(&mut ok, 4, LINES), Ok(()));
            assert_eq!(ok.data, b"AAA\nL1\nL2\n");
            // A short write: cut back to the last whole entry before this append.
            let mut short = Disk { short_write: Some(4), ..disk() };
            assert!(matches!(write_lines(&mut short, 4, LINES), Err(NotWritten::Failed(_))));
            assert_eq!(short.data, b"AAA\n");
            // Everything written but the sync fails: cut back too, and synced.
            let mut unsynced = Disk { failing_syncs: 1, ..disk() };
            assert!(matches!(write_lines(&mut unsynced, 4, LINES), Err(NotWritten::Failed(_))));
            assert_eq!(unsynced.data, b"AAA\n");
            // Red: when cutting back fails too, a complete first entry of this
            // append stays, which is what the cut-back above prevents; and the
            // answer says the ledger's state is not known.
            let mut stuck = Disk { short_write: Some(4), cut_fails_after_write: true, ..disk() };
            assert!(matches!(write_lines(&mut stuck, 4, LINES), Err(NotWritten::Unconfirmed(_))));
            assert_eq!(stuck.data, b"AAA\nL1\nL");
            // And when the sync after cutting back fails, it is not confirmed either.
            let mut twice = Disk { failing_syncs: 2, ..disk() };
            assert!(matches!(write_lines(&mut twice, 4, LINES), Err(NotWritten::Unconfirmed(_))));
        }

        #[test]
        fn the_ledger_is_judged_again_once_its_lock_is_held() {
            use crate::ledger::{append_entries_if, NotWritten};
            let root = scratch("in-lock");
            let ledger = root.join("run.ledger");
            let path = ledger.to_str().unwrap().to_owned();
            let lock = format!("{path}.lock");
            // The check is asked while the lock is held.
            let asked_under_lock = std::cell::Cell::new(false);
            let ids = append_entries_if(&path, "evidence", &[v("{}")], Duration::ZERO, &|| {
                asked_under_lock.set(Path::new(&lock).exists());
                true
            });
            assert_eq!(ids.map(|i| i.len()), Ok(1));
            assert!(asked_under_lock.get());
            // A check that fails under the lock: nothing read or written, lock released.
            let before = fs::read(&ledger).unwrap();
            let refused = append_entries_if(&path, "evidence", &[v("{}")], Duration::ZERO, &|| false);
            assert_eq!(refused, Err(NotWritten::NotPermitted));
            assert_eq!(fs::read(&ledger).unwrap(), before);
            assert!(!Path::new(&lock).exists());
            // Through `record`: a run's ledger that is the owner's by name is refused under the lock.
            let got = record(&root, "run.ledger", "Run.Ledger", &[("evidence", v("{}"))], Duration::ZERO, None);
            assert_eq!(got.err().map(|s| s.reason), Some("ledger-not-written"));
            assert_eq!(fs::read(&ledger).unwrap(), before);
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn only_an_absent_or_regular_ledger_is_written() {
            let root = scratch("kinds");
            // Both absent, or both regular and distinct: permitted.
            assert!(still_permitted(&root, "l/run.ledger", OWNER));
            fs::create_dir_all(root.join("l")).unwrap();
            fs::create_dir_all(root.join("records")).unwrap();
            fs::write(root.join("l/run.ledger"), b"").unwrap();
            fs::write(root.join(OWNER), b"").unwrap();
            assert!(still_permitted(&root, "l/run.ledger", OWNER));
            // A folder where the run's ledger or the owner's should be: not.
            fs::create_dir_all(root.join("l/dir.ledger")).unwrap();
            assert!(!still_permitted(&root, "l/dir.ledger", OWNER));
            fs::create_dir_all(root.join("records/dir.ledger")).unwrap();
            assert!(!still_permitted(&root, "l/run.ledger", "records/dir.ledger"));
            // A file where a folder on the way should be: the walk finds it
            // before asking for the path beyond, on every system.
            fs::write(root.join("flat"), b"").unwrap();
            assert!(!still_permitted(&root, "flat/run.ledger", OWNER));
            assert!(!still_permitted(&root, "l/run.ledger", "flat/owner.ledger"));
            // A step that is plainly not there: nothing is there.
            assert!(still_permitted(&root, "new/deeper/run.ledger", OWNER));
            // Through `record`, a folder at the ledger's path is not written.
            let got = record(&root, "l/dir.ledger", OWNER, &[("evidence", v("{}"))], Duration::ZERO, None);
            assert_eq!(got.err().map(|s| s.reason), Some("ledger-not-written"));
            assert!(!root.join("l/dir.ledger.lock").exists());
            let _ = fs::remove_dir_all(&root);
        }

        #[cfg(unix)]
        #[test]
        fn an_owners_ledger_reached_through_a_link_stops_the_write() {
            // Status step 8 refuses an owner's ledger reached through a link
            // (`owner-ledger-link`), and step 14 would refuse after the write;
            // the run refuses before it instead.
            let root = scratch("owner-link");
            fs::write(root.join("elsewhere.ledger"), b"").unwrap();
            fs::create_dir_all(root.join("records")).unwrap();
            std::os::unix::fs::symlink(root.join("elsewhere.ledger"), root.join(OWNER)).unwrap();
            assert!(!still_permitted(&root, "l/run.ledger", OWNER));
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn shutdown_is_noted_only_when_it_was_written() {
            let recorder = Recorder::default();
            note_to(Some(&recorder), "provider", &v(r#"{"type":"request"}"#));
            note_to(Some(&recorder), "kernel", &v(r#"{"type":"result"}"#));
            note_shutdown(Some(&recorder), false);
            assert_eq!(recorder.borrow().len(), 2);
            note_shutdown(Some(&recorder), true);
            let kept = recorder.borrow();
            assert_eq!(kept.len(), 3);
            // In the order noted, the shutdown last, as sent.
            let to: Vec<&str> = kept.iter().map(|e| e.text("to").unwrap()).collect();
            assert_eq!(to, ["provider", "kernel", "provider"]);
            assert_eq!(kept[2].get("message").text("type"), Some("shutdown"));
            // With no recorder, nothing is kept and nothing fails.
            note_shutdown(None, true);
        }

        #[cfg(unix)]
        #[test]
        fn a_ledger_that_is_a_link_to_nothing_is_not_absent() {
            let root = scratch("dangling");
            std::os::unix::fs::symlink(root.join("nowhere"), root.join("run.ledger")).unwrap();
            assert!(!still_permitted(&root, "run.ledger", OWNER));
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn an_input_that_is_not_a_regular_file_is_unreadable() {
            let root = scratch("reread");
            fs::write(root.join("a.txt"), b"data").unwrap();
            fs::create_dir_all(root.join("folder")).unwrap();
            let mut now = reread(&root);
            assert_eq!(now("a.txt"), Some(file_identity(b"data")));
            assert_eq!(now("folder"), None);
            assert_eq!(now("missing"), None);
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn a_transcript_is_written_once_as_a_new_file() {
            let root = scratch("transcript");
            let said = vec![
                v(r#"{"to":"provider","message":{"type":"shutdown"}}"#),
                v(r#"{"to":"kernel","message":{"type":"manifest"}}"#),
            ];
            assert!(write_transcript(&root, "t.json", &said).is_ok());
            let kept = json::parse(&fs::read(root.join("t.json")).unwrap()).unwrap();
            assert_eq!(kept.array().len(), 2);
            assert_eq!(kept.array()[0].text("to"), Some("provider"));
            // Never over a file that is there; that file is left as it was.
            let again = write_transcript(&root, "t.json", &[]);
            assert_eq!(again.err().map(|s| s.reason), Some("transcript-not-written"));
            assert_eq!(json::parse(&fs::read(root.join("t.json")).unwrap()).unwrap().array().len(), 2);
            let _ = fs::remove_dir_all(&root);
        }

        #[cfg(unix)]
        #[test]
        fn a_transcript_now_behind_a_link_is_not_written() {
            let root = scratch("transcript-link");
            fs::create_dir_all(root.join("real")).unwrap();
            std::os::unix::fs::symlink(root.join("real"), root.join("lk")).unwrap();
            let got = write_transcript(&root, "lk/t.json", &[]);
            assert_eq!(got.err().map(|s| s.reason), Some("transcript-not-written"));
            assert!(!root.join("real/t.json").exists());
            let _ = fs::remove_dir_all(&root);
        }
    }

    #[cfg(test)]
    mod executor_tests {
        use super::*;
        use std::sync::atomic::{AtomicBool, Ordering as AtomicOrdering};
        use std::sync::{Arc, Mutex};

        /// Opened when the fake tree is ended, as ending a real tree closes
        /// the pipe ends its processes held: what waits on it is let go.
        #[derive(Clone)]
        struct Gate(Arc<(Mutex<bool>, std::sync::Condvar)>);
        impl Gate {
            fn new() -> Gate {
                Gate(Arc::new((Mutex::new(false), std::sync::Condvar::new())))
            }
            fn open(&self) {
                *self.0 .0.lock().unwrap() = true;
                self.0 .1.notify_all();
            }
            fn wait(&self) {
                let mut open = self.0 .0.lock().unwrap();
                while !*open {
                    open = self.0 .1.wait(open).unwrap();
                }
            }
        }
        /// A started executor, scripted: it exits at a set time, or never.
        struct Fake {
            exits: Option<(Instant, bool)>,
            ended: Arc<AtomicBool>,
            gate: Gate,
            /// How its ending goes.
            ending: Ending,
        }
        impl Started for Fake {
            fn exit_status(&mut self) -> Option<bool> {
                self.exits.filter(|(at, _)| Instant::now() >= *at).map(|(_, ok)| ok)
            }
            fn end_tree(&mut self) -> Ending {
                self.ended.store(true, AtomicOrdering::SeqCst);
                self.gate.open();
                self.ending.clone()
            }
        }
        fn fake(exits: Option<(Duration, bool)>) -> (Fake, Arc<AtomicBool>, Gate) {
            let ended = Arc::new(AtomicBool::new(false));
            let gate = Gate::new();
            let f = Fake {
                exits: exits.map(|(after, ok)| (Instant::now() + after, ok)),
                ended: ended.clone(),
                gate: gate.clone(),
                ending: Ok(()),
            };
            (f, ended, gate)
        }
        /// Output that gives some bytes and then does not end until the tree
        /// is ended: a process the executor started still holds it open.
        struct HeldOpen {
            first: Vec<u8>,
            gate: Gate,
        }
        impl IoRead for HeldOpen {
            fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
                if !self.first.is_empty() {
                    let n = self.first.len().min(buf.len());
                    buf[..n].copy_from_slice(&self.first[..n]);
                    self.first.drain(..n);
                    return Ok(n);
                }
                self.gate.wait();
                Ok(0)
            }
        }
        fn held_open(first: &[u8], gate: &Gate) -> Box<dyn IoRead + Send> {
            Box::new(HeldOpen { first: first.to_vec(), gate: gate.clone() })
        }
        /// Input nobody reads: a write blocks until the tree is ended, and then
        /// fails, as a write to a pipe whose reader is gone does.
        struct NeverRead(Gate);
        impl IoWrite for NeverRead {
            fn write(&mut self, _: &[u8]) -> std::io::Result<usize> {
                self.0.wait();
                Err(std::io::ErrorKind::BrokenPipe.into())
            }
            fn flush(&mut self) -> std::io::Result<()> {
                Ok(())
            }
        }
        /// Input whose reader is already gone: every write fails at once.
        struct Broken;
        impl IoWrite for Broken {
            fn write(&mut self, _: &[u8]) -> std::io::Result<usize> {
                Err(std::io::ErrorKind::BrokenPipe.into())
            }
            fn flush(&mut self) -> std::io::Result<()> {
                Ok(())
            }
        }
        fn writer(w: impl IoWrite + Send + 'static) -> Option<Box<dyn IoWrite + Send>> {
            Some(Box::new(w))
        }
        type KeptInput = (Option<Box<dyn IoWrite + Send>>, Arc<Mutex<Vec<u8>>>);

        fn kept() -> KeptInput {
            let bytes = Arc::new(Mutex::new(Vec::new()));
            (writer(Kept(bytes.clone())), bytes)
        }
        const ANSWER: &[u8] = b"{\"ended\":true,\"reports\":[]}\n";
        /// The batch, with whether every worker was joined in the reap limit.
        fn awaited(
            f: &mut Fake,
            stdin: Option<Box<dyn IoWrite + Send>>,
            stdout: Box<dyn IoRead + Send>,
            input: &[u8],
            until: Instant,
        ) -> (String, bool) {
            let (b, joined) = await_batch_reaped(f, stdin, stdout, input.to_vec(), until, REAP_LIMIT);
            (kind(&b), joined)
        }
        /// Input that keeps what it is given.
        struct Kept(Arc<Mutex<Vec<u8>>>);
        impl IoWrite for Kept {
            fn write(&mut self, b: &[u8]) -> std::io::Result<usize> {
                self.0.lock().unwrap().extend_from_slice(b);
                Ok(b.len())
            }
            fn flush(&mut self) -> std::io::Result<()> {
                Ok(())
            }
        }
        /// A reader that gives one byte at a time, so a line feed can fall anywhere.
        struct Trickle(std::io::Cursor<Vec<u8>>);
        impl IoRead for Trickle {
            fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
                let n = 1.min(buf.len());
                self.0.read(&mut buf[..n])
            }
        }
        fn out(bytes: &[u8]) -> Box<dyn IoRead + Send> {
            Box::new(std::io::Cursor::new(bytes.to_vec()))
        }
        fn soon() -> Instant {
            Instant::now() + Duration::from_millis(300)
        }
        fn kind(b: &Batch) -> String {
            match b {
                Batch::Failed => "failed".into(),
                Batch::TimedOut => "timed-out".into(),
                Batch::Answered(v) => json::encode(v),
                Batch::Each(each) => format!("{each:?}"),
                Batch::TooLong => "too-long".into(),
                Batch::Teardown => "teardown".into(),
            }
        }

        #[test]
        fn the_first_line_is_kept_and_the_rest_is_drained_unread() {
            use host::FirstLine::{Line, TooLong, Unended};
            let first_line_of = |out: &mut dyn IoRead| host::first_line(out);
            let text = b"{\"ended\":true,\"reports\":[]}\nnot json {{{ \xff\nmore";
            let want = Line(b"{\"ended\":true,\"reports\":[]}\n".to_vec());
            assert_eq!(first_line_of(&mut &text[..]), want);
            let trickled = first_line_of(&mut Trickle(std::io::Cursor::new(text.to_vec())));
            assert_eq!(trickled, want);
            // No line feed at all: no answer.
            assert_eq!(first_line_of(&mut &b"{\"ended\":true}"[..]), Unended);
            // A first line up to the cap, its line feed included, is kept whole
            // (issue 211; it was "of any length" before the cap).
            let long = format!("{{\"ended\":true,\"pad\":\"{}\"}}\n", "x".repeat(200_000));
            let whole = Line(long.clone().into_bytes());
            assert_eq!(first_line_of(&mut long.as_bytes()), whole);
            let mut at_cap = vec![b'x'; host::REPORT_CAP - 1];
            at_cap.push(b'\n');
            at_cap.extend_from_slice(b"after");
            let Line(kept) = first_line_of(&mut &at_cap[..]) else {
                panic!("not read")
            };
            assert_eq!(kept.len(), host::REPORT_CAP);
            // One byte more before the line feed is too long, wherever the reads fall.
            let mut over = vec![b'x'; host::REPORT_CAP];
            over.push(b'\n');
            assert_eq!(first_line_of(&mut &over[..]), TooLong);
            let mut cut = vec![b'x'; host::REPORT_CAP];
            cut.truncate(host::REPORT_CAP - 3);
            let tail = b"xxx\n".to_vec();
            assert_eq!(first_line_of(&mut (&cut[..]).chain(&tail[..])), TooLong);
            // And nothing past the cap is read: an output that never ends is not waited out.
            assert_eq!(first_line_of(&mut std::io::repeat(b'x')), TooLong);
        }

        #[test]
        fn only_a_strict_object_line_after_a_clean_exit_is_an_answer() {
            fn judged(success: bool, line: &[u8]) -> String {
                kind(&judge_output(success, Some(line)))
            }
            let ok = br#"{"ended":true,"reports":[]}"#;
            assert_eq!(judged(true, ok), r#"{"ended":true,"reports":[]}"#);
            // An exit status other than 0, whatever was printed.
            assert_eq!(judged(false, ok), "failed");
            // No line, an empty line, a carriage return, a byte-order mark.
            assert_eq!(kind(&judge_output(true, None)), "failed");
            assert_eq!(judged(true, b""), "failed");
            assert_eq!(judged(true, b"{\"ended\":true,\"reports\":[]}\r"), "failed");
            assert_eq!(judged(true, b"\xEF\xBB\xBF{\"ended\":true,\"reports\":[]}"), "failed");
            // Read strictly: a key twice, a fraction, not an object, not UTF-8.
            assert_eq!(judged(true, br#"{"ended":true,"ended":true,"reports":[]}"#), "failed");
            assert_eq!(judged(true, br#"{"ended":true,"reports":[],"n":1.0}"#), "failed");
            assert_eq!(judged(true, b"[]"), "failed");
            assert_eq!(judged(true, b"{\"a\":\"\xff\"}"), "failed");
        }

        #[test]
        fn a_batch_ends_when_its_input_is_written_the_executor_exits_and_its_output_ends() {
            // Trailing output after the answer is drained, not read.
            let (mut f, ended, _) = fake(Some((Duration::ZERO, true)));
            let (stdin, given) = kept();
            let (b, joined) = awaited(
                &mut f,
                stdin,
                out(b"{\"ended\":true,\"reports\":[]}\ntrailing, not json\n"),
                b"{\"runs\":[]}",
                soon(),
            );
            assert_eq!(b, r#"{"ended":true,"reports":[]}"#);
            // The receipt came before the answer counted, so the input is all there.
            assert_eq!(given.lock().unwrap().as_slice(), b"{\"runs\":[]}");
            assert!(ended.load(AtomicOrdering::SeqCst));
            assert!(joined);
        }

        #[test]
        fn an_executor_not_confirmed_gone_is_teardown_whatever_it_answered() {
            let (mut f, ended, _) = fake(Some((Duration::ZERO, true)));
            f.ending = Err(crate::proc::Teardown("planted".into()));
            let (stdin, _) = kept();
            let (b, _) = awaited(&mut f, stdin, out(ANSWER), b"{\"runs\":[]}", soon());
            assert_eq!(b, "teardown");
            assert!(ended.load(AtomicOrdering::SeqCst));
        }

        #[test]
        fn an_answer_does_not_count_while_the_input_is_still_being_written() {
            // The executor exits 0 and its output ends with a good answer, but
            // the write of its input has not completed: no answer, and when the
            // deadline passes the batch is an error; ending the tree lets the
            // blocked writer go, and it is joined.
            let (mut f, ended, gate) = fake(Some((Duration::ZERO, true)));
            let (b, joined) = awaited(&mut f, writer(NeverRead(gate)), out(ANSWER), &[b'x'; 64], soon());
            assert_eq!(b, "timed-out");
            assert!(ended.load(AtomicOrdering::SeqCst));
            assert!(joined);
        }

        #[test]
        fn a_failed_write_is_not_an_answer() {
            let (mut f, ended, _) = fake(Some((Duration::ZERO, true)));
            let (b, joined) = awaited(&mut f, writer(Broken), out(ANSWER), b"{\"runs\":[]}", soon());
            assert_eq!(b, "failed");
            assert!(ended.load(AtomicOrdering::SeqCst) && joined);
            // No way to give the input at all is the same.
            let (mut f, _, _) = fake(Some((Duration::ZERO, true)));
            assert_eq!(awaited(&mut f, None, out(ANSWER), b"{}", soon()).0, "failed");
            assert!(matches!(fates(&Batch::Failed, &["k".to_owned()])[0], Fate::Verdict("unavailable", "executor-unavailable")));
        }

        #[test]
        fn a_completion_first_seen_after_the_deadline_does_not_count() {
            // Everything is ready, but the deadline has already passed when it
            // is first looked at.
            let (mut f, ended, _) = fake(Some((Duration::ZERO, true)));
            let (stdin, _) = kept();
            let past = Instant::now();
            std::thread::sleep(Duration::from_millis(20));
            let (b, joined) = awaited(&mut f, stdin, out(ANSWER), b"{}", past);
            assert_eq!(b, "timed-out");
            assert!(ended.load(AtomicOrdering::SeqCst) && joined);
        }

        #[test]
        fn an_exit_status_other_than_0_is_unavailable() {
            let (mut f, ended, _) = fake(Some((Duration::ZERO, false)));
            let (stdin, _) = kept();
            let (b, joined) = awaited(&mut f, stdin, out(ANSWER), b"{}", soon());
            assert_eq!(b, "failed");
            assert!(ended.load(AtomicOrdering::SeqCst) && joined);
        }

        #[test]
        fn an_executor_that_does_not_exit_in_time_is_an_error_for_the_batch() {
            let (mut f, ended, _) = fake(None);
            let (stdin, _) = kept();
            let (b, joined) = awaited(&mut f, stdin, out(ANSWER), b"{}", soon());
            assert_eq!(b, "timed-out");
            assert!(ended.load(AtomicOrdering::SeqCst) && joined);
            assert!(matches!(fates(&Batch::TimedOut, &["k".to_owned()])[0], Fate::Verdict("error", "batch-timed-out")));
        }

        #[test]
        fn a_process_left_holding_the_output_keeps_the_batch_waiting_until_the_deadline() {
            // The executor has exited with 0, its input was written and it
            // printed a good answer, but a process it started holds its output
            // open: no end of output by the deadline, so the batch is an error.
            // Ending the tree closes the output, and the reader is joined.
            let (mut f, ended, gate) = fake(Some((Duration::ZERO, true)));
            let (stdin, _) = kept();
            let begun = Instant::now();
            let (b, joined) = awaited(&mut f, stdin, held_open(ANSWER, &gate), b"{}", soon());
            assert_eq!(b, "timed-out");
            assert!(begun.elapsed() >= Duration::from_millis(250));
            assert!(ended.load(AtomicOrdering::SeqCst) && joined);
        }

        #[test]
        fn an_executor_that_never_reads_its_input_cannot_hold_the_batch() {
            let (mut f, ended, gate) = fake(None);
            let (b, joined) = awaited(
                &mut f,
                writer(NeverRead(gate.clone())),
                held_open(b"", &gate),
                &vec![b'x'; 1 << 20],
                soon(),
            );
            assert_eq!(b, "timed-out");
            assert!(ended.load(AtomicOrdering::SeqCst) && joined);
        }

        #[test]
        fn a_worker_kept_blocked_by_an_escaped_process_is_not_waited_for_without_end() {
            // A gate nobody opens: a process outside the tree holds the pipe.
            // The batch still ends at its deadline, and the reap gives up after
            // its limit rather than waiting for ever.
            let (mut f, _, _) = fake(None);
            let escaped = Gate::new();
            let begun = Instant::now();
            let (b, joined) = await_batch_reaped(
                &mut f,
                writer(Kept(Arc::new(Mutex::new(Vec::new())))),
                held_open(b"", &escaped),
                b"{}".to_vec(),
                Instant::now() + Duration::from_millis(50),
                Duration::from_millis(100),
            );
            assert_eq!(kind(&b), "timed-out");
            assert!(!joined);
            assert!(begun.elapsed() < Duration::from_secs(2));
            // Let the one worker this test leaves go, so it does not outlive the test.
            escaped.open();
        }

        #[test]
        fn an_executor_that_cannot_start_is_unavailable() {
            let empty: [String; 0] = [];
            let mut none = Native { command: &empty, root: Path::new("."), journal: None };
            let b = none.batch(&json::object(vec![("runs", Value::Array(vec![]))]), Duration::from_millis(100)).unwrap();
            assert_eq!(kind(&b), "failed");
        }
    }

    #[cfg(test)]
    mod check_tests {
        use super::*;

        /// A provider's side of a session, scripted: what it was sent, and what it answers.
        struct Scripted {
            ids: RequestIds,
            sent: Vec<Value>,
            replies: Vec<Result<Value, &'static str>>,
            /// How its ending goes, and how many times it was closed.
            ending: Ending,
            closed: usize,
        }
        impl Scripted {
            /// A session on which `obligation.enumerate` has already used id "1".
            fn after_enumerate(replies: Vec<Result<Value, &'static str>>) -> Scripted {
                let mut ids = RequestIds::new();
                ids.take();
                Scripted {
                    ids,
                    sent: vec![],
                    replies: replies.into_iter().rev().collect(),
                    ending: Ok(()),
                    closed: 0,
                }
            }
        }
        impl Channel for Scripted {
            fn send_check(&mut self, capability: &str, body: Value) -> Result<String, &'static str> {
                let id = self.ids.take();
                self.sent.push(json::object(vec![("id", json::string(&id)), ("capability", json::string(capability)), ("body", body)]));
                Ok(id)
            }
            fn read(&mut self) -> Result<Value, &'static str> {
                self.replies.pop().unwrap_or(Err("closed"))
            }
            fn close(&mut self) -> Ending {
                self.closed += 1;
                self.ending.clone()
            }
        }

        const A: &str = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        const C: &str = "sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";

        fn v(s: &str) -> Value {
            json::parse(s.as_bytes()).unwrap()
        }
        /// The site's platform as given: more than os and arch, in no canonical order.
        fn platform() -> Value {
            v(r#"{"os":"linux","emulated_on":"aarch64","arch":"x86_64","libc":"musl"}"#)
        }
        fn checkable(binding: &str, name: &str) -> Checkable {
            Checkable {
                binding: binding.to_owned(),
                name: name.to_owned(),
                obligation: v(&format!(
                    r#"{{"binding":"{binding}","name":"{name}","kind":"check","specified_by":["a.txt"],"targets":[],"expect":"holds","config":{{}}}}"#
                )),
                inputs: Files::new(vec![("a.txt".to_owned(), A.to_owned())]),
                tools: v(&format!(r#"[{{"name":"checker","version":"2.1","digest":"{C}"}}]"#)),
                platform: platform(),
                preimage: Value::Object(vec![]),
            }
        }
        fn declared() -> Vec<String> {
            vec!["checker".to_owned()]
        }
        fn ceiling() -> host::Ceiling {
            Some(("model".to_owned(), "bounded".to_owned()))
        }
        fn reply(id: &str, body: &str) -> Result<Value, &'static str> {
            Ok(v(&format!(
                r#"{{"type":"result","id":"{id}","capability":"obligation.check","body":{body}}}"#
            )))
        }
        /// A run every host rule accepts, on the platform written in another order.
        fn good_run() -> String {
            format!(
                r#"{{"program":{{"tool":"checker","path":"bin/checker"}},"args":["a.txt"],
                   "inputs":[{{"path":"a.txt","identity":"{A}"}}],"outputs":[],
                   "platform":{{"libc":"musl","arch":"x86_64","emulated_on":"aarch64","os":"linux"}},
                   "tools":[{{"name":"checker","digest":"{C}"}}]}}"#
            )
        }

        #[test]
        fn a_start_carries_the_platform_and_tools_as_given() {
            let mut ch = Scripted::after_enumerate(vec![]);
            let check = start(&mut ch, &checkable("t.check", "o1"), "obligation.check", &declared(), &ceiling()).unwrap();
            // The first check on the session that enumerated is its request "2".
            assert_eq!(check.start_id, "2");
            let body = ch.sent[0].get("body");
            assert_eq!(body.text("op"), Some("start"));
            // The whole platform, libc and emulated_on included, with the same identity.
            let sent = body.get("platform");
            assert_eq!(sent.text("libc"), Some("musl"));
            assert_eq!(sent.text("emulated_on"), Some("aarch64"));
            assert_eq!(canonical::identity(sent), canonical::identity(&platform()));
            // The tool with its version; the obligation with its binding and no inputs.
            assert_eq!(body.get("tools").array()[0].text("version"), Some("2.1"));
            assert_eq!(body.get("obligation").text("binding"), Some("t.check"));
            assert!(body.get("obligation").opt("inputs").is_none());
        }

        #[test]
        fn two_bindings_number_their_requests_apart() {
            let mut a = Scripted::after_enumerate(vec![]);
            let mut b = Scripted::after_enumerate(vec![]);
            let first = start(&mut a, &checkable("a.check", "o1"), "obligation.check", &declared(), &ceiling()).unwrap();
            let second = start(&mut a, &checkable("a.check", "o2"), "obligation.check", &declared(), &ceiling()).unwrap();
            let other = start(&mut b, &checkable("b.check", "o3"), "obligation.check", &declared(), &ceiling()).unwrap();
            assert_eq!((first.start_id.as_str(), second.start_id.as_str()), ("2", "3"));
            assert_eq!(other.start_id, "2");
            assert_eq!((a.sent.len(), b.sent.len()), (2, 1));
            assert_eq!(other.binding, "b.check");
        }

        #[test]
        fn a_run_is_numbered_keyed_and_judged_by_the_host_rules() {
            let mut ch = Scripted::after_enumerate(vec![reply("2", &format!(r#"{{"next":{}}}"#, good_run()))]);
            let mut check = start(&mut ch, &checkable("t.check", "o1"), "obligation.check", &declared(), &ceiling()).unwrap();
            match answer(&mut ch, &mut check, Path::new(".")).unwrap() {
                Answer::Run { number, run_key, run } => {
                    assert_eq!(number, 1);
                    let started = ch.sent[0].get("body");
                    let key = host::run_key(started.get("obligation"), started.get("inputs"), 1, &run);
                    assert_eq!(run_key, key);
                }
                other => panic!("{other:?}"),
            }
            // The report goes back under the session's next id, naming the start.
            pass_back(&mut ch, &mut check, 1, Value::Object(vec![])).unwrap();
            let sent = &ch.sent[1];
            assert_eq!(sent.text("id"), Some("3"));
            assert_eq!(sent.get("body").text("check"), Some("2"));
            assert_eq!(check.awaited, "3");
        }

        #[test]
        fn a_final_after_a_run_gives_its_verdict() {
            let fin = r#"{"final":{"verdict":"passed","strength":{"class":"model","rank":"bounded"}}}"#;
            let mut ch = Scripted::after_enumerate(vec![
                reply("2", &format!(r#"{{"next":{}}}"#, good_run())),
                reply("3", fin),
            ]);
            let mut check = start(&mut ch, &checkable("t.check", "o1"), "obligation.check", &declared(), &ceiling()).unwrap();
            assert!(matches!(answer(&mut ch, &mut check, Path::new(".")), Ok(Answer::Run { .. })));
            pass_back(&mut ch, &mut check, 1, Value::Object(vec![])).unwrap();
            // The verdict keeps the strength the rules bounded, for step 13 to record.
            let strength = v(r#"{"class":"model","rank":"bounded"}"#);
            assert_eq!(
                answer(&mut ch, &mut check, Path::new(".")),
                Ok(Answer::Verdict { verdict: "passed".into(), strength, stated: vec![], reason: None, said: None })
            );
        }

        #[test]
        fn the_strength_kept_is_the_one_the_rules_accepted() {
            let after_one_run = |fin: &str| {
                let mut ch = Scripted::after_enumerate(vec![
                    reply("2", &format!(r#"{{"next":{}}}"#, good_run())),
                    reply("3", fin),
                ]);
                let mut check = start(&mut ch, &checkable("t", "o1"), "obligation.check", &declared(), &ceiling()).unwrap();
                answer(&mut ch, &mut check, Path::new(".")).unwrap();
                pass_back(&mut ch, &mut check, 1, Value::Object(vec![])).unwrap();
                answer(&mut ch, &mut check, Path::new("."))
            };
            // A rank below the ceiling is kept exactly.
            let lower = r#"{"final":{"verdict":"failed","strength":{"class":"model","rank":"sampled"}}}"#;
            match after_one_run(lower) {
                Ok(Answer::Verdict { verdict, strength, .. }) => {
                    assert_eq!(verdict, "failed");
                    assert_eq!(json::encode(&strength), r#"{"class":"model","rank":"sampled"}"#);
                }
                other => panic!("{other:?}"),
            }
            // A strength that holds a field nobody knows is refused, not kept without it (decision 0103).
            let noted = r#"{"final":{"verdict":"failed","strength":{"class":"model","rank":"sampled","note":"n"}}}"#;
            assert_eq!(after_one_run(noted), Ok(Answer::Refused("bad-final")));
            // A strength the rules refuse gives no verdict, so none is kept.
            let above = r#"{"final":{"verdict":"passed","strength":{"class":"model","rank":"exhaustive"}}}"#;
            assert_eq!(after_one_run(above), Ok(Answer::Refused("strength-above-ceiling")));
            let other_class = r#"{"final":{"verdict":"passed","strength":{"class":"test","rank":"bounded"}}}"#;
            assert_eq!(after_one_run(other_class), Ok(Answer::Refused("strength-class-mismatch")));
            // A verdict that is never recorded may come with no strength.
            let error = r#"{"final":{"verdict":"error"}}"#;
            assert_eq!(
                after_one_run(error),
                Ok(Answer::Verdict { verdict: "error".into(), strength: Value::Null, stated: vec![], reason: None, said: None })
            );
            // How far the search looked and what the result takes for granted are kept word for word.
            let given = r#""reach":{"finished":false,"stated":{"n":3}},"trusted_base":["b","a","b"]"#;
            let looked = format!(r#"{{"final":{{"verdict":"failed","strength":{{"class":"model","rank":"sampled"}},{given}}}}}"#);
            match after_one_run(&looked) {
                Ok(Answer::Verdict { stated, .. }) => assert_eq!(json::encode(&json::object(stated)), format!("{{{given}}}")),
                other => panic!("{other:?}"),
            }
        }

        #[test]
        fn a_rule_broken_by_a_check_refuses_that_check_only() {
            let refused = |body: &str| {
                let mut ch = Scripted::after_enumerate(vec![reply("2", body)]);
                let mut check = start(&mut ch, &checkable("t", "o1"), "obligation.check", &declared(), &ceiling()).unwrap();
                answer(&mut ch, &mut check, Path::new("."))
            };
            assert_eq!(refused("{}"), Ok(Answer::Refused("neither-or-both")));
            let both = format!(r#"{{"next":{},"final":{{"verdict":"passed"}}}}"#, good_run());
            assert_eq!(refused(&both), Ok(Answer::Refused("neither-or-both")));
            // Further inputs declared by the provider are not built (issue 225).
            let declares = format!(r#"{{"next":{},"declared":["a.txt"]}}"#, good_run());
            assert_eq!(refused(&declares), Ok(Answer::Refused("neither-or-both")));
            let declares = r#"{"final":{"verdict":"error"},"declared":[]}"#;
            assert_eq!(refused(declares), Ok(Answer::Refused("neither-or-both")));
            let fin = r#"{"final":{"verdict":"passed","strength":{"class":"model","rank":"bounded"}}}"#;
            assert_eq!(refused(fin), Ok(Answer::Refused("verdict-without-run")));
            let other_platform = good_run().replace(r#""libc":"musl","#, "");
            assert_eq!(
                refused(&format!(r#"{{"next":{other_platform}}}"#)),
                Ok(Answer::Refused("platform-mismatch"))
            );
            for reason in ["neither-or-both", "verdict-without-run", "platform-mismatch"] {
                assert!(!SESSION_BROKE.contains(&reason));
            }
        }

        #[test]
        fn a_broken_session_refuses_the_whole_run() {
            let broke = |r: Result<Value, &'static str>| {
                let mut ch = Scripted::after_enumerate(vec![r]);
                let mut check = start(&mut ch, &checkable("t", "o1"), "obligation.check", &declared(), &ceiling()).unwrap();
                answer(&mut ch, &mut check, Path::new("."))
            };
            // The connection ends, or a line is no message.
            assert_eq!(broke(Err("closed")), Err("closed"));
            assert_eq!(broke(Err("malformed")), Err("malformed"));
            // An answer to another request, an error, or no object body.
            assert_eq!(broke(reply("1", r#"{"final":{}}"#)), Err("wrong-id"));
            let error = v(r#"{"type":"error","id":"2","error":{"code":"x","message":"m"}}"#);
            assert_eq!(broke(Ok(error)), Err("provider-error"));
            assert_eq!(broke(reply("2", "[]")), Err("unexpected"));
            let other = v(r#"{"type":"result","id":"2","capability":"obligation.enumerate","body":{}}"#);
            assert_eq!(broke(Ok(other)), Err("wrong-capability"));
            for reason in ["closed", "malformed", "wrong-id", "provider-error", "unexpected", "wrong-capability"] {
                assert!(SESSION_BROKE.contains(&reason), "{reason}");
            }
        }

        #[test]
        fn only_an_offered_check_is_asked() {
            // Each kind has its own capability, and nobody puts a build to a check (decision 0100, rule 1).
            let (ordinary, comparing) = ("obligation.check", "conformance.check");
            for (kind, needs) in [("check", Some(ordinary)), ("specification", Some(ordinary)), ("conformance", Some(comparing)), ("build", None), ("other", None)] {
                let mut check = checkable("a", "o1");
                *check.obligation.opt_mut("kind").unwrap() = json::string(kind);
                for offered in [&[][..], &[ordinary], &[comparing], &[comparing, ordinary]] {
                    let taken = needs.filter(|capability| offered.contains(capability));
                    assert_eq!(asked_under(offered, &check), taken, "{kind} where {offered:?} can be asked for");
                }
            }
        }

        #[test]
        fn a_conformance_check_is_asked_for_under_its_own_capability_and_held_to_that_strength() {
            // Decision 0100, rules 1, 6 and 7. The session takes ordinary checks too, of another class and a higher rank.
            const B: &str = "sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
            let compared = || {
                let mut c = checkable("a", "o1");
                c.obligation = v(r#"{"binding":"a","name":"o1","kind":"conformance","specified_by":["a.txt"],"mapping":["b.txt"],"targets":["c.txt"],"expect":"holds","config":{}}"#);
                c.inputs = Files::new([("a.txt", A), ("b.txt", B), ("c.txt", C)].map(|(p, i)| (p.to_owned(), i.to_owned())).to_vec());
                c
            };
            let reply_under = |id: &str, capability: &str, body: &str| {
                Ok(v(&format!(r#"{{"type":"result","id":"{id}","capability":"{capability}","body":{body}}}"#)))
            };
            let reading = |files: &[(&str, &str)]| {
                let inputs: Vec<String> = files.iter().map(|(p, i)| format!(r#"{{"path":"{p}","identity":"{i}"}}"#)).collect();
                let alone = format!(r#""inputs":[{{"path":"a.txt","identity":"{A}"}}]"#);
                assert_eq!(good_run().matches(&alone).count(), 1);
                format!(r#"{{"next":{}}}"#, good_run().replace(&alone, &format!(r#""inputs":[{}]"#, inputs.join(","))))
            };
            let every = reading(&[("a.txt", A), ("b.txt", B), ("c.txt", C)]);
            let run = |answers: Vec<Result<Value, &'static str>>| {
                let mut ch = Scripted::after_enumerate(answers);
                let done = {
                    let mut both = lane("a", &mut ch);
                    both.checks_under = vec!["conformance.check", "obligation.check"];
                    both.strengths.insert("conformance.check", ("replay".to_owned(), "sampled".to_owned()));
                    schedule(&mut [both], &[pair("a", "o1")], &[compared()], &mut FakeExecutor::new(vec![]), Path::new("."), Duration::ZERO, None)
                };
                (done, ch.sent)
            };
            for (class, rank, ends) in [
                ("replay", "sampled", ("passed", Some("sampled"))),
                ("replay", "bounded", ("strength-above-ceiling", None)),
                ("model", "sampled", ("strength-class-mismatch", None)),
            ] {
                let last = format!(r#"{{"final":{{"verdict":"passed","strength":{{"class":"{class}","rank":"{rank}"}}}}}}"#);
                let (done, sent) = run(vec![reply_under("2", "conformance.check", &every), reply_under("3", "conformance.check", &last)]);
                assert_eq!(verdict(&done.unwrap()[0]), ends);
                assert_eq!(sent.iter().map(|m| m.text("capability").unwrap()).collect::<Vec<_>>(), ["conformance.check"; 2]);
                assert_eq!(json::encode(sent[0].get("body").get("obligation").get("mapping")), r#"["b.txt"]"#);
            }
            // A run holds the mapping like every other file that the obligation names.
            let (done, _) = run(vec![reply_under("2", "conformance.check", &reading(&[("a.txt", A), ("c.txt", C)]))]);
            assert_eq!(verdict(&done.unwrap()[0]), ("missing-input", None));
            // An answer under the other capability is one to a question that nobody asked.
            let (broken, _) = run(vec![reply_under("2", "obligation.check", &every)]);
            assert_eq!(broken.err().map(|stop| stop.reason), Some("wrong-capability"));
        }

        // The scheduler, with a scripted executor: no process is started.

        struct FakeExecutor {
            /// Every batch it was given, in order.
            sent: Vec<Value>,
            waits: Vec<Duration>,
            /// What it does with each batch in turn; once these run out, it
            /// answers every run with a report of a run that exited as described.
            scripted: Vec<Batch>,
        }
        impl FakeExecutor {
            fn new(scripted: Vec<Batch>) -> FakeExecutor {
                FakeExecutor { sent: vec![], waits: vec![], scripted }
            }
        }
        fn report_for(run: &Value) -> Value {
            json::object(vec![
                ("end", json::string("exited")),
                ("platform", run.get("platform").clone()),
                ("tools_ran", run.get("tools").clone()),
            ])
        }
        /// An ended batch with a good report for each run whose position `keep` allows.
        fn answered(runs: &Value, keep: impl Fn(usize) -> bool) -> Batch {
            let reports = runs
                .get("runs")
                .array()
                .iter()
                .enumerate()
                .filter(|(i, _)| keep(*i))
                .map(|(_, r)| {
                    json::object(vec![
                        ("run_key", r.get("run_key").clone()),
                        ("report", report_for(r.get("run"))),
                    ])
                })
                .collect();
            Batch::Answered(json::object(vec![
                ("ended", Value::Bool(true)),
                ("reports", Value::Array(reports)),
            ]))
        }
        impl Executor for FakeExecutor {
            fn batch(&mut self, runs: &Value, wait: Duration) -> Step<Batch> {
                self.sent.push(runs.clone());
                self.waits.push(wait);
                Ok(if self.scripted.is_empty() {
                    answered(runs, |_| true)
                } else {
                    self.scripted.remove(0)
                })
            }
        }
        fn lane<'a>(binding: &str, ch: &'a mut Scripted) -> Lane<'a> {
            Lane {
                binding: binding.to_owned(),
                channel: ch,
                checks_under: vec!["obligation.check"],
                declared: declared(),
                strengths: ceiling().into_iter().map(|declared| ("obligation.check", declared)).collect(),
            }
        }
        fn pair(b: &str, n: &str) -> (String, String) {
            (b.to_owned(), n.to_owned())
        }
        fn next() -> String {
            format!(r#"{{"next":{}}}"#, good_run())
        }
        const PASS: &str = r#"{"final":{"verdict":"passed","strength":{"class":"model","rank":"bounded"}}}"#;
        const FAIL: &str = r#"{"final":{"verdict":"failed","strength":{"class":"model","rank":"sampled"}}}"#;
        fn verdict(f: &Finished) -> (&str, Option<&str>) {
            match &f.ended {
                Ended::Verdict { verdict, strength, .. } => (verdict.as_str(), strength.text("rank")),
                Ended::Refused(r) => (*r, None),
            }
        }
        fn runs_of(batch: &Value) -> Vec<(i64, String)> {
            batch
                .get("runs")
                .array()
                .iter()
                .map(|r| (r.get("number").number(), r.get("run_key").str().to_owned()))
                .collect()
        }

        #[test]
        fn the_site_can_extend_the_batch_wait_without_changing_the_run() {
            let no_limit = v(&good_run());
            let Value::Object(mut fields) = no_limit.clone() else { panic!("the run fixture must be an object") };
            fields.push(("limits".to_owned(), v(r#"{"wall_ms":1800000}"#)));
            let limited = Value::Object(fields);
            let long = Duration::from_secs(3660);
            for (run, floor, expected) in [
                (&limited, long, long),
                (&limited, Duration::from_millis(1), Duration::from_secs(1860)),
                (&no_limit, long, Duration::from_secs(86400)),
            ] {
                let offered = format!(r#"{{"next":{}}}"#, json::encode(run));
                let mut channel = Scripted::after_enumerate(vec![reply("2", &offered), reply("3", PASS)]);
                let mut lanes = [lane("a", &mut channel)];
                let mut executor = FakeExecutor::new(vec![]);
                schedule(
                    &mut lanes,
                    &[pair("a", "o1")],
                    &[checkable("a", "o1")],
                    &mut executor,
                    Path::new("."),
                    floor,
                    None,
                ).unwrap();
                assert_eq!(executor.waits, [expected]);
                let sent_run = executor.sent[0].get("runs").array()[0].get("run");
                assert_eq!(json::encode(sent_run), json::encode(run));
            }
        }

        #[test]
        fn two_bindings_share_batches_in_the_order_checks_were_started() {
            let mut a = Scripted::after_enumerate(vec![reply("2", &next()), reply("3", &next()), reply("4", FAIL)]);
            let mut b = Scripted::after_enumerate(vec![reply("2", &next()), reply("3", PASS)]);
            let mut ex = FakeExecutor::new(vec![]);
            let plan = [pair("a", "o1"), pair("b", "o2")];
            let checks = [checkable("a", "o1"), checkable("b", "o2")];
            let done = {
                let mut lanes = vec![lane("a", &mut a), lane("b", &mut b)];
                schedule(&mut lanes, &plan, &checks, &mut ex, Path::new("."), Duration::ZERO, None).unwrap()
            };
            // Batch 1 holds both first runs, a's before b's; batch 2 only a's second.
            assert_eq!(ex.sent.len(), 2);
            let first = runs_of(&ex.sent[0]);
            assert_eq!(first.iter().map(|r| r.0).collect::<Vec<_>>(), vec![1, 1]);
            let started = a.sent[0].get("body");
            let run = ex.sent[0].get("runs").array()[0].get("run");
            assert_eq!(first[0].1, host::run_key(started.get("obligation"), started.get("inputs"), 1, run));
            assert_ne!(first[0].1, first[1].1);
            assert_eq!(runs_of(&ex.sent[1]).iter().map(|r| r.0).collect::<Vec<_>>(), vec![2]);
            // Each provider got its own reports, naming its own start, under its own ids.
            let ids = |s: &Scripted| s.sent.iter().map(|m| m.text("id").unwrap().to_owned()).collect::<Vec<_>>();
            assert_eq!(ids(&a), vec!["2", "3", "4"]);
            assert_eq!(ids(&b), vec!["2", "3"]);
            assert!(a.sent[1..].iter().all(|m| m.get("body").text("check") == Some("2")));
            assert_eq!(a.sent[2].get("body").get("run").number(), 2);
            // The results, in plan order, with the strength the rules accepted.
            assert_eq!((done[0].name.as_str(), verdict(&done[0]), done[0].runs), ("o1", ("failed", Some("sampled")), 2));
            assert_eq!((done[1].name.as_str(), verdict(&done[1]), done[1].runs), ("o2", ("passed", Some("bounded")), 1));
        }

        #[test]
        fn a_batch_is_judged_whole_and_then_run_by_run() {
            let keys = ["k1".to_owned(), "k2".to_owned()];
            let named = |b: Batch| -> Vec<String> {
                fates(&b, &keys)
                    .into_iter()
                    .map(|f| match f {
                        Fate::Verdict(v, why) => format!("{v} {why}"),
                        Fate::Report(_) => "report".to_owned(),
                    })
                    .collect()
            };
            let answer = |s: &str| Batch::Answered(v(s));
            // An executor not confirmed gone, whatever it answered (decision 0051).
            assert_eq!(named(Batch::Teardown), ["error teardown"; 2]);
            assert_eq!(named(Batch::TimedOut), ["error batch-timed-out"; 2]);
            // An answer past the cap: the executor broke the format (issue 211).
            assert_eq!(named(Batch::TooLong), ["error batch-report-mismatch"; 2]);
            let unavailable = ["unavailable executor-unavailable"; 2];
            assert_eq!(named(Batch::Failed), unavailable);
            assert_eq!(named(answer(r#"{"ended":false,"reports":[]}"#)), unavailable);
            assert_eq!(named(answer(r#"{"ended":true}"#)), unavailable);
            assert_eq!(named(answer(r#"{"ended":"true","reports":[]}"#)), unavailable);
            // A malformed item, a key not of the batch, or one given twice: the whole batch.
            let mismatch = ["error batch-report-mismatch"; 2];
            assert_eq!(named(answer(r#"{"ended":true,"reports":[1]}"#)), mismatch);
            assert_eq!(named(answer(r#"{"ended":true,"reports":[{"run_key":"k9","report":{}}]}"#)), mismatch);
            assert_eq!(named(answer(r#"{"ended":true,"reports":[{"run_key":"k1"}]}"#)), mismatch);
            let twice = r#"{"ended":true,"reports":[{"run_key":"k1","report":{}},{"run_key":"k1","report":{}}]}"#;
            assert_eq!(named(answer(twice)), mismatch);
            // A run with no report: that run's check alone. `host::report_fault` judges the rest.
            assert_eq!(named(answer(r#"{"ended":true,"reports":[{"run_key":"k1","report":{}}]}"#)), ["report", "error run-missing"]);
            let not_object = r#"{"ended":true,"reports":[{"run_key":"k2","report":"x"},{"run_key":"k1","report":{}}]}"#;
            assert_eq!(named(answer(not_object)), ["report", "report"]);
        }

        #[test]
        fn a_missing_report_is_an_error_for_its_own_check_only() {
            let mut a = Scripted::after_enumerate(vec![reply("2", &next()), reply("3", PASS)]);
            let mut b = Scripted::after_enumerate(vec![reply("2", &next())]);
            /// An executor whose ended batch reports the first run only.
            struct FirstOnly;
            impl Executor for FirstOnly {
                fn batch(&mut self, runs: &Value, _wait: Duration) -> Step<Batch> {
                    Ok(answered(runs, |i| i == 0))
                }
            }
            let mut ex = FirstOnly;
            let plan = [pair("a", "o1"), pair("b", "o2")];
            let checks = [checkable("a", "o1"), checkable("b", "o2")];
            let done = {
                let mut lanes = vec![lane("a", &mut a), lane("b", &mut b)];
                schedule(&mut lanes, &plan, &checks, &mut ex, Path::new("."), Duration::ZERO, None).unwrap()
            };
            assert_eq!(verdict(&done[0]), ("passed", Some("bounded")));
            assert_eq!((verdict(&done[1]), done[1].runs), (("error", None), 1));
            // b's provider is never handed a report that did not come.
            assert_eq!(b.sent.len(), 1);
        }

        #[test]
        fn checks_refused_on_their_own_leave_the_run_going() {
            let mut not_offered = Scripted::after_enumerate(vec![]);
            let mut a = Scripted::after_enumerate(vec![reply("2", "{}"), reply("3", &next()), reply("4", PASS)]);
            let mut ex = FakeExecutor::new(vec![]);
            let plan = [pair("list", "o0"), pair("noffer", "o1"), pair("a", "o2"), pair("a", "o3")];
            let checks = [checkable("list", "o0"), checkable("noffer", "o1"), checkable("a", "o2"), checkable("a", "o3")];
            let done = {
                // "list" lists only enumeration, so it has no lane at all.
                let mut off = lane("noffer", &mut not_offered);
                off.checks_under.clear();
                let mut lanes = vec![off, lane("a", &mut a)];
                schedule(&mut lanes, &plan, &checks, &mut ex, Path::new("."), Duration::ZERO, None).unwrap()
            };
            assert_eq!(verdict(&done[0]), ("check-not-offered", None));
            assert_eq!(verdict(&done[1]), ("check-not-offered", None));
            assert!(not_offered.sent.is_empty());
            assert_eq!(verdict(&done[2]), ("neither-or-both", None));
            assert_eq!(verdict(&done[3]), ("passed", Some("bounded")));
            assert_eq!(ex.sent.len(), 1);
        }

        #[test]
        fn a_session_that_breaks_refuses_the_whole_run_at_once() {
            let mut a = Scripted::after_enumerate(vec![reply("2", &next()), reply("9", PASS)]);
            let mut b = Scripted::after_enumerate(vec![reply("2", &next()), reply("3", PASS)]);
            let mut ex = FakeExecutor::new(vec![]);
            let plan = [pair("a", "o1"), pair("b", "o2")];
            let checks = [checkable("a", "o1"), checkable("b", "o2")];
            let got = {
                let mut lanes = vec![lane("a", &mut a), lane("b", &mut b)];
                schedule(&mut lanes, &plan, &checks, &mut ex, Path::new("."), Duration::ZERO, None).map(|_| ())
            };
            assert_eq!(got.err().map(|stop| stop.reason), Some("wrong-id"));
            // Nothing more is sent once a session has broken: b never gets its report.
            assert_eq!(b.sent.len(), 1);
        }

        #[test]
        fn a_check_gets_at_most_eight_runs() {
            let replies = (2..=10).map(|id| reply(&id.to_string(), &next())).collect();
            let mut a = Scripted::after_enumerate(replies);
            let mut ex = FakeExecutor::new(vec![]);
            let done = {
                let mut lanes = vec![lane("a", &mut a)];
                schedule(&mut lanes, &[pair("a", "o1")], &[checkable("a", "o1")], &mut ex, Path::new("."), Duration::ZERO, None).unwrap()
            };
            assert_eq!(ex.sent.len(), 8);
            assert_eq!((verdict(&done[0]), done[0].runs), (("too-many-runs", None), 8));
        }

        // Steps 11 to 14 composed, with the executor and the re-reading of inputs
        // injected; the ledgers are real files under a folder of the test's own.

        fn scratch_root(name: &str) -> PathBuf {
            let dir = std::env::temp_dir().join(format!("dodona-compose-{}-{name}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            dir
        }
        fn run_input_at(root: &Path, ledgers: &[&str], ledger: &str) -> RunInput {
            let site = v(r#"{"platform":{"os":"linux","arch":"x86_64"},"writer":"w","runner":"r","tools":[],"providers":{},"deadline_ms":1000}"#);
            let policy = v(r#"{"required":[],"min_hard_gates":1,"floors":{},"not_applied":[]}"#);
            let input = json::object(vec![
                ("root", json::string(root.to_str().unwrap())),
                ("project", json::string("dodona.toml")),
                ("site", site),
                ("policy", policy),
                ("policy_source", json::string("test")),
                ("ledgers", Value::Array(ledgers.iter().map(|l| json::string(l)).collect())),
                ("owner_ledger", json::string("records/owner.ledger")),
                ("ledger", json::string(ledger)),
                ("executor", Value::Array(vec![json::string("x")])),
            ]);
            match read(json::encode(&input).as_bytes()) {
                Ok(r) => r,
                Err(s) => panic!("refused: {} {}", s.reason, s.detail),
            }
        }
        fn two_checks() -> (Plan, [Checkable; 2]) {
            let plan = Plan {
                to_check: vec![pair("a", "o1"), pair("b", "o2")],
                reused: vec![pair("a", "o0")],
                known_unsupported: 0,
                obligations: 3,
                not_checkable: 0,
                samples: BTreeMap::new(),
            };
            (plan, [checkable("a", "o1"), checkable("b", "o2")])
        }
        /// Two bindings' sessions, each taking its check through one run to a final.
        fn two_sessions() -> (Scripted, Scripted) {
            (
                Scripted::after_enumerate(vec![reply("2", &next()), reply("3", PASS)]),
                Scripted::after_enumerate(vec![reply("2", &next()), reply("3", FAIL)]),
            )
        }
        fn finished_with(
            run: &RunInput,
            identity_of: &mut dyn FnMut(&str) -> Option<String>,
        ) -> (Step<Vec<Finished>>, Plan) {
            let (plan, checks) = two_checks();
            let (mut a, mut b) = two_sessions();
            let mut ex = FakeExecutor::new(vec![]);
            let mut lanes = vec![lane("a", &mut a), lane("b", &mut b)];
            let done = finish(run, &plan, &checks, &mut lanes, &mut ex, identity_of, None);
            (done, plan)
        }
        fn unchanged(path: &str) -> Option<String> {
            (path == "a.txt").then(|| A.to_owned())
        }
        fn entries_in(root: &Path, rel: &str) -> Vec<Value> {
            let asked = json::object(vec![("ledger", json::string(root.join(rel).to_str().unwrap()))]);
            crate::ledger::read(&asked).unwrap().get("entries").array().to_vec()
        }

        #[test]
        fn a_run_records_its_verdicts_and_its_counts_add_up() {
            let root = scratch_root("two");
            let run = run_input_at(&root, &["l/run.ledger"], "l/run.ledger");
            let (done, plan) = finished_with(&run, &mut unchanged);
            let done = match done {
                Ok(d) => d,
                Err(s) => panic!("refused: {} {}", s.reason, s.detail),
            };
            let entries = entries_in(&root, "l/run.ledger");
            let recorded: Vec<(&str, &str)> = entries
                .iter()
                .map(|e| (e.get("body").text("obligation").unwrap(), e.get("body").text("verdict").unwrap()))
                .collect();
            assert_eq!(recorded, [("o1", "passed"), ("o2", "failed")]);
            assert_eq!(entries[0].get("body").text("platform"), Some("linux/x86_64"));
            assert_eq!(entries[0].get("body").text("writer"), Some("w"));
            let c = counts(&plan, &done);
            let n = |k: &str| c.get(k).number();
            assert_eq!((n("obligations"), n("reused"), n("checked")), (3, 1, 2));
            assert_eq!((n("passed"), n("failed"), n("refused")), (1, 1, 0));
            assert_eq!(n("reused") + n("known_unsupported") + n("checked"), n("obligations"));
            let ended = ["passed", "failed", "error", "unavailable", "unsupported", "refused"];
            assert_eq!(ended.iter().map(|k| n(k)).sum::<i64>(), n("checked"));
            let _ = fs::remove_dir_all(&root);
        }

        // Teardown at the start of step 13 and at step 12 (decision 0051).

        #[test]
        fn a_kept_session_not_confirmed_gone_refuses_the_run_before_anything_is_recorded() {
            let root = scratch_root("kept-torn");
            let run = run_input_at(&root, &["l/run.ledger"], "l/run.ledger");
            let (plan, checks) = two_checks();
            let (mut a, mut b) = two_sessions();
            a.ending = Err(crate::proc::Teardown("planted".into()));
            let mut ex = FakeExecutor::new(vec![]);
            let mut lanes = vec![lane("a", &mut a), lane("b", &mut b)];
            let done = finish(
                &run,
                &plan,
                &checks,
                &mut lanes,
                &mut ex,
                &mut unchanged,
                None,
            );
            drop(lanes);
            let refused = done.err().unwrap();
            assert_eq!(
                (refused.reason, refused.detail.starts_with("binding a: ")),
                ("teardown", true)
            );
            // Each session is ended, whatever came before it, and nothing is recorded.
            assert_eq!((a.closed, b.closed), (1, 1));
            assert!(!root.join("l").exists());
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn an_output_reader_not_confirmed_gone_refuses_the_run_before_anything_is_recorded() {
            let root = scratch_root("reader-torn");
            let run = run_input_at(&root, &["l/run.ledger"], "l/run.ledger");
            let finished = |role: &str| {
                let tree = crate::proc::testing::tree(role);
                let peer = Peer::scripted(tree, b"", Default::default(), 8 << 20, true);
                let mut reader = host::DirectoryReader::over(peer, Log::drain(std::io::empty(), 0));
                let (plan, checks) = two_checks();
                let (mut a, mut b) = two_sessions();
                let mut ex = FakeExecutor::new(vec![]);
                let mut lanes = vec![lane("a", &mut a), lane("b", &mut b)];
                finish(
                    &run,
                    &plan,
                    &checks,
                    &mut lanes,
                    &mut ex,
                    &mut unchanged,
                    Some(&mut reader),
                )
            };
            let _planted = crate::proc::testing::unconfirm("stand-in-run-reader-torn");
            let refused = finished("run-reader-torn").err().unwrap();
            assert_eq!(
                (
                    refused.reason,
                    refused.detail.starts_with("the output reader: ")
                ),
                ("teardown", true)
            );
            assert!(!root.join("l").exists());
            // Control: a reader confirmed gone, and the verdicts are recorded.
            assert!(finished("run-reader-good").is_ok());
            assert_eq!(entries_in(&root, "l/run.ledger").len(), 2);
            let _ = fs::remove_dir_all(&root);
        }

        /// The first batch answers every run; the second is not confirmed
        /// gone; any after that answers every run again.
        struct TornSecond {
            batches: usize,
        }
        impl Executor for TornSecond {
            fn batch(&mut self, runs: &Value, _wait: Duration) -> Step<Batch> {
                self.batches += 1;
                Ok(match self.batches {
                    2 => Batch::Teardown,
                    _ => answered(runs, |_| true),
                })
            }
        }

        #[test]
        fn a_check_whose_batch_executor_is_not_confirmed_gone_is_not_retried_and_the_run_refuses_naming_it(
        ) {
            let root = scratch_root("batch-torn");
            let mut run = run_input_at(&root, &["l/run.ledger"], "l/run.ledger");
            run.check_retries = 1;
            let (plan, checks) = two_checks();
            // o1 asks for a second run, which goes alone in the second batch;
            // were it retried, it would pass on its next start.
            let mut a = Scripted::after_enumerate(vec![
                reply("2", &next()),
                reply("3", &next()),
                reply("4", &next()),
                reply("5", PASS),
            ]);
            let mut b = Scripted::after_enumerate(vec![reply("2", &next()), reply("3", FAIL)]);
            let mut ex = TornSecond { batches: 0 };
            let mut lanes = vec![lane("a", &mut a), lane("b", &mut b)];
            let done = finish(
                &run,
                &plan,
                &checks,
                &mut lanes,
                &mut ex,
                &mut unchanged,
                None,
            );
            drop(lanes);
            let refused = done.err().unwrap();
            assert_eq!(refused.reason, "teardown");
            assert!(
                refused.detail.starts_with("a/o1: its batch executor"),
                "{}",
                refused.detail
            );
            // Not retried: no third batch.
            assert_eq!(ex.batches, 2);
            // What else the run reached is recorded; nothing for o1.
            let recorded: Vec<(String, String)> = entries_in(&root, "l/run.ledger")
                .iter()
                .map(|e| {
                    let body = e.get("body");
                    (
                        body.text("obligation").unwrap().to_owned(),
                        body.text("verdict").unwrap().to_owned(),
                    )
                })
                .collect();
            assert_eq!(recorded, [("o2".to_owned(), "failed".to_owned())]);
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn a_batch_executor_not_confirmed_gone_gives_its_checks_error_with_the_reason_teardown() {
            let root = scratch_root("native-torn");
            let runs = v(r#"{"runs":[]}"#);
            let batch = |role: &str| {
                let command = crate::proc::testing::stand_in(role);
                let mut native = Native {
                    command: &command,
                    root: &root,
                    journal: None,
                };
                native.batch(&runs, Duration::from_secs(30)).ok().unwrap()
            };
            // Control: the stand-in prints nothing that is an answer.
            assert!(matches!(batch("native-good"), Batch::Failed));
            let _planted = crate::proc::testing::unconfirm("stand-in-native-torn");
            assert!(matches!(batch("native-torn"), Batch::Teardown));
            // In the schedule, every check of that batch ends `error` with the reason `teardown`.
            let (mut a, mut b) = two_sessions();
            let mut lanes = vec![lane("a", &mut a), lane("b", &mut b)];
            let (plan, checks) = two_checks();
            let mut ex = FakeExecutor::new(vec![Batch::Teardown]);
            let done = schedule(
                &mut lanes,
                &plan.to_check,
                &checks,
                &mut ex,
                &root,
                Duration::ZERO,
                None,
            );
            let done = done.ok().unwrap();
            for f in &done {
                assert!(ended_by_teardown(&f.ended), "{}", f.name);
            }
            assert_eq!(done.len(), 2);
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn a_ledger_writer_not_confirmed_gone_refuses_the_run_with_teardown() {
            use crate::ledger::NotWritten;
            let refused = not_written("l/run.ledger", NotWritten::Teardown("planted".into()));
            assert_eq!(refused.reason, "teardown");
            assert!(refused
                .detail
                .starts_with("l/run.ledger: its entries were appended"));
            assert_eq!(
                not_written("l", NotWritten::Unconfirmed("x".into())).reason,
                "ledger-not-written"
            );
            assert_eq!(
                not_written("l", NotWritten::Locked).reason,
                "ledger-not-written"
            );
        }

        /// A session executor (`executor_transport: "session"`): a stand-in
        /// process whose answers are scripted.
        fn resumable_batch(run: &RunInput, role: &str, script: &[u8], runs: &Value) -> Step<Batch> {
            let tree = crate::proc::testing::tree(role);
            let peer = Peer::scripted(tree, script, Default::default(), host::MAX_LINE, true);
            let session = Session::on(&run.status, peer, Log::drain(std::io::empty(), 0));
            let mut executor = resumable_executor::Resumable {
                run,
                identity: "store-1",
            };
            executor.batch_on(Some(session), runs)
        }
        fn executor_manifest() -> String {
            let echo = json::encode(&json::string(crate::wire::ECHO));
            format!(
                r#"{{"type":"manifest","echo":{echo},"manifest":{{"name":"x","version":"1","protocol":"0.2","capabilities":[{{"capability":"run.submit"}}],"tools":[],"trusted_base":[],"x-run-submit-store":"store-1"}}}}"#
            ) + "\n"
        }

        #[test]
        fn a_session_executor_not_confirmed_gone_is_teardown_whatever_it_answered() {
            let root = scratch_root("resumable-torn");
            let run = run_input_at(&root, &["l/run.ledger"], "l/run.ledger");
            let manifest = executor_manifest();
            let none = v(r#"{"runs":[]}"#);
            let kind = |b: Step<Batch>| match b {
                Ok(Batch::Each(_)) => "answered".to_owned(),
                Ok(Batch::Teardown) => "teardown".to_owned(),
                Ok(_) => "other".to_owned(),
                Err(s) => format!("refused {}", s.reason),
            };
            assert_eq!(
                kind(resumable_batch(
                    &run,
                    "session-ex-good",
                    manifest.as_bytes(),
                    &none
                )),
                "answered"
            );
            let _planted = crate::proc::testing::unconfirm("stand-in-session-ex-torn");
            assert_eq!(
                kind(resumable_batch(
                    &run,
                    "session-ex-torn",
                    manifest.as_bytes(),
                    &none
                )),
                "teardown"
            );
            // An executor that breaks off mid-batch: its runs are unavailable,
            // and it is still not confirmed gone.
            let one = v(r#"{"runs":[{"number":1,"run_key":"k1","run":{}}]}"#);
            assert_eq!(
                kind(resumable_batch(
                    &run,
                    "session-ex-good",
                    manifest.as_bytes(),
                    &one
                )),
                "answered"
            );
            assert_eq!(
                kind(resumable_batch(
                    &run,
                    "session-ex-torn",
                    manifest.as_bytes(),
                    &one
                )),
                "teardown"
            );
            // An executor that cannot be greeted: every run unavailable, and
            // still not confirmed gone.
            assert_eq!(kind(resumable_batch(&run, "session-ex-good", b"", &one)), "answered");
            assert_eq!(kind(resumable_batch(&run, "session-ex-torn", b"", &one)), "teardown");
            // A refusal reached stands, whatever the teardown.
            let other = manifest.replace("store-1", "store-2");
            assert_eq!(
                kind(resumable_batch(
                    &run,
                    "session-ex-torn",
                    other.as_bytes(),
                    &none
                )),
                "refused executor-mismatch"
            );
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn an_input_changed_before_recording_is_counted_as_an_error_and_nothing_is_written() {
            let root = scratch_root("changed");
            let run = run_input_at(&root, &["l/run.ledger"], "l/run.ledger");
            let mut changed = |_: &str| Some("sha256:changed".to_owned());
            let (done, plan) = finished_with(&run, &mut changed);
            let done = done.ok().unwrap();
            let c = counts(&plan, &done);
            assert_eq!((c.get("error").number(), c.get("passed").number(), c.get("failed").number()), (2, 0, 0));
            // Nothing to record: not the ledger, not its folder.
            assert!(!root.join("l").exists());
            let _ = fs::remove_dir_all(&root);
        }

        #[cfg(any(unix, windows))]
        #[test]
        fn a_ledger_that_has_become_the_owners_is_not_written() {
            let root = scratch_root("owner");
            let run = run_input_at(&root, &["l/run.ledger"], "l/run.ledger");
            // After step 1, the run's ledger becomes another name for the owner's.
            fs::create_dir_all(root.join("records")).unwrap();
            fs::create_dir_all(root.join("l")).unwrap();
            fs::write(root.join("records/owner.ledger"), b"").unwrap();
            fs::hard_link(root.join("records/owner.ledger"), root.join("l/run.ledger")).unwrap();
            let (done, _) = finished_with(&run, &mut unchanged);
            assert_eq!(done.err().map(|s| s.reason), Some("ledger-not-written"));
            assert_eq!(fs::read(root.join("records/owner.ledger")).unwrap(), b"");
            assert!(!root.join("l/run.ledger.lock").exists());
            let _ = fs::remove_dir_all(&root);
        }

        #[cfg(unix)]
        #[test]
        fn a_ledger_now_reached_through_a_link_is_not_written() {
            let root = scratch_root("link");
            let run = run_input_at(&root, &["lk/run.ledger"], "lk/run.ledger");
            fs::create_dir_all(root.join("real")).unwrap();
            std::os::unix::fs::symlink(root.join("real"), root.join("lk")).unwrap();
            let (done, _) = finished_with(&run, &mut unchanged);
            assert_eq!(done.err().map(|s| s.reason), Some("ledger-not-written"));
            assert!(!root.join("real/run.ledger").exists());
            assert!(!root.join("real/run.ledger.lock").exists());
            let _ = fs::remove_dir_all(&root);
        }

        fn empty_snapshot() -> Snapshot {
            Snapshot {
                not_served: vec![],
                obligations: Obligations {
                    found: vec![],
                    listed: vec![],
                    not_checkable: vec![],
                    refused: vec![],
                    not_given: vec![],
                    kept: vec![],
                    checks: vec![],
                },
                granted: vec![],
                intents: Intents {
                    judged: vec![],
                    touches: BTreeMap::new(),
                    unknown_scope: false,
                    unresolved_scope: false,
                    unmatched: false,
                    missing: vec![],
                    amendments: vec![],
                },
                touch_collisions: None,
                read: Ledgers { entries: vec![], torn: false, absent: false },
                judged: v(r#"{"kind":"status","name":"this-project","self":{"writer":"w","platform":"linux/x86_64"},"policy":{"min_hard_gates":1,"required":[],"trusted_writers":[],"floors":{},"attestors":{},"makes":[]},"obligations":{},"intents":{},"steps":[]}"#),
                report: Value::Null,
            }
        }

        #[test]
        fn a_refusal_after_recording_keeps_what_was_appended() {
            let root = scratch_root("after");
            let run = run_input_at(&root, &["l/other.ledger", "l/run.ledger"], "l/run.ledger");
            let (done, _) = finished_with(&run, &mut unchanged);
            assert!(done.is_ok());
            // Another listed ledger turns out corrupt when step 14 reads them again.
            fs::write(root.join("l/other.ledger"), b"garbage\n").unwrap();
            let got = rejudge(&run.status, empty_snapshot());
            assert_eq!(got.err().map(|s| s.reason), Some("corrupt-ledger"));
            assert_eq!(entries_in(&root, "l/run.ledger").len(), 2);
            // Read again without it, the recorded entries are what is judged.
            fs::remove_file(root.join("l/other.ledger")).unwrap();
            let s = match rejudge(&run.status, empty_snapshot()) {
                Ok(s) => s,
                Err(e) => panic!("refused: {} {}", e.reason, e.detail),
            };
            assert_eq!(s.read.entries.len(), 2);
            assert!(s.read.absent);
            assert_eq!(s.judged.get("steps").array().len(), 3);
            assert!(s.report.opt("obligations").is_some());
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn a_transcript_that_cannot_be_written_leaves_the_verdicts_recorded() {
            let root = scratch_root("late-transcript");
            let run = run_input_at(&root, &["l/run.ledger"], "l/run.ledger");
            let (done, _) = finished_with(&run, &mut unchanged);
            assert!(done.is_ok());
            // The transcript's path is taken after step 1 checked it.
            fs::write(root.join("t.json"), b"someone else's").unwrap();
            let got = write_transcript(&root, "t.json", &[v(r#"{"to":"kernel","message":{}}"#)]);
            assert_eq!(got.err().map(|s| s.reason), Some("transcript-not-written"));
            // The verdicts stay recorded, and the other file is left as it was.
            assert_eq!(entries_in(&root, "l/run.ledger").len(), 2);
            assert_eq!(fs::read(root.join("t.json")).unwrap(), b"someone else's");
            let _ = fs::remove_dir_all(&root);
        }
    }

    #[cfg(test)]
    mod plan_tests {
        use super::*;

        fn pair(b: &str, n: &str) -> (String, String) {
            (b.to_owned(), n.to_owned())
        }

        /// A report giving each name its status, as the status rules write one.
        fn report(statuses: &[(&str, &str)]) -> Value {
            let obligations = statuses
                .iter()
                .map(|(n, s)| (n.to_string(), json::object(vec![("status", json::string(s))])))
                .collect();
            json::object(vec![("obligations", Value::Object(obligations))])
        }

        #[test]
        fn nothing_listed_plans_nothing() {
            // As in the cases where the executor is sent nothing.
            let p = plan(&[], &[], &report(&[]), 0);
            assert!(p.to_check.is_empty() && p.reused.is_empty());
            assert_eq!((p.obligations, p.not_checkable), (0, 0));
        }

        #[test]
        fn current_results_are_reused_and_unknown_is_checked() {
            let listed = [
                pair("t.check", "o4"),
                pair("b", "o9"),
                pair("t.check", "o1"),
                pair("t.check", "o2"),
                pair("t.check", "o3"),
                pair("t.check", "o5"),
            ];
            let r = report(&[
                ("o1", "passed"),
                ("o2", "failed"),
                ("o3", "conflict"),
                ("o4", "unknown"),
                ("o9", "unknown"),
            ]);
            let p = plan(&listed, &["o5".to_owned()], &r, 0);
            assert_eq!(p.reused, vec![pair("t.check", "o1"), pair("t.check", "o2"), pair("t.check", "o3")]);
            // Sorted by binding, then name; o5, absent from the report, is no current result.
            assert_eq!(p.to_check, vec![pair("b", "o9"), pair("t.check", "o4"), pair("t.check", "o5")]);
            assert_eq!(p.reused.len() + p.known_unsupported + p.to_check.len(), p.obligations);
            // A name listed and rejected is checked as listed, and counted as not checkable.
            assert_eq!((p.obligations, p.not_checkable), (6, 1));
        }

        /// Decision 0094: a failure and a conflict count, however their runs were isolated.
        #[test]
        fn a_pass_below_the_isolation_minimum_is_checked_again() {
            let results = [
                ("o1", "passed", None),
                ("o2", "passed", Some("none")),
                ("o3", "passed", Some("best-effort")),
                ("o4", "passed", Some("enforced")),
                ("o5", "failed", Some("none")),
                ("o6", "conflict", Some("none")),
            ];
            let obligations = results
                .iter()
                .map(|(name, status, isolation)| {
                    let mut item = vec![("status", json::string(status))];
                    item.extend(isolation.map(|word| ("isolation", json::string(word))));
                    (name.to_string(), json::object(item))
                })
                .collect();
            let report = json::object(vec![("obligations", Value::Object(obligations))]);
            let listed: Vec<_> = results.iter().map(|(name, ..)| pair("t", name)).collect();
            let checked = |minimum| plan(&listed, &[], &report, minimum).to_check;
            assert_eq!(checked(0), vec![]);
            assert_eq!(checked(1), vec![pair("t", "o1"), pair("t", "o2")]);
            assert_eq!(checked(2), vec![pair("t", "o1"), pair("t", "o2"), pair("t", "o3")]);
        }

        #[test]
        fn a_planted_selection_is_caught() {
            // Two wrong readings of "current": only `passed`, or anything not
            // `failed`. Each misplaces an obligation the test above places.
            let r = report(&[("o1", "passed"), ("o2", "failed"), ("o3", "conflict"), ("o4", "unknown")]);
            let listed = [pair("t", "o1"), pair("t", "o2"), pair("t", "o3"), pair("t", "o4")];
            let right = plan(&listed, &[], &r, 0).to_check;
            let only_passed: Vec<_> = listed
                .iter()
                .filter(|(_, n)| r.get("obligations").get(n).text("status") != Some("passed"))
                .cloned()
                .collect();
            let not_failed: Vec<_> = listed
                .iter()
                .filter(|(_, n)| r.get("obligations").get(n).text("status") == Some("failed"))
                .cloned()
                .collect();
            assert_eq!(right, vec![pair("t", "o4")]);
            assert_ne!(right, only_passed);
            assert_ne!(right, not_failed);
        }

        #[test]
        fn an_empty_ledger_plans_every_listed_obligation() {
            // The real status rules on a scenario with no ledger entries:
            // every obligation is unknown, never-run, so every one is checked.
            let judged = json::object(vec![
                ("kind", json::string("status")),
                ("name", json::string("this-project")),
                (
                    "self",
                    json::object(vec![
                        ("writer", json::string("w")),
                        ("platform", json::string("linux/x86_64")),
                    ]),
                ),
                (
                    "policy",
                    json::object(vec![
                        ("min_hard_gates", Value::Number(1)),
                        ("required", Value::Array(vec![])),
                        ("trusted_writers", Value::Array(vec![])),
                        ("floors", Value::Object(vec![])),
                        ("attestors", Value::Object(vec![])),
                        ("makes", Value::Array(vec![])),
                    ]),
                ),
                (
                    "obligations",
                    json::object(vec![
                        ("o1", json::object(vec![("preimage", Value::Object(vec![]))])),
                        ("o2", json::object(vec![("preimage", Value::Object(vec![]))])),
                    ]),
                ),
                ("intents", Value::Object(vec![])),
                (
                    "steps",
                    Value::Array(vec![json::object(vec![(
                        "do",
                        json::object(vec![(
                            "set_gate",
                            json::object(vec![
                                ("intent", json::string("")),
                                ("criterion", json::string("")),
                                ("to", json::string("hard")),
                            ]),
                        )]),
                    )])]),
                ),
            ]);
            let report = status::run(&judged).unwrap().pop().unwrap();
            assert_eq!(report.get("obligations").get("o1").text("status"), Some("unknown"));
            let p = plan(&[pair("t", "o2"), pair("t", "o1")], &[], &report, 0);
            assert_eq!(p.to_check, vec![pair("t", "o1"), pair("t", "o2")]);
            assert!(p.reused.is_empty());
        }
    }

    #[cfg(test)]
    mod verdict_tests {
        use super::*;

        fn pair(b: &str, n: &str) -> (String, String) {
            (b.to_owned(), n.to_owned())
        }

        /// A status scenario as the status command's step 10 makes one.
        fn scenario(obligations: Vec<(&str, Value)>, appends: Vec<Value>) -> Value {
            let mut steps: Vec<Value> = appends
                .into_iter()
                .map(|body| {
                    json::object(vec![(
                        "do",
                        json::object(vec![(
                            "append",
                            json::object(vec![("kind", json::string("evidence")), ("body", body)]),
                        )]),
                    )])
                })
                .collect();
            let neutral_step = json::object(vec![(
                "do",
                json::object(vec![(
                    "set_gate",
                    json::object(vec![
                        ("intent", json::string("")),
                        ("criterion", json::string("")),
                        ("to", json::string("hard")),
                    ]),
                )]),
            )]);
            steps.push(neutral_step);
            json::object(vec![
                ("kind", json::string("status")),
                ("name", json::string("this-project")),
                (
                    "self",
                    json::object(vec![
                        ("writer", json::string("w")),
                        ("platform", json::string("linux/x86_64")),
                    ]),
                ),
                (
                    "policy",
                    json::object(vec![
                        ("min_hard_gates", Value::Number(1)),
                        ("required", Value::Array(vec![])),
                        ("trusted_writers", Value::Array(vec![])),
                        ("floors", Value::Object(vec![])),
                        ("attestors", Value::Object(vec![])),
                        ("makes", Value::Array(vec![])),
                    ]),
                ),
                (
                    "obligations",
                    json::object(
                        obligations
                            .into_iter()
                            .map(|(n, p)| (n, json::object(vec![("preimage", p)])))
                            .collect(),
                    ),
                ),
                ("intents", Value::Object(vec![])),
                ("steps", Value::Array(steps)),
            ])
        }

        #[test]
        fn listed_and_rejected_keeps_its_verdict_and_rejected_only_is_not_planned() {
            let preimage = json::object(vec![
                ("obligation", json::string("o2-key")),
                ("kind", json::string("check")),
            ]);
            let record = json::object(vec![
                ("obligation", json::string("o2")),
                ("preimage", preimage.clone()),
                ("core_key", json::string(&canonical::identity(&preimage))),
                ("platform", json::string("linux/x86_64")),
                ("verdict", json::string("passed")),
                ("writer", json::string("w")),
            ]);
            let judged = scenario(
                vec![("o1", Value::Object(vec![])), ("o2", preimage)],
                vec![record],
            );
            // The verdict comes from the status rules, not from this test.
            let report = status::run(&judged).unwrap().pop().unwrap();
            let status_of = |n: &str| report.get("obligations").get(n).text("status").map(str::to_owned);
            assert_eq!(status_of("o2").as_deref(), Some("passed"));
            assert_eq!(status_of("o1").as_deref(), Some("unknown"));
            // o2 is listed and rejected; o7 is rejected only.
            let not_checkable = ["o2".to_owned(), "o7".to_owned()];
            let p = plan(&[pair("t", "o2"), pair("t", "o1")], &not_checkable, &report, 0);
            assert_eq!(p.reused, vec![pair("t", "o2")]);
            assert_eq!(p.to_check, vec![pair("t", "o1")]);
            assert!(!p.to_check.iter().chain(&p.reused).any(|(_, n)| n == "o7"));
            assert_eq!((p.obligations, p.not_checkable), (2, 2));
            // With no record, the listed-and-rejected name is checked as listed.
            let empty = status::run(&scenario(vec![("o2", Value::Object(vec![]))], vec![])).unwrap()
                .pop()
                .unwrap();
            let p = plan(&[pair("t", "o2")], &not_checkable, &empty, 0);
            assert_eq!(p.to_check, vec![pair("t", "o2")]);
        }
    }

    #[cfg(test)]
    mod kept_tests {
        use super::*;

        #[test]
        fn each_session_numbers_its_own_requests() {
            let (mut a, mut b) = (RequestIds::new(), RequestIds::new());
            // The enumeration is "1"; the first check on the same session is "2".
            assert_eq!(a.take(), "1");
            assert_eq!(a.take(), "2");
            // Another session starts again from "1".
            assert_eq!(b.take(), "1");
            assert_eq!(a.take(), "3");
        }

        fn obligation() -> Value {
            json::object(vec![
                ("name", json::string("o1")),
                ("kind", json::string("specification")),
                ("specified_by", Value::Array(vec![json::string("spec/a.tla")])),
                ("targets", Value::Array(vec![])),
                ("expect", json::string("violated")),
                ("config", json::object(vec![("depth", Value::Number(3))])),
                ("defect_of", json::string("o0")),
                ("inputs", Value::Array(vec![json::string("spec/a.tla")])),
            ])
        }

        #[test]
        fn a_check_is_started_with_the_obligation_as_enumerated() {
            let o = as_checked(&obligation(), "t.check", &[]);
            assert!(o.opt("inputs").is_none());
            assert_eq!(o.text("binding"), Some("t.check"));
            // Every other field as the provider gave it, `defect_of` and `config` included.
            for k in ["name", "kind", "specified_by", "targets", "expect", "config", "defect_of"] {
                assert_eq!(
                    o.opt(k).map(json::encode),
                    obligation().opt(k).map(json::encode),
                    "{k}"
                );
            }
            // A provider's own `binding` does not stand in for the binding.
            let mut forged = obligation();
            if let Value::Object(m) = &mut forged {
                m.push(("binding".to_owned(), json::string("other")));
            }
            assert_eq!(as_checked(&forged, "t.check", &[]).text("binding"), Some("t.check"));
        }

        #[test]
        fn targets_that_were_left_out_are_the_inputs_that_specified_by_does_not_name() {
            let mut short = obligation();
            if let Value::Object(m) = &mut short {
                m.retain(|(k, _)| k != "targets" && k != "inputs");
            }
            let files: Vec<(String, String)> = ["spec/a.cfg", "spec/a.tla", "spec/b.tla"]
                .map(|p| (p.to_owned(), format!("sha256:{p}")))
                .to_vec();
            let o = as_checked(&short, "t.check", &files);
            assert_eq!(json::encode(o.get("targets")), r#"["spec/a.cfg","spec/b.tla"]"#);
            assert!(o.opt("inputs").is_none());
            // Nor does a conformance check target what ties its two sides (decision 0100, rule 3).
            if let Value::Object(m) = &mut short {
                m.push(("mapping".to_owned(), Value::Array(vec![json::string("spec/a.cfg")])));
            }
            assert_eq!(json::encode(as_checked(&short, "t.check", &files).get("targets")), r#"["spec/b.tla"]"#);
        }

        #[test]
        fn what_was_measured_is_what_a_check_starts_with() {
            let tool = json::object(vec![
                ("name", json::string("checker")),
                ("version", json::string("2.1")),
                ("digest", json::string("sha256:cc")),
            ]);
            let c = Checkable {
                binding: "t.check".to_owned(),
                name: "o1".to_owned(),
                obligation: as_checked(&obligation(), "t.check", &[]),
                inputs: Files::new(vec![("spec/a.tla".to_owned(), "sha256:aa".to_owned())]),
                tools: Value::Array(vec![tool]),
                platform: json::object(vec![
                    ("os", json::string("linux")),
                    ("arch", json::string("x86_64")),
                ]),
                preimage: Value::Object(vec![]),
            };
            let start = c.start();
            assert_eq!(start.text("op"), Some("start"));
            let inputs = start.get("inputs").array();
            assert_eq!(inputs.len(), 1);
            assert_eq!(inputs[0].text("path"), Some("spec/a.tla"));
            assert_eq!(inputs[0].text("identity"), Some("sha256:aa"));
            // The full triple, version included, and the platform as given.
            assert_eq!(start.get("tools").array()[0].text("version"), Some("2.1"));
            assert_eq!(start.get("platform").text("os"), Some("linux"));
            assert_eq!(start.get("platform").text("arch"), Some("x86_64"));
            // The host rules see the same files and tools, keyed by digest.
            let ceiling = Some(("model".to_owned(), "bounded".to_owned()));
            let g = c.given(&["checker".to_owned()], &ceiling);
            assert_eq!(g.inputs, *c.inputs);
            assert_eq!(g.tools, vec![("checker".to_owned(), "sha256:cc".to_owned())]);
            assert_eq!(g.named(), vec!["spec/a.tla".to_owned()]);
            assert_eq!(g.ceiling, ceiling);
        }

        #[test]
        fn a_check_can_be_asked_for_under_what_the_binding_lists_and_the_manifest_offers() {
            let manifest = |caps: &[&str]| {
                json::object(vec![(
                    "capabilities",
                    Value::Array(
                        caps.iter()
                            .map(|c| json::object(vec![("capability", json::string(c))]))
                            .collect(),
                    ),
                )])
            };
            let under = |lists: &[&str], manifest: &Value| {
                let capabilities = lists.iter().map(|c| (*c).to_owned()).collect();
                checks_under(&Binding { name: "b".into(), provider: "p".into(), capabilities, patterns: vec![] }, manifest)
            };
            let (list, check, compare) = ("obligation.enumerate", "obligation.check", "conformance.check");
            assert_eq!(under(&[list, check], &manifest(&[list, check])), [check]);
            assert_eq!(under(&[list, check, compare], &manifest(&[compare, list, check])), [compare, check]);
            assert_eq!(under(&[list, compare], &manifest(&[list, check, compare])), [compare]);
            assert_eq!(under(&[list, check, compare], &manifest(&[list, compare])), [compare]);
            for (lists, offers) in [([list, check], [list, compare]), ([list, compare], [list, check]), ([list, list], [check, compare])] {
                assert!(under(&lists, &manifest(&offers)).is_empty(), "{lists:?} {offers:?}");
            }
            assert!(under(&[list, check], &json::object(vec![])).is_empty());
        }
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        /// A folder of the test's own: tests run in parallel.
        fn scratch(name: &str) -> PathBuf {
            let dir = std::env::temp_dir()
                .join(format!("dodona-run-input-{}-{name}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            dir
        }

        /// An input both step 1s accept, as fields to edit.
        fn fields(root: &Path) -> Vec<(String, Value)> {
            let site = json::object(vec![
                (
                    "platform",
                    json::object(vec![
                        ("os", json::string("linux")),
                        ("arch", json::string("x86_64")),
                    ]),
                ),
                ("writer", json::string("w")),
                ("runner", json::string("r")),
                ("tools", Value::Array(vec![])),
                ("providers", Value::Object(vec![])),
                ("deadline_ms", Value::Number(1000)),
            ]);
            let policy = json::object(vec![
                ("required", Value::Array(vec![])),
                ("min_hard_gates", Value::Number(1)),
                ("floors", Value::Object(vec![])),
                ("not_applied", Value::Array(vec![])),
            ]);
            let list = |items: &[&str]| Value::Array(items.iter().map(|s| json::string(s)).collect());
            vec![
                ("root", json::string(root.to_str().unwrap())),
                ("project", json::string("dodona.toml")),
                ("site", site),
                ("policy", policy),
                ("policy_source", json::string("test")),
                ("ledgers", list(&["l/run.ledger"])),
                ("owner_ledger", json::string("records/owner.ledger")),
                ("ledger", json::string("l/run.ledger")),
                ("executor", list(&["executor", "batch"])),
            ]
            .into_iter()
            .map(|(k, v)| (k.to_owned(), v))
            .collect()
        }

        fn with(mut f: Vec<(String, Value)>, key: &str, value: Value) -> Vec<(String, Value)> {
            f.retain(|(k, _)| k != key);
            f.push((key.to_owned(), value));
            f
        }

        /// The reason step 1 gives, or `ok`.
        fn reason(f: Vec<(String, Value)>) -> (&'static str, String) {
            match read(json::encode(&Value::Object(f)).as_bytes()) {
                Ok(_) => ("ok", String::new()),
                Err(s) => (s.reason, s.detail),
            }
        }

        fn strs(items: &[&str]) -> Value {
            Value::Array(items.iter().map(|s| json::string(s)).collect())
        }

        #[test]
        fn a_well_formed_input_is_accepted() {
            let root = scratch("accepted");
            fs::create_dir_all(root.join("out")).unwrap();
            let f = with(fields(&root), "transcript", json::string("out/t.json"));
            let got = read(json::encode(&Value::Object(f)).as_bytes());
            let got = match got {
                Ok(r) => r,
                Err(s) => panic!("refused: {} {}", s.reason, s.detail),
            };
            assert_eq!(got.ledger, "l/run.ledger");
            assert_eq!(got.executor, vec!["executor", "batch"]);
            assert_eq!(got.transcript.as_deref(), Some("out/t.json"));
            assert_eq!(got.status.owner_ledger, "records/owner.ledger");
            // No transcript is a run without one.
            assert_eq!(reason(fields(&root)).0, "ok");
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn a_name_a_disk_may_shorten_is_refused_by_its_spelling() {
            let root = scratch("aliases");
            let shortened = "ends in a dot or a space";
            let refused = |f: Vec<(String, Value)>| {
                let (why, detail) = reason(f);
                assert_eq!(why, "bad-input");
                assert!(detail.contains(shortened), "{detail}");
            };
            let run_ledger = |l: &str| {
                let f = with(fields(&root), "ledgers", strs(&[l]));
                with(f, "ledger", json::string(l))
            };
            // The run's ledger and the owner's, always.
            refused(run_ledger("l/run.ledger."));
            refused(run_ledger("l/run.ledger "));
            refused(run_ledger("l./run.ledger"));
            refused(run_ledger("l /run.ledger"));
            refused(with(fields(&root), "owner_ledger", json::string("records/owner.ledger.")));
            refused(with(fields(&root), "owner_ledger", json::string("records /owner.ledger")));
            // Dots and spaces inside a name, or a name starting with a dot, are not shortened.
            assert_eq!(reason(run_ledger("l/run.v1.ledger")).0, "ok");
            assert_eq!(reason(run_ledger("l/.run ledger")).0, "ok");
            // Without a transcript, other listed ledgers and the project file are
            // the status command's to read as they are spelt.
            let others = |f: Vec<(String, Value)>| {
                let f = with(f, "ledgers", strs(&["x/other.ledger.", "l/run.ledger"]));
                with(f, "project", json::string("dodona.toml "))
            };
            assert_eq!(reason(others(fields(&root))).0, "ok");
            // With one, every path the transcript must not land on is judged too.
            let t = |f: Vec<(String, Value)>, p: &str| with(f, "transcript", json::string(p));
            refused(t(others(fields(&root)), "t.json"));
            refused(t(with(fields(&root), "ledgers", strs(&["x/other.ledger.", "l/run.ledger"])), "t.json"));
            refused(t(with(fields(&root), "project", json::string("dodona.toml.")), "t.json"));
            refused(t(fields(&root), "t.json."));
            refused(t(fields(&root), "out /t.json"));
            assert_eq!(reason(t(fields(&root), "t.json")).0, "ok");
            // Judged before any file is looked at: a root that is not there is not reached.
            let missing = root.join("not-there");
            let f = with(fields(&missing), "owner_ledger", json::string("records/owner.ledger."));
            refused(f);
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn the_platform_is_kept_whole_and_the_status_platform_is_unchanged() {
            let root = scratch("platform");
            let mut f = fields(&root);
            let site = f.iter_mut().find(|(k, _)| k == "site").map(|(_, s)| s).unwrap();
            if let Some(p) = site.opt_mut("platform") {
                *p = json::parse(br#"{"libc":"gnu","arch":"x86_64","os":"linux"}"#).unwrap();
            }
            let got = match read(json::encode(&Value::Object(f)).as_bytes()) {
                Ok(r) => r,
                Err(s) => panic!("refused: {} {}", s.reason, s.detail),
            };
            // What status judges and records is OS + "/" + ARCH, as before.
            assert_eq!(got.status.platform, "linux/x86_64");
            // What a check is started on is the object as the site gave it.
            assert_eq!(got.status.platform_given.text("libc"), Some("gnu"));
            assert_eq!(
                json::encode(&got.status.platform_given),
                r#"{"arch":"x86_64","libc":"gnu","os":"linux"}"#
            );
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn the_ledger_must_be_listed() {
            // Case: "a ledger not listed among the ledgers".
            let root = scratch("unlisted");
            let f = with(fields(&root), "ledger", json::string("l/other.ledger"));
            assert_eq!(reason(f).0, "bad-input");
            // Cases: "a run's ledger listed before another is refused", "a run's ledger listed first and last is refused".
            for listed in [&["l/run.ledger", "l/other.ledger"][..], &["l/run.ledger", "l/other.ledger", "l/run.ledger"]] {
                assert_eq!(reason(with(fields(&root), "ledgers", strs(listed))).0, "bad-input");
            }
            assert_eq!(reason(with(fields(&root), "ledgers", strs(&["l/other.ledger", "l/run.ledger"]))).0, "ok");
            // Case: "ledgers that are not a list": refused, never a crash.
            let f = with(fields(&root), "ledgers", Value::Number(5));
            assert_eq!(reason(f).0, "bad-input");
            for bad in [Value::Null, Value::Number(1), json::string(""), json::string("/abs"), json::string("a/../b")] {
                assert_eq!(reason(with(fields(&root), "ledger", bad)).0, "bad-input");
            }
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn the_executor_is_a_command() {
            let root = scratch("executor");
            // Cases: "an executor that is no command", "an executor command holding a NUL".
            for bad in [strs(&[]), strs(&["prog\0x"]), strs(&["prog", "a\0"]), json::string("prog"), Value::Null] {
                assert_eq!(reason(with(fields(&root), "executor", bad)).0, "bad-input");
            }
            let f: Vec<_> = fields(&root).into_iter().filter(|(k, _)| k != "executor").collect();
            assert_eq!(reason(f).0, "bad-input");
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn the_owners_ledger_is_never_the_runs() {
            let root = scratch("owner");
            let as_owner = |owner: &str, ledger: &str| {
                let f = with(fields(&root), "owner_ledger", json::string(owner));
                let f = with(f, "ledgers", strs(&[ledger]));
                reason(with(f, "ledger", json::string(ledger))).0
            };
            // Cases: "the owner's ledger as the run's ledger" and "..., not yet
            // written, ...": no file is there in this test.
            assert_eq!(as_owner("records/owner.ledger", "records/owner.ledger"), "bad-input");
            // Case: "the owner's ledger spelt with other case".
            assert_eq!(as_owner("records/owner.ledger", "Records/owner.ledger"), "bad-input");
            // Case: "the owner's ledger in the other Unicode form".
            assert_eq!(as_owner("records/own\u{e9}r.ledger", "records/owne\u{301}r.ledger"), "bad-input");
            assert_eq!(as_owner("records/owne\u{301}r.ledger", "records/own\u{e9}r.ledger"), "bad-input");
            assert_eq!(as_owner("records/stra\u{df}e.ledger", "records/STRASSE.ledger"), "bad-input");
            // Another name is another ledger.
            assert_eq!(as_owner("records/owner.ledger", "records/other.ledger"), "ok");
            let _ = fs::remove_dir_all(&root);
        }

        /// The name rule is not plain equality or lower case: each of these
        /// would let the cases above through.
        #[test]
        fn a_planted_name_comparison_would_miss_them() {
            let pairs = [
                ("records/owner.ledger", "Records/owner.ledger"),
                ("records/own\u{e9}r.ledger", "records/owne\u{301}r.ledger"),
                ("records/stra\u{df}e.ledger", "records/STRASSE.ledger"),
            ];
            for (a, b) in pairs {
                assert_eq!(disk_name(a), disk_name(b), "{a} {b}");
            }
            assert!(pairs.iter().all(|(a, b)| a != b));
            assert!(pairs[1..].iter().all(|(a, b)| a.to_lowercase() != b.to_lowercase()));
            assert_ne!(unicode::nfc(pairs[0].0), unicode::nfc(pairs[0].1));
            assert_ne!(unicode::nfc(pairs[2].0), unicode::nfc(pairs[2].1));
            assert_ne!(disk_name("records/owner.ledger"), disk_name("records/owner.ledgers"));
        }

        #[test]
        fn a_transcript_is_a_new_file_and_names_nothing_else() {
            let root = scratch("transcript");
            fs::write(root.join("notes.txt"), b"there").unwrap();
            let t = |p: &str| reason(with(fields(&root), "transcript", json::string(p)));
            // Each refusal by the rule it is for: the details tell them apart,
            // so a rule taken away is not hidden by a later one.
            let refused = |p: &str, rule: &str| {
                let (why, detail) = t(p);
                assert_eq!(why, "bad-input", "{p}");
                assert!(detail.contains(rule), "{p}: {detail}");
            };
            // Case: "a transcript path holding a NUL".
            refused("trans\0cript.json", "relative path");
            refused("/abs.json", "relative path");
            // Case: "a transcript written over a ledger".
            refused("l/run.ledger", "names a ledger");
            // Case: "a transcript named like a ledger in other case".
            refused("L/Run.Ledger", "names a ledger");
            // Cases: "a transcript at a ledger's lock", "... at the owner's ledger's lock".
            refused("l/run.ledger.lock", "names a ledger");
            refused("records/owner.ledger.lock", "names a ledger");
            refused("records/owner.ledger", "names a ledger");
            // The project file, compared the same way.
            refused("Dodona.toml", "names a ledger");
            // Case: "a transcript over a file that is there", on a file no other rule names.
            refused("notes.txt", "there already");
            // Case: "a transcript in a folder that is not there".
            refused("nowhere/t.json", "folder");
            assert_eq!(reason(with(fields(&root), "transcript", Value::Number(1))).0, "bad-input");
            assert_eq!(t("t.json").0, "ok");
            let _ = fs::remove_dir_all(&root);
        }

        #[cfg(unix)]
        #[test]
        fn links_on_the_way_are_refused() {
            let root = scratch("links");
            fs::create_dir_all(root.join("real")).unwrap();
            std::os::unix::fs::symlink(root.join("real"), root.join("lk")).unwrap();
            // Case: "the run's ledger behind a link".
            let f = with(fields(&root), "ledgers", strs(&["lk/run.ledger"]));
            assert_eq!(reason(with(f, "ledger", json::string("lk/run.ledger"))).0, "bad-input");
            // Case: "a transcript behind a link".
            let f = with(fields(&root), "transcript", json::string("lk/t.json"));
            assert_eq!(reason(f).0, "bad-input");
            // The same paths through the folder itself are accepted.
            let f = with(fields(&root), "ledgers", strs(&["real/run.ledger"]));
            assert_eq!(reason(with(f, "ledger", json::string("real/run.ledger"))).0, "ok");
            let f = with(fields(&root), "transcript", json::string("real/t.json"));
            assert_eq!(reason(f).0, "ok");
            let _ = fs::remove_dir_all(&root);
        }

        // Hard links and `same_file` exist on both; only links of the other
        // kind need privileges on Windows.
        #[cfg(any(unix, windows))]
        #[test]
        fn a_hard_link_to_the_owners_ledger_is_the_owners() {
            // Case: "the run's ledger a hard link to the owner's". The names
            // differ, so only the same-file rule can refuse it.
            let root = scratch("hardlink");
            fs::create_dir_all(root.join("records")).unwrap();
            fs::create_dir_all(root.join("l")).unwrap();
            fs::write(root.join("records/owner.ledger"), b"").unwrap();
            assert_ne!(disk_name("l/run.ledger"), disk_name("records/owner.ledger"));
            assert_eq!(reason(fields(&root)).0, "ok");
            fs::hard_link(root.join("records/owner.ledger"), root.join("l/run.ledger")).unwrap();
            assert_eq!(reason(fields(&root)).0, "bad-input");
            let _ = fs::remove_dir_all(&root);
        }

        #[test]
        fn the_runs_fields_are_judged_first() {
            // A root that names no folder is the status checks' bad-input; a
            // bad executor is found before it, and no file check is made.
            let root = scratch("first");
            let missing = root.join("not-there");
            let f = with(fields(&missing), "executor", strs(&[]));
            let (why, detail) = reason(f);
            assert_eq!(why, "bad-input");
            assert!(detail.contains("executor"), "{detail}");
            let (why, detail) = reason(fields(&missing));
            assert_eq!(why, "bad-input");
            assert!(detail.contains("root"), "{detail}");
            // An empty root names no folder, whatever folder the test runs in.
            let f = with(fields(&root), "root", json::string(""));
            assert_eq!(reason(f).0, "bad-input");
            let _ = fs::remove_dir_all(&root);
        }
    }
}
