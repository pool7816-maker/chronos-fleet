# ══════════════════════════════════════════════════════════════════════
# tests/test_ctx_budget.py — AI 컨텍스트 예산 집행 핀 (v2026.07.16)
#
# 09_ask 총예산(150K자) 초과 시 오래된 일지 블록부터 자동 감축하는
# ai_context.apply_context_budget 의 계약: 제외 순서(일별→주간→월간→분기,
# 각 종류 내 오래된 것 먼저) / 예산 내 무손실 / kept 순서 보존.
# ══════════════════════════════════════════════════════════════════════

from analyzers.ai_context import apply_context_budget


def _b(kind: int, idx: int, size: int, tag: str) -> dict:
    return {"drop_rank": (kind, -idx), "text": "x" * size,
            "src": {"종류": tag, "기간": f"{tag}-{idx}"}}


def test_under_budget_lossless():
    blocks = [_b(1, 0, 100, "주간"), _b(2, 0, 100, "월간")]
    kept, dropped = apply_context_budget(blocks, fixed_chars=50,
                                          budget_chars=1_000)
    assert kept == blocks and dropped == []


def test_drop_order_oldest_daily_first():
    """일별(오래된 것 먼저) → 주간(오래된 것 먼저) 순으로 제외."""
    blocks = [
        _b(0, 0, 100, "일별"), _b(0, 2, 100, "일별"),   # idx2 = 더 오래됨
        _b(1, 0, 100, "주간"), _b(1, 1, 100, "주간"),
        _b(3, 0, 100, "분기"),
    ]
    # fixed 400 + 블록 500 = 900, 예산 650 → 250 초과 → 3블록 제외
    kept, dropped = apply_context_budget(blocks, fixed_chars=400,
                                          budget_chars=650)
    assert [d["src"]["기간"] for d in dropped] == \
        ["일별-2", "일별-0", "주간-1"]     # 오래된 일별 → 최신 일별 → 오래된 주간
    # 분기(최후 방어선)와 최신 주간은 생존 + 원래 순서 유지
    assert [k["src"]["기간"] for k in kept] == ["주간-0", "분기-0"]


def test_quarterly_dropped_last():
    blocks = [_b(3, 0, 100, "분기"), _b(1, 0, 100, "주간")]
    kept, dropped = apply_context_budget(blocks, fixed_chars=0,
                                          budget_chars=100)
    assert dropped[0]["src"]["종류"] == "주간"
    assert kept[0]["src"]["종류"] == "분기"


def test_frees_enough_and_stops():
    """초과분만큼만 제외 — 충분해지면 즉시 중단."""
    blocks = [_b(1, i, 1_000, "주간") for i in range(4)]
    kept, dropped = apply_context_budget(blocks, fixed_chars=0,
                                          budget_chars=2_500)
    assert len(dropped) == 2 and len(kept) == 2   # 4000→2000 (≤2500)
    assert [d["src"]["기간"] for d in dropped] == ["주간-3", "주간-2"]


def test_empty_blocks_noop():
    assert apply_context_budget([], fixed_chars=999_999,
                                 budget_chars=100) == ([], [])
