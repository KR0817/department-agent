# Project context

Created: 2026-10-27

The user requested a public Git repository for the integrated Department Agent. This repository is a fresh source-only distribution, not a mirror of a private backup or its Git history.

Three modules share a clinical-session-protected host: clinical document review and archival, source-bound public-literature questions, and the complete MingYiRx prescription workspace. The latest UI is retained. Default public data is explicitly synthetic and does not demonstrate clinical extraction accuracy.

Original project source licenses and third-party notices must be preserved. Literature, private derived reports, original clinical exports, credentials, model weights and private operation logs are not redistributable payloads for this repository.

The public demonstration must use independently generated fixtures and relative paths, preserve full prescription functionality and avoid dependencies on the author's machine. Optional real-model/corpus configuration is documented separately from the offline smoke test.

## Public release decisions

- As of 2026-12-26, the owner has relicensed the integrated source, ClinData Relay OCR and MingYiRx module under MITNC-1.0. Retain prior AGPL and MIT notices for provenance and preserve third-party terms.
- The synthetic knowledge path is explicit and deterministic; it is not model inference. Frozen literature and historical corpus-bound benchmarks are excluded. Tests that require the missing frozen corpus report a skip.
- The 14 prescription resources are generated under ignored work directories. Existing renderers supply the aggregate, clinical, exact-prescription and inheritance views. The report and report CSVs are invented display fixtures.
- The launcher uses only loopback services, per-run persistence and an operating-system file lock. It stops only processes it started. The integration smoke exercises clinical review, prescription revision persistence and a restart without invoking a model.
- The workbench links to the public source repository. Earlier AGPL releases retain their source offers and original terms.
- Windows CI may return an 8.3 short path for temporary directories. Tests that mock a checkout root must resolve that root, matching production path canonicalization; the private-output location and Git-ignore guards remain unchanged.

## Workbench UI optimization - 2026-10-29

- The approved Verda-inspired concept is implemented on the local UI branch using the existing vanilla frontend. The desktop rail is 220px, the tablet rail is 76px, and phones use an accessible modal menu. Keep the existing deep-green action color and clinical semantic colors.
- Clinical source review reuses one viewer with per-field entry points, safe exact-text highlighting, wide-screen pinning, focus return and narrow-screen modal fallback. Review decisions, default acceptance and explicit archival semantics remain unchanged.
- Knowledge sources deliberately disallow framing. Keep the original protected standalone reader and show excerpts/provenance in the answer card; do not weaken CSP to embed source pages.
- The prescription workspace retains its original iframe and all 14 generated assets. Expanded canvas mode must preserve nested iframe state, respect consumed Escape events and remove owned listeners on logout. Imported collections and annotation drafts retain their distinct persistence semantics.
- Browser evidence belongs in ignored work directories. Edge full-page screenshots can transiently report a 1px viewport; use viewport screenshots for open dialogs to avoid changing responsive UI state during capture. Repeated identical clinical uploads are idempotent; browser checks should use the returned filename.
- Verification records for this iteration are summarized in docs/UI-Optimization-Verification.md. The local synthetic preview is separate from private live services and backups. The user subsequently authorized publishing the source update to GitHub; version 0.1.1 and its matching source tag identify the UI iteration. Private runtime artifacts remain excluded.

## Local department assistant - 2026-11-02

- The user authorized implementing the article-based improvement design. The named GitCC repository remained inaccessible; no upstream code or license was imported. This iteration adds local source changes and an isolated synthetic preview, not a Git publication or private-service replacement.
- `department_assistant.py` reuses the existing parser and authenticated full workspace. Keep public knowledge selection separate from case/draft content. Bounded keyword routing asks for an explicit task when ambiguous; case search is lexical over the current account's committed records, not a semantic or clinical similarity score.
- Assistant drafts use a separate append-only SQLite store under the run data directory, scoped to the host account. Preserve optimistic revision checks, identical-retry handling and explicit saves. Context contains the last search/revision and public source selection; older drafts without context receive empty defaults.
- Supplemental observations retain original source records, status and origin. A fresh explicit review is required for quick-analysis handoff. Original business archival, collection commit and all prescription pages/downloads remain in their existing workflows.
- `assistant.js` clears sensitive state and aborts owned requests on logout. Bind response handling to session, view, task identity and input revision. Unsaved navigation state remains in memory; browser-close warns, and persisted drafts resume from the task list.
- Evidence belongs in ignored `work/assistant-20261102`. Verification is documented in `docs/Assistant-Verification.md`; software checks do not establish medical reasoning or model accuracy. Global memory was not modified.

## Source-informed assistant extension - 2026-11-02

