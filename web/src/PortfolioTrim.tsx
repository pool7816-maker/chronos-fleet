import type {PortfolioTrim as TrimJudgment} from './types';

const percentage = new Intl.NumberFormat('ko-KR', {
  style: 'percent', minimumFractionDigits: 2, maximumFractionDigits: 2,
});

const koreaTime = new Intl.DateTimeFormat('ko-KR', {
  timeZone: 'Asia/Seoul', dateStyle: 'medium', timeStyle: 'short',
});

function percent(value: number | null) {
  return value === null || !Number.isFinite(value) ? '미확인' : percentage.format(value / 100);
}

export function PortfolioTrim({value, mask}: {value?: TrimJudgment; mask: boolean}) {
  const observedAt = value && Date.parse(value.observed_at);
  return <section className="panel" aria-labelledby="portfolio-trim-title">
    <h2 id="portfolio-trim-title">종목 비중 축소 검토</h2>
    {value?.state === 'READY' ? <>
      {value.rows.length === 0 && <p>현재 상한을 초과한 종목이 없습니다.</p>}
      {value.rows.map(row => <details className="trim-row" key={row.ticker}>
        <summary>
          <strong>{row.ticker} · {row.action === 'REVIEW_TRIM_TO_SOFT_MAX' ? '즉시 축소 검토' : '자연 희석 관찰'}</strong>
          <small>정책 비중 {mask ? '••••' : percent(row.current_pct)} · 실효 상한 {percent(row.limit_pct)}</small>
        </summary>
        <p>{row.reason}</p>
      </details>)}
      {value.risk_buys_blocked ? <p className="caption">위험자산 신규 매수 차단</p> :
        value.blocked_buy_tickers.length > 0 && <p className="caption">신규 매수 차단 · {value.blocked_buy_tickers.join(', ')}</p>}
      <details className="trim-evidence">
        <summary>판단에 사용한 자료</summary>
        <dl>
          <div><dt>비중 분모</dt><dd>{value.basis_label}</dd></div>
          <div><dt>운용 정책</dt><dd>{[value.policy_version, value.policy_revision].filter(Boolean).join(' / ') || '미확인'}</dd></div>
          <div><dt>정책 기준일</dt><dd>{value.policy_as_of || '미확인'}</dd></div>
          <div><dt>포트폴리오 기준일</dt><dd>{value.portfolio_as_of || '미확인'}</dd></div>
          <div><dt>QQQ 완료 세션</dt><dd>{value.price_as_of || '미확인'}</dd></div>
          {value.qld_limit_pct !== null && <div><dt>QLD 실효 상한</dt><dd>{percent(value.qld_limit_pct)}</dd></div>}
        </dl>
        {!!value.control_reasons?.length && <ul className="limitations">
          {value.control_reasons.map(reason => <li key={reason}>{reason}</li>)}
        </ul>}
      </details>
    </> : <p role="status">{value?.reason || '비중 축소 판단을 확인할 수 없습니다.'}</p>}
    {value && typeof observedAt === 'number' && Number.isFinite(observedAt) &&
      <small>판정 시각 <time dateTime={value.observed_at}>{koreaTime.format(observedAt)} KST</time></small>}
  </section>;
}
