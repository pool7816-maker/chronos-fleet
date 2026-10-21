import React,{useEffect,useRef,useState} from 'react';
import {api} from './record-client.mjs';
import {periodTarget,periodCommandBody} from './period-command-input.mjs';
import {Field} from './FormField';
import type {Snapshot} from './types';

export const periodCodes=new Set(['PERIOD_DOCUMENT_BUILD','COMMANDER_NOTE_SET']);
const show=(value:any)=>value==null?'미확인':String(value);
function DocumentView({document,coverage}:{document:any;coverage?:any}){
  if(!document)return <p>저장된 자동 결산 없음</p>;
  return <><dl>{[['집계 구간',show(document.start_date)+' ~ '+show(document.end_date)],['저장 스냅샷',show(document.snapshot_count)+'건'],['생성 시각',document.generated_at||'이번 저장 시각에 기록']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    {coverage&&<p className="caption">{coverage.in_progress?'진행 중인 기간 · ':''}자료 조회 기준 {coverage.as_of_date} · 실제 스냅샷 {coverage.first_snapshot_date||'없음'} ~ {coverage.last_snapshot_date||'없음'}</p>}
    {(document.snapshot_count===0||document.self_evaluation?.insufficient)&&<p className="notice subtle">저장 스냅샷이 부족합니다. 기간 전체의 자료·성과가 검증된 결산으로 취급하지 않습니다.</p>}
    <details><summary>자동 참고 회고 본문</summary><pre className="period-summary">{document.summary||'자동 요약 없음'}</pre></details>
  </>;
}
function NoteView({value}:{value:any}){return <pre className="period-summary">{value==null||value===''?'메모 없음':value}</pre>;}

export function PeriodCommands({snapshot,enabled,blocked,save,onOpen}:{snapshot:Snapshot;enabled:boolean;blocked:boolean;save:(r:any)=>Promise<boolean>;onOpen:(v:boolean)=>void}){
  const opts=snapshot.options;
  const [kind,setKind]=useState(''),[periodType,setPeriodType]=useState(''),[anchor,setAnchor]=useState(opts.today),
    [loaded,setLoaded]=useState<any>(null),[form,setForm]=useState<any>({note:'',regenerate:false}),
    [review,setReview]=useState<any>(null),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),
    [history,setHistory]=useState<any>(null),[entry,setEntry]=useState<any>(null);
  const serial=useRef(0),building=kind==='PERIOD_DOCUMENT_BUILD';
  const clear=()=>{serial.current++;setBusy(false);setReview(null);setConfirmed(false);setError('');};
  const reset=()=>{clear();setLoaded(null);setHistory(null);setEntry(null);};
  const update=(key:string,value:any)=>{clear();setForm((f:any)=>({...f,[key]:value}));};
  useEffect(reset,[snapshot.record_state.state_token,snapshot.captured_at]);
  async function load(e:React.FormEvent){
    e.preventDefault();const id=++serial.current;setBusy(true);setError('');setLoaded(null);setReview(null);setConfirmed(false);setHistory(null);setEntry(null);
    try{
      const target=periodTarget(kind,periodType,anchor),read=await api('/api/v1/manage/target?'+new URLSearchParams(target));
      if(id===serial.current){setLoaded(read);setForm({note:read.current_document?.commander_note??'',regenerate:false});}
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  async function preview(e:React.FormEvent){
    e.preventDefault();const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    try{
      const body=periodCommandBody(kind,form,loaded),request={command:kind,target:loaded.target,body,
        expected_state_token:loaded.record_state.state_token,expected_target_sha256:loaded.target_sha256};
      const value=await api('/api/v1/command-preview',{method:'POST',headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(request)});
      if(id===serial.current)setReview(value);
    }catch(e:any){if(id===serial.current){setError(e.message);if(['STALE_TARGET','STALE_RECORD_STATE','STALE_PERIOD_INPUTS','TARGET_NOT_FOUND'].includes(e.code))setLoaded(null);}}finally{if(id===serial.current)setBusy(false);}
  }
  async function readHistory(offset=0,item?:any){
    const id=++serial.current;setBusy(true);setError('');setEntry(null);
    try{
      const target=loaded.target,q=new URLSearchParams({period_type:target.period_type,period_key:target.period_key,...(item?{request_id:item.request_id}:{offset:String(offset)})});
      const result=await api('/api/v1/manage/'+(item?'period-history-entry':'period-history')+'?'+q);
      if(item&&result.integrity_verified!==true)throw new Error('보관 결산의 무결성 확인을 통과하지 못했습니다.');
      if(id===serial.current)(item?setEntry:setHistory)(result);
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  return <details className="panel period-management" onToggle={e=>onOpen(e.currentTarget.open)}><summary>기간 결산과 사용자 메모</summary>
    <p>주·월·분기·연 단위로 저장 자료의 참고 회고를 만듭니다. 자동 결산과 직접 쓴 메모는 서로 보존합니다.</p>
    <fieldset disabled={blocked||busy}><Field label="결산 처리"><select value={kind} onChange={e=>{reset();setKind(e.target.value);}}><option value="">처리할 기록을 선택하세요</option>{(opts.command_types||[]).filter(o=>periodCodes.has(o.code)).map(o=><option key={o.code} value={o.code}>{o.label}</option>)}</select></Field>
      {kind&&<form className="tools" onSubmit={load}><Field label="결산 기간 단위"><select value={periodType} required onChange={e=>{reset();setPeriodType(e.target.value);}}><option value="">기간을 선택하세요</option>{(opts.document_periods||[]).map(p=><option key={p.code} value={p.code}>{p.label}</option>)}</select></Field><Field label="해당 기간의 날짜"><input type="date" required max={opts.today} min="1900-01-01" value={anchor} onChange={e=>{reset();setAnchor(e.target.value);}}/></Field><button type="submit">결산 자료 조회</button></form>}
      {loaded&&<><section className="current-management-state"><h3>{loaded.target.period_key} · 현재 결산</h3><DocumentView document={loaded.current_document}/><h4>현재 사용자 메모</h4><NoteView value={loaded.current_document?.commander_note}/><p className="caption">과거 계산 방식이 포함된 자동 참고 회고입니다. 현재 전략 판단·주문 권한이나 계좌 전체 성과 인증으로 사용하지 않습니다.</p></section>
        <form onSubmit={preview}>{building?<><h3>이번 생성 후보</h3><DocumentView document={loaded.generation.document} coverage={loaded.generation.input_evidence}/>{loaded.value.id!==null&&<label className="checkbox"><input type="checkbox" checked={form.regenerate===true} onChange={e=>update('regenerate',e.target.checked)}/>기존 자동 결산을 재생성합니다 · 사용자 메모 보존</label>}</>:<>
          <Field label="사용자 메모 · 공란 저장은 메모 비우기"><textarea value={form.note} maxLength={16000} rows={6} onChange={e=>update('note',e.target.value)}/></Field>
          <p className="caption">자동 영역은 갱신하지 않습니다. 다른 곳에서 메모가 변경되면 다시 확인해야 합니다.</p>
        </>}<button type="submit" disabled={!building&&loaded.value.id===null}>변경 전후 확인</button>{!building&&loaded.value.id===null&&<p>먼저 이 기간의 자동 결산을 생성하세요.</p>}</form>
        <section className="period-history"><h3>보관된 변경 이력</h3><button type="button" onClick={()=>readHistory()}>이 기간 이력 조회</button>
          {history&&<><p>공통 API 이력 {history.matched_count}건 · 한 번에 최대 20건</p><div className="management-list">{history.items.map((x:any)=><button className="secondary" key={x.request_id} type="button" onClick={()=>readHistory(0,x)}>{x.command==='COMMANDER_NOTE_SET'?'사용자 메모':'자동 결산'} · {x.recorded_at}</button>)}</div><div className="button-row"><button type="button" disabled={history.offset===0} onClick={()=>readHistory(Math.max(0,history.offset-20))}>이전 20건</button><button type="button" disabled={history.next_offset===null} onClick={()=>readHistory(history.next_offset)}>다음 20건</button></div></>}
          {entry&&<section><h4>보관 당시의 변경 · {entry.recorded_at}</h4><p>{entry.notice}</p><div className="management-comparison">{[['변경 전',entry.before],['변경 후',entry.after]].map(([name,v]:any)=><div key={name}><h4>{name}</h4>{entry.command==='COMMANDER_NOTE_SET'?<NoteView value={v.note}/>:<DocumentView document={v.document} coverage={v.coverage}/>}</div>)}</div></section>}
        </section>
      </>}
    </fieldset>
    {busy&&<p role="status">결산 자료 확인 중…</p>}{error&&<p className="error" role="alert">{error}</p>}
    {review&&<section className="review" aria-label="결산 저장 전 확인"><h2>변경 전후를 확인하세요</h2><div className="management-comparison">{[['변경 전',review.before],['변경 후',review.after]].map(([label,v]:any)=><div key={label}><h3>{label}</h3>{building?<DocumentView document={v.document} coverage={v.coverage}/>:<NoteView value={v.note}/>}</div>)}</div><p>{review.notice}</p>
      <label className="checkbox"><input type="checkbox" checked={confirmed} disabled={blocked||busy} onChange={e=>setConfirmed(e.target.checked)}/>결산·메모 변경과 자료 부족 여부를 확인했습니다</label><button disabled={!confirmed||!enabled||blocked||busy||!snapshot.capability.command_receipts_available} onClick={async()=>{setBusy(true);try{await save(review.request);setLoaded(null);setReview(null);setConfirmed(false);setHistory(null);setEntry(null);}finally{setBusy(false);}}}>확인한 결산·메모 저장</button></section>}
  </details>;
}
