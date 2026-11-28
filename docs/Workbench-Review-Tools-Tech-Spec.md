# Department review tools

## Scope and acceptance

Extend three existing workflows where a staff member currently has to reconstruct information by hand. Use the current authenticated workbench, existing source records and local prescription snapshot. The changes must work in the normal browser entry points, including the embedded prescription site.

1. Literature reuse. Allow the reader to export identifiable literature references from the relevant answer or selected evidence into a reference manager. Attribute only metadata present in the source. Do not include questions, model output, private documents or source passages in the file. Exercise duplicate, missing-metadata and unsafe-text cases. Generating the file must require no model call.
2. Clinical review. Improve navigation or comparison for staff reviewing local clinical records. Preserve the original record, manual decisions, review scope and version. Opening a review control must not itself save a clinical decision. Exercise the feature on synthetic records including an empty or completed state.
3. Prescription analysis. Show data quality or coverage on the selected snapshot with the records and denominators to which each check applies. Respect existing source isolation and small-cell rules. Test empty, missing and repeated input and verify what is visible from the embedded page.

Verify each module with targeted regression tests and the integrated workbench with synthetic patient and prescription data. Check desktop and narrow viewports. Use the approved local index for read-only literature checks. No model call is required by these actions. Preserve existing services and run data while validating the new preview.

## User-facing behavior

- Export a selected publication or the local sources attached to a result as RIS. Resolve source IDs against the active catalog, use registered bibliographic metadata, and require a DOI or PMID. Combine complementary identifiers for the same publication. Flag conflicting DOI/PMID associations for review. Verify the file using a separate importer.
- Locate fields across dates in a single clinical review task. Support undecided, deferred and unsaved work, keep editable cards and drafts intact, and allow previous/next navigation. Navigation must not authorize archiving or record a field decision.
- Count prescription visits with symptom, tongue, pulse, syndrome and treatment-principle documentation. For symptom severity, use only visits with recorded symptoms as the denominator, including recorded zero values. Show a synthetic missing record in context. Apply patient-based suppression to both sides of private aggregates and do not expose a list of private missing visits.

## Preserve edits made during a field save

Submit a snapshot of the active field decision using the current job and
review revisions. A successful response clears only that submitted draft.
Keep subsequent input as an editable, unsaved draft alongside the saved
decision. Preserve the active editor and caret when refreshing the same
task. Saving the newer draft requires another explicit submission against
the returned revision. Keep other fields' drafts separate and continue to
block publication while an unsaved draft exists.

A saved correction to an archived field must be published before another
correction is possible. Make that correction's inputs read-only during
its request and restore them on failure. Serialize writes as before.
Check delayed success and failure, a second explicit save, tab or task
changes, and desktop and mobile against synthetic decisions.

## Resolve local drafts after another reviewer starts publication

After an explicit refresh, keep each unsaved draft beside the field it belongs
to if the server has frozen the publication plan. Show the local action and
its entered details as read-only text, alongside the saved decision. A
reviewer can discard that field's local input independently. Recheck the
confirmation after discarding. Reading or discarding must issue no business
write. Only explicit confirmation may resume the existing plan, with its
original revision, follow-up interval and default-accept setting. Reuse the
existing server progress so completed observations retain their identities.

Exercise two independent synthetic browser sessions at desktop and phone
widths with one completed field and one interrupted field. Cover multiple
drafts, partial and completed publication, navigation, subsequent explicit
confirmation and the local state of the other session. Bind each correction
draft to its field's archived observation and revision. If a different
reviewer replaces that observation, retain the draft read-only. A reviewer
can compare, discard and start a fresh correction from the new saved value.
An update to another field keeps the original correction editable.

## Reconcile patient-care drafts with newer records

Keep each draft's original revision, editable starting values and current
input across navigation and patient timeline filters. Use that revision for
explicit saves. If the same record has advanced, show the draft and latest
values for each changed field before offering another editable draft. A
reviewer may discard the draft or explicitly carry their local edits onto
the newer record. Keep changes unique to either side. If both changed the
same field differently, require an explicit selection for that field.
Treat a symptom score with its missing reason as one value.

Opening the comparison, choosing values and discarding are local operations.
Only a subsequent save appends a version. A rejected stale write refreshes
the current record for comparison without resubmitting. Use the existing
patient, scope, record identity and account session boundaries for attention
reviews, care events and structured follow-ups. Verify concurrent medication
dose and narrative changes, overlapping edits, another intervening update,
an uncontested reopen, and desktop and phone through the patient page.

