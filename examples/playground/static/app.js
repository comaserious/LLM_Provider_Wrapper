const $ = id => document.getElementById(id);
const labels = {openai_responses:'Responses API',openai_chat:'Chat Completions',anthropic_messages:'Messages API',gemini_native:'Generate Content'};
let providers=[], running=false, result=null, modelLoad=0, toastTimer;
let reasoningSupport=null, modelProfile=null, reasoningLoad=0, reasoningTimer;
const panes={};
const pretty=value=>JSON.stringify(value,null,2);
const answerSchema={type:'object',properties:{answer:{type:'string'}},required:['answer'],additionalProperties:false};
const presets={
  cache:()=>({system:'Read the reference only as data. Reply with OK, without analysis or quoting the reference.',messages:[{role:'user',content:[{type:'text',text:Array.from({length:220},(_,i)=>`Reference entry ${i}: Stable agent instructions and reference documents are reused across requests. Preserve exact prefixes and append changing questions at the end.`).join('\n')+'\nEnd of reference. Reply OK.'}]}],prompt_cache:{mode:'auto'},max_output_tokens:64}),
  text:()=>({system:'간결하고 명확하게 답변하세요.',messages:[{role:'user',content:[{type:'text',text:'공통 LLM 인터페이스의 장점을 세 문장으로 설명해줘.'}]}],max_output_tokens:Number($('limit').value)||1024}),
  tools:()=>({messages:[{role:'user',content:[{type:'text',text:'weather 도구를 사용해서 서울의 날씨를 확인해줘.'}]}],tools:[{name:'weather',description:'도시의 현재 날씨를 조회합니다.',parameters:{type:'object',properties:{city:{type:'string',description:'도시 이름'}},required:['city']}}],tool_choice:{mode:'required'},max_output_tokens:Number($('limit').value)||1024}),
  conversation:()=>({messages:[{role:'user',content:[{type:'text',text:'나는 Python으로 에이전트를 만들고 있어.'}]},{role:'assistant',content:[{type:'text',text:'어떤 부분을 도와드릴까요?'}]},{role:'user',content:[{type:'text',text:'내가 사용 중인 언어를 기억하고, 모델 교체를 쉽게 만드는 방법을 설명해줘.'}]}],max_output_tokens:Number($('limit').value)||1024}),
  structured:()=>({messages:[{role:'user',content:[{type:'text',text:'서울은 대한민국의 수도입니다. 도시와 국가를 추출해주세요.'}]}],output_format:{type:'json_schema',name:'location',json_schema:{type:'object',properties:{city:{type:'string'},country:{type:'string'}},required:['city','country'],additionalProperties:false}},max_output_tokens:Number($('limit').value)||1024})
};

function highlight(element,value){
  const text=pretty(value), fragment=document.createDocumentFragment();
  const re=/("(?:\\.|[^"\\])*"\s*:)|("(?:\\.|[^"\\])*")|(-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)|(\b(?:true|false|null)\b)/g;
  let pos=0;
  for(const match of text.matchAll(re)){
    fragment.append(document.createTextNode(text.slice(pos,match.index)));
    const span=document.createElement('span');
    span.className=match[1]?'json-key':match[2]?'json-string':match[3]?'json-number':'json-literal';
    span.textContent=match[0];fragment.append(span);pos=match.index+match[0].length;
  }
  fragment.append(document.createTextNode(text.slice(pos)));element.replaceChildren(fragment);
}

function pane(id,value){
  panes[id]=value;
  $(id).hidden=value==null;
  $(id+'-empty').hidden=value!=null;
  if(value!=null)highlight($(id),value);
}

function jsonState(){
  let valid=true;
  try{const value=JSON.parse($('request-editor').value);if(!value||Array.isArray(value)||typeof value!=='object')valid=false;else {$('limit').value=value.max_output_tokens??1024;syncReasoning(value);syncOutput(value);syncCache(value);}}catch{valid=false;}
  $('json-state').classList.toggle('invalid',!valid);
  $('json-state').replaceChildren();
  const dot=document.createElement('i');dot.className='dot '+(valid?'good':'bad');
  $('json-state').append(dot,document.createTextNode(valid?'유효한 JSON':'JSON을 확인하세요'));
  $('request-lines').textContent=$('request-editor').value.split('\n').length+' lines';
  $('run').disabled=running||!valid||!$('model').value.trim()||!providers.find(p=>p.id===$('provider').value)?.configured;
  return valid;
}

