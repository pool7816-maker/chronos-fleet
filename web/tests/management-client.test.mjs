import test from 'node:test';
import assert from 'node:assert/strict';
import {RecordClient,RequestError,PENDING_KEY} from '../src/record-client.mjs';
const storage=()=>{const m=new Map();return {getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,v),removeItem:k=>m.delete(k)};};

test('management target and its CAS survive loss, reload and exact receipt recovery',async()=>{
  const store=storage();let original;
  const target={kind:'TICKER_DATE',ticker:'NVDA',as_of_date:'2026-10-20'};
  const first=new RecordClient(async(_path,opts)=>{original=JSON.parse(opts.body);throw Error('lost');},store,()=> 'e69fa9ae-f6b9-4701-a8ad-d70ba0c49728');
  await assert.rejects(first.submitCommand('CHECKPOINT_REMOVE',{ticker:'NVDA',as_of_date:'2026-10-20',reason:'확인'},'a'.repeat(64),target,'b'.repeat(64)));
  target.ticker='CHANGED';
  assert.equal(first.pending.target.ticker,'NVDA');
  const recovered=new RecordClient(async path=>path.endsWith('/effects')?{request_id:original.request_id,status:'partial'}:{saved:true,request_id:original.request_id,command:original.command,request:original},store,()=>assert.fail('new UUID'));
  const value=await recovered.check();
  assert.equal(value.receipt.request.expected_target_sha256,'b'.repeat(64));
  assert.equal(store.getItem(PENDING_KEY),null);
});

test('a stale target after uncertain retry is known not to have committed',async()=>{
  const store=storage();let count=0;
  const client=new RecordClient(async()=>{if(count++===0)throw Error('lost');throw new RequestError('STALE_TARGET','changed',409);},store,()=> 'e69fa9ae-f6b9-4701-a8ad-d70ba0c49728');
  await assert.rejects(client.submitCommand('TRADE_GROUP_VOID',{reason:'확인'},'a'.repeat(64),{kind:'TRADE_GROUP',trade_group_id:'old'},'b'.repeat(64)));
  assert.ok(client.pending);
  await assert.rejects(client.retry());
  assert.equal(client.pending,null);
});
