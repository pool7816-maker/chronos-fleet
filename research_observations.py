"""Offline research observations; no production policy, DB or network side effects."""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path

SOURCES_CONTRACT = "chronos.research_sources.v1"
OBSERVATION_CONTRACT = "chronos.opportunity_observation.v1"
MAX_BYTES = 4_000_000
AXES = {
    "TREND_BREADTH": "추세·시장 폭",
    "CREDIT_LIQUIDITY": "신용·유동성",
    "GROWTH_EARNINGS": "성장·이익",
    "RATES_DOLLAR": "금리·달러",
    "VOLATILITY_STRUCTURE": "변동성 구조",
}
SIGNALS = {"UNRATED": "미평가", "SUPPORTIVE": "우호", "NEUTRAL": "중립", "ADVERSE": "불리"}
ASSESSORS = {"USER_AUTHORED": "사용자 평가", "EXTERNAL_AUTHORED": "외부 문서 평가"}
TIMINGS = {"CONTEMPORANEOUS": "지금 관찰", "HINDSIGHT": "과거 복기"}
OPPORTUNITIES = {"UNRATED": "미평가", "LOW": "낮음", "MODERATE": "보통", "HIGH": "높음"}
DEPLOYMENTS = {"UNRATED": "미평가", "DEFENSIVE": "방어", "NORMAL": "보통",
               "EXPANSION": "확장", "STRONG_EXPANSION": "강한 확장"}
# Research registry only: never appended to production FRED_INDICATORS/collection.
SOURCE_REGISTRY = {
    "ACM_10Y_TERM_PREMIUM": {
        "label": "ACM 10년 기간 프리미엄", "unit": "PERCENT", "frequency": "DAILY_OR_MONTHLY",
        "url": "https://www.newyorkfed.org/research/data_indicators/term-premia-tabs",
        "caveat": "모형 추정치·사후 수정 가능. 관측 10년 금리를 임의 성분으로 분해하지 않음"},
    "UMCSENT": {"label": "미시간 소비자심리", "unit": "INDEX_1966Q1_100", "frequency": "MONTHLY",
                "url": "https://fred.stlouisfed.org/series/UMCSENT",
                "caveat": "FRED는 원천 요청으로 한 달 지연. Conference Board 지수와 별개"},
    "JOLTS": {"label": "비농업 구인 건수", "unit": "THOUSANDS_SA", "frequency": "MONTHLY",
              "url": "https://fred.stlouisfed.org/series/JTSJOL",
              "caveat": "관측월·공표일·수정 vintage를 구분"},
    "ICSA": {"label": "신규 실업수당", "unit": "PERSONS_SA", "frequency": "WEEKLY",
             "url": "https://fred.stlouisfed.org/series/ICSA", "caveat": "주간 공표·수정 이력 필요"},
    "DFII10": {"label": "10년 실질금리", "unit": "PERCENT", "frequency": "DAILY",
               "url": "https://fred.stlouisfed.org/series/DFII10", "caveat": "기간 프리미엄과 단순 합산 금지"},
    "T10YIE": {"label": "10년 기대 인플레이션", "unit": "PERCENT", "frequency": "DAILY",
               "url": "https://fred.stlouisfed.org/series/T10YIE", "caveat": "보상률이며 순수 기대 물가 인증 아님"},
}


class ResearchError(ValueError):
    pass


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def read_json(raw):
    """Bounded strict interchange; duplicate keys and nonfinite values fail closed."""
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ResearchError("RESEARCH_INPUT_SIZE")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ResearchError("RESEARCH_DUPLICATE_KEY")
            result[key] = value
        return result
    def invalid(_):
        raise ResearchError("RESEARCH_NONFINITE")
    try:
        value = json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)
        encode(value)
        return value
    except (ValueError, TypeError, RecursionError, UnicodeError) as exc:
        raise ResearchError("RESEARCH_JSON_INVALID") from exc


def keys(value, required, optional=()):
    if (not isinstance(value, dict) or not set(required) <= set(value)
            or set(value) - set(required) - set(optional)):
        raise ResearchError("RESEARCH_FIELDS_INVALID")


def text_field(value, *, optional=False, limit=10_000):
    if not isinstance(value, str) or len(value) > limit or (not optional and not value.strip()):
        raise ResearchError("RESEARCH_TEXT_INVALID")
    return value


def number(value, low=None, high=None):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ResearchError("RESEARCH_NUMBER_INVALID")
    if (low is not None and value < low) or (high is not None and value > high):
        raise ResearchError("RESEARCH_NUMBER_RANGE")
    return float(value)


