# ══════════════════════════════════════════════════════════════════════
# collectors/yahoo.py
#
# Yahoo Finance 지표 수집 모듈
# 시장 지표, 포트폴리오 ETF, 파생 계산(구리/금 비율, USDKRW Z-Score 등)
#
# 사용법:
#   from collectors.yahoo import fetch_market, fetch_portfolio
#   market = fetch_market()       # 시장 지표 전체
#   port   = fetch_portfolio()    # 포트폴리오 ETF 전체
#
# 변경 이력:
#   2026-04-03  .normalize() 추가 — timezone-aware 인덱스로 인한
#               intersection() 실패 방지
#               WTI 이상값 필터 추가 — 선물 롤오버 스파이크 방지
#               월간 수익률 기준 수정 — iloc[0] → iloc[-22] (21 거래일)
# ══════════════════════════════════════════════════════════════════════

import json

import numpy as np
import yfinance as yf
import pandas as pd
from datetime import date, timedelta
from config import (
    MARKET_TICKERS,
    PORTFOLIO_TICKERS,
    USDKRW_ZSCORE_WINDOW,
    VIX_MA_PERIOD,
    CORR_BENCHMARK_EXCLUDED,
)

# 소스(yfinance) 종가일이 이 영업일수보다 더 지연되면 stale 경고.
# US→KST 정상 1영업일 지연 + 주말 여유 → 3 초과(=4영업일~)만 경고(false alarm 회피).
MARKET_STALE_BDAYS = 3


def _market_value(
    price,
    daily,
    source_series: str,
    closes=None,
    *,
    source: str = "yahoo",
    fetch_status: str | None = None,
    derivation_version: str | None = None,
    inputs: list[str] | None = None,
) -> dict:
    """기존 price/daily 계약을 유지하면서 lineage를 additive로 동봉한다."""
    observation_date = None
    if closes is not None and len(closes):
        try:
            observation_date = closes.index[-1].strftime("%Y-%m-%d")
        except Exception:
            observation_date = None
    return {
        "price": price,
        "daily": daily,
        "_lineage": {
            "source": source,
            "source_series": source_series,
            "observation_date": observation_date,
            "fetch_status": fetch_status or (
                "ok" if price is not None else "failed"),
            "derivation_version": derivation_version,
            "inputs_json": (
                json.dumps(inputs, ensure_ascii=False) if inputs else None),
        },
    }


def _business_days_lag(asof: date, ref: date) -> int:
    """asof(소스 종가일) ~ ref(수집일) 사이 영업일 수(월~금). 음수면 0."""
    if asof >= ref:
        return 0
    n, cur = 0, asof
    while cur < ref:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            n += 1
    return n


def _latest_price_daily(closes: pd.Series | None) -> tuple[float | None, float | None]:
    """유효 종가 시계열에서 최신가와 일등락을 분리한다.

    일부 독점 지수(^MOVE/^VIX3M)는 Yahoo ``period='5d'`` 조회가 최신 행
    하나만 반환한다. 가격은 신선한데 전일 종가가 없다는 이유로 최신가까지
    버리면 critical 신선도 게이트가 거짓 blocked 된다. 한 행이면 가격만
    채택하고 일등락만 ``None``으로 둔다.
    """
    if closes is None or len(closes) < 1:
        return None, None
    try:
        latest = float(closes.iloc[-1])
        if not np.isfinite(latest):
            return None, None
        price = round(latest, 4)
        if len(closes) < 2:
            return price, None
        prev = float(closes.iloc[-2])
        if not np.isfinite(prev) or prev == 0:
            return price, None
        daily = round((latest - prev) / prev, 6)
        return (price, daily) if np.isfinite(daily) else (price, None)
    except (TypeError, ValueError, IndexError):
        return None, None


