# ══════════════════════════════════════════════════════════════════════
# collectors/fred.py
#
# FRED (Federal Reserve Economic Data) 지표 수집 모듈
# config.py의 FRED_INDICATORS 목록을 기반으로 자동 수집합니다.
#
# 사용법:
#   from collectors.fred import fetch_all, fetch_one
#   data = fetch_all()        # 전체 지표 수집
#   val = fetch_one("STLFSI4") # 단일 지표 수집
# ══════════════════════════════════════════════════════════════════════

import time
import requests
from config import FRED_INDICATORS
from database import get_fred_key


def _get_with_retry(url: str, retries: int = 3, delay: int = 3) -> requests.Response:
    """500 서버 오류 시 최대 retries회 재시도"""
    for attempt in range(retries):
        resp = requests.get(url, timeout=10)
        if resp.status_code < 500:
            return resp
        if attempt < retries - 1:
            print(f"  [FRED] 서버 오류 재시도 {attempt + 1}/{retries - 1}회...")
            time.sleep(delay)
    return resp


def fetch_one(series_id: str, limit: int = 1) -> float | None:
    """
    FRED API에서 단일 시리즈 최신값을 가져옵니다.

    Args:
        series_id : FRED 시리즈 ID (예: "BAMLH0A0HYM2")
        limit     : 가져올 데이터 개수 (후행 지표는 5로 설정)

    Returns:
        float 값 또는 None (수집 실패 시)
    """
    api_key = get_fred_key()
    if not api_key:
        print(f"  [FRED] API 키 없음 — secrets.json에 FRED_API_KEY 추가 필요")
        return None
    url = (
        f"https://api.stlouisfed.org/fred/series/observations"
        f"?series_id={series_id}"
        f"&api_key={api_key}"
        f"&file_type=json"
        f"&sort_order=desc"
        f"&limit={limit}"
    )
    try:
        resp = _get_with_retry(url)
        resp.raise_for_status()
        data = resp.json()

        # '.' 또는 빈 값은 미발표 데이터이므로 필터링
        valid = [
            o for o in data.get("observations", [])
            if o["value"] not in (".", "")
        ]

        if not valid:
            return None

        return round(float(valid[0]["value"]), 4)

    except requests.exceptions.Timeout:
        print(f"  [FRED] 타임아웃: {series_id}")
        return None
    except requests.exceptions.HTTPError as e:
        print(f"  [FRED] HTTP 오류 ({series_id}): {e}")
        return None
    except requests.exceptions.RequestException as e:
        print(f"  [FRED] 네트워크 오류 ({series_id}): {e}")
        return None
    except (KeyError, ValueError, IndexError) as e:
        print(f"  [FRED] 파싱 오류 ({series_id}): {e}")
        return None


def fetch_history(series_id: str, days: int = 10) -> dict:
    """
    FRED 시계열 N일치 회고 fetch (일자별 dict 반환).
    PC 비가동 후 누락 영업일 백필용.

    Args:
        series_id : FRED 시리즈 ID (예: "BAMLH0A0HYM2")
        days      : 가져올 일수 (영업일 + 발표 지연 고려)

    Returns:
        {"YYYY-MM-DD": value, ...} 일자별 dict (날짜 오름차순)
        실패 시 빈 dict
    """
    api_key = get_fred_key()
    if not api_key:
        return {}
    url = (
        f"https://api.stlouisfed.org/fred/series/observations"
        f"?series_id={series_id}"
        f"&api_key={api_key}"
        f"&file_type=json"
        f"&sort_order=desc"
        f"&limit={days}"
    )
    try:
        resp = _get_with_retry(url)
        resp.raise_for_status()
        data = resp.json()
        out = {}
        for o in data.get("observations", []):
            v = o.get("value")
            if v in (".", "", None):
                continue
            try:
                out[o["date"]] = round(float(v), 4)
            except (ValueError, TypeError):
                continue
        return out
    except Exception as e:
        print(f"  [FRED history] {series_id} 오류: {e}")
        return {}


def fetch_all() -> dict:
    """
    config.py의 FRED_INDICATORS 목록 전체를 수집합니다.
    파생 지표(REAL_RATE, HY_IG_SPREAD)도 자동 계산합니다.

    Returns:
        {keyword: value} 딕셔너리
        예: {"HY_SPREAD": 3.28, "STLFSI4": -0.18, "REAL_RATE": 2.01}
    """
    print("\n[FRED 지표 수집]")
    results = {}

    # config.py의 목록 기반으로 수집
    for item in FRED_INDICATORS:
        keyword   = item["keyword"]
        series_id = item["series"]
        limit     = item.get("limit", 1)
        label_kr  = item.get("label_kr", keyword)

        val = fetch_one(series_id, limit)
        results[keyword] = val

        status = f"{val}" if val is not None else "❌ 수집 실패"
        print(f"  {label_kr:20s} ({keyword}): {status}")

    # ── 파생 지표 계산 ──────────────────────────
    # REAL_RATE = TNX - T10YIE (실질금리)
    tnx    = results.get("TNX")    # FRED에서 직접 안 옴 — Yahoo에서 처리
    t10yie = results.get("T10YIE")
    hy     = results.get("HY_SPREAD")
    ig     = results.get("IG_SPREAD")

    # T10YIE는 FRED에서 오므로 TNX는 Yahoo 수집 후 외부에서 주입 필요
    # (collect_all.py에서 Yahoo 수집 후 합산)

    # HY_IG_SPREAD = HY - IG (정크 프리미엄)
    if hy is not None and ig is not None:
        results["HY_IG_SPREAD"] = round(hy - ig, 4)
        print(f"  {'HY-IG 스프레드':20s} (HY_IG_SPREAD): {results['HY_IG_SPREAD']}")

    return results


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    data = fetch_all()
    print("\n[수집 결과]")
    for k, v in data.items():
        print(f"  {k}: {v}")