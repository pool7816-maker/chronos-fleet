"""전략 화면과 상태 화면이 함께 쓰는 중첩 전술 단일 레지스트리.

판정 결과를 읽어서 설명용 상태만 만든다. DB·네트워크·Streamlit 상태를 변경하지
않으며, 실제 매매 우선순위는 기존 regime/strategy_controls 엔진이 계속 담당한다.
"""

from __future__ import annotations

from analyzers.policy_adapter import adaptive_cutloss_signal

from typing import Mapping


TACTIC_REGISTRY = (
    {"id": "deep_buy", "label": "딥바이", "category": "공격 전환", "source": "gear_state",
     "trigger": "딥바이 기어가 standby를 벗어남", "release": "기어가 standby로 복귀",
     "impact": "상태 밴드 안에서 단계별 위험자산 투입을 검토"},
    {"id": "counterattack", "label": "반격", "category": "공격 전환", "source": "vix_weather",
     "trigger": "과거 VIX 경보 뒤 추세 회복 조건 충족", "release": "반격 조건 해제",
     "impact": "회복 국면의 제한적 재진입을 검토"},
    {"id": "cutloss", "label": "QLD 컷로스", "category": "위험 제한", "source": "cutloss",
     "trigger": "가격·추세 컷로스 상태가 정상 이외", "release": "컷로스 상태 정상화",
     "impact": "QLD 목표와 신규 매수를 더 보수적으로 제한"},
    {"id": "bubble", "label": "거품 제한", "category": "위험 제한", "source": "bubble_layer1",
     "trigger": "거품 단계가 주의·위험·거품정점", "release": "거품 단계 정상화",
     "impact": "QLD 실효 상한을 동적으로 축소"},
    {"id": "hourglass", "label": "모래시계", "category": "위기 대응", "source": "hourglass",
     "trigger": "모래시계 조건 활성", "release": "해제 조건 충족",
     "impact": "위기 단계에 맞춰 위험자산 행동을 제한"},
    {"id": "whipsaw", "label": "휩소 필터", "category": "위험 제한", "source": "whipsaw",
     "trigger": "급락·반등 반복으로 휩소 조건 활성", "release": "추세 안정 조건 충족",
     "impact": "위험자산 신규 매수를 보류"},
    {"id": "vix_move", "label": "VIX+MOVE 복합", "category": "위기 대응", "source": "vix_move_joint",
     "trigger": "주식·채권 변동성 복합 조건 충족", "release": "복합 조건 해제",
     "impact": "복합 위기용 제한을 기본 밴드 위에 적용"},
    {"id": "move_band", "label": "MOVE 밴드", "category": "위험 제한", "source": "move_band",
     "trigger": "채권 변동성 밴드가 정상 구간 이탈", "release": "정상 구간 복귀",
     "impact": "듀레이션·위험자산 운용을 보수적으로 제한"},
    {"id": "inflation", "label": "인플레이션 특수", "category": "거시 대응", "source": "inflation_special",
     "trigger": "인플레이션 특수 단계가 off 이외", "release": "단계가 off로 복귀",
     "impact": "인플레이션 민감 자산 운용 규칙을 겹쳐 적용"},
    {"id": "crisis_alpha", "label": "위기 알파", "category": "위기 대응", "source": "crisis_alpha",
     "trigger": "위기 알파 단계가 peace 이외", "release": "peace 단계 복귀",
     "impact": "위기 유형에 맞는 방어·재진입 규칙 적용"},
    {"id": "golden_signal", "label": "골든 시그널", "category": "공격 전환", "source": "golden_signal",
     "trigger": "위기 유형·VIX·낙폭의 골든 조건 충족", "release": "단발 신호 소멸",
     "impact": "선언된 범위에서 QLD 투입 후보 생성"},
    {"id": "panic_release", "label": "패닉 해소", "category": "공격 전환", "source": "panic_release",
     "trigger": "선행 패닉 뒤 해소 조건 충족", "release": "단발 신호 소멸",
     "impact": "보수 모드 완화 여부를 검토"},
    {"id": "factor_rotation", "label": "팩터 순환", "category": "상대 강도", "source": "factor_rotation",
     "trigger": "팩터 교체 또는 회색지대 조건", "release": "현재 포지션 유지 조건 회복",
     "impact": "선발대 팩터 후보를 교체하거나 관찰"},
    {"id": "reverse_vix", "label": "역VIX 수확", "category": "수익 보호", "source": "reverse_vix",
     "trigger": "VIX·풋콜 수확 조건 충족", "release": "수확 조건 해제",
     "impact": "선언된 비율의 수익 실현을 검토"},
    {"id": "skew", "label": "SKEW 감속", "category": "위험 제한", "source": "skew_brake",
     "trigger": "SKEW 감속 조건 활성", "release": "히스테리시스 해제",
     "impact": "QLD 적립 또는 상한을 감속"},
    {"id": "ammo_snapshot", "label": "구 Yellow 탄약 스냅샷", "category": "기록·통제", "source": "ammo_snapshot",
     "trigger": "Yellow 계열 낙폭에서 기준 탄약 기록", "release": "복귀 조건 충족",
     "impact": "보관된 20/40/40 기록의 역사 재현만 허용"},
    {"id": "tax", "label": "세금 전술", "category": "세금", "source": "tlh/year_end_tlh",
     "trigger": "TLH 또는 연말 TLH 조건 활성", "release": "대체·보유기간 조건 종료",
     "impact": "세후 효율을 위한 교체 후보 제시"},
)


