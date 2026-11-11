import React, {useState} from 'react';
import type {BrokerCash, BrokerPortfolio as Portfolio, BrokerPosition} from './types';

const providers = {meritz:'메리츠', toss:'토스'};
const cashLabels: Record<BrokerCash['basis'],string> = {
  MERITZ_BALANCE:'외화 잔고',
  MERITZ_ESTIMATED_BALANCE:'예상 외화 잔고',
  TOSS_BUYING_POWER:'주문 가능 금액',
};
const quantityFormat = new Intl.NumberFormat('ko-KR', {maximumFractionDigits:2});
const amountFormat = new Intl.NumberFormat('ko-KR', {minimumFractionDigits:2, maximumFractionDigits:2});

function amount(value: string|null, currency: string, mask: boolean) {
  if (value === null || !Number.isFinite(Number(value))) return '—';
  return mask ? '••••' : amountFormat.format(Number(value)) + ' ' + currency;
}

function quantity(value: string) {
  const shares = Number(value);
  if (shares !== 0 && Math.abs(shares) < 0.01) return shares < 0 ? '−0.01주 미만' : '0.01주 미만';
  return quantityFormat.format(shares) + '주';
}

function observed(value: string|null) {
  return value ? new Date(value).toLocaleString('ko-KR', {timeZone:'Asia/Seoul'}) : '미확인';
}

function positionKey(row: BrokerPosition) {
  return [row.symbol,row.currency,row.market ?? row.providers.join(',')].join('/');
}

export function BrokerPortfolio({data, mask, overview, showAll}: {
  data: Portfolio|undefined;
  mask: boolean;
  overview?: boolean;
  showAll?: () => void;
}) {
  const [selected, setSelected] = useState<string|null>(null);
  const positions = data?.positions ?? null;
  const row = positions?.find(item => positionKey(item) === selected);
  if (row && !overview) {
    return <>
      <button className="text-button" onClick={() => setSelected(null)}>← 종목 목록</button>
      <section className="panel detail">
        <h2>{row.symbol}{row.market ? ' · ' + row.market : ''}</h2>
        <p>관측 {observed(data?.last_run_at ?? null)} · {row.providers.map(code => providers[code]).join(' · ')}</p>
        <dl>
          <div><dt>보유 수량</dt><dd>{quantity(row.quantity)}</dd></div>
          <div><dt>평가액</dt><dd>{amount(row.market_value,row.currency,mask)}</dd></div>
          <div><dt>평가손익</dt><dd>{amount(row.profit_loss,row.currency,mask)}</dd></div>
          <div><dt>증권사 보고 현재가</dt><dd>{amount(row.price,row.currency,mask)}</dd></div>
          <div><dt>증권사 보고 평균 매입가</dt><dd>{amount(row.average_price,row.currency,mask)}</dd></div>
          <div><dt>총 매입금액</dt><dd>{amount(row.cost,row.currency,mask)}</dd></div>
        </dl>
      </section>
    </>;
  }
  return <>
    {overview && <section className="panel">
      <h2>메리츠·토스 계좌 현황</h2>
      <p>수집 완료 {observed(data?.last_run_at ?? null)}</p>
      <dl>
        <div><dt>보유 항목</dt><dd>{positions === null ? '미확인' : quantityFormat.format(positions.length)}</dd></div>
        {Object.entries(data?.valuation_by_currency ?? {}).sort().map(([currency,value]) =>
          <div key={'holdings-' + currency}><dt>보유자산 평가액 · {currency}</dt><dd>{amount(value,currency,mask)}</dd></div>)}
        {Object.entries(data?.reported_cash_by_currency ?? {}).sort().map(([currency,value]) =>
          <div key={'cash-' + currency}><dt>현금 조회 합계 · {currency}</dt><dd>{amount(value,currency,mask)}</dd></div>)}
        {Object.entries(data?.reported_value_by_currency ?? {}).sort().map(([currency,value]) =>
          <div key={'combined-' + currency}><dt>보유자산과 현금 조회 합계 · {currency}</dt><dd>{amount(value,currency,mask)}</dd></div>)}
      </dl>
      <p>현금 조회 합계는 메리츠 잔고와 토스 주문 가능 금액을 통화별로 더한 값입니다. 예상 잔고는 별도로 표시합니다.</p>
      <h3>현금 · 증권사 기준</h3>
      {data?.cash.length ? <dl>{data.cash.map(row =>
        <div key={row.provider + row.currency + row.basis}>
          <dt>{providers[row.provider]} · {cashLabels[row.basis]}<br/><small>{observed(row.observed_at)}</small></dt>
          <dd>{amount(row.amount,row.currency,mask)}</dd>
        </div>)}</dl> : <p role="status">현재 증권사 현금 자료를 확인할 수 없습니다.</p>}
    </section>}
    <div className="section-heading"><h2>증권사 보유종목</h2>{overview && showAll &&
      <button className="text-button" onClick={showAll}>전체 보기 →</button>}</div>
    {positions === null ? <p className="notice subtle" role="status">
      {data?.reason === 'DIFFERENT_COLLECTION_ROUNDS' ? '두 증권사의 같은 회차 자료를 기다립니다.' :
        '두 증권사의 최신 보유 자료를 확인할 수 없습니다.'}
    </p> : positions.length === 0 ? <p className="empty small">두 증권사에 보유종목이 없습니다.</p> :
      <div className="holdings broker-holdings">
        <table>
          <thead><tr><th scope="col">종목 · 증권사</th><th scope="col">수량</th><th scope="col">평가액</th><th scope="col">평가손익</th></tr></thead>
          <tbody>{(overview ? positions.slice(0,6) : positions).map(item =>
            <tr key={positionKey(item)}>
              <th scope="row">{overview ? item.symbol :
                <button className="text-button" onClick={() => setSelected(positionKey(item))}>{item.symbol}</button>}
                <small>{[item.market,...item.providers.map(code => providers[code])].filter(Boolean).join(' · ')}</small>
              </th>
              <td>{quantity(item.quantity)}</td>
              <td>{amount(item.market_value,item.currency,mask)}</td>
              <td>{amount(item.profit_loss,item.currency,mask)}</td>
            </tr>)}</tbody>
        </table>
      </div>}
    {!overview && data && (Object.keys(providers) as (keyof typeof providers)[]).map(code => {
      const holdings = data.accounts[code].holdings;
      return <details className="panel" key={code}>
        <summary>{providers[code]} 계좌 보유 · {observed(holdings.observed_at)}</summary>
        {holdings.rows === null ? <p>현재 보유 자료를 확인할 수 없습니다.</p> : holdings.rows.length === 0 ?
          <p>현재 보유종목이 없습니다.</p> :
          <dl>{holdings.rows.map((item,index) =>
            <div key={index}><dt>{item.symbol} · {quantity(item.quantity)}</dt>
              <dd>{amount(item.market_value,item.currency,mask)}<br/>
                <small>현재가 {amount(item.price,item.currency,mask)}</small></dd></div>)}</dl>}
      </details>;
    })}
  </>;
}
