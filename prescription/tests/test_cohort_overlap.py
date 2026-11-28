"""Reconcile patient-based denominators, frozen exports and complementary suppression."""
from copy import deepcopy
import json
from pathlib import Path
import re
import tempfile
import unittest

from mingyirx.cohort_overlap import cohort_overlap
from mingyirx.dashboard_inheritance import render_inheritance
from mingyirx.inheritance import build_view, freeze_bundle
from test_dashboard_inheritance import fixture
from test_inheritance_cli import invoke


class CohortOverlapTests(unittest.TestCase):
    def bundle(self):
        bundle = fixture()
        a, both, b = deepcopy(bundle["cases"][:3])
        a["subject_id"], both["subject_id"], b["subject_id"] = "P-1", "P-2", "P-3"
        a["visits"] = a["visits"][:2]
        for visit in a["visits"]:
            visit["pre"]["syndrome_codes"] = []
        b["visits"] = b["visits"][:1]
        bundle.update(cases=[a, both, b], annotations=[], experiences=[])
        return bundle

    def test_frozen_page_and_cli_agree_on_exclusive_counts(self):
        bundle = self.bundle()
        view = build_view(bundle)
        expected = cohort_overlap(bundle, view["validation"]["content_sha256"])
        self.assertEqual(expected["cohorts"], {
            "A": {"patients": 2, "visits": 4}, "B": {"patients": 2, "visits": 3},
            "only_a": {"patients": 1, "visits": 2}, "both": {"patients": 1, "visits": 2},
            "only_b": {"patients": 1, "visits": 1}})
        code = bundle["cases"][0]["visits"][0]["prescription"][0]["medicine_code"]
        medicine = next(row for row in expected["medicines"] if row["code"] == code)
        self.assertEqual(medicine["frequencies"]["A"], {"exposed_patients": 2, "patients": 2, "fraction": 1})
        page = render_inheritance(bundle, view)
        self.assertEqual(json.loads(re.search(r"const comparison=(.*?);\n", page)[1]), expected)
        with tempfile.TemporaryDirectory() as location:
            source, frozen, dest = [Path(location) / name for name in ("input.json", "frozen", "result.json")]
            source.write_text(json.dumps(bundle), encoding="utf-8")
            freeze_bundle(source, frozen)
            self.assertEqual(invoke("inheritance-cohorts", "--input-dir", frozen, "--output", dest)[0], 0)
            self.assertEqual(json.loads(dest.read_text(encoding="utf-8")), expected)

    def test_duplicate_rows_and_multiple_cases_do_not_inflate_patient_counts(self):
        bundle = self.bundle()
        before = cohort_overlap(bundle, "fixture")
        rx = bundle["cases"][0]["visits"][0]["prescription"]
        rx.append(deepcopy(rx[0]))
        self.assertEqual(cohort_overlap(bundle, "fixture"), before)
        extra = deepcopy(bundle["cases"][0])
        extra["case_id"] = "C-EXTRA"
        bundle["cases"].append(extra)
        after = cohort_overlap(bundle, "fixture")
        self.assertEqual(after["cohorts"]["A"], {"patients": 2, "visits": 6})
        self.assertEqual(after["medicines"], before["medicines"])

    def test_empty_denominator(self):
        bundle = self.bundle()
        bundle["cases"] = bundle["cases"][:1]
        report = cohort_overlap(bundle, "fixture")
        self.assertEqual(report["cohorts"]["B"], {"patients": 0, "visits": 0})
        self.assertEqual(report["medicines"][0]["frequencies"]["B"],
                         {"exposed_patients": 0, "patients": 0, "fraction": None})

    def test_sparse_real_groups_and_sparse_exposure_hide_overlapping_totals(self):
        bundle = self.bundle()
        bundle["synthetic"] = False
        result = cohort_overlap(bundle, "fixture")
        self.assertFalse(result["sizes_visible"])
        self.assertTrue(all(values == {"patients": None, "visits": None} for values in result["cohorts"].values()))
        small_difference = deepcopy(bundle)
        shared = bundle["cases"][1]
        for n in range(18):
            person = deepcopy(shared)
            person.update(subject_id="P-BOTH-%d" % n, case_id="C-BOTH-%d" % n)
            small_difference["cases"].append(person)
        hidden = cohort_overlap(small_difference, "fixture")
        # A and B each have 20 patients, yet each differs from the other by one.
        self.assertTrue(all(row["patients"] is None and row["visits"] is None for row in hidden["cohorts"].values()))
        # Ten disjoint people in each atom make group sizes disclosable. A
        # single person's uncommon herb must not appear in totals or differences.
        cases = []
        for case in bundle["cases"]:
            for n in range(10):
                copy = deepcopy(case)
                copy["subject_id"] += "-%d" % n
                copy["case_id"] += "-%d" % n
                cases.append(copy)
        bundle["cases"] = cases
        bundle["vocabulary"]["medicines"].append({"code": "RARE", "label": "Synthetic rare"})
        cases[0]["visits"][0]["prescription"].append({"medicine_code": "RARE"})
        result = cohort_overlap(bundle, "fixture")
        self.assertTrue(result["sizes_visible"])
        rare = next(row for row in result["medicines"] if row["code"] == "RARE")
        self.assertFalse(rare["visible"])
        self.assertTrue(all(row["exposed_patients"] is None and row["fraction"] is None for row in rare["frequencies"].values()))
