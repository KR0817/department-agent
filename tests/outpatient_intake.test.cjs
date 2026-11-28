/* Clinical intake UI regression. Requests and patient records are synthetic. */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {JSDOM}=require('../frontend/node_modules/jsdom');
const script=fs.readFileSync(path.join(__dirname,'../clinical/static/outpatient-intake.js'),'utf8');
const patient={patient_id:'SYN-001',name:'Fixture One'};
const deferred=()=>{let resolve;const promise=new Promise(done=>{resolve=done;});return {promise,resolve};};

function fixture(t,handlers={}){
  const dom=new JSDOM('<main></main>',{runScripts:'outside-only',url:'http://localhost/'});
  t.after(()=>dom.window.close());
  const w=dom.window,doc=w.document,host=doc.querySelector('main'),state={};
  w.eval(script);
  const labels=w.DepartmentOutpatientIntake.fieldLabels;
  const fields={...Object.fromEntries(Object.keys(labels).map(k=>[k,''])),visit_time:'2026-01-05',chief_complaint:'Synthetic complaint.'};
  const preview={id:'example',filename:'sample.txt',method:'digital-text',fields,text:'Invented text',...patient,...handlers.preview};
  const calls=[];
  const ctx={documentMode:'synthetic',el(tag,text,cls){
    const node=doc.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node;
  },async api(route,body){
    calls.push({route,body});
    if(route.endsWith('/recognize')||route.endsWith('/recognize-local'))return handlers.recognize?handlers.recognize():preview;
    if(route==='patient-registry')return {patients:handlers.patients||[patient]};
    if(route.endsWith('/source'))return handlers.source();
    if(route.endsWith('/confirm'))return handlers.confirm?handlers.confirm(body):{id:preview.id,patient_id:body.patient_id};
    assert.fail('Unexpected route '+route);
  }};
  const render=()=>w.DepartmentOutpatientIntake.mount(host,ctx,state,()=>true,handlers.ownsSession||(()=>true));
  const {openFile}=render();
  const get=id=>doc.getElementById('outpatient_'+id);
  function input(id,value){
    const node=get(id);node.value=value;node.dispatchEvent(new w.Event('input'));
  }
  function selectFile(filename){
    const file=get('file');Object.defineProperty(file,'files',{configurable:true,value:[new w.File(['synthetic'],filename)]});
    file.dispatchEvent(new w.Event('change'));
    return new Promise(done=>setImmediate(done));
  }
  function recognize(){return selectFile('sample.txt');}
  return {w,host,ctx,fields,preview,calls,get,input,selectFile,recognize,state,render,openFile};
}

test('preview retries an incomplete original and preserves edited fields and source identity',async t=>{
  const incoming=deferred(),bytes=Uint8Array.of(65,0,255),downloads=[];
  const response=(type,data,length)=>new Response(data,{headers:{'Content-Type':type,'Content-Length':String(length)}});
  const replies=[incoming.promise,response('text/html','login',5),response('application/octet-stream',bytes,bytes.length)];
  const f=fixture(t,{source:()=>replies.shift()});
  f.w.URL.createObjectURL=blob=>{assert.equal(blob.size,bytes.length);return 'blob:http://localhost/fixture';};
  f.w.URL.revokeObjectURL=()=>{};
  f.w.HTMLAnchorElement.prototype.click=function(){downloads.push(this.download);};
  await f.recognize();
  f.input('past_history','Edited synthetic history');
  const panel=f.host.querySelector('.outpatient-source');panel.open=true;
  const action=panel.querySelector('button'),status=panel.querySelector('[role=status]');
  assert.ok(action&&status);
  const first=action.onclick();
  await action.onclick();
  assert.equal(f.calls.filter(call=>call.route.endsWith('/source')).length,1);
  incoming.resolve(response('application/octet-stream',bytes,bytes.length+1));
  await first;
  assert.deepEqual(downloads,[]);
  assert.equal(action.disabled,false);assert.ok(status.textContent);
  await action.onclick();
  assert.deepEqual(downloads,[]);
  await action.onclick();
  assert.deepEqual(downloads,['sample.txt']);
  assert.equal(f.get('past_history').value,'Edited synthetic history');
  assert.deepEqual(f.calls.filter(call=>call.route.endsWith('/source')).map(call=>call.route),
    Array(3).fill('outpatient-records/example/source'));
});

