import copy

import pytest

from advisor.context_envelope import validate_context_envelope
from advisor.native_context import (
    NATIVE_CONTEXT_BUNDLE_SCHEMA_VERSION,
    NATIVE_CONTEXT_PROFILE,
    NativeContextBundleError,
    build_native_advisor_context_bundle,
    validate_native_advisor_context_bundle,
    _commander_note_blocks,
    _methodology_context,
)


def _packet():
    return {
        "identity": {
            "schema_version": "chronos.decision_packet.v1",
            "packet_id": "dp_native_test",
            "packet_hash": "hash",
            "built_at": "2026-08-11T12:00:00+09:00",
        },
        "authority": {
            "production": {"policy_version": "legacy_v5"},
            "destination": {
                "policy_version": "adaptive_growth_v2",
                "authority": "REVIEW_ONLY",
            },
            "adaptive_live": False,
        },
        "data_quality": {"level": "ok", "actions_usable": True},
        "market": {"market_state": "Green", "economic_quadrant": "Q1"},
        "portfolio": {
            "cash": {"settled_available_usd": 224.17},
            "bands": {"QLD": {"target_pct": 25.0}},
        },
        "tactics": {"active_ids": ["factor_rotation"], "catalog": [{}]},
        "transition": {"migration_state": {"phase": "M0_DESIGN_SHADOW"}},
        "execution": {"state": "READY", "provider_may_override": False},
        "methodology": {"documents": [{"ref": "docs/THRESHOLDS.md"}]},
    }


def _stub_sources(monkeypatch, *, journal_size=20):
    monkeypatch.setattr(
        "advisor.native_context._methodology_context",
        lambda: ("methodology", [{"ref": "docs/METHODOLOGY_DIGEST.md"}]),
    )
    monkeypatch.setattr(
        "advisor.native_context.build_trades_context",
        lambda _count: ("recent trades", [{"ticker": "QLD"}]),
    )
    block = {
        "drop_rank": (1, 0),
        "required_horizon": False,
        "text": "j" * journal_size,
        "src": {
            "kind": "주간",
            "period": "2026년 8월 1주차",
            "authority": "LOWER_PRIORITY_REFERENCE",
        },
    }
    monkeypatch.setattr(
        "advisor.native_context._journal_context",
        lambda *_args, **_kwargs: ("journal", [block["src"]], [block], []),
    )


def test_methodology_context_includes_core_replacement_contract():
    text, rows = _methodology_context()
    assert "CORE_VEHICLE_REPLACEMENT_GUIDE.md" in text
    assert any(
        row["ref"] == "docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md" for row in rows
    )


def test_methodology_hashes_match_packet_file_bytes_even_with_crlf(monkeypatch):
    from pathlib import Path
    from advisor.context_builder import _document_evidence
    original = Path.read_bytes

    def windows_bytes(path):
        raw = original(path)
        return raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")

    monkeypatch.setattr(Path, "read_bytes", windows_bytes)
    hashes = {row["ref"]: row["sha256"] for row in _document_evidence()}
    _, sources = _methodology_context()
    assert all(row["sha256"] == hashes[row["ref"]] for row in sources)
    assert all(row["hash_basis"] == "FILE_BYTES" for row in sources)


def test_profile_clipping_is_not_reported_as_full(monkeypatch):
    import analyzers.market_review_reader as reader
    from advisor.native_context import _journal_context, _apply_journal_budget
    monkeypatch.setattr(reader, "is_available", lambda: True)
    monkeypatch.setattr(reader, "list_recent_weeklies", lambda *_a, **_k: [
        {"year": 2026, "month": 9, "week": 1}])
    monkeypatch.setattr(reader, "find_weekly_review_by_month",
                        lambda *_a, **_k: {"path": "weekly.md", "content": "본문" * 8000})
    monkeypatch.setattr(reader, "list_recent_monthlies", lambda *_a, **_k: [])
    monkeypatch.setattr(reader, "list_recent_quarterlies", lambda *_a, **_k: [])
    _, _, blocks, _ = _journal_context()
    assert blocks, "fixture must exercise a real journal source"
    kept, dropped = _apply_journal_budget(blocks, 0, 90000)
    assert not dropped
    assert kept[0]["src"]["representation"] == "TRUNCATED"
    assert kept[0]["src"]["reduction_reason"] == "PROFILE_CHARACTER_LIMIT"


