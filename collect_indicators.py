# ══════════════════════════════════════════════
# 크로노스 함대 — 지표 수집 (Python 버전 v2)
# ══════════════════════════════════════════════

import requests
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import pytz
import re

from database import get_fred_key
KST = pytz.timezone("Asia/Seoul")


# ══════════════════════════════════════════════
# [1] FRED 지표
# ══════════════════════════════════════════════

FRED_ITEMS = [
    {"keyword": "HY_SPREAD",  "series": "BAMLH0A0HYM2", "limit": 1},
    {"keyword": "IG_SPREAD",  "series": "BAMLC0A0CM",   "limit": 1},
    {"keyword": "STLFSI4",    "series": "STLFSI4",       "limit": 1},
    {"keyword": "SAHM_RULE",  "series": "SAHMREALTIME",  "limit": 5},
    {"keyword": "T10Y2Y",     "series": "T10Y2Y",        "limit": 5},
    {"keyword": "T10YIE",     "series": "T10YIE",        "limit": 1},
    {"keyword": "UMCSENT",    "series": "UMCSENT",       "limit": 1},
]

def fred_fetch(series_id, limit=1):
    api_key = get_fred_key()
    if not api_key:
        print(f"  FRED API 키 없음 — secrets.json에 FRED_API_KEY 추가 필요")
        return None
    url = (
        f"https://api.stlouisfed.org/fred/series/observations"
        f"?series_id={series_id}&api_key={api_key}"
        f"&file_type=json&sort_order=desc&limit={limit}"
    )
    try:
        resp = requests.get(url, timeout=10)
        data = resp.json()
        valid = [o for o in data["observations"] if o["value"] not in (".", "")]
        return round(float(valid[0]["value"]), 4) if valid else None
    except Exception as e:
        print(f"  FRED 오류 ({series_id}): {e}")
        return None

def fetch_fred_indicators():
    print("\n[1] FRED 지표 수집")
    results = {}
    for item in FRED_ITEMS:
        val = fred_fetch(item["series"], item["limit"])
        results[item["keyword"]] = val
        print(f"  {item['keyword']:20s}: {val}")

    # 파생 계산
    tnx    = results.get("TNX")
    t10yie = results.get("T10YIE")
    hy     = results.get("HY_SPREAD")
    ig     = results.get("IG_SPREAD")

    if tnx and t10yie:
        results["REAL_RATE"] = round(tnx - t10yie, 4)
        print(f"  {'REAL_RATE':20s}: {results['REAL_RATE']}")
    if hy and ig:
        results["HY_IG_SPREAD"] = round(hy - ig, 4)
        print(f"  {'HY_IG_SPREAD':20s}: {results['HY_IG_SPREAD']}")

    return results


# ══════════════════════════════════════════════
# [2] Yahoo Finance 지표
# ══════════════════════════════════════════════

# 시장 지표 티커
MARKET_TICKERS = {
    "VIX":     "^VIX",
    "VXN":     "^VXN",
    "MOVE":    "^MOVE",
    "TNX":     "^TNX",
    "NDX":     "^NDX",
    "INX":     "^GSPC",
    "RUT":     "^RUT",
    "SOXX":    "SOXX",
    "USD/KRW": "KRW=X",
    "DXY":     "DX-Y.NYB",
    "GLD":     "GLD",
    "CPER":    "CPER",
    "TLT":     "TLT",
    "WTI":     "CL=F",
    "HYG":     "HYG",
    "COPPER":  "HG=F",
    "GOLD":    "GC=F",
}

# 포트폴리오 ETF 티커
PORTFOLIO_TICKERS = {
    "QLD":  "QLD",
    "QQQ":  "QQQ",
    "RSSB": "RSSB",
    "EDV":  "EDV",
    "KMLM": "KMLM",
    "CTA":  "CTA",
    "GDE":  "GDE",
    "AVUV": "AVUV",
    "RSP":  "RSP",
    "SPY":  "SPY",
    "QUAL": "QUAL",
    "RSST": "RSST",
    "RSSY": "RSSY",
    "SGOV": "SGOV",
}

# 주간/월간 수익률 계산 대상
RETURN_TICKERS = {
    "DXY":  "DX-Y.NYB",
    "GLD":  "GLD",
    "CPER": "CPER",
    "WTI":  "CL=F",
    "HYG":  "HYG",
}

def fetch_history(ticker, period="1y"):
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period=period)
        return hist["Close"] if not hist.empty else None
    except Exception as e:
        print(f"  Yahoo 오류 ({ticker}): {e}")
        return None