- The user supplied `agent-chinese-med.zip` and authorized source-grounded design followed by implementation. Archive SHA-256: `17ca1d709bdf2a2c693913ba8d3eb2b406f6ed9f1d9dd6c3ae5fced86544f328`. Inspection followed the active `agent.tcm_service` path. The backend README states MIT, but no application-level license file is supplied. All additions are independently implemented; upstream source, prompts, assets and corpora remain outside this repository.
- Borrow guided information collection, resumable work and explicit operation states. Keep the six existing supplemental fields and durable account-scoped SQLite store. Missing, recorded and unavailable counts describe documentation status, never clinical sufficiency.
- History endpoints paginate 20 immutable revision summaries and read a selected version. Recovery loads a previewed version into a dirty current draft; explicit saving appends using the current optimistic revision. Unrelated edits and concurrent saves must not be overwritten.
- Cancellation aborts browser waiting and discards late responses for planning, recognition and search; it does not guarantee server cancellation. Saving retains existing idempotent retry semantics and is not cancellable.
- Upstream retrieval error fallbacks can return simulated papers/cases; do not adopt them. Do not add graph databases, model inference or credential management without an actual validated use case.
- Current source-review verification is separate from the earlier article-based iteration, under ignored `work/source-review-20261102`. Existing private services remain untouched. Global memory was not modified.

## Release checkpoint - 2026-11-02

- The user explicitly requested publishing the completed version before React/LangGraph work. Prepare v0.2.0 from the current assistant implementation, retaining the FastAPI/vanilla frontend architecture and all original modules. React and LangGraph implementation has not begun and is outside this release.
- Keep the package version, lock metadata and source-offer tag aligned. Publish only reviewed source and documentation; reference archives and private/runtime payloads remain excluded. Release notes are in docs/Release-v0.2.0.md. Add the dependency-free Node assistant state suite to CI.

## React consultation and LangGraph - 2026-11-02

- The user requested adding React and LangGraph after the v0.2.0 checkpoint was published. Development source is 0.3.0.dev0. This iteration adds an independently built React/TypeScript workspace at `/#consultation`; the original assistant and three business workspaces remain available. It is an incremental frontend migration, not a claim that all legacy pages use React.
- `clinical/consultation_graph.py` compiles a real LangGraph StateGraph with recognition, missing-field assessment, question/source branches and explicit review. It reuses the parser and six source-bound supplement fields. It performs no language-model inference or automatic diagnosis/prescribing. Disable LangSmith tracing explicitly even if host environment settings request it.
- Each turn reconstructs graph state from the validated current draft. Durable state remains in the existing account-scoped append-only SQLite draft store. Do not introduce a parallel checkpoint database or describe this as LangGraph interrupt/checkpointer persistence. Restoring history still appends a new version; handoff never grants clinical archival approval.
- React retains unsaved state across host navigation, reconciles in-flight saves, rejects stale read responses and clears on logout. Keep CSS/JS local and preserve the host CSP/session/origin protections. Production uses the existing Python host; Node.js 24+ builds assets under ignored `clinical/static/consultation/` with `npm --prefix frontend ci --ignore-scripts` and `npm --prefix frontend run build`.
- Frontend and graph dependencies are locked; MIT notices for React/React DOM/Scheduler and LangGraph are retained. Public-source scanning accepts frontend source but rejects generated bundles and dependency directories. CI now installs/builds/tests the frontend before backend checks.
- The isolated synthetic preview is separate from existing services. Evidence is recorded under ignored `work/react-langgraph/` and summarized in `docs/React-LangGraph-Verification.md`. The public v0.2.0 tag is unchanged; no new Git publication or private-service replacement was requested in this iteration. Global memory was not modified.

## Restore the existing local literature library - 2026-11-03

- The user expects the existing literature library in the current local workbench. A feature preview using `synthetic-demo` must not be presented as a replacement for that connected workbench. Public checkout defaults remain synthetic; local launches must explicitly select `fulltext` and the original knowledge root.
- The restored local catalog has 230 library records, 229 local full texts, 228 retrieval-eligible sources and 5,801 chunks. These are different counts and should retain their labels. Literature content, model weights and local configuration remain outside Git.
- Preserve the existing run name and data directory when correcting a preview connection. The local-only launcher and verification receipts are under ignored `work/`. Future preview changes must verify the library identity and an actual source-bound answer, not merely the synthetic endpoint or UI rendering.
- Docker Desktop was stopped and subsequently blocked by a stale runtime socket. Its socket-only directory was preserved under a timestamped name before restarting the existing runtime; no model, database, credential or corpus was deleted. The existing isolated model container and local qwen3:14b inference were verified. See the local repair receipt for machine-specific details; do not repeat runtime repairs without checking the current cause.

