const canonical=value=>JSON.stringify(value,(_,item)=>item&&typeof item==='object'&&!Array.isArray(item)?
  Object.fromEntries(Object.entries(item).sort(([a],[b])=>a.localeCompare(b))):item);

export async function previewBrokerTrade(transport,draft) {
  const request=JSON.parse(JSON.stringify(draft));
  const send=body=>transport('/api/v1/command-preview',{method:'POST',
    headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(body)});
  const first=await send(request);
  const pin=first?.after?.review_sha256;
  if(canonical(first?.request)!==canonical(request)||typeof pin!=='string'||!/^[0-9a-f]{64}$/.test(pin))
    throw new Error('미리보기와 원래 결제 검토가 다릅니다. 다시 확인하세요.');
  const bound={...request,body:{...request.body,expected_review_sha256:pin}};
  const result=await send(bound);
  if(canonical(result?.request)!==canonical(bound)||result?.after?.review_sha256!==pin)
    throw new Error('결제 근거 또는 원장이 변경됐습니다. 다시 확인하세요.');
  return {...bound,after:result.after};
}
