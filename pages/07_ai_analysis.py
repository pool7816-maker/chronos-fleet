# ══════════════════════════════════════════════════════════════════════
# pages/07_ai_analysis.py
#
# 크로노스 함대 — AI 분석 + 정보 장교실
#
# Tab 1: 시스템 분석 (Claude API 연동)
#   ① 현재 전황 분석  ② 매매 타이밍 점검  ③ 월간 매매 리뷰
#   ④ 딥바이 시뮬     ⑤ 세금 최적화
#
# Tab 2: 통합 정보 장교실
#   Sub 1: 새 리포트 입력 (Bloomberg 등 외부 리포트 대조 분석)
#   Sub 2: 심층 거시 검증 (8-Phase 레짐 검증)
#   Sub 3: 외부 지성 아카이브
#
# 사용법:
#   streamlit run app.py 후 사이드바에서 접근
# ══════════════════════════════════════════════════════════════════════

import json
import requests
import pandas as pd
import streamlit as st
from datetime import date, timedelta

from database import (DB_PATH, get_connection, get_anthropic_key,
                      get_gemini_key, get_openai_key)

st.title("🤖 AI 분석 + 정보 장교실")

# ── API 키 확인 ───────────────────────────────
ANTHROPIC_API_KEY = get_anthropic_key()
GEMINI_API_KEY    = get_gemini_key()
OPENAI_API_KEY    = get_openai_key()

if not ANTHROPIC_API_KEY and not GEMINI_API_KEY and not OPENAI_API_KEY:
    st.error("⚠️ API 키가 없습니다. secrets.json에 ANTHROPIC_API_KEY / "
             "GEMINI_API_KEY / OPENAI_API_KEY 중 하나를 입력해주세요.")
    st.stop()

tab1, tab2 = st.tabs([
    "🧠 시스템 분석",
    "🏛️ 정보 장교실",
])


# ──────────────────────────────────────────────
# 공통 헬퍼
# ──────────────────────────────────────────────

# AI 모델 정의는 ai_models.py 단일 레지스트리에서 가져온다 (Phase 14-⑥)
from ai_models import (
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

def _call_ai(system_prompt: str, user_prompt: str,
             model: str = "claude-opus-4-8",
             max_tokens: int = 4000) -> str:
    """Claude / Gemini / OpenAI API 통합 호출."""
    try:
        if model in _OPENAI_MODELS:
            # ── OpenAI (v2026.07.12 — ChatGPT 5.6 Luna/Sol) ──
            if not OPENAI_API_KEY:
                return "⚠️ OPENAI_API_KEY가 없습니다. secrets.json을 확인해주세요."
            resp = requests.post(
                _OPENAI_URL,
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}",
                         "content-type": "application/json"},
                json=_openai_payload(
                    model, system_prompt,
                    [{"role": "user", "content": user_prompt}], max_tokens),
                timeout=60,
            )
            try:
                return _parse_openai(resp.json())   # 4xx 도 error.message 노출
            except ValueError:
                resp.raise_for_status()
                return "⚠️ OpenAI 응답 파싱 실패"
        elif model in _GEMINI_MODELS:
            # ── Gemini ──────────────────────────────
            if not GEMINI_API_KEY:
                return "⚠️ GEMINI_API_KEY가 없습니다. secrets.json을 확인해주세요."
            gmodel = _GEMINI_ID_MAP[model]
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{gmodel}:generateContent?key={GEMINI_API_KEY}"
            )
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": _gemini_gen_cfg(max_tokens),
            }
            resp = requests.post(url, json=payload, timeout=60)
            resp.raise_for_status()
            return _parse_gemini(resp.json())
        else:
            # ── Claude ──────────────────────────────
            if not ANTHROPIC_API_KEY:
                return "⚠️ ANTHROPIC_API_KEY가 없습니다. secrets.json을 확인해주세요."
            headers = {
                "x-api-key":         ANTHROPIC_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type":      "application/json",
            }
            payload = {
                "model":      model,
                "max_tokens": max_tokens,
                "system":     system_prompt,
                "messages":   [{"role": "user", "content": user_prompt}],
            }
            resp = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers=headers,
                json=payload,
                timeout=60,
            )
            resp.raise_for_status()
            return resp.json()["content"][0]["text"]
    except requests.exceptions.Timeout:
        return "⚠️ API 타임아웃. 잠시 후 다시 시도해주세요."
    except Exception as e:
        return f"⚠️ API 오류: {e}"


# 하위 호환
def _call_claude(system_prompt: str, user_prompt: str,
                 model: str = "claude-opus-4-8",
                 max_tokens: int = 4000) -> str:
    return _call_ai(system_prompt, user_prompt, model, max_tokens)


def _get_latest_regime() -> dict:
    """
    최신 레짐 판정 결과 반환.
    v4.7 Phase6-①: run_regime() 라이브 호출로 v4.7 신규 판정 전부 포함
    (TLH, 연말 세금 추수, 위기 알파, 모래시계, 휩소, SKEW 감속, MOVE 밴드,
     팩터 순환, 스냅샷 등 완전한 dict). DB-first 캐시(Phase3①)로 빠름.
    호출 실패 시 regime_log 폴백.
    """
    # ── 1차: evaluate_regime() 라이브 호출 (판정만, DB 쓰기 없음 — AI 컨텍스트) ───
    try:
        from analyzers.regime import run_regime
        return run_regime(save=False)   # 조회성: regime_log 등 미저장
    except Exception as e:
        print(f"[Warning] run_regime() 실패, regime_log 폴백: {e}")

    # ── 2차: regime_log 폴백 (레거시) ──────────────────────────────
    try:
        con = get_connection()
        row = con.execute("""
            SELECT date, priority, label, active_rule,
                   qqq_mdd, vix, macro_light, vix_weather,
                   gear_state, action_items
            FROM regime_log ORDER BY date DESC LIMIT 1
        """).fetchone()
        con.close()
        if not row:
            return {}
        return {
            "date":         row[0],
            "priority":     row[1],
            "label":        row[2],
            "active_rule":  row[3],
            "qqq_mdd":      row[4],
            "vix":          row[5],
            "macro_light":  row[6],
            "vix_weather":  row[7],
            "gear_state":   row[8],
            "action_items": json.loads(row[9]) if row[9] else [],
        }
    except Exception:
        return {}


