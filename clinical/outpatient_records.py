"""Source-bound outpatient notes in the existing local patient registry."""
import datetime as dt
import hashlib
import json
import re
import uuid

import outpatient_extract
import patient_registry
from patient_registry import RegistryError


def initialize(con):
    con.execute('''CREATE TABLE IF NOT EXISTS outpatient_sources (
        sha TEXT PRIMARY KEY, content BLOB NOT NULL)''')
    con.execute('''CREATE TABLE IF NOT EXISTS outpatient_previews (
        id TEXT PRIMARY KEY, sha TEXT NOT NULL, actor TEXT NOT NULL, filename TEXT NOT NULL,
        method TEXT NOT NULL, source_text TEXT NOT NULL, suggested TEXT NOT NULL,
        source_patient TEXT NOT NULL, source_name TEXT NOT NULL, UNIQUE(sha,actor))''')
    con.execute('''CREATE TABLE IF NOT EXISTS outpatient_notes (
        sha TEXT PRIMARY KEY, preview_id TEXT UNIQUE NOT NULL, patient_id TEXT NOT NULL,
        patient_name TEXT NOT NULL, visit_time TEXT NOT NULL, fields TEXT NOT NULL,
        reviewer TEXT NOT NULL, confirmed_at TEXT NOT NULL)''')
    con.execute('CREATE INDEX IF NOT EXISTS outpatient_patient_time ON outpatient_notes(patient_id,visit_time)')


def save_preview(con, content, filename, recognized, actor):
    sha = hashlib.sha256(content).hexdigest()
    con.execute('INSERT INTO outpatient_sources VALUES(?,?) ON CONFLICT(sha) DO NOTHING', (sha, content))
    con.execute('''INSERT INTO outpatient_previews VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(sha,actor) DO NOTHING''',
                (str(uuid.uuid4()), sha, actor, filename, recognized['method'], recognized['text'],
                 json.dumps(recognized['fields']), recognized['patient_id'] or '', recognized['name'] or ''))
    row = con.execute('SELECT * FROM outpatient_previews WHERE sha=? AND actor=?', (sha, actor)).fetchone()
    return {'id': row['id'], 'filename': row['filename'], 'method': row['method'], 'text': row['source_text'],
            'fields': json.loads(row['suggested']), 'patient_id': row['source_patient'], 'name': row['source_name']}


def review_fields(values):
    if set(values) != set(outpatient_extract.FIELDS) or any(
            not isinstance(v, str) or len(v) > 18000 for v in values.values()) or sum(map(len, values.values())) > 36000:
        raise RegistryError(422, 'Invalid outpatient fields')
    fields = {key: values[key].strip() for key in outpatient_extract.FIELDS}
    timestamp = fields['visit_time']
    try:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?', timestamp):
            raise ValueError
        dt.datetime.fromisoformat(timestamp)
    except ValueError:
        raise RegistryError(422, 'A valid visit date or time is required') from None
    fields['visit_time'] = timestamp.replace('T', ' ')
    if not any(value for key, value in fields.items() if key not in ('visit_time', 'location')):
        raise RegistryError(422, 'At least one clinical field is required')
    return fields


def validate_upload_target(con, sha, patient):
    if patient is not None:
        note = con.execute('SELECT patient_id,patient_name AS name FROM outpatient_notes WHERE sha=?', (sha,)).fetchone()
        if note and (note['patient_id'] != patient['patient_id'] or note['name'] != patient['name']):
            raise RegistryError(409, 'Outpatient document identity conflicts with the selected patient')