def day(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError()
        return parsed
    except (ValueError, TypeError):
        raise ResearchError("RESEARCH_DATE_INVALID") from None


def instant(value):
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None:
            raise ValueError()
        return result.astimezone(timezone.utc)
    except (ValueError, TypeError):
        raise ResearchError("RESEARCH_TIME_INVALID") from None


def choice(value, options):
    if not isinstance(value, str) or value not in options:
        raise ResearchError("RESEARCH_CODE_INVALID")
    return value


def validate_sources(pack, *, now=None):
    now = now or datetime.now(timezone.utc)
    keys(pack, ("contract", "records"), ("documents",))
    if pack["contract"] != SOURCES_CONTRACT or not isinstance(pack["records"], list) or len(pack["records"]) > 500:
        raise ResearchError("RESEARCH_SOURCES_INVALID")
    records = []
    seen = set()
    for row in pack["records"]:
        keys(row, ("series", "value", "observed_on", "released_at", "retrieved_at",
                   "vintage", "source_ref", "evidence_excerpt"))
        choice(row["series"], SOURCE_REGISTRY)
        number(row["value"])
        observed = day(row["observed_on"])
        retrieved = instant(row["retrieved_at"])
        released = instant(row["released_at"]) if row["released_at"] is not None else None
        if retrieved > now or observed > retrieved.date() or (released and (released > retrieved or observed > released.date())):
            raise ResearchError("RESEARCH_SOURCE_TIME_ORDER")
        if row["vintage"] is not None:
            text_field(row["vintage"], limit=300)
        text_field(row["source_ref"], limit=2000)
        text_field(row["evidence_excerpt"], limit=20_000)
        identity = digest(row)
        if identity in seen:
            raise ResearchError("RESEARCH_SOURCE_DUPLICATE")
        seen.add(identity)
        records.append({**row, "evidence_id": identity, **SOURCE_REGISTRY[row["series"]]})
    documents = pack.get("documents", [])
    if not isinstance(documents, list) or len(documents) > 50:
        raise ResearchError("RESEARCH_DOCUMENTS_INVALID")
    for doc in documents:
        keys(doc, ("source_ref", "observed_on", "released_at", "retrieved_at", "vintage", "evidence_excerpt"))
        text_field(doc["source_ref"], limit=2000)
        text_field(doc["evidence_excerpt"], limit=20_000)
        if doc["vintage"] is not None:
            text_field(doc["vintage"], limit=300)
        observed, retrieved = day(doc["observed_on"]), instant(doc["retrieved_at"])
        released = instant(doc["released_at"]) if doc["released_at"] is not None else None
        if retrieved > now or observed > retrieved.date() or (released and (released > retrieved or observed > released.date())):
            raise ResearchError("RESEARCH_SOURCE_TIME_ORDER")
        identity = digest(doc)
        if identity in seen:
            raise ResearchError("RESEARCH_SOURCE_DUPLICATE")
        seen.add(identity)
        records.append({**doc, "evidence_id": identity, "series": "RESEARCH_DOCUMENT",
                        "label": "제공 연구 문서", "unit": "TEXT", "frequency": "DOCUMENT",
                        "caveat": "제공 발췌·시각·vintage 진위 미인증"})
    return records


def source_eligibility(row, cutoff):
    reasons = []
    if day(row["observed_on"]) > cutoff.date():
        reasons.append("OBSERVATION_AFTER_CUTOFF")
    if row["released_at"] is None:
        reasons.append("RELEASE_UNKNOWN")
    elif instant(row["released_at"]) > cutoff:
        reasons.append("RELEASE_AFTER_CUTOFF")
    if instant(row["retrieved_at"]) > cutoff:
        reasons.append("RETRIEVED_AFTER_CUTOFF")
    if row["vintage"] is None:
        reasons.append("VINTAGE_UNKNOWN")
    return {"eligible_by_declared_lineage": not reasons, "exclusions": reasons,
            "authenticity": "USER_SUPPLIED_NOT_VERIFIED"}


def capture_methodology_context():
    """Called only on explicit observation creation; records bytes, no Git/process/network."""
    root = Path(__file__).resolve().parent
    names = ("config.py", "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md",
             "docs/THRESHOLDS.md", "docs/METHODOLOGY_DIGEST.md",
             "research_observations.py", "research_replay.py")
    hashes = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names}
    return {"files": hashes, "sha256": digest(hashes), "binding": "CAPTURE_TIME_ONLY_NOT_HISTORICAL_POLICY"}