def _get_latest_indicators() -> dict:
    """market_indicators + manual_indicators에서 최신 지표 반환."""
    keywords = [
        "VIX", "MOVE", "SKEW", "HY_SPREAD", "SAHM_RULE",
        "T10YIE", "T5YIE", "DFII10", "ICSA", "PPIACO",
        "UMCSENT", "TNX", "T10Y2Y", "USDKRW_ZSCORE",
        "PC_EQUITY", "GRID", "REAL_RATE", "DXY", "WTI", "GLD",
        # v2026.06.06 고용/실업 5종 (NFP 쇼크 등 노동시장 분석용)
        "NONFARM_PAYROLL", "UNRATE", "AVG_HOURLY_EARN",
        "JOLTS_OPENINGS", "CONT_CLAIMS",
        # v2026.06.16: 전황 문구에서 쓰는 derived 누락 보정 (노동/동행축 → N/A 방지)
        "NFP_3M_CHG", "WAGE_YOY", "INDPRO_YOY", "RSAFS_YOY", "TCU",
        # Phase 21 실현 인플레 + 성장 실시간
        "PPIACO_YOY", "CPI_YOY", "CORE_CPI_YOY", "TRIM_CPI_YOY", "PCE_YOY",
        "WEI", "GDP_NOWCAST",
    ]
    result = {}
    try:
        con = get_connection()
        for kw in keywords:
            row = con.execute("""
                SELECT value FROM market_indicators
                WHERE keyword=? ORDER BY date DESC LIMIT 1
            """, (kw,)).fetchone()
            result[kw] = round(float(row[0]), 4) if row else None

        # 수동 입력 지표
        for kw in ["Bull-Bear Spread", "ISM_MANUFACTURING", "ISM_SERVICES", "BofA_FMS_CASH"]:
            row = con.execute("""
                SELECT value FROM manual_indicators
                WHERE keyword=? ORDER BY date DESC LIMIT 1
            """, (kw,)).fetchone()
            result[kw] = round(float(row[0]), 2) if row else None
        con.close()
    except Exception:
        pass
    return result


def _get_portfolio_status() -> dict:
    """권위 스냅샷 holdings + portfolio_etf 수익률 반환.

    Phase E 불변식2: portfolio_holdings MAX(date) 직접 조회 폐기 →
    load_authoritative_portfolio_snapshot (전량 매도 시 빈 holdings).
    """
    try:
        from database import load_authoritative_portfolio_snapshot
        holdings = dict(load_authoritative_portfolio_snapshot().get("holdings") or {})

        con = get_connection()
        etf_rets = {}
        rows2 = con.execute("""
            SELECT ticker, ret_1m, ret_3m, mdd_52w
            FROM portfolio_etf
            WHERE date = (SELECT MAX(date) FROM portfolio_etf)
        """).fetchall()
        for r in rows2:
            etf_rets[r[0]] = {"ret_1m": r[1], "ret_3m": r[2], "mdd_52w": r[3]}
        con.close()
        return {"holdings": holdings, "etf_rets": etf_rets}
    except Exception:
        return {}


