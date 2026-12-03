//! Process-bound exclusion and byte persistence for a host-validated ledger append.
use super::{invalid, is_indirect, open_directory, valid_component, MAX_PATH_BYTES};
use cap_fs_ext::{FollowSymlinks, OpenOptionsFollowExt, OpenOptionsSyncExt};
use cap_std::fs::{Dir, OpenOptions};
use serde::de::DeserializeOwned;
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::fmt::Write as _;
use std::fs::{File, TryLockError};
use std::io::{self, BufRead, ErrorKind, Read, Seek, SeekFrom, Write};
use std::thread;
use std::time::{Duration, Instant};

const HEADER_BYTES: u64 = 4096;

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "lowercase", deny_unknown_fields)]
enum Request {
    Open { ledger: String, wait_ms: u64 },
    Commit { snapshot: String, bytes: usize },
}

fn header<T: DeserializeOwned>(input: &mut impl BufRead) -> io::Result<Option<T>> {
    let mut line = Vec::new();
    if input.take(HEADER_BYTES).read_until(b'\n', &mut line)? == 0 {
        return Ok(None);
    }
    if !line.ends_with(b"\n") || line.ends_with(b"\r\n") {
        return Err(invalid("incomplete ledger writer header"));
    }
    serde_json::from_slice(&line)
        .map(Some)
        .map_err(io::Error::other)
}

fn reply(output: &mut impl Write, value: Value) -> io::Result<()> {
    writeln!(output, "{value}")?;
    output.flush()
}

fn refuse(output: &mut impl Write, reason: &str) -> io::Result<()> {
    reply(output, json!({"type": "refused", "reason": reason}))
}

fn parent<'a>(root: &Dir, ledger: &'a str) -> io::Result<(Dir, &'a str)> {
    if is_indirect(&root.dir_metadata()?)
        || ledger.len() > MAX_PATH_BYTES
        || !ledger.split('/').all(valid_component)
    {
        return Err(invalid("invalid ledger path"));
    }
    let mut parts = ledger.split('/').peekable();
    let mut held = root.try_clone()?;
    while let Some(part) = parts.next() {
        if parts.peek().is_none() {
            return Ok((held, part));
        }
        match held.create_dir(part) {
            Ok(()) => {}
            Err(error) if error.kind() == ErrorKind::AlreadyExists => {}
            Err(error) => return Err(error),
        }
        held = open_directory(&held, part)?;
    }
    Err(invalid("empty ledger path"))
}

fn file(parent: &Dir, name: &str, create: bool, exclusive: bool) -> io::Result<File> {
    let mut options = OpenOptions::new();
    options
        .read(true)
        .write(true)
        .create(create)
        .create_new(exclusive)
        .follow(FollowSymlinks::No)
        .nonblock(true);
    let held = parent.open_with(name, &options)?;
    let meta = held.metadata()?;
    if is_indirect(&meta) || !meta.is_file() {
        return Err(invalid("ledger entry is not a direct regular file"));
    }
    Ok(held.into_std())
}

enum Lock {
    Held(File),
    Legacy,
    Busy,
}

fn lock(parent: &Dir, marker: &str, wait: Duration) -> io::Result<Lock> {
    match parent.create_dir(marker) {
        Ok(()) => {}
        Err(error)
            if matches!(
                error.kind(),
                ErrorKind::AlreadyExists | ErrorKind::PermissionDenied
            ) => {}
        Err(error) => return Err(error),
    }
    let meta = parent.symlink_metadata(marker)?;
    if meta.is_file() && !is_indirect(&meta) {
        return Ok(Lock::Legacy);
    }
    let directory = open_directory(parent, marker)?;
    let guard = file(&directory, "guard", true, false)?;
    let start = Instant::now();
    loop {
        match guard.try_lock() {
            Ok(()) => return Ok(Lock::Held(guard)),
            Err(TryLockError::WouldBlock) => {
                let left = wait.saturating_sub(start.elapsed());
                if left.is_zero() {
                    return Ok(Lock::Busy);
                }
                thread::sleep(left.min(Duration::from_millis(5)));
            }
            Err(TryLockError::Error(error)) => return Err(error),
        }
    }
}

fn identity(data: &[u8]) -> String {
    let mut identity = String::from("sha256:");
    for byte in Sha256::digest(data) {
        write!(&mut identity, "{byte:02x}").expect("writing to a String cannot fail");
    }
    identity
}