def make_observation(pack, axes, *, opportunity, deployment, timing, cutoff=None, memo="",
                     now=None, context=None, invalidation=""):
    now = now or datetime.now(timezone.utc)
    choice(timing, TIMINGS)
    if timing == "CONTEMPORANEOUS":
        if cutoff is not None:
            raise ResearchError("RESEARCH_CONTEMPORANEOUS_CUTOFF_AUTOMATIC")
        cutoff_time = now
    else:
        cutoff_time = instant(cutoff)
        if cutoff_time > now:
            raise ResearchError("RESEARCH_CUTOFF_FUTURE")
    choice(opportunity, OPPORTUNITIES)
    choice(deployment, DEPLOYMENTS)
    text_field(memo, optional=True)
    text_field(invalidation, optional=True)
    records = validate_sources(pack, now=now)
    by_id = {row["evidence_id"]: row for row in records}
    keys(axes, AXES)
    assessed = {}
    for axis, rating in axes.items():
        keys(rating, ("signal", "assessor", "evidence_ids", "memo"))
        choice(rating["signal"], SIGNALS)
        choice(rating["assessor"], ASSESSORS)
        text_field(rating["memo"], optional=rating["signal"] == "UNRATED")
        ids = rating["evidence_ids"]
        if (not isinstance(ids, list) or len(ids) > 50 or any(not isinstance(i, str) or i not in by_id for i in ids)
                or len(ids) != len(set(ids)) or (rating["signal"] != "UNRATED" and not ids)):
            raise ResearchError("RESEARCH_AXIS_EVIDENCE_INVALID")
        eligibility = {i: source_eligibility(by_id[i], cutoff_time) for i in ids}
        assessed[axis] = {**rating, "lineage": eligibility,
                          "eligible_by_declared_lineage": bool(ids) and all(v["eligible_by_declared_lineage"] for v in eligibility.values())}
    if opportunity != "UNRATED" or deployment != "UNRATED":
        if not memo.strip():
            raise ResearchError("RESEARCH_AGGREGATE_MEMO_REQUIRED")
    payload = {"contract": OBSERVATION_CONTRACT, "recorded_at": now.isoformat(),
               "cutoff": cutoff_time.isoformat(), "timing": timing, "axes": assessed,
               "opportunity": opportunity, "deployment_shadow": deployment, "memo": memo,
               "invalidation": invalidation,
               "consumer_watch": [
                   {**row, "lineage": source_eligibility(row, cutoff_time)}
                   for row in records if row["series"] in ("UMCSENT", "JOLTS", "ICSA")],
               "rates_context": [
                   {**row, "lineage": source_eligibility(row, cutoff_time)}
                   for row in records if row["series"] in ("ACM_10Y_TERM_PREMIUM", "DFII10", "T10YIE")],
               "input_sha256": digest(pack),
               "methodology_context": context if context is not None else capture_methodology_context(),
               "authority": "MANUAL_RESEARCH_ONLY", "orders_enabled": False,
               "automatic_thresholds": "UNSET",
               "limitations": ["SOURCE_AUTHENTICITY_NOT_VERIFIED", "AXIS_INDEPENDENCE_NOT_CERTIFIED",
                               "NO_AUTOMATIC_SIGNAL_OR_PRODUCTION_PROMOTION", "NO_PACKET_PLAN_BINDING"]}
    return {"payload": payload, "sha256": digest(payload)}



def validate_observation(pack, wrapper, *, now=None):
    """Reconstruct derived fields from retained bytes; never re-stamp the observation."""
    now = now or datetime.now(timezone.utc)
    keys(wrapper, ("payload", "sha256"))
    payload = wrapper["payload"]
    if not isinstance(payload, dict) or digest(payload) != wrapper["sha256"]:
        raise ResearchError("RESEARCH_OBSERVATION_HASH")
    recorded = instant(payload["recorded_at"])
    if recorded > now:
        raise ResearchError("RESEARCH_OBSERVATION_FUTURE")
    context = payload["methodology_context"]
    keys(context, ("files", "sha256", "binding"))
    if (not isinstance(context["files"], dict) or not context["files"]
            or context["sha256"] != digest(context["files"])
            or context["binding"] != "CAPTURE_TIME_ONLY_NOT_HISTORICAL_POLICY"):
        raise ResearchError("RESEARCH_CONTEXT_INVALID")
    for path, value in context["files"].items():
        text_field(path, limit=500)
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ResearchError("RESEARCH_CONTEXT_HASH")
    keys(payload["axes"], AXES)
    ratings = {code: {key: row[key] for key in ("signal", "assessor", "evidence_ids", "memo")}
               for code, row in payload["axes"].items()}
    rebuilt = make_observation(pack, ratings, opportunity=payload["opportunity"],
                               deployment=payload["deployment_shadow"], timing=payload["timing"],
                               cutoff=payload["cutoff"] if payload["timing"] == "HINDSIGHT" else None,
                               memo=payload["memo"], invalidation=payload["invalidation"],
                               now=recorded, context=context)
    if rebuilt != wrapper:
        raise ResearchError("RESEARCH_OBSERVATION_DERIVED_FIELDS")
    return wrapper
