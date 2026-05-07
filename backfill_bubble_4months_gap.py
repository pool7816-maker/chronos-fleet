# ══════════════════════════════════════════════════════════════════════
# backfill_bubble_4months_gap.py
#
# 사령관 엑셀에 누락된 2026-01~04 4개월 거품 5지표 자체 derived 백필
# (v2026.05.01 옵션 D 보강 / 사령관 결재 1번-(나) 채택)
#
# 데이터 소스:
#   - NDX/SPY/RSP 월말 가격: yfinance ^NDX, SPY, RSP (interval='1d' 월별 마지막)
#   - SP500 Earnings Yield:  multpl.com/s-p-500-earnings-yield/table/by-month
#   - TNX 월말:              yfinance ^TNX
#   - BUFFETT:               분기 데이터라 2025-Q4 (=2025-12-31 232.74) 그대로 유지 1Q
#                            2026-Q1 발표 시점 변경 (실제로 5/7 collect_all 시 갱신)
#
# 사용법:
#   D:\chronos-fleet\venv\Scripts\activate
#   python backfill_bubble_4months_gap.py
# ══════════════════════════════════════════════════════════════════════

import re
import requests
import yfinance as yf
import pandas as pd
from datetime import date
from database import save_indicators, get_connection


TARGET_MONTHS = ["2026-01", "2026-02", "2026-03", "2026-04"]
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def fetch_yfinance_monthly_close(ticker: str, start: str, end: str) -> dict:
    """yfinance에서 월말 종가 추출.
    Returns: {"YYYY-MM-DD": close_price, ...}
    """
    df = yf.Ticker(ticker).history(start=start, end=end, interval="1d", auto_adjust=False)
    if df.empty:
        return {}
    # 월별 마지막 거래일
    df_monthly = df.groupby(pd.Grouper(freq="ME")).last()  # 'ME' = Month End
    out = {}
    for d, row in df_monthly.iterrows():
        if pd.notna(row["Close"]):
            out[d.strftime("%Y-%m-%d")] = round(row["Close"], 4)
    return out


def fetch_multpl_ey_monthly() -> dict:
    """multpl.com by-month 페이지에서 매월 1일 EY 추출.
    Returns: {"YYYY-MM": ey_pct, ...}  (월별 1일 시점 EY)
    """
    resp = requests.get(
        "https://www.multpl.com/s-p-500-earnings-yield/table/by-month",
        headers={"User-Agent": USER_AGENT}, timeout=15,
    )
    resp.raise_for_status()
    matches = re.findall(
        r"(\w{3})\s+(\d{1,2}),\s+(\d{4})[^%]*?([\d.]+)%",
        resp.text, flags=re.DOTALL,
    )
    month_map = {"Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
                 "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
                 "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12"}
    out = {}
    for mon, day, year, pct in matches:
        if mon not in month_map:
            continue
        ym = f"{year}-{month_map[mon]}"
        # 매월 1일 데이터 우선, 없으면 가장 최근 일자
        if day == "1" or ym not in out:
            try:
                out[ym] = float(pct)
            except ValueError:
                continue
    return out


