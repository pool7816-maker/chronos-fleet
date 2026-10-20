import React,{useEffect,useRef,useState} from 'react';
import {api} from './record-client.mjs';
import {Field} from './FormField';
import {ActionNoteFields} from './ActionNoteFields';
import {actionNoteBody} from './action-note-input.mjs';
import type {Option,Snapshot} from './types';

export const managementCodes = new Set(['TRADE_GROUP_REVISE','TRADE_GROUP_VOID','SATELLITE_METADATA_SET','SATELLITE_TRADE_RECORD','CHECKPOINT_SET','CHECKPOINT_REMOVE','AMMO_CYCLE_OPEN','AMMO_CYCLE_SUPPLEMENT','AMMO_CYCLE_CLOSE','ACTION_NOTE_RECORD']);
const text=(v:any)=>String(v??'');
const numeric=(v:any,optional=false)=>{
  if(text(v).trim()===''&&optional)return null;
  if(text(v).trim()===''||!Number.isFinite(Number(v)))throw Error('수량·원가·체결값을 확인하세요. 모르는 원가는 빈칸으로 남겨주세요.');
  return Number(v);
};
const pretty=(v:any)=>v==null?'미확인':typeof v==='number'?v.toLocaleString('ko-KR',{maximumFractionDigits:8}):text(v);

