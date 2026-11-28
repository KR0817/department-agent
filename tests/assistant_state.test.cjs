/* State-level races use the real frontend module and a minimal DOM test double.
   Layout and browser behavior are verified separately in the local preview. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {webcrypto} = require('node:crypto');
const source = fs.readFileSync(path.join(__dirname,'../clinical/static/assistant.js'),'utf8');

function element(tag, text = '') {
  return {tag, text, children:[], value:'', dataset:{}, disabled:false, isConnected:true,
    append(...nodes){this.children.push(...nodes);},
    replaceChildren(...nodes){this.children=nodes;},
    prepend(...nodes){this.children.unshift(...nodes);},
    setAttribute(key,value){this[key]=value;},
    querySelector(tag){return descendants(this).slice(1).find(node=>node.tag===tag)||null;},
    click(){return this.onclick?.();},
    focus(){this.ownerDocument.activeElement=this;},
    scrollIntoView(){},
    get textContent(){return String(this.text||'')+this.children.map(n=>n.textContent||'').join('');},
    set textContent(value){this.text=value;this.children=[];}};
}
function find(root,id){if(root.id===id)return root;for(const node of root.children||[]){const found=find(node,id);if(found)return found;}return null;}
function label(root,text){if(root.tag==='button'&&root.text===text)return root;for(const node of root.children||[]){const found=label(node,text);if(found)return found;}return null;}
const descendants=node=>[node,...(node.children||[]).flatMap(descendants)];
function deferred(){let resolve;const promise=new Promise(done=>{resolve=done;});return {promise,resolve};}
async function browseLibrary(f){
  f.chooseTask('knowledge');
  const details=find(f.box,'assistant_library_details');
  details.open=true;details.ontoggle();await new Promise(done=>setImmediate(done));
}
async function fixture(handler, withDepartment=false) {
  const listeners={},requests=[],ownerDocument={activeElement:null};
  const el=(tag,text)=>Object.assign(element(tag,text),{ownerDocument});
  const box=el('main');
  const window={addEventListener(name,fn){listeners[name]=fn;},Department:{useAssistantRecords(){throw Error('Unexpected business handoff');}}};
  const runtime=vm.createContext({window,location:{hash:''},crypto:webcrypto,structuredClone,AbortController});
  if(withDepartment){
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../clinical/static/department.js'),'utf8'),runtime);
    window.Department={...window.Department};
  }
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../clinical/static/outpatient-intake.js'),'utf8'),runtime);
  vm.runInContext(source,runtime);
  const ctx={el,isCurrent:()=>true,api:async(path,body,signal)=>{
    requests.push({path,body,signal});if(path==='department/assistant/drafts'&&body===undefined)return {drafts:[]};
    return handler(path,body,signal);
  }};
  await window.DepartmentAssistant.render(box,ctx);
  const input=(id,value)=>{const control=find(box,id);assert.ok(control,id);control.value=value;control.oninput();};
  const chooseTask=key=>{
    const action=find(box,'assistant_task_'+key);
    assert.equal(action?.tag,'button','Expected a direct task button for '+key);
    return action.click();
  };
  const chooseOption=(id,key)=>{
    const group=find(box,id);
    assert.equal(group?.tag,'fieldset');
    const radio=find(group,id+'_'+key);
    assert.equal(radio?.type,'radio');
    for(const option of descendants(group).filter(node=>node.type==='radio'))option.checked=option===radio;
    radio.onchange();
  };
  const dirty=()=>{let prevented=false;listeners.beforeunload({preventDefault(){prevented=true;}});return prevented;};
  return {box,window,ctx,requests,input,chooseTask,chooseOption,intake:()=>chooseTask('intake'),dirty};
}

test('direct tasks open without planning; explicit auto routing preserves the intake draft',async()=>{
  const f=await fixture(async(path,body)=>{
    if(path==='department/assistant/plan')return {task:'cases',steps:[],needs_selection:false};
    if(body?.draft)return {revision:1};
    assert.fail('Unexpected request '+path);
  });
  const router=find(f.box,'assistant_router');
  assert.equal(router?.tag,'div');
  const input=find(router,'assistant_instruction'),page=descendants(f.box);
  assert.ok(input);assert.equal(find(router,'assistant_route').disabled,true);
  for(const key of ['intake','knowledge','cases','prescriptions']){
    const choice=find(f.box,'assistant_task_'+key);
    assert.equal(choice?.tag,'button');
    assert.ok(page.indexOf(input)<page.indexOf(choice));
  }
  const initialRequests=f.requests.length;
  f.chooseTask('intake');
  assert.ok(find(f.box,'assistant_text'));
  f.input('assistant_text','Synthetic visit in progress');
  f.chooseOption('assistant_origin','deidentified');
  assert.equal(f.requests.length,initialRequests);
  const instruction='Find a previously saved case';
  f.input('assistant_instruction',instruction);
  await find(f.box,'assistant_route').click();
  assert.equal(f.requests.at(-1).path,'department/assistant/plan');
  assert.equal(f.requests.at(-1).body.task,'auto');
  assert.equal(f.requests.at(-1).body.instruction,instruction);
  assert.equal(find(router,'assistant_instruction').value,instruction);
  assert.equal(String(find(f.box,'assistant_task_cases')['aria-pressed']),'true');
  assert.ok(find(f.box,'assistant_case_query'));
  f.chooseTask('intake');
  assert.equal(String(find(f.box,'assistant_task_cases')['aria-pressed']),'false');
  assert.equal(find(f.box,'assistant_text').value,'Synthetic visit in progress');
  assert.equal(find(f.box,'assistant_origin_deidentified').checked,true);
  await find(f.box,'assistant_save').click();
  const saved=f.requests.findLast(request=>request.body?.draft).body.draft;
  assert.equal(saved.task,'intake');
  assert.equal(saved.data_origin,'deidentified');
  assert.equal(saved.instruction,instruction);
});

test('one home submission answers the original question and links only eligible sources',async()=>{
  const question='干燥综合征诊断标准',reader='/api/department/knowledge/page/ft_'+'a'.repeat(24);
  const publication='https://pmc.ncbi.nlm.nih.gov/articles/PMC5650478/',doi='https://doi.org/10.1093/rheumatology/keae152';
  const f=await fixture(async(path,body)=>{
    if(path.endsWith('/plan'))return {task:'knowledge',steps:['ask'],needs_selection:false};
    assert.equal(path,'department/knowledge/ask');assert.deepEqual(Object.keys(body).sort(),['public_question','question']);
    assert.equal(body.question,question);assert.equal(body.public_question,true);
    return {status:'answered',origin:'knowledge_base',answer:'Synthetic bound answer',sources:[
      {title:'Sample source',quote:'Bound excerpt',reader_url:reader},
      {title:'Criteria paper',section:'Table 3',source_url:publication},
      {title:'Practice guideline',section:'Recommendations',reader_url:reader,source_url:doi},
      {title:'Practice guideline',section:'Dental prevention',reader_url:reader,source_url:doi},
      {title:'Invalid host',source_url:'https://pmc.ncbi.nlm.nih.gov.example.invalid/articles/PMC5650478/'},
      {title:'Invalid link parameter',source_url:publication+'?q=anything'},
      {title:'Invalid locator',quote:'Second excerpt',reader_url:'https://example.invalid/'}]};
  },true);
  const scope=find(f.box,'assistant_knowledge_scope');
  const visibleBeforeSending=!scope.hidden;
  f.input('assistant_instruction',question);
  const send=find(f.box,'assistant_route');
  await send.click();assert.equal(f.requests.filter(r=>r.path.endsWith('/ask')).length,1);
  assert.equal(visibleBeforeSending,true);
  assert.equal(find(f.box,'assistant_instruction').value,question);
  assert.equal(find(f.box,'assistant_knowledge_scope').hidden,false);assert.equal(send['aria-label'],'查询答案');
  const box=find(f.box,'assistant_knowledge_answer');assert.match(box.textContent,/科室知识库回答/);
  assert.match(box.textContent,/Bound excerpt/);
  assert.match(box.textContent,/原文位置：Table 3/);
  const links=descendants(box).filter(n=>n.tag==='a');
  const labels=descendants(box).filter(n=>n.tag==='summary').map(n=>n.textContent);
  assert.ok(labels.includes('Recommendations')&&labels.includes('Dental prevention'));
  assert.ok(box.textContent.includes('Practice guideline'));
  assert.deepEqual(links.map(n=>n.href),[reader,publication,reader,doi,reader,doi]);
  assert.deepEqual(links.slice(-2).map(n=>n.textContent),['科室库原文','公开原文']);
  assert.ok(links.every(n=>n.rel==='noopener noreferrer'));
  assert.equal(f.requests.some(r=>r.path.endsWith('/library')),false);
});

test('public source links target only verified ocular sections and keep the canonical citations',async()=>{
  const f=await fixture(path=>assert.fail('Unexpected request '+path),true);
  const catalog=JSON.parse(fs.readFileSync(path.join(__dirname,'../clinical/sjd_topics.json'),'utf8'));
  const ocular=catalog.topics.ocular_tests;
  const source=id=>{
    const reference=ocular.sources.find(item=>item.id===id);
    const publication=catalog.sources[id];
    return {title:publication.title,section:reference.section,source_url:publication.url};
  };
  const reader='/api/department/knowledge/section/ft_'+'a'.repeat(24);
  const methods={...source('sicca_eye_methods'),reader_url:reader},criteria=source('criteria');
  const sources=[methods,criteria,{...criteria,section:'Discussion'},{...methods,section:undefined},
    {...criteria,section:methods.section},{...criteria,source_url:criteria.source_url+'#T1'},
    {...criteria,source_url:'https://example.invalid/articles/PMC5650478/'}];
  const canonical=sources.map(item=>item.source_url);
  const box=element('section');
  f.window.DepartmentAssistant.renderKnowledgeAnswer(box,{status:'answered',origin:'knowledge_base',answer:ocular.answer,sources},f.ctx.el);
  const cards=box.children.filter(node=>node.tag==='details');
  assert.deepEqual(cards.map(card=>card.children.filter(n=>n.tag==='a').map(n=>n.href)),[
    [reader,'https://pmc.ncbi.nlm.nih.gov/articles/PMC3459675/#S4'],
    ['https://pmc.ncbi.nlm.nih.gov/articles/PMC5650478/#T3'],
    [criteria.source_url],[reader,methods.source_url],[criteria.source_url],[criteria.source_url+'#T1'],[]
  ]);
  assert.deepEqual(sources.map(item=>item.source_url),canonical);
});

test('knowledge submissions exclude other tasks, reject duplicates and discard replies after edit or logout',async()=>{
  const waits=[deferred(),deferred()],f=await fixture(path=>{
    assert.equal(path,'department/knowledge/ask');
    return waits.shift().promise;
  });
  f.intake();f.input('assistant_instruction','Prior sample intake question?');
  f.input('assistant_text','Invented intake source');f.chooseTask('knowledge');
  assert.equal(find(f.box,'assistant_instruction').value,'');
  const send=find(f.box,'assistant_route'),first=waits[0],second=waits[1];
  f.input('assistant_instruction','What is a confidence interval?');const pending=send.click();
  assert.equal(send.disabled,true);await send.click();
  const previousRequest=f.requests.at(-1);
  f.input('assistant_instruction','What is risk of bias?');assert.equal(previousRequest.signal.aborted,true);
  const current=send.click();
  first.resolve({status:'answered',origin:'kimi',answer:'stale',sources:[]});await pending;
  assert.equal(find(f.box,'assistant_knowledge_answer').textContent,'');assert.equal(send.disabled,true);
  f.window.DepartmentAssistant.clear();await f.window.DepartmentAssistant.render(f.box,f.ctx);
  second.resolve({status:'answered',origin:'kimi',answer:'late',sources:[]});await current;
  assert.equal(f.requests.filter(r=>r.path.endsWith('/ask')).length,2);
  assert.doesNotMatch(f.box.textContent,/stale|late|Invented intake/);
});

test('a colloquial home prompt is passed intact and never resubmitted when returning to Q&A',async()=>{
  const question='讲讲干燥综合征咋查',pending=deferred();
  const f=await fixture(async(path,body)=>{
    if(path.endsWith('/plan'))return {task:'knowledge',steps:['ask'],needs_selection:false};
    assert.equal(path,'department/knowledge/ask');assert.equal(body.question,question);return pending.promise;
  });
  f.input('assistant_instruction',question);const submitted=find(f.box,'assistant_route').click();
  await new Promise(done=>setImmediate(done));
  const ask=f.requests.at(-1);assert.equal(ask.path,'department/knowledge/ask');assert.equal(ask.signal.aborted,false);
  f.chooseTask('cases');assert.equal(ask.signal.aborted,true);
  pending.resolve({status:'answered',origin:'kimi',answer:'Stale answer',sources:[]});await submitted;
  f.chooseTask('knowledge');await f.window.DepartmentAssistant.render(f.box,f.ctx);
  assert.equal(find(f.box,'assistant_instruction').value,question);
  assert.equal(f.requests.filter(r=>r.path.endsWith('/ask')).length,1);
  assert.doesNotMatch(f.box.textContent,/Stale answer/);
});

test('Kimi output is distinguished from local sources and an unavailable API retains the question',async()=>{
  const replies=[{status:'answered',origin:'kimi',answer:'Synthetic public answer',sources:[]},
    {status:'unavailable',origin:null,answer:'',sources:[],reason:'api_key_missing'}];
  const f=await fixture(path=>{assert.equal(path,'department/knowledge/ask');return replies.shift();});
  f.chooseTask('knowledge');const send=find(f.box,'assistant_route'),box=find(f.box,'assistant_knowledge_answer');
  f.input('assistant_instruction','什么是比值比？');await send.click();assert.match(box.textContent,/Kimi 回答/);
  assert.equal(descendants(box).some(n=>n.tag==='a'),false);
  f.input('assistant_instruction','什么是队列研究？');await send.click();
  assert.match(box.textContent,/Kimi 尚未配置/);assert.doesNotMatch(box.textContent,/Synthetic public answer/);
  assert.equal(find(f.box,'assistant_instruction').value,'什么是队列研究？');
});

test('knowledge index failures, model configuration and rejected output have distinct feedback',async()=>{
  let reply;
  const f=await fixture(()=>{if(!reply)throw Object.assign(Error('fulltext_unavailable'),{status:503});return reply;});
  f.chooseTask('knowledge');f.input('assistant_instruction','什么是发病率？');
  const send=find(f.box,'assistant_route'),box=find(f.box,'assistant_knowledge_answer');
  await send.click();assert.match(find(f.box,'assistant_feedback').textContent,/知识库查询未能完成/);assert.equal(box.textContent,'');
  for(const [reason,message] of [['kimi_31_required',/kimi-k3.1-pro/],['invalid_model_output',/未通过校验/],
    ['api_authentication_failed',/当前密钥（401）/],['api_permission_denied',/拒绝访问（403）/],
    ['api_model_unavailable',/kimi-k3.1-pro/],['api_service_busy',/繁忙/]]){
    reply={status:'unavailable',origin:null,answer:'',sources:[],reason};await send.click();
    assert.match(box.textContent,message);
  }
});

test('Enter sends one task, leaving newline and IME confirmation to the text area',async()=>{
  const wait=deferred(),f=await fixture(()=>wait.promise);
  const input=find(f.box,'assistant_instruction'),send=find(f.box,'assistant_route');
  const plans=()=>f.requests.filter(r=>r.path.endsWith('/plan')).length;
  function enter(modifiers={}){
    let prevented=false;
    input.onkeydown({key:'Enter',...modifiers,preventDefault(){prevented=true;}});
    return prevented;
  }
  f.input('assistant_instruction','   ');enter();assert.equal(plans(),0);
  f.input('assistant_instruction','查文献依据');
  for(const modifiers of [{shiftKey:true},{isComposing:true},{keyCode:229}])assert.equal(enter(modifiers),false);
  assert.equal(plans(),0);
  assert.equal(enter(),true);assert.equal(send.disabled,true);
  enter({repeat:true});enter();assert.equal(plans(),1);
  wait.resolve({task:'auto',needs_selection:true,candidates:[]});
  await new Promise(done=>setImmediate(done));
  assert.equal(send.disabled,false);
  assert.match(find(f.box,'assistant_plan').textContent,/选择一个入口/);
  f.chooseTask('intake');assert.ok(find(f.box,'assistant_text'));
  assert.equal(input.value,'查文献依据');
});

test('typed folder paths use the directory API and only the selected relative path opens',async()=>{
  const paths=['first/note.txt','second/note.txt'],folder='F:\\示例-资料 有空格\\';
  const f=await fixture((path,body)=>{
    if(path==='outpatient-records/local-directory'){
      assert.equal(body.path,folder);return {listing_id:'folder-id',files:paths.map(relative_path=>({relative_path,name:'note.txt',size:80})),truncated:true};
    }
    if(path==='outpatient-records/recognize-local')return {id:'local-preview',fields:{},filename:'note.txt',text:'sample'};
    if(path==='patient-registry')return {patients:[]};
    if(body?.draft)return {revision:1};
    assert.fail('Unexpected request '+path);
  });
  assert.equal(find(f.box,'assistant_directory'),null);
  assert.equal(label(f.box,'＋')['aria-label'],'上传文件');
  f.input('assistant_instruction','Review a synthetic visit');
  f.input('assistant_instruction','"'+folder+'"');
  await find(f.box,'assistant_save').click();
  assert.equal(f.requests.findLast(r=>r.body?.draft).body.draft.instruction,'Review a synthetic visit');
  find(f.box,'assistant_instruction').onkeydown({key:'Enter',preventDefault(){}});
  await new Promise(done=>setImmediate(done));
  const queue=find(f.box,'assistant_file_list');
  assert.equal(find(f.box,'assistant_instruction').value,'Review a synthetic visit');
  assert.ok(label(queue,paths[0]));assert.ok(label(queue,paths[1]));
  assert.match(find(f.box,'assistant_file_notice').textContent,/部分结果/);
  label(queue,paths[1]).click();
  await new Promise(done=>setImmediate(done));
  const read=f.requests.find(r=>r.path==='outpatient-records/recognize-local');
  assert.equal(read.body.listing_id,'folder-id');assert.equal(read.body.relative_path,paths[1]);
  await find(f.box,'assistant_save').click();
  assert.equal(f.requests.findLast(r=>r.body?.draft).body.draft.instruction,'Review a synthetic visit');
  f.input('assistant_instruction','');
  await find(f.box,'assistant_save').click();
  assert.equal(f.requests.findLast(r=>r.body?.draft).body.draft.instruction,'');
  f.window.DepartmentAssistant.clear();await f.window.DepartmentAssistant.render(f.box,f.ctx);
  assert.equal(find(f.box,'assistant_file_list').hidden,true);
  const requestCount=f.requests.length;label(queue,paths[0]).click();assert.equal(f.requests.length,requestCount);
});

test('edits supersede a directory scan and network or multiline paths never reach task planning',async()=>{
  const wait=deferred(),f=await fixture(path=>{
    assert.equal(path,'outpatient-records/local-directory');return wait.promise;
  });
  f.input('assistant_instruction','/home/example/fixtures');
  const send=find(f.box,'assistant_route'),pending=send.click();
  f.input('assistant_instruction','different task');
  wait.resolve({listing_id:'old',files:[{name:'old.txt',relative_path:'old.txt',size:10}]});
  await pending;
  assert.equal(find(f.box,'assistant_file_list').hidden,true);
  const count=f.requests.length;
  for(const value of ['\\\\server\\share','//server/share','file://example/data','D:\\test\nextra','请读取 D:\\test']){
    f.input('assistant_instruction',value);await send.click();
    assert.match(find(f.box,'assistant_feedback').textContent,/路径/);assert.equal(f.requests.length,count);
  }
});

test('selecting a task supersedes an outstanding request to identify the task',async()=>{
  const wait=deferred();
  const f=await fixture(path=>{
    assert.equal(path,'department/assistant/plan');
    return wait.promise;
  });
  f.input('assistant_instruction','Find a synthetic study');
  const pending=find(f.box,'assistant_route').click();
  const plan=f.requests.at(-1);
  f.chooseTask('intake');
  assert.equal(plan.signal.aborted,true);
  f.input('assistant_text','Synthetic visit');
  wait.resolve({task:'knowledge',steps:[],needs_selection:false});
  await pending;
  assert.equal(String(find(f.box,'assistant_task_intake')['aria-pressed']),'true');
  assert.equal(find(f.box,'assistant_text').value,'Synthetic visit');
  assert.equal(find(f.box,'assistant_feedback').textContent,'');
});

test('editing while a save is in flight preserves new text and advances its base revision',async()=>{
  const wait=deferred();let writes=0;
  const f=await fixture(async(path,body)=>{writes++;if(writes===1)return wait.promise;return {revision:2};});
  f.input('assistant_instruction','Synthetic first draft');
  const pending=find(f.box,'assistant_save').onclick();
  f.input('assistant_instruction','Synthetic later edit');
  wait.resolve({revision:1});await pending;
  assert.equal(find(f.box,'assistant_instruction').value,'Synthetic later edit');
  assert.equal(f.dirty(),true);
  await find(f.box,'assistant_save').onclick();
  const saves=f.requests.filter(r=>r.body?.expected_revision!==undefined);
  assert.equal(saves[0].body.draft.instruction,'Synthetic first draft');
  assert.equal(saves[1].body.expected_revision,1);
  assert.equal(saves[1].body.draft.instruction,'Synthetic later edit');
  assert.equal(f.dirty(),false);
});

test('late recognition cannot reinstall candidates after source editing',async()=>{
  const wait=deferred();const f=await fixture(()=>wait.promise);f.intake();
  f.input('assistant_text','Synthetic original');
  const pending=find(f.box,'assistant_prepare').onclick();
  f.input('assistant_text','Synthetic changed source');
  wait.resolve({records:[],original_records:[],missing:[],supplements:[]});await pending;
  assert.equal(find(f.box,'assistant_handoff').disabled,true);
  assert.equal(find(f.box,'assistant_intake_result').children.some(n=>n.tag==='h3'),false);
});

test('logout aborts owned work and ignores a late save acknowledgement',async()=>{
  const wait=deferred();const f=await fixture(()=>wait.promise);
  f.input('assistant_instruction','Synthetic session content');
  const pending=find(f.box,'assistant_save').onclick();
  const request=f.requests.find(r=>r.body?.expected_revision===0);
  f.window.DepartmentAssistant.clear();assert.equal(request.signal.aborted,true);
  wait.resolve({revision:5});await pending;
  await f.window.DepartmentAssistant.render(f.box,f.ctx);
  assert.equal(find(f.box,'assistant_instruction').value,'');
  assert.equal(f.dirty(),false);
  assert.equal(find(f.box,'assistant_save_status').textContent.includes('5'),false);
});

test('a conflict retains edits and saves the explicit copy under a new identity',async()=>{
  let writes=0;
  const f=await fixture(async()=>{if(++writes===1)throw Object.assign(new Error('conflict'),{status:409});return {revision:1};});
  f.input('assistant_instruction','Synthetic retained edit');
  await find(f.box,'assistant_save').onclick();
  assert.equal(f.dirty(),true);
  const feedback=find(f.box,'assistant_feedback');assert.equal(feedback.children.at(-1).tag,'button');
  feedback.children.at(-1).click();await new Promise(resolve=>setImmediate(resolve));
  const saves=f.requests.filter(r=>r.body?.expected_revision!==undefined);
  assert.equal(saves.length,2);assert.notEqual(saves[0].path,saves[1].path);
  assert.equal(saves[1].body.expected_revision,0);
  assert.equal(saves[1].body.draft.instruction,'Synthetic retained edit');
  assert.equal(f.dirty(),false);
});

test('cancelling recognition discards even a successful late response',async()=>{
  const wait=deferred();const f=await fixture(()=>wait.promise);f.intake();
  f.input('assistant_text','Synthetic pending text');
  const pending=find(f.box,'assistant_prepare').onclick();
  find(f.box,'assistant_cancel').click();
  assert.equal(f.requests.at(-1).signal.aborted,true);
  wait.resolve({records:[],original_records:[],missing:[],supplements:[]});await pending;
  assert.equal(find(f.box,'assistant_intake_result').children.some(n=>n.tag==='h3'),false);
  assert.equal(find(f.box,'assistant_activity').textContent.includes('已取消'),true);
  assert.equal(find(f.box,'assistant_text').value,'Synthetic pending text');
});

test('guided fields reject empty answers, distinguish unavailable and preserve provenance',async()=>{
  const record={record_id:'REC-'+'a'.repeat(24),subject_code:'SYN-1',date:'2026-01-01',symptoms:'Synthetic',tongue:'',pulse:'',syndrome:'S',principle:'P',prescription:'H',source_sha256:'b'.repeat(64)};
  const f=await fixture(async(path,body)=>({records:[record],original_records:[record],supplements:body.supplements,
    missing:['tongue','pulse'].map(field=>body.supplements.find(s=>s.field===field)||{record_id:record.record_id,field,status:'not_asked',value:'',origin:'unknown'})}));
  f.intake();f.input('assistant_text','Synthetic source');await find(f.box,'assistant_prepare').click();
  const initialRequests=f.requests.length;
  await find(f.box,'assistant_next').click();assert.equal(f.requests.length,initialRequests);
  await find(f.box,'assistant_unavailable').click();
  assert.equal(find(f.box,'assistant_progress').textContent.includes('无法提供 1'),true);
  f.chooseOption('assistant_status_'+record.record_id+'_pulse','recorded');
  f.chooseOption('assistant_origin_'+record.record_id+'_pulse','clinician');
  f.input('assistant_value_'+record.record_id+'_pulse','Synthetic pulse observation');
  await find(f.box,'assistant_next').click();
  const supplement=f.requests.at(-1).body.supplements;
  assert.equal(supplement[0].status,'unavailable');assert.equal(supplement[0].value,'');
  assert.equal(supplement[1].origin,'clinician');assert.equal(supplement[1].value,'Synthetic pulse observation');
  assert.equal(find(f.box,'assistant_progress').textContent.includes('尚未记录 0'),true);
  assert.equal(find(f.box,'assistant_handoff').disabled,true);
});

test('historical recovery previews before loading and appends using the current base revision',async()=>{
  let savedBody,base=0;
  const f=await fixture(async(path,body)=>{
    if(body?.expected_revision!==undefined){savedBody=structuredClone(body.draft);base++;return {revision:base};}
    if(path.endsWith('/history'))return {versions:[{revision:1,saved_at:'2026-11-02T00:00:00Z'}],next_before:null};
    if(path.endsWith('/revisions/1'))return {revision:1,saved_at:'2026-11-02T00:00:00Z',draft:{...savedBody,instruction:'Historical synthetic title'}};
    throw Error('Unexpected request');
  });
  f.input('assistant_instruction','Current synthetic title');await find(f.box,'assistant_save').click();
  f.input('assistant_instruction','Second synthetic title');await find(f.box,'assistant_save').click();
  await find(f.box,'assistant_history_open').click();await label(f.box,'查看版本 1').click();
  assert.equal(find(f.box,'assistant_instruction').value,'Second synthetic title');
  find(f.box,'assistant_restore').click();await new Promise(resolve=>setImmediate(resolve));
  assert.equal(find(f.box,'assistant_instruction').value,'Historical synthetic title');assert.equal(f.dirty(),true);
  assert.equal(f.requests.filter(r=>r.path.endsWith('/plan')||r.path.endsWith('/ask')).length,0);
  await find(f.box,'assistant_save').click();
  const writes=f.requests.filter(r=>r.body?.expected_revision!==undefined);
  assert.equal(writes.at(-1).body.expected_revision,2);
  assert.equal(writes.at(-1).body.draft.instruction,'Historical synthetic title');
  assert.equal(find(f.box,'assistant_save_status').textContent.includes('3'),true);
});

test('historical recovery refuses to replace unsaved edits',async()=>{
  let savedBody;
  const f=await fixture(async(path,body)=>{
    if(body){savedBody=body.draft;return {revision:1};}
    if(path.endsWith('/history'))return {versions:[{revision:1,saved_at:'2026-11-02T00:00:00Z'}],next_before:null};
    return {revision:1,saved_at:'2026-11-02T00:00:00Z',draft:savedBody};
  });
  f.input('assistant_instruction','Saved title');await find(f.box,'assistant_save').click();
  await find(f.box,'assistant_history_open').click();await label(f.box,'查看版本 1').click();
  f.input('assistant_instruction','Unsaved title');find(f.box,'assistant_restore').click();
  assert.equal(find(f.box,'assistant_instruction').value,'Unsaved title');assert.equal(f.dirty(),true);
});

test('assistant library pages filtered sources without editing the draft or handing off a new source',async()=>{
  const sources=Array.from({length:65},(_,i)=>({
    id:'source-'+i,title:(i%15===0?'Other':'Topic')+' '+String(i).padStart(3,'0'),
    knowledge_category:i%5===0?'classics':'literature',retrieval_eligible:i!==32
  }));
  sources[30].fulltext_source_id='ft_'+'a'.repeat(24);
  sources[30].locator_url='/api/department/knowledge/page/'+sources[30].fulltext_source_id;
  const handoffs=[],saves=[];
  const f=await fixture(async(path,body)=>{
    if(path.endsWith('/assistant/library'))return {sources};
    if(body?.draft){saves.push(body.draft);return {revision:saves.length};}
    assert.fail('Unexpected request '+path);
  },true);
  f.window.Department.selectKnowledgeSource=id=>handoffs.push(id);
  await browseLibrary(f);
  await find(f.box,'assistant_save').click();
  assert.equal(f.dirty(),false);
  const cards=()=>descendants(find(f.box,'assistant_library')).filter(node=>node.tag==='article');
  const pager=(footer=false)=>descendants(f.box).find(node=>node.tag==='nav'&&node['aria-label']===
    (footer?'\u8d44\u6599\u5e93\u5e95\u90e8\u5206\u9875':'\u8d44\u6599\u5e93\u5206\u9875'));
  const previous=footer=>label(pager(footer),'\u4e0a\u4e00\u9875'),next=footer=>label(pager(footer),'\u4e0b\u4e00\u9875');
  const expectPage=rows=>assert.deepEqual(cards().map(card=>card.children.find(n=>n.tag==='h3').text),rows.map(row=>row.title));
  const choose=card=>card.children.find(node=>node.tag==='button');
  const baseline=f.requests.length;
  expectPage(sources.slice(0,30));
  const order=descendants(f.box);
  assert.ok(pager()&&pager(true),'Provide separately labelled navigation above and below the cards');
  assert.ok(order.indexOf(pager())<order.indexOf(cards()[0]));
  assert.ok(order.indexOf(pager(true))>order.indexOf(cards().at(-1)));
  assert.ok(previous().disabled&&previous(true).disabled);
  next().click();expectPage(sources.slice(30,60));
  const original=cards()[0].children.find(node=>node.tag==='a');
  assert.equal(original.href,sources[30].locator_url);
  assert.equal(original.target,'_blank');
  assert.equal(choose(cards()[2]),undefined);
  assert.ok(!previous(true).disabled&&!next(true).disabled);
  next(true).focus();next(true).click();expectPage(sources.slice(60));
  const heading=cards()[0].children.find(node=>node.tag==='h3');
  assert.equal(Number(heading.tabIndex??heading.tabindex),-1);
  assert.equal(f.box.ownerDocument.activeElement,heading);
  assert.ok(next().disabled&&next(true).disabled);
  previous().click();expectPage(sources.slice(30,60));
  assert.equal(f.dirty(),false);
  assert.deepEqual(handoffs,[]);
  assert.equal(f.requests.length,baseline);
  choose(cards()[0]).click();
  assert.equal(f.dirty(),true);
  assert.deepEqual(handoffs,[sources[30].fulltext_source_id]);
  await find(f.box,'assistant_save').click();
  assert.equal(saves.at(-1).context.knowledge_source_id,sources[30].fulltext_source_id);
  const afterSave=f.requests.length;
  previous(true).click();next().click();
  assert.equal(f.dirty(),false);
  assert.ok(cards()[0].textContent.includes('\u672c\u4efb\u52a1\u5df2\u9009\u62e9\u7684\u6765\u6e90'));
  choose(cards()[1]).click();
  assert.deepEqual(handoffs,[sources[30].fulltext_source_id,sources[31].id]);
  const filtered=sources.filter(row=>row.title.startsWith('Topic'));
  f.input('assistant_library_search','Topic');
  expectPage(filtered.slice(0,30));
  next().click();expectPage(filtered.slice(30));
  f.chooseOption('assistant_category','literature');
  const scoped=filtered.filter(row=>row.knowledge_category==='literature');
  expectPage(scoped.slice(0,30));
  next().click();expectPage(scoped.slice(30));
  for(const [query,rows] of [[sources[31].title,[sources[31]]],['No match',[]]]){
    f.input('assistant_library_search',query);expectPage(rows);
    for(const nav of [pager(),pager(true)])assert.ok(!nav||nav.hidden);
  }
  assert.equal(f.requests.length,afterSave);
});

test('assistant library resolves article links by identifier within the selected category',async()=>{
  const sources=[
    {id:'exact',title:'Study alpha',pmid:'9876543',doi:'10.9999/short(x)',knowledge_category:'literature',retrieval_eligible:true},
    {id:'longer',title:'Study alphabet',pmid:'98765432',doi:'10.9999/short(x)-extra',knowledge_category:'classics',retrieval_eligible:false},
    {id:'title',title:'Mention of 9876543 and 10.9999/short(x)',knowledge_category:'literature'}
  ];
  const f=await fixture(async(path,body)=>{
    if(path.endsWith('/assistant/library'))return {sources};
    if(body?.draft)return {revision:1};
    assert.fail('Unexpected request '+path);
  },true);
  const handoffs=[];
  f.window.Department.selectKnowledgeSource=id=>handoffs.push(id);
  await browseLibrary(f);
  await find(f.box,'assistant_save').click();
  const before=f.requests.length;
  const search=(query,indices)=>{
    f.input('assistant_library_search',query);
    const cards=descendants(find(f.box,'assistant_library')).filter(node=>node.tag==='article');
    assert.deepEqual(cards.map(card=>card.children.find(node=>node.tag==='h3').text),indices.map(i=>sources[i].title),query);
    return cards;
  };
  search('study alph',[0,1]);
  search('9876543',[0,1,2]);
  const doi='https://dx.doi.org/10.9999/SHORT%28x%29?ref=synthetic#record';
  search(doi,[0]);
  search('https://pubmed.ncbi.nlm.nih.gov/9876543/',[0]);
  const metadata=search('https://pubmed.ncbi.nlm.nih.gov/98765432/',[1])[0];
  assert.ok(!metadata.children.some(node=>node.tag==='button'));
  assert.equal(f.dirty(),false);
  f.chooseOption('assistant_category','classics');
  search(doi,[]);
  search('https://doi.org/10.9999/short(x)-extra',[1]);
  assert.deepEqual(handoffs,[]);
  assert.equal(f.requests.length,before);
});

test('assistant result cards display only the validated identifiers on each catalog record as text',async()=>{
  const title='Shared synthetic title mentioning PMID 9999999 and DOI 10.9999/title';
  const locator='/api/department/knowledge/section/ft_'+'a'.repeat(24);
  const records=[
    {pmid:'9876543',doi:'https://dx.doi.org/10.9999/Mixed%28Case%29?src=test#cite',retrieval_eligible:true,locator_url:locator},
    {pmid:9876544,doi:'invalid',retrieval_eligible:false},
    {pmid:'ABC',doi:'10.9999/OnlyDOI'},
    {pmid:'01234',doi:'10.9999/invalid suffix'},
    {}
  ];
  const sources=records.map((row,i)=>({id:'id-'+i,title,year:2024,knowledge_category:'literature',...row}));
  const f=await fixture(async path=>{
    assert.equal(path,'department/assistant/library');
    return {sources};
  },true);
  await browseLibrary(f);
  const cards=descendants(find(f.box,'assistant_library')).filter(node=>node.tag==='article');
  assert.equal(cards.length,sources.length);
  const expected=[['9876543','10.9999/Mixed(Case)'],['9876544',null],[null,'10.9999/OnlyDOI'],[null,null],[null,null]];
  for(const [i,card] of cards.entries()){
    assert.ok(card.textContent.includes(title));
    const details=card.textContent.replace(title,'');
    for(const [label,value] of [['PMID',expected[i][0]],['DOI',expected[i][1]]]){
      if(value)assert.ok(details.includes(label+' '+value),'Expected '+label+' '+value);
      else assert.ok(!details.includes(label),'Unexpected '+label+' on card '+i);
    }
    assert.ok(!details.includes('doi.org/'));
    const nodes=descendants(card);
    assert.deepEqual(nodes.filter(node=>node.tag==='a').map(node=>node.href),i===0?[locator]:[]);
    assert.equal(nodes.some(node=>node.tag==='button'),i===0);
  }
  assert.deepEqual(f.requests.map(row=>row.path),['department/assistant/drafts','department/assistant/library']);
});

test('assistant library distinguishes reading access from question-answering eligibility',async()=>{
  const locator='/api/department/knowledge/section/ft_'+'a'.repeat(24);
  const sources=[
    {id:'readable',access:'local_fulltext_xml',locator_url:locator},
    {id:'abstract',access:'abstract_only'},
    {id:'unrecognized',access:'unknown',locator_url:'https://example.invalid/page'},
    {id:'metadata',access:'metadata_only'},
    {id:'unavailable-reader',access:'fulltext_pdf',locator_url:'/unregistered-reader'},
    {id:'indexed',access:'local_fulltext_pdf',retrieval_eligible:true,fulltext_source_id:'ft_'+'b'.repeat(24)}
  ].map(record=>({title:record.id,knowledge_category:'literature',retrieval_eligible:false,...record}));
  const f=await fixture(async path=>{
    assert.equal(path,'department/assistant/library');return {sources};
  },true);
  const handoffs=[];
  f.window.Department.selectKnowledgeSource=id=>handoffs.push(id);
  await browseLibrary(f);
  const cards=descendants(find(f.box,'assistant_library')).filter(node=>node.tag==='article');
  const actions=(card,tag)=>descendants(card).filter(node=>node.tag===tag);
  assert.equal(cards.length,sources.length);
  assert.deepEqual(actions(cards[0],'a').map(node=>node.href),[locator]);
  for(const [index,marker] of [[0,'\u5168\u6587'],[1,'\u6458\u8981']]){
    assert.ok(cards[index].textContent.includes(marker));
    assert.ok(cards[index].textContent.includes('\u672a\u7eb3\u5165\u95ee\u7b54\u68c0\u7d22'));
  }
  for(const card of cards.slice(1))assert.equal(actions(card,'a').length,0);
  for(const card of cards.slice(0,-1))assert.equal(actions(card,'button').length,0);
  for(const card of cards.slice(2,-1)){
    assert.ok(card.textContent.includes('\u767b\u8bb0'));
    assert.doesNotMatch(card.textContent,/\u9605\u8bfb\u539f\u6587|\u5168\u6587\u53ef\u8bfb/);
  }
  assert.deepEqual(handoffs,[]);
  actions(cards.at(-1),'button')[0].click();
  assert.deepEqual(handoffs,[sources.at(-1).fulltext_source_id]);
  assert.deepEqual(f.requests.map(row=>row.path),['department/assistant/drafts','department/assistant/library']);
});
