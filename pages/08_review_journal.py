# ══════════════════════════════════════════════════════════════════════
# pages/08_review_journal.py
#
# 크로노스 함대 — 📓 투자 일지 & 📊 리뷰 결산 (Phase 11)
#
# 두 탭 구성:
#   ① 📓 투자 일지 — G드라이브 시장 상황 분석 폴더 뷰어
#                     일별/주간/월간/분기 리뷰 자동 매칭 표시
#   ② 📊 리뷰 결산 — period_document + 사령관 리뷰 통합 AI 회고
#                     월간/분기/연간 단위 [🤖 AI 분석] 버튼
#
# 데이터 무결성:
#   • 시장 분석 폴더: read-only (사용자 파일 수정 X)
#   • period_document: 자동 영역만 갱신 (commander_note 보존)
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
from datetime import date
from typing import Optional

from analyzers.market_review_reader import (
    MARKET_REVIEW_ROOT, is_available as mr_is_available, refresh_root,
    find_daily_review, find_weekly_review_by_month,
    find_monthly_review, find_quarterly_review,
    list_available_dailies, list_available_weeklies,
    list_available_monthlies, list_available_years,
)
from database import (
    load_period_document, list_period_documents, update_commander_note,
    get_anthropic_key, get_gemini_key,
)
from analyzers.snapshot_engine import (
    build_monthly_document, build_quarterly_document, build_yearly_document,
)
from advisor.prompt_policy import BASE_ADVISOR_SYSTEM_PROMPT, REVIEW_ONLY_ADDENDUM


st.title("📓 투자 일지·리뷰")


# ──────────────────────────────────────────────────────────────────────
# 헬퍼: 리뷰 본문 렌더링 (탭 1·2 공용)
# ──────────────────────────────────────────────────────────────────────

def _render_review_content(rv: dict, label: str):
    """리뷰 본문 렌더링 — 메타 + 본문 + 다운로드."""
    size_kb = (rv.get("size") or 0) / 1024
    st.markdown(f"### 📄 {label}")
    c1, c2, c3 = st.columns([3, 1, 1])
    with c1:
        st.caption(f"📂 {rv.get('path')}")
    with c2:
        st.caption(f"📏 {size_kb:.1f} KB ({rv.get('ext')})")
    with c3:
        if rv.get("content"):
            st.download_button(
                "💾 본문 다운로드",
                data=rv["content"],
                file_name=f"{label}.txt",
                mime="text/plain",
                key=f"dl_{rv.get('path')}",
            )

    content = rv.get("content") or ""
    if content.strip():
        st.markdown("---")
        st.text_area(
            "본문",
            value=content,
            height=600,
            disabled=True,
            label_visibility="collapsed",
            key=f"content_{rv.get('path')}",
        )
    else:
        st.warning("본문이 비어있습니다.")


# ──────────────────────────────────────────────────────────────────────
# 탭 ① 헬퍼: 단위별 뷰어
# ──────────────────────────────────────────────────────────────────────

def _render_daily_view(year: int):
    """일별 리뷰 뷰어."""
    months_with_data = []
    for m in range(1, 13):
        if list_available_dailies(year, m):
            months_with_data.append(m)
    if not months_with_data:
        st.info(f"{year}년 일별 리뷰 없음.")
        return
    default_m = max(months_with_data)
    sel_m = st.selectbox(
        "월", months_with_data,
        index=months_with_data.index(default_m),
        format_func=lambda m: f"{year}.{m:02d}",
        key="rj_daily_month",
    )

    available_dates = list_available_dailies(year, sel_m)
    if not available_dates:
        st.info(f"{year}.{sel_m:02d} 일별 리뷰 없음.")
        return

    sel_d = st.selectbox(
        f"일자 ({len(available_dates)}건)",
        available_dates,
        index=len(available_dates) - 1,
        format_func=lambda d: f"{d.isoformat()} ({['월','화','수','목','금','토','일'][d.weekday()]})",
        key="rj_daily_date",
    )

    if sel_d:
        rv = find_daily_review(sel_d)
        if rv:
            _render_review_content(rv, label=f"{sel_d.isoformat()} 일별 리뷰")
        else:
            st.warning("매칭 파일 로드 실패.")