@pytest.mark.parametrize("budget", [18000, 1500])
def test_compact_trade_text_and_metadata_use_same_complete_rows(monkeypatch, budget):
    from analyzers.ai_context import format_trade_records
    _stub_sources(monkeypatch)
    records = [{"날짜": "2026-09-01", "티커": f"T{i}", "방향": "BUY",
                "수량": "1", "단가": "$10.00", "메모": "메모" * 20}
               for i in range(30)]
    monkeypatch.setattr("advisor.native_context.build_trades_context",
                        lambda _n: (format_trade_records(records), records))
    bundle = build_native_advisor_context_bundle(
        question="현재 상태", decision_packet=_packet(), built_at="now",
        transport_profile="compact", max_selected_context_chars=budget)
    selected = bundle["context_envelope"]["selected_context"]
    count = len(selected["trade_records"])
    assert count <= 10
    assert selected["source_health"]["trade_history"]["included_count"] == count
    assert sum(line.startswith("- ") and " @ " in line
               for line in selected["text"].splitlines()) == count
    assert "T29 |" not in selected["text"]


def test_native_bundle_has_one_packet_identity_and_ask_semantic_coverage(monkeypatch):
    _stub_sources(monkeypatch)
    bundle = build_native_advisor_context_bundle(
        question="크로노스: 현재 상태",
        decision_packet=_packet(),
        built_at="2026-08-11T12:00:00+09:00",
    )

    assert bundle["schema_version"] == NATIVE_CONTEXT_BUNDLE_SCHEMA_VERSION
    assert bundle["advisor_identity"]["display_name"] == "크로노스 어드바이저"
    assert bundle["advisor_identity"]["project_default_model"] is None
    assert bundle["advisor_identity"]["project_default_reasoning_effort"] is None
    assert bundle["advisor_identity"]["model_selection_authority"] == "CLIENT_MANAGED"
    assert bundle["parity"]["profile"] == NATIVE_CONTEXT_PROFILE
    assert all(bundle["parity"]["semantic_coverage"].values())
    assert bundle["authority"]["provider_may_override"] is False
    envelope = bundle["context_envelope"]
    assert envelope["identity"]["packet_id"] == "dp_native_test"
    assert envelope["identity"]["surface"] == "native_mcp"
    assert envelope["conversation"]["transport"] == "native_client_session"
    assert envelope["conversation"]["messages"] == []
    health = envelope["selected_context"]["source_health"]
    assert health["trade_history"]["state"] == "OK"
    assert health["trade_history"]["included_count"] == 1
    assert health["journals"]["state"] == "INCOMPLETE"
    validate_context_envelope(envelope, expected_packet_id="dp_native_test")


def test_native_bundle_drops_journal_before_core_context(monkeypatch):
    _stub_sources(monkeypatch, journal_size=2_000)
    bundle = build_native_advisor_context_bundle(
        question="크로노스: 상태",
        decision_packet=_packet(),
        built_at="2026-08-11T12:00:00+09:00",
        max_selected_context_chars=500,
    )

    envelope = bundle["context_envelope"]
    assert len(envelope["selected_context"]["text"]) <= 500
    assert envelope["truncation"]["applied"] is True
    assert envelope["truncation"]["dropped_sources"][0]["kind"] == "주간"
    assert "methodology" in envelope["selected_context"]["text"]


