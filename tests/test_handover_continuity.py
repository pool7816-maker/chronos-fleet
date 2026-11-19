"""Current handover must stay compact without losing historical continuity."""

from pathlib import Path
import re

from config import APP_NAVIGATION
from chronos_mcp.catalog import TOOL_NAMES


ROOT = Path(__file__).resolve().parents[1]
HANDOVER_NAME = "chronos_handover_v2026.08.02.md"


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_methodology_source_is_sealed_and_withdrawn_source_is_named():
    handover = _read(HANDOVER_NAME)

    assert "업데이트 예정 방법론.txt" in handover
    assert (
        "228614281C0E3BADA773CC06BF91A177A40F14EC108F50DAB03A47DE3E0E7CD7"
        in handover
    )
    assert "2,648줄" in handover
    assert "80,989 bytes" in handover
    assert "투자_방법론_버전_업데이트.txt" in handover
    assert "철회" in handover


def test_history_index_preserves_foundation_withdrawal_and_current_endpoint():
    history = _read("docs/HISTORY_INDEX.md")

    assert "초기 기반과 Phase 8 이전" in history
    assert "Phase 37" in history
    assert "철회" in history
    assert "Phase 44" in history
    assert "Phase 76" in history
    assert "Phase 81" in history
    assert "HANDOVER_LEGACY_MANIFEST_v2026.07.19.md" in history


def test_legacy_manifest_seals_exact_git_identity():
    manifest = _read("docs/archive/HANDOVER_LEGACY_MANIFEST_v2026.07.19.md")

    assert "dd2b0d2" in manifest
    assert "chronos_handover_v2026.07.19.md" in manifest
    assert "eee563d13042562b6a2327f51f95e80ba688273f" in manifest
    assert "381601" in manifest
    assert (
        "8C6E71CFA8C2FDDBBBC824F6E5106C03630172D1E0CA8FACEA0922062339739A"
        in manifest
    )
    assert "비정본" in manifest


def test_developer_context_tracks_the_five_visible_destinations():
    context = _read("CLAUDE.md")
    titles = [
        page["title"]
        for group in APP_NAVIGATION
        for page in group["pages"]
        if page.get("visibility") != "hidden"
    ]

    assert len(titles) == 5
    page_section = context.split("## 페이지 구조 (사이드바 순서)", 1)[1].split(
        "\n## ", 1)[0]
    listed_titles = [
        line.split(". ", 1)[1]
        for line in page_section.splitlines()
        if line and line[0].isdigit() and ". " in line
    ]
    assert listed_titles == titles
    assert "백테스트 연구실" not in page_section
    assert "한 줄 등록이 전부" not in context
    assert "M1_POLICY_TRANSITION_LIVE / adaptive_transition_live / orders OFF" in context


def test_handover_has_change_impact_ownership_map():
    handover = _read(HANDOVER_NAME)

    for token in (
        "analyzers/operations_console.py",
        "analyzers/strategy_transition.py",
        "analyzers/performance.py",
        "ai_context.py",
        "schema_migrations.py",
        "handover_sync.py",
    ):
        assert token in handover
    assert "변경 유형별 최소 영향 검사" in handover


def test_current_handover_name_is_used_by_all_entry_documents():
    for relative in ("AGENTS.md", "CLAUDE.md", "README.md", "docs/TODO_NEXT.md"):
        assert HANDOVER_NAME in _read(relative), relative


def test_handover_glossary_uses_v2_50_50_structure():
    handover = _read(HANDOVER_NAME)

    assert "장기 역할을 유지하는 50%" in handover
    assert "성장·현금 구성이 바뀌는 50%" in handover
    assert "장기 역할을 유지하는 60%" not in handover
    assert "성장·현금 구성이 바뀌는 35%" not in handover