def _render_weekly_view(year: int):
    """주간 리뷰 뷰어."""
    months_with_weekly = []
    for m in range(1, 13):
        if list_available_weeklies(year, m):
            months_with_weekly.append(m)
    if not months_with_weekly:
        st.info(
            f"{year}년 주간 리뷰 파일 없음 "
            "(파일명: 'YYYY년 M월 N주차.txt|docx')."
        )
        return
    default_m = max(months_with_weekly)
    sel_m = st.selectbox(
        "월", months_with_weekly,
        index=months_with_weekly.index(default_m),
        format_func=lambda m: f"{year}.{m:02d}",
        key="rj_weekly_month",
    )
    weeks = list_available_weeklies(year, sel_m)
    if not weeks:
        st.info(f"{year}.{sel_m:02d} 주간 리뷰 없음.")
        return
    sel_w = st.selectbox(
        f"주차 ({len(weeks)}건)",
        weeks, index=len(weeks) - 1,
        format_func=lambda w: f"{year}년 {sel_m}월 {w}주차",
        key="rj_weekly_week",
    )
    if sel_w:
        rv = find_weekly_review_by_month(year, sel_m, sel_w)
        if rv:
            _render_review_content(
                rv, label=f"{year}년 {sel_m}월 {sel_w}주차 리뷰"
            )
        else:
            st.warning("매칭 파일 로드 실패.")


def _render_monthly_view(year: int):
    """월간 리뷰 뷰어."""
    months = list_available_monthlies(year)
    if not months:
        st.info(f"{year}년 월간 리뷰 없음.")
        return
    sel_m = st.selectbox(
        f"월 ({len(months)}건)",
        months, index=len(months) - 1,
        format_func=lambda m: f"{year}.{m:02d}",
        key="rj_monthly_month",
    )
    if sel_m:
        rv = find_monthly_review(year, sel_m)
        if rv:
            _render_review_content(rv, label=f"{year}.{sel_m:02d} 월간 리뷰")
        else:
            st.warning("매칭 파일 로드 실패.")


def _render_quarterly_view(year: int):
    """분기 리뷰 뷰어."""
    sel_q = st.selectbox(
        "분기",
        [1, 2, 3, 4],
        format_func=lambda q: f"{year}년 Q{q}",
        key="rj_quarterly_q",
    )
    if sel_q:
        rv = find_quarterly_review(year, sel_q)
        if rv:
            _render_review_content(rv, label=f"{year}년 Q{sel_q} 리뷰")
        else:
            st.info(
                f"{year}년 Q{sel_q} 분기 리뷰 파일 없음. "
                "(파일명 패턴: 'YYYY년 Q분기리뷰.txt|docx')"
            )


# ──────────────────────────────────────────────────────────────────────
# 탭 ② 헬퍼: AI 호출
# ──────────────────────────────────────────────────────────────────────

# AI 모델 선택지는 ai_models.py 단일 레지스트리에서 가져온다 (Phase 14-⑥)
from ai_models import (
    MODEL_LABELS as _MODEL_OPTIONS,
    GEMINI_KEYS as _GEMINI_MODELS,
    GEMINI_ID_MAP as _GEMINI_ID_MAP,
    OPENAI_KEYS as _OPENAI_MODELS,
    OPENAI_CHAT_URL as _OPENAI_URL,
    available_labels as _available_labels,
    gemini_generation_config as _gemini_gen_cfg,
    parse_gemini_text as _parse_gemini,
    openai_payload as _openai_payload,
    parse_openai_text as _parse_openai,
)