function preset(name){
  $('request-editor').value=pretty(presets[name]());
  document.querySelectorAll('[data-preset]').forEach(b=>b.classList.toggle('active',b.dataset.preset===name));
  jsonState();
}

function state(id,text,kind=''){$(id).textContent=text;$(id).className='stage-state '+kind;}
function notify(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,1800);}
function error(message){$('notice').textContent=message;$('notice').hidden=!message;}

function syncReasoning(value){
  const control=value.reasoning, mode=control==null?'auto':control.enabled===false?'off':'on';
  const support=reasoningSupport, known=support?.status==='supported';
  $('reasoning-mode').value=mode;
  for(const option of $('reasoning-mode').options)option.disabled=option.value==='on'?!known:option.value==='off'?!known||!support.can_disable:false;
  $('reasoning-mode').disabled=running;
  const effort=control?.effort??'', budget=control?.budget_tokens??'';
  $('reasoning-effort').replaceChildren();
  for(const [val,label] of [['',support?.on_effort?`On 기본 (${support.on_effort})`:'강도 선택 안 함'],...(support?.efforts||[]).map(e=>[e,e])]){
    const option=document.createElement('option');option.value=val;option.textContent=label;$('reasoning-effort').append(option);
  }
  if(effort&&!(support?.efforts||[]).includes(effort)){
    const option=document.createElement('option');option.value=effort;option.textContent=effort+' (지원 미확인)';option.disabled=true;$('reasoning-effort').append(option);
  }
  $('reasoning-effort').value=effort;
  $('reasoning-effort').disabled=running||mode!=='on'||!known||!support.efforts.length||budget!=='';
  const hasBudget=support?.budget_min!=null;
  $('reasoning-budget-field').hidden=!hasBudget&&budget==='';
  $('reasoning-budget').value=budget;
  $('reasoning-budget').min=support?.budget_min??1;
  if(support?.budget_max!=null)$('reasoning-budget').max=support.budget_max;else $('reasoning-budget').removeAttribute('max');
  $('reasoning-budget').placeholder=support?.default_budget?`기본 ${support.default_budget}`:'자동 예산';
  $('reasoning-budget').disabled=running||mode!=='on'||!hasBudget||effort!=='';
  $('reasoning-hint').textContent=!support?'모델별 추론 지원 정보를 확인하는 중입니다.':!known?'이 모델의 공통 추론 제어는 미확인입니다. 기본값으로 사용하거나 모델 분석 후 추가하세요.':hasBudget?`추론 예산: ${support.budget_min} 이상${support.budget_max?' · 최대 '+support.budget_max:''}. 출력 한도에도 추론 토큰이 포함됩니다.`:(support.can_disable?'On/Off 지원. ':'이 모델은 추론을 끌 수 없습니다. ')+(support.efforts.length?'지원 강도: '+support.efforts.join(', ')+'. 강도는 토큰 상한이 아닙니다.'+(modelProfile?.output_limit_scope==='visible_output'?' 이 모델의 출력 한도는 표시 답변에만 적용되며 추론 토큰은 별도입니다.':''):'On/Off만 지원합니다.');
}

function editReasoning(){
  if(running)return;
  try{
    const value=JSON.parse($('request-editor').value), mode=$('reasoning-mode').value;
    if(mode==='auto')delete value.reasoning;
    else if(mode==='off')value.reasoning={enabled:false};
    else{
      value.reasoning={enabled:true};
      if($('reasoning-effort').value)value.reasoning.effort=$('reasoning-effort').value;
      if($('reasoning-budget').value)value.reasoning.budget_tokens=Number($('reasoning-budget').value);
    }
    $('request-editor').value=pretty(value);jsonState();
  }catch{error('공통 요청 JSON 문법을 먼저 확인하세요.');}
}

async function loadReasoning(){
  const version=++reasoningLoad, model=$('model').value.trim();
  reasoningSupport=null;modelProfile=null;jsonState();if(!model)return;
  const params=new URLSearchParams({model,transport:$('transport').value});
  try{
    const response=await fetch('/api/profile/'+encodeURIComponent($('provider').value)+'?'+params);
    const data=await response.json();if(version!==reasoningLoad)return;
    modelProfile=response.ok?data:{validation:'unknown',id:'unknown',output_modes:[]};
    reasoningSupport=response.ok?data.reasoning:{status:'unknown'};
  }catch{if(version!==reasoningLoad)return;reasoningSupport={status:'unknown'};modelProfile={validation:'unknown',id:'unknown',output_modes:[]};}
  jsonState();
}

