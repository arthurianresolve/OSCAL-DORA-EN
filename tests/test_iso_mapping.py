import copy
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tools import generate_iso_mapping as mapping


NS = {"o": mapping.OSCAL_NS}


def write_dora_catalog(path: Path, control_id: str) -> None:
    root = ET.Element(mapping.qname("catalog"), {"uuid": "12345678-1234-4234-8234-123456789abc"})
    metadata = ET.SubElement(root, mapping.qname("metadata"))
    ET.SubElement(metadata, mapping.qname("title")).text = "DORA fixture"
    ET.SubElement(metadata, mapping.qname("last-modified")).text = "2026-08-15T00:00:00Z"
    ET.SubElement(metadata, mapping.qname("version")).text = "2022-2554.1"
    ET.SubElement(metadata, mapping.qname("oscal-version")).text = "1.2.3"
    group = ET.SubElement(root, mapping.qname("group"), {"id": "fixture"})
    ET.SubElement(group, mapping.qname("title")).text = "Fixture"
    control = ET.SubElement(group, mapping.qname("control"), {"id": control_id})
    ET.SubElement(control, mapping.qname("title")).text = "Fixture obligation"
    ET.SubElement(
        control,
        mapping.qname("prop"),
        {
            "ns": mapping.DORA_NS,
            "name": "legal-effect",
            "value": "obligation",
        },
    )
    part = ET.SubElement(
        control,
        mapping.qname("part"),
        {"id": control_id + "_smt", "name": "statement"},
    )
    ET.SubElement(part, mapping.qname("p")).text = "Fixture obligation."
    ET.indent(root)
    path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))


def append_dora_control(path: Path, control_id: str) -> None:
    tree = ET.parse(path)
    group = tree.getroot().find("o:group", NS)
    control = ET.SubElement(group, mapping.qname("control"), {"id": control_id})
    ET.SubElement(control, mapping.qname("title")).text = "Fixture obligation"
    ET.SubElement(
        control,
        mapping.qname("prop"),
        {
            "ns": mapping.DORA_NS,
            "name": "legal-effect",
            "value": "obligation",
        },
    )
    part = ET.SubElement(
        control,
        mapping.qname("part"),
        {"id": control_id + "_smt", "name": "statement"},
    )
    ET.SubElement(part, mapping.qname("p")).text = "Fixture obligation."
    ET.indent(tree)
    tree.write(path, encoding="utf-8", xml_declaration=True)


def decision_document(control_id: str, relationship: str = "intersects-with") -> dict:
    return {
        "schemaVersion": "1.0.0",
        "mapping": {
            "id": "test-dora-iso-mapping",
            "title": "Test DORA to ISO identifier mapping",
            "version": "1.0.0",
            "lastModified": "2026-08-15T00:00:00Z",
        },
        "decisions": [
            {
                "sourceControlId": control_id,
                "relationship": relationship,
                "targetIdentifiers": ["A.5.30"],
                "matchingRationale": "semantic",
                "rationale": "The source and target concepts overlap in this fixture.",
                "reviewer": "fixture-reviewer",
                "reviewedAt": "2026-08-15",
                "confidence": 0.8,
                "residualDoraGap": "DORA-specific legal scope remains.",
                "residualIsoGap": "ISO-specific control scope remains.",
            }
        ],
    }


class IsoMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.identifier_document = mapping.load_json(mapping.DEFAULT_IDENTIFIERS)
        cls.locator_payload, cls.identifiers = mapping.build_locator(
            cls.identifier_document
        )

    def test_locator_contains_only_identifiers_and_neutral_placeholders(self) -> None:
        root = ET.fromstring(self.locator_payload)
        controls = root.findall(".//o:control", NS)
        self.assertEqual(137, len(controls))
        self.assertEqual(
            "iso27001-2022-a-5.30", self.identifiers["A.5.30"]
        )
        for control in controls:
            self.assertEqual(mapping.PLACEHOLDER, control.findtext("o:title", namespaces=NS))
            self.assertEqual(
                mapping.PLACEHOLDER,
                control.findtext("o:part/o:p", namespaces=NS),
            )
            label = control.find("o:prop[@name='label']", NS)
            self.assertIsNotNone(label)
            self.assertIn(label.get("value"), self.identifiers)
        rendered = self.locator_payload.decode("utf-8")
        for prohibited in (
            "Threat intelligence",
            "Information security policies",
            "Access control",
            "Secure coding",
        ):
            self.assertNotIn(prohibited, rendered)

    def test_identifier_source_rejects_any_content_field(self) -> None:
        document = copy.deepcopy(self.identifier_document)
        document["controlTitles"] = {"A.5.30": "prohibited fixture content"}
        with self.assertRaises(mapping.MappingGenerationError):
            mapping.build_locator(document)

    def test_inverse_relationship_is_total_and_conservative(self) -> None:
        expected = {
            "subset-of": "superset-of",
            "superset-of": "subset-of",
            "equal-to": "equal-to",
            "equivalent-to": "equivalent-to",
            "intersects-with": "intersects-with",
            "no-relationship": "no-relationship",
        }
        self.assertEqual(mapping.RELATIONSHIPS, set(expected))
        for relationship, inverse in expected.items():
            self.assertEqual(inverse, mapping.inverse_relationship(relationship))
            self.assertEqual(
                relationship,
                mapping.inverse_relationship(
                    mapping.inverse_relationship(relationship)
                ),
            )
        with self.assertRaises(mapping.MappingGenerationError):
            mapping.inverse_relationship("similar-to")

    def test_both_directional_residual_gaps_are_required(self) -> None:
        control_id = "dora-2022-2554-art-005-par-002-pt-a"
        with tempfile.TemporaryDirectory() as directory_name:
            catalog_path = Path(directory_name) / "dora.xml"
            write_dora_catalog(catalog_path, control_id)
            controls, _ = mapping.discover_dora_controls([catalog_path])
            for missing_name in ("residualDoraGap", "residualIsoGap"):
                document = decision_document(control_id)
                del document["decisions"][0][missing_name]
                _, errors = mapping.validate_decisions(
                    document, controls, self.identifiers
                )
                self.assertTrue(
                    any(error["kind"] == "invalid-decision" for error in errors),
                    missing_name,
                )
            document = decision_document(control_id)
            document["decisions"][0]["residualIsoGap"] = "   "
            _, errors = mapping.validate_decisions(
                document, controls, self.identifiers
            )
            self.assertTrue(
                any(error["kind"] == "missing-review-data" for error in errors)
            )

    def test_mapping_is_dora_source_and_iso_target(self) -> None:
        control_id = "dora-2022-2554-art-005-par-002-pt-a"
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            catalog_path = directory / "dora.xml"
            locator_path = directory / "iso.xml"
            mapping_path = directory / "mapping.xml"
            write_dora_catalog(catalog_path, control_id)
            controls, problems = mapping.discover_dora_controls([catalog_path])
            self.assertFalse(problems)
            document = decision_document(control_id)
            decisions, errors = mapping.validate_decisions(
                document, controls, self.identifiers
            )
            self.assertFalse(errors)
            payload = mapping.build_mapping(
                document,
                decisions,
                controls,
                self.identifier_document,
                self.identifiers,
                locator_path,
                mapping_path,
                complete=True,
            )
            root = ET.fromstring(payload)
            self.assertEqual(mapping.qname("mapping-collection"), root.tag)
            self.assertEqual(
                "1.2.3", root.findtext("o:metadata/o:oscal-version", namespaces=NS)
            )
            self.assertEqual(
                control_id, root.find(".//o:source", NS).get("id-ref")
            )
            self.assertEqual(
                "iso27001-2022-a-5.30",
                root.find(".//o:target", NS).get("id-ref"),
            )
            self.assertEqual(
                "intersects-with",
                root.findtext(".//o:relationship", namespaces=NS),
            )
            self.assertEqual(
                "DORA-specific legal scope remains.",
                root.find(".//o:prop[@name='residual-dora-gap']", NS).get("value"),
            )
            self.assertEqual(
                "ISO-specific control scope remains.",
                root.find(".//o:prop[@name='residual-iso-gap']", NS).get("value"),
            )

            reverse_path = directory / "reverse-mapping.xml"
            reverse_payload = mapping.build_reverse_mapping(
                document,
                decisions,
                controls,
                self.identifier_document,
                self.identifiers,
                locator_path,
                mapping_path,
                reverse_path,
                complete=True,
                decision_path=directory / "decisions.json",
            )
            reverse = ET.fromstring(reverse_payload)
            self.assertEqual(
                "iso27001-2022-a-5.30",
                reverse.find(".//o:source", NS).get("id-ref"),
            )
            self.assertEqual(
                control_id,
                reverse.find(".//o:target", NS).get("id-ref"),
            )
            self.assertEqual(
                "derived",
                reverse.find("o:provenance", NS).get("method"),
            )
            self.assertEqual(
                "derived-non-authoritative",
                reverse.find(
                    "o:provenance/o:prop[@name='mapping-authority']", NS
                ).get("value"),
            )
            self.assertEqual(
                "intersects-with",
                reverse.find(
                    ".//o:prop[@name='original-forward-relationship']", NS
                ).get("value"),
            )
            self.assertEqual(
                2,
                len(reverse.findall("o:provenance/o:link", NS)),
            )

    def test_missing_dora_disposition_is_blocking(self) -> None:
        control_id = "dora-2022-2554-art-005-par-001"
        with tempfile.TemporaryDirectory() as directory_name:
            catalog_path = Path(directory_name) / "dora.xml"
            write_dora_catalog(catalog_path, control_id)
            controls, _ = mapping.discover_dora_controls([catalog_path])
            document = decision_document(control_id)
            document["decisions"] = []
            _, errors = mapping.validate_decisions(
                document, controls, self.identifiers
            )
            self.assertTrue(
                any(error["kind"] == "unmapped-dora-control" for error in errors)
            )

    def test_reverse_collection_uses_one_mapping_per_dora_catalog(self) -> None:
        first_id = "dora-2022-2554-art-005-par-001"
        second_id = "dora-2024-1774-art-006-par-001"
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            first_catalog = directory / "first.xml"
            second_catalog = directory / "second.xml"
            write_dora_catalog(first_catalog, first_id)
            write_dora_catalog(second_catalog, second_id)
            controls, problems = mapping.discover_dora_controls(
                [first_catalog, second_catalog]
            )
            self.assertFalse(problems)
            document = decision_document(first_id, "subset-of")
            second_decision = copy.deepcopy(document["decisions"][0])
            second_decision["sourceControlId"] = second_id
            second_decision["relationship"] = "superset-of"
            second_decision["targetIdentifiers"] = ["A.5.30", "A.5.31"]
            document["decisions"].append(second_decision)
            decisions, errors = mapping.validate_decisions(
                document, controls, self.identifiers
            )
            self.assertFalse(errors)
            payload = mapping.build_reverse_mapping(
                document,
                decisions,
                controls,
                self.identifier_document,
                self.identifiers,
                directory / "iso.xml",
                directory / "forward.xml",
                directory / "reverse.xml",
                complete=True,
                decision_path=directory / "decisions.json",
            )
            root = ET.fromstring(payload)
            mappings = root.findall("o:mapping", NS)
            self.assertEqual(2, len(mappings))
            self.assertEqual(
                {"first.xml", "second.xml"},
                {
                    Path(item.find("o:target-resource", NS).get("href")).name
                    for item in mappings
                },
            )
            for item in mappings:
                self.assertEqual(1, len(item.findall("o:source-resource", NS)))
                self.assertEqual(1, len(item.findall("o:target-resource", NS)))
                self.assertGreaterEqual(len(item.findall("o:map", NS)), 1)
            relationships = {
                item.findtext("o:relationship", namespaces=NS)
                for item in root.findall(".//o:map", NS)
            }
            self.assertEqual({"subset-of", "superset-of"}, relationships)
            multi_source_map = next(
                item
                for item in root.findall(".//o:map", NS)
                if item.find("o:target", NS).get("id-ref") == second_id
            )
            self.assertEqual(2, len(multi_source_map.findall("o:source", NS)))
            self.assertEqual(1, len(multi_source_map.findall("o:target", NS)))

    def test_equal_to_requires_specific_justification(self) -> None:
        control_id = "dora-2022-2554-art-005-par-001"
        with tempfile.TemporaryDirectory() as directory_name:
            catalog_path = Path(directory_name) / "dora.xml"
            write_dora_catalog(catalog_path, control_id)
            controls, _ = mapping.discover_dora_controls([catalog_path])
            document = decision_document(control_id, "equal-to")
            _, errors = mapping.validate_decisions(
                document, controls, self.identifiers
            )
            self.assertTrue(
                any(error["kind"] == "unjustified-equality" for error in errors)
            )
            document["decisions"][0]["equalityJustification"] = (
                "Fixture-only exact set equality was reviewed."
            )
            _, errors = mapping.validate_decisions(
                document, controls, self.identifiers
            )
            self.assertFalse(errors)

    def test_whole_catalog_no_relationship_expands_explicit_targets(self) -> None:
        control_id = "dora-2022-2554-art-099-par-001"
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            catalog_path = directory / "dora.xml"
            write_dora_catalog(catalog_path, control_id)
            controls, _ = mapping.discover_dora_controls([catalog_path])
            document = decision_document(control_id, "no-relationship")
            document["decisions"][0]["targetIdentifiers"] = ["*"]
            decisions, errors = mapping.validate_decisions(
                document, controls, self.identifiers
            )
            self.assertFalse(errors)
            payload = mapping.build_mapping(
                document,
                decisions,
                controls,
                self.identifier_document,
                self.identifiers,
                directory / "iso.xml",
                directory / "mapping.xml",
                complete=True,
            )
            root = ET.fromstring(payload)
            self.assertEqual(137, len(root.findall(".//o:target", NS)))
            reverse_payload = mapping.build_reverse_mapping(
                document,
                decisions,
                controls,
                self.identifier_document,
                self.identifiers,
                directory / "iso.xml",
                directory / "mapping.xml",
                directory / "reverse.xml",
                complete=True,
            )
            reverse = ET.fromstring(reverse_payload)
            self.assertEqual("no-relationship", reverse.findtext(
                ".//o:relationship", namespaces=NS
            ))
            self.assertEqual(137, len(reverse.findall(".//o:source", NS)))
            self.assertEqual(1, len(reverse.findall(".//o:target", NS)))

    def test_cli_render_and_check_are_deterministic(self) -> None:
        control_id = "dora-2022-2554-art-005-par-001"
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            catalog_path = directory / "dora.xml"
            decisions_path = directory / "decisions.json"
            locator_path = directory / "iso.xml"
            mapping_path = directory / "mapping.xml"
            reverse_mapping_path = directory / "reverse-mapping.xml"
            coverage_path = directory / "coverage.json"
            write_dora_catalog(catalog_path, control_id)
            decisions_path.write_text(
                json.dumps(decision_document(control_id)), encoding="utf-8"
            )
            args = [
                "--catalog-dir",
                str(catalog_path),
                "--decisions",
                str(decisions_path),
                "--locator-output",
                str(locator_path),
                "--mapping-output",
                str(mapping_path),
                "--reverse-mapping-output",
                str(reverse_mapping_path),
                "--coverage-output",
                str(coverage_path),
            ]
            self.assertEqual(0, mapping.main(args))
            self.assertEqual(0, mapping.main(args + ["--check"]))
            self.assertTrue(mapping_path.is_file())
            self.assertTrue(reverse_mapping_path.is_file())
            coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
            self.assertTrue(coverage["complete"])
            self.assertEqual("../dora-to-iso.coverage.schema.json", coverage["$schema"])
            self.assertEqual(1, coverage["coveredSourceControlCount"])

    def test_unreviewed_dispositions_are_explicit_and_only_block_release(self) -> None:
        control_id = "dora-2022-2554-art-005-par-001"
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            catalog_path = directory / "dora.xml"
            decisions_path = directory / "decisions.json"
            locator_path = directory / "iso.xml"
            mapping_path = directory / "mapping.xml"
            reverse_mapping_path = directory / "reverse-mapping.xml"
            coverage_path = directory / "coverage.json"
            write_dora_catalog(catalog_path, control_id)
            document = decision_document(control_id)
            decisions_path.write_text(json.dumps(document), encoding="utf-8")
            args = [
                "--catalog-dir",
                str(catalog_path),
                "--decisions",
                str(decisions_path),
                "--locator-output",
                str(locator_path),
                "--mapping-output",
                str(mapping_path),
                "--reverse-mapping-output",
                str(reverse_mapping_path),
                "--coverage-output",
                str(coverage_path),
            ]
            self.assertEqual(0, mapping.main(args))
            self.assertTrue(mapping_path.is_file())
            self.assertTrue(reverse_mapping_path.is_file())
            document["decisions"] = []
            decisions_path.write_text(json.dumps(document), encoding="utf-8")
            self.assertEqual(1, mapping.main(args + ["--check"]))
            self.assertTrue(mapping_path.is_file())
            self.assertTrue(reverse_mapping_path.is_file())
            self.assertEqual(0, mapping.main(args))
            self.assertEqual(0, mapping.main(args + ["--check"]))
            self.assertFalse(mapping_path.exists())
            self.assertFalse(reverse_mapping_path.exists())
            coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
            self.assertFalse(coverage["complete"])
            self.assertTrue(coverage["releaseBlocking"])
            self.assertEqual("unreviewed", coverage["sources"][0]["status"])
            self.assertEqual(2, mapping.main(args + ["--release-ready"]))

    def test_reviewed_subset_emits_truthful_partial_mapping(self) -> None:
        reviewed_id = "dora-2022-2554-art-005-par-001"
        unreviewed_id = "dora-2022-2554-art-006-par-001"
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            catalog_path = directory / "dora.xml"
            decisions_path = directory / "decisions.json"
            locator_path = directory / "iso.xml"
            mapping_path = directory / "mapping.xml"
            reverse_mapping_path = directory / "reverse-mapping.xml"
            coverage_path = directory / "coverage.json"
            write_dora_catalog(catalog_path, reviewed_id)
            append_dora_control(catalog_path, unreviewed_id)
            decisions_path.write_text(
                json.dumps(decision_document(reviewed_id)), encoding="utf-8"
            )
            args = [
                "--catalog-dir",
                str(catalog_path),
                "--decisions",
                str(decisions_path),
                "--locator-output",
                str(locator_path),
                "--mapping-output",
                str(mapping_path),
                "--reverse-mapping-output",
                str(reverse_mapping_path),
                "--coverage-output",
                str(coverage_path),
            ]
            self.assertEqual(0, mapping.main(args))
            root = ET.parse(mapping_path).getroot()
            self.assertEqual("partial", root.find("o:provenance", NS).get("status"))
            self.assertEqual(
                [reviewed_id],
                [item.get("id-ref") for item in root.findall(".//o:source", NS)],
            )
            reverse = ET.parse(reverse_mapping_path).getroot()
            self.assertEqual(
                "partial", reverse.find("o:provenance", NS).get("status")
            )
            self.assertEqual(
                ["iso27001-2022-a-5.30"],
                [item.get("id-ref") for item in reverse.findall(".//o:source", NS)],
            )
            self.assertEqual(
                [reviewed_id],
                [item.get("id-ref") for item in reverse.findall(".//o:target", NS)],
            )
            coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
            statuses = {item["controlId"]: item["status"] for item in coverage["sources"]}
            self.assertEqual("reviewed", statuses[reviewed_id])
            self.assertEqual("unreviewed", statuses[unreviewed_id])


if __name__ == "__main__":
    unittest.main()
