import test from 'node:test';
import assert from 'node:assert/strict';
import {previewBrokerTrade} from '../src/broker-trade-preview.mjs';

const draft={command:'BROKER_MERITZ_TRADE_IMPORT',target:{kind:'NEW'},body:{review_id:'fixture',reason:'reviewed'},
  expected_state_token:'a'.repeat(64),expected_target_sha256:null};

for(const command of ['BROKER_MERITZ_TRADE_IMPORT','BROKER_TOSS_TRADE_IMPORT','BROKER_FX_DAY_IMPORT','BROKER_FX_DAY_REVISE'])test(`${command} preview binds the exact reviewed source before a separate explicit save`,async()=>{
  const requests=[];
  const result=await previewBrokerTrade(async(path,options)=>{
    assert.equal(path,'/api/v1/command-preview');assert.equal(options.headers['X-Chronos-Confirm'],'record');
    const request=JSON.parse(options.body);requests.push(request);
    return {request,after:{review_sha256:'b'.repeat(64),settlement:{quantity:'2'}}};
  },{...draft,command});
  assert.equal(requests.length,2);
  assert.equal(requests[0].body.expected_review_sha256,undefined);
  assert.equal(result.body.expected_review_sha256,'b'.repeat(64));
  assert.equal(draft.body.expected_review_sha256,undefined);
});

test('a mismatched echo or changed second preview cannot enable submission',async()=>{
  await assert.rejects(()=>previewBrokerTrade(async()=>({request:{},after:{review_sha256:'b'.repeat(64)}}),draft));
  let calls=0;
  await assert.rejects(()=>previewBrokerTrade(async(_,options)=>({request:JSON.parse(options.body),
    after:{review_sha256:(++calls===1?'b':'c').repeat(64)}}),draft));
});
