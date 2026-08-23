"""운용 콘솔의 공통 시각 구성요소."""

from __future__ import annotations

from datetime import datetime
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

POLICY_LABELS = {
    "legacy_v5": "기존 전략 v5",
    "adaptive_growth_v2": "새 전략 v2",
}

PHASE_LABELS = {
    "M0_DESIGN_SHADOW": "M0 · 그림자 검증",
    "M1_REVIEW": "M1 · 전환안 검토",
    "M2_STRUCTURE_CONFIRMATION": "M2 · 체결 후 구조 확인",
    "FULLY_LIVE": "실전 운용",
}

EXECUTION_LABELS = {
    "READY": "판단 가능",
    "INFO": "정보성",
    "NEEDS_FUNDING_SOURCE": "자금 출처 필요",
    "BLOCKED_DATA": "데이터 차단",
    "STALE_EXECUTION_INPUTS": "주문 입력 지연",
    "HOLD_NEW_BUYS": "신규 매수 보류",
    "BLOCKED_PORTFOLIO": "보유 데이터 차단",
    "BLOCKED_STRATEGY": "전략 차단",
    "BLOCKED_CASH": "현금 대사 차단",
    "BLOCKED_POLICY_ENGINE": "정책 엔진 차단",
    "REVIEW_ONLY": "검토 전용",
}

ACTION_LABELS = {
    "BUY": "매수 검토",
    "SELL": "매도 검토",
    "WATCH": "관찰",
    "HOLD": "유지",
    "INFO": "정보",
}

FUNDING_OPTION_LABELS = {
    "NEW_CONTRIBUTION": "신규 적립",
    "PAIRED_SELL": "승인된 짝매도",
    "NEXT_CONTRIBUTION_WAIT": "다음 적립까지 대기",
    "NEW_CASH": "신규 자금",
    "ADDITIONAL_APPROVED_SELL": "추가 승인 매도",
    "DEFER_TRANSITION": "전환 보류",
}

STRUCTURE_CHECK_LABELS = {
    "growth_bucket_at_or_above_state_transition_floor": "QQQM+위성 전환선 확보",
    "cash_equiv_target_met": "현금 목표 확보",
    "cta_at_or_below_destination_cap": "CTA 상한 준수",
    "permanent_core_within_hard_bounds": "영구 코어 Hard 밴드 준수",
    "qld_at_or_below_effective_cap": "QLD 실효상한 준수",
    "growth_bucket_within_state_hard_cap": "QQQM+위성 Hard 상한 준수",
    "satellites_within_name_cap": "위성 개별 2% 준수",
    "satellite_theme_limits_verified": "위성 집중그룹 분류·4% 준수",
    "legacy_sleeve_cleared": "구체제 잔여 해소",
}


def format_percent(value: float | int | None) -> str:
    """퍼센트를 최대 소수 둘째 자리까지만 표시하고 불필요한 0은 제거한다."""
    if value is None:
        return "—"
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


def format_percent_label(value: float | int | None) -> str:
    """결측은 대시, 숫자는 최대 소수 둘째 자리와 % 기호로 표시한다."""
    return "—" if value is None else f"{format_percent(value)}%"


def policy_label(value: object) -> str:
    raw = str(value or "—")
    return POLICY_LABELS.get(raw, raw)


def phase_label(value: object) -> str:
    raw = str(value or "—")
    return PHASE_LABELS.get(raw, raw.replace("_", " "))


def execution_label(value: object) -> str:
    raw = str(value or "—")
    return EXECUTION_LABELS.get(raw, raw.replace("_", " "))


def action_label(value: object) -> str:
    raw = str(value or "INFO").upper()
    return ACTION_LABELS.get(raw, raw)


def funding_option_label(value: object) -> str:
    raw = str(value or "—")
    return FUNDING_OPTION_LABELS.get(raw, raw.replace("_", " "))


