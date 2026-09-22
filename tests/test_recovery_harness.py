"""Offline checks for the explicit subscription test harness; no model calls."""
import pytest
from check_advisor_recovery import CASES, QUESTION, SyntheticRecovery


@pytest.mark.parametrize("case", CASES)
def test_synthetic_recovery_paths(case):
    scenario = SyntheticRecovery(case)
    try:
        common = dict(request_text=QUESTION, context_mode="summary")
        follow = dict(common, decision_session_id=scenario.sid)
        if case != "lost_body":
            follow["previous_context_id"] = scenario.initial["context_id"]
        result = scenario.get_advisor_context(**follow)
        if case != "lost_body":
            expected = "DECISION_SESSION_REQUIRED" if case == "expired" else "RECORD_CHANGED"
            assert result["error"]["code"] == expected
            result = scenario.get_advisor_context(**common)
            assert result["decision_session"]["decision_session_id"] != scenario.sid
        assert result["context_delivery"]["state"] == "SUMMARY"
        assert result["decision_summary"]["portfolio"]["cash"]["settled_available_usd"] == (
            987.65 if case == "data_changed" else 111.23)
        assert result["journal_reference"]["sources"] == []
        assert result["source_check"]["data_check_kind"] == "CUSTOM_SOURCE_VERSION"
        import database
        with pytest.raises(RuntimeError, match="QA_DB_DENIED"):
            database.require_database_path()
    finally:
        scenario.close()


def test_harness_denies_full_context_and_other_tools():
    scenario = SyntheticRecovery("lost_body")
    try:
        result = scenario.get_advisor_context(QUESTION, context_mode="full")
        assert result["error"]["code"] == "QA_SCOPE_LIMIT"
        with pytest.raises(ValueError, match="QA_TOOL_NOT_ALLOWED"):
            scenario.query_records()
    finally:
        scenario.close()


def test_real_stdio_initialization_and_tool_call(tmp_path):
    import asyncio
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from check_advisor_recovery import ROOT
    async def check():
        params = StdioServerParameters(command=sys.executable, args=[
            str(ROOT / "check_advisor_recovery.py"), "--server", "lost_body", "--out", str(tmp_path)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                result = await client.call_tool("chronos_get_advisor_context", {
                    "request_text": QUESTION, "context_mode": "summary", "decision_session_id": "ds_synthetic_seed"})
                assert not result.is_error
                assert result.structured_content["context_delivery"]["state"] == "SUMMARY"
    asyncio.run(check())


def test_version_provenance_distinguishes_default_reader():
    from advisor.consultation_context import database_stamp
    from chronos_mcp.service import ChronosToolService
    from tests.test_chronos_mcp import _packet
    assert ChronosToolService(_packet)._data_check_kind == "NOT_CONFIGURED"
    assert ChronosToolService(_packet, data_version_reader=database_stamp)._data_check_kind == "DB_AND_WAL_FILE_VERSION"
    assert ChronosToolService(_packet, data_version_reader=lambda: "")._data_check_kind == "CUSTOM_SOURCE_VERSION"
