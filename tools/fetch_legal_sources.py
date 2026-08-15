#!/usr/bin/env python3
"""Fetch and normalize the official English DORA source corpus.

EUR-Lex HTML is reduced to stable article/paragraph/point records.  Level 3
documents are represented by a deliberately bounded, curated seed because PDF
layout extraction would not be a trustworthy legal-text parser.  The resulting
snapshots and coverage ledger are sufficient for completely offline catalog
generation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "legal" / "source-manifest.json"
LEVEL3_SEED_PATH = ROOT / "legal" / "seed" / "level3-source-units.json"
INVENTORY_OBSERVATION_PATH = ROOT / "legal" / "inventory-observation.json"
LEDGER_PATH = ROOT / "legal" / "coverage-ledger.json"
EXTENSION_NS = "https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora"
USER_AGENT = "OSCAL-DORA-EN legal source fetcher/1.0 (+https://github.com/ArthurianResolve/OSCAL-DORA-EN)"
CLASSIFIER_METHOD = "deterministic-modality-actor-applicability-classifier"
CLASSIFIER_VERSION = "1.0.0"

VOID_ELEMENTS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
ARTICLE_RE = re.compile(r"^art_(\d+)$")
PARAGRAPH_RE = re.compile(r"^(\d{3})\.(\d{3})$")
POINT_LABEL_RE = re.compile(r"^\(([a-z]+|[ivxlcdm]+|\d+)\)$", re.IGNORECASE)
WHITESPACE_RE = re.compile(r"\s+")


class HtmlNode:
    __slots__ = ("tag", "attrs", "parent", "content")

    def __init__(
        self,
        tag: str,
        attrs: dict[str, str] | None = None,
        parent: HtmlNode | None = None,
    ) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.parent = parent
        self.content: list[str | HtmlNode] = []

    def children(self, tag: str | None = None) -> Iterable[HtmlNode]:
        for item in self.content:
            if isinstance(item, HtmlNode) and (tag is None or item.tag == tag):
                yield item

    def descendants(self, tag: str | None = None) -> Iterable[HtmlNode]:
        for child in self.children():
            if tag is None or child.tag == tag:
                yield child
            yield from child.descendants(tag)


class LenientTreeBuilder(HTMLParser):
    """Small dependency-free DOM builder for EUR-Lex's almost-XHTML output."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = HtmlNode("document")
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = HtmlNode(tag, {key: value or "" for key, value in attrs}, self.stack[-1])
        self.stack[-1].content.append(node)
        if tag not in VOID_ELEMENTS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = HtmlNode(tag, {key: value or "" for key, value in attrs}, self.stack[-1])
        self.stack[-1].content.append(node)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].content.append(data)


def normalize_text(value: str) -> str:
    return WHITESPACE_RE.sub(" ", value.replace("\u00a0", " ")).strip()


def node_text(node: HtmlNode, *, exclude_tags: frozenset[str] = frozenset()) -> str:
    values: list[str] = []

    def visit(current: HtmlNode) -> None:
        for item in current.content:
            if isinstance(item, str):
                values.append(item)
            elif item.tag not in exclude_tags:
                visit(item)

    visit(node)
    return normalize_text("".join(values))


def has_class(node: HtmlNode, class_name: str) -> bool:
    return class_name in node.attrs.get("class", "").split()


def nearest_ancestor(node: HtmlNode, tag: str) -> HtmlNode | None:
    current = node.parent
    while current is not None:
        if current.tag == tag:
            return current
        current = current.parent
    return None


def direct_rows(table: HtmlNode) -> list[HtmlNode]:
    return [row for row in table.descendants("tr") if nearest_ancestor(row, "table") is table]


def direct_cells(row: HtmlNode) -> list[HtmlNode]:
    return [cell for cell in row.descendants("td") if nearest_ancestor(cell, "tr") is row]


def nested_tables(node: HtmlNode, containing_table: HtmlNode) -> list[HtmlNode]:
    return [table for table in node.descendants("table") if nearest_ancestor(table, "table") is containing_table]