function queueReasoning(){
  clearTimeout(reasoningTimer);++reasoningLoad;reasoningSupport=null;modelProfile=null;jsonState();
  reasoningTimer=setTimeout(loadReasoning,250);
}

function syncOutput(value){
  const mode=value.output_format?.type||'text', modes=modelProfile?.output_modes||[];
  $('output-mode').value=mode;$('output-mode').disabled=running;
  for(const option of $('output-mode').options)option.disabled=option.value!=='text'&&!modes.includes(option.value);
  $('output-hint').textContent=!modelProfile?'모델 프로필을 확인하는 중입니다.':mode!=='text'&&!modes.includes(mode)?'현재 모델은 이 출력 형식의 지원이 미확인입니다. 형식을 바꾸거나 모델 프로필을 등록하세요.':mode==='json_object'?'JSON 모드: 스키마와 JSON 지시가 실제 요청에 추가되고 결과를 로컬에서 검증합니다.':mode==='json_schema'?'JSON Schema: 서버 출력 제약과 로컬 검증을 함께 적용합니다. 스키마는 공통 요청에서 편집하세요.':modes.length?'이 모델은 '+modes.join(', ')+' 출력을 지원합니다.':'이 모델의 구조화된 출력은 아직 확인되지 않았습니다.';
  const label={documented:'문서 기반',replay:'재생 검증',live:'실측 검증',custom:'사용자 등록',unknown:'미확인'};
  $('profile-badge').textContent=modelProfile?`${label[modelProfile.validation]} · ${modelProfile.id}`:'';
  $('profile-badge').title=modelProfile?.evidence?.join('\n')||'';
}

function editOutput(){
  if(running)return;
  try{
    const value=JSON.parse($('request-editor').value), mode=$('output-mode').value;
    if(mode==='text')delete value.output_format;
    else value.output_format={...(value.output_format||{name:'response',json_schema:answerSchema}),type:mode};
    $('request-editor').value=pretty(value);jsonState();
  }catch{error('공통 요청 JSON 문법을 먼저 확인하세요.');}
}

function syncCache(value){
  const control=value.prompt_cache, mode=control?.mode||'provider_default';
  const support=modelProfile?.prompt_cache, known=support?.status==='supported';
  $('cache-mode').value=mode;$('cache-mode').disabled=running;
  for(const option of $('cache-mode').options)option.disabled=option.value==='auto'&&!known;
  const ttl=control?.ttl_seconds??'', key=control?.key??'';
  $('cache-ttl').replaceChildren();
  for(const [val,label] of [['','Provider 기본 TTL'],...(support?.ttl_seconds||[]).map(t=>[String(t),t===86400?'24시간':t===3600?'1시간':t===300?'5분':`${t}초`])]){
    const option=document.createElement('option');option.value=val;option.textContent=label;$('cache-ttl').append(option);
  }
  if(ttl!==''&&!(support?.ttl_seconds||[]).includes(ttl)){
    const option=document.createElement('option');option.value=String(ttl);option.textContent=`${ttl}초 (지원 미확인)`;option.disabled=true;$('cache-ttl').append(option);
  }
  $('cache-ttl').value=String(ttl);$('cache-key').value=key;
  $('cache-ttl-field').hidden=!(support?.ttl_seconds?.length)&&ttl==='';
  $('cache-key-field').hidden=!support?.key_supported&&key==='';
  $('cache-ttl').disabled=running||mode!=='auto'||!known||!support.ttl_seconds.length;
  $('cache-key').disabled=running||mode!=='auto'||!known||!support.key_supported;
  $('cache-hint').textContent=!modelProfile?'캐시 지원 정보를 확인하는 중입니다.':!known?'이 모델의 자동 캐시는 미확인입니다. 로컬 서버는 엔진 설정과 실측 검증이 필요합니다.':
    `${support.enabled_by_default?'Provider 자동 캐시가 기본 활성화되어 있습니다.':'Auto를 선택하면 캐시 활성화를 요청합니다.'} 최소 입력: ${support.min_prefix_tokens==null?'요청에 따라 다르거나 미공개':support.min_prefix_tokens.toLocaleString()+' 토큰'}. 적중은 보장되지 않습니다. 긴 TTL은 쓰기 비용이 늘 수 있습니다.`;
}

