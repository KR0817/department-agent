# Source review and local OCR comparison

The source-map response includes `text_start_utf16` (inclusive) and `text_end_utf16` (exclusive) for each match. Both refer to the unmodified text of that page. The server locates the excerpt after removing whitespace and maps each match back to the original text. The browser marks the original slice, including any interior newline. The existing compact occurrence and OCR image boxes remain available. For responses from an older server, the reader uses literal matches.

Six source-map unit tests passed. An isolated synthetic upload was reviewed through the FastAPI endpoint and the Edge source dialog. A supplementary browser fixture used real server-calculated offsets and a generated scan to exercise cross-line text, repeated matches, supplementary Unicode and SVG boxes. All marks, text content and box counts matched at widths of 1440 and 390 pixels. The visual check found readable content and no outer horizontal overflow.

## Workbench OCR configuration

The clinical reader discovers Tesseract on PATH and also checks the standard Windows installation directory. Its default language set is `chi_sim+eng`. Set the operator-owned process environment variables `TESSERACT_EXECUTABLE` and `TESSERACT_TESSDATA_DIR` before starting a service to use a specific binary and installed language-data directory. `TESSERACT_LANGUAGE` selects another explicit language set. Configuration resolution at import performs no inference or network access and does not require OCR to be installed. Readiness checks the executable's reported languages. An incomplete language set stops recognition before a partial-language result can be used.

A separate authenticated Windows server accepted a synthetic PNG through the standard upload API, identified both Chinese field labels, returned three OCR lines with boxes, and served a byte-identical page image. It reported OCR ready with locally supplied Chinese and English language files. The local model endpoint was unavailable. The job retained recognized text and source geometry but ended in the failed model stage with zero structured fields. This run covers OCR ingest and source reading; the model stage requires a separate live verification. The deterministic CSV demo retains its previous behavior.

## Reproduce the synthetic benchmark

`scripts/benchmark_scan_ocr.py` generates 40 fictional two-page documents across four layouts. The field, value, unit, page and bounding box come directly from the rendering instructions. The last 10 documents use a compact layout reserved in the benchmark specification before testing. Use a locally available font with Simplified Chinese glyphs. The generator requires a new directory. Keep generated scans and models in an ignored working directory.

```text
python scripts/benchmark_scan_ocr.py generate --dataset work/ocr-samples --font PATH_TO_CJK_FONT
python scripts/benchmark_scan_ocr.py run --dataset work/ocr-samples --engine tesseract --tessdata PATH_TO_CHI_SIM_AND_ENG --report work/ocr-tesseract.json
python scripts/benchmark_scan_ocr.py run --dataset work/ocr-samples --engine paddle --det-model PATH_TO_PP_OCRV5_MOBILE_DET --rec-model PATH_TO_PP_OCRV5_MOBILE_REC --report work/ocr-paddle.json
```

The Tesseract run uses the application's existing local TSV adapter and page segmentation mode 6. The Paddle run requires a separate environment with PaddleOCR 3.3.2, PaddlePaddle 3.2.2, Pillow and pypdf. It uses local PP-OCRv5 mobile detection and recognition models on CPU with two threads and disables orientation, unwarping and model-source checks. Vertically overlapping Paddle cell detections are grouped into rows before scoring. Models and inputs are supplied locally. The Tesseract language model used in this run has Git blob ID `388bac276d033d06e5ed5ba7a7ad14ae58f97dab`. Paddle model revisions were [mobile detection](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det/tree/0d63e78e2b680928f6b1747d76a08db6e645efb7) and [mobile recognition](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_rec/tree/682f20538d8c086cb2128e5cfac775e6c4904e85).

The generator also writes `annotation-tasks.json` and `annotation-config.xml`. For independent Label Studio review, configure its local-file document root to the generated dataset directory, use the XML as the labeling interface, then import the task list. Reviewers see images without predicted labels and can draw a field rectangle and enter its value and unit. Human review and adjudication are pending.

## Measured results

Both engines processed the same 80 synthetic pages. Each expected row required an exact field, value and unit match on its expected page after removing whitespace. The geometry column additionally required intersection-over-union of at least 0.5 with the generated row box. Rates count expected rows, so extra unrelated recognitions do not reduce the numerator. Page association follows the input image identity. The detailed reports retain every prediction and the elapsed time per page.

| Engine | Exact on expected page | Exact plus geometry | Compact layout exact | Compact exact plus geometry | P95 per page |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tesseract 5.5.3, chi_sim+eng | 156/160 | 156/160 | 37/40 | 37/40 | 0.936 s |
| PaddleOCR 3.3.2, PP-OCRv5 mobile | 160/160 | 120/160 | 40/40 | 20/40 | 0.859 s |

The predefined checks found zero opposite-side value matches and zero substitutions among the monitored units in both runs. Missed or unparseable rows still count as failures on the primary exact-match metric. Each engine was run once with the same files on the development machine. Timings include the chosen adapter's per-page work, with model construction outside the timer. Processor load varied. The test manifest SHA-256 was `6e97627821964cd7b2ec71d1183e51a9a0d69890b9be5dbd0b0d75fb0353f700`.

Paddle recovered four additional exact rows, while its row boxes met the overlap threshold less often, especially on the compact layout. The application's OCR default stays in place. The next comparison should use independently annotated layouts, rotated scans and real-world print degradation within the department's local data boundary. These results describe generated reports and do not estimate clinical extraction accuracy.
