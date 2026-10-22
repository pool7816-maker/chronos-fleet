export function notificationPresentation(value){
  if(!value||value.state==='UNAVAILABLE')return {message:'휴대폰 알림 연결 준비 중입니다.',details:[]};
  if(value.state==='STALE')return {message:'알림 작업의 최근 실행을 확인할 수 없습니다.',details:[]};
  if(value.state!=='OBSERVED'||!value.counts||typeof value.age_seconds!=='number'||value.age_seconds<0||value.age_seconds>180)
    return {message:'알림 기록의 형식·시각 확인이 필요합니다.',details:[]};
  const states=['WAITING','INFLIGHT','ACCEPTED','RETRY','REJECTED','UNKNOWN','ACKNOWLEDGED','FILTERED'];
  if(states.some(k=>!Number.isInteger(value.counts[k])||value.counts[k]<0))return {message:'알림 기록의 형식·시각 확인이 필요합니다.',details:[]};
  const c=value.counts;
  const details=[`전송 대기 ${c.WAITING+c.RETRY}건 · 서비스 접수 ${c.ACCEPTED}건`,
    `결과 불명 ${c.UNKNOWN+c.INFLIGHT}건 · 거절 ${c.REJECTED}건`];
  const hb=value.heartbeat?.status;
  details.push(hb==='ACCEPTED'?'외부 감시 신호 접수 기록 있음':hb==='FAILED'?'외부 감시 신호 전송 확인 실패':hb==='WITHHELD'?'상태 확인 부족으로 외부 정상 신호 보류':'PC 전원 차단용 외부 감시 미연결');
  return {message:c.UNKNOWN+c.INFLIGHT+c.REJECTED>0?'알림 전달 확인이 필요합니다.':'알림 작업의 최근 실행 기록입니다.',details};
}