## Keep unsaved follow-up queue cards independent

Each browser-session draft belongs to one queue item and the revision in
which it was edited. Retain its date, status, message and amendment reason
when another card saves, the queue refreshes or the operator returns from
another view. Only the edited card's explicit save may append a revision.
Signing out clears local drafts.

When the same item changes remotely, compare the dated arrangement, status
and message. The amendment reason belongs to the local proposal. Require
an explicit choice for divergent edits and a separate save after resolving.
If a reviewed visit completes the item, show the saved arrangement and
retained proposal read-only; allow local discard. A successful write
followed by a failed list refresh must still show the committed result.
Preserve manual source navigation, visit-based completion and the existing
no-delivery behavior. Verify separate saves, a stale revision and terminal
completion with synthetic records at desktop and mobile widths.

## Browse older clinical jobs

Keep the authenticated GET /api/jobs default response as an array of the latest
100 job summaries. Accept a bounded limit (1 to 200) and an optional before job
ID, with a strict descending (created, id) order. Undated legacy rows sort last;
their IDs give them a stable order. A cursor excludes its anchor. An unknown
anchor yields an empty array. Out-of-range limits or invalid cursor lengths
return HTTP 422.
The workbench requests one lookahead row, shows up to 100 jobs at a time, and
offers older and newer pages. Keep the default latest-page view usable with
servers which still return only their original 100 rows. Use read-only requests.

Changing pages must preserve the selected job and unsaved detail edits. Poll
the current page and ignore superseded responses, including after logout. Keep
the old page and navigation available on a failed load. Verify timestamp ties,
newer inserts on a historical page, the exact 100-row boundary, a partial final
page, and navigation back to the latest page. Test desktop and phone through
the normal workbench with an isolated synthetic queue.

### Filter the whole queue by task state

The authenticated jobs list accepts an optional exact state from the existing
job lifecycle. Omit the parameter for all jobs. Reject unrecognized states with
HTTP 422. Apply the state predicate before sorting and limiting the results.
Resolve the cursor against the jobs table even if its anchor has changed state.
Advertise the supported states in the authenticated status response so an older
server cannot silently present unfiltered results as a filtered queue.

A change of state starts on page one and keeps the open review and its drafts.
Polling and navigation continue in the selected state. A failed change keeps
the last successful filter and page; a late response cannot replace a newer
selection. Distinguish an empty filtered queue from a queue with no uploads.
Verify a state that spans two pages, one that fits on a single page, and one
with no matches, plus a state transition and logout during an outstanding read.

### Find a clinical job by its uploaded filename

Accept an explicit filename or fragment through authenticated, same-origin
POST /api/jobs/search. Send the filename in the JSON body under `filename` to
keep it out of URLs and ordinary access logs. Use the same optional `state`,
`before` and `limit` settings in the body as for the existing queue. Cap the
trimmed lookup at the supported upload filename length of 120 characters.
Match literal substrings within the stored filename, case-insensitively for
ASCII letters, including literal percent signs and underscores. Search only
file metadata. Apply both predicates before pagination and reuse the existing
summary, order and cursor contract. Advertise `queue_filename_search: true`
in authenticated status. Preserve the GET list for browsing without a filename.

Submit with the search button or Enter. Editing the input alone leaves the
current results intact. Changing state applies the current filename scope.
Clearing the search retains the state. A new query opens page one and
preserves the active review and its edits. Identify the applied search even
when the operator starts typing another term. Preserve the previous results on
failure, support retry, ignore older responses and clear search data on logout.
Test an older match, no results, punctuation, Chinese names, combined state
and filename, pagination, and desktop and phone use with synthetic records.

### Distinguish uploads with the same filename

Show upload time alongside filename and task state in each processing-queue
row, also in the opened review. Use the existing job creation timestamp and
present offset-bearing timestamps in local time. Keep a machine-readable time
at browser precision and the original timestamp in its tooltip. Retain the
recorded precision of date-only and unzoned values. Mark missing or
unrecognized times explicitly. Provide one keyboard-
accessible queue control to display full task IDs for same-time or undated
uploads, including when the matching files fall on separate pages. Make the
same full ID available in the review for comparison. Toggling IDs must use
the loaded summaries and preserve the active review, drafts, filters and page.
Keep the preference through polling and navigation in the current session
and reset it on logout. Check keyboard selection and both viewport sizes.

### Find one task by its complete identifier

