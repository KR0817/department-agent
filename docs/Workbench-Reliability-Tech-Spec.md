# Workbench reliability update

## Scope and acceptance

1. Local clinical alert review. Limit negation, history and other-person modifiers to the relevant critical-report statement. Preserve conservative handling of ambiguous context, later corrections and existing exceptions. The detail must identify the supporting statement within the unchanged source quote. Verify the five synthetic cases in the November review and run the existing patient attention suite.
2. Expert retrieval. Filter permission, identity, provenance and topic before ranking. Consider up to eight eligible candidates locally. Deliver at most three complete distinct passages within the existing 2,600-character expert budget. A short fourth candidate must fill a gap. Report local selection counts without exposing excluded text. Other consultation contracts retain their current defaults.
3. Expert interruption. Persist account-scoped role state and returned reports locally. On restart disclose interrupted or uncertain requests and allow the same account to inspect completed work without replay. Never infer delivery or automatically retry a paid request. Test interrupted parallel roles, account boundaries and the UI entry point with synthetic transports.
4. Prescription cohort comparison. Use two documented inclusion rules on one authorized snapshot. Display mutually exclusive patient counts and frequency numerators and denominators, applying existing small-cell disclosure rules. Duplicate lines must not count a patient twice. Page and export must be reproducible.
5. Formula lookup. Expose source/version identity in the knowledge page. Preserve distinct source records for the same name, keep modified formulas distinct and show the provenance of composition claims. Use verifiable sources, synthetic regression examples and existing source readers.

Run isolated module, integration and responsive UI checks. Use only synthetic clinical/prescription records and authorized local literature. Model transport tests use fixtures. Any live inference uses Kimi 3.1 exclusively.

### Read a saved expert role receipt

The history detail uses its existing account-scoped, source-checked response.
Display each recorded role's start offset relative to collaboration start
and elapsed seconds independently, accepting finite nonnegative numbers
including zero. Map saved provider failures and output-validation errors
with the same labels used for current results. Keep an unknown delivery
explicit when a timeout was recorded. A pending role has no call to time.
Older snapshots may omit either time or the receipt itself. Preserve their
available reports, evidence links and original JSON. Reading or downloading
must not retry a call. Verify mobile and desktop with synthetic completed,
rate-limited, timed-out, pending and incomplete historical records.

### Reopen a receipt against the original source

Through the authenticated expert-history detail route, exercise the real
source-byte and passage checks against a temporary local original and an
on-disk permission list. The owner can read the saved record, open its
source and download the displayed JSON when the original and approved
passage agree. Changing the original while its index metadata is unchanged,
or withdrawing the passage from the all-Kimi permission list, must make the
next detail request return HTTP 409 with `historical_source_changed`.
The response must omit the saved report, quotation and original-file path.
The history list stays available. Restoring the verified input recovers the
same saved record. Another account receives HTTP 404 for that record.
Reading history must never dispatch a model request. Verify the signed-in
UI drops its previous detail and download action when reopening fails.

### Locate a saved claim from a synthesis or pharmacy concern

In a source-checked expert history record, show the synthesis's saved
`selected_claim_ids` in order and each pharmacy concern's own `claim_ids`
next to that concern. Resolve an ID only within the selected record. A
keyboard-accessible control must focus and scroll to the matching claim
without changing the Knowledge route or issuing a request. Show the claim
text and recorded basis at the destination, retaining the bound quotation
and original link. Only a recorded exact match supports a verbatim-match
label. A model-knowledge claim keeps its own basis.

Older records can have missing lists or missing or ambiguous targets. Omit
empty groups and retain unresolvable IDs as plain text. Opening another
record must resolve IDs against its own claims. Verify the same links in
the live result, history and saved JSON, and exercise desktop, phone and
keyboard navigation with a source-checked synthetic record.

### Recheck the current saved record after a source conflict

When an authenticated expert-history detail returns HTTP 409 with
`historical_source_changed`, offer a manual recheck next to its explanation,
including when the history list contains only that record. Each activation
reads the same detail once through its existing GET route. Keep the report,
source links and download control out of the panel during the request and
while a conflict persists. Restoring the original and its required permission
allows the same saved response and download to be read again.

