"""Durable follow-up drafts and pending items; this module never sends messages."""
import contextlib
import datetime as dt
import hashlib
import json
import pathlib
import re
import sqlite3

DATABASE = pathlib.Path('jobs.sqlite')
PUBLIC_FIELDS = ('id', 'patient_id', 'name', 'job_id', 'task_id', 'status', 'index_date', 'due_date',
                 'window_start', 'window_end', 'message', 'revision', 'updated_at')
DEFAULT_MESSAGE = '\u60a8\u597d\uff0c\u8bf7\u8054\u7cfb\u79d1\u5ba4\u786e\u8ba4\u672c\u6b21\u968f\u8bbf\u5b89\u6392\u3002'


class OutboxError(ValueError):
    """A safe error that the HTTP layer may expose with its status code."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def initialize(database_path='jobs.sqlite'):
    """Add only the outbox tables to an existing or fresh business database."""
    global DATABASE
    DATABASE = pathlib.Path(database_path)
    with _db(write=True) as con:
        con.execute('''CREATE TABLE IF NOT EXISTS followup_outbox (
            id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, name TEXT NOT NULL,
            index_date TEXT NOT NULL, job_id TEXT NOT NULL, job_ids TEXT NOT NULL,
            task_id TEXT UNIQUE, status TEXT NOT NULL
                CHECK(status IN ('draft','pending_send','completed','cancelled')),
            due_date TEXT NOT NULL, window_start TEXT, window_end TEXT,
            message TEXT NOT NULL, due_edited INTEGER NOT NULL DEFAULT 0,
            revision INTEGER NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(patient_id,index_date))''')
        con.execute('''CREATE TABLE IF NOT EXISTS outbox_audit (
            id INTEGER PRIMARY KEY, at TEXT NOT NULL, outbox_id TEXT NOT NULL,
            revision INTEGER NOT NULL, actor TEXT NOT NULL, event TEXT NOT NULL,
            detail TEXT NOT NULL)''')


@contextlib.contextmanager
def _db(write=False):
    con = sqlite3.connect(DATABASE, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        if write:
            con.execute('BEGIN IMMEDIATE')
        with con:
            yield con
    finally:
        con.close()


def _text(value, label, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or '\x00' in value:
        raise OutboxError(422, label + ' is missing or invalid')
    return value.strip()


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise OutboxError(422, 'Date must use YYYY-MM-DD')
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise OutboxError(422, 'Date is invalid') from exc


def _candidate(candidate):
    if not isinstance(candidate, dict):
        raise OutboxError(422, 'Candidate is invalid')
    patient = _text(candidate.get('patient_id'), 'Patient identifier', 64)
    name = _text(candidate.get('name'), 'Patient name', 120)
    visits = candidate.get('visits')
    if not isinstance(visits, list):
        raise OutboxError(422, 'Candidate visits are invalid')
    dates = []
    for visit in visits:
        if not isinstance(visit, dict) or not isinstance(visit.get('facts'), list):
            raise OutboxError(422, 'Candidate visit is invalid')
        day = _date(visit.get('date'))
        if any(isinstance(fact, dict) and not fact.get('correction_of') for fact in visit['facts']):
            dates.append(day)
    return (patient, name, max(dates).isoformat()) if dates else None


def _public(row):
    item = {key: row[key] for key in PUBLIC_FIELDS}
    try:
        linked = json.loads(row['job_ids'])
    except (TypeError, ValueError):
        linked = []
    ids = [row['job_id']]
    if isinstance(linked, list):
        ids.extend(job for job in linked if isinstance(job, str) and job.strip())
    item['sources'] = [{'job_id': job, 'filename': None} for job in dict.fromkeys(ids)]
    return item


def _audit(con, row, actor, action, detail):
    con.execute('INSERT INTO outbox_audit(at,outbox_id,revision,actor,event,detail) VALUES(?,?,?,?,?,?)',
                (row['updated_at'], row['id'], row['revision'], actor, action,
                 json.dumps(detail, ensure_ascii=False, sort_keys=True)))


def _save(con, row, actor, action, detail, new=False):
    row['revision'] = 1 if new else row['revision'] + 1
    row['updated_at'] = dt.datetime.now(dt.timezone.utc).isoformat()
    if new:
        keys = tuple(row)
        con.execute('INSERT INTO followup_outbox(' + ','.join(keys) + ') VALUES(' + ','.join('?' for _ in keys) + ')',
                    [row[key] for key in keys])
    else:
        con.execute('''UPDATE followup_outbox SET job_ids=?,task_id=?,status=?,due_date=?,
                    window_start=?,window_end=?,message=?,due_edited=?,revision=?,updated_at=? WHERE id=?''',
                    [row[key] for key in ('job_ids', 'task_id', 'status', 'due_date', 'window_start',
                     'window_end', 'message', 'due_edited', 'revision', 'updated_at', 'id')])
    _audit(con, row, actor, action, detail)


def _draft(con, job_id, candidate, followup_days=90):
    patient, name, index_date = candidate
    prior = con.execute('SELECT * FROM followup_outbox WHERE patient_id=? AND index_date=?',
                        (patient, index_date)).fetchone()
    if prior:
        row = dict(prior)
        if row['name'] != name:
            raise OutboxError(409, 'Patient identifier has a different name; identity review required')
        jobs = json.loads(row['job_ids'])
        if job_id not in jobs:
            row['job_ids'] = json.dumps(sorted([*jobs, job_id]))
            _save(con, row, 'system:extraction', 'source_linked', {'job_id': job_id})
        return row
    try:
        due = _date(index_date) + dt.timedelta(days=followup_days)
    except OverflowError as exc:
        raise OutboxError(422, 'Follow-up date is outside the supported range') from exc
    row = {'id': hashlib.sha256((patient + '\x00' + index_date).encode()).hexdigest()[:32],
           'patient_id': patient, 'name': name, 'index_date': index_date, 'job_id': job_id,
           'job_ids': json.dumps([job_id]), 'task_id': None, 'status': 'draft',
           'due_date': due.isoformat(), 'window_start': None, 'window_end': None,
           'message': DEFAULT_MESSAGE, 'due_edited': 0}
    _save(con, row, 'system:extraction', 'draft_created', {'job_id': job_id}, new=True)
    return row


def candidate_ready(job_id, candidate, followup_days=90):
    """Create one draft per patient and latest eligible visit date, retaining sources."""
    job_id = _text(job_id, 'Job identifier', 128)
    if type(followup_days) is not int or not 1 <= followup_days <= 730:
        raise OutboxError(422, 'Follow-up interval must be 1-730 days')
    selected = _candidate(candidate)
    if not selected:
        return None
    with _db(write=True) as con:
        return _public(_draft(con, job_id, selected, followup_days))


def publication_ready(job_id, candidate, receipt, *, read_task=None):
    """Link a successful clinical Task once; retries preserve edits and cancellation."""
    job_id = _text(job_id, 'Job identifier', 128)
    selected = _candidate(candidate)
    if not isinstance(receipt, dict):
        raise OutboxError(422, 'Publication receipt is invalid')
    if not selected or not receipt.get('task'):
        return None
    task = receipt['task']
    if not isinstance(task, str) or not re.fullmatch(r'[A-Za-z0-9.-]{1,64}', task):
        raise OutboxError(422, 'Clinical Task identifier is invalid')
    start, end = (_date(receipt.get(key)) for key in ('window_start', 'window_end'))
    if start > end:
        raise OutboxError(422, 'Clinical Task window is reversed')
    expected = {'task_id': task, 'patient_id': selected[0], 'index_date': selected[2]}
    find_link = '''SELECT task_id FROM followup_outbox WHERE task_id=?
                   OR (patient_id=? AND index_date=? AND task_id IS NOT NULL)'''
    link_args = (task, selected[0], selected[2])
    binding = 'unverified'
    if read_task is not None:
        with _db() as con:
            assigned = con.execute(find_link, link_args).fetchone()
        if not assigned:
            authority = _read_task(read_task, task)
            binding = task_binding(expected, authority)
            patient = receipt.get('patient')
            if binding == 'verified' and patient is not None:
                if not isinstance(patient, str) or not patient or not authority.get('patient'):
                    binding = 'unverified'
                elif authority['patient'] != 'Patient/' + patient:
                    binding = 'mismatch'
    with _db(write=True) as con:
        if read_task is not None:
            current = con.execute('SELECT * FROM followup_outbox WHERE patient_id=? AND index_date=?',
                                  (selected[0], selected[2])).fetchone()
            if current and current['task_id'] and current['task_id'] != task:
                item = _public(current)
                if any(source['job_id'] == job_id for source in item['sources']) and con.execute(
                        """SELECT 1 FROM outbox_audit WHERE outbox_id=? AND event='task_relinked'
                           AND json_extract(detail,'$.old_task_id')=? LIMIT 1""", (item['id'], task)).fetchone():
                    return item
        linked = con.execute('SELECT patient_id,index_date FROM followup_outbox WHERE task_id=?', (task,)).fetchone()
        if linked and (linked['patient_id'], linked['index_date']) != (selected[0], selected[2]):
            raise OutboxError(409, 'Clinical Task already belongs to another follow-up obligation')
        if read_task is not None and not linked:
            if con.execute(find_link, link_args).fetchone():
                raise OutboxError(409, 'Follow-up obligation is already linked to a different clinical Task')
            _require_verified(binding)
        row = _draft(con, job_id, selected)
        if row['task_id'] and row['task_id'] != task:
            raise OutboxError(409, 'Follow-up obligation is already linked to a different clinical Task')
        if row['task_id']:
            if (row['window_start'], row['window_end']) != (start.isoformat(), end.isoformat()):
                raise OutboxError(409, 'Clinical Task window changed; explicit reconciliation required')
            return _public(row)
        row.update(task_id=task, window_start=start.isoformat(), window_end=end.isoformat())
        if not row['due_edited']:
            row['due_date'] = (start + (end - start) // 2).isoformat()
        if row['status'] == 'draft':
            row['status'] = 'pending_send'
        _save(con, row, 'system:clinical', 'task_linked', {'job_id': job_id, 'task_id': task})
        return _public(row)


def rows():
    """Return the declared public queue fields, never authentication or source text."""
    with _db() as con:
        return [_public(row) for row in con.execute('SELECT * FROM followup_outbox ORDER BY due_date,id')]


def task_binding(item, task):
    """Compare the verified clinical identity with this local patient's dated obligation."""
    if not item['task_id'] or not isinstance(task, dict) or task.get('id') != item['task_id']:
        return 'unverified'
    binding = task.get('binding')
    if not isinstance(binding, dict):
        return 'unverified'
    if binding.get('status') == 'mismatch':
        return 'mismatch'
    if binding.get('status') != 'verified' or not binding.get('patient_id') or not binding.get('index_date'):
        return 'unverified'
    if (binding['patient_id'], binding['index_date']) != (item['patient_id'], item['index_date']):
        return 'mismatch'
    return 'verified'