## Herb/formula consultation and provider APIs - 2026-11-03

- The user requested model invocation code and herb/formula consultation within Knowledge Q&A, then explicitly added DeepSeek and Kimi API support. `department_consultation.py` owns the structured educational response and source association; `department_llm.py` owns isolated local and official HTTPS transports. The original extractive literature mode stays available.
- Local consultation can use complete matching passages from the existing index. Source matching is literal-name plus lexical ranking, not comprehensive bilingual materia medica retrieval. Model sections and source passages have separate provenance; a linked passage is not verified claim support. Preserve explicit no-matching-evidence and clarification states.
- API selection is explicit. Credentials stay in server process environment; `Start-WithApi.ps1` supports hidden local entry without credential files or command-history values. API requests receive only the named subject and current acknowledged public question, never the local corpus, saved drafts or patient context. No automatic retries, provider fallback or model downloads.
- Keep source hash binding, auth/origin checks, bounded responses, shared inference lock, sanitized failures and frontend stale-response/cancellation guards. Numerical dosing instructions and generated bibliography are rejected; these software guards do not establish medical safety or accuracy.
- Real local herb and formula probes returned five-section answers. An initial overbroad clarification behavior was corrected in the prompt. API transport tests use synthetic responses; real Kimi validation returned an authentication failure and DeepSeek lacked configuration in the tested environment. Do not describe either external provider as successfully connected until credentials and a real request are verified.
- Verification receipts and original corpus remain outside Git under ignored `work/`. The existing local workbench run/data and fulltext configuration are retained. No publication or global-memory update was performed in this iteration.

## Local expert collaboration - 2026-11-03

- The approved first stage adds bounded herb/formula role collaboration inside Knowledge Q&A. Preserve the original literature mode and single-model provider paths. Dynamic intake and local case discussion remain separate stages. Sequential local calls share the knowledge-model lock; no external provider or tracing is used for collaboration.
- A compiled LangGraph runs independent TCM-reference and evidence inputs, then pharmacy review and synthesis. Current roles share one model, so agreement is not independent verification. Keep role failure, insufficient evidence, review concerns and source changes visible; never replace failed roles with simulated answers.
- Real-model probes exposed invented book quotations, formula-to-component extrapolation and unreliable transcription. General roles now use schemas without citation fields. Evidence selects known passage IDs; the server attaches complete frozen originals. Exact source identity and name presence do not prove semantic support. Keep model knowledge, source text and human support review separate.
- Keep bounded generation, complete-passage omission counts, model/prompt/input/index/result receipts and transport-failure short circuiting. Do not truncate source qualifications to improve apparent model success. A comprehensive drug knowledge base and clinician-reviewed accuracy benchmark remain needed before stronger medical claims.
- Collaboration jobs are owner-scoped process memory with bounded retention and cooperative cancellation. Explicit JSON download records review acknowledgment, never clinical approval. It is not an archive or checkpoint resume. Browser polling must cancel known jobs and discard stale responses on input, scope, view or session changes.
- Verification is described in docs/Expert-Collaboration-Verification.md; local prompts/results and screenshots stay in ignored work directories. Existing run/data and original library must remain connected during local cutover. No Git publication or global-memory update is included in this iteration.
- Final local herb/formula probes completed the workflow, but manual review still found incorrect formula-component/effect attribution. Keep the UI labeled as a local trial; clinical content acceptance has not passed. The original literature mode was independently verified after cutover with three source-bound extracts, and the five original library/index/manifest hashes were unchanged.

## Kimi 3.1 connection verified - 2026-11-05

- The user confirmed a China open-platform key and requested Kimi 3.1. After masked local entry, the official model-list check passed. The current local workbench uses the process override `DEPARTMENT_KIMI_MODEL=kimi-k3.1-pro`; the source package's default remains K2.6.
- A real public-topic herb consultation returned status `answer`, five sections, and upstream model `kimi-k3.1-pro` in 24.586 seconds. The original catalog still contained 229 full texts. This supersedes the previous Kimi authentication-failure snapshot for this running process; it does not establish clinical correctness or future credential validity.
- Keep API calls limited to the acknowledged public question. Local corpus and patient context are excluded. Expert collaboration remains local-only. No key was written to a file, document, command argument or Git; closing the launcher ends the process-only configuration. Non-secret verification receipts remain under ignored work directories. No Git publication or global-memory update was performed.

## Hybrid local and Kimi experts - 2026-11-05

