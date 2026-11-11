// Only an unresolved request is retained in this tab. Never store account snapshots/auth.
export const PENDING_KEY = 'chronos.pending-record.v1';
const definiteFailures = new Set(['BROKER_TRADE_UNVERIFIED','BROKER_TRADE_STALE_REVIEW','STALE_PERIOD_INPUTS','INVALID_COMMAND','JOURNAL_UNAVAILABLE','STALE_TARGET','TARGET_NOT_FOUND','INVALID_RECORD','INVALID_REQUEST_ID','STALE_RECORD_STATE','WRITES_DISABLED','UNAUTHORIZED','WRITE_ORIGIN_REQUIRED','OPTIONAL_MIGRATION_REQUIRED','INVALID_JSON','REQUEST_TOO_LARGE','REQUEST_TIMEOUT','BACKUP_NOT_READY']);
function stable(value) {
  if(Array.isArray(value)) return value.map(stable);
  if(value!==null && typeof value==='object') return Object.fromEntries(Object.keys(value).sort().map(k=>[k,stable(value[k])]));
  return value;
}
export class RequestError extends Error {
  constructor(code, message, status) { super(message); this.code=code; this.status=status; }
}
export async function api(path, options={}) {
  const controller = new AbortController();
  const external=options.signal;
  const abort=()=>controller.abort();
  if(external?.aborted) abort();
  external?.addEventListener('abort',abort,{once:true});
  const timer=setTimeout(()=>controller.abort(),20000);
  try {
    const response=await fetch(path,{cache:'no-store',credentials:'same-origin',...options,signal:controller.signal});
    const result=await response.json();
    if(!response.ok) throw new RequestError(result.code || 'HTTP_ERROR',result.message || '연결 상태를 확인하세요.',response.status);
    return result;
  } finally { clearTimeout(timer); external?.removeEventListener('abort',abort); }
}
export class RecordClient {
  constructor(transport=api,storage=globalThis.sessionStorage,uuid=()=>crypto.randomUUID()) {
    this.transport=transport; this.storage=storage; this.uuid=uuid; this.busy=false; this.pending=null;
    try { const stored=storage.getItem(PENDING_KEY); if(stored) this.pending=JSON.parse(stored); }
    catch { this.storageFailure=true; }
    this.uncertain=!!this.pending;
  }
  async submit(operation,body,token) {
    if(this.busy || this.pending || this.storageFailure) throw new Error('미확인 요청 또는 브라우저 세션 저장 상태를 먼저 확인하세요.');
    const pending={request_id:this.uuid(),operation,expected_state_token:token,confirmed:true,body};
    return this.start(pending);
  }
  async submitCommand(command,body,token,target={kind:'NEW'},targetHash=null) {
    if(this.busy || this.pending || this.storageFailure) throw new Error('미확인 요청 또는 브라우저 세션 저장 상태를 먼저 확인하세요.');
    return this.start({contract_version:1,command,request_id:this.uuid(),target,
      expected_state_token:token,expected_target_sha256:targetHash,confirmed:true,body});
  }
  async start(pending) {
    pending=JSON.parse(JSON.stringify(pending));
    this.storage.setItem(PENDING_KEY,JSON.stringify(pending)); // failure prevents POST
    this.pending=pending; this.uncertain=false;
    return this.retry();
  }
  complete(receipt) {
    if(receipt?.saved!==true || receipt.request_id!==this.pending?.request_id) throw new Error('저장 확인서를 대조할 수 없습니다.');
    if(JSON.stringify(stable(receipt.request))!==JSON.stringify(stable(this.pending))) {
      throw new RequestError('RECEIPT_MISMATCH','저장 확인서의 입력 내용이 다릅니다. 기존 원장과 확인서를 먼저 확인하세요.',409);
    }
    this.storage.removeItem(PENDING_KEY); this.pending=null;
  }
  async check() {
    if(!this.pending || this.busy) throw new Error('확인할 요청이 없거나 처리 중입니다.');
    this.busy=true;
    try { const receipt=await this.transport('/api/v1/receipts/'+this.pending.request_id); this.complete(receipt); return await this.withEffects({receipt,recovered:true}); }
    finally { this.busy=false; }
  }
  async withEffects(result) {
    if(!result.receipt.command&&!['TRADE','CASH','DECISION'].includes(result.receipt.operation)) return result;
    try {
      const effect=await this.transport('/api/v1/receipts/'+result.receipt.request_id+'/effects');
      if(effect.request_id!==result.receipt.request_id || !['pending','partial','complete'].includes(effect.status)) throw new Error('effect mismatch');
      return {...result,refresh:effect};
    } catch {
      // A verified receipt settles the financial save even if effect lookup fails.
      return {...result,refresh:{status:'partial',reason:'EFFECT_STATUS_UNAVAILABLE'}};
    }
  }
  async retry() {
    if(!this.pending || this.busy) throw new Error('확인할 요청이 없거나 처리 중입니다.');
    this.busy=true; const wasUncertain=this.uncertain;
    try {
      const result=await this.transport(this.pending.command?'/api/v1/commands':'/api/v1/records',{method:'POST',headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(this.pending)});
      this.complete(result.receipt); return await this.withEffects(result);
    } catch(error) {
      if((!wasUncertain && definiteFailures.has(error.code)) || ['STALE_RECORD_STATE','STALE_TARGET','STALE_PERIOD_INPUTS','TARGET_NOT_FOUND'].includes(error.code)) {
        this.storage.removeItem(PENDING_KEY); this.pending=null;
      } else this.uncertain=true;
      throw error;
    } finally { this.busy=false; }
  }
}