function editCache(){
  if(running)return;
  try{
    const value=JSON.parse($('request-editor').value), mode=$('cache-mode').value;
    if(mode==='provider_default')delete value.prompt_cache;
    else{
      value.prompt_cache={mode:'auto'};
      if($('cache-ttl').value)value.prompt_cache.ttl_seconds=Number($('cache-ttl').value);
      if($('cache-key').value)value.prompt_cache.key=$('cache-key').value;
    }
    $('request-editor').value=pretty(value);jsonState();
  }catch{error('공통 요청 JSON 문법을 먼저 확인하세요.');}
}

async function loadModels(refresh=false){
  const provider=$('provider').value, version=++modelLoad;
  $('model-status').textContent='모델 목록을 조회하는 중입니다…';$('refresh-models').disabled=true;
  try{
    const response=await fetch('/api/models/'+encodeURIComponent(provider)+(refresh?'?refresh=true':''));
    const data=await response.json();
    if(version!==modelLoad)return;
    $('models').replaceChildren();
    for(const name of data.models||[]){const option=document.createElement('option');option.value=name;$('models').append(option);}
    $('model-status').textContent=data.status==='ready'?`조회된 모델 ${data.models.length}개${data.cached?' · 캐시 사용':''}${data.truncated?' · 일부 목록, ID 직접 입력 가능':''} · 모델 ID를 직접 입력할 수도 있습니다.`:data.message||'모델 ID를 직접 입력하세요.';
  }catch{if(version===modelLoad)$('model-status').textContent='목록을 조회하지 못했습니다. 모델 ID를 직접 입력하세요.';}
  finally{if(version===modelLoad)$('refresh-models').disabled=false;}
}

function selectProvider(){
  const info=providers.find(p=>p.id===$('provider').value);if(!info)return;
  $('transport').replaceChildren();
  for(const transport of info.transports){const option=document.createElement('option');option.value=transport;option.textContent=labels[transport];$('transport').append(option);}
  $('transport').disabled=info.transports.length===1;
  $('model').value=info.default_model;
  $('key-state').textContent=info.id==='local'?'로컬 서버':info.configured?'키 설정됨':'키 미설정';
  $('key-state').className='key-state '+(info.configured?'ready':'missing');
  $('limit').value=['kimi'].includes(info.id)?4096:['grok','deepseek'].includes(info.id)?2048:1024;
  updateLimit();jsonState();loadModels();clearTimeout(reasoningTimer);loadReasoning();
}

function updateLimit(){
  try{const value=JSON.parse($('request-editor').value);value.max_output_tokens=Number($('limit').value);$('request-editor').value=pretty(value);}catch{}
  jsonState();
}

function resetResult(){
  for(const id of ['native-request','native-response','common-response'])pane(id,null);
  state('request-state','대기');state('response-state','대기');state('common-state','대기');
  for(const id of ['duration','input-tokens','output-tokens','reasoning-tokens','total-tokens','cache-read-tokens','cache-write-tokens','cache-reuse'])$(id).textContent='—';
  $('cache-result-hint').textContent='캐시 요청과 실제 적중은 다릅니다. 응답의 토큰 사용량으로 확인합니다.';
  $('request-path').textContent='SDK가 전송한 HTTP 요청';$('response-kind').textContent='Provider 원본 응답';
  $('answer-box').hidden=true;$('export').disabled=true;$('finish-reason').textContent='—';
  $('structured-status').hidden=true;$('answer-box').classList.remove('structured');
  $('common-kind').textContent='GenerateResponse';$('common-events-toggle').hidden=true;
  $('common-events-toggle').setAttribute('aria-pressed','false');
  $('common-events-toggle').textContent='공통 이벤트 보기';
  $('response-footer').textContent='원본 상태 코드 · 본문';
}

function commonResult(data){
  if(data.common_response)return data.common_response;
  if(typeof data.partial_text==='string')return {status:data.status,partial_text:data.partial_text,partial_tools:data.partial_tools||[],usage:data.partial_usage??null,usage_final:false,error:data.error??null};
  return data.error||null;
}
function commonResultLabel(data){
  return data.common_response?'GenerateResponse':typeof data.partial_text==='string'?'미완료 스트림 · 부분 결과':'실행 오류';
}