def test_native_bundle_reserves_latest_week_month_quarter(monkeypatch):
    monkeypatch.setattr(
        "advisor.native_context._methodology_context",
        lambda: ("methodology", [{"ref": "docs/METHODOLOGY_DIGEST.md"}]),
    )
    monkeypatch.setattr(
        "advisor.native_context.build_trades_context",
        lambda _count: ("recent trades", []),
    )
    blocks = []
    for kind in ("주간", "월간", "분기"):
        blocks.append({
            "drop_rank": (2, 0, 0),
            "required_horizon": True,
            "text": kind * 20,
            "src": {"kind": kind, "period": "latest"},
        })
    blocks.append({
        "drop_rank": (0, 0, -1),
        "required_horizon": False,
        "text": "오래된주간" * 200,
        "src": {"kind": "주간", "period": "old"},
    })
    monkeypatch.setattr(
        "advisor.native_context._journal_context",
        lambda *_args, **_kwargs: ("journal", [b["src"] for b in blocks], blocks, []),
    )
    bundle = build_native_advisor_context_bundle(
        question="현재 상태",
        decision_packet=_packet(),
        built_at="2026-08-11T12:00:00+09:00",
        max_selected_context_chars=500,
    )
    kinds = {row["kind"] for row in bundle["context_envelope"]["selected_context"]["journal_sources"]}
    assert {"주간", "월간", "분기"} <= kinds
    selected = bundle["context_envelope"]["selected_context"]
    assert selected["source_health"]["journals"]["state"] == "REDUCED"
    assert selected["journal_delivery"]["state"] == "REDUCED"
    assert selected["journal_delivery"]["calculation_policy"] == (
        "CONTINUE_WITH_DECISION_PACKET")
    assert selected["journal_delivery"]["user_instruction_required"] is False
    assert bundle["context_envelope"]["selected_context"]["profile_excluded"] == []


def test_native_bundle_reduces_required_journals_instead_of_aborting_packet(monkeypatch):
    monkeypatch.setattr(
        "advisor.native_context._methodology_context",
        lambda: ("m" * 37_000, [{"ref": "docs/METHODOLOGY_DIGEST.md"}]),
    )
    monkeypatch.setattr(
        "advisor.native_context.build_trades_context",
        lambda _count: ("recent trades", []),
    )
    blocks = []
    for kind, size in (("주간", 2_500), ("월간", 3_500), ("분기", 4_000)):
        blocks.append({
            "drop_rank": (2, 0, 0),
            "required_horizon": True,
            "text": kind * size,
            "src": {
                "kind": kind,
                "period": "latest",
                "file": f"{kind}.md",
                "original_characters": size * len(kind),
                "sha256": "a" * 64,
            },
        })
    monkeypatch.setattr(
        "advisor.native_context._journal_context",
        lambda *_args, **_kwargs: (
            "journal", [block["src"] for block in blocks], blocks, []),
    )

    bundle = build_native_advisor_context_bundle(
        question="M1 전체 전환 우선순위를 계산해줘",
        decision_packet=_packet(),
        built_at="2026-08-24T20:00:00+09:00",
        max_selected_context_chars=45_000,
        journal_profile="execution",
    )

    envelope = bundle["context_envelope"]
    selected = envelope["selected_context"]
    assert len(selected["text"]) <= 45_000
    assert selected["source_health"]["journals"]["state"] == "TRUNCATED"
    assert all(selected["source_health"]["journals"]["required_horizons"].values())
    assert len(selected["budget_reduced"]) == 3
    delivery = bundle["journal_delivery"]
    assert selected["journal_delivery"] == delivery
    assert delivery["scope"] == "CURRENT_CONTEXT_CALL_ONLY"
    assert delivery["result_packet_id"] == "dp_native_test"
    assert delivery["profile"] == "execution"
    assert delivery["state"] == "TRUNCATED"
    assert delivery["selected_context_characters"] == selected["characters"]
    assert delivery["selected_context_budget_characters"] == 45_000
    assert delivery["calculation_policy"] == "CONTINUE_WITH_DECISION_PACKET"
    assert delivery["calculation_authority_preserved"] is True
    assert delivery["user_instruction_required"] is False
    assert envelope["truncation"]["applied"] is True
    assert envelope["truncation"]["reduced_sources"]
    assert bundle["decision_packet"]["identity"]["packet_id"] == "dp_native_test"


