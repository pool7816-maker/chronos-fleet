"""Offline W11 evidence checks. Matched bytes never certify source assertions.

Uses the canonical role/gate contract. No invented score rubric, ranking,
registration, policy/position changes, database, collection or network access.
"""
from datetime import datetime, timezone
from copy import deepcopy
import hashlib
from pathlib import Path
import re

from config import CORE_REPLACEMENT_POLICY
from research_observations import ResearchError, choice, day, digest, encode, instant, keys, number

ROOT = Path(__file__).resolve().parent
CONTRACT = "chronos.core_candidate_evidence.v1"
RESULT = "chronos.core_candidate_review.v1"
TRIGGERS = {
    "STRUCTURAL_EVENT": "구조 변경·거래 불가",
    "PERSISTENT_VEHICLE_HEALTH": "상품 건강 지속 악화",
    "TWO_QUARTER_ROLE_FAIL": "두 분기 연속 역할 실패",
    "ANNUAL_UNIVERSE_REVIEW": "연간 후보군 검토",
    "COST_REVIEW": "비용 격차 검토",
}
KINDS = {"OFFICIAL_PRODUCT_DOCUMENT", "PRICE_SOURCE_RECEIPT", "ROLE_AUDIT_ARTIFACT",
         "COST_REVIEW_ARTIFACT", "DECLARED_REVIEW_NOTE"}
BOOLEANS = {
    "us_listed_daily_liquidity": "미국 상장·일일 거래",
    "broker_accessible": "현재 브로커 매매·보유 가능",
    "role_mandate_match": "역할의 비협상 노출 일치",
    "prospectus_and_methodology_review": "최신 설명서·SAI·보유/노출·방법론 검토",
    "role_specific_review_complete": "역할별 추가 검사",
    "data_lineage_and_adjusted_returns": "조정가격·원천 근거",
    "inner_join_no_ffill_no_preinception_proxy": "공통 관측·채움/상장 전 대리 역채움 없음",
    "tax_cost_liquidity_complete": "세금·비용·유동성·결제 근거 완전",
}
NUMBERS = {
    "aum_musd": ("규모 (백만 달러)", "aum_min_musd", False),
    "dollar_volume_20d_musd": ("20일 평균 거래대금 (백만 달러/일)", "dollar_volume_20d_min_musd", False),
    "live_history_days": ("실제 ETF 거래일 이력", "live_history_min_days", True),
    "oos_days": ("연구 고정 뒤 OOS 거래일", "oos_min_days", True),
    "independent_role_episodes": ("역할 관련 독립 위기", "independent_role_episodes_min", True),
    "live_stress_episodes": ("실제 ETF 스트레스 위기", "live_stress_episode_min", True),
}


