"""Deterministic clinical tools. The model cannot invoke these or access credentials."""
import base64
import copy
import datetime as dt
from functools import cache
import hashlib
import json
import os
import pathlib
import re
import secrets
import threading
import urllib.parse
import uuid
from vendor import fhir_http as http
from extract import LABELS

SYSTEM = 'https://example.invalid/sjd-agent'
REVIEWED_VISIT_OUTPUT = 'Reviewed follow-up visit'
http.BASE = os.environ.get('FHIR_URL', 'http://server:8103')
LOCK = threading.RLock()
TOKEN = None


def request(method, path, body=None, extra=None):
    global TOKEN
    with LOCK:
        if os.environ.get('AGENT_DEMO') == '1':
            base = urllib.parse.urlsplit(http.BASE)
            if base.scheme != 'http' or base.hostname not in ('127.0.0.1', 'localhost', '::1') or base.username or base.path not in ('', '/'):
                raise ValueError('Synthetic FHIR requires an explicit loopback HTTP URL')
            status, result, _ = http.call(method, path, body, None, extra)
            if status >= 300:
                raise RuntimeError('Synthetic clinical API rejected request: HTTP ' + str(status))
            return result
        if not TOKEN:
            authenticate()
        status, result, _ = http.call(method, path, body, TOKEN, extra)
        if status == 401:
            TOKEN = None
            authenticate()
            status, result, _ = http.call(method, path, body, TOKEN, extra)
        if status >= 300:
            raise RuntimeError('Clinical API rejected request: HTTP ' + str(status))
        return result


def authenticate():
    """Normal service runtime uses only its own newly generated identity, never existing user secrets."""
    global TOKEN
    path = pathlib.Path(os.environ.get('AGENT_DATA', '/data')) / 'service-identity.json'
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    if path.exists():
        identity = json.loads(path.read_text())
        status, login, _ = http.call('POST', '/auth/login', {**identity, 'codeChallenge': challenge, 'codeChallengeMethod': 'S256'})
        if status != 200 or not login.get('code'):
            raise RuntimeError('Dedicated simulation identity unavailable')
    else:
        identity = {'email': 'agent-' + uuid.uuid4().hex[:12] + '@sjd.invalid', 'password': secrets.token_urlsafe(32)}
        status, login, _ = http.call('POST', '/auth/newuser', {**identity, 'firstName': 'Synthetic', 'lastName': 'Agent service',
            'projectId': 'new', 'codeChallenge': challenge, 'codeChallengeMethod': 'S256'})
        if status != 200:
            raise RuntimeError('Dedicated simulation registration failed')
        status, login, _ = http.call('POST', '/auth/newproject', {'login': login['login'], 'projectName': 'SjD Upload Agent Synthetic'})
        if status != 200 or not login.get('code'):
            raise RuntimeError('Dedicated simulation project creation failed')
        with path.open('x') as stream:
            json.dump(identity, stream)
        path.chmod(0o600)
    status, result, _ = http.call('POST', '/oauth2/token', {'grant_type': 'authorization_code', 'code': login['code'],
        'code_verifier': verifier}, form=True)
    if status != 200:
        raise RuntimeError('Dedicated simulation token exchange failed')
    TOKEN = result['access_token']


def search(kind, params):
    """Read all pages without forwarding authentication to untrusted next URLs."""
    path = '/fhir/R4/' + kind + '?' + urllib.parse.urlencode(params)
    rows, seen = [], set()
    base = urllib.parse.urlsplit(http.BASE)
    while path:
        if path in seen or len(seen) >= 1000:
            raise ValueError('Clinical pagination repeated or exceeded the safety bound')
        seen.add(path)
        current_url = http.BASE + path
        page = request('GET', path)
        rows.extend(e['resource'] for e in page.get('entry', []) if 'resource' in e)
        next_urls = [link.get('url', '') for link in page.get('link', []) if link.get('relation') == 'next']
        if len(next_urls) > 1:
            raise ValueError('Clinical pagination has multiple next links')
        path = None
        if next_urls:
            next_url = urllib.parse.urlsplit(urllib.parse.urljoin(current_url, next_urls[0]))
            if ((next_url.scheme, next_url.netloc) != (base.scheme, base.netloc) or
                    next_url.path != '/fhir/R4/' + kind or next_url.fragment or next_url.username):
                raise ValueError('Clinical pagination URL is outside the configured resource boundary')
            path = next_url.path + ('?' + next_url.query if next_url.query else '')
    return rows