- The user clarified that expert collaboration should use the local model and Kimi together. Workflow v2 keeps local-only as default and adds an explicit local + Kimi choice. A bounded parallel reference node runs Kimi TCM knowledge alongside local evidence; local pharmacy and synthesis join their validated reports. Maximum one Kimi and three local calls; no automatic retry or provider fallback.
- Kimi receives only kind, subject and the acknowledged public question with a fixed prompt/schema. Corpus passages, source metadata, prior reports and patient context remain local. Keep per-role model/provider receipts, sanitized failures, source integrity, cooperative cancellation, ownership, disabled tracing and human-review labels. A Kimi transport failure must not suppress otherwise available local roles.
- Reuse the existing official HTTPS transport and process-only model configuration. Do not extract a key from an old service to restart a deployment. Windows venv child services can outlive their launcher: verify the recorded host executable/arguments and listener ownership before stopping task-owned services; perform this preflight before prompting for a key.
- Implementation and verification are described in docs/Hybrid-Expert-Tech-Spec.md and docs/Hybrid-Expert-Verification.md. Module suites, state suites, browser checks and integration smoke passed. After controlled restart and restoration of the stopped Docker engine, live hybrid inference completed all four roles in 140.643 seconds with one Kimi 3.1 and three local calls; the reference calls overlapped. The 229-entry catalog and five original corpus-file hashes were unchanged. Operational receipts stay in ignored work directories. No Git publication or global-memory update is included.

## All Kimi 3.1 experts - 2026-11-05

- The user explicitly authorized sending selected public literature excerpts and derived role reports to Kimi so all four experts can use Kimi 3.1. This supersedes the public-question-only boundary only for the separately selected all-Kimi mode, with public-topic and public-evidence acknowledgments. Local-only and hybrid paths retain their prior boundaries. Patient records, private cases, source paths and whole-library exports remain excluded.
- Workflow v3 accepts expert-only `expert_mode=all_kimi` and `public_evidence_confirmed=true`; require `provider=kimi` and exact model `kimi-k3.1-pro`. TCM/evidence run concurrently, followed by pharmacy and synthesis. Local model availability is not required. Public PMID/DOI source identities, complete-passage budgets, identity-marker checks and field allowlists bound external inputs. Source retrieval, integrity and exact-quote attachment remain local; agreement is not independent validation.
- Live all-Kimi verification completed four API roles in 64.789 seconds, with one selected public passage supplied to evidence/pharmacy and no local inference. The original 229-source library, combined-index identity and five corpus-file hashes were unchanged. Backend, state and browser checks are documented in docs/All-Kimi-Expert-Verification.md. No clinical-accuracy claim or Git publication is included.
- The current local masked-input launcher retains process-only configuration across up to three owned service restarts. It stores no credential file; keep that window open during use. Source, reports, operational receipts and corpus data remain separately scoped. Global memory was not modified.

## v0.3.0 publication and introduction - 2026-11-05

- The user explicitly requested updating Git with the latest completed version, creating an introduction document and listing local directories. This authorizes publishing the curated source update to the existing repository with a v0.3.0 tag. Preserve all earlier commits and private source/runtime boundaries.
- Version 0.3.0 includes the React intake, LangGraph workflows, herb/formula providers and three expert modes. Align package/lock metadata and the UI source offer. Public English product documentation is in docs/Project-Overview.md and release scope/checks are in docs/Release-v0.3.0.md.
- Chinese Word/Markdown introduction, local directory map and source inventory belong in ignored outputs/v0.3.0. They may name this machine's paths and must stay out of Git. The original corpus, live configuration, runtime stores and private backups remain separate. No global memory update is included.

## Evidence, scan review and prescription comparisons - 2026-11-09

- Use the packaged knowledge engine with a separate full-text data root when the local library is maintained in an independent project. Verify the engine and index fingerprints at the workbench. Reviewed alias matching must keep the entity kind and preparation and use the spelling present in the original passage.
- All-Kimi public evidence is bound to a registered index and exact source/passage contents. Select eligible evidence before ranking. Include failed roles and disagreement when comparing human reviews. Keep judgments of literature support separate from model-only knowledge and synthesis fidelity.
- Keep the Tesseract default after the generated-page comparison; text recognition and accurate source-region overlays are separate acceptance criteria. New synthetic MingYiRx site builds use versioned assets with preserved account scope. Keep visit-pair exclusions and per-herb dose comparability denominators separate.
- The question bank and generated OCR cases are development materials. Independent clinician adjudication and target-domain validation remain separate from software regression results. Local run evidence belongs under ignored work and outputs directories.
- The maintainer selected Kimi 3.1 as the sole provider for future live language-model tests. Exercise expert collaboration in all-Kimi mode and record authentication or service failures directly. Offline retrieval, UI, OCR and mocked provider tests run independently of live inference.

