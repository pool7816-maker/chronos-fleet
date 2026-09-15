"""원문을 요약·재작성하지 않는 제목 기반 일지 발췌. 운영 규칙의 권위는 없다."""
from __future__ import annotations

import re

SELECTION_METHOD = "STRATEGY_SECTIONS_V1"
_TOPICS = (
    ("current_assessment", r"레짐|사분면|종합.*판정|압축.*결론|종합.*보고"),
    ("period_change", r"전월.*대비|지난주.*대비|전주.*대비|변화|전환|달라"),
    ("risk", r"risk|위험|리스크|실패|패배|보류|철회|반증"),
    ("action_conditions", r"시나리오|액션|전술.*지침|실행.*우선|잔여.*조건|대응|조건"),
    ("reflection", r"사령관.*리뷰|회고|복기|메타인지|심리|교훈|운용.*철학"),
)
_HEADING = re.compile(r"^(#{1,6})\s+(.+)$")
_FOCUSED = {
    "current_assessment": r"레짐.*(?:선고|판정|확정)|현재.*사분면|종합.*판정|압축.*결론",
    "period_change": r"전월.*대비|지난주.*대비|전주.*대비",
    "risk": r"risk.*시나리오|risk\s+[a-z]\b|위험.*조건|반증|철회",
    "action_conditions": r"실행.*우선|전술.*지침|본대.*조건|행동.*조건",
    "reflection": r"사령관.*리뷰|사령관.*회고|운용.*철학|교훈",
}


def select_journal_excerpt(text: str, cap: int) -> tuple[str, dict]:
    """제목 문맥의 핵심 주제를 골고루 예약하고 원문 문자 위치를 함께 반환한다."""
    raw = str(text or "")
    limit = max(0, int(cap))
    if len(raw) <= limit:
        return raw, {"selection_method": "FULL", "selected_spans": [
            {"start_character": 0, "end_character_exclusive": len(raw)}],
            "omitted_characters": 0}
    sections = []
    offset = 0
    for line in raw.splitlines(keepends=True):
        heading = _HEADING.match(line.strip())
        plain_part = re.search(r"\bPART\s*\d", line, re.I)
        if heading or plain_part:
            sections.append((offset, len(heading[1]) if heading else 2,
                             heading[2] if heading else line.strip()))
        offset += len(line)
    if not sections or sections[0][0] > 0:
        sections.insert(0, (0, 0, ""))
    headings: list[tuple[int, str]] = []
    candidates = []
    for index, (start, depth, own_title) in enumerate(sections):
        end = sections[index + 1][0] if index + 1 < len(sections) else len(raw)
        body = raw[start:end]
        headings = [(d, t) for d, t in headings if d < depth]
        headings.append((depth, own_title))
        title = " / ".join(t for _, t in headings)
        # 별도 방송 파일은 상위 목록에서 제외한다. 혼합 월간 문서의 방송/뉴스
        # 목록 자체는 빼되 뒤따르는 명시적인 위험·시나리오 절까지 지우지 않는다.
        if re.search(r"방송|뉴스.*(?:10|10선)|부록", own_title):
            continue
        if "사령관 직접 작성" in body and len(body.strip()) < 100:
            continue
        own_topics = [name for name, pattern in _TOPICS
                      if re.search(pattern, title, re.I)]
        topics = own_topics or [name for name, pattern in _TOPICS
                                if re.search(pattern, body, re.I)]
        scores = {name: (400 * bool(re.search(_FOCUSED[name], own_title, re.I))
                        + 100 * bool(re.search(pattern, own_title, re.I))
                        + 20 * bool(re.search(pattern, title, re.I))
                        + bool(re.search(pattern, body, re.I)))
                  for name, pattern in _TOPICS}
        candidates.append({"start": start, "end": end, "scores": scores,
                           "title": title, "topics": topics,
                           "subtree_end": next((pos for pos, level, _ in sections[index + 1:]
                                                if level <= depth), len(raw))})
    chosen = []
    used = set()
    # 각 주제를 최초 한 번 확보한다. 문서 앞부분의 반복 성공담 독점을 방지한다.
    for name, _ in _TOPICS:
        options = [c for c in candidates if c["scores"][name] and c["start"] not in used]
        if options:
            candidate = max(options, key=lambda c: (c["scores"][name], -c["start"]))
            # 레짐/위험 제목 바로 아래의 '조건' 하위 절도 같은 문맥으로 읽는다.
            # 제목만 선택하고 실제 조건이 전달됐다고 오해하는 것을 방지한다.
            selected = dict(candidate)
            if candidate["scores"][name] >= 400:
                selected["end"] = candidate["subtree_end"]
            chosen.append(selected)
            used.add(candidate["start"])
    fallback = not chosen
    if fallback:
        chosen = candidates[:1]  # 비정형 자료는 선별 성공으로 가장하지 않는다.
    marker = "[핵심 항목 원문 발췌 · 미선택 부분 생략 · AI 요약 아님]\n"
    available = max(0, limit - len(marker))
    fragments, spans = [], []
    for index, candidate in enumerate(chosen):
        remaining_count = len(chosen) - index
        allowance = available // remaining_count
        label = f"\n[원문 발췌 · {candidate['start']}자부터 · {candidate['title'][-90:]}]\n"
        size = min(candidate["end"] - candidate["start"], max(0, allowance - len(label)))
        if not size:
            continue
        end = candidate["start"] + size
        fragment = label + raw[candidate["start"]:end]
        fragments.append(fragment)
        available -= len(fragment)
        spans.append({"start_character": candidate["start"],
                      "end_character_exclusive": end,
                      "paragraph_truncated": end < candidate["end"],
                      "topics": candidate["topics"]})
    output = (marker + "".join(fragments))[:limit]
    # 부모 절과 자식 절이 겹쳐도 생략량을 중복 차감하지 않는다.
    intervals = sorted((s["start_character"], s["end_character_exclusive"]) for s in spans)
    merged = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return output, {
        "selection_method": "LEADING_SECTION_FALLBACK" if fallback else SELECTION_METHOD,
        "selected_spans": spans,
        "omitted_characters": len(raw) - sum(end - start for start, end in merged),
        "covered_topics": sorted({t for s in spans for t in s["topics"]}),
        "missing_topics": [t for t, _ in _TOPICS if not any(t in s["topics"] for s in spans)],
        "semantic_completeness_verified": False,
    }
