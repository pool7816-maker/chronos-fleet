# ══════════════════════════════════════════════════════════════════════
# pages/03_history.py
#
# 크로노스 함대 — 과거 기록 + 투자 일지
#
# Tab 1: 지표 트렌드      — VIX/HY/샴룰 등 시계열 차트
# Tab 2: 레짐 히스토리    — 레짐 판정 기록 + 히트맵
# Tab 3: 상관계수 트렌드  — ETF별 SPY 상관계수 변화
# Tab 4: 투자 일지        — 매매 일지 + 정기 리뷰
# Tab 5: CSV 소급 입력    — 과거 데이터 수동 입력
#
# 사용법:
#   streamlit run app.py 후 사이드바에서 접근
# ══════════════════════════════════════════════════════════════════════

import sqlite3
import json
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from datetime import date, timedelta

from database import DB_PATH, get_connection

st.title("📅 과거 기록 + 투자 일지")

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📈 지표 트렌드",
    "🗺️ 레짐 히스토리",
    "🔗 상관계수 트렌드",
    "📓 투자 일지",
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

    # 기간 선택
    period_map = {"30일": 30, "60일": 60, "90일": 90, "180일": 180}
    period_label = st.selectbox("기간", list(period_map.keys()), index=1, key="t1_period")
    days = period_map[period_label]


    # 지표 그룹 정의
    INDICATOR_GROUPS = {
        "공포 지표": [
            ("VIX",        "공포지수",      "#e74c3c", [20, 30, 35]),
            ("MOVE",       "국채 변동성",   "#e67e22", [105, 115, 140]),
            ("SKEW",       "블랙스완",      "#9b59b6", [130, 145]),
        ],
        "신용 지표": [
            ("HY_SPREAD",  "HY 스프레드",   "#e74c3c", [3.5, 5.0, 6.0]),
            ("IG_SPREAD",  "IG 스프레드",   "#3498db", []),
            ("STLFSI4",    "금융스트레스",  "#e67e22", [1.0, 2.0]),
        ],
        "경기 지표": [
            ("SAHM_RULE",  "샴 룰",         "#e74c3c", [0.25, 0.5]),
            ("T10Y2Y",     "장단기 금리차", "#3498db", [0.0]),
            ("UMCSENT",    "소비자심리",    "#27ae60", [55, 60]),
        ],
        "금리 지표": [
            ("TNX",        "10년물 금리",   "#e74c3c", [4.0, 4.5]),
            ("T10YIE",     "기대인플레이션","#e67e22", [2.5, 2.7]),
            ("REAL_RATE",  "실질금리",      "#9b59b6", [1.5, 2.5]),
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
        # FEAR_GREED → GRID로 DB 조회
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

        # 임계값 수평선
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
        st.plotly_chart(fig, use_container_width=True)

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
                mode="lines", fill="tozeroy",
                line=dict(color="#e74c3c", width=2),
                fillcolor="rgba(231,76,60,0.1)",
            ))
            for level, label_l, lc in [
                (-10, "-10% (1단계)", "#f39c12"),
                (-15, "-15% (경보)",  "#e67e22"),
                (-20, "-20% (2단계)", "#e74c3c"),
                (-30, "-30% (3단계)", "#8e1c1c"),
            ]:
                fig_mdd.add_hline(
                    y=level, line_dash="dash",
                    line_color=lc, line_width=1,
                    annotation_text=f"  {label_l}",
                    annotation_font_size=10,
                )
            fig_mdd.update_layout(
                height=250,
                margin=dict(l=40, r=20, t=20, b=20),
                showlegend=False,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                xaxis=dict(gridcolor="#f0f0f0"),
                yaxis=dict(gridcolor="#f0f0f0", ticksuffix="%"),
            )
            st.plotly_chart(fig_mdd, use_container_width=True)
    except Exception as e:
        st.error(f"QQQ MDD 로드 실패: {e}")


# ══════════════════════════════════════════════
# Tab 2: 레짐 히스토리
# ══════════════════════════════════════════════