## Workbench reliability update - 2026-11-17

- Clinical alert details expose the supporting statement separately from source evidence, preserving the identity of existing human reviews. The critical-scope rule has its own revision.
- Expert retrieval considers eight eligible passages locally and retains up to three distinct complete passages in 2,600 characters. Medical relevance requires independent judgments.
- Expert history is local to the account and data directory. Preserve received reports and uncertain deliveries across process interruption. Opening history never replays a model request. The retention window is 24 hours and up to 16 jobs per account.
- Keep formula editions traceable to a named source and location. The prescription comparison uses subject-level cohorts from the same snapshot, with complementary small-cell suppression for private aggregate exports.

## Clinical review, literature exchange and prescription coverage - 2026-11-17

- Use the authenticated catalog as the bibliographic authority for RIS downloads. A passage is a locator within a publication and does not count as another reference. Keep local paths, excerpts, questions and model output out of the download.
- Match pasted DOI resolver and PubMed article links against the corresponding local catalog identifier. Preserve the disease filter and require explicit source selection. Ordinary title and bare-ID searches retain partial matching.
- Page the complete filtered literature catalog locally in its original order. Turning a page preserves the question and selected source, including its RIS export. Changing the query or disease returns to the first page. Opening a source from the assistant starts on the page containing that source.
- The assistant's public inventory shares the knowledge catalog's page controls and article-link matcher. Apply the assistant's category filter to identifier matches. Keep its search and page in session memory across a Q&A handoff. Browsing leaves the draft revision and source selection untouched. The original-text locator and eligibility for Q&A remain properties of the individual record.
- Assistant result cards display the valid PMID and DOI from that inventory row using the RIS exporter's normalization. A matching title or the availability of a local reader does not supply a missing identifier.
- The assistant shows the same page number and range above and below a long result list. Turning a page from the bottom moves keyboard focus to the first title on the destination page.
- For sources outside Q&A retrieval, interpret reading coverage from the access field and show a local reader only for a registered page or section locator. A readable full text and an abstract-only entry have distinct descriptions.
- In Knowledge Q&A, read-only publications retain their local reader and RIS export independently of the current question scope. Require explicit retrieval eligibility to select a single source. If a handoff names a missing or ineligible record, require the operator to choose a replacement or explicitly select all searchable full texts.
- Clinical review navigation is read-only. Its filters use existing saved decisions and local draft state for one task. Only an explicit save can submit a field decision.
- A field save acknowledges the submitted draft. Keep later edits local until the reviewer saves again with the returned review revision. An archived correction stays read-only while its request is pending, including when the reviewer reopens the task.
- Preserve local drafts as read-only when publication freezes editing. Discard is per field and local to the viewing session. Require fresh confirmation before resuming the existing plan. A correction draft stays bound to the archived observation and revision on which it began.
- A patient-care draft retains the starting revision and editable values for its specific patient, scope, record kind and identity. Compare changes before bringing a draft onto a later revision. Preserve independent changes, resolve overlapping fields explicitly and keep each symptom score with its missing reason. Only the separate save appends a version.
- Follow-up Outbox drafts are in-memory, per item and per signed-in session. Save against the draft's original revision, keep its amendment reason local until submission, and preserve unrelated cards on readback. A completed visit makes a retained proposal read-only. The POST receipt establishes a committed edit even if the subsequent queue refresh fails.
- Follow-up sources come from the obligation's stored upload IDs. Keep the primary first and retain each distinct link even if a filename is unavailable. Queue and patient views open the selected job through the existing original-review path. Filename changes can arrive without a follow-up revision.
- The Outbox's read-only `index_date` identifies the originating eligible visit. Read it from the obligation. The planned date, upload time and latest source filename can change independently. Legacy responses without a valid date display an explicit missing value.
- Before a manual pending-send save, read the exact linked clinical Task outside the SQLite write lock and recheck the local revision inside the write transaction. A local cancellation can be reversed while the supported Task is active. Reject a closed or unverifiable Task before changing the queue or audit. Refresh explicitly after a task-status rejection so the in-progress draft remains visible.
- For follow-up completion, resolve the publisher's reviewed-visit output to the exact finished Encounter. Check the Task's patient, index visit and inclusive calendar window. Cache Encounter reads only for the current list operation. When current evidence fails, retain prior completion audits, mark them unverified and keep new arrangements open.
- Completing a follow-up preserves the original Task output list, including order and metadata. Match a reviewed visit by both its purpose and its Encounter reference. After a stale-version conflict, explicit retry reads the winning resource before appending the missing reference.
- Before publishing fields or follow-up Tasks, validate every conditionally returned Encounter in the frozen plan against its local ID, finished status, reviewed patient, system-qualified event key and local visit day. A retry retains any previously checkpointed Encounter ID. A mismatch pauses the plan for source correction and explicit retry.
- A follow-up Task belongs to the business patient and index day verified from its namespaced identifier, actual Patient resource and finished index Encounter. Check this when reusing a Task, accepting a conditional-create result or completing an older plan. Compare the same binding before queue admission, clinical sync, patient projection or replay of an unlinked saved receipt. Preserve distinct same-day visits and their shared obligation. Cache linked resource reads only within the current task list.
- A historical card with a confirmed wrong Task link can be repaired after previewing one uniquely verified, unclaimed replacement. Recheck the old link, target version, patient/day and local revision before changing the pointer and clinical window. One local transaction records the actor, reason and both IDs. Preserve the card's plan date, status, source uploads, existing published receipts and every FHIR resource. Replaying a historical source after correction must retain the corrected local link.
- The clinical processing queue uses exclusive job-ID cursors with descending creation time and ID ordering. Undated rows sort last. Each page contains up to 100 summaries. Poll the displayed page and preserve the active review and unsaved inputs when navigating. The default jobs API remains an array of the latest 100 summaries.
- The jobs API filters by exact lifecycle state before pagination. Resolve a cursor from its job even if the job changes state. Offer the state selector only when authenticated status advertises supported states. A failed change restores the last successful page and state.
- Filename searches use a same-origin, authenticated read-only POST body, keeping potentially identifying filenames out of request URLs. Match literal substrings of stored filenames within the active state before pagination. Keep typed input separate from the applied search during polling and retries.
- A complete hyphenated UUID searches for one clinical task within the current state. The explicit filename and ID options resolve UUID-shaped filenames and older opaque IDs. The server advertises ID support separately so older filename-only deployments retain their original search.
- Identify uploads by their stored creation time and full task ID in the queue and review. Offset-bearing timestamps use browser local time. Keep partial or undated timestamps explicit. The queue ID toggle is session-only, and a corrected upload time can refresh independently of a clinical review draft.
- For conflicting deterministic CSV measurements, identify the registered field and the original file lines of the first accepted record and first conflicting record. Count headers, comments and blanks. Keep identity, source text, values and units out of the diagnostic. Matching duplicates preserve the existing merged candidate and its original quote.
- Resolve CSV conflict links against the current task's decoded source using the parser's physical line numbering. Mark the two rows inside the existing source panel, preserve all separators, and return keyboard focus to the chosen diagnostic button.
- On dates with multiple encounters, use the same date, source event and field label for the review picker and its focused card. Neutral event numbers distinguish unmapped IDs within a displayed date; the source ID in group details remains authoritative.
- Documentation coverage uses prescription visits. Symptom severity is applicable to visits with coded symptoms, with complete severity required for every symptom on the visit. Private aggregates use distinct patient support on each side. Only synthetic snapshots expose links to specific missing visits.
- The documentation coverage export contains aggregate rows and snapshot provenance. Explicitly distinguish zero applicable visits and suppressed cells. Suppress severity alongside suppressed symptoms because its applicable visits equal the symptom numerator. Browser downloads are for synthetic teaching snapshots; clinical aggregate exports use the verified frozen-package CLI and the private-output guard.
- Keep synthetic rehearsal input and the last explicitly saved attempt per case and visit, in page memory. Reopening a visit restores its own reveal and export. A refresh ends this session, and clinical bundles remain read-only.

