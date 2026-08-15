# OSCAL-DORA-EN

An open, English EU-core representation of the Digital Operational Resilience Act ecosystem in [OSCAL](https://pages.nist.gov/OSCAL/learn/concepts/layer/), designed for financial companies that already operate ISO/IEC 27001 management systems.

The DORA baseline is built from atomic legal obligations in Regulation (EU) 2022/2554 and its associated instruments. ISO/IEC 27001 is used only through identifiers: this repository includes no ISO control titles, measures, guidance, or other licensed standard content. An ISO certificate and its evidence can support an implementation, but neither is treated as a DORA compliance result.

> This project is machine-readable compliance engineering material, not legal advice, certification, regulatory acceptance, or a replacement for official filing and supervisory channels.

## Current review status

The corpus is structurally generated and schema-valid, but it is **not yet production-release-ready**. The checked-in legal coverage ledger has 2,432 machine-proposed classifications awaiting evidence-backed review (alongside 7 narrowly accepted Level 3 locator decisions). The ISO mapping inventory discovers 1,683 DORA obligation or authority-duty controls, all 1,683 of which still require a reviewed relationship or explicit no-relationship disposition. Accordingly, the release workflow fails closed at its `--release-ready` gate.

These counts are machine-readable in `legal/coverage-ledger.json` and `mappings/generated/dora-to-iso-iec-27001.coverage.json`. Generated profiles and examples are engineering references; they must not be presented as a reviewed legal baseline or a compliance determination.

## Included scope

- Regulation (EU) 2022/2554 and Directive (EU) 2022/2556.
- The English EU-level delegated and implementing acts listed in `legal/source-manifest.json`, including corrigenda as independently versioned sources.
- Separate, non-binding inventory entries for Level 3 guidelines, Q&As, opinions, and dynamic designations.
- OSCAL Catalogs, Profiles and resolved catalogs, an identifier-only ISO locator, a reviewed DORA-to-ISO mapping and its mechanically derived ISO-to-DORA navigation view, Component Definitions, SSPs, Assessment Plans, Assessment Results, and POA&Ms.
- Explicit applicability contexts for financial entities, authorities, ICT providers, critical ICT providers, Lead Overseers, and joint examination teams.

National transposition, Member-State options, authority-specific instructions, organization evidence, and live provider designations belong in downstream packs and private adapters.

## Repository layout

| Path | Purpose |
| --- | --- |
| `legal/` | Official-source manifest and provision coverage ledger |
| `src/eu/` | Canonical legal OSCAL Catalogs, one per instrument version |
| `src/external/` | Canonical identifier-only external-framework inputs |
| `rules/` | Applicability context schema and deterministic rules |
| `profiles/` | Generated applicability Profiles, decisions, and resolved catalogs |
| `mappings/` | ISO locator and DORA-to-ISO mapping artifacts |
| `components/` | Synthetic Component Definitions |
| `examples/` | Synthetic SSP/AP/AR/POA&M lifecycle examples |
| `native-artifacts/` | Sanitized non-OSCAL files linked by digest |
| `release/` | Generated XML, JSON, and YAML distribution tree |
| `tools/` | Fetch, generation, conversion, validation, and release tooling |

See [architecture](docs/architecture.md), [applicability and ISO reuse](docs/applicability-and-iso.md), [public crosswalk evaluation](docs/secondary-crosswalk-evaluation.md), [legal corpus](docs/legal-corpus.md), [reference stack](docs/reference-stack.md), and [claim boundaries](docs/conformance.md).

## Build and validate

Python 3.11 or later and Java 11 or later are required. The build downloads only tools listed in `oscal.lock.json` and rejects a digest mismatch.

```powershell
python -m pip install --require-hashes -r requirements-dev.lock
python tools/toolchain.py fetch
python tools/build.py
python tools/validate.py --offline
python -m pytest
```

To prove that committed generated content is current without changing files:

```powershell
python tools/build.py --check
git status --porcelain --untracked-files=all
```

Fetching the latest official sources is a distinct, reviewable operation. It never silently changes the accepted legal corpus during an ordinary build.

## Versioning

Corpus releases identify both the repository version and the observed legal-source snapshot. OSCAL tooling is pinned to version 1.2.3. Release archives include the source manifest and artifact checksums; the release workflow publishes an external GitHub build-provenance attestation over the archive digest. Monitoring may open a review signal when an official source changes; it does not auto-promote changed legal text.

## Rights and attribution

Project-authored work is Apache-2.0 licensed. EU source texts retain their source status and are subject to the EUR-Lex legal notice. ISO content is not distributed. See [notices](NOTICE.md) for the precise boundary.
