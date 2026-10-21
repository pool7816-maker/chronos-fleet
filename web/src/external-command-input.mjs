// input-governance: allow-free-text — the source reference and pasted original are narrative, never commands.
export const externalCodes=new Set(['EXTERNAL_TEXT_ARCHIVE']);
export const codePointLength=value=>Array.from(value).length;
export function externalCommandBody(form,options){
  if(!options.sources.some(o=>o.code===form.source)||!options.types.some(o=>o.code===form.report_type))throw new Error('출처와 자료 유형을 직접 선택하세요.');
  if(!/^\d{4}-\d{2}-\d{2}$/.test(form.stored_date||''))throw new Error('보관일을 선택하세요.');
  if(typeof form.raw_text!=='string'||!form.raw_text.trim()||codePointLength(form.raw_text)>options.max_chars)throw new Error('원문과 보관 한도를 확인하세요. 일부만 저장하지 않습니다.');
  let publication=null;
  if(form.publication_known){
    // The structured widget explicitly labels KST; do not reinterpret using the phone's local timezone.
    if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(form.publication_at||''))throw new Error('확인한 발행 시각을 한국 시간으로 입력하세요.');
    publication=form.publication_at+'+09:00';
  }
  return {stored_date:form.stored_date,source:form.source,report_type:form.report_type,raw_text:form.raw_text,
    publication_at:publication,source_ref:form.source_ref?.trim()||null};
}
