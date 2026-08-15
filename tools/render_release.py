#!/usr/bin/env python3
"""Render the tracked XML, JSON, and YAML OSCAL release tree."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import posixpath
import shutil
import sys
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

import yaml

try:
    from tools.oscal_runtime import OSCAL_NS, OSCAL_VERSION, ROOT, OscalRuntimeError, xml_to_json
except ModuleNotFoundError:  # Direct `python tools/render_release.py` execution.
    from oscal_runtime import OSCAL_NS, OSCAL_VERSION, ROOT, OscalRuntimeError, xml_to_json


RELEASE = ROOT / "release"
SOURCE_ROOTS = (
    ROOT / "src",
    ROOT / "profiles" / "generated",
    ROOT / "profiles" / "resolved",
    ROOT / "mappings" / "generated",
    ROOT / "components" / "src",
    ROOT / "examples" / "src",
)
METADATA_ROOTS = (
    ROOT / "legal",
    ROOT / "rules",
    ROOT / "profiles",
    ROOT / "mappings",
    ROOT / "src" / "external",
)
MODEL_ROOTS = {
    "catalog",
    "mapping-collection",
    "profile",
    "component-definition",
    "system-security-plan",
    "assessment-plan",
    "assessment-results",
    "plan-of-action-and-milestones",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def is_oscal_xml(path: Path) -> bool:
    if path.is_symlink():
        raise RuntimeError(f"canonical XML must not be a symlink: {path.relative_to(ROOT)}")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise RuntimeError(f"cannot parse {path.relative_to(ROOT)}: {exc}") from exc
    namespace, separator, local_name = root.tag[1:].partition("}") if root.tag.startswith("{") else ("", "", root.tag)
    return bool(separator and namespace == OSCAL_NS and local_name in MODEL_ROOTS)


def canonical_xml_files() -> list[Path]:
    files: set[Path] = set()
    for source_root in SOURCE_ROOTS:
        if source_root.is_symlink():
            raise RuntimeError(f"canonical root must not be a symlink: {source_root.relative_to(ROOT)}")
        if not source_root.is_dir():
            continue
        for path in source_root.rglob("*.xml"):
            if not is_oscal_xml(path):
                raise RuntimeError(
                    f"canonical XML has an unsupported OSCAL root or namespace: {path.relative_to(ROOT)}"
                )
            files.add(path.resolve())
    return sorted(files, key=lambda item: item.relative_to(ROOT).as_posix())


def rewrite_local_hrefs(
    node: Any,
    source_relative: PurePosixPath,
    known_xml: set[str],
    target_suffix: str,
) -> Any:
    if isinstance(node, list):
        return [rewrite_local_hrefs(item, source_relative, known_xml, target_suffix) for item in node]
    if not isinstance(node, dict):
        return node

    rewritten: dict[str, Any] = {}
    href_rewritten = False
    for key, value in node.items():
        if key == "href" and isinstance(value, str):
            parsed = urllib.parse.urlsplit(value)
            if not parsed.scheme and not parsed.netloc and parsed.path.lower().endswith(".xml"):
                normalized = posixpath.normpath(
                    posixpath.join(source_relative.parent.as_posix(), parsed.path)
                )
                if normalized in known_xml:
                    replacement = str(PurePosixPath(parsed.path).with_suffix(target_suffix))
                    value = urllib.parse.urlunsplit(
                        (parsed.scheme, parsed.netloc, replacement, parsed.query, parsed.fragment)
                    )
                    href_rewritten = True
        rewritten[key] = rewrite_local_hrefs(value, source_relative, known_xml, target_suffix)
    media_type = rewritten.get("media-type")
    if href_rewritten and isinstance(media_type, str) and media_type.startswith("application/oscal."):
        if media_type.endswith("+xml"):
            rewritten["media-type"] = media_type[:-3] + target_suffix.removeprefix(".")
    return rewritten


def copy_native_artifacts(destination: Path) -> None:
    native = ROOT / "native-artifacts"
    if native.is_symlink():
        raise RuntimeError("native-artifacts root must not be a symlink")
    if not native.is_dir():
        return
    symlinks = [path for path in native.rglob("*") if path.is_symlink()]
    if symlinks:
        raise RuntimeError(f"native artifact must not be a symlink: {symlinks[0].relative_to(ROOT)}")
    for source in sorted(path for path in native.rglob("*") if path.is_file()):
        relative = source.relative_to(ROOT)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def is_structured_oscal(path: Path) -> bool:
    try:
        if path.suffix.lower() == ".json":
            value = json.loads(path.read_text(encoding="utf-8-sig"))
        else:
            value = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, yaml.YAMLError):
        return False
    if not isinstance(value, dict):
        return False
    candidates = {
        name
        for name in MODEL_ROOTS.intersection(value)
        if isinstance(value[name], dict)
        and isinstance(value[name].get("uuid"), str)
        and isinstance(value[name].get("metadata"), dict)
    }
    return len(candidates) == 1


def copy_metadata(staging: Path) -> None:
    for metadata_root in METADATA_ROOTS:
        if metadata_root.is_symlink():
            raise RuntimeError(f"metadata root must not be a symlink: {metadata_root.relative_to(ROOT)}")
        if not metadata_root.is_dir():
            continue
        symlinks = [path for path in metadata_root.rglob("*") if path.is_symlink()]
        if symlinks:
            raise RuntimeError(f"metadata input must not be a symlink: {symlinks[0].relative_to(ROOT)}")
        for source in sorted(path for path in metadata_root.rglob("*") if path.is_file()):
            if source.suffix.lower() not in {".json", ".yaml", ".yml"}:
                continue
            if is_structured_oscal(source):
                continue
            target = staging / "metadata" / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def write_manifest(staging: Path, canonical: Iterable[Path]) -> None:
    artifact_records = []
    for path in sorted((item for item in staging.rglob("*") if item.is_file()), key=lambda item: item.relative_to(staging).as_posix()):
        artifact_records.append(
            {
                "path": path.relative_to(staging).as_posix(),
                "sha256": sha256_file(path),
                "size": path.stat().st_size,
            }
        )
    source_records = [
        {
            "path": path.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(path),
        }
        for path in canonical
    ]
    manifest = {
        "format-version": 1,
        "oscal-version": OSCAL_VERSION,
        "canonical-format": "XML",
        "sources": source_records,
        "artifacts": artifact_records,
    }
    (staging / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


def render(staging: Path) -> int:
    canonical = canonical_xml_files()
    if not canonical:
        raise RuntimeError("no canonical OSCAL XML documents were found")
    known = {path.relative_to(ROOT).as_posix() for path in canonical}

    for source in canonical:
        relative = source.relative_to(ROOT)
        xml_target = staging / "xml" / relative
        xml_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, xml_target)

        temporary_json = staging / ".conversion" / relative.with_suffix(".json")
        xml_to_json(source, temporary_json)
        try:
            converted = json.loads(temporary_json.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"converter returned invalid JSON for {relative}: {exc}") from exc

        json_value = rewrite_local_hrefs(
            converted, PurePosixPath(relative.as_posix()), known, ".json"
        )
        json_target = staging / "json" / relative.with_suffix(".json")
        json_target.parent.mkdir(parents=True, exist_ok=True)
        json_target.write_text(
            json.dumps(json_value, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        yaml_value = rewrite_local_hrefs(
            copy.deepcopy(converted), PurePosixPath(relative.as_posix()), known, ".yaml"
        )
        yaml_target = staging / "yaml" / relative.with_suffix(".yaml")
        yaml_target.parent.mkdir(parents=True, exist_ok=True)
        yaml_target.write_text(
            yaml.safe_dump(
                yaml_value,
                allow_unicode=True,
                default_flow_style=False,
                sort_keys=False,
                width=1000000,
            ),
            encoding="utf-8",
            newline="\n",
        )

    shutil.rmtree(staging / ".conversion", ignore_errors=True)
    for format_name in ("xml", "json", "yaml"):
        copy_native_artifacts(staging / format_name)
    copy_metadata(staging)
    write_manifest(staging, canonical)
    return len(canonical)


def compare_trees(expected: Path, actual: Path) -> list[str]:
    expected_files = {
        path.relative_to(expected).as_posix(): path
        for path in expected.rglob("*")
        if path.is_file()
    }
    actual_files = {
        path.relative_to(actual).as_posix(): path
        for path in actual.rglob("*")
        if path.is_file()
    } if actual.is_dir() else {}
    differences = [f"missing generated file: {name}" for name in sorted(expected_files.keys() - actual_files.keys())]
    differences.extend(f"unexpected generated file: {name}" for name in sorted(actual_files.keys() - expected_files.keys()))
    for name in sorted(expected_files.keys() & actual_files.keys()):
        if expected_files[name].read_bytes() != actual_files[name].read_bytes():
            differences.append(f"stale generated file: {name}")
    return differences


def install_tree(staging: Path) -> None:
    resolved_release = RELEASE.resolve()
    if resolved_release.parent != ROOT.resolve() or resolved_release.name != "release":
        raise RuntimeError(f"refusing to replace unsafe release path: {resolved_release}")
    replacement = ROOT / "build" / ".release-replacement"
    if replacement.exists():
        shutil.rmtree(replacement)
    shutil.copytree(staging, replacement)
    if RELEASE.exists():
        shutil.rmtree(RELEASE)
    os.replace(replacement, RELEASE)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the committed release tree")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    build_dir = ROOT / "build"
    build_dir.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="release-", dir=build_dir) as temporary:
            staging = Path(temporary)
            count = render(staging)
            if args.check:
                differences = compare_trees(staging, RELEASE)
                if differences:
                    print("release tree is not current:", file=sys.stderr)
                    for difference in differences[:100]:
                        print(f"- {difference}", file=sys.stderr)
                    if len(differences) > 100:
                        print(f"- ... and {len(differences) - 100} more", file=sys.stderr)
                    return 1
                print(f"verified release tree for {count} canonical OSCAL documents")
            else:
                install_tree(staging)
                print(f"rendered release tree for {count} canonical OSCAL documents")
        return 0
    except (OSError, RuntimeError, OscalRuntimeError) as exc:
        print(f"release rendering failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
