import React from 'react';
import {Field} from './FormField';

// input-governance: allow-free-text — action, reason and memo preserve the user's narrative; executed is structured.
export function ActionNoteFields({form,update,attached=false}:{form:Record<string,any>;update:(key:string,value:any)=>void;attached?:boolean}) {
  return <>
    {attached&&<label className="checkbox"><input type="checkbox" checked={form.attach_note===true} onChange={e=>update('attach_note',e.target.checked)}/>실행 메모를 거래와 함께 저장합니다</label>}
    {(!attached||form.attach_note===true)&&<>
      <Field label="검토한 행동 원문"><textarea required maxLength={16000} value={form.suggested_action||''} onChange={e=>update('suggested_action',e.target.value)}/></Field>
      {!attached&&<Field label="실행 여부"><select required value={form.executed??''} onChange={e=>update('executed',e.target.value)}><option value="">선택해주세요</option><option value="true">실행함</option><option value="false">실행하지 않음</option></select></Field>}
      <Field label="판단 이유 · 선택"><textarea maxLength={16000} value={form.note_reason||''} onChange={e=>update('note_reason',e.target.value)}/></Field>
      <Field label="실행 메모 · 선택"><textarea maxLength={16000} value={form.action_memo||''} onChange={e=>update('action_memo',e.target.value)}/></Field>
      <p className="caption">직접 확인한 실행 여부와 원문을 남깁니다. 주문 실행이나 증권사 체결 인증으로 사용하지 않습니다.</p>
    </>}
  </>;
}
