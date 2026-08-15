# DORA legal-source corpus

This repository represents the current English EU-core DORA source stack as 21 separate OSCAL 1.2.3 catalogs. It keeps binding Level 1 and Level 2 acts separate from Level 3 guidance, decisions, opinions, Q&As and publications so downstream profiles can select sources without changing their legal effect.

The corpus is a compliance-engineering aid. OSCAL validity and structural source coverage do not establish legal applicability, DORA compliance, certification or supervisory acceptance.

## Corpus layers

The legal source pipeline has four auditable layers:

1. `legal/source-manifest.json` is the curated instrument inventory. It records the official source, dates, status, instrument-level legal effect, a normalized content checksum and the checked-in snapshot path.
2. `legal/snapshots/*.json` contains normalized article, paragraph and labeled-point source units. Level 1 and Level 2 units are extracted from official English EUR-Lex HTML. Level 3 snapshots use bounded, explicitly curated locators and retain the complete official document as a native artifact.
3. `legal/coverage-ledger.json` records a disposition for every extracted operative unit and an explicit treatment for recitals, annexes and Level 3 native documents. Structural coverage status and legal-review status are separate fields.
4. `src/eu/catalogs/*-catalog.xml` contains one deterministic OSCAL catalog per instrument. No catalog merges a non-binding source into a binding act.

The JSON documents are governed by:

- `legal/source-manifest.schema.json`
- `legal/inventory-observation.schema.json`
- `legal/source-snapshot.schema.json`
- `legal/level3-source-units.schema.json`
- `legal/coverage-ledger.schema.json`

## Current English inventory

