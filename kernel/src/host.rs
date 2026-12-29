//! One check taken from a provider to a verdict (conformance/README.md, "Host
//! checks: rules a schema cannot express"). The provider and the executor are
//! commands the kernel is given; it names neither.
//!
//! The rules are pure functions of what the provider said and what the check was
//! given, each returning the reason it is broken: `read_input` for the host's own
//! input, `manifest` for the manifest, `run_fault` for a `next`, `report_fault`
//! for what an executor reports, `final_verdict` for a `final`.
use crate::canonical;
use crate::fields;
use crate::json::{self, Value};
use crate::path;
use crate::proc::{self, Ending, Teardown, Tree};
use crate::session::{answer_fault, hello};
use crate::status::{checked_under, checking, compares, ROLES};
use crate::wire::{self, Log, Peer};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::io::{Read, Write};
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

/// A check may ask for this many runs; the next is refused.
pub const MAX_RUNS: usize = 8;
/// The longest line the host reads from a provider in a check.
pub const MAX_LINE: usize = 1 << 20;
/// The strength ranks, weakest first.
pub const RANKS: [&str; 4] = ["documented", "sampled", "bounded", "exhaustive"];
/// The verdicts a provider may give.
pub const VERDICTS: [&str; 4] = ["passed", "failed", "error", "unsupported"];
/// The largest attachment the host hashes again.
pub const MAX_ATTACHMENT: u64 = 64 << 20;
/// The longest the host waits for an executor: 24 hours.
pub const MAX_WALL_MS: u64 = 24 * 60 * 60 * 1000;
/// How much longer than a run's `wall_ms` the host waits for its executor.
pub const EXECUTOR_GRACE_MS: u64 = 60 * 1000;
/// The most of an executor's output a host reads, counted from its first byte
/// up to and including the line feed that ends its report (issue 211).
pub const REPORT_CAP: usize = 16 << 20;

/// What the check was given, and what the manifest declared.
pub struct Given {
    pub obligation: Value,
    pub inputs: Vec<(String, String)>,
    pub tools: Vec<(String, String)>,
    pub platform: Value,
    pub declared: Vec<String>,
    pub ceiling: Ceiling,
}
/// The class and rank the manifest declares for the capability of the check, if it does.
pub type Ceiling = Option<(String, String)>;
/// The class and rank the manifest declares for each capability that can check, where it does.
pub type Strengths = BTreeMap<&'static str, (String, String)>;
/// The files that an obligation names in each role that it has a list for.
pub type Lists = Vec<(&'static str, Vec<String>)>;

impl Given {
    /// The files the obligation names, in whatever role.
    pub fn named(&self) -> Vec<String> {
        lists_of(&self.obligation).into_iter().flat_map(|(_, files)| files).collect()
    }
}

/// The lists of files that stand in an obligation.
pub fn lists_of(obligation: &Value) -> Lists {
    let has_it = |role: &&str| obligation.opt(role).is_some();
    let files = |role| strings(obligation.opt(role)).into_iter().map(str::to_owned).collect();
    ROLES.into_iter().filter(has_it).map(|role| (role, files(role))).collect()
}

/// Decision 0100, rule 2: a conformance check names at least one file that ties its two sides, and no other kind has
/// such a list.
pub fn mapping_fits_the_kind(obligation: &Value) -> bool {
    let mapping = obligation.opt("mapping");
    if compares(obligation) {
        all_strings(mapping) && !strings(mapping).is_empty()
    } else {
        mapping.is_none()
    }
}

/// What is wrong with the lists of files that an obligation names, if something is (decision 0100, rules 3 and 4).
/// `lists` holds all of them, also one that the obligation leaves out.
pub fn fault_of_lists(obligation: &Value, lists: &Lists) -> Option<String> {
    if let Some((role, files)) = lists.iter().find(|(_, files)| !json::sorted_once(files)) {
        let first = files.windows(2).find(|pair| !json::sorted_once(pair)).map_or("", |pair| &pair[1]);
        return Some(format!("`{role}` is not sorted, or holds a file twice: {first} is the first out of place"));
    }
    if !compares(obligation) {
        return None;
    }
    if let Some((role, _)) = lists.iter().find(|(_, files)| files.is_empty()) {
        return Some(format!("`{role}` holds no file"));
    }
    lists.iter().enumerate().find_map(|(at, (one, files))| {
        lists[at + 1..].iter().find_map(|(other, theirs)| {
            let theirs: HashSet<&String> = theirs.iter().collect();
            let both = files.iter().find(|file| theirs.contains(file))?;
            Some(format!("`{one}` and `{other}` both hold {both}"))
        })
    })
}

fn same(a: Option<&Value>, b: Option<&Value>) -> bool {
    match (a, b) {
        (Some(a), Some(b)) => json::encode(a) == json::encode(b),
        _ => false,
    }
}

fn is_object(v: Option<&Value>) -> bool {
    matches!(v, Some(Value::Object(_)))
}

/// The strings of a list, leaving out anything else in it.
fn strings(v: Option<&Value>) -> Vec<&str> {
    match v {
        Some(Value::Array(a)) => a
            .iter()
            .filter_map(|x| match x {
                Value::String(s) => Some(s.as_str()),
                _ => None,
            })
            .collect(),
        _ => vec![],
    }
}

/// Whether a value is a list of strings.
fn all_strings(v: Option<&Value>) -> bool {
    matches!(v, Some(Value::Array(a)) if a.len() == strings(v).len())
}

/// Whether a value is a list of objects, each with a string under every field named.
fn objects_with(v: Option<&Value>, fields: &[&str]) -> bool {
    matches!(v, Some(Value::Array(a)) if a.iter().all(|e| {
        matches!(e, Value::Object(_)) && fields.iter().all(|f| e.text(f).is_some())
    }))
}

/// The values under one string field of each entry of a list.
fn field_of<'a>(v: Option<&'a Value>, field: &str) -> Vec<&'a str> {
    match v {
        Some(Value::Array(a)) => a.iter().filter_map(|e| e.text(field)).collect(),
        _ => vec![],
    }
}

/// Every `${tool:NAME}` in an argument, with what follows it up to the end.
fn tool_refs(arg: &str) -> Vec<(&str, &str)> {
    let mut found = Vec::new();
    let mut rest = arg;
    while let Some(at) = rest.find("${tool:") {
        let after = &rest[at + "${tool:".len()..];
        match after.find('}') {
            Some(close) => {
                found.push((&after[..close], &after[close + 1..]));
                rest = &after[close + 1..];
            }
            None => break,
        }
    }
    found
}

fn passes(p: &str) -> bool {
    path::check(p.as_bytes()).is_none()
}

/// A character that can start or join a path, or is not printable ASCII.
fn needs_to_be_a_file(arg: &str) -> bool {
    arg.contains("..")
        || arg
            .chars()
            .any(|c| "/\\~@$%".contains(c) || !(' '..='~').contains(&c))
}

/// Whether an argument is, whole, one file of a tool: `${tool:NAME}/PATH`.
/// What PATH may hold is rule 5's.
fn whole_tool_file(arg: &str) -> bool {
    let refs = tool_refs(arg);
    refs.len() == 1 && arg.starts_with("${tool:") && refs[0].1.starts_with('/')
}

/// Rule 5 for the PATH of `${tool:NAME}/PATH`: the path check, and every
/// segment ASCII letters, digits, `.`, `_` and `-` only, so that nothing can be
/// carried after the file.
fn tool_file_passes(file: &str) -> bool {
    passes(file)
        && file.split('/').all(|s| {
            s.chars()
                .all(|c| c.is_ascii_alphanumeric() || "._-".contains(c))
        })
}

/// Output entries for semantic checks. Rule 2 separately requires a list.
fn run_outputs(run: &Value) -> &[Value] {
    match run.opt("outputs") {
        Some(Value::Array(outputs)) => outputs,
        _ => &[],
    }
}

/// Rule 2: whether a run description has its shape. `env` is left to rule 7.
pub fn described(run: &Value) -> bool {
    let program = run.opt("program");
    let integers = |l: &Value| match l {
        Value::Object(o) => o.iter().all(|(_, v)| matches!(v, Value::Number(_))),
        _ => false,
    };
    matches!(run, Value::Object(_))
        && fields::unknown("next", run).is_none()
        && is_object(program)
        && program.is_some_and(|p| p.text("tool").is_some() && p.text("path").is_some())
        && matches!(run.opt("args"), Some(Value::Array(_)))
        && objects_with(run.opt("inputs"), &["path", "identity"])
        && objects_with(run.opt("outputs"), &["path"])
        && run_outputs(run).iter().all(|output| {
            ["directory", "optional"]
                .iter()
                .all(|key| output.opt(key).is_none_or(|v| matches!(v, Value::Bool(_))))
        })
        && objects_with(run.opt("tools"), &["name", "digest"])
        && is_object(run.opt("platform"))
        && run.opt("cwd").is_none_or(|c| matches!(c, Value::String(_)))
        && run.opt("limits").is_none_or(integers)
}

