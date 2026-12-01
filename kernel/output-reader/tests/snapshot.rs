use cap_fs_ext::DirExt;
use cap_std::fs::Dir;
use dodona_output_reader::{visit, Budget, Observer, Retainer};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::{self, Read};
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> io::Result<Self> {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let path = std::env::temp_dir().join(format!(
            "dodona-held-output-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path)?;
        let fixture = Self(path);
        fs::create_dir_all(fixture.0.join("result/sub/empty"))?;
        fs::write(fixture.0.join("result/sub/text"), b"ordinary\n")?;
        fs::write(fixture.0.join("result/zero"), [])?;
        Ok(fixture)
    }

    fn root(&self) -> io::Result<Dir> {
        Dir::open_ambient_dir(&self.0, cap_std::ambient_authority())
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[derive(Default)]
struct Captured {
    dirs: BTreeSet<String>,
    files: BTreeMap<String, Vec<u8>>,
}

impl Observer for Captured {
    fn directory(&mut self, path: &str) -> io::Result<()> {
        self.dirs.insert(path.to_owned());
        Ok(())
    }

    fn file(&mut self, path: &str, content: &mut dyn Read) -> io::Result<()> {
        let mut bytes = Vec::new();
        content.read_to_end(&mut bytes)?;
        self.files.insert(path.to_owned(), bytes);
        Ok(())
    }
}

fn budget() -> Budget {
    Budget {
        entries: 4,
        bytes: 9,
    }
}

#[test]
fn holds_open_nested_directories_and_regular_files() -> io::Result<()> {
    let fixture = Fixture::new()?;
    let mut captured = Captured::default();
    assert!(visit(
        &fixture.root()?,
        "result",
        false,
        budget(),
        &mut captured
    )?);
    assert_eq!(
        captured.dirs,
        BTreeSet::from(["sub".into(), "sub/empty".into()])
    );
    assert_eq!(
        captured.files,
        BTreeMap::from([
            ("sub/text".into(), b"ordinary\n".to_vec()),
            ("zero".into(), Vec::new()),
        ])
    );
    Ok(())
}

#[test]
fn distinguishes_optional_absence_from_an_invalid_existing_output() -> io::Result<()> {
    let fixture = Fixture::new()?;
    let root = fixture.root()?;
    let mut captured = Captured::default();
    assert!(!visit(
        &root,
        "result/absent",
        true,
        budget(),
        &mut captured
    )?);
    for path in ["result/absent", "result/zero"] {
        assert!(visit(&root, path, false, budget(), &mut captured).is_err());
    }
    for path in ["result/zero", "result/../absent", "/result", "result/sub."] {
        assert!(visit(&root, path, true, budget(), &mut captured).is_err());
    }
    assert!(captured.dirs.is_empty() && captured.files.is_empty());
    Ok(())
}

#[test]
fn refuses_before_delivering_file_content_over_budget() -> io::Result<()> {
    let fixture = Fixture::new()?;
    let root = fixture.root()?;
    let mut captured = Captured::default();
    let too_small = Budget {
        bytes: 8,
        ..budget()
    };
    assert!(visit(&root, "result/sub", false, too_small, &mut captured).is_err());
    assert!(captured.files.is_empty());
    let zero_entries = Budget {
        entries: 0,
        ..budget()
    };
    assert!(visit(
        &root,
        "result",
        false,
        zero_entries,
        &mut Captured::default()
    )
    .is_err());
    Ok(())
}

#[cfg(unix)]
#[test]
fn refuses_static_links_as_components_and_as_entries() -> io::Result<()> {
    use std::os::unix::fs::symlink;
    let fixture = Fixture::new()?;
    let root = fixture.root()?;
    symlink("result", fixture.0.join("alias"))?;
    symlink("unknown", fixture.0.join("dangling"))?;
    symlink("sub/text", fixture.0.join("result/linked-file"))?;
    symlink("../sub", fixture.0.join("result/sub/nested-link"))?;
    for path in [
        "alias",
        "alias/sub",
        "dangling",
        "result/linked-file",
        "result/sub/nested-link",
        "result",
    ] {
        let mut captured = Captured::default();
        assert!(visit(
            &root,
            path,
            true,
            Budget {
                entries: 20,
                ..budget()
            },
            &mut captured
        )
        .is_err());
        assert!(!captured.files.keys().any(|name| name.contains("link")));
    }
    Ok(())
}

#[test]
fn copies_exact_bytes_and_empty_directories_into_a_held_destination() -> io::Result<()> {
    let fixture = Fixture::new()?;
    let root = fixture.root()?;
    root.create_dir("kept")?;
    let kept = root.open_dir_nofollow("kept")?;
    assert!(visit(
        &root,
        "result",
        false,
        budget(),
        &mut Retainer::new(&kept)?
    )?);
    assert!(Retainer::new(&kept).is_err());
    let mut captured = Captured::default();
    assert!(visit(&root, "kept", false, budget(), &mut captured)?);
    assert_eq!(
        captured.dirs,
        BTreeSet::from(["sub".into(), "sub/empty".into()])
    );
    assert_eq!(
        captured.files,
        BTreeMap::from([
            ("sub/text".into(), b"ordinary\n".to_vec()),
            ("zero".into(), Vec::new()),
        ])
    );
    Ok(())
}

#[test]
fn transport_binds_roots_then_retains_and_measures_output() -> io::Result<()> {
    use serde_json::{json, Value};
    use std::io::{BufRead, BufReader, Write};
    use std::process::{Command, Stdio};

    fn read_message(reader: &mut impl BufRead) -> io::Result<Value> {
        let mut line = String::new();
        if reader.read_line(&mut line)? == 0 {
            return Err(io::Error::other(
                "backend exited before returning its result",
            ));
        }
        Ok(serde_json::from_str(&line)?)
    }

    let fixture = Fixture::new()?;
    let kept = fixture.0.join("kept");
    fs::create_dir(&kept)?;
    let command = env!("CARGO_BIN_EXE_dodona-output-reader");
    let mut observer = Command::new(command)
        .current_dir(&fixture.0)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let mut observed = BufReader::new(observer.stdout.take().expect("piped output"));
    assert_eq!(read_message(&mut observed)?, json!({"type": "ready"}));

    let mut retainer = Command::new(command)
        .arg("retain")
        .arg(&kept)
        .current_dir(&fixture.0)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let mut response = BufReader::new(retainer.stdout.take().expect("piped output"));
    assert_eq!(read_message(&mut response)?, json!({"type": "ready"}));
    // The ordinary producer runs only after both backends have acknowledged their roots.
    let bytes = b"produced after ready\n";
    fs::write(fixture.0.join("result/sub/text"), bytes)?;
    writeln!(
        retainer.stdin.take().expect("piped input"),
        "{}",
        json!({"type": "measure", "id": 1, "path": "result"})
    )?;
    let result = read_message(&mut response)?;
    assert!(retainer.wait()?.success());
    assert_eq!(
        result,
        json!({"type": "measured", "id": 1, "entries": [
            {"kind": "directory", "path": "sub"},
            {"kind": "directory", "path": "sub/empty"},
            {"kind": "file", "path": "sub/text", "identity": "sha256:b7aed06049e28a8d42f154365ac1edf2a91975cbc7ac30e2a3071510621df742"},
            {"kind": "file", "path": "zero", "identity": "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},
        ]})
    );
    let mut request = observer.stdin.take().expect("piped input");
    writeln!(
        request,
        "{}",
        json!({"type": "measure", "id": 1, "path": "kept"})
    )?;
    assert_eq!(read_message(&mut observed)?, result);
    fs::write(kept.join("sub/text"), b"ordinary local edit\n")?;
    writeln!(
        request,
        "{}",
        json!({"type": "measure", "id": 2, "path": "kept"})
    )?;
    let changed = read_message(&mut observed)?;
    assert_eq!(changed["type"], "measured");
    assert_eq!(changed["id"], 2);
    assert_ne!(changed["entries"], result["entries"]);
    writeln!(
        request,
        "{}",
        json!({"type": "measure", "id": 3, "path": "missing", "optional": true})
    )?;
    assert_eq!(
        read_message(&mut observed)?,
        json!({"type": "absent", "id": 3})
    );
    writeln!(
        request,
        "{}",
        json!({"type": "measure", "id": 4, "path": "missing"})
    )?;
    assert_eq!(
        read_message(&mut observed)?,
        json!({"type": "error", "id": 4})
    );
    drop(request);
    assert!(observer.wait()?.success());
    Ok(())
}
