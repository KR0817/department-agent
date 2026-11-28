"""Synthetic outpatient-note reader and field attribution regression tests."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

from outpatient_extract import FIELDS, recognize_file


class OutpatientExtractionTests(unittest.TestCase):
    def parse(self, text, encoding='utf-8', require_synthetic=True):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'note.txt'
            path.write_bytes(text.encode(encoding))
            return recognize_file(path, '.txt', require_synthetic)

    def test_txt_all_fields_gb18030_identity_and_explicit_negatives(self):
        source = ('SJD-SYNTHETIC\n\u60a3\u8005\u7f16\u53f7\uff1aSIM-1\uff1b\u59d3\u540d\uff1a\u6a21\u62df\u7532\n\u5c31\u8bca\u65e5\u671f\uff1a2026\u5e7411\u670819\u65e5 \u5c31\u8bca\u65f6\u95f4\uff1a09:30\n'
                  '\u5c31\u8bca\u5730\u70b9\uff1a\u6a21\u62df\u95e8\u8bca\n\u4e3b\u8bc9\uff1a\u5173\u8282\u75db\u4e09\u65e5\u3002\n\u73b0\u75c5\u53f2\uff1a\u75bc\u75db\u968f\u6d3b\u52a8\u52a0\u91cd\u3002\n\u4f11\u606f\u540e\u7f13\u89e3\u3002\n'
                  '\u65e2\u5f80\u53f2\uff1a\u5426\u8ba4\u9ad8\u8840\u538b\u3002\n\u5bb6\u65cf\u53f2\uff1a\u4e0d\u8be6\n\u7528\u836f\uff1a\u672a\u670d\u836f\n\u5176\u4ed6\u75c7\u72b6\uff1a\u65e0\u53d1\u70ed\n\u820c\u8109\uff1a\u820c\u7ea2\u3001\u8109\u7ec6\u3002')
        result = self.parse(source, encoding='gb18030')
        self.assertEqual(result['text'], source)
        self.assertEqual(result['patient_id'], 'SIM-1')
        self.assertEqual(result['name'], '\u6a21\u62df\u7532')
        self.assertEqual(set(result['fields']), set(FIELDS))
        self.assertEqual(tuple(result['fields'].values()),
                         ('2026-11-19T09:30', '\u6a21\u62df\u95e8\u8bca', '\u5173\u8282\u75db\u4e09\u65e5\u3002', '\u75bc\u75db\u968f\u6d3b\u52a8\u52a0\u91cd\u3002\n\u4f11\u606f\u540e\u7f13\u89e3\u3002',
                          '\u5426\u8ba4\u9ad8\u8840\u538b\u3002', '\u4e0d\u8be6', '\u672a\u670d\u836f', '\u65e0\u53d1\u70ed', '\u820c\u7ea2\u3001\u8109\u7ec6\u3002'))

    def test_ocr_heading_whitespace_brackets_same_line_and_separate_tongue_pulse(self):
        expected = '\u3010\u4e3b \u8bc9\u3011\u53e3\u5e72\uff1b\u3010\u7528 \u836f\u3011\u65e0\uff1b\u820c \u8c61\uff1a\u6de1\u7ea2\uff1b\u8109\u8c61\uff1a\u7ec6\n'
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / 'synthetic.png'
            Image.new('L', (2, 2)).save(image)
            with patch('outpatient_extract.read_document', return_value=(expected, 'local-ocr')):
                result = recognize_file(image, '.PNG', False)
        self.assertEqual(result['method'], 'local-ocr')
        self.assertEqual(result['fields']['chief_complaint'], '\u53e3\u5e72')
        self.assertEqual(result['fields']['medications'], '\u65e0')
        self.assertEqual(result['fields']['tongue_pulse'], '\u820c\u8c61\uff1a\u6de1\u7ea2\n\u8109\u8c61\uff1a\u7ec6')
        self.assertEqual(result['fields']['family_history'], '')

    def test_no_inferred_visit_date_or_patient(self):
        result = self.parse('SJD-SYNTHETIC\n\u51fa\u751f\u65e5\u671f\uff1a1980-01-01\n\u65e2\u5f80\u53f2\uff1a2025-01-01\u66fe\u5230\u95e8\u8bca\u3002\n\u6253\u5370\u65f6\u95f4\uff1a2026-11-19\n')
        self.assertEqual(result['fields']['visit_time'], '')
        self.assertEqual(result['patient_id'], '')
        self.assertEqual(result['name'], '')
        self.assertEqual(result['fields']['past_history'], '2025-01-01\u66fe\u5230\u95e8\u8bca\u3002')

    def test_invalid_dates_and_times_leave_visit_time_blank(self):
        with_seconds = self.parse('SJD-SYNTHETIC\nVisit time: 2026-11-19 09:30:45')
        self.assertEqual(with_seconds['fields']['visit_time'], '2026-11-19T09:30:45')
        for date in ('2026-02-31', '2026/11/19 29:12', '\u5927\u7ea6\u4e09\u5468\u524d', '09:30'):
            with self.subTest(date=date):
                self.assertEqual(self.parse('SJD-SYNTHETIC\n\u5c31\u8bca\u65f6\u95f4\uff1a' + date)['fields']['visit_time'], '')

    def test_alternate_identity_or_multiple_visits_requires_separate_files(self):
        for lines in ('\u75c5\u5386\u53f7\uff1aSIM-1\n\u60a3\u8005\u7f16\u53f7\uff1aSIM-2', '\u59d3\u540d\uff1a\u6a21\u62df\u7532\n\u60a3\u8005\u59d3\u540d\uff1a\u6a21\u62df\u4e59',
                      '\u5c31\u8bca\u65f6\u95f4\uff1a2026-11-01\n\u5c31\u8bca\u65f6\u95f4\uff1a2026-11-08',
                      '\u4e3b\u8bc9\uff1a\u53e3\u5e72\n\u73b0\u75c5\u53f2\uff1a\u4e00\u5929\n\u4e3b\u8bc9\uff1a\u773c\u5e72\n\u73b0\u75c5\u53f2\uff1a\u4e24\u5929'):
            with self.subTest(lines=lines), self.assertRaisesRegex(ValueError, 'Multiple'):
                self.parse('SJD-SYNTHETIC\n' + lines)

    def test_unsupported_sections_are_not_incorporated_into_history(self):
        source = 'SJD-SYNTHETIC\n\u73b0\u75c5\u53f2 \u4e00\u5468\u6765\u53e3\u5e72\u3002\n\u8f85\u52a9\u68c0\u67e5\uff1a\u5e38\u89c4\u5316\u9a8c\u3002\n\u533b\u5631\u5185\u5bb9\uff1a\u968f\u8bca\u3002\n\u4e3b\u8bc9\n\u624b\u90e8\u75bc\u75db\u3002'
        fields = self.parse(source)['fields']
        self.assertEqual(fields['present_illness'], '\u4e00\u5468\u6765\u53e3\u5e72\u3002')
        self.assertEqual(fields['chief_complaint'], '\u624b\u90e8\u75bc\u75db\u3002')

    def test_unknown_only_narrative_remains_available_for_review(self):
        source = 'SJD-SYNTHETIC\n\u5408\u6210\u7684\u95e8\u8bca\u8d44\u6599\uff0c\u9700\u8981\u624b\u5de5\u6838\u5bf9\u3002'
        result = self.parse(source)
        self.assertEqual(result['text'], source)
        self.assertTrue(all(not value for value in result['fields'].values()))

    def test_mode_suffix_and_binary_boundaries(self):
        with self.assertRaisesRegex(ValueError, 'marked fixtures'):
            self.parse('\u4e3b\u8bc9\uff1a\u53e3\u5e72')
        self.assertEqual(self.parse('\u4e3b\u8bc9\uff1a\u53e3\u5e72', require_synthetic=False)['fields']['chief_complaint'], '\u53e3\u5e72')
        with self.assertRaisesRegex(ValueError, 'PNG or JPEG'):
            recognize_file(Path('unused.docx'), '.docx', False)
        with self.assertRaisesRegex(ValueError, 'binary'):
            self.parse('SJD-SYNTHETIC\n\x00')

    def test_malformed_nonempty_identifier_does_not_enable_another_binding(self):
        with self.assertRaisesRegex(ValueError, 'identity is malformed'):
            self.parse('SJD-SYNTHETIC\n\u75c5\u5386\u53f7\uff1aSIM 101\n\u59d3\u540d\uff1a\u6a21\u62df\u7532')

    def test_renamed_image_and_oversized_dimensions_fail_before_ocr(self):
        with tempfile.TemporaryDirectory() as directory, patch('extract.OCR.extract') as ocr:
            path = Path(directory) / 'image.png'
            Image.new('L', (4, 4)).save(path, format='GIF')
            with self.assertRaisesRegex(ValueError, 'encoding'):
                recognize_file(path, '.png', False)
            Image.new('L', (4, 4)).save(path, format='PNG')
            with patch.object(Image, 'MAX_IMAGE_PIXELS', 3), self.assertRaisesRegex(ValueError, 'limits'):
                recognize_file(path, '.png', False)
            ocr.assert_not_called()

    def test_unheaded_explicit_encounter_and_statements_preserve_source(self):
        note = ('SJD-SYNTHETIC\nPatient ID: SIM-2\nName: Demo Two\n'
                '2020\u5e7411\u670812\u65e5\u5728\u6a21\u62df\u533b\u9662\u98ce\u6e7f\u79d1\u5c31\u8bca\u3002\u60a3\u8005\u81ea\u8bc9\u53cc\u624b\u5173\u8282\u75bc\u75db\u4e09\u65e5\u3002'
                '\u65e2\u5f80\u5426\u8ba4\u9ad8\u8840\u538b\u3002\u5bb6\u65cf\u4e2d\u65e0\u7c7b\u4f3c\u75c5\u53f2\u3002')
        result = self.parse(note)
        self.assertEqual(result['name'], 'Demo Two')
        fields = result['fields']
        self.assertEqual(fields['visit_time'], '2020-11-12')
        self.assertEqual(fields['location'], '\u6a21\u62df\u533b\u9662\u98ce\u6e7f\u79d1')
        self.assertEqual(fields['chief_complaint'], '\u60a3\u8005\u81ea\u8bc9\u53cc\u624b\u5173\u8282\u75bc\u75db\u4e09\u65e5\u3002')
        self.assertEqual(fields['past_history'], '\u65e2\u5f80\u5426\u8ba4\u9ad8\u8840\u538b\u3002')
        self.assertEqual(fields['family_history'], '\u5bb6\u65cf\u4e2d\u65e0\u7c7b\u4f3c\u75c5\u53f2\u3002')
        self.assertEqual(fields['present_illness'], '')
        self.assertEqual(fields['medications'], '')

    def test_unheaded_plans_history_dates_and_unclear_symptoms_remain_blank(self):
        note = ('SJD-SYNTHETIC\n\u8ba1\u52122020\u5e7411\u670812\u65e5\u5728\u6a21\u62df\u533b\u9662\u98ce\u6e7f\u79d1\u5c31\u8bca\u3002'
                '\u5efa\u8bae\u4e0b\u6b21\u590d\u8bca\u3002\u60a3\u8005\u81ea\u8bc9\u65e0\u5173\u8282\u75bc\u75db\u4e09\u65e5\u30022020-11-12\u3002\u53e3\u5e72\u3002\n'
                '\u65e2\u5f80\u53f2\uff1a2019\u5e7411\u670812\u65e5\u5728\u6a21\u62df\u533b\u9662\u98ce\u6e7f\u79d1\u5c31\u8bca\u3002')
        fields = self.parse(note)['fields']
        self.assertEqual(fields['visit_time'], '')
        self.assertEqual(fields['location'], '')
        self.assertEqual(fields['chief_complaint'], '')
        self.assertEqual(fields['past_history'], '2019\u5e7411\u670812\u65e5\u5728\u6a21\u62df\u533b\u9662\u98ce\u6e7f\u79d1\u5c31\u8bca\u3002')

    def test_headed_field_wins_and_conflicting_unheaded_encounters_are_rejected(self):
        note = ('SJD-SYNTHETIC\n\u60a3\u8005\u81ea\u8bc9\u53cc\u624b\u5173\u8282\u75bc\u75db\u4e09\u65e5\u3002\u5bb6\u65cf\u4e2d\u65e0\u7c7b\u4f3c\u75c5\u53f2\u3002\n'
                '\u4e3b\u8bc9\uff1a\u5de6\u8155\u75db\u3002 \u5bb6\u65cf\u53f2\uff1a')
        fields = self.parse(note)['fields']
        self.assertEqual(fields['chief_complaint'], '\u5de6\u8155\u75db\u3002')
        self.assertEqual(fields['family_history'], '')
        first = 'SJD-SYNTHETIC\n2020\u5e7411\u670812\u65e5\u5728\u6a21\u62df\u533b\u9662\u98ce\u6e7f\u79d1\u5c31\u8bca\u3002\n'
        for second in ('2020\u5e7411\u670813\u65e5\u5728\u6a21\u62df\u533b\u9662\u98ce\u6e7f\u79d1\u5c31\u8bca\u3002', '\u5c31\u8bca\u65e5\u671f\uff1a2020-11-13'):
            with self.subTest(second=second), self.assertRaisesRegex(ValueError, 'Multiple'):
                self.parse(first + second)
        conflicting = 'SJD-SYNTHETIC\n\u60a3\u8005\u81ea\u8bc9\u53cc\u624b\u5173\u8282\u75bc\u75db\u4e09\u65e5\u3002\u60a3\u8005\u81ea\u8bc9\u4e4f\u529b\u4e94\u5929\u3002'
        self.assertEqual(self.parse(conflicting)['fields']['chief_complaint'], '')
