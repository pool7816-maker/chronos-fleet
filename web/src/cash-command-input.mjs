export function cashCommandBody(command,form) {
  const text=key=>String(form[key]??'').trim();
  const numeric=(key,optional=false)=>{
    const raw=text(key);
    if(!raw && optional) return null;
    if(!raw || !Number.isFinite(Number(raw))) throw new Error('금액·환율을 확인하세요. 미확인 값은 빈칸으로 남겨주세요.');
    return Number(raw);
  };
  const memo=text('memo');
  if(command==='EXTERNAL_CASH_RECORD') {
    const body={date:form.date,direction:form.direction,amount_usd:numeric('amount_usd'),fx_rate:numeric('fx_rate'),memo};
    const krw=numeric('amount_krw',true);
    if(krw!==null) body.amount_krw=krw;
    return body;
  }
  if(command==='AVAILABLE_CASH_CONFIRM') return {as_of_date:form.date,
    available_cash_usd:numeric('available_cash_usd'),adjustment_type:form.adjustment_type,memo};
  if(command!=='DIVIDEND_RECORD') throw new Error('현금 기록 종류를 확인하세요.');
  const gross=numeric('gross_usd',true),tax=numeric('withholding_usd',true);
  if((gross===null)!==(tax===null)) throw new Error('총배당과 원천세는 함께 입력하거나 모두 미확인으로 남겨주세요.');
  return {date:form.date,source_ticker:text('source_ticker').toUpperCase(),net_cash_usd:numeric('net_cash_usd'),
    fx_rate:numeric('fx_rate'),gross_usd:gross,withholding_usd:tax,source_ref:text('source_ref'),memo};
}
