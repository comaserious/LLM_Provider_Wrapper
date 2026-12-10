/* Live inspection view. Raw events remain raw; progress is never a GenerateResponse. */
(function(root){
  const $=id=>document.getElementById(id), pretty=value=>JSON.stringify(value,null,2);
  const names={run_started:'실행 시작',native_request:'HTTP 요청 전송',native_response:'HTTP 응답 헤더',native_event:'원본 이벤트',run_finished:'실행 종료',response_started:'스트림 연결',text_delta:'텍스트 추가',tool_call_delta:'도구 인자 수신',usage_updated:'사용량 갱신',response_completed:'공통 응답 완료'};
  class LiveUI{
    constructor(callbacks){
      this.callbacks=callbacks;this.active=false;this.paintTimer=null;
      $('stop-stream').addEventListener('click',()=>this.stop());
      $('timeline-raw').addEventListener('change',()=>{if(this.model){this.timelineIndex=0;$('timeline-items').replaceChildren();this.paintTimeline();}});
    }
    async run(payload){
      this.model=new root.ProviderLiveStream.StreamState();this.active=true;this.controller=new AbortController();
      this.started=performance.now();this.timelineIndex=0;this.requestCount=-1;this.rawCount=-1;this.toolText='';this.shownText='';
      $('live-stream').hidden=false;$('live-text').textContent='';$('live-tools').replaceChildren();$('timeline-items').replaceChildren();
      $('stop-stream').disabled=false;$('first-text-time').textContent='대기';$('timeline-count').textContent='이벤트 대기';
      this.paint();this.clock=setInterval(()=>this.paintClock(),100);
      try{
        const response=await fetch('/api/run/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:this.controller.signal});
        if(!response.ok){const data=await response.json();throw new Error(data.error?.message||data.detail||'스트림 요청을 확인하세요.');}
        if(!response.headers.get('content-type')?.includes('text/event-stream'))throw new Error('실시간 응답 형식이 아닙니다.');
        await root.ProviderLiveStream.read(response,event=>{
          const wasEmpty=!this.model.text;this.model.apply(event);
          if(event.type==='run_started'||event.type==='native_request'||(wasEmpty&&this.model.text))this.paint();else this.schedule();
        });
        if(!this.model.ended)this.model.fail('완료 이벤트 전에 연결이 종료되었습니다. 부분 결과를 보존했습니다.');
      }catch(exc){
        if(this.controller.signal.aborted)this.model.cancel();
        else this.model.fail(exc.message||'스트림 연결이 끊어졌습니다.');
      }finally{
        clearInterval(this.clock);clearTimeout(this.paintTimer);this.paintTimer=null;
        this.active=false;$('stop-stream').disabled=true;
        if(this.model.report.duration_ms==null)this.model.report.duration_ms=Math.round(performance.now()-this.started);
        this.callbacks.renderFinal({...this.model.report,timeline:this.model.timeline});
        $('answer-box').hidden=true;this.paint();
      }
    }
    stop(){
      if(!this.active||this.model.ended)return;
      this.model.elapsedMs=Math.round(performance.now()-this.started);this.model.cancel();
      this.controller.abort();$('stop-stream').disabled=true;this.paint();
    }
    schedule(){if(!this.paintTimer)this.paintTimer=setTimeout(()=>{this.paintTimer=null;this.paint();},80);}
    paintClock(){
      const duration=this.model.ended?(this.model.report.duration_ms??this.model.elapsedMs):performance.now()-this.started;
      $('live-duration').textContent=(duration/1000).toFixed(2)+'s';
      if(this.active)$('duration').textContent=(duration/1000).toFixed(2)+'s';
    }
    paintTimeline(){
      const entries=this.model.timeline, list=$('timeline-items'), follow=list.scrollHeight-list.scrollTop-list.clientHeight<50;
      for(const entry of entries.slice(this.timelineIndex)){
        if(entry.type==='native_event'&&!$('timeline-raw').checked)continue;
        const common=entry.type==='common_event', kind=common?entry.data.type:entry.type;
        const row=document.createElement('li'), details=document.createElement('details'), summary=document.createElement('summary');
        const time=document.createElement('time'), badge=document.createElement('span'), title=document.createElement('span');
        time.textContent=(entry.elapsed_ms/1000).toFixed(2)+'s';badge.className='event-source';badge.textContent=common?'공통':entry.type==='native_event'?'원본':'실행';
        title.textContent=names[kind]||kind;
        if(kind==='text_delta')title.textContent+=' · '+entry.data.text.slice(0,36).replace(/\n/g,' ↵ ');
        if(kind==='native_event')title.textContent+=' · '+(entry.data.event?.event||entry.data.event?.data?.type||'data');
        summary.append(time,badge,title);details.append(summary);row.append(details);list.append(row);
        let expanded=false;
        details.addEventListener('toggle',()=>{if(details.open&&!expanded){const pre=document.createElement('pre');pre.textContent=pretty(entry.data);details.append(pre);expanded=true;}});
        while(list.children.length>200)list.firstElementChild.remove();
      }
      this.timelineIndex=entries.length;
      const native=this.model.report.exchanges.reduce((n,x)=>n+(x.response?.events?.length||0),0);
      $('timeline-count').textContent=`공통 ${this.model.report.common_events.length} · 원본 ${native} · 화면 최근 200개`;
      if(follow)list.scrollTop=list.scrollHeight;
    }
    paint(){
      const m=this.model;if(!m)return;
      this.paintClock();this.paintTimeline();
      const ended=m.ended,status=m.report.status,structured=m.report.common_response?.structured_output;
      let label=ended?status==='completed'?'완료':status==='cancelled'?'중단됨':'실행 오류':m.tools.size?'도구 인자 수신 중':m.text?'답변 수신 중':'응답 대기';
      if(ended&&m.report.common_response?.finish_reason==='length')label='출력 한도 도달 · 부분 답변';
      if(ended&&structured)label={valid:'완료 · 스키마 검증 통과',invalid:'완료 · 스키마 검증 실패',refused:'모델 응답 거절',incomplete:'출력 미완료',tool_call:'도구 호출 완료'}[structured.status];
      $('live-state').textContent=label;$('live-stream').dataset.status=ended?status:'running';
      $('live-hint').textContent=ended?status==='cancelled'?'부분 답변과 이벤트를 보존했습니다. 사용량은 마지막 보고값이며 최종값이 아닙니다.':status==='error'?m.report.error?.message||'부분 결과를 확인하세요.':'제공자 응답이 종료되었습니다. 최종 공통 응답과 사용량을 확인하세요.':
        m.report.common_request?.output_format?'JSON 작성 중 · 아직 스키마 검증 전입니다.':'이벤트를 수신하는 즉시 표시합니다. 토큰 수는 제공자가 보고할 때만 갱신합니다.';
      $('first-text-time').textContent=m.firstTextMs==null?(ended?'텍스트 없음':'대기'):(m.firstTextMs/1000).toFixed(2)+'s';
      if(this.shownText!==m.text){$('live-text').textContent=m.text;this.shownText=m.text;}
      $('live-placeholder').hidden=!!m.text||!!m.tools.size;
      $('live-placeholder').textContent=ended?'텍스트 또는 도구 호출 없이 스트림이 종료되었습니다. 출력 한도와 종료 사유를 확인하세요.':'첫 텍스트 또는 도구 호출을 기다리고 있습니다.';
      const toolText=pretty([ended,[...m.tools.values()]]);
      if(this.toolText!==toolText){
        $('live-tools').replaceChildren();
        for(const tool of m.tools.values()){
          const card=document.createElement('article'),title=document.createElement('strong'),detail=document.createElement('span'),pre=document.createElement('pre');
          title.textContent=tool.name||(ended?'도구 이름 미제공':'도구 이름 수신 중');detail.textContent=(tool.id||(ended?'ID 미제공':'ID 수신 중'))+' · '+(ended?'수신 종료 · 실행하지 않음':'인자 수신 중');
          pre.textContent=tool.arguments||'인자 대기';card.append(title,detail,pre);$('live-tools').append(card);
        }
        this.toolText=toolText;
      }
      this.callbacks.usage(m.usage,{pending:!ended,partial:ended&&!m.usageFinal});
      if(!ended){
        const exchanges=m.report.exchanges,last=exchanges.at(-1),rawCount=exchanges.reduce((n,x)=>n+(x.response?.events?.length||0),0);
        if(this.requestCount!==exchanges.length){
          if(exchanges.length)this.callbacks.pane('native-request',exchanges.length===1?last.request:exchanges.map(x=>x.request));
          this.requestCount=exchanges.length;
        }
        if(last?.response&&this.rawCount!==rawCount){
          this.callbacks.pane('native-response',{status_code:last.response.status_code,headers:last.response.headers,received_events:rawCount,latest_event:last.response.events?.at(-1)??last.response.body});this.rawCount=rawCount;
        }
        this.callbacks.pane('common-response',{status:'receiving',text_characters:m.text.length,tool_calls_partial:[...m.tools.values()],usage:m.usage,usage_final:false,latest_event:m.report.common_events.at(-1)});
        $('common-kind').textContent='스트림 진행 · 최종 응답 미확정';
        this.callbacks.stage('request-state',exchanges.length?'전송 완료':'준비 중');
        this.callbacks.stage('response-state',last?.response?'수신 중':'응답 대기');
        this.callbacks.stage('common-state',label);
      }else{
        $('stop-stream').disabled=true;
        if(status!=='completed'){
          this.callbacks.pane('common-response',{status,partial_text:m.text,partial_tools:[...m.tools.values()],usage:m.usage,usage_final:false,error:m.report.error});
          $('common-kind').textContent='미완료 스트림 · 부분 결과';this.callbacks.stage('common-state',label);
        }
      }
      $('execution-status').textContent=label;
      $('execution-detail').textContent=ended?(m.usageFinal?'최종 사용량':'중단·오류 시점까지 보고된 사용량'):'실시간 수신 · 사용량 집계 중';
      if(this.active){$('export').disabled=true;}
      if(status==='cancelled'){$('execution-dot').className='dot';this.callbacks.stage('response-state','수신 중단');}
    }
  }
  root.ProviderLiveUI=LiveUI;
})(globalThis);
