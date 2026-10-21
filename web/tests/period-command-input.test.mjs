import test from 'node:test';
import assert from 'node:assert/strict';
import {periodTarget,periodCommandBody} from '../src/period-command-input.mjs';
import {RecordClient,RequestError} from '../src/record-client.mjs';

test('ISO week year boundaries and explicit month/quarter/year come from date widgets',()=>{
  assert.equal(periodTarget('PERIOD_DOCUMENT_BUILD','weekly','2027-01-01').period_key,'2026-W53');
  assert.equal(periodTarget('PERIOD_DOCUMENT_BUILD','weekly','2025-12-29').period_key,'2026-W01');
  assert.equal(periodTarget('COMMANDER_NOTE_SET','monthly','2026-10-21').kind,'PERIOD_NOTE');
  assert.equal(periodTarget('PERIOD_DOCUMENT_BUILD','quarterly','2026-10-21').period_key,'2026-Q4');
  assert.equal(periodTarget('PERIOD_DOCUMENT_BUILD','yearly','2026-10-21').period_key,'2026');
  assert.throws(()=>periodTarget('PERIOD_DOCUMENT_BUILD','monthly','2026-02-30'));
  assert.throws(()=>periodTarget('PERIOD_DOCUMENT_BUILD','daily','2026-10-21'));
});
const loaded={target:{kind:'PERIOD',period_type:'monthly',period_key:'2026-10'},value:{id:1},
  generation:{input_revision:'input-hash',content_sha256:'candidate-hash'}};
test('regeneration requires explicit confirmation and binds source and candidate',()=>{
  assert.throws(()=>periodCommandBody('PERIOD_DOCUMENT_BUILD',{regenerate:false},loaded));
  assert.throws(()=>periodCommandBody('PERIOD_DOCUMENT_BUILD',{regenerate:'true'},loaded));
  const b=periodCommandBody('PERIOD_DOCUMENT_BUILD',{regenerate:true},loaded);
  assert.equal(b.expected_input_revision,'input-hash');assert.equal(b.expected_document_sha256,'candidate-hash');
  assert.equal(periodCommandBody('PERIOD_DOCUMENT_BUILD',{}, {...loaded,value:{id:null}}).regenerate,false);
});
test('note preserves whitespace and empty is an explicit clear, never sent into auto area',()=>{
  for(const note of ['  원문\n끝  ','']){
    const b=periodCommandBody('COMMANDER_NOTE_SET',{note},loaded);
    assert.equal(b.note,note);assert.equal(b.expected_input_revision,undefined);assert.equal(b.regenerate,undefined);
  }
});
test('lost document response retains the exact command; receipt recovery never regenerates',async()=>{
  const storage={v:null,getItem(){return this.v;},setItem(k,v){this.v=v;},removeItem(){this.v=null;}};
  let q,posts=0;
  const transport=async(path,opts)=>{
    if(opts){posts++;q=JSON.parse(opts.body);throw new Error('lost');}
    if(path.endsWith('/effects'))return {request_id:'id',status:'complete',scope:'NONE'};
    return {saved:true,request_id:'id',command:q.command,request:q};
  };
  const c=new RecordClient(transport,storage,()=> 'id');
  await assert.rejects(c.submitCommand('PERIOD_DOCUMENT_BUILD',periodCommandBody('PERIOD_DOCUMENT_BUILD',{regenerate:true},loaded),'state',loaded.target,'auto-hash'));
  const reopened=new RecordClient(transport,storage);
  assert.equal(reopened.pending.body.expected_input_revision,'input-hash');
  await reopened.check();assert.equal(posts,1);assert.equal(reopened.pending,null);
});
test('stale consumed inputs after an uncertain retry settle noncommit while later auth failures remain uncertain',async()=>{
  const storage={v:null,getItem(){return this.v;},setItem(k,v){this.v=v;},removeItem(){this.v=null;}};
  let lose=true;
  const c=new RecordClient(async()=>{
    if(lose){lose=false;throw new Error('lost');}
    throw new RequestError('STALE_PERIOD_INPUTS','원자료 변경',409);
  },storage,()=> 'id');
  await assert.rejects(c.submitCommand('PERIOD_DOCUMENT_BUILD',{},'state',loaded.target,'auto-hash'));
  assert.ok(c.pending);await assert.rejects(c.retry());assert.equal(c.pending,null);
});
