# ══════════════════════════════════════════════════════════════════════
# pages/01_dashboard.py
#
# 크로노스 함대 — 현재 전황판 v4.0
# DEFCON / VIX기상도 / 기어상태 / 격발단계 / 딥바이게이지
# 위기알파 / SEMI신호 / 역VIX / 컷로스 / 매매지시서 / 지표카드 / ETF현황
#
# 변경 이력:
#   v4.0  2026-04-08  VIX 기상도 배너 추가
#                     기어 상태 패널 추가
#                     격발 단계 현황판 추가 (-15% 경보 포함)
#                     딥바이 게이지 추가
#                     위기 알파 현황 추가
#                     딥바이 탄약 현황 추가
#                     히스테리시스 경보 요약 추가
#                     SEMI 신호 현황 추가
#                     역VIX 트리거 상태 추가
#                     QLD 컷로스 상태 추가
#                     이행 체크박스 → 04_trades 자동 연동
# ══════════════════════════════════════════════════════════════════════

import pandas as pd
import streamlit as st
from strategy_registry import production_policy_display_name

from streamlit_autorefresh import st_autorefresh
from datetime import date

import collect_runtime
from collect_all import collect_all, CollectionFatalError
from collect_lease import (
    CollectionAlreadyRunning, expected_writer_host, is_primary_writer,
)
from dashboard_status import read_dashboard_data_status
from analyzers.regime import run_regime, evaluate_regime
from analyzers.period_analytics import (
    get_iso_week, get_weekly_summary, get_8week_indicator_series, get_week_range,
    get_monthly_summary, get_12month_indicator_series,
    get_current_quarter, get_quarter_summary, get_year_summary,
    get_quadrant_snapshot, QUADRANT_LABEL,
    get_month_range, get_quarter_range, get_year_range,
    get_trajectory, compute_velocity, detect_boundary_proximity,
)
from database import (
    get_connection,
    kst_today,
    load_latest,
    load_latest_strategy_policy_snapshot,
    load_strategy_migration_state,
    save_action_log,
)
from config import (
    ADAPTIVE_GROWTH_POLICY,
    CORR_BENCHMARK_EXCLUDED,
    CRISIS_ALPHA,
    GEAR_STATES,
    MDD_LEVELS,
    PORTFOLIO_TICKERS,
    SENTIMENT_THRESHOLDS,
    LIVE_STRATEGY_POLICY,
)
from schema_migrations import inspect_schema
from strategy_registry import benchmark_primary_tickers, production_ticker_configs

def _get_skew_from_pc():
    """SKEW는 put_call_history 테이블에서 조회"""
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT skew FROM put_call_history WHERE date<=? ORDER BY date DESC LIMIT 1",
            (kst_today().isoformat(),),
        )
        row = cur.fetchone()
        con.close()
        return float(row[0]) if row and row[0] else None
    except Exception:
        return None


# ════════════════════════════════════════════════════════════════════
# (v4.8 Phase8⑤) 4분면 시각화 + 통합 패널 — 5탭 공용
# ════════════════════════════════════════════════════════════════════

def _render_quadrant_chart(growth, inflation, vix_weather, vol_strength,
                            credit_state, label, trajectory=None,
                            projected=None, vix_term_inverted=False):
    """plotly 4분면 산점도 — 5차원 정보 압축 + 12주 궤적 (Phase 8-⑧)

    Args:
        trajectory: list[dict] 또는 None — 시간 오름차순 좌표 시계열
    """
    import plotly.graph_objects as go

    # 점 색상 (VIX 기상도)
    color_map = {
        "cruise":        "#28a745",
        "caution":       "#ffc107",
        "danger":        "#fd7e14",
        "storm":         "#dc3545",
        "counterattack": "#0d6efd",
    }
    color = color_map.get(vix_weather, "#6c757d")

    # 점 크기 (변동성 강도, 0.5~3.0 → 25~80)
    size = max(25, min(80, (vol_strength or 1.0) * 30)) if vol_strength else 30

    # 테두리 (신용 환경)
    edge_map = {
        "green":       "#155724",
        "yellow":      "#856404",
        "yellow_deep": "#d97706",
        "red":         "#721c24",
    }
    edge_color = edge_map.get(credit_state, "#000000")
    edge_width = 4 if credit_state in ("yellow_deep", "red") else 2.5

    fig = go.Figure()

    # 4분면 분할선
    fig.add_hline(y=0, line=dict(color="gray", dash="dash", width=1), opacity=0.6)
    fig.add_vline(x=0, line=dict(color="gray", dash="dash", width=1), opacity=0.6)

    # 4분면 라벨 (텍스트 어노테이션)
    quad_labels = [
        ( 2.2,  2.2, "Q1: 인플레 호황<br>(③④⑥)"),
        ( 2.2, -2.2, "Q2: Goldilocks<br>(①②)"),
        (-2.2, -2.2, "Q3: 침체<br>(⑧)"),
        (-2.2,  2.2, "Q4: 스태그<br>(⑤⑦)"),
    ]
    for x, y, text in quad_labels:
        fig.add_annotation(
            x=x, y=y, text=text, showarrow=False,
            font=dict(size=11, color="rgba(80,80,80,0.45)"),
            align="center",
        )

    # ── (Phase 8-⑧) 12주 궤적 — 시간 가중 색상/크기 ──
    if trajectory and len(trajectory) >= 2:
        xs, ys, hovers, sizes, opacities = [], [], [], [], []
        n = len(trajectory)
        for i, s in enumerate(trajectory):
            g = s.get("growth_score")
            i_score = s.get("inflation_score")
            if g is None or i_score is None:
                continue
            xs.append(g)
            ys.append(i_score)
            # 가중치: 시간 비례 (오래된 0.25 → 최신 0.85)
            w = 0.25 + 0.6 * (i / max(n-1, 1))
            sizes.append(6 + w * 10)
            opacities.append(w)
            hovers.append(
                f"<b>{s.get('date', '')}</b><br>"
                f"성장: {g:+.2f}<br>인플레: {i_score:+.2f}<br>"
                f"{s.get('quadrant', '')}<extra></extra>"
            )

        if xs:
            # 라인 (연결선)
            fig.add_trace(go.Scatter(
                x=xs, y=ys, mode='lines',
                line=dict(color="rgba(70,70,70,0.35)", width=1.5),
                hoverinfo="skip",
                showlegend=False,
            ))
            # 마커 (시간 가중 크기/투명도)
            fig.add_trace(go.Scatter(
                x=xs, y=ys, mode='markers',
                marker=dict(
                    size=sizes,
                    color="rgba(70,70,70,0.6)",
                    line=dict(color="rgba(255,255,255,0.7)", width=0.5),
                    opacity=opacities,
                ),
                hovertemplate=hovers,
                name="궤적",
                showlegend=False,
            ))
            # 시작점 표식
            fig.add_annotation(
                x=xs[0], y=ys[0],
                text=f"시작<br>{trajectory[0].get('date', '')[5:]}",
                showarrow=True, arrowhead=2, arrowsize=1, arrowwidth=1,
                arrowcolor="rgba(70,70,70,0.5)",
                ax=-30, ay=-30,
                font=dict(size=9, color="rgba(70,70,70,0.7)"),
            )

    # 좌표 점 (현재, 큰 점)
    if growth is not None and inflation is not None:
        # VIX 텀 inversion 시 점 외곽에 ⚠️ 마커 효과
        marker_symbol = "circle"
        hover_extra = ""
        if vix_term_inverted:
            hover_extra = "<br>⚠️ VIX 텀 역전 (위험회피)"
        fig.add_trace(go.Scatter(
            x=[growth], y=[inflation],
            mode='markers+text',
            marker=dict(
                size=size, color=color, symbol=marker_symbol,
                line=dict(color=edge_color, width=edge_width),
                opacity=0.85,
            ),
            text=[f"{label}<br>({growth:+.2f}, {inflation:+.2f})"],
            textposition="top right",
            textfont=dict(size=11, color="black"),
            hovertemplate=(
                f"<b>{label}</b><br>"
                f"성장 점수: {growth:+.2f}<br>"
                f"인플레 점수: {inflation:+.2f}"
                f"{hover_extra}<extra></extra>"
            ),
            showlegend=False,
        ))

    # ── (v2026.05.22 Phase 12-⑤⑥ + 보강 + D) 선행 좌표 — 비활성 시도 항상 표시 ──
    # 보강:
    #   ① 좌표값 텍스트 항상 표시 (hover 안 해도 보임)
    #   ② 화살표 굵기 = Layer 0 score 강도 (1~4 격발 → 1.5~4.5)
    #   ③ 분면 변경 시 화살표 색 적색 강조 (분면 유지 시 주황)
    #   ④ (D 보강) Layer 0 비활성 시도 작은 ○ 표시 — "선행 = 현재" 인지
    if projected and projected.get("growth_proj") is not None:
        gp = projected["growth_proj"]
        ip = projected["inflation_proj"]
        dg = projected.get("delta_growth") or 0
        di = projected.get("delta_inflation") or 0
        qp = projected.get("quadrant_proj")
        applied = projected.get("applied", False)

        # 현재 좌표가 어느 분면인지
        q_now = None
        if growth is not None and inflation is not None:
            from analyzers.period_analytics import map_to_quadrant
            q_now = map_to_quadrant(growth, inflation)
        is_quadrant_change = (applied and q_now != qp and qp is not None)

        if applied:
            # ── Layer 0 활성 — 화살표 + 큰 ○ ──
            # 격발 강도 추정 (reason 에서 격발 키워드 카운트)
            n_triggered = sum(
                1 for kw in ["ICSA", "NFCI", "VIX텀", "Indeed"]
                if kw in (projected.get("reason") or "")
            )
            arrow_width = 1.5 + max(0, n_triggered - 1) * 1.0
            arrow_color = ("rgba(220, 53, 69, 0.95)" if is_quadrant_change
                           else "rgba(216, 90, 48, 0.85)")
            fig.add_annotation(
                x=gp, y=ip, ax=growth, ay=inflation,
                xref="x", yref="y", axref="x", ayref="y",
                showarrow=True, arrowhead=3, arrowsize=1.5,
                arrowwidth=arrow_width,
                arrowcolor=arrow_color,
                standoff=4,
            )
            edge_proj = "#dc3545" if is_quadrant_change else "#D85A30"
            marker_size = size * 0.7
            proj_label = f"🔮 예상 ({gp:+.2f}, {ip:+.2f}) {qp or ''}"
            if is_quadrant_change:
                proj_label = f"⚠️ {proj_label} ← 분면 이동"
            text_pos = "bottom right"
            hover_text = (
                f"<b>예상 좌표 (6~10주 후)</b><br>"
                f"성장 Δ {dg:+.2f}, 인플레 Δ {di:+.2f}<br>"
                f"분면: {q_now} → {qp}<br>"
                f"{projected.get('reason', '')}<extra></extra>"
            )
        else:
            # ── Layer 0 비활성 — 작은 ○ + "선행 = 현재" (좌표 동일이라 살짝 nudge) ──
            # 현재 좌표 옆 살짝 (시각적 분리만 위해 +0.06 오프셋, 의미 변화 X)
            gp = growth + 0.06 if growth is not None else gp
            ip = inflation + 0.06 if inflation is not None else ip
            edge_proj = "#6c757d"    # 회색 (중립)
            marker_size = size * 0.45
            proj_label = "🔮 선행 = 현재 (Layer 0 비활성)"
            text_pos = "top left"
            hover_text = (
                f"<b>선행 좌표 (6~10주 후 예상)</b><br>"
                f"Layer 0 비활성 — 추세 유지 예상<br>"
                f"좌표: 현재와 동일 ({growth:+.2f}, {inflation:+.2f})<extra></extra>"
            )

        fig.add_trace(go.Scatter(
            x=[gp], y=[ip],
            mode='markers+text',
            marker=dict(
                size=marker_size,
                color="rgba(255,255,255,0.9)",
                line=dict(color=edge_proj, width=2 if not applied else 2.5,
                          dash="dot"),
                symbol="circle",
            ),
            text=[proj_label],
            textposition=text_pos,
            textfont=dict(
                size=9 if not applied else 10,
                color=edge_proj,
                family="Arial" if not applied else "Arial Black",
            ),
            hovertemplate=hover_text,
            showlegend=False,
        ))

    fig.update_layout(
        title=dict(text=f"4분면 매크로 좌표 — {label}",
                   font=dict(size=14)),
        xaxis=dict(
            title="← 성장 둔화      성장 점수      성장 가속 →",
            range=[-3, 3], zeroline=False,
            gridcolor="rgba(0,0,0,0.08)",
        ),
        yaxis=dict(
            title="← 디스인플레     인플레 점수    인플레 가속 →",
            range=[-3, 3], zeroline=False, scaleanchor="x", scaleratio=1,
            gridcolor="rgba(0,0,0,0.08)",
        ),
        plot_bgcolor="white",
        height=520,
        margin=dict(l=60, r=30, t=50, b=50),
    )

    return fig


def render_quadrant_panel(target_date=None, period_avg=None, period_label="현재",
                            with_trajectory=True, trajectory_weeks=12):
    """4분면 좌표 + 8-Phase 매핑 + 12주 궤적 통합 패널 (Phase 8-⑤⑧)"""
    snap = get_quadrant_snapshot(
        target_date=target_date,
        period_avg=period_avg,
        period_label=period_label,
    )

    # 데이터 부족 안내
    if snap["growth"] is None or snap["inflation"] is None:
        st.warning(
            f"⚠️ {period_label} 4분면 좌표 계산 불가 — "
            f"성장 지표 {snap['n_growth']}개 / 인플레 {snap['n_inflation']}개 사용 가능"
        )
        return

    # ── (Phase 8-⑧) 궤적 + Velocity + Boundary 사전 계산 ──
    trajectory = None
    velocity = None
    boundary = None
    if with_trajectory:
        try:
            trajectory = get_trajectory(weeks=trajectory_weeks)
            if trajectory and len(trajectory) >= 2:
                velocity = compute_velocity(trajectory)
            boundary = detect_boundary_proximity(snap["growth"], snap["inflation"])
        except Exception as _te:
            trajectory = None
            velocity = None

    col_chart, col_info = st.columns([1, 1])

    with col_chart:
        try:
            fig = _render_quadrant_chart(
                snap["growth"], snap["inflation"],
                snap["vix_weather"], snap["vol_strength"],
                snap["credit_state"], snap["label"],
                trajectory=trajectory,
                projected=snap.get("projected"),
                vix_term_inverted=snap.get("vix_term_inverted", False),
            )
            st.plotly_chart(fig, width="stretch")
        except Exception as e:
            st.error(f"차트 렌더링 실패: {e}")
            st.caption(f"좌표: ({snap['growth']:+.2f}, {snap['inflation']:+.2f}) → {snap['quadrant']}")

    with col_info:
        # 좌표 + 분면 + Phase
        st.markdown(f"### 📍 {snap['quadrant_label']}")
        col_g, col_i = st.columns(2)
        with col_g:
            st.metric("성장 점수", f"{snap['growth']:+.2f}",
                      help="범위: -3 ~ +3 (12개 매크로 지표 가중 평균)")
        with col_i:
            st.metric("인플레 점수", f"{snap['inflation']:+.2f}")

        if snap["phase_primary"]:
            st.markdown(f"**8-Phase 추정**: {snap['phase_primary']}")
            other = [p for p in snap["phase_candidates"]
                     if p != snap["phase_primary"]]
            if other:
                st.caption(f"  (후보: {', '.join(other)})")

        st.markdown("---")

        # 5차원 시각 정보 범례 (v2026.05.22 임계값 갱신)
        weather_label = {
            "cruise": "🟢 순항 (VIX < 20)",
            "caution": "🟡 경계 (20~26, Layer0)",
            "danger": "🟠 위험 (26~38)",
            "storm": "🔴 태풍 (38~48)",
            "emergency": "🚨 비상 (≥48)",
            "counterattack": "🔵 반격",
        }.get(snap["vix_weather"], "⚪ 미정")
        credit_label = {
            "green": "🟢 안정 (HY < 3.5%)",
            "yellow": "🟡 경계 (3.5~4.5%)",
            "yellow_deep": "🟡 심화 (4.5~6.0%)",
            "red": "🔴 경색 (≥6.0%)",
        }.get(snap["credit_state"], "⚪ 미정")

        st.caption(f"**점 색상** (VIX 기상도): {weather_label}")
        st.caption(f"**점 크기** (변동성): {snap['vol_strength']:.2f} "
                   f"(VIX={snap['vix']:.1f} / MOVE={snap['move']:.1f})"
                   if snap["vol_strength"] else "**점 크기**: 데이터 부족")
        st.caption(f"**점 테두리** (신용 환경): {credit_label}"
                   f"  HY={snap['hy']:.2f}%" if snap["hy"] is not None else credit_label)

        st.caption(
            f"※ 사용 지표: 성장 {snap['n_growth']}개 / 인플레 {snap['n_inflation']}개"
        )

        # ── P29-K3: 인플레 실현/기대 분해 (표시 전용 — 축 점수 불변) ──
        # 코요리 Q2 '실현 hot vs 기대 cold' 분열이 혼합 점수로 뭉개지는 것을
        # 가시화. 서브 점수는 -1~+1 (혼합 축 -3~+3 과 다른 스케일). fail-open.
        try:
            from analyzers.period_analytics import (
                compute_inflation_score as _k3_cis,
                decompose_inflation_axis as _k3_dia,
            )
            _sp = _k3_dia(_k3_cis(target_date=target_date, period_avg=period_avg))
            if _sp and _sp["split"]:
                st.caption(
                    f"🌡️ **인플레 분해**: 실현 {_sp['realized']:+.2f} / "
                    f"기대 {_sp['expected']:+.2f} → **분열 체제** "
                    f"({_sp['label']}) — 사분면 라벨은 혼합 점수 기준 "
                    f"(-1~+1 스케일)")
            elif _sp:
                st.caption(
                    f"🌡️ 인플레 분해: 실현 {_sp['realized']:+.2f} / "
                    f"기대 {_sp['expected']:+.2f} — 정합 "
                    f"(Δ{abs(_sp['divergence']):.2f}, -1~+1 스케일)")
        except Exception:
            pass

        # ── (Phase 8-⑧) 궤적 추세 속도 + 경계 임박 알림 ──
        if velocity and velocity.get("avg_distance") is not None:
            st.markdown("---")
            state_emoji = {
                "consolidation": "🟢 정체",
                "normal":        "🟡 정상 이동",
                "rapid":         "🔴 급변",
                "insufficient":  "⚪ 데이터 부족",
            }.get(velocity["state"], velocity["state"])
            avg_d = velocity["avg_distance"]
            last_d = velocity["last_distance"]
            n_traj = len(trajectory) if trajectory else 0
            st.caption(
                f"**📐 추세 속도** ({n_traj}일 궤적): {state_emoji}  |  "
                f"평균 {avg_d:.2f}  /  직전 {last_d:.2f}"
            )
            st.caption(f"**최근 이동 방향**: {velocity['direction']}")
        if boundary and boundary.get("near"):
            st.warning(boundary["message"])

        # ── (v2026.05.22 Phase 12-⑥ + 보강) Annex D Layer 0 선행 좌표 + 분면 이동 + Phase 변화 ──
        proj = snap.get("projected") or {}
        l0_info = snap.get("layer0") or {}
        q_now = snap.get("quadrant")
        q_proj = proj.get("quadrant_proj")
        is_quadrant_change = (
            proj.get("applied") and q_proj and q_now and q_proj != q_now
        )

        if proj.get("applied"):
            dg = proj.get("delta_growth") or 0
            di = proj.get("delta_inflation") or 0
            st.markdown("---")

            # ⚠️ 분면 변경 예상 시 가장 강조 박스
            if is_quadrant_change:
                from analyzers.period_analytics import (
                    map_quadrant_to_phase, QUADRANT_LABEL,
                )
                phase_now = snap.get("phase_primary")
                phase_proj_info = map_quadrant_to_phase(q_proj, snap.get("vix"), snap.get("hy"))
                phase_proj = phase_proj_info.get("primary", "—")
                q_now_kr = QUADRANT_LABEL.get(q_now, q_now)
                q_proj_kr = QUADRANT_LABEL.get(q_proj, q_proj)
                st.error(
                    f"### ⚠️ 분면 이동 경고 — 6~10주 후 예상\n"
                    f"**{q_now} ({q_now_kr})** → **{q_proj} ({q_proj_kr})**\n\n"
                    f"📐 좌표: ({snap['growth']:+.2f}, {snap['inflation']:+.2f}) "
                    f"→ ({proj['growth_proj']:+.2f}, {proj['inflation_proj']:+.2f})\n"
                    f"Δ 성장 **{dg:+.2f}** / 인플레 **{di:+.2f}**\n\n"
                    f"🌀 8-Phase 변화: **{phase_now}** → **{phase_proj}**\n\n"
                    f"🔍 격발 사유: {proj.get('reason', '')}\n\n"
                    f"📊 Layer 0 상태: {l0_info.get('label', '')}"
                )
            else:
                # 분면 동일 — 일반 정보 박스 (warning)
                st.warning(
                    f"**🟡 Annex D Layer 0 활성** ({l0_info.get('label', '')})\n\n"
                    f"📐 선행 좌표 (6~10주 후, 분면 유지 예상):\n"
                    f"({snap['growth']:+.2f}, {snap['inflation']:+.2f}) "
                    f"→ ({proj['growth_proj']:+.2f}, {proj['inflation_proj']:+.2f}) "
                    f"**{q_proj}**\n"
                    f"\nΔ 성장 {dg:+.2f} / 인플레 {di:+.2f}\n\n"
                    f"{proj.get('reason', '')}"
                )
        elif l0_info:
            st.caption(
                f"**🟢 Annex D Layer 0**: {l0_info.get('label', '')}  |  "
                f"선행 좌표 = 현재 좌표 (Layer 0 비활성)"
            )
        # VIX 텀 inversion 단독 표시 (Layer 0 격발 안 됐어도 위험 신호)
        if snap.get("vix_term_inverted"):
            v3m = snap.get("vix3m")
            v3m_str = f"{v3m:.3f}" if isinstance(v3m, (int, float)) else "N/A"
            st.warning(
                f"⚠️ **VIX 텀 역전** (VIX3M/VIX = {v3m_str}) "
                "— 단기 변동성이 장기보다 높음. 위험회피 신호."
            )

    # 컴포넌트 상세 (expander)
    with st.expander(f"🔬 {period_label} 컴포넌트 상세 (각 지표 점수 기여도)"):
        col_cg, col_ci = st.columns(2)
        with col_cg:
            st.markdown("**성장 축**")
            for c in snap["components_growth"]:
                bar = "▰" * int(abs(c["score"]) * 5) or "·"
                sign = "+" if c["score"] >= 0 else "-"
                st.caption(
                    f"{c['keyword']:>16s} | val={c['value']:>9.2f} | "
                    f"score={c['score']:+.2f} {sign}{bar} (w={c['weight']})"
                )
        with col_ci:
            st.markdown("**인플레 축**")
            for c in snap["components_inflation"]:
                bar = "▰" * int(abs(c["score"]) * 5) or "·"
                sign = "+" if c["score"] >= 0 else "-"
                st.caption(
                    f"{c['keyword']:>16s} | val={c['value']:>9.2f} | "
                    f"score={c['score']:+.2f} {sign}{bar} (w={c['weight']})"
                )

