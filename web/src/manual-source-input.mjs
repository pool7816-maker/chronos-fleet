// Explicit text assistance. Nothing is stored or submitted as an observation here.
export async function sourcePreviewBody(keyword,text,observation_month,maxBytes,cryptoApi=globalThis.crypto){
  const bytes=new TextEncoder().encode(text);
  if(!text.trim()||bytes.length>maxBytes)throw new Error('수치 주변의 짧은 원문을 선택하세요.');
  if(!/^20\d{2}-(0[1-9]|1[0-2])$/.test(observation_month))throw new Error('대상월을 선택하세요.');
  const digest=await cryptoApi.subtle.digest('SHA-256',bytes);
  const expected_sha256=Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('');
  return {keyword,text,observation_month,expected_sha256};
}

export function sourceCandidateForm(result,request,currentForm){
  const c=result?.candidate;
  if(result?.contract!=='chronos.manual_source_review.v1'||result.state!=='CANDIDATE'||!c||
     result.source_sha256!==request.expected_sha256||result.keyword!==request.keyword||
     result.observation_month!==request.observation_month||c.observation_month!==request.observation_month||
     typeof c.value!=='number'||!Number.isFinite(c.value)||typeof c.source_ref!=='string'||!c.source_ref||
     typeof c.unknown_reason!=='string'||!c.unknown_reason||
     ['source_authenticity_verified','automatic_collection','database_used','database_written','external_network_used'].some(k=>result[k]!==false))
    throw new Error('원문이 바뀌었거나 확인할 후보가 없습니다. 다시 분석하세요.');
  // An older stored row's exact dates must not be carried to a new monthly value.
  return {...currentForm,value:String(c.value),observation_date:'',publication_at:'',retrieved_at:'',
    source_ref:c.source_ref,unknown_reason:c.unknown_reason};
}
