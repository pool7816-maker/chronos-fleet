"""Explicit post-collection admission of verified initial Meritz settlements.

No I/O on import. This designated-writer worker uses the same command, receipt,
source recheck and 300-second backup gate as the authenticated API. Corrections
and cancellations always remain explicit reviewed commands.
"""
import uuid
import time


def settlement_collection_enabled(account_scope_sha256):
    import platform_broker_trades as broker
    try:
        if not broker.CONFIG.is_file():
            return False
        config = broker.read_enrollment()
        return config["automatic_initial_records"] is True and config["account_scope_sha256"] == account_scope_sha256
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return False


def post_verified_initials():
    import platform_broker_trades as broker
    try:
        if not broker.CONFIG.is_file():
            return None
        config = broker.read_enrollment()
        if config["automatic_initial_records"] is not True:
            return None
        from broker_meritz_api_source import load_api_reviews
        import broker_trade_import as importer
        import platform_api_core as core
        import platform_commands as commands
        import server_runtime
        reviews, held = load_api_reviews(config)
        server = server_runtime.load()
        if server["writes_enabled"] is not True:
            raise ValueError("WRITER_REQUIRED")
        gate = server_runtime.writer_gate(server)
        result = {"status": "COMPLETE", "verified": len(reviews), "stored": 0,
                  "already_recorded": 0, "needs_review": held}
        deadline = time.monotonic() + 60
        for review_id, (source, _) in reviews.items():
            if result["stored"] >= 16 or time.monotonic() >= deadline:
                result["status"] = "ADMISSION_PENDING"
                break
            if source["operation"] != "BROKER_MERITZ_TRADE_IMPORT":
                result["needs_review"] += 1
                continue
            with core.readonly_snapshot() as snapshot:
                con = snapshot.connection
                previous = importer.head(con, source["account_uuid"], source["event_key"])
                if previous is not None:
                    content = core.digest({key: source[key] for key in importer._ECONOMIC})
                    if (content != previous["content_sha256"]
                            or previous["source"]["operation"] == "BROKER_MERITZ_TRADE_VOID"):
                        result["needs_review"] += 1
                    else:
                        result["already_recorded"] += 1
                    continue
                prepared = broker.prepare(con, source["operation"], {"review_id": review_id,
                    "reason": "API 실제 USD 결제·예수금 변동·RP 대조"}, preview_only=True)
                token = core.record_state(con)["state_token"]
            request_id = str(uuid.uuid5(uuid.UUID(config["account_uuid"]), "MERITZ_INITIAL:" + source["event_key"]))
            request = {"contract_version": 1, "command": source["operation"], "request_id": request_id,
                       "target": {"kind": "NEW"}, "expected_state_token": token, "expected_target_sha256": None,
                       "confirmed": True, "body": {"review_id": review_id,
                       "reason": "API 실제 USD 결제·예수금 변동·RP 대조", "expected_review_sha256": prepared["review_sha256"]}}
            commands.execute(server["owner_login"], request, writes_enabled=True, new_record_guard=gate.require_ready)
            result["stored"] += 1
        if result["needs_review"] and result["status"] == "COMPLETE":
            result["status"] = "REVIEW_REQUIRED"
        return result
    except Exception:
        # Do not erase a committed collection or disclose broker rows/keys.
        # Durable heads are rechecked before every later admission attempt.
        return {"status": "ADMISSION_PENDING", "reason_code": "BROKER_LEDGER_ADMISSION_REQUIRED"}


def post_all_verified_initials():
    from broker_dividend_worker import post_verified_dividends
    from broker_toss_trade_worker import post_verified_initials as post_toss
    from broker_fx_worker import post_verified_initials as post_fx
    results = {"meritz_trades": post_verified_initials(), "toss_dividends": post_verified_dividends(),
               "toss_trades": post_toss(), 'fx_days': post_fx()}
    values = [value for value in results.values() if value is not None]
    if not values:
        return None
    status = ("ADMISSION_PENDING" if any(v["status"] == "ADMISSION_PENDING" for v in values) else
              "REVIEW_REQUIRED" if any(v["status"] == "REVIEW_REQUIRED" for v in values) else "COMPLETE")
    return {"status": status, **{key: sum(v.get(key, 0) for v in values)
            for key in ("verified", "stored", "already_recorded", "needs_review")}, "workers": results}
