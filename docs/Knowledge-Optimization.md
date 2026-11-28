# Department evidence and retrieval update

## Contract and acceptance

The authenticated knowledge catalog adds an engine fingerprint, mode and catalog counts alongside its existing index digest. The default packaged code can read an independently configured full-text data directory. An existing explicit knowledge code root remains supported. Neither diagnostics nor UI expose filesystem paths.

The full-text engine fingerprint must change when the Table 3 reader module
changes even if the literature index is identical. Include the reader from
the selected code root at engine initialization. Older external engines
without this module retain their previous five-file fingerprint. Keep the
synthetic demo fingerprint and catalog response format stable. Verify the two
values through the existing connection details in the workbench.

Preserve ordered lexical results and scoped document frequencies when caching token counts. Validate the full-text adapter with an isolated process against the configured literature indexes. Exercise locator identity and retrieval without external inference.

For expert review, bind every individual judgment and its text to the downloaded collaboration result. Include synthesis, model-only claims, source claims, insufficient roles and failure counts. Human review labels and synthetic regression labels have distinct provenance. Export explicit judgments locally and enable offline comparison of matched questions across model modes. Never infer clinical approval from a rating.

For all-Kimi evidence, require confirmed public-source provenance bound to the approved index and original passage contents in addition to consent, source identity, integrity checks and existing budgets. Preserve public literature analysis using the prior approved corpus. Check mutated or unlisted material with mocked transport.

Run targeted module, UI state, browser and synthetic integration checks. Keep generated benchmarks and operational receipts in ignored work directories. Clinical adjudication, OCR model selection and neural reranking require measured results from suitable independent cases.

Future tests with real model inference use Kimi 3.1 exclusively, including all four expert roles. The collaboration test requires the workbench's public-topic and selected-public-evidence consent. Authentication failures end the live test. Compare other modes using frozen results or mocked transports. Run offline retrieval evaluations, OCR comparisons and browser regression independently.

## Running with local literature

Use the package engine with a separately maintained full-text corpus. In the commands below replace DATA_ROOT with the operator's local knowledge project. The default demo continues to use its own synthetic fixture.

~~~text
python scripts/start.py --knowledge-mode fulltext --knowledge-data-root DATA_ROOT --run-name optimized
~~~

The connection details under Knowledge show a digest of the selected engine files at initialization, the mode, source count, eligible count and index digest prefix. Full digests are available in the authenticated catalog. Use the old --knowledge-root option only when the external project's engine code should run.

To register a literature snapshot already approved for bounded Kimi excerpts, verify the full catalog index digest and run the command below. The local manifest contains bindings to eligible passages in public carriers. Place it in an existing ignored directory. A new or changed snapshot requires an explicitly registered manifest. Select a different manifest with DEPARTMENT_PUBLIC_PASSAGES. Existing per-run confirmation and origin checks also apply.

~~~text
python scripts/approve_public_index.py --knowledge-data-root DATA_ROOT --approved-index-sha256 APPROVED_DIGEST --output work/kimi-public-passages.json
~~~

The Windows masked-input launcher supports -KnowledgeDataRoot for the packaged engine and -KnowledgeRoot for a legacy engine. Select DEPARTMENT_KIMI_MODEL=kimi-k3.1-pro in the launch environment for all-Kimi runs.

## Evaluating search and expert output

Run the 48 authored literature questions locally. The output includes passage IDs, scores, first-pass and warm-pass timings. The expert consultation path separately enforces its subject filter and three-passage budget. See [name matching](Reviewed-Name-Spec.md).

~~~text
python scripts/evaluate_retrieval.py --data-root DATA_ROOT --output work/retrieval-run.json
~~~

For an adjudicated evaluation, pass --qrels FILE. The JSON object contains index_sha256, questions_sha256, and grades_by_question keyed by question ID. A null grade map means unjudged, an empty object means the reviewer confirmed no answer and a nonempty map assigns original chunk IDs grades from zero through three. Include relevant IDs outside the retrieved candidates. Freeze document-grouped development and holdout question files separately and bind labels to each file's digest. Scores use only judged questions. The data directory includes development questions only.

Knowledge Q&A offers per-item judgments for source claims, general model claims, the synthesis overview and insufficient roles. Enter a reviewer code and download the collaboration record. To share a fresh rating sheet with another reviewer, use the first command below. The reviewer sets a distinct code, rates items using the same five verdicts as the existing benchmark, and can mark a withheld answer appropriate_abstention or missed_evidence. The comparison command uses the scope digest to require the same question, subject, disease, selected source and snapshot. Results with incompatible role content are rejected. Counts for independent agreement, dissent and pending review are reported per mode and run. Reviewer codes identify local assessment sheets and are not authenticated signatures.

~~~text
python scripts/compare_expert_reviews.py work/review-A.json --blank-review work/review-B.json
python scripts/compare_expert_reviews.py work/review-A.json work/review-B.json
~~~

For extraction and prescription scope validation see [scan review and OCR](Scan-Review-and-OCR-Benchmark.md) and the original prescription workspace's adjacent-visit and quick-comparison views.

