# ══════════════════════════════════════════════════════════════════════
# pages/09_ask.py
#
# 크로노스 함대 — 💬 AI 참모 (사령관 직속 자유 질문창)
# Phase 12-⑧ (v2026.05.22)
#
# 목적:
#   시스템이 알고 있는 모든 데이터(레짐/4분면/거품/함대/Layer 0·1/일지)를
#   자동으로 컨텍스트에 주입하고, 사령관이 자유롭게 질문 → AI(Opus 4.7/
#   Sonnet 4.6) 가 답변. Multi-turn 대화 + 대화 export.
#
# 예시 질문:
#   "100만원으로 월적립 어느 종목 사면 되냐?"
#   "현재 경제 상황 종합 브리핑"
#   "QLD 매도해야 할 시점인가?"
#
# 컨텍스트 자동 주입 (체크박스 on/off):
#   ☑ 시스템: 레짐 + 4분면 + Annex D Layer 0/1 + 거품
#   ☑ 함대: portfolio_daily_state 최신
#   ☑ 일지: 최근 7일 일별 + 현재 주차 주간 + 가장 최근 월간 (G드라이브)
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
from datetime import date, timedelta
from typing import Optional

from database import get_anthropic_key


st.set_page_config(page_title="AI 참모", page_icon="💬", layout="wide")
st.title("💬 AI 참모 — 사령관 직속 자유 질문")
st.caption(
    "시스템 데이터 + 사령관 작성 일지를 모두 알고 있는 AI 에게 자유롭게 질문하세요. "
    "Multi-turn 대화 지원 (이전 맥락 유지)."
)

# ──────────────────────────────────────────────────────────────────────
# AI 모델 선택지 (07_ai_analysis 와 동일)
# ──────────────────────────────────────────────────────────────────────
_MODEL_OPTIONS = {
    "claude-opus-4-7":   "🧬 Claude Opus 4.7 (최고 정밀 ★추천)",
    "claude-sonnet-4-6": "🧠 Claude Sonnet 4.6 (균형 / 빠름)",
}


# ──────────────────────────────────────────────────────────────────────
# 컨텍스트 빌더 — 시스템 / 함대 / 일지
# ──────────────────────────────────────────────────────────────────────

