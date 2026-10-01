"""현재 생산 정책 기준 포트폴리오 읽기 모델과 일별 스냅샷 투영.

``portfolio_daily_state``의 가격·손익 이력은 보존하되, 전략 목표와 괴리는
``adaptive_growth_v2`` 정책 스냅샷에서만 가져온다. QQQM 목표는 위성이 이미
차지한 성장 버킷 비중을 차감한 잔여 목표이며, 위성에는 목표비중을 만들지 않는다.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from numeric_utils import finite_or_none
from strategy_registry import destination_strategic_tickers


def _policy_rows(snapshot: Mapping | None) -> list[dict]:
    from analyzers.operations_console import asset_band_rows

    return asset_band_rows(snapshot)


def build_portfolio_policy_evidence(
    daily_rows: Sequence[Mapping] | None = None,
    *,
    policy_snapshot: Mapping | None = None,
) -> dict:
    """AI·화면이 공유하는 현행 정책 포트폴리오 근거를 만든다.

    저장된 일별 ``target_weight_pct``/``drift_pct``는 역사 호환 필드이므로 읽지
    않는다. 최신 현금 회계 오버레이가 실패하면 과거 목표로 폴백하지 않고 차단한다.
    """
    try:
        if daily_rows is None:
            from database import get_latest_portfolio_state

            daily_rows = get_latest_portfolio_state()
        if policy_snapshot is None:
            from database import load_latest_strategy_policy_snapshot

            policy_snapshot = load_latest_strategy_policy_snapshot()
        if not policy_snapshot:
            return {"status": "BLOCKED_POLICY_SNAPSHOT", "reason": "정책 스냅샷 없음"}

        from analyzers.cash_accounting import overlay_cash_on_policy_snapshot

        snapshot = overlay_cash_on_policy_snapshot(dict(policy_snapshot))
    except Exception as exc:
        return {
            "status": "BLOCKED_POLICY_ACCOUNTING",
            "reason": f"{type(exc).__name__}: {exc}",
        }

    return project_portfolio_policy_evidence(daily_rows, snapshot)


def project_portfolio_policy_evidence(daily_rows: Sequence[Mapping], snapshot: Mapping) -> dict:
    """이미 같은 읽기 트랜잭션에서 확보한 입력만 투영한다. DB/네트워크 조회 없음."""
    accounting = snapshot.get("portfolio_accounting") or {}
    authority = snapshot.get("portfolio_authority") or {}
    if authority and (
        not authority.get("found")
        or authority.get("dirty")
        or not authority.get("integrity_ok")
    ):
        return {
            "status": "BLOCKED_PORTFOLIO_AUTHORITY",
            "reason": (
                "권위 포트폴리오가 없거나 거래 변경 후 dirty/행 정합 오류 상태"
            ),
            "portfolio_authority": authority,
        }
    if not accounting.get("valid"):
        return {
            "status": "BLOCKED_POLICY_ACCOUNTING",
            "reason": "현금 포함 포트폴리오 분모가 유효하지 않음",
        }
    weights = {
        str(ticker).upper(): float(value)
        for ticker, value in (accounting.get("weights_pct") or {}).items()
        if finite_or_none(value) is not None
    }
    band_rows = _policy_rows(snapshot)
    band_by_ticker = {str(row["ticker"]).upper(): row for row in band_rows}
    daily_by_ticker = {
        str(row.get("ticker") or "").upper(): dict(row)
        for row in (daily_rows or []) if row.get("ticker")
    }
    strategic = destination_strategic_tickers()

    holdings = []
    for ticker, weight in sorted(weights.items(), key=lambda item: -item[1]):
        daily = daily_by_ticker.get(ticker) or {}
        band = band_by_ticker.get(ticker)
        holdings.append({
            "ticker": ticker,
            "current_pct": weight,
            "is_satellite": ticker not in strategic,
            "target_pct": (
                finite_or_none(band.get("target_pct")) if band and ticker != "QQQM"
                else None
            ),
            "pnl_pct": finite_or_none(daily.get("pnl_pct")),
            "pnl_usd": finite_or_none(daily.get("pnl_usd")),
            "mdd_from_peak": finite_or_none(daily.get("mdd_from_peak")),
        })

    drift_rows = []
    for row in band_rows:
        current = finite_or_none(row.get("current_pct"))
        target = finite_or_none(row.get("target_pct"))
        if current is None or target is None:
            continue
        drift_rows.append({
            "ticker": str(row.get("display_label") or row.get("ticker")),
            "current_pct": float(current),
            "target_pct": float(target),
            "drift_pct": float(current) - float(target),
            "status": row.get("status"),
        })
    drift_rows.sort(key=lambda row: -abs(row["drift_pct"]))

    pnl_values = [
        float(value) for value in (
            finite_or_none(row.get("pnl_usd")) for row in (daily_rows or [])
        ) if value is not None
    ]
    return {
        "status": "OK",
        "policy_version": snapshot.get("policy_version"),
        "market_state": snapshot.get("market_state"),
        "as_of_date": snapshot.get("as_of_date"),
        "total_value_usd": finite_or_none(accounting.get("total_value_usd")),
        "cash_equiv_value_usd": finite_or_none(accounting.get("cash_equiv_value_usd")),
        "cash_value_usd": finite_or_none(accounting.get("cash_value_usd")),
        "sgov_value_usd": finite_or_none(accounting.get("sgov_value_usd")),
        "portfolio_authority": dict(authority),
        "portfolio_accounting": dict(accounting),
        "holdings": holdings,
        "drift_rows": drift_rows,
        "band_rows": band_rows,
        "total_pnl_usd": sum(pnl_values),
    }


def apply_policy_fields_to_daily_state(
    snapshot: Mapping,
    *,
    target_date: str | None = None,
    con=None,
) -> dict:
    """현재 정책·현금 포함 분모를 그날 일별 상태의 정책 필드에 투영한다.

    QQQM은 통합 성장 버킷 목표에서 위성 비중을 뺀 잔여 목표를 저장한다. 위성·
    SGOV처럼 개별 목표가 없는 행은 목표와 괴리를 NULL로 둔다.
    """
    accounting = snapshot.get("portfolio_accounting") or {}
    weights = {
        str(ticker).upper(): float(value)
        for ticker, value in (accounting.get("weights_pct") or {}).items()
        if finite_or_none(value) is not None
    }
    if not accounting.get("valid"):
        return {"updated": 0, "status": "BLOCKED_POLICY_ACCOUNTING"}
    policy_date = str(target_date or snapshot.get("as_of_date") or "")[:10]
    if not policy_date:
        return {"updated": 0, "status": "BLOCKED_POLICY_DATE"}

    band_rows = _policy_rows(snapshot)
    targets: dict[str, float] = {}
    for row in band_rows:
        ticker = str(row.get("ticker") or "").upper()
        target = finite_or_none(row.get("target_pct"))
        if ticker and target is not None and ticker not in {"QQQM", "CASH_EQUIV"}:
            targets[ticker] = float(target)
    qqqm_row = next((row for row in band_rows if row.get("ticker") == "QQQM"), None)
    readiness = snapshot.get("structure_readiness") or {}
    satellite_pct = float(finite_or_none(readiness.get("satellite_weight_pct")) or 0.0)
    if qqqm_row and finite_or_none(qqqm_row.get("target_pct")) is not None:
        targets["QQQM"] = max(0.0, float(qqqm_row["target_pct"]) - satellite_pct)

    from contextlib import nullcontext
    from database import db_session

    updated = 0
    session = nullcontext(con) if con is not None else db_session(write=True)
    with session as active_con:
        tickers = [
            str(row[0]).upper() for row in active_con.execute(
                "SELECT ticker FROM portfolio_daily_state WHERE date=?", (policy_date,)
            ).fetchall()
        ]
        holding_tickers = [
            str(row[0]).upper() for row in active_con.execute(
                "SELECT ticker FROM portfolio_holdings WHERE date=?", (policy_date,)
            ).fetchall()
        ]
        if set(tickers) != set(holding_tickers):
            return {
                "updated": 0,
                "status": "BLOCKED_SNAPSHOT_INTEGRITY",
                "date": policy_date,
            }
        if set(tickers) != set(weights):
            return {
                "updated": 0,
                "status": "BLOCKED_POLICY_ACCOUNTING",
                "date": policy_date,
                "missing_weights": sorted(set(tickers) - set(weights)),
                "unexpected_weights": sorted(set(weights) - set(tickers)),
            }
        missing_weights = sorted(
            ticker for ticker in tickers
            if finite_or_none(weights.get(ticker)) is None
        )
        if missing_weights:
            return {
                "updated": 0,
                "status": "BLOCKED_POLICY_ACCOUNTING",
                "date": policy_date,
                "missing_weights": missing_weights,
            }
        for ticker in tickers:
            current = finite_or_none(weights.get(ticker))
            target = finite_or_none(targets.get(ticker))
            current = round(float(current), 4) if current is not None else None
            target = round(float(target), 4) if target is not None else None
            drift = (
                round(float(current) - float(target), 4)
                if current is not None and target is not None else None
            )
            active_con.execute(
                """
                UPDATE portfolio_daily_state
                SET weight_pct=?, target_weight_pct=?, drift_pct=?
                WHERE date=? AND ticker=?
                """,
                (current, target, drift, policy_date, ticker),
            )
            active_con.execute(
                """
                UPDATE portfolio_holdings SET weight_pct=?
                WHERE date=? AND ticker=?
                """,
                (current, policy_date, ticker),
            )
            updated += 1
    return {"updated": updated, "status": "OK", "date": policy_date}
