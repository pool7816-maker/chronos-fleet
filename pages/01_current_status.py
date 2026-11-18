"""Phase 41 현재 전황 — 상태 확인 전용."""

from __future__ import annotations

from strategy_registry import production_policy_display_name

from datetime import date, datetime, timedelta

import streamlit as st

from analyzers.operations_console import build_operations_snapshot
from broker_refresh import read_refresh_marker
from platform_api_core import readonly_snapshot
from ui.console_components import (
    STATE_COLORS,
    inject_console_css,
    render_asof,
    render_health_banner,
    render_page_link,
    render_structure_bar,
)
from ui.portfolio_trim_panel import render_portfolio_trim


@st.cache_data(ttl=60, show_spinner=False)
def _load_console(refresh_key: str) -> dict:
    with readonly_snapshot() as scope:
        scope.connection.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        return build_operations_snapshot()


@st.cache_data(ttl=120, show_spinner=False)
def _load_quadrant_windows(as_of: str) -> list[dict]:
    from analyzers.period_analytics import get_quadrant_snapshot

    end = date.fromisoformat(as_of)
    specs = [
        ("현재", None),
        ("최근 1주 평균", 7),
        ("최근 1개월 평균", 30),
        ("최근 분기 평균", 90),
    ]
    rows = []
    for label, days in specs:
        period = None
        if days is not None:
            period = ((end - timedelta(days=days - 1)).isoformat(), end.isoformat())
        snap = get_quadrant_snapshot(
            target_date=as_of, period_avg=period, period_label=label)
        rows.append({
            "구간": label,
            "성장 점수": snap.get("growth"),
            "인플레 점수": snap.get("inflation"),
            "4분면": snap.get("quadrant_label"),
            "VIX": snap.get("vix"),
            "MOVE": snap.get("move"),
            "HY 스프레드": snap.get("hy"),
        })
    return rows


def _score_rule_text(keyword: str) -> str:
    from analyzers.period_analytics import INDICATOR_SCORE_RULES

    rule = INDICATOR_SCORE_RULES.get(keyword) or {}
    thresholds = list(rule.get("thresholds") or [])
    if keyword == "WTI_1M":
        thresholds = [value * 100.0 for value in thresholds]
        return " / ".join(f"{value:g}%" for value in thresholds)
    return " / ".join(f"{value:g}" for value in thresholds)


def _component_rows(quadrant: dict) -> list[dict]:
    rows = []
    for axis, key in (("성장", "components_growth"), ("인플레", "components_inflation")):
        for item in quadrant.get(key) or []:
            keyword = str(item.get("keyword") or "—")
            value = item.get("value")
            if keyword == "WTI_1M" and value is not None:
                value = value * 100.0
                value_label = f"{value:.2f}%"
            elif keyword == "ICSA" and value is not None:
                value_label = f"{value:,.0f}"
            else:
                value_label = f"{value:.3f}" if value is not None else "—"
            score = item.get("score")
            weight = item.get("weight")
            rows.append({
                "축": axis,
                "지표": keyword,
                "현재값": value_label,
                "구간 점수": score,
                "가중치%": weight * 100.0 if weight is not None else None,
                "점수×가중치": score * weight if score is not None and weight is not None else None,
                "점수 경계 3개": _score_rule_text(keyword),
            })
    return rows


