"""Explicit-click review of a saved broker history and ledger comparison."""
import re

from broker_history_reconciliation import (
    CONTRACT, DIVIDEND_BASIS_LABELS, DIVIDEND_STATUS_LABELS, KIND_LABELS, STATE_LABELS,
)
from record_taxonomy import TRADE_ACTIONS
from ui.broker_fx_review_panel import _date_window, _project_coverage
from ui.broker_review_panel import _display_number
from ui.broker_rollforward_panel import iso_day, project_rollforward, render_rollforward, source_labels


_PROVIDERS = {"meritz": "메리츠", "toss": "토스"}
_DIVIDEND_DAYS = {"meritz": "거래일", "toss": "결제일(KST)", "ledger": "장부 입금일"}
_STATUS = {"COMPLETE": "자료 대조 완료", "PARTIAL": "일부 자료 확인", "FAILED": "자료 확인 실패"}
_KINDS = {"ALL": "전체 거래 유형", **KIND_LABELS}
_STATES = {"ALL": "전체 대조 상태", **STATE_LABELS}


def _known_code(value, pattern):
    if isinstance(value, str) and re.fullmatch(pattern, value):
        return value
    return "미확인"


def _project_row(row, *, ledger):
    state, kind = row["state"], row["kind"]
    dates = row["day_candidates"]
    if not isinstance(dates, list):
        raise ValueError()
    count = row["candidate_count"]
    if type(count) is not int or count < 0:
        raise ValueError()
    provider = "기존 장부" if ledger else _PROVIDERS.get(row["provider"], "증권사 미확인")
    source, date_basis, source_day = ("—", "—", "—") if ledger else source_labels(row, row["provider"])
    return kind, state, {
        "자료": provider,
        "원천 구분": source,
        "조회 날짜 기준": date_basis,
        "조회 기준일": source_day,
        "날짜 후보": " · ".join(iso_day(day) for day in dates) or "미확인",
        "거래 유형": KIND_LABELS[kind],
        "대조 상태": STATE_LABELS[state],
        "대응 후보": f"{count:,}" if state in ("POSSIBLE_MATCH", "AMBIGUOUS_MATCH") else "—",
        "종목": _known_code(row["ticker"], r"[A-Z0-9][A-Z0-9.\-]{0,23}"),
        "방향": TRADE_ACTIONS.get(row["action"], "—"),
        "수량": _display_number(row["quantity"]),
        "단가": _display_number(row["unit_price"]),
        "통화": _known_code(row["currency"], r"[A-Z]{3}"),
        "원천 금액": _display_number(row.get("amount")),
        "원천 정산액": _display_number(row.get("net_amount")),
        "별도 원화 금액": _display_number(row.get("amount_krw")),
        "원천 수수료": _display_number(row.get("commission")),
        "원천 세금": _display_number(row.get("tax")),
    }


def _project_dividend(row):
    provider, basis = row["provider"], row["basis"]
    count = row["candidate_count"]
    if type(count) is not int or count < 0:
        raise ValueError()
    return {
        "자료": "기존 장부" if provider == "ledger" else _PROVIDERS.get(provider, "증권사 미확인"),
        "일자 기준": _DIVIDEND_DAYS.get(provider, "미확인"),
        "기준일": iso_day(row["day"]) if row["day"] else "미확인",
        "종목": _known_code(row["ticker"], r"[A-Z0-9][A-Z0-9.^\-]{0,23}"),
        "금액 기준": DIVIDEND_BASIS_LABELS[basis] if basis else "미확인",
        "통화": _known_code(row["currency"], r"[A-Z]{3}"),
        "증권사 금액": _display_number(row["broker_amount"]),
        "기존 원장 USD 순입금": _display_number(row["ledger_amount"]),
        "같은 종목·날짜 원장 후보": "—" if provider == "ledger" else f"{count:,}",
        "검토 상태": DIVIDEND_STATUS_LABELS[row["status"]],
    }


