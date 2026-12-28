use crate::{
    canonical,
    json::{self, Value},
    proc::Tree,
    wire::Peer,
};
use std::{
    fs::{self, OpenOptions},
    io::{self, ErrorKind, Seek, SeekFrom, Write},
    path::Path,
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
/// What a ledger file holds.
#[derive(Debug)]
struct Contents {
    entries: Vec<Value>,
    /// Where the last complete line ends. Bytes after it are a torn final entry.
    end: usize,
    torn: bool,
}
fn line(entry: &Value) -> String {
    let payload = json::encode(entry);
    format!(
        "dodona1 {} {} {}\n",
        payload.len(),
        canonical::sha256(payload.as_bytes()),
        payload
    )
}
/// The entry on one complete line, without its line feed, if the line is well
/// formed and names `previous` as the entry before it.
fn entry(line: &[u8], earlier: &[String]) -> Option<Value> {
    let text = std::str::from_utf8(line).ok()?;
    let mut parts = text.splitn(4, ' ');
    let (marker, length, checksum, payload) =
        (parts.next()?, parts.next()?, parts.next()?, parts.next()?);
    if marker != "dodona1"
        || length != payload.len().to_string()
        || checksum != canonical::sha256(payload.as_bytes())
    {
        return None;
    }
    crate::jsonread::parse(payload, true).ok()?;
    // A payload nested deeper than 64 levels, the entry itself the first, is
    // corrupt: the reader builds nothing below its limit and refuses the text.
    let entry = json::parse_within(payload.as_bytes(), json::DEPTH).ok()?;
    let shaped = matches!(&entry, Value::Object(fields) if fields.len() == 3)
        && entry.text("kind").is_some_and(|k| !k.is_empty())
        && entry.opt("body").is_some()
        && match (entry.opt("previous"), earlier.last()) {
            (Some(Value::Null), None) => true,
            (Some(Value::String(p)), Some(want)) => p == want,
            _ => false,
        };
    (shaped && json::encode(&entry) == payload).then_some(entry)
}
/// Read the bytes of a ledger, or say which line, counting from 1, makes it corrupt.
fn parse(data: &[u8]) -> Result<Contents, usize> {
    let end = data.iter().rposition(|b| *b == b'\n').map_or(0, |i| i + 1);
    let mut entries = Vec::new();
    // The identity of every entry so far, in order.
    let mut earlier: Vec<String> = Vec::new();
    if end > 0 {
        let lines = data[..end - 1].split(|b| *b == b'\n');
        for (i, line) in lines.enumerate() {
            let e = entry(line, &earlier).ok_or(i + 1)?;
            earlier.push(canonical::identity(&e));
            entries.push(e);
        }
    }
    Ok(Contents {
        entries,
        end,
        torn: end != data.len(),
    })
}
/// The bytes of the ledger file. One that does not exist is empty.
fn load(path: &str) -> Result<Vec<u8>, String> {
    match fs::read(path) {
        Ok(data) => Ok(data),
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(Vec::new()),
        Err(e) => Err(format!("cannot read the ledger: {e}")),
    }
}
/// The lock file, removed when this is dropped: on every way out of an append.
struct Lock(String);
impl Drop for Lock {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}
/// Create a file that must not exist yet, and close it.
fn create_new(path: &Path) -> io::Result<()> {
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map(drop)
}
/// Whether the folder the lock belongs in takes another new file. The file is removed again.
fn takes_a_new_file(lock: &str, create: &dyn Fn(&Path) -> io::Result<()>) -> bool {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_nanos());
    let probe = Path::new(lock).with_file_name(format!(".dodona-{}-{now}", std::process::id()));
    let taken = create(&probe).is_ok();
    if taken {
        let _ = fs::remove_file(&probe);
    }
    taken
}
/// Take the lock, waiting up to `wait`. `Ok(None)` means the wait is spent; then
/// `held` says whether the lock was held by another. If not, every attempt failed with a
/// permission error and the folder takes no other new file either: it cannot be written,
/// which no waiting clears (protocol/ledger.md, step 1).
fn lock(
    path: &str,
    wait: Duration,
    held: &mut bool,
    create: &dyn Fn(&Path) -> io::Result<()>,
) -> Result<Option<Lock>, String> {
    let name = format!("{path}.lock");
    let start = Instant::now();
    loop {
        match create(Path::new(&name)) {
            Ok(()) => return Ok(Some(Lock(name))),
            // While another kernel is removing the lock, some systems refuse to create it
            // with a permission error instead of saying it exists. Both mean: held, try again.
            // A lock being removed may not be seen either (issue 255), so when the wait is spent
            // and no lock was seen, the folder is asked whether it takes another file.
            Err(e)
                if matches!(
                    e.kind(),
                    ErrorKind::AlreadyExists | ErrorKind::PermissionDenied
                ) =>
            {
                *held = *held
                    || e.kind() == ErrorKind::AlreadyExists
                    || fs::symlink_metadata(&name).is_ok();
                let left = wait.saturating_sub(start.elapsed());
                if left.is_zero() {
                    *held = *held || takes_a_new_file(&name, create);
                    return Ok(None);
                }
                thread::sleep(left.min(Duration::from_millis(5)));
            }
            Err(e) => return Err(format!("cannot take the ledger lock: {e}")),
        }
    }
}
fn refused(reason: &str) -> Value {
    json::object(vec![("refused", json::string(reason))])
}
pub fn read(v: &Value) -> Result<Value, String> {
    let path = field(v, "ledger")?;
    Ok(match parse(&load(path)?) {
        Ok(c) => json::object(vec![
            ("entries", Value::Array(c.entries)),
            ("torn", Value::Bool(c.torn)),
        ]),
        Err(at) => json::object(vec![
            ("refused", json::string("corrupt")),
            ("at", Value::Number(at as i64)),
        ]),
    })
}
fn field<'a>(v: &'a Value, name: &str) -> Result<&'a str, String> {
    match v.opt(name) {
        Some(Value::String(s)) => Ok(s),
        _ => Err(format!("`{name}` must be a string")),
    }
}
/// Add one entry, as the request `input` asks. The request is read without
/// recursion and its depth measured on the text, so that a body nested
/// thousands deep is refused like any other too deep, not by running out of
/// stack. A request no deeper than an entry may be is read as every other
/// command's input is.
pub fn append(input: &[u8]) -> Result<Value, String> {
    let unreadable = |reason: &str| format!("the input is not acceptable JSON: {reason}");
    let text = std::str::from_utf8(input).map_err(|_| unreadable("invalid-string"))?;
    let (kept, deepest, under) = crate::jsonread::members(text, true).map_err(unreadable)?;
    let v = if deepest > crate::wire::MAX_DEPTH {
        // Read whole, but nothing deeper than 64 kept: no deep value is built.
        kept
    } else {
        json::parse(input).map_err(unreadable)?
    };
    // How deep the entry would nest: the entry itself is the first level, and its
    // body sits where the request's does.
    let depth_under = |body: bool| {
        under
            .iter()
            .filter(|(k, _)| (k == "body") == body)
            .map(|(_, d)| *d)
            .fold(1, usize::max)
    };
    append_read(&v, depth_under(true), depth_under(false))
}
/// `body_depth` is how deep the entry would nest, `rest_depth` how deep the
/// request nests under its other members.
fn append_read(v: &Value, body_depth: usize, rest_depth: usize) -> Result<Value, String> {
    // Depth is judged before anything about the request's shape (conformance
    // kit): an entry nested deeper than 64 levels, the entry itself the first,
    // could never be read back, and a request nested deeper than 64 is read by
    // no command. Either is refused before anything is touched.
    let depth = body_depth;
    if depth > crate::wire::MAX_DEPTH {
        return Ok(refused("bad-request"));
    }
    if rest_depth > crate::wire::MAX_DEPTH {
        return Ok(refused("bad-request"));
    }
    // Everything the caller supplies is checked before the lock is taken.
    let path = field(v, "ledger")?;
    let wait = match v.opt("wait_ms") {
        Some(Value::Number(n)) => Duration::from_millis((*n).max(0) as u64),
        _ => return Err("`wait_ms` must be a number".into()),
    };
    // The caller supplies a kind, any non-empty string, and a body.
    let kind = v.text("kind").filter(|k| !k.is_empty());
    let (Some(kind), Some(body)) = (kind, v.opt("body")) else {
        return Ok(refused("bad-request"));
    };
    let expected = match v.opt("if_previous") {
        None => None,
        Some(Value::Null) => Some(None),
        Some(Value::String(identity)) if identity.strip_prefix("sha256:").is_some_and(|digest| {
            digest.len() == 64 && digest.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        }) => Some(Some(identity.as_str())),
        _ => return Ok(refused("bad-request")),
    };
    let mut seen_held = false;
    let Some(_lock) = lock(path, wait, &mut seen_held, &create_new)? else {
        return Ok(refused(if seen_held { "locked" } else { "not-writable" }));
    };
    // From here the lock is held; it is released when `_lock` goes out of
    // scope, after the file has been written, synced and closed.
    let data = load(path)?;
    let Ok(contents) = parse(&data) else {
        return Ok(refused("corrupt"));
    };
    let previous = contents.entries.last().map(canonical::identity);
    if expected.is_some_and(|want| contents.torn || want != previous.as_deref()) {
        return Ok(refused("changed"));
    }
    let entry = json::object(vec![
        (
            "previous",
            previous.map_or(Value::Null, |p| json::string(&p)),
        ),
        ("kind", json::string(kind)),
        ("body", body.clone()),
    ]);
    let mut f = OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .open(path)
        .map_err(|e| format!("cannot write the ledger: {e}"))?;
    write_lines(&mut f, contents.end as u64, line(&entry).as_bytes()).map_err(|why| match why {
        NotWritten::Failed(reason) | NotWritten::Unconfirmed(reason) => reason,
        other => format!("cannot write the ledger: {other:?}"),
    })?;
    Ok(json::object(vec![(
        "appended",
        json::string(&canonical::identity(&entry)),
    )]))
}
/// Why the append did not complete.
#[derive(Debug, PartialEq)]
#[cfg_attr(not(test), allow(dead_code))]
pub enum NotWritten {
    /// Someone else held the lock for all of the wait.
    Locked,
    /// The ledger is corrupt at this line, counting from 1.
    Corrupt(usize),
    /// A folder could not be made, the ledger read, the lock taken, or the
    /// write made; in the last case the ledger was cut back to the length it
    /// had before, and that was synced.
    Failed(String),
    /// Once the lock was held, the caller's check said this is no longer a
    /// ledger it may write. Nothing was read or written.
    NotPermitted,
    /// The write failed, and cutting the ledger back to the length it had
    /// before failed too: what the ledger now holds is not known.
    Unconfirmed(String),
    /// The writer confirmed the append, and then its processes could not be
    /// confirmed gone (proc.rs; decision 0051). What it appended stays.
    Teardown(String),
}

