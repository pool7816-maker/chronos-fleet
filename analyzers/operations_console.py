"""Phase 41 운용 콘솔 공통 읽기 모델."""

from __future__ import annotations

from strategy_registry import production_policy_display_name

from datetime import datetime
from typing import Mapping
from zoneinfo import ZoneInfo

from config import (
    ADAPTIVE_GROWTH_POLICY,
    LIVE_STRATEGY_POLICY,
    STRATEGY_MIGRATION_POLICY,
    VIX_WEATHER,
)
from numeric_utils import finite_or_none

from analyzers.panel_activation import (
    active_overlay_ids,
    default_open_panels,
    state_signature,
)
from analyzers.policy_adapter import VALID_STATES, normalize_market_state, policy_bands
from analyzers.strategy_transition import resolve_strategy_authority
from analyzers.system_health import collect_health_findings, finding, summarize_findings
from analyzers.tactic_registry import tactic_states
from analyzers.adaptive_engine import (
    adaptive_runtime_contract,
    build_adaptive_shadow_decision,
)
from strategy_registry import destination_asset_tickers, destination_strategic_tickers


CORE_TICKERS = tuple(ADAPTIVE_GROWTH_POLICY["permanent_core"])
VARIABLE_TICKERS = tuple(
    ticker for ticker in destination_asset_tickers() if ticker not in CORE_TICKERS
)
LEGACY_TICKERS = tuple(ADAPTIVE_GROWTH_POLICY.get("legacy_sleeve") or {})
NON_SATELLITE = destination_strategic_tickers()


def band_position(
    current_pct: float | None,
    band: Mapping | None,
    *,
    effective_hard_cap_pct: float | None = None,
) -> dict:
    """현재 비중을 자산별 soft/hard 밴드의 행동 어휘로 변환한다."""
    value = finite_or_none(current_pct)
    b = band or {}
    if value is None:
        return {"code": "NO_DATA", "label": "데이터 부족", "severity": "WARN"}

    def pct(key: str) -> float | None:
        parsed = finite_or_none(b.get(key))
        return float(parsed) * 100.0 if parsed is not None else None

    floor, soft_min, soft_max, cap = (
        pct("hard_floor"), pct("soft_min"), pct("soft_max"), pct("hard_cap")
    )
    if all(limit is None for limit in (floor, soft_min, soft_max, cap)):
        return {
            "code": "TARGET_ONLY",
            "label": "상태 목표 추적",
            "severity": "INFO",
        }
    if effective_hard_cap_pct is not None:
        cap = min(cap, effective_hard_cap_pct) if cap is not None else effective_hard_cap_pct
    if cap is not None and value > cap:
        return {"code": "ABOVE_HARD", "label": "감축 검토", "severity": "BLOCKED"}
    if floor is not None and value < floor:
        return {"code": "BELOW_HARD", "label": "긴급 복원", "severity": "BLOCKED"}
    if soft_min is not None and value < soft_min:
        return {"code": "BELOW_SOFT", "label": "복원 우선", "severity": "LIMIT"}
    if soft_max is not None and value > soft_max:
        return {"code": "ABOVE_SOFT", "label": "신규 매수 중지", "severity": "LIMIT"}
    return {"code": "IN_BAND", "label": "정상 유지", "severity": "OK"}


WEATHER_LABELS = {
    "cruise": "🟢 순항",
    "caution": "🟡 경계",
    "danger": "🟠 주의",
    "storm": "🔴 태풍",
    "emergency": "🚨 비상",
    "counterattack": "🔵 반격",
}


