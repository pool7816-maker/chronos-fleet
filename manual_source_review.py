"""Bounded, deterministic review of a user-selected monthly text excerpt.

No file, DB, clock, network or source-authentication I/O. This is input assistance,
never automatic collection or authorization to publish a manual observation.
"""
from datetime import date
import hashlib
import json
import re
from types import MappingProxyType

from indicator_registry import get_indicator, indicators

CONTRACT = "chronos.manual_source_review.v1"
MAX_TEXT_BYTES = 32768
MAX_LINES = 400
MAX_LINE_CHARS = 2000
STATES = MappingProxyType({
    "CANDIDATE": "원문의 대상월·현재값을 확인한 뒤 입력란에 적용하세요.",
    "NO_MATCH": "지원하는 현재값 문장을 찾지 못했습니다. 원문을 확인해 직접 입력하세요.",
    "PERIOD_REQUIRED": "지표 앞이나 바로 위 두 줄에 연도와 대상월이 필요합니다.",
    "PERIOD_MISMATCH": "원문 대상월이 선택한 월과 다르거나 여러 기간이 섞여 있습니다.",
    "SOURCE_REQUIRED": "ISM 또는 BofA Global Fund Manager Survey 표기를 함께 선택하세요.",
    "AMBIGUOUS": "현재값 후보가 여러 개입니다. 대상월과 현재값 문장 한 개만 선택하세요.",
    "VALUE_INVALID": "원문의 단위 또는 수치 범위를 확인하세요.",
})
_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July",
                "August", "September", "October", "November", "December")
_MONTH_RE = "|".join(_MONTH_NAMES)
_EN_PERIOD = re.compile(rf"\b({_MONTH_RE})\s+(20\d{{2}})\b", re.I)
_NUMBER_PERIOD = re.compile(r"(?<!\d)(20\d{2})\s*(?:년\s*|[-/])(0?[1-9]|1[0-2])(?:월(?!\s*\d+\s*일)|(?=[^\d월/-]|$))(?!\d)")
_MONTH_ONLY = re.compile(rf"\b({_MONTH_RE})\b", re.I)
_NUMBER = r"(?P<value>\d{1,3}(?:\.\d{1,4})?)(?![\d,eE]|\.\d)"
_BRIDGE = r"\s*(?:registered|registers|was|is|were|stood\s+at|came\s+in\s+at|rose\s+to|fell\s+to|increased\s+to|decreased\s+to|은|는|이|:|=)\s*"
_PATTERNS = MappingProxyType({
    "ISM_MANUFACTURING": re.compile(r"(?:\b(?:ISM\s+)?Manufacturing\s+PMI\b|ISM\s*제조업\s*PMI(?![A-Za-z]))[®™]?" + _BRIDGE + _NUMBER, re.I),
    "ISM_SERVICES": re.compile(r"(?:\b(?:ISM\s+)?Services\s+PMI\b|ISM\s*서비스업\s*PMI(?![A-Za-z]))[®™]?" + _BRIDGE + _NUMBER, re.I),
    "BofA_FMS_CASH": re.compile(r"(?:\b(?:average\s+)?cash\s+(?:balances?|levels?|allocations?)\b|(?:평균\s*)?현금\s*비중)" + _BRIDGE + _NUMBER, re.I),
})
_ISM = re.compile(r"\bISM\b|Institute\s+for\s+Supply\s+Management", re.I)
_FMS = re.compile(r"\b(?:BofA|Bank\s+of\s+America)\s+Global\s+(?:Fund\s+Manager\s+Survey|FMS)\b|BofA\s*글로벌\s*펀드매니저\s*(?:설문|조사)", re.I)
_NON_CURRENT = re.compile(r"\b(?:forecast|expected|consensus|previous|prior|projected|estimate|net|overweight|underweight|respondents)\b|예상|전월|전망|직전|응답자|순비중|비중\s*확대", re.I)


def supported_indicators():
    return tuple(s for s in indicators() if s.local_excerpt_supported)


def _periods(text):
    result = {f"{int(y):04d}-{_MONTH_NAMES.index(m.capitalize()) + 1:02d}"
              for m, y in _EN_PERIOD.findall(text)}
    for year, month in _NUMBER_PERIOD.findall(text):
        if 1 <= int(month) <= 12:
            result.add(f"{int(year):04d}-{int(month):02d}")
    return result


def _identity(body, as_of):
    if not isinstance(body, dict) or set(body) != {"keyword", "text", "expected_sha256", "observation_month"}:
        raise ValueError("지표·원문·원문 해시·대상월을 확인하세요.")
    keyword, text, month, expected = (body[k] for k in ("keyword", "text", "observation_month", "expected_sha256"))
    if not isinstance(keyword, str) or keyword not in {s.keyword for s in supported_indicators()}:
        raise ValueError("원문 입력 보조를 지원하는 지표를 선택하세요.")
    if (type(as_of) is not date or not isinstance(month, str)
            or not re.fullmatch(r"20\d{2}-(?:0[1-9]|1[0-2])", month) or month > as_of.strftime("%Y-%m")):
        raise ValueError("미래가 아닌 정확한 대상월을 선택하세요.")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_BYTES:
        raise ValueError("수치 주변의 짧은 원문을 선택하세요.")
    try:
        data = text.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError("UTF-8 원문을 확인하세요.") from exc
    if (len(data) > MAX_TEXT_BYTES or len(text.splitlines()) > MAX_LINES
            or any(len(line) > MAX_LINE_CHARS for line in text.splitlines())
            or any(ord(c) < 32 and c not in "\n\r\t" for c in text)):
        raise ValueError("원문 크기·줄 길이·제어 문자를 확인하세요.")
    sha = hashlib.sha256(data).hexdigest()
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected) or expected != sha:
        raise ValueError("원문이 바뀌었습니다. 현재 원문으로 다시 확인하세요.")
    return keyword, text, month, sha