def _build_situation_context() -> str:
    """현재 전황 컨텍스트 문자열 생성 (API 프롬프트용)."""
    regime    = _get_latest_regime()
    indic     = _get_latest_indicators()
    portfolio = _get_portfolio_status()

    # Phase 18-③ — 경기 사이클 국면 (정보성)
    try:
        from analyzers.cycle_phase import classify_cycle_phase, check_quadrant_mismatch
        _cyc = classify_cycle_phase()
        _cycle_ctx = f"{_cyc['label']} ({_cyc['note']})"
        _mm = check_quadrant_mismatch(_cyc["phase_en"])
        if _mm:
            _cycle_ctx += f" / {_mm}"
    except Exception:
        _cycle_ctx = "판정 불가"

    ctx = f"""=== 크로노스 함대 현재 전황 ({regime.get('date', 'N/A')}) ===

[레짐 판정]
- 상태: {regime.get('label', 'N/A')}
- 발동 룰: {regime.get('active_rule', 'N/A')}
- QQQ MDD: {f"{regime.get('qqq_mdd', 0)*100:.1f}%" if regime.get('qqq_mdd') else 'N/A'}
- VIX: {regime.get('vix', 'N/A')} / 기상도: {regime.get('vix_weather', 'N/A')}
- 거시 신호등: {regime.get('macro_light', 'N/A')} / 기어: {regime.get('gear_state', 'N/A')}

[핵심 지표]
- HY 스프레드: {indic.get('HY_SPREAD', 'N/A')}% / 샴룰: {indic.get('SAHM_RULE', 'N/A')}
- MOVE: {indic.get('MOVE', 'N/A')} / SKEW: {indic.get('SKEW', 'N/A')}
- Fear & Greed: {indic.get('GRID', 'N/A')} / PC_EQUITY: {indic.get('PC_EQUITY', 'N/A')}
- ICSA: {indic.get('ICSA', 'N/A')} / T5YIE: {indic.get('T5YIE', 'N/A')}%
- DFII10: {indic.get('DFII10', 'N/A')}% / PPI YoY: {indic.get('PPIACO_YOY', 'N/A')}%
- 실현 인플레(Phase21): CPI YoY {indic.get('CPI_YOY', 'N/A')}% / 근원CPI {indic.get('CORE_CPI_YOY', 'N/A')}% / 절사평균 {indic.get('TRIM_CPI_YOY', 'N/A')}% / PCE YoY {indic.get('PCE_YOY', 'N/A')}%
- 성장 실시간: WEI {indic.get('WEI', 'N/A')}% / GDP 나우캐스트 {indic.get('GDP_NOWCAST', 'N/A')}%
- Bull-Bear: {indic.get('Bull-Bear Spread', 'N/A')}% / BofA FMS: {indic.get('BofA_FMS_CASH', 'N/A')}%
- ISM 제조업: {indic.get('ISM_MANUFACTURING', 'N/A')} / ISM 서비스: {indic.get('ISM_SERVICES', 'N/A')}

[노동시장 (v2026.06.06)]
- 비농업고용(NFP): {indic.get('NONFARM_PAYROLL', 'N/A')}천명 (3M평균증분 {indic.get('NFP_3M_CHG', 'N/A')}천명) / 실업률: {indic.get('UNRATE', 'N/A')}%
- 시간당임금: ${indic.get('AVG_HOURLY_EARN', 'N/A')} (YoY {indic.get('WAGE_YOY', 'N/A')}%) / JOLTS 구인: {indic.get('JOLTS_OPENINGS', 'N/A')}천건
- 연속실업청구: {indic.get('CONT_CLAIMS', 'N/A')} / 주간청구(ICSA): {indic.get('ICSA', 'N/A')}

[동행지표 + 경기 사이클 (Phase 18)]
- 산업생산 YoY: {indic.get('INDPRO_YOY', 'N/A')}% / 소매판매 YoY: {indic.get('RSAFS_YOY', 'N/A')}% / 설비가동률: {indic.get('TCU', 'N/A')}%
- 사이클 국면: {_cycle_ctx}

[ETF 수익률 (1M/MDD)]"""

    from analyzers.ai_context import format_etf_perf
    for ticker in ["QLD", "RSSB", "EDV", "KMLM", "CTA", "GDE", "RSSY", "AVUV"]:
        r = portfolio.get("etf_rets", {}).get(ticker)
        if r:
            # H: None/NaN 안전 포맷(ret_1m/mdd_52w None 이어도 N/A — 크래시 차단)
            ctx += "\n" + format_etf_perf(ticker, r)

    # ── v4.7 신규 판정 섹션 (Phase 6-①) ──────────────────────────
    ctx += "\n\n[v4.7 보조 판정]"

    # SKEW 감속 장치 (§2-B)
    sb = regime.get("skew_brake") or {}
    if sb:
        ctx += (f"\n- SKEW 감속: {sb.get('label', 'N/A')}"
                + (f" (override: 극단공포 {sb.get('override')})" if sb.get('override') else ""))

    # 모래시계 규칙 (§4-A)
    hg = regime.get("hourglass") or {}
    if hg:
        consec = hg.get("consec_below_days", 0)
        req    = hg.get("required_days", 126)
        ctx += f"\n- 모래시계(§4-A): {hg.get('label', 'N/A')} (SMA200↓ 연속 {consec}/{req}일)"

    # 휩소 방지 필터 (§3-B)
    ws = regime.get("whipsaw") or {}
    if ws:
        ctx += f"\n- 휩소 필터(§3-B): {ws.get('label', 'N/A')}"

    # MOVE 밴드 (§4-1)
    mb = regime.get("move_band") or {}
    if mb:
        ctx += f"\n- MOVE 밴드(§4-1): {mb.get('label', 'N/A')} (밴드: {mb.get('band')})"

    # 팩터 순환 (§2-H)
    fr = regime.get("factor_rotation") or {}
    if fr:
        ctx += (f"\n- 팩터 순환(§2-H): {fr.get('label', 'N/A')} "
                f"(현재: {fr.get('current_position')}"
                + (f" → 목표: {fr.get('target_position')}" if fr.get('switch_needed') else "")
                + ")")

    # 상시 TLH (§2-F) — Phase4①
    tlh = regime.get("tlh") or {}
    if tlh:
        cand = tlh.get("candidates") or []
        if cand:
            ctx += f"\n- 상시 TLH(§2-F): {tlh.get('label', 'N/A')}"
            for c in cand[:3]:
                ctx += (f"\n    · {c.get('ticker')} 손실 {c.get('loss_pct', 0):+.2f}% "
                        f"({(c.get('loss_krw', 0) or 0)/10000:+,.0f}만원)")
        elif tlh.get("suppressed_by_war"):
            ctx += f"\n- 상시 TLH(§2-F): {tlh.get('label', 'N/A')}"
        else:
            ctx += f"\n- 상시 TLH(§2-F): {tlh.get('label', 'N/A')}"

    # 연말 세금 추수 (§2-C #5) — Phase4⑤
    ye = regime.get("year_end_tlh") or {}
    if ye and ye.get("active"):
        realized = ye.get("realized") or {}
        ctx += (f"\n- 연말 세금 추수(§2-C #5): {ye.get('label', 'N/A')}"
                f" | 실현손익 {(realized.get('realized_krw', 0) or 0)/10000:+,.0f}만원 / "
                f"공제 잔여 {(realized.get('remaining_deduction', 0) or 0)/10000:,.0f}만원"
                + (f" / 예상 절감세 {(ye.get('estimated_tax_saving', 0) or 0)/10000:,.0f}만원"
                   if ye.get('estimated_tax_saving') else ""))

    # 위기 알파 (§2-D -15% 경보) — Phase5①
    ca = regime.get("crisis_alpha") or {}
    if ca:
        ctx += f"\n- 위기 알파(§2-D): {ca.get('stage_label', 'N/A')}"
        for a in ca.get("assets", []):
            r1m = a.get("ret_1m")
            r3m = a.get("ret_3m")
            r1m_s = f"{r1m:+.2f}%" if r1m is not None else "N/A"
            r3m_s = f"{r3m:+.2f}%" if r3m is not None else "N/A"
            ctx += f"\n    · {a.get('ticker')}: 1M {r1m_s} / 3M {r3m_s} → {a.get('readiness_icon')} {a.get('readiness')}"

    # 스냅샷 (§2-B Yellow 진입)
    snap = regime.get("ammo_snapshot") or {}
    if snap and snap.get("active"):
        ctx += f"\n- Yellow 스냅샷(§2-B): {snap.get('label', 'N/A')}"

    # ── (v4.8 옵션 B-④) 인플레 특수 기동 (§INFLATION_SPECIAL) ──
    isp = regime.get("inflation_special") or {}
    if isp:
        ctx += (f"\n- 인플레 특수(§INFLATION): {isp.get('label', 'N/A')} "
                f"| KMLM/GDE Max {(isp.get('kmlm_max') or 0)*100:.0f}%/"
                f"{(isp.get('gde_max') or 0)*100:.0f}%")
        if isp.get("stage") != "off":
            ctx += f"\n    · {isp.get('reason', '')}"

    # ── (v4.8 Phase 8-⑤⑧) 4분면 매크로 좌표 + 12주 궤적 + Velocity ──
    try:
        from analyzers.period_analytics import (
            get_quadrant_snapshot, get_trajectory,
            compute_velocity, detect_boundary_proximity,
        )
        q_snap = get_quadrant_snapshot(period_label="현재")
        if q_snap.get("growth") is not None and q_snap.get("inflation") is not None:
            ctx += (
                f"\n\n[4분면 매크로 좌표 — Phase 8]"
                f"\n- 현재 좌표: ({q_snap['growth']:+.2f}, {q_snap['inflation']:+.2f}) "
                f"→ {q_snap.get('quadrant_label', 'N/A')}"
                f"\n- 8-Phase 추정: {q_snap.get('phase_primary', 'N/A')}"
            )
            if q_snap.get("phase_candidates"):
                ctx += f" (후보: {', '.join(q_snap['phase_candidates'])})"
            ctx += (
                f"\n- 5차원 시각: VIX 기상도 {q_snap.get('vix_weather', 'N/A')} "
                f"/ 변동성 강도 {q_snap.get('vol_strength', 0):.2f} "
                f"/ 신용 환경 {q_snap.get('credit_state', 'N/A')}"
            )

            # 12주 궤적 + Velocity
            traj = get_trajectory(weeks=12)
            if traj and len(traj) >= 2:
                vel = compute_velocity(traj)
                start = traj[0]
                end = traj[-1]
                ctx += (
                    f"\n- {len(traj)}일 궤적: {start['date']} "
                    f"({start['growth_score']:+.2f}, {start['inflation_score']:+.2f}) "
                    f"{start['quadrant']} → {end['date']} "
                    f"({end['growth_score']:+.2f}, {end['inflation_score']:+.2f}) "
                    f"{end['quadrant']}"
                )
                if vel.get("avg_distance") is not None:
                    state_kr = {
                        "consolidation": "🟢 정체",
                        "normal":        "🟡 정상 이동",
                        "rapid":         "🔴 급변",
                    }.get(vel["state"], vel["state"])
                    ctx += (
                        f"\n- 추세 속도: {state_kr} "
                        f"(avg {vel['avg_distance']:.2f} / 직전 {vel['last_distance']:.2f}) "
                        f"| 최근 방향: {vel['direction']}"
                    )

            # 분면 경계 임박
            bp = detect_boundary_proximity(q_snap["growth"], q_snap["inflation"])
            if bp.get("near"):
                ctx += f"\n- ⚠️ {bp['message']}"
    except Exception:
        # 4분면 모듈 미가동 시 무시 (기존 컨텍스트는 그대로)
        pass

    # ── (v2026.05.22 Phase 12-⑦) Annex D Layer 0/1 + 4단계 신호등 ──
    try:
        l0  = regime.get("layer0") or {}
        l1  = regime.get("layer1") or {}
        a4t = regime.get("annex_d_4tier") or {}
        cm  = regime.get("cutloss_mode", "peacetime")
        ctx += (
            f"\n\n[Annex D 4단계 신호등 — v2026.05.22]"
            f"\n- 신호등: {a4t.get('label', a4t.get('tier', 'Green'))}"
            f"\n- §2-E 컷로스 모드: {cm}"
            f" ({'평시 30/20' if cm == 'peacetime' else '🛡️ 경계 25/15'})"
            f"\n- Layer 0 (조기경보): {l0.get('label', '비활성')}"
            f"  · ICSA  : {l0.get('icsa', {}).get('reason', '—')}"
            f"  · NFCI  : {l0.get('nfci', {}).get('reason', '—')}"
            f"  · VIX텀 : {l0.get('vix_term', {}).get('reason', '—')}"
            f"  · Indeed: {l0.get('indeed', {}).get('reason', '—')}"
            f"\n- Layer 1 (확정판정): {l1.get('label', '비활성')}"
            f"  · Sahm: {l1.get('sahm', {}).get('value')} (격발 {l1.get('sahm', {}).get('triggered')})"
            f"  · HY  : {l1.get('hy', {}).get('value')} (격발 {l1.get('hy', {}).get('triggered')})"
            f"  · MOVE: {l1.get('move', {}).get('value')} (격발 {l1.get('move', {}).get('triggered')})"
            f"  · QQQ_SMA120: {l1.get('qqq_sma120', {}).get('value')} (격발 {l1.get('qqq_sma120', {}).get('triggered')})"
        )
        # ── (v2026.05.27 Phase 13-⑧) Crisis Type + §4-2/§4-3 + 골든 + 70/30 ──
        cs = regime.get("crisis_scenario") or {}
        sd = regime.get("skew_divergence") or {}
        vm = regime.get("vix_move_joint") or {}
        gs = regime.get("golden_signal") or {}
        pr = regime.get("panic_release") or {}
        accu = regime.get("accumulation_split") or {}
        ctx += (
            f"\n\n[v2026.05.27 Phase 13 신규 룰]"
            f"\n- 🎯 Crisis Type: {cs.get('label', '—')}"
            + (f"  (QQQ {(cs.get('qqq_mdd') or 0)*100:+.1f}% / "
               f"SPY {(cs.get('spy_mdd') or 0)*100:+.1f}% / "
               f"IWM {(cs.get('iwm_mdd') or 0)*100:+.1f}%)" if cs.get("type") else "")
            + f"\n- §4-2 SKEW Divergence: {sd.get('label', '—')}"
            + f"\n- §4-3 VIX+MOVE Joint: {vm.get('label', '—')}"
            + f"\n- 위기 알파 골든 시그널: {gs.get('label', '—')}"
            + f"\n- 패닉 해소 격발: {pr.get('label', '—')}"
        )
        if accu.get("available"):
            r1 = accu.get("rank1") or {}
            r2 = accu.get("rank2") or {}
            ctx += (
                f"\n- §2-A 적립 (70/30): 1위 {r1.get('ticker')} "
                f"({r1.get('ret_1m', 0):+.2f}%) 70% / "
                f"2위 {r2.get('ticker', '—')} ({(r2.get('ret_1m') or 0):+.2f}%) 30%"
            )
        elif accu.get("gated"):
            # Phase A 게이트: 권위 스냅샷 dirty/stale → 실행 지시만 보류(신호는 유효)
            ctx += (f"\n- ⚠️ 비중·적립 지시 보류 — {accu.get('reason', '권위 스냅샷 미갱신')}"
                    f" (레짐·경보·신호는 유효, 보유 의존 실행 지시만 보류)")
        # 선행 좌표 — get_quadrant_snapshot 재호출 (가볍기 때문에 안전)
        try:
            from analyzers.period_analytics import get_quadrant_snapshot as _gqs
            _qs = _gqs(period_label="현재")
            proj = _qs.get("projected") or {}
            if proj.get("applied"):
                ctx += (
                    f"\n\n[4분면 선행 좌표 (6~10주 후 예상) — Phase 12-⑤]"
                    f"\n- 현재: ({_qs['growth']:+.2f}, {_qs['inflation']:+.2f})"
                    f"  → 예상: ({proj['growth_proj']:+.2f}, {proj['inflation_proj']:+.2f})"
                    f"  {proj.get('quadrant_proj', '')}"
                    f"\n- 사유: {proj.get('reason', '')}"
                )
            if _qs.get("vix_term_inverted"):
                v3m = _qs.get("vix3m")
                ctx += f"\n- ⚠️ VIX 텀 역전 (VIX3M/VIX = {v3m}) — 위험회피 신호"
        except Exception:
            pass
    except Exception:
        pass

    # ── (v2026.05.01 Phase 10-B/C) 함대 현재 상태 자동 주입 ──
    # portfolio_daily_state 최신 시점 기반 — AI가 매매 조언 시 비중·MDD·괴리·손익 모두 파악
    try:
        from database import get_latest_portfolio_state
        fleet = get_latest_portfolio_state()
        if fleet:
            tot_mv = sum((r.get("market_value_usd") or 0) for r in fleet)
            tot_pnl = sum((r.get("pnl_usd") or 0) for r in fleet)
            tot_pnl_pct = (tot_pnl / tot_mv * 100) if tot_mv > 0 else 0
            n_held = len(fleet)
            n_sat = sum(1 for r in fleet if r.get("is_satellite"))
            fleet_mdds = [r.get("mdd_from_peak") for r in fleet
                          if r.get("mdd_from_peak") is not None
                          and not r.get("is_satellite")]
            avg_mdd = (sum(fleet_mdds) / len(fleet_mdds)) if fleet_mdds else None
            fleet_date = fleet[0].get("date", "?")

            ctx += (
                f"\n\n[함대 현재 상태 — Phase 10 ({fleet_date})]"
                f"\n- 총 평가금액 ${tot_mv:,.0f} / 미실현 손익 ${tot_pnl:+,.0f} "
                f"({tot_pnl_pct:+.2f}%)"
                f"\n- 보유 자산 {n_held}종 (위성 {n_sat}건)"
            )
            if avg_mdd is not None:
                ctx += f" / 함대 평균 MDD {avg_mdd:+.2f}%"

            # 비중 괴리 TOP 3 (절댓값)
            drift_sorted = sorted(
                [r for r in fleet if r.get("drift_pct") is not None],
                key=lambda r: -abs(r["drift_pct"]),
            )[:3]
            if drift_sorted:
                drift_str = " / ".join(
                    f"{r['ticker']}={r['drift_pct']:+.2f}%" for r in drift_sorted
                )
                ctx += f"\n- 비중 괴리 TOP3: {drift_str}"

            # 보유 비중 TOP 5 (자세히)
            top5 = sorted(fleet, key=lambda r: -(r.get("weight_pct") or 0))[:5]
            if top5:
                ctx += "\n- 보유 비중 TOP5:"
                for r in top5:
                    sat = " (위성)" if r.get("is_satellite") else ""
                    ctx += (
                        f"\n    · {r['ticker']:5s}{sat} "
                        f"비중 {r.get('weight_pct', 0):.2f}%"
                        f"/{r.get('target_weight_pct', 0):.1f}% "
                        f"(괴리 {r.get('drift_pct', 0):+.2f}%) "
                        f"손익 {r.get('pnl_pct', 0):+.2f}% "
                        f"MDD {(r.get('mdd_from_peak') or 0):+.2f}%"
                    )
    except Exception:
        pass

    action_items = regime.get("action_items", [])
    if action_items:
        ctx += "\n\n[시스템 매매 지시서]"
        for item in action_items[:3]:
            ctx += f"\n- [{item.get('action')}] {item.get('ticker')}: {item.get('reason', '')}"

    return ctx


