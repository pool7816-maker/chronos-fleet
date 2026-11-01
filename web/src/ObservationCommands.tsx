import React,{useEffect,useRef,useState} from 'react';
import {api} from './record-client.mjs';
import {observationCommandBody,evidenceTimeInput} from './observation-command-input.mjs';
import {Field} from './FormField';
import type {Snapshot,Option} from './types';
import {ManualSourceReview} from './ManualSourceReview';
import {sourceCandidateForm} from './manual-source-input.mjs';

export const observationCodes=new Set(['MANUAL_OBSERVATION_SET','USER_CONSTRAINTS_SET']);
const show=(value:any)=>value==null||value===''?'미확인':typeof value==='number'?value.toLocaleString('ko-KR',{maximumFractionDigits:8}):String(value);
const evidenceLabel=(state:string)=>({USER_DECLARED_NOT_SOURCE_VERIFIED:'직접 입력한 근거 · 원천 진위 미인증',CURRENT_ROW_CHANGED:'이후 값이 변경되어 보관 근거와 현재 값의 연결 확인 필요',UNVERIFIED_LEGACY:'별도 관측 근거 미확인'}[state]||'직접 입력한 근거 · 원천 진위 미인증');
function EvidenceView({value,indicators}:{value:any;indicators:any[]}){
  const row=value.rows?.[0]||value,p=value.provenance||{};
  if(!row?.keyword)return <p>선택한 날짜의 저장값 없음</p>;
  return <><dl>{[['지표',indicators.find(x=>x.code===row.keyword)?.label||row.keyword],['기록 기준일',row.date],['수치',show(row.value)],['관측일',show(p.observation_date)],['발표 시각',show(p.publication_at)],['확보 시각',show(p.retrieved_at)],['원문·근거',show(p.source_ref)],['미확인 사유',show(p.unknown_reason)],['메모',row.memo||'없음']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl><p className="caption">{evidenceLabel(value.provenance_state)}</p></>;
}
function ConstraintsView({value,fields}:{value:any;fields:any}){
  if(!value)return <p>선택한 날짜의 완전한 저장 묶음 없음</p>;
  return <dl><div><dt>기준일</dt><dd>{value.as_of_date}</dd></div><div><dt>증권사 비용 확인</dt><dd>{value.execution_costs.costs_configured?'확인함':'미확정'}</dd></div>
    {fields.costs.map((f:any)=><div key={f.code}><dt>{f.label}</dt><dd>{show(value.execution_costs[f.code])}</dd></div>)}
    {fields.risks.map((f:any)=><div key={f.code}><dt>{f.label}</dt><dd>{f.modes.find((m:Option)=>m.code===value.risk_modes[f.code])?.label||'미정'} · {show(value.risk_policy[f.code])}</dd></div>)}
    <div><dt>근거·메모</dt><dd>{value.memo||'없음'}</dd></div></dl>;
}
export function ObservationCommands({snapshot,enabled,blocked,save,onOpen}:{snapshot:Snapshot;enabled:boolean;blocked:boolean;save:(r:any)=>Promise<boolean>;onOpen:(v:boolean)=>void}){
  const opts=snapshot.options,indicators=opts.manual_indicators||[],fields=opts.constraint_fields;
  const [kind,setKind]=useState(''),[day,setDay]=useState(opts.today),[keyword,setKeyword]=useState(''),[loaded,setLoaded]=useState<any>(null),
    [form,setForm]=useState<Record<string,any>>({}),[review,setReview]=useState<any>(null),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const serial=useRef(0),manual=kind==='MANUAL_OBSERVATION_SET',spec=indicators.find(x=>x.code===keyword);
  const clear=()=>{serial.current++;setBusy(false);setReview(null);setConfirmed(false);setError('');};
  const update=(k:string,v:any)=>{clear();setForm(f=>({...f,[k]:v}));};
  useEffect(()=>{clear();setLoaded(null);},[snapshot.record_state.state_token,snapshot.captured_at]);
  async function load(e:React.FormEvent){
    e.preventDefault();const id=++serial.current;setBusy(true);setLoaded(null);setError('');setReview(null);setConfirmed(false);
    const target:Record<string,string>=manual?{kind:'INDICATOR_DATE',date:day,keyword}:{kind:'AS_OF_DATE',as_of_date:day};
    try{
      const result=await api('/api/v1/manage/target?'+new URLSearchParams(target));
      if(id!==serial.current)return;
      const value=result.value;
      if(manual){
        const row=value.rows[0],p=value.provenance||{};
        setForm({value:row?.value??'',memo:row?.memo||'',observation_date:p.observation_date||'',publication_at:evidenceTimeInput(p.publication_at),retrieved_at:evidenceTimeInput(p.retrieved_at),source_ref:p.source_ref||'',unknown_reason:p.unknown_reason||''});
      }else{
        const b=value.selected_constraints||value.effective_constraints;
        const initial=b?.found?b:fields?.defaults;
        const f:Record<string,any>={memo:initial?.memo||'',costs_configured:initial?.execution_costs.costs_configured===true};
        fields?.costs.forEach((x:any)=>f[x.code]=initial?.execution_costs[x.code]??'');
        fields?.risks.forEach((x:any)=>{f[x.code]=initial?.risk_policy[x.code]??'';f['mode_'+x.code]=initial?.risk_modes[x.code]||'UNSET';});
        setForm(f);
      }
      setLoaded(result);
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  async function preview(e:React.FormEvent){
    e.preventDefault();const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    try{
      const body=observationCommandBody(kind,form,loaded,fields);
      const request={command:kind,target:loaded.target,body,expected_state_token:loaded.record_state.state_token,expected_target_sha256:loaded.target_sha256};
      const p=await api('/api/v1/command-preview',{method:'POST',headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(request)});
      if(id===serial.current)setReview(p);
    }catch(e:any){if(id===serial.current){setError(e.message);if(['STALE_TARGET','STALE_RECORD_STATE','TARGET_NOT_FOUND'].includes(e.code))setLoaded(null);}}finally{if(id===serial.current)setBusy(false);}
  }
  // input-governance: allow-free-text — memo, source document reference and explanation of unknown evidence are narrative.
  const note=(k:string,label:string)=><Field label={label}><textarea maxLength={16000} value={form[k]||''} onChange={e=>update(k,e.target.value)}/></Field>;
  return <details className="panel observation-management" onToggle={e=>onOpen(e.currentTarget.open)}><summary>수동 관측값과 개인 비용·위험 제약</summary>
    <p>확인한 자료와 본인의 제약을 입력합니다. 미확인 근거는 그대로 남기며 자동 주문이나 전략 단계 승인을 만들지 않습니다.</p>
    <fieldset disabled={blocked||busy}><Field label="관리할 자료"><select value={kind} onChange={e=>{clear();setKind(e.target.value);setLoaded(null);setForm({});}}><option value="">입력 종류를 선택하세요</option>{(opts.command_types||[]).filter(o=>observationCodes.has(o.code)).map(o=><option key={o.code} value={o.code}>{o.label}</option>)}</select></Field>
      {kind&&<form className="tools" onSubmit={load}>{manual&&<Field label="수동 지표"><select required value={keyword} onChange={e=>{clear();setKeyword(e.target.value);setLoaded(null);}}><option value="">지표를 선택하세요</option>{indicators.map(i=><option key={i.code} value={i.code}>{i.label}</option>)}</select></Field>}<Field label={manual?'기록 기준일 · 기존 원장 날짜':'개인 제약 기준일'}><input type="date" max={opts.today} required value={day} onChange={e=>{clear();setDay(e.target.value);setLoaded(null);}}/></Field><button type="submit">현재 자료 조회</button></form>}
      {loaded&&<><section className="current-management-state"><h3>현재 저장 자료</h3>{manual?<EvidenceView value={loaded.value} indicators={indicators}/>:<><ConstraintsView value={loaded.value.selected_constraints} fields={fields}/><p className="caption">현재 유효한 최근 묶음: {loaded.value.effective_constraints?.as_of_date||'없음'}. 선택일에 저장값이 없으면 최근 묶음 또는 미확정 기본값을 참고로 표시합니다. 저장 전 다시 확인하세요.</p></>}<p className="caption">이 대상의 공통 API 변경 이력 {loaded.value.history_head[0]}건</p></section>
        {manual&&opts.manual_source_review?.indicators.includes(keyword)&&<ManualSourceReview key={keyword+day+snapshot.captured_at} keyword={keyword} today={day} maxBytes={opts.manual_source_review.max_text_bytes} onChange={clear} onApply={(result,request)=>{clear();setForm(f=>sourceCandidateForm(result,request,f));}}/>}
        <form onSubmit={preview}><div className="form-grid">{manual?<>
          <Field label={'관측 수치 · '+(spec?.unit||'')}><input type="number" step="any" required min={spec?.minimum} max={spec?.maximum} value={form.value??''} onChange={e=>update('value',e.target.value)}/></Field>
          <Field label="원천 관측일 · 미확인 시 비워두세요"><input type="date" max={day} value={form.observation_date||''} onChange={e=>update('observation_date',e.target.value)}/></Field>
          {(['publication_at','retrieved_at'] as const).map(k=><Field key={k} label={(k==='publication_at'?'원천 발표 시각':'자료 확보 시각')+' · 한국시간 · 미확인 시 공란'}><input type="datetime-local" step="any" value={form[k]||''} onChange={e=>update(k,e.target.value)}/></Field>)}
          {note('source_ref','원문 URL·문서 ID · 선택')}{note('unknown_reason','미확인 근거의 이유 · 미확인 항목이 있으면 필수')}
          <p className="caption">기록 기준일, 원천 관측일, 발표 시각과 확보 시각은 서로 다릅니다. 입력한 근거를 과거 공개 정보나 장기 연구 인증으로 취급하지 않습니다.</p>
        </>:<>
          <label className="checkbox"><input type="checkbox" checked={form.costs_configured===true} onChange={e=>update('costs_configured',e.target.checked)}/>증권사 비용 조건을 직접 확인했습니다</label>
          {fields?.costs.map((f:any)=><Field key={f.code} label={f.label}><input type="number" step="any" min={f.minimum} max={f.maximum} required value={form[f.code]??''} onChange={e=>update(f.code,e.target.value)}/></Field>)}
          {fields?.risks.map((f:any)=><React.Fragment key={f.code}><Field label={f.label+' · 방식'}><select required value={form['mode_'+f.code]||''} onChange={e=>update('mode_'+f.code,e.target.value)}><option value="">선택해주세요</option>{f.modes.map((m:Option)=><option key={m.code} value={m.code}>{m.label}</option>)}</select></Field><Field label={f.label+(f.code==='max_portfolio_mdd_pct'?' · 손실은 음수':' · 값')}><input type="number" step="any" min={f.minimum} max={f.maximum} required={f.modes.find((m:any)=>m.code===form['mode_'+f.code])?.requires_number===true} value={form[f.code]??''} onChange={e=>update(f.code,e.target.value)}/></Field></React.Fragment>)}
          <p className="caption">미정은 미정으로 보존합니다. 이 값은 개인 주문 비용·위험 예산의 입력이며 전략의 성과 수용 기준이나 자동 승격 승인이 아닙니다.</p>
        </>}{note('memo','근거·메모 · 선택')}</div><button type="submit">변경 전후 확인</button></form>
      </>}
    </fieldset>
    {busy&&<p role="status">자료 확인 중…</p>}{error&&<p className="error" role="alert">{error}</p>}
    {review&&<section className="review" aria-label="자료 저장 전 확인"><h2>변경 전후를 확인하세요</h2><div className="management-comparison">{[['변경 전',review.before],['변경 후',review.after]].map(([title,v]:any)=><div key={title}><h3>{title}</h3>{manual?<EvidenceView value={v} indicators={indicators}/>:<ConstraintsView value={title==='변경 전'?v.selected_constraints:v} fields={fields}/>}</div>)}</div><p>{review.notice}</p><label className="checkbox"><input type="checkbox" checked={confirmed} disabled={blocked||busy} onChange={e=>setConfirmed(e.target.checked)}/>변경 내용과 미확인 근거를 확인했습니다</label><button disabled={!confirmed||!enabled||blocked||busy||!snapshot.capability.command_receipts_available} onClick={async()=>{setBusy(true);try{await save(review.request);setLoaded(null);setReview(null);setConfirmed(false);}finally{setBusy(false);}}}>확인한 자료 저장</button></section>}
  </details>;
}
