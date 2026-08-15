# Applicability profiles and the ISO/IEC 27001 locator

This subsystem turns an explicit organizational context into an OSCAL Profile, a selection-only resolved Catalog, and machine-readable decision ledgers. It also publishes a DORA-to-ISO control mapping whose ISO side contains identifiers only. It does not determine legal applicability for an organization, reproduce ISO content, establish implementation, or establish compliance.

## Catalog annotation contract

Catalog properties use the namespace `https://arthurianresolve.github.io/OSCAL-DORA-EN/ns/dora`. The controlled vocabulary is in `rules/extension-vocabulary.json`; the executable conditions are in `rules/applicability-rules.json`.

Every obligation control must have at least one `actor` property, either directly or inherited from a containing group. A conditional obligation also has one or more `applicability-rule-id` properties. Multiple actors are alternatives. Rule families and ungrouped rules are conjunctive, while members of the framework, enterprise-size, and group-level selector families are alternatives. The canonical conditional rule IDs are:

- `standard-framework` and `article-16-framework`
- `microenterprise` and `non-microenterprise`
- `payment-services`, `tlpt-designated`, `critical-ict-provider`, `article-45-participant`, and `critical-or-important-functions`
- `group-level-entity`, `group-level-sub-consolidated`, and `group-level-consolidated`

An `entity-type` property narrows a financial-entity obligation. `group-level`, `member-state`, and `competent-authority` are direct selectors. A `proportionality` property is recorded in the decision ledger but is never an exclusion predicate. An obligation is removed only by an explicit actor/entity mismatch, Article 2 exclusion, direct legal selector, or applicability rule.

## Context and generation

The context schema is `rules/applicability-context.schema.json`. It covers every financial-entity type and every actor token used by the legal corpus, including management bodies, Member States, the European Supervisory Authorities, TLPT actors, ICT providers, competent authorities, the Lead Overseer, joint examination teams, and the European Commission. It also covers Article 2 exclusions, Member State and authority, group level, payment services, TLPT, critical-provider designation, Article 45 participation, and critical or important functions.

`microenterprise` and `article16Eligible` are independent facts. The generator does not infer one from the other. Both must be decided for a financial entity. Other nullable facts become blocking only when a potentially applicable control depends on them.

Run the three checked-in example contexts against catalogs discovered under `src/eu`, with the documented fallback roots:

```powershell
python tools/generate_profiles.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python tools/generate_profiles.py --check
```

Generate one organization-specific profile without changing the checked-in examples:

```powershell
python tools/generate_profiles.py `
  --context company-private/context.json `
  --catalog-dir src/eu `
  --output-dir company-private/profiles `
  --resolved-dir company-private/resolved
```

For each context, the generator emits:

- `profiles/generated/<id>_profile.xml`, an OSCAL 1.2.3 Profile with exact `with-id` selections;
- `profiles/resolved/<id>.catalog.xml`, a deterministic selection-only resolved Catalog;
- `profiles/generated/<id>.decisions.json`, one include, exclude, or unresolved decision per source control; and
- `profiles/generated/<id>.unresolved.json`, including `blocking: true` whenever finalization is unsafe.

The final OSCAL files are not written when a catalog annotation, referenced rule, or required fact is unresolved. Exit status `2` means finalization was blocked; exit status `1` in `--check` mode means generated artifacts drifted.

The checked-in resolved catalogs provide reviewable output and preserve selected source controls and referenced back-matter resources. NIST's pinned OSCAL 1.2.3 resolver remains the independent reproduction path.

### Bounded profile matrix

`profiles/profile-matrix.json` is the deterministic composition interface beyond the three checked-in materialized reference contexts. It contains 45 complete named templates: a standard archetype for every financial-entity type plus bounded templates for the Article 16-eligible categories, a microenterprise case, payment services, TLPT, Article 45, each group level, ICT providers, competent authorities, the Lead Overseer, joint examination teams, and the remaining legal-corpus actors.

The matrix deliberately avoids a Cartesian product. A template describes one coherent set of facts; an organization copies it into a private context and changes facts based on its own applicability decision. The European Commission actor is accepted by the context schema but intentionally listed under `nonRequirementActors`: the current reviewed corpus assigns it no obligation or authority duty, and an empty OSCAL Profile would be invalid and misleading. Materialize one or every bounded template with:

```powershell
python tools/generate_profiles.py --matrix-profile dora-financial-type-insurance-undertaking
python tools/generate_profiles.py --all-matrix-profiles
```

Financial-entity type is always preserved in the context and decision ledger. It changes selection only where a reviewed catalog control has an `entity-type` annotation. The current EU catalogs predominantly state the generic `financial-entity` actor, so different type archetypes can legitimately resolve to the same EU-core control set; a filename difference is not evidence of a different legal scope.

Only the three end-to-end reference cases are committed as generated XML and ledgers; the 45 matrix templates are generated on demand to avoid committing dozens of largely duplicate multi-megabyte resolved catalogs. The checked-in public profile filenames are `profiles/generated/dora-financial-entity-full_profile.xml`, `profiles/generated/dora-article-16_profile.xml`, and `profiles/generated/dora-critical-provider_profile.xml`; their resolved catalogs use the same IDs under `profiles/resolved/`. Entity-type detail remains in the decision ledger and resolved content rather than the filename.

