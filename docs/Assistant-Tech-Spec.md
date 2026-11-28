# Department assistant

Date: 2026-11-02
Baseline: v0.1.1 / ac18fad7772565337705bcc05679b04fab6bf817

## Outcome

Add a bounded task entry to the existing workbench. Connect local record intake,
missing-information collection, public knowledge selection, saved-case search and
the complete prescription workspace. Reuse the current parser and review flow.
No new dependency, external inference, source repository transplant or live-data
migration is required. Preserve every original prescription page and download.

## Contract

All routes live under `/api/department/assistant` and inherit host authentication,
Origin enforcement and no-store responses. The authenticated account exclusively
owns its drafts and prescription collection. The demo has one synthetic operator.
Inputs reject unknown keys, invalid types, non-finite values and excessive sizes.

- `POST /plan`: `{instruction, task}`. `task` is `auto`, `intake`, `knowledge`,
  `cases` or `prescriptions`. Deterministic keyword routing returns possible tasks;
  multiple matches and unknown requests require explicit selection. This is task
  routing, not medical reasoning. No tool or external request is executed.
- `POST /prepare`: a draft body. Reuse `analysis/recognize` for labeled text/CSV/JSON.
  Return original evidence, candidate records, supplement provenance and missing
  template fields. Unsupported free prose remains unresolved. Never infer values.
- `GET /drafts`, `GET /drafts/{id}`, `POST /drafts/{id}`. Save payload:
  `{expected_revision, draft}`. Draft schema `department-task-v1` contains
  `instruction`, `task`, `data_origin`, `text`, `supplements`, and a bounded `context`
  containing saved-case query/revision and public knowledge category/source ID.
  Older local drafts without context receive empty defaults. Each supplement
  identifies an original record and one of symptoms/tongue/pulse/syndrome/principle/
  prescription, with `value`, `status` (recorded/not_asked/unavailable) and `origin`
  (patient/clinician/history/operator/unknown). Explicit saving appends a SQLite
  revision. Stale updates return 409; identical retries return the committed result.
  Lists contain only latest summaries. No draft deletion or automatic clinical save.
- `GET /library`: categorized public inventory. Explicit metadata controls type;
  existing literature and synthetic fixtures retain their actual identities. Empty
  classics and formula categories remain empty. Private cases use a separate route.
- `POST /cases`: `{query}`. Search only the authenticated user's explicitly committed
  prescription records. Return bounded lexical matches, source hashes, fields and
  current collection revision. No nonce, global corpus or patient-identity union.

Drafts are separate from clinical jobs and from committed prescription collections.
Supplement provenance does not imply physician review. A fresh explicit user review
is required before handing candidates to the existing quick-analysis screen; that
screen keeps its original review/preview rules. Clinical archival and prescription
commit remain in their original interfaces. Public knowledge receives no patient
text, task text or draft automatically. Knowledge-source selection transfers only
the chosen public source identifier.

## Interface

Add `#assistant` and a persistent navigation entry. Show task instruction/selection,
plan, intake text, missing-field cards, provenance controls, draft save/resume,
categorized source cards and saved-case search. Keep unsaved state in memory across
navigation, warn on closing with edits, and clear all sensitive in-memory state on
logout. Bind asynchronous results to session and input revisions. Preserve original
iframe identity, nested navigation and downloads.

## Implementation and acceptance

1. Add one backend module for bounded task operations and account-scoped draft store.
2. Add one frontend module and focused host navigation/style wiring.
3. Add source selection and reviewed-candidate handoff to the existing domain UI.
4. Verify unknown/multi-intent requests, missing/unavailable observations, stale and
   duplicate writes, account isolation, raw-source provenance, logout/request races,
   empty knowledge categories and saved-case search. Use synthetic inputs only.
5. Run portable suites and integration smoke. Verify desktop/tablet/mobile rendering,
   keyboard navigation, reload/resume and unchanged prescription iframe/downloads.

