# ══════════════════════════════════════════════════════════════════════
# pages/03_history.py  v4.2
#
# 크로노스 함대 — 과거 기록
#
# Tab 1: 지표 트렌드      — VIX/HY/샴룰 등 시계열 차트
# Tab 2: 레짐 히스토리    — 레짐 판정 기록 + 히트맵
# Tab 3: 상관계수 트렌드  — ETF별 SPY 상관계수 변화
# Tab 4: CSV 소급 입력    — 과거 데이터 수동 입력
#
# 변경 이력:
#   v4.2  2026-04-10  투자 일지 탭 → 04_trades.py로 이전
#                     Tab5(CSV 소급) → Tab4로 번호 재정렬
#                     Tab3 상관계수 코드 중복 제거
# ══════════════════════════════════════════════════════════════════════

import json
import math
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from datetime import date, datetime, timedelta
from uuid import uuid4

from ui.recording_routes import legacy_writes_allowed
from database import get_connection, kst_today, save_market_indicator_rows
from config import (
    BUFFER_INDICATORS,
    CORR_BENCHMARK_EXCLUDED,
    CORR_GROUP,
    CORR_RULES,
    HY_THRESHOLDS,
    MACRO_THRESHOLDS,
    MOVE_THRESHOLDS,
    SAHM_THRESHOLDS,
    SENTIMENT_THRESHOLDS,
    SKEW_BRAKE,
    VIX_WEATHER,
)

st.title("📈 시장·전략 이력")

from market_input_taxonomy import BACKFILL_KEYWORDS as _BACKFILL_KEYWORDS


def _save_backfill_rows(
    rows: list[tuple[str, str, float]], *, memo: str = ""
) -> int:
    """허용된 지표만 lineage와 함께 원자적으로 소급 저장한다."""
    if not rows:
        raise ValueError("저장할 행이 없습니다.")
    for date_str, keyword, value in rows:
        date.fromisoformat(str(date_str))
        if keyword not in _BACKFILL_KEYWORDS:
            raise ValueError(f"허용되지 않은 지표: {keyword}")
        if not math.isfinite(float(value)):
            raise ValueError(f"유한한 숫자가 아닌 값: {keyword}={value}")
    run_id = f"manual_backfill_{uuid4().hex}"
    lineage = {
        (date_str, keyword): {
            "source": "manual_backfill",
            "source_series": keyword,
            "observation_date": date_str,
            "fetch_status": "ok",
            "derivation_version": "manual_backfill.v1",
            "inputs_json": {"memo": str(memo or "").strip()} if memo else {},
        }
        for date_str, keyword, _value in rows
    }
    return save_market_indicator_rows(
        rows,
        lineage=lineage,
        run_id=run_id,
        retrieved_at=datetime.now().astimezone().isoformat(timespec="seconds"),
    )

tab1, tab2, tab3, tab4 = st.tabs([
    "📈 지표 트렌드",
    "🗺️ 레짐 히스토리",
    "🔗 상관계수 트렌드",
    "📥 CSV 소급 입력",
])


# ──────────────────────────────────────────────
# 공통 헬퍼
# ──────────────────────────────────────────────
def _hex_to_rgba(hex_color: str, alpha: float = 0.1) -> str:
    """hex 색상을 rgba 문자열로 변환"""
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"

@st.cache_data(ttl=60)
def _load_indicator_history(keyword: str, days: int = 90) -> pd.DataFrame:
    """market_indicators에서 N일치 시계열 반환."""
    try:
        con = get_connection()
        df = pd.read_sql_query("""
            SELECT date, value FROM market_indicators
            WHERE keyword = ?
            ORDER BY date DESC LIMIT ?
        """, con, params=(keyword, days))
        con.close()
        if df.empty:
            return df
        df["date"] = pd.to_datetime(df["date"])
        return df.sort_values("date")
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=60)
def _load_regime_log(days: int = 90) -> pd.DataFrame:
    """regime_log에서 N일치 반환."""
    try:
        con = get_connection()
        df = pd.read_sql_query("""
            SELECT date, priority, label, active_rule,
                   qqq_mdd, vix, macro_light, vix_weather,
                   gear_state, action_items
            FROM regime_log
            ORDER BY date DESC LIMIT ?
        """, con, params=(days,))
        con.close()
        if df.empty:
            return df
        df["date"] = pd.to_datetime(df["date"])
        return df.sort_values("date")
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=60)
def _load_etf_corr_history(ticker: str, days: int = 90) -> pd.DataFrame:
    """portfolio_etf에서 상관계수 시계열 반환."""
    try:
        con = get_connection()
        df = pd.read_sql_query("""
            SELECT date, corr_21d, corr_63d, corr_252d
            FROM portfolio_etf
            WHERE ticker = ?
            ORDER BY date DESC LIMIT ?
        """, con, params=(ticker, days))
        con.close()
        if df.empty:
            return df
        df["date"] = pd.to_datetime(df["date"])
        return df.sort_values("date")
    except Exception:
        return pd.DataFrame()


