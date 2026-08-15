#!/usr/bin/env python3
"""Generate deterministic OSCAL 1.2.3 XML catalogs from the legal ledger."""

from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
import xml.etree.ElementTree as ET
from collections import OrderedDict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "legal" / "source-manifest.json"
LEDGER_PATH = ROOT / "legal" / "coverage-ledger.json"
OUTPUT_DIR = ROOT / "src" / "eu" / "catalogs"
OSCAL_NS = "http://csrc.nist.gov/ns/oscal/1.0"
DORA_NS = "https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora"
ID_RE = re.compile(r"^dora-[a-z0-9-]+-art-[0-9]{3}-par-[0-9]{3}(?:-pt-[a-z0-9-]+)?$")

ET.register_namespace("", OSCAL_NS)


def qname(local_name: str) -> str:
    return f"{{{OSCAL_NS}}}{local_name}"


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def add_text(parent: ET.Element, name: str, text: str, attrs: dict[str, str] | None = None) -> ET.Element:
    element = ET.SubElement(parent, qname(name), attrs or {})
    element.text = text
    return element


def add_prop(parent: ET.Element, name: str, value: str, *, custom: bool = True) -> ET.Element:
    attrs = {"name": name, "value": value}
    if custom:
        attrs["ns"] = DORA_NS
    return ET.SubElement(parent, qname("prop"), attrs)


