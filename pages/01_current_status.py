"""Phase 41 현재 전황 — 상태 확인 전용."""

from __future__ import annotations

import streamlit as st

from analyzers.operations_console import build_operations_snapshot
from ui.console_components import (
    STATE_COLORS,
    inject_console_css,
    render_asof,
    render_health_banner,
    render_page_link,
    render_structure_bar,
)


@st.cache_data(ttl=60, show_spinner=False)
def _load_console() -> dict:
    return build_operations_snapshot()


@st.cache_data(ttl=120, show_spinner=False)
def _load_indicator_rows() -> list[dict]:
    from database import get_connection

    keys = ("VIX", "MOVE", "SKEW", "TNX", "USD/KRW", "STLFSI4", "T10YIE", "SAHM_RULE")
    con = get_connection()
    try:
        placeholders = ",".join("?" for _ in keys)
        rows = con.execute(
            f"""
            SELECT m.keyword,m.value,m.date,im.observation_date,im.retrieved_at
            FROM market_indicators m
            LEFT JOIN indicator_meta im
              ON im.date=m.date AND im.keyword=m.keyword
            WHERE m.keyword IN ({placeholders})
              AND m.date=(SELECT MAX(m2.date) FROM market_indicators m2
                          WHERE m2.keyword=m.keyword AND m2.value IS NOT NULL)
            ORDER BY m.keyword
            """,
            keys,
        ).fetchall()
    finally:
        con.close()
    return [
        {"지표": r[0], "현재값": r[1], "저장일": r[2], "원천 관측일": r[3], "확보 시각": r[4]}
        for r in rows
    ]


@st.cache_data(ttl=120, show_spinner=False)
def _load_etf_rows() -> list[dict]:
    from database import get_connection

    con = get_connection()
    try:
        rows = con.execute(
            """
            SELECT ticker,price,ret_1m,ret_3m,ret_6m,mdd_52w,sma20_st,sma60_st,date
            FROM portfolio_etf
            WHERE date=(SELECT MAX(date) FROM portfolio_etf)
            ORDER BY ticker
            """
        ).fetchall()
    finally:
        con.close()
    return [
        {
            "티커": r[0], "가격": r[1], "1개월%": r[2], "3개월%": r[3],
            "6개월%": r[4], "52주 MDD%": r[5], "SMA20": r[6], "SMA60": r[7],
            "기준일": r[8],
        }
        for r in rows
    ]


def _risk_monitor_rows(regime: dict) -> list[dict]:
    """기존 12개 감시축을 새 전황판용 공통 행으로 정규화한다."""
    factor = regime.get("factor_rotation") or {}
    hourglass = regime.get("hourglass") or {}
    whipsaw = regime.get("whipsaw") or {}
    move = regime.get("move_band") or {}
    inflation = regime.get("inflation_special") or {}
    bubble = regime.get("bubble_layer1") or {}
    tlh = regime.get("tlh") or {}
    crisis = regime.get("crisis_alpha") or {}
    ammo = regime.get("ammo_snapshot") or {}
    reverse_vix = regime.get("reverse_vix") or {}
    cutloss = regime.get("cutloss") or {}
    skew = regime.get("skew_brake") or {}
    active = [
        bool(factor.get("switch_needed")),
        bool(hourglass.get("active")),
        bool(whipsaw.get("active") or whipsaw.get("just_triggered")),
        move.get("band") in {"caution", "trigger", "trigger_hold", "extreme"}
        and not bool(move.get("release")),
        str(inflation.get("stage") or "off") != "off",
        str(bubble.get("tier") or "") in {"주의", "위험", "거품정점"},
        bool(tlh.get("active")),
        str(crisis.get("stage") or "peace") != "peace",
        bool(ammo.get("active") or ammo.get("just_created")),
        bool(reverse_vix.get("active")),
        str(cutloss.get("status") or "ok").casefold() not in {"ok", "normal"},
        bool(skew.get("active")),
    ]
    items = [
        ("팩터 순환", factor), ("모래시계", hourglass), ("휩소 필터", whipsaw),
        ("MOVE 밴드", move), ("인플레 특수", inflation), ("거품 Z", bubble),
        ("상시 TLH", tlh), ("위기 알파", crisis), ("Yellow 스냅샷", ammo),
        ("역VIX", reverse_vix), ("QLD 컷로스", cutloss), ("SKEW 감속", skew),
    ]
    return [
        {
            "감시": name,
            "상태": "발동" if is_active else "평시",
            "설명": item.get("label") or item.get("reason") or "—",
            "active": is_active,
        }
        for (name, item), is_active in zip(items, active)
    ]


inject_console_css()
st.title("📡 현재 전황")
st.caption("현재 시장·위기·포트폴리오·데이터 상태만 보여줍니다. 매매 판단은 전략·전술에서 확인하세요.")

try:
    console = _load_console()
