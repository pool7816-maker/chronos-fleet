"""User-confirmed, append-only research journal. Import performs no I/O.

Writes never touch trades, action logs, strategy, cash or execution plans.
Public UI writes acquire their own designated-writer transaction. The trusted
server recorder may join that same boundary through record_decision_in_transaction;
all stale selections are rechecked inside the owning write transaction.
"""
from __future__ import annotations

from datetime import date, datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import re
import uuid

from decision_schema import VERSION, NAME, validate as validate_schema
from research_topics import normalize_topic

INTENTIONS = {"BUY": "매수", "SELL": "매도", "HOLD": "유지", "DEFER": "보류",
              "REBALANCE": "재배분", "REPLACE": "교체"}
LINK_OPERATIONS = {"LINK": "연결", "UNLINK": "연결 해제"}
TIMINGS = {"CONTEMPORANEOUS": "지금 기록", "RETROSPECTIVE": "과거 판단 복기"}
GRADES = {"UNRATED": "미평가", "GOOD": "좋음", "BAD": "나쁨"}
METRICS = {"NONE": "정량값 없음", "RETURN_PCT": "참고 수익률 (%)",
           "PNL_USD": "참고 손익 (달러)", "PNL_KRW": "참고 손익 (원)"}
KST = timezone(timedelta(hours=9))
MAX_TEXT = 16000
MAX_EVENTS = 1000
MAX_CHILDREN = 1000
MAX_EXPORT_CHARS = 16000000
TRADE_COLUMNS = "id,date,ticker,action,quantity,price,amount_krw,memo,created_at,trade_group_id,leg_type"


class JournalUnavailable(RuntimeError):
    pass


class StaleSelection(ValueError):
    pass


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _clock():
    return datetime.now(KST)


def _text(value, *, required=False):
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise ValueError("메모는 문자열이며 16,000자 이하여야 합니다.")
    value = value.strip()
    if required and not value:
        raise ValueError("판단·평가 근거 메모가 필요합니다.")
    return value


def _date(value, today):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("ISO 날짜가 필요합니다.")
    parsed = date.fromisoformat(value)
    if parsed > today:
        raise ValueError("미래 날짜는 기록할 수 없습니다.")
    return value


def _code(value, taxonomy):
    if value not in taxonomy:
        raise ValueError("정본 선택지에 없는 값입니다.")
    return value


def _rows(con, sql, args=()):
    cursor = con.execute(sql, args)
    names = [column[0] for column in cursor.description]
    result, consumed = [], 0
    for row in cursor:
        item = dict(zip(names, row))
        consumed += sum(len(value) for value in item.values() if isinstance(value, str))
        if consumed > MAX_EXPORT_CHARS:
            raise JournalUnavailable("원문 자료 크기 한도를 초과했습니다.")
        result.append(item)
    return result


def capability(con):
    from schema_migrations import MIGRATIONS, inspect_schema
    status = inspect_schema(con)
    if not status.compatible:
        return {"available": False, "state": "INCOMPATIBLE_SCHEMA"}
    if VERSION in status.pending_versions:
        return {"available": False, "state": "OPTIONAL_MIGRATION_REQUIRED", "version": VERSION}
    # inspect_schema validates the applied checksum, tables and immutable guards.
    migration = next(m for m in MIGRATIONS if m.version == VERSION)
    if migration.name != NAME or validate_schema(con):
        return {"available": False, "state": "INCOMPATIBLE_SCHEMA"}
    return {"available": True, "state": "AVAILABLE", "version": VERSION}


def _require(con):
    if not capability(con)["available"]:
        raise JournalUnavailable("판단 기록 기능은 승인된 DB 이관 후 사용할 수 있습니다.")


def _write_session():
    from database import db_session, require_database_target
    target = require_database_target(write=True)
    if target.mode == "shared":
        from collect_lease import assert_primary_writer
        assert_primary_writer()
    return db_session(write=True)


def _revision(con):
    row = con.execute("SELECT rev FROM trades_revision WHERE id=1").fetchone()
    if row is None or type(row[0]) is not int or row[0] < 0:
        raise JournalUnavailable("거래 원장 revision을 확인할 수 없습니다.")
    return row[0]