fn failed(what: &str, e: impl std::fmt::Display) -> NotWritten {
    NotWritten::Failed(format!("{what}: {e}"))
}

/// The file operations an append makes, so that a failing disk can be stood in
/// for in a test.
pub(crate) trait LedgerFile {
    /// Make the file this long, cutting off what lies beyond.
    fn set_len(&mut self, len: u64) -> std::io::Result<()>;
    /// Write all these bytes at the end of the file.
    fn append(&mut self, bytes: &[u8]) -> std::io::Result<()>;
    /// Write the file's data to disk.
    fn sync(&mut self) -> std::io::Result<()>;
}
impl LedgerFile for fs::File {
    fn set_len(&mut self, len: u64) -> std::io::Result<()> {
        fs::File::set_len(self, len)
    }
    fn append(&mut self, bytes: &[u8]) -> std::io::Result<()> {
        self.seek(SeekFrom::End(0))?;
        self.write_all(bytes)
    }
    fn sync(&mut self) -> std::io::Result<()> {
        self.sync_all()
    }
}

/// Cut the file to `keep` bytes (the end of its last whole entry), add
/// `lines`, and sync. If adding or syncing fails, the file is cut back to
/// `keep` and synced again, so that no entry of this append stays, not even
/// some of them: `Failed`. If that fails as well, `Unconfirmed`.
pub(crate) fn write_lines(f: &mut dyn LedgerFile, keep: u64, lines: &[u8]) -> Result<(), NotWritten> {
    f.set_len(keep)
        .map_err(|e| failed("cannot cut the ledger to its last whole entry", e))?;
    let Err(e) = f.append(lines).and_then(|_| f.sync()) else {
        return Ok(());
    };
    match f.set_len(keep).and_then(|_| f.sync()) {
        Ok(()) => Err(NotWritten::Failed(format!(
            "cannot write the ledger: {e}; cut back to its last whole entry before this append"
        ))),
        Err(back) => Err(NotWritten::Unconfirmed(format!(
            "cannot write the ledger: {e}; cutting it back failed too: {back}"
        ))),
    }
}