Accept either `filename` or `job_id` in the existing read-only search POST.
Require exactly one field. A full task ID selects at most one summary within
the requested state. Retain the existing cursor and limit rules. Accept
trimmed IDs up to 128 characters. Preserve case for opaque historical IDs
and recognize uppercase input for generated lowercase UUIDs.

Advertise this option as `queue_job_id_search`. On supporting servers, the
default search recognizes a full hyphenated UUID, including the complete
label and UUID copied from the review. Other text searches the filename.
Let the operator choose filename for a UUID-shaped filename or
task ID for an opaque historical ID. On filename-only servers, keep the
existing form and requests. Apply a search on submission, use its field and
value during polling and state changes, and keep the active review open.
Verify identical filenames, ambiguous UUID text, a state mismatch, clearing
and retrying, and the draft in the open review on desktop and phone.

## Locating conflicting values in a clinical CSV

For a deterministic CSV import, keep rejecting different literal values or units
for the same visit date, source event and field. Report the allowlisted field
code and the original, one-based file line numbers of the first accepted value
and the first conflicting record. Count the header, comments and blank lines.
Use the existing job error string and localized field labels in the workbench.
The diagnostic contains no patient identity, date, event, units, values or source
text. Historical errors and non-CSV extractions retain their existing messages.
An identical repeated value may still merge, and separate events remain separate.
Verify a blocked upload and a corrected upload through the synthetic workbench.

On a blocked CSV task with a valid conflict diagnostic, provide a button for
each reported physical line. Each action opens the existing source text panel,
scrolls to the matching record and focuses it. Mark both records in context and
provide keyboard access back to the activating button. Preserve the decoded
source text, including all original separators, and the byte-for-byte download.
Use the parser's line numbering, including comments and blank lines. Missing
text, obsolete errors or invalid positions must leave the regular viewer usable.
Opening the viewer and moving between records must produce no task mutation or
network request. Verify a long CSV through the desktop and mobile workbench.

## Read-only publications in Knowledge Q&A

Only a catalog record with an explicit true retrieval flag may be selected as
a single-publication scope. Keep other records searchable. For a read-only
row, show its title and status, offer its registered local reader when present,
and retain its bibliographic export. Reading or exporting a row must preserve
the question and current retrieval scope. A stale single-source handoff must
require an explicit replacement before submitting in any mode. Cover both
registered locator types, absent or malformed locators, the unscoped option
and the synthetic demo. Verify the actual integrated workbench at two widths.

## Prescription completeness export

The quality-review download covers the six rows of the frozen snapshot's visit-completeness table. Reuse its calculation and patient-based suppression. For each field, export the applicable visit definition, status, documented count, eligible count, missing count and percentage to one decimal. Zero eligible visits have zero counts and an undefined percentage. Suppressed rows have four null quantities. Identify the snapshot by its validated content hash and revision, and label the data origin. Exclude drill-down lists, case, visit and patient identifiers, dates and narrative text.

Use the existing JSON download action in the synthetic teaching page. For clinical snapshots, use a local command with verified frozen input, the existing private-output location policy and exclusive creation outside the input package. Both paths use the same aggregate serializer. If symptom counts are suppressed, also suppress the severity row: its eligible count equals the symptom numerator. Verify the table and download against one another at desktop and mobile widths and test private suppression, empty denominators, tampered input and refusal to overwrite an existing file using synthetic fixtures.

## Original uploads for a merged follow-up

A single patient and index visit date can link several uploads to one follow-up.
Keep the existing primary `job_id` and expose a `sources` list on queue reads
and successful edits. Each entry carries the linked job ID and its registered
filename, or null when the filename is unavailable. Return the primary first,
then the remaining distinct IDs in stored order. Resolve filenames in batches.
Use the existing authenticated job detail and original-file routes.

In the Outbox and the patient follow-up panel, one original opens directly.
For multiple originals the user chooses by filename and task ID before opening.
A metadata refresh preserves the active source and local edits. Opening an
original and returning must keep each unsaved card draft. Verify with two
different synthetic uploads, check the downloaded bytes, inspect both screen
widths, and confirm navigation does not save or deliver a message.

## Originating visit date on follow-up cards

The existing obligation is keyed by patient ID and the latest eligible visit
date from the source candidate. Include this stored `index_date` in queue
reads and successful edit receipts. Keep the existing write contract for
scheduling, messages and amendment reasons. Changing the planned date, merging
another original, or completing the obligation preserves the original date.

