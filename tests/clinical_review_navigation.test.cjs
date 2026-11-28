/* Workbench navigation with synthetic job responses and no external requests. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require('../frontend/node_modules/jsdom');

const staticDir = path.join(__dirname, '../clinical/static');
const html = fs.readFileSync(path.join(staticDir, 'index.html'), 'utf8');
const app = fs.readFileSync(path.join(staticDir, 'app.js'), 'utf8');

async function openJob(t, job) {
  const dom = new JSDOM(html, {runScripts:'outside-only', url:'http://127.0.0.1:19999'});
  t.after(() => dom.window.close());
  const w = dom.window, doc = w.document;
  w.HTMLElement.prototype.scrollIntoView = function() {};
  w.eval(fs.readFileSync(path.join(staticDir,'outpatient-intake.js'),'utf8'));
  const replies = {
    '/api/auth/state':{authenticated:true,user:{username:'synthetic',role:'staff'}},
    '/api/status':{mode:'synthetic-demo',fields:{igg:'IgG'}},
    '/api/patient-registry':{patients:[]}, '/api/jobs?limit=101':[job], '/api/jobs/sample':job
  };
  const requests = [];
  w.fetch = async (url, options) => {
    requests.push([url, options.method]);
    assert.ok(Object.hasOwn(replies, url), 'Unexpected request ' + url);
    return {ok:true, json:async () => structuredClone(replies[url])};
  };
  await w.eval('(async () => {' + app + '\n})()');
  doc.querySelector('#jobs button').click();
  await new Promise(resolve => setImmediate(resolve));
  return {w, doc, requests};
}

test('field navigation and focused cards identify separate source events on the same date', async t => {
  const day = '2026-10-02', singleDay = '2026-10-03';
  const fields = ['morning','batch-a','batch-b','evening','morning'].map((event, i) => ({
    id:'field-' + i, date:i === 4 ? singleDay : day, event_id:event,
    original:{code:'igg', value:String(10 + i), unit:'g/L', quote:'Synthetic measurement ' + i},
    decision:i === 2 ? {action:'defer', revision:1, reason:'Synthetic reason'} : null
  }));
  const job = {id:'sample', filename:'synthetic.csv', state:'review', review_revision:1,
    candidate:{name:'Synthetic subject',patient_id:'SIM-TEST',model:'deterministic-csv'}, fields};
  const {w, doc, requests} = await openJob(t,job);
  const picker = doc.querySelector('#review_field_picker'), filter = doc.querySelector('#review_field_filter');
  assert.ok(picker, 'Selecting the synthetic job should open its review fields');
  const options = [...picker.options];
  assert.deepEqual(options.map(option => option.value), fields.map(field => field.id));
  const requestCount = requests.length;
  const names = options.map(option => option.textContent);
  const separator = ' \u00b7 ';
  assert.equal(names[0], [day,'\u4e0a\u5348\u5c31\u8bca','IgG'].join(separator));
  assert.equal(names[3], [day,'\u665a\u95f4\u5c31\u8bca','IgG'].join(separator));
  assert.equal(names[4], [singleDay,'IgG'].join(separator));
  for (const index of [1, 2]) {
    assert.match(names[index], /^2026-10-02 \u00b7 \u6765\u6e90\u4e8b\u4ef6 \d+ \u00b7 IgG$/);
    const group = doc.querySelector('[data-field-id="field-' + index + '"]').closest('.visit');
    assert.ok(group.querySelector('details').textContent.includes(fields[index].event_id));
  }
  assert.equal(new Set(names).size, fields.length);
  for (const option of options) {
    picker.value = option.value;
    picker.dispatchEvent(new w.Event('change'));
    doc.querySelector('#review_field_jump').click();
    assert.equal(doc.activeElement.dataset.fieldId, option.value);
    assert.equal(doc.activeElement.getAttribute('aria-label'), option.textContent);
  }
  filter.value = 'defer';
  filter.dispatchEvent(new w.Event('change'));
  assert.deepEqual([...picker.options].map(option => [option.value,option.textContent]), [[fields[2].id,names[2]]]);
  doc.querySelector('#review_field_jump').click();
  assert.equal(doc.activeElement.dataset.fieldId, fields[2].id);
  assert.equal(requests.length, requestCount);
});

const header = 'patient_id,name,visit_date,event_id,code,value,unit,source_note';
const firstRow = 'SIM-TEST,Example,2026-10-02,am,igg,14,g/L,<img src=x>';
const conflictingRow = firstRow.replace(',14,',',15,');
const prefix = '# SJD-SYNTHETIC\r\n\r\n' + header + '\n';
const beforeConflict = prefix + firstRow + '\r' + firstRow + '\u0085# synthetic note\u2028\n';
const conflictJob = {id:'sample',filename:'fixture.csv',suffix:'.csv',method:'digital-text',state:'blocked',
  error:'CSV conflict for field igg on lines 4 and 8',text:beforeConflict + conflictingRow + '\r\n'};
const lineLabel = line => '\u5b9a\u4f4d\u7b2c ' + line + ' \u884c';

async function openReviewSave(t,correction=false) {
  const fields=['one','two'].map(id=>({id,date:'2026-11-01',event_id:id,
    original:{code:'igg',value:'10',unit:'g/L',quote:'IgG: 10 g/L'}}));
  if(correction){
    fields[0].archive={state:'archived',revision:1,observation:'Observation/synthetic'};
    fields[0].decision={...fields[0].original,action:'accept',revision:1};
  }
  const job={id:'sample',filename:'synthetic.csv',state:correction?'published':'review',version:'v1',review_revision:1,
    text:'2026-11-01; IgG: 10 g/L; IgG: 11 g/L; IgG: 12 g/L',fields,
    candidate:{name:'Example',patient_id:'SIM-TEST',model:'deterministic-csv'}};
  const {doc,w}=await openJob(t,job);
  const fetch=w.fetch,writes=[];
  w.fetch=(path,options)=>{
    if(options.method!=='POST')return fetch(path,options);
    const body=JSON.parse(options.body);
    return new Promise(resolve=>writes.push({path,body,finish(accepted){
      if(accepted){
        assert.equal(body.review_revision,job.review_revision);
        const field=fields.find(f=>f.id===body.field_id);
        field.decision={...body,revision:++job.review_revision};
        if(correction)field.decision.correction_of=field.archive.observation;
      }
      resolve({ok:accepted,status:accepted?200:422,json:async()=>accepted?structuredClone(job):{detail:'Synthetic rejection'}});
    }}));
  };
  const card=(id='one')=>doc.querySelector('[data-field-id="'+id+'"]');
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const type=(input,value)=>{
    assert.ok(!input.matches(':disabled')&&!input.readOnly&&!input.closest('[hidden]'),'The operator must be able to edit this control');
    input.value=value;input.dispatchEvent(new w.Event('input',{bubbles:true}));
  };
  const editor=()=>card().querySelector('.field-review');
  const edit=value=>{
    type(editor().querySelector('.value-unit input'),value);
    type(editor().querySelector('.edit-fields textarea'),'IgG: '+value+' g/L');
    type(editor().querySelector('label textarea[rows="2"]'),'Verify '+value);
  };
  const save=()=>editor().querySelector('button[type="submit"]').click();
  return {w,doc,job,card,writes,settle,type,editor,edit,save};
}

for(const accepted of [true,false]){
  test('edits typed during a '+(accepted?'successful':'failed')+' field save require their own submission',async t=>{
    const {w,doc,card,writes,settle,type,editor,edit,save}=await openReviewSave(t);
    card('two').querySelector('[data-action="defer"]').click();
    type(card('two').querySelector('textarea[rows="2"]'),'Other field draft');
    card().querySelector('[data-action="modify"]').click();
    edit('11');save();edit('12');save();
    type(card('two').querySelector('textarea[rows="2"]'),'Updated other field draft');
    const reason=()=>editor().querySelector('textarea[rows="2"]');
    reason().focus();reason().setSelectionRange(2,5);
    const expected=(value,revision)=>({version:'v1',review_revision:revision,field_id:'one',action:'modify',
      value,unit:'g/L',quote:'IgG: '+value+' g/L',reason:'Verify '+value});
    assert.deepEqual(writes.map(({path,body})=>[path,body]),[['/api/jobs/sample/review',expected('11',1)]]);
    writes[0].finish(accepted);await settle();
    assert.equal(doc.activeElement,reason());
    assert.deepEqual([reason().selectionStart,reason().selectionEnd],[2,5]);
    if(accepted)assert.match(card().querySelector('.saved-decision').textContent,/11 g\/L/);
    doc.querySelector('#jobs button').click();await settle();
    const filter=doc.querySelector('#review_field_filter');
    filter.value='draft';filter.dispatchEvent(new w.Event('change'));
    const draftIds=()=>Array.from(doc.querySelector('#review_field_picker').options,o=>o.value);
    assert.deepEqual(draftIds(),['one','two']);
    assert.equal(editor().querySelector('.value-unit input').value,'12');
    assert.equal(editor().querySelector('.edit-fields textarea').value,'IgG: 12 g/L');
    assert.equal(editor().querySelector('textarea[rows="2"]').value,'Verify 12');
    assert.equal(card('two').querySelector('textarea[rows="2"]').value,'Updated other field draft');
    assert.equal(writes.length,1);
    save();assert.deepEqual(writes.map(({body})=>body),[expected('11',1),expected('12',accepted?2:1)]);
    assert.equal(writes[1].path,'/api/jobs/sample/review');
    writes[1].finish(true);await settle();
    assert.match(card().querySelector('.saved-decision').textContent,/12 g\/L/);
    assert.deepEqual(draftIds(),['two']);
    assert.equal(writes.length,2);
  });
}

test('an archived correction keeps editable input on retry and exposes only its accepted values after saving',async t=>{
  const {doc,card,writes,settle,editor,edit,save}=await openReviewSave(t,true);
  [...card().querySelectorAll('button')].find(node=>node.textContent==='\u66f4\u6b63\u5df2\u5f52\u6863\u503c').click();await settle();
  edit('11');save();
  const locked=()=>[...editor().querySelectorAll('input,textarea')].every(node=>node.matches(':disabled')||node.readOnly);
  assert.ok(locked(),'A pending correction must not silently accept edits it will hide');
  doc.querySelector('#jobs button').click();await settle();
  assert.ok(locked(),'Reopening the same pending correction must keep its controls locked');
  writes[0].finish(false);await settle();
  assert.ok(editor().querySelector('.form-feedback.error')?.textContent.trim(),'The open correction must show why saving failed');
  assert.equal(editor().querySelector('.value-unit input').value,'11');
  edit('12');save();
  assert.deepEqual(writes.map(({path,body})=>[path,body.review_revision,body.value]),
    [['/api/jobs/sample/correction',1,'11'],['/api/jobs/sample/correction',1,'12']]);
  writes[1].finish(true);await settle();
  assert.equal(editor(),null);
  assert.match(card().querySelector('.saved-decision').textContent,/12 g\/L/);
  assert.equal(writes.length,2);
});

const discardDraft=card=>[...card.querySelectorAll('button')].find(node=>node.textContent==='放弃此字段草稿');

test('a remote partial archive keeps field drafts readable and resumes the frozen plan only after separate confirmation',async t=>{
  const {doc,w,job,card,writes,settle,type,edit}=await openReviewSave(t);
  card().querySelector('[data-action="modify"]').click();edit('12');
  type(card().querySelectorAll('.value-unit input')[1],'mg/L');
  type(card().querySelector('.edit-fields textarea'),'Local excerpt: 12 mg/L');
  card('two').querySelector('[data-action="defer"]').click();
  const oldForm=card('two').querySelector('form'),oldReason=oldForm.querySelector('textarea[rows="2"]');
  type(oldReason,'Local hold for source check');
  const oldCancel=oldForm.querySelector('.form-actions button[type="button"]');
  const filter=()=>doc.querySelector('#review_field_filter'),picker=()=>doc.querySelector('#review_field_picker');
  filter().value='draft';filter().dispatchEvent(new w.Event('change'));
  const progress={one:{state:'archived',observation:'Observation/synthetic-first',revision:4},two:{state:'failed'}};
  job.state='partial';job.review_revision=4;
  job.publication={state:'partial',revision:4,followup_days:31,plan:{accept_defaults:false},progress:{fields:progress}};
  for(const field of job.fields){
    field.decision={...field.original,revision:4,action:'accept',reason:'Saved by second reviewer'};
    field.archive=progress[field.id];
  }
  const refresh=()=>[...doc.querySelectorAll('#content button')].find(b=>b.textContent==='刷新最新状态').click();
  refresh();await settle();
  const ids=()=>Array.from(picker().options,o=>o.value);
  assert.deepEqual(ids(),['one','two']);
  const local=id=>{
    const button=discardDraft(card(id));
    assert.ok(button,'Every retained field draft must be readable and independently discardable');
    return button.closest('aside');
  };
  const first=local('one');
  const entered=panel=>Array.from(panel.querySelectorAll('dd'),item=>item.textContent);
  assert.deepEqual(entered(first),['修改后接受','12','mg/L','Local excerpt: 12 mg/L','Verify 12']);
  assert.match(card().querySelector('.saved-decision').textContent,/Saved by second reviewer/);
  assert.deepEqual(entered(local('two')),['暂缓','Local hold for source check']);
  assert.equal(doc.querySelector('#content .field-review'),null);
  const staleDiscard=discardDraft(card('two'));
  refresh();await settle();staleDiscard.click();oldCancel.click();
  oldReason.value='Detached edit';oldReason.dispatchEvent(new w.Event('input',{bubbles:true}));
  oldForm.requestSubmit();await settle();
  assert.deepEqual(ids(),['one','two']);
  assert.match(local('two').textContent,/Local hold for source check/);
  assert.doesNotMatch(local('two').textContent,/Detached edit/);
  const acknowledgment=()=>doc.querySelector('#reviewed'),resume=()=>doc.querySelector('#archive_button');
  acknowledgment().click();resume().click();
  discardDraft(card('one')).click();await settle();
  assert.equal(discardDraft(card('one')),undefined);assert.deepEqual(ids(),['two']);
  assert.equal(acknowledgment().checked,false);
  doc.querySelector('#review_field_jump').click();assert.equal(doc.activeElement,card('two'));
  assert.match(local('two').textContent,/Local hold for source check/);
  acknowledgment().click();discardDraft(card('two')).click();await settle();
  assert.deepEqual(ids(),[]);assert.equal(acknowledgment().checked,false);assert.equal(resume().disabled,true);
  resume().click();assert.deepEqual(writes,[]);
  const approvals=[],originalFetch=w.fetch;
  w.fetch=(path,options)=>{
    if(path!=='/api/jobs/sample/approve')return originalFetch(path,options);
    approvals.push([options.method,JSON.parse(options.body)]);
    return Promise.resolve({ok:true,json:async()=>({})});
  };
  acknowledgment().click();assert.equal(resume().disabled,false);assert.deepEqual(approvals,[]);
  resume().click();await settle();
  assert.deepEqual(approvals,[['POST',{version:'v1',review_revision:4,reviewed:true,followup_days:31,accept_defaults:false}]]);
  assert.deepEqual(writes,[]);
});

test('a regular draft on a remotely archived field stays separate from a new correction',async t=>{
  const {doc,job,card,writes,settle,edit}=await openReviewSave(t);
  card().querySelector('[data-action="modify"]').click();edit('12');
  job.state='published';job.review_revision=2;
  job.publication={state:'published',revision:2,followup_days:30,plan:{accept_defaults:true}};
  for(const field of job.fields){
    field.decision={...field.original,action:'accept',revision:2};
    field.archive={state:'archived',revision:2,observation:'Observation/'+field.id};
  }
  doc.querySelector('#jobs button').click();await settle();
  assert.equal(card().querySelector('.field-review'),null,'A regular draft cannot save into an archived field');
  assert.match(card().textContent,/Verify 12/);discardDraft(card()).click();await settle();
  assert.doesNotMatch(card().textContent,/Verify 12/);
  const correct=[...card().querySelectorAll('button')].find(node=>node.textContent==='更正已归档值');
  assert.ok(correct);correct.click();await settle();
  assert.equal(card().querySelector('.value-unit input').value,'10');
  assert.equal(card().querySelector('textarea[rows="2"]').value,'');
  assert.deepEqual(writes,[]);
});

test('an unsaved correction stays tied to the archived observation on which it was started',async t=>{
  const {doc,job,card,writes,settle,edit,editor}=await openReviewSave(t,true);
  const correct=()=>[...card().querySelectorAll('button')].find(node=>node.textContent==='更正已归档值');
  const refresh=async()=>{doc.querySelector('#jobs button').click();await settle();};
  correct().click();await settle();edit('12');
  job.review_revision=2;
  job.fields[1].decision={...job.fields[1].original,action:'accept',revision:2};
  job.fields[1].archive={state:'archived',revision:2,observation:'Observation/other-field'};
  await refresh();
  assert.equal(editor().querySelector('.value-unit input').value,'12');
  assert.equal(discardDraft(card()),undefined,'Publication on the other field must not invalidate this correction');
  job.review_revision=3;
  job.fields[0].decision={...job.fields[0].original,action:'modify',revision:3,value:'17',
    quote:'IgG: 17 g/L',reason:'Remote correction',correction_of:'Observation/synthetic'};
  job.fields[0].archive={state:'archived',revision:3,observation:'Observation/new-version'};
  await refresh();
  assert.equal(editor(),null,'An old correction must not retarget a newly archived observation');
  const discard=discardDraft(card());
  assert.ok(discard);
  assert.deepEqual([...discard.closest('aside').querySelectorAll('dd')].map(item=>item.textContent),
    ['更正已归档值','12','g/L','IgG: 12 g/L','Verify 12']);
  assert.match(card().querySelector('.saved-decision').textContent,/17 g\/L/);
  discard.click();await settle();correct().click();await settle();
  assert.equal(editor().querySelector('.value-unit input').value,'17');
  assert.equal(editor().querySelector('.edit-fields textarea').value,'IgG: 17 g/L');
  assert.equal(editor().querySelector('textarea[rows="2"]').value,'');
  edit('11');
  job.review_revision=4;job.fields[0].archive.revision=4;job.fields[0].decision.revision=4;
  await refresh();
  assert.equal(editor(),null,'A newer revision of the same archived observation must also require a fresh correction');
  assert.deepEqual(writes,[]);
});

async function openQueue(t,getJobs,capabilities={},details={},hash='') {
  const dom=new JSDOM(html,{runScripts:'outside-only',url:'http://127.0.0.1:19999'+hash});
  t.after(()=>dom.window.close());
  const w=dom.window, doc=w.document, intervals=new Map(), requests=[], searches=[], calls=[];
  w.HTMLElement.prototype.scrollIntoView=function(){};
  w.eval(fs.readFileSync(path.join(staticDir,'outpatient-intake.js'),'utf8'));
  w.setInterval=(callback,delay)=>{intervals.set(delay,callback);return delay;};
  const responses={
    '/api/auth/state':{authenticated:true,user:{username:'synthetic',role:'staff'}},
    '/api/status':{mode:'synthetic-demo',fields:{},...capabilities},'/api/patient-registry':{patients:[]},'/api/auth/logout':{},
    ...details
  };
  w.fetch=async (path,options)=>{
    calls.push([path,options.method]);
    const url=new URL(path,w.location.origin);
    if(url.pathname==='/api/jobs'){
      requests.push(url);assert.equal(options.method,'GET');
      const data=await getJobs(url.searchParams);
      return {ok:true,json:async()=>data};
    }
    if(url.pathname==='/api/jobs/search'){
      const body=JSON.parse(options.body);
      searches.push({url:url.pathname+url.search,method:options.method,body});
      const data=await getJobs(body);
      return {ok:true,json:async()=>data};
    }
    assert.ok(Object.hasOwn(responses,path),'Unexpected request '+path);
    if(typeof responses[path]==='function')return responses[path](options);
    return {ok:true,json:async()=>responses[path]};
  };
  await w.eval('(async () => {'+app+'\n})()');
  return {w,doc,intervals,requests,searches,calls};
}

test('review queue verifies the saved bytes on old and new servers and ignores late downloads',async t=>{
  const {createHash,webcrypto}=require('node:crypto');
  const good=Buffer.from('synthetic A'),bad=Buffer.from('synthetic B');
  const jobs=['first','second'].map(id=>({id,filename:id+'.txt',state:'queued',fields:[],
    sha:createHash('sha256').update(good).digest('hex')}));
  const attachment=bytes=>new Response(bytes,{headers:{'Content-Type':'text/plain','Content-Length':String(bytes.length)}});
  let source=()=>attachment(bad);
  const {w,doc,calls}=await openQueue(t,()=>jobs,{},{
    '/api/jobs/first':jobs[0],'/api/jobs/second':jobs[1],
    '/api/jobs/first/source':()=>source(),'/api/jobs/second/source':()=>source(),
    '/api/jobs/first/source-map':{pages:[]}
  });
  let digest=(...args)=>webcrypto.subtle.digest(...args);
  Object.defineProperty(w.crypto,'subtle',{value:{digest:(...args)=>digest(...args)}});
  w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event('close'));};
  const blobs=[],downloads=[];
  w.URL.createObjectURL=blob=>{blobs.push(blob);return 'blob:synthetic';};
  w.URL.revokeObjectURL=()=>{};
  w.HTMLAnchorElement.prototype.click=function(){downloads.push(this.download);};
  const settle=()=>new Promise(done=>setImmediate(done));
  doc.querySelector('#jobs button').click();await settle();
  const detail=()=>doc.querySelector('.source-actions .job-original-download');
  assert.ok(detail(),'The detail must handle a rejected download without navigating');
  const action=detail().querySelector('button'),message=detail().querySelector('[role=status]');
  await action.onclick();
  assert.match(message.textContent,/校验值不一致/);
  assert.match(action.textContent,/重试/);
  assert.equal(blobs.length,0);
  source=()=>Response.json({detail:'Job original failed integrity check'},{status:409});
  await action.onclick();
  assert.match(message.textContent,/校验值不一致/);
  source=()=>Response.json({detail:'Job original not found'},{status:404});
  await action.onclick();
  assert.match(message.textContent,/未找到这份原件/);
  let read=false;
  source=()=>({ok:true,status:200,headers:new Headers({'Content-Type':'text/plain','Content-Length':'10000001'}),
    blob:async()=>{read=true;return new Blob([good]);}});
  await action.onclick();
  assert.equal(read,false);
  source=()=>attachment(good);
  await action.onclick();
  assert.deepEqual(downloads,['first.txt']);
  assert.deepEqual(Buffer.from(await blobs[0].arrayBuffer()),good);
  await [...doc.querySelectorAll('.source-actions button')].find(item=>item.textContent==='原件与字段对照').onclick();
  const dialog=doc.querySelector('dialog.source-dialog'),dialogDownload=dialog.querySelector('.job-original-download button');
  let startDigest,releaseDigest,release;
  const checking=new Promise(resolve=>{startDigest=resolve;});
  digest=async(...args)=>{
    startDigest();
    await new Promise(resolve=>{releaseDigest=resolve;});
    return webcrypto.subtle.digest(...args);
  };
  const waiting=dialogDownload.onclick(),before=calls.length;
  await checking;
  await dialogDownload.onclick();
  assert.equal(calls.length,before);
  dialog.close();releaseDigest();await waiting;
  source=()=>new Promise(resolve=>{release=resolve;});
  const stale=action.onclick();
  doc.querySelectorAll('#jobs button')[1].click();await settle();
  release(attachment(good));await stale;
  const loggedOut=detail().querySelector('button').onclick();
  await doc.querySelector('#logout').onclick();
  release(attachment(good));await loggedOut;
  assert.deepEqual(downloads,['first.txt']);
});

test('source comparison verifies map and page identity and retries the selected page',async t=>{
  const sha='a'.repeat(64),different='b'.repeat(64);
  const job={id:'first',filename:'synthetic.png',state:'queued',sha,
    fields:[{id:'finding',date:'2026-11-26',original:{code:'igg',value:'1',unit:'g/L',quote:'Synthetic evidence'}}]};
  const map={source_verified:true,source_sha:sha,quote:'Synthetic evidence',
    pages:[1,2].map(page=>({page,text:'Synthetic page '+page,width:80,height:60,image_available:true})),
    matches:[{page:1,boxes:[[1,1,10,10]]}]};
  const png=digest=>new Response(new Uint8Array([1,2]),{headers:{'Content-Type':'image/png','X-Source-SHA256':digest}});
  let mapReply=()=>Response.json(map),first=()=>png(sha),second=()=>png(different);
  const {w,doc,calls}=await openQueue(t,()=>[job],{},{
    '/api/jobs/first':job,'/api/jobs/first/source-map?field_id=finding':()=>mapReply(),
    '/api/jobs/first/page/1':()=>first(),'/api/jobs/first/page/2':()=>second()
  });
  w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event('close'));};
  let urls=0;
  const revoked=[];
  w.URL.createObjectURL=()=>'blob:synthetic-'+(++urls);
  w.URL.revokeObjectURL=url=>revoked.push(url);
  doc.querySelector('#jobs button').click();await new Promise(resolve=>setImmediate(resolve));
  const open=()=>[...doc.querySelectorAll('.source-actions button')].find(item=>item.textContent==='原件与字段对照').onclick();
  await open();
  const box=()=>doc.querySelector('.source-page-view');
  const select=n=>box().querySelector('[data-page="'+n+'"]').onclick();
  const retry=()=>box().querySelector('.source-preview-retry').onclick();
  const noEvidence=()=>assert.equal(box().querySelector('img,blockquote,pre,mark,svg'),null);
  assert.equal(box().querySelector('img')?.src,'blob:synthetic-1');
  await select(2);
  noEvidence();assert.match(box().textContent,/不一致/);assert.deepEqual(revoked,['blob:synthetic-1']);
  second=()=>Response.json({detail:'Job original not found'},{status:404});
  await retry();noEvidence();assert.match(box().textContent,/未找到/);
  second=()=>png(sha);
  await retry();assert.match(box().querySelector('pre').textContent,/page 2/);
  let release;
  first=()=>new Promise(resolve=>{release=resolve;});
  const stale=select(1);noEvidence();await select(2);
  release(png(different));await stale;
  assert.match(box().querySelector('pre').textContent,/page 2/);
  const pending=select(1);doc.querySelector('dialog').close();release(png(sha));await pending;
  assert.equal(revoked.length,urls);
  mapReply=()=>Response.json({...map,source_sha:different});
  await open();noEvidence();assert.match(box().textContent,/不一致/);
  mapReply=()=>Response.json(map);
  first=()=>Response.json({detail:'Source page unavailable; download the original'},{status:404});
  await retry();assert.match(box().querySelector('pre').textContent,/page 1/);assert.equal(box().querySelector('svg'),null);
  first=()=>new Response(new Uint8Array([1]),{headers:{'Content-Type':'image/png'}});
  await select(1);noEvidence();assert.match(box().textContent,/不一致/);
  mapReply=()=>Response.json({...map,pages:[{page:1,text:'Logical page',image_available:false}]});
  await retry();assert.match(box().querySelector('pre').textContent,/Logical page/);
  mapReply=()=>Response.json({detail:'Job original not found'},{status:404});
  await select(1);noEvidence();assert.match(box().textContent,/未找到/);
  mapReply=()=>Response.json({pages:map.pages});
  await retry();assert.match(box().textContent,/未核验/);
  assert.equal(box().querySelector('img').getAttribute('src'),'/api/jobs/first/page/1');
  assert.ok(calls.every(([,method])=>method==='GET'));
});

async function openOutbox(t,{arrangements={A:{},B:{}},jobs=[],listMeta={},relink,history}={}) {
  const writes=[],items=Object.keys(arrangements).map((id,i)=>({id,revision:2+i,name:'Synthetic '+id,patient_id:'SIM-'+id,
    task_id:'task-'+id,pending_send_gate:'open',status:'draft',due_date:'2026-12-01',message:'Original '+id,
    updated_at:'2026-11-19T12:00:00Z',...arrangements[id]}));
  const pending={};
  const hold=kind=>{let release;pending[kind]=new Promise(resolve=>{release=resolve;});return release;};
  const pause=async kind=>{const wait=pending[kind];delete pending[kind];await wait;};
  let failList=false,saveError=null;
  const replies={'/api/outbox':async()=>{
    const data={...listMeta,items:structuredClone(items),delivery_enabled:false};
    if(failList){failList=false;return {ok:false,status:503,json:async()=>({detail:'Synthetic list unavailable'})};}
    await pause('list');return {ok:true,json:async()=>data};
  },
    '/api/auth/login':{user:{username:'other-synthetic',role:'staff'}}};
  for(const job of jobs)replies['/api/jobs/'+job.id]=job;
  if(relink)for(const item of items)replies['/api/outbox/'+item.id+'/relink']=options=>relink(item,options);
  if(history)for(const item of items)replies['/api/outbox/'+item.id+'/history']=options=>history(item,options);
  for(const item of items)replies['/api/outbox/'+item.id]=async options=>{
    assert.equal(options.method,'POST');
    const body=JSON.parse(options.body);writes.push({id:item.id,...body});
    await pause('save');
    if(saveError){const failure=saveError;saveError=null;return failure;}
    if(item.revision!==body.revision)return {ok:false,status:409,json:async()=>({detail:'Follow-up item changed; reload before editing'})};
    if(item.status==='completed')return {ok:false,status:409,json:async()=>({detail:'Completed follow-up items are read-only'})};
    Object.assign(item,{revision:item.revision+1,due_date:body.due_date,status:body.status,message:body.message.trim()});
    return {ok:true,json:async()=>structuredClone(item)};
  };
  const {doc,w,calls}=await openQueue(t,()=>jobs,{},replies);
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const tab=async id=>{doc.querySelector('#tab_'+id).click();await settle();};
  await tab('outbox');
  const card=id=>doc.querySelector('[data-outbox-id="'+id+'"]');
  const form=id=>card(id).querySelector('form');
  const controls=id=>{
    const node=form(id);assert.ok(node,'Expected an editable outbox card '+id);
    const [message,reason]=node.querySelectorAll('textarea');
    return {due_date:node.querySelector('input[type=date]'),status:node.querySelector('select'),message,reason};
  };
  const edit=(id,changes)=>{
    const fields=controls(id);
    for(const [name,value] of Object.entries(changes)){
      const control=fields[name];control.value=value;
      control.dispatchEvent(new w.Event('input',{bubbles:true}));control.dispatchEvent(new w.Event('change',{bubbles:true}));
    }
  };
  const values=id=>Object.fromEntries(Object.entries(controls(id)).map(([k,control])=>[k,control.value]));
  const save=async id=>{form(id).querySelector('[type=submit]').click();await settle();};
  const refresh=async()=>{doc.querySelector('#content .content-heading button').click();await settle();};
  const rejectNextSave=(status,detail)=>{saveError={ok:false,status,json:async()=>({detail})};};
  return {doc,w,items,writes,calls,settle,tab,card,form,edit,values,save,refresh,hold,rejectNextSave,failNextList:()=>{failList=true;}};
}

const relinkPreview={revision:2,patient_id:'SIM-A',index_date:'2026-10-22',old_task_id:'task-A',new_task_id:'correct-A',
  task_version:'4',task_status:'completed',window_start:'2026-11-23',window_end:'2026-12-10'};
const response=(data,status=200)=>({ok:status===200,status,json:async()=>structuredClone(data)});
function visibleButton(card,name){
  return [...card.querySelectorAll('button')].find(button=>button.textContent===name&&!button.closest('[hidden]'));
}
function inputReason(ui,reason){
  const box=ui.card('A').querySelector('.outbox-relink textarea');
  assert.ok(box&&!box.disabled,'The review reason must be editable');box.value=reason;
  box.dispatchEvent(new ui.w.Event('input',{bubbles:true}));
}
test('task correction history is read on demand and keeps the card draft, escaped values and closed state',async t=>{
  const reads=[];
  const entry={revision:2,at:'2026-11-19T12:00:00Z',actor:'Synthetic Reviewer',reason:'<strong>checked</strong>',old_task_id:'prior-A',new_task_id:'current-A'};
  let latest,release;
  const ui=await openOutbox(t,{listMeta:{task_link_history:true},arrangements:{A:{},B:{status:'completed'}},history:async(item,options)=>{
    assert.equal(options.method||'GET','GET');reads.push(item.id);
    if(release)await release.promise;
    return latest||response({item_id:item.id,corrections:item.id==='A'?[entry]:[]});
  }});
  const panel=id=>ui.card(id).querySelector('.outbox-link-history');
  const toggle=async(id,open)=>{
    const node=panel(id);assert.ok(node);
    const toggled=new Promise(resolve=>node.addEventListener('toggle',resolve,{once:true}));
    node.open=open;await toggled;await ui.settle();
  };
  ui.edit('A',{message:'Pending local message'});assert.deepEqual(reads,[]);
  await toggle('A',true);
  assert.deepEqual(reads,['A']);assert.match(panel('A').textContent,/Synthetic Reviewer/);
  assert.match(panel('A').textContent,/prior-A/);assert.match(panel('A').textContent,/current-A/);
  assert.ok(panel('A').textContent.includes(entry.reason));
  assert.equal([...panel('A').querySelectorAll('strong')].some(x=>x.textContent==='checked'),false);
  await toggle('B',true);assert.match(panel('B').textContent,/暂无/);
  await toggle('A',false);latest=response({item_id:'B',corrections:[entry]});
  await toggle('A',true);assert.doesNotMatch(panel('A').textContent,/prior-A/);
  const retry=panel('A').querySelector('button');assert.ok(retry);
  let resolve;release={promise:new Promise(r=>{resolve=r;})};latest=null;retry.click();await ui.settle();
  await toggle('A',false);resolve();await ui.settle();
  assert.doesNotMatch(panel('A').textContent,/current-A/);
  assert.equal(ui.values('A').message,'Pending local message');assert.deepEqual(ui.writes,[]);
});

test('outbox from an earlier service only offers supported controls',async t=>{
  const ui=await openOutbox(t);
  assert.equal(ui.card('A').querySelector('.outbox-link-history'),null);
  assert.ok(ui.form('A'));assert.deepEqual(ui.writes,[]);
});

test('an in-flight correction history response cannot populate a replacement card',async t=>{
  let release;
  const pending=new Promise(resolve=>{release=resolve;});
  const ui=await openOutbox(t,{listMeta:{task_link_history:true},history:async(item)=>{
    await pending;
    return response({item_id:item.id,corrections:[]});
  }});
  const old=ui.card('A').querySelector('.outbox-link-history');
  const toggled=new Promise(resolve=>old.addEventListener('toggle',resolve,{once:true}));
  old.open=true;await toggled;assert.match(old.textContent,/正在读取/);
  ui.items[0].revision++;await ui.refresh();
  assert.equal(old.isConnected,false);
  release();await ui.settle();
  const replacement=ui.card('A').querySelector('.outbox-link-history');
  assert.equal(replacement.open,false);assert.doesNotMatch(replacement.textContent,/暂无/);
  assert.doesNotMatch(old.textContent,/暂无/);assert.deepEqual(ui.writes,[]);
});

test('outbox relink previews, cancels and separately confirms the reviewed Task while keeping ordinary drafts',async t=>{
  let proposal=relinkPreview;
  const writes=[],ui=await openOutbox(t,{arrangements:{
    A:{pending_send_gate:'mismatch',index_date:relinkPreview.index_date},B:{},C:{status:'completed',pending_send_gate:'mismatch'}
  },relink:(item,options)=>{
    if(options.method==='GET')return response(proposal);
    writes.push(JSON.parse(options.body));Object.assign(item,{revision:3,task_id:proposal.new_task_id,pending_send_gate:'open',
      window_start:proposal.window_start,window_end:proposal.window_end});return response(item);
  }});
  const button=name=>visibleButton(ui.card('A'),name);
  for(const id of ['B','C'])assert.equal(visibleButton(ui.card(id),'核对待办关联'),undefined);
  ui.edit('A',{message:'Unsent A',reason:'Arrange A'});ui.edit('B',{reason:'Arrange B'});
  const a=ui.values('A'),b=ui.values('B'),start=ui.calls.length;
  assert.ok(button('核对待办关联'),'Only the mismatched editable card offers a read-only preview');
  button('核对待办关联').click();await ui.settle();
  const panel=ui.card('A').querySelector('.outbox-relink');
  for(const text of ['SIM-A','2026-10-22','task-A','correct-A','2026-11-23','2026-12-10','已完成','刷新'])
    assert.ok(panel.textContent.includes(text),text);
  const stale=button('确认更正关联');inputReason(ui,'Not committed');
  button('取消核对').click();stale.click();await ui.settle();
  assert.deepEqual(ui.calls.slice(start),[['/api/outbox/A/relink','GET']]);
  assert.deepEqual(ui.values('A'),a);
  proposal={...relinkPreview,new_task_id:'current-A',task_version:'7',task_status:'requested'};
  button('核对待办关联').click();await ui.settle();
  assert.match(ui.card('A').querySelector('.outbox-relink').textContent,/current-A/);
  assert.equal(ui.card('A').querySelector('.outbox-relink textarea').value,'');
  const commit=button('确认更正关联');commit.click();await ui.settle();assert.deepEqual(writes,[]);
  inputReason(ui,' Reviewed index visit ');commit.click();commit.click();await ui.settle();
  assert.deepEqual(writes,[{revision:2,old_task_id:'task-A',new_task_id:'current-A',task_version:'7',reason:'Reviewed index visit'}]);
  assert.deepEqual(ui.values('A'),a);assert.deepEqual(ui.values('B'),b);
  assert.equal(ui.form('A').querySelector('option[value=pending_send]').disabled,false);
  assert.doesNotMatch(ui.card('A').textContent,/状态尚未核实/);
  assert.equal(ui.card('A').dataset.revision,'3');assert.equal(button('核对待办关联'),undefined);
  assert.match(ui.card('A').textContent,/待办关联已更正。/);
  assert.doesNotMatch(ui.card('A').textContent,/请刷新队列核对临床状态/);assert.deepEqual(ui.writes,[]);
});

test('outbox relink requires a fresh preview after refusal and ignores detached or outdated proposals',async t=>{
  const writes=[];let nextError,holdPreview;
  const ui=await openOutbox(t,{arrangements:{A:{pending_send_gate:'mismatch',index_date:relinkPreview.index_date}},
    relink:async(item,options)=>{
      if(options.method==='POST')writes.push(JSON.parse(options.body));
      if(nextError){const [status,detail]=nextError;nextError=null;return response({detail},status);}
      if(holdPreview)await new Promise(resolve=>{holdPreview=resolve;});
      return response({...relinkPreview,revision:item.revision});
    }});
  const item=ui.items[0],button=name=>visibleButton(ui.card('A'),name);
  assert.ok(button('核对待办关联'));button('核对待办关联').click();await ui.settle();
  inputReason(ui,'Check provenance');const old=button('确认更正关联');
  nextError=[409,'Replacement clinical Task changed; preview again'];old.click();await ui.settle();
  assert.match(ui.card('A').textContent,/待办.*变更|待办.*变化/);
  assert.equal(ui.card('A').querySelector('.outbox-relink textarea').value,'Check provenance');
  inputReason(ui,'Rechecked provenance');old.click();await ui.settle();assert.equal(writes.length,1);
  for(const [status,detail,words] of [[503,'Clinical follow-up Task could not be verified',/核实/],
    [409,'No unique replacement clinical Task was found',/唯一/],
    [409,'Clinical Task already belongs to another follow-up obligation',/其他随访安排/]]){
    nextError=[status,detail];button('重新核对关联').click();await ui.settle();
    assert.match(ui.card('A').textContent,words);assert.equal(button('确认更正关联'),undefined);
    assert.equal(ui.card('A').querySelector('.outbox-relink textarea').value,'Rechecked provenance');
  }
  button('重新核对关联').click();await ui.settle();const gateStale=button('确认更正关联');
  item.pending_send_gate='open';await ui.refresh();gateStale.click();await ui.settle();
  assert.equal(button('核对待办关联'),undefined);assert.equal(writes.length,1);
  item.pending_send_gate='mismatch';await ui.refresh();button('核对待办关联').click();await ui.settle();
  const versionStale=button('确认更正关联');inputReason(ui,'Older revision');item.revision++;await ui.refresh();
  versionStale.click();await ui.settle();assert.equal(writes.length,1);
  holdPreview=true;button('核对待办关联').click();await ui.settle();assert.equal(typeof holdPreview,'function');
  await ui.tab('job');await ui.tab('outbox');holdPreview();await ui.settle();
  assert.equal(button('确认更正关联'),undefined);assert.ok(button('核对待办关联'));assert.deepEqual(ui.writes,[]);
});

test('outbox completion evidence can change without revising or reopening a saved arrangement',async t=>{
  const ui=await openOutbox(t,{arrangements:{
    A:{status:'completed',completion_review:'unverified',pending_send_gate:'inactive'},
    B:{status:'pending_send',completion_review:'unverified',pending_send_gate:'inactive'}
  }});
  const badge=id=>ui.card(id).querySelector('.badge').textContent;
  for(const review of ['unverified','verified','unverified']){
    if(ui.items[0].completion_review!==review){
      ui.items[0].completion_review=review;await ui.refresh();
    }
    assert.equal(ui.form('A'),null,'The stored completion stays read-only');
    assert.equal(ui.card('A').querySelector('blockquote').textContent,'Original A');
    if(review==='verified'){
      assert.equal(badge('A'),'已完成访视');assert.match(ui.card('A').textContent,/已关联审核通过的后续访视/);
      assert.doesNotMatch(ui.card('A').textContent,/完成依据待核实|复诊依据待核实/);
    }else{
      assert.equal(badge('A'),'完成依据待核实');assert.match(ui.card('A').textContent,/复诊依据待核实/);
      assert.doesNotMatch(ui.card('A').textContent,/已关联审核通过的后续访视/);
    }
    assert.equal(badge('B'),'待发送');assert.match(ui.card('B').textContent,/完成依据待核实/);
    assert.equal(ui.values('B').status,'pending_send');
  }
  assert.ok(ui.calls.every(([,method])=>method==='GET'));
});

test('outbox pending-send eligibility distinguishes clinical cancellation from an operator cancellation',async t=>{
  const listMeta={},ui=await openOutbox(t,{listMeta,arrangements:{
    upstream:{status:'cancelled',pending_send_gate:'cancelled'},manual:{status:'cancelled'},
    inactive:{status:'cancelled',pending_send_gate:'inactive'},legacy:{status:'cancelled'},
    unlinked:{status:'draft',task_id:null,pending_send_gate:'unlinked'},
    mismatch:{status:'pending_send',pending_send_gate:'mismatch'}
  }});
  delete ui.items.find(item=>item.id==='legacy').pending_send_gate;
  await ui.refresh();
  const pending=id=>ui.form(id).querySelector('option[value=pending_send]');
  for(const id of ['upstream','inactive','legacy','unlinked','mismatch'])assert.equal(pending(id).disabled,true,id);
  assert.equal(ui.card('mismatch').querySelector('.badge').textContent,'待发送 · 关联待核对');
  assert.equal(pending('manual').disabled,false);
  assert.match(ui.card('upstream').textContent,/临床待办已取消/);
  assert.match(ui.card('legacy').textContent,/临床待办状态尚未核实/);
  ui.edit('upstream',{message:'Amended without requeue',reason:'Synthetic review'});
  await ui.save('upstream');
  assert.deepEqual(ui.writes.map(r=>[r.id,r.status]),[['upstream','cancelled']]);
  ui.edit('manual',{status:'pending_send',reason:'Operator restored'});
  const proposal=ui.values('manual'),manual=ui.items.find(item=>item.id==='manual');
  listMeta.sync_error='Clinical task status unavailable; showing saved queue';manual.pending_send_gate='unverified';
  await ui.refresh();
  assert.equal(pending('manual').disabled,true);assert.deepEqual(ui.values('manual'),proposal);
  assert.match(ui.card('manual').textContent,/临床待办状态尚未核实/);
  assert.ok(!ui.doc.querySelector('#outbox_sync').hidden);
  assert.equal(ui.form('manual').querySelector('[type=submit]').disabled,true);
  await ui.save('manual');assert.equal(ui.writes.length,1);
  delete listMeta.sync_error;manual.pending_send_gate='open';
  await ui.refresh();
  assert.equal(pending('manual').disabled,false);assert.deepEqual(ui.values('manual'),proposal);
  assert.equal(ui.form('manual').querySelector('[type=submit]').disabled,false);
  await ui.save('manual');assert.deepEqual(ui.writes[1],{id:'manual',revision:3,...proposal});
});

test('an outbox Task rejection after the card was loaded keeps the proposal until a verified retry',async t=>{
  for(const [gate,status,detail] of [
    ['cancelled',409,'Clinical follow-up Task is cancelled'],
    ['inactive',409,'Clinical follow-up Task is not active'],
    ['mismatch',409,'Clinical follow-up Task does not match this patient and index visit'],
    ['unverified',503,'Clinical follow-up Task could not be verified']
  ]){
    const ui=await openOutbox(t,{arrangements:{A:{status:'cancelled'}}});
    const before=ui.calls.length,proposal={...ui.values('A'),status:'pending_send',message:'Retained message',reason:'Requested return'};
    ui.edit('A',proposal);ui.items[0].pending_send_gate=gate;ui.rejectNextSave(status,detail);
    await ui.save('A');
    assert.deepEqual(ui.calls.slice(before),[['/api/outbox/A','POST']],detail);
    assert.deepEqual(ui.writes,[{id:'A',revision:2,...proposal}]);
    assert.equal(ui.items[0].status,'cancelled');assert.deepEqual(ui.values('A'),proposal);
    const feedback=ui.form('A').querySelector('.form-feedback');
    assert.ok(feedback.textContent.includes('待发送'),detail);
    assert.doesNotMatch(feedback.textContent,/已保存/);
    assert.equal(ui.form('A').querySelector('option[value=pending_send]').disabled,true);
    assert.equal(ui.form('A').querySelector('[type=submit]').disabled,true);
    await ui.save('A');assert.equal(ui.calls.length,before+1,'The rejected proposal cannot be submitted again before verification');
    await ui.refresh();assert.deepEqual(ui.values('A'),proposal);
    assert.equal(ui.form('A').querySelector('[type=submit]').disabled,true);
    ui.items[0].pending_send_gate='open';await ui.refresh();assert.equal(ui.writes.length,1);
    await ui.save('A');
    assert.deepEqual(ui.writes,[{id:'A',revision:2,...proposal},{id:'A',revision:2,...proposal}]);
    assert.equal(ui.items[0].status,'pending_send');assert.equal(ui.values('A').reason,'');
  }
});

function followupsWithSharedDueDate(){
  const common={name:'Synthetic patient',patient_id:'SIM-CARE',due_date:'2026-12-01',window_start:'2026-11-25',window_end:'2026-12-08'};
  return {A:{...common,index_date:'2026-10-22',job_id:'source-A',status:'draft'},
    B:{...common,index_date:'2026-10-29',job_id:'source-B',status:'completed'},
    invalid:{...common,index_date:'2026-02-29',status:'draft'},
    legacy:{...common,status:'pending_send',job_id:'old-1',sources:['old-1','old-2'].map(job_id=>({job_id,filename:job_id+'.csv'}))}};
}

function assertSourceVisitDate(card,expected){
  assert.ok(card);
  const match=card.textContent.match(/来源就诊日期\s*[：:]?\s*(\d{4}-\d{2}-\d{2}|未记录)/);
  assert.equal(match?.[1],expected,'The read-only source visit date must belong to this follow-up');
  assert.ok(![...card.querySelectorAll('input')].some(input=>input.value===expected));
}

test('outbox cards keep their source visit dates while an arrangement is rescheduled and the original is opened',async t=>{
  const arrangements=followupsWithSharedDueDate(),jobs=['A','B'].map(id=>({
    id:'source-'+id,filename:'same-file.csv',state:'review',text:'Synthetic original '+id
  }));
  const ui=await openOutbox(t,{arrangements,jobs});
  const expected={A:'2026-10-22',B:'2026-10-29',invalid:'未记录',legacy:'未记录'};
  const check=()=>{
    for(const [id,date] of Object.entries(expected))assertSourceVisitDate(ui.card(id),date);
  };
  check();assert.equal(ui.form('B'),null);
  const draft={due_date:'2026-12-09',status:'cancelled',message:'Synthetic reschedule',reason:'Reviewed A'};
  ui.edit('A',draft);check();
  for(const id of ['B','A']){
    const open=[...ui.card(id).querySelectorAll('button')].find(b=>b.textContent==='查看来源与复核');
    open.click();await ui.settle();
    assert.equal(ui.doc.querySelector('#content pre.source').textContent,'Synthetic original '+id);
    await ui.tab('outbox');check();assert.deepEqual(ui.values('A'),draft);
  }
  assert.equal(ui.writes.length,0);
  await ui.save('A');check();
  assert.deepEqual(ui.writes,[{id:'A',revision:2,...draft}]);
  assert.equal(ui.values('A').due_date,draft.due_date);

  ui.edit('legacy',{message:'Retained older draft',reason:'Local adjustment'});
  const proposal=ui.values('legacy'),editor=ui.form('legacy').querySelector('textarea');
  const selector=()=>ui.card('legacy').querySelector('select[aria-label="选择来源资料"]');
  selector().value='old-2';selector().dispatchEvent(new ui.w.Event('change',{bubbles:true}));
  editor.focus();editor.setSelectionRange(1,4);
  ui.items.find(item=>item.id==='legacy').index_date='2024-02-29';
  expected.legacy='2024-02-29';await ui.refresh();check();
  assert.equal(ui.doc.activeElement,editor);assert.deepEqual([editor.selectionStart,editor.selectionEnd],[1,4]);
  assert.equal(selector().value,'old-2');assert.deepEqual(ui.values('legacy'),proposal);
  assert.equal(ui.writes.length,1);
  const beforeDiscard=ui.calls.length;
  const discard=[...ui.card('legacy').querySelectorAll('button')].find(b=>b.textContent==='放弃本地草稿');
  discard.click();await ui.settle();
  assert.equal(ui.calls.length,beforeDiscard,'Discarding a local proposal must not fetch another copy');
  assert.equal(ui.values('legacy').reason,'');
  assert.equal(ui.values('legacy').message,'Original legacy');
  assert.equal(selector().value,'old-2','Discarding an arrangement must retain the selected linked original');
  assertSourceVisitDate(ui.card('legacy'),'2024-02-29');
});

test('patient follow-ups show each originating visit independently of their shared target date',async t=>{
  const arrangements=followupsWithSharedDueDate();
  const items=Object.entries(arrangements).map(([id,item])=>({id,...item}));
  const {doc}=await openCareRecord(t,{outboxItems:items});
  for(const item of items){
    const card=doc.querySelector('[data-followup-id="'+item.id+'"]');
    assertSourceVisitDate(card,item.id==='invalid'||item.id==='legacy'?'未记录':item.index_date);
    assert.ok(card.querySelector('h3').textContent.includes(item.due_date));
  }
});

test('linked outbox sources open the selected review and retain the arrangement draft',async t=>{
  const jobs=['same-prefix-a','same-prefix-b'].map((id,i)=>({id,filename:'same-file.csv',state:'review',
    created:'2026-11-18T12:00:00Z',text:'Synthetic source '+(i+1)}));
  const sources=jobs.map(({id,filename})=>({job_id:id,filename}));
  const ui=await openOutbox(t,{jobs,arrangements:{A:{job_id:jobs[0].id,sources},B:{job_id:jobs[1].id}}});
  const picker=id=>ui.card(id).querySelector('select[aria-label="选择来源资料"]');
  const open=id=>[...ui.card(id).querySelectorAll('button')].find(b=>b.textContent==='查看来源与复核');
  ui.edit('A',{due_date:'2026-12-12',message:'Unsent source review',reason:'Local follow-up note'});
  const savedInputs=ui.values('A');
  const initial=picker('A');assert.ok(initial,'A merged arrangement must expose both source jobs');
  assert.equal(initial.options.length,2);
  for(const source of sources){
    const option=[...initial.options].find(o=>o.value===source.job_id);
    assert.ok(option?.textContent.includes(source.filename)&&option.textContent.includes(source.job_id),source.job_id);
  }
  const visit=async (id,job)=>{
    const before=ui.calls.length,select=picker(id);
    if(select){select.value=job.id;select.dispatchEvent(new ui.w.Event('change',{bubbles:true}));}
    assert.equal(ui.calls.length,before,'Choosing a source alone must not fetch its record');
    open(id).click();await ui.settle();
    assert.deepEqual(ui.calls.slice(before).filter(([p])=>p.startsWith('/api/jobs/')),[['/api/jobs/'+job.id,'GET']]);
    assert.equal(ui.doc.querySelector('#content h2').textContent,job.filename);
    assert.ok(ui.doc.querySelector('#content').textContent.includes(job.id));
    assert.equal(ui.doc.querySelector('#content pre.source').textContent,job.text);
    await ui.tab('outbox');assert.deepEqual(ui.values('A'),savedInputs);
  };
  for(const job of jobs)await visit('A',job);
  assert.equal(picker('B'),null);await visit('B',jobs[1]);
  ui.items[1].sources=[{job_id:jobs[1].id,filename:jobs[1].filename}];
  await ui.refresh();assert.equal(picker('B'),null);await visit('B',jobs[1]);

  const chosen=picker('A');chosen.value=jobs[1].id;chosen.dispatchEvent(new ui.w.Event('change',{bubbles:true}));
  const message=ui.form('A').querySelector('textarea');message.focus();message.setSelectionRange(2,5);
  ui.items[0].sources[1].filename='renamed-copy.csv';
  await ui.refresh();
  assert.equal(ui.form('A').querySelector('textarea'),message);
  assert.equal(ui.doc.activeElement,message);
  assert.deepEqual([message.selectionStart,message.selectionEnd],[2,5]);
  assert.deepEqual(ui.values('A'),savedInputs);
  assert.equal(picker('A').value,jobs[1].id);
  assert.ok(picker('A').selectedOptions[0].textContent.includes('renamed-copy.csv'));
  picker('A').focus();ui.items[0].sources[0].filename='updated-first.csv';
  await ui.refresh();
  assert.equal(ui.doc.activeElement,picker('A'));assert.equal(picker('A').value,jobs[1].id);
  assert.ok([...picker('A').options].some(o=>o.textContent.includes('updated-first.csv')));
  assert.ok(ui.calls.every(([,method])=>method==='GET'));
});

test('saving one outbox card preserves other arrangements until their own explicit save',async t=>{
  const ui=await openOutbox(t);
  const a={due_date:'2026-12-02',status:'pending_send',message:'Local message A',reason:'Local reason A'};
  const b={due_date:'2026-12-03',status:'cancelled',message:'Local message B',reason:'Local reason B'};
  ui.edit('B',{...b,reason:'Earlier note B'});ui.edit('A',a);
  const release=ui.hold('save'),saving=ui.save('A');
  assert.equal(ui.form('A').querySelector('[type=submit]').disabled,true);
  assert.ok([...ui.form('B').elements].every(control=>!control.disabled));
  ui.edit('B',{reason:b.reason});release();await saving;
  assert.deepEqual(ui.writes,[{id:'A',revision:2,...a}]);
  assert.deepEqual(ui.values('B'),b,'The unsaved arrangement on B must survive the refresh after saving A');
  assert.equal(ui.values('A').reason,'');
  await ui.refresh();await ui.tab('job');await ui.tab('outbox');
  assert.deepEqual(ui.values('B'),b);
  assert.equal(ui.writes.length,1);
  await ui.save('B');
  assert.deepEqual(ui.writes,[{id:'A',revision:2,...a},{id:'B',revision:3,...b}]);
  assert.deepEqual(ui.values('B'),{...b,reason:''});
  ui.edit('B',{reason:'Second adjustment'});
  const discard=[...ui.card('B').querySelectorAll('button')].find(node=>node.textContent==='放弃本地草稿');
  assert.ok(discard,'An unsaved arrangement must offer an explicit local discard');
  discard.click();assert.deepEqual(ui.values('B'),{...b,reason:''});
  assert.equal(ui.writes.length,2);

  ui.edit('A',{message:'First account only',reason:'Session-specific note'});
  const oldForm=ui.form('A');
  ui.doc.querySelector('#logout').click();await ui.settle();
  assert.equal(ui.doc.querySelector('#workspace').hidden,true);
  ui.doc.querySelector('#auth_username').value='other-synthetic';
  ui.doc.querySelector('#auth_password').value='x'.repeat(16);
  ui.doc.querySelector('#auth_submit').click();await ui.settle();
  assert.equal(ui.doc.querySelector('#workspace').hidden,false);
  await ui.tab('outbox');
  assert.deepEqual(ui.values('A'),{...a,reason:''});
  oldForm.dispatchEvent(new ui.w.Event('submit',{cancelable:true}));await ui.settle();
  assert.equal(ui.writes.length,2,'An earlier account cannot submit via its detached form');
});

test('outbox revision conflicts retain the local reason and completed visits expose a read-only draft',async t=>{
  const ui=await openOutbox(t);
  const button=(id,name)=>[...ui.card(id).querySelectorAll('button')].find(node=>node.textContent===name);
  const original=ui.values('B');
  const local={...original,status:'cancelled',message:'Local B',reason:'Scheduling reason B'};
  ui.edit('B',local);
  Object.assign(ui.items[1],{revision:4,message:'Remote B',due_date:'2026-12-08'});
  await ui.save('B');
  assert.deepEqual(ui.writes,[{id:'B',revision:3,...local}]);
  const conflict=ui.card('B').querySelector('.outbox-draft-conflict');
  assert.ok(conflict,'The stale write must read the latest B and offer comparison without another write');
  for(const value of [local.message,'Remote B','2026-12-08'])assert.ok(conflict.textContent.includes(value),value);
  const proceed=button('B','从最新版本继续编辑'),choices=conflict.querySelectorAll('select');
  assert.equal(choices.length,1);assert.equal(choices[0].value,'');
  proceed.click();assert.equal(button('B','保存随访安排'),undefined);
  choices[0].value='server';choices[0].dispatchEvent(new ui.w.Event('change',{bubbles:true}));
  proceed.click();
  const merged={...local,message:'Remote B',due_date:'2026-12-08'};
  assert.deepEqual(ui.values('B'),merged);
  assert.equal(ui.writes.length,1);
  await ui.save('B');assert.deepEqual(ui.writes[1],{id:'B',revision:4,...merged});

  const draft={due_date:'2026-12-05',status:'pending_send',message:'Unsent local A',reason:'Local reason A'};
  ui.edit('A',draft);
  Object.assign(ui.items[0],{revision:3,status:'completed',message:'Stored completed message'});
  await ui.refresh();await ui.tab('job');await ui.tab('outbox');
  const retained=ui.card('A').querySelector('.outbox-completed-draft');
  assert.ok(retained);
  for(const value of [draft.due_date,'待发送',draft.message,draft.reason])assert.ok(retained.textContent.includes(value),value);
  assert.equal(ui.form('A'),null);
  assert.ok(ui.card('A').textContent.includes('Stored completed message'));
  assert.equal(button('A','从最新版本继续编辑'),undefined);
  button('A','放弃本地草稿').click();
  assert.equal(ui.card('A').querySelector('.outbox-completed-draft'),null);
  assert.equal(ui.card('A').textContent.includes(draft.reason),false);
  assert.equal(ui.form('A'),null);assert.equal(ui.writes.length,2);
});

test('an older outbox list cannot replace a reopened queue with a newer arrangement',async t=>{
  const ui=await openOutbox(t);
  const release=ui.hold('list');
  await ui.refresh();
  await ui.tab('job');
  Object.assign(ui.items[1],{revision:4,message:'Most recent B'});
  await ui.tab('outbox');
  assert.equal(ui.values('B').message,'Most recent B');
  release();await ui.settle();
  assert.equal(ui.values('B').message,'Most recent B');
  assert.equal(ui.writes.length,0);
});

test('a successful outbox save stays confirmed when its follow-up list request fails',async t=>{
  const ui=await openOutbox(t);
  const a={...ui.values('A'),message:'  Confirmed A  ',reason:'Reviewed A'};
  const b={...ui.values('B'),message:'Unsent B',reason:'Reviewed B'};
  ui.edit('A',a);ui.edit('B',b);ui.failNextList();
  await ui.save('A');
  assert.deepEqual(ui.writes,[{id:'A',revision:2,...a}]);
  assert.deepEqual(ui.values('A'),{...a,message:'Confirmed A',reason:''});
  assert.match(ui.card('A').textContent,/版本\s*3/);
  assert.deepEqual(ui.values('B'),b);
  const notices=[...ui.doc.querySelectorAll('#content [role=status]')].filter(node=>!node.hidden);
  assert.ok(notices.some(node=>node.textContent.includes('已保存')&&node.textContent.includes('刷新失败')));
  await ui.refresh();
  assert.equal(ui.values('A').message,'Confirmed A');assert.deepEqual(ui.values('B'),b);
  assert.equal(ui.writes.length,1);
});

test('an admin export explains a failed preparation and hands the verified retry to the browser once',async t=>{
  let finish;
  const path='/api/admin/export/database/prepare',readyId='a'.repeat(32);
  const {w,doc,calls}=await openQueue(t,()=>[],{prepared_exports:true},{
    '/api/auth/state':{authenticated:true,user:{username:'operator',role:'admin'}},
    '/api/admin/overview':()=>({ok:false,status:503,json:async()=>({detail:'Clinical resource export unavailable; no partial archive is offered'})}),
    '/api/admin/users':{users:[]},
    [path]:()=>new Promise(resolve=>{finish=resolve;})
  });
  const downloads=[];
  w.HTMLAnchorElement.prototype.click=function(){downloads.push(this.pathname);};
  await doc.querySelector('#tab_admin').onclick();
  const row=doc.querySelector('.admin-export-item'),button=row?.querySelector('button');
  assert.ok(button,'The preparation action must also work when overview metrics fail');
  const status=row.querySelector('[role=status]');
  const first=button.onclick();
  await button.onclick();
  assert.equal(calls.filter(([url])=>url===path).length,1);
  finish({ok:false,status:503,json:async()=>({detail:'Outpatient original content digest mismatch'})});
  await first;
  assert.match(status.textContent,/门诊原件/);
  assert.match(button.textContent,/重试/);
  assert.deepEqual(downloads,[]);
  const invalid=button.onclick();
  finish({ok:true,json:async()=>({export_id:'invalid/path'})});
  await invalid;
  assert.match(status.textContent,/下载标识无效/);
  assert.deepEqual(downloads,[]);
  const retry=button.onclick();
  finish({ok:true,json:async()=>({export_id:readyId})});
  await retry;
  assert.deepEqual(downloads,['/api/admin/export/prepared/'+readyId]);
  const late=button.onclick();
  await doc.querySelector('#tab_job').onclick();
  finish({ok:true,json:async()=>({export_id:'b'.repeat(32)})});
  await late;
  assert.deepEqual(downloads,['/api/admin/export/prepared/'+readyId]);
  await doc.querySelector('#tab_admin').onclick();
  const signingOut=doc.querySelector('.admin-export-item button').onclick();
  await doc.querySelector('#logout').onclick();
  finish({ok:true,json:async()=>({export_id:'c'.repeat(32)})});
  await signingOut;
  assert.deepEqual(downloads,['/api/admin/export/prepared/'+readyId]);
});

test('an older admin server keeps both native export routes',async t=>{
  const {doc}=await openQueue(t,()=>[],{},{
    '/api/auth/state':{authenticated:true,user:{username:'operator',role:'admin'}},
    '/api/admin/overview':{jobs_by_state:{},tasks_by_status:{},outbox_by_status:{}},'/api/admin/users':{users:[]}
  });
  await doc.querySelector('#tab_admin').onclick();
  assert.deepEqual([...doc.querySelectorAll('.download-actions a[download]')].map(link=>link.pathname),
    ['/api/admin/export/database','/api/admin/export/archive']);
});

const careMedication={category:'medication',date:'2026-11-18',end_date:null,title:'Synthetic medication',details:'Original note',
  source_type:'clinician_record',drug_name:'Synthetic medication',dose:'5 mg',frequency:'Daily',route:'Oral',
  status:'current',site:'',merged_into:null,note:'Synthetic entry',evidence_refs:[]};

test('a historical outpatient link opens only its confirmed visit and refresh keeps that visit',async t=>{
  const patient='SIM-NOTES',base='#record/'+patient;
  const notes=['latest','historical'].map((id,index)=>({id,filename:id+'.txt',reviewer:'Synthetic reviewer',
    confirmed_at:'2026-11-19T09:00:00Z',fields:{visit_time:'2026-11-18 '+(index?'08:00':'16:00'),location:id,chief_complaint:'Reviewed '+id}}));
  const replies={['/api/patient-registry/'+patient]:{patient_id:patient,name:'Synthetic',visits:[],documents:[],outpatient_records:notes},
    '/api/outpatient-records/historical/source':()=>({ok:false,status:404,json:async()=>({detail:'Outpatient source not found'})}),
    '/api/outbox':{items:[]},['/api/care/business/'+patient]:()=>({ok:false,status:503,json:async()=>({detail:'Offline'})})};
  const {doc,w,calls}=await openQueue(t,()=>[],{},replies,base+'/outpatient/historical');
  const selected=()=>[...doc.querySelectorAll('.outpatient-visit[open]')].map(node=>node.id);
  assert.deepEqual(selected(),['outpatient_note_historical']);
  assert.equal(doc.activeElement.closest('details').id,'outpatient_note_historical');
  assert.match(doc.querySelector('.outpatient-visit[open]').textContent,/Reviewed historical/);
  const download=doc.querySelector('.outpatient-visit[open] .outpatient-download button');
  await download.onclick();
  assert.equal(calls.at(-1)[0],'/api/outpatient-records/historical/source');
  assert.match(download.textContent,/historical\.txt/);
  await doc.querySelector('#record_refresh').onclick();
  assert.deepEqual(selected(),['outpatient_note_historical']);
  w.history.replaceState(null,'',base+'/outpatient/other-patients-note');
  await doc.querySelector('#record_refresh').onclick();
  assert.deepEqual(selected(),[]);
  assert.equal(doc.activeElement.id,'registry_note_missing');
  w.history.replaceState(null,'',base);
  await doc.querySelector('#record_refresh').onclick();
  assert.deepEqual(selected(),['outpatient_note_latest']);
  assert.ok(calls.every(([,method])=>method==='GET'));
});

async function openCareRecord(t,{id='MED-A',kind='event',body=careMedication,references=[],outboxItems=[]}={}) {
  const patient='SIM-CARE',base='/api/care/business/'+patient,posts=[];
  let record={item_id:id,revision:1,body,actor:'synthetic',recorded_at:'2026-11-18T12:00:00Z'};
  const change=updates=>{record={...record,revision:record.revision+1,body:{...record.body,...updates}};};
  const careData=()=>{
    const current=structuredClone(record),asOf='2026-11-19';
    const items=kind==='attention'?[{signal_key:id,title:'Synthetic signal',level:'yellow',review:current}]:[];
    return {patient_id:patient,scope:'business',as_of:asOf,history:[],evidence_refs:references,
      form_version:'followup-raw-v1',followup:{status:'none',plans:[]},
      attention:{rules_version:'attention-v1',level:'yellow',as_of:asOf,items,limitations:[],open_count:items.length,reviewed_count:0},
      timeline:kind==='attention'?[]:[{kind,id,date:body.date||body.visit_date,record:current}]};
  };
  const {w,doc}=await openQueue(t,()=>[],{},{
    ['/api/patient-registry/'+patient]:{patient_id:patient,name:'Synthetic',visits:[],documents:[]},
    '/api/outbox':{items:outboxItems},
    [base]:()=>({ok:true,json:async()=>careData()}),
    [base+'/'+kind+'/'+id]:options=>{
      assert.equal(options.method,'POST');
      const posted=JSON.parse(options.body);posts.push(posted);
      if(posted.expected_revision!==record.revision)return {ok:false,status:409,json:async()=>({detail:'Care record changed; reload before editing'})};
      change(posted.data);return {ok:true,json:async()=>structuredClone(record)};
    }
  },'#record/'+patient);
  const editor=()=>doc.querySelector(kind==='attention'?'.attention-item .care-action-form':'.care-time-event .care-editor');
  assert.ok(editor(),'Expected the stored care record on the registered patient page');
  const field=title=>{
    const form=editor().querySelector('form');assert.ok(form,'Expected an editable care record');
    const label=[...form.querySelectorAll('label')].find(node=>node.querySelector('span')?.textContent.startsWith(title));
    return label.querySelector('input,textarea,select');
  };
  const input=(title,value)=>{editor().open=true;const control=field(title);control.value=value;control.dispatchEvent(new w.Event('input',{bubbles:true}));};
  const button=name=>[...editor().querySelectorAll('button')].find(node=>node.textContent===name);
  const refresh=()=>doc.querySelector('#record_refresh').onclick();
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  return {w,doc,posts,button,change,editor,field,input,refresh,settle};
}

test('care medication drafts keep the original revision until the reviewer compares and saves',async t=>{
  const ui=await openCareRecord(t);
  ui.input('具体记录','Local narrative');
  const filter=ui.doc.querySelector('.care-range select');
  filter.value='infection';filter.dispatchEvent(new ui.w.Event('change'));
  assert.equal(ui.editor(),null);
  filter.value='medication';filter.dispatchEvent(new ui.w.Event('change'));
  assert.equal(ui.field('具体记录').value,'Local narrative');
  await ui.refresh();
  assert.equal(ui.field('具体记录').value,'Local narrative');
  assert.equal(ui.field('剂量').value,'5 mg');
  ui.change({dose:'10 mg',note:'Other reviewer'});
  await ui.refresh();
  const conflict=ui.editor().querySelector('.care-draft-conflict');
  assert.ok(conflict,'A stale narrative draft must not silently restore the old medication dose');
  assert.equal(ui.editor().open,true);
  for(const text of ['Local narrative','Original note','5 mg','10 mg','Other reviewer'])assert.ok(conflict.textContent.includes(text),text);
  assert.equal(ui.button('保存记录'),undefined);
  ui.button('从最新版本继续编辑').click();
  assert.equal(ui.field('具体记录').value,'Local narrative');
  assert.equal(ui.field('剂量').value,'10 mg');
  assert.equal(ui.field('保存或更正原因').value,'Other reviewer');
  assert.equal(ui.posts.length,0);

  ui.change({route:'Updated route'});
  ui.button('保存记录').click();await ui.settle();
  assert.deepEqual(ui.posts.map(p=>p.expected_revision),[2]);
  assert.equal(ui.posts[0].data.dose,'10 mg');
  assert.ok(ui.editor().querySelector('.care-draft-conflict')?.textContent.includes('Updated route'),'A rejected write must show the latest record without a second POST');
  ui.button('从最新版本继续编辑').click();
  assert.equal(ui.field('给药途径').value,'Updated route');
  assert.equal(ui.posts.length,1);
  ui.button('保存记录').click();await ui.settle();
  assert.deepEqual(ui.posts.map(p=>p.expected_revision),[2,3]);
  assert.deepEqual(ui.posts[1].data,{...ui.posts[0].data,route:'Updated route'});
  assert.equal(ui.field('具体记录').value,'Local narrative');
});

test('overlapping care medication changes require an explicit choice and disposal preserves the latest record',async t=>{
  const ui=await openCareRecord(t);
  ui.input('剂量','7 mg');ui.input('频次','Local frequency');ui.input('具体记录','Same narrative');
  ui.change({dose:'10 mg',frequency:'Server frequency',details:'Same narrative'});
  await ui.refresh();
  const conflict=ui.editor().querySelector('.care-draft-conflict');
  assert.ok(conflict,'Divergent medication edits need a per-field choice');
  const choices=[...conflict.querySelectorAll('select')];
  assert.equal(choices.length,2,'Equal edits on both sides do not require a choice');
  const keep=ui.button('从最新版本继续编辑');
  for(const choice of choices)assert.equal(choice.value,'');
  keep.click();assert.equal(ui.button('保存记录'),undefined);
  const dose=choices.find(select=>[select.getAttribute('aria-label'),...Array.from(select.labels,label=>label.textContent)].some(text=>text?.includes('剂量')));
  assert.ok(dose,'The dose choice must be labelled with its field');
  for(const choice of choices){
    choice.value=choice===dose?'server':'local';
    choice.dispatchEvent(new ui.w.Event('change',{bubbles:true}));
  }
  keep.click();
  assert.equal(ui.field('剂量').value,'10 mg');
  assert.equal(ui.field('频次').value,'Local frequency');
  assert.equal(ui.field('具体记录').value,'Same narrative');
  ui.change({frequency:'Newest frequency'});
  await ui.refresh();
  ui.button('放弃本地草稿').click();
  assert.equal(ui.field('频次').value,'Newest frequency');
  assert.equal(ui.field('剂量').value,'10 mg');
  await ui.refresh();assert.equal(ui.editor().querySelector('.care-draft-conflict'),null);
  assert.equal(ui.posts.length,0);
});

test('care follow-up compares each symptom with its missing reason and keeps source selections together',async t=>{
  const score=value=>({value,missing_reason:''}),missing=reason=>({value:null,missing_reason:reason});
  const responses={dryness:missing('Original reason'),fatigue:score(4),pain:score(2)};
  const body={template_version:'followup-raw-v1',visit_date:'2026-11-18',responses,medications:'Unknown',
    infection_status:'Unknown',comorbidities:'Unknown',note:'Synthetic entry',evidence_refs:[]};
  const ui=await openCareRecord(t,{kind:'form',id:'FORM-A',body,references:['job:local','job:server']});
  ui.input('口干评分','0');ui.input('缺失原因','');ui.input('疲劳评分','5');
  ui.editor().querySelector('[data-reference="job:local"]').click();
  ui.change({responses:{...responses,dryness:missing('Server reason'),pain:score(3)},evidence_refs:['job:server']});
  await ui.refresh();
  const conflict=ui.editor().querySelector('.care-draft-conflict');
  assert.ok(conflict);
  for(const text of ['0 分','Server reason','job:local','job:server'])assert.ok(conflict.textContent.includes(text),text);
  const choices=[...conflict.querySelectorAll('select')];
  assert.equal(choices.length,2,'Each symptom pair and the evidence list should require only one decision');
  const symptom=choices.find(choice=>choice.labels[0]?.textContent.includes('口干'));
  assert.ok(symptom);
  for(const choice of choices){
    choice.value=choice===symptom?'local':'server';choice.dispatchEvent(new ui.w.Event('change',{bubbles:true}));
  }
  ui.button('从最新版本继续编辑').click();
  assert.equal(ui.field('口干评分').value,'0');assert.equal(ui.field('缺失原因').value,'');
  assert.equal(ui.field('疲劳评分').value,'5');assert.equal(ui.field('疼痛评分').value,'3');
  assert.deepEqual([...ui.editor().querySelectorAll('[data-reference]:checked')].map(el=>el.dataset.reference),['job:server']);
  ui.change({responses:{...responses,dryness:missing('Latest reason'),pain:score(3)}});
  await ui.refresh();ui.button('放弃本地草稿').click();
  assert.equal(ui.field('口干评分').value,'');assert.equal(ui.field('缺失原因').value,'Latest reason');
  assert.equal(ui.field('疲劳评分').value,'4');assert.equal(ui.posts.length,0);
});

test('care attention review can discard a superseded draft without writing to the signal',async t=>{
  const body={state:'unreviewed',owner:'First reviewer',due_date:null,note:'First note',disposition:'',evidence_note:'',evidence_refs:[]};
  const ui=await openCareRecord(t,{kind:'attention',id:'a'.repeat(32),body});
  ui.input('处理说明','Local review');
  ui.change({note:'Server review',owner:'Latest reviewer'});
  await ui.refresh();
  const conflict=ui.editor().querySelector('.care-draft-conflict');
  assert.ok(conflict);
  for(const text of ['Local review','Server review','Latest reviewer'])assert.ok(conflict.textContent.includes(text),text);
  ui.button('放弃本地草稿').click();
  assert.equal(ui.field('处理说明').value,'Server review');assert.equal(ui.field('负责人').value,'Latest reviewer');
  assert.equal(ui.posts.length,0);
});

test('queue paging retains the last successful page and ignores superseded responses',async t=>{
  const rows=Array.from({length:101},(_,i)=>({id:'job-'+(101-i),filename:'source-'+(101-i)+'.csv',state:'review'}));
  let reply=async()=>rows;
  const {doc,intervals,requests}=await openQueue(t,()=>reply());
  const legacyField=doc.querySelector('#queue_state_field');
  assert.ok(legacyField && legacyField.hidden,'A server without queue_states must keep its unfiltered queue');
  assert.ok(doc.querySelector('#queue_search_form')?.hidden,'A legacy server must keep filename search hidden');
  const pager=doc.querySelector('#queue_pager'), pageLabel=doc.querySelector('#queue_page');
  assert.ok(pager && pageLabel,'The queue must offer navigation to older jobs');
  const button=label=>[...pager.querySelectorAll('button')].find(b=>b.textContent===label);
  const next=button('\u4e0b\u4e00\u9875'), previous=button('\u4e0a\u4e00\u9875');
  const shown=()=>[...doc.querySelectorAll('#jobs button span')].map(el=>el.textContent);
  const firstPage=rows.slice(0,100).map(row=>row.filename);
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const cursor=()=>requests.at(-1).searchParams.get('before');
  const hold=()=>{let release;reply=()=>new Promise(resolve=>{release=resolve;});return value=>release(value);};
  assert.deepEqual(shown(),firstPage);
  assert.equal(requests.at(-1).searchParams.get('limit'),'101');
  assert.equal(cursor(),null);
  assert.equal(previous.disabled,true);
  assert.equal(next.disabled,false);
  assert.equal(pager.hidden,false);
  const firstLabel=pageLabel.textContent;

  const finishOldPoll=hold();
  intervals.get(3000)();
  reply=async()=>{throw new Error('synthetic queue read failure');};
  next.click();await settle();
  assert.equal(cursor(),rows[99].id);
  assert.deepEqual(shown(),firstPage);
  assert.equal(pageLabel.textContent,firstLabel);
  assert.equal(next.disabled,false);

  reply=async()=>rows.slice(100);
  next.click();await settle();
  assert.equal(cursor(),rows[99].id);
  assert.deepEqual(shown(),[rows[100].filename]);
  assert.notEqual(pageLabel.textContent,firstLabel);
  assert.equal(next.disabled,true);
  assert.equal(previous.disabled,false);
  finishOldPoll(rows);await settle();
  assert.deepEqual(shown(),[rows[100].filename]);

  reply=async()=>rows.slice(0,100);
  previous.click();await settle();
  assert.equal(cursor(),null);
  assert.deepEqual(shown(),firstPage);
  assert.equal(pager.hidden,true,'Exactly 100 results have no following page');
  const finishAfterLogout=hold();
  intervals.get(3000)();
  doc.querySelector('#logout').click();await settle();
  assert.equal(doc.querySelector('#workspace').hidden,true);
  finishAfterLogout(rows);await settle();
  assert.deepEqual(shown(),[]);
  assert.equal(doc.querySelector('#count').textContent,'');
});

test('queue status changes replace the full query and roll back to the last successful page on failure',async t=>{
  const states=['queued','reading','extracting','review','blocked','failed','publishing','partial','published'];
  const rows=Array.from({length:101},(_,i)=>({id:'review-'+i,filename:'r-'+i+'.csv',state:'review'}));
  const blocked={id:'blocked-job',filename:'blocked.csv',state:'blocked'};
  let reply=()=>rows;
  const {w,doc,intervals,requests}=await openQueue(t,()=>reply(),{queue_states:states});
  const field=doc.querySelector('#queue_state_field'), filter=doc.querySelector('#queue_state');
  assert.ok(field && !field.hidden && filter?.tagName==='SELECT','A capable server must expose the queue state filter');
  assert.equal(filter.value,'');
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const choose=state=>{filter.value=state;filter.dispatchEvent(new w.Event('change'));};
  const shown=()=>[...doc.querySelectorAll('#jobs button span')].map(node=>node.textContent);
  function checkQuery(state,before=null) {
    const query=requests.at(-1).searchParams;
    assert.equal(query.get('limit'),'101');
    assert.equal(query.get('state'),state);
    assert.equal(query.get('before'),before);
  }
  checkQuery(null);
  choose('review');await settle();checkQuery('review');
  const firstPageLabel=doc.querySelector('#queue_page').textContent;
  reply=()=>rows.slice(100);
  doc.querySelector('#queue_older').click();await settle();
  checkQuery('review',rows[99].id);
  const olderPageLabel=doc.querySelector('#queue_page').textContent;
  assert.notEqual(olderPageLabel,firstPageLabel);
  assert.deepEqual(shown(),[rows[100].filename]);

  reply=()=>{throw new Error('synthetic filter failure');};
  choose('blocked');await settle();checkQuery('blocked');
  assert.equal(filter.value,'review');
  assert.equal(doc.querySelector('#queue_page').textContent,olderPageLabel);
  assert.deepEqual(shown(),[rows[100].filename]);
  assert.equal(doc.querySelector('#queue_feedback').hidden,false);

  let finishSlow;
  reply=()=>new Promise(resolve=>{finishSlow=resolve;});
  choose('failed');checkQuery('failed');
  reply=()=>[blocked];
  choose('blocked');await settle();checkQuery('blocked');
  assert.deepEqual(shown(),[blocked.filename]);
  assert.equal(doc.querySelector('#queue_page').textContent,firstPageLabel);
  finishSlow([]);await settle();
  assert.equal(filter.value,'blocked');
  assert.deepEqual(shown(),[blocked.filename]);
  assert.equal(doc.querySelector('#queue_feedback').hidden,true);

  const requestCount=requests.length;
  reply=()=>[];
  intervals.get(3000)();await settle();
  assert.equal(requests.length,requestCount+1);
  checkQuery('blocked');
  assert.equal(filter.value,'blocked');
  assert.deepEqual(shown(),[]);
  assert.ok(doc.querySelector('#jobs .help').textContent.includes(filter.selectedOptions[0].textContent));

  reply=()=>rows;
  choose('');await settle();checkQuery(null);
  assert.deepEqual(shown(),rows.slice(0,100).map(row=>row.filename));
  assert.equal(doc.querySelector('#queue_newer').disabled,true);

  reply=()=>new Promise(resolve=>{finishSlow=resolve;});
  choose('review');checkQuery('review');
  doc.querySelector('#logout').click();await settle();
  finishSlow(rows);await settle();
  assert.deepEqual(shown(),[]);
  assert.equal(filter.value,'');
  assert.equal(field.hidden,true);
});

test('queue filename search keeps typed text separate from its applied scope and session',async t=>{
  const term='\u590d\u6838_%', retryTerm='retry.csv', original={id:'initial',filename:'initial.csv',state:'review'};
  const rows=Array.from({length:101},(_,i)=>({id:'blocked-'+i,filename:term+i+'.csv',state:'blocked'}));
  let reply=()=>[original];
  const {doc,w,requests,searches,intervals}=await openQueue(t,()=>reply(),{
    queue_states:['review','blocked'], queue_filename_search:true
  });
  const form=doc.querySelector('#queue_search_form'), input=doc.querySelector('#queue_filename');
  assert.ok(form && !form.hidden && input,'A capable server must offer explicit filename lookup');
  const scope=doc.querySelector('#queue_search_scope'), filter=doc.querySelector('#queue_state');
  const type=value=>{input.value=value;input.dispatchEvent(new w.Event('input',{bubbles:true}));};
  const submit=()=>form.requestSubmit();
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const shown=()=>[...doc.querySelectorAll('#jobs button span')].map(node=>node.textContent);
  const expectSearch=(filename,extra={})=>assert.deepEqual(searches.at(-1),
    {url:'/api/jobs/search',method:'POST',body:{filename,limit:101,...extra}});
  const initialGets=requests.length;
  type(term);await settle();
  assert.equal(requests.length,initialGets);assert.equal(searches.length,0);
  assert.deepEqual(shown(),[original.filename]);
  reply=()=>rows;
  submit();await settle();expectSearch(term);
  assert.ok(scope.textContent.includes(term));
  type('another draft');
  const beforePoll=searches.length;
  intervals.get(3000)();await settle();expectSearch(term);
  assert.equal(searches.length,beforePoll+1);
  assert.equal(input.value,'another draft');
  assert.ok(!scope.textContent.includes('another draft'));
  reply=()=>rows.slice(100);
  doc.querySelector('#queue_older').click();await settle();
  expectSearch(term,{before:rows[99].id});
  assert.deepEqual(shown(),[rows[100].filename]);
  reply=()=>rows;
  filter.value='blocked';filter.dispatchEvent(new w.Event('change'));await settle();
  expectSearch(term,{state:'blocked'});

  let finishOld;
  reply=()=>new Promise(resolve=>{finishOld=resolve;});
  type('slow.csv');submit();expectSearch('slow.csv',{state:'blocked'});
  const hit={id:'retry',filename:retryTerm,state:'blocked'};
  type(retryTerm);
  reply=()=>{throw new Error('synthetic filename search failure');};
  submit();await settle();expectSearch(retryTerm,{state:'blocked'});
  assert.ok(scope.textContent.includes(term));
  assert.deepEqual(shown(),rows.slice(0,100).map(row=>row.filename));
  assert.equal(doc.querySelector('#queue_feedback').hidden,false);
  reply=()=>[hit];
  submit();await settle();expectSearch(retryTerm,{state:'blocked'});
  finishOld([]);await settle();
  assert.deepEqual(shown(),[hit.filename]);
  assert.ok(scope.textContent.includes(retryTerm));

  reply=()=>rows;
  const beforeClear=requests.length;
  doc.querySelector('#queue_search_clear').click();await settle();
  assert.equal(requests.length,beforeClear+1);
  assert.deepEqual([...requests.at(-1).searchParams].sort(),[['limit','101'],['state','blocked']]);
  assert.equal(input.value,'');assert.equal(filter.value,'blocked');
  assert.ok(!scope.textContent.includes(retryTerm));

  reply=()=>new Promise(resolve=>{finishOld=resolve;});
  type(term);submit();expectSearch(term,{state:'blocked'});
  doc.querySelector('#logout').click();await settle();
  finishOld(rows);await settle();
  assert.equal(form.hidden,true);assert.equal(input.value,'');
  assert.deepEqual(shown(),[]);assert.ok(!scope.textContent.includes(term));
});

test('same-name uploads retain their own time and full ID across queue and review changes',async t=>{
  const instant='2026-11-18T15:01:02.123456+00:00', name='synthetic-copy.csv';
  const rows=Array.from({length:101},(_,i)=>({
    id:'shared-id-prefix-'+String(i).padStart(4,'0'), filename:name, state:'review', created:instant
  }));
  rows[1].created=null;rows[2].created='unrecognized';
  const job={...rows[0],candidate:{name:'Example',patient_id:'SIM-TEST',model:'deterministic-csv'},
    fields:[{id:'test-igg',date:'2026-11-18',event_id:'am',original:{code:'igg',value:'10',unit:'g/L',quote:'IgG: 10'}}]};
  let page=rows;
  const {doc,w,calls,intervals}=await openQueue(t,()=>page,{queue_filename_search:true},{['/api/jobs/'+job.id]:job});
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const button=id=>doc.querySelector('#jobs button[data-job-id="'+id+'"]');
  const toggle=doc.querySelector('#queue_show_ids');
  assert.ok(toggle && toggle.type==='checkbox','The queue must offer a checkbox for full task IDs');
  assert.equal(toggle.checked,false);
  const timeAt=(container,expected)=>{
    const time=container.querySelector('time[datetime]');
    assert.ok(time && time.textContent.trim(),'A recognized upload time must be visible and machine-readable');
    assert.equal(Date.parse(time.dateTime),Date.parse(expected));
    return time.textContent;
  };
  const assertIds=(visible=true)=>{
    assert.equal(toggle.checked,visible);
    for(const row of doc.querySelectorAll('#jobs button')){
      const id=row.querySelector('.queue-job-id');
      if(visible)assert.ok(id && !id.hidden && id.textContent.includes(row.dataset.jobId));
      else assert.ok(!id || id.hidden);
    }
  };
  assertIds(false);
  timeAt(button(job.id),instant);
  for(const row of rows.slice(1,3)){
    assert.equal(button(row.id).querySelector('time[datetime]'),null);
    assert.match(button(row.id).textContent,/\u672a|\u65e0\u6cd5|\u7f3a|\u4e0d\u8be6/);
  }
  button(job.id).click();await settle();
  const content=doc.querySelector('#content');
  assert.ok(content.textContent.includes(job.id));
  assert.equal(timeAt(content,instant),timeAt(button(job.id),instant));
  intervals.get(3000)();await settle();
  const corrected='2026-11-19T08:09:10+08:00';
  rows[0].created=corrected;job.created=corrected;
  button(job.id).focus();intervals.get(3000)();await settle();
  assert.equal(doc.activeElement,button(job.id));
  assert.equal(timeAt(button(job.id),corrected),timeAt(content,corrected));

  content.querySelector('button[data-action="modify"]').click();
  const draft=content.querySelector('.value-unit input');
  draft.value='15';draft.dispatchEvent(new w.Event('input',{bubbles:true}));
  const beforeToggle=calls.length;
  toggle.click();assertIds();
  toggle.click();assertIds(false);
  toggle.click();assertIds();
  await settle();assert.equal(calls.length,beforeToggle);
  page=rows.slice(100);
  doc.querySelector('#queue_older').click();await settle();
  assert.ok(button(rows[100].id));timeAt(button(rows[100].id),instant);assertIds();
  page=rows.slice(0,3);
  doc.querySelector('#queue_filename').value=name;doc.querySelector('#queue_search_form').requestSubmit();await settle();
  intervals.get(3000)();await settle();
  assert.ok(button(job.id));assertIds();
  assert.equal(content.querySelector('.value-unit input').value,'15');
  assert.equal(content.querySelector('#draft_notice').hidden,false);
  assert.ok(content.textContent.includes(job.id));
  const quote=content.querySelector('.edit-fields textarea');
  quote.focus();quote.value='Synthetic edited excerpt';quote.dispatchEvent(new w.Event('input',{bubbles:true}));
  const notice=content.querySelector('#draft_notice').textContent;
  const revisedTime='2026-11-19T08:10:11+08:00';
  rows[0].created=revisedTime;job.created=revisedTime;
  intervals.get(3000)();await settle();
  assert.equal(timeAt(button(job.id),revisedTime),timeAt(content,revisedTime));
  assert.equal(content.querySelector('.edit-fields textarea'),quote);
  assert.equal(doc.activeElement,quote);
  assert.equal(quote.value,'Synthetic edited excerpt');
  assert.equal(content.querySelector('.value-unit input').value,'15');
  assert.equal(content.querySelector('#draft_notice').textContent,notice);
  doc.querySelector('#logout').click();await settle();
  assert.equal(toggle.checked,false);
  assert.equal(doc.querySelector('#jobs').children.length,0);
});

test('exact job lookup distinguishes duplicate filenames and keeps applied scope during edits',async t=>{
  const first='f60487ef-0fdf-462c-bf4a-1891c6dbba7a', second='65c62cf7-45b2-4575-af39-07ea933abf60';
  const legacyId='Job-Legacy_HandOff';
  const rows=[{id:first,filename:'same.csv',state:'blocked'},{id:second,filename:'same.csv',state:'review'},
    {id:legacyId,filename:first,state:'review'}];
  let slowQuery;
  const lookup=query=>{
    if(query.filename==='slow.csv')return new Promise(resolve=>{slowQuery=resolve;});
    return rows.filter(job=>(!query.job_id||job.id===query.job_id) &&
      (!query.filename||job.filename.includes(query.filename)) && (!query.state||job.state===query.state));
  };
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const {doc,w,searches,intervals}=await openQueue(t,lookup,{
    queue_states:['blocked','review'],queue_filename_search:true,queue_job_id_search:true
  });
  const form=doc.querySelector('#queue_search_form'),mode=doc.querySelector('#queue_search_mode');
  const input=doc.querySelector('#queue_filename'),state=doc.querySelector('#queue_state'),scope=doc.querySelector('#queue_search_scope');
  assert.ok(mode && !mode.closest('[hidden]'),'A capable server must offer explicit job ID and filename modes');
  assert.equal(mode.value,'auto');
  const change=(select,value)=>{select.value=value;select.dispatchEvent(new w.Event('change'));};
  const type=value=>{input.value=value;input.dispatchEvent(new w.Event('input',{bubbles:true}));};
  const names=()=>[...doc.querySelectorAll('#jobs button')].map(node=>node.dataset.jobId);
  const expectBody=fields=>assert.deepEqual(searches.at(-1),{method:'POST',url:'/api/jobs/search',body:{limit:101,...fields}});
  doc.querySelector('#queue_show_ids').click();
  const displayed=doc.querySelector('#jobs [data-job-id="'+first+'"] .queue-job-id').textContent;
  assert.equal(displayed,'\u4efb\u52a1\u7f16\u53f7 '+first);
  type(displayed);form.requestSubmit();await settle();
  expectBody({job_id:first});assert.deepEqual(names(),[first]);
  for(const literal of ['other-label '+first,displayed.slice(0,-1)]){
    type(literal);form.requestSubmit();await settle();expectBody({filename:literal});
  }
  change(mode,'filename');type(displayed);form.requestSubmit();await settle();expectBody({filename:displayed});
  change(mode,'job_id');type(displayed);form.requestSubmit();await settle();expectBody({job_id:displayed});
  change(mode,'auto');
  type('same.csv');form.requestSubmit();await settle();
  expectBody({filename:'same.csv'});assert.deepEqual(names(),[first,second]);
  type(first);form.requestSubmit();await settle();
  expectBody({job_id:first});assert.deepEqual(names(),[first]);
  assert.ok(scope.textContent.includes(first));
  change(mode,'filename');type('draft.csv');
  const beforePoll=searches.length;
  intervals.get(3000)();await settle();
  assert.equal(searches.length,beforePoll+1);expectBody({job_id:first});
  assert.equal(mode.value,'filename');assert.equal(input.value,'draft.csv');
  change(state,'blocked');await settle();expectBody({job_id:first,state:'blocked'});
  assert.deepEqual(names(),[first]);
  change(state,'');await settle();
  type(first);form.requestSubmit();await settle();
  expectBody({filename:first});assert.deepEqual(names(),[legacyId]);
  type('slow.csv');form.requestSubmit();expectBody({filename:'slow.csv'});
  change(mode,'job_id');type(second);form.requestSubmit();await settle();
  expectBody({job_id:second});assert.deepEqual(names(),[second]);
  slowQuery([]);await settle();assert.deepEqual(names(),[second]);
  assert.ok(scope.textContent.includes(second));
  type(legacyId);form.requestSubmit();await settle();
  expectBody({job_id:legacyId});assert.deepEqual(names(),[legacyId]);
  change(state,'blocked');await settle();expectBody({job_id:legacyId,state:'blocked'});
  assert.deepEqual(names(),[]);
  const older=await openQueue(t,lookup,{queue_filename_search:true});
  const legacyMode=older.doc.querySelector('#queue_search_mode');
  assert.ok(!legacyMode||legacyMode.closest('[hidden]'));
  older.doc.querySelector('#queue_filename').value=first;
  older.doc.querySelector('#queue_search_form').requestSubmit();await settle();
  assert.deepEqual(older.searches.at(-1).body,{limit:101,filename:first});
});

test('CSV conflict controls focus the exact physical rows and return to the activating notice',async t=>{
  const {doc,requests}=await openJob(t,conflictJob);
  const buttons=[...doc.querySelectorAll('#content .error button')];
  assert.deepEqual(buttons.map(b=>b.textContent),[lineLabel(4),lineLabel(8)]);
  const panel=doc.querySelector('#content details.source-panel'), pre=panel.querySelector('pre.source');
  const initialRequests=requests.length;
  assert.equal(pre.textContent,conflictJob.text);
  for(const [i,line,text,preceding] of [[0,4,firstRow,prefix],[1,8,conflictingRow,beforeConflict]]){
    buttons[i].click();
    assert.equal(panel.open,true);
    assert.deepEqual([...pre.querySelectorAll('[data-line]')].map(node=>node.dataset.line),['4','8']);
    const mark=pre.querySelector('[data-line="'+line+'"]');
    assert.equal(doc.activeElement,mark);
    assert.equal(mark.textContent,text);
    const range=doc.createRange();
    range.selectNodeContents(pre);range.setEndBefore(mark);
    assert.equal(range.toString(),preceding);
    assert.equal(pre.textContent,conflictJob.text);
    assert.equal(pre.querySelector('img'),null);
    const back=[...panel.querySelectorAll('button')].find(b=>b.textContent==='\u8fd4\u56de\u51b2\u7a81\u63d0\u793a');
    assert.ok(back);
    back.click();
    assert.equal(doc.activeElement,buttons[i]);
  }
  assert.equal(requests.length,initialRequests);
  assert.ok(requests.every(([,method])=>method==='GET'));
});

test('conflict line controls require a blocked CSV, current positions and retained source text',async t=>{
  for(const [label,changes] of Object.entries({
    historical:{error:'Conflicting values for the same visit and field'},
    tooShort:{error:'CSV conflict for field igg on lines 4 and 99'},
    blankRow:{error:'CSV conflict for field igg on lines 2 and 8'},
    commentRow:{error:'CSV conflict for field igg on lines 6 and 8'},
    reversed:{error:'CSV conflict for field igg on lines 8 and 4'},
    unknownField:{error:'CSV conflict for field unknown_code on lines 4 and 8'},
    noText:{text:null}, otherDocument:{suffix:'.txt',filename:'fixture.txt'}, normal:{state:'review',error:null}
  })){
    const job={...conflictJob,...changes};
    const {doc}=await openJob(t,job);
    assert.equal(doc.querySelector('#content .error button'),null,label);
    const pre=doc.querySelector('#content details.source-panel pre.source');
    assert.equal(pre?.textContent??null,job.text,label);
    assert.equal(doc.querySelector('#content pre.source [data-line]'),null,label);
  }
});
