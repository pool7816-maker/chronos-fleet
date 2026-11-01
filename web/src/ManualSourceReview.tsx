import React,{useRef,useState} from 'react';
import {api} from './record-client.mjs';
import {sourcePreviewBody,sourceCandidateForm} from './manual-source-input.mjs';
import {Field} from './FormField';

export function ManualSourceReview({keyword,today,maxBytes,onChange,onApply}:{keyword:string;today:string;maxBytes:number;onChange:()=>void;onApply:(result:any,request:any)=>void}){
  const [text,setText]=useState(''),[month,setMonth]=useState(''),[result,setResult]=useState<any>(null),
    [request,setRequest]=useState<any>(null),[checked,setChecked]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const serial=useRef(0);
  function invalidate(){serial.current++;setResult(null);setRequest(null);setChecked(false);setError('');setBusy(false);onChange();}
  async function analyze(e:React.FormEvent){
    e.preventDefault();invalidate();const id=serial.current;setBusy(true);
    try{
      const body=await sourcePreviewBody(keyword,text,month,maxBytes);
      if(id!==serial.current)return;
      const review=await api('/api/v1/manual-source-preview',{method:'POST',headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(body)});
      if(id===serial.current){setResult(review);setRequest(body);}
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  // input-governance: allow-free-text — a user-selected source excerpt is narrative evidence.
  return <details className="panel source-review"><summary>원문에서 수치 가져오기</summary>
    <p>사용할 수 있는 원문의 대상월과 현재값 주변 문장만 붙여 넣으세요. 개인 서버에서 분석하며 외부 서비스로 보내지 않습니다.</p>
    <form onSubmit={analyze}>
      <Field label="원문 대상월"><input type="month" required max={today.slice(0,7)} value={month} onChange={e=>{invalidate();setMonth(e.target.value);}}/></Field>
      <Field label="대상월·현재값 주변 원문"><textarea required maxLength={maxBytes} value={text} onChange={e=>{invalidate();setText(e.target.value);}}/></Field>
      <button disabled={busy} type="submit">원문 수치 확인</button>
    </form>
    {busy&&<p role="status">원문 확인 중…</p>}{error&&<p role="alert" className="error">{error}</p>}
    {result&&<section aria-label="원문 수치 후보"><p>{result.message}</p>{result.candidate&&<>
      <dl><div><dt>대상월</dt><dd>{result.candidate.observation_month}</dd></div><div><dt>수치 후보</dt><dd>{result.candidate.value} {result.candidate.unit}</dd></div></dl>
      <blockquote className="source-excerpt">{result.candidate.evidence_text}</blockquote>
      <p className="caption">원천 진위와 발표·확보 시각은 미인증입니다. 월간 대상기간을 정확한 관측일로 바꾸지 않습니다.</p>
      <label className="checkbox"><input type="checkbox" checked={checked} onChange={e=>setChecked(e.target.checked)}/>원문의 대상월·현재값·단위를 확인했습니다</label>
      <button type="button" disabled={!checked||busy} onClick={()=>{try{sourceCandidateForm(result,request,{});onApply(result,request);setChecked(false);}catch(e:any){setError(e.message);}}}>확인한 후보를 입력란에 적용</button>
      <p className="caption">입력란 적용 후 기존 변경 전후 확인과 저장 확인을 거칩니다.</p>
    </>}</section>}
  </details>;
}
