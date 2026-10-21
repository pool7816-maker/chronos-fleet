"""Disposable inputs: evidence, exact CAS, shared adapters, atomic receipt and policy-only effects."""
import json
from pathlib import Path

import pytest
import database
import platform_api_core as core
import platform_commands as commands
import platform_portfolio_commands as manage
from platform_api import AccessPolicy, create_app
from tests.test_platform_api import OWNER, ORIGIN, asgi, write_headers
from tests.test_platform_portfolio_commands import request


@pytest.fixture(autouse=True)
def policy_only(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_policy_dependents", lambda: {"status": "complete"})
    monkeypatch.setattr(sync, "synchronize_portfolio_dependents", lambda *a, **k: pytest.fail("no portfolio mutation"))


def example(mode="manual", **changes):
    day = database.kst_today().isoformat()
    if mode == "manual":
        target = {"kind": "INDICATOR_DATE", "keyword": "Bull-Bear Spread", "date": day}
        body = {"date": day, "keyword": target["keyword"], "value": -15.3,
                "provenance": dict(observation_date=None, publication_at=None, retrieved_at=None,
                                   source_ref=None, unknown_reason="원문 확보 시각 미확인"), "memo": "사용자 관측"}
        command = "MANUAL_OBSERVATION_SET"
    else:
        from analyzers.user_constraints import default_user_constraints
        defaults = default_user_constraints()
        target = {"kind": "AS_OF_DATE", "as_of_date": day}
        body = {key: defaults[key] for key in ("execution_costs", "risk_policy", "risk_modes")}
        body.update(as_of_date=day, memo="개인 확인")
        command = "USER_CONSTRAINTS_SET"
    return request(command, target, {**body, **changes})


def save(value, guard=lambda _: {"test": True}):
    return commands.execute(OWNER, value, writes_enabled=True, new_record_guard=guard)


def preview(value):
    return manage.preview({k: v for k, v in value.items() if k not in {"contract_version", "request_id", "confirmed"}})


@pytest.mark.parametrize("mode", ["manual", "constraints"])
def test_readonly_preview_atomic_save_history_and_exact_replay(temp_db, mode):
    value = example(mode)
    before = Path(temp_db.path).read_bytes()
    p = preview(value)
    assert p["scope"] == "POLICY" and Path(temp_db.path).read_bytes() == before
    out = save(value)
    assert out["receipt"]["saved"] and not out["receipt"]["facts"]["execution_authority"]
    assert out["refresh"]["status"] == "complete"
    after = Path(temp_db.path).read_bytes()
    assert save(value, lambda _: pytest.fail("no replay gate"))["replayed"]
    assert Path(temp_db.path).read_bytes() == after
    state = manage.read_target(value["target"])["value"]
    assert state["history_head"][0] == 1
    if mode == "manual":
        assert state["rows"][0]["value"] == -15.3
        assert state["provenance"]["observation_date"] is None
        assert state["provenance_state"] == "USER_DECLARED_NOT_SOURCE_VERIFIED"
    else:
        assert state["selected_constraints"]["risk_modes"]["max_equity_beta"] == "UNSET"
        assert state["selected_constraints"]["risk_policy"]["max_equity_beta"] is None
        assert not state["selected_constraints"]["execution_costs"]["costs_configured"]
    with database.db_session() as con:
        raw = con.execute("SELECT before_json,after_json FROM platform_command_audit WHERE request_id=?", (value["request_id"],)).fetchone()
        assert json.loads(raw[0]) == json.loads(core.canonical(p["before"]))
        assert raw[0] != raw[1] and core.get_receipt(OWNER, value["request_id"]) == out["receipt"]


@pytest.mark.parametrize("mode", ["manual", "constraints"])
@pytest.mark.parametrize("failure", ["admission", "audit", "receipt"])
def test_failed_commit_rolls_back_all_rows_and_evidence(temp_db, mode, failure):
    value = example(mode)
    if failure != "admission":
        with database.db_session(write=True) as con:
            con.execute("CREATE TRIGGER fail_test BEFORE INSERT ON platform_command_" + failure + " BEGIN SELECT RAISE(ABORT,'fixture'); END")
    before = Path(temp_db.path).read_bytes()
    calls = []
    def guard(con):
        calls.append(1)
        if failure == "admission" and len(calls) == 2:
            raise core.APIError("BACKUP_NOT_READY", "expired", 503)
        return {"test": True}
    with pytest.raises(Exception):
        save(value, guard)
    assert Path(temp_db.path).read_bytes() == before
    with pytest.raises(core.APIError) as missing:
        core.get_receipt(OWNER, value["request_id"])
    assert missing.value.code == "RECEIPT_NOT_FOUND"
    assert len(calls) == (2 if failure == "admission" else 1)


@pytest.mark.parametrize("mode", ["manual", "constraints"])
def test_changed_target_or_legacy_edit_rejects_stale_preview(temp_db, mode):
    value = example(mode)
    save(example(mode))
    with pytest.raises(core.APIError, match="변경"):
        save(value)
    if mode == "manual":
        state = manage.read_target(value["target"])["value"]
        original_id = state["rows"][0]["id"]
        assert database.save_manual(value["body"]["date"], value["body"]["keyword"], 0, "legacy correction")
        current = manage.read_target(value["target"])["value"]
        assert current["rows"][0]["id"] == original_id
        assert current["provenance"] is None and current["provenance_state"] == "CURRENT_ROW_CHANGED"
        with database.db_session() as con:
            old = json.loads(con.execute("SELECT after_json FROM platform_command_audit WHERE object_type='MANUAL_OBSERVATION_SET'").fetchone()[0])
            assert old["value"] == -15.3 and old["memo"] == "사용자 관측"


@pytest.mark.parametrize("key,value", [
    ("value", True), ("value", "-1"), ("value", float("nan")), ("value", 101),
    ("keyword", "BROKER_CASH_USD"), ("date", "2099-01-01"),
    ("provenance", {}), ("provenance", dict(observation_date=None,publication_at=None,retrieved_at=None,source_ref=None,unknown_reason=None)),
    ("provenance", dict(observation_date=None,publication_at="2026-01-01T10:00",retrieved_at=None,source_ref=None,unknown_reason="미확인")),
    ("provenance", dict(observation_date=None,publication_at="2026-01-02T10:00+09:00",retrieved_at="2026-01-01T10:00+09:00",source_ref="원문",unknown_reason="미확인")),
])
def test_manual_invalid_inputs_leave_no_write(temp_db, key, value):
    item = example()
    item["body"][key] = value
    before = Path(temp_db.path).read_bytes()
    with pytest.raises((core.APIError, ValueError)):
        preview(item)
    assert Path(temp_db.path).read_bytes() == before


@pytest.mark.parametrize("section,key,value", [
    ("execution_costs", "costs_configured", "true"), ("execution_costs", "commission_bps", True),
    ("execution_costs", "minimum_commission_usd", None), ("execution_costs", "fx_spread_bps", -1),
    ("risk_modes", "max_equity_beta", "FIXED_LIMIT"), ("risk_modes", "max_gross_exposure", "WRONG"),
    ("risk_policy", "max_portfolio_mdd_pct", 30), ("risk_policy", "annual_withdrawal_krw", "0"),
    ("risk_policy", "observation_only", False),
])
def test_constraints_strict_structured_values(temp_db, section, key, value):
    item = example("constraints")
    item["body"][section][key] = value
    before = Path(temp_db.path).read_bytes()
    with pytest.raises((core.APIError, ValueError)):
        preview(item)
    assert Path(temp_db.path).read_bytes() == before


def test_full_provenance_converts_offset_without_claiming_source_truth(temp_db):
    p = dict(observation_date="2026-01-01", publication_at="2026-01-02T18:00+09:00",
             retrieved_at="2026-01-02T10:00Z", source_ref="source-document-id", unknown_reason=None)
    out = save(example(provenance=p))
    assert out["receipt"]["facts"]["provenance"]["publication_at"] == "2026-01-02T09:00:00+00:00"


def test_backdated_constraints_preserve_latest_and_large_shared_memo(temp_db):
    item = example("constraints", memo="근거" * 7000)
    save(item)
    older = example("constraints")
    older["target"]["as_of_date"] = older["body"]["as_of_date"] = "2026-01-01"
    current = manage.read_target(older["target"])
    older["expected_target_sha256"] = current["target_sha256"]
    older["expected_state_token"] = current["record_state"]["state_token"]
    save(older)
    state = manage.read_target(older["target"])["value"]
    assert state["effective_constraints"]["as_of_date"] == database.kst_today().isoformat()
    assert state["selected_constraints"]["as_of_date"] == "2026-01-01"
    # Editing the long-memo date interns eighteen copies instead of overflowing v13 audit storage.
    save(example("constraints", memo="추가 확인"))


def test_domain_choices_ranges_and_legacy_consumers_share_one_source():
    import platform_ui_data as ui
    import manual_observations as manual
    from analyzers.user_constraints import RISK_FIELDS, RISK_MODE_OPTIONS, NUMERIC_REQUIRED_MODES, VALUE_RANGES
    opts = ui.form_options()
    assert {r["code"] for r in opts["manual_indicators"]} == set(manual.INDICATORS)
    for spec in opts["constraint_fields"]["risks"]:
        assert spec["code"] in RISK_FIELDS
        assert (spec["minimum"], spec["maximum"]) == VALUE_RANGES[spec["code"]]
        assert {m["code"] for m in spec["modes"]} == RISK_MODE_OPTIONS[spec["code"]]
        assert all(m["requires_number"] == (m["code"] in NUMERIC_REQUIRED_MODES) for m in spec["modes"])
    for alias in ("Bull Bear", "BofA FMS", "BROKER_CASH_USD"):
        with pytest.raises(ValueError):
            manual.validate_value(alias, 0)


def test_legacy_numeric_only_bundle_keeps_its_existing_inferred_modes(temp_db):
    from database import _USER_CONSTRAINT_MODE_KEYS
    item = example("constraints")
    item["body"]["risk_policy"]["max_equity_beta"] = 1.25
    save(item)
    # Historical bundles predate semantic mode rows. Preserve the existing compatibility interpretation.
    with database.db_session(write=True) as con:
        con.executemany("DELETE FROM manual_indicators WHERE keyword=?", [(k,) for k in _USER_CONSTRAINT_MODE_KEYS])
    current = manage.read_target(item["target"])["value"]
    assert current["selected_constraints"]["risk_modes"]["max_equity_beta"] == "FIXED_LIMIT"
    assert current["effective_constraints"]["risk_modes"]["max_equity_beta"] == "FIXED_LIMIT"
    assert current["effective_constraints"]["risk_policy"]["max_equity_beta"] == 1.25


@pytest.mark.parametrize("mode", ["manual", "constraints"])
def test_same_owner_origin_write_disabled_and_preview_routes(temp_db, mode):
    item = example(mode)
    app = create_app(AccessPolicy(OWNER, ORIGIN))
    p = {k: v for k, v in item.items() if k not in {"contract_version", "request_id", "confirmed"}}
    assert asgi(app, "/api/v1/command-preview", method="POST", body=json.dumps(p).encode(), headers=write_headers())[0] == 200
    assert asgi(app, "/api/v1/commands", method="POST", body=json.dumps(item).encode(), headers=write_headers())[0] == 403
    assert asgi(app, "/api/v1/command-preview", method="POST", body=json.dumps(p).encode(), headers=[])[0] == 401


def test_policy_failure_is_saved_partial_and_not_retried(temp_db, monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, "synchronize_policy_dependents", lambda: (_ for _ in ()).throw(RuntimeError("fixture")))
    item = example("constraints")
    result = save(item)
    assert result["refresh"]["status"] == "partial" and result["receipt"]["saved"]
    assert save(item)["replayed"]
    assert commands.get_effect(OWNER, item["request_id"])["status"] == "partial"
