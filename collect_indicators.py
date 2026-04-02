# ══════════════════════════════════════════════
# 크로노스 함대 — 지표 수집 (Python 버전)
# GAS fetchFredIndicators + fetchYahooIndicators 대응
# ══════════════════════════════════════════════

import requests
import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta
import pytz

# ── 설정 ──
FRED_API_KEY = "781ade29cc42321776d8baae93768d2e"
KST = pytz.timezone("Asia/Seoul")


# ══════════════════════════════════════════════
# [1] FRED 지표 수집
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
    url = (
        f"https://api.stlouisfed.org/fred/series/observations"
        f"?series_id={series_id}"
        f"&api_key={FRED_API_KEY}"
        f"&file_type=json&sort_order=desc&limit={limit}"
    )
    try:
        resp = requests.get(url, timeout=10)
        data = resp.json()
        valid = [o for o in data["observations"] if o["value"] not in (".", "")]
        if valid:
            return round(float(valid[0]["value"]), 2)
        return None
    except Exception as e:
        print(f"  FRED 오류 ({series_id}): {e}")
        return None

def fetch_fred_indicators():
    print("\n[FRED 지표 수집]")
    results = {}
    for item in FRED_ITEMS:
        val = fred_fetch(item["series"], item["limit"])
        results[item["keyword"]] = val
        status = f"{val}" if val is not None else "실패"
        print(f"  {item['keyword']:20s}: {status}")
    return results


# ══════════════════════════════════════════════
# [2] Yahoo Finance 지표 수집
# ══════════════════════════════════════════════

YAHOO_TICKERS = {
    "WTI":            "CL=F",
    "CPER":           "CPER",
    "GLD":            "GLD",
    "DXY":            "DX-Y.NYB",
    "HYG":            "HYG",
    "QQQ":            "QQQ",
    "VIX":            "^VIX",
    "COPPER":         "HG=F",
    "GOLD":           "GC=F",
}

def fetch_yahoo_price(ticker):
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period="5d")
        if hist.empty:
            return None, None
        latest = hist["Close"].iloc[-1]
        prev   = hist["Close"].iloc[-2] if len(hist) >= 2 else latest
        return round(latest, 4), round((latest - prev) / prev, 6)
    except Exception as e:
        print(f"  Yahoo 오류 ({ticker}): {e}")
        return None, None

def fetch_yahoo_return(ticker, days):
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period=f"{days+10}d")
        if len(hist) < days:
            return None
        latest  = hist["Close"].iloc[-1]
        past    = hist["Close"].iloc[-days]
        return round((latest - past) / past, 6)
    except Exception as e:
        print(f"  Yahoo 수익률 오류 ({ticker}): {e}")
        return None

def fetch_yahoo_indicators():
    print("\n[Yahoo Finance 지표 수집]")
    results = {}

    for keyword, ticker in YAHOO_TICKERS.items():
        price, daily_ret = fetch_yahoo_price(ticker)
        results[keyword] = {"price": price, "daily": daily_ret}
        print(f"  {keyword:20s}: {price}  ({daily_ret})")

    # 구리/금 비율
    copper = results.get("COPPER", {}).get("price")
    gold   = results.get("GOLD",   {}).get("price")
    if copper and gold and gold > 0:
        results["COPPER_GOLD_RATIO"] = round(copper / gold, 6)
        print(f"  {'COPPER_GOLD_RATIO':20s}: {results['COPPER_GOLD_RATIO']}")

    # 1주·1개월 수익률
    print("\n  [주간/월간 수익률]")
    for keyword, ticker in [("DXY","DX-Y.NYB"),("GLD","GLD"),("CPER","CPER"),
                             ("WTI","CL=F"),("HYG","HYG")]:
        w = fetch_yahoo_return(ticker, 5)
        m = fetch_yahoo_return(ticker, 21)
        results[f"{keyword}_1W"] = w
        results[f"{keyword}_1M"] = m
        print(f"  {keyword:10s} 1주: {w}  1개월: {m}")

    return results


# ══════════════════════════════════════════════
# [3] QQQ SMA 판정
# ══════════════════════════════════════════════

def check_qqq_sma(period=20, consec_required=3):
    print("\n[QQQ SMA 판정]")
    try:
        t = yf.Ticker("QQQ")
        hist = t.history(period="60d")
        closes = hist["Close"].values

        if len(closes) < period:
            print("  데이터 부족")
            return None

        sma20 = closes[-period:].mean()
        current = closes[-1]
        diff_pct = round((current / sma20 - 1) * 100, 2)

        # 연속 안착일 계산
        consec = 0
        for i in range(len(closes) - 1, period - 2, -1):
            sma = closes[i - period + 1:i + 1].mean()
            if closes[i] > sma:
                consec += 1
            else:
                break

        if consec >= consec_required:
            status = f"🔵 안착 확정 ({consec}일 연속)"
        elif consec > 0:
            status = f"⏳ 안착 진행 중 ({consec}/{consec_required}일)"
        else:
            status = "❌ 20일선 하회"

        print(f"  QQQ 종가: ${round(current, 2)}")
        print(f"  20일 SMA: ${round(sma20, 2)}")
        print(f"  괴리: {diff_pct}%")
        print(f"  연속 안착: {consec}일")
        print(f"  판정: {status}")

        return {
            "status": status,
            "consec": consec,
            "current": round(current, 2),
            "sma20": round(sma20, 2),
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
    print(f"═══ 크로노스 함대 지표 수집 ═══")
    print(f"실행 시각: {now_kst.strftime('%Y-%m-%d %H:%M KST')}")

    fred_data  = fetch_fred_indicators()
    yahoo_data = fetch_yahoo_indicators()
    sma_data   = check_qqq_sma()

    print("\n═══ 수집 완료 ═══")