## Recurring optimization - 2026-11-18

- The recurring maintenance cycle runs every 30 minutes.
- Each run checks the previous result and ongoing work, selects a useful bounded improvement from verified upstream code, implements it, and verifies the normal entry point. Continue incomplete work before starting another change.
- Keep per-run progress and verification evidence under ignored `outputs/continuous-optimization/` and `work/`. Carry the Kimi-only live inference constraint into every run.
- A saved expert JSON download uses the selected account-scoped detail response as displayed, including incomplete deliveries. Current-answer review files separately include the operator's review. Keep the two export contracts and their filenames distinct.
- Saved expert role cards read delivery state, sanitized failure reason and numeric timings from the stored checkpoint. A timeout can coexist with unconfirmed delivery. Preserve missing fields in older records and share the failure labels with the live result.
- Reopening an expert receipt rechecks its original bytes, archived passage bindings and current all-Kimi passage permission. A conflict leaves the owner's four-field list summary available. Download uses the last successfully opened detail. Exercise these behaviors through the authenticated route with an on-disk synthetic source and permission file.
- Resolve saved synthesis and pharmacy references against unique claim IDs in the selected expert receipt. Preserve each list's order and each claim's recorded basis. An unresolved ID stays visible without a jump. Claim navigation uses the opened detail and keeps the Knowledge route and JSON snapshot intact.
- Offer a manual recheck on the current expert-history detail's `historical_source_changed` conflict. Each activation makes one authenticated GET for that record. Reuse the history selection guard to discard detached actions and obsolete results.
- Refresh running expert history by its existing account-scoped detail GET. Derive the selected list status, visible role receipts and download from the same successful checkpoint. Bind the status to the selected job even when two rows share a subject and timestamp.

