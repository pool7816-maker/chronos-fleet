"""Deterministic source-offset sections; titles/body are untrusted reference data."""
import re
import hashlib
from research_topics import TOPIC_PATTERNS, TOPIC_VERSION, normalize_topic, topic_options

SECTION_CHARS = 3000
INDEX_PAGE_SIZE = 60


def section_index(body: str) -> list[dict]:
    headings, offset, fenced = [], 0, False
    for line in body.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith(('```', '~~~')):
            fenced = not fenced
        match = re.match(r'^(#{1,6})\s+(.+)', stripped) if not fenced else None
        plain = re.match(r'^.{0,8}PART\s+\d[\d.]*\b.*', stripped, re.I) if not fenced else None
        if match or plain:
            headings.append((offset, len(match[1]) if match else 2,
                             match[2] if match else stripped))
        offset += len(line)
    if not headings or headings[0][0] > 0:
        headings.insert(0, (0, 0, '서문 / 비정형 본문'))
    rows, parents = [], []
    for index, (start, depth, title) in enumerate(headings):
        end = next((pos for pos, level, _ in headings[index + 1:] if level <= depth), len(body))
        if depth == 0 and index + 1 < len(headings):
            end = headings[index + 1][0]  # A preamble is not the parent of the whole document.
        parents = [(level, label) for level, label in parents if level < depth]
        rows.append({'section_id': f's{start}', 'title': title[:180],
                     'parent_titles': [label[:180] for _, label in parents],
                     'start_character': start, 'end_character_exclusive': end,
                     'characters': end - start, 'depth': depth})
        if depth:
            parents.append((depth, title))
    return rows


def read_sections(body: str, view: str, section_id: str | None, part: int,
                  topic: str = 'all') -> dict:
    topic = normalize_topic(topic)
    if topic != 'all' and view != 'sections':
        raise ValueError('topic is only used for the section index')
    rows = section_index(body)
    common = {'view': view, 'total_chars': len(body), 'whole_document_read': False,
              'topic_version': TOPIC_VERSION, 'topic_options': topic_options(),
              'semantic_completeness_verified': False, 'section_ids_bound_to_file_sha': True}
    if view == 'sections':
        if section_id is not None:
            raise ValueError('section_id is only valid for section view')
        total_sections = len(rows)
        if topic != 'all':
            rows = [row for row in rows if re.search(TOPIC_PATTERNS[topic],
                    ' / '.join([*row['parent_titles'], row['title']]), re.I)]
        start = part * INDEX_PAGE_SIZE
        if start >= len(rows) and (part != 0 or rows):
            raise ValueError('section index page out of range')
        return {**common, 'body_read': False, 'sections': rows[start:start + INDEX_PAGE_SIZE],
                'section_count': len(rows), 'document_section_count': total_sections,
                'section_topic': topic, 'part': part,
                'next_part': part + 1 if start + INDEX_PAGE_SIZE < len(rows) else None}
    selected = next((row for row in rows if row['section_id'] == section_id), None)
    if selected is None:
        raise ValueError('section_id is not in this document index')
    start = selected['start_character'] + part * SECTION_CHARS
    end = min(start + SECTION_CHARS, selected['end_character_exclusive'])
    if start >= selected['end_character_exclusive']:
        raise ValueError('section part out of range')
    return {**common, 'body_read': True, 'section': selected,
            'span_sha256': hashlib.sha256(body[start:end].encode('utf-8')).hexdigest(),
            'content': body[start:end], 'start_character': start,
            'end_character_exclusive': end, 'part': part,
            'next_part': part + 1 if end < selected['end_character_exclusive'] else None,
            'partial_body': True, 'section_complete': part == 0 and end == selected['end_character_exclusive']}