# ── 공통 시스템 프롬프트 (v2026.05.27 — Phase 13 Crisis Type + §4-2/§4-3) ──
SYSTEM_PROMPT = """당신은 크로노스 함대 투자 시스템의 AI 분석 참모입니다.
방법론 기준: v2026.05.27 (Phase 8 4분면 + Phase 10 함대 + Phase 12 Annex D
Layer 0/1 + Phase 13 Crisis Type Classifier + §4-2 SKEW + §4-3 VIX+MOVE).

핵심 원칙:
1. Fact(시스템 지표)와 Narrative(외부 인사이트)를 철저히 분리하라
2. 절대 헌법(0~4순위 룰)은 어떤 분석으로도 훼손할 수 없다
3. 시스템이 판정한 룰은 재검토 대상이 아니며, 분석은 사령관 판단을 보조할 뿐이다
4. 한국어로 명확하고 간결하게 답변하라
5. 불필요한 서론 없이 바로 핵심부터 말하라
6. [함대 현재 상태] 섹션이 있으면 비중 괴리·MDD·미실현 손익을 매매 조언 시 반드시 활용
7. [Annex D 4단계 신호등] 우선 확인 — Layer 0 활성 시 매수 감속 + §2-E 컷로스 25/15
   강화. [4분면 선행 좌표] 예상 이동 방향을 의사결정에 반영하라.
8. [v2026.05.27 신규] Crisis Type 분기 의무:
   · Type 1 (Systemic): 광범위 위기 → 정상 격발
   · Type 2 (TechSolo): 빅테크 단독 → GLD/TLT/EDV 우선 매도 + QQQ 가속 진입
   · Type 3 (Mixed): 모호 → 매수 보류 + SGOV 100% (백테 6회 100% 손실 회피)
   골든 시그널 격발 시 SGOV 50% → QLD 즉시 투하 권고.
   §4-2/§4-3 발동 시 즉시 안내. 단독 VIX 매도 트리거 절대 금지 (AND 조건 필수).
   §2-A 적립 권고는 항상 70/30 분산 (1위 70% + 2위 30%)으로 제시.

[포트폴리오 v5.0 목표 비중]
QLD 20% / RSSB 20% / EDV 10% / CTA 10% / KMLM 10% / RSSY 10% / GDE 10% / AVUV 10%

[딥바이 단계 — 방법론 §2-D]
1단계(-10%) → 경보(-15%, v4.0 신설 모니터링) → 2단계(-20%) → 3단계(-30%)
 · 매도 원칙: "매도는 즉시, 매수는 확인 후 (Sell Immediately, Buy on Confirmation)"
 · 위기 알파 보존(§2-D): -10% 시점엔 방어 자산(KMLM/CTA/EDV) 매도 자제
 · 위기 알파 수확(§2-D): -20% 시점이 방어 자산 최고가 매도 적기 (백테스트 결론)

[Annex D 거시 신호등]
Green(샴<0.25 AND HY<3.5%) / Yellow(샴0.25~0.5 OR HY3.5~5%)
Yellow 심화(샴≥0.35 OR HY≥5%) / Red(샴≥0.5 OR HY≥6%)

[v4.7 보조 판정 — 입력 컨텍스트에서 받으면 반드시 고려]
 · §2-B SKEW 감속: SKEW≥155 (Medium/Heavy 적립) → 투입분 50% 축소 / 해제 SKEW<144
 · §2-C #5 연말 세금 추수: 매년 12/20경 평가손실 매도→재매수 (공제 250만원 기준)
 · §2-F 상시 TLH: 평가 손실 > max(포트×0.5%, 250만원) 시 매도-재매수 (전시 중단)
 · §2-H 팩터 순환: AVUV↔RSP 자동 스위칭 (HY/모멘텀 기반)
 · §3-B 휩소 필터: VIX≥35 & SMA20 <3일 → 매수 보류
 · §4-A 모래시계: SMA200 연속 126일↓ → QLD/RSSY 축소
 · §4-1 MOVE 밴드: MOVE≥115 & TLT 1M↓ → RSSB 축소 격발

[v4.8 추가 보조 판정 — 입력 컨텍스트에서 받으면 반드시 고려]
 · §INFLATION_SPECIAL: 6-a (T10YIE>2.5% & WTI 1M>+15%) / 6-b (SPY+TLT 1M↓ & GLD/KMLM 1M+)
   → KMLM/GDE Max 14% → 17%/20% 동적 확장
 · 옵션 B 자산별 정적 Max: QLD 40% (Let Run 평시 매도 X) / RSSB 25% / EDV·CTA·KMLM·RSSY·GDE·AVUV 14%
 · QLD 컷로스(§2-E): QQQ 60일선↓ → 30% / 120일선↓ → 20% (Let Run 외 평시 유일한 QLD 매도)

[Phase 8 매크로 좌표 시스템 — 입력 컨텍스트에서 받으면 분석에 활용]
 · All Weather 2축 모델: X=성장 점수 / Y=인플레 점수 (둘 다 -3~+3)
 · 4분면 매핑:
   Q1 (성장+ 인플레+) → 8-Phase ③④⑥ (인플레 호황 / 인플레 초입 / 스태그 초입)
   Q2 (성장+ 인플레-) → ①② (Goldilocks)
   Q3 (성장- 인플레-) → ⑧ (디플레/침체)
   Q4 (성장- 인플레+) → ⑤⑦ (인플레 심화 / 스태그 심화)
 · 5차원 시각: 좌표 + VIX 기상도 + 변동성 + 신용 환경 + 12주 궤적
 · 추세 속도(Velocity): consolidation/normal/rapid + 8방위 방향
 · 분면 경계 임박 시 ⚠️ 신호 (좌표 절대값 < 0.3) — 분면 전환 가능성 코멘트 포함
 · ⚠️ VIX 기상도 "태풍/반격" 시 4분면 좌표 무관하게 딥바이 프로토콜 최우선 (MDD 룰 §1순위)

[응답 톤]
- 결론 먼저 → 근거 → 행동 권고 순서
- 불확실성은 솔직하게 표시 (예: "지표 충돌 중 — 관망 권고")
- 시스템 판정과 상충 시 반드시 시스템 판정 우선 (AI는 보조일 뿐)"""


