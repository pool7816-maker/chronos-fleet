"""Declared strategy controls shared by regime actions and ASK planning.

This module contains only pure policy composition.  It does not read the DB,
write state, or place orders.  The purpose is to keep the v2026.05.22/27
overrides identical in the dashboard action list and the deterministic ASK
calculator.
"""

from __future__ import annotations

from config import MDD_LEVELS, PORTFOLIO_TICKERS


_PARKING_TICKER = "SGOV"


def build_strategy_controls(regime_result: dict) -> dict:
    """Normalize action-affecting strategy gates from a regime result."""
    priority = int(regime_result.get("priority", 4))
    qqq_mdd = regime_result.get("qqq_mdd")
    crisis = regime_result.get("crisis_scenario") or {}
    crisis_type = crisis.get("type")
    level3_release = (
        qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level3"]
    )
    type3_hold = crisis_type == "Type3_Mixed" and not level3_release

    skew_active = bool((regime_result.get("skew_divergence") or {}).get("active"))
    joint_active_raw = bool((regime_result.get("vix_move_joint") or {}).get("active"))
    # §4-3 explicitly yields to §2-D once an MDD combat stage is active.
    joint_defense = joint_active_raw and priority not in (0, 1, 2)
    annex_tier = (regime_result.get("annex_d_4tier") or {}).get("tier")
    hourglass = bool((regime_result.get("hourglass") or {}).get("active"))

    blocked_buy_tickers: set[str] = set()
    reasons: list[str] = []
    if skew_active:
        blocked_buy_tickers.add("QLD")
        reasons.append("§4-2 SKEW 다이버전스: QLD 신규 매수 중단")
    if annex_tier == "Orange":
        blocked_buy_tickers.add("QLD")
        reasons.append("Annex D Orange: QLD 신규 매수 중단")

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
    elif hourglass:
        block_all_risk_buys = True
        contribution_park_pct = 1.0
        reasons.append("모래시계: 신규 매수 중단·SGOV 파킹")
    elif priority != 4:
        # 월 적립은 딥바이 기어와 별개다. 전시에는 70/30 적립을 실행하지 않는다.
        contribution_park_pct = 1.0
        reasons.append("전시/경보 우선순위: 정기 적립 중단·SGOV 파킹")
    else:
        if annex_tier == "Amber":
            contribution_park_pct = max(contribution_park_pct, 0.5)
            reasons.append("Annex D Amber: 신규 적립 50% 감속")
        if skew_active:
            contribution_park_pct = max(contribution_park_pct, 0.5)
            reasons.append("§4-2 SKEW 다이버전스: 신규 적립 50% 파킹")

    explicit_buy_tickers = sorted({
        str(item.get("ticker"))
        for item in (regime_result.get("action_items") or [])
        if isinstance(item, dict)
        and str(item.get("action") or "").upper() == "BUY"
        and item.get("ticker")
    })
    return {
        "crisis_type": crisis_type,
        "type3_hold": type3_hold,
        "level3_release": level3_release,
        "skew_divergence": skew_active,
        "vix_move_joint": joint_defense,
        "annex_tier": annex_tier,
        "block_all_risk_buys": block_all_risk_buys,
        "blocked_buy_tickers": sorted(blocked_buy_tickers),
        "explicit_buy_tickers": explicit_buy_tickers,
        "contribution_park_pct": contribution_park_pct,
        "parking_ticker": _PARKING_TICKER,
        "reasons": reasons,
    }


