from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OSCAL_NS = "http://csrc.nist.gov/ns/oscal/1.0"
DORA_NS = "https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora"
NS = {"o": OSCAL_NS}

SCENARIOS = {
    "full-scope": {
        "profile": "../../../profiles/generated/dora-financial-entity-full_profile.xml",
        "control": "dora-2022-2554-art-005-par-002-pt-a",
    },
    "article-16": {
        "profile": "../../../profiles/generated/dora-article-16_profile.xml",
        "control": "dora-2022-2554-art-016-par-001",
    },
    "critical-provider": {
        "profile": "../../../profiles/generated/dora-critical-provider_profile.xml",
        "control": "dora-2025-295-art-003-par-001",
    },
}


def parse(path: Path) -> ET.Element:
    return ET.parse(path).getroot()


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def test_generator_has_no_drift() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "tools/generate_examples.py"), "--check"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_expected_oscal_123_models_exist_and_have_unique_v4_uuids() -> None:
    expected_roots = {
        "component-definition",
        "system-security-plan",
        "assessment-plan",
        "assessment-results",
        "plan-of-action-and-milestones",
    }
    observed_roots: set[str] = set()
    documents = sorted((ROOT / "components/src").glob("*.xml"))
    documents += sorted((ROOT / "examples/src").glob("*/*.xml"))
    assert len(documents) == 15

    for path in documents:
        root = parse(path)
        observed_roots.add(local_name(root.tag))
        assert root.tag.startswith(f"{{{OSCAL_NS}}}")
        assert root.findtext("o:metadata/o:oscal-version", namespaces=NS) == "1.2.3"

        identifiers = [node.attrib["uuid"] for node in root.iter() if "uuid" in node.attrib]
        assert len(identifiers) == len(set(identifiers)), f"duplicate UUID definition in {path}"
        for identifier in identifiers:
            parsed = uuid.UUID(identifier)
            assert parsed.version == 4
            assert parsed.variant == uuid.RFC_4122

    assert observed_roots == expected_roots


def test_lifecycle_imports_and_representative_control_ids() -> None:
    for scenario, expected in SCENARIOS.items():
        example_dir = ROOT / "examples/src" / scenario
        ssp = parse(example_dir / "system-security-plan.xml")
        ap = parse(example_dir / "assessment-plan.xml")
        ar = parse(example_dir / "assessment-results.xml")
        poam = parse(example_dir / "plan-of-action-and-milestones.xml")

        assert ssp.find("o:import-profile", NS).attrib["href"] == expected["profile"]
        assert ap.find("o:import-ssp", NS).attrib["href"] == "system-security-plan.xml"
        assert ar.find("o:import-ap", NS).attrib["href"] == "assessment-plan.xml"
        assert poam.find("o:import-ssp", NS).attrib["href"] == "system-security-plan.xml"

        assert (example_dir / ap.find("o:import-ssp", NS).attrib["href"]).is_file()
        assert (example_dir / ar.find("o:import-ap", NS).attrib["href"]).is_file()
        assert (example_dir / poam.find("o:import-ssp", NS).attrib["href"]).is_file()

        for model in (ssp, ap, ar):
            selected = {
                node.attrib["control-id"]
                for node in model.findall(".//o:include-control", NS)
                + model.findall(".//o:implemented-requirement", NS)
            }
            assert expected["control"] in selected