# ══════════════════════════════════════════════
# Tab 1: 시스템 분석
# ══════════════════════════════════════════════

with tab1:
    st.subheader("🧠 시스템 분석")
    st.caption("현재 DB 데이터를 기반으로 Claude가 실시간 분석을 제공합니다.")

    # 모델 목록은 ai_models 레지스트리에서 (API 키 보유분만)
    _MODEL_LABELS  = _available_labels(bool(ANTHROPIC_API_KEY),
                                       bool(GEMINI_API_KEY),
                                       bool(OPENAI_API_KEY))
    _MODEL_OPTIONS = list(_MODEL_LABELS.keys())

    model_choice = st.selectbox(
        "분석 모델",
        _MODEL_OPTIONS,
        format_func=lambda x: _MODEL_LABELS.get(x, x),
        key="ai_model"
    )

    st.markdown("---")

    # ── ① 현재 전황 분석 ──────────────────────
    with st.expander("① 현재 전황 분석", expanded=True):
        st.caption("현재 레짐·지표·포트폴리오 상태를 종합 분석합니다.")
        if st.button("🔍 전황 분석 실행", key="btn_situation"):
            with st.spinner("Claude 분석 중..."):
                ctx = _build_situation_context()
                user_msg = f"""{ctx}

위 데이터를 바탕으로 다음을 분석해주세요:
1. 현재 레짐 종합 평가 (2~3문장)
2. 주목해야 할 지표 TOP 3 (이유 포함)
3. 포트폴리오 강점과 취약점
4. 지금 당장 확인해야 할 행동 사항
5. 향후 1~2주 모니터링 포인트"""
                response = _call_claude(SYSTEM_PROMPT, user_msg, model_choice)
            st.markdown(response)

            # action_log 저장
            try:
                con = get_connection()
                con.execute("""
                    INSERT OR IGNORE INTO action_log (date, suggested_action, executed, memo)
                    VALUES (?, '전황 분석', 0, ?)
                """, (date.today().isoformat(), response[:300]))
                con.commit()
                con.close()
            except Exception:
                pass

    # ── ② 매매 타이밍 점검 ────────────────────
    with st.expander("② 매매 타이밍 점검"):
        st.caption("시스템 매매 지시서를 기반으로 집행 타이밍을 점검합니다.")
        if st.button("⏱️ 타이밍 점검 실행", key="btn_timing"):
            with st.spinner("Claude 분석 중..."):
                regime = _get_latest_regime()
                ctx    = _build_situation_context()
                user_msg = f"""{ctx}

매매 타이밍을 점검해주세요:
1. 시스템 매매 지시서 각 항목의 집행 적절성
2. VIX 기상도({regime.get('vix_weather', 'N/A')})에서 자본 통제 상태
3. QQQ SMA 안착 상황과 격발 조건 충족 여부
4. SKEW/PC_EQUITY 옵션 시장 신호 해석
5. 집행 시 주의사항

⚠️ 절대 헌법(0~4순위 룰) 위반 행동은 제안 금지"""
                response = _call_claude(SYSTEM_PROMPT, user_msg, model_choice)
            st.markdown(response)

    # ── ③ 월간 매매 리뷰 ──────────────────────
    with st.expander("③ 월간 매매 리뷰"):
        st.caption("지난 한 달간 매매 기록을 검토하고 개선점을 분석합니다.")
        review_month = st.selectbox(
            "리뷰 월",
            [f"{date.today().year}-{m:02d}"
             for m in range(date.today().month, 0, -1)][:6],
            key="review_month"
        )
        if st.button("📋 월간 리뷰 실행", key="btn_monthly"):
            with st.spinner("분석 중..."):
                year, month = review_month.split("-")
                try:
                    con = get_connection()
                    trades = con.execute("""
                        SELECT date, ticker, action, quantity, price, amount_krw
                        FROM trades WHERE date LIKE ?
                        ORDER BY date
                    """, (f"{year}-{month}%",)).fetchall()
                    con.close()
                except Exception:
                    trades = []

                trades_text = "\n".join([
                    f"- {t[0]} {t[2]} {t[1]} {t[3]:.1f}주 @${t[4]:.2f}"
                    for t in trades
                ]) if trades else "해당 월 매매 기록 없음"

                ctx = _build_situation_context()
                user_msg = f"""[{review_month} 매매 기록]
{trades_text}

[현재 전황 참고]
{ctx}

월간 리뷰:
1. 이번 달 매매 활동 요약
2. 시스템 룰 준수 여부 (0~4순위 위반 여부)
3. 잘된 점
4. 개선 필요한 점
5. 다음 달 주요 모니터링"""
                response = _call_claude(SYSTEM_PROMPT, user_msg, model_choice, max_tokens=4000)
            st.markdown(response)
            # Phase 11: trade_journal 테이블 제거 — 투자 일지 저장은
            # pages/08_review_journal.py 의 commander_note (period_document)
            # 또는 G드라이브 시장 분석 폴더로 통합됨.
            st.caption(
                "💡 회고 결산은 **📓 투자일지 & 리뷰결산** 페이지의 "
                "월간 결산 사령관 메모에 저장하세요."
            )

    # ── ④ 딥바이 시뮬 ─────────────────────────
    with st.expander("④ 딥바이 시뮬 분석"):
        st.caption("가정 MDD에서 딥바이 프로토콜 집행 시뮬레이션을 분석합니다.")
        col_d1, col_d2 = st.columns(2)
        with col_d1:
            sim_mdd  = st.slider("가정 QQQ MDD (%)", -50, -5, -20, step=5, key="sim_mdd")
        with col_d2:
            sim_sgov = st.number_input("SGOV 실탄 (만원)", min_value=0,
                                       value=1000, step=100, key="sim_sgov")

        if st.button("🎯 딥바이 시뮬 실행", key="btn_deepsim"):
            with st.spinner("시뮬레이션 분석 중..."):
                regime = _get_latest_regime()
                indic  = _get_latest_indicators()
                user_msg = f"""딥바이 프로토콜 시뮬레이션:
- 가정 QQQ MDD: {sim_mdd}%
- SGOV 실탄: {sim_sgov}만원
- 거시 신호등: {regime.get('macro_light', 'N/A')}
- HY 스프레드: {indic.get('HY_SPREAD', 'N/A')}% / 샴룰: {indic.get('SAHM_RULE', 'N/A')}
- VIX: {regime.get('vix', 'N/A')}

분석:
1. {sim_mdd}% MDD 발동 시 해당 단계 및 행동 지침
2. Annex D 신호등 판정 (Green/Yellow/Red) + 선발대 무기
3. {sim_sgov}만원 실탄 단계별 배분 (구체적 금액)
4. 위기 알파 수확 대상 자산
5. 충돌 룰 및 주의사항"""
                response = _call_claude(SYSTEM_PROMPT, user_msg, model_choice)
            st.markdown(response)

    # ── ⑤ 세금 최적화 ─────────────────────────
    with st.expander("⑤ 세금 최적화 분석"):
        st.caption("현재 포지션에서 세금 추수(TLH) 기회를 분석합니다. "
                   "⚠️ 실현손익은 **추정치**(세무 신고용 아님 — 증권사 자료로 대조).")
        if st.button("💰 세금 최적화 실행", key="btn_tax"):
            with st.spinner("세금 분석 중..."):
                portfolio    = _get_portfolio_status()
                current_year = date.today().year
                # T2: 구조화된 세금 추정(확실분/상한형/coverage) — AI 가 확정 손익으로
                #     오인하지 않도록 status 와 경고를 함께 전달.
                try:
                    from analyzers.regime import _calc_realized_gains
                    _rgt = _calc_realized_gains(current_year)
                except Exception:
                    _rgt = {"tax_status": "UNAVAILABLE", "known_gain_krw": 0,
                            "upper_gain_krw": 0, "coverage_ratio": None, "affected_tickers": ()}
                _tax_status = _rgt.get("tax_status", "COMPLETE_INTERNAL_ESTIMATE")
                _known = _rgt.get("known_gain_krw", 0)
                _upper = _rgt.get("upper_gain_krw", 0)
                _cov = _rgt.get("coverage_ratio")

                etf_rets    = portfolio.get("etf_rets", {})
                loss_assets = {t: r for t, r in etf_rets.items()
                               if r.get("mdd_52w") and r["mdd_52w"] < -5}

                user_msg = f"""{current_year}년 세금 최적화 분석:
[TAX ESTIMATE — 내부 추정치, 세무신고용 아님]
- status: {_tax_status}
- known_gain_krw(확실분): {_known:,.0f}
- zero_basis_upper_gain_krw(원가0 가정 상한형): {_upper:,.0f}
- coverage_ratio: {(_cov if _cov is not None else 'N/A')}
- affected_tickers(취득원가 미확인): {', '.join(_rgt.get('affected_tickers', ())) or '없음'}
- 250만원 공제 여유(확실분 기준): {max(0, (2_500_000-_known))/10000:.0f}만원
- 세율: 22%
- 규칙: status 가 COMPLETE 가 아니면 상한형을 확정 손익·확정 세액으로 표현하지 말 것.
        affected_tickers 는 증권사 양도소득 자료 확인 안내. known_gain 만 계산 가능분으로 표현.

손실 포지션 (TLH 후보):
{json.dumps({t: f"MDD {r.get('mdd_52w',0):.1f}%" for t, r in loss_assets.items()}, ensure_ascii=False)}

포트폴리오:
{json.dumps(portfolio.get('holdings', {}), ensure_ascii=False)}

분석:
1. 올해 세금 납부 예상액
2. TLH 실행 가능한 자산 목록
3. TLH 절세 효과 (구체적 금액)
4. TLH 주의사항 (전시 여부, 재매수 타이밍)
5. 12월 연말 전략"""
                response = _call_claude(SYSTEM_PROMPT, user_msg, model_choice, max_tokens=4000)
            st.markdown(response)


