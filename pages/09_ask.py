# ══════════════════════════════════════════════════════════════════════
# pages/09_ask.py
#
# 크로노스 함대 — 💬 AI 참모 (사령관 직속 자유 질문창)
# Phase 12-⑧ (v2026.05.22)
#
# 목적:
#   시스템이 알고 있는 모든 데이터(레짐/4분면/거품/함대/Layer 0·1/일지)를
#   자동으로 컨텍스트에 주입하고, 사령관이 자유롭게 질문 → AI(Opus 5/
#   Fable 5/Gemini/ChatGPT) 가 답변. Multi-turn 대화 + 대화 export.
#
# 예시 질문:
#   "100만원으로 월적립 어느 종목 사면 되냐?"
#   "현재 경제 상황 종합 브리핑"
#   "QLD 매도해야 할 시점인가?"
#
# 컨텍스트 자동 주입 (체크박스 on/off):
#   ☑ 방법론: METHODOLOGY_DIGEST(구조·의도) + THRESHOLDS(수치 정본) — v2026.07.12
#   ☑ 시스템: 레짐 + 기어/격발 진행 + 4분면 + Annex D Layer 0/1 + 거품(정식/일별)
#            + 집행 원장(K1) + 실질 노출·탄약(19-②/K4) + 보조 판정 12종
#            + 세금·환율(19-③) + 히스테리시스 + 거래량(PHASE30) — v2026.07.19 확장
#   ☑ 함대: portfolio_daily_state 최신
#   ☑ 매매: trades 실체결 최근 N건 (v2026.07.12 — ai_context.build_trades_context)
#   ☑ 일지: 주간/월간/분기 최근 N개 (+선택 일별) — G드라이브
# 주입 가시화: 🔍 사전 미리보기(일지+매매) + 📄 사후 상세(섹션/출처/전문/다운로드)
# ══════════════════════════════════════════════════════════════════════

import hashlib
import json
import os
import time
import streamlit as st
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from analyzers.ai_context import fmt_number as _fmt   # H: None/NaN 안전 포맷
from analyzers.ask_safety import (
    context_refresh_required as _context_refresh_required,
    sanitize_provider_history as _sanitize_provider_history,
)
from analyzers.execution_planner import (
    build_planning_context as _build_planning_context,
    resolve_effective_execution_state as _resolve_effective_execution_state,
    plan_contribution_for_policy as _plan_contribution,
    compare_paired_rebalance as _compare_paired_rebalance,
    plan_order_for_policy as _plan_order,
    plan_paired_rebalance as _plan_paired_rebalance,
    plan_m1_transition as _plan_m1_transition,
    plan_deep_buy_scenario as _plan_deep_buy_scenario,
    attach_paired_tax_preview as _attach_paired_tax_preview,
    attach_paired_comparison_tax_preview as _attach_paired_comparison_tax_preview,
)
from analyzers.execution_lineage import finalize_execution_plan as _finalize_execution_plan
from ui.ask_inputs import render_ask_turn_input as _render_ask_turn_input
from advisor.ask_inputs import confirmation_summary as _confirmation_summary
from analyzers.user_constraints import load_effective_user_constraints as _load_user_constraints
from config import (
    ADAPTIVE_GROWTH_POLICY as _ADAPTIVE_GROWTH_POLICY,
    LIVE_STRATEGY_POLICY as _LIVE_STRATEGY_POLICY,
    ORDER_PLANNER as _ORDER_PLANNER,
)

_ADAPTIVE_POLICY_VERSION = str(_ADAPTIVE_GROWTH_POLICY["policy_version"])
_LIVE_POLICY_VERSION = str(_LIVE_STRATEGY_POLICY["policy_version"])
from advisor.context_builder import (
    build_live_decision_packet as _build_live_decision_packet,
)
from advisor.audit import (
    append_advisor_audit as _append_advisor_audit,
    build_advisor_audit as _build_advisor_audit,
    read_advisor_audits as _read_advisor_audits,
)
from advisor.context_envelope import (
    build_context_envelope as _build_context_envelope,
)
from advisor.context_profiles import (
    TRADE_CONTEXT_PROFILE as _TRADE_CONTEXT_PROFILE,
    build_general_explanation_context as _build_general_explanation_context,
    build_trade_decision_context as _build_trade_decision_context,
    select_context_profile as _select_context_profile,
)
from advisor.contracts import (
    AdvisorRequest as _AdvisorRequest,
    AuthMode as _AuthMode,
    ProviderCapabilities as _ProviderCapabilities,
    ProviderHealth as _ProviderHealth,
    ProviderStatus as _ProviderStatus,
    canonical_json as _canonical_json,
)
from advisor.providers.api import (
    available_api_models as _available_api_models,
    call_api_chat as _call_api_chat,
    call_api_chat_result as _call_api_chat_result,
)
from advisor.providers.codex_subscription import (
    CodexSubscriptionError as _CodexSubscriptionError,
    CodexSubscriptionProvider as _CodexSubscriptionProvider,
)
from advisor.prompt_policy import BASE_ADVISOR_SYSTEM_PROMPT
from advisor.model_policy import (
    CODEX_DEEP_TIMEOUT_SECONDS as _CODEX_DEEP_TIMEOUT_SECONDS,
    CODEX_GENERAL_TIMEOUT_SECONDS as _CODEX_GENERAL_TIMEOUT_SECONDS,
    CODEX_REASONING_DEFAULT as _CODEX_REASONING_DEFAULT,
    CODEX_REASONING_HIGH_STAKES as _CODEX_REASONING_HIGH_STAKES,
    CODEX_REASONING_TRADE as _CODEX_REASONING_TRADE,
    CODEX_SUBSCRIPTION_MODEL as _CODEX_SUBSCRIPTION_MODEL,
    CODEX_TRADE_TIMEOUT_SECONDS as _CODEX_TRADE_TIMEOUT_SECONDS,
    select_codex_reasoning_effort as _select_codex_reasoning_effort,
)
from advisor.reliability import (
    CODEX_CONTRACT_VERSION as _CODEX_CONTRACT_VERSION,
    codex_circuit_state as _codex_circuit_state,
)
from advisor.provider_projection import (
    provider_payload_characters as _provider_payload_characters,
)
from advisor.response_guard import finalize_provider_reply as _finalize_provider_reply
from advisor.evaluation import evaluate_structured_response as _evaluate_structured_response
from advisor.research import (
    build_external_research_packet as _build_external_research_packet,
    research_history_notice as _research_history_notice,
)
from advisor.router import route_provider as _route_provider


@st.cache_resource(show_spinner=False)
def _codex_subscription_provider() -> _CodexSubscriptionProvider:
    return _CodexSubscriptionProvider()


@st.cache_data(ttl=30, show_spinner=False)
def _probe_codex_subscription() -> _ProviderStatus:
    return _codex_subscription_provider().probe()


def _api_provider_status(models: dict[str, str]) -> _ProviderStatus:
    ready = bool(models)
    return _ProviderStatus(
        provider_id="paid_api",
        health=_ProviderHealth.READY if ready else _ProviderHealth.UNAVAILABLE,
        auth_mode=_AuthMode.API_KEY,
        billing_label="별도 사용량 과금 API",
        capabilities=_ProviderCapabilities(
            structured_output=False,
            conversation_resume=True,
            local_subscription_auth=False,
            tool_calling=True,
            usage_reporting=False,
        ),
        detail=(
            f"사용 가능한 API 모델 {len(models)}개"
            if ready else "secrets.json에 사용 가능한 API key가 없습니다."
        ),
    )


@st.cache_data(show_spinner=False)
def _advisor_response_schema() -> dict:
    schema_path = (
        Path(__file__).resolve().parents[1]
        / "advisor" / "schemas" / "advisor_response_v3.json"
    )
    return json.loads(schema_path.read_text(encoding="utf-8"))


@st.cache_data(ttl=60, show_spinner=False)
def _load_visible_strategy_authority() -> dict:
    from database import (
        load_latest_strategy_policy_snapshot,
        load_strategy_migration_state,
    )
    from analyzers.strategy_transition import resolve_strategy_authority

    snapshot = load_latest_strategy_policy_snapshot()
    migration = load_strategy_migration_state()
    authority = resolve_strategy_authority(snapshot, migration)
    plan = (snapshot or {}).get("transition_plan") or {}
    return {"authority": authority, "plan": plan}


st.title("💬 AI 상담")
from ui.console_components import render_page_link
render_page_link("pages/01_strategy_tactics.py", label="M1·딥바이 계산은 전략·전술에서 AI 없이", icon="🧮")
st.caption(
    "시스템 데이터 + 사령관 작성 일지를 모두 알고 있는 AI 에게 자유롭게 질문하세요. "
    "Multi-turn 대화 지원 (이전 맥락 유지)."
)
try:
    _visible_strategy = _load_visible_strategy_authority()
    _visible_authority = _visible_strategy["authority"]
    if _visible_authority.get("adaptive_production"):
        st.success(
            f"AI 답변 권위: `{_ADAPTIVE_POLICY_VERSION}`이 유일한 생산 판단 정책입니다. "
            "정수 주문은 로컬 canonical plan·최신 데이터·사용 가능 CASH 원장·사용자 승인을 별도로 확인합니다."
        )
    else:
        _visible_plan = _visible_strategy.get("plan") or {}
        st.error(
            f"AI 답변 보류: `{_ADAPTIVE_POLICY_VERSION}` 생산 전환 권한을 확인하지 못했습니다. "
            "구전략으로 자동 복귀하지 않습니다. "
            f"전환안 상태: `{_visible_plan.get('state') or 'UNKNOWN'}`."
        )
except Exception as _authority_banner_exc:
    st.warning(
        "전략 권한 표시를 불러오지 못해 AI 매매 판단을 보류합니다. "
        f"구전략으로 자동 복귀하지 않습니다: {_authority_banner_exc}"
    )

# ──────────────────────────────────────────────────────────────────────
# AI 모델 선택지 (Claude + Gemini — 07_ai_analysis 와 동일 매핑)
# ──────────────────────────────────────────────────────────────────────
# AI 모델 정의는 ai_models.py 단일 레지스트리에서 가져온다 (Phase 14-⑥)
from ai_models import (
    REASONING_EFFORTS as _REASONING_EFFORTS,
    DEFAULT_EFFORT as _DEFAULT_EFFORT,
    REASONING_MODES as _REASONING_MODES,
    DEFAULT_MODE as _DEFAULT_MODE,
)

# 컨텍스트 총예산 (v2026.07.16) — Claude 입력 한도(200K 토큰) 방어.
# 실측: 전 항목 ON + 일지 전문이면 최대 ~19만 자 → 한국어 토큰 환산 시 턱밑.
# 초과 시 오래된 일지부터 자동 감축 (일별→주간→월간→분기, 각 종류 내 오래된
# 것 먼저 — ai_context.apply_context_budget). 감축 내역은 AI·UI 양쪽 고지.
_CTX_BUDGET_CHARS = 150_000

# 일지 컨텍스트 절단 상한 (v2026.05.30 — 전문 포함 / v2026.07.12 상향).
# 실측 갱신(코요리 md 전환): 주간 22~25K / 월간 ~14K / 분기 ~16K / 일별 ~11K
# → 정상 리뷰가 매번 잘리지 않도록 상한 재보정. 사실상 전문이 들어가며,
# 비정상적으로 거대한 파일만 방어. 초과 시 head-only 가 아니라
# 머리+꼬리 보존(clip_text_preserve_tail — 결론부가 말미인 실측 구조 반영).
_JOURNAL_CAP = {"daily": 12000, "weekly": 28000, "monthly": 24000,
                "quarterly": 24000}


def _context_fingerprint() -> str:
    """DB·방법론 정본 변경을 감지하는 저비용 읽기 전용 fingerprint."""
    payload: dict = {}
    try:
        from database import (
            get_connection,
            get_trade_revision,
            load_authoritative_portfolio_snapshot,
            load_cash_ledger_evidence,
        )
        with get_connection() as con:
            row = con.execute(
                "SELECT run_id, finished_at, status FROM collection_run "
                "ORDER BY started_at DESC LIMIT 1").fetchone()
            payload["collection"] = list(row) if row else None
            payload["trade_revision"] = get_trade_revision(con)
        auth = load_authoritative_portfolio_snapshot()
        payload["portfolio"] = {
            "date": auth.get("date"),
            "source_revision": auth.get("source_revision"),
            "dirty": auth.get("dirty"),
            "latest_attempt_status": auth.get("latest_attempt_status"),
        }
        cash = load_cash_ledger_evidence()
        event = dict(cash.get("latest_cash_event") or {})
        payload["cash_ledger"] = {
            "available_cash_usd": cash.get("ledger_cash_usd"),
            "latest_event": {
                key: event.get(key) for key in ("rowid", "date", "created_at")
            },
        }
    except Exception as exc:
        payload["db_error"] = type(exc).__name__
    for path in (
        "docs/METHODOLOGY_DIGEST.md",
        "docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md",
        "docs/THRESHOLDS.md",
    ):
        try:
            stat = os.stat(path)
            payload[path] = [stat.st_mtime_ns, stat.st_size]
        except OSError:
            payload[path] = None
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ──────────────────────────────────────────────────────────────────────
# 컨텍스트 빌더 — 시스템 / 함대 / 일지
# ──────────────────────────────────────────────────────────────────────

