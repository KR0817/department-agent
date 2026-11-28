/* Real knowledge UI state with synthetic responses; no model or network access. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require('../frontend/node_modules/jsdom');
const source = fs.readFileSync(path.join(__dirname, '../clinical/static/department.js'), 'utf8');
const assistant = fs.readFileSync(path.join(__dirname, '../clinical/static/assistant.js'), 'utf8');
const catalog = {index_sha256:'a'.repeat(64), sources:[], collaboration:{enabled:true,providers:['local','kimi']},consultation:{enabled:true,providers:[
  {provider:'local',model:'qwen3:14b',configured:true,enabled:true},
  {provider:'deepseek',model:'deepseek-flash',configured:true,enabled:true},
  {provider:'kimi',model:'kimi-k2.6',configured:false,enabled:false}]}};
function deferred(){let resolve;const promise=new Promise(done=>{resolve=done;});return {promise,resolve};}
function answer(text='Synthetic response only.'){return {kind:'herb',subject:'SyntheticHerb',status:'answer',provider:'local',sections:[{key:'identity',text,evidence_ids:[]}],references:[],evidence_status:'no_matching_passages'};}
async function fixture(handler=async()=>answer(), inventory=catalog, beforeRender){
  const dom=new JSDOM('<main id="content"></main>',{runScripts:'outside-only',url:'http://127.0.0.1:19999'}),w=dom.window;
  w.matchMedia=()=>({matches:false});w.HTMLElement.prototype.scrollIntoView=()=>{};
  w.eval(source);w.eval(assistant);
  let current=true;const requests=[],box=w.document.getElementById('content');
  const ctx={el:(tag,text,cls)=>{const e=w.document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;},
    error:(target,error)=>{target.textContent='Synthetic error: '+error.name;},isCurrent:()=>current,
    api:async(path,body,signal)=>{requests.push({path,body,signal});return path.endsWith('/catalog')?structuredClone(inventory):handler(path,body,signal);}};
  beforeRender?.(w);
  await w.Department.render('knowledge',box,ctx);
  const get=id=>w.document.getElementById(id);
  const change=(id,value)=>{
    const control=get(id);
    if(id==='department_mode'){control.querySelector('[data-mode="'+value+'"]').click();return;}
    if(['department_collaboration','department_provider','department_expert_provider'].includes(id)){
      assert.equal(control.tagName,'FIELDSET');
      const option=control.querySelector('input[type="radio"][value="'+value+'"]');
      assert.ok(option,id+' '+value);
      option.labels[0].click();
      assert.equal(option.checked,true);
      return;
    }
    control.value=value;control.dispatchEvent(new w.Event('change'));
  };
  const input=(id,value)=>{const control=get(id);control.value=value;control.dispatchEvent(new w.Event('input'));};
  const submit=()=>box.querySelector('form').onsubmit({preventDefault(){}});
  const herb=()=>{change('department_mode','herb');input('department_subject','SyntheticHerb');input('department_question','Explain this fictional item.');};
  return {w,box,ctx,get,change,input,submit,herb,requests,setCurrent:value=>{current=value;}};
}

test('Kimi binding is limited to enabled desktops and submits only a fixed action',async()=>{
  let bound=false;
  const f=await fixture(async(path,body)=>{
    assert.equal(path,'department/knowledge/kimi-binding');
    if(body){assert.deepEqual(Object.keys(body),['action']);bound=true;}
    return {bound,window_open:false,window_failed:false};
  },{...catalog,can_manage_kimi_binding:true});
  try{
    const action=f.get('department_kimi_binding_action'),panel=action.closest('details');
    assert.equal(panel.open,false);
    panel.open=true;
    await new Promise(done=>setTimeout(done,20));
    assert.equal(action.disabled,false);assert.match(panel.textContent,/尚未绑定/);
    action.click();await new Promise(done=>setTimeout(done,20));
    assert.match(panel.textContent,/重启工作台后会自动使用/);
    assert.equal(action.textContent,'更换 Kimi 密钥');
    action.click();await new Promise(done=>setTimeout(done,20));
    assert.deepEqual(f.requests.filter(r=>r.body).map(r=>r.body.action),['bind','replace']);
    assert.equal(panel.querySelector('input'),null);
  }finally{f.w.close();}
  const staff=await fixture();
  try{assert.equal(staff.get('department_kimi_binding_action'),null);}finally{staff.w.close();}
  const demo=await fixture(undefined,{...catalog,data_origin:'synthetic',can_manage_api_bindings:true});
  try{assert.equal(demo.get('department_api_settings'),null);}finally{demo.w.close();}
});

test('home settings open once and preserve independent provider status and actions',async()=>{
  let deepseekBound=false;
  const f=await fixture(async(path,body)=>{
    assert.match(path,/^department\/knowledge\/api-binding\/(kimi|deepseek)$/);
    if(body){assert.deepEqual(Object.keys(body),['action']);if(path.endsWith('/deepseek'))deepseekBound=true;}
    return {bound:path.endsWith('/kimi')||deepseekBound,window_open:false,window_failed:false};
  },{...catalog,can_manage_api_bindings:true},w=>w.Department.openApiSettings());
  try{
    await new Promise(done=>setTimeout(done,20));
    const panel=f.get('department_api_settings'),kimi=f.get('department_kimi_binding_action'),
      deepseek=f.get('department_deepseek_binding_action');
    assert.ok(panel.open);
    assert.equal(f.w.document.activeElement,panel.querySelector('summary'));
    assert.equal(kimi.textContent,'更换 Kimi 密钥');
    assert.equal(deepseek.textContent,'绑定 DeepSeek');
    assert.equal(f.requests.filter(r=>r.body).length,0);
    deepseek.click();await new Promise(done=>setTimeout(done,20));
    assert.equal(deepseek.textContent,'更换 DeepSeek 密钥');
    kimi.click();await new Promise(done=>setTimeout(done,20));
    assert.deepEqual(f.requests.filter(r=>r.body).map(r=>[r.path,r.body.action]),[
      ['department/knowledge/api-binding/deepseek','bind'],['department/knowledge/api-binding/kimi','replace']]);
    assert.equal(panel.querySelector('input'),null);
    await f.w.Department.render('knowledge',f.box,f.ctx);
    assert.equal(f.get('department_api_settings').open,false);
  }finally{f.w.close();}
});

test('catalog search resolves publication links locally and matches only their identifier field',async()=>{
  const exact='Synthetic alpha', longer='Synthetic alphabet', other='Title about PMID 9876543 and 10.9999/one(a)';
  const sources=[
    {id:'one',title:exact,doi:'https://doi.org/10.9999/One(A)',pmid:'9876543',disease:'sjd'},
    {id:'longer',title:longer,doi:'10.9999/one(a)-extra',pmid:'98765432',disease:'ra'},
    {id:'other',title:other,doi:'10.9999/other',pmid:'9876544',disease:'ra'}
  ].map(row=>({...row,retrieval_eligible:true}));
  const f=await fixture(undefined,{...catalog,sources});
  f.change('department_mode','literature');
  try {
    const outbound=[];
    f.w.fetch=(...args)=>outbound.push(args);
    f.w.open=(...args)=>outbound.push(args);
    const cards=()=>[...f.box.querySelectorAll('.department-source-list button')].slice(1);
    const search=(query,expected)=>{
      f.input('department_source_search',query);
      assert.deepEqual(cards().map(button=>button.firstChild.textContent),expected,query);
    };
    search('SYNTHETIC ALPH',[exact,longer]);
    search('9876543',[exact,longer,other]);
    search('10.9999/one(a)',[exact,longer,other]);
    const doiLink='https://dx.doi.org/10.9999/ONE%28A%29?source=local#citation';
    search(doiLink,[exact]);
    search('https://doi.org/10.9999/one(a)-extra',[longer]);
    search('https://pubmed.ncbi.nlm.nih.gov/9876543/?lang=en#abstract',[exact]);
    search('https://pubmed.ncbi.nlm.nih.gov/%39876543/',[exact]);
    for(const query of [
      'https://doi.org/10.9999/one%2528a%2529','https://doi.org/10.9999/one%ZZ',
      'https://doi.org.example.invalid/10.9999/one(a)','https://example.invalid/9876543/',
      'https://pubmed.ncbi.nlm.nih.gov/?term=9876543','https://pubmed.ncbi.nlm.nih.gov/9876543/references/'
    ])search(query,[]);
    f.change('department_disease','ra');
    search(doiLink,[]);
    f.change('department_disease','sjd');
    search(doiLink,[exact]);
    cards()[0].click();
    assert.equal(cards()[0].getAttribute('aria-pressed'),'true');
    assert.deepEqual(f.requests.map(row=>row.path),['department/knowledge/catalog']);
    assert.deepEqual(outbound,[]);
    assert.equal(f.w.location.href,'http://127.0.0.1:19999/');
  } finally {f.w.close();}
});

test('catalog pagination keeps the selected RIS source and resets paging after filtering',async()=>{
  const sources=Array.from({length:65},(_,i)=>({
    id:'source-'+i,title:(i%15===0?'Other':'Topic')+' study '+String(i).padStart(3,'0'),
    doi:'10.9999/study-'+i,disease:i%5===0?'sjd':'ra',access:'local_fulltext_xml',retrieval_eligible:true
  }));
  const f=await fixture(undefined,{...catalog,sources});
  f.change('department_mode','literature');
  try {
    const files=captureDownloads(f);
    const buttons=()=>[...f.box.querySelectorAll('button')].filter(button=>!button.closest('[hidden]'));
    const prev=()=>buttons().find(button=>button.textContent==='\u4e0a\u4e00\u9875');
    const next=()=>buttons().find(button=>button.textContent==='\u4e0b\u4e00\u9875');
    const cards=()=>buttons().filter(button=>button.matches('.department-source')&&button.querySelector('small'));
    const expectPage=rows=>assert.deepEqual(cards().map(button=>button.firstChild.textContent),rows.map(row=>row.title));
    expectPage(sources.slice(0,30));
    assert.ok(prev()&&next(),'The catalog must expose previous and next page controls');
    assert.equal(prev().disabled,true);
    prev().click();expectPage(sources.slice(0,30));
    next().click();expectPage(sources.slice(30,60));
    cards()[1].click();
    next().click();expectPage(sources.slice(60));
    assert.equal(next().disabled,true);
    next().click();expectPage(sources.slice(60));
    buttons().find(button=>button.textContent.includes('RIS')).click();
    assert.equal(files.length,1);
    const ris=await files[0].blob.text();
    assert.deepEqual(ris.split('\r\n').filter(line=>line.startsWith('TI  - ')),['TI  - '+sources[31].title]);
    assert.deepEqual(ris.split('\r\n').filter(line=>line.startsWith('DO  - ')),['DO  - '+sources[31].doi]);
    prev().click();expectPage(sources.slice(30,60));
    assert.equal(cards()[1].getAttribute('aria-pressed'),'true');
    const filtered=sources.filter(source=>source.title.startsWith('Topic'));
    f.input('department_source_search','Topic');
    expectPage(filtered.slice(0,30));
    next().click();expectPage(filtered.slice(30));
    assert.equal(next().disabled,true);
    f.change('department_disease','ra');
    const scoped=filtered.filter(source=>source.disease==='ra');
    expectPage(scoped.slice(0,30));
    next().click();expectPage(scoped.slice(30));
    for(const [query,expected] of [[sources[31].title,[sources[31]]],['No match',[]]]){
      f.input('department_source_search',query);expectPage(expected);
      assert.equal(prev(),undefined);assert.equal(next(),undefined);
    }
    assert.deepEqual(f.requests.map(row=>row.path),['department/knowledge/catalog']);
  } finally {f.w.close();}
});

test('assistant source selection lands on the matching catalog page before and after loading',async()=>{
  const sources=Array.from({length:32},(_,i)=>({id:'source-'+i,title:'Synthetic study '+i,retrieval_eligible:true}));
  const f=await fixture(undefined,{...catalog,sources},w=>w.Department.selectKnowledgeSource(sources[30].id));
  try {
    const expectSelection=(rows,selected)=>{
      const cards=[...f.box.querySelectorAll('.department-source-list button')].filter(b=>b.querySelector('small'));
      assert.deepEqual(cards.map(b=>b.firstChild.textContent),rows.map(source=>source.title));
      assert.deepEqual(cards.filter(b=>b.getAttribute('aria-pressed')==='true').map(b=>b.firstChild.textContent),
        selected?[selected.title]:[]);
    };
    const open=async id=>{
      f.w.Department.selectKnowledgeSource(id);
      await f.w.Department.render('knowledge',f.box,f.ctx);
    };
    expectSelection(sources.slice(30),sources[30]);
    await open(sources[0].id);expectSelection(sources.slice(0,30),sources[0]);
    await open(sources[30].id);expectSelection(sources.slice(30),sources[30]);
    await open('missing-from-catalog');expectSelection(sources.slice(0,30),null);
    assert.deepEqual(f.requests.map(row=>row.path),['department/knowledge/catalog']);
  } finally {f.w.close();}
});

test('formula lookup keeps source editions and modified formulas distinct before any model call',async()=>{
  const edition=(id,work,ingredients)=>({id,work,ingredients,publisher:'Synthetic reference',
    locator:id,url:'https://dep.mohw.gov.tw/example'});
  const formula_sources={checked_on:'2026-11-17',formulas:[
    {name:'Fictional formula',aliases:['FIC'],editions:[edition('r1','Source I',['X']),edition('r2','Source II',['X','Y'])]},
    {name:'Modified fictional formula',aliases:[],editions:[edition('r3','Source III',['Z'])]}]};
  const f=await fixture(undefined,{...catalog,formula_sources}),panel=f.get('department_formula_sources');
  assert.equal(panel.hidden,true);
  f.change('department_mode','formula');
  f.input('department_subject',' fic ');
  const cards=[...panel.querySelectorAll('[data-edition]')];
  assert.deepEqual(cards.map(c=>c.dataset.edition),['r1','r2']);
  assert.equal(cards[0].textContent.includes('X、Y'),false);
  assert.match(cards[1].textContent,/X、Y/);
  assert.equal(cards[1].querySelector('a').referrerPolicy||cards[1].querySelector('a').rel.includes('noreferrer'),true);
  cards[1].querySelector('button').click();
  assert.match(f.get('department_question').value,/Source II/);
  assert.match(f.get('department_question').value,/r2/);
  assert.equal(f.requests.some(r=>r.body),false);
  f.input('department_subject','Modified fictional formula');
  assert.equal(f.get('department_question').value,'');
  assert.deepEqual([...panel.querySelectorAll('[data-edition]')].map(c=>c.dataset.edition),['r3']);
  f.input('department_subject','X');
  assert.equal(panel.querySelector('[data-edition]'),null);
  f.change('department_mode','herb');
  assert.equal(panel.hidden,true);
  f.w.close();
});

test('herb and formula modes send the explicit API contract and render model text safely',async()=>{
  const f=await fixture(async()=>answer('<img src=x onerror=alert(1)> Synthetic text'));
  f.herb();await f.submit();
  const sent=f.requests.at(-1);assert.equal(sent.path,'department/knowledge/consult');
  assert.equal(sent.body.kind,'herb');assert.equal(sent.body.provider,'local');assert.equal(sent.body.subject,'SyntheticHerb');
  assert.equal(f.get('department_answer').querySelector('img'),null);
  assert.match(f.get('department_answer').textContent,/<img src=x/);
  f.change('department_mode','formula');assert.equal(f.get('department_answer').querySelector('article'),null);
  f.input('department_subject','SyntheticFormula');await f.submit();assert.equal(f.requests.at(-1).body.kind,'formula');
  f.w.close();
});

test('API choice requires public-topic confirmation and missing configuration stays visible',async()=>{
  const f=await fixture();f.herb();f.change('department_provider','deepseek');
  assert.equal(f.get('department_ask').disabled,true);assert.equal(f.get('department_public_topic').parentElement.hidden,false);
  f.get('department_public_topic').checked=true;f.get('department_public_topic').dispatchEvent(new f.w.Event('change'));
  assert.equal(f.get('department_ask').disabled,false);await f.submit();
  assert.equal(f.requests.at(-1).body.public_topic_confirmed,true);assert.equal(f.requests.at(-1).body.provider,'deepseek');
  f.change('department_provider','kimi');assert.equal(f.get('department_ask').disabled,true);
  assert.match(f.get('department_model_status').textContent,/\u5c1a\u672a\u914d\u7f6e/);f.w.close();
});

test('single and expert choices remember their models and require fresh consent after a scope switch',async()=>{
  const inventory=structuredClone(catalog);
  inventory.collaboration.modes=['local','local_kimi','all_kimi'];
  Object.assign(inventory.consultation.providers[2],{configured:true,enabled:true,model:'kimi-k3.1-pro'});
  const f=await fixture(undefined,inventory);
  try{
    f.herb();
    f.change('department_mode','formula');
    const mode='department_collaboration',single='department_provider',expert='department_expert_provider';
    for(const [id,values] of [[mode,['single','experts']],[single,['local','deepseek','kimi']],[expert,['local','kimi','kimi_all']]]){
      const group=f.get(id),radios=[...group.querySelectorAll('input[type="radio"]')];
      assert.ok(group.querySelector('legend').textContent.trim());
      assert.deepEqual(radios.map(r=>r.value),values);
      assert.ok(radios.every(r=>r.name===id&&r.labels[0].textContent.trim()&&r.tabIndex===0));
      assert.equal(radios.filter(r=>r.checked).length,1);
    }
    const topic=f.get('department_public_topic'),evidence=f.get('department_public_evidence'),submit=f.get('department_ask');
    f.change(single,'deepseek');topic.click();assert.equal(submit.disabled,false);
    f.change(mode,'experts');assert.equal(topic.checked,false);
    f.change(expert,'kimi_all');topic.click();evidence.click();assert.equal(submit.disabled,false);

    f.change(mode,'single');
    assert.equal(f.get(single).querySelector(':checked').value,'deepseek');
    assert.equal(topic.checked,false);assert.equal(evidence.checked,false);assert.equal(submit.disabled,true);
    topic.click();assert.equal(submit.disabled,false);
    f.change(mode,'experts');
    assert.equal(f.get(expert).querySelector(':checked').value,'kimi_all');
    assert.equal(topic.checked,false);assert.equal(evidence.checked,false);
    await f.submit();
    topic.click();assert.equal(submit.disabled,true);await f.submit();
    assert.deepEqual(f.requests.map(r=>r.path),['department/knowledge/catalog']);
    evidence.click();assert.equal(submit.disabled,false);
  }finally{f.w.close();}
});

test('editing a pending question aborts waiting and discards the stale answer',async()=>{
  const wait=deferred(),f=await fixture(()=>wait.promise);f.herb();const pending=f.submit();const request=f.requests.at(-1);
  f.input('department_question','Changed fictional question.');assert.equal(request.signal.aborted,true);
  wait.resolve(answer('STALE-MARKER'));await pending;
  assert.doesNotMatch(f.get('department_answer').textContent,/STALE-MARKER/);assert.equal(f.get('department_ask').disabled,false);f.w.close();
});

test('changing mode or provider cannot install an old answer',async()=>{
  for(const [id,value] of [['department_mode','formula'],['department_provider','deepseek']]){
    const wait=deferred(),f=await fixture(()=>wait.promise);f.herb();const pending=f.submit();
    f.change(id,value);wait.resolve(answer('STALE-MARKER'));await pending;
    assert.doesNotMatch(f.get('department_answer').textContent,/STALE-MARKER/);f.w.close();
  }
});

test('a new view rejects responses belonging to the prior rendered view',async()=>{
  const wait=deferred(),f=await fixture(()=>wait.promise);f.herb();const pending=f.submit();
  f.setCurrent(false);f.setCurrent(true);await f.w.Department.render('knowledge',f.box,f.ctx);
  wait.resolve(answer('STALE-VIEW'));await pending;assert.doesNotMatch(f.get('department_answer').textContent,/STALE-VIEW/);f.w.close();
});

test('cancel and logout abort pending work and clear answer state',async()=>{
  for(const logout of [false,true]){
    const wait=deferred(),f=await fixture(()=>wait.promise);f.herb();const pending=f.submit(),request=f.requests.at(-1);
    if(logout)f.w.Department.clear();else f.get('department_cancel').click();
    assert.equal(request.signal.aborted,true);wait.resolve(answer('STALE-SESSION'));await pending;
    if(logout)await f.w.Department.render('knowledge',f.box,f.ctx);
    assert.doesNotMatch(f.get('department_answer').textContent,/STALE-SESSION/);f.w.close();
  }
});

test('literature mode retains its original extraction payload',async()=>{
  const f=await fixture(async()=>({status:'insufficient',extracts:[]}));
  f.change('department_mode','literature');
  f.input('department_question','Synthetic literature question');await f.submit();
  assert.equal(f.requests.at(-1).path,'department/knowledge/extract');assert.equal('provider' in f.requests.at(-1).body,false);
  assert.equal(f.get('department_subject').parentElement.hidden,true);f.w.close();
});

test('the knowledge page answers the original wording once by default and discards a stale reply',async()=>{
  const wait=deferred(),question='干燥综合征一般是怎么确诊的呀';
  const f=await fixture(async()=>wait.promise);
  try{
    assert.equal(f.get('department_mode').querySelector('[aria-pressed=true]').dataset.mode,'general');
    f.input('department_question',question);
    const pending=f.submit();await f.submit();
    const requests=f.requests.filter(r=>r.path!=='department/knowledge/catalog');
    assert.equal(requests.length,1);
    assert.equal(requests[0].path,'department/knowledge/ask');
    assert.equal(JSON.stringify(requests[0].body),JSON.stringify({question,public_question:true}));
    wait.resolve({status:'answered',origin:'kimi',answer:'Public response',sources:[]});await pending;
    assert.match(f.get('department_answer').textContent,/Kimi 回答/);
    f.input('department_question','新问题');
    assert.doesNotMatch(f.get('department_answer').textContent,/Public response/);
  }finally{f.w.close();}
});

function expertAnswer(){return {workflow:'expert-knowledge-v1',kind:'herb',subject:'SyntheticHerb',status:'partial',
  roles:{tcm:'completed',evidence:'failed',pharmacy:'completed',synthesis:'completed'},
  reports:{tcm:{status:'complete',claims:[{id:'tcm:1',text:'<img src=x> Synthetic claim',basis:'model_knowledge'}],uncertainties:[]},
    evidence:{status:'failed',claims:[],uncertainties:[]},pharmacy:{status:'complete',claims:[],uncertainties:[],concerns:[{text:'RETAINED-REVIEW-CONCERN',claim_ids:['tcm:1']}]}}
  ,synthesis:{overview:'Synthetic summary.',selected_claim_ids:['tcm:1'],unresolved:[]},references:[],result_sha256:'b'.repeat(64)};}

test('RIS downloads only catalog metadata for the selected source or current answer',async(t)=>{
  const indexed = (id, metadata) => ({id,access:'local_fulltext_xml',retrieval_eligible:true,...metadata});
  const sources = [
    indexed('a',{title:'合成研究\r\nAU  - 假作者',doi:'10.0000/example',journal:'Synthetic Journal',year:2026}),
    indexed('b',{title:'Duplicate',doi:'https://doi.org/10.0000/%45XAMPLE?ref=fixture#cite',pmid:'99999991'}),
    indexed('c',{title:'Duplicate PMID',pmid:'99999991'}),
    indexed('d',{title:'',pmid:'99999992',title_zh:'Generated translation',year:'x2026'}),
    indexed('e',{title:'Missing identifiers',doi:'10.0000/bad\nER  - ',pmid:'invalid'}),
    indexed('f',{title:'Private record',doi:'10.0000/private',access:'private'}),
    indexed('unused',{title:'Unused article',doi:'10.0000/unused'})
  ];
  const rows = ['a','a','c','b','d','e','f','unregistered'].map(source_id=>({
    source_id,title:'Untrusted answer title',quote:'Passage text',answer_zh:'Generated statement',doi:'10.0000/invented'
  }));
  for(const mode of ['literature','herb','expert']){
    await t.test(mode,async()=>{
      const result=mode==='literature'?{extracts:rows}:mode==='herb'?{...answer(),references:rows}:{...expertAnswer(),references:rows};
      const f=await fixture(async()=>result,{...catalog,sources});
      f.change('department_mode','literature');
      let output,filename;
      f.w.Blob=Blob;
      f.w.URL.createObjectURL=blob=>{output=blob;return 'blob:fixture';};
      f.w.HTMLAnchorElement.prototype.click=function(){filename=this.download;};
      const buttons=()=>[...f.box.querySelectorAll('button')];
      const read=async()=>new TextDecoder('utf-8',{fatal:true}).decode(await output.arrayBuffer());
      const first='TY  - JOUR\r\nTI  - 合成研究 AU - 假作者\r\nJF  - Synthetic Journal\r\nPY  - 2026\r\nDO  - 10.0000/example\r\n';
      try {
        assert.ok(!buttons().some(b=>b.textContent.includes('RIS')));
        buttons().find(b=>b.classList.contains('department-source') && b.textContent.startsWith('合成研究')).click();
        buttons().find(b=>b.textContent.startsWith('导出所选文献')).click();
        assert.equal(await read(),first+'ER  - \r\n');
        assert.equal(filename,'literature-references.ris');
        assert.equal(f.requests.length,1);
        if(mode==='literature')f.input('department_question','Synthetic private question');
        else {f.herb();if(mode==='expert')f.change('department_collaboration','experts');}
        await f.submit();
        const before=f.requests.length;
        const control=[...f.get('department_answer').querySelectorAll('button')].find(b=>b.textContent.includes('RIS'));
        assert.match(control.textContent,/2 篇/);
        assert.match(f.get('department_answer').textContent,/3 项未找到/);
        control.click();
        assert.equal(await read(),first+'UR  - https://pubmed.ncbi.nlm.nih.gov/99999991/\r\nER  - \r\n\r\nTY  - GEN\r\nUR  - https://pubmed.ncbi.nlm.nih.gov/99999992/\r\nER  - \r\n');
        assert.equal(f.requests.length,before);
      } finally {f.w.close();}
    });
  }
});

test('RIS withholds connected sources with competing DOI or PMID values',async()=>{
  const sources=[
    ['10.0000/a','99999981'], ['10.0000/a','99999982'], ['','99999982'],
    ['10.0000/b','99999983'], ['10.0000/c','99999983'],
    ['10.0000/uncontested','']
  ].map(([doi,pmid],index)=>({id:String(index),title:'Fixture '+index,access:'local_fulltext_xml',doi,pmid}));
  const extracts=sources.map(source=>({source_id:source.id,title:source.title}));
  const f=await fixture(async()=>({extracts}),{...catalog,sources});
  f.change('department_mode','literature');
  let file;
  f.w.Blob=Blob;
  f.w.URL.createObjectURL=blob=>{file=blob;return 'blob:fixture';};
  f.w.HTMLAnchorElement.prototype.click=()=>{};
  try {
    f.input('department_question','Review source metadata');await f.submit();
    const panel=f.get('department_answer'),download=[...panel.querySelectorAll('button')].find(b=>b.textContent.includes('RIS'));
    assert.match(download.textContent,/1 篇/);
    assert.match(panel.textContent,/2 组文献标识冲突/);
    download.click();
    assert.equal(await file.text(),'TY  - GEN\r\nTI  - Fixture 5\r\nDO  - 10.0000/uncontested\r\nER  - \r\n');
  } finally {f.w.close();}
});

test('the synthetic catalog has no citation download',async()=>{
  const demo=JSON.parse(fs.readFileSync(path.join(__dirname,'../knowledge/data/demo.json'),'utf8'));
  const source={id:demo.source_id,title:demo.title,title_zh:demo.title_zh,access:'synthetic_fixture',retrieval_eligible:true};
  const identified={id:'identified',title:'Synthetic reference',doi:'10.0000/example',access:'local_fulltext_xml',retrieval_eligible:true};
  const f=await fixture(async(path,body)=>({data_origin:'synthetic',extracts:[{source_id:body.source_id}]}),{...catalog,data_origin:'synthetic',sources:[source,identified]});
  try {
    for(const row of [source,identified]){
      [...f.box.querySelectorAll('button.department-source')].find(b=>b.textContent.startsWith(row.title_zh||row.title)).click();
      f.input('department_question',demo.questions[0]);await f.submit();
      assert.equal(f.requests.at(-1).body.source_id,row.id);
      assert.ok(![...f.box.querySelectorAll('button')].some(b=>b.textContent.includes('RIS')));
    }
  } finally {f.w.close();}
});

test('read-only catalog rows keep their own readers and RIS without changing the selected question scope',async()=>{
  const reader='/api/department/knowledge/',page=reader+'page/ft_'+'a'.repeat(24),section=reader+'section/ft_'+'b'.repeat(24);
  const indexed={id:'indexed',title:'Indexed paper',retrieval_eligible:true};
  const rows=[
    {id:'paper',title:'Read-only paper',access:'local_fulltext_pdf',retrieval_eligible:false,doi:'10.9999/Paper',locator_url:page},
    {id:'section',title:'Read-only section',access:'local_fulltext_xml',locator_url:section},
    {id:'missing',title:'No locator'},
    {id:'external',title:'Malformed locator',locator_url:'https://example.invalid/reader'}
  ];
  const f=await fixture(async()=>({status:'insufficient',extracts:[]}),{...catalog,sources:[indexed,...rows]});
  f.change('department_mode','literature');
  try {
    const files=captureDownloads(f);
    const card=title=>[...f.box.querySelectorAll('.department-source')].find(node=>node.textContent.includes(title));
    card(indexed.title).click();
    const question='An unchanged synthetic question';
    f.input('department_question',question);
    for(const [i,row] of rows.entries()){
      const node=card(row.title);
      assert.ok(node);
      assert.equal(node.matches('button,[role=button]'),false,'Read-only rows cannot be scope controls');
      assert.equal(node.hasAttribute('aria-pressed'),false);
      assert.deepEqual([...node.querySelectorAll('a')].map(a=>a.getAttribute('href')),i<2?[row.locator_url]:[]);
      if(i<2){
        const reader=node.querySelector('a');
        reader.addEventListener('click',event=>event.preventDefault(),{once:true});
        reader.dispatchEvent(new f.w.MouseEvent('click',{bubbles:true,cancelable:true}));
      }
      node.click();
    }
    const download=[...card(rows[0].title).querySelectorAll('button')].find(b=>b.textContent.includes('RIS'));
    assert.ok(download);
    download.click();
    const ris=await files[0].blob.text();
    assert.match(ris,/TI  - Read-only paper\r\n/);
    assert.match(ris,/DO  - 10\.9999\/Paper\r\n/);
    assert.equal(card(indexed.title).getAttribute('aria-pressed'),'true');
    assert.equal(f.get('department_question').value,question);
    assert.deepEqual(f.requests.map(r=>r.path),['department/knowledge/catalog']);
    await f.submit();
    assert.equal(f.requests.at(-1).body.source_id,indexed.id);
  } finally {f.w.close();}
});

test('a stale assistant publication scope requires an explicit replacement before any knowledge request',async()=>{
  const sources=[{id:'read-only',title:'Non-indexed paper',retrieval_eligible:false,disease:'sjd'},
    {id:'usable',title:'Indexed paper',retrieval_eligible:true,disease:'sjd'}];
  for(const stale of ['read-only','removed']){
    const f=await fixture(async()=>expertAnswer(),{...catalog,sources},w=>w.Department.selectKnowledgeSource(stale));
    try {
      f.input('department_question','Synthetic literature question');
      f.change('department_disease','sjd');
      const blocked=async()=>{
        assert.equal(f.get('department_ask').disabled,true,'Require a replacement for '+stale);
        await f.submit();
        assert.equal(f.requests.length,1);
      };
      await blocked();
      f.herb();await blocked();
      f.change('department_collaboration','experts');await blocked();
      const useIndexed=stale==='read-only';
      const options=[...f.box.querySelectorAll('button.department-source')];
      (useIndexed?options.find(button=>button.textContent.includes('Indexed paper')):options[0]).click();
      assert.equal(f.get('department_ask').disabled,false);
      await f.submit();
      assert.equal(f.requests.at(-1).path,'department/knowledge/collaborate');
      assert.equal(f.requests.at(-1).body.source_id,useIndexed?'usable':'all');
    } finally {f.w.close();}
  }
});

test('expert mode defaults to local independently of single provider and retains failures and concerns',async()=>{
  const f=await fixture(async path=>path.endsWith('/collaborate')?
    {job_id:'synthetic',status:'running',stage:'tcm',roles:{tcm:'running'}}:
    {job_id:'synthetic',status:'partial',result:expertAnswer()});
  f.herb();f.change('department_provider','deepseek');f.change('department_collaboration','experts');
  assert.equal(f.get('department_provider').hidden,true);
  const pending=f.submit();await new Promise(done=>setTimeout(done,10));
  assert.match(f.box.textContent,/中医知识：处理中/);await pending;
  const sent=f.requests.find(row=>row.path.endsWith('/collaborate'));
  assert.equal(sent.body.provider,'local');assert.match(f.get('department_answer').textContent,/部分角色未完成/);
  assert.match(f.get('department_answer').textContent,/RETAINED-REVIEW-CONCERN/);
  assert.equal(f.get('department_answer').querySelector('img'),null);
  assert.equal(f.get('department_expert_review').checked,false);
  f.get('department_expert_review').checked=true;f.get('department_expert_review').dispatchEvent(new f.w.Event('change'));
  f.change('department_collaboration','single');assert.equal(f.get('department_expert_review'),null);f.w.close();
});

test('expert cancellation during polling requests server cancellation and discards later results',async()=>{
  const f=await fixture(async path=>path.endsWith('/cancel')?{status:'cancel_requested'}:
    {job_id:'synthetic',status:'running',stage:'tcm',roles:{tcm:'running'}});
  f.herb();f.change('department_collaboration','experts');const pending=f.submit();
  await new Promise(done=>setTimeout(done,10));f.get('department_cancel').click();await pending;
  assert.ok(f.requests.some(row=>row.path.endsWith('/synthetic/cancel')));
  assert.equal(f.get('department_ask').disabled,false);assert.doesNotMatch(f.get('department_answer').textContent,/Synthetic summary/);f.w.close();
});

test('export binds individual and synthesis judgments to the current result',async()=>{
  const f=await fixture(async path=>path.endsWith('/collaborate')?
    {job_id:'synthetic',status:'running'}:{job_id:'synthetic',status:'partial',result:expertAnswer()});
  f.herb();f.change('department_collaboration','experts');await f.submit();
  const select=f.box.querySelector('[data-review-item="tcm:1"]');
  select.value='partially_supported';select.dispatchEvent(new f.w.Event('change'));
  assert.ok(f.box.querySelector('[data-review-item="synthesis:overview"]'));
  let body;
  f.w.Blob=class {constructor(parts){body=JSON.parse(parts[0]);}};
  f.w.URL.createObjectURL=()=>'blob:synthetic';f.w.HTMLAnchorElement.prototype.click=()=>{};
  [...f.box.querySelectorAll('button')].find(b=>b.textContent==='下载本次协作记录').click();
  assert.equal(body.user_review.items[0].text,body.result.reports.tcm.claims[0].text);
  assert.equal(body.user_review.items[0].verdict,'partially_supported');
  assert.equal(body.user_review.clinical_approval,null);
  f.w.close();
});

test('logout interrupts polling delays and a late job creation is cancelled',async()=>{
  for(const late of [false,true]){
    const wait=deferred(),f=await fixture(async path=>path.endsWith('/cancel')?{status:'cancel_requested'}:
      late?wait.promise:{job_id:'synthetic',status:'running',stage:'tcm',roles:{tcm:'running'}});
    f.herb();f.change('department_collaboration','experts');const pending=f.submit();
    await new Promise(done=>setTimeout(done,10));f.w.Department.clear();
    if(late)wait.resolve({job_id:'synthetic',status:'running',roles:{}});
    await pending;assert.ok(f.requests.some(row=>row.path.endsWith('/synthetic/cancel')));f.w.close();
  }
});

test('a failed progress request asks the server to stop remaining roles',async()=>{
  const f=await fixture(async path=>{
    if(path.endsWith('/collaborate'))return {job_id:'synthetic',status:'running',roles:{tcm:'running'}};
    if(path.endsWith('/cancel'))return {status:'cancel_requested'};
    throw Error('Synthetic network failure');
  });
  f.herb();f.change('department_collaboration','experts');await f.submit();
  assert.ok(f.requests.some(row=>row.path.endsWith('/synthetic/cancel')));
  assert.equal(f.get('department_ask').disabled,false);f.w.close();
});

test('hybrid expert selection requires public acknowledgment and displays actual role models',async()=>{
  const inventory=structuredClone(catalog);Object.assign(inventory.consultation.providers[2],{configured:true,enabled:true,model:'kimi-k3.1-pro'});
  const models={tcm:{provider:'kimi',model:'kimi-k3.1-pro'},evidence:{provider:'local',model:'qwen3:14b'}};
  const result={...expertAnswer(),provider:'kimi',role_models:models,model_calls:[{role:'tcm',status:'completed',provider:'kimi'}]};
  const f=await fixture(async path=>path.endsWith('/collaborate')?
    {job_id:'hybrid',status:'running',role_models:models,roles:{tcm:'running',evidence:'running'}}:
    {status:'partial',result},inventory);
  f.herb();f.change('department_collaboration','experts');f.change('department_expert_provider','kimi');
  assert.equal(f.get('department_ask').disabled,true);assert.equal(f.get('department_public_topic').parentElement.hidden,false);
  assert.match(f.get('department_model_status').textContent,/kimi-k3.1-pro/);
  f.get('department_public_topic').checked=true;f.get('department_public_topic').dispatchEvent(new f.w.Event('change'));
  assert.equal(f.get('department_ask').disabled,false);const pending=f.submit();await new Promise(done=>setTimeout(done,10));
  assert.match(f.box.textContent,/Kimi API \/ kimi-k3.1-pro/);assert.match(f.box.textContent,/本地 \/ qwen3:14b/);await pending;
  const sent=f.requests.find(row=>row.path.endsWith('/collaborate'));
  assert.equal(sent.body.provider,'kimi');assert.equal(sent.body.public_topic_confirmed,true);
  assert.match(f.get('department_answer').textContent,/本地 \+ Kimi/);
  f.change('department_expert_provider','local');assert.equal(f.get('department_public_topic').checked,false);
  assert.equal(f.get('department_expert_review'),null);f.w.close();
});

test('hybrid missing key and old backend block dispatch; provider changes cancel a pending job',async()=>{
  for(const supported of [true,false]){
    const inventory=structuredClone(catalog);if(!supported)delete inventory.collaboration.providers;
    const f=await fixture(undefined,inventory);f.herb();f.change('department_collaboration','experts');f.change('department_expert_provider','kimi');
    assert.equal(f.get('department_ask').disabled,true);await f.submit();
    assert.equal(f.requests.filter(row=>row.path.endsWith('/collaborate')).length,0);f.w.close();
  }
  const f=await fixture(async()=>({job_id:'synthetic',status:'running',roles:{}}));
  f.herb();f.change('department_collaboration','experts');const pending=f.submit();await new Promise(done=>setTimeout(done,10));
  f.change('department_expert_provider','kimi');await pending;
  assert.ok(f.requests.some(row=>row.path.endsWith('/synthetic/cancel')));f.w.close();
});

test('all-Kimi requires separate public evidence consent and does not require an available local model',async()=>{
  const inventory=structuredClone(catalog);inventory.collaboration.modes=['local','local_kimi','all_kimi'];
  inventory.consultation.providers[0].enabled=false;
  Object.assign(inventory.consultation.providers[2],{configured:true,enabled:true,model:'kimi-k3.1-pro'});
  const models=Object.fromEntries(['tcm','evidence','pharmacy','synthesis'].map(role=>[role,{provider:'kimi',model:'kimi-k3.1-pro'}]));
  const f=await fixture(async()=>({...expertAnswer(),execution:'all_kimi',provider:'kimi',role_models:models}),inventory);
  f.herb();f.change('department_collaboration','experts');f.change('department_expert_provider','kimi_all');
  assert.equal(f.get('department_public_evidence').parentElement.hidden,false);
  f.get('department_public_topic').checked=true;f.get('department_public_topic').dispatchEvent(new f.w.Event('change'));
  assert.equal(f.get('department_ask').disabled,true);
  f.get('department_public_evidence').checked=true;f.get('department_public_evidence').dispatchEvent(new f.w.Event('change'));
  assert.equal(f.get('department_ask').disabled,false);assert.match(f.get('department_model_status').textContent,/最多 4 次/);
  await f.submit();const sent=f.requests.at(-1).body;
  assert.equal(sent.provider,'kimi');assert.equal(sent.expert_mode,'all_kimi');assert.equal(sent.public_evidence_confirmed,true);
  assert.match(f.get('department_answer').textContent,/全部 Kimi 3.1/);
  assert.match(f.get('department_answer').textContent,/已发送本次通用问题/);
  f.change('department_expert_provider','kimi');assert.equal(f.get('department_public_evidence').checked,false);
  assert.equal(f.get('department_public_evidence').parentElement.hidden,true);f.w.close();
});

test('all-Kimi cannot silently use an older Kimi model or unsupported server',async()=>{
  for(const supported of [false,true]){
    const inventory=structuredClone(catalog);if(supported)inventory.collaboration.modes=['all_kimi'];
    Object.assign(inventory.consultation.providers[2],{configured:true,enabled:true,model:'kimi-k2.6'});
    const f=await fixture(undefined,inventory);f.herb();f.change('department_collaboration','experts');f.change('department_expert_provider','kimi_all');
    for(const id of ['department_public_topic','department_public_evidence']){f.get(id).checked=true;f.get(id).dispatchEvent(new f.w.Event('change'));}
    assert.equal(f.get('department_ask').disabled,true);await f.submit();
    assert.equal(f.requests.filter(row=>row.path.endsWith('/collaborate')).length,0);f.w.close();
  }
});

function captureDownloads(f){
  const files=[];
  let blob;
  f.w.Blob=Blob;
  f.w.URL.createObjectURL=value=>{blob=value;return 'blob:synthetic';};
  f.w.URL.revokeObjectURL=()=>{};
  f.w.HTMLAnchorElement.prototype.click=function(){files.push({name:this.download,blob});};
  return files;
}

test('an interrupted expert record can be read and downloaded with its original deliveries and reports',async()=>{
  const inventory=structuredClone(catalog);inventory.collaboration.history=true;
  const entry={job_id:'synthetic-job',created_at:'2026-11-01T01:02:03Z',subject:'SyntheticHerb',status:'interrupted'};
  const page='/api/department/knowledge/page/synthetic-1';
  const answer={...entry,question:'Synthetic public question',role_models:{},references:[{id:'passage-1',page_url:page}],steps:{
    tcm:{delivery:'finished',receipt:{status:'completed',started_seconds:1.25,elapsed_seconds:0},
      report:{claims:[{text:'SAVED SYNTHETIC CLAIM',quote:'Synthetic passage',passage_id:'passage-1'}]}},
    evidence:{delivery:'unknown',receipt:{status:'failed',error:'transport_unavailable',provider_error:'api_timeout',
      started_seconds:0,elapsed_seconds:9}},
    pharmacy:{delivery:'finished',receipt:{status:'failed',error:'transport_unavailable',provider_error:'api_rate_limited'}},
    synthesis:{delivery:'pending'}}};
  const f=await fixture(async p=>p.endsWith('/expert-history')?{jobs:[entry]}:answer,inventory);
  const files=captureDownloads(f);
  await f.get('department_expert_history').onclick();
  const pick=[...f.box.querySelectorAll('button')].find(el=>el.textContent.includes('SyntheticHerb'));
  await pick.onclick();
  const role=label=>[...f.box.querySelectorAll('h4')].find(heading=>heading.textContent.startsWith(label)).closest('section');
  const tcm=role('中医知识'),evidence=role('文献证据').textContent;
  const pharmacy=role('药学安全').textContent,synthesis=role('汇总').textContent;
  assert.match(tcm.textContent,/SAVED SYNTHETIC CLAIM/);
  assert.equal(tcm.querySelector('blockquote').textContent,'Synthetic passage');
  assert.equal(tcm.querySelector('a').getAttribute('href'),page);
  assert.match(tcm.textContent,/已取得回执/);
  assert.match(tcm.textContent,/(?:开始|启动)[^\d]{0,12}1\.25\s*秒/);
  assert.match(tcm.textContent,/(?:耗时|用时|持续)[^\d]{0,12}0(?:\.0+)?\s*秒/);
  assert.match(evidence,/调用结果尚未确认/);
  assert.match(evidence,/API\s*超时/);
  assert.match(evidence,/(?:耗时|用时|持续)[^\d]{0,12}9(?:\.0+)?\s*秒/);
  assert.match(pharmacy,/API\s*限流/);
  assert.doesNotMatch(pharmacy,/秒|调用结果尚未确认/);
  assert.match(synthesis,/尚未发起/);
  assert.doesNotMatch(synthesis,/秒|API\s*限流|API\s*超时/);
  const download=f.get('department_expert_history_download');
  assert.ok(download,'The selected history detail must expose a download');
  download.click();
  assert.equal(files.length,1);
  assert.equal(files[0].name,'expert-history-synthetic-job.json');
  assert.deepEqual(JSON.parse(await files[0].blob.text()),answer);
  assert.deepEqual(f.requests.map(row=>row.path),['department/knowledge/catalog','department/knowledge/expert-history',
    'department/knowledge/expert-history/synthetic-job']);
  assert.ok(f.requests.every(row=>row.body===undefined));
  f.w.close();
});

test('saved synthesis and pharmacy references focus only a unique claim in the selected record',async t=>{
  const modelId='tcm:1',sourceId='evidence:1',missingId='evidence:8';
  const page='/api/department/knowledge/section/fixture';
  const modelClaim={id:modelId,text:'Synthetic model statement',basis:'model_knowledge'};
  const sourceClaim={id:sourceId,text:'Synthetic source statement',basis:'source',passage_id:'match',quote:'Original excerpt'};
  const saved={job_id:'first',subject:'First record',question:'Saved question',status:'completed',
    created_at:'2026-11-01T01:02:03Z',role_models:{},references:[
      {id:'other',page_url:'/api/department/knowledge/page/decoy'},{id:'match',page_url:page}],steps:{
      tcm:{delivery:'finished',report:{claims:[modelClaim]}},
      evidence:{delivery:'finished',report:{claims:[{...sourceClaim,quote_identity:'exact_match'}]}},
      pharmacy:{delivery:'finished',report:{concerns:[
        {text:'First concern',claim_ids:[modelId]},{text:'Second concern',claim_ids:[sourceId,modelId]}]}},
      synthesis:{delivery:'finished',report:{overview:'Saved overview',selected_claim_ids:[sourceId,modelId]}}}};
  const legacy=structuredClone(saved);
  legacy.job_id='legacy';legacy.subject='Legacy record';
  legacy.steps.tcm.report.claims[0].text='Legacy model statement';
  legacy.steps.evidence.report.claims=[sourceClaim,{...sourceClaim,text:'Another statement with the same ID'}];
  legacy.steps.synthesis.report.selected_claim_ids=[sourceId,missingId,modelId];
  legacy.steps.pharmacy.report.concerns=[{text:'Older concern',claim_ids:[missingId,sourceId]}];
  const history='department/knowledge/expert-history';
  const records={[history]:{jobs:[saved,legacy]},[history+'/first']:saved,[history+'/legacy']:legacy};
  const f=await fixture(async path=>{assert.ok(Object.hasOwn(records,path));return records[path];},
    {...catalog,collaboration:{...catalog.collaboration,history:true}});
  t.after(()=>f.w.close());
  const files=captureDownloads(f);
  await f.get('department_expert_history').onclick();
  const pick=subject=>[...f.box.querySelectorAll('button')].find(button=>button.textContent.includes(subject));
  await pick(saved.subject).onclick();
  const role=label=>[...f.box.querySelectorAll('h4')].find(node=>node.textContent.startsWith(label)).closest('section');
  const controls=label=>[...role(label).querySelectorAll('button')];
  const visibleId=button=>button.textContent.match(/\b(?:tcm|evidence):\d+\b/)?.[0];
  const synthesis=controls('汇总'),pharmacy=controls('药学安全');
  assert.deepEqual(synthesis.map(visibleId),[sourceId,modelId]);
  assert.deepEqual(pharmacy.map(visibleId),[modelId,sourceId,modelId]);
  assert.match(role('药学安全').textContent,/First concern[\s\S]*tcm:1[\s\S]*Second concern[\s\S]*evidence:1[\s\S]*tcm:1/);
  const doc=f.w.document,location=f.w.location.href;
  for(const button of [...synthesis,...pharmacy]){
    button.click();
    const claim=doc.activeElement;
    assert.equal(claim.dataset.historyClaimId,visibleId(button));
    if(visibleId(button)===sourceId){
      assert.ok(claim.textContent.includes(sourceClaim.text));
      assert.match(claim.textContent,/来源引文|原文引文|原文片段/);
      assert.match(claim.textContent,/逐字匹配/);
      assert.equal(claim.querySelector('blockquote').textContent,sourceClaim.quote);
      assert.equal(claim.querySelector('a').getAttribute('href'),page);
    }else{
      assert.ok(claim.textContent.includes(modelClaim.text));assert.match(claim.textContent,/模型知识/);
      assert.equal(claim.querySelector('a,blockquote'),null);
    }
  }
  f.get('department_expert_history_download').click();
  assert.deepEqual(JSON.parse(await files[0].blob.text()),saved);
  const change=pick(legacy.subject);
  await change.onclick();change.focus();synthesis[1].click();
  assert.equal(doc.activeElement,change);
  const legacyLinks=controls('汇总');
  assert.deepEqual(legacyLinks.map(visibleId),[modelId]);
  assert.deepEqual(controls('药学安全'),[]);
  for(const label of ['药学安全','汇总']){
    const group=role(label);
    assert.ok(group.textContent.includes(missingId)&&group.textContent.includes(sourceId));
    assert.equal(group.querySelector('a'),null);
  }
  assert.equal(f.box.querySelector('[data-history-claim-id="'+missingId+'"]'),null);
  const oldEvidence=role('文献证据');
  assert.match(oldEvidence.textContent,/Another statement with the same ID/);
  assert.match(oldEvidence.textContent,/来源引文|原文引文|原文片段/);
  assert.equal(oldEvidence.querySelector('blockquote').textContent,sourceClaim.quote);
  assert.doesNotMatch(oldEvidence.textContent,/逐字匹配/);
  legacyLinks[0].click();assert.match(doc.activeElement.textContent,/Legacy model statement/);
  assert.equal(f.w.location.href,location);
  assert.deepEqual(f.requests.map(row=>row.path),['department/knowledge/catalog',history,history+'/first',history+'/legacy']);
  assert.ok(f.requests.every(row=>row.body===undefined));
});

async function openRunningHistory(t){
  const history='department/knowledge/expert-history';
  const record=(id,status)=>({job_id:id,subject:'Same synthetic subject',created_at:'2026-11-19T01:00:00Z',
    status,question:'Question '+id,references:[],steps:{tcm:{delivery:'dispatching'},synthesis:{delivery:'pending'}}});
  const first=record('first','running'),other=record('other','interrupted');
  const summary=({job_id,subject,created_at,status})=>({job_id,subject,created_at,status});
  let response=()=>first;
  const f=await fixture(async path=>{
    if(path===history)return {jobs:[summary(first),{...summary(other),status:'running'}]};
    if(path===history+'/first')return response();
    if(path===history+'/other')return other;
    assert.fail('Unexpected request '+path);
  },{...catalog,collaboration:{...catalog.collaboration,history:true}});
  t.after(()=>f.w.close());
  const rows=()=>[...f.box.querySelectorAll('button')].filter(button=>button.textContent.includes(first.subject));
  const refresh=()=>[...f.box.querySelectorAll('button')].find(button=>button.textContent==='刷新本条进度');
  const download=()=>f.get('department_expert_history_download');
  const files=captureDownloads(f);
  const exported=async()=>{
    const before=f.requests.length,length=files.length;download().click();
    assert.equal(f.requests.length,before);assert.equal(files.length,length+1);
    return JSON.parse(await files.at(-1).blob.text());
  };
  await f.get('department_expert_history').onclick();assert.equal(refresh(),undefined);
  await rows()[0].onclick();assert.ok(refresh(),'An open running history record must offer a progress refresh');
  return {f,first,other,rows,refresh,download,exported,history,respond:fn=>{response=fn;}};
}

test('a running history checkpoint refresh updates the matching row, role receipts and exported snapshot',async t=>{
  const {f,first,rows,refresh,download,exported,history,respond}=await openRunningHistory(t);
  const otherLabel=rows()[1].textContent;
  const started={...first,steps:{...first.steps,tcm:{delivery:'finished',
    receipt:{status:'completed',started_seconds:0,elapsed_seconds:2},report:{overview:'Synthetic first role result'}}}};
  const completed={...started,status:'completed',steps:{...started.steps,
    synthesis:{delivery:'finished',receipt:{status:'completed'},report:{overview:'Synthetic final synthesis'}}}};
  assert.deepEqual(await exported(),first);
  for(const record of [started,completed]){
    const old=refresh(),detailBefore=download().parentElement,gate=deferred();
    respond(()=>gate.promise);old.focus();
    const pending=old.onclick();assert.equal(f.w.document.activeElement,detailBefore);
    gate.resolve(record);await pending;
    const detail=download().parentElement;
    assert.match(detail.textContent,/Synthetic first role result/);assert.match(detail.textContent,/耗时 2 秒/);
    assert.equal(detail.textContent.includes('Synthetic final synthesis'),record===completed);
    const status=record===completed?'已完成':'处理中';
    assert.ok(detail.textContent.includes(status));assert.ok(rows()[0].textContent.includes(status));
    assert.equal(rows()[1].textContent,otherLabel);
    assert.equal(Boolean(refresh()),record!==completed);
    assert.equal(f.w.document.activeElement,refresh()||detail.querySelector('h3'));
    assert.deepEqual(await exported(),record);
    const before=f.requests.length;old.click();assert.equal(f.requests.length,before,'A replaced refresh control must be inert');
  }
  assert.deepEqual(f.requests.map(r=>r.path),['department/knowledge/catalog',history,...Array(3).fill(history+'/first')]);
  await rows()[1].onclick();
  assert.match(rows()[1].textContent,/服务中断/,'Opening a list row also synchronizes its returned status');
  assert.match(rows()[0].textContent,/已完成/);assert.equal(refresh(),undefined);
  assert.ok(f.requests.every(r=>r.body===undefined));
});

test('failed and superseded checkpoint reads do not change another history record or its list status',async t=>{
  const {f,first,other,rows,refresh,exported,history,respond}=await openRunningHistory(t);
  const labels=()=>rows().map(button=>button.textContent),initial=labels();
  const update=deferred();respond(()=>update.promise);
  const rereading=refresh().onclick(),elsewhere=rows()[1];elsewhere.focus();
  update.resolve(first);await rereading;assert.equal(f.w.document.activeElement,elsewhere);
  const failure=Object.assign(new Error('Synthetic history read failed'),{status:503});
  respond(()=>{throw failure;});await refresh().onclick();
  assert.deepEqual(labels(),initial,'A failed read cannot imply a terminal history status');
  for(const fail of [false,true]){
    respond(()=>first);await rows()[0].onclick();
    const old=refresh(),late=deferred();
    respond(async()=>{await late.promise;if(fail)throw failure;return {...first,status:'completed'};});
    const pending=old.onclick();
    await rows()[1].onclick();assert.equal(refresh(),undefined);
    const before=f.requests.length,visible=f.box.textContent,stable=labels();
    assert.equal(stable[0],initial[0]);assert.match(stable[1],/服务中断/);
    late.resolve();await pending;old.click();
    assert.equal(f.box.textContent,visible);assert.deepEqual(labels(),stable);
    assert.deepEqual(await exported(),other);assert.equal(f.requests.length,before);
  }
  respond(()=>first);await rows()[0].onclick();
  const removed=refresh();removed.remove();
  const offset=f.requests.length;removed.click();assert.equal(f.requests.length,offset);
  assert.equal(f.requests.filter(r=>r.path===history).length,1);
  assert.ok(f.requests.every(r=>r.body===undefined));
});

test('a delayed history response and the current expert review cannot replace the selected download',async()=>{
  const historyPath='department/knowledge/expert-history';
  const invalidOutput={role:'evidence',status:'failed',error:'invalid_output'};
  const saved=id=>({job_id:id,created_at:'2026-11-01T01:02:03Z',subject:id,status:'partial',
    question:'Saved question '+id,role_models:{},references:[],steps:{
      tcm:{delivery:'finished',report:{claims:[{text:'Saved claim '+id}]}},
      evidence:{delivery:'finished',receipt:invalidOutput},pharmacy:{delivery:'finished',receipt:{status:'failed',
        provider_error:'RAW_SYNTHETIC_ERROR',error:'RAW_SYNTHETIC_EXCEPTION',started_seconds:-2,elapsed_seconds:'17'}}}});
  const first=saved('first-snapshot'),second=saved('second-snapshot'),late=deferred();
  const live={...expertAnswer(),model_calls:[invalidOutput]};
  const f=await fixture(async path=>{
    if(path.endsWith('/collaborate'))return live;
    if(path===historyPath)return {jobs:[first,second]};
    if(path===historyPath+'/'+first.job_id)return late.promise;
    if(path===historyPath+'/'+second.job_id)return second;
    assert.fail('Unexpected path '+path);
  },{...catalog,collaboration:{...catalog.collaboration,history:true}});
  try {
    const files=captureDownloads(f);
    f.herb();f.change('department_collaboration','experts');await f.submit();
    const liveEvidence=[...f.get('department_answer').querySelectorAll('li')].find(row=>row.textContent.startsWith('文献证据'));
    assert.match(liveEvidence.textContent,/输出检查未通过/);
    const review=f.box.querySelector('[data-review-item="tcm:1"]');
    review.value='partially_supported';review.dispatchEvent(new f.w.Event('change'));
    const open=f.get('department_expert_history');
    await open.onclick();
    const pick=id=>[...f.box.querySelectorAll('button')].find(b=>b.textContent.includes(id));
    const pending=pick(first.job_id).onclick();
    await pick(second.job_id).onclick();
    late.resolve(first);await pending;
    const download=f.get('department_expert_history_download');
    assert.ok(download,'A late response must keep the currently selected record available');
    const savedRole=label=>[...download.parentElement.querySelectorAll('h4')].find(node=>node.textContent.startsWith(label)).closest('section').textContent;
    assert.match(savedRole('文献证据'),/输出检查未通过/);
    assert.doesNotMatch(savedRole('药学安全'),/RAW_SYNTHETIC|秒/);
    assert.match(savedRole('汇总'),/未记录调用回执/);
    assert.doesNotMatch(savedRole('汇总'),/已取得回执/);
    assert.equal(f.requests.filter(row=>row.path.endsWith('/collaborate')).length,1);
    const count=f.requests.length;
    download.click();
    [...f.get('department_answer').querySelectorAll('button')].find(b=>b.textContent==='下载本次协作记录').click();
    assert.deepEqual(files.map(file=>file.name),['expert-history-second-snapshot.json','expert-review-'+live.result_sha256.slice(0,12)+'.json']);
    assert.deepEqual(JSON.parse(await files[0].blob.text()),second);
    const current=JSON.parse(await files[1].blob.text());
    assert.deepEqual(current.result,live);
    assert.equal(current.user_review.items[0].verdict,'partially_supported');
    assert.equal(f.requests.length,count);
    f.setCurrent(false);
    download.click();
    assert.equal(files.length,2,'Leaving the knowledge view must disable its history download');
    f.setCurrent(true);
    await open.onclick();
    download.click();
    assert.equal(files.length,2,'Returning to the list must invalidate the previous download control');
  } finally {f.w.close();}
});

test('a history source failure clears loading and permits selecting a valid record again',async()=>{
  const record={job_id:'valid',subject:'Valid record',status:'interrupted',question:'Saved synthetic question',
    created_at:'2026-11-01T01:02:03Z',role_models:{},references:[],steps:{
      tcm:{delivery:'finished',report:{claims:[{text:'Retained synthetic claim'}]}},
      evidence:{delivery:'unknown'},pharmacy:{delivery:'pending'},synthesis:{delivery:'pending'}}};
  const changed={...record,job_id:'changed',subject:'Changed record'};
  const conflict=Object.assign(new Error('Synthetic source check failed'),{status:409,technical:'historical_source_changed'});
  let gate=deferred();
  const f=await fixture(async path=>{
    if(path.endsWith('/expert-history'))return {jobs:[record,changed]};
    if(path.endsWith('/valid'))return record;
    if(path.endsWith('/changed')){await gate.promise;throw conflict;}
    assert.fail('Unexpected path '+path);
  },{...catalog,collaboration:{...catalog.collaboration,history:true}});
  try {
    const errors=[];
    // The host app appends an alert to the target; callers own the loading indicator.
    f.ctx.error=(target,error)=>{
      errors.push(error);
      const alert=f.ctx.el('div',error.message);
      alert.setAttribute('role','alert');
      target.append(alert);
    };
    await f.get('department_expert_history').onclick();
    const pick=subject=>[...f.box.querySelectorAll('button')].find(b=>b.textContent.includes(subject)).onclick();
    await pick(record.subject);
    const detail=f.get('department_expert_history_download').parentElement;
    assert.match(detail.textContent,/Retained synthetic claim/);
    const failure=pick(changed.subject);
    const loading=detail.querySelector('p');
    assert.ok(loading);
    assert.doesNotMatch(detail.textContent,/Retained synthetic claim/);
    assert.equal(f.get('department_expert_history_download'),null);
    gate.resolve();await failure;
    assert.equal(errors.length,1);
    assert.equal(errors[0],conflict);
    assert.equal(detail.querySelector('[role=alert]').textContent,conflict.message);
    assert.equal(loading.isConnected,false,'A failed request must clear its loading indicator');
    assert.equal(f.get('department_expert_history_download'),null);
    await pick(record.subject);
    assert.match(detail.textContent,/Retained synthetic claim/);
    assert.equal(detail.querySelector('[role=alert]'),null);
    gate=deferred();
    const staleFailure=pick(changed.subject);
    await pick(record.subject);
    const control=f.get('department_expert_history_download');
    assert.ok(control);
    gate.resolve();await staleFailure;
    assert.equal(errors.length,1);
    assert.equal(f.get('department_expert_history_download'),control);
    assert.match(detail.textContent,/Retained synthetic claim/);
    assert.ok(f.requests.every(row=>row.body===undefined));
  } finally {f.w.close();}
});

test('a saved source conflict can recheck only the current detail and recover its snapshot',async t=>{
  const history='department/knowledge/expert-history';
  const record=id=>({job_id:id,subject:'Record '+id,created_at:'2026-11-01T01:02:03Z',status:'completed',
    question:'Question '+id,references:[],role_models:{},steps:{
      evidence:{delivery:'finished',report:{claims:[{text:'Saved claim '+id}]}}}});
  const first=record('one'),other=record('two'),detailPath=history+'/one';
  const error=(status,technical)=>Object.assign(new Error('Synthetic read failure'),{status,technical});
  const conflict=error(409,'historical_source_changed');
  let listError=conflict,read=()=>{throw conflict;};
  const f=await fixture(async path=>{
    if(path===history){if(listError)throw listError;return {jobs:[first,other]};}
    if(path===detailPath)return read();
    if(path===history+'/two')return other;
    assert.fail('Unexpected request '+path);
  },{...catalog,collaboration:{...catalog.collaboration,history:true}});
  t.after(()=>f.w.close());
  const files=captureDownloads(f),open=f.get('department_expert_history');
  const button=text=>[...f.box.querySelectorAll('button')].find(node=>node.textContent.includes(text));
  const retry=()=>[...f.box.querySelectorAll('button')].find(node=>node.textContent==='重新核验此记录');
  const download=()=>f.get('department_expert_history_download');
  const settle=()=>new Promise(resolve=>setImmediate(resolve));
  const pathsSince=offset=>f.requests.slice(offset).map(row=>row.path);
  await open.onclick();assert.equal(retry(),undefined,'The list cannot recheck an individual source');
  listError=null;await open.onclick();
  for(const unrelated of [error(409,'other_conflict'),error(404,'historical_source_changed')]){
    read=()=>{throw unrelated;};await button(first.subject).onclick();assert.equal(retry(),undefined);
  }
  read=()=>{throw conflict;};await button(first.subject).onclick();
  const firstRetry=retry();
  assert.ok(firstRetry,'Only a selected detail with a historical source conflict can be rechecked');
  const doc=f.w.document,detail=firstRetry.parentElement;
  assert.equal(download(),null);
  let offset=f.requests.length;
  f.setCurrent(false);firstRetry.click();await settle();
  assert.deepEqual(pathsSince(offset),[]);
  f.setCurrent(true);
  firstRetry.click();assert.equal(doc.activeElement,detail);
  firstRetry.click();await settle();
  assert.deepEqual(pathsSince(offset),[detailPath]);
  assert.equal(download(),null);assert.doesNotMatch(f.box.textContent,/Saved claim one/);
  assert.ok(retry(),'Another conflict must allow another explicit recheck');
  assert.equal(doc.activeElement,retry());
  read=()=>first;offset=f.requests.length;
  retry().click();await settle();
  assert.deepEqual(pathsSince(offset),[detailPath]);assert.equal(retry(),undefined);
  assert.match(f.box.textContent,/Saved claim one/);
  assert.equal(doc.activeElement,detail.querySelector('h3'));
  download().click();assert.deepEqual(JSON.parse(await files[0].blob.text()),first);
  assert.deepEqual(pathsSince(offset),[detailPath]);

  for(const destination of ['same','other','leave']){
    for(const fail of [false,true]){
      read=()=>{throw conflict;};await button(first.subject).onclick();
      const trigger=retry(),gate=deferred();
      read=async()=>{await gate.promise;if(fail)throw conflict;return first;};
      trigger.click();
      if(destination==='leave')f.setCurrent(false);
      if(destination==='other')await button(other.subject).onclick();
      const elsewhere=button(other.subject);elsewhere.focus();
      const stable=f.box.textContent,control=download();
      offset=f.requests.length;
      gate.resolve();await settle();trigger.click();await settle();
      assert.deepEqual(pathsSince(offset),[]);
      assert.equal(doc.activeElement,elsewhere,'A late response must preserve focus moved by the operator');
      if(destination==='same'){
        assert.equal(Boolean(retry()),fail);assert.equal(Boolean(download()),!fail);
      }else{
        assert.equal(f.box.textContent,stable);assert.equal(download(),control);assert.equal(retry(),undefined);
      }
      f.setCurrent(true);
    }
  }
  read=()=>{throw conflict;};await button(first.subject).onclick();
  const detached=retry();detached.remove();offset=f.requests.length;
  detached.click();await settle();assert.deepEqual(pathsSince(offset),[]);
  assert.ok(f.requests.every(row=>row.body===undefined));
});
