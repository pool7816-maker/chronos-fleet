import React, {useEffect, useState} from 'react';
import {api} from './record-client.mjs';

type ActivityRow = Record<
  '기준일'|'증권사'|'유형'|'종목'|'방향'|'수량'|'체결 단가'|'통화'|
  '보고 금액'|'보고 순액'|'보고 원화액'|'환전 환율'|'원천'|'일자 기준'|'대조 상태', string>;
type Activity = {
  rows: ActivityRow[];
  matched_count: number;
  through: string|null;
  published_at: string|null;
  current: boolean;
};

const amountFields = ['체결 단가','보고 금액','보고 순액','보고 원화액','환전 환율'] as const;

export function BrokerActivity({connected, refreshKey, mask}: {
  connected: boolean;
  refreshKey: string;
  mask: boolean;
}) {
  const [activity, setActivity] = useState<Activity|null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    setActivity(null);
    setError(false);
    if (!connected) return;
    const controller = new AbortController();
    api('/api/v1/broker-activity',{signal:controller.signal})
      .then(result => { if (!controller.signal.aborted) setActivity(result); })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [connected, refreshKey]);

  return <section className="panel" aria-labelledby="broker-activity-title">
    <h2 id="broker-activity-title">최근 증권사 거래·현금 내역</h2>
    {!connected || error ? <p role="status">증권사 거래 자료를 확인하지 못했습니다.</p> :
      activity === null ? <p role="status">증권사 거래 자료를 확인 중입니다.</p> : <>
        {activity.through && <p className="caption">
          {activity.through}까지 조회
          {activity.published_at && ' · 갱신 ' + new Date(activity.published_at).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})}
          {!activity.current && ' · 마지막 검증분'}
          {' · 최근 ' + activity.rows.length + '행 / 전체 ' + activity.matched_count + '행'}
        </p>}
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
              <p>{row['원천']} · {row['일자 기준']} · {row['대조 상태']}</p>
            </article>;
          })}
        </div> : <p>표시할 증권사 거래 내역이 없습니다.</p>}
      </>}
  </section>;
}
