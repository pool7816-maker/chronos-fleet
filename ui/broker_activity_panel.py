"""Primary account activity from the verified local broker publication."""
from datetime import date, datetime
from decimal import Decimal

from broker_collection_plan import KST
from broker_history_reconciliation import KIND_LABELS
from broker_rollforward_store import load_published
from broker_rollforward_views import load_fx_view, load_history_view
from broker_sync_review import _unfilled_order
from record_taxonomy import TRADE_ACTIONS
from ui.broker_review_panel import _display_number
from ui.broker_rollforward_panel import RESOURCE_LABELS, source_labels


_PROVIDERS = {"meritz": "메리츠", "toss": "토스"}
_KINDS = {"ALL": "전체", "TRADE": "매매·체결 관측", **{
    key: label for key, label in KIND_LABELS.items() if key not in {"EXECUTION", "TRADE"}
}}
_DIRECTIONS = {
    **TRADE_ACTIONS, "FOREIGN_BUY": "외화 매수", "FOREIGN_SELL": "외화 매도",
    "EXCHANGE_IN": "환전 입금", "EXCHANGE_OUT": "환전 출금", "CANCELLATION": "취소",
    "SOURCE_IN": "입금·입고 관측", "SOURCE_OUT": "출금·출고 관측",
}


def _history_row(row):
    provider, kind = row["provider"], row["kind"]
    current_order = row.get('resource') == 'toss.current_orders'
    source, basis, day = (('토스 진행·종료 주문 관측','주문일(KST)',row['source_day']) if current_order else source_labels(row, provider))
    return {
        "provider": provider, "day": day, "source": source, "basis": basis,
        "kind": 'ORDER' if current_order else "TRADE" if kind in {"TRADE", "ORDER", "EXECUTION"} else kind,
        "state": ("취소 관측" if row["cancellation"] else "증권사 보고")
                 + ((" · 진행 중 주문" if row.get('query_group')=='OPEN' else " · 종료 주문")
                    + " · 결제 별도" if current_order else " · 당일 관측·변경 가능" if row.get("provisional") else ""),
        "ticker": row["ticker"], "action": (row["action"] if row["action"] in ("BUY", "SELL") else
            {"IN":"SOURCE_IN", "OUT":"SOURCE_OUT"}.get(row.get("source_flow"), row["action"])),
        "currency": row["currency"], "quantity": row["quantity"], "price": row["unit_price"],
        "amount": row["amount"], "net": row.get("net_amount"), "krw": row.get("amount_krw"),
    }


def _fx_row(row):
    provider = row["provider"]
    state = {
        "BROKER_REPORTED_EXCHANGE": "증권사 보고 환전",
        "PROCESSING_UNCONFIRMED": "처리 상태 확인 필요",
        "CANCELLATION_REVIEW": "취소 관측",
        "UNPAIRED_CURRENCY_LEG": "통화별 환전 관측",
    }[row["state"]]
    return {
        "provider": provider, "day": row["day"], "source": RESOURCE_LABELS[f"{provider}.fx"],
        "basis": "증권사 거래일" if provider == "meritz" else "결제일(KST)",
        "kind": "FX", "state": state + (" · 당일 관측·변경 가능" if row.get("provisional") else ""),
        "ticker": None, "action": row["direction"],
        "currency": row["currency"], "quantity": None, "price": None,
        "amount": row["amount_fx"], "net": row["net_amount"], "krw": row["amount_krw"],
        "fx_rate": row["applied_rate"],
    }


def _build_activity(history, fx):
    metadata = history["rollforward"]
    if any(view["canonical_write"] is not False or view["financial_import_allowed"] is not False
           for view in (history, fx)):
        raise ValueError("BROKER_ACTIVITY_SOURCE")
    if (history["to_date"], metadata["collection_at"]) != (
            fx["to_date"], fx["rollforward"]["collection_at"]):
        raise ValueError("BROKER_ACTIVITY_PUBLICATION")
    rows = [
        _history_row(row) for row in history["source_rows"]
        if row["provider"] in _PROVIDERS and row["resource"] != "toss.closed_orders"
        and row["kind"] != "FX" and not _unfilled_order(row)
    ]
    rows.extend(_fx_row(row) for row in fx["rows"] if row["provider"] in _PROVIDERS)
    rows.sort(key=lambda row: row["day"], reverse=True)
    return {
        "rows": rows, "through": history["to_date"], "published_at": metadata["collection_at"],
        "current": metadata["status"] == fx["rollforward"]["status"] == "CURRENT",
    }