function render(data){
  result=data;
  if(data.common_request){$('request-editor').value=pretty(data.common_request);jsonState();}
  const exchanges=data.exchanges||[];
  pane('native-request',exchanges.length===1?exchanges[0].request:exchanges.length?exchanges.map(x=>x.request):null);
  pane('native-response',exchanges.length===1?exchanges[0].response:exchanges.length?exchanges.map(x=>x.response):null);
  pane('common-response',commonResult(data));
  $('common-kind').textContent=commonResultLabel(data);
  $('common-events-toggle').hidden=!data.common_events?.length;
  const last=exchanges.at(-1);
  if(last){
    try{$('request-path').textContent=last.request.method+' '+new URL(last.request.url).pathname;}catch{}
    state('request-state','전송 완료','success');
    const code=last.response?.status_code;
    state('response-state',code?String(code):'응답 없음',code&&code<400?'success':'error');
    $('response-kind').textContent=last.response?.events?'원본 SSE 이벤트':'Provider 원본 JSON';
    $('response-footer').textContent=last.response?.events?last.response.events.length+'개 원본 이벤트':'원본 상태 코드 · 본문';
  }else state('request-state','전송 안 됨','error');
  const success=data.status==='completed', cancelled=data.status==='cancelled', normalized=data.common_response;
  state('common-state',success?'변환 완료':'실행 오류',success?'success':'error');
  $('execution-dot').className='dot '+(success?'good':'bad');
  $('execution-status').textContent=success?'실행 완료':'실행을 확인하세요';
  $('execution-detail').textContent=success?`${normalized.model} · ${labels[data.transport]} · ${normalized.usage.completeness}`:data.error?.message||'요청을 확인하세요.';
  $('duration').textContent=data.duration_ms==null?'—':(data.duration_ms/1000).toFixed(2)+'s';
  renderUsage(normalized?.usage);
  $('finish-reason').textContent=normalized?.finish_reason||'—';
  if(normalized){$('answer-box').hidden=false;$('answer').textContent=normalized.text||`도구 호출 ${normalized.tool_calls.length}개가 반환되었습니다. 공통 응답의 tool_calls를 확인하세요.`;}
  $('answer-label').textContent='정규화된 텍스트';
  const structured=normalized?.structured_output;
  if(structured){
    const names={valid:'스키마 검증 통과',invalid:'스키마 검증 실패',refused:'모델 응답 거절',incomplete:'출력 미완료',tool_call:'도구 호출 반환'};
    const valid=structured.status==='valid';
    $('answer-box').classList.add('structured');$('answer-label').textContent='구조화된 출력';
    $('structured-status').hidden=false;$('structured-status').textContent=names[structured.status];$('structured-status').classList.toggle('invalid',!valid&&structured.status!=='tool_call');
    $('answer').textContent=valid?pretty(structured.data):names[structured.status]+(structured.errors.length?'\n'+structured.errors.join('\n'):'');
    state('common-state',names[structured.status],valid?'success':'error');
    if(!valid&&structured.status!=='tool_call'){$('execution-dot').className='dot bad';$('execution-status').textContent=names[structured.status];}
  }
  if(!success&&!cancelled)error(data.error?.message||'실행 오류가 발생했습니다.');
  $('export').disabled=false;
}

function renderUsage(usage,{pending=false,partial=false}={}){
  const missing=pending?'집계 대기':'미제공';
  for(const [id,key] of [['input-tokens','input_tokens'],['output-tokens','output_tokens'],['reasoning-tokens','reasoning_tokens'],['total-tokens','total_tokens'],['cache-read-tokens','cache_read_tokens'],['cache-write-tokens','cache_write_tokens']])$(id).textContent=usage?.[key]==null?missing:usage[key].toLocaleString();
  const read=usage?.cache_read_tokens, input=usage?.input_tokens;
  $('cache-reuse').textContent=read!=null&&input>0?(100*read/input).toFixed(1)+'%':missing;
  $('cache-result-hint').textContent=partial?'중단·오류 시점까지 보고된 부분 사용량입니다. 최종 과금 사용량과 다를 수 있습니다.':pending?'제공자가 보고한 사용량만 갱신합니다. 이벤트·텍스트 조각 수를 토큰으로 세지 않습니다.':read>0?'캐시 읽기 적중 확인 · 재사용률은 읽기/전체 입력 토큰입니다. 요금 할인율과 다릅니다.':read===0?'이번 응답의 캐시 읽기는 0입니다. 고정 입력을 유지하고 다시 실행해 비교하세요.':'Provider가 캐시 읽기 토큰을 제공하지 않아 적중 여부를 확인할 수 없습니다.';
}
const liveUI=new ProviderLiveUI({pane,stage:state,usage:renderUsage,renderFinal:render});