def existing(kind, key):
    found = search(kind, {'identifier': SYSTEM + '|' + key})
    if len(found) > 1:
        raise ValueError('Identity conflict: multiple clinical resources')
    return found[0] if found else None


def create(resource, key):
    return request('POST', '/fhir/R4/' + resource['resourceType'],
        {**resource, 'identifier': [{'system': SYSTEM, 'value': key}]},
        {'If-None-Exist': urllib.parse.urlencode({'identifier': SYSTEM + '|' + key})})


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _checkpoint(progress, callback):
    if callback:
        callback(copy.deepcopy(progress))


def _field_archive(fact, visit, patient_ref, source_hash, reviewer):
    """A receipt reconciles a committed transaction even if its response was lost."""
    value = fact['value'] + (' ' + fact['unit'] if fact['unit'] else '')
    correction = fact.get('correction_of')
    revision = fact.get('revision', 0)
    fact_key = visit['key'] + ':' + fact['code']
    if correction:
        fact_key += ':revision:' + str(revision) + ':' + _digest([source_hash, fact.get('field_id'), correction])
    review = fact.get('review', {'actor': reviewer, 'action': 'accept'})
    receipt_key = 'receipt:' + _digest([source_hash, fact_key, revision, review, fact['quote'], value])
    encounter_ref = 'Encounter/' + visit['encounter']

    def reconciled():
        receipt = existing('Basic', receipt_key)
        if not receipt:
            return None
        obs = existing('Observation', fact_key)
        if (not obs or obs.get('valueString') != value or obs.get('subject', {}).get('reference') != patient_ref or
                obs.get('encounter', {}).get('reference') != encounter_ref):
            raise ValueError('Archive receipt does not match the reviewed fact')
        return {'state': 'archived', 'observation': obs['id'], 'key': fact_key, 'receipt': receipt['id'],
                'revision': revision, 'correction_of': correction}

    result = reconciled()
    if result:
        return result
    prior = existing('Observation', fact_key)
    if prior:
        if prior.get('valueString') != value:
            raise ValueError('Existing event has a conflicting value; explicit correction workflow required')
        if (prior.get('subject', {}).get('reference') != patient_ref or
                prior.get('encounter', {}).get('reference') != encounter_ref or not any(
                    c.get('system') == SYSTEM + '/field' and c.get('code') == fact['code']
                    for c in prior.get('code', {}).get('coding', []))):
            raise ValueError('Existing observation has inconsistent identity bindings')
    if correction:
        target = request('GET', '/fhir/R4/Observation/' + str(uuid.UUID(correction)))
        if (target.get('subject', {}).get('reference') != patient_ref or
                target.get('encounter', {}).get('reference') != encounter_ref or not any(
                    c.get('system') == SYSTEM + '/field' and c.get('code') == fact['code']
                    for c in target.get('code', {}).get('coding', []))):
            raise ValueError('Correction target does not match the patient, event and field')
        target_ref = 'Observation/' + correction
        successors = [o for o in search('Observation', {'encounter': encounter_ref})
                      if any(r.get('reference') == target_ref for r in o.get('derivedFrom', []))]
        if any(not prior or item['id'] != prior['id'] for item in successors):
            raise ValueError('Correction target was already superseded; reload current history')
    url = 'urn:uuid:' + str(uuid.uuid4())
    obs = {'resourceType': 'Observation', 'identifier': [{'system': SYSTEM, 'value': fact_key}],
        'status': 'amended' if correction else 'final',
        'code': {'coding': [{'system': SYSTEM + '/field', 'code': fact['code']}], 'text': LABELS[fact['code']]},
        'subject': {'reference': patient_ref}, 'encounter': {'reference': encounter_ref},
        'effectiveDateTime': visit['date'], 'valueString': value, 'note': [{'text': fact['quote']}],
        'extension': [{'url': SYSTEM + '/source-sha256', 'valueString': source_hash},
                      {'url': SYSTEM + '/field-id', 'valueString': fact.get('field_id', fact_key)},
                      {'url': SYSTEM + '/review-revision', 'valueInteger': revision}]}
    entities = [{'role': 'source', 'what': {'identifier': {'system': SYSTEM + '/sha256', 'value': source_hash}}}]
    if correction:
        obs['derivedFrom'] = [{'reference': 'Observation/' + correction}]
        entities.append({'role': 'revision', 'what': {'reference': 'Observation/' + correction}})
    provenance = {'resourceType': 'Provenance', 'target': [{'reference': url}],
        'recorded': dt.datetime.now(dt.timezone.utc).isoformat(),
        'agent': [{'who': {'display': review.get('actor', reviewer)}}], 'entity': entities,
        'extension': [{'url': SYSTEM + '/review-decision', 'valueString': json.dumps(review, sort_keys=True)}]}
    receipt = {'resourceType': 'Basic', 'identifier': [{'system': SYSTEM, 'value': receipt_key}],
        'code': {'text': 'Synthetic reviewed source receipt'}, 'subject': {'reference': patient_ref},
        'extension': [{'url': SYSTEM + '/observation', 'valueReference': {'reference': url}}]}
    entries = [
        {'fullUrl': url, 'resource': obs, 'request': {'method': 'POST', 'url': 'Observation',
            'ifNoneExist': urllib.parse.urlencode({'identifier': SYSTEM + '|' + fact_key})}},
        {'resource': provenance, 'request': {'method': 'POST', 'url': 'Provenance'}},
        {'resource': receipt, 'request': {'method': 'POST', 'url': 'Basic',
            'ifNoneExist': urllib.parse.urlencode({'identifier': SYSTEM + '|' + receipt_key})}},
    ]
    try:
        bundle = request('POST', '/fhir/R4/', {'resourceType': 'Bundle', 'type': 'transaction', 'entry': entries})
        if (bundle.get('type') != 'transaction-response' or len(bundle.get('entry', [])) != len(entries) or
                any(not e.get('response', {}).get('status', '').startswith('2') for e in bundle['entry'])):
            raise RuntimeError('Clinical transaction incomplete')
    except Exception:
        result = reconciled()
        if result:
            return result
        raise
    result = reconciled()
    if not result:
        raise RuntimeError('Clinical transaction has no durable receipt')
    return result