def _insert(con, table, indexed, payload):
    raw = _json(payload)
    if len(raw) > 262144:
        raise JournalUnavailable("한 기록의 크기 한도를 초과했습니다.")
    event_id = indexed["event_id"]
    if table != "decision_event":
        count = con.execute(f"SELECT COUNT(*) FROM {table} WHERE event_id=?", (event_id,)).fetchone()[0]
        if count >= MAX_CHILDREN:
            raise JournalUnavailable("판단 부속 기록 저장 한도를 초과했습니다.")
    stored_chars = sum(con.execute(f"SELECT COALESCE(SUM(length(payload_json)),0) FROM {name} WHERE event_id=?",
                                  (event_id,)).fetchone()[0] for name in
                       ("decision_event", "decision_trade_link", "decision_review"))
    # Reserve room for live links and the duplicated latest review in read projections.
    if stored_chars + len(raw) > MAX_EXPORT_CHARS // 4:
        raise JournalUnavailable("판단 이력의 크기 한도를 초과했습니다.")
    values = {**indexed, "payload_json": raw, "sha256": digest(payload)}
    columns = ",".join(values)
    return con.execute(f"INSERT INTO {table} ({columns}) VALUES ({','.join('?' for _ in values)})",
                       tuple(values.values())).lastrowid


def _decode(row):
    from review_bundle import strict_json
    payload = strict_json(row["payload_json"])
    if digest(payload) != row["sha256"]:
        raise JournalUnavailable("판단 기록 해시가 다릅니다.")
    if payload.get("execution_authority") is not False:
        raise JournalUnavailable("판단 기록의 연구 권위 계약이 다릅니다.")
    for key in row.keys() - {"payload_json", "sha256", "id"}:
        if payload.get(key) != row[key]:
            raise JournalUnavailable("판단 기록의 검색 필드가 다릅니다.")
    return {**payload, "sha256": row["sha256"], **({"id": row["id"]} if "id" in row else {})}


def _event(con, event_id):
    rows = _rows(con, "SELECT * FROM decision_event WHERE event_id=?", (event_id,))
    if len(rows) != 1:
        raise ValueError("판단 기록을 찾을 수 없습니다.")
    return _decode(rows[0])


def record_decision(*, decision_date, intention, timing, topic, ticker="", thesis="",
                    condition="", invalidation="", alternative="", source_ref="",
                    source_excerpt="", correction_of=None, capture_evidence=False, evidence_request=None):
    with _write_session() as con:
        return record_decision_in_transaction(con, decision_date=decision_date, intention=intention,
            timing=timing, topic=topic, ticker=ticker, thesis=thesis, condition=condition,
            invalidation=invalidation, alternative=alternative, source_ref=source_ref,
            source_excerpt=source_excerpt, correction_of=correction_of,
            capture_evidence=capture_evidence, evidence_request=evidence_request)