Display the originating visit date as a labeled, read-only calendar date on
the Outbox and patient follow-up cards. If a response lacks a valid calendar
date, show the missing value explicitly. An updated response at the same
revision can supply the date without replacing a local editor or source
selection. Verify two visits for the same patient scheduled for the same day,
including individual source navigation, rescheduling, and both screen widths.

## Recheck the linked clinical Task before saving pending-send

An operator may restore a locally cancelled arrangement while its linked
clinical Task remains active. Read that exact Task immediately before each
manual pending-send save, outside the SQLite write lock. Recheck the queue
revision before committing the edit. Cancelled or entered-in-error Tasks
reject the transition with HTTP 409. Other known non-actionable states,
including completed, also reject it. An unverifiable Task yields HTTP 503.
Rejection preserves the queue row, its audit and the operator's draft.
An unlinked draft retains its existing validation. Saving a local draft
or cancelling an arrangement continues to work without a clinical read.

The queue GET reports the eligibility of each link using the same rules.
An active, supported Task can enter pending-send. Distinguish a cancelled
Task, other inactive states, unavailable evidence and an unlinked item.
Refresh eligibility even when the queue revision is unchanged. A legacy
response without this information leaves a linked Task unverified. Preserve
in-progress edits and allow the user to refresh and retry explicitly.
Use synthetic clinical and FHIR services, test stale browser state, count
SQLite revisions and audit entries, and verify desktop and phone controls.

## Verify the encounter before recognizing follow-up completion

For a completed visit-based Task, accept only outputs carrying the publisher's
reviewed follow-up purpose. Resolve each distinct local Encounter reference for
this read. Its resource type, ID, finished status and patient reference must
match. Its start day must fall after the single recorded index date and within
both inclusive bounds of the plan window. Exclude the explicit index Encounter.
Use the stated calendar day of a complete offset-qualified Encounter timestamp.
An unreadable, malformed or nonqualifying reference contributes no evidence.
Reuse successful or failed Encounter reads within one task list and retry on
the next read. Pending-send admission checks the current Task status and its
patient and index-visit binding. It does not require a completion output.

Publish valid references in their original order. External completion with no
verified visit keeps the queues from recording a new completion. Display the
uncertainty in the task list, Outbox and patient view. Preserve old completion
audits and distinguish them from currently verified evidence. Verify a normal
reviewed visit, same-patient initial visit, type mismatch, date boundaries,
another patient, missing resources, mixed outputs and repeat reads in isolated
FHIR and workbench instances. Check both screen sizes.

## Preserve existing outputs when a reviewed visit completes a Task

When archiving an eligible follow-up visit, preserve every existing Task
output, including its position, value type, codings and extensions. Append a
reviewed-visit output only when the same purpose and Encounter reference are
absent. An existing matching output may carry its own metadata. Reuse it.
A missing output array is valid. A present non-array value must survive a
failed write for inspection. Keep the existing version-conditional update.
After a conflict, explicit publication retry reads the current Task and
preserves the other writer's changes. Replaying an already completed match
must not add an output or issue a Task update.

Verify the stored resource before and after a normal archive, a pre-existing
match, a version conflict and explicit retry. Confirm the workbench exposes
the reviewed Encounter as the completion evidence; unrelated outputs remain
in the FHIR resource.

## Bind every reviewed visit before archiving dependent records

FHIR conditional create can return an existing Encounter for the event's
business identifier. Validate the returned representation on both creation
and reuse. Require a finished Encounter with a valid local resource ID, the
exact reviewed Patient reference, the expected event identifier in the
publisher's identifier system, and a start day equal to the reviewed date.
Accept a full date or the stated local day of a complete offset-qualified
timestamp. A previously checkpointed visit keeps its local Encounter ID on
retry. Other identifiers and metadata on a matching Encounter are preserved.

Resolve every visit in the frozen review before writing an Observation,
Provenance, field receipt or Task. A mismatch on any visit stops this
attempt and leaves earlier committed receipts and human review decisions
intact. Conditional creation can establish patient or encounter records
during this step. The workbench exposes a recoverable conflict with no
patient or event identifiers in its message. After correction at the source,
the reviewer can explicitly continue the same plan.

Verify an existing match, inconsistent or incomplete returned data, a
conflict on the second visit and a corrected retry using synthetic records.
Check the stored observations, receipts and follow-up status as well as the
response and frozen plan. A successful replay must add no duplicate records.

## Bind follow-up Tasks to their originating patient and visit

When archiving a reviewed visit, a matching Task business identifier is
only a lookup key. Require a local Task for the supported follow-up plan
and its exact FHIR Patient, a single typed index date and index Encounter,
and the expected system-qualified follow-up identifier. Resolve the
Patient's business identifier and the finished index Encounter on the same
patient and local day. Accept distinct examinations of that patient on
that day sharing the original plan. Keep the established window check.