/// `append_entries_if` with no check of the caller's.
#[cfg_attr(not(test), allow(dead_code))]
pub fn append_entries(
    path: &str,
    kind: &str,
    bodies: &[Value],
    wait: Duration,
) -> Result<Vec<String>, NotWritten> {
    append_entries_if(path, kind, bodies, wait, &|| true)
}

/// Append one entry of `kind` for each body, in order, all in one append, as
/// a run records its verdicts: the folders on the ledger's path that are not
/// there made, the lock beside the ledger taken (waiting up to `wait`), the
/// caller's `permitted` asked again now that the lock is held, the ledger read
/// as `ledger-read` reads it and refused if corrupt, an ending cut short cut
/// off, every entry added as one line after the last, the file synced to disk,
/// and the lock released. The identities of the entries appended. With no
/// bodies nothing is touched, not even a folder.
///
/// A write or sync that fails is undone (`write_lines`): the ledger is left
/// at the end of its last whole entry before this append, so none of this
/// append's entries stays. A torn ending that was there before is not put
/// back; any append would have cut it off. Bounds: the folders and the lock
/// file are made before `permitted` is asked, so a link made after the
/// caller's own earlier check is followed for those two; and a ledger that
/// did not exist is left as an empty file when its write is undone.
#[cfg_attr(not(test), allow(dead_code))]
pub fn append_entries_if(
    path: &str,
    kind: &str,
    bodies: &[Value],
    wait: Duration,
    permitted: &dyn Fn() -> bool,
) -> Result<Vec<String>, NotWritten> {
    append_kinds_if(path, bodies.iter().map(|body| (kind, body)), wait, permitted)
}

