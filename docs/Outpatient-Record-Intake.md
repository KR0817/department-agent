# Outpatient record intake

The assistant intake entry accepts one UTF-8/GB18030 TXT, PNG, or JPEG and uses
local text extraction or OCR. Clinical text never leaves the local process.
Keep the original file, extracted text and initial suggested values. Populate
visit_time, location, chief_complaint, present_illness, past_history,
family_history, medications, other_symptoms and tongue_pulse. Preserve source
wording and explicit negatives. Missing or ambiguous information stays blank for
review. Keep the previous manual supplementation workflow reachable.

## API and persistence

- Selecting a supported file immediately starts local recognition. POST
  /api/outpatient-records/recognize requires only the multipart file. Plain files
  need no fixture marker or attestation in either document mode.
  It returns {id, filename, method, text, fields, patient_id, name}. The last
  two properties are source identity hints and can be empty. A preview belongs
  to the signed-in actor. Keep the size and format limits. The public demo is
  for invented examples. A preview creates no registry entry.
- POST /api/outpatient-records/{id}/confirm accepts {patient_id, name,
  create_patient, fields}. Display all nine fields and the target patient before
  this explicit review action. Check source identity where present. A unique
  existing patient ID is sufficient to propose the match; never silently link on
  name alone. When the source omits identity, allow explicit selection of an
  existing registry record. For first visits allow explicit registration by ID
  and name in the same transaction. Require a valid visit date and clinical
  content. Do not use upload time as the visit date.
- Confirmation atomically links the reviewed note and provenance to the patient
  registry and returns {id,patient_id}. A repeated confirmation cannot duplicate
  the note or reassign the source to another patient. Expose the reviewed note
  in outpatient_records on GET /api/patient-registry/{patient_id}, including id,
  filename, method and fields. Retain the original via the authenticated
  GET /api/outpatient-records/{id}/source endpoint. Preserve existing follow-up
  plans and human-reviewed facts. Show reviewed note dates in the patient list
  and as dated entries in the follow-up timeline, linking each entry to its
  specific outpatient note.

## Acceptance

Exercise real TXT and local image OCR, editable review, unique patient binding,
first registration, existing patient update, duplicate/conflicting confirmations,
and source recovery from the reopened patient record. Verify identity conflicts,
missing information, invalid files and unreadable images. In the demo, verify
unmarked invented TXT and images and a retry after failure. Inspect desktop
and mobile layouts with invented records.

## Open the visit just filed

The confirmation link must open the returned note ID within the returned
patient's record, including a historical visit filed after a newer one.
Use the same address for an outpatient timeline selection. Refresh and browser
history must restore the addressed visit. A plain patient link continues to
open the latest visit. Display the recorded reviewer and archive timestamp
separately from the visit time when available. For an unavailable or
mismatched note, show a message in that patient's chart and keep the other
visits collapsed.
Reuse the authenticated patient detail and original attachment endpoints.
Verify reviewed fields and the downloaded original for two distinct visits
on desktop and mobile, using an isolated synthetic registry.

## Recover an original download

In a filing preview or an archived visit, fetch the selected original through
its authenticated attachment route. Pass only a complete binary response to
the browser under the recorded filename. While the request is pending, accept
one activation. If the service or transfer fails, show feedback and a manual
retry beside the original file, retaining the visit and any edits. A late
response must not start a download after the originating view has closed.
Verify a failed transfer and retry, original bytes, navigation during a pending
read and desktop and mobile layouts with an isolated synthetic record.

## Verify stored originals before download and filing

The upload digest is the SHA-256 of the original bytes. Before returning a
preview or archived attachment, recompute that digest on the exact bytes to
be served. For a filed visit also verify the binding to the digest recorded
on the note. Perform the same check inside the confirmation transaction
before first registration, filing, or returning a successful replay.
An authorized read or confirmation with missing or inconsistent source data
returns HTTP 503 with JSON detail `Outpatient original failed integrity check`.
Keep the existing access checks and 404 for unknown or unshared previews.
Keep reviewed visit fields available independently. Retain pending review
edits on failure and support an explicit retry after source restoration.
Verify with same-length different bytes, a healthy control and restored bytes
in an isolated registry.

## Verify originals in backups and administrator exports

Check the uploaded digest against every stored outpatient original. Verify
that each preview has a source and that each filed note refers to its preview
and the same digest. Apply both checks to the SQLite copy before either
administrator download is offered or a successful export is audited.
Discard temporary export files if these checks fail.

The offline synthetic recovery commands must apply the same checks before
creating a backup, validating an existing snapshot, or restoring to a fresh
destination. Keep the v1 manifest format and support historical snapshots
that predate all outpatient tables. Report failures without document contents
or patient identifiers. Verify healthy and inconsistent synthetic fixtures
through the administrator endpoints and the recovery CLI.