def _build_system_context() -> str:
    """레짐 + 4분면 + Annex D Layer 0/1 + 거품 + 액션 아이템.

    v2026.07.19 참모 격차 보수: 07_ai 대비·대시보드 대비 판단 누락 봉합 —
    기어/격발 진행(A1) + 집행 원장(A2) + 실질 노출·탄약(A3) + 보조 판정
    상태(A4) + 세금·환율(A5) + 히스테리시스/거래량/Layer1 상세(B).
    각 보조 블록은 핵심 계산을 막지 않되, 실패한 항목을 문맥에 명시한다.
    """
    try:
        from analyzers.regime import run_regime
        from analyzers.period_analytics import get_quadrant_snapshot
    except Exception as e:
        return f"[시스템 컨텍스트 로드 실패: {e}]"

    try:
        r = run_regime(save=False)   # 조회성 AI 컨텍스트: DB 쓰기 없음
        q = get_quadrant_snapshot(period_label="현재")
    except Exception as e:
        return f"[run_regime/quadrant 실패: {e}]"

    parts = [f"=== 시스템 전황 ({r.get('date', 'N/A')}) ==="]
    try:
        _pc = _build_planning_context(r)
        _critical = (_pc.get("data_quality") or {}).get("detail") or {}
        parts.append(
            f"[컨텍스트 기준] 생성 {_pc.get('built_at')} | "
            f"보유 {_pc.get('portfolio_asof')} rev={_pc.get('portfolio_revision')} | "
            f"환율 관측 {_pc.get('fx_asof')} | critical age={_critical}"
        )
        _cash_status = _pc.get("cash_reconciliation") or {}
        parts.append(
            f"[현금 원장 권위] {_cash_status.get('status', 'MISSING')} | "
            f"{_cash_status.get('reason', 'CASH 원장 없음')} | "
            f"사용가능=${_pc.get('cash_usd')}"
        )
    except Exception as _stamp_exc:
        parts.append(f"[컨텍스트 기준] 계산 실패: {_stamp_exc}")

    try:
        from database import (
            load_latest_strategy_policy_snapshot,
            load_strategy_migration_state,
        )
        from analyzers.strategy_transition import strategy_authority_context
        _shadow = load_latest_strategy_policy_snapshot()
        _migration = load_strategy_migration_state()
        if _shadow:
            _readiness = _shadow.get("structure_readiness") or {}
            _plan = _shadow.get("transition_plan") or {}
            parts.append(
                f"[전략 권한] {strategy_authority_context(_shadow, _migration)} | "
                f"asof={_shadow.get('as_of_date')} | "
                f"structure_ready={_readiness.get('ready_now')} "
                f"failed={_readiness.get('failed_checks') or []} | "
                f"전환 missing={_plan.get('missing_inputs') or []} | "
                f"현재 생산 판단={_ADAPTIVE_POLICY_VERSION} | 자동 주문은 OFF이며 "
                "canonical plan·사용자 승인 전에는 주문이 아님 | "
                "답변은 v2 현재 판단/구조 전환 과제/실행 조건으로 분리"
            )
            _candidate_bands = _shadow.get("bands") or {}
            _accounting = _shadow.get("portfolio_accounting") or {}
            _weights = _accounting.get("weights_pct") or {}
            _candidate_lines = []
            for _ticker, _band in _candidate_bands.items():
                if _ticker == "CASH_EQUIV":
                    _current = _readiness.get("cash_equiv_weight_pct")
                else:
                    _current = _weights.get(_ticker, 0.0 if _accounting.get("valid") else None)
                _target = _band.get("target")
                if _target is not None:
                    _candidate_lines.append(
                        f"{_ticker} 현재={_current if _current is not None else '—'}% "
                        f"목표={float(_target)*100:.2f}%"
                    )
            if _candidate_lines:
                parts.append("[새 전략 전환 나침반 · 현재 주문 아님] " + " | ".join(_candidate_lines))
        else:
            parts.append(
                f"[전략 권한 분리] 생산={_LIVE_POLICY_VERSION} | "
                f"{_ADAPTIVE_POLICY_VERSION} M0 스냅샷 없음 | "
                "후보 주문 권한 없음"
            )
    except Exception as _shadow_exc:
        parts.append(
            f"[전략 권한 분리] M0 조회 실패={_shadow_exc} | "
            f"생산={_LIVE_POLICY_VERSION} 유지"
        )

    # N3 fail-closed: 판정 신뢰도 노출 — AI 참모가 보류 상태를 인지하도록.
    if r.get("actions_usable") is False:
        parts.append(
            f"[⚠️ 판정 신뢰도] 일부 판정 실패(fail-closed): "
            f"{', '.join(r.get('degraded_judges') or [])} — 매매 지시 보류됨")
    # Phase 19-① 데이터 신뢰도 게이트 (ok 아닐 때만 — 수동 확인 강제 인지)
    _dq = r.get("data_quality") or {}
    if _dq.get("level") and _dq.get("level") != "ok":
        parts.append(
            f"[⚠️ 데이터 신뢰도] {_dq['level']} — "
            f"{_dq.get('reason') or _dq.get('label') or '입력 신선도 저하'}")

    # 레짐
    parts.append(
        f"[레짐] {r.get('label', 'N/A')} (우선순위 {r.get('priority')}) | "
        f"룰: {r.get('active_rule', 'N/A')}"
    )

    # (A1) 기어·신호등·격발 진행 — §2-D 2단 기어의 현재 위치와 남은 조건
    try:
        from config import MDD_LEVELS
        _sma20d = r.get("qqq_sma20_days", 0) or 0
        parts.append(
            f"[기어/격발 진행] 기어: {r.get('gear_state', 'standby')} | "
            f"거시 신호등: {r.get('macro_light', 'N/A')} | "
            f"20일선 안착 {_sma20d}/3일 ({r.get('qqq_sma20_status', '—')}) | "
            f"60일선: {r.get('qqq_sma60_status', '—')}")
        _qm = r.get("qqq_mdd")
        if _qm is not None and _qm > MDD_LEVELS["level1"]:
            parts.append(
                f"  · 딥바이 1단계({MDD_LEVELS['level1']*100:.0f}%)까지 "
                f"{(_qm - MDD_LEVELS['level1'])*100:.1f}%p 남음 (QQQ MDD 기준)")
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 기어·격발 진행: {type(exc).__name__}")

    # QQQ + VIX  (v2026.06.19 ④: qqq_mdd 키가 존재하되 None 이면 .get 기본값 무효
    #             → None*100 크래시. or 0 으로 None/누락 모두 0 처리)
    _qmdd = (r.get("qqq_mdd") or 0) * 100
    parts.append(
        f"[가격/변동성] QQQ MDD {_qmdd:+.2f}% | "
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
    parts.append(
        f"[Layer 1] {l1.get('label', '—')}\n"
        f"  · Sahm {l1.get('sahm', {}).get('value')} "
        f"(격발 {l1.get('sahm', {}).get('triggered')}) | "
        f"HY {l1.get('hy', {}).get('value')} "
        f"({l1.get('hy', {}).get('triggered')}) | "
        f"MOVE {l1.get('move', {}).get('value')} "
        f"({l1.get('move', {}).get('triggered')}) | "
        f"SMA120 {l1.get('qqq_sma120', {}).get('value')} "
        f"({l1.get('qqq_sma120', {}).get('triggered')})")

    # 현재 생산 전술 계산 결과. 목적지 권한은 DecisionPacket에서 별도 확인한다.
    cs = r.get("crisis_scenario") or {}
    sd = r.get("skew_divergence") or {}
    vm = r.get("vix_move_joint") or {}
    gs = r.get("golden_signal") or {}
    pr = r.get("panic_release") or {}
    accu = r.get("accumulation_split") or {}
    parts.append(
        f"[현재 생산 전술 계산 결과]\n"
        f"  · 🎯 Crisis Type: {cs.get('label', '—')}\n"
        f"  · §4-2 SKEW Divergence: {sd.get('label', '—')}\n"
        f"  · §4-3 VIX+MOVE Joint:  {vm.get('label', '—')}\n"
        f"  · ⚡ 위기 알파 골든:    {gs.get('label', '—')}\n"
        f"  · 🟢 패닉 해소:         {pr.get('label', '—')}"
    )
    if accu.get("available"):
        r1 = accu.get("rank1") or {}
        r2 = accu.get("rank2") or {}
        parts.append(
            f"  · §2-A 적립 (70/30): 1위 {r1.get('ticker')} ({r1.get('ret_1m', 0):+.2f}%) "
            f"70% / 2위 {r2.get('ticker', '—')} ({(r2.get('ret_1m') or 0):+.2f}%) 30%"
        )
    elif accu.get("gated"):
        # Phase A 게이트: 권위 스냅샷 dirty/stale → 실행 지시만 보류(신호는 유효)
        parts.append(
            f"  · ⚠️ 비중·적립 지시 **보류** — {accu.get('reason', '권위 스냅샷 미갱신')} "
            f"(레짐·경보·신호 판정은 유효, 현재 보유 의존 실행 지시만 보류)")

    # Phase 18-③ — 경기 사이클 국면 (정보성, 매매 연결 ❌)
    try:
        from analyzers.cycle_phase import classify_cycle_phase, check_quadrant_mismatch
        _cyc = classify_cycle_phase()
        _line = f"[경기 사이클 (Phase 18)] {_cyc['label']} — {_cyc['note']}"
        _mm = check_quadrant_mismatch(_cyc["phase_en"])
        if _mm:
            _line += f"\n  · {_mm}"
        parts.append(_line)
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 경기 사이클: {type(exc).__name__}")

    # 4분면 좌표 + 선행 좌표  (v2026.06.19 ④: growth 만 가드하고 inflation 은 무가드라
    #   부분 좌표(inflation=None) 시 :+.2f 크래시 → 둘 다 None 아님 확인)
    if q.get("growth") is not None and q.get("inflation") is not None:
        parts.append(
            f"[4분면 현재] ({q['growth']:+.2f}, {q['inflation']:+.2f}) "
            f"→ {q.get('quadrant_label', '—')} / Phase: {q.get('phase_primary', '—')}"
        )
        proj = q.get("projected") or {}
        if proj.get("applied") and proj.get("growth_proj") is not None \
                and proj.get("inflation_proj") is not None:
            parts.append(
                f"[4분면 선행 (6~10주 후)] "
                f"({proj['growth_proj']:+.2f}, {proj['inflation_proj']:+.2f}) "
                f"→ {proj.get('quadrant_proj', '—')} | {proj.get('reason', '')}"
            )

    # 거품
    bub = r.get("bubble_layer1") or {}
    if bub:
        bz = bub.get("composite")
        # v2026.06.16: 조건식이 f-string 리터럴 안에 들어가 있던 버그 수정
        # (값 있으면 "if bz else '—'" 문자 노출 / bz=None 이면 포맷 예외).
        _bz_str = f"{bz:+.3f}" if bz is not None else "—"
        parts.append(
            f"[§2-E 거품 상한] {bub.get('tier', '—')} "
            f"(Composite Z={_bz_str}) | "
            f"QLD 상한 {(bub.get('qld_max') or 0)*100:.0f}% | "
            f"기준: {bub.get('source', '정식(매월 1일)')}"
        )
        # 정식 vs 오늘 일별 괴리 시 명시 — "일별론 정상인데?" 혼선 방지
        _bd = r.get("bubble_daily") or {}
        if _bd.get("tier") and _bd.get("tier") != bub.get("tier"):
            parts.append(
                f"  · 오늘 일별 추정: {_bd['tier']} — 격발 기준은 정식값 "
                f"(일별은 정보성, 매월 1일 갱신)")

    # Type 2 선행 모니터 (유동성·AI capex — 정보성, 격발 미연결)
    try:
        from analyzers.liquidity_capex import assess_liquidity_capex
        _lc = assess_liquidity_capex()
        parts.append(
            f"[유동성·capex(정보성)] 유동성모멘텀={_lc['liquidity']['label']} / "
            f"반도체리더십={_lc['semi']['label']}(1층) / "
            f"실물capex={_lc['capex']['label']}(2층 분기) / "
            f"Type2 선행경보={_lc['type2_lead']['label']} — {_lc['type2_lead']['reason']}"
            + (f" [{_lc['type2_lead']['calib']}]" if _lc['type2_lead'].get('calib') else ""))
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 유동성·capex: {type(exc).__name__}")

    # (A3) 실질 위험노출 + 평시 탄약 (19-② + P29-K4) — "지금 얼마나 공격적인가"
    try:
        from analyzers.exposure import compute_exposure, ammo_floor_verdict
        _ex = compute_exposure()
        if _ex.get("available"):
            parts.append(
                f"[실질 위험노출 (19-② 정보성)] 실질 주식β {_ex['equity_beta']:.2f} | "
                f"총노출 {_ex['gross']:.2f}x | 듀레이션 {_ex['duration_yr']:.1f}yr | "
                f"금 {_ex['gold_pct']:.1f}% | 추세추종 {_ex['trend_pct']:.1f}% | "
                f"탄약(SGOV+달러현금) {_ex['cash_pct']:.1f}%")
            _af = ammo_floor_verdict(_ex.get("cash_pct"), r.get("qqq_mdd"),
                                     r.get("gear_state"))
            if _af and _af.get("warn"):
                parts.append(f"  · {_af['msg']}")
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 실질 위험노출·탄약: {type(exc).__name__}")

    # (A2) 집행 원장 (P29-K1) — 지시가 실체결로 이어졌는지 (미이행 가시화)
    try:
        from analyzers.execution_ledger import pending_directives
        _pend = pending_directives()
        _over = [d for d in _pend if d.get("state") == "overdue"]
        _wait = [d for d in _pend if d.get("state") == "pending"]
        if _over:
            parts.append(
                f"[집행 원장 🚨] 미이행 지시 {len(_over)}건 — 신호 지속 중인데 "
                f"매매 기록 없음 (판단이 아닌 집행의 문제 감시):")
            for d in _over[:3]:
                parts.append(
                    f"  · {d.get('label') or d.get('rule_id')} — "
                    f"{d.get('ticker')} {d.get('action')} "
                    f"(발행 {d.get('fired_date')}, 경과 {d.get('elapsed_bd')}영업일)")
        elif _wait:
            parts.append(f"[집행 원장] 집행 대기 {len(_wait)}건 (매칭 윈도 5영업일 내)")
        else:
            parts.append("[집행 원장] 미이행 지시 없음")
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 집행 원장: {type(exc).__name__}")

    # (A4) 보조 판정 상태 — §룰별 현재 label (룰 문맥 질문 즉답용)
    try:
        _judges = [
            ("§2-E 컷로스", r.get("cutloss")),
            ("§2-B SKEW 감속", r.get("skew_brake")),
            ("§4-A 모래시계", r.get("hourglass")),
            ("§3-B 휩소 필터", r.get("whipsaw")),
            ("§4-1 MOVE 밴드", r.get("move_band")),
            ("§INFLATION 특수", r.get("inflation_special")),
            ("§2-F 상시 TLH", r.get("tlh")),
            ("§2-C#5 연말 TLH", r.get("year_end_tlh")),
            ("역VIX 트리거", r.get("reverse_vix")),
        ]
        _jl = [f"  · {name}: {j.get('label')}" for name, j in _judges
               if isinstance(j, dict) and j.get("label")]
        if _jl:
            parts.append("[보조 판정 상태]")
            parts.extend(_jl)
        _ca = r.get("crisis_alpha") or {}
        if _ca.get("assets"):
            _cal = " ".join(
                f"{a.get('ticker')}{a.get('readiness_icon', '')}"
                for a in _ca["assets"])
            parts.append(
                f"  · §2-D 위기 알파: {_ca.get('stage_label') or _ca.get('label', '—')} "
                f"— {_cal} (✅=수확 가능)")
        _semi = r.get("semi_signals") or {}
        parts.append(
            "  · 준 숏 SEMI: "
            + (", ".join(_semi["active"]) + " 발동"
               if _semi.get("active") else "3종 모두 미발동"))
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 보조 판정 상태: {type(exc).__name__}")

    # (A5) 세금·환율 (Phase 19-③ 이식) — 매매 조언의 세금·환전 맥락
    try:
        from analyzers.regime import _calc_realized_gains
        from analyzers.exposure import fx_zone
        _yr = int(str(r.get("date", ""))[:4] or date.today().year)
        _rg = _calc_realized_gains(_yr)
        if _rg.get("tax_available"):
            parts.append(
                f"[세금·환율] 올해 실현손익(확실분) "
                f"{_rg['realized_krw']/10000:+,.0f}만원 | "
                f"250만 공제 잔여 {_rg['remaining_deduction']/10000:,.0f}만원")
        else:
            parts.append("[세금·환율] 실현손익 산출 불가 (원가 미확인분 존재)")
        _fz = fx_zone(r.get("usdkrw_zscore"))
        parts.append(f"  · USD/KRW: {_fz[0]} {_fz[1]}")
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 세금·환율: {type(exc).__name__}")

    # (B) 히스테리시스 ACTIVE 목록 — 발동 배경 설명용
    try:
        _hyst = r.get("hysteresis") or {}
        _act = sorted(k for k, v in _hyst.items() if v == "ACTIVE")
        parts.append("[히스테리시스] ACTIVE: "
                     + (", ".join(_act) if _act else "없음"))
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 히스테리시스: {type(exc).__name__}")

    # (B) PHASE30-T2 거래량 확인 (정보성 — 격발 무연결)
    try:
        from database import get_connection, kst_today
        with get_connection() as _cv:
            _vz_row = _cv.execute(
                "SELECT value FROM market_indicators WHERE keyword='QQQ_VOL_Z' "
                "AND date<=? ORDER BY date DESC LIMIT 1",
                (kst_today().isoformat(),)).fetchone()
            _rv_row = _cv.execute(
                "SELECT value FROM market_indicators WHERE keyword='QQQ_RV20' "
                "AND date<=? ORDER BY date DESC LIMIT 1",
                (kst_today().isoformat(),)).fetchone()
        if _vz_row and _vz_row[0] is not None:
            from analyzers.volume_confirm import volume_z_verdict
            _vd = volume_z_verdict(_vz_row[0])
            if _vd:
                _line = (f"[거래량 확인 (PHASE30 정보성)] QQQ robust z "
                         f"{_vz_row[0]:+.2f} — {_vd[0]} {_vd[1]}")
                if _rv_row and _rv_row[0] is not None:
                    _line += f" | 20일 실현변동성 {_rv_row[0]:.1f}% (연율)"
                _line += " · 격발 판정과 무관"
                parts.append(_line)
    except Exception as exc:
        parts.append(f"[보조 문맥 누락] 거래량 확인: {type(exc).__name__}")

    # 액션 아이템
    ai = r.get("action_items", [])
    if ai:
        parts.append("[시스템 매매 지시서]")
        for item in ai[:5]:
            _exec = item.get("execution") or {}
            if _exec:
                _exec_text = (
                    f" | 집행={_exec.get('state')} executable={_exec.get('executable')} "
                    f"| 필요=${_exec.get('required_usd')} "
                    f"현금=${_exec.get('cash_available_usd')} "
                    f"부족=${_exec.get('cash_shortfall_usd')} "
                    f"짝매도=${_exec.get('paired_trade_usd')} "
                    f"신규현금목표=${_exec.get('new_cash_to_target_usd')} "
                    f"| 자금선택={_exec.get('funding_options') or []} "
                    f"| 사유={_exec.get('reason', '')}"
                )
            else:
                _exec_text = ""
            parts.append(
                f"  - [{item.get('action')}] {item.get('ticker')}: "
                f"{item.get('reason', '')}{_exec_text}"
            )

    return "\n".join(parts)


def _build_methodology_context() -> str:
    """투자 방법론 — 다이제스트·코어 교체 계약·임계표.

    METHODOLOGY_DIGEST.md: 우선순위 계층·프로토콜 의도 요약 (사령관 편집 가능)
    CORE_VEHICLE_REPLACEMENT_GUIDE.md: 역할 슬롯·ETF 교체 심사 계약
    THRESHOLDS.md:         config 자동 생성 수치 표 (코드=단일 진실원천)
    둘 다 repo docs/ 에서 읽는다 — G드라이브 무관, 항상 코드와 동버전.
    """
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parts = ["=== 투자 방법론 (크로노스 함대) ==="]
    try:
        from analyzers.market_review_reader import clip_text_preserve_tail as _mclip
    except Exception:
        def _mclip(t, cap):
            return t[:cap]
    for name, cap in (("METHODOLOGY_DIGEST.md", 12_000),
                      ("CORE_VEHICLE_REPLACEMENT_GUIDE.md", 18_000),
                      ("THRESHOLDS.md", 26_000)):
        path = os.path.join(repo, "docs", name)
        try:
            with open(path, encoding="utf-8") as f:
                txt = f.read()
            parts.append(f"\n--- {name} ---\n{_mclip(txt, cap)}")
        except Exception as e:
            parts.append(f"\n--- {name} 로드 실패: {e} ---")
    return "\n".join(parts)


def _build_fleet_context() -> str:
    """현행 생산 정책·현금 포함 분모 기준 최신 함대 상태."""
    try:
        from database import load_authoritative_portfolio_snapshot
        from analyzers.portfolio_policy_view import build_portfolio_policy_evidence

        portfolio_auth = load_authoritative_portfolio_snapshot()
        fleet = list(portfolio_auth.get("daily_rows") or [])
        evidence = build_portfolio_policy_evidence(fleet)
    except Exception as e:
        return f"[함대 컨텍스트 로드 실패: {e}]"

    if not portfolio_auth.get("found"):
        return "[함대] 데이터 없음 (portfolio_daily_state 미가동)"
    if evidence.get("status") != "OK":
        return (
            "[함대 정책 회계 차단] "
            f"{evidence.get('status')} · {evidence.get('reason') or '원인 미상'} · "
            "과거 목표·괴리로 폴백하지 않음"
        )

    tot_mv = float(evidence.get("total_value_usd") or 0)
    tot_pnl = float(evidence.get("total_pnl_usd") or 0)
    tot_pnl_pct = (tot_pnl / tot_mv * 100) if tot_mv > 0 else 0
    holdings = evidence.get("holdings") or []
    n_held = len(holdings)
    n_sat = sum(1 for r in holdings if r.get("is_satellite"))
    mdds = [r.get("mdd_from_peak") for r in holdings
            if r.get("mdd_from_peak") is not None
            and not r.get("is_satellite")]
    avg_mdd = (sum(mdds) / len(mdds)) if mdds else None
    fleet_date = str(
        portfolio_auth.get("date") or evidence.get("as_of_date") or "?"
    )

    parts = [
        f"=== 함대 현재 상태 ({fleet_date}) · "
        f"{evidence.get('policy_version')} / {evidence.get('market_state')} ==="
    ]
    parts.append(
        f"총 평가: ${tot_mv:,.0f} | 미실현 손익: ${tot_pnl:+,.0f} "
        f"({tot_pnl_pct:+.2f}%) | 보유 {n_held}종 (위성 {n_sat}건)"
    )
    if avg_mdd is not None:
        parts.append(f"함대 평균 MDD: {avg_mdd:+.2f}%")

    # 저장된 legacy 목표가 아니라 현재 정책 밴드(통합 QQQM+위성·현금 포함) 괴리.
    drift_sorted = (evidence.get("drift_rows") or [])[:3]
    if drift_sorted:
        parts.append("현재 정책 목표 괴리 TOP3: " + " / ".join(
            f"{r['ticker']}={r['drift_pct']:+.2f}%p" for r in drift_sorted
        ))

    # 보유 비중 TOP5
    top5 = holdings[:5]
    if top5:
        parts.append("보유 비중 TOP5:")
        for r in top5:
            sat = " (위성)" if r.get("is_satellite") else ""
            target = r.get("target_pct")
            target_text = (
                f" / 목표 {target:.1f}%" if target is not None
                else " / 개별 목표 없음(통합 버킷·상한으로 판정)"
            )
            parts.append(
                f"  · {r['ticker']:5s}{sat} 비중 {_fmt(r.get('current_pct'), '.2f', '%')}"
                f"{target_text} "
                f"손익 {_fmt(r.get('pnl_pct'), '+.2f', '%')} "
                f"MDD {_fmt(r.get('mdd_from_peak'), '+.2f', '%')}"
            )

    return "\n".join(parts)


def _journal_src(kind: str, label: str, rv: dict, cap_key: str) -> dict:
    """(P29 후속) 주입 자료 1건의 출처 메타 — '정확히 뭘 읽었나' 가시화용."""
    path = rv.get("path") or ""
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(path)) \
            .strftime("%Y-%m-%d %H:%M")
    except Exception:
        mtime = "?"
    n_chars = len(rv.get("content") or "")
    cap = _JOURNAL_CAP[cap_key]
    return {
        "종류": kind,
        "기간": label,
        "파일": os.path.basename(path) or "?",
        "수정시각": mtime,
        "주입 분량": (f"{min(n_chars, cap):,}자"
                    + (f" (중간 생략 — 원문 {n_chars:,}자, 머리+결론부 보존)"
                       if n_chars > cap else " (전문)")),
    }