test('confirms reviewed values into the exact patient, once, after explicit review',async t=>{
  const wait=deferred(),f=fixture(t,{confirm:()=>wait.promise});
  assert.equal(f.get('synthetic'),null);
  assert.equal(f.get('recognize'),null);
  await f.recognize();
  assert.deepEqual([...f.calls[0].body.keys()],['file']);
  assert.equal(f.calls.length,2);
  for(const [key,value] of Object.entries(f.fields))assert.equal(f.get(key).value,value);
  assert.match(f.get('target_status').textContent,/SYN-001/);
  f.input('past_history','Explicit negative from source.');
  f.input('visit_time','2026-01-05 15:20');
  f.render();
  assert.equal(f.get('past_history').value,'Explicit negative from source.');
  const commit=f.get('confirm').onclick(),second=f.get('confirm');
  assert.equal(second.disabled,true);
  await second.onclick();
  assert.equal(f.calls.filter(c=>c.route.endsWith('/confirm')).length,1);
  assert.equal(f.calls.at(-1).body.fields.visit_time,'2026-01-05T15:20');
  assert.equal(f.calls.at(-1).body.create_patient,false);
  wait.resolve({id:'confirmed-original',patient_id:'SYN-001'});await commit;
  assert.equal(f.get('saved_link').getAttribute('href'),'#record/SYN-001/outpatient/confirmed-original');
  assert.equal(f.state.pending,false);
});

test('name conflict blocks both existing and new-patient confirmation',async t=>{
  const f=fixture(t,{preview:{name:'Different Fixture'}});
  await f.recognize();assert.equal(f.get('confirm').disabled,true);
  f.get('create_patient').click();assert.equal(f.get('confirm').disabled,true);
  assert.equal(f.get('patient_id').readOnly,true);
  assert.equal(f.get('name').readOnly,true);
  assert.equal(f.calls.length,2);
});

test('name alone never selects a patient; first visits require explicit new registration',async t=>{
  const f=fixture(t,{preview:{patient_id:''}});
  await f.recognize();assert.equal(f.get('confirm').disabled,true);
  f.get('pick_SYN-001').click();assert.equal(f.get('confirm').disabled,false);
  f.get('create_patient').click();assert.equal(f.get('confirm').disabled,true);
  f.input('patient_id','SYN-002');assert.equal(f.get('confirm').disabled,false);
  await f.get('confirm').onclick();
  assert.equal(f.calls.at(-1).body.create_patient,true);
  assert.equal(f.get('saved_link').getAttribute('href'),'#record/SYN-002/outpatient/example');
});

test('switching files invalidates a delayed recognition response',async t=>{
  const first=deferred(),second=deferred(),uploads=[first,second],f=fixture(t,{recognize:()=>uploads.shift().promise});
  f.recognize();f.selectFile('second.png');
  first.resolve(f.preview);await new Promise(done=>setImmediate(done));
  assert.equal(f.get('confirm'),null);
  assert.equal(f.state.file.name,'second.png');
  second.resolve({...f.preview,filename:'second.png'});await new Promise(done=>setImmediate(done));
  assert.equal(f.state.preview.filename,'second.png');
  assert.deepEqual(f.calls.map(c=>c.route),['outpatient-records/recognize','outpatient-records/recognize','patient-registry']);
});