def _read_task(read_task, task_id):
    try:
        return read_task(task_id) if read_task else None
    except Exception:
        return None


def _require_verified(binding):
    if binding == 'mismatch':
        raise OutboxError(409, 'Clinical follow-up Task does not match this patient and index visit')
    if binding != 'verified':
        raise OutboxError(503, 'Clinical follow-up Task could not be verified')


def pending_send_gate(item, task):
    if not item['task_id']:
        return 'unlinked'
    binding = task_binding(item, task)
    if binding != 'verified':
        return binding
    state = task.get('status')
    if state in ('cancelled', 'entered-in-error'):
        return 'cancelled'
    if state in ('completed', 'failed', 'rejected', 'on-hold', 'draft'):
        return 'inactive'
    if state in ('requested', 'received', 'accepted', 'ready', 'in-progress') and task.get('completion_mode') == 'reviewed-visit-only':
        return 'open'
    return 'unverified'


def _row(con, item_id):
    row = con.execute('SELECT * FROM followup_outbox WHERE id=?', (item_id,)).fetchone()
    if not row:
        raise OutboxError(404, 'Follow-up item not found')
    return dict(row)


def _editable_row(con, item_id, revision):
    row = _row(con, item_id)
    if row['revision'] != revision:
        raise OutboxError(409, 'Follow-up item changed; reload before editing')
    if row['status'] == 'completed':
        raise OutboxError(409, 'Completed follow-up items are read-only')
    return row