def describe_vix_weather(
    vix: float | None,
    weather: str | None,
    *,
    layer0_active: bool = False,
) -> dict:
    """내부 영문 상태를 사용자용 VIX 구간·조건 설명으로 변환한다."""
    value = finite_or_none(vix)
    raw = str(weather or "unknown")
    if value is None:
        return {
            "code": "unknown", "label": "⚪ 데이터 없음", "vix_band": "판정 불가",
            "reason": "VIX 값이 없어 시장 기상을 판정할 수 없습니다.",
        }
    if value < VIX_WEATHER["cruise"]:
        band = f"VIX < {VIX_WEATHER['cruise']}"
    elif value < VIX_WEATHER["caution"]:
        band = f"VIX {VIX_WEATHER['cruise']}~{VIX_WEATHER['caution']}"
    elif value < VIX_WEATHER["danger"]:
        band = f"VIX {VIX_WEATHER['caution']}~{VIX_WEATHER['danger']}"
    elif value < VIX_WEATHER["emergency"]:
        band = f"VIX {VIX_WEATHER['danger']}~{VIX_WEATHER['emergency']}"
    else:
        band = f"VIX ≥ {VIX_WEATHER['emergency']}"

    if raw == "counterattack":
        reason = "과거 VIX 경보 뒤 QQQ가 20·60일선 위이고 VIX가 20 아래로 복귀했습니다."
    elif VIX_WEATHER["cruise"] <= value < VIX_WEATHER["caution"]:
        reason = (
            "VIX 경계 구간이며 Layer 0 조기경보가 있어 경계로 판정합니다."
            if layer0_active
            else "VIX는 경계 구간이지만 Layer 0 조기경보가 없어 운용 상태는 순항을 유지합니다."
        )
    else:
        reason = f"{band} 구간의 운용 상태입니다."
    return {
        "code": raw,
        "label": WEATHER_LABELS.get(raw, raw),
        "vix_band": band,
        "reason": reason,
    }


def _asset_band_rows(policy_snapshot: Mapping | None) -> list[dict]:
    snap = policy_snapshot or {}
    bands = snap.get("bands") or {}
    accounting = snap.get("portfolio_accounting") or {}
    weights = accounting.get("weights_pct") or {}
    accounting_valid = bool(accounting.get("valid"))
    readiness = snap.get("structure_readiness") or {}
    satellite_weight = finite_or_none(readiness.get("satellite_weight_pct"))
    if satellite_weight is None:
        satellite_weight = sum(
            float(finite_or_none(value) or 0.0)
            for ticker, value in weights.items()
            if str(ticker).upper() not in NON_SATELLITE
        )
    qld_effective = finite_or_none((snap.get("qld_effective_cap") or {}).get("cap"))
    qld_effective_pct = qld_effective * 100.0 if qld_effective is not None else None
    rows = []
    for ticker in (*CORE_TICKERS, *VARIABLE_TICKERS, "CASH_EQUIV"):
        band = dict(bands.get(ticker) or {})
        current = (
            finite_or_none(readiness.get("cash_equiv_weight_pct"))
            if ticker == "CASH_EQUIV"
            else (
                (
                    finite_or_none(readiness.get("growth_bucket_weight_pct"))
                    if finite_or_none(readiness.get("growth_bucket_weight_pct")) is not None
                    else float(finite_or_none(weights.get("QQQM")) or 0.0)
                    + float(satellite_weight or 0.0)
                )
                if ticker == "QQQM" else finite_or_none(weights.get(ticker))
                if ticker in weights else (0.0 if accounting_valid else None)
            )
        )
        effective = qld_effective_pct if ticker == "QLD" else None
        if effective is not None:
            for boundary in ("hard_floor", "soft_min", "target", "soft_max", "hard_cap"):
                value = finite_or_none(band.get(boundary))
                if value is not None:
                    band[boundary] = min(value, effective / 100.0)
        verdict = band_position(current, band, effective_hard_cap_pct=effective)
        rows.append({
            "ticker": ticker,
            "display_label": "QQQM + 위성" if ticker == "QQQM" else ticker,
            "block": (
                "영구 코어" if ticker in CORE_TICKERS else
                "현금·탄약" if ticker == "CASH_EQUIV" else "가변 성장"
            ),
            "current_pct": current,
            "current_value_usd": (
                finite_or_none(accounting.get("cash_equiv_value_usd"))
                if ticker == "CASH_EQUIV" else None
            ),
            "target_pct": (finite_or_none(band.get("target")) or 0.0) * 100.0,
            "soft_min_pct": (
                finite_or_none(band.get("soft_min")) * 100.0
                if finite_or_none(band.get("soft_min")) is not None else None
            ),
            "soft_max_pct": (
                finite_or_none(band.get("soft_max")) * 100.0
                if finite_or_none(band.get("soft_max")) is not None else None
            ),
            "hard_floor_pct": (
                finite_or_none(band.get("hard_floor")) * 100.0
                if finite_or_none(band.get("hard_floor")) is not None else None
            ),
            "hard_cap_pct": (
                finite_or_none(band.get("hard_cap")) * 100.0
                if finite_or_none(band.get("hard_cap")) is not None else None
            ),
            "effective_hard_cap_pct": effective,
            "status": verdict,
        })
        if ticker == "CASH_EQUIV" and rows[-1]["current_value_usd"] is None:
            total = finite_or_none(accounting.get("total_value_usd"))
            if total is not None and current is not None:
                rows[-1]["current_value_usd"] = float(total) * float(current) / 100.0
    return rows