def _run_ai_review(period_type: str, period_key: str,
                    doc: dict, commander_review: Optional[dict],
                    model: str) -> str:
    """
    AI 통합 회고 호출 (requests 직접 호출 — anthropic 의존성 X).
    """
    # v2026.07.12: 키 검사는 공급자 분기 안에서 — Claude 키 없이도
    # Gemini/OpenAI 모델은 사용 가능해야 한다 (기존엔 anthropic 키 전역 게이트).
    api_key = get_anthropic_key()

    period_label_map = {
        "monthly":   "월간",
        "quarterly": "분기",
        "yearly":    "연간",
    }
    label = period_label_map.get(period_type, period_type)

    # 컨텍스트 구성
    sys_summary = doc.get("summary") or ""
    se = doc.get("self_evaluation") or {}
    fs = doc.get("fleet_state") or {}

    cmd_text = ""
    if commander_review and commander_review.get("content"):
        cmd_text = (commander_review["content"] or "")[:8000]
    else:
        cmd_text = "(이 기간 사령관 작성 리뷰 없음)"

    user_msg = f"""당신은 크로노스 함대의 AI 분석 참모입니다.
아래 데이터를 종합 분석하여 **{label} 통합 회고**를 한국어 markdown 으로
생성해주세요.

[1] 시스템 자동 회고 ({period_key})
{sys_summary}

[2] 사령관 작성 리뷰 ({period_key})
{cmd_text}

[3] 함대 자가 평가
{se}

[4] 함대 상태 요약
- 평가금액 변화: {fs.get('total_value_pct')}%
- 함대 평균 MDD 최저: {fs.get('fleet_mdd_min')}%
- 비중 괴리 TOP3: {fs.get('weight_drift_max')}

---

요구사항:
1. 시스템 데이터(객관)와 사령관 의도(주관) 차이/일치 분석
2. 핵심 의사결정 평가 (잘한 점 + 개선점)
3. 다음 {label} 우선 모니터링 항목 3가지
4. 절대 헌법 위반 위험 점검
5. 한국어, markdown 헤더(### / ####), 핵심부터 명확히

불필요한 서론 없이 바로 시작하세요."""

    SYSTEM_PROMPT = (
        BASE_ADVISOR_SYSTEM_PROMPT
        + REVIEW_ONLY_ADDENDUM
        + f"\n이번 요청은 {label} 통합 회고다. 시스템 자동 데이터(객관)와 "
          "사령관 작성 리뷰(주관)를 분리해 평가한다."
    )

    try:
        import requests
        # OpenAI 분기 (v2026.07.12 — ChatGPT 5.6 Luna/Sol)
        if model in _OPENAI_MODELS:
            from database import get_openai_key
            okey = get_openai_key()
            if not okey:
                return "❌ OPENAI_API_KEY 가 secrets.json 에 없습니다."
            resp = requests.post(
                _OPENAI_URL,
                headers={"Authorization": f"Bearer {okey}",
                         "content-type": "application/json"},
                json=_openai_payload(
                    model, SYSTEM_PROMPT,
                    [{"role": "user", "content": user_msg}], 4000),
                timeout=120,
            )
            try:
                return _parse_openai(resp.json())
            except ValueError:
                resp.raise_for_status()
                return "⚠️ OpenAI 응답 파싱 실패"

        # Gemini 분기 (v2026.05.27 Phase 13 보강)
        if model in _GEMINI_MODELS:
            gkey = get_gemini_key()
            if not gkey:
                return "❌ GEMINI_API_KEY 가 secrets.json 에 없습니다."
            gmodel = _GEMINI_ID_MAP.get(model, model)
            url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{gmodel}:generateContent?key={gkey}")
            payload = {
                "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
                "generationConfig": _gemini_gen_cfg(4000),
            }
            resp = requests.post(url, json=payload, timeout=120)
            resp.raise_for_status()
            return _parse_gemini(resp.json())

        # Claude (Anthropic)
        if not api_key:
            return "❌ ANTHROPIC_API_KEY 가 secrets.json 에 없습니다."
        headers = {
            "x-api-key":         api_key,
            "anthropic-version": "2023-06-01",
            "content-type":      "application/json",
        }
        payload = {
            "model":      model,
            "max_tokens": 4000,
            "system":     SYSTEM_PROMPT,
            "messages":   [{"role": "user", "content": user_msg}],
        }
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers=headers, json=payload, timeout=120,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("content") and len(data["content"]) > 0:
            return data["content"][0].get("text", "(빈 응답)")
        return f"(빈 응답) — raw: {data}"
    except requests.exceptions.Timeout:
        return "⚠️ API 타임아웃 (120초). 잠시 후 더 빠른 모델로 다시 시도하세요."
    except requests.exceptions.HTTPError as e:
        try:
            err = e.response.json()
            return (f"❌ HTTP {e.response.status_code}: "
                    f"{err.get('error', {}).get('message', str(err))}")
        except Exception:
            return f"❌ HTTP 오류: {e}"
    except Exception as e:
        return f"❌ API 호출 실패: {e}"


# ──────────────────────────────────────────────────────────────────────
# 탭 ② 헬퍼: 결산 블록 (단위 공용)
# ──────────────────────────────────────────────────────────────────────