def fetch_yahoo_indicators():
    print("\n[2] Yahoo Finance 시장 지표 수집")
    results = {}

    # 시장 지표
    for keyword, ticker in MARKET_TICKERS.items():
        closes = fetch_history(ticker, "5d")
        if closes is not None and len(closes) >= 2:
            price   = round(float(closes.iloc[-1]), 4)
            daily   = round((closes.iloc[-1] - closes.iloc[-2]) / closes.iloc[-2], 6)
            results[keyword] = {"price": price, "daily": daily}
            print(f"  {keyword:12s}: {price}  ({daily:+.4f})")
        else:
            results[keyword] = {"price": None, "daily": None}
            print(f"  {keyword:12s}: 수집 실패")

    # 구리/금 비율
    copper = results.get("COPPER", {}).get("price")
    gold   = results.get("GOLD",   {}).get("price")
    if copper and gold and gold > 0:
        results["COPPER_GOLD_RATIO"] = round(copper / gold, 6)
        print(f"  {'COPPER_GOLD_RATIO':12s}: {results['COPPER_GOLD_RATIO']}")

    # 주간/월간 수익률
    print("\n  [주간/월간 수익률]")
    for keyword, ticker in RETURN_TICKERS.items():
        closes = fetch_history(ticker, "35d")
        if closes is not None and len(closes) >= 6:
            w = round((closes.iloc[-1] - closes.iloc[-6]) / closes.iloc[-6], 6)
            m = round((closes.iloc[-1] - closes.iloc[0])  / closes.iloc[0],  6)
            results[f"{keyword}_1W"] = w
            results[f"{keyword}_1M"] = m
            print(f"  {keyword:8s} 1주: {w:+.4f}  1개월: {m:+.4f}")

    return results


# ══════════════════════════════════════════════
# [3] 포트폴리오 ETF 분석
# (수익률 + 이동평균선 + 롤링 상관계수)
# ══════════════════════════════════════════════

SMA_PERIODS = [20, 60, 120, 200]

def calc_sma_status(closes, period):
    if len(closes) < period:
        return None, None
    sma = closes.iloc[-period:].mean()
    current = closes.iloc[-1]
    diff_pct = round((current / sma - 1) * 100, 2)
    if current > sma:
        status = f"✅ 추세 유지"
    else:
        if period == 20:
            status = "⚠️ 20선 붕괴"
        elif period == 60:
            status = "⚠️ 60선 붕괴(주의)"
        elif period == 120:
            status = "🚨 120선 붕괴(위험)"
        else:
            status = "🚨 200선 붕괴(위험)"
    return round(float(sma), 2), status

def fetch_portfolio_analysis():
    print("\n[3] 포트폴리오 ETF 분석")
    results = {}

    # 전체 가격 데이터 수집
    all_closes = {}
    for keyword, ticker in PORTFOLIO_TICKERS.items():
        closes = fetch_history(ticker, "1y")
        if closes is not None:
            all_closes[keyword] = closes
            current = round(float(closes.iloc[-1]), 2)
            results[keyword] = {"price": current}

            # 기간별 수익률
            for days, label in [(21, "1M"), (63, "3M"), (126, "6M")]:
                if len(closes) > days:
                    ret = round((closes.iloc[-1] - closes.iloc[-days]) / closes.iloc[-days] * 100, 2)
                    results[keyword][f"ret_{label}"] = ret

            # 이동평균선 판정
            for period in SMA_PERIODS:
                sma_val, sma_status = calc_sma_status(closes, period)
                results[keyword][f"sma{period}"]        = sma_val
                results[keyword][f"sma{period}_status"] = sma_status

            print(f"  {keyword:6s}: ${current}  "
                  f"1M:{results[keyword].get('ret_1M','-'):>7}%  "
                  f"SMA20:{results[keyword].get('sma20_status','')}")

    # 롤링 상관계수 (SPY 기준)
    print("\n  [롤링 상관계수 vs SPY]")
    spy_closes = all_closes.get("SPY")
    corr_targets = ["RSSB", "KMLM", "EDV", "CTA", "RSST", "GDE", "RSSY"]

    if spy_closes is not None:
        for keyword in corr_targets:
            if keyword in all_closes:
                closes = all_closes[keyword]
                common = spy_closes.index.intersection(closes.index)
                if len(common) >= 21:
                    spy_c = spy_closes[common]
                    etf_c = closes[common]

                    for window, label in [(21, "21d"), (63, "63d"), (252, "252d")]:
                        if len(common) >= window:
                            corr = round(float(
                                spy_c.iloc[-window:].corr(etf_c.iloc[-window:])
                            ), 3)
                            results[keyword][f"corr_{label}"] = corr
                            print(f"  {keyword:6s} {label}: {corr:+.3f}")

    # RSP/SPY 시장내부 계산
    rsp = all_closes.get("RSP")
    spy = all_closes.get("SPY")
    if rsp is not None and spy is not None:
        common = rsp.index.intersection(spy.index)
        if len(common) >= 2:
            ratio = round(float(rsp[common].iloc[-1] / spy[common].iloc[-1] * 100), 4)
            results["RSP_SPY_RATIO"] = ratio
            print(f"\n  RSP/SPY 비율: {ratio}%")

    return results, all_closes


# ══════════════════════════════════════════════
# [4] CBOE 풋콜 비율 + SKEW
# ══════════════════════════════════════════════