# ══════════════════════════════════════════════
# Tab 1: 지표 트렌드
# ══════════════════════════════════════════════

with tab1:
    st.subheader("📈 시장 지표 트렌드")

    period_map = {"30일": 30, "60일": 60, "90일": 90, "180일": 180}
    period_label = st.selectbox("기간", list(period_map.keys()), index=1, key="t1_period")
    days = period_map[period_label]

    # ── 임계값은 config.py 기준으로 동적 구성 ────────────────────────
    # VIX: BUFFER_INDICATORS tiers (20, 30) + VIX_WEATHER.caution (35 or 변경값)
    _vix_tiers = sorted(set(
        [t["enter"] for ind in BUFFER_INDICATORS if ind["keyword"] == "VIX"
         for t in ind.get("tiers", [])]
        + [VIX_WEATHER["caution"]]
    ))
    # REAL_RATE: MACRO_THRESHOLDS.DFII10 기준
    _real_rate_tiers = sorted(filter(None, [
        MACRO_THRESHOLDS["DFII10"].get("neutral"),
        MACRO_THRESHOLDS["DFII10"].get("tight"),
    ]))

    INDICATOR_GROUPS = {
        "공포 지표": [
            ("VIX",        "공포지수",      "#e74c3c", _vix_tiers),
            ("MOVE",       "국채 변동성",   "#e67e22", [MOVE_THRESHOLDS["stable"], MOVE_THRESHOLDS["caution"], MOVE_THRESHOLDS["extreme"]]),
            ("SKEW",       "블랙스완",      "#9b59b6", [SKEW_BRAKE["release"], SKEW_BRAKE["trigger"]]),
        ],
        "신용 지표": [
            ("HY_SPREAD",  "HY 스프레드",   "#e74c3c", [HY_THRESHOLDS["stable"], HY_THRESHOLDS["caution"], HY_THRESHOLDS["danger"]]),
            ("IG_SPREAD",  "IG 스프레드",   "#3498db", []),
            ("STLFSI4",    "금융스트레스",  "#e67e22", [1.0, 2.0]),
        ],
        "경기 지표": [
            ("SAHM_RULE",  "샴 룰",         "#e74c3c", [SAHM_THRESHOLDS["watch"], SAHM_THRESHOLDS["recession"]]),
            ("T10Y2Y",     "장단기 금리차", "#3498db", [MACRO_THRESHOLDS["T10Y2Y"]["inversion"]]),
            ("UMCSENT",    "소비자심리",    "#27ae60", [SENTIMENT_THRESHOLDS["UMCSENT"]["danger"], SENTIMENT_THRESHOLDS["UMCSENT"]["normal"]]),
        ],
        "금리 지표": [
            ("TNX",        "10년물 금리",   "#e74c3c", [4.0, 4.5]),
            ("T10YIE",     "기대인플레이션","#e67e22", [MACRO_THRESHOLDS["T10YIE"]["anchor"], MACRO_THRESHOLDS["T10YIE"]["caution"]]),
            ("REAL_RATE",  "실질금리",      "#9b59b6", _real_rate_tiers),   # ★ config 연동
        ],
        "심리 지표": [
            ("FEAR_GREED", "Fear & Greed",  "#f39c12", [25, 75]),
            ("PC_EQUITY",  "주식 풋콜",     "#e74c3c", [0.75, 0.90]),
            ("USDKRW_ZSCORE","환율 Z-Score","#3498db", [1.5, 2.0]),
        ],
    }

    group_label = st.selectbox(
        "지표 그룹",
        list(INDICATOR_GROUPS.keys()),
        key="t1_group"
    )

    indicators_in_group = INDICATOR_GROUPS[group_label]

    for keyword, label_kr, color, thresholds in indicators_in_group:
        db_key = "GRID" if keyword == "FEAR_GREED" else keyword
        df = _load_indicator_history(db_key, days)

        if df.empty:
            st.caption(f"📭 {label_kr} ({keyword}): 데이터 없음")
            continue

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=df["date"], y=df["value"],
            mode="lines", name=label_kr,
            line=dict(color=color, width=2),
            fill="tozeroy",
            fillcolor=_hex_to_rgba(color, 0.1),
        ))

        threshold_colors = ["#f39c12", "#e74c3c", "#8e1c1c"]
        for i, th in enumerate(thresholds):
            tc = threshold_colors[min(i, len(threshold_colors)-1)]
            fig.add_hline(
                y=th, line_dash="dash",
                line_color=tc, line_width=1,
                annotation_text=f"  {th}",
                annotation_font_size=10,
            )

        fig.update_layout(
            title=f"{label_kr} ({keyword}) — 최근 {days}일",
            height=220,
            margin=dict(l=40, r=20, t=40, b=20),
            showlegend=False,
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(gridcolor="#f0f0f0"),
            yaxis=dict(gridcolor="#f0f0f0"),
        )
        st.plotly_chart(fig, width='stretch')

    st.markdown("---")

    # QQQ MDD 별도 표시
    st.markdown("**📉 QQQ 52주 MDD 트렌드**")
    try:
        con = get_connection()
        df_mdd = pd.read_sql_query("""
            SELECT date, mdd_52w FROM portfolio_etf
            WHERE ticker = 'QQQ'
            ORDER BY date DESC LIMIT ?
        """, con, params=(days,))
        con.close()

        if not df_mdd.empty:
            df_mdd["date"] = pd.to_datetime(df_mdd["date"])
            df_mdd = df_mdd.sort_values("date")

            fig_mdd = go.Figure()
            fig_mdd.add_trace(go.Scatter(
                x=df_mdd["date"], y=df_mdd["mdd_52w"],
                mode="lines", name="QQQ MDD",
                line=dict(color="#e74c3c", width=2),
                fill="tozeroy",
                fillcolor="rgba(231,76,60,0.1)",
            ))
            for lvl, lc in [(-10, "#f39c12"), (-20, "#e74c3c"), (-30, "#8e1c1c")]:
                fig_mdd.add_hline(
                    y=lvl, line_dash="dash", line_color=lc, line_width=1,
                    annotation_text=f"  {lvl}%", annotation_font_size=10,
                )
            fig_mdd.update_layout(
                title=f"QQQ 52주 MDD — 최근 {days}일",
                height=220,
                margin=dict(l=40, r=20, t=40, b=20),
                showlegend=False,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig_mdd, width='stretch')
        else:
            st.caption("QQQ MDD 데이터 없음")
    except Exception as e:
        st.error(f"QQQ MDD 로드 실패: {e}")


