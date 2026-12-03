//! A held-directory boundary for measuring and copying a tree.
use cap_fs_ext::{DirExt, FollowSymlinks, OpenOptionsFollowExt, OpenOptionsSyncExt};
use cap_std::fs::{Dir, File, Metadata, OpenOptions};
#[cfg(not(windows))]
use std::ffi::OsString;
use std::io::{self, ErrorKind, Read};

#[cfg(windows)]
mod windows_names;
#[cfg(windows)]
use windows_names::each_name;

#[cfg(not(windows))]
fn each_name(dir: &Dir, mut visit: impl FnMut(OsString) -> io::Result<()>) -> io::Result<()> {
    for entry in dir.entries()? {
        visit(entry?.file_name())?;
    }
    Ok(())
}

pub mod ledger_writer;

const MAX_PATH_BYTES: usize = 200;
const MAX_COMPONENT_BYTES: usize = 100;

pub struct Budget {
    pub entries: usize,
    pub bytes: u64,
}

/// The observer receives each logical path and the open file's bounded stream.
/// It may compute the digest, or write file bytes into independently held storage.
pub trait Observer {
    fn directory(&mut self, path: &str) -> io::Result<()>;
    fn file(&mut self, path: &str, content: &mut dyn Read) -> io::Result<()>;
}

/// Copy into an independently held fresh directory. The caller publishes or
/// discards the whole provisional tree after `visit` returns.
pub struct Retainer<'a> {
    root: &'a Dir,
}

impl<'a> Retainer<'a> {
    pub fn new(root: &'a Dir) -> io::Result<Self> {
        if is_indirect(&root.dir_metadata()?) {
            return Err(invalid("indirect retention directory"));
        }
        each_name(root, |_| Err(invalid("retention directory is not empty")))?;
        Ok(Self { root })
    }

    fn parent<'p>(&self, path: &'p str) -> io::Result<(Dir, &'p str)> {
        let mut parts = path.split('/').peekable();
        let mut held = self.root.try_clone()?;
        while let Some(name) = parts.next() {
            if !valid_component(name) {
                return Err(invalid("invalid retention entry"));
            }
            if parts.peek().is_none() {
                return Ok((held, name));
            }
            held = open_directory(&held, name)?;
        }
        Err(invalid("empty retention path"))
    }
}

impl Observer for Retainer<'_> {
    fn directory(&mut self, path: &str) -> io::Result<()> {
        let (parent, name) = self.parent(path)?;
        parent.create_dir(name)
    }

    fn file(&mut self, path: &str, content: &mut dyn Read) -> io::Result<()> {
        let (parent, name) = self.parent(path)?;
        let mut options = OpenOptions::new();
        options
            .write(true)
            .create_new(true)
            .follow(FollowSymlinks::No);
        let mut output = parent.open_with(name, &options)?;
        let meta = output.metadata()?;
        if is_indirect(&meta) || !meta.is_file() {
            return Err(invalid("retention entry is not a direct regular file"));
        }
        io::copy(content, &mut output)?;
        output.sync_all()
    }
}

/// Open every component beneath the trusted root without following links.
/// Returns false only when an optional declaration is absent.
pub fn visit(
    root: &Dir,
    path: &str,
    optional: bool,
    mut budget: Budget,
    observer: &mut impl Observer,
) -> io::Result<bool> {
    if is_indirect(&root.dir_metadata()?) {
        return Err(invalid("indirect output anchor"));
    }
    if path.len() > MAX_PATH_BYTES || !path.split('/').all(valid_component) {
        return Err(invalid("invalid output directory"));
    }
    let mut held = root.try_clone()?;
    for component in path.split('/') {
        match held.symlink_metadata(component) {
            Err(err) if optional && err.kind() == ErrorKind::NotFound => return Ok(false),
            Err(err) => return Err(err),
            Ok(meta) if is_indirect(&meta) || !meta.is_dir() => {
                return Err(invalid("output component is not a direct directory"));
            }
            Ok(_) => held = open_directory(&held, component)?,
        }
    }
    walk(&held, "", &mut budget, observer)?;
    Ok(true)
}