def _valid_task_id(value):
    return isinstance(value, str) and value not in ('.', '..') and re.fullmatch(r'[A-Za-z0-9.-]{1,64}', value) is not None


def _replacement(row, read_task, find_tasks):
    if row['status'] == 'completed':
        raise OutboxError(409, 'Completed follow-up items are read-only')
    if not row['task_id']:
        raise OutboxError(409, 'Only a confirmed mismatched Task link can be corrected')
    old_binding = task_binding(row, _read_task(read_task, row['task_id']))
    if old_binding == 'unverified':
        _require_verified(old_binding)
    if old_binding != 'mismatch':
        raise OutboxError(409, 'Only a confirmed mismatched Task link can be corrected')
    try:
        matches = find_tasks(row['patient_id'], row['index_date'])
    except Exception:
        matches = None
    if not isinstance(matches, list):
        raise OutboxError(503, 'Clinical follow-up Task could not be verified')
    if len(matches) != 1:
        raise OutboxError(409, 'No unique replacement clinical Task was found')
    task = matches[0]
    invalid = 'Replacement clinical Task is not eligible'
    if not isinstance(task, dict) or not _valid_task_id(task.get('id')) or task['id'] == row['task_id']:
        raise OutboxError(409, invalid)
    binding = task_binding({**row, 'task_id': task['id']}, task)
    if binding == 'unverified':
        _require_verified(binding)
    eligible = ('draft', 'requested', 'received', 'accepted', 'rejected', 'ready',
                'cancelled', 'in-progress', 'on-hold', 'failed', 'completed')
    if binding != 'verified' or task.get('status') not in eligible or not _valid_task_id(task.get('version')):
        raise OutboxError(409, invalid)
    window = task.get('window')
    if not isinstance(window, dict):
        raise OutboxError(409, invalid)
    try:
        start, end = (_date(window.get(key)) for key in ('start', 'end'))
    except OutboxError:
        raise OutboxError(409, invalid) from None
    if start > end:
        raise OutboxError(409, invalid)
    return {'revision': row['revision'], 'patient_id': row['patient_id'], 'index_date': row['index_date'],
            'old_task_id': row['task_id'], 'new_task_id': task['id'], 'task_version': task['version'],
            'task_status': task['status'], 'window_start': start.isoformat(), 'window_end': end.isoformat()}