def test_compact_transport_reduces_only_explanation_evidence(monkeypatch):
    monkeypatch.setattr(
        "advisor.native_context._methodology_context",
        lambda: (
            "m" * 40_000,
            [{"ref": "docs/METHODOLOGY_DIGEST.md", "characters": 40_000}],
        ),
    )
    monkeypatch.setattr(
        "advisor.native_context.build_trades_context",
        lambda _count: (
            "t" * 20_000,
            [{"날짜": f"2026-08-{index:02d}", "ticker": "QLD"}
             for index in range(1, 31)],
        ),
    )
    blocks = [
        {
            "drop_rank": (2, 0, 0),
            "required_horizon": True,
            "text": kind * 5_000,
            "src": {
                "kind": kind,
                "period": "latest",
                "file": f"{kind}.md",
                "original_characters": 5_000,
                "sha256": "a" * 64,
            },
        }
        for kind in ("주간", "월간", "분기")
    ]
    monkeypatch.setattr(
        "advisor.native_context._journal_context",
        lambda *_args, **_kwargs: (
            "journal", [item["src"] for item in blocks], blocks, []),
    )

    bundle = build_native_advisor_context_bundle(
        question="M1 전환 계산",
        decision_packet=_packet(),
        built_at="2026-08-25T12:00:00+09:00",
        max_selected_context_chars=8_000,
        transport_profile="compact",
    )

    selected = bundle["context_envelope"]["selected_context"]
    assert selected["characters"] <= 8_000
    assert bundle["context_delivery"]["state"] == "TRANSPORT_COMPACT"
    assert bundle["context_delivery"]["decision_packet_preserved"] is True
    assert bundle["decision_packet"]["identity"]["packet_id"] == "dp_native_test"
    assert selected["source_health"]["trade_history"]["state"] == "TRUNCATED"
    assert selected["source_health"]["trade_history"]["included_count"] == 10
    assert bundle["journal_delivery"]["calculation_authority_preserved"] is True


def test_commander_notes_are_optional_and_bounded(monkeypatch):
    monkeypatch.setattr(
        "database.list_period_documents",
        lambda kind, limit=12: [
            {"period_key": f"{kind}-latest", "commander_note": "n" * 2_000},
            {"period_key": f"{kind}-empty", "commander_note": ""},
        ],
    )
    blocks = _commander_note_blocks({"weekly": 1, "monthly": 1, "quarterly": 1})
    assert len(blocks) == 3
    assert all(block["src"]["optional"] is True for block in blocks)
    assert all(block["src"]["sent_characters"] == 1_200 for block in blocks)


def test_native_bundle_fails_closed_on_missing_semantics_or_authority_gain(monkeypatch):
    _stub_sources(monkeypatch)
    incomplete = _packet()
    incomplete["execution"] = {}
    with pytest.raises(NativeContextBundleError, match="execution"):
        build_native_advisor_context_bundle(
            question="크로노스: 상태",
            decision_packet=incomplete,
            built_at="2026-08-11T12:00:00+09:00",
        )

    bundle = build_native_advisor_context_bundle(
        question="크로노스: 상태",
        decision_packet=_packet(),
        built_at="2026-08-11T12:00:00+09:00",
    )
    promoted = copy.deepcopy(bundle)
    promoted["authority"]["provider_may_override"] = True
    with pytest.raises(NativeContextBundleError, match="cannot override"):
        validate_native_advisor_context_bundle(promoted)
