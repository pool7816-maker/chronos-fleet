"""Admit future verified Toss dividend days through the existing receipt writer."""
from datetime import datetime, timedelta, timezone
import time
import uuid


def candidate_days(first_day):
    from broker_rollforward_store import load_published
    from broker_collection_plan import KST
    _, generation, current = load_published()
    if not current or generation is None:
        raise ValueError("DIVIDEND_PUBLICATION_REQUIRED")
    today = datetime.now(timezone.utc).astimezone(KST).date().isoformat()
    return sorted({cell["day"] for cell in generation["merged"]["days"]
        if cell["resource"] == "toss.transactions" and first_day <= cell["day"] < today
        and cell["selected"] is not None
        and any(r["kind"] == "DIVIDEND" and r["currency"] == "USD" for r in cell["selected"]["rows"])})


def post_verified_dividends():
    import platform_broker_dividends as broker
    import platform_api_core as core
    try:
        if not broker.CONFIG.is_file():
            return None
        config = broker._enrollment()
        if config["contract"] != broker.AUTOMATIC_CONTRACT or config["automatic_initial_records"] is not True:
            return None
        import platform_commands as commands
        from broker_collection_plan import KST
        from broker_dividend_import import recorded_day
        import server_runtime
        from platform_api_core import APIError
        days = candidate_days(config["first_day"])
        result = {"status": "COMPLETE", "verified": 0, "stored": 0, "already_recorded": 0, "needs_review": 0}
        server = server_runtime.load()
        if server["writes_enabled"] is not True:
            raise ValueError("WRITER_REQUIRED")
        gate = server_runtime.writer_gate(server)
        deadline = time.monotonic() + 45
        for day in days:
            if result["stored"] >= 8 or time.monotonic() >= deadline:
                result["status"] = "ADMISSION_PENDING"; break
            try:
                with core.readonly_snapshot() as snapshot:
                    prior = recorded_day(snapshot.connection, config["account_uuid"], day)
                    if prior is not None and day < (datetime.now(KST).date()-timedelta(days=7)).isoformat():
                        result["already_recorded"] += 1
                        continue
                    prepared = broker.prepare(snapshot.connection, {"day": day}, preview_only=True)
                    token = core.record_state(snapshot.connection)["state_token"]
                result["verified"] += 1
                request = {"contract_version": 1, "command": broker.COMMAND,
                    "request_id": str(uuid.uuid5(uuid.UUID(config["account_uuid"]), "TOSS_DIVIDEND_INITIAL:" + day)),
                    "target": {"kind": "NEW"}, "expected_state_token": token, "expected_target_sha256": None,
                    "confirmed": True, "body": {"day": day, "expected_review_sha256": prepared["review_sha256"]}}
                commands.execute(server["owner_login"], request, writes_enabled=True, new_record_guard=gate.require_ready)
                result["stored"] += 1
            except APIError as error:
                if error.code == "BROKER_DAY_ALREADY_RECORDED":
                    result["already_recorded"] += 1
                elif error.code in {"BACKUP_NOT_READY", "OPTIONAL_MIGRATION_REQUIRED", "STALE_RECORD_STATE"}:
                    result["status"] = "ADMISSION_PENDING"; break
                else:
                    result["needs_review"] += 1
            except (ValueError, TypeError, KeyError):
                result["needs_review"] += 1
        if result["needs_review"] and result["status"] == "COMPLETE":
            result["status"] = "REVIEW_REQUIRED"
        return result
    except Exception:
        return {"status": "ADMISSION_PENDING", "reason_code": "BROKER_DIVIDEND_ADMISSION_REQUIRED"}
