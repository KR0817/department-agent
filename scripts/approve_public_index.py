"""Register reviewed public carriers in an operator-confirmed immutable snapshot."""
import argparse
import json
import os
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--knowledge-data-root', required=True, type=Path)
    parser.add_argument('--approved-index-sha256', required=True)
    parser.add_argument('--output', required=True, type=Path, help='New local manifest; an existing file is never replaced')
    args = parser.parse_args()
    os.environ['DEPARTMENT_KNOWLEDGE_DATA_ROOT'] = str(args.knowledge_data_root.resolve(strict=True))
    sys.path[:0] = [str(root / 'knowledge'), str(root / 'clinical')]
    from app.fulltext import load_combined_index
    from public_evidence import compile_scope
    scope = compile_scope(load_combined_index(), args.approved_index_sha256)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(scope, stream)
    print(json.dumps({'index_sha256': scope['index_sha256'], 'registered_passages': len(scope['bindings'])}))


if __name__ == '__main__':
    main()