def _unclaimed(con, task_id):
    if con.execute('SELECT 1 FROM followup_outbox WHERE task_id=?', (task_id,)).fetchone():
        raise OutboxError(409, 'Clinical Task already belongs to another follow-up obligation')


def relink_history(item_id):
    """Read the committed link corrections for one local follow-up card."""
    with _db() as con:
        _row(con, item_id)
        corrections = con.execute("""SELECT revision, at, actor,
            json_extract(detail,'$.reason') AS reason,
            json_extract(detail,'$.old_task_id') AS old_task_id,
            json_extract(detail,'$.new_task_id') AS new_task_id
            FROM outbox_audit WHERE outbox_id=? AND event='task_relinked'
            ORDER BY revision DESC, id DESC""", (item_id,))
        return {'item_id': item_id, 'corrections': [dict(entry) for entry in corrections]}


def relink_preview(item_id, *, read_task, find_tasks):
    """Read the replacement from clinical sources, then check that the local card is still current."""
    with _db() as con:
        row = _row(con, item_id)
    preview = _replacement(row, read_task, find_tasks)
    with _db() as con:
        _editable_row(con, item_id, row['revision'])
        _unclaimed(con, preview['new_task_id'])
    return preview


def _submitted_relink(con, item_id, payload, actor):
    row = _row(con, item_id)
    if row['revision'] == payload['revision'] + 1 and row['task_id'] == payload['new_task_id']:
        if con.execute("""SELECT 1 FROM outbox_audit WHERE outbox_id=? AND revision=? AND event='task_relinked'
                          AND actor=? AND detail=?""",
                       (item_id, row['revision'], actor, json.dumps(payload, ensure_ascii=False, sort_keys=True))).fetchone():
            return row, True
    if row['revision'] != payload['revision'] or row['task_id'] != payload['old_task_id']:
        raise OutboxError(409, 'Follow-up item changed; reload before editing')
    if row['status'] == 'completed':
        raise OutboxError(409, 'Completed follow-up items are read-only')
    return row, False


