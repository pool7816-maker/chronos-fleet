# ══════════════════════════════════════════════════════════════════════
# analyzers/portfolio_state.py
#
# 크로노스 함대 — Phase 10-B 일별 함대 상태 자동 스냅샷
#
# 목적:
#   매일 09:00 KST collect_all 실행 시점에 trades 테이블 기반으로
#   현재 보유 포트폴리오 상태를 portfolio_daily_state 테이블에 일괄 INSERT.
#   거래가 없는 날도 매일 가격 변동에 따른 평가금액/MDD 자동 추적.
#
# 데이터 흐름:
#   1) trades GROUP BY ticker → net_qty + avg_buy (USD)
#   2) portfolio_etf 또는 yfinance 에서 current_price (USD)
#   3) 최신 adaptive 정책 스냅샷 → 임시 target_weight
#      (수집 후 현금 포함 정책 회계로 한 번 더 정확히 투영)
#   4) portfolio_etf 252일 시계열 → peak_price + MDD
#   5) 일변화율 → 전일 portfolio_etf.price 대비 ret
#   6) save_portfolio_daily_state UPSERT
#
# 사용:
#   from analyzers.portfolio_state import auto_snapshot_portfolio_state
#   auto_snapshot_portfolio_state(today)
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations
from datetime import date, timedelta
from typing import Mapping, Optional

from numeric_utils import finite_or_none  # N1: 읽기 경계 NaN/inf 차단
from database import (
    get_connection, save_portfolio_daily_state,
)
from config import PORTFOLIO_TICKERS


def _get_trades_aggregated(con, as_of_date: str | None = None) -> tuple[list[tuple], list]:
    """
    trades 테이블 → ticker 별 (net_qty, avg_buy_price) **FIFO** 집계
    (Phase B: position_ledger 단일 진실 — 단순평균/청산미초기화 버그 정정). CASH 제외.

    Returns:
        ([(ticker, net_qty, avg_cost_usd), ...], errors)  (보유 수량>0 만 / over_sell 등)
    """
    from analyzers.position_ledger import build_positions
    from analyzers.position_checkpoint import load_checkpoints   # P2 보유 보정
    rows = con.execute(
        "SELECT rowid, date, action, ticker, quantity, price FROM trades").fetchall()
    trades = [{"id": r[0], "date": r[1], "action": r[2], "ticker": r[3],
               "quantity": r[4], "price": r[5]} for r in rows]
    from broker_native_costs import enrich
    trades = enrich(con, trades)
    res = build_positions(trades, as_of_date=as_of_date, checkpoints=load_checkpoints(con))
    held = [(tk, p.quantity, p.avg_cost_usd)
            for tk, p in res.positions.items() if p.quantity > 1e-9]
    return held, res.errors


def _get_current_prices(con, target_date: str) -> tuple[dict, dict]:
    """portfolio_etf 에서 target_date 종가 + 실제 종가일(price_asof).

    Returns (prices, asof): asof = COALESCE(price_asof, date) — 구행(NULL asof)은
    행 날짜로 폴백(차트 정합). E-2 staleness 판정에 사용.
    """
    rows = con.execute(
        "SELECT ticker, price, COALESCE(price_asof, date) FROM portfolio_etf "
        "WHERE date = ?", (target_date,),
    ).fetchall()
    prices = {r[0]: r[1] for r in rows if r[1] is not None}
    asof = {r[0]: r[2] for r in rows if r[1] is not None}

    # target_date 데이터 없으면 가장 최근 사용(이 경우 asof 가 과거 → staleness 가 적발)
    if not prices:
        rows = con.execute(
            "SELECT ticker, price, COALESCE(price_asof, date) FROM portfolio_etf "
            "WHERE date = (SELECT MAX(date) FROM portfolio_etf WHERE date <= ?)",
            (target_date,),
        ).fetchall()
        prices = {r[0]: r[1] for r in rows if r[1] is not None}
        asof = {r[0]: r[2] for r in rows if r[1] is not None}
    return prices, asof