function StateView({value,options}:{value:any;options:any}){
  if(!value)return <p>신규 기록</p>;
  const m=value.metadata,c=value.checkpoint;
  const translate=(key:string,v:any)=>{
    const choices=key==='classification_status'?options.satellite_statuses:key==='concentration_group'?options.groups:options.risk_tags;
    if(Array.isArray(v))return v.map(item=>choices?.find((o:Option)=>o.code===item)?.label||item).join(' · ')||'없음';
    return choices?.find((o:Option)=>o.code===v)?.label||pretty(v);
  };
  const rows=value.rows||[];
  return <div className="management-state">
    {'cycle' in value&&(value.cycle?<><dl>{[['사이클 상태',value.cycle.status==='ACTIVE'?'활성':'종료'],['자금 기준일',value.cycle.as_of_date],['최초 고정 자금 USD',pretty(value.cycle.initial_ammo_usd)],['현금성 자산 USD',pretty(value.cycle.cash_equiv_usd)],['승인 매도 순대금 USD',pretty(value.cycle.defensive_sale_net_usd)],['종료 사유',options.ammo_close_reasons?.find((o:Option)=>o.code===value.cycle.close_reason)?.label||'없음']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl><p>보충 기록 {value.events?.length||0}건 · 합계 ${pretty((value.events||[]).filter((e:any)=>e.event_type==='SUPPLEMENTAL_AMMO').reduce((s:number,e:any)=>s+e.amount_usd,0))}</p></>:<p>활성 자금 사이클 없음</p>)}
    {value.action_note&&<dl>{[['기록일',value.action_note.date],['검토한 행동',value.action_note.suggested_action],['실행 여부',value.action_note.executed?'실행함':'실행하지 않음'],['판단 이유',value.action_note.reason||'없음'],['실행 메모',value.action_note.memo||'없음']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
    {'action_note' in value&&!value.action_note&&<p>기존 실행 메모 없음</p>}
    {'rows' in value&&(rows.length?rows.map((r:any,i:number)=><article className="management-leg" key={r.id??i}>
      <strong>{options.trade_legs?.find((o:Option)=>o.code===r.leg_type)?.label||'기존 단일 거래'} · {r.ticker} · {r.action==='BUY'?'증가 / 매수':'감소 / 매도'}</strong>
      <dl>{[['기록일',r.date],['수량',pretty(r.quantity)+(r.ticker==='CASH'?' USD':'주')],['단가 USD',pretty(r.price)],['원화 금액',pretty(r.amount_krw)+'원'],['메모',r.memo||'없음']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    </article>):<p>해당 거래행 없음</p>)}
    {'metadata' in value&&(m?<dl>{[['집중그룹',translate('concentration_group',m.concentration_group)],['위험노출',translate('risk_tags',m.risk_exposure_tags??JSON.parse(m.risk_exposure_tags_json||'[]'))],['분류 상태',translate('classification_status',m.classification_status)],['외부 평가 참조',m.external_evaluation_ref||'없음'],['외부 평가 기준일',m.external_evaluation_asof||'미확인']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>:<p>기존 분류 없음</p>)}
    {'checkpoint' in value&&(c?<dl>{[['기준일',c.as_of_date],['티커',c.ticker],['보유수량',pretty(c.quantity)+'주'],['주당 보유 평단 USD',pretty(c.cost_usd)],['총 세금 원가 KRW',pretty(c.cost_krw)],['비고',c.note||'없음']].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>:<p>해당 보유 기준점 없음</p>)}
  </div>;
}

export function PortfolioCommands({snapshot,enabled,blocked,save,onOpen}:{snapshot:Snapshot;enabled:boolean;blocked:boolean;onOpen:(open:boolean)=>void;save:(review:any)=>Promise<boolean>}){
  const [kind,setKind]=useState(''),[form,setForm]=useState<Record<string,any>>({ticker:'',as_of_date:snapshot.options.today,date:snapshot.options.today}),
    [loaded,setLoaded]=useState<any>(null),[list,setList]=useState<any>(null),[query,setQuery]=useState({ticker:'',start:'',end:''}),
    [review,setReview]=useState<any>(null),[confirmed,setConfirmed]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const serial=useRef(0);
  const options={...snapshot.options,groups:loaded?.groups||[],risk_tags:loaded?.risk_tags||[]};
  const group=kind.startsWith('TRADE_GROUP'),checkpoint=kind.startsWith('CHECKPOINT'),satelliteTrade=kind==='SATELLITE_TRADE_RECORD';
  const ammo=kind.startsWith('AMMO_CYCLE'),opening=kind==='AMMO_CYCLE_OPEN',actionNote=kind==='ACTION_NOTE_RECORD';
  const clear=()=>{serial.current++;setBusy(false);setReview(null);setConfirmed(false);setError('');};
  const update=(key:string,value:any)=>{clear();setForm(f=>({...f,[key]:value}));if(['ticker','as_of_date','defensive_sale_net_usd','source_plan_id','source_plan_hash'].includes(key)&&(!ammo||opening))setLoaded(null);};
  const changeKind=(code:string)=>{clear();setKind(code);setLoaded(null);setList(null);setForm({ticker:'',as_of_date:snapshot.options.today,date:snapshot.options.today});};
  useEffect(()=>{clear();setLoaded(null);setList(null);},[snapshot.record_state.state_token]);
  async function load(offset=0){
    const id=++serial.current;setBusy(true);setError('');setReview(null);setConfirmed(false);
    try{
      if(ammo||actionNote){
        setLoaded(null);
        const q=new URLSearchParams();
        if(opening){q.set('defensive_sale_net_usd',text(form.defensive_sale_net_usd||'0'));for(const key of ['source_plan_id','source_plan_hash'])if(form[key])q.set(key,text(form[key]).trim());}
        const result=await api(ammo?'/api/v1/manage/ammo?'+q:'/api/v1/manage/target?kind=NEW');
        if(id===serial.current){setLoaded(result);setForm(f=>({...f,approved:false}));}
      }else if(group){
        setLoaded(null);
        const q=new URLSearchParams({offset:String(offset)});
        Object.entries(query).forEach(([k,v])=>{if(v)q.set(k,k==='ticker'?v.trim().toUpperCase():v);});
        const result=await api('/api/v1/manage/trades?'+q);
        if(id===serial.current)setList(result);
      }else{
        setLoaded(null);
        const target:any=checkpoint?{kind:'TICKER_DATE',ticker:text(form.ticker).trim().toUpperCase(),as_of_date:form.as_of_date}:{kind:'TICKER',ticker:text(form.ticker).trim().toUpperCase()};
        const result=await api('/api/v1/manage/target?'+new URLSearchParams(target));
        if(id!==serial.current)return;
        const m=result.value.metadata,c=result.value.checkpoint;
        setLoaded(result);
        setForm(f=>({...f,...(c||{}),...(m?{concentration_group:m.concentration_group,risk_exposure_tags:JSON.parse(m.risk_exposure_tags_json),classification_status:m.classification_status,external_evaluation_ref:m.external_evaluation_ref||'',external_evaluation_asof:/^\d{4}-\d{2}-\d{2}$/.test(m.external_evaluation_asof||'')?m.external_evaluation_asof:'',legacy_asof:m.external_evaluation_asof||'',preserve_legacy_asof:true}:{concentration_group:'',risk_exposure_tags:[],classification_status:'',external_evaluation_ref:'',external_evaluation_asof:''}),reason:'',note:c?.note||'',cost_usd:c?.cost_usd??'',cost_krw:c?.cost_krw??'',quantity:c?.quantity??''}));
      }
    }catch(e:any){if(id===serial.current)setError(e.message);}finally{if(id===serial.current)setBusy(false);}
  }
  function choose(item:any){
    clear();const rows=item.value.rows,asset=rows.find((r:any)=>r.ticker!=='CASH')||rows[0],cash=rows.find((r:any)=>r.leg_type==='AUTO_CASH');
    const gross=asset.quantity*asset.price;
    const fee=cash?Math.max(0,asset.action==='BUY'?cash.quantity-gross:gross-cash.quantity):0;
    const type=/^\[(INVEST|REBAL|REPLACE|SATELLITE)\]/.exec(asset.memo||'')?.[1]||'';
    setLoaded({...item,record_state:list.record_state});
    setForm({date:asset.date,ticker:asset.ticker,trade_ticker:asset.ticker,action:asset.action,quantity:asset.quantity,price_usd:asset.price,fee_usd:fee,
      fx_rate:cash?.quantity?cash.amount_krw/cash.quantity:asset.quantity*asset.price?asset.amount_krw/(asset.quantity*asset.price):'',
      trade_type:type,new_deposit:rows.some((r:any)=>r.leg_type==='EXTERNAL_CASH'&&rows.some((x:any)=>x.leg_type==='ASSET')),
      memo:text(asset.memo).replace(/^\[(INVEST|REBAL|REPLACE|SATELLITE)\]\s*/,''),reason:''});
  }
  function build(){
    const reason=text(form.reason).trim();
    const trade=(sat=false)=>({date:form.date,ticker:text(group?form.trade_ticker:form.ticker).trim().toUpperCase(),action:form.action,
      quantity:numeric(form.quantity),price_usd:numeric(form.price_usd),fee_usd:numeric(form.fee_usd),fx_rate:numeric(form.fx_rate),
      trade_type:sat?'SATELLITE':form.trade_type,new_deposit:sat?false:form.new_deposit===true,memo:text(form.memo)});
    const metadata=()=>({ticker:loaded.target.ticker,concentration_group:form.concentration_group,risk_exposure_tags:form.risk_exposure_tags||[],classification_status:form.classification_status,
      external_evaluation_ref:text(form.external_evaluation_ref),external_evaluation_asof:form.external_evaluation_asof||(form.preserve_legacy_asof&&!/^\d{4}-\d{2}-\d{2}$/.test(form.legacy_asof||'')?form.legacy_asof:null)||null,change_note:text(form.change_note)});
    if(kind==='TRADE_GROUP_VOID')return {reason};
    if(opening){if(!loaded.candidate)throw Error('자금 근거를 다시 조회하세요.');return {snapshot:loaded.candidate,expected_portfolio_revision:loaded.candidate.portfolio_revision,expected_cycle_head_sha256:loaded.cycle_head_sha256,approved:form.approved===true};}
    if(kind==='AMMO_CYCLE_SUPPLEMENT')return {amount_usd:numeric(form.amount_usd),approved:form.approved===true,source_plan_id:text(form.source_plan_id).trim(),source_plan_hash:text(form.source_plan_hash).trim(),memo:text(form.memo)};
    if(kind==='AMMO_CYCLE_CLOSE')return {reason:form.close_reason};
    if(actionNote)return actionNoteBody(form);
    if(kind==='TRADE_GROUP_REVISE')return {...trade(),reason};
    if(kind==='SATELLITE_METADATA_SET')return metadata();
    if(kind==='SATELLITE_TRADE_RECORD')return {trade:{...trade(true),...(form.attach_note===true?{action_note:actionNoteBody(form,true)}:{})},metadata:metadata(),expected_metadata_sha256:loaded.target_sha256};
    const key={ticker:loaded.target.ticker,as_of_date:loaded.target.as_of_date};
    if(kind==='CHECKPOINT_REMOVE')return {...key,reason};
    return {...key,quantity:numeric(form.quantity),cost_usd:numeric(form.cost_usd,true),cost_krw:numeric(form.cost_krw,true),note:text(form.note)};
  }
  async function preview(e:React.FormEvent){
    e.preventDefault();const id=++serial.current;setBusy(true);setReview(null);setConfirmed(false);setError('');
    try{
      const body=build(),target=satelliteTrade?{kind:'NEW'}:loaded.target;
      const value={command:kind,target,body,expected_state_token:loaded.record_state.state_token,expected_target_sha256:target.kind==='NEW'?null:loaded.target_sha256};
      const result=await api('/api/v1/command-preview',{method:'POST',headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(value)});
      if(id===serial.current)setReview(result);
    }catch(e:any){if(id===serial.current){setError(e.message);if(['STALE_TARGET','STALE_RECORD_STATE','TARGET_NOT_FOUND'].includes(e.code))setLoaded(null);}}
    finally{if(id===serial.current)setBusy(false);}
  }
  const input=(key:string,label:string,type='text',required=true,min='0')=><Field label={label}><input type={type} required={required} value={text(form[key])} min={type==='number'?min:undefined} step={type==='number'?'any':undefined} max={type==='date'?snapshot.options.today:undefined} maxLength={16000} onChange={e=>update(key,e.target.value)}/></Field>;
  const select=(key:string,label:string,values:Option[])=><Field label={label}><select value={text(form[key])} required onChange={e=>update(key,e.target.value)}><option value="">선택해주세요</option>{values.map(o=><option key={o.code||'unclassified'} value={o.code}>{o.label}</option>)}</select></Field>;
  const tradeFields=<>{input('date','체결일','date')}{group&&input('trade_ticker','정정할 티커')}{select('action','매수 / 매도',snapshot.options.actions)}{!satelliteTrade&&select('trade_type','매매 유형',form.trade_type==='SATELLITE'?[{code:'SATELLITE',label:'위성 매매'}]:snapshot.options.trade_types)}{input('quantity','수량','number',true,'0.00000001')}{input('price_usd','체결가 USD','number',true,'0.00000001')}{input('fee_usd',group?'반영 수수료 USD · 기존 현금행에서 환산':'실제 수수료 USD · 0 허용','number')}{input('fx_rate','확인 환율 · 원/USD','number',true,'0.00000001')}{!satelliteTrade&&<label className="checkbox"><input type="checkbox" checked={form.new_deposit===true} onChange={e=>update('new_deposit',e.target.checked)}/>외부 신규입금도 함께 기록합니다</label>}{input('memo','메모 · 선택','text',false)}</>;
  const usable=loaded&&(actionNote||!ammo||(opening?loaded.candidate:loaded.value?.cycle))&&(!ammo||opening||kind==='AMMO_CYCLE_CLOSE'||loaded.active_snapshot_valid===true);
  const fundingReference=<>{input('source_plan_id','계획 ID · 매도 순대금 포함 시 필수','text',false)}{input('source_plan_hash','계획 해시 · ID와 함께 입력','text',false)}</>;
  return <details className="panel management" onToggle={e=>onOpen(e.currentTarget.open)}><summary>기록 관리 · 자금 사이클·실행 메모</summary>
    <p>이미 체결한 사실과 직접 확인한 기준을 관리합니다. 자동 주문은 실행하지 않습니다.</p>
    {!snapshot.capability.command_receipts_available&&<p>관리 기록 연결을 준비 중입니다. 조회·변경 전후 확인부터 사용할 수 있습니다.</p>}
    <fieldset disabled={blocked||busy}><Field label="관리할 기록"><select value={kind} onChange={e=>changeKind(e.target.value)}><option value="">관리할 기록을 선택하세요</option>{(snapshot.options.command_types||[]).filter(o=>managementCodes.has(o.code)).map(o=><option key={o.code} value={o.code}>{o.label}</option>)}</select></Field>
    {kind&&(ammo||actionNote?<form className="tools management-search" onSubmit={e=>{e.preventDefault();void load();}}>{opening&&<>{input('defensive_sale_net_usd','승인 매도 순대금 USD · 없으면 0','number',false)}{fundingReference}</>}<button type="submit">기록 기준 조회</button></form>:group?<form className="tools management-search" onSubmit={e=>{e.preventDefault();void load();}}>{(['ticker','start','end'] as const).map(k=><Field key={k} label={{ticker:'티커 검색 · 선택',start:'조회 시작일 · 선택',end:'조회 종료일 · 선택'}[k]}><input type={k==='ticker'?'text':'date'} value={query[k]} max={k==='ticker'?undefined:snapshot.options.today} onChange={e=>{clear();setLoaded(null);setList(null);setQuery(q=>({...q,[k]:e.target.value}));}}/></Field>)}<button type="submit">원장 조회</button></form>:<form className="tools management-search" onSubmit={e=>{e.preventDefault();void load();}}>{input('ticker','티커')}{checkpoint&&input('as_of_date','보유 기준일','date')}<button type="submit">대상 조회</button></form>)}
    {group&&list&&<><p>전체 {list.matched_count}건 · {list.offset+1}번째부터 최대 50건 · 연결 현금 포함</p><div className="management-list">{list.items.map((item:any,i:number)=>{const r=item.value.rows.find((r:any)=>r.ticker!=='CASH')||item.value.rows[0];return <button className="secondary" key={i} type="button" onClick={()=>choose(item)}>{r.date} · {r.ticker} · {r.action==='BUY'?'매수 / 증가':'매도 / 감소'} {pretty(r.quantity)} · {item.value.rows.length}행</button>;})}</div><div className="button-row"><button type="button" disabled={list.offset===0} onClick={()=>load(Math.max(0,list.offset-50))}>이전 50건</button><button type="button" disabled={list.next_offset===null} onClick={()=>load(list.next_offset)}>다음 50건</button></div></>}
    {loaded&&<><details className="current-management-state"><summary>현재 저장된 내용</summary><StateView value={loaded.value} options={options}/></details>{loaded.target.kind==='LEGACY_TRADE'&&<p className="notice">그룹이 없는 기존 거래는 선택한 한 행만 변경합니다. 메모가 비슷한 현금행을 추정해 연결하지 않습니다.</p>}
      {ammo&&<><p className="caption">최초 분모는 현금성 자산과 사용자가 승인한 계획의 매도 순대금으로 고정합니다. 보충금·결제 현금을 다시 더하지 않습니다. 계획 ID·해시는 참조 기록이며 원래 계획과 순대금의 진위는 별도로 확인해야 합니다.</p>{loaded.candidate_error&&<p className="notice warn">{loaded.candidate_error.message}</p>}{opening&&loaded.value?.cycle&&<p>활성 사이클을 먼저 종료한 뒤 새 사이클을 승인하세요.</p>}{!opening&&!loaded.value?.cycle&&<p>현재 활성 사이클이 없습니다.</p>}{!opening&&loaded.active_snapshot_valid===false&&<p className="notice warn">초기 자금 무결성 확인이 필요합니다. 보충 기록은 보류하고 종료 후 근거를 다시 확인하세요.</p>}</>}
      {usable&&<form onSubmit={preview}><div className="form-grid">
        {opening&&<><StateView value={{cycle:loaded.candidate,events:[]}} options={options}/><p>배분 기준: 정찰 40% · 본대 1차 30% · 본대 2차 30%. 수량·주문 승인은 별도입니다.</p><label className="checkbox"><input type="checkbox" required checked={form.approved===true} onChange={e=>update('approved',e.target.checked)}/>현금 근거와 승인 매도 순대금을 확인했고 최초 자금 분모를 고정합니다</label></>}
        {kind==='AMMO_CYCLE_SUPPLEMENT'&&<>{input('amount_usd','보충 자금 USD','number',true,'0.01')}{fundingReference}{input('memo','보충 근거 메모 · 선택','text',false)}<label className="checkbox"><input type="checkbox" required checked={form.approved===true} onChange={e=>update('approved',e.target.checked)}/>이 금액은 최초 분모와 별도로 기록하며 실제 입금 원장도 따로 확인했습니다</label></>}
        {kind==='AMMO_CYCLE_CLOSE'&&select('close_reason','사이클 종료 사유',options.ammo_close_reasons||[])}
        {actionNote&&<>{input('date','실행 메모 기록일','date')}<ActionNoteFields form={form} update={update}/></>}
        {satelliteTrade&&<ActionNoteFields form={form} update={update} attached/>}
        {(kind==='TRADE_GROUP_REVISE'||satelliteTrade)&&tradeFields}
        {(kind==='SATELLITE_METADATA_SET'||satelliteTrade)&&<>
          <Field label="주 집중그룹"><select value={text(form.concentration_group)} onChange={e=>update('concentration_group',e.target.value)}>{options.groups.map((o:Option)=><option key={o.code||'unclassified'} value={o.code}>{o.code?o.label:'미분류 · 확인 필요'}</option>)}</select></Field>
          {select('classification_status','분류 상태',options.satellite_statuses||[])}
          <fieldset className="risk-options"><legend>위험노출 태그 · 선택</legend>{options.risk_tags.map((o:Option)=><label className="checkbox" key={o.code}><input type="checkbox" checked={(form.risk_exposure_tags||[]).includes(o.code)} onChange={e=>update('risk_exposure_tags',e.target.checked?[...(form.risk_exposure_tags||[]),o.code]:(form.risk_exposure_tags||[]).filter((v:string)=>v!==o.code))}/>{o.label}</label>)}</fieldset>
          {input('external_evaluation_ref','외부 평가 참조 · 선택','text',false)}{input('external_evaluation_asof','외부 평가 기준일 · 선택','date',false)}
          {form.legacy_asof&&!/^\d{4}-\d{2}-\d{2}$/.test(form.legacy_asof)&&<label className="checkbox"><input type="checkbox" checked={form.preserve_legacy_asof===true} onChange={e=>update('preserve_legacy_asof',e.target.checked)}/>기존 기준일 표현 유지: {form.legacy_asof}. 새 날짜 입력 시 새 날짜를 사용합니다.</label>}
          {input('change_note','분류 변경 사유 · 선택','text',false)}<p className="caption">추천 분류를 자동 확정하지 않습니다. 분류 미완료나 한도 이탈이 있어도 실제 체결 사실은 기록합니다.</p>
        </>}
        {kind==='CHECKPOINT_SET'&&<>{input('quantity','확인 보유수량 · 0 허용','number')}{input('cost_usd','주당 보유 평단 USD · 미확인 시 빈칸','number',false)}{input('cost_krw','총 세금 원가 KRW · 미확인 시 빈칸','number',false)}{input('note','비고 · 선택','text',false)}<p className="caption">보유 0 기준점과 기준점 삭제는 다릅니다. USD 평단과 KRW 총원가를 서로 환산해 채우지 않습니다.</p></>}
        {['TRADE_GROUP_REVISE','TRADE_GROUP_VOID','CHECKPOINT_REMOVE'].includes(kind)&&input('reason','변경·취소 사유')}
      </div><button type="submit">변경 전후 확인</button></form>}
    </>}
    </fieldset>
    {busy&&<p role="status">관리 자료 확인 중…</p>}{error&&<p className="error" role="alert">{error}</p>}
    {review&&<section className="review" aria-label="관리 저장 전 확인"><h2>변경 전후를 확인하세요</h2><div className="management-comparison"><div><h3>변경 전</h3><StateView value={review.before} options={options}/></div><div><h3>변경 후</h3><StateView value={review.after} options={options}/></div></div><p>{review.notice}</p>{review.request.body.reason&&<p>사유: {options.ammo_close_reasons?.find((o:Option)=>o.code===review.request.body.reason)?.label||review.request.body.reason}</p>}<label className="checkbox"><input type="checkbox" checked={confirmed} disabled={blocked||busy} onChange={e=>setConfirmed(e.target.checked)}/>변경 전후와 관련 현금·원가 영향을 확인했습니다</label><button disabled={!confirmed||!enabled||blocked||busy||!snapshot.capability.command_receipts_available} onClick={async()=>{setBusy(true);try{if(await save(review.request)){setReview(null);setLoaded(null);setList(null);}else{setReview(null);setConfirmed(false);setLoaded(null);}}finally{setBusy(false);}}}>확인한 변경 저장</button></section>}
  </details>;
}