def slug(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return normalized or "operative"


def citation_label(unit: dict[str, Any]) -> str:
    label = f"Art. {int(unit['article'])}({int(unit['paragraph'])})"
    if unit["point"]:
        label += "(" + ")(".join(unit["point"].split("-")) + ")"
    return label


def unit_lookup(snapshot: dict[str, Any]) -> dict[tuple[str, str, str | None], dict[str, Any]]:
    lookup: dict[tuple[str, str, str | None], dict[str, Any]] = {}
    for article in snapshot["articles"]:
        for unit in article["units"]:
            lookup[(article["number"], unit["paragraph"], unit["point"])] = article
    return lookup


def catalog_uuid(instrument: dict[str, Any], snapshot: dict[str, Any]) -> str:
    identity = f"{DORA_NS}/catalog/{instrument['instrument-id']}/{snapshot['normalized-content-sha256']}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, identity))


def group_key(article: dict[str, Any]) -> tuple[str, str]:
    if article.get("chapter"):
        title = f"Chapter {article['chapter']}"
        if article.get("chapter-title"):
            title += f" — {article['chapter-title']}"
        return (f"chapter-{slug(article['chapter'])}", title)
    return ("operative-provisions", "Operative provisions and source statements")


def add_control(group: ET.Element, unit: dict[str, Any], article: dict[str, Any], instrument: dict[str, Any]) -> None:
    if not ID_RE.fullmatch(unit["control-id"]):
        raise ValueError(f"Control ID does not follow the stable three-digit convention: {unit['control-id']}")
    control = ET.SubElement(
        group,
        qname("control"),
        {"id": unit["control-id"], "class": f"legal-{unit['disposition']}"},
    )
    title = unit["title"]
    if unit["point"]:
        title += f" — point {unit['point']}"
    elif int(unit["paragraph"]) > 0:
        title += f" — paragraph {int(unit['paragraph'])}"
    add_text(control, "title", title)

    add_prop(control, "label", citation_label(unit), custom=False)
    add_prop(control, "legal-effect", unit["disposition"])
    add_prop(control, "instrument-id", instrument["instrument-id"])
    add_prop(control, "article", f"{int(unit['article']):03d}")
    add_prop(control, "paragraph", f"{int(unit['paragraph']):03d}")
    if unit["point"]:
        add_prop(control, "point", unit["point"])
    add_prop(control, "source-unit-id", unit["source-unit-id"])
    add_prop(control, "source-status", instrument["status"])
    add_prop(control, "review-decision", unit["review"]["decision"])
    add_prop(control, "review-status", unit["review"]["status"])
    add_prop(control, "review-proposal-source", unit["review"]["proposal-source"])
    add_prop(control, "review-method", unit["review"]["method"])
    add_prop(control, "review-method-version", unit["review"]["method-version"])
    if article.get("section"):
        add_prop(control, "section", article["section"])
    if article.get("section-title"):
        add_prop(control, "section-title", article["section-title"])
    for actor in unit["actors"]:
        add_prop(control, "actor", actor)
    for rule_id in unit["applicability-rule-ids"]:
        add_prop(control, "applicability-rule-id", rule_id)
    if instrument.get("effective-from"):
        add_prop(control, "effective-from", instrument["effective-from"])
    if instrument.get("application-from"):
        add_prop(control, "application-from", instrument["application-from"])

    ET.SubElement(control, qname("link"), {"href": unit["source-anchor"], "rel": "source"})
    part = ET.SubElement(
        control,
        qname("part"),
        {"id": f"{unit['control-id']}-smt", "name": "statement"},
    )
    add_text(part, "p", unit["text"])


def render_catalog(
    manifest: dict[str, Any],
    instrument: dict[str, Any],
    coverage: dict[str, Any],
    snapshot: dict[str, Any],
) -> bytes:
    root = ET.Element(qname("catalog"), {"uuid": catalog_uuid(instrument, snapshot)})
    metadata = ET.SubElement(root, qname("metadata"))
    add_text(metadata, "title", instrument["title"])
    add_text(metadata, "published", f"{instrument['publication-date']}T00:00:00Z")
    add_text(metadata, "last-modified", f"{manifest['as-of']}T00:00:00Z")
    add_text(metadata, "version", f"{manifest['as-of'].replace('-', '.')}-{instrument['instrument-id']}")
    add_text(metadata, "oscal-version", manifest["oscal-version"])
    add_prop(metadata, "instrument-id", instrument["instrument-id"])
    add_prop(metadata, "instrument-level", str(instrument["level"]))
    add_prop(metadata, "instrument-kind", instrument["kind"])
    add_prop(metadata, "instrument-legal-effect", instrument["legal-effect"])
    add_prop(metadata, "normative-effect", instrument["normative-effect"])
    add_prop(metadata, "status", instrument["status"])
    add_prop(metadata, "language", instrument["language"])
    add_prop(metadata, "corpus-as-of", manifest["as-of"])
    add_prop(metadata, "source-sha256", instrument["source-checksum"]["value"])
    add_prop(metadata, "source-checksum-scope", instrument["source-checksum"]["scope"])
    add_prop(metadata, "coverage-status", coverage["coverage-status"])
    pending_count = sum(unit["review"]["status"] == "pending-review" for unit in coverage["units"])
    pending_count += sum(
        unit["review"]["status"] == "pending-review" for unit in coverage["supplemental-units"]
    )
    add_prop(
        metadata,
        "release-readiness",
        "blocked-pending-review" if pending_count else "ready",
    )
    add_prop(metadata, "pending-review-count", str(pending_count))
    if instrument.get("effective-from"):
        add_prop(metadata, "effective-from", instrument["effective-from"])
    if instrument.get("application-from"):
        add_prop(metadata, "application-from", instrument["application-from"])
    if instrument.get("corrects"):
        add_prop(metadata, "corrects", instrument["corrects"])
    if instrument.get("dynamic"):
        add_prop(metadata, "dynamic-source", "true")
    ET.SubElement(metadata, qname("link"), {"href": instrument["official-uri"], "rel": "canonical"})
    for supplemental in coverage["supplemental-units"]:
        if supplemental["review"]["decision"] == "link-native-artifact":
            ET.SubElement(
                metadata,
                qname("link"),
                {"href": supplemental["source-anchor"], "rel": "native-legal-artifact"},
            )
    remarks = ET.SubElement(metadata, qname("remarks"))
    add_text(
        remarks,
        "p",
        "This catalog is a compliance-engineering source representation. OSCAL validity does not establish DORA compliance, legal applicability, certification, or supervisory acceptance.",
    )

    article_lookup = unit_lookup(snapshot)
    grouped: OrderedDict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = OrderedDict()
    for unit in coverage["units"]:
        key = (unit["article"], unit["paragraph"], unit["point"])
        article = article_lookup.get(key)
        if article is None:
            raise ValueError(f"Coverage unit has no snapshot source: {instrument['instrument-id']} {key}")
        grouped.setdefault(group_key(article), []).append((unit, article))

    for (group_suffix, group_title), controls in grouped.items():
        group = ET.SubElement(
            root,
            qname("group"),
            {"id": f"{instrument['catalog-id']}-{group_suffix}", "class": "legal-structure"},
        )
        add_text(group, "title", group_title)
        add_prop(group, "instrument-id", instrument["instrument-id"])
        for unit, article in controls:
            add_control(group, unit, article, instrument)

    ET.indent(root, space="  ")
    output = ET.tostring(root, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
    return output + b"\n"


def validate_inputs(
    manifest: dict[str, Any], ledger: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    instruments = {item["instrument-id"]: item for item in manifest["instruments"] if item.get("catalog", True)}
    coverage = {item["instrument-id"]: item for item in ledger["instruments"]}
    if set(instruments) != set(coverage):
        raise ValueError(
            "Manifest/coverage instrument mismatch: "
            f"manifest-only={sorted(set(instruments) - set(coverage))}, "
            f"ledger-only={sorted(set(coverage) - set(instruments))}"
        )
    all_ids: set[str] = set()
    reviews: list[dict[str, Any]] = []
    for item in coverage.values():
        for unit in item["units"]:
            control_id = unit["control-id"]
            if control_id in all_ids:
                raise ValueError(f"Duplicate control ID across catalogs: {control_id}")
            all_ids.add(control_id)
            if unit["disposition"] in {"obligation", "authority-duty"} and not unit["actors"]:
                raise ValueError(f"Required actor missing for {control_id}")
            reviews.append(unit["review"])
        reviews.extend(unit["review"] for unit in item["supplemental-units"])
    accepted_nonseed = [
        review for review in reviews
        if review["status"] == "accepted" and review["proposal-source"] != "curated-source-seed"
    ]
    if accepted_nonseed:
        raise ValueError("Accepted reviews must be backed by an explicit curated source seed")
    pending_count = sum(review["status"] == "pending-review" for review in reviews)
    accepted_count = sum(review["status"] == "accepted" for review in reviews)
    readiness = ledger["release-readiness"]
    expected_status = "blocked-pending-review" if pending_count else "ready"
    if (
        readiness["pending-review-count"] != pending_count
        or readiness["accepted-review-count"] != accepted_count
        or readiness["status"] != expected_status
    ):
        raise ValueError("Coverage-ledger release-readiness counts or status are inconsistent")
    return instruments, coverage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--ledger", type=Path, default=LEDGER_PATH)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--check", action="store_true", help="exit nonzero if generated catalogs differ")
    parser.add_argument(
        "--release-check", action="store_true",
        help="exit nonzero while any source-unit or supplemental legal review remains pending",
    )
    args = parser.parse_args()

    manifest = read_json(args.manifest)
    ledger = read_json(args.ledger)
    instruments, coverage = validate_inputs(manifest, ledger)
    if args.release_check and ledger["release-readiness"]["status"] != "ready":
        pending = ledger["release-readiness"]["pending-review-count"]
        print(f"release blocked: {pending} legal-source review records remain pending", file=sys.stderr)
        return 1
    expected: dict[Path, bytes] = {}
    for instrument_id, instrument in instruments.items():
        snapshot = read_json(ROOT / instrument["snapshot"])
        if snapshot["normalized-content-sha256"] != instrument["source-checksum"]["value"]:
            raise ValueError(
                f"Manifest checksum drift for {instrument_id}: refresh and review the legal source snapshot"
            )
        filename = f"{instrument['catalog-id']}-catalog.xml"
        expected[args.output_dir / filename] = render_catalog(
            manifest, instrument, coverage[instrument_id], snapshot,
        )

    drift: list[str] = []
    changed: list[str] = []
    for path, content in expected.items():
        if not path.exists() or path.read_bytes() != content:
            if args.check:
                drift.append(str(path.relative_to(ROOT)))
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
                changed.append(str(path.relative_to(ROOT)))

    unexpected = []
    if args.output_dir.exists():
        unexpected = [
            str(path.relative_to(ROOT)) for path in args.output_dir.glob("*-catalog.xml")
            if path not in expected
        ]
    if args.check and (drift or unexpected):
        for path in drift:
            print(f"catalog drift: {path}", file=sys.stderr)
        for path in unexpected:
            print(f"unexpected generated catalog: {path}", file=sys.stderr)
        return 1

    print(json.dumps({"catalogs": len(expected), "changed": changed, "unexpected": unexpected}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, json.JSONDecodeError, ET.ParseError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
