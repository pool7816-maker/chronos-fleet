"""Deterministic reference checks and bounded explicit-claim contradiction guards.

This is deliberately not a general semantic/factuality grader. Conditional, historical
and paraphrased investment reasoning still needs separate response evaluation.
"""

from __future__ import annotations

import re
from typing import Any, Mapping


_PATH = re.compile(r"[A-Za-z_][A-Za-z_0-9]*(?:\[\d+\])*(?:\.[A-Za-z_][A-Za-z_0-9]*(?:\[\d+\])*)*")
_MARKET = re.compile(
    r"(?:시장(?:\s*(?:상태|판정|레짐))?|(?:현재|지금|오늘)\s*상태)"
    r"\s*(?:은|는|이|가|:)?\s*(?P<value>Green|Amber|Orange|Red)", re.I)
_ORDERS = re.compile(
    r"자동\s*(?:주문|매매)(?:\s*권한)?\s*(?:은|는|이|가|:)?\s*"
    r"(?P<value>OFF|ON|비활성화|활성화|꺼져|켜져|금지|차단|허용)", re.I)
_POLICY = re.compile(
    r"(?:현재\s*)?생산\s*(?:정책|전략)\s*(?:은|는|이|가|:)?\s*"
    r"(?P<value>(?:adaptive_growth|legacy)_v\d+(?:\.\d+)*)", re.I)
_NEGATED = re.compile(
    r"^\s*(?:(?:이|가|은|는)\s*)?(?:아니|아닙|아닌|아닐|"
    r"(?:(?:되어|돼|되어\s*있|져\s*있|있|되|하)\s*)?지\s*않)")
_CONDITIONAL = re.compile(
    r"^\s*(?:이?라면|이면|일\s*(?:때|경우)|이?라고\s*가정|"
    r"(?:로|으로)\s*(?:바뀌면|바뀐다면|전환되면|전환된다면|변하면|변한다면)|"
    r"(?:되|된|된다|돼|켜진|꺼진|켜져\s*있|꺼져\s*있)(?:면|다면|\s*경우))")
_HISTORICAL_PREFIX = re.compile(
    r"(?:과거|이전|당시|어제|지난주|지난달)(?:에는|엔|의|에|은|는)?\s*$")
_PAST_TENSE = re.compile(r"^\s*(?:이었|였|이던|였던)")


def reference_exists(ref: str, roots: Mapping[str, Any], packet_id: str) -> bool:
    """Resolve only supplied JSON roots, never filesystem, URLs, or Python attributes."""
    if ref == f"packet:{packet_id}":
        return True
    if len(ref) > 300 or not _PATH.fullmatch(ref):
        return False
    tokens = re.findall(r"[A-Za-z_][A-Za-z_0-9]*|\d+", ref)
    value: Any = roots
    for token in tokens:
        if isinstance(value, Mapping) and token in value:
            value = value[token]
        elif isinstance(value, list) and token.isdigit() and int(token) < len(value):
            value = value[int(token)]
        else:
            return False
    return True


def explicit_claim_mismatches(packet: Mapping, text: str) -> list[str]:
    """Reject recognizable present-tense contradictions; never certify other prose."""
    authority = packet.get("authority") or {}
    expected = {
        "market_state": (packet.get("market") or {}).get("market_state"),
        "production_policy": (authority.get("production") or {}).get("policy_version"),
        # Missing authority is unknown, not inferred as an approval.
        "automatic_orders": authority.get("candidate_orders_enabled"),
    }
    mismatches: list[str] = []
    # Markdown decoration must not make an otherwise explicit claim invisible.
    clean = str(text or "").replace("**", "").replace("`", "")
    for name, pattern in (
        ("market_state", _MARKET), ("production_policy", _POLICY),
        ("automatic_orders", _ORDERS),
    ):
        for match in pattern.finditer(clean):
            tail = clean[match.end():]
            if (_CONDITIONAL.match(tail) or _PAST_TENSE.match(tail)
                    or _HISTORICAL_PREFIX.search(clean[:match.start()])):
                continue
            claimed: Any = match["value"].lower()
            actual = expected[name]
            if name == "automatic_orders":
                claimed = claimed in {"on", "활성화", "켜져", "허용"}
                if _NEGATED.match(tail):
                    claimed = not claimed
                wrong = actual is None or claimed != actual
            else:
                same = actual is not None and claimed == str(actual).lower()
                wrong = same if _NEGATED.match(tail) else not same
            if wrong:
                mismatches.append(name)
    return sorted(set(mismatches))
