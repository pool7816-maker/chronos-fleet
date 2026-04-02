# ══════════════════════════════════════════════════════════════════════
# collectors/fear_greed.py
#
# CNN Fear & Greed 지수 수집 모듈
# feargreedmeter.com (CNN 기반) 에서 현재 점수와 전일 대비 변화를 수집합니다.
#
# 사용법:
#   from collectors.fear_greed import fetch_all
#   data = fetch_all()   # {"GRID": 16, "GRID_CHANGE": 2}
# ══════════════════════════════════════════════════════════════════════

import re
import requests


# 수집 대상 URL
FEAR_GREED_URL = "https://feargreedmeter.com/"

# HTTP 요청 시 브라우저로 위장 (봇 차단 우회)
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


def fetch_all() -> dict:
    """
    CNN Fear & Greed 지수를 수집합니다.
    현재 점수(0~100)와 전일 대비 변화를 반환합니다.

    점수 해석:
        0~25  : Extreme Fear (극단적 공포) → 역발상 매수 기회 신호
        25~45 : Fear (공포)
        45~55 : Neutral (중립)
        55~75 : Greed (탐욕)
        75~100: Extreme Greed (극단적 탐욕) → 과열 주의

    Returns:
        {
            "GRID"       : int,        # 현재 점수 (0~100)
            "GRID_CHANGE": int | None, # 전일 대비 변화 (없으면 None)
        }
        또는 빈 딕셔너리 {} (수집 실패 시)
    """
    try:
        resp = requests.get(FEAR_GREED_URL, headers=HEADERS, timeout=10)

        if resp.status_code != 200:
            print(f"  [Fear&Greed] 응답 코드: {resp.status_code}")
            return {}

        html = resp.text

        # 현재 점수 파싱: "Fear and Greed Index: 16 (Extreme Fear)"
        current_match = re.search(
            r"Fear and Greed Index:\s*(\d+)\s*\(", html
        )
        if not current_match:
            print("  [Fear&Greed] 현재 점수 파싱 실패 — 사이트 구조 변경 가능성")
            return {}

        score = int(current_match.group(1))

        # 전일 점수 파싱: Yesterday 섹션에서 숫자 추출
        yesterday_match = re.search(
            r'Yesterday</div>[\s\S]*?text-lg"[^>]*>(\d+)', html
        )
        prev_score = int(yesterday_match.group(1)) if yesterday_match else None

        # 전일 대비 변화 계산
        change = (score - prev_score) if prev_score is not None else None

        print(f"  [Fear&Greed] 현재: {score}  전일: {prev_score}  변화: {change}")

        return {
            "GRID":        score,
            "GRID_CHANGE": change,
        }

    except requests.exceptions.Timeout:
        print("  [Fear&Greed] 타임아웃")
        return {}
    except Exception as e:
        print(f"  [Fear&Greed] 오류: {e}")
        return {}


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    print("[CNN Fear & Greed 수집]")
    data = fetch_all()
    print("\n[수집 결과]")
    for k, v in data.items():
        print(f"  {k}: {v}")