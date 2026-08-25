"""Current handover must stay compact without losing historical continuity."""

from pathlib import Path

from config import APP_NAVIGATION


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


def test_developer_context_tracks_the_current_twelve_page_navigation():
    context = _read("CLAUDE.md")
    titles = [
        page["title"]
        for group in APP_NAVIGATION
        for page in group["pages"]
    ]

    assert len(titles) == 12
    for title in titles:
        assert title in context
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

