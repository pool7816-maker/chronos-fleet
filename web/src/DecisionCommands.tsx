import React,{useEffect,useRef,useState} from 'react';
import {api} from './record-client.mjs';
import {decisionCommandBody} from './decision-command-input.mjs';
import {Field} from './FormField';
import type {Option,Snapshot} from './types';

export const decisionCodes=new Set(['DECISION_TRADE_LINK','DECISION_REVIEW_RECORD']);
const stateLabel=(v:string)=>({MATCH:'현재 원장과 일치',CHANGED:'현재 원장과 다름',DELETED:'현재 원장에서 삭제됨'}[v]||'연결 당시 자료');
const timingLabel=(v:string)=>({SAME_DAY_ORDER_UNKNOWN:'같은 날 · 판단과 체결 선후 미인증',RETROSPECTIVE_NOT_PRIOR_KNOWLEDGE:'과거 복기 · 사전 지식 미인증',TRADE_DATE_AFTER_RECORD_DATE_TIME_NOT_CERTIFIED:'후일 거래 · 당시 시각 미인증'}[v]||'당시 시각 미인증');
const num=(v:any)=>v==null?'미확인':Number(v).toLocaleString('ko-KR',{maximumFractionDigits:8});
const choice=(options:Option[]|undefined,value:string)=>options?.find(o=>o.code===value)?.label||value;