## Combined diagnosis and management questions

A general public question asking about both diagnosis and treatment of
Sjögren disease should receive both answers from the department library in
one submission. Distinguish clinical assessment from research classification.
Link the diagnostic and management summaries to their respective original
guideline sections. Preserve whole-question matching so an extra condition,
a third question, a personal case or another disease cannot silently be
dropped. Keep the existing model fallback and privacy checks for uncovered
questions. Verify word order, ordinary punctuation, the two single-topic
controls and qualified questions. Exercise both the assistant and knowledge
page without a paid model call, including on the running workbench if its
read-only local data reload supports the update.

## Further investigation after a negative anti-SSA result

For a public Sjögren question that explicitly pairs a negative anti-SSA/Ro
result with further investigation, answer both parts in one local response.
Name the relevant objective eye and saliva tests, the conditional role
of minor labial salivary gland biopsy and the distinction between clinical
evaluation and research classification. Link the classification table and
the biopsy recommendation separately. Keep antibody polarity, population
and any additional clinical question in scope during routing. Verify both
workbench entry points with external inference disabled.

## Repeatable public-question routing check

Exercise the authenticated knowledge question endpoint on a selected loopback
port with external fallback disabled on every request. Use a checked-in set
of public prompts for combined sicca care, combined diagnosis and treatment,
and further investigation after negative anti-SSA. Positive cases specify
answer anchors and expected publication/section pairs independently of the
live knowledge catalog. Check the exact set of citations irrespective of
their order, including different sections from one publication. Unmatched
controls must return the normal permission-gated miss with no answer,
source, model or origin. Distinguish HTTP or schema failures from misses.
Write a machine-readable receipt with case IDs and failure reasons; return
a nonzero exit status for any failed or incomplete run. Verify both the
current service and representative incorrect responses without contacting
model providers or using clinical records or credentials.

Use the project's Python environment and a running loopback workbench with
the department library. The port below is an example.

```sh
python scripts/check_knowledge_routing.py --port 19016 --output work/knowledge-routing-run.json
```

The default suite is `knowledge/data/department_qa_routing_cases.json`.
The release checker pins the reviewed public file. When the suite changes,
check each new question and reference for public distribution, then update
the LF-normalized UTF-8 SHA-256 in `scripts/release_check.py`.
Use a new output path for each run. Exit code 0 means every case passed,
1 records a failed check, and 2 indicates a command or output-file error.
The receipt records the suite hash, case IDs, HTTP status when available,
and discrepancies. Numbered discrepancies refer to the one-based position
of an anchor or reference in its expectation. The checker needs a workbench
that can establish a local session on the landing page. A service or session
failure produces a failed receipt.

These authored cases track answer routing, selected wording and citations.
When a reviewed section or supported topic changes, update the corresponding
expectation against the reviewed sources. Keep both the new phrasing and a
nearby question with a clinically meaningful change in scope.

## Comparing objective eye tests in Sjögren disease

The two public questions about Schirmer testing and ocular staining that
missed the library should receive a local, source-backed comparison. Reuse
the existing eye-test topic. Explain what the paper strip measures and what
the corneal and conjunctival stains show. Identify the methods source and
the separate classification table. Preserve the scoring for each item and
the distinction between classification and clinical diagnosis.

Verify Chinese and English test names, reversed test order, and a nearby
question with a different test or an additional clinical request. Check both
workbench entry points and the reusable routing suite with model access
disabled. Keep the existing single-test and scoring questions working.

## Public source links for eye-test citations

From either knowledge-answer view, the public original link for the SICCA
eye examination should open its verified methods section. The link for the
ACR/EULAR ocular items should open the final Table 3. Verify the targets
against the public article rendition or its own navigation before adding
them. Scope each target to the specific publication and cited section.
Preserve the canonical publication URL in the API, the local full-text
reader when available, and the existing public link for other sections.
Exercise desktop and phone navigation and verify the original-link fallback
with a different section from the same publication.

## Local Table 3 reader for the ocular items

The eye-test answer should offer the local ACR/EULAR reader when the
connected library contains the reviewed paper and the cited Table 3
passage. Verify that the rendered section shows both eye items, their
thresholds and weights, and the ocular scoring footnote. A catalog
registration by itself is insufficient. Keep the public Table 3 action
when no matching local passage is available. Exercise both answer views
with model access disabled. Check a different publication, a missing
passage and the existing carrier-integrity handling as controls.

For a model-free check on the connected full-text workbench, read the
catalog, submit the public classification question to the knowledge ask
endpoint with `public_question: false`, and open the returned section URL
in the same session. The extract endpoint can invoke its configured model.

## Navigation within the local Table 3 reader

From any of the three verified sections, offer direct links to the other
two and mark the current section. Use the complete bundle's ordered chunk
IDs and relative URLs so each request stays in the original authenticated
workbench or standalone knowledge reader. Preserve each section's original
text, locator and public Table 3 link. Omit section navigation for incomplete
or invalid navigation data. Verify a round trip through all three sections
on desktop and phone, and check that existing source-integrity checks still
apply when a reader link is followed.