def asset_band_rows(policy_snapshot: Mapping | None) -> list[dict]:
    """현재 정책의 자산 밴드를 화면·AI가 공유하는 공개 읽기 모델로 반환한다."""
    return _asset_band_rows(policy_snapshot)


def _structure_blocks(policy_snapshot: Mapping | None) -> list[dict]:
    snap = policy_snapshot or {}
    accounting = snap.get("portfolio_accounting") or {}
    weights = {
        str(key).upper(): float(finite_or_none(value) or 0.0)
        for key, value in (accounting.get("weights_pct") or {}).items()
    }
    readiness = snap.get("structure_readiness") or {}
    cash_equiv = float(finite_or_none(readiness.get("cash_equiv_weight_pct")) or 0.0)
    core = sum(weights.get(ticker, 0.0) for ticker in CORE_TICKERS)
    qld = weights.get("QLD", 0.0)
    legacy = weights.get("QUAL", 0.0)
    satellite = finite_or_none(readiness.get("satellite_weight_pct"))
    if satellite is None:
        satellite = sum(value for ticker, value in weights.items() if ticker not in NON_SATELLITE)
    state = str(snap.get("market_state") or "Green")
    state_bands = ADAPTIVE_GROWTH_POLICY["growth_by_state"].get(
        state, ADAPTIVE_GROWTH_POLICY["growth_by_state"]["Green"])
    growth_target = (
        float(state_bands["QLD"]["target"])
        + float(state_bands["QQQM"]["target"])
    ) * 100.0
    growth_bucket = weights.get("QQQM", 0.0) + float(satellite)
    bucket_band = state_bands["QQQM"]
    cash_target = float(state_bands["CASH_EQUIV"]["target"]) * 100.0
    return [
        {"id": "core", "label": "영구 코어", "current_pct": core,
         "target_pct": 50.0, "target": "50%"},
        {"id": "growth", "label": "가변 성장", "current_pct": qld + growth_bucket,
         "target_pct": growth_target, "target": f"{growth_target:.0f}%",
         "satellite_included_pct": float(satellite),
         "qqqm_included_pct": weights.get("QQQM", 0.0),
         "integrated_bucket_pct": growth_bucket,
         "integrated_bucket_target_pct": float(bucket_band["target"]) * 100.0,
         "integrated_bucket_soft_min_pct": float(bucket_band["soft_min"]) * 100.0,
         "integrated_bucket_soft_max_pct": float(bucket_band["soft_max"]) * 100.0,
         "integrated_bucket_hard_floor_pct": float(bucket_band["hard_floor"]) * 100.0,
         "integrated_bucket_hard_cap_pct": float(bucket_band["hard_cap"]) * 100.0,
         "satellite_theme_evidence": readiness.get("satellite_theme_evidence")},
        {"id": "cash", "label": "현금·탄약", "current_pct": cash_equiv,
         "target_pct": cash_target, "target": f"{cash_target:.0f}%"},
        {"id": "legacy", "label": "구체제 잔여", "current_pct": legacy,
         "target_pct": 0.0, "target": "0%"},
    ]


def _execution_state(regime: Mapping, portfolio_status: Mapping, authority: Mapping) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if regime.get("actions_usable") is False:
        reasons.append("행동 영향 판정기 실패")
        return "BLOCKED_DATA", reasons
    dq = regime.get("data_quality") or {}
    level = str(dq.get("level") or "unknown").casefold()
    if level in {"blocked", "unknown", "missing", "error", ""}:
        reasons.append(str(dq.get("label") or "핵심 데이터 신뢰도 부족"))
        return "BLOCKED_DATA", reasons
    if not portfolio_status.get("usable_for_actions"):
        reasons.append(str(portfolio_status.get("reason") or "포트폴리오 스냅샷 사용 불가"))
        return "BLOCKED_PORTFOLIO", reasons
    if level == "hold_new_buys":
        reasons.append(str(dq.get("label") or "신규 매수 보류"))
        return "HOLD_NEW_BUYS", reasons
    if not authority.get("adaptive_production"):
        reasons.append(str(
            authority.get("fallback_reason")
            or f"{production_policy_display_name()} 생산 전환 권한을 확인할 수 없음"
        ))
        return "BLOCKED_POLICY_AUTHORITY", reasons
    return "READY", reasons


