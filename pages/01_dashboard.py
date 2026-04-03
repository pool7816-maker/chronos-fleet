# ══════════════════════════════════════════════════════════════════════
# pages/01_dashboard.py
#
# 크로노스 함대 — 현재 전황판
# DEFCON 상태판 / 매매 지시서 / 시장 지표 카드 / ETF 현황
#
# 사용법:
#   streamlit run app.py 후 사이드바에서 접근
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
from streamlit_autorefresh import st_autorefresh
from collect_all import collect_all
from analyzers.regime import run_regime
from database import load_latest, save_action_log
from datetime import date

# ── 30분 자동 갱신 ───────────────────────────
st_autorefresh(interval=30 * 60 * 1000, key="dashboard_refresh")

st.title("📡 현재 전황판")

# ── 앱 시작 시 자동 1회 수집 ─────────────────
if "dashboard_initialized" not in st.session_state:
    with st.spinner("초기 데이터 수집 중..."):
        collect_all()
    st.session_state.dashboard_initialized = True

# ── 수동 업데이트 버튼 ────────────────────────
if st.button("🔄 지금 업데이트"):
    with st.spinner("데이터 수집 중..."):
        collect_all()
    st.cache_data.clear()
    st.rerun()

st.markdown("---")

# ── 레짐 판정 실행 ────────────────────────────
with st.spinner("레짐 판정 중..."):
    regime = run_regime()

# ══════════════════════════════════════════════
# ① DEFCON 상태판
# ══════════════════════════════════════════════

priority    = regime["priority"]
label       = regime["label"]
active_rule = regime["active_rule"]
macro_light = regime["macro_light"]
qqq_mdd     = regime["qqq_mdd"]
vix         = regime["vix"]

# 배경 색상
color_map = {
    0: "#fff3cd",  # 노랑
    1: "#f8d7da",  # 빨강
    2: "#f8d7da",
    3: "#ffe5cc",  # 주황
    4: "#d4edda",  # 초록
}
bg = color_map.get(priority, "#ffffff")

st.markdown(f"""
<div style="background:{bg}; padding:20px; border-radius:12px; margin-bottom:16px;">
    <h2 style="margin:0">{label}</h2>
    <p style="margin:6px 0 0; font-size:15px">{active_rule}</p>
    <p style="margin:4px 0 0; font-size:13px; color:#555">
        QQQ MDD: {f"{qqq_mdd*100:.1f}%" if qqq_mdd is not None else "N/A"} &nbsp;|&nbsp;
        VIX: {f"{vix:.2f}" if vix is not None else "N/A"} &nbsp;|&nbsp;
        거시 신호등: {"🟢 Green" if macro_light=="green" else "🟡 Yellow" if macro_light=="yellow" else "🔴 Red"}
    </p>
</div>
""", unsafe_allow_html=True)

# ══════════════════════════════════════════════
# ② 매매 지시서
# ══════════════════════════════════════════════

st.subheader("📋 매매 지시서")
action_items = regime["action_items"]
today_str = date.today().isoformat()

for i, item in enumerate(action_items):
    action  = item.get("action", "")
    ticker  = item.get("ticker", "")
    reason  = item.get("reason", "")
    t_pct   = item.get("target_pct")
    c_pct   = item.get("current_pct")

    icon = {"BUY": "🟢", "SELL": "🔴", "WATCH": "🟡", "HOLD": "⚪"}.get(action, "")

    label_str = f"{icon} [{action}] {ticker}"
    if c_pct is not None and t_pct is not None:
        label_str += f"  {c_pct:.1f}% → {t_pct:.1f}%"

    col1, col2 = st.columns([6, 1])
    with col1:
        st.markdown(f"**{label_str}**  \n{reason}")
    with col2:
        key = f"action_check_{i}"
        if key not in st.session_state:
            st.session_state[key] = False
        checked = st.checkbox("이행", key=key)
        if checked:
            save_action_log(today_str, f"{action} {ticker}", executed=1, memo=reason)

st.markdown("---")

# ══════════════════════════════════════════════
# ③ 시장 지표 카드
# ══════════════════════════════════════════════

st.subheader("📊 시장 지표")

indicators = {row[0]: row[1] for row in load_latest("market_indicators")}

def _card(label, value, state="normal"):
    colors = {"normal": "#d4edda", "caution": "#fff3cd", "danger": "#f8d7da"}
    bg = colors.get(state, "#f8f9fa")
    val_str = f"{value:.2f}" if isinstance(value, float) else str(value)
    return f"""
    <div style="background:{bg}; padding:14px; border-radius:10px; text-align:center;">
        <div style="font-size:12px; color:#555">{label}</div>
        <div style="font-size:22px; font-weight:600">{val_str}</div>
    </div>"""