test('invalid files stay local and a failed recognition can retry the same file',async t=>{
  let attempts=0;
  const f=fixture(t,{recognize:()=>{if(++attempts===1)throw Object.assign(Error('unreadable'),{status:422});return f.preview;}});
  await f.selectFile('sample.pdf');
  assert.equal(f.calls.length,0);
  assert.equal(f.state.pending,false);
  await f.recognize();
  assert.equal(f.openFile(new f.w.File(['new visit'],'next.txt')),false);
  assert.match(f.state.error,/文字清晰/);
  assert.doesNotMatch(f.state.error,/SJD-SYNTHETIC/);
  assert.ok(f.get('recognize'));
  await f.get('recognize').onclick();
  assert.equal(f.state.preview.filename,'sample.txt');
  assert.equal(f.calls[0].body.get('file'),f.calls[1].body.get('file'));
});

test('composer files wait for the current review and start with a fresh identity after saving',async t=>{
  const first=deferred(),save=deferred();
  const f=fixture(t,{recognize:()=>f.calls.length===1?first.promise:{...f.preview,id:'next',patient_id:'',name:''},confirm:()=>save.promise});
  const file=new f.w.File(['visit'],'first.TXT'),next=new f.w.File(['other visit'],'second.txt');
  assert.equal(f.openFile(file),true);assert.equal(f.openFile(next),false);
  first.resolve(f.preview);await new Promise(done=>setImmediate(done));
  f.input('past_history','Reviewed original');
  assert.equal(f.openFile(next),false);assert.equal(f.get('past_history').value,'Reviewed original');
  const commit=f.get('confirm').onclick();
  assert.equal(f.openFile(next),false);
  save.resolve({id:'example',patient_id:patient.patient_id});await commit;
  assert.equal(f.openFile(next),true);await new Promise(done=>setImmediate(done));
  assert.equal(f.state.preview.id,'next');assert.equal(f.state.target,undefined);
  assert.equal(f.get('confirm').disabled,true);
  assert.equal(f.calls.filter(call=>call.route.endsWith('/recognize')).length,2);
});

test('composer rejects invalid files and obsolete or unavailable intake views',t=>{
  let active=true;
  const f=fixture(t,{ownsSession:()=>active}),intake=f.w.DepartmentOutpatientIntake;
  const file=new f.w.File(['visit'],'visit.jpeg');
  assert.equal(f.get('file').accept,intake.accept);
  assert.equal(intake.isSupportedFile({name:'SCAN.JPG',size:10_000_000}),true);
  for(const invalid of [null,{name:'visit.pdf',size:1},{name:'scan.PNG',size:0},{name:'visit.txt',size:10_000_001}]){
    assert.equal(f.openFile(invalid),false);
  }
  active=false;assert.equal(f.openFile(file),false);active=true;
  f.ctx.outpatientIntakeAvailable=false;assert.equal(f.openFile(file),false);
  f.ctx.outpatientIntakeAvailable=true;
  const current=f.render();assert.equal(f.openFile(file),false);
  f.host.remove();assert.equal(current.openFile(file),false);
  assert.equal(f.calls.length,0);
});

test('an expired local listing releases the pending review for a fresh selection',async t=>{
  let first=true;
  const f=fixture(t,{recognize:()=>{if(first){first=false;throw Object.assign(Error('expired'),{status:410});}return f.preview;}});
  const file={name:'visit.txt',size:100,relative_path:'day/visit.txt',listing_id:'expired'};
  assert.equal(f.openFile(file),true);await new Promise(done=>setImmediate(done));
  assert.equal(f.state.pending,false);assert.match(f.state.error,/重新发送文件夹路径/);
  assert.equal(f.openFile({...file,listing_id:'fresh'}),true);await new Promise(done=>setImmediate(done));
  assert.equal(f.state.preview.id,f.preview.id);assert.ok(f.get('confirm'));
  assert.deepEqual(f.calls.filter(c=>c.route.endsWith('/recognize-local')).map(c=>c.body.listing_id),['expired','fresh']);
});
