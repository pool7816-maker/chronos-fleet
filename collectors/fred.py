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

import json
import re
import time
import requests
from config import FRED_INDICATORS
from database import get_fred_key


_FRED_QUERY_SECRET_RE = re.compile(
    r"(?i)(api_key=)[^&\s'\"<>]+"
)


def _redact(msg: str) -> str:
    """예외/URL 문자열의 api_key 값 마스킹 — 로그 키 노출 방지 (감사 2026-07-05 A-1).

    requests 예외 str() 에 전체 URL(api_key 포함)이 들어가므로 print 전 필수.
    """
    redacted = _FRED_QUERY_SECRET_RE.sub(r"\1***", str(msg))
    try:
        key = get_fred_key()
    except Exception:
        key = None
    return redacted.replace(key, "***") if key else redacted


def _retry_delay_seconds(
    response: requests.Response,
    *,
    attempt: int,
    base_delay: float,
) -> float:
    """429 Retry-After와 지수 backoff 중 더 긴 값을 사용한다."""
    retry_after = None
    try:
        retry_after = float(response.headers.get("Retry-After", ""))
    except (AttributeError, TypeError, ValueError):
        retry_after = None
    exponential = max(0.0, float(base_delay)) * (2 ** attempt)
    requested = retry_after if retry_after is not None and retry_after >= 0 else 0.0
    return min(60.0, max(exponential, requested))


def _get_with_retry(
    url: str,
    retries: int = 3,
    delay: float = 3,
) -> requests.Response:
    """FRED의 일시적 네트워크·429·5xx 오류를 제한적으로 재시도한다."""
    if retries < 1:
        raise ValueError("retries must be at least 1")
    for attempt in range(retries):
        try:
            resp = requests.get(url, timeout=10)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if attempt >= retries - 1:
                raise
            wait_seconds = min(15.0, max(0.0, float(delay)) * (attempt + 1))
            print(
                "  [FRED] 일시적 네트워크 오류 재시도 "
                f"{attempt + 1}/{retries - 1}회 ({wait_seconds:g}초)"
            )
            time.sleep(wait_seconds)
            continue

        retryable_http = resp.status_code == 429 or resp.status_code >= 500
        if not retryable_http or attempt >= retries - 1:
            return resp

        wait_seconds = _retry_delay_seconds(
            resp, attempt=attempt, base_delay=delay)
        print(
            f"  [FRED] HTTP {resp.status_code} 재시도 "
            f"{attempt + 1}/{retries - 1}회 ({wait_seconds:g}초)"
        )
        time.sleep(wait_seconds)

    raise RuntimeError("FRED retry loop exited without a response")


def fetch_observations(series_id: str, limit: int = 14) -> list[tuple[str, float]]:
    """
    FRED 관측 이력을 (date, value) 리스트로 반환 (최신순).

    Phase 18-⓪/② — YoY·월증분 derived 와 시리즈 신선도 점검용.
    fetch_one 과 동일 엔드포인트/재시도/'.' 필터. 실패 시 빈 리스트.
    """
    api_key = get_fred_key()
    if not api_key:
        print(f"  [FRED] API 키 없음 — secrets.json에 FRED_API_KEY 추가 필요")
        return []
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
        return [
            (o["date"], round(float(o["value"]), 4))
            for o in data.get("observations", [])
            if o["value"] not in (".", "")
        ]
    except Exception as e:
        print(f"  [FRED] 관측 이력 수집 실패 ({series_id}): {_redact(str(e))}")
        return []


# ──────────────────────────────────────────────
# Phase 18-② derived 순수 계산 헬퍼 (네트워크 무관 — pytest 가능)
# 입력: fetch_observations 반환 형식 [(date, value), ...] 최신순
# ──────────────────────────────────────────────

def yoy_series(observations: list[tuple[str, float]],
               months: int = 12) -> list[tuple[str, float]]:
    """월간 관측 → 각 시점의 전년 동월 대비 % 변화 리스트 (최신순).

    인덱스 기준 months칸 이전 관측과 비교하되, 날짜 차가 비상식적이면
    (결측 갭) 해당 시점은 건너뛴다 (330~400일 허용).
    """
    from datetime import datetime as _dt
    out = []
    for i in range(len(observations) - months):
        d_new, v_new = observations[i]
        d_old, v_old = observations[i + months]
        try:
            gap = (_dt.strptime(d_new[:10], "%Y-%m-%d")
                   - _dt.strptime(d_old[:10], "%Y-%m-%d")).days
        except ValueError:
            continue
        if not (330 <= gap <= 400) or v_old == 0:
            continue
        out.append((d_new, round((v_new / v_old - 1) * 100, 2)))
    return out


def monthly_delta_series(observations: list[tuple[str, float]]
                          ) -> list[tuple[str, float]]:
    """월간 레벨 관측 → 월증분 리스트 (최신순). NFP 등 누적 지표용."""
    return [
        (observations[i][0],
         round(observations[i][1] - observations[i + 1][1], 1))
        for i in range(len(observations) - 1)
    ]


def rolling_mean_series(series: list[tuple[str, float]],
                         window: int = 3) -> list[tuple[str, float]]:
    """(date, value) 최신순 → window 이동평균 (최신순). NFP 3M 평균증분용."""
    out = []
    for i in range(len(series) - window + 1):
        vals = [v for _, v in series[i:i + window]]
        out.append((series[i][0], round(sum(vals) / window, 1)))
    return out


