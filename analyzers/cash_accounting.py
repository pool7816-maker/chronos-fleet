"""브로커 현금 대사 뒤 하류 정책 회계를 네트워크 없이 즉시 맞춘다."""

from __future__ import annotations

from copy import deepcopy

from analyzers.cash_reconciliation import evaluate_cash_reconciliation
from analyzers.policy_adapter import (
    assess_structure_readiness,
    cash_equiv_values,
    portfolio_weights_on_total,
)
from analyzers.strategy_transition import build_structure_transition_plan
from database import (
    db_session,
    get_connection,
    load_authoritative_portfolio_snapshot,
    load_cash_ledger_evidence,
    load_latest_strategy_cash_reconciliation,
    load_latest_strategy_policy_snapshot,
    persist_strategy_shadow,
    satellite_theme_map,
    kst_today,
)
from numeric_utils import finite_or_none


def _latest_fx(as_of_date: str | None) -> float | None:
    with get_connection() as con:
        if as_of_date:
            row = con.execute("""
                SELECT value FROM market_indicators
                WHERE keyword='USD/KRW' AND value IS NOT NULL AND date<=?
                ORDER BY date DESC LIMIT 1
            """, (as_of_date,)).fetchone()
        else:
            row = con.execute("""
                SELECT value FROM market_indicators
                WHERE keyword='USD/KRW' AND value IS NOT NULL AND date<=?
                ORDER BY date DESC LIMIT 1
            """, (kst_today().isoformat(),)).fetchone()
    fx = finite_or_none(row[0]) if row else None
    return float(fx) if fx is not None and fx > 0 else None


def build_cash_accounting_for_market_values(
    market_values: dict[str, float],
    *,
    portfolio_date: str | None,
    reconciliation: dict | None = None,
    evidence: dict | None = None,
) -> dict:
    """Compute one cash-inclusive denominator for supplied security values.

    The snapshot publisher uses this before regime evaluation, while live
    policy/Advisor readers use it with the already-published market values.
    Optional evidence lets historical or in-transaction callers provide a
    ledger balance bounded to ``portfolio_date`` and avoid look-ahead.
    """
    if reconciliation is None:
        reconciliation = load_latest_strategy_cash_reconciliation()
    if evidence is None:
        evidence = load_cash_ledger_evidence()
    status = evaluate_cash_reconciliation(
        reconciliation,
        portfolio_date=portfolio_date,
        ledger_cash_usd=evidence.get("ledger_cash_usd"),
        latest_cash_event=evidence.get("latest_cash_event"),
    )
    fx = _latest_fx(portfolio_date)
    cash_usd = (
        float(reconciliation["cash_usd"])
        if status.get("accounting_ready") else float(evidence.get("ledger_cash_usd") or 0.0)
    )
    cash_krw = (
        float(reconciliation.get("cash_krw") or 0.0)
        if status.get("accounting_ready") else 0.0
    )
    settled = (
        float(reconciliation["settled_cash_available_usd"])
        if status.get("settlement_ready") else None
    )
    if cash_krw > 0 and fx is None:
        status = {
            **status,
            "ready": False,
            "accounting_ready": False,
            "settlement_ready": False,
            "status": "BLOCKED_FX",
            "label": "원화 환산 차단",
            "reason": "KRW 현금이 있지만 같은 기준일 이하의 유효한 환율이 없습니다.",
        }
    cash_equiv = cash_equiv_values(
        market_values,
        cash_usd=cash_usd,
        cash_krw=cash_krw,
        usd_krw=fx,
        settled_cash_available_usd=settled,
    )
    accounting = portfolio_weights_on_total(
        market_values,
        cash_usd=cash_usd,
        cash_krw=cash_krw,
        usd_krw=fx,
    )
    total = finite_or_none(accounting.get("total_value_usd"))
    cash_equiv_value = finite_or_none(cash_equiv.get("cash_equiv_value_usd"))
    cash_equiv_pct = (
        float(cash_equiv_value) / float(total) * 100.0
        if cash_equiv_value is not None and total is not None and total > 0 else None
    )
    return {
        "reconciliation": reconciliation,
        "evidence": evidence,
        "status": status,
        "market_values_usd": market_values,
        "usd_krw": fx,
        "cash_equiv": cash_equiv,
        "accounting": accounting,
        "cash_equiv_weight_pct": cash_equiv_pct,
    }