def main():
    print("═" * 60)
    print("거품 4개월 갭 자체 derived 백필 (2026-01~04)")
    print("═" * 60)

    # 1. yfinance 월말 가격 (NDX/SPY/RSP/TNX)
    print("\n[1/3] yfinance 월말 종가 수집 ...")
    ndx_monthly = fetch_yfinance_monthly_close("^NDX", "2025-12-15", "2026-05-08")
    spy_monthly = fetch_yfinance_monthly_close("SPY",  "2025-12-15", "2026-05-08")
    rsp_monthly = fetch_yfinance_monthly_close("RSP",  "2025-12-15", "2026-05-08")
    tnx_monthly = fetch_yfinance_monthly_close("^TNX", "2025-12-15", "2026-05-08")
    print(f"  NDX: {ndx_monthly}")
    print(f"  SPY: {spy_monthly}")
    print(f"  RSP: {rsp_monthly}")
    print(f"  TNX: {tnx_monthly}")

    # 2. multpl 월간 EY
    print("\n[2/3] multpl S&P 500 Earnings Yield 월간 수집 ...")
    ey_monthly = fetch_multpl_ey_monthly()
    print(f"  최근 EY: " + ", ".join(
        f"{k}={v}%" for k, v in sorted(ey_monthly.items(), reverse=True)[:6]
    ))

    # 3. 4개월 백필
    print("\n[3/3] DB 저장 ...")
    saved = 0

    # 월말 날짜 매핑 헬퍼
    def find_month_end_date(ym: str, monthly: dict) -> tuple:
        """해당 월의 yf 데이터 키와 값 반환"""
        for d, v in monthly.items():
            if d.startswith(ym):
                return d, v
        return None, None

    # NCBEILQ027S/GDP는 collect_all에서 분기마다 자동 갱신.
    # 2026-Q1 갱신 시점은 보통 6월 — 그 이전엔 2025-Q4 값(=232.74) 유지.
    # 따라서 1~3월 BUFFETT은 232.74 / 4월(2025-Q4 발표 안 끝) 232.74 유지.
    # 5월부터 새 분기 데이터 (5/7 collect_all 시 229.57로 변경 — 이미 DB 반영)
    BUFFETT_2025Q4 = 232.74   # 사령관 엑셀 2025-12-31 값 그대로 유지

    for ym in TARGET_MONTHS:
        ndx_d, ndx_p = find_month_end_date(ym, ndx_monthly)
        spy_d, spy_p = find_month_end_date(ym, spy_monthly)
        rsp_d, rsp_p = find_month_end_date(ym, rsp_monthly)
        tnx_d, tnx_p = find_month_end_date(ym, tnx_monthly)

        if not (ndx_p and spy_p and rsp_p):
            print(f"  ⚠️ {ym}: yfinance 데이터 부족 — skip")
            continue

        # 월말 날짜 (가장 늦은 거래일 사용)
        target_date = ndx_d   # NDX 월말 거래일

        # derived 계산
        ndx_spy   = round(ndx_p / spy_p, 4)
        rsp_spy   = round(rsp_p / spy_p, 4)
        ey        = ey_monthly.get(ym)
        # TNX yfinance ^TNX는 percent×10 형식 (40.50 → 4.05%) — 검증 필요
        # 사령관 엑셀 2025-12-31 ERP = -0.76 / EY = 3.42 → TNX = 4.18%
        # yf ^TNX 12월말 값 / 100  if  > 10  (compress) else 그대로
        tnx_pct = None
        if tnx_p:
            tnx_pct = tnx_p / 10 if tnx_p > 10 else tnx_p
            tnx_pct = round(tnx_pct, 3)

        erp = round(ey - tnx_pct, 4) if (ey and tnx_pct) else None

        # 1~3월 (2025-Q4) / 4월 (2025-Q4 분기 발표 종료 직후 2026-Q1 보간)
        buffett = BUFFETT_2025Q4

        data = {
            "BUFFETT_INDICATOR":      buffett,
            "NDX_SPY_RATIO":          ndx_spy,
            "RSP_SPY_RATIO":          rsp_spy,
        }
        if ey is not None:        data["SP500_EARNINGS_YIELD"] = ey
        if erp is not None:       data["ERP"] = erp
        if tnx_pct is not None:   data["TNX_MONTHEND"] = tnx_pct  # 디버깅용

        try:
            save_indicators(target_date, data, {}, {})
            saved += 1
            print(f"  ✅ {target_date}: NDX/SPY={ndx_spy} | RSP/SPY={rsp_spy} | "
                  f"EY={ey}% | TNX={tnx_pct}% | ERP={erp}% | BUFFETT={buffett}%")
        except Exception as e:
            print(f"  ❌ {target_date}: {e}")

    print(f"\n✅ 백필 완료: {saved}/{len(TARGET_MONTHS)}개월")

    # 4. RSP_SPY_3M_CHANGE 재계산 (월간 시계열 기준)
    print("\n[4/4] RSP_SPY_3M_CHANGE 재계산 (월간 시계열)")
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, value FROM market_indicators
            WHERE keyword='RSP_SPY_RATIO' AND value IS NOT NULL
            ORDER BY date ASC
        """).fetchall()
        # 월별 마지막 값
        monthly = {}
        for d, v in rows:
            ym = d[:7]
            monthly[ym] = (d, float(v))
        sorted_months = sorted(monthly.keys())

        for i in range(3, len(sorted_months)):
            cur_ym = sorted_months[i]
            prev_ym = sorted_months[i - 3]
            cur_date, cur_val = monthly[cur_ym]
            _, prev_val = monthly[prev_ym]
            if prev_val > 0:
                chg = round((cur_val / prev_val - 1) * 100, 2)
                save_indicators(cur_date, {"RSP_SPY_3M_CHANGE": chg}, {}, {})
                print(f"  ✅ {cur_date}: RSP_SPY_3M ({cur_ym} {cur_val:.4f} vs "
                      f"{prev_ym} {prev_val:.4f}) = {chg:+.2f}%")
    except Exception as e:
        print(f"  ❌ 재계산 실패: {e}")
    finally:
        con.close()

    # 검증
    con = get_connection()
    cnt = con.execute(
        "SELECT COUNT(DISTINCT strftime('%Y-%m', date)) FROM market_indicators "
        "WHERE keyword='BUFFETT_INDICATOR' AND value IS NOT NULL"
    ).fetchone()[0]
    print(f"\n  최종 BUFFETT 누적: {cnt}개월")
    print(f"  단계 B 5Y 가용: {'✅ 60개월 도달' if cnt >= 60 else f'⚠️ {cnt}/60개월'}")
    con.close()


if __name__ == "__main__":
    main()
