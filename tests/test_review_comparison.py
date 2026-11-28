import copy
import hashlib
import json
import unittest

from scripts.compare_expert_reviews import audit
from scripts.evaluate_retrieval import ranking_metrics


def reviewed(code, verdict):
    view = {'comparison_sha256':'q', 'execution':'local', 'roles':{'evidence':'completed', 'pharmacy':'failed'},
            'reports':{'evidence':{'claims':[{'id':'evidence:1','text':'Fictional statement'}]}}, 'synthesis':None}
    binding = hashlib.sha256(json.dumps(view, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'result':{**view,'result_sha256':'r','assessment_sha256':binding},
            'user_review':{'schema':'claim-review-v1','reviewer_code':code,
                           'items':[{'item_id':'evidence:1','text':'Fictional statement','verdict':verdict}]}}


class AssessmentTests(unittest.TestCase):
    def test_independent_disagreement_and_unassessed_roles(self):
        a, b = reviewed('R1','supported'), reviewed('R2','contradicted')
        summary = audit([a,b])['runs'][0]
        self.assertEqual(summary['disagreement_ids'], ['evidence:1'])
        self.assertEqual(summary['agreed_items'], 0)
        self.assertEqual(summary['role_status']['pharmacy'], 'failed')
        self.assertEqual(audit([a])['runs'][0]['pending_or_single_review'], 1)
        with self.assertRaises(ValueError):
            audit([a,copy.deepcopy(a)])
        b['result']['reports']['evidence']['claims'][0]['text'] = 'Changed'
        with self.assertRaises(ValueError):
            audit([b])

    def test_retrieval_denominators_and_no_answer(self):
        self.assertEqual(ranking_metrics(['chunk-a'], {'chunk-a':1,'chunk-b':2})['recall_at_8'], .5)
        self.assertEqual(ranking_metrics(['chunk-b','chunk-a'], {'chunk-a':1,'chunk-b':2})['ndcg_at_3'], 1)
        self.assertEqual(ranking_metrics([], {}), {'no_answer_false_positive':False})
        self.assertEqual(ranking_metrics(['unrelated'], {})['no_answer_false_positive'], True)