def structure_check_label(value: object) -> str:
    raw = str(value or "—")
    return STRUCTURE_CHECK_LABELS.get(raw, raw.replace("_", " "))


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
          align-items:center; min-width:0; overflow:hidden; padding:8px 2px; color:white;
          text-shadow:0 1px 2px rgba(0,0,0,.35); font-size:.78rem; white-space:nowrap}
        .chronos-structure-legend {display:flex; flex-wrap:wrap; gap:6px 12px;
          margin:-.45rem 2px 1rem; font-size:.78rem; opacity:.88}
        .chronos-structure-key {display:inline-flex; align-items:center; gap:5px}
        .chronos-structure-swatch {width:10px; height:10px; border-radius:3px; display:inline-block}
        .chronos-band-wrap {position:relative; margin:30px 3px 7px}
        .chronos-band-heading {display:flex; flex-wrap:wrap; align-items:center;
          justify-content:space-between; gap:6px 12px; margin:0 1px 3px}
        .chronos-band-ticker {font-size:1.02rem; font-weight:750; letter-spacing:.01em}
        .chronos-band-status {font-size:.76rem; font-weight:650; padding:3px 8px;
          border-radius:999px; border:1px solid rgba(80,80,80,.16);
          background:rgba(127,127,127,.08)}
        .chronos-band-summary {font-size:.84rem; opacity:.78; margin:0 1px 2px}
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
        .chronos-none-chip {background:#e9edf2}
        .chronos-muted {opacity:.72; font-size:.82rem}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_authority_strip(snapshot: Mapping) -> None:
    authority = snapshot.get("authority") or {}
    migration = snapshot.get("migration_state") or {}
    execution = snapshot.get("execution") or {}
    production = escape(policy_label(authority.get("production_policy_version")))
    candidate = escape(policy_label(
        authority.get("candidate_policy_version") or "adaptive_growth_v2"))
    phase = escape(phase_label(migration.get("phase") or authority.get("phase")))
    exec_state = escape(execution_label(execution.get("state")))
    order_text = "켜짐" if authority.get("orders_enabled") else "꺼짐"
    order_label = "실제 주문" if authority.get("adaptive_live") else "후보 주문"
    st.markdown(
        f"""
        <div class="chronos-strip">
          <span class="chronos-badge">실제 운용 · {production}</span>
          <span class="chronos-badge">전환 후보 · {candidate}</span>
          <span class="chronos-badge">단계 · {phase}</span>
          <span class="chronos-badge">판단 데이터 · {exec_state}</span>
          <span class="chronos-badge">{order_label} · {order_text}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_asof(snapshot: Mapping) -> None:
    source = snapshot.get("source_as_of") or {}

    def _display(value: object, *, include_time: bool = False) -> str:
        if value in (None, ""):
            return "—"
        raw = str(value)
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            return raw
        if include_time and ("T" in raw or " " in raw):
            zone = " KST" if parsed.utcoffset() is not None else ""
            return parsed.strftime("%Y-%m-%d %H:%M") + zone
        return parsed.date().isoformat()

    st.caption(
        f"판정 생성 {_display(snapshot.get('generated_at_kst'), include_time=True)} · "
        f"시장 관측 {_display(source.get('market'))} · "
        f"포트폴리오 스냅샷 {_display(source.get('portfolio'))} · "
        f"정책 기준 {_display(source.get('policy'))}"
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
        "core": "#315b8a", "growth": "#4f79a7", "cash": "#9ca8b8",
        "variable": "#4f79a7", "satellite": "#8a61a8", "legacy": "#7b8494",
    }
    total = sum(max(0.0, float(item.get("current_pct") or 0.0)) for item in blocks)
    if total <= 0:
        st.info("포트폴리오 구조를 계산할 수 없습니다.")
        return
    segments = []
    legend = []
    for item in blocks:
        current = max(0.0, float(item.get("current_pct") or 0.0))
        if current <= 0.005:
            continue
        width = current / total * 100.0
        color = colors.get(str(item.get("id")), "#7b8494")
        inside = (
            f'<b>{escape(str(item.get("label")))}</b><span>{current:.2f}%</span>'
            if width >= 8.0 else ""
        )
        segments.append(
            f'<div class="chronos-segment" style="width:{width:.3f}%;'
            f'background:{color}" title="{escape(str(item.get("label")))} {current:.2f}%">'
            f'{inside}</div>'
        )
        target = escape(str(item.get("target") or "—"))
        legend.append(
            '<span class="chronos-structure-key">'
            f'<span class="chronos-structure-swatch" style="background:{color}"></span>'
            f'{escape(str(item.get("label")))} {current:.2f}% · 목표 {target}</span>'
        )
    st.markdown(
        '<div class="chronos-structure">' + "".join(segments) + "</div>"
        '<div class="chronos-structure-legend">' + "".join(legend) + "</div>",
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
    has_hard_floor = values["hard_floor_pct"] is not None and values["hard_floor_pct"] > 0
    has_hard_cap = values["hard_cap_pct"] is not None
    if bounded:
        floor = positions["hard_floor_pct"] or 0.0
        soft_min = positions["soft_min_pct"] if positions["soft_min_pct"] is not None else floor
        soft_max = positions["soft_max_pct"] if positions["soft_max_pct"] is not None else soft_min
        hard_cap = positions["hard_cap_pct"] if positions["hard_cap_pct"] is not None else soft_max
        lower_color = "#f4c7c3" if has_hard_floor else "#f6df9e"
        upper_color = "#f4c7c3" if has_hard_cap else "#f6df9e"
        gradient = (
            "linear-gradient(90deg,"
            f"{lower_color} 0%,{lower_color} {floor:.2f}%,"
            f"#f6df9e {floor:.2f}%,#f6df9e {soft_min:.2f}%,"
            f"#a8dfc0 {soft_min:.2f}%,#a8dfc0 {soft_max:.2f}%,"
            f"#f6df9e {soft_max:.2f}%,#f6df9e {hard_cap:.2f}%,"
            f"{upper_color} {hard_cap:.2f}%,{upper_color} 100%)"
        )
    return {
        "bounded": bounded,
        "scale_max": scale_max,
        "values": values,
        "positions": positions,
        "gradient": gradient,
        "has_hard_floor": has_hard_floor,
        "has_hard_cap": has_hard_cap,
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
    status_labels = {
        "BELOW_HARD": "Hard 하한 미달 · 긴급 복원",
        "BELOW_SOFT": "Soft 하한 미달 · 복원 우선",
        "ABOVE_HARD": "Hard 상한 초과 · 감축 검토",
        "ABOVE_SOFT": "Soft 상한 초과 · 신규 매수 중지",
        "IN_BAND": "정상 범위",
        "TARGET_ONLY": "상태 목표 추적",
        "NO_DATA": "데이터 부족",
    }
    status_text = status_labels.get(
        str(status.get("code") or ""), str(status.get("label") or "—"))
    if str(row.get("ticker") or "") == "CASH_EQUIV":
        status_text = {
            "BELOW_SOFT": "Soft 하한 미달 · 현금 복원 우선",
            "ABOVE_SOFT": "Soft 상단 초과 · 재배치 검토",
            "IN_BAND": "상태별 현금 목표 범위",
        }.get(str(status.get("code") or ""), status_text)
    gap = current - target if current is not None and target is not None else None
    gap_label = f" · 목표 대비 {gap:+.2f}%p" if gap is not None else ""
    if current is not None:
        st.markdown(
            '<div class="chronos-band-heading">'
            f'<span class="chronos-band-ticker">{ticker}</span>'
            f'<span class="chronos-band-status">{escape(status_text)}</span>'
            '</div>'
            '<div class="chronos-band-summary">'
            f'현재 {format_percent_label(current)} · 목표 {format_percent_label(target)}'
            f'{gap_label}{value_label}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="chronos-band-heading">'
            f'<span class="chronos-band-ticker">{ticker}</span>'
            '<span class="chronos-band-status">데이터 부족</span></div>'
            '<div class="chronos-band-summary">현재 데이터 없음</div>',
            unsafe_allow_html=True,
        )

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
        if effective is not None and (
            values["hard_cap_pct"] is None
            or abs(effective - values["hard_cap_pct"]) > 0.005
        ) else ""
    )
    hard_floor_label = (
        format_percent_label(values["hard_floor_pct"])
        if model["has_hard_floor"] else "없음"
    )
    hard_cap_label = (
        format_percent_label(values["hard_cap_pct"])
        if model["has_hard_cap"] else "없음"
    )
    hard_floor_class = "chronos-hard-chip" if model["has_hard_floor"] else "chronos-none-chip"
    hard_cap_class = "chronos-hard-chip" if model["has_hard_cap"] else "chronos-none-chip"
    hard_floor_icon = "🔴" if model["has_hard_floor"] else "⚪"
    hard_cap_icon = "🔴" if model["has_hard_cap"] else "⚪"
    st.markdown(
        '<div class="chronos-band-legend">'
        f'<span class="chronos-band-chip {hard_floor_class}">{hard_floor_icon} Hard 하한 {hard_floor_label}</span>'
        f'<span class="chronos-band-chip chronos-soft-chip">🟡 Soft 하한 {format_percent_label(values["soft_min_pct"])}</span>'
        f'<span class="chronos-band-chip chronos-target-chip">🎯 목표 {format_percent_label(target)}</span>'
        f'<span class="chronos-band-chip chronos-soft-chip">🟡 Soft 상한 {format_percent_label(values["soft_max_pct"])}</span>'
        f'<span class="chronos-band-chip {hard_cap_class}">{hard_cap_icon} Hard 상한 {hard_cap_label}</span>'
        f'{effective_chip}</div>',
        unsafe_allow_html=True,
    )
    if str(row.get("ticker") or "") == "CTA":
        st.caption("CTA는 Hard 하한이 없습니다. 0%는 긴급 복원 기준이 아니라 미보유도 허용한다는 뜻입니다.")
    elif str(row.get("ticker") or "") == "CASH_EQUIV":
        st.caption("현금은 Hard 상·하한 없이 상태별 Soft 목표를 추적합니다. Soft 상한 위도 위험 초과를 뜻하지 않습니다.")


def render_band_card(row: Mapping) -> None:
    """제목·레일·경계 설명을 한 자산 카드로 묶어 인접 종목과 구분한다."""
    with st.container(border=True):
        render_band_rail(row)
