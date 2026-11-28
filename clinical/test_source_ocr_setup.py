"""Clinical OCR uses configured local binaries and both languages by default."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vendor.relay_ocr import LocalOcrUnavailable, LocalTesseractOcr


class SourceOcrSetupTests(unittest.TestCase):
    def test_configured_local_paths_and_clinical_languages(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / 'synthetic-tesseract'
            settings = {'TESSERACT_EXECUTABLE': str(executable), 'TESSERACT_TESSDATA_DIR': directory}
            with patch.dict(os.environ, settings, clear=True), patch('subprocess.run') as process:
                ocr = LocalTesseractOcr.from_environment(default_language='chi_sim+eng')
                process.assert_not_called()
                self.assertEqual(ocr.language, 'chi_sim+eng')
                self.assertEqual(ocr.executable, executable)
                self.assertEqual(ocr.tessdata_dir, Path(directory))
                self.assertFalse(ocr.ready())
                executable.touch()
                process.return_value.stdout = 'List of available languages (1):\neng\n'
                self.assertFalse(ocr.ready())
                with self.assertRaises(LocalOcrUnavailable):
                    ocr.extract(executable)
                process.return_value.stdout = 'List of available languages (2):\nchi_sim\neng\n'
                self.assertTrue(ocr.ready())
                self.assertEqual(process.call_args.args[0], [str(executable), '--tessdata-dir', directory, '--list-langs'])
                os.environ['TESSERACT_LANGUAGE'] = 'eng'
                self.assertEqual(LocalTesseractOcr.from_environment(default_language='chi_sim+eng').language, 'eng')
