"""Exercise source spellings, scope, corpus integrity and both HTTP entry points."""
import csv
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import department_consultation as consultation
import expert_graph as expert
from department_knowledge import Knowledge
from department_names import PUBLIC_NAMES, load_names
from department_sources import load_package
from test_department_consultation import CATALOG, CID, INDEX, ROOT, SOURCE, completion, payload
from test_expert_graph import CONFIG, KIMI_CONFIG, fake_completion
import test_workbench_http as host


def select(subject, text, **changes):
    body = payload(subject=subject, question='synthetic comparison', **changes)
    value = consultation.validate_input(body, CATALOG)
    index = {**INDEX, 'chunks': [{**INDEX['chunks'][0], 'text': text}]}
    return consultation.select_passages(index, value, PUBLIC_NAMES)


class NameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_package('app', ROOT / 'knowledge/app')

    def test_public_names_work_in_both_directions_and_preserve_source_spelling(self):
        for kind, query, quoted in [('herb', '\u9ec4\u82aa', 'radix ASTRAGALI'),
                                    ('formula', 'Four Gentlemen Decoction', '\u56db\u541b\u5b50\u6e6f')]:
            with self.subTest(kind=kind):
                text = 'A synthetic software test. ' + quoted
                selected = select(query, text, kind=kind)
                self.assertEqual([r['id'] for r in selected], [CID])
                self.assertEqual(selected[0]['name_match']['source_spelling'], quoted)
                self.assertEqual(selected[0]['text'], text)

    def test_wrong_kind_scope_and_qualified_forms(self):
        query = '\u9ec4\u82aa'
        self.assertFalse(select(query, 'Radix Astragali', kind='formula'))
        self.assertFalse(select(query, 'Radix Astragali', disease='ra'))
        self.assertFalse(select(query, 'Partial XRADIX ASTRAGALI and Radix Astragaline'))
        self.assertFalse(select(query, 'Only honey-processed Radix Astragali extract'))
        self.assertFalse(select(query, '\u871c\u7099\u9ec4\u82aa'))
        self.assertFalse(select(query, '\u9ec4\u82aa\u6842\u679d\u4e94\u7269\u6c64'))
        self.assertFalse(select(query, 'Only Huangqi-Guizhi-Wuwu Decoction'))
        self.assertFalse(select(query, 'Only Astragali Radix polysaccharides'))
        self.assertFalse(select('\u56db\u541b\u5b50\u6c64', 'Modified Si Jun Zi Tang', kind='formula'))

    def test_bad_manifest_and_wrong_kind_stop_before_model_dispatch(self):
        for changes, configured, expected in [
            ({}, 'invalid-relative-path', 'name_index_unavailable'),
            ({'kind': 'formula'}, '', 'subject_kind_mismatch'),
        ]:
            value = payload(subject='\u9ec4\u82aa', **changes)
            send = Mock(side_effect=AssertionError('model must not be called'))
            with patch.dict(os.environ, {'DEPARTMENT_KNOWLEDGE_ALIAS_MANIFEST': configured}):
                answer = consultation.consult(consultation.validate_input(value, CATALOG), INDEX,
                                              integrity=Mock(), transport=send, config=CONFIG)
                graph = expert.collaborate(consultation.validate_input(value, CATALOG, input_type=expert.ExpertInput),
                                           INDEX, integrity=Mock(), transport=send, config=CONFIG)
            for result in (answer, graph):
                self.assertEqual(result['status'], expected)
                self.assertFalse(result['model_called'])
            send.assert_not_called()

    def test_external_role_inputs_only_contain_approved_question_snippet_and_claims(self):
        text = 'Synthetic study mentioning Radix Astragali.'
        source = {**SOURCE, 'pmid': '99999999'}
        row = {**INDEX['chunks'][0], 'text': text}
        index = {**INDEX, 'sources': [source], 'chunks': [row]}
        body = payload(subject='\u9ec4\u82aa', provider='kimi', expert_mode='all_kimi',
                       public_evidence_confirmed=True, public_topic_confirmed=True)
        value = consultation.validate_input(body, CATALOG, input_type=expert.ExpertInput)
        requests = []

        def intercept(request, provider, schema, allowed_input):
            requests.append(allowed_input)
            return fake_completion(request)

        with patch.dict(os.environ, {'DEPARTMENT_KNOWLEDGE_ALIAS_MANIFEST': ''}), \
                patch.object(expert, 'load_scope', return_value={expert.passage_binding(source, row)}), \
                patch('department_llm._public_api_completion', side_effect=intercept):
            graph = expert.collaborate(value, index, integrity=Mock(), api_config=KIMI_CONFIG)
        self.assertEqual(graph['status'], 'completed')
        self.assertEqual(len(requests), 4)
        for item in requests:
            for passage in item.get('passages', []):
                self.assertEqual(passage, {'id': CID, 'text': text})
            encoded = json.dumps(item)
            for private_marker in ('name_match', 'canonical_id', 'source_spelling', 'HKBU-D00565', PUBLIC_NAMES.version):
                self.assertNotIn(private_marker, encoded)
        self.assertEqual(graph['references'][0]['name_match']['canonical_id'], 'HKBU-D00565')

    def test_all_kimi_filters_ineligible_hits_before_top_three_ranking(self):
        source = {**SOURCE, 'pmid': '99999999'}
        allowed = INDEX['chunks'][0]
        # Equal term scores sort by ID: the only approved passage comes fourth.
        other = [{**allowed, 'id': 'ft_' + suffix * 24} for suffix in '123']
        index = {**INDEX, 'sources': [source], 'chunks': [*other, allowed]}
        body = payload(provider='kimi', expert_mode='all_kimi', public_evidence_confirmed=True,
                       public_topic_confirmed=True)
        value = consultation.validate_input(body, CATALOG, input_type=expert.ExpertInput)
        self.assertEqual([r['id'] for r in consultation.select_passages(index,value,PUBLIC_NAMES)],
                         [r['id'] for r in other])
        with patch.object(expert, 'load_scope', return_value={expert.passage_binding(source, allowed)}):
            result = expert.collaborate(value, index, integrity=Mock(), api_config=KIMI_CONFIG,
                                       api_transport=fake_completion)
        self.assertEqual([r['id'] for r in result['references']], [CID])
        self.assertEqual(result['retrieval_budget'],
                         {'ranked': 1, 'included': 1, 'omitted_for_budget': 0, 'omitted_for_public_scope': 3,
                          'omitted_as_duplicate': 0, 'omitted_for_limit': 0})

    def test_compiler_handoff_preserves_review_metadata_and_rejects_tampering(self):
        load_package('mingyirx', ROOT / 'prescription/src/mingyirx')
        from mingyirx.terminology import FIELDS, compile_dictionary
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            review = root / 'review.csv'
            with review.open('w', encoding='utf-8', newline='') as stream:
                writer = csv.writer(stream)
                writer.writerow(FIELDS)
                writer.writerow(['Fiction Alias', 'Fiction Root', 'FIC-RAW', 'herb', 'raw', 'root',
                                 'g', 'approved', 'fixture-reviewer', 'fixture-source'])
                writer.writerow(['Fiction Root Processed', 'Fiction Root Processed', 'FIC-P', 'herb', 'baked', 'root',
                                 'g', 'approved', 'fixture-reviewer', 'fixture-source'])
                writer.writerow(['Pending Fiction', '', '', '', '', '', '', 'pending', '', ''])
            release = root / 'release'
            compile_dictionary(review, 'test-v1', release)
            with patch.dict(os.environ, {'DEPARTMENT_KNOWLEDGE_ALIAS_MANIFEST': str(release / 'dictionary_manifest.json')}):
                names = load_names()
                entity = names.entity('Fiction Alias')
                self.assertEqual(entity.identifier, 'FIC-RAW')
                self.assertIsNone(names.entity('Pending Fiction'))
                self.assertEqual(names.spelling(entity, 'Fiction Root Processed.'), '')
                self.assertEqual(names.spelling(entity, 'Fiction Root.'), 'Fiction Root')
                self.assertEqual(entity.preparation, 'raw')
                self.assertEqual(entity.unit, 'g')
            # Activate a different manifest path, as a newly launched process would.
            invalid = root / 'changed'
            invalid.mkdir()
            (invalid/'dictionary_manifest.json').write_bytes((release/'dictionary_manifest.json').read_bytes())
            (invalid/'approved_metadata.csv').write_text('unrelated', encoding='utf-8')
            with patch.dict(os.environ, {'DEPARTMENT_KNOWLEDGE_ALIAS_MANIFEST': str(invalid/'dictionary_manifest.json')}):
                with self.assertRaisesRegex(ValueError, 'invalid_reviewed_name_manifest'):
                    load_names()