Keep the list and Knowledge route in place. Ignore detached controls and
late results after a newer selection or view change. Keep keyboard focus
with the recheck result when the user remains there, and preserve focus
when the operator moves elsewhere during the read. Other errors retain
their existing handling. Verify continuing conflict, recovery and request
counts with a synthetic original and a temporary permission file.

### Refresh a running expert history checkpoint

A history detail can advance while the list still shows its previous status.
Read the selected job through its existing account-scoped, source-checked
history GET. Offer a manual refresh in a running detail. On a successful
detail read, update that job's list status, detail, role reports, timings and
download from the same snapshot. Preserve the list and the other rows.
Only an explicit activation reads again. Each refresh requires one detail GET.

Clear the previous export and report while checking the new snapshot. Retain
the existing 409 source recheck. Ignore detached actions and late responses
after a new selection or navigation. Keep keyboard focus with a refresh when
the user stays there. Use the next refresh button for an ongoing job and the
detail heading for a terminal job. Verify progress followed by completion,
another record selected mid-read, JSON identity and zero model or write calls.
Check both desktop and phone widths with synthetic saved checkpoints.
## Administrator export preparation and feedback

POST /api/admin/export/{kind}/prepare prepares one verified SQLite or ZIP
artifact and returns JSON with an opaque export_id. Supported kinds are
database and archive. GET /api/admin/export/prepared/{export_id} streams
the exact prepared file under its existing filename. Bind the handle to
the requesting administrator and session, give it a bounded lifetime, and
retain the authenticated and same-origin request checks. The download does
not create another snapshot or another export audit entry. The existing
direct GET routes continue to serve their callers.

Advertise the new workflow with prepared_exports=true in authenticated
GET /api/status, including when the clinical overview is unavailable.
On an older server keep the two existing native download links.
On a supporting server show each format's preparation state and specific
failure at its control. An explicit retry creates one new attempt. Discard
late results after navigation or sign-out. Keep successful files in the
browser's native download path. Verify both formats, failure and repair,
duplicate activation, stale results, old-server rendering and two widths.
Stage the SQLite and ZIP artifacts in a private directory per request.
Publish the directory only after successful validation and archive creation.
Consecutive clinical-service and source-integrity failures must leave no
new published directory or successful export audit entry.

### Verify the files delivered in the ZIP

Build each manifest entry by streaming the completed ZIP member. For an
uploaded original, compare the member digest to the one recorded at intake
in the exported SQLite snapshot. Read each original path once. Preserve
member names, compression, file metadata, and the existing manifest format.
Both the direct download and the preparation endpoint must reject a mismatch
before publishing an export, issuing a download handle or recording success.
Check a deliberately inconsistent synthetic archive fixture, a healthy retry,
and the file delivered by the administrator's normal browser control.

### Download the original from the clinical review queue

Verify the exact bytes returned by GET /api/jobs/{job}/source against the
upload SHA-256 in the job record. Keep the authentication boundary, original
filename, and existing upload size limit. Missing originals return 404 and
changed originals return 409 without attachment bytes. The job detail and
source comparison dialog must keep the clinician in place on failure and
allow a retry after restoration. The client should also check the original
against the job digest when connected to an older backend. Suppress stale
downloads after a job change, dialog closure or sign-out. Verify the direct
route, both controls, equal-length differing files, missing files and healthy
retries, including the normal browser workflow at desktop and phone widths.

### Bind source locations and page previews to the uploaded original

Verify the stored original on each source-map and page-image request,
including cache hits. Build derived evidence from the exact verified bytes.
Keep bounded caching and preserve the upload size limit, page numbering and
existing OCR and text fallbacks. A missing original returns 404 and a digest
mismatch returns 409, using the same details as the original download. A
successful map advertises source_verified=true and the existing source_sha.
The verified image response includes X-Source-SHA256 with the upload digest.

When a field or page is selected, clear evidence from the previous selection.
On an integrity error clear the current quote, page and overlays, explain the
problem and allow a retry for the selected field without changing review
inputs. Preserve working older servers with a clearly identified legacy
preview and the existing verified original download. Guard late replies
after changing the page, field, job or session, or closing the dialog.
Verify cold and warm lookup, both original fault states, restoration and the
actual comparison dialog at desktop and mobile widths using synthetic data.