def classify_transition_alignment(
    action: str | None,
    current_pct: float | None,
    candidate_target_pct: float | None,
    proposed_pct: float | None = None,
) -> dict:
    """현행 방향이 후보 전략 목표와의 거리를 줄이는지 설명한다.

    실제 지시를 수정하지 않는 관찰 계층이다. 동일 목표·정보성 행동·결측은 중립으로
    두어 후보 정책이 생산 권위를 우회하지 못하게 한다.
    """
    direction = str(action or "").upper()
    current = finite_or_none(current_pct)
    target = finite_or_none(candidate_target_pct)
    if direction not in {"BUY", "SELL"} or current is None or target is None:
        return {"code": "NEUTRAL", "label": "전환 중립", "reason": "비교 가능한 매매 방향 또는 목표가 없습니다."}
    proposed = finite_or_none(proposed_pct)
    if proposed is not None:
        before = abs(current - target)
        after = abs(proposed - target)
        if after + 0.05 < before:
            return {"code": "ALIGNED", "label": "전환 정렬", "reason": f"{production_policy_display_name()} 목표와의 거리를 줄이는 방향입니다."}
        if after > before + 0.05:
            return {
                "code": "DIVERGENT", "label": "전환 비정렬",
                "reason": f"현행 정책상 방향이지만 {production_policy_display_name()} 목표와의 거리를 늘립니다. 실행 전 전환 관점 재검토가 필요합니다.",
            }
    delta = target - current
    if abs(delta) <= 0.05:
        return {"code": "NEUTRAL", "label": "전환 중립", "reason": f"이미 {production_policy_display_name()} 목표 부근입니다."}
    aligned = (direction == "BUY" and delta > 0) or (direction == "SELL" and delta < 0)
    if aligned:
        return {"code": "ALIGNED", "label": "전환 정렬", "reason": f"{production_policy_display_name()} 목표와의 거리를 줄이는 방향입니다."}
    return {
        "code": "DIVERGENT", "label": "전환 비정렬",
        "reason": f"현행 정책상 방향이지만 {production_policy_display_name()} 목표와의 거리를 늘립니다. 실행 전 전환 관점 재검토가 필요합니다.",
    }


def _actual_action_rows(regime: Mapping, candidate_bands: list[dict]) -> list[dict]:
    by_ticker = {str(row.get("ticker") or "").upper(): row for row in candidate_bands}
    rows = []
    for raw in regime.get("action_items") or []:
        if not isinstance(raw, Mapping):
            continue
        ticker = str(raw.get("ticker") or "").upper()
        band = by_ticker.get(ticker) or {}
        execution = raw.get("execution") or {}
        alignment = classify_transition_alignment(
            raw.get("action"), band.get("current_pct"), band.get("target_pct"),
            finite_or_none(raw.get("target_pct")))
        rows.append({
            "action": str(raw.get("action") or "INFO").upper(),
            "ticker": ticker or "—",
            "target_pct": finite_or_none(raw.get("target_pct")),
            "reason": raw.get("reason") or "—",
            "execution_state": execution.get("state") or "INFO",
            "required_usd": finite_or_none(execution.get("required_usd")),
            "cash_available_usd": finite_or_none(execution.get("cash_available_usd")),
            "cash_shortfall_usd": finite_or_none(execution.get("cash_shortfall_usd")),
            "funding_options": list(execution.get("funding_options") or []),
            "candidate_current_pct": band.get("current_pct"),
            "candidate_target_pct": band.get("target_pct"),
            "transition_alignment": alignment,
        })
    return rows


