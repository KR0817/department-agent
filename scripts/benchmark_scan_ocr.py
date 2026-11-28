"""Generate fictional lab reports and compare local OCR on the same pages."""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'clinical'))
from source_map import _ocr_page
from vendor.relay_ocr import LocalTesseractOcr


LAYOUTS = ('plain', 'ruled', 'striped', 'compact')
FIELDS = (('IgG', 'g/L'), ('C3', 'g/L'), ('\u5de6\u773c', 'mm'), ('\u53f3\u773c', 'mm'))


def generate(out, font_path):
    out.mkdir(parents=True, exist_ok=False)
    manifest = {'label_origin': 'synthetic_render_instructions', 'documents': 40,
                'held_out_layout': 'compact', 'font_sha256': hashlib.sha256(font_path.read_bytes()).hexdigest(),
                'pages': []}
    for doc in range(40):
        layout = LAYOUTS[doc // 10]
        size = 28 if layout == 'compact' else 35
        font = ImageFont.truetype(str(font_path), size)
        for page in (1, 2):
            name = f'SYN-{doc+1:03}-{page}.png'
            canvas = Image.new('RGB', (840, 430), 'white')
            draw = ImageDraw.Draw(canvas)
            draw.text((30, 20), f'SJD-SYNTHETIC  {doc+1:03} / {page}', font=font, fill='black')
            rows = []
            for j in range(2):
                i = (page - 1) * 2 + j
                field, unit = FIELDS[i]
                value = f'{10 + i * 3 + (doc % 7)}.{(doc+i) % 10}'
                y = 145 + j * (68 if layout == 'compact' else 93)
                xs = (45, 273, 460) if layout != 'compact' else (35, 180, 295)
                if layout == 'striped' and j % 2 == 0:
                    draw.rectangle((20, y-8, 680, y+55), fill='#e3e7eb')
                if layout == 'ruled':
                    draw.line((25, y+57, 680, y+57), fill='#949494', width=2)
                boxes = []
                for x, word in zip(xs, (field, value, unit)):
                    boxes.append(draw.textbbox((x, y), word, font=font))
                    draw.text((x, y), word, font=font, fill='black')
                rowbox = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                          max(b[2] for b in boxes), max(b[3] for b in boxes)]
                rows.append({'field': field, 'value': value, 'unit': unit, 'bbox': rowbox})
            canvas.save(out / name)
            manifest['pages'].append({'image': name, 'sha256': hashlib.sha256((out/name).read_bytes()).hexdigest(),
                                      'layout': layout, 'document': doc+1, 'page': page, 'rows': rows})
    (out/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=True, indent=2), encoding='utf-8')
    export_annotation_tasks(out, manifest)
    print(f'Generated {len(manifest["pages"])} synthetic pages.')


def export_annotation_tasks(out, manifest):
    # Independent reviewers receive images and blank controls, not the render targets.
    tasks = [{'data': {'image': '/data/local-files/?d=' + page['image'],
                       'document': page['document'], 'page': page['page']}} for page in manifest['pages']]
    (out/'annotation-tasks.json').write_text(json.dumps(tasks, indent=2), encoding='utf-8')
    labels = ''.join(f'<Label value="{field}"/>' for field, _ in FIELDS)
    config = ('<View><Image name="scan" value="$image"/><RectangleLabels name="field" toName="scan">'
              + labels + '</RectangleLabels><TextArea name="value" toName="scan" perRegion="true" '
              'required="true"/><TextArea name="unit" toName="scan" perRegion="true" required="true"/></View>')
    (out/'annotation-config.xml').write_text(config, encoding='utf-8')


def iou(a, b):
    width = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    overlap = width * height
    union = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - overlap
    return overlap / union if union else 0


def paddle_rows(result):
    # Paddle may detect each table cell independently. Group predictions
    # by vertical overlap without consulting any expected boxes or values.
    rows = []
    for box, text in sorted(zip(result['rec_boxes'], result['rec_texts']),
                            key=lambda item: int(item[0][1])):
        x, y, r, b = map(int, box)
        if r <= x or b <= y:
            continue
        for row in rows:
            _, top, _, bottom = row['bbox']
            if min(bottom, b) - max(top, y) >= 0.5 * min(bottom - top, b - y):
                break
        else:
            row = {'bbox': [x, y, r, b], 'cells': []}
            rows.append(row)
        left, top, right, bottom = row['bbox']
        row['bbox'] = [min(left,x), min(top,y), max(right,r), max(bottom,b)]
        row['cells'].append((x, text))
    return [{'text': ' '.join(word for _, word in sorted(row['cells'])), 'bbox': row['bbox']} for row in rows]