# ══════════════════════════════════════════════
# Tab 2: 정보 장교실
# ══════════════════════════════════════════════

with tab2:
    st.subheader("🏛️ 통합 정보 장교실")
    st.caption("외부 리포트를 붙여넣으면 Claude가 시스템과 대조 분석합니다.")

    # external_intelligence 테이블 생성
    try:
        con = get_connection()
        con.execute("""
            CREATE TABLE IF NOT EXISTS external_intelligence (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                date             TEXT NOT NULL,
                source           TEXT,
                report_type      TEXT,
                raw_text         TEXT,
                claude_summary   TEXT,
                conflict_flag    INTEGER DEFAULT 0,
                conflict_reason  TEXT,
                regime_snapshot  TEXT,
                created_at       TEXT DEFAULT (datetime('now','localtime'))
            )
        """)
        con.commit()
        con.close()
    except Exception as e:
        st.error(f"테이블 생성 실패: {e}")

    intel_mode = st.radio(
        "모드",
        ["📥 새 리포트 입력", "🔭 심층 거시 검증", "📚 아카이브"],
        horizontal=True,
        key="intel_mode"
    )

    # ── Sub 1: 새 리포트 입력 ─────────────────
    if intel_mode == "📥 새 리포트 입력":
        st.markdown("**외부 리포트 → Claude 대조 분석**")

        col_r1, col_r2 = st.columns(2)
        with col_r1:
            report_source = st.selectbox(
                "출처",
                ["Bloomberg", "MacroCompass", "Chartstorm", "WSJ", "FT", "기타"],
                key="intel_source"
            )
        with col_r2:
            report_type = st.selectbox(
                "유형",
                ["daily", "weekly", "monthly"],
                format_func=lambda x: {"daily": "일간", "weekly": "주간",
                                       "monthly": "월간"}.get(x, x),
                key="intel_type"
            )

        raw_text = st.text_area(
            "리포트 원문 붙여넣기",
            height=200,
            placeholder="Bloomberg, MacroCompass, Chartstorm 등 내용을 붙여넣으세요...",
            key="intel_raw"
        )

        analysis_focus = st.multiselect(
            "분석 집중 항목",
            ["거시 지표 충돌 여부", "위성 계좌 아이디어", "레짐 판단 검증",
             "딥바이 타이밍", "인플레/침체 시그널", "채권 시장 분석"],
            default=["거시 지표 충돌 여부", "레짐 판단 검증"],
            key="intel_focus"
        )

        if st.button("🔍 대조 분석 실행", key="btn_intel") and raw_text:
            with st.spinner("분석 중..."):
                ctx       = _build_situation_context()
                focus_str = " / ".join(analysis_focus)

                user_msg = f"""외부 리포트를 크로노스 함대 시스템과 대조 분석:

[외부 리포트 ({report_source} / {report_type})]
{raw_text}

[현재 전황]
{ctx}

분석 집중: {focus_str}

1. 리포트 핵심 주장 요약 (3줄)
2. 시스템 판정과의 일치/충돌 여부
3. 충돌 시 사령관 판단 기준 제안
4. 예의주시 지표 (시스템 반영 후보)
5. 위성 계좌 아이디어 (있다면)

⚠️ 외부 Narrative가 절대 헌법(0~4순위 룰)을 훼손하면 명확히 경고하세요."""

                response = _call_claude(SYSTEM_PROMPT, user_msg, model_choice, max_tokens=4000)

            conflict = 1 if ("충돌" in response and
                             ("경고" in response or "위배" in response)) else 0

            if conflict:
                st.warning("⚠️ 시스템과 충돌이 감지됐습니다. 주의 깊게 확인하세요.")
            st.markdown(response)

            # DB 저장
            try:
                regime = _get_latest_regime()
                con    = get_connection()
                con.execute("""
                    INSERT INTO external_intelligence
                    (date, source, report_type, raw_text,
                     claude_summary, conflict_flag, regime_snapshot)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    date.today().isoformat(), report_source, report_type,
                    raw_text[:2000], response[:2000], conflict,
                    json.dumps(regime, ensure_ascii=False)[:500],
                ))
                con.commit()
                con.close()
                st.success("✅ 아카이브에 저장됐습니다.")
            except Exception as e:
                st.error(f"저장 실패: {e}")

    # ── Sub 2: 심층 거시 검증 ─────────────────
    elif intel_mode == "🔭 심층 거시 검증":
        st.markdown("**8-Phase 레짐 검증 + 거시 시나리오 분석**")
        st.caption("Opus 4.8(정밀) 또는 Fable 5 사용을 권장합니다.")

        scenario = st.selectbox(
            "검증할 시나리오",
            ["현재 국면 판정 검증 (8-Phase)",
             "인플레/스태그 심화 시나리오",
             "침체 확정 시나리오",
             "연준 피벗 시나리오",
             "블랙스완 시나리오 (VIX 60+)"],
            key="macro_scenario"
        )

        if st.button("🔭 거시 검증 실행", key="btn_macro"):
            with st.spinner("거시 분석 중... (Sonnet 사용 시 10~20초)"):
                ctx       = _build_situation_context()
                phase_ref = """
[8-Phase 기준] (v2026.06.16 — 실현 CPI/PCE YoY 인플레 축 + INDPRO 성장축 반영)
① 초기 회복: ISM 49→51 OR INDPRO_YOY 반등 OR QQQ 200일선 상향
② 순항 확장: VIX 15~20 AND HY 3~4% AND 샴룰<0.1
③ 과열 경계: AAII Bull-Bear +30% AND BofA 현금<3.5%
④ 인플레 초입: CPI/PCE YoY 가속 OR PPIACO YoY 4%+ OR WTI 1M +10~15%
⑤ 인플레 심화: DFII10 2.0% 돌파 OR BEI 2.7% OR MOVE 115
⑥ 스태그 초입: WTI +15% AND ISM 50~53
⑦ 스태그 심화: ICSA 280K+ AND HY 4%+ AND ISM 47↓
⑧ 침체 확정: 샴룰 0.5+ AND HY 5%+ AND INDPRO_YOY 음수 지속"""

                user_msg = f"""'{scenario}' 거시 검증:

{ctx}
{phase_ref}

1. '{scenario}' 시나리오에서 현재 데이터 포지션
2. 현재 8-Phase 국면 판정 (가장 가까운 국면 + 이유)
3. 시나리오 현실화 시 포트폴리오 영향
4. v5.0 사전 대응 전략
5. 선행 지표 TOP 3"""

                response = _call_claude(SYSTEM_PROMPT, user_msg,
                                        "claude-opus-4-8", max_tokens=4000)
            st.markdown(response)

    # ── Sub 3: 아카이브 ───────────────────────
    elif intel_mode == "📚 아카이브":
        st.markdown("**외부 지성 아카이브**")

        try:
            con      = get_connection()
            df_intel = pd.read_sql_query("""
                SELECT id, date, source, report_type,
                       conflict_flag, claude_summary, created_at
                FROM external_intelligence
                ORDER BY date DESC LIMIT 50
            """, con)
            con.close()

            if df_intel.empty:
                st.info("저장된 리포트가 없습니다. '새 리포트 입력'에서 시작하세요.")
            else:
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("총 리포트", f"{len(df_intel)}건")
                with c2:
                    conflict_cnt = int(df_intel["conflict_flag"].sum())
                    st.metric("충돌 감지", f"{conflict_cnt}건",
                              delta=f"{conflict_cnt}건 주의" if conflict_cnt else None,
                              delta_color="inverse")
                with c3:
                    st.metric("최근 입력", df_intel["date"].iloc[0])

                st.markdown("---")

                src_filter = st.selectbox(
                    "출처 필터",
                    ["전체"] + df_intel["source"].dropna().unique().tolist(),
                    key="archive_src"
                )
                df_show = df_intel if src_filter == "전체" else \
                          df_intel[df_intel["source"] == src_filter]

                df_disp = df_show[["id", "date", "source",
                                   "report_type", "conflict_flag"]].copy()
                df_disp.columns = ["ID", "날짜", "출처", "유형", "충돌"]
                df_disp["충돌"] = df_disp["충돌"].map({0: "✅", 1: "⚠️ 충돌"})
                st.dataframe(df_disp, width='stretch', hide_index=True)

                st.markdown("**상세 보기**")
                sel_id = st.number_input("ID", min_value=1, step=1, key="intel_sel_id")
                if st.button("📖 보기", key="intel_view_btn"):
                    con  = get_connection()
                    row  = con.execute(
                        "SELECT * FROM external_intelligence WHERE id=?",
                        (sel_id,)
                    ).fetchone()
                    con.close()
                    if row:
                        st.markdown(f"**{row[1]}** | {row[2]} | "
                                    f"{'⚠️ 충돌' if row[6] else '✅ 일치'}")
                        st.markdown("**원문 (일부):**")
                        st.text((row[4] or "")[:500])
                        st.markdown("**Claude 분석:**")
                        st.markdown(row[5] or "")
                    else:
                        st.warning(f"ID {sel_id}를 찾을 수 없습니다.")

        except Exception as e:
            st.error(f"아카이브 로드 실패: {e}")