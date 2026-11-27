#!/usr/bin/env python3
"""dotmgr - keep your dotfiles in one repository and symlink them into place.

A manifest (JSON) maps a source file inside your dotfiles repository to the
target path in your home directory. dotmgr creates the symlinks, backs up
whatever was there before, and can undo the whole thing again.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

__version__ = "1.0.0"

DEFAULT_MANIFEST = Path.home() / ".config" / "dotmgr" / "manifest.json"


def load_manifest(path: Path) -> Dict[str, object]:
    """Load the manifest, returning an empty one when the file does not exist."""
    if not path.exists():
        return {"version": 1, "entries": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    entries = data.setdefault("entries", [])
    if not isinstance(entries, list):
        raise ValueError(f"{path}: 'entries' must be a list")
    return data


def save_manifest(path: Path, data: Dict[str, object]) -> None:
    """Write the manifest, creating its parent directory if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def add_entry(data: Dict[str, object], source: str, target: str) -> Dict[str, str]:
    """Add one source -> target pair to the manifest data."""
    entry = {
        "source": str(Path(source).expanduser().resolve()),
        "target": str(Path(target).expanduser().resolve()),
    }
    for existing in data["entries"]:  # type: ignore[index]
        if existing["target"] == entry["target"]:
            raise ValueError(f"target is already tracked: {entry['target']}")
        if existing["source"] == entry["source"]:
            raise ValueError(f"source is already tracked: {entry['source']}")
    data["entries"].append(entry)  # type: ignore[index]
    return entry


def remove_entry(data: Dict[str, object], target: str) -> Optional[Dict[str, str]]:
    """Remove the entry for *target* and return it, or None when untracked."""
    resolved = str(Path(target).expanduser().resolve())
    entries = data["entries"]  # type: ignore[index]
    for index, entry in enumerate(entries):
        if entry["target"] == resolved:
            return entries.pop(index)
    return None


def entry_state(entry: Dict[str, str]) -> str:
    """Describe the current state of one manifest entry."""
    source = Path(entry["source"])
    target = Path(entry["target"])
    if target.is_symlink():
        try:
            return "linked" if target.resolve() == source.resolve() else "wrong-link"
        except OSError:
            return "wrong-link"
    if target.exists():
        return "conflict"
    return "missing"


def backup_path(target: Path, now: Optional[float] = None) -> Path:
    """Return a free backup path next to *target*."""
    stamp = int(time.time() if now is None else now)
    candidate = target.with_name(f"{target.name}.bak.{stamp}")
    counter = 1
    while candidate.exists() or candidate.is_symlink():
        candidate = target.with_name(f"{target.name}.bak.{stamp}.{counter}")
        counter += 1
    return candidate


def link_entry(entry: Dict[str, str], dry_run: bool = False,
               now: Optional[float] = None) -> str:
    """Create the symlink for one entry. Returns what happened."""
    source = Path(entry["source"])
    target = Path(entry["target"])
    if not source.exists():
        return "source-missing"

    state = entry_state(entry)
    if state == "linked":
        return "already-linked"

    if state in {"conflict", "wrong-link"}:
        if target.is_symlink():
            backup = None
        else:
            backup = backup_path(target, now=now)
        if dry_run:
            return "would-back-up-and-link"
        if backup is None:
            target.unlink()
        else:
            target.rename(backup)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source)
        return "backed-up-and-linked"

    if dry_run:
        return "would-link"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.symlink_to(source)
    return "linked"


def unlink_entry(entry: Dict[str, str], dry_run: bool = False) -> str:
    """Remove the symlink for one entry. Returns what happened."""
    target = Path(entry["target"])
    state = entry_state(entry)
    if state == "missing":
        return "not-linked"
    if state == "conflict":
        return "skipped-conflict"
    if dry_run:
        return "would-unlink"
    target.unlink()
    return "unlinked"


def status_rows(data: Dict[str, object]) -> List[Dict[str, str]]:
    """Return one row per entry with its state."""
    rows = []
    for entry in data["entries"]:  # type: ignore[index]
        rows.append({
            "source": entry["source"],
            "target": entry["target"],
            "state": entry_state(entry),
        })
    return rows


def format_table(rows: List[Dict[str, str]]) -> str:
    """Render status rows as a simple aligned table."""
    if not rows:
        return "no entries tracked"
    headers = ("STATE", "TARGET", "SOURCE")
    body = [(row["state"], row["target"], row["source"]) for row in rows]
    widths = [max(len(headers[i]), *(len(row[i]) for row in body)) for i in range(3)]
    lines = ["  ".join(headers[i].ljust(widths[i]) for i in range(3))]
    lines.append("  ".join("-" * widths[i] for i in range(3)))
    for row in body:
        lines.append("  ".join(row[i].ljust(widths[i]) for i in range(3)))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dotmgr",
        description="Symlink dotfiles from a repository into your home directory.",
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST,
                        help=f"manifest path (default: {DEFAULT_MANIFEST})")
    parser.add_argument("--version", action="version", version=f"dotmgr {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="track a new source/target pair")
    add.add_argument("source")
    add.add_argument("target")

    remove = sub.add_parser("remove", help="stop tracking a target")
    remove.add_argument("target")

    for name, help_text in (("link", "create the symlinks"), ("unlink", "remove the symlinks")):
        sub.add_parser(name, help=help_text).add_argument(
            "--dry-run", action="store_true", help="show what would change, change nothing")

    sub.add_parser("status", help="show the state of every tracked file")
    sub.add_parser("list", help="print tracked source and target paths")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    manifest_path = args.manifest.expanduser()
    try:
        data = load_manifest(manifest_path)
    except ValueError as exc:
        print(f"dotmgr: {exc}", file=sys.stderr)
        return 2

    if args.command == "add":
        try:
            entry = add_entry(data, args.source, args.target)
        except ValueError as exc:
            print(f"dotmgr: {exc}", file=sys.stderr)
            return 2
        save_manifest(manifest_path, data)
        print(f"tracked {entry['source']} -> {entry['target']}")
        return 0

    if args.command == "remove":
        entry = remove_entry(data, args.target)
        if entry is None:
            print(f"dotmgr: not tracked: {args.target}", file=sys.stderr)
            return 1
        save_manifest(manifest_path, data)
        print(f"stopped tracking {entry['target']}")
        return 0

    if args.command == "link":
        failures = 0
        for entry in data["entries"]:  # type: ignore[index]
            result = link_entry(entry, dry_run=args.dry_run)
            print(f"{result:22} {entry['target']}")
            if result == "source-missing":
                failures += 1
        return 1 if failures else 0

    if args.command == "unlink":
        for entry in data["entries"]:  # type: ignore[index]
            print(f"{unlink_entry(entry, dry_run=args.dry_run):22} {entry['target']}")
        return 0

    if args.command == "status":
        print(format_table(status_rows(data)))
        return 0

    if args.command == "list":
        for entry in data["entries"]:  # type: ignore[index]
            print(f"{entry['source']} -> {entry['target']}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
