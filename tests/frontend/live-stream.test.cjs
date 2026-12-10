const {test}=require('node:test');
const assert=require('node:assert/strict');
const {SSEParser,StreamState}=require('../../examples/playground/static/live-stream.js');
const envelope=(seq,type,data,elapsed_ms=seq*10)=>({seq,type,data,elapsed_ms});
const start=()=>({common_request:{messages:[]},common_events:[],exchanges:[],common_response:null,status:'error'});

test('fragmented UTF-8, CRLF, comments and event frames decode once',()=>{
  const seen=[],parser=new SSEParser(e=>seen.push(e));
  const expected=envelope(1,'common_event',{type:'text_delta',text:'한글🙂'});
  const bytes=new TextEncoder().encode(': ping\r\nevent: common_event\r\ndata: '+JSON.stringify(expected)+'\r\n\r\n');
  const decoder=new TextDecoder();
  for(const byte of bytes)parser.push(decoder.decode(new Uint8Array([byte]),{stream:true}));
  parser.push(decoder.decode());parser.finish();
  assert.deepEqual(seen,[expected]);
});

test('partial text/tools/usage survive cancellation, never become a completed response',()=>{
  const state=new StreamState();
  state.apply(envelope(1,'run_started',start()));
  state.apply(envelope(2,'common_event',{type:'text_delta',block_index:0,text:'안녕'}));
  state.apply(envelope(3,'common_event',{type:'tool_call_delta',block_index:1,id:'call1',name:'lookup',arguments_delta:'{"city":'}));
  state.apply(envelope(4,'common_event',{type:'tool_call_delta',block_index:1,arguments_delta:'"서울"}'}));
  state.apply(envelope(5,'common_event',{type:'usage_updated',usage:{input_tokens:10,cache_read_tokens:0,completeness:'partial'}}));
  state.cancel();
  assert.equal(state.text,'안녕');assert.equal(state.firstTextMs,20);
  assert.equal(state.tools.get(1).arguments,'{"city":"서울"}');
  assert.equal(state.report.status,'cancelled');assert.equal(state.report.common_response,null);
  assert.equal(state.report.partial_text,'안녕');assert.equal(state.usageFinal,false);
  assert.equal(state.usage.cache_read_tokens,0);
});

test('only final report completes and makes schema/usage final',()=>{
  const state=new StreamState();state.apply(envelope(1,'run_started',start()));
  state.apply(envelope(2,'common_event',{type:'text_delta',text:'{"x":'}));
  assert.equal(state.report.common_response,null);assert.equal(state.usageFinal,false);
  state.apply(envelope(3,'run_finished',{...start(),status:'completed',common_response:{text:'{"x":1}',usage:{input_tokens:12,cache_read_tokens:4},structured_output:{status:'valid',data:{x:1}}}}));
  assert.equal(state.report.status,'completed');assert.equal(state.text,'{"x":1}');
  assert.equal(state.usageFinal,true);assert.equal(state.ended,true);
});

test('missing terminal, server error and malformed stream cannot report success',()=>{
  const state=new StreamState();state.apply(envelope(1,'run_started',start()));
  state.apply(envelope(2,'common_event',{type:'text_delta',text:'partial'}));
  state.fail('Connection ended');
  assert.equal(state.text,'partial');assert.equal(state.report.status,'error');
  assert.equal(state.report.common_response,null);
  const error=new StreamState();error.apply(envelope(1,'run_started',start()));
  error.apply(envelope(2,'common_event',{type:'text_delta',text:'draft'}));
  error.apply(envelope(3,'run_finished',{...start(),status:'error',error:{message:'upstream'}}));
  assert.equal(error.text,'draft');assert.equal(error.usageFinal,false);
  assert.throws(()=>new SSEParser(()=>{}).push('data: invalid\n\n'));
  assert.throws(()=>new StreamState().apply(envelope(2,'common_event',{})));
});

test('terminal outcome wins a late stop and timeline does not embed final report recursively',()=>{
  const state=new StreamState();state.apply(envelope(1,'run_started',start()));
  state.apply(envelope(2,'run_finished',{...start(),status:'completed',common_response:{text:'done',usage:{}}}));
  state.cancel();assert.equal(state.report.status,'completed');
  assert.equal(state.timeline.at(-1).data.common_response,undefined);
});

test('fragmented tool names append and survive a cancelled export',()=>{
  const state=new StreamState();state.apply(envelope(1,'run_started',start()));
  state.apply(envelope(2,'common_event',{type:'tool_call_delta',block_index:0,id:'call',name:'get_',arguments_delta:'{'}));
  state.apply(envelope(3,'common_event',{type:'tool_call_delta',block_index:0,name:'weather',arguments_delta:'}'}));
  state.cancel();assert.equal(state.tools.get(0).name,'get_weather');
  assert.equal(state.report.partial_tools[0].name,'get_weather');
});
