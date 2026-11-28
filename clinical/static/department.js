/* Domain views reuse the clinical session, request errors and safe text renderer. */
(() => {
  let epoch = 0;
  let fullContainer = null;
  let collapseCanvas = null;
  let knowledgeView = 0;
  const initial = () => ({question:'',disease:'all',source:'',search:'',sourcePage:0,catalog:null,answer:null,
    mode:'general',subject:'',provider:'local',expertProvider:'local',publicTopic:false,publicEvidence:false,knowledgeRevision:0,collaborative:false,answerReviewed:null,
    text:'',origin:'synthetic',records:[],excluded:new Set(),confirmed:false,result:null,recognition:null,revision:0,answerQuestion:''});
  let state = initial();
  const controllers = new Set();
  const labels = {subject_code:'患者代号',episode_code:'就诊阶段代号',physician_code:'医生代号',visit_code:'访次代号',
    date:'就诊日期',sequence:'同日顺序',condition:'病种标签',symptoms:'症状',tongue:'舌象',pulse:'脉象',
    syndrome:'证候',principle:'治法',prescription:'处方原文'};
  const statusLabels = {insufficient:'现有全文依据不足，未生成回答。请核对病种、标准年份或所选文献。',
    busy:'本地模型正在处理其他问题，请稍后再试。',model_unavailable:'本地模型暂不可用，请稍后重试。',
    source_unavailable:'来源校验未通过，请联系本机维护人员核对资料。',invalid_model_output:'本次回答未通过原文校验，请换一种问法或查阅来源。'};
  function loading(el,text,variant) {
    const box=el('div',null,'skeleton skeleton-'+variant);box.setAttribute('role','status');box.setAttribute('aria-live','polite');box.setAttribute('aria-busy','true');
    box.append(el('p',text,'skeleton-label'));
    const bar=classes=>{const item=el('span',null,'skeleton-bar '+classes);item.setAttribute('aria-hidden','true');return item;};
    if(variant==='split') {
      const left=el('div',null,'skeleton-col'),right=el('div',null,'skeleton-col');
      left.append(bar('w-40'),bar('w-100 h-block'),bar('w-30'),bar('w-100 h-lg'),bar('w-100 h-lg'),bar('w-90'),bar('w-80'),bar('w-90'));
      right.append(bar('w-30 h-lg'),bar('w-100 h-block'));box.append(left,right);
    } else if(variant==='frame') box.append(bar('w-40 h-lg'),bar('w-60'),bar('w-100 h-frame'));
    else box.append(bar('w-40 h-lg'),bar('w-100'),bar('w-100 h-block'),bar('w-30 h-lg'));
    return box;
  }
  function clear() { epoch++; for(const item of controllers)item.abort();controllers.clear();state=initial();if(collapseCanvas){collapseCanvas();collapseCanvas=null;}if(fullContainer){fullContainer.replaceChildren();fullContainer.hidden=true;fullContainer=null;} }
  function button(el,text,handler,cls='secondary') {const item=el('button',text,cls);item.type='button';item.onclick=handler;return item;}
  const sourcePageSize=30;
  function sourcePager(el,label,onPage,footer) {
    let page=0;
    function controls(name,afterMove) {
      const nav=el('nav',null,'department-toolbar');
      nav.setAttribute('aria-label',name);
      const previous=button(el,'上一页',()=>move(-1));
      const next=button(el,'下一页',()=>move(1));
      nav.append(previous,next);
      function move(step) {
        const control=step<0?previous:next;
        if(control.disabled)return;
        const focused=control.ownerDocument?.activeElement===control;
        onPage(page+step);
        if(afterMove)afterMove();
        else if(focused&&control.disabled)(step<0?next:previous).focus();
      }
      return {nav,previous,next};
    }
    const groups=[controls(label)];
    if(footer)groups.push(controls(footer.label,footer.afterMove));
    function update(rows,currentPage,unit) {
      page=currentPage;
      const pages=Math.ceil(rows.length/sourcePageSize), start=page*sourcePageSize;
      const visible=rows.slice(start,start+sourcePageSize);
      for(const {nav,previous,next} of groups){
        nav.hidden=pages<=1;
        previous.disabled=page===0;
        next.disabled=page+1>=pages;
      }
      const range=pages>1?' · 第 '+(page+1)+'/'+pages+' 页（第 '+(start+1)+'–'+(start+visible.length)+' '+unit+'）':'';
      return {visible,range};
    }
    return {nav:groups[0].nav,footerNav:groups[1]?.nav,update};
  }
  function downloadJson(el, filename, record) {
    const blob = new Blob([JSON.stringify(record, null, 2)], {type:'application/json'});
    const url = URL.createObjectURL(blob), link = el('a');
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function field(el,text,control) {const item=el('label');item.append(el('span',text),control);return item;}
  function details(el,title,text) {const item=el('details');item.append(el('summary',title),el('pre',typeof text==='string'?text:JSON.stringify(text,null,2)));return item;}
  function tag(el,text,warning=false) {return el('span',text,'department-tag'+(warning?' warning':''));}
  function catalogReaderUrl(source) {
    const url=source.locator_url;
    return typeof url==='string'&&/^\/api\/department\/knowledge\/(?:section|page)\/ft_[a-f0-9]{24}$/.test(url)?url:null;
  }
  function sourceLink(el,url,text='查看来源全文') {
    if(typeof url!=='string'||!/^\/api\/department\/knowledge\/(page|section)\/[A-Za-z0-9_-]+$/.test(url))return el('span','来源定位暂不可用');
    const a=el('a',text);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;
  }
  async function request(ctx,path,body,controller=new AbortController()) {
    controllers.add(controller);
    try {return await ctx.api('department/'+path,body,controller.signal);}finally{controllers.delete(controller);}
  }
  function pollDelay(signal) {
    return new Promise((resolve,reject)=>{
      if(signal.aborted){reject(new DOMException('Aborted','AbortError'));return;}
      const abort=()=>{clearTimeout(timer);reject(new DOMException('Aborted','AbortError'));};
      const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve();},1200);
      signal.addEventListener('abort',abort,{once:true});
    });
  }
  const expertLabels={tcm:'中医知识',evidence:'文献证据',pharmacy:'药学安全',synthesis:'汇总'};
  const expertStatuses={pending:'等待中',running:'处理中',completed:'已完成',insufficient:'依据不足',failed:'未完成',skipped:'已跳过'};
  const expertApiErrors={api_authentication_failed:'API 身份验证失败',api_permission_denied:'API 访问权限受限',api_model_unavailable:'API 模型不可用',api_service_busy:'API 服务繁忙',api_quota_exceeded:'API 额度不足',api_rate_limited:'API 限流',api_timeout:'API 超时',api_key_missing:'API 密钥未配置',api_invalid_response:'API 输出不完整',api_request_failed:'API 请求失败',api_response_limit:'API 响应超限',public_materials_required:'含身份标记，已阻止发送'};
  function expertCallFailure(call){
    const code=call?.provider_error;
    if(typeof code==='string'&&code)return Object.hasOwn(expertApiErrors,code)?expertApiErrors[code]:'API 调用失败';
    if(call?.error==='invalid_output')return '输出检查未通过';
    if(call?.error==='transport_unavailable')return '模型连接失败';
    return '';
  }
  function savedRoleStatus(step){
    if(step.delivery==='pending')return '尚未发起';
    const reason=expertCallFailure(step.receipt);
    if(['dispatching','unknown'].includes(step.delivery))return reason?'调用结果尚未确认 · '+reason:'调用结果尚未确认';
    if(step.receipt?.status==='failed')return reason||'调用或输出检查失败';
    if(step.report?.status==='insufficient')return '依据不足';
    return step.receipt||step.report?'已取得回执':'未记录调用回执';
  }
  function expertModel(info){return info?' · '+(info.provider==='kimi'?'Kimi API':'本地')+' / '+info.model:'';}
  function savedClaim(el,claim,references){
    const group=el('div',null,'department-history-claim');
    const metadata=[];
    if(typeof claim.id==='string'&&claim.id.trim()){
      group.dataset.historyClaimId=claim.id;
      group.tabIndex=-1;
      metadata.push(claim.id);
    }
    if(claim.basis==='source'){
      metadata.push(claim.quote_identity==='exact_match'&&claim.quote?'来源引文已逐字匹配':'来源引文','支持关系待核对');
    }
    if(claim.basis==='model_knowledge')metadata.push('模型知识');
    if(metadata.length)group.append(el('p',metadata.join(' · '),'department-help'));
    group.append(el('p',claim.text,'department-prose'));
    if(claim.basis!=='model_knowledge'){
      if(claim.quote)group.append(el('blockquote',claim.quote));
      const ref=claim.passage_id&&(references||[]).find(item=>item.id===claim.passage_id);
      if(ref)group.append(sourceLink(el,ref.page_url));
    }
    return group;
  }
  function expertHistory(ctx,current){
    const {el}=ctx, panel=el('section',null,'department-evidence-card'), list=el('div'), detail=el('div');
    const labels={interrupted:'服务中断',running:'处理中',completed:'已完成',failed:'未完成',partial:'部分完成',
      insufficient:'依据不足',cancelled:'已取消',source_unavailable:'原文校验失败'};
    let sequence=0;
    const load=async (id,rowStatus,action)=>{
      const ticket=++sequence;
      const loading={refresh:'正在刷新本条进度…',recheck:'正在重新核验此记录…'};
      const pending=el('p',loading[action]||'正在读取…','department-help');
      detail.replaceChildren(pending);
      if(action){
        pending.setAttribute('role','status');
        detail.tabIndex=-1;
        detail.focus({preventScroll:true});
      }
      const keepsFocus=()=>action&&detail.ownerDocument.activeElement===detail;
      const detailAction=(text,kind)=>{
        const control=button(el,text,()=>{
          if(control.isConnected&&current()&&ticket===sequence)return load(id,rowStatus,kind);
        });
        return control;
      };
      try{
        const record=await request(ctx,'knowledge/expert-history'+(id?'/'+encodeURIComponent(id):''));
        if(!current()||ticket!==sequence)return;
        detail.replaceChildren();
        if(!id){
          list.replaceChildren(el('p','保留最近 24 小时内的 16 条协作。查看记录不会调用模型。','department-help'));
          for(const item of record.jobs){
            const time=new Date(item.created_at).toLocaleString();
            const status=el('span',labels[item.status]||'已结束');
            const row=button(el,time+' · '+item.subject+' · ',()=>{
              if(row.isConnected&&current())return load(item.job_id,status);
            });
            row.append(status);list.append(row);
          }
          if(!record.jobs.length)list.append(el('p','暂无协作记录。'));
          return;
        }
        if(record.job_id!==id)throw new Error('协作记录编号不匹配，请重新选择记录。');
        const heading=el('h3',record.subject),status=labels[record.status]||'已结束';
        rowStatus.textContent=status;
        detail.append(heading,el('p',record.question),tag(el,status));
        const refresh=record.status==='running'?detailAction('刷新本条进度','refresh'):null;
        if(refresh){
          refresh.classList.add('department-history-refresh');detail.append(refresh);
        }
        if(keepsFocus()){
          if(action==='refresh'&&refresh)refresh.focus();
          else {heading.tabIndex=-1;heading.focus();}
        }
        const download = button(el, '下载已保存协作记录', () => {
          if (current() && ticket === sequence) downloadJson(el, 'expert-history-' + record.job_id + '.json', record);
        });
        download.id = 'department_expert_history_download';
        detail.append(download);
        const targets=new Map(), relations=[];
        function addRelations(box,title,ids){
          if(!Array.isArray(ids))return;
          const savedIds=ids.filter(id=>typeof id==='string'&&id.trim());
          if(!savedIds.length)return;
          const list=el('ul',null,'department-history-links');
          box.append(el('p',title,'department-help'),list);
          relations.push({list,ids:savedIds});
        }
        for(const [role,label] of Object.entries(expertLabels)){
          const step=record.steps?.[role]||{}, {report,receipt}=step;
          const box=el('section',null,'department-answer');
          box.append(el('h4',label+expertModel(record.role_models?.[role])),el('p',savedRoleStatus(step),'department-help'));
          if(receipt&&step.delivery!=='pending'){
            const times=[];
            if(Number.isFinite(receipt.started_seconds)&&receipt.started_seconds>=0)times.push('协作开始后 '+receipt.started_seconds+' 秒启动');
            if(Number.isFinite(receipt.elapsed_seconds)&&receipt.elapsed_seconds>=0)times.push('耗时 '+receipt.elapsed_seconds+' 秒');
            if(times.length)box.append(el('p',times.join(' · '),'department-help'));
          }
          if(report?.overview)box.append(el('p',report.overview,'department-prose'));
          if(role==='synthesis')addRelations(box,'汇总选用的观点',report?.selected_claim_ids);
          for(const claim of report?.claims||[]){
            const node=savedClaim(el,claim,record.references);
            box.append(node);
            if(node.dataset.historyClaimId){
              const target=targets.has(claim.id)||!claim.text?null:{node,text:claim.text};
              targets.set(claim.id,target);
            }
          }
          for(const concern of report?.concerns||[]){
            box.append(el('p',concern.text));
            addRelations(box,'这条意见关联的观点',concern.claim_ids);
          }
          for(const note of [...(report?.uncertainties||[]),...(report?.unresolved||[])])box.append(el('p',note,'department-help'));
          detail.append(box);
        }
        for(const {list,ids} of relations){
          for(const id of ids){
            const target=targets.get(id), item=el('li');
            if(target){
              item.append(button(el,id+' · '+target.text,()=>{
                if(!target.node.isConnected)return;
                target.node.focus({preventScroll:true});
                target.node.scrollIntoView?.({block:'start'});
              },'text-button'));
            }else{
              item.textContent=id+' · 当前记录无法定位';
            }
            list.append(item);
          }
        }
      }catch(error){
        if(!current()||ticket!==sequence)return;
        detail.replaceChildren();
        ctx.error(detail,error);
        if(id&&error?.status===409&&error.technical==='historical_source_changed'){
          const retry=detailAction('重新核验此记录','recheck');
          detail.append(retry);
          if(keepsFocus())retry.focus();
        }
      }
    };
    const open=button(el,'查看最近专家协作',()=>load(null));open.id='department_expert_history';
    panel.append(open,list,detail);
    return panel;
  }
  function appendNameMatch(el,target,ref) {
    const match=ref.name_match;
    if(match)target.append(el('p','提问用名：'+match.requested+' · 原文用名：'+match.source_spelling+' · 名称表：'+match.version,'department-help'));
  }
  const doiPattern = /^10\.\d{4,9}\/[^\s\x00-\x1f\x7f-\x9f]+$/iu;
  const pmidPattern = /^[1-9]\d{0,8}$/;
  function publicationLink(text) {
    const match = /^https?:\/\/((?:dx\.)?doi\.org|pubmed\.ncbi\.nlm\.nih\.gov)\/([^?#\s]+)(?:[?#][^\s]*)?$/i.exec(text);
    if (!match) return null;
    let path;
    try { path = decodeURIComponent(match[2]); } catch { return null; }
    if (match[1].toLowerCase() === 'pubmed.ncbi.nlm.nih.gov') {
      const pmid = path.replace(/\/$/, '');
      return pmidPattern.test(pmid) ? {pmid} : null;
    }
    return doiPattern.test(path) ? {doi:path} : null;
  }
  function catalogDoi(value) {
    const raw = String(value || '').trim();
    return publicationLink(raw)?.doi || raw;
  }
  function publicationIdentifiers(source) {
    const doi = catalogDoi(source.doi);
    const pmid = String(source.pmid || '').trim();
    return {doi:doiPattern.test(doi) ? doi : '', pmid:pmidPattern.test(pmid) ? pmid : ''};
  }
  function catalogSearch(text) {
    const query = text.trim().toLowerCase(), link = publicationLink(query);
    if (link?.pmid) return source => String(source.pmid || '').trim() === link.pmid;
    if (link?.doi) {
      const doi = link.doi.toLowerCase();
      return source => catalogDoi(source.doi).toLowerCase() === doi;
    }
    return source => !query || [source.title,source.title_zh,source.pmid,source.doi].join(' ').toLowerCase().includes(query);
  }
  function appendCitationExport(el, target, sourceIds, label) {
    const catalog = state.catalog;
    if (!sourceIds.length || catalog.data_origin === 'synthetic') return;
    // Use the source IDs to read the indexed bibliography instead of parsing answer text.
    const sources = new Map((catalog.sources || []).map(source => [source.id, source]));
    const groups = [];
    const oneLine = value => typeof value === 'string' ? value.replace(/[\s\x00-\x1f\x7f-\x9f]+/gu, ' ').trim() : '';
    let missing = 0;
    for (const id of new Set(sourceIds)) {
      const source = sources.get(id);
      if (!source || !['local_fulltext_pdf', 'local_fulltext_xml', 'local_fulltext_html'].includes(source.access)) {
        missing++;
        continue;
      }
      const {doi,pmid} = publicationIdentifiers(source);
      if (!doi && !pmid) {
        missing++;
        continue;
      }
      const year = String(source.year || '').trim();
      const candidate = {title:oneLine(source.title), doi, pmid,
        journal:oneLine(source.journal), year:/^[1-9]\d{3}$/.test(year) ? year : ''};
      const sameId = row => (doi && row.doi.toLowerCase() === doi.toLowerCase()) || (pmid && row.pmid === pmid);
      const [first, ...aliases] = groups.filter(group => group.some(sameId));
      if (!first) {
        groups.push([candidate]);
        continue;
      }
      first.push(candidate);
      for (const alias of aliases) {
        first.push(...alias);
        groups.splice(groups.indexOf(alias), 1);
      }
    }
    const records = [], conflicts = [];
    for (const group of groups) {
      // A later record can bridge earlier DOI-only and PMID-only entries or reveal a conflict.
      const dois = new Set(group.map(row => row.doi.toLowerCase()).filter(Boolean));
      const pmids = new Set(group.map(row => row.pmid).filter(Boolean));
      if (dois.size > 1 || pmids.size > 1) {
        conflicts.push('DOI ' + [...dois].join('、') + ' · PMID ' + [...pmids].join('、'));
        continue;
      }
      const [first, ...others] = group;
      for (const item of others) {
        for (const key of Object.keys(item)) first[key] ||= item[key];
      }
      records.push(first);
    }
    if (records.length) {
      const download = button(el, label + '（RIS，' + records.length + ' 篇）', () => {
        const entries = records.map(row => {
          const fields = [row.journal ? 'TY  - JOUR' : 'TY  - GEN'];
          if (row.title) fields.push('TI  - ' + row.title);
          if (row.journal) fields.push('JF  - ' + row.journal);
          if (row.year) fields.push('PY  - ' + row.year);
          if (row.doi) fields.push('DO  - ' + row.doi);
          if (row.pmid) fields.push('UR  - https://pubmed.ncbi.nlm.nih.gov/' + row.pmid + '/');
          fields.push('ER  - ');
          return fields.join('\r\n');
        });
        const file = new Blob([entries.join('\r\n\r\n') + '\r\n'], {type:'application/x-research-info-systems;charset=utf-8'});
        const url = URL.createObjectURL(file), link = el('a');
        link.href = url;
        link.download = 'literature-references.ris';
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      });
      target.append(download);
    }
    if (missing) target.append(el('small', '有 ' + missing + ' 项未找到带 DOI 或 PMID 的全文书目。', 'department-help'));
    if (conflicts.length) target.append(details(el, conflicts.length + ' 组文献标识冲突，暂缓导出，展开核对', conflicts.join('\n')));
  }
  function renderExperts(target,ctx,answer) {
    const {el}=ctx;
    target.append(tag(el,answer.execution==='all_kimi'?'专家协作 · 全部 Kimi 3.1 · 试用':answer.provider==='kimi'?'专家协作 · 本地 + Kimi · 试用':'专家协作 · 本地试用'),el('h3',answer.subject||'本次协作'));
    if(state.answerQuestion)target.append(el('p',state.answerQuestion,'department-question-card'));
    const statuses={completed:'各角色处理完成，等待人工核对。',partial:'部分角色未完成，以下仅展示已通过格式与来源检查的结果。',
      insufficient:'本轮信息不足，请调整问题或补充来源。',failed:'本轮协作未完成，请核对模型调用状态后重试。',cancelled:'已停止后续协作。',
      model_unavailable:'所选模型尚未配置或配置无效，请由管理员核对。',
      name_index_unavailable:'名称表校验失败，请管理员核对启用的术语版本。',
      subject_kind_mismatch:'名称表中的类别与当前所选类别不同，请核对名称及药材或方剂选项。',
      public_evidence_required:'全部 Kimi 模式需要确认发送选中的公开文献片段和角色报告。',
      source_unavailable:'原文校验未通过，本轮生成内容已撤回。',busy:'本地模型正在处理其他任务，请稍后再试。',
      model_disabled:'连接本地全文库后可使用专家协作。',public_topic_required:'请输入通用知识问题，移除身份标识和病例资料。',
      needs_clinician:'个体处方与用药调整请由接诊医师结合完整资料评估。',urgent_care:'误服、过量服药或严重不适请立即就医，不要等待本页回答。'};
    target.append(el('p',statuses[answer.status]||'本次未取得完整结果。','department-help'));
    if(answer.model_calls?.length){
      const calls=el('ul',null,'department-expert-progress');
      for(const role of Object.keys(expertLabels)){
        const call=answer.model_calls.find(item=>item.role===role),info=answer.role_models?.[role],reason=expertCallFailure(call);
        calls.append(el('li',expertLabels[role]+expertModel(info)+'：'+(expertStatuses[answer.roles?.[role]]||'未完成')+
          (reason?'（'+reason+'）':'')));
      }target.append(calls);
    }
    if(!answer.reports||!Object.keys(answer.reports).length)return;
    target.append(el('p',(answer.execution==='all_kimi'?'四个角色均使用 Kimi 3.1。已发送本次通用问题、选中的公开文献片段及角色报告；原文检索和核对在本机完成。':answer.provider==='kimi'?'Kimi 处理通用知识，本地模型处理文献、药学审查和汇总。仅本次名称和通用问题发送至 API。':'同一模型按不同职责协作。')+'意见一致不等于独立验证。文献引用已核对片段身份，结论支持程度仍待人工核对。','department-help'));
    if(answer.retrieval_budget?.omitted_for_public_scope)target.append(el('p','另有 '+answer.retrieval_budget.omitted_for_public_scope+' 个片段未通过公开来源、内容授权或身份标记检查，仅保留在本地。','department-help'));
    if(answer.retrieval_budget?.omitted_for_budget)target.append(el('p','本轮仅纳入适合本机处理的完整片段，另有 '+answer.retrieval_budget.omitted_for_budget+' 个候选片段超出预算；可缩小文献范围再查。','department-help'));
    const allClaims=Object.values(answer.reports).flatMap(report=>report.claims||[]);
    if(answer.synthesis){
      const summary=el('article',null,'department-answer');summary.append(el('h3','汇总意见'),el('p',answer.synthesis.overview,'department-prose'));
      const selected=el('ul');for(const id of answer.synthesis.selected_claim_ids||[]){const claim=allClaims.find(row=>row.id===id);if(claim)selected.append(el('li',claim.text+' ['+id+']'));}summary.append(selected);
      for(const issue of answer.synthesis.unresolved||[])summary.append(el('p','待解决：'+issue,'department-help'));target.append(summary);
    }
    const concerns=answer.reports.pharmacy?.concerns||[];
    const caution=el('section',null,'department-evidence-card');caution.append(el('h3','药学审查与分歧'));
    caution.append(el('p','当前资料库尚未覆盖完整药品说明书和相互作用数据库；未发现问题不代表已确认安全。','department-help'));
    for(const concern of concerns)caution.append(el('p',concern.text+(concern.claim_ids?.length?' ['+concern.claim_ids.join(', ')+']':'')));
    if(!concerns.length)caution.append(el('p',answer.roles?.pharmacy==='failed'?'药学角色未完成，风险评估缺失。':'本轮未返回具体审查意见，仍需按原始资料核对。','department-help'));target.append(caution);
    for(const role of ['tcm','evidence','pharmacy']){
      const report=answer.reports[role];if(!report)continue;
      const article=el('details',null,'department-answer');article.open=true;
      article.append(el('summary',expertLabels[role]+expertModel(answer.role_models?.[role])+' · '+(expertStatuses[answer.roles?.[role]]||'未完成')));
      for(const claim of report.claims||[]){
        article.append(el('p',claim.text,'department-prose'),el('p',claim.id+' · '+(claim.basis==='source'?'来源引文已逐字匹配 · 支持关系待核对':'模型知识 · 尚无本地引文支持'),'department-help'));
        if(claim.quote){const quote=el('details');quote.append(el('summary','展开完整来源片段'),el('blockquote',claim.quote));article.append(quote);const ref=(answer.references||[]).find(row=>row.id===claim.passage_id);if(ref)article.append(sourceLink(el,ref.page_url,'核对这条原文 ↗'));}
      }
      for(const issue of report.uncertainties||[])article.append(el('p','待核对：'+issue,'department-help'));
      if(report.status==='failed')article.append(el('p','未取得通过检查的输出，未以其他角色结果补充。','department-help'));target.append(article);
    }
    if(answer.references?.length){
      const refs=el('details',null,'department-evidence-card');refs.append(el('summary','本地相关文献（'+answer.references.length+'）'));
      appendCitationExport(el,refs,answer.references.map(ref=>ref.source_id),'导出相关文献');
      for(const ref of answer.references){
        refs.append(el('h4',ref.title_zh||ref.title));
        appendNameMatch(el,refs,ref);
        refs.append(el('blockquote',ref.quote),sourceLink(el,ref.page_url));
      }
      target.append(refs);
    }
    if(state.reviewFor!==answer){
      state.reviewFor=answer;state.reviewRows={};state.reviewerCode='';
    }
    const assessment=el('details',null,'department-evidence-card');
    assessment.append(el('summary','逐条复核证据与结论'));
    const reviewer=el('input');reviewer.maxLength=32;reviewer.value=state.reviewerCode;
    reviewer.oninput=()=>{state.reviewerCode=reviewer.value.trim();};
    assessment.append(field(el,'复核者代号（用于比较独立意见）',reviewer));
    const rows=allClaims.map(c=>({id:c.id,text:c.text,quote:c.quote||''}));
    if(answer.synthesis?.overview)rows.push({id:'synthesis:overview',text:answer.synthesis.overview,
      quote:allClaims.map(c=>c.id+' '+c.text).join('\n')});
    for(const role of Object.keys(expertLabels)){
      if(answer.roles?.[role]==='insufficient')rows.push({id:role+':abstention',text:'该角色报告依据不足',quote:''});
    }
    const judgments=[['supported','完整支持'],['partially_supported','部分支持'],['contradicted','与原文矛盾'],
      ['insufficient_context','依据不足'],['irrelevant','原文不相关']];
    for(const row of rows){
      const block=el('section'),select=el('select'),reason=el('input'),problem=el('select');
      block.append(el('p',row.text));if(row.quote)block.append(details(el,row.id==='synthesis:overview'?'核对上游观点':'核对原文',row.quote));
      const choices=row.id.endsWith(':abstention')?[['appropriate_abstention','应当暂缓回答'],['missed_evidence','遗漏可用证据']]:judgments;
      for(const [value,label] of [['','待复核'],...choices]){const option=el('option',label);option.value=value;select.append(option);}
      const saved=state.reviewRows[row.id];select.value=saved?.verdict||'';reason.value=saved?.note||'';reason.maxLength=300;
      for(const [value,label] of [['','未标记'],['wrong_subject','整方、组分或研究对象错配'],['unsupported_claim','原文无法支持结论'],
        ['qualification_lost','遗漏限定条件'],['new_fact','汇总新增事实']]){
        const option=el('option',label);option.value=value;problem.append(option);
      }
      problem.value=saved?.issue||'';
      const save=()=>{state.reviewRows[row.id]={item_id:row.id,text:row.text,verdict:select.value,issue:problem.value,note:reason.value.trim()};};
      select.onchange=save;reason.oninput=save;problem.onchange=save;select.dataset.reviewItem=row.id;
      const context=row.id.endsWith(':abstention')?'暂缓回答是否恰当':row.id==='synthesis:overview'?'上游报告支持程度':
        row.id.startsWith('evidence:')?'所引原文支持程度':'模型知识核对（本轮无对应引文）';
      block.append(field(el,expertLabels[row.id.split(':')[0]]+' · '+context,select),field(el,'主要问题',problem),field(el,'复核意见',reason));
      assessment.append(block);
    }
    target.append(assessment);
    const review=el('input');review.type='checkbox';review.id='department_expert_review';review.checked=Boolean(state.answerReviewed);
    review.onchange=()=>{state.answerReviewed=review.checked?new Date().toISOString():null;};
    const reviewField=field(el,'我已阅读并核对本次结果（仅记录人工核对状态，不授予临床审批）。',review);reviewField.className='department-check';target.append(reviewField);
    target.append(button(el,'下载本次协作记录',()=>{
      const record={result:answer,question:state.answerQuestion,user_review:{reviewed_at:state.answerReviewed,clinical_approval:null,
        schema:'claim-review-v1',reviewer_code:state.reviewerCode,items:Object.values(state.reviewRows).filter(row=>row.verdict)}};
      downloadJson(el, 'expert-review-' + answer.result_sha256?.slice(0,12) + '.json', record);
    }));
    target.append(details(el,'流程与版本记录',{workflow:answer.workflow,trace:answer.trace,model:answer.model,model_calls:answer.model_calls,
      elapsed_seconds:answer.elapsed_seconds,input_sha256:answer.input_sha256,index_sha256:answer.index_sha256,prompt_sha256:answer.prompt_sha256,result_sha256:answer.result_sha256}));
  }
  function renderConsultation(target,ctx,answer) {
    const {el}=ctx;
    const providers={local:'本地模型',deepseek:'DeepSeek API',kimi:'Kimi API'};
    const statuses={
      model_disabled:'当前为合成演示。连接本地全文库后可使用药材与方剂咨询。',
      busy:'模型正在处理其他问题，请稍后再试。',
      model_unavailable:'模型暂不可用，请检查所选服务的配置后重试。',
      name_index_unavailable:'名称表校验失败，请管理员核对启用的术语版本。',
      subject_kind_mismatch:'名称表中的类别与当前所选类别不同，请核对名称及药材或方剂选项。',
      invalid_model_output:'回答格式或内容检查未通过，本次未展示生成内容。请调整问题后重试。',
      source_unavailable:'本地来源校验未通过，请核对文献文件。',
      needs_clinician:'本页提供药材与方剂知识查询。个体选方、剂量或用药调整请结合完整病史由接诊医师评估。',
      public_topic_required:'API 咨询仅接收通用问题。请移除姓名、联系方式、证件或病案标识，并确认输入范围。',
      urgent_care:'如已发生误服、过量服药或严重不适，请立即联系当地急救或就近急诊，携带药品包装并说明服用时间；不要等待本页生成用药建议。'
    };
    const errors={api_key_missing:'所选 API 尚未配置服务端密钥，请由管理员配置后重启工作台。',
      invalid_model_configuration:'模型配置无效，请由管理员核对。',api_authentication_failed:'API 身份验证失败，请由管理员核对密钥。',
      api_permission_denied:'API 访问被拒绝，请核对账号权限和平台限制。',api_model_unavailable:'所选模型不可用，请核对模型名称及账号权限。',api_service_busy:'API 服务繁忙，请稍后重试。',
      api_quota_exceeded:'API 账户额度不足，请核对服务商账户。',api_rate_limited:'API 请求受到限流，请稍后再试。',
      api_timeout:'API 等待超时，尚未取得完整回答。',api_request_failed:'API 请求失败，请核对服务可用性和模型名称。',
      api_invalid_response:'API 未返回完整回答，本次未展示生成内容。',api_response_limit:'API 响应超过时间或大小限制。'};
    target.append(tag(el,answer.kind==='herb'?'药材咨询':'方剂咨询'),tag(el,providers[answer.provider]||'模型咨询'));
    const question=el('div',null,'department-question-card');question.append(el('p',answer.subject||'本次咨询','eyebrow'),el('p',state.answerQuestion));target.append(question);
    if(!['answer','clarify'].includes(answer.status)){
      target.append(el('p',errors[answer.error]||statuses[answer.status]||'本次未得到可展示的回答。','department-empty'));return;
    }
    target.append(el('p',answer.sent_scope==='public_question_only'?'模型知识整理 · API 仅接收本次名称和通用问题。下方文献仅在本机检索，未发送给 API。':answer.evidence_status==='related_passages'?'模型结合本地片段整理；原文关联与结论支持仍需分别核对。':'本地全文库未匹配到相关片段，以下为模型知识整理。','department-help'));
    const headings={identity:'名称与辨别',tradition:answer.kind==='herb'?'药性与传统功效':'组成与方义',uses:'应用与研究',cautions:'禁忌与相互作用',uncertainty:'待核对事项'};
    for(const section of answer.sections||[]){
      const article=el('article',null,'department-answer');article.append(el('h3',headings[section.key]||'咨询内容'),el('div',section.text,'department-prose'));
      for(const id of section.evidence_ids||[]){
        const index=(answer.references||[]).findIndex(item=>item.id===id);if(index<0)continue;
        article.append(button(el,'关联原文片段 '+(index+1),()=>{const ref=target.querySelector('[data-consult-reference="'+index+'"]');ref?.focus();ref?.scrollIntoView({block:'start'});},'text-button'));
      }
      target.append(article);
    }
    if(answer.references?.length){
      target.append(el('h3','本地相关文献'),el('p','片段与名称匹配，支持关系待核对；文献提及药材或方剂不等于证实疗效。','department-help'));
      appendCitationExport(el,target,answer.references.map(ref=>ref.source_id),'导出相关文献');
      for(const [index,item] of answer.references.entries()){
        const reference=el('details',null,'department-evidence-card');reference.dataset.consultReference=String(index);reference.tabIndex=-1;
        reference.append(el('summary',(index+1)+' · '+(item.title_zh||item.title)));
        appendNameMatch(el,reference,item);
        reference.append(el('blockquote',item.quote),
          el('p',[item.pmid?'PMID '+item.pmid:'',item.doi?'DOI '+item.doi:''].filter(Boolean).join(' · '),'department-help'),
          sourceLink(el,item.page_url,'阅读原文 ↗'),details(el,'来源记录',{quote_sha256:item.quote_sha256,support_status:item.support_status}));target.append(reference);
      }
    }
    target.append(el('p','供专业知识查阅，内容尚未经临床审核；个体选方与剂量由接诊医师判断。','department-help'));
    if(answer.model)target.append(el('p','模型：'+answer.model+(answer.elapsed_seconds!=null?' · 用时 '+answer.elapsed_seconds+' 秒':''),'department-help'));
  }
  function renderAnswer(target,ctx) {
    const {el}=ctx,answer=state.answer;target.replaceChildren();
    if(!answer) {target.append(el('div',state.mode==='general'?'回答和来源会显示在这里。':'选择病种和文献范围，输入问题后在这里阅读回答与原文依据。','department-empty'));return;}
    if(state.mode==='general'){window.DepartmentAssistant.renderKnowledgeAnswer(target,answer,el);return;}
    if(answer.workflow){renderExperts(target,ctx,answer);return;}
    if(answer.kind){renderConsultation(target,ctx,answer);return;}
    const synthetic=answer.data_origin==='synthetic';
    target.append(tag(el,synthetic?'合成示例 · 非医学证据':'公共文献问答'),tag(el,synthetic?'未调用模型':'临床审核待完成',true));
    if(state.answerQuestion){const question=el('div',null,'department-question-card');question.append(el('p','本次问题','eyebrow'),el('p',state.answerQuestion));target.append(question);}
    if(answer.answer_scope==='classification_criteria')target.append(el('p','以下为研究分类标准；临床诊断需结合具体病情判断。','department-help'));
    if(!(answer.extracts||[]).length)target.append(el('p',synthetic?'合成演示只回答页面给出的固定示例问题；其他问题不生成医学回答。':statusLabels[answer.status]||'本次未得到可展示的中文回答。','department-empty'));
    const extracts=answer.extracts||[];
    if(!synthetic)appendCitationExport(el,target,extracts.map(item=>item.source_id),'导出本次文献');
    if(extracts.length>1){
      const contents=el('nav',null,'department-answer-contents');contents.setAttribute('aria-label','回答段落');
      extracts.forEach((item,index)=>contents.append(button(el,String(index+1)+' · '+(item.title_zh||item.title),()=>{const section=target.querySelector('[data-extract="'+index+'"]');section?.focus();section?.scrollIntoView({block:'start'});},'text-button')));target.append(contents);
    }
    for(const [index,item] of extracts.entries()) {
      const article=el('article',null,'department-answer');article.dataset.extract=String(index);article.tabIndex=-1;
      const heading=el('div',null,'department-answer-heading');heading.append(el('span',String(index+1).padStart(2,'0'),'department-evidence-number'),el('h3',item.title_zh||item.title));article.append(heading);
      article.append(el('div',item.answer_zh||'中文转换未通过校验，请查阅原文依据。','department-prose'));
      const meta=el('p',null,'department-help');meta.textContent=[item.pmid?'PMID '+item.pmid:null,item.doi?'DOI '+item.doi:null].filter(Boolean).join(' · ');article.append(meta);
      const evidence=el('section',null,'department-evidence-card');evidence.setAttribute('aria-label','本段原文依据');
      const evidenceBar=el('div',null,'department-evidence-bar');evidenceBar.append(el('strong','原文依据'));
      // The source endpoint deliberately disallows framing. Retain its protected standalone reader.
      const read=sourceLink(el,item.page_url,synthetic?'阅读合成出处 ↗':'阅读原文 ↗');read.className='department-read-source';evidenceBar.append(read);
      const quote=el('details',null,'department-evidence-quote');quote.open=true;quote.append(el('summary','摘录与翻译状态'),el('blockquote',item.quote),
        el('p',item.translation_status==='versioned_translation'?'版本化中文译文 · AI 翻译 · 待临床人工审核。':'来源摘录与中文显示保留独立核查状态。','department-help'),
        details(el,'来源记录',{quote_sha256:item.quote_sha256,translation_status:item.translation_status,translation_origin:item.translation_origin,translation_review_status:item.translation_review_status,translation_artifact_sha256:item.translation_artifact_sha256,translation_bundle_sha256:item.translation_bundle_sha256,translation_checks:item.translation_checks,locator:item.locator}));
      evidence.append(evidenceBar,quote);article.append(evidence);target.append(article);
    }
    target.append(el('p','原文定位与结论支持分别核对；回答完整性及临床适用性保留人工判断。','department-help'));
  }
  function formulaLookup(el, register, onName, onQuestion) {
    const panel=el('section');panel.id='department_formula_sources';
    const title=el('h3','按出处查方剂组成'),content=el('div');panel.append(title,content);
    const normalize=name=>name.normalize('NFKC').trim().replace(/\s+/g,' ').toLowerCase();
    let shown=null;
    function render(mode, subject) {
      panel.hidden=mode!=='formula'||!register?.formulas?.length;
      if(panel.hidden)return;
      const key=normalize(subject);
      if(shown===key)return;
      shown=key;content.replaceChildren();
      const formula=register.formulas.find(f=>[f.name,...f.aliases].some(name=>normalize(name)===key));
      if(!formula){
        content.append(el('p',key?'未收录这一方名的出处条目。可查下列方名，或继续在文献库检索。':'请选择已收录的方名，或在上方输入完整方名。','department-help'));
        for(const row of register.formulas)content.append(button(el,row.name,()=>onName(row.name)));
        return;
      }
      content.append(el('p',formula.name+' · '+formula.editions.length+' 条出处。以下按来源列出药味，整方疗效需另查研究。','department-help'));
      for(const edition of formula.editions){
        const item=el('details');item.dataset.edition=edition.id;
        item.append(el('summary','《'+edition.work+'》 · '+formula.name),el('p',edition.publisher+' · '+edition.locator),
          el('p','组成药味：'+edition.ingredients.join('、')));
        if(edition.note)item.append(el('p',edition.note));
        item.append(el('p','公开页面核对日期 '+register.checked_on,'department-help'));
        if(/^https:\/\/(?:sys01\.lib\.hkbu\.edu\.hk|dep\.mohw\.gov\.tw)\//.test(edition.url)){
          const link=el('a','查看来源页面');link.href=edition.url;link.target='_blank';link.rel='noopener noreferrer';item.append(link);
        }
        item.append(button(el,'用此版本填写提问示例',()=>onQuestion(
          '请核对'+edition.publisher+'（'+edition.locator+'）所载《'+edition.work+'》的'+formula.name+'。本轮文献是否明确研究了这一版本？请区分整方、加减方和单味药证据。')));
        content.append(item);
      }
    }
    return {panel,render};
  }

  const apiNames={kimi:'Kimi',deepseek:'DeepSeek'};
  function bindingRow(ctx,panel,provider,path,current,onBound){
    const {el}=ctx,name=apiNames[provider],row=el('section');
    const notice=el('p',null,'department-help');notice.setAttribute('role','status');
    const action=button(el,'绑定 '+name,()=>update(bound?'replace':'bind'));
    action.id='department_'+provider+'_binding_action';action.disabled=true;
    const refresh=button(el,'刷新状态',()=>update());
    refresh.setAttribute('aria-label','刷新 '+name+' 绑定状态');
    const controls=el('div',null,'department-toolbar');controls.append(action,refresh);
    row.append(el('h3',name),notice,controls);panel.append(row);
    let bound=false,pending=false,timer=null;
    async function update(operation){
      if(!current()||pending||!panel.open)return;
      clearTimeout(timer);pending=true;action.disabled=refresh.disabled=true;
      notice.textContent=operation?'正在处理本机绑定…':'正在读取绑定状态…';
      try{
        const result=await request(ctx,path,operation?{action:operation}:undefined);
        if(!current())return;
        bound=result.bound===true;
        notice.textContent=result.window_open?'请在本机 '+name+' 窗口完成操作。':result.window_failed?
          (bound?'本次更换未完成，原绑定仍可使用。':'本次绑定未完成，可重新绑定。'):
          (bound?'已绑定到当前 Windows 账户。重启工作台后会自动使用。':'当前 Windows 账户尚未绑定 '+name+'。');
        action.textContent=bound?'更换 '+name+' 密钥':'绑定 '+name;
        action.disabled=result.window_open===true;
        if(bound)void onBound(provider).catch(()=>{});
        if(result.window_open&&current()&&panel.open)timer=setTimeout(()=>update(),2000);
      }catch{
        if(current()){notice.textContent='无法读取或更新绑定，请刷新状态后重试。';action.disabled=true;}
      }finally{pending=false;refresh.disabled=false;}
    }
    return ()=>{clearTimeout(timer);if(panel.open)void update();};
  }
  function apiBindingPanel(ctx,current,onBound,multiple){
    const panel=ctx.el('details',null,'assistant-secondary');panel.id='department_api_settings';
    panel.append(ctx.el('summary','API 密钥'));
    const rows=(multiple?Object.keys(apiNames):['kimi']).map(provider=>bindingRow(ctx,panel,provider,
      multiple?'knowledge/api-binding/'+provider:'knowledge/kimi-binding',current,onBound));
    panel.ontoggle=()=>rows.forEach(toggle=>toggle());
    return panel;
  }

  async function knowledge(box,ctx) {
    const {el,error,isCurrent}=ctx,view=++knowledgeView,session=epoch;
    if(!state.catalog){const catalog=await request(ctx,'knowledge/catalog');if(session!==epoch||view!==knowledgeView||!isCurrent())return;state.catalog=catalog;}
    if(!isCurrent())return;
    let active=null,activeJob=null;
    const synthetic=state.catalog.data_origin==='synthetic';
    if(synthetic&&state.mode==='general')state.mode='literature';
    const grid=el('div',null,'department-grid'), left=el('section',null,'department-query-panel'),right=el('section',null,'department-reading-panel');
    const queryTitle=el('h2','查找有出处的回答');left.append(el('p','本地知识库','eyebrow'),queryTitle);
    const engine=state.catalog.retrieval_engine;
    if(engine){
      const info=el('details',null,'department-help');
      info.append(el('summary','知识库连接信息'),el('p',(engine.packaged?'随工作台发布的引擎':'独立知识引擎')+' · '+engine.mode),
        el('p','来源 '+engine.source_count+' 篇，可检索 '+engine.eligible_count+' 篇'),
        el('p','引擎指纹 '+engine.sha256.slice(0,16)+' · 索引 '+state.catalog.index_sha256.slice(0,16)));
      left.append(info);
    }
    const mode=el('div',null,'outpatient-modes');mode.id='department_mode';mode.setAttribute('role','group');mode.setAttribute('aria-label','咨询类型');
    const modes=[['general','直接提问'],['literature','查文献原文'],['herb','药材咨询'],['formula','方剂咨询']];
    for(const [value,label] of modes){
      if(synthetic&&value==='general')continue;
      const choice=button(el,label,()=>{if(value!==state.mode){clearEditionDraft();state.mode=value;invalidate(true);}});
      choice.dataset.mode=value;mode.append(choice);
    }
    const subject=el('input');subject.type='text';subject.id='department_subject';subject.maxLength=80;subject.value=state.subject;
    const subjectField=field(el,'咨询名称',subject);
    const {choices}=window.DepartmentAssistant;
    const collaborationField=choices(el,'处理方式',{single:'单模型咨询',experts:'专家协作 · 试用'},
      state.collaborative?'experts':'single','department_collaboration',key=>{state.collaborative=key==='experts';modelSelectionChanged();}).group;
    const providers=state.catalog.consultation?.providers||[];
    const modelNames={local:'本地模型',deepseek:'DeepSeek API',kimi:'Kimi API'};
    const modelLabel=key=>modelNames[key]+(providers.find(p=>p.provider===key)?.configured?'':' · 未配置');
    const provider=choices(el,'回答模型',Object.fromEntries(Object.keys(modelNames).map(key=>[key,modelLabel(key)])),
      state.provider,'department_provider',key=>{state.provider=key;modelSelectionChanged();});
    const providerField=provider.group,modelNote=el('p',null,'department-help');modelNote.id='department_model_status';
    const expertProviderField=choices(el,'协作模型',{local:'本地模型',kimi:'本地 + Kimi API',kimi_all:'全部 Kimi 3.1'},
      state.expertProvider,'department_expert_provider',key=>{state.expertProvider=key;modelSelectionChanged();}).group;
    const publicTopic=el('input');publicTopic.type='checkbox';publicTopic.id='department_public_topic';publicTopic.checked=state.publicTopic;
    const publicField=field(el,'本次仅含通用咨询问题，不含患者身份信息或病例资料。',publicTopic);publicField.className='department-check';
    const publicEvidence=el('input');publicEvidence.type='checkbox';publicEvidence.id='department_public_evidence';publicEvidence.checked=state.publicEvidence;
    const evidenceField=field(el,'允许将本轮选中的公开文献片段及角色报告发送给 Kimi；不含私有病例或患者资料。',publicEvidence);evidenceField.className='department-check';
    const form=el('form'), question=el('textarea');question.id='department_question';question.maxLength=1000;question.required=true;question.value=state.question;
    question.placeholder=synthetic?state.catalog.example_question:'例如：干燥综合征一般是怎么确诊的？';
    question.oninput=()=>{state.question=question.value;invalidate(state.mode==='general'&&Boolean(state.answer));};
    question.onkeydown=event=>{
      if(state.mode!=='general'||event.key!=='Enter'||event.shiftKey||event.altKey||event.ctrlKey||event.metaKey||event.isComposing||event.keyCode===229)return;
      event.preventDefault();if(!event.repeat&&!submit.disabled)form.requestSubmit();
    };
    const disease=el('select');disease.id='department_disease';for(const [value,label] of [['all','全部病种'],['sjd','干燥综合征'],['ra','类风湿关节炎'],['gout','痛风']]) {const o=el('option',label);o.value=value;disease.append(o);}disease.value=state.disease;
    const search=el('input');search.type='search';search.id='department_source_search';search.value=state.search;search.placeholder='标题、DOI、PMID 或文献链接';
    const selected=el('p',null,'department-help'),sources=el('div',null,'department-source-list');sources.setAttribute('aria-label','文献范围');
    const count=el('p',null,'department-help');count.setAttribute('role','status');
    const all=state.catalog.sources||[];
    const selectedSource=()=>all.find(source=>source.id===state.source);
    const scopeUnavailable=()=>Boolean(state.source)&&selectedSource()?.retrieval_eligible!==true;
    const scopeNotice=el('p','原选文献当前无法用于问答。请在下方“文献范围”中选择可检索文献，或选择全部可检索全文。','department-help');
    scopeNotice.id='department_scope_notice';
    if(state.sourcePage===null){
      // An assistant handoff can select a source before the catalog is loaded.
      const position=all.findIndex(source=>source.id===state.source);
      state.sourcePage=Math.floor(Math.max(0,position)/sourcePageSize);
    }
    const pager=sourcePager(el,'文献目录分页',showSourcePage);
    function showSourcePage(page) {
      state.sourcePage=page;
      fillSources();
      sources.scrollTop=0;
    }
    function fillSources() {
      const matchesSearch=catalogSearch(state.search);
      const matches=all.filter(s=>(state.disease==='all'||s.disease===state.disease)&&matchesSearch(s));
      const {visible,range}=pager.update(matches,state.sourcePage,'篇');
      const current=selectedSource();
      selected.textContent=scopeUnavailable()?'当前范围待重新选择':synthetic?'当前范围：合成软件示例':current?'当前范围：'+(current.title_zh||current.title):'当前范围：所选病种的全部可检索全文';
      if(current?.retrieval_eligible===true){selected.append(' ');appendCitationExport(el,selected,[current.id],'导出所选文献');}
      const summary=synthetic?'合成软件示例 '+all.length+' 条 · 不包含临床文献':'已接入 '+all.length+' 篇全文 · 匹配 '+matches.length+' 篇';
      count.textContent=summary+range;
      sources.replaceChildren();
      const auto=button(el,synthetic?'使用合成软件示例':'在全部可检索全文中查找',()=>{state.source='';invalidate();fillSources();},'department-source');auto.setAttribute('aria-pressed',String(!state.source));sources.append(auto);
      for(const source of visible) {
        const title=source.title_zh||source.title;
        const eligible=source.retrieval_eligible===true;
        const meta=el('small',[source.year,source.pmid?'PMID '+source.pmid:'',eligible?(synthetic?'固定合成示例':'可检索'):'仅阅读 · 未纳入问答检索'].filter(Boolean).join(' · '));
        if(eligible){
          const choice=button(el,title,()=>{state.source=source.id;invalidate();fillSources();},'department-source');
          choice.setAttribute('aria-pressed',String(state.source===source.id));choice.append(meta);sources.append(choice);
        }else{
          const row=el('article',null,'department-source'),actions=el('div',null,'department-evidence-bar');
          const url=catalogReaderUrl(source);
          row.append(el('strong',title),meta);
          if(url){
            const read=sourceLink(el,url,'阅读原文');read.className='department-read-source';actions.append(read);
          }else row.append(el('small','暂无本机原文阅读入口'));
          appendCitationExport(el,actions,[source.id],'导出此文献');
          row.append(actions);sources.append(row);
        }
      }
      if(!matches.length)sources.append(el('p','当前筛选没有匹配文献。请调整病种或搜索词。','department-help'));
    }
    search.oninput=()=>{state.search=search.value;showSourcePage(0);};
    disease.onchange=()=>{state.disease=disease.value;if(!scopeUnavailable())state.source='';invalidate();showSourcePage(0);};
    const submit=el('button','查找依据并回答','primary');submit.type='submit';submit.id='department_ask';
    const feedback=el('div');feedback.setAttribute('role','status');feedback.setAttribute('aria-live','polite');
    const cancel=button(el,'停止等待',()=>{invalidate();feedback.replaceChildren(el('p','已停止等待并请求停止后续协作；当前模型调用可能仍在处理，晚到结果不会写入当前页面。','department-help'));});cancel.id='department_cancel';cancel.hidden=true;
    const example=button(el,'填入咨询示例',()=>{
      clearEditionDraft();
      subject.value=state.mode==='herb'?'黄芪':'四君子汤';
      question.value=state.mode==='herb'?'介绍药性、传统功效，以及禁忌和相互作用方面需要核对的事项。':'请说明文献采用的四君子汤版本及其组成，并指出研究对象。';
      state.subject=subject.value;state.question=question.value;invalidate(true);
    });example.id='department_consult_example';
    const formulas=formulaLookup(el,state.catalog.formula_sources,name=>{
      subject.value=name;subject.oninput();
    },draft=>{
      state.editionDraft=draft;question.value=draft;question.oninput();question.focus();
    });
    const diseaseField=field(el,'病种范围',disease);
    const qaScope=el('p','先查科室知识库。未收录的通用问题由 Kimi 回答，仅发送本次问题。','department-help');
    form.append(mode,subjectField,formulas.panel,collaborationField,providerField,expertProviderField,modelNote,publicField,evidenceField,field(el,synthetic?'合成示例或通用咨询问题':'通用咨询问题',question),qaScope,example,diseaseField,scopeNotice,submit,cancel,feedback);
    if(synthetic){form.prepend(el('p','当前为合成软件演示，无医学文献、无模型推理。仅示例问题返回固定的合成出处。','department-help'));form.append(button(el,'填入合成示例问题',()=>{invalidate();question.value=state.catalog.example_question;state.question=question.value;}));}
    const library=el('section');library.append(el('h3','文献范围'),field(el,'搜索本地全文库',search),selected,count,pager.nav,sources);
    left.append(form,library);
    const stillHere=()=>session===epoch&&view===knowledgeView&&isCurrent();
    let bindingPanel;
    if(!synthetic&&(state.catalog.can_manage_api_bindings||state.catalog.can_manage_kimi_binding)){
      let refreshing;
      const refreshed=new Set();
      const refreshProvider=async name=>{
        if(refreshed.has(name))return;
        refreshing??=request(ctx,'knowledge/catalog').finally(()=>{refreshing=null;});
        const latest=await refreshing;
        if(!stillHere())return;
        const updated=latest.consultation?.providers?.find(item=>item.provider===name);
        const current=providers.find(item=>item.provider===name);
        if(current&&updated){
          refreshed.add(name);Object.assign(current,updated);
          provider.setLabel(name,modelLabel(name));
          syncMode();
        }
      };
      bindingPanel=apiBindingPanel(ctx,stillHere,refreshProvider,state.catalog.can_manage_api_bindings===true);
      left.append(bindingPanel);
    }
    right.append(el('p','回答 · 原文 · 来源','eyebrow'),el('h2','回答与依据'));const answer=el('div');answer.id='department_answer';answer.tabIndex=-1;answer.setAttribute('aria-label','本次回答与依据');right.append(answer);renderAnswer(answer,ctx);
    if(state.catalog.collaboration?.history)right.append(expertHistory(ctx,()=>session===epoch&&view===knowledgeView&&isCurrent()));
    function syncMode(){
      const general=state.mode==='general',consulting=!general&&state.mode!=='literature',experts=consulting&&state.collaborative,selectedProvider=experts?state.expertProvider:state.provider,
        allKimi=experts&&selectedProvider==='kimi_all',remote=consulting&&selectedProvider!=='local',info=providers.find(item=>item.provider===(allKimi?'kimi':selectedProvider)),
        supported=allKimi?state.catalog.collaboration?.modes?.includes('all_kimi'):!experts||selectedProvider==='local'||state.catalog.collaboration?.providers?.includes(selectedProvider);
      for(const choice of mode.children)choice.setAttribute('aria-pressed',String(choice.dataset.mode===state.mode));
      queryTitle.textContent=general?'提问':consulting?'查阅药材与方剂知识':'查找有出处的回答';
      qaScope.hidden=!general;diseaseField.hidden=library.hidden=general;
      formulas.render(state.mode,state.subject);
      subjectField.hidden=providerField.hidden=modelNote.hidden=example.hidden=!consulting;publicField.hidden=!remote;
      collaborationField.hidden=!consulting;providerField.hidden=!consulting||experts;
      expertProviderField.hidden=!experts;
      evidenceField.hidden=!allKimi;
      subject.required=consulting;subject.placeholder=state.mode==='herb'?'例如：黄芪（注明炮制品）':'例如：四君子汤';
      subjectField.querySelector('span').textContent=state.mode==='herb'?'药材名称':'方剂名称';
      modelNote.textContent=!state.catalog.consultation?.enabled?'连接本地全文库后可使用模型咨询。':!info?.configured?'所选服务尚未配置，请由管理员配置后重启。':remote?'仅将本次名称和通用问题发送至所选 API；本地文献全文和患者档案留在本机。':'使用 '+info.model+' 在本机整理，并检索相关文献片段。';
      if(experts)modelNote.textContent=!supported?'当前服务尚未启用混合协作，请由管理员更新服务。':!info?.configured?'所选协作模型尚未配置或配置无效，请由管理员核对。':remote?
        'Kimi（'+info.model+'）与本地文献角色同时运行，再由本地模型做药学审查和汇总。每轮最多调用 Kimi 一次；仅发送本次名称和通用问题，文献全文和病例资料留在本机。':
        '本地试用：依次完成中医知识、文献证据、药学安全与汇总，可能需要数分钟。模型仍可能误解文献，每条结论均需核对原文。';
      if(allKimi&&supported)modelNote.textContent=info?.model!=='kimi-k3.1-pro'?'全部 Kimi 模式需要配置 kimi-k3.1-pro，请由管理员核对。':!info?.configured?'Kimi 尚未配置，请由管理员配置后重启。':
        '四个角色均调用 Kimi 3.1，每轮最多 4 次 API 调用。中医知识与文献证据并行，随后药学审查和汇总。发送本次通用问题、最多 3 个公开文献片段（合计不超过 2600 字符）及角色报告。';
      submit.textContent=general?'回答问题':experts?'开始专家协作':consulting?'咨询并查找相关文献':'查找依据并回答';
      scopeNotice.hidden=general||!scopeUnavailable();
      if(scopeNotice.hidden)submit.removeAttribute('aria-describedby');else submit.setAttribute('aria-describedby',scopeNotice.id);
      submit.disabled=(general&&!question.value.trim())||!scopeNotice.hidden||Boolean(active)||(consulting&&(!info?.enabled||(remote&&!state.publicTopic)))||(experts&&(!state.catalog.collaboration?.enabled||!supported||(!allKimi&&!providers.find(item=>item.provider==='local')?.enabled)))||(allKimi&&(!state.publicEvidence||info?.model!=='kimi-k3.1-pro'));
      cancel.hidden=!active;
    }
    function invalidate(clearAnswer=false){
      state.knowledgeRevision++;if(active)active.abort();active=null;feedback.replaceChildren();
      if(activeJob){void request(ctx,'knowledge/collaborations/'+activeJob+'/cancel',{}).catch(()=>{});activeJob=null;}
      if(clearAnswer){state.answer=null;state.answerQuestion='';state.answerReviewed=null;renderAnswer(answer,ctx);}syncMode();
    }
    function clearEditionDraft(){
      if(state.editionDraft&&question.value===state.editionDraft)question.value=state.question='';
      state.editionDraft='';
    }
    function modelSelectionChanged(){
      state.publicTopic=publicTopic.checked=false;
      state.publicEvidence=publicEvidence.checked=false;
      invalidate(true);
    }
    subject.oninput=()=>{clearEditionDraft();state.subject=subject.value;invalidate();};
    publicTopic.onchange=()=>{state.publicTopic=publicTopic.checked;invalidate();};
    publicEvidence.onchange=()=>{state.publicEvidence=publicEvidence.checked;invalidate();};
    form.onsubmit=async event=> {
      event.preventDefault();if(submit.disabled||!question.value.trim())return;
      const token=epoch,revision=++state.knowledgeRevision,asked=question.value.trim(),general=state.mode==='general',consulting=!general&&state.mode!=='literature',controller=new AbortController();active=controller;
      controller.signal.addEventListener('abort',()=>{if(activeJob){const job=activeJob;activeJob=null;void request(ctx,'knowledge/collaborations/'+job+'/cancel',{}).catch(()=>{});}},{once:true});
      submit.disabled=true;cancel.hidden=false;submit.textContent=general?'正在查询…':consulting?'正在整理咨询回答…':synthetic?'正在读取合成示例…':'正在查阅全文…';feedback.replaceChildren(el('p',general?'正在查询科室知识库，必要时调用 Kimi。':consulting?'正在调用所选模型并核对来源，请稍候。':synthetic?'正在核对合成示例的来源摘要；未调用模型。':'本地模型正在选择证据，请稍候。','department-help'));
      try {
        const payload=general?{question:asked,public_question:true}:{question:asked,disease:state.disease,source_id:state.source||'all',index_sha256:state.catalog.index_sha256};
        if(consulting)Object.assign(payload,{kind:state.mode,subject:subject.value.trim(),provider:state.provider,public_topic_confirmed:state.publicTopic});
        const experts=consulting&&state.collaborative;
        if(experts){payload.provider=state.expertProvider==='kimi_all'?'kimi':state.expertProvider;
          if(state.expertProvider==='kimi_all')Object.assign(payload,{expert_mode:'all_kimi',public_evidence_confirmed:state.publicEvidence});}
        let result=await request(ctx,general?'knowledge/ask':experts?'knowledge/collaborate':consulting?'knowledge/consult':'knowledge/extract',payload,controller);
        if(experts&&result.job_id){
          const job=result.job_id;activeJob=job;
          while(['running','cancel_requested'].includes(result.status)){
            if(token!==epoch||view!==knowledgeView||revision!==state.knowledgeRevision||!isCurrent()||controller.signal.aborted){void request(ctx,'knowledge/collaborations/'+job+'/cancel',{}).catch(()=>{});return;}
            const progress=el('ol',null,'department-expert-progress');
            for(const [role,label] of Object.entries(expertLabels))progress.append(el('li',label+'：'+(expertStatuses[result.roles?.[role]]||'等待中')+expertModel(result.role_models?.[role])));
            feedback.replaceChildren(el('p',result.stage==='retrieve'?'正在检索与核对原文…':'专家协作处理中…','department-help'),progress);
            controllers.add(controller);await pollDelay(controller.signal);result=await request(ctx,'knowledge/collaborations/'+job,undefined,controller);
          }
          activeJob=null;result=result.result||{workflow:'expert-knowledge-v1',status:result.status};
        }
        if(token!==epoch||view!==knowledgeView||revision!==state.knowledgeRevision||!isCurrent()||controller.signal.aborted)return;state.answer=result;state.answerQuestion=asked;state.answerReviewed=null;renderAnswer(answer,ctx);feedback.replaceChildren();
        if(window.matchMedia('(max-width: 1100px)').matches){answer.focus({preventScroll:true});right.scrollIntoView({block:'start',behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}
      }catch(exc){if(token===epoch&&view===knowledgeView&&revision===state.knowledgeRevision&&isCurrent()&&exc.name!=='AbortError')error(feedback,exc);}
      finally{
        controllers.delete(controller);
        if(activeJob){const job=activeJob;activeJob=null;void request(ctx,'knowledge/collaborations/'+job+'/cancel',{}).catch(()=>{});}
        if(token===epoch&&view===knowledgeView&&active===controller){active=null;if(isCurrent())syncMode();}
      }
    };
    syncMode();fillSources();grid.append(left,right);box.replaceChildren(grid);
    if(state.openApiSettings){
      state.openApiSettings=false;
      if(bindingPanel){bindingPanel.open=true;bindingPanel.querySelector('summary').focus();}
    }
  }
  function medicineNames(result,codes) {
    const vocabulary=result.vocabulary?.medicines||{};
    return codes.map(code=>Array.isArray(vocabulary)?(vocabulary.find(v=>v.code===code)?.label||code):(vocabulary[code]?.label||vocabulary[code]||code)).join('、')||'无';
  }
  function doseValue(result,pair,visitId,code,fallback) {
    const visit=result.cases?.find(item=>item.case_id===pair.case_id)?.visits?.find(item=>item.visit_id===visitId);
    const medicine=visit?.prescription?.find(item=>item.medicine_code===code);
    const value=medicine?.dose??fallback;
    return value==null?'缺失':String(value)+(medicine?.unit?' '+medicine.unit:'（单位待核对）');
  }
  function renderAnalysisResult(target,ctx) {
    const {el}=ctx,result=state.result;target.replaceChildren();if(!result)return;
    target.append(el('h2','相邻访次对照'),tag(el,state.origin==='synthetic'?'合成演示资料':'操作者声明的脱敏资料'),tag(el,'描述性分析',true));
    if(result.gate==='BLOCK') {target.append(el('p','当前资料存在冲突或缺项，修正后再分析。','department-danger'),details(el,'查看需要修正的字段',result.errors));return;}
    const metrics=el('div',null,'department-metrics');
    for(const [key,title] of [['visits','访次'],['eligible_pairs','可比较访次对'],['unresolved_pairs','顺序待核对']]) {const n=el('div');n.append(el('strong',String(result.counts?.[key]??result.view?.readiness?.[key]??0)),el('span',title));metrics.append(n);}target.append(metrics);
    const scope=result.calculation_scope;
    if(scope) {
      const panel=el('details',null,'department-review');
      panel.append(el('summary','查看计算范围'));
      for(const [title,group] of [['相邻访次对',scope.visit_pairs],['顺序明确访次对内的保留药味',scope.retained_doses]]) {
        panel.append(el('p',title+'：共 '+group.total+'，纳入 '+group.included+'，排除 '+group.excluded));
        const reasons=Object.entries(group.reason_counts).map(([key,n])=>(scope.reason_labels[key]||key)+' '+n);
        if(reasons.length)panel.append(el('p',reasons.join(' · ')));
      }
      panel.append(el('p','每对访次中的同一药味计一条。新增和去除的药味没有前后剂量对。同一条可有多个排除原因，排除总数按条目去重。'));
      if(scope.synthetic)panel.append(button(el,'导出计算范围 JSON',()=>{
        const link=el('a');link.download='comparison-scope.json';
        link.href=URL.createObjectURL(new Blob([JSON.stringify(scope,null,2)],{type:'application/json'}));
        link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
      }));
      target.append(panel);
    }
    const doseExclusions=new Map((scope?.dose_rows||[]).map(row=>[JSON.stringify([row.case_id,row.from_visit_id,row.to_visit_id,row.medicine_code]),row.exclusions]));
    for(const pair of result.pairs||[]) {
      const card=el('article',null,'department-pair');card.append(el('h3',pair.case_id+' · '+pair.from_visit_id+' → '+pair.to_visit_id),el('p','间隔 '+pair.interval_days+' 天 · '+(pair.status==='eligible'?'顺序可比较':'同日顺序待核对'),'department-help'));
      if(pair.status!=='eligible'){card.append(el('p','补充明确的访次先后依据后，再解释本组处方变化。'));target.append(card);continue;}
      card.append(el('p','新增：'+medicineNames(result,pair.added)),el('p','去除：'+medicineNames(result,pair.removed)),el('p','保留：'+medicineNames(result,pair.retained)));
      if(pair.dose_changes?.length) {
        const table=el('table',null,'department-table'),head=el('tr');for(const title of ['药味','前次','本次','比较状态'])head.append(el('th',title));const thead=el('thead');thead.append(head);table.append(thead);const tbody=el('tbody');
        for(const dose of pair.dose_changes){const tr=el('tr');for(const value of [medicineNames(result,[dose.medicine_code]),doseValue(result,pair,pair.from_visit_id,dose.medicine_code,dose.before),doseValue(result,pair,pair.to_visit_id,dose.medicine_code,dose.after),dose.direction==='unresolved'?(doseExclusions.get(JSON.stringify([pair.case_id,pair.from_visit_id,pair.to_visit_id,dose.medicine_code]))?.map(key=>scope.reason_labels[key]||key).join('、')||'剂量基准待核对'):({increase:'增加',decrease:'减少',unchanged:'相同'}[dose.direction]||dose.direction)])tr.append(el('td',String(value)));tbody.append(tr);}table.append(tbody);const wrap=el('div',null,'department-scroll');wrap.append(table);card.append(wrap);
      }
      target.append(card);
    }
    target.append(el('p','分析描述处方及访次变化。医师归属、疗效与处方合理性保留独立评价。当前结果仅保留在本次登录的页面内。','department-help'));
    if(result.warnings?.length)target.append(details(el,'资料提示',result.warnings));
    target.append(details(el,'分析来源与可用状态',{gate:result.gate,data_origin:result.data_origin,provenance:result.provenance,readiness:result.view?.readiness}));
  }
  async function analysis(box,ctx) {
    const {el,error,isCurrent}=ctx,token=epoch;
    const toolbar=el('div',null,'department-toolbar'), origin=el('select');origin.id='department_origin';
    for(const [value,title] of [['synthetic','合成演示资料'],['deidentified','已获授权的脱敏资料']]){const o=el('option',title);o.value=value;origin.append(o);}origin.value=state.origin;
    const text=el('textarea');text.id='department_case_text';text.value=state.text;text.maxLength=100000;text.placeholder='粘贴包含患者代号、访次、日期和处方的医案文字，或加载合成样例。';text.oninput=()=>{state.text=text.value;state.records=[];state.recognition=null;changed();renderCandidates();};
    const file=el('input');file.type='file';file.accept='.txt,.csv,.json';file.id='department_case_file';
    const feedback=el('div');feedback.setAttribute('role','status');
    const candidates=el('div'),result=el('section');result.id='department_analysis_result';
    const confirm=el('input');confirm.type='checkbox';confirm.id='department_review_confirm';confirm.checked=state.confirmed;
    const analyze=button(el,'分析已核对的访次',async()=>{
      const revision=state.revision;analyze.disabled=true;feedback.replaceChildren(el('p','正在计算相邻访次…','department-help'));
      try {const response=await request(ctx,'analysis/preview',{records:state.records.filter((_,i)=>!state.excluded.has(i)),data_origin:state.origin,review_confirmed:confirm.checked});if(token!==epoch||!isCurrent()||revision!==state.revision)return;state.result=response;renderAnalysisResult(result,ctx);feedback.replaceChildren();result.scrollIntoView({block:'start',behavior:'smooth'});}
      catch(exc){if(token===epoch&&isCurrent())error(feedback,exc);}finally{if(token===epoch&&isCurrent())updateAction();}
    },'primary');analyze.id='department_analyze';
    function updateAction(){analyze.disabled=!state.confirmed||!state.records.some((_,i)=>!state.excluded.has(i));}
    function changed(){state.revision++;state.confirmed=false;confirm.checked=false;state.result=null;result.replaceChildren();feedback.replaceChildren();updateAction();}
    function install(value){state.records=value.records||[];state.recognition=value;state.excluded=new Set();changed();renderCandidates();}
    function renderCandidates(){
      candidates.replaceChildren();if(!state.records.length){candidates.append(el('p','识别资料后，在这里逐项核对患者代号、日期、症状与处方。','department-empty'));return;}
      candidates.append(el('h3','核对候选资料 · '+state.records.length+' 条'));
      for(const [i,record] of state.records.entries()) {
        const section=el('details',null,'department-review');section.open=i===0;section.append(el('summary','访次 '+(i+1)+' · '+record.subject_code+' · '+(record.date||'日期待补充')));
        const use=el('input');use.type='checkbox';use.checked=!state.excluded.has(i);const useLabel=field(el,'纳入本次分析',use);useLabel.className='department-check';section.append(useLabel);use.onchange=()=>{if(use.checked)state.excluded.delete(i);else state.excluded.add(i);changed();};
        const fields=el('div',null,'department-fields');
        for(const [key,title] of Object.entries(labels)){
          const control=el(['symptoms','tongue','pulse','syndrome','principle','prescription'].includes(key)?'textarea':'input');control.id='department_record_'+i+'_'+key;
          if(key==='date')control.type='date';if(key==='sequence'){control.type='number';control.min='0';control.step='1';}
          control.value=record[key]??'';control.oninput=()=>{record[key]=key==='sequence'?(control.value===''?null:Number(control.value)):control.value;changed();};fields.append(field(el,title,control));
        }
        section.append(fields,details(el,'原文定位与来源摘要',{source_sha256:record.source_sha256,evidence:record.evidence}));candidates.append(section);
      }
      if(state.recognition?.warnings?.length)candidates.append(details(el,'识别提示',state.recognition.warnings));updateAction();
    }
    const example=button(el,'加载合成样例',async()=>{changed();const revision=state.revision;example.disabled=true;try{const value=await request(ctx,'analysis/example');if(token!==epoch||!isCurrent()||revision!==state.revision)return;state.origin='synthetic';origin.value=state.origin;state.text=value.text;text.value=state.text;install(value);feedback.replaceChildren();}catch(exc){if(token===epoch&&isCurrent()&&revision===state.revision)error(feedback,exc);}finally{example.disabled=false;}});example.id='department_example';
    const recognize=button(el,'识别并核对资料',async()=>{changed();const revision=state.revision,submittedOrigin=state.origin;recognize.disabled=true;feedback.replaceChildren();try{const value=await request(ctx,'analysis/recognize',{text:text.value,data_origin:submittedOrigin});if(token!==epoch||!isCurrent()||revision!==state.revision||value.data_origin!==submittedOrigin)return;install(value);}catch(exc){if(token===epoch&&isCurrent()&&revision===state.revision)error(feedback,exc);}finally{recognize.disabled=false;}});recognize.id='department_recognize';
    origin.onchange=()=>{state.origin=origin.value;state.records=[];state.recognition=null;changed();renderCandidates();};
    file.onchange=async()=>{
      const chosen=file.files?.[0];if(!chosen)return;changed();const revision=state.revision;
      if(chosen.size>200000){feedback.replaceChildren(el('p','文件超过 200 KB，请拆分后导入。','department-danger'));return;}
      try{
        const bytes=await chosen.arrayBuffer();let value,encoding='UTF-8';
        try{value=new TextDecoder('utf-8',{fatal:true}).decode(bytes);}
        catch{encoding='GB18030';value=new TextDecoder('gb18030',{fatal:true}).decode(bytes);}
        if(token!==epoch||!isCurrent()||revision!==state.revision)return;
        state.text=value;text.value=value;state.records=[];state.recognition=null;changed();renderCandidates();
        feedback.append(el('p','已按 '+encoding+' 解码。请核对文字；来源摘要按解码后的 UTF-8 文字计算。','department-help'));
      }catch{if(token===epoch&&isCurrent()&&revision===state.revision)feedback.append(el('p','文件无法按 UTF-8 或 GB18030 完整解码，请检查编码后重试。','department-danger'));}
    };
    confirm.onchange=()=>{state.confirmed=confirm.checked;updateAction();};
    toolbar.append(field(el,'资料来源',origin),example);
    const check=field(el,'我已核对拟纳入的患者与访次、原文和处方，并确认资料可用于本次本地分析。',confirm);check.className='department-check';
    box.replaceChildren(el('h2','医案资料与相邻处方'),el('p','沿用 MingYiRx 的访次、药味和剂量规则。相同代号才建立关联，同日顺序不明时保留待核对状态。','department-help'),toolbar,field(el,'选择本地文本、CSV 或 JSON',file),field(el,'医案文字',text),recognize,feedback,candidates,check,analyze,result);
    renderCandidates();renderAnalysisResult(result,ctx);updateAction();
  }
  async function render(which,box,ctx) {
    box.classList.add('department');box.replaceChildren(loading(ctx.el,which==='knowledge'?'正在载入本地全文索引。首次打开需要较长时间，请稍候。':'正在读取科室工具…',which==='knowledge'?'split':'list'));
    try {if(which==='knowledge')await knowledge(box,ctx);else await analysis(box,ctx);}catch(exc){if(ctx.isCurrent()){box.replaceChildren();ctx.error(box,exc);box.append(button(ctx.el,'重新读取',()=>render(which,box,ctx)));}}
  }
  async function renderFull(box,ctx) {
    if(box.querySelector('#department_rx_frame'))return;
    const {el}=ctx,token=epoch;fullContainer=box;
    box.replaceChildren(loading(el,'正在连接原处方分析工作区…','frame'));
    try {
      const status=await request(ctx,'mingyirx/status');
      if(token!==epoch||!ctx.isCurrent())return;
      const controls=el('div',null,'department-full-toolbar');
      const heading=el('div',null,'department-full-heading');heading.append(el('p','完整工作区','eyebrow'),el('strong','MingYiRx 门诊处方分析'));
      const standalone=el('a','在独立窗口展开');standalone.id='department_rx_open';standalone.href='/api/department/mingyirx/site/index.html';standalone.target='_blank';standalone.rel='noopener';
      const quick=el('a','快速访次核对');quick.href='#analysis-quick';quick.id='department_rx_quick';
      const expand=button(el,'展开画布',()=>setExpanded(!box.classList.contains('department-canvas-expanded')));expand.id='department_rx_expand';expand.setAttribute('aria-pressed','false');expand.setAttribute('aria-controls','department_rx_frame');
      const actions=el('div',null,'department-full-actions');actions.append(expand,standalone,quick);controls.append(heading,actions);
      const reports=el('details',null,'department-full-reports');reports.append(el('summary','研究报告与下载'));
      reports.id='department_rx_reports';
      const reportLinks=el('div');
      for(const [name,label] of [['research-report.html','文献研究报告'],['supplement.html','补充来源与汇总'],['analysis-report.md','分析报告（Markdown）'],['conditional_retention.csv','条件性保留率'],['disease-change-results.csv','病种与处方变化结果'],['literature-analysis-results.csv','文献分析结果'],['source-ledger.json','来源台账'],['source-correction.json','来源更正记录'],['teaching-provenance.json','教学资料来源']]) {
        if(!(status.static_assets||[]).includes(name))continue;
        const link=el('a',label);link.href='/api/department/mingyirx/site/'+name;link.target='_blank';link.rel='noopener';if(!name.endsWith('.html'))link.download=name;reportLinks.append(link);
      }
      reports.append(reportLinks);
      const note=el('p','沿用原处方网页及页内来源标记。导入后经核对保存为版本集合；切换科室模块会保留当前页面。临床工作台演示状态不改变本页资料来源。','department-help');
      if(status.collection_scope==='local_single_operator')note.append(' 当前为本机单操作者集合。');
      const help=el('details',null,'department-full-help');help.append(el('summary','资料来源与保存范围'),note,el('p','导入集合保存后生成对应医案比较视图。汇总图按原流程生成；传承标注在浏览器中保留为草稿，沿用导出、验证与冻结流程。','department-help'));
      const context=el('div',null,'department-full-context');context.append(reports,help);
      const frame=el('iframe');frame.id='department_rx_frame';frame.title='MingYiRx 原处方分析、医案传承与导入工作区';frame.src=standalone.href;
      // Keep the same iframe in normal document flow: expansion must never reload its drafts.
      function setExpanded(value,restoreFocus=true){
        box.classList.toggle('department-canvas-expanded',value);document.body.classList.toggle('department-canvas-expanded',value);
        expand.setAttribute('aria-pressed',String(value));expand.textContent=value?'收起画布 · Esc':'展开画布';
        if(restoreFocus){expand.focus();if(value)controls.scrollIntoView({block:'start'});}
      }
      const escape=event=>{if(!event.defaultPrevented&&event.key==='Escape'&&box.classList.contains('department-canvas-expanded')){event.preventDefault();setExpanded(false);}};
      window.addEventListener('keydown',escape);
      // Events do not cross iframe boundaries. Follow only accessible documents and release
      // old document listeners on navigation, so imported collections retain their own handlers.
      function bindFrameEscape(owner){
        let releaseDocument=()=>{};
        const loaded=()=>{
          releaseDocument();releaseDocument=()=>{};
          let doc;try{doc=owner.contentDocument;}catch{return;}
          const view=doc?.defaultView;if(!view)return;
          const children=new Map();
          const sync=()=>{
            const frames=new Set(doc.querySelectorAll('iframe'));
            for(const [child,release] of children)if(!frames.has(child)){release();children.delete(child);}
            for(const child of frames)if(!children.has(child))children.set(child,bindFrameEscape(child));
          };
          view.addEventListener('keydown',escape);
          const observer=new MutationObserver(sync);observer.observe(doc,{childList:true,subtree:true});sync();
          releaseDocument=()=>{observer.disconnect();view.removeEventListener('keydown',escape);for(const release of children.values())release();children.clear();};
        };
        owner.addEventListener('load',loaded);loaded();
        return()=>{owner.removeEventListener('load',loaded);releaseDocument();};
      }
      const releaseFrameEscape=bindFrameEscape(frame);
      const visibility=new MutationObserver(()=>{if(box.hidden)setExpanded(false,false);});visibility.observe(box,{attributes:true,attributeFilter:['hidden']});
      collapseCanvas=()=>{setExpanded(false,false);visibility.disconnect();window.removeEventListener('keydown',escape);releaseFrameEscape();};
      box.replaceChildren(controls,context,frame);
    }catch(exc){if(token===epoch&&ctx.isCurrent()){box.replaceChildren();ctx.error(box,exc);box.append(button(el,'重新连接原工作区',()=>renderFull(box,ctx)));}}
  }
  function useAssistantRecords(records,origin,text) {
    state.records=structuredClone(records);state.origin=origin;state.text=text;
    state.recognition={records:state.records};state.excluded=new Set();state.confirmed=false;state.result=null;state.revision++;
  }
  function selectKnowledgeSource(sourceId) {
    state.mode='literature';state.knowledgeRevision++;state.source=sourceId;state.disease='all';state.search='';state.sourcePage=null;state.question='';state.answer=null;state.answerQuestion='';
  }
  function openApiSettings(){state.openApiSettings=true;}
  window.Department=Object.freeze({render,renderFull,clear,useAssistantRecords,selectKnowledgeSource,openApiSettings,sourcePager,catalogSearch,catalogReaderUrl,publicationIdentifiers});
})();
