#!/usr/bin/env python3
"""Run deterministic corpus generators in dependency order."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GENERATORS = (
    ROOT / "tools" / "generate_legal_catalogs.py",
    ROOT / "tools" / "generate_iso_mapping.py",
    ROOT / "tools" / "generate_profiles.py",
    ROOT / "tools" / "generate_examples.py",
)


def run(command: list[str], label: str) -> None:
    print(f"==> {label}", flush=True)
    completed = subprocess.run(command, cwd=ROOT)
    if completed.returncode:
        raise RuntimeError(f"{label} failed with exit code {completed.returncode}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if committed output is stale")
    parser.add_argument("--offline", action="store_true", help="do not fetch missing OSCAL tools")
    parser.add_argument("--skip-release", action="store_true", help="skip XML/JSON/YAML release rendering")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if not args.offline:
            run([sys.executable, "tools/toolchain.py", "fetch"], "verify/fetch pinned OSCAL toolchain")
        else:
            run([sys.executable, "tools/toolchain.py", "verify"], "verify cached OSCAL toolchain")

        source_command = [sys.executable, "tools/fetch_legal_sources.py"]
        source_command.append("--check" if args.check else "--offline")
        run(source_command, "verify normalized legal snapshots and coverage ledger")

        for generator in GENERATORS:
            if not generator.is_file():
                raise RuntimeError(f"required generator is missing: {generator.relative_to(ROOT)}")
            command = [sys.executable, str(generator.relative_to(ROOT))]
            if args.check:
                command.append("--check")
            run(command, f"run {generator.name}")

        run(
            [sys.executable, "tools/verify_profile_resolution.py"],
            "cross-check profiles with the pinned NIST resolver",
        )

        if not args.skip_release:
            command = [sys.executable, "tools/render_release.py"]
            if args.check:
                command.append("--check")
            run(command, "render release representations")
        return 0
    except RuntimeError as exc:
        print(f"build failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