/// Why a run the provider asks for may not start, if it may not. `runs` is how
/// many runs this check has already started. The rules are kept in their order.
pub fn run_fault(g: &Given, runs: usize, run: &Value) -> Option<&'static str> {
    // 1. No more than eight runs.
    if runs >= MAX_RUNS {
        return Some("too-many-runs");
    }
    // 2. The description has its shape.
    if !described(run) {
        return Some("bad-description");
    }
    let program = run.get("program");
    let args = strings(run.opt("args"));
    let inputs = field_of(run.opt("inputs"), "path");
    let outputs = field_of(run.opt("outputs"), "path");
    let run_tools = run.get("tools").array();
    // 3. The platform the check was asked for.
    if !same(run.opt("platform"), Some(&g.platform)) {
        return Some("platform-mismatch");
    }
    // 4. Every tool named is declared, and given to this check by digest.
    let mut named = vec![program.text("tool").unwrap_or_default()];
    named.extend(args.iter().flat_map(|a| tool_refs(a)).map(|(name, _)| name));
    if named.iter().any(|t| !g.declared.iter().any(|d| d == t)) {
        return Some("undeclared-tool");
    }
    if named.iter().any(|t| !g.tools.iter().any(|(n, _)| n == t)) {
        return Some("tool-not-in-key");
    }
    if named
        .iter()
        .any(|t| !run_tools.iter().any(|e| e.text("name") == Some(t)))
    {
        return Some("tool-not-in-run");
    }
    let given = |e: &Value| {
        g.tools
            .iter()
            .find(|(n, _)| Some(n.as_str()) == e.text("name"))
    };
    if run_tools.iter().any(|e| given(e).is_none()) {
        return Some("tool-not-in-key");
    }
    if run_tools
        .iter()
        .any(|e| given(e).map(|(_, d)| d.as_str()) != e.text("digest"))
    {
        return Some("tool-digest-mismatch");
    }
    // 5. Every path passes the path check. An argument holding NUL is left to rule 10.
    let words: Vec<&str> = args.iter().copied().filter(|a| !a.contains('\0')).collect();
    let mut paths = vec![program.text("path").unwrap_or_default()];
    paths.extend(inputs.iter().chain(outputs.iter()));
    let tool_files: Vec<&str> = words
        .iter()
        .flat_map(|a| tool_refs(a))
        .filter_map(|(_, after)| after.strip_prefix('/'))
        .collect();
    paths.extend(run.text("cwd"));
    if !paths.iter().all(|p| passes(p)) {
        return Some("bad-path");
    }
    if !tool_files.iter().all(|f| tool_file_passes(f)) {
        return Some("bad-path");
    }
    // 6. An argument that could name a file is, whole, one of the run's files.
    let file_arg = |a: &&str| inputs.contains(a) || whole_tool_file(a);
    if words.iter().any(|a| needs_to_be_a_file(a) && !file_arg(a)) {
        return Some("bad-path");
    }
    // 7. No environment, whatever its value.
    if run.opt("env").is_some() {
        return Some("env-not-allowed");
    }
    // 8. No output over an input of the run or of the check, whatever the ASCII case.
    let over = |o: &&str| {
        let o = o.to_ascii_lowercase();
        inputs.iter().any(|i| i.to_ascii_lowercase() == o)
            || g.inputs.iter().any(|(i, _)| i.to_ascii_lowercase() == o)
    };
    if outputs.iter().any(over) {
        return Some("output-overwrites-input");
    }
    for output in run_outputs(run) {
        if !matches!(output.opt("directory"), Some(Value::Bool(true))) {
            continue;
        }
        let path = crate::unicode::fold(output.get("path").str());
        let prefix = format!("{path}/");
        if inputs
            .iter()
            .copied()
            .chain(g.inputs.iter().map(|(name, _)| name.as_str()))
            .any(|input| {
                let input = crate::unicode::fold(input);
                input == path || input.starts_with(&prefix)
            })
        {
            return Some("output-overwrites-input");
        }
    }
    // 9. Every input is in the key, with the identity it has there.
    let entries = run.get("inputs").array();
    let keyed = |e: &Value| {
        g.inputs
            .iter()
            .find(|(p, _)| Some(p.as_str()) == e.text("path"))
    };
    if entries.iter().any(|e| keyed(e).is_none()) {
        return Some("input-not-in-key");
    }
    if entries
        .iter()
        .any(|e| keyed(e).map(|(_, i)| i.as_str()) != e.text("identity"))
    {
        return Some("identity-mismatch");
    }
    // 10. Every argument is a string without NUL.
    if !all_strings(run.opt("args")) || args.iter().any(|a| a.contains('\0')) {
        return Some("bad-arguments");
    }
    // 11. The run reads every file its obligation names.
    if g.named().iter().any(|n| !inputs.contains(&n.as_str())) {
        return Some("missing-input");
    }
    None
}

/// The key a run is given to the executor under: its check, its number, its description.
pub fn run_key(obligation: &Value, inputs: &Value, number: usize, description: &Value) -> String {
    let check = canonical::identity(&json::object(vec![
        ("obligation", obligation.clone()),
        ("inputs", inputs.clone()),
    ]));
    canonical::identity(&json::object(vec![
        ("check", json::string(&check)),
        ("run", Value::Number(number as i64)),
        (
            "description",
            json::string(&canonical::identity(description)),
        ),
    ]))
}

/// The tools of a list as (name, digest) pairs, sorted, or None if one is not.
fn tool_pairs(v: Option<&Value>) -> Option<Vec<(String, String)>> {
    let mut pairs = match v {
        Some(Value::Array(a)) => a
            .iter()
            .map(|t| Some((t.text("name")?.to_owned(), t.text("digest")?.to_owned())))
            .collect::<Option<Vec<_>>>()?,
        _ => return None,
    };
    pairs.sort();
    Some(pairs)
}

/// A site-configured reader whose project root is held before work starts.
pub struct DirectoryReader {
    peer: Peer,
    log: Log,
    next_id: i64,
}

impl DirectoryReader {
    pub fn start(command: &[String], root: &Path) -> Result<Self, &'static str> {
        let (program, args) = command.split_first().ok_or("output-reader-not-ready")?;
        let mut tree = Tree::spawn(
            Command::new(program)
                .args(args)
                .current_dir(root)
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped()),
        ).map_err(|_| "output-reader-not-ready")?;
        let log = Log::drain(tree.child.stderr.take().expect("piped"), 4096);
        let mut reader = Self { peer: Peer::new(tree, 8 << 20, true), log, next_id: 0 };
        let until = Instant::now() + Duration::from_secs(30);
        let ready = json::object(vec![("type", json::string("ready"))]);
        if !same(reader.peer.read(until).ok().as_ref(), Some(&ready)) {
            return Err("output-reader-not-ready");
        }
        Ok(reader)
    }

    fn measure(&mut self, stored: &str) -> Option<Value> {
        if !passes(stored) {
            return None;
        }
        self.next_id = self.next_id.checked_add(1)?;
        let id = Value::Number(self.next_id);
        let request = json::object(vec![
            ("type", json::string("measure")),
            ("id", id.clone()),
            ("path", json::string(stored)),
        ]);
        let until = Instant::now() + Duration::from_secs(30);
        let reply = match self.peer.send(&request, until).and_then(|_| self.peer.read(until)) {
            Ok(reply) if same(reply.opt("id"), Some(&id)) => reply,
            _ => {
                self.peer.end();
                return None;
            }
        };
        let Value::Object(fields) = &reply else { return None };
        if fields.len() == 2 && reply.text("type") == Some("error") {
            return None;
        }
        let entries = match reply.opt("entries") {
            Some(Value::Array(entries)) if fields.len() == 3 && reply.text("type") == Some("measured") => entries,
            _ => {
                self.peer.end();
                return None;
            }
        };
        let mut folded = HashSet::new();
        let mut prior = None;
        for entry in entries {
            let Value::Object(fields) = entry else { return None };
            let path = entry.text("path")?;
            if !passes(path) || !folded.insert(crate::unicode::fold(path))
                || prior.is_some_and(|p| json::key_order(p, path).is_ge())
            {
                return None;
            }
            match entry.text("kind")? {
                "directory" if fields.len() == 2 => (),
                "file" if fields.len() == 3 && entry.text("identity").is_some_and(|id| {
                    id.strip_prefix("sha256:").is_some_and(|digest| {
                        digest.len() == 64 && digest.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
                    })
                }) => (),
                _ => return None,
            }
            prior = Some(path);
        }
        reply.opt("entries").cloned()
    }
}

impl DirectoryReader {
    /// End the reader and everything it started, and say whether that is
    /// confirmed (proc.rs). Once: a reader already ended mid-run, after a
    /// reply it could not use, answers how that ending went.
    pub fn close(&mut self) -> Ending {
        self.peer.end();
        self.log.settle();
        self.peer.ending()
    }
    /// For tests: a reader on a peer given whole, with no `ready` asked for.
    #[cfg(test)]
    pub(crate) fn over(peer: Peer, log: Log) -> Self {
        Self {
            peer,
            log,
            next_id: 0,
        }
    }
}

impl Drop for DirectoryReader {
    fn drop(&mut self) {
        // A caller that reports how the reader ended has closed it already;
        // this ends it on every other way out.
        let _ = self.close();
    }
}

fn valid_output_directories(run: &Value, report: &Value, mut reader: Option<&mut DirectoryReader>) -> bool {
    let mut expected = HashMap::new();
    if let Some(Value::Array(outputs)) = run.opt("outputs") {
        for output in outputs {
            if matches!(output.opt("directory"), Some(Value::Bool(true))) {
                let name = output.text("path").unwrap_or_default();
                let optional = matches!(output.opt("optional"), Some(Value::Bool(true)));
                if expected.insert(name, optional).is_some() {
                    return false;
                }
            }
        }
    }
    if !expected.is_empty() && reader.is_none() {
        return false;
    }
    let outputs = match report.opt("outputs") {
        Some(Value::Array(outputs)) => outputs.as_slice(),
        None => &[],
        _ => return expected.is_empty(),
    };
    let mut checked = HashSet::new();
    for item in outputs {
        let Value::Object(fields) = item else {
            if !expected.is_empty() {
                return false;
            }
            continue;
        };
        let name = item.text("path").unwrap_or_default();
        let declared = expected.contains_key(name);
        if !matches!(item.opt("directory"), Some(Value::Bool(true))) {
            if declared || item.opt("directory").is_some() {
                return false;
            }
            continue;
        }
        if !declared || !checked.insert(name) || fields.len() != 5 {
            return false;
        }
        let (Some(stored), Some(Value::Array(_))) =
            (item.text("stored"), item.opt("entries"))
        else {
            return false;
        };
        let Some(entries) = reader.as_deref_mut().and_then(|r| r.measure(stored)) else {
            return false;
        };
        if !same(Some(&entries), item.opt("entries")) {
            return false;
        }
        let measured = canonical::identity(&json::object(vec![
            ("directory", Value::Number(1)),
            ("entries", entries),
        ]));
        if item.text("identity") != Some(&measured) {
            return false;
        }
    }
    expected
        .into_iter()
        .all(|(name, optional)| optional || checked.contains(name))
}

