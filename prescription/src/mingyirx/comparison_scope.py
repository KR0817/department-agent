"""Explain the existing validated adjacent-visit comparisons."""
from collections import Counter


REASON_LABELS = {
    "unresolved_order": "同日访次顺序未定",
    "missing_dose": "剂量缺失", "unknown_unit": "单位未知", "incompatible_unit": "单位不同",
    "unknown_basis": "剂量基准未知", "incompatible_basis": "剂量基准不同",
    "unknown_formulation": "剂型未知", "incompatible_formulation": "剂型不同",
    "unknown_preparation": "制备方式未知", "incompatible_preparation": "制备方式不同",
}


def _exclusions(before, after, primary):
    """Retain the engine's primary exclusion and show concurrent data issues."""
    if primary == "comparable":
        return []
    reasons = [primary]
    for key, unknown in (("unit", "unknown"), ("basis", "unknown"),
                         ("formulation", "other"), ("preparation", "unknown")):
        a, b = before[key], after[key]
        if unknown in (a, b):
            reason = "unknown_" + key
        elif a != b:
            reason = "incompatible_" + key
        else:
            continue
        if reason not in reasons:
            reasons.append(reason)
    return reasons


def _counts(rows):
    excluded = sum(bool(row["exclusions"]) for row in rows)
    reasons = Counter(reason for row in rows for reason in row["exclusions"])
    return {"total": len(rows), "included": len(rows) - excluded, "excluded": excluded,
            "reason_counts": dict(sorted(reasons.items()))}


def calculation_scope(bundle, pairs, content_sha256):
    """Use the same pair and dose decisions that were displayed for this bundle."""
    medicines = {(case["case_id"], visit["visit_id"]): {
        drug["medicine_code"]: drug for drug in visit["prescription"]
    } for case in bundle["cases"] for visit in case["visits"]}
    labels = {row["code"]: row["label"] for row in bundle["vocabulary"]["medicines"]}
    pair_rows = []
    dose_rows = []
    for pair in pairs:
        key = {name: pair[name] for name in ("case_id", "from_visit_id", "to_visit_id")}
        pair_rows.append({**key, "exclusions": [] if pair["status"] == "eligible" else [pair["status"]]})
        before = medicines[key["case_id"], key["from_visit_id"]]
        after = medicines[key["case_id"], key["to_visit_id"]]
        for change in pair["dose_changes"]:
            code = change["medicine_code"]
            dose_rows.append({**key, "medicine_code": code, "medicine_label": labels[code],
                              "direction": change["direction"],
                              "exclusions": _exclusions(before[code], after[code], change["reason"])})
    return {"schema_version": 1, "dataset_id": bundle["dataset_id"], "revision": bundle["revision"],
            "synthetic": bundle["synthetic"], "content_sha256": content_sha256,
            "visit_pairs": _counts(pair_rows), "retained_doses": _counts(dose_rows),
            "pair_rows": pair_rows, "dose_rows": dose_rows, "reason_labels": REASON_LABELS.copy()}