def review_excerpt(body, *, as_of):
    """Recognize only current-value clauses with an explicit nearby year/month.

    At most two preceding nonblank lines supply context. Selected month alone
    never supplies a missing year. Ambiguity returns no applicable candidate.
    """
    keyword, text, month, sha = _identity(body, as_of)
    result = {"contract": CONTRACT, "keyword": keyword, "observation_month": month,
              "source_sha256": sha, "source_bytes": len(text.encode("utf-8")),
              "state": "NO_MATCH", "candidate": None,
              "source_authenticity_verified": False, "automatic_collection": False,
              "database_used": False, "database_written": False, "external_network_used": False}
    matches, rejected = [], set()
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if _NON_CURRENT.search(line):
            continue
        for match in _PATTERNS[keyword].finditer(line):
            previous = []
            for before in reversed(lines[max(0, index - 2):index]):
                if not before.strip():
                    break
                previous.insert(0, before)
            prefix = line[:match.start()]
            context = "\n".join(previous + [line[:match.end()]])
            if _NON_CURRENT.search(context):
                continue
            if keyword == "ISM_MANUFACTURING" and re.search(r"\bnon[-\s]*manufacturing\b|비제조업", context, re.I):
                continue
            issuer = _FMS if keyword == "BofA_FMS_CASH" else _ISM
            if not issuer.search(context) or re.search(r"S\s*&\s*P|S&P|European\s+FMS|US\s+FMS", context, re.I):
                rejected.add("SOURCE_REQUIRED")
                continue
            # Same-line explicit period wins; otherwise the nearest heading wins.
            periods = _periods(prefix)
            if not periods:
                for before in reversed(previous):
                    periods = _periods(before)
                    if periods:
                        break
            if not periods:
                rejected.add("PERIOD_REQUIRED")
                continue
            mentioned_months = {_MONTH_NAMES.index(m.capitalize()) + 1 for m in _MONTH_ONLY.findall(line)}
            line_periods = _periods(line)
            if (periods != {month} or (line_periods and line_periods != {month})
                    or (mentioned_months and mentioned_months != {int(month[-2:])})):
                rejected.add("PERIOD_MISMATCH")
                continue
            suffix = line[match.end():].lstrip()
            after_unit = re.sub(r"^(?:%|percent\b|points?\b)\s*", "", suffix, count=1, flags=re.I)
            value = float(match["value"])
            spec = get_indicator(keyword)
            if (not spec.minimum <= value <= spec.maximum
                    or (keyword == "BofA_FMS_CASH" and not re.match(r"(?:%(?!\s*p)|percent\b)", suffix, re.I))
                    or re.match(r"(?:[/~–—-]|or\b)\s*\d", after_unit, re.I)
                    or re.match(r"%\s*(?:p\b|points?\b)|percentage\s+points?\b", suffix, re.I)):
                rejected.add("VALUE_INVALID")
                continue
            # Full relevant lines are bounded above; preserve context, not a truncated value.
            evidence = "\n".join(previous + [line])
            matches.append({"value": value, "unit": spec.unit, "observation_month": month,
                            "line_number": index + 1, "evidence_text": evidence,
                            "observation_date": None, "publication_at": None, "retrieved_at": None})
    # Conflicting/invalid recognized clauses block even one otherwise-valid candidate.
    if rejected:
        state = next(code for code in ("PERIOD_MISMATCH", "VALUE_INVALID", "PERIOD_REQUIRED", "SOURCE_REQUIRED") if code in rejected)
    elif len(matches) > 1:
        state = "AMBIGUOUS"
    elif len(matches) == 1:
        state = "CANDIDATE"
        result["candidate"] = matches[0]
    else:
        state = "NO_MATCH"
    result.update(state=state, message=STATES[state])
    if result["candidate"]:
        candidate = result["candidate"]
        # Existing manual provenance can retain this user-selected excerpt/hash.
        candidate["source_ref"] = (f"사용자 선택 원문 · 진위 미인증 · 대상월 {month} · "
                                   f"추출 후보 {candidate['value']} {candidate['unit']} · "
                                   f"SHA256 {sha} · 원문 {candidate['line_number']}행\n{candidate['evidence_text']}")
        candidate["unknown_reason"] = f"대상월 {month}; 정확 관측일·발표·확보 시각 미확인. 사용자 선택 원문·진위 미인증."
    binding = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    result["review_sha256"] = hashlib.sha256(binding).hexdigest()
    return result