/// A capture named by an executor report must be measured before the provider sees it.
fn valid_captured_output(root: &Path, report: &Value) -> bool {
    let Some(capture) = report.opt("captured_output") else {
        return true; // older executors can omit the capture
    };
    let Value::Object(fields) = capture else {
        return false;
    };
    if fields.iter().any(|(key, _)| !matches!(key.as_str(), "path" | "identity" | "name"))
        || capture.opt("name").is_some_and(|name| {
            !matches!(name, Value::String(name) if (1..=512).contains(&name.chars().take(513).count()))
        })
    {
        return false;
    }
    let (Some(path), Some(identity)) = (capture.text("path"), capture.text("identity")) else {
        return false;
    };
    if !passes(path) {
        return false;
    }
    let Some((at, metadata)) = file_under(root, path) else {
        return false;
    };
    if !metadata.is_file() {
        return false;
    }
    std::fs::File::open(at)
        .ok()
        .filter(|file| file.metadata().is_ok_and(|metadata| metadata.is_file()))
        .and_then(|file| canonical::sha256_reader(file).ok())
        .is_some_and(|digest| format!("sha256:{digest}") == identity)
}

/// The ends of a run that was cut short, in the protocol's words, each of them the host's reason.
const CUT_SHORT: [&str; 3] = ["timed-out", "cancelled", "limit-exceeded"];

/// The verdict that ends the check when an executor's report is not a run that
/// exited as described, with the host's reason for it (decision 0080); None when
/// the provider is to be given the report.
pub fn report_fault(
    root: &Path,
    run: &Value,
    report: Option<&Value>,
    reader: Option<&mut DirectoryReader>,
) -> Option<(&'static str, &'static str)> {
    let report = match report {
        Some(r @ Value::Object(_)) => r,
        _ => return Some(("error", "run-report-mismatch")),
    };
    let end = report.text("end");
    if end == Some("unavailable") {
        return Some(("unavailable", "executor-unavailable"));
    }
    if let Some(cut) = CUT_SHORT.into_iter().find(|cut| end == Some(cut)) {
        return Some(("error", cut));
    }
    if end != Some("exited") {
        return Some(("error", "run-report-mismatch"));
    }
    if !same(report.opt("platform"), run.opt("platform")) {
        return Some(("error", "run-report-mismatch"));
    }
    if tool_pairs(report.opt("tools_ran")).is_none()
        || tool_pairs(report.opt("tools_ran")) != tool_pairs(run.opt("tools"))
    {
        return Some(("error", "run-report-mismatch"));
    }
    if !valid_output_directories(run, report, reader) || !valid_captured_output(root, report) {
        return Some(("error", "run-output-mismatch"));
    }
    None
}

/// Locate a project file and get its metadata without traversing symbolic links.
fn file_under(root: &Path, path: &str) -> Option<(std::path::PathBuf, std::fs::Metadata)> {
    let mut at = root.to_path_buf();
    for segment in path.split('/') {
        at.push(segment);
        if std::fs::symlink_metadata(&at)
            .ok()?
            .file_type()
            .is_symlink()
        {
            return None;
        }
    }
    // No step is a link, so the file's own metadata is the file's.
    let metadata = std::fs::metadata(&at).ok()?;
    Some((at, metadata))
}

/// Read an attachment, with its existing size limit.
pub fn attachment(root: &Path, path: &str) -> Option<Vec<u8>> {
    let (at, meta) = file_under(root, path)?;
    if !meta.file_type().is_file() || meta.len() > MAX_ATTACHMENT {
        return None;
    }
    let mut bytes = Vec::new();
    std::fs::File::open(at)
        .ok()?
        .take(MAX_ATTACHMENT + 1)
        .read_to_end(&mut bytes)
        .ok()?;
    (bytes.len() as u64 <= MAX_ATTACHMENT).then_some(bytes)
}

/// What one answer of a check asks for.
pub enum Shape<'a> {
    Next(&'a Value),
    Final(&'a Value),
}

/// The answer's body as one of the two shapes the contract gives it: `next` or
/// `final`, and nothing else. None is `neither-or-both`. What a provider says
/// beside them would go unread. With `declared` it names further inputs, for
/// example, and no host builds those into the key (issue 225, decision 0103).
/// A check and a run read answers with this.
pub fn shape(body: &Value) -> Option<Shape<'_>> {
    let Value::Object(fields) = body else { return None };
    let [(name, said)] = fields.as_slice() else { return None };
    match name.as_str() {
        "next" => Some(Shape::Next(said)),
        "final" => Some(Shape::Final(said)),
        _ => None,
    }
}

/// The verdict a `final` gives, or why it is refused. `runs` is how many runs exited.
pub fn final_verdict(
    g: &Given,
    runs: usize,
    f: &Value,
    root: &Path,
) -> Result<String, &'static str> {
    let shaped = matches!(f, Value::Object(_))
        && fields::unknown("final", f).is_none()
        && f.opt("attachments")
            .is_none_or(|a| objects_with(Some(a), &["path", "identity"]))
        && f.opt("trusted_base").is_none_or(crate::status::takes_for_granted)
        && f.opt("reach").is_none_or(crate::status::is_reach);
    if !shaped {
        return Err("bad-final");
    }
    let attachments: &[Value] = f.opt("attachments").map_or(&[], Value::array);
    let path_of = |a: &Value| a.text("path").unwrap_or_default().to_owned();
    if !attachments
        .iter()
        .all(|a| passes(&path_of(a)) && attachment(root, &path_of(a)).is_some())
    {
        return Err("bad-path");
    }
    let rehashed = |a: &Value| {
        attachment(root, &path_of(a)).map(|bytes| format!("sha256:{}", canonical::sha256(&bytes)))
    };
    if attachments
        .iter()
        .any(|a| rehashed(a).as_deref() != a.text("identity"))
    {
        return Err("identity-mismatch");
    }
    let verdict = f.text("verdict").unwrap_or_default();
    if !VERDICTS.contains(&verdict) {
        return Err("bad-verdict");
    }
    if verdict == "passed" || verdict == "failed" {
        if runs == 0 {
            return Err("verdict-without-run");
        }
        let rank = |r: Option<&str>| RANKS.iter().position(|x| Some(*x) == r);
        let (class, ceiling) = match &g.ceiling {
            Some((class, rank_name)) => (class.as_str(), rank(Some(rank_name))),
            None => ("", None),
        };
        let strength = f.opt("strength");
        let stated = strength.and_then(|s| rank(s.text("rank")));
        if stated.is_none() || ceiling.is_none() || stated > ceiling {
            return Err("strength-above-ceiling");
        }
        if strength.and_then(|s| s.text("class")) != Some(class) {
            return Err("strength-class-mismatch");
        }
        // A tool that stopped before it was done has shown nothing about the rest (decision 0080).
        let finished = f.opt("reach").is_none_or(|r| matches!(r.opt("finished"), Some(Value::Bool(true))));
        if verdict == "passed" && !finished {
            return Err("unfinished-pass");
        }
    }
    Ok(verdict.to_owned())
}

/// What the manifest declares: its tools, and the strength of each capability
/// that can check. None when it does not have the shape the contract gives it, or
/// holds a field that nobody knows.
pub fn manifest(m: &Value) -> Option<(Vec<String>, Strengths)> {
    let manifest = m.opt("manifest")?;
    if fields::unknown("manifest", manifest).is_some() {
        return None;
    }
    if !objects_with(manifest.opt("capabilities"), &["capability"]) {
        return None;
    }
    let names = field_of(manifest.opt("capabilities"), "capability");
    if (1..names.len()).any(|i| names[..i].contains(&names[i])) {
        return None;
    }
    let mut strengths = Strengths::new();
    for capability in checking() {
        let offered = manifest.get("capabilities").array().iter().find(|c| c.text("capability") == Some(capability));
        let Some(strength) = offered.and_then(|c| c.opt("strength")) else { continue };
        let rank = strength.text("rank").filter(|r| RANKS.contains(r))?;
        strengths.insert(capability, (strength.text("class")?.to_owned(), rank.to_owned()));
    }
    let tool_name = |n: &str| {
        !n.is_empty()
            && n.chars()
                .all(|c| c.is_ascii_alphanumeric() || "._-".contains(c))
    };
    if !objects_with(manifest.opt("tools"), &["name"])
        || !field_of(manifest.opt("tools"), "name")
            .into_iter()
            .all(tool_name)
    {
        return None;
    }
    let constraint = |t: &Value| t.opt("constraint").is_none_or(|c| matches!(c, Value::String(_)));
    if !manifest.get("tools").array().iter().all(constraint) {
        return None;
    }
    let place = |t: &Value| t.opt("in_project").is_none_or(|p| matches!(p, Value::String(text) if !text.is_empty()));
    if !manifest.get("tools").array().iter().all(place) {
        return None;
    }
    if !manifest.opt("trusted_base").is_some_and(crate::status::takes_for_granted) {
        return None;
    }
    let declared = field_of(manifest.opt("tools"), "name");
    Some((declared.into_iter().map(str::to_owned).collect(), strengths))
}