def fetch_history(ticker: str, period: str = "1y") -> pd.Series | None:
    """
    Yahoo Finance에서 종가 시계열을 가져옵니다.

    Args:
        ticker : Yahoo Finance 티커 (예: "^VIX", "QQQ")
        period : 기간 (예: "5d", "1y", "2y")

    Returns:
        pandas Series (날짜 인덱스 정규화됨) 또는 None

    Note:
        .normalize()로 timezone 정보를 제거합니다.
        이렇게 해야 서로 다른 티커의 인덱스를 intersection()으로
        안전하게 교차할 수 있습니다.
    """
    # M1 v2026.06.26: 재시도(^MOVE 등 일시적 빈/실패 다수 해소) — 빈/예외 시
    #  최대 3회, 1·2초 백오프(실패한 티커에서만 지연 — 정상은 1회로 통과).
    import time
    last_err = None
    for _attempt in range(3):
        try:
            t    = yf.Ticker(ticker)
            hist = t.history(period=period)
            if not hist.empty:
                closes = hist["Close"]
                # ── timezone 제거 — date 레벨만 사용 ──────
                # yfinance는 timezone-aware DatetimeIndex를 반환하는데,
                # 티커마다 시간대가 다를 수 있어 intersection()이 실패할 수 있음.
                closes.index = closes.index.normalize().tz_localize(None)
                # v2026.06.16: NaN 행 제거 — yfinance 부분실패 시 최신 행이 NaN 인
                # 경우가 잦다. dropna 로 마지막 '실값' 종가만 남김(연쇄 크래시 차단).
                closes = closes.dropna()
                if not closes.empty:
                    return closes
        except Exception as e:
            last_err = e
        if _attempt < 2:
            time.sleep(1.0 * (_attempt + 1))   # 1s → 2s 백오프
    if last_err:
        print(f"  [Yahoo] 수집 오류 ({ticker}): {last_err} (재시도 3회 후)")
    return None


def fetch_ohlcv(ticker: str, period: str = "6mo") -> pd.DataFrame | None:
    """Close+Volume 시계열 (PHASE30-T2 거래량 확인용). fetch_history 와 동일한
    재시도·normalize·dropna 규약 — Volume 이 0(휴장 잔행)인 행도 제거한다."""
    import time
    last_err = None
    for _attempt in range(3):
        try:
            hist = yf.Ticker(ticker).history(period=period)
            if not hist.empty and {"Close", "Volume"} <= set(hist.columns):
                df = hist[["Close", "Volume"]].copy()
                df.index = df.index.normalize().tz_localize(None)
                df = df.dropna()
                df = df[df["Volume"] > 0]
                if not df.empty:
                    return df
        except Exception as e:
            last_err = e
        if _attempt < 2:
            time.sleep(1.0 * (_attempt + 1))
    if last_err:
        print(f"  [Yahoo] OHLCV 수집 오류 ({ticker}): {last_err} (재시도 3회 후)")
    return None