def record_decision_in_transaction(con, *, decision_date, intention, timing, topic, ticker="", thesis="",
                    condition="", invalidation="", alternative="", source_ref="",
                    source_excerpt="", correction_of=None, capture_evidence=False, evidence_request=None):
    """Trusted recorder only; caller owns BEGIN IMMEDIATE, commit and rollback."""
    if not con.in_transaction:
        raise JournalUnavailable("판단 저장 transaction이 필요합니다.")
    from database import load_latest_strategy_policy_snapshot
    now = _clock()
    decision_date = _date(decision_date, now.date())
    intention, timing = _code(intention, INTENTIONS), _code(timing, TIMINGS)
    if type(capture_evidence) is not bool or (evidence_request is not None and not capture_evidence):
        raise ValueError("판단 근거 보관을 명시 확인하세요.")
    if capture_evidence and timing != "CONTEMPORANEOUS":
        raise ValueError("과거 복기에 현재 입력을 당시 자료로 붙일 수 없습니다.")
    topic = normalize_topic(topic)
    if topic == "all":
        raise ValueError("판단 주제를 하나 선택하세요.")
    ticker = _text(ticker).upper()
    if ticker and not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker):
        raise ValueError("티커 형식이 올바르지 않습니다.")
    if timing == "CONTEMPORANEOUS" and decision_date != now.date().isoformat():
        raise ValueError("과거 판단은 복기로 기록해야 합니다.")
    excerpt, source_ref = _text(source_excerpt), _text(source_ref)
    if bool(excerpt) != bool(source_ref):
        raise ValueError("자료 식별자와 발췌 원문을 함께 입력하세요.")
    payload = {"event_id": "de_" + uuid.uuid4().hex, "decision_date": decision_date,
               "recorded_at": now.isoformat(), "ticker": ticker, "intention": intention,
               "timing": timing, "topic": topic, "thesis": _text(thesis, required=True),
               "condition": _text(condition), "invalidation": _text(invalidation),
               "alternative": _text(alternative), "correction_of": correction_of,
               "source": {"reference": source_ref, "excerpt": excerpt,
                          "excerpt_sha256": hashlib.sha256(excerpt.encode()).hexdigest() if excerpt else None,
                          "authority": "USER_SUPPLIED_EXCERPT", "authenticity_verified": False,
                          "public_availability_at_decision_verified": False},
               "knowledge_timing": "RECORDED_NOW_NOT_CERTIFIED_PRE_TRADE" if timing == "CONTEMPORANEOUS"
                                    else "RETROSPECTIVE_NOT_PRIOR_KNOWLEDGE",
               "execution_authority": False}
    _require(con)
    recording_clock = _clock()
    if timing == "CONTEMPORANEOUS" and decision_date != recording_clock.date().isoformat():
        raise StaleSelection("날짜가 바뀌었습니다. 새 판단일을 확인하세요.")
    payload["recorded_at"] = recording_clock.isoformat()
    if correction_of is not None:
        _event(con, correction_of)
    payload["trade_revision_at_recording"] = _revision(con)
    root = Path(__file__).resolve().parent
    references = ("config.py", "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md",
                  "docs/METHODOLOGY_DIGEST.md", "docs/THRESHOLDS.md")
    policy = load_latest_strategy_policy_snapshot(connection=con)
    payload["context_at_recording"] = {
        "reference_hashes": {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in references},
        "stored_policy": {key: policy.get(key) for key in ("policy_version", "as_of_date", "market_state")} if policy else None,
        "stored_policy_sha256": digest(policy) if policy else None,
        "authority": "SAVED_POLICY_AND_CODE_AT_RECORDING_NOT_CERTIFIED_DECISION_TIME_CONTEXT",
        "decision_packet_bound": False, "canonical_plan_bound": False}
    evidence = None
    if capture_evidence:
        from decision_evidence import capability as evidence_capability, capture, insert as insert_evidence
        if not evidence_capability(con):
            raise JournalUnavailable("판단 근거 보관은 별도 승인 DB 버전 9 이관이 필요합니다.")
        evidence = capture(con, event_id=payload["event_id"], question=payload["thesis"],
                           request=evidence_request, captured_at=payload["recorded_at"])
        payload["context_at_recording"].update(
            authority="RECORDING_TIME_SNAPSHOT_NOT_CERTIFIED_PRE_TRADE",
            decision_packet_bound=True, canonical_plan_bound=evidence["plan_id"] is not None,
            evidence={key: evidence[key] for key in ("sha256", "packet_id", "plan_id")})
    if timing == "CONTEMPORANEOUS" and _clock().date().isoformat() != decision_date:
        raise StaleSelection("근거 계산 중 날짜가 바뀌었습니다. 새 판단일을 확인하세요.")
    _insert(con, "decision_event", {k: payload[k] for k in
            ("event_id", "decision_date", "recorded_at", "ticker", "intention", "timing", "topic")}, payload)
    if evidence is not None:
        insert_evidence(con, evidence)
    return payload["event_id"]


