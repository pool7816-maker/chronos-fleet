import React,{useEffect,useState} from 'react';
import {api} from './record-client.mjs';
import {monitorPresentation} from './monitor-status.mjs';
import {notificationPresentation} from './notification-status.mjs';

export function OperationsMonitor(){
  const [value,setValue]=useState<any>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
  async function read(signal?:AbortSignal){
    setBusy(true);setError('');
    try{const result=await api('/api/v1/operations',{signal});if(!signal?.aborted)setValue(result);}
    catch(e:any){if(!signal?.aborted){setValue(null);setError(e.status===404?'정기 감시 연결 준비 중입니다.':'정기 감시 결과를 읽지 못했습니다. 현재 서버·연결 상태를 확인하세요.');}}
    finally{if(!signal?.aborted)setBusy(false);}
  }
  useEffect(()=>{const controller=new AbortController();read(controller.signal);return()=>controller.abort();},[]);
  const view=monitorPresentation(value);
  const notifications=notificationPresentation(value?.notifications);
  return <section className="panel operations-monitor"><h2>서버 기동·정기 감시</h2><p className={'notice '+(view.ok?'ok':'subtle')}>{view.message}</p>
    {value?.observed_at&&<p className="caption">마지막 감시 {new Date(value.observed_at).toLocaleString('ko-KR')} · {value.age_seconds}초 전</p>}
    {view.items.map((item:any)=><article className="finding" key={item.code}><strong>{item.severity==='critical'?'확인 필요 · ':''}{item.label}</strong></article>)}
    <p>{view.mode}</p>{value?.pending_count>0&&<p>일시 오류 여부를 다음 정기 관측에서 재확인 중입니다.</p>}
    <h3>휴대폰 장애 알림</h3><p>{notifications.message}</p>{notifications.details.map((detail:string)=><p className="caption" key={detail}>{detail}</p>)}
    <p className="caption">서비스 접수는 휴대폰 수신·읽음 확인이 아닙니다. 결과 불명 알림은 자동으로 다시 보내지 않습니다.</p>
    <p className="caption">조회 서버 응답과 DB·시장 자료 신선도는 별도입니다. 이 화면은 로그아웃·재부팅, 휴대폰 알림, 손실 5분·복구 1시간의 인증이 아닙니다.</p>
    <button type="button" disabled={busy} onClick={()=>read()}>최근 감시 결과 다시 읽기</button>{busy&&<p role="status">감시 기록 읽는 중…</p>}{error&&<p role="alert" className="error">{error}</p>}
  </section>;
}