def _supported_task(task):
    code = task.get('code')
    codings = code.get('coding') if isinstance(code, dict) else None
    return isinstance(codings, list) and any(isinstance(c, dict) and c.get('system') == SYSTEM
        and c.get('code') == 'visit-based-followup-v1' for c in codings)


def _business_ids(resource):
    identifiers = resource.get('identifier')
    if not isinstance(identifiers, list):
        return set()
    return {item['value'] for item in identifiers if isinstance(item, dict)
            and item.get('system') == SYSTEM and isinstance(item.get('value'), str)}


def _followup_window(index_day, followup_days):
    due = dt.date.fromisoformat(index_day) + dt.timedelta(days=followup_days)
    return {'start': (due - dt.timedelta(days=14)).isoformat(), 'end': (due + dt.timedelta(days=14)).isoformat()}


def _resolve_reviewed_visit(visit, patient_key, patient_ref, source_hash, saved_ids):
    event_id = visit.get('event_id') or 'source-' + source_hash
    day = visit['date']
    key = patient_key + ':' + day + ':event:' + event_id
    encounter = create({'resourceType': 'Encounter', 'status': 'finished', 'class': {'code': 'AMB'},
        'subject': {'reference': patient_ref}, 'period': {'start': day}}, key)
    if _finished_encounter_binding(encounter) == (patient_ref, _visit_day(day)):
        if encounter['id'] == saved_ids.get(key, encounter['id']) and key in _business_ids(encounter):
            return {'encounter': encounter['id'], 'date': day, 'event_id': event_id, 'key': key}
    raise ValueError('Returned Encounter does not match the reviewed visit')