/// Give one run to the executor command and read its report, strictly. None when
/// the executor fails, prints no object that can be read, or is not done by `wait`;
/// `Teardown` when its processes could not be confirmed gone, whatever it printed.
/// An executor that could not be confined to a tree of its own is not run at
/// all: that is `Err`, and ends the command.
fn execute(
    executor: &[String],
    root: &Path,
    asked: &Value,
    wait: Duration,
) -> Result<Result<Option<Value>, Teardown>, String> {
    let tree = Tree::spawn(
        Command::new(&executor[0])
            .args(&executor[1..])
            .current_dir(root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null()),
    );
    match tree {
        Ok(tree) => Ok(report_of(tree, asked, wait)),
        Err(e) if proc::unconfined(&e) => Err(e.to_string()),
        Err(_) => Ok(Ok(None)),
    }
}

/// The report of an executor started as `tree`, or None. An executor whose
/// first line feed does not come within `REPORT_CAP` bytes is read no further
/// and ended at once: it gave no report. On every way out the executor is
/// ended with everything it started, and one not confirmed gone is
/// `Teardown`, whatever it printed.
fn report_of(mut tree: Tree, asked: &Value, wait: Duration) -> Result<Option<Value>, Teardown> {
    // No output to read is no report; the executor is still ended below.
    let stdout: Box<dyn Read + Send> = match tree.child.stdout.take() {
        Some(stdout) => Box::new(stdout),
        None => Box::new(std::io::empty()),
    };
    let (tx, rx) = std::sync::mpsc::channel();
    let too_long = Arc::new(AtomicBool::new(false));
    let seen = too_long.clone();
    std::thread::spawn(move || {
        let read = first_line(stdout);
        seen.store(read == FirstLine::TooLong, Ordering::SeqCst);
        let _ = tx.send(read);
    });
    if let Some(mut stdin) = tree.child.stdin.take() {
        let text = json::encode(asked);
        std::thread::spawn(move || {
            let _ = stdin.write_all(text.as_bytes());
        });
    }
    let until = Instant::now() + wait;
    // How the executor exited; None when it gave no report before it was ended.
    let status = loop {
        if too_long.load(Ordering::SeqCst) {
            tree.end();
            break None;
        }
        if let Ok(Some(status)) = tree.child.try_wait() {
            break Some(status);
        }
        if Instant::now() >= until {
            break None; // stopped waiting: the run timed out
        }
        std::thread::sleep(Duration::from_millis(5));
    };
    tree.end();
    let ended = tree.ending();
    let out = rx.recv_timeout(Duration::from_secs(2)).ok();
    // An executor not confirmed gone gave no report, whatever it printed.
    ended?;
    Ok(status.and_then(|status| first_report(&status, out)))
}

/// What an executor that exited with `status` and printed `out` reported.
fn first_report(status: &std::process::ExitStatus, out: Option<FirstLine>) -> Option<Value> {
    let out = out?;
    if !status.success() {
        return None;
    }
    let FirstLine::Line(out) = out else {
        return None;
    };
    match wire::strict(std::str::from_utf8(report_line(&out)?).ok()?) {
        Ok(v @ Value::Object(_)) => Some(v),
        _ => None,
    }
}

/// What an executor's output gives as its report.
#[derive(Debug, PartialEq)]
pub enum FirstLine {
    /// Its first line, through the line feed that ends it.
    Line(Vec<u8>),
    /// The output ended, or could not be read, before any line feed.
    Unended,
    /// No line feed within `REPORT_CAP` bytes: nothing more was read.
    TooLong,
}

/// The first line of an executor's output, read up to `REPORT_CAP` bytes and
/// never further while no line feed has come. What follows the first line is
/// read to the end and dropped, never kept, so an executor that writes more is
/// not stopped from exiting. A host check and a project run's batches both read
/// with this.
pub fn first_line(mut out: impl Read) -> FirstLine {
    let mut line = Vec::new();
    let mut found = false;
    let mut buf = [0u8; 8192];
    loop {
        match out.read(&mut buf) {
            Ok(0) => break,
            Ok(n) if !found => {
                let end = buf[..n].iter().position(|b| *b == b'\n').map(|p| p + 1);
                // The bytes up to and including the line feed, or all of them.
                let take = end.unwrap_or(n);
                let kept = line.len() + take;
                if kept > REPORT_CAP || (end.is_none() && kept == REPORT_CAP) {
                    return FirstLine::TooLong;
                }
                line.extend_from_slice(&buf[..take]);
                found = end.is_some();
            }
            Ok(_) => {}
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => {}
            Err(_) => return FirstLine::Unended,
        }
    }
    if found {
        FirstLine::Line(line)
    } else {
        FirstLine::Unended
    }
}

/// The report an executor printed: its first line, ended by a line feed alone.
/// No line feed, a carriage return before it, or an empty first line is no report.
pub fn report_line(out: &[u8]) -> Option<&[u8]> {
    let end = out.iter().position(|b| *b == b'\n')?;
    let line = &out[..end];
    (!line.is_empty() && !line.ends_with(b"\r")).then_some(line)
}

/// How long the host waits for an executor: the run's `wall_ms` and a minute
/// more, whatever the host's own deadline, at most 24 hours; 24 hours when the
/// run states no `wall_ms`.
pub fn executor_wait(run: &Value) -> Duration {
    let ms = match run.opt("limits").and_then(|l| l.opt("wall_ms")) {
        Some(Value::Number(n)) => (*n).max(0) as u64 + EXECUTOR_GRACE_MS,
        _ => MAX_WALL_MS,
    };
    Duration::from_millis(ms.min(MAX_WALL_MS))
}

enum Outcome {
    /// The verdict. Beside a passed or a failed one stands how far the check looked, as its
    /// provider says (decision 0080).
    Verdict(String, Option<Value>),
    /// The verdict `error` with the reason `teardown`: a process the check
    /// started could not be confirmed gone (proc.rs), whatever it had reached.
    Teardown,
    Refused(&'static str),
    /// The command cannot go on: a process could not be confined.
    Fatal(String),
}

struct Asked {
    root: String,
    provider: Vec<String>,
    executor: Vec<String>,
    output_reader: Option<Vec<String>>,
    obligation: Value,
    /// Under which the check is asked for.
    capability: &'static str,
    inputs: Value,
    tools: Value,
    deadline_ms: u64,
}

/// The host's own input, if it has the shape the contract gives it.
fn read_input(v: &Value) -> Option<(Asked, Given)> {
    let command = |k: &str| {
        let list = v.opt(k);
        (all_strings(list) && !strings(list).is_empty()).then(|| {
            strings(list)
                .into_iter()
                .map(str::to_owned)
                .collect::<Vec<_>>()
        })
    };
    let pairs = |k: &str, a: &str, b: &str| {
        objects_with(v.opt(k), &[a, b]).then(|| {
            v.get(k)
                .array()
                .iter()
                .map(|e| (e.get(a).str().to_owned(), e.get(b).str().to_owned()))
                .collect::<Vec<_>>()
        })
    };
    let obligation = v.opt("obligation").filter(|o| is_object(Some(o)))?;
    if !all_strings(obligation.opt("specified_by")) || !all_strings(obligation.opt("targets")) {
        return None;
    }
    // Decision 0100. Nothing is filled in here, so the obligation holds each list that a provider may leave out.
    let capability = checked_under(obligation)?;
    if !mapping_fits_the_kind(obligation) || fault_of_lists(obligation, &lists_of(obligation)).is_some() {
        return None;
    }
    let deadline_ms = match v.opt("deadline_ms") {
        Some(Value::Number(n)) if *n > 0 => *n as u64,
        _ => return None,
    };
    let asked = Asked {
        root: v.text("root")?.to_owned(),
        provider: command("provider")?,
        executor: command("executor")?,
        output_reader: if v.opt("output_reader").is_some() {
            Some(command("output_reader").filter(|c| !c.iter().any(|a| a.contains('\0')))?)
        } else {
            None
        },
        obligation: obligation.clone(),
        capability,
        inputs: v.get("inputs").clone(),
        tools: v.opt("tools")?.clone(),
        deadline_ms,
    };
    let given = Given {
        obligation: obligation.clone(),
        inputs: pairs("inputs", "path", "identity")?,
        tools: pairs("tools", "name", "digest")?,
        // Rule 3 has every run name this platform, and rule 2 refuses a field that
        // nobody knows.
        platform: v
            .opt("platform")
            .filter(|p| is_object(Some(p)) && fields::unknown("next.platform", p).is_none())?
            .clone(),
        declared: vec![],
        ceiling: None,
    };
    Some((asked, given))
}

fn request(id: usize, asked: &Asked, body: Value) -> Value {
    json::object(vec![
        ("type", json::string("request")),
        ("id", json::string(&id.to_string())),
        ("deadline_ms", Value::Number(asked.deadline_ms as i64)),
        ("capability", json::string(asked.capability)),
        ("body", body),
    ])
}

fn drive(
    peer: &mut Peer,
    asked: &Asked,
    g: &mut Given,
    runs: &mut usize,
    mut reader: Option<&mut DirectoryReader>,
) -> Result<Outcome, &'static str> {
    let wait = Duration::from_millis(asked.deadline_ms);
    peer.send(&hello(MAX_LINE, asked.deadline_ms), Instant::now() + wait)?;
    let m = peer.read(Instant::now() + wait)?;
    if !crate::session::manifest_ok(&m) {
        return Err("bad-manifest");
    }
    let (declared, strengths) = manifest(&m).ok_or("bad-manifest")?;
    g.declared = declared;
    g.ceiling = strengths.get(asked.capability).cloned();
    let start = json::object(vec![
        ("op", json::string("start")),
        ("obligation", g.obligation.clone()),
        ("inputs", asked.inputs.clone()),
        ("tools", asked.tools.clone()),
        ("platform", g.platform.clone()),
    ]);
    let mut id = 1;
    peer.send(
        &request(id, asked, start),
        Instant::now() + wait,
    )?;
    loop {
        let answer = peer.read(Instant::now() + wait)?;
        if let Some(fault) = answer_fault(&answer, &id.to_string(), asked.capability) {
            return Err(fault);
        }
        let body = answer.opt("body");
        if !is_object(body) {
            return Err("unexpected");
        }
        let run = match body.and_then(shape) {
            Some(Shape::Next(run)) => run,
            Some(Shape::Final(f)) => {
                let verdict = final_verdict(g, *runs, f, Path::new(&asked.root))?;
                let reach = matches!(verdict.as_str(), "passed" | "failed")
                    .then(|| f.opt("reach").cloned().unwrap_or_else(|| json::string("not-stated")));
                return Ok(Outcome::Verdict(verdict, reach));
            }
            None => return Err("neither-or-both"),
        };
        if let Some(fault) = run_fault(g, *runs, run) {
            return Err(fault);
        }
        *runs += 1;
        let given = json::object(vec![
            ("number", Value::Number(*runs as i64)),
            (
                "run_key",
                json::string(&run_key(&asked.obligation, &asked.inputs, *runs, run)),
            ),
            ("run", run.clone()),
        ]);
        let report = execute(
            &asked.executor,
            Path::new(&asked.root),
            &given,
            executor_wait(run),
        );
        let report = match report {
            Ok(Ok(report)) => report,
            // An executor not confirmed gone ends the check at once, the
            // provider not asked to interpret what it reported.
            Ok(Err(_)) => return Ok(Outcome::Teardown),
            Err(why) => return Ok(Outcome::Fatal(why)),
        };
        if let Some((verdict, _)) = report_fault(Path::new(&asked.root), run, report.as_ref(), reader.as_deref_mut()) {
            return Ok(Outcome::Verdict(verdict.to_owned(), None));
        }
        id += 1;
        let result = json::object(vec![
            ("op", json::string("run.result")),
            ("check", json::string("1")),
            ("run", Value::Number(*runs as i64)),
            ("report", report.unwrap_or(Value::Null)),
        ]);
        peer.send(
            &request(id, asked, result),
            Instant::now() + wait,
        )?;
    }
}