# ════════════════════════════════════════════════════════════════════
# (v2026.05.22 Phase 12-⑥) Annex D 4단계 신호등 + Layer 0/1 매트릭스 패널
# ════════════════════════════════════════════════════════════════════

def _render_annex_d_panel(regime: dict):
    """
    🚦 Annex D 4단계 신호등 + Layer 0/1 매트릭스.
    regime: run_regime() 결과 dict.
    """
    l0  = regime.get("layer0") or {}
    l1  = regime.get("layer1") or {}
    a4t = regime.get("annex_d_4tier") or {}
    cutloss_mode = regime.get("cutloss_mode", "peacetime")

    st.markdown("### 🚦 Annex D 4단계 신호등")

    # 4단계 색상
    tier_color = {
        "Green":  "#28a745",
        "Amber":  "#ffc107",
        "Orange": "#fd7e14",
        "Red":    "#dc3545",
    }
    tier = a4t.get("tier", "Green")
    tier_label = a4t.get("label", "—")

    # 메인 신호등 카드
    col_main, col_mode = st.columns([3, 1])
    with col_main:
        st.markdown(
            f"<div style='background:{tier_color.get(tier, '#888')}22; "
            f"border-left: 5px solid {tier_color.get(tier, '#888')}; "
            f"padding: 12px; border-radius: 4px;'>"
            f"<h3 style='margin: 0; color: {tier_color.get(tier, '#888')};'>"
            f"{tier_label}</h3></div>",
            unsafe_allow_html=True,
        )
    with col_mode:
        mode_color = "#28a745" if cutloss_mode == "peacetime" else "#fd7e14"
        mode_text = "평시 30/20" if cutloss_mode == "peacetime" else "🛡️ 경계 25/15"
        st.markdown(
            f"<div style='background:{mode_color}22; padding:12px; "
            f"border-radius:4px; text-align:center;'>"
            f"<strong>§2-E 컷로스</strong><br>{mode_text}</div>",
            unsafe_allow_html=True,
        )

    # Layer 0/1 매트릭스 (2열)
    col_l0, col_l1 = st.columns(2)
    with col_l0:
        st.markdown(f"#### Layer 0 — 조기경보 ({l0.get('score', 0)}/4)")
        st.caption("선행지표 6~10주 격발 — 매수 감속만 / 자산 매도 X")
        for key, name, emoji in [
            ("icsa",     "ICSA 4w MA",    "💼"),
            ("nfci",     "NFCI Leverage", "💳"),
            ("vix_term", "VIX3M / VIX",   "📈"),
            ("indeed",   "Indeed YoY",    "🔍"),
        ]:
            d = l0.get(key, {})
            t = d.get("triggered", 0)
            mark = "🔴" if t else "🟢"
            st.caption(f"{mark} **{emoji} {name}**: {d.get('reason', '—')}")
        # v2026.06.16: ICSA 회복 신호(🌱) 폐기 — 백테 기각(오격발). 표시 제거.

    with col_l1:
        st.markdown(f"#### Layer 1 — 확정판정 ({l1.get('score', 0)}/4)")
        st.caption("동행 지표 — 자산 비중 변경 / §2-D 교전 수칙 격발")
        for key, name, emoji in [
            ("sahm",       "Sahm Rule ≥0.50",     "📊"),
            ("hy",         "HY Spread ≥6.0%",     "💥"),
            ("move",       "MOVE Index ≥130",     "🌊"),
            ("qqq_sma120", "QQQ 120SMA 하향 5일", "📉"),
        ]:
            d = l1.get(key, {})
            t = d.get("triggered", 0)
            mark = "🔴" if t else "🟢"
            v = d.get("value")
            v_str = (f"{v:.2f}" if isinstance(v, (int, float))
                     else str(v) if v else "—")
            st.caption(f"{mark} **{emoji} {name}**: {v_str}")

    # 4단계 안내
    with st.expander("ℹ️ 4단계 신호등 행동 가이드"):
        st.markdown(f"""
- 🟢 **Green** (평시): `{LIVE_STRATEGY_POLICY['policy_version']}` 생산 브리지 정상 운용, QLD 가속 허용, §2-E 컷로스 30/20
- 🟡 **Amber** (조기경보): 신규 매수 50% 감속, 현금 buffer +5%, §2-E 컷로스 25/15 활성
- 🟠 **Orange** (경계): 선발대(QQQ) 동결, QLD 신규 매수 중단, §2-D Yellow Light 행동
- 🔴 **Red** (전시): §2-D 교전 수칙 정상 격발, 딥바이 프로토콜 우선
        """)


# ════════════════════════════════════════════════════════════════════
# (v2026.05.27 Phase 13-⑦) 시나리오 카드 + §4-2/§4-3 + 골든/패닉 + 70/30
# ════════════════════════════════════════════════════════════════════

def _render_phase13_panel(regime: dict):
    """
    Phase 13 신규 패널:
      🎯 Crisis Type Classifier (Type 1/2/3)
      🟡 §4-2 SKEW Divergence / 🔴 §4-3 VIX+MOVE Joint Defense
      ⚡ 위기 알파 골든 시그널 / 🟢 패닉 해소 격발
    (💰 70/30 적립 지시서는 _render_accumulation_panel 로 분리 —
     v2026.06.12 매매 지시서가 둘 사이에 오도록 배치 변경)
    """
    cs = regime.get("crisis_scenario") or {}
    sd = regime.get("skew_divergence") or {}
    vm = regime.get("vix_move_joint") or {}
    gs = regime.get("golden_signal") or {}
    pr = regime.get("panic_release") or {}

    st.markdown("### 🎯 Crisis Type + SKEW/MOVE 방어 + 골든 시그널")

    # ── Crisis Type 카드 ──
    ttype = cs.get("type")
    if ttype:
        type_color = {
            "Type1_Systemic":  "#dc3545",   # 빨강
            "Type2_TechSolo":  "#fd7e14",   # 주황
            "Type3_Mixed":     "#6c757d",   # 회색 (가장 위험 — 매수 보류)
        }.get(ttype, "#888")
        st.markdown(
            f"<div style='background:{type_color}22; border-left:5px solid {type_color}; "
            f"padding:10px; border-radius:4px;'>"
            f"<strong>{cs.get('label', ttype)}</strong><br>"
            f"<small>QQQ {(cs.get('qqq_mdd') or 0)*100:+.1f}% / "
            f"SPY {(cs.get('spy_mdd') or 0)*100:+.1f}% / "
            f"IWM {(cs.get('iwm_mdd') or 0)*100:+.1f}% / "
            f"QQQ-SPY 30d {(cs.get('qqq_spy_30d') or 0)*100:+.2f}%</small>"
            f"</div>",
            unsafe_allow_html=True,
        )
    else:
        _spy_m = cs.get("spy_mdd")
        _iwm_m = cs.get("iwm_mdd")
        st.caption(
            f"🟢 Crisis Type: 격발 미진입 (QQQ MDD > -10%) | "
            f"SPY MDD {f'{_spy_m*100:+.1f}%' if _spy_m is not None else '—'} / "
            f"IWM MDD {f'{_iwm_m*100:+.1f}%' if _iwm_m is not None else '—'}"
        )

    # Phase 22-A-① — 시스템 스트레스 확증 (STLFSI4, 정보성·룰 미연결).
    # 가격 기반 Crisis Type 1 을 금융스트레스로 확증/반증 (분류·행동 무변경).
    _ss = cs.get("systemic_stress") or {}
    if _ss.get("label"):
        if _ss.get("state") in ("calm", "unknown"):
            st.caption(_ss["label"])
        else:
            st.warning(_ss["label"])

    # Phase 19-⑤b — 경계 불안정 캡션 (분류·행동 무변경 — 임계 ±1.5%p 근접 표기)
    if cs.get("boundary_alert"):
        st.warning("⚠️ 분류 불안정 — " + " / ".join(cs.get("boundary_detail", []))
                   + " · 값 하나로 Type 전환 가능 구간, 30일 재평가 주기 유의")

    # ── 골든 시그널 (격발 시 강조 / 20-⓪ 경계 차단 시 안내) ──
    if gs.get("triggered"):
        st.error(f"⚡ **위기 알파 골든 시그널 격발** — {gs.get('label', '')}\n\n"
                 f"행동: SGOV 통합 풀의 {gs.get('qld_inject', 0)*100:.0f}% → QLD 즉시 투하")
    elif gs.get("blocked_by_boundary"):
        st.warning(gs.get("label", ""))   # 조건 충족이나 경계 불안정으로 보류 — 가시화
    # ── 패닉 해소 (격발 시 정보) ──
    if pr.get("triggered") and pr.get("qqq_mdd") and pr["qqq_mdd"] < -0.10:
        st.info(f"🟢 **패닉 해소 격발 (MDD<-10% 시)** — {pr.get('label', '')}")

    # ── SKEW 다이버전스 + VIX+MOVE 동시방어 카드 (2열) ──
    c1, c2 = st.columns(2)
    with c1:
        if sd.get("active"):
            st.warning(f"**SKEW 다이버전스 발동**\n\n{sd.get('label', '')}\n\n"
                       f"행동: " + " / ".join(sd.get("action", [])))
        else:
            st.caption(f"SKEW 다이버전스: {sd.get('label', '—')}")
    with c2:
        if vm.get("active"):
            st.error(f"**VIX+MOVE 동시방어 발동**\n\n{vm.get('label', '')}\n\n"
                     f"행동: " + " / ".join(vm.get("action", [])))
        else:
            st.caption(f"VIX+MOVE 동시방어: {vm.get('label', '—')}")

    # ── Type 2 선행 모니터 (유동성·민간 AI capex — 정보성, 격발 미연결) ──
    # 시장(1층 nowcast: SOXX/SPY) vs 실물(2층 분기 후행: FRED capex) 괴리 + 집중도.
    try:
        from analyzers.liquidity_capex import assess_liquidity_capex
        _lc = assess_liquidity_capex()
        _t2 = _lc["type2_lead"]
        _emoji = {"경계": "🔴", "관찰": "🟡", "없음": "🟢"}.get(_t2["label"], "⚪")
        with st.expander(f"🛰️ Type 2 선행 모니터 (유동성·AI capex) — {_emoji} {_t2['label']}",
                         expanded=False):
            st.caption("정보성 · 격발 미연결 — 시장(1층 nowcast) vs 실물(2층 분기 후행) 괴리 + 집중도")
            _liq, _semi, _cap = _lc["liquidity"], _lc["semi"], _lc["capex"]
            _asof = f" · as-of {_cap['asof']}(분기 후행)" if _cap.get("asof") else ""
            st.markdown(
                f"- **유동성 모멘텀**: {_liq['label']} · {_liq['reason']}\n"
                f"- **반도체 리더십**(1층 시장): {_semi['label']} · {_semi['reason']}\n"
                f"- **실물 capex 확인**(2층 분기): {_cap['label']} · {_cap['reason']}{_asof}\n"
                f"- **Type 2 선행경보**: {_emoji} {_t2['label']} — {_t2['reason']}"
                + (f"\n  · {_t2['calib']}" if _t2.get("calib") else ""))
            if _t2["label"] == "경계":
                st.warning("⚠️ 시장·실물·집중 3중 확인 — AI-capex 피로 가능. 정보성 관찰만(매매 격발 X)."
                           + (f"\n\n{_t2['calib']}" if _t2.get("calib") else ""))
    except Exception as _elc:
        st.caption(f"Type 2 선행 모니터 — 산출 보류 ({_elc})")


def _render_accumulation_panel(regime: dict):
    """💰 §2-A Step 1 70/30 분산 적립 지시서 (Phase 13에서 분리 — v2026.06.12)."""
    accu = regime.get("accumulation_split") or {}
    if accu.get("gated"):
        # Phase A: 권위 스냅샷 dirty/stale → 적립 보류 (환상 포지션 위 추천 차단)
        st.warning(f"⚠️ 적립 지시 보류 — {accu.get('reason', '권위 스냅샷 미갱신')}")
    elif accu.get("available"):
        st.markdown("#### 💰 적립 지시서 (70/30 분산)")
        r1 = accu.get("rank1") or {}
        r2 = accu.get("rank2") or {}
        ac1, ac2 = st.columns(2)
        with ac1:
            st.metric(f"1위 {r1.get('ticker', '—')}",
                       f"{r1.get('pct', 0)*100:.0f}%",
                       delta=f"1M {r1.get('ret_1m', 0):+.2f}%")
        with ac2:
            if r2.get("ticker"):
                st.metric(f"2위 {r2.get('ticker', '—')}",
                           f"{r2.get('pct', 0)*100:.0f}%",
                           delta=f"1M {r2.get('ret_1m', 0):+.2f}%")
            else:
                st.metric("2위", "—", delta="없음")
    elif accu.get("reason"):
        st.caption(f"💰 적립 분산: {accu['reason']}")

    # Phase 19-④ — 스마트 미리보기 (정보성 · 미적용 — 252일 축적 후 전환 결정)
    sp = regime.get("smart_split_preview") or {}
    if sp.get("available"):
        _sp1, _sp2 = sp["rank1"], sp["rank2"]
        st.caption(
            f"🧪 스마트 미리보기(정보성·미적용): "
            f"1위 {_sp1['ticker']} {_sp1['pct']*100:.0f}% / "
            f"2위 {_sp2['ticker']} {_sp2['pct']*100:.0f}% — {sp.get('note', '')}")
    elif sp.get("reason"):
        st.caption(f"🧪 스마트 미리보기: {sp['reason']}")


# ════════════════════════════════════════════════════════════════════
# (v2026.05.01 Phase 9-⑧) 누적 회고 문서 패널
# period_document 카드 — 주/월/분기/연간 탭 공통 사용
# ════════════════════════════════════════════════════════════════════

def _render_period_document_panel(period_type: str, period_key: str,
                                    period_label: str):
    """
    Phase 9-⑧ — period_document 카드 렌더링.

    표시 내용:
      - 자동 생성 한글 markdown 요약
      - self_evaluation 3종 메트릭 (결정 품질/거품 경보/변동성 체제)
      - key_events 리스트 (분면/거품/레짐 전환 + VIX 스톰)
      - commander_note 사령관 메모 편집/저장
      - 재생성 버튼 (스냅샷 변동 시 즉시 갱신)
    """
    from database import (
        load_period_document, update_commander_note,
        list_period_documents,
    )
    from analyzers.snapshot_engine import (
        build_weekly_document, build_monthly_document,
        build_quarterly_document, build_yearly_document,
    )

    # ── 제목 + 재생성 버튼 (한 줄 동일 행 배치) ──
    # type="primary" + 더 넓은 우측 컬럼 + HTML spacer 로 수직 정렬 + 시인성 강화
    title_col, btn_col = st.columns([4, 2])
    with title_col:
        st.markdown(f"### 📓 누적 회고 — {period_label}")
    with btn_col:
        # markdown title 과 버튼 baseline 정렬용 spacer
        st.markdown(
            "<div style='margin-top: 0.6em;'></div>",
            unsafe_allow_html=True,
        )
        if st.button("🔄 재생성", key=f"regen_{period_type}_{period_key}",
                      type="primary", use_container_width=True,
                      help="이 기간 문서를 최신 일별 스냅샷으로 재계산"):
            try:
                if period_type == "weekly":
                    y, w = period_key.split("-W")
                    build_weekly_document(int(y), int(w))
                elif period_type == "monthly":
                    y, m = period_key.split("-")
                    build_monthly_document(int(y), int(m))
                elif period_type == "quarterly":
                    y, q = period_key.split("-Q")
                    build_quarterly_document(int(y), int(q))
                elif period_type == "yearly":
                    build_yearly_document(int(period_key))
                st.success("재생성 완료. 페이지 새로고침으로 반영")
                st.rerun()
            except Exception as _re:
                st.error(f"재생성 오류: {_re}")

    doc = load_period_document(period_type, period_key)

    if not doc:
        st.info("이 기간 누적 문서가 아직 없습니다. **🔄 재생성** 버튼으로 만드세요.")
        return

    # ── 자가 평가 메트릭 ──
    se = doc.get("self_evaluation") or {}
    if se and not se.get("insufficient"):
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("결정 품질", se.get("decision_quality") or "—")
        with c2:
            st.metric("거품 경보", se.get("bubble_alert") or "—",
                       delta=(f"Z {se['bubble_z_max']:+.2f}"
                              if se.get("bubble_z_max") is not None else None),
                       delta_color="off")
        with c3:
            st.metric("변동성 체제", se.get("vol_regime") or "—",
                       delta=(f"VIX {se['vix_avg']:.1f}"
                              if se.get("vix_avg") is not None else None),
                       delta_color="off")
        with c4:
            st.metric("스냅샷 일수", se.get("snapshot_count") or 0)

    # ── 자동 요약 markdown ──
    with st.expander("📜 자동 생성 요약", expanded=True):
        st.markdown(doc.get("summary") or "_요약 없음_")

    # ── 핵심 이벤트 ──
    ke = doc.get("key_events") or []
    if ke:
        with st.expander(f"🎯 핵심 이벤트 ({len(ke)}건)", expanded=False):
            type_emoji = {"quadrant": "🧭", "bubble": "🫧",
                          "regime": "🚦", "vol": "⛈️"}
            for e in ke:
                em = type_emoji.get(e.get("type", ""), "•")
                st.markdown(f"- {em} `{e['date']}` **[{e['type']}]** {e['event']}")

    # ── 사령관 메모 (현재 기간) ──
    with st.expander("✍️ 사령관 메모 (수기 회고/평가)", expanded=False):
        existing = doc.get("commander_note") or ""
        if existing:
            st.caption(f"💾 저장된 메모 ({len(existing)}자)")
        new_note = st.text_area(
            "내용 (편집 후 저장 버튼 눌러주세요)",
            value=existing,
            key=f"note_{period_type}_{period_key}",
            height=120,
            placeholder="이번 기간의 의사결정 회고/실수/배운 점/다음 기간 우선순위 등",
        )
        if st.button("💾 메모 저장", key=f"save_note_{period_type}_{period_key}"):
            if update_commander_note(period_type, period_key, new_note):
                st.success("메모 저장 완료")
                st.rerun()
            else:
                st.error("저장 실패")

    # ── (v2026.05.01 Phase 9-⑧ 통합) 회고 메모 관리 — 보기/편집 단일 expander ──
    # 메모 보기(READ) + 작성·편집(WRITE) 을 단일 expander 내 탭으로 통합
    try:
        # 운영 5년+ 누적 대비 limit 200 (주간 ~260건 대비)
        all_docs = list_period_documents(period_type, limit=200)
        others = [d for d in all_docs if d.get("period_key") != period_key]
        history = [d for d in others
                   if (d.get("commander_note") or "").strip()]

        DEFAULT_RECENT_N = 8       # 기본 최근 N개 표시

        if not others:
            st.caption(
                f"📓 회고 메모 관리: 다른 {period_type} 기간 없음 "
                "(데이터 누적 후 자동 활성)"
            )
        else:
            title = (
                f"📓 회고 메모 관리 — 전체 {len(others)}개 기간 "
                f"/ 작성된 메모 {len(history)}건"
            )
            with st.expander(title, expanded=False):
                tab_view, tab_edit = st.tabs([
                    f"📑 메모 보기 ({len(history)}건)",
                    f"✏️ 작성/편집 ({len(others)}개 기간)",
                ])

                # ──── 📑 메모 보기 탭 ────
                with tab_view:
                    if not history:
                        st.caption(
                            f"아직 작성된 다른 {period_type} 메모 없음. "
                            "오른쪽 **✏️ 작성/편집** 탭에서 추가하세요."
                        )
                    else:
                        # 검색 필터 (메모 보유 기간만 대상)
                        if len(history) > DEFAULT_RECENT_N:
                            search = st.text_input(
                                "🔍 기간 검색 (예: W17, 2026-04, 2025)",
                                key=f"hist_search_{period_type}_{period_key}",
                                placeholder=(
                                    "공란 = 최근 8개 / "
                                    "텍스트 입력 시 매칭 모두 표시"
                                ),
                            )
                            if search and search.strip():
                                s_lower = search.strip().lower()
                                filtered = [h for h in history
                                            if s_lower in h["period_key"].lower()]
                                st.caption(f"매칭: {len(filtered)}건")
                            else:
                                filtered = history[:DEFAULT_RECENT_N]
                                if len(history) > DEFAULT_RECENT_N:
                                    st.caption(
                                        f"최근 {DEFAULT_RECENT_N}개 표시 "
                                        f"(전체 {len(history)}건 중)"
                                    )
                        else:
                            filtered = history

                        if not filtered:
                            st.caption("매칭 결과 없음")
                        else:
                            for h in filtered:
                                st.markdown(
                                    f"##### `{h['period_key']}` "
                                    f"({h.get('start_date')} ~ {h.get('end_date')})"
                                )
                                st.caption(
                                    f"분면 {h.get('quadrant_dominant') or '—'} | "
                                    f"거품 {h.get('bubble_tier_dominant') or '—'} | "
                                    f"갱신 {h.get('updated_at') or '—'}"
                                )
                                note_txt = (h.get("commander_note") or "").strip()
                                if len(note_txt) > 600:
                                    st.markdown(note_txt[:600] + "…")
                                    st.caption(f"… 외 {len(note_txt)-600}자")
                                else:
                                    st.markdown(note_txt)
                                st.markdown("---")

                # ──── ✏️ 작성/편집 탭 ────
                with tab_edit:
                    # 표시 후보 결정 (모든 past 기간이 대상)
                    if len(others) > DEFAULT_RECENT_N:
                        show_all = st.checkbox(
                            f"전체 {len(others)}개 표시 "
                            f"(기본은 최근 {DEFAULT_RECENT_N}개)",
                            value=False,
                            key=f"hist_show_all_{period_type}_{period_key}",
                        )
                        cands = others if show_all else others[:DEFAULT_RECENT_N]
                    else:
                        cands = others

                    # 메모 보유 시 📝 표식 추가
                    key_map = {}        # label → period_key
                    labels = []
                    for c in cands:
                        has_memo = bool((c.get("commander_note") or "").strip())
                        lab = (
                            f"{c['period_key']}"
                            f"{'  📝' if has_memo else ''}"
                            f"  ({c.get('start_date', '?')} ~ {c.get('end_date', '?')})"
                        )
                        labels.append(lab)
                        key_map[lab] = c['period_key']

                    sel_label = st.selectbox(
                        f"기간 선택 ({len(cands)}개) — 📝 = 메모 보유",
                        labels,
                        key=f"hist_sel_{period_type}_{period_key}",
                    )
                    if sel_label:
                        sel_key = key_map[sel_label]
                        sel_doc = next(
                            (d for d in all_docs if d["period_key"] == sel_key),
                            None,
                        )
                        if sel_doc:
                            st.caption(
                                f"분면 {sel_doc.get('quadrant_dominant') or '—'} | "
                                f"거품 {sel_doc.get('bubble_tier_dominant') or '—'} | "
                                f"스냅샷 {sel_doc.get('snapshot_count', 0)}일 | "
                                f"갱신 {sel_doc.get('updated_at') or '—'}"
                            )
                            existing_h = sel_doc.get("commander_note") or ""
                            new_h = st.text_area(
                                f"{sel_key} 메모 내용",
                                value=existing_h,
                                key=f"hist_note_{period_type}_{sel_key}",
                                height=120,
                                placeholder=f"{sel_key} 회고/평가/배운 점 등",
                            )
                            if st.button(
                                f"💾 {sel_key} 메모 저장",
                                key=f"hist_save_{period_type}_{sel_key}",
                            ):
                                if update_commander_note(
                                    period_type, sel_key, new_h
                                ):
                                    st.success(
                                        f"✅ {sel_key} 메모 저장. "
                                        "**📑 메모 보기** 탭에 반영됩니다."
                                    )
                                    st.rerun()
                                else:
                                    st.error("저장 실패")

    except Exception as _he:
        st.caption(f"⚠️ 회고 메모 조회/편집 실패: {_he}")

    st.caption(
        f"마지막 갱신: {doc.get('updated_at', '—')} "
        f"| 스냅샷 {doc.get('snapshot_count', 0)}일 "
        f"| 분면 {doc.get('quadrant_dominant') or '—'} "
        f"(전환 {doc.get('quadrant_changes', 0)}회)"
    )


