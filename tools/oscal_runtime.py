"""Shared access to the digest-pinned OSCAL converter and resolver runtime."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

try:
    from tools import toolchain
except ModuleNotFoundError:  # Direct execution of a sibling tools/*.py script.
    import toolchain  # type: ignore[no-redef]


ROOT = Path(__file__).resolve().parents[1]
_LOCK = toolchain.load_lock()
OSCAL_NS = _LOCK["oscal"]["namespace"]
DORA_NS = _LOCK["extension-namespace"]
OSCAL_VERSION = _LOCK["oscal"]["version"]
UUID_V4 = re.compile(
    r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-4[0-9A-Fa-f]{3}-"
    r"[89ABab][0-9A-Fa-f]{3}-[0-9A-Fa-f]{12}$"
)


class OscalRuntimeError(RuntimeError):
    """The pinned OSCAL runtime could not perform an operation."""


def asset(asset_id: str, *, fetch: bool = False) -> Path:
    lock = toolchain.load_lock()
    try:
        record: dict[str, Any] = next(item for item in lock["assets"] if item["id"] == asset_id)
    except StopIteration as exc:
        raise OscalRuntimeError(f"unknown toolchain asset: {asset_id}") from exc
    if fetch:
        return toolchain.fetch_asset(record)
    valid, detail = toolchain.verify_asset(record)
    if not valid:
        raise OscalRuntimeError(
            f"toolchain asset {asset_id} is {detail}; run `python tools/toolchain.py fetch`"
        )
    return toolchain.asset_path(record)


def saxon_classpath() -> str:
    return os.pathsep.join(
        str(asset(asset_id))
        for asset_id in ("saxon-he", "xmlresolver", "xmlresolver-data")
    )


def run_xslt(
    source: Path,
    stylesheet: Path,
    destination: Path,
    parameters: dict[str, str] | None = None,
) -> None:
    java = shutil.which("java")
    if java is None:
        raise OscalRuntimeError("Java 11 or later is required for the pinned XSLT processor")
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        java,
        "-cp",
        saxon_classpath(),
        "net.sf.saxon.Transform",
        f"-s:{source.resolve()}",
        f"-xsl:{stylesheet.resolve()}",
        f"-o:{destination.resolve()}",
    ]
    for name, value in sorted((parameters or {}).items()):
        command.append(f"{name}={value}")
    process = subprocess.run(command, cwd=source.parent, text=True, capture_output=True)
    if process.returncode:
        detail = "\n".join(part for part in (process.stdout.strip(), process.stderr.strip()) if part)
        raise OscalRuntimeError(
            f"XSLT failed for {source.relative_to(ROOT) if source.is_relative_to(ROOT) else source}:\n{detail}"
        )


def xml_to_json(source: Path, destination: Path) -> None:
    run_xslt(source, asset("complete-xml-to-json"), destination)


def resolve_profile(
    source: Path,
    destination: Path,
    *,
    top_uuid: str,
    path_to_source: str | None = None,
) -> None:
    if UUID_V4.fullmatch(top_uuid) is None:
        raise OscalRuntimeError("the NIST resolver requires a v4-shaped user-provided top UUID")
    parameters = {
        "uuid-method": "user-provided",
        "top-uuid": top_uuid,
        "hide-source-profile-uri": "true",
    }
    if path_to_source is not None:
        parameters["path-to-source"] = path_to_source
    run_xslt(source, asset("resolver-entrypoint"), destination, parameters)