pub fn check(v: &Value) -> Result<Value, String> {
    let mut runs = 0;
    let outcome = match read_input(v) {
        None => Outcome::Refused("bad-input"),
        Some((asked, mut g)) => {
            if g.named()
                .iter()
                .any(|n| !g.inputs.iter().any(|(p, _)| p == n))
            {
                Outcome::Refused("unknown-file")
            } else {
                host(&asked, &mut g, &mut runs)
            }
        }
    };
    answer_of(outcome, runs)
}

/// The command's answer for how the check ended.
fn answer_of(outcome: Outcome, runs: usize) -> Result<Value, String> {
    let runs = ("runs", Value::Number(runs as i64));
    Ok(match outcome {
        Outcome::Verdict(v, reach) => {
            let mut fields = vec![("outcome", json::string("verdict")), ("verdict", json::string(&v)), runs];
            fields.extend(reach.map(|reach| ("reach", reach)));
            json::object(fields)
        }
        Outcome::Teardown => json::object(vec![
            ("outcome", json::string("verdict")),
            ("verdict", json::string("error")),
            ("reason", json::string("teardown")),
            runs,
        ]),
        Outcome::Refused(r) => json::object(vec![
            ("outcome", json::string("refused")),
            ("reason", json::string(r)),
            runs,
        ]),
        Outcome::Fatal(why) => return Err(why),
    })
}

/// Start the provider, take the check through it, and end every process it started.
fn host(asked: &Asked, g: &mut Given, runs: &mut usize) -> Outcome {
    let reader = match asked
        .output_reader
        .as_deref()
        .map(|c| DirectoryReader::start(c, Path::new(&asked.root)))
        .transpose()
    {
        Ok(r) => r,
        Err(reason) => return Outcome::Refused(reason),
    };
    let tree = Tree::spawn(
        Command::new(&asked.provider[0])
            .args(&asked.provider[1..])
            .current_dir(&asked.root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped()),
    );
    let mut tree = match tree {
        Ok(t) => t,
        Err(e) if proc::unconfined(&e) => return Outcome::Fatal(e.to_string()),
        Err(_) => return Outcome::Refused("closed"),
    };
    let log = Log::drain(tree.child.stderr.take().expect("piped"), 65536);
    hosted(Peer::new(tree, MAX_LINE, true), log, reader, asked, g, runs)
}

