"""Render the same current account view across the Streamlit pages."""

from datetime import datetime
from decimal import Decimal

from broker_collection_plan import KST


_PROVIDERS = {"meritz": "메리츠", "toss": "토스"}
_CASH_LABELS = {
    "MERITZ_BALANCE": "외화 잔고",
    "MERITZ_ESTIMATED_BALANCE": "예상 외화 잔고",
    "TOSS_BUYING_POWER": "주문 가능 금액",
}
_MARKS = {"USD": "$", "KRW": "₩"}


def load_current_view():
    from broker_current_portfolio import load_current_portfolio

    try:
        return load_current_portfolio()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        return {"status": "UNAVAILABLE", "last_run_at": None, "accounts": {},
                "positions": None, "valuation_by_currency": {}, "cash": [],
                "reported_cash_by_currency": {}, "reported_value_by_currency": {}}


def display_policy_snapshot(policy, allocation):
    """Build band inputs from the same reported USD account observations."""
    return {
        **policy,
        "portfolio_accounting": {"valid": allocation is not None, **(allocation or {})},
        "structure_readiness": {
            "cash_equiv_weight_pct": allocation["cash_equiv_weight_pct"] if allocation else None,
        },
    }


def _stamp(value):
    if not value:
        return "미확인"
    return datetime.fromisoformat(value).astimezone(KST).strftime("%m-%d %H:%M KST")


def _number(value):
    if value is None:
        return "—"
    amount = Decimal(value)
    if 0 < abs(amount) < Decimal("0.005"):
        return "<0.01" if amount > 0 else ">-0.01"
    return f"{amount:,.2f}"


def _money(value, currency):
    if value is None:
        return "—"
    mark = _MARKS.get(currency)
    return f"{mark}{_number(value)}" if mark else f"{_number(value)} {currency}"


def render_current_summary(st, view):
    st.subheader("증권사 현재 자산")
    st.caption(f"메리츠·토스 자동 수집 · 마지막 확인 {_stamp(view['last_run_at'])}")
    if view["positions"] is None:
        st.warning("두 계좌의 같은 회차 자료가 확인되면 합계를 표시합니다. 확인된 계좌는 아래에서 볼 수 있습니다.")
    securities = view["valuation_by_currency"]
    reported = view["reported_value_by_currency"]
    usd, equity, count = st.columns(3)
    usd.metric("USD 자산·현금 조회 합계", _money(reported.get("USD"), "USD"))
    equity.metric("USD 보유증권 평가액", _money(securities.get("USD"), "USD"))
    count.metric("합산 보유 종목", "—" if view["positions"] is None else f"{len(view['positions']):,}개")
    others = [f"{currency} {_money(amount, currency)}" for currency, amount in reported.items()
              if currency != "USD"]
    if others:
        st.caption("기타 통화 자산·현금 조회 합계 · " + " · ".join(others))
    st.caption("조회 합계는 증권 평가액과 확인된 잔고·주문 가능 금액을 통화별로 더한 값입니다.")


def render_current_cash(st, view, *, details=True):
    st.markdown("**증권사 현금 현황**")
    rows = view["cash"]
    totals = view["reported_cash_by_currency"]
    if totals:
        for column, currency in zip(st.columns(len(totals)), totals):
            column.metric(f"{currency} 현금 조회 합계", _money(totals[currency], currency))
    headline = [row for row in rows if row["basis"] != "MERITZ_ESTIMATED_BALANCE"]
    if headline:
        for column, row in zip(st.columns(min(4, len(headline))), headline):
            column.metric(
                f"{_PROVIDERS[row['provider']]} {_CASH_LABELS[row['basis']]} {row['currency']}",
                _money(row["amount"], row["currency"]),
            )
    if rows and details:
        st.dataframe([{
            "증권사": _PROVIDERS[row["provider"]], "현금 항목": _CASH_LABELS[row["basis"]],
            "통화": row["currency"], "금액": _number(row["amount"]),
            "관측 시각": _stamp(row["observed_at"]),
        } for row in rows], hide_index=True, width="stretch")
    elif not rows:
        st.info("최신 증권사 현금 자료를 확인할 수 없습니다.")
    st.caption("외화 잔고와 주문 가능 금액은 증권사별 기준입니다. 결제 예수금·RP·미결제는 별도 근거가 필요합니다.")


def _position_row(row):
    return {
        "종목": row["symbol"], "시장": row.get("market") or "—", "통화": row["currency"],
        "수량": _number(row["quantity"]), "증권사 가격": _number(row.get("price")),
        "평가액": _number(row.get("market_value")), "매입금액": _number(row.get("cost")),
        "손익": _number(row.get("profit_loss")),
    }


def render_current_positions(st, view):
    positions = view["positions"]
    if positions:
        st.dataframe([{
            **_position_row(row),
            "계좌": " · ".join(_PROVIDERS[provider] for provider in row["providers"]),
        } for row in positions], hide_index=True, width="stretch")
    elif positions is not None:
        st.info("두 증권사의 확인된 보유 종목이 없습니다.")
    for provider, label in _PROVIDERS.items():
        account = view["accounts"].get(provider) or {}
        holdings = account.get("holdings") or {}
        rows = holdings.get("rows")
        with st.expander(f"{label} 계좌 보유 상세 · {_stamp(holdings.get('observed_at'))}", expanded=positions is None):
            if rows is None:
                st.info("최신 보유 자료를 확인할 수 없습니다.")
            elif rows:
                st.dataframe([{
                    **_position_row(row), "평균 매입가": _number(row.get("average_price")),
                    "매도 가능 수량": _number(row.get("sellable_quantity")),
                } for row in rows], hide_index=True, width="stretch")
            else:
                st.info("확인된 보유 종목이 없습니다.")