def _project(review):
    if (not isinstance(review, dict) or review.get("contract") != CONTRACT
            or review.get("canonical_write") is not False
            or review.get("financial_import_allowed") is not False
            or review.get("completeness_certified") is not False):
        raise ValueError()
    source, ledger = review["source_rows"], review["ledger_rows"]
    if not isinstance(source, list) or not isinstance(ledger, list):
        raise ValueError()
    start, end = _date_window(review)
    coverage = review["coverage"]
    dividends = review.get("dividend_review")
    if dividends is not None and not isinstance(dividends, list):
        raise ValueError()
    captions, ranges = _project_coverage(coverage, start, end)
    status = review["status"]
    return {
        "scope": f"{start} ~ {end} · {_STATUS[status]}",
        "incomplete": status != "COMPLETE" or any(
            coverage[provider]["status"] != "COMPLETE" for provider in _PROVIDERS
        ),
        "coverage_captions": captions,
        "coverage_ranges": ranges,
        "rollforward": project_rollforward(review.get("rollforward"), baseline_end=end, only_fx=False),
        "source_count": len(source),
        "ledger_count": len(ledger),
        "dividends": None if dividends is None else [_project_dividend(row) for row in dividends],
        "rows": ([_project_row(row, ledger=False) for row in source]
                 + [_project_row(row, ledger=True) for row in ledger]),
    }


def render_broker_history_reconciliation_panel(*, load_review, key_prefix="broker_history_reconciliation"):
    import streamlit as st

    with st.expander("증권사 거래 내역과 장부 대조", expanded=False):
        st.caption("저장한 메리츠·토스 거래 자료를 기존 장부와 함께 검토합니다.")
        cache_key = key_prefix + "_cached"
        if st.button("저장한 거래와 장부 대조 보기", key=key_prefix + "_load"):
            st.session_state.pop(cache_key, None)
            try:
                st.session_state[cache_key] = _project(load_review())
            except Exception:
                st.error("저장한 대조 자료를 확인하지 못해 이전 결과를 지웠습니다.")
                return

        review = st.session_state.get(cache_key)
        if review is None:
            st.info("버튼을 누르면 저장한 대조 자료를 읽습니다.")
            return

        st.write(review["scope"])
        render_rollforward(st, review["rollforward"])
        for caption in review["coverage_captions"]:
            st.caption(caption)
        if review["incomplete"]:
            st.warning("조회 구간이나 일부 대조 자료를 확인해야 합니다.")
        if review["coverage_ranges"]:
            st.dataframe(review["coverage_ranges"], hide_index=True, width="stretch")
        st.caption(f"증권사 관측 {review['source_count']:,}행 · 기존 장부 {review['ledger_count']:,}행")
        first, second = st.columns(2)
        kind = first.selectbox("거래 유형", tuple(_KINDS), format_func=_KINDS.__getitem__,
                               key=key_prefix + "_kind")
        state = second.selectbox("대조 상태", tuple(_STATES), format_func=_STATES.__getitem__,
                                 key=key_prefix + "_state")
        rows = [view for row_kind, row_state, view in review["rows"]
                if (kind == "ALL" or row_kind == kind) and (state == "ALL" or row_state == state)]
        if rows:
            st.caption(f"현재 표시 {len(rows):,}행")
            st.dataframe(rows, hide_index=True, width="stretch")
        else:
            st.info("선택한 조건에 표시할 대조 행이 없습니다.")
        st.caption("날짜 후보에는 주문·체결·결제일 등이 포함될 수 있습니다. "
                   "가능 일치와 모호한 행은 검토 대상으로 남습니다. 숫자는 소수점 두 자리로 표시합니다.")
        dividends = review["dividends"]
        if dividends is not None and st.checkbox("배당 입금 대조표 보기", key=key_prefix + "_dividend_review"):
            st.caption("증권사 기준일과 장부 입금일이 같은 종목을 비교합니다. 토스는 보고 USD 순액을 비교하며 "
                       "메리츠 외화 관측액은 통화와 순액 기준을 별도로 확인해야 합니다.")
            if dividends:
                st.dataframe(dividends, hide_index=True, width="stretch")
            else:
                st.info("이 범위에서 확인한 배당 관측과 원장 배당이 없습니다.")