The deliverable is an isolated local synthetic preview and reproducible source.
Candidate graph retrieval, general semantic search, new databases and patient-facing
consultation remain experimental options requiring separate evidence of value.
No model-quality, clinical-accuracy or medical-release claim follows from software
tests. No new Git publication or private-service replacement is part of this change.

## Source-informed extension

The user subsequently supplied the upstream archive and authorized implementation
after source review. See `Source-Informed-Assistant-Plan.md` for the additive history
routes, guided supplementation and cancellable read-only operation states. The draft
schema, original module boundaries and explicit save/review contract remain unchanged.

## Browse public sources

Filter the authenticated inventory by category and search text before paging it in
catalog order. Use the knowledge workbench's 30-record pages, range indicator
and previous/next boundary behavior. Keep the assistant's query and page in
session memory when returning from an article or Q&A. A query or category change
starts at page one. An empty or single-page result hides the navigation. Turning a
page must not edit the draft, select a source or request more data. Preserve each
card's registered original-text locator and its eligibility for an explicit handoff.
Verify a later-page handoff, the actual local original, and the final partial page
from the desktop and narrow assistant entry points.

Match an HTTP(S) DOI resolver or PubMed article link against its registered DOI
or PMID, using the knowledge catalog matcher before paging. Apply the chosen
category even for an exact identifier. Plain title text and bare identifiers
retain partial matching. Searching a URL is local and must leave source selection
and saved draft state intact.

For each result card, display the valid PMID and DOI registered for that record
as selectable text. Apply the same identifier checks and DOI resolver
normalization as the RIS export. Omit an absent or invalid identifier. Use the
inventory's title, reading locator and Q&A eligibility independently of these
identifiers. Check same-title records, missing identifiers and narrow viewports.

For a source outside Q&A retrieval, describe the catalogued reading coverage.
A full-text record with a registered local reader should identify that the full
text is readable. An abstract-only record should identify its abstract-level
coverage. A missing or unsupported reader locator must not produce a reader
link. Reading coverage and a visible identifier do not authorize Q&A selection.

Place previous and next controls before and after a multi-page assistant result
list. Both navigation landmarks use the same page number and boundary states.
When the user turns a page from the footer, move focus and scroll directly to
the first result heading on the destination page. The next Tab then reaches
the result's available action. Filtering from the search field keeps its focus.

## Clinician-facing assistant home

The knowledge shortcut is “科室知识问答”. Its first control accepts a general
medical question without selecting a publication. POST /api/department/knowledge/ask
accepts {question, public_question}. Search the connected local inventory and
return a source-bound answer first. A completed lookup without a supported
answer can invoke the configured Kimi 3.1 transport once for the current public
question alone. Index failures and source integrity failures remain errors.
Do not transfer patient material, attachments, drafts, local passages or chat
history. Return {status, origin, answer, sources, model, reason}; origin is
knowledge_base, kimi or null. Local source rows expose title, quote and an
optional local reader_url. A model-only answer carries no local sources.
Verify a local hit, miss, blocked private input, provider failure, and busy
or failed retrieval. Keep the existing source browser reachable below the form.

