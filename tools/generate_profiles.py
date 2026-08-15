#!/usr/bin/env python3
"""Generate deterministic DORA OSCAL profiles and selection-only resolved catalogs.

The generator intentionally fails closed. A catalog control must identify its actor
or cite an applicability rule that identifies the actor. Any context fact required
by a potentially applicable control must be resolved before OSCAL artifacts are
written. Decision and unresolved ledgers are written even when finalization fails.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


OSCAL_NS = "http://csrc.nist.gov/ns/oscal/1.0"
DORA_NS = "https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora"
OSCAL_VERSION = "1.2.3"
NS = {"o": OSCAL_NS}
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RULES = REPO_ROOT / "rules" / "applicability-rules.json"
DEFAULT_SCHEMA = REPO_ROOT / "rules" / "applicability-context.schema.json"
DEFAULT_LIBRARY = REPO_ROOT / "profiles" / "profile-library.json"
DEFAULT_MATRIX = REPO_ROOT / "profiles" / "profile-matrix.json"

ET.register_namespace("", OSCAL_NS)


class ProfileGenerationError(Exception):
    """A deterministic, user-actionable profile-generation error."""


@dataclass(frozen=True)
class Catalog:
    path: Path
    tree: ET.ElementTree
    digest: str
    title: str


@dataclass(frozen=True)
class ControlRecord:
    catalog: Catalog
    control: ET.Element
    control_id: str
    properties: Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class Evaluation:
    state: bool | None
    fields: tuple[str, ...]


ACTORS = {
    "financial-entity",
    "ict-third-party-service-provider",
    "critical-ict-third-party-provider",
    "competent-authority",
    "lead-overseer",
    "joint-examination-team",
    "member-state",
    "management-body",
    "european-supervisory-authorities",
    "tlpt-tester",
    "tlpt-authority",
    "tlpt-designated-financial-entity",
    "european-commission",
}

ACTOR_ALIASES = {
    "financial-entities": "financial-entity",
    "ict-third-party-provider": "ict-third-party-service-provider",
    "critical-ict-provider": "critical-ict-third-party-provider",
    "critical-ict-third-party-service-provider": "critical-ict-third-party-provider",
}

FINANCIAL_CONTEXT_ACTORS = {
    "financial-entity",
    "management-body",
    "tlpt-designated-financial-entity",
}


def qname(local: str) -> str:
    return f"{{{OSCAL_NS}}}{local}"


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def stable_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def pretty_json(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")


def xml_bytes(root: ET.Element) -> bytes:
    ET.indent(root, space="  ")
    payload = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return payload + (b"" if payload.endswith(b"\n") else b"\n")


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProfileGenerationError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ProfileGenerationError(f"invalid JSON in {path}: {exc}") from exc


def _is_boolean_or_none(value: Any) -> bool:
    return value is None or isinstance(value, bool)


def _parse_datetime(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def validate_context(
    context: Mapping[str, Any], schema_path: Path = DEFAULT_SCHEMA
) -> list[str]:
    """Validate the context without requiring a third-party JSON Schema package."""

    schema = load_json(schema_path)
    required = schema["required"]
    allowed = set(schema["properties"])
    errors: list[str] = []

    for name in required:
        if name not in context:
            errors.append(f"missing required context field: {name}")
    for name in context:
        if name not in allowed:
            errors.append(f"unknown context field: {name}")
    if errors:
        return errors

    if context["schemaVersion"] != "1.0.0":
        errors.append("schemaVersion must be 1.0.0")

    profile = context["profile"]
    if not isinstance(profile, Mapping):
        errors.append("profile must be an object")
    else:
        profile_required = {"id", "title", "version", "lastModified"}
        missing = sorted(profile_required - set(profile))
        extra = sorted(set(profile) - profile_required)
        errors.extend(f"missing required profile field: {name}" for name in missing)
        errors.extend(f"unknown profile field: {name}" for name in extra)
        if "id" in profile and (
            not isinstance(profile["id"], str)
            or re.fullmatch(r"[a-z][a-z0-9-]{2,127}", profile["id"]) is None
        ):
            errors.append("profile.id must be a lower-case OSCAL-safe identifier")
        for name in ("title", "version"):
            if name in profile and (
                not isinstance(profile[name], str) or not profile[name].strip()
            ):
                errors.append(f"profile.{name} must be a non-empty string")
        if "lastModified" in profile and not _parse_datetime(profile["lastModified"]):
            errors.append("profile.lastModified must include a timezone")

    actor = context["actor"]
    if actor not in ACTORS:
        errors.append(f"actor is not supported: {actor!r}")

    entity_types = set(schema["$defs"]["financialEntityType"]["enum"])
    financial_type = context["financialEntityType"]
    if actor in FINANCIAL_CONTEXT_ACTORS:
        if financial_type not in entity_types:
            errors.append("financialEntityType is required for a financial entity")
    elif financial_type is not None:
        errors.append("financialEntityType must be null for a non-financial actor")

    exclusion = context["article2Exclusion"]
    if not isinstance(exclusion, Mapping) or set(exclusion) != {"excluded", "basis"}:
        errors.append("article2Exclusion must contain exactly excluded and basis")
    else:
        if not _is_boolean_or_none(exclusion["excluded"]):
            errors.append("article2Exclusion.excluded must be boolean or null")
        if exclusion["basis"] is not None and not isinstance(exclusion["basis"], str):
            errors.append("article2Exclusion.basis must be a string or null")
        if exclusion["excluded"] is True and not exclusion["basis"]:
            errors.append("article2Exclusion.basis is required when excluded is true")
        if actor in FINANCIAL_CONTEXT_ACTORS and not isinstance(exclusion["excluded"], bool):
            errors.append(
                "article2Exclusion.excluded must be decided for a financial entity"
            )

    for name in (
        "microenterprise",
        "article16Eligible",
        "paymentServices",
        "tlptDesignated",
        "criticalIctProviderDesignated",
        "article45Participant",
        "criticalOrImportantFunctions",
    ):
        if not _is_boolean_or_none(context[name]):
            errors.append(f"{name} must be boolean or null")

    if actor in FINANCIAL_CONTEXT_ACTORS:
        for name in ("microenterprise", "article16Eligible"):
            if not isinstance(context[name], bool):
                errors.append(f"{name} must be decided for a financial entity")
        if context["groupLevel"] not in {
            "entity",
            "sub-consolidated",
            "consolidated",
        }:
            errors.append("groupLevel must be decided for a financial entity")
    elif context["groupLevel"] not in {
        None,
        "entity",
        "sub-consolidated",
        "consolidated",
    }:
        errors.append("groupLevel has an unsupported value")

    member_state = context["memberState"]
    if member_state is not None and (
        not isinstance(member_state, str)
        or re.fullmatch(r"[A-Z]{2}", member_state) is None
    ):
        errors.append("memberState must be an ISO 3166-1 alpha-2 code or null")
    authority = context["competentAuthority"]
    if authority is not None and (
        not isinstance(authority, str) or not authority.strip()
    ):
        errors.append("competentAuthority must be a non-empty string or null")

    if (
        actor == "critical-ict-third-party-provider"
        and context["criticalIctProviderDesignated"] is not True
    ):
        errors.append(
            "criticalIctProviderDesignated must be true for the critical-provider actor"
        )
    return errors


def _catalog_title(root: ET.Element, path: Path) -> str:
    title = root.find("o:metadata/o:title", NS)
    return title.text.strip() if title is not None and title.text else path.stem


def discover_catalogs(roots: Sequence[Path]) -> list[Catalog]:
    paths: set[Path] = set()
    for root in roots:
        resolved = root.resolve()
        if resolved.is_file() and resolved.suffix.lower() == ".xml":
            paths.add(resolved)
        elif resolved.is_dir():
            paths.update(path.resolve() for path in resolved.rglob("*.xml"))

    catalogs: list[Catalog] = []
    for path in sorted(paths, key=lambda item: item.as_posix().lower()):
        try:
            payload = path.read_bytes()
            tree = ET.ElementTree(ET.fromstring(payload))
        except (OSError, ET.ParseError) as exc:
            raise ProfileGenerationError(f"cannot parse catalog candidate {path}: {exc}") from exc
        root = tree.getroot()
        if root.tag != qname("catalog"):
            continue
        catalogs.append(
            Catalog(
                path=path,
                tree=tree,
                digest=hashlib.sha256(payload).hexdigest(),
                title=_catalog_title(root, path),
            )
        )
    return catalogs


def _direct_props(element: ET.Element) -> dict[str, tuple[str, ...]]:
    values: dict[str, list[str]] = {}
    for prop in element.findall("o:prop", NS):
        if prop.get("ns") != DORA_NS:
            continue
        name = prop.get("name")
        value = prop.get("value")
        if name and value is not None:
            values.setdefault(name, []).append(value)
    return {name: tuple(items) for name, items in values.items()}


def _merge_props(
    inherited: Mapping[str, tuple[str, ...]], current: Mapping[str, tuple[str, ...]]
) -> dict[str, tuple[str, ...]]:
    merged = {name: list(values) for name, values in inherited.items()}
    for name, values in current.items():
        merged.setdefault(name, []).extend(values)
    return {name: tuple(dict.fromkeys(values)) for name, values in merged.items()}


def collect_controls(catalogs: Sequence[Catalog]) -> tuple[list[ControlRecord], list[str]]:
    records: list[ControlRecord] = []
    problems: list[str] = []
    seen: dict[str, Path] = {}

    def walk(
        catalog: Catalog,
        element: ET.Element,
        inherited: Mapping[str, tuple[str, ...]],
    ) -> None:
        effective = _merge_props(inherited, _direct_props(element))
        for child in element:
            if child.tag == qname("group"):
                walk(catalog, child, effective)
            elif child.tag == qname("control"):
                control_props = _merge_props(effective, _direct_props(child))
                control_id = child.get("id")
                if not control_id:
                    problems.append(f"control without id in {catalog.path}")
                else:
                    if control_id in seen:
                        problems.append(
                            f"duplicate control id {control_id}: {seen[control_id]} and {catalog.path}"
                        )
                    else:
                        seen[control_id] = catalog.path
                    records.append(
                        ControlRecord(catalog, child, control_id, control_props)
                    )
                walk(catalog, child, control_props)

    for catalog in catalogs:
        walk(catalog, catalog.tree.getroot(), {})
    return records, problems


def _get_field(context: Mapping[str, Any], dotted_name: str) -> Any:
    value: Any = context
    for part in dotted_name.split("."):
        if not isinstance(value, Mapping) or part not in value:
            return None
        value = value[part]
    return value


def evaluate_expression(expression: Mapping[str, Any], context: Mapping[str, Any]) -> Evaluation:
    if "field" in expression:
        field = expression["field"]
        value = _get_field(context, field)
        if value is None:
            return Evaluation(None, (field,))
        if "equals" in expression:
            return Evaluation(value == expression["equals"], (field,))
        if "in" in expression:
            return Evaluation(value in expression["in"], (field,))
        raise ProfileGenerationError(f"rule field {field!r} has no supported operator")

    if "all" in expression:
        evaluations = [evaluate_expression(item, context) for item in expression["all"]]
        fields = tuple(dict.fromkeys(field for result in evaluations for field in result.fields))
        if any(result.state is False for result in evaluations):
            return Evaluation(False, fields)
        if any(result.state is None for result in evaluations):
            return Evaluation(None, fields)
        return Evaluation(True, fields)

    if "any" in expression:
        evaluations = [evaluate_expression(item, context) for item in expression["any"]]
        fields = tuple(dict.fromkeys(field for result in evaluations for field in result.fields))
        if any(result.state is True for result in evaluations):
            return Evaluation(True, fields)
        if any(result.state is None for result in evaluations):
            return Evaluation(None, fields)
        return Evaluation(False, fields)

    if "not" in expression:
        result = evaluate_expression(expression["not"], context)
        return Evaluation(None if result.state is None else not result.state, result.fields)
    raise ProfileGenerationError(f"unsupported applicability expression: {expression}")


def _normal_actor(value: str) -> str:
    return ACTOR_ALIASES.get(value, value)


def _actor_match(
    actors: Iterable[str], context: Mapping[str, Any], financial_types: set[str]
) -> bool:
    context_actor = context["actor"]
    entity_type = context["financialEntityType"]
    normalized = {_normal_actor(value) for value in actors}
    compatible_actors = {context_actor}
    if context_actor in {"financial-entity", "tlpt-designated-financial-entity"}:
        compatible_actors.update(
            {"financial-entity", "management-body", "tlpt-designated-financial-entity"}
        )
    elif context_actor == "critical-ict-third-party-provider":
        compatible_actors.add("ict-third-party-service-provider")
    return (
        "all" in normalized
        or bool(compatible_actors & normalized)
        or (
            context_actor == "financial-entity"
            and entity_type in normalized
            and entity_type in financial_types
        )
    )


def select_controls(
    records: Sequence[ControlRecord],
    context: Mapping[str, Any],
    rules_document: Mapping[str, Any],
    financial_types: set[str],
) -> tuple[list[ControlRecord], list[dict[str, Any]], list[dict[str, Any]]]:
    selected: list[ControlRecord] = []
    decisions: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    rules = rules_document["rules"]
    rule_families = rules_document.get("families", {})
    actor_rule_ids = set(ACTORS) | set(ACTOR_ALIASES)

    for record in records:
        props = record.properties
        legal_effects = set(props.get("legal-effect", ()))
        actors = props.get("actor", ())
        rule_ids = props.get("applicability-rule-id", ())
        reasons: list[str] = []
        unknown_fields: list[str] = []
        evaluated_rules: list[dict[str, Any]] = []

        if not legal_effects:
            state = "unresolved"
            reasons.append("missing-legal-effect-annotation")
        elif not legal_effects.intersection({"obligation", "authority-duty"}):
            state = "excluded"
            reasons.append("non-requirement-legal-effect")
        elif not actors and not actor_rule_ids.intersection(rule_ids):
            state = "unresolved"
            reasons.append("missing-actor-annotation")
        elif actors and not _actor_match(actors, context, financial_types):
            state = "excluded"
            reasons.append("actor-does-not-match")
        elif (
            context["actor"] in FINANCIAL_CONTEXT_ACTORS
            and context["article2Exclusion"]["excluded"] is True
        ):
            state = "excluded"
            reasons.append("article-2-exclusion")
        else:
            state = "included"
            entity_types = set(props.get("entity-type", ()))
            if entity_types and "all-financial-entities" not in entity_types:
                entity_type = context["financialEntityType"]
                if entity_type is None:
                    state = "unresolved"
                    reasons.append("entity-type-not-decided")
                    unknown_fields.append("financialEntityType")
                elif entity_type not in entity_types:
                    state = "excluded"
                    reasons.append("entity-type-does-not-match")

            direct_selectors = (
                ("group-level", "groupLevel"),
                ("member-state", "memberState"),
                ("competent-authority", "competentAuthority"),
            )
            if state == "included":
                for prop_name, field_name in direct_selectors:
                    permitted = set(props.get(prop_name, ()))
                    if not permitted:
                        continue
                    actual = context[field_name]
                    if actual is None:
                        state = "unresolved"
                        reasons.append(f"{field_name}-not-decided")
                        unknown_fields.append(field_name)
                        break
                    if actual not in permitted:
                        state = "excluded"
                        reasons.append(f"{field_name}-does-not-match")
                        break

            if state == "included":
                rule_results: dict[str, Evaluation] = {}
                unknown_rule_ids: list[str] = []
                for rule_id in rule_ids:
                    if rule_id not in rules:
                        unknown_rule_ids.append(rule_id)
                        evaluated_rules.append({"id": rule_id, "result": "unknown-rule"})
                        continue
                    evaluation = evaluate_expression(rules[rule_id]["expression"], context)
                    rule_results[rule_id] = evaluation
                    evaluated_rules.append(
                        {
                            "id": rule_id,
                            "result": (
                                "unresolved"
                                if evaluation.state is None
                                else "matched"
                                if evaluation.state
                                else "not-matched"
                            ),
                            "contextFields": list(evaluation.fields),
                        }
                    )
                if unknown_rule_ids:
                    state = "unresolved"
                    reasons.extend(
                        f"unknown-applicability-rule:{rule_id}"
                        for rule_id in unknown_rule_ids
                    )
                else:
                    assigned: set[str] = set()
                    components: list[tuple[str, bool | None, tuple[str, ...]]] = []
                    for family_name, family in rule_families.items():
                        members = [
                            rule_id
                            for rule_id in family.get("members", ())
                            if rule_id in rule_results
                        ]
                        if not members:
                            continue
                        assigned.update(members)
                        family_evaluations = [rule_results[member] for member in members]
                        fields = tuple(
                            dict.fromkeys(
                                field
                                for result in family_evaluations
                                for field in result.fields
                            )
                        )
                        states = [result.state for result in family_evaluations]
                        combination = family.get("combination")
                        if combination == "any":
                            family_state = (
                                True
                                if any(value is True for value in states)
                                else None
                                if any(value is None for value in states)
                                else False
                            )
                        elif combination == "all":
                            family_state = (
                                False
                                if any(value is False for value in states)
                                else None
                                if any(value is None for value in states)
                                else True
                            )
                        else:
                            raise ProfileGenerationError(
                                f"unsupported rule-family combination {combination!r}"
                            )
                        components.append((family_name, family_state, fields))
                    for rule_id, evaluation in rule_results.items():
                        if rule_id not in assigned:
                            components.append(
                                (rule_id, evaluation.state, evaluation.fields)
                            )
                    false_components = [
                        name for name, result, _ in components if result is False
                    ]
                    unresolved_components = [
                        (name, fields)
                        for name, result, fields in components
                        if result is None
                    ]
                    if false_components:
                        state = "excluded"
                        reasons.extend(
                            f"rule-does-not-match:{name}"
                            for name in false_components
                        )
                    elif unresolved_components:
                        state = "unresolved"
                        reasons.extend(
                            f"rule-input-not-decided:{name}"
                            for name, _ in unresolved_components
                        )
                        unknown_fields.extend(
                            field
                            for _, fields in unresolved_components
                            for field in fields
                            if _get_field(context, field) is None
                        )
                if rule_ids:
                    reasons.append("applicability-rules-evaluated")
            else:
                evaluated_rules = []

        decision = {
            "catalog": stable_path(record.catalog.path),
            "controlId": record.control_id,
            "decision": state,
            "reasons": reasons,
            "applicabilityRuleIds": list(rule_ids),
            "evaluatedRules": evaluated_rules,
            "proportionality": list(props.get("proportionality", ())),
        }
        decisions.append(decision)
        if state == "included":
            selected.append(record)
        elif state == "unresolved":
            issue = dict(decision)
            issue["unknownContextFields"] = sorted(set(unknown_fields))
            unresolved.append(issue)

    return selected, decisions, unresolved


def _metadata(parent: ET.Element, context: Mapping[str, Any], title_suffix: str = "") -> None:
    metadata = ET.SubElement(parent, qname("metadata"))
    profile = context["profile"]
    ET.SubElement(metadata, qname("title")).text = profile["title"] + title_suffix
    ET.SubElement(metadata, qname("last-modified")).text = profile["lastModified"]
    ET.SubElement(metadata, qname("version")).text = profile["version"]
    ET.SubElement(metadata, qname("oscal-version")).text = OSCAL_VERSION


def _document_seed(
    context: Mapping[str, Any], catalogs: Sequence[Catalog], selected: Sequence[ControlRecord]
) -> str:
    material = {
        "context": context,
        "catalogs": [
            {"path": stable_path(catalog.path), "sha256": catalog.digest}
            for catalog in catalogs
        ],
        "selected": [record.control_id for record in selected],
        "generator": "generate_profiles.py/1.0.0",
    }
    return hashlib.sha256(canonical_json(material)).hexdigest()


def build_profile(
    context: Mapping[str, Any],
    catalogs: Sequence[Catalog],
    selected: Sequence[ControlRecord],
    output_path: Path,
) -> bytes:
    seed = _document_seed(context, catalogs, selected)
    root = ET.Element(
        qname("profile"),
        {"uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"dora-profile:{seed}"))},
    )
    _metadata(root, context)
    selected_by_catalog: dict[Path, list[str]] = {}
    for record in selected:
        selected_by_catalog.setdefault(record.catalog.path, []).append(record.control_id)
    for catalog in catalogs:
        ids = sorted(set(selected_by_catalog.get(catalog.path, ())))
        if not ids:
            continue
        href = Path(os.path.relpath(catalog.path, output_path.parent)).as_posix()
        import_element = ET.SubElement(root, qname("import"), {"href": href})
        include = ET.SubElement(import_element, qname("include-controls"))
        for control_id in ids:
            ET.SubElement(include, qname("with-id")).text = control_id
    merge = ET.SubElement(root, qname("merge"))
    ET.SubElement(merge, qname("as-is")).text = "true"
    return xml_bytes(root)


def _strip_nested_controls(element: ET.Element) -> None:
    for child in list(element):
        if child.tag == qname("control"):
            element.remove(child)
        else:
            _strip_nested_controls(child)


def _safe_group_id(catalog: Catalog) -> str:
    stem = re.sub(r"[^a-z0-9-]+", "-", catalog.path.stem.lower()).strip("-")
    return f"source-{stem[:60]}-{catalog.digest[:8]}"


def build_resolved_catalog(
    context: Mapping[str, Any],
    catalogs: Sequence[Catalog],
    selected: Sequence[ControlRecord],
) -> bytes:
    seed = _document_seed(context, catalogs, selected)
    root = ET.Element(
        qname("catalog"),
        {"uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"dora-resolved:{seed}"))},
    )
    _metadata(root, context, " - resolved")
    selected_by_catalog: dict[Path, list[ControlRecord]] = {}
    for record in selected:
        selected_by_catalog.setdefault(record.catalog.path, []).append(record)
    for catalog in catalogs:
        records = selected_by_catalog.get(catalog.path, ())
        if not records:
            continue
        group = ET.SubElement(root, qname("group"), {"id": _safe_group_id(catalog)})
        ET.SubElement(group, qname("title")).text = catalog.title
        for record in sorted(records, key=lambda item: item.control_id):
            clone = copy.deepcopy(record.control)
            _strip_nested_controls(clone)
            group.append(clone)

    resources: dict[str, ET.Element] = {}
    for catalog in catalogs:
        for resource in catalog.tree.getroot().findall(
            "o:back-matter/o:resource", NS
        ):
            resource_uuid = resource.get("uuid")
            if resource_uuid and resource_uuid not in resources:
                resources[resource_uuid] = copy.deepcopy(resource)
    if resources:
        back_matter = ET.SubElement(root, qname("back-matter"))
        for resource_uuid in sorted(resources):
            back_matter.append(resources[resource_uuid])
    return xml_bytes(root)


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(payload)
        temporary_path = Path(temporary.name)
    temporary_path.replace(path)


def _write_or_check(path: Path, payload: bytes, check: bool) -> bool:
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


def generate_context(
    context_path: Path | None,
    catalogs: Sequence[Catalog],
    rules_document: Mapping[str, Any],
    schema_path: Path,
    output_dir: Path,
    resolved_dir: Path,
    check: bool,
    context_document: Mapping[str, Any] | None = None,
    context_source: str | None = None,
) -> tuple[bool, bool]:
    if context_document is None:
        if context_path is None:
            raise ProfileGenerationError("context path or document is required")
        loaded_context = load_json(context_path)
        if not isinstance(loaded_context, Mapping):
            raise ProfileGenerationError(f"context root must be an object: {context_path}")
        context = loaded_context
    else:
        context = context_document
    validation_errors = validate_context(context, schema_path)
    profile_id = (
        context.get("profile", {}).get(
            "id", context_path.stem if context_path is not None else "invalid-context"
        )
        if isinstance(context, Mapping)
        else context_path.stem
        if context_path is not None
        else "invalid-context"
    )
    records, catalog_problems = collect_controls(catalogs)
    schema = load_json(schema_path)
    financial_types = set(schema["$defs"]["financialEntityType"]["enum"])

    if validation_errors:
        selected: list[ControlRecord] = []
        decisions: list[dict[str, Any]] = []
        unresolved: list[dict[str, Any]] = [
            {"kind": "invalid-context", "message": message}
            for message in validation_errors
        ]
    elif not catalogs:
        selected = []
        decisions = []
        unresolved = [
            {
                "kind": "no-catalogs",
                "message": "no OSCAL catalogs were discovered under the configured roots",
            }
        ]
    else:
        selected, decisions, unresolved = select_controls(
            records, context, rules_document, financial_types
        )
        unresolved.extend(
            {"kind": "catalog-integrity", "message": message}
            for message in catalog_problems
        )
        if not selected and not unresolved:
            unresolved.append(
                {
                    "kind": "empty-profile",
                    "message": "the resolved context selected no controls",
                }
            )

    catalog_ledger = [
        {
            "path": stable_path(catalog.path),
            "sha256": catalog.digest,
            "title": catalog.title,
        }
        for catalog in catalogs
    ]
    ledger = {
        "schemaVersion": "1.0.0",
        "profileId": profile_id,
        "contextSource": context_source
        or (stable_path(context_path) if context_path is not None else "inline-context"),
        "context": context,
        "rulesVersion": rules_document.get("version"),
        "catalogs": catalog_ledger,
        "summary": {
            "included": sum(item.get("decision") == "included" for item in decisions),
            "excluded": sum(item.get("decision") == "excluded" for item in decisions),
            "unresolved": len(unresolved),
        },
        "decisions": decisions,
    }
    unresolved_report = {
        "schemaVersion": "1.0.0",
        "profileId": profile_id,
        "blocking": bool(unresolved),
        "count": len(unresolved),
        "issues": unresolved,
    }
    decision_path = output_dir / f"{profile_id}.decisions.json"
    unresolved_path = output_dir / f"{profile_id}.unresolved.json"
    outputs_ok = _write_or_check(decision_path, pretty_json(ledger), check)
    outputs_ok &= _write_or_check(unresolved_path, pretty_json(unresolved_report), check)

    if unresolved:
        print(
            f"{profile_id}: finalization blocked by {len(unresolved)} unresolved decision(s)",
            file=sys.stderr,
        )
        return outputs_ok, False

    profile_path = output_dir / f"{profile_id}_profile.xml"
    resolved_path = resolved_dir / f"{profile_id}.catalog.xml"
    outputs_ok &= _write_or_check(
        profile_path,
        build_profile(context, catalogs, selected, profile_path),
        check,
    )
    outputs_ok &= _write_or_check(
        resolved_path,
        build_resolved_catalog(context, catalogs, selected),
        check,
    )
    return outputs_ok, True


def _default_paths(library_path: Path, key: str) -> list[Path]:
    library = load_json(library_path)
    values = library[key]
    base = library_path.parent if key == "exampleContexts" else REPO_ROOT
    return [(base / value).resolve() for value in values]


def expand_profile_matrix(matrix_path: Path) -> dict[str, dict[str, Any]]:
    document = load_json(matrix_path)
    if not isinstance(document, Mapping) or document.get("schemaVersion") != "1.0.0":
        raise ProfileGenerationError("profile matrix must be a version 1.0.0 object")
    bases = document.get("bases")
    if not isinstance(bases, Mapping):
        raise ProfileGenerationError("profile matrix bases must be an object")
    version = document.get("version")
    last_modified = document.get("lastModified")
    contexts: dict[str, dict[str, Any]] = {}

    def add_context(
        entry: Mapping[str, Any], base_name: str, overlay: Mapping[str, Any]
    ) -> None:
        profile_id = entry.get("id")
        title = entry.get("title")
        if not isinstance(profile_id, str) or not isinstance(title, str):
            raise ProfileGenerationError("every matrix profile needs id and title")
        if profile_id in contexts:
            raise ProfileGenerationError(f"duplicate matrix profile id: {profile_id}")
        base = bases.get(base_name)
        if not isinstance(base, Mapping):
            raise ProfileGenerationError(f"unknown matrix base: {base_name}")
        context = copy.deepcopy(dict(base))
        context.update(copy.deepcopy(dict(overlay)))
        context["profile"] = {
            "id": profile_id,
            "title": title,
            "version": version,
            "lastModified": last_modified,
        }
        errors = validate_context(context)
        if errors:
            raise ProfileGenerationError(
                f"invalid matrix profile {profile_id}: {'; '.join(errors)}"
            )
        contexts[profile_id] = context

    financial_profiles = document.get("financialEntityProfiles")
    if not isinstance(financial_profiles, list):
        raise ProfileGenerationError("financialEntityProfiles must be an array")
    for entry in financial_profiles:
        if not isinstance(entry, Mapping):
            raise ProfileGenerationError("financialEntityProfiles entries must be objects")
        overlay = {"financialEntityType": entry.get("financialEntityType")}
        if "paymentServices" in entry:
            overlay["paymentServices"] = entry["paymentServices"]
        add_context(entry, "financial", overlay)

    named_profiles = document.get("namedProfiles")
    if not isinstance(named_profiles, list):
        raise ProfileGenerationError("namedProfiles must be an array")
    for entry in named_profiles:
        if not isinstance(entry, Mapping) or not isinstance(entry.get("context"), Mapping):
            raise ProfileGenerationError("namedProfiles entries need an object context")
        add_context(entry, entry.get("base"), entry["context"])
    return contexts


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--context",
        action="append",
        type=Path,
        help="applicability context JSON; may be supplied more than once",
    )
    parser.add_argument(
        "--catalog-dir",
        action="append",
        type=Path,
        help="catalog file or recursive discovery root; may be supplied more than once",
    )
    parser.add_argument("--rules", type=Path, default=DEFAULT_RULES)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--matrix", type=Path, default=DEFAULT_MATRIX)
    parser.add_argument(
        "--matrix-profile",
        action="append",
        help="materialize one named profile from the bounded profile matrix",
    )
    parser.add_argument(
        "--all-matrix-profiles",
        action="store_true",
        help="materialize every bounded named profile from the matrix",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=REPO_ROOT / "profiles" / "generated"
    )
    parser.add_argument(
        "--resolved-dir", type=Path, default=REPO_ROOT / "profiles" / "resolved"
    )
    parser.add_argument(
        "--check", action="store_true", help="compare output without rewriting files"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.context and (args.matrix_profile or args.all_matrix_profiles):
            raise ProfileGenerationError(
                "--context cannot be combined with matrix profile selection"
            )
        context_specs: list[tuple[Path | None, Mapping[str, Any] | None, str | None]]
        if args.matrix_profile or args.all_matrix_profiles:
            matrix_path = args.matrix.resolve()
            matrix_contexts = expand_profile_matrix(matrix_path)
            requested = (
                sorted(matrix_contexts)
                if args.all_matrix_profiles
                else list(dict.fromkeys(args.matrix_profile))
            )
            unknown = sorted(set(requested) - set(matrix_contexts))
            if unknown:
                raise ProfileGenerationError(
                    f"unknown matrix profile id(s): {', '.join(unknown)}"
                )
            context_specs = [
                (
                    None,
                    matrix_contexts[profile_id],
                    f"{stable_path(matrix_path)}#{profile_id}",
                )
                for profile_id in requested
            ]
        else:
            context_paths = (
                [path.resolve() for path in args.context]
                if args.context
                else _default_paths(args.library.resolve(), "exampleContexts")
            )
            context_specs = [(path, None, None) for path in context_paths]
        catalog_roots = (
            [path.resolve() for path in args.catalog_dir]
            if args.catalog_dir
            else _default_paths(args.library.resolve(), "sourceRoots")
        )
        rules_document = load_json(args.rules.resolve())
        if rules_document.get("namespace") != DORA_NS:
            raise ProfileGenerationError(
                f"rules namespace must be the canonical DORA namespace {DORA_NS}"
            )
        catalogs = discover_catalogs(catalog_roots)
        outputs_ok = True
        finalized = True
        for context_path, context_document, context_source in context_specs:
            context_ok, context_finalized = generate_context(
                context_path=context_path,
                catalogs=catalogs,
                rules_document=rules_document,
                schema_path=args.schema.resolve(),
                output_dir=args.output_dir.resolve(),
                resolved_dir=args.resolved_dir.resolve(),
                check=args.check,
                context_document=context_document,
                context_source=context_source,
            )
            outputs_ok &= context_ok
            finalized &= context_finalized
        if not outputs_ok:
            return 1
        if not finalized:
            return 2
        return 0
    except ProfileGenerationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