def test_handover_records_current_policy_schema_and_mutation_boundary():
    handover = _read(HANDOVER_NAME)

    for token in (
        "adaptive_growth_v2 / M1_POLICY_TRANSITION_LIVE / MANUAL_GATED",
        "DB v11",
        "BLOCKED_POLICY_ACCOUNTING",
        "LEDGER_AUTHORITY",
        "APP_NAVIGATION",
        "Phase 75",
        "Phase 76",
        "Phase 80",
        "Phase 81",
    ):
        assert token in handover
    assert "## 15. 2026-08-02 실제 스냅샷" not in handover
    assert "현재 Phase 67 기준" not in handover


def test_entry_documents_match_current_mcp_authority_and_schema():
    readme = _read("README.md")
    context = _read("CLAUDE.md")
    handover = _read(HANDOVER_NAME)

    assert "접두어 없이 기본 처리" in readme
    assert "근거 조회 11개" in readme
    assert "`adaptive_growth_v2`가 현재 생산 판단 정책" in readme
    assert "`legacy_v5`가 생산인 동안" not in readme
    assert "공용 DB는 migration v11" in context
    assert "포함한 migration 7/7이다" not in context
    assert "migration 6/6" not in context
    assert "7. v2 딥바이 고정 탄약 cycle/hash" in handover


def test_handover_lists_the_exact_readonly_advisor_tools():
    handover = _read(HANDOVER_NAME)

    for tool in TOOL_NAMES:
        assert f"`{tool}`" in handover
    listed = set(re.findall(r"`(chronos_(?:get|plan|explain|query|read)_\w+)`", handover))
    assert listed == set(TOOL_NAMES)
    assert f"읽기 전용 도구 {len(TOOL_NAMES)}개" in handover
    assert "읽기 전용 도구 11개" not in handover
    assert "SESSION_BOOTSTRAP" in handover
    assert "TRANSPORT_COMPACT" in handover


def test_handover_links_every_current_phase_reference():
    handover = _read(HANDOVER_NAME)
    history = _read("docs/HISTORY_INDEX.md")
    assert "docs/HISTORY_INDEX.md" in handover

    for phase in range(62, 77):
        matches = list(ROOT.glob(f"docs/PHASE{phase}_*.md"))
        if not matches:
            continue
        for path in matches:
            assert f"docs/{path.name}" in handover + history, path.name


def test_handover_reference_files_exist_and_all_current_pages_are_mapped():
    handover = _read(HANDOVER_NAME)
    paths = re.findall(r"`((?:docs|analyzers|advisor|chronos_mcp|pages|config)/[^`]+\.(?:md|py|toml))`", handover)
    assert len(set(paths)) >= 50
    for path in paths:
        assert (ROOT / path).is_file(), path
    for group in APP_NAVIGATION:
        for page in group["pages"]:
            assert page["title"] in handover
            assert page["file"] in handover


def test_new_chat_entry_preserves_scope_and_current_limitations():
    start = _read("docs/START_NEW_CHAT.md")
    handover = _read(HANDOVER_NAME)
    todo = _read("docs/TODO_NEXT.md")
    for name in ("AGENTS.md", "CLAUDE.md", HANDOVER_NAME, "docs/TODO_NEXT.md"):
        assert name in start
    for token in ("지금은 파악 단계", "실행 승인", "같은 시험을 반복하지 마"):
        assert token in start
    for token in ("chronos.local.json", "DB_AND_WAL_FILE_VERSION", "LOCAL_MIRROR",
                  "주간 1·월간 1·분기 1", "100,000자", "SHA256_FILE_BYTES",
                  "원시 호출 로그", "실제 다른 물리 PC"):
        assert token in handover + todo
    assert "## 15. 검증된 범위와 검증하지 않은 범위" in handover
    assert "Phase 109" in todo


def test_handover_distinguishes_production_decisions_from_fully_live_orders():
    handover = _read(HANDOVER_NAME)

    assert "v2는 이미 M1 생산 판단" in handover
    assert "`FULLY_LIVE`는 이 판단 권한을" in handover
    assert "FULLY_LIVE 승격 뒤 다음 패킷부터 adaptive가 production 권한" not in handover

