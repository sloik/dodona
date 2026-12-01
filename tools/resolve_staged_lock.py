"""Generate a draft lock from exact, staged releases (decision 0008).

    python tools/resolve_staged_lock.py RELEASES.json LOCK.json
    python tools/resolve_staged_lock.py --preserve PREVIOUS.json RELEASES.json LOCK.json

Release directories are relative to RELEASES.json. The caller supplies the
publisher's SHA-256 for each release. The helper runs offline and opens
release files as data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import canonical  # noqa: E402
import host  # noqa: E402
import pathcheck  # noqa: E402
import tooltree  # noqa: E402


PLATFORM = {
    "os": ("linux", "macos", "windows"),
    "arch": ("aarch64", "x86_64"),
    "libc": ("gnu", "musl"),
    "emulated_on": ("aarch64", "x86_64"),
}


def has_fields(value, *fields: str) -> bool:
    return isinstance(value, dict) and value.keys() == set(fields)


def platform_key(platform) -> tuple[str, ...]:
    if (not isinstance(platform, dict) or not {"os", "arch"} <= platform.keys()
            or any(field not in PLATFORM or value not in PLATFORM[field] for field, value in platform.items())):
        raise host.Refused("bad-source: expected an exact platform")
    if platform.get("emulated_on") == platform["arch"]:
        raise host.Refused("bad-source: emulated_on must name a different architecture")
    return tuple(platform.get(field, "") for field in PLATFORM)


def portable_path(value) -> bool:
    return isinstance(value, str) and pathcheck.check(value.encode("utf-8")) is None


def release_source(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        address = urlsplit(value)
        return address.scheme == "https" and bool(address.hostname and address.path) and address.username is None
    except ValueError:
        return False


def published_identity(upstream) -> str:
    if not has_fields(upstream, "source", "published_digest") or not release_source(upstream["source"]):
        raise host.Refused("bad-source: expected an HTTPS release and its published digest")
    expected = upstream["published_digest"]
    if not isinstance(expected, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", expected):
        raise host.Refused("bad-source: expected a published SHA-256 identity")
    return expected


def is_reparse_point(details: os.stat_result) -> bool:
    return bool(getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def same_file(first: Path, second: Path) -> bool:
    """Compare existing filesystem objects, allowing a new output path."""
    try:
        return first.samefile(second)
    except FileNotFoundError:
        return False


def plain_directory(root: Path, tree: str) -> Path:
    directory = root
    for part in tree.split("/"):
        directory /= part
        details = directory.lstat()
        if not stat.S_ISDIR(details.st_mode) or is_reparse_point(details):
            raise host.Refused(f"not-a-plain-directory: {tree}")
    return directory


def zip_listing(release: ZipFile, prefix: str, programs: set[str]) -> dict[str, dict]:
    entries = {}
    names = set()
    head = prefix + "/" if prefix else ""
    for member in release.infolist():
        directory = member.is_dir()
        name = member.orig_filename.removesuffix("/") if directory else member.orig_filename
        if directory and prefix and name == prefix:
            relative = ""
        else:
            if not name.startswith(head):
                raise host.Refused("outside-archive-root")
            relative = name[len(head):]
            if not portable_path(relative):
                raise host.Refused("bad-archive-path")
        if relative in names:
            raise host.Refused("repeated-archive-path")
        names.add(relative)
        mode = stat.S_IFMT(member.external_attr >> 16)
        expected_type = stat.S_IFDIR if directory else stat.S_IFREG
        if member.create_system == 3 and mode not in (0, expected_type):
            raise host.Refused("unsupported-archive-member")
        if directory:
            continue
        with release.open(member) as content:
            identity = "sha256:" + hashlib.file_digest(content, "sha256").hexdigest()
        entries[relative] = {"path": relative, "kind": "program" if relative in programs else "file", "identity": identity}
    if not programs <= entries.keys():
        raise host.Refused("missing-archive-program")
    return entries


def staged_archive_listing(root: Path, tree: str, programs: set[str]) -> dict[str, dict]:
    directory = plain_directory(root, tree)
    entries = {}
    paths = []
    pending = [directory]
    while pending:
        for child in pending.pop().iterdir():
            relative = child.relative_to(directory).as_posix()
            details = child.lstat()
            if not portable_path(relative) or is_reparse_point(details):
                raise host.Refused("bad-output-directory")
            paths.append(relative)
            if stat.S_ISDIR(details.st_mode):
                pending.append(child)
                continue
            if not stat.S_ISREG(details.st_mode):
                raise host.Refused("bad-output-directory")
            program = relative in programs
            if os.name != "nt" and bool(details.st_mode & stat.S_IXUSR) != program:
                raise host.Refused("staged-program-mismatch")
            with child.open("rb") as stream:
                identity = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
            entries[relative] = {"path": relative, "kind": "program" if program else "file", "identity": identity}
    if pathcheck.collisions(paths):
        raise host.Refused("bad-output-directory")
    return entries


def tar_program_identity(source, name: str) -> str:
    identity = None
    try:
        with tarfile.open(fileobj=source, mode="r|*") as archive:
            for member in archive:
                if member.name != name:
                    continue
                if identity is not None:
                    raise host.Refused("repeated-archive-member")
                if (member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
                        or member.sparse is not None or not member.mode & stat.S_IXUSR):
                    raise host.Refused("not-a-regular-archive-program")
                program = archive.extractfile(member)
                if program is None:
                    raise host.Refused("not-a-regular-archive-program")
                with program:
                    identity = "sha256:" + hashlib.file_digest(program, "sha256").hexdigest()
    except (tarfile.TarError, EOFError) as err:
        raise host.Refused("invalid-publisher-tar") from err
    if identity is None:
        raise host.Refused("missing-archive-member")
    return identity


def verify_archive(root: Path, pin: dict, destination: Path | None) -> dict:
    archive = pin["archive"]
    entry = pin["entry"]
    if has_fields(archive, "path", "member"):
        member = archive["member"]
        if not portable_path(member):
            raise host.Refused("bad-source: expected an exact TAR member path")
        kind = "TAR"
        program_set = {entry}
    elif has_fields(archive, "path", "root", "programs"):
        member = None
        prefix, programs = archive["root"], archive["programs"]
        if ((prefix != "" and not portable_path(prefix)) or not isinstance(programs, list)
                or not all(portable_path(name) for name in programs) or len(set(programs)) != len(programs)
                or entry not in programs):
            raise host.Refused("bad-source: expected an archive root and executable entry paths")
        kind = "ZIP"
        program_set = set(programs)
    else:
        raise host.Refused("bad-source: expected a ZIP tree or an exact TAR member")
    if not portable_path(archive["path"]):
        raise host.Refused("bad-source: expected a relative publisher archive path")
    parent, _, name = archive["path"].rpartition("/")
    path = (plain_directory(root, parent) if parent else root) / name
    details = path.lstat()
    if not stat.S_ISREG(details.st_mode) or is_reparse_point(details):
        raise host.Refused("not-a-plain-archive")
    if destination is not None and same_file(path, destination):
        raise host.Refused("output-is-archive")

    expected = pin["upstream"]["published_digest"]
    with path.open("rb") as source:
        if "sha256:" + hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise host.Refused(f"published-digest-mismatch: {kind}")
        source.seek(0)
        if member is not None:
            archived = {entry: {"path": entry, "kind": "program", "identity": tar_program_identity(source, member)}}
        else:
            with ZipFile(source) as release:
                archived = zip_listing(release, prefix, program_set)
        source.seek(0)
        if "sha256:" + hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise host.Refused(f"published-digest-mismatch: {kind} changed while reading")
    if archived != staged_archive_listing(root, pin["tree"], program_set):
        raise host.Refused("staged-tree-mismatch")
    archive_fields = {"archive_member": member} if member is not None else {"programs": canonical.sort_set(program_set)}
    return {"platform": pin["platform"], "digest": tooltree.digest(list(archived.values())),
            "entry": entry, "upstream": pin["upstream"], **archive_fields}


def measured_pin(root: Path, pin, destination: Path | None = None) -> dict:
    direct = has_fields(pin, "platform", "tree", "entry", "upstream")
    archived = has_fields(pin, "platform", "tree", "entry", "upstream", "archive")
    if not (direct or archived):
        raise host.Refused("bad-source: expected a staged platform pin")
    platform_key(pin["platform"])
    tree, entry, upstream = pin["tree"], pin["entry"], pin["upstream"]
    if not portable_path(tree) or not portable_path(entry) or (direct and "/" in entry):
        raise host.Refused("bad-source: expected a relative tree and program path")
    expected = published_identity(upstream)

    directory = plain_directory(root, tree)
    if destination is not None and any(same_file(directory, path) for path in (destination, *destination.parents)):
        raise host.Refused(f"output-in-staged-tree: {tree}")
    if archived:
        return verify_archive(root, pin, destination)
    if [item.name for item in directory.iterdir()] != [entry]:
        raise host.Refused(f"unexpected-tree-contents: {tree}")
    artifact = directory / entry
    details = artifact.lstat()
    mode = details.st_mode
    if not stat.S_ISREG(mode) or is_reparse_point(details) or (os.name != "nt" and not mode & stat.S_IXUSR):
        raise host.Refused(f"not-a-program: {tree}/{entry}")
    with artifact.open("rb") as content:
        actual = "sha256:" + hashlib.file_digest(content, "sha256").hexdigest()
    if actual != expected:
        raise host.Refused(f"published-digest-mismatch: {tree}/{entry}")
    digest = tooltree.digest([{"path": entry, "kind": "program", "identity": actual}])
    return {"platform": pin["platform"], "digest": digest, "entry": entry, "upstream": upstream}


def requirements_of(name: str, entries: dict, direct: dict) -> list[str]:
    seen = set()
    pending = list(direct[name])
    while pending:
        requirement = pending.pop()
        if requirement == name:
            raise host.Refused(f"cyclic-requirement: {name}")
        if requirement in seen:
            continue
        if requirement not in entries or entries[requirement]["kind"] != "tool":
            raise host.Refused(f"missing-requirement: {name} requires tool {requirement!r}")
        seen.add(requirement)
        pending.extend(direct[requirement])
    return sorted(seen, key=lambda key: key.encode("utf-8"))


def resolve(source, root: Path, destination: Path) -> dict:
    if not has_fields(source, "entries") or not isinstance(source["entries"], list):
        raise host.Refused("bad-source: expected a list of release entries")
    entries = {}
    direct = {}
    platforms = {}
    for record in source["entries"]:
        if not has_fields(record, "kind", "name", "version", "requires", "platforms"):
            raise host.Refused("bad-source: expected kind, name, version, requires and platforms")
        kind, name, version = record["kind"], record["name"], record["version"]
        required, declared = record["requires"], record["platforms"]
        if (kind not in ("provider", "tool") or not isinstance(name, str) or not name
                or not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version)
                or not isinstance(required, list) or not all(isinstance(item, str) and item for item in required)
                or not isinstance(declared, list) or not declared):
            raise host.Refused("bad-source: invalid release entry")
        if name in entries or len(set(required)) != len(required):
            raise host.Refused(f"bad-source: repeated name or direct requirement for {name!r}")
        coverage = {}
        for pin in declared:
            measured = measured_pin(root, pin, destination)
            platform = platform_key(measured["platform"])
            if platform in coverage:
                raise host.Refused(f"duplicate-platform: {name!r} {measured['platform']}")
            coverage[platform] = measured
        entries[name] = {"kind": kind, "name": name, "version": version,
                         "platforms": [coverage[key] for key in sorted(coverage)]}
        direct[name] = required
        platforms[name] = coverage.keys()

    order = sorted(entries, key=lambda name: (entries[name]["kind"], name.encode("utf-8")))
    for name in order:
        needed = requirements_of(name, entries, direct)
        for requirement in needed:
            if not platforms[name] <= platforms[requirement]:
                raise host.Refused(f"missing-platform: {requirement!r} cannot serve every platform of {name!r}")
        entries[name]["requires"] = [{"name": required, "version": entries[required]["version"]} for required in needed]
    return {"lock": "0.2", "entries": [entries[name] for name in order]}


def preserve_platforms(previous, candidate: dict) -> None:
    """Require every entry and exact platform pin of the staged predecessor."""
    if not has_fields(previous, "lock", "entries") or previous["lock"] != "0.2" or not isinstance(previous["entries"], list):
        raise host.Refused("bad-baseline: expected a generated staged lock")
    by_name = {(entry["kind"], entry["name"]): entry for entry in candidate["entries"]}
    old_entries = set()
    for entry in previous["entries"]:
        if (not has_fields(entry, "kind", "name", "version", "requires", "platforms")
                or entry["kind"] not in ("provider", "tool") or not isinstance(entry["name"], str)
                or not isinstance(entry["platforms"], list) or not entry["platforms"]):
            raise host.Refused("bad-baseline: expected an exact lock entry")
        name = (entry["kind"], entry["name"])
        if name in old_entries:
            raise host.Refused("bad-baseline: repeated lock entry")
        old_entries.add(name)
        replacement = by_name.get(name)
        if replacement is None or any(entry[field] != replacement[field] for field in ("version", "requires")):
            raise host.Refused(f"previous-entry-changed: {entry['name']}")
        old_platforms = set()
        for pin in entry["platforms"]:
            if pin not in replacement["platforms"]:
                raise host.Refused(f"previous-pin-changed: {entry['name']}")
            platform = platform_key(pin["platform"])
            if platform in old_platforms:
                raise host.Refused("bad-baseline: repeated platform")
            old_platforms.add(platform)


def publish(destination: Path, lock: dict) -> None:
    encoded = (json.dumps(lock, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=f".{destination.name}.", delete=False) as output:
            temporary = Path(output.name)
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, destination)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--preserve", type=Path, help="a previously generated lock whose entries this extension retains")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    asked = parser.parse_args()
    try:
        source = asked.source.resolve(strict=True)
        destination = asked.output.resolve()
        if same_file(source, destination):
            raise host.Refused("output-is-source")
        lock = resolve(host.strict_load(source.read_bytes()), source.parent, destination)
        if asked.preserve is not None:
            predecessor = asked.preserve.resolve(strict=True)
            if same_file(predecessor, destination):
                raise host.Refused("output-is-preserved-lock")
            preserve_platforms(host.strict_load(predecessor.read_bytes()), lock)
        publish(asked.output, lock)
    except (host.Refused, tooltree.Unusable, BadZipFile, OSError, ValueError, RuntimeError) as err:
        print(f"refused: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
