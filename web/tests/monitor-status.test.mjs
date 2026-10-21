import test from 'node:test';
import assert from 'node:assert/strict';
import {monitorPresentation} from '../src/monitor-status.mjs';
const ready={state:'OBSERVED_OK',observed_at:'2026-10-21T00:00:00Z',age_seconds:0,issues:[],pending_count:0,startup_mode:'SCHEDULED_NOT_CERTIFIED'};
test('only a fresh, consistent observation can show a successful check',()=>{
  assert.equal(monitorPresentation(ready).ok,true);
  for(const value of [null,{}, {...ready,age_seconds:181},{...ready,age_seconds:-1},{...ready,issues:undefined},{...ready,issues:[{code:'bad'}]},{...ready,pending_count:1}])assert.equal(monitorPresentation(value).ok,false);
});
test('stale, missing and action-required monitors never imply market or runtime readiness',()=>{
  for(const state of ['STALE','UNAVAILABLE','INVALID','ACTION_REQUIRED','ATTENTION']){
    const value=monitorPresentation({...ready,state});assert.equal(value.ok,false);assert.ok(value.message);
  }
  assert.match(monitorPresentation(ready).mode,/검증은 별도/);
});
