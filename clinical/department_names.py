"""Source-bound aliases for named educational queries. No clinical assertions."""
import csv
import hashlib
import io
import json
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def _key(name):
    return ' '.join(name.split()).casefold()


@dataclass(frozen=True)
class Entity:
    identifier: str
    kind: str
    canonical: str
    preparation: str
    form: str
    unit: str
    names: tuple[str, ...]


def _pattern(name):
    parts = [re.escape(word) for word in name.split()]
    start = r'(?<![a-zA-Z0-9])' if name[0].isascii() and name[0].isalnum() else ''
    end = r'(?![a-zA-Z0-9])' if name[-1].isascii() and name[-1].isalnum() else ''
    return start + r'\s+'.join(parts) + end


class NameIndex:
    def __init__(self, version, entities):
        self.version = version
        self.by_name = {}
        for entity in entities:
            for name in entity.names:
                key = _key(name)
                if key in self.by_name and self.by_name[key] != entity:
                    raise ValueError('ambiguous_reviewed_spelling')
                self.by_name[key] = entity
        # Prefer the longest registered name at each location. A recorded processed
        # form or formula wins over a shorter ingredient inside that same name.
        patterns = sorted(self.by_name, key=len, reverse=True)
        self.pattern = re.compile('|'.join(map(_pattern, patterns)), re.I) if patterns else None

    def entity(self, subject):
        return self.by_name.get(_key(subject))

    def spelling(self, entity, text):
        for hit in self.pattern.finditer(text):
            spelling = hit.group()
            if self.by_name.get(_key(spelling)) != entity:
                continue
            # Treat common explicit preparation/modification qualifiers as a
            # different identity unless included in the full approved name.
            before = text[max(0, hit.start()-32):hit.start()]
            after = text[hit.end():hit.end()+60]
            if re.search(r'(?:[\u7099\u7092\u9152\u871c\u5236\u751f\u719f]|\u52a0\u5473|\u52a0\u51cf|modified[\s-]+|(?:honey|wine)[\s-]+(?:fried|processed)[\s-]+)$', before, re.I):
                continue
            if re.match(r'(?:\u6c64|\u6e6f|\u4e38|\u6563|\u80f6\u56ca|\u9897\u7c92|\u63d0\u53d6\u7269|\u7532\u82f7|\u591a\u7cd6|\u52a0\u51cf|[\s-]+(?:extracts?|polysaccharides?|saponins?|granules?|capsules?|tablets?|praeparata)\b)', after, re.I):
                continue
            if entity.kind == 'herb' and re.match(r'(?:[\u3400-\u9fff]{1,8}[\u6c64\u6e6f\u4e38\u6563]|(?:[\s-]+[a-z]{1,12}){0,5}[\s-]+(?:decoction|formula|tang|wan|san)\b)', after, re.I):
                continue
            return spelling
        return ''


PUBLIC_NAMES = NameIndex('hkbu-names-20261109', (
    Entity('HKBU-D00565', 'herb', '\u9ec4\u82aa', 'root', 'materia_medica', '',
           ('\u9ec4\u82aa', '\u9ec3\u82aa', 'Huang Qi', 'Huangqi', 'Milkvetch Root', 'Radix Astragali', 'Astragali Radix')),
    Entity('HKBU-F00067', 'formula', '\u56db\u541b\u5b50\u6c64', 'classical_formula', 'decoction', '',
           ('\u56db\u541b\u5b50\u6c64', '\u56db\u541b\u5b50\u6e6f', 'Si Jun Zi Tang', 'Four Gentlemen Decoction')),
))


def load_names():
    configured = os.environ.get('DEPARTMENT_KNOWLEDGE_ALIAS_MANIFEST')
    if not configured:
        return PUBLIC_NAMES
    return _load_manifest(configured)


@lru_cache(maxsize=4)
def _load_manifest(configured):
    path = Path(configured)
    try:
        if not path.is_absolute() or path.name != 'dictionary_manifest.json' or path.stat().st_size > 65536:
            raise ValueError
        manifest = json.loads(path.read_text(encoding='utf-8-sig'))
        version = manifest['item_normalization']['version']
        metadata = path.with_name('approved_metadata.csv')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', version) or metadata.stat().st_size > 4*1024*1024:
            raise ValueError
        raw = metadata.read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest['metadata_sha256']:
            raise ValueError
        rows = list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
        if not rows or len(rows) != manifest['approved_mappings'] or len(rows) > 10000:
            raise ValueError
        groups = {}
        identifiers = {}
        for row in rows:
            if row['review_status'] != 'approved' or not row['reviewer_id'] or not row['evidence_reference']:
                raise ValueError
            identity = tuple(row[k] for k in ('canonical_item_id', 'item_type', 'proposed_item_name', 'preparation', 'dosage_form', 'unit'))
            if not all(isinstance(v, str) and v.strip() and _key(v) != 'unknown' for v in identity):
                raise ValueError
            if identifiers.setdefault(identity[0], identity) != identity:
                raise ValueError
            # Keep non-herb entities for longest-name disambiguation only.
            forms = (row['source_item_name'], row['proposed_item_name'])
            if any(not isinstance(n, str) or not n.strip() or len(n) > 160 or not n.isprintable() for n in forms):
                raise ValueError
            groups.setdefault(identity, set()).update(forms)
        return NameIndex(version, [Entity(*identity, tuple(sorted(names))) for identity, names in groups.items()])
    except (OSError, UnicodeError, TypeError, ValueError, KeyError, csv.Error):
        raise ValueError('invalid_reviewed_name_manifest') from None
