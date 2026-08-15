#!/usr/bin/env python3
"""Render deterministic, sanitized OSCAL 1.2.3 reference stacks.

The native DORA samples are deliberately kept outside OSCAL.  This generator
computes their byte-level SHA-256 digests and places resolvable links in OSCAL
back matter.  It does not download schemas, legal text, or licensed ISO text.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OSCAL_NS = "http://csrc.nist.gov/ns/oscal/1.0"
DORA_NS = "https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora"
OSCAL_VERSION = "1.2.3"
LAST_MODIFIED = "2026-08-15T00:00:00Z"
ISO_LOCATOR = ROOT / "mappings/generated/iso-iec-27001-2022_identifier_catalog.xml"
ISO_CONTROL_ID = "iso27001-2022-a-5.30"

ET.register_namespace("", OSCAL_NS)


@dataclass(frozen=True)
class NativeArtifact:
    filename: str
    artifact_id: str
    title: str
    media_type: str


@dataclass(frozen=True)
class Scenario:
    slug: str
    label: str
    actor: str
    entity_type: str
    entity_id: str
    organization: str
    system_name: str
    component_name: str
    profile_filename: str
    control_id: str
    implementation: str
    assessment: str
    observation: str
    risk: str
    remediation: str
    ssp_artifacts: tuple[NativeArtifact, ...]
    ap_artifacts: tuple[NativeArtifact, ...]
    ar_artifacts: tuple[NativeArtifact, ...]
    poam_artifacts: tuple[NativeArtifact, ...]
    iso_reuse: bool = False

    @property
    def profile(self) -> Path:
        return ROOT / "profiles/generated" / self.profile_filename

    @property
    def component_path(self) -> Path:
        return ROOT / "components/src" / f"{self.slug}_component-definition.xml"

    @property
    def example_dir(self) -> Path:
        return ROOT / "examples/src" / self.slug

    @property
    def native_dir(self) -> Path:
        return ROOT / "native-artifacts" / self.slug


SCENARIOS = (
    Scenario(
        slug="full-scope",
        label="Full-scope financial entity",
        actor="financial-entity",
        entity_type="credit-institution",
        entity_id="FICT-FE-001",
        organization="Fictional Financial Entity A",
        system_name="Fictional Payments Platform",
        component_name="Fictional Enterprise Resilience Service",
        profile_filename="dora-financial-entity-full_profile.xml",
        control_id="dora-2022-2554-art-005-par-002-pt-a",
        implementation=(
            "The fictional entity assigns documented ICT risk-management accountability "
            "and links the resulting records to its governance evidence index."
        ),
        assessment="Examine governance records and test that the assigned owner can retrieve them.",
        observation="The synthetic exercise found that one governance record lacked its scheduled review date.",
        risk="A missing review date could allow a fictional governance record to become stale.",
        remediation="Add and verify a review date in the fictional governance record.",
        ssp_artifacts=(
            NativeArtifact(
                "register-of-information-sample.csv",
                "DORA-NATIVE-FULL-ROI-001",
                "Sanitized register of information sample",
                "text/csv",
            ),
            NativeArtifact(
                "ict-contract-register-sample.csv",
                "DORA-NATIVE-FULL-CONTRACT-001",
                "Sanitized ICT contract register sample",
                "text/csv",
            ),
        ),
        ap_artifacts=(
            NativeArtifact(
                "evidence-index-sample.json",
                "DORA-NATIVE-FULL-EVIDENCE-001",
                "Sanitized evidence index sample",
                "application/json",
            ),
            NativeArtifact(
                "tlpt-summary-sample.json",
                "DORA-NATIVE-FULL-TLPT-001",
                "Sanitized TLPT summary sample",
                "application/json",
            ),
        ),
        ar_artifacts=(
            NativeArtifact(
                "major-ict-incident-report-sample.json",
                "DORA-NATIVE-FULL-INCIDENT-001",
                "Sanitized major ICT incident report sample",
                "application/json",
            ),
        ),
        poam_artifacts=(
            NativeArtifact(
                "remediation-tracker-sample.csv",
                "DORA-NATIVE-FULL-REMEDIATION-001",
                "Sanitized remediation tracker sample",
                "text/csv",
            ),
        ),
        iso_reuse=True,
    ),
    Scenario(
        slug="article-16",
        label="Article 16 simplified-framework financial entity",
        actor="financial-entity",
        entity_type="article-16-eligible-financial-entity",
        entity_id="FICT-FE-016",
        organization="Fictional Financial Entity B",
        system_name="Fictional Member Services Platform",
        component_name="Fictional Simplified ICT Risk Service",
        profile_filename="dora-article-16_profile.xml",
        control_id="dora-2022-2554-art-016-par-001",
        implementation=(
            "The fictional entity operates a simplified ICT risk-management process and "
            "records backup exercises in a bounded evidence index."
        ),
        assessment="Examine the simplified risk register and test restoration-record retrieval.",
        observation="The synthetic restoration record did not contain the expected retention date.",
        risk="Missing retention metadata could weaken the fictional entity's simplified evidence trail.",
        remediation="Record a retention date and repeat the fictional retrieval check.",
        ssp_artifacts=(
            NativeArtifact(
                "simplified-ict-risk-register-sample.csv",
                "DORA-NATIVE-ART16-RISK-001",
                "Sanitized simplified ICT risk register sample",
                "text/csv",
            ),
        ),
        ap_artifacts=(
            NativeArtifact(
                "evidence-index-sample.json",
                "DORA-NATIVE-ART16-EVIDENCE-001",
                "Sanitized evidence index sample",
                "application/json",
            ),
        ),
        ar_artifacts=(
            NativeArtifact(
                "incident-log-sample.json",
                "DORA-NATIVE-ART16-INCIDENT-001",
                "Sanitized incident log sample",
                "application/json",
            ),
        ),
        poam_artifacts=(
            NativeArtifact(
                "remediation-tracker-sample.csv",
                "DORA-NATIVE-ART16-REMEDIATION-001",
                "Sanitized remediation tracker sample",
                "text/csv",
            ),
        ),
    ),
    Scenario(
        slug="critical-provider",
        label="Critical ICT third-party provider oversight",
        actor="critical-ict-third-party-service-provider",
        entity_type="critical-ict-third-party-service-provider",
        entity_id="FICT-CTPP-001",
        organization="Fictional Critical ICT Provider C",
        system_name="Fictional Oversight Cooperation Service",
        component_name="Fictional Oversight Evidence Service",
        profile_filename="dora-critical-provider_profile.xml",
        control_id="dora-2025-295-art-003-par-001",
        implementation=(
            "The fictional provider maintains a remediation-reporting service through which a "
            "plan and its Lead Overseer timeline can be recorded and retrieved."
        ),
        assessment="Examine the remediation report and test retrieval of its oversight timeline.",
        observation="The synthetic examination found that the oversight timeline was not documented.",
        risk="An undocumented timeline could impair monitoring of a fictional remediation plan.",
        remediation="Document and verify the fictional remediation plan timeline.",
        ssp_artifacts=(
            NativeArtifact(
                "designation-record-sample.json",
                "DORA-NATIVE-CTPP-DESIGNATION-001",
                "Sanitized critical-provider designation sample",
                "application/json",
            ),
        ),
        ap_artifacts=(
            NativeArtifact(
                "oversight-examination-plan-sample.json",
                "DORA-NATIVE-CTPP-PLAN-001",
                "Sanitized oversight examination plan sample",
                "application/json",
            ),
            NativeArtifact(
                "evidence-index-sample.json",
                "DORA-NATIVE-CTPP-EVIDENCE-001",
                "Sanitized oversight evidence index sample",
                "application/json",
            ),
        ),
        ar_artifacts=(
            NativeArtifact(
                "oversight-findings-sample.json",
                "DORA-NATIVE-CTPP-FINDINGS-001",
                "Sanitized oversight findings sample",
                "application/json",
            ),
        ),
        poam_artifacts=(
            NativeArtifact(
                "remediation-tracker-sample.csv",
                "DORA-NATIVE-CTPP-REMEDIATION-001",
                "Sanitized oversight remediation tracker sample",
                "text/csv",
            ),
        ),
    ),
)


def q(name: str) -> str:
    return f"{{{OSCAL_NS}}}{name}"


def add(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    node = ET.SubElement(parent, q(tag), attrs)
    if text is not None:
        node.text = text
    return node


def add_markup(parent: ET.Element, name: str, text: str) -> ET.Element:
    node = add(parent, name)
    add(node, "p", text)
    return node


def add_prop(parent: ET.Element, name: str, value: str, *, namespace: str = DORA_NS) -> ET.Element:
    attrs = {"name": name, "value": value}
    if namespace:
        attrs["ns"] = namespace
    return add(parent, "prop", **attrs)


def stable_uuid(key: str) -> str:
    """Return a deterministic UUID carrying RFC 4122 version-4/variant bits."""
    raw = bytearray(hashlib.sha256(f"oscal-dora-example:{key}".encode()).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


def relative_uri(source: Path, target: Path) -> str:
    return os.path.relpath(target, start=source.parent).replace(os.sep, "/")


def document_bytes(root: ET.Element) -> bytes:
    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode", short_empty_elements=True)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n{body}\n').encode("utf-8")


def add_metadata(root: ET.Element, scenario: Scenario, document: str, role_id: str) -> None:
    metadata = add(root, "metadata")
    add(metadata, "title", f"{scenario.label} - {document} (sanitized example)")
    add(metadata, "published", LAST_MODIFIED)
    add(metadata, "last-modified", LAST_MODIFIED)
    add(metadata, "version", "1.0.0-example")
    add(metadata, "oscal-version", OSCAL_VERSION)
    add_prop(metadata, "sample-data", "true")
    add_prop(metadata, "scenario", scenario.slug)
    add_prop(metadata, "actor", scenario.actor)
    add_prop(metadata, "entity-type", scenario.entity_type)
    role = add(metadata, "role", id=role_id)
    add(role, "title", "Fictional system owner" if role_id == "system-owner" else "Fictional assessor")
    party_uuid = stable_uuid(f"{scenario.slug}:party:{role_id}")
    party = add(metadata, "party", uuid=party_uuid, type="organization")
    add(party, "name", scenario.organization)
    responsible = add(metadata, "responsible-party", **{"role-id": role_id})
    add(responsible, "party-uuid", party_uuid)
    remarks = add(metadata, "remarks")
    add(
        remarks,
        "p",
        "This artifact is fictional and sanitized. It contains no production configuration, "
        "personal data, secrets, supervisory decision, or evidence of compliance.",
    )


def add_resource_link(
    back_matter: ET.Element,
    output_path: Path,
    target_path: Path,
    *,
    key: str,
    title: str,
    media_type: str,
    artifact_id: str | None = None,
    digest: str | None = None,
) -> str:
    resource_uuid = stable_uuid(f"resource:{key}")
    resource = add(back_matter, "resource", uuid=resource_uuid)
    add(resource, "title", title)
    if artifact_id:
        add_prop(resource, "external-artifact-id", artifact_id)
        add_prop(resource, "sample-data", "true")
    rlink = add(
        resource,
        "rlink",
        href=relative_uri(output_path, target_path),
        **{"media-type": media_type},
    )
    if digest:
        add(rlink, "hash", digest, algorithm="SHA-256")
    return resource_uuid


def native_digest(scenario: Scenario, artifact: NativeArtifact) -> tuple[Path, str]:
    path = scenario.native_dir / artifact.filename
    if not path.is_file():
        raise FileNotFoundError(f"missing native sample: {path}")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def add_native_resources(
    back_matter: ET.Element,
    output_path: Path,
    scenario: Scenario,
    artifacts: tuple[NativeArtifact, ...],
) -> dict[str, str]:
    resources: dict[str, str] = {}
    for artifact in artifacts:
        target, digest = native_digest(scenario, artifact)
        resources[artifact.artifact_id] = add_resource_link(
            back_matter,
            output_path,
            target,
            key=f"{scenario.slug}:native:{artifact.filename}",
            title=artifact.title,
            media_type=artifact.media_type,
            artifact_id=artifact.artifact_id,
            digest=digest,
        )
    return resources


def build_component_definition(scenario: Scenario) -> bytes:
    output = scenario.component_path
    root = ET.Element(q("component-definition"), uuid=stable_uuid(f"{scenario.slug}:component-definition"))
    add_metadata(root, scenario, "Component Definition", "system-owner")

    component_uuid = stable_uuid(f"{scenario.slug}:component")
    component = add(root, "component", uuid=component_uuid, type="service")
    add(component, "title", scenario.component_name)
    add_markup(
        component,
        "description",
        "A fictional service used to demonstrate portable DORA implementation statements. "
        "It is not a product endorsement or a deployable configuration.",
    )
    add(component, "purpose", "Demonstrate reusable, non-sensitive OSCAL implementation content.")
    add_prop(component, "entity-type", scenario.entity_type)
    responsible = add(component, "responsible-role", **{"role-id": "system-owner"})
    add(responsible, "party-uuid", stable_uuid(f"{scenario.slug}:party:system-owner"))

    profile_resource_uuid = stable_uuid(f"resource:{scenario.slug}:profile")
    implementation = add(
        component,
        "control-implementation",
        uuid=stable_uuid(f"{scenario.slug}:component-control-implementation"),
        source=f"#{profile_resource_uuid}",
    )
    add_markup(implementation, "description", "Example implementation statements for the selected DORA profile.")
    requirement = add(
        implementation,
        "implemented-requirement",
        uuid=stable_uuid(f"{scenario.slug}:component-requirement"),
        **{"control-id": scenario.control_id},
    )
    add_markup(requirement, "description", scenario.implementation)
    add_prop(requirement, "implementation-provenance", "fictional-example")

    iso_resource_uuid: str | None = None
    if scenario.iso_reuse:
        iso_resource_uuid = stable_uuid(f"resource:{scenario.slug}:iso-locator")
        iso_impl = add(
            component,
            "control-implementation",
            uuid=stable_uuid(f"{scenario.slug}:iso-control-implementation"),
            source=f"#{iso_resource_uuid}",
        )
        add_markup(
            iso_impl,
            "description",
            "Identifier-only ISO/IEC 27001 reuse marker; licensed control text is intentionally omitted.",
        )
        iso_requirement = add(
            iso_impl,
            "implemented-requirement",
            uuid=stable_uuid(f"{scenario.slug}:iso-requirement"),
            **{"control-id": ISO_CONTROL_ID},
        )
        add_markup(
            iso_requirement,
            "description",
            "Existing organizational implementation is referenced only by its ISO control identifier. "
            "Licensed text is intentionally omitted, and the reference does not establish DORA compliance.",
        )
        add_prop(iso_requirement, "iso-control-id", ISO_CONTROL_ID)

    back_matter = add(root, "back-matter")
    profile_resource = add(back_matter, "resource", uuid=profile_resource_uuid)
    add(profile_resource, "title", f"Planned resolved {scenario.label} DORA profile")
    add(
        profile_resource,
        "rlink",
        href=relative_uri(output, scenario.profile),
        **{"media-type": "application/oscal.profile+xml"},
    )
    if iso_resource_uuid:
        iso_resource = add(back_matter, "resource", uuid=iso_resource_uuid)
        add(iso_resource, "title", "ISO/IEC 27001:2022 identifier-only locator")
        add_prop(iso_resource, "licensed-text-included", "false")
        add(
            iso_resource,
            "rlink",
            href=relative_uri(output, ISO_LOCATOR),
            **{"media-type": "application/oscal.catalog+xml"},
        )
    return document_bytes(root)


def build_ssp(scenario: Scenario, component_bytes: bytes) -> bytes:
    output = scenario.example_dir / "system-security-plan.xml"
    root = ET.Element(q("system-security-plan"), uuid=stable_uuid(f"{scenario.slug}:ssp"))
    add_metadata(root, scenario, "System Security Plan", "system-owner")
    add(root, "import-profile", href=relative_uri(output, scenario.profile))

    characteristics = add(root, "system-characteristics")
    system_uuid = stable_uuid(f"{scenario.slug}:system")
    add(characteristics, "system-id", system_uuid, **{"identifier-type": "http://ietf.org/rfc/rfc4122"})
    add(characteristics, "system-name", scenario.system_name)
    add_markup(
        characteristics,
        "description",
        "A sanitized reference boundary used only to demonstrate the OSCAL system lifecycle for DORA.",
    )
    add(characteristics, "date-authorized", "2026-01-01")
    add(characteristics, "security-sensitivity-level", "moderate")
    system_information = add(characteristics, "system-information")
    information_type = add(
        system_information,
        "information-type",
        uuid=stable_uuid(f"{scenario.slug}:information-type"),
    )
    add(information_type, "title", "Fictional operational resilience records")
    add_markup(
        information_type,
        "description",
        "Synthetic records that contain no customer, employee, provider, or supervisory data.",
    )
    confidentiality = add(information_type, "confidentiality-impact")
    add(confidentiality, "base", "fips-199-low")
    integrity = add(information_type, "integrity-impact")
    add(integrity, "base", "fips-199-moderate")
    availability = add(information_type, "availability-impact")
    add(availability, "base", "fips-199-moderate")
    impact = add(characteristics, "security-impact-level")
    add(impact, "security-objective-confidentiality", "low")
    add(impact, "security-objective-integrity", "moderate")
    add(impact, "security-objective-availability", "moderate")
    add(characteristics, "status", state="operational")
    boundary = add(characteristics, "authorization-boundary")
    add_markup(
        boundary,
        "description",
        "The example boundary contains only the fictional service represented by the linked component definition.",
    )

    system_implementation = add(root, "system-implementation")
    component_uuid = stable_uuid(f"{scenario.slug}:component")
    component = add(system_implementation, "component", uuid=component_uuid, type="service")
    add(component, "title", scenario.component_name)
    add_markup(component, "description", "Instantiation of the sanitized reference component.")
    add_prop(component, "source-component-definition", scenario.component_path.name)
    add(component, "status", state="operational")
    responsible = add(component, "responsible-role", **{"role-id": "system-owner"})
    add(responsible, "party-uuid", stable_uuid(f"{scenario.slug}:party:system-owner"))

    control_implementation = add(root, "control-implementation")
    add_markup(
        control_implementation,
        "description",
        "Sanitized system-level implementation of one representative obligation from the imported DORA profile.",
    )
    requirement_uuid = stable_uuid(f"{scenario.slug}:ssp-requirement")
    requirement = add(
        control_implementation,
        "implemented-requirement",
        uuid=requirement_uuid,
        **{"control-id": scenario.control_id},
    )
    add_prop(requirement, "external-entity-id", scenario.entity_id)
    if scenario.iso_reuse:
        add_prop(requirement, "iso-control-id", ISO_CONTROL_ID)
        add_prop(requirement, "iso-reuse-claim", "supporting-implementation-only")
    by_component = add(
        requirement,
        "by-component",
        uuid=stable_uuid(f"{scenario.slug}:implementation-statement"),
        **{"component-uuid": component_uuid},
    )
    add_markup(by_component, "description", scenario.implementation)
    add(by_component, "implementation-status", state="partial")

    back_matter = add(root, "back-matter")
    add_resource_link(
        back_matter,
        output,
        scenario.component_path,
        key=f"{scenario.slug}:component-definition",
        title=f"{scenario.label} component definition",
        media_type="application/oscal.component-definition+xml",
        digest=hashlib.sha256(component_bytes).hexdigest(),
    )
    add_native_resources(back_matter, output, scenario, scenario.ssp_artifacts)
    return document_bytes(root)


def add_reviewed_control(parent: ET.Element, scenario: Scenario, *, objectives: bool) -> None:
    reviewed = add(parent, "reviewed-controls")
    selection = add(reviewed, "control-selection")
    add(selection, "include-control", **{"control-id": scenario.control_id})
    if objectives:
        objective_selection = add(reviewed, "control-objective-selection")
        add(objective_selection, "include-all")


def build_assessment_plan(scenario: Scenario) -> bytes:
    output = scenario.example_dir / "assessment-plan.xml"
    root = ET.Element(q("assessment-plan"), uuid=stable_uuid(f"{scenario.slug}:assessment-plan"))
    add_metadata(root, scenario, "Assessment Plan", "assessor")
    add(root, "import-ssp", href="system-security-plan.xml")

    local = add(root, "local-definitions")
    activity_uuid = stable_uuid(f"{scenario.slug}:activity")
    activity = add(local, "activity", uuid=activity_uuid)
    add(activity, "title", "Review representative DORA implementation")
    add_markup(activity, "description", scenario.assessment)
    add_prop(activity, "method", "EXAMINE", namespace="")
    related = add(activity, "related-controls")
    selection = add(related, "control-selection")
    add(selection, "include-control", **{"control-id": scenario.control_id})
    responsible = add(activity, "responsible-role", **{"role-id": "assessor"})
    add(responsible, "party-uuid", stable_uuid(f"{scenario.slug}:party:assessor"))

    add_reviewed_control(root, scenario, objectives=True)
    subject = add(root, "assessment-subject", type="component")
    add_markup(subject, "description", "The fictional service component is the only assessment subject.")
    add(
        subject,
        "include-subject",
        **{"subject-uuid": stable_uuid(f"{scenario.slug}:component"), "type": "component"},
    )
    task = add(root, "task", uuid=stable_uuid(f"{scenario.slug}:assessment-task"), type="action")
    add(task, "title", "Execute the sanitized assessment activity")
    add_markup(task, "description", "Perform the examination without accessing production systems or real evidence.")
    associated = add(task, "associated-activity", **{"activity-uuid": activity_uuid})
    task_subject = add(associated, "subject", type="component")
    add(
        task_subject,
        "include-subject",
        **{"subject-uuid": stable_uuid(f"{scenario.slug}:component"), "type": "component"},
    )
    add(task, "responsible-role", **{"role-id": "assessor"})

    back_matter = add(root, "back-matter")
    add_native_resources(back_matter, output, scenario, scenario.ap_artifacts)
    return document_bytes(root)


def build_assessment_results(scenario: Scenario) -> bytes:
    output = scenario.example_dir / "assessment-results.xml"
    root = ET.Element(q("assessment-results"), uuid=stable_uuid(f"{scenario.slug}:assessment-results"))
    add_metadata(root, scenario, "Assessment Results", "assessor")
    add(root, "import-ap", href="assessment-plan.xml")

    result = add(root, "result", uuid=stable_uuid(f"{scenario.slug}:result"))
    add(result, "title", "Sanitized representative assessment result")
    add_markup(result, "description", "Synthetic result demonstrating observation, risk, and finding traceability.")
    add(result, "start", "2026-08-01T09:00:00Z")
    add(result, "end", "2026-08-01T10:00:00Z")
    add_reviewed_control(result, scenario, objectives=False)

    observation_uuid = stable_uuid(f"{scenario.slug}:observation")
    observation = add(result, "observation", uuid=observation_uuid)
    add(observation, "title", "Synthetic implementation observation")
    add_markup(observation, "description", scenario.observation)
    add(observation, "method", "EXAMINE")
    add(observation, "type", "finding")
    add(
        observation,
        "subject",
        **{"subject-uuid": stable_uuid(f"{scenario.slug}:component"), "type": "component"},
    )
    add(observation, "collected", "2026-08-01T09:30:00Z")

    risk_uuid = stable_uuid(f"{scenario.slug}:risk")
    risk = add(result, "risk", uuid=risk_uuid)
    add(risk, "title", "Synthetic evidence-maintenance risk")
    add_markup(risk, "description", scenario.risk)
    add_markup(risk, "statement", "This sample risk is illustrative and is not a risk determination about any entity.")
    add(risk, "status", "open")
    add(risk, "deadline", "2026-12-31T23:59:59Z")
    add(risk, "related-observation", **{"observation-uuid": observation_uuid})

    finding = add(result, "finding", uuid=stable_uuid(f"{scenario.slug}:finding"))
    add(finding, "title", "Synthetic representative finding")
    add_markup(finding, "description", scenario.observation)
    target = add(
        finding,
        "target",
        type="objective-id",
        **{"target-id": f"{scenario.control_id}_obj"},
    )
    add_markup(target, "description", "The fictional assessment objective was not fully satisfied.")
    add(target, "status", state="not-satisfied")
    add(
        finding,
        "implementation-statement-uuid",
        stable_uuid(f"{scenario.slug}:implementation-statement"),
    )
    add(finding, "related-observation", **{"observation-uuid": observation_uuid})
    add(finding, "associated-risk", **{"risk-uuid": risk_uuid})

    back_matter = add(root, "back-matter")
    add_native_resources(back_matter, output, scenario, scenario.ar_artifacts)
    return document_bytes(root)


def build_poam(scenario: Scenario, assessment_results_bytes: bytes) -> bytes:
    output = scenario.example_dir / "plan-of-action-and-milestones.xml"
    root = ET.Element(
        q("plan-of-action-and-milestones"),
        uuid=stable_uuid(f"{scenario.slug}:poam"),
    )
    add_metadata(root, scenario, "Plan of Action and Milestones", "system-owner")
    add(root, "import-ssp", href="system-security-plan.xml")
    add(
        root,
        "system-id",
        stable_uuid(f"{scenario.slug}:system"),
        **{"identifier-type": "http://ietf.org/rfc/rfc4122"},
    )

    observation_uuid = stable_uuid(f"{scenario.slug}:observation")
    observation = add(root, "observation", uuid=observation_uuid)
    add(observation, "title", "Synthetic implementation observation")
    add_markup(observation, "description", scenario.observation)
    add(observation, "method", "EXAMINE")
    add(observation, "type", "finding")
    add(
        observation,
        "subject",
        **{"subject-uuid": stable_uuid(f"{scenario.slug}:component"), "type": "component"},
    )
    add(observation, "collected", "2026-08-01T09:30:00Z")

    risk_uuid = stable_uuid(f"{scenario.slug}:risk")
    risk = add(root, "risk", uuid=risk_uuid)
    add(risk, "title", "Synthetic evidence-maintenance risk")
    add_markup(risk, "description", scenario.risk)
    add_markup(risk, "statement", "This sample risk is illustrative and is not a risk determination about any entity.")
    add(risk, "status", "open")
    add(risk, "deadline", "2026-12-31T23:59:59Z")
    response = add(risk, "response", uuid=stable_uuid(f"{scenario.slug}:risk-response"), lifecycle="planned")
    add(response, "title", "Synthetic remediation response")
    add_markup(response, "description", scenario.remediation)
    add_prop(response, "type", "mitigate", namespace="")
    task = add(response, "task", uuid=stable_uuid(f"{scenario.slug}:milestone"), type="milestone")
    add(task, "title", "Complete and verify the fictional remediation")
    add_markup(task, "description", scenario.remediation)
    timing = add(task, "timing")
    add(
        timing,
        "within-date-range",
        start="2026-09-01T00:00:00Z",
        end="2026-12-31T23:59:59Z",
    )
    add(risk, "related-observation", **{"observation-uuid": observation_uuid})

    item = add(root, "poam-item", uuid=stable_uuid(f"{scenario.slug}:poam-item"))
    add(item, "title", "Synthetic evidence-maintenance remediation")
    add_markup(item, "description", scenario.remediation)
    add_prop(item, "sample-data", "true")
    add(item, "related-observation", **{"observation-uuid": observation_uuid})
    add(item, "associated-risk", **{"risk-uuid": risk_uuid})

    back_matter = add(root, "back-matter")
    add_resource_link(
        back_matter,
        output,
        scenario.example_dir / "assessment-results.xml",
        key=f"{scenario.slug}:assessment-results",
        title=f"{scenario.label} assessment results",
        media_type="application/oscal.assessment-results+xml",
        digest=hashlib.sha256(assessment_results_bytes).hexdigest(),
    )
    add_native_resources(back_matter, output, scenario, scenario.poam_artifacts)
    return document_bytes(root)


def render_all() -> dict[Path, bytes]:
    outputs: dict[Path, bytes] = {}
    for scenario in SCENARIOS:
        component = build_component_definition(scenario)
        outputs[scenario.component_path] = component
        ssp = build_ssp(scenario, component)
        outputs[scenario.example_dir / "system-security-plan.xml"] = ssp
        ap = build_assessment_plan(scenario)
        outputs[scenario.example_dir / "assessment-plan.xml"] = ap
        ar = build_assessment_results(scenario)
        outputs[scenario.example_dir / "assessment-results.xml"] = ar
        poam = build_poam(scenario, ar)
        outputs[scenario.example_dir / "plan-of-action-and-milestones.xml"] = poam
    return outputs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if committed examples differ from deterministic output",
    )
    args = parser.parse_args(argv)

    try:
        outputs = render_all()
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.check:
        drift = []
        for path, expected in outputs.items():
            if not path.is_file():
                drift.append(f"missing: {path.relative_to(ROOT)}")
            elif path.read_bytes() != expected:
                drift.append(f"outdated: {path.relative_to(ROOT)}")
        if drift:
            print("reference-stack drift detected:", file=sys.stderr)
            for item in drift:
                print(f"  {item}", file=sys.stderr)
            return 1
        print(f"reference-stack check passed ({len(outputs)} OSCAL documents)")
        return 0

    changed = 0
    for path, content in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_bytes() != content:
            path.write_bytes(content)
            changed += 1
    print(f"rendered {len(outputs)} OSCAL documents ({changed} changed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
