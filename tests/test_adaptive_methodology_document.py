"""The user-facing adaptive methodology must track the policy and AI digest."""

from pathlib import Path

from analyzers.tactic_registry import TACTIC_REGISTRY
from config import ADAPTIVE_GROWTH_POLICY


ROOT = Path(__file__).resolve().parents[1]
METHOD_PATH = ROOT / "docs" / "INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V1.md"


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _pct(value: float) -> str:
    return f"{value * 100:g}%"


def test_methodology_seals_the_policy_source_and_excludes_old_policy_history():
    method = METHOD_PATH.read_text(encoding="utf-8")

    assert ADAPTIVE_GROWTH_POLICY["policy_version"] in method
    assert ADAPTIVE_GROWTH_POLICY["source_sha256"] in method
    assert "2,648줄" in method
    assert "80,989 bytes" in method
    assert "legacy_v5" not in method
    assert "sgov_tax_reserve" not in method
    assert "FACTOR_RETREAT" not in method


def test_permanent_core_band_table_matches_config():
    method = METHOD_PATH.read_text(encoding="utf-8")

    assert abs(sum(
        band["target"]
        for band in ADAPTIVE_GROWTH_POLICY["permanent_core"].values()
    ) - 0.60) < 1e-9
    for ticker, band in ADAPTIVE_GROWTH_POLICY["permanent_core"].items():
        row = (
            f"| {ticker} | {_pct(band['target'])} | {_pct(band['soft_min'])} | "
            f"{_pct(band['soft_max'])} | {_pct(band['hard_floor'])} | "
            f"{_pct(band['hard_cap'])} |"
        )
        assert row in method


def test_state_targets_and_qld_qqqm_bands_match_config():
    method = METHOD_PATH.read_text(encoding="utf-8")

    for state, block in ADAPTIVE_GROWTH_POLICY["growth_by_state"].items():
        assert abs(sum(item["target"] for item in block.values()) - 0.35) < 1e-9
        target_row = (
            f"| {state}" + (" 사전배치" if state == "Red" else "")
            + f" | {_pct(block['QLD']['target'])} | "
            f"{_pct(block['QQQM']['target'])} | "
            f"{_pct(block['CASH_EQUIV']['target'])} | 35% |"
        )
        assert target_row in method
        for ticker in ("QLD", "QQQM"):
            band = block[ticker]
            row = (
                f"| {state} | {_pct(band['target'])} | {_pct(band['soft_min'])} | "
                f"{_pct(band['soft_max'])} | {_pct(band['hard_floor'])} | "
                f"{_pct(band['hard_cap'])} |"
            )
            assert row in method


def test_adaptive_tactics_are_covered_and_factor_rotation_is_retired():
    method = METHOD_PATH.read_text(encoding="utf-8")

    retained = [row for row in TACTIC_REGISTRY if row["id"] != "factor_rotation"]
    for tactic in retained:
        assert tactic["label"] in method
    assert "AVUV↔QUAL 팩터 순환은 신전략에서 사용하지 않는다" in method


def test_digest_and_entry_documents_link_the_full_methodology():
    name = "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V1.md"
    digest = _read("docs/METHODOLOGY_DIGEST.md")

    assert name in digest
    assert "복원 70%" in digest
    assert "AVUV↔QUAL 자동 순환은 사용하지 않는다" in digest
    for relative in (
        "AGENTS.md",
        "CLAUDE.md",
        "README.md",
        "chronos_handover_v2026.08.02.md",
        "docs/TODO_NEXT.md",
    ):
        assert name in _read(relative), relative