def fetch_market() -> dict:
    """
    config.py의 MARKET_TICKERS 기반으로 시장 지표를 수집합니다.
    현재가, 일일등락, 파생 지표(구리/금 비율, VIX MA, USDKRW Z-Score)도 계산합니다.

    Returns:
        {keyword: {"price": float, "daily": float}} 딕셔너리
        파생 지표는 {"price": float} 형태로 추가됨
    """
    print("\n[Yahoo 시장 지표 수집]")
    results = {}

    # ── 기본 시장 지표 수집 ──────────────────────
    for item in MARKET_TICKERS:
        keyword  = item["keyword"]
        ticker   = item["ticker"]
        label_kr = item.get("label_kr", keyword)

        closes = fetch_history(ticker, "5d")
        if closes is not None and len(closes) >= 1:
            price, daily = _latest_price_daily(closes)
            # v2026.06.16: nan 방어 (dropna 후에도 비유한 값) — None 로 강등
            if price is None:
                results[keyword] = _market_value(
                    None, None, ticker, closes, fetch_status="failed")
                print(f"  ⚠️ {label_kr} ({keyword}): nan — 미확보 처리")
                continue

            # ── M1 v2026.06.26: 소스 종가일(asof) stale → 저장 스킵 ──────────
            # yfinance 가 갱신 안 된 과거 종가를 반복 반환하면(예: ^MOVE 고정), DB 날짜를
            # today 로 위장 저장하지 않는다(stale-as-fresh 금지). 미저장 시 최신 행이
            # 실제(오래된) 날짜를 유지 → critical 날짜게이트가 정상 blocked 발동.
            # 정상 US→KST 1영업일 지연은 통과(MARKET_STALE_BDAYS 초과만 스킵).
            try:
                _asof = closes.index[-1].date()
                _lag = _business_days_lag(_asof, date.today())
            except Exception:
                _asof, _lag = None, 0
            if _lag > MARKET_STALE_BDAYS:
                results[keyword] = _market_value(
                    None, None, ticker, closes, fetch_status="degraded")
                print(f"  ⚠️ {label_kr} ({keyword}) 소스 종가일 {_asof} — {_lag}영업일 "
                      f"stale → 저장 스킵(stale-as-fresh 금지, 날짜게이트가 blocked 처리)")
                continue

            results[keyword] = _market_value(price, daily, ticker, closes)
            _daily_text = f"{daily:+.4f}" if daily is not None else "N/A(전일가 없음)"
            print(f"  {label_kr:15s} ({keyword}): {price}  ({_daily_text})")

            # ── WTI 이상값 필터 ──────────────────
            # 선물 롤오버 시점에 일시적으로 비정상 스파이크 발생 가능
            # 실제 WTI 가격이 $20 미만이거나 $200 초과인 경우는 없음
            if keyword == "WTI" and price is not None:
                if price > 200 or price < 20:
                    print(f"  ⚠️ WTI 이상값 감지 ({price:.2f}) — 저장 건너뜀")
                    results[keyword] = _market_value(
                        None, None, ticker, closes, fetch_status="degraded")
                    continue

        else:
            results[keyword] = _market_value(
                None, None, ticker, fetch_status="failed")
            print(f"  {label_kr:15s} ({keyword}): ❌ 수집 실패")

    # ── 구리/금 비율 계산 ────────────────────────
    # 경기 선행 지표: 구리가 금보다 강하면 경기 확장 신호
    copper_closes = fetch_history("HG=F", "5d")  # 구리 선물
    gold_closes   = fetch_history("GC=F", "5d")  # 금 선물

    if copper_closes is not None and gold_closes is not None:
        copper = float(copper_closes.iloc[-1])
        gold   = float(gold_closes.iloc[-1])
        if gold > 0:
            ratio = round(copper / gold, 6)
            _cg_asof = copper_closes if (
                copper_closes.index[-1] <= gold_closes.index[-1]) else gold_closes
            results["COPPER_GOLD_RATIO"] = _market_value(
                ratio, None, "HG=F/GC=F", _cg_asof, source="derived",
                derivation_version="copper_gold_ratio_v1",
                inputs=["HG=F", "GC=F"])
            print(f"  {'구리/금 비율':15s} (COPPER_GOLD_RATIO): {ratio}")

    # ── VIX 5일 이동평균 계산 ────────────────────
    # 단기 VIX 급등보다 추세를 보기 위해 MA 사용
    vix_closes = fetch_history("^VIX", f"{VIX_MA_PERIOD + 5}d")
    if vix_closes is not None and len(vix_closes) >= VIX_MA_PERIOD:
        vix_ma = round(float(vix_closes.iloc[-VIX_MA_PERIOD:].mean()), 2)
        results["VIX_MA5"] = _market_value(
            vix_ma, None, "^VIX", vix_closes, source="derived",
            derivation_version="vix_ma5_v1", inputs=["VIX"])
        print(f"  {'VIX 5일 평균':15s} (VIX_MA5): {vix_ma}")

    # ── USD/KRW Z-Score 계산 ─────────────────────
    # 현재 환율이 과거 252 거래일 대비 얼마나 높은지 표준편차로 측정
    # Z-Score > 2.0 이면 역사적으로 높은 환율 수준 (위험)
    krw_closes = fetch_history("KRW=X", "2y")
    if krw_closes is not None and len(krw_closes) >= USDKRW_ZSCORE_WINDOW:
        window_data = krw_closes.iloc[-USDKRW_ZSCORE_WINDOW:]
        mean   = float(window_data.mean())
        std    = float(window_data.std())
        latest = float(krw_closes.iloc[-1])
        if std > 0:
            zscore = round((latest - mean) / std, 4)
            results["USDKRW_ZSCORE"] = _market_value(
                zscore, None, "KRW=X", krw_closes, source="derived",
                derivation_version="usdkrw_zscore_252_v1",
                inputs=["USD/KRW"])
            print(f"  {'환율 Z-Score':15s} (USDKRW_ZSCORE): {zscore}")

    # ── 주간/월간 수익률 계산 ────────────────────
    # DXY, GLD, CPER, WTI, HYG의 1주(5 거래일), 1개월(21 거래일) 수익률
    # iloc[0] 대신 iloc[-22]를 사용 — 35d 요청 시 실제 행 수가
    # 시장 휴장일에 따라 달라지므로 명시적 거래일 기준으로 계산
    return_targets = [
        ("DXY",  "DX-Y.NYB"),
        ("GLD",  "GLD"),
        ("CPER", "CPER"),
        ("WTI",  "CL=F"),
        ("HYG",  "HYG"),
    ]
    print("\n  [주간/월간 수익률]")
    # ⚠️ WTI 는 CL=F(선물 프런트먼스) — iloc[-22] 가 다른 만기계약이면 롤오버
    #    불연속으로 1M 수익률이 과대/과소될 수 있음(예: 표시 -27.6%). GLD/DXY/CPER/HYG
    #    는 ETF/현물이라 무관. WTI_1M 영향도는 낮음(4분면 w=0.05, INFLATION_SPECIAL
    #    트리거는 +15%↑ 방향). 실제 급락 신호를 가리지 않도록 필터는 두지 않음(표시 주의).
    for keyword, ticker in return_targets:
        closes = fetch_history(ticker, "35d")
        if closes is not None and len(closes) >= 22:
            w = round((closes.iloc[-1] - closes.iloc[-6])  / closes.iloc[-6],  6)
            m = round((closes.iloc[-1] - closes.iloc[-22]) / closes.iloc[-22], 6)
            results[f"{keyword}_1W"] = _market_value(
                w, None, ticker, closes, source="derived",
                derivation_version="return_5d_v1", inputs=[keyword])
            results[f"{keyword}_1M"] = _market_value(
                m, None, ticker, closes, source="derived",
                derivation_version="return_21d_v1", inputs=[keyword])
            print(f"  {keyword:8s} 1주: {w:+.4f}  1개월: {m:+.4f}")
        elif closes is not None and len(closes) >= 6:
            # 데이터가 22개 미만이면 주간만 계산
            w = round((closes.iloc[-1] - closes.iloc[-6]) / closes.iloc[-6], 6)
            results[f"{keyword}_1W"] = _market_value(
                w, None, ticker, closes, source="derived",
                derivation_version="return_5d_v1", inputs=[keyword])
            print(f"  {keyword:8s} 1주: {w:+.4f}  1개월: ❌ 데이터 부족")

    return results