def test_component_ssp_assessment_and_poam_references_are_consistent() -> None:
    for scenario in SCENARIOS:
        component = parse(ROOT / "components/src" / f"{scenario}_component-definition.xml")
        example_dir = ROOT / "examples/src" / scenario
        ssp = parse(example_dir / "system-security-plan.xml")
        ap = parse(example_dir / "assessment-plan.xml")
        ar = parse(example_dir / "assessment-results.xml")
        poam = parse(example_dir / "plan-of-action-and-milestones.xml")

        component_uuid = component.find("o:component", NS).attrib["uuid"]
        assert ssp.find("o:system-implementation/o:component", NS).attrib["uuid"] == component_uuid

        system_id = ssp.findtext("o:system-characteristics/o:system-id", namespaces=NS)
        assert poam.findtext("o:system-id", namespaces=NS) == system_id

        activity_uuid = ap.find("o:local-definitions/o:activity", NS).attrib["uuid"]
        associated = ap.find("o:task/o:associated-activity", NS)
        assert associated.attrib["activity-uuid"] == activity_uuid

        implementation_uuid = ssp.find(
            "o:control-implementation/o:implemented-requirement/o:by-component", NS
        ).attrib["uuid"]
        assert (
            ar.findtext(
                "o:result/o:finding/o:implementation-statement-uuid", namespaces=NS
            )
            == implementation_uuid
        )

        ar_observation = ar.find("o:result/o:observation", NS).attrib["uuid"]
        ar_risk = ar.find("o:result/o:risk", NS).attrib["uuid"]
        assert poam.find("o:observation", NS).attrib["uuid"] == ar_observation
        assert poam.find("o:risk", NS).attrib["uuid"] == ar_risk
        assert (
            ar.find("o:result/o:finding/o:related-observation", NS).attrib["observation-uuid"]
            == ar_observation
        )
        assert ar.find("o:result/o:finding/o:associated-risk", NS).attrib["risk-uuid"] == ar_risk
        assert poam.find("o:poam-item/o:related-observation", NS).attrib["observation-uuid"] == ar_observation
        assert poam.find("o:poam-item/o:associated-risk", NS).attrib["risk-uuid"] == ar_risk


def test_native_artifact_links_are_complete_and_hash_exact_bytes() -> None:
    referenced: set[Path] = set()
    documents = sorted((ROOT / "components/src").glob("*.xml"))
    documents += sorted((ROOT / "examples/src").glob("*/*.xml"))

    for document in documents:
        root = parse(document)
        for resource in root.findall(".//o:back-matter/o:resource", NS):
            id_prop = resource.find(
                f"o:prop[@ns='{DORA_NS}'][@name='external-artifact-id']", NS
            )
            if id_prop is None:
                continue
            rlink = resource.find("o:rlink", NS)
            assert rlink is not None
            target = (document.parent / rlink.attrib["href"]).resolve()
            assert target.is_relative_to((ROOT / "native-artifacts").resolve())
            assert target.is_file()
            referenced.add(target)

            hashes = rlink.findall("o:hash", NS)
            assert len(hashes) == 1
            assert hashes[0].attrib["algorithm"] == "SHA-256"
            assert hashes[0].text == hashlib.sha256(target.read_bytes()).hexdigest()
            assert id_prop.attrib["value"] in target.read_text(encoding="utf-8")

    native_files = {path.resolve() for path in (ROOT / "native-artifacts").glob("*/*") if path.is_file()}
    assert referenced == native_files


def test_native_artifacts_are_explicitly_sanitized() -> None:
    for path in sorted((ROOT / "native-artifacts").glob("*/*")):
        if path.suffix == ".json":
            payload = json.loads(path.read_text(encoding="utf-8"))
            assert payload["sample"] is True
            assert payload["contains_real_data"] is False
            assert payload["artifact_id"].startswith("DORA-NATIVE-")
        elif path.suffix == ".csv":
            with path.open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            assert rows
            assert all(row["sample"] == "true" for row in rows)
            assert all(row["contains_real_data"] == "false" for row in rows)
            assert all(row["artifact_id"].startswith("DORA-NATIVE-") for row in rows)
        else:
            raise AssertionError(f"unexpected native sample format: {path}")


def test_iso_reuse_is_identifier_only() -> None:
    full_scope = (ROOT / "components/src/full-scope_component-definition.xml").read_text(
        encoding="utf-8"
    )
    assert 'control-id="iso27001-2022-a-5.30"' in full_scope
    assert "licensed control text is intentionally omitted" in full_scope
    assert "does not establish DORA compliance" in full_scope
    assert "../../../mappings/generated" not in full_scope
    assert "../../mappings/generated/iso-iec-27001-2022_identifier_catalog.xml" in full_scope

    for scenario in ("article-16", "critical-provider"):
        content = (ROOT / "components/src" / f"{scenario}_component-definition.xml").read_text(
            encoding="utf-8"
        )
        assert "iso27001-2022-" not in content
