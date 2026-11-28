"""Self-contained local teaching workspace; no external assets or persistence."""
from __future__ import annotations

import json

from .inheritance import InheritanceError, build_view, validate_bundle
from .comparison_scope import calculation_scope
from .cohort_overlap import cohort_overlap
from .dashboard_scope import SCOPE_JS
from .visit_completeness import completeness_report, render_visit_completeness, visit_completeness


def render_inheritance(bundle: dict, view: dict) -> str:
    """Render validated content and reject stale or altered derived views."""
    validation = validate_bundle(bundle)
    if validation["gate"] == "BLOCK":
        raise InheritanceError("INHERITANCE_RENDER_INVALID")
    expected = build_view(bundle)
    if view != expected:
        raise InheritanceError("INHERITANCE_RENDER_STALE_VIEW")
    rows = visit_completeness(bundle)
    data = {"bundle": bundle, "view": expected}
    if bundle["synthetic"]:
        data["completeness"] = completeness_report(bundle, validation["content_sha256"], rows)
    payload = json.dumps(data, ensure_ascii=True,
                         allow_nan=False, sort_keys=True, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    scope = calculation_scope(bundle, expected["pairs"], validation["content_sha256"])
    scope_data = json.dumps(scope, ensure_ascii=True, allow_nan=False, sort_keys=True).replace("<", "\\u003c")
    comparison = cohort_overlap(bundle, validation["content_sha256"])
    comparison_data = json.dumps(comparison, ensure_ascii=True, allow_nan=False, sort_keys=True).replace("<", "\\u003c")
    template = HTML.replace("__CSS__", CSS).replace("__JS__", JS.replace("/* scope renderer */", SCOPE_JS))
    before, after = template.split("__PAYLOAD__", 1)
    head, tail = after.split("__COHORT_DATA__", 1)
    before = before.replace("__VISIT_COMPLETENESS__", render_visit_completeness(bundle, rows), 1)
    return before + payload + head.replace("__SCOPE_DATA__", scope_data, 1) + comparison_data + tail


CSS = r"""
@media(min-width:801px){.rail{overflow-y:auto}}
@media(max-width:480px){
 [aria-labelledby="cohort-heading"] table{table-layout:fixed}
 [aria-labelledby="cohort-heading"] th,[aria-labelledby="cohort-heading"] td{white-space:normal;padding:6px 4px}
 #visit-completeness table{table-layout:fixed}
 #visit-completeness th,#visit-completeness td{white-space:normal;padding:6px 4px}
}
:root{--pine:#173d35;--pine-2:#28594b;--jade:#e7eee7;--paper:#fbfaf5;--ground:#f0f1e9;--ink:#203b32;--muted:#53655d;--line:#ccd5c9;--gold:#b18a3b;--warn:#805719;--red:#8c3f36;--white:#fff}
*{box-sizing:border-box}body{margin:0;background:var(--ground);color:var(--ink);font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif}button,input,select,textarea{font:inherit}button,a,input,select,textarea{outline-offset:3px}button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:3px solid var(--gold)}button{cursor:pointer;border:1px solid var(--line);border-radius:5px;padding:8px 13px;background:var(--paper);color:var(--pine);min-height:42px}button:hover{background:var(--jade)}button.primary{background:var(--pine);color:white;border-color:var(--pine)}button:disabled{opacity:.5;cursor:not-allowed}input,select,textarea{width:100%;min-width:0;border:1px solid #9fae9f;background:white;color:var(--ink);border-radius:4px;padding:8px;min-height:42px}textarea{resize:vertical;min-height:85px}select[multiple]{min-height:110px}label{display:block;font-size:14px;font-weight:600}label>input,label>select,label>textarea{margin-top:4px;font-weight:400}input[type=checkbox]{width:18px;min-height:18px;vertical-align:middle;margin:0 7px 0 0;accent-color:var(--pine)}h1{font-size:28px;line-height:1.3;margin:0}h2{font-size:22px;margin:0}h3{font-size:17px;margin:0 0 10px}p{margin:8px 0}small,.muted{color:var(--muted)}small{font-size:13px}.shell{display:grid;grid-template-columns:228px minmax(0,1fr);min-height:100vh}.rail{background:var(--pine);color:white;padding:30px 20px;position:sticky;top:0;height:100vh}.brand{font-size:23px;font-weight:700;letter-spacing:1px}.brand span{font-size:12px;display:block;letter-spacing:2px;color:#c8d9cc;margin-top:4px}.rail-note{font-size:13px;color:#cbd8cd;margin:26px 0}.steps{display:grid;gap:8px;margin-top:30px}.step{display:flex;align-items:center;text-align:left;gap:10px;background:transparent;border-color:transparent;color:#e4ece4;padding:11px 9px}.step:hover{background:#285145}.step[aria-current=step]{background:#edf0e6;color:var(--pine);border-left:4px solid var(--gold);padding-left:6px;font-weight:700}.step b{font:13px Consolas,monospace;opacity:.8}.rail footer{border-top:1px solid #547063;margin-top:32px;padding-top:15px;font-size:12px;color:#cbd8cd}.main{min-width:0;padding:28px 32px 40px;max-width:1600px}.eyebrow{font-size:12px;letter-spacing:1px;color:var(--muted);margin-bottom:5px}.heading{display:flex;justify-content:space-between;align-items:center;gap:15px}.heading-actions{display:flex;gap:8px;flex-wrap:wrap}.notice{background:var(--jade);border-left:4px solid var(--gold);padding:10px 14px;margin:18px 0 10px;font-size:14px}.meta{display:flex;gap:16px;flex-wrap:wrap;color:var(--muted);font-size:13px;margin-bottom:18px}.selection{display:grid;grid-template-columns:1fr 1fr;gap:14px;padding:14px 16px;background:var(--paper);border:1px solid var(--line);margin:16px 0}.stage{min-width:0}.stage-head{display:flex;justify-content:space-between;align-items:baseline;gap:15px;margin:22px 0 13px}.section{background:var(--paper);border:1px solid var(--line);border-radius:6px;padding:18px;margin-bottom:16px;min-width:0}.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.wide{grid-column:1/-1}.actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:14px}.table-wrap{overflow:auto;max-width:100%;border:1px solid var(--line);border-radius:5px}table{width:100%;border-collapse:collapse;background:var(--paper);font-size:14px}th,td{text-align:left;vertical-align:top;padding:10px 12px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}th{background:var(--jade);font-size:13px;font-weight:650;white-space:nowrap}tr:last-child td{border-bottom:0}.compact td{padding:8px 10px}.badge{display:inline-block;border:1px solid #bac8b9;background:#eef3e9;border-radius:3px;padding:1px 6px;white-space:nowrap;font-size:12px}.badge.pending{background:#fbf0d8;color:var(--warn);border-color:#dbc694}.badge.rejected{background:#f8e9e4;color:var(--red);border-color:#d5afa7}.hash{font:12px/1.7 Consolas,monospace;word-break:break-all;max-width:320px}.warning{color:var(--warn);background:#fbf0d8;border-left:3px solid var(--gold);padding:9px 12px}.empty{padding:18px;color:var(--muted);text-align:center}.timeline{display:flex;gap:8px;overflow:auto;padding:5px 0 12px;margin:8px 0}.timeline button{white-space:nowrap}.timeline button[aria-pressed=true]{background:var(--pine);color:#fff;border-color:var(--pine)}.check-list{display:grid;gap:7px;max-height:190px;overflow:auto;border:1px solid var(--line);padding:10px;background:white}.check-list label{font-weight:400;overflow-wrap:anywhere}.feature-list{display:flex;flex-wrap:wrap;gap:10px 18px;margin-top:8px}.feature-list label{font-weight:400}.status{min-height:26px;padding:5px 0;font-size:14px;overflow-wrap:anywhere}.status[data-error=true]{color:var(--red)}.status[data-error=false]{color:var(--pine)}.comparison{min-width:580px}.comparison td:first-child{width:130px;font-weight:600}.subtle{border-left:3px solid var(--line);padding-left:13px}.source-summary{margin:10px 0 15px;font-size:14px}.pair-count{font-variant-numeric:tabular-nums;color:var(--pine);font-weight:600}details>summary{cursor:pointer;font-weight:600}.result-detail{font-size:13px;line-height:1.7}#training-reveal{border-top:3px solid var(--gold);padding-top:15px;margin-top:18px}#training-reveal[hidden],[hidden]{display:none!important}.skip{position:absolute;left:-9999px}.skip:focus{left:15px;top:10px;background:white;color:var(--pine);z-index:10;padding:8px}code{overflow-wrap:anywhere}.origin{font-size:12px;color:var(--muted);overflow-wrap:anywhere;word-break:break-word}.footer-note{font-size:12px;color:var(--muted);margin-top:24px}.toolbar{display:flex;gap:14px;align-items:end;flex-wrap:wrap}.toolbar>label{min-width:150px;flex:1}
@media(max-width:1050px){.shell{grid-template-columns:190px minmax(0,1fr)}.rail{padding:24px 14px}.main{padding:24px 20px}.two{grid-template-columns:1fr}.heading{align-items:flex-start}.heading-actions{justify-content:flex-end}}
@media(max-width:800px){.shell{display:block}.rail{height:auto;position:static;padding:15px 20px}.brand{font-size:19px}.brand span,.rail-note,.rail footer{display:none}.steps{display:flex;overflow:auto;margin-top:12px;gap:5px}.step{flex-shrink:0;padding:8px 10px;gap:6px;font-size:13px}.step[aria-current=step]{padding-left:7px}.main{padding:22px 18px}.heading{gap:12px}.heading-actions{max-width:210px}.meta{gap:7px 15px}.section{padding:15px}.stage-head{align-items:flex-start}}
@media(max-width:480px){.main{padding:18px 12px}.rail{padding:14px 12px}.heading{display:block}.heading-actions{margin-top:12px;max-width:none;justify-content:flex-start}h1{font-size:26px}h2{font-size:20px}.selection,.form-grid{grid-template-columns:1fr}.section{padding:13px}.stage-head{display:block}.stage-head>small{display:block;margin-top:5px}.notice{font-size:13px}.selection{gap:10px}.two{gap:0}.toolbar{display:grid}.table-wrap{border-radius:3px}.check-list{max-height:170px}}
"""

HTML = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"><title>MingYiRx · 医案传承工作台</title><style>__CSS__</style></head><body>
<a class="skip" href="#main">跳至工作区</a><div class="shell"><aside class="rail"><div class="brand">MingYiRx<span>医案传承 · LOCAL WORKSPACE</span></div><p class="rail-note">从来源到经验<br>沿相邻访次理解临床记录</p><nav class="steps" aria-label="传承工作步骤"><button type="button" class="step" id="step-1" aria-controls="stage-1" aria-current="step"><b>01</b> 来源核验</button><button type="button" class="step" id="step-2" aria-controls="stage-2"><b>02</b> 相邻医案</button><button type="button" class="step" id="step-3" aria-controls="stage-3"><b>03</b> 批注与经验</button><button type="button" class="step" id="step-4" aria-controls="stage-4"><b>04</b> 相似检索</button><button type="button" class="step" id="step-5" aria-controls="stage-5"><b>05</b> 病例推演</button></nav><footer>本地研究与教学支持<br>人工审阅决定临床解释<br>不生成处方建议</footer></aside>
<main id="main" class="main"><header class="heading"><div><div class="eyebrow">CLINICAL EXPERIENCE / 传承工作台</div><h1>医案有据，经验可溯</h1></div><div class="heading-actions"><button id="export-draft" type="button" class="primary">导出修订草稿</button></div></header><div id="synthetic-notice" class="notice"></div><div class="meta"><span id="dataset-meta"></span><span id="draft-meta"></span><span>仅在本页内存中编辑</span></div><div id="global-status" class="status" role="status" aria-live="polite"></div>
<div id="case-selection" class="selection" hidden><label>当前医案<select id="case-select"></select></label><label>当前访次<select id="visit-select"></select></label></div>
<button id="return-to-completeness" type="button" aria-controls="visit-completeness" hidden>返回待核对访次列表</button>
<section id="stage-1" class="stage" aria-labelledby="title-1"><div class="stage-head"><h2 id="title-1">01 · 来源与医师归属</h2><small>审阅状态属于编码审阅者的本地声明</small></div><div class="section"><div class="toolbar"><label>筛选审阅状态<select id="source-filter"><option value="all">全部状态</option><option value="confirmed">已确认声明</option><option value="pending">待审阅</option><option value="rejected">已驳回</option></select></label><div class="muted">哈希是来源引用；本页未读取或独立核验原文件。</div></div><h3 style="margin-top:18px">来源登记</h3><div class="table-wrap"><table><thead><tr><th>来源 / 类型</th><th>声明的 SHA-256</th><th>状态 / 审阅者</th></tr></thead><tbody id="source-rows"></tbody></table></div><h3 style="margin-top:18px">医师归属</h3><div class="table-wrap"><table><thead><tr><th>编码医师</th><th>关联来源</th><th>状态 / 审阅者</th></tr></thead><tbody id="physician-rows"></tbody></table></div></div>
__VISIT_COMPLETENESS__
<form id="review-form" class="section"><h3>编辑归属审阅草稿</h3><div class="form-grid"><label>记录类型<select id="review-kind"><option value="source">来源</option><option value="physician">医师</option></select></label><label>记录<select id="review-record"></select></label><label>审阅状态<select id="review-status"><option value="pending">待审阅</option><option value="confirmed">已确认声明</option><option value="rejected">已驳回</option></select></label><label>编码审阅者<select id="review-reviewer"></select></label></div><div class="actions"><button id="save-review" type="submit" class="primary">保存本地审阅声明</button><small>确认医师归属前，全部关联来源须已确认。</small></div><div id="review-message" class="status" role="status"></div></form></section>
<section id="stage-2" class="stage" aria-labelledby="title-2" hidden><div class="stage-head"><h2 id="title-2">02 · 相邻访次对照</h2><small>连续存储访次逐对比较；未知顺序不跨越连接</small></div><div id="case-source" class="source-summary"></div><div id="timeline" class="timeline" aria-label="医案访次"></div><div id="pair-warning"></div><div id="scope-panel"></div><button type="button" id="export-scope">导出计算范围 JSON</button><section class="section" aria-labelledby="cohort-heading"><h3 id="cohort-heading">两套规则的患者队列比较</h3><p>规则 A 纳入至少有两次处方访次的患者。规则 B 纳入至少一次处方访次记录了证候的患者。每位患者在各组内计一次，统计该患者在此快照中的全部处方访次。</p><label>比较药味<select id="cohort-medicine"></select></label><p>用药患者数按至少一次处方含该药味计算，占比以该行患者数为分母。</p><div class="table-wrap" tabindex="0" aria-label="队列比较结果"><table><thead><tr><th>纳入范围</th><th>患者数</th><th>处方访次数</th><th>用药患者数</th><th>用药患者占比</th></tr></thead><tbody id="cohort-counts"></tbody></table></div><p id="cohort-status" class="muted"></p><button type="button" id="export-cohort" title="合成数据可下载；临床汇总请从本地冻结包导出">导出队列比较 JSON</button></section><div class="section"><h3>上次与本次记录</h3><div id="visit-comparison" class="table-wrap"></div></div><div class="two"><div class="section"><h3>药味与剂量变化</h3><div id="medicine-changes"></div><div id="dose-comparison" class="table-wrap"></div></div><div class="section"><h3>症状变化</h3><div id="symptom-changes"></div><details style="margin-top:18px"><summary>后续观察结局 · 独立查看</summary><div id="later-outcomes"></div></details></div></div></section>
<section id="stage-3" class="stage" aria-labelledby="title-3" hidden><div class="stage-head"><h2 id="title-3">03 · 专家批注与经验条目</h2><small>候选编辑须导出，并经 CLI 再验证与冻结</small></div><div class="two"><form id="annotation-form" class="section"><h3>医案批注</h3><label>选择已有批注或创建<select id="annotation-select"></select></label><div class="form-grid" style="margin-top:12px"><label>医案<select id="annotation-case"></select></label><label>访次<select id="annotation-visit"></select></label><label>作者编码<select id="annotation-author"></select></label><label>解释来源<select id="annotation-origin"><option value="contemporaneous">当时记录</option><option value="retrospective">回顾解释</option><option value="algorithm">算法假设</option></select></label><label class="wide">批注内容<textarea id="annotation-statement" maxlength="2000" required></textarea></label><label>状态<select id="annotation-status"><option value="draft">候选草稿</option><option value="approved">人工批准声明</option><option value="rejected">已驳回</option></select></label><label>审阅者编码<select id="annotation-reviewer"></select></label></div><p id="annotation-source" class="origin"></p><div class="actions"><button id="save-annotation" type="submit" class="primary">保存批注草稿</button></div><div id="annotation-message" class="status" role="status"></div></form>
<form id="experience-form" class="section"><h3>条件性经验条目</h3><label>选择已有条目或创建<select id="experience-select"></select></label><div class="form-grid" style="margin-top:12px"><label class="wide">条目标题<input id="experience-title" maxlength="120" required></label><label>病种标签<select id="experience-conditions" multiple></select></label><label>证候标签<select id="experience-syndromes" multiple></select></label><label class="wide">治法标签<select id="experience-principles" multiple></select></label><label class="wide">经验陈述<textarea id="experience-statement" maxlength="2000" required></textarea></label><label class="wide">适用范围<textarea id="experience-scope" maxlength="1000" required></textarea></label><label class="wide">例外说明<textarea id="experience-exception-note" maxlength="1000" required></textarea></label><div class="wide"><label>支持相邻访次对</label><div id="experience-support" class="check-list"></div></div><div class="wide"><label>例外相邻访次对</label><div id="experience-exceptions" class="check-list"></div></div><div class="wide"><label>关联批注</label><div id="experience-annotations" class="check-list"></div></div><label>状态<select id="experience-status"><option value="draft">候选草稿</option><option value="approved">人工批准声明</option><option value="rejected">已驳回</option></select></label><label>审阅者编码<select id="experience-reviewer"></select></label></div><div class="actions"><button id="save-experience" type="submit" class="primary">保存经验草稿</button></div><div id="experience-message" class="status" role="status"></div></form></div><div class="section"><h3>当前经验记录</h3><div id="experience-summary"></div></div></section>
<section id="stage-4" class="stage" aria-labelledby="title-4" hidden><div class="stage-head"><h2 id="title-4">04 · 相似医案检索</h2><small>集合 Jaccard：匹配特征数 ÷ 两条记录特征并集数</small></div><div class="section"><h3>当前访次的可见检索特征</h3><div class="feature-list"><label><input id="feature-conditions" type="checkbox" checked>病种</label><label><input id="feature-symptoms" type="checkbox" checked>症状</label><label><input id="feature-tongues" type="checkbox" checked>舌象</label><label><input id="feature-pulses" type="checkbox" checked>脉象</label><label><input id="feature-contexts" type="checkbox" checked>背景</label><label><input id="feature-syndromes" type="checkbox">已记证候</label><label><input id="feature-principles" type="checkbox">已记治法</label></div><p class="muted">证候、治法是记录中的解释，可选纳入。处方、结局和后续访次不进入当前访次特征。</p><label><input id="search-same-physician" type="checkbox">仅看同一医师</label><div id="search-query" class="subtle" style="margin-top:14px"></div><p class="origin">固定排除同一受试者的全部医案；仅检索医师及来源均已确认声明的记录。重叠分数是描述性指标。</p></div><div id="search-results" class="section"></div></section>
<section id="stage-5" class="stage" aria-labelledby="title-5" hidden><div class="stage-head"><h2 id="title-5">05 · 病例推演</h2><small>本地教学展示隐藏，不是安全考试</small></div><div class="section"><h3>处方前观察</h3><div id="training-observations"></div><h3 style="margin-top:18px">上一访次处方</h3><div id="training-previous"></div></div><form id="training-form" class="section"><h3>先记录你的推演</h3><div class="form-grid"><label>辨证思路<textarea id="training-syndrome" maxlength="2000" required></textarea></label><label>治法思路<textarea id="training-principle" maxlength="2000" required></textarea></label><label class="wide">处方调整思路<textarea id="training-plan" maxlength="2000" required></textarea></label><label class="wide">依据与不确定性<textarea id="training-rationale" maxlength="2000" required></textarea></label></div><div class="actions"><button id="save-rehearsal" type="submit" class="primary">保存作答并揭示历史记录</button><button id="export-attempt" type="button" disabled>导出本次推演</button></div><div id="training-message" class="status" role="status"></div><div id="training-reveal" hidden></div></form></section>
<p class="footer-note">MingYiRx · 来源归属、专家审阅与批准均为本地人工声明；版本哈希不证明临床有效性。关闭页面会清除未导出的编辑。</p></main></div><script id="inheritance-data" type="application/json">__PAYLOAD__</script><script id="inheritance-controller">__JS__</script></body></html>"""


JS = r"""
'use strict';
(() => {
const data=JSON.parse(document.getElementById('inheritance-data').textContent);
/* scope renderer */
const scope=__SCOPE_DATA__;
const comparison=__COHORT_DATA__;
const loaded=data.bundle,view=data.view,copy=value=>JSON.parse(JSON.stringify(value));
let draft=copy(loaded),dirty=0,stage=1,caseId=draft.cases[0]?.case_id||'',visitId=draft.cases[0]?.visits[0]?.visit_id||'',attempt=null;
const $=id=>document.getElementById(id),esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const statusLabels={pending:'待审阅',confirmed:'已确认声明',rejected:'已驳回',draft:'候选草稿',approved:'人工批准声明'};
const originLabels={contemporaneous:'当时记录',retrospective:'回顾解释',algorithm:'算法假设'};
const sourceLabels={case_record:'医案记录',prescription_export:'处方导出',teaching_note:'教学笔记'};
const formulationLabels={decoction:'汤剂',granule:'颗粒剂',other:'其他剂型'};
const reasonLabels={comparable:'同单位、基准、剂型及制备，可比较',missing_dose:'剂量缺失',unknown_unit:'单位未知',incompatible_unit:'单位不同',unknown_basis:'剂量基准未知',incompatible_basis:'剂量基准不同',unknown_formulation:'剂型不明确',incompatible_formulation:'剂型不同',unknown_preparation:'制备方式未知',incompatible_preparation:'制备方式不同'};
const fields=['conditions','symptoms','tongues','pulses','contexts','syndromes','principles'];
const fieldLabels={conditions:'病种',symptoms:'症状',tongues:'舌象',pulses:'脉象',contexts:'背景',syndromes:'证候解释',principles:'治法解释'};
const vocab=Object.fromEntries(Object.entries(draft.vocabulary).map(([key,rows])=>[key,Object.fromEntries(rows.map(row=>[row.code,row.label]))]));
const label=(kind,code)=>vocab[kind]?.[code]||code;
const labels=(kind,codes)=>codes.length?codes.map(code=>esc(label(kind,code))).join('、'):'未记录';
const medicineLabels=codes=>codes.length?labels('medicines',codes):'无';
const badge=value=>`<span class="badge ${esc(value)}">${esc(statusLabels[value]||value)}</span>`;
const message=(id,text,error=false)=>{$(id).textContent=text;$(id).setAttribute('data-error',String(error));};
const readOnlyNotice='临床包仅供本地查看，修订请在受控 work 目录编辑 JSON 后校验冻结；浏览器不提交编辑或下载临床材料。';
function editable(){if(loaded.synthetic)return true;message('global-status',readOnlyNotice,true);return false;}
const selectedCase=()=>draft.cases.find(c=>c.case_id===caseId);
const selectedVisit=()=>selectedCase()?.visits.find(v=>v.visit_id===visitId);
const caseBy=id=>draft.cases.find(c=>c.case_id===id);
const sourceBy=id=>draft.sources.find(s=>s.source_id===id);
const physicianBy=id=>draft.physicians.find(p=>p.physician_id===id);
const reviewerName=id=>draft.reviewers.find(r=>r.reviewer_id===id)?.label||'未声明';
const attributed=(c,b=draft)=>!!c&&b.sources.find(s=>s.source_id===c.source_id)?.review_status==='confirmed'&&b.physicians.find(p=>p.physician_id===c.physician_id)?.review_status==='confirmed';
const pairKey=p=>[p.case_id,p.from_visit_id,p.to_visit_id].join('|');
const refPair=p=>({case_id:p.case_id,from_visit_id:p.from_visit_id,to_visit_id:p.to_visit_id});
const pairLabel=p=>`${p.case_id} · ${p.from_visit_id} → ${p.to_visit_id}`;
const options=(id,rows,value,blank)=>{const node=$(id);node.innerHTML=(blank!==undefined?`<option value="">${esc(blank)}</option>`:'')+rows.map(([key,text])=>`<option value="${esc(key)}">${esc(text)}</option>`).join('');node.value=rows.some(row=>row[0]===value)?value:(blank!==undefined?'':rows[0]?.[0]||'');};
const reviewers=(id,value,blank=true)=>options(id,draft.reviewers.map(r=>[r.reviewer_id,r.label]),value,blank?'未指定':undefined);
const codes=(id)=>Array.from($(id).selectedOptions).map(o=>o.value);
function selectCodes(id,values){for(const option of $(id).options)option.selected=values.includes(option.value);}
function checks(id,items,values=[]){$(id).innerHTML=items.length?items.map(([key,text])=>`<label><input type="checkbox" value="${esc(key)}"${values.includes(key)?' checked':''}${loaded.synthetic?'':' disabled'}>${esc(text)}</label>`).join(''):'<small>暂无可选记录</small>';}
const checked=id=>Array.from($(id).querySelectorAll('input:checked')).map(n=>n.value);
function textError(value,max=2000){if(typeof value!=='string'||!value.trim()||value.length>max)return '请填写内容并遵守长度上限。';const normalized=value.normalize('NFKC');if(/[<>]|(?:https?|ftp|file|data|javascript)\s*:|[a-z][a-z0-9+.-]*:\/\/|\b[a-z0-9-]+\.(?:com|org|net|cn|edu|gov|io|test)\b|www\.|[^\s@]+@[^\s@]+\.[^\s@]+|(?:\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2})|(?:\d{1,2}[-/.]\d{1,2}[-/.](?:19|20)\d{2})|(?:\d[\s()-]*){7,}|\p{C}/iu.test(normalized))return '内容含不允许的标记、地址、日期、控制字符或识别信息，请使用单段脱敏文本。';return '';}
function prerequisites(b){
 if(b.annotations.length>4000||b.experiences.length>1000||new Blob([JSON.stringify(b,null,2)+'\n']).size>4194304)return '候选草稿超过本地导入规模限制，请保留当前已加载包并缩小编辑范围。';
 const registered=id=>b.reviewers.some(r=>r.reviewer_id===id);
 for(const row of [...b.sources,...b.physicians]){if(!['pending','confirmed','rejected'].includes(row.review_status))return '审阅状态无效。';if(row.review_status==='pending'?row.reviewer_id!==null:!registered(row.reviewer_id))return '已确认或驳回状态需要注册审阅者；待审阅状态不关联审阅者。';}
 for(const p of b.physicians)if(p.review_status==='confirmed'&&!p.source_ids.every(id=>b.sources.find(s=>s.source_id===id)?.review_status==='confirmed'))return '确认医师前须先确认全部关联来源。';
 for(const a of b.annotations){const c=b.cases.find(c=>c.case_id===a.case_id);if(!c||!c.visits.some(v=>v.visit_id===a.visit_id)||!registered(a.author_id)||a.source_id!==c.source_id||a.source_sha256!==b.sources.find(s=>s.source_id===c.source_id)?.sha256)return '批注的医案、访次、作者或来源绑定无效。';if(!['draft','approved','rejected'].includes(a.status)||!Object.hasOwn(originLabels,a.origin))return '批注状态或来源类型无效。';if(a.reviewer_id!==null&&!registered(a.reviewer_id))return '审阅者须来自本包编码登记。';if(a.status==='approved'&&(!attributed(c,b)||!registered(a.reviewer_id)))return '批准批注需要已确认归属和注册审阅者。';const error=textError(a.statement);if(error)return error;}
 for(const e of b.experiences){if(!['draft','approved','rejected'].includes(e.status))return '经验状态无效。';if(e.reviewer_id!==null&&!registered(e.reviewer_id))return '经验审阅者未登记。';for(const [key,max]of [['title',120],['statement',2000],['scope_note',1000],['exception_note',1000]]){const error=textError(e[key],max);if(error)return error;}const refs=[...e.supporting_pairs,...e.exception_pairs],support=new Set(e.supporting_pairs.map(pairKey));if(e.exception_pairs.some(p=>support.has(pairKey(p))))return '同一访次对不能同时作为支持与例外。';if(refs.some(ref=>!view.pairs.some(p=>pairKey(p)===pairKey(ref)&&p.status==='eligible')))return '经验只能引用顺序明确的相邻访次对。';if(e.annotation_ids.some(id=>!b.annotations.some(a=>a.annotation_id===id)))return '关联批注不存在。';if(e.status==='approved'){if(!e.supporting_pairs.length||!registered(e.reviewer_id)||refs.some(p=>!attributed(b.cases.find(c=>c.case_id===p.case_id),b)))return '批准经验需要支持访次对、已确认归属和注册审阅者。';if(!e.annotation_ids.some(id=>b.annotations.some(a=>a.annotation_id===id&&a.status==='approved'&&a.origin!=='algorithm'&&refs.some(p=>p.case_id===a.case_id&&[p.from_visit_id,p.to_visit_id].includes(a.visit_id)))))return '批准经验需要与所引访次对绑定的已批准非算法批注。';}}
 return '';
}
function commit(next,target){const error=prerequisites(next);if(error){message(target,error,true);return false;}draft=next;dirty++;renderMeta();renderSources();renderCase();renderSearch();renderExperienceSummary();message(target,'已保存到候选草稿。导出后请运行 CLI 验证。');return true;}
function renderMeta(){$('dataset-meta').textContent=`${loaded.dataset_id} · 已加载 r${loaded.revision}`;$('draft-meta').textContent=dirty?`候选 r${loaded.revision+1} · ${dirty} 次本页保存`:'无本页修改';$('synthetic-notice').textContent=loaded.synthetic?'合成示例 · 医师、医案、处方剂量与结局为合成内容；药名采用真实名称。不代表真实临床证据。':'本地脱敏工作包 · 授权与脱敏状态为提交者声明；请按机构要求管理此文件。';}
function renderSources(){const filter=$('source-filter').value||'all',visible=row=>filter==='all'||row.review_status===filter;$('source-rows').innerHTML=draft.sources.filter(visible).map(s=>`<tr><td><b>${esc(s.source_id)}</b><br><small>${esc(sourceLabels[s.kind])}</small></td><td class="hash">${esc(s.sha256)}</td><td>${badge(s.review_status)}<br><small>${esc(reviewerName(s.reviewer_id))}</small></td></tr>`).join('')||'<tr><td colspan="3" class="empty">此状态暂无来源</td></tr>';$('physician-rows').innerHTML=draft.physicians.filter(visible).map(p=>`<tr><td><b>${esc(p.label)}</b><br><small>${esc(p.physician_id)}</small></td><td>${p.source_ids.map(esc).join('<br>')}</td><td>${badge(p.review_status)}<br><small>${esc(reviewerName(p.reviewer_id))}</small></td></tr>`).join('')||'<tr><td colspan="3" class="empty">此状态暂无医师</td></tr>';}
function loadReviewRecord(){const row=$('review-kind').value==='source'?sourceBy($('review-record').value):physicianBy($('review-record').value);$('review-status').value=row?.review_status||'pending';reviewers('review-reviewer',row?.reviewer_id||'');$('review-reviewer').disabled=!loaded.synthetic||$('review-status').value==='pending';}
function loadReviewKind(){const rows=$('review-kind').value==='source'?draft.sources.map(s=>[s.source_id,s.source_id]):draft.physicians.map(p=>[p.physician_id,p.label]);options('review-record',rows,'');loadReviewRecord();}
function renderSelectors(){options('case-select',draft.cases.map(c=>[c.case_id,`${c.case_id} · ${physicianBy(c.physician_id)?.label||c.physician_id}`]),caseId);caseId=$('case-select').value;options('visit-select',(selectedCase()?.visits||[]).map(v=>[v.visit_id,`${v.visit_id} · 第 ${v.sequence} 次 · 相对日 ${v.offset_days}`]),visitId);visitId=$('visit-select').value;}
const severity=value=>value===null?'未知':String(value);
const symptoms=v=>v.pre.symptoms.length?v.pre.symptoms.map(s=>`${esc(label('symptoms',s.code))} <small>程度 ${severity(s.severity)}</small>`).join('<br>'):'未记录';
const prescription=v=>v?.prescription.length?v.prescription.map(d=>`${esc(label('medicines',d.medicine_code))} · ${d.dose===null?'剂量未知':esc(d.dose)} ${d.unit==='unknown'?'单位未知':esc(d.unit)} · ${esc(({per_dose:'每次',per_day:'每日',unknown:'基准未知'})[d.basis])} · ${esc(formulationLabels[d.formulation]||d.formulation)} / ${esc(d.preparation)}`).join('<br>'):'未记录';
function renderCase(){const c=selectedCase(),v=selectedVisit();if(!c||!v)return;const index=c.visits.indexOf(v),before=c.visits[index-1],p=view.pairs.find(p=>p.case_id===c.case_id&&p.to_visit_id===v.visit_id);$('case-source').innerHTML=`${esc(c.case_id)} · 受试者编码 ${esc(c.subject_id)} · 来源 ${esc(c.source_id)} · ${badge(physicianBy(c.physician_id).review_status)}${attributed(c)?'':'<p class="warning">来源或医师归属尚未确认；以下为结构化记录展示。</p>'}`;$('timeline').innerHTML=c.visits.map(row=>`<button type="button" data-visit="${esc(row.visit_id)}" aria-pressed="${row.visit_id===visitId}">第 ${row.sequence} 次 · +${row.offset_days} 日</button>`).join('');$('pair-warning').innerHTML=!before?'<p class="warning">当前为首个记录访次，无相邻前次可比较。</p>':p?.status!=='eligible'?'<p class="warning">同日顺序未明确：保留相邻位置，暂停药味、剂量与症状变化解释。</p>':`<p class="muted">${esc(before.visit_id)} → ${esc(v.visit_id)} · 间隔 ${p.interval_days} 日</p>`;const rows=[['症状',symptoms],['舌象',v=>labels('tongues',v.pre.tongue_codes)],['脉象',v=>labels('pulses',v.pre.pulse_codes)],['背景',v=>labels('contexts',v.pre.context_codes)],['记录证候 · 解释',v=>labels('syndromes',v.pre.syndrome_codes)],['记录治法 · 解释',v=>labels('principles',v.pre.principle_codes)],['记录处方',prescription]];$('visit-comparison').innerHTML=`<table class="comparison"><thead><tr><th>记录维度</th><th>上次 ${esc(before?.visit_id||'—')}</th><th>本次 ${esc(v.visit_id)}</th></tr></thead><tbody>${rows.map(([name,fn])=>`<tr><td>${name}</td><td>${before?fn(before):'无前次记录'}</td><td>${fn(v)}</td></tr>`).join('')}</tbody></table>`;const valid=p?.status==='eligible';$('medicine-changes').innerHTML=valid?`<p>新增：${medicineLabels(p.added)}</p><p>删除：${medicineLabels(p.removed)}</p><p>保留：${medicineLabels(p.retained)}</p>`:'<p class="muted">当前不推断处方变化。</p>';$('dose-comparison').innerHTML=valid&&p.dose_changes.length?`<table class="compact"><thead><tr><th>保留药味</th><th>剂量差</th><th>可比性依据</th></tr></thead><tbody>${p.dose_changes.map(d=>`<tr><td>${esc(label('medicines',d.medicine_code))}</td><td>${d.delta===null?'无法确定':`${d.delta>0?'+':''}${esc(d.delta)} ${esc(v.prescription.find(x=>x.medicine_code===d.medicine_code)?.unit||'')}`}</td><td>${esc(reasonLabels[d.reason]||d.reason)}</td></tr>`).join('')}</tbody></table>`:'<p class="empty">无可展示的保留药味剂量对</p>';$('symptom-changes').innerHTML=valid&&p.symptom_changes.length?p.symptom_changes.map(s=>`<p>${esc(label('symptoms',s.code))}：${severity(s.before)} → ${severity(s.after)} · ${esc(({improved:'程度降低',worsened:'程度升高',unchanged:'程度不变',unknown:'变化未知'})[s.direction]||s.direction)}</p>`).join(''):'<p class="muted">无可解释的相邻症状变化。</p>';$('later-outcomes').innerHTML=`<p>上次后续观察：${before?labels('outcomes',before.outcome_codes):'无前次记录'}</p><p>本次后续观察：${labels('outcomes',v.outcome_codes)}</p><small>结局独立列示；不进入相似检索或推演作答前信息。</small>`;}
function loadAnnotationVisits(value){const c=caseBy($('annotation-case').value);options('annotation-visit',(c?.visits||[]).map(v=>[v.visit_id,v.visit_id]),value);const s=sourceBy(c?.source_id);$('annotation-source').textContent=s?`绑定来源 ${s.source_id} · SHA-256 ${s.sha256}`:'';}
function loadAnnotation(){const a=draft.annotations.find(a=>a.annotation_id===$('annotation-select').value);options('annotation-case',draft.cases.map(c=>[c.case_id,c.case_id]),a?.case_id||caseId);loadAnnotationVisits(a?.visit_id||visitId);reviewers('annotation-author',a?.author_id||'',false);reviewers('annotation-reviewer',a?.reviewer_id||'');$('annotation-origin').value=a?.origin||'retrospective';$('annotation-origin').disabled=!loaded.synthetic||!!a;$('annotation-statement').value=a?.statement||'';$('annotation-status').value=a?.status||'draft';}
function refreshAnnotationPicker(value=''){options('annotation-select',draft.annotations.map(a=>[a.annotation_id,`${a.annotation_id} · ${originLabels[a.origin]} · ${statusLabels[a.status]}`]),value,'＋ 新建批注');loadAnnotation();}
function loadExperience(){const e=draft.experiences.find(e=>e.experience_id===$('experience-select').value);for(const [id,key]of [['experience-title','title'],['experience-statement','statement'],['experience-scope','scope_note'],['experience-exception-note','exception_note']])$(id).value=e?.[key]||'';for(const [id,key]of [['experience-conditions','conditions'],['experience-syndromes','syndromes'],['experience-principles','principles']]){options(id,draft.vocabulary[key].map(r=>[r.code,r.label]),'');selectCodes(id,e?.[key==='conditions'?'condition_codes':key==='syndromes'?'syndrome_codes':'principle_codes']||[]);}const eligible=view.pairs.filter(p=>p.status==='eligible').map(p=>[pairKey(p),pairLabel(p)]);checks('experience-support',eligible,(e?.supporting_pairs||[]).map(pairKey));checks('experience-exceptions',eligible,(e?.exception_pairs||[]).map(pairKey));checks('experience-annotations',draft.annotations.map(a=>[a.annotation_id,`${a.annotation_id} · ${originLabels[a.origin]} · ${statusLabels[a.status]}`]),e?.annotation_ids||[]);$('experience-status').value=e?.status||'draft';reviewers('experience-reviewer',e?.reviewer_id||'');}
function refreshExperiencePicker(value=''){options('experience-select',draft.experiences.map(e=>[e.experience_id,e.title]),value,'＋ 新建经验条目');loadExperience();renderExperienceSummary();}
function renderExperienceSummary(){$('experience-summary').innerHTML=draft.experiences.map(e=>{const refs=[...e.supporting_pairs,...e.exception_pairs],subjects=new Set(refs.map(p=>caseBy(p.case_id)?.subject_id));return `<div class="subtle" style="margin-bottom:16px"><h3>${esc(e.title)} ${badge(e.status)}</h3><p>${esc(e.statement)}</p><p class="pair-count">${subjects.size} 个不同受试者 · ${refs.length} 个相邻访次对（支持 ${e.supporting_pairs.length} / 例外 ${e.exception_pairs.length}）</p><p>适用范围：${esc(e.scope_note)}</p><p>例外说明：${esc(e.exception_note)}</p>${e.exception_pairs.length?'':'<p class="muted">未录入例外访次对，不表示不存在例外。</p>'}<small>关联批注：${e.annotation_ids.map(esc).join('、')||'无'} · 审阅者：${esc(reviewerName(e.reviewer_id))}</small></div>`;}).join('')||'<p class="empty">尚无经验条目。先记录来源明确的批注与支持访次对。</p>';}
function features(c,v){const out=new Set();for(const kind of fields){if(!$('feature-'+kind).checked)continue;const values=kind==='conditions'?c.condition_codes:kind==='symptoms'?v.pre.symptoms.map(s=>s.code):v.pre[({tongues:'tongue_codes',pulses:'pulse_codes',contexts:'context_codes',syndromes:'syndrome_codes',principles:'principle_codes'})[kind]];for(const value of values)out.add(kind+':'+value);}return out;}
function featureName(value){const index=value.indexOf(':'),kind=value.slice(0,index),code=value.slice(index+1);return `${fieldLabels[kind]} · ${label(kind,code)}`;}
const featureNames=values=>values.length?values.map(x=>esc(featureName(x))).join('、'):'无';
function search(){const c=selectedCase(),v=selectedVisit();if(!c||!v)return [];const query=features(c,v);if(!query.size)return [];const rows=[];for(const candidate of draft.cases){if(candidate.subject_id===c.subject_id||!attributed(candidate)||($('search-same-physician').checked&&candidate.physician_id!==c.physician_id))continue;for(const candidateVisit of candidate.visits){const other=features(candidate,candidateVisit),match=[...query].filter(x=>other.has(x)),queryOnly=[...query].filter(x=>!other.has(x)),candidateOnly=[...other].filter(x=>!query.has(x)),denominator=new Set([...query,...other]).size;rows.push({case_id:candidate.case_id,visit_id:candidateVisit.visit_id,subject_id:candidate.subject_id,physician_id:candidate.physician_id,match,queryOnly,candidateOnly,denominator,score:denominator?match.length/denominator:0});}}return rows.sort((a,b)=>b.score-a.score||a.case_id.localeCompare(b.case_id)||a.visit_id.localeCompare(b.visit_id));}
function renderSearch(){const c=selectedCase(),v=selectedVisit();if(!c||!v)return;const query=features(c,v);$('search-query').innerHTML=`<b>${esc(c.case_id)} / ${esc(v.visit_id)} · ${query.size} 个特征</b><p>${featureNames([...query])}</p>`;const rows=search();$('search-results').innerHTML=!rows.length?'<h3>暂无可比记录</h3><p class="empty">当前特征和来源筛选下无结果。请选择至少一项已记录特征，并检查确认状态。</p>':`<h3>${rows.length} 条候选访次 · ${new Set(rows.map(r=>r.subject_id)).size} 个不同受试者</h3><div class="table-wrap"><table><thead><tr><th>候选医案 / 访次</th><th>特征重叠</th><th>匹配与差异</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${esc(r.case_id)}<br><small>${esc(r.visit_id)} · ${esc(physicianBy(r.physician_id).label)}</small></td><td><b>${r.score.toFixed(3)}</b><br><small>${r.match.length} / ${r.denominator}</small></td><td class="result-detail"><b>匹配：</b>${featureNames(r.match)}<br><b>仅当前：</b>${featureNames(r.queryOnly)}<br><b>仅候选：</b>${featureNames(r.candidateOnly)}</td></tr>`).join('')}</tbody></table></div>`;}
const trainingControls={syndrome:'training-syndrome',principle:'training-principle',change_plan:'training-plan',rationale:'training-rationale'};
const rehearsals=new Map();
let displayedTrainingKey=null;
function trainingAnswers(){
  return Object.fromEntries(Object.entries(trainingControls).map(([name,id])=>[name,$(id).value]));
}
function switchTraining(){
  const nextKey=JSON.stringify([caseId,visitId]);
  if(nextKey===displayedTrainingKey)return;
  // The case selector may already point to the destination while the form still shows the old visit.
  if(loaded.synthetic&&displayedTrainingKey!==null){
    const answers=trainingAnswers();
    if(attempt||Object.values(answers).some(Boolean))rehearsals.set(displayedTrainingKey,{answers,attempt});
    else rehearsals.delete(displayedTrainingKey);
  }
  displayedTrainingKey=nextKey;
  const saved=rehearsals.get(nextKey);
  for(const [name,id] of Object.entries(trainingControls))$(id).value=saved?.answers[name]??'';
  attempt=saved?.attempt??null;
  renderTraining();
  if(attempt)revealTraining();
  else {
    $('training-reveal').innerHTML='';
    $('training-reveal').hidden=true;
    $('export-attempt').disabled=true;
  }
  const note=attempt?'已恢复本访次的输入。导出使用最近一次保存的作答。':'输入按医案和访次保留在本页，刷新或关闭后清空。';
  message('training-message',loaded.synthetic?note:'');
}
function renderTraining(){const c=selectedCase(),v=selectedVisit();if(!c||!v)return;const prior=c.visits[c.visits.indexOf(v)-1],pair=view.pairs.find(p=>p.case_id===c.case_id&&p.to_visit_id===v.visit_id);$('training-observations').innerHTML=`<p>病种：${labels('conditions',c.condition_codes)}</p><p>症状：${symptoms(v)}</p><p>舌象：${labels('tongues',v.pre.tongue_codes)} · 脉象：${labels('pulses',v.pre.pulse_codes)}</p><p>背景：${labels('contexts',v.pre.context_codes)}</p>`;$('training-previous').innerHTML=prior&&pair?.status==='eligible'?prescription(prior):'<p class="muted">无顺序明确的前次处方可展示。</p>';}
function revealTraining(){const c=selectedCase(),v=selectedVisit();$('training-reveal').innerHTML=`<h3>本次历史记录 · 供对照讨论</h3><p>记录证候：${labels('syndromes',v.pre.syndrome_codes)}</p><p>记录治法：${labels('principles',v.pre.principle_codes)}</p><p>记录处方：<br>${prescription(v)}</p><p>后续观察：${labels('outcomes',v.outcome_codes)}</p><h3>已加载包中的批注</h3>${loaded.annotations.filter(a=>a.case_id===c.case_id&&a.visit_id===v.visit_id).map(a=>`<p>${badge(a.status)} <span class="origin">${esc(originLabels[a.origin])}</span><br>${esc(a.statement)}</p>`).join('')||'<p class="muted">该访次暂无批注。</p>'}<p class="origin">本页候选批注需验证冻结后用于教学。作答与历史决策供人工讨论；不自动评分，也不评定处方安全性。</p>`;$('training-reveal').hidden=false;$('export-attempt').disabled=false;}
function download(name,value){if(!editable())return;const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)+'\n'],{type:'application/json;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function chooseVisit(id){visitId=id;renderSelectors();renderCase();renderSearch();switchTraining();}
let coverageOrigin=null;
function navigate(next,origin=null){
  stage=next;
  coverageOrigin=origin;
  $('return-to-completeness').hidden=!coverageOrigin;
  for(let i=1;i<=5;i++){$('stage-'+i).hidden=i!==stage;$('step-'+i).setAttribute('aria-current',i===stage?'step':'false');}
  $('case-selection').hidden=stage===1||stage===3;
}
for(let i=1;i<=5;i++){$('step-'+i).addEventListener('click',()=>navigate(i));$('step-'+i).addEventListener('keydown',event=>{if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(event.key))return;event.preventDefault();const next=event.key==='Home'?1:event.key==='End'?5:((i-1+(['ArrowLeft','ArrowUp'].includes(event.key)?-1:1)+5)%5)+1;navigate(next);$('step-'+next).focus();});}
$('source-filter').addEventListener('change',renderSources);$('review-kind').addEventListener('change',loadReviewKind);$('review-record').addEventListener('change',loadReviewRecord);$('review-status').addEventListener('change',()=>{$('review-reviewer').disabled=!loaded.synthetic||$('review-status').value==='pending';if($('review-reviewer').disabled)$('review-reviewer').value='';});
$('review-form').addEventListener('submit',event=>{event.preventDefault();if(!editable())return;const next=copy(draft),kind=$('review-kind').value,key=kind==='source'?'source_id':'physician_id',row=next[kind==='source'?'sources':'physicians'].find(row=>row[key]===$('review-record').value);if(!row)return;row.review_status=$('review-status').value;row.reviewer_id=row.review_status==='pending'?null:$('review-reviewer').value||null;commit(next,'review-message');});
$('case-select').addEventListener('change',()=>{caseId=$('case-select').value;visitId=selectedCase()?.visits[0]?.visit_id||'';chooseVisit(visitId);});$('visit-select').addEventListener('change',()=>chooseVisit($('visit-select').value));$('timeline').addEventListener('click',event=>{const target=event.target.closest('[data-visit]');if(target)chooseVisit(target.dataset.visit);});
$('annotation-select').addEventListener('change',loadAnnotation);$('annotation-case').addEventListener('change',()=>loadAnnotationVisits(''));$('experience-select').addEventListener('change',loadExperience);
function uniqueId(prefix,rows,key){let n=1;while(rows.some(r=>r[key]===prefix+n))n++;return prefix+n;}
$('annotation-form').addEventListener('submit',event=>{event.preventDefault();if(!editable())return;const next=copy(draft),existing=next.annotations.find(a=>a.annotation_id===$('annotation-select').value),c=caseBy($('annotation-case').value);if(!c)return;const s=sourceBy(c.source_id),a={annotation_id:existing?.annotation_id||uniqueId('ANN-LOCAL-',next.annotations,'annotation_id'),case_id:c.case_id,visit_id:$('annotation-visit').value,author_id:$('annotation-author').value,origin:existing?.origin||$('annotation-origin').value,statement:$('annotation-statement').value.trim(),source_id:s.source_id,source_sha256:s.sha256,status:$('annotation-status').value,reviewer_id:$('annotation-reviewer').value||null};if(existing)Object.assign(existing,a);else next.annotations.push(a);if(commit(next,'annotation-message')){refreshAnnotationPicker(a.annotation_id);refreshExperiencePicker($('experience-select').value);}});
$('experience-form').addEventListener('submit',event=>{event.preventDefault();if(!editable())return;const next=copy(draft),existing=next.experiences.find(e=>e.experience_id===$('experience-select').value),refs=id=>checked(id).map(key=>view.pairs.find(p=>pairKey(p)===key)).filter(Boolean).map(refPair),e={experience_id:existing?.experience_id||uniqueId('EXP-LOCAL-',next.experiences,'experience_id'),title:$('experience-title').value.trim(),condition_codes:codes('experience-conditions'),syndrome_codes:codes('experience-syndromes'),principle_codes:codes('experience-principles'),statement:$('experience-statement').value.trim(),scope_note:$('experience-scope').value.trim(),exception_note:$('experience-exception-note').value.trim(),supporting_pairs:refs('experience-support'),exception_pairs:refs('experience-exceptions'),annotation_ids:checked('experience-annotations'),status:$('experience-status').value,reviewer_id:$('experience-reviewer').value||null};if(existing)Object.assign(existing,e);else next.experiences.push(e);if(commit(next,'experience-message'))refreshExperiencePicker(e.experience_id);});
for(const kind of fields)$('feature-'+kind).addEventListener('change',renderSearch);$('search-same-physician').addEventListener('change',renderSearch);
$('training-form').addEventListener('input',()=>{
  if(attempt)message('training-message','导出使用本访次最近一次保存的作答。再次保存可更新导出内容。');
});
$('training-form').addEventListener('submit',event=>{
  event.preventDefault();
  if(!editable())return;
  const reasoning=trainingAnswers();
  for(const name of Object.keys(reasoning)){
    reasoning[name]=reasoning[name].trim();
    const error=textError(reasoning[name]);
    if(error){message('training-message',error,true);return;}
  }
  attempt={schema_version:'mingyirx-rehearsal-attempt-v1',dataset_id:loaded.dataset_id,bundle_sha256:view.validation.content_sha256,
    synthetic:loaded.synthetic,case_id:caseId,visit_id:visitId,learner_reasoning:reasoning,record_revealed:true,
    automatic_score:null,clinical_safety_assessed:false};
  revealTraining();
  message('training-message','作答已保存在本页，可导出用于人工讨论。');
});
$('export-attempt').addEventListener('click',()=>{if(!editable())return;if(attempt)download(`${loaded.dataset_id}-${attempt.case_id}-${attempt.visit_id}-attempt.json`,attempt);});
$('export-draft').addEventListener('click',()=>{if(!editable())return;const revised=copy(draft);revised.revision=loaded.revision+1;revised.parent_sha256=view.validation.content_sha256;const error=prerequisites(revised);if(error){message('global-status',error,true);return;}download(`${loaded.dataset_id}-r${revised.revision}-draft.json`,revised);message('global-status',`已导出候选 r${revised.revision}。请使用 inheritance-validate 验证，再冻结为新包；父版本哈希仅引用当前包。`);});
$('scope-panel').innerHTML=scopeMarkup(scope,true);
$('export-completeness')?.addEventListener('click',()=>download('visit-completeness.json',data.completeness));
$('visit-completeness').addEventListener('click',event=>{
  const rule=event.target.closest?.('[data-coverage-rule]')?.dataset.coverageRule;
  if(!rule||!loaded.synthetic)return;
  const picker=$('missing-'+rule);
  const [caseKey,visitKey]=picker.value.split('|');
  if(!caseBy(caseKey)?.visits.some(visit=>visit.visit_id===visitKey))return;
  caseId=caseKey;
  chooseVisit(visitKey);
  navigate(2,picker);
  $('visit-select').focus();
});
$('return-to-completeness').addEventListener('click',()=>{
  if(!coverageOrigin)return;
  const picker=coverageOrigin;
  navigate(1);
  $('visit-completeness').open=true;
  picker.focus();
  picker.scrollIntoView?.({block:'center'});
});
$('scope-panel').addEventListener('click',event=>{
  const index=event.target.closest?.('[data-scope-pair]')?.dataset.scopePair;
  if(index===undefined)return;
  const row=scope.pair_rows[Number(index)];
  if(!row)return;
  caseId=row.case_id;
  chooseVisit(row.to_visit_id);
  $('timeline').scrollIntoView?.({block:'center'});
});
$('export-scope').disabled=!loaded.synthetic;
$('export-scope').addEventListener('click',()=>download('comparison-scope.json',scope));
const cohortGroups=[['A','规则 A'],['B','规则 B'],['only_a','仅 A 纳入'],['both','两组共同'],['only_b','仅 B 纳入']];
const cohortMedicine=$('cohort-medicine');
options('cohort-medicine',comparison.medicines.map(row=>[row.code,row.label]),comparison.medicines[0]?.code);
function showCohorts(){
 const selected=comparison.medicines.find(row=>row.code===cohortMedicine.value);
 const displayed=n=>n===null||n===undefined?'已隐藏':String(n);
 $('cohort-counts').innerHTML=cohortGroups.map(([key,title])=>{
  const group=comparison.cohorts[key],rate=selected?.frequencies[key];
  const numerator=!selected?'—':displayed(rate.exposed_patients);
  const fraction=!selected?'—':rate.patients===0?'不可计算':rate.fraction===null?'已隐藏':(100*rate.fraction).toFixed(1)+'%';
  return `<tr><th scope="row">${esc(title)}</th><td>${displayed(group.patients)}</td><td>${displayed(group.visits)}</td><td>${numerator}</td><td>${fraction}</td></tr>`;
 }).join('');
 $('cohort-status').textContent=(comparison.synthetic?'合成数据':'最小披露人数 '+comparison.min_patient_count+'；小样本及可反推的比较项已隐藏')+' · '+comparison.dataset_id+' · 修订 '+comparison.revision+' · 快照 '+comparison.content_sha256.slice(0,12);
}
cohortMedicine.addEventListener('change',showCohorts);
$('export-cohort').disabled=!loaded.synthetic;
$('export-cohort').addEventListener('click',()=>download('cohort-comparison.json',comparison));
showCohorts();
renderMeta();renderSources();loadReviewKind();renderSelectors();renderCase();refreshAnnotationPicker();refreshExperiencePicker();renderSearch();switchTraining();navigate(1);
if(!loaded.synthetic){message('global-status',readOnlyNotice);$('export-draft').disabled=true;for(const formId of ['review-form','annotation-form','experience-form','training-form'])for(const node of $(formId).querySelectorAll('input,select,textarea,button')){if(!['review-kind','review-record','annotation-select','experience-select'].includes(node.id))node.disabled=true;}}
})();
"""
