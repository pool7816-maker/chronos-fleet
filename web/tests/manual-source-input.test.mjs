import test from 'node:test';
import assert from 'node:assert/strict';
import {webcrypto,createHash} from 'node:crypto';
import {sourcePreviewBody,sourceCandidateForm} from '../src/manual-source-input.mjs';
import {observationCommandBody} from '../src/observation-command-input.mjs';

const text='2026년 10월 ISM 제조업 PMI: 48.9';
const sha=createHash('sha256').update(text).digest('hex');
const request={keyword:'ISM_MANUFACTURING',text,observation_month:'2026-10',expected_sha256:sha};
const result={contract:'chronos.manual_source_review.v1',keyword:request.keyword,source_sha256:sha,
  observation_month:'2026-10',state:'CANDIDATE',candidate:{value:48.9,observation_month:'2026-10',source_ref:'사용자 선택 원문 SHA256 '+sha,unknown_reason:'정확 관측일·발표·확보 시각 미확인'},
  source_authenticity_verified:false,automatic_collection:false,database_used:false,database_written:false,external_network_used:false};

test('exact UTF8 bytes bind source requests; empty, large and malformed months rejected',async()=>{
  assert.deepEqual(await sourcePreviewBody(request.keyword,text,'2026-10',32768,webcrypto),request);
  assert.notEqual((await sourcePreviewBody(request.keyword,text+' ','2026-10',32768,webcrypto)).expected_sha256,sha);
  await assert.rejects(sourcePreviewBody(request.keyword,' ','2026-10',32768,webcrypto));
  await assert.rejects(sourcePreviewBody(request.keyword,'한'.repeat(12000),'2026-10',32768,webcrypto));
  await assert.rejects(sourcePreviewBody(request.keyword,text,'2026-13',32768,webcrypto));
});

test('explicit application clears old dates and keeps evidence within existing manual save contract',()=>{
  const original={value:'40',memo:'내 메모',observation_date:'2026-09-30',publication_at:'2026-10-01T12:00',retrieved_at:'2026-10-01T13:00'};
  const form=sourceCandidateForm(result,request,original);
  assert.equal(original.value,'40');assert.equal(form.memo,'내 메모');assert.equal(form.value,'48.9');
  for(const field of ['observation_date','publication_at','retrieved_at'])assert.equal(form[field],'');
  const body=observationCommandBody('MANUAL_OBSERVATION_SET',form,{target:{date:'2026-11-01',keyword:request.keyword}});
  assert.equal(body.value,48.9);assert.equal(body.provenance.source_ref,result.candidate.source_ref);
  assert.equal(body.provenance.observation_date,null);
});

test('changed source, period, indicator, ambiguous or falsely certified responses cannot populate form',()=>{
  for(const changed of [{source_sha256:'0'.repeat(64)},{keyword:'ISM_SERVICES'},{observation_month:'2026-09'},
      {state:'AMBIGUOUS'},{candidate:null},{automatic_collection:true},{source_authenticity_verified:true},
      {candidate:{...result.candidate,value:NaN}},{candidate:{...result.candidate,observation_month:'2026-09'}}])
    assert.throws(()=>sourceCandidateForm({...result,...changed},request,{}));
});
