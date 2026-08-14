"""운용 콘솔의 공통 시각 구성요소."""

from __future__ import annotations

from html import escape
from typing import Mapping

import streamlit as st

from numeric_utils import finite_or_none


STATE_COLORS = {
    "Green": "#1f9d68",
    "Amber": "#d9a21b",
    "Orange": "#e46f2e",
    "Red": "#cf3f4f",
    "Unknown": "#7b8494",
}


def format_percent(value: float | int | None) -> str:
    """퍼센트를 최대 소수 둘째 자리까지만 표시하고 불필요한 0은 제거한다."""
    if value is None:
        return "—"
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


def format_percent_label(value: float | int | None) -> str:
    """결측은 대시, 숫자는 최대 소수 둘째 자리와 % 기호로 표시한다."""
    return "—" if value is None else f"{format_percent(value)}%"


def inject_console_css() -> None:
    st.markdown(
        """
        <style>
        .chronos-strip {border:1px solid rgba(128,128,128,.22); border-radius:14px;
          padding:14px 16px; margin:.3rem 0 1rem; background:rgba(127,127,127,.055)}
        .chronos-badge {display:inline-block; padding:3px 9px; border-radius:999px;
          margin:2px 5px 2px 0; font-size:.83rem; font-weight:650;
          border:1px solid rgba(128,128,128,.25)}
        .chronos-structure {display:flex; width:100%; min-height:52px; overflow:hidden;
          border-radius:12px; border:1px solid rgba(128,128,128,.22); margin:.4rem 0 1rem}
        .chronos-segment {display:flex; flex-direction:column; justify-content:center;
          align-items:center; min-width:62px; padding:8px 4px; color:white;
          text-shadow:0 1px 2px rgba(0,0,0,.35); font-size:.78rem}
        .chronos-band-wrap {position:relative; margin:30px 3px 7px}
        .chronos-band {position:relative; height:18px; border-radius:999px;
          border:1px solid rgba(80,80,80,.25)}
        .chronos-dot {position:absolute; top:-5px; width:10px; height:28px;
          border-radius:5px; background:#202733; box-shadow:0 0 0 2px white}
        .chronos-target {position:absolute; top:0; width:2px; height:18px;
          background:#1f5e4b; opacity:.85}
        .chronos-current-label {position:absolute; top:-27px; transform:translateX(-50%);
          padding:2px 6px; border-radius:6px; color:white; background:#202733;
          font-size:.72rem; font-weight:700; white-space:nowrap}
        .chronos-band-legend {display:flex; flex-wrap:wrap; gap:4px 7px;
          margin:3px 3px 13px; font-size:.72rem; opacity:.88}
        .chronos-band-chip {padding:2px 6px; border-radius:999px;
          border:1px solid rgba(80,80,80,.18); white-space:nowrap}
        .chronos-hard-chip {background:#f4c7c3}
        .chronos-soft-chip {background:#f6df9e}
        .chronos-target-chip {background:#a8dfc0}
        .chronos-cash-chip {background:#d9e6f2}
        .chronos-muted {opacity:.72; font-size:.82rem}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_authority_strip(snapshot: Mapping) -> None:
    authority = snapshot.get("authority") or {}
    migration = snapshot.get("migration_state") or {}
    execution = snapshot.get("execution") or {}
    production = escape(str(authority.get("production_policy_version") or "—"))
    candidate = escape(str(authority.get("candidate_policy_version") or "adaptive_growth_v2"))
    phase = escape(str(migration.get("phase") or authority.get("phase") or "—"))
    exec_state = escape(str(execution.get("state") or "—"))
    order_text = "ON" if authority.get("orders_enabled") else "OFF"
    order_label = "실제 주문" if authority.get("adaptive_live") else "후보 주문"
    st.markdown(
        f"""
        <div class="chronos-strip">
          <span class="chronos-badge">실제 집행 {production}</span>
          <span class="chronos-badge">새 정책 {candidate}</span>
          <span class="chronos-badge">단계 {phase}</span>
          <span class="chronos-badge">실행 {exec_state}</span>
          <span class="chronos-badge">{order_label} {order_text}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_asof(snapshot: Mapping) -> None:
    source = snapshot.get("source_as_of") or {}
    st.caption(
        f"판정 생성 {snapshot.get('generated_at_kst') or '—'} · "
        f"시장 관측 {source.get('market') or '—'} · "
        f"포트폴리오 스냅샷 {source.get('portfolio') or '—'} · "
        f"정책 기준 {source.get('policy') or '—'}"
    )


def render_health_banner(health: Mapping, *, compact: bool = False) -> None:
    highest = str(health.get("highest_severity") or "OK")
    findings = health.get("findings") or []
    if highest == "OK" and not findings:
        if not compact:
            st.success("데이터·포트폴리오·수집 상태에 차단 문제가 없습니다.")
        return
    counts = health.get("counts") or {}
    text = (
        f"확인 {counts.get('WARN', 0)} · 제한 {counts.get('LIMIT', 0)} · "
        f"차단 {counts.get('BLOCKED', 0) + counts.get('INTEGRITY', 0)}"
    )
    if highest in {"BLOCKED", "INTEGRITY"}:
        st.error("시스템 확인 필요 — " + text)
    elif highest == "LIMIT":
        st.warning("일부 행동 제한 — " + text)
    else:
        st.warning("확인할 데이터가 있습니다 — " + text)


def render_page_link(page: str, *, label: str, icon: str) -> None:
    """등록 앱에서는 링크, 단독 페이지 시험에서는 안전한 안내를 표시한다."""
    try:
        st.page_link(page, label=label, icon=icon)
    except KeyError:
        st.caption(f"{icon} {label} · 왼쪽 메뉴에서 이동")


def render_structure_bar(blocks: list[Mapping]) -> None:
    colors = {
        "core": "#315b8a", "variable": "#1f9d68",
        "satellite": "#8a61a8", "legacy": "#7b8494",
    }
    total = sum(max(0.0, float(item.get("current_pct") or 0.0)) for item in blocks)
    if total <= 0:
        st.info("포트폴리오 구조를 계산할 수 없습니다.")
        return
    segments = []
    for item in blocks:
        current = max(0.0, float(item.get("current_pct") or 0.0))
        width = current / total * 100.0
        segments.append(
            f'<div class="chronos-segment" style="width:{width:.3f}%;'
            f'background:{colors.get(str(item.get("id")), "#7b8494")}">'
            f'<b>{escape(str(item.get("label")))}</b><span>{current:.2f}%</span></div>'
        )
    st.markdown(
        '<div class="chronos-structure">' + "".join(segments) + "</div>",
        unsafe_allow_html=True,
    )


def band_rail_model(row: Mapping) -> dict:
    """자산별 실제 경계를 0~100 레일 좌표와 동적 색 구간으로 변환한다."""
    keys = (
        "current_pct", "target_pct", "hard_floor_pct", "soft_min_pct",
        "soft_max_pct", "hard_cap_pct", "effective_hard_cap_pct",
    )
    values = {
        key: (float(row[key]) if row.get(key) is not None else None)
        for key in keys
    }
    bounded = any(
        values[key] is not None
        for key in ("hard_floor_pct", "soft_min_pct", "soft_max_pct", "hard_cap_pct")
    )
    numeric = [value for value in values.values() if value is not None and value >= 0]
    scale_max = max(numeric + [1.0]) * (1.10 if bounded else 1.20)

    def pos(value: float | None) -> float | None:
        if value is None:
            return None
        return min(100.0, max(0.0, value / scale_max * 100.0))

    positions = {key: pos(value) for key, value in values.items()}
    gradient = None
    if bounded:
        floor = positions["hard_floor_pct"] or 0.0
        soft_min = positions["soft_min_pct"] if positions["soft_min_pct"] is not None else floor
        soft_max = positions["soft_max_pct"] if positions["soft_max_pct"] is not None else soft_min
        hard_cap = positions["hard_cap_pct"] if positions["hard_cap_pct"] is not None else soft_max
        gradient = (
            "linear-gradient(90deg,"
            f"#f4c7c3 0%,#f4c7c3 {floor:.2f}%,"
            f"#f6df9e {floor:.2f}%,#f6df9e {soft_min:.2f}%,"
            f"#a8dfc0 {soft_min:.2f}%,#a8dfc0 {soft_max:.2f}%,"
            f"#f6df9e {soft_max:.2f}%,#f6df9e {hard_cap:.2f}%,"
            f"#f4c7c3 {hard_cap:.2f}%,#f4c7c3 100%)"
        )
    return {
        "bounded": bounded,
        "scale_max": scale_max,
        "values": values,
        "positions": positions,
        "gradient": gradient,
    }


def render_band_rail(row: Mapping) -> None:
    model = band_rail_model(row)
    current = model["values"]["current_pct"]
    current_pos = model["positions"]["current_pct"] or 0.0
    target_pos = model["positions"]["target_pct"] or 0.0
    status = row.get("status") or {}
    ticker = escape(str(row.get("display_label") or row.get("ticker")))
    target = model["values"]["target_pct"]
    current_value = finite_or_none(row.get("current_value_usd"))
    value_label = (
        f" · ${float(current_value):,.2f}" if current_value is not None else ""
    )
    title = (
        f"**{ticker}** · 현재 {format_percent_label(current)} · "
        f"목표 {format_percent_label(target)}{value_label} · "
        f"{escape(str(status.get('label') or '—'))}"
        if current is not None else f"**{ticker}** · 현재 데이터 없음"
    )
    st.markdown(title)

    if not model["bounded"]:
        st.markdown(
            f'<div class="chronos-band-wrap"><span class="chronos-current-label" '
            f'style="left:{current_pos:.2f}%">현재 {format_percent_label(current)}</span>'
            f'<div class="chronos-band" style="background:#d9e6f2">'
            f'<span class="chronos-target" style="left:{target_pos:.2f}%"></span>'
            f'<span class="chronos-dot" style="left:calc({current_pos:.2f}% - 5px)"></span>'
            f'</div></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="chronos-band-legend">'
            f'<span class="chronos-band-chip chronos-cash-chip">현재 {format_percent_label(current)}{value_label}</span>'
            f'<span class="chronos-band-chip chronos-cash-chip">상태 목표 {format_percent_label(target)}</span>'
            '<span class="chronos-band-chip">Hard/Soft 밴드 없음</span></div>',
            unsafe_allow_html=True,
        )
        st.caption("CASH_EQUIV는 위반 판정 밴드가 아니라 시장 상태별 사전배치 목표를 추적합니다.")
        return

    st.markdown(
        f'<div class="chronos-band-wrap"><span class="chronos-current-label" '
        f'style="left:{current_pos:.2f}%">현재 {format_percent_label(current)}</span>'
        f'<div class="chronos-band" style="background:{model["gradient"]}">'
        f'<span class="chronos-target" '
        f'style="left:{target_pos:.2f}%"></span><span class="chronos-dot" '
        f'style="left:calc({current_pos:.2f}% - 5px)"></span></div></div>',
        unsafe_allow_html=True,
    )
    values = model["values"]
    effective = values["effective_hard_cap_pct"]
    effective_chip = (
        f'<span class="chronos-band-chip chronos-hard-chip">실효상한 {format_percent_label(effective)}</span>'
        if effective is not None else ""
    )
    st.markdown(
        '<div class="chronos-band-legend">'
        f'<span class="chronos-band-chip chronos-hard-chip">🔴 Hard 하한 {format_percent_label(values["hard_floor_pct"])}</span>'
        f'<span class="chronos-band-chip chronos-soft-chip">🟡 Soft 하한 {format_percent_label(values["soft_min_pct"])}</span>'
        f'<span class="chronos-band-chip chronos-target-chip">🎯 목표 {format_percent_label(target)}</span>'
        f'<span class="chronos-band-chip chronos-soft-chip">🟡 Soft 상한 {format_percent_label(values["soft_max_pct"])}</span>'
        f'<span class="chronos-band-chip chronos-hard-chip">🔴 Hard 상한 {format_percent_label(values["hard_cap_pct"])}</span>'
        f'{effective_chip}</div>',
        unsafe_allow_html=True,
    )
