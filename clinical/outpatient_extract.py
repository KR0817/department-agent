"""Source-bound outpatient note suggestions for manual review."""
import datetime as dt
import re
from PIL import Image

from extract import read_document
from patient_registry import PATIENT_ID


FIELDS = ('visit_time', 'location', 'chief_complaint', 'present_illness', 'past_history',
          'family_history', 'medications', 'other_symptoms', 'tongue_pulse')

# Recognize headings, not mentions of diseases or treatments in narrative text.
HEADINGS = {
    'patient_id': ('\u60a3\u8005\u7f16\u53f7', '\u60a3\u8005ID', '\u60a3\u8005\u53f7', '\u75c5\u5386\u53f7', '\u95e8\u8bca\u53f7', '\u75c5\u6848\u53f7', 'Patient ID'),
    'name': ('\u60a3\u8005\u59d3\u540d', '\u59d3\u540d', 'Patient name', 'Name'),
    'visit_time': ('\u5c31\u8bca\u65f6\u95f4', '\u5c31\u8bca\u65e5\u671f', '\u95e8\u8bca\u65e5\u671f', '\u95e8\u8bca\u65f6\u95f4', '\u63a5\u8bca\u65f6\u95f4', '\u5c31\u8bca\u65e5\u671f\u65f6\u95f4',
                   '\u8bca\u7597\u65e5\u671f', '\u65e5\u671f', '\u65f6\u95f4', 'Visit date', 'Visit time'),
    'location': ('\u5c31\u8bca\u5730\u70b9', '\u95e8\u8bca\u5730\u70b9', '\u5730\u70b9', '\u5c31\u8bca\u673a\u6784', '\u5c31\u8bca\u533b\u9662', '\u533b\u7597\u673a\u6784', '\u5c31\u8bca\u9662\u533a', '\u533b\u9662\u540d\u79f0', '\u533b\u9662',
                 '\u9662\u533a', '\u5c31\u8bca\u79d1\u5ba4', '\u5c31\u8bca\u79d1\u522b', '\u79d1\u5ba4', 'Visit location'),
    'chief_complaint': ('\u4e3b\u8bc9', '\u4e3b\u8981\u8bc9\u6c42', '\u4e3b\u8ff0', 'Chief complaint'),
    'present_illness': ('\u73b0\u75c5\u53f2', '\u73b0\u75c5\u60c5\u51b5', '\u73b0\u75c5\u7ecf\u8fc7', 'History of present illness'),
    'past_history': ('\u65e2\u5f80\u53f2', '\u65e2\u5f80\u75c5\u53f2', '\u65e2\u5f80\u75be\u75c5\u53f2', 'Past medical history'),
    'family_history': ('\u5bb6\u65cf\u53f2', '\u5bb6\u65cf\u75c5\u53f2', 'Family history'),
    'medications': ('\u7528\u836f', '\u7528\u836f\u60c5\u51b5', '\u670d\u836f\u60c5\u51b5', '\u76ee\u524d\u7528\u836f', '\u5f53\u524d\u7528\u836f', '\u8fd1\u671f\u7528\u836f', '\u7528\u836f\u53f2',
                    '\u836f\u7269\u6cbb\u7597', '\u7528\u836f\u8bb0\u5f55', '\u5904\u65b9', 'Medications'),
    'other_symptoms': ('\u5176\u4ed6\u75c7\u72b6', '\u5176\u5b83\u75c7\u72b6', '\u4f34\u968f\u75c7\u72b6', 'Other symptoms'),
    'tongue_pulse': ('\u820c\u8109', '\u820c\u8c61\u8109\u8c61', '\u820c\u8c61\u53ca\u8109\u8c61', '\u820c\u8109\u60c5\u51b5', 'Tongue and pulse'),
    'tongue': ('\u820c\u8c61', '\u820c\u8bca', '\u820c\u8d28', '\u820c\u82d4', '\u820c'),
    'pulse': ('\u8109\u8c61', '\u8109\u8bca', '\u8109'),
    'ignore': ('\u6027\u522b', '\u5e74\u9f84', '\u51fa\u751f\u65e5\u671f', '\u51fa\u751f\u65f6\u95f4', '\u68c0\u67e5\u65e5\u671f', '\u68c0\u9a8c\u65e5\u671f', '\u6253\u5370\u65e5\u671f',
               '\u6253\u5370\u65f6\u95f4', '\u590d\u8bca\u8ba1\u5212', '\u590d\u8bca\u65e5\u671f', '\u533b\u5e08\u7b7e\u540d', '\u533b\u5e08', '\u8bca\u65ad', '\u4f53\u683c\u68c0\u67e5',
               '\u5b9e\u9a8c\u5ba4\u68c0\u67e5', '\u8f85\u52a9\u68c0\u67e5', '\u836f\u7269\u8fc7\u654f\u53f2', '\u8fc7\u654f\u53f2', '\u4e2a\u4eba\u53f2', '\u4f4f\u5740', 'Age', 'Sex', 'Date of birth', 'DOB'),
}


