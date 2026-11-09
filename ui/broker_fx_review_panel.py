"""Explicit read-only display of verified, projected broker FX history."""
import re

from broker_fx_review import CONTRACT, DATE_BASES
from ui.broker_review_panel import _display_number
from ui.broker_rollforward_panel import iso_day as _iso_day, project_rollforward, render_rollforward


_PROVIDERS = {"meritz": "메리츠", "toss": "토스"}
_STATUS = {"COMPLETE": "조회 완료", "PARTIAL": "일부 확인", "FAILED": "확인 실패"}
_DIRECTION = {
    "FOREIGN_BUY": "외화 매수",
    "FOREIGN_SELL": "외화 매도",
    "CANCELLATION": "환전 취소",
    "EXCHANGE_IN": "환전 입금",
    "EXCHANGE_OUT": "환전 출금",
}
_STATE = {
    "BROKER_REPORTED_EXCHANGE": "증권사 환전 내역",
    "PROCESSING_UNCONFIRMED": "처리 결과 미확인",
    "CANCELLATION_REVIEW": "취소 확인 필요",
    "UNPAIRED_CURRENCY_LEG": "통화별 행 · 연결 미확인",
}
_DATE_BASIS = {"BROKER_TRANSACTION_DATE": "증권사 거래일", "KST_SETTLEMENT_DATE": "한국시간 결제일"}
_ISSUE = {
    "MISSING_SOURCE": "저장 근거 없음",
    "COVERAGE_GAP": "미확인 구간",
    "OVERLAPPING_WINDOWS": "조회 구간 중복",
    "SOURCE_PARTIAL": "일부 페이지 확인",
    "SOURCE_FAILED": "조회 실패",
    "INVALID_SOURCE": "근거 검증 실패",
}


def _date_window(window):
    first, last = _iso_day(window["from_date"]), _iso_day(window["to_date"])
    if first > last:
        raise ValueError()
    return first, last


def _row_count(value):
    if type(value) is not int or value < 0:
        raise ValueError()
    return value


def _project_coverage(coverage, requested_start, requested_end):
    captions, ranges = [], []
    for provider, name in _PROVIDERS.items():
        info = coverage[provider]
        if (info["date_basis"] != DATE_BASES[provider]
                or not all(isinstance(info[key], list) for key in ("windows", "gaps", "issues"))):
            raise ValueError()
        basis = _DATE_BASIS[info["date_basis"]]
        captions.append(f"{name} · {_STATUS[info['status']]} · {_row_count(info['row_count']):,}행 · {basis}")
        issues = " · ".join(dict.fromkeys(_ISSUE.get(code, "추가 검토 필요") for code in info["issues"]))
        if issues:
            captions.append(f"{name} · {issues}")
        for key in ("windows", "gaps"):
            for window in info[key]:
                start, end = _date_window(window)
                if not requested_start <= start <= end <= requested_end:
                    raise ValueError()
                status = _STATUS[window["status"]] if key == "windows" else "미확인 구간"
                rows = f"{_row_count(window['row_count']):,}" if key == "windows" else "—"
                ranges.append({"증권사": name, "날짜 기준": basis, "시작일": start, "종료일": end,
                               "조회 상태": status, "관측 행": rows})
    return captions, ranges


def _project_row(row, requested_start, requested_end):
    provider, day, currency = row["provider"], _iso_day(row["day"]), row["currency"]
    if (not requested_start <= day <= requested_end
            or row["date_basis"] != DATE_BASES[provider]
            or not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency)):
        raise ValueError()
    amount_krw, amount_fx, rate = row["amount_krw"], row["amount_fx"], row["applied_rate"]
    if provider == "toss":
        if (currency not in ("KRW", "USD") or row["direction"] not in ("EXCHANGE_IN", "EXCHANGE_OUT")
                or row["state"] not in ("UNPAIRED_CURRENCY_LEG", "CANCELLATION_REVIEW")
                or (currency == "USD" and amount_krw is not None)
                or (currency == "KRW" and (amount_fx is not None or rate is not None))):
            raise ValueError()
    return {
        "증권사": _PROVIDERS[provider],
        "날짜": day,
        "날짜 기준": _DATE_BASIS[row["date_basis"]],
        "방향": _DIRECTION[row["direction"]],
        "통화": currency,
        "원화 금액": "—" if provider == "toss" and currency == "USD" else _display_number(amount_krw),
        "외화 금액": "—" if provider == "toss" and currency == "KRW" else _display_number(amount_fx),
        "적용환율": "—" if provider == "toss" and currency == "KRW" else _display_number(rate),
        "검토 상태": _STATE[row["state"]],
    }


def _project(result):
    if (not isinstance(result, dict) or result.get("contract") != CONTRACT
            or result.get("canonical_write") is not False
            or result.get("financial_import_allowed") is not False
            or not isinstance(result.get("rows"), list)):
        raise ValueError()
    start, end = _date_window(result)
    status = result["status"]
    captions, ranges = _project_coverage(result["coverage"], start, end)
    return {
        "scope": f"{start} ~ {end} · {_STATUS[status]}",
        "incomplete": status != "COMPLETE",
        "coverage_captions": captions,
        "coverage_ranges": ranges,
        "rollforward": project_rollforward(result.get("rollforward"), baseline_end=end, only_fx=True),
        "rows": [_project_row(row, start, end) for row in result["rows"]],
    }


def render_broker_fx_review_panel(*, load_review, key_prefix="broker_fx_review"):
    import streamlit as st

    with st.expander("증권사 환전 내역 검토", expanded=False):
        st.caption("이미 보관한 메리츠·토스 환전 내역과 날짜별 조회 범위를 확인합니다.")
        cache_key = key_prefix + "_cached"
        if st.button("저장한 환전 내역 보기", key=key_prefix + "_load"):
            st.session_state.pop(cache_key, None)
            try:
                st.session_state[cache_key] = _project(load_review())
            except Exception:
                st.error("저장한 환전 근거를 확인하지 못해 이전 결과를 지웠습니다.")
                return

        review = st.session_state.get(cache_key)
        if review is None:
            st.info("버튼을 누르면 보관한 결과를 읽습니다.")
            return

        st.write(review["scope"])
        render_rollforward(st, review["rollforward"])
        st.caption("조회 완료는 요청한 날짜 구간의 페이지를 모두 확인했다는 뜻입니다.")
        for caption in review["coverage_captions"]:
            st.caption(caption)
        if review["incomplete"]:
            st.warning("조회 범위 중 확인이 필요한 구간이 있습니다.")
        if review["coverage_ranges"]:
            st.dataframe(review["coverage_ranges"], hide_index=True, width="stretch")
        if review["rows"]:
            st.dataframe(review["rows"], hide_index=True, width="stretch")
        else:
            st.info("이 조회에서 확인된 환전 행이 없습니다.")
        st.caption("토스는 원화와 외화 행을 따로 표시합니다. 적용환율은 달러 행에서 확인할 수 있습니다. "
                   "표시는 소수점 두 자리입니다.")
