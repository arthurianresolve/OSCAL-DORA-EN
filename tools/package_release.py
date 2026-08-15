#!/usr/bin/env python3
"""Create a deterministic release archive and an internal provenance record."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
TOP_LEVEL_FILES = (
    ".editorconfig",
    ".gitattributes",
    ".gitignore",
    "build.ps1",
    "CONTRIBUTING.md",
    "LICENSE",
    "NOTICE.md",
    "oscal.lock.json",
    "pyproject.toml",
    "README.md",
    "requirements-dev.in",
    "requirements-dev.lock",
    "SECURITY.md",
)
PACKAGE_ROOTS = tuple(
    ROOT / name
    for name in (
        ".github",
        "components",
        "docs",
        "examples",
        "legal",
        "mappings",
        "native-artifacts",
        "profiles",
        "release",
        "rules",
        "src",
        "tests",
        "tools",
    )
)
PRERELEASE_IDENTIFIER = r"(?:0|[1-9][0-9]*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
SEMVER = re.compile(
    r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    rf"(?:-{PRERELEASE_IDENTIFIER}(?:\.{PRERELEASE_IDENTIFIER})*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git_state() -> tuple[str, bool]:
    process = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True
    )
    if process.returncode:
        raise RuntimeError(process.stderr.strip() or "cannot determine git commit")
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    if status.returncode:
        raise RuntimeError(status.stderr.strip() or "cannot determine git worktree state")
    return process.stdout.strip(), bool(status.stdout.strip())


def input_files() -> list[Path]:
    paths = [ROOT / name for name in TOP_LEVEL_FILES]
    release = ROOT / "release"
    if not (release / "manifest.json").is_file():
        raise RuntimeError("release tree is missing; run `python tools/build.py` first")
    for root in PACKAGE_ROOTS:
        if root.is_symlink():
            raise RuntimeError(f"package root must not be a symlink: {root.relative_to(ROOT)}")
        if not root.exists():
            continue
        symlinks = [path for path in root.rglob("*") if path.is_symlink()]
        if symlinks:
            raise RuntimeError(f"release input must not be a symlink: {symlinks[0].relative_to(ROOT)}")
        paths.extend(
            path
            for path in root.rglob("*")
            if path.is_file()
            and "__pycache__" not in path.parts
            and not path.name.endswith((".pyc", ".pyo"))
        )
    missing = [path for path in paths if not path.is_file()]
    if missing:
        raise RuntimeError(f"release input is missing: {missing[0].relative_to(ROOT)}")
    symlink_files = [path for path in paths if path.is_symlink()]
    if symlink_files:
        raise RuntimeError(f"release input must not be a symlink: {symlink_files[0].relative_to(ROOT)}")
    return sorted(set(paths), key=lambda path: path.relative_to(ROOT).as_posix())


def zip_datetime() -> tuple[int, int, int, int, int, int]:
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "315532800"))
    epoch = max(epoch, 315532800)  # ZIP cannot represent a date before 1980.
    value = time.gmtime(epoch)
    return value.tm_year, value.tm_mon, value.tm_mday, value.tm_hour, value.tm_min, value.tm_sec


def write_zip(path: Path, version: str, files: Iterable[Path], provenance: Path) -> None:
    prefix = f"oscal-dora-en-{version}"
    timestamp = zip_datetime()
    # Stored entries avoid zlib-version variance. Explicit Unix metadata keeps
    # output identical between Windows and Linux for the same inputs and epoch.
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        for source in [*files, provenance]:
            relative = source.relative_to(ROOT) if source.is_relative_to(ROOT) else Path(source.name)
            info = zipfile.ZipInfo(f"{prefix}/{relative.as_posix()}", timestamp)
            info.create_system = 3
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, source.read_bytes())


def prepare_dist() -> None:
    resolved = DIST.resolve()
    if resolved.parent != ROOT.resolve() or resolved.name != "dist":
        raise RuntimeError(f"refusing to replace unsafe output path: {resolved}")
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="corpus release version without a leading v")
    parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="create a development bundle and record that the worktree was dirty",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if SEMVER.fullmatch(args.version) is None:
        print("release version must be a path-safe Semantic Version", file=sys.stderr)
        return 1
    try:
        files = input_files()
        commit, dirty = git_state()
        if dirty and not args.allow_dirty:
            raise RuntimeError("worktree is dirty; commit the release inputs or use --allow-dirty")
        prepare_dist()
        provenance = DIST / "provenance.json"
        lock = json.loads((ROOT / "oscal.lock.json").read_text(encoding="utf-8"))
        source_manifest = ROOT / "legal" / "source-manifest.json"
        record = {
            "format-version": 1,
            "release-version": args.version,
            "git-commit": commit,
            "dirty": dirty,
            "oscal-version": lock["oscal"]["version"],
            "oscal-release-commit": lock["oscal"]["release-commit"],
            "source-manifest-sha256": sha256(source_manifest),
            "release-manifest-sha256": sha256(ROOT / "release" / "manifest.json"),
            "inputs": [
                {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path)}
                for path in files
            ],
        }
        provenance.write_text(
            json.dumps(record, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        archive = DIST / f"oscal-dora-en-{args.version}.zip"
        write_zip(archive, args.version, files, provenance)
        checksums = DIST / "SHA256SUMS"
        checksum_entries = (archive, provenance)
        checksums.write_text(
            "".join(f"{sha256(path)}  {path.name}\n" for path in checksum_entries),
            encoding="ascii",
            newline="\n",
        )
        print(f"created {archive.relative_to(ROOT)} ({len(files)} inputs)")
        return 0
    except (OSError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"release packaging failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