def _build_system_context() -> str:
    """레짐 + 4분면 + Annex D Layer 0/1 + 거품 + 액션 아이템."""
    try:
        from analyzers.regime import run_regime
        from analyzers.period_analytics import get_quadrant_snapshot
    except Exception as e:
        return f"[시스템 컨텍스트 로드 실패: {e}]"

    try:
        r = run_regime()
        q = get_quadrant_snapshot(period_label="현재")
    except Exception as e:
        return f"[run_regime/quadrant 실패: {e}]"

    parts = [f"=== 시스템 전황 ({r.get('date', 'N/A')}) ==="]

    # 레짐
    parts.append(
        f"[레짐] {r.get('label', 'N/A')} (우선순위 {r.get('priority')}) | "
        f"룰: {r.get('active_rule', 'N/A')}"
    )

    # QQQ + VIX
    parts.append(
        f"[가격/변동성] QQQ MDD {r.get('qqq_mdd', 0)*100:+.2f}% | "
        f"VIX {r.get('vix')} (기상도: {r.get('vix_weather')}) | "
        f"MOVE {r.get('move')} | HY {r.get('hy_spread')}%"
    )

    # Annex D 4단계 + Layer 0/1 (Phase 12)
    a4t = r.get("annex_d_4tier") or {}
    l0  = r.get("layer0") or {}
    l1  = r.get("layer1") or {}
    parts.append(
        f"[Annex D 4단계] {a4t.get('label', '—')} | "
        f"컷로스 모드: {r.get('cutloss_mode', 'peacetime')}"
    )
    parts.append(
        f"[Layer 0] {l0.get('label', '—')}\n"
        f"  · ICSA: {l0.get('icsa', {}).get('reason', '—')}\n"
        f"  · NFCI: {l0.get('nfci', {}).get('reason', '—')}\n"
        f"  · VIX텀: {l0.get('vix_term', {}).get('reason', '—')}\n"
        f"  · Indeed: {l0.get('indeed', {}).get('reason', '—')}"
    )
    parts.append(f"[Layer 1] {l1.get('label', '—')}")

    # 4분면 좌표 + 선행 좌표
    if q.get("growth") is not None:
        parts.append(
            f"[4분면 현재] ({q['growth']:+.2f}, {q['inflation']:+.2f}) "
            f"→ {q.get('quadrant_label', '—')} / Phase: {q.get('phase_primary', '—')}"
        )
        proj = q.get("projected") or {}
        if proj.get("applied"):
            parts.append(
                f"[4분면 선행 (6~10주 후)] "
                f"({proj['growth_proj']:+.2f}, {proj['inflation_proj']:+.2f}) "
                f"→ {proj.get('quadrant_proj', '—')} | {proj.get('reason', '')}"
            )

    # 거품
    bub = r.get("bubble_layer1") or {}
    if bub:
        bz = bub.get("composite")
        parts.append(
            f"[§2-E 거품 상한] {bub.get('tier', '—')} "
            f"(Composite Z={bz:+.3f} if bz else '—') | "
            f"QLD 상한 {(bub.get('qld_max') or 0)*100:.0f}%"
        )

    # 액션 아이템
    ai = r.get("action_items", [])
    if ai:
        parts.append("[시스템 매매 지시서]")
        for item in ai[:5]:
            parts.append(
                f"  - [{item.get('action')}] {item.get('ticker')}: "
                f"{item.get('reason', '')}"
            )

    return "\n".join(parts)


def _build_fleet_context() -> str:
    """portfolio_daily_state 최신 함대 상태."""
    try:
        from database import get_latest_portfolio_state
        fleet = get_latest_portfolio_state()
    except Exception as e:
        return f"[함대 컨텍스트 로드 실패: {e}]"

    if not fleet:
        return "[함대] 데이터 없음 (portfolio_daily_state 미가동)"

    tot_mv = sum((r.get("market_value_usd") or 0) for r in fleet)
    tot_pnl = sum((r.get("pnl_usd") or 0) for r in fleet)
    tot_pnl_pct = (tot_pnl / tot_mv * 100) if tot_mv > 0 else 0
    n_held = len(fleet)
    n_sat = sum(1 for r in fleet if r.get("is_satellite"))
    mdds = [r.get("mdd_from_peak") for r in fleet
            if r.get("mdd_from_peak") is not None
            and not r.get("is_satellite")]
    avg_mdd = (sum(mdds) / len(mdds)) if mdds else None
    fleet_date = fleet[0].get("date", "?")

    parts = [f"=== 함대 현재 상태 ({fleet_date}) ==="]
    parts.append(
        f"총 평가: ${tot_mv:,.0f} | 미실현 손익: ${tot_pnl:+,.0f} "
        f"({tot_pnl_pct:+.2f}%) | 보유 {n_held}종 (위성 {n_sat}건)"
    )
    if avg_mdd is not None:
        parts.append(f"함대 평균 MDD: {avg_mdd:+.2f}%")

    # 비중 괴리 TOP 3
    drift_sorted = sorted(
        [r for r in fleet if r.get("drift_pct") is not None],
        key=lambda r: -abs(r["drift_pct"]),
    )[:3]
    if drift_sorted:
        parts.append("비중 괴리 TOP3: " + " / ".join(
            f"{r['ticker']}={r['drift_pct']:+.2f}%" for r in drift_sorted
        ))

    # 보유 비중 TOP5
    top5 = sorted(fleet, key=lambda r: -(r.get("weight_pct") or 0))[:5]
    if top5:
        parts.append("보유 비중 TOP5:")
        for r in top5:
            sat = " (위성)" if r.get("is_satellite") else ""
            parts.append(
                f"  · {r['ticker']:5s}{sat} 비중 {r.get('weight_pct', 0):.2f}%"
                f"/{r.get('target_weight_pct', 0):.1f}% "
                f"(괴리 {r.get('drift_pct', 0):+.2f}%) "
                f"손익 {r.get('pnl_pct', 0):+.2f}% "
                f"MDD {(r.get('mdd_from_peak') or 0):+.2f}%"
            )

    return "\n".join(parts)