function LinkView({link,options}:{link:any;options:any}){
  if(!link)return <p>기존 연결 없음</p>;
  const t=link.trade_snapshot;
  return <article className="management-leg"><strong>{choice(options.link_operations,link.operation)} · {t.ticker}</strong>
    <dl>{[['저장 당시 거래',`${t.date} · ${t.action==='BUY'?'매수':'매도'} ${num(t.quantity)}주`],['저장 당시 단가 USD',num(t.price)],['현재 원장',stateLabel(link.ledger_state)],['판단·체결 시점',timingLabel(link.chronology)],['연결 메모',link.memo||'없음']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
  </article>;
}
function ReviewView({review,options}:{review:any;options:any}){
  if(!review)return <p>기존 평가 없음</p>;
  const m=review.measurement;
  return <dl>{[['평가일',review.review_date],['과정 평가',choice(options.review_grades,review.process_grade)],['과정 근거',review.process_note||'없음'],['결과 평가',choice(options.review_grades,review.outcome_grade)],['결과 근거',review.outcome_note||'없음'],['참고 정량값',choice(options.review_metrics,m.metric)],...(m.metric==='NONE'?[]:[['측정값',num(m.value)],['측정 기간',`${m.start} ~ ${m.end}`],['측정 근거',m.source_ref]]),['평가 당시 연결',String(review.reviewed_link_count??review.trade_links_at_review?.length??0)+'건']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

export function DecisionCommands({snapshot,enabled,blocked,save,onOpen}:{snapshot:Snapshot;enabled:boolean;blocked:boolean;save:(r:any)=>Promise<boolean>;onOpen:(v:boolean)=>void}){
  const [kind,setKind]=useState(''),[query,setQuery]=useState({ticker:'',start:'',end:''}),[list,setList]=useState<any>(null),
    [loaded,setLoaded]=useState<any>(null),[tradeQuery,setTradeQuery]=useState({ticker:'',start:'',end:''}),[trades,setTrades]=useState<any>(null),
    [form,setForm]=useState<Record<string,any>>({}),[review,setReview]=useState<any>(null),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const serial=useRef(0),options=snapshot.options,linking=kind==='DECISION_TRADE_LINK';
  const clear=()=>{serial.current++;setBusy(false);setReview(null);setConfirmed(false);setError('');};
  const update=(key:string,value:any)=>{clear();setForm(f=>({...f,[key]:value,...(key==='operation'?{trade_id:''}:{})}));};
  useEffect(()=>{clear();setLoaded(null);setList(null);setTrades(null);},[snapshot.record_state.state_token]);
  function params(filters:Record<string,string>,offset:number){const q=new URLSearchParams({offset:String(offset)});Object.entries(filters).forEach(([k,v])=>{if(v)q.set(k,k==='ticker'?v.trim().toUpperCase():v);});return q;}
  async function search(offset=0,tradeSearch=false){
    const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    if(tradeSearch){setTrades(null);setForm(f=>({...f,trade_id:''}));}else{setLoaded(null);setTrades(null);}
    try{const q=params(tradeSearch?tradeQuery:query,offset);if(tradeSearch)q.set('event_id',loaded.target.event_id);
      const r=await api('/api/v1/manage/'+(tradeSearch?'decision-trades':'decisions')+'?'+q);
      if(id===serial.current)(tradeSearch?setTrades:setList)(r);
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  async function choose(event:any){
    const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);setLoaded(null);setTrades(null);
    try{const r=await api('/api/v1/manage/target?'+new URLSearchParams({kind:'DECISION_EVENT',event_id:event.event_id}));
      if(id!==serial.current)return;setLoaded(r);setForm({review_date:options.today,operation:'',trade_id:''});setTradeQuery({ticker:r.value.ticker||'',start:'',end:''});
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  async function preview(e:React.FormEvent){
    e.preventDefault();const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    try{const body=decisionCommandBody(kind,form,loaded,trades?.items||[]);
      const request={command:kind,target:loaded.target,body,expected_state_token:loaded.record_state.state_token,expected_target_sha256:loaded.target_sha256};
      const r=await api('/api/v1/command-preview',{method:'POST',headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(request)});
      if(id===serial.current)setReview(r);
    }catch(e:any){if(id===serial.current){setError(e.message);if(['STALE_TARGET','STALE_RECORD_STATE','TARGET_NOT_FOUND'].includes(e.code)){setLoaded(null);setTrades(null);}}}finally{if(id===serial.current)setBusy(false);}
  }
  const filters=(values:any,change:(v:any)=>void)=>(['ticker','start','end'] as const).map(k=><Field key={k} label={{ticker:'티커 검색 · 선택',start:'조회 시작일 · 선택',end:'조회 종료일 · 선택'}[k]}><input type={k==='ticker'?'text':'date'} value={values[k]} max={k==='ticker'?undefined:options.today} onChange={e=>{clear();change({...values,[k]:e.target.value});}}/></Field>);
  const pages=(data:any,searchTrades=false)=><div className="button-row"><button type="button" disabled={data.offset===0} onClick={()=>search(Math.max(0,data.offset-50),searchTrades)}>이전 50건</button><button type="button" disabled={data.next_offset===null} onClick={()=>search(data.next_offset,searchTrades)}>다음 50건</button></div>;
  const select=(key:string,label:string,choices:Option[])=><Field label={label}><select required value={form[key]||''} onChange={e=>update(key,e.target.value)}><option value="">선택해주세요</option>{choices.map(o=><option key={o.code} value={o.code}>{o.label}</option>)}</select></Field>;
  // input-governance: allow-free-text — notes are the user's narrative; source_ref identifies external measurement evidence.
  const note=(key:string,label:string,required=false)=><Field label={label}><textarea maxLength={16000} required={required} value={form[key]||''} onChange={e=>update(key,e.target.value)}/></Field>;
  const event=loaded?.value,active=event?.active_trade_links||[];
  return <details className="panel decision-management" onToggle={e=>onOpen(e.currentTarget.open)}><summary>판단·체결 연결과 복기 평가</summary>
    <p>판단 원문과 연결 당시 거래는 보존하고 변경 이력을 추가합니다. 같은 날 기록만으로 판단·체결의 선후를 인증하지 않습니다.</p>
    <fieldset disabled={blocked||busy}><Field label="검토할 기록"><select value={kind} onChange={e=>{clear();setKind(e.target.value);setLoaded(null);setTrades(null);setForm({});}}><option value="">처리할 기록을 선택하세요</option>{(options.command_types||[]).filter(o=>decisionCodes.has(o.code)).map(o=><option key={o.code} value={o.code}>{o.label}</option>)}</select></Field>
      {kind&&<form className="tools" onSubmit={e=>{e.preventDefault();void search();}}>{filters(query,v=>{setQuery(v);setLoaded(null);setList(null);setTrades(null);})}<button type="submit">판단 조회</button></form>}
      {kind&&list&&<><p>판단 {list.matched_count}건 · 한 번에 최대 50건</p><div className="management-list">{list.items.map((e:any)=><button className="secondary" type="button" key={e.event_id} onClick={()=>choose(e)}>{e.decision_date} · {e.ticker||'전체 판단'} · {choice(options.intentions,e.intention)} · {e.thesis.slice(0,100)}</button>)}</div>{pages(list)}</>}
      {event&&<><section className="current-management-state"><h3>선택한 판단</h3><p>{event.decision_date} · {event.ticker||'전체 판단'} · {choice(options.intentions,event.intention)} · {choice(options.timings,event.timing)}</p><p>{event.thesis}</p><small>실제 기록 시각 {event.recorded_at}</small></section>
        <details className="decision-history"><summary>연결·평가 이력 확인</summary><p>활성 연결 {active.length}건 · 연결 이력 {event.trade_link_history.length}건 · 평가 이력 {event.review_history.length}건</p>{active.map((x:any)=><LinkView key={x.id} link={x} options={options}/>)}<ReviewView review={event.latest_review} options={options}/><details><summary>이전 이력 · 최근 최대 20건</summary>{event.trade_link_history.slice(-20).reverse().map((x:any)=><LinkView key={x.id} link={x} options={options}/>)}{event.review_history.slice(-20).reverse().map((x:any)=><ReviewView key={x.id} review={x} options={options}/>)}</details></details>
        {linking&&<>{select('operation','연결 처리',options.link_operations||[])}{form.operation==='LINK'&&<form className="tools decision-trade-search" onSubmit={e=>{e.preventDefault();void search(0,true);}}>{filters(tradeQuery,v=>{setTradeQuery(v);setTrades(null);setForm(f=>({...f,trade_id:''}));})}<button type="submit">자산 거래 조회</button></form>}{form.operation==='LINK'&&trades&&<><p>자산 거래 {trades.matched_count}건 · 현금행 제외</p>{pages(trades,true)}</>}</>}
        <form onSubmit={preview}><div className="form-grid">
          {linking?<>{form.operation==='LINK'&&trades&&<Field label="연결할 실제 자산 거래"><select required value={form.trade_id||''} onChange={e=>update('trade_id',e.target.value)}><option value="">거래를 선택하세요</option>{trades.items.map((t:any)=><option key={t.id} value={t.id}>{t.date} · {t.ticker} · {t.action==='BUY'?'매수':'매도'} {num(t.quantity)}주 · ${num(t.price)} · 거래 {t.id}</option>)}</select></Field>}{form.operation==='UNLINK'&&<Field label="해제할 거래 연결"><select required value={form.trade_id||''} onChange={e=>update('trade_id',e.target.value)}><option value="">연결을 선택하세요</option>{active.map((x:any)=><option key={x.id} value={x.trade_id}>{x.trade_snapshot.date} · {x.trade_snapshot.ticker} · {num(x.trade_snapshot.quantity)}주 · {stateLabel(x.ledger_state)}</option>)}</select></Field>}{note('memo',form.operation==='UNLINK'?'연결 해제 이유':'연결 메모 · 선택',form.operation==='UNLINK')}{form.operation==='UNLINK'&&!active.length&&<p>현재 연결된 거래가 없습니다.</p>}</>:<>
            <Field label="평가일"><input type="date" required min={event.decision_date} max={options.today} value={form.review_date||''} onChange={e=>update('review_date',e.target.value)}/></Field>{select('process_grade','과정 평가',options.review_grades||[])}{select('outcome_grade','결과 평가',options.review_grades||[])}{note('process_note','과정 근거 · 규칙·정보·행동',!!form.process_grade&&form.process_grade!=='UNRATED')}{note('outcome_note','결과 근거 · 관찰·운·미실행',!!form.outcome_grade&&form.outcome_grade!=='UNRATED')}{select('metric','참고 정량값',options.review_metrics||[])}
            {form.metric&&form.metric!=='NONE'&&<><Field label="참고 측정값 · 손실 음수·실제 0 허용"><input type="number" step="any" required value={form.metric_value??''} onChange={e=>update('metric_value',e.target.value)}/></Field>{(['measurement_start','measurement_end'] as const).map(k=><Field key={k} label={k==='measurement_start'?'측정 시작일':'측정 종료일'}><input type="date" min={event.decision_date} max={form.review_date||options.today} required value={form[k]||''} onChange={e=>update(k,e.target.value)}/></Field>)}<Field label="측정 근거 문서·ID"><input required maxLength={16000} value={form.source_ref||''} onChange={e=>update('source_ref',e.target.value)}/></Field></>}
            <p className="caption">정량값은 직접 확인한 참고값입니다. 시스템이 계산한 계좌 성과나 판단의 기여도를 인증하지 않습니다. 과정과 결과는 각각 평가합니다.</p>
          </>}
        </div><button type="submit" disabled={linking&&(!form.operation||!form.trade_id)}>변경 전후 확인</button></form>
      </>}
    </fieldset>
    {busy&&<p role="status">판단 자료 확인 중…</p>}{error&&<p className="error" role="alert">{error}</p>}
    {review&&<section className="review" aria-label="판단 저장 전 확인"><h2>추가할 이력을 확인하세요</h2><div className="management-comparison">{[['변경 전',review.before],['변경 후',review.after]].map(([label,value]:any)=><div key={label}><h3>{label}</h3>{linking?<LinkView link={value.link_change} options={options}/>:<ReviewView review={value.latest_review} options={options}/>}</div>)}</div><p>{review.notice}</p><label className="checkbox"><input type="checkbox" checked={confirmed} disabled={blocked||busy} onChange={e=>setConfirmed(e.target.checked)}/>판단·연결 당시 자료와 추가할 이력을 확인했습니다</label><button disabled={!confirmed||!enabled||blocked||busy||!snapshot.capability.command_receipts_available} onClick={async()=>{setBusy(true);try{if(await save(review.request)){setLoaded(null);setList(null);setTrades(null);}else setLoaded(null);setReview(null);setConfirmed(false);}finally{setBusy(false);}}}>확인한 이력 저장</button></section>}
  </details>;
}