# ══════════════════════════════════════════════
# Tab 2: 레짐 히스토리
# ══════════════════════════════════════════════

with tab2:
    st.subheader("🗺️ 레짐 판정 히스토리")

    period_map2 = {"30일": 30, "60일": 60, "90일": 90, "180일": 180}
    period_label2 = st.selectbox("기간", list(period_map2.keys()), index=1, key="t2_period")
    days2 = period_map2[period_label2]

    df_regime = _load_regime_log(days2)

    if df_regime.empty:
        st.info("레짐 기록이 없습니다. 전황판에서 데이터를 수집해주세요.")
    else:
        # 레짐 히트맵 (priority 색상)
        priority_color = {0: "#fff3cd", 1: "#f8d7da", 2: "#f8d7da", 3: "#ffe5cc", 4: "#d4edda"}
        priority_label = {0: "L1 전시", 1: "L2 태풍", 2: "L3 폭풍", 3: "VIX경보", 4: "평시"}

        fig_regime = go.Figure()
        for p, color in priority_color.items():
            df_p = df_regime[df_regime["priority"] == p]
            if not df_p.empty:
                fig_regime.add_trace(go.Scatter(
                    x=df_p["date"], y=df_p["qqq_mdd"] * 100,
                    mode="markers",
                    marker=dict(color=color, size=8, line=dict(color="#999", width=0.5)),
                    name=priority_label.get(p, str(p)),
                ))

        # MDD 레벨 수평선
        for lvl, lc, txt in [(-10, "#f39c12", "-10%"), (-20, "#e74c3c", "-20%"), (-30, "#8e1c1c", "-30%")]:
            fig_regime.add_hline(
                y=lvl, line_dash="dash", line_color=lc, line_width=1,
                annotation_text=f"  {txt}", annotation_font_size=10,
            )

        fig_regime.update_layout(
            title=f"QQQ MDD × 레짐 판정 — 최근 {days2}일",
            yaxis_title="QQQ MDD (%)",
            height=350,
            margin=dict(l=40, r=120, t=40, b=20),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            legend=dict(x=1.01, y=1),
        )
        st.plotly_chart(fig_regime, width='stretch')

        # VIX 오버레이
        st.markdown("**📊 VIX 트렌드 오버레이**")
        fig_vix = go.Figure()
        df_vix_r = df_regime.dropna(subset=["vix"])
        if not df_vix_r.empty:
            fig_vix.add_trace(go.Scatter(
                x=df_vix_r["date"], y=df_vix_r["vix"],
                mode="lines", name="VIX",
                line=dict(color="#e74c3c", width=2),
            ))
            for lvl, lc in [(25, "#f39c12"), (35, "#e74c3c")]:
                fig_vix.add_hline(
                    y=lvl, line_dash="dash", line_color=lc, line_width=1,
                    annotation_text=f"  {lvl}", annotation_font_size=10,
                )
            fig_vix.update_layout(
                height=200,
                margin=dict(l=40, r=20, t=20, b=20),
                showlegend=False,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig_vix, width='stretch')

        # 레짐 로그 테이블
        st.markdown("**📋 레짐 판정 기록**")
        df_show = df_regime[["date", "label", "active_rule", "qqq_mdd", "vix",
                              "macro_light", "vix_weather", "gear_state"]].copy()
        df_show["qqq_mdd"] = df_show["qqq_mdd"].map(
            lambda v: f"{v*100:.1f}%" if pd.notna(v) else "N/A"
        )
        df_show["vix"] = df_show["vix"].map(
            lambda v: f"{v:.2f}" if pd.notna(v) else "N/A"
        )
        df_show["date"] = df_show["date"].dt.strftime("%Y-%m-%d")
        df_show.columns = ["날짜", "레짐", "발동룰", "QQQ MDD", "VIX", "거시신호", "VIX기상", "기어"]
        st.dataframe(df_show.sort_values("날짜", ascending=False),
                     width='stretch', hide_index=True)