def _render_settle_block(period_type: str, period_key: str,
                          regen_fn, review_fn):
    """단일 결산 블록 — 시스템 + 사령관 + AI."""
    doc = load_period_document(period_type, period_key)
    if not doc:
        st.info(f"{period_key} 문서가 아직 없습니다.")
        if st.button("🔄 문서 생성", key=f"rs_init_{period_key}",
                      type="primary"):
            try:
                regen_fn()
                st.success("생성 완료. 페이지 새로고침합니다.")
                st.rerun()
            except Exception as e:
                st.error(f"생성 오류: {e}")
        return

    # ── 헤더 + 재생성 버튼 ──
    h1, h2 = st.columns([4, 1])
    with h1:
        st.markdown(
            f"### 📋 {period_key} "
            f"({doc.get('start_date')} ~ {doc.get('end_date')})"
        )
    with h2:
        if st.button("🔄 재생성", key=f"rs_regen_{period_key}",
                      type="primary", use_container_width=True):
            try:
                regen_fn()
                st.success("재생성 완료")
                st.rerun()
            except Exception as e:
                st.error(f"재생성 오류: {e}")

    # ── 시스템 자동 회고 ──
    with st.expander("📋 시스템 자동 생성 회고 (period_document)",
                       expanded=True):
        st.markdown(doc.get("summary") or "_요약 없음_")

    # ── 사령관 작성 리뷰 (G드라이브) ──
    cmd_review = review_fn() if review_fn else None
    cmd_label = "있음" if (cmd_review and cmd_review.get("content")) else "없음"
    with st.expander(f"📖 사령관 작성 리뷰 ({cmd_label})", expanded=False):
        if cmd_review and cmd_review.get("content"):
            st.caption(f"📂 {cmd_review.get('path')}")
            st.text_area(
                "본문",
                value=cmd_review.get("content") or "",
                height=400,
                disabled=True,
                label_visibility="collapsed",
                key=f"rs_cmd_{period_key}",
            )
        else:
            st.caption(
                "이 기간 사령관 직접 작성 리뷰 없음. "
                "G드라이브 `시장 상황 분석/{년월}/{년_월_월간리뷰.docx}` "
                "형태로 작성하면 자동 인식."
            )

    # ── 사령관 메모 (DB) ──
    with st.expander("✍️ 사령관 메모 (시스템 DB)", expanded=False):
        existing = doc.get("commander_note") or ""
        new_note = st.text_area(
            "내용",
            value=existing,
            key=f"rs_note_{period_key}",
            height=120,
            placeholder="시스템 회고 + 사령관 작성 리뷰 종합 메모",
        )
        if st.button(f"💾 메모 저장", key=f"rs_save_{period_key}"):
            if update_commander_note(period_type, period_key, new_note):
                st.success("저장 완료")
                st.rerun()
            else:
                st.error("저장 실패")

    # ── AI 통합 회고 분석 ──
    st.markdown("---")
    st.markdown("### 🤖 AI 통합 회고 분석")
    st.caption(
        "시스템 자동 회고 + 사령관 작성 리뷰 + 함대 상태 모두 컨텍스트로 "
        "선택한 AI API 호출 → 한국어 통합 회고 생성."
    )

    # 사용 가능한 모델 동적 필터 — ai_models 레지스트리 기반
    from database import get_openai_key as _gok
    _available = _available_labels(bool(get_anthropic_key()),
                                   bool(get_gemini_key()), bool(_gok()))
    if not _available:
        _available = {"none": "❌ API 키 없음"}

    ai_col1, ai_col2 = st.columns([2, 1])
    with ai_col1:
        sel_model = st.selectbox(
            "AI 모델",
            list(_available.keys()),
            format_func=lambda k: _available[k],
            key=f"rs_ai_model_{period_key}",
        )
    with ai_col2:
        ai_clicked = st.button(
            f"🚀 AI 회고 분석 요청",
            key=f"rs_ai_run_{period_key}",
            type="primary",
            use_container_width=True,
        )

    # 응답 캐시 (session_state)
    cache_key = f"rs_ai_result_{period_key}_{sel_model}"
    if ai_clicked:
        with st.spinner("AI 분석 중... (10~30초 소요)"):
            response = _run_ai_review(
                period_type=period_type,
                period_key=period_key,
                doc=doc,
                commander_review=cmd_review,
                model=sel_model,
            )
            st.session_state[cache_key] = response

    if cache_key in st.session_state:
        st.markdown("#### 🤖 AI 응답")
        st.markdown(st.session_state[cache_key])


# ──────────────────────────────────────────────────────────────────────
# 탭 ② 헬퍼: 단위별 결산
# ──────────────────────────────────────────────────────────────────────

