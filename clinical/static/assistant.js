/* Local task orchestration. Business persistence remains in the original modules. */
(() => {
  const tasks={auto:'自动识别任务',intake:'门诊记录录入',knowledge:'科室知识问答',cases:'检索既往医案',prescriptions:'比较门诊处方'};
  const fields={symptoms:'症状',tongue:'舌象',pulse:'脉象',syndrome:'证候',principle:'治法',prescription:'处方原文'};
  const origins={unknown:'来源待确认',patient:'患者自述',clinician:'医生观察或记录',history:'历史资料',operator:'操作者补充'};
  const statuses={not_asked:'尚未询问或记录',recorded:'已补充',unavailable:'无法提供'};
  const categories={literature:'指南与文献',classics:'古籍',formula:'方药资料',synthetic:'合成示例',unclassified:'待分类'};
  const steps={recognize:'识别原始记录',supplement:'补充缺失信息',review:'人工复核',preview:'查看访次对照',choose_public_source:'选择公开资料',ask:'提出通用问题',read_evidence:'核对原文',search_saved_collection:'检索当前账户的已保存集合',read_matches:'查看命中依据',open_comparison:'打开原医案对照',open_complete_workspace:'打开完整处方工作台',explicit_save:'显式确认保存'};
  const blank=()=>({schema:'department-task-v1',instruction:'',task:'auto',data_origin:'synthetic',text:'',supplements:[],context:{case_query:'',collection_revision:null,knowledge_source_id:'',knowledge_category:'all'}});
  const initial=()=>({id:crypto.randomUUID(),revision:0,draft:blank(),dirty:false,version:0,prepared:null,plan:null,library:null,caseResult:null,query:'',category:'all',sourceSearch:'',sourcePage:0,outpatient:{},attachments:[]});
  let state=initial(),epoch=0,renderVersion=0,workController=null;
  const controllers=new Set();
  function clear(){epoch++;for(const controller of controllers)controller.abort();controllers.clear();state.attachments.length=0;state=initial();}
  window.addEventListener('beforeunload',event=>{if(state.dirty||state.outpatient.pending){event.preventDefault();event.returnValue='';}});
  function button(el,label,action,style='secondary'){const node=el('button',label,style);node.type='button';node.onclick=action;return node;}
  function field(el,label,control){const node=el('label');node.append(el('span',label),control);return node;}
  function choices(el,title,values,selected,id,onChange){
    const group=el('fieldset',null,'assistant-options'),list=el('div',null,'assistant-option-list'),inputs=new Map();
    group.id=id;group.append(el('legend',title),list);
    for(const [key,label] of Object.entries(values)){
      const wrap=el('label',null,'assistant-option'),input=el('input');
      input.type='radio';input.name=id;input.id=id+'_'+key;input.value=key;input.checked=key===selected;
      input.onchange=()=>{if(input.checked)onChange(key);};
      wrap.append(input,el('span',label));list.append(wrap);inputs.set(key,input);
    }
    return {group,select(key){inputs.get(key).checked=true;},
      setLabel(key,text){inputs.get(key).nextElementSibling.textContent=text;}};
  }
  function link(el,label,hash){const node=el('a',label,'assistant-link');node.href=hash;return node;}
  // These targets were checked against the public article HTML. A different
  // section in the same paper keeps its own publication link.
  const publicSectionTargets=[
    {url:'https://pmc.ncbi.nlm.nih.gov/articles/PMC3459675/',section:'SICCA 眼部检查流程，第 1、3、5 节及图 2',fragment:'S4'},
    {url:'https://pmc.ncbi.nlm.nih.gov/articles/PMC5650478/',section:'表 3 两个眼部条目及脚注 4',fragment:'T3'}
  ];
  function publicationUrl(url,section){
    if(typeof url!=='string'||/[\s\\]/.test(url))return null;
    if(!/^https:\/\/(?:pmc\.ncbi\.nlm\.nih\.gov\/articles\/PMC\d+\/?(?:#[\w.-]+)?|doi\.org\/10\.\d{4,9}\/[A-Z0-9._()/-]+)$/i.test(url))return null;
    const target=publicSectionTargets.find(item=>item.url===url&&item.section===section);
    return target?url+'#'+target.fragment:url;
  }

  function directoryAddress(text){
    let path=text.trim();
    const quotes={'"':'"',"'":"'","“":"”","‘":"’"};
    if(quotes[path[0]])path=path.slice(1,path.endsWith(quotes[path[0]])?-1:undefined).trim();
    if(/^(?:[\\/]{2}|(?:file|smb):)/i.test(path))return {error:'请输入本机文件夹的绝对路径。'};
    if(/^(?:[a-z]:|\/|\\|~[\\/])/i.test(path)){
      if(/[\r\n]/.test(path)||!/^(?:[a-z]:[\\/]|\/)/i.test(path))return {error:'请单独输入完整的本机文件夹路径。'};
      return {path};
    }
    if(/(?:^|[^a-z0-9])[a-z]:[\\/]|\\\\|(?:^|\s)(?:~|\.\.?)[\\/]|[\r\n]\s*\//i.test(path))return {error:'请将本机文件夹的绝对路径单独发送。'};
    return null;
  }

  function attachFiles(el,composer,controls,attachments,openFile,isCurrent,onClear){
    const {accept,isSupportedFile}=window.DepartmentOutpatientIntake;
    const actions=el('div',null,'assistant-file-actions'),list=el('div',null,'assistant-file-list');
    list.id='assistant_file_list';
    const note=el('p',null,'assistant-file-notice');note.id='assistant_file_notice';note.setAttribute('role','status');
    const hint=el('small','可拖入 TXT、PNG 或 JPEG，单份限 10 MB','assistant-file-hint');
    let limit=30;
    function open(file){
      if(!isCurrent())return;
      if(!openFile(file)){note.textContent='文件已在待选列表。请先完成或放弃当前门诊记录，再选择下一份。';return;}
      attachments.splice(attachments.indexOf(file),1);
      note.textContent='';drawList();
    }
    function drawList(){
      list.replaceChildren();list.hidden=!attachments.length;
      if(!attachments.length)return;
      const header=el('div',null,'assistant-file-header');
      const clear=button(el,'清空待选',()=>{onClear();attachments.length=0;note.textContent='';limit=30;drawList();},'text-button');
      header.append(el('strong','选择要识别的文件（'+attachments.length+'）'),clear);list.append(header);
      for(const file of attachments.slice(0,limit)){
        const item=button(el,file.relative_path||file.name,()=>open(file),'assistant-file-choice');
        list.append(item);
      }
      if(attachments.length>limit)list.append(button(el,'显示更多文件',()=>{limit+=30;drawList();},'text-button'));
    }
    function add(files,allowAutoOpen=true){
      if(!isCurrent())return;
      const valid=files.filter(file=>isSupportedFile(file)&&!(file.webkitRelativePath||file.name).split('/').some(part=>part.startsWith('.')));
      const skipped=files.length-valid.length;
      if(!valid.length){note.textContent='没有可读取的文件。请选择非空的 TXT、PNG 或 JPEG，单份不超过 10 MB。';return;}
      for(const file of valid)attachments.push(file);
      drawList();
      if(allowAutoOpen&&files.length===1)open(valid[0]);
      else note.textContent='已列出 '+valid.length+' 份可选文件。'+(skipped?'已跳过 '+skipped+' 份不符合条件的文件。':'');
    }
    const picker=el('input');picker.type='file';picker.multiple=true;picker.hidden=true;picker.id='assistant_files';picker.accept=accept;
    picker.onchange=()=>{const files=Array.from(picker.files);picker.value='';if(files.length)add(files);};
    const choose=button(el,'＋',()=>picker.click(),'assistant-attach');
    choose.title='上传文件';choose.setAttribute('aria-label','上传文件');actions.append(choose,picker);
    let dragDepth=0;
    const isFileDrag=event=>Array.from(event.dataTransfer?.types||[]).includes('Files');
    composer.ondragenter=event=>{if(isFileDrag(event)){event.preventDefault();dragDepth++;composer.dataset.dragging='true';}};
    composer.ondragover=event=>{if(isFileDrag(event)){event.preventDefault();event.dataTransfer.dropEffect='copy';}};
    composer.ondragleave=()=>{if(--dragDepth<=0){dragDepth=0;delete composer.dataset.dragging;}};
    composer.ondrop=event=>{
      if(!isFileDrag(event))return;
      event.preventDefault();dragDepth=0;delete composer.dataset.dragging;
      const files=Array.from(event.dataTransfer.files);
      if(Array.from(event.dataTransfer.items||[]).some(item=>item.webkitGetAsEntry?.()?.isDirectory)){
        const regular=files.filter(isSupportedFile);
        if(regular.length)add(regular,false);
        note.textContent=(regular.length?note.textContent+' ':'')+'请将文件夹路径粘贴到输入框后发送。';return;
      }
      add(files);
    };
    controls.append(actions);composer.append(hint,list,note);drawList();
    function resetDirectory(){
      for(let i=attachments.length-1;i>=0;i--)if(attachments[i].listing_id)attachments.splice(i,1);
      note.textContent='';limit=30;drawList();
    }
    return {resetDirectory,showDirectory(result){
      if(!Array.isArray(result.files)||typeof result.listing_id!=='string')throw Error('Invalid directory listing');
      for(const file of result.files)attachments.push({...file,listing_id:result.listing_id});
      drawList();note.textContent=result.files.length?'可选文件 '+result.files.length+' 份。':'目录中没有可读取的 TXT、PNG 或 JPEG 文件。';
      if(result.truncated)note.textContent+='目录较大，仅显示部分结果，可输入更具体的子目录。';
    }};
  }
  async function request(ctx,path,body,controller=new AbortController(),prefix='department/'){controllers.add(controller);try{const value=await ctx.api(prefix+path,body,controller.signal);if(controller.signal.aborted)throw Object.assign(new Error('Cancelled'),{name:'AbortError'});return value;}finally{controllers.delete(controller);}}
  function failure(el,target,exc){target.replaceChildren(el('p',exc.name==='AbortError'?'已取消等待，当前编辑已保留。':exc.status===429?'本账户已保存 100 个任务，请接续已有任务；当前编辑仍保留在页面。':exc.status===409?'资料或草稿版本已变化。当前编辑已保留，可另存为新草稿或重新识别资料。':exc.status===422?'请检查任务内容、补充值和来源。识别支持带字段标签的文本、CSV 或 JSON。':exc.status===503?'本地资料服务暂不可用，请检查模块配置后重试。':'操作未完成，请检查连接后重试；当前编辑已保留。','department-danger'));}

  async function render(box,ctx){
    workController?.abort();
    const {el}=ctx,session=epoch,view=++renderVersion;
    const current=()=>session===epoch&&view===renderVersion&&ctx.isCurrent();
    const grid=el('div',null,'assistant-grid'),main=el('section',null,'assistant-main'),side=el('aside',null,'assistant-side');
    const status=el('p',null,'department-help');status.id='assistant_save_status';status.setAttribute('role','status');
    const feedback=el('div');feedback.id='assistant_feedback';feedback.setAttribute('role','status');
    const activity=el('div',null,'assistant-activity'),activityText=el('p',null,'department-help');
    activity.hidden=true;
    activityText.id='assistant_activity';activityText.setAttribute('role','status');
    const cancel=button(el,'取消等待',()=>{workController?.abort();activityText.textContent='已取消等待，迟到结果将忽略。服务器可能仍在完成只读处理。';cancel.disabled=true;});
    cancel.id='assistant_cancel';cancel.disabled=true;activity.append(activityText,cancel);
    async function perform(path,body,label,prefix){
      workController?.abort();const controller=new AbortController();workController=controller;
      activity.hidden=false;activityText.textContent=label+' · 正在处理';cancel.disabled=false;
      try{const value=await request(ctx,path,body,controller,prefix);if(current()&&workController===controller)activityText.textContent=label+' · 已收到结果';return value;}
      catch(exc){if(current()&&workController===controller)activityText.textContent=label+(exc.name==='AbortError'?' · 已取消等待':' · 处理失败，可重试');throw exc;}
      finally{if(current()&&workController===controller){cancel.disabled=true;activity.hidden=true;}}
    }
    const list=el('div',null,'assistant-drafts');list.id='assistant_drafts';
    let saving=false,reviewed=false;
    function updateStatus(){
      status.textContent=state.dirty?'有未保存修改':state.revision?'草稿已同步':'';
      if(state.revision)status.textContent+=' · 版本 '+state.revision;
      status.hidden=!status.textContent;save.hidden=!state.dirty&&!state.revision;fresh.hidden=save.hidden;
      historyButton.hidden=!state.revision;
    }
    function changed(reset=false){state.dirty=true;state.version++;if(reset)state.prepared=null;updateStatus();}
    const save=button(el,'保存任务草稿',async()=>{
      if(saving)return;saving=true;save.disabled=true;
      const id=state.id,version=state.version,body={expected_revision:state.revision,draft:structuredClone(state.draft)};
      try{const value=await request(ctx,'assistant/drafts/'+id,body);if(session!==epoch||id!==state.id)return;state.revision=value.revision;if(version===state.version)state.dirty=false;if(current()){updateStatus();feedback.replaceChildren(el('p',state.outpatient.pending?'助手任务草稿已保存。门诊文件及核对中的修改请在本页确认归档。':'任务草稿已保存在本机。业务记录仍由原工作台复核保存。','department-help'));await loadDrafts();}}
      catch(exc){if(current()){failure(el,feedback,exc);if(exc.status===409)feedback.append(button(el,'保留当前内容，另存草稿',()=>{state.id=crypto.randomUUID();state.revision=0;changed();save.click();}));}}finally{saving=false;if(current())save.disabled=false;}
    },'primary');save.id='assistant_save';
    function pendingRecord(){
      if(!state.outpatient.pending)return false;
      feedback.replaceChildren(el('p','请先在门诊记录录入中确认归档，或放弃本次录入。','department-help'));return true;
    }
    const fresh=button(el,'新建任务',()=>{if(pendingRecord())return;if(state.dirty){feedback.replaceChildren(el('p','请先保存当前修改，再新建任务。','department-help'));return;}state=initial();render(box,ctx);});fresh.id='assistant_new';
    const history=el('div');history.id='assistant_history';
    async function loadHistory(before){
      if(!state.revision){history.replaceChildren(el('p','保存任务后可查看历史版本。','department-help'));return;}
      const id=state.id,version=state.version;
      try{const value=await request(ctx,'assistant/drafts/'+id+'/history'+(before?'?before='+before:''));if(!current()||id!==state.id||version!==state.version)return;history.replaceChildren();
        for(const item of value.versions){const inspect=button(el,'查看版本 '+item.revision,async()=>{
          const inputVersion=state.version;
          try{const saved=await request(ctx,'assistant/drafts/'+id+'/revisions/'+item.revision);if(!current()||id!==state.id||inputVersion!==state.version)return;
            const preview=el('section',null,'assistant-record');preview.id='assistant_history_preview';
            preview.append(el('h3','历史版本 '+saved.revision),el('p','保存时间：'+new Date(saved.saved_at).toLocaleString('zh-CN'),'department-help'),el('p',saved.draft.instruction||'未填写任务说明'),el('p',tasks[saved.draft.task]+' · '+(saved.draft.data_origin==='synthetic'?'合成示例':'声明的脱敏资料'),'department-help'));
            const source=el('details');source.append(el('summary','原始资料'),el('pre',saved.draft.text||'此版本未填写原文'));preview.append(source);
            const observations=el('details');observations.append(el('summary','补录内容与来源（'+saved.draft.supplements.length+' 项）'));
            for(const item of saved.draft.supplements)observations.append(el('p',fields[item.field]+' · '+statuses[item.status]+' · '+origins[item.origin]),el('p',item.value||'未填写数值'),el('small','记录：'+item.record_id));
            preview.append(observations);
            const restore=button(el,'载入此版本，继续编辑',()=>{
              if(pendingRecord())return;
              if(state.dirty||saving){feedback.replaceChildren(el('p','请先保存当前修改，待保存完成后再载入历史版本。','department-help'));return;}
              if(id!==state.id||inputVersion!==state.version){feedback.replaceChildren(el('p','当前内容已变化，请重新打开历史预览。','department-help'));return;}
              state={...initial(),id,revision:state.revision,draft:{...blank(),...structuredClone(saved.draft)},dirty:true,version:state.version+1};
              state.query=state.draft.context.case_query;state.category=state.draft.context.knowledge_category;render(box,ctx);
            });restore.id='assistant_restore';
            preview.append(el('p','载入后需重新核对并保存；保存会追加版本，已有历史保持不变。','department-help'),restore);
            history.replaceChildren(preview);
          }catch(exc){if(current())failure(el,feedback,exc);}
        },'assistant-draft');inspect.append(el('small',new Date(item.saved_at).toLocaleString('zh-CN')));history.append(inspect);}
        if(value.next_before)history.append(button(el,'更早版本',()=>loadHistory(value.next_before)));
        if(before)history.append(button(el,'返回最新历史',()=>loadHistory()));
      }catch(exc){if(current())failure(el,history,exc);}
    }
    const historyButton=button(el,'查看当前任务历史',()=>loadHistory());historyButton.id='assistant_history_open';
    async function loadDrafts(){
      try{const value=await request(ctx,'assistant/drafts');if(!current())return;list.replaceChildren();
        for(const item of value.drafts){const open=button(el,item.instruction||tasks[item.task]||'任务草稿',async()=>{
          if(pendingRecord())return;
          if(state.dirty){feedback.replaceChildren(el('p','请先保存当前修改，再恢复其他草稿。','department-help'));return;}
          const version=state.version,id=state.id;
          try{const saved=await request(ctx,'assistant/drafts/'+item.id);if(!current()||version!==state.version||id!==state.id)return;state={...initial(),id:saved.id,revision:saved.revision,draft:{...blank(),...saved.draft}};state.query=state.draft.context.case_query;state.category=state.draft.context.knowledge_category;render(box,ctx);}catch(exc){if(current())failure(el,feedback,exc);}
        },'assistant-draft');open.dataset.draftId=item.id;open.append(el('small','版本 '+item.revision+' · '+new Date(item.saved_at).toLocaleString('zh-CN')));list.append(open);}
        if(!value.drafts.length)list.append(el('p','暂无已保存草稿','department-help'));
      }catch(exc){if(current())failure(el,list,exc);}
    }
    side.append(el('h2','任务草稿'),status,save,fresh,historyButton,history,list);
    const shortcuts=el('div',null,'assistant-shortcuts');shortcuts.append(link(el,'逐项问诊采集','#consultation'),link(el,'临床资料工作台','#workbench'),link(el,'知识问答','#knowledge'),link(el,'完整处方工作台','#analysis'),link(el,'快速访次核对','#analysis-quick'));
    const more=el('details',null,'assistant-secondary');more.append(el('summary','其他工作台'),shortcuts);side.append(more);
    if(ctx.canManageApiBindings){
      const settings=link(el,'API 密钥','#api-keys');settings.id='assistant_api_settings';side.append(settings);
    }
    const instruction=el('textarea');instruction.id='assistant_instruction';instruction.maxLength=1000;
    instruction.rows=2;instruction.value=state.draft.instruction;
    if(directoryAddress(instruction.value))state.draft.instruction='';
    const taskPlaceholder=ctx.localDirectoryIntakeAvailable===false?'输入医学问题或描述会诊任务':'输入医学问题、描述会诊任务，或粘贴本机文件夹路径';
    let knowledgeMode=false,enteredInstruction=false,answerBox,activeSend=null;
    function cancelSend(){
      if(activeSend){activeSend=null;workController?.abort();updateSend();}
    }
    instruction.oninput=event=>{
      const value=instruction.value,previous=state.draft.instruction;
      cancelSend();
      if(knowledgeMode){
        if(!directoryAddress(value))state.qaQuestion=value;
        state.qaResult=null;state.version++;
        if(answerBox)answerBox.replaceChildren();
        feedback.replaceChildren();updateSend();return;
      }
      enteredInstruction=!directoryAddress(value);
      if(directoryAddress(value)){
        // Typing a drive letter can briefly look like a task before the colon is entered.
        if(event?.inputType==='insertText'&&previous&&/^["'“‘]?(?:[a-z]|~|\.)?$/i.test(previous)&&value.startsWith(previous))state.draft.instruction='';
        state.version++;
      }else if(previous!==value){state.draft.instruction=value;changed();}else state.version++;
      state.plan=null;drawPlan();updateSend();
    };
    const taskBar=el('div',null,'assistant-task-cards'),taskButtons=new Map();
    taskBar.setAttribute('role','group');taskBar.setAttribute('aria-label','选择工作');
    for(const [key,label] of Object.entries(tasks)){
      if(key==='auto')continue;
      const choice=button(el,label,()=>{
        if(state.draft.task===key&&!activeSend)return;
        const question=key==='knowledge'&&state.draft.task==='auto'&&enteredInstruction?instruction.value:null;
        cancelSend();workController?.abort();state.draft.task=key;state.plan=null;changed();
        feedback.replaceChildren();drawPlan();drawArea(question);
        if(key==='knowledge')instruction.focus();
      });
      choice.id='assistant_task_'+key;choice.setAttribute('aria-controls','assistant_task_area');
      taskButtons.set(key,choice);taskBar.append(choice);
    }
    const planResult=el('div');planResult.id='assistant_plan';planResult.setAttribute('role','status');
    const area=el('section',null,'assistant-area');area.id='assistant_task_area';
    function drawPlan(){planResult.replaceChildren();if(!state.plan||state.plan.task==='knowledge')return;
      if(state.plan.needs_selection){planResult.append(el('p',state.plan.candidates.length?'请求涉及多个任务，请选择本次先处理的任务。':'暂未识别出明确任务，请选择一个入口。','department-help'));return;}
      const ol=el('ol',null,'assistant-steps');for(const step of state.plan.steps)ol.append(el('li',steps[step]||step));planResult.append(ol);
    }
    const router=el('div',null,'assistant-composer');router.id='assistant_router';
    const title=el('label','开始今日会诊');title.htmlFor=instruction.id;
    const heading=el('h2');heading.append(title);
    let fileControls;
    function updateSend(){route.disabled=Boolean(activeSend)||!instruction.value.trim();}
    const route=button(el,'↑',async()=>{
      if(route.disabled)return;
      const original=instruction.value,address=directoryAddress(original),version=state.version;
      const submission={};activeSend=submission;updateSend();
      try{
        if(address){
          feedback.replaceChildren();fileControls?.resetDirectory();
          const unavailable=!fileControls||ctx.localDirectoryIntakeAvailable===false;
          if(address.error||unavailable){
            feedback.append(el('p',address.error||'当前工作台未启用本机目录读取。可通过加号上传文件。','department-help'));return;
          }
          const result=await perform('outpatient-records/local-directory',{path:address.path},'读取本机目录','');
          if(current()&&version===state.version){
            fileControls.showDirectory(result);
            const prior=knowledgeMode?state.qaQuestion:state.draft.instruction;
            if(prior)instruction.value=prior;
          }
          return;
        }
        if(!knowledgeMode){
          const value=await perform('assistant/plan',{instruction:original,task:'auto'},'识别任务');
          if(!current()||activeSend!==submission||version!==state.version)return;
          const selected=value.task||'auto';
          state.plan=value;
          if(state.draft.task!==selected){state.draft.task=selected;changed();}
          feedback.replaceChildren();drawPlan();drawArea(selected==='knowledge'?original:null);
          if(selected!=='knowledge'){
            if(!value.needs_selection)taskButtons.get(selected)?.focus();
            return;
          }
        }
        const question=original.trim();
        if(question!==state.qaQuestion?.trim())return;
        if(/^(?:科室知识问答|知识问答|查文献依据|查文献|查资料)[。！？?!]?$/.test(question)){
          instruction.focus();return;
        }
        state.qaResult=null;answerBox.replaceChildren();feedback.replaceChildren();
        const reply=await perform('knowledge/ask',{question,public_question:true},'查询知识答案');
        if(current()&&activeSend===submission&&knowledgeMode){
          state.qaResult=reply;showAnswer();answerBox.focus();
        }
      }catch(exc){
        if(current()&&activeSend===submission){
          if(address&&exc.name!=='AbortError')feedback.replaceChildren(el('p',exc.status===403?'此目录不可读取。请选择存放会诊资料的本机文件夹。':'无法读取目录。请检查文件夹路径和读取权限后重新发送。','department-danger'));
          else if(knowledgeMode&&exc.name!=='AbortError'){
            const issues={422:'请输入 1 至 1000 字的通用医学问题。',409:'科室知识库索引已更新，请重新查询。',503:'本次知识库查询未能完成，请检查本机知识库服务后重试。'};
            feedback.replaceChildren(el('p',issues[exc.status]||'暂时无法取得回答，请检查工作台连接后重试。','department-danger'));
          }
          else failure(el,feedback,exc);
        }
      }finally{if(activeSend===submission){activeSend=null;if(current())updateSend();}}
    },'primary assistant-send');route.id='assistant_route';
    route.setAttribute('aria-label','发送任务');route.title='发送任务';updateSend();
    instruction.onkeydown=event=>{
      if(event.key!=='Enter'||event.shiftKey||event.ctrlKey||event.altKey||event.metaKey||event.isComposing||event.keyCode===229)return;
      event.preventDefault();if(!event.repeat&&!route.disabled)route.click();
    };
    const controls=el('div',null,'assistant-composer-controls'),hint=el('small','Enter 发送 · Shift + Enter 换行');
    hint.id='assistant_keys';instruction.setAttribute('aria-describedby',hint.id);
    const scope=el('p','医学问题先查科室知识库，未收录的通用问题由 Kimi 回答。病历和附件仅在本机处理。','assistant-qa-scope');
    scope.id='assistant_knowledge_scope';scope.hidden=false;
    let fileIntake;
    router.append(instruction);
    if(ctx.outpatientIntakeAvailable!==false){
      fileControls=attachFiles(el,router,controls,state.attachments,file=>{
        if(state.draft.task!=='intake'||activeSend)taskButtons.get('intake').click();
        const started=fileIntake?.openFile(file);
        if(started)area.querySelector('h2')?.focus();
        return started;
      },current,()=>{state.version++;});
    }
    controls.append(hint,route);router.append(scope,controls);
    main.append(heading,router,planResult,taskBar,activity,feedback,area);

    function drawIntake(){
      const intakeHost=el('section',null,'outpatient-intake');
      area.append(intakeHost);
      fileIntake=window.DepartmentOutpatientIntake.mount(intakeHost,ctx,state.outpatient,current,()=>session===epoch);
      const manual=el('details',null,'assistant-secondary');
      manual.open=Boolean(state.draft.text||state.draft.supplements.length);
      manual.append(el('summary','手工补录与访次复核'));area.append(manual);
      let guided=true;
      const origin=choices(el,'资料来源',{synthetic:'合成示例',deidentified:'已确认脱敏'},state.draft.data_origin,'assistant_origin',key=>{state.draft.data_origin=key;invalidate();});
      const source=el('textarea');source.id='assistant_text';source.rows=8;source.maxLength=40000;source.value=state.draft.text;source.placeholder='粘贴带字段标签的门诊记录、CSV 或 JSON；可先加载合成样例。';
      const result=el('div');result.id='assistant_intake_result';
      const review=el('input');review.type='checkbox';review.id='assistant_review';
      const handoff=button(el,'带入快速访次复核',()=>{
        if(!state.prepared||!review.checked||!reviewed)return;
        const records=structuredClone(state.prepared.records);
        for(const item of state.prepared.supplements){const record=records.find(row=>row.record_id===item.record_id);if(record)record.evidence[item.field]='user-reviewed';}
        window.Department.useAssistantRecords(records,state.draft.data_origin,state.draft.text);
        location.hash='#analysis-quick';
      },'primary');handoff.id='assistant_handoff';handoff.disabled=true;
      const invalidate=()=>{changed(true);review.checked=false;reviewed=false;handoff.disabled=true;confirmation.hidden=true;handoff.hidden=true;};
      source.oninput=()=>{state.draft.text=source.value;state.draft.supplements=[];invalidate();result.replaceChildren(el('p','原文已改变，请重新识别。当前补充已重置，已保存草稿不受影响。','department-help'));};
      const example=button(el,'加载合成样例',async()=>{const version=state.version;example.disabled=true;try{const data=await request(ctx,'analysis/example');if(!current()||version!==state.version)return;state.draft.text=data.text;state.draft.data_origin='synthetic';state.draft.supplements=[];invalidate();source.value=data.text;origin.select('synthetic');result.replaceChildren();}catch(exc){if(current())failure(el,feedback,exc);}finally{if(current())example.disabled=false;}});example.id='assistant_example';
      const prepare=button(el,'识别 / 更新缺项',async()=>{const version=state.version;prepare.disabled=true;try{const data=await perform('assistant/prepare',structuredClone(state.draft),'识别与更新缺项');if(!current()||version!==state.version)return;state.prepared=data;review.checked=false;reviewed=false;handoff.disabled=true;feedback.replaceChildren();drawRecords();}catch(exc){if(current()&&version===state.version)failure(el,feedback,exc);}finally{if(current())prepare.disabled=false;}},'primary');prepare.id='assistant_prepare';
      function drawRecords(){
        result.replaceChildren();const data=state.prepared;
        confirmation.hidden=handoff.hidden=!data?.records.length;if(!data)return;
        const pending=data.missing.filter(item=>item.status==='not_asked'),unavailable=data.missing.filter(item=>item.status==='unavailable'),recorded=data.missing.filter(item=>item.status==='recorded');
        const progress=el('p','尚未记录 '+pending.length+' 项 · 已补充 '+recorded.length+' 项 · 无法提供 '+unavailable.length+' 项','department-help');progress.id='assistant_progress';progress.setAttribute('role','status');
        result.append(el('h3','识别 '+data.records.length+' 个访次'),progress);
        const toggle=button(el,guided?'查看全部字段':'逐项补录',()=>{
          if(!state.prepared){feedback.replaceChildren(el('p','补充内容已改变，请先更新缺项后切换视图。','department-help'));return;}
          guided=!guided;drawRecords();
        });toggle.id='assistant_toggle_fields';result.append(toggle);
        const next=pending[0];
        if(guided&&!next&&data.records.length)result.append(el('p','本轮待补项均已处理。可查看全部字段核对补充内容；无法提供的项目仍保留为空。请继续人工复核。','department-help'));
        if(!data.records.length)result.append(el('p','未识别到访次。请使用字段标签、CSV 或 JSON，并核对原文。','department-help'));
        for(const record of data.records){
          if(guided&&next&&record.record_id!==next.record_id)continue;
          if(guided&&!next)continue;
          const card=el('section',null,'assistant-record');card.append(el('h3',(record.subject_code||'患者代号待补充')+' · '+(record.date||'日期待补充')));
          const details=el('details');details.append(el('summary','查看原始记录与来源'),el('pre',JSON.stringify(data.original_records.find(row=>row.record_id===record.record_id),null,2)));card.append(details);
          const missing=data.missing.filter(item=>item.record_id===record.record_id);
          const present=Object.entries(fields).filter(([key])=>!missing.some(item=>item.field===key));
          for(const [key,label] of present)card.append(el('p',label+'：'+record[key]));
          for(const item of missing){
            if(guided&&item!==next)continue;
            const wrapper=el('div',null,'assistant-observation');wrapper.dataset.recordId=record.record_id;wrapper.dataset.field=item.field;
            const value=el('textarea');value.id='assistant_value_'+record.record_id+'_'+item.field;value.rows=2;value.maxLength=2000;value.value=item.value;value.disabled=item.status!=='recorded';
            let statusValue=item.status,originValue=item.origin;
            const update=()=>{const entry={record_id:record.record_id,field:item.field,status:statusValue,origin:originValue,value:statusValue==='recorded'?value.value:''};
              state.draft.supplements=state.draft.supplements.filter(s=>s.record_id!==entry.record_id||s.field!==entry.field);state.draft.supplements.push(entry);invalidate();
            };
            const setStatus=key=>{statusValue=key;value.disabled=key!=='recorded';if(value.disabled)value.value='';update();};
            const suffix=record.record_id+'_'+item.field;
            const statusControl=choices(el,'记录状态',statuses,statusValue,'assistant_status_'+suffix,setStatus);
            const originControl=choices(el,'信息来源',origins,originValue,'assistant_origin_'+suffix,key=>{originValue=key;update();});
            value.oninput=update;
            const row=el('div',null,'assistant-observation-meta');row.append(statusControl.group,originControl.group);
            wrapper.append(el('strong',fields[item.field]));
            if(guided)wrapper.append(el('p',['syndrome','principle','prescription'].includes(item.field)?'请补录已有病历或医生确认的'+fields[item.field]+'；当前没有资料时可标记无法提供。':'请补录原文缺少的'+fields[item.field]+'，并注明信息来源。','department-help'));
            wrapper.append(row,field(el,'补充内容',value));
            if(guided){
              const advance=button(el,'确认本项并继续',async()=>{
                if(statusValue==='not_asked'||(statusValue==='recorded'&&!value.value.trim())){feedback.replaceChildren(el('p','请填写补充内容并选择已补充，或明确标记无法提供。','department-danger'));return;}
                update();advance.disabled=true;try{await prepare.onclick();}finally{if(current())advance.disabled=false;}
              },'primary');advance.id='assistant_next';
              const skip=button(el,'本项无法提供',async()=>{statusControl.select('unavailable');setStatus('unavailable');skip.disabled=true;try{await prepare.onclick();}finally{if(current())skip.disabled=false;}});skip.id='assistant_unavailable';
              const actions=el('div',null,'department-toolbar');actions.append(advance,skip);wrapper.append(actions,el('p','确认会更新当前草稿；点击“保存任务草稿”后可在下次接续。','department-help'));
            }
            card.append(wrapper);
          }
          result.append(card);
        }
        if(data.warnings?.length)result.append(el('p','识别器返回 '+data.warnings.length+' 条提示，请在快速访次复核中核对字段和顺序。','department-help'));
      }
      review.onchange=()=>{reviewed=review.checked;handoff.disabled=!(reviewed&&state.prepared?.records.length);};
      const toolbar=el('div',null,'department-toolbar');toolbar.append(origin.group,example);
      const confirmation=field(el,'我已核对当前原文、补充信息及其来源，继续进入访次复核。',review);confirmation.className='department-check';
      manual.append(toolbar,field(el,'原始门诊记录',source),el('p','修改原文会重新计算来源并重置当前补充。证候、治法和处方按已有记录或医生补充填写。','department-help'),prepare,result,confirmation,handoff);
      drawRecords();
    }

    function showAnswer(){renderKnowledgeAnswer(answerBox,state.qaResult,el);}
    function drawKnowledge(){
      answerBox=el('section',null,'assistant-qa-answer');answerBox.id='assistant_knowledge_answer';
      answerBox.setAttribute('aria-live','polite');answerBox.tabIndex=-1;area.append(answerBox);showAnswer();
      const inventory=el('details',null,'assistant-secondary');inventory.id='assistant_library_details';
      const output=el('div');inventory.append(el('summary','浏览科室知识库'),output);area.append(inventory);
      let loaded=false;
      inventory.ontoggle=()=>{if(inventory.open&&!loaded){loaded=true;drawLibrary(output);}};
    }
    async function drawLibrary(output){
      try{if(!state.library){const value=await request(ctx,'assistant/library');if(!current())return;state.library=value;}if(!output.isConnected)return;
        const category=choices(el,'资料类别',{all:'全部资料',...categories},state.category,'assistant_category',key=>{
          state.category=key;state.draft.context.knowledge_category=key;changed();showPage(0);
        });
        const search=el('input');search.id='assistant_library_search';search.type='search';search.value=state.sourceSearch;search.placeholder='标题、DOI、PMID 或文献链接';
        const library=el('div',null,'assistant-sources');library.id='assistant_library';
        const count=el('p',null,'department-help');count.setAttribute('role','status');
        const cards=el('div');
        const pager=window.Department.sourcePager(el,'资料库分页',showPage,{
          label:'资料库底部分页',
          afterMove(){
            const firstTitle=cards.querySelector('h3');
            firstTitle.tabIndex=-1;
            firstTitle.focus({preventScroll:true});
            firstTitle.scrollIntoView({block:'start',behavior:'instant'});
          }
        });
        const footerCount=el('span',null,'department-help');
        pager.footerNav.prepend(footerCount);
        library.append(count,pager.nav,cards,pager.footerNav);
        function showPage(page){state.sourcePage=page;fill();}
        function fill(){
          const matchesSearch=window.Department.catalogSearch(state.sourceSearch);
          const sources=state.library.sources.filter(item=>(state.category==='all'||item.knowledge_category===state.category)&&matchesSearch(item));
          const {visible,range}=pager.update(sources,state.sourcePage,'条');
          count.textContent='匹配 '+sources.length+' 条'+range;
          footerCount.textContent=count.textContent;
          cards.replaceChildren();
          const selectedId=state.draft.context.knowledge_source_id;
          for(const source of visible){
            const card=el('article',null,'assistant-record');
            card.append(el('h3',source.title_zh||source.title),el('p',categories[source.knowledge_category]+' · '+(source.year||'年份未标注'),'department-help'));
            const {pmid,doi}=window.Department.publicationIdentifiers(source);
            const identifiers=[pmid&&'PMID '+pmid,doi&&'DOI '+doi].filter(Boolean);
            if(identifiers.length)card.append(el('p',identifiers.join(' · '),'department-help'));
            if(selectedId&&(source.id===selectedId||source.fulltext_source_id===selectedId))card.append(el('p','本任务已选择的来源','department-tag'));
            const readerUrl=window.Department.catalogReaderUrl(source);
            if(source.retrieval_eligible===true)card.append(button(el,'选用此来源并打开问答',()=>{state.draft.context.knowledge_source_id=source.fulltext_source_id||source.id;changed();window.Department.selectKnowledgeSource(state.draft.context.knowledge_source_id);location.hash='#knowledge';}));
            else{
              let coverage='已登记书目信息';
              if(source.access==='abstract_only')coverage='已登记摘要信息';
              else if(/^(?:local_)?fulltext_(?:xml|html|pdf)$/.test(source.access))coverage=readerUrl?'本机全文可读':'已登记全文，暂无本机阅读入口';
              else if(readerUrl)coverage='已提供本机阅读入口';
              card.append(el('p',coverage+'，未纳入问答检索。','department-help'));
            }
            if(readerUrl){const original=link(el,'阅读原文',readerUrl);original.target='_blank';original.rel='noopener noreferrer';card.append(original);}
            cards.append(card);
          }
          if(!sources.length)cards.append(el('p',state.sourceSearch.trim()?'没有匹配的资料，请调整搜索词或资料类别。':'此范围暂无已接入资料。导入并登记相应来源后，目录才会显示内容。','department-empty'));
        }
        search.oninput=()=>{state.sourceSearch=search.value;showPage(0);};
        output.append(field(el,'搜索资料',search),category.group,library);fill();
      }catch(exc){if(current()&&output.isConnected)failure(el,output,exc);}
    }

    function drawCases(){
      const form=el('form'),query=el('input');query.id='assistant_case_query';query.type='search';query.maxLength=200;query.required=true;query.value=state.query;query.placeholder='例如：口干 乏力；多个词用空格分隔';query.oninput=()=>{state.query=query.value;state.draft.context.case_query=query.value;changed();};
      const submit=el('button','检索已保存医案','primary');submit.id='assistant_case_search';submit.type='submit';const result=el('div');result.id='assistant_cases';
      function fill(){result.replaceChildren();const data=state.caseResult;if(!data)return;result.append(el('p','集合版本 '+data.revision+' · 命中 '+data.total+' 个访次 · '+(data.data_origin==='synthetic'?'合成示例':'操作者声明的脱敏资料'),'department-help'));
        if(!data.matches.length)result.append(el('p',data.revision?'未找到关键词匹配的访次，请调整检索词。':'尚无已保存集合。先在完整处方工作台导入、复核并保存医案。','department-empty'));
        for(const match of data.matches){const record=match.record,card=el('article',null,'assistant-record');card.append(el('h3',record.subject_code+' · '+(record.date||'日期待补充')),el('p','命中：'+match.matched_terms.join('、')));
          for(const key of ['condition','symptoms','syndrome','prescription'])card.append(el('p',(fields[key]||'病种')+'：'+(record[key]||'未记录')));
          const evidence=el('details');evidence.append(el('summary','命中字段与原文定位'),el('pre',JSON.stringify({matched_fields:match.matched_fields,source_sha256:record.source_sha256,evidence:record.evidence},null,2)));card.append(evidence);
          if(/^\/api\/department\/mingyirx\/imported\.html\?revision=[1-9][0-9]*$/.test(data.collection_url||'')){const open=link(el,'打开此版本医案对照',data.collection_url);open.target='_blank';open.rel='noopener noreferrer';card.append(open);}result.append(card);}
      }
      form.onsubmit=async event=>{event.preventDefault();const asked=query.value;submit.disabled=true;try{const value=await perform('assistant/cases',{query:asked},'检索已保存医案');if(!current()||!result.isConnected||asked!==state.query)return;const previous=state.draft.context.collection_revision;state.caseResult=value;state.draft.context.collection_revision=value.revision;changed();fill();if(previous!==null&&previous!==value.revision)result.prepend(el('p','集合已从版本 '+previous+' 更新为 '+value.revision+'，本次结果使用最新版本。','department-help'));}catch(exc){if(current()&&result.isConnected)failure(el,result,exc);}finally{if(current())submit.disabled=false;}};
      form.append(field(el,'检索关键词',query),submit);area.append(el('p','仅检索当前账户已明确保存的集合，按关键词命中排序。原始记录与任务草稿保持各自的版本。'+(state.draft.context.collection_revision!==null?' 本任务上次使用集合版本 '+state.draft.context.collection_revision+'；请重新检索确认最新结果。':''),'department-help'),form,result,link(el,'打开完整处方工作台','#analysis'));fill();
    }
    function drawArea(question=null){area.replaceChildren();reviewed=false;const task=state.draft.task,asking=task==='knowledge';
      if(asking!==knowledgeMode){
        if(asking&&question!==null){state.qaQuestion=question;state.qaResult=null;}
        instruction.value=asking?(state.qaQuestion||''):state.draft.instruction;
        enteredInstruction=false;
      }
      if(task!=='auto')enteredInstruction=false;
      knowledgeMode=asking;router.dataset.mode=task;
      title.textContent=asking?tasks.knowledge:'开始今日会诊';
      instruction.placeholder=asking?'输入医学问题':taskPlaceholder;
      instruction.setAttribute('aria-describedby','assistant_knowledge_scope assistant_keys');
      route.title=asking?'查询答案':'发送任务';route.setAttribute('aria-label',route.title);updateSend();
      for(const [key,node] of taskButtons)node.setAttribute('aria-pressed',String(key===task));
      area.hidden=task==='auto';if(area.hidden)return;
      if(asking){drawKnowledge();return;}
      const taskTitle=el('h2',tasks[task]);taskTitle.tabIndex=-1;area.append(taskTitle);
      if(task==='intake')drawIntake();else if(task==='cases')drawCases();else if(task==='prescriptions')area.append(el('h3','使用完整门诊处方工作台'),el('p','汇总分析、精确处方、医案传承、导入与保存以及报告下载均保留在原工作区。','department-help'),link(el,'打开完整处方工作台','#analysis'),link(el,'打开快速访次核对','#analysis-quick'));
    }
    grid.append(main,side);box.replaceChildren(grid);updateStatus();drawPlan();drawArea();await loadDrafts();
  }
  function renderKnowledgeAnswer(answerBox,reply,el){
    answerBox.replaceChildren();
    if(!reply)return;
    if(reply.status==='answered'&&['knowledge_base','kimi'].includes(reply.origin)&&typeof reply.answer==='string'&&reply.answer.trim()){
      const local=reply.origin==='knowledge_base';
      answerBox.append(el('h3',local?'科室知识库回答':'Kimi 回答'),el('p',reply.answer,'assistant-qa-text'));
      if(local&&Array.isArray(reply.sources))for(const source of reply.sources){
        const details=el('details',null,'assistant-secondary');
        const repeatedTitle=source.section&&source.title&&reply.sources.some(other=>other!==source&&other.title===source.title);
        details.append(el('summary',repeatedTitle?source.section:source.title||'查看知识库依据'));
        if(repeatedTitle)details.append(el('p',source.title,'department-help'));
        if(source.quote)details.append(el('blockquote',source.quote));
        if(source.section&&!repeatedTitle)details.append(el('p','原文位置：'+source.section,'department-help'));
        const localReader=window.Department.catalogReaderUrl({locator_url:source.reader_url});
        const publication=publicationUrl(source.source_url,source.section);
        for(const [label,url] of [['科室库原文',localReader],['公开原文',publication]]){
          if(url){const reader=link(el,label,url);reader.target='_blank';reader.rel='noopener noreferrer';details.append(reader);}
        }
        answerBox.append(details);
      }
      return;
    }
    const invalidOutput='Kimi 返回的内容未通过校验，暂未获得可展示的回答。';
    const reasons={
      api_key_missing:'知识库未匹配到答案，Kimi 尚未配置。可在工作台的“API 密钥”中绑定 Kimi。',kimi_31_required:'知识库未匹配到答案，请将工作台的 Kimi 模型配置为 kimi-k3.1-pro。',
      invalid_model_configuration:'Kimi 接口配置无效，请核对模型和接口地址。',
      api_authentication_failed:'Kimi 开放平台拒绝了当前密钥（401）。可在工作台的“API 密钥”中更换 Kimi 中国站密钥。',
      api_permission_denied:'Kimi 开放平台拒绝访问（403）。请核对账号权限及平台访问限制。',
      api_model_unavailable:'Kimi 开放平台未找到当前账号可调用的模型，请核对 kimi-k3.1-pro 的可用权限。',
      api_service_busy:'Kimi 服务当前繁忙，请稍后重试。',
      api_rate_limited:'Kimi 请求受限，请稍后重试。',api_quota_exceeded:'Kimi 可用额度不足。',api_timeout:'Kimi 响应超时，请稍后重试。',
      api_request_failed:'Kimi 接口请求失败，请稍后重试。',api_invalid_response:invalidOutput,invalid_model_output:invalidOutput,api_response_limit:invalidOutput,
      private_or_case_input:'这段内容含个案或隐私信息，仅在本机处理。个案资料可在门诊记录录入中核对。',
      urgent_care:'当前问题涉及紧急情况，请及时联系现场医护或当地急救服务。',
      public_topic_required:'本次输入已在本机查询，未获得可核对的答案。',
      synthetic_demo_only:'演示资料中没有匹配答案。',model_insufficient:'科室知识库和 Kimi 暂未能给出有把握的回答。'
    };
    const messages={public_question_required:'这段内容仅在本机处理。',busy:'问答服务正在处理其他查询，请稍后重试。',unavailable:'本次查询暂不可用，请稍后重试。',insufficient:'现有资料不足以回答这个问题。'};
    answerBox.append(el('p',reasons[reply.reason]||messages[reply.status]||'本次未获得可展示的答案。','department-help'));
  }
  window.DepartmentAssistant=Object.freeze({render,clear,renderKnowledgeAnswer,choices});
})();
