const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.join(__dirname, '..');
const payload = {code:'BadRequest',type:'tag:oracle.com,2020:error/BadRequest',message:'File Infected.'};
function fixture(file, settings, selection = []) {
  function node(id, host = false, parent = null) {
    return {
      id, isConnected: true, host, parent,
      closest(selector) {
        assert.equal(selector, 'a-file-upload');
        for (let n = this; n; n = n.parent) {
          if (n.host) return n;
        }
        return null;
      },
      contains(other) {
        for (let n = other; n; n = n.parent) {
          if (n === this) return true;
        }
        return false;
      }
    };
  }
  const nodes = {
    P10_FILE: node('P10_FILE', true),
    P10_OTHER_FILE: node('P10_OTHER_FILE', true)
  };
  nodes.P10_FILE_input = node('P10_FILE_input', false, nodes.P10_FILE);
  nodes.P10_OTHER_FILE_input = node('P10_OTHER_FILE_input', false, nodes.P10_OTHER_FILE);
  const registered = new Map([
    ['P10_FILE', nodes.P10_FILE], ['P10_OTHER_FILE', nodes.P10_OTHER_FILE]
  ]);
  // Model the array-like jQuery collection passed in the procedure API's
  // second argument. The function's `this` is deliberately not the DA context.
  const elements = selection === null ? undefined : Object.assign({length:selection.length},
    selection.map(name => nodes[name] || node(name)));
  const handlers = {}, errors = [], timers = [];
  let cleared = 0;
  const on = (name, fn) => {const key=name.split('.')[0]; (handlers[key] ||= []).push(fn);};
  const fire = (name, ...args) => (handlers[name] || []).forEach(fn=>fn({}, ...args));
  const apex = {jQuery:()=>({on}),gPageContext$:{on},item:Object.assign(n=>({node:registered.get(n) || nodes[n] || false}), {isItem:n=>registered.has(n)}),
    message:{clearErrors(){cleared++;},showErrors(e){errors.push(...e);}},
    get lang(){throw Error('Translation must happen on the server');}};
  const window={apex,location:{origin:'https://example.test'}};
  vm.runInNewContext(fs.readFileSync(path.join(root,'src/js',file),'utf8'),{window,document:{baseURI:'https://example.test/ords/r/app/home'},URL,Date,setTimeout:fn=>timers.push(fn)});
  const api=window.ICAP_UPLOAD_ERRORS;
  api.init(settings, {affectedElements:elements});
  const xhr=(body=payload,status=400)=>({status,responseJSON:body,getResponseHeader:()=> 'application/problem+json; charset=UTF-8'});
  const send=(x,url='/ords/wwv_flow.accept')=>fire('ajaxSend',x,{url,type:'POST'});
  const complete=x=>{fire('ajaxError',x);fire('ajaxComplete',x);};
  const flush=()=>{while(timers.length)timers.shift()();};
  const reject=(x=xhr(),url)=>{fire('apexpagesubmit');send(x,url);complete(x);flush();};
  return {api,nodes,registered,fire,send,complete,flush,reject,xhr,errors,get cleared(){return cleared;}};
}
for(const file of ['icap-upload-errors.js','icap-upload-errors.min.js']){
  const prefix=file+': ';
  test(prefix+'uses only server message',()=>{
    const message='Virustarkistus hylkäsi tiedoston. <test>';
    const f=fixture(file,{message}); f.reject();
    assert.equal(f.errors[0].message,message);assert.equal(f.errors[0].unsafe,true);assert.equal(f.cleared,1);
  });
  test(prefix+'no fallback for missing or blank message',()=>{
    for(const settings of [undefined,{}, {message:''},{message:'   '},{messageKey:'ICAP_UPLOAD_REJECTED'}]){
      const f=fixture(file,settings);f.reject();assert.equal(f.cleared,0);assert.equal(f.errors.length,0);
    }
  });
  test(prefix+'unrelated or untracked failure remains unchanged',()=>{
    const f=fixture(file,{message:'Rejected'});
    f.reject(f.xhr({...payload,message:'Other error'}));f.reject(f.xhr(payload,500));f.reject(f.xhr(),'https://other.test/ords/wwv_flow.accept');
    assert.equal(f.cleared,0);
    // Use a fresh page for a request without a preceding page-submit event.
    const untracked=fixture(file,{message:'Rejected'});
    const x=untracked.xhr();untracked.send(x);untracked.complete(x);untracked.flush();assert.equal(untracked.cleared,0);
  });
  test(prefix+'one affected item and duplicate init',()=>{
    const f=fixture(file,{message:'Rejected'},['P10_FILE']);
    f.api.init({message:'Not used'},{affectedElements:[f.nodes.P10_OTHER_FILE]});f.reject();
    assert.equal(f.cleared,1);assert.equal(f.errors[0].message,'Rejected');assert.equal(f.errors[0].pageItem,'P10_FILE');
    assert.deepEqual(Array.from(f.errors[0].location),['page','inline']);
    assert.equal(f.api.setItem,undefined);
  });
  test(prefix+'inner file input resolves to its registered upload host',()=>{
    const f=fixture(file,{message:'Rejected'},['P10_FILE_input']);
    f.reject();assert.equal(f.errors[0].pageItem,'P10_FILE');
    assert.deepEqual(Array.from(f.errors[0].location),['page','inline']);
  });
  test(prefix+'registered item node may be an inner input',()=>{
    const f=fixture(file,{message:'Rejected'},['P10_FILE_input']);
    f.registered.set('P10_FILE',f.nodes.P10_FILE_input);
    f.reject();assert.equal(f.errors[0].pageItem,'P10_FILE');
  });
  test(prefix+'unregistered or unrelated host is not used',()=>{
    const unregistered=fixture(file,{message:'Rejected'},['P10_FILE_input']);
    unregistered.registered.delete('P10_FILE');unregistered.reject();
    assert.equal(unregistered.errors[0].location,'page');
    const unrelated=fixture(file,{message:'Rejected'},['P10_FILE_input']);
    unrelated.registered.set('P10_FILE',unrelated.nodes.P10_OTHER_FILE);unrelated.reject();
    assert.equal(unrelated.errors[0].location,'page');
  });
  test(prefix+'no, multiple or invalid affected elements use page only',()=>{
    for(const selection of [null,[],['P10_FILE','P10_OTHER_FILE'],['P10_FILE_input','P10_OTHER_FILE_input'],['P10_FILE','NOT_ITEM'],['NOT_ITEM'],['']]){
      const f=fixture(file,{message:'Rejected'},selection);f.reject();
      assert.equal(f.cleared,1);assert.equal(f.errors[0].location,'page');assert.equal(f.errors[0].pageItem,undefined);
    }
  });
  test(prefix+'detached or replaced affected item uses page only',()=>{
    for(const mode of ['detached','replaced']){
      const f=fixture(file,{message:'Rejected'},['P10_FILE']);
      if(mode==='detached') f.nodes.P10_FILE.isConnected=false;
      else f.registered.set('P10_FILE', {id:'P10_FILE',isConnected:true});
      f.reject();assert.equal(f.cleared,1);assert.equal(f.errors[0].location,'page');assert.equal(f.errors[0].pageItem,undefined);
    }
  });
  test(prefix+'overlap and deferred cancellation',()=>{
    const f=fixture(file,{message:'Rejected'});const x=f.xhr();const other=f.xhr();
    f.fire('apexpagesubmit');f.send(x);f.send(other,'/ords/wwv_flow.ajax');f.complete(x);f.complete(other);f.flush();assert.equal(f.cleared,0);
    f.fire('apexpagesubmit');f.send(x);f.complete(x);f.fire('apexpagesubmit');f.flush();assert.equal(f.cleared,0);
  });
  test(prefix+'different ORDS context',()=>{const f=fixture(file,{message:'Rejected'});f.reject(f.xhr(),'/other/wwv_flow.accept');assert.equal(f.cleared,1);});
}