with tab2:
    st.subheader("🗺️ 레짐 판정 히스토리")

    period_map2 = {"30일": 30, "60일": 60, "90일": 90}
    period2 = st.selectbox("기간", list(period_map2.keys()), index=1, key="t2_period")
    days2 = period_map2[period2]

    df_regime = _load_regime_log(days2)

    if df_regime.empty:
        st.info("레짐 기록이 없습니다. 대시보드에서 데이터를 수집해주세요.")
    else:
        # 레짐 히트맵 (날짜별 priority)
        priority_map = {
            0: ("🟡 Level1",    "#fff3cd"),
            1: ("🔴 Level2",    "#f8d7da"),
            2: ("🔴 Level3",    "#f5c6cb"),
            3: ("🟠 VIX경보",   "#ffe5cc"),
            4: ("🟢 평시",      "#d4edda"),
        }

        # 최근 레짐 요약 테이블
        st.markdown("**📋 레짐 판정 기록**")
        display_cols = ["date", "label", "active_rule", "qqq_mdd", "vix", "macro_light", "vix_weather"]
        df_display = df_regime[display_cols].copy()
        df_display["date"] = df_display["date"].dt.strftime("%Y-%m-%d")
        df_display["qqq_mdd"] = df_display["qqq_mdd"].map(
            lambda x: f"{x*100:.1f}%" if x is not None else "N/A"
        )
        df_display["vix"] = df_display["vix"].map(
            lambda x: f"{x:.2f}" if x is not None else "N/A"
        )
        df_display.columns = ["날짜", "레짐", "발동 룰", "QQQ MDD", "VIX", "거시신호등", "VIX기상도"]
        st.dataframe(df_display.tail(30), use_container_width=True, hide_index=True)

        st.markdown("---")

        # QQQ MDD + 레짐 색상 오버레이 차트
        st.markdown("**📉 QQQ MDD + 레짐 오버레이**")
        fig_reg = go.Figure()

        # QQQ MDD 라인
        df_valid = df_regime.dropna(subset=["qqq_mdd"])
        if not df_valid.empty:
            fig_reg.add_trace(go.Scatter(
                x=df_valid["date"],
                y=df_valid["qqq_mdd"] * 100,
                mode="lines",
                name="QQQ MDD (%)",
                line=dict(color="#3498db", width=2),
            ))

            # 레짐별 배경색 구간
            colors_reg = {4: "rgba(212,237,218,0.3)", 3: "rgba(255,229,204,0.4)",
                          0: "rgba(255,243,205,0.5)", 1: "rgba(248,215,218,0.5)",
                          2: "rgba(245,198,203,0.6)"}
            prev_date = None
            prev_p = None
            for _, row in df_valid.iterrows():
                if prev_date is not None and prev_p is not None:
                    fig_reg.add_vrect(
                        x0=prev_date, x1=row["date"],
                        fillcolor=colors_reg.get(prev_p, "rgba(0,0,0,0)"),
                        opacity=0.5, layer="below", line_width=0,
                    )
                prev_date = row["date"]
                prev_p = row["priority"]

        for level, label_l, lc in [
            (-10, "-10%", "#f39c12"),
            (-20, "-20%", "#e74c3c"),
            (-30, "-30%", "#8e1c1c"),
        ]:
            fig_reg.add_hline(
                y=level, line_dash="dash",
                line_color=lc, line_width=1,
                annotation_text=f"  {label_l}",
                annotation_font_size=10,
            )

        fig_reg.update_layout(
            height=300,
            margin=dict(l=40, r=20, t=20, b=20),
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            yaxis=dict(ticksuffix="%", gridcolor="#f0f0f0"),
            xaxis=dict(gridcolor="#f0f0f0"),
        )
        st.plotly_chart(fig_reg, use_container_width=True)

        st.markdown("---")

        # VIX 트렌드
        st.markdown("**😨 VIX 트렌드**")
        df_vix_reg = df_regime.dropna(subset=["vix"])
        if not df_vix_reg.empty:
            fig_vix = go.Figure()
            fig_vix.add_trace(go.Scatter(
                x=df_vix_reg["date"], y=df_vix_reg["vix"],
                mode="lines", fill="tozeroy",
                line=dict(color="#e74c3c", width=2),
                fillcolor="rgba(231,76,60,0.1)",
            ))
            for th, lc, txt in [
                (25, "#f39c12", "경계(25)"),
                (35, "#e74c3c", "태풍(35)"),
                (40, "#8e1c1c", "역VIX(40)"),
            ]:
                fig_vix.add_hline(
                    y=th, line_dash="dash", line_color=lc, line_width=1,
                    annotation_text=f"  {txt}", annotation_font_size=10,
                )
            fig_vix.update_layout(
                height=220,
                margin=dict(l=40, r=20, t=20, b=20),
                showlegend=False,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                xaxis=dict(gridcolor="#f0f0f0"),
                yaxis=dict(gridcolor="#f0f0f0"),
            )
            st.plotly_chart(fig_vix, use_container_width=True)