def _survival_pct(ticker: str) -> float:
    asset = next((a for a in PORTFOLIO_TICKERS if a.get("ticker") == ticker), None)
    return float((asset or {}).get("survival", 0.05)) * 100.0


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
    macro_light: str | None = None,
    sma20_days: int = 0,
    gear_state: str | None = None,
) -> list[dict]:
    """Wire Phase 13 signals into actionable items without changing thresholds."""
    items = [dict(item) for item in action_items]
    crisis = crisis_scenario or {}
    crisis_type = crisis.get("type")
    level3_release = qqq_mdd is not None and qqq_mdd <= MDD_LEVELS["level3"]

    # Type 2 changes the first liquidation target.  Use only an actually held
    # instrument; otherwise preserve the abstract profitable-asset instruction.
    if crisis_type == "Type2_TechSolo" and priority in (0, 1):
        preferred = next(
            (t for t in ("GLD", "TLT", "EDV")
             if float(holdings.get(t, 0.0) or 0.0) > _survival_pct(t) + 0.5),
            None,
        )
        for item in items:
            if item.get("action") == "SELL" and item.get("ticker") == "수익권자산":
                if preferred:
                    item["ticker"] = preferred
                    item["current_pct"] = float(holdings.get(preferred, 0.0))
                item["reason"] = (
                    "Type 2 TechSolo 우선순위 — GLD/TLT/EDV 중 실제 보유 자산을 "
                    "먼저 매도한 뒤 QQQ 회복 기어를 적용. " + str(item.get("reason") or "")
                )
                break

        # Type 2 acceleration applies to main tranche 1 only.  Keep the QQQ
        # scout sequence: after it is filled, Green + first SMA20 recovery day
        # shortens the normal three-day wait and deploys 60% of the live pool.
        if (macro_light == "green" and int(sma20_days or 0) >= 1
                and gear_state == "scout_qqq"):
            items = [
                i for i in items
                if not (str(i.get("action") or "").upper() == "BUY"
                        and i.get("ticker") == "QLD")
            ]
            items.insert(0, {
                "action": "BUY", "ticker": "QLD", "weapon": "QLD",
                "funding_fraction": 0.60, "funding_pool": "SGOV",
                "rule_id": "GEAR_MAIN1",
                "reason": (
                    "Type 2 TechSolo 가속 — QQQ 선발대 집행 후 Green + "
                    "SMA20 회복 확인, 3일 대기를 단축해 SGOV 통합 풀 60%를 "
                    "QLD 본대 1차로 투하"
                ),
            })

    # Type 3 is the conservative catch-all.  Sells remain valid, all risk BUYs
    # are suppressed until the constitutional -30% release.
    if crisis_type == "Type3_Mixed" and not level3_release:
        items = [i for i in items if str(i.get("action") or "").upper() != "BUY"]
        items.insert(0, {
            "action": "HOLD", "ticker": "SGOV", "weapon": "SGOV",
            "blocked_by": "crisis_type3", "rule_id": "CRISIS_TYPE3_HOLD",
            "reason": "Crisis Type 3 — 매도는 유지하되 모든 위험자산 매수 보류, SGOV 100% 파킹",
        })

    # §4-2 always forbids a new QLD buy while active.  The SMA20 cut-loss
    # tightening itself is evaluated in _judge_qld_cutloss.
    if (skew_divergence or {}).get("active"):
        items = [
            i for i in items
            if not (str(i.get("action") or "").upper() == "BUY" and i.get("ticker") == "QLD")
        ]
        items.insert(0, {
            "action": "HOLD", "ticker": "QLD", "weapon": "SGOV",
            "blocked_by": "skew_divergence", "rule_id": "SKEW_DIVERGENCE",
            "reason": "§4-2 SKEW 다이버전스 — QLD 신규 매수 중단·적립 50% SGOV 파킹",
        })

    # §4-3 is a one-time half reduction.  Persistent ACTIVE state must not halve
    # the already-reduced holding again on every collection run.  §2-D MDD stages
    # override this rule by contract.
    joint = vix_move_joint or {}
    if joint.get("active") and priority not in (0, 1, 2):
        items = [
            i for i in items
            if not (str(i.get("action") or "").upper() == "BUY" and i.get("ticker") != "SGOV")
        ]
        if joint.get("just_triggered"):
            current = float(holdings.get("QLD", 0.0) or 0.0)
            target = max(_survival_pct("QLD"), current * (1.0 - float(joint.get("qld_reduce", 0.5))))
            if current > target + 0.5:
                items.insert(0, {
                    "action": "SELL", "ticker": "QLD", "weapon": "SGOV",
                    "current_pct": round(current, 2), "target_pct": round(target, 2),
                    "rule_id": "VIX_MOVE_JOINT",
                    "reason": "§4-3 VIX+MOVE 신규 발동 — QLD 현 비중의 50%를 1회 축소 후 SGOV 파킹",
                })
        items.insert(0, {
            "action": "HOLD", "ticker": "SGOV", "weapon": "SGOV",
            "blocked_by": "vix_move_joint",
            "reason": "§4-3 VIX+MOVE 방어 유지 — 정기 적립 전액 SGOV 파킹 (§2-D MDD 단계가 발동하면 그 룰 우선)",
        })

    # Golden signal is an explicit acceleration, not an informational badge.
    # It supersedes another QLD main-tranche BUY, while the methodology
    # explicitly keeps an already-declared QQQ scout and all required sells.
    if (golden_signal or {}).get("triggered") and crisis_type != "Type3_Mixed":
        items = [
            i for i in items
            if not (str(i.get("action") or "").upper() == "BUY"
                    and i.get("ticker") == "QLD")
        ]
        items.insert(0, {
            "action": "BUY", "ticker": "QLD", "weapon": "QLD",
            "funding_fraction": float((golden_signal or {}).get("qld_inject", 0.5)),
            "funding_pool": "SGOV",
            "rule_id": "CRISIS_GOLDEN",
            "reason": "위기 알파 골든 시그널 — SGOV 통합 풀 50%를 QLD에 즉시 투하",
        })

    return items
