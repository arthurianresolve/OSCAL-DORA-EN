import hashlib
import json
import re
from pathlib import Path

import yaml
import pytest

from tools import package_release, render_release, toolchain, validate


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_EU_INSTRUMENTS = {
    "eu-2022-2554",
    "eu-2022-2556",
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


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def test_toolchain_lock_is_complete_and_digest_pinned() -> None:
    lock = toolchain.load_lock()
    assert lock["oscal"]["version"] == "1.2.3"
    assert lock["oscal"]["namespace"] == "http://csrc.nist.gov/ns/oscal/1.0"
    assert lock["extension-namespace"] == "https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora"
    assert re.fullmatch(r"[0-9a-f]{40}", lock["oscal"]["release-commit"])
    assets = {asset["id"]: asset for asset in lock["assets"]}
    required = {
        "complete-xsd",
        "complete-json-schema",
        "complete-xml-to-json",
        "complete-json-to-xml",
        "resolver-entrypoint",
        "saxon-he",
        "oscal-cli",
    }
    assert required <= assets.keys()
    assert all(re.fullmatch(r"[0-9a-f]{64}", asset["sha256"]) for asset in assets.values())
    assert assets["oscal-cli"]["required"] is False
    assert "not an oscal 1.2.3 schema authority" in assets["oscal-cli"]["usage-boundary"].lower()


def test_toolchain_lock_rejects_non_https_asset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = load_json(ROOT / "oscal.lock.json")
    lock["assets"][0]["url"] = "http://example.invalid/asset"
    candidate = tmp_path / "oscal.lock.json"
    candidate.write_text(json.dumps(lock), encoding="utf-8")
    monkeypatch.setattr(toolchain, "LOCK_PATH", candidate)
    with pytest.raises(toolchain.ToolchainError, match="must use HTTPS"):
        toolchain.load_lock()


def test_source_manifest_covers_required_eu_core_and_uses_real_checksums() -> None:
    manifest = load_json(ROOT / "legal" / "source-manifest.json")
    instruments = {item["instrument-id"]: item for item in manifest["instruments"]}
    assert REQUIRED_EU_INSTRUMENTS <= instruments.keys()
    assert "eu-2025-90420" not in instruments
    assert len(instruments) == len(manifest["instruments"])
    for instrument in instruments.values():
        assert instrument["language"] == "en"
        assert instrument["official-uri"].startswith("https://")
        checksum = instrument["source-checksum"]["value"]
        assert re.fullmatch(r"[0-9a-f]{64}", checksum)
        assert checksum != "0" * 64
        snapshot = (ROOT / instrument["snapshot"]).resolve()
        assert snapshot.is_relative_to(ROOT.resolve()) and snapshot.is_file()
        snapshot_value = load_json(snapshot)
        assert snapshot_value["instrument-id"] == instrument["instrument-id"]
        assert snapshot_value["normalized-content-sha256"] == checksum
        if instrument["level"] == 3:
            assert instrument["legal-effect"] != "binding-directly-applicable"


def test_secondary_crosswalks_remain_candidate_observations() -> None:
    observations = load_json(ROOT / "mappings" / "secondary-crosswalk-observations.json")
    sources = {source["id"]: source for source in observations["sources"]}
    assert sources.keys() == {
        "openkritis-dora-financial-entities",
        "kopexa-dora-iso-27001",
        "regulation-dora-iso-guide",
        "atoro-iso-27001-dora-guide",
        "scf-strm-dora-iso-pivot",
    }
    assert all(source["status"] == "unreviewed-candidate-source" for source in sources.values())
    assert all(source["authoritative"] is False for source in sources.values())
    decisions = load_json(ROOT / "mappings" / "dora-to-iso.decisions.json")
    assert decisions["decisions"] == []


def test_coverage_ledger_is_total_and_uses_stable_ids() -> None:
    manifest = load_json(ROOT / "legal" / "source-manifest.json")
    ledger = load_json(ROOT / "legal" / "coverage-ledger.json")
    expected = {item["instrument-id"] for item in manifest["instruments"] if item["catalog"]}
    covered = {item["instrument-id"] for item in ledger["instruments"]}
    assert covered == expected
    all_ids: set[str] = set()
    observed_dispositions: set[str] = set()
    id_pattern = re.compile(
        r"^dora-[a-z0-9-]+-art-[0-9]{3}-par-[0-9]{3}(?:-pt-[a-z0-9-]+)?$"
    )
    for instrument in ledger["instruments"]:
        assert re.fullmatch(r"[0-9a-f]{64}", instrument["snapshot-sha256"])
        for unit in instrument["units"]:
            control_id = unit["control-id"]
            assert id_pattern.fullmatch(control_id)
            assert control_id not in all_ids
            all_ids.add(control_id)
            assert unit["disposition"] in DISPOSITIONS
            observed_dispositions.add(unit["disposition"])
            assert unit["review"]["decision"] in {
                "accepted",
                "pending-review",
                "include",
                "exclude-as-non-control",
                "link-native-artifact",
            }
            if unit["disposition"] in {"obligation", "authority-duty"}:
                assert unit["actors"]
        for unit in instrument["supplemental-units"]:
            assert unit["disposition"] in DISPOSITIONS
            observed_dispositions.add(unit["disposition"])
    assert all_ids
    assert {"obligation", "authority-duty", "definition", "recital"} <= observed_dispositions


def test_release_tree_has_all_three_representations_and_valid_hashes() -> None:
    canonical = render_release.canonical_xml_files()
    assert canonical
    for source in canonical:
        relative = source.relative_to(ROOT)
        assert (ROOT / "release" / "xml" / relative).is_file()
        assert (ROOT / "release" / "json" / relative.with_suffix(".json")).is_file()
        assert (ROOT / "release" / "yaml" / relative.with_suffix(".yaml")).is_file()

    manifest = load_json(ROOT / "release" / "manifest.json")
    assert manifest["oscal-version"] == "1.2.3"
    for record in manifest["artifacts"]:
        artifact = ROOT / "release" / record["path"]
        assert artifact.stat().st_size == record["size"]
        assert hashlib.sha256(artifact.read_bytes()).hexdigest() == record["sha256"]


def test_release_manifest_sources_match_canonical_files() -> None:
    manifest = load_json(ROOT / "release" / "manifest.json")
    recorded = {record["path"]: record["sha256"] for record in manifest["sources"]}
    expected = {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in render_release.canonical_xml_files()
    }
    assert recorded == expected


def test_applicability_context_is_not_misclassified_as_oscal_profile() -> None:
    context = ROOT / "profiles" / "contexts" / "full-scope-credit-institution.json"
    assert validate.model_name(load_json(context)) is None
    assert render_release.is_structured_oscal(context) is False
    generated = ROOT / "release" / "json" / "profiles" / "generated" / "dora-financial-entity-full_profile.json"
    assert validate.model_name(load_json(generated)) == "profile"


def test_release_manifest_rejects_escape_and_duplicate_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = tmp_path / "release"
    release.mkdir()
    artifact = release / "safe.json"
    artifact.write_text("{}\n", encoding="utf-8")
    record = {
        "path": "safe.json",
        "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "size": artifact.stat().st_size,
    }
    (release / "manifest.json").write_text(
        json.dumps(
            {
                "oscal-version": "1.2.3",
                "artifacts": [record, dict(record), {"path": "../outside", "sha256": "0" * 64, "size": 0}],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(validate, "ROOT", tmp_path)
    errors: list[str] = []
    validate.validate_release_manifest(errors)
    assert any("duplicate artifact path" in error for error in errors)
    assert any("unsafe artifact path" in error for error in errors)


def test_local_schema_reference_cannot_escape_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository = tmp_path / "repository"
    data = repository / "data"
    data.mkdir(parents=True)
    (tmp_path / "outside.schema.json").write_text("{}\n", encoding="utf-8")
    (data / "document.json").write_text(
        json.dumps({"$schema": "../../outside.schema.json", "value": 1}),
        encoding="utf-8",
    )
    monkeypatch.setattr(validate, "ROOT", repository)
    errors: list[str] = []
    validate.validate_local_json_contracts(errors)
    assert any("escapes the repository" in error for error in errors)


def _dicts(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _dicts(child)


def test_rewritten_release_links_have_matching_media_types() -> None:
    for format_name, suffix in (("json", "+json"), ("yaml", "+yaml")):
        for path in (ROOT / "release" / format_name).rglob(f"*.{format_name}"):
            value = load_json(path) if format_name == "json" else yaml.safe_load(path.read_text(encoding="utf-8"))
            for node in _dicts(value):
                href = node.get("href")
                media_type = node.get("media-type")
                if (
                    isinstance(href, str)
                    and href.endswith(f".{format_name}")
                    and isinstance(media_type, str)
                    and media_type.startswith("application/oscal.")
                ):
                    assert media_type.endswith(suffix), (path, href, media_type)


def test_workflows_pin_actions_and_never_force_push_generated_content() -> None:
    workflows = ROOT / ".github" / "workflows"
    action_pattern = re.compile(r"uses:\s*[^\s@]+@([0-9a-f]{40})(?:\s|$)")
    for path in workflows.glob("*.yml"):
        text = path.read_text(encoding="utf-8")
        uses = [line for line in text.splitlines() if "uses:" in line]
        assert uses
        assert all(action_pattern.search(line) for line in uses)
        assert "push --force" not in text
        assert "force-push" not in text


def test_removed_approval_rule_does_not_reappear() -> None:
    phrases = ("two-person", "two person", "four-eyes", "dual-approval")
    roots = (
        ROOT / "rules",
        ROOT / "profiles",
        ROOT / ".github",
        ROOT / "docs",
        ROOT / "tools",
    )
    for directory in roots:
        for path in directory.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".json", ".md", ".yaml", ".yml"}:
                continue
            lowered = path.read_text(encoding="utf-8").lower()
            assert not any(phrase in lowered for phrase in phrases), path
    for path in (ROOT / "README.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md", ROOT / "NOTICE.md"):
        lowered = path.read_text(encoding="utf-8").lower()
        assert not any(phrase in lowered for phrase in phrases), path


def test_package_version_is_path_safe_semver() -> None:
    for accepted in ("1.0.0", "0.1.0-rc.1", "2.3.4+snapshot.5"):
        assert package_release.SEMVER.fullmatch(accepted)
    for rejected in (
        "v1.0.0",
        "../1.0.0",
        "1.0",
        "1.0.0-01",
        "1.0.0-alpha.01",
        "1.0.0/escape",
        "1.0.0\\escape",
        " 1.0.0",
    ):
        assert package_release.SEMVER.fullmatch(rejected) is None


def test_workflow_yaml_is_parseable() -> None:
    for path in (ROOT / ".github" / "workflows").glob("*.yml"):
        assert isinstance(yaml.safe_load(path.read_text(encoding="utf-8")), dict)
