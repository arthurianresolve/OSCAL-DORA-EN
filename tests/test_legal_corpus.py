import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import jsonschema

from tools import fetch_legal_sources as legal_sources


ROOT = Path(__file__).resolve().parents[1]
OSCAL_NS = "http://csrc.nist.gov/ns/oscal/1.0"
DORA_NS = "https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora"
NS = {"o": OSCAL_NS}

LEVEL_1 = {"eu-2022-2554", "eu-2022-2556"}
LEVEL_2 = {
    "eu-2024-1502",
    "eu-2024-1505",
    "eu-2024-1772",
    "eu-2024-1773",
    "eu-2024-1774",
    "eu-2024-2956",
    "eu-2025-295",
    "eu-2025-301",
    "eu-2025-302",
    "eu-2025-420",
    "eu-2025-532",
    "eu-2025-1190",
    "eu-2024-1774-corr-2025-05-15",
}
LEVEL_3 = {
    "esa-2024-34",
    "esa-2024-36",
    "esa-2024-22",
    "eiopa-2024-425",
    "esa-2026-dora-qas",
    "esa-2025-ctpp-list",
}
DISPOSITIONS = {
    "obligation",
    "permission",
    "condition",
    "exemption",
    "definition",
    "recital",
    "authority-duty",
    "amendment",
    "informative-material",
}
APPLICABILITY_RULES = {
    "standard-framework",
    "article-16-framework",
    "microenterprise",
    "non-microenterprise",
    "payment-services",
    "tlpt-designated",
    "critical-ict-provider",
    "article-45-participant",
    "critical-or-important-functions",
    "group-level-entity",
    "group-level-sub-consolidated",
    "group-level-consolidated",
}
CONTROL_ID = re.compile(
    r"^dora-[a-z0-9-]+-art-[0-9]{3}-par-[0-9]{3}(?:-pt-[a-z0-9-]+)?$"
)


def load_json(relative: str) -> dict:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def test_legal_json_documents_validate_against_their_schemas() -> None:
    pairs = [
        ("legal/source-manifest.schema.json", "legal/source-manifest.json"),
        ("legal/inventory-observation.schema.json", "legal/inventory-observation.json"),
        ("legal/coverage-ledger.schema.json", "legal/coverage-ledger.json"),
        ("legal/level3-source-units.schema.json", "legal/seed/level3-source-units.json"),
    ]
    for schema_path, instance_path in pairs:
        schema = load_json(schema_path)
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(load_json(instance_path))

    snapshot_schema = load_json("legal/source-snapshot.schema.json")
    validator = jsonschema.Draft202012Validator(
        snapshot_schema, format_checker=jsonschema.FormatChecker()
    )
    for path in sorted((ROOT / "legal" / "snapshots").glob("*.json")):
        validator.validate(json.loads(path.read_text(encoding="utf-8")))


def test_manifest_has_the_curated_current_level_inventory_and_official_sources() -> None:
    manifest = load_json("legal/source-manifest.json")
    by_level = {
        level: {item["instrument-id"] for item in manifest["instruments"] if item["level"] == level}
        for level in (1, 2, 3)
    }
    assert by_level == {1: LEVEL_1, 2: LEVEL_2, 3: LEVEL_3}
    assert len(manifest["instruments"]) == 21
    assert manifest["language"] == "en"
    assert manifest["oscal-version"] == "1.2.3"

    for instrument in manifest["instruments"]:
        if instrument["level"] <= 2:
            assert "eur-lex.europa.eu" in instrument["official-uri"]
            assert instrument["source-format"] == "eurlex-html"
        else:
            assert "eiopa.europa.eu" in instrument["official-uri"]
            assert instrument["legal-effect"] not in {
                "binding-directly-applicable",
                "binding-directive-requires-transposition",
            }


