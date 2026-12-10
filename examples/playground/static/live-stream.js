/* Protocol/state are independent of the DOM so framing and interruption are testable. */
(function(root){
  'use strict';
  class SSEParser{
    constructor(onEvent){this.onEvent=onEvent;this.pending='';this.lines=[];}
    push(text){
      this.pending+=text;
      let newline;
      while((newline=this.pending.indexOf('\n'))>=0){
        const line=this.pending.slice(0,newline).replace(/\r$/,'');this.pending=this.pending.slice(newline+1);
        if(line)this.lines.push(line);else this.flush();
      }
    }
    flush(){
      const data=this.lines.filter(l=>l.startsWith('data:')).map(l=>l.slice(5).replace(/^ /,'')).join('\n');
      const name=this.lines.find(l=>l.startsWith('event:'))?.slice(6).trim();this.lines=[];
      if(!data)return;
      const event=JSON.parse(data);
      if(name&&name!==event.type)throw new Error('스트림 이벤트 형식이 일치하지 않습니다.');
      this.onEvent(event);
    }
    finish(){if(this.pending)this.lines.push(this.pending.replace(/\r$/,''));this.pending='';this.flush();}
  }
  class StreamState{
    constructor(){
      this.sequence=0;this.timeline=[];this.text='';this.textBlocks=new Map();this.tools=new Map();
      this.usage=null;this.usageFinal=false;this.firstTextMs=null;this.elapsedMs=0;this.ended=false;
      this.report={exchanges:[],common_events:[],common_response:null,status:'running'};
    }
    apply(event){
      if(this.ended)return;
      if(event.seq!==this.sequence+1||!Number.isFinite(event.elapsed_ms)||event.elapsed_ms<0)throw new Error('스트림 이벤트 순서가 올바르지 않습니다.');
      this.sequence=event.seq;this.elapsedMs=event.elapsed_ms;
      const {type,data}=event;
      const detail=type==='run_started'?{id:data.id,provider:data.provider,model:data.model}:type==='run_finished'?{status:data.status,error:data.error}:data;
      this.timeline.push({...event,data:detail});
      if(type==='run_started')this.report={...data,status:'running'};
      else if(type==='native_request')this.report.exchanges[data.exchange_index]={request:data.request,response:null};
      else if(type==='native_response')this.report.exchanges[data.exchange_index].response=data.response;
      else if(type==='native_event')this.report.exchanges[data.exchange_index].response.events.push(data.event);
      else if(type==='common_event'){
        this.report.common_events.push(data);
        if(data.type==='text_delta'){
          const index=data.block_index??0;
          this.textBlocks.set(index,(this.textBlocks.get(index)||'')+data.text);
          this.text=[...this.textBlocks].sort((a,b)=>a[0]-b[0]).map(v=>v[1]).join('');
          if(data.text&&this.firstTextMs===null)this.firstTextMs=event.elapsed_ms;
        }else if(data.type==='tool_call_delta'){
          const tool=this.tools.get(data.block_index)||{block_index:data.block_index,id:null,name:null,arguments:''};
          if(data.id)tool.id=data.id;if(data.name)tool.name=(tool.name||'')+data.name;
          tool.arguments+=data.arguments_delta||'';this.tools.set(data.block_index,tool);
        }else if(data.type==='usage_updated')this.usage=data.usage;
      }else if(type==='run_finished'){
        if(!['completed','error'].includes(data.status)||(data.status==='completed'&&!data.common_response))throw new Error('최종 스트림 결과가 누락되었습니다.');
        this.report=data;this.ended=true;
        if(data.status==='completed'){
          this.text=data.common_response.text??this.text;this.usage=data.common_response.usage;
          this.usageFinal=true;
        }else this.preservePartial();
        if(data.first_text_ms!=null)this.firstTextMs=data.first_text_ms;
      }else throw new Error('알 수 없는 스트림 이벤트입니다.');
    }
    preservePartial(){
      if(this.usage)this.usage={...this.usage,completeness:'partial'};
      Object.assign(this.report,{partial_text:this.text,partial_tools:[...this.tools.values()],partial_usage:this.usage,usage_final:false});
    }
    cancel(){this.interrupt('cancelled');}
    fail(message){this.interrupt('error',message);}
    interrupt(status,message){
      if(this.ended)return;
      this.ended=true;this.usageFinal=false;this.report.status=status;
      this.report.common_response=null;this.report.duration_ms=this.elapsedMs;
      if(message)this.report.error={type:'stream_connection_error',message};
      this.preservePartial();
    }
  }
  async function read(response,onEvent){
    if(!response.body)throw new Error('이 브라우저는 스트림 본문을 읽을 수 없습니다.');
    const reader=response.body.getReader(),decoder=new TextDecoder(),parser=new SSEParser(onEvent);
    let finished=false;
    try{
      while(true){const {value,done}=await reader.read();if(done)break;parser.push(decoder.decode(value,{stream:true}));}
      parser.push(decoder.decode());parser.finish();finished=true;
    }finally{
      if(!finished){try{await reader.cancel();}catch{}}
      reader.releaseLock();
    }
  }
  const api={SSEParser,StreamState,read};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.ProviderLiveStream=api;
})(typeof globalThis==='undefined'?this:globalThis);
