# MingYiRx prescription module

This source-only module retains the original prescription analytics, cohort and network calculations, source-separated dashboard, exact-prescription teaching renderer, reviewed case import, longitudinal comparisons, and append-only local collections. The original module code in this revision uses the [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE). Third-party components retain [their own terms](../THIRD_PARTY_NOTICES.md).

## Public demonstration

From the repository root, run:

```powershell
uv run python scripts/build_prescription_demo.py
```

The builder accepts only invented fixtures and writes all 14 application assets to `prescription/work/demo-site`. Intermediate generated files stay in the adjacent ignored `demo-site-build` directory. Existing output directories are refused. The parent launcher may reuse a previously verified demo site.

The aggregate dashboard, clinical shell, exact-prescription page and inheritance page use the original renderers. The report and report downloads contain clearly labeled fictional examples. They preserve navigation, disease switching, source details and downloads, but do not reproduce private historical reports, their appearance or medical claims. Fabricated display values are not calculated study estimates. No original clinical exports, generated private pages, real literature excerpts or case histories are distributed.

## Local workspace

The integrated launcher supplies the application site and a separate collection directory under this module's ignored `work/` directory. A real Git checkout is needed for the original `git check-ignore` privacy check. Do not remove that check or put collections in tracked source folders. Revisions preserve the original source hash, human review decisions and collection history; changing synthetic/real collection mode is refused.

TXT, CSV, JSON and DOCX parsing use the Python standard library. PDF text extraction requires `pypdf`; scanned PDFs must be exported as images. Image OCR uses Windows local OCR through `src/mingyirx/clinical_ocr.ps1` and is unavailable on other operating systems. The demo does not establish OCR performance or clinical accuracy.

## Configuration and tests

In the inheritance workspace, open **来源核验 → 处方访次记录完整性** to inspect the frozen snapshot. Each visit with a prescription contributes once to the symptom, tongue, pulse, syndrome and treatment principle checks. Symptom severity uses only prescribed visits with coded symptoms and requires a recorded severity for every symptom. A recorded zero is valid. In the synthetic teaching collection, select a missing entry to open the original visit. Private snapshots show only aggregate rows for which both the recorded and missing groups have either zero or at least ten distinct patients.

In the adjacent-visit case workspace, open **查看计算范围** to review all candidate
visit pairs in the loaded collection. Dose comparisons count distinct retained
medicines within each ordered pair. Each excluded entry counts once in the total
and may carry several reasons. The links in the pair table open the relevant
visit. Synthetic bundles support JSON download in the browser. An operator can
also export the same calculation from a verified frozen package to a new local
file using the module's existing private-output rules:

```powershell
python -m mingyirx inheritance-scope --input-dir <frozen-directory> --output <new-output.json>
```

**两套规则的患者队列比较** on the same page compares people with at least two
prescribed visits (A) and people with a syndrome code on at least one prescribed
visit (B). It counts patients once by subject ID across cases and counts each
prescribed visit by case and visit ID. For each group the selected medicine's
numerator counts patients with any recorded exposure across their prescribed
visits. The denominator is the group's distinct patients. A zero denominator
has no defined rate. The group totals and the three mutually exclusive regions
use the same frozen snapshot. The export contains every selectable medicine.
For clinical snapshots, small or differencing-sensitive cells suppress the
whole size or exposure comparison family. Export clinical summaries locally:

```sh
python -m mingyirx inheritance-cohorts --input-dir <frozen-directory> --output <new-output.json>
```

In the source review stage, **处方访次记录完整性** shows six documentation measures.
On a synthetic snapshot, choose a missing visit and use **查看该访次** to inspect it.
Beside the visit selector, **返回待核对访次列表** takes you back to the same field
and selected visit, with keyboard focus ready to choose the next one.

Use **导出记录完整性 JSON** on a synthetic teaching snapshot, or export the same
aggregate report from a verified frozen package:

```sh
python -m mingyirx inheritance-completeness --input-dir <frozen-directory> --output <new-output.json>
```

The report includes the content hash, revision and synthetic flag. Each field
has its denominator definition, counts of recorded, eligible and missing visits,
and a percentage rounded to one decimal. Symptom severity uses prescribed visits
with coded symptoms and counts a visit as complete when every coded symptom has
a recorded severity. A `no_eligible_visits` row has zero counts and a null
percentage. A `suppressed` row has null counts and percentage. When the symptom
count is suppressed, its dependent severity row is also suppressed. Choose a new
output path outside the frozen input directory to preserve its manifest. The local command
uses the same private-output and new-file checks as the other frozen-package
exports.

In **病例推演**, the synthetic teaching page retains the four input fields for
each case and visit until the page is refreshed or closed. **保存作答并揭示历史记录**
reveals that visit's historical record and captures the attempt available for
download. Later edits stay in the form. Save again to update the exported answer.

`configs/example.json` and `data/synthetic/` are public synthetic fixtures. `configs/local_gb18030.template.json` is a generic local-import column contract with no original input filenames or hashes. Supply authorized local inputs and their hashes in ignored configuration copies before using original-source processing. `configs/exact_rx_teaching_rules.json` contains explicitly fictional, unvalidated writing prompts.

Run the module tests from the repository root:

```powershell
$env:PYTHONPATH = "prescription/src"
uv run python -m unittest discover -s prescription/tests -p "test_*.py"
```

The JavaScript checks use Node.js when available. See `third_party/threeui/` for the preserved third-party license, source provenance and adaptation notices. Private source projects and their Git histories were not copied into this distribution.