async function run(){
  if(running||!jsonState())return;
  error('');resetResult();$('live-stream').hidden=!$('stream').checked;running=true;document.body.classList.add('running');
  $('run-label').textContent='응답 대기 중';$('execution-dot').className='dot active';
  $('execution-status').textContent='모델에 요청하고 있습니다';$('execution-detail').textContent='응답을 모두 받으면 4단계 결과가 표시됩니다.';
  ['provider','model','transport','limit','stream'].forEach(id=>$(id).disabled=true);$('request-editor').readOnly=true;jsonState();
  const payload={provider:$('provider').value,model:$('model').value.trim(),transport:$('transport').value,stream:$('stream').checked,request:JSON.parse($('request-editor').value)};
  try{
    if(payload.stream){await liveUI.run(payload);return;}
    const response=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const data=await response.json();
    if(!response.ok){data.status='error';data.exchanges=[];}
    render(data);
  }catch{error('서버에 연결하지 못했습니다. 서버 실행 상태를 확인하세요.');$('execution-status').textContent='연결 실패';$('execution-dot').className='dot bad';}
  finally{
    running=false;document.body.classList.remove('running');$('run-label').textContent='실행하기';
    ['provider','model','limit','stream'].forEach(id=>$(id).disabled=false);$('transport').disabled=providers.find(p=>p.id===$('provider').value).transports.length===1;$('request-editor').readOnly=false;jsonState();
  }
}

$('provider').addEventListener('change',selectProvider);
$('model').addEventListener('input',queueReasoning);$('request-editor').addEventListener('input',jsonState);
$('transport').addEventListener('change',()=>{clearTimeout(reasoningTimer);loadReasoning();});
$('output-mode').addEventListener('change',editOutput);
for(const id of ['cache-mode','cache-ttl'])$(id).addEventListener('change',editCache);
$('cache-key').addEventListener('input',editCache);
for(const id of ['reasoning-mode','reasoning-effort','reasoning-budget'])$(id).addEventListener('change',editReasoning);
$('reasoning-budget').addEventListener('input',editReasoning);
$('limit').addEventListener('change',updateLimit);$('refresh-models').addEventListener('click',()=>loadModels(true));
$('run').addEventListener('click',run);
$('common-events-toggle').addEventListener('click',()=>{
  if(!result?.common_events?.length)return;
  const show=$('common-events-toggle').getAttribute('aria-pressed')!=='true';
  pane('common-response',show?result.common_events:commonResult(result));
  $('common-kind').textContent=show?'공통 스트림 이벤트':commonResultLabel(result);
  $('common-events-toggle').textContent=show?'최종 응답 보기':'공통 이벤트 보기';
  $('common-events-toggle').setAttribute('aria-pressed',String(show));
});
document.querySelectorAll('[data-preset]').forEach(b=>b.addEventListener('click',()=>{if(!running)preset(b.dataset.preset);}));
$('format').addEventListener('click',()=>{try{$('request-editor').value=pretty(JSON.parse($('request-editor').value));jsonState();}catch{error('JSON 문법을 확인한 뒤 다시 정렬하세요.');}});
$('wrap').addEventListener('change',()=>{document.body.classList.toggle('wrap',$('wrap').checked);$('request-editor').wrap=$('wrap').checked?'soft':'off';});
document.querySelectorAll('[data-copy]').forEach(button=>button.addEventListener('click',async()=>{
  const id=button.dataset.copy,text=id==='common-request'?$('request-editor').value:panes[id]==null?'':pretty(panes[id]);
  if(!text)return notify('아직 복사할 결과가 없습니다.');
  try{await navigator.clipboard.writeText(text);notify('JSON을 복사했습니다.');}catch{notify('브라우저에서 클립보드 권한을 확인하세요.');}
}));
$('export').addEventListener('click',()=>{if(!result)return;const url=URL.createObjectURL(new Blob([pretty(result)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='provider-trace-'+(result.id||'result')+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
document.addEventListener('keydown',event=>{if((event.metaKey||event.ctrlKey)&&event.key==='Enter'){event.preventDefault();if(!$('run').disabled)run();}});

async function init(){
  preset('text');
  try{
    const response=await fetch('/api/catalog');const data=await response.json();providers=data.providers;
    for(const info of providers){const option=document.createElement('option');option.value=info.id;option.textContent=info.name;$('provider').append(option);}
    $('provider').value=providers.find(p=>p.configured)?.id||'openai';selectProvider();
  }catch{error('서버 설정을 불러오지 못했습니다. 페이지를 새로고침하세요.');$('model-status').textContent='서버 연결 실패';}
}
init();
