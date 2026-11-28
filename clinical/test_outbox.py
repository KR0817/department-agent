"""Queue behavior against fresh synthetic SQLite stores; no clinical services."""
import copy
import contextlib
from concurrent.futures import ThreadPoolExecutor
import json
import pathlib
import sqlite3
import tempfile
import unittest

import outbox


def candidate(patient='SIM-001', date='2026-10-23', name='Synthetic patient'):
    return {'patient_id': patient, 'name': name, 'visits': [
        {'date': date, 'event_id': 'am', 'facts': [{'code': 'pain', 'value': '3'}]},
        {'date': date, 'event_id': 'pm', 'facts': [{'code': 'igg', 'value': '18.2'}]}]}


def receipt(task='synthetic-task', start='2027-01-07', end='2027-02-04'):
    return {'task': task, 'window_start': start, 'window_end': end}


def bound_task(row, status='requested', **changes):
    return {'id': row['task_id'], 'status': status, 'completion_mode': 'reviewed-visit-only',
            'binding': {'status': 'verified', 'patient_id': row['patient_id'], 'index_date': row['index_date']},
            **changes}


def payload(row, **changes):
    return {**{key: row[key] for key in ('revision', 'due_date', 'message', 'status')},
            'reason': 'Synthetic operator decision', **changes}