def publish(candidate, source_hash, followup_days, reviewer, progress=None, on_progress=None):
    """Resume a frozen review plan, retaining completed field and Task receipts."""
    # ponytail: one local publisher lock; use a durable lease before multi-worker deployment.
    with LOCK:
        state = copy.deepcopy(progress or {})
        state.setdefault('fields', {})
        state.setdefault('matched_followups', [])
        if 'transaction-bundles' not in request('GET', '/auth/me')['project'].get('features', []):
            raise ValueError('Atomic transaction feature required')
        patient_key = 'patient:' + candidate['patient_id']
        index_days = [visit['date'] for visit in candidate['visits']
                      if any(not fact.get('correction_of') for fact in visit['facts'])]
        prior_task = None
        if index_days:
            index_day = max(index_days)
            prior_task = existing('Task', patient_key + ':followup:' + index_day)
            if prior_task and _task_window(prior_task) != _followup_window(index_day, followup_days):
                raise ValueError('Existing follow-up window differs; explicit rescheduling required')
        patient = existing('Patient', patient_key)
        if patient and patient.get('name', [{}])[0].get('text') != candidate['name']:
            raise ValueError('Patient identifier has a different name; manual identity review required')
        if not patient:
            patient = create({'resourceType': 'Patient', 'active': True, 'name': [{'text': candidate['name']}]}, patient_key)
        patient_ref = 'Patient/' + patient['id']
        state['patient'] = patient['id']
        saved_ids = {v['key']: v['encounter'] for v in state.get('visits', []) if v.get('key') and v.get('encounter')}
        # Validate the whole plan before committing any fields from its first visit.
        visits = [_resolve_reviewed_visit(visit, patient_key, patient_ref, source_hash, saved_ids)
                  for visit in candidate['visits']]
        if prior_task:
            _require_task_binding(prior_task, patient_ref, candidate['patient_id'], index_day)
        state['visits'] = visits
        eligible = []
        for visit, visit_receipt in zip(candidate['visits'], visits, strict=True):
            for fact in visit['facts']:
                field_id = fact.get('field_id') or _digest([visit_receipt['key'], fact['code']])
                completed = state['fields'].get(field_id, {})
                if completed.get('state') == 'archived' and completed.get('revision') == fact.get('revision', 0):
                    # A durable checkpoint is authoritative for this frozen revision.
                    # Only ambiguous commits without it need remote reconciliation.
                    continue
                field_state = {'state': 'pending', 'revision': fact.get('revision', 0), 'event_id': visit_receipt['event_id'],
                               'encounter': visit_receipt['encounter'], 'date': visit['date'], 'code': fact['code']}
                state['fields'][field_id] = field_state
                _checkpoint(state, on_progress)
                try:
                    field_state.update(_field_archive(fact, visit_receipt, patient_ref, source_hash, reviewer))
                except Exception as exc:
                    field_state.update(state='failed', error=str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__)
                    _checkpoint(state, on_progress)
                    raise
                _checkpoint(state, on_progress)
            if any(not f.get('correction_of') for f in visit['facts']):
                eligible.append(visit_receipt)
        state['task_phase'] = 'pending'
        _checkpoint(state, on_progress)
        try:
            # A correction changes a fact, not the occurrence of a new reviewed visit.
            for pending in search('Task', {'patient': patient_ref, '_count': '200'}) if eligible else []:
                if _reference(pending.get('for')) != patient_ref or not _supported_task(pending):
                    continue
                index_day = next((i.get('valueDate') for i in _typed_task_values(pending, 'input', 'Index visit date')), None)
                period = _task_window(pending)
                if not _visit_day(index_day) or not _visit_day(period.get('start')) or not _visit_day(period.get('end')):
                    continue
                visit = next((v for v in eligible if index_day and v['date'] > index_day and
                              period.get('start', '') <= v['date'] <= period.get('end', '')), None)
                if not visit or pending.get('status') not in ('requested', 'completed'):
                    continue
                binding = _task_binding(pending, _read_binding_resource)
                if binding['status'] == 'unverified':
                    raise RuntimeError('Clinical follow-up Task sources could not be verified')
                if binding.get('patient_id') != candidate['patient_id'] or binding.get('index_date') != index_day:
                    continue
                target_ref = 'Encounter/' + visit['encounter']
                has_reviewed_visit = any(
                    isinstance(item.get('valueReference'), dict) and item['valueReference'].get('reference') == target_ref
                    for item in _typed_task_values(pending, 'output', REVIEWED_VISIT_OUTPUT))
                if pending['status'] == 'requested':
                    outputs = pending.get('output', [])
                    if not isinstance(outputs, list):
                        raise ValueError('Existing clinical Task outputs are not a list; review the Task before retrying')
                    if not has_reviewed_visit:
                        pending['output'] = [*outputs, {'type': {'text': REVIEWED_VISIT_OUTPUT},
                                                       'valueReference': {'reference': target_ref}}]
                    pending['status'] = 'completed'
                    request('PUT', '/fhir/R4/Task/' + pending['id'], pending,
                            {'If-Match': 'W/"' + pending['meta']['versionId'] + '"'})
                elif pending['status'] != 'completed' or not has_reviewed_visit:
                    continue
                if pending['id'] not in state['matched_followups']:
                    state['matched_followups'].append(pending['id'])
                _checkpoint(state, on_progress)
            index_visit = max(eligible or visits, key=lambda item: (item['date'], item['event_id']))
            # Distinct examinations on one day share one follow-up obligation.
            task_key = patient_key + ':followup:' + index_visit['date']
            task = existing('Task', task_key)
            window = _followup_window(index_visit['date'], followup_days)
            if eligible and task is None:
                task = create({'resourceType': 'Task', 'status': 'requested', 'intent': 'plan',
                    'code': {'coding': [{'system': SYSTEM, 'code': 'visit-based-followup-v1'}],
                             'text': 'Synthetic visit-based follow-up; no message delivery'}, 'for': {'reference': patient_ref},
                    'input': [{'type': {'text': 'Index visit date'}, 'valueDate': index_visit['date']},
                              {'type': {'text': 'Index event'}, 'valueReference': {'reference': 'Encounter/' + index_visit['encounter']}},
                              {'type': {'text': 'Selected interval days'}, 'valueInteger': followup_days}],
                    'restriction': {'period': window}}, task_key)
            if eligible or task is not None:
                _require_task_binding(task, patient_ref, candidate['patient_id'], index_visit['date'])
                if eligible and _task_window(task) != window:
                    raise ValueError('Existing follow-up window differs; explicit rescheduling required')
            state.update(task=task['id'] if task else None, task_phase='complete',
                         window_start=task['restriction']['period']['start'] if task else None,
                         window_end=task['restriction']['period']['end'] if task else None)
            state.pop('task_error', None)
            _checkpoint(state, on_progress)
        except Exception as exc:
            state.update(task_phase='failed', task_error=str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__)
            _checkpoint(state, on_progress)
            raise
        return state


