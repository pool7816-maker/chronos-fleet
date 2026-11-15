import React,{useEffect,useRef,useState} from 'react';
import {api} from './record-client.mjs';
import {previewBrokerTrade} from './broker-trade-preview.mjs';
import {Field} from './FormField';
import type {Snapshot} from './types';

export const brokerTradeCodes=new Set(['BROKER_MERITZ_TRADE_IMPORT','BROKER_MERITZ_TRADE_REVISE','BROKER_MERITZ_TRADE_VOID',
  'BROKER_TOSS_TRADE_IMPORT','BROKER_TOSS_TRADE_REVISE','BROKER_TOSS_TRADE_VOID']);

export function BrokerTradeCommands({snapshot,enabled,blocked,save,mask}: {
  snapshot:Snapshot;enabled:boolean;blocked:boolean;save:(review:any)=>Promise<boolean>;mask:boolean;
}) {
  const [command,setCommand]=useState(''),[reviewId,setReviewId]=useState(''),[reason,setReason]=useState('');
  const [review,setReview]=useState<any>(null),[confirmed,setConfirmed]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [candidates,setCandidates]=useState<{code:string;label:string}[]>([]);
  const [catalogStatus,setCatalogStatus]=useState('');
  const serial=useRef(0);
  useEffect(()=>{serial.current++;setReview(null);setConfirmed(false);setBusy(false);},[snapshot.record_state.state_token]);
  useEffect(()=>()=>{serial.current++;},[]);
  function edit(change:()=>void) {serial.current++;change();setReview(null);setConfirmed(false);setError('');}
  async function preview(event:React.FormEvent) {
    event.preventDefault();const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    try {
      const draft={command,target:{kind:'NEW'},body:{review_id:reviewId.trim(),reason:reason.trim()},
        expected_state_token:snapshot.record_state.state_token,expected_target_sha256:null};
      const result=await previewBrokerTrade(api,draft);
      if(id===serial.current)setReview(result);
    }catch(error:any){if(id===serial.current)setError(error.message||'결제 근거를 확인하세요.');}
    finally{if(id===serial.current)setBusy(false);}
  }
  async function submit() {
    if(!review||!confirmed||blocked||busy||!enabled)return;
    setBusy(true);
    try {if(await save(review)){setReview(null);setConfirmed(false);}}
    finally {setBusy(false);}
  }
  async function loadCandidates() {
    const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    try {const result=await api(command.startsWith('BROKER_TOSS_')?'/api/v1/broker-toss-trade-reviews':'/api/v1/broker-trade-reviews');if(id===serial.current){setCandidates(result.items);setReviewId('');
      setCatalogStatus(result.status?'API 결제 연결과 원천 근거를 확인하지 못했습니다.':`최근 API 결제 확인 ${result.verified}건 · 총 원장 반영 ${result.recorded}건 · 추가 확인 ${result.rejected}건`);}}
    catch(error:any){if(id===serial.current){setCandidates([]);setError(error.message||'API 결제 근거를 확인하지 못했습니다.');}}
    finally{if(id===serial.current)setBusy(false);}
  }
  const source=review?.after.settlement;
  return <details className="panel"><summary>증권사 결제 매매 연결</summary>
    <p>메리츠는 실제 USD 예수금 변동·체결·RP를, 토스는 결제 완료 거래와 고유 주문번호·수수료를 대조합니다. 원화 기준이 없는 거래는 세금 계산에서 미확인으로 남습니다.</p>
    <button disabled={blocked||busy||!command} onClick={loadCandidates}>선택한 증권사 API 결제 후보 조회</button>
    {catalogStatus&&<p role="status">{catalogStatus}</p>}
    <form onSubmit={preview}><fieldset disabled={blocked||busy}><div className="form-grid">
      <Field label="증권사·처리 유형"><select required value={command} onChange={event=>edit(()=>{setCommand(event.target.value);setCandidates([]);setReviewId('');setCatalogStatus('');})}>
        <option value="">선택해주세요</option>{snapshot.options.command_types?.filter(option=>brokerTradeCodes.has(option.code)).map(option=><option key={option.code} value={option.code}>{option.label}</option>)}
      </select></Field>
      <Field label="API 결제 사건"><select required value={reviewId} onChange={event=>edit(()=>setReviewId(event.target.value))}>
        <option value="">선택해주세요</option>{candidates.map(item=><option key={item.code} value={item.code}>{item.label}</option>)}
      </select></Field>
      <Field label="기장·정정·취소 사유 메모"><textarea required maxLength={16000} value={reason} onChange={event=>edit(()=>setReason(event.target.value))}/></Field>
    </div><button type="submit">결제 근거 미리보기</button></fieldset></form>
    {error&&<p role="alert">{error}</p>}
    {source&&<section className="review"><dl>
      <div><dt>매매</dt><dd>{source.ticker} · {source.action==='BUY'?'매수':'매도'} · {source.quantity}주</dd></div>
      <div><dt>체결일 / 실제 결제일</dt><dd>{source.trade_day} / {source.settlement_day}</dd></div>
      <div><dt>결제 USD</dt><dd>{mask?'••••':source.net_cash_usd}</dd></div>
      <div><dt>수수료·세금 USD</dt><dd>{mask?'••••':source.fees_usd}</dd></div>
      <div><dt>원화 기준</dt><dd>미확인</dd></div>
    </dl><label className="checkbox"><input type="checkbox" checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/>실제 결제·연결 현금과 처리 유형을 확인했습니다</label>
    <button disabled={blocked||busy||!confirmed||!enabled} onClick={submit}>확인한 내용 한 번 저장</button></section>}
  </details>;
}