class NameHTTPTests(unittest.TestCase):
    setUp = host.WorkbenchHTTPTests.setUp
    tearDown = host.WorkbenchHTTPTests.tearDown
    new_client = host.WorkbenchHTTPTests.new_client
    setup_admin = host.WorkbenchHTTPTests.setup_admin

    def test_authenticated_consult_and_graph_attach_original_quote(self):
        load_package('app', ROOT / 'knowledge/app')
        self.setup_admin()
        subject = '\u9ec4\u82aa'
        text = 'This is a synthetic API test mentioning Radix Astragali.'
        carrier = self.root / 'synthetic.html'
        carrier.write_text(text, encoding='utf-8')
        source = {**SOURCE, 'html_path': 'fixture', 'html_sha256': hashlib.sha256(carrier.read_bytes()).hexdigest()}
        index = {**INDEX, 'sources': [source], 'chunks': [{**INDEX['chunks'][0], 'text': text}]}
        service = Knowledge(ROOT/'knowledge', 'fulltext')
        service._extractor = {'catalog': lambda: {**CATALOG, 'sources': [source]}}
        service._consultation_index = index
        with patch('department.service', return_value=service), patch('app.fulltext.local_path', return_value=carrier), \
                patch('department_consultation.local_completion', return_value=completion(ids=[CID])), \
                patch('expert_graph.local_completion', side_effect=fake_completion), \
                patch.dict(os.environ, {'DEPARTMENT_KNOWLEDGE_ALIAS_MANIFEST': ''}):
            response = self.client.post('/api/department/knowledge/consult', json=payload(subject=subject))
            self.assertEqual(response.status_code, 200)
            answer = response.json()
            self.assertEqual(answer['status'], 'answer')
            response = self.client.post('/api/department/knowledge/collaborate', json=payload(subject=subject))
            self.assertEqual(response.status_code, 200)
            job = response.json()
            for _ in range(200):
                response = self.client.get('/api/department/knowledge/collaborations/' + job['job_id'])
                self.assertEqual(response.status_code, 200)
                job = response.json()
                if job['result'] is not None:
                    break
                time.sleep(.01)
            self.assertEqual(job['status'], 'completed')
            for result in (answer, job['result']):
                self.assertEqual(result['references'][0]['quote'], text)
                self.assertEqual(result['references'][0]['name_match']['source_spelling'], 'Radix Astragali')
                self.assertEqual(result['references'][0]['name_match']['requested'], subject)
            self.assertEqual(job['result']['reports']['evidence']['claims'][0]['quote'], text)


if __name__ == '__main__':
    unittest.main()