def _local_reference(value, kind):
    if not isinstance(value, str):
        return False
    resource, _, identity = value.partition('/')
    return resource == kind and identity not in ('.', '..') and re.fullmatch(r'[A-Za-z0-9.-]{1,64}', identity) is not None


def _visit_day(value, allow_timestamp=False):
    if not isinstance(value, str):
        return None
    try:
        if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
            return dt.date.fromisoformat(value)
        if allow_timestamp and re.fullmatch(
                r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-](?:(?:0[0-9]|1[0-3]):[0-5][0-9]|14:00))', value):
            return dt.datetime.fromisoformat(value).date()
    except ValueError:
        pass
    return None


def _finished_encounter_binding(resource):
    if not isinstance(resource, dict) or resource.get('resourceType') != 'Encounter' or resource.get('status') != 'finished':
        return None
    identity, subject, period = resource.get('id'), resource.get('subject'), resource.get('period')
    if (not isinstance(identity, str) or not _local_reference('Encounter/' + identity, 'Encounter')
            or not isinstance(subject, dict) or not isinstance(period, dict)):
        return None
    patient = subject.get('reference')
    day = _visit_day(period.get('start'), allow_timestamp=True)
    return (patient, day) if _local_reference(patient, 'Patient') and day else None


def _read_binding_resource(reference):
    try:
        return request('GET', '/fhir/R4/' + reference)
    except (RuntimeError, OSError, ValueError):
        return None


def _reference(value):
    return value.get('reference') if isinstance(value, dict) else None


def _task_window(task):
    restriction = task.get('restriction')
    period = restriction.get('period') if isinstance(restriction, dict) else None
    return period if isinstance(period, dict) else {}


def _typed_task_values(task, field, purpose):
    entries = task.get(field, [])
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get('type'), dict) and entry['type'].get('text') == purpose:
                yield entry


def _task_binding(task, read_resource):
    """Identify the business obligation from independently stored FHIR resources."""
    mismatch = {'status': 'mismatch'}
    if (not isinstance(task, dict) or task.get('resourceType') != 'Task'
            or not isinstance(task.get('id'), str) or not _local_reference('Task/' + task['id'], 'Task')
            or task.get('intent') != 'plan' or not _supported_task(task)):
        return mismatch
    patient_ref = _reference(task.get('for'))
    dates = [i.get('valueDate') for i in _typed_task_values(task, 'input', 'Index visit date')]
    encounters = [_reference(i.get('valueReference')) for i in _typed_task_values(task, 'input', 'Index event')]
    if (not _local_reference(patient_ref, 'Patient') or len(dates) != 1 or not _visit_day(dates[0])
            or len(encounters) != 1 or not _local_reference(encounters[0], 'Encounter')):
        return mismatch
    day, encounter_ref = dates[0], encounters[0]
    suffix = ':followup:' + day
    keys = [key.removesuffix(suffix) for key in _business_ids(task)
            if key.startswith('patient:') and key.endswith(suffix)]
    if len(keys) != 1 or keys[0] == 'patient:':
        return mismatch
    patient = read_resource(patient_ref)
    if patient is None:
        return {'status': 'unverified'}
    if (not isinstance(patient, dict) or patient.get('resourceType') != 'Patient'
            or patient.get('id') != patient_ref.split('/')[1] or keys[0] not in _business_ids(patient)):
        return mismatch
    encounter = read_resource(encounter_ref)
    if encounter is None:
        return {'status': 'unverified'}
    if (_finished_encounter_binding(encounter) != (patient_ref, _visit_day(day))
            or encounter['id'] != encounter_ref.split('/')[1]):
        return mismatch
    return {'status': 'verified', 'patient_id': keys[0].removeprefix('patient:'), 'index_date': day}