Reject an inconsistent existing Task before field publication. Recheck the
actual resource returned during final lookup or conditional creation. A
late conflict can retain field receipts, but cannot establish a Task link.
Explicit retry continues the same frozen plan after source correction.
Never complete a previous obligation from an inconsistent Task binding.

Compare each historical queue card's patient and index date with the
verified Task before allowing pending-send, applying remote completion or
cancellation, or displaying verified visit evidence. Distinguish a confirmed
mismatch (409) from an unavailable source (503). Refresh eligibility even
when the queue revision is unchanged. Preserve manual drafts, cancellation
and recorded audits. Reuse reads within one task list; recheck on a new
read or edit. Exercise normal same-day sharing, an unrelated or misdated
index event, late conditional-create conflicts, recovery and old links with
synthetic clinical resources in the HTTP workbench and both browser sizes.

## Manually correct a historical Outbox Task link

On a noncompleted card with a confirmed mismatched link, a reviewer can
request a read-only preview. Resolve the current Task and search for the
system-qualified follow-up identifier derived from the card's patient and
index day. Offer one unambiguously verified replacement with a valid
window and version. Display the patient, index day, old and new Task IDs
and proposed window. A missing, ambiguous, unavailable, or already-claimed
replacement cannot be installed. An ordinary queue edit still excludes
Task IDs. Opening the preview performs no write.

GET /api/outbox/{item_id}/relink returns revision, patient_id, index_date,
old_task_id, new_task_id, task_status, task_version, window_start and window_end.
POST to the same route accepts revision, old_task_id, new_task_id,
task_version and an operator reason. The authenticated session supplies
the actor. Re-read the clinical records outside the SQLite write lock,
then compare the local revision, previous link and target ownership under
the lock. A single transaction changes the local pointer, synchronizes the
clinical window and appends one audit event with actor, reason and both
IDs. Preserve the local status, planned date, message, source uploads,
published receipts and all FHIR resources. A closed target can retain its
historical link, and ordinary clinical synchronization can later reflect
its status. An entered-in-error target is ineligible. Return the saved
card even if its immediate clinical-status readback is unavailable.
Replaying the identical successful
submission must not append a second audit entry. Reject stale, unsupported
or ambiguous attempts without changing the stored card.

Verify same-patient/different-day and different-patient historical links,
an occupied or ambiguous target, changes between preview and commit, an
identical retry, a competing edit and recovery after an unavailable
authority. Exercise normal browser controls at desktop and phone widths,
including review and cancellation before submission. Retain ordinary
unsaved queue edits and ignore obsolete responses after navigation.

## Task link correction history

An authenticated reviewer can open a follow-up card's task link corrections
on demand, including for a completed card. GET /api/outbox/{item_id}/history
returns {item_id, corrections}. Each correction exposes only revision, at,
actor, reason, old_task_id and new_task_id from committed task_relinked
events for that card, newest revision first. The queue list advertises
support with task_link_history=true. An existing card without a
correction returns an empty list and an unknown card returns 404. The handler
reads local audit data only. The panel shows
loading, empty and retry states, preserves unsaved form edits, and discards
responses for closed or replaced cards. Verify authorization, card isolation,
ordering, safe text rendering and desktop/mobile interaction with invented
records.

## Design references

- [Zotero data formats](https://github.com/zotero/zotero-docs/blob/main/content/dev/data_formats.md) and its [RIS translator](https://github.com/zotero/translators/blob/c7551c1a4d5b9623273119c7fbadf8735731dc92/RIS.js) for exchange of bibliographic metadata.
- [MedCATtrainer annotation guide](https://github.com/CogStack/MedCATtrainer/blob/8934b1c7a3452bb855315c3b3b0a48f4ab16ef15/docs/annotator_guide.md) for status-aware navigation in a clinical review task. [Label Studio](https://github.com/HumanSignal/label-studio/blob/develop/docs/source/guide/labeling.md) also illustrates keeping the active review queue aligned with the user's selection.
- [OHDSI Data Quality Dashboard completeness query](https://github.com/OHDSI/DataQualityDashboard/blob/321dc449ce201e2dfd446595ff6d8c16fc78f4d1/inst/sql/sql_server/field_concept_record_completeness.sql) for reporting the numerator and denominator of an eligible population together. The local workbench defines these measures for prescription visits.
