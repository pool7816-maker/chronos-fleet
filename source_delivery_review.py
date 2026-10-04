"""Read-only delivery evidence. Date matching never certifies a current value.

Consumes the same bounded snapshot as the existing Annex reader. No connections,
network, policy adoption, writes, collection, or historical-date inference.
"""
from zoneinfo import ZoneInfo
import annex_sources
from research_observations import ResearchError, day, digest, encode, instant, number, read_json

CONTRACT = "chronos.source_delivery_review.v1"
SOURCES = {"NFCI_LEVERAGE": "NFCILEVERAGE", "INDEED_POSTINGS": "IHLIDXUS", "HY_SPREAD": "BAMLH0A0HYM2"}
LABELS = {
    "CURRENT_RUN_VALUE_BOUND": "이번 수집 값·관측일 연결 확인",
    "NO_CURRENT_VALUE": "최신 값 없음", "DUPLICATE_CURRENT_VALUES": "같은 날짜의 값 충돌",
    "LINEAGE_UNVERIFIED": "관측·확보 근거 미확인", "NO_COMPLETED_RUN": "완료 수집 근거 없음",
    "RUN_CHRONOLOGY_UNVERIFIED": "수집 시각 근거 미확인", "LATEST_RUN_FAILED": "최근 수집 실패",
    "KEY_MISSING_IN_LATEST_RUN": "최근 수집의 해당 원천 누락",
    "VALUE_FROM_PREVIOUS_RUN": "이전 수집에서 확보한 값",
    "RETRIEVAL_OUTSIDE_RUN": "확보 시각과 수집 시각 불일치",
    "MATERIALIZATION_OUTSIDE_RUN": "입력 날짜와 수집 날짜 불일치",
}


def review(raw, read_at):
    cutoff = instant(read_at)
    if not isinstance(raw, dict) or set(raw) != {"schemas", "rows"} or len(encode(raw)) > annex_sources.MAX_BYTES:
        raise ResearchError("DELIVERY_SNAPSHOT_CONTRACT")
    if any(name not in raw["rows"] for name in annex_sources.COLUMNS):
        raise ResearchError("DELIVERY_SNAPSHOT_CONTRACT")
    for name, columns in annex_sources.COLUMNS.items():
        values = raw["rows"][name]
        if not isinstance(values, list) or any(not isinstance(r, list) or len(r) != len(columns) for r in values):
            raise ResearchError("DELIVERY_ROW_CONTRACT")
    runs = raw["rows"]["collection_run"]
    if len(runs) > 1:
        raise ResearchError("DELIVERY_ONE_RUN_REQUIRED")
    run = dict(zip(annex_sources.COLUMNS["collection_run"], runs[0])) if runs else None
    run_state, missing = "NO_COMPLETED_RUN", []
    if run:
        try:
            start, finish = instant(run["started_at"]), instant(run["finished_at"])
            if not start <= finish <= cutoff or not run["run_id"] or day(run["materialization_date"]) != finish.astimezone(ZoneInfo("Asia/Seoul")).date():
                raise ValueError("run chronology")
            missing = read_json(run["missing_keys_json"].encode())
            if not isinstance(missing, list) or any(not isinstance(k, str) for k in missing):
                raise ValueError("missing keys")
            stages = raw["rows"]["collection_stage"]
            if any(r[0] != run["run_id"] or r[2] not in ("ok", "degraded", "failed") or type(r[3]) is not int or r[3] not in (0, 1) for r in stages):
                raise ValueError("stage identity")
            if run["status"] not in ("ok", "degraded", "failed"):
                raise ValueError("run status")
            run_state = "LATEST_RUN_FAILED" if run["status"] == "failed" or any(r[3] and r[2] == "failed" for r in stages) else "COMPLETED_RUN_BOUND"
        except (ValueError, TypeError, KeyError, AttributeError):
            run_state = "RUN_CHRONOLOGY_UNVERIFIED"
    metas = {}
    for r in raw["rows"]["indicator_meta"]:
        key = (r[0], r[1])
        if key in metas:
            raise ResearchError("DELIVERY_DUPLICATE_METADATA")
        metas[key] = dict(zip(annex_sources.COLUMNS["indicator_meta"], r))
    sources = {}
    for name, series in SOURCES.items():
        rows = [r for r in raw["rows"]["market_indicators"] if r[2] == name]
        # Choose the latest materialization, including bad lineage. An older good
        # row may not silently replace the row the current consumer would see.
        latest = max(rows, key=lambda r: (r[1], r[0])) if rows else None
        meta = metas.get((latest[1], name)) if latest else None
        state = "NO_CURRENT_VALUE"
        if latest:
            state = "LINEAGE_UNVERIFIED"
            same_day = [r for r in rows if r[1] == latest[1]]
            if len({r[3] for r in same_day}) > 1:
                state = "DUPLICATE_CURRENT_VALUES"
            else:
                try:
                    number(latest[3])
                    observed, retrieved = day(meta["observation_date"]), instant(meta["retrieved_at"])
                    materialized = day(latest[1])
                    if (meta["source"] != "fred" or meta["source_series"] != series or meta["fetch_status"] != "ok"
                            or not meta["run_id"] or retrieved > cutoff
                            or materialized > cutoff.astimezone(ZoneInfo("Asia/Seoul")).date()
                            or observed > retrieved.astimezone(ZoneInfo("America/New_York")).date()
                            or name == "NFCI_LEVERAGE" and observed.weekday() != 4):
                        raise ValueError("lineage")
                    state = run_state if run_state != "COMPLETED_RUN_BOUND" else (
                        "KEY_MISSING_IN_LATEST_RUN" if name in missing else
                        "VALUE_FROM_PREVIOUS_RUN" if meta["run_id"] != run["run_id"] else
                        "MATERIALIZATION_OUTSIDE_RUN" if latest[1] != run["materialization_date"] else
                        "RETRIEVAL_OUTSIDE_RUN" if not start <= retrieved <= finish else "CURRENT_RUN_VALUE_BOUND")
                except (ValueError, TypeError, KeyError):
                    pass
        sources[name] = {"state": state, "label": LABELS[state], "materialization_date": latest[1] if latest else None,
                         "value": latest[3] if latest else None, "observation_date": meta.get("observation_date") if meta else None,
                         "retrieved_at": meta.get("retrieved_at") if meta else None, "value_run_id": meta.get("run_id") if meta else None,
                         "latest_run_id": run["run_id"] if run else None, "freshness_permission_granted": False,
                         "public_value_equality_checked": False}
    body = {"contract": CONTRACT, "read_at": read_at, "source_sha256": digest(raw), "run_state": run_state,
            "sources": sources, "production_connected": False, "execution_authority": False,
            "db_writes": False, "freshness_policy_status": "UNSET", "historical_public_availability_certified": False}
    return {"payload": body, "sha256": digest(body)}


