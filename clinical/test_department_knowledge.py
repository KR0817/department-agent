"""Public distribution mode selection and same-origin synthetic source mapping."""
import hashlib
import importlib
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from department_knowledge import Knowledge, KnowledgeError

ROOT = pathlib.Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / 'knowledge'


class KnowledgeDistributionTests(unittest.TestCase):
    def test_external_reader_changes_engine_fingerprint_but_not_the_index(self):
        root = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        package = root / 'app'
        package.mkdir()
        files = {
            '__init__.py': '',
            'core.py': 'def load_catalog(): return {}\ndef public_catalog(value): return value\n',
            'extractive.py': "def make_extractor():\n"
                             "    return {'catalog': lambda: {'sources': [], 'index_sha256': 'a' * 64}}\n",
            'library.py': 'def public_inventory(sources, catalog): return {}\n',
            'fulltext.py': '', 'answerability.py': '', 'literature.py': '',
        }
        for name, content in files.items():
            (package / name).write_bytes(content.encode('ascii'))
        old_names = ('core.py', 'extractive.py', 'fulltext.py', 'answerability.py', 'literature.py')
        old_digest = hashlib.sha256(b''.join(
            name.encode('ascii') + hashlib.sha256(files[name].encode('ascii')).digest() for name in old_names
        )).hexdigest()

        # Give this fixture its own app.* namespace, even after other distribution tests.
        self.enterContext(patch('department_llm.provider_catalog', return_value=[]))
        self.enterContext(patch.dict(sys.modules, expert_graph=SimpleNamespace(VERSION='fixture')))
        for name in tuple(sys.modules):
            if name == 'app' or name.startswith('app.'):
                del sys.modules[name]

        def fingerprint():
            catalog = Knowledge(root, mode='fulltext').catalog()
            self.assertFalse(catalog['retrieval_engine']['packaged'])
            self.assertEqual(catalog['index_sha256'], 'a' * 64)
            return catalog['retrieval_engine']['sha256']

        self.assertEqual(fingerprint(), old_digest)
        reader = package / 'criteria_sources.py'
        reader.write_bytes(b'# reader version 1\n')
        first = fingerprint()
        self.assertNotEqual(first, old_digest)
        reader.write_bytes(b'# reader version 2\n')
        self.assertNotEqual(fingerprint(), first)
        reader.unlink()
        self.assertEqual(fingerprint(), old_digest)

    def test_question_uses_local_answer_and_never_calls_kimi_on_retrieval_failure(self):
        service = Knowledge(KNOWLEDGE, mode='fulltext')
        request = {'question': 'A general research question?', 'public_question': True}
        local = {'answer': 'An invented answer.', 'sources': [{'title': 'Invented', 'quote': 'An invented answer.'}]}
        with patch('department_qa_kimi.answer_public_question') as remote, patch('department_qa_lookup.lookup') as find:
            find.return_value = local
            answer = service.ask(request)
            self.assertEqual((answer['origin'], answer['answer']), ('knowledge_base', local['answer']))
            find.side_effect = KnowledgeError(503, 'fulltext_unavailable')
            with self.assertRaises(KnowledgeError):
                service.ask(request)
            remote.assert_not_called()

    def test_completed_miss_checks_public_scope_once_and_busy_does_not_retry(self):
        service = Knowledge(KNOWLEDGE, mode='fulltext')
        with patch('department_qa_lookup.lookup', return_value=None), patch('department_qa_kimi.answer_public_question') as remote:
            remote.return_value = {'status': 'answered', 'origin': 'kimi', 'answer': 'Invented.', 'sources': [],
                                   'model': 'kimi-k3.1-pro', 'reason': None}
            self.assertEqual(service.ask({'question': ' What is masking? ', 'public_question': True}), remote.return_value)
            remote.assert_called_once_with('What is masking?', True)
            with service._model_lock:
                self.assertEqual(service.ask({'question': 'What is masking?', 'public_question': True})['status'], 'busy')
            self.assertEqual(remote.call_count, 1)
            demo = Knowledge(KNOWLEDGE, mode='synthetic-demo')
            self.assertEqual(demo.ask({'question': 'What is masking?', 'public_question': True})['status'], 'insufficient')
            self.assertEqual(remote.call_count, 1)

    def test_question_accepts_no_attachment_history_or_untyped_consent(self):
        service = Knowledge(KNOWLEDGE, mode='fulltext')
        with patch('department_qa_lookup.lookup') as find, patch('department_qa_kimi.answer_public_question') as remote:
            for request in ({'question': 'Hello', 'public_question': True, 'history': []},
                            {'question': 'Hello', 'public_question': 'true'}, {'question': ' ', 'public_question': True}):
                with self.assertRaises(KnowledgeError):
                    service.ask(request)
            find.assert_not_called()
            remote.assert_not_called()

    def test_explicit_demo_maps_source_links_and_never_starts_a_model(self):
        with patch.dict('os.environ', {'DEPARTMENT_KNOWLEDGE_MODE': 'synthetic-demo'}), \
                patch('subprocess.run', side_effect=AssertionError('model process attempted')):
            service = Knowledge(KNOWLEDGE)
            catalog = service.catalog()
            answer = service.extract({'question': catalog['example_question'], 'disease': 'all',
                'source_id': 'all', 'index_sha256': catalog['index_sha256']})
        self.assertEqual(catalog['data_origin'], 'synthetic')
        self.assertEqual(service.library()['counts']['synthetic'], 1)
        self.assertTrue(answer['extracts'][0]['page_url'].startswith('/api/department/knowledge/section/'))
        self.assertFalse(answer['model_called'])
        raw, media = service.section(answer['extracts'][0]['chunk_id'])
        self.assertEqual(media, 'text/html')
        self.assertIn(b'SYNTHETIC SOFTWARE FIXTURE', raw)
        self.assertIn(b'/static/department-source.css', raw)

    def test_fulltext_mode_keeps_original_factory_instead_of_demo_fallback(self):
        service = Knowledge(KNOWLEDGE, mode='synthetic-demo')
        service.catalog()
        module = importlib.import_module('app.extractive')
        with patch.object(module, 'make_extractor', side_effect=FileNotFoundError('missing source')) as factory:
            with self.assertRaises(KnowledgeError) as error:
                Knowledge(KNOWLEDGE, mode='fulltext').catalog()
        factory.assert_called_once_with()
        self.assertEqual(error.exception.status, 503)
        self.assertEqual(error.exception.detail, 'fulltext_unavailable')

    def test_invalid_mode_and_stale_demo_binding_are_rejected(self):
        with self.assertRaises(ValueError):
            Knowledge(KNOWLEDGE, mode='automatic')
        service = Knowledge(KNOWLEDGE, mode='synthetic-demo')
        catalog = service.catalog()
        with self.assertRaises(KnowledgeError) as error:
            service.extract({'question': catalog['example_question'], 'disease': 'all', 'source_id': 'all',
                             'index_sha256': '0' * 64})
        self.assertEqual(error.exception.status, 409)


if __name__ == '__main__':
    unittest.main()
