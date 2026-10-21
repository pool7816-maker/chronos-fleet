export function decisionCommandBody(kind,form,loaded,candidates=[]){
  const event=loaded.value,event_id=event.event_id;
  if(kind==='DECISION_TRADE_LINK'){
    if(!['LINK','UNLINK'].includes(form.operation)||!/^\d+$/.test(String(form.trade_id||'')))throw Error('처리 종류와 실제 거래를 선택하세요.');
    const trade_id=Number(form.trade_id),previous=[...event.trade_link_history].reverse().find(r=>r.trade_id===trade_id);
    const body={event_id,trade_id,operation:form.operation,expected_link_id:previous?.id??null,memo:form.memo||''};
    if(form.operation==='LINK'){
      const trade=candidates.find(r=>r.id===trade_id);
      if(!trade)throw Error('조회한 자산 거래를 선택하세요.');
      body.expected_trade_sha256=trade.sha256;
    }else if(!body.memo.trim())throw Error('연결 해제 이유를 입력하세요.');
    return body;
  }
  if(!form.process_grade||!form.outcome_grade||!form.metric)throw Error('과정·결과 평가와 참고 정량값 여부를 선택하세요.');
  const measured=form.metric!=='NONE';
  if(measured&&(String(form.metric_value??'').trim()===''||!Number.isFinite(Number(form.metric_value))))throw Error('참고 측정값을 확인하세요.');
  return {event_id,review_date:form.review_date,process_grade:form.process_grade,outcome_grade:form.outcome_grade,
    process_note:form.process_note||'',outcome_note:form.outcome_note||'',metric:form.metric,
    metric_value:measured?Number(form.metric_value):null,measurement_start:measured?form.measurement_start:null,
    measurement_end:measured?form.measurement_end:null,source_ref:measured?form.source_ref||'':'',
    expected_review_id:event.latest_review?.id??null,expected_links_sha256:loaded.active_links_sha256};
}
