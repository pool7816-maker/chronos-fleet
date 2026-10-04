"""Explicit recording-time evidence and offline canonical-plan parity, never orders."""
from datetime import datetime, timezone, timedelta
import hashlib
from pathlib import Path

from advisor.contracts import canonical_json, normalize_json_value, validate_decision_packet
from decision_snapshot import capture_reads, MAX_BYTES

KINDS = {"REVIEW": "판단 자료만", "ORDER": "단일 매수·매도 검토", "CONTRIBUTION": "적립 검토",
         "M1_TRANSITION": "전환 검토", "DEEP_BUY_SCENARIO": "딥바이 시나리오"}
ACTIONS = {"BUY": "매수", "SELL": "매도"}
FUNDING = {"UNSPECIFIED": "미지정", "NEW_CONTRIBUTION": "새 입금", "EXISTING_CASH": "결제된 현금", "PAIRED_SELL": "매도 자금"}
CONTRACT = "chronos.decision_evidence.v1"


class EvidenceError(RuntimeError):
    pass


def digest(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def fingerprints():
    root = Path(__file__).resolve().parent
    paths = set(root.glob("*.py"))
    for directory in ("analyzers", "advisor"):
        paths.update((root / directory).rglob("*.py"))
    paths.update(root / name for name in ("docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md",
                                         "docs/METHODOLOGY_DIGEST.md", "docs/THRESHOLDS.md"))
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def capability(con):
    from schema_migrations import inspect_schema
    from decision_evidence_schema import VERSION
    state = inspect_schema(con)
    return state.compatible and state.current_version >= VERSION and VERSION not in state.pending_versions


def normalize_request(request):
    req = dict(request or {"kind": "REVIEW"})
    kind = req.get("kind")
    if kind not in KINDS:
        raise EvidenceError("UNSUPPORTED_EVIDENCE_PLAN")
    fields = {
        "REVIEW": {"kind"},
        "ORDER": {"kind", "ticker", "amount_krw", "action", "funding_source", "limit_price_usd"},
        "CONTRIBUTION": {"kind", "amount_krw"},
        "M1_TRANSITION": {"kind", "new_capital_krw", "include_settled_cash", "bridge_source_tickers"},
        "DEEP_BUY_SCENARIO": {"kind", "qqq_mdd_pct", "available_capital_krw", "scout_executed", "sma20_confirmed", "sma60_confirmed"},
    }[kind]
    if set(req) - fields - {"cost_overrides"}:
        raise EvidenceError("UNSUPPORTED_EVIDENCE_INPUT")
    for key in ("amount_krw", "new_capital_krw", "available_capital_krw"):
        if key in req and (type(req[key]) is not int or not 0 <= req[key] <= 10**12):
            raise EvidenceError("INVALID_EVIDENCE_AMOUNT")
    if kind == "ORDER" and (req.get("action") not in ACTIONS or req.get("funding_source") not in FUNDING):
        raise EvidenceError("INVALID_EVIDENCE_ORDER_CODE")
    for key in ("include_settled_cash", "scout_executed", "sma20_confirmed", "sma60_confirmed"):
        if key in req and type(req[key]) is not bool:
            raise EvidenceError("INVALID_EVIDENCE_CONFIRMATION")
    # Nonfinite and unsupported values must fail rather than silently normalize.
    import json
    json.dumps(req, allow_nan=False)
    return req


def _packet(inputs):
    from advisor.context_builder import assemble_decision_packet
    from analyzers.execution_planner import plan_order, plan_contribution, plan_m1_transition, plan_deep_buy_scenario
    req, planning = inputs["request"], inputs["planning"]
    kind = req["kind"]
    args = {k: v for k, v in req.items() if k != "kind"}
    functions = {"ORDER": plan_order, "CONTRIBUTION": plan_contribution,
                 "M1_TRANSITION": plan_m1_transition, "DEEP_BUY_SCENARIO": plan_deep_buy_scenario}
    plan = functions[kind](planning, **args) if kind in functions else None
    # Structured scenario is explicit, independent from user's eventual action direction.
    return assemble_decision_packet(inputs["question"], regime=inputs["regime"],
        planning_context=planning, operations_snapshot=inputs["operations"],
        intent={**req, "confidence": "high", "raw": inputs["question"]}, execution_plan=plan,
        built_at=inputs["captured_at"])


def capture(con, *, event_id, question, request=None, captured_at=None):
    """Runs DB-only calculators against the journal owner's BEGIN IMMEDIATE snapshot."""
    from analyzers.regime import run_regime
    from analyzers.execution_planner import build_planning_context
    from analyzers.operations_console import build_operations_snapshot
    from analyzers.user_constraints import load_effective_user_constraints
    from database import get_connection
    req = normalize_request(request)
    if "cost_overrides" in req:
        raise EvidenceError("CAPTURE_COSTS_MUST_USE_SAVED_PROFILE")
    before = fingerprints()
    stamp = captured_at or datetime.now(timezone(timedelta(hours=9))).isoformat()
    with capture_reads(con) as scope:
        revision = get_connection().execute("SELECT rev FROM trades_revision WHERE id=1").fetchone()[0]
        regime = run_regime(save=False, allow_network_fallback=False)
        planning = build_planning_context(regime)
        from annex_binding import capture_reference, attach_to_planning
        planning = attach_to_planning(planning, capture_reference(get_connection(), stamp))
        from annex_generation_reference import capture_reference as capture_generation, attach_to_planning as attach_generation
        planning = attach_generation(planning,capture_generation(get_connection(),stamp))
        operations = build_operations_snapshot(regime=regime, include_collection_health=False)
        if req["kind"] != "REVIEW":
            req["cost_overrides"] = load_effective_user_constraints()["execution_costs"]
        inputs = normalize_json_value({"captured_at": stamp, "question": question, "request": req,
                                       "regime": regime, "planning": planning, "operations": operations})
        packet = _packet(inputs)
        queries = normalize_json_value(scope.queries)
    if fingerprints() != before:
        raise EvidenceError("EVIDENCE_CODE_CHANGED_DURING_CAPTURE")
    validate_decision_packet(packet)
    plan = packet["execution"].get("plan")
    payload = {"contract": CONTRACT, "event_id": event_id, "recorded_at": stamp,
        "trade_revision": revision, "inputs": inputs, "packet": packet,
        "source_readset": queries, "source_readset_sha256": digest(queries), "code_hashes": before,
        "execution_authority": False, "scope": "RECORDING_TIME_DB_SNAPSHOT_AND_CANONICAL_PLAN",
        "historical_public_availability_certified": False, "longitudinal_v2_replay_certified": False,
        "non_db_inputs_atomic": False, "captured_packet_user_review_certified": False, "runtime_source_alignment_certified": False}
    if len(canonical_json(payload).encode("utf-8")) > MAX_BYTES:
        raise EvidenceError("EVIDENCE_SIZE_LIMIT")
    return {"payload": payload, "sha256": digest(payload), "packet_id": packet["identity"]["packet_id"],
            "plan_id": plan.get("plan_id") if plan else None}


def validate(evidence):
    payload = evidence["payload"]
    if (payload.get("contract") != CONTRACT or payload.get("execution_authority") is not False
            or evidence["sha256"] != digest(payload)
            or payload["source_readset_sha256"] != digest(payload["source_readset"])):
        raise EvidenceError("EVIDENCE_HASH_OR_CONTRACT")
    validate_decision_packet(payload["packet"])
    plan = payload["packet"]["execution"].get("plan")
    if (evidence["packet_id"] != payload["packet"]["identity"]["packet_id"]
            or evidence["plan_id"] != (plan.get("plan_id") if plan else None)):
        raise EvidenceError("EVIDENCE_IDENTITY")
    return evidence


def insert(con, evidence):
    validate(evidence)
    p = evidence["payload"]
    con.execute("INSERT INTO decision_evidence VALUES(?,?,?,?,?,?)",
                (p["event_id"], p["recorded_at"], evidence["packet_id"], evidence["plan_id"],
                 canonical_json(p), evidence["sha256"]))


def read(con, event_id):
    from review_bundle import strict_json
    if not capability(con):
        raise EvidenceError("OPTIONAL_EVIDENCE_MIGRATION_REQUIRED")
    row = con.execute("SELECT recorded_at,packet_id,plan_id,payload_json,sha256 FROM decision_evidence WHERE event_id=?",
                      (event_id,)).fetchone()
    if not row:
        raise EvidenceError("DECISION_EVIDENCE_NOT_RECORDED")
    if len(row[3].encode("utf-8")) > MAX_BYTES:
        raise EvidenceError("EVIDENCE_SIZE_LIMIT")
    result = validate({"payload": strict_json(row[3]), "sha256": row[4], "packet_id": row[1], "plan_id": row[2]})
    if result["payload"]["event_id"] != event_id or result["payload"]["recorded_at"] != row[0]:
        raise EvidenceError("EVIDENCE_INDEX_MISMATCH")
    from decision_journal import _event
    parent = _event(con, event_id)  # Reuse the canonical parent hash/index/authority validation.
    if parent["recorded_at"] != row[0] or parent["trade_revision_at_recording"] != result["payload"]["trade_revision"]:
        raise EvidenceError("EVIDENCE_PARENT_TIME_OR_REVISION")
    reference = parent["context_at_recording"].get("evidence")
    if reference != {k: result[k] for k in ("sha256", "packet_id", "plan_id")}:
        raise EvidenceError("EVIDENCE_PARENT_BINDING")
    return result


def replay(evidence):
    """No DB/network. Same code+frozen inputs; result is parity, not historical performance."""
    validate(evidence)
    p = evidence["payload"]
    if p["code_hashes"] != fingerprints():
        raise EvidenceError("EVIDENCE_ENGINE_OR_METHOD_CHANGED")
    packet = _packet(p["inputs"])
    validate_decision_packet(packet)
    return {"state": "MATCH" if packet["identity"]["packet_hash"] == p["packet"]["identity"]["packet_hash"] else "MISMATCH",
            "packet_id": packet["identity"]["packet_id"],
            "scope": "FROZEN_INPUT_CANONICAL_PLAN_PARITY", "execution_authority": False,
            "longitudinal_v2_replay_certified": False}
