"""Phase 41 화면 활성화 규칙.

시장 상태 하나와 동시에 발동할 수 있는 전술 오버레이를 분리한다. 이 모듈은
순수 함수만 제공하며 DB·네트워크·Streamlit 상태를 변경하지 않는다.
"""

from __future__ import annotations

import hashlib
import json
from typing import Mapping


def active_overlay_ids(regime: Mapping | None) -> list[str]:
    """레짐 결과에서 현재 활성인 중첩 전술 ID를 안정된 순서로 반환한다."""
    r = regime or {}
    active: list[str] = []

    gear = str(r.get("gear_state") or "standby").casefold()
    if gear not in {"", "standby", "none"}:
        active.append("deep_buy")
    if str(r.get("vix_weather") or "").casefold() == "counterattack":
        active.append("counterattack")

    cutloss = r.get("cutloss") or {}
    if str(cutloss.get("status") or "ok").casefold() not in {"", "ok", "normal"}:
        active.append("cutloss")

    bubble = r.get("bubble_layer1") or {}
    if str(bubble.get("tier") or "") in {"주의", "위험", "거품정점"}:
        active.append("bubble")
    if bool((r.get("hourglass") or {}).get("active")):
        active.append("hourglass")
    if bool((r.get("vix_move_joint") or {}).get("active")):
        active.append("vix_move")
    if str((r.get("inflation_special") or {}).get("stage") or "off") != "off":
        active.append("inflation")
    if str((r.get("crisis_alpha") or {}).get("stage") or "peace") != "peace":
        active.append("crisis_alpha")
    if bool((r.get("tlh") or {}).get("active")) or bool(
        (r.get("year_end_tlh") or {}).get("active")
    ):
        active.append("tax")
    return active


def default_open_panels(
    *,
    market_state: str,
    overlays: list[str] | tuple[str, ...] | None = None,
    execution_state: str = "READY",
    migration_phase: str = "FULLY_LIVE",
    transition_state: str | None = None,
    funding_state: str | None = None,
) -> list[str]:
    """현재 상황에서 기본으로 열어야 할 판을 반환한다."""
    panels = [f"state:{market_state}"]
    panels.extend(f"overlay:{item}" for item in (overlays or []))
    if execution_state != "READY":
        panels.append("gate:execution")
    transition_active = (
        migration_phase != "FULLY_LIVE"
        and (
            transition_state not in {None, "", "REVIEW_NO_STRUCTURAL_ACTION"}
            or funding_state in {"NEEDS_FUNDING_SOURCE", "BLOCKED_INPUT"}
        )
    )
    if transition_active:
        panels.append("transition:adaptive")
    return list(dict.fromkeys(panels))


def state_signature(
    *,
    as_of_date: str | None,
    market_state: str,
    overlays: list[str] | tuple[str, ...] | None,
    execution_state: str,
    production_policy_version: str,
    migration_phase: str,
    funding_state: str | None,
) -> str:
    """자동 펼침을 재설정할 때 사용할 결정론적 짧은 서명."""
    payload = {
        "as_of_date": as_of_date,
        "market_state": market_state,
        "overlays": sorted(overlays or []),
        "execution_state": execution_state,
        "production_policy_version": production_policy_version,
        "migration_phase": migration_phase,
        "funding_state": funding_state,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