def _build_journal_context(include_daily: bool = False,
                            n_daily: int = 7,
                            n_weekly: int = 4,
                            n_monthly: int = 3,
                            n_quarterly: int = 1
                            ) -> tuple[str, list[dict], list]:
    """
    (v2026.05.22 Phase 12-C 보강) G드라이브 사령관 작성 일지 종류별 선택.

    Args:
        include_daily : 일별 리뷰 포함 여부 (기본 False)
        n_daily       : 일별 N일 (include_daily=True 일 때만)
        n_weekly      : 주간 최근 N개
        n_monthly     : 월간 최근 N개
        n_quarterly   : 분기 최근 N개

    각 개수 0 이면 해당 종류 미포함.
    Returns:
        (텍스트, 출처 목록, items) — items 는 예산 감축용 구조:
        ("fixed", str) 스캐폴드 | ("block", {drop_rank, text, src}) 리뷰 1건.
        drop_rank = (종류 우선순위 일별0→주간1→월간2→분기3, -최신순 인덱스)
        — 예산 초과 시 낮은 순부터 제외 (ai_context.apply_context_budget).
    """
    try:
        from analyzers.market_review_reader import (
            is_available, find_daily_review,
            find_weekly_review_by_month, find_monthly_review,
            find_quarterly_review,
            list_recent_weeklies, list_recent_monthlies,
            list_recent_quarterlies,
            clip_text_preserve_tail as _clip,
        )
    except Exception as e:
        return f"[일지 컨텍스트 로드 실패: {e}]", [], []

    if not is_available():
        return "[일지] G드라이브 미연결", [], []

    today = date.today()
    items: list = [("fixed",
        "=== 사령관 작성 일지 (G드라이브) ===\n"
        "⚠️ [위계 고지] 아래 일지는 크로노스와 별개의 독립 시스템(코요리 CIO 등)"
        "이 산출한 참고 자료다. 여기 담긴 한도·비중·조언은 크로노스 룰의 정본이"
        " 아니며, 시스템 판정·임계표와 다르면 시스템이 우선한다. 차이가 있으면"
        " '⚖️ 관점 차이'로 병기할 것 (섞거나 평균 금지).")]
    any_found = False

    def _block(kind_rank: int, idx: int, kind: str, label: str,
               rv: dict, cap_key: str, body: str):
        items.append(("block", {
            "drop_rank": (kind_rank, -idx),
            "text": body,
            "src": _journal_src(kind, label, rv, cap_key),
        }))

    # ── 일별 (선택) — 기본 OFF ──
    if include_daily and n_daily > 0:
        items.append(("fixed", f"\n[최근 {n_daily}일 일별 리뷰]"))
        found = 0
        for delta in range(n_daily):
            d = today - timedelta(days=delta)
            rv = find_daily_review(d)
            if rv and rv.get("content"):
                _block(0, delta, "일별", d.isoformat(), rv, "daily",
                       f"\n--- {d.isoformat()} ---\n"
                       f"{_clip(rv['content'], _JOURNAL_CAP['daily'])}")
                found += 1
        if found == 0:
            items.append(("fixed", f"(최근 {n_daily}일 작성 일지 없음)"))
        else:
            any_found = True

    # ── 주간 최근 N개 ──
    if n_weekly > 0:
        weeklies = list_recent_weeklies(n=n_weekly)
        items.append(("fixed",
                      f"\n[주간 리뷰 최근 {n_weekly}개 (실제 {len(weeklies)}건)]"))
        for i, (y, m, w) in enumerate(weeklies):
            wv = find_weekly_review_by_month(y, m, w)
            if wv and wv.get("content"):
                _block(1, i, "주간", f"{y}년 {m}월 {w}주차", wv, "weekly",
                       f"\n--- {y}년 {m}월 {w}주차 ---\n"
                       f"{_clip(wv['content'], _JOURNAL_CAP['weekly'])}")
                any_found = True
        if not weeklies:
            items.append(("fixed", "(작성된 주간 리뷰 없음)"))

    # ── 월간 최근 N개 ──
    if n_monthly > 0:
        monthlies = list_recent_monthlies(n=n_monthly)
        items.append(("fixed",
                      f"\n[월간 리뷰 최근 {n_monthly}개 (실제 {len(monthlies)}건)]"))
        for i, (y, m) in enumerate(monthlies):
            rv = find_monthly_review(y, m)
            if rv and rv.get("content"):
                _block(2, i, "월간", f"{y}.{m:02d}", rv, "monthly",
                       f"\n--- {y}.{m:02d} 월간 ---\n"
                       f"{_clip(rv['content'], _JOURNAL_CAP['monthly'])}")
                any_found = True
        if not monthlies:
            items.append(("fixed", "(작성된 월간 리뷰 없음)"))

    # ── 분기 최근 N개 ──
    if n_quarterly > 0:
        quarterlies = list_recent_quarterlies(n=n_quarterly)
        items.append(("fixed",
                      f"\n[분기 리뷰 최근 {n_quarterly}개 (실제 {len(quarterlies)}건)]"))
        for i, (y, q) in enumerate(quarterlies):
            rv = find_quarterly_review(y, q)
            if rv and rv.get("content"):
                _block(3, i, "분기", f"{y}년 Q{q}", rv, "quarterly",
                       f"\n--- {y}년 Q{q} ---\n"
                       f"{_clip(rv['content'], _JOURNAL_CAP['quarterly'])}")
                any_found = True
        if not quarterlies:
            items.append(("fixed", "(작성된 분기 리뷰 없음)"))

    if not any_found:
        items.append(("fixed", "\n⚠️ 선택된 종류에 작성된 리뷰가 하나도 없습니다."))

    text = "\n".join(t if k == "fixed" else t["text"] for k, t in items)
    sources = [t["src"] for k, t in items if k == "block"]
    return text, sources, items


