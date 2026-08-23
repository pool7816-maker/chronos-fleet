"""Streamlit 입력 분류 계약과 정적 감사 도구.

분류·유형·상태·그룹·태그처럼 시스템 판단에 쓰이는 값은 자유문이 아니라
정본 선택지로 받아야 한다. 자유문은 서술, 검색, 열린 식별자처럼 실제 자유도가
필요한 경우에만 허용한다. 이 모듈은 앱을 import하지 않고 소스만 검사하므로
테스트와 CI에서 안전하게 사용할 수 있다.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable


STRUCTURED_LABEL_TOKENS = (
    "분류",
    "유형",
    "상태",
    "그룹",
    "태그",
    "카테고리",
    "단계",
    "등급",
    "권한",
    "기준일",
    "날짜",
)

FREE_TEXT_LABEL_TOKENS = (
    "메모",
    "비고",
    "노트",
    "일지",
    "본문",
    "내용",
    "검색",
    "티커",
    "문서",
    "ID",
    "전문",
    "원문",
    "키워드",
)

FREE_TEXT_EXCEPTION_MARKER = "input-governance: allow-free-text"


@dataclass(frozen=True)
class InputGovernanceFinding:
    path: Path
    line: int
    label: str
    reason: str


def parse_optional_iso_date(value: object) -> tuple[date | None, str | None]:
    """저장된 선택 날짜를 파싱하고 비표준 원문은 보존 대상으로 돌려준다."""
    raw = str(value or "").strip()
    if not raw:
        return None, None
    try:
        return date.fromisoformat(raw[:10]), None
    except ValueError:
        return None, raw


def serialize_optional_iso_date(value: date | None, legacy_raw: str | None = None) -> str | None:
    """선택 날짜는 ISO로 저장하고, 미수정 비표준 기존값은 유실하지 않는다."""
    if value is not None:
        return value.isoformat()
    raw = str(legacy_raw or "").strip()
    return raw or None


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _label_fragment(node: ast.AST | None) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            item.value for item in node.values
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
        )
    return ""


def _is_disabled(node: ast.Call) -> bool:
    return any(
        keyword.arg == "disabled"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
        for keyword in node.keywords
    )


def _has_exception_marker(lines: list[str], node: ast.Call) -> bool:
    start = max(0, node.lineno - 3)
    end = min(len(lines), (node.end_lineno or node.lineno) + 1)
    return any(FREE_TEXT_EXCEPTION_MARKER in line for line in lines[start:end])


def audit_streamlit_free_text_source(
    source: str,
    path: Path = Path("<memory>"),
) -> list[InputGovernanceFinding]:
    """Python 소스의 활성 자유문 위젯이 입력 계약을 지키는지 검사한다."""
    tree = ast.parse(source, filename=str(path))
    lines = source.splitlines()
    findings: list[InputGovernanceFinding] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node) not in {
            "text_input", "text_area",
        }:
            continue
        if _is_disabled(node):
            continue
        label = _label_fragment(node.args[0] if node.args else None).strip()
        if _has_exception_marker(lines, node):
            continue
        if any(token in label for token in STRUCTURED_LABEL_TOKENS):
            findings.append(InputGovernanceFinding(
                path=path,
                line=node.lineno,
                label=label or "<동적 라벨>",
                reason="구조화 값은 selectbox·multiselect·radio·date_input 등으로 받아야 합니다.",
            ))
            continue
        if label and any(token in label for token in FREE_TEXT_LABEL_TOKENS):
            continue
        findings.append(InputGovernanceFinding(
            path=path,
            line=node.lineno,
            label=label or "<동적 라벨>",
            reason=(
                "자유문 필요성이 라벨에서 확인되지 않습니다. 구조화 위젯으로 바꾸거나 "
                f"필요한 예외에 `{FREE_TEXT_EXCEPTION_MARKER}`와 사유를 남기세요."
            ),
        ))
    return sorted(findings, key=lambda item: (str(item.path), item.line))


def audit_streamlit_free_text_file(path: Path) -> list[InputGovernanceFinding]:
    """한 Python 파일을 읽어 자유문 입력 계약을 검사한다."""
    return audit_streamlit_free_text_source(
        path.read_text(encoding="utf-8"), path=path)


def audit_streamlit_free_text_tree(
    root: Path,
    targets: Iterable[str] = ("app.py", "pages", "ui"),
) -> list[InputGovernanceFinding]:
    """앱 진입점·페이지·공통 UI의 자유문 입력 계약을 일괄 검사한다."""
    findings: list[InputGovernanceFinding] = []
    for target in targets:
        candidate = root / target
        if candidate.is_file() and candidate.suffix == ".py":
            findings.extend(audit_streamlit_free_text_file(candidate))
        elif candidate.is_dir():
            for path in sorted(candidate.rglob("*.py")):
                findings.extend(audit_streamlit_free_text_file(path))
    return sorted(findings, key=lambda item: (str(item.path), item.line))
