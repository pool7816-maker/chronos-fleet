"""생산 레짐과 ASK 계산기가 공유하는 선언형 전략 안전 경계.

임계값을 새로 만들지 않고 이미 채택된 Crisis Type, Annex D, SKEW,
VIX+MOVE, 모래시계, 휩소 판정을 행동과 계산 게이트에 일관되게 연결한다.
DB 읽기·쓰기와 주문 실행은 하지 않는다.
"""

from __future__ import annotations

from analyzers.policy_adapter import adaptive_cutloss_signal
from config import ADAPTIVE_GROWTH_POLICY, MDD_LEVELS, PORTFOLIO_TICKERS
from numeric_utils import finite_or_none


_PARKING_TICKER = "SGOV"


def build_strategy_controls(regime_result: dict) -> dict:
    """레짐 결과를 ASK/적립 계산용 전략 게이트로 정규화한다."""
    priority_value = finite_or_none(regime_result.get("priority"))
    priority = int(priority_value) if priority_value is not None else 4
    qqq_mdd = finite_or_none(regime_result.get("qqq_mdd"))
    crisis_type = (regime_result.get("crisis_scenario") or {}).get("type")
    level3_release = (
        qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level3"]
    )
    type3_hold = crisis_type == "Type3_Mixed" and not level3_release

    skew_divergence = bool(
        (regime_result.get("skew_divergence") or {}).get("active"))
    skew_brake = bool((regime_result.get("skew_brake") or {}).get("active"))
    cutloss = adaptive_cutloss_signal(regime_result)
    cutloss_active = cutloss.get("status") in ("cutloss_1", "cutloss_2")
    joint_raw = bool((regime_result.get("vix_move_joint") or {}).get("active"))
    # §4-3은 MDD 교전 단계가 시작되면 §2-D에 통제권을 넘긴다.
    joint_defense = joint_raw and priority not in (0, 1, 2)
    annex_tier = (regime_result.get("annex_d_4tier") or {}).get("tier")
    hourglass = bool((regime_result.get("hourglass") or {}).get("active"))
    whipsaw = bool((regime_result.get("whipsaw") or {}).get("active"))

    blocked_buy_tickers: set[str] = set()
    reasons: list[str] = []
    # Methodology §11/11.1: the brake's QLD gate is independent of divergence.
    # Use the adopted policy flag; do not infer permission from parking alone.
    if skew_brake and ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["skew"]["block_qld_buys"]:
        blocked_buy_tickers.add("QLD")
        reasons.append("§2-B SKEW 감속: QLD 신규 매수 중단")
    if skew_divergence:
        blocked_buy_tickers.add("QLD")
        reasons.append("§4-2 SKEW 다이버전스: QLD 신규 매수 중단")
    if annex_tier == "Orange":
        blocked_buy_tickers.add("QLD")
        reasons.append("Annex D Orange: QLD 신규 매수 중단")
    if cutloss_active:
        blocked_buy_tickers.add("QLD")
        reasons.append("QLD 컷로스 활성 · QQQ 추세 회복 확인 전 신규매수 중단")
    elif cutloss.get("evidence_status") == "UNAVAILABLE":
        blocked_buy_tickers.add("QLD")
        reasons.append("QQQ 추세 근거 미확인 · QLD 신규매수 보류")

    block_all_risk_buys = False
    contribution_park_pct = 0.0
    if type3_hold:
        block_all_risk_buys = True
        contribution_park_pct = 1.0
        reasons.append("Crisis Type 3: -30% 해제 전 위험자산 매수 보류")
    elif joint_defense:
        block_all_risk_buys = True
        contribution_park_pct = 1.0
        reasons.append("§4-3 VIX+MOVE 방어: 적립금 전액 60일 파킹")
    elif whipsaw:
        block_all_risk_buys = True
        contribution_park_pct = 1.0
        reasons.append("휩소 필터: 정기 적립 중단·SGOV 파킹")
    elif hourglass:
        block_all_risk_buys = True
        contribution_park_pct = 1.0
        reasons.append("모래시계: 모든 신규 매수 중단·SGOV 파킹")
    elif priority != 4:
        # 전술 BUY는 action_items 명시 종목만 별도 허용하고 정기 적립은 파킹한다.
        contribution_park_pct = 1.0
        reasons.append("전시/모래시계 우선순위: 정기 적립 중단·SGOV 파킹")
    else:
        if annex_tier == "Amber":
            contribution_park_pct = max(contribution_park_pct, 0.5)
            reasons.append("Annex D Amber: 신규 적립 50% 감속")
        if skew_brake or skew_divergence:
            contribution_park_pct = max(contribution_park_pct, 0.5)
            reasons.append("SKEW 안전장치: 신규 적립 50% 파킹")

    explicit_buy_tickers = sorted({
        str(item.get("ticker")).upper()
        for item in (regime_result.get("action_items") or [])
        if isinstance(item, dict)
        and str(item.get("action") or "").upper() == "BUY"
        and item.get("ticker")
    })
    return {
        "crisis_type": crisis_type,
        "type3_hold": type3_hold,
        "level3_release": level3_release,
        "skew_divergence": skew_divergence,
        "skew_brake": skew_brake,
        "cutloss_active": cutloss_active,
        "vix_move_joint": joint_defense,
        "annex_tier": annex_tier,
        "hourglass": hourglass,
        "whipsaw": whipsaw,
        "block_all_risk_buys": block_all_risk_buys,
        "blocked_buy_tickers": sorted(blocked_buy_tickers),
        "explicit_buy_tickers": explicit_buy_tickers,
        "contribution_park_pct": contribution_park_pct,
        "parking_ticker": _PARKING_TICKER,
        "reasons": reasons,
    }