# ══════════════════════════════════════════════
# Tab 3: 상관계수 트렌드
# ══════════════════════════════════════════════

with tab3:
    st.subheader("🔗 ETF별 SPY 상관계수 트렌드")

    CORR_TICKERS = [
        ticker for ticker in CORR_GROUP
        if ticker not in CORR_BENCHMARK_EXCLUDED
    ]
    CORR_COLORS  = {
        "RSSB": "#378ADD", "KMLM": "#1D9E75", "EDV": "#BA7517",
        "CTA":  "#9b59b6", "GDE": "#e67e22",  "RSSY": "#27ae60",
        "AVUV": "#e74c3c",
    }

    period_map3   = {"30일": 30, "60일": 60, "90일": 90, "180일": 180}
    period_label3 = st.selectbox("기간", list(period_map3.keys()), index=1, key="t3_period")
    days3         = period_map3[period_label3]

    window_label = st.selectbox(
        "상관계수 기간",
        ["21일 (단기)", "63일 (중기)", "252일 (장기)"],
        index=1, key="t3_window"
    )
    window_col = {
        "21일 (단기)":  "corr_21d",
        "63일 (중기)":  "corr_63d",
        "252일 (장기)": "corr_252d",
    }[window_label]

    # 전체 티커 한 차트
    fig_corr = go.Figure()
    try:
        con = get_connection()
        placeholders = ",".join(["?"] * len(CORR_TICKERS))
        df_all_corr = pd.read_sql_query(f"""
            SELECT date, ticker, corr_21d, corr_63d, corr_252d
            FROM portfolio_etf
            WHERE ticker IN ({placeholders})
            ORDER BY date DESC
        """, con, params=CORR_TICKERS)
        con.close()

        if not df_all_corr.empty:
            df_all_corr["date"] = pd.to_datetime(df_all_corr["date"])
            cutoff_date = pd.Timestamp.today() - pd.Timedelta(days=days3)
            df_all_corr = df_all_corr[df_all_corr["date"] >= cutoff_date]

            for ticker in CORR_TICKERS:
                df_c = df_all_corr[df_all_corr["ticker"] == ticker].sort_values("date")
                if not df_c.empty and window_col in df_c.columns:
                    df_c = df_c.dropna(subset=[window_col])
                    if not df_c.empty:
                        fig_corr.add_trace(go.Scatter(
                            x=df_c["date"], y=df_c[window_col],
                            mode="lines", name=ticker,
                            line=dict(color=CORR_COLORS.get(ticker, "#888"), width=2),
                        ))
    except Exception as e:
        st.error(f"데이터 로드 실패: {e}")

    # 경계선
    _danger_corr = float(CORR_RULES["stacking"]["caution"][0])
    _caution_corr = float(CORR_RULES["stacking"]["normal"][0])
    _negative_corr = -float(CORR_RULES["alternative"]["normal_max"])
    for th, lc, txt in [
        (_danger_corr, "#e74c3c", f"위험({_danger_corr:.2f})"),
        (_caution_corr, "#f39c12", f"주의({_caution_corr:.2f})"),
        (0.0,  "#3498db", "중립(0)"),
        (_negative_corr, "#9b59b6", f"역상관({_negative_corr:.2f})"),
    ]:
        fig_corr.add_hline(
            y=th, line_dash="dash", line_color=lc, line_width=1,
            annotation_text=f"  {txt}", annotation_font_size=10,
        )

    fig_corr.update_layout(
        title=f"SPY 대비 롤링 상관계수 ({window_label}) — 최근 {days3}일",
        height=400,
        margin=dict(l=40, r=120, t=40, b=20),
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        yaxis=dict(range=[-1.1, 1.1], gridcolor="#f0f0f0"),
        xaxis=dict(gridcolor="#f0f0f0"),
        legend=dict(x=1.01, y=1),
    )
    st.plotly_chart(fig_corr, width='stretch')

    # 최신 상관계수 요약 테이블
    st.markdown("**📊 최신 상관계수 요약**")
    try:
        con = get_connection()
        placeholders = ",".join(["?"] * len(CORR_TICKERS))
        df_latest_corr = pd.read_sql_query(f"""
            SELECT ticker, corr_21d, corr_63d, corr_252d
            FROM portfolio_etf
            WHERE ticker IN ({placeholders})
            AND date = (SELECT MAX(date) FROM portfolio_etf WHERE date<=?)
        """, con, params=(*CORR_TICKERS, kst_today().isoformat()))
        con.close()

        if not df_latest_corr.empty:
            def _color_corr(val):
                try:
                    v = float(val)
                    danger = float(CORR_RULES["stacking"]["caution"][0])
                    caution = float(CORR_RULES["stacking"]["normal"][0])
                    negative = -float(CORR_RULES["alternative"]["normal_max"])
                    if v > danger: return "background-color: #f8d7da"
                    if v > caution: return "background-color: #fff3cd"
                    if v < negative: return "background-color: #d4edda"
                except (TypeError, ValueError): pass
                return ""

            df_latest_corr.columns = ["티커", "21일", "63일", "252일"]
            styled = (
                df_latest_corr.style
                .map(_color_corr, subset=["21일", "63일", "252일"])
                .format("{:.3f}", subset=["21일", "63일", "252일"])
                .set_properties(**{"text-align": "center"})
            )
            st.dataframe(styled, width='stretch', hide_index=True)
        else:
            st.caption("상관계수 데이터 없음")
    except Exception as e:
        st.error(f"상관계수 테이블 로드 실패: {e}")