def _cash_ledger_evidence_as_of(con, target_date: str) -> dict:
    cash_row = con.execute("""
        SELECT SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END)
        FROM trades WHERE ticker='CASH' AND date<=?
    """, (target_date,)).fetchone()
    last_cash = con.execute("""
        SELECT date, created_at FROM trades
        WHERE ticker='CASH' AND date<=?
          AND COALESCE(leg_type, '') NOT IN
              ('RECONCILIATION', 'RECONCILIATION_EXTERNAL')
        ORDER BY created_at DESC, rowid DESC LIMIT 1
    """, (target_date,)).fetchone()
    return {
        "ledger_cash_usd": float((cash_row or [0.0])[0] or 0.0),
        "latest_cash_event": (
            {"date": last_cash[0], "created_at": last_cash[1]}
            if last_cash else None
        ),
    }


def _get_yfinance_price(ticker: str) -> tuple[Optional[float], Optional[str]]:
    """위성 ticker 현재가 + 실제 종가일. H: 공용 safe_last_close 로 통일
    (dropna + nan 가드). Returns (price, asof) — 실패 시 (None, None)."""
    from analyzers.ai_context import safe_last_close
    return safe_last_close(ticker, period="5d")


def _bdays_between(d0: str | None, d1: str | None) -> int | None:
    """d0~d1 사이 영업일 수(주말 제외 근사). 파싱 실패 시 None. E-2 staleness 용."""
    if not d0 or not d1:
        return None
    try:
        a = date.fromisoformat(str(d0)[:10])
        b = date.fromisoformat(str(d1)[:10])
    except ValueError:
        return None
    if a > b:
        return None
    if b == a:
        return 0
    # R7 (2026-07-08): 휴장일 제외 — 공휴일 낀 주 price_asof stale 오탐 방지
    try:
        from config import US_MARKET_HOLIDAYS as _hol
    except Exception:
        _hol = set()
    n, cur = 0, a
    while cur < b:
        cur += timedelta(days=1)
        if cur.weekday() < 5 and cur.isoformat() not in _hol:
            n += 1
    return n


def _get_prev_price(con, ticker: str, target_date: str) -> Optional[float]:
    """target_date 직전 영업일 portfolio_etf.price (일변화율 계산용)."""
    r = con.execute(
        "SELECT price FROM portfolio_etf WHERE ticker = ? AND date < ? "
        "ORDER BY date DESC LIMIT 1",
        (ticker, target_date),
    ).fetchone()
    return finite_or_none(r[0]) if (r and r[0]) else None   # N1: 비유한 강등


def _get_peak_252d(con, ticker: str, target_date: str) -> Optional[float]:
    """target_date 기준 직전 252영업일 고점가."""
    r = con.execute("""
        SELECT MAX(price) FROM portfolio_etf
        WHERE ticker = ? AND date <= ? AND date >= date(?, '-365 days')
    """, (ticker, target_date, target_date)).fetchone()
    return finite_or_none(r[0]) if (r and r[0]) else None   # N1: 비유한 강등