/// Append entries of any kind together, with the same lock and rollback as a single-kind append.
pub fn append_kinds_if<'a>(
    path: &str,
    entries: impl ExactSizeIterator<Item = (&'a str, &'a Value)>,
    wait: Duration,
    permitted: &dyn Fn() -> bool,
) -> Result<Vec<String>, NotWritten> {
    if entries.len() == 0 {
        return Ok(Vec::new());
    }
    if let Some(folder) = std::path::Path::new(path)
        .parent()
        .filter(|f| !f.as_os_str().is_empty())
    {
        fs::create_dir_all(folder).map_err(|e| failed("cannot make the ledger's folder", e))?;
    }
    let mut held = false;
    let Some(_lock) = lock(path, wait, &mut held, &create_new).map_err(NotWritten::Failed)? else {
        return Err(match held {
            true => NotWritten::Locked,
            false => NotWritten::Failed("the ledger's folder cannot be written".into()),
        });
    };
    // From here the lock is held, and released when `_lock` is dropped,
    // after the file has been written, synced and closed.
    if !permitted() {
        return Err(NotWritten::NotPermitted);
    }
    let data = load(path).map_err(NotWritten::Failed)?;
    let contents = parse(&data).map_err(NotWritten::Corrupt)?;
    let (lines, appended) = pack(&contents, entries);
    if lines.is_empty() {
        return Ok(appended);
    }
    let mut f = OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .open(path)
        .map_err(|e| failed("cannot open the ledger", e))?;
    let prefix_len = contents.end as u64;
    write_lines(&mut f, prefix_len, lines.as_bytes())?;
    Ok(appended)
}

/// Whether the last entry that says why this check has no answer says the same,
/// so that a repeat would tell nothing new (decision 0080). `contents` is the
/// ledger as it was read under the lock that is held.
fn already_said(contents: &Contents, kind: &str, body: &Value) -> bool {
    let (Some(name), Some(key)) = (body.text("obligation"), body.text("core_key")) else {
        return false;
    };
    let entries = contents.entries.iter().filter_map(|entry| Some((entry.text("kind")?, entry.opt("body")?)));
    crate::status::latest_explanation(entries, name, key, body).is_some_and(|(said, last)| {
        said == kind && ["outcome", "reason", "by"].iter().all(|field| last.text(field) == body.text(field))
    })
}

fn pack<'a>(
    contents: &Contents,
    entries: impl Iterator<Item = (&'a str, &'a Value)>,
) -> (String, Vec<String>) {
    let mut previous = contents.entries.last().map(canonical::identity);
    let mut lines = String::new();
    let mut appended = Vec::new();
    let mut ready = None;
    for (kind, body) in entries {
        if kind == "sample-assignment" {
            let retained = ready.get_or_insert_with(|| contents.entries.iter()
                .filter(|entry| entry.text("kind") == Some("sample-assignment"))
                .filter_map(|entry| entry.opt("body").map(canonical::identity))
                .collect::<std::collections::BTreeSet<_>>());
            if !retained.insert(canonical::identity(body)) {
                continue;
            }
        }
        if (kind == "undecided" || kind == "unsupported") && already_said(contents, kind, body) {
            continue;
        }
        let entry = json::object(vec![
            (
                "previous",
                previous.as_deref().map_or(Value::Null, json::string),
            ),
            ("kind", json::string(kind)),
            ("body", body.clone()),
        ]);
        let id = canonical::identity(&entry);
        lines.push_str(&line(&entry));
        previous = Some(id.clone());
        appended.push(id);
    }
    (lines, appended)
}

pub(crate) struct RecoverableWriter<'a> {
    pub root: &'a Path,
    pub ledger: &'a str,
    pub command: &'a [String],
    pub deadline: Duration,
}

pub(crate) fn append_recoverable_if<'a>(
    writer: RecoverableWriter<'_>,
    entries: impl ExactSizeIterator<Item = (&'a str, &'a Value)>,
    wait: Duration,
    permitted: &dyn Fn() -> bool,
) -> Result<Vec<String>, NotWritten> {
    if entries.len() == 0 {
        return Ok(Vec::new());
    }
    let path = writer.root.join(writer.ledger);
    let absolute = path
        .to_str()
        .ok_or_else(|| failed("ledger path", "not UTF-8"))?;
    let (program, args) = writer
        .command
        .split_first()
        .ok_or_else(|| failed("ledger writer", "empty command"))?;
    let tree = Tree::spawn(
        Command::new(program)
            .args(args)
            .current_dir(writer.root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null()),
    )
    .map_err(|error| failed("cannot start ledger writer", error))?;
    appended_by(
        Peer::new(tree, 4096, true),
        &writer,
        absolute,
        entries,
        wait,
        permitted,
    )
}

/// The append through the writer on `peer`, then the writer ended with
/// everything it started. An append the writer confirmed becomes `Teardown`
/// when the writer cannot be confirmed gone: what it appended stays, and the
/// run is refused. A refusal the writer reached stands whatever the teardown.
fn appended_by<'a>(
    mut peer: Peer,
    writer: &RecoverableWriter<'_>,
    absolute: &str,
    entries: impl ExactSizeIterator<Item = (&'a str, &'a Value)>,
    wait: Duration,
    permitted: &dyn Fn() -> bool,
) -> Result<Vec<String>, NotWritten> {
    let written = talk_to_writer(&mut peer, writer, absolute, entries, wait, permitted);
    peer.end();
    match (written, peer.ending()) {
        (Ok(_), Err(teardown)) => Err(NotWritten::Teardown(format!(
            "the ledger writer: {teardown}"
        ))),
        (written, _) => written,
    }
}