def trade_candidates(con, *, limit=100):
    if type(limit) is not int or not 1 <= limit <= MAX_EVENTS:
        raise ValueError("거래 조회 범위를 줄이세요.")
    rows = _rows(con, f"SELECT {TRADE_COLUMNS} FROM trades WHERE UPPER(ticker)<>'CASH' "
                 "AND (leg_type='ASSET' OR leg_type IS NULL OR leg_type='') "
                 "AND action IN ('BUY','SELL') ORDER BY date DESC,id DESC LIMIT ?", (limit,))
    return [{**row, "sha256": digest(row)} for row in rows]


def _trade(con, trade_id):
    if type(trade_id) is not int or trade_id <= 0:
        raise ValueError("실제 거래 ID를 선택하세요.")
    rows = _rows(con, f"SELECT {TRADE_COLUMNS} FROM trades WHERE id=?", (trade_id,))
    return rows[0] if rows else None


def _children(con, table, event_id):
    rows = _rows(con, f"SELECT * FROM {table} WHERE event_id=? ORDER BY id LIMIT ?",
                 (event_id, MAX_CHILDREN + 1))
    if len(rows) > MAX_CHILDREN:
        raise JournalUnavailable("판단 부속 기록 조회 한도를 초과했습니다.")
    return [_decode(row) for row in rows]


def _links(con, event_id):
    history = _children(con, "decision_trade_link", event_id)
    latest = {row["trade_id"]: row for row in history}
    active = []
    for trade_id, row in latest.items():
        if row["operation"] != "LINK":
            continue
        current = _trade(con, trade_id)
        state = "DELETED" if current is None else "MATCH" if digest(current) == row["trade_sha256"] else "CHANGED"
        active.append({**row, "ledger_state": state, "current_trade_sha256": digest(current) if current else None})
    return history, active


def change_trade_link(*, event_id, trade_id, operation, expected_trade_sha256=None,
                      expected_link_id=None, memo=""):
    with _write_session() as con:
        return change_trade_link_in_transaction(
            con,
            event_id=event_id, trade_id=trade_id, operation=operation,
            expected_trade_sha256=expected_trade_sha256, expected_link_id=expected_link_id, memo=memo,
        )


def prepare_trade_link(con, *, event_id, trade_id, operation, expected_trade_sha256=None,
                      expected_link_id=None, memo=""):
    operation = _code(operation, LINK_OPERATIONS)
    _require(con)
    event = _event(con, event_id)
    history, _ = _links(con, event_id)
    previous = next((row for row in reversed(history) if row["trade_id"] == trade_id), None)
    if (previous["id"] if previous else None) != expected_link_id:
        raise StaleSelection("거래 연결 기록이 바뀌었습니다. 다시 조회하세요.")
    if operation == "LINK":
        if previous and previous["operation"] == "LINK":
            raise ValueError("이미 연결된 거래입니다. 정정은 해제 후 재연결하세요.")
        trade = _trade(con, trade_id)
        if (not trade or str(trade["ticker"]).upper() == "CASH" or trade["leg_type"] not in (None, "", "ASSET")
                or trade["action"] not in ("BUY", "SELL")):
            raise ValueError("자산 거래만 연결할 수 있습니다.")
        _date(trade["date"], _clock().date())
        if digest(trade) != expected_trade_sha256:
            raise StaleSelection("거래 원장이 바뀌었습니다. 다시 조회하세요.")
        if event["ticker"] and event["ticker"] != trade["ticker"]:
            raise ValueError("판단 티커와 거래 티커가 다릅니다.")
        if event["intention"] in ("BUY", "SELL") and event["intention"] != trade["action"]:
            raise ValueError("판단 방향과 거래 방향이 다릅니다.")
        if event["intention"] in ("HOLD", "DEFER"):
            raise ValueError("유지·보류 판단에는 실행 거래를 연결할 수 없습니다.")
        if event["timing"] == "CONTEMPORANEOUS" and trade["date"] < event["decision_date"]:
            raise ValueError("지금 기록한 판단에 과거 거래를 소급 연결할 수 없습니다.")
        chronology = ("RETROSPECTIVE_NOT_PRIOR_KNOWLEDGE" if event["timing"] == "RETROSPECTIVE"
                      else "SAME_DAY_ORDER_UNKNOWN" if trade["date"] == event["decision_date"]
                      else "TRADE_DATE_AFTER_RECORD_DATE_TIME_NOT_CERTIFIED")
    else:
        if not previous or previous["operation"] != "LINK":
            raise ValueError("연결된 거래만 해제할 수 있습니다.")
        trade = previous["trade_snapshot"]
        chronology = previous["chronology"]
    payload = {"event_id": event_id, "trade_id": trade_id, "operation": operation,
               "recorded_at": _clock().isoformat(), "previous_link_id": previous["id"] if previous else None,
               "trade_snapshot": trade, "trade_sha256": digest(trade), "chronology": chronology,
               "trade_revision_at_linking": _revision(con), "memo": _text(memo, required=operation == "UNLINK"),
               "execution_proof": "USER_TRADE_LEDGER_NOT_BROKER_FILL", "execution_authority": False}
    return payload


