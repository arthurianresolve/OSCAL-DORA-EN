# Contributing

Contributions must preserve the legal-source boundary and the deterministic build.

1. Change canonical inputs under `legal/`, `rules/`, or `src/`, not a generated representation in isolation.
2. Run `python tools/build.py` and commit the resulting tracked artifacts.
3. Run `python tools/validate.py` and `python -m pytest`.
4. Explain any new or changed legal disposition, applicability rule, mapping relationship, or residual gap in the pull request.

Do not copy ISO/IEC 27001 titles, control text, guidance, or other licensed content into this repository. ISO references are identifiers only. Do not characterize a schema-valid artifact, an ISO certificate, or an OSCAL assessment result as a legal compliance determination.

Legal-source changes must cite an official ELI or CELEX resource, update the source manifest and checksum, and account for every affected source unit in the coverage ledger. Record the reviewer decision in the ledger.
