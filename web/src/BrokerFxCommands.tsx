import React,{useEffect,useRef,useState} from 'react';
import {api} from './record-client.mjs';
import {previewBrokerTrade as previewBrokerRecord} from './broker-trade-preview.mjs';
import {Field} from './FormField';
import type {Snapshot} from './types';

export const brokerFxCodes=new Set(['BROKER_FX_DAY_IMPORT','BROKER_FX_DAY_REVISE']);

export function BrokerFxCommands({snapshot,enabled,blocked,save,mask}: {
  snapshot:Snapshot;enabled:boolean;blocked:boolean;save:(review:any)=>Promise<boolean>;mask:boolean;
}) {
  const [provider,setProvider]=useState(''),[command,setCommand]=useState(''),[reviewId,setReviewId]=useState(''),[reason,setReason]=useState('');
  const [catalog,setCatalog]=useState<any>(null),[journal,setJournal]=useState<any[]>([]),[review,setReview]=useState<any>(null);
  const [confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const serial=useRef(0);
  function edit(change:()=>void){serial.current++;change();setReview(null);setConfirmed(false);setError('');}
  useEffect(()=>{serial.current++;setReview(null);setConfirmed(false);setBusy(false);},[snapshot.record_state.state_token]);
  useEffect(()=>()=>{serial.current++;},[]);
  async function loadData(){
    const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    try{
      const [c,j]=await Promise.all([api('/api/v1/broker-fx-reviews'),api('/api/v1/broker-fx-ledger')]);
      if(id===serial.current){setCatalog(c);setJournal(j.items||[]);setReviewId('');}
    }catch(e:any){if(id===serial.current)setError(e.message||'환전 근거를 확인하지 못했습니다.');}
    finally{if(id===serial.current)setBusy(false);}
  }
  async function preview(event:React.FormEvent){
    event.preventDefault();const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    try{
      const draft={command,target:{kind:'NEW'},body:{review_id:reviewId,reason:reason.trim()},
        expected_state_token:snapshot.record_state.state_token,expected_target_sha256:null};
      const result=await previewBrokerRecord(api,draft);
      if(id===serial.current)setReview(result);
    }catch(e:any){if(id===serial.current)setError(e.message||'환전 원문과 기록 유형을 확인하세요.');}
    finally{if(id===serial.current)setBusy(false);}
  }
  async function submit(){
    if(!review||!confirmed||blocked||busy||!enabled)return;
    setBusy(true);
    try{if(await save(review)){setReview(null);setConfirmed(false);await loadData();}}
    finally{setBusy(false);}
  }
  const candidates=(catalog?.items||[]).filter((x:any)=>x.provider===provider&&x.command===command);
  const amount=(value:string)=>mask?'••••':value;
  const totals=review?.after.totals;
  return <details className="panel"><summary>환전 통화별 정산 원장</summary>
    <p>원화·달러로 보고된 정산 이동을 보관합니다. 현재 잔액은 증권사 잔고 화면에서 확인하며, 주식의 원화 원가 배정은 별도 확인이 필요합니다.</p>
    <button disabled={blocked||busy} onClick={loadData}>환전 근거·기록 조회</button>
    {catalog&&<p role="status">{catalog.status==='NOT_ENABLED'?'환전 자동 연결 설정 전입니다.':catalog.status?'환전 원천 연결을 확인하세요.':
      `기장 후보 ${catalog.verified}일 · 기존 기록 확인 ${catalog.recorded}일 · 추가 확인 ${catalog.rejected}일`}</p>}
    <form onSubmit={preview}><fieldset disabled={blocked||busy}><div className="form-grid">
      <Field label="증권사"><select required value={provider} onChange={e=>edit(()=>{setProvider(e.target.value);setReviewId('');})}>
        <option value="">선택해주세요</option>{Object.entries(catalog?.providers||{}).map(([code,label])=><option key={code} value={code}>{String(label)}</option>)}
      </select></Field>
      <Field label="환전 기록 유형"><select required value={command} onChange={e=>edit(()=>{setCommand(e.target.value);setReviewId('');})}>
        <option value="">선택해주세요</option>{snapshot.options.command_types?.filter(x=>brokerFxCodes.has(x.code)).map(x=><option key={x.code} value={x.code}>{x.label}</option>)}
      </select></Field>
      <Field label="보고된 환전 일자"><select required value={reviewId} onChange={e=>edit(()=>setReviewId(e.target.value))}>
        <option value="">선택해주세요</option>{candidates.map((x:any)=><option key={x.code} value={x.code}>{x.label}</option>)}
      </select></Field>
      <Field label="기장·정정 사유 메모"><textarea required maxLength={16000} value={reason} onChange={e=>edit(()=>setReason(e.target.value))}/></Field>
    </div><button disabled={!provider||!command||!reviewId||!reason.trim()} type="submit">환전 정산 미리보기</button></fieldset></form>
    {error&&<p role="alert" className="error">{error}</p>}
    {review&&totals&&<section className="review"><h3>{review.after.source.cash_day} 환전 정산</h3><p>{review.after.pairing_label}</p><dl>
      {Object.entries(totals).map(([currency,t]:[string,any])=><div key={currency}><dt>{currency} 유입 / 유출 / 순이동</dt><dd>{amount(t.in)} / {amount(t.out)} / {amount(t.net)}</dd></div>)}
    </dl><label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>통화·금액·기록 유형을 확인했습니다</label>
      <button disabled={blocked||busy||!confirmed||!enabled} onClick={submit}>확인한 내용 한 번 저장</button></section>}
    {journal.length>0&&<div className="records-list"><p>최근 환전 정산 기록 {journal.length}일</p>{journal.map((x:any)=><article key={x.provider+':'+x.day}>
      <strong>{catalog?.providers?.[x.provider]||x.provider} · {x.day}</strong><p>{x.pairing_label}</p>
      <span>KRW 순이동 {amount(x.totals.KRW.net)} · USD 순이동 {amount(x.totals.USD.net)}</span>
    </article>)}</div>}
  </details>;
}