def fetch_portfolio(tickers: list | None = None) -> dict:
    """
    config.py의 PORTFOLIO_TICKERS 기반으로 ETF 분석을 수행합니다.
    수익률(1M·3M·6M), 이동평균선(20·60·120·200일), 롤링 상관계수를 계산합니다.

    Returns:
        {ticker: {price, ret_1M, ret_3M, ret_6M,
                  sma20, sma20_status, ...,
                  corr_21d, corr_63d, corr_252d}} 딕셔너리

    Note:
        상관계수는 거래일 기준 252일 (금융 1년 = 1 trading year) 사용.
        Google Finance의 TODAY()-252(캘린더 기준)와 수치가 다를 수 있으나
        거래일 기준이 금융 관례에 부합함.
    """
    print("\n[포트폴리오 ETF 분석]")
    results    = {}
    all_closes = {}   # 상관계수 계산용 전체 데이터 보관

    # ── ETF별 데이터 수집 및 계산 ───────────────
    # tickers 지정 시 해당 목록만, 없으면 config 전체 사용
    if tickers is None:
        tickers = [p["ticker"] for p in PORTFOLIO_TICKERS]

    for item in PORTFOLIO_TICKERS:
        ticker   = item["ticker"]
        label_kr = item.get("label_kr", ticker)
        if ticker not in tickers:
            continue

        # 200일선 + 252일 상관계수 계산을 위해 2년치 요청
        closes = fetch_history(ticker, "2y")
        if closes is None:
            print(f"  {ticker:6s}: ❌ 수집 실패")
            continue

        current = round(float(closes.iloc[-1]), 2)
        # v2026.06.16: nan 방어 / S2: 0·음수도 차단 (가격 1차 경계)
        if not np.isfinite(current) or current <= 0:
            print(f"  {ticker:6s}: ❌ 비정상 가격({current}) — 수집 실패 처리")
            continue
        all_closes[ticker] = closes
        # E-2: 실제 마지막 유효 종가일(dropna 후) — stale 캐시/수집 실패 적발용
        results[ticker] = {"price": current,
                           "price_asof": closes.index[-1].strftime("%Y-%m-%d")}

        # 기간별 수익률 (1개월=21 거래일, 3개월=63 거래일, 6개월=126 거래일)
        for days, label in [(21, "ret_1M"), (63, "ret_3M"), (126, "ret_6M")]:
            if len(closes) > days:
                ret = round(
                    (closes.iloc[-1] - closes.iloc[-days]) / closes.iloc[-days] * 100, 2
                )
                results[ticker][label] = ret

        # 이동평균선 판정 (20·60·120·200일)
        for period, label_p in [(20, "sma20"), (60, "sma60"),
                                 (120, "sma120"), (200, "sma200")]:
            if len(closes) >= period:
                sma   = round(float(closes.iloc[-period:].mean()), 2)
                above = closes.iloc[-1] > sma
                if above:
                    status = "✅ 추세 유지"
                elif period == 20:
                    status = "⚠️ 20선 붕괴"
                elif period == 60:
                    status = "⚠️ 60선 붕괴(주의)"
                elif period == 120:
                    status = "🚨 120선 붕괴(위험)"
                else:
                    status = "🚨 200선 붕괴(위험)"

                results[ticker][label_p]             = sma
                results[ticker][f"{label_p}_status"] = status

        # 52주(252 거래일) 고점 대비 MDD 계산
        if len(closes) >= 252:
            peak = float(closes.iloc[-252:].max())
        else:
            peak = float(closes.max())
        mdd = round((current - peak) / peak * 100, 2)
        results[ticker]["mdd_52w"] = mdd

        ret_1m = results[ticker].get("ret_1M", "-")
        sma_st = results[ticker].get("sma20_status", "")
        print(f"  {ticker:6s} ({label_kr}): ${current}  1M:{ret_1m:>7}%  MDD:{mdd:>7}%  {sma_st}")

    # ── 롤링 상관계수 계산 (SPY 기준) ───────────
    # 거래일 기준 21일·63일·252일 상관계수
    # 금융 관례: 252 거래일 = 1 trading year
    # .normalize()로 인덱스를 정규화했으므로 intersection()이 안전하게 작동함
    print("\n  [롤링 상관계수 vs SPY]")
    spy_closes   = all_closes.get("SPY")
    corr_targets = [t for t in tickers if t not in CORR_BENCHMARK_EXCLUDED]

    if spy_closes is not None:
        for ticker in corr_targets:
            if ticker not in all_closes:
                continue
            etf_closes = all_closes[ticker]

            # 공통 거래일만 사용 — 상장일 차이·거래 정지일 등 처리
            common_idx = spy_closes.index.intersection(etf_closes.index)
            if len(common_idx) < 21:
                print(f"  {ticker:6s}: ❌ 공통 데이터 부족 ({len(common_idx)}일)")
                continue

            spy_c = spy_closes[common_idx]
            etf_c = etf_closes[common_idx]

            for window, label in [(21, "corr_21d"), (63, "corr_63d"),
                                   (252, "corr_252d")]:
                if len(common_idx) >= window:
                    corr = round(float(
                        spy_c.iloc[-window:].corr(etf_c.iloc[-window:])
                    ), 3)
                    if ticker in results:
                        results[ticker][label] = corr
                    print(f"  {ticker:6s} {label}: {corr:+.3f}")
                else:
                    # 데이터가 window보다 적으면 가용한 전체로 계산 후 표시
                    corr = round(float(spy_c.corr(etf_c)), 3)
                    if ticker in results:
                        results[ticker][label] = corr
                    print(f"  {ticker:6s} {label}: {corr:+.3f} "
                          f"(⚠️ {len(common_idx)}일만 가용)")

    # ── RSP/SPY 시장내부 비율 계산 ──────────────
    # RSP(동일가중) / SPY(시가총액가중) 비율
    # 낮아지면 대형주 쏠림 — 내부 건강도 악화 신호
    rsp_closes = all_closes.get("RSP")
    if rsp_closes is not None and spy_closes is not None:
        common = rsp_closes.index.intersection(spy_closes.index)
        if len(common) >= 1:
            ratio = round(
                float(rsp_closes[common].iloc[-1] /
                      spy_closes[common].iloc[-1] * 100), 4
            )
            results["RSP_SPY_RATIO"] = {"price": ratio, "daily": None}
            print(f"\n  RSP/SPY 비율: {ratio}%")

    return results


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    market    = fetch_market()
    portfolio = fetch_portfolio()
    print("\n[완료]")