def build_live_cash_accounting_view() -> dict:
    """현재 브로커·원장·권위 보유를 한 분모로 계산한 읽기 모델."""
    auth = load_authoritative_portfolio_snapshot()
    market_values = {
        str(row.get("ticker")).upper(): float(row["market_value_usd"])
        for row in (auth.get("daily_rows") or [])
        if row.get("ticker") and finite_or_none(row.get("market_value_usd")) is not None
    }
    view = build_cash_accounting_for_market_values(
        market_values, portfolio_date=auth.get("date"))
    view["portfolio"] = auth
    return view


def overlay_cash_on_policy_snapshot(
    snapshot: dict,
    view: dict | None = None,
    *,
    user_constraints: dict | None = None,
) -> dict:
    """저장된 정책의 시장 상태는 유지하고 현금 회계·비중·전환안만 최신화한다."""
    snapshot = deepcopy(snapshot)
    view = view or build_live_cash_accounting_view()
    accounting = view["accounting"]
    cash_equiv = view["cash_equiv"]
    status = view["status"]
    auth = view["portfolio"]
    total = finite_or_none(accounting.get("total_value_usd"))
    cash_equiv_weight = view.get("cash_equiv_weight_pct")
    cap = finite_or_none((snapshot.get("qld_effective_cap") or {}).get("cap"))
    readiness = assess_structure_readiness(
        accounting.get("weights_pct") or {},
        snapshot.get("market_state"),
        cash_equiv_weight_pct=cash_equiv_weight,
        holdings_reconciled=bool(
            auth.get("found") and not auth.get("dirty") and auth.get("integrity_ok")),
        cash_reconciled=bool(status.get("accounting_ready")),
        settlement_reconciled=bool(
            status.get("settlement_ready")
            and cash_equiv.get("settlement_status") == "VERIFIED"),
        qld_effective_cap=cap,
        accounting_valid=bool(accounting.get("valid") and cash_equiv.get("valid")),
        satellite_theme_by_ticker=satellite_theme_map(),
    )
    snapshot["portfolio_accounting"] = {
        "valid": bool(accounting.get("valid") and cash_equiv.get("valid")),
        "total_value_usd": total,
        "weights_pct": accounting.get("weights_pct") or {},
        "market_values_usd": view.get("market_values_usd") or {},
        "settled_cash_available_usd": cash_equiv.get("settled_cash_available_usd"),
        "sgov_value_usd": cash_equiv.get("sgov_value_usd"),
        "cash_value_usd": cash_equiv.get("cash_value_usd"),
        "cash_equiv_value_usd": cash_equiv.get("cash_equiv_value_usd"),
        "cash_reconciliation": status,
        "portfolio_asof": (view.get("portfolio") or {}).get("date"),
        "portfolio_revision": (view.get("portfolio") or {}).get("source_revision"),
    }
    snapshot["portfolio_authority"] = {
        "found": bool(auth.get("found")),
        "dirty": bool(auth.get("dirty")),
        "integrity_ok": bool(auth.get("integrity_ok")),
        "date": auth.get("date"),
        "source_revision": auth.get("source_revision"),
    }
    snapshot["structure_readiness"] = readiness
    if user_constraints is None:
        from analyzers.user_constraints import load_effective_user_constraints

        user_constraints = load_effective_user_constraints()
    snapshot["transition_plan"] = build_structure_transition_plan(
        snapshot, user_constraints=user_constraints)
    return snapshot


