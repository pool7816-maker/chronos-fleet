"""Shared display of verified daily evidence selected for the long review."""
from datetime import date, datetime

from broker_collection_plan import HISTORY_DATE_BASIS, KST
from broker_review import LABELS


RESOURCE_LABELS = {
    "meritz.transactions": "메리츠 거래",
    "meritz.overseas_orders": "메리츠 해외 주문",
    "meritz.fx": "메리츠 환전",
    "meritz.holdings": "메리츠 해외 보유",
    "meritz.cash": "메리츠 외화 잔고",
    "toss.transactions": "토스 정산 거래",
    "toss.closed_orders": "토스 종료 주문",
    "toss.fx": "토스 환전 통화별 관측",
    "toss.holdings": "토스 보유",
    "toss.cash": "토스 주문 가능 금액",
}
RESOURCE_DATE_BASIS = {**HISTORY_DATE_BASIS, "toss.closed_orders": "KST_ORDERED_AT"}
_MODES = {"CURRENT", "STALE", "BASELINE"}
_SOURCE_STATES = {
    "COMPLETE": LABELS["COMPLETE"], "PARTIAL": LABELS["PARTIAL"], "FAILED": LABELS["FAILED"],
    "NOT_COLLECTED": "정기 수집 범위 밖", "NOT_REQUESTED": LABELS["NOT_REQUESTED"],
}
_REASONS = {
    "CHAIN_LIMIT": "확인 가능한 수집 이력의 범위를 넘었습니다.",
    "NOT_PUBLISHED": "갱신 검증을 마친 정기 수집 자료가 아직 없습니다.",
    "PUBLICATION_STALE": "더 새로 보관된 수집 자료가 있어 현재 대조본의 갱신을 기다립니다.",
    "HISTORY_QUALITY": "일부 원천의 조회 범위 또는 최신 자료 상태를 확인해야 합니다.",
}
_CHANGE_DISPLAY_LIMIT = 250


def iso_day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError()
    return value


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError()
    return value


def _date_basis(resource, value):
    if RESOURCE_DATE_BASIS.get(resource) != value or value not in LABELS:
        raise ValueError()
    return LABELS[value]


def source_labels(row, provider):
    """Expose the verified query date separately from ledger match candidates."""
    resource = row.get("resource")
    if resource is None:
        return "—", "—", "—"
    if resource not in RESOURCE_DATE_BASIS or resource.split(".", 1)[0] != provider:
        raise ValueError()
    basis = RESOURCE_DATE_BASIS[resource]
    source_day = row.get("source_day")
    return RESOURCE_LABELS[resource], LABELS[basis], iso_day(source_day) if source_day is not None else "—"


def project_rollforward(metadata, *, baseline_end, only_fx):
    """Keep a display-only subset of publication metadata in the session cache."""
    if metadata is None:
        return {"status": "BASELINE", "baseline_through": baseline_end, "collection_at": None,
                "reason": "NOT_PUBLISHED", "sources": [], "changes": [], "change_count": 0,
                "changes_truncated": False, "incomplete_sources": False}
    if not isinstance(metadata, dict) or metadata.get("status") not in _MODES:
        raise ValueError()
    baseline_through = iso_day(metadata["baseline_through"])
    collection_at = metadata["collection_at"]
    if collection_at is not None:
        if not isinstance(collection_at, str) or len(collection_at) > 48:
            raise ValueError()
        stamp = datetime.fromisoformat(collection_at)
        if stamp.utcoffset() is None:
            raise ValueError()
        collection_at = stamp.astimezone(KST).strftime("%Y-%m-%d %H:%M KST")
    changes_truncated = metadata.get("changes_truncated", False)
    if (not isinstance(metadata["sources"], list) or not isinstance(metadata["changes"], list)
            or type(changes_truncated) is not bool):
        raise ValueError()

    sources, incomplete_sources = [], False
    for item in metadata["sources"]:
        resource = item["resource"]
        if resource.endswith(".fx") != only_fx:
            continue
        gap = item["gap_days"]
        covered = item["covered_through"]
        source_state = item["state"]
        incomplete_sources |= source_state in ("PARTIAL", "FAILED")
        sources.append({
            "자료": RESOURCE_LABELS[resource], "날짜 기준": _date_basis(resource, item["date_basis"]),
            "확인된 완료일": iso_day(covered) if covered is not None else "—",
            "최신 조회 상태": _SOURCE_STATES[source_state],
            "남은 일수": f"{_count(gap):,}" if gap is not None else "—",
        })

    changes = []
    for item in metadata["changes"]:
        resource = item["resource"]
        if resource.endswith(".fx") != only_fx:
            continue
        changes.append({
            "자료": RESOURCE_LABELS[resource], "날짜 기준": LABELS[RESOURCE_DATE_BASIS[resource]],
            "날짜": iso_day(item["day"]), "이전 관측 행": _count(item["previous_rows"]),
            "현재 관측 행": _count(item["current_rows"]), "최신 보관본 취소 관측 행": _count(item["cancellations"]),
        })
    changes.sort(key=lambda item: (item["날짜"], item["자료"]), reverse=True)
    return {"status": metadata["status"], "baseline_through": baseline_through, "collection_at": collection_at,
            "reason": metadata.get("reason") if metadata.get("reason") in _REASONS else None,
            "sources": sources, "changes": changes[:_CHANGE_DISPLAY_LIMIT], "change_count": len(changes),
            "changes_truncated": changes_truncated, "incomplete_sources": incomplete_sources}


def render_rollforward(st, metadata):
    status = metadata["status"]
    baseline = f"보관 기준본 요청 종료일 {metadata['baseline_through']}"
    if status == "BASELINE":
        st.info(f"5년 보관 기준본을 표시합니다. {baseline}")
    else:
        last_update = metadata["collection_at"] or "확인 시각 미상"
        if status == "STALE":
            st.warning(f"마지막으로 검증한 대조본을 표시합니다. 대조본 갱신 {last_update}")
        else:
            st.caption(f"정기 수집 반영본 · 대조본 갱신 {last_update}")
        st.caption(baseline)
    if metadata["reason"]:
        st.caption(_REASONS[metadata["reason"]])
    if metadata["sources"]:
        if metadata["incomplete_sources"]:
            st.warning("최근 조회를 완료하지 못한 자료가 있습니다. 마지막 완료일과 남은 일수를 확인하세요.")
        st.dataframe(metadata["sources"], hide_index=True, width="stretch")
    if metadata["changes_truncated"]:
        st.caption("저장된 변경 목록에 표시 한도가 적용됐습니다.")
    if metadata["changes"]:
        count = metadata["change_count"]
        st.warning(f"이전 조회와 달라 확인할 자료가 {count:,}건 있습니다.")
        st.caption("조회에서 사라진 행과 취소 관측은 확인 후보입니다. 주문·정산·환전 관측은 각각 표시합니다.")
        if count > len(metadata["changes"]):
            st.caption(f"최근 날짜의 변경 후보 {len(metadata['changes']):,}건을 표시합니다.")
        st.dataframe(metadata["changes"], hide_index=True, width="stretch")
