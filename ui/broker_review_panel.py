"""Explicit-click broker evidence review. No I/O except its supplied callback."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from broker_review import CONTRACT, FRESHNESS_SECONDS, LABELS


def _display_number(value):
    if value is None:
        return "미확인"
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            return "미확인"
        rounded = number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if rounded == 0:
            rounded = Decimal("0.00")
        return f"{rounded:,.2f}"
    except (InvalidOperation, ValueError, TypeError):
        return "미확인"


def _account_names(accounts):
    groups = {}
    for account in accounts:
        groups.setdefault(account["provider"], set()).add(account["alias"])
    names = {}
    for provider, aliases in groups.items():
        label = LABELS.get(provider, "증권사 미확인")
        for index, alias in enumerate(sorted(aliases), 1):
            names[alias] = label if len(aliases) == 1 else f"{label}{index}"
    return names


def render_broker_review_panel(*, load_review, key_prefix="broker_review"):
    import streamlit as st

    with st.expander("증권사 자료와 장부 대조", expanded=False):
        st.caption("저장한 조회 자료와 현재 장부의 수량을 대조합니다. 계좌 원문·키는 표시하지 않으며 원장은 변경하지 않습니다.")
        cache_key = key_prefix + "_cached"
        if st.button("저장한 증권사 자료 대조", key=key_prefix + "_load"):
            st.session_state.pop(cache_key, None)
            try:
                review = load_review()
                if (not isinstance(review, dict) or review.get("contract") != CONTRACT
                        or review.get("financial_import_allowed") is not False
                        or review.get("db_writes") is not False
                        or any(not isinstance(review.get(name), list) for name in ("positions", "comparison", "coverage", "cash", "accounts"))):
                    raise ValueError()
                st.session_state[cache_key] = review
            except Exception:
                st.error("증권사 자료를 확인하지 못했습니다. 이전 대조 결과는 지웠습니다. 저장 자료와 조회 상태를 확인해 주세요.")
        review = st.session_state.get(cache_key)
        if review is None:
            st.info("버튼을 누르면 보관한 자료를 읽습니다. 이 화면에서는 증권사에 새로 접속하지 않습니다.")
            return
        account_names = _account_names(review["accounts"])
        def account_name(alias):
            return account_names.get(alias, "증권사 미확인")
        st.write(LABELS.get(review.get("status"), "자료 확인 필요"))
        st.caption(f"대조 시각: {review.get('observed_at', '미확인')} · 가장 오래된 관측: {review.get('oldest_source_at') or '미확인'}")
        try:
            oldest = datetime.fromisoformat(review["oldest_source_at"])
            stale = (datetime.now(timezone.utc) - oldest).total_seconds() > FRESHNESS_SECONDS
        except (TypeError, KeyError, ValueError):
            stale = True
        if stale:
            st.warning("15분 이상 지난 관측 자료이거나 시각이 미확인입니다. 현재 계좌 상태로 확정하지 마세요.")
        if review.get("ledger_error_count") is None:
            st.warning("과거 장부 오류 검증 상태가 미확인입니다.")
        elif review["ledger_error_count"]:
            st.warning(f"과거 장부 검토 항목 {review['ledger_error_count']}개를 보존합니다. 수량 대조는 과거 거래·비용·현금의 완전성을 인증하지 않습니다.")
        st.caption("표시는 소수점 두 자리이며, 수량 대조와 차이 판정은 원본 정밀도로 계산합니다.")
        st.markdown("**계좌별 관측 수량**")
        st.dataframe([{"증권사": account_name(row["alias"]), "종목": row["ticker"],
                       "수량": _display_number(row["quantity"]), "통화": row["currency"]} for row in review["positions"]],
                     hide_index=True, width="stretch")
        st.markdown("**합산 장부와 수량 차이**")
        st.dataframe([{"종목": row["ticker"], "장부 수량": _display_number(row["ledger_quantity"]), "증권사 합산 수량": _display_number(row["broker_quantity"]),
                       "차이": _display_number(row["delta"]), "상태": LABELS[row["state"]]} for row in review["comparison"]],
                     hide_index=True, width="stretch")
        st.caption("수량 표는 메리츠 USD 해외 보유와 토스 미국 USD 주식입니다. 메리츠의 시장 범위는 미인증이며, 여러 계좌·자료는 서로 다른 시각의 관측입니다.")
        excluded = sum(row["excluded_rows"] for row in review["accounts"])
        if excluded:
            st.warning(f"대조 범위 밖의 보유 자료 {excluded}행은 수량 표에서 제외했습니다. 전체 계좌 보유가 일치한다는 인증이 아닙니다.")
        st.markdown("**조회 범위와 누락**")
        st.dataframe([{"증권사": account_name(row["alias"]), "자료": LABELS.get(row["resource"], "기간 자료"), "상태": LABELS[row["status"]],
                       "행 수": row["row_count"], "조회 횟수": str(row["page_count"]) if row["page_count"] is not None else "미확인"} for row in review["coverage"]],
                     hide_index=True, width="stretch")
        periods = review.get("query_periods", [])
        if periods:
            st.markdown("**기간 조회의 요청 범위**")
            st.dataframe([{"증권사": account_name(row["alias"]), "자료": LABELS[row["resource"]],
                           "요청 시작일": row["from_date"], "요청 종료일": row["to_date"],
                           "일자 기준": LABELS[row["date_basis"]]} for row in periods], hide_index=True, width="stretch")
            st.caption("거래·주문의 일자 기준을 함께 확인해 주세요. 미래 종료일을 포함한 조회도 미래 금융 사실이 확정됐다는 뜻은 아닙니다.")
        else:
            st.caption("이 대조 결과의 조회 기간은 미확인입니다. 저장 자료 대조를 다시 눌러 최신 형식을 읽어 주세요.")
        if review.get("history", {}).get("provided"):
            st.caption(f"메리츠 기간 자료: {LABELS[review['history']['status']]} · {review['history']['row_count']}행. 체결·거래 재관측을 단순 합산하지 않습니다.")
        else:
            st.caption("메리츠 기간 거래 자료는 아직 연결되지 않았습니다.")
        st.markdown("**현금 관련 관측값**")
        st.dataframe([{"증권사": account_name(row["alias"]), "통화": row["currency"], "구분": LABELS[row["kind"]],
                       "금액": _display_number(row["amount"])} for row in review["cash"]], hide_index=True, width="stretch")
        st.info("위 금액을 결제된 현금으로 자동 사용하지 않습니다. 계좌별 결제 현금·미결제 내역은 별도 확인이 필요합니다.")