def _survival_pct(ticker: str) -> float:
    asset = next(
        (a for a in PORTFOLIO_TICKERS if a.get("ticker") == ticker), None)
    return float((asset or {}).get("survival", 0.05)) * 100.0


def _holding_pct(holdings: dict, ticker: str) -> float:
    return float(finite_or_none((holdings or {}).get(ticker)) or 0.0)


def apply_declared_action_overrides(
    action_items: list[dict],
    *,
    priority: int,
    qqq_mdd: float | None,
    holdings: dict,
    crisis_scenario: dict | None,
    golden_signal: dict | None,
    skew_divergence: dict | None,
    vix_move_joint: dict | None,
    cutloss: dict | None = None,
    macro_light: str | None = None,
    sma20_days: int = 0,
    gear_state: str | None = None,
    hourglass: dict | None = None,
    whipsaw: dict | None = None,
    annex_tier: str | None = None,
) -> list[dict]:
    """채택된 Phase 13 판정을 action_items에 연결한다."""
    items = [dict(item) for item in action_items]
    priority_value = finite_or_none(priority)
    priority = int(priority_value) if priority_value is not None else 4
    qqq_mdd = finite_or_none(qqq_mdd)
    crisis_type = (crisis_scenario or {}).get("type")
    level3_release = qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level3"]

    # Type 2: 실제 보유 중인 GLD/TLT/EDV를 우선 수확한다.
    if crisis_type == "Type2_TechSolo" and priority in (0, 1):
        preferred = next(
            (ticker for ticker in ("GLD", "TLT", "EDV")
             if _holding_pct(holdings, ticker) > _survival_pct(ticker) + 0.5),
            None,
        )
        for item in items:
            if item.get("action") == "SELL" and item.get("ticker") == "수익권자산":
                if preferred:
                    item["ticker"] = preferred
                    item["current_pct"] = _holding_pct(holdings, preferred)
                item["reason"] = (
                    "Type 2 TechSolo 우선순위 — GLD/TLT/EDV 중 실제 보유 "
                    "자산을 먼저 매도. " + str(item.get("reason") or "")
                )
                break

        # 선발대 체결 뒤 Green·SMA20 회복 첫날에만 3일 대기를 단축한다.
        # QLD 컷로스가 살아 있으면 신규 가속 매수를 만들지 않는다.
        cutloss_active = (cutloss or {}).get("status") in (
            "cutloss_1", "cutloss_2")
        if (macro_light == "green" and (finite_or_none(sma20_days) or 0) >= 1
                and gear_state == "scout_qqq" and not cutloss_active):
            items = [
                item for item in items
                if not (str(item.get("action") or "").upper() == "BUY"
                        and item.get("ticker") == "QLD")
            ]
            items.insert(0, {
                "action": "BUY", "ticker": "QLD", "weapon": "QLD",
                "funding_fraction": 0.60, "funding_pool": "SGOV",
                "rule_id": "GEAR_MAIN1",
                "reason": (
                    "Type 2 TechSolo 가속 — QQQ 선발대 집행 후 Green + "
                    "SMA20 회복 확인, SGOV 통합 풀 60%를 QLD 본대 1차로 투하"
                ),
            })

    # Type 3: 매도는 유지하되 -30% 자동 해제 전 모든 BUY를 제거한다.
    if crisis_type == "Type3_Mixed" and not level3_release:
        items = [
            item for item in items
            if not (str(item.get("action") or "").upper() == "BUY"
                    and str(item.get("ticker") or "").upper() != _PARKING_TICKER)]
        items.insert(0, {
            "action": "HOLD", "ticker": "SGOV", "weapon": "SGOV",
            "blocked_by": "crisis_type3", "rule_id": "CRISIS_TYPE3_HOLD",
            "reason": (
                "Crisis Type 3 — 매도는 유지하되 모든 위험자산 매수 보류, "
                "SGOV 100% 파킹"),
        })

    # §4-2는 QLD 신규 매수 중단·적립 50% 파킹까지만 채택됐다.
    # SMA20 컷로스 타이트닝은 Phase 29에서 미채택이므로 여기서 만들지 않는다.
    if (skew_divergence or {}).get("active"):
        items = [
            item for item in items
            if not (str(item.get("action") or "").upper() == "BUY"
                    and item.get("ticker") == "QLD")
        ]
        items.insert(0, {
            "action": "HOLD", "ticker": "QLD", "weapon": "SGOV",
            "blocked_by": "skew_divergence", "rule_id": "SKEW_DIVERGENCE",
            "reason": (
                "§4-2 SKEW 다이버전스 — QLD 신규 매수 중단·적립 50% "
                "SGOV 파킹"),
        })

    # §4-3은 신규 발동 시에만 1회 절반 축소한다. 지속 ACTIVE마다 반복 매도 금지.
    joint = vix_move_joint or {}
    if joint.get("active") and priority not in (0, 1, 2):
        items = [
            item for item in items
            if not (str(item.get("action") or "").upper() == "BUY"
                    and item.get("ticker") != "SGOV")
        ]
        if joint.get("just_triggered"):
            current = _holding_pct(holdings, "QLD")
            reduction = finite_or_none(joint.get("qld_reduce"))
            reduction = min(1.0, max(0.0, reduction if reduction is not None else 0.5))
            target = max(
                _survival_pct("QLD"),
                current * (1.0 - reduction),
            )
            if current > target + 0.5:
                items.insert(0, {
                    "action": "SELL", "ticker": "QLD", "weapon": "SGOV",
                    "current_pct": round(current, 2),
                    "target_pct": round(target, 2),
                    "rule_id": "VIX_MOVE_JOINT",
                    "reason": (
                        "§4-3 VIX+MOVE 신규 발동 — QLD 현 비중의 50%를 "
                        "1회 축소 후 SGOV 파킹"),
                })
        items.insert(0, {
            "action": "HOLD", "ticker": "SGOV", "weapon": "SGOV",
            "blocked_by": "vix_move_joint", "rule_id": "VIX_MOVE_PARK",
            "reason": (
                "§4-3 VIX+MOVE 방어 유지 — 정기 적립 전액 SGOV 파킹 "
                "(§2-D MDD 단계 발동 시 해당 룰 우선)"),
        })

    # 골든은 QQQ 선발대와 매도를 보존하고 기존 QLD 본대 BUY만 대체한다.
    if ((golden_signal or {}).get("triggered")
            and not (crisis_type == "Type3_Mixed" and not level3_release)):
        inject = finite_or_none((golden_signal or {}).get("qld_inject"))
        inject = min(1.0, max(0.0, inject if inject is not None else 0.5))
        items = [
            item for item in items
            if not (str(item.get("action") or "").upper() == "BUY"
                    and item.get("ticker") == "QLD")
        ]
        items.insert(0, {
            "action": "BUY", "ticker": "QLD", "weapon": "QLD",
            "funding_fraction": inject,
            "funding_pool": "SGOV", "rule_id": "CRISIS_GOLDEN",
            "reason": (
                "위기 알파 골든 시그널 — SGOV 통합 풀 50%를 QLD에 즉시 투하"),
        })

    # 비정상 조합에서도 하위 가속 BUY가 상위 방어를 되살리지 못하게 마지막에
    # 권한을 교차 확인한다. 기존 임계는 바꾸지 않고 이미 판정된 상태만 사용한다.
    block_all_buys = (
        (crisis_type == "Type3_Mixed" and not level3_release)
        or (joint.get("active") and priority not in (0, 1, 2))
        or bool((hourglass or {}).get("active"))
        or bool((whipsaw or {}).get("active"))
    )
    block_qld_buy = (
        bool((skew_divergence or {}).get("active"))
        or (cutloss or {}).get("status") in ("cutloss_1", "cutloss_2")
        or annex_tier == "Orange"
    )
    if block_all_buys:
        items = [
            item for item in items
            if not (str(item.get("action") or "").upper() == "BUY"
                    and str(item.get("ticker") or "").upper() != _PARKING_TICKER)]
    elif block_qld_buy:
        items = [
            item for item in items
            if not (str(item.get("action") or "").upper() == "BUY"
                    and item.get("ticker") == "QLD")]

    return items