def auto_snapshot_portfolio_state(
    target_date: str | None = None,
    verbose: bool = True,
    *,
    allow_network: bool = True,
    price_overrides: Mapping[str, tuple[float, str | None]] | None = None,
    source: str = "collect_all",
) -> dict:
    """
    오늘(또는 target_date) 함대 상태 자동 스냅샷 → portfolio_daily_state UPSERT.

    Returns:
        {"saved": int, "status": str, "tickers": list[str],
         "total_value_usd": float, "n_satellite": int}
        status ∈ complete(빈 포트=complete·saved0 포함) / partial / failed /
                trade_revision_changed  — S1 수집 상태 계약(빈 정상 vs 실패 구별).

    ``allow_network=False``는 사용자가 거래를 저장한 직후의 명시적 동기화 경로다.
    직전 권위 스냅샷 가격과 실제 체결가만 사용하며 외부 조회를 하지 않는다. 전체
    원장을 매번 다시 계산하므로 같은 거래를 두 번 반영하지 않는다.
    """
    target_date = target_date or date.today().isoformat()
    from database import validate_kst_iso_date

    try:
        target_date = validate_kst_iso_date(
            target_date, field_name="portfolio snapshot date")
    except ValueError as exc:
        return {
            "saved": 0, "status": "failed", "tickers": [],
            "total_value_usd": 0, "n_satellite": 0, "error": str(exc),
        }

    if verbose:
        print(f"\n[Phase10B] {target_date} portfolio_daily_state 자동 스냅샷")

    con = get_connection()
    try:
        # E-2: 계산 시작 시점 trades revision (발행 트랜잭션에서 CAS 비교 — 계산 중
        # 거래 변경 시 stale 스냅샷이 dirty 를 해제하지 못하게 발행 거부).
        from database import get_trade_revision
        rev0 = get_trade_revision(con)

        # ── 1) trades 집계 ──
        trades_agg, fifo_errors = _get_trades_aggregated(con, as_of_date=target_date)
        # S3 승인형 over_sell: 명시 승인(ledger_exception)된 과거 보정 orphan SELL 만
        # 비치명(클램핑 → 닫힌 종목 0주). **미승인/신규 over_sell 은 partial 차단**
        # (오늘 입력한 오타성 초과매도 방지). invalid_action 등은 항상 치명.
        from database import get_approved_oversell_trade_ids
        _approved = get_approved_oversell_trade_ids()
        oversell = [e for e in fifo_errors if e.get("reason") == "over_sell"]
        _unapproved = [e for e in oversell if e.get("trade_id") not in _approved]
        fatal_errors = [e for e in fifo_errors if e.get("reason") != "over_sell"] + _unapproved
        if oversell and verbose:
            print(f"  ⚠️ over_sell {len(oversell)}건 (승인 {len(oversell)-len(_unapproved)} / "
                  f"미승인 {len(_unapproved)}) — 미승인은 partial 차단. 세금 tax_available=False")
        if fatal_errors:
            from database import record_snapshot_attempt
            record_snapshot_attempt(target_date, "partial",
                                    error=f"FIFO 치명 오류: {fatal_errors}",
                                    source=source)
            if verbose:
                print(f"  ⚠️ FIFO 치명 오류 {fatal_errors} → partial(발행 보류·기존 보존)")
            return {"saved": 0, "status": "failed", "tickers": [],
                    "total_value_usd": 0, "n_satellite": 0}
        # 보유수량 0 초과만 (CASH 제외)
        held = [(t, nq, ab) for (t, nq, ab) in trades_agg
                if nq is not None and nq > 0 and t != "CASH"]
        if not held:
            # 전량 매도(보유 0)도 **정상 상태** → 빈 complete 스냅샷 발행해 dirty 해제.
            # (조기 return 시 dirty 영구 잔존 + MAX(date) 과거 보유 오인 — 권위 불변식 ①)
            from analyzers.cash_accounting import build_cash_accounting_for_market_values
            from database import publish_portfolio_snapshot

            cash_evidence = _cash_ledger_evidence_as_of(con, target_date)
            cash_view = build_cash_accounting_for_market_values(
                {}, portfolio_date=target_date, evidence=cash_evidence)
            accounting = cash_view.get("accounting") or {}
            cash_total = (
                float(accounting["total_value_usd"])
                if accounting.get("valid") else 0.0
            )
            # 증권·현금이 모두 0인 실제 빈 포트만 NON_POSITIVE_TOTAL_VALUE를
            # 정상 complete로 허용한다. 양수 현금 증거가 있는데 FX/값 오류로
            # 회계가 무효인 경우 빈 포트로 위장해 현금을 숨기지 않는다.
            reconciliation = cash_view.get("reconciliation") or {}
            cash_equiv = cash_view.get("cash_equiv") or {}
            has_cash_evidence = bool(
                abs(float(cash_evidence.get("ledger_cash_usd") or 0.0)) > 1e-9
                or finite_or_none(reconciliation.get("cash_usd")) not in (None, 0.0)
                or finite_or_none(reconciliation.get("cash_krw")) not in (None, 0.0)
                or finite_or_none(cash_equiv.get("cash_equiv_value_usd")) not in (None, 0.0)
            )
            if not accounting.get("valid") and has_cash_evidence:
                from database import record_snapshot_attempt

                record_snapshot_attempt(
                    target_date, "partial",
                    error=(
                        "보유 자산 없이 현금 회계 무효 — 빈 포트 발행 거부: "
                        f"{accounting.get('issues') or ['INVALID_CASH_ACCOUNTING']}"
                    ),
                    source=source,
                )
                return {
                    "saved": 0, "status": "partial", "tickers": [],
                    "total_value_usd": 0, "n_satellite": 0,
                }
            pub = publish_portfolio_snapshot(target_date, [], [], source=source,
                                             source_revision=rev0, expected_revision=rev0)
            if verbose:
                print(f"  ⚠️ 보유 자산 없음(전량 매도/거래없음) — 빈 권위 스냅샷 발행(dirty 해제)")
            return {"saved": 0, "status": pub.get("status", "failed"), "tickers": [],
                    "total_value_usd": cash_total, "n_satellite": 0}

        # ── 2) portfolio_etf 가격 + 위성 yfinance fallback ──
        prices, price_asof_map = _get_current_prices(con, target_date)
        for raw_ticker, raw_value in (price_overrides or {}).items():
            ticker = str(raw_ticker or "").strip().upper()
            try:
                override_price, override_asof = raw_value
                override_price = float(override_price)
            except (TypeError, ValueError):
                continue
            override_asof = str(override_asof)[:10] if override_asof else target_date
            if (ticker and override_price > 0
                    and _bdays_between(override_asof, target_date) is not None):
                prices[ticker] = override_price
                price_asof_map[ticker] = override_asof
        port_tickers_set = {p["ticker"] for p in PORTFOLIO_TICKERS}
        from strategy_registry import (
            destination_strategic_tickers,
            production_weight_map_pct,
        )
        strategic_tickers = destination_strategic_tickers()
        target_map = dict(production_weight_map_pct())
        # 당일 regime 저장 전 단계이므로 가장 최근 adaptive 상태 밴드를 우선 사용한다.
        # 수집 뒤 apply_policy_fields_to_daily_state가 당일 상태·현금 분모로 교정한다.
        try:
            import json
            from config import ADAPTIVE_GROWTH_POLICY

            policy_row = con.execute(
                """
                SELECT policy_json FROM strategy_policy_snapshot
                WHERE policy_version=? AND as_of_date<=?
                ORDER BY as_of_date DESC LIMIT 1
                """,
                (ADAPTIVE_GROWTH_POLICY["policy_version"], target_date),
            ).fetchone()
            policy = json.loads(policy_row[0]) if policy_row and policy_row[0] else {}
            for ticker, band in (policy.get("bands") or {}).items():
                if ticker != "CASH_EQUIV" and finite_or_none(band.get("target")) is not None:
                    target_map[str(ticker).upper()] = float(band["target"]) * 100.0
        except (TypeError, ValueError):
            pass

        # 위성 (config 미존재) ticker 가격 yfinance 조회
        # + portfolio_etf 에 가격 저장 → 다음날 전일가 확보 (daily_ret 계산용).
        #   티커 비의존: 어떤 위성을 새로 사도 자동 적재됨 (1회 수정으로 영구).
        #   ⚠️ 위성은 'config 코어 아님' 으로 판정 — _get_current_prices 의
        #      MAX(date) 폴백이 위성 전일가를 현재가로 잘못 채워도, 항상 그날
        #      yfinance 로 새로 받아 덮어쓴다 (daily_ret 0 고정 버그 방지).
        for t, _, _ in held:
            if t not in port_tickers_set and allow_network:
                yp, yp_asof = _get_yfinance_price(t)
                if yp is not None:
                    if _bdays_between(yp_asof, target_date) is None:
                        if verbose:
                            print(
                                f"  ⚠️ {t} 가격 관측일 거부 "
                                f"(asof {yp_asof}, target {target_date})")
                        continue
                    prices[t] = yp
                    price_asof_map[t] = yp_asof    # E-2: 실제 종가일
                    try:
                        con.execute(
                            "INSERT INTO portfolio_etf(date, ticker, price, price_asof) "
                            "VALUES(?,?,?,?) "
                            "ON CONFLICT(date, ticker) DO UPDATE SET "
                            "price=excluded.price, price_asof=excluded.price_asof",
                            (target_date, t, round(yp, 4), yp_asof),
                        )
                        con.commit()   # finally: con.close() 전 커밋 (롤백 방지)
                    except Exception as _pe:
                        if verbose:
                            print(f"  ⚠️ {t} portfolio_etf 저장 실패: {_pe}")
                    if verbose:
                        print(f"  [위성] {t} yfinance: ${yp:.2f} (asof {yp_asof})")

        # E-2 staleness 사전 판정: 가격 None/nan 또는 asof 가 기준일 대비 임계 초과 →
        # 발행 제외(partial). 1·2차 루프가 같은 bad_set 을 써 비중 정합 유지.
        from config import PRICE_STALE_MAX_BDAYS
        bad_set, asof_used = set(), []
        for ticker, _nq, _ab in held:
            cp = finite_or_none(prices.get(ticker))    # S2: None/NaN/inf 통합
            if cp is None or cp <= 0:                   # S2: 0·음수도 차단
                bad_set.add(ticker)
                continue
            a = price_asof_map.get(ticker)
            if a is not None:
                age = _bdays_between(a, target_date)
                if age is None or age > PRICE_STALE_MAX_BDAYS:
                    bad_set.add(ticker)
                    if verbose:
                        reason = "미래/형식 오류" if age is None else f"> {PRICE_STALE_MAX_BDAYS}영업일"
                        print(f"  ⚠️ {ticker} 가격 stale (asof {a}, {reason}) — partial")
                    continue
            if a is not None:
                asof_used.append(a)
        min_asof = min(asof_used) if asof_used else None

        # ── 3) 행별 계산 ──
        rows = []
        security_value = 0.0
        market_values = {}
        # 1차: 평가금액 합계 산출 (bad_set = 미확보/nan/stale → 제외)
        for ticker, net_qty, avg_buy in held:
            if ticker in bad_set:
                continue
            mv = net_qty * prices[ticker]
            market_values[ticker] = mv
            security_value += mv

        if security_value <= 0:
            # 보유는 있으나 가격 전량 미확보 → 청산 아님. partial 기록(기존 스냅샷 보존).
            from database import record_snapshot_attempt
            record_snapshot_attempt(target_date, "partial",
                                    missing_tickers=[t for t, _, _ in held],
                                    error="총 평가금액 0 — 가격 전량 미확보",
                                    source=source)
            if verbose:
                print(f"  ⚠️ 총 평가금액 0 — 가격 전량 미확보 → partial(기존 스냅샷 보존)")
            return {"saved": 0, "status": "partial", "tickers": [],
                    "total_value_usd": 0, "n_satellite": 0}

        # 방법론 §2.3: 레짐이 소비하기 전 최초 권위 발행부터 증권+현금의 같은
        # 총자산 분모를 쓴다. target_date 이후 CASH 행은 역사 계산에 섞지 않는다.
        cash_evidence = _cash_ledger_evidence_as_of(con, target_date)
        from analyzers.cash_accounting import build_cash_accounting_for_market_values

        cash_view = build_cash_accounting_for_market_values(
            market_values,
            portfolio_date=target_date,
            evidence=cash_evidence,
        )
        accounting = cash_view.get("accounting") or {}
        if not accounting.get("valid"):
            from database import record_snapshot_attempt

            issues = accounting.get("issues") or ["INVALID_CASH_ACCOUNTING"]
            record_snapshot_attempt(
                target_date, "partial",
                error=f"현금 포함 총자산 분모 오류: {issues}", source=source)
            return {
                "saved": 0, "status": "partial", "tickers": [],
                "total_value_usd": 0, "n_satellite": 0,
                "accounting_status": (cash_view.get("status") or {}).get("status"),
            }
        total_value = float(accounting["total_value_usd"])
        weights_pct = {
            str(ticker).upper(): float(value)
            for ticker, value in (accounting.get("weights_pct") or {}).items()
        }

        # 2차: 비중·MDD·일변화 등 부수 계산. bad_set(미확보/nan/stale)은 partial 대상.
        n_sat = 0
        missing = sorted(bad_set)
        for ticker, net_qty, avg_buy in held:
            if ticker in bad_set:
                continue
            cp = prices[ticker]
            mv = net_qty * cp
            weight = weights_pct[ticker]

            target = finite_or_none(target_map.get(ticker))
            is_sat = 1 if ticker not in strategic_tickers else 0
            if is_sat:
                n_sat += 1

            pnl_pct = ((cp - avg_buy) / avg_buy * 100) if avg_buy else None
            pnl_usd = (cp - avg_buy) * net_qty if avg_buy else None
            drift = weight - target if target is not None else None

            prev_p = _get_prev_price(con, ticker, target_date)
            daily_ret = ((cp - prev_p) / prev_p * 100) if prev_p else None

            peak_252 = _get_peak_252d(con, ticker, target_date)
            mdd = ((cp - peak_252) / peak_252 * 100) if peak_252 else None

            rows.append({
                "ticker": ticker,
                "shares": round(net_qty, 6),
                "avg_cost_usd": round(avg_buy, 4) if avg_buy else None,
                "current_price": round(cp, 4),
                "market_value_usd": round(mv, 2),
                "weight_pct": round(weight, 4),
                "target_weight_pct": round(target, 2) if target is not None else None,
                "drift_pct": round(drift, 4) if drift is not None else None,
                "pnl_pct": round(pnl_pct, 4) if pnl_pct is not None else None,
                "pnl_usd": round(pnl_usd, 2) if pnl_usd is not None else None,
                "daily_ret_pct": round(daily_ret, 4) if daily_ret is not None else None,
                "peak_price_252d": round(peak_252, 4) if peak_252 else None,
                "mdd_from_peak": round(mdd, 4) if mdd is not None else None,
                "is_satellite": is_sat,
                "source": "auto",
            })
    finally:
        con.close()

    # ── 4) 권위 발행 (Phase A) — complete 만 덮고, partial 은 기존 정상 스냅샷 보존 ──
    holding_rows = [{"ticker": r["ticker"], "weight_pct": r["weight_pct"],
                     "amount_krw": 0, "memo": "auto (collect_all 역산)"}
                    for r in rows]
    if missing:
        # 일부 가격 미확보 → partial: 09시 정상 데이터를 15시 부분실패가 훼손하지 않도록
        # 발행하지 않고 시도만 기록 (record_snapshot_attempt).
        from database import record_snapshot_attempt
        record_snapshot_attempt(target_date, "partial",
                                missing_tickers=missing, source=source)
        saved = 0
        status = "partial"
        if verbose:
            print(f"  ⚠️ partial — 가격 미확보 {missing} → 발행 보류(기존 스냅샷 보존)")
    else:
        # complete: daily_state + holdings + meta 를 한 트랜잭션 원자 발행.
        # E-2: CAS(expected_revision=rev0) — 계산 중 거래 변경 시 발행 거부(partial).
        from database import publish_portfolio_snapshot
        pub = publish_portfolio_snapshot(target_date, rows, holding_rows,
                                          source=source,
                                          source_revision=rev0, price_asof=min_asof,
                                          expected_revision=rev0)
        saved = pub.get("row_count", 0)
        status = pub.get("status", "failed")   # complete / trade_revision_changed / failed
        if verbose and status == "trade_revision_changed":
            print(f"  ⚠️ 발행 거부 — 계산 중 거래 변경 → partial(기존 스냅샷 보존)")

    if verbose:
        print(f"  ✅ {saved}/{len(held)}자산 스냅샷 — "
              f"총 평가 ${total_value:,.0f} / 위성 {n_sat}건")
        for r in sorted(rows, key=lambda x: -x["weight_pct"])[:5]:
            target_text = (
                f", 목표 {r['target_weight_pct']:>4.1f}%, 괴리 {r['drift_pct']:+.2f}%"
                if r["target_weight_pct"] is not None and r["drift_pct"] is not None
                else ", 개별 목표 없음"
            )
            print(f"    {r['ticker']:5s} {r['weight_pct']:5.2f}% "
                  f"(손익 {(r['pnl_pct'] or 0):+.2f}%{target_text})")

    return {
        "saved": saved,
        "status": status,
        "tickers": [r["ticker"] for r in rows],
        "total_value_usd": round(total_value, 2),
        "n_satellite": n_sat,
    }


