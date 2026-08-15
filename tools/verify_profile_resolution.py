#!/usr/bin/env python3
"""Cross-check generated resolved catalogs with NIST's pinned OSCAL resolver."""

from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    from tools.oscal_runtime import OSCAL_NS, ROOT, OscalRuntimeError, resolve_profile
except ModuleNotFoundError:  # Direct `python tools/verify_profile_resolution.py` execution.
    from oscal_runtime import OSCAL_NS, ROOT, OscalRuntimeError, resolve_profile


NS = {"o": OSCAL_NS}


def deterministic_v4_uuid(source: Path) -> str:
    digest = bytearray(hashlib.sha256(b"OSCAL-DORA-EN profile resolver\0" + source.read_bytes()).digest()[:16])
    digest[6] = (digest[6] & 0x0F) | 0x40
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))


def control_ids(path: Path) -> list[str]:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise RuntimeError(f"cannot parse {path}: {exc}") from exc
    values = [element.attrib["id"] for element in root.findall(".//o:control", NS)]
    if len(values) != len(set(values)):
        raise RuntimeError(f"resolved catalog contains duplicate control IDs: {path}")
    return values


def resolved_path(profile: Path) -> Path:
    suffix = "_profile.xml"
    if not profile.name.endswith(suffix):
        raise RuntimeError(f"generated profile does not follow the _profile.xml contract: {profile}")
    profile_id = profile.name[: -len(suffix)]
    return ROOT / "profiles" / "resolved" / f"{profile_id}.catalog.xml"


def verify_profile(profile: Path, temporary: Path) -> None:
    internal = resolved_path(profile)
    if not internal.is_file():
        raise RuntimeError(f"missing internal resolved catalog for {profile.relative_to(ROOT)}")
    nist_output = temporary / f"{profile.stem}.nist-resolved.xml"
    resolve_profile(
        profile,
        nist_output,
        top_uuid=deterministic_v4_uuid(profile),
    )
    expected = control_ids(nist_output)
    actual = control_ids(internal)
    if set(actual) != set(expected):
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        raise RuntimeError(
            f"{profile.relative_to(ROOT)} disagrees with the pinned NIST resolver "
            f"(missing={missing[:5]}, extra={extra[:5]})"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile-dir", type=Path, default=ROOT / "profiles" / "generated"
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    profile_dir = args.profile_dir.resolve()
    profiles = sorted(profile_dir.glob("*_profile.xml"))
    if not profiles:
        print(f"profile resolution verification failed: no profiles under {profile_dir}", file=sys.stderr)
        return 1
    try:
        with tempfile.TemporaryDirectory(prefix="oscal-dora-resolver-") as directory:
            temporary = Path(directory)
            for profile in profiles:
                verify_profile(profile, temporary)
        print(f"verified {len(profiles)} profile(s) with the pinned NIST resolver")
        return 0
    except (OSError, RuntimeError, OscalRuntimeError) as exc:
        print(f"profile resolution verification failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