class OutboxTests(unittest.TestCase):
    def setUp(self):
        self.prior_database = outbox.DATABASE
        self.temp = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.temp.name) / 'jobs.sqlite'
        outbox.initialize(self.path)

    def tearDown(self):
        outbox.DATABASE = self.prior_database
        self.temp.cleanup()

    def assert_error(self, status, function, *args):
        with self.assertRaises(outbox.OutboxError) as caught:
            function(*args)
        self.assertEqual(caught.exception.status, status)

    def audit(self):
        with contextlib.closing(sqlite3.connect(self.path)) as con:
            con.row_factory = sqlite3.Row
            return [dict(row) for row in con.execute('SELECT * FROM outbox_audit ORDER BY id')]

    def test_same_day_events_and_sources_share_obligation(self):
        first = outbox.candidate_ready('job-a', candidate())
        self.assertEqual(first, outbox.candidate_ready('job-a', candidate()))
        linked = outbox.candidate_ready('job-b', candidate())
        self.assertEqual(linked['id'], first['id'])
        self.assertEqual(linked['job_id'], 'job-a')
        self.assertEqual(linked['revision'], first['revision'] + 1)
        with contextlib.closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(json.loads(con.execute('SELECT job_ids FROM followup_outbox').fetchone()[0]), ['job-a', 'job-b'])
        outbox.candidate_ready('job-c', candidate(patient='SIM-002'))
        outbox.candidate_ready('job-d', candidate(date='2026-10-24'))
        self.assertEqual(len(outbox.rows()), 3)

    def test_latest_visit_and_pure_correction(self):
        source = candidate()
        source['visits'].append(candidate(date='2026-12-01')['visits'][0])
        source['visits'].append({'date': '2026-12-15', 'facts': [{'correction_of': 'earlier-item'}]})
        item = outbox.candidate_ready('job-a', source, 30)
        self.assertEqual(item['index_date'], '2026-12-01')
        self.assertEqual(item['due_date'], '2026-12-31')
        correction = copy.deepcopy(candidate(patient='SIM-CORRECTION'))
        for visit in correction['visits']:
            for fact in visit['facts']:
                fact['correction_of'] = 'old-observation'
        self.assertIsNone(outbox.candidate_ready('job-correction', correction))
        self.assertIsNone(outbox.publication_ready('job-correction', correction, receipt()))
        self.assertIsNone(outbox.publication_ready('job-empty', candidate(), {'task': None}))
        self.assertEqual(len(outbox.rows()), 1)

    def test_rescheduled_obligations_keep_their_own_source_visit_dates(self):
        expected = {}
        for job, visit in [('job-first', '2026-10-22'), ('job-second', '2026-10-29')]:
            item = outbox.candidate_ready(job, candidate(date=visit))
            edited = outbox.edit(item['id'], payload(item, due_date='2027-03-04'), 'reviewer-1')
            self.assertEqual((edited['index_date'], edited['due_date']), (visit, '2027-03-04'))
            self.assert_error(422, outbox.edit, item['id'], payload(edited, index_date='2026-11-01'), 'reviewer-1')
            expected[item['id']] = visit
        self.assertEqual({row['id']: row['index_date'] for row in outbox.rows()}, expected)

    def test_readable_source_ids_preserve_primary_and_survive_legacy_rows(self):
        primary = outbox.candidate_ready('job-z', candidate())
        linked = outbox.candidate_ready('job-a', candidate())
        self.assertEqual(linked['sources'], [
            {'job_id': 'job-z', 'filename': None}, {'job_id': 'job-a', 'filename': None}])
        with contextlib.closing(sqlite3.connect(self.path)) as con:
            for stored, expected in [('["job-a","job-a",null,"job-z"]', ['job-z', 'job-a']),
                                     ('null', ['job-z']), ('', ['job-z'])]:
                with self.subTest(stored=stored):
                    with con:
                        con.execute('UPDATE followup_outbox SET job_ids=? WHERE id=?', (stored, primary['id']))
                    self.assertEqual([source['job_id'] for source in outbox.rows()[0]['sources']], expected)

    def test_publication_is_idempotent_and_task_unique(self):
        draft = outbox.candidate_ready('job-a', candidate())
        item = outbox.publication_ready('job-a', candidate(), receipt())
        self.assertEqual(item['id'], draft['id'])
        self.assertEqual(item['status'], 'pending_send')
        self.assertEqual(item['due_date'], '2027-01-21')
        history = self.audit()
        self.assertEqual(item, outbox.publication_ready('job-a', candidate(), receipt()))
        self.assertEqual(history, self.audit())
        self.assert_error(409, outbox.publication_ready, 'job-other', candidate(patient='SIM-002'), receipt())
        self.assert_error(409, outbox.publication_ready, 'job-a', candidate(), receipt(task='different-task'))
        self.assertEqual(outbox.rows(), [item])

    def test_cancelled_draft_remains_cancelled_on_publication_and_retry(self):
        item = outbox.candidate_ready('job-a', candidate())
        cancelled = outbox.edit(item['id'], payload(item, status='cancelled'), 'reviewer-1')
        published = outbox.publication_ready('job-a', candidate(), receipt())
        self.assertEqual(published['status'], 'cancelled')
        self.assertEqual(published['task_id'], 'synthetic-task')
        self.assertEqual(published, outbox.publication_ready('job-a', candidate(), receipt()))
        self.assertEqual(outbox.candidate_ready('job-b', candidate())['status'], 'cancelled')
        self.assertLess(cancelled['revision'], published['revision'])

    def test_old_receipt_verifies_before_establishing_a_missing_link(self):
        item = outbox.candidate_ready('primary-job', candidate())
        archived = {**receipt(), 'patient': 'fhir-a'}
        expected = {**item, 'task_id': archived['task']}
        task = bound_task(expected, patient='Patient/fhir-a')
        before = self.audit()
        for status, authority in [
            (409, {**task, 'patient': 'Patient/fhir-b'}),
            (409, {**task, 'binding': {**task['binding'], 'index_date': '2026-10-22'}}),
            (503, None),
        ]:
            with self.subTest(authority=authority):
                with self.assertRaises(outbox.OutboxError) as error:
                    outbox.publication_ready('archived-job', candidate(), archived, read_task=lambda _: authority)
                self.assertEqual(error.exception.status, status)
        self.assertEqual(outbox.rows(), [item])
        self.assertEqual(self.audit(), before)
        reads = []
        def read_while_draft_is_cancelled(task_id):
            reads.append(task_id)
            outbox.edit(item['id'], payload(item, status='cancelled'), 'other-reviewer')
            return task
        linked = outbox.publication_ready('archived-job', candidate(), archived,
                                          read_task=read_while_draft_is_cancelled)
        self.assertEqual((linked['task_id'], linked['status']), (archived['task'], 'cancelled'))
        audit_after_link = self.audit()
        self.assertEqual(outbox.publication_ready('archived-job', candidate(), archived,
                                                 read_task=read_while_draft_is_cancelled), linked)
        self.assertEqual(reads, [archived['task']])
        self.assertEqual(self.audit(), audit_after_link)

    def test_manual_edits_survive_retries_and_audit_is_append_only(self):
        item = outbox.publication_ready('job-a', candidate(), receipt())
        old_audit = self.audit()
        edited = outbox.edit(item['id'], payload(item, message='Updated synthetic follow-up', due_date='2027-01-25'),
                             'reviewer-2', read_task=lambda _: bound_task(item))
        self.assert_error(409, outbox.edit, item['id'], payload(item, status='cancelled'), 'reviewer-3')
        self.assertEqual(edited, outbox.publication_ready('job-a', candidate(), receipt()))
        current_audit = self.audit()
        self.assertEqual(current_audit[:-1], old_audit)
        self.assertEqual(current_audit[-1]['actor'], 'reviewer-2')
        self.assertEqual(json.loads(current_audit[-1]['detail'])['before']['message'], item['message'])

    def test_changed_review_interval_updates_default_but_preserves_user_due(self):
        first = outbox.candidate_ready('job-a', candidate())
        outbox.edit(first['id'], payload(first, due_date='2026-11-25'), 'reviewer-1')
        result = outbox.publication_ready('job-a', candidate(), receipt(start='2026-11-08', end='2026-12-06'))
        self.assertEqual(result['due_date'], '2026-11-25')
        self.assertEqual(result['window_start'], '2026-11-08')
        second = outbox.publication_ready('job-b', candidate(patient='SIM-002'),
                                          receipt(task='task-b', start='2026-11-08', end='2026-12-06'))
        self.assertEqual(second['due_date'], '2026-11-22')

    def test_pending_save_reads_linked_task_and_rejects_unusable_state_without_writing(self):
        row = outbox.publication_ready('job-a', candidate(), receipt())
        row = outbox.edit(row['id'], payload(row, status='cancelled'), 'reviewer')
        edits = payload(row, status='pending_send')
        before = self.audit()
        for status, task in [
            (409, bound_task(row, state))
            for state in ('cancelled', 'entered-in-error', 'completed', 'on-hold', 'rejected', 'failed', 'draft')
        ] + [(503, None), (503, {'id': row['task_id'], 'status': 'requested', 'completion_mode': 'unsupported'}),
             (503, {'id': 'other-task', 'status': 'requested', 'completion_mode': 'reviewed-visit-only'})]:
            with self.subTest(task=task), self.assertRaises(outbox.OutboxError) as error:
                outbox.edit(row['id'], edits, 'reviewer', read_task=lambda _: task)
            self.assertEqual(error.exception.status, status)
        self.assertEqual(outbox.rows(), [row])
        self.assertEqual(self.audit(), before)
        reads = []
        def active(task_id):
            reads.append(task_id)
            return bound_task(row)
        restored = outbox.edit(row['id'], edits, 'reviewer', read_task=active)
        self.assertEqual(reads, [row['task_id']])
        self.assertEqual((restored['status'], restored['revision']), ('pending_send', row['revision'] + 1))

    def test_concurrent_edit_during_task_read_preserves_the_winning_revision(self):
        row = outbox.publication_ready('job-a', candidate(), receipt())
        def read_while_another_operator_cancels(task_id):
            outbox.edit(row['id'], payload(row, status='cancelled'), 'other-reviewer')
            return bound_task(row)
        before = self.audit()
        with self.assertRaises(outbox.OutboxError) as error:
            outbox.edit(row['id'], payload(row), 'reviewer', read_task=read_while_another_operator_cancels)
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(outbox.rows()[0]['status'], 'cancelled')
        self.assertEqual([a['actor'] for a in self.audit()[len(before):]], ['other-reviewer'])

    def test_pending_requires_reviewed_task_and_no_delivered_status(self):
        item = outbox.candidate_ready('job-a', candidate())
        for state in ('pending_send', 'delivered', 'sent', 'completed'):
            self.assert_error(422, outbox.edit, item['id'], payload(item, status=state), 'reviewer-1')
        self.assertEqual(outbox.rows(), [item])
        with contextlib.closing(sqlite3.connect(self.path)) as con:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("UPDATE followup_outbox SET status='delivered'")

    def test_completion_needs_reviewed_encounter_evidence_and_is_read_only(self):
        item = outbox.publication_ready('job-a', candidate(), receipt())
        for task in ({'id': 'synthetic-task', 'status': 'completed'},
                     {'id': 'synthetic-task', 'status': 'completed', 'completion_mode': 'reviewed-visit-only', 'evidence': []},
                     {'id': 'synthetic-task', 'status': 'delivered'}):
            self.assertEqual(outbox.sync_tasks([task]), [item])
        completed = outbox.sync_tasks([bound_task(item, 'completed', evidence=['Encounter/synthetic-visit'])])[0]
        self.assertEqual(completed['status'], 'completed')
        self.assert_error(409, outbox.edit, item['id'], payload(completed, status='draft'), 'reviewer-1')
        self.assertEqual(outbox.publication_ready('job-a', candidate(), receipt()), completed)
        self.assertEqual(outbox.sync_tasks([]), [completed])

    def test_clinical_cancellation_closes_without_delivery_or_reactivation(self):
        item = outbox.publication_ready('job-a', candidate(), receipt())
        cancelled = outbox.sync_tasks([bound_task(item, 'cancelled')])[0]
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertEqual(outbox.sync_tasks([{'id': item['task_id'], 'status': 'requested'}]), [cancelled])
        self.assertEqual(outbox.publication_ready('job-a', candidate(), receipt()), cancelled)

    def test_pending_save_compares_the_card_patient_and_index_date_before_editing(self):
        row = outbox.publication_ready('job-a', candidate(), receipt())
        row = outbox.edit(row['id'], payload(row, status='draft', message='Retained draft'), 'reviewer')
        desired = payload(row, status='pending_send', message='Proposed amendment')
        before = self.audit()
        matching = bound_task(row)
        for gate, task in (
            ('mismatch', bound_task(row, binding={**matching['binding'], 'patient_id': 'SIM-OTHER'})),
            ('mismatch', bound_task(row, binding={**matching['binding'], 'index_date': '2026-10-22'})),
            ('mismatch', bound_task(row, binding={'status': 'mismatch'})),
            ('unverified', bound_task(row, binding={'status': 'unverified'})),
            ('unverified', {k: v for k, v in matching.items() if k != 'binding'}),
        ):
            with self.subTest(gate=gate, task=task):
                with self.assertRaises(outbox.OutboxError) as error:
                    outbox.edit(row['id'], desired, 'reviewer', read_task=lambda _: task)
                self.assertEqual(error.exception.status, 409 if gate == 'mismatch' else 503)
                self.assertEqual(outbox.pending_send_gate(row, task), gate)
        self.assertEqual(outbox.rows(), [row])
        self.assertEqual(self.audit(), before)
        cancelled = outbox.edit(row['id'], payload(row, status='cancelled'), 'reviewer')
        self.assertEqual(cancelled['message'], 'Retained draft')
        self.assertEqual(cancelled['status'], 'cancelled')

    def test_sync_and_historical_completions_check_each_linked_card(self):
        first = outbox.publication_ready('job-morning', candidate(), receipt())
        shared = outbox.publication_ready('job-afternoon', candidate(), receipt())
        self.assertEqual(first['id'], shared['id'])
        other = outbox.publication_ready('job-b', candidate(patient='SIM-002'), receipt(task='task-b'))
        good = bound_task(shared, 'completed', evidence=['Encounter/valid'])
        wrong = {**good, 'id': other['task_id']}
        before = self.audit()
        for state in ('cancelled', 'entered-in-error', 'completed'):
            self.assertEqual(outbox.pending_send_gate(other, {**wrong, 'status': state}), 'mismatch')
            outbox.sync_tasks([{**wrong, 'status': state}])
        self.assertEqual(before, self.audit())
        synced = {row['id']: row for row in outbox.sync_tasks([good, wrong])}
        self.assertEqual(synced[other['id']], other)
        completed = synced[shared['id']]
        self.assertEqual(completed['status'], 'completed')
        self.assertEqual(outbox.completion_review(completed, good), 'verified')
        self.assertEqual(outbox.completion_review(other, wrong), 'unverified')
        replaced = bound_task(shared, 'completed', binding=bound_task(other)['binding'], evidence=['Encounter/other'])
        audit = self.audit()
        self.assertEqual(outbox.completion_review(completed, replaced), 'unverified')
        outbox.sync_tasks([replaced])
        self.assertEqual(audit, self.audit())
        self.assertEqual(next(row for row in outbox.rows() if row['id'] == shared['id']), completed)

    def test_input_validation_rolls_back_without_changing_history(self):
        item = outbox.candidate_ready('job-a', candidate())
        initial = self.audit()
        for changes in ({'due_date': '2026-02-30'}, {'due_date': '20260101'}, {'message': ''},
                        {'reason': ' '}, {'revision': True}, {'actor': 'forged'}):
            self.assert_error(422, outbox.edit, item['id'], payload(item, **changes), 'reviewer-1')
        self.assert_error(409, outbox.candidate_ready, 'job-b', candidate(name='Other synthetic person'))
        self.assert_error(422, outbox.candidate_ready, 'job-b', candidate(), 0)
        self.assert_error(422, outbox.publication_ready, 'job-b', candidate(), receipt(start='2027-03-01'))
        self.assertEqual(initial, self.audit())
        self.assertEqual(outbox.rows(), [item])

    def relink_fixture(self):
        row = outbox.publication_ready('source-a', candidate(), receipt('old-task'))
        row = outbox.edit(row['id'], payload(row, status='cancelled', due_date='2027-03-01',
                                            message='Existing plan text'), 'reviewer')
        old = bound_task(row, binding={'status': 'mismatch'})
        target = bound_task({**row, 'task_id': 'new-task'}, 'completed', version='v2',
                            window={'start': '2027-03-06', 'end': '2027-03-17'})
        callbacks = {'read_task': lambda _: old, 'find_tasks': lambda patient, day: [target]}
        request = {'revision': row['revision'], 'old_task_id': 'old-task', 'new_task_id': 'new-task',
                   'task_version': 'v2', 'reason': 'Reviewed both source visits'}
        return row, old, target, callbacks, request

    def test_relink_changes_only_pointer_window_and_audit_then_replays_original_receipt(self):
        row, _, _, callbacks, request = self.relink_fixture()
        before = self.audit()
        preview = outbox.relink_preview(row['id'], **callbacks)
        self.assertEqual(preview, {'revision': row['revision'], 'patient_id': row['patient_id'],
            'index_date': row['index_date'], 'old_task_id': 'old-task', 'new_task_id': 'new-task',
            'window_start': '2027-03-06', 'window_end': '2027-03-17', 'task_version': 'v2', 'task_status': 'completed'})
        self.assertEqual((outbox.rows(), self.audit()), ([row], before))
        changed = outbox.relink(row['id'], request, 'reviewer', **callbacks)
        self.assertEqual(changed, {**row, 'revision': row['revision'] + 1, 'updated_at': changed['updated_at'],
                                   'task_id': 'new-task', 'window_start': '2027-03-06', 'window_end': '2027-03-17'})
        audit = self.audit()
        self.assertEqual(len(audit), len(before) + 1)
        self.assertEqual((audit[-1]['actor'], audit[-1]['event']), ('reviewer', 'task_relinked'))
        self.assertEqual(json.loads(audit[-1]['detail']), request)
        def no_read(*args):
            self.fail('An exact retry cannot require another clinical read')
        self.assertEqual(outbox.relink(row['id'], request, 'reviewer', read_task=no_read, find_tasks=no_read), changed)
        for actor, edits in [('other-reviewer', {}), ('reviewer', {'reason': 'Changed reason'}),
                             ('reviewer', {'task_version': 'v3'})]:
            with self.subTest(actor=actor, edits=edits):
                with self.assertRaises(outbox.OutboxError) as caught:
                    outbox.relink(row['id'], {**request, **edits}, actor, **callbacks)
                self.assertEqual(caught.exception.status, 409)
        self.assertEqual(outbox.publication_ready('source-a', candidate(), receipt('old-task'), read_task=no_read), changed)
        with self.assertRaises(outbox.OutboxError):
            outbox.publication_ready('unrelated-source', candidate(), receipt('old-task'), read_task=no_read)
        self.assertEqual(self.audit(), audit)
        later = outbox.edit(row['id'], payload(changed, status='draft'), 'reviewer')
        with self.assertRaises(outbox.OutboxError) as stale:
            outbox.relink(row['id'], request, 'reviewer', **callbacks)
        self.assertEqual((stale.exception.status, outbox.rows()), (409, [later]))

    def test_task_link_history_is_read_only_and_scoped_to_one_card(self):
        row, _, target, callbacks, request = self.relink_fixture()
        self.assertEqual(outbox.relink_history(row['id']), {'item_id': row['id'], 'corrections': []})
        self.assert_error(404, outbox.relink_history, 'unknown-card')
        first = outbox.relink(row['id'], request, 'first-reviewer', **callbacks)
        row = outbox.edit(row['id'], payload(first, status='draft'), 'editing-reviewer')
        next_request = {**request, 'revision': row['revision'], 'old_task_id': row['task_id'],
                        'new_task_id': 'final-task', 'reason': 'Second synthetic correction'}
        second = outbox.relink(row['id'], next_request, 'second-reviewer',
                               read_task=lambda _: bound_task(row, binding={'status': 'mismatch'}),
                               find_tasks=lambda *_: [{**target, 'id': 'final-task'}])
        outbox.sync_tasks([bound_task(second, 'completed', evidence=['Encounter/final'])])
        other = outbox.publication_ready('other-job', candidate(patient='SIM-002'), receipt('other-old'))
        other_request = {**request, 'revision': other['revision'], 'old_task_id': 'other-old',
                         'new_task_id': 'other-new', 'reason': 'Other card only'}
        outbox.relink(other['id'], other_request, 'other-reviewer',
                      read_task=lambda _: bound_task(other, binding={'status': 'mismatch'}),
                      find_tasks=lambda *_: [{**target, 'id': 'other-new', 'binding': bound_task(other)['binding']}])
        before = (outbox.rows(), self.audit())
        self.assertEqual(next(i['status'] for i in before[0] if i['id'] == row['id']), 'completed')
        expected = []
        for saved, command, reviewer in [(second, next_request, 'second-reviewer'), (first, request, 'first-reviewer')]:
            expected.append({'revision': saved['revision'], 'at': saved['updated_at'], 'actor': reviewer,
                             'reason': command['reason'], 'old_task_id': command['old_task_id'],
                             'new_task_id': command['new_task_id']})
        self.assertEqual(outbox.relink_history(row['id']), {'item_id': row['id'], 'corrections': expected})
        self.assertEqual(len(outbox.relink_history(other['id'])['corrections']), 1)
        self.assertEqual((outbox.rows(), self.audit()), before)

    def test_relink_requires_a_confirmed_mismatch_and_one_verified_replacement(self):
        row, old, target, callbacks, request = self.relink_fixture()
        before = self.audit()
        for code, linked, found in [
            (409, bound_task(row), [target]), (503, None, [target]), (409, old, []), (409, old, [target, target]),
            (503, old, None), (503, old, [{**target, 'binding': {'status': 'unverified'}}]),
            (409, old, [{**target, 'binding': {'status': 'mismatch'}}]),
            (409, old, [{**target, 'status': 'entered-in-error'}]), (409, old, [{**target, 'status': 'local-unknown'}]),
            (409, old, [{**target, 'version': ''}]), (409, old, [{**target, 'window': {'start': '2027-04-31'}}]),
            (409, old, [{**target, 'window': {'start': '2027-04-03','end': '2027-04-02'}}]),
        ]:
            with self.subTest(code=code, found=found):
                with self.assertRaises(outbox.OutboxError) as caught:
                    outbox.relink_preview(row['id'], read_task=lambda _: linked, find_tasks=lambda *_: found)
                self.assertEqual(caught.exception.status, code)
        for field, value in [('task_version', 'old-version'), ('new_task_id', 'different')]:
            with self.subTest(field=field):
                with self.assertRaises(outbox.OutboxError) as caught:
                    outbox.relink(row['id'], {**request, field: value}, 'reviewer', **callbacks)
                self.assertEqual(caught.exception.status, 409)
        self.assertEqual((outbox.rows(), self.audit()), ([row], before))
        self.assertEqual(outbox.relink_preview(row['id'], **callbacks)['task_version'], 'v2')

    def test_relink_rechecks_revision_and_competing_target_claims_after_clinical_reads(self):
        row, _, target, callbacks, request = self.relink_fixture()
        def concurrent_edit(*_):
            outbox.edit(row['id'], payload(row, message='Other reviewer amendment'), 'other')
            return [target]
        with self.assertRaises(outbox.OutboxError) as stale:
            outbox.relink(row['id'], request, 'reviewer', **{**callbacks, 'find_tasks': concurrent_edit})
        self.assertEqual(stale.exception.status, 409)
        current = outbox.rows()[0]
        self.assertEqual(current['message'], 'Other reviewer amendment')
        def competing_claim(*_):
            outbox.publication_ready('source-b', candidate(patient='SIM-OTHER'), receipt('new-task'))
            return [target]
        with self.assertRaises(outbox.OutboxError) as occupied:
            outbox.relink(row['id'], {**request, 'revision': current['revision']}, 'reviewer',
                          **{**callbacks, 'find_tasks': competing_claim})
        self.assertEqual(occupied.exception.status, 409)
        self.assertEqual(next(r for r in outbox.rows() if r['id'] == row['id']), current)
        self.assertFalse(any(entry['event'] == 'task_relinked' for entry in self.audit()))

    def test_identical_concurrent_relinks_write_once_and_free_the_previous_task(self):
        row, _, target, callbacks, request = self.relink_fixture()
        winner = []
        def concurrent_retry(*_):
            winner.append(outbox.relink(row['id'], request, 'reviewer', **callbacks))
            return [target]
        answer = outbox.relink(row['id'], request, 'reviewer', **{**callbacks, 'find_tasks': concurrent_retry})
        self.assertEqual(winner, [answer])
        self.assertEqual(sum(entry['event'] == 'task_relinked' for entry in self.audit()), 1)
        other = outbox.publication_ready('other-source', candidate(patient='SIM-OTHER'), receipt('old-task'))
        before = self.audit()
        # Original immutable receipts still replay after another patient rightfully claims their former ID.
        self.assertEqual(outbox.publication_ready('source-a', candidate(), receipt('old-task'),
                                                 read_task=lambda _: None), answer)
        self.assertEqual({r['id']: r['task_id'] for r in outbox.rows()},
                         {other['id']: 'old-task', answer['id']: 'new-task'})
        self.assertEqual(before, self.audit())

    def test_concurrent_sources_do_not_duplicate_obligations(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda index: outbox.candidate_ready('job-' + str(index), candidate()), range(8)))
        self.assertEqual(len({item['id'] for item in results}), 1)
        self.assertEqual(len(outbox.rows()), 1)
        with contextlib.closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(len(json.loads(con.execute('SELECT job_ids FROM followup_outbox').fetchone()[0])), 8)


if __name__ == '__main__':
    unittest.main()