fn walk(
    directory: &Dir,
    parent: &str,
    budget: &mut Budget,
    observer: &mut impl Observer,
) -> io::Result<()> {
    each_name(directory, |item| {
        budget.entries = budget
            .entries
            .checked_sub(1)
            .ok_or_else(|| invalid("entry limit"))?;
        let name = item
            .into_string()
            .map_err(|_| invalid("invalid file name"))?;
        if !valid_component(&name) {
            return Err(invalid("invalid output entry"));
        }
        let path = if parent.is_empty() {
            name.clone()
        } else {
            format!("{parent}/{name}")
        };
        if path.len() > MAX_PATH_BYTES {
            return Err(invalid("path limit"));
        }
        let meta = directory.symlink_metadata(&name)?;
        if is_indirect(&meta) {
            return Err(invalid("indirect output entry"));
        }
        if meta.is_dir() {
            let child = open_directory(directory, &name)?;
            observer.directory(&path)?;
            walk(&child, &path, budget, observer)?;
        } else if meta.is_file() {
            visit_file(open_file(directory, &name)?, &path, budget, observer)?;
        } else {
            return Err(invalid("unsupported output entry"));
        }
        Ok(())
    })
}

fn open_directory(parent: &Dir, name: &str) -> io::Result<Dir> {
    let held = parent.open_dir_nofollow(name)?;
    let meta = held.dir_metadata()?;
    if is_indirect(&meta) || !meta.is_dir() {
        return Err(invalid("output entry is not a direct directory"));
    }
    Ok(held)
}

fn open_file(parent: &Dir, name: &str) -> io::Result<File> {
    let mut options = OpenOptions::new();
    options.read(true).follow(FollowSymlinks::No).nonblock(true);
    let held = parent.open_with(name, &options)?;
    let meta = held.metadata()?;
    if is_indirect(&meta) || !meta.is_file() {
        return Err(invalid("output entry is not a direct regular file"));
    }
    Ok(held)
}

fn visit_file(
    file: File,
    path: &str,
    budget: &mut Budget,
    observer: &mut impl Observer,
) -> io::Result<()> {
    let size = file.metadata()?.len();
    if size > budget.bytes {
        return Err(invalid("byte limit"));
    }
    let mut content = file.take(size);
    observer.file(path, &mut content)?;
    if content.limit() != 0 || content.into_inner().read(&mut [0])? != 0 {
        return Err(invalid("output changed length while reading"));
    }
    budget.bytes -= size;
    Ok(())
}

fn is_indirect(meta: &Metadata) -> bool {
    #[cfg(windows)]
    {
        use cap_fs_ext::OsMetadataExt;
        const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
        if meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
            return true;
        }
    }
    meta.file_type().is_symlink()
}

fn valid_component(name: &str) -> bool {
    if name.is_empty()
        || name.len() > MAX_COMPONENT_BYTES
        || name.starts_with(' ')
        || name == "."
        || name == ".."
        || name.ends_with(['.', ' '])
        || name.chars().any(|c| {
            matches!(
                c,
                '\0'..='\x1f' | '\x7f' | '/' | '\\' | ':' | '<' | '>' | '"' | '|' | '?' | '*'
            )
        })
    {
        return false;
    }
    // Reject Windows device aliases before performing any filesystem lookup.
    let stem = name
        .split('.')
        .next()
        .unwrap_or_default()
        .to_ascii_uppercase();
    match stem.as_str() {
        "CON" | "PRN" | "AUX" | "NUL" => false,
        _ => !["COM", "LPT"].into_iter().any(|prefix| {
            stem.strip_prefix(prefix).is_some_and(|number| {
                matches!(
                    number,
                    "0" | "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³"
                )
            })
        }),
    }
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(ErrorKind::InvalidData, message)
}
