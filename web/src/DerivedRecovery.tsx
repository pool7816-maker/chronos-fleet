import React,{useRef,useState} from 'react';
import {EffectClient} from './effect-client.mjs';
import {Field} from './FormField';
export function DerivedRecovery({snapshot,enabled,blocked,refreshed}:any){
  const client=useRef(new EffectClient());
  const [source,setSource]=useState(''),[loaded,setLoaded]=useState<any>(null),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[pending,setPending]=useState<any>(client.current.pending);
  async function inspect(){setBusy(true);setLoaded(null);setConfirmed(false);setMessage('');try{setLoaded(await client.current.inspect(source));}catch(e:any){setMessage(e.message);}finally{setBusy(false);}}
  async function act(check=false){if(busy)return;setBusy(true);setMessage('');try{
    const result=check?await client.current.check():pending?await client.current.retry():await client.current.start(source,snapshot.record_state.state_token,loaded.effect.effect_token);
    setMessage(result.refresh.status==='complete'?'계산 갱신 완료를 확인했습니다.':'원래 기록은 유지됐습니다. 계산 갱신은 미완료 상태이며 최신 자료를 확인하세요.');
    setLoaded(null);setConfirmed(false);await refreshed();
  }catch(e:any){
    if(['STALE_RECORD_STATE','STALE_EFFECT_STATE','REFRESH_NOT_REQUIRED','INVALID_COMMAND','RECEIPT_NOT_FOUND','OPTIONAL_MIGRATION_REQUIRED'].includes(e.code)){
      client.current.clearRejected();setLoaded(null);setConfirmed(false);await refreshed();
    }
    setMessage(e.message||'계산 재개 결과를 확인하지 못했습니다. 같은 요청으로 확인하세요.');
  }finally{setBusy(false);setPending(client.current.pending);}}
  return <details className="panel derived-recovery"><summary>저장된 기록의 계산 갱신 복구</summary>
    <p>거래·현금 사실을 다시 저장하지 않고 현재 원장으로 포트폴리오·정책 계산만 갱신합니다. 거래·현금·판단 및 공통 명령의 저장 확인서로 조회할 수 있습니다.</p>
    {pending?<><p>미확인 계산 요청이 있습니다. 같은 요청으로 처리 여부를 확인하세요.</p><code>{pending.source_id}</code><button disabled={busy||blocked} onClick={()=>act(true)}>계산 요청 처리 여부 확인</button><button disabled={busy||blocked||!enabled} onClick={()=>act()}>같은 계산 요청 재시도</button></>:<>
      <div className="form-grid">{/* input-governance: allow-free-text -- Original receipt UUID is an external identifier, not a classification. */}<Field label="저장 확인서 ID"><input value={source} maxLength={36} disabled={busy||blocked} onChange={e=>{setSource(e.target.value);setLoaded(null);setConfirmed(false);}}/></Field></div>
      <button type="button" disabled={busy||blocked||!source} onClick={inspect}>기록·계산 상태 조회</button>
      {loaded&&<><p>원래 기록 저장 확인 · {snapshot.options.command_types.find((o:any)=>o.code===loaded.receipt.command)?.label||'저장 기록'} · {new Date(loaded.receipt.recorded_at).toLocaleString('ko-KR')}</p><p>{loaded.effect.status==='complete'?'남은 계산 갱신이 없습니다.':loaded.effect.reason==='ORIGINAL_REFRESH_NOT_RECORDED'?'과거 계산 갱신 결과가 보관되지 않아 완료 여부는 미확인입니다.':'계산 갱신이 완료되지 않았습니다.'}</p>
      {loaded.effect.status!=='complete'&&<><label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>현재 원장을 기준으로 계산만 다시 실행합니다</label><button disabled={busy||blocked||!enabled||!confirmed||!!client.current.storageFailure} onClick={()=>act()}>확인한 계산 갱신 실행</button></>}</>}
    </>}{busy&&<p role="status">계산 처리 상태 확인 중…</p>}{message&&<p role="status">{message}</p>}
    {client.current.storageFailure&&<p role="alert">브라우저 세션 보관 상태를 확인할 수 없어 계산 요청을 보류합니다.</p>}
  </details>;
}