# ── 30분 자동 갱신 ───────────────────────────
st_autorefresh(interval=30 * 60 * 1000, key="dashboard_refresh")

st.title("📡 현재 전황판")

# ── Phase 31-C: 페이지 로드는 schema/최신성 SELECT만 수행 ──────────────
try:
    _schema = inspect_schema()
except Exception as _schema_error:
    st.error(f"DB 스키마 상태를 확인할 수 없습니다: {_schema_error}")
    st.stop()
if not _schema.compatible:
    st.error(
        f"DB 스키마 업데이트 필요 "
        f"({_schema.current_version}/{_schema.expected_version}) — "
        "`python -X utf8 migrate_db.py --plan` 후 `--apply`를 실행하세요."
    )
    st.stop()

try:
    _data_status = read_dashboard_data_status()
except Exception as _status_error:
    st.error(f"데이터 최신성을 확인할 수 없습니다: {_status_error}")
    st.stop()

_status_cols = st.columns(3)
_status_cols[0].metric("최근 시장 수집", _data_status.market_date or "없음")
_status_cols[1].metric(
    "최근 4분면 스냅샷", _data_status.period_snapshot_date or "없음")
_status_cols[2].metric(
    "최근 함대 스냅샷", _data_status.portfolio_snapshot_date or "없음")

if _data_status.is_market_stale():
    _lag = _data_status.market_business_lag()
    _lag_text = "수집 이력 없음" if _lag is None else f"영업일 기준 {_lag}일 지연"
    st.warning(
        f"시장 데이터가 최신이 아닙니다 ({_lag_text}). "
        "페이지를 열어도 자동 수집·백필하지 않습니다."
    )
else:
    st.caption("✅ 시장 데이터 최신성 정상 · 페이지 로드는 읽기 전용")

# ── 수동 업데이트 버튼 ────────────────────────
_writer_enabled = is_primary_writer()
if not _writer_enabled:
    st.info(
        f"이 PC는 읽기 전용입니다. 데이터 수집은 지정 기록자 "
        f"`{expected_writer_host()}`에서 실행하세요."
    )
if st.button(
    "🔄 지금 업데이트",
    disabled=not _writer_enabled,
    help="누락 영업일 백필과 스냅샷 갱신도 수집 프로세스가 함께 수행합니다.",
):
    with st.spinner("데이터 수집 중..."):
        try:
            _collection_result = collect_runtime.run_in_process_collection(
                source="dashboard_manual",
                runner=lambda: collect_all(source="dashboard_manual"),
            )
        except CollectionAlreadyRunning as _running:
            st.info(f"ℹ️ 이미 수집 중입니다: {_running}")
            st.stop()
        except CollectionFatalError as _ce:
            st.error(f"⚠️ 데이터 수집 실패: {_ce}")
            st.stop()
        if _collection_result.get("collect_ok") is False:
            st.error("⚠️ 핵심 원천 수집이 실패했습니다. 시스템 상태에서 원인을 확인하세요.")
            st.stop()
    st.cache_data.clear()
    st.rerun()

st.markdown("---")

# ── 레짐 판정 실행 (읽기 전용 — v2026.06.13) ──────────────────
# 권위 저장(regime_log/hysteresis/scenario_log)은 collect_all 스케줄러가
# 담당. 대시보드는 evaluate_regime(save=False) 로 매 rerun DB 쓰기 제거
# → G드라이브 SQLite lock 위험 해소 + 판정 결과는 run_regime 과 동일.
with st.spinner("레짐 판정 중..."):
    regime = evaluate_regime()

# N3 fail-closed: action 판정 일부 실패 시 매매 지시 보류 상태를 명확히 경고.
if regime.get("actions_usable") is False:
    st.error(
        "⚠️ 일부 판정 실패로 매매 지시가 **보류**되었습니다 (fail-closed): "
        + ", ".join(regime.get("degraded_judges") or [])
        + " — 데이터/로그 확인 후 재수집을 권장합니다.")

# 호환용 구 전황판에서도 현재 v2 생산 판단과 자동 주문 잠금을 정확히 표시한다.
try:
    _shadow_policy = load_latest_strategy_policy_snapshot()
    _shadow_state = load_strategy_migration_state()
    if _shadow_policy:
        from analyzers.strategy_transition import resolve_strategy_authority
        _authority = resolve_strategy_authority(_shadow_policy, _shadow_state)
        _ready = _shadow_policy.get("structure_readiness") or {}
        _transition = _shadow_policy.get("transition_plan") or {}
        _evidence = _transition.get("evidence_readiness") or {}
        _failed = _ready.get("failed_checks") or []
        _failed_text = ", ".join(_failed[:5]) or "없음"
        if len(_failed) > 5:
            _failed_text += f" 외 {len(_failed) - 5}개"
        _adaptive_production = bool(_authority.get("adaptive_production"))
        _message = (
            "🧭 **v2 생산 판단 · 승인형 전환** — 생산 "
            f"`{_authority.get('production_policy_version') or LIVE_STRATEGY_POLICY['policy_version']}` "
            f"`{(_shadow_state or {}).get('phase', _shadow_policy.get('migration_phase'))}` · "
            f"자동 주문 **{'ON' if _shadow_policy.get('orders_enabled') else 'OFF'}** · "
            f"기준일 {_shadow_policy.get('as_of_date', '—')}\n\n"
            f"구조 준비: {'충족' if _ready.get('ready_now') else '미충족'} "
            f"({_failed_text}). 전환안: `{_transition.get('state', '미생성')}` "
            f"{_transition.get('action_count', 0)}건 · "
            f"입력 준비: {'완료' if _evidence.get('ready_for_transition_plan') else '미완료'}. "
            "정확한 주문은 canonical plan과 사용자 승인 전에는 실행하지 않습니다."
        )
        if _adaptive_production:
            st.info(_message)
        else:
            st.error(
                f"{production_policy_display_name()} 생산 권한을 확인하지 못했습니다. 구전략으로 자동 복귀하지 "
                f"않습니다. {_message}"
            )
    else:
        st.warning(
            f"{ADAPTIVE_GROWTH_POLICY['policy_version']} 정책 스냅샷이 없습니다. "
            "현재 판단을 구전략으로 대체하지 않으며 정책 권한 복구 전까지 차단합니다."
        )
except Exception as _shadow_exc:
    st.warning(
        "v2 정책 상태 조회 실패 — 구전략으로 자동 복귀하지 않고 판단을 차단합니다: "
        f"{_shadow_exc}"
    )

# ── P29-K1: 미이행 지시 빨간 배너 (읽기 전용 — 대조는 스케줄러가 수행) ──
# overdue = 매칭 윈도 초과 + 신호 지속 중인 BUY/SELL 지시. 코요리 Q2 리뷰
# '데일리 빨간 플래그' 이식 — 정보성 (자동 매매 연결 ❌, fail-open).
try:
    from analyzers.execution_ledger import pending_directives as _pd_exec
    from config import EXECUTION_LEDGER as _EL
    _overdue = [d for d in _pd_exec() if d["state"] == "overdue"]
    if _overdue:
        _lines = [
            f"- {d['label']} — **{d['ticker']} {d['action']}** "
            f"(발행 {d['fired_date']}, 경과 {d['elapsed_bd']}영업일)"
            for d in _overdue[:_EL.get("banner_max", 3)]]
        _more = (f"\n\n(외 {len(_overdue) - len(_lines)}건)"
                 if len(_overdue) > len(_lines) else "")
        st.error(
            f"🚨 **미이행 지시 {len(_overdue)}건** — 신호 지속 중인데 "
            f"매매 기록이 없습니다 (§집행 원장):\n\n"
            + "\n".join(_lines) + _more)
except Exception:
    pass

# 자주 쓰는 값 추출
priority     = regime["priority"]
label        = regime["label"]
active_rule  = regime["active_rule"]
macro_light  = regime["macro_light"]
qqq_mdd      = regime["qqq_mdd"]
vix          = regime["vix"]
vix_weather  = regime["vix_weather"]
gear_state   = regime["gear_state"]
semi         = regime["semi_signals"]
from analyzers.policy_adapter import adaptive_cutloss_signal
cutloss      = adaptive_cutloss_signal(regime)
reverse_vix  = regime["reverse_vix"]
extreme_fear = regime["extreme_fear"]
skew_brake   = regime.get("skew_brake", {"active": False, "override": False, "label": "SKEW 감속 데이터 없음"})
factor_rot   = regime.get("factor_rotation", {
    "current_position": "AVUV", "target_position": "HOLD",
    "switch_needed": False, "gray_zone": False, "war_block": False,
    "override": False, "hy": None, "reason": "", "label": "팩터 순환 데이터 없음",
})
hourglass    = regime.get("hourglass", {
    "active": False, "emergency_release": False, "release": False,
    "consec_below_days": 0, "required_days": 126,
    "current_qld": 20.0, "current_rssy": 10.0,
    "target_qld_pct": 15.0, "target_rssy_pct": 15.0,
    "reason": "", "label": "모래시계 데이터 없음",
})
ammo_snap    = regime.get("ammo_snapshot", {
    "active": False, "just_created": False, "just_released": False,
    "snapshot": None, "days_active": None,
    "reason": "", "label": "스냅샷 데이터 없음",
})
whipsaw      = regime.get("whipsaw", {
    "active": False, "just_triggered": False, "just_released": False,
    "override": False, "vix": None, "sma20_days": 0,
    "gear_state": "standby",
    "reason": "", "label": "휩소 필터 데이터 없음",
})
move_band    = regime.get("move_band", {
    "band": "stable", "active": False, "rssb_exclude": False, "release": False,
    "move": None, "tlt_1m": None, "current_rssb": 20.0, "target_rssb_pct": 20.0,
    "reason": "", "label": "MOVE 밴드 데이터 없음",
})
inflation_special = regime.get("inflation_special", {
    "stage": "off", "label": "§INFLATION 데이터 없음", "reason": "",
    "kmlm_max": 0.14, "gde_max": 0.14, "inputs": {},
})
# v2026.06.13: bubble_layer1 = 룰 기준(정식 우선) / bubble_daily = 일별 정보성
bubble_daily = regime.get("bubble_daily") or {}
bubble_layer1 = regime.get("bubble_layer1", {
    "stage": "—", "tier": "데이터 없음", "tier_emoji": "⚪",
    "qld_max": 0.40, "composite": None, "components": [],
    "n_used": 0, "label": "§2-E Layer 1 데이터 없음", "reason": "",
})
tlh          = regime.get("tlh", {
    "active": False, "suppressed_by_war": False,
    "candidates": [], "threshold_krw": 2_500_000, "portfolio_krw": 0.0,
    "reason": "", "label": "TLH 데이터 없음",
})
year_end_tlh = regime.get("year_end_tlh", {
    "active": False, "phase": "pre",
    "days_to_recommended": None, "days_to_final": None,
    "realized": None, "candidate_count": 0, "estimated_tax_saving": 0.0,
    "reason": "", "label": "연말 세금 추수 데이터 없음",
})
crisis_alpha = regime.get("crisis_alpha", {
    "active": False, "stage": "peace", "stage_label": "평시",
    "assets": [], "label": "위기 알파 데이터 없음", "reason": "",
})
mdd_alert    = regime["mdd_alert"]
hysteresis   = regime["hysteresis"]
action_items = regime["action_items"]
today_str    = date.today().isoformat()

# ══════════════════════════════════════════════════════════════════
# (v4.8 Phase8①) 5탭 구조 — 시간대 분석 골격
#   - 현재 탭: 기존 본문 그대로
#   - 주간/월간/분기/연간 탭: Phase 8-②③④ 에서 구체화 예정
# ══════════════════════════════════════════════════════════════════
tab_now, tab_week, tab_month, tab_quarter, tab_year = st.tabs([
    "🔴 현재 전황판",
    "📅 주간",
    "🗓️ 월간",
    "📆 분기",
    "📊 연간",
])

