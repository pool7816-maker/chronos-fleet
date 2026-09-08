"""Conservative clause-local confirmation for optional planning assumptions."""
import re

_SUBJECTS = {
    "cash": r"(?:결제(?:완료|가능)?\s*현금|보유\s*현금)",
    "scout": r"(?:선발대|스카우트)",
    "sma20": r"(?:20\s*(?:일|day)|SMA\s*20)",
    "sma60": r"(?:60\s*(?:일|day)|SMA\s*60)",
}
_ANCHOR = re.compile("|".join(f"(?P<{k}>{v})" for k, v in _SUBJECTS.items()), re.I)
_UNCONFIRMED = re.compile(
    r"않|못|없|(?<!이)미(?:체결|확인|완료|집행|사용|안착|충족|정|결)|"
    r"안\s*(?:됐|되|된|했|하|쓸|써|사용|체결|확인)|"
    r"(?:하지|쓰지|넣지)\s*마|말고|제외|보류|불확실|여부|예정|가정|금지|실패|취소|"
    r"(?:하|되|했으|됐으|라|다|으)면|어떨|아직|아니|"
    r"(?:체결|확인|집행|안착)\s*전(?:\s|이|[,.]|$)|[?？]", re.I
)


def confirmed_condition(text: str, subject: str, action_pattern: str) -> bool:
    """A negated/conditional/conflicting mention never grants opt-in authority.

    Natural language remains a scenario hint, not evidence of actual fills.
    A later positive clause cannot silently override a negative one.
    """
    positive = False
    for clause in re.split(r"[,.;!\n]", str(text or "")):
        anchors = list(_ANCHOR.finditer(clause))
        for i, anchor in enumerate(anchors):
            if anchor.lastgroup != subject:
                continue
            start = anchor.start() if i else 0
            end = anchors[i + 1].start() if i + 1 < len(anchors) else len(clause)
            statement = clause[start:end]
            if _UNCONFIRMED.search(statement):
                return False
            positive = positive or bool(re.search(action_pattern, statement, re.I))
    return positive