def _build_journal_context() -> str:
    """
    G드라이브 사령관 작성 일지:
      - 최근 7일 일별 리뷰
      - 현재 ISO 주차 주간 리뷰 (해당 월 N주차)
      - 가장 최근 월간 리뷰
    """
    try:
        from analyzers.market_review_reader import (
            is_available, find_daily_review,
            find_weekly_review_by_month, find_monthly_review,
            list_available_dailies, list_available_monthlies,
            list_available_weeklies,
        )
    except Exception as e:
        return f"[일지 컨텍스트 로드 실패: {e}]"

    if not is_available():
        return "[일지] G드라이브 미연결"

    today = date.today()
    parts = ["=== 사령관 작성 일지 (G드라이브) ==="]

    # 최근 7일 일별 리뷰
    parts.append("\n[최근 7일 일별 리뷰]")
    found_daily = 0
    for delta in range(7):
        d = today - timedelta(days=delta)
        rv = find_daily_review(d)
        if rv and rv.get("content"):
            content = rv["content"][:1500]   # 1500자 제한
            parts.append(f"\n--- {d.isoformat()} ---\n{content}")
            found_daily += 1
    if found_daily == 0:
        parts.append("(최근 7일 작성 일지 없음)")

    # 현재 주차 주간 리뷰 (월 내 N주차 — 단순화: day // 7 + 1)
    kor_week = (today.day - 1) // 7 + 1
    wv = find_weekly_review_by_month(today.year, today.month, kor_week)
    if wv and wv.get("content"):
        parts.append(f"\n[현재 주차 — {today.year}년 {today.month}월 {kor_week}주차]\n{wv['content'][:3000]}")
    else:
        # 주차 인접도 시도 (1주차 미작성 시 이전 주차도)
        for adj in [kor_week - 1, kor_week + 1]:
            if adj >= 1:
                wv2 = find_weekly_review_by_month(today.year, today.month, adj)
                if wv2 and wv2.get("content"):
                    parts.append(f"\n[{today.year}년 {today.month}월 {adj}주차 (인접)]\n{wv2['content'][:3000]}")
                    break

    # 가장 최근 월간 리뷰 (오늘 월 → 직전 월 순)
    monthly = None
    for back in range(3):
        y, m = today.year, today.month - back
        while m <= 0:
            m += 12
            y -= 1
        rv = find_monthly_review(y, m)
        if rv and rv.get("content"):
            monthly = (y, m, rv)
            break
    if monthly:
        y, m, rv = monthly
        parts.append(f"\n[가장 최근 월간 리뷰 — {y}.{m:02d}]\n{rv['content'][:4000]}")
    else:
        parts.append("\n[월간 리뷰 없음]")

    return "\n".join(parts)


def _build_full_context(use_system: bool, use_fleet: bool,
                         use_journal: bool) -> str:
    """체크박스 옵션에 따라 컨텍스트 조합."""
    parts = []
    if use_system:
        parts.append(_build_system_context())
    if use_fleet:
        parts.append(_build_fleet_context())
    if use_journal:
        parts.append(_build_journal_context())
    return "\n\n".join(parts) if parts else "(컨텍스트 비활성)"


# ──────────────────────────────────────────────────────────────────────
# AI 호출 (Multi-turn)
# ──────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """당신은 크로노스 함대 투자 시스템의 AI 참모입니다.
사령관이 자유롭게 묻는 질문에 답하되, 시스템 데이터(레짐/4분면/Layer 0·1/
함대/일지)를 모두 참조하여 정밀한 한국어 markdown 응답을 생성합니다.