def _adaptive_transition_action_rows(transition: Mapping) -> list[dict]:
    """현재 adaptive 생산 정책의 구조 교정 방향을 공통 action 계약으로 투영한다."""
    action_map = {
        "REVIEW_TRIM": "SELL",
        "REVIEW_TRIM_CAP": "SELL",
        "REVIEW_EXIT": "SELL",
        "REVIEW_RAISE": "BUY",
        "REVIEW_BUILD_CASH": "BUILD_CASH",
        "REVIEW_RESTORE_FLOOR": "BUY",
    }
    funding = transition.get("funding") or {}
    rows = []
    for raw in transition.get("actions") or []:
        code = str(raw.get("action") or "REVIEW").upper()
        rows.append({
            "action": action_map.get(code, code),
            "plan_action": code,
            "ticker": str(raw.get("ticker") or "—").upper(),
            "current_pct": finite_or_none(raw.get("current_weight_pct")),
            "target_pct": finite_or_none(raw.get("review_target_weight_pct")),
            "delta_pct": finite_or_none(raw.get("delta_weight_pct")),
            "reason": raw.get("reason") or f"{production_policy_display_name()} 구조 전환",
            "execution_state": "CANONICAL_PLAN_REQUIRED",
            "indicative_value_usd": finite_or_none(
                raw.get("indicative_value_usd")),
            "estimated_commission_usd": finite_or_none(
                raw.get("estimated_commission_usd")),
            "funding_state": funding.get("state"),
            "funding_options": list(funding.get("options") or []),
            "transition_alignment": {
                "code": "ALIGNED",
                "label": f"{production_policy_display_name()} 생산 정렬",
                "reason": "현재 생산 정책의 구조 전환 방향입니다.",
            },
            "order_authority": "DIRECTION_ONLY",
        })
    return rows


