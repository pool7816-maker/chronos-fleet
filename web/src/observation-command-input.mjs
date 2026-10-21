function numeric(value,required=true){
  if(value==null||value===''){if(required)throw new Error('필수 숫자를 입력하세요.');return null;}
  const n=Number(value);if(typeof value==='boolean'||!Number.isFinite(n))throw new Error('유한한 숫자를 입력하세요.');return n;
}
export function localEvidenceTime(value){
  if(!value)return null;
  if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?$/.test(value))throw new Error('발표·확보 시각을 확인하세요.');
  return value+'+09:00';
}
export function evidenceTimeInput(value){
  return value?new Date(new Date(value).getTime()+9*3600000).toISOString().replace(/Z$/,''):'';
}
export function observationCommandBody(kind,form,loaded,fields){
  if(!loaded)throw new Error('먼저 대상 자료를 조회하세요.');
  if(kind==='MANUAL_OBSERVATION_SET'){
    const provenance={observation_date:form.observation_date||null,publication_at:localEvidenceTime(form.publication_at),
      retrieved_at:localEvidenceTime(form.retrieved_at),source_ref:form.source_ref?.trim()||null,unknown_reason:form.unknown_reason?.trim()||null};
    if(Object.entries(provenance).some(([k,v])=>k!=='unknown_reason'&&v===null)&&!provenance.unknown_reason)throw new Error('미확인 근거의 이유를 남겨주세요.');
    return {date:loaded.target.date,keyword:loaded.target.keyword,value:numeric(form.value),provenance,memo:form.memo||''};
  }
  if(kind!=='USER_CONSTRAINTS_SET')throw new Error('입력 종류를 선택하세요.');
  const execution_costs={costs_configured:form.costs_configured===true};
  for(const f of fields.costs)execution_costs[f.code]=numeric(form[f.code]);
  const risk_policy={observation_only:true},risk_modes={};
  for(const f of fields.risks){
    const mode=form['mode_'+f.code];
    if(!f.modes.some(m=>m.code===mode))throw new Error(f.label+' 방식을 선택하세요.');
    const spec=f.modes.find(m=>m.code===mode);
    risk_modes[f.code]=mode;
    risk_policy[f.code]=numeric(form[f.code],spec.requires_number===true);
    if(risk_policy[f.code]===null&&spec.empty_value!=null)risk_policy[f.code]=spec.empty_value;
  }
  return {as_of_date:loaded.target.as_of_date,execution_costs,risk_policy,risk_modes,memo:form.memo||''};
}
