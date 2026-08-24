# ══════════════════════════════════════════════
# 크로노스 함대 — 일지/리뷰 길이·토큰·비용 측정 도구
# ──────────────────────────────────────────────
# AI 참모(09_ask)의 일지 컨텍스트 절단(daily 1500 / weekly 2500 /
# monthly 3500 / quarterly 4000자)이 실제 내 리뷰 분량에 비해
# 적절한지, 절단을 안 하면 토큰·비용이 얼마나 늘지 측정한다.
#
# 사용:
#   python -X utf8 measure_reviews.py            # 기본(주4/월3/분1) 비용 추정
#   python -X utf8 measure_reviews.py --rate 15  # 입력 1M토큰당 $15 가정
#
# 토큰은 공통 모델 레지스트리의 기본 Anthropic 모델로 센다.
# ══════════════════════════════════════════════

import sys
import statistics
import requests
from database import get_anthropic_key
from analyzers.market_review_reader import (
    list_recent_weeklies, find_weekly_review_by_month,
    list_recent_monthlies, find_monthly_review,
    list_recent_quarterlies, find_quarterly_review,
)
from ai_models import DEFAULT_ANTHROPIC_MODEL_KEY, api_id

CAPS = {"weekly": 2500, "monthly": 3500, "quarterly": 4000}
# AI 참모 기본 선택 (Phase 12-⑫): 주간 4 / 월간 3 / 분기 1
DEFAULT_SELECT = {"weekly": 4, "monthly": 3, "quarterly": 1}

_KEY = get_anthropic_key()


def _rate_per_1m() -> float:
    if "--rate" in sys.argv:
        try:
            return float(sys.argv[sys.argv.index("--rate") + 1])
        except Exception:
            pass
    return 15.0   # 가정: 입력 1M 토큰당 $15 (실제 Opus 4.8 단가로 교체)


def count_tokens(text: str) -> int:
    if not text:
        return 0
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages/count_tokens",
            headers={"x-api-key": _KEY, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": api_id(DEFAULT_ANTHROPIC_MODEL_KEY),
                  "messages": [{"role": "user", "content": text}]},
            timeout=30,
        )
        return r.json().get("input_tokens", -1)
    except Exception as e:
        print(f"  [count_tokens 실패: {e}]")
        return -1


def gather(kind: str, n: int):
    out = []
    if kind == "weekly":
        for (y, m, w) in list_recent_weeklies(n=n):
            rv = find_weekly_review_by_month(y, m, w)
            if rv and rv.get("content"):
                out.append((f"{y}.{m}W{w}", rv["content"]))
    elif kind == "monthly":
        for (y, m) in list_recent_monthlies(n=n):
            rv = find_monthly_review(y, m)
            if rv and rv.get("content"):
                out.append((f"{y}.{m:02d}", rv["content"]))
    elif kind == "quarterly":
        for (y, q) in list_recent_quarterlies(n=n):
            rv = find_quarterly_review(y, q)
            if rv and rv.get("content"):
                out.append((f"{y}Q{q}", rv["content"]))
    return out


def main():
    rate = _rate_per_1m()
    print("=" * 64)
    print("일지/리뷰 길이·토큰·비용 측정 (절단 vs 무절단)")
    print(f"가정 입력단가: ${rate}/1M tokens  |  cap={CAPS}")
    print("=" * 64)

    sel_full, sel_capped = [], []   # 기본 선택분 텍스트 모음
    for kind in ("weekly", "monthly", "quarterly"):
        cap = CAPS[kind]
        items = gather(kind, 8)     # 최근 8건 표본
        print(f"\n### {kind.upper()} (cap {cap}자) — 표본 {len(items)}건")
        if not items:
            print("  (작성된 리뷰 없음)")
            continue
        L = [len(c) for _, c in items]
        over = [(lbl, len(c)) for lbl, c in items if len(c) > cap]
        print(f"  글자수: 최소 {min(L)} / 중앙 {int(statistics.median(L))} / "
              f"최대 {max(L)} / 평균 {int(statistics.mean(L))}")
        if over:
            print(f"  ⚠️ cap 초과 {len(over)}/{len(items)}건 → "
                  + ", ".join(f"{l}({n}자)" for l, n in over[:8]))
        else:
            print(f"  ✅ 전부 cap 이내 — 절단 발생 안 함")
        # 기본 선택 개수만큼 비용 표본에 추가
        for lbl, c in items[:DEFAULT_SELECT[kind]]:
            sel_full.append(c)
            sel_capped.append(c[:cap])

    print("\n" + "=" * 64)
    print(f"[기본 선택 주{DEFAULT_SELECT['weekly']}/월{DEFAULT_SELECT['monthly']}/"
          f"분{DEFAULT_SELECT['quarterly']}] 질문 1회당 일지 컨텍스트 비용")
    full_txt = "\n\n".join(sel_full)
    capped_txt = "\n\n".join(sel_capped)
    tok_full = count_tokens(full_txt)
    tok_capped = count_tokens(capped_txt)
    if tok_full < 0 or tok_capped < 0:
        print("  토큰 측정 실패 (API 키/네트워크 확인)")
        return
    delta = tok_full - tok_capped
    print(f"  절단 적용 : {tok_capped:>7} tokens  (현재)")
    print(f"  무절단    : {tok_full:>7} tokens")
    print(f"  차이      : +{delta} tokens / 질문")
    print(f"  비용차이  : +${delta/1_000_000*rate:.4f} / 질문  "
          f"(100질문당 +${delta/1_000_000*rate*100:.2f})")
    print("  ※ 입력 토큰만. 일지 외 시스템/함대 컨텍스트는 동일하므로 제외.")


if __name__ == "__main__":
    main()