def read_engine(args):
    if args.engine == 'tesseract':
        ocr = LocalTesseractOcr(language='chi_sim+eng', tessdata_dir=args.tessdata)
        version = subprocess.check_output([str(ocr.executable), '--version'], text=True).splitlines()[0]
        return version, lambda path: _ocr_page(path, ocr)['lines']
    if not all(path and path.is_dir() for path in (args.det_model, args.rec_model)):
        raise ValueError('Paddle requires explicit local detection and recognition model directories.')
    os.environ['PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK'] = 'True'
    import paddleocr
    engine = paddleocr.PaddleOCR(device='cpu', cpu_threads=2,
                                 text_detection_model_name='PP-OCRv5_mobile_det',
                                 text_recognition_model_name='PP-OCRv5_mobile_rec',
                                 text_detection_model_dir=str(args.det_model),
                                 text_recognition_model_dir=str(args.rec_model),
                                 use_doc_orientation_classify=False, use_doc_unwarping=False,
                                 use_textline_orientation=False)
    return paddleocr.__version__, lambda path: paddle_rows(next(iter(engine.predict(str(path)))))


def score_pages(manifest, observed, layout):
    subset = [p for p in manifest['pages'] if layout is None or p['layout'] == layout]
    totals = dict(expected_fields=0, exact_on_expected_page=0, exact_with_iou_at_least_half=0,
                  opposite_side_value_on_page=0, reference_value_with_wrong_unit=0)
    timings = []
    for page in subset:
        result = observed[page['image']]
        timings.append(result['seconds'])
        parsed = [(re.sub(r'\s+', '', row['text']), row['bbox']) for row in result['rows']]
        for row in page['rows']:
            totals['expected_fields'] += 1
            field, value, unit = row['field'], row['value'], row['unit']
            exact = [box for text, box in parsed if text == field + value + unit]
            totals['exact_on_expected_page'] += int(bool(exact))
            totals['exact_with_iou_at_least_half'] += int(any(iou(row['bbox'], box) >= 0.5 for box in exact))
            opposite = {'\u5de6\u773c':'\u53f3\u773c', '\u53f3\u773c':'\u5de6\u773c'}.get(field)
            if opposite:
                totals['opposite_side_value_on_page'] += int(any(text == opposite + value + unit for text, _ in parsed))
            totals['reference_value_with_wrong_unit'] += int(any(
                text == field + value + other for text,_ in parsed for other in ('g/L','mm','mg/L') if other != unit))
    totals['pages'] = len(subset)
    totals['field_value_unit_exact_rate'] = totals['exact_on_expected_page'] / totals['expected_fields']
    totals['page_p95_seconds'] = round(sorted(timings)[math.ceil(.95*len(timings))-1], 3)
    return totals


def benchmark(args):
    manifest = json.loads((args.dataset/'manifest.json').read_text(encoding='utf-8'))
    if manifest['label_origin'] != 'synthetic_render_instructions' or len(manifest['pages']) != 80:
        raise ValueError('Expected the generated synthetic benchmark.')
    version, recognize = read_engine(args)
    observed = {}
    for page in manifest['pages']:
        name = page['image']
        if not re.fullmatch(r'SYN-[0-9]{3}-[12]\.png', name) or name in observed:
            raise ValueError('Invalid synthetic page identity.')
        path = args.dataset / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != page['sha256']:
            raise ValueError('Synthetic page changed.')
        start = time.monotonic()
        rows = recognize(path)
        observed[name] = {'rows': rows, 'seconds': round(time.monotonic()-start, 6)}
    report = {'engine': args.engine, 'version': version,
              'manifest_sha256': hashlib.sha256((args.dataset/'manifest.json').read_bytes()).hexdigest(),
              'all': score_pages(manifest, observed, None),
              'by_layout': {layout: score_pages(manifest, observed, layout) for layout in LAYOUTS},
              'held_out_layout': manifest['held_out_layout'], 'predictions': observed,
              'label_origin': manifest['label_origin']}
    with args.report.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=True, indent=2)
    print(json.dumps(report['all']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    gen = commands.add_parser('generate')
    gen.add_argument('--dataset', type=Path, required=True)
    gen.add_argument('--font', type=Path, required=True)
    run = commands.add_parser('run')
    run.add_argument('--dataset', type=Path, required=True)
    run.add_argument('--engine', choices=['tesseract','paddle'], required=True)
    run.add_argument('--report', type=Path, required=True)
    run.add_argument('--tessdata', type=Path)
    run.add_argument('--det-model', type=Path)
    run.add_argument('--rec-model', type=Path)
    options = parser.parse_args()
    if options.action == 'generate':
        generate(options.dataset, options.font)
    else:
        benchmark(options)
