"""Summarize locally exported human judgments for a single fixed question and scope."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path


def review_items(result):
    items = {c['id']: c['text'] for report in result['reports'].values() for c in report.get('claims', [])}
    if result['synthesis'] and result['synthesis'].get('overview'):
        items['synthesis:overview'] = result['synthesis']['overview']
    for role, state in result['roles'].items():
        if state == 'insufficient':
            items[role + ':abstention'] = None
    return items


def audit(records):
    runs, reviewers, groups = {}, defaultdict(dict), set()
    issues = defaultdict(dict)
    for record in records:
        result, review = record['result'], record['user_review']
        view = {k: result[k] for k in ('comparison_sha256', 'execution', 'roles', 'reports', 'synthesis')}
        actual = hashlib.sha256(json.dumps(view, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()
        if actual != result['assessment_sha256'] or review.get('schema') != 'claim-review-v1':
            raise ValueError('Stale result or unsupported review format')
        run = result['result_sha256']
        groups.add(result['comparison_sha256'])
        code = review['reviewer_code'].strip()
        if not code or code in reviewers[run] or (run in runs and runs[run]['hash'] != actual):
            raise ValueError('Each independent review requires a distinct reviewer code for the same result')
        items = review_items(result)
        decisions, problems = {}, {}
        for row in review['items']:
            key = row['item_id']
            if key not in items or key in decisions or (items[key] is not None and row['text'] != items[key]):
                raise ValueError('Unknown, changed or duplicate claim')
            choices = ('appropriate_abstention', 'missed_evidence') if items[key] is None else (
                'supported', 'partially_supported', 'contradicted', 'insufficient_context', 'irrelevant')
            if row['verdict'] == '':
                continue
            if row['verdict'] not in choices:
                raise ValueError('Unsupported judgment')
            decisions[key] = row['verdict']
            issue = row.get('issue', '')
            if issue not in ('','wrong_subject','unsupported_claim','qualification_lost','new_fact'):
                raise ValueError('Unknown issue')
            if issue:
                problems[key] = issue
        reviewers[run][code] = decisions
        issues[run][code] = problems
        runs[run] = {'hash': actual, 'mode': result['execution'], 'role_status': result['roles'], 'items': items}
    if len(groups) != 1:
        raise ValueError('Select reviews of the same question, subject, disease, source and index')
    summaries = []
    for run, data in runs.items():
        disagreements, resolved = [], {}
        reviews = reviewers[run]
        for key in data['items']:
            votes = [r[key] for r in reviews.values() if key in r]
            if len(set(votes)) > 1:
                disagreements.append(key)
            elif len(votes) >= 2:
                resolved[key] = votes[0]
        layers = defaultdict(list)
        for key in data['items']:
            layer = ('abstention' if key.endswith(':abstention') else 'synthesis_fidelity' if key == 'synthesis:overview'
                     else 'citation_support' if key.startswith('evidence:') else 'model_knowledge')
            layers[layer].append(key)
        by_basis = {layer: {'items':len(keys), 'agreed_items':sum(k in resolved for k in keys),
                            'agreed_verdicts':dict(Counter(resolved[k] for k in keys if k in resolved))}
                    for layer, keys in layers.items()}
        summaries.append({'run': run, 'mode': data['mode'], 'role_status': data['role_status'],
                          'reviewers': len(reviews), 'items': len(data['items']), 'agreed_items': len(resolved),
                          'issues_by_reviewer': {code:dict(Counter(v.values())) for code,v in issues[run].items()},
                          'reviewed_items_by_reviewer': {code:len(v) for code,v in reviews.items()},
                          'disagreement_ids': disagreements, 'pending_or_single_review': len(data['items'])-len(resolved)-len(disagreements),
                          'by_evidence_basis': by_basis, 'agreed_by_item': resolved,
                          'disagreement_votes': {key: {code: votes[key] for code, votes in reviews.items() if key in votes}
                                                 for key in disagreements}})
    return {'comparison_sha256': groups.pop(), 'runs': summaries, 'clinical_approval': None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', type=Path)
    parser.add_argument('--blank-review', type=Path, help='Create a fresh copy for an independent reviewer')
    args = parser.parse_args()
    try:
        records = []
        for path in args.files:
            with path.open('rb') as stream:
                raw = stream.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError('Review exceeds size limit')
            records.append(json.loads(raw))
        if args.blank_review:
            if len(records) != 1:
                raise ValueError('Expected one result for independent review')
            record = records[0]
            record['user_review'] = {'schema': 'claim-review-v1', 'reviewer_code':'', 'clinical_approval':None,
                                     'reviewed_at':None, 'items':[
                                         {'item_id':key,'text':text or 'Insufficient evidence','verdict':'','note':''}
                                         for key,text in review_items(record['result']).items()]}
            with args.blank_review.open('x', encoding='utf-8') as stream:
                json.dump(record, stream, ensure_ascii=False, indent=2)
        else:
            print(json.dumps(audit(records), indent=2, ensure_ascii=True))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        parser.exit(2, 'Invalid or incompatible review files (' + type(error).__name__ + ').\n')


if __name__ == '__main__':
    main()