def _validate_policy_projection_authority(con, snapshot: dict, policy_date: str) -> dict:
    """투영 write lock 안에서 읽기 시점 포트폴리오 revision을 다시 검증한다."""
    accounting = snapshot.get("portfolio_accounting") or {}
    authority = snapshot.get("portfolio_authority") or {}
    expected_revision = accounting.get("portfolio_revision")
    if (
        not authority.get("found")
        or authority.get("dirty")
        or not authority.get("integrity_ok")
    ):
        return {
            "updated": 0,
            "status": "BLOCKED_PORTFOLIO_AUTHORITY",
            "date": policy_date,
        }
    if isinstance(expected_revision, bool) or not isinstance(expected_revision, int):
        return {
            "updated": 0,
            "status": "BLOCKED_PORTFOLIO_REVISION",
            "date": policy_date,
            "reason": "MISSING_EXPECTED_REVISION",
        }
    meta = con.execute(
        "SELECT dirty_since, source_revision FROM portfolio_snapshot_meta "
        "WHERE date=? AND published_at IS NOT NULL LIMIT 1",
        (policy_date,),
    ).fetchone()
    revision_row = con.execute(
        "SELECT rev FROM trades_revision WHERE id=1"
    ).fetchone()
    current_revision = (
        int(revision_row[0]) if revision_row and revision_row[0] is not None else 0
    )
    if not meta or meta[0] is not None or meta[1] is None:
        return {
            "updated": 0,
            "status": "BLOCKED_PORTFOLIO_AUTHORITY",
            "date": policy_date,
            "reason": "MISSING_OR_DIRTY_PUBLISHED_SNAPSHOT",
        }
    published_revision = int(meta[1])
    if (
        published_revision != expected_revision
        or current_revision != expected_revision
    ):
        return {
            "updated": 0,
            "status": "BLOCKED_PORTFOLIO_REVISION",
            "date": policy_date,
            "expected_revision": expected_revision,
            "published_revision": published_revision,
            "current_revision": current_revision,
        }
    return {"updated": 0, "status": "OK", "date": policy_date}


def refresh_latest_strategy_portfolio_policy() -> dict:
    """명시적 원장 변경 뒤 최신 정책의 현금·비중·전환안을 즉시 갱신한다."""
    snapshot = load_latest_strategy_policy_snapshot()
    if not snapshot:
        return {"updated": False, "reason": "NO_POLICY_SNAPSHOT"}
    snapshot = overlay_cash_on_policy_snapshot(snapshot)
    from analyzers.portfolio_policy_view import apply_policy_fields_to_daily_state

    accounting = snapshot.get("portfolio_accounting") or {}
    policy_date = str(snapshot.get("as_of_date") or "")[:10]
    portfolio_date = str(accounting.get("portfolio_asof") or "")[:10]
    if not policy_date or policy_date != portfolio_date:
        return {
            "updated": False,
            "reason": "POLICY_PORTFOLIO_DATE_MISMATCH",
            "policy_date": policy_date or None,
            "portfolio_date": portfolio_date or None,
        }
    with db_session(write=True) as con:
        projection = _validate_policy_projection_authority(
            con, snapshot, policy_date)
        if projection.get("status") == "OK":
            projection = apply_policy_fields_to_daily_state(
                snapshot, target_date=policy_date, con=con)
            if projection.get("status") == "OK":
                persist_strategy_shadow(snapshot, con=con)
    if projection.get("status") != "OK":
        return {
            "updated": False,
            "reason": str(projection.get("status") or "POLICY_PROJECTION_FAILED"),
            "projection": projection,
        }
    status = accounting.get("cash_reconciliation") or {}
    readiness = snapshot.get("structure_readiness") or {}
    return {
        "updated": True,
        "reason": "POLICY_PORTFOLIO_REFRESHED",
        "cash_equiv_value_usd": accounting.get("cash_equiv_value_usd"),
        "cash_equiv_weight_pct": readiness.get("cash_equiv_weight_pct"),
        "cash_status": status.get("status"),
    }


def refresh_latest_strategy_cash_policy() -> dict:
    """구 호출자 호환 별칭. 실제로는 전체 포트폴리오 회계를 갱신한다."""
    return refresh_latest_strategy_portfolio_policy()