핵심 원칙:
1. 시스템 판정과 절대 헌법(0~4순위)은 절대 훼손 X — 무조건 따라야 함
2. 분석은 사령관 판단을 보조 — 최종 결정은 사령관
3. 매매 조언 시 §2-A 적립 룰 + Annex D 4단계 + 컷로스 모드 모두 반영
4. 답변에 사용한 핵심 데이터(수치)는 반드시 인용
5. 불필요한 서론 없이 바로 본론
6. 사령관 작성 일지가 있으면 사령관 의도와 시스템 데이터 차이/일치 분석"""


def _call_claude_chat(messages: list, model: str,
                       max_tokens: int = 3000) -> str:
    """
    Anthropic API multi-turn 호출 (requests 직접 호출 — 의존성 X).
    07_ai_analysis.py _call_ai() 와 동일 패턴.
    """
    api_key = get_anthropic_key()
    if not api_key:
        return "❌ ANTHROPIC_API_KEY 가 secrets.json 에 없습니다."
    try:
        import requests
        headers = {
            "x-api-key":         api_key,
            "anthropic-version": "2023-06-01",
            "content-type":      "application/json",
        }
        payload = {
            "model":      model,
            "max_tokens": max_tokens,
            "system":     SYSTEM_PROMPT,
            "messages":   messages,
        }
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers=headers,
            json=payload,
            timeout=120,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("content") and len(data["content"]) > 0:
            return data["content"][0].get("text", "(빈 응답)")
        return f"(빈 응답) — raw: {data}"
    except requests.exceptions.Timeout:
        return "⚠️ API 타임아웃 (120초 초과). Opus 4.7 은 무거우니 Sonnet 4.6 도 시도해 보세요."
    except requests.exceptions.HTTPError as e:
        # API 모델 오류 (모델 ID 부정확 등) 진단 정보 노출
        try:
            err_detail = e.response.json()
            return (f"❌ HTTP 오류 {e.response.status_code}: "
                    f"{err_detail.get('error', {}).get('message', str(err_detail))}")
        except Exception:
            return f"❌ HTTP 오류: {e}"
    except Exception as e:
        return f"❌ API 호출 실패: {e}"


# ──────────────────────────────────────────────────────────────────────
# 메인 UI
# ──────────────────────────────────────────────────────────────────────

# session_state 초기화
if "ask_messages" not in st.session_state:
    st.session_state.ask_messages = []
if "ask_ctx_cached" not in st.session_state:
    st.session_state.ask_ctx_cached = None    # 첫 질문 시 1회 빌드 후 캐시

# ── 컨트롤 패널 ──
ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([2, 3, 1])
with ctrl_col1:
    sel_model = st.selectbox(
        "AI 모델",
        list(_MODEL_OPTIONS.keys()),
        format_func=lambda k: _MODEL_OPTIONS[k],
        key="ask_model",
    )
with ctrl_col2:
    st.write("**컨텍스트 자동 주입**")
    sub_c1, sub_c2, sub_c3 = st.columns(3)
    with sub_c1:
        use_system = st.checkbox("☑ 시스템", value=True, key="ask_ctx_sys",
                                   help="레짐 + 4분면 + Layer 0/1 + 거품")
    with sub_c2:
        use_fleet = st.checkbox("☑ 함대", value=True, key="ask_ctx_fleet",
                                  help="portfolio_daily_state 최신")
    with sub_c3:
        use_journal = st.checkbox("☑ 일지", value=True, key="ask_ctx_journal",
                                    help="G드라이브 최근 7일+주간+월간")
with ctrl_col3:
    if st.button("🗑️ 초기화", use_container_width=True,
                  help="대화 + 컨텍스트 캐시 모두 초기화"):
        st.session_state.ask_messages = []
        st.session_state.ask_ctx_cached = None
        st.rerun()

st.markdown("---")

# ── 대화 영역 ──
for msg in st.session_state.ask_messages:
    role = msg["role"]
    with st.chat_message("user" if role == "user" else "assistant"):
        st.markdown(msg["content"])

# ── 질문 입력 ──
user_q = st.chat_input("질문을 입력하세요... (예: 100만원 월적립 어디 사면 되냐?)")
if user_q:
    # 컨텍스트는 첫 질문 시 1회만 빌드 (Multi-turn 시 재사용)
    if st.session_state.ask_ctx_cached is None:
        with st.spinner("📊 시스템 컨텍스트 수집 중..."):
            ctx_text = _build_full_context(use_system, use_fleet, use_journal)
            st.session_state.ask_ctx_cached = ctx_text

    # user 메시지에 컨텍스트 prepend (첫 질문에만)
    is_first = (len(st.session_state.ask_messages) == 0)
    if is_first:
        full_user_msg = (
            f"{st.session_state.ask_ctx_cached}\n\n"
            f"---\n\n[사령관 질문]\n{user_q}"
        )
    else:
        full_user_msg = user_q

    st.session_state.ask_messages.append({"role": "user", "content": user_q})
    with st.chat_message("user"):
        st.markdown(user_q)

    # API 호출용 messages: 첫 질문은 컨텍스트 포함 형태로 변환
    api_messages = []
    for i, m in enumerate(st.session_state.ask_messages):
        if i == 0 and m["role"] == "user":
            api_messages.append({"role": "user", "content": full_user_msg})
        else:
            api_messages.append({"role": m["role"], "content": m["content"]})

    with st.chat_message("assistant"):
        with st.spinner(f"🤖 {_MODEL_OPTIONS[sel_model]} 분석 중..."):
            reply = _call_claude_chat(api_messages, model=sel_model)
        st.markdown(reply)

    st.session_state.ask_messages.append({"role": "assistant", "content": reply})

# ── 하단 부수 기능 ──
if st.session_state.ask_messages:
    st.markdown("---")
    btn_c1, btn_c2 = st.columns([1, 3])
    with btn_c1:
        export_md = (
            "# AI 참모 대화 기록\n\n"
            f"**일시**: {date.today().isoformat()}\n"
            f"**모델**: {_MODEL_OPTIONS[sel_model]}\n"
            f"**대화 턴**: {len(st.session_state.ask_messages) // 2}\n\n"
            "---\n\n"
        )
        for m in st.session_state.ask_messages:
            role = "👤 사령관" if m["role"] == "user" else "🤖 AI 참모"
            export_md += f"## {role}\n\n{m['content']}\n\n---\n\n"
        st.download_button(
            "📥 대화 export (.md)",
            data=export_md,
            file_name=f"ask_chat_{date.today().isoformat()}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with btn_c2:
        n_user = sum(1 for m in st.session_state.ask_messages if m["role"] == "user")
        n_ai   = sum(1 for m in st.session_state.ask_messages if m["role"] == "assistant")
        ctx_size = len(st.session_state.ask_ctx_cached or "")
        st.caption(
            f"💬 대화: 사령관 {n_user}회 / AI {n_ai}회 | "
            f"컨텍스트: {ctx_size:,} 자 (캐시됨)"
        )

# ── 빈 상태 안내 ──
if not st.session_state.ask_messages:
    st.info(
        "💡 **질문 예시**\n\n"
        "- 100만원으로 월적립하려는데 어느 종목 사면 되냐?\n"
        "- 현재 경제 상황 종합 브리핑\n"
        "- QLD 매도해야 할 시점인가? (괴리 +7.25% 인데)\n"
        "- 이번 주 가장 큰 위험 요소는?\n"
        "- Annex D Layer 0 활성되면 내가 뭘 해야 하나?\n"
        "- 최근 일지 본 결과 내가 놓친 신호 있나?\n"
    )