def build_operations_snapshot(
    *,
    regime: Mapping | None = None,
    quadrant_snapshot: Mapping | None = None,
    policy_snapshot: Mapping | None = None,
    migration_state: Mapping | None = None,
    portfolio_snapshot: Mapping | None = None,
    portfolio_status: Mapping | None = None,
    user_constraints: Mapping | None = None,
    risk_budget: Mapping | None = None,
    hard_cap_streaks: Mapping[str, int] | None = None,
    bond_defense_overlay: Mapping | None = None,
    satellite_theme_by_ticker: Mapping[str, str] | None = None,
    include_collection_health: bool = True,
    include_archived_reference: bool = False,
    now: datetime | None = None,
) -> dict:
    """주입 인자가 없을 때만 최신 정본을 읽어 공통 화면 스냅샷을 만든다."""
    live_read = regime is None
    live_policy_read = policy_snapshot is None
    policy_overlay_error: str | None = None
    if live_read:
        from analyzers.regime import evaluate_regime
        regime = evaluate_regime()
    if quadrant_snapshot is None and live_read:
        try:
            from analyzers.period_analytics import get_quadrant_snapshot
            quadrant_snapshot = get_quadrant_snapshot(period_label="현재")
        except Exception:
            quadrant_snapshot = None
    if policy_snapshot is None:
        from database import load_latest_strategy_policy_snapshot
        policy_snapshot = load_latest_strategy_policy_snapshot()
    if migration_state is None:
        from database import load_strategy_migration_state
        migration_state = load_strategy_migration_state()
    if hard_cap_streaks is None and live_policy_read:
        try:
            from database import load_adaptive_hard_cap_streaks

            hard_cap_streaks = load_adaptive_hard_cap_streaks()
        except Exception:
            # 보조 지속성 파생값 조회 실패가 화면 전체를 깨뜨리지는 않되, 임의로
            # 초과 지속을 인정해 매도 검토를 만들지도 않는다.
            hard_cap_streaks = {}
    satellite_themes = dict(satellite_theme_by_ticker or {})
    if satellite_theme_by_ticker is None and live_policy_read:
        try:
            from database import satellite_theme_map

            satellite_themes = satellite_theme_map()
        except Exception:
            satellite_themes = {}
    if portfolio_snapshot is None:
        from database import load_authoritative_portfolio_snapshot
        portfolio_snapshot = load_authoritative_portfolio_snapshot()
    if portfolio_status is None:
        from analyzers.regime import holdings_snapshot_status
        portfolio_status = holdings_snapshot_status()
    if live_policy_read and policy_snapshot:
        try:
            from analyzers.cash_accounting import overlay_cash_on_policy_snapshot
            policy_snapshot = overlay_cash_on_policy_snapshot(dict(policy_snapshot))
        except Exception as exc:
            # 저장 정책은 설명용 폴백으로 보존하되, 최신 회계 연결
            # 실패를 정상으로 위장하지 않고 주문·수량 권위를 차단한다.
            policy_overlay_error = f"{type(exc).__name__}: {exc}"

    r = dict(regime or {})
    snap = dict(policy_snapshot or {})
    migration = dict(migration_state or {})
    auth = resolve_strategy_authority(snap, migration)
    runtime_contract = adaptive_runtime_contract(auth)
    market_state = str(
        snap.get("market_state")
        or (r.get("annex_d_4tier") or {}).get("tier")
        or "Unknown"
    )
    try:
        market_state = normalize_market_state(market_state)
    except ValueError:
        pass

    if not snap and market_state in VALID_STATES:
        snap = {
            "as_of_date": r.get("date"),
            "market_state": market_state,
            "bands": policy_bands(market_state),
            "portfolio_accounting": {"valid": False, "weights_pct": {}},
            "structure_readiness": {},
            "transition_plan": {},
        }

    tactics = tactic_states(r)
    overlays = [
        item["id"] for item in tactics
        if (
            item.get("destination_active")
            if auth.get("adaptive_production") else item["active"]
        )
    ]
    execution_state, execution_reasons = _execution_state(r, portfolio_status or {}, auth)
    if policy_overlay_error:
        execution_state = "BLOCKED_POLICY_ACCOUNTING"
        execution_reasons = [
            "최신 포트폴리오·현금 회계를 정책 스냅샷에 연결하지 못했습니다."
        ]
    if runtime_contract["state"] == "BLOCKED_POLICY_ENGINE":
        execution_state = "BLOCKED_POLICY_ENGINE"
        execution_reasons = [runtime_contract["reason"]]
    # 저장 스냅샷의 전환안은 사용자 비용·위험 입력보다 오래됐을 수 있다. 화면과
    # DecisionPacket은 읽기 시점의 유효 입력으로 항상 다시 계산한다.
    try:
        from analyzers.strategy_transition import build_structure_transition_plan
        if user_constraints is None and live_policy_read:
            from analyzers.user_constraints import load_effective_user_constraints

            user_constraints = load_effective_user_constraints()

        transition = build_structure_transition_plan(
            snap, user_constraints=user_constraints)
        snap["transition_plan"] = transition
    except Exception:
        transition = snap.get("transition_plan") or {}
    if risk_budget is None and live_policy_read:
        try:
            from analyzers.portfolio_risk_budget import load_current_risk_budget

            risk_budget = load_current_risk_budget()
        except Exception as exc:
            risk_budget = {
                "available": False,
                "reason": f"위험예산 조회 실패: {type(exc).__name__}",
            }
    if bond_defense_overlay is None and live_policy_read:
        try:
            from analyzers.bond_stock_comovement import load_current_bond_defense_overlay

            bond_defense_overlay = load_current_bond_defense_overlay()
        except Exception as exc:
            bond_defense_overlay = {
                "schema_version": "bond_defense_regime.v1",
                "authority": "RESEARCH_SHADOW",
                "orders_enabled": False,
                "state": "BLOCKED_DATA",
                "label": "채권 역할 판정 보류",
                "reason": f"채권 동행성 조회 실패: {type(exc).__name__}",
            }
    elif bond_defense_overlay is None:
        bond_defense_overlay = {
            "schema_version": "bond_defense_regime.v1",
            "authority": "RESEARCH_SHADOW",
            "orders_enabled": False,
            "state": "BLOCKED_DATA",
            "label": "채권 역할 판정 미주입",
            "reason": "테스트/주입 스냅샷에 채권 동행성 판정이 없습니다.",
        }
    risk_budget = dict(risk_budget or {
        "available": False,
        "reason": "위험예산이 주입되지 않음",
    })
    risk_override = any(
        str(row.get("state")) == "BREACH"
        for row in ((risk_budget.get("policy") or {}).get("checks") or [])
    )
    funding = transition.get("funding") or {}
    phase = str(
        migration.get("phase")
        or snap.get("migration_phase")
        or STRATEGY_MIGRATION_POLICY["default_phase"]
    )
    panels = default_open_panels(
        market_state=market_state,
        overlays=overlays,
        execution_state=execution_state,
        migration_phase=phase,
        transition_state=transition.get("state"),
        funding_state=funding.get("state"),
    )
    findings = collect_health_findings(
        regime=r,
        portfolio_status=portfolio_status,
        policy_snapshot=policy_snapshot,
        authority=auth,
        bond_defense_overlay=bond_defense_overlay,
        include_collection=include_collection_health,
    )
    if policy_overlay_error:
        findings.append(finding(
            "policy_accounting_overlay_failed",
            category="strategy_engine",
            severity="BLOCKED",
            title="포트폴리오·정책 연결 실패",
            summary=(
                "저장된 정책은 보존됐지만 최신 보유·현금·전환안을 "
                "재계산하지 못해 주문 수량 판단을 보류합니다."
            ),
            impact_scope=("BAND_CALCULATION", "ALL_ACTIONS"),
            repair_action_id="inspect_policy_accounting",
            details={"error": policy_overlay_error},
        ))
    signature = state_signature(
        as_of_date=snap.get("as_of_date") or r.get("date"),
        market_state=market_state,
        overlays=overlays,
        execution_state=execution_state,
        production_policy_version=auth.get(
            "production_policy_version", LIVE_STRATEGY_POLICY["policy_version"]
        ),
        migration_phase=phase,
        funding_state=funding.get("state"),
    )
    quadrant_snapshot = dict(quadrant_snapshot or r.get("quadrant_snapshot") or {})
    quadrant = (
        quadrant_snapshot.get("quadrant_label")
        or quadrant_snapshot.get("quadrant")
        or r.get("quadrant_label")
        or r.get("quadrant")
        or "—"
    )
    layer0 = r.get("layer0") or {}
    layer0_active = bool(layer0.get("active") or layer0.get("active_count"))
    weather_detail = describe_vix_weather(
        r.get("vix"), r.get("vix_weather"), layer0_active=layer0_active)

    candidate_bands = _asset_band_rows(snap)
    legacy_actions = _actual_action_rows(r, candidate_bands) if include_archived_reference else []
    actual_actions = (
        _adaptive_transition_action_rows(transition)
        if auth.get("adaptive_production") else []
    )
    accounting = snap.get("portfolio_accounting") or {}
    adaptive_market_values = {
        str(ticker).upper(): value
        for ticker, value in (accounting.get("market_values_usd") or {}).items()
        if str(ticker).upper() not in {"SGOV", "CASH_EQUIV"}
    }
    try:
        from analyzers.strategy_controls import build_strategy_controls

        adaptive_controls = build_strategy_controls(r)
    except Exception:
        adaptive_controls = {"block_all_risk_buys": True}
    try:
        adaptive_shadow = build_adaptive_shadow_decision(
            authority=auth,
            market_state=market_state,
            # cash_equiv_value_usd가 SGOV+현금을 이미 포함하므로 분모에 SGOV를
            # 다시 더하지 않는다.
            market_values_usd=adaptive_market_values,
            cash_equiv_value_usd=float(
                finite_or_none(accounting.get("cash_equiv_value_usd")) or 0.0),
            qqq_mdd=finite_or_none(r.get("qqq_mdd")),
            gear_state=r.get("gear_state"),
            economic_quadrant=quadrant,
            qld_effective_cap_pct=(
                finite_or_none((snap.get("qld_effective_cap") or {}).get("cap")) * 100.0
                if finite_or_none((snap.get("qld_effective_cap") or {}).get("cap")) is not None
                else None
            ),
            month_end_streaks=hard_cap_streaks or {},
            risk_override=risk_override,
            sma20_confirmed=int(r.get("qqq_sma20_days") or 0) >= 3,
            sma60_confirmed="추세 유지" in str(r.get("qqq_sma60_status") or ""),
            risk_buys_blocked=bool(adaptive_controls.get("block_all_risk_buys")),
            blocked_buy_tickers=adaptive_controls.get("blocked_buy_tickers") or (),
            contribution_park_fraction=float(
                adaptive_controls.get("contribution_park_pct") or 0.0),
            satellite_theme_by_ticker=satellite_themes,
        )
    except Exception as exc:
        adaptive_shadow = {
            "schema_version": "adaptive_shadow_decision.v1",
            "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
            "review_only": True,
            "orders_enabled": False,
            "state": "BLOCKED_ENGINE",
            "reason": f"adaptive 그림자 계산 실패: {type(exc).__name__}",
        }
    from analyzers.portfolio_trim import portfolio_trim_judgment

    observed_at = now or datetime.now(ZoneInfo("Asia/Seoul"))
    console = {
        "schema_version": "phase44.v1",
        "generated_at_kst": observed_at.astimezone(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "source_as_of": {
            "market": r.get("date") or snap.get("as_of_date"),
            "portfolio": (portfolio_snapshot or {}).get("date"),
            "policy": snap.get("as_of_date"),
            "bond_comovement": (bond_defense_overlay or {}).get("as_of_date"),
        },
        "authority": auth,
        "migration_state": migration,
        "market_context": {
            "economic_quadrant": quadrant,
            "economic_quadrant_detail": quadrant_snapshot,
            "market_state": market_state,
            "label": r.get("label") or "상태 정보 없음",
            "active_rule": r.get("active_rule") or "—",
            "macro_light": r.get("macro_light"),
            "vix_weather": r.get("vix_weather"),
            "vix_weather_detail": weather_detail,
            "qqq_mdd": r.get("qqq_mdd"),
            "vix": r.get("vix"),
            "gear_state": r.get("gear_state") or "standby",
            "crisis_type": (r.get("crisis_scenario") or {}).get("type") or "평시",
            "active_overlays": overlays,
            "single_confirmation_watch": (
                (r.get("annex_d_4tier") or {}).get(
                    "single_confirmation_watch") or {}
            ),
            "bond_defense_regime": dict(bond_defense_overlay or {}),
        },
        "execution": {
            "state": execution_state,
            "reasons": execution_reasons,
            "actions_usable": bool(
                r.get("actions_usable", True) and not policy_overlay_error),
            "policy_runtime": runtime_contract,
            "policy_accounting_overlay": {
                "status": "failed" if policy_overlay_error else "ok",
                "error": policy_overlay_error,
            },
        },
        "strategy_horizons": {
            "actual": {
                "policy_version": auth.get("production_policy_version")
                or LIVE_STRATEGY_POLICY["policy_version"],
                "authority": auth.get("policy_authority"),
                "actions": actual_actions,
            },
            "destination": {
                "policy_version": auth.get("candidate_policy_version")
                or ADAPTIVE_GROWTH_POLICY["policy_version"],
                "authority": (
                    "PRODUCTION" if auth.get("adaptive_production")
                    else "BLOCKED_POLICY_AUTHORITY"
                ),
                "market_state": market_state,
                "bands": candidate_bands,
                "long_term_direction": ADAPTIVE_GROWTH_POLICY[
                    "long_term_direction_kr"
                ],
                "shadow_decision": adaptive_shadow,
            },
            "conflict_count": sum(
                1 for item in actual_actions
                if item["transition_alignment"]["code"] == "DIVERGENT"
            ),
        },
        "policy_snapshot": snap,
        "portfolio_snapshot": dict(portfolio_snapshot or {}),
        "portfolio_status": dict(portfolio_status or {}),
        "portfolio": {
            "accounting": snap.get("portfolio_accounting") or {},
            "structure_blocks": _structure_blocks(snap),
            "asset_bands": candidate_bands,
            "transition": transition,
            "risk_budget": risk_budget,
        },
        "tactics": tactics,
        "strategy_controls": adaptive_controls,
        "health": {**summarize_findings(findings), "findings": findings},
        "regime": r,
        "ui": {"state_signature": signature, "default_open_panels": panels},
    }
    if include_archived_reference:
        console["strategy_horizons"]["legacy_reference"] = {
            "policy_version": auth.get("archived_policy_version"),
            "authority": "ARCHIVED_REFERENCE",
            "actions": legacy_actions,
        }
        console["strategy_horizons"]["legacy_conflict_count"] = sum(
            item["transition_alignment"]["code"] == "DIVERGENT" for item in legacy_actions
        )
    console["portfolio_trim"] = portfolio_trim_judgment(console, now=observed_at)
    return console