# ══════════════════════════════════════════════
# Tab 3: 상관계수 트렌드
# ══════════════════════════════════════════════

with tab3:
    st.subheader("🔗 ETF 상관계수 트렌드 (vs SPY)")

    period_map3 = {"30일": 30, "60일": 60, "90일": 90, "180일": 180}
    period3 = st.selectbox("기간", list(period_map3.keys()), index=1, key="t3_period")
    days3 = period_map3[period3]

    CORR_TICKERS = ["RSSB", "KMLM", "EDV", "CTA", "GDE", "RSSY", "AVUV"]
    CORR_COLORS  = {
        "RSSB": "#e74c3c", "KMLM": "#27ae60", "EDV": "#3498db",
        "CTA":  "#9b59b6", "GDE":  "#f39c12", "RSSY": "#1abc9c",
        "AVUV": "#e67e22",
    }

    window_label = st.radio(
        "상관계수 기간",
        ["21일 (단기)", "63일 (중기)", "252일 (장기)"],
        horizontal=True,
        key="t3_window"
    )
    window_col = {
        "21일 (단기)": "corr_21d",
        "63일 (중기)": "corr_63d",
        "252일 (장기)": "corr_252d",
    }[window_label]

    # ── 1. fig_corr 먼저 생성 ──────────────────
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

    # ── 2. 경계선 추가 ─────────────────────────
    for th, lc, txt in [
        (0.85, "#e74c3c", "위험(0.85)"),
        (0.40, "#f39c12", "주의(0.40)"),
        (0.0,  "#3498db", "중립(0)"),
        (-0.20,"#9b59b6", "역상관(-0.20)"),
    ]:
        fig_corr.add_hline(
            y=th, line_dash="dash", line_color=lc, line_width=1,
            annotation_text=f"  {txt}", annotation_font_size=10,
        )

    # ── 3. layout + 렌더링 ────────────────────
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
    st.plotly_chart(fig_corr, use_container_width=True)

    # ── 4. 최신 상관계수 요약 테이블 ──────────
    st.markdown("**📊 최신 상관계수 요약**")
    try:
        con = get_connection()
        df_latest_corr = pd.read_sql_query("""
            SELECT ticker, corr_21d, corr_63d, corr_252d
            FROM portfolio_etf
            WHERE ticker IN ('RSSB','KMLM','EDV','CTA','GDE','RSSY','AVUV')
            AND date = (SELECT MAX(date) FROM portfolio_etf)
        """, con)
        con.close()

        if not df_latest_corr.empty:
            def _color_corr(val):
                try:
                    v = float(val)
                    if v > 0.85:  return "background-color: #f8d7da"
                    if v > 0.40:  return "background-color: #fff3cd"
                    if v < -0.20: return "background-color: #d4edda"
                except: pass
                return ""

            df_latest_corr.columns = ["티커", "21일", "63일", "252일"]
            styled = (
                df_latest_corr.style
                .map(_color_corr, subset=["21일", "63일", "252일"])
                .format("{:.3f}", subset=["21일", "63일", "252일"])
                .set_properties(**{"text-align": "center"})
            )
            st.dataframe(styled, use_container_width=True, hide_index=True)
    except Exception as e:
        st.error(f"상관계수 테이블 로드 실패: {e}")

