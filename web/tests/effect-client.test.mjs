import test from 'node:test';
import assert from 'node:assert/strict';
import {EffectClient} from '../src/effect-client.mjs';
const source='11111111-1111-4111-8111-111111111111',retryId='22222222-2222-4222-8222-222222222222';
const storage=()=>{const values=new Map();return{getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)}};
function response(source,body){return{request_id:source,retry_request_id:body.retry_request_id,refresh:{status:'pending',retry_request:body}};}
test('uncertain reply survives client recreation and GET settles exact original request',async()=>{
 const store=storage();let original;
 const client=new EffectClient(async(path,opts)=>{original=JSON.parse(opts.body);throw new Error('lost reply')},store,()=>retryId);
 await assert.rejects(client.start(source,'a'.repeat(64),'b'.repeat(64)));assert.ok(client.pending);
 const reopened=new EffectClient(async(path,opts)=>{assert.ok(!opts);assert.ok(path.endsWith('/retries/'+retryId));return response(source,original)},store);
 assert.equal((await reopened.check()).refresh.status,'pending');assert.equal(reopened.pending,null);
});
test('mismatched reply keeps request and storage failure prevents POST',async()=>{
 let calls=0;const client=new EffectClient(async()=>{calls++;return response(source,{retry_request_id:retryId})},storage(),()=>retryId);
 await assert.rejects(client.start(source,'a'.repeat(64),'b'.repeat(64)));assert.ok(client.pending);assert.equal(calls,1);
 const bad={getItem:()=>null,setItem:()=>{throw new Error('blocked')},removeItem:()=>{}};
 const blocked=new EffectClient(async()=>assert.fail('no POST'),bad,()=>retryId);
 await assert.rejects(blocked.start(source,'a'.repeat(64),'b'.repeat(64)));
});
test('inspect reads receipt and effect only; existing complete requests do not auto-run',async()=>{
 let calls=0;const client=new EffectClient(async path=>{calls++;return path.endsWith('/effects')?{request_id:source,status:'complete',effect_token:'c'.repeat(64)}:{contract:'chronos.platform.command.v1',request_id:source,saved:true,command:'DIVIDEND_RECORD'}},storage());
 assert.equal((await client.inspect(source)).effect.status,'complete');assert.equal(calls,2);
});
test('original trade/cash/decision receipts can be inspected without replaying facts',async()=>{
 for(const operation of ['TRADE','CASH','DECISION']){
   const client=new EffectClient(async path=>path.endsWith('/effects')?{request_id:source,status:'pending',effect_token:'c'.repeat(64)}:{contract:'chronos.platform.record.v1',request_id:source,saved:true,operation},storage());
   assert.equal((await client.inspect(source)).receipt.operation,operation);
 }
});
