#!/usr/bin/env python3
"""Generate the identifier-only ISO locator and reviewed mapping views.

The locator deliberately contains no ISO clause or control title, control measure,
or guidance. Mapping completeness is measured over discovered DORA control IDs.
An incomplete or invalid decision set emits a blocking coverage report. Forward
and mechanically reversed mapping collections are emitted only for reviewed
canonical DORA-to-ISO decisions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence


OSCAL_NS = "http://csrc.nist.gov/ns/oscal/1.0"
DORA_NS = "https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora"
OSCAL_VERSION = "1.2.3"
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IDENTIFIERS = (
    REPO_ROOT
    / "src"
    / "external"
    / "iso-iec-27001"
    / "iso-iec-27001-2022-a1-2024-identifiers.json"
)
DEFAULT_DECISIONS = REPO_ROOT / "mappings" / "dora-to-iso.decisions.json"
DEFAULT_LOCATOR = (
    REPO_ROOT
    / "mappings"
    / "generated"
    / "iso-iec-27001-2022_identifier_catalog.xml"
)
DEFAULT_MAPPING = (
    REPO_ROOT / "mappings" / "generated" / "dora-to-iso-iec-27001.mapping.xml"
)
DEFAULT_REVERSE_MAPPING = (
    REPO_ROOT / "mappings" / "generated" / "iso-iec-27001-to-dora.mapping.xml"
)
DEFAULT_COVERAGE = (
    REPO_ROOT / "mappings" / "generated" / "dora-to-iso-iec-27001.coverage.json"
)
DEFAULT_CATALOG_ROOTS = (
    REPO_ROOT / "src" / "eu",
    REPO_ROOT / "src" / "catalogs",
    REPO_ROOT / "generated" / "catalogs",
)
NS = {"o": OSCAL_NS}

RELATIONSHIPS = {
    "equal-to",
    "equivalent-to",
    "subset-of",
    "superset-of",
    "intersects-with",
    "no-relationship",
}
INVERSE_RELATIONSHIPS = {
    "equal-to": "equal-to",
    "equivalent-to": "equivalent-to",
    "subset-of": "superset-of",
    "superset-of": "subset-of",
    "intersects-with": "intersects-with",
    "no-relationship": "no-relationship",
}
MATCHING_RATIONALES = {"syntactic", "semantic", "functional"}
PLACEHOLDER = "Licensed text intentionally omitted."
LEGAL_CONTROL_ID = re.compile(
    r"^dora-[a-z0-9-]+-art-[0-9]{3}-par-[0-9]{3}(?:-pt-[a-z0-9-]+)?$"
)

ET.register_namespace("", OSCAL_NS)


class MappingGenerationError(Exception):
    """A deterministic, user-actionable mapping-generation error."""


@dataclass(frozen=True)
class DoraControl:
    control_id: str
    catalog_path: Path
    catalog_digest: str
    catalog_version: str


def qname(local: str) -> str:
    return f"{{{OSCAL_NS}}}{local}"


def stable_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise MappingGenerationError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise MappingGenerationError(f"invalid JSON in {path}: {exc}") from exc


def pretty_json(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def xml_bytes(root: ET.Element) -> bytes:
    ET.indent(root, space="  ")
    payload = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return payload + (b"" if payload.endswith(b"\n") else b"\n")


def iso_oscal_id(identifier: str) -> str:
    if re.fullmatch(r"A\.[5-8]\.\d+", identifier):
        _, family, number = identifier.lower().split(".")
        return f"iso27001-2022-a-{family}.{number}"
    if re.fullmatch(r"(?:[1-9]|10)(?:\.\d+){0,2}", identifier):
        return f"iso27001-2022-clause-{identifier}"
    raise MappingGenerationError(f"unsupported ISO identifier: {identifier!r}")


def inverse_relationship(relationship: str) -> str:
    """Return the set relationship after exchanging source and target."""
    try:
        return INVERSE_RELATIONSHIPS[relationship]
    except KeyError as exc:
        raise MappingGenerationError(
            f"unsupported relationship for inversion: {relationship!r}"
        ) from exc


def _validated_identifiers(document: Mapping[str, Any]) -> tuple[list[str], dict[str, list[str]]]:
    allowed_fields = {
        "$schema",
        "designation",
        "version",
        "lastModified",
        "placeholder",
        "clauses",
        "annexA",
    }
    extra_fields = set(document) - allowed_fields
    if extra_fields:
        raise MappingGenerationError(
            "identifier source may not contain titles, measures, guidance, or other "
            f"unrecognized fields: {sorted(extra_fields)}"
        )
    if document.get("designation") != "ISO/IEC 27001:2022+A1:2024":
        raise MappingGenerationError(
            "identifier source designation must be ISO/IEC 27001:2022+A1:2024"
        )
    if document.get("placeholder") != PLACEHOLDER:
        raise MappingGenerationError(
            f"identifier source placeholder must be exactly {PLACEHOLDER!r}"
        )
    clauses = document.get("clauses")
    annex = document.get("annexA")
    if not isinstance(clauses, list) or not isinstance(annex, Mapping):
        raise MappingGenerationError("identifier source must contain clauses and annexA")
    if set(annex) != {"A.5", "A.6", "A.7", "A.8"}:
        raise MappingGenerationError("annexA must contain only A.5, A.6, A.7, and A.8")
    annex_groups: dict[str, list[str]] = {}
    identifiers: list[str] = []
    for item in clauses:
        if not isinstance(item, str):
            raise MappingGenerationError("every clause identifier must be a string")
        iso_oscal_id(item)
        identifiers.append(item)
    for group in ("A.5", "A.6", "A.7", "A.8"):
        values = annex.get(group)
        if not isinstance(values, list) or not values:
            raise MappingGenerationError(f"missing Annex A identifier group {group}")
        annex_groups[group] = []
        for item in values:
            if not isinstance(item, str) or not item.startswith(group + "."):
                raise MappingGenerationError(f"invalid identifier {item!r} in {group}")
            iso_oscal_id(item)
            identifiers.append(item)
            annex_groups[group].append(item)
    if len(set(identifiers)) != len(identifiers):
        raise MappingGenerationError("ISO identifier inventory contains duplicates")
    if len(identifiers) != 137:
        raise MappingGenerationError(
            f"expected 44 clause and 93 Annex A identifiers; found {len(identifiers)}"
        )
    return list(clauses), annex_groups


def _metadata(
    parent: ET.Element, title: str, version: str, last_modified: str
) -> None:
    metadata = ET.SubElement(parent, qname("metadata"))
    ET.SubElement(metadata, qname("title")).text = title
    ET.SubElement(metadata, qname("last-modified")).text = last_modified
    ET.SubElement(metadata, qname("version")).text = version
    ET.SubElement(metadata, qname("oscal-version")).text = OSCAL_VERSION


def _append_locator_control(group: ET.Element, identifier: str) -> None:
    control_id = iso_oscal_id(identifier)
    control = ET.SubElement(group, qname("control"), {"id": control_id})
    ET.SubElement(control, qname("title")).text = PLACEHOLDER
    ET.SubElement(control, qname("prop"), {"name": "label", "value": identifier})
    statement = ET.SubElement(
        control,
        qname("part"),
        {"id": f"{control_id}_smt", "name": "statement"},
    )
    ET.SubElement(statement, qname("p")).text = PLACEHOLDER


def build_locator(document: Mapping[str, Any]) -> tuple[bytes, dict[str, str]]:
    clauses, annex_groups = _validated_identifiers(document)
    seed = hashlib.sha256(canonical_json(document)).hexdigest()
    root = ET.Element(
        qname("catalog"),
        {"uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"iso-locator:{seed}"))},
    )
    _metadata(
        root,
        f"{document['designation']} identifier locator",
        document["version"],
        document["lastModified"],
    )
    clause_group = ET.SubElement(root, qname("group"), {"id": "iso27001-2022-clauses"})
    ET.SubElement(clause_group, qname("title")).text = "Clause identifiers"
    for identifier in clauses:
        _append_locator_control(clause_group, identifier)
    for group_name, identifiers in annex_groups.items():
        group_id = "iso27001-2022-" + group_name.lower().replace(".", "-")
        group = ET.SubElement(root, qname("group"), {"id": group_id})
        ET.SubElement(group, qname("title")).text = f"{group_name} identifiers"
        for identifier in identifiers:
            _append_locator_control(group, identifier)
    lookup = {
        identifier: iso_oscal_id(identifier)
        for identifier in clauses
        + [item for values in annex_groups.values() for item in values]
    }
    return xml_bytes(root), lookup


def discover_dora_controls(roots: Sequence[Path]) -> tuple[list[DoraControl], list[str]]:
    candidates: set[Path] = set()
    for root in roots:
        resolved = root.resolve()
        if resolved.is_file() and resolved.suffix.lower() == ".xml":
            candidates.add(resolved)
        elif resolved.is_dir():
            candidates.update(path.resolve() for path in resolved.rglob("*.xml"))

    controls: list[DoraControl] = []
    problems: list[str] = []
    seen: dict[str, Path] = {}
    for path in sorted(candidates, key=lambda item: item.as_posix().lower()):
        try:
            payload = path.read_bytes()
            root = ET.fromstring(payload)
        except (OSError, ET.ParseError) as exc:
            raise MappingGenerationError(f"cannot parse catalog candidate {path}: {exc}") from exc
        if root.tag != qname("catalog"):
            continue
        version_element = root.find("o:metadata/o:version", {"o": OSCAL_NS})
        version = (
            version_element.text.strip()
            if version_element is not None and version_element.text
            else "unversioned"
        )
        digest = hashlib.sha256(payload).hexdigest()
        for control in root.findall(".//o:control", {"o": OSCAL_NS}):
            control_id = control.get("id")
            if not control_id or not control_id.startswith("dora-"):
                continue
            legal_effects = {
                prop.get("value")
                for prop in control.findall("o:prop", {"o": OSCAL_NS})
                if prop.get("ns") == DORA_NS
                and prop.get("name") == "legal-effect"
                and prop.get("value")
            }
            if not legal_effects:
                problems.append(f"DORA control {control_id} has no legal-effect property")
                continue
            if not legal_effects.intersection({"obligation", "authority-duty"}):
                continue
            if control_id in seen:
                problems.append(
                    f"duplicate DORA control id {control_id}: {seen[control_id]} and {path}"
                )
            else:
                seen[control_id] = path
            controls.append(DoraControl(control_id, path, digest, version))
    return sorted(controls, key=lambda item: item.control_id), problems


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _valid_datetime(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def validate_decisions(
    document: Mapping[str, Any],
    controls: Sequence[DoraControl],
    identifier_lookup: Mapping[str, str],
) -> tuple[list[Mapping[str, Any]], list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []
    required_top = {"schemaVersion", "mapping", "decisions"}
    permitted_top = required_top | {"$schema"}
    if not isinstance(document, Mapping):
        return [], [{"kind": "invalid-decisions", "message": "root must be an object"}]
    if set(document) - permitted_top or required_top - set(document):
        errors.append(
            {
                "kind": "invalid-decisions",
                "message": "decision root fields do not match the published schema",
            }
        )
    if document.get("schemaVersion") != "1.0.0":
        errors.append(
            {"kind": "invalid-decisions", "message": "schemaVersion must be 1.0.0"}
        )
    metadata = document.get("mapping")
    if not isinstance(metadata, Mapping):
        errors.append({"kind": "invalid-decisions", "message": "mapping must be an object"})
    else:
        required_metadata = {"id", "title", "version", "lastModified"}
        if set(metadata) != required_metadata:
            errors.append(
                {
                    "kind": "invalid-decisions",
                    "message": "mapping metadata fields do not match the published schema",
                }
            )
        elif not _valid_datetime(metadata["lastModified"]):
            errors.append(
                {
                    "kind": "invalid-decisions",
                    "message": "mapping.lastModified must include a timezone",
                }
            )

    decisions = document.get("decisions")
    if not isinstance(decisions, list):
        return [], errors + [
            {"kind": "invalid-decisions", "message": "decisions must be an array"}
        ]
    source_ids = {control.control_id for control in controls}
    required = {
        "sourceControlId",
        "relationship",
        "targetIdentifiers",
        "matchingRationale",
        "rationale",
        "reviewer",
        "reviewedAt",
        "confidence",
        "residualDoraGap",
        "residualIsoGap",
    }
    permitted = required | {"equalityJustification"}
    normalized: list[Mapping[str, Any]] = []
    seen_rows: set[tuple[str, str, tuple[str, ...]]] = set()
    by_source: dict[str, list[Mapping[str, Any]]] = {}
    for index, decision in enumerate(decisions):
        prefix = f"decisions[{index}]"
        if not isinstance(decision, Mapping):
            errors.append({"kind": "invalid-decision", "message": f"{prefix} must be an object"})
            continue
        missing = required - set(decision)
        extra = set(decision) - permitted
        if missing or extra:
            errors.append(
                {
                    "kind": "invalid-decision",
                    "message": f"{prefix} has missing {sorted(missing)} and extra {sorted(extra)} fields",
                }
            )
            continue
        source_id = decision["sourceControlId"]
        relationship = decision["relationship"]
        targets = decision["targetIdentifiers"]
        if not isinstance(source_id, str) or LEGAL_CONTROL_ID.fullmatch(source_id) is None:
            errors.append(
                {"kind": "invalid-source-id", "message": f"{prefix}: {source_id!r}"}
            )
            continue
        elif source_id not in source_ids:
            errors.append(
                {"kind": "unknown-source", "message": f"{prefix} references {source_id!r}"}
            )
        if relationship not in RELATIONSHIPS:
            errors.append(
                {"kind": "invalid-relationship", "message": f"{prefix}: {relationship!r}"}
            )
        if decision["matchingRationale"] not in MATCHING_RATIONALES:
            errors.append(
                {"kind": "invalid-matching-rationale", "message": prefix}
            )
        if not isinstance(targets, list) or not targets or any(
            not isinstance(target, str) for target in targets
        ):
            errors.append(
                {"kind": "invalid-targets", "message": f"{prefix} needs target identifiers"}
            )
            continue
        if len(set(targets)) != len(targets):
            errors.append({"kind": "duplicate-target", "message": prefix})
        if "*" in targets:
            if targets != ["*"] or relationship != "no-relationship":
                errors.append(
                    {
                        "kind": "invalid-wildcard",
                        "message": f"{prefix}: '*' is only the whole-catalog no-relationship target",
                    }
                )
        else:
            unknown_targets = sorted(set(targets) - set(identifier_lookup))
            if unknown_targets:
                errors.append(
                    {
                        "kind": "unknown-target",
                        "message": f"{prefix}: {unknown_targets}",
                    }
                )
        if relationship == "equal-to" and not decision.get("equalityJustification"):
            errors.append(
                {
                    "kind": "unjustified-equality",
                    "message": f"{prefix} requires equalityJustification",
                }
            )
        for name in (
            "rationale",
            "reviewer",
            "residualDoraGap",
            "residualIsoGap",
        ):
            if not isinstance(decision[name], str) or not decision[name].strip():
                errors.append(
                    {"kind": "missing-review-data", "message": f"{prefix}.{name}"}
                )
        if not _valid_date(decision["reviewedAt"]):
            errors.append(
                {"kind": "invalid-review-date", "message": f"{prefix}.reviewedAt"}
            )
        confidence = decision["confidence"]
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not 0 <= confidence <= 1
        ):
            errors.append(
                {"kind": "invalid-confidence", "message": f"{prefix}.confidence"}
            )
        row_key = (source_id, relationship, tuple(sorted(targets)))
        if row_key in seen_rows:
            errors.append({"kind": "duplicate-decision", "message": prefix})
        seen_rows.add(row_key)
        by_source.setdefault(source_id, []).append(decision)
        normalized.append(decision)

    for source_id, source_decisions in by_source.items():
        whole_catalog_none = any(
            item["relationship"] == "no-relationship"
            and item["targetIdentifiers"] == ["*"]
            for item in source_decisions
        )
        if whole_catalog_none and len(source_decisions) != 1:
            errors.append(
                {
                    "kind": "contradictory-disposition",
                    "message": f"{source_id} mixes whole-catalog no-relationship with another decision",
                }
            )

    covered = set(by_source)
    for missing in sorted(source_ids - covered):
        errors.append(
            {
                "kind": "unmapped-dora-control",
                "sourceControlId": missing,
                "message": "a reviewed relationship or whole-catalog no-relationship is required",
            }
        )
    return normalized, errors


def _prop(parent: ET.Element, name: str, value: str) -> None:
    ET.SubElement(
        parent,
        qname("prop"),
        {"ns": DORA_NS, "name": name, "value": value},
    )


def _decision_props(
    parent: ET.Element,
    decision: Mapping[str, Any],
    source_version: str,
    target_version: str,
) -> None:
    _prop(parent, "mapping-reviewer", decision["reviewer"])
    _prop(parent, "mapping-reviewed-at", decision["reviewedAt"])
    _prop(
        parent,
        "mapping-confidence",
        format(decision["confidence"], ".15g"),
    )
    _prop(parent, "source-version", source_version)
    _prop(parent, "target-version", target_version)
    _prop(parent, "residual-dora-gap", decision["residualDoraGap"])
    _prop(parent, "residual-iso-gap", decision["residualIsoGap"])
    if decision.get("equalityJustification"):
        _prop(
            parent,
            "equality-justification",
            decision["equalityJustification"],
        )


def build_mapping(
    decision_document: Mapping[str, Any],
    decisions: Sequence[Mapping[str, Any]],
    controls: Sequence[DoraControl],
    identifier_document: Mapping[str, Any],
    identifier_lookup: Mapping[str, str],
    locator_path: Path,
    mapping_path: Path,
    complete: bool,
    decision_path: Path | None = None,
) -> bytes:
    control_lookup = {control.control_id: control for control in controls}
    seed_material = {
        "decisions": decision_document,
        "sources": [
            {
                "id": item.control_id,
                "path": stable_path(item.catalog_path),
                "sha256": item.catalog_digest,
            }
            for item in controls
        ],
        "target": identifier_document,
        "generator": "generate_iso_mapping.py/1.0.0",
    }
    seed = hashlib.sha256(canonical_json(seed_material)).hexdigest()
    root = ET.Element(
        qname("mapping-collection"),
        {"uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"dora-iso-mapping:{seed}"))},
    )
    metadata = decision_document["mapping"]
    _metadata(
        root,
        metadata["title"],
        metadata["version"],
        metadata["lastModified"],
    )
    provenance = ET.SubElement(
        root,
        qname("provenance"),
        {
            "method": "human",
            "matching-rationale": "semantic",
            "status": "complete" if complete else "partial",
        },
    )
    description = ET.SubElement(provenance, qname("mapping-description"))
    ET.SubElement(description, qname("p")).text = (
        "Reviewed DORA-source to ISO-identifier-target mapping. The target catalog "
        "intentionally omits licensed ISO text."
    )
    _prop(provenance, "mapping-direction", "dora-to-iso")
    _prop(provenance, "mapping-authority", "authored-review")
    if decision_path is not None:
        decision_href = Path(
            os.path.relpath(decision_path, mapping_path.parent)
        ).as_posix()
        ET.SubElement(
            provenance,
            qname("link"),
            {"href": decision_href, "rel": "canonical-decision-source"},
        )

    by_catalog: dict[Path, list[Mapping[str, Any]]] = {}
    for decision in decisions:
        source = control_lookup[decision["sourceControlId"]]
        by_catalog.setdefault(source.catalog_path, []).append(decision)
    for catalog_path in sorted(by_catalog, key=lambda item: stable_path(item)):
        catalog_decisions = sorted(
            by_catalog[catalog_path],
            key=lambda item: (
                item["sourceControlId"],
                item["relationship"],
                tuple(item["targetIdentifiers"]),
            ),
        )
        source = control_lookup[catalog_decisions[0]["sourceControlId"]]
        mapping_seed = f"{seed}:{stable_path(catalog_path)}"
        mapping = ET.SubElement(
            root,
            qname("mapping"),
            {
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, mapping_seed)),
                "method": "human",
                "matching-rationale": "semantic",
                "status": "complete" if complete else "partial",
            },
        )
        source_href = Path(os.path.relpath(catalog_path, mapping_path.parent)).as_posix()
        ET.SubElement(
            mapping,
            qname("source-resource"),
            {"type": "catalog", "href": source_href},
        )
        target_href = Path(os.path.relpath(locator_path, mapping_path.parent)).as_posix()
        ET.SubElement(
            mapping,
            qname("target-resource"),
            {"type": "catalog", "href": target_href},
        )
        for index, decision in enumerate(catalog_decisions):
            map_seed = canonical_json(
                {"mapping": mapping_seed, "index": index, "decision": decision}
            ).decode("utf-8")
            map_element = ET.SubElement(
                mapping,
                qname("map"),
                {
                    "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, map_seed)),
                    "matching-rationale": decision["matchingRationale"],
                },
            )
            ET.SubElement(map_element, qname("relationship")).text = decision[
                "relationship"
            ]
            ET.SubElement(
                map_element,
                qname("source"),
                {"type": "control", "id-ref": decision["sourceControlId"]},
            )
            target_identifiers = decision["targetIdentifiers"]
            if target_identifiers == ["*"]:
                target_identifiers = sorted(identifier_lookup)
            for identifier in target_identifiers:
                ET.SubElement(
                    map_element,
                    qname("target"),
                    {"type": "control", "id-ref": identifier_lookup[identifier]},
                )
            _decision_props(
                map_element,
                decision,
                source.catalog_version,
                identifier_document["designation"],
            )
            remarks = ET.SubElement(map_element, qname("remarks"))
            ET.SubElement(remarks, qname("p")).text = decision["rationale"]
    return xml_bytes(root)


def build_reverse_mapping(
    decision_document: Mapping[str, Any],
    decisions: Sequence[Mapping[str, Any]],
    controls: Sequence[DoraControl],
    identifier_document: Mapping[str, Any],
    identifier_lookup: Mapping[str, str],
    locator_path: Path,
    forward_mapping_path: Path,
    reverse_mapping_path: Path,
    complete: bool,
    decision_path: Path | None = None,
) -> bytes:
    """Derive a non-authoritative ISO-source to DORA-target mapping view."""
    control_lookup = {control.control_id: control for control in controls}
    seed_material = {
        "decisions": decision_document,
        "sources": [
            {
                "id": item.control_id,
                "path": stable_path(item.catalog_path),
                "sha256": item.catalog_digest,
            }
            for item in controls
        ],
        "target": identifier_document,
        "direction": "iso-to-dora",
        "generator": "generate_iso_mapping.py/1.0.0",
    }
    seed = hashlib.sha256(canonical_json(seed_material)).hexdigest()
    root = ET.Element(
        qname("mapping-collection"),
        {"uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"iso-dora-mapping:{seed}"))},
    )
    metadata = decision_document["mapping"]
    _metadata(
        root,
        f"ISO/IEC 27001:2022+A1:2024 to DORA derived mapping",
        metadata["version"],
        metadata["lastModified"],
    )
    provenance = ET.SubElement(
        root,
        qname("provenance"),
        {
            "method": "derived",
            "matching-rationale": "semantic",
            "status": "complete" if complete else "partial",
        },
    )
    description = ET.SubElement(provenance, qname("mapping-description"))
    ET.SubElement(description, qname("p")).text = (
        "Derived, non-authoritative ISO-identifier-source to DORA-target view. "
        "Every entry is the mechanical inverse of a reviewed decision in the "
        "canonical DORA-to-ISO decision source."
    )
    _prop(provenance, "mapping-direction", "iso-to-dora")
    _prop(provenance, "mapping-authority", "derived-non-authoritative")
    if decision_path is not None:
        decision_href = Path(
            os.path.relpath(decision_path, reverse_mapping_path.parent)
        ).as_posix()
        ET.SubElement(
            provenance,
            qname("link"),
            {"href": decision_href, "rel": "canonical-decision-source"},
        )
    forward_href = Path(
        os.path.relpath(forward_mapping_path, reverse_mapping_path.parent)
    ).as_posix()
    ET.SubElement(
        provenance,
        qname("link"),
        {"href": forward_href, "rel": "derived-from"},
    )

    by_catalog: dict[Path, list[Mapping[str, Any]]] = {}
    for decision in decisions:
        target = control_lookup[decision["sourceControlId"]]
        by_catalog.setdefault(target.catalog_path, []).append(decision)
    for catalog_path in sorted(by_catalog, key=lambda item: stable_path(item)):
        catalog_decisions = sorted(
            by_catalog[catalog_path],
            key=lambda item: (
                item["sourceControlId"],
                item["relationship"],
                tuple(item["targetIdentifiers"]),
            ),
        )
        target = control_lookup[catalog_decisions[0]["sourceControlId"]]
        mapping_seed = f"{seed}:{stable_path(catalog_path)}"
        mapping = ET.SubElement(
            root,
            qname("mapping"),
            {
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, mapping_seed)),
                "method": "derived",
                "matching-rationale": "semantic",
                "status": "complete" if complete else "partial",
            },
        )
        source_href = Path(
            os.path.relpath(locator_path, reverse_mapping_path.parent)
        ).as_posix()
        ET.SubElement(
            mapping,
            qname("source-resource"),
            {"type": "catalog", "href": source_href},
        )
        target_href = Path(
            os.path.relpath(catalog_path, reverse_mapping_path.parent)
        ).as_posix()
        ET.SubElement(
            mapping,
            qname("target-resource"),
            {"type": "catalog", "href": target_href},
        )
        for index, decision in enumerate(catalog_decisions):
            map_seed = canonical_json(
                {"mapping": mapping_seed, "index": index, "decision": decision}
            ).decode("utf-8")
            map_element = ET.SubElement(
                mapping,
                qname("map"),
                {
                    "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, map_seed)),
                    "matching-rationale": decision["matchingRationale"],
                },
            )
            ET.SubElement(map_element, qname("relationship")).text = (
                inverse_relationship(decision["relationship"])
            )
            source_identifiers = decision["targetIdentifiers"]
            if source_identifiers == ["*"]:
                source_identifiers = sorted(identifier_lookup)
            for identifier in source_identifiers:
                ET.SubElement(
                    map_element,
                    qname("source"),
                    {"type": "control", "id-ref": identifier_lookup[identifier]},
                )
            ET.SubElement(
                map_element,
                qname("target"),
                {"type": "control", "id-ref": decision["sourceControlId"]},
            )
            _decision_props(
                map_element,
                decision,
                identifier_document["designation"],
                target.catalog_version,
            )
            _prop(
                map_element,
                "original-forward-relationship",
                decision["relationship"],
            )
            remarks = ET.SubElement(map_element, qname("remarks"))
            ET.SubElement(remarks, qname("p")).text = decision["rationale"]
    return xml_bytes(root)


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(payload)
        temporary_path = Path(temporary.name)
    temporary_path.replace(path)


def write_or_check(path: Path, payload: bytes, check: bool) -> bool:
    if check:
        if not path.exists():
            print(f"missing generated artifact: {path}", file=sys.stderr)
            return False
        if path.read_bytes() != payload:
            print(f"generated artifact drift: {path}", file=sys.stderr)
            return False
        return True
    _atomic_write(path, payload)
    print(f"generated {path}")
    return True


def remove_or_check_absent(path: Path, check: bool) -> bool:
    if not path.exists():
        return True
    if check:
        print(
            f"unexpected generated artifact without reviewed decisions: {path}",
            file=sys.stderr,
        )
        return False
    path.unlink()
    print(f"removed stale {path}")
    return True


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identifiers", type=Path, default=DEFAULT_IDENTIFIERS)
    parser.add_argument("--decisions", type=Path, default=DEFAULT_DECISIONS)
    parser.add_argument(
        "--catalog-dir",
        action="append",
        type=Path,
        help="DORA catalog file or recursive root; may be supplied more than once",
    )
    parser.add_argument("--locator-output", type=Path, default=DEFAULT_LOCATOR)
    parser.add_argument("--mapping-output", type=Path, default=DEFAULT_MAPPING)
    parser.add_argument(
        "--reverse-mapping-output",
        type=Path,
        default=DEFAULT_REVERSE_MAPPING,
    )
    parser.add_argument("--coverage-output", type=Path, default=DEFAULT_COVERAGE)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--release-ready",
        action="store_true",
        help="fail unless every DORA obligation has a reviewed disposition",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        identifier_document = load_json(args.identifiers.resolve())
        locator_payload, identifier_lookup = build_locator(identifier_document)
        roots = (
            [path.resolve() for path in args.catalog_dir]
            if args.catalog_dir
            else list(DEFAULT_CATALOG_ROOTS)
        )
        controls, discovery_errors = discover_dora_controls(roots)
        decision_document = load_json(args.decisions.resolve())
        decisions, validation_errors = validate_decisions(
            decision_document, controls, identifier_lookup
        )
        discovery_validation_errors = [
            {"kind": "catalog-integrity", "message": message}
            for message in discovery_errors
        ]
        unreviewed = [
            error
            for error in validation_errors
            if error.get("kind") == "unmapped-dora-control"
        ]
        hard_errors = discovery_validation_errors + [
            error
            for error in validation_errors
            if error.get("kind") != "unmapped-dora-control"
        ]
        if not controls:
            hard_errors.append(
                {
                    "kind": "no-dora-controls",
                    "message": "no DORA controls were discovered under the configured roots",
                }
            )
        covered = {decision["sourceControlId"] for decision in decisions}
        coverage = {
            "$schema": "../dora-to-iso.coverage.schema.json",
            "schemaVersion": "1.0.0",
            "complete": not hard_errors and not unreviewed,
            "releaseBlocking": bool(hard_errors or unreviewed),
            "sourceControlCount": len(controls),
            "coveredSourceControlCount": len(
                covered & {control.control_id for control in controls}
            ),
            "unreviewedSourceControlCount": len(unreviewed),
            "equalToDecisionCount": sum(
                decision["relationship"] == "equal-to" for decision in decisions
            ),
            "target": {
                "designation": identifier_document["designation"],
                "identifierCount": len(identifier_lookup),
                "contentPolicy": "identifier-only",
            },
            "sources": [
                {
                    "controlId": control.control_id,
                    "catalog": stable_path(control.catalog_path),
                    "catalogVersion": control.catalog_version,
                    "catalogSha256": control.catalog_digest,
                    "dispositionCount": sum(
                        decision["sourceControlId"] == control.control_id
                        for decision in decisions
                    ),
                    "status": (
                        "reviewed" if control.control_id in covered else "unreviewed"
                    ),
                }
                for control in controls
            ],
            "errors": hard_errors,
            "releaseBlockers": unreviewed,
        }
        outputs_ok = write_or_check(
            args.locator_output.resolve(), locator_payload, args.check
        )
        outputs_ok &= write_or_check(
            args.coverage_output.resolve(), pretty_json(coverage), args.check
        )
        if hard_errors:
            print(
                f"mapping generation blocked by {len(hard_errors)} validation error(s)",
                file=sys.stderr,
            )
            return 2 if outputs_ok else 1
        mapping_output = args.mapping_output.resolve()
        reverse_mapping_output = args.reverse_mapping_output.resolve()
        if decisions:
            mapping_payload = build_mapping(
                decision_document,
                decisions,
                controls,
                identifier_document,
                identifier_lookup,
                args.locator_output.resolve(),
                mapping_output,
                complete=not unreviewed,
                decision_path=args.decisions.resolve(),
            )
            outputs_ok &= write_or_check(mapping_output, mapping_payload, args.check)
            reverse_mapping_payload = build_reverse_mapping(
                decision_document,
                decisions,
                controls,
                identifier_document,
                identifier_lookup,
                args.locator_output.resolve(),
                mapping_output,
                reverse_mapping_output,
                complete=not unreviewed,
                decision_path=args.decisions.resolve(),
            )
            outputs_ok &= write_or_check(
                reverse_mapping_output,
                reverse_mapping_payload,
                args.check,
            )
        else:
            outputs_ok &= remove_or_check_absent(mapping_output, args.check)
            outputs_ok &= remove_or_check_absent(reverse_mapping_output, args.check)
        if args.release_ready and unreviewed:
            print(
                f"release finalization blocked by {len(unreviewed)} unreviewed DORA control(s)",
                file=sys.stderr,
            )
            return 2 if outputs_ok else 1
        return 0 if outputs_ok else 1
    except MappingGenerationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
