"""Documentation coverage in the validated, frozen prescription visits."""
from html import escape

from .setting_comparison import supported_count


FIELDS = {
    "symptoms": "症状",
    "severity": "症状程度",
    "tongue_codes": "舌象",
    "pulse_codes": "脉象",
    "syndrome_codes": "证候",
    "principle_codes": "治法",
}


def visit_completeness(bundle):
    visits = [(case, visit) for case in bundle["cases"] for visit in case["visits"]
              if visit["prescription"]]
    rows = {}
    for key in FIELDS:
        seen, missing = set(), set()
        recorded_count = missing_count = 0
        missing_visits = []
        for case, visit in visits:
            pre = visit["pre"]
            if key == "severity":
                if not pre["symptoms"]:
                    continue
                recorded = all(symptom["severity"] is not None for symptom in pre["symptoms"])
            else:
                recorded = bool(pre[key])
            if recorded:
                seen.add(case["subject_id"])
                recorded_count += 1
            else:
                missing.add(case["subject_id"])
                missing_count += 1
                if bundle["synthetic"]:
                    missing_visits.append((case["case_id"], visit["visit_id"]))
        # One patient may contribute visits on both sides. Count each side's
        # supporters directly instead of subtracting from the distinct total.
        visible = bundle["synthetic"] or (supported_count(len(seen)) and supported_count(len(missing)))
        rows[key] = {
            "recorded": recorded_count if visible else None,
            "eligible": recorded_count + missing_count if visible else None,
            "missing_visits": missing_visits,
        }
    if not bundle["synthetic"] and rows["symptoms"]["recorded"] is None:
        # Severity's denominator is the suppressed symptom numerator.
        rows["severity"].update(recorded=None, eligible=None)
    return rows


def completeness_report(bundle, content_sha256, rows=None):
    """Project the displayed counts into a snapshot-bound aggregate export."""
    fields = {}
    if rows is None:
        rows = visit_completeness(bundle)
    for key, row in rows.items():
        recorded, eligible = row["recorded"], row["eligible"]
        fields[key] = {
            "denominator": "symptomatic_prescription_visits" if key == "severity" else "prescription_visits",
            "status": "suppressed" if eligible is None else "no_eligible_visits" if eligible == 0 else "reported",
            "recorded": recorded,
            "eligible": eligible,
            "missing": None if eligible is None else eligible - recorded,
            "percent": round(100 * recorded / eligible, 1) if eligible else None,
        }
    return {"schema": "mingyirx-visit-completeness-v1", "revision": bundle["revision"],
            "content_sha256": content_sha256, "synthetic": bundle["synthetic"], "fields": fields}


def render_visit_completeness(bundle, rows=None):
    table, selectors = [], []
    if rows is None:
        rows = visit_completeness(bundle)
    for key, result in rows.items():
        recorded, eligible = result["recorded"], result["eligible"]
        if eligible is None:
            cells = '<td colspan="3">小样本，已隐藏</td>'
        else:
            ratio = f"{100 * recorded / eligible:.1f}%" if eligible else "无适用访次"
            cells = f"<td>{recorded} / {eligible}</td><td>{eligible - recorded}</td><td>{ratio}</td>"
        label = FIELDS[key]
        table.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
        if result["missing_visits"]:
            options = "".join(f'<option value="{escape(case)}|{escape(visit)}">{escape(case)} · {escape(visit)}</option>'
                              for case, visit in result["missing_visits"])
            selectors.append(
                f'<div class="actions"><label>{label}待核对访次<select id="missing-{key}">{options}</select></label>'
                f'<button type="button" data-coverage-rule="{key}">查看该访次</button></div>'
            )
    private_note = ("" if bundle["synthetic"] else
                    "<p>已记录或待核对的访次若仅来自 1 至 9 位患者，隐藏该项统计。"
                    "症状统计隐藏时，同步隐藏使用该访次数作为分母的症状程度统计。临床快照仅显示汇总。</p>")
    return (
        '<details class="section" id="visit-completeness"><summary>处方访次记录完整性</summary>'
        '<p>以当前快照中有处方的访次为分母。每个访次只计一次，字段至少有一条编码即计为已记录。'
        '症状程度仅统计有症状编码的处方访次，每条症状都记录了程度才计为完整。</p>'
        '<div class="table-wrap" tabindex="0" aria-label="处方访次字段记录率"><table><thead>'
        '<tr><th>字段</th><th>已记录 / 适用访次</th><th>待核对</th><th>记录率</th></tr>'
        '</thead><tbody>' + "".join(table) + "</tbody></table></div>" + private_note
        + ('<button type="button" id="export-completeness">导出记录完整性 JSON</button>' if bundle["synthetic"]
           else '<p>可在本机对已冻结的快照运行 <code>inheritance-completeness</code> 导出汇总。</p>')
        + "".join(selectors) + "</details>"
    )
