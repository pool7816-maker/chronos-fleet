import test from 'node:test';
import assert from 'node:assert/strict';
import {RecordClient,RequestError,PENDING_KEY} from '../src/record-client.mjs';
const id='7a5552af-aa6e-4c9b-89c4-1a7d0928aba1';
const token='a'.repeat(64);
function storage(){const values=new Map();return {getItem:k=>values.get(k)||null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)};}
function saved(request){return {receipt:{saved:true,request_id:request.request_id,request},refresh:{status:'partial'}};}
test('one explicit submission; exact retry after uncertain response; no automatic queue',async()=>{
  const store=storage(),calls=[];let first=true;
  const transport=async(path,opts)=>{calls.push(JSON.parse(opts.body));if(first){first=false;throw new Error('lost response');}return saved(calls.at(-1));};
  const client=new RecordClient(transport,store,()=>id);
  await assert.rejects(client.submit('CASH',{cash_usd:0},token));
  assert.equal(calls.length,1);assert.ok(store.getItem(PENDING_KEY));
  await assert.rejects(client.submit('CASH',{cash_usd:1},token));
  const reopened=new RecordClient(transport,store,()=>assert.fail('must retain ID'));
  assert.equal(calls.length,1);await reopened.retry();
  assert.deepEqual(calls[0],calls[1]);assert.equal(store.getItem(PENDING_KEY),null);
});
test('recovery GET settles a saved request and never posts again',async()=>{
  const store=storage();let original;
  const client=new RecordClient(async(p,o)=>{original=JSON.parse(o.body);throw new Error('lost response');},store,()=>id);
  await assert.rejects(client.submit('TRADE',{quantity:1},token));
  const recovered=new RecordClient(async path=>{assert.ok(path.startsWith('/api/v1/receipts/'));return saved(original).receipt;},store);
  await recovered.check();assert.equal(recovered.pending,null);
});
test('404 and later disabled/auth failures cannot erase an earlier uncertain save',async()=>{
  const store=storage();const client=new RecordClient(async()=>{throw new Error('timeout');},store,()=>id);
  await assert.rejects(client.submit('CASH',{cash_usd:0},token));
  client.transport=async()=>{throw new RequestError('RECEIPT_NOT_FOUND','processing',404);};
  await assert.rejects(client.check());assert.ok(client.pending);
  client.transport=async()=>{throw new RequestError('WRITES_DISABLED','disabled',403);};
  await assert.rejects(client.retry());assert.ok(client.pending);
});
test('definite initial rejection and serialized stale lookup permit new review',async()=>{
  for(const code of ['INVALID_RECORD','REQUEST_TOO_LARGE','STALE_RECORD_STATE','BACKUP_NOT_READY']){
    const client=new RecordClient(async()=>{throw new RequestError(code,'rejected',422);},storage(),()=>id);
    await assert.rejects(client.submit('CASH',{cash_usd:0},token));assert.equal(client.pending,null);
  }
});

test('backup rejection on retry preserves a previously uncertain save',async()=>{
  const client=new RecordClient(async()=>{throw new Error('lost response');},storage(),()=>id);
  await assert.rejects(client.submit('CASH',{cash_usd:0},token));
  client.transport=async()=>{throw new RequestError('BACKUP_NOT_READY','backup delayed',503);};
  await assert.rejects(client.retry());assert.ok(client.pending);assert.equal(client.pending.request_id,id);
});
test('receipt content mismatch stays unresolved even with correct request ID',async()=>{
  const client=new RecordClient(async(p,o)=>{const req=JSON.parse(o.body);return saved({...req,body:{cash_usd:99}});},storage(),()=>id);
  await assert.rejects(client.submit('CASH',{cash_usd:0},token),e=>e.code==='RECEIPT_MISMATCH');assert.ok(client.pending);
});
test('storage failure prevents any POST and rapid second click is locked',async()=>{
  let calls=0;
  const blocked=new RecordClient(async()=>{calls++;}, {getItem:()=>null,setItem:()=>{throw new Error('blocked');}},()=>id);
  await assert.rejects(blocked.submit('CASH',{cash_usd:0},token));assert.equal(calls,0);
  let resolve;
  const client=new RecordClient(async(p,o)=>{calls++;const req=JSON.parse(o.body);await new Promise(r=>resolve=r);return saved(req);},storage(),()=>id);
  const first=client.submit('CASH',{cash_usd:0},token);
  await assert.rejects(client.submit('CASH',{cash_usd:0},token));assert.equal(calls,1);resolve();await first;
});
