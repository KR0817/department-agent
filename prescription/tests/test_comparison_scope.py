"""Hand-reconciled synthetic cases for pair and retained-dose denominators."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from mingyirx.comparison_scope import calculation_scope
from mingyirx.inheritance import build_view, freeze_bundle, validate_bundle
from test_inheritance_cli import invoke


FIXTURE = Path(__file__).resolve().parents[1] / "data/synthetic/inheritance_cases.json"


class ComparisonScopeTests(unittest.TestCase):
    def bundle(self):
        bundle = json.loads(FIXTURE.read_text(encoding="utf-8"))
        ordered, ambiguous = bundle["cases"][0], bundle["cases"][2]
        bundle.update(cases=[ordered, ambiguous], annotations=[], experiences=[])
        ordered["visits"] = ordered["visits"][:2]
        before, after = ordered["visits"]
        before["prescription"] = before["prescription"][:2]
        after["prescription"] = copy.deepcopy(before["prescription"])
        after["prescription"][0].update(dose=None, unit="mg", basis="unknown")
        return bundle

    def test_overlapping_exclusions_and_frozen_export(self):
        bundle = self.bundle()
        view = build_view(bundle)
        scope = calculation_scope(bundle, view["pairs"], view["validation"]["content_sha256"])
        self.assertEqual(scope["visit_pairs"], {
            "total": 3, "included": 1, "excluded": 2, "reason_counts": {"unresolved_order": 2}})
        self.assertEqual(scope["retained_doses"], {"total": 2, "included": 1, "excluded": 1,
            "reason_counts": {"missing_dose": 1, "incompatible_unit": 1, "unknown_basis": 1}})
        self.assertEqual([row["medicine_code"] for row in scope["dose_rows"] if row["exclusions"]], ["HUANGQI"])
        self.assertEqual([row["medicine_code"] for row in scope["dose_rows"] if not row["exclusions"]], ["BAISHAO"])
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            source, frozen, dest = base/"bundle.json", base/"frozen", base/"receipt.json"
            source.write_text(json.dumps(bundle), encoding="utf-8")
            freeze_bundle(source, frozen)
            code, _ = invoke("inheritance-scope", "--input-dir", frozen, "--output", dest)
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(dest.read_text(encoding="utf-8")), scope)
            self.assertNotEqual(invoke("inheritance-scope", "--input-dir", frozen, "--output", dest)[0], 0)

    def test_duplicate_medicine_requires_review_before_counting(self):
        bundle = self.bundle()
        drugs = bundle["cases"][0]["visits"][0]["prescription"]
        drugs.append(copy.deepcopy(drugs[0]))
        self.assertEqual(validate_bundle(bundle)["gate"], "BLOCK")
