# Conformance and claim boundaries

## What validation establishes

The validation pipeline establishes that:

- canonical and generated OSCAL documents conform to the pinned OSCAL 1.2.3 schemas;
- generators are deterministic and committed output matches canonical inputs;
- legal citations, stable IDs, applicability vocabulary, mappings, and external hashes satisfy project rules;
- all inventoried source units and DORA obligations have an explicit disposition;
- ISO material is limited to identifiers and neutral omission placeholders; and
- the synthetic reference stacks are internally linked and schema-valid.

## What validation does not establish

Validation is not a legal opinion, regulatory acceptance, DORA certification, ISO certification, audit conclusion, or authorization to operate. It does not prove that the source inventory is current after the manifest's observation time, that an organization's applicability facts are true, or that linked evidence is sufficient.

OSCAL does not replace official channels or prescribed formats for incident reporting, the register of information, TLPT coordination, competent-authority communication, oversight submissions, or Union and national supervisory processes. Implementers must transmit the native artifact through the applicable official channel and retain its receipt separately.

## Tool compatibility boundary

NIST OSCAL 1.2.3 schemas, converters, and resolver stylesheets are pinned by immutable digest. NIST's latest released Java OSCAL CLI is also pinned for provenance, but it embeds an older OSCAL model and is not used as the schema authority for this corpus. CI uses the 1.2.3 schemas directly and the 1.2.3 resolver stylesheets with the processor version used by the NIST release build.
