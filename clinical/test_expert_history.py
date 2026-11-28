"""Kill a simulated in-flight expert process and recover its independent receipts."""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import expert_graph
from department_knowledge import Knowledge
from department_sources import load_package
from expert_history import ExpertHistory
from test_department_consultation import CATALOG, INDEX, ROOT, payload
from test_expert_graph import KIMI_CONFIG, fake_completion
import test_workbench_http as host


def synthetic_service(path):
    load_package('app', ROOT / 'knowledge/app')
    adapter = Knowledge(ROOT / 'knowledge', 'fulltext', history_path=path)
    adapter.catalog = Mock(return_value=CATALOG)
    index = copy.deepcopy(INDEX)
    index['sources'][0]['pmid'] = '99999999'
    adapter._consultation_index = index
    return adapter, {expert_graph.passage_binding(index['sources'][0], index['chunks'][0])}


def saved_html_history(root, owner):
    service, _ = synthetic_service(root / 'expert-history.sqlite')
    from app import extractive, fulltext

    index = service._consultation_index
    source, chunk = index['sources'][0], index['chunks'][0]
    carrier = root / 'synthetic-section.html'
    carrier.write_bytes(('<article>' + chunk['text'] + '</article>').encode())
    source.update(html_path=carrier.name, html_sha256=fulltext.file_hash(carrier))
    chunk.update(section_id='section-1', section_text_sha256=hashlib.sha256(chunk['text'].encode()).hexdigest(),
                 section_start=0, section_end=len(chunk['text']))
    index['sections'] = [{'section_id': chunk['section_id'], 'source_id': source['id'],
                          'locator': 'Synthetic section', 'text': chunk['text']}]
    index['sha256'] = fulltext.canonical_hash({k: v for k, v in index.items() if k != 'sha256'})
    service._extractor = extractive.make_extractor(index, transport=Mock(side_effect=AssertionError('Extraction forbidden')))
    del service.catalog  # Use the adapter's real catalog with the seeded extractor.
    steps = {role: {'delivery': 'pending'} for role in expert_graph.ROLES}
    steps['evidence'] = {'delivery': 'finished', 'receipt': {'status': 'completed'},
                         'report': {'claims': [{'text': 'Synthetic report retained.', 'passage_id': chunk['id']}]}}
    archive = {'job_id': 'synthetic-history', 'subject': 'Example', 'question': 'Synthetic question',
               'index_sha256': index['sha256'], 'created_at': '2026-11-19T00:00:00Z', 'status': 'interrupted',
               'execution': 'all_kimi', 'role_models': {}, 'steps': steps,
               'bindings': {chunk['id']: expert_graph.passage_binding(source, chunk)}}
    service._history.save(owner, archive)
    return service, archive, carrier


def interrupted_process(path, owner):
    service, approved = synthetic_service(path)
    waiting = threading.Event()

    def remote(request, role, **kwargs):
        if role == 'evidence':
            waiting.set()
            threading.Event().wait(30)
            raise AssertionError('Process must have exited')
        assert role == 'tcm'
        return {**fake_completion(request), 'reported_model': KIMI_CONFIG['model']}

    with (patch('department_llm.model_configuration', return_value=KIMI_CONFIG),
          patch.object(expert_graph, 'model_configuration', return_value=KIMI_CONFIG),
          patch.object(expert_graph, 'load_scope', return_value=approved),
          patch.object(expert_graph, 'api_expert_completion', side_effect=remote),
          patch('app.extractive.check_context'),
          patch.object(expert_graph, 'local_completion', side_effect=AssertionError('Local model forbidden'))):
        job = service.collaborate(payload(provider='kimi', expert_mode='all_kimi', public_topic_confirmed=True,
                                          public_evidence_confirmed=True), owner)
        assert waiting.wait(5), 'Parallel evidence call was not started'
        for _ in range(300):
            row = service._history.records(owner, job['job_id'])[0]
            if row['steps']['tcm']['delivery'] == 'finished':
                os._exit(0)  # Simulate loss of the whole process, including the provider waiter.
            time.sleep(.01)
        os._exit(2)