def slug_point(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def table_units(table: HtmlNode, prefix: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    units: list[tuple[str, str]] = []
    for row in direct_rows(table):
        cells = direct_cells(row)
        if len(cells) < 2:
            continue
        match = POINT_LABEL_RE.fullmatch(node_text(cells[0]))
        if not match:
            continue
        point = prefix + (slug_point(match.group(1)),)
        body = node_text(cells[1], exclude_tags=frozenset({"table"}))
        if body:
            units.append(("-".join(point), body))
        for child_table in nested_tables(cells[1], table):
            units.extend(table_units(child_table, point))
    return units


def direct_body_text(node: HtmlNode) -> str:
    values: list[str] = []
    for child in node.children():
        if child.tag == "p" and not has_class(child, "oj-ti-art"):
            values.append(node_text(child))
    return normalize_text(" ".join(value for value in values if value))


def direct_tables(node: HtmlNode) -> list[HtmlNode]:
    return [table for table in node.descendants("table") if nearest_ancestor(table, "div") is node]


def ancestor_div(node: HtmlNode, id_prefix: str) -> HtmlNode | None:
    current = node.parent
    while current is not None:
        if current.tag == "div" and current.attrs.get("id", "").startswith(id_prefix):
            return current
        current = current.parent
    return None


def subdivision_title(node: HtmlNode) -> str | None:
    for child in node.children("div"):
        if has_class(child, "eli-title"):
            value = node_text(child)
            if value:
                return value
    return None


def extract_article(article_node: HtmlNode, official_uri: str) -> dict[str, Any]:
    match = ARTICLE_RE.fullmatch(article_node.attrs.get("id", ""))
    if not match:
        raise ValueError("article node does not have an art_N identifier")
    number = str(int(match.group(1)))
    title = subdivision_title(article_node) or f"Article {number}"
    chapter_node = ancestor_div(article_node, "cpt_")
    section_node = ancestor_div(article_node, "sct_")
    chapter = chapter_node.attrs["id"].removeprefix("cpt_") if chapter_node else None
    section = section_node.attrs["id"].removeprefix("sct_") if section_node else None
    anchor = f"{official_uri}#art_{number}"
    units: list[dict[str, Any]] = []

    paragraph_nodes = [
        child for child in article_node.children("div")
        if PARAGRAPH_RE.fullmatch(child.attrs.get("id", ""))
    ]
    if paragraph_nodes:
        for paragraph_node in paragraph_nodes:
            paragraph_match = PARAGRAPH_RE.fullmatch(paragraph_node.attrs["id"])
            assert paragraph_match is not None
            paragraph = f"{int(paragraph_match.group(2)):03d}"
            lead = direct_body_text(paragraph_node)
            if lead:
                units.append({
                    "paragraph": paragraph,
                    "point": None,
                    "text": lead,
                    "source-anchor": f"{anchor}-{paragraph}",
                })
            for table in direct_tables(paragraph_node):
                for point, text in table_units(table):
                    units.append({
                        "paragraph": paragraph,
                        "point": point,
                        "text": text,
                        "source-anchor": f"{anchor}-{paragraph}-{point}",
                    })
            if not any(unit["paragraph"] == paragraph for unit in units):
                fallback = node_text(paragraph_node)
                if fallback:
                    units.append({
                        "paragraph": paragraph,
                        "point": None,
                        "text": fallback,
                        "source-anchor": f"{anchor}-{paragraph}",
                    })
    else:
        lead = direct_body_text(article_node)
        if lead:
            units.append({
                "paragraph": "001",
                "point": None,
                "text": lead,
                "source-anchor": f"{anchor}-001",
            })
        for table in direct_tables(article_node):
            for point, text in table_units(table):
                units.append({
                    "paragraph": "001",
                    "point": point,
                    "text": text,
                    "source-anchor": f"{anchor}-001-{point}",
                })

    if not units:
        raise ValueError(f"Article {number} contained no extractable operative text")

    # Point labels can restart in multiple tables.  Preserve the legal label and
    # add a deterministic occurrence suffix only where needed for unique IDs.
    occurrences: dict[tuple[str, str | None], int] = {}
    for unit in units:
        key = (unit["paragraph"], unit["point"])
        occurrences[key] = occurrences.get(key, 0) + 1
        if occurrences[key] > 1 and unit["point"] is not None:
            unit["point"] = f"{unit['point']}-{occurrences[key]:02d}"

    return {
        "number": number,
        "title": title,
        "chapter": chapter,
        "chapter-title": subdivision_title(chapter_node) if chapter_node else None,
        "section": section,
        "section-title": subdivision_title(section_node) if section_node else None,
        "source-anchor": anchor,
        "units": units,
    }


def normalized_hash(articles: list[dict[str, Any]], supplemental: list[dict[str, Any]]) -> str:
    canonical = json.dumps(
        {"articles": articles, "supplemental-units": supplemental},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def extract_inventory_links(body: bytes, base_uri: str) -> list[str]:
    """Extract the official DORA-provisions link set from the EIOPA inventory page."""
    parser = LenientTreeBuilder()
    parser.feed(body.decode("utf-8", errors="replace"))
    active = False
    links: set[str] = set()
    for node in parser.root.descendants():
        heading = ""
        if node.tag in {"h2", "h3"}:
            heading = node_text(node).lower().rstrip(":")
            if heading.startswith("level 1"):
                active = True
        if active and node.tag in {"h2", "h3", "p", "strong"}:
            boundary = heading or node_text(node).lower().rstrip(":")
            if boundary in {"other resources", "oversight"}:
                break
        if not active or node.tag != "a":
            continue
        href = node.attrs.get("href", "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:")):
            continue
        absolute = urllib.parse.urljoin(base_uri, href)
        parsed = urllib.parse.urlsplit(absolute)
        if parsed.scheme not in {"http", "https"}:
            continue
        normalized = urllib.parse.urlunsplit(
            (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, parsed.query, "")
        )
        links.add(normalized)
    if not links:
        raise ValueError("No DORA legal-provisions links found on the inventory page")
    return sorted(links)


def inventory_link_digest(links: list[str]) -> str:
    return hashlib.sha256(
        json.dumps(sorted(links), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def parse_eurlex(instrument: dict[str, Any], body: bytes, as_of: str) -> dict[str, Any]:
    parser = LenientTreeBuilder()
    parser.feed(body.decode("utf-8", errors="replace"))
    article_nodes = [
        node for node in parser.root.descendants("div")
        if ARTICLE_RE.fullmatch(node.attrs.get("id", ""))
        and any(has_class(child, "oj-ti-art") for child in node.children("p"))
    ]
    articles = [extract_article(node, instrument["official-uri"]) for node in article_nodes]

    if instrument["kind"] == "corrigendum" and not articles:
        articles = [{
            "number": "22",
            "title": "ICT-related incident management policy — corrected point (d)",
            "chapter": None,
            "chapter-title": None,
            "section": None,
            "section-title": None,
            "source-anchor": instrument["official-uri"],
            "units": [{
                "paragraph": "001",
                "point": "d",
                "text": (
                    "On page 23, in Article 22 (‘ICT-related incident management policy’), first "
                    "subparagraph, point (d): for: ‘(d) retain all evidence relating to ICT-related "
                    "incidents for a period that shall be no longer than necessary for the purposes for "
                    "which the data are collected, commensurate with the criticality of the affected "
                    "business functions, supporting processes, and ICT and information assets, in "
                    "accordance with Article 15 of Commission Delegated Regulation (EU) 2024/1772 (12) "
                    "and with any applicable retention requirement pursuant to Union law;’, read: ‘(d) "
                    "retain all evidence relating to ICT-related incidents for a period that shall be no "
                    "longer than necessary for the purposes for which the data are collected, commensurate "
                    "with the criticality of the affected business functions, supporting processes, and "
                    "ICT and information assets, in accordance with Article 8(2) of Commission Delegated "
                    "Regulation (EU) 2024/1772 (12) and with any applicable retention requirement pursuant "
                    "to Union law;’."
                ),
                "source-anchor": instrument["official-uri"],
            }],
        }]

    if not articles:
        raise ValueError(f"No articles extracted for {instrument['instrument-id']}")

    supplemental = [{
        "id": "recitals",
        "title": "Recitals",
        "coverage": "All recitals in the official source; recorded as contextual material, not independently testable obligations.",
        "disposition": "recital",
        "source-anchor": instrument["official-uri"],
    }]
    upper_body = body.upper()
    if b"ANNEX" in upper_body:
        supplemental.append({
            "id": "annexes",
            "title": "Annexes, tables and prescribed templates",
            "coverage": "All annex material in the official source; retained in its native legal format and linked rather than re-authored as OSCAL control prose.",
            "disposition": "informative-material",
            "source-anchor": instrument["official-uri"],
        })

    return {
        "$schema": "../source-snapshot.schema.json",
        "schema-version": "1.0.0",
        "instrument-id": instrument["instrument-id"],
        "as-of": as_of,
        "source-uri": instrument["official-uri"],
        "source-representation-sha256": hashlib.sha256(body).hexdigest(),
        "normalized-content-sha256": normalized_hash(articles, supplemental),
        "extraction-basis": "official-eur-lex-html",
        "articles": articles,
        "supplemental-units": supplemental,
    }


def level3_snapshot(
    instrument: dict[str, Any],
    seed: dict[str, Any],
    as_of: str,
    source_bytes: bytes | None = None,
) -> dict[str, Any]:
    seeded = seed["instruments"][instrument["instrument-id"]]
    articles: list[dict[str, Any]] = []
    for source_article in seeded["articles"]:
        number = source_article["number"]
        anchor = f"{instrument['official-uri']}#section-{number}"
        articles.append({
            "number": number,
            "title": source_article["title"],
            "chapter": None,
            "chapter-title": None,
            "section": None,
            "section-title": None,
            "source-anchor": anchor,
            "units": [{
                "paragraph": f"{int(unit['paragraph']):03d}",
                "point": unit["point"],
                "text": unit["text"],
                "source-anchor": anchor,
            } for unit in source_article["units"]],
        })
    supplemental = [{
        "id": "official-document",
        "title": "Official Level 3 document",
        "coverage": "The complete official document remains authoritative and is linked as a native artifact; catalog prose is a bounded status-aware engineering locator.",
        "disposition": "informative-material",
        "source-anchor": instrument["official-uri"],
    }]
    seed_bytes = json.dumps(seeded, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "$schema": "../source-snapshot.schema.json",
        "schema-version": "1.0.0",
        "instrument-id": instrument["instrument-id"],
        "as-of": as_of,
        "source-uri": instrument["official-uri"],
        "source-representation-sha256": hashlib.sha256(source_bytes or seed_bytes).hexdigest(),
        "normalized-content-sha256": normalized_hash(articles, supplemental),
        "extraction-basis": "curated-official-source-seed",
        "articles": articles,
        "supplemental-units": supplemental,
    }


def fetch(uri: str, timeout: float) -> bytes:
    request = urllib.request.Request(uri, headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_if_changed(path: Path, content: bytes) -> bool:
    if path.exists() and path.read_bytes() == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return True


def infer_actors(
    instrument: dict[str, Any], text: str, disposition: str, inherited: list[str] | None = None,
) -> list[str]:
    lower = text.lower()
    patterns = [
        ("management body", "management-body"),
        ("member states", "member-state"),
        ("lead overseer", "lead-overseer"),
        ("joint examination team", "joint-examination-team"),
        ("competent authorities", "competent-authority"),
        ("competent authority", "competent-authority"),
        ("the esas", "european-supervisory-authorities"),
        ("financial entities", "financial-entity"),
        ("financial entity", "financial-entity"),
        ("ict third-party service provider", "ict-third-party-service-provider"),
        ("critical ict third-party service provider", "critical-ict-third-party-provider"),
        ("tlpt authority", "tlpt-authority"),
        ("testers", "tlpt-tester"),
    ]
    subject = lower
    for modal in (" shall ", " must ", " is required to "):
        position = f" {lower} ".find(modal)
        if position >= 0:
            subject = lower[:position]
            break
    actors = [actor for phrase, actor in patterns if phrase in subject]
    if not actors and inherited:
        actors.extend(inherited)
    if disposition in {"obligation", "authority-duty"} and not actors:
        actors.append(instrument.get("default-actor", "source-addressee"))
    return list(dict.fromkeys(actors))


def classify(instrument: dict[str, Any], article: str, title: str, text: str) -> str:
    lower = text.lower()
    if instrument["kind"] == "corrigendum":
        return "amendment"
    if instrument["kind"] == "directive" and article not in {"9", "10"}:
        return "amendment"
    if "definition" in title.lower() or (article == "3" and instrument["instrument-id"] == "eu-2022-2554"):
        return "definition"
    if "shall not apply" in lower or "exempt" in lower or "by way of derogation" in lower:
        return "exemption"
    authority_terms = (
        "member state", "competent authorit", "the esas", "lead overseer",
        "oversight forum", "joint examination team", "tlpt authorit",
    )
    has_duty = " shall " in f" {lower} " or " must " in f" {lower} " or "is required to" in lower
    subject = lower
    for modal in (" shall ", " must ", " is required to"):
        position = f" {lower} ".find(modal)
        if position >= 0:
            subject = lower[:position]
            break
    if has_duty and any(term in subject for term in authority_terms):
        return "authority-duty"
    if has_duty:
        return "obligation"
    if " may " in f" {lower} " or "voluntary" in lower:
        return "permission"
    if any(term in lower for term in ("where ", "if ", "for the purposes of", "shall apply", "applies to")):
        return "condition"
    return "informative-material"


def applicability_rules(
    instrument: dict[str, Any], article: str, text: str, disposition: str,
) -> list[str]:
    lower = text.lower()
    rules = list(instrument.get("default-applicability-rule-ids", []))
    instrument_id = instrument["instrument-id"]
    article_number = int(article)

    if instrument_id == "eu-2022-2554":
        if 5 <= article_number <= 15:
            rules.append("standard-framework")
        if article_number == 16:
            rules.append("article-16-framework")
        if article_number in {26, 27}:
            rules.append("tlpt-designated")
        if 31 <= article_number <= 44:
            rules.append("critical-ict-provider")
        if article_number == 45:
            rules.append("article-45-participant")
    elif instrument_id == "eu-2024-1774":
        if 2 <= article_number <= 27:
            rules.append("standard-framework")
        elif 28 <= article_number <= 41:
            rules.append("article-16-framework")

    if "microenterprise" in lower:
        rules.append("microenterprise")
    if "payment-related" in lower or "payment service" in lower:
        rules.append("payment-services")
    if "critical or important function" in lower:
        rules.append("critical-or-important-functions")
    if "consolidated level" in lower:
        rules.append("group-level-consolidated")
    if "sub-consolidated level" in lower:
        rules.append("group-level-sub-consolidated")
    if "entity level" in lower:
        rules.append("group-level-entity")
    if disposition not in {"obligation", "authority-duty", "condition", "exemption"}:
        # These properties describe applicability, not mere textual mentions in
        # definitions or informative context.
        return []
    return list(dict.fromkeys(rules))


def atomic_id(catalog_id: str, article: str, paragraph: str, point: str | None) -> str:
    value = f"{catalog_id}-art-{int(article):03d}-par-{int(paragraph):03d}"
    if point:
        value += f"-pt-{slug_point(point)}"
    return value


def seed_metadata(seed: dict[str, Any], instrument_id: str, article: str, paragraph: str, point: str | None) -> dict[str, Any] | None:
    seeded = seed.get("instruments", {}).get(instrument_id)
    if not seeded:
        return None
    for source_article in seeded["articles"]:
        if source_article["number"] != article:
            continue
        for unit in source_article["units"]:
            if int(unit["paragraph"]) == int(paragraph) and unit["point"] == point:
                return unit
    return None


def build_coverage_ledger(
    manifest: dict[str, Any], seed: dict[str, Any], snapshots: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    instruments: list[dict[str, Any]] = []
    for instrument in manifest["instruments"]:
        snapshot = snapshots[instrument["instrument-id"]]
        units: list[dict[str, Any]] = []
        seen_control_ids: set[str] = set()
        for article in snapshot["articles"]:
            paragraph_context: dict[tuple[str, str | None], dict[str, Any]] = {}
            for source_unit in article["units"]:
                control_id = atomic_id(
                    instrument["catalog-id"], article["number"], source_unit["paragraph"], source_unit["point"],
                )
                if control_id in seen_control_ids:
                    raise ValueError(f"Duplicate atomic control ID: {control_id}")
                seen_control_ids.add(control_id)
                seeded = seed_metadata(
                    seed, instrument["instrument-id"], article["number"],
                    source_unit["paragraph"], source_unit["point"],
                )
                disposition = (
                    seeded["disposition"] if seeded
                    else classify(instrument, article["number"], article["title"], source_unit["text"])
                )
                parent_context: dict[str, Any] | None = None
                if source_unit["point"]:
                    point_parts = source_unit["point"].split("-")
                    for end in range(len(point_parts) - 1, 0, -1):
                        parent_context = paragraph_context.get(
                            (source_unit["paragraph"], "-".join(point_parts[:end]))
                        )
                        if parent_context:
                            break
                    if parent_context is None:
                        parent_context = paragraph_context.get((source_unit["paragraph"], None))
                    if (
                        not seeded
                        and disposition == "informative-material"
                        and parent_context
                        and parent_context["disposition"] in {
                            "obligation", "permission", "condition", "exemption", "authority-duty"
                        }
                    ):
                        disposition = parent_context["disposition"]
                actors = (
                    seeded["actors"] if seeded
                    else infer_actors(
                        instrument,
                        source_unit["text"],
                        disposition,
                        parent_context["actors"] if parent_context else None,
                    )
                )
                rules = (
                    seeded["applicability-rule-ids"] if seeded
                    else applicability_rules(instrument, article["number"], source_unit["text"], disposition)
                )
                if parent_context:
                    rules = list(dict.fromkeys([*parent_context["rules"], *rules]))
                paragraph_context[(source_unit["paragraph"], source_unit["point"])] = {
                    "disposition": disposition,
                    "actors": actors,
                    "rules": rules,
                }
                units.append({
                    "source-unit-id": control_id.removeprefix("dora-").replace("_", "-"),
                    "control-id": control_id,
                    "article": article["number"],
                    "paragraph": source_unit["paragraph"],
                    "point": source_unit["point"],
                    "title": f"Article {article['number']} — {article['title']}",
                    "text": source_unit["text"],
                    "source-anchor": source_unit["source-anchor"],
                    "disposition": disposition,
                    "actors": actors,
                    "applicability-rule-ids": rules,
                    "review": (
                        {
                            "status": "accepted",
                            "proposal-source": "curated-source-seed",
                            "decision": "include",
                            "method": seed["review-record"]["method"],
                            "method-version": seed["review-record"]["method-version"],
                            "evidence-reference": seed["review-record"]["evidence-reference"],
                            "note": seed["review-record"]["note"],
                        }
                        if seeded
                        else {
                            "status": "pending-review",
                            "proposal-source": "machine-proposed",
                            "decision": "include",
                            "method": CLASSIFIER_METHOD,
                            "method-version": CLASSIFIER_VERSION,
                            "evidence-reference": "tools/fetch_legal_sources.py",
                            "note": (
                                "Machine-proposed engineering classification; legal-effect, actor and "
                                "applicability metadata have not been accepted by a corpus maintainer."
                            ),
                        }
                    ),
                })
        supplemental = []
        for source_unit in snapshot["supplemental-units"]:
            decision = "link-native-artifact" if source_unit["id"] in {"annexes", "official-document"} else "exclude-as-non-control"
            supplemental.append({
                **source_unit,
                "review": {
                    "status": "pending-review",
                    "proposal-source": "machine-proposed",
                    "decision": decision,
                    "method": "supplemental-range-disposition-policy",
                    "method-version": CLASSIFIER_VERSION,
                    "evidence-reference": "tools/fetch_legal_sources.py",
                    "note": (
                        "Machine-proposed structural coverage disposition; a corpus maintainer has not "
                        "accepted conversion or exclusion as a legal-review decision."
                    ),
                },
            })
        snapshot_digest = hashlib.sha256(json_bytes(snapshot)).hexdigest()
        instruments.append({
            "instrument-id": instrument["instrument-id"],
            "catalog-id": instrument["catalog-id"],
            "snapshot-sha256": snapshot_digest,
            "coverage-status": (
                "bounded-dynamic-snapshot" if instrument.get("dynamic")
                else "bounded-curated-source" if instrument["level"] == 3
                else "complete-operative-text"
            ),
            "source-unit-granularity": (
                "Every extracted operative article paragraph and labeled point; recitals and native annex artifacts are separately disposed."
            ),
            "units": units,
            "supplemental-units": supplemental,
        })
    reviews = [
        unit["review"]
        for instrument in instruments
        for unit in [*instrument["units"], *instrument["supplemental-units"]]
    ]
    pending_count = sum(review["status"] == "pending-review" for review in reviews)
    accepted_count = sum(review["status"] == "accepted" for review in reviews)
    return {
        "$schema": "./coverage-ledger.schema.json",
        "schema-version": "1.1.0",
        "as-of": manifest["as-of"],
        "classification-basis": (
            "Machine-proposed deterministic modality, actor and applicability classification over official "
            "English source units, with explicit curated Level 3 status boundaries. Structural coverage "
            "completeness is separate from legal review and is not a compliance opinion."
        ),
        "release-readiness": {
            "status": "blocked-pending-review" if pending_count else "ready",
            "gate": "no-pending-review",
            "pending-review-count": pending_count,
            "accepted-review-count": accepted_count,
            "note": (
                "Release readiness is blocked until every machine-proposed unit and supplemental "
                "disposition has an evidence-backed accepted review record."
            ),
        },
        "instruments": instruments,
    }


def observe_remote_sources(
    manifest: dict[str, Any], selected: set[str], timeout: float,
) -> int:
    """Compare official remote representations without modifying the corpus."""
    inventory_baseline = read_json(INVENTORY_OBSERVATION_PATH)
    inventory_uri = manifest["inventory-source"]
    if inventory_baseline["source-uri"] != inventory_uri:
        raise ValueError("Inventory observation source does not match the source manifest")
    recorded_inventory_digest = inventory_baseline["normalized-link-set-sha256"]
    expected_inventory_digest = inventory_link_digest(inventory_baseline["links"])
    if recorded_inventory_digest != expected_inventory_digest:
        raise ValueError("Pinned inventory link-set checksum does not match its checked-in links")
    print(f"observing inventory: {inventory_uri}", file=sys.stderr)
    try:
        inventory_bytes = fetch(inventory_uri, timeout)
    except (OSError, urllib.error.URLError) as error:
        raise RuntimeError(f"failed to observe DORA inventory: {error}") from error
    inventory_links = extract_inventory_links(inventory_bytes, inventory_uri)
    baseline_links = inventory_baseline["links"]
    added_links = sorted(set(inventory_links) - set(baseline_links))
    removed_links = sorted(set(baseline_links) - set(inventory_links))
    inventory_changed = bool(added_links or removed_links)
    inventory_observation = {
        "source-uri": inventory_uri,
        "comparison-scope": "normalized-dora-legal-provisions-link-set",
        "baseline-sha256": inventory_baseline["normalized-link-set-sha256"],
        "observed-sha256": inventory_link_digest(inventory_links),
        "added-links": added_links,
        "removed-links": removed_links,
        "status": "review-required" if inventory_changed else "unchanged",
        "promotion": "none-read-only-observation",
    }
    observations: list[dict[str, Any]] = []
    for instrument in manifest["instruments"]:
        instrument_id = instrument["instrument-id"]
        if selected and instrument_id not in selected:
            continue
        print(f"observing {instrument_id}: {instrument['fetch-uri']}", file=sys.stderr)
        try:
            source_bytes = fetch(instrument["fetch-uri"], timeout)
        except (OSError, urllib.error.URLError) as error:
            raise RuntimeError(f"failed to observe {instrument_id}: {error}") from error

        if instrument["source-format"] == "eurlex-html":
            observed_snapshot = parse_eurlex(instrument, source_bytes, manifest["as-of"])
            comparison_scope = "normalized-extracted-source-units"
            baseline = instrument["source-checksum"]["value"]
            observed = observed_snapshot["normalized-content-sha256"]
        else:
            snapshot = read_json(ROOT / instrument["snapshot"])
            comparison_scope = "official-representation"
            baseline = snapshot["source-representation-sha256"]
            observed = hashlib.sha256(source_bytes).hexdigest()

        changed = observed != baseline
        observations.append({
            "instrument-id": instrument_id,
            "official-uri": instrument["official-uri"],
            "comparison-scope": comparison_scope,
            "baseline-sha256": baseline,
            "observed-sha256": observed,
            "status": "review-required" if changed else "unchanged",
            "promotion": "none-read-only-observation",
        })

    review_required = [item["instrument-id"] for item in observations if item["status"] == "review-required"]
    if inventory_changed:
        review_required.insert(0, "inventory-link-set")
    print(json.dumps({
        "mode": "read-only-remote-observation",
        "as-of": manifest["as-of"],
        "inventory-discovery": inventory_observation,
        "review-required": review_required,
        "observations": observations,
    }, indent=2))
    return 1 if review_required else 0


def validate_snapshot(snapshot: dict[str, Any]) -> None:
    expected = normalized_hash(snapshot["articles"], snapshot["supplemental-units"])
    if snapshot["normalized-content-sha256"] != expected:
        raise ValueError(
            f"Snapshot {snapshot['instrument-id']} normalized hash mismatch: "
            f"{snapshot['normalized-content-sha256']} != {expected}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--instrument", action="append", default=[], help="refresh only this instrument-id (repeatable)")
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--offline", action="store_true", help="use checked-in snapshots and materialize missing Level 3 seeds only")
    parser.add_argument("--check", action="store_true", help="check snapshots and ledger without writing or using the network")
    parser.add_argument(
        "--observe", action="store_true",
        help="read-only remote drift observation; never updates snapshots, seeds, checksums or the ledger",
    )
    args = parser.parse_args()

    if args.observe and (args.check or args.offline):
        parser.error("--observe cannot be combined with --check or --offline")

    manifest = read_json(args.manifest)
    seed = read_json(LEVEL3_SEED_PATH)
    selected = set(args.instrument)
    known = {item["instrument-id"] for item in manifest["instruments"]}
    unknown = selected - known
    if unknown:
        parser.error(f"unknown instrument-id(s): {', '.join(sorted(unknown))}")

    if args.observe:
        return observe_remote_sources(manifest, selected, args.timeout)

    snapshots: dict[str, dict[str, Any]] = {}
    changed: list[str] = []
    for instrument in manifest["instruments"]:
        instrument_id = instrument["instrument-id"]
        snapshot_path = ROOT / instrument["snapshot"]
        should_refresh = not args.check and not args.offline and (not selected or instrument_id in selected)

        if should_refresh:
            print(f"fetching {instrument_id}: {instrument['fetch-uri']}", file=sys.stderr)
            try:
                source_bytes = fetch(instrument["fetch-uri"], args.timeout)
            except (OSError, urllib.error.URLError) as error:
                raise RuntimeError(f"failed to fetch {instrument_id}: {error}") from error
            if instrument["source-format"] == "eurlex-html":
                snapshot = parse_eurlex(instrument, source_bytes, manifest["as-of"])
            else:
                snapshot = level3_snapshot(instrument, seed, manifest["as-of"], source_bytes)
            if write_if_changed(snapshot_path, json_bytes(snapshot)):
                changed.append(str(snapshot_path.relative_to(ROOT)))
        elif snapshot_path.exists():
            snapshot = read_json(snapshot_path)
        elif instrument["instrument-id"] in seed.get("instruments", {}):
            snapshot = level3_snapshot(instrument, seed, manifest["as-of"])
            if args.check:
                raise ValueError(f"missing checked-in snapshot: {snapshot_path.relative_to(ROOT)}")
            if write_if_changed(snapshot_path, json_bytes(snapshot)):
                changed.append(str(snapshot_path.relative_to(ROOT)))
        else:
            raise ValueError(
                f"missing checked-in snapshot for {instrument_id}; run without --offline/--check to fetch it"
            )
        validate_snapshot(snapshot)
        snapshots[instrument_id] = snapshot

    ledger = build_coverage_ledger(manifest, seed, snapshots)
    expected_ledger = json_bytes(ledger)
    if args.check:
        if not LEDGER_PATH.exists() or LEDGER_PATH.read_bytes() != expected_ledger:
            print("coverage ledger drift: run tools/fetch_legal_sources.py --offline", file=sys.stderr)
            return 1
    elif write_if_changed(LEDGER_PATH, expected_ledger):
        changed.append(str(LEDGER_PATH.relative_to(ROOT)))

    checksum_report = {
        instrument_id: snapshot["normalized-content-sha256"]
        for instrument_id, snapshot in snapshots.items()
    }
    print(json.dumps({"changed": changed, "normalized-source-checksums": checksum_report}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
