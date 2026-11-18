// Explicit localhost QA. All financial POSTs below are intercepted in the browser.
const {chromium}=require('playwright');
const fs=require('fs');
const path=require('path');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const output=path.join(root,'logs','ui-preview');
const url=process.env.CHRONOS_UI_QA_URL || 'http://127.0.0.1:9016/app/';
if(!url.startsWith('http://127.0.0.1:'))throw Error('QA requires owned localhost preview');
const fixture=JSON.parse(fs.readFileSync(path.join(output,'snapshot.json'),'utf8'));
const perf=JSON.parse(fs.readFileSync(path.join(output,'performance.json'),'utf8'));
const brokerPosition={symbol:'TEST',currency:'USD',market:'US',quantity:'1.25',market_value:'250',price:'200',
  average_price:'160',cost:'200',profit_loss:'50',providers:['meritz']};
const brokerFixture={status:'CURRENT',reason:null,last_run_at:'2026-06-01T12:00:00+09:00',
  positions:[brokerPosition],valuation_by_currency:{USD:'250'},reported_cash_by_currency:{USD:'80'},
  reported_value_by_currency:{USD:'330'},
  cash:[{provider:'meritz',basis:'MERITZ_BALANCE',currency:'USD',amount:'80',observed_at:'2026-06-01T12:00:00+09:00'}],
  accounts:{meritz:{holdings:{rows:[brokerPosition],observed_at:'2026-06-01T12:00:00+09:00'}},
    toss:{holdings:{rows:[],observed_at:'2026-06-01T12:00:00+09:00'}}}};
const trimFixture={state:'READY',observed_at:'2026-06-01T03:00:00Z',
  policy_as_of:'2026-06-01',portfolio_as_of:'2026-06-01',price_as_of:'2026-05-29',
  policy_version:'satellite_bucket_v2.1',basis_label:'정책 포트폴리오 총 평가액',reason:null,
  rows:[{ticker:'TEST',current_pct:26.34,limit_pct:15,action:'REVIEW_TRIM_TO_SOFT_MAX',
    reason:'실효 상한 초과폭 기준 충족'}],judgment_sha256:'a'.repeat(64),
  qld_limit_pct:15,risk_buys_blocked:true,blocked_buy_tickers:['TEST'],control_reasons:['시장 위기 제한']};
