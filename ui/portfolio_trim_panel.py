"""Render the shared production trim judgment without recalculating weights."""

from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from ui.console_components import format_percent_label


_ACTION_LABELS = {
    "REVIEW_TRIM_TO_SOFT_MAX": "즉시 축소 검토",
    "WATCH_NATURAL_DILUTION": "자연 희석 관찰",
}


def _check_time(raw):
    if not raw:
        return "미확인"
    try:
        observed = datetime.fromisoformat(raw)
        if observed.utcoffset() is not None:
            return observed.astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST")
    except (TypeError, ValueError):
        pass
    return "미확인"


def render_portfolio_trim(judgment):
    """Show status, review reasons and the basis behind the displayed ratios."""
    judgment = judgment or {}
    st.subheader("비중 축소 판단")
    st.caption(f"판정 확인 {_check_time(judgment.get('observed_at'))}")
    if judgment.get("state") != "READY":
        st.warning(judgment.get("reason") or "현재 비중 축소 판단을 확인할 수 없습니다.")
        return

    st.caption(judgment["basis_label"])
    with st.expander("판정 자료 기준"):
        version = " / ".join(filter(None, (judgment.get("policy_version"), judgment.get("policy_revision"))))
        st.caption(f"정책 {version or '미확인'} · {judgment['policy_as_of']}")
        st.caption(f"포트폴리오 {judgment['portfolio_as_of']} · QQQ 완료 세션 {judgment['price_as_of']}")

    controls = []
    if judgment.get("qld_limit_pct") is not None:
        controls.append(f"QLD 실효 상한 {format_percent_label(judgment['qld_limit_pct'])}")
    if judgment.get("risk_buys_blocked") is True:
        controls.append("위험자산 신규 매수 차단")
    if judgment.get("blocked_buy_tickers"):
        controls.append("신규 매수 제한 종목 " + ", ".join(judgment["blocked_buy_tickers"]))
    if controls:
        st.write(" · ".join(controls))
    for reason in judgment.get("control_reasons") or []:
        st.caption(reason)

    rows = judgment["rows"]
    if not rows:
        st.info("확인된 자료에서 축소 검토 또는 자연 희석 관찰 대상이 없습니다.")
        return

    st.dataframe([
        {"종목": row["ticker"],
         "정책 비중": format_percent_label(row["current_pct"]),
         "실효 상한": format_percent_label(row["limit_pct"]),
         "판단": _ACTION_LABELS.get(row["action"], row["action"]),
         "근거": row["reason"]}
        for row in rows
    ], hide_index=True, width="stretch")
