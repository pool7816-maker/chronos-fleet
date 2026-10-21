import test from 'node:test';
import assert from 'node:assert/strict';
import {externalCommandBody,codePointLength} from '../src/external-command-input.mjs';
import {RecordClient} from '../src/record-client.mjs';

const options={sources:[{code:'OTHER',label:'기타'}],types:[{code:'adhoc',label:'비정기'}],max_chars:100000};
const form={source:'OTHER',report_type:'adhoc',stored_date:'2026-10-21',raw_text:'  원문\r\n<script>alert(1)</script>  ',source_ref:'',publication_known:false};
const storage=()=>({v:null,getItem(){return this.v;},setItem(k,v){this.v=v;},removeItem(){this.v=null;}});

test('raw Unicode code points and all whitespace survive, including the 100000-emoji boundary',()=>{
  const body=externalCommandBody(form,options);
  assert.equal(body.raw_text,form.raw_text);assert.equal(body.publication_at,null);assert.equal(body.source_ref,null);
  const raw='😀'.repeat(100000);assert.equal(codePointLength(raw),100000);
  assert.equal(externalCommandBody({...form,raw_text:raw},options).raw_text,raw);
  assert.throws(()=>externalCommandBody({...form,raw_text:raw+'😀'},options));
});
test('source and type require explicit canonical choices; legacy labels are read-only aliases',()=>{
  for(const patch of [{source:''},{source:'기타'},{report_type:''},{raw_text:'\n  '}])assert.throws(()=>externalCommandBody({...form,...patch},options));
});
test('publication requires an explicit structured KST time, never inferred from stored date or device timezone',()=>{
  assert.equal(externalCommandBody({...form,publication_known:true,publication_at:'2026-10-01T18:30:10'},options).publication_at,'2026-10-01T18:30:10+09:00');
  assert.throws(()=>externalCommandBody({...form,publication_known:true},options));
  assert.equal(externalCommandBody({...form,publication_known:false,publication_at:'2026-10-01T18:30'},options).publication_at,null);
});
test('session storage failure prevents any POST of a large pasted original',async()=>{
  let posts=0;const s=storage();s.setItem=()=>{throw new Error('quota');};
  const c=new RecordClient(async()=>{posts++;},s,()=> 'id');
  await assert.rejects(c.submitCommand('EXTERNAL_TEXT_ARCHIVE',externalCommandBody(form,options),'state'));
  assert.equal(posts,0);assert.equal(c.pending,null);
});
test('lost response/reopen preserves the entire original and shared request slot; GET recovery never reposts',async()=>{
  const s=storage();let q,posts=0;
  const transport=async(path,opts)=>{if(opts){posts++;q=JSON.parse(opts.body);throw new Error('lost');}
    if(path.endsWith('/effects'))return {request_id:'id',status:'complete',scope:'NONE'};
    return {saved:true,request_id:'id',command:q.command,request:q};};
  const c=new RecordClient(transport,s,()=> 'id');
  const body=externalCommandBody({...form,raw_text:'한글😀\n'.repeat(20000)},options);
  await assert.rejects(c.submitCommand('EXTERNAL_TEXT_ARCHIVE',body,'state'));
  await assert.rejects(c.submit('TRADE',{},'state'));
  const reopened=new RecordClient(transport,s);
  assert.equal(reopened.pending.body.raw_text,body.raw_text);assert.equal(reopened.pending.expected_target_sha256,null);
  await reopened.check();assert.equal(posts,1);assert.equal(s.v,null);assert.equal(reopened.pending,null);
});
test('a mismatched saved original cannot settle an uncertain request',async()=>{
  const s=storage();let q;
  const c=new RecordClient(async(path,opts)=>{if(opts){q=JSON.parse(opts.body);throw new Error('lost');}
    return {saved:true,request_id:'id',request:{...q,body:{...q.body,raw_text:'different'}}};},s,()=> 'id');
  await assert.rejects(c.submitCommand('EXTERNAL_TEXT_ARCHIVE',externalCommandBody(form,options),'state'));
  await assert.rejects(c.check());assert.ok(c.pending);assert.ok(s.v);
});
