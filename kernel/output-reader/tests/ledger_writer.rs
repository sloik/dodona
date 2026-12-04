use serde_json::{json, Value};
use std::fs;
use std::io::{self, BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicUsize, Ordering};

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> io::Result<Self> {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let path = std::env::temp_dir().join(format!(
            "dodona-ledger-writer-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path)?;
        Ok(Self(path))
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

struct Writer {
    child: Child,
    out: BufReader<ChildStdout>,
}

impl Writer {
    fn open(root: &Path) -> io::Result<Self> {
        let mut child = Command::new(env!("CARGO_BIN_EXE_dodona-ledger-writer"))
            .current_dir(root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        let out = BufReader::new(child.stdout.take().unwrap());
        let mut writer = Self { child, out };
        writer.send(json!({"type": "open", "ledger": "journal.ledger", "wait_ms": 0}))?;
        Ok(writer)
    }

    fn send(&mut self, value: Value) -> io::Result<()> {
        writeln!(self.child.stdin.as_mut().unwrap(), "{value}")
    }

    fn reply(&mut self) -> io::Result<Value> {
        let mut line = String::new();
        self.out.read_line(&mut line)?;
        serde_json::from_str(&line).map_err(io::Error::other)
    }

    fn commit(&mut self, snapshot: &Value, size: usize, payload: &[u8]) -> io::Result<Value> {
        self.send(json!({"type": "commit", "snapshot": snapshot, "bytes": size}))?;
        let mut input = self.child.stdin.take().unwrap();
        input.write_all(payload)?;
        drop(input);
        self.reply()
    }

    fn finish(&mut self) -> io::Result<()> {
        self.child.stdin.take();
        assert!(self.child.wait()?.success());
        Ok(())
    }
}

impl Drop for Writer {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[test]
fn live_writer_excludes_another_and_abrupt_exit_releases_the_same_guard() -> io::Result<()> {
    let dir = Fixture::new()?;
    let ledger = dir.0.join("journal.ledger");
    fs::write(&ledger, b"complete\ntorn")?;
    let mut first = Writer::open(&dir.0)?;
    assert_eq!(first.reply()?["type"], "held");
    let guard = dir.0.join("journal.ledger.lock/guard");
    assert!(guard.is_file());
    let mut waiting = Writer::open(&dir.0)?;
    assert_eq!(waiting.reply()?, json!({"type": "busy"}));
    waiting.finish()?;
    first.child.kill()?;
    assert!(!first.child.wait()?.success());

    let mut next = Writer::open(&dir.0)?;
    let held = next.reply()?;
    assert_eq!(held["type"], "held");
    assert_eq!(
        next.commit(&held["snapshot"], 5, b"next\n")?,
        json!({"type": "committed"})
    );
    next.finish()?;
    assert_eq!(fs::read(&ledger)?, b"complete\nnext\n");
    assert!(guard.is_file());
    Ok(())
}

#[test]
fn incomplete_or_stale_commit_preserves_the_original_bytes() -> io::Result<()> {
    let dir = Fixture::new()?;
    let ledger = dir.0.join("journal.ledger");
    let initial = b"complete\ncut";
    fs::write(&ledger, initial)?;

    let mut incomplete = Writer::open(&dir.0)?;
    let held = incomplete.reply()?;
    assert_eq!(held["type"], "held");
    assert_eq!(
        incomplete.commit(&held["snapshot"], 5, b"n")?,
        json!({"type": "refused", "reason": "bad-request"})
    );
    incomplete.finish()?;
    assert_eq!(fs::read(&ledger)?, initial);

    let mut stale = Writer::open(&dir.0)?;
    let held = stale.reply()?;
    assert_eq!(held["type"], "held");
    // The writer can refuse the stale header before accepting any payload.
    stale.send(json!({"type": "commit", "snapshot": "old-snapshot", "bytes": 5}))?;
    stale.child.stdin.take();
    assert_eq!(
        stale.reply()?,
        json!({"type": "refused", "reason": "snapshot-changed"})
    );
    stale.finish()?;
    assert_eq!(fs::read(&ledger)?, initial);
    Ok(())
}

#[test]
fn legacy_marker_is_never_reclaimed() -> io::Result<()> {
    let dir = Fixture::new()?;
    let marker = dir.0.join("journal.ledger.lock");
    fs::write(&marker, b"legacy")?;
    let mut writer = Writer::open(&dir.0)?;
    assert_eq!(
        writer.reply()?,
        json!({"type": "refused", "reason": "legacy-lock"})
    );
    writer.finish()?;
    assert_eq!(fs::read(&marker)?, b"legacy");
    assert!(!dir.0.join("journal.ledger").exists());
    Ok(())
}

#[test]
fn abandoned_transaction_does_not_create_an_empty_ledger() -> io::Result<()> {
    let dir = Fixture::new()?;
    let ledger = dir.0.join("journal.ledger");
    let mut writer = Writer::open(&dir.0)?;
    let held = writer.reply()?;
    assert_eq!(
        held["snapshot"],
        "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    );
    writer.finish()?;
    assert!(!ledger.exists());
    let mut next = Writer::open(&dir.0)?;
    let held = next.reply()?;
    assert_eq!(
        next.commit(&held["snapshot"], 4, b"one\n")?,
        json!({"type": "committed"})
    );
    next.finish()?;
    assert_eq!(fs::read(&ledger)?, b"one\n");
    Ok(())
}

#[test]
fn changed_bytes_after_the_held_reply_are_left_alone() -> io::Result<()> {
    let dir = Fixture::new()?;
    let ledger = dir.0.join("journal.ledger");
    fs::write(&ledger, b"before\n")?;
    let mut writer = Writer::open(&dir.0)?;
    let held = writer.reply()?;
    fs::write(&ledger, b"changed\n")?;
    assert_eq!(
        writer.commit(&held["snapshot"], 5, b"next\n")?,
        json!({"type": "refused", "reason": "snapshot-changed"})
    );
    writer.finish()?;
    assert_eq!(fs::read(&ledger)?, b"changed\n");
    Ok(())
}

#[test]
fn replacing_the_ledger_after_held_cannot_commit_to_the_old_file() -> io::Result<()> {
    let dir = Fixture::new()?;
    let ledger = dir.0.join("journal.ledger");
    let retired = dir.0.join("retired");
    fs::write(&ledger, b"before\n")?;
    let mut writer = Writer::open(&dir.0)?;
    let held = writer.reply()?;
    fs::rename(&ledger, &retired)?;
    fs::write(&ledger, b"changed\n")?;
    assert_eq!(
        writer.commit(&held["snapshot"], 5, b"next\n")?,
        json!({"type": "refused", "reason": "snapshot-changed"})
    );
    writer.finish()?;
    assert_eq!(fs::read(&ledger)?, b"changed\n");
    assert_eq!(fs::read(&retired)?, b"before\n");
    Ok(())
}
