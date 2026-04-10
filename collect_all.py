# ══════════════════════════════════════════════════════════════════════
# collect_all.py
#
# 크로노스 함대 — 전체 데이터 수집 통합 실행 파일
#
# 기존 collect_indicators.py를 대체합니다.
# 각 collector 모듈을 순서대로 실행하고 DB에 저장합니다.
#
# 사용법:
#   python collect_all.py          # 전체 수집 + DB 저장
#   python collect_all.py --dry    # DB 저장 없이 수집만 (테스트용)
# ══════════════════════════════════════════════════════════════════════

import sys
import pytz
from datetime import datetime

from collectors.fred        import fetch_all as fred_fetch_all
from collectors.yahoo       import fetch_market, fetch_portfolio
from collectors.cboe        import fetch_all as cboe_fetch_all
from collectors.fear_greed  import fetch_all as fg_fetch_all
from database import (
    init_db,
    save_indicators,
    save_portfolio,
    save_put_call,
    save_qqq_sma,
    get_connection,
    get_active_tickers,
)
from analyzers.sma          import check_qqq_sma
from config                 import TIMEZONE


def collect_all(save_to_db: bool = True) -> dict:
    """
    전체 지표를 수집하고 DB에 저장합니다.

    Args:
        save_to_db : False이면 수집만 하고 저장하지 않음 (테스트용)

    Returns:
        수집된 전체 데이터 딕셔너리
    """
    kst   = pytz.timezone(TIMEZONE)
    today = datetime.now(kst).strftime("%Y-%m-%d")

    # ── 0. 수집 대상 티커 동적 결정 ──────────────────────────────
    from config import PORTFOLIO_TICKERS
    base_tickers   = [p["ticker"] for p in PORTFOLIO_TICKERS]
    active_tickers = get_active_tickers()
    target_tickers = list(set(base_tickers + active_tickers))
    print(f"📡 수집 대상: {len(target_tickers)}종 ({', '.join(sorted(target_tickers))})")

    print(f"{'═'*60}")
    print(f"크로노스 함대 — 전체 지표 수집")
    print(f"실행 시각: {datetime.now(kst).strftime('%Y-%m-%d %H:%M KST')}")
    print(f"{'═'*60}")

    # ── 1. FRED 지표 수집 ────────────────────────
    fred_data = fred_fetch_all()

    # ── 2. Yahoo 시장 지표 수집 ──────────────────
    yahoo_data = fetch_market()

    # REAL_RATE = TNX - T10YIE (실질금리)
    # TNX는 Yahoo에서, T10YIE는 FRED에서 수집
    tnx    = yahoo_data.get("TNX", {}).get("price")
    t10yie = fred_data.get("T10YIE")
    if tnx and t10yie:
        real_rate = round(tnx - t10yie, 4)
        yahoo_data["REAL_RATE"] = {"price": real_rate, "daily": None}
        print(f"\n  실질금리 (REAL_RATE): {real_rate}")

    # ── 3. 포트폴리오 ETF 분석 ───────────────────
    portfolio_data = fetch_portfolio(tickers=target_tickers)

    # ── 4. CBOE 풋콜·SKEW 수집 ───────────────────
    cboe_data = cboe_fetch_all()

    # ── 5. Fear & Greed 수집 ─────────────────────
    fg_data = fg_fetch_all()

    # ── 6. QQQ SMA 판정 ──────────────────────────
    from analyzers.sma import check_qqq_sma
    sma_data = check_qqq_sma()

    # ── 7. DB 저장 ────────────────────────────────
    if save_to_db:
        print(f"\n{'─'*40}")
        print("[DB 저장 시작]")
        init_db()
        save_indicators(today, fred_data, yahoo_data, fg_data)

        # SKEW를 market_indicators에도 저장 (히스테리시스 판정용)
        if cboe_data.get("SKEW"):
            con = get_connection()
            con.execute(
                "INSERT OR REPLACE INTO market_indicators (date, keyword, value) VALUES (?, 'SKEW', ?)",
                (today, cboe_data["SKEW"])
            )
            con.commit()
            con.close()

        save_portfolio(today, portfolio_data)
        save_put_call(today, cboe_data)
        save_qqq_sma(today, sma_data)
        print("[DB 저장 완료]")
    else:
        print("\n[--dry 모드: DB 저장 생략]")

    print(f"\n{'═'*60}")
    print("수집 완료")
    print(f"{'═'*60}")

    # 전체 수집 결과를 하나로 합쳐서 반환
    return {
        "date":      today,
        "fred":      fred_data,
        "yahoo":     yahoo_data,
        "portfolio": portfolio_data,
        "cboe":      cboe_data,
        "fg":        fg_data,
        "sma":       sma_data,
    }


# ── 메인 실행 ────────────────────────────────
if __name__ == "__main__":
    # --dry 옵션: 수집만 하고 DB 저장 안 함
    dry_run = "--dry" in sys.argv
    collect_all(save_to_db=not dry_run)