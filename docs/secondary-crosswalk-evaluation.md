# Evaluation of public DORA-to-ISO crosswalks

This repository treats public crosswalks as non-authoritative review aids. They do not replace the official DORA corpus, lawfully accessed ISO/IEC 27001:2022+Amd 1:2024 content, or an evidence-backed decision for each atomic DORA source control. The machine-readable observation record is [`mappings/secondary-crosswalk-observations.json`](../mappings/secondary-crosswalk-observations.json).

## Comparative result

| Source | Useful scope | Main limitation | Repository decision |
| --- | --- | --- | --- |
| [OpenKRITIS, “DORA für Finanzunternehmen”](https://www.openkritis.de/massnahmen/dora-nis2-kritis-mapping.html) | 47 finance rows across 23 DORA articles; the strongest publicly visible row-level candidate inventory evaluated | Mixed paragraph/article granularity; no set-relation semantics, row evidence, residual gaps, or open licence | Use to prioritize private review only |
| [Kopexa cross-mapping](https://kopexa.com/de/catalog/dora/iso-27001-mapping) | Five pillars and eight article groups | Thematic ranges and unexplained percentage estimates, not atomic obligations | Use as thematic corroboration or disagreement evidence only |
| [Regulation DORA mapping guide](https://www.regulation-dora.eu/blog/iso-27001-to-dora-mapping-guide) | A small first-pillar table and supporting prose | Six detailed rows despite a control-by-control claim; no reproducible method; restrictive terms | Do not ingest; use as a thematic observation only |
| [Atoro guide shared by Tom McNamara](https://www.linkedin.com/posts/tom-mcnamara-_iso27001doramapping-activity-7242912419981725696-oHcR) | 30 selected rows for Articles 5-14 | Partial scope, unstated ISO edition, an invalid or ambiguous identifier, missing DORA applicability qualifiers, and unsupported full-compliance language | Retain only as an unreviewed hypothesis list |
| [SCF Connect Labs and published STRMs](https://tools.scfconnectlabs.com/) | NIST IR 8477-style DORA-to-SCF and ISO-to-SCF candidate legs with explicit relationships | No direct DORA-to-ISO map; Labs has no DORA entries, versions differ across artifacts, ISO STRM omits Annex A, DORA scope is partial, and reuse is CC BY-ND | Use shared exact-version SCF identifiers to prioritize direct review only |

None of the five sources demonstrates complete consideration of ISO/IEC 27001:2022/Amd 1:2024 or supplies the evidence needed to assert an OSCAL relationship for every atomic DORA obligation. SCF is the only evaluated source that defines directional set relationships, but it maps DORA and ISO separately to SCF rather than directly to each other and does not supply direction-specific residual gaps.

## OpenKRITIS finance section

OpenKRITIS is the most useful of the public sources reviewed. Its finance section contains plausible candidate clusters around asset inventories, access control, monitoring, backup, resilience, and ICT third-party risk. Across the public sources, the most visible convergence is:

- Article 8 with `A.5.9`;
- Article 10 with `A.8.15` and `A.8.16`;
- Articles 11-12 with `A.5.29`, `A.5.30`, and `A.8.13`; and
- Articles 28-30 with `A.5.19` through `A.5.22`.

This convergence sets review priority; it does not establish a relationship. The sources may not be independent, the rows do not have the same DORA boundaries, and each DORA paragraph can contain residual obligations beyond the cited ISO identifiers.

OpenKRITIS also demonstrates why mechanical import is unsafe. Some rows combine multiple paragraphs or articles, two rows use the broad range `4.1-10.2`, Article 16 is described only as mapping to “many” controls, and nine finance rows show a dash whose meaning is not defined. Those dashes cannot become `no-relationship`. The finance table covers selected Regulation (EU) 2022/2554 requirements, not the full Level 1, Level 2, and Level 3 corpus.

The public sources disagree materially around Articles 24-27. OpenKRITIS emphasizes secure development and testing identifiers for Article 25 while leaving threat-led penetration testing without an ISO entry; Kopexa and Regulation DORA emphasize different vulnerability, review, and testing identifiers. This disagreement is direct evidence against exploding article-level rows into atomic mappings.

## Atoro guide

The Atoro document's 30 rows can help an ISO-certified financial entity identify likely work packages within the ICT risk-management pillar. Its conclusion nevertheless exceeds its evidence: Articles 5-14 are not “full DORA,” and a mapping does not establish implementation or compliance.

Several rows require correction before they can even serve as mapping candidates:

- `8.1.2` is not an ISO/IEC 27001:2022 clause identifier. The guide does not state an ISO edition, so the intended reference cannot be resolved safely.
- DORA Article 11(1) says the ICT business continuity policy *may* be a dedicated specific policy. Recommending that it be separate as if DORA requires separation overstates the law.
- Article 11(7) applies to financial entities other than microenterprises; the guide omits that condition.
- Article 12(4) requires redundant ICT capacities for non-microenterprises while requiring microenterprises to assess the need based on risk profile. The guide flattens that distinction.
- Article 13(1) concerns vulnerability and cyber-threat information, but the guide omits the apparent `A.5.7` candidate while citing incident-planning material. That mismatch needs review against licensed ISO text.
- Article 14(3) requires at least one person to implement the communication strategy; describing this as a dedicated role can imply a stronger staffing requirement.

These findings do not prove that the remaining rows are correct. They show that the document should be used to generate review questions, not mapping decisions.

## SCF pivot and counterclockwise mapping

The Labs page exposes public SCF 2026.1 Catalog, Assessment Plan, and non-OSCAL JSON downloads. The full JSON has ISO framework links but no DORA entry, while the OSCAL Catalog represents cross-references as generic `mapped-to` links rather than OSCAL set relationships. One Catalog also declares SCF 2025.3 and OSCAL 1.0.4 despite its 2026.1 filename. It cannot be ingested as a current DORA Mapping Collection.

SCF separately publishes a [DORA STRM](https://content.securecontrolsframework.com/strm/scf-strm-emea-eu-dora-2023.pdf) and an [ISO/IEC 27001:2022 STRM](https://content.securecontrolsframework.com/strm/scf-strm-general-iso-27001-2022.pdf), both against SCF 2026.2. The former has 513 rows covering 311 distinct DORA focal-document identifiers; the latter has 329 rows covering 161 ISO clause identifiers. The ISO artifact covers clauses 1.0 through 10.2(g), not Annex A. The DORA artifact covers selected parts of Articles 4-31 and 45, not full Level 1 or the Level 2 and Level 3 ecosystem. SCF documents an expert-derived [NIST IR 8477 relationship method](https://securecontrolsframework.com/start-here/set-theory-relationship-mapping-strm/), but its [terms](https://securecontrolsframework.com/terms-and-conditions) apply CC BY-ND and restrict distribution of adapted material.

Those two legs form a candidate graph, `DORA -> SCF <- ISO`; they are not a transitive DORA-to-ISO crosswalk. If both DORA and ISO are subsets of the same broader SCF control, they may still be disjoint, overlap, or contain one another. Two `intersects-with` legs are similarly indeterminate. A shared, exact-version SCF control can therefore enqueue a candidate pair for direct review, but it cannot populate the reviewed decision ledger.

For a directly reviewed DORA-to-ISO relationship, a counterclockwise ISO-to-DORA view is safe to derive mechanically: `subset-of` becomes `superset-of`, `superset-of` becomes `subset-of`, and symmetric relationships retain their name. The reverse view must preserve the original pair grouping and provenance and carry a distinct residual ISO gap. It must not reverse or compose SCF content, and it remains a navigation view rather than another authored decision source.

## Required decision method

For every discovered DORA obligation or authority duty, the reviewer must:

1. start from the atomic OSCAL source control and its official legal anchor;
2. evaluate the current DORA instrument version and applicability conditions;
3. compare it with lawfully accessed ISO/IEC 27001:2022+Amd 1:2024 material and the organization's scoped Statement of Applicability;
4. choose a directional OSCAL relationship only when its set meaning is supported;
5. document the rationale, confidence, residual DORA gap, versions, reviewer, review date, and evidence locators; and
6. record an explicit reviewed `no-relationship` decision when appropriate rather than deriving it from a blank or dash.

The public source URL and exact row locator may be recorded as secondary supporting evidence. The official DORA text and the licensed ISO material remain the decision basis. No public crosswalk table is redistributed by this project.
