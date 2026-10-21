export function periodTarget(kind,periodType,anchor){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(anchor))throw new Error('해당 기간의 날짜를 선택하세요.');
  const d=new Date(anchor+'T00:00:00Z');
  if(!Number.isFinite(d.getTime())||d.toISOString().slice(0,10)!==anchor)throw new Error('유효한 날짜를 선택하세요.');
  let key;
  if(periodType==='weekly'){
    const thursday=new Date(d);thursday.setUTCDate(d.getUTCDate()+4-(d.getUTCDay()||7));
    const year=thursday.getUTCFullYear(),first=new Date(Date.UTC(year,0,1));
    const week=Math.ceil((((thursday-first)/86400000)+1)/7);
    key=year+'-W'+String(week).padStart(2,'0');
  }else if(periodType==='monthly')key=anchor.slice(0,7);
  else if(periodType==='quarterly')key=anchor.slice(0,4)+'-Q'+(Math.floor(d.getUTCMonth()/3)+1);
  else if(periodType==='yearly')key=anchor.slice(0,4);
  else throw new Error('주·월·분기·연 기간을 선택하세요.');
  return {kind:kind==='COMMANDER_NOTE_SET'?'PERIOD_NOTE':'PERIOD',period_type:periodType,period_key:key};
}
export function periodCommandBody(kind,form,loaded){
  if(!loaded)throw new Error('먼저 결산 자료를 조회하세요.');
  const {period_type,period_key}=loaded.target,body={period_type,period_key};
  if(kind==='COMMANDER_NOTE_SET'){
    if(typeof form.note!=='string'||form.note.length>16000)throw new Error('사용자 메모는 16,000자 이내로 입력하세요.');
    return {...body,note:form.note}; // exact whitespace, including explicit empty
  }
  if(kind!=='PERIOD_DOCUMENT_BUILD'||!loaded.generation)throw new Error('결산 생성 후보를 먼저 조회하세요.');
  const regenerate=form.regenerate===true;
  if(regenerate!==(loaded.value.id!==null))throw new Error('기존 자동 결산의 재생성 여부를 명시적으로 확인하세요.');
  return {...body,regenerate,expected_input_revision:loaded.generation.input_revision,
    expected_document_sha256:loaded.generation.content_sha256};
}
