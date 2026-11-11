// Explicit private-copy integration. Never accepts an operating URL or mocks a saved receipt.
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const directory=path.resolve(process.argv[2]||'');
// Startup restores/verifies a real snapshot before publishing ready.json.
// Bound this initial wait; never rerun a failed financial scenario automatically.
const startupDeadline=Date.now()+15000;
while(!fs.existsSync(path.join(directory,'ready.json'))){
 if(Date.now()>=startupDeadline)throw Error('Fixture not ready; inspect its private worker log before retrying');
 Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,250);
}
const ready=JSON.parse(fs.readFileSync(path.join(directory,'ready.json'),'utf8'));
const marker=JSON.parse(fs.readFileSync(path.join(directory,'rehearsal.json'),'utf8'));
assert.equal(ready.contract,'chronos.record_rehearsal.v1');
assert.equal(marker.fixture_profile_only,true);
assert.equal(ready.nonce,marker.nonce);
const origin=new URL(ready.url);
assert.equal(origin.protocol,'http:');assert.equal(origin.hostname,'127.0.0.1');
assert.ok(!['8765','8501',''].includes(origin.port));
const result={contract:'chronos.record_rehearsal.browser.v1',steps:[],errors:[],
 harness_sha256:require('node:crypto').createHash('sha256').update(fs.readFileSync(__filename)).digest('hex'),
 production_writes:false,cloud_simulated:true,phone_device_certified:false,rpo_rto_certified:false};
