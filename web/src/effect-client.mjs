import {api} from './record-client.mjs';
const KEY='chronos.derived-retry.v1';
const uuidPattern=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
export class EffectClient{
  constructor(transport=api,storage=globalThis.sessionStorage,uuid=()=>crypto.randomUUID()){
    this.transport=transport;this.storage=storage;this.uuid=uuid;this.pending=null;this.busy=false;
    try{const raw=storage.getItem(KEY);if(raw){const p=JSON.parse(raw);if(!uuidPattern.test(p.source_id)||!uuidPattern.test(p.body?.retry_request_id))throw new Error('invalid retry');this.pending=p;}}
    catch{this.storageFailure=true;}
  }
  async inspect(source){
    if(!uuidPattern.test(source))throw new Error('저장 확인서 ID를 확인하세요.');
    const [receipt,effect]=await Promise.all([this.transport('/api/v1/receipts/'+source),this.transport('/api/v1/receipts/'+source+'/effects')]);
    const supported=(receipt.contract==='chronos.platform.command.v1'&&typeof receipt.command==='string')||
      (receipt.contract==='chronos.platform.record.v1'&&['TRADE','CASH','DECISION'].includes(receipt.operation));
    if(receipt.request_id!==source||receipt.saved!==true||!supported||effect.request_id!==source||!/^[0-9a-f]{64}$/.test(effect.effect_token))throw new Error('저장 확인서와 계산 상태를 대조할 수 없습니다.');
    return {receipt,effect};
  }
  async start(source,stateToken,effectToken){
    if(this.pending||this.busy||this.storageFailure)throw new Error('미확인 계산 요청을 먼저 확인하세요.');
    if(!uuidPattern.test(source)||![stateToken,effectToken].every(v=>/^[0-9a-f]{64}$/.test(v)))throw new Error('최신 계산 대상 상태를 확인하세요.');
    const pending={source_id:source,body:{retry_request_id:this.uuid(),expected_state_token:stateToken,expected_effect_token:effectToken,confirmed:true}};
    this.storage.setItem(KEY,JSON.stringify(pending));this.pending=pending;
    return this.retry();
  }
  async retry(){
    if(!this.pending||this.busy||this.storageFailure)throw new Error('확인할 계산 요청이 없습니다.');
    this.busy=true;
    try{
      const p=this.pending;
      const result=await this.transport('/api/v1/receipts/'+p.source_id+'/effects/retry',{method:'POST',headers:{'Content-Type':'application/json','X-Chronos-Confirm':'record'},body:JSON.stringify(p.body)});
      return this.complete(result);
    }finally{this.busy=false;}
  }
  complete(result){
      const p=this.pending,original=result.refresh?.retry_request;
      if(result.request_id!==p.source_id||result.retry_request_id!==p.body.retry_request_id||!original||
         Object.keys(original).length!==Object.keys(p.body).length||Object.keys(p.body).some(k=>original[k]!==p.body[k]))throw new Error('계산 재개 요청 근거를 대조하지 못했습니다. 같은 요청으로 확인하세요.');
      this.storage.removeItem(KEY);this.pending=null;return result;
  }
  async check(){
    if(!this.pending||this.busy)throw new Error('확인할 계산 요청이 없습니다.');
    this.busy=true;
    try{return this.complete(await this.transport('/api/v1/receipts/'+this.pending.source_id+'/effects/retries/'+this.pending.body.retry_request_id));}
    finally{this.busy=false;}
  }
  clearRejected(){
    // Caller must have received a definite pre-claim CAS/validation rejection.
    this.storage.removeItem(KEY);this.pending=null;
  }
}
