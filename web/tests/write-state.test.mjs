import test from 'node:test';
import assert from 'node:assert/strict';
import {writeState} from '../src/write-state.mjs';
const capability={record_receipts_available:true,writer_available:true};
test('configured writer with stale/missing backup can retry but cannot submit new records',()=>{
  for(const admission of [undefined,{allowed:false,message:'백업 지연'}]){
    const state=writeState(true,{writes_enabled:true,write_admission:admission},capability);
    assert.equal(state.canSave,false);assert.equal(state.canRetry,true);assert.ok(state.message);
  }
  assert.equal(writeState(true,{writes_enabled:true,write_admission:{allowed:true}},capability).canSave,true);
  assert.equal(writeState(true,{writes_enabled:true,write_admission:{allowed:'false'}},capability).canSave,false);
});
test('offline, readonly and pending migration cannot save or retry',()=>{
  const health={writes_enabled:true,write_admission:{allowed:true}};
  for(const args of [[false,health,capability],[true,{...health,writes_enabled:false},capability],
    [true,health,{...capability,record_receipts_available:false}],[true,health,{...capability,writer_available:false}]]){
    assert.equal(writeState(...args).canSave,false);assert.equal(writeState(...args).canRetry,false);
  }
});
