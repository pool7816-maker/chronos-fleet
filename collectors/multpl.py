# ══════════════════════════════════════════════════════════════════════
# collectors/multpl.py
#
# multpl.com 크롤러 — 거품 Composite Z-score 원천 데이터
# (v2026.05.01 옵션 C-① 신설)
#
# 수집 데이터:
#   - SP500_EARNINGS_YIELD: S&P 500 Earnings Yield (TTM 기준, %)
#                           https://www.multpl.com/s-p-500-earnings-yield
#
# 활용:
#   ERP (Equity Risk Premium) = SP500_EARNINGS_YIELD - TNX (10Y 금리)
#   §2-E 거품 Layer 1 Composite Z-score 25% 가중 항목
#
# 사용법:
#   from collectors.multpl import fetch_earnings_yield
#   ey = fetch_earnings_yield()   # 3.16 (% 단위 float)
#
# 호출 빈도: 월 1회 권장 (multpl.com 부담 최소화)
# ══════════════════════════════════════════════════════════════════════

from datetime import date, datetime, timedelta
import json
import math
import re
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
import requests


_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrono Fleet/1.0 (+chronos-fleet research bot)"
)


def parse_earnings_yield(html: str, *, as_of_date: date | None = None) -> dict | None:
    """Bind the displayed value to the same page's chart endpoint, never today's date.

    The visible timestamp omits its year. The chart stores UTC epoch days; its
    final date, weekday and rounded value must all match the current-value block.
    A valid value with unverifiable provenance stays available but degraded.
    """
    as_of_date = as_of_date or datetime.now(ZoneInfo("America/New_York")).date()
    soup = BeautifulSoup(html, "html.parser")
    current = soup.select("#current")
    if len(current) != 1:
        return None
    match = re.search(r":\s*([+-]?\d+(?:\.\d+)?)\s*%", current[0].get_text(" ", strip=True))
    if not match or not 0.5 <= float(match[1]) <= 30.0:
        return None
    value = round(float(match[1]), 2)
    stamps = current[0].select("#timestamp")
    stamp = stamps[0].get_text(" ", strip=True) if len(stamps) == 1 else ""
    evidence = {"source_url": "https://www.multpl.com/s-p-500-earnings-yield",
                "displayed_value": value, "displayed_timestamp": stamp,
                "date_basis": "unverified"}
    observed = None
    try:
        blocks = re.findall(r"let pi\s*=\s*(\[.*?\]);", html, re.DOTALL)
        if len(blocks) != 1:
            raise ValueError("ambiguous chart")
        chart = json.loads(blocks[0])
        if not isinstance(chart, list) or len(chart) < 5 or chart[4] != "%":
            raise ValueError("unexpected chart schema or units")
        days, values = chart[:2]
        if (not isinstance(days, list) or not isinstance(values, list)
                or not days or len(days) != len(values)
                or type(days[-1]) is not int or type(values[-1]) not in (int, float)
                or not math.isfinite(values[-1])):
            raise ValueError("invalid chart endpoint")
        endpoint = date(1970, 1, 1) + timedelta(days=days[-1])
        timestamp = re.fullmatch(
            r"(?:1[0-2]|[1-9]):[0-5]\d [AP]M E[SD]T, (Mon|Tue|Wed|Thu|Fri|Sat|Sun) "
            r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{1,2})(?:, (\d{4}))?", stamp)
        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        weekdays = "Mon Tue Wed Thu Fri Sat Sun".split()
        if (not timestamp or endpoint > as_of_date
                or weekdays[endpoint.weekday()] != timestamp[1]
                or months[endpoint.month - 1] != timestamp[2]
                or endpoint.day != int(timestamp[3])
                or (timestamp[4] and endpoint.year != int(timestamp[4]))
                or round(values[-1], 2) != value):
            raise ValueError("current value and chart disagree")
        observed = endpoint.isoformat()
        evidence.update(date_basis="matching_chart_epoch_day", chart_epoch_day=days[-1],
                        chart_endpoint_value=values[-1])
    except (ValueError, TypeError, IndexError, OverflowError):
        pass
    return {"value": value, "_lineage": {
        "source": "multpl", "source_series": "sp-500-earnings-yield",
        "observation_date": observed, "fetch_status": "ok" if observed else "degraded",
        "derivation_version": "multpl_current_chart_v1", "inputs_json": evidence,
    }}


def fetch_earnings_yield_observation(timeout: int = 15, retries: int = 2) -> dict | None:
    """
    multpl.com S&P 500 Earnings Yield 페이지에서 현재값 크롤링.

    Returns:
        {value: float (% 단위), _lineage: dict} 또는 None (실패).
        관측일 확인 실패는 value를 보존하고 _lineage를 degraded로 반환한다.
    """
    url = "https://www.multpl.com/s-p-500-earnings-yield"
    headers = {"User-Agent": _USER_AGENT, "Accept": "text/html,application/xhtml+xml"}

    last_err = None
    for attempt in range(retries):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            resp.raise_for_status()
            return parse_earnings_yield(resp.text)
        except requests.exceptions.Timeout as e:
            last_err = e
            continue
        except requests.exceptions.RequestException as e:
            last_err = e
            continue
        except Exception as e:
            last_err = e
            continue

    print(f"  [multpl] Earnings Yield 크롤링 실패: {last_err}")
    return None


def fetch_earnings_yield(timeout: int = 15, retries: int = 2) -> float | None:
    """Compatibility scalar API; collection uses value and lineage from one response."""
    result = fetch_earnings_yield_observation(timeout=timeout, retries=retries)
    return result["value"] if result else None


def fetch_all() -> dict:
    """
    multpl 모든 지표 한 번에 수집 (현재는 Earnings Yield만).
    collect_all.py에서 호출.

    Returns:
        {"SP500_EARNINGS_YIELD": float | None, "_lineage": 지표별 출처}
    """
    print("\n[multpl 거품 데이터 수집]")
    observation = fetch_earnings_yield_observation()
    ey = observation["value"] if observation else None
    if ey is not None:
        print(f"  S&P 500 Earnings Yield: {ey}%")
    else:
        print(f"  S&P 500 Earnings Yield: ❌ 크롤링 실패")
    return {"SP500_EARNINGS_YIELD": ey, "_lineage": {
        "SP500_EARNINGS_YIELD": observation["_lineage"]} if observation else {}}


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    data = fetch_all()
    print(f"\n[수집 결과] {data}")