# 전체 티커 한 차트에
    fig_corr = go.Figure()
    try:
        con = get_connection()
        # IN 구문을 사용해 한 번에 로드
        placeholders = ",".join(["?"] * len(CORR_TICKERS))
        query = f"""
            SELECT date, ticker, corr_21d, corr_63d, corr_252d
            FROM portfolio_etf
            WHERE ticker IN ({placeholders})
            ORDER BY date DESC
        """
        df_all_corr = pd.read_sql_query(query, con, params=CORR_TICKERS)
        con.close()
        
        if not df_all_corr.empty:
            df_all_corr["date"] = pd.to_datetime(df_all_corr["date"])
            # 가져온 데이터를 날짜 범위(최근 N일)로 필터링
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


# ══════════════════════════════════════════════
# Tab 4: 투자 일지
# ══════════════════════════════════════════════

with tab4:
    st.subheader("📓 투자 일지")

    # trade_journal 테이블 생성 (없으면)
    try:
        con = get_connection()
        con.execute("""
            CREATE TABLE IF NOT EXISTS trade_journal (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                date         TEXT NOT NULL,
                ticker       TEXT,
                review_type  TEXT,
                intent       TEXT,
                expected     TEXT,
                market_context TEXT,
                actual_result  TEXT,
                error_found  TEXT,
                lesson       TEXT,
                created_at   TEXT DEFAULT (datetime('now','localtime')),
                updated_at   TEXT DEFAULT (datetime('now','localtime'))
            )
        """)
        con.commit()
        con.close()
    except Exception as e:
        st.error(f"테이블 생성 실패: {e}")

    journal_tab = st.radio(
        "보기",
        ["✍️ 새 일지 작성", "📋 일지 목록", "🔍 정기 리뷰"],
        horizontal=True,
        key="t4_mode"
    )

    # ── 새 일지 작성 ──────────────────────────
    if journal_tab == "✍️ 새 일지 작성":
        st.markdown("**새 투자 일지 작성**")

        with st.form("form_journal"):
            col1, col2, col3 = st.columns(3)
            with col1:
                j_date = st.date_input("날짜", value=date.today())
            with col2:
                j_ticker = st.text_input("연관 티커 (없으면 공백)")
            with col3:
                j_type = st.selectbox(
                    "리뷰 유형",
                    ["trade", "monthly", "quarterly", "semi", "annual"],
                    format_func=lambda x: {
                        "trade":     "매매 일지",
                        "monthly":   "월간 리뷰",
                        "quarterly": "분기 리뷰",
                        "semi":      "반기 리뷰",
                        "annual":    "연간 리뷰",
                    }.get(x, x)
                )

            j_intent   = st.text_area("매매 의도 / 작성 배경", height=80)
            j_expected = st.text_area("예상 효과 / 목표", height=80)
            j_result   = st.text_area("실제 결과 (나중에 채워도 됨)", height=80)
            j_error    = st.text_area("발견된 오류 / 실수", height=60)
            j_lesson   = st.text_area("교훈 / 다음에 다를 점", height=60)

            # 현재 레짐 스냅샷 자동 첨부
            try:
                con = get_connection()
                snap = con.execute("""
                    SELECT qqq_mdd, vix, macro_light, vix_weather, label
                    FROM regime_log ORDER BY date DESC LIMIT 1
                """).fetchone()
                con.close()
                if snap:
                    market_ctx = json.dumps({
                        "qqq_mdd":    snap[0],
                        "vix":        snap[1],
                        "macro_light":snap[2],
                        "vix_weather":snap[3],
                        "label":      snap[4],
                    }, ensure_ascii=False)
                else:
                    market_ctx = "{}"
            except Exception:
                market_ctx = "{}"

            st.caption(f"📸 자동 레짐 스냅샷: {market_ctx}")

            submitted = st.form_submit_button("💾 일지 저장")
            if submitted:
                try:
                    con = get_connection()
                    con.execute("""
                        INSERT INTO trade_journal
                        (date, ticker, review_type, intent, expected,
                         market_context, actual_result, error_found, lesson)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        j_date.isoformat(),
                        j_ticker or None,
                        j_type,
                        j_intent,
                        j_expected,
                        market_ctx,
                        j_result,
                        j_error,
                        j_lesson,
                    ))
                    con.commit()
                    con.close()
                    st.success(f"✅ 일지 저장 완료 ({j_date} / {j_type})")
                    st.rerun()
                except Exception as e:
                    st.error(f"저장 실패: {e}")

    # ── 일지 목록 ──────────────────────────────
    elif journal_tab == "📋 일지 목록":
        st.markdown("**투자 일지 목록**")

        type_filter = st.selectbox(
            "유형 필터",
            ["전체", "trade", "monthly", "quarterly", "semi", "annual"],
            format_func=lambda x: "전체" if x == "전체" else {
                "trade": "매매 일지", "monthly": "월간 리뷰",
                "quarterly": "분기 리뷰", "semi": "반기 리뷰",
                "annual": "연간 리뷰",
            }.get(x, x),
            key="t4_type_filter"
        )

        try:
            con = get_connection()
            if type_filter == "전체":
                df_j = pd.read_sql_query("""
                    SELECT id, date, ticker, review_type, intent, lesson, created_at
                    FROM trade_journal ORDER BY date DESC LIMIT 50
                """, con)
            else:
                df_j = pd.read_sql_query("""
                    SELECT id, date, ticker, review_type, intent, lesson, created_at
                    FROM trade_journal WHERE review_type = ?
                    ORDER BY date DESC LIMIT 50
                """, con, params=(type_filter,))
            con.close()

            if df_j.empty:
                st.info("일지가 없습니다. '새 일지 작성'에서 첫 일지를 작성해주세요.")
            else:
                type_kr = {"trade": "매매", "monthly": "월간",
                           "quarterly": "분기", "semi": "반기", "annual": "연간"}
                df_j["review_type"] = df_j["review_type"].map(
                    lambda x: type_kr.get(x, x)
                )
                df_j.columns = ["ID", "날짜", "티커", "유형", "의도", "교훈", "작성일"]
                st.dataframe(df_j, use_container_width=True, hide_index=True)

                # 상세 보기
                st.markdown("**상세 보기**")
                selected_id = st.number_input(
                    "ID 입력", min_value=1, step=1, key="t4_detail_id"
                )
                if st.button("📖 상세 보기", key="t4_detail_btn"):
                    con = get_connection()
                    row = con.execute("""
                        SELECT * FROM trade_journal WHERE id = ?
                    """, (selected_id,)).fetchone()
                    con.close()
                    if row:
                        cols_detail = [
                            "id", "date", "ticker", "review_type",
                            "intent", "expected", "market_context",
                            "actual_result", "error_found", "lesson",
                            "created_at", "updated_at"
                        ]
                        st.markdown(f"**날짜:** {row[1]}  |  **티커:** {row[2] or '없음'}  |  **유형:** {row[3]}")
                        st.markdown(f"**의도:** {row[4]}")
                        st.markdown(f"**예상:** {row[5]}")
                        st.markdown(f"**결과:** {row[7]}")
                        st.markdown(f"**오류:** {row[8]}")
                        st.markdown(f"**교훈:** {row[9]}")
                        try:
                            ctx = json.loads(row[6] or "{}")
                            if ctx:
                                st.json(ctx)
                        except Exception:
                            pass
                    else:
                        st.warning(f"ID {selected_id} 일지를 찾을 수 없습니다.")

        except Exception as e:
            st.error(f"일지 로드 실패: {e}")

    # ── 정기 리뷰 ──────────────────────────────
    elif journal_tab == "🔍 정기 리뷰":
        st.markdown("**정기 리뷰 현황**")
        st.caption("월간/분기/반기/연간 리뷰 작성 현황을 확인합니다.")

        try:
            con = get_connection()
            df_review = pd.read_sql_query("""
                SELECT review_type,
                       COUNT(*) as count,
                       MAX(date) as last_date
                FROM trade_journal
                WHERE review_type != 'trade'
                GROUP BY review_type
                ORDER BY last_date DESC
            """, con)
            con.close()

            if df_review.empty:
                st.info("정기 리뷰 기록이 없습니다.")
            else:
                type_kr = {"monthly": "월간", "quarterly": "분기",
                           "semi": "반기", "annual": "연간"}
                df_review["review_type"] = df_review["review_type"].map(
                    lambda x: type_kr.get(x, x)
                )

                # 마지막 리뷰로부터 경과일 계산
                today_d = date.today()
                df_review["last_date"] = pd.to_datetime(df_review["last_date"])
                df_review["경과일"] = df_review["last_date"].apply(
                    lambda x: (today_d - x.date()).days if pd.notna(x) else 999
                )

                # 경고 기준
                warn_days = {"월간": 35, "분기": 95, "반기": 185, "연간": 370}

                df_review.columns = ["유형", "총 건수", "마지막 작성일", "경과일"]
                for _, row in df_review.iterrows():
                    warn = warn_days.get(row["유형"], 999)
                    icon = "⚠️" if row["경과일"] > warn else "✅"
                    st.markdown(
                        f"{icon} **{row['유형']} 리뷰** — "
                        f"마지막: {str(row['마지막 작성일'])[:10]} "
                        f"({row['경과일']}일 경과) / 총 {row['총 건수']}건"
                    )
        except Exception as e:
            st.error(f"정기 리뷰 현황 로드 실패: {e}")


# ══════════════════════════════════════════════
# Tab 5: CSV 소급 입력
# ══════════════════════════════════════════════

with tab5:
    st.subheader("📥 CSV 소급 입력")
    st.caption("과거 지표 데이터를 수동으로 소급 입력합니다. CSV 형식: date,keyword,value")

    input_method = st.radio(
        "입력 방식",
        ["직접 입력", "CSV 파일 업로드"],
        horizontal=True,
        key="t5_method"
    )

    if input_method == "직접 입력":
        st.markdown("**단건 입력**")
        with st.form("form_manual_indicator"):
            col1, col2, col3 = st.columns(3)
            with col1:
                m_date = st.date_input("날짜", value=date.today() - timedelta(days=1))
            with col2:
                m_keyword = st.selectbox(
                    "지표",
                    [ind["keyword"] for ind in [
                        {"keyword": "VIX"}, {"keyword": "MOVE"},
                        {"keyword": "HY_SPREAD"}, {"keyword": "SAHM_RULE"},
                        {"keyword": "T10YIE"}, {"keyword": "UMCSENT"},
                        {"keyword": "SKEW"}, {"keyword": "GRID"},
                        {"keyword": "기타 (직접 입력)"},
                    ]],
                    key="t5_keyword"
                )
            with col3:
                m_value = st.number_input("값", step=0.01, key="t5_value")

            if m_keyword == "기타 (직접 입력)":
                m_keyword = st.text_input("키워드 직접 입력", key="t5_keyword_custom")

            m_memo = st.text_input("메모", key="t5_memo")
            submitted5 = st.form_submit_button("💾 저장")

            if submitted5:
                try:
                    con = get_connection()
                    con.execute("""
                        INSERT OR REPLACE INTO market_indicators (date, keyword, value)
                        VALUES (?, ?, ?)
                    """, (m_date.isoformat(), m_keyword, m_value))
                    con.commit()
                    con.close()
                    st.success(f"✅ 저장: {m_date} {m_keyword} = {m_value}")
                except Exception as e:
                    st.error(f"저장 실패: {e}")

    else:
        st.markdown("**CSV 파일 업로드**")
        st.caption("CSV 형식: `date,keyword,value` (헤더 필수)")

        uploaded = st.file_uploader("CSV 파일 선택", type=["csv"], key="t5_upload")
        if uploaded:
            try:
                df_csv = pd.read_csv(uploaded)
                st.dataframe(df_csv.head(10), use_container_width=True)
                st.markdown(f"총 {len(df_csv)}행 감지")

                if st.button("💾 전체 저장", key="t5_save_csv"):
                    con = get_connection()
                    data_to_insert = [
                        (str(row["date"]), str(row["keyword"]), float(row["value"]))
                        for _, row in df_csv.iterrows()
                    ]
                    con.executemany("""
                        INSERT OR REPLACE INTO market_indicators (date, keyword, value)
                        VALUES (?, ?, ?)
                    """, data_to_insert)
                    con.commit()
                    con.close()
                    st.success(f"✅ {len(data_to_insert)}건 저장 완료")

            except Exception as e:
                st.error(f"CSV 처리 실패: {e}")

    st.markdown("---")

    # 최근 수동 입력 확인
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
            st.dataframe(df_recent, use_container_width=True, hide_index=True)
    except Exception as e:
        st.error(f"최근 지표 로드 실패: {e}")