## Assistant homepage - 2026-11-20

- Lead the assistant home with a visible, Codex-style task composer, followed by the four one-click task choices. Enter sends a task, Shift+Enter adds a line, and IME candidate confirmation keeps editing. Keep secondary workspace links in a disclosure. Explicit draft saving and clinical review remain separate actions.
- The consultation composer uses a single plus button for files and accepts image drops. In the desktop workbench, submitting a folder path lists eligible local records. Show relative paths for nested files, keep folder paths out of task drafts, and recognize only the chosen record. Enable this on a personal loopback instance with `--local-directory-intake`.
- Department Knowledge Q&A searches the connected local knowledge base first.
  A genuine miss on an explicitly submitted public medical question may use
  Kimi 3.1. Label its answer separately and send only the current question.
  An unavailable index or failed source check must surface as an error.

- Outpatient intake recognizes a single TXT or image visit locally. Link a
  reviewed note to the registered follow-up patient by identifier and retain
  the uploaded bytes. Name-only matches require explicit selection. Missing
  chart sections stay empty until reviewed. A saved note and completion of a
  scheduled follow-up have separate clinical meanings.
- Selecting an outpatient TXT or image starts local recognition directly. Use
  unmarked invented examples in the public demo. Keep the separate bulk-import
  fixture checks and explicit patient confirmation before filing a visit.

## Sjögren knowledge and Kimi credential recovery - 2026-11-21

- Match concise diagnostic questions in both the home composer and the local
  knowledge service. Keep the question when the composer enters Q&A. The
  source-backed Sjögren topics cover 11 clinical questions with links to the
  2016 ACR/EULAR criteria, the 2020 Chinese clinical recommendations and the
  2024 BSR guideline. Keep diagnostic judgment distinct from classification.
- After a provider authentication error, the masked launcher can validate a
  replacement credential against the selected provider. The key entered in
  this launcher is scoped to its process and descendants. Local knowledge
  answers remain available while the provider configuration is repaired.

## Direct answers from the composer - 2026-11-21

- One explicit send from the home composer routes and answers a public
  medical question. The knowledge page defaults to the same local-first ask
  operation in full-text mode. A selected publication still opens the scoped
  literature reader. Keep original wording, label the answer source and
  discard replies after edits or navigation.
- Interpret conversational prefaces and standalone clinical topics locally.
  Keep disease comparisons, age groups, negation and clinical outcomes when
  matching a reviewed answer. For public questions beyond the available
  evidence, send only the current question to Kimi. Records, attachments
  and case-specific details remain local.

## Sjögren treatment and Windows Kimi binding - 2026-11-21

- The local service now answers general Sjögren treatment, fatigue/pain and
  systemic management questions with guideline sections. The BSR citation
  opens a department-library page when both the DOI and an eligible verified
  excerpt match. The question index follows changes to the bundled content.
- For Windows workstations, prefer a verified binding in the current user's
  Windows Credential Manager on this device. The local administrator can
  manage independent Kimi and DeepSeek bindings in the API key settings on the
  assistant home or knowledge page. Each opens a native, paste-enabled window
  under the selected provider's name. First setup validates model access
  before saving a binding. On restart, the workbench can use the saved
  binding for eligible public fallback requests.

## Consultation model choices - 2026-11-26

- In herb and formula consultations, the single-model and expert workflows
  retain their own model selection. Changing the workflow or model requires
  fresh confirmation of the public question and, for all-Kimi collaboration,
  the selected public evidence before a request can be dispatched.

## Outbox task link history - 2026-11-26

- A follow-up card can show its committed task-link corrections even after
  completion or when the clinical service is offline. The record uses the
  actor and timestamp captured at the time of correction. The queue response
  advertises the history capability so older servers retain usable controls.

## Guideline sections in department answers - 2026-11-26

