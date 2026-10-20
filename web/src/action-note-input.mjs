export function actionNoteBody(form,attached=false){
  if(!attached&&!['true','false'].includes(form.executed))throw Error('실행 여부를 선택하세요.');
  if(typeof form.suggested_action!=='string'||!form.suggested_action.trim())throw Error('검토한 행동 원문을 입력하세요.');
  return {date:form.date,suggested_action:form.suggested_action.trim(),executed:attached||form.executed==='true',reason:form.note_reason||'',memo:form.action_memo||''};
}
