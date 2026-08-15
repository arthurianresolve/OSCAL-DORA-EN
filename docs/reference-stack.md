# Sanitized OSCAL lifecycle reference stacks

The repository includes three fictional, end-to-end OSCAL 1.2.3 reference stacks. They demonstrate how implementation and assessment records can consume DORA profiles while keeping prescribed or operational artifacts in their native format.

| Scenario | Imported profile | Representative obligation | Native examples |
| --- | --- | --- | --- |
| Full-scope financial entity | `dora-financial-entity-full_profile.xml` | `dora-2022-2554-art-005-par-002-pt-a` | Register of information, contract register, incident report, TLPT summary, evidence index, remediation tracker |
| Article 16 entity | `dora-article-16_profile.xml` | `dora-2022-2554-art-016-par-001` | Simplified risk register, incident log, evidence index, remediation tracker |
| Critical provider oversight | `dora-critical-provider_profile.xml` | `dora-2025-295-art-003-par-001` | Designation record, examination plan, findings, evidence index, remediation tracker |

Each scenario contains a Component Definition under `components/src/` and an SSP, Assessment Plan, Assessment Results, and POA&M under `examples/src/<scenario>/`. Stable UUIDs carry the same fictional component, system, implementation statement, observation, and risk through the relevant models. Profile imports are deliberately relative and resolve when the profile generator has populated `profiles/generated/`.

## Native artifact boundary

Files under `native-artifacts/` are small JSON or CSV samples, not prescribed reporting templates. Every sample declares that it is synthetic and contains no real data. It must not be submitted to a competent authority or treated as evidence, a legal interpretation, an authorization, or a compliance result.

OSCAL back matter links each native file by a stable external artifact identifier, media type, relative URI, and SHA-256 digest over the exact committed bytes. The lifecycle records do not embed incident details, contractual material, TLPT deliverables, oversight submissions, or evidence. An operational implementation must retain those artifacts in its approved system and use the applicable official submission channel.

The full-scope component also illustrates ISO/IEC 27001 reuse. It points to `iso27001-2022-a-5.30` in the identifier-only locator and includes no ISO title, control measure, guidance, or other licensed content. The marker means only that an organization may join its own implementation record by identifier; it is not an equality mapping or a DORA compliance claim.

## Deterministic generation and checks

Render the reference stack after changing a native sample or generator input:

```powershell
python tools/generate_examples.py
```

Verify that committed XML matches the deterministic output:

```powershell
python tools/generate_examples.py --check
python -m pytest tests/test_reference_stack.py
```

Generation recomputes every native-artifact digest. Review both the native file and all resulting XML hash changes together. The focused tests also verify lifecycle imports, cross-model UUID references, profile/control selection, byte-exact hashes, complete native-file coverage, explicit sanitization markers, and the identifier-only ISO boundary. Repository-wide validation additionally checks these documents against the pinned OSCAL 1.2.3 schemas.