The inventory is curated as of 2026-08-15 from the [EIOPA DORA policy page](https://www.eiopa.europa.eu/digital-operational-resilience-act-dora_en), official EUR-Lex records and official EIOPA publications.

### Level 1

| Instrument | Representation | Effect boundary |
| --- | --- | --- |
| Regulation (EU) 2022/2554 | `eu-2022-2554` | Binding and directly applicable, subject to its scope and application provisions |
| Directive (EU) 2022/2556 | `eu-2022-2556` | Binding as a directive and dependent on Member State transposition; not treated as directly applicable entity controls |

### Level 2

The manifest includes the final delegated and implementing acts 2024/1502, 2024/1505, 2024/1772, 2024/1773, 2024/1774, 2024/2956, 2025/295, 2025/301, 2025/302, 2025/420, 2025/532 and 2025/1190.

It also includes the 15 May 2025 corrigendum to Delegated Regulation (EU) 2024/1774 as the date-qualified instrument `eu-2024-1774-corr-2025-05-15`. Its official source is CELEX `32024R1774R(02)`. It is a correction to 2024/1774, not a synthetic Regulation 2025/90420. The corrected Article 22(d) reference is to Article 8(2) of Delegated Regulation (EU) 2024/1772.

Each Level 2 catalog remains independent so its scope, application date, actors and dependencies can be assessed without flattening it into the Level 1 regulation.

### Level 3 and dynamic material

| Source | Representation | Effect boundary |
| --- | --- | --- |
| JC 2024 34 costs-and-losses guidelines | `esa-2024-34` | Non-binding supervisory-convergence guidelines |
| JC/GL/2024/36 oversight-cooperation guidelines | `esa-2024-36` | Non-binding comply-or-explain guidance addressed to authorities |
| ESA 2024 22 reporting decision | `esa-2024-22` | Binding only on its competent-authority addressees; not a financial-entity obligation |
| EIOPA-BoS-24/425 opinion | `eiopa-2024-425` | Non-binding opinion |
| Joint ESAs DORA Q&A collection | `esa-2026-dora-qas` | Dynamic, non-binding interpretive collection with answer-specific final, revised, under-review or rejected status |
| Published critical ICT third-party provider list | `esa-2025-ctpp-list` | Dynamic informative publication reflecting separate provider-specific designation decisions; the list is not represented as those decisions |

Level 3 catalog statements are bounded engineering locators, not re-authored authoritative legal text. The official PDF or page linked from each catalog remains the source to review.

## Stable atomic identifiers

Operative source units use:

```text
dora-{year}-{number}-art-{NNN}-par-{NNN}[-pt-{point-path}]
```

Article and paragraph segments are always three digits. Examples:

```text
dora-2022-2554-art-005-par-002
dora-2024-1774-art-022-par-001-pt-d
dora-2024-1774-corr-2025-05-15-art-022-par-001-pt-d
```

Point paths preserve the source label in a normalized suffix. If EUR-Lex restarts a point label within the same paragraph, a deterministic occurrence suffix prevents collisions. Identifiers describe source location, not an interpretation or implementation requirement.

## Coverage and review evidence

The coverage ledger uses exactly these source-unit dispositions:

```text
obligation, permission, condition, exemption, definition, recital,
authority-duty, amendment, informative-material
```

`complete-operative-text` means every operative article paragraph and extracted labeled point in the checked-in EUR-Lex snapshot has a ledger record. `bounded-curated-source` and `bounded-dynamic-snapshot` expressly do not claim full re-expression of a Level 3 document or dynamic collection.

The Level 1 and Level 2 disposition, actor and applicability assignments are machine proposals produced by a versioned deterministic method. They are marked `pending-review`; they are not labeled as if a person had reviewed them. Explicit Level 3 seed decisions are `accepted` only within their narrow maintained locator scope. The checked-in ledger therefore has `release-readiness.status` set to `blocked-pending-review` even though its structural coverage is complete.

Generated controls carry review provenance in the DORA extension namespace:

- `review-status`
- `review-proposal-source`
- `review-method`
- `review-method-version`
- `review-decision`

The release gate fails closed while any review is pending:

```powershell
python tools/generate_legal_catalogs.py --release-check
```

Normal catalog generation remains available for engineering review and produces artifacts that retain the pending status.

## DORA OSCAL extension properties

Custom properties use the canonical namespace:

```text
https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora
```

Every obligation or authority-duty unit has one or more `actor` properties. Conditional units use supported `applicability-rule-id` values where the source condition can be represented by the repository's applicability vocabulary. A missing or unresolved applicability rule is not silently treated as universally applicable.

`legal-effect` on a control is its source-unit disposition. `instrument-legal-effect` in catalog metadata preserves the separate instrument-level classification, such as directly applicable regulation, transposition-dependent directive, non-binding guideline or informative publication.

## Deterministic generation and checks

Rebuild the ledger from checked-in snapshots without network access:

```powershell
python tools/fetch_legal_sources.py --offline
```

Verify snapshot hashes, ledger determinism and catalog determinism:

```powershell
python tools/fetch_legal_sources.py --check
python tools/generate_legal_catalogs.py --check
```

Regenerate the 21 OSCAL XML catalogs:

```powershell
python tools/generate_legal_catalogs.py
```

The generator uses stable UUIDv5 identities bound to instrument ID and normalized source checksum. Identical checked-in inputs therefore produce byte-identical XML.

## Source refresh and drift observation

A full network refresh downloads official sources. EUR-Lex HTML is re-extracted; Level 3 normalized units continue to come from the curated bounded seed while the official remote representation checksum is refreshed:

```powershell
python tools/fetch_legal_sources.py
```

Use the read-only observation mode in scheduled source monitoring:

```powershell
python tools/fetch_legal_sources.py --observe
python tools/fetch_legal_sources.py --observe --instrument esa-2026-dora-qas
```

Observation mode never writes snapshots, seeds, manifest checksums or the coverage ledger. It compares normalized extracted content for EUR-Lex acts and official representation bytes for Level 3 and dynamic sources. It emits a machine-readable JSON report and exits nonzero when review is required. A Level 3 representation change can be packaging-only, so the signal requires review and never promotes remote material automatically.

The same observation also compares the normalized official-link set under the EIOPA page's Level 1, Level 2 and Level 3 legal-provisions section with `legal/inventory-observation.json`. Added or removed links produce an `inventory-link-set` review signal. This detects newly listed acts or guidance without inserting them into the source manifest, snapshots or catalogs. The baseline link set is checksum-pinned and must be updated only after the inventory change has been assessed.

When a source changes, review the official source and legal effect first, then update the snapshot or curated seed, manifest checksum, ledger and catalogs together. A clean deterministic check proves repository consistency; it does not prove that the legal judgment is correct.