def change_trade_link_in_transaction(con, *, event_id, trade_id, operation, expected_trade_sha256=None,
                      expected_link_id=None, memo=""):
    if not con.in_transaction:
        raise JournalUnavailable("판단 연결 transaction이 필요합니다.")
    payload = prepare_trade_link(con, event_id=event_id, trade_id=trade_id, operation=operation, expected_trade_sha256=expected_trade_sha256, expected_link_id=expected_link_id, memo=memo)
    return _insert(con, "decision_trade_link", {k: payload[k] for k in
                   ("event_id", "trade_id", "operation", "recorded_at")}, payload)


def record_review(*, event_id, review_date, process_grade="UNRATED", outcome_grade="UNRATED",
                  process_note="", outcome_note="", metric="NONE", metric_value=None,
                  measurement_start=None, measurement_end=None, source_ref="", expected_review_id=None,
                  expected_links_sha256=None):
    with _write_session() as con:
        return record_review_in_transaction(
            con,
            event_id=event_id, review_date=review_date, process_grade=process_grade,
            outcome_grade=outcome_grade, process_note=process_note, outcome_note=outcome_note,
            metric=metric, metric_value=metric_value, measurement_start=measurement_start,
            measurement_end=measurement_end, source_ref=source_ref, expected_review_id=expected_review_id,
            expected_links_sha256=expected_links_sha256,
        )


def prepare_review(con, *, event_id, review_date, process_grade="UNRATED", outcome_grade="UNRATED",
                  process_note="", outcome_note="", metric="NONE", metric_value=None,
                  measurement_start=None, measurement_end=None, source_ref="", expected_review_id=None,
                  expected_links_sha256=None):
    now = _clock()
    review_date = _date(review_date, now.date())
    process_grade, outcome_grade = _code(process_grade, GRADES), _code(outcome_grade, GRADES)
    metric = _code(metric, METRICS)
    process_note = _text(process_note, required=process_grade != "UNRATED")
    outcome_note = _text(outcome_note, required=outcome_grade != "UNRATED")
    source_ref = _text(source_ref, required=metric != "NONE")
    if metric != "NONE":
        import math
        if type(metric_value) not in (int, float) or not math.isfinite(metric_value):
            raise ValueError("유한한 참고 정량값이 필요합니다.")
        measurement_start, measurement_end = (_date(measurement_start, now.date()), _date(measurement_end, now.date()))
        if not measurement_start <= measurement_end <= review_date:
            raise ValueError("측정 기간은 평가일을 넘을 수 없습니다.")
    elif metric_value is not None or measurement_start is not None or measurement_end is not None:
        raise ValueError("정량값 없음에는 측정값·기간을 입력하지 않습니다.")
    _require(con)
    event = _event(con, event_id)
    if review_date < event["decision_date"] or (measurement_start and measurement_start < event["decision_date"]):
        raise ValueError("평가·측정은 판단일보다 앞설 수 없습니다.")
    reviews = _children(con, "decision_review", event_id)
    latest = reviews[-1]["id"] if reviews else None
    if latest != expected_review_id:
        raise StaleSelection("평가 기록이 바뀌었습니다. 다시 조회하세요.")
    _, links = _links(con, event_id)
    if digest(links) != expected_links_sha256:
        raise StaleSelection("평가 대상 거래가 바뀌었습니다. 다시 조회하세요.")
    payload = {"event_id": event_id, "review_date": review_date, "recorded_at": _clock().isoformat(),
               "process_grade": process_grade, "outcome_grade": outcome_grade,
               "process_note": process_note, "outcome_note": outcome_note, "supersedes_review_id": latest,
               "quadrant": f"{process_grade}_{outcome_grade}" if "UNRATED" not in (process_grade, outcome_grade) else "UNRATED",
               "measurement": {"metric": metric, "value": metric_value, "start": measurement_start,
                               "end": measurement_end, "source_ref": source_ref,
                               "authority": "USER_DECLARED_NOT_CALCULATED_OR_ATTRIBUTED"},
               "trade_links_at_review": links, "execution_authority": False}
    return payload


