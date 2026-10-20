import test from 'node:test';
import assert from 'node:assert/strict';
import {RecordClient,RequestError,PENDING_KEY} from '../src/record-client.mjs';
import {cashCommandBody} from '../src/cash-command-input.mjs';

const id='7a5552af-aa6e-4c9b-89c4-1a7d0928aba1',token='a'.repeat(64);
function storage(){const data=new Map();return {getItem:k=>data.get(k)||null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};}
function saved(request){return {receipt:{saved:true,command:request.command,request_id:request.request_id,request},refresh:{status:'pending'}};}

test('command remains the exact same UUID and envelope across loss, edits and reopen',async()=>{
  const store=storage(),posts=[];const body={date:'2026-10-20',direction:'DEPOSIT',amount_usd:100,fx_rate:1350};
  const first=new RecordClient(async(path,options)=>{assert.equal(path,'/api/v1/commands');posts.push(JSON.parse(options.body));throw new Error('lost response');},store,()=>id);
  await assert.rejects(first.submitCommand('EXTERNAL_CASH_RECORD',body,token));
  body.amount_usd=200;
  assert.equal(first.pending.body.amount_usd,100);
  const next=new RecordClient(async(path,options)=>{
    if(path.endsWith('/effects')) return {request_id:id,status:'partial'};
    assert.equal(path,'/api/v1/commands');posts.push(JSON.parse(options.body));return saved(posts.at(-1));
  },store,()=>assert.fail('must retain UUID'));
  const result=await next.retry();
  assert.deepEqual(posts[0],posts[1]);assert.equal(posts[0].expected_target_sha256,null);
  assert.equal(result.refresh.status,'partial');assert.equal(store.getItem(PENDING_KEY),null);
});

test('verified receipt settles cash save even when effect status is temporarily unavailable',async()=>{
  const store=storage();let request;
  const first=new RecordClient(async(path,options)=>{request=JSON.parse(options.body);throw new Error('lost');},store,()=>id);
  await assert.rejects(first.submitCommand('DIVIDEND_RECORD',{net_cash_usd:9},token));
  const recovered=new RecordClient(async path=>{
    if(path.endsWith('/effects')) throw new RequestError('SERVICE_UNAVAILABLE','later',503);
    assert.equal(path,'/api/v1/receipts/'+id);return saved(request).receipt;
  },store);
  const result=await recovered.check();
  assert.equal(result.receipt.saved,true);assert.equal(result.refresh.status,'partial');assert.equal(recovered.pending,null);
});

test('definite command validation failure clears only a new, certain request',async()=>{
  const first=new RecordClient(async()=>{throw new RequestError('INVALID_COMMAND','invalid',422);},storage(),()=>id);
  await assert.rejects(first.submitCommand('AVAILABLE_CASH_CONFIRM',{},token));assert.equal(first.pending,null);
});

test('dividend unknown tax is null and an actual zero tax remains zero',()=>{
  const form={date:'2026-10-20',source_ticker:'qqqm',net_cash_usd:'9',fx_rate:'1350',gross_usd:'',withholding_usd:''};
  const unknown=cashCommandBody('DIVIDEND_RECORD',form);
  assert.equal(unknown.gross_usd,null);assert.equal(unknown.withholding_usd,null);assert.equal(unknown.source_ticker,'QQQM');
  const known=cashCommandBody('DIVIDEND_RECORD',{...form,gross_usd:'9',withholding_usd:'0'});
  assert.equal(known.withholding_usd,0);
  assert.throws(()=>cashCommandBody('DIVIDEND_RECORD',{...form,gross_usd:'9'}));
  assert.throws(()=>cashCommandBody('DIVIDEND_RECORD',{...form,net_cash_usd:''}));
});

test('cash event, zero balance confirmation and optional KRW keep their distinct meanings',()=>{
  const confirmation=cashCommandBody('AVAILABLE_CASH_CONFIRM',{date:'2026-10-20',available_cash_usd:'0',adjustment_type:'RECONCILIATION'});
  assert.equal(confirmation.available_cash_usd,0);assert.equal(confirmation.as_of_date,'2026-10-20');
  const event=cashCommandBody('EXTERNAL_CASH_RECORD',{date:'2026-10-20',direction:'DEPOSIT',amount_usd:'100',fx_rate:'1350'});
  assert.equal('amount_krw' in event,false);
});