RELEASE_LABELS = {
    "LAST_CONFIRMED_RELEASE_MATCH": "최근 확인한 발표분과 일치 · 다음 예정 발표 전",
    "RELEASE_CONFIRMATION_PENDING": "예정 발표 후 공식 자료 재확인 필요",
    "LOCAL_BEHIND_CONFIRMED_RELEASE": "확인한 발표분보다 로컬 자료가 이전",
    "CALENDAR_COVERAGE_UNAVAILABLE": "발표 달력 범위 부족",
    "LOCAL_AHEAD_REQUIRES_SOURCE_REVIEW": "로컬 자료가 더 최신 · 공식 근거 재확인 필요",
    "LOCAL_DELIVERY_NOT_VERIFIED": "수집 연결 근거 확인 필요",
    "SOURCE_DATE_MATCH_SCHEDULE_UNSPECIFIED": "확인한 관측일과 일치 · 다음 발표 시각 미확정",
    "LOCAL_BEHIND_REVIEWED_PAGE": "확인한 공식 관측일보다 로컬 자료가 이전",
    "LOCAL_AHEAD_RECHECK_PAGE": "로컬 자료가 더 최신 · 공식 페이지 재확인 필요",
    "RELEASE_EVIDENCE_UNAVAILABLE": "발표 근거 없음 또는 유효성 미확인",
}


def with_calendar(raw, evidence, read_at):
    """Combine date-only official evidence and current run without grace adoption."""
    from annex_freshness_review import review as calendar_review
    delivery = review(raw, read_at)
    metas={(r[0],r[1]):dict(zip(annex_sources.COLUMNS["indicator_meta"],r)) for r in raw["rows"]["indicator_meta"]}
    local={k:metas.get((v["materialization_date"],k)) for k,v in delivery["payload"]["sources"].items()}
    dates=calendar_review(local,evidence,read_at)
    nstate=dates["payload"]["nfci"]["review_state"]
    istate=dates["payload"]["indeed"]["review_state"]
    mapping={"LOCAL_DATE_MATCHES_SCHEDULE_AND_PAGE":"LAST_CONFIRMED_RELEASE_MATCH",
             "SCHEDULE_EXPECTATION_NOT_CONFIRMED_BY_PAGE":"RELEASE_CONFIRMATION_PENDING",
             "LOCAL_BEHIND_SCHEDULE_AND_PAGE":"LOCAL_BEHIND_CONFIRMED_RELEASE",
             "LOCAL_DATE_MATCHES_REVIEWED_PAGE":"SOURCE_DATE_MATCH_SCHEDULE_UNSPECIFIED"}
    assessments={}
    for key, state in (("NFCI_LEVERAGE",nstate),("INDEED_POSTINGS",istate)):
        status=mapping.get(state,state)
        if delivery["payload"]["sources"][key]["state"]!="CURRENT_RUN_VALUE_BOUND":
            status="LOCAL_DELIVERY_NOT_VERIFIED"
        if status not in RELEASE_LABELS:status="LOCAL_DELIVERY_NOT_VERIFIED"
        assessments[key]={"state":status,"label":RELEASE_LABELS[status],"freshness_permission_granted":False}
    body={"contract":"chronos.source_release_delivery_review.v1","read_at":read_at,
          "source_sha256":digest(raw),"delivery":delivery,"date_review":dates,"assessments":assessments,
          "freshness_policy_status":"UNSET","release_delay_grace_seconds":None,
          "hy_release_schedule_status":"NOT_PROVIDED", "production_connected":False,"execution_authority":False,"db_writes":False}
    return {"payload":body,"sha256":digest(body)}
