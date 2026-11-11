import React, {useEffect, useState} from 'react';
import {api} from './record-client.mjs';

type ActivityRow = Record<
  '기준일'|'증권사'|'유형'|'종목'|'방향'|'수량'|'체결 단가'|'통화'|
  '보고 금액'|'보고 순액'|'보고 원화액'|'환전 환율'|'원천'|'일자 기준'|'자료 상태', string>;
type Activity = {
  rows: ActivityRow[];
  matched_count: number;
  through: string|null;
  published_at: string|null;
  current: boolean;
  page:number; pages:number;
  intraday?:{current:boolean;day?:string};
  options?:{providers:{code:string;label:string}[];kinds:{code:string;label:string}[]};
};

const amountFields = ['체결 단가','보고 금액','보고 순액','보고 원화액','환전 환율'] as const;

export function BrokerActivity({connected, refreshKey, mask}: {
  connected: boolean;
  refreshKey: string;
  mask: boolean;
}) {
  const [activity, setActivity] = useState<Activity|null>(null);
  const [error, setError] = useState(false);
  const [options,setOptions]=useState<Activity['options']>();
  const [provider,setProvider]=useState('ALL'),[kind,setKind]=useState('ALL');
  const [from,setFrom]=useState(''),[to,setTo]=useState(''),[page,setPage]=useState(1);
  useEffect(() => {
    setActivity(null);
    setError(false);
    if (!connected) return;
    const controller = new AbortController();
    const params=new URLSearchParams({provider,kind,page:String(page)});
    if(from)params.set('from',from);if(to)params.set('to',to);
    api('/api/v1/broker-activity?'+params,{signal:controller.signal})
      .then(result => { if (!controller.signal.aborted) {setActivity(result);if(result.options)setOptions(result.options);} })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [connected, refreshKey,provider,kind,from,to,page]);

  return <section className="panel" aria-labelledby="broker-activity-title">
    <h2 id="broker-activity-title">최근 증권사 거래·현금 내역</h2>
    <div className="form-grid">
      <label>증권사<select value={provider} onChange={e=>{setProvider(e.target.value);setPage(1);}}>
        {(options?.providers??[{code:'ALL',label:'전체'}]).map(o=><option key={o.code} value={o.code}>{o.label}</option>)}
      </select></label>
      <label>거래 유형<select value={kind} onChange={e=>{setKind(e.target.value);setPage(1);}}>
        {(options?.kinds??[{code:'ALL',label:'전체'}]).map(o=><option key={o.code} value={o.code}>{o.label}</option>)}
      </select></label>
      <label>시작일<input type="date" value={from} onChange={e=>{setFrom(e.target.value);setPage(1);}}/></label>
      <label>종료일<input type="date" value={to} onChange={e=>{setTo(e.target.value);setPage(1);}}/></label>
    </div>
    {!connected || error ? <p role="status">증권사 거래 자료를 확인하지 못했습니다.</p> :
      activity === null ? <p role="status">증권사 거래 자료를 확인 중입니다.</p> : <>
        {activity.through && <p className="caption">
          {activity.through}까지 조회
          {activity.published_at && ' · 갱신 ' + new Date(activity.published_at).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})}
          {!activity.current && ' · 마지막 검증분'}
          {' · 이번 페이지 ' + activity.rows.length + '행 / 선택한 범위 ' + activity.matched_count + '행'}
        </p>}
        <p className="caption">{activity.intraday?.current?
          `${activity.intraday.day} 당일 관측 포함 · 당일 내역은 이후 변경될 수 있습니다.`:
          '당일 내역 전체는 미확인입니다. 전날까지의 검증 범위와 구분해서 보세요.'}</p>
        {activity.rows.length ? <div className="records-list broker-activity-list" tabIndex={0} aria-label="최근 증권사 관측 목록">
          {activity.rows.map((row,index) => {
            const amounts = amountFields.filter(label=>row[label]!=='미확인').map(label =>
              label + ' ' + (mask ? '••••' : row[label]));
            return <article key={index}>
              <div>
                <strong>{[row['증권사'],row['유형'],row['종목']].filter(value=>value!=='—').join(' · ')}</strong>
                <small>{row['기준일']}</small>
              </div>
              <p>{[row['방향'],row['수량']==='—' ? '—' : '수량 ' + row['수량'],row['통화']].filter(value=>value!=='—').join(' · ')}</p>
              {amounts.length > 0 && <p>{amounts.join(' · ')}</p>}
              <p>{row['원천']} · {row['일자 기준']} · {row['자료 상태']}</p>
            </article>;
          })}
        </div> : <p>표시할 증권사 거래 내역이 없습니다.</p>}
        {(activity.pages??1)>1&&<div className="chips">
          <button disabled={activity.page<=1} onClick={()=>setPage(activity.page-1)}>이전</button>
          <span>{activity.page} / {activity.pages} 페이지</span>
          <button disabled={activity.page>=activity.pages} onClick={()=>setPage(activity.page+1)}>다음</button>
        </div>}
      </>}
  </section>;
}
