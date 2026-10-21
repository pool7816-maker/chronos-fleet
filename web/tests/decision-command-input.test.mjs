import test from 'node:test';
import assert from 'node:assert/strict';
import {decisionCommandBody} from '../src/decision-command-input.mjs';
const loaded={value:{event_id:'de-test',latest_review:{id:3},trade_link_history:[{trade_id:1,id:7}]},active_links_sha256:'a'.repeat(64)};
test('link requires explicit trade and original candidate hash; unlink keeps latest link ID',()=>{
  assert.throws(()=>decisionCommandBody('DECISION_TRADE_LINK',{operation:'LINK',trade_id:''},loaded,[]));
  const body=decisionCommandBody('DECISION_TRADE_LINK',{operation:'LINK',trade_id:'1'},loaded,[{id:1,sha256:'b'.repeat(64)}]);
  assert.equal(body.expected_link_id,7);assert.equal(body.expected_trade_sha256,'b'.repeat(64));
  assert.throws(()=>decisionCommandBody('DECISION_TRADE_LINK',{operation:'UNLINK',trade_id:'1'},loaded));
  const unlink=decisionCommandBody('DECISION_TRADE_LINK',{operation:'UNLINK',trade_id:'1',memo:'정정'},loaded);
  assert.equal(unlink.expected_link_id,7);assert.equal(unlink.expected_trade_sha256,undefined);
});
test('review has explicit choices, signed or actual zero value, and NONE drops hidden measurement',()=>{
  const base={review_date:'2026-10-21',process_grade:'GOOD',outcome_grade:'BAD',metric:'RETURN_PCT',metric_value:'0'};
  assert.equal(decisionCommandBody('DECISION_REVIEW_RECORD',base,loaded).metric_value,0);
  assert.equal(decisionCommandBody('DECISION_REVIEW_RECORD',{...base,metric_value:'-12.5'},loaded).metric_value,-12.5);
  assert.throws(()=>decisionCommandBody('DECISION_REVIEW_RECORD',{...base,metric_value:''},loaded));
  assert.throws(()=>decisionCommandBody('DECISION_REVIEW_RECORD',{...base,process_grade:''},loaded));
  const none=decisionCommandBody('DECISION_REVIEW_RECORD',{...base,metric:'NONE',measurement_start:'old',source_ref:'old'},loaded);
  assert.equal(none.metric_value,null);assert.equal(none.measurement_start,null);assert.equal(none.source_ref,'');
  assert.equal(none.expected_review_id,3);assert.equal(none.expected_links_sha256,'a'.repeat(64));
});

// A definite initial rejection has no receipt; uncertainty from an earlier POST remains protected.
import {RecordClient,RequestError} from '../src/record-client.mjs';
test('journal unavailable clears only a certain initial request',async()=>{
  const storage={value:null,getItem(){return this.value},setItem(k,v){this.value=v},removeItem(){this.value=null}};
  let lose=false;
  const client=new RecordClient(async()=>{if(lose){lose=false;throw Error('lost response')}throw new RequestError('JOURNAL_UNAVAILABLE','journal needs verification',503)},storage,()=> 'fixed-id');
  await assert.rejects(client.submitCommand('DECISION_REVIEW_RECORD',{},'token'));
  assert.equal(client.pending,null);
  lose=true;await assert.rejects(client.submitCommand('DECISION_REVIEW_RECORD',{},'token'));
  await assert.rejects(client.retry());assert.ok(client.pending);
});
