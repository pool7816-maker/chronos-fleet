"""adaptive_growth_v2 딥바이 고정 탄약 스냅샷 계약.

최초 승인 시점의 CASH_EQUIV와 같은 canonical plan 안에서 승인된 방어자산
매도 순대금만 40/30/30의 고정 분모가 된다. 사용 가능 원장 현금은 CASH_EQUIV 안에 이미
포함되므로 별도 항목으로 다시 더하지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Mapping
from zoneinfo import ZoneInfo

from config import ADAPTIVE_GROWTH_POLICY
from numeric_utils import finite_or_none


TRANCHES = {
    "SCOUT": 0.40,
    "MAIN1": 0.30,
    "MAIN2": 0.30,
}


def _canonical_json(value: Mapping) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    )


def snapshot_hash(snapshot: Mapping) -> str:
    immutable_keys = (
        "schema_version", "cycle_id", "policy_version", "status", "as_of_date",
        "portfolio_revision", "cash_reconciliation_date", "cash_equiv_usd",
        "defensive_sale_net_usd", "initial_ammo_usd",
        "settled_cash_added_separately", "source_plan_id", "source_plan_hash",
        "evidence", "approved_at", "tranche_fractions",
    )
    payload = {key: snapshot.get(key) for key in immutable_keys}
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def is_valid_portfolio_revision(value: object) -> bool:
    """탄약 분모를 결속할 수 있는 권위 포트폴리오 revision인지 판정한다."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def build_ammo_snapshot(
    *,
    cash_equiv_usd: float,
    defensive_sale_net_usd: float = 0.0,
    as_of_date: str,
    portfolio_revision: int | None = None,
    cash_reconciliation_date: str | None = None,
    source_plan_id: str | None = None,
    source_plan_hash: str | None = None,
    evidence: Mapping | None = None,
    cycle_id: str | None = None,
    approved_at: str | None = None,
) -> dict:
    """사용자 승인용 불변 초기 탄약 스냅샷을 만든다."""
    cash = finite_or_none(cash_equiv_usd)
    sale = finite_or_none(defensive_sale_net_usd)
    if cash is None or cash < 0:
        raise ValueError("cash_equiv_usd must be a non-negative finite number")
    if sale is None or sale < 0:
        raise ValueError("defensive_sale_net_usd must be a non-negative finite number")
    plan_id = str(source_plan_id or "").strip() or None
    plan_hash = str(source_plan_hash or "").strip() or None
    if sale > 0 and (not plan_id or not plan_hash):
        raise ValueError(
            "defensive sale proceeds require source_plan_id and source_plan_hash"
        )
    if bool(plan_id) != bool(plan_hash):
        raise ValueError("source_plan_id and source_plan_hash must be provided together")
    if not str(as_of_date or "").strip():
        raise ValueError("as_of_date is required")
    if not is_valid_portfolio_revision(portfolio_revision):
        raise ValueError("portfolio_revision must be a non-negative integer")
    approved = approved_at or datetime.now(
        ZoneInfo("Asia/Seoul")
    ).isoformat(timespec="seconds")
    snapshot = {
        "schema_version": "deep_buy_ammo_snapshot.v1",
        "cycle_id": cycle_id or f"ammo_{uuid.uuid4().hex[:20]}",
        "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
        "status": "ACTIVE",
        "as_of_date": str(as_of_date),
        "portfolio_revision": portfolio_revision,
        "cash_reconciliation_date": (
            str(cash_reconciliation_date) if cash_reconciliation_date else None
        ),
        "cash_equiv_usd": round(float(cash), 2),
        "defensive_sale_net_usd": round(float(sale), 2),
        "initial_ammo_usd": round(float(cash) + float(sale), 2),
        "settled_cash_added_separately": False,
        "source_plan_id": plan_id,
        "source_plan_hash": plan_hash,
        "evidence": dict(evidence or {}),
        "approved_at": approved,
        "tranche_fractions": dict(TRANCHES),
    }
    snapshot["snapshot_hash"] = snapshot_hash(snapshot)
    return snapshot


def verify_ammo_snapshot(snapshot: Mapping | None) -> dict:
    raw = dict(snapshot or {})
    required = (
        "cycle_id", "policy_version", "status", "as_of_date",
        "portfolio_revision",
        "cash_equiv_usd", "defensive_sale_net_usd", "initial_ammo_usd",
        "snapshot_hash", "approved_at",
    )
    missing = [key for key in required if raw.get(key) in (None, "")]
    reasons = []
    if missing:
        reasons.append("missing:" + ",".join(missing))
    if raw.get("policy_version") != ADAPTIVE_GROWTH_POLICY["policy_version"]:
        reasons.append("policy_version_mismatch")
    if raw.get("status") != "ACTIVE":
        reasons.append("cycle_not_active")
    revision = raw.get("portfolio_revision")
    if revision is not None and not is_valid_portfolio_revision(revision):
        reasons.append("invalid_portfolio_revision")
    cash = finite_or_none(raw.get("cash_equiv_usd"))
    sale = finite_or_none(raw.get("defensive_sale_net_usd"))
    initial = finite_or_none(raw.get("initial_ammo_usd"))
    if None in {cash, sale, initial}:
        reasons.append("invalid_amount")
    elif abs(float(initial) - float(cash) - float(sale)) > 0.011:
        reasons.append("initial_ammo_component_mismatch")
    expected = snapshot_hash(raw) if not missing else None
    if expected and raw.get("snapshot_hash") != expected:
        reasons.append("snapshot_hash_mismatch")
    return {
        "valid": not reasons,
        "status": "VERIFIED" if not reasons else "INVALID",
        "reasons": reasons,
        "expected_hash": expected,
    }


def tranche_budget(snapshot: Mapping, tranche: str) -> float:
    verification = verify_ammo_snapshot(snapshot)
    if not verification["valid"]:
        raise ValueError("invalid deep-buy ammo snapshot: " + ",".join(
            verification["reasons"]
        ))
    key = str(tranche or "").upper()
    if key not in TRANCHES:
        raise ValueError(f"unsupported deep-buy tranche: {key}")
    return round(float(snapshot["initial_ammo_usd"]) * TRANCHES[key], 2)