def annualized_change(observations: list[tuple[str, float]], periods: int,
                      gap_range: tuple[int, int], ppy: float) -> float | None:
    """obs[0](최신) vs obs[periods] 의 **연율화 변화율(%)**.

    ((new/old) ** ppy − 1) × 100. ppy = 1년당 구간 수(예: 6개월 구간 → 2, 분기 → 4).
    gap_range=(min,max)일 로 결측/비정상 갭 차단(최신순 가정). 비유효 시 None.
      · M2 6개월 연율:  periods=6, gap_range=(150,210), ppy=2
      · capex 분기 연율: periods=1, gap_range=(80,100),  ppy=4
    """
    from datetime import datetime as _dt
    if len(observations) <= periods:
        return None
    d_new, v_new = observations[0]
    d_old, v_old = observations[periods]
    try:
        gap = (_dt.strptime(d_new[:10], "%Y-%m-%d")
               - _dt.strptime(d_old[:10], "%Y-%m-%d")).days
    except (ValueError, TypeError):
        return None
    lo, hi = gap_range
    if not (lo <= gap <= hi) or v_old <= 0 or v_new <= 0:
        return None
    return round(((v_new / v_old) ** ppy - 1) * 100, 2)


def _fetch_latest(
    series_id: str,
    limit: int = 1,
) -> tuple[float | None, str | None]:
    """단일 요청으로 최신 값과 실제 FRED 관측일을 함께 반환한다."""
    api_key = get_fred_key()
    if not api_key:
        print(f"  [FRED] API 키 없음 — secrets.json에 FRED_API_KEY 추가 필요")
        return None, None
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
        valid = [
            o for o in data.get("observations", [])
            if o["value"] not in (".", "")
        ]
        if not valid:
            return None, None
        latest = valid[0]
        return round(float(latest["value"]), 4), latest.get("date")
    except requests.exceptions.Timeout:
        print(f"  [FRED] 타임아웃: {series_id}")
    except requests.exceptions.HTTPError as e:
        print(f"  [FRED] HTTP 오류 ({series_id}): {_redact(str(e))}")
    except requests.exceptions.RequestException as e:
        print(f"  [FRED] 네트워크 오류 ({series_id}): {_redact(str(e))}")
    except (KeyError, ValueError, IndexError) as e:
        print(f"  [FRED] 파싱 오류 ({series_id}): {_redact(str(e))}")
    return None, None


def fetch_one(series_id: str, limit: int = 1) -> float | None:
    """
    FRED API에서 단일 시리즈 최신값을 가져옵니다.

    Args:
        series_id : FRED 시리즈 ID (예: "BAMLH0A0HYM2")
        limit     : 가져올 데이터 개수 (후행 지표는 5로 설정)

    Returns:
        float 값 또는 None (수집 실패 시)
    """
    return _fetch_latest(series_id, limit)[0]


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
        print(f"  [FRED history] {series_id} 오류: {_redact(str(e))}")
        return {}


def fetch_all_with_meta() -> tuple[dict, dict]:
    """전체 FRED 값과 관측일 lineage를 같은 API 응답에서 생성한다."""
    print("\n[FRED 지표 수집]")
    results = {}
    metadata = {}

    for item in FRED_INDICATORS:
        keyword = item["keyword"]
        series_id = item["series"]
        limit = item.get("limit", 1)
        label_kr = item.get("label_kr", keyword)

        val, observation_date = _fetch_latest(series_id, limit)
        results[keyword] = val
        metadata[keyword] = {
            "source": "fred",
            "source_series": series_id,
            "observation_date": observation_date,
            "fetch_status": "ok" if val is not None else "failed",
        }
        status = f"{val}" if val is not None else "❌ 수집 실패"
        print(f"  {label_kr:20s} ({keyword}): {status}")

    hy = results.get("HY_SPREAD")
    ig = results.get("IG_SPREAD")
    if hy is not None and ig is not None:
        results["HY_IG_SPREAD"] = round(hy - ig, 4)
        input_dates = [
            metadata[key].get("observation_date")
            for key in ("HY_SPREAD", "IG_SPREAD")
            if metadata.get(key, {}).get("observation_date")
        ]
        metadata["HY_IG_SPREAD"] = {
            "source": "derived",
            "source_series": "BAMLH0A0HYM2-BAMLC0A0CM",
            "observation_date": min(input_dates) if input_dates else None,
            "fetch_status": "ok",
            "derivation_version": "hy_ig_spread_v1",
            "inputs_json": json.dumps(
                ["HY_SPREAD", "IG_SPREAD"], ensure_ascii=False),
        }
        print(f"  {'HY-IG 스프레드':20s} (HY_IG_SPREAD): "
              f"{results['HY_IG_SPREAD']}")

    return results, metadata


def fetch_all() -> dict:
    """
    config.py의 FRED_INDICATORS 목록 전체를 수집합니다.
    파생 지표(REAL_RATE, HY_IG_SPREAD)도 자동 계산합니다.

    Returns:
        {keyword: value} 딕셔너리
        예: {"HY_SPREAD": 3.28, "STLFSI4": -0.18, "REAL_RATE": 2.01}
    """
    return fetch_all_with_meta()[0]


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    data = fetch_all()
    print("\n[수집 결과]")
    for k, v in data.items():
        print(f"  {k}: {v}")
