const messages={UNAVAILABLE:'정기 감시 연결 대기',STALE:'감시 결과가 오래됐습니다. 정상으로 판단하지 않습니다.',INVALID:'감시 기록 확인 필요',ACTION_REQUIRED:'서버 운영 상태 확인 필요',ATTENTION:'운영 준비·연결 확인 필요',OBSERVED_OK:'최근 감시 항목에서 추가 문제 없음'};
const modes={UNVERIFIED:'Windows 기동 설정 미확인',LOGIN_DEPENDENT_OR_INCOMPLETE:'로그인 의존 또는 무인 예약 준비 미완료',SCHEDULED_NOT_CERTIFIED:'무인 예약 확인 · 실제 로그아웃·재부팅 검증은 별도'};
export function monitorPresentation(value){
  if(!value||!Object.hasOwn(messages,value.state))return {ok:false,message:'감시 결과 확인 대기',items:[],mode:''};
  const fresh=Number.isFinite(value.age_seconds)&&value.age_seconds>=0&&value.age_seconds<=180;
  if(['ACTION_REQUIRED','ATTENTION','OBSERVED_OK'].includes(value.state)&&(!fresh||!Array.isArray(value.issues)||!value.observed_at))return {ok:false,message:messages.STALE,items:[],mode:''};
  if(value.state==='OBSERVED_OK'&&(value.issues.length!==0||value.pending_count!==0))return {ok:false,message:messages.INVALID,items:[],mode:''};
  return {ok:value.state==='OBSERVED_OK',message:messages[value.state],items:value.issues||[],mode:modes[value.startup_mode]||''};
}