except Exception as exc:
    st.error(f"현재 전황을 만들 수 없습니다: {exc}")
    render_page_link("pages/10_system_health.py", label="시스템 상태·복구 열기", icon="🩺")
    st.stop()

render_asof(console)
render_health_banner(console["health"], compact=True)

ctx = console["market_context"]
state = ctx["market_state"]
state_color = STATE_COLORS.get(state, STATE_COLORS["Unknown"])
st.markdown(
    f"""
    <div class="chronos-strip" style="border-left:8px solid {state_color}">
      <div style="font-size:1.65rem;font-weight:750">{state} · {ctx.get('label') or '상태 없음'}</div>
      <div class="chronos-muted">{ctx.get('active_rule') or '활성 규칙 없음'}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

primary = st.columns(4)
primary[0].metric("시장 상태", state)
primary[1].metric("경제 4분면", ctx.get("economic_quadrant") or "—")
primary[2].metric(
    "시장 기상",
    ctx.get("vix_weather") or "—",
    f"VIX {ctx['vix']:.2f}" if ctx.get("vix") is not None else None,
)
qqq_mdd = ctx.get("qqq_mdd")
primary[3].metric("QQQ MDD", f"{qqq_mdd * 100:.1f}%" if qqq_mdd is not None else "—")
secondary = st.columns(3)
secondary[0].metric("딥바이", ctx.get("gear_state") or "대기")
secondary[1].metric("위기 유형", ctx.get("crisis_type") or "평시")
secondary[2].metric("활성 전술", f"{len(ctx.get('active_overlays') or [])}개")

if ctx.get("active_overlays"):
    st.warning("현재 겹쳐 있는 상황: " + ", ".join(ctx["active_overlays"]))

st.subheader("포트폴리오 구조 상태")
render_structure_bar(console["portfolio"]["structure_blocks"])
band_rows = console["portfolio"]["asset_bands"]
departures = [r for r in band_rows if (r.get("status") or {}).get("code") != "IN_BAND"]
st.caption(f"밴드 확인 필요 {len(departures)}개 · 상세한 목표·행동은 포트폴리오에서 확인")
links = st.columns(3)
with links[0]:
    render_page_link("pages/01_strategy_tactics.py", label="상황별 전략 보기", icon="🧭")
with links[1]:
    render_page_link("pages/01_portfolio.py", label="자산별 밴드 보기", icon="💼")
with links[2]:
    render_page_link("pages/10_system_health.py", label="문제 확인·복구", icon="🩺")

st.divider()
with st.expander("⚖️ 실질 위험노출 (모델 가정 — 정적 팩터)", expanded=False):
    try:
        from analyzers.exposure import compute_exposure

        exposure = compute_exposure()
        if exposure.get("available"):
            ec = st.columns(5)
            ec[0].metric("실질 주식 β", f"{exposure['equity_beta']:.2f}")
            ec[1].metric("총노출", f"{exposure['gross']:.2f}x")
            ec[2].metric("듀레이션", f"{exposure['duration_yr']:.1f}년")
            ec[3].metric("금·실물", f"{exposure['gold_pct']:.1f}%")
            ec[4].metric("탄약", f"{exposure['cash_pct']:.1f}%")
            st.caption("정적 팩터 기반 관찰치이며 매매 격발에는 직접 연결되지 않습니다.")
        else:
            st.info(exposure.get("reason") or "위험노출을 계산할 수 없습니다.")
    except Exception as exc:
        st.warning(f"실질 위험노출 조회 실패: {exc}")

regime = console["regime"]
_risk_rows = _risk_monitor_rows(regime)
_risk_active = sum(bool(row["active"]) for row in _risk_rows)
with st.expander(
    "🛡️ 리스크 감시 상세 (12개" +
    (f" · ⚠️ {_risk_active}건 발동)" if _risk_active else " · 전부 평시)"),
    expanded=bool(_risk_active),
):
    st.dataframe(
        [{k: v for k, v in row.items() if k != "active"} for row in _risk_rows],
        width="stretch",
        hide_index=True,
    )

with st.expander("📈 거시 보조지표 — 거시·금리·금융스트레스", expanded=False):
    try:
        st.dataframe(_load_indicator_rows(), width="stretch", hide_index=True)
        st.caption("원천 관측일과 확보 시각을 함께 표시합니다. 오래된 값은 시스템 상태·복구에서 경고됩니다.")
    except Exception as exc:
        st.warning(f"거시 보조지표 조회 실패: {exc}")

with st.expander("📊 원시 시장자료 — 시장지표 / ETF 현황", expanded=False):
    try:
        tab_market, tab_etf = st.tabs(["시장지표", "포트폴리오 ETF"])
        with tab_market:
            st.dataframe(_load_indicator_rows(), width="stretch", hide_index=True)
        with tab_etf:
            st.dataframe(_load_etf_rows(), width="stretch", hide_index=True)
    except Exception as exc:
        st.warning(f"원시 시장자료 조회 실패: {exc}")