- When several recommendations from the same publication support one answer,
  identify each by section in the collapsed source list. Separate oral symptom
  relief and dental prevention so each opens its own verified guideline page.
- A combined eye and mouth care summary shares the three source sections
  used by the individual answers. Match disease-specific routine-care questions
  as a whole, preserving diagnostic intent and symptom or medication qualifiers.
- A joint diagnosis and general treatment answer must cover both requested
  topics and identify the corresponding guideline sections. In the Sjögren
  entry, distinguish the clinical assessment from research classification.
  Keep additional clinical qualifiers intact for the existing fallback route.
- A question about further investigation after a negative anti-SSA/Ro result
  has a separate answer from general antibody interpretation. Keep the named
  disease, test and negative result together. Source the objective testing
  and classification explanation to ACR/EULAR Table 3 and the conditional
  clinical biopsy recommendation to BSR question 3a.
- Keep the public routing examples and their independently reviewed answer
  anchors and publication/section pairs in the versioned routing case file.
  An unmatched control on a request with model permission disabled must
  report the explicit public-topic permission reason. Other guard responses
  and service errors are separate outcomes. These cases measure routing of
  the selected questions; clinical accuracy requires review of the sources.
- Use the same eye-test answer for named Schirmer/staining comparisons and
  ocular classification scoring. Attribute the measurement and staining
  method to SICCA and the per-item thresholds to the final ACR/EULAR table.
  A local method reader requires the matching publication and passage.
- The shared answer card resolves public section targets using both the
  canonical publication URL and the reviewed citation label. The SICCA eye
  examination points to S4 and the ACR/EULAR ocular items to T3. Keep the
  canonical URL available to API consumers. Check the actual article HTML
  before adding a target or changing its label.
- The local ACR/EULAR Table 3 copy has three sections. The scoring and methods
  section holds the two ocular rows and the scoring-method footnote. Bind the
  eye-test citation by DOI and the complete normalized Schirmer row. The
  inclusion and exclusion/medication text has separate reader addresses.
- The Table 3 reader links those three sections using the complete bundle's
  ordered chunk IDs as relative URLs. This keeps section navigation inside
  the current workbench or standalone reader and its existing access checks.
- On full-text engine initialization, include the Table 3 reader module
  from the selected code root in the engine fingerprint. External engines
  that predate that module retain their five-file digest. Code and index
  digests have separate meanings in the knowledge connection details.

## Follow-up patient record navigation - 2026-11-26

- A filing receipt points to the confirmed outpatient note within its patient
  record. Timeline selections use the same address. Plain patient links open
  the newest visit. Resolve targeted notes against that patient's returned
  records before presenting their reviewed fields and original attachment.
- Use the same original-download control in an intake preview and the
  archived visit. Retry reads the same source on explicit activation. Release
  the file to the browser only while the originating view is still active.
- A download and a filing confirmation verify the stored original against its
  upload SHA-256. A replay verifies the original behind the returned note ID.
  A source-integrity error leaves the patient's existing reviewed fields
  readable and allows an explicit retry after the original has been restored.
- Administrator exports verify the outpatient bytes and the note-to-preview
  and preview-to-source links on the actual SQLite copy before publishing it.
  Offline synthetic recovery applies the same checks to v1 snapshots while
  retaining support for snapshots from before outpatient records existed.

## Administrator export downloads - 2026-11-26

- The workbench checks the authenticated status response for prepared export
  support independently of the clinical overview. Keep direct downloads for
  older servers. For supporting servers, attach preparation feedback to the
  selected format and use the browser to download the already verified file.
  The short-lived handle belongs to the administrator's issuing session.
  Navigating away or signing out ends the page's permission to start a download.
- Build the ZIP manifest from the finished members. Reopen the staged ZIP
  before reading them so nested source names use their serialized form on
  Windows. Compare each archived original with the upload digest recorded
  in the SQLite snapshot before publishing the directory or auditing success.

## Clinical review originals - 2026-11-26

- The review queue stores originals on disk and records their upload digest
  in jobs.sha. For a download, hash the exact bytes returned to the clinician.
  Deliver whole and partial responses from that same bounded snapshot.
- The detail view and the source comparison dialog check the download against
  the job digest before saving it, including on older backends. Keep the
  clinician's draft when the original is missing or differs. A retry belongs
  to the same active view and session.
- Recheck the stored original before every source-map or page-image response,
  including cache hits. Derive locations and images from those verified
  bytes. The client matches the map and page responses to the job digest,
  discards stale selections and returns to the same field and page on retry.
  Label previews from older servers and retain their verified-download action.
