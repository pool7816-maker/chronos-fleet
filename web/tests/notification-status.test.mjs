import test from 'node:test';
import assert from 'node:assert/strict';
import {notificationPresentation as view} from '../src/notification-status.mjs';
const counts=Object.fromEntries(['WAITING','INFLIGHT','ACCEPTED','RETRY','REJECTED','UNKNOWN','ACKNOWLEDGED','FILTERED'].map(k=>[k,0]));
test('missing/stale/invalid cannot suggest phone delivery',()=>{
  assert.match(view(null).message,/준비/);assert.match(view({state:'STALE'}).message,/확인/);
  assert.match(view({state:'OBSERVED',counts,age_seconds:181}).message,/확인/);
  assert.match(view({state:'OBSERVED',counts:{...counts,UNKNOWN:-1},age_seconds:0}).message,/확인/);
});
test('unknown delivery and heartbeat are separate; arbitrary fields never displayed',()=>{
  const result=view({state:'OBSERVED',age_seconds:0,counts:{...counts,ACCEPTED:2,UNKNOWN:1},
    heartbeat:{status:'WITHHELD'},secret:'do-not-display'});
  assert.match(result.message,/확인/);assert.match(result.details.join(' '),/불명 1건/);
  assert.match(result.details.join(' '),/보류/);assert.ok(!JSON.stringify(result).includes('do-not-display'));
});
