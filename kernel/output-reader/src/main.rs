//! Serve directory observations using roots opened before the ready message.
use cap_std::fs::Dir;
use dodona_output_reader::{visit, Budget, Observer, Retainer};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::fmt::Write as _;
use std::io::{self, BufRead, ErrorKind, Read, Write};

const MAX_REQUEST: u64 = 4096;
const MAX_ENTRIES: usize = 16_384;
const MAX_BYTES: u64 = 64 << 20;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    #[serde(rename = "type")]
    kind: RequestKind,
    id: u64,
    path: String,
    #[serde(default)]
    optional: bool,
}

#[derive(Serialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
enum Entry {
    Directory { path: String },
    File { path: String, identity: String },
}

impl Entry {
    fn path(&self) -> &str {
        match self {
            Self::Directory { path } | Self::File { path, .. } => path,
        }
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum RequestKind {
    Measure,
}

#[derive(Serialize)]
#[serde(tag = "type", rename_all = "lowercase")]
enum Reply {
    Ready,
    Absent { id: u64 },
    Measured { id: u64, entries: Vec<Entry> },
    Error { id: u64 },
}

struct Measure<'root> {
    retain: Option<Retainer<'root>>,
    entries: Vec<Entry>,
}

impl Observer for Measure<'_> {
    fn directory(&mut self, path: &str) -> io::Result<()> {
        if let Some(retain) = &mut self.retain {
            retain.directory(path)?;
        }
        self.entries.push(Entry::Directory { path: path.into() });
        Ok(())
    }

    fn file(&mut self, path: &str, content: &mut dyn Read) -> io::Result<()> {
        let mut measured = Hashing {
            source: content,
            digest: Sha256::new(),
        };
        if let Some(retain) = &mut self.retain {
            retain.file(path, &mut measured)?;
        } else {
            io::copy(&mut measured, &mut io::sink())?;
        }
        let mut identity = String::with_capacity("sha256:".len() + 64);
        identity.push_str("sha256:");
        for byte in measured.digest.finalize() {
            write!(&mut identity, "{byte:02x}").expect("writing to a String cannot fail");
        }
        self.entries.push(Entry::File {
            path: path.into(),
            identity,
        });
        Ok(())
    }
}

struct Hashing<'a> {
    source: &'a mut dyn Read,
    digest: Sha256,
}

impl Read for Hashing<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let n = self.source.read(buf)?;
        self.digest.update(&buf[..n]);
        Ok(n)
    }
}

fn serve(
    source: Dir,
    keep: Option<Dir>,
    mut input: impl BufRead,
    mut output: impl Write,
) -> io::Result<()> {
    let mut retain = keep.as_ref().map(Retainer::new).transpose()?;
    send(&mut output, &Reply::Ready)?;
    loop {
        let mut line = Vec::new();
        if (&mut input)
            .take(MAX_REQUEST)
            .read_until(b'\n', &mut line)?
            == 0
        {
            return Ok(());
        }
        if line.pop() != Some(b'\n') || line.last() == Some(&b'\r') {
            return Err(io::Error::new(
                ErrorKind::InvalidData,
                "invalid request frame",
            ));
        }
        let Request {
            kind: RequestKind::Measure,
            id,
            path,
            optional,
        } = serde_json::from_slice(&line)?;
        let mut measure = Measure {
            retain: retain.take(),
            entries: Vec::new(),
        };
        let budget = Budget {
            entries: MAX_ENTRIES,
            bytes: MAX_BYTES,
        };
        let reply = match visit(&source, &path, optional, budget, &mut measure) {
            Ok(false) => Reply::Absent { id },
            Ok(true) => {
                measure
                    .entries
                    .sort_by(|a, b| a.path().encode_utf16().cmp(b.path().encode_utf16()));
                Reply::Measured {
                    id,
                    entries: measure.entries,
                }
            }
            Err(_) => Reply::Error { id },
        };
        send(&mut output, &reply)?;
        if keep.is_some() {
            return Ok(());
        }
    }
}

fn send(out: &mut impl Write, reply: &Reply) -> io::Result<()> {
    serde_json::to_writer(&mut *out, reply)?;
    out.write_all(b"\n")?;
    out.flush()
}

fn main() -> io::Result<()> {
    let mut args = std::env::args_os().skip(1);
    let source = Dir::open_ambient_dir(".", cap_std::ambient_authority())?;
    let keep = match (args.next(), args.next(), args.next()) {
        (None, None, None) => None,
        (Some(mode), Some(root), None) if mode == "retain" => {
            Some(Dir::open_ambient_dir(root, cap_std::ambient_authority())?)
        }
        _ => {
            return Err(io::Error::new(
                ErrorKind::InvalidInput,
                "expected no arguments or retain DIRECTORY",
            ))
        }
    };
    serve(source, keep, io::stdin().lock(), io::stdout().lock())
}