def _compact(label):
    return re.sub(r'[ \t\u3000]+', '', label).casefold()


LABELS = {_compact(label): section for section, labels in HEADINGS.items() for label in labels}
HSPACE = r'[ \t\u3000]*'
TOKENS = '|'.join(HSPACE.join(map(re.escape, label)) for label in sorted(LABELS, key=len, reverse=True))
# Shared heading grammar supports OCR spacing, both colon forms and bracketed headings.
HEADER = re.compile(r'(?<!\w)(?P<bracket>\u3010)?(?P<label>' + TOKENS + r')' + HSPACE
                    + r'(?(bracket)\u3011' + HSPACE + r'[:\uff1a]?|[:\uff1a])', re.I)
BARE_HEADER = re.compile(r'^[ \t]*(?P<label>' + TOKENS + r')(?=[ \t]|$)[ \t]*', re.I)
UNKNOWN_HEADER = re.compile(r'^[ \t]*(?:\u3010[^\u3011\n]{1,20}\u3011|[A-Za-z\u4e00-\u9fff][A-Za-z \u4e00-\u9fff]{0,18}[:\uff1a])')
SEPARATOR = ' \t,\uff0c;\uff1b|'
DATE = re.compile(r'(\d{4})[-/.\u5e74](\d{1,2})[-/.\u6708](\d{1,2})\u65e5?(?:[T\s]+(\d{1,2})[:\uff1a\u65f6](\d{2})\u5206?(?::(\d{2}))?)?')
CLOCK = re.compile(r'(\d{1,2})[:\uff1a\u65f6](\d{2})\u5206?(?::(\d{2}))?')


def _sections(text):
    """Slice literal values; a new or unsupported heading ends the prior section."""
    sections = []
    current = None
    section = None
    narrative = []
    for line in text.splitlines():
        if not line.strip():
            continue
        marks = list(HEADER.finditer(line))
        bare = BARE_HEADER.match(line) if not marks or line[:marks[0].start()].strip() else None
        if bare and (not marks or bare.end() <= marks[0].start()):
            marks.insert(0, bare)
        prefix = line[:marks[0].start()] if marks else line
        if prefix.strip() == 'SJD-SYNTHETIC':
            current = None
            section = None
        elif UNKNOWN_HEADER.match(prefix):
            current = None
            section = 'ignore'
        elif prefix.strip() and (section is None or (current and section in ('patient_id', 'name', 'visit_time', 'location'))):
            narrative.append(prefix.strip())
        elif current is not None and prefix.strip(SEPARATOR):
            current.append(prefix.strip(SEPARATOR))
        for index, match in enumerate(marks):
            heading = _compact(match['label'])
            current = []
            section = LABELS[heading]
            sections.append((section, heading, current))
            stop = marks[index + 1].start() if index + 1 < len(marks) else len(line)
            value = line[match.end():stop].strip(SEPARATOR)
            if value:
                current.append(value)
    return [(key, label, '\n'.join(lines)) for key, label, lines in sections], narrative


# Only unheaded text can supply fallback suggestions. A date in a history
# or a planned return inside a clinical section is not the date of this note.
ENCOUNTER_SENTENCE = re.compile(
    r'(?:\u60a3\u8005)?(?:\u4e8e)?(?P<when>\d{4}[-/.\u5e74]\d{1,2}[-/.\u6708]\d{1,2}\u65e5?)\s*'
    r'(?:\u5728|\u4e8e)(?P<where>[\u4e00-\u9fffA-Za-z0-9]{2,45})\u5c31\u8bca')
COMPLAINT_SENTENCE = re.compile(
    r'\u60a3\u8005\u81ea\u8bc9[^\uff0c,\u3002\uff1b;]{0,48}(?:\u75db|\u80bf|\u4e4f\u529b|\u53e3\u5e72|\u773c\u5e72|\u53d1\u70ed|\u54b3\u55fd|\u9ebb\u6728|\u6668\u50f5)'
    r'(?:\u53cd\u590d)?[\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u534a\u4e24\d]+(?:\u4e2a)?(?:\u5c0f\u65f6|\u65e5|\u5929|\u5468|\u6708|\u5e74)(?:\u4f59)?')