Lead with a visible task composer titled “开始今日会诊”. It accepts typed tasks,
file selection through a single plus button, file or image drops, and a local
directory path entered in the composer and submitted with Enter or Send.
A standalone absolute path (including a quoted Windows path) lists the folder
instead of starting task planning. Other instructions follow normal routing.
The dedicated desktop launcher enables this feature for loopback, same-origin,
authenticated requests only. POST /api/outpatient-records/local-directory
accepts {path} and returns {listing_id, files: [{name, relative_path, size}],
truncated}. POST /api/outpatient-records/recognize-local accepts {listing_id,
relative_path} and returns the same preview as multipart recognition. Bind the
short-lived listing to the browser session and accept only its listed entries.
Preserve the original bytes, recheck file identity, skip links and private or
system locations, and bound enumeration. Keep paths out of task planning,
model inputs and persistent drafts. Reuse outpatient TXT, PNG and JPEG recognition and its 10 MB
per-file limit. A single directly added file opens its local review. Folder
contents and multiple files appear in a selectable list, with relative paths
to distinguish duplicate basenames. Read only the selected record into review,
preserve a pending patient review, and require explicit confirmation to file it.
Verify the three entry paths, filtering, repeated filenames, and touch layouts.
Enter or the send button routes the typed
instruction. Shift+Enter inserts a line break, and confirming an IME candidate
keeps the text in the composer. Below it, offer one direct action for intake,
literature, saved cases and prescription comparison. Keep the composer visible
when a task opens. Keep saved work easy to resume, with version history
and cross-workspace shortcuts secondary to the current task. Show cancellation
only while a request is pending. Use labeled, keyboard-operable direct choices
for the short fixed option lists. Preserve explicit saving, source attribution,
human review and the account boundary. Verify on desktop and mobile, including
changing task, editing observations and resuming saved work.

## Sjögren questions and Kimi fallback

The assistant must answer routine Sjögren criteria and care questions locally,
including the common Chinese wording for diagnostic criteria. Explain clinical
assessment and the scope of the 2016 adult primary disease classification rule.
Show its five thresholds, weights and eligibility conditions. Store concise
Chinese summaries with a specific table or recommendation and a link to its
primary source. Keep the existing full-text evidence and avoid matching an
unanswered question based solely on a disease name. Reuse the existing ask
response and approved public-question fallback. Report credential rejection,
model access and service failures using the evidence available from the provider.
Verify the reported wording, clinically distinct topics, unrelated and private
questions, source navigation and an authenticated, public-only provider probe.
For local credential recovery, the masked launcher checks the official model
list first. An explicit handover reuses the same run and loopback ports only
after verifying their owners. A unique empty marker asks the old launcher to
release its own services. A stale marker or rejected credential leaves an
available workbench running.

## Answer a question on its first submission

From the home composer or the department Q&A, accept the original wording,
including short medical topics and colloquial questions. A single send should
display a locally supported answer or, on a genuine miss, call Kimi once for
eligible public questions. Keep the public-question scope visible before
sending. Route explicit record and workspace actions locally. Preserve privacy,
the original text, source attribution and stale-request cancellation. Verify
both entry points, a conversational local hit, a real public miss, a private
example and a task switch while a request is pending.

## Sjögren treatment overview

Answer a general Sjögren treatment question from published departmental
knowledge, with specific guideline sections and primary-source links. Distinguish
care for dryness and symptoms from treatment of active systemic disease.
Keep specific questions with their own evidence or the existing fallback.
Verify the original Chinese wording at the live ask endpoint, including a
local-only call, and verify the reference in the browser. Refresh the curated
question index when the bundled content changes so future content updates
can take effect without restarting the clinical service.

## Local evidence for eye and mouth care

Match common Chinese wording for Sjögren dry eyes and dry mouth to the
corresponding symptom summary. Keep extra clinical qualifiers intact. Link
each cited topic to the relevant guideline recommendation where the indexed
DOI, eligible passage and source integrity have been verified. Distinguish
separate sections of the same guideline before the reader opens them. Check
the outpatient workbench with local-only questions, the original reader page,
and desktop and phone layouts.

## Combined oral and ocular dryness care

When a question names Sjögren disease and requests routine care for both
dry mouth and dry eyes, return a concise answer covering oral symptom relief,
caries prevention and ocular lubrication. Recognize both symptom orders and
the Chinese shorthand for oral and ocular dryness. Retain the specific source
sections and local readers used by the two individual topics. Additional
symptoms, diagnostic questions and requests for individual drug decisions
must retain their original scope. Verify both workbench entry points with
external fallback disabled and open all three references from the answer.
