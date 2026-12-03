//! Serve a single recoverable append beneath the current project directory.
use cap_std::{ambient_authority, fs::Dir};
use dodona_output_reader::ledger_writer::serve;
use std::io;

fn main() -> io::Result<()> {
    let root = Dir::open_ambient_dir(".", ambient_authority())?;
    serve(&root, &mut io::stdin().lock(), &mut io::stdout().lock())
}
