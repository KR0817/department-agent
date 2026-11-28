"""Evaluate offline literature retrieval with optional, snapshot-bound human labels."""
import argparse
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def ranking_metrics(ids, grades):
    if not grades:
        return {'no_answer_false_positive': bool(ids)}
    relevant = {key for key, grade in grades.items() if grade > 0}
    if not relevant:
        raise ValueError('For no-answer questions, supply an empty grades object')
    def dcg(values):
        return sum((2**grade - 1) / math.log2(i + 2) for i, grade in enumerate(values))
    ideal = sorted(grades.values(), reverse=True)[:3]
    return {'recall_at_8': len(set(ids[:8]) & relevant)/len(relevant),
            'ndcg_at_3': dcg([grades.get(key, 0) for key in ids[:3]])/dcg(ideal)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', type=Path, required=True)
    parser.add_argument('--engine-root', type=Path, default=ROOT / 'knowledge', help='Trusted code for baseline comparison')
    parser.add_argument('--questions', type=Path, default=ROOT / 'knowledge/data/retrieval_questions.json')
    parser.add_argument('--qrels', type=Path, help='Reviewed snapshot with grades keyed by question and original chunk IDs')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    os.environ['DEPARTMENT_KNOWLEDGE_DATA_ROOT'] = str(args.data_root.resolve(strict=True))
    sys.path.insert(0, str(args.engine_root.resolve(strict=True)))
    from app import fulltext
    from app.core import ROOT as data_root
    if data_root.resolve() != args.data_root.resolve():
        raise ValueError('The selected engine does not support that separate data root')
    index = fulltext.load_combined_index()
    questions = json.loads(args.questions.read_text(encoding='utf-8'))['questions']
    ids = {q['id'] for q in questions}
    if not ids or len(ids) != len(questions):
        raise ValueError('Expected distinct question identifiers')
    query_digest = fulltext.canonical_hash(questions)
    labels = {}
    if args.qrels:
        judgments = json.loads(args.qrels.read_text(encoding='utf-8'))
        if judgments['index_sha256'] != index['sha256'] or judgments['questions_sha256'] != query_digest:
            raise ValueError('Stale judgment snapshot')
        labels = judgments['grades_by_question']
        if not isinstance(labels, dict) or set(labels) - ids:
            raise ValueError('Unknown question in judgments')
    chunks = {row['id']: row for row in index['chunks'] if row['retrieval_eligible']}
    source_disease = {row['id']: row['disease'] for row in index['sources']}
    runs = []
    for name in ('first_pass','warm_pass'):
        rows, times = [], []
        for q in questions:
            started = time.perf_counter()
            sid = q.get('source_id', 'all')
            hits = fulltext.retrieve(index, q['question'], q['disease'], sid, limit=8)
            times.append(1000*(time.perf_counter() - started))
            result = {'id': q['id'], 'ranked': [[c['id'], c['retrieval_score']] for c in hits]}
            if labels.get(q['id']) is not None:
                grades = labels[q['id']]
                if not isinstance(grades, dict) or any(cid not in chunks or type(v) != int or not 0 <= v <= 3 or
                        (sid != 'all' and chunks[cid]['source_id'] != sid) or
                        (q['disease'] != 'all' and source_disease[chunks[cid]['source_id']] != q['disease'])
                        for cid, v in grades.items()):
                    raise ValueError('Invalid or out-of-scope judgment')
                result['metrics'] = ranking_metrics([c['id'] for c in hits], grades)
            rows.append(result)
        runs.append({'pass': name, 'median_ms': round(statistics.median(times), 3),
                     'p95_ms': round(sorted(times)[math.ceil(.95*len(times))-1], 3), 'rows': rows})
    if runs[0]['rows'] != runs[1]['rows']:
        raise ValueError('Repeated retrieval changed ranked results')
    metrics = [r['metrics'] for r in rows if 'metrics' in r]
    positives = [m for m in metrics if 'recall_at_8' in m]
    negatives = [m for m in metrics if 'no_answer_false_positive' in m]
    result = {'route':'literature_lexical', 'index_sha256':index['sha256'], 'questions_sha256':query_digest,
              'sources':len(index['sources']), 'chunks':len(index['chunks']), 'questions':len(ids),
              'judged':len(metrics), 'unjudged':len(ids)-len(metrics), 'judged_answerable':len(positives),
              'recall_at_8':statistics.mean(m['recall_at_8'] for m in positives) if positives else None,
              'ndcg_at_3':statistics.mean(m['ndcg_at_3'] for m in positives) if positives else None,
              'no_answer_questions':len(negatives), 'no_answer_false_positives':sum(m['no_answer_false_positive'] for m in negatives),
              'timing':[{k:v for k,v in r.items() if k != 'rows'} for r in runs], 'rows':rows}
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps({k:v for k,v in result.items() if k != 'rows'}))


if __name__ == '__main__':
    main()