def confirm(con, preview_id, payload, actor, archived):
    # Caller holds BEGIN IMMEDIATE: identity, duplicate check, first registration,
    # note and audit all observe the same write transaction.
    row = con.execute('SELECT * FROM outpatient_previews WHERE id=? AND actor=?', (preview_id, actor)).fetchone()
    if not row:
        raise RegistryError(404, 'Outpatient preview not found')
    patient = patient_registry.normalize(payload)
    identity, name = patient['patient_id'], patient['name']
    if ((row['source_patient'] and row['source_patient'] != identity) or
            (row['source_name'] and row['source_name'] != name)):
        raise RegistryError(409, 'Outpatient document identity conflicts with the selected patient')
    # A document can also enter through the older clinical upload workspace.
    job = con.execute('SELECT id,candidate FROM jobs WHERE sha=?', (row['sha'],)).fetchone()
    if job and (job['candidate'] or patient_registry.context(con, job['id'])):
        patient_registry.duplicate(con, job, patient)
    fields = review_fields(payload['fields'])
    previous = con.execute('SELECT * FROM outpatient_notes WHERE sha=?', (row['sha'],)).fetchone()
    if previous and (previous['patient_id'] != identity or previous['patient_name'] != name or
                     json.loads(previous['fields']) != fields):
        raise RegistryError(409, 'Outpatient source already confirmed with different details')
    # A replay can return the original reviewer's note ID. Verify the source
    # that the receipt will open, inside this same confirmation transaction.
    receipt_id = previous['preview_id'] if previous else preview_id
    original(con, receipt_id, actor)
    if previous:
        return {'id': receipt_id, 'patient_id': identity}

    try:
        registered = patient_registry.lookup(con, archived, identity)
    except RegistryError as exc:
        if exc.status != 404:
            raise
        if not payload['create_patient']:
            raise RegistryError(422, 'Select an existing patient or confirm registration') from None
        registered = patient_registry.register(con, archived, patient, actor)['patient']
        con.execute('INSERT INTO audit(at,job,event,detail) VALUES(?,?,?,?)',
                    (registered['created_at'], '', 'patient_registered', json.dumps({'actor': actor, 'patient_id': identity})))
    if registered['name'] != name:
        raise RegistryError(409, 'Outpatient document identity conflicts with the selected patient')
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    con.execute('INSERT INTO outpatient_notes VALUES(?,?,?,?,?,?,?,?)',
                (row['sha'], row['id'], identity, name, fields['visit_time'], json.dumps(fields), actor, now))
    con.execute('INSERT INTO audit(at,job,event,detail) VALUES(?,?,?,?)',
                (now, row['id'], 'outpatient_record_confirmed', json.dumps({'actor': actor, 'patient_id': identity})))
    return {'id': row['id'], 'patient_id': identity}


def records(con, patient_id):
    rows = con.execute('''SELECT p.id,p.filename,p.method,n.fields,n.confirmed_at,n.reviewer
                          FROM outpatient_notes n JOIN outpatient_previews p ON p.id=n.preview_id
                          WHERE n.patient_id=? ORDER BY n.visit_time DESC,n.confirmed_at DESC''', (patient_id,))
    return [{**dict(row), 'fields': json.loads(row['fields'])} for row in rows]


def summary(con):
    return {row['patient_id']: (row['total'], row['latest']) for row in con.execute(
        '''SELECT patient_id, COUNT(*) AS total, MAX(visit_time) AS latest FROM outpatient_notes GROUP BY patient_id''')}


def timeline_events(con, patient_id):
    rows = con.execute('''SELECT preview_id AS id,substr(visit_time,1,10) AS date,visit_time,
                                 json_extract(fields,'$.location') AS location,
                                 json_extract(fields,'$.chief_complaint') AS chief_complaint
                          FROM outpatient_notes WHERE patient_id=?''', (patient_id,))
    return [{'kind': 'outpatient', **dict(row)} for row in rows]


def original(con, preview_id, actor):
    row = con.execute('''SELECT p.filename,p.sha,s.content,
                                (n.preview_id IS NULL OR n.sha IS p.sha) AS binding_intact
                         FROM outpatient_previews p
                         LEFT JOIN outpatient_sources s ON s.sha=p.sha
                         LEFT JOIN outpatient_notes n ON n.preview_id=p.id
                         WHERE p.id=? AND (p.actor=? OR n.preview_id IS NOT NULL)''', (preview_id, actor)).fetchone()
    if not row:
        raise RegistryError(404, 'Outpatient source not found')
    if (not row['binding_intact'] or not isinstance(row['content'], bytes) or
            hashlib.sha256(row['content']).hexdigest() != row['sha']):
        raise RegistryError(503, 'Outpatient original failed integrity check')
    return row
