# Architecture

OSCAL-DORA-EN is an independent companion content repository modeled on the source/generated discipline of `usnistgov/oscal-content`. Canonical OSCAL is XML. JSON and YAML are release representations produced from the pinned NIST converter. Generated files are committed and CI rejects drift; CI never force-pushes generated content.

## Legal layer

Each independently versioned EU instrument has its own OSCAL Catalog under `src/eu/`. Groups follow the instrument's chapter, section, and article hierarchy. A control represents one independently applicable and testable legal obligation. A stable identifier such as `dora-2022-2554-art-005-par-002-pt-a` encodes the instrument and source location, not a mutable title.

The source manifest records the ELI or CELEX identity, legal effect, language, relevant dates, status, checksum, and supersession relationship. The coverage ledger gives every parsed source unit exactly one disposition: obligation, permission, condition, exemption, definition, recital, authority duty, amendment, or informative. Derived assessment material is kept outside the legal catalog statement.

The project extension namespace is permanent:

`https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora`

## Applicability layer

Applicability rules consume an explicit organization context. They produce an OSCAL Profile, a decision ledger with provenance and rationale, and an unresolved-decision report. An unresolved legal or factual predicate blocks finalization. Proportionality changes implementation depth unless an explicit provision creates an exclusion. Article 16 eligibility and microenterprise status are separate facts.

Profiles cover financial-entity types, the standard and simplified frameworks, microenterprise deltas, payment-service incidents, TLPT, entity and group levels, ICT providers, critical ICT providers, competent authorities, Lead Overseers, and joint examination teams.

## ISO reuse layer

The ISO locator is deliberately content-free. It contains only ISO/IEC 27001:2022 and Amendment 1:2024 clause and Annex A identifiers plus the neutral statement `Licensed text intentionally omitted.` The sole authored mapping source is `mappings/dora-to-iso.decisions.json`, in which DORA obligations are sources and ISO identifiers are targets. Each reviewed decision records one of `equal-to`, `equivalent-to`, `subset-of`, `superset-of`, `intersects-with`, or `no-relationship`, together with method, rationale, versions, confidence, and separate residual DORA and ISO gaps.

The forward artifact is `mappings/generated/dora-to-iso-iec-27001.mapping.xml`. `mappings/generated/iso-iec-27001-to-dora.mapping.xml` is a mechanical, non-authoritative reverse view: `subset-of` and `superset-of` exchange meanings, while the other relationships remain unchanged. Because one OSCAL `mapping` has one source resource and one target resource, the reverse Mapping Collection contains one `mapping` per DORA target catalog. Each authored many-to-many set stays one `map`; it is not expanded into independently reviewed pairs. A `targetIdentifiers: ["*"]` no-relationship disposition reverses as one whole-ISO-catalog set assertion, not as 137 pairwise findings. Both mapping artifacts appear only when reviewed forward decisions exist. An ISO certificate is evidence with a bounded scope, never a DORA result.

## Implementation and assessment layers

Sanitized examples demonstrate Component Definition, SSP, Assessment Plan, Assessment Results, and POA&M artifacts for a standard financial entity, an Article 16 entity, and a critical ICT provider. Native DORA registers, incident forms, TLPT deliverables, contractual records, and supervisory submissions stay external. Examples link only to synthetic files using identifiers and SHA-256 digests.

## Processing flow

```text
official EU source + checksum
             |
             v
 source manifest -> coverage ledger -> legal OSCAL catalogs
                                             |
 organization context -> applicability rules-+-> profiles -> resolved catalogs
                                             |
 ISO identifier locator -> mapping ledger ---+
                                             |
                                             v
                       component / SSP / AP / AR / POA&M examples
                                             |
                                             v
                     XML -> pinned NIST converter -> JSON + YAML release
```