async function run(){
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 const context=await browser.newContext({viewport:{width:390,height:1000},isMobile:true,hasTouch:true,serviceWorkers:'block'});
 const page=await context.newPage();page.setDefaultTimeout(20000);
 page.on('pageerror',e=>result.errors.push(e.message));
 let recordPosts=0,drop=true,saved;
 const control=async(action,method='POST')=>{
   const r=await context.request.fetch(ready.url+'/__rehearsal/'+action,{method,headers:{'X-Rehearsal-Nonce':ready.nonce}});
   assert.equal(r.status(),200);const value=await r.json();
   if(action==='proof')assert.equal(value.nonce,ready.nonce);
   return value;
 };
 const api=async(route,body)=>{
   const response=await context.request.fetch(ready.url+route,body?{method:'POST',headers:{Origin:ready.url,'Content-Type':'application/json','X-Chronos-Confirm':'record'},data:body}:{});
   return {status:response.status(),body:await response.json()};
 };
 const records=async()=>page.locator('.mobile-nav nav').getByRole('button',{name:'기록',exact:true}).click();
 const review=async()=>{
   await page.getByRole('button',{name:'내용 확인',exact:true}).click();
   assert.ok(await page.getByRole('button',{name:'확인한 내용 저장',exact:true}).isDisabled());
   await page.getByLabel('위 내용이 실제 기록할 내용임을 확인했습니다',{exact:true}).check();
 };
 try{
   const before=await control('proof','GET');result.before=before.counts;
   assert.equal(Object.keys(before.isolation_blocks_verified).length,4);
   assert.ok(Object.values(before.isolation_blocks_verified).every(value=>value===true));
   result.isolation_blocks_verified=before.isolation_blocks_verified;
   const health=await api('/api/v1/health');assert.equal(health.body.runtime.nonce,ready.nonce);
   assert.equal(health.body.writes_enabled,true);assert.equal(health.body.write_admission.code,'READY');
   await page.route('**/api/v1/records',async route=>{
     recordPosts++;
     const response=await route.fetch();
     if(drop){assert.equal(response.status(),200);saved=await response.json();assert.equal(saved.receipt.saved,true);drop=false;await route.abort('failed');}
     else await route.fulfill({response});
   });
   await page.goto(ready.url+'/app/');await page.getByRole('heading',{name:'메리츠·토스 계좌 현황'}).waitFor();
   await records();await control('fail-refresh-once');
   await page.getByLabel('티커',{exact:true}).fill('QLD');
   await page.getByLabel('매수/매도',{exact:true}).selectOption('BUY');
   await page.getByLabel('매매 유형',{exact:true}).selectOption('INVEST');
   await page.getByLabel('수량',{exact:true}).fill('1');
   await page.getByLabel('체결가 USD',{exact:true}).fill('100');
   await page.getByLabel('실제 수수료 USD · 실제 0 허용',{exact:true}).fill('0');
   await page.getByLabel('확인 환율 · 원/USD',{exact:true}).fill('1350');
   await page.getByLabel('외부 신규입금도 함께 기록합니다',{exact:true}).check();
   await review();await page.getByRole('button',{name:'확인한 내용 저장',exact:true}).click();
   await page.getByText('저장 여부 미확인',{exact:true}).waitFor();
   let proof=await control('proof','GET');
   assert.equal(proof.counts.platform_record_receipt,before.counts.platform_record_receipt+1);
   assert.equal(proof.counts.trades,before.counts.trades+3);
   assert.equal(saved.refresh.status,'partial');result.steps.push('real trade committed; reply discarded; partial derived state preserved');
   await page.reload();await page.getByRole('heading',{name:'메리츠·토스 계좌 현황'}).waitFor();await records();
   await page.getByText('저장 여부 미확인',{exact:true}).waitFor();assert.equal(recordPosts,1);
   await page.getByRole('button',{name:'저장 여부 확인',exact:true}).click();
   await page.getByText('기록은 저장됐습니다.',{exact:false}).waitFor();assert.equal(recordPosts,1);
   result.steps.push('tab reload + real GET receipt settles uncertainty without another POST');
   await context.setOffline(true);await page.getByText('연결이 끊겼습니다.',{exact:false}).first().waitFor();
   await context.setOffline(false);await page.reload();await page.getByRole('heading',{name:'메리츠·토스 계좌 현황'}).waitFor();await records();
   assert.equal(recordPosts,1);result.steps.push('mobile touch viewport offline/reconnect; no automatic resubmission');
   // Inspect and explicitly retry the original record's derived state through the real UI/API.
   await page.locator('.derived-recovery summary').click();
   await page.getByLabel('저장 확인서 ID',{exact:true}).fill(saved.receipt.request_id);
   await page.getByRole('button',{name:'기록·계산 상태 조회',exact:true}).click();
   await page.getByLabel('현재 원장을 기준으로 계산만 다시 실행합니다',{exact:true}).check();
   await page.getByRole('button',{name:'확인한 계산 갱신 실행',exact:true}).click();
   await page.getByRole('button',{name:'확인한 계산 갱신 실행',exact:true}).waitFor({state:'hidden'});
   proof=await control('proof','GET');
   assert.equal(proof.counts.trades,before.counts.trades+3);
   assert.equal(proof.counts.platform_record_receipt,before.counts.platform_record_receipt+1);
   assert.equal(proof.faults.refresh_calls,2);
   result.steps.push('explicit derived retry runs real engine without re-saving financial facts');
   const recovered=await api('/api/v1/receipts/'+saved.receipt.request_id+'/effects');
   assert.equal(recovered.status,200);result.derived_recovery_status=recovered.body.status;
   // Clock evidence is deliberately old only inside the fixture. No live backup is stopped.
   const stale=await control('stale');assert.equal(stale.code,'STALE');
   await page.getByRole('button',{name:'현금 대사',exact:true}).click();
   await page.getByLabel('실제 사용 가능 USD',{exact:true}).fill('0');
   await page.getByLabel('대사 유형',{exact:true}).selectOption('RECONCILIATION');
   await review();await page.getByRole('button',{name:'확인한 내용 저장',exact:true}).click();
   await page.getByText('백업 기준 시점이 5분을 넘어',{exact:false}).first().waitFor();
   proof=await control('proof','GET');
   assert.equal(proof.counts.platform_record_receipt,before.counts.platform_record_receipt+1);
   assert.equal(await page.getByText('저장 여부 미확인',{exact:true}).count(),0);
   const replay=await api('/api/v1/records',saved.receipt.request);
   assert.equal(replay.status,200);assert.equal(replay.body.replayed,true);
   assert.deepEqual(replay.body.receipt,saved.receipt);
   const collision=structuredClone(saved.receipt.request);collision.body.price_usd=101;
   const conflicted=await api('/api/v1/records',collision);assert.equal(conflicted.body.code,'REQUEST_ID_REUSED');
   result.steps.push('expired capture denies new cash, receipt/replay still works, changed ID payload conflicts');
   await control('fresh');await page.reload();await page.getByRole('heading',{name:'메리츠·토스 계좌 현황'}).waitFor();await records();
   await page.getByRole('button',{name:'현금 대사',exact:true}).click();
   await page.getByLabel('실제 사용 가능 USD',{exact:true}).fill('0');
   await page.getByLabel('대사 유형',{exact:true}).selectOption('RECONCILIATION');
   await review();await page.getByRole('button',{name:'확인한 내용 저장',exact:true}).click();
   await page.locator('.notice.ok').waitFor();
   proof=await control('proof','GET');assert.equal(proof.counts.platform_record_receipt,before.counts.platform_record_receipt+2);
   result.steps.push('fresh backup fixture restores explicit zero-cash save');
   const snapshot=(await api('/api/v1/briefing')).body;
   const decision={request_id:require('node:crypto').randomUUID(),operation:'DECISION',expected_state_token:snapshot.record_state.state_token,confirmed:true,
     body:{decision_date:new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Seoul'}).format(new Date()),intention:'HOLD',timing:'CONTEMPORANEOUS',topic:'actions',thesis:'격리 사본 리허설 · 실제 투자 판단 아님'}};
   const recorded=await api('/api/v1/records',decision);assert.equal(recorded.status,200);
   assert.equal(recorded.body.receipt.operation,'DECISION');
   const staleToken={...decision,request_id:require('node:crypto').randomUUID()};
   assert.equal((await api('/api/v1/records',staleToken)).body.code,'STALE_RECORD_STATE');
   proof=await control('proof','GET');assert.equal(proof.integrity,'ok');
   assert.equal(proof.counts.platform_record_receipt,before.counts.platform_record_receipt+3);
   assert.equal(proof.counts.decision_event,before.counts.decision_event+1);
   result.after=proof.counts;result.steps.push('decision commit and stale-screen rejection with unchanged row counts');
   assert.equal(result.errors.length,0);result.passed=true;result.record_posts_from_page=recordPosts;
 }catch(error){result.passed=false;result.error=String(error);throw error;}
 finally{
   fs.writeFileSync(path.join(directory,'browser-result.json'),JSON.stringify(result,null,2),{flag:'wx'});
   await context.close();await browser.close();
 }
}
run().then(()=>console.log(JSON.stringify(result))).catch(()=>{console.error('Isolated record rehearsal failed; see private browser-result.json');process.exitCode=1;});
