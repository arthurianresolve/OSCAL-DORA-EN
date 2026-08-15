import copy
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tools import generate_profiles as profiles


NS = {"o": profiles.OSCAL_NS}


def base_context() -> dict:
    return {
        "schemaVersion": "1.0.0",
        "profile": {
            "id": "test-financial-entity",
            "title": "Test financial entity",
            "version": "1.0.0",
            "lastModified": "2026-08-15T00:00:00Z",
        },
        "actor": "financial-entity",
        "financialEntityType": "credit-institution",
        "article2Exclusion": {"excluded": False, "basis": None},
        "memberState": None,
        "competentAuthority": None,
        "microenterprise": False,
        "article16Eligible": False,
        "groupLevel": "entity",
        "paymentServices": False,
        "tlptDesignated": False,
        "criticalIctProviderDesignated": False,
        "article45Participant": False,
        "criticalOrImportantFunctions": False,
    }


def nonfinancial_context(actor: str) -> dict:
    context = base_context()
    context["profile"]["id"] = "test-" + actor
    context["actor"] = actor
    context["financialEntityType"] = None
    context["microenterprise"] = None
    context["article16Eligible"] = None
    context["groupLevel"] = None
    if actor in profiles.FINANCIAL_CONTEXT_ACTORS:
        context["financialEntityType"] = "credit-institution"
        context["microenterprise"] = False
        context["article16Eligible"] = False
        context["groupLevel"] = "entity"
    context["criticalIctProviderDesignated"] = actor == "critical-ict-third-party-provider"
    return context


def write_catalog(path: Path, controls: list[dict]) -> None:
    root = ET.Element(profiles.qname("catalog"), {"uuid": "12345678-1234-4234-8234-123456789abc"})
    metadata = ET.SubElement(root, profiles.qname("metadata"))
    ET.SubElement(metadata, profiles.qname("title")).text = "Applicability fixture"
    ET.SubElement(metadata, profiles.qname("last-modified")).text = "2026-08-15T00:00:00Z"
    ET.SubElement(metadata, profiles.qname("version")).text = "1.0.0"
    ET.SubElement(metadata, profiles.qname("oscal-version")).text = "1.2.3"
    group = ET.SubElement(root, profiles.qname("group"), {"id": "fixture"})
    ET.SubElement(group, profiles.qname("title")).text = "Fixture"
    for spec in controls:
        control = ET.SubElement(group, profiles.qname("control"), {"id": spec["id"]})
        ET.SubElement(control, profiles.qname("title")).text = spec["id"]
        control_props = {"legal-effect": "obligation", **spec.get("props", {})}
        for name, values in control_props.items():
            for value in values if isinstance(values, list) else [values]:
                ET.SubElement(
                    control,
                    profiles.qname("prop"),
                    {"ns": profiles.DORA_NS, "name": name, "value": value},
                )
        statement = ET.SubElement(
            control,
            profiles.qname("part"),
            {"id": spec["id"] + "_smt", "name": "statement"},
        )
        ET.SubElement(statement, profiles.qname("p")).text = "Fixture obligation."
    ET.indent(root)
    path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))


class ApplicabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rules = profiles.load_json(profiles.DEFAULT_RULES)
        schema = profiles.load_json(profiles.DEFAULT_SCHEMA)
        cls.entity_types = set(schema["$defs"]["financialEntityType"]["enum"])

    def discover(self, directory: Path):
        catalogs = profiles.discover_catalogs([directory])
        records, problems = profiles.collect_controls(catalogs)
        self.assertEqual([], problems)
        return catalogs, records

    def test_article_16_is_independent_from_microenterprise(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            write_catalog(
                directory / "catalog.xml",
                [
                    {
                        "id": "dora-2022-2554-art-016-par-01",
                        "props": {
                            "actor": "financial-entity",
                            "applicability-rule-id": "article-16-framework",
                        },
                    },
                    {
                        "id": "dora-2022-2554-art-005-par-01",
                        "props": {
                            "actor": "financial-entity",
                            "applicability-rule-id": "standard-framework",
                        },
                    },
                    {
                        "id": "dora-2022-2554-art-006-par-01",
                        "props": {
                            "actor": "financial-entity",
                            "applicability-rule-id": "microenterprise",
                        },
                    },
                ],
            )
            _, records = self.discover(directory)
            context = base_context()
            context["microenterprise"] = True
            selected, _, unresolved = profiles.select_controls(
                records, context, self.rules, self.entity_types
            )
            self.assertFalse(unresolved)
            self.assertEqual(
                {
                    "dora-2022-2554-art-005-par-01",
                    "dora-2022-2554-art-006-par-01",
                },
                {item.control_id for item in selected},
            )

            context["article16Eligible"] = True
            selected, _, unresolved = profiles.select_controls(
                records, context, self.rules, self.entity_types
            )
            self.assertFalse(unresolved)
            self.assertEqual(
                {
                    "dora-2022-2554-art-016-par-01",
                    "dora-2022-2554-art-006-par-01",
                },
                {item.control_id for item in selected},
            )

    def test_proportionality_never_excludes_a_control(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            write_catalog(
                directory / "catalog.xml",
                [
                    {
                        "id": "dora-2022-2554-art-004-par-01",
                        "props": {
                            "actor": "financial-entity",
                            "proportionality": "applies",
                        },
                    }
                ],
            )
            _, records = self.discover(directory)
            context = base_context()
            context["microenterprise"] = True
            selected, _, unresolved = profiles.select_controls(
                records, context, self.rules, self.entity_types
            )
            self.assertFalse(unresolved)
            self.assertEqual(1, len(selected))

    def test_unknown_conditional_fact_blocks_finalization(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            write_catalog(
                directory / "catalog.xml",
                [
                    {
                        "id": "dora-2022-2554-art-026-par-01",
                        "props": {
                            "actor": "financial-entity",
                            "applicability-rule-id": "tlpt-designated",
                        },
                    }
                ],
            )
            _, records = self.discover(directory)
            context = base_context()
            context["tlptDesignated"] = None
            selected, _, unresolved = profiles.select_controls(
                records, context, self.rules, self.entity_types
            )
            self.assertFalse(selected)
            self.assertEqual(1, len(unresolved))
            self.assertEqual(["tlptDesignated"], unresolved[0]["unknownContextFields"])

    def test_missing_actor_annotation_is_unresolved(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            write_catalog(
                directory / "catalog.xml",
                [{"id": "dora-2022-2554-art-001-par-01"}],
            )
            _, records = self.discover(directory)
            _, _, unresolved = profiles.select_controls(
                records, base_context(), self.rules, self.entity_types
            )
            self.assertEqual("missing-actor-annotation", unresolved[0]["reasons"][0])

    def test_article_2_exclusion_removes_financial_entity_obligations(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            write_catalog(
                directory / "catalog.xml",
                [
                    {
                        "id": "dora-2022-2554-art-005-par-01",
                        "props": {"actor": "financial-entity"},
                    }
                ],
            )
            _, records = self.discover(directory)
            context = base_context()
            context["article2Exclusion"] = {
                "excluded": True,
                "basis": "Article 2(3) applicability decision",
            }
            selected, decisions, unresolved = profiles.select_controls(
                records, context, self.rules, self.entity_types
            )
            self.assertFalse(selected)
            self.assertFalse(unresolved)
            self.assertIn("article-2-exclusion", decisions[0]["reasons"])

    def test_all_actor_and_entity_type_branches(self) -> None:
        actors = sorted(profiles.ACTORS)
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            controls = [
                {
                    "id": f"dora-2022-2554-art-{index:03d}-par-01",
                    "props": {"actor": actor},
                }
                for index, actor in enumerate(actors, 1)
            ]
            controls.extend(
                [
                    {
                        "id": "dora-2022-2554-art-100-par-01",
                        "props": {
                            "actor": "financial-entity",
                            "entity-type": "credit-institution",
                        },
                    },
                    {
                        "id": "dora-2022-2554-art-101-par-01",
                        "props": {
                            "actor": "financial-entity",
                            "entity-type": "investment-firm",
                        },
                    },
                ]
            )
            write_catalog(directory / "catalog.xml", controls)
            _, records = self.discover(directory)
            for actor in actors:
                with self.subTest(actor=actor):
                    context = (
                        base_context()
                        if actor == "financial-entity"
                        else nonfinancial_context(actor)
                    )
                    selected, _, unresolved = profiles.select_controls(
                        records, context, self.rules, self.entity_types
                    )
                    self.assertFalse(unresolved)
                    selected_ids = {item.control_id for item in selected}
                    expected_actor_id = controls[actors.index(actor)]["id"]
                    self.assertIn(expected_actor_id, selected_ids)
                    if actor == "financial-entity":
                        self.assertIn("dora-2022-2554-art-100-par-01", selected_ids)
                        self.assertNotIn("dora-2022-2554-art-101-par-01", selected_ids)
                    elif (
                        actor != "critical-ict-third-party-provider"
                        and actor not in profiles.FINANCIAL_CONTEXT_ACTORS
                    ):
                        self.assertEqual({expected_actor_id}, selected_ids)

    def test_context_validation_requires_separate_article_16_decision(self) -> None:
        context = base_context()
        context["article16Eligible"] = None
        errors = profiles.validate_context(context)
        self.assertTrue(any("article16Eligible" in error for error in errors))
        context["article16Eligible"] = False
        context["microenterprise"] = None
        errors = profiles.validate_context(context)
        self.assertTrue(any("microenterprise" in error for error in errors))

    def test_bounded_matrix_covers_all_financial_types_and_actor_variants(self) -> None:
        contexts = profiles.expand_profile_matrix(profiles.DEFAULT_MATRIX)
        self.assertEqual(45, len(contexts))
        library = profiles.load_json(profiles.DEFAULT_LIBRARY)
        self.assertEqual(
            45, library["materializationPolicy"]["matrixTemplateCount"]
        )
        self.assertEqual(
            3, library["materializationPolicy"]["checkedInProfileCount"]
        )
        schema = profiles.load_json(profiles.DEFAULT_SCHEMA)
        expected_entity_types = set(schema["$defs"]["financialEntityType"]["enum"])
        actual_entity_types = {
            context["financialEntityType"]
            for profile_id, context in contexts.items()
            if profile_id.startswith("dora-financial-type-")
        }
        self.assertEqual(expected_entity_types, actual_entity_types)
        for profile_id in (
            "dora-article-16-small-investment-firm",
            "dora-microenterprise-insurance-intermediary",
            "dora-payment-services",
            "dora-tlpt-designated",
            "dora-group-level-sub-consolidated",
            "dora-ict-third-party-provider",
            "dora-competent-authority",
            "dora-lead-overseer",
            "dora-joint-examination-team",
        ):
            self.assertIn(profile_id, contexts)
        article_16 = contexts["dora-article-16-small-investment-firm"]
        self.assertTrue(article_16["article16Eligible"])
        self.assertFalse(article_16["microenterprise"])

    def test_generation_emits_profile_resolved_catalog_and_ledgers(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            catalog_path = directory / "catalog.xml"
            context_path = directory / "context.json"
            output = directory / "generated"
            resolved = directory / "resolved"
            write_catalog(
                catalog_path,
                [
                    {
                        "id": "dora-2022-2554-art-005-par-01",
                        "props": {"actor": "financial-entity"},
                    }
                ],
            )
            context_path.write_text(json.dumps(base_context()), encoding="utf-8")
            args = [
                "--context",
                str(context_path),
                "--catalog-dir",
                str(catalog_path),
                "--output-dir",
                str(output),
                "--resolved-dir",
                str(resolved),
            ]
            self.assertEqual(0, profiles.main(args))
            self.assertEqual(0, profiles.main(args + ["--check"]))
            profile_root = ET.parse(output / "test-financial-entity_profile.xml").getroot()
            resolved_root = ET.parse(resolved / "test-financial-entity.catalog.xml").getroot()
            self.assertEqual(profiles.qname("profile"), profile_root.tag)
            self.assertEqual(profiles.qname("catalog"), resolved_root.tag)
            self.assertEqual(
                "1.2.3",
                profile_root.findtext("o:metadata/o:oscal-version", namespaces=NS),
            )
            self.assertEqual(
                "true", profile_root.findtext("o:merge/o:as-is", namespaces=NS)
            )
            self.assertIsNotNone(
                resolved_root.find(".//o:control[@id='dora-2022-2554-art-005-par-01']", NS)
            )
            unresolved_report = json.loads(
                (output / "test-financial-entity.unresolved.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertFalse(unresolved_report["blocking"])


if __name__ == "__main__":
    unittest.main()
