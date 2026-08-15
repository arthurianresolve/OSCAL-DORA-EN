#!/usr/bin/env python3
"""Fetch and verify the digest-pinned OSCAL validation toolchain."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "oscal.lock.json"
CACHE_ROOT = ROOT / ".cache" / "oscal"
USER_AGENT = "OSCAL-DORA-EN toolchain fetcher"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
GIT_COMMIT_PATTERN = re.compile(r"^[0-9a-f]{40}$")


class ToolchainError(RuntimeError):
    """A lock or cached-asset invariant failed."""


def load_lock() -> dict[str, Any]:
    try:
        lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolchainError(f"cannot read {LOCK_PATH}: {exc}") from exc

    if not isinstance(lock, dict):
        raise ToolchainError("oscal.lock.json root must be an object")
    if lock.get("format-version") != 1:
        raise ToolchainError("unsupported oscal.lock.json format-version")
    if not isinstance(lock.get("observed-at"), str) or not lock["observed-at"]:
        raise ToolchainError("oscal.lock.json observed-at must be a non-empty string")
    namespace = lock.get("extension-namespace")
    if not isinstance(namespace, str) or not _is_https_url(namespace):
        raise ToolchainError("oscal.lock.json extension-namespace must be an HTTPS URL")
    oscal = lock.get("oscal")
    if not isinstance(oscal, dict):
        raise ToolchainError("oscal.lock.json must contain an oscal object")
    required_oscal_strings = ("version", "namespace", "tag", "release-commit", "release-page")
    for field in required_oscal_strings:
        if not isinstance(oscal.get(field), str) or not oscal[field]:
            raise ToolchainError(f"oscal.{field} must be a non-empty string")
    if not _is_https_url(oscal["release-page"]):
        raise ToolchainError("oscal.release-page must be an HTTPS URL")
    if GIT_COMMIT_PATTERN.fullmatch(oscal["release-commit"]) is None:
        raise ToolchainError("oscal.release-commit must be a lowercase 40-character Git object ID")
    if not isinstance(oscal.get("published-at"), str) or not oscal["published-at"]:
        raise ToolchainError("oscal.published-at must be a non-empty string")
    assets = lock.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ToolchainError("oscal.lock.json must contain a non-empty assets list")

    seen: set[str] = set()
    seen_paths: set[Path] = set()
    for asset in assets:
        if not isinstance(asset, dict):
            raise ToolchainError("every toolchain asset must be an object")
        asset_id = asset.get("id")
        if not isinstance(asset_id, str) or not asset_id or asset_id in seen:
            raise ToolchainError(f"invalid or duplicate asset id: {asset_id!r}")
        seen.add(asset_id)
        for field in ("group", "role", "path", "url"):
            value = asset.get(field)
            if not isinstance(value, str) or not value:
                raise ToolchainError(f"asset {asset_id} has an invalid {field}")
        if not _is_https_url(asset["url"]):
            raise ToolchainError(f"asset {asset_id} URL must use HTTPS")
        digest = asset.get("sha256")
        if not isinstance(digest, str) or SHA256_PATTERN.fullmatch(digest) is None:
            raise ToolchainError(f"asset {asset_id} has an invalid SHA-256")
        size = asset.get("size")
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
            raise ToolchainError(f"asset {asset_id} has an invalid size")
        if not isinstance(asset.get("required"), bool):
            raise ToolchainError(f"asset {asset_id} has an invalid required flag")
        for optional_string in ("usage-boundary", "embedded-oscal-version"):
            if optional_string in asset and not isinstance(asset[optional_string], str):
                raise ToolchainError(f"asset {asset_id} has an invalid {optional_string}")
        destination = asset_path(asset)
        if destination in seen_paths:
            raise ToolchainError(f"asset {asset_id} reuses cache path {asset['path']!r}")
        seen_paths.add(destination)
    return lock


def _is_https_url(value: str) -> bool:
    parsed = urllib.parse.urlsplit(value)
    return (
        parsed.scheme == "https"
        and bool(parsed.netloc)
        and parsed.username is None
        and parsed.password is None
        and not parsed.fragment
    )


def asset_path(asset: dict[str, Any]) -> Path:
    raw_path = asset.get("path")
    if not isinstance(raw_path, str) or not raw_path or "\\" in raw_path:
        raise ToolchainError(f"unsafe cache path for asset {asset.get('id')}: {raw_path!r}")
    relative = Path(raw_path)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ToolchainError(f"unsafe cache path for asset {asset.get('id')}: {relative}")
    destination = (CACHE_ROOT / relative).resolve()
    cache = CACHE_ROOT.resolve()
    if destination != cache and cache not in destination.parents:
        raise ToolchainError(f"asset path escapes cache: {relative}")
    return destination


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_asset(asset: dict[str, Any]) -> tuple[bool, str]:
    path = asset_path(asset)
    if not path.is_file():
        return False, "missing"
    expected_size = asset.get("size")
    if isinstance(expected_size, int) and path.stat().st_size != expected_size:
        return False, f"size {path.stat().st_size}, expected {expected_size}"
    actual = sha256_file(path)
    if actual != asset["sha256"]:
        return False, f"sha256 {actual}, expected {asset['sha256']}"
    return True, "verified"


def fetch_asset(asset: dict[str, Any]) -> Path:
    destination = asset_path(asset)
    valid, detail = verify_asset(asset)
    if valid:
        print(f"verified {asset['id']}: {destination.relative_to(ROOT)}")
        return destination

    if destination.exists():
        print(f"replacing invalid cache entry {asset['id']}: {detail}", file=sys.stderr)
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(asset["url"], headers={"User-Agent": USER_AGENT})
    temp_path: Path | None = None
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    declared_size = int(content_length)
                except ValueError as exc:
                    raise ToolchainError(
                        f"{asset['id']} returned an invalid Content-Length"
                    ) from exc
                if declared_size != asset["size"]:
                    raise ToolchainError(
                        f"{asset['id']} Content-Length {declared_size} does not match "
                        f"locked {asset['size']}"
                    )
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=destination.parent, prefix=f".{destination.name}.", delete=False
            ) as stream:
                temp_path = Path(stream.name)
                digest = hashlib.sha256()
                size = 0
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    size += len(block)
                    if size > asset["size"]:
                        raise ToolchainError(
                            f"{asset['id']} download exceeds locked size {asset['size']}"
                        )
                    stream.write(block)
                    digest.update(block)

        if size != asset["size"]:
            raise ToolchainError(
                f"{asset['id']} download size {size} does not match locked {asset['size']}"
            )
        actual = digest.hexdigest()
        if actual != asset["sha256"]:
            raise ToolchainError(
                f"{asset['id']} download SHA-256 {actual} does not match locked {asset['sha256']}"
            )
        os.replace(temp_path, destination)
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

    print(f"fetched  {asset['id']}: {destination.relative_to(ROOT)}")
    return destination


def select_assets(
    lock: dict[str, Any], groups: set[str], include_all: bool
) -> Iterable[dict[str, Any]]:
    for asset in lock["assets"]:
        if include_all or (groups and asset["group"] in groups) or (
            not groups and asset.get("required", False)
        ):
            yield asset


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("fetch", "verify", "describe"))
    parser.add_argument(
        "--group",
        action="append",
        default=[],
        help="select an asset group (repeatable); defaults to all required assets",
    )
    parser.add_argument("--all", action="store_true", help="include optional archive and CLI assets")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        lock = load_lock()
        groups = set(args.group)
        known_groups = {asset["group"] for asset in lock["assets"]}
        unknown_groups = sorted(groups - known_groups)
        if unknown_groups:
            raise ToolchainError(f"unknown asset group(s): {', '.join(unknown_groups)}")
        assets = list(select_assets(lock, groups, args.all))
        if not assets:
            raise ToolchainError("no toolchain assets selected")
        if args.command == "describe":
            print(
                f"OSCAL {lock['oscal']['version']} at {lock['oscal']['release-commit']} "
                f"({len(assets)} selected assets)"
            )
            for asset in assets:
                boundary = asset.get("usage-boundary", "")
                suffix = f" [{boundary}]" if boundary else ""
                print(f"{asset['id']}: {asset['role']}{suffix}")
            return 0

        failures = 0
        for asset in assets:
            if args.command == "fetch":
                fetch_asset(asset)
                continue
            valid, detail = verify_asset(asset)
            marker = "ok" if valid else "FAIL"
            print(f"{marker:4} {asset['id']}: {detail}")
            failures += int(not valid)
        return 1 if failures else 0
    except (OSError, ToolchainError, urllib.error.URLError) as exc:
        print(f"toolchain error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
