"""Backup and restore Falcon's local data volume without following symlinks."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tarfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


def _digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def backup(source: Path, archive: Path) -> dict:
    source = source.resolve(strict=True)
    if not source.is_dir():
        raise ValueError("Source must be a directory")
    manifest = archive.with_suffix(archive.suffix + ".json")
    temporary = archive.with_suffix(archive.suffix + ".partial")
    if any(path.exists() for path in (archive, manifest, temporary)):
        raise FileExistsError("Archive, manifest, or partial backup already exists")
    archive.parent.mkdir(parents=True, exist_ok=True)
    entries = sorted(source.rglob("*"))
    if any(path.is_symlink() or not (path.is_file() or path.is_dir()) for path in entries):
        raise ValueError("Local data contains a symlink or unsupported file type")
    try:
        with tarfile.open(temporary, "w:gz") as output:
            for path in entries:
                output.add(path, arcname=path.relative_to(source).as_posix(), recursive=False)
        record = {"format": "falcon-local-data-tar-gzip", "created_at": datetime.now(timezone.utc).isoformat(),
                  "entries": len(entries), "bytes": temporary.stat().st_size, "sha256": _digest(temporary)}
        os.replace(temporary, archive)
        manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
        return record
    finally:
        temporary.unlink(missing_ok=True)


def verify(archive: Path) -> dict:
    record = json.loads(archive.with_suffix(archive.suffix + ".json").read_text(encoding="utf-8"))
    if record.get("format") != "falcon-local-data-tar-gzip" or record.get("bytes") != archive.stat().st_size or record.get("sha256") != _digest(archive):
        raise ValueError("Local data archive does not match its manifest")
    with tarfile.open(archive, "r:gz") as source:
        members = source.getmembers()
        for member in members:
            path = PurePosixPath(member.name)
            if (path.is_absolute() or not path.parts
                    or any(part in (".", "..") or ":" in part or "\\" in part for part in path.parts)
                    or not (member.isfile() or member.isdir())):
                raise ValueError("Archive contains an unsafe entry")
        if len(members) != record.get("entries"):
            raise ValueError("Archive entry count does not match manifest")
    return record


def restore(archive: Path, destination: Path, *, confirm_empty: bool = False) -> None:
    if not confirm_empty:
        raise ValueError("Restore requires explicit --confirm-empty")
    verify(archive)
    if destination.exists() and (destination.is_symlink() or not destination.is_dir() or any(destination.iterdir())):
        raise FileExistsError("Restore destination must be an empty directory")
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as source:
        for member in source:
            target = destination.joinpath(*PurePosixPath(member.name).parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.extractfile(member) as input_stream, target.open("xb") as output_stream:
                    for block in iter(lambda: input_stream.read(1024 * 1024), b""):
                        output_stream.write(block)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("backup", "verify", "restore"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("--data-root", type=Path, default=Path("data"))
    parser.add_argument("--confirm-empty", action="store_true")
    args = parser.parse_args()
    if args.action == "backup":
        backup(args.data_root, args.archive)
    elif args.action == "verify":
        verify(args.archive)
    else:
        restore(args.archive, args.data_root, confirm_empty=args.confirm_empty)
    print(f"{args.action} completed")


if __name__ == "__main__":
    main()
