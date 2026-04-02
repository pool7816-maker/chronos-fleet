# ══════════════════════════════════════════════════════════════════════
# collectors/cboe.py
#
# CBOE 풋콜 비율 + SKEW 수집 모듈
# CBOE CDN에서 일별 옵션 데이터와 SKEW 히스토리를 가져옵니다.
#
# 사용법:
#   from collectors.cboe import fetch_put_call, fetch_skew, fetch_all
#   data = fetch_all()   # 풋콜 + SKEW 한 번에
# ══════════════════════════════════════════════════════════════════════

import re
import requests
from datetime import date, timedelta


def fetch_put_call() -> dict:
    """
    CBOE CDN에서 가장 최근 거래일의 풋콜 비율을 가져옵니다.
    오늘부터 최대 7일 전까지 역순으로 탐색합니다.

    Returns:
        {
            "PC_TOTAL" : float,  # 전체 풋콜 비율
            "PC_EQUITY": float,  # 주식 옵션 풋콜 비율
            "PC_INDEX" : float,  # 지수 옵션 풋콜 비율
            "PC_DATE"  : str,    # 데이터 기준일 (YYYY-MM-DD)
        }
        또는 빈 딕셔너리 {} (수집 실패 시)
    """
    results = {}

    # 오늘부터 7일 전까지 거래일을 역순으로 탐색
    for i in range(7):
        target = date.today() - timedelta(days=i)

        # 주말 건너뜀 (0=월요일, 6=일요일)
        if target.weekday() >= 5:
            continue

        date_str = target.strftime("%Y-%m-%d")
        url = (
            f"https://cdn.cboe.com/data/us/options/market_statistics/daily/"
            f"{date_str}_daily_options"
        )

        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code != 200:
                continue   # 해당 날짜 데이터 없음 → 하루 전으로

            data   = resp.json()
            ratios = data.get("ratios", [])

            # 필요한 3개 비율 추출
            ratio_map = {r["name"]: float(r["value"]) for r in ratios}

            results["PC_TOTAL"]  = ratio_map.get("TOTAL PUT/CALL RATIO")
            results["PC_EQUITY"] = ratio_map.get("EQUITY PUT/CALL RATIO")
            results["PC_INDEX"]  = ratio_map.get("INDEX PUT/CALL RATIO")
            results["PC_DATE"]   = date_str

            print(f"  [풋콜] 날짜: {date_str}")
            print(f"  Total: {results['PC_TOTAL']}  "
                  f"Equity: {results['PC_EQUITY']}  "
                  f"Index: {results['PC_INDEX']}")
            break   # 성공하면 탐색 종료

        except Exception as e:
            print(f"  [풋콜] 오류 ({date_str}): {e}")

    return results


def fetch_skew() -> float | None:
    """
    CBOE에서 SKEW 지수 최신값을 가져옵니다.
    SKEW는 블랙스완 헤징 수요를 반영하는 지수입니다.
    130 이상 주의, 145 이상 위험.

    Returns:
        float (최신 SKEW 값) 또는 None
    """
    url = (
        "https://cdn.cboe.com/api/global/us_indices/daily_prices/"
        "SKEW_History.csv"
    )
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            print(f"  [SKEW] 응답 코드: {resp.status_code}")
            return None

        lines = resp.text.strip().split("\n")

        # MM/DD/YYYY 형식으로 시작하는 데이터 행만 필터링
        data_lines = [
            l for l in lines
            if re.match(r"^\d{2}/\d{2}/\d{4}", l.strip())
        ]

        if not data_lines:
            print("  [SKEW] 데이터 없음")
            return None

        # 마지막 행이 최신 데이터
        parts = data_lines[-1].split(",")
        skew  = round(float(parts[1]), 2)
        print(f"  [SKEW] {skew} ({parts[0]})")
        return skew

    except Exception as e:
        print(f"  [SKEW] 오류: {e}")
        return None


def fetch_all() -> dict:
    """
    풋콜 비율과 SKEW를 한 번에 수집합니다.

    Returns:
        {PC_TOTAL, PC_EQUITY, PC_INDEX, PC_DATE, SKEW} 딕셔너리
    """
    print("\n[CBOE 풋콜·SKEW 수집]")
    results = fetch_put_call()

    skew = fetch_skew()
    if skew is not None:
        results["SKEW"] = skew

    return results


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    data = fetch_all()
    print("\n[수집 결과]")
    for k, v in data.items():
        print(f"  {k}: {v}")