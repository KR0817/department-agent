# Department Agent

A local workbench for clinical document review, evidence provenance and longitudinal prescription analysis. The interface is in simplified Chinese. This repository brings the clinical workbench, the knowledge module and MingYiRx into one session-protected application.

**The default installation is a synthetic software demonstration.** It uses fictional records, a synthetic FHIR service and a deterministic knowledge example. It does not run real clinical OCR/model extraction or connect to a production Medplum server by default. Software checks do not establish clinical accuracy.

![Synthetic prescription workspace](docs/images/synthetic-workbench.png)

## Start locally

Requirements: Git, Python 3.11 or newer, Node.js 24 or newer, and [uv](https://docs.astral.sh/uv/). Node builds the React assets; production runs only the Python services. The default demonstration requires no GPU, Docker, model download or external API key. Dependency installation requires access to the package indexes.

```sh
git clone https://github.com/KR0817/department-agent.git
cd department-agent
uv sync --frozen
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
uv run --frozen python scripts/start.py
```

Open **http://127.0.0.1:18894/#overview**. Keep the terminal open; Ctrl+C stops only the two services started by that launcher. Windows users may run `./Start-Department-Agent.ps1` after installing dependencies and building the frontend as above.

The first start builds all 14 prescription assets from invented inputs. Generated pages, SQLite stores, collections and logs stay in ignored `work/` directories. The default run name is `default`: restarting it resumes its local synthetic state. An OS lock prevents two launchers from using that run concurrently. Use `--run-name example2` for a separate run, or `--port 18896 --fhir-port 18897` when the default ports are occupied. Both services bind only to `127.0.0.1`.

Use a Git clone. The prescription module deliberately checks that writable output is Git-ignored; the launcher does not bypass this safeguard for a downloaded ZIP.

## Included workflows

| Module | Public demonstration | Preserved implementation |
|---|---|---|
| Clinical workbench | Register a fictional patient, upload marked synthetic CSV, review source lines, confirm and archive, reopen a longitudinal record | Field-level provenance, review/edit/reject/defer decisions, corrections, versioned archival/recovery, patient overview, follow-up queues, account/recovery code |
| Knowledge | Read an explicitly synthetic source and ask its example question; unrelated questions are refused | Source-bound extractive answers, source/section locators, provenance checks, translation labels and the optional frozen-corpus/model path |
| Prescriptions | Aggregate, exact prescription and inheritance views; recognize, review, save and resume invented collections; synthetic report/download pages | Complete MingYiRx source, analysis and rendering modules, input validation, per-collection revision handling and separate source labels |
| Department assistant | Choose a task, identify missing intake information, save/resume a local draft, select a public source and search explicitly saved cases | Account-scoped append-only drafts, stale-write protection, supplement provenance and links to the original workspaces |
| React consultation | Enter source records, answer one missing-field question at a time, explicitly review and hand off to visit analysis | Real LangGraph conditional execution, shared versioned drafts/history, source attribution and session-safe cancellation |

From the department assistant, open Outpatient Record Entry to read one TXT
or a PNG/JPEG image locally. Review the nine visit fields against the
extracted text, confirm the patient ID and save once. The same record then
appears in the registered patient's chart, with the source file available
for comparison. Selecting a file starts recognition immediately. Use invented
records in the demo. See the [record intake contract](docs/Outpatient-Record-Intake.md).

In the consultation composer, the plus button opens the file picker. On a
personal workstation, start the loopback workbench with `--local-directory-intake`
to also accept a folder path directly in the composer. Paste the absolute path,
press Enter and select the record to review. The same send button works on touch
screens. Directory listings and local paths stay out of saved task instructions.

In the processing queue, choose a task state to find all matching clinical
tasks, including older uploads. Enter a full or partial filename, or paste a
complete hyphenated task UUID and press Enter to find that upload. Copying
the full task ID line from the open review also works in automatic mode. To find
a filename containing the UUID itself, choose the filename option. Choose the
task ID option for older identifiers in other formats. Each search stays
within the selected state. Clear it to return to that state's queue. Use
Previous and Next to browse up to 100 matches per page.
Compare upload times to distinguish same-name files. Select Show task IDs to
see each full identifier, including for tasks uploaded at the same time. The
opened review displays its upload time and identifier above the source actions.
Changing the search, state or page keeps the open review and its
unsaved edits in place. Within a clinical review task, use the field navigator to locate undecided fields,
deferred decisions or unsaved edits across visit dates. You can keep typing
while a field decision saves. The saved decision appears alongside your latest
draft until you save again. An archived field's correction is read-only while
its request is pending. If another reviewer starts archiving, refresh the task
to compare your local draft with the saved field. Discard each local draft
you have reviewed, then confirm to resume the remaining archive work. If
another reviewer has replaced the archived field, start a fresh correction
from the latest value after reviewing your old draft.

Archiving checks every visit in the reviewed upload before writing its
measurements. If a matched clinical encounter has a different patient,
event or date, or is still open, the workbench pauses the review. Compare
the original source with the clinical encounter. After the record is
corrected, confirm and continue the saved plan. The progress count shows
how many fields have already been written.

In a patient's longitudinal record, a care draft keeps the version in which
editing began. When the record changes, compare the draft with the latest
values. Continue editing to retain independent changes, choose a value for
each field changed differently by both reviewers, or discard the local draft.
Save the resulting record explicitly to append the next version.

In the follow-up Outbox, saving one card keeps the other cards' unsaved
dates, statuses, messages and amendment reasons. You can leave the queue
and return within the same signed-in session. If a card's version changes,
compare its saved arrangement with your local draft before continuing.
A completed visit retains its read-only queue entry. You can inspect and
discard any remaining local proposal. Queue edits do not deliver messages.
If several uploads contributed to one follow-up, choose the original by
filename and task identifier in the Outbox or the patient record. Opening
it takes you to that upload's review and original download.
Both views show the originating visit date alongside the planned follow-up
date. Rescheduling a follow-up preserves the date of its originating visit.
Saving a pending-send arrangement checks the linked Task, its patient and
the date of its originating encounter. Visits for the same patient on the
same day can share one follow-up plan and retain each upload as a source.
When a Task belongs to a different patient or visit, the workbench pauses
archiving and the queue keeps the saved arrangement and any unsaved edits.
After correcting the clinical record, refresh and confirm the action.
A locally cancelled arrangement can return to pending-send while its
verified clinical Task remains active.

For a historical card with a confirmed wrong link, open “核对待办关联”.
The read-only preview shows the patient and index day, the old and proposed
Task IDs, the target status and its clinical window. Enter the reason and
choose “确认更正关联” to replace the local link. Your message, planned date,
saved status and source uploads remain on the card. A conflicting version
requires a fresh preview. Each correction records both IDs, the signed-in
reviewer, the time and the reason in the local audit.

A completed clinical Task counts as a follow-up when its reviewed-visit output
resolves to a finished encounter for the same patient, after the originating
visit and inside the plan window. The workbench flags missing or conflicting
evidence for review. Earlier completion entries keep their original audit
history and show the result of the current evidence check.
Archiving the visit appends its encounter reference to the Task's outputs.
Existing scheduling identifiers and other outputs keep their values and
order. A retry reuses the matching reviewed-visit reference.

In Knowledge, paste a DOI
resolver or PubMed article link to find its catalog entry within the selected
disease. Title and bare identifier searches accept partial text. Browse all
matches in pages of 30. Moving between pages keeps the selected source. Choose
a searchable publication to limit Q&A to that source. A read-only entry can
open its registered original and export its RIS citation when available, while
preserving the current question and selection. Selected sources and the
sources attached to an answer also support RIS export. In the department assistant, browse the public source
library by category or search term, or paste a DOI resolver or PubMed article link
to match its identifier within the selected category. Result cards show the
available PMID and DOI for each publication. From any results page you can
open a registered original or select an eligible publication for Q&A. A result
outside Q&A retrieval shows whether its local full text can still be read or
only abstract information is registered. After the last result, use Previous or
Next to continue at the first title on the destination page.
Returning to the assistant in the same session restores your search and page.
In Prescriptions, open the
inheritance workspace and expand the visit completeness table under source review. Each row shows its own
eligible visits and the number with recorded information. The synthetic example
links a missing value to its visit. See the [review tools specification](docs/Workbench-Review-Tools-Tech-Spec.md).

Open `/#consultation` for the React/TypeScript workspace. Its frontend source lives
in `frontend/` and communicates with the FastAPI backend through authenticated JSON
APIs. `npm --prefix frontend run watch` rebuilds local assets during development;
refresh the host page after changes. No CDN or separate production Node service is
required. The existing assistant and three business modules retain their original
frontend and remain available through the navigation.

The compiled LangGraph workflow parses source records, identifies missing fields,
selects a follow-up question and prepares explicit human review. Questions and
parsing are deterministic; no diagnostic LLM or automated prescribing is enabled.
External tracing is explicitly disabled. Each turn reconstructs graph state from
the current draft. Explicit saves use the existing account-scoped SQLite version
store, rather than a second graph checkpoint database. See the
[API and implementation contract](docs/React-LangGraph-Tech-Spec.md).

The local assistant is available at `/#assistant`. Task routing is bounded keyword
classification, and saved-case retrieval is lexical matching within the signed-in
account's committed prescription collection. Supplements remain unapproved draft
observations until explicitly reviewed. Clinical archival and prescription saves
continue through their existing workflows. Drafts preserve source text, supplemental
observations, selected public-source ID and the last queried collection revision.
The categories for classics and formula materials remain empty until corresponding
authorized sources are connected; the public demo includes only its labeled fixture.
In Department Knowledge Q&A, ask a general question directly. The workbench
checks the local knowledge base first and shows the source for a matched answer.
On a full-text workstation, a public question without a supported local answer
can use Kimi 3.1. Its answer is labeled separately. On Windows, open API key
settings on the assistant home or knowledge page to bind a key once for this machine
and Windows user. Unbound deployments can supply `MOONSHOT_API_KEY`. The optional
`DEPARTMENT_KIMI_MODEL` setting defaults to `kimi-k3.1-pro` for this workflow.
No patient file, draft, local passage or conversation
history is included in this fallback.
Guided supplementation shows one unresolved field at a time and distinguishes
recorded observations from unavailable information. Saved drafts have paginated
revision history: preview and explicitly load an older version, then append a new
save. Request status and cancellation retain edits and discard late results.
See [the assistant contract](docs/Assistant-Tech-Spec.md) and the current
[verification record](docs/Source-Informed-Assistant-Verification.md) for limits and executed checks.
The [source-informed improvement plan](docs/Source-Informed-Assistant-Plan.md)
records the supplied reference archive, observed implementations and reuse decisions.

The clinical schema currently defines 19 field types. Declaration of a field does not imply that a document contains it or that a model extracts it accurately. Clinical and prescription identity scopes remain separate. Follow-up messages are queued locally, not sent to patients. The risk and cohort examples are explicitly synthetic.

The default clinical workflow accepts `SJD-SYNTHETIC` CSV examples through deterministic parsing. If two records for the same visit, event and field disagree on the value or unit, the task shows the field and both original file line numbers. Select either line number to open that record in the source panel. From the focused record, press Tab and then Enter to return to the same button. Upload the corrected file for review. The clinical source also contains OCR, local-model and FHIR integration paths; those paths require separate configuration and validation. No diagnosis or prescription is automatically approved by the model.

The prescription report and its report CSVs contain clearly labeled fictional display values and fictional document identifiers. The aggregate, clinical shell, exact-prescription and inheritance views reuse the existing renderers. The synthetic report is a functional demonstration, not a reproduction of private study results or a medical evidence review.

## Verify

```sh
uv run --frozen python scripts/start.py --prepare-only
uv run --frozen python scripts/check.py
uv run --frozen python scripts/smoke_test.py
uv run --frozen python scripts/release_check.py
node --test tests/assistant_state.test.cjs tests/knowledge_state.test.cjs tests/clinical_review_navigation.test.cjs tests/outpatient_intake.test.cjs
npm --prefix frontend test
```

`check.py` runs the portable unit suites. `smoke_test.py` starts separate loopback services, checks the integrated synthetic workflows and stops only its owned processes. It never invokes a model. `release_check.py` inspects the Git index for prohibited files and known unsafe patterns without printing matched values. The scanner is one publication control; it cannot certify that arbitrary contributed data is anonymous.

For a live inference check, run `uv run --frozen python scripts/check_kimi.py --port PORT` against an authorized full-text workbench configured for Kimi 3.1. This separate command submits one fixed public formula question with consent to use selected public excerpts. It checks the four expert role receipts and the provider-reported model. One run can make up to four Kimi API calls. Authentication failures end the check.

The assistant state tests use no npm dependencies. Knowledge UI state tests use
the locked frontend jsdom dependency; install frontend dependencies first with
Node.js 24 or newer and `npm --prefix frontend ci --ignore-scripts`.
Release 0.4.0 adds outpatient record filing, local-first department questions and workbench API key binding.
See [the release notes](docs/Release-v0.4.0.md), [project overview](docs/Project-Overview.md)
and [changelog](CHANGELOG.md).

For the optional browser regression, start an isolated synthetic run on ports 18930/18931 and run `node scripts/ui_check.cjs` with Playwright available to Node and Microsoft Edge installed. `PLAYWRIGHT_MODULE` may point to an existing Playwright installation. `UI_CHECK_BASE`, `UI_CHECK_OUTPUT` and `UI_CHECK_CHANNEL` override the loopback URL, ignored evidence directory and browser channel. The check creates explicitly synthetic records and captures desktop, tablet and mobile screens. Use a dedicated run; never point it at a business deployment.

The workbench UI uses a responsive navigation rail, source comparison and the complete original prescription workspace. See [the UI implementation contract](docs/UI-Optimization-Tech-Spec.md) for preserved behavior and acceptance criteria.

For the React consultation browser regression, start a dedicated synthetic run at
ports 18950/18951, then run `node scripts/ui_consultation_check.cjs`. Playwright is
locked in frontend development dependencies. The default browser is installed
Microsoft Edge; `UI_CHECK_CHANNEL`, `UI_CHECK_BASE` and `UI_CHECK_OUTPUT` can override
the browser, loopback URL and ignored output path. This check saves invented drafts
and verifies desktop/tablet/mobile recovery, explicit review and handoff.

## Optional local literature mode

The original literature collection, PDFs, full-text XML, translations and frozen indexes are **not distributed**. The repository's software license does not grant rights to them. Supply a local, validated corpus you are entitled to use, preserving the source module's required provenance and index layout:

```sh
uv run --frozen python scripts/start.py --knowledge-mode fulltext --knowledge-root /path/to/validated/knowledge-project
```

To run the engine in this checkout against a separate validated corpus, use
`--knowledge-mode fulltext --knowledge-data-root /path/to/validated/knowledge-project`.
The Windows API launcher accepts the same corpus path via `-KnowledgeDataRoot`.
The knowledge page shows the active engine, index digest and source counts.

See [knowledge/README.md](knowledge/README.md) for the existing index contract and transport requirements. This mode is optional and is not exercised by the offline demo checks. The existing real-model transport targets a local Docker setup; operating-system, model, GPU and image configuration must be verified separately. Model weights and Docker image archives are not in this repository.

Do not put patient records into the public-literature workflow. Clinical imports and real deployments need their own institution-approved controls and validation; the synthetic launcher is not a hospital deployment recipe.

### Herb and formula consultation

The same knowledge page offers structured herb/formula consultation through the
existing local model or official DeepSeek/Kimi APIs. Original literature Q&A and
source readers remain available. Model summaries and related local passages have
separate labels; API providers receive only the current public question and name.
See [model configuration](docs/Model-Configuration.md) for server-only keys,
hidden-input Windows startup, API fields, provider limits and verification scope.

The [expert collaboration workflow](docs/Expert-Collaboration.md) adds TCM,
literature evidence, pharmacy review and synthesis roles with actual LangGraph
execution, live progress, source-bound claims, visible partial failures and manual
report download. Local-only remains the default. Optional local + Kimi mode runs
the Kimi reference role alongside local evidence, followed by local review and
synthesis. Only the acknowledged public question is sent externally; role
agreement is not medical validation. Single-model API modes remain available.
All Kimi 3.1 mode uses four API roles with separate consent for selected public
literature excerpts and derived reports; patient records and whole-library data
are excluded. Local source retrieval and human review remain in place.

See [knowledge retrieval and expert review](docs/Knowledge-Optimization.md) for
the offline evaluation commands and public passage scope, [reviewed herb and
formula names](docs/Reviewed-Name-Spec.md) for alias matching, and [scan review
and OCR evaluation](docs/Scan-Review-and-OCR-Benchmark.md) for page highlighting
and the synthetic benchmark.

The [workbench reliability update](docs/Workbench-Reliability-Tech-Spec.md) adds
source-specific formula records, account-scoped expert history, evidence backfill,
statement-level critical-report review and a comparison of two cohorts in the
original prescription workspace. Open a saved collaboration to see each
role's outcome, recorded start offset and elapsed time when available.
A timed-out request can retain an unconfirmed delivery. Opening the record
reads the saved response without triggering another model call.

## Repository layout

```text
clinical/       FastAPI host, review workflows, adapters, optimized UI, synthetic fixtures
frontend/       React/TypeScript guided intake, Vite build and frontend tests
knowledge/      Knowledge engine source and explicit synthetic demonstration
prescription/   MingYiRx source, tests and approved synthetic inputs
scripts/        Portable preparation, launch, testing and release checks
docs/           Architecture, usage, verification and release documents
licenses/       Preserved upstream notices
work/           Ignored local run data and test artifacts
outputs/        Ignored local delivery documents and directory inventories
```

This is a fresh source-only distribution. It includes no private project history, real clinical exports, private derived reports, account stores, credentials, deployment snapshots or personal filesystem paths. The existing local deployments and backups are separate.

## License and contributions

The integrated application is **AGPL-3.0-only** because it incorporates AGPL ClinData Relay code. MingYiRx and ThreeUI notices and the Geist OFL remain in effect for their components; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The UI includes a source link for this release. When serving a modified version, keep that link aligned with the version actually served and comply with the applicable license terms.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Keep reported issues and pull requests free of patient information and secrets.