def fetch_put_call_ratio():
    print("\n[4] CBOE 풋콜 비율 수집")
    from datetime import date
    results = {}

    # 최근 7거래일 탐색
    for i in range(7):
        dt = date.today() - timedelta(days=i)
        if dt.weekday() >= 5:
            continue
        date_str = dt.strftime("%Y-%m-%d")
        url = (f"https://cdn.cboe.com/data/us/options/market_statistics/daily/"
               f"{date_str}_daily_options")
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code != 200:
                continue
            data = resp.json()
            ratios = data.get("ratios", [])
            for r in ratios:
                if r["name"] == "TOTAL PUT/CALL RATIO":
                    results["PC_TOTAL"] = float(r["value"])
                elif r["name"] == "EQUITY PUT/CALL RATIO":
                    results["PC_EQUITY"] = float(r["value"])
                elif r["name"] == "INDEX PUT/CALL RATIO":
                    results["PC_INDEX"] = float(r["value"])
            results["PC_DATE"] = date_str
            print(f"  날짜: {date_str}")
            print(f"  Total: {results.get('PC_TOTAL')}  "
                  f"Equity: {results.get('PC_EQUITY')}  "
                  f"Index: {results.get('PC_INDEX')}")
            break
        except Exception as e:
            print(f"  풋콜 오류 ({date_str}): {e}")

    # SKEW
    try:
        url  = "https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv"
        resp = requests.get(url, timeout=10)
        lines = resp.text.strip().split("\n")
        data_lines = [l for l in lines if re.match(r"^\d{2}/\d{2}/\d{4}", l.strip())]
        if data_lines:
            parts = data_lines[-1].split(",")
            results["SKEW"] = round(float(parts[1]), 2)
            print(f"  SKEW: {results['SKEW']} ({parts[0]})")
    except Exception as e:
        print(f"  SKEW 오류: {e}")

    return results


# ══════════════════════════════════════════════
# [5] Fear & Greed (CNN)
# ══════════════════════════════════════════════

def fetch_fear_greed():
    print("\n[5] Fear & Greed 수집")
    try:
        resp = requests.get(
            "https://feargreedmeter.com/",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10
        )
        html = resp.text
        m = re.search(r"Fear and Greed Index:\s*(\d+)\s*\(", html)
        if not m:
            print("  파싱 실패")
            return {}
        score = int(m.group(1))

        prev = None
        m2 = re.search(r'Yesterday</div>[\s\S]*?text-lg"[^>]*>(\d+)', html)
        if m2:
            prev = int(m2.group(1))

        change = score - prev if prev is not None else None
        print(f"  현재: {score}  전일: {prev}  변화: {change}")
        return {"GRID": score, "GRID_CHANGE": change}
    except Exception as e:
        print(f"  Fear&Greed 오류: {e}")
        return {}


# ══════════════════════════════════════════════
# [6] QQQ SMA 판정
# ══════════════════════════════════════════════

def check_qqq_sma(period=20, consec_required=3):
    print("\n[6] QQQ SMA 판정")
    try:
        closes = fetch_history("QQQ", "60d")
        if closes is None or len(closes) < period:
            print("  데이터 부족")
            return None

        sma20   = closes.iloc[-period:].mean()
        current = closes.iloc[-1]
        diff_pct = round((current / sma20 - 1) * 100, 2)

        consec = 0
        for i in range(len(closes) - 1, period - 2, -1):
            sma = closes.iloc[i - period + 1:i + 1].mean()
            if closes.iloc[i] > sma:
                consec += 1
            else:
                break

        if consec >= consec_required:
            status = f"🔵 안착 확정 ({consec}일 연속)"
        elif consec > 0:
            status = f"⏳ 안착 진행 중 ({consec}/{consec_required}일)"
        else:
            status = "❌ 20일선 하회"

        print(f"  QQQ: ${round(float(current),2)}  SMA20: ${round(float(sma20),2)}")
        print(f"  괴리: {diff_pct}%  연속: {consec}일  판정: {status}")

        return {
            "status": status, "consec": consec,
            "current": round(float(current), 2),
            "sma20": round(float(sma20), 2),
            "diff_pct": diff_pct,
        }
    except Exception as e:
        print(f"  QQQ SMA 오류: {e}")
        return None


# ══════════════════════════════════════════════
# 메인 실행
# ══════════════════════════════════════════════

if __name__ == "__main__":
    now_kst = datetime.now(KST)
    print(f"═══ 크로노스 함대 지표 수집 v2 ═══")
    print(f"실행 시각: {now_kst.strftime('%Y-%m-%d %H:%M KST')}")

    fred_data              = fetch_fred_indicators()
    yahoo_data             = fetch_yahoo_indicators()
    portfolio_data, closes = fetch_portfolio_analysis()
    pc_data                = fetch_put_call_ratio()
    fg_data                = fetch_fear_greed()
    sma_data               = check_qqq_sma()

    print("\n═══ 수집 완료 ═══")