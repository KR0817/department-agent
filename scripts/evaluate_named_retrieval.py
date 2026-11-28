"""Offline name-path comparison using the consultation selector and original locators."""
import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
CASES = [('herb', '\u9ec4\u82aa'), ('formula', '\u56db\u541b\u5b50\u6c64'),
         ('herb', 'Huang Qi'), ('formula', 'Four Gentlemen Decoction')]
QUESTION = '\u8be5\u540d\u79f0\u5728\u7814\u7a76\u539f\u6587\u4e2d\u5982\u4f55\u4e66\u5199\uff1f'


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def evaluate(index, extractor, cases, names, question, disease, source_id):
    from app.extractive import check_context
    from department_consultation import select_passages, validate_input
    from department_names import NameIndex

    sources = {row['id']:row for row in index['sources']}
    catalog = extractor['catalog']()
    literal = NameIndex('literal-only', ())
    results = []
    for kind, subject in cases:
        value = validate_input({'kind': kind, 'subject':subject, 'question':question,
                                'disease':disease, 'source_id':source_id, 'index_sha256':index['sha256']}, catalog)
        result = {'kind':kind, 'subject':subject}
        for key, dictionary in [('literal', literal), ('reviewed_names', names)]:
            eligible = 0

            def count_eligible(source, row):
                nonlocal eligible
                eligible += 1
                return True

            chosen = select_passages(index, value, dictionary, eligible_passage=count_eligible)
            hits = []
            for row in chosen:
                check_context([row], sources)
                view = 'section' if row.get('evidence_kind') in ('xml_section', 'html_section') else 'page'
                # The real renderer validates the carrier, slice and/or image digest.
                if not extractor[view](row['id']):
                    raise ValueError('Selected source locator did not resolve')
                hits.append({'id':row['id'], 'view':view, 'locator_resolved':True,
                             'source_spelling':row.get('name_match', {}).get('source_spelling')})
            result[key] = {'matching_eligible_chunks':eligible, 'returned':len(hits), 'hits':hits}
        results.append(result)
    entities = sorted(set(names.by_name.values()), key=lambda entity:entity.identifier)
    return {'schema':'named-retrieval-v1', 'index_sha256':index['sha256'], 'name_index_version':names.version,
            'name_content_sha256':digest([asdict(entity) for entity in entities]),
            'query_sha256':digest([cases, question, disease, source_id]), 'sources':len(sources),
            'eligible_sources':sum(bool(row['retrieval_eligible']) for row in catalog['sources']),
            'chunks':len(index['chunks']), 'cases':results, 'model_calls':0,
            'semantic_ranking_metrics':None, 'clinical_support_metrics':None,
            'assessment':'Locator and spelling regression. No adjudicated relevance or support labels supplied.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path, help='New local receipt path')
    parser.add_argument('--case', dest='extra_cases', action='append', nargs=2, metavar=('KIND', 'SUBJECT'),
                        help='Append a herb or formula case; repeatable')
    parser.add_argument('--question', default=QUESTION)
    parser.add_argument('--disease', choices=('all','sjd','ra','gout'), default='all')
    parser.add_argument('--source-id', default='all')
    parser.add_argument('--reference', type=Path, help='Compare two receipts of this name-path check')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Select a new output path; existing receipts are preserved')
    cases = list(dict.fromkeys([*CASES, *(tuple(row) for row in args.extra_cases or [])]))
    if any(kind not in ('herb', 'formula') for kind, _ in cases):
        parser.error('KIND must be herb or formula')
    os.environ['DEPARTMENT_KNOWLEDGE_DATA_ROOT'] = str(args.data_root.resolve(strict=True))
    sys.path[:0] = [str(ROOT/'clinical'), str(ROOT/'knowledge')]
    from app.fulltext import load_combined_index
    from app.extractive import make_extractor
    from department_names import load_names
    index = load_combined_index()
    report = evaluate(index, make_extractor(index), cases, load_names(), args.question, args.disease, args.source_id)
    changed = []
    if args.reference:
        previous = json.loads(args.reference.read_text(encoding='utf-8'))
        changed = [key for key in ('schema','index_sha256','name_index_version','name_content_sha256','query_sha256','cases')
                   if previous.get(key) != report[key]]
    report['comparison'] = {'status':('changed' if changed else 'matched') if args.reference else 'baseline',
                            'changed_fields':changed}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
    print(json.dumps({'cases':len(cases), 'status':report['comparison']['status'], 'model_calls':0}))
    return int(bool(changed))


if __name__ == '__main__':
    raise SystemExit(main())
