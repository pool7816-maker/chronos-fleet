import React from 'react';
import type {Option} from './types';
import {Field} from './FormField';

export function CashCommandFields({kind,form,update,options}:any) {
  const input=(key:string,label:string,required=true,min='0.00000001',type='number')=><Field label={label}><input
    type={type} value={String(form[key]??'')} onChange={e=>update(key,e.target.value)} required={required}
    min={type==='number'?min:undefined} step={type==='number'?'any':undefined} maxLength={type==='text'?16000:undefined}/></Field>;
  const select=(key:string,label:string,choices:Option[])=><Field label={label}><select required value={String(form[key]??'')} onChange={e=>update(key,e.target.value)}>
    <option value="">선택해주세요</option>{choices.map(o=><option key={o.code} value={o.code}>{o.label}</option>)}</select></Field>;
  if(kind==='EXTERNAL_CASH_RECORD') return <>
    {select('direction','입금 / 출금',options.cash_directions||[])}
    {input('amount_usd','실제 입출금 USD')}{input('fx_rate','확인 환율 · 원/USD')}
    {input('amount_krw','실제 원화 금액 · 선택',false)}
    <p className="caption">입출금은 현금 사건을 추가합니다. 원화 금액을 생략하면 확인 환율로 환산합니다.</p></>;
  if(kind==='AVAILABLE_CASH_CONFIRM') return <>
    {input('available_cash_usd','현재 사용 가능 USD',true,'0')}{select('adjustment_type','차이의 원인',options.cash_adjustments)}
    <p className="caption">오늘 확인한 실제 잔액입니다. 현재 원장과의 차이만 조정합니다. 같은 입출금을 다시 추가하지 마세요.</p></>;
  return <>{input('source_ticker','배당 원천 티커',true,'','text')}
    {input('net_cash_usd','실제 순입금 USD')}{input('fx_rate','확인 환율 · 원/USD')}
    {input('gross_usd','총배당 USD · 알고 있는 경우',false)}{input('withholding_usd','원천세 USD · 알고 있는 경우',false,'0')}
    {input('source_ref','배당 근거 문서 ID / 링크 · 선택',false,'','text')}
    <p className="caption">현금에는 실제 순입금만 반영합니다. 총배당·원천세를 모르면 둘 다 빈칸으로 남겨주세요.</p></>;
}
