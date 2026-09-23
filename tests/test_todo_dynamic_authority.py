from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TODO = (ROOT / "docs" / "TODO_NEXT.md").read_text(encoding="utf-8")


def test_todo_does_not_freeze_actionable_cash_or_transition_amounts():
    forbidden = (
        "필요액: $",
        "확인 현금: $",
        "부족액: $",
        "사전 비용 제외 부족액 약 $",
        "CTA 8.44% → 5%",
    )
    assert all(value not in TODO for value in forbidden)
    assert "최신 DecisionPacket" in TODO
    assert "문서에 복사된 과거 수치로 주문하지" in TODO


def test_todo_records_native_readonly_scope_and_explicit_api_consent():
    assert "별도 어드바이저 읽기 전용 MCP 14개" in TODO
    assert "기본 운영 TODO가 아니다" in TODO
    assert "별도 과금 동의가 있을 때만 호출" in TODO
    assert "silent fallback 금지" in TODO
