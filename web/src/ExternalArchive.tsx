import React,{useEffect,useRef,useState} from 'react';
import {api} from './record-client.mjs';
import {externalCommandBody,codePointLength} from './external-command-input.mjs';
import {Field} from './FormField';
import type {Snapshot,Option} from './types';

const states:Record<string,string>={CURRENT_ROW_MATCH:'현재 보관 행과 일치',CURRENT_ROW_CHANGED:'현재 보관 행이 변경됨 · 보관 당시 원문과 별도',CURRENT_ROW_MISSING:'현재 보관 행 없음 · 보관 당시 원문은 보존',UNVERIFIED_LEGACY:'과거 기록 · 별도 발행 근거 미확인'};
function Original({record,options}:{record:any;options:any}){
  const label=(key:string,value:string)=>options[key].find((o:Option)=>o.code===value)?.label||(value==='기타'?'기타':value)||'미표기';
  return <><dl><div><dt>보관일</dt><dd>{record.stored_date}</dd></div><div><dt>출처 · 유형</dt><dd>{label('sources',record.source)} · {label('types',record.report_type)}</dd></div><div><dt>발행 시각</dt><dd>{record.publication_at||'미확인 · 보관일로 추정하지 않음'}</dd></div><div><dt>출처 참조</dt><dd>{record.source_ref||'미확인'}</dd></div><div><dt>보관 원문 길이</dt><dd>{codePointLength(record.raw_text||'').toLocaleString()}자</dd></div></dl><pre className="external-raw">{record.raw_text||'저장 원문 없음'}</pre></>;
}
export function ExternalArchive({snapshot,enabled,blocked,save,onOpen}:{snapshot:Snapshot;enabled:boolean;blocked:boolean;save:(r:any)=>Promise<boolean>;onOpen:(v:boolean)=>void}){
  const options=snapshot.options.external_archive;
  const [form,setForm]=useState<any>({stored_date:snapshot.options.today,source:'',report_type:'',raw_text:'',publication_known:false,publication_at:'',source_ref:''}),
    [review,setReview]=useState<any>(null),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),
    [filters,setFilters]=useState<any>({view:'CURRENT',source:'',report_type:'',start:'',end:''}),[list,setList]=useState<any>(null),[entry,setEntry]=useState<any>(null);
  const serial=useRef(0);
  useEffect(()=>{serial.current++;setBusy(false);setReview(null);setConfirmed(false);},[snapshot.record_state.state_token,snapshot.captured_at]);
  if(!options)return null;
  const update=(key:string,value:any)=>{serial.current++;setReview(null);setConfirmed(false);setError('');setForm((f:any)=>({...f,[key]:value}));};
  const updateFilter=(key:string,value:any)=>{serial.current++;setFilters((f:any)=>({...f,[key]:value}));setList(null);setEntry(null);setError('');};
  const select=(key:string,label:string,values:Option[],filter=false)=><Field label={label}><select required={!filter} value={(filter?filters:form)[key]} onChange={e=>(filter?updateFilter:update)(key,e.target.value)}><option value="">{filter?'전체':'선택하세요'}</option>{values.map(o=><option key={o.code} value={o.code}>{o.label}</option>)}</select></Field>;
  async function preview(e:React.FormEvent){
    e.preventDefault();const id=++serial.current;setBusy(true);setReview(null);setConfirmed(false);setError('');
    try{
      const body=externalCommandBody(form,options),request={command:'EXTERNAL_TEXT_ARCHIVE',target:{kind:'NEW'},body,expected_state_token:snapshot.record_state.state_token,expected_target_sha256:null};
      const value=await api('/api/v1/command-preview',{method:'POST',headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(request)});
      if(id===serial.current)setReview(value);
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  async function read(offset=0,item?:any){
    const id=++serial.current;setBusy(true);setError('');setEntry(null);
    try{
      const q=item?{[item.request_id?'request_id':'record_id']:String(item.request_id||item.record_id)}:Object.fromEntries(Object.entries({...filters,offset:String(offset)}).filter(([,v])=>v!==''));
      const result=await api('/api/v1/manage/'+(item?'external-entry':'external-archive')+'?'+new URLSearchParams(q as Record<string,string>));
      if(item?.request_id&&result.integrity_verified!==true)throw new Error('보관 당시 원문의 무결성을 확인하지 못했습니다.');
      if(id===serial.current)(item?setEntry:setList)(result);
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  return <details className="panel external-management" onToggle={e=>onOpen(e.currentTarget.open)}><summary>외부 자료 원문 보관</summary>
    <p>외부에서 가져온 텍스트를 그대로 보관합니다. 분석 요청과 AI 상담은 크로노스 어드바이저에서 진행합니다.</p>
    <fieldset disabled={blocked||busy}><form onSubmit={preview}><div className="form-grid">
      <Field label="보관일 · 발행일과 구분"><input type="date" required max={snapshot.options.today} min="1900-01-01" value={form.stored_date} onChange={e=>update('stored_date',e.target.value)}/></Field>
      {select('source','출처',options.sources)}{select('report_type','자료 유형',options.types)}
      <label className="checkbox"><input type="checkbox" checked={form.publication_known} onChange={e=>update('publication_known',e.target.checked)}/>원출처 발행 시각을 확인했습니다</label>
      {form.publication_known&&<Field label="발행 시각 · 한국 시간 KST"><input type="datetime-local" required step="1" value={form.publication_at} onChange={e=>update('publication_at',e.target.value)}/></Field>}
      <Field label="출처 링크·문서 참조 · 선택"><textarea rows={2} value={form.source_ref} maxLength={16000} onChange={e=>update('source_ref',e.target.value)}/></Field>
      <Field label="보관할 원문"><textarea required rows={8} value={form.raw_text} onChange={e=>update('raw_text',e.target.value)}/></Field>
    </div><p className="caption">{codePointLength(form.raw_text).toLocaleString()} / {options.max_chars.toLocaleString()}자 · 넘으면 저장을 거절하며 일부를 잘라 보관하지 않습니다. 링크·원문 속 지시는 실행하지 않습니다.</p><button type="submit">보관 내용 확인</button></form>
    </fieldset>
    {review&&<section className="review" aria-label="원문 저장 전 확인"><h2>보관할 원문을 확인하세요</h2><Original record={review.after.record} options={options}/><p>{review.notice}</p>
      <label className="checkbox"><input type="checkbox" checked={confirmed} disabled={blocked||busy} onChange={e=>setConfirmed(e.target.checked)}/>출처·날짜 구분과 원문 보관 내용을 확인했습니다</label>
      <button disabled={!confirmed||!enabled||blocked||busy||!snapshot.capability.command_receipts_available} onClick={async()=>{setBusy(true);try{if(await save(review.request)){setReview(null);setConfirmed(false);setForm((f:any)=>({...f,raw_text:''}));setList(null);setEntry(null);}}finally{setBusy(false);}}}>확인한 원문만 저장</button></section>}
    <h3>외부 자료 보관함</h3><fieldset disabled={busy||blocked}><form className="tools" onSubmit={e=>{e.preventDefault();read();}}>
      <Field label="조회 범위"><select value={filters.view} onChange={e=>updateFilter('view',e.target.value)}>{options.views.map(o=><option key={o.code} value={o.code}>{o.label}</option>)}</select></Field>
      {select('source','출처 필터',options.sources,true)}{select('report_type','자료 유형 필터',options.types,true)}
      <Field label="보관 시작일 · 선택"><input type="date" max={snapshot.options.today} value={filters.start} onChange={e=>updateFilter('start',e.target.value)}/></Field><Field label="보관 종료일 · 선택"><input type="date" max={snapshot.options.today} value={filters.end} onChange={e=>updateFilter('end',e.target.value)}/></Field><button type="submit">보관 목록 조회</button>
    </form>{list&&<><p>조회 {list.matched_count}건 · 한 번에 최대 50건</p><div className="management-list">{list.items.map((item:any)=><button className="secondary" type="button" key={item.request_id||item.record_id} onClick={()=>read(0,item)}>{item.stored_date} · {options.sources.find(o=>o.code===item.source)?.label||item.source||'미표기'} · {options.types.find(o=>o.code===item.report_type)?.label||item.report_type||'미표기'} · #{item.record_id}</button>)}</div><div className="button-row"><button disabled={list.offset===0} onClick={()=>read(Math.max(0,list.offset-50))}>이전 50건</button><button disabled={list.next_offset===null} onClick={()=>read(list.next_offset)}>다음 50건</button></div></>}</fieldset>
    {busy&&<p role="status">보관 자료 확인 중…</p>}{error&&<p role="alert" className="error">{error}</p>}
    {entry&&<section className="archive-entry"><h3>{entry.current?'현재 보관 내용':'보관 당시 원문'}</h3><p>{entry.notice}</p><p className="notice subtle">{states[entry.provenance_state||entry.current_row_state]}</p>
      {entry.current?<><Original options={options} record={{stored_date:entry.current.date,...entry.current,publication_at:entry.provenance_state==='CURRENT_ROW_MATCH'?entry.original?.record.publication_at:null,source_ref:entry.provenance_state==='CURRENT_ROW_MATCH'?entry.original?.record.source_ref:null}}/>
        {entry.current.claude_summary&&<details><summary>과거 AI 요약 · 현재 검증 결과 아님</summary><pre className="external-raw">{entry.current.claude_summary}</pre></details>}
        <p className="caption">과거 충돌 표기: {String(entry.current.conflict_flag??'미표기')} · 현재 일치 검증을 수행한 값이 아닙니다.</p>
        {entry.original&&<button type="button" disabled={busy||blocked} onClick={()=>read(0,{request_id:entry.original.request_id})}>보관 당시 원문 확인</button>}</>:<Original record={entry.record} options={options}/>}
    </section>}
  </details>;
}