# ══════════════════════════════════════════════
# Tab 4: CSV 소급 입력  (구 Tab 5)
# ══════════════════════════════════════════════

with tab4:
    st.subheader("📥 CSV 소급 입력")
    st.caption(
        "자동 수집의 역사 공백을 지정 지표로만 보정합니다. "
        "저장 시 수동 보정 lineage를 함께 남기며, 현재 시점 값은 수집 화면을 우선하세요."
    )

    if not legacy_writes_allowed():
        st.info("과거 지표 보정·CSV 반영은 PC 정비 도구에서 계획과 원본을 대조한 뒤 진행하세요. 이 조회 화면에서는 저장하지 않습니다.")

    input_method = st.radio(
        "입력 방식",
        ["직접 입력", "CSV 파일 업로드"],
        horizontal=True,
        key="t4_method"
    )

    if input_method == "직접 입력":
        st.markdown("**단건 입력**")
        with st.form("form_manual_indicator"):
            col1, col2, col3 = st.columns(3)
            with col1:
                m_date = st.date_input(
                    "날짜", value=kst_today() - timedelta(days=1),
                    max_value=kst_today())
            with col2:
                m_keyword = st.selectbox(
                    "지표",
                    list(_BACKFILL_KEYWORDS),
                    format_func=lambda key: f"{_BACKFILL_KEYWORDS[key]} ({key})",
                    key="t4_keyword"
                )
            with col3:
                m_value = st.number_input("값", step=0.01, key="t4_value")

            m_memo = st.text_input("메모", key="t4_memo")
            submitted4 = st.form_submit_button("💾 저장", disabled=not legacy_writes_allowed())

            if submitted4:
                try:
                    _save_backfill_rows([
                        (m_date.isoformat(), m_keyword, float(m_value)),
                    ], memo=m_memo)
                except Exception as e:
                    st.error(f"저장 실패: {e}")
                else:
                    st.cache_data.clear()
                    st.success(f"✅ 저장: {m_date} {m_keyword} = {m_value}")
                    st.rerun()

    else:
        st.markdown("**CSV 파일 업로드**")
        st.caption("CSV 형식: `date,keyword,value` (헤더 필수)")

        uploaded = st.file_uploader("CSV 파일 선택", type=["csv"], key="t4_upload")
        if uploaded:
            try:
                df_csv = pd.read_csv(uploaded)
                st.dataframe(df_csv.head(10), width='stretch')
                st.markdown(f"총 {len(df_csv)}행 감지")

                if st.button("💾 전체 저장", key="t4_save_csv", disabled=not legacy_writes_allowed()):
                    required = {"date", "keyword", "value"}
                    if not required.issubset(df_csv.columns):
                        raise ValueError("CSV에 date, keyword, value 헤더가 모두 필요합니다.")
                    data_to_insert = [
                        (
                            date.fromisoformat(str(row["date"])[:10]).isoformat(),
                            str(row["keyword"]).strip().upper(),
                            float(row["value"]),
                        )
                        for _, row in df_csv.iterrows()
                    ]
                    invalid = sorted({
                        keyword for _date, keyword, _value in data_to_insert
                        if keyword not in _BACKFILL_KEYWORDS
                    })
                    if invalid:
                        raise ValueError("허용되지 않은 지표: " + ", ".join(invalid))
                    _save_backfill_rows(data_to_insert)
                    st.cache_data.clear()
                    st.success(f"✅ {len(data_to_insert)}건 저장 완료")
                    st.rerun()

            except Exception as e:
                st.error(f"CSV 처리 실패: {e}")

    st.markdown("---")

    st.markdown("**최근 저장된 지표 (최신 20건)**")
    try:
        con = get_connection()
        df_recent = pd.read_sql_query("""
            SELECT date, keyword, value, created_at
            FROM market_indicators
            ORDER BY created_at DESC LIMIT 20
        """, con)
        con.close()
        if not df_recent.empty:
            df_recent.columns = ["날짜", "키워드", "값", "저장시각"]
            st.dataframe(df_recent, width='stretch', hide_index=True)
    except Exception as e:
        st.error(f"최근 지표 로드 실패: {e}")