def refresh_portfolio_after_ledger_change(
    changed_date: str | None = None,
    *,
    executed_prices: Mapping[str, tuple[float, str | None]] | None = None,
) -> dict:
    """명시적 거래·현금·보유 보정 뒤 현재 포트폴리오를 즉시 재발행한다.

    거래 원장을 기준으로 수량을 처음부터 재생하고, 직전 권위 스냅샷의 검증된 가격과
    이번 실제 체결가만 사용한다. 네트워크는 호출하지 않는다. 계산 중 다른 거래가
    들어오면 ``trades_revision`` CAS가 발행을 거부해 오래된 결과가 dirty를 지우지
    못한다. 파생 스냅샷 재발행이 실패해도 원 거래는 보존되며 다음 정기 수집이 복구한다.
    """
    from database import load_authoritative_portfolio_snapshot

    auth = load_authoritative_portfolio_snapshot()
    candidates = [date.today().isoformat()]
    if auth.get("date"):
        candidates.append(str(auth["date"])[:10])
    if changed_date:
        candidates.append(str(changed_date)[:10])
    target_date = max(candidates)

    price_seeds: dict[str, tuple[float, str | None]] = {}
    prior_asof = auth.get("price_asof") or auth.get("date")
    for row in auth.get("daily_rows") or []:
        ticker = str(row.get("ticker") or "").strip().upper()
        price = finite_or_none(row.get("current_price"))
        if ticker and price is not None and price > 0:
            price_seeds[ticker] = (float(price), str(prior_asof)[:10])

    for raw_ticker, raw_value in (executed_prices or {}).items():
        ticker = str(raw_ticker or "").strip().upper()
        try:
            trade_price, trade_asof = raw_value
            trade_price = float(trade_price)
        except (TypeError, ValueError):
            continue
        if ticker and trade_price > 0:
            price_seeds[ticker] = (
                trade_price, str(trade_asof or changed_date or target_date)[:10])

    result = auto_snapshot_portfolio_state(
        target_date,
        verbose=False,
        allow_network=False,
        price_overrides=price_seeds,
        source="trade_ledger_sync",
    )
    return {
        **result,
        "trigger_date": str(changed_date or "")[:10] or None,
        "network_used": False,
        "price_seed_count": len(price_seeds),
    }


# ──────────────────────────────────────────────────────────────────────
# 단독 실행 테스트
# ──────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    res = auto_snapshot_portfolio_state(verbose=True)
    print("\n[result]", res)