fn talk_to_writer<'a>(
    peer: &mut Peer,
    writer: &RecoverableWriter<'_>,
    absolute: &str,
    entries: impl ExactSizeIterator<Item = (&'a str, &'a Value)>,
    wait: Duration,
    permitted: &dyn Fn() -> bool,
) -> Result<Vec<String>, NotWritten> {
    let open_until = Instant::now() + wait + writer.deadline;
    peer.send(
        &json::object(vec![
            ("type", json::string("open")),
            ("ledger", json::string(writer.ledger)),
            ("wait_ms", Value::Number(wait.as_millis() as i64)),
        ]),
        open_until,
    )
    .map_err(|error| failed("cannot open recoverable ledger", error))?;
    let opened = peer
        .read(open_until)
        .map_err(|error| failed("cannot open recoverable ledger", error))?;
    match opened.text("type") {
        Some("busy") => return Err(NotWritten::Locked),
        Some("held") => {}
        _ => {
            return Err(failed(
                "ledger writer did not take the lock",
                opened.text("reason").unwrap_or("unexpected reply"),
            ))
        }
    }
    if !permitted() {
        return Err(NotWritten::NotPermitted);
    }
    let data = load(absolute).map_err(NotWritten::Failed)?;
    let snapshot = format!("sha256:{}", canonical::sha256(&data));
    if opened.text("snapshot") != Some(snapshot.as_str()) {
        return Err(failed(
            "ledger snapshot changed",
            "the host and writer read different bytes",
        ));
    }
    let contents = parse(&data).map_err(NotWritten::Corrupt)?;
    let (lines, appended) = pack(&contents, entries);
    if lines.is_empty() {
        return Ok(appended);
    }
    let commit_until = Instant::now() + writer.deadline;
    peer.send(
        &json::object(vec![
            ("type", json::string("commit")),
            ("snapshot", json::string(&snapshot)),
            ("bytes", Value::Number(lines.len() as i64)),
        ]),
        commit_until,
    )
    .map_err(|error| failed("cannot send ledger commit header", error))?;
    peer.send_bytes(lines.into_bytes(), commit_until)
        .map_err(|error| NotWritten::Unconfirmed(error.into()))?;
    peer.close_input();
    let result = peer
        .read(commit_until)
        .map_err(|error| NotWritten::Unconfirmed(error.into()))?;
    match (result.text("type"), result.text("reason")) {
        (Some("committed"), None) if result.object().len() == 1 => Ok(appended),
        (Some("refused"), Some("unconfirmed")) => Err(NotWritten::Unconfirmed(
            "ledger writer could not roll back".into(),
        )),
        (Some("refused"), Some(reason)) => Err(failed("ledger writer refused the append", reason)),
        _ => Err(NotWritten::Unconfirmed(
            "ledger writer gave an unexpected reply".into(),
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The writer is a stand-in process whose replies are scripted
    /// (`Peer::scripted`); `proc::testing::unconfirm` makes its ending unconfirmed.
    #[test]
    fn a_confirmed_append_is_teardown_when_the_writer_is_not_confirmed_gone() {
        let dir = std::env::temp_dir().join(format!("dodona-writer-torn-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join("run.ledger"), b"").unwrap();
        let absolute = dir.join("run.ledger").to_str().unwrap().to_owned();
        let held = format!(
            "{{\"type\":\"held\",\"snapshot\":\"sha256:{}\"}}\n",
            canonical::sha256(b"")
        );
        let committed = format!("{held}{{\"type\":\"committed\"}}\n");
        let body = json::object(vec![("x", json::string("y"))]);
        let writer = RecoverableWriter {
            root: &dir,
            ledger: "run.ledger",
            command: &[],
            deadline: Duration::from_secs(5),
        };
        let append = |role: &str, script: &[u8]| {
            let tree = crate::proc::testing::tree(role);
            let peer = Peer::scripted(tree, script, Default::default(), 4096, true);
            let entries = [("evidence", &body)].into_iter();
            appended_by(
                peer,
                &writer,
                &absolute,
                entries,
                Duration::from_secs(1),
                &|| true,
            )
        };
        assert!(matches!(append("writer-good", committed.as_bytes()), Ok(ids) if ids.len() == 1));
        let _planted = crate::proc::testing::unconfirm("stand-in-writer-torn");
        assert!(matches!(
            append("writer-torn", committed.as_bytes()),
            Err(NotWritten::Teardown(_))
        ));
        // A refusal the writer reached stands, whatever the teardown.
        assert_eq!(
            append("writer-torn", b"{\"type\":\"busy\"}\n"),
            Err(NotWritten::Locked)
        );
        let _ = fs::remove_dir_all(&dir);
    }
    fn entries(bodies: &[&str]) -> (Vec<Value>, String) {
        let mut previous = Value::Null;
        let mut out = Vec::new();
        let mut text = String::new();
        for b in bodies {
            let e = json::object(vec![
                ("previous", previous),
                ("kind", json::string("evidence")),
                ("body", json::string(b)),
            ]);
            previous = json::string(&canonical::identity(&e));
            text.push_str(&line(&e));
            out.push(e);
        }
        (out, text)
    }
    /// Decision 0080: a repeat of the last word on a check tells nothing new.
    #[test]
    fn why_a_check_has_no_answer_is_written_only_if_the_last_word_on_it_says_otherwise() {
        let preimage = json::parse(br#"{"obligation":"sha256:0","inputs":{"targets":["sha256:1"]}}"#).unwrap();
        let body = |more: &[(&str, &str)]| {
            let mut fields = vec![
                ("obligation", json::string("o")),
                ("preimage", preimage.clone()),
                ("core_key", json::string(&canonical::core_key(&preimage).unwrap())),
                ("platform", json::string("linux/x86_64")),
                ("writer", json::string("w")),
            ];
            fields.extend(more.iter().map(|(key, word)| (*key, json::string(word))));
            json::object(fields)
        };
        let undecided = |outcome, reason, by| ("undecided", body(&[("outcome", outcome), ("reason", reason), ("by", by)]));
        let left = |given: &[(&str, Value)]| {
            let mut text = String::new();
            for (kind, body) in given {
                text += &pack(&parse(text.as_bytes()).unwrap(), std::iter::once((*kind, body))).0;
            }
            parse(text.as_bytes()).unwrap().entries.len()
        };
        let late = undecided("error", "timed-out", "host");
        assert_eq!(left(&[late.clone(), late.clone()]), 1);
        assert_eq!(left(&[late.clone(), undecided("unavailable", "timed-out", "host")]), 2, "another outcome");
        assert_eq!(left(&[late.clone(), undecided("error", "cancelled", "host")]), 2, "another reason");
        assert_eq!(left(&[late.clone(), undecided("error", "timed-out", "provider")]), 2, "said by another");
        let cannot = |reason| ("unsupported", body(&[("reason", reason)]));
        assert_eq!(left(&[late.clone(), cannot("timed-out"), late.clone()]), 3, "an unsupported entry came between");
        assert_eq!(left(&[cannot("no-build"), cannot("no-build")]), 1);
        assert_eq!(left(&[cannot("no-build"), cannot("no-tool")]), 2, "unsupported for another reason");
        assert_eq!(left(&[cannot("timed-out"), late.clone(), cannot("timed-out")]), 3, "an undecided entry came between");
        let evidence = ("evidence", json::object(vec![("obligation", json::string("o"))]));
        assert_eq!(left(&[late.clone(), evidence, late]), 2, "evidence says nothing about why");
    }
    #[test]
    fn line_format() {
        let e = json::parse(br#"{"previous":null,"kind":"act","body":{}}"#).unwrap();
        assert_eq!(
            line(&e),
            format!(
                "dodona1 40 {} {}\n",
                canonical::sha256(br#"{"body":{},"kind":"act","previous":null}"#),
                r#"{"body":{},"kind":"act","previous":null}"#
            )
        );
    }
    #[test]
    fn whole_and_torn() {
        let (want, text) = entries(&["a", "b", "c"]);
        let c = parse(text.as_bytes()).unwrap();
        assert_eq!(
            json::encode(&Value::Array(c.entries)),
            json::encode(&Value::Array(want))
        );
        assert!(!c.torn);
        assert_eq!(c.end, text.len());
        let empty = parse(b"").unwrap();
        assert!(empty.entries.is_empty() && !empty.torn && empty.end == 0);
        let (_, two) = entries(&["a", "b"]);
        for cut in 1..text.len() - two.len() {
            let c = parse(&text.as_bytes()[..text.len() - cut]).unwrap();
            assert!(c.torn);
            assert_eq!(c.entries.len(), 2);
            assert_eq!(c.end, two.len());
        }
        let only_torn = parse(b"dodona1 12").unwrap();
        assert!(only_torn.torn && only_torn.entries.is_empty() && only_torn.end == 0);
    }
    #[test]
    fn corruption() {
        let (_, text) = entries(&["a", "b", "c"]);
        let lines: Vec<&str> = text.split_inclusive('\n').collect();
        let at = |s: String| parse(s.as_bytes()).unwrap_err();
        assert_eq!(at(format!("{}{}", lines[0], lines[2])), 2);
        assert_eq!(at(format!("{}{}{}", lines[1], lines[0], lines[2])), 1);
        assert_eq!(at(format!("{text}garbage\n")), 4);
        assert_eq!(at(format!("{text}\n")), 4);
        assert_eq!(at("\n".into()), 1);
        assert_eq!(at(format!("\n{text}")), 1);
        assert_eq!(at(text.replacen('\n', "\r\n", 1)), 1);
        assert_eq!(at(text.replacen("\"b\"", "\"B\"", 1)), 2);
        assert_eq!(at(text.replacen("dodona1", "dodona2", 1)), 1);
        // `previous` must be the entry just before, not an earlier one.
        let (three, _) = entries(&["a", "b", "c"]);
        let skipping = json::object(vec![
            ("previous", json::string(&canonical::identity(&three[1]))),
            ("kind", json::string("evidence")),
            ("body", json::string("d")),
        ]);
        assert_eq!(at(format!("{text}{}", line(&skipping))), 4);
        // A torn ending excuses nothing before it.
        assert_eq!(at(format!("{}garbage\n{}", lines[0], &lines[1][..9])), 2);
        // Well formed, with the right length and checksum, but not canonical or not an entry.
        let raw = |payload: &str| {
            format!(
                "dodona1 {} {} {}\n",
                payload.len(),
                canonical::sha256(payload.as_bytes()),
                payload
            )
        };
        for payload in [
            r#"{"previous":null,"kind":"act","body":{}}"#,
            r#"{"body":{},"kind":"act","previous":null,"extra":1}"#,
            r#"{"body":{},"kind":"act"}"#,
            r#"{"body":{},"kind":7,"previous":null}"#,
            r#"{"body":{},"kind":"","previous":null}"#,
            r#"{"body":{},"kind":"act","previous":"sha256:00","extra":1}"#,
            "null",
            r#"{"body":{},"kind":"act","previous":"sha256:00"}"#,
            r#"[]"#,
            "not json",
        ] {
            assert_eq!(at(raw(payload)), 1, "{payload}");
        }
        assert!(parse(raw(r#"{"body":{},"kind":"act","previous":null}"#).as_bytes()).is_ok());
        // The length is plain decimal: no sign, no leading zero.
        let good = raw(r#"{"body":{},"kind":"act","previous":null}"#);
        assert_eq!(at(good.replacen(" 40 ", " 040 ", 1)), 1);
        assert_eq!(at(good.replacen(" 40 ", " +40 ", 1)), 1);
        assert_eq!(at(good.replacen(" 40 ", "  40 ", 1)), 1);
    }
    fn scratch(name: &str) -> String {
        let dir = std::env::temp_dir().join(format!("dodona-kernel-test-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join(name);
        let _ = fs::remove_file(&path);
        path.to_str().unwrap().to_owned()
    }
    fn request(path: &str, body: &str) -> Value {
        json::object(vec![
            ("ledger", json::string(path)),
            ("kind", json::string("evidence")),
            ("body", json::string(body)),
            ("wait_ms", Value::Number(0)),
        ])
    }
    /// An append asked as the command is asked: as text.
    fn ask(v: &Value) -> Result<Value, String> {
        append(json::encode(v).as_bytes())
    }
    /// A request whose body is an object nested `levels` deep, written as text,
    /// since no value that deep is built here.
    fn deep_request(path: &str, levels: usize) -> String {
        format!(
            r#"{{"body":{}{{}}{},"kind":"note","ledger":{},"wait_ms":0}}"#,
            r#"{"x":"#.repeat(levels - 1),
            "}".repeat(levels - 1),
            json::encode(&json::string(path))
        )
    }
    /// The check is asked as soon as the lock is held. An append that had read the ledger before that
    /// would cut the second entry off again.
    #[test]
    fn an_entry_written_before_the_lock_was_held_stays_and_is_followed() {
        let path = scratch("followed");
        fs::write(&path, entries(&["a"]).1).unwrap();
        let another_kernel = || fs::write(&path, entries(&["a", "b"]).1).is_ok();
        append_entries_if(&path, "evidence", &[json::string("c")], Duration::ZERO, &another_kernel).unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), entries(&["a", "b", "c"]).1);
        let _ = fs::remove_file(&path);
    }
    /// Issue 255: on Windows a lock being removed refuses its name and cannot be seen. Whether the
    /// folder takes another file tells that apart from a folder that cannot be written.
    #[test]
    fn a_lock_that_is_refused_and_unseen_is_held_when_the_folder_takes_another_file() {
        let dir = std::env::temp_dir().join(format!("dodona-kernel-unseen-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("run.ledger").to_str().unwrap().to_owned();
        let denied = || Err(io::Error::from(ErrorKind::PermissionDenied));
        let removing = |file: &Path| match file.extension().is_some_and(|e| e == "lock") {
            true => denied(),
            false => create_new(file),
        };
        let mut held = false;
        assert!(matches!(
            lock(&path, Duration::ZERO, &mut held, &removing),
            Ok(None)
        ));
        assert!(held, "the folder takes other files, so the lock is held");
        assert_eq!(
            fs::read_dir(&dir).unwrap().count(),
            0,
            "nothing is left behind"
        );
        let mut held = false;
        assert!(matches!(
            lock(&path, Duration::ZERO, &mut held, &|_| denied()),
            Ok(None)
        ));
        assert!(!held, "the folder takes no file at all");
        let _ = fs::remove_dir_all(&dir);
    }
    #[test]
    fn deep_bodies() {
        // A folder of its own: the other test removes its folder when it ends.
        let dir = std::env::temp_dir().join(format!("dodona-kernel-deep-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("deep.ledger").to_str().unwrap().to_owned();
        let _ = fs::remove_file(&path);
        let lock_file = format!("{path}.lock");
        // Deep enough to run out of stack if it were read by recursion.
        for levels in [64, 5_000, 100_000] {
            let answer = append(deep_request(&path, levels).as_bytes()).unwrap();
            assert_eq!(json::encode(&answer), r#"{"refused":"bad-request"}"#);
            assert!(!std::path::Path::new(&path).exists());
            assert!(!std::path::Path::new(&lock_file).exists());
        }
        // Refused before the lock is looked at.
        fs::write(&lock_file, "theirs").unwrap();
        let answer = append(deep_request(&path, 5_000).as_bytes()).unwrap();
        assert_eq!(json::encode(&answer), r#"{"refused":"bad-request"}"#);
        fs::remove_file(&lock_file).unwrap();
        // A body that nests the entry 64 deep is written and read back whole.
        let answer = append(deep_request(&path, 63).as_bytes()).unwrap();
        assert!(answer.opt("appended").is_some());
        let back = read(&request(&path, "")).unwrap();
        assert_eq!(back.get("entries").array().len(), 1);
        // A request deep somewhere other than its body is read by no command
        // either (issue 210): refused, and nothing more is written.
        let other = format!(
            r#"{{"body":{{}},"extra":{}{},"kind":"note","ledger":{},"wait_ms":0}}"#,
            "[".repeat(5_000),
            "]".repeat(5_000),
            json::encode(&json::string(&path))
        );
        let answer = append(other.as_bytes()).unwrap();
        assert_eq!(json::encode(&answer), r#"{"refused":"bad-request"}"#);
        let back = read(&request(&path, "")).unwrap();
        assert_eq!(back.get("entries").array().len(), 1);
        // Input that is not acceptable JSON is still an error, not a refusal.
        assert!(append(b"{\"body\":1,\"body\":2}").is_err());
        assert!(append(b"\xff").is_err());
        let _ = fs::remove_dir_all(&dir);
    }
    #[test]
    fn append_releases_the_lock_on_every_path() {
        let path = scratch("paths.ledger");
        let lock_file = format!("{path}.lock");
        let (_, want) = entries(&["a", "b"]);
        // Appended, to a file that does not exist and then to one that does.
        assert!(ask(&request(&path, "a"))
            .unwrap()
            .opt("appended")
            .is_some());
        assert!(!std::path::Path::new(&lock_file).exists());
        // A torn ending is cut off first.
        fs::write(
            &path,
            format!("{}dodona1 99 torn", &want[..want.find('\n').unwrap() + 1]),
        )
        .unwrap();
        assert!(ask(&request(&path, "b"))
            .unwrap()
            .opt("appended")
            .is_some());
        assert_eq!(fs::read_to_string(&path).unwrap(), want);
        assert!(!std::path::Path::new(&lock_file).exists());
        // Corrupt: refused, unchanged, lock released.
        fs::write(&path, "garbage\n").unwrap();
        let answer = ask(&request(&path, "c")).unwrap();
        assert_eq!(json::encode(&answer), r#"{"refused":"corrupt"}"#);
        assert_eq!(fs::read_to_string(&path).unwrap(), "garbage\n");
        assert!(!std::path::Path::new(&lock_file).exists());
        assert_eq!(
            json::encode(&read(&request(&path, "")).unwrap()),
            r#"{"at":1,"refused":"corrupt"}"#
        );
        // Held by someone else: refused, and their lock is left alone.
        fs::write(&lock_file, "theirs").unwrap();
        let answer = ask(&request(&path, "c")).unwrap();
        assert_eq!(json::encode(&answer), r#"{"refused":"locked"}"#);
        assert!(std::path::Path::new(&lock_file).exists());
        fs::remove_file(&lock_file).unwrap();
        // A ledger that cannot be read or written is an error, not `corrupt`, and leaves no lock.
        let dir = scratch("a-directory");
        fs::create_dir_all(&dir).unwrap();
        assert!(ask(&request(&dir, "c")).is_err());
        assert!(!std::path::Path::new(&format!("{dir}.lock")).exists());
        assert!(read(&request(&dir, "")).is_err());
        // Bad requests are refused before any lock is taken.
        let bad = json::object(vec![("ledger", json::string(&path))]);
        assert!(ask(&bad).is_err());
        assert!(!std::path::Path::new(&lock_file).exists());
        // No kind that is a non-empty string, or no body: refused, nothing written, no lock.
        let fresh = scratch("fresh.ledger");
        for (kind, body) in [
            (None, Some(Value::Null)),
            (Some(Value::Number(7)), Some(Value::Null)),
            (Some(Value::Null), Some(Value::Null)),
            (Some(json::string("")), Some(Value::Null)),
            (Some(json::string("act")), None),
        ] {
            let mut request = vec![
                ("ledger", json::string(&fresh)),
                ("wait_ms", Value::Number(0)),
            ];
            request.extend(kind.map(|k| ("kind", k)));
            request.extend(body.map(|b| ("body", b)));
            let answer = ask(&json::object(request)).unwrap();
            assert_eq!(json::encode(&answer), r#"{"refused":"bad-request"}"#);
            assert!(!std::path::Path::new(&fresh).exists());
            assert!(!std::path::Path::new(&format!("{fresh}.lock")).exists());
        }
        // Any other kind is kept, and a null body is a body.
        let odd = json::object(vec![
            ("ledger", json::string(&fresh)),
            ("kind", json::string("something-else")),
            ("body", Value::Null),
            ("wait_ms", Value::Number(0)),
        ]);
        assert!(ask(&odd).unwrap().opt("appended").is_some());
        assert!(ask(&request(&fresh, "after"))
            .unwrap()
            .opt("appended")
            .is_some());
        assert!(read(&request(&fresh, "")).unwrap().opt("entries").is_some());
        let _ = fs::remove_dir_all(std::path::Path::new(&path).parent().unwrap());
    }
}