def _narrative_suggestions(lines):
    suggestions = {key: set() for key in ('chief_complaint', 'past_history', 'family_history')}
    visits = set()
    for line in lines:
        for match in re.finditer(r'[^\u3002\uff01\uff1f!?\uff1b;]+[\u3002\uff01\uff1f!?\uff1b;]?', line):
            sentence = match.group().strip()
            if re.search(r'\u8ba1\u5212|\u9884\u7ea6|\u5efa\u8bae|\u4e0b\u6b21|\u5982\u679c|[\uff1f?]|^(?:\u60a3\u8005)?\u62df|\u62df(?:\u5728|\u4e8e|\u5230|\u590d\u8bca|\u5c31\u8bca|\d)', sentence):
                continue
            body = sentence.rstrip('\u3002\uff1b;')
            visit = ENCOUNTER_SENTENCE.fullmatch(body)
            if visit:
                day = _visit_time([visit['when']])
                if (day and day <= dt.date.today().isoformat()
                        and re.search(r'\u533b\u9662|\u536b\u751f\u9662|\u8bca\u6240|\u95e8\u8bca|\u536b\u751f\u670d\u52a1\u4e2d\u5fc3', visit['where'])):
                    visits.add((day, visit['where']))
            elif (COMPLAINT_SENTENCE.fullmatch(body)
                  and not re.search(r'\u5426\u8ba4|\u672a\u89c1|\u672a\u8bc9|\u65e0|\u670d\u836f|\u670d\u7528|\u6cbb\u7597', body)):
                suggestions['chief_complaint'].add(sentence)
            elif re.fullmatch(r'\u65e2\u5f80(?:\u5426\u8ba4|\u65e0|\u66fe\u60a3|\u6709)[^\uff0c,\u3002\uff1b;]{1,80}', body):
                suggestions['past_history'].add(sentence)
            elif re.fullmatch(r'\u5bb6\u65cf\u4e2d(?:\u65e0|\u6709|\u672a\u89c1|\u672a\u95fb)[^\uff0c,\u3002\uff1b;]{1,80}', body):
                suggestions['family_history'].add(sentence)
    if len(visits) > 1:
        raise ValueError('Multiple outpatient encounters; separate the visits before uploading')
    result = {key: next(iter(items)) for key, items in suggestions.items() if len(items) == 1}
    if visits:
        result['visit_time'], result['location'] = next(iter(visits))
    return result


def _visit_time(values):
    days, clocks = set(), set()
    malformed = False
    precision = 'minutes'
    for value in values:
        value = value.strip()
        match = DATE.fullmatch(value)
        clock = CLOCK.fullmatch(value)
        try:
            if match:
                year, month, day, hour, minute, second = match.groups()
                if second is not None:
                    precision = 'seconds'
                days.add(dt.date(int(year), int(month), int(day)))
                if hour:
                    clocks.add(dt.time(int(hour), int(minute), int(second or 0)))
            elif clock:
                hour, minute, second = clock.groups()
                if second is not None:
                    precision = 'seconds'
                clocks.add(dt.time(int(hour), int(minute), int(second or 0)))
            else:
                malformed = True
        except ValueError:
            malformed = True
    if len(days) > 1 or len(clocks) > 1:
        raise ValueError('Multiple visit dates or times; separate the visits before uploading')
    if malformed or not days:
        return ''
    day = next(iter(days)).isoformat()
    return day + 'T' + next(iter(clocks)).isoformat(timespec=precision) if clocks else day


def _identity(values, key):
    if len(values) > 1:
        raise ValueError('Multiple explicit patient identities; separate the records')
    value = next(iter(values), '')
    if value and (key == 'patient_id' and not PATIENT_ID.fullmatch(value)
                  or key == 'name' and (len(value) > 80 or not value.isprintable())):
        raise ValueError('Explicit patient identity is malformed; review the source')
    return value


def recognize_file(path, suffix, require_synthetic=False):
    suffix = suffix.lower()
    if suffix not in ('.txt', '.png', '.jpg', '.jpeg'):
        raise ValueError('Upload a TXT, PNG or JPEG outpatient record')
    if suffix != '.txt':
        with path.open('rb') as stream:
            header = stream.read(8)
        signature = b'\x89PNG\r\n\x1a\n' if suffix == '.png' else b'\xff\xd8\xff'
        if not header.startswith(signature):
            raise ValueError('Image encoding does not match the file extension')
    try:
        text, method = read_document(path, suffix, require_synthetic=require_synthetic)
    except (Image.DecompressionBombError, OSError) as exc:
        raise ValueError('Image or text could not be decoded within allowed limits') from exc
    if any(ord(ch) < 32 and ch not in '\t\n\r' for ch in text):
        raise ValueError('Source contains unsupported binary characters')
    parts = {key: [] for key in (*FIELDS, 'patient_id', 'name')}
    sections, narrative = _sections(text)
    for section, label, value in sections:
        if not value or section == 'ignore':
            continue
        if section in ('tongue', 'pulse'):
            section, value = 'tongue_pulse', label + '\uff1a' + value
        if value not in parts[section]:
            parts[section].append(value)
    if len(parts['chief_complaint']) > 1 and len(parts['present_illness']) > 1:
        raise ValueError('Multiple visit sections; separate the visits before uploading')
    fields = {key: '\n'.join(parts[key]) for key in FIELDS}
    fields['visit_time'] = _visit_time(parts['visit_time'])
    suggested = _narrative_suggestions(narrative)
    if 'visit_time' in suggested:
        _visit_time([*parts['visit_time'], suggested['visit_time']])
    labeled = {section for section, _, _ in sections}
    fields.update({key: value for key, value in suggested.items() if key not in labeled})
    return {'text': text, 'method': method, 'fields': fields,
            'patient_id': _identity(parts['patient_id'], 'patient_id'),
            'name': _identity(parts['name'], 'name')}