def _render_settle_monthly():
    docs = list_period_documents("monthly", limit=200)
    if not docs:
        st.info(
            "월간 period_document 가 없습니다. "
            "collect_all 09/15 KST 자동 실행 후 누적됩니다."
        )
        return
    keys = [d["period_key"] for d in docs]
    sel = st.selectbox(
        f"월 선택 ({len(keys)}건)",
        keys, index=0,
        key="rs_monthly_key",
    )
    if sel:
        try:
            y, m = sel.split("-")
            _render_settle_block(
                period_type="monthly",
                period_key=sel,
                regen_fn=lambda: build_monthly_document(int(y), int(m)),
                review_fn=lambda: find_monthly_review(int(y), int(m)),
            )
        except Exception as e:
            st.error(f"월간 결산 로드 실패: {e}")


def _render_settle_quarterly():
    docs = list_period_documents("quarterly", limit=100)
    if not docs:
        st.info("분기 period_document 가 없습니다.")
        return
    keys = [d["period_key"] for d in docs]
    sel = st.selectbox(
        f"분기 선택 ({len(keys)}건)",
        keys, index=0,
        key="rs_quarterly_key",
    )
    if sel:
        try:
            y, q = sel.split("-Q")
            _render_settle_block(
                period_type="quarterly",
                period_key=sel,
                regen_fn=lambda: build_quarterly_document(int(y), int(q)),
                review_fn=lambda: find_quarterly_review(int(y), int(q)),
            )
        except Exception as e:
            st.error(f"분기 결산 로드 실패: {e}")


def _render_settle_yearly():
    docs = list_period_documents("yearly", limit=20)
    if not docs:
        st.info("연간 period_document 가 없습니다.")
        return
    keys = [d["period_key"] for d in docs]
    sel = st.selectbox(
        f"연도 선택 ({len(keys)}건)",
        keys, index=0,
        key="rs_yearly_key",
    )
    if sel:
        try:
            _render_settle_block(
                period_type="yearly",
                period_key=sel,
                regen_fn=lambda: build_yearly_document(int(sel)),
                review_fn=lambda: None,
            )
        except Exception as e:
            st.error(f"연간 결산 로드 실패: {e}")


# ══════════════════════════════════════════════════════════════════════
# 메인 — 폴더 상태 + 두 탭
# ══════════════════════════════════════════════════════════════════════

if mr_is_available():
    st.caption(f"📂 시장 분석 폴더: `{MARKET_REVIEW_ROOT}`")
else:
    st.warning(
        "⚠️ 시장 상황 분석 폴더 미연결 — Google Drive 동기화 확인. "
        "자동 탐색 경로: G/H/I/J 드라이브, macOS Cloud Storage, Linux WSL."
    )
    if st.button("🔄 폴더 재탐색"):
        refresh_root()
        st.rerun()

tab_journal, tab_review, tab_external = st.tabs([
    "📓 투자 일지 (사령관 작성)",
    "📊 리뷰 결산 (시스템 + AI)",
    "📚 외부 자료 보관",
])

with tab_external:
    from ui.external_intelligence_panel import render_external_intelligence_panel
    render_external_intelligence_panel()

# ── 탭 ① 📓 투자 일지 ─────────────────────────────────────
with tab_journal:
    if not mr_is_available():
        st.info(
            "G드라이브 미연결 상태입니다. 연결 후 ‘🔄 폴더 재탐색’ 또는 "
            "페이지 새로고침 해주세요."
        )
    else:
        period_unit = st.radio(
            "기간 단위",
            options=["일별", "주간", "월간", "분기"],
            horizontal=True,
            key="rj_unit",
        )

        years = list_available_years()
        if not years:
            st.info("작성된 리뷰 폴더가 없습니다.")
        else:
            default_year = max(years)
            sel_year = st.selectbox(
                "연도", years, index=years.index(default_year), key="rj_year"
            )

            if period_unit == "일별":
                _render_daily_view(sel_year)
            elif period_unit == "주간":
                _render_weekly_view(sel_year)
            elif period_unit == "월간":
                _render_monthly_view(sel_year)
            elif period_unit == "분기":
                _render_quarterly_view(sel_year)


# ── 탭 ② 📊 리뷰 결산 ─────────────────────────────────────
with tab_review:
    st.markdown("### 🎯 시간 단위 회고 결산")
    st.caption(
        "시스템 자동 생성 회고(period_document) + 사령관 작성 리뷰(G드라이브) "
        "+ AI 분석을 한 곳에서 통합 검토."
    )

    settle_unit = st.radio(
        "회고 단위",
        options=["월간", "분기", "연간"],
        horizontal=True,
        key="rs_unit",
    )

    if settle_unit == "월간":
        _render_settle_monthly()
    elif settle_unit == "분기":
        _render_settle_quarterly()
    elif settle_unit == "연간":
        _render_settle_yearly()
