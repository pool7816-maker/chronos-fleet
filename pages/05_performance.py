"""Phase 41 간결한 성과·벤치마크 화면."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analyzers.performance import align, cumulative, load_benchmark_returns, load_fleet_returns
from ui.console_components import inject_console_css


@st.cache_data(ttl=300, show_spinner=False)
def _load_performance() -> pd.DataFrame:
    fleet = load_fleet_returns()
    spy = load_benchmark_returns("SPY")
    qqq = load_benchmark_returns("QQQ")
    if fleet.empty:
        return pd.DataFrame()
    return align(fleet, spy, qqq)


def _summary(series: pd.Series) -> dict:
    if series.empty:
        return {"return": None, "vol": None, "mdd": None, "days": 0}
    wealth = (1.0 + series).cumprod()
    drawdown = wealth / wealth.cummax() - 1.0
    return {
        "return": float(wealth.iloc[-1] - 1.0) * 100.0,
        "vol": float(series.std()) * (252 ** 0.5) * 100.0,
        "mdd": float(drawdown.min()) * 100.0,
        "days": len(series),
    }


inject_console_css()
st.title("📊 성과·벤치마크")
st.caption("포트폴리오 전체 일별 수익률을 같은 기간의 SPY·QQQ와 비교합니다.")

df = _load_performance()
if df.empty or "fleet" not in df:
    st.info("성과 비교에 필요한 포트폴리오 일별 수익률이 아직 충분하지 않습니다.")
    st.stop()

period = st.segmented_control(
    "기간", options=["전체", "1년", "6개월", "3개월"], default="전체"
)
days = {"1년": 252, "6개월": 126, "3개월": 63}.get(period)
view = df.tail(days) if days else df

cards = st.columns(len(view.columns))
for col, name in zip(cards, view.columns):
    summary = _summary(view[name].dropna())
    col.metric(
        "포트폴리오" if name == "fleet" else name,
        f"{summary['return']:+.1f}%" if summary["return"] is not None else "—",
        f"MDD {summary['mdd']:.1f}%" if summary["mdd"] is not None else None,
    )

curve = cumulative(view.fillna(0.0), base=100.0)
fig = go.Figure()
labels = {"fleet": "포트폴리오", "SPY": "SPY", "QQQ": "QQQ"}
colors = {"fleet": "#315b8a", "SPY": "#1f9d68", "QQQ": "#8a61a8"}
for name in curve.columns:
    fig.add_trace(go.Scatter(
        x=curve.index, y=curve[name], mode="lines", name=labels.get(name, name),
        line={"width": 3 if name == "fleet" else 2, "color": colors.get(name)},
    ))
fig.update_layout(
    height=460, margin={"l": 20, "r": 20, "t": 35, "b": 20},
    yaxis_title="시작값 100", legend={"orientation": "h", "y": 1.08},
    hovermode="x unified",
)
st.plotly_chart(fig, width="stretch")

rows = []
for name in view.columns:
    result = _summary(view[name].dropna())
    rows.append({
        "대상": labels.get(name, name), "누적 수익률%": result["return"],
        "연율 변동성%": result["vol"], "최대 낙폭%": result["mdd"],
        "관측일": result["days"],
    })
st.dataframe(rows, width="stretch", hide_index=True)
st.caption("거래일과 데이터 가용기간을 맞춘 비교입니다. 전략 목표·밴드는 포트폴리오 화면에서 확인합니다.")
