import test from 'node:test';
import assert from 'node:assert/strict';
import {observationCommandBody,localEvidenceTime,evidenceTimeInput} from '../src/observation-command-input.mjs';
import {RecordClient} from '../src/record-client.mjs';

const fields={costs:[{code:'commission_bps'}],risks:[{code:'mdd',label:'낙폭',modes:[{code:'UNSET'},{code:'FIXED_LIMIT',requires_number:true}]}]};
const manual={target:{kind:'INDICATOR_DATE',date:'2026-10-01',keyword:'Bull-Bear Spread'}};
const constraints={target:{kind:'AS_OF_DATE',as_of_date:'2026-10-01'}};
test('manual negative and zero are numbers; missing evidence stays null',()=>{
  for(const value of ['-15.3','0']){
    const b=observationCommandBody('MANUAL_OBSERVATION_SET',{value,unknown_reason:'확보 시각 미확인'},manual,fields);
    assert.equal(b.value,Number(value));assert.equal(b.provenance.observation_date,null);
  }
  assert.throws(()=>observationCommandBody('MANUAL_OBSERVATION_SET',{value:''},manual,fields));
  assert.throws(()=>observationCommandBody('MANUAL_OBSERVATION_SET',{value:'3'},manual,fields));
});
test('evidence clock is explicitly KST, preserving unknown separately',()=>{
  assert.equal(localEvidenceTime('2026-01-01T10:00'),'2026-01-01T10:00+09:00');
  assert.equal(localEvidenceTime(''),null);
  assert.equal(evidenceTimeInput('2026-01-01T01:00:00Z'),'2026-01-01T10:00:00.000');
  assert.throws(()=>localEvidenceTime('2026-01-01T10:00Z'));
});
test('constraints do not invent a limit or confirm costs; numeric modes require value',()=>{
  const b=observationCommandBody('USER_CONSTRAINTS_SET',{commission_bps:'0',mode_mdd:'UNSET',mdd:''},constraints,fields);
  assert.equal(b.risk_policy.mdd,null);assert.equal(b.risk_modes.mdd,'UNSET');
  assert.equal(b.execution_costs.costs_configured,false);
  assert.throws(()=>observationCommandBody('USER_CONSTRAINTS_SET',{commission_bps:'0',mode_mdd:'FIXED_LIMIT',mdd:''},constraints,fields));
  assert.throws(()=>observationCommandBody('USER_CONSTRAINTS_SET',{commission_bps:true,mode_mdd:'UNSET'},constraints,fields));
  const stored=observationCommandBody('USER_CONSTRAINTS_SET',{commission_bps:'1',mode_mdd:'UNSET',mdd:'-30'},constraints,fields);
  assert.equal(stored.risk_policy.mdd,-30); // preserve an explicit legacy reference while mode stays UNSET
});
for(const command of ['MANUAL_OBSERVATION_SET','USER_CONSTRAINTS_SET'])test(command+' recovers lost response using the same request and target',async()=>{
  const storage={value:null,getItem(){return this.value;},setItem(k,v){this.value=v;},removeItem(){this.value=null;}};
  let saved;
  const client=new RecordClient(async(path,opts)=>{
    if(opts){saved=JSON.parse(opts.body);throw new Error('lost response');}
    if(path.endsWith('/effects'))return {request_id:'fixture',status:'pending'};
    return {request_id:'fixture',saved:true,command,request:saved};
  },storage,()=> 'fixture');
  const target=command==='MANUAL_OBSERVATION_SET'?manual.target:constraints.target;
  await assert.rejects(client.submitCommand(command,{memo:'원문'},'token',target,'target-hash'));
  assert.deepEqual(client.pending.target,target);
  const result=await client.check();
  assert.equal(result.refresh.status,'pending');assert.equal(client.pending,null);assert.equal(storage.value,null);
});
