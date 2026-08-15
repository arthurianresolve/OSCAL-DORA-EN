#!/usr/bin/env python3
"""Validate OSCAL schemas, local references, and repository data contracts."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import urllib.parse
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

try:
    import jsonschema
    import regex
    import yaml
    from lxml import etree
except ImportError as exc:  # pragma: no cover - exercised on an unbootstrapped workstation.
    raise SystemExit(
        f"missing validation dependency {exc.name!r}; run "
        "`python -m pip install --require-hashes -r requirements-dev.lock`"
    ) from exc

try:
    from tools.oscal_runtime import OSCAL_NS, OSCAL_VERSION, ROOT, asset
except ModuleNotFoundError:  # Direct `python tools/validate.py` execution.
    from oscal_runtime import OSCAL_NS, OSCAL_VERSION, ROOT, asset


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
IGNORED_PARTS = {".cache", ".git", ".venv", "build", "dist", "__pycache__"}
CANONICAL_ROOTS = (
    ROOT / "src",
    ROOT / "profiles" / "generated",
    ROOT / "profiles" / "resolved",
    ROOT / "mappings" / "generated",
    ROOT / "components" / "src",
    ROOT / "examples" / "src",
)


class ValidationFailure(RuntimeError):
    """A repository validation invariant failed."""


UNICODE_FORMAT_CHECKER = jsonschema.FormatChecker()


@UNICODE_FORMAT_CHECKER.checks("regex", raises=regex.error)
def is_unicode_regex(value: object) -> bool:
    if not isinstance(value, str):
        return True
    regex.compile(value)
    return True


def validate_unicode_pattern(validator, pattern: str, instance: object, schema: dict) -> Iterable:
    if validator.is_type(instance, "string") and regex.search(pattern, instance) is None:
        yield jsonschema.ValidationError(f"{instance!r} does not match {pattern!r}")


def json_validator(schema: dict[str, Any]):
    base = jsonschema.validators.validator_for(schema)
    base.check_schema(schema, format_checker=UNICODE_FORMAT_CHECKER)
    validator_type = jsonschema.validators.extend(
        base,
        validators={"pattern": validate_unicode_pattern},
    )
    return validator_type(schema, format_checker=UNICODE_FORMAT_CHECKER)


def included(path: Path) -> bool:
    return not any(part in IGNORED_PARTS for part in path.relative_to(ROOT).parts)


def relative(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def run_generated_check(offline: bool) -> None:
    command = [sys.executable, "tools/build.py", "--check"]
    if offline:
        command.append("--offline")
    completed = subprocess.run(command, cwd=ROOT)
    if completed.returncode:
        raise ValidationFailure("deterministic generated-content check failed")


def local_reference(source: Path, href: str) -> Path | None:
    parsed = urllib.parse.urlsplit(href)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    decoded = urllib.parse.unquote(parsed.path)
    return (source.parent / decoded).resolve()


def check_reference(source: Path, href: str, errors: list[str]) -> None:
    target = local_reference(source, href)
    if target is None:
        return
    if not target.is_relative_to(ROOT.resolve()):
        errors.append(f"{relative(source)}: local href {href!r} escapes the repository")
        return
    if not target.exists():
        errors.append(f"{relative(source)}: local href {href!r} does not resolve")


def xml_documents() -> list[Path]:
    return sorted(
        (path for path in ROOT.rglob("*.xml") if path.is_file() and included(path)),
        key=lambda path: path.relative_to(ROOT).as_posix(),
    )


def validate_xml(schema_path: Path, errors: list[str]) -> int:
    schema_parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    schema = etree.XMLSchema(etree.parse(str(schema_path), parser=schema_parser))
    count = 0
    for path in xml_documents():
        parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
        try:
            document = etree.parse(str(path), parser=parser)
        except etree.XMLSyntaxError as exc:
            errors.append(f"{relative(path)}: XML parse error: {exc}")
            continue
        root = document.getroot()
        qname = etree.QName(root)
        if qname.namespace != OSCAL_NS or qname.localname not in MODEL_ROOTS:
            if any(path.is_relative_to(canonical_root) for canonical_root in CANONICAL_ROOTS):
                errors.append(
                    f"{relative(path)}: canonical XML has an unsupported OSCAL root or namespace"
                )
            continue
        count += 1
        if not schema.validate(document):
            for entry in schema.error_log:
                errors.append(f"{relative(path)}:{entry.line}: OSCAL XSD: {entry.message}")
        version = root.findtext(f"{{{OSCAL_NS}}}metadata/{{{OSCAL_NS}}}oscal-version")
        if version != OSCAL_VERSION:
            errors.append(
                f"{relative(path)}: oscal-version is {version!r}, expected {OSCAL_VERSION!r}"
            )
        for element in root.iter():
            href = element.get("href")
            if href:
                check_reference(path, href, errors)
    if not count:
        errors.append("no OSCAL XML documents found")
    return count


def load_structured(path: Path) -> Any:
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8-sig"))
    return yaml.safe_load(path.read_text(encoding="utf-8-sig"))


def model_name(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    names = {
        name
        for name in MODEL_ROOTS.intersection(value)
        if isinstance(value[name], dict)
        and isinstance(value[name].get("uuid"), str)
        and isinstance(value[name].get("metadata"), dict)
    }
    return next(iter(names)) if len(names) == 1 else None


def iter_hrefs(value: Any) -> Iterable[str]:
    if isinstance(value, list):
        for item in value:
            yield from iter_hrefs(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key == "href" and isinstance(item, str):
                yield item
            yield from iter_hrefs(item)


def structured_documents() -> list[Path]:
    paths: list[Path] = []
    for suffix in ("*.json", "*.yaml", "*.yml"):
        paths.extend(path for path in ROOT.rglob(suffix) if path.is_file() and included(path))
    return sorted(set(paths), key=lambda path: path.relative_to(ROOT).as_posix())


def validate_structured(schema_path: Path, errors: list[str]) -> int:
    schema_value = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = json_validator(schema_value)
    count = 0
    for path in structured_documents():
        try:
            value = load_structured(path)
        except (OSError, json.JSONDecodeError, yaml.YAMLError) as exc:
            errors.append(f"{relative(path)}: parse error: {exc}")
            continue
        name = model_name(value)
        if name is None:
            continue
        count += 1
        for issue in validator.iter_errors(value):
            pointer = "/" + "/".join(str(part) for part in issue.absolute_path)
            errors.append(f"{relative(path)}:{pointer}: OSCAL JSON Schema: {issue.message}")
        model = value[name]
        version = model.get("metadata", {}).get("oscal-version") if isinstance(model, dict) else None
        if version != OSCAL_VERSION:
            errors.append(
                f"{relative(path)}: oscal-version is {version!r}, expected {OSCAL_VERSION!r}"
            )
        for href in iter_hrefs(value):
            check_reference(path, href, errors)
    return count


def validate_local_json_contracts(errors: list[str]) -> int:
    count = 0
    for path in structured_documents():
        if path.suffix.lower() != ".json":
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            continue
        if not isinstance(value, dict) or model_name(value) is not None:
            continue
        schema_ref = value.get("$schema")
        if not isinstance(schema_ref, str):
            continue
        parsed = urllib.parse.urlsplit(schema_ref)
        if parsed.scheme or parsed.netloc:
            continue
        schema_path = (path.parent / urllib.parse.unquote(parsed.path)).resolve()
        if not schema_path.is_relative_to(ROOT.resolve()):
            errors.append(f"{relative(path)}: local $schema {schema_ref!r} escapes the repository")
            continue
        if not schema_path.is_file():
            errors.append(f"{relative(path)}: local $schema {schema_ref!r} does not resolve")
            continue
        try:
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            validator = json_validator(schema)
            issues = list(validator.iter_errors(value))
        except (OSError, json.JSONDecodeError, jsonschema.SchemaError) as exc:
            errors.append(f"{relative(schema_path)}: invalid local JSON Schema: {exc}")
            continue
        count += 1
        for issue in issues:
            pointer = "/" + "/".join(str(part) for part in issue.absolute_path)
            errors.append(f"{relative(path)}:{pointer}: {issue.message}")
    return count


def validate_release_manifest(errors: list[str]) -> None:
    path = ROOT / "release" / "manifest.json"
    if not path.is_file():
        errors.append("release/manifest.json is missing")
        return
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"release/manifest.json: {exc}")
        return
    if not isinstance(manifest, dict):
        errors.append("release/manifest.json: root must be an object")
        return
    if manifest.get("oscal-version") != OSCAL_VERSION:
        errors.append("release/manifest.json: wrong oscal-version")
    records = manifest.get("artifacts")
    if not isinstance(records, list):
        errors.append("release/manifest.json: artifacts must be an array")
        return
    release_root = (ROOT / "release").resolve()
    seen_paths: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            errors.append("release/manifest.json: every artifact record must be an object")
            continue
        raw_path = record.get("path")
        if not isinstance(raw_path, str) or not raw_path or "\\" in raw_path:
            errors.append(f"release/manifest.json: unsafe artifact path {raw_path!r}")
            continue
        relative_path = PurePosixPath(raw_path)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            errors.append(f"release/manifest.json: unsafe artifact path {raw_path!r}")
            continue
        normalized = relative_path.as_posix()
        if normalized in seen_paths:
            errors.append(f"release/manifest.json: duplicate artifact path {raw_path!r}")
            continue
        seen_paths.add(normalized)
        artifact = (release_root / Path(*relative_path.parts)).resolve()
        if artifact == release_root or not artifact.is_relative_to(release_root):
            errors.append(f"release/manifest.json: unsafe artifact path {raw_path!r}")
            continue
        if artifact.is_symlink():
            errors.append(f"release/manifest.json: artifact must not be a symlink {raw_path!r}")
            continue
        if not artifact.is_file():
            errors.append(f"release/manifest.json: missing artifact {raw_path!r}")
            continue
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        if digest != record.get("sha256"):
            errors.append(f"release/manifest.json: digest mismatch for {raw_path!r}")
        if artifact.stat().st_size != record.get("size"):
            errors.append(f"release/manifest.json: size mismatch for {raw_path!r}")


def validate_release_readiness(errors: list[str]) -> None:
    ledger_path = ROOT / "legal" / "coverage-ledger.json"
    try:
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"legal/coverage-ledger.json: cannot evaluate release readiness: {exc}")
    else:
        readiness = ledger.get("release-readiness", {})
        if readiness.get("status") != "ready" or readiness.get("pending-review-count") != 0:
            errors.append(
                "legal/coverage-ledger.json: release blocked by pending source-unit review"
            )

    mapping_path = ROOT / "mappings" / "generated" / "dora-to-iso-iec-27001.coverage.json"
    try:
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{relative(mapping_path)}: cannot evaluate release readiness: {exc}")
    else:
        if mapping.get("complete") is not True or mapping.get("errors"):
            errors.append(f"{relative(mapping_path)}: release blocked by incomplete mapping disposition")

    unresolved_reports = sorted((ROOT / "profiles" / "generated").glob("*.unresolved.json"))
    if not unresolved_reports:
        errors.append("profiles/generated: no applicability unresolved reports found")
    for path in unresolved_reports:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{relative(path)}: cannot evaluate release readiness: {exc}")
            continue
        if report.get("blocking") is not False or report.get("count") != 0:
            errors.append(f"{relative(path)}: release blocked by unresolved applicability decisions")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="require the cached pinned toolchain")
    parser.add_argument(
        "--skip-generated-check", action="store_true", help="do not rerun generators in check mode"
    )
    parser.add_argument(
        "--release-ready",
        action="store_true",
        help="also require accepted legal reviews, complete mappings, and resolved applicability",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    errors: list[str] = []
    try:
        if not args.skip_generated_check:
            run_generated_check(args.offline)
        if not args.offline:
            completed = subprocess.run([sys.executable, "tools/toolchain.py", "fetch"], cwd=ROOT)
            if completed.returncode:
                raise ValidationFailure("pinned toolchain fetch failed")
        else:
            completed = subprocess.run([sys.executable, "tools/toolchain.py", "verify"], cwd=ROOT)
            if completed.returncode:
                raise ValidationFailure("cached pinned toolchain verification failed")

        xml_count = validate_xml(asset("complete-xsd"), errors)
        structured_count = validate_structured(asset("complete-json-schema"), errors)
        contract_count = validate_local_json_contracts(errors)
        validate_release_manifest(errors)
        if args.release_ready:
            validate_release_readiness(errors)
    except (OSError, ValidationFailure, jsonschema.SchemaError) as exc:
        print(f"validation failed: {exc}", file=sys.stderr)
        return 1

    if errors:
        print(f"validation found {len(errors)} error(s):", file=sys.stderr)
        for error in errors[:200]:
            print(f"- {error}", file=sys.stderr)
        if len(errors) > 200:
            print(f"- ... and {len(errors) - 200} more", file=sys.stderr)
        return 1
    print(
        f"validated {xml_count} OSCAL XML documents, {structured_count} OSCAL JSON/YAML "
        f"documents, and {contract_count} local JSON data contracts"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
