"""Two reproducible patient inclusion rules on one validated case snapshot."""
from collections import Counter, defaultdict

from .setting_comparison import complementary_family, supported_count


RULES = {
    "A": "two_or_more_prescribed_visits_v1",
    "B": "any_prescribed_visit_with_recorded_syndrome_v1",
}


def cohort_overlap(bundle, content_sha256):
    """Count distinct people, prescribed visits, and people ever exposed to each item."""
    patients = defaultdict(dict)
    syndrome = set()
    for case in bundle["cases"]:
        subject = case["subject_id"]
        for visit in case["visits"]:
            medicines = {row["medicine_code"] for row in visit["prescription"]}
            if not medicines:
                continue
            # Visit identifiers are scoped to the case in the frozen format.
            patients[subject][(case["case_id"], visit["visit_id"])] = medicines
            if visit["pre"]["syndrome_codes"]:
                syndrome.add(subject)

    regions = ("only_a", "both", "only_b", "neither")
    patient_counts = Counter()
    visit_counts = Counter()
    exposure_counts = {region: Counter() for region in regions}
    for subject, visits in patients.items():
        if len(visits) >= 2:
            region = "both" if subject in syndrome else "only_a"
        else:
            region = "only_b" if subject in syndrome else "neither"
        patient_counts[region] += 1
        visit_counts[region] += len(visits)
        exposure_counts[region].update(set().union(*visits.values()))

    sets = {"A": ("only_a", "both"), "B": ("both", "only_b"),
            **{region: (region,) for region in regions[:3]}}
    minimum = 1 if bundle["synthetic"] else 10
    # An overlapping total may reveal a hidden difference. Gate the entire
    # family before emitting any counts or per-drug rates, including exports.
    sizes_visible = complementary_family([patient_counts[r] for r in regions], minimum)
    cohorts = {}
    for key, parts in sets.items():
        cohorts[key] = {"patients": sum(patient_counts[r] for r in parts) if sizes_visible else None,
                        "visits": sum(visit_counts[r] for r in parts) if sizes_visible else None}

    medicines = []
    for item in sorted(bundle["vocabulary"]["medicines"], key=lambda row: row["code"]):
        code = item["code"]
        counts = {r: exposure_counts[r][code] for r in regions}
        unexposed = [patient_counts[r] - counts[r] for r in regions]
        visible = (sizes_visible and complementary_family(counts.values(), minimum)
                   and complementary_family(unexposed, minimum)
                   and all(supported_count(counts[r], patient_counts[r], minimum) for r in regions))
        frequencies = {}
        for key, parts in sets.items():
            exposed = sum(counts[r] for r in parts) if visible else None
            denominator = cohorts[key]["patients"]
            frequencies[key] = {"exposed_patients": exposed, "patients": denominator,
                                "fraction": exposed / denominator if visible and denominator else None}
        medicines.append({"code": code, "label": item["label"], "visible": visible, "frequencies": frequencies})

    return {"schema": "prescription-cohort-overlap-v1", "rules": RULES.copy(), "dataset_id": bundle["dataset_id"],
            "revision": bundle["revision"], "content_sha256": content_sha256, "synthetic": bundle["synthetic"],
            "min_patient_count": minimum, "sizes_visible": sizes_visible, "cohorts": cohorts,
            "medicines": medicines}