def record_review_in_transaction(con, *, event_id, review_date, process_grade="UNRATED", outcome_grade="UNRATED",
                  process_note="", outcome_note="", metric="NONE", metric_value=None,
                  measurement_start=None, measurement_end=None, source_ref="", expected_review_id=None,
                  expected_links_sha256=None):
    if not con.in_transaction:
        raise JournalUnavailable("판단 평가 transaction이 필요합니다.")
    payload = prepare_review(
        con,
        event_id=event_id, review_date=review_date, process_grade=process_grade,
        outcome_grade=outcome_grade, process_note=process_note, outcome_note=outcome_note,
        metric=metric, metric_value=metric_value, measurement_start=measurement_start,
        measurement_end=measurement_end, source_ref=source_ref, expected_review_id=expected_review_id,
        expected_links_sha256=expected_links_sha256,
    )
    return _insert(con, "decision_review", {k: payload[k] for k in
                   ("event_id", "review_date", "recorded_at", "process_grade", "outcome_grade")}, payload)


def project_event(con, event):
    history, active = _links(con, event["event_id"])
    reviews = _children(con, "decision_review", event["event_id"])
    return {**event, "trade_link_history": history, "active_trade_links": active,
            "review_history": reviews, "latest_review": reviews[-1] if reviews else None}


def read_event(con, event_id):
    _require(con)
    return project_event(con, _event(con, event_id))


def read_events(con, *, date_from=None, date_to=None, ticker="", limit=100):
    _require(con)
    if type(limit) is not int or not 1 <= limit <= MAX_EVENTS:
        raise ValueError("판단 조회 범위를 줄이세요.")
    clauses, args = [], []
    for value, operator in ((date_from, ">="), (date_to, "<=")):
        if value:
            _date(value, _clock().date())
            clauses.append("decision_date" + operator + "?")
            args.append(value)
    if date_from and date_to and date_from > date_to:
        raise ValueError("조회 기간이 역순입니다.")
    if ticker:
        clauses.append("ticker=?")
        args.append(ticker.upper())
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    total = con.execute("SELECT COUNT(*) FROM decision_event" + where, args).fetchone()[0]
    rows = _rows(con, "SELECT * FROM decision_event" + where + " ORDER BY recorded_at DESC,event_id DESC LIMIT ?",
                 (*args, limit))
    events, consumed = [], 0
    for row in rows:
        event = project_event(con, _decode(row))
        consumed += len(_json(event))
        if consumed > MAX_EXPORT_CHARS:
            raise JournalUnavailable("판단 자료 크기 한도를 초과했습니다. 조회 기간을 줄이세요.")
        events.append(event)
    return {"state": "PARTIAL" if total > limit else "AVAILABLE" if total else "EMPTY",
            "events": events, "matched_count": total, "selected_count": len(events), "truncated": total > limit,
            "date_basis": "DECLARED_DECISION_DATE_NOT_RECORDED_AT", "execution_authority": False,
            "scope": "USER_DECISIONS_PROCESS_AND_OUTCOME_NOT_POLICY_OR_BROKER_PROOF"}


def read_optional_events(con, **filters):
    state = capability(con)
    if not state["available"]:
        return {**state, "events": [], "execution_authority": False}
    return read_events(con, **filters)
