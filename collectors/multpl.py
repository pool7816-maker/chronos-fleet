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

import re
import requests


_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrono Fleet/1.0 (+chronos-fleet research bot)"
)


def fetch_earnings_yield(timeout: int = 15, retries: int = 2) -> float | None:
    """
    multpl.com S&P 500 Earnings Yield 페이지에서 현재값 크롤링.

    Returns:
        float (% 단위) 또는 None (실패)
        예: 3.16  (= 3.16%)
    """
    url = "https://www.multpl.com/s-p-500-earnings-yield"
    headers = {"User-Agent": _USER_AGENT, "Accept": "text/html,application/xhtml+xml"}

    last_err = None
    for attempt in range(retries):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            resp.raise_for_status()
            html = resp.text

            # multpl.com 페이지 구조 (2026 기준):
            #   ">3.16%<" 형식으로 첫 번째 % 값이 현재값
            # 페이지 시작부터 순서대로 매치 — 첫 번째가 항상 "현재 값"
            for m in re.finditer(r'>\s*([+-]?\d+\.\d+)\s*%\s*<', html, flags=re.DOTALL):
                try:
                    val = float(m.group(1))
                    # 합리적 범위 검증 (0.5% ~ 30%) — 처음 매치가 보통 현재값
                    if 0.5 <= val <= 30.0:
                        return round(val, 2)
                except ValueError:
                    continue
            return None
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


def fetch_all() -> dict:
    """
    multpl 모든 지표 한 번에 수집 (현재는 Earnings Yield만).
    collect_all.py에서 호출.

    Returns:
        {"SP500_EARNINGS_YIELD": float | None}
    """
    print("\n[multpl 거품 데이터 수집]")
    ey = fetch_earnings_yield()
    if ey is not None:
        print(f"  S&P 500 Earnings Yield: {ey}%")
    else:
        print(f"  S&P 500 Earnings Yield: ❌ 크롤링 실패")
    return {"SP500_EARNINGS_YIELD": ey}


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    data = fetch_all()
    print(f"\n[수집 결과] {data}")