def _build_full_context(use_system: bool, use_fleet: bool,
                         use_journal: bool,
                         journal_opts: Optional[dict] = None,
                         use_method: bool = False,
                         use_trades: bool = False,
                         n_trades: int = 30,
                         ) -> tuple[str, dict]:
    """체크박스 옵션에 따라 컨텍스트 조합.

    반환: (텍스트, meta) — meta 는 주입 가시화용:
      sections        [{섹션, 분량(자)}]   (조합 순서 그대로)
      journal_sources [{종류, 기간, 파일, 수정시각, 주입 분량}]
      trade_records   [{날짜, 티커, 방향, 수량, 단가, 메모}]
    """
    sections: list[tuple[str, str]] = []
    j_sources: list[dict] = []
    t_records: list[dict] = []
    if use_method:
        sections.append(("방법론(다이제스트+임계표)", _build_methodology_context()))
    if use_system:
        sections.append(("시스템(레짐/4분면/L0·L1/거품)", _build_system_context()))
    if use_fleet:
        sections.append(("함대(보유 현황)", _build_fleet_context()))
    if use_trades:
        from analyzers.ai_context import build_trades_context
        t_text, t_records = build_trades_context(int(n_trades))
        sections.append((f"매매 기록(최근 {len(t_records)}건)", t_text))
    j_items: list = []
    if use_journal:
        if journal_opts is None:
            journal_opts = {}
        j_text, j_sources, j_items = _build_journal_context(**journal_opts)
        sections.append(("일지(독립 시스템 — 참고)", j_text))
    text = ("\n\n".join(t for _, t in sections)
            if sections else "(컨텍스트 비활성)")

    # ── 예산 집행 (v2026.07.16): 초과분만큼 오래된 일지 블록부터 제외 ──
    budget_dropped: list[dict] = []
    if len(text) > _CTX_BUDGET_CHARS and j_items:
        from analyzers.ai_context import apply_context_budget
        blocks = [t for k, t in j_items if k == "block"]
        fixed_chars = len(text) - sum(len(b["text"]) for b in blocks)
        kept, dropped = apply_context_budget(
            blocks, fixed_chars, _CTX_BUDGET_CHARS)
        if dropped:
            kept_ids = {id(b) for b in kept}
            drop_note = ("\n⚠️ [예산 감축] 컨텍스트 예산 "
                         f"{_CTX_BUDGET_CHARS:,}자 초과로 오래된 일지 "
                         f"{len(dropped)}건 자동 제외: "
                         + ", ".join(f"{b['src']['종류']} {b['src']['기간']}"
                                     for b in dropped))
            rebuilt = []
            for k, t in j_items:
                if k == "fixed":
                    rebuilt.append(t)
                elif id(t) in kept_ids:
                    rebuilt.append(t["text"])
            # 감축 고지를 위계 배너 바로 뒤(스캐폴드 첫 줄 다음)에 삽입
            rebuilt.insert(1, drop_note)
            j_text = "\n".join(rebuilt)
            sections[-1] = ("일지(독립 시스템 — 참고, 예산 감축)", j_text)
            j_sources = [b["src"] for b in kept]
            budget_dropped = [b["src"] for b in dropped]
            text = "\n\n".join(t for _, t in sections)

    meta = {
        "sections": [{"섹션": n, "분량(자)": f"{len(t):,}"} for n, t in sections],
        "journal_sources": j_sources,
        "trade_records": t_records,
        "budget_dropped": budget_dropped,
    }
    return text, meta


# ──────────────────────────────────────────────────────────────────────
# AI 호출 (Multi-turn)
# ──────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = BASE_ADVISOR_SYSTEM_PROMPT + """

[AI 상담 추가 규율]
사령관 작성 일지와 외부 정보는 참고 자료다. 시스템과 다른 값·방향을 말하면 섞거나
평균 내지 말고 `관점 차이`로 병기한다. 미이행 지시와 실행 게이트를 매매 질문에서
우선 확인하고, 거래량·그림자·연구 오버레이는 패킷이 부여한 권한 이상으로 승격하지
않는다. 조건부 계산은 반드시 `현재 주문 지시 아님`이라고 표시한다.
"""


# 웹 검색(옵트인) 활성 시에만 SYSTEM_PROMPT 뒤에 덧붙이는 규율 — 일지 위계와
# 동일 원리로 외부 narrative 가 시스템 판정을 오염시키지 못하게 격리.
WEB_SEARCH_ADDENDUM = """