class HistoryHTTPTests(unittest.TestCase):
    setUp = host.WorkbenchHTTPTests.setUp
    tearDown = host.WorkbenchHTTPTests.tearDown
    new_client = host.WorkbenchHTTPTests.new_client
    setup_admin = host.WorkbenchHTTPTests.setup_admin

    def test_saved_source_requires_current_carrier_binding_scope_and_owner(self):
        self.setup_admin()
        owner = self.client.get('/api/auth/state').json()['user']['id']
        service, archive, carrier = saved_html_history(self.root, owner)
        index = service._consultation_index
        chunk = index['chunks'][0]
        route = '/api/department/knowledge/expert-history'
        detail = route + '/' + archive['job_id']
        scope = self.root / 'approved.json'
        approved = list(archive['bindings'].values())
        summary = {key: archive[key] for key in ('job_id', 'subject', 'created_at', 'status')}

        def set_scope(bindings):
            scope.write_text(json.dumps({'schema': 'public-passages-v1', 'index_sha256': index['sha256'],
                                         'bindings': bindings}), encoding='utf-8')

        def assert_changed():
            response = self.client.get(detail)
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json(), {'detail': 'historical_source_changed'})
            listing = self.client.get(route)
            self.assertEqual(listing.status_code, 200)
            self.assertEqual(listing.json(), {'jobs': [summary]})

        set_scope(approved)
        with (patch('department.service', return_value=service), patch('app.fulltext.ROOT', self.root),
              patch('department_llm.provider_catalog', return_value=[]),
              patch.dict(os.environ, {'DEPARTMENT_PUBLIC_PASSAGES': str(scope)}),
              patch.object(expert_graph, 'api_expert_completion', side_effect=AssertionError('Replay forbidden')) as api,
              patch.object(expert_graph, 'local_completion', side_effect=AssertionError('Replay forbidden')) as local):
            response = self.client.get(detail)
            self.assertEqual(response.status_code, 200)
            baseline = response.json()
            self.assertEqual(baseline['steps'], archive['steps'])
            self.assertNotIn('bindings', baseline)
            ref, = baseline['references']
            self.assertEqual((ref['id'], ref['quote'], ref['support_status']), (chunk['id'], chunk['text'], 'unassessed'))
            self.assertEqual(ref['page_url'], '/api/department/knowledge/section/' + chunk['id'])
            original = self.client.get(ref['page_url'])
            self.assertEqual(original.status_code, 200)
            self.assertIn(chunk['text'], original.text)

            raw = carrier.read_bytes()
            carrier.write_bytes(raw.replace(b'fictional', b'simulated'))
            assert_changed()
            carrier.write_bytes(raw)
            self.assertEqual(self.client.get(detail).json(), baseline)
            set_scope([])
            assert_changed()
            original_text = chunk['text']
            chunk['text'] += ' Changed indexed passage.'
            set_scope([*approved, expert_graph.passage_binding(index['sources'][0], chunk)])
            assert_changed()
            chunk['text'] = original_text
            set_scope(approved)
            self.assertEqual(self.client.get(detail).json(), baseline)

            self.client.post('/api/admin/users', json={'username': 'other', 'password': self.password, 'role': 'staff'}).raise_for_status()
            with self.new_client() as other:
                other.post('/api/auth/login', json={'username': 'other', 'password': self.password}).raise_for_status()
                self.assertEqual(other.get(route).json(), {'jobs': []})
                self.assertEqual(other.get(detail).status_code, 404)
            self.assertEqual(service._history.records(owner), [archive])
            self.assertEqual(list(self.root.rglob('*.html')), [carrier])
            api.assert_not_called()
            local.assert_not_called()

    def test_restart_session_history_permissions_and_revocation(self):
        route = '/api/department/knowledge/expert-history'
        self.assertEqual(self.client.get(route).status_code, 401)
        self.setup_admin()
        owner = self.client.get('/api/auth/state').json()['user']['id']
        path = self.root / 'expert-history.sqlite'
        subprocess.run([sys.executable, '-B', __file__, '--crash-child', str(path), owner], timeout=25, check=True)
        service, bindings = synthetic_service(path)
        self.client.post('/api/auth/logout', json={}).raise_for_status()
        self.client.post('/api/auth/login', json={'username': 'admin', 'password': self.password}).raise_for_status()
        with (patch('department.service', return_value=service), patch('app.extractive.check_context'),
              patch('public_evidence.load_scope', return_value=bindings) as scope,
              patch.object(expert_graph, 'api_expert_completion', side_effect=AssertionError('Replay forbidden'))):
            history = self.client.get(route).json()['jobs']
            self.assertEqual(len(history), 1)
            self.assertEqual(history[0]['status'], 'interrupted')
            detail = route + '/' + history[0]['job_id']
            saved = self.client.get(detail).json()
            self.assertEqual(saved['steps']['tcm']['receipt']['reported_model'], 'kimi-k3.1-pro')
            self.assertEqual(saved['steps']['tcm']['report']['claims'][0]['text'], 'Synthetic software claim only.')
            self.assertEqual(saved['steps']['evidence'], {'delivery':'unknown'})
            self.assertEqual(saved['steps']['pharmacy'], {'delivery':'pending'})
            self.assertEqual(saved['steps']['synthesis'], {'delivery':'pending'})
            self.assertEqual(saved['references'][0]['id'], INDEX['chunks'][0]['id'])
            scope.return_value = set()
            self.assertEqual(self.client.get(detail).status_code, 409)
            self.client.post('/api/admin/users', json={'username':'other', 'role':'staff',
                                                       'password':self.password}).raise_for_status()
            self.client.post('/api/auth/logout', json={}).raise_for_status()
            self.client.post('/api/auth/login', json={'username':'other','password':self.password}).raise_for_status()
            self.assertEqual(self.client.get(route).json()['jobs'], [])
            self.assertEqual(self.client.get(detail).status_code, 404)


class RetentionTests(unittest.TestCase):
    def test_latest_sixteen_per_account_and_24_hour_cutoff(self):
        with tempfile.TemporaryDirectory() as folder:
            store = ExpertHistory(Path(folder) / 'history.sqlite')
            now = time.time()
            with patch('expert_history.time.time', return_value=now) as clock:
                store.save('other', {'job_id':'different-owner'})
                for number in range(17):
                    clock.return_value += 1
                    store.save('first', {'job_id':str(number)})
                self.assertEqual([r['job_id'] for r in store.records('first')], [str(n) for n in range(16,0,-1)])
                self.assertEqual(store.records('other'), [{'job_id':'different-owner'}])
                clock.return_value = now + 86403
                self.assertEqual(store.records('other'), [])
                self.assertEqual(len(store.records('first')), 15)


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--crash-child':
        interrupted_process(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main()
