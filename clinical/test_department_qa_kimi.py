"""Public-question dispatch, source provenance and one-call failure behavior."""
import json
from pathlib import Path
import unittest
from contextlib import nullcontext
from unittest.mock import patch

import httpx
import department_llm as llm
import department_qa_kimi as qa
from department_sources import load_package


QUESTION = '\u533b\u5b66\u7edf\u8ba1\u5b66\u4e2d\uff0c\u4ec0\u4e48\u662f Nelson\u2013Aalen \u7d2f\u79ef\u98ce\u9669\u4f30\u8ba1\u91cf\uff1f'
CONFIG = {'provider': 'kimi', 'model': qa.MODEL, 'configured': True, 'transport': 'https'}


def response(output, reported=qa.MODEL):
    return {'reported_model': reported, 'completion': {'model': qa.MODEL, 'done': True,
            'done_reason': 'stop', 'message': {'role': 'assistant', 'content': json.dumps(output)}}}


class PublicQuestionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('kimi_binding._record', lambda provider: nullcontext(None)))

    @classmethod
    def setUpClass(cls):
        load_package('app', Path(__file__).resolve().parents[1] / 'knowledge/app')

    def test_chat_forbidden_and_unknown_model_are_not_reported_as_invalid_credentials(self):
        for status, reason in ((403, 'api_permission_denied'), (404, 'api_model_unavailable')):
            with self.subTest(status=status), patch.dict('os.environ', {'MOONSHOT_API_KEY': 'not-a-key'}, clear=True), \
                    patch.object(llm.httpx, 'Client', return_value=httpx.Client(transport=httpx.MockTransport(
                        lambda request: httpx.Response(status, text='private upstream diagnostic')))):
                result = qa.answer_public_question(QUESTION, True)
                self.assertEqual((result['status'], result['reason'], result['answer']), ('unavailable', reason, ''))
                self.assertNotIn('private upstream', json.dumps(result))

    def test_unset_model_uses_31_for_qa_without_changing_other_workflows(self):
        # The fake endpoint sees no corpus, path or message history in the user payload.
        with patch.object(llm.os, 'environ', {'MOONSHOT_API_KEY':'unit-test-placeholder'}), \
                patch.object(llm.httpx, 'Client') as client:
            http = client.return_value.__enter__.return_value
            reply = http.stream.return_value.__enter__.return_value
            reply.status_code = 200
            reply.iter_bytes.return_value = [json.dumps({'choices': [{'finish_reason':'stop',
                'message': {'role':'assistant','content':json.dumps({'status':'answered','answer':'Invented response.'})}}],
                'model': qa.MODEL}).encode()]
            result = qa.answer_public_question(QUESTION, True)
            self.assertEqual(llm.model_configuration('kimi')['model'], 'kimi-k2.6')
            self.assertEqual(client.call_count, 1)
            http.stream.assert_called_once()
            self.assertEqual(http.stream.call_args.args[:2], ('POST', llm.API_PROVIDERS['kimi']['url']))
            body = http.stream.call_args.kwargs['json']
            self.assertEqual(body['model'], qa.MODEL)
            self.assertEqual([m['role'] for m in body['messages']], ['system','user'])
            self.assertEqual(json.loads(body['messages'][1]['content']), {'kind':'general_knowledge',
                             'subject':'public medical knowledge','question':QUESTION})
        self.assertEqual(result, {'status':'answered','answer':'Invented response.','origin':'kimi',
                                 'model':qa.MODEL,'sources':[],'reason':None})

    def test_ambiguity_identifiers_and_patient_cases_never_reach_transport(self):
        examples = ['\u60a3\u8005\u59d3\u540d\uff1a\u5f20\u4e09\uff0c\u4ec0\u4e48\u68c0\u67e5\u5408\u9002\uff1f', '\u738b\u67d0\uff0c\u5973\uff0c45\u5c81\uff0c\u5982\u4f55\u6cbb\u7597\uff1f',
                    '\u5f20\u5148\u751f\u60a3\u6709\u75db\u98ce\uff0c\u5e94\u8be5\u5982\u4f55\u5904\u7406\uff1f', '\u4e3b\u8bc9\u53e3\u5e72\u516d\u5e74\uff0c\u8bf7\u89e3\u91ca\u62a5\u544a',
                    '\u5f20\u4e09\u6297\u6838\u6297\u4f53\u9633\u6027\u662f\u4ec0\u4e48\u539f\u56e0\uff1f', 'How should John Smith treat arthritis?', '\u4ec0\u4e48\u662f\u654f\u611f\u5ea6\uff1f\u5f20\u4e09',
                    'What should we do with MRN 123456?', 'What is my ESR?',
                    'How can we help this patient with SLE?', 'Explain levels at C:\\private\\record.txt',
                    'What is the role of contact fictional@example.org?', '\u4ecb\u7ecd API key: demo-value',
                    'How should it be managed for Mr Fiction?', '\u5982\u4f55\u89e3\u8bfb\u8840\u5c3f\u9178 420 \u03bcmol/L\uff1f',
                    '\u516c\u5f00\u95ee\u9898\uff1a\n\u60a3\u8005\u59d3\u540d\uff1a\u738b\u67d0', 'Demo specimen']
        with patch.object(qa, 'api_reference_completion') as call, patch.object(qa, 'model_configuration') as config:
            for question in examples:
                with self.subTest(question=question):
                    self.assertEqual(qa.answer_public_question(question, True)['status'], 'public_question_required')
            self.assertEqual(qa.answer_public_question(QUESTION, False)['status'], 'public_question_required')
            self.assertEqual(qa.answer_public_question(QUESTION, 'true')['status'], 'public_question_required')
            config.assert_not_called()
            call.assert_not_called()

    def test_general_disease_and_methodology_questions_remain_eligible(self):
        with patch.object(qa, 'model_configuration', return_value=CONFIG), \
                patch.object(qa, 'api_reference_completion',
                             return_value=response({'status':'insufficient','answer':''})) as call:
            for question in ['\u7c7b\u98ce\u6e7f\u5173\u8282\u708e\u60a3\u8005\u7684\u6d41\u884c\u75c5\u5b66\u7279\u5f81\u6709\u54ea\u4e9b\uff1f', '\u5982\u4f55\u6bd4\u8f83\u654f\u611f\u5ea6\u548c\u7279\u5f02\u5ea6\uff1f',
                             '2016 ACR/EULAR \u5206\u7c7b\u6807\u51c6\u6709\u54ea\u4e9b\u6761\u76ee\uff1f', 'What is the difference between PPV and NPV?']:
                with self.subTest(question=question):
                    self.assertEqual(qa.answer_public_question(question, True)['status'], 'insufficient')
            self.assertEqual(call.call_count, 4)

    def test_configuration_and_provider_failures_return_no_answer(self):
        for config, reason in [({**CONFIG, 'model':'kimi-k2.6'}, 'kimi_31_required'),
                               ({**CONFIG, 'configured':False}, 'api_key_missing')]:
            with patch.object(qa,'model_configuration',return_value=config), patch.object(qa,'api_reference_completion') as call:
                result = qa.answer_public_question(QUESTION, True)
                self.assertEqual(result['reason'], reason)
                self.assertEqual(result['answer'], '')
                call.assert_not_called()
        with patch.object(qa, 'model_configuration', return_value=CONFIG), \
                patch.object(qa, 'api_reference_completion', side_effect=llm.ModelError('api_authentication_failed')) as call:
            result = qa.answer_public_question(QUESTION, True)
            self.assertEqual(result['reason'], 'api_authentication_failed')
            self.assertEqual(result['status'], 'unavailable')
            self.assertIsNone(result['origin'])
            call.assert_called_once()

    def test_colloquial_and_topic_only_inputs_preserve_the_original_question(self):
        questions = ('\u5e72\u71e5\u7efc\u5408\u5f81', '\u6211\u60f3\u4e86\u89e3\u4e00\u4e0b\u5e72\u71e5\u7efc\u5408\u5f81', '\u6211\u7684\u95ee\u9898\u662f\uff1aSLE', '\u5e72\u71e5\u7efc\u5408\u5f81\u548b\u67e5',
                     '\u533b\u5b66\u7edf\u8ba1\u4e2d\u7684\u503e\u5411\u8bc4\u5206\u5339\u914d', 'Nelson\u2013Aalen estimator', '\u56db\u541b\u5b50\u6c64',
                     '\u5e72\u71e5\u7efc\u5408\u5f81\u53e3\u5e72\u773c\u5e72', '\u4e3a\u5565\u8981\u6d4b\u553e\u6db2\u6d41\u7387', '\u8bf7\u95ee\u6211\u60f3\u77e5\u9053\u5e72\u71e5\u7efc\u5408\u5f81\u8bca\u65ad\u6807\u51c6')
        with patch.object(qa, 'model_configuration', return_value=CONFIG), patch.object(
                qa, 'api_reference_completion', return_value=response({'status':'answered','answer':'Public answer.'})) as call:
            for question in questions:
                with self.subTest(question=question):
                    result = qa.answer_public_question(question, True)
                    self.assertEqual(result['origin'], 'kimi')
                    message = call.call_args.args[0]['messages'][1]['content']
                    self.assertEqual(json.loads(message)['question'], question)
            self.assertEqual(call.call_count, len(questions))

    def test_prefaces_and_topic_mentions_do_not_authorize_personal_material(self):
        with patch.object(qa, 'api_reference_completion') as call, patch.object(qa, 'model_configuration') as config:
            for question in ('\u6211\u60f3\u4e86\u89e3\u4e00\u4e0b\u6211\u7684\u75c5\u5386\uff1a\u53e3\u5e72', '\u6211\u60f3\u95ee\u4e00\u4e0b\uff0c\u6211\u53e3\u5e72\u600e\u4e48\u67e5', '\u6211\u7684\u95ee\u9898\u662f\uff1a\u75c5\u5386\u53f7 123456',
                             '\u8bf7\u95ee\u60a3\u8005\u59d3\u540d\uff1a\u67d0\u67d0\uff0c\u5e72\u71e5\u7efc\u5408\u5f81', 'Fictional Name SLE', '\u6709\u4eba\u53eb\u6211\u5e2e\u4ed6\u770b\u770b\u5e72\u71e5\u7efc\u5408\u5f81',
                             '\u8bb2\u8bb2\u5f20\u4e09\u7684\u9ad8\u8840\u538b', '\u6211\u60f3\u95ee\u674e\u6e05\u7684\u5e72\u71e5\u7efc\u5408\u5f81', '\u5f20\u4e09\u75db\u98ce\u5982\u4f55\u8bca\u65ad'):
                with self.subTest(question=question):
                    self.assertEqual(qa.answer_public_question(question, True)['status'], 'public_question_required')
            self.assertEqual(qa.answer_public_question('\u6211\u60f3\u95ee\u6211\u53e3\u5e72\u600e\u4e48\u67e5', True)['reason'], 'private_or_case_input')
            self.assertEqual(qa.answer_public_question('\u8bef\u670d\u8fc7\u91cf\u600e\u4e48\u529e', True)['reason'], 'urgent_care')
            config.assert_not_called()
            call.assert_not_called()

    def test_refusal_is_not_displayed_as_a_model_answer(self):
        with patch.object(qa, 'model_configuration', return_value=CONFIG), patch.object(
                qa, 'api_reference_completion', return_value=response({'status':'answered','answer':'I cannot answer this.'})):
            result = qa.answer_public_question(QUESTION, True)
            self.assertEqual(result['status'], 'insufficient')
            self.assertEqual(result['answer'], '')

    def test_invalid_or_unverified_model_output_is_never_a_sourced_answer(self):
        cases = [response({'status':'answered','answer':'DOI 10.1234/example'}),
                 response({'status':'answered','answer':'See <a href="#">link</a>'}),
                 response({'status':'answered','answer':'Claim [23].'}),
                 response({'status':'answered','answer':'','sources':['Invented reference']}),
                 response({'status':'insufficient','answer':'Unreviewed conjecture'}),
                 response({'status':'answered','answer':'A.'}, reported='other-model')]
        for raw in cases:
            with self.subTest(raw=raw), patch.object(qa, 'model_configuration', return_value=CONFIG), \
                    patch.object(qa,'api_reference_completion',return_value=raw) as call:
                result = qa.answer_public_question(QUESTION, True)
                self.assertEqual(result['status'], 'unavailable')
                self.assertIsNone(result['origin'])
                self.assertEqual(result['sources'], [])
                self.assertEqual(result['answer'], '')
                call.assert_called_once()