def test_manifest_checksums_bind_every_checked_in_snapshot() -> None:
    manifest = load_json("legal/source-manifest.json")
    for instrument in manifest["instruments"]:
        snapshot = load_json(instrument["snapshot"])
        assert snapshot["instrument-id"] == instrument["instrument-id"]
        assert snapshot["normalized-content-sha256"] == instrument["source-checksum"]["value"]
        canonical = json.dumps(
            {
                "articles": snapshot["articles"],
                "supplemental-units": snapshot["supplemental-units"],
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        assert hashlib.sha256(canonical).hexdigest() == snapshot["normalized-content-sha256"]


def test_coverage_ledger_is_source_total_and_ids_are_atomic() -> None:
    manifest = load_json("legal/source-manifest.json")
    ledger = load_json("legal/coverage-ledger.json")
    coverage = {item["instrument-id"]: item for item in ledger["instruments"]}
    assert set(coverage) == {item["instrument-id"] for item in manifest["instruments"]}

    all_ids: set[str] = set()
    observed_dispositions: set[str] = set()
    for instrument in manifest["instruments"]:
        snapshot = load_json(instrument["snapshot"])
        expected = {
            (article["number"], unit["paragraph"], unit["point"], unit["text"])
            for article in snapshot["articles"]
            for unit in article["units"]
        }
        actual = {
            (unit["article"], unit["paragraph"], unit["point"], unit["text"])
            for unit in coverage[instrument["instrument-id"]]["units"]
        }
        assert actual == expected
        assert len(actual) == len(coverage[instrument["instrument-id"]]["units"])

        for unit in coverage[instrument["instrument-id"]]["units"]:
            assert CONTROL_ID.fullmatch(unit["control-id"])
            assert unit["control-id"] not in all_ids
            all_ids.add(unit["control-id"])
            assert set(unit["applicability-rule-ids"]) <= APPLICABILITY_RULES
            if unit["disposition"] in {"obligation", "authority-duty"}:
                assert unit["actors"]
            observed_dispositions.add(unit["disposition"])
        observed_dispositions.update(
            unit["disposition"]
            for unit in coverage[instrument["instrument-id"]]["supplemental-units"]
        )

    assert observed_dispositions == DISPOSITIONS
    assert len(all_ids) > 2_000


def test_review_provenance_is_truthful_and_release_gate_is_blocked() -> None:
    ledger = load_json("legal/coverage-ledger.json")
    reviews = [
        unit["review"]
        for instrument in ledger["instruments"]
        for unit in [*instrument["units"], *instrument["supplemental-units"]]
    ]
    pending = [review for review in reviews if review["status"] == "pending-review"]
    accepted = [review for review in reviews if review["status"] == "accepted"]
    assert pending
    assert accepted
    assert all(review["proposal-source"] == "machine-proposed" for review in pending)
    assert all(review["proposal-source"] == "curated-source-seed" for review in accepted)
    assert all("reviewer-role" not in review and "reviewed-on" not in review for review in reviews)
    assert ledger["release-readiness"] == {
        **ledger["release-readiness"],
        "status": "blocked-pending-review",
        "gate": "no-pending-review",
        "pending-review-count": len(pending),
        "accepted-review-count": len(accepted),
    }


def test_corrigendum_uses_celex_identity_and_corrected_cross_reference() -> None:
    manifest = load_json("legal/source-manifest.json")
    correction = next(
        item for item in manifest["instruments"]
        if item["instrument-id"] == "eu-2024-1774-corr-2025-05-15"
    )
    assert correction["catalog-id"] == "dora-2024-1774-corr-2025-05-15"
    assert correction["celex"] == "32024R1774R(02)"
    assert "2025-90420" not in json.dumps(manifest)
    snapshot = load_json(correction["snapshot"])
    text = snapshot["articles"][0]["units"][0]["text"]
    assert "for:" in text and "read:" in text
    assert "Article 15" in text
    assert "Article 8(2)" in text
    assert text.index("Article 15") < text.index("Article 8(2)")


def test_one_deterministic_oscal_123_catalog_exists_per_instrument() -> None:
    manifest = load_json("legal/source-manifest.json")
    ledger = load_json("legal/coverage-ledger.json")
    coverage = {item["instrument-id"]: item for item in ledger["instruments"]}
    catalog_paths = sorted((ROOT / "src" / "eu" / "catalogs").glob("*-catalog.xml"))
    assert len(catalog_paths) == len(manifest["instruments"]) == 21

    catalog_control_ids: set[str] = set()
    for instrument in manifest["instruments"]:
        path = ROOT / "src" / "eu" / "catalogs" / f"{instrument['catalog-id']}-catalog.xml"
        root = ET.parse(path).getroot()
        assert root.tag == f"{{{OSCAL_NS}}}catalog"
        assert root.findtext("o:metadata/o:oscal-version", namespaces=NS) == "1.2.3"
        controls = root.findall(".//o:control", NS)
        assert len(controls) == len(coverage[instrument["instrument-id"]]["units"])
        for control in controls:
            control_id = control.attrib["id"]
            assert CONTROL_ID.fullmatch(control_id)
            assert control_id not in catalog_control_ids
            catalog_control_ids.add(control_id)
            props = {
                (prop.attrib.get("ns"), prop.attrib["name"], prop.attrib["value"])
                for prop in control.findall("o:prop", NS)
            }
            assert any(ns == DORA_NS and name == "legal-effect" for ns, name, _ in props)
            assert any(ns == DORA_NS and name == "review-status" for ns, name, _ in props)


def test_generators_are_deterministic_and_release_check_fails_closed() -> None:
    for script, arguments in (
        ("tools/fetch_legal_sources.py", ["--check"]),
        ("tools/generate_legal_catalogs.py", ["--check"]),
    ):
        result = subprocess.run(
            [sys.executable, str(ROOT / script), *arguments],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    release = subprocess.run(
        [sys.executable, str(ROOT / "tools/generate_legal_catalogs.py"), "--release-check"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert release.returncode != 0
    assert "release blocked" in release.stderr


def test_remote_observation_is_read_only_and_requires_review_on_drift(capsys) -> None:
    manifest = load_json("legal/source-manifest.json")
    inventory = load_json("legal/inventory-observation.json")
    before = {
        path: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (ROOT / "legal").rglob("*.json")
    }
    with (
        patch.object(legal_sources, "fetch", return_value=b"deliberately changed representation"),
        patch.object(legal_sources, "extract_inventory_links", return_value=inventory["links"]),
    ):
        result = legal_sources.observe_remote_sources(manifest, {"esa-2024-34"}, 1.0)
    report = json.loads(capsys.readouterr().out)
    after = {
        path: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (ROOT / "legal").rglob("*.json")
    }
    assert result == 1
    assert report["inventory-discovery"]["status"] == "unchanged"
    assert report["review-required"] == ["esa-2024-34"]
    assert report["observations"][0]["promotion"] == "none-read-only-observation"
    assert before == after


def test_inventory_observation_pins_the_normalized_legal_provisions_link_set() -> None:
    baseline = load_json("legal/inventory-observation.json")
    assert baseline["links"] == sorted(set(baseline["links"]))
    assert (
        legal_sources.inventory_link_digest(baseline["links"])
        == baseline["normalized-link-set-sha256"]
    )
    fixture = b"""
      <h2>Level 1 - Regulation and amending Directive</h2>
      <a href='/eli/reg/2022/2554/oj/eng'>DORA</a>
      <p><strong>Other resources:</strong></p>
      <a href='/unrelated'>Not part of the legal-provisions inventory</a>
    """
    assert legal_sources.extract_inventory_links(
        fixture, "https://eur-lex.europa.eu/inventory"
    ) == ["https://eur-lex.europa.eu/eli/reg/2022/2554/oj/eng"]
