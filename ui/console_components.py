"""운용 콘솔의 공통 시각 구성요소."""

from __future__ import annotations

from html import escape
from typing import Mapping

import streamlit as st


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
        .chronos-band {position:relative; height:18px; border-radius:999px;
          background:linear-gradient(90deg,#f4c7c3 0 18%,#f6df9e 18% 33%,
          #a8dfc0 33% 70%,#f6df9e 70% 85%,#f4c7c3 85% 100%);
          border:1px solid rgba(80,80,80,.25); margin:6px 3px 4px}
        .chronos-dot {position:absolute; top:-5px; width:10px; height:28px;
          border-radius:5px; background:#202733; box-shadow:0 0 0 2px white}
        .chronos-target {position:absolute; top:0; width:2px; height:18px;
          background:#1f5e4b; opacity:.85}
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
    candidate = escape(str(authority.get("candidate_policy_version") or "adaptive_growth_v1"))
    phase = escape(str(migration.get("phase") or authority.get("phase") or "—"))
    exec_state = escape(str(execution.get("state") or "—"))
    order_text = "ON" if authority.get("orders_enabled") else "OFF"
    st.markdown(
        f"""
        <div class="chronos-strip">
          <span class="chronos-badge">실제 집행 {production}</span>
          <span class="chronos-badge">새 정책 {candidate}</span>
          <span class="chronos-badge">단계 {phase}</span>
          <span class="chronos-badge">실행 {exec_state}</span>
          <span class="chronos-badge">주문 {order_text}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_asof(snapshot: Mapping) -> None:
    source = snapshot.get("source_as_of") or {}
    st.caption(
        f"시장 {source.get('market') or '—'} · 포트폴리오 {source.get('portfolio') or '—'} · "
        f"정책 {source.get('policy') or '—'} · 화면 생성 {snapshot.get('generated_at_kst') or '—'}"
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


def render_band_rail(row: Mapping) -> None:
    current = row.get("current_pct")
    cap = row.get("effective_hard_cap_pct") or row.get("hard_cap_pct")
    candidates = [
        row.get("hard_cap_pct"), cap, row.get("soft_max_pct"), row.get("target_pct"), current,
    ]
    max_value = max([float(v) for v in candidates if v is not None] + [1.0]) * 1.12
    current_pos = min(100.0, max(0.0, float(current or 0.0) / max_value * 100.0))
    target_pos = min(100.0, max(0.0, float(row.get("target_pct") or 0.0) / max_value * 100.0))
    status = row.get("status") or {}
    st.markdown(
        f"**{escape(str(row.get('ticker')))}** · 현재 "
        f"{format_percent(current)}% · 목표 {format_percent(row.get('target_pct') or 0)}% · "
        f"{escape(str(status.get('label') or '—'))}"
        if current is not None else
        f"**{escape(str(row.get('ticker')))}** · 현재 데이터 없음",
    )
    st.markdown(
        f'<div class="chronos-band"><span class="chronos-target" '
        f'style="left:{target_pos:.2f}%"></span><span class="chronos-dot" '
        f'style="left:calc({current_pos:.2f}% - 5px)"></span></div>',
        unsafe_allow_html=True,
    )
    floor = row.get("hard_floor_pct")
    soft_min = row.get("soft_min_pct")
    soft_max = row.get("soft_max_pct")
    hard_cap = row.get("hard_cap_pct")
    effective = row.get("effective_hard_cap_pct")
    effective_note = f" · 실효상한 {format_percent_label(effective)}" if effective is not None else ""
    st.caption(
        f"Hard {format_percent_label(floor)} · Soft {format_percent_label(soft_min)}–"
        f"{format_percent_label(soft_max)} · Hard Cap {format_percent_label(hard_cap)}"
        f"{effective_note}"
    )