14. [🌐 웹 검색 활성 — 외부 정보 격리 규칙] 이 대화는 웹 검색이 켜져 있다.
   · 웹 결과는 **외부 정보(narrative)** 다 — 시스템 판정·임계표(THRESHOLDS)·룰·
     함대 수치를 **절대 덮거나 대체하지 못한다**.
   · 웹에서 얻은 사실(뉴스·촉매·최근 사건)은 답변 안에서 **"🌐 외부 정보"** 로
     명확히 구분하고 **출처를 밝혀라**. 시스템 수치와 한 문장에 섞지 마라.
   · 시스템 데이터와 웹이 충돌하면 일지 위계와 동일하게 **⚖️ 병기**(시스템=정본).
   · 검색은 사실 확인(무슨 일이 있었나)에만 쓰고, 매매 판단·비중·격발 결론은
     항상 시스템 기준으로 답하라.
   · 출처가 부실하거나 확실치 않으면 단정하지 말고 그대로 밝혀라(추측 금지).
   · 공급자 원시 출처는 답변 뒤 ExternalResearchPacket으로 별도 검증된다. 출처가
     없으면 최신 외부 사실이 확인됐다고 주장하지 마라."""


def _call_claude_chat(messages: list, model: str,
                       max_tokens: int = 8000,
                       effort: str | None = None,
                       mode: str | None = None,
                       web_search: bool = False) -> str:
    """기존 UI 계약을 유지하는 공급자 중립 API adapter 연결점."""
    return _call_api_chat(
        messages,
        model,
        max_tokens=max_tokens,
        effort=effort,
        mode=mode,
        web_search=web_search,
        system_prompt=SYSTEM_PROMPT,
        web_search_addendum=WEB_SEARCH_ADDENDUM,
    )


def _call_claude_chat_result(messages: list, model: str,
                              max_tokens: int = 8000,
                              effort: str | None = None,
                              mode: str | None = None,
                              web_search: bool = False):
    """외부 출처 메타데이터까지 보존하는 API adapter 연결점."""
    return _call_api_chat_result(
        messages,
        model,
        max_tokens=max_tokens,
        effort=effort,
        mode=mode,
        web_search=web_search,
        system_prompt=SYSTEM_PROMPT,
        web_search_addendum=WEB_SEARCH_ADDENDUM,
    )


def _render_external_research(packet: dict | None) -> None:
    """실행 권위와 시각적으로 분리된 외부 리서치 패널."""
    if not packet:
        return
    identity = packet.get("identity") or {}
    request = packet.get("request") or {}
    result = packet.get("result") or {}
    status = str(result.get("status") or "UNVERIFIED_NO_SOURCES")
    source_count = int(result.get("source_count") or 0)
    if status == "SOURCES_CAPTURED":
        st.success(
            f"🌐 외부 최신 근거 · 출처 {source_count}개 확보 · RESEARCH_ONLY"
        )
    elif status == "PROVIDER_FAILED":
        st.error(
            "🌐 외부 최신 근거 수집 실패 · 시스템 판단에는 영향 없음"
        )
    else:
        st.warning(
            "🌐 웹 검색을 요청했지만 검증 가능한 출처가 없습니다. "
            "이 답변의 최신 외부 사실은 확인된 근거로 취급하지 않습니다."
        )
    with st.expander(
        f"🌐 ExternalResearchPacket v1 · {source_count}개 출처",
        expanded=(status != "SOURCES_CAPTURED"),
    ):
        st.caption(
            "외부 자료는 정보성 근거일 뿐입니다. DecisionPacket, 데이터 게이트, "
            "밴드, 현금, 주문 수량과 전략 전환 권한을 변경하지 못합니다."
        )
        st.caption(
            f"패킷 `{identity.get('packet_id') or '—'}` · 연결된 판단 "
            f"`{identity.get('decision_packet_id') or '—'}` · "
            f"{request.get('provider') or '—'} / {request.get('model') or '—'} · "
            f"조회 {identity.get('built_at') or '—'}"
        )
        queries = request.get("search_queries") or []
        if queries:
            st.markdown("**실제 검색어**")
            for query in queries:
                st.markdown(f"- {query}")
        sources = result.get("sources") or []
        if sources:
            st.markdown("**공급자가 보고한 출처**")
            for source in sources:
                title = str(source.get("title") or source.get("domain") or "출처")
                title = title.replace("[", "\\[").replace("]", "\\]")
                st.markdown(
                    f"- [{title}]({source.get('url')}) · "
                    f"`{source.get('relation') or 'consulted'}` · "
                    f"{source.get('domain') or '—'}"
                )
        warnings = result.get("warnings") or []
        if warnings:
            st.caption("검증 메모: " + ", ".join(str(value) for value in warnings))


# ──────────────────────────────────────────────────────────────────────
# 메인 UI
# ──────────────────────────────────────────────────────────────────────

# session_state 초기화
if "ask_messages" not in st.session_state:
    st.session_state.ask_messages = []
if "ask_ctx_cached" not in st.session_state:
    st.session_state.ask_ctx_cached = None    # 첫 질문 시 1회 빌드 후 캐시
if "ask_ctx_meta" not in st.session_state:
    st.session_state.ask_ctx_meta = {}        # 주입 가시화 (섹션/일지/매매)
if "ask_api_messages" not in st.session_state:
    # 화면용 메시지와 API용 메시지를 분리한다. API 히스토리는 첫 질문의 전체
    # 컨텍스트와 이후 갱신 컨텍스트를 보존한다.
    st.session_state.ask_api_messages = []
if "ask_ctx_fingerprint" not in st.session_state:
    st.session_state.ask_ctx_fingerprint = None
if "ask_ctx_built_at" not in st.session_state:
    st.session_state.ask_ctx_built_at = None
if "ask_decision_packet" not in st.session_state:
    # 질문마다 새 패킷을 만들고, 선택한 provider가 native일 때만 전송한다.
    st.session_state.ask_decision_packet = None
if "ask_decision_packet_error" not in st.session_state:
    st.session_state.ask_decision_packet_error = None
if "ask_context_envelope" not in st.session_state:
    st.session_state.ask_context_envelope = None
if "ask_context_envelope_error" not in st.session_state:
    st.session_state.ask_context_envelope_error = None
if "ask_provider_meta" not in st.session_state:
    st.session_state.ask_provider_meta = {}
if "ask_last_audit" not in st.session_state:
    st.session_state.ask_last_audit = {}
if "ask_last_sent_context" not in st.session_state:
    st.session_state.ask_last_sent_context = None
if "ask_trade_session" not in st.session_state:
    st.session_state.ask_trade_session = None

# 공급자 상태는 인증 내용을 읽지 않고 각 공식 실행 경로의 상태만 확인한다.
_codex_probe_status = _probe_codex_subscription()
try:
    _codex_circuit = _codex_circuit_state(_read_advisor_audits())
except Exception as _circuit_exc:
    _codex_circuit = None
    _codex_status = _ProviderStatus(
        provider_id="codex_subscription",
        health=_ProviderHealth.ERROR,
        auth_mode=_codex_probe_status.auth_mode,
        billing_label=_codex_probe_status.billing_label,
        capabilities=_codex_probe_status.capabilities,
        detail=("최근 AI 실행 상태를 검증하지 못했습니다. 인증 준비 상태만으로 "
                f"정상 처리하지 않습니다. ({type(_circuit_exc).__name__})"),
    )
else:
    _codex_status = _codex_probe_status
    if _codex_circuit.open:
        _codex_status = _ProviderStatus(
            provider_id="codex_subscription",
            health=_ProviderHealth.LIMITED,
            auth_mode=_codex_probe_status.auth_mode,
            billing_label=_codex_probe_status.billing_label,
            capabilities=_codex_probe_status.capabilities,
            detail=(_codex_circuit.detail + " 인증 확인과 실제 응답 성공은 별도입니다. "
                    "30분 보호 시간이 지난 뒤 다음 질문에서 1회만 시험합니다."),
        )
_available_models = _available_api_models()
_api_status = _api_provider_status(_available_models)
_provider_statuses = {
    "codex_subscription": _codex_status,
    "paid_api": _api_status,
}
_provider_labels = {
    "codex_subscription": "Codex · ChatGPT 로그인 (월정액)",
    "paid_api": "기존 AI API (별도 사용량 과금)",
}

# ── 컨트롤 패널 ──
ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([2, 3, 1])
with ctrl_col1:
    sel_provider = st.selectbox(
        "AI 연결 경로",
        list(_provider_labels.keys()),
        format_func=lambda key: _provider_labels[key],
        key="ask_provider",
    )
    _selected_status = _provider_statuses[sel_provider]
    if _selected_status.health is _ProviderHealth.READY:
        st.success(
            f"인증·실행 준비 READY · {_selected_status.billing_label}\n\n"
            f"{_selected_status.detail or ''}"
        )
    else:
        st.warning(
            f"{_selected_status.health.value} · {_selected_status.billing_label}\n\n"
            f"{_selected_status.detail or ''}"
        )
    if sel_provider == "paid_api":
        _api_options = _available_models or {
            "none": "❌ 사용 가능한 API 키 없음"
        }
        sel_model = st.selectbox(
            "API 모델",
            list(_api_options.keys()),
            format_func=lambda key: _api_options[key],
            key="ask_model",
        )
        allow_paid_api = st.checkbox(
            "이번 질문의 별도 API 과금에 동의",
            value=False,
            key="ask_paid_api_consent",
            help="체크하지 않으면 API를 호출하지 않습니다. Codex 경로로 자동 전환하지도 않습니다.",
        )
    else:
        sel_model = _CODEX_SUBSCRIPTION_MODEL
        allow_paid_api = False
        st.caption(
            f"모델 `{_CODEX_SUBSCRIPTION_MODEL}` 고정 · 일반 질문 "
            f"`{_CODEX_REASONING_DEFAULT}` · 로컬 계산이 끝난 주문 질문 "
            f"`{_CODEX_REASONING_TRADE}` · 개방형 전략 검토 "
            f"`{_CODEX_REASONING_HIGH_STAKES}`. 주문 계산은 기본적으로 로컬에서 "
            "완료하며, 명시한 심층 해설일 때만 Codex를 한 번 호출합니다. 같은 실패를 "
            "자동 재시도하거나 유료 API로 전환하지 않습니다."
        )
with ctrl_col2:
    _api_context_controls = sel_provider == "paid_api"
    st.write("**추가 원문 선택 · API 경로 전용**")
    if not _api_context_controls:
        st.caption(
            "Codex에는 최신 판단 요약·방법론과 제한된 최근 대화만 전달합니다. "
            "아래 원문 선택은 API 전용이며, 일지·전체 거래·저장 외부 분석은 "
            "Codex에 자동 전송되지 않습니다.")
    sub_c0, sub_c1, sub_c2, sub_c4, sub_c3 = st.columns(5)
    with sub_c0:
        use_method = st.checkbox("☑ 방법론", value=True, key="ask_ctx_method",
                                   disabled=not _api_context_controls,
                                   help="투자 방법론 다이제스트(우선순위 계층·"
                                        "프로토콜 의도) + 임계표(수치 정본 — "
                                        "config 자동 생성)")
    with sub_c1:
        use_system = st.checkbox("☑ 시스템", value=True, key="ask_ctx_sys",
                                   disabled=not _api_context_controls,
                                   help="레짐 + 기어/격발 진행 + 4분면 + "
                                        "Layer 0/1 + 거품 + 집행 원장 + "
                                        "실질 노출·탄약 + 보조 판정 12종 + "
                                        "세금·환율 (v2026.07.19 확장)")
    with sub_c2:
        use_fleet = st.checkbox("☑ 함대", value=True, key="ask_ctx_fleet",
                                  disabled=not _api_context_controls,
                                  help="portfolio_daily_state 최신")
    with sub_c4:
        use_trades = st.checkbox("☑ 매매", value=False, key="ask_ctx_trades",
                                   disabled=not _api_context_controls,
                                   help="trades 실체결 최근 N건 (현금 원장·"
                                        "자동 동기화 제외, 배당 표기 — 펼침에서 "
                                        "N 조절)")
    with sub_c3:
        use_journal = st.checkbox("☑ 일지", value=False, key="ask_ctx_journal",
                                    disabled=not _api_context_controls,
                                    help="G드라이브 일지 종류 (펼침에서 세부 선택)")
    deep_context = st.checkbox(
        "🧠 Codex 심층 해설 요청 (느림·단일 시도)", value=False,
        key="ask_deep_context",
        help=("켜면 최고 추론 강도로 Codex 설명을 한 번 요청합니다. 원문 일지·전체 "
              "거래내역은 보내지 않고 DecisionPacket과 최신 방법론 다이제스트만 "
              "전송합니다. 실패해도 자동 재시도하지 않습니다."),
    )
with ctrl_col3:
    if st.button("🗑️ 초기화", use_container_width=True,
                  help="대화 + 컨텍스트 캐시 모두 초기화"):
        st.session_state.pop("ask_pending_calculator_input", None)
        st.session_state.ask_messages = []
        st.session_state.ask_api_messages = []
        st.session_state.ask_ctx_cached = None
        st.session_state.ask_ctx_meta = {}
        st.session_state.ask_ctx_fingerprint = None
        st.session_state.ask_ctx_built_at = None
        st.session_state.ask_decision_packet = None
        st.session_state.ask_decision_packet_error = None
        st.session_state.ask_context_envelope = None
        st.session_state.ask_context_envelope_error = None
        st.session_state.ask_provider_meta = {}
        st.session_state.ask_last_audit = {}
        st.session_state.ask_last_sent_context = None
        st.session_state.ask_trade_session = None
        st.rerun()

# ── 응답 설정 (추론 강도·모드·최대 토큰) — v2026.07.19 (Responses API 정합) ──
with st.expander("🧠 응답 설정 — 추론 강도·모드 · 최대 출력 토큰", expanded=False):
    rc1, rc2, rc3 = st.columns([2, 1, 1])
    with rc1:
        sel_effort = st.select_slider(
            "추론 강도 (reasoning effort)",
            options=_REASONING_EFFORTS,
            value=_DEFAULT_EFFORT,
            key="ask_effort",
            help="플레이그라운드와 동일한 5단(none/low/medium/high/xhigh). "
                 "OpenAI(gpt): reasoning.effort 로 직접 적용. "
                 "Claude: none 외에는 신식 확장사고(thinking=adaptive + "
                 "output_config.effort). Gemini Flash: 동적 자동(선택 무해). "
                 "높을수록 느리고 비싸지만 복잡 추론에 유리. medium=공급자 기본.")
    with rc2:
        sel_mode = st.selectbox(
            "추론 모드", _REASONING_MODES,
            index=_REASONING_MODES.index(_DEFAULT_MODE),
            key="ask_mode",
            help="OpenAI(gpt) 전용 reasoning.mode — pro 는 심층 병렬 추론. "
                 "Claude/Gemini 는 무관(무시).")
    with rc3:
        sel_max_tokens = st.number_input(
            "최대 출력 토큰", min_value=1000, max_value=32000,
            value=16000, step=1000, key="ask_max_tokens",
            help="응답 길이 상한(캡 — 짧으면 다 안 씀, 낭비 없음). 추론 토큰이 "
                 "이 예산을 답변과 공유 → high/xhigh 는 자동으로 24K/32K 하한 상향.")
    with rc3:
        sel_web_requested = st.checkbox(
            "🌐 외부 최신 근거 함께 조사", value=False, key="ask_web",
            help="옵트인(기본 OFF·별도 API 과금). 켜면 AI 가 뉴스·최근 사건을 검색 "
                 "(OpenAI web_search / Claude web_search / Gemini google_search). "
                 "원시 출처는 ExternalResearchPacket으로 격리되고 시스템 판정·"
                 "주문·전환 권위를 갖지 않습니다.")
    sel_web = bool(sel_web_requested and sel_provider == "paid_api")
    st.caption(
        f"현재: 추론 **{sel_effort}** / 모드 **{sel_mode}** · 최대 "
        f"**{sel_max_tokens:,}토큰**(강도별 자동 상향)"
        + ("  · 🌐 **웹 검색 ON** (외부 정보 격리 — 시스템=정본, 출처 각주)"
           if sel_web else "")
        + " — Codex 월정액 경로는 자체 기본 모델·추론 설정을 사용하며 웹 검색을 허용하지 않습니다. "
          "API 경로에서만 위 설정과 웹 검색을 적용합니다.")

boundary_c1, boundary_c2 = st.columns(2)
with boundary_c1:
    st.info(
        "🧭 **내부 판단**\n\nDecisionPacket · 방법론 · 데이터 게이트 · "
        "보유·현금 · 주문 계산\n\n**실행 권위 유지**"
    )
with boundary_c2:
    if sel_web:
        st.warning(
            "🌐 **외부 최신 근거**\n\n뉴스·최근 사건 · 공급자 보고 출처 · "
            "조회시각\n\n**RESEARCH_ONLY · 실행 권위 없음**"
        )
    else:
        st.info(
            "🌐 **외부 최신 근거 OFF**\n\n현재 질문은 내부 시스템 자료만 사용합니다. "
            "Codex 월정액 경로에서는 웹검색을 허용하지 않습니다."
        )

with st.expander("💱 주문 계산 비용 — 증권사 수수료·환전 스프레드", expanded=False):
    _saved_constraints = _load_user_constraints()
    _saved_costs = _saved_constraints["execution_costs"]
    pc1, pc2, pc3, pc4 = st.columns(4)
    with pc1:
        planner_costs_confirmed = st.checkbox(
            "비용값 확정", value=bool(_saved_costs["costs_configured"]),
            key="ask_planner_costs_confirmed",
            help="본인 증권사 조건을 확인한 경우만 체크. 미체크면 계산은 추정이며 "
                 "REVIEW_REQUIRED_COSTS로 남습니다.")
    with pc2:
        planner_commission_bps = st.number_input(
            "매매 수수료 (bp)", min_value=0.0, max_value=500.0,
            value=float(_saved_costs["commission_bps"]), step=0.1,
            key="ask_planner_commission_bps")
    with pc3:
        planner_min_fee = st.number_input(
            "최소 수수료 (USD)", min_value=0.0, max_value=100.0,
            value=float(_saved_costs["minimum_commission_usd"]), step=0.01,
            key="ask_planner_min_fee")
    with pc4:
        planner_fx_spread_bps = st.number_input(
            "환전 스프레드 (bp)", min_value=0.0, max_value=1000.0,
            value=float(_saved_costs["fx_spread_bps"]), step=0.1,
            key="ask_planner_fx_spread_bps")
    _planner_cost_overrides = {
        "costs_configured": planner_costs_confirmed,
        "commission_bps": planner_commission_bps,
        "minimum_commission_usd": planner_min_fee,
        "fx_spread_bps": planner_fx_spread_bps,
    }
    st.caption(
        (f"저장된 공통 비용 기준 {_saved_constraints.get('as_of_date')}에서 시작합니다. "
         if _saved_constraints.get("found") else
         "저장된 공통 비용 기준이 없어 시스템 미확정 기본값에서 시작합니다. ")
        + "이 화면의 변경은 현재 ASK 계산에만 적용되며 공통값을 저장하지 않습니다. "
        +
        "정수 수량 기본. 시장가는 변동하므로 최신 종가 기준은 예상치이며, "
        "지정가가 명시된 경우에만 그 가격 기준 주문 계산이 확정됩니다.")

# ── 일지·매매 세부 옵션 ──
journal_opts: dict = {}
n_trades = 30
if use_journal or use_trades:
    with st.expander(
        "📚 일지·매매 세부 선택 (기본: 주간 4 + 월간 3 + 분기 1, 일별 OFF / "
        "매매 최근 30건)",
        expanded=False,
    ):
        if use_journal:
            jc1, jc2, jc3, jc4 = st.columns(4)
            with jc1:
                j_daily = st.checkbox("일별 포함", value=False, key="ask_j_daily",
                                        help="기본 OFF — 너무 간단해질 수 있음 (사용자 의도)")
                n_daily = st.number_input("일별 N일", min_value=0, max_value=30,
                                            value=7, step=1, key="ask_n_daily",
                                            disabled=not j_daily)
            with jc2:
                j_weekly = st.checkbox("주간 포함", value=True, key="ask_j_weekly")
                n_weekly = st.number_input("주간 최근 N개", min_value=0, max_value=20,
                                             value=4, step=1, key="ask_n_weekly",
                                             disabled=not j_weekly)
            with jc3:
                j_monthly = st.checkbox("월간 포함", value=True, key="ask_j_monthly")
                n_monthly = st.number_input("월간 최근 N개", min_value=0, max_value=12,
                                              value=3, step=1, key="ask_n_monthly",
                                              disabled=not j_monthly)
            with jc4:
                j_quarterly = st.checkbox("분기 포함", value=True, key="ask_j_quarterly")
                n_quarterly = st.number_input("분기 최근 N개", min_value=0, max_value=8,
                                                value=1, step=1, key="ask_n_quarterly",
                                                disabled=not j_quarterly)
            journal_opts = {
                "include_daily": j_daily,
                "n_daily":       int(n_daily) if j_daily else 0,
                "n_weekly":      int(n_weekly) if j_weekly else 0,
                "n_monthly":     int(n_monthly) if j_monthly else 0,
                "n_quarterly":   int(n_quarterly) if j_quarterly else 0,
            }
            st.caption(
                "📚 일지 전문 포함 — 안전 상한 일간 12,000 / 주간 28,000 / 월간 "
                "24,000 / 분기 24,000자 (실측 재보정 v2026.07.12 — 정상 리뷰는 "
                "전문 주입). 상한 초과 시 head-only 가 아니라 **앞 60% + 결론부 "
                "뒤 40% 보존**(중간 생략 마커로 AI 에 고지). 응답 max 8000 토큰"
                "(v2026.07.16 상향). "
                f"컨텍스트 **총예산 {_CTX_BUDGET_CHARS:,}자** — 초과 시 오래된 "
                "일지부터 자동 감축(감축 내역은 📄 상세와 AI 컨텍스트에 고지)."
            )
        if use_trades:
            n_trades = st.number_input(
                "🧾 매매 최근 N건", min_value=1, max_value=200, value=30, step=5,
                key="ask_n_trades",
                help="trades 실체결 최신 N건 (현금 원장·자동 동기화 제외, "
                     "배당은 [배당] 표기로 포함)")

        # ── (P29 후속) 참조 자료 미리보기 — '정확히 뭘 읽는지' 사전 확인 ──
        if st.button("🔍 지금 참조될 자료 확인 (일지+매매)", key="ask_j_preview",
                      help="현재 세부 선택 기준으로 실제 주입될 일지 파일 목록과 "
                           "매매 기록을 스캔합니다 (질문 전 확인용)"):
            _prev_src, _prev_tr = [], []
            with st.spinner("일지·매매 스캔 중..."):
                if use_journal:
                    _, _prev_src, _ = _build_journal_context(**journal_opts)
                if use_trades:
                    from analyzers.ai_context import build_trades_context as _btc
                    _, _prev_tr = _btc(int(n_trades))
            if use_trades:
                st.markdown(f"**🧾 매매 기록 ({len(_prev_tr)}건 주입 예정)**")
                if _prev_tr:
                    st.dataframe(_prev_tr, hide_index=True, width="stretch")
                else:
                    st.caption("체결 이력 없음 (trades 비어 있음)")
            if use_journal and _prev_src:
                st.markdown(f"**📚 일지 ({len(_prev_src)}건 주입 예정)**")
                st.dataframe(_prev_src, hide_index=True, width="stretch")
                st.caption("각 종류 안에서 최신 기간부터, 같은 기간에 파일이 "
                           "여러 개면 **가장 최근 수정본** 선택 (mtime 내림차순).")
            elif use_journal:
                # ── 원인 진단 (미연결 vs 폴더 인식 vs 파일명 규약) ──
                try:
                    from analyzers import market_review_reader as _mr
                    if not _mr.is_available():
                        st.error(
                            "❌ **G드라이브 '시장 상황 분석' 폴더 미연결.**\n\n"
                            "탐색 후보: `G:/H:/I:/J:\\내 드라이브(또는 My Drive)"
                            "\\시장 상황 분석`. Google Drive 동기화 실행 여부와 "
                            "폴더 이름(공백 포함 정확히 `시장 상황 분석`)을 "
                            "확인하세요. 드라이브가 늦게 마운트된 경우 이 버튼을 "
                            "다시 누르면 재탐색합니다.")
                    else:
                        _yrs = _mr.list_available_years()
                        st.warning("연결은 됐지만 선택된 종류에서 읽을 파일을 "
                                   "찾지 못했습니다.")
                        st.caption(f"연결 폴더: `{_mr.MARKET_REVIEW_ROOT}` | "
                                   f"인식된 연도(YYYY.MM 월 폴더 기준): "
                                   f"{_yrs if _yrs else '없음'}")
                        if not _yrs:
                            st.caption(
                                "→ 월 폴더 이름이 `YYYY.MM`(예: `2026.07`) "
                                "형식이어야 인식됩니다 — 루트 직속 또는 연도 "
                                "폴더(`2026/`) 하위 모두 지원. 다른 형식(예: "
                                "`2026년 7월`)은 못 찾습니다.")
                        else:
                            st.caption(
                                "→ 파일명 규약: 주간 `YYYY년 M월 N주차`, 월간 "
                                "`YYYY년_M월_월간리뷰`, 분기 `YYYY년_N분기_"
                                "분기리뷰`(연도 폴더/루트/월 폴더), 일별 "
                                "`YYYY년 M월 DD일`(월 폴더 또는 `N 주차/` 하위). "
                                ".txt/.docx/.md 만 인식.")
                except Exception as _de:
                    st.warning(f"진단 실패: {_de}")
        if st.session_state.get("ask_ctx_cached") is not None:
            _built = st.session_state.get("ask_ctx_built_at")
            st.caption(
                f"🕒 컨텍스트 기준: {_built.isoformat(timespec='seconds') if _built else '—'} "
                f"· {_ORDER_PLANNER['context_ttl_minutes']}분 TTL · "
                "수집/거래/보유 revision 변경 시 다음 질문에서 자동 갱신. "
                "체크박스 옵션 변경은 🗑️ 초기화 후 반영됩니다.")

st.markdown("---")

# ── 대화 영역 ──
for msg in st.session_state.ask_messages:
    role = msg["role"]
    with st.chat_message("user" if role == "user" else "assistant"):
        if role == "assistant" and msg.get("external_research"):
            st.markdown("#### 🧭 시스템 판단·AI 설명")
        st.markdown(msg["content"])
        if msg.get("input_confirmation"):
            st.caption(msg["input_confirmation"])
        if role == "assistant" and msg.get("provider_notice"):
            st.info(msg["provider_notice"])
        if role == "assistant":
            _render_external_research(msg.get("external_research"))

# ── 질문 입력 ──
user_q = st.chat_input("질문을 입력하세요... (예: 100만원 월적립 어디 사면 되냐?)")
user_q, _intent, _trade_session = _render_ask_turn_input(
    user_q, previous=st.session_state.get("ask_trade_session"))
if user_q:
    # 매 턴 저비용 fingerprint를 확인하고, 원천 변경 또는 TTL 만료 시 갱신한다.
    _now = datetime.now().astimezone()
    _audit_started_at = _now.isoformat(timespec="milliseconds")
    _audit_started_perf = time.perf_counter()
    _response_evaluation = None
    _fingerprint = _context_fingerprint()
    _refresh, _refresh_reason = _context_refresh_required(
        st.session_state.ask_ctx_fingerprint,
        st.session_state.ask_ctx_built_at,
        _fingerprint,
        ttl_minutes=int(_ORDER_PLANNER["context_ttl_minutes"]),
        now=_now,
    )
    if _refresh:
        with st.spinner("📊 시스템 컨텍스트 수집 중..."):
            ctx_text, ctx_meta = _build_full_context(
                use_system, use_fleet, use_journal,
                journal_opts=journal_opts,
                use_method=use_method,
                use_trades=use_trades,
                n_trades=int(n_trades),
            )
            st.session_state.ask_ctx_cached = ctx_text
            st.session_state.ask_ctx_meta = {
                **ctx_meta,
                "built_at": _now.isoformat(timespec="seconds"),
                "fingerprint": _fingerprint,
                "refresh_reason": _refresh_reason,
            }
            st.session_state.ask_ctx_fingerprint = _fingerprint
            st.session_state.ask_ctx_built_at = _now

    is_first = (len(st.session_state.ask_messages) == 0)
    if is_first:
        api_user_msg = (
            f"{st.session_state.ask_ctx_cached}\n\n"
            f"---\n\n[사령관 질문]\n{user_q}"
        )
    elif _refresh:
        api_user_msg = (
            f"[시스템 컨텍스트 갱신 — {_refresh_reason}; 이전 수치보다 아래가 우선]\n"
            f"{st.session_state.ask_ctx_cached}\n\n"
            f"---\n\n[사령관 질문]\n{user_q}"
        )
    else:
        api_user_msg = user_q

    # 주문/적립 질문은 로컬 결정론적 계산을 먼저 수행해 AI가 결과를 바꾸지 못하게 한다.
    st.session_state.ask_trade_session = _trade_session
    _native_turn_prompt = user_q
    _plan = None
    _planning_ctx = None
    _regime_result = None
    try:
        from analyzers.regime import run_regime as _run_regime
        _regime_result = _run_regime(save=False)
        _planning_ctx = _build_planning_context(_regime_result)
        if _intent.get("confidence") in {"high", "session"}:
            if _intent.get("kind") == "CONTRIBUTION":
                _plan = _plan_contribution(
                    _planning_ctx, amount_krw=_intent["amount_krw"],
                    cost_overrides=_planner_cost_overrides)
            elif _intent.get("kind") == "ORDER":
                _plan = _plan_order(
                    _planning_ctx,
                    ticker=_intent["ticker"],
                    amount_krw=_intent["amount_krw"],
                    action=_intent["action"],
                    funding_source=_intent["funding_source"],
                    limit_price_usd=_intent.get("limit_price_usd"),
                    cost_overrides=_planner_cost_overrides,
                )
            elif _intent.get("kind") == "PAIRED_REBALANCE":
                _comparison_destination = _intent.get(
                    "comparison_destination_ticker")
                if _comparison_destination:
                    _plan = _compare_paired_rebalance(
                        _planning_ctx,
                        source_ticker=_intent["source_ticker"],
                        source_target_weight_pct=_intent["target_weight_pct"],
                        destination_tickers=[
                            _intent["destination_ticker"],
                            _comparison_destination,
                        ],
                        conditional_exit=bool(_intent.get("conditional_exit")),
                        cost_overrides=_planner_cost_overrides,
                    )
                    _plan = _attach_paired_comparison_tax_preview(
                        _plan, _planning_ctx,
                        trade_date=date.today().isoformat())
                else:
                    _plan = _plan_paired_rebalance(
                        _planning_ctx,
                        source_ticker=_intent["source_ticker"],
                        source_target_weight_pct=_intent["target_weight_pct"],
                        destination_ticker=_intent["destination_ticker"],
                        conditional_exit=bool(_intent.get("conditional_exit")),
                        cost_overrides=_planner_cost_overrides,
                    )
                    _plan = _attach_paired_tax_preview(
                        _plan, _planning_ctx,
                        trade_date=date.today().isoformat())
            elif _intent.get("kind") in {"M1_TRANSITION", "FUNDING_SHORTFALL"}:
                _plan = _plan_m1_transition(
                    _planning_ctx,
                    new_capital_krw=int(_intent.get("amount_krw") or 0),
                    include_settled_cash=bool(_intent.get("include_settled_cash")),
                    bridge_source_tickers=list(
                        _intent.get("bridge_source_tickers") or []),
                    cost_overrides=_planner_cost_overrides,
                )
            elif _intent.get("kind") == "DEEP_BUY_SCENARIO":
                _plan = _plan_deep_buy_scenario(
                    _planning_ctx,
                    qqq_mdd_pct=_intent.get("qqq_mdd_pct"),
                    available_capital_krw=int(_intent.get("amount_krw") or 0),
                    scout_executed=bool(_intent.get("scout_executed")),
                    sma20_confirmed=bool(_intent.get("sma20_confirmed")),
                    sma60_confirmed=bool(_intent.get("sma60_confirmed")),
                    cost_overrides=_planner_cost_overrides,
                )
            if _plan:
                _plan = _finalize_execution_plan(_plan, _planning_ctx)
    except Exception as _plan_exc:
        _plan_failure = f"[로컬 주문 계산 실패 — 실행 금지] {_plan_exc}"
        api_user_msg += "\n\n" + _plan_failure
        _native_turn_prompt += "\n\n" + _plan_failure

    # 모든 공급자에 앞서 동일한 판단 패킷을 만든다. Codex와 명시 동의한 API 모두
    # 이 패킷을 실행 권위로 받고, 기존 장문 문맥은 설명용 하위 근거로만 유지한다.
    try:
        if _regime_result is None or _planning_ctx is None:
            raise RuntimeError("regime/planning context unavailable")
        _packet = _build_live_decision_packet(
            user_q,
            regime=_regime_result,
            planning_context=_planning_ctx,
            intent=_intent,
            execution_plan=_plan,
            built_at=_now.isoformat(timespec="seconds"),
        )
        st.session_state.ask_decision_packet = _packet
        st.session_state.ask_decision_packet_error = None
        st.session_state.ask_ctx_meta = {
            **(st.session_state.get("ask_ctx_meta") or {}),
            "decision_packet": _packet.get("identity") or {},
            "decision_packet_mode": "BUILT_NOT_SENT",
        }
    except Exception as _packet_exc:
        st.session_state.ask_decision_packet = None
        st.session_state.ask_decision_packet_error = (
            f"{type(_packet_exc).__name__}: {_packet_exc}"
        )

    # Codex는 매 질문마다 새 임시 세션이다. 원문 일지·전체 거래내역 대신 항상
    # DecisionPacket과 현행 방법론 다이제스트만 보낸다.
    _codex_effort = _select_codex_reasoning_effort(
        user_q, _intent, deep_analysis=bool(deep_context))
    if st.session_state.ask_decision_packet:
        try:
            _codex_context_profile = _select_context_profile(
                _intent, deep_context=bool(deep_context))
            _codex_context_meta = dict(st.session_state.get("ask_ctx_meta") or {})
            _digest_path = (
                Path(__file__).resolve().parents[1]
                / "docs" / "METHODOLOGY_DIGEST.md"
            )
            _digest_text = _digest_path.read_text(encoding="utf-8")
            if _codex_context_profile == _TRADE_CONTEXT_PROFILE:
                _codex_selected_context, _compact_meta = _build_trade_decision_context(
                    methodology_digest=_digest_text,
                    intent=_intent,
                    execution_plan=_plan,
                    built_at=_now.isoformat(timespec="seconds"),
                    fingerprint=_fingerprint,
                    refresh_reason=_refresh_reason,
                )
                _codex_context_meta = {**_codex_context_meta, **_compact_meta}
            else:
                _codex_selected_context, _compact_meta = (
                    _build_general_explanation_context(
                        methodology_digest=_digest_text,
                        built_at=_now.isoformat(timespec="seconds"),
                        fingerprint=_fingerprint,
                        refresh_reason=_refresh_reason,
                    )
                )
                _codex_context_meta = {**_codex_context_meta, **_compact_meta}
            st.session_state.ask_context_envelope = _build_context_envelope(
                selected_context=_codex_selected_context,
                context_meta=_codex_context_meta,
                visible_messages=st.session_state.ask_messages,
                current_question=user_q,
                packet_identity=(
                    st.session_state.ask_decision_packet.get("identity") or {}
                ),
                built_at=_now.isoformat(timespec="seconds"),
                context_profile=_codex_context_profile,
            )
            st.session_state.ask_last_sent_context = _codex_selected_context
            st.session_state.ask_context_envelope_error = None
            st.session_state.ask_ctx_meta["context_envelope"] = (
                st.session_state.ask_context_envelope.get("identity") or {}
            )
            st.session_state.ask_ctx_meta["codex_context_profile"] = (
                _codex_context_profile)
            st.session_state.ask_ctx_meta["codex_context_characters"] = len(
                _codex_selected_context)
            st.session_state.ask_ctx_meta["codex_sections"] = (
                _codex_context_meta.get("sections") or [])
            st.session_state.ask_ctx_meta["codex_profile_exclusions"] = (
                _codex_context_meta.get("profile_exclusions") or [])
        except Exception as _envelope_exc:
            st.session_state.ask_context_envelope = None
            st.session_state.ask_context_envelope_error = (
                f"{type(_envelope_exc).__name__}: {_envelope_exc}"
            )
    else:
        st.session_state.ask_context_envelope = None
        st.session_state.ask_context_envelope_error = (
            "DecisionPacket이 없어 ContextEnvelope를 만들지 않았습니다."
        )

    _api_transport_msg = api_user_msg
    st.session_state.ask_api_messages = _sanitize_provider_history(
        st.session_state.ask_api_messages)
    if st.session_state.ask_decision_packet:
        _api_transport_msg += (
            "\n\n[DecisionPacket v1 — 아래 JSON이 실행 권위이며 이전 숫자보다 우선]\n"
            + _canonical_json(st.session_state.ask_decision_packet)
        )
    _input_confirmation_text = _confirmation_summary(_intent)
    st.session_state.ask_messages.append({"role": "user", "content": user_q,
                                         "input_confirmation": _input_confirmation_text})
    st.session_state.ask_api_messages.append(
        {"role": "user", "content": _api_transport_msg})
    with st.chat_message("user"):
        st.markdown(user_q)
        if _input_confirmation_text:
            st.caption(_input_confirmation_text)

    _external_research_packet = None
    _provider_notice = None
    _packet_unavailable = not bool(st.session_state.ask_decision_packet)
    _decision_execution = dict(
        (st.session_state.ask_decision_packet or {}).get("execution") or {})
    if _packet_unavailable:
        _decision_execution = {
            "state": "BLOCKED_CONTEXT_INCOMPLETE",
            "intent": _intent,
            "production_gate": {
                "state": "BLOCKED_CONTEXT_INCOMPLETE",
                "actions_usable": False,
                "reason": (
                    "DecisionPacket 생성 실패: "
                    + str(st.session_state.ask_decision_packet_error or "unknown")
                ),
            },
        }
    _effective_execution_state, _quantity_blocked = (
        _resolve_effective_execution_state(
            plan_state=(_plan or {}).get("state"),
            execution_state=_decision_execution.get("state"),
            production_gate=_decision_execution.get("production_gate") or {},
            intent=_intent,
            plan_present=bool(_plan),
        )
    )
    with st.chat_message("assistant"):
        if _quantity_blocked:
            # 강제 차단 주문 질문은 외부 모델 호출 자체를 생략한다.
            _guarded = _finalize_provider_reply(
                "", _planning_ctx, _plan, provider_called=False,
                execution=_decision_execution)
            st.session_state.ask_provider_meta = {
                "provider": "local_deterministic_guard",
                "contract_version": _CODEX_CONTRACT_VERSION,
                "auth_mode": "local",
                "model": "none",
                "status": "PROVIDER_SKIPPED_BLOCKED_PLAN",
                "packet_mode": "LOCAL_BLOCKED_PROVIDER_SKIPPED",
            }
            st.session_state.ask_ctx_meta["decision_packet_mode"] = (
                "LOCAL_BLOCKED_PROVIDER_SKIPPED"
            )
        elif (
            _plan
            and sel_provider == "codex_subscription"
            and not deep_context
        ):
            # 주문·적립·짝매매 계산은 로컬 엔진만으로 완결한다. 사용자가 심층
            # 해설을 명시하지 않으면 동일 내용을 Codex에 보내지 않는다.
            _guarded = _finalize_provider_reply(
                "", _planning_ctx, _plan, provider_called=False,
                execution=_decision_execution)
            _provider_notice = (
                "로컬 계산과 전략 충돌 판정으로 답변을 완료했습니다. Codex 호출은 "
                "생략했습니다. 별도의 서술형 검토가 필요할 때만 상단의 ‘Codex "
                "심층 해설 요청’을 켜세요."
            )
            st.session_state.ask_provider_meta = {
                "provider": "local_deterministic_planner",
                "contract_version": _CODEX_CONTRACT_VERSION,
                "auth_mode": "local",
                "model": "none",
                "status": "PROVIDER_SKIPPED_LOCAL_COMPLETE",
                "packet_mode": "LOCAL_PLAN_COMPLETE_PROVIDER_SKIPPED",
                "provider_attempted": False,
            }
            st.session_state.ask_ctx_meta["decision_packet_mode"] = (
                "LOCAL_PLAN_COMPLETE_PROVIDER_SKIPPED"
            )
        else:
            _route = _route_provider(
                sel_provider,
                _provider_statuses,
                allow_paid_api=bool(allow_paid_api),
            )
            if not _route.allowed:
                _provider_reply = (
                    "AI 연결을 실행하지 않았습니다. "
                    f"선택 경로 상태: `{_route.reason}`. "
                    "다른 공급자로 자동 전환하지 않습니다."
                )
                _guarded = _finalize_provider_reply(
                    _provider_reply, _planning_ctx, _plan, provider_called=False,
                    execution=_decision_execution)
                st.session_state.ask_provider_meta = {
                    "provider": sel_provider,
                    "auth_mode": _selected_status.auth_mode.value,
                    "model": sel_model,
                    "status": _route.reason,
                    "packet_mode": "PROVIDER_NOT_CALLED",
                }
                st.session_state.ask_ctx_meta["decision_packet_mode"] = (
                    "PROVIDER_NOT_CALLED"
                )
            elif not st.session_state.ask_decision_packet:
                _provider_reply = (
                    "DecisionPacket 생성에 실패해 AI 공급자를 호출하지 않았습니다. "
                    "내부 판단 권위가 없으면 외부 검색만으로 투자 답변을 만들지 "
                    "않습니다. 오류 코드: `CONTEXT_INCOMPLETE`."
                )
                _guarded = _finalize_provider_reply(
                    _provider_reply, _planning_ctx, _plan, provider_called=False,
                    execution=_decision_execution)
                st.session_state.ask_provider_meta = {
                    "provider": sel_provider,
                    "auth_mode": _selected_status.auth_mode.value,
                    "model": sel_model,
                    "status": "CONTEXT_INCOMPLETE",
                    "packet_mode": "PROVIDER_NOT_CALLED",
                    "technical_detail": (
                        st.session_state.ask_decision_packet_error or "unknown"
                    ),
                }
                st.session_state.ask_ctx_meta["decision_packet_mode"] = (
                    "PROVIDER_NOT_CALLED"
                )
            elif sel_provider == "codex_subscription":
                if not st.session_state.ask_context_envelope:
                    _provider_reply = (
                        "ContextEnvelope 생성에 실패해 Codex를 호출하지 않았습니다. "
                        "선택 문맥이 완전하지 않으면 답변을 추측하지 않습니다. 오류 코드: "
                        "`CONTEXT_INCOMPLETE`. AI 상담을 초기화한 뒤 다시 질문하세요."
                    )
                    _guarded = _finalize_provider_reply(
                        _provider_reply, _planning_ctx, _plan, provider_called=False,
                        execution=_decision_execution)
                    st.session_state.ask_provider_meta = {
                        "provider": sel_provider,
                        "auth_mode": _selected_status.auth_mode.value,
                        "model": sel_model,
                        "status": "CONTEXT_INCOMPLETE",
                        "packet_mode": "PROVIDER_NOT_CALLED",
                        "technical_detail": (
                            st.session_state.ask_context_envelope_error
                            or "unknown"
                        ),
                    }
                    st.session_state.ask_ctx_meta["decision_packet_mode"] = (
                        "PROVIDER_NOT_CALLED"
                    )
                else:
                    _packet_identity = st.session_state.ask_decision_packet["identity"]
                    _native_timeout = (
                        _CODEX_DEEP_TIMEOUT_SECONDS
                        if deep_context
                        else (
                            _CODEX_TRADE_TIMEOUT_SECONDS
                            if _codex_context_profile == _TRADE_CONTEXT_PROFILE
                            else _CODEX_GENERAL_TIMEOUT_SECONDS
                        )
                    )
                    _initial_payload_chars = _provider_payload_characters(
                        packet=st.session_state.ask_decision_packet,
                        context_envelope=st.session_state.ask_context_envelope,
                        current_question=_native_turn_prompt,
                    )
                    _request = _AdvisorRequest(
                        request_id=(
                            f"{_packet_identity['packet_id']}_"
                            f"{hashlib.sha256(user_q.encode('utf-8')).hexdigest()[:10]}"
                        ),
                        packet=st.session_state.ask_decision_packet,
                        user_prompt=_native_turn_prompt,
                        response_schema=_advisor_response_schema(),
                        timeout_seconds=_native_timeout,
                        context_envelope=st.session_state.ask_context_envelope,
                        model=_CODEX_SUBSCRIPTION_MODEL,
                        reasoning_effort=_codex_effort,
                    )
                    _retry_meta = {
                        "attempted": False,
                        "count": 0,
                        "initial_payload_characters": _initial_payload_chars,
                        "initial_reasoning_effort": _codex_effort,
                        "policy": "NO_AUTOMATIC_RETRY",
                    }
                    try:
                        with st.spinner("🤖 Codex 월정액 경로로 분석 중..."):
                            _native_response = _codex_subscription_provider().invoke(
                                _request)
                        _guarded = _finalize_provider_reply(
                            _native_response.text,
                            _planning_ctx,
                            _plan,
                            provider_called=True,
                            execution=_decision_execution,
                        )
                        _response_evaluation = _evaluate_structured_response(
                            st.session_state.ask_decision_packet,
                            _native_response.structured,
                            context_envelope=st.session_state.ask_context_envelope,
                        ).as_dict()
                        st.session_state.ask_provider_meta = {
                            "provider": _native_response.provider,
                            "contract_version": _CODEX_CONTRACT_VERSION,
                            "auth_mode": _native_response.auth_mode.value,
                            "model": _native_response.model,
                            "status": "COMPLETED",
                            "packet_mode": "SENT_CODEX_SUBSCRIPTION",
                            "usage": dict(_native_response.usage or {}),
                            "reasoning_effort": _codex_effort,
                            "provider_attempted": True,
                            "provider_payload_characters": _initial_payload_chars,
                            "context_envelope": (
                                st.session_state.ask_context_envelope.get("identity")
                                or {}
                            ),
                            "evaluation": _response_evaluation,
                            "retry": _retry_meta,
                        }
                        st.session_state.ask_ctx_meta["decision_packet_mode"] = (
                            "SENT_CODEX_SUBSCRIPTION"
                        )
                    except _CodexSubscriptionError as _native_exc:
                        _provider_notice = (
                            "AI 보충 설명만 완료되지 않았습니다. 위 로컬 집행 판정과 "
                            "계산은 유효하며 유료 API로 자동 전환하지 않았습니다.\n\n"
                            "같은 조건의 자동 재시도는 중지했습니다. 최근 실패는 다음 "
                            "호출 전에 회로 차단 상태로 표시됩니다.\n\n"
                            + f"{_native_exc.user_markdown()}"
                        )
                        if _plan:
                            _guarded = _finalize_provider_reply(
                                "", _planning_ctx, _plan, provider_called=False,
                                execution=_decision_execution)
                            _packet_mode = "SENT_BUT_SUPPLEMENT_UNAVAILABLE"
                        else:
                            _guarded = _finalize_provider_reply(
                                _provider_notice, _planning_ctx, _plan,
                                provider_called=False,
                                execution=_decision_execution)
                            _provider_notice = None
                            _packet_mode = "SENT_BUT_RESPONSE_REJECTED"
                        st.session_state.ask_provider_meta = {
                            "provider": sel_provider,
                            "contract_version": _CODEX_CONTRACT_VERSION,
                            "auth_mode": _selected_status.auth_mode.value,
                            "model": sel_model,
                            "status": _native_exc.code.value,
                            "packet_mode": _packet_mode,
                            "error": _native_exc.as_dict(include_technical=True),
                            "reasoning_effort": _codex_effort,
                            "provider_attempted": True,
                            "provider_payload_characters": _initial_payload_chars,
                            "retry": _retry_meta,
                        }
                        if _native_exc.code.value == "FACT_MISMATCH":
                            _response_evaluation = {
                                "schema_version": "chronos.advisor_evaluation.v1",
                                "status": "FAIL",
                            }
                        st.session_state.ask_ctx_meta["decision_packet_mode"] = (
                            _packet_mode
                        )
            else:
                with st.spinner(
                    f"🤖 {_available_models.get(sel_model, sel_model)} API 분석 중..."
                ):
                    _api_result = _call_claude_chat_result(
                        st.session_state.ask_api_messages, model=sel_model,
                        max_tokens=sel_max_tokens,
                        effort=sel_effort, mode=sel_mode,
                        web_search=sel_web)
                _provider_reply = _api_result.text
                if sel_web:
                    _completed_at = datetime.now().astimezone().isoformat(
                        timespec="seconds")
                    try:
                        _external_research_packet = _build_external_research_packet(
                            query=user_q,
                            provider=_api_result.provider,
                            model=_api_result.model,
                            decision_packet_id=(
                                st.session_state.ask_decision_packet["identity"]["packet_id"]
                            ),
                            requested_at=_now.isoformat(timespec="seconds"),
                            completed_at=_completed_at,
                            sources=_api_result.sources,
                            search_queries=_api_result.search_queries,
                            provider_failed=_api_result.provider_failed,
                        )
                    except Exception as _research_exc:
                        _provider_reply += (
                            "\n\n⚠️ 외부 리서치 패킷 생성 실패 — 외부 최신 사실은 "
                            "검증된 근거로 취급하지 않습니다. "
                            f"({type(_research_exc).__name__})"
                        )
                _guarded = _finalize_provider_reply(
                    _provider_reply, _planning_ctx, _plan, provider_called=True,
                    execution=_decision_execution)
                _response_evaluation = _evaluate_structured_response(
                    st.session_state.ask_decision_packet, None
                ).as_dict()
                st.session_state.ask_provider_meta = {
                    "provider": "paid_api",
                    "auth_mode": "api_key",
                    "model": sel_model,
                    "status": "COMPLETED",
                    "packet_mode": "SENT_PAID_API",
                    "external_research": (
                        (_external_research_packet or {}).get("identity") or {}
                    ),
                    "evaluation": _response_evaluation,
                }
                if _external_research_packet:
                    st.session_state.ask_ctx_meta["external_research"] = (
                        _external_research_packet.get("identity") or {}
                    )
                st.session_state.ask_ctx_meta["decision_packet_mode"] = (
                    "SENT_PAID_API"
                )
        reply = _guarded.text
        if _external_research_packet:
            st.markdown("#### 🧭 시스템 판단·AI 설명")
        st.markdown(reply)
        if _provider_notice:
            st.info(_provider_notice)
        _render_external_research(_external_research_packet)

    _assistant_message = {"role": "assistant", "content": reply}
    if _provider_notice:
        _assistant_message["provider_notice"] = _provider_notice
    _api_history_reply = reply
    if _external_research_packet:
        _assistant_message["external_research"] = _external_research_packet
        _api_history_reply += (
            "\n\n" + _research_history_notice(_external_research_packet)
            + "\n" + _canonical_json(_external_research_packet)
        )
    st.session_state.ask_messages.append(_assistant_message)
    st.session_state.ask_api_messages.append(
        {"role": "assistant", "content": _api_history_reply})

    # 원문 질문·답변·일지·인증정보는 저장하지 않는다. 사용자 질문 action마다
    # 해시·패킷·공급자·시간·가드·평가 메타데이터 한 줄만 남긴다.
    _audit_completed = datetime.now().astimezone()
    _audit_packet = st.session_state.get("ask_decision_packet") or {}
    _audit_packet_id = (
        (_audit_packet.get("identity") or {}).get("packet_id") or "no_packet"
    )
    _audit_request_id = (
        f"{_audit_packet_id}_"
        f"{hashlib.sha256(user_q.encode('utf-8')).hexdigest()[:10]}"
    )
    try:
        _audit_record = _build_advisor_audit(
            request_id=_audit_request_id,
            question=user_q,
            packet=_audit_packet,
            context_envelope=st.session_state.get("ask_context_envelope"),
            provider_meta=st.session_state.get("ask_provider_meta") or {},
            guarded_response=_guarded,
            evaluation=(
                _response_evaluation
                or (st.session_state.get("ask_provider_meta") or {}).get("evaluation")
            ),
            started_at=_audit_started_at,
            completed_at=_audit_completed.isoformat(timespec="milliseconds"),
            duration_ms=round((time.perf_counter() - _audit_started_perf) * 1000),
        )
        _append_advisor_audit(_audit_record)
        st.session_state.ask_last_audit = {
            "audit_id": _audit_record["audit_id"],
            "status": "RECORDED",
            "evaluation": _audit_record.get("evaluation") or {},
        }
    except Exception as _audit_exc:
        st.session_state.ask_last_audit = {
            "audit_id": None,
            "status": "AUDIT_WRITE_FAILED",
            "error_type": type(_audit_exc).__name__,
        }

# ── 하단 부수 기능 ──
if st.session_state.ask_messages:
    st.markdown("---")
    btn_c1, btn_c2 = st.columns([1, 3])
    with btn_c1:
        _provider_meta = st.session_state.get("ask_provider_meta") or {}
        _export_provider = _provider_meta.get("provider") or sel_provider
        _export_model = _provider_meta.get("model") or sel_model
        export_md = (
            "# AI 참모 대화 기록\n\n"
            f"**일시**: {date.today().isoformat()}\n"
            f"**연결 경로**: {_export_provider}\n"
            f"**모델**: {_available_models.get(_export_model, _export_model)}\n"
            f"**대화 턴**: {len(st.session_state.ask_messages) // 2}\n\n"
            "---\n\n"
        )
        for m in st.session_state.ask_messages:
            role = "👤 사령관" if m["role"] == "user" else "🤖 AI 참모"
            export_md += f"## {role}\n\n{m['content']}\n\n---\n\n"
            if m.get("provider_notice"):
                export_md += (
                    "### AI 연결 상태\n\n"
                    f"{m['provider_notice']}\n\n---\n\n"
                )
            if m.get("external_research"):
                _erp = m["external_research"]
                export_md += (
                    "### 🌐 외부 리서치 패킷 (RESEARCH_ONLY)\n\n"
                    + _research_history_notice(_erp)
                    + "\n\n"
                )
                for _source in (_erp.get("result") or {}).get("sources") or []:
                    export_md += (
                        f"- [{_source.get('title') or _source.get('domain')}]"
                        f"({_source.get('url')})\n"
                    )
                export_md += "\n---\n\n"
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
        _actual_context = (
            st.session_state.get("ask_last_sent_context")
            or st.session_state.ask_ctx_cached or "")
        ctx_size = len(_actual_context)
        _meta = st.session_state.get("ask_ctx_meta") or {}
        _context_profile = str(
            _meta.get("codex_context_profile") or "ask_selected_full_v1")
        _profile_exclusions = _meta.get("codex_profile_exclusions") or []
        _source_count_text = (
            "실제 전송 일지 0건 · 매매 0건 | "
            f"원문 캐시(미전송) 일지 {len(_meta.get('journal_sources') or [])}건 · "
            f"매매 {len(_meta.get('trade_records') or [])}건"
            if _profile_exclusions else
            f"실제 전송 일지 {len(_meta.get('journal_sources') or [])}건 · "
            f"매매 {len(_meta.get('trade_records') or [])}건"
        )
        st.caption(
            f"💬 대화: 사령관 {n_user}회 / AI {n_ai}회 | "
            f"마지막 실제 전송 문맥: {ctx_size:,} 자 · `{_context_profile}` | "
            f"{_source_count_text}"
        )
        _packet_identity = (
            (st.session_state.get("ask_decision_packet") or {}).get("identity") or {}
        )
        if _packet_identity:
            _packet_mode = str(_meta.get("decision_packet_mode") or "BUILT_NOT_SENT")
            _mode_labels = {
                "SENT_CODEX_SUBSCRIPTION": "Codex 월정액 경로에 전송 완료",
                "SENT_PAID_API": "명시 동의한 유료 API 경로에 전송 완료",
                "LOCAL_BLOCKED_PROVIDER_SKIPPED": "로컬 차단으로 외부 전송 안 함",
                "PROVIDER_NOT_CALLED": "연결 미실행",
                "SENT_BUT_RESPONSE_REJECTED": "전송했으나 안전검사로 응답 폐기",
                "SENT_BUT_SUPPLEMENT_UNAVAILABLE": "로컬 판정 완료·AI 보충설명 미완료",
                "BUILT_NOT_SENT": "생성 완료·아직 미전송",
            }
            st.caption(
                "🧭 DecisionPacket v1 · "
                f"`{_packet_identity.get('packet_id')}` · "
                f"기준 {_packet_identity.get('as_of') or '—'} · "
                f"{_mode_labels.get(_packet_mode, _packet_mode)}"
            )
            _envelope_identity = _meta.get("context_envelope") or {}
            if _envelope_identity:
                st.caption(
                    "📦 ContextEnvelope v2 · "
                    f"`{_envelope_identity.get('envelope_id')}` · "
                    f"`{_context_profile}` · 패킷과 해시 결속"
                )
        elif st.session_state.get("ask_decision_packet_error"):
            st.warning(
                "DecisionPacket 생성 실패 — Codex 월정액 경로는 호출하지 않습니다. "
                f"{st.session_state.ask_decision_packet_error}"
            )
        _provider_meta = st.session_state.get("ask_provider_meta") or {}
        if _provider_meta:
            st.caption(
                "🔌 마지막 연결 · "
                f"{_provider_meta.get('provider')} / {_provider_meta.get('auth_mode')} / "
                f"{_provider_meta.get('model')} · "
                f"추론 {_provider_meta.get('reasoning_effort') or '—'} · "
                f"상태 {_provider_meta.get('status')}"
            )
            if _provider_meta.get("provider_payload_characters") is not None:
                st.caption(
                    "📨 마지막 공급자 전송 payload · "
                    f"{int(_provider_meta['provider_payload_characters']):,}자 "
                    "(DecisionBrief·압축 ContextEnvelope·현재 질문 포함)"
                )
            _research_identity = _provider_meta.get("external_research") or {}
            if _research_identity:
                st.caption(
                    "🌐 마지막 외부 연구 · "
                    f"`{_research_identity.get('packet_id') or '—'}` · "
                    f"DecisionPacket `{_research_identity.get('decision_packet_id') or '—'}`와 "
                    "분리 결속"
                )
            _retry = _provider_meta.get("retry") or {}
            if _retry.get("policy") == "NO_AUTOMATIC_RETRY":
                st.caption("⛔ 실패 시 동일 조건 자동 재시도 없음 · 단일 공급자 호출 정책")
            _provider_error = _provider_meta.get("error") or {}
            if _provider_error:
                with st.expander("🛠️ 마지막 AI 연결 오류 상세·복구", expanded=False):
                    st.markdown(
                        f"**오류 코드:** `{_provider_error.get('code') or 'UNKNOWN'}`\n\n"
                        f"{_provider_error.get('message') or ''}"
                    )
                    for _step in _provider_error.get("recovery_steps") or []:
                        st.markdown(f"- {_step}")
                    if _provider_error.get("technical_detail"):
                        st.code(str(_provider_error["technical_detail"]))
        _last_audit = st.session_state.get("ask_last_audit") or {}
        if _last_audit:
            _eval = _last_audit.get("evaluation") or {}
            st.caption(
                "🧾 마지막 호출 감사 · "
                f"`{_last_audit.get('audit_id') or '기록 실패'}` · "
                f"감사 {_last_audit.get('status')} · "
                f"제한된 자동검사 {_eval.get('status') or '해당 없음'} · "
                "출처 경로·명시적 상태 모순 검사이며 전체 설명의 사실 정확성 보증은 아닙니다."
            )

    # ── (v2026.07.12) 이 대화에 실제 주입된 컨텍스트 전체 가시화 ──
    _meta = st.session_state.get("ask_ctx_meta") or {}
    if _meta.get("sections"):
        with st.expander("📄 마지막 실제 전송 문맥 상세",
                          expanded=False):
            _actual_sections = _meta.get("codex_sections") or _meta["sections"]
            _actual_context = (
                st.session_state.get("ask_last_sent_context")
                or st.session_state.ask_ctx_cached or "")
            st.markdown(
                f"**문맥 프로필:** `{_meta.get('codex_context_profile') or 'ask_selected_full_v1'}`"
            )
            st.markdown("**섹션 구성 (실제 전송 순서)**")
            st.dataframe(_actual_sections, hide_index=True, width="stretch")
            _excluded = _meta.get("codex_profile_exclusions") or []
            if _excluded:
                st.caption("축약 프로필 제외 항목: " + ", ".join(_excluded))
            _profile_excludes_raw = bool(_excluded)
            _js = _meta.get("journal_sources") or []
            if _js and not _profile_excludes_raw:
                st.markdown(f"**📚 일지 출처 ({len(_js)}건)**")
                st.dataframe(_js, hide_index=True, width="stretch")
            _tr = _meta.get("trade_records") or []
            if _tr and not _profile_excludes_raw:
                st.markdown(f"**🧾 매매 기록 ({len(_tr)}건)**")
                st.dataframe(_tr, hide_index=True, width="stretch")
            _bd = _meta.get("budget_dropped") or []
            if _bd and not _profile_excludes_raw:
                st.markdown(f"**✂️ 예산 감축으로 제외된 일지 ({len(_bd)}건)** — "
                            f"총예산 {_CTX_BUDGET_CHARS:,}자 초과분, 오래된 순")
                st.dataframe(_bd, hide_index=True, width="stretch")
            st.markdown("**전문 — AI 가 받은 그대로**")
            st.text_area("주입 컨텍스트 전문",
                         _actual_context,
                         height=360, disabled=True,
                         label_visibility="collapsed")
            st.download_button(
                "📥 컨텍스트 전문 다운로드 (.txt)",
                data=_actual_context,
                file_name=f"ask_context_{date.today().isoformat()}.txt",
                mime="text/plain")
            st.caption(
                "주문형 질문은 원문 심층 모드를 켜지 않는 한 오래된 일지·전체 거래내역을 "
                "제외하고 DecisionPacket과 핵심 방법론만 보냅니다.")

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