def _require_task_binding(task, patient_ref, patient_id, day):
    if isinstance(task, dict) and _reference(task.get('for')) == patient_ref:
        binding = _task_binding(task, _read_binding_resource)
        if binding['status'] == 'unverified':
            raise RuntimeError('Clinical follow-up Task sources could not be verified')
        if binding.get('patient_id') == patient_id and binding.get('index_date') == day:
            return
    raise ValueError('Clinical Task does not match the reviewed follow-up obligation')


def _reviewed_encounters(task, patient, window, read_encounter):
    dates = [_visit_day(entry.get('valueDate')) for entry in _typed_task_values(task, 'input', 'Index visit date')]
    if not _local_reference(patient, 'Patient') or not isinstance(window, dict) or len(dates) != 1 or not dates[0]:
        return []
    start, end = _visit_day(window.get('start')), _visit_day(window.get('end'))
    if not start or not end or end < start:
        return []
    excluded = set()
    for entry in _typed_task_values(task, 'input', 'Index event'):
        ref = entry.get('valueReference')
        if isinstance(ref, dict) and _local_reference(ref.get('reference'), 'Encounter'):
            excluded.add(ref['reference'])
    evidence = []
    for entry in _typed_task_values(task, 'output', REVIEWED_VISIT_OUTPUT):
        ref = entry.get('valueReference')
        reference = ref.get('reference') if isinstance(ref, dict) else None
        if not _local_reference(reference, 'Encounter') or reference in excluded:
            continue
        excluded.add(reference)
        resource = read_encounter(reference)
        visit = _finished_encounter_binding(resource)
        if (visit and resource['id'] == reference.split('/')[1] and visit[0] == patient
                and dates[0] < visit[1] and start <= visit[1] <= end):
            evidence.append(reference)
    return evidence


def _task_summary(task, read_resource, verify_evidence=True):
    patient = _reference(task.get('for'))
    window = _task_window(task)
    binding = _task_binding(task, read_resource)
    mode = 'reviewed-visit-only' if _supported_task(task) else 'unsupported'
    evidence = []
    if task['status'] == 'completed' and verify_evidence and binding['status'] == 'verified':
        evidence = _reviewed_encounters(task, patient, window, read_resource)
    if task['status'] == 'completed' and not evidence:
        mode = 'legacy-unverified'
    return {'id': task['id'], 'status': task['status'], 'patient': patient,
            'window': window, 'version': task['meta']['versionId'],
            'completion_mode': mode, 'evidence': evidence, 'binding': binding}


def tasks():
    read_resource = cache(_read_binding_resource)
    return [_task_summary(task, read_resource) for task in search('Task', {'_count': '200', '_sort': '-_lastUpdated'})]


def followup_task(task_id, *, verify_evidence=True):
    if not isinstance(task_id, str) or not re.fullmatch(r'[A-Za-z0-9.-]{1,64}', task_id) or task_id in ('.', '..'):
        raise ValueError('Invalid clinical Task identifier')
    task = request('GET', '/fhir/R4/Task/' + task_id)
    if task.get('resourceType') != 'Task' or task.get('id') != task_id:
        raise ValueError('Clinical Task identity did not match')
    return _task_summary(task, cache(_read_binding_resource), verify_evidence)


def followup_candidates(patient_id, index_date):
    """Return a current Task only when the obligation's business key resolves uniquely."""
    key = 'patient:' + patient_id + ':followup:' + index_date
    matches = search('Task', {'identifier': SYSTEM + '|' + key})
    if len(matches) != 1:
        return []
    return [followup_task(matches[0]['id'], verify_evidence=False)]


def complete_task(task_id, version):
    """Keep the historical route closed; only reviewed visit evidence may complete Tasks."""
    raise ValueError('Follow-up completion requires a confirmed, in-window reviewed visit; manual completion is disabled')