@st.cache_data(ttl=120, show_spinner=False)
def _load_indicator_rows() -> list[dict]:
    from database import get_connection

    keys = ("VIX", "MOVE", "SKEW", "TNX", "USD/KRW", "STLFSI4", "T10YIE", "SAHM_RULE")
    con = get_connection()
    try:
        placeholders = ",".join("?" for _ in keys)
        rows = con.execute(
            f"""
            SELECT m.keyword,m.value,m.date,im.observation_date,im.retrieved_at,
                   im.source,im.source_series,im.fetch_status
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
    specs = {
        "VIX": ("VIX · 주식 변동성", "일간", 4),
        "MOVE": ("MOVE · 채권 변동성", "일간", 4),
        "SKEW": ("SKEW · 꼬리위험", "일간", 4),
        "TNX": ("미국 10년물 금리", "일간", 4),
        "USD/KRW": ("원·달러 환율", "일간", 4),
        "STLFSI4": ("금융스트레스지수", "주간", 14),
        "T10YIE": ("10년 기대인플레이션", "일간", 4),
        "SAHM_RULE": ("샴 룰", "월간 고용보고서", 75),
    }

    def _age(observation_date: object) -> int | None:
        try:
            return (date.today() - date.fromisoformat(str(observation_date)[:10])).days
        except (TypeError, ValueError):
            return None

    def _retrieved(value: object) -> str:
        try:
            parsed = datetime.fromisoformat(str(value))
            return parsed.strftime("%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            return str(value or "—")

    result = []
    for row in rows:
        keyword = str(row[0])
        label, cadence, grace_days = specs.get(keyword, (keyword, "원천 기준", 7))
        age = _age(row[3])
        freshness = (
            "⚪ 관측일 없음" if age is None else
            f"🟢 정상 · {age}일" if age <= grace_days else
            f"🟡 확인 · {age}일"
        )
        result.append({
            "지표": label,
            "키": keyword,
            "현재값": row[1],
            "발표주기": cadence,
            "신선도": freshness,
            "저장일": row[2],
            "원천 관측일": row[3],
            "확보 시각": _retrieved(row[4]),
            "원천": row[5] or "—",
            "원천 시리즈": row[6] or "—",
            "수집 상태": row[7] or "—",
        })
    return result


@st.cache_data(ttl=120, show_spinner=False)
def _load_etf_rows() -> list[dict]:
    from database import get_connection, kst_today

    con = get_connection()
    try:
        rows = con.execute(
            """
            SELECT ticker,price,ret_1m,ret_3m,ret_6m,mdd_52w,sma20_st,sma60_st,date
            FROM portfolio_etf
            WHERE date=(SELECT MAX(date) FROM portfolio_etf WHERE date<=?)
              AND (price_asof IS NULL OR price_asof<=?)
            ORDER BY ticker
            """,
            (kst_today().isoformat(), kst_today().isoformat()),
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


def _risk_monitor_rows(tactics: list[dict]) -> list[dict]:
    """단일 전술 레지스트리를 전황판용 공통 행으로 정규화한다."""
    rows = []
    for item in tactics:
        if not item["destination_enabled"]:
            continue
        evidence = item["evidence"]
        active = item["destination_active"]
        status = "발동" if active else "평시"
        detail = next(
            (str(evidence.get(key)) for key in ("label", "reason", "status", "stage", "tier")
             if evidence.get(key) not in (None, "")),
            "현재 격발 근거 없음",
        )
        if item["id"] == "cutloss" and evidence.get("evidence_status") != "CONFIRMED":
            status = "근거 확인 필요"
            active = False
            if evidence.get("evidence_status") != "RETAINED":
                detail = "완료 QQQ 세션의 추세 근거를 확인해야 합니다."
        rows.append({
            "감시": item["label"], "분류": item["category"],
            "상태": status,
            "적용 범위": production_policy_display_name(),
            "설명": detail,
            "active": active,
        })
    return rows


inject_console_css()
st.title("📡 현재 전황")
st.caption("현재 시장과 보유 상태를 확인합니다. 전환 검토와 주문 수량은 전략·전술에서 확인하세요.")

try:
    console = _load_console(read_refresh_marker(include_ledger=True)["key"])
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
weather = ctx.get("vix_weather_detail") or {}
primary[2].metric(
    "시장 기상",
    weather.get("label") or ctx.get("vix_weather") or "—",
    (
        f"VIX {ctx['vix']:.2f} · {weather.get('vix_band')}"
        if ctx.get("vix") is not None else None
    ),
)
qqq_mdd = ctx.get("qqq_mdd")
primary[3].metric("QQQ MDD", f"{qqq_mdd * 100:.1f}%" if qqq_mdd is not None else "—")
secondary = st.columns(3)
secondary[0].metric("딥바이", ctx.get("gear_state") or "대기")
secondary[1].metric("위기 유형", ctx.get("crisis_type") or "평시")
secondary[2].metric("활성 전술", f"{len(ctx.get('active_overlays') or [])}개")

if ctx.get("active_overlays"):
    st.warning("현재 겹쳐 있는 상황: " + ", ".join(ctx["active_overlays"]))
single_watch = ctx.get("single_confirmation_watch") or {}
if single_watch.get("active"):
    st.warning(
        f"{single_watch.get('label')}\n\n{single_watch.get('reason')}"
    )

render_portfolio_trim(console.get("portfolio_trim"))

quadrant_detail = ctx.get("economic_quadrant_detail") or {}
with st.expander("🧭 경제 4분면 산출 근거 · 현재/1주/1개월/분기 비교", expanded=False):
    growth = quadrant_detail.get("growth")
    inflation = quadrant_detail.get("inflation")
    st.markdown(
        f"**현재 판정:** 성장 `{growth:+.3f}` · 인플레 `{inflation:+.3f}` → "
        f"**{ctx.get('economic_quadrant') or '데이터 부족'}**"
        if growth is not None and inflation is not None
        else "현재 성장·인플레 점수가 부족합니다."
    )
    st.caption(
        "Q1은 성장 점수 > 0 이고 인플레 점수 > 0일 때입니다. 각 축은 아래 지표의 "
        "구간점수를 가중 평균한 뒤 -3~+3으로 환산합니다."
    )
    as_of = str((console.get("source_as_of") or {}).get("market") or "")
    try:
        if as_of:
            st.dataframe(_load_quadrant_windows(as_of), width="stretch", hide_index=True)
    except Exception as exc:
        st.warning(f"기간별 4분면 비교를 만들 수 없습니다: {exc}")
    component_rows = _component_rows(quadrant_detail)
    if component_rows:
        st.dataframe(component_rows, width="stretch", hide_index=True)
    st.caption(
        "현재값은 각 지표의 최신 가용 관측을 빠르게 반영하고, 1주·1개월·분기는 영업일 "
        "평균으로 판정의 지속성을 확인합니다. 둘 중 하나를 버리지 않고 함께 보는 방식이 "
        "단기 노이즈와 느린 월간지표의 혼합을 가장 잘 드러냅니다."
    )

with st.expander("🌦️ 시장 기상 기준 · VIX와 Layer 0", expanded=False):
    st.markdown(f"**현재:** {weather.get('label') or '—'} · {weather.get('reason') or '근거 없음'}")
    st.dataframe([
        {"표시": "🟢 순항", "VIX 기준": "20 미만", "추가 조건": "평시 운용"},
        {"표시": "🟡 경계", "VIX 기준": "20 이상~26 미만", "추가 조건": "Layer 0 조기경보 활성"},
        {"표시": "🟢 순항 유지", "VIX 기준": "20 이상~26 미만", "추가 조건": "Layer 0 비활성"},
        {"표시": "🟠 주의", "VIX 기준": "26 이상~38 미만", "추가 조건": "전시 대비"},
        {"표시": "🔴 태풍", "VIX 기준": "38 이상~48 미만", "추가 조건": "신규 매수 중지 원칙"},
        {"표시": "🚨 비상", "VIX 기준": "48 이상", "추가 조건": "딥바이 프로토콜 강제 검토"},
        {"표시": "🔵 반격", "VIX 기준": "20 미만 복귀", "추가 조건": "과거 경보 + QQQ 20·60일선 상향"},
    ], width="stretch", hide_index=True)
    st.caption("시장 기상은 변동성 환경 표시이며 VIX 하나만으로 매수·매도를 실행하지 않습니다.")

from ui.broker_current_portfolio_panel import load_current_view, render_current_cash, render_current_summary
from ui.broker_refresh_panel import watch_broker_publication

watch_broker_publication(st, key="status_broker_publication")
broker_view = load_current_view()
render_current_summary(st, broker_view)
render_current_cash(st, broker_view, details=False)

from analyzers.operations_console import _structure_blocks
from broker_current_portfolio import observed_usd_allocation
from ui.broker_current_portfolio_panel import display_policy_snapshot

st.subheader("증권사 보유 구조")
allocation = observed_usd_allocation(broker_view)
if allocation:
    policy_display = display_policy_snapshot(console["policy_snapshot"], allocation)
    render_structure_bar(_structure_blocks(policy_display))
    st.caption("증권사 USD 조회 비중 기준입니다.")
else:
    st.info("확인된 증권사 USD 자료가 모이면 보유 구조를 표시합니다.")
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

        exposure = compute_exposure(allocation["weights_pct"], allocation["cash_pct"]) if allocation else {}
        if exposure.get("available"):
            ec = st.columns(5)
            ec[0].metric("실질 주식 β", f"{exposure['equity_beta']:.2f}")
            ec[1].metric("총노출", f"{exposure['gross']:.2f}x")
            ec[2].metric("듀레이션", f"{exposure['duration_yr']:.1f}년")
            ec[3].metric("금·실물", f"{exposure['gold_pct']:.1f}%")
            ec[4].metric("조회 현금성 비중", f"{exposure['cash_pct']:.1f}%")
            st.caption("증권사 USD 조회 비중과 정적 팩터로 계산한 관찰치입니다.")
        else:
            st.info(exposure.get("reason") or "위험노출을 계산할 수 없습니다.")
    except Exception as exc:
        st.warning(f"실질 위험노출 조회 실패: {exc}")

_risk_rows = _risk_monitor_rows(console["tactics"])
_risk_active = sum(row["active"] for row in _risk_rows)
_risk_rows = sorted(_risk_rows, key=lambda row: (not row["active"], row["분류"], row["감시"]))
with st.expander(
    f"🛡️ 전술·리스크 감시 ({len(_risk_rows)}개" +
    f" · {_risk_active}건 발동)",
    expanded=bool(_risk_active),
):
    st.dataframe(
        [{k: v for k, v in row.items() if k != "active"} for row in _risk_rows],
        width="stretch",
        hide_index=True,
        height=min(680, 38 + len(_risk_rows) * 35),
    )

with st.expander("📈 거시 보조지표 — 거시·금리·금융스트레스", expanded=False):
    try:
        indicator_rows = _load_indicator_rows()
        by_key = {row["키"]: row for row in indicator_rows}
        cards = st.columns(4)
        for col, key in zip(cards, ("VIX", "MOVE", "SKEW", "TNX")):
            row = by_key.get(key) or {}
            value = row.get("현재값")
            suffix = "%" if key == "TNX" and value is not None else ""
            col.metric(key, f"{float(value):,.2f}{suffix}" if value is not None else "—")
            col.caption(f"{row.get('신선도') or '—'} · 관측 {row.get('원천 관측일') or '—'}")
        st.dataframe([
            {
                "지표": row["지표"], "현재값": row["현재값"],
                "발표주기": row["발표주기"], "신선도": row["신선도"],
                "원천 관측일": row["원천 관측일"],
            }
            for row in indicator_rows
        ], width="stretch", hide_index=True, height=318)
        st.caption("신선도는 지표별 발표주기를 반영한 화면 안내입니다. 실제 제한·차단 권한은 시스템 건강검사가 결정합니다.")
    except Exception as exc:
        st.warning(f"거시 보조지표 조회 실패: {exc}")

with st.expander("📊 원시 시장자료 — 시장지표 / ETF 현황", expanded=False):
    try:
        tab_market, tab_etf = st.tabs(["시장지표", "포트폴리오 ETF"])
        with tab_market:
            st.dataframe([
                {
                    "키": row["키"], "현재값": row["현재값"], "저장일": row["저장일"],
                    "원천 관측일": row["원천 관측일"], "확보 시각": row["확보 시각"],
                    "원천": row["원천"], "원천 시리즈": row["원천 시리즈"],
                    "수집 상태": row["수집 상태"],
                }
                for row in _load_indicator_rows()
            ], width="stretch", hide_index=True, height=318)
        with tab_etf:
            st.dataframe(_load_etf_rows(), width="stretch", hide_index=True)
    except Exception as exc:
        st.warning(f"원시 시장자료 조회 실패: {exc}")
