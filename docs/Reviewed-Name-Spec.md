# Reviewed names for herb and formula consultation

The single-model retrieval path and the expert evidence validator must agree on a named entity. V0.3.0 searches literal spellings and the graph rejects a selected quote unless that spelling occurs in the quote. A reviewed synonym must survive both checks without changing the original quote, locator, source filter or provider payload allowances.

## Contract

- Provide a small source-verified name index for Huang Qi and Si Jun Zi Tang. These are name equivalences from the HKBU [specimen D00565](https://sys01.lib.hkbu.edu.hk/cmed/cmsd/detail.php?herb_id=D00565), [medicinal material B00071](https://sys01.lib.hkbu.edu.hk/cmed/mmid/detail.php?pid=B00071&lang=eng) and [formula F00067](https://sys01.lib.hkbu.edu.hk/cmed/cmfid/detail.php?id=F00067&lang=eng). These entries describe public names and do not assert a clinical or institutional review.
- Operators can select a frozen local MingYiRx dictionary manifest. Consume its verified approved metadata, canonical identifier, kind, preparation, form and unit. Retain separate entities and reject ambiguous case/spacing variants. Do not read reviewer or evidence notes into prompts. Use literal matching for unregistered names.
- API inputs remain unchanged. References may include local name-match metadata for rendering. Every reviewed match must occur in the quoted body. Keep the complete passage, three-passage limit, disease/source filters, external allowlists and separate human support review.
- Verify using a synthetic approved ledger, conflicting preparations, wrong kinds, partial words, title-only matches, source/disease restrictions and authenticated single-model/expert API calls with synthetic sources and model transports.

## Activating an institutional name set

Use MingYiRx's existing compiler on a complete reviewed terminology ledger. In the prescription directory, with its src directory on PYTHONPATH, run:

    python -m mingyirx dictionary-compile --review terminology_review.csv --version review-1 --output work/approved-v1

Set DEPARTMENT_KNOWLEDGE_ALIAS_MANIFEST to the absolute path of dictionary_manifest.json in that output, then start the intended workbench. The service reads the co-located approved_metadata.csv and verifies its SHA-256 and approval count. The configured release replaces the two bundled entries. Use a new version directory for each review. The workbench loads the dictionary once per process and selected path. Access to the configured directory is a local operator trust boundary; hashes detect changes relative to the selected manifest. Neither raw prescribing tables nor the compact two-column name CSV are inputs to the knowledge service.

The server requires a body match for a registered subject and reports the matched spelling, dictionary version and complete original quote in its local response. Known longer entities take precedence over nested names. A conservative check excludes common unlabeled preparation/form qualifiers. A lexicon cannot determine the semantic relation between a mention and a study conclusion. Source-based findings retain human review.

Example process configuration in PowerShell from the repository root, after compiling to the example directory above:

    $env:DEPARTMENT_KNOWLEDGE_ALIAS_MANIFEST = (Resolve-Path 'prescription/work/approved-v1/dictionary_manifest.json').Path

Use the usual launcher in that same shell. Run the retrieval check below to verify the dictionary version and source spelling without inference. If testing an actual collaboration response, use all-Kimi 3.1. The name_index_unavailable status indicates a selected dictionary failed validation; fix the configuration and launch a new instance.

## Comparing formula sources

The formula consultation view offers a source lookup independent of inference. The catalog field `formula_sources` contains the packaged workbench register, with a source-check date, exact names and aliases, and separate edition IDs. Each entry records the classical work attributed by the cited publication, the publication's record locator and its listed ingredients. The public formula register and the evidence-bearing local corpus have separate provenance and permissions.

The initial records cover Si Jun Zi Tang and Liu Jun Zi Tang. The [HKBU F00067 record](https://sys01.lib.hkbu.edu.hk/cmed/cmfid/detail.php?id=F00067&lang=chs) identifies one recipe in the composition section and discusses another in its second associated formula. The second source is the Department of Chinese Medicine and Pharmacy's reference list, entries [006](https://dep.mohw.gov.tw/docmap/fp-866-5529-108.html) and [009](https://dep.mohw.gov.tw/docmap/fp-866-5532-108.html). Bibliographic and ingredient facts were checked on 2026-11-17. The register omits doses, copyrighted explanatory text and efficacy judgments.

Choose a formula name, then open its source records. The optional draft button places the chosen publication, locator and formula in the editable question. This leaves the normal model selection, public-topic confirmation and passage screening in effect. The existing literature reader opens the selected study passages. The formula record links to the publisher page for the exact field named on the card. A declared ingredient supports a composition lookup. Establishing that a study used that version requires checking its intervention description.

## Repeating the named-subject retrieval check

From the repository root, use the project Python runtime and point --data-root to the authenticated workbench's local public-literature data root:

    python scripts/evaluate_named_retrieval.py --data-root <local-fulltext-root> --output work/named-baseline.json
    python scripts/evaluate_named_retrieval.py --data-root <local-fulltext-root> --reference work/named-baseline.json --output work/named-check.json

Four built-in cases exercise Chinese and English names for both subjects. Append a case with --case herb "Radix Astragali" or --case formula "Si Jun Zi Tang". Use the same added cases, question and scope for reference comparisons. A changed index, reviewed name set, question matrix or ranked result returns a nonzero comparison status. Each run uses a fresh output path.

Both arms use the current packaged lexical engine. The literal-only arm disables the reviewed vocabulary; the other arm exercises the same selector as the consultation and expert APIs. The receipt records candidate and returned counts, selected IDs, original spellings for reviewed matches, and successful exact locator reads. Original passages, model prompts and inference results are not recorded. Applicability and medical support remain ungraded. The separate literature retrieval suite uses scripts/evaluate_retrieval.py and purpose-specific question fixtures.