fn snapshot(file: &mut File) -> io::Result<Vec<u8>> {
    let mut data = Vec::new();
    file.rewind()?;
    file.read_to_end(&mut data)?;
    Ok(data)
}

fn open_ledger(parent: &Dir, name: &str) -> io::Result<Option<(File, Vec<u8>)>> {
    match file(parent, name, false, false) {
        Ok(mut file) => {
            let bytes = snapshot(&mut file)?;
            Ok(Some((file, bytes)))
        }
        Err(error) if error.kind() == ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error),
    }
}

fn payload(input: &mut impl BufRead, bytes: usize) -> io::Result<Vec<u8>> {
    let limit = u64::try_from(bytes)
        .ok()
        .and_then(|length| length.checked_add(1))
        .ok_or_else(|| invalid("invalid append size"))?;
    let mut data = Vec::new();
    input.take(limit).read_to_end(&mut data)?;
    if data.len() != bytes
        || !data.ends_with(b"\n")
        || data.contains(&b'\r')
        || std::str::from_utf8(&data).is_err()
    {
        return Err(invalid("incomplete or invalid append"));
    }
    Ok(data)
}

fn persist(ledger: &mut File, keep: u64, bytes: &[u8], output: &mut impl Write) -> io::Result<()> {
    if ledger.set_len(keep).is_err() {
        return refuse(output, "write-failed");
    }
    if ledger
        .seek(SeekFrom::Start(keep))
        .and_then(|_| ledger.write_all(bytes))
        .and_then(|_| ledger.sync_all())
        .is_err()
    {
        let restored = ledger.set_len(keep).and_then(|_| ledger.sync_all()).is_ok();
        return refuse(
            output,
            if restored {
                "write-failed"
            } else {
                "unconfirmed"
            },
        );
    }
    reply(output, json!({"type": "committed"}))
}

/// Hold the guard until the caller closes its request stream or the append has been synced.
pub fn serve(root: &Dir, input: &mut impl BufRead, output: &mut impl Write) -> io::Result<()> {
    let Ok(Some(Request::Open { ledger, wait_ms })) = header(input) else {
        return refuse(output, "bad-request");
    };
    let Ok((parent, name)) = parent(root, &ledger) else {
        return refuse(output, "ledger-path");
    };
    let _guard = match lock(
        &parent,
        &format!("{name}.lock"),
        Duration::from_millis(wait_ms),
    ) {
        Ok(Lock::Held(guard)) => guard,
        Ok(Lock::Legacy) => return refuse(output, "legacy-lock"),
        Ok(Lock::Busy) => return reply(output, json!({"type": "busy"})),
        Err(_) => return refuse(output, "lock-unavailable"),
    };
    let original = match open_ledger(&parent, name) {
        Ok(state) => state.map(|(_, bytes)| bytes),
        Err(_) => return refuse(output, "ledger-unavailable"),
    };
    let published = identity(original.as_deref().unwrap_or_default());
    reply(output, json!({"type": "held", "snapshot": published}))?;

    let (observed, bytes) = match header(input) {
        Ok(None) => return Ok(()),
        Ok(Some(Request::Commit { snapshot, bytes })) => (snapshot, bytes),
        _ => return refuse(output, "bad-request"),
    };
    if observed != published {
        return refuse(output, "snapshot-changed");
    }
    let Ok(lines) = payload(input, bytes) else {
        return refuse(output, "bad-request");
    };
    // Reopen the named ledger under the same held directory. A replacement
    // must not redirect a successful append into an old, detached file.
    let mut ledger = match (original.as_deref(), open_ledger(&parent, name)) {
        (Some(before), Ok(Some((file, bytes)))) if bytes == before => file,
        (None, Ok(None)) => match file(&parent, name, true, true) {
            Ok(file) => file,
            Err(error) if error.kind() == ErrorKind::AlreadyExists => {
                return refuse(output, "snapshot-changed");
            }
            Err(_) => return refuse(output, "ledger-unavailable"),
        },
        (_, Ok(_)) => return refuse(output, "snapshot-changed"),
        (_, Err(_)) => return refuse(output, "ledger-unavailable"),
    };
    let keep = original
        .as_deref()
        .unwrap_or_default()
        .iter()
        .rposition(|byte| *byte == b'\n')
        .map_or(0, |index| index + 1);
    persist(&mut ledger, keep as u64, &lines, output)
}