def policy_identity():
    paths = ("config.py", "core_candidate_review.py", "requirements.txt",
             "analyzers/asset_role_audit.py", "docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md",
             "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md",
             "docs/METHODOLOGY_DIGEST.md", "docs/THRESHOLDS.md")
    return {"policy_sha256": digest(CORE_REPLACEMENT_POLICY), "source_sha256": digest({
        p: hashlib.sha256((ROOT/p).read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in paths})}


def _code(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z0-9_][A-Z0-9_.-]{0,79}", value):
        raise ResearchError("CORE_REVIEW_IDENTIFIER")
    return value


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ResearchError("CORE_REVIEW_SHA_REQUIRED")
    return value


def review(pack, source_bytes, *, now=None):
    """Check declared, pinned evidence; qualitative truth remains unverified.

    Bytes are supplied by the explicit CLI/caller. Neither PDF text nor downloaded
    programs are executed. A content hash proves which file was reviewed only.
    """
    pack = deepcopy(pack)
    policy = deepcopy(CORE_REPLACEMENT_POLICY)
    keys(pack, ("contract", "policy_identity", "evaluation_id", "data_kind", "role_id",
                "candidate_ticker", "reviewed_at", "review_trigger", "evidence", "facts"))
    if pack["contract"] != CONTRACT or len(encode(pack)) > 1_000_000:
        raise ResearchError("CORE_REVIEW_CONTRACT_OR_SIZE")
    if pack["policy_identity"] != policy_identity():
        raise ResearchError("CORE_REVIEW_POLICY_CHANGED")
    _code(pack["evaluation_id"])
    choice(pack["data_kind"], {"SYNTHETIC", "PROVIDED_FROZEN_EVIDENCE"})
    choice(pack["role_id"], CORE_REPLACEMENT_POLICY["role_slots"])
    ticker = pack["candidate_ticker"]
    if not isinstance(ticker, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,14}", ticker):
        raise ResearchError("CORE_REVIEW_TICKER")
    incumbent = CORE_REPLACEMENT_POLICY["role_slots"][pack["role_id"]]
    if ticker == incumbent:
        raise ResearchError("CORE_REVIEW_CURRENT_VEHICLE_IS_NOT_NEW_CANDIDATE")
    reviewed = instant(pack["reviewed_at"])
    if reviewed > (now or datetime.now(timezone.utc)):
        raise ResearchError("CORE_REVIEW_FUTURE_REVIEW")
    records = pack["evidence"]
    if not isinstance(records, list) or len(records) > 50 or not isinstance(source_bytes, dict):
        raise ResearchError("CORE_REVIEW_EVIDENCE_LIMIT")
    evidence = {}; timelines = {}; total = 0
    for record in records:
        keys(record, ("id", "kind", "file", "sha256", "observed_on", "available_at", "retrieved_at"))
        identifier = _code(record["id"])
        choice(record["kind"], KINDS)
        if not isinstance(record["file"], str) or not 0 < len(record["file"]) <= 500:
            raise ResearchError("CORE_REVIEW_SOURCE_NAME")
        if identifier in evidence:
            raise ResearchError("CORE_REVIEW_DUPLICATE_EVIDENCE")
        raw = source_bytes.get(identifier)
        if not isinstance(raw, bytes) or not 0 < len(raw) <= 8_000_000:
            raise ResearchError("CORE_REVIEW_SOURCE_BYTES_REQUIRED_OR_LIMIT")
        total += len(raw)
        if total > 24_000_000 or hashlib.sha256(raw).hexdigest() != _sha(record["sha256"]):
            raise ResearchError("CORE_REVIEW_SOURCE_CHANGED_OR_LIMIT")
        observed = day(record["observed_on"]) if record["observed_on"] is not None else None
        available = instant(record["available_at"]) if record["available_at"] is not None else None
        retrieved = instant(record["retrieved_at"]) if record["retrieved_at"] is not None else None
        if ((observed is not None and observed > reviewed.date())
                or any(t is not None and t > reviewed for t in (available,retrieved))
                or (available is not None and retrieved is not None and available > retrieved)):
            raise ResearchError("CORE_REVIEW_EVIDENCE_LOOKAHEAD")
        evidence[identifier] = record
        timelines[identifier] = "DECLARED_TIMELINE" if all(x is not None for x in (observed,available,retrieved)) else "UNKNOWN"
    if set(source_bytes) != set(evidence):
        raise ResearchError("CORE_REVIEW_UNBOUND_SOURCE_BYTES")

    def references(value):
        if (not isinstance(value, list) or len(value) > 50 or any(not isinstance(x,str) for x in value)
                or len(value) != len(set(value)) or any(x not in evidence for x in value)):
            raise ResearchError("CORE_REVIEW_EVIDENCE_REFERENCES")
        return value

    trigger = pack["review_trigger"]
    keys(trigger, ("code", "evidence_ids"))
    choice(trigger["code"], TRIGGERS)
    trigger_refs = references(trigger["evidence_ids"])
    trigger_ready = bool(trigger_refs) and all(timelines[x]=="DECLARED_TIMELINE" for x in trigger_refs)
    facts = pack["facts"]
    keys(facts, (*BOOLEANS, *NUMBERS))
    gates = []
    for key, label in {**BOOLEANS, **{k:v[0] for k,v in NUMBERS.items()}}.items():
        claim = facts[key]
        keys(claim, ("value", "as_of_on", "evidence_ids"))
        refs = references(claim["evidence_ids"])
        value = claim["value"]
        if value is None:
            if claim["as_of_on"] is not None:
                if day(claim["as_of_on"]) > reviewed.date():
                    raise ResearchError("CORE_REVIEW_FACT_LOOKAHEAD")
            status = "UNKNOWN"
        else:
            if claim["as_of_on"] is not None and day(claim["as_of_on"]) > reviewed.date():
                raise ResearchError("CORE_REVIEW_FACT_LOOKAHEAD")
            if key in BOOLEANS:
                if type(value) is not bool:
                    raise ResearchError("CORE_REVIEW_BOOLEAN_REQUIRED")
                passes = value
            else:
                _, threshold_key, integer = NUMBERS[key]
                number(value, low=0)
                if integer and type(value) is not int:
                    raise ResearchError("CORE_REVIEW_INTEGER_REQUIRED")
                passes = value >= CORE_REPLACEMENT_POLICY["candidate_hard_gates"][threshold_key]
            ready = bool(refs) and claim["as_of_on"] is not None and all(timelines[x]=="DECLARED_TIMELINE" for x in refs)
            status = "UNKNOWN" if not ready else ("DECLARED_PASS" if passes else "DECLARED_FAIL")
        gates.append({"code":key, "label":label, "status":status, "declared_value":value,
                      "as_of_on":claim["as_of_on"], "evidence_ids":refs,
                      "minimum": CORE_REPLACEMENT_POLICY["candidate_hard_gates"][NUMBERS[key][1]] if key in NUMBERS else True})
    for part,whole in (("oos_days","live_history_days"),("live_stress_episodes","independent_role_episodes")):
        a,b = facts[part]["value"],facts[whole]["value"]
        if a is not None and b is not None and a>b:
            raise ResearchError("CORE_REVIEW_INCONSISTENT_DECLARED_COUNTS")
    all_declared = trigger_ready and all(g["status"] == "DECLARED_PASS" for g in gates)
    payload = {"contract":RESULT, "evaluation_id":pack["evaluation_id"], "input_sha256":digest(pack),
               "policy_identity":pack["policy_identity"], "data_kind":pack["data_kind"],
               "role_id":pack["role_id"], "incumbent_ticker":incumbent, "candidate_ticker":ticker,
               "reviewed_at":pack["reviewed_at"], "review_trigger":trigger,
               "trigger_assertion_status":"DECLARED_ONLY" if trigger_ready else "UNKNOWN", "gates":gates,
               "all_required_claims_satisfied":all_declared, "candidate_state":"PRELIMINARY",
               "evidence":deepcopy(records),
               "evidence_timeline_status":timelines,
               "evidence_bytes_matched":bool(evidence), "source_truth_authenticated":False,
               "source_freshness_certified":False, "episode_independence_certified":False,
               "role_audit_recomputed":False, "same_cost_portfolio_comparison_certified":False,
               "automatic_score_rubric":"NOT_IMPLEMENTED_CANONICAL_SUBCRITERIA_REQUIRED",
               "score_weights":policy["score_weights"], "candidate_score":None,
               "incumbent_score":None, "score_advantage":None, "ranking":None,
               "long_history_preferred_days":CORE_REPLACEMENT_POLICY["candidate_hard_gates"]["long_evidence_preferred_days"],
               "decision_thresholds":policy["decision_thresholds"],
               "shadow_requirements":policy["shadow_and_migration"],
               "next_requirements":([] if trigger_ready else ["REVIEW_TRIGGER_EVIDENCE"]) + [
                   g["code"] for g in gates if g["status"] != "DECLARED_PASS"] + [
                   "AUTHENTIC_SOURCE_AND_QUALITATIVE_REVIEW", "APPROVED_SCORE_SUBCRITERIA",
                   "SAME_INPUT_COST_PORTFOLIO_COMPARISON", "ACTUAL_OOS_INDEPENDENT_EPISODES_AND_SHADOW", "USER_DECISION"],
               "review_opened":False, "candidate_registered":False, "approval_ready":False,
               "production_connected":False, "automatic_replacement":False, "execution_authority":False,
               "db_writes":False, "external_network_used":False}
    if pack["policy_identity"] != policy_identity():
        raise ResearchError("CORE_REVIEW_POLICY_CHANGED")
    return {"payload":payload, "sha256":digest(payload)}
