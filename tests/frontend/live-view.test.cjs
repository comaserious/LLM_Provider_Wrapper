const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const protocol=require('../../examples/playground/static/live-stream.js');

function harness(){
  const nodes=new Map();
  function element(){return {textContent:'',hidden:true,value:'',checked:false,disabled:false,options:[],children:[],dataset:{},scrollTop:0,scrollHeight:0,clientHeight:0,
    classList:{toggle(){},add(){},remove(){}},handlers:{},attrs:{},addEventListener(name,callback){this.handlers[name]=callback;},setAttribute(name,value){this.attrs[name]=value;},getAttribute(name){return this.attrs[name]??null},
    replaceChildren(...children){this.children=children;},append(...children){this.children.push(...children);}};}
  const document={getElementById(id){if(!nodes.has(id))nodes.set(id,element());return nodes.get(id);},querySelectorAll(){return [];},addEventListener(){},createElement:element,createDocumentFragment:element,createTextNode(text){return {textContent:text};}};
  const ctx={document,performance,console,ProviderLiveUI:class{},ProviderLiveStream:protocol};
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../../examples/playground/static/app.js'),'utf8').replace(/\ninit\(\);\s*$/,'\n'),ctx);
  return {ctx,nodes,get:id=>document.getElementById(id)};
}

test('intentional cancellation has no execution-error banner and remains exportable',()=>{
  const {ctx,get}=harness();
  ctx.render({status:'cancelled',exchanges:[],common_events:[],common_response:null,error:null,duration_ms:100});
  assert.equal(get('notice').hidden,true);
  assert.equal(get('export').disabled,false);
});

test('usage distinguishes pending, missing and reported zero',()=>{
  const {ctx,get}=harness();
  ctx.renderUsage(null,{pending:true});assert.equal(get('input-tokens').textContent,'집계 대기');
  ctx.renderUsage(null);assert.equal(get('input-tokens').textContent,'미제공');
  ctx.renderUsage({input_tokens:10,cache_read_tokens:0});
  assert.equal(get('cache-read-tokens').textContent,'0');assert.equal(get('cache-reuse').textContent,'0.0%');
});

test('token-limited empty stream does not keep showing a waiting placeholder',()=>{
  const {ctx,get}=harness();
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../../examples/playground/static/live-ui.js'),'utf8'),ctx);
  const ui=new ctx.ProviderLiveUI({usage(){},stage(){},pane(){}});
  ui.model=new protocol.StreamState();
  ui.model.apply({seq:1,elapsed_ms:0,type:'run_started',data:{common_events:[],exchanges:[]}});
  ui.model.apply({seq:2,elapsed_ms:100,type:'run_finished',data:{status:'completed',common_events:[],exchanges:[],common_response:{text:'',finish_reason:'length',usage:{}}}});
  ui.started=performance.now();ui.timelineIndex=0;ui.active=false;
  ui.paint();
  assert.match(get('live-state').textContent,/출력 한도/);
  assert.doesNotMatch(get('live-placeholder').textContent,/기다리고/);
  assert.match(get('live-placeholder').textContent,/종료/);
});

test('switching common events back restores cancelled partial response',()=>{
  const {ctx,get}=harness();
  const data={status:'cancelled',exchanges:[],common_events:[{type:'text_delta',text:'kept'}],common_response:null,error:null,partial_text:'kept',partial_tools:[],partial_usage:{input_tokens:5},usage_final:false};
  ctx.render(data);ctx.pane('common-response',{status:'cancelled',partial_text:'kept'});
  get('common-events-toggle').handlers.click();get('common-events-toggle').handlers.click();
  assert.equal(get('common-response').hidden,false);
  assert.match(get('common-kind').textContent,/부분 결과/);
});

test('tool cards leave receiving status on cancel without another argument delta',()=>{
  const {ctx,get}=harness();
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../../examples/playground/static/live-ui.js'),'utf8'),ctx);
  const ui=new ctx.ProviderLiveUI({usage(){},stage(){},pane(){}});
  ui.model=new protocol.StreamState();ui.started=performance.now();ui.timelineIndex=0;ui.active=false;
  ui.model.apply({seq:1,elapsed_ms:0,type:'run_started',data:{common_events:[],exchanges:[]}});
  ui.model.apply({seq:2,elapsed_ms:10,type:'common_event',data:{type:'tool_call_delta',block_index:0,name:'lookup',arguments_delta:'{}'}});
  ui.paint();assert.match(get('live-tools').children[0].children[1].textContent,/수신 중/);
  ui.model.cancel();ui.paint();assert.match(get('live-tools').children[0].children[1].textContent,/수신 종료/);
});

test('final GenerateResponse resets the progress label',()=>{
  const {ctx,get}=harness();get('common-kind').textContent='스트림 진행 · 최종 응답 미확정';
  ctx.render({status:'completed',exchanges:[],common_events:[],common_response:{model:'m',text:'done',tool_calls:[],usage:{completeness:'complete'}}});
  assert.equal(get('common-kind').textContent,'GenerateResponse');
});