def load_broker_activity():
    """Use one protected generation for both history and currency activity."""
    config, generation, current = load_published()
    if generation is None:
        return None
    history = load_history_view(config, generation, current, load_ledger=lambda *_: ([], {}, []))
    activity = _build_activity(history, load_fx_view(config, generation, current))
    from broker_intraday import load as load_intraday
    try:
        intraday = load_intraday(symbols=generation["meritz_symbols"])
        import broker_collection_state as state
        from broker_service_storage import STATE_ROOT
        if state._hash(state._read_pointer(STATE_ROOT)) != generation["collection_pointer_sha256"]:
            raise ValueError("ACTIVITY_COLLECTION_CHANGED")
        extra = [_fx_row(row) if row["resource"].endswith(".fx") else _history_row(row)
                 for row in intraday["rows"] if row["resource"].endswith(".fx") or row["kind"] != "FX"]
        activity["rows"] = sorted([*activity["rows"], *extra], key=lambda row: row["day"], reverse=True)
        activity["intraday"] = {key: intraday[key] for key in ("day", "resources", "current")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        activity["intraday"] = {"current": False, "status": "UNAVAILABLE"}
    return activity


def _quantity(value):
    if value is None:
        return "—"
    text = format(Decimal(value), ",f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def select_activity(activity, query):
    """Bounded filters/pagination shared by the authenticated mobile reader."""
    import re
    if set(query) - {"provider", "kind", "from", "to", "page", "size"}:
        raise ValueError("ACTIVITY_QUERY")
    provider, kind = query.get("provider", "ALL"), query.get("kind", "ALL")
    if provider not in {"ALL", *_PROVIDERS} or kind not in _KINDS:
        raise ValueError("ACTIVITY_FILTER")
    start, end = query.get("from", date.min.isoformat()), query.get("to", date.max.isoformat())
    if (date.fromisoformat(start).isoformat() != start or date.fromisoformat(end).isoformat() != end or start > end):
        raise ValueError("ACTIVITY_DATE")
    numbers = [query.get("page", "1"), query.get("size", "30")]
    if any(not isinstance(n, str) or not re.fullmatch(r"[1-9][0-9]{0,5}", n) for n in numbers):
        raise ValueError("ACTIVITY_PAGE")
    page, size = map(int, numbers)
    if size > 100:
        raise ValueError("ACTIVITY_PAGE")
    rows = [r for r in activity["rows"] if provider in ("ALL", r["provider"])
            and kind in ("ALL", r["kind"]) and start <= r["day"] <= end]
    pages = max(1, (len(rows) + size - 1) // size)
    page = min(page, pages)
    return {"rows": [_display(r) for r in rows[(page-1)*size:page*size]], "matched_count": len(rows),
            "page": page, "pages": pages, "through": activity["through"],
            "published_at": activity["published_at"], "current": activity["current"],
            "intraday": activity.get("intraday"), "options": {
                "providers": [{"code": k, "label": v} for k, v in {"ALL": "전체", **_PROVIDERS}.items()],
                "kinds": [{"code": k, "label": v} for k, v in _KINDS.items()]}}


def _display(row):
    return {
        "기준일": row["day"], "증권사": _PROVIDERS[row["provider"]],
        "유형": _KINDS[row["kind"]], "종목": row["ticker"] or "—",
        "방향": _DIRECTIONS.get(row["action"], "—"), "수량": _quantity(row["quantity"]),
        "체결 단가": _display_number(row["price"]), "통화": row["currency"] or "미확인",
        "보고 금액": _display_number(row["amount"]), "보고 순액": _display_number(row["net"]),
        "보고 원화액": _display_number(row["krw"]), "환전 환율": _display_number(row.get("fx_rate")),
        "원천": row["source"], "일자 기준": row["basis"], "자료 상태": row["state"],
    }


def render_broker_activity_panel(st):
    st.subheader("📋 증권사 거래·현금 내역")
    from ui.broker_sync_status_panel import render as render_sync_status
    render_sync_status(st)
    st.caption("30초마다 발행된 증권사 내역을 다시 확인합니다.")
    try:
        activity = load_broker_activity()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        st.warning("보관된 증권사 거래 자료를 검증하지 못했습니다.")
        return
    if activity is None:
        st.info("검증을 마친 증권사 거래 자료가 아직 없습니다.")
        return
    published = datetime.fromisoformat(activity["published_at"]).astimezone(KST).strftime("%Y-%m-%d %H:%M")
    st.caption(f"{activity['through']}까지 조회 · 증권사 자료 갱신 {published} KST")
    intraday = activity.get("intraday", {})
    if intraday.get("current"):
        st.caption(f"{intraday['day']} 당일 내역도 포함합니다. 당일 관측은 이후 변경될 수 있습니다.")
    else:
        st.warning("당일 내역 전체를 확인하지 못했습니다. 전날까지의 검증 범위와 구분해서 보세요.")
    if not activity["current"]:
        st.warning("최신 수집이 완료되기 전까지 마지막으로 검증한 범위의 내역을 표시합니다.")
    provider_labels = {"ALL": "전체", **_PROVIDERS}
    first, second, third, fourth = st.columns(4)
    provider = first.selectbox("증권사", tuple(provider_labels), format_func=provider_labels.__getitem__,
                               key="broker_activity_provider")
    kind = second.selectbox("거래 유형", tuple(_KINDS), format_func=_KINDS.__getitem__,
                            key="broker_activity_kind")
    from_day = third.date_input("시작일", value=None, key="broker_activity_from")
    to_day = fourth.date_input("종료일", value=None, key="broker_activity_to")
    start = (from_day or date.min).isoformat()
    end = (to_day or date.max).isoformat()
    if start > end:
        st.warning("시작일을 종료일 이전으로 선택하세요.")
        return
    rows = [
        row for row in activity["rows"] if start <= row["day"] <= end
        and provider in ("ALL", row["provider"]) and kind in ("ALL", row["kind"])
    ]
    if not rows:
        st.info("선택한 범위에 증권사 조회 내역이 없습니다.")
        return
    page_size = 100
    pages = (len(rows) + page_size - 1) // page_size
    page = st.selectbox("페이지", range(1, pages + 1), key="broker_activity_page") if pages > 1 else 1
    selected = rows[(page - 1) * page_size:page * page_size]
    st.caption(f"증권사 관측 {len(rows):,}행 · {page}/{pages}페이지")
    st.dataframe([_display(row) for row in selected], hide_index=True, width="stretch")
    st.caption("주문·거래·결제일은 각 원천의 기준입니다. 환전은 증권사가 보고한 통화별 내역을 표시합니다.")
