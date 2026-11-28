"""Synthetic adapter regression checks; never contact running services."""
import copy
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import clinical


class ClinicalV2Tests(unittest.TestCase):
    def setUp(self):
        from synthetic_fhir import create_app
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'AGENT_DEMO': '1'})
        self.env.start()
        self.client = TestClient(create_app(self.temp.name), base_url='http://127.0.0.1:18113')
        self.client.__enter__()
        self.base = patch.object(clinical.http, 'BASE', 'http://127.0.0.1:18113')
        self.base.start()

        def call(method, path, payload=None, token=None, extra=None, form=False):
            self.assertIsNone(token)
            response = self.client.request(method, path, json=payload, headers=extra or {})
            return response.status_code, response.json(), dict(response.headers)

        self.transport = patch.object(clinical.http, 'call', side_effect=call)
        self.transport.start()
        self.auth = patch.object(clinical, 'authenticate', side_effect=AssertionError('Credentials accessed'))
        self.auth.start()

    def tearDown(self):
        self.auth.stop()
        self.transport.stop()
        self.base.stop()
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.temp.cleanup()

    def candidate(self, event='morning', day='2026-10-01', value='18.2', field='f1'):
        return {'patient_id': 'SIM-CLINICAL-V2', 'name': 'Synthetic Patient', 'visits': [
            {'date': day, 'event_id': event, 'facts': [{'field_id': field, 'revision': 1,
                'code': 'igg', 'value': value, 'unit': 'g/L', 'quote': 'IgG ' + value + ' g/L',
                'review': {'action': 'accept', 'actor': 'synthetic-operator', 'at': '2026-10-22T00:00:00Z', 'reason': ''}}]}]}

    def publish(self, candidate, progress=None, sink=None, source='a' * 64):
        return clinical.publish(candidate, source, 90, 'synthetic-operator', progress, sink)

    def test_followup_candidate_lookup_requires_a_unique_key_and_reads_its_current_version(self):
        candidate = self.candidate()
        patient = candidate['patient_id']
        day = candidate['visits'][0]['date']
        self.assertEqual(clinical.followup_candidates(patient, day), [])
        receipt = self.publish(candidate)
        original = clinical.request('GET', '/fhir/R4/Task/' + receipt['task'])
        changed = self.update_task(receipt['task'], description='Synthetic scheduling update')
        with patch.object(clinical, 'search', return_value=[original]) as lookup:
            results = clinical.followup_candidates(patient, day)
        lookup.assert_called_once_with('Task', {'identifier': clinical.SYSTEM + '|patient:' + patient + ':followup:' + day})
        self.assertEqual([(t['id'], t['version']) for t in results], [(receipt['task'], changed['meta']['versionId'])])
        duplicate = {k: v for k, v in original.items() if k not in ('id', 'meta')}
        clinical.request('POST', '/fhir/R4/Task', duplicate)
        self.assertEqual(clinical.followup_candidates(patient, day), [])

    def test_same_day_events_are_distinct_and_retry_is_idempotent(self):
        first = self.publish(self.candidate())
        second = self.publish(self.candidate('afternoon', value='17.1'))
        self.assertNotEqual(first['visits'][0]['encounter'], second['visits'][0]['encounter'])
        self.assertEqual(first['task'], second['task'])
        repeated = self.publish(self.candidate(), first)
        self.assertEqual(repeated['fields']['f1']['observation'], first['fields']['f1']['observation'])
        self.assertEqual(len(clinical.search('Observation', {})), 2)
        self.assertEqual(len(clinical.search('Provenance', {})), 2)
        self.assertEqual(len(clinical.search('Task', {})), 1)

    def test_encounter_binding_conflict_on_later_visit_prevents_dependent_writes_for_all_visits(self):
        first = self.publish(self.candidate(day='2026-07-01'))
        same_name = self.candidate(day='2026-07-01')
        same_name['patient_id'] = 'SIM-DIFFERENT-PATIENT'
        other = self.publish(same_name)
        candidate = self.candidate(day='2026-09-28', field='earlier')
        candidate['visits'] += self.candidate(day='2026-10-01', field='later')['visits']
        key = 'patient:SIM-CLINICAL-V2:2026-10-01:event:morning'
        wrong = clinical.create({'resourceType': 'Encounter', 'status': 'finished', 'class': {'code': 'AMB'},
                                 'subject': {'reference': 'Patient/' + other['patient']},
                                 'period': {'start': '2026-10-01'}}, key)

        def dependent_resources():
            return {kind: clinical.search(kind, {}) for kind in ('Observation', 'Provenance', 'Basic', 'Task')}

        before = dependent_resources()
        with self.assertRaisesRegex(ValueError, '^Returned Encounter does not match the reviewed visit$'):
            self.publish(candidate)
        self.assertEqual(dependent_resources(), before)
        self.assertEqual(clinical.request('GET', '/fhir/R4/Encounter/' + wrong['id']), wrong)
        self.assertEqual(clinical.followup_task(first['task'])['status'], 'requested')

    def altered_fhir_response(self, kind, identity, changes):
        request = clinical.request

        def response(method, path, body=None, extra=None):
            result = request(method, path, body, extra)
            if result.get('resourceType') == kind and result.get('id') == identity:
                return result | changes
            if result.get('resourceType') == 'Bundle' and method == 'GET':
                for entry in result.get('entry', []):
                    resource = entry['resource']
                    if resource.get('resourceType') == kind and resource.get('id') == identity:
                        entry['resource'] = resource | changes
            return result
        return patch.object(clinical, 'request', side_effect=response)

    def test_encounter_binding_rejects_inconsistent_conditional_responses(self):
        candidate = self.candidate(day='2026-10-01')
        patient = clinical.create({'resourceType': 'Patient', 'name': [{'text': candidate['name']}]},
                                  'patient:' + candidate['patient_id'])
        patient_ref = 'Patient/' + patient['id']
        key = 'patient:' + candidate['patient_id'] + ':2026-10-01:event:morning'
        real = clinical.create({'resourceType': 'Encounter', 'status': 'finished', 'class': {'code': 'AMB'},
                                'subject': {'reference': patient_ref}, 'period': {'start': '2026-10-01'}}, key)
        for changes in ({'resourceType': 'Patient'}, {'id': 'invalid local id'},
                        {'status': 'in-progress'},
                        {'subject': {'display': candidate['name']}},
                        {'subject': {'reference': 'Patient/other-synthetic-patient'}},
                        {'subject': {'reference': patient_ref + '/_history/1'}},
                        {'identifier': [{'system': clinical.SYSTEM + '/other', 'value': key}]},
                        {'identifier': [{'system': clinical.SYSTEM, 'value': key.replace('morning', 'afternoon')}]},
                        {'identifier': [{'system': clinical.SYSTEM + '/other', 'value': key},
                                        {'system': clinical.SYSTEM, 'value': key.replace('morning', 'afternoon')}]},
                        {'period': {'start': '2026-10-02'}}, {'period': {'start': '2026-10'}},
                        {'period': {'start': '2026-09-31'}}, {'period': {'start': '2026-10-01T00:01:00'}}):
            with self.subTest(changes=changes):
                with self.altered_fhir_response('Encounter', real['id'], changes):
                    with self.assertRaisesRegex(ValueError, '^Returned Encounter does not match the reviewed visit$'):
                        self.publish(candidate)
                self.assertEqual(self.client.get('/__synthetic__/status').json()['resource_counts'],
                                 {'Patient': 1, 'Encounter': 1})

    def test_encounter_binding_reuses_matching_dates_and_offset_local_days_without_duplicate_archives(self):
        candidate = self.candidate(day='2026-10-01', field='first')
        candidate['visits'] += self.candidate(day='2026-10-02', event='afternoon', field='second')['visits']
        patient_key = 'patient:' + candidate['patient_id']
        patient = clinical.create({'resourceType': 'Patient', 'name': [{'text': candidate['name']}]}, patient_key)
        patient_ref = 'Patient/' + patient['id']
        stored = []
        for visit, start in zip(candidate['visits'], ['2026-10-01', '2026-10-02T00:05:00+14:00']):
            key = patient_key + ':' + visit['date'] + ':event:' + visit['event_id']
            encounter = clinical.request('POST', '/fhir/R4/Encounter', {
                'resourceType': 'Encounter', 'status': 'finished', 'class': {'code': 'AMB'},
                'subject': {'reference': patient_ref}, 'period': {'start': start},
                'identifier': [{'system': clinical.SYSTEM + '/import', 'value': 'separate-import-id'},
                               {'system': clinical.SYSTEM, 'value': key}]})
            stored.append(encounter)
        expected = [encounter['id'] for encounter in stored]
        receipt = self.publish(candidate)
        self.assertEqual([v['encounter'] for v in receipt['visits']], expected)
        observations = clinical.search('Observation', {})
        self.assertCountEqual([(o['subject']['reference'], o['encounter']['reference']) for o in observations],
                              [(patient_ref, 'Encounter/' + identity) for identity in expected])
        before = self.client.get('/__synthetic__/status').json()['resource_counts']
        self.assertEqual(self.publish(candidate, receipt), receipt)
        with self.altered_fhir_response('Encounter', expected[1], {'id': 'valid-but-reassigned-id'}):
            with self.assertRaisesRegex(ValueError, '^Returned Encounter does not match the reviewed visit$'):
                self.publish(candidate, receipt)
        legacy = copy.deepcopy(receipt)
        del legacy['visits']
        self.assertEqual(self.publish(candidate, legacy), receipt)
        self.assertEqual(self.client.get('/__synthetic__/status').json()['resource_counts'], before)
        for encounter in stored:
            self.assertEqual(clinical.request('GET', '/fhir/R4/Encounter/' + encounter['id']), encounter)

    def test_correction_keeps_old_value_and_rejects_stale_branch(self):
        first = self.publish(self.candidate())
        correction = self.candidate(value='17.9')
        fact = correction['visits'][0]['facts'][0]
        fact.update(revision=2, correction_of=first['fields']['f1']['observation'])
        fact['review'].update(action='modify', reason='Synthetic transcription correction')
        corrected = self.publish(correction, first)
        observations = clinical.search('Observation', {})
        self.assertEqual({o['valueString'] for o in observations}, {'18.2 g/L', '17.9 g/L'})
        self.assertEqual(len(observations), 2)
        self.assertNotEqual(first['fields']['f1']['observation'], corrected['fields']['f1']['observation'])
        self.assertEqual(self.publish(correction, corrected)['fields']['f1']['observation'], corrected['fields']['f1']['observation'])
        stale = copy.deepcopy(correction)
        stale['visits'][0]['facts'][0]['revision'] = 3
        with self.assertRaisesRegex(ValueError, 'superseded'):
            self.publish(stale, source='b' * 64)
        self.assertEqual(len(clinical.search('Observation', {})), 2)

    def test_partial_failure_and_lost_commit_reconcile(self):
        candidate = self.candidate()
        second = copy.deepcopy(candidate['visits'][0]['facts'][0])
        second.update(field_id='f2', code='c3', value='1.2', quote='C3 1.2 g/L')
        candidate['visits'][0]['facts'].append(second)
        self.client.post('/__synthetic__/fault', json={'mode': 'before_commit', 'field_id': 'f2', 'remaining': 1}).raise_for_status()
        checkpoints = []
        with self.assertRaises(RuntimeError):
            self.publish(candidate, sink=lambda progress: checkpoints.append(copy.deepcopy(progress)))
        partial = checkpoints[-1]
        self.assertEqual(partial['fields']['f1']['state'], 'archived')
        self.assertEqual(partial['fields']['f2']['state'], 'failed')
        self.assertEqual(len(clinical.search('Task', {})), 0)
        self.client.post('/__synthetic__/fault', json={'mode': 'after_commit', 'field_id': 'f2', 'remaining': 1}).raise_for_status()
        result = self.publish(candidate, partial)
        self.assertTrue(all(f['state'] == 'archived' for f in result['fields'].values()))
        self.assertEqual(len(clinical.search('Observation', {})), 2)
        self.assertEqual(len(clinical.search('Provenance', {})), 2)
        self.assertEqual(len(clinical.search('Basic', {})), 2)

    def test_followup_matches_survive_retry_and_correction_does_not_complete(self):
        first = self.publish(self.candidate(day='2026-07-01'))
        correction = self.candidate(day='2026-07-01', value='17.9')
        correction['visits'][0]['facts'][0].update(revision=2, correction_of=first['fields']['f1']['observation'])
        correction['visits'][0]['facts'][0]['review'].update(action='modify', reason='Correction')
        self.publish(correction, first)
        self.assertEqual(clinical.request('GET', '/fhir/R4/Task/' + first['task'])['status'], 'requested')
        later = self.publish(self.candidate(day='2026-10-01', field='later'))
        self.assertIn(first['task'], later['matched_followups'])
        resumed = self.publish(self.candidate(day='2026-10-01', field='later'), later)
        self.assertIn(first['task'], resumed['matched_followups'])
        self.assertEqual(len(clinical.search('Task', {})), 2)

    def test_pagination_and_untrusted_next_link(self):
        for n in range(5):
            self.publish(self.candidate(event='event-' + str(n), value=str(n + 1)))
        self.assertEqual(len(clinical.search('Observation', {'_count': '2'})), 5)
        with patch.object(clinical, 'request', return_value={'entry': [], 'link': [
                {'relation': 'next', 'url': 'https://untrusted.invalid/fhir/R4/Observation'}]}):
            with self.assertRaisesRegex(ValueError, 'pagination'):
                clinical.search('Observation', {})

    def test_demo_rejects_remote_url_without_authentication(self):
        with patch.object(clinical.http, 'BASE', 'https://untrusted.invalid'):
            with self.assertRaisesRegex(ValueError, 'loopback'):
                clinical.request('GET', '/auth/me')

    def test_conflict_and_wrong_event_correction_do_not_change_original(self):
        first = self.publish(self.candidate())
        with self.assertRaisesRegex(ValueError, 'conflicting value'):
            self.publish(self.candidate(value='99.1'))
        wrong_event = self.candidate(event='other-event', value='17.9')
        wrong_event['visits'][0]['facts'][0].update(revision=2, correction_of=first['fields']['f1']['observation'])
        with self.assertRaisesRegex(ValueError, 'patient, event and field'):
            self.publish(wrong_event)
        self.assertEqual([o['valueString'] for o in clinical.search('Observation', {})], ['18.2 g/L'])

    def test_legacy_source_discriminator_does_not_merge_distinct_documents(self):
        candidate = self.candidate()
        candidate['visits'][0].pop('event_id')
        first = self.publish(candidate)
        second = self.publish(candidate, source='b' * 64)
        self.assertNotEqual(first['visits'][0]['encounter'], second['visits'][0]['encounter'])
        self.assertEqual(len(clinical.search('Observation', {})), 2)

    def test_task_phase_failure_retains_field_and_followup_receipts(self):
        first = self.publish(self.candidate(day='2026-07-01'))
        later = self.candidate(day='2026-10-01', field='later')
        original_request = clinical.request
        checkpoints = []

        def fail_task_create(method, path, body=None, extra=None):
            if method == 'POST' and path == '/fhir/R4/Task':
                raise RuntimeError('Synthetic Task unavailable')
            return original_request(method, path, body, extra)

        with patch.object(clinical, 'request', side_effect=fail_task_create):
            with self.assertRaisesRegex(RuntimeError, 'Task unavailable'):
                self.publish(later, sink=lambda state: checkpoints.append(copy.deepcopy(state)))
        partial = checkpoints[-1]
        self.assertEqual(partial['task_phase'], 'failed')
        self.assertEqual(partial['fields']['later']['state'], 'archived')
        self.assertIn(first['task'], partial['matched_followups'])
        result = self.publish(later, partial)
        self.assertEqual(result['task_phase'], 'complete')
        self.assertIn(first['task'], result['matched_followups'])
        self.assertEqual(len(clinical.search('Provenance', {})), 2)

    def test_double_rolls_back_invalid_transaction_and_checks_task_version(self):
        response = self.client.post('/fhir/R4/', json={'resourceType': 'Bundle', 'type': 'transaction', 'entry': [
            {'resource': {'resourceType': 'Observation', 'identifier': [{'system': clinical.SYSTEM, 'value': 'rollback'}]},
             'request': {'method': 'POST', 'url': 'Observation'}},
            {'resource': {'resourceType': 'Task'}, 'request': {'method': 'DELETE', 'url': 'Task'}}]})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(clinical.search('Observation', {}), [])
        receipt = self.publish(self.candidate())
        task = clinical.request('GET', '/fhir/R4/Task/' + receipt['task'])
        task['status'] = 'completed'
        response = self.client.put('/fhir/R4/Task/' + task['id'], json=task, headers={'If-Match': 'W/"stale"'})
        self.assertEqual(response.status_code, 412)
        self.assertEqual(clinical.request('GET', '/fhir/R4/Task/' + task['id'])['status'], 'requested')

    def test_same_day_deferred_event_reuses_task_and_window_conflict_precedes_writes(self):
        first = self.publish(self.candidate())
        original = clinical.request('GET', '/fhir/R4/Task/' + first['task'])
        deferred = self.candidate(event='afternoon', field='later-field', value='17.5')
        before = self.client.get('/__synthetic__/status').json()['resource_counts']
        with self.assertRaisesRegex(ValueError, 'window differs'):
            clinical.publish(deferred, 'a' * 64, 30, 'synthetic-operator')
        self.assertEqual(self.client.get('/__synthetic__/status').json()['resource_counts'], before)
        later = self.publish(deferred)
        self.assertEqual(later['task'], first['task'])
        self.assertNotEqual(later['visits'][0]['encounter'], first['visits'][0]['encounter'])
        index_event = next(i['valueReference']['reference'] for i in original['input'] if i['type']['text'] == 'Index event')
        self.assertEqual(index_event, 'Encounter/' + first['visits'][0]['encounter'])
        self.assertEqual(self.publish(deferred, later), later)
        self.assertEqual(clinical.request('GET', '/fhir/R4/Task/' + later['task']), original)
        self.assertEqual(len(clinical.search('Task', {})), 1)

    def test_followup_task_binding_rejects_a_foreign_same_key_plan_before_dependent_writes(self):
        earlier = self.publish(self.candidate(day='2026-07-01'))
        candidate = self.candidate(day='2026-10-01')
        same_name = {**candidate, 'patient_id': 'SIM-OTHER-FOR-TASK'}
        foreign = self.publish(same_name)
        external = clinical.request('GET', '/fhir/R4/Task/' + foreign['task'])
        content = {k: v for k, v in external.items() if k not in ('id', 'meta', 'identifier')}
        wrong = clinical.create(content, 'patient:' + candidate['patient_id'] + ':followup:2026-10-01')

        def snapshots():
            return {kind: clinical.search(kind, {}) for kind in ('Observation', 'Provenance', 'Basic', 'Task')}

        before = snapshots()
        with self.assertRaisesRegex(ValueError, '^Clinical Task does not match the reviewed follow-up obligation$'):
            self.publish(candidate)
        self.assertEqual(snapshots(), before)
        self.assertEqual(clinical.request('GET', '/fhir/R4/Task/' + wrong['id']), wrong)
        self.assertEqual(clinical.request('GET', '/fhir/R4/Task/' + earlier['task'])['status'], 'requested')

    def test_followup_task_binding_rejects_unmatched_plan_metadata_and_ambiguous_inputs(self):
        morning = self.publish(self.candidate())
        afternoon = self.candidate(event='afternoon', field='afternoon-field')
        task = clinical.request('GET', '/fhir/R4/Task/' + morning['task'])
        by_purpose = {i['type']['text']: i for i in task['input']}
        date = by_purpose['Index visit date']
        event = by_purpose['Index event']
        interval = by_purpose['Selected interval days']
        key = task['identifier'][0]['value']
        alternate_day = clinical.create({'resourceType': 'Encounter', 'status': 'finished', 'class': {'code': 'AMB'},
            'subject': task['for'], 'period': {'start': '2026-10-02'}}, 'synthetic-other-day')
        before = {k: clinical.search(k, {}) for k in ('Observation', 'Provenance', 'Basic', 'Task')}
        for changes in ({'resourceType': 'Basic'}, {'id': 'not a local id'}, {'intent': 'order'},
                        {'code': {'coding': [{'system': clinical.SYSTEM + '/other', 'code': 'visit-based-followup-v1'}]}},
                        {'code': {'coding': [{'system': clinical.SYSTEM, 'code': 'unrelated-plan'}]}},
                        {'identifier': [{'system': clinical.SYSTEM + '/other', 'value': key},
                                        {'system': clinical.SYSTEM, 'value': key + '-unrelated'}]},
                        {'input': [event, interval]}, {'input': [date, date, event, interval]},
                        {'input': [{**date, 'valueDate': '2026-09-30'}, event, interval]},
                        {'input': [date, interval]}, {'input': [date, event, event, interval]},
                        {'input': [date, {**event, 'valueReference': {'reference': 'Encounter/' + alternate_day['id']}}, interval]}):
            with self.subTest(changes=changes), self.altered_fhir_response('Task', morning['task'], changes):
                with self.assertRaisesRegex(ValueError, '^Clinical Task does not match the reviewed follow-up obligation$'):
                    self.publish(afternoon)
        wrong_identifier = [{'system': clinical.SYSTEM, 'value': 'patient:SIM-OTHER'}]
        with self.altered_fhir_response('Patient', morning['patient'], {'identifier': wrong_identifier}):
            with self.assertRaisesRegex(ValueError, '^Clinical Task does not match the reviewed follow-up obligation$'):
                self.publish(afternoon)
        self.assertEqual({k: clinical.search(k, {}) for k in before}, before)

    def test_followup_task_binding_checks_the_conditional_create_result_and_keeps_failed_fields_recoverable(self):
        candidate = self.candidate()
        other = self.publish({**candidate, 'patient_id': 'SIM-OTHER-INSERT'})
        foreign_ref = 'Encounter/' + other['visits'][0]['encounter']
        original = clinical.request
        inserted, checkpoints = [], []

        def other_plan_wins(method, path, body=None, extra=None):
            if method == 'POST' and path == '/fhir/R4/Task' and not inserted:
                self.assertIn('If-None-Exist', extra)
                competing = copy.deepcopy(body)
                index = next(i for i in competing['input'] if i['type']['text'] == 'Index event')
                index['valueReference']['reference'] = foreign_ref
                inserted.append(original('POST', path, competing))
            return original(method, path, body, extra)

        with patch.object(clinical, 'request', side_effect=other_plan_wins):
            with self.assertRaisesRegex(ValueError, '^Clinical Task does not match the reviewed follow-up obligation$'):
                self.publish(candidate, sink=checkpoints.append)
        failed = checkpoints[-1]
        self.assertEqual(failed['fields']['f1']['state'], 'archived')
        self.assertEqual(failed['task_phase'], 'failed')
        self.assertFalse(failed.get('task'))
        self.assertEqual(original('GET', '/fhir/R4/Task/' + inserted[0]['id']), inserted[0])
        inputs = copy.deepcopy(inserted[0]['input'])
        index = next(i for i in inputs if i['type']['text'] == 'Index event')
        index['valueReference']['reference'] = 'Encounter/' + failed['visits'][0]['encounter']
        repaired = self.update_task(inserted[0]['id'], input=inputs)
        before = self.client.get('/__synthetic__/status').json()['resource_counts']
        retry = self.publish(candidate, failed)
        self.assertEqual((retry['task'], retry['task_phase'], retry['fields']), (repaired['id'], 'complete', failed['fields']))
        self.assertEqual(self.publish(candidate, retry), retry)
        self.assertEqual(self.client.get('/__synthetic__/status').json()['resource_counts'], before)

    def test_followup_task_binding_only_completes_a_prior_plan_with_a_verified_index_encounter(self):
        initial = self.candidate(day='2026-07-01')
        first = self.publish(initial)
        other = self.publish({**initial, 'patient_id': 'SIM-FOREIGN-INDEX'})
        path = '/fhir/R4/Task/' + first['task']
        original = clinical.request('GET', path)
        inputs = copy.deepcopy(original['input'])
        index = next(i for i in inputs if i['type']['text'] == 'Index event')
        index['valueReference']['reference'] = 'Encounter/' + other['visits'][0]['encounter']
        inconsistent = self.update_task(first['task'], input=inputs)
        later = self.candidate(day='2026-10-01', field='later')
        receipt = self.publish(later)
        self.assertEqual(receipt['task_phase'], 'complete')
        self.assertEqual(receipt['matched_followups'], [])
        self.assertEqual(clinical.request('GET', path), inconsistent)

        repaired = self.update_task(first['task'], input=original['input'])
        request = clinical.request
        index_path = '/fhir/R4/Encounter/' + first['visits'][0]['encounter']

        def unavailable(method, url, body=None, extra=None):
            if method == 'GET' and url == index_path:
                raise RuntimeError('Synthetic index temporarily offline')
            return request(method, url, body, extra)

        checkpoints = []
        with patch.object(clinical, 'request', side_effect=unavailable):
            with self.assertRaisesRegex(RuntimeError, 'Task sources could not be verified'):
                self.publish(later, receipt, checkpoints.append)
        failed = checkpoints[-1]
        self.assertEqual((failed['task_phase'], failed['matched_followups'], failed['fields']),
                         ('failed', [], receipt['fields']))
        self.assertEqual(clinical.request('GET', path), repaired)
        retry = self.publish(later, failed)
        self.assertEqual((retry['task_phase'], retry['matched_followups'], retry['fields']),
                         ('complete', [first['task']], receipt['fields']))
        completed = clinical.request('GET', path)
        self.assertEqual((completed['status'], completed['output']),
                         ('completed', [self.visit_output('Encounter/' + receipt['visits'][0]['encounter'])]))
        self.assertEqual(self.publish(later, retry), retry)
        self.assertEqual(clinical.request('GET', path), completed)

    def test_retry_keeps_durable_fields_archived_during_later_lookup_failure(self):
        candidate = self.candidate()
        second = copy.deepcopy(candidate['visits'][0]['facts'][0])
        second.update(field_id='f2', code='c3', value='1.2', quote='C3 1.2 g/L')
        candidate['visits'][0]['facts'].append(second)
        self.client.post('/__synthetic__/fault', json={'mode': 'before_commit', 'field_id': 'f2', 'remaining': 1}).raise_for_status()
        checkpoints = []
        with self.assertRaises(RuntimeError):
            self.publish(candidate, sink=lambda state: checkpoints.append(copy.deepcopy(state)))
        partial = checkpoints[-1]
        completed = copy.deepcopy(partial['fields']['f1'])

        def fail_missing_field(fact, *args):
            self.assertEqual(fact['field_id'], 'f2', 'An archived field must not perform another lookup')
            raise RuntimeError('Synthetic receipt lookup unavailable')

        with patch.object(clinical, '_field_archive', side_effect=fail_missing_field) as archive:
            with self.assertRaisesRegex(RuntimeError, 'lookup unavailable'):
                self.publish(candidate, partial, lambda state: checkpoints.append(copy.deepcopy(state)))
        self.assertEqual(archive.call_count, 1)
        self.assertEqual(checkpoints[-1]['fields']['f1'], completed)
        self.assertEqual(checkpoints[-1]['fields']['f2']['state'], 'failed')

    def test_direct_completion_is_closed_and_queue_exposes_only_visit_evidence(self):
        first = self.publish(self.candidate(day='2026-07-01'))
        task = clinical.request('GET', '/fhir/R4/Task/' + first['task'])
        with self.assertRaisesRegex(ValueError, 'manual completion is disabled'):
            clinical.complete_task(task['id'], task['meta']['versionId'])
        current = clinical.request('GET', '/fhir/R4/Task/' + task['id'])
        self.assertEqual(current['status'], 'requested')
        self.assertNotIn('output', current)
        queued = next(item for item in clinical.tasks() if item['id'] == task['id'])
        self.assertEqual(queued['completion_mode'], 'reviewed-visit-only')
        self.assertEqual(queued['evidence'], [])
        later = self.publish(self.candidate(day='2026-10-01', field='later'))
        completed = next(item for item in clinical.tasks() if item['id'] == task['id'])
        self.assertEqual(completed['status'], 'completed')
        self.assertEqual(completed['evidence'], ['Encounter/' + later['visits'][0]['encounter']])

    @staticmethod
    def visit_output(reference, purpose='Reviewed follow-up visit'):
        return {'type': {'text': purpose}, 'valueReference': {'reference': reference}}

    def update_task(self, identity, **changes):
        path = '/fhir/R4/Task/' + identity
        task = clinical.request('GET', path)
        task.update(changes)
        return clinical.request('PUT', path, task, {'If-Match': 'W/"' + task['meta']['versionId'] + '"'})

    def test_followup_completion_preserves_task_outputs_and_appends_only_a_missing_reviewed_reference(self):
        for already_linked in (False, True):
            with self.subTest(already_linked=already_linked):
                # Imported out of order: the actual reviewed Encounter already exists on the FHIR server.
                initial = self.candidate(day='2026-07-01')
                later = self.candidate(day='2026-10-01', field='later')
                initial['patient_id'] = later['patient_id'] = 'SIM-OUTPUT-' + str(already_linked)
                later_receipt = self.publish(later, source='b' * 64)
                index = self.publish(initial)
                task_id = index['task']
                path = '/fhir/R4/Task/' + task_id
                ref = 'Encounter/' + later_receipt['visits'][0]['encounter']
                reviewed = self.visit_output(ref)
                original = [
                    {'type': {'text': 'Scheduling note'}, 'valueString': 'Retain the handoff',
                     'extension': [{'url': 'urn:example:synthetic-review', 'valueBoolean': True}]},
                    self.visit_output(ref, 'Scheduling reference'),
                    {'type': {'text': 'Scheduling count'}, 'valueInteger': 2},
                    self.visit_output('Encounter/' + index['visits'][0]['encounter'])
                ]
                if already_linked:
                    annotated = {**reviewed, 'id': 'existing-reviewed-link',
                                 'valueReference': {'reference': ref, 'display': 'Previously recorded visit'}}
                    original.insert(1, annotated)
                    original.append({**reviewed, 'id': 'historical-duplicate'})
                before = self.update_task(task_id, output=original)
                self.assertEqual(before['status'], 'requested')
                receipt = self.publish(later, later_receipt, source='b' * 64)
                after = clinical.request('GET', path)
                self.assertEqual(after['status'], 'completed')
                self.assertEqual(after['output'], original if already_linked else original + [reviewed])
                self.assertEqual(int(after['meta']['versionId']), int(before['meta']['versionId']) + 1)
                self.assertEqual(receipt['matched_followups'], [task_id])
                self.assertEqual(clinical.followup_task(task_id)['evidence'], [ref])
                retry = self.publish(later, receipt, source='b' * 64)
                self.assertEqual(retry['matched_followups'], [task_id])
                self.assertEqual(clinical.request('GET', path), after)

    def test_followup_completion_conflict_preserves_the_other_writer_on_explicit_retry(self):
        index = self.publish(self.candidate(day='2026-07-01'))
        identity = index['task']
        path = '/fhir/R4/Task/' + identity
        first = {'type': {'text': 'Handoff'}, 'valueString': 'First reviewer'}
        other = {'type': {'text': 'Second reviewer update'}, 'valueBoolean': True}
        before = self.update_task(identity, output=[first])
        request = clinical.request
        attempts, checkpoints = [], []

        def concurrent_write(method, target, body=None, extra=None):
            if method == 'PUT' and target == path:
                attempts.append(extra['If-Match'])
                if len(attempts) == 1:
                    newer = request('GET', path)
                    newer['output'].append(other)
                    request('PUT', path, newer, {'If-Match': 'W/"' + newer['meta']['versionId'] + '"'})
            return request(method, target, body, extra)

        later = self.candidate(day='2026-10-01', field='later')
        with patch.object(clinical, 'request', side_effect=concurrent_write):
            with self.assertRaisesRegex(RuntimeError, 'HTTP 412'):
                self.publish(later, sink=checkpoints.append, source='b' * 64)
        self.assertEqual(attempts, ['W/"' + before['meta']['versionId'] + '"'])
        newer = request('GET', path)
        self.assertEqual((newer['status'], newer['output']), ('requested', [first, other]))
        failed = checkpoints[-1]
        self.assertEqual(failed['fields']['later']['state'], 'archived')
        self.assertEqual((failed['task_phase'], failed['matched_followups']), ('failed', []))
        retry = self.publish(later, failed, source='b' * 64)
        completed = request('GET', path)
        reviewed = self.visit_output('Encounter/' + retry['visits'][0]['encounter'])
        self.assertEqual((completed['status'], completed['output']), ('completed', [first, other, reviewed]))
        self.assertEqual(int(completed['meta']['versionId']), int(newer['meta']['versionId']) + 1)
        self.assertEqual(retry['matched_followups'], [identity])

    def test_followup_completion_leaves_non_list_task_outputs_intact_for_explicit_recovery(self):
        index = self.publish(self.candidate(day='2026-07-01'))
        later = self.candidate(day='2026-10-01', field='later')
        path = '/fhir/R4/Task/' + index['task']
        progress = None
        for malformed in (None, {'type': {'text': 'Handoff'}, 'valueString': 'Retain me'}):
            with self.subTest(output=malformed):
                before = self.update_task(index['task'], status='requested', output=malformed)
                checkpoints = []
                with self.assertRaises((ValueError, RuntimeError)):
                    self.publish(later, progress, checkpoints.append, source='b' * 64)
                self.assertEqual(clinical.request('GET', path), before)
                progress = checkpoints[-1]
                self.assertEqual((progress['task_phase'], progress['matched_followups']), ('failed', []))
                self.assertEqual(progress['fields']['later']['state'], 'archived')
        preserved = {'type': {'text': 'Handoff'}, 'valueString': 'Retain me'}
        self.update_task(index['task'], output=[preserved])
        retry = self.publish(later, progress, source='b' * 64)
        reviewed = self.visit_output('Encounter/' + retry['visits'][0]['encounter'])
        self.assertEqual(clinical.request('GET', path)['output'], [preserved, reviewed])
        self.assertEqual(retry['matched_followups'], [index['task']])

    def test_only_verified_reviewed_visit_outputs_count_as_followup_evidence(self):
        first = self.publish(self.candidate(day='2026-07-01'))
        identity = first['task']
        first_ref = 'Encounter/' + first['visits'][0]['encounter']
        same_name = self.candidate(day='2026-10-01')
        same_name['patient_id'] = 'SIM-OTHER-PATIENT'
        foreign = 'Encounter/' + self.publish(same_name)['visits'][0]['encounter']
        other_days = [self.publish(self.candidate(day=day)) for day in ('2026-09-14', '2026-10-14')]
        outside = ['Encounter/' + item['visits'][0]['encounter'] for item in other_days]
        boundary = [self.publish(self.candidate(day=day)) for day in (first['window_start'], first['window_end'])]
        valid = ['Encounter/' + item['visits'][0]['encounter'] for item in boundary]
        # An otherwise valid encounter with an administrative purpose must never be dereferenced.
        wrong_purpose = 'Encounter/' + self.publish(self.candidate(day='2026-09-20'))['visits'][0]['encounter']
        invalid = [self.visit_output(wrong_purpose, 'Index visit for scheduling'), self.visit_output(first_ref),
                   self.visit_output(foreign), *(self.visit_output(ref) for ref in outside),
                   self.visit_output('Encounter/missing'), self.visit_output('Observation/synthetic'),
                   self.visit_output('Encounter/'), {'valueReference': {'reference': wrong_purpose}}]
        self.update_task(identity, status='completed', output=invalid)
        with patch.object(clinical, 'request', wraps=clinical.request) as reads:
            row = clinical.followup_task(identity)
        self.assertEqual((row['completion_mode'], row['evidence']), ('legacy-unverified', []))
        paths = [c.args[1] for c in reads.call_args_list]
        self.assertNotIn('/fhir/R4/' + wrong_purpose, paths)
        self.assertNotIn('/fhir/R4/Observation/synthetic', paths)
        self.assertNotIn('/fhir/R4/Encounter/', paths)
        self.update_task(identity, output=[*invalid, self.visit_output(valid[0]), self.visit_output(valid[0]), self.visit_output(valid[1])])
        row = clinical.followup_task(identity)
        self.assertEqual(row['completion_mode'], 'reviewed-visit-only')
        self.assertCountEqual(row['evidence'], valid)

    def test_followup_evidence_validates_encounter_identity_dates_and_index_event(self):
        first = self.publish(self.candidate(day='2026-07-01'))
        followup = self.publish(self.candidate(day='2026-10-01'))
        reference = 'Encounter/' + followup['visits'][0]['encounter']
        original = clinical.request
        encounter = original('GET', '/fhir/R4/' + reference)

        def project_with(resource):
            def read(method, path, *args):
                if method == 'GET' and path == '/fhir/R4/' + reference:
                    return resource
                return original(method, path, *args)
            with patch.object(clinical, 'request', side_effect=read):
                return clinical.followup_task(first['task'])

        for start in (first['window_start'] + 'T00:01:00+14:00', first['window_end'] + 'T23:59:00-11:00'):
            with self.subTest(start=start):
                self.assertEqual(project_with({**encounter, 'period': {'start': start}})['evidence'], [reference])
        for changes in ({'id': 'another-id'}, {'resourceType': 'Patient'}, {'status': 'planned'},
                        {'subject': {}}, {'period': {}}, {'period': {'start': '2026-09-31'}},
                        {'period': {'start': '2026-10-01T08:30:00'}}):
            with self.subTest(changes=changes):
                row = project_with({**encounter, **changes})
                self.assertEqual((row['completion_mode'], row['evidence']), ('legacy-unverified', []))

        task = original('GET', '/fhir/R4/Task/' + first['task'])
        index_day = next(i for i in task['input'] if i['type']['text'] == 'Index visit date')
        index_event = next(i for i in task['input'] if i['type']['text'] == 'Index event')
        for changes in ({'input': [index_day, {**index_event, 'valueReference': {'reference': reference}}]},
                        {'input': [index_event]}, {'input': [index_day, index_day, index_event]},
                        {'input': [{**index_day, 'valueDate': '2026-10-01'}, index_event]},
                        {'restriction': {'period': {'start': '2026-09-31', 'end': first['window_end']}}}):
            with self.subTest(changes=changes):
                original_bounds = {'input': task['input'], 'restriction': task['restriction']}
                self.update_task(first['task'], **(original_bounds | changes))
                row = clinical.followup_task(first['task'])
                self.assertEqual((row['completion_mode'], row['evidence']), ('legacy-unverified', []))

    def test_followup_evidence_shares_encounter_reads_only_within_one_queue_read(self):
        first = self.publish(self.candidate(day='2026-07-01'))
        second = self.publish(self.candidate(day='2026-07-02'))
        later = self.publish(self.candidate(day='2026-10-01'))
        completed = (first['task'], second['task'])
        reference = 'Encounter/' + later['visits'][0]['encounter']
        self.assertCountEqual(later['matched_followups'], completed)
        self.update_task(first['task'], output=[self.visit_output(reference)] * 2)
        same_name = self.candidate(day='2026-07-01')
        same_name['patient_id'] = 'SIM-CACHE-OTHER'
        foreign_task = self.publish(same_name)['task']
        self.update_task(foreign_task, status='completed', output=[self.visit_output(reference)])
        # An active task may have a stale output from a prior edit; do not project it as evidence.
        self.update_task(later['task'], output=[self.visit_output(reference)])
        original = clinical.request
        reads, available = [], False

        def read(method, path, *args):
            if method == 'GET' and path == '/fhir/R4/' + reference:
                reads.append(path)
                if not available:
                    raise RuntimeError('Synthetic Encounter temporarily unavailable')
            return original(method, path, *args)

        with patch.object(clinical, 'request', side_effect=read):
            for available in (False, True):
                previous = len(reads)
                rows = {r['id']: r for r in clinical.tasks()}
                self.assertEqual(len(reads) - previous, 1)
                for identity in completed:
                    self.assertEqual(rows[identity]['evidence'], [reference] if available else [])
                    self.assertEqual(rows[identity]['completion_mode'], 'reviewed-visit-only' if available else 'legacy-unverified')
                self.assertEqual((rows[foreign_task]['completion_mode'], rows[foreign_task]['evidence']), ('legacy-unverified', []))
                self.assertEqual((rows[later['task']]['completion_mode'], rows[later['task']]['evidence']), ('reviewed-visit-only', []))


if __name__ == '__main__':
    unittest.main()
