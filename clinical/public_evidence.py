"""Content-bound, local approval of public literature for external evidence roles."""
import hashlib
import json
import os
import re
from pathlib import Path


DEFAULT_SCOPE = Path(__file__).resolve().parents[1] / 'work' / 'kimi-public-passages.json'
HEX = re.compile(r'[0-9a-f]{64}')


def passage_binding(source, chunk):
    # Bind bibliographic and carrier identities as well as the exact outgoing text.
    values = [source.get(k) for k in ('id', 'pmid', 'doi', 'pdf_sha256', 'xml_sha256', 'html_sha256')]
    values.extend([chunk['source_id'], chunk['id'], chunk['text']])
    return hashlib.sha256(json.dumps(values, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def compile_scope(index, approved_sha256):
    from app.criteria_sources import TRUSTED_HTML_SHA256
    from app.fulltext import TRUSTED_SOURCE_HASHES, canonical_hash
    if (not HEX.fullmatch(approved_sha256) or approved_sha256 != index['sha256']
            or canonical_hash({k: v for k, v in index.items() if k != 'sha256'}) != approved_sha256):
        raise ValueError('approved_index_mismatch')
    sources = {}
    for source in index['sources']:
        sid = source['id']
        xml = (source.get('identity_verified') is True and source.get('evidence_kind') == 'xml_section'
               and bool(HEX.fullmatch(source.get('xml_sha256') or ''))
               and source.get('source_url') == 'https://europepmc.org/articles/' + str(source.get('pmcid')))
        pdf = sid in TRUSTED_SOURCE_HASHES and source.get('pdf_sha256') == TRUSTED_SOURCE_HASHES[sid]
        html = source.get('evidence_kind') == 'html_section' and source.get('html_sha256') == TRUSTED_HTML_SHA256
        if xml or pdf or html:
            sources[sid] = source
    permitted = [passage_binding(sources[row['source_id']], row) for row in index['chunks']
                 if row['source_id'] in sources and row.get('retrieval_eligible') is True]
    return {'schema': 'public-passages-v1', 'index_sha256': approved_sha256, 'bindings': sorted(permitted)}


def load_scope(index_sha256):
    path = Path(os.environ.get('DEPARTMENT_PUBLIC_PASSAGES') or DEFAULT_SCOPE)
    try:
        with path.open('rb') as stream:
            raw = stream.read(5_000_001)
        if len(raw) <= 5_000_000:
            value = json.loads(raw)
            if (isinstance(value, dict) and value.get('schema') == 'public-passages-v1'
                    and value.get('index_sha256') == index_sha256 and isinstance(value.get('bindings'), list)
                    and all(isinstance(v, str) and HEX.fullmatch(v) for v in value['bindings'])):
                return frozenset(value['bindings'])
    except (OSError, ValueError, RecursionError):
        pass
    return frozenset()