/// The check on `peer`, then the provider and the output reader ended with
/// everything they started. A verdict reached stands only if both are
/// confirmed gone (proc.rs), and is `teardown` otherwise; a refusal reached
/// stands whatever the teardown.
fn hosted(
    mut peer: Peer,
    log: Log,
    mut reader: Option<DirectoryReader>,
    asked: &Asked,
    g: &mut Given,
    runs: &mut usize,
) -> Outcome {
    let outcome = drive(&mut peer, asked, g, runs, reader.as_mut()).unwrap_or_else(Outcome::Refused);
    let _ = peer.shutdown(Instant::now() + Duration::from_secs(1));
    peer.end();
    log.settle();
    let provider = peer.ending();
    let reader = reader.as_mut().map_or(Ok(()), DirectoryReader::close);
    match outcome {
        Outcome::Verdict(..) if provider.is_err() || reader.is_err() => Outcome::Teardown,
        outcome => outcome,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn v(s: &str) -> Value {
        json::parse(s.as_bytes()).unwrap()
    }
    const A: &str = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const C: &str = "sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";
    fn given() -> Given {
        Given {
            obligation: v(r#"{"specified_by":["a.txt"],"targets":["a.txt"]}"#),
            inputs: vec![("a.txt".into(), A.into())],
            tools: vec![("checker".into(), C.into())],
            platform: v(r#"{"os":"linux","arch":"aarch64"}"#),
            declared: vec!["checker".into(), "shell".into()],
            ceiling: Some(("test".into(), "bounded".into())),
        }
    }
    fn good() -> Value {
        v(&format!(
            r#"{{"program":{{"tool":"checker","path":"bin/checker"}},"args":["--lib","${{tool:checker}}/lib/rules.jar","a.txt"],
               "inputs":[{{"path":"a.txt","identity":"{A}"}}],"outputs":[],"limits":{{"wall_ms":1,"output_bytes":1}},
               "platform":{{"arch":"aarch64","os":"linux"}},"tools":[{{"name":"checker","digest":"{C}"}}],"cwd":"work"}}"#
        ))
    }
    fn with(field: &str, value: &str) -> Value {
        let mut run = good();
        match run.opt_mut(field) {
            Some(slot) => *slot = v(value),
            None => {
                if let Value::Object(o) = &mut run {
                    o.push((field.into(), v(value)));
                }
            }
        }
        run
    }
    #[test]
    fn a_run_that_keeps_every_rule() {
        assert_eq!(run_fault(&given(), 0, &good()), None);
        assert_eq!(run_fault(&given(), 7, &good()), None);
    }
    #[test]
    fn each_rule_in_order() {
        let g = given();
        let fault = |run: &Value| run_fault(&g, 0, run);
        assert_eq!(run_fault(&g, 8, &good()), Some("too-many-runs"));
        assert_eq!(run_fault(&g, 8, &v("null")), Some("too-many-runs"));
        for (field, value) in [
            ("program", r#"{"tool":"checker"}"#),
            ("program", r#""bin/x""#),
            ("args", r#""a.txt""#),
            ("args", "null"),
            ("inputs", r#"{"path":"a.txt"}"#),
            ("inputs", r#"[{"path":"a.txt"}]"#),
            ("outputs", r#"[{"optional":true}]"#),
            ("outputs", r#"{"path":"x"}"#),
            ("tools", r#"[{"name":"checker"}]"#),
            ("platform", r#""linux""#),
            ("cwd", "1"),
            ("limits", r#"{"wall_ms":"1"}"#),
            ("limits", "[]"),
        ] {
            assert_eq!(
                fault(&with(field, value)),
                Some("bad-description"),
                "{field}"
            );
        }
        let mut no_tools = good();
        if let Value::Object(o) = &mut no_tools {
            o.retain(|(k, _)| k != "tools");
        }
        assert_eq!(fault(&no_tools), Some("bad-description"));
        assert_eq!(fault(&v("null")), Some("bad-description"));
        assert_eq!(fault(&with("env", "null")), Some("env-not-allowed"));
        assert_eq!(
            fault(&with("platform", r#"{"os":"windows","arch":"x86_64"}"#)),
            Some("platform-mismatch")
        );
        assert_eq!(
            fault(&with("program", r#"{"tool":"other","path":"bin/x"}"#)),
            Some("undeclared-tool")
        );
        assert_eq!(
            fault(&with("args", r#"["${tool:other}"]"#)),
            Some("undeclared-tool")
        );
        assert_eq!(
            fault(&with("program", r#"{"tool":"shell","path":"bin/sh"}"#)),
            Some("tool-not-in-key")
        );
        // The program's tool is not in the run's own tools: that comes first.
        assert_eq!(
            fault(&with(
                "tools",
                &format!(r#"[{{"name":"shell","digest":"{C}"}}]"#)
            )),
            Some("tool-not-in-run")
        );
        assert_eq!(fault(&with("tools", "[]")), Some("tool-not-in-run"));
        assert_eq!(
            fault(&with(
                "tools",
                &format!(
                    r#"[{{"name":"checker","digest":"{C}"}},{{"name":"shell","digest":"{C}"}}]"#
                )
            )),
            Some("tool-not-in-key")
        );
        // Rule by rule over every entry: a wrong digest in one entry and an unknown
        // tool in another give the earlier rule's reason.
        assert_eq!(
            fault(&with(
                "tools",
                &format!(
                    r#"[{{"name":"checker","digest":"{A}"}},{{"name":"shell","digest":"{C}"}}]"#
                )
            )),
            Some("tool-not-in-key")
        );
        assert_eq!(
            fault(&with(
                "tools",
                &format!(r#"[{{"name":"checker","digest":"{A}"}}]"#)
            )),
            Some("tool-digest-mismatch")
        );
        assert_eq!(
            fault(&with("program", r#"{"tool":"checker","path":"../sh"}"#)),
            Some("bad-path")
        );
        assert_eq!(fault(&with("cwd", r#""..""#)), Some("bad-path"));
        assert_eq!(
            fault(&with("outputs", r#"[{"path":"/tmp/x"}]"#)),
            Some("bad-path")
        );
        assert_eq!(
            fault(&with("args", r#"["${tool:checker}/../x"]"#)),
            Some("bad-path")
        );
        for arg in [
            "-I..",
            "-c=/etc",
            "@f",
            "~/x",
            "%x",
            "file:///x",
            "\\x",
            "-c=\u{ff0f}x",
            "${tool:checker}/x=/y",
        ] {
            let args = json::encode(&Value::Array(vec![json::string(arg)]));
            assert_eq!(fault(&with("args", &args)), Some("bad-path"), "{arg}");
        }
        assert_eq!(fault(&with("env", r#"{"A":"b"}"#)), Some("env-not-allowed"));
        assert_eq!(fault(&with("env", "{}")), Some("env-not-allowed"));
        assert_eq!(fault(&with("env", "[]")), Some("env-not-allowed"));
        assert_eq!(
            fault(&with("outputs", r#"[{"path":"A.TXT"}]"#)),
            Some("output-overwrites-input")
        );
        let mut other = given();
        other.inputs.push(("b.txt".into(), A.into()));
        assert_eq!(
            run_fault(&other, 0, &with("outputs", r#"[{"path":"b.txt"}]"#)),
            Some("output-overwrites-input")
        );
        // NUL is rule 10's, even inside what looks like a tool's file.
        assert_eq!(
            fault(&with("args", r#"["-I${tool:checker}/x\u0000"]"#)),
            Some("bad-arguments")
        );
        assert_eq!(
            fault(&with("outputs", r#"[{"path":"a.txt"}]"#)),
            Some("output-overwrites-input")
        );
        assert_eq!(
            fault(&with(
                "inputs",
                &format!(r#"[{{"path":"b.txt","identity":"{A}"}}]"#)
            )),
            Some("input-not-in-key")
        );
        assert_eq!(
            fault(&with(
                "inputs",
                &format!(r#"[{{"path":"a.txt","identity":"{C}"}}]"#)
            )),
            Some("identity-mismatch")
        );
        assert_eq!(
            fault(&with("args", r#"["a.txt\u0000x"]"#)),
            Some("bad-arguments")
        );
        assert_eq!(fault(&with("args", "[1]")), Some("bad-arguments"));
        assert_eq!(fault(&with("args", "[]")), None);
        let mut nothing = with("inputs", "[]");
        *nothing.opt_mut("args").unwrap() = v("[]");
        assert_eq!(fault(&nothing), Some("missing-input"));
        // Two rules broken: the first in order is the reason.
        let mut both = with("platform", r#"{"os":"windows","arch":"x86_64"}"#);
        *both.opt_mut("program").unwrap() = v(r#"{"tool":"other","path":"bin/x"}"#);
        assert_eq!(fault(&both), Some("platform-mismatch"));
    }
    #[test]
    fn tool_references() {
        assert_eq!(
            tool_refs("${tool:a}/x:${tool:b}/y"),
            [("a", "/x:${tool:b}/y"), ("b", "/y")]
        );
        assert_eq!(tool_refs("${tool:a"), []);
        assert!(whole_tool_file("${tool:a}/lib/x.jar"));
        assert!(!whole_tool_file("${tool:a}"));
        assert!(!whole_tool_file("-x${tool:a}/y"));
        assert!(tool_file_passes("lib/x-1_2.jar"));
        assert!(!tool_file_passes("y=/z"));
        assert!(!tool_file_passes("lib/x\u{e9}.jar"));
        assert!(!tool_file_passes("../x"));
    }
    #[test]
    fn the_executor_report_and_wait() {
        assert_eq!(report_line(b"{}\n"), Some(&b"{}"[..]));
        assert_eq!(report_line(b"{}\nmore\n"), Some(&b"{}"[..]));
        assert_eq!(report_line(b"{}"), None);
        assert_eq!(report_line(b"{}\r\n"), None);
        assert_eq!(report_line(b"\n{}\n"), None);
        assert_eq!(report_line(b""), None);
        let wait = |limits: &str| executor_wait(&v(&format!(r#"{{"limits":{limits}}}"#)));
        assert_eq!(wait(r#"{"wall_ms":1000}"#), Duration::from_millis(61_000));
        assert_eq!(wait(r#"{"wall_ms":0}"#), Duration::from_millis(60_000));
        assert_eq!(
            wait(r#"{"output_bytes":1}"#),
            Duration::from_millis(MAX_WALL_MS)
        );
        assert_eq!(
            wait(r#"{"wall_ms":9007199254740991}"#),
            Duration::from_millis(MAX_WALL_MS)
        );
        assert_eq!(executor_wait(&v("{}")), Duration::from_millis(MAX_WALL_MS));
    }
    #[test]
    fn the_run_key_has_the_number() {
        let (o, i, d) = (v("{}"), v("[]"), v(r#"{"x":1}"#));
        assert_ne!(run_key(&o, &i, 1, &d), run_key(&o, &i, 2, &d));
        assert_ne!(run_key(&o, &i, 1, &d), run_key(&o, &i, 1, &v("{}")));
        let check = canonical::identity(&v(r#"{"inputs":[],"obligation":{}}"#));
        let want = canonical::identity(&json::object(vec![
            ("check", json::string(&check)),
            ("run", Value::Number(3)),
            ("description", json::string(&canonical::identity(&d))),
        ]));
        assert_eq!(run_key(&o, &i, 3, &d), want);
    }
    #[test]
    fn reports() {
        let run = good();
        let report = |end: &str, platform: &str, tools: &str| {
            v(&format!(
                r#"{{"end":"{end}","platform":{platform},"tools_ran":{tools}}}"#
            ))
        };
        let p = r#"{"os":"linux","arch":"aarch64"}"#;
        let t = format!(r#"[{{"name":"checker","digest":"{C}"}}]"#);
        assert_eq!(
            report_fault(Path::new("."), &run, Some(&report("exited", p, &t)), None),
            None
        );
        let mismatch = Some(("error", "run-report-mismatch"));
        assert_eq!(report_fault(Path::new("."), &run, None, None), mismatch);
        assert_eq!(report_fault(Path::new("."), &run, Some(&json::string("exited")), None), mismatch);
        let fault = |end: &str| report_fault(Path::new("."), &run, Some(&report(end, p, &t)), None);
        assert_eq!(fault("unavailable"), Some(("unavailable", "executor-unavailable")));
        // The ends of a run cut short are the host's reason, in the protocol's words.
        for end in ["timed-out", "cancelled", "limit-exceeded"] {
            assert_eq!(fault(end), Some(("error", end)));
        }
        assert_eq!(fault("crashed"), mismatch);
        let other = r#"{"os":"macos","arch":"x86_64"}"#;
        assert_eq!(
            report_fault(Path::new("."), &run, Some(&report("exited", other, &t)), None),
            mismatch
        );
        assert_eq!(
            report_fault(Path::new("."), &run, Some(&report("exited", p, "[]")), None),
            mismatch
        );
        let digest = format!(r#"[{{"name":"checker","digest":"{A}"}}]"#);
        assert_eq!(
            report_fault(Path::new("."), &run, Some(&report("exited", p, &digest)), None),
            mismatch
        );
    }
    #[test]
    fn finals() {
        let g = given();
        let root = std::env::temp_dir();
        let f = |s: &str, runs: usize| final_verdict(&g, runs, &v(s), &root);
        let s = r#""strength":{"class":"test","rank":"bounded"}"#;
        assert_eq!(
            f(&format!(r#"{{"verdict":"passed",{s}}}"#), 1).as_deref(),
            Ok("passed")
        );
        assert_eq!(
            f(&format!(r#"{{"verdict":"failed",{s}}}"#), 1).as_deref(),
            Ok("failed")
        );
        assert_eq!(
            f(r#"{"verdict":"unsupported"}"#, 0).as_deref(),
            Ok("unsupported")
        );
        assert_eq!(f(r#"{"verdict":"error"}"#, 1).as_deref(), Ok("error"));
        assert_eq!(
            f(&format!(r#"{{"verdict":"passed",{s}}}"#), 0),
            Err("verdict-without-run")
        );
        assert_eq!(f(r#"{"verdict":"maybe"}"#, 1), Err("bad-verdict"));
        assert_eq!(
            f(r#"{"verdict":"passed"}"#, 1),
            Err("strength-above-ceiling")
        );
        let exhaustive = r#"{"verdict":"passed","strength":{"class":"test","rank":"exhaustive"}}"#;
        assert_eq!(f(exhaustive, 1), Err("strength-above-ceiling"));
        let sampled = r#"{"verdict":"passed","strength":{"class":"test","rank":"sampled"}}"#;
        assert_eq!(f(sampled, 1).as_deref(), Ok("passed"));
        let proof = r#"{"verdict":"passed","strength":{"class":"proof","rank":"bounded"}}"#;
        assert_eq!(f(proof, 1), Err("strength-class-mismatch"));
        let outside = format!(
            r#"{{"verdict":"passed",{s},"attachments":[{{"path":"../x","identity":"{A}"}}]}}"#
        );
        assert_eq!(f(&outside, 1), Err("bad-path"));
        assert_eq!(
            f(
                r#"{"verdict":"maybe","attachments":[{"path":"/x","identity":"x"}]}"#,
                1
            ),
            Err("bad-path")
        );
        assert_eq!(f(r#""passed""#, 1), Err("bad-final"));
        assert_eq!(
            f(r#"{"verdict":"maybe","attachments":{}}"#, 1),
            Err("bad-final")
        );
        assert_eq!(
            f(r#"{"verdict":"maybe","attachments":[{"path":"x"}]}"#, 1),
            Err("bad-final")
        );
        assert_eq!(
            f(r#"{"verdict":"maybe","attachments":["x"]}"#, 1),
            Err("bad-final")
        );
        let no_class = r#"{"verdict":"passed","strength":{"rank":"bounded"}}"#;
        assert_eq!(f(no_class, 1), Err("strength-class-mismatch"));
        // Decision 0080: a pass from a search that was not finished is refused, as the last rule; the shape comes first.
        let reach = |verdict: &str, reach: &str| f(&format!(r#"{{"verdict":"{verdict}",{s},"reach":{reach}}}"#), 1);
        assert_eq!(reach("passed", r#"{"finished":true,"stated":{"states":12}}"#).as_deref(), Ok("passed"));
        assert_eq!(reach("passed", r#"{"finished":false,"stated":{}}"#), Err("unfinished-pass"));
        assert_eq!(reach("failed", r#"{"finished":false,"stated":{}}"#).as_deref(), Ok("failed"));
        assert_eq!(reach("error", r#"{"finished":false,"stated":{}}"#).as_deref(), Ok("error"));
        assert_eq!(reach("maybe", r#"{"finished":true}"#), Err("bad-final"));
        let unfinished = r#"{"verdict":"passed","strength":{"class":"proof","rank":"bounded"},"reach":{"finished":false,"stated":{}}}"#;
        assert_eq!(f(unfinished, 1), Err("strength-class-mismatch"));
        let name = format!("dodona-kernel-test-{}.txt", std::process::id());
        std::fs::write(root.join(&name), b"kept\n").unwrap();
        let id = format!("sha256:{}", canonical::sha256(b"kept\n"));
        let att = |id: &str| {
            format!(
                r#"{{"verdict":"passed",{s},"attachments":[{{"path":"{name}","identity":"{id}"}}]}}"#
            )
        };
        assert_eq!(f(&att(&id), 1).as_deref(), Ok("passed"));
        assert_eq!(f(&att(A), 1), Err("identity-mismatch"));
        std::fs::remove_file(root.join(&name)).unwrap();
        // A file that is not there is not a regular file.
        assert_eq!(f(&att(&id), 1), Err("bad-path"));
        let dir = format!("dodona-kernel-test-dir-{}", std::process::id());
        std::fs::create_dir(root.join(&dir)).unwrap();
        let in_dir =
            format!(r#"{{"verdict":"error","attachments":[{{"path":"{dir}","identity":"{A}"}}]}}"#);
        assert_eq!(f(&in_dir, 1), Err("bad-path"));
        std::fs::remove_dir(root.join(&dir)).unwrap();
        let none = Given {
            ceiling: None,
            ..given()
        };
        let passed = v(&format!(r#"{{"verdict":"passed",{s}}}"#));
        assert_eq!(
            final_verdict(&none, 1, &passed, &root),
            Err("strength-above-ceiling")
        );
    }
    #[test]
    fn manifests() {
        let m = v(
            r#"{"manifest":{"capabilities":[{"capability":"obligation.check",
                     "strength":{"class":"test","rank":"bounded"}}],"tools":[{"name":"checker"}],"trusted_base":["t"]}}"#,
        );
        let (declared, strengths) = manifest(&m).unwrap();
        assert_eq!(declared, ["checker"]);
        assert_eq!(strengths, Strengths::from([("obligation.check", ("test".into(), "bounded".into()))]));
        // Each capability that can check has a strength of its own, and no other one is read (decision 0100).
        let three = r#"{"manifest":{"capabilities":[{"capability":"conformance.check","strength":{"class":"replay","rank":"sampled"}},
                         {"capability":"intent.index","strength":7},{"capability":"obligation.check"}],"tools":[],"trusted_base":[]}}"#;
        assert_eq!(manifest(&v(three)).unwrap().1, Strengths::from([("conformance.check", ("replay".into(), "sampled".into()))]));
        assert!(manifest(&v(r#"{"manifest":{}}"#)).is_none());
        assert!(manifest(&v(r#"{"manifest":{"capabilities":{}}}"#)).is_none());
        let bad_with = |caps: &str, tools: &str, more: &str| {
            let text = format!(r#"{{"manifest":{{"capabilities":{caps},"tools":{tools}{more}}}}}"#);
            manifest(&v(&text)).is_none()
        };
        let bad = |caps: &str, tools: &str| bad_with(caps, tools, r#","trusted_base":[]"#);
        let check = r#"{"capability":"obligation.check"}"#;
        assert!(!bad(&format!("[{check}]"), r#"[{"name":"a.b_c-1"}]"#));
        assert!(bad(&format!("[{check},{check}]"), "[]"));
        assert!(bad(&format!(r#"[{check},"obligation.check"]"#), "[]"));
        assert!(bad(r#"[{"capability":1}]"#, "[]"));
        let strength = |s: &str| format!(r#"[{{"capability":"obligation.check","strength":{s}}}]"#);
        assert!(bad(&strength(r#"{"class":"test","rank":"certain"}"#), "[]"));
        assert!(bad(&strength(r#"{"rank":"bounded"}"#), "[]"));
        assert!(bad(&strength(r#""bounded""#), "[]"));
        for unread in [r#"{"class":"replay","rank":"certain"}"#, r#"{"rank":"bounded"}"#, "null"] {
            assert!(bad(&strength(unread).replace("obligation.check", "conformance.check"), "[]"), "{unread}");
        }
        assert!(bad(&format!("[{check}]"), r#"["checker"]"#));
        assert!(bad(&format!("[{check}]"), r#"[{"name":"a/b"}]"#));
        assert!(bad(&format!("[{check}]"), r#"[{"name":""}]"#));
        assert!(bad(&format!("[{check}]"), "{}"));
        assert!(bad(&format!("[{check}]"), "null"));
        // Decision 0093 rule 2: a list of texts, none of them empty, and never left out.
        assert!(bad_with(&format!("[{check}]"), "[]", ""));
        for granted in ["null", r#""t""#, r#"["t",1]"#, r#"[""]"#] {
            assert!(bad_with(&format!("[{check}]"), "[]", &format!(r#","trusted_base":{granted}"#)));
        }
    }
    #[test]
    fn input_of_the_wrong_shape_is_not_handled() {
        let reason = |s: &str| check(&v(s)).unwrap().text("reason").map(str::to_owned);
        assert_eq!(reason("{}").as_deref(), Some("bad-input"));
        assert_eq!(reason("[]").as_deref(), Some("bad-input"));
        let ok = r#"{"root":".","provider":["p"],"executor":["e"],"obligation":{"kind":"check","specified_by":["a"],"targets":["b"]},
                    "inputs":[{"path":"a","identity":"x"}],"tools":[],"platform":{},"deadline_ms":1}"#;
        // A file the obligation names is not among the inputs: refused before anything starts.
        assert_eq!(check(&v(ok)).unwrap().text("reason"), Some("unknown-file"));
        for (from, to) in [
            (r#""deadline_ms":1"#, r#""deadline_ms":0"#),
            (r#""deadline_ms":1"#, r#""deadline_ms":"1""#),
            (r#"["p"]"#, "[]"),
            (r#"["p"]"#, "[1]"),
            (r#""root":".""#, r#""root":1"#),
            (r#""targets":["b"]"#, r#""targets":"b""#),
            (r#""specified_by":["a"],"#, ""),
            (r#""kind":"check","#, ""),
            (r#""kind":"check""#, r#""kind":"build""#),
            (r#""identity":"x""#, r#""identity":1"#),
            (r#""tools":[]"#, r#""tools":[{"name":"t"}]"#),
            (r#""tools":[]"#, r#""tools":{}"#),
            (r#""platform":{}"#, r#""platform":"linux""#),
        ] {
            assert_eq!(
                reason(&ok.replace(from, to)).as_deref(),
                Some("bad-input"),
                "{to}"
            );
        }
    }

    #[test]
    fn an_obligation_names_its_files_in_lists_that_fit_its_kind() {
        // Decision 0100, rules 2 to 4.
        let asked = |obligation: &Value| {
            let input = r#"{"root":".","provider":["p"],"executor":["e"],"inputs":[],"tools":[],"platform":{},"deadline_ms":1}"#;
            let Value::Object(mut fields) = v(input) else { unreachable!() };
            fields.push(("obligation".into(), obligation.clone()));
            read_input(&Value::Object(fields)).is_some()
        };
        let changed = |good: &str, role: &str, files: &str| {
            let mut o = v(good);
            *o.opt_mut(role).unwrap() = v(files);
            o
        };
        let check = r#"{"kind":"check","specified_by":["a","b"],"targets":["b","c"]}"#; // an ordinary check may name one file on both sides
        let compared = r#"{"kind":"conformance","specified_by":["a"],"mapping":["b"],"targets":["c","d"]}"#;
        let empty = r#"{"kind":"specification","specified_by":[],"targets":[]}"#;
        for right in [check, compared, empty] {
            assert!(asked(&v(right)), "{right}");
        }
        assert_eq!(Given { obligation: v(compared), ..given() }.named(), ["a", "b", "c", "d"]);
        for unfit in [
            r#"{"kind":"check","specified_by":["a"],"mapping":["a"],"targets":["a"]}"#,
            r#"{"kind":"check","specified_by":["a"],"mapping":null,"targets":["a"]}"#,
            r#"{"kind":"conformance","specified_by":["a"],"targets":["c"]}"#,
            r#"{"kind":"conformance","specified_by":["a"],"mapping":[],"targets":["c"]}"#,
            r#"{"kind":"conformance","specified_by":["a"],"mapping":"b","targets":["c"]}"#,
            r#"{"kind":"conformance","specified_by":["a"],"mapping":["b",1],"targets":["c"]}"#,
        ] {
            assert!(!mapping_fits_the_kind(&v(unfit)) && !asked(&v(unfit)), "{unfit}");
        }
        let twice = |role, first| format!("`{role}` is not sorted, or holds a file twice: {first} is the first out of place");
        let mut faults = vec![
            (changed(compared, "mapping", r#"["y","x"]"#), twice("mapping", "x")),
            // Sorted by code point, and not by UTF-16.
            (changed(compared, "specified_by", "[\"\u{e000}\",\"\u{10000}\"]"), twice("specified_by", "\u{10000}")),
            (changed(compared, "specified_by", "[]"), "`specified_by` holds no file".into()),
            (changed(compared, "targets", "[]"), "`targets` holds no file".into()),
            (changed(compared, "mapping", r#"["a","b"]"#), "`specified_by` and `mapping` both hold a".into()),
            (changed(compared, "targets", r#"["a","c"]"#), "`specified_by` and `targets` both hold a".into()),
            (changed(compared, "targets", r#"["b","c"]"#), "`mapping` and `targets` both hold b".into()),
        ];
        for (good, role) in [(check, "specified_by"), (check, "targets"), (compared, "specified_by"), (compared, "targets")] {
            for files in [r#"["y","x"]"#, r#"["x","x"]"#, r#"["w","z","x","a"]"#] {
                faults.push((changed(good, role, files), twice(role, "x")));
            }
        }
        for (obligation, fault) in faults {
            assert_eq!(fault_of_lists(&obligation, &lists_of(&obligation)), Some(fault));
            assert!(!asked(&obligation));
        }
    }

    // Teardown (conformance/README.md, "Ending what a host started"). The
    // provider and the output reader are stand-in processes whose messages are
    // scripted (`Peer::scripted`); the executor is a stand-in that exits at
    // once. `proc::testing::unconfirm` makes one of their endings unconfirmed.

    fn scratch(name: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("dodona-host-{}-{name}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }
    /// A check's input, its provider and executor the stand-ins named `name`.
    fn asked(name: &str) -> (Asked, Given) {
        let strings = |c: Vec<String>| Value::Array(c.iter().map(|a| json::string(a)).collect());
        let root = scratch(name);
        let input = json::object(vec![
            ("root", json::string(root.to_str().unwrap())),
            (
                "provider",
                strings(proc::testing::stand_in(&format!("{name}-provider"))),
            ),
            (
                "executor",
                strings(proc::testing::stand_in(&format!("{name}-executor"))),
            ),
            (
                "obligation",
                v(r#"{"kind":"check","specified_by":["a.txt"],"targets":["a.txt"]}"#),
            ),
            (
                "inputs",
                v(&format!(r#"[{{"path":"a.txt","identity":"{A}"}}]"#)),
            ),
            (
                "tools",
                v(&format!(
                    r#"[{{"name":"checker","version":"1","digest":"{C}"}}]"#
                )),
            ),
            ("platform", v(r#"{"os":"linux","arch":"aarch64"}"#)),
            ("deadline_ms", Value::Number(5000)),
        ]);
        read_input(&input).unwrap()
    }
    /// The manifest of a provider that offers the check, then each answer.
    fn script(answers: &[&str]) -> Vec<u8> {
        let echo = json::encode(&json::string(wire::ECHO));
        let mut text = format!(
            r#"{{"type":"manifest","echo":{echo},"manifest":{{"protocol":"0.2","capabilities":[{{"capability":"obligation.check","strength":{{"class":"test","rank":"bounded"}}}}],"tools":[{{"name":"checker"}}],"trusted_base":[]}}}}"#
        );
        text.push('\n');
        for (i, body) in answers.iter().enumerate() {
            text.push_str(&format!(
                r#"{{"type":"result","id":"{}","capability":"obligation.check","body":{body}}}"#,
                i + 1
            ));
            text.push('\n');
        }
        text.into_bytes()
    }
    fn quiet() -> Log {
        Log::drain(std::io::empty(), 0)
    }
    /// A check hosted on the scripted provider `name`, with a scripted reader if asked.
    fn host_on(name: &str, answers: &[&str], with_reader: bool) -> (Outcome, String) {
        let (asked, mut g) = asked(name);
        let sent = std::sync::Arc::new(std::sync::Mutex::new(Vec::new()));
        let tree = proc::testing::tree(&format!("{name}-provider"));
        let peer = Peer::scripted(tree, &script(answers), sent.clone(), MAX_LINE, true);
        let reader = with_reader.then(|| {
            let tree = proc::testing::tree(&format!("{name}-reader"));
            DirectoryReader::over(
                Peer::scripted(tree, b"", Default::default(), 8 << 20, true),
                quiet(),
            )
        });
        let mut runs = 0;
        let outcome = hosted(peer, quiet(), reader, &asked, &mut g, &mut runs);
        let sent = String::from_utf8(sent.lock().unwrap().clone()).unwrap();
        (outcome, sent)
    }
    fn named(o: &Outcome) -> String {
        match o {
            Outcome::Verdict(v, _) => format!("verdict {v}"),
            Outcome::Teardown => "teardown".into(),
            Outcome::Refused(r) => format!("refused {r}"),
            Outcome::Fatal(f) => format!("fatal {f}"),
        }
    }
    const FINAL: &str = r#"{"final":{"verdict":"unsupported"}}"#;

    #[test]
    fn an_executor_not_confirmed_gone_gives_no_report() {
        let asked = v(r#"{"number":1}"#);
        let tree = proc::testing::tree("executor-reported");
        assert!(matches!(
            report_of(tree, &asked, Duration::from_secs(30)),
            Ok(None)
        ));
        let _planted = proc::testing::unconfirm("stand-in-executor-torn");
        let tree = proc::testing::tree("executor-torn");
        assert!(report_of(tree, &asked, Duration::from_secs(30)).is_err());
        // One that is not waited for any longer is ended, and the same holds.
        let slow = proc::testing::spawned(&proc::testing::sleeper("executor-slow"));
        assert!(matches!(report_of(slow, &asked, Duration::ZERO), Ok(None)));
        let slow = proc::testing::spawned(&proc::testing::sleeper("executor-torn-slow"));
        assert!(report_of(slow, &asked, Duration::ZERO).is_err());
    }
    #[test]
    fn a_check_ends_at_once_when_its_executor_is_not_confirmed_gone() {
        let next = format!(r#"{{"next":{}}}"#, json::encode(&good()));
        // Control: the stand-in executor reports nothing an object can be read
        // from, which is the verdict error, the provider not asked.
        let (outcome, sent) = host_on("ex-good", &[&next], false);
        assert_eq!(named(&outcome), "verdict error");
        assert!(!sent.contains("run.result"));
        let _planted = proc::testing::unconfirm("stand-in-ex-torn-executor");
        let (outcome, sent) = host_on("ex-torn", &[&next], false);
        assert_eq!(named(&outcome), "teardown");
        assert!(!sent.contains("run.result"));
        let answer = answer_of(Outcome::Teardown, 1).unwrap();
        assert_eq!(
            json::encode(&answer),
            r#"{"outcome":"verdict","reason":"teardown","runs":1,"verdict":"error"}"#
        );
    }
    #[test]
    fn a_verdict_is_teardown_when_the_provider_is_not_confirmed_gone() {
        assert_eq!(
            named(&host_on("pr-good", &[FINAL], false).0),
            "verdict unsupported"
        );
        let _planted = proc::testing::unconfirm("stand-in-pr-torn-provider");
        assert_eq!(named(&host_on("pr-torn", &[FINAL], false).0), "teardown");
        // A refusal reached stands, whatever the teardown.
        let (outcome, sent) = host_on("pr-torn", &[r#"{"neither":true}"#], false);
        assert_eq!(named(&outcome), "refused neither-or-both");
        assert!(sent.contains("shutdown"));
    }
    #[test]
    fn a_verdict_is_teardown_when_the_output_reader_is_not_confirmed_gone() {
        assert_eq!(
            named(&host_on("rd-good", &[FINAL], true).0),
            "verdict unsupported"
        );
        let _planted = proc::testing::unconfirm("stand-in-rd-torn-reader");
        assert_eq!(named(&host_on("rd-torn", &[FINAL], true).0), "teardown");
        assert_eq!(
            named(&host_on("rd-torn", &[r#"{"neither":true}"#], true).0),
            "refused neither-or-both"
        );
    }
}