def relink(item_id, payload, actor, *, read_task, find_tasks):
    """Commit a verified replacement to the local obligation and its audit together."""
    actor = _text(actor, 'Actor', 128)
    if not isinstance(payload, dict) or set(payload) != {'revision', 'old_task_id', 'new_task_id', 'task_version', 'reason'}:
        raise OutboxError(422, 'Invalid Task link correction')
    if type(payload['revision']) is not int or payload['revision'] < 1:
        raise OutboxError(422, 'Revision is invalid')
    if not all(_valid_task_id(payload[key]) for key in ('old_task_id', 'new_task_id', 'task_version')):
        raise OutboxError(422, 'Invalid Task link correction')
    _text(payload['reason'], 'Reason', 500)
    with _db() as con:
        row, replay = _submitted_relink(con, item_id, payload, actor)
    if replay:
        return _public(row)
    preview = _replacement(row, read_task, find_tasks)
    if (payload['new_task_id'], payload['task_version']) != (preview['new_task_id'], preview['task_version']):
        raise OutboxError(409, 'Replacement clinical Task changed; preview again')
    with _db(write=True) as con:
        row, replay = _submitted_relink(con, item_id, payload, actor)
        if not replay:
            _unclaimed(con, preview['new_task_id'])
            row.update(task_id=preview['new_task_id'], window_start=preview['window_start'], window_end=preview['window_end'])
            _save(con, row, actor, 'task_relinked', payload)
        return _public(row)


def edit(item_id, payload, actor, *, read_task=None):
    """Apply a reasoned, optimistic edit; no caller may claim message delivery."""
    actor = _text(actor, 'Actor', 128)
    fields = {'revision', 'due_date', 'message', 'status', 'reason'}
    if not isinstance(payload, dict) or set(payload) != fields:
        raise OutboxError(422, 'Expected revision, due_date, message, status and reason')
    if type(payload['revision']) is not int or payload['revision'] < 1:
        raise OutboxError(422, 'Revision is invalid')
    due = _date(payload['due_date']).isoformat()
    message = _text(payload['message'], 'Message', 2000)
    reason = _text(payload['reason'], 'Reason', 500)
    status = payload['status']
    if status not in ('draft', 'pending_send', 'cancelled'):
        raise OutboxError(422, 'Status must be draft, pending_send or cancelled')
    if status == 'pending_send':
        with _db() as con:
            row = _editable_row(con, item_id, payload['revision'])
        if not row['task_id']:
            raise OutboxError(422, 'A reviewed clinical Task is required before pending_send')
        task = _read_task(read_task, row['task_id'])
        gate = pending_send_gate(row, task)
        if gate == 'cancelled':
            raise OutboxError(409, 'Clinical follow-up Task is cancelled')
        if gate == 'inactive':
            raise OutboxError(409, 'Clinical follow-up Task is not active')
        if gate != 'open':
            _require_verified(gate)
    with _db(write=True) as con:
        row = _editable_row(con, item_id, payload['revision'])
        before = {key: row[key] for key in ('due_date', 'message', 'status')}
        if due != row['due_date']:
            row['due_edited'] = 1
        row.update(due_date=due, message=message, status=status)
        _save(con, row, actor, 'edited', {'reason': reason, 'before': before,
                                        'after': {key: row[key] for key in before}})
        return _public(row)


def reviewed_references(task):
    if not task or task.get('status') != 'completed' or task.get('completion_mode') != 'reviewed-visit-only':
        return []
    references = task.get('evidence')
    if not isinstance(references, list):
        return []
    return list(dict.fromkeys(ref for ref in references if isinstance(ref, str)
                              and re.fullmatch(r'Encounter/[A-Za-z0-9.-]{1,64}', ref)
                              and ref not in ('Encounter/.', 'Encounter/..')))


def completion_review(item, task):
    if task and task.get('status') == 'completed':
        return 'verified' if task_binding(item, task) == 'verified' and reviewed_references(task) else 'unverified'
    return 'unverified' if item['status'] == 'completed' else None


def sync_tasks(tasks):
    """Close linked pending entries from clinical evidence, never from delivery claims."""
    if not isinstance(tasks, list) or any(not isinstance(task, dict) for task in tasks):
        raise OutboxError(422, 'Clinical task list is invalid')
    with _db(write=True) as con:
        for task in tasks:
            state = task.get('status')
            if state == 'completed':
                evidence = reviewed_references(task)
                if not evidence:
                    continue
                new_state = 'completed'
            elif state in ('cancelled', 'entered-in-error'):
                new_state = 'cancelled'
            else:
                continue
            prior = con.execute('SELECT * FROM followup_outbox WHERE task_id=?', (task.get('id'),)).fetchone()
            if not prior or prior['status'] in ('completed', 'cancelled') or task_binding(prior, task) != 'verified':
                continue
            row = dict(prior)
            row['status'] = new_state
            _save(con, row, 'system:clinical', 'task_' + new_state,
                  {'task_id': task['id'], 'clinical_status': state,
                   'evidence': evidence if new_state == 'completed' else []})
    return rows()
