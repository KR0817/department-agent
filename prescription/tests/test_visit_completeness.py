from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from mingyirx.dashboard_inheritance import render_inheritance
from mingyirx.inheritance import build_view, freeze_bundle
from mingyirx.visit_completeness import completeness_report, render_visit_completeness, visit_completeness
from test_dashboard_inheritance import fixture
from test_inheritance_cli import invoke


class VisitCompletenessTests(unittest.TestCase):
    def test_scope_single_visits_and_symptom_specific_denominator(self):
        bundle = fixture()
        case = bundle["cases"][0]
        single = deepcopy(case)
        single.update(case_id="SECOND-CASE", visits=[deepcopy(case["visits"][0])])
        bundle.update(cases=[case, single], annotations=[], experiences=[])
        first, second, no_rx = case["visits"]
        first["pre"]["symptoms"] = []
        second["pre"]["symptoms"] = [{"code": "S", "severity": 1}, {"code": "T", "severity": None}]
        single["visits"][0]["pre"]["symptoms"] = [{"code": "S", "severity": 0}]
        no_rx["prescription"] = []
        rows = visit_completeness(bundle)
        self.assertEqual(rows["symptoms"], {"recorded": 2, "eligible": 3,
                                            "missing_visits": [(case["case_id"], first["visit_id"])]})
        self.assertEqual(rows["severity"], {"recorded": 1, "eligible": 2,
                                            "missing_visits": [(case["case_id"], second["visit_id"])]})
        self.assertEqual(rows["tongue_codes"]["eligible"], 3)

    def test_empty_denominators(self):
        bundle = fixture()
        for case in bundle["cases"]:
            for visit in case["visits"]:
                visit["prescription"].clear()
        self.assertTrue(all(row == {"recorded": 0, "eligible": 0, "missing_visits": []}
                            for row in visit_completeness(bundle).values()))
        self.assertIn("无适用访次", render_visit_completeness(bundle))
        report = completeness_report(bundle, "fixture")
        for row in report["fields"].values():
            self.assertEqual((row["status"], row["recorded"], row["eligible"], row["missing"], row["percent"]),
                             ("no_eligible_visits", 0, 0, 0, None))

    def test_private_cells_require_support_on_both_sides_without_subject_inflation(self):
        bundle = fixture()
        bundle["synthetic"] = False
        reference = bundle["cases"][0]
        bundle["cases"] = [deepcopy(reference) for _ in range(10)]
        for index, case in enumerate(bundle["cases"]):
            case["case_id"], case["subject_id"] = f"CASE-{index}", f"SUBJECT-{index}"
            case["visits"][0]["pre"]["syndrome_codes"] = []
        # Ten distinct patients have both present and absent visits.
        row = visit_completeness(bundle)["syndrome_codes"]
        self.assertEqual(row, {"recorded": 20, "eligible": 30, "missing_visits": []})
        bundle["cases"][-1]["visits"][0]["pre"]["syndrome_codes"] = ["PRESENT"]
        self.assertEqual(visit_completeness(bundle)["syndrome_codes"],
                         {"recorded": None, "eligible": None, "missing_visits": []})
        for case in bundle["cases"]:
            case["subject_id"] = "REPEATED"
        self.assertTrue(all(row["eligible"] is None for row in visit_completeness(bundle).values()))
        self.assertNotIn("CASE-", render_visit_completeness(bundle))
        self.assertNotIn("data-coverage-rule", render_visit_completeness(bundle))

    def test_snapshot_entry_and_demo_drilldown(self):
        bundle = fixture()
        page = render_inheritance(bundle, build_view(bundle))
        start = page.index('<section id="stage-1"')
        end = page.index('<section id="stage-2"')
        self.assertIn(render_visit_completeness(bundle), page[start:end])
        self.assertIn('data-coverage-rule="severity"', page[start:end])

    def test_verified_frozen_export_matches_the_synthetic_page_and_is_new_only(self):
        bundle = fixture()
        first, second = bundle["cases"][0]["visits"][:2]
        first["pre"]["symptoms"] = []
        for symptom in second["pre"]["symptoms"]:
            symptom["severity"] = 0
        view = build_view(bundle)
        page = render_inheritance(bundle, view)
        payload = json.loads(re.search(r'<script id="inheritance-data" type="application/json">(.*?)</script>', page, re.S)[1])
        self.assertIn('id="export-completeness"', page)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, frozen, output = root / "source.json", root / "frozen", root / "coverage.json"
            source.write_text(json.dumps(bundle), encoding="utf-8")
            manifest = freeze_bundle(source, frozen)
            command = ("inheritance-completeness", "--input-dir", frozen, "--output")
            self.assertEqual(invoke(*command, output)[0], 0)
            original = output.read_bytes()
            report = json.loads(original)
            self.assertEqual(invoke(*command, output)[0], 2)
            self.assertEqual(output.read_bytes(), original)
            for path in [frozen / "coverage.json", frozen / "nested" / "coverage.json"]:
                self.assertEqual(invoke(*command, path)[0], 2)
                self.assertFalse(path.exists())
            self.assertEqual(invoke("inheritance-verify", "--input-dir", frozen)[0], 0)
            (frozen / "bundle.json").write_text("{}", encoding="utf-8")
            tampered = root / "tampered.json"
            self.assertEqual(invoke(*command, tampered)[0], 2)
            self.assertFalse(tampered.exists())
        self.assertEqual(payload["completeness"], report)
        measured = {"symptoms": (12,13,1,92.3), "severity": (1,12,11,8.3),
                    "tongue_codes": (13,13,0,100), "pulse_codes": (13,13,0,100),
                    "syndrome_codes": (13,13,0,100), "principle_codes": (13,13,0,100)}
        expected = {key: {"denominator": "symptomatic_prescription_visits" if key == "severity" else "prescription_visits",
                          "status": "reported", "recorded": value[0], "eligible": value[1],
                          "missing": value[2], "percent": value[3]} for key, value in measured.items()}
        self.assertEqual(report, {"schema": "mingyirx-visit-completeness-v1", "content_sha256": manifest["content_sha256"],
                                  "revision": bundle["revision"], "synthetic": True, "fields": expected})

    def test_private_frozen_export_is_local_and_has_no_browser_download(self):
        bundle = fixture()
        sample = bundle["cases"][0]
        bundle.update(synthetic=False, local_authorization=True, deidentified=True, annotations=[], experiences=[],
                      cases=[dict(deepcopy(sample), case_id=f"CASE-{i}", subject_id=f"SUBJECT-{i}") for i in range(10)])
        # An exposed severity denominator would reveal the one missing symptom visit as 30 - 29.
        bundle["cases"][0]["visits"][0]["pre"]["symptoms"] = []
        page = render_inheritance(bundle, build_view(bundle))
        payload = json.loads(re.search(r'<script id="inheritance-data" type="application/json">(.*?)</script>', page, re.S)[1])
        self.assertNotIn("completeness", payload)
        self.assertNotIn('id="export-completeness"', page)
        coverage_table = page.split('id="visit-completeness"', 1)[1].split("</table>", 1)[0]
        self.assertEqual(coverage_table.count('<td colspan="3">'), 2)
        self.assertNotIn(" / 29", coverage_table)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            subprocess.run(["git", "init", "--quiet", str(root)], check=True)
            (root / ".gitignore").write_text("work/\n", encoding="utf-8")
            work = root / "work"
            work.mkdir()
            source, frozen, output = work / "source.json", work / "frozen", work / "coverage.json"
            source.write_text(json.dumps(bundle), encoding="utf-8")
            with patch("mingyirx.inheritance.CHECKOUT_ROOT", root):
                freeze_bundle(source, frozen)
                command = ("inheritance-completeness", "--input-dir", frozen, "--output")
                self.assertEqual(invoke(*command, output)[0], 0)
                outside = root / "public.json"
                self.assertEqual(invoke(*command, outside)[0], 2)
                self.assertFalse(outside.exists())
            report = json.loads(output.read_text(encoding="utf-8"))
        self.assertIs(report["synthetic"], False)
        for key in ["symptoms", "severity"]:
            self.assertEqual(report["fields"][key],
                             {"denominator": "symptomatic_prescription_visits" if key == "severity" else "prescription_visits",
                              "status": "suppressed", "recorded": None, "eligible": None, "missing": None, "percent": None})
        for key in ["tongue_codes", "pulse_codes", "syndrome_codes", "principle_codes"]:
            self.assertEqual(report["fields"][key], {"denominator": "prescription_visits", "status": "reported",
                                                      "recorded": 30, "eligible": 30, "missing": 0, "percent": 100})