## ISO identifier-only boundary

`src/external/iso-iec-27001/iso-iec-27001-2022-a1-2024-identifiers.json` is the canonical public inventory. It contains the ISO/IEC 27001 designation, clause identifiers, Annex A identifiers, and a neutral placeholder. It contains no ISO clause or control titles, measures, guidance, or copied prose.

The generator emits `mappings/generated/iso-iec-27001-2022_identifier_catalog.xml`. Each locator control has:

- an OSCAL ID such as `iso27001-2022-clause-4.1` or `iso27001-2022-a-5.30`;
- the corresponding identifier in an OSCAL `label` property; and
- the exact neutral title and statement `Licensed text intentionally omitted.`

Organizations that hold the standard can join these identifiers to their private Statement of Applicability, authored controls, components, implementation statements, evidence, and certification scope. Those private materials do not belong in the public locator.

## Mapping decisions

`mappings/dora-to-iso.decisions.json` is the sole canonical authored decision source and is constrained by its adjacent schema. DORA atomic obligations are always `source`; ISO locator controls are always `target`. Every reviewed decision records the set relationship, matching method, rationale, reviewer, review date, confidence, `residualDoraGap`, and `residualIsoGap`. The generator adds the discovered source and target versions to the OSCAL map. Both gap fields are mandatory and direction-specific: one describes DORA scope left by the ISO set, and the other describes ISO scope left by the DORA set.

`equal-to` requires an additional equality justification and should remain exceptional. A DORA obligation with no corresponding ISO identifier uses one `no-relationship` decision with `targetIdentifiers: ["*"]`; the generated OSCAL map expands that shorthand to the complete identifier target set. This avoids inventing a non-ISO sentinel control and preserves the OSCAL requirement for at least one target. The wildcard is one reviewed relationship between a DORA set and the whole ISO locator set. Its expansion is not 137 independently reviewed pairwise no-relationship decisions.

Forward generation writes `mappings/generated/dora-to-iso-iec-27001.mapping.xml`. It also mechanically derives `mappings/generated/iso-iec-27001-to-dora.mapping.xml`, with the ISO locator as source and DORA catalogs as targets. The inverse relationship is `subset-of` to `superset-of` and `superset-of` to `subset-of`; `equal-to`, `equivalent-to`, `intersects-with`, and `no-relationship` remain unchanged. Reverse provenance links to the canonical decision source and forward artifact, preserves the original review fields, rationale, relationship, versions, and both residual gaps, and marks the collection `derived-non-authoritative`. It is a navigation view, not a separately reviewed mapping.

OSCAL permits only one source resource and one target resource in each `mapping`. The reverse collection therefore contains one `mapping` per DORA target catalog. Within it, each authored row remains one set-valued `map`: several ISO identifiers stay grouped as sources against the original DORA target, and multiple authored rows remain distinct. The generator does not explode a many-to-many decision into stronger pairwise claims.

Generate the locator, coverage report, and any reviewed forward/reverse mapping collections:

```powershell
python tools/generate_iso_mapping.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python tools/generate_iso_mapping.py --check
```

Normal generation is development-safe: it writes the identifier locator and a complete disposition ledger even while mapping review is incomplete. Each DORA obligation or authority duty is marked `reviewed` or `unreviewed`; only reviewed relationships appear in the forward and reverse OSCAL Mapping Collections. The two mapping artifacts appear and disappear in lockstep. If no relationship has yet been reviewed, neither empty nor fabricated Mapping Collection is emitted because OSCAL requires at least one map.

Release finalization is stricter:

```powershell
python tools/generate_iso_mapping.py --release-ready
```

That command fails until every discovered DORA obligation and authority duty has at least one valid reviewed disposition and no unknown source or target exists. `mappings/generated/dora-to-iso-iec-27001.coverage.json` always exposes the count and exact release blockers. A mapping relationship is a semantic cross-reference only: it does not mean that the ISO control is implemented, that its certification scope covers the DORA obligation, or that DORA is satisfied.

Public mappings from OpenKRITIS, Kopexa, Regulation DORA, Atoro, and SCF were evaluated as secondary inputs. Their observations and reuse limits are recorded in [`mappings/secondary-crosswalk-observations.json`](../mappings/secondary-crosswalk-observations.json) and the [crosswalk evaluation](secondary-crosswalk-evaluation.md). None is imported as a reviewed mapping decision. SCF supplies explicit set relations on separate DORA-to-SCF and ISO-to-SCF legs, but those legs cannot be composed into a direct relationship; its ISO artifact omits Annex A, its DORA scope is partial, and its licence restricts derivatives. The other sources lack atomic coverage and reproducible set-relation evidence. None demonstrates complete treatment of ISO/IEC 27001:2022/Amd 1:2024 or supplies the direction-specific residual evidence required here.

The model shapes follow the official [OSCAL layer overview](https://pages.nist.gov/OSCAL/learn/concepts/layer/) and [Control Mapping model](https://pages.nist.gov/OSCAL/learn/concepts/layer/control/mapping/).
