import React,{useEffect,useState} from 'react';
import {api} from './record-client.mjs';

export function BrokerSyncStatus({connected,refreshKey}:{connected:boolean;refreshKey:string}) {
  const [value,setValue]=useState<any>(null),[error,setError]=useState(false);
  useEffect(()=>{
    setValue(null);setError(false);if(!connected)return;
    const controller=new AbortController();
    api('/api/v1/broker-sync-status',{signal:controller.signal})
      .then(r=>{if(!controller.signal.aborted)setValue(r);})
      .catch(()=>{if(!controller.signal.aborted)setError(true);});
    return()=>controller.abort();
  },[connected,refreshKey]);
  return <details className="panel"><summary>자동 동기화 범위와 처리 상태</summary>
    {!connected||error?<p>동기화 처리 상태를 확인하지 못했습니다.</p>:!value?<p>상태 확인 중입니다.</p>:
      value.status==='UNAVAILABLE'?<p>검증된 증권사 자료가 없습니다.</p>:<>
      <p>매일 10:20 KST · 부팅 3분 뒤 수집 · 화면은 30초마다 변경 확인</p>
      <p>{value.scope}</p><p>{value.accounting_note}</p>
      <p>{value.cash_basis_note}</p>
      <p>보유·잔액 {value.snapshot_label} · {value.history_through}까지 종료일 검증</p>
      <p>{value.current_day.current?'당일 관측 포함':'당일 내역 전체는 아직 미확인'}</p>
      <p>{value.ledger_label}</p>
      <p className="caption">아래 행 수는 보관한 원천 관측입니다. 독립적인 금융 거래 건수와 다릅니다.</p>
      <div className="records-list">{value.types.map((row:any)=><article key={row.provider+row.kind}>
        <strong>{row.provider_label} · {row.label}</strong>
        <p>보관 관측 {row.source_rows}행 · {row.mode_label}</p>
      </article>)}</div>
    </>}
  </details>;
}