hysteresis = regime["hysteresis"]

def _state(keyword):
    return "danger" if hysteresis.get(keyword) == "ACTIVE" else "normal"

vix_val  = indicators.get("VIX")
move_val = indicators.get("MOVE")
hy_val   = indicators.get("HY_SPREAD")
sahm_val = indicators.get("SAHM_RULE")
fg_val   = indicators.get("FEAR_GREED")
tnx_val  = indicators.get("TNX")

cols = st.columns(6)
card_data = [
    ("VIX",           vix_val,  _state("VIX")),
    ("MOVE",          move_val, _state("MOVE")),
    ("HY 스프레드",    hy_val,   _state("HY_SPREAD")),
    ("샴룰",          sahm_val, _state("SAHM_RULE")),
    ("Fear & Greed",  fg_val,   "normal"),
    ("10Y 금리",      tnx_val,  _state("TNX")),
]
for col, (lbl, val, state) in zip(cols, card_data):
    with col:
        st.markdown(_card(lbl, val if val is not None else "N/A", state),
                    unsafe_allow_html=True)

st.markdown("---")

# ══════════════════════════════════════════════
# ④ 격발 판정 배너 (QQQ SMA)
# ══════════════════════════════════════════════

st.subheader("🎯 QQQ SMA 격발 판정")
sma20_st = regime.get("qqq_sma20_status", "데이터 없음")
st.info(f"20일선 안착 상태: **{sma20_st}**")

st.markdown("---")

# ══════════════════════════════════════════════════════════════════════
# ⑤ 포트폴리오 ETF 테이블 (그룹별)
# ══════════════════════════════════════════════════════════════════════

st.subheader("📈 포트폴리오 ETF 현황")

ETF_GROUPS = [
    {
        "label": "🚀 성장 엔진",
        "tickers": ["QLD"],
    },
    {
        "label": "📦 리턴 스태킹",
        "tickers": ["RSSB", "GDE"],
    },
    {
        "label": "🛡️ 방어 / 탄약",
        "tickers": ["EDV", "SGOV"],
    },
    {
        "label": "🔄 대체 / 추세 / 캐리",
        "tickers": ["KMLM", "CTA", "RSSY"],
    },
    {
        "label": "💎 팩터",
        "tickers": ["AVUV"],
    },
    {
        "label": "📊 모니터링 (편입 제외)",
        "tickers": ["QQQ", "SPY", "RSP", "RSST", "QUAL"],
    },
]

import sqlite3
import pandas as pd
from config import DB_PATH, PORTFOLIO_TICKERS

try:
    con = sqlite3.connect(DB_PATH)
    cur = con.execute("""
        SELECT ticker, price, ret_1m, ret_3m, ret_6m,
               sma20_st, sma60_st, mdd_52w, corr_63d
        FROM portfolio_etf
        WHERE date = (SELECT MAX(date) FROM portfolio_etf)
    """)
    rows = cur.fetchall()
    con.close()

    if rows:
        target_map = {p["ticker"]: p["weight"] * 100 for p in PORTFOLIO_TICKERS}
        etf_map = {r[0]: r for r in rows}

        COLS = ["티커", "현재가", "1M", "3M", "6M", "52W MDD", "SMA20", "SMA60", "63일상관", "목표비중"]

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
                    "63일상관": f"{r[8]:.3f}" if r[8] is not None else "N/A",
                    "목표비중": f"{target_map.get(r[0], 0):.0f}%",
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
                    if v > 0:
                        return "color: #1D9E75; font-weight:500"
                    elif v < 0:
                        return "color: #D85A30; font-weight:500"
                except:
                    pass
                return ""

            def _color_sma(val):
                if "추세 유지" in str(val):
                    return "color: #1D9E75"
                elif "붕괴" in str(val):
                    return "color: #D85A30"
                return ""

            styled = (
                df.style
                .map(_color_ret, subset=["1M", "3M", "6M", "52W MDD"])
                .map(_color_sma, subset=["SMA20", "SMA60"])
                .set_properties(**{"text-align": "center"})
                .set_table_styles([
                    {"selector": "th", "props": [
                        ("background-color", "#f0f2f6"),
                        ("text-align", "center"),
                        ("font-size", "12px"),
                    ]},
                    {"selector": "td", "props": [("font-size", "13px")]},
                ])
            )
            st.dataframe(styled, use_container_width=True, hide_index=True)
            st.markdown("")

except Exception as e:
    st.error(f"ETF 데이터 로드 실패: {e}")