with tab_now:
    # ══════════════════════════════════════════════
    # ⬛ 현황 요약 카드 (Phase 17 신설) — 최상단 0스크롤 핵심
    #    레짐 + 신호등 + 다음 행동 + 임박 격발을 1카드로 압축.
    #    (기존 DEFCON / VIX기상도 / 기어 배너 통합)
    # ══════════════════════════════════════════════

    color_map = {
        0: ("#fff3cd", "#856404"),
        1: ("#f8d7da", "#721c24"),
        2: ("#f8d7da", "#721c24"),
        3: ("#ffe5cc", "#7d4200"),
        4: ("#d4edda", "#155724"),
    }
    bg, fg = color_map.get(priority, ("#ffffff", "#000000"))

    macro_emoji = {"green": "🟢 Green", "yellow": "🟡 Yellow",
                   "yellow_deep": "🟡 Yellow 심화", "red": "🔴 Red"}

    weather_cfg = {
        "cruise":        ("🟢", "순항", "평시 적립 정상 가동"),
        "caution":       ("🟡", "경계", "듀얼 모멘텀 자본 통제 (1위 50% / SGOV 50%)"),
        "storm":         ("🔴", "태풍", "신규 매수 중지 — 딥바이 대기"),
        "counterattack": ("🔵", "반격", "이평선 돌파 + VIX 하락 — 분할 스위칭"),
    }
    w_icon, w_label, w_desc = weather_cfg.get(vix_weather, ("⚪", "불명", ""))
    gear_desc = GEAR_STATES.get(gear_state, "⚙️ 알 수 없음")

    # 다음 행동 1줄 요약 (매매지시서 우선순위: SELL > BUY > WATCH)
    _annex_tier = (regime.get("annex_d_4tier") or {}).get("tier", "—")
    _act_summary = "평시 적립 유지 (긴급 행동 없음)"
    if action_items:
        _order = {"SELL": 0, "BUY": 1, "WATCH": 2, "HOLD": 3}
        _top = sorted(action_items,
                      key=lambda a: _order.get(a.get("action", "HOLD"), 9))[0]
        _ai_icon = {"BUY": "🟢", "SELL": "🔴", "WATCH": "🟡",
                    "HOLD": "⚪"}.get(_top.get("action", ""), "")
        _act_summary = (f"{_ai_icon} [{_top.get('action','')}] "
                        f"{_top.get('ticker','')} — {_top.get('reason','')}")
        if len(action_items) > 1:
            _act_summary += f"  외 {len(action_items)-1}건"

    # Phase 19-①: 신뢰도 게이트 — blocked 면 다음 행동을 게이트 메시지로 교체
    _dq = regime.get("data_quality") or {}
    if _dq.get("level") == "blocked":
        _act_summary = _dq.get("label", "🚫 데이터 신뢰도 차단 — 수동 확인 필수")

    # 임박 격발 1줄 (다음 행동까지 남은 조건 — 미충족 중 첫 항목)
    _consec = regime.get("qqq_sma20_days", 0)
    _imminent = "없음"
    if not (_consec >= 3):
        _imminent = f"1차 장전: 20일선 3일 안착 ({_consec}/3일)"
    elif not (vix is not None and vix < 25):
        _imminent = f"VIX 순항(25↓) 대기 (현재 {f'{vix:.1f}' if vix else 'N/A'})"
    elif macro_light != "green":
        _imminent = f"거시 Green 대기 (현재 {macro_light.upper()})"

    # QLD 실효 비중 상한 = 여러 룰의 최솟값(가장 빡센 것)
    #   ① 기본 max(40) ② 거품 Z-score ③ 모래시계(15) ④ 컷로스1차(30) ⑤ 컷로스2차(20)
    _qld_cap_pct = 40.0
    _qld_cap_why = "기본"
    # ② 거품 상한
    _bubble = regime.get("bubble_layer1") or {}
    _bz = _bubble.get("qld_max")
    if _bz is not None and _bz * 100 < _qld_cap_pct:
        _qld_cap_pct = _bz * 100
        _qld_cap_why = f"거품 {_bubble.get('tier','')}"
    # ③ 모래시계 활성 — 판정기가 내린 실제 목표 사용
    _hourglass = regime.get("hourglass") or {}
    _hourglass_cap = _hourglass.get("target_qld_pct")
    if (_hourglass.get("active") and _hourglass_cap is not None
            and float(_hourglass_cap) < _qld_cap_pct):
        _qld_cap_pct, _qld_cap_why = float(_hourglass_cap), "모래시계"
    # ④⑤ 생산 컷로스 25/15는 QQQ 추세 근거의 단계로 결정한다.
    _cutloss = cutloss
    _cl = _cutloss.get("status", "ok")
    if _cl == "cutloss_2":
        _cutloss_cap = _cutloss.get("tier2_target")
        if _cutloss_cap is not None and float(_cutloss_cap) < _qld_cap_pct:
            _qld_cap_pct, _qld_cap_why = float(_cutloss_cap), "컷로스 2차"
    elif _cl == "cutloss_1":
        _cutloss_cap = _cutloss.get("tier1_target")
        if _cutloss_cap is not None and float(_cutloss_cap) < _qld_cap_pct:
            _qld_cap_pct, _qld_cap_why = float(_cutloss_cap), "컷로스 1차"
    _qld_cap_str = f"{_qld_cap_pct:.0f}% ({_qld_cap_why})"

    # Phase 19-②: 실질 위험노출 1줄 (모델 가정 — config.EXPOSURE_FACTORS)
    _exp_html = ""
    try:
        from analyzers.exposure import compute_exposure
        _exp = compute_exposure()
        if _exp.get("available"):
            _exp_html = (
                f'<p style="margin:4px 0 0; font-size:13px; opacity:0.85">'
                f'⚖️ 실질 주식β <b>{_exp["equity_beta"]:.2f}</b> &nbsp;·&nbsp; '
                f'총노출 <b>{_exp["gross"]:.2f}x</b> &nbsp;·&nbsp; '
                f'듀레이션 <b>{_exp["duration_yr"]:.1f}yr</b> &nbsp;·&nbsp; '
                f'탄약 <b>{_exp["cash_pct"]:.0f}%</b></p>')
    except Exception:
        pass

    st.markdown(f"""
    <div style="background:{bg}; color:{fg}; padding:18px 22px; border-radius:12px; margin-bottom:10px;">
        <h2 style="margin:0">{label}</h2>
        <p style="margin:6px 0 0; font-size:14px">{active_rule}</p>
        <p style="margin:8px 0 0; font-size:13px; opacity:0.85">
            QQQ MDD <b>{f"{qqq_mdd*100:.1f}%" if qqq_mdd else "N/A"}</b> &nbsp;·&nbsp;
            VIX <b>{f"{vix:.2f}" if vix else "N/A"}</b> ({w_icon}{w_label}) &nbsp;·&nbsp;
            거시 <b>{macro_emoji.get(macro_light, macro_light)}</b> &nbsp;·&nbsp;
            신호등 <b>{_annex_tier}</b> &nbsp;·&nbsp;
            QLD 상한 <b>{_qld_cap_str}</b> &nbsp;·&nbsp;
            기어 {gear_desc}
        </p>
        <hr style="border:none; border-top:1px solid {fg}; opacity:0.25; margin:10px 0">
        <p style="margin:0; font-size:14px">🎯 <b>다음 행동:</b> {_act_summary}</p>
        <p style="margin:4px 0 0; font-size:13px; opacity:0.85">⚡ <b>임박 격발:</b> {_imminent}</p>
        {_exp_html}
    </div>
    """, unsafe_allow_html=True)

    st.markdown("---")

    # ══════════════════════════════════════════════
    # 📂 그룹 1 — 핵심 판정 (Annex D · 4분면 · Crisis Type · 70/30)
    # ══════════════════════════════════════════════
    try:
        _render_annex_d_panel(regime)
    except Exception as _ae:
        st.error(f"Annex D 패널 오류: {_ae}")
    st.markdown("---")

    try:
        _render_phase13_panel(regime)
    except Exception as _pe:
        st.error(f"Phase 13 패널 오류: {_pe}")
    st.markdown("---")

    # ══════════════════════════════════════════════
    # 📋 매매 지시서 + 이행 체크박스 → 04_trades 연동
    # (v2026.06.12 — Crisis Type 패널 아래 / 💰 적립 지시서 위로 이동)
    # ══════════════════════════════════════════════

    st.subheader("📋 매매 지시서")

    # ── P28-M3: 주요 이벤트 캘린더 (정보성 — 집행 타이밍 참고, 격발 미연결) ──
    try:
        from config import MACRO_EVENTS_FOMC, MACRO_EVENT_CPI_DAY
        from datetime import timedelta as _td
        _ev_today = date.today()
        _ev_week = [_ev_today + _td(days=i) for i in range(8)]
        _ev_hits = []
        for _fd in MACRO_EVENTS_FOMC:                       # 수동 기입 (연 1회)
            try:
                _d = date.fromisoformat(_fd)
                if _d in _ev_week:
                    _ev_hits.append(f"FOMC D-{(_d - _ev_today).days}")
            except ValueError:
                pass
        for _d in _ev_week:                                 # 규칙 기반 근사
            if _d.weekday() == 4 and _d.day <= 7:           # 첫 금요일
                _ev_hits.append(f"고용보고서(NFP) D-{(_d - _ev_today).days}")
            if _d.day == MACRO_EVENT_CPI_DAY:
                _ev_hits.append(f"CPI(근사 ±2일) D-{(_d - _ev_today).days}")
        if _ev_hits:
            st.caption("📅 이번 주 주요 이벤트: " + " · ".join(_ev_hits)
                       + "  — 집행 타이밍 참고 (NFP/CPI 는 규칙 기반 근사)")
    except Exception:
        pass

    # Phase 19-① 데이터 신뢰도 게이트 배너 — 지시 차단이 아닌 수동 확인 강제
    _dq_gate = regime.get("data_quality") or {}
    _dq_level = _dq_gate.get("level", "ok")
    if _dq_level == "blocked":
        st.error(_dq_gate.get("label", ""))
    elif _dq_level == "hold_new_buys":
        st.warning(_dq_gate.get("label", ""))
    elif _dq_level == "degraded":
        st.caption(_dq_gate.get("label", ""))

    # Phase 19-③ — 세금·환율 컨텍스트 ("전략상 맞지만 세후로도 맞는가" — 표시 전용)
    try:
        from analyzers.regime import _calc_realized_gains
        from analyzers.exposure import fx_zone
        _rg = _calc_realized_gains(date.today().year)
        _fx_icon, _fx_label = fx_zone(regime.get("usdkrw_zscore"))
        try:
            with get_connection() as _c:
                _row = _c.execute(
                    "SELECT value FROM market_indicators WHERE keyword='USD/KRW' "
                    "AND date<=? ORDER BY date DESC LIMIT 1",
                    (kst_today().isoformat(),)).fetchone()
            _usdkrw = f"{_row[0]:,.0f}" if _row else "N/A"
        except Exception:
            _usdkrw = "N/A"

        # T2: 확실분 + (불확실 시 상한형/coverage/경고) — 숨김 폐기, 정직 표시
        _st = _rg.get("tax_status", "COMPLETE_INTERNAL_ESTIMATE")
        if _st == "COMPLETE_INTERNAL_ESTIMATE":
            _tax_line = (f"💰 올해 실현 양도차익(내부 추정) ₩{_rg['known_gain_krw']:,.0f} · "
                         f"과세표준 ₩{_rg['taxable_krw']:,.0f} (예상세 ₩{_rg['tax_krw']:,.0f}) · "
                         f"공제 잔여 ₩{_rg['remaining_deduction']:,.0f} "
                         f"— 수수료 등으로 증권사 자료와 차이 가능")
        elif _st == "UNAVAILABLE":
            _tax_line = ("💰 올해 실현 양도차익 — 매도대금 기록 결손으로 **추정 불가** · "
                         "증권사 양도소득 자료 확인")
        else:  # PARTIAL
            _cov = _rg.get("coverage_ratio")
            _cov_s = f"{_cov*100:.1f}%" if _cov is not None else "?"
            _aff = ", ".join(_rg.get("affected_tickers", ())) or "일부"
            _tax_line = (f"💰 올해 실현 양도차익 — 확실분 ₩{_rg['known_gain_krw']:,.0f} / "
                         f"원가0 가정 상한형 ₩{_rg['upper_gain_krw']:,.0f} (계산범위 {_cov_s}) "
                         f"⚠️ {_aff} 취득원가 미확인 — 상한형은 실제보다 높을 수 있음, "
                         f"정확치는 증권사 양도소득 자료")
        _ctx_lines = [
            _tax_line,
            f"💱 USD/KRW {_usdkrw} — {_fx_icon} {_fx_label}",
        ]
        # SELL 지시 항목별 예상 실현손익 (전량 기준 — 부분 매도 시 비례)
        _sell_tickers = [it.get("ticker") for it in action_items
                         if it.get("action") == "SELL"
                         and it.get("ticker") not in ("ALL", "방어자산", "수익권자산", "SEMI")]
        if _sell_tickers:
            _pnl_parts = []
            # Phase E 불변식2: portfolio_daily_state MAX(date) → 권위 스냅샷 daily_rows
            from database import load_authoritative_portfolio_snapshot as _lap
            _auth_rows = {r["ticker"]: r for r in _lap().get("daily_rows", [])}
            for _t in _sell_tickers:
                _r = _auth_rows.get(_t)
                if _r and _r.get("pnl_usd") is not None:
                    # \$ 이스케이프 — SELL 2건 이상이면 $ 쌍이 LaTeX 로 깨짐
                    _pnl_parts.append(
                        f"{_t} \\${_r['pnl_usd']:+,.0f} ({(_r.get('pnl_pct') or 0):+.1f}%)")
            if _pnl_parts:
                _ctx_lines.append("🧾 SELL 예상 실현손익(전량 기준): "
                                  + " / ".join(_pnl_parts))
        if date.today().month == 12:
            _ctx_lines.append("⚠️ 12월 매도 — 연말 TLH 패널(§2-C #5)과 교차 확인 · "
                              "과세연도 귀속은 결제일(T+2) 기준 — 12/26경 이후 "
                              "체결분은 익년 귀속 가능 (실질 마감 = 마지막 결제 가능일)")
        # R3/R6 (2026-07-05): 실사용 정직화 — 결제 지연 + gross 한계 명시
        _ctx_lines.append("⏱️ 매도 대금 T+2 결제 — '즉시 재투입' 지시는 결제일 기준 집행")
        _ctx_lines.append("ℹ️ 손익·세금은 체결가 기준(gross) — 수수료·배당 원천징수 미반영")
        st.caption("  \n".join(_ctx_lines))
    except Exception as _txe:
        st.caption(f"세금·환율 컨텍스트 계산 불가: {_txe}")

    for i, item in enumerate(action_items):
        action  = item.get("action", "")
        ticker  = item.get("ticker", "")
        reason  = item.get("reason", "")
        t_pct   = item.get("target_pct")
        c_pct   = item.get("current_pct")
        weapon  = item.get("weapon", "")
        execution = item.get("execution") or {}
        execution_state = execution.get("state", "INFO")

        icon = {"BUY": "🟢", "SELL": "🔴", "WATCH": "🟡", "HOLD": "⚪"}.get(action, "")
        label_str = f"{icon} **[{action}] {ticker}**"
        if c_pct is not None and t_pct is not None:
            label_str += f"  {c_pct:.1f}% → {t_pct:.1f}%"
        if weapon:
            label_str += f"  (무기: {weapon})"

        col1, col2 = st.columns([7, 1])
        with col1:
            st.markdown(f"{label_str}  \n{reason}")
            if execution_state == "NEEDS_FUNDING_SOURCE":
                _req = execution.get("required_usd")
                _cash = execution.get("cash_available_usd")
                _new = execution.get("new_cash_to_target_usd")
                _req_s = f"${_req:,.0f}" if _req is not None else "미확인"
                _cash_s = f"${_cash:,.0f}" if _cash is not None else "미확인"
                _new_s = f"${_new:,.0f}" if _new is not None else "미확인"
                st.warning(
                    f"💳 집행 보류 — 필요 약 {_req_s} / 현금 {_cash_s}. "
                    f"신규 적립만 사용하면 약 {_new_s}, 또는 짝매도·다음 적립 "
                    "대기 중 자금 출처를 지정해야 합니다.")
            elif execution_state in ("BLOCKED_DATA", "BLOCKED_NEW_BUY",
                                     "BLOCKED_SNAPSHOT", "BLOCKED_POLICY_AUTHORITY",
                                     "BLOCKED_POLICY_ENGINE"):
                st.error(f"🚫 집행 차단 — {execution.get('reason', '확인 필요')}")
            elif execution_state in ("READY_CASH", "READY_SELL"):
                st.caption(f"✅ 집행 준비 가능 — {execution.get('reason', '')}")
            elif action in ("BUY", "SELL") and execution_state == "REVIEW_REQUIRED":
                st.warning(f"⚠️ 수동 확인 필요 — {execution.get('reason', '')}")
        with col2:
            # BUY/SELL은 매매 달력 연동, WATCH/HOLD는 확인 체크만
            if action in ("BUY", "SELL") and ticker not in ("ALL", "수익권자산", "방어자산", "SEMI"):
                key = f"action_check_{i}"
                if key not in st.session_state:
                    st.session_state[key] = False
                _exec_ready = bool(execution.get("executable"))
                checked = st.checkbox(
                    "준비", key=key, disabled=not _exec_ready,
                    help=None if _exec_ready else
                    "데이터·보유·자금 출처 확인 전에는 매매 달력으로 넘길 수 없습니다.")
                if checked:
                    # gear 키워드 포함해서 session_state에 예약만 해둠
                    gear_keyword = ""
                    if "선발대" in reason:
                        gear_keyword = " [scout]"
                    elif "본대 1차" in reason:
                        gear_keyword = " [main_qqq]"
                    elif "본대 2차" in reason:
                        gear_keyword = " [main_qld]"
                    # 매매 달력 pre-fill 세팅
                    st.session_state["trade_prefill"] = {
                        "ticker":       ticker,
                        "action":       action,
                        "regime_label": label,
                        "vix":          f"{vix:.2f}" if vix else "N/A",
                        "qqq_mdd":      f"{qqq_mdd*100:.1f}%" if qqq_mdd else "N/A",
                        "gear_memo":    reason + gear_keyword,  # ← 달력에서 저장할 memo
                    }
                    st.warning("📝 매매 달력에서 실제 매수/매도를 기록해야 완료됩니다")
                    st.page_link("pages/04_trades.py", label="📅 매매 달력으로 이동 →")
            else:
                # WATCH/HOLD는 단순 확인 체크
                key = f"action_check_{i}"
                if key not in st.session_state:
                    st.session_state[key] = False
                checked = st.checkbox("확인", key=key)
                if checked and not st.session_state.get(f"action_logged_{i}"):
                    save_action_log(today_str, f"{action} {ticker}", executed=1, memo=reason)
                    st.session_state[f"action_logged_{i}"] = True
                    st.success("✅ 확인 완료")

    st.markdown("---")

    # 💰 적립 지시서 (70/30) — 매매 지시서 바로 아래
    try:
        _render_accumulation_panel(regime)
    except Exception as _ace:
        st.error(f"적립 지시서 패널 오류: {_ace}")
    st.markdown("---")

    st.markdown("### 🛰️ 4분면 매크로 좌표 (현재 시점)")
    try:
        render_quadrant_panel(period_label="현재 (Latest)")
    except Exception as _qe:
        st.error(f"4분면 패널 오류: {_qe}")

    # ── Phase 18-③: 경기 사이클 국면 (NH 프레임 — 정보성, 매매 연결 ❌) ──
    # 4분면(성장×인플레)과 사이클 위상(시간축)은 다른 절단면 —
    # 둘의 불일치 자체가 전환 초입/바닥 통과 경보 신호.
    try:
        from analyzers.cycle_phase import classify_cycle_phase, check_quadrant_mismatch
        _cyc = classify_cycle_phase()
        _cyc_icon = {"성장": "🟢", "회복": "🔵", "둔화": "🟠",
                     "침체": "🔴", "혼조": "⚪"}.get(_cyc["phase"], "⚪")
        st.markdown(f"**🔄 경기 사이클 국면 (참고):** {_cyc_icon} {_cyc['label']}")
        st.caption(f"{_cyc['note']} · 선행=서베이/금리구조, 동행=생산·판매·가동률, "
                   f"후행=임금·고용 (월간 3M 추세 다수결) · 매매 격발 미연결")
        _cyc_mm = check_quadrant_mismatch(_cyc["phase_en"])
        if _cyc_mm:
            st.warning(_cyc_mm)
    except Exception as _cyc_e:
        st.caption(f"🔄 사이클 국면 판정 불가: {_cyc_e}")
    st.markdown("---")

    # ══════════════════════════════════════════════
    # 📂 그룹 2 — 행동 & 격발 (격발 현황판 · 딥바이 게이지)
    # ══════════════════════════════════════════════

    col_trigger, col_gauge = st.columns([1, 1])

    with col_trigger:
        st.subheader("📍 격발 단계 현황판")

        mdd_pct = qqq_mdd * 100 if qqq_mdd is not None else 0

        # Phase 19-⑤a — 3년 고점 기준 MDD 병기 (52주 기준점 착시 보조)
        try:
            with get_connection() as _c3:
                _r3 = _c3.execute(
                    "SELECT value FROM market_indicators WHERE keyword='QQQ_MDD_3Y' "
                    "AND date<=? ORDER BY date DESC LIMIT 1",
                    (kst_today().isoformat(),)).fetchone()
            if _r3 and qqq_mdd is not None:
                _mdd3y = _r3[0]
                _gap3y = abs(_mdd3y - mdd_pct)
                _cap3y = (f"MDD 기준 비교: 52주 {mdd_pct:+.1f}% / "
                          f"3년 고점 {_mdd3y:+.1f}%")
                if _gap3y >= 5.0:
                    _cap3y += " — ⚠️ 52주 기준점 하락 착시 주의 (장기 약세장형)"
                st.caption(_cap3y)
        except Exception:
            pass

        # SMA 안착 상태
        sma_status = regime.get("qqq_sma20_status", "데이터 없음")
        consec     = regime.get("qqq_sma20_days", 0)

        def _stage_row(icon, name, detail, done):
            check = "✅" if done else "⏳"
            return f"{check} **{icon} {name}** — {detail}"

        # 1단계
        stage1_done = qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level1"]
        st.markdown(_stage_row("🟡", "1단계 (-10%)",
                                f"QQQ MDD {mdd_pct:.1f}%", stage1_done))

        # -15% 경보
        alert_done = qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level_alert"]
        st.markdown(_stage_row("🟠", "경보 (-15%)",
                                "위기 알파 모니터링 전용", alert_done))

        # 1차 격발 조건 (20일선 3일 안착)
        sma20_done = consec >= 3
        st.markdown(_stage_row("🔵", "1차 격발 장전 (20일선 3일 안착)",
                                f"현재 {consec}/3일 — {sma_status}", sma20_done))

        # PHASE30-T2 — 거래량 확인 캡션 (정보성, 격발 무연결 — 실패 시 생략)
        try:
            with get_connection() as _cv:
                _rz = _cv.execute(
                    "SELECT value, date FROM market_indicators "
                    "WHERE keyword='QQQ_VOL_Z' AND date<=? ORDER BY date DESC LIMIT 1",
                    (kst_today().isoformat(),),
                ).fetchone()
            if _rz and _rz[0] is not None:
                from analyzers.volume_confirm import volume_z_verdict
                _vd = volume_z_verdict(_rz[0])
                if _vd:
                    # v2026.07.19 정정 — 해석은 20일선 문맥과 결합 (방향 중립화):
                    # 안착 진행/완료 중 급증만 '돌파 신뢰 보조'. 하회 중 급증은
                    # 매도 압력 쪽 신호(첫 실전 출력에서 오표시 적발).
                    # 계층 판정은 verdict 아이콘 재사용 — config 임계 중복 금지.
                    if _vd[0] == "🟢":
                        _ctx = ("돌파 신뢰 보조" if consec >= 1
                                else "하회 중 급증 — 매도 압력일 수 있음")
                    elif _vd[0] == "🟡":
                        _ctx = ("가짜 돌파 주의" if consec >= 1
                                else "관망 거래량")
                    else:
                        _ctx = "특이 없음"
                    st.caption(
                        f"🔎 거래량 확인(정보성): robust z {_rz[0]:+.2f} — "
                        f"{_vd[0]} {_vd[1]} · {_ctx} · 격발 판정과 무관 "
                        f"(승격은 백테 관문 후, PHASE30 설계서)")
        except Exception:
            pass

        # 2차 격발 조건 (60일선 돌파 안정 + VIX < 30)
        sma60_status = regime.get("qqq_sma60_status", "데이터 없음")
        vix_val = regime.get("vix")
        vix_ok = vix_val is not None and vix_val < 30
        sma60_done = ("추세 유지" in sma60_status) and vix_ok
    
        # VIX 상태 문구 생성
        vix_icon = "✅" if vix_ok else "❌"
        vix_display = (
            f"{vix_icon} VIX {vix_val:.1f}(<30)"
            if vix_val is not None else "❌ VIX N/A(<30)"
        )
    
        st.markdown(_stage_row("🟣", "2차 격발 장전 (60일선 안정 + VIX < 30)",
                                f"상태: {sma60_status} | {vix_display}", sma60_done))


        # 2단계
        stage2_done = qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level2"]
        st.markdown(_stage_row("🔴", "2단계 (-20%)",
                                "방어자산 수확 + 본대", stage2_done))

        # 3단계
        stage3_done = qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level3"]
        st.markdown(_stage_row("☠️", "3단계 (-30%)",
                                "SGOV 전량 투하", stage3_done))

        # 극단 공포
        ef = extreme_fear
        fg_val = regime.get("fear_greed")
        ef_vix_text = f"{vix:.1f}" if vix is not None else "N/A"
        ef_conds = " / ".join([
            f"F&G:{f'{fg_val:.0f}' if fg_val else 'N/A'} {'✅' if ef['conditions'].get('F&G≤20') else '❌(≤20 필요)'}",
            f"BB:{'✅' if ef['conditions'].get('BB≤-30%') else '❌(≤-30% 필요)'}",
            f"VIX:{'✅' if ef['conditions'].get('VIX≥30') else f'❌({ef_vix_text}, ≥30 필요)'}",
        ])
        st.markdown(f"{'✅' if ef['active'] else '⏳'} **⚡ 극단공포 합류 예외** — {ef_conds}")

    with col_gauge:
        st.subheader("📊 딥바이 게이지")

        if qqq_mdd is not None:
            levels = [
                ("1단계", MDD_LEVELS["level1"],    "#ffc107"),
                ("경보",  MDD_LEVELS["level_alert"],"#fd7e14"),
                ("2단계", MDD_LEVELS["level2"],    "#dc3545"),
                ("3단계", MDD_LEVELS["level3"],    "#6f1020"),
            ]
            for lv_name, lv_val, lv_color in levels:
                remain = qqq_mdd - lv_val   # 양수면 아직 미달
                filled = min(1.0, max(0.0, 1 - remain / abs(lv_val)))

                if qqq_mdd <= lv_val:
                    bar_label = f"✅ {lv_name} ({lv_val*100:.0f}%) 돌파"
                    filled = 1.0
                else:
                    bar_label = f"⏳ {lv_name} ({lv_val*100:.0f}%) — {remain*100:.1f}%p 남음"

                st.markdown(f"<small>{bar_label}</small>", unsafe_allow_html=True)
                st.progress(filled)
        else:
            st.info("QQQ MDD 데이터 없음")

    st.markdown("---")

    # ══════════════════════════════════════════════
    # ⑥ 위기 알파 현황 (v4.0 신설)
    # ══════════════════════════════════════════════

    st.subheader("🛡️ 위기 알파 현황")
    st.caption("방어 자산의 1M/3M 수익률 — -15% 이후 매도 타이밍 판단용")

    DEFENSE_ASSETS = list(CRISIS_ALPHA["tickers"])

    try:
        con = get_connection()
        cur = con.execute(f"""
            SELECT ticker, ret_1m, ret_3m, mdd_52w
            FROM portfolio_etf
            WHERE ticker IN ({','.join('?'*len(DEFENSE_ASSETS))})
            AND date = (SELECT MAX(date) FROM portfolio_etf WHERE date<=?)
            AND (price_asof IS NULL OR price_asof<=?)
        """, (*DEFENSE_ASSETS, kst_today().isoformat(), kst_today().isoformat()))
        alpha_rows = {r[0]: r for r in cur.fetchall()}
        con.close()

        cols_alpha = st.columns(len(DEFENSE_ASSETS))
        for i, ticker in enumerate(DEFENSE_ASSETS):
            with cols_alpha[i]:
                if ticker in alpha_rows:
                    _, r1m, r3m, mdd = alpha_rows[ticker]
                    r1m_f = r1m if r1m is not None else 0
                    r3m_f = r3m if r3m is not None else 0
                    color1 = "#1D9E75" if r1m_f > 0 else "#D85A30"
                    color3 = "#1D9E75" if r3m_f > 0 else "#D85A30"
                    ready = "✅ 수확 가능" if r1m_f > 0 else "❌ 수익권 아님"
                    st.markdown(f"""
                    <div style="background:#f8f9fa; padding:12px; border-radius:8px; text-align:center;">
                        <div style="font-size:13px; font-weight:600">{ticker}</div>
                        <div style="color:{color1}; font-size:13px">1M {r1m_f:+.1f}%</div>
                        <div style="color:{color3}; font-size:12px">3M {r3m_f:+.1f}%</div>
                        <div style="font-size:11px; margin-top:4px">{ready}</div>
                    </div>
                    """, unsafe_allow_html=True)
                else:
                    st.markdown(f"**{ticker}**: 데이터 없음")
    except Exception as e:
        st.error(f"위기 알파 로드 실패: {e}")

    st.markdown("---")

    # ══════════════════════════════════════════════
    # ⑦ 딥바이 탄약 현황 + ⑧ 히스테리시스 요약
    # ══════════════════════════════════════════════

    col_ammo, col_hyst = st.columns([1, 1])

    with col_ammo:
        st.subheader("💣 딥바이 탄약")
        try:
            con = get_connection()
            # Phase E 불변식2: portfolio_holdings MAX(date) → 권위 스냅샷 holdings
            from database import load_authoritative_portfolio_snapshot as _lap
            _hold = _lap().get("holdings") or {}
            ammo_tickers = list(dict.fromkeys([*CRISIS_ALPHA["tickers"], "SGOV"]))
            ammo = {t: _hold[t] for t in ammo_tickers if t in _hold}

            # SGOV 통합 풀 = SGOV 수량 + 달러 현금(CASH) 잔고
            cur2 = con.execute("""
                SELECT ticker,
                    SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END) AS net_qty
                FROM trades WHERE ticker IN ('SGOV','CASH')
                GROUP BY ticker
            """)
            cash_rows = {r[0]: float(r[1] or 0) for r in cur2.fetchall()}
            price_row = con.execute("""
                SELECT price FROM portfolio_etf
                WHERE ticker='SGOV' AND price IS NOT NULL
                  AND date<=? AND (price_asof IS NULL OR price_asof<=?)
                ORDER BY date DESC LIMIT 1
            """, (kst_today().isoformat(), kst_today().isoformat())).fetchone()
            con.close()

            sgov_qty  = cash_rows.get("SGOV", 0)
            cash_usd  = cash_rows.get("CASH", 0)
            sgov_price = float(price_row[0]) if price_row else None
            total_pool_usd = (
                sgov_qty * sgov_price + cash_usd if sgov_price is not None else None
            )

            production_cfg = {
                str(item["ticker"]): item for item in PORTFOLIO_TICKERS
            }
            role_labels = {"EDV": "듀레이션", "KMLM": "추세", "CTA": "추세 분산"}
            ammo_cfg = {}
            for ticker in CRISIS_ALPHA["tickers"]:
                item = production_cfg.get(ticker) or {}
                ammo_cfg[ticker] = {
                    "target": float(item.get("weight") or 0) * 100,
                    "max": (
                        float(item["max"]) * 100 if item.get("max") is not None else None
                    ),
                    "role": role_labels.get(ticker, item.get("label_kr") or "방어 자산"),
                }
            ammo_cfg["SGOV"] = {"target": 0.0, "max": None, "role": "파킹 실탄"}
            for ticker, cfg in ammo_cfg.items():
                pct = ammo.get(ticker, 0)
                max_text = f" / Max {cfg['max']:g}%" if cfg["max"] is not None else ""
                st.markdown(
                    f"**{ticker}** ({cfg['role']}): "
                    f"`{pct:.1f}%` / 목표 {cfg['target']:g}%{max_text}"
                )
            # SGOV 통합 풀 합계 표시 ($ 이스케이프 — markdown 이 $...$ 쌍을
            # LaTeX 수식으로 해석해 "SGOV 0 + 달러현금 0+달러현금640" 깨짐 수정)
            if total_pool_usd is None:
                st.warning("SGOV 최신 가격이 없어 통합 풀 금액 계산을 보류합니다.")
            else:
                st.markdown(
                    f"💵 **SGOV 통합 풀**: SGOV \\${sgov_qty * sgov_price:,.0f} "
                    f"+ 달러현금 \\${cash_usd:,.0f} = **\\${total_pool_usd:,.0f}**"
                )
        except Exception as e:
            st.error(f"탄약 로드 실패: {e}")

    with col_hyst:
        st.subheader("⚠️ 히스테리시스 경보")
        active_list   = [k for k, v in hysteresis.items() if v == "ACTIVE"]
        inactive_list = [k for k, v in hysteresis.items() if v == "INACTIVE"]

        # 현재 수치 매핑 (regime + indicators 통합)
        # indicators가 아직 정의 안 됐을 수 있으므로 DB 직접 조회
        _extra = {row[0]: row[1] for row in load_latest("market_indicators")}

        value_map = {
            "VIX":               regime.get("vix"),
            "MOVE":              regime.get("move"),
            "SKEW":              regime.get("skew") or _extra.get("SKEW"),
            "HY_SPREAD":         regime.get("hy_spread"),
            "SAHM_RULE":         regime.get("sahm"),
            "COPPER_GOLD_RATIO": _extra.get("COPPER_GOLD_RATIO"),
            "UMCSENT":           _extra.get("UMCSENT"),
            "TNX":               regime.get("tnx"),
            "T5YIE":             _extra.get("T5YIE"),
            "USDKRW_ZSCORE":     regime.get("usdkrw_zscore"),
            "PC_EQUITY":         regime.get("pc_equity"),
            "STLFSI4":           _extra.get("STLFSI4"),
            "ICSA":              _extra.get("ICSA"),
        }

        def _fmt_hyst(k):
            v = value_map.get(k)
            if v is None:
                return k
            try:
                fv = float(v)
                # ③b: 소액(구리/금 비율 0.0015 등)이 0.00 으로 가려지지 않게 적응 자릿수
                spec = ".4f" if 0 < abs(fv) < 1 else ".2f"
                return f"{k}({format(fv, spec)})"
            except Exception:
                return k

        if active_list:
            active_str = " · ".join(_fmt_hyst(k) for k in active_list)
            st.markdown(f"🔴 **ACTIVE ({len(active_list)}개):** {active_str}")
        else:
            st.markdown("🟢 **ACTIVE: 없음**")

        if inactive_list:
            inactive_str = " · ".join(_fmt_hyst(k) for k in inactive_list)
            st.markdown(
                f"<small>🟢 정상: {inactive_str}</small>",
                unsafe_allow_html=True
            )

    st.markdown("---")

    # ══════════════════════════════════════════════
    # ⑨ 다음 행동까지 남은 조건
    # ══════════════════════════════════════════════

    st.subheader("🎯 다음 행동까지 남은 조건")

    conditions = []

    # 1차 격발 (20일선 안착)
    sma20_ok = consec >= 3
    conditions.append(
        f"{'✅' if sma20_ok else '❌'} [1차 장전] 20일선 3일 안착 "
        f"(현재 {consec}/3일)"
    )

    # 2차 격발 (60일선 돌파 + VIX < 30)
    sma60_status = regime.get("qqq_sma60_status", "데이터 없음")
    vix_val = regime.get("vix")
    vix_ok = vix_val is not None and vix_val < 30
    sma60_ok = ("추세 유지" in sma60_status) and vix_ok
    vix_condition_text = f"{vix_val:.1f}" if vix_val is not None else "N/A"

    conditions.append(
        f"{'✅' if sma60_ok else '❌'} [2차 장전] 60일선 안정 + VIX < 30 "
        f"(상태: {sma60_status} | VIX: {vix_condition_text})"
    )

    # VIX caution 이하
    vix_ok = vix is not None and vix < 25
    conditions.append(
        f"{'✅' if vix_ok else '❌'} VIX 순항 기준(25) 이하 "
        f"(현재 {f'{vix:.1f}' if vix else 'N/A'})"
    )

    # 거시 green
    macro_ok = macro_light in ("green",)
    conditions.append(
        f"{'✅' if macro_ok else '❌'} 거시 신호등 Green "
        f"(현재 {macro_light.upper()})"
    )

    for c in conditions:
        st.markdown(f"└ {c}")

    st.markdown("---")

    # ══════════════════════════════════════════════
    # ⑩ SEMI 신호 현황 (v4.0 신설)
    # ══════════════════════════════════════════════

    st.subheader("⚡ 준 숏 SEMI 신호")

    semi_rows = [
        ("신호1", "VIX>40 + QQQ 60일선↓ → KMLM Max20%", semi["signal1"]),
        ("신호2", "샴룰≥0.5 → GDE+KMLM Max25%",          semi["signal2"]),
        ("신호3", "MOVE≥130 + HY≥5% → RSSB축소+EDV Max20%", semi["signal3"]),
    ]

    semi_cols = st.columns(3)
    for i, (name, desc, active) in enumerate(semi_rows):
        with semi_cols[i]:
            bg_s = "#f8d7da" if active else "#d4edda"
            icon_s = "🔴 발동" if active else "🟢 미발동"
            st.markdown(f"""
            <div style="background:{bg_s}; padding:10px; border-radius:8px; text-align:center;">
                <div style="font-size:12px; font-weight:600">{name}</div>
                <div style="font-size:11px; margin:4px 0">{desc}</div>
                <div style="font-size:13px">{icon_s}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("---")

    # ══════════════════════════════════════════════
    # ⑪ 역VIX 트리거 + ⑫ QLD 컷로스 + ⑫-2 SKEW 감속 장치
    # ══════════════════════════════════════════════

    col_rvix, col_cut, col_skew = st.columns([1, 1, 1])

    with col_rvix:
        st.subheader("🔥 역VIX 트리거")
        rv = reverse_vix
        if rv["active"]:
            st.error(rv["label"])
        else:
            st.success(rv["label"])

    with col_cut:
        st.subheader("✂️ QLD 컷로스")
        cl = cutloss
        if cl["status"] == "cutloss_2":
            st.error(cl["label"])
        elif cl["status"] in {"cutloss_1", "unknown"}:
            st.warning(cl["label"])
        else:
            st.success(cl["label"])

    with col_skew:
        st.subheader("🐢 SKEW 감속")
        sb = skew_brake
        if sb.get("active"):
            st.warning(sb["label"])
        elif sb.get("override"):
            st.info(sb["label"])
        else:
            st.success(sb["label"])

    # ── Phase 19-②: 실질 위험노출 상세 (모델 가정 — 격발 룰 미연결) ──
    with st.expander("⚖️ 실질 위험노출 (모델 가정 — 정적 팩터)", expanded=False):
        try:
            from analyzers.exposure import compute_exposure as _ce, \
                fleet_volatility_63d as _fv
            _exp2 = _ce()
            if _exp2.get("available"):
                _ec = st.columns(4)
                _ec[0].metric("실질 주식 β", f"{_exp2['equity_beta']:.2f}")
                _ec[1].metric("총노출 (gross)", f"{_exp2['gross']:.2f}x")
                _ec[2].metric("듀레이션 기여", f"{_exp2['duration_yr']:.1f}yr")
                _ec[3].metric("현금성 탄약", f"{_exp2['cash_pct']:.1f}%")
                _ec2 = st.columns(4)
                _ec2[0].metric("금 노출", f"{_exp2['gold_pct']:.1f}%")
                _ec2[1].metric("추세추종 노출", f"{_exp2['trend_pct']:.1f}%")
                _vol63 = _fv()
                _ec2[2].metric("63d 변동성(연율)",
                               f"{_vol63:.1f}%" if _vol63 is not None else "축적 중")
                _ec2[3].metric("기준일", _exp2.get("asof") or "—")
                # Phase 20-③ — 설계 vs 실현 노출 (동적화)
                from analyzers.exposure import (
                    realized_beta_63d as _rb63, defensive_role_drift as _drd,
                )
                _rb = _rb63()
                if _rb.get("available"):
                    _bdiff = _rb["beta"] - _exp2["equity_beta"]
                    _bcap = (f"실현 β(63d): **{_rb['beta']:.2f}** — "
                             f"설계 {_exp2['equity_beta']:.2f} 대비 {_bdiff:+.2f}")
                    if abs(_bdiff) >= 0.3:
                        _bcap += " · ⚠️ 설계와 괴리 큼"
                    st.caption(_bcap)
                else:
                    st.caption(f"실현 β(63d): 축적 중 ({_rb.get('n_days', 0)}/63일)")
                for _dd in _drd():
                    if _dd["drift"]:
                        st.caption(f"⚠️ **{_dd['ticker']} 역할 이탈** — 최근 63d "
                                   f"SPY 상관 {_dd['corr']:+.2f} (설계: 비상관 방어)")
                if _exp2.get("unknown_tickers"):
                    st.caption("β1.0 보수 폴백(미등록 위성): "
                               + ", ".join(_exp2["unknown_tickers"]))
                _cash_note = (f" · 탄약 = SGOV + 달러현금 ${_exp2['cash_usd']:,.0f}"
                              if _exp2.get("cash_usd") is not None else "")
                st.caption("※ config.EXPOSURE_FACTORS 정적 추정 — 격발 룰 미연결. "
                           "명목 비중이 아니라 '지금 실제로 얼마나 공격적인가'를 본다."
                           + _cash_note)
                # ── P29-K4: 평시 탄약 하한 (정보성 — 전시/기어 중 침묵) ──
                try:
                    from analyzers.exposure import ammo_floor_verdict as _afv
                    _af = _afv(_exp2["cash_pct"], qqq_mdd, gear_state)
                    if _af and _af["warn"]:
                        st.warning(_af["msg"])
                except Exception:
                    pass
            else:
                st.caption(f"노출 계산 불가: {_exp2.get('reason', '')}")
        except Exception as _ee:
            st.caption(f"노출 패널 오류: {_ee}")
    st.markdown("---")

    # ── 리스크 패널 발동 판정 → 발동된 것만 expander 밖에 경고 노출 ──
    _risk_alerts = []
    if (factor_rot or {}).get("switch_needed"):
        _risk_alerts.append(("💎 팩터 순환", factor_rot.get("label", "")))
    if (hourglass or {}).get("active"):
        _risk_alerts.append(("⏳ 모래시계", hourglass.get("label", "")))
    if (whipsaw or {}).get("active") or (whipsaw or {}).get("just_triggered"):
        _risk_alerts.append(("🛑 휩소 필터", whipsaw.get("label", "")))
    _mb_band = (move_band or {}).get("band", "stable")
    if _mb_band in ("caution", "trigger", "trigger_hold", "extreme") and not (move_band or {}).get("release"):
        _risk_alerts.append(("📈 MOVE 밴드", move_band.get("label", "")))
    if (inflation_special or {}).get("stage", "off") != "off":
        _risk_alerts.append(("🔥 인플레 특수", inflation_special.get("label", "")))
    if (bubble_layer1 or {}).get("tier") in ("주의", "위험", "거품정점"):
        _risk_alerts.append(("🫧 거품 Z", bubble_layer1.get("label", "")))
    if (tlh or {}).get("active"):
        _risk_alerts.append(("💰 상시 TLH", tlh.get("label", "")))
    if (crisis_alpha or {}).get("stage", "peace") != "peace":
        _risk_alerts.append(("🛡️ 위기 알파", crisis_alpha.get("label", "")))
    if (ammo_snap or {}).get("active") or (ammo_snap or {}).get("just_created"):
        _risk_alerts.append(("📸 Yellow 스냅샷", ammo_snap.get("label", "")))

    if _risk_alerts:
        st.markdown(f"#### ⚠️ 발동 중인 리스크 신호 ({len(_risk_alerts)}건)")
        for _nm, _lb in _risk_alerts:
            st.warning(f"**{_nm}** — {_lb}")

    _exp_title = (
        f"🛡️ 리스크 감시 상세 (12개" +
        (f" · ⚠️ {len(_risk_alerts)}건 발동)" if _risk_alerts else " · 전부 평시)")
    )
    with st.expander(_exp_title, expanded=False):
        # ── 팩터 순환 기동 (§2-H) 패널 ──
        st.subheader("💎 팩터 순환 기동 (AVUV ↔ QUAL)")
        col_fr_badge, col_fr_detail = st.columns([1, 2])
        with col_fr_badge:
            fr = factor_rot
            if fr.get("switch_needed"):
                if fr.get("override"):
                    st.error(fr["label"])
                else:
                    st.warning(fr["label"])
            elif fr.get("war_block"):
                st.info(fr["label"])
            elif fr.get("gray_zone"):
                st.info(fr["label"])
            else:
                st.success(fr["label"])
        with col_fr_detail:
            hy_val    = fr.get("hy")
            hy_txt    = f"{hy_val:.2f}%" if hy_val is not None else "N/A"
            avuv_3m   = fr.get("avuv_3m")
            avuv_6m   = fr.get("avuv_6m")
            spy_3m    = fr.get("spy_3m")
            spy_6m    = fr.get("spy_6m")
            rsp_3m    = fr.get("rsp_3m")
            hold_rem  = fr.get("hold_remaining_days")
            st.caption(
                f"현재 포지션: **{fr.get('current_position', 'AVUV')}** "
                + (f"(목표: **{fr.get('target_position')}**) " if fr.get('switch_needed') else "")
                + f"| HY {hy_txt} "
                + (f"| 최소 유지 잔여 {hold_rem}일 " if hold_rem else "")
            )
            if all(x is not None for x in [avuv_3m, avuv_6m, spy_3m, spy_6m]):
                st.caption(
                    f"AVUV 3M {avuv_3m:.2f}% vs SPY {spy_3m:.2f}% / "
                    f"AVUV 6M {avuv_6m:.2f}% vs SPY {spy_6m:.2f}% / "
                    f"RSP 3M {rsp_3m:.2f}%" if rsp_3m is not None else
                    f"AVUV 3M {avuv_3m:.2f}% vs SPY {spy_3m:.2f}% / AVUV 6M {avuv_6m:.2f}% vs SPY {spy_6m:.2f}%"
                )
            if fr.get("reason"):
                st.caption(fr["reason"])

        # ── 모래시계 규칙 (§4-A) 패널 ──
        st.subheader("⏳ 모래시계 규칙")
        col_hg_badge, col_hg_detail = st.columns([1, 2])
        with col_hg_badge:
            hg = hourglass
            if hg.get("emergency_release"):
                st.error(hg["label"])
            elif hg.get("release"):
                st.success(hg["label"])
            elif hg.get("active"):
                st.warning(hg["label"])
            else:
                # 관찰 단계 (일부 조건 충족) vs 완전 미발동
                if hg.get("consec_below_days", 0) > 0:
                    st.info(hg["label"])
                else:
                    st.success(hg["label"])
        with col_hg_detail:
            consec = hg.get("consec_below_days", 0)
            req    = hg.get("required_days", 126)
            cur_qld  = hg.get("current_qld", 0)
            cur_rssy = hg.get("current_rssy", 0)
            tgt_qld  = hg.get("target_qld_pct", 15)
            tgt_rssy = hg.get("target_rssy_pct", 15)
            # 진행률 바
            progress_pct = min(1.0, consec / req) if req > 0 else 0.0
            st.caption(
                f"SMA200 하향 연속: **{consec}** / {req}일 (6개월 경과 시 발동) | "
                f"QLD {cur_qld:.1f}% (목표 {tgt_qld:.0f}%) / "
                f"RSSY {cur_rssy:.1f}% (목표 {tgt_rssy:.0f}%)"
            )
            try:
                st.progress(progress_pct)
            except Exception:
                pass
            if hg.get("reason"):
                st.caption(hg["reason"])

        # ── 휩소 방지 필터 (§3-B) 패널 ──
        st.subheader("🛑 휩소 방지 필터")
        col_ws_badge, col_ws_detail = st.columns([1, 2])
        with col_ws_badge:
            ws = whipsaw
            if ws.get("override"):
                st.error(ws["label"])
            elif ws.get("just_triggered"):
                st.error(ws["label"])
            elif ws.get("just_released"):
                st.success(ws["label"])
            elif ws.get("active"):
                st.warning(ws["label"])
            else:
                st.success(ws["label"])
        with col_ws_detail:
            vix_val   = ws.get("vix")
            sma_days  = ws.get("sma20_days", 0)
            gear_val  = ws.get("gear_state", "standby")
            vix_txt   = f"{vix_val:.1f}" if vix_val is not None else "N/A"
            st.caption(
                f"VIX: **{vix_txt}** (발동 ≥35 / 해제 <35) | "
                f"QQQ 20일선 안착: **{sma_days}일** (해제 ≥3일) | "
                f"기어: **{gear_val}**"
            )
            # 진행률: 해제까지의 달성 정도 (발동 중일 때만 표시)
            if ws.get("active"):
                vix_ok  = (vix_val is not None and vix_val < 35)
                sma_ok  = (sma_days >= 3)
                progress_pct = (int(vix_ok) + int(sma_ok)) / 2.0
                try:
                    st.progress(progress_pct)
                except Exception:
                    pass
                st.caption(
                    f"해제 조건: VIX<35 {'✅' if vix_ok else '❌'} / "
                    f"20일선 ≥3일 {'✅' if sma_ok else '❌'}"
                )
            if ws.get("reason"):
                st.caption(ws["reason"])

        # ── MOVE 밴드 (§4-1) 패널 ──
        st.subheader("📈 MOVE 밴드 (채권 시장 발작)")
        col_mb_badge, col_mb_detail = st.columns([1, 2])
        with col_mb_badge:
            mb = move_band
            band = mb.get("band", "stable")
            if mb.get("release"):
                st.success(mb["label"])
            elif band == "extreme":
                if mb.get("active"):
                    st.error(mb["label"])
                else:
                    st.warning(mb["label"])
            elif band == "trigger":
                st.error(mb["label"])
            elif band in ("caution", "trigger_hold"):
                st.warning(mb["label"])
            else:
                st.success(mb["label"])
        with col_mb_detail:
            move_val = mb.get("move")
            tlt_1m   = mb.get("tlt_1m")
            cur_rssb = mb.get("current_rssb", 20.0)
            tgt_rssb = mb.get("target_rssb_pct", 20.0)
            move_txt = f"{move_val:.1f}" if move_val is not None else "N/A"
            tlt_txt  = f"{tlt_1m:+.2f}%" if tlt_1m is not None else "N/A"
            st.caption(
                f"MOVE: **{move_txt}** (안정<105 / 경계 105~115 / 격발 ≥115+TLT↓ / 극단 ≥140) | "
                f"TLT 1M: **{tlt_txt}** | "
                f"RSSB: **{cur_rssb:.1f}%** → 목표 **{tgt_rssb:.0f}%**"
            )
            # ── M3-lite: ^MOVE stale/미수집 시 거친 추정(정보성·격발 부적합) ──
            # 백테상 트리거 부적합(MOVE≥115 적중 0.53) → 격발엔 안 쓰고 '깜깜이' 방지 참고만.
            _dq = regime.get("data_quality") or {}
            _move_bad = any("MOVE" in s for s in
                            (_dq.get("stale_critical", []) + (_dq.get("flatlined") or [])))
            if _move_bad:
                try:
                    from analyzers.bond_vol_proxy import estimate_bond_vol
                    _bv = estimate_bond_vol()
                    if _bv:
                        st.caption(f"⚠️ ^MOVE 수집 불안정 — {_bv['label']}")
                except Exception:
                    pass
            # 밴드 게이지 (0~160 범위 시각화)
            if move_val is not None:
                progress_pct = min(1.0, max(0.0, move_val / 160.0))
                try:
                    st.progress(progress_pct)
                except Exception:
                    pass
            if mb.get("reason"):
                st.caption(mb["reason"])

        # ── (v4.8 옵션 B-④) 인플레 특수 기동 (§INFLATION_SPECIAL) 패널 ──
        st.subheader("🔥 인플레 특수 기동 (§INFLATION_SPECIAL)")
        col_is_badge, col_is_detail = st.columns([1, 2])
        with col_is_badge:
            is_stage = inflation_special.get("stage", "off")
            if is_stage == "active":
                st.error(inflation_special["label"])
            elif is_stage == "pre_alert":
                st.warning(inflation_special["label"])
            else:
                st.success(inflation_special["label"])
        with col_is_detail:
            ins = inflation_special.get("inputs") or {}
            kmlm_max = inflation_special.get("kmlm_max", 0.14) * 100
            gde_max = inflation_special.get("gde_max", 0.14) * 100
            # 트리거 입력 표시 (없으면 N/A)
            def _fmt_pct(v): return f"{v*100:+.1f}%" if v is not None else "N/A"
            def _fmt_yld(v): return f"{v:.2f}%" if v is not None else "N/A"
            st.caption(
                f"T10YIE: **{_fmt_yld(ins.get('t10yie'))}** (트리거 >2.5%)  |  "
                f"WTI 1M: **{_fmt_pct(ins.get('wti_1m'))}** (트리거 >+15%)"
            )
            st.caption(
                f"SPY 1M: {_fmt_pct(ins.get('spy_1m'))}  |  "
                f"TLT 1M: {_fmt_pct(ins.get('tlt_1m'))}  |  "
                f"GLD 1M: {_fmt_pct(ins.get('gld_1m'))}  |  "
                f"KMLM 1M: {_fmt_pct(ins.get('kmlm_1m'))}"
            )
            st.caption(
                f"**KMLM Max: {kmlm_max:.0f}%  |  GDE Max: {gde_max:.0f}%** "
                f"(평시 14% / 6-a 17% / 6-b 20%)"
            )
            if inflation_special.get("reason"):
                st.caption(f"📝 {inflation_special['reason']}")

        # ── (v2026.05.01 옵션 C/D) §2-E Layer 1 거품 Composite Z-score 패널 ──
        # 정식(월간 1일 시점) vs 일별 정보성 분리
        st.subheader("🫧 거품 Composite Z-score")

        # 매월 1일 시점 정식 결과 조회
        try:
            from database import get_monthly_bubble_z
            monthly_history = get_monthly_bubble_z(months_back=6)
        except Exception:
            monthly_history = []

        col_b_stable, col_b_daily = st.columns(2)
        with col_b_stable:
            st.markdown("**📌 정식 (이번 달 1일)**")
            if monthly_history:
                stable = monthly_history[-1]
                stable_z   = stable.get("bubble_z")
                stable_t   = stable.get("tier") or "—"
                stable_q   = (stable.get("qld_max") or 0.40) * 100
                stable_dt  = stable.get("date", "")
                emoji_map = {"정상": "🟢", "주의": "🟡", "위험": "🟡", "거품정점": "🔴"}
                emoji_s = emoji_map.get(stable_t, "⚪")
                st.metric(
                    label=f"{stable_dt} 정식",
                    value=f"{emoji_s} {stable_t}",
                    delta=(f"Z = {stable_z:+.3f} / QLD {stable_q:.0f}%"
                           if stable_z is not None else "—"),
                    delta_color="off",
                )
                if len(monthly_history) >= 2:
                    prev = monthly_history[-2]
                    d_z = ((stable_z or 0) - (prev.get("bubble_z") or 0))
                    st.caption(f"전월 ({prev['month']}) {prev.get('bubble_z'):+.3f} → "
                               f"이번달 {stable_z:+.3f}  변화 {d_z:+.3f}")
            else:
                st.caption("⚪ 정식 시계열 없음 (매월 1일 갱신)")

        with col_b_daily:
            # v2026.06.13: 일별 컬럼은 bubble_daily (룰은 정식 사용)
            _bd = bubble_daily or bubble_layer1
            st.markdown("**📈 일별 정보성 (오늘)**")
            b_tier = _bd.get("tier", "—")
            emoji = _bd.get("tier_emoji", "⚪")
            b_qld_max = (_bd.get("qld_max") or 0.40) * 100
            b_z = _bd.get("composite")
            st.metric(
                label="오늘 추정",
                value=f"{emoji} {b_tier}",
                delta=(f"Z = {b_z:+.3f} / QLD {b_qld_max:.0f}%"
                       if b_z is not None else "—"),
                delta_color="off",
            )
            st.caption("⚠️ 일별값은 매매 격발 X (정식 매월 1일 갱신값 사용)")

        # 정식 + 일별 모두 같은 정보로 결정 시 색상 배지
        col_b_badge, col_b_detail = st.columns([1, 2])
        with col_b_badge:
            title = f"{emoji} {b_tier} → QLD {b_qld_max:.0f}%"
            if b_tier == "거품정점":
                st.error(title)
            elif b_tier == "위험":
                st.warning(title)
            elif b_tier == "주의":
                st.info(title)
            elif b_tier == "정상":
                st.success(title)
            else:
                st.caption(title)
        with col_b_detail:
            comp = _bd.get("composite")
            stage = _bd.get("stage", "")
            n_used = _bd.get("n_used", 0)
            st.caption(
                f"**단계 {stage}** (4지표 사용 {n_used}/4)  |  "
                f"composite = **{comp:+.3f}**" if comp is not None else f"**단계 {stage}** — 데이터 부족"
            )
            # v2026.06.16: 활성 단계 임계를 정합 표시 (구버전은 단계 B 인데 단계 A
            # proxy 범례를 찍어 +0.5 가 '위험'처럼 보이던 혼동 수정). bubble_zscore
            # 의 tier 상수에서 직접 — 단일 출처.
            from analyzers.bubble_zscore import ZSCORE_TIERS as _ZT, PROXY_TIERS as _PT
            _tiers = _ZT if stage == "B" else _PT
            _t0, _t1, _t2 = _tiers[0][0], _tiers[1][0], _tiers[2][0]
            _scale = "Z-score" if stage == "B" else "proxy"
            st.caption(
                f"임계: 정상<{_t0:g} / 주의 {_t0:g}\\~{_t1:g} / "
                f"위험 {_t1:g}\\~{_t2:g} / 거품정점 ≥{_t2:g} (단계 {stage or 'A'} — {_scale})"
            )

            # 컴포넌트 4개
            comps = _bd.get("components") or []
            if comps:
                comp_lines = []
                label_map = {
                    "BUFFETT_INDICATOR": "버핏 지수 (시총/GDP)",
                    "NDX_SPY_RATIO":     "NDX/SPY (시장 집중도)",
                    "ERP":               "ERP (EY - 10Y)",
                    "RSP_SPY_RATIO":     "RSP/SPY (Small/Large)",
                }
                unit_map = {
                    "BUFFETT_INDICATOR": "%",
                    "NDX_SPY_RATIO":     "",
                    "ERP":               "%",
                    "RSP_SPY_RATIO":     "",
                }
                for c in comps:
                    kw = c["keyword"]
                    lbl = label_map.get(kw, kw)
                    u = unit_map.get(kw, "")
                    bar = "▰" * int(abs(c["score"]) * 5) or "·"
                    comp_lines.append(
                        f"  • {lbl}: **{c['value']:.2f}{u}** → score {c['score']:+.2f} {bar} (w={c['weight']*100:.0f}%)"
                    )
                st.markdown("\n".join(comp_lines))

            if _bd.get("reason"):
                st.caption(f"📝 {bubble_layer1['reason']}")

        # ── 상시 세금 추수 (§2-F TLH) 패널 ──
        st.subheader("💰 상시 세금 추수 (TLH)")
        col_tlh_badge, col_tlh_detail = st.columns([1, 2])
        with col_tlh_badge:
            if tlh.get("suppressed_by_war"):
                st.error(tlh["label"])
            elif tlh.get("active"):
                st.warning(tlh["label"])
            else:
                st.success(tlh["label"])
        with col_tlh_detail:
            thr_krw = tlh.get("threshold_krw", 0) or 0
            port_krw = tlh.get("portfolio_krw", 0) or 0
            st.caption(
                f"판정 임계: **{thr_krw/10000:,.0f}만원** "
                f"(= max 포트 × 0.5%, 250만원) | "
                f"포트 총액: **{port_krw/10000:,.0f}만원**"
            )
            candidates = tlh.get("candidates") or []
            if candidates:
                import pandas as _pd
                tlh_df = _pd.DataFrame([
                    {
                        "티커":     c.get("ticker"),
                        "수량":     c.get("qty"),
                        "평단($)":  c.get("avg_buy"),
                        "현재가($)": c.get("price"),
                        "손실율(%)": c.get("loss_pct"),
                        "손실액($)": c.get("loss_usd"),
                        "손실액(만원)": round((c.get("loss_krw") or 0) / 10000, 0),
                    }
                    for c in candidates
                ])
                st.dataframe(tlh_df, hide_index=True, width="stretch")
                st.caption(
                    "💡 매도-재매수로 실현 손실 확정 → 연말 양도세 상쇄 (공제 250만원 + α). "
                    "wash-sale 방지 위해 30일 후 재매수 권장."
                )
            if tlh.get("reason"):
                st.caption(tlh["reason"])

        # ── 위기 알파 현황 (§2-D -15% 경보 지원) 패널 ──
        st.subheader("🛡️ 위기 알파 현황 (방어 자산 감시)")
        col_ca_badge, col_ca_detail = st.columns([1, 2])
        with col_ca_badge:
            stage = crisis_alpha.get("stage", "peace")
            if stage == "polar":
                st.success(crisis_alpha["label"])   # 수확 완료 권장
            elif stage == "storm":
                st.error(crisis_alpha["label"])     # 매도 격발
            elif stage == "alert1_5":
                st.warning(crisis_alpha["label"])   # 매도 준비
            elif stage == "alert1":
                st.info(crisis_alpha["label"])      # 보존
            else:  # peace
                st.success(crisis_alpha["label"])
        with col_ca_detail:
            assets = crisis_alpha.get("assets") or []
            if assets:
                import pandas as _pd
                ca_df = _pd.DataFrame([
                    {
                        "티커":      a.get("ticker"),
                        "1M(%)":     f"{a.get('ret_1m'):+.2f}" if a.get("ret_1m") is not None else "N/A",
                        "3M(%)":     f"{a.get('ret_3m'):+.2f}" if a.get("ret_3m") is not None else "N/A",
                        "수익권":    "✅" if a.get("in_profit") else "❌",
                        "강한 알파": "🔥" if a.get("strong_alpha") else "·",
                        "매도 준비": f"{a.get('readiness_icon')} {a.get('readiness')}",
                    }
                    for a in assets
                ])
                st.dataframe(ca_df, hide_index=True, width="stretch")
            if crisis_alpha.get("reason"):
                st.caption(crisis_alpha["reason"])

        # ── 연말 세금 추수 알림 (§2-C #5) 패널 — 12월 진입 시만 노출 ──
        if year_end_tlh.get("active") or year_end_tlh.get("phase") == "pre" and \
                year_end_tlh.get("days_to_recommended") is not None and \
                year_end_tlh.get("days_to_recommended") <= 60:
            st.subheader("📅 연말 세금 추수 알림")
            col_ye_badge, col_ye_detail = st.columns([1, 2])
            phase = year_end_tlh.get("phase", "pre")
            with col_ye_badge:
                if phase == "closed":
                    st.success(year_end_tlh["label"])
                elif phase == "final":
                    st.error(year_end_tlh["label"])
                elif phase == "recommended":
                    st.warning(year_end_tlh["label"])
                else:  # pre
                    st.info(year_end_tlh["label"])
            with col_ye_detail:
                realized = year_end_tlh.get("realized") or {}
                realized_krw = realized.get("realized_krw", 0) or 0
                remaining_deduction = realized.get("remaining_deduction", 0) or 0
                tax_krw = realized.get("tax_krw", 0) or 0
                cand_cnt = year_end_tlh.get("candidate_count", 0)
                saving = year_end_tlh.get("estimated_tax_saving", 0) or 0

                # 메트릭 3개 (실현손익 / 공제 잔여 / 예상 절감세)
                col_a, col_b, col_c = st.columns(3)
                with col_a:
                    color = "🟢" if realized_krw >= 0 else "🔴"
                    st.metric("올해 실현손익", f"{color} {realized_krw/10000:+,.0f}만원")
                with col_b:
                    st.metric("250만 공제 잔여", f"{remaining_deduction/10000:,.0f}만원")
                with col_c:
                    st.metric("TLH 예상 절감세",
                              f"{saving/10000:,.0f}만원",
                              delta=f"후보 {cand_cnt}종" if cand_cnt else None)

                # D-day 진행률 바 (12/1 → 12/31 30일)
                days_final = year_end_tlh.get("days_to_final")
                if days_final is not None and phase != "closed":
                    progress_pct = max(0.0, min(1.0, (30 - days_final) / 30.0))
                    try:
                        st.progress(progress_pct)
                    except Exception:
                        pass
                    st.caption(f"12/31 마감까지 D-{days_final}일 | 권장일(12/20) D-{year_end_tlh.get('days_to_recommended', 0)}일")

                if year_end_tlh.get("reason"):
                    st.caption(year_end_tlh["reason"])

                # 현재 세금 발생 예정
                if tax_krw > 0:
                    st.caption(f"⚠️ 현재 과세 구간 진입 — 예상 세금 **{tax_krw/10000:,.0f}만원** (22%)")

        # ── Yellow 스냅샷 (§2-B) 패널 ──
        st.subheader("📸 Yellow 스냅샷 (실탄 기준점)")
        col_as_badge, col_as_detail = st.columns([1, 2])
        with col_as_badge:
            as_ = ammo_snap
            if as_.get("just_created"):
                st.warning(as_["label"])
            elif as_.get("just_released"):
                st.success(as_["label"])
            elif as_.get("active"):
                # 활성 상태: KRW 미입력이면 warning, 입력됐으면 info
                snap = as_.get("snapshot") or {}
                if snap.get("snap_krw"):
                    st.info(as_["label"])
                else:
                    st.warning(as_["label"])
            else:
                st.success(as_["label"])
        with col_as_detail:
            snap = (ammo_snap.get("snapshot") or {})
            if ammo_snap.get("active") and snap:
                snap_krw = snap.get("snap_krw")
                krw_txt = f"{snap_krw:,.0f}원" if snap_krw else "⚠️ 미입력"
                st.caption(
                    f"진입: **{snap.get('triggered_date')}** | "
                    f"등급: **{snap.get('light', '').upper()}** | "
                    f"경과: **D+{ammo_snap.get('days_active', 0)}일** | "
                    f"초기 실탄: **{krw_txt}**"
                )
                # KRW 수동 입력 폼
                from database import update_ammo_snapshot_krw
                with st.form(f"ammo_snap_krw_form_{snap.get('id')}", clear_on_submit=False):
                    colA, colB = st.columns([3, 1])
                    with colA:
                        new_krw = st.number_input(
                            "초기 실탄 총액 (KRW) — SGOV 통합 풀 + 달러현금",
                            min_value=0.0,
                            value=float(snap_krw or 0.0),
                            step=1_000_000.0,
                            format="%.0f",
                            key=f"ammo_snap_krw_{snap.get('id')}",
                        )
                    with colB:
                        st.markdown("<br>", unsafe_allow_html=True)
                        saved = st.form_submit_button("💾 저장", width="stretch")
                    if saved:
                        if update_ammo_snapshot_krw(snap["id"], float(new_krw)):
                            st.success(f"저장 완료: {new_krw:,.0f}원")
                            st.rerun()
                        else:
                            st.error("저장 실패")
                # 20:40:40 분할 시각화
                if snap_krw:
                    scout_pct   = 0.20 if snap.get("light") == "yellow_deep" else 0.0
                    main1_pct   = 0.40
                    main2_pct   = 0.40 if snap.get("light") == "yellow_deep" else 0.60
                    # 일반 yellow는 선발대 없음 → 본대1/2만 분할
                    if snap.get("light") == "yellow":
                        st.caption(
                            f"🎯 분할 계획 (일반 Yellow): "
                            f"선발대 없음 / 본대1차 {main1_pct*100:.0f}% = {snap_krw*main1_pct:,.0f}원 / "
                            f"본대2차 {main2_pct*100:.0f}% = {snap_krw*main2_pct:,.0f}원"
                        )
                    else:  # yellow_deep
                        st.caption(
                            f"🎯 분할 계획 (Yellow 심화): "
                            f"선발대 {scout_pct*100:.0f}% = {snap_krw*scout_pct:,.0f}원 / "
                            f"본대1차 {main1_pct*100:.0f}% = {snap_krw*main1_pct:,.0f}원 / "
                            f"본대2차 {main2_pct*100:.0f}% = {snap_krw*main2_pct:,.0f}원"
                        )
            else:
                st.caption(ammo_snap.get("reason", ""))

    st.markdown("---")

    with st.expander("📈 거시 보조지표 — 거시 종합 / 노동시장 / 임금-인플레 / 제조업", expanded=False):
        _indicators_macro = {row[0]: row[1] for row in load_latest("market_indicators")}

        # ══════════════════════════════════════════════
        # 거시 종합 + 노동시장 (수집 O, 룰 미연결 — 참고용 + 임계/색상)
        # ══════════════════════════════════════════════
        _MACRO_BG = {"normal": "#d4edda", "caution": "#fff3cd",
                     "danger": "#f8d7da", "na": "#f8f9fa"}

        def _macro_card(label, val, fmt="{:.2f}", state="na", sub=None):
            vs = fmt.format(val) if isinstance(val, (int, float)) else "N/A"
            bgc = _MACRO_BG.get(state, "#f8f9fa")
            sub_html = f'<div style="font-size:10px;color:#777">{sub}</div>' if sub else ""
            return (f'<div style="background:{bgc};padding:10px;border-radius:8px;text-align:center">'
                    f'<div style="font-size:11px;color:#555">{label}</div>'
                    f'<div style="font-size:17px;font-weight:600">{vs}</div>{sub_html}</div>')

        def _band(val, caution, danger, reverse=False):
            """임계 판정. reverse=False: 높을수록 위험 / True: 낮을수록 위험."""
            if val is None:
                return "na"
            if not reverse:
                return "danger" if val >= danger else ("caution" if val >= caution else "normal")
            return "danger" if val <= danger else ("caution" if val <= caution else "normal")

        def _band_two(val, lo_warn, lo_dan, hi_warn, hi_dan):
            """양방향(너무 높아도 낮아도 위험)."""
            if val is None:
                return "na"
            if val >= hi_dan or val <= lo_dan:
                return "danger"
            if val >= hi_warn or val <= lo_warn:
                return "caution"
            return "normal"

        _g = _indicators_macro.get
        _kw = _g("USD/KRW"); _kz = _g("USDKRW_ZSCORE")
        # Phase 19-⑤c — §5 환율 정책 구간 라벨 (의사결정 보조)
        _fx_sub = None
        if _kz is not None:
            from analyzers.exposure import fx_zone as _fxz
            _fx_sub = f"z={_kz:+.2f} · " + _fxz(_kz)[1].split(" (")[0]
        st.subheader("🌐 거시 종합 (참고)")
        _macro_rows = [
            # (라벨, 값, 포맷, state, 임계설명)
            # v2026.06.13: TED 스프레드(TEDRATE) 카드 제거 — LIBOR 폐지로 발표
            #   중단(최종 2022-01). 금융스트레스(STLFSI4)가 신용 스트레스 대표.
            ("금융스트레스", _g("STLFSI4"), "{:+.2f}", _band(_g("STLFSI4"), 0.0, 1.0), "정상<0 / 위험≥1"),
            # v2026.06.13: USSLIND(발표 중단) 카드 제거 → M2 통화량으로 대체
            ("M2 통화량", _g("M2SL"), "{:,.0f}B", "na", "레벨 — 추세 참고 (YoY 후속)"),
            ("기대인플레10Y", _g("T10YIE"), "{:.2f}%", _band_two(_g("T10YIE"), 1.5, 1.0, 2.5, 3.0), "정상1.5~2.5%"),
            ("실질금리10Y(TIPS)", _g("DFII10"), "{:.2f}%", _band(_g("DFII10"), 2.5, 3.0), "정상<2.5% · FRED TIPS 실측(시장지표 '실질금리(파생)'=TNX−기대인플레)"),
            ("구리/금 3M", _g("COPPER_GOLD_3M_CHG"), "{:+.2f}%", "na",
             (f"성장(↑)vs안전(↓) · 비율 {_g('COPPER_GOLD_RATIO'):.4f}"
              if _g("COPPER_GOLD_RATIO") else "성장(↑)vs안전(↓)")),
            ("소비자심리", _g("UMCSENT"), "{:.1f}", _band(_g("UMCSENT"), 70, 60, reverse=True), "정상>70 / 위험<60"),
            ("원/달러", _kw, "{:,.0f}",
             _band(abs(_kz), 1.0, 2.0) if _kz is not None else "na",
             _fx_sub),
        ]
        for _ri in range(0, len(_macro_rows), 4):
            _cs = st.columns(4)
            for _c, (_l, _v, _f, _st, _s) in zip(_cs, _macro_rows[_ri:_ri+4]):
                with _c:
                    st.markdown(_macro_card(_l, _v, _f, _st, _s), unsafe_allow_html=True)
            st.markdown("<div style='margin-top:6px'></div>", unsafe_allow_html=True)

        # ── 노동시장 (고용 5종 + 주간청구) ──
        st.subheader("👷 노동시장")
        _nfp_lv, _wage_lv = _g("NONFARM_PAYROLL"), _g("AVG_HOURLY_EARN")
        _lab_rows = [
            # Phase 18-②: 회색 레벨 → 방향성 derived (레벨은 sub 로 강등)
            ("고용 3M평균증분", _g("NFP_3M_CHG"), "{:+,.0f}천명",
             _band(_g("NFP_3M_CHG"), 100, 0, reverse=True),
             (f"정상≥100K / 위험<0 · 레벨 {_nfp_lv:,.0f}" if _nfp_lv else "정상≥100K / 위험<0")),
            ("실업률", _g("UNRATE"), "{:.1f}%", _band(_g("UNRATE"), 4.5, 5.0), "정상<4.5% / 위험≥5%"),
            ("임금 YoY", _g("WAGE_YOY"), "{:+.2f}%",
             _band_two(_g("WAGE_YOY"), 3.0, 1.5, 4.0, 4.5),
             (f"정상 3~4% / ≥4.5% 나선 · ${_wage_lv:.2f}" if _wage_lv else "정상 3~4% / ≥4.5% 나선")),
            ("JOLTS 구인", _g("JOLTS_OPENINGS"), "{:,.0f}", _band(_g("JOLTS_OPENINGS"), 8000, 7000, reverse=True), "정상>8000 / 위험<7000"),
            ("연속실업청구", _g("CONT_CLAIMS"), "{:,.0f}", _band(_g("CONT_CLAIMS"), 1_900_000, 2_000_000), "정상<1.9M / 위험≥2M"),
            ("주간신규청구", _g("ICSA"), "{:,.0f}", _band(_g("ICSA"), 250_000, 300_000), "정상<250K / 위험≥300K"),
        ]
        for _ri in range(0, len(_lab_rows), 4):
            _cs = st.columns(4)
            for _c, (_l, _v, _f, _st, _s) in zip(_cs, _lab_rows[_ri:_ri+4]):
                with _c:
                    st.markdown(_macro_card(_l, _v, _f, _st, _s), unsafe_allow_html=True)
            st.markdown("<div style='margin-top:6px'></div>", unsafe_allow_html=True)

        # Phase 22-B — 노동시장 악화 복합 (정보성·룰 미연결 — SAHM 보다 이른 둔화)
        try:
            from analyzers.cycle_phase import judge_labor_deterioration as _jld
            _lab = _jld({"NFP_3M_CHG": _g("NFP_3M_CHG"), "UNRATE": _g("UNRATE"),
                         "JOLTS_OPENINGS": _g("JOLTS_OPENINGS"),
                         "CONT_CLAIMS": _g("CONT_CLAIMS")})
            _msg = _lab["label"] + " · 정보성(매매 미연결) — SAHM 보다 이른 둔화 포착용"
            if _lab["tier"] == "악화":
                st.warning(_msg)
            else:
                st.caption(_msg)
        except Exception:
            pass

        # ── 동행지표 (Phase 18-① — NH 프레임 동행축) ──
        st.subheader("🏭 동행지표")
        _ip_lv, _rs_lv = _g("INDPRO"), _g("RSAFS")
        _coin_rows = [
            # Phase 18-②: 레벨 → YoY derived (레벨은 sub)
            ("산업생산 YoY", _g("INDPRO_YOY"), "{:+.2f}%",
             _band(_g("INDPRO_YOY"), 1.0, 0.0, reverse=True),
             (f"정상≥1% / 위험<0 · 지수 {_ip_lv:.1f}" if _ip_lv else "정상≥1% / 위험<0")),
            ("소매판매 YoY", _g("RSAFS_YOY"), "{:+.2f}%",
             _band(_g("RSAFS_YOY"), 2.0, 0.0, reverse=True),
             (f"정상≥2%(명목) / 위험<0 · {_rs_lv:,.0f}M$" if _rs_lv else "정상≥2%(명목) / 위험<0")),
            ("설비가동률", _g("TCU"), "{:.1f}%",
             _band_two(_g("TCU"), 77, 75, 81, 83), "정상 77~81 / <75 침체권 / >83 과열"),
        ]
        _cs = st.columns(4)
        for _c, (_l, _v, _f, _st, _s) in zip(_cs, _coin_rows):
            with _c:
                st.markdown(_macro_card(_l, _v, _f, _st, _s), unsafe_allow_html=True)
        st.markdown("<div style='margin-top:6px'></div>", unsafe_allow_html=True)

        # ── 실현 인플레 (Phase 21-① — 인플레 축 공백 메움, 룰 미연결) ──
        st.subheader("🔥 실현 인플레")
        _ppi_lv = _g("PPIACO")
        _infl_rows = [
            ("CPI YoY", _g("CPI_YOY"), "{:+.2f}%",
             _band_two(_g("CPI_YOY"), 1.5, 1.0, 3.0, 4.0), "정상 2~3% / 위험≥4%"),
            ("근원 CPI YoY", _g("CORE_CPI_YOY"), "{:+.2f}%",
             _band_two(_g("CORE_CPI_YOY"), 1.5, 1.0, 3.0, 4.0), "식품·에너지 제외"),
            ("절사평균 CPI", _g("TRIM_CPI_YOY"), "{:+.2f}%",
             _band_two(_g("TRIM_CPI_YOY"), 1.5, 1.0, 3.0, 4.0), "Cleveland 근원(예측력↑)"),
            ("PCE YoY", _g("PCE_YOY"), "{:+.2f}%",
             _band_two(_g("PCE_YOY"), 1.0, 0.5, 2.5, 3.5), "연준 목표 2%"),
            ("PPI YoY", _g("PPIACO_YOY"), "{:+.2f}%",
             _band(_g("PPIACO_YOY"), 3.0, 6.0),
             (f"생산자물가 · 지수 {_ppi_lv:.0f}" if _ppi_lv else "생산자물가")),
        ]
        for _ri in range(0, len(_infl_rows), 4):
            _cs = st.columns(4)
            for _c, (_l, _v, _f, _st, _s) in zip(_cs, _infl_rows[_ri:_ri+4]):
                with _c:
                    st.markdown(_macro_card(_l, _v, _f, _st, _s), unsafe_allow_html=True)
            st.markdown("<div style='margin-top:6px'></div>", unsafe_allow_html=True)

        # 21-③ 비교: 현행 인플레 점수(레벨 기반) vs 실현 인플레 종합 — 괴리 경고
        try:
            _realized = [v for v in (_g("CPI_YOY"), _g("CORE_CPI_YOY"),
                                     _g("TRIM_CPI_YOY"), _g("PCE_YOY"))
                         if isinstance(v, (int, float))]
            if _realized:
                _rz = sum(_realized) / len(_realized)
                _cap = f"실현 인플레 종합 {_rz:+.2f}% (CPI/근원/절사/PCE 평균)"
                # v2026.06.16 Phase 21-④b: 인플레 축이 실현 CPI/PCE YoY 를 직접
                # 반영(PPIACO 레벨 고착 제거). 4분면 인플레 점수 = 이 실현치 기반.
                _cap += " · ✅ 4분면 인플레 축 반영 중 (Phase 21-④b — CPI/PCE YoY 편입)"
                st.caption(_cap)
        except Exception:
            pass

        # ── 성장 실시간 (Phase 21-② — 월간 서베이 보완, 룰 미연결) ──
        st.subheader("📡 성장 실시간")
        _gr_rows = [
            ("WEI 주간활동", _g("WEI"), "{:+.2f}%",
             _band(_g("WEI"), 1.0, 0.0, reverse=True), "정상>2 / <0 둔화 (Lewis-Mertens-Stock)"),
            ("GDP 나우캐스트", _g("GDP_NOWCAST"), "{:+.2f}%",
             _band(_g("GDP_NOWCAST"), 1.0, 0.0, reverse=True), "음수=침체 신호 (StL Fed)"),
        ]
        _cs = st.columns(4)
        for _c, (_l, _v, _f, _st, _s) in zip(_cs, _gr_rows):
            with _c:
                st.markdown(_macro_card(_l, _v, _f, _st, _s), unsafe_allow_html=True)
        st.markdown("<div style='margin-top:6px'></div>", unsafe_allow_html=True)

        st.caption("※ 참고용 (레짐 룰 미연결). 색상 임계는 표준값이며 절대 기준 아님. "
                   "회색(누적/레벨 지표)은 전월대비·YoY로 봐야 의미 있음.")
        st.markdown("---")

        # ══════════════════════════════════════════════
        # ⑫-A 임금-인플레 모니터링 (v4.7-Phase7①)
        #      ATL_WAGE 자동 수집 — 8-Phase ④⑤ 인플레 국면 확증 보조
        # ══════════════════════════════════════════════

        atl_wage = _indicators_macro.get("ATLANTA_WAGE")
        wage_thr = SENTIMENT_THRESHOLDS.get("ATLANTA_WAGE", {}).get("inflation_spiral", 4.5)

        st.subheader("📈 임금-인플레 모니터링 (§Phase7 ATL_WAGE)")
        col_wage_badge, col_wage_detail = st.columns([1, 2])
        with col_wage_badge:
            if atl_wage is None:
                st.warning("⚪ 데이터 없음 — FRED 수집 대기")
            elif atl_wage >= wage_thr:
                st.error(f"🔴 인플레-임금 나선 경고 ({atl_wage:.1f}% ≥ {wage_thr}%)")
            elif atl_wage >= wage_thr - 0.5:
                st.warning(f"🟡 임계 근접 ({atl_wage:.1f}%)")
            else:
                st.success(f"🟢 평시 ({atl_wage:.1f}%)")
        with col_wage_detail:
            if atl_wage is not None:
                gap = wage_thr - atl_wage
                gap_txt = f"여유 -{gap:.1f}%p" if gap > 0 else f"초과 +{abs(gap):.1f}%p"
                st.caption(
                    f"Atlanta Fed Wage Growth Tracker — 3M MA Unweighted Median Hourly Wage Growth"
                )
                st.caption(
                    f"임계: **{wage_thr}%** (인플레-임금 나선) | 현재 **{atl_wage:.1f}%** ({gap_txt})"
                )
                st.caption(
                    "※ 매매 격발 X — 8-Phase ④인플레 초입 / ⑤인플레 심화 진입 확증 보조"
                )
            else:
                st.caption("FRED 시리즈 FRBATLWGT3MMAUMHWGO 매월 1회 수집")

        # ══════════════════════════════════════════════
        # ⑫-B 제조업 선행 트라이앵글 (v4.7-Phase7②)
        #      NY Fed Empire State / Philly Fed / CFNAI — ISM 발표 1~2주 전 추세
        # ══════════════════════════════════════════════

        ny_empire   = _indicators_macro.get("NY_FED_EMPIRE")
        philly_mfg  = _indicators_macro.get("PHILLY_FED_MFG")
        cfnai       = _indicators_macro.get("CFNAI")

        ny_thr     = SENTIMENT_THRESHOLDS.get("NY_FED_EMPIRE", {})
        philly_thr = SENTIMENT_THRESHOLDS.get("PHILLY_FED_MFG", {})
        cfnai_thr  = SENTIMENT_THRESHOLDS.get("CFNAI", {})

        def _diffusion_state(val, thr):
            """Diffusion Index 상태 (NY Fed / Philly Fed 공용) — 0 기준"""
            if val is None:
                return ("⚪", "데이터 없음", "normal")
            if val <= thr.get("shock", -10.0):
                return ("🔴", "급락 충격", "danger")
            if val < thr.get("contraction", 0.0):
                return ("🟠", "수축", "caution")
            if val >= thr.get("expansion", 10.0):
                return ("🟢", "강한 확장", "normal")
            return ("🟡", "완만한 확장", "caution")

        def _cfnai_state(val, thr):
            if val is None:
                return ("⚪", "데이터 없음", "normal")
            if val <= thr.get("recession", -0.7):
                return ("🔴", "침체 신호", "danger")
            if val < thr.get("below_avg", 0.0):
                return ("🟡", "평균 이하 성장", "caution")
            if val >= thr.get("above_avg", 0.3):
                return ("🟢", "확장 가속", "normal")
            return ("🟢", "평균 이상 성장", "normal")

        ny_icon,     ny_text,     ny_state     = _diffusion_state(ny_empire,  ny_thr)
        philly_icon, philly_text, philly_state = _diffusion_state(philly_mfg, philly_thr)
        cfnai_icon,  cfnai_text,  cfnai_state  = _cfnai_state(cfnai, cfnai_thr)

        # 통합 판정: 3개 신호 합산 (positive 점수)
        def _signal_score(val, base_thr):
            if val is None:
                return None
            if val < base_thr.get("contraction", 0.0):
                return -1
            if val >= base_thr.get("expansion", 10.0):
                return +1
            return 0

        scores = []
        if ny_empire is not None:
            scores.append(_signal_score(ny_empire, ny_thr))
        if philly_mfg is not None:
            scores.append(_signal_score(philly_mfg, philly_thr))
        if cfnai is not None:
            cf_s = (
                +1 if cfnai >= cfnai_thr.get("above_avg", 0.3)
                else (-1 if cfnai < cfnai_thr.get("below_avg", 0.0) else 0)
            )
            scores.append(cf_s)

        if not scores or any(s is None for s in scores):
            composite_label = "⚪ 데이터 부족"
            composite_badge = "warning"
        else:
            total = sum(scores)
            if total >= 2:
                composite_label = f"🟢 제조업 확장 우세 (+{total}/3)"
                composite_badge = "success"
            elif total <= -2:
                composite_label = f"🔴 제조업 둔화 우세 ({total}/3)"
                composite_badge = "error"
            elif total == 1:
                composite_label = "🟡 완만한 확장 (+1/3)"
                composite_badge = "info"
            elif total == -1:
                composite_label = "🟡 완만한 둔화 (-1/3)"
                composite_badge = "warning"
            else:
                composite_label = "⚪ 혼조 (0/3)"
                composite_badge = "info"

        st.subheader("🏭 제조업 선행 트라이앵글 (§Phase7 ISM 선행)")
        col_mfg_badge, col_mfg_detail = st.columns([1, 2])
        with col_mfg_badge:
            {
                "success": st.success,
                "warning": st.warning,
                "error":   st.error,
                "info":    st.info,
            }.get(composite_badge, st.info)(composite_label)
        with col_mfg_detail:
            rows = []
            if ny_empire is not None:
                rows.append(
                    f"- **NY Fed Empire State**: {ny_icon} {ny_empire:+.1f} ({ny_text}) "
                    f"— 매월 15일경"
                )
            else:
                rows.append("- **NY Fed Empire State**: ⚪ 데이터 없음")
            if philly_mfg is not None:
                rows.append(
                    f"- **Philly Fed 제조**: {philly_icon} {philly_mfg:+.1f} ({philly_text}) "
                    f"— 매월 셋째 목요일"
                )
            else:
                rows.append("- **Philly Fed 제조**: ⚪ 데이터 없음")
            if cfnai is not None:
                rows.append(
                    f"- **CFNAI**: {cfnai_icon} {cfnai:+.2f} ({cfnai_text}) "
                    f"— 매월 약 25일"
                )
            else:
                rows.append("- **CFNAI**: ⚪ 데이터 없음")
            st.markdown("\n".join(rows))
            st.caption(
                "※ 매매 격발 X — ISM 공식치 발표 1~2주 전 추세 사전 포착용. "
                "8-Phase ⑥스태그 초입 진입 사전 경계 + ISM 정합 검증 보조."
            )

    st.markdown("---")
    # (⑬ 매매 지시서는 v2026.06.12 — Crisis Type 패널 아래 / 적립 지시서 위로 이동)

    with st.expander("📊 원시 시장자료 — 시장지표 / QQQ SMA / 포트폴리오 ETF 현황", expanded=False):
        # ══════════════════════════════════════════════
        # ⑭ 시장 지표 카드
        # ══════════════════════════════════════════════

        st.subheader("📊 시장 지표")

        indicators = {row[0]: row[1] for row in load_latest("market_indicators")}

        def _card(label, value, state="normal", sub=None):
            colors = {"normal": "#d4edda", "caution": "#fff3cd", "danger": "#f8d7da"}
            bg_c = colors.get(state, "#f8f9fa")
            if isinstance(value, float):
                val_str = f"{value:.2f}"
            elif value is None:
                val_str = "N/A"
            else:
                val_str = str(value)
            sub_html = f'<div style="font-size:11px;color:#888;margin-top:2px">{sub}</div>' if sub else ""
            return f"""
            <div style="background:{bg_c}; padding:14px; border-radius:10px; text-align:center;">
                <div style="font-size:11px; color:#555">{label}</div>
                <div style="font-size:20px; font-weight:600">{val_str}</div>
                {sub_html}
            </div>"""

        def _state(keyword):
            return "danger" if hysteresis.get(keyword) == "ACTIVE" else "normal"

        card_data = [
            ("VIX",          indicators.get("VIX"),       _state("VIX"),        f"MA5: {indicators.get('VIX_MA5', 'N/A')}"),
            ("MOVE",         indicators.get("MOVE"),       _state("MOVE"),       None),
            ("HY 스프레드",   indicators.get("HY_SPREAD"),  _state("HY_SPREAD"),  None),
            ("샴룰",          indicators.get("SAHM_RULE"),  _state("SAHM_RULE"),  None),
            ("Fear & Greed", indicators.get("GRID"),       "normal",              None),
            ("SKEW",         indicators.get("SKEW") or _get_skew_from_pc(), _state("SKEW"), None),
            ("10Y 금리",      indicators.get("TNX"),        _state("TNX"),        None),
            ("실질금리(파생)", indicators.get("REAL_RATE"),  "normal",             None),
        ]

        # 2행 4열
        row1 = card_data[:4]
        row2 = card_data[4:]

        cols1 = st.columns(4)
        for col, (lbl, val, state, sub) in zip(cols1, row1):
            with col:
                st.markdown(_card(lbl, val, state, sub), unsafe_allow_html=True)

        st.markdown("<div style='margin-top:8px'></div>", unsafe_allow_html=True)

        cols2 = st.columns(4)
        for col, (lbl, val, state, sub) in zip(cols2, row2):
            with col:
                st.markdown(_card(lbl, val, state, sub), unsafe_allow_html=True)

        st.markdown("---")

        # ══════════════════════════════════════════════
        # ⑮ QQQ SMA 격발 판정 배너
        # ══════════════════════════════════════════════

        st.subheader("🎯 QQQ SMA 격발 판정")
        sma20_st = regime.get("qqq_sma20_status", "데이터 없음")
        sma60_st = regime.get("qqq_sma60_status", "데이터 없음")

        col_s1, col_s2 = st.columns(2)
        with col_s1:
            sma20_days_val = regime.get("qqq_sma20_days", 0)
            if sma20_days_val >= 3:
                st.success(f"20일선: ✅ 3일 안착 완료 ({sma20_days_val}/3일) — 격발 조건 충족")
            elif sma20_days_val > 0:
                st.warning(f"20일선: ⏳ 안착 진행 중 ({sma20_days_val}/3일)")
            else:
                st.error(f"20일선: ❌ 20일선 하향 (0/3일)")
        with col_s2:
            if sma60_st and "추세 유지" in sma60_st:
                st.success(f"60일선: {sma60_st}")
            elif sma60_st and "붕괴" in sma60_st:
                st.error(f"60일선: {sma60_st}")
            else:
                st.info(f"60일선: {sma60_st or '데이터 없음'}")

        st.markdown("---")

        # ══════════════════════════════════════════════
        # ⑯ 포트폴리오 ETF 테이블 (그룹별)
        # ══════════════════════════════════════════════

        st.subheader("📈 포트폴리오 ETF 현황")

        ETF_GROUPS = [
            {"label": "🚀 성장 엔진",           "tickers": ["QLD"]},
            {"label": "📦 리턴 스태킹",          "tickers": ["RSSB", "GDE"]},
            {"label": "🛡️ 방어 / 탄약",         "tickers": ["EDV", "SGOV"]},
            {"label": "🔄 대체 / 추세 / 캐리",   "tickers": ["KMLM", "CTA", "RSSY"]},
            {"label": "💎 팩터",                 "tickers": ["AVUV"]},
            {"label": "📊 모니터링",             "tickers": ["QQQ", "SPY", "RSP", "RSST", "QUAL"]},
        ]

        try:
            con = get_connection()
            cur = con.execute("""
                SELECT ticker, price, ret_1m, ret_3m, ret_6m,
                       sma20_st, sma60_st, mdd_52w, corr_63d
                FROM portfolio_etf
                WHERE date = (SELECT MAX(date) FROM portfolio_etf WHERE date<=?)
                  AND (price_asof IS NULL OR price_asof<=?)
            """, (kst_today().isoformat(), kst_today().isoformat()))
            rows = cur.fetchall()
            con.close()

            if rows:
                _policy = load_latest_strategy_policy_snapshot() or {}
                _bands = _policy.get("bands") or {}
                target_map = {
                    str(ticker): float(band.get("target") or 0.0) * 100.0
                    for ticker, band in _bands.items()
                    if ticker != "CASH_EQUIV"
                }
                etf_map    = {r[0]: r for r in rows}
                COLS = ["티커", "현재가", "1M", "3M", "6M", "52W MDD", "SMA20", "SMA60", "63일상관", "현재 정책 기준"]

                for group in ETF_GROUPS:
                    group_rows = []
                    for ticker in group["tickers"]:
                        if ticker not in etf_map:
                            continue
                        r = etf_map[ticker]
                        group_rows.append({
                            "티커":     r[0],
                            "현재가":   f"${r[1]:.2f}" if r[1] else "N/A",
                            "1M":      f"{r[2]:.1f}%" if r[2] is not None else "N/A",
                            "3M":      f"{r[3]:.1f}%" if r[3] is not None else "N/A",
                            "6M":      f"{r[4]:.1f}%" if r[4] is not None else "N/A",
                            "52W MDD": f"{r[7]:.1f}%" if r[7] is not None else "N/A",
                            "SMA20":   r[5] or "N/A",
                            "SMA60":   r[6] or "N/A",
                            "63일상관": (
                                f"{r[8]:.3f}" if r[8] is not None
                                else ("해당없음" if r[0] in CORR_BENCHMARK_EXCLUDED
                                      else "N/A")),
                            "현재 정책 기준": (
                                f"통합 버킷 {target_map[r[0]]:g}%"
                                if r[0] == "QQQM" and r[0] in target_map
                                else f"목표 {target_map[r[0]]:g}%"
                                if r[0] in target_map
                                else "관찰 전용"
                            ),
                        })

                    if not group_rows:
                        continue

                    st.markdown(f"**{group['label']}**")
                    df = pd.DataFrame(group_rows, columns=COLS)

                    def _color_ret(val):
                        if "%" not in str(val):
                            return ""
                        try:
                            v = float(str(val).replace("%", ""))
                            if v > 0:  return "color: #1D9E75; font-weight:500"
                            if v < 0:  return "color: #D85A30; font-weight:500"
                        except (TypeError, ValueError): pass
                        return ""

                    def _color_sma(val):
                        if "추세 유지" in str(val): return "color: #1D9E75"
                        if "붕괴"     in str(val): return "color: #D85A30"
                        return ""

                    styled = (
                        df.style
                        .map(_color_ret, subset=["1M", "3M", "6M", "52W MDD"])
                        .map(_color_sma, subset=["SMA20", "SMA60"])
                        .set_properties(**{"text-align": "center"})
                        .set_table_styles([{
                            "selector": "th",
                            "props": [("background-color", "#f0f2f6"),
                                      ("text-align", "center"),
                                      ("font-size", "12px")]
                        }, {
                            "selector": "td",
                            "props": [("font-size", "13px")]
                        }])
                    )
                    st.dataframe(styled, width='stretch', hide_index=True)
                    st.markdown("")

        except Exception as e:
            st.error(f"ETF 데이터 로드 실패: {e}")

# ══════════════════════════════════════════════════════════════════
# (v4.8 Phase8①) 미래 시간대 탭 — placeholder
# ══════════════════════════════════════════════════════════════════

with tab_week:
    # ══════════════════════════════════════════════════════════════════
    # (v4.8 Phase8②) 주간 탭 — 시계열 집계 + 전주 비교 + 8주 추세
    # 4분면 좌표 시각화는 Phase 8-⑤에서 추가
    # ══════════════════════════════════════════════════════════════════
    today = date.today()
    iso_y, iso_w = get_iso_week(today)
    monday, sunday = get_week_range(iso_y, iso_w)

    st.subheader(f"📅 이번 주: {iso_y}-W{iso_w:02d}  ({monday} ~ {sunday})")

    # ── (v4.8 Phase8⑤) 주간 평균 4분면 좌표 ──
    st.markdown("### 🛰️ 4분면 매크로 좌표 (이번 주 평균)")
    try:
        render_quadrant_panel(
            period_avg=(monday.isoformat(), sunday.isoformat()),
            period_label=f"{iso_y}-W{iso_w:02d}",
        )
    except Exception as _qe:
        st.error(f"4분면 패널 오류: {_qe}")
    st.markdown("---")

    try:
        weekly = get_weekly_summary(iso_y, iso_w, prev_compare=True)
    except Exception as e:
        st.error(f"주간 집계 로드 실패: {e}")
        weekly = None

    if weekly is None or weekly.get("n_days_indicators", 0) == 0:
        st.warning("⚠️ 이번 주 데이터 없음. collect_all 실행 또는 시간 경과를 기다려주세요.")
    else:
        prev = weekly.get("prev") or {}
        delta = weekly.get("delta_indicators") or {}
        ind = weekly.get("indicators") or {}

        # ── ① 핵심 지표 5종 평균 + 직전 주 delta ──
        st.markdown("### 📊 핵심 지표 (이번 주 평균 vs 직전 주)")

        def _metric_card(col, label, kw, fmt="{:.2f}", unit=""):
            this = ind.get(kw, {})
            this_avg = this.get("avg")
            d = delta.get(kw, {})
            d_abs = d.get("abs")
            with col:
                if this_avg is None:
                    st.metric(label=label, value="N/A")
                else:
                    val_str = fmt.format(this_avg) + unit
                    delta_str = (
                        f"{d_abs:+.2f}" if d_abs is not None else "—"
                    )
                    delta_color = "off" if d_abs is None else (
                        "inverse" if kw in ("VIX", "MOVE", "HY_SPREAD", "SAHM_RULE")
                        else "normal"
                    )
                    st.metric(label=label, value=val_str, delta=delta_str,
                              delta_color=delta_color)

        cols_a = st.columns(5)
        _metric_card(cols_a[0], "VIX",          "VIX")
        _metric_card(cols_a[1], "MOVE",         "MOVE")
        _metric_card(cols_a[2], "HY 스프레드",   "HY_SPREAD", "{:.2f}", "%")
        _metric_card(cols_a[3], "샴룰",          "SAHM_RULE")
        _metric_card(cols_a[4], "Fear&Greed",   "GRID", "{:.0f}")

        cols_b = st.columns(4)
        _metric_card(cols_b[0], "10Y 금리",      "TNX",    "{:.2f}", "%")
        _metric_card(cols_b[1], "10Y BEI",       "T10YIE", "{:.2f}", "%")
        _metric_card(cols_b[2], "ATL_WAGE",      "ATLANTA_WAGE", "{:.1f}", "%")
        _metric_card(cols_b[3], "CFNAI",         "CFNAI",  "{:+.2f}")

        st.caption(
            f"※ delta는 직전 주({prev.get('label', 'N/A')}) 평균 대비. "
            f"이번 주 데이터: {weekly['n_days_indicators']}일 누적"
        )

        st.markdown("---")

        # ── ② 레짐 라벨 분포 (이번 주 5거래일) ──
        st.markdown("### 🚦 이번 주 레짐 분포")
        regime_summary = weekly.get("regime", {})
        label_freq = regime_summary.get("label_freq") or {}
        macro_freq = regime_summary.get("macro_light_freq") or {}
        weather_freq = regime_summary.get("vix_weather_freq") or {}
        gear_freq = regime_summary.get("gear_state_freq") or {}
        n_days = regime_summary.get("n_days", 0)

        col_lr, col_mr, col_wr, col_gr = st.columns(4)
        with col_lr:
            st.markdown("**DEFCON 라벨**")
            if not label_freq:
                st.caption("데이터 없음")
            else:
                for lbl, cnt in sorted(label_freq.items(), key=lambda x: -x[1]):
                    pct = cnt / n_days * 100 if n_days else 0
                    st.caption(f"{lbl}: **{cnt}일** ({pct:.0f}%)")
        with col_mr:
            st.markdown("**거시 신호등**")
            if not macro_freq:
                st.caption("데이터 없음")
            else:
                emoji_map = {"green": "🟢 Green", "yellow": "🟡 Yellow",
                             "yellow_deep": "🟡 심화", "red": "🔴 Red"}
                for k, v in sorted(macro_freq.items(), key=lambda x: -x[1]):
                    st.caption(f"{emoji_map.get(k, k)}: **{v}일**")
        with col_wr:
            st.markdown("**VIX 기상도**")
            if not weather_freq:
                st.caption("데이터 없음")
            else:
                emoji_map = {"cruise": "🟢 순항", "caution": "🟡 경계",
                             "storm": "🔴 태풍", "counterattack": "🔵 반격"}
                for k, v in sorted(weather_freq.items(), key=lambda x: -x[1]):
                    st.caption(f"{emoji_map.get(k, k)}: **{v}일**")
        with col_gr:
            st.markdown("**기어 상태**")
            if not gear_freq:
                st.caption("데이터 없음")
            else:
                for k, v in sorted(gear_freq.items(), key=lambda x: -x[1]):
                    st.caption(f"{k}: **{v}일**")

        st.markdown("---")

        # ── ③ 격발 횟수 + 시장 변동성 요약 ──
        st.markdown("### ⚡ 이번 주 격발 + 변동성 요약")
        col_e1, col_e2, col_e3, col_e4 = st.columns(4)
        with col_e1:
            _weekly_actions = weekly.get("action_count")
            st.metric("💢 격발 이행", "미확인(조회 오류)" if _weekly_actions is None else f"{_weekly_actions}건")
        with col_e2:
            v_avg = regime_summary.get("vix_avg")
            v_max = regime_summary.get("vix_max")
            st.metric(
                "VIX 주간 (avg / max)",
                f"{v_avg:.1f} / {v_max:.1f}" if v_avg is not None else "N/A",
            )
        with col_e3:
            mdd_min = regime_summary.get("mdd_min")
            st.metric(
                "QQQ MDD 최저",
                f"{mdd_min*100:+.1f}%" if mdd_min is not None else "N/A",
            )
        with col_e4:
            st.metric("regime_log 누적", f"{n_days}일")

        st.markdown("---")

        # ── ④ 8주 시계열 차트 ──
        st.markdown("### 📈 8주 시계열 추세")
        try:
            chart_keys = ["VIX", "MOVE", "HY_SPREAD"]
            series = get_8week_indicator_series(iso_y, iso_w, chart_keys)

            import pandas as _pd
            df = _pd.DataFrame(series).set_index("week")
            df = df[chart_keys]

            valid_cols = [c for c in chart_keys if df[c].notna().sum() > 0]
            if valid_cols:
                # VIX, MOVE는 큰 값 / HY는 작은 값 — 별도 차트 나누기
                vix_move_cols = [c for c in ["VIX", "MOVE"] if c in valid_cols]
                if vix_move_cols:
                    st.markdown("**VIX / MOVE (변동성)**")
                    st.line_chart(df[vix_move_cols], height=240)
                if "HY_SPREAD" in valid_cols:
                    st.markdown("**HY 스프레드 (신용 환경)**")
                    st.line_chart(df[["HY_SPREAD"]], height=200)
            else:
                st.caption("⚪ 시계열 데이터 부족")

            st.caption(
                f"※ 가장 오래된: {series[0]['week']} ({series[0]['monday']}) → "
                f"최신: {series[-1]['week']} ({series[-1]['monday']})"
            )
        except Exception as e:
            st.error(f"8주 시계열 차트 오류: {e}")

        st.markdown("---")

        # ── ⑤ 포트폴리오 ETF 주간 수익률 ──
        st.markdown("### 💼 포트폴리오 ETF 주간 수익률")
        port = weekly.get("portfolio") or {}
        if not port:
            st.caption("⚪ 이번 주 portfolio_etf 데이터 없음")
        else:
            import pandas as _pd
            target_tickers = list(dict.fromkeys([
                *(str(item["ticker"]) for item in production_ticker_configs()),
                *benchmark_primary_tickers()[:2],
            ]))
            rows = []
            for tk in target_tickers:
                d = port.get(tk)
                if not d:
                    continue
                ret = d.get("return_pct")
                rows.append({
                    "티커": tk,
                    "주 시작": f"${d['start_price']:.2f}" if d.get("start_price") else "—",
                    "주 종료": f"${d['end_price']:.2f}" if d.get("end_price") else "—",
                    "주간 %": f"{ret:+.2f}%" if ret is not None else "—",
                    "MDD avg": f"{d['mdd_avg']*100:.1f}%" if d.get("mdd_avg") else "—",
                    "거래일": d.get("n_days", 0),
                })
            if rows:
                df_port = _pd.DataFrame(rows)
                st.dataframe(df_port, hide_index=True, width="stretch")
            else:
                st.caption("⚪ 표시할 ETF 없음")

        st.markdown("---")

        # ── ⑥ (v2026.05.01 Phase 9-⑧) 누적 회고 문서 ──
        st.markdown("---")
        try:
            _render_period_document_panel(
                period_type="weekly",
                period_key=f"{iso_y}-W{iso_w:02d}",
                period_label=f"{iso_y}-W{iso_w:02d}  ({monday} ~ {sunday})",
            )
        except Exception as _pde:
            st.error(f"누적 회고 패널 오류: {_pde}")

with tab_month:
    # ══════════════════════════════════════════════════════════════════
    # (v4.8 Phase8③) 월간 탭 — 시계열 집계 + 직전 월 비교 + 12개월 추세
    # ══════════════════════════════════════════════════════════════════
    today_m = date.today()
    cur_y, cur_m = today_m.year, today_m.month

    st.subheader(f"🗓️ 이번 달: {cur_y}-{cur_m:02d}")

    # ── (v4.8 Phase8⑤) 월간 평균 4분면 좌표 ──
    st.markdown("### 🛰️ 4분면 매크로 좌표 (이번 달 평균)")
    try:
        _m_first, _m_last = get_month_range(cur_y, cur_m)
        render_quadrant_panel(
            period_avg=(_m_first.isoformat(), _m_last.isoformat()),
            period_label=f"{cur_y}-{cur_m:02d}",
        )
    except Exception as _qe:
        st.error(f"4분면 패널 오류: {_qe}")
    st.markdown("---")

    try:
        monthly = get_monthly_summary(cur_y, cur_m, prev_compare=True)
    except Exception as e:
        st.error(f"월간 집계 로드 실패: {e}")
        monthly = None

    if monthly is None or monthly.get("n_days_indicators", 0) == 0:
        st.warning("⚠️ 이번 달 데이터 없음. collect_all 실행 또는 시간 경과를 기다려주세요.")
    else:
        prev_m = monthly.get("prev") or {}
        delta_m = monthly.get("delta_indicators") or {}
        ind_m = monthly.get("indicators") or {}
        regime_m = monthly.get("regime") or {}
        n_days_m = regime_m.get("n_days", 0)

        st.caption(
            f"📅 기간: **{monthly['first']} ~ {monthly['last']}**  |  "
            f"포함 ISO 주차: **{', '.join(monthly['iso_week_labels'])}**  |  "
            f"누적 일수: **{monthly['n_days_indicators']}일**"
        )

        st.markdown("---")

        # ── ① 핵심 지표 9종 (이번 달 평균 vs 직전 달) ──
        st.markdown("### 📊 핵심 지표 (이번 달 평균 vs 직전 달)")

        def _metric_m(col, label, kw, fmt="{:.2f}", unit=""):
            this = ind_m.get(kw, {})
            this_avg = this.get("avg")
            d = delta_m.get(kw, {})
            d_abs = d.get("abs")
            with col:
                if this_avg is None:
                    st.metric(label=label, value="N/A")
                else:
                    val_str = fmt.format(this_avg) + unit
                    delta_str = (
                        f"{d_abs:+.2f}" if d_abs is not None else "—"
                    )
                    delta_color = "off" if d_abs is None else (
                        "inverse" if kw in ("VIX", "MOVE", "HY_SPREAD", "SAHM_RULE")
                        else "normal"
                    )
                    st.metric(label=label, value=val_str, delta=delta_str,
                              delta_color=delta_color)

        cols_m_a = st.columns(5)
        _metric_m(cols_m_a[0], "VIX",          "VIX")
        _metric_m(cols_m_a[1], "MOVE",         "MOVE")
        _metric_m(cols_m_a[2], "HY 스프레드",   "HY_SPREAD", "{:.2f}", "%")
        _metric_m(cols_m_a[3], "샴룰",          "SAHM_RULE")
        _metric_m(cols_m_a[4], "Fear&Greed",   "GRID", "{:.0f}")

        cols_m_b = st.columns(4)
        _metric_m(cols_m_b[0], "10Y 금리",     "TNX",    "{:.2f}", "%")
        _metric_m(cols_m_b[1], "10Y BEI",      "T10YIE", "{:.2f}", "%")
        _metric_m(cols_m_b[2], "ATL_WAGE",     "ATLANTA_WAGE", "{:.1f}", "%")
        _metric_m(cols_m_b[3], "CFNAI",        "CFNAI",  "{:+.2f}")

        st.caption(
            f"※ delta는 직전 달({prev_m.get('label', 'N/A')}) 평균 대비"
        )

        st.markdown("---")

        # ── ② 레짐 분포 4열 (이번 달 영업일 누적) ──
        st.markdown("### 🚦 이번 달 레짐 분포")
        label_freq_m = regime_m.get("label_freq") or {}
        macro_freq_m = regime_m.get("macro_light_freq") or {}
        weather_freq_m = regime_m.get("vix_weather_freq") or {}
        gear_freq_m = regime_m.get("gear_state_freq") or {}

        col_lr_m, col_mr_m, col_wr_m, col_gr_m = st.columns(4)
        with col_lr_m:
            st.markdown("**DEFCON 라벨**")
            if not label_freq_m:
                st.caption("데이터 없음")
            else:
                for lbl, cnt in sorted(label_freq_m.items(), key=lambda x: -x[1]):
                    pct = cnt / n_days_m * 100 if n_days_m else 0
                    st.caption(f"{lbl}: **{cnt}일** ({pct:.0f}%)")
        with col_mr_m:
            st.markdown("**거시 신호등**")
            if not macro_freq_m:
                st.caption("데이터 없음")
            else:
                emoji_map = {"green": "🟢 Green", "yellow": "🟡 Yellow",
                             "yellow_deep": "🟡 심화", "red": "🔴 Red"}
                for k, v in sorted(macro_freq_m.items(), key=lambda x: -x[1]):
                    st.caption(f"{emoji_map.get(k, k)}: **{v}일**")
        with col_wr_m:
            st.markdown("**VIX 기상도**")
            if not weather_freq_m:
                st.caption("데이터 없음")
            else:
                emoji_map = {"cruise": "🟢 순항", "caution": "🟡 경계",
                             "storm": "🔴 태풍", "counterattack": "🔵 반격"}
                for k, v in sorted(weather_freq_m.items(), key=lambda x: -x[1]):
                    st.caption(f"{emoji_map.get(k, k)}: **{v}일**")
        with col_gr_m:
            st.markdown("**기어 상태**")
            if not gear_freq_m:
                st.caption("데이터 없음")
            else:
                for k, v in sorted(gear_freq_m.items(), key=lambda x: -x[1]):
                    st.caption(f"{k}: **{v}일**")

        st.markdown("---")

        # ── ③ 격발 + 변동성 요약 ──
        st.markdown("### ⚡ 이번 달 격발 + 변동성 요약")
        col_em1, col_em2, col_em3, col_em4 = st.columns(4)
        with col_em1:
            _monthly_actions = monthly.get("action_count")
            st.metric("💢 격발 이행", "미확인(조회 오류)" if _monthly_actions is None else f"{_monthly_actions}건")
        with col_em2:
            v_avg_m = regime_m.get("vix_avg")
            v_max_m = regime_m.get("vix_max")
            st.metric(
                "VIX 월간 (avg / max)",
                f"{v_avg_m:.1f} / {v_max_m:.1f}" if v_avg_m is not None else "N/A",
            )
        with col_em3:
            mdd_min_m = regime_m.get("mdd_min")
            st.metric(
                "QQQ MDD 최저",
                f"{mdd_min_m*100:+.1f}%" if mdd_min_m is not None else "N/A",
            )
        with col_em4:
            st.metric("regime_log 누적", f"{n_days_m}일")

        st.markdown("---")

        # ── ④ 12개월 시계열 차트 ──
        st.markdown("### 📈 12개월 시계열 추세")
        try:
            chart_keys_m = ["VIX", "MOVE", "HY_SPREAD"]
            series_m = get_12month_indicator_series(cur_y, cur_m, chart_keys_m)

            import pandas as _pd
            df_m = _pd.DataFrame(series_m).set_index("month")
            df_m = df_m[chart_keys_m]

            valid_cols_m = [c for c in chart_keys_m if df_m[c].notna().sum() > 0]
            if valid_cols_m:
                vix_move_cols_m = [c for c in ["VIX", "MOVE"] if c in valid_cols_m]
                if vix_move_cols_m:
                    st.markdown("**VIX / MOVE (월간 평균)**")
                    st.line_chart(df_m[vix_move_cols_m], height=260)
                if "HY_SPREAD" in valid_cols_m:
                    st.markdown("**HY 스프레드 (월간 평균)**")
                    st.line_chart(df_m[["HY_SPREAD"]], height=220)
            else:
                st.caption("⚪ 시계열 데이터 부족 (월간 12개월 누적 필요)")

            st.caption(
                f"※ 가장 오래된: {series_m[0]['month']} ({series_m[0]['first']}) → "
                f"최신: {series_m[-1]['month']} ({series_m[-1]['first']})"
            )
        except Exception as e:
            st.error(f"12개월 시계열 차트 오류: {e}")

        st.markdown("---")

        # ── ⑤ 포트폴리오 ETF 월간 수익률 ──
        st.markdown("### 💼 포트폴리오 ETF 월간 수익률")
        port_m = monthly.get("portfolio") or {}
        if not port_m:
            st.caption("⚪ 이번 달 portfolio_etf 데이터 없음")
        else:
            import pandas as _pd
            target_tickers_m = list(dict.fromkeys([
                *(str(item["ticker"]) for item in production_ticker_configs()),
                *benchmark_primary_tickers()[:2],
            ]))
            rows_m = []
            for tk in target_tickers_m:
                d = port_m.get(tk)
                if not d:
                    continue
                ret = d.get("return_pct")
                rows_m.append({
                    "티커": tk,
                    "월 시작": f"${d['start_price']:.2f}" if d.get("start_price") else "—",
                    "월 종료": f"${d['end_price']:.2f}" if d.get("end_price") else "—",
                    "월간 %": f"{ret:+.2f}%" if ret is not None else "—",
                    "MDD avg": f"{d['mdd_avg']*100:.1f}%" if d.get("mdd_avg") else "—",
                    "거래일": d.get("n_days", 0),
                })
            if rows_m:
                df_port_m = _pd.DataFrame(rows_m)
                st.dataframe(df_port_m, hide_index=True, width="stretch")
            else:
                st.caption("⚪ 표시할 ETF 없음")

        st.markdown("---")

        # ── ⑥ (v2026.05.01 Phase 9-⑧) 누적 회고 문서 ──
        st.markdown("---")
        try:
            _render_period_document_panel(
                period_type="monthly",
                period_key=f"{cur_y}-{cur_m:02d}",
                period_label=f"{cur_y}-{cur_m:02d}",
            )
        except Exception as _pde:
            st.error(f"누적 회고 패널 오류: {_pde}")

with tab_quarter:
    # ══════════════════════════════════════════════════════════════════
    # (v4.8 Phase8④) 분기 탭 — 진척도 + 부분 집계 + Phase 9-⑥ 안내
    # ══════════════════════════════════════════════════════════════════
    today_q = date.today()
    cur_qy, cur_qq = get_current_quarter(today_q)

    st.subheader(f"📆 이번 분기: {cur_qy}-Q{cur_qq}")

    # ── (v4.8 Phase8⑤) 분기 평균 4분면 좌표 ──
    st.markdown("### 🛰️ 4분면 매크로 좌표 (분기 누적 평균)")
    try:
        _q_first, _q_last = get_quarter_range(cur_qy, cur_qq)
        render_quadrant_panel(
            period_avg=(_q_first.isoformat(), _q_last.isoformat()),
            period_label=f"{cur_qy}-Q{cur_qq}",
        )
    except Exception as _qe:
        st.error(f"4분면 패널 오류: {_qe}")
    st.markdown("---")

    try:
        qsum = get_quarter_summary(cur_qy, cur_qq)
    except Exception as e:
        st.error(f"분기 집계 로드 실패: {e}")
        qsum = None

    if qsum is None:
        st.warning("⚠️ 분기 데이터 로드 실패")
    else:
        prog_q = qsum["progress"]
        st.caption(
            f"📅 기간: **{qsum['first']} ~ {qsum['last']}**  |  "
            f"포함 월: **{', '.join(qsum['months'])}**"
        )

        # ── ① 분기 진척도 + 누적 데이터 카드 ──
        st.markdown("### ⏱️ 분기 진척도")
        col_p1, col_p2, col_p3, col_p4 = st.columns(4)
        with col_p1:
            st.metric(
                "진행률",
                f"{prog_q['progress_pct']:.1f}%",
                f"{prog_q['days_elapsed']}/{prog_q['days_total']}일",
                delta_color="off",
            )
        with col_p2:
            st.metric("남은 일수", f"{prog_q['days_remaining']}일")
        with col_p3:
            st.metric("데이터 누적", f"{qsum['n_days_indicators']}일")
        with col_p4:
            st.metric("regime_log 누적", f"{qsum['regime']['n_days']}일")

        st.progress(min(prog_q["progress_pct"] / 100, 1.0))

        st.markdown("---")

        # ── ② 분기 누적 지표 평균 (현재까지) ──
        st.markdown("### 📊 분기 누적 평균 (현재까지)")
        ind_q = qsum.get("indicators") or {}
        if not ind_q:
            st.caption("⚪ 분기 데이터 없음")
        else:
            cols_q = st.columns(5)
            display_keys = [
                ("VIX", "VIX", "{:.2f}", ""),
                ("MOVE", "MOVE", "{:.2f}", ""),
                ("HY 스프레드", "HY_SPREAD", "{:.2f}", "%"),
                ("Fear&Greed", "GRID", "{:.0f}", ""),
                ("ATL_WAGE", "ATLANTA_WAGE", "{:.1f}", "%"),
            ]
            for col, (label, kw, fmt, unit) in zip(cols_q, display_keys):
                val = ind_q.get(kw, {}).get("avg")
                with col:
                    if val is None:
                        st.metric(label, "N/A")
                    else:
                        st.metric(label, fmt.format(val) + unit)

        st.markdown("---")

        # ── ③ 분기 레짐 분포 ──
        st.markdown("### 🚦 분기 레짐 분포 (누적)")
        reg_q = qsum.get("regime", {})
        label_freq_q = reg_q.get("label_freq") or {}
        macro_freq_q = reg_q.get("macro_light_freq") or {}
        n_q = reg_q.get("n_days", 0)

        col_qr1, col_qr2 = st.columns(2)
        with col_qr1:
            st.markdown("**DEFCON 라벨**")
            if not label_freq_q:
                st.caption("데이터 없음")
            else:
                for lbl, cnt in sorted(label_freq_q.items(), key=lambda x: -x[1]):
                    pct = cnt / n_q * 100 if n_q else 0
                    st.caption(f"{lbl}: **{cnt}일** ({pct:.0f}%)")
        with col_qr2:
            st.markdown("**거시 신호등**")
            if not macro_freq_q:
                st.caption("데이터 없음")
            else:
                emoji_map = {"green": "🟢 Green", "yellow": "🟡 Yellow",
                             "yellow_deep": "🟡 심화", "red": "🔴 Red"}
                for k, v in sorted(macro_freq_q.items(), key=lambda x: -x[1]):
                    pct = v / n_q * 100 if n_q else 0
                    st.caption(f"{emoji_map.get(k, k)}: **{v}일** ({pct:.0f}%)")

        st.markdown("---")

        # ── ④ (v2026.05.01 Phase 9-⑧) 누적 회고 문서 ──
        st.markdown("---")
        try:
            _render_period_document_panel(
                period_type="quarterly",
                period_key=f"{cur_qy}-Q{cur_qq}",
                period_label=f"{cur_qy}-Q{cur_qq} (진행 {prog_q['progress_pct']:.0f}%)",
            )
        except Exception as _pde:
            st.error(f"누적 회고 패널 오류: {_pde}")
        st.caption(
            "ℹ️ **첫 완전 분기 데이터: 2026-Q3 (2026-10 종료)**. "
            "Phase 9-⑥ 보강 작업 시 §22 백테 교차/평가 알고리즘 강화 예정."
        )

with tab_year:
    # ══════════════════════════════════════════════════════════════════
    # (v4.8 Phase8④) 연간 탭 — YTD 진척 + 4분기 진행 + Phase 9-⑦ 안내
    # ══════════════════════════════════════════════════════════════════
    today_y = date.today()
    cur_year = today_y.year

    st.subheader(f"📊 이번 연도: {cur_year} (YTD)")

    # ── (v4.8 Phase8⑤) 연간 평균 4분면 좌표 ──
    st.markdown("### 🛰️ 4분면 매크로 좌표 (YTD 평균)")
    try:
        _y_first, _y_last = get_year_range(cur_year)
        render_quadrant_panel(
            period_avg=(_y_first.isoformat(), _y_last.isoformat()),
            period_label=f"{cur_year} YTD",
        )
    except Exception as _qe:
        st.error(f"4분면 패널 오류: {_qe}")
    st.markdown("---")

    try:
        ysum = get_year_summary(cur_year)
    except Exception as e:
        st.error(f"연간 집계 로드 실패: {e}")
        ysum = None

    if ysum is None:
        st.warning("⚠️ 연간 데이터 로드 실패")
    else:
        prog_y = ysum["progress"]

        st.caption(f"📅 기간: **{ysum['first']} ~ {ysum['last']}**")

        # ── ① YTD 진척도 ──
        st.markdown("### ⏱️ YTD 진척도")
        col_y1, col_y2, col_y3, col_y4 = st.columns(4)
        with col_y1:
            st.metric(
                "YTD 진행률",
                f"{prog_y['progress_pct']:.1f}%",
                f"{prog_y['days_elapsed']}/{prog_y['days_total']}일",
                delta_color="off",
            )
        with col_y2:
            st.metric("데이터 누적", f"{ysum['ytd_data_days']}일")
        with col_y3:
            st.metric("regime_log 누적", f"{ysum['ytd_regime_days']}일")
        with col_y4:
            st.metric("YTD 격발 이행", f"{ysum['ytd_action_count']}건")

        st.progress(min(prog_y["progress_pct"] / 100, 1.0))

        st.markdown("---")

        # ── ② 4분기 진행 상태 ──
        st.markdown("### 📆 4분기 진행 상태")
        cols_q = st.columns(4)
        for col, q_data in zip(cols_q, ysum["quarters"]):
            with col:
                status_emoji = {
                    "complete": "✅ 완료",
                    "active":   "🔵 진행중",
                    "future":   "⚪ 예정",
                }.get(q_data["status"], "")
                st.markdown(f"**{q_data['label']}** — {status_emoji}")
                st.caption(
                    f"{q_data['first'][5:]} ~ {q_data['last'][5:]}"
                )
                st.progress(min(q_data["progress_pct"] / 100, 1.0))
                st.caption(
                    f"📊 데이터: {q_data['n_days_data']}일  /  "
                    f"진행 {q_data['progress_pct']:.0f}%"
                )

        st.markdown("---")

        # ── ③ (v2026.05.01 Phase 9-⑧) 누적 회고 문서 ──
        st.markdown("---")
        try:
            _render_period_document_panel(
                period_type="yearly",
                period_key=f"{cur_year}",
                period_label=f"{cur_year} (YTD {prog_y['progress_pct']:.0f}%)",
            )
        except Exception as _pde:
            st.error(f"누적 회고 패널 오류: {_pde}")
        st.caption(
            "ℹ️ **첫 완전 연도: 2026 (2027-01-02 자동 갱신)**. "
            "Phase 9-⑦ 보강 시 8-Phase 전이/사령관 행동 편향 통계 추가 예정."
        )

        st.caption(
            "※ 인수인계 §1 중기 목표 (2027~2028): \"매매 일지와 AI 리뷰가 "
            "2년간 축적되어 사령관 본인의 행동 편향 패턴이 데이터로 드러나기 시작\" "
            "— 이 탭이 그 도구."
        )
