"""Deterministic tax evidence summary; never infer tax losses from drawdown."""
from numeric_utils import finite_or_none


def render_tax_review(estimate: dict, year: int) -> str:
    status = str(estimate.get("tax_status") or "UNAVAILABLE")
    known = finite_or_none(estimate.get("known_gain_krw"))
    known_text = (
        f"{known:,.0f}원 (계산 가능한 거래만)"
        if known is not None and status != "UNAVAILABLE" else "확인 불가"
    )
    affected = ", ".join(map(str, estimate.get("affected_tickers") or ())) or "별도 확인"
    return (
        f"### {year}년 세금 자료 확인\n\n"
        "내부 추정치이며 세무 신고용 확정 손익·세액이 아닙니다.\n\n"
        f"- 실현손익 계산 상태: `{status}`\n"
        f"- 실현손익 계산 가능분: {known_text}\n"
        f"- 원가 확인 대상: {affected}\n\n"
        "**TLH 후보·절세액 산출 보류**\n\n"
        "52주 고점 대비 낙폭은 내 취득원가 대비 손실이 아닙니다. "
        "현재 보유 로트의 원화 취득원가·평가환율·미실현 손익과 매도 비용이 "
        "검증된 TLH 계산 결과가 없어 종목·절세액·매도수량을 제시하지 않습니다. "
        "증권사 보유·양도소득 자료와 대조한 뒤 검토하세요.\n\n"
        "이 확인에는 AI API를 호출하지 않습니다."
    )
