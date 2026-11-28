"""Static calculation-scope markup shared by the two original workspaces."""

SCOPE_JS = r"""
function scopeMarkup(scope, reviewLinks=false) {
  if (!scope) return '';
  const labels=scope.reason_labels, summary=(title, group)=>{
    const reasons=Object.entries(group.reason_counts).map(([key, n])=>esc(labels[key]||key)+' '+esc(n));
    return '<p><strong>'+title+'</strong>：共 '+esc(group.total)+'，纳入 '+esc(group.included)+'，排除 '+esc(group.excluded)+'</p>'+
      (reasons.length?'<p>'+reasons.join(' · ')+'</p>':'');
  };
  const pairName=row=>esc(row.case_id)+' · '+esc(row.from_visit_id)+' → '+esc(row.to_visit_id);
  const decision=row=>row.exclusions.length?row.exclusions.map(key=>esc(labels[key]||key)).join('、'):'纳入';
  const pairs=scope.pair_rows.map((row,i)=>'<tr><td>'+(reviewLinks?'<button type="button" data-scope-pair="'+i+'">'+pairName(row)+'</button>':pairName(row))+'</td><td>'+decision(row)+'</td></tr>');
  const doses=scope.dose_rows.map(row=>'<tr><td>'+pairName(row)+'</td><td>'+esc(row.medicine_label)+'</td><td>'+decision(row)+'</td></tr>');
  const table=(headers,rows)=>rows.length?'<div class="table-wrap" tabindex="0"><table><thead><tr>'+
    headers.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table></div>':'<p>本层无记录。</p>';
  return '<details class="section" id="scope-details"><summary>查看计算范围</summary>'+
    summary('当前集合相邻访次对',scope.visit_pairs)+summary('顺序明确访次对内的保留药味',scope.retained_doses)+
    '<p>每对访次中的同一药味计一条。新增和去除的药味没有前后剂量对。同一条可有多个排除原因，排除总数按条目去重。</p>'+
    '<details><summary>访次对明细</summary>'+table(['访次对','顺序判定'],pairs)+'</details>'+
    '<details><summary>药味条目明细</summary>'+table(['访次对','药味','剂量可比性'],doses)+'</details></details>';
}
"""