const result={layouts:[],interactions:[],errors:[],production_writes:false};
async function run(){
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try{
  result.browser=browser.version();
  const actual=await browser.newContext({viewport:{width:1360,height:1000}});
  const page=await actual.newPage();page.on('pageerror',e=>result.errors.push(e.message));
  await page.goto(url);await page.getByRole('heading',{name:'메리츠·토스 계좌 현황'}).waitFor();
  await page.screenshot({path:path.join(output,'desktop.png'),fullPage:true});
  for(const width of [320,390,736,1024,1360]){
   await page.setViewportSize({width,height:1100});
   const nav=width<=760?'.mobile-nav nav':'.sidebar nav';
   for(const name of ['브리핑','종목','성과','기록','운영 확인']){
    await page.locator(nav).getByRole('button',{name,exact:true}).click();
    await page.waitForTimeout(80);
    const size=await page.evaluate(()=>({client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));
    assert.ok(size.scroll<=size.client+1,JSON.stringify({width,name,size}));result.layouts.push({width,name,...size});
   }
  }
  await page.setViewportSize({width:390,height:1000});
  await page.locator('.mobile-nav nav').getByRole('button',{name:'브리핑',exact:true}).click();
  await page.screenshot({path:path.join(output,'mobile.png'),fullPage:true});
  await page.locator('.mobile-nav nav').getByRole('button',{name:'성과',exact:true}).click();
  await page.getByRole('button',{name:'임의 기간',exact:true}).click();
  await page.getByLabel('시작일',{exact:true}).fill('2026-06-01');
  await page.getByLabel('종료일',{exact:true}).fill('2026-06-10');
  await page.getByRole('button',{name:'기간 적용',exact:true}).click();
  await page.getByText('요청 2026-06-01 ~ 2026-06-10',{exact:false}).waitFor();
  result.interactions.push('real readonly custom period');
  await page.getByRole('button',{name:'연도별',exact:true}).click();
  await page.getByLabel('조회 연도',{exact:true}).waitFor();
  result.interactions.push('annual selector');
  const before=await page.locator('.panel').first().textContent();
  await actual.setOffline(true);await page.getByText('연결이 끊겼습니다.',{exact:false}).first().waitFor();
  assert.ok(before);result.interactions.push('offline last-view warning');await actual.setOffline(false);
  await actual.close();

  // No actual server write path is invoked. This context has only synthetic transport responses.
  const context=await browser.newContext({viewport:{width:390,height:1100},serviceWorkers:'block'});
  const mock=await context.newPage();mock.on('pageerror',e=>result.errors.push(e.message));
  let posts=0,brokerReads=0,mode='lost',saved=null,trimRead=trimFixture;
  await mock.route('**/api/v1/health',r=>r.fulfill({json:{writes_enabled:true}}));
  await mock.route('**/api/v1/briefing',r=>r.fulfill({json:{...fixture,broker_current_portfolio:brokerFixture,portfolio_trim:trimRead,
    capability:{...fixture.capability,schema_version:12,record_receipts_available:true,writer_available:true}}}));
  await mock.route('**/api/v1/broker-activity',r=>{
   brokerReads++;
   return r.fulfill({json:{through:'2026-06-01',published_at:null,current:false,matched_count:1,rows:[{
    '기준일':'2026-06-01','증권사':'토스','유형':'배당','종목':'TEST','방향':'—','수량':'—',
    '체결 단가':'미확인','통화':'USD','보고 금액':'21.00','보고 순액':'19.00',
    '보고 원화액':'미확인','환전 환율':'미확인','원천':'토스 정산 거래','일자 기준':'결제일(KST)','대조 상태':'동일 조건 원장 후보 없음',
   }]}});
  });
  await mock.route('**/api/v1/performance?*',r=>r.fulfill({json:perf}));
  await mock.route('**/api/v1/records',async r=>{
   posts++;const request=r.request().postDataJSON();saved={contract:'chronos.platform.record.v1',saved:true,request_id:request.request_id,request};
   if(mode==='lost')return r.abort('failed');
   if(mode==='stale')return r.fulfill({status:409,json:{code:'STALE_RECORD_STATE',message:'다른 화면의 기록이 바뀌었습니다. 새 자료로 확인하세요.'}});
   return r.fulfill({json:{receipt:saved,refresh:{status:'partial'}}});
  });
  await mock.route('**/api/v1/receipts/*',r=>r.fulfill({json:saved}));
  async function records(){await mock.locator('.mobile-nav nav').getByRole('button',{name:'기록',exact:true}).click();}
  async function prepareTrade(){
   await mock.getByLabel('티커',{exact:true}).fill('QQQM');
   await mock.getByLabel('매수/매도',{exact:true}).selectOption('BUY');
   await mock.getByLabel('매매 유형',{exact:true}).selectOption('INVEST');
   await mock.getByLabel('수량',{exact:true}).fill('2');
   await mock.getByLabel('체결가 USD',{exact:true}).fill('100');
   await mock.getByLabel('실제 수수료 USD · 실제 0 허용',{exact:true}).fill('0');
   await mock.getByLabel('확인 환율 · 원/USD',{exact:true}).fill('1350');
   await mock.getByRole('button',{name:'내용 확인',exact:true}).click();
   assert.ok(await mock.getByRole('button',{name:'확인한 내용 저장',exact:true}).isDisabled());
   await mock.getByLabel('위 내용이 실제 기록할 내용임을 확인했습니다',{exact:true}).check();
  }
  await mock.goto(url);
  await mock.getByText('80.00 USD',{exact:true}).first().waitFor();
  await mock.getByText('330.00 USD',{exact:true}).waitFor();
  await mock.getByText('1.25주',{exact:true}).waitFor();
  await mock.setViewportSize({width:320,height:1100});
  const trim=mock.getByRole('region',{name:'종목 비중 축소 검토'});
  await trim.getByText('TEST · 즉시 축소 검토',{exact:true}).click();
  await trim.getByText('정책 비중 26.34% · 실효 상한 15.00%',{exact:true}).waitFor();
  await trim.getByText('실효 상한 초과폭 기준 충족',{exact:true}).waitFor();
  await trim.getByText('판단에 사용한 자료',{exact:true}).click();
  await trim.getByText('정책 포트폴리오 총 평가액',{exact:true}).waitFor();
  await trim.getByText('시장 위기 제한',{exact:true}).waitFor();
  assert.equal(await trim.locator('time').getAttribute('datetime'),trimFixture.observed_at);
  assert.match(await trim.locator('time').textContent(),/KST$/);
  assert.ok(await mock.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1));
  await mock.getByRole('button',{name:'금액 숨기기',exact:true}).click();
  await mock.getByText('••••',{exact:true}).first().waitFor();
  assert.equal(await mock.getByText('80.00 USD',{exact:true}).count(),0);
  result.interactions.push('broker quantity and amount mask');
  await trim.getByText('정책 비중 •••• · 실효 상한 15.00%',{exact:true}).waitFor();
  trimRead={...trimFixture,state:'UNAVAILABLE',reason:'현재 판단 자료 확인 중'};
  await mock.getByRole('button',{name:'새로고침',exact:true}).click();
  await trim.getByText('현재 판단 자료 확인 중',{exact:true}).waitFor();
  assert.equal(await trim.getByText('TEST · 즉시 축소 검토',{exact:true}).count(),0);
  assert.equal(await trim.getByText('현재 상한을 초과한 종목이 없습니다.',{exact:true}).count(),0);
  trimRead={...trimFixture,rows:[]};
  await mock.getByRole('button',{name:'새로고침',exact:true}).click();
  await trim.getByText('현재 상한을 초과한 종목이 없습니다.',{exact:true}).waitFor();
  await context.setOffline(true);
  await trim.getByText('비중 축소 판단을 확인할 수 없습니다.',{exact:true}).waitFor();
  await context.setOffline(false);
  await mock.getByRole('button',{name:'새로고침',exact:true}).click();
  await trim.getByText('현재 상한을 초과한 종목이 없습니다.',{exact:true}).waitFor();
  await mock.setViewportSize({width:390,height:1100});
  result.interactions.push('policy trim source, mask, unavailability and offline judgment at 320px');
  assert.equal(brokerReads,0);
  await records();
  await mock.getByText('토스 · 배당 · TEST',{exact:true}).waitFor();
  assert.equal(brokerReads,1);
  assert.equal(await mock.getByText('보고 금액 •••• · 보고 순액 ••••',{exact:true}).count(),1);
  result.interactions.push('broker activity loads on records only and respects amount mask');
  assert.equal(await mock.getByLabel('매수/매도',{exact:true}).inputValue(),'');
  assert.equal(await mock.getByLabel('매매 유형',{exact:true}).inputValue(),'');
  assert.ok(!await mock.getByLabel('외부 신규입금도 함께 기록합니다',{exact:true}).isChecked());
  await prepareTrade();await mock.getByRole('button',{name:'확인한 내용 저장',exact:true}).click();
  await mock.getByText('저장 여부 미확인',{exact:true}).waitFor();assert.equal(posts,1);
  await mock.reload();await mock.getByRole('heading',{name:'메리츠·토스 계좌 현황'}).waitFor();await records();
  await mock.getByText('저장 여부 미확인',{exact:true}).waitFor();assert.equal(posts,1);
  await mock.getByRole('button',{name:'저장 여부 확인',exact:true}).click();
  await mock.getByText('저장 확인서를 확인했습니다.',{exact:true}).waitFor();assert.equal(posts,1);
  result.interactions.push('lost response + tab reload + GET receipt, zero duplicate POSTs');
  mode='stale';await prepareTrade();await mock.getByRole('button',{name:'확인한 내용 저장',exact:true}).click();
  await mock.getByText('다른 화면의 기록이 바뀌었습니다.',{exact:false}).waitFor();
  assert.equal(await mock.getByRole('button',{name:'확인한 내용 저장',exact:true}).count(),0);
  result.interactions.push('stale form invalidation and fresh snapshot');
  mode='partial';await mock.getByRole('button',{name:'현금 대사',exact:true}).click();
  await mock.getByLabel('실제 사용 가능 USD',{exact:true}).fill('0');
  await mock.getByLabel('대사 유형',{exact:true}).selectOption('RECONCILIATION');
  await mock.getByRole('button',{name:'내용 확인',exact:true}).click();
  await mock.getByLabel('위 내용이 실제 기록할 내용임을 확인했습니다',{exact:true}).check();
  await mock.getByRole('button',{name:'확인한 내용 저장',exact:true}).click();
  await mock.getByText('기록은 저장됐습니다.',{exact:false}).waitFor();
  assert.equal(saved.request.body.cash_usd,0);result.interactions.push('explicit zero cash + saved partial');
  await mock.getByRole('button',{name:'판단 기록',exact:true}).click();
  await mock.getByLabel('판단 방향',{exact:true}).selectOption('HOLD');
  await mock.getByLabel('기록 시점',{exact:true}).selectOption('CONTEMPORANEOUS');
  await mock.getByLabel('판단 주제',{exact:true}).selectOption('actions');
  await mock.getByLabel('판단 근거',{exact:true}).fill('<script>alert("test")</script> 사용자 판단');
  await mock.getByRole('button',{name:'내용 확인',exact:true}).click();
  await mock.getByLabel('위 내용이 실제 기록할 내용임을 확인했습니다',{exact:true}).check();
  await mock.getByRole('button',{name:'확인한 내용 저장',exact:true}).click();
  await mock.getByText('기록은 저장됐습니다.',{exact:false}).waitFor();
  assert.equal(saved.request.operation,'DECISION');result.interactions.push('decision codes + escaped original text');
  await context.close();assert.deepEqual(result.errors,[]);
 }finally{await browser.close();fs.writeFileSync(path.join(output,'browser-result.json'),JSON.stringify(result,null,2));}
 console.log(JSON.stringify(result));
}
run().catch(e=>{console.error(e);process.exitCode=1;});
