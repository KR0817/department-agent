/* Reviewed outpatient notes remain local to the signed-in workbench. */
(() => {
  const extensions=['.txt','.png','.jpg','.jpeg'];
  const accept=extensions.join(',');
  function recordHref(patientId,noteId){
    return '#record/'+encodeURIComponent(patientId)+'/outpatient/'+encodeURIComponent(noteId);
  }
  function isSupportedFile(file){
    return typeof file?.name==='string'&&Number.isSafeInteger(file.size)&&file.size>0&&file.size<=10_000_000
      &&extensions.some(ext=>file.name.toLowerCase().endsWith(ext));
  }
  const fieldLabels=Object.freeze({
    visit_time:'就诊时间',location:'就诊地点',chief_complaint:'主诉',present_illness:'现病史',
    past_history:'既往史',family_history:'家族史',medications:'用药',other_symptoms:'其他症状',tongue_pulse:'舌脉'
  });

  function originalIntegrityMessage(error){
    return (error.technical||error.message)==='Outpatient original failed integrity check'
      ? '门诊原件未通过完整性校验。请联系管理员核对原件，恢复后重试。' : '';
  }

  function originalDownload(el,api,panel,record,isCurrent){
    return attachmentDownload(el,api,record,isCurrent,'outpatient-records','下载原件 · '+record.filename,panel);
  }

  function jobOriginalDownload(el,api,record,label,isCurrent){
    return attachmentDownload(el,api,record,isCurrent,'jobs',label);
  }

  function attachmentDownload(el,api,record,isCurrent,scope,label,panel){
    const review=scope==='jobs';
    const group=el('div',null,review?'original-download job-original-download':'original-download outpatient-download');
    const action=el('button',label,'text-button'),status=el('span',null,'help');
    action.type='button';status.setAttribute('role','status');group.append(action,status);
    const active=()=>group.isConnected&&(!panel||panel.open)&&isCurrent();
    let pending=null;
    if(panel)panel.ontoggle=()=>{
      if(panel.open||!pending)return;
      pending.abort();pending=null;action.disabled=false;action.textContent=label;status.textContent='';
    };
    action.onclick=async()=>{
      if(pending||!active())return;
      const request=new AbortController();pending=request;
      action.disabled=true;status.textContent='正在读取原件…';
      const timer=setTimeout(()=>request.abort(),30_000);
      try{
        const response=await api(scope+'/'+encodeURIComponent(record.id)+'/source',undefined,request.signal,'attachment');
        if(pending!==request||!active())return;
        const length=response.headers.get('Content-Length');
        if(response.status!==200||Number(length)>10_000_000||
           (!review&&response.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase()!=='application/octet-stream')){
          throw new Error('Invalid attachment response');
        }
        const blob=await response.blob();
        if(pending!==request||!active())return;
        if(request.signal.aborted||!blob.size||blob.size>10_000_000||
           (length!==null&&!response.headers.get('Content-Encoding')&&Number(length)!==blob.size)){
          throw new Error('Incomplete attachment');
        }
        if(review){
          if(!/^[0-9a-f]{64}$/.test(record.sha)||!globalThis.crypto?.subtle)throw new Error('Job digest unavailable');
          const digest=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer());
          if(pending!==request||!active())return;
          if(request.signal.aborted)throw new Error('Download timed out');
          const hex=Array.from(new Uint8Array(digest),byte=>byte.toString(16).padStart(2,'0')).join('');
          if(hex!==record.sha)throw new Error('Job original failed integrity check');
        }
        const url=URL.createObjectURL(blob),link=el('a');
        try{link.href=url;link.download=record.filename;link.click();}
        finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
        action.textContent=label;status.textContent='已交给浏览器下载。';
      }catch(error){
        if(pending===request&&active()){
          action.textContent=review?'重试下载原始资料':'重试下载 · '+record.filename;
          const reason=error.technical||error.message;
          if(review&&reason==='Job original failed integrity check'){
            status.textContent='原件与上传时的校验值不一致。请联系管理员核对原件，恢复后重试。';
          }else if(review&&reason==='Job digest unavailable'){
            status.textContent='当前无法核验上传时的校验值。请在本机工作台重新打开这份资料。';
          }else status.textContent=originalIntegrityMessage(error)||(error.status===404?'未找到这份原件。':'原件下载失败，请重试。');
        }
      }finally{
        clearTimeout(timer);
        if(pending===request){pending=null;action.disabled=false;}
      }
    };
    return group;
  }

  function mount(host,ctx,state,isCurrent,ownsSession=isCurrent){
    const {el,api}=ctx;
    const button=(label,id,action,style='secondary')=>{
      const item=el('button',label,style);item.type='button';item.id=id;item.onclick=action;return item;
    };
    const field=(label,input)=>{
      const wrap=el('label');wrap.append(el('span',label),input);return wrap;
    };
    function draw(){
      if(!host.isConnected||!isCurrent())return;
      host.replaceChildren();
      if(ctx.outpatientIntakeAvailable===false){
        host.append(el('p','此工作台服务尚未启用门诊文件识别，请打开更新后的本地工作台。','department-help'));return;
      }
      if(state.saved){
        const result=el('p',state.target.name+'（'+state.saved.patient_id+'）的随访档案已更新。');
        const link=el('a','查看本次门诊记录','assistant-link');link.id='outpatient_saved_link';
        link.href=recordHref(state.saved.patient_id,state.saved.id);
        host.append(result,link,button('继续录入','outpatient_next',clear));return;
      }
      if(!state.preview)drawUpload();else drawReview();
    }
    // A task switch can remount the same unsaved review while a request is running.
    state.redraw=draw;
    function clear(){
      for(const key of Object.keys(state))if(key!=='redraw')delete state[key];
      state.redraw();
    }
    function errorText(error,stage){
      const integrity=originalIntegrityMessage(error);
      if(integrity)return integrity;
      const raw=String(error.technical||error.message||'');
      if(error.status===404&&stage==='recognize')return '当前服务尚未提供门诊文件识别，请打开更新后的本地工作台。';
      if(error.status===409&&/already confirmed/i.test(raw))return '这份原件已经归档，提交内容与已有记录不同。请返回患者档案核对。';
      if(error.status===409)return '记录或患者身份存在冲突。请核对原文中的编号、姓名和该文件已有的归档记录。';
      if(error.status===413)return '文件超过 10 MB，请选择较小的文件。';
      if(error.status===415)return '请选择 TXT、PNG 或 JPEG 文件。';
      if(error.status===422&&stage==='recognize')return '未能识别这份门诊记录。请选择文字清晰、仅含一次就诊的文件。';
      if(stage==='recognize'&&(error.status===503||/ocr|tesseract/i.test(raw)))return '本机文字识别暂不可用。可改用 TXT，或检查本机中文 OCR 配置。';
      if(error.status===422&&/date or time/i.test(raw))return '请输入有效的就诊日期或时间，如 2026-01-05 或 2026-01-05 09:30。';
      if(error.status===422)return '请检查就诊日期、患者身份和病历内容，再确认归档。';
      return error.localized?error.message:'操作未完成，请检查连接后重试。';
    }
    function startFile(selected){
      state.file=selected;state.pending=true;return recognize();
    }
    function openFile(selected){
      if(!isSupportedFile(selected)||ctx.outpatientIntakeAvailable===false||!host.isConnected||
          !isCurrent()||!ownsSession()||state.redraw!==draw||state.pending||state.saving||state.loading)return false;
      if(state.saved)clear();
      startFile(selected);return true;
    }
    function drawUpload(){
      const file=el('input');file.id='outpatient_file';file.type='file';file.accept=accept;
      file.onchange=()=>{
        const selected=file.files[0];if(!selected)return;
        state.request=null;state.loading=false;
        if(!isSupportedFile(selected)){
          state.file=null;state.pending=false;state.error='请选择非空的 TXT、PNG 或 JPEG 文件，大小限 10 MB。';
          state.redraw();return;
        }
        return startFile(selected);
      };
      host.append(field('选择门诊记录（TXT、PNG、JPEG），选好后自动识别',file));
      const note=el('p',state.loading?'正在本机识别 '+state.file.name+'…':state.error,state.error?'department-danger':'department-help');
      note.setAttribute('role','status');host.append(note);
      if(state.file&&state.error)host.append(button('重新识别 '+state.file.name,'outpatient_recognize',recognize,'primary'));
      if(state.file)host.append(button('移除文件','outpatient_remove_file',clear));
    }
    async function recognize(){
      if(!host.isConnected||!isCurrent()||!ownsSession()||!state.file||state.loading)return;
      const file=state.file,request=Symbol('recognize');state.request=request;state.loading=true;state.error='';state.redraw();
      try{
        let preview;
        if(file.listing_id){
          preview=await api('outpatient-records/recognize-local',{listing_id:file.listing_id,relative_path:file.relative_path});
        }else{
          const data=new FormData();data.append('file',file);preview=await api('outpatient-records/recognize',data);
        }
        if(state.request!==request||!ownsSession())return;
        state.preview=preview;state.fields={...preview.fields};state.file=null;
        state.create=false;state.newId=preview.patient_id||'';state.newName=preview.name||'';
        await loadRoster(preview);
      }catch(error){if(state.request===request&&ownsSession()){
        if(file.listing_id&&[403,404,409,410].includes(error.status)){
          state.file=null;state.pending=false;state.error='目录列表已失效或文件已变动，请重新发送文件夹路径，再选择文件。';
        }else state.error=errorText(error,'recognize');
      }}
      finally{if(state.request===request){state.loading=false;state.redraw();}}
    }
    async function loadRoster(preview){
      if(!ownsSession())return;
      state.roster=null;state.rosterError='';state.redraw();
      try{
        const result=await api('patient-registry');
        if(state.preview!==preview||!ownsSession())return;
        if(!Array.isArray(result.patients))throw Error('Invalid registry');
        state.roster=result.patients;
        const matched=preview.patient_id&&state.roster.find(p=>p.patient_id===preview.patient_id);
        if(matched&&(!preview.name||matched.name===preview.name))state.target=matched;
      }catch(error){if(state.preview===preview)state.rosterError='暂时无法读取随访患者库。已识别的内容保留在本页。';}
      if(state.preview===preview)state.redraw();
    }
    function drawReview(){
      const preview=state.preview,source=el('details',null,'outpatient-source');
      const original=originalDownload(el,api,source,preview,()=>isCurrent()&&ownsSession()&&state.preview===preview);
      source.append(el('summary','核对原文与上传原件'),el('pre',preview.text),original);
      host.append(el('h3','核对门诊记录'),el('p',preview.filename+' · '+(preview.method==='local-ocr'?'本机图片文字识别':'本机文本识别'),'department-help'),source);
      const editor=el('fieldset',null,'outpatient-editor');editor.disabled=Boolean(state.saving);
      const fields=el('div',null,'outpatient-fields');
      for(const [key,label] of Object.entries(fieldLabels)){
        const input=el(['visit_time','location'].includes(key)?'input':'textarea');
        input.id='outpatient_'+key;input.value=state.fields[key]||'';input.maxLength=18000;
        if(key==='visit_time'||key==='location')input.type='text';
        if(key==='visit_time')input.value=input.value.replace('T',' ');
        input.placeholder=key==='visit_time'?'YYYY-MM-DD 或 YYYY-MM-DD HH:MM':'原文未提及，可留空';
        input.oninput=()=>{state.fields[key]=input.value;update();};
        fields.append(field(key==='visit_time'?label+'（必填）':label,input));
      }
      const patientBox=el('section',null,'outpatient-patient'),status=el('p',null,'department-help');
      status.id='outpatient_target_status';status.setAttribute('role','status');
      const confirm=button(state.saving?'正在同步…':'确认并同步随访患者库','outpatient_confirm',save,'primary');
      const notice=el('p',state.error||'','department-danger');notice.setAttribute('role','status');
      const discard=button('放弃本次录入','outpatient_discard',()=>{
        if(!state.saving&&window.confirm('放弃这份尚未归档的门诊记录？'))clear();
      });
      function update(){
        const values=state.fields;
        const hasContent=Object.keys(fieldLabels).some(key=>!['location','visit_time'].includes(key)&&values[key]?.trim());
        const target=state.create?{patient_id:state.newId.trim(),name:state.newName.trim()}:state.target;
        let message='',valid=false;
        if(state.roster){
          const existing=target&&state.roster.find(p=>p.patient_id===target.patient_id);
          const inconsistent=target&&((preview.patient_id&&target.patient_id!==preview.patient_id)||(preview.name&&target.name!==preview.name));
          const conflict=preview.patient_id&&preview.name&&state.roster.some(p=>p.patient_id===preview.patient_id&&p.name!==preview.name);
          if(conflict||inconsistent)message='原文与随访患者库中的编号或姓名不一致，请核对原件。';
          else if(state.create&&existing)message='此编号已登记，请选择已有患者。';
          else if(!target?.name||!target?.patient_id)message='请选择已登记患者，或明确选择新建患者档案。';
          else{
            valid=/^[A-Za-z0-9_-]{3,64}$/.test(target.patient_id);
            message=valid?(state.create?'将新建并归档至：':'将归档至：')+target.name+'（'+target.patient_id+'）':'编号须为 3–64 位字母、数字、下划线或短横线。';
          }
        }
        if(valid&&!values.visit_time?.trim())message+='。请补充就诊日期。';
        else if(valid&&!hasContent)message+='。请至少录入一项临床内容。';
        status.textContent=message;
        confirm.disabled=Boolean(state.saving)||!valid||!hasContent||!values.visit_time?.trim();
      }
      function patientControls(){
        patientBox.replaceChildren(el('h3','关联随访患者'));
        if(preview.patient_id||preview.name){
          const identity=[preview.name,preview.patient_id].filter(Boolean).join(' · ');
          patientBox.append(el('p','原文身份：'+identity,'department-help'));
        }
        if(!state.roster){
          patientBox.append(el('p',state.rosterError||'正在读取随访患者库…','department-help'));
          if(state.rosterError)patientBox.append(button('重新读取患者库','outpatient_retry_registry',()=>loadRoster(preview)));
          update();return;
        }
        const existing=button('已登记患者','outpatient_existing_patient',()=>{state.create=false;patientControls();});
        const create=button('新建患者档案','outpatient_create_patient',()=>{state.create=true;patientControls();});
        existing.setAttribute('aria-pressed',String(!state.create));create.setAttribute('aria-pressed',String(state.create));
        const modes=el('div',null,'outpatient-modes');modes.append(existing,create);patientBox.append(modes);
        if(state.create){
          function identityInput(label,id,value,locked,change){
            const input=el('input');input.id=id;input.value=value;input.readOnly=Boolean(locked);input.autocomplete='off';
            input.oninput=()=>{change(input.value);update();};return field(label,input);
          }
          patientBox.append(identityInput('患者编号','outpatient_patient_id',state.newId,preview.patient_id,v=>{state.newId=v;}),
            identityInput('患者姓名','outpatient_name',state.newName,preview.name,v=>{state.newName=v;}));
        }else if(!preview.patient_id){
          const search=el('input');search.id='outpatient_patient_search';search.type='search';search.autocomplete='off';
          search.placeholder='按姓名或患者编号查找';search.value=state.query||'';
          const list=el('div',null,'outpatient-modes');
          function matches(){
            const term=search.value.trim().toLowerCase();
            const rows=state.roster.filter(p=>(!preview.name||preview.name===p.name)&&(p.name+' '+p.patient_id).toLowerCase().includes(term));
            list.replaceChildren();
            for(const p of rows.slice(0,8)){
              const choose=button(p.name+' · '+p.patient_id,'outpatient_pick_'+p.patient_id,()=>{state.target=p;matches();update();});
              choose.setAttribute('aria-pressed',String(state.target?.patient_id===p.patient_id));list.append(choose);
            }
            if(rows.length>8)list.append(el('p','已显示前 8 位，可继续输入以缩小范围。','department-help'));
            if(!rows.length)list.append(el('p','没有匹配的已登记患者。','department-help'));
          }
          search.oninput=()=>{state.query=search.value;state.target=null;matches();update();};
          patientBox.append(field('查找已登记患者',search),list);matches();
        }else if(!state.roster.some(p=>p.patient_id===preview.patient_id)){
          patientBox.append(el('p','患者库中没有这个编号。首次就诊可选择新建患者档案。','department-help'));
        }
        patientBox.append(status);update();
      }
      async function save(){
        update();if(!host.isConnected||!isCurrent()||confirm.disabled||state.saving||state.preview!==preview)return;
        const target=state.create?{name:state.newName.trim(),patient_id:state.newId.trim()}:state.target;
        const payload={patient_id:target.patient_id,name:target.name,create_patient:state.create,fields:{...state.fields}};
        payload.fields.visit_time=payload.fields.visit_time.trim().replace(/^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})$/,'$1T$2');
        state.saving=true;state.error='';state.redraw();
        try{
          const result=await api('outpatient-records/'+encodeURIComponent(preview.id)+'/confirm',payload);
          if(state.preview!==preview)return;
          state.saved=result;state.target=target;state.pending=false;
        }catch(error){if(state.preview===preview)state.error=errorText(error,'confirm');}
        finally{if(state.preview===preview){state.saving=false;state.redraw();}}
      }
      patientControls();
      editor.append(fields,patientBox,confirm,discard,notice);
      host.append(editor);
    }
    draw();return {openFile};
  }
  window.DepartmentOutpatientIntake=Object.freeze({accept,isSupportedFile,fieldLabels,recordHref,originalDownload,jobOriginalDownload,mount});
})();