# 전술 탐지기가 남아 있다는 사실과 현재 생산 권위를 분리한다. 구 Yellow
# ammo_snapshot과 폐기된 factor rotation은 감사/replay용이며 v2 행동에 합성하지
# 않는다. 다른 전술은 생산 오버레이지만 자동 주문 권한은 별도 실행 게이트가 갖는다.
TACTIC_AUTHORITY = {
    "ammo_snapshot": "ARCHIVED_REFERENCE",
    "factor_rotation": "ARCHIVED_REFERENCE",
}


def _active(tactic_id: str, regime: Mapping) -> bool:
    if tactic_id == "deep_buy":
        return str(regime.get("gear_state") or "standby").casefold() not in {"", "standby", "none"}
    if tactic_id == "counterattack":
        return str(regime.get("vix_weather") or "").casefold() == "counterattack"
    if tactic_id == "cutloss":
        return str((regime.get("cutloss") or {}).get("status") or "ok").casefold() not in {"", "ok", "normal"}
    if tactic_id == "bubble":
        return str((regime.get("bubble_layer1") or {}).get("tier") or "") in {"주의", "위험", "거품정점"}
    if tactic_id in {"hourglass", "whipsaw", "vix_move", "reverse_vix", "skew"}:
        key = {"vix_move": "vix_move_joint", "reverse_vix": "reverse_vix", "skew": "skew_brake"}.get(tactic_id, tactic_id)
        item = regime.get(key) or {}
        return bool(item.get("active") or item.get("just_triggered"))
    if tactic_id == "move_band":
        item = regime.get("move_band") or {}
        return bool(item.get("active")) or (
            item.get("band") in {"caution", "trigger", "trigger_hold", "extreme"}
            and not bool(item.get("release"))
        )
    if tactic_id == "ammo_snapshot":
        item = regime.get("ammo_snapshot") or {}
        return bool(item.get("active") or item.get("just_created"))
    if tactic_id == "inflation":
        return str((regime.get("inflation_special") or {}).get("stage") or "off") != "off"
    if tactic_id == "crisis_alpha":
        return str((regime.get("crisis_alpha") or {}).get("stage") or "peace") != "peace"
    if tactic_id in {"golden_signal", "panic_release"}:
        return bool((regime.get(tactic_id) or {}).get("triggered"))
    if tactic_id == "factor_rotation":
        item = regime.get("factor_rotation") or {}
        return bool(item.get("switch_needed") or item.get("gray_zone"))
    if tactic_id == "tax":
        return bool((regime.get("tlh") or {}).get("active") or (regime.get("year_end_tlh") or {}).get("active"))
    return False


def tactic_states(regime: Mapping | None) -> list[dict]:
    """모든 전술의 활성 상태와 현재 근거를 레지스트리 순서로 반환한다."""
    r = regime or {}
    rows = []
    for spec in TACTIC_REGISTRY:
        source = spec["source"]
        if source == "tlh/year_end_tlh":
            evidence = {"tlh": r.get("tlh") or {}, "year_end_tlh": r.get("year_end_tlh") or {}}
        else:
            evidence = r.get(source)
            if not isinstance(evidence, Mapping):
                evidence = {source: evidence}
            else:
                evidence = dict(evidence)
        active = _active(spec["id"], r)
        destination_active = active
        if spec["id"] == "cutloss" and "adaptive_cutloss" in r:
            evidence = dict(adaptive_cutloss_signal(r))
            destination_active = evidence.get("status") in {"cutloss_1", "cutloss_2"}
        authority_tier = TACTIC_AUTHORITY.get(spec["id"], "PRODUCTION_OVERLAY")
        destination_enabled = authority_tier == "PRODUCTION_OVERLAY"
        rows.append({
            **spec,
            "active": active,
            "production_legacy_enabled": True,
            "authority_tier": authority_tier,
            "destination_enabled": destination_enabled,
            "destination_active": bool(destination_active and destination_enabled),
            "destination_status": (
                "ENABLED" if destination_enabled else "ARCHIVED_IN_ADAPTIVE"),
            "evidence": evidence,
        })
    return rows


def active_tactic_ids(regime: Mapping | None) -> list[str]:
    """현재 adaptive 생산 권위에서 실제로 겹치는 전술만 반환한다."""
    return [
        row["id"] for row in tactic_states(regime)
        if row["destination_active"]
    ]
