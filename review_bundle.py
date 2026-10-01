"""Offline, single-snapshot review exports. Importing this module does no I/O."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3

from numeric_utils import finite_or_none

SCHEMA = "chronos.review_bundle.v1"
MAX_HISTORY_ROWS = 50000
# Units describe persisted values, not implied execution conventions.
UNITS = {"VIX": "index", "VIX3M": "index", "MOVE": "index", "SKEW": "index",
         "TNX": "percent", "HY_SPREAD": "percentage_points", "IG_SPREAD": "percentage_points",
         "T10Y2Y": "percentage_points", "T10YIE": "percent", "SAHM_RULE": "percentage_points",
         "ICSA": "persons", "UMCSENT": "index", "CPI_HEADLINE": "index", "CPI_CORE": "index",
         "TRIM_CPI_YOY": "percent"}
CADENCES = {"VIX": "daily", "VIX3M": "daily", "MOVE": "daily", "SKEW": "daily",
            "TNX": "daily", "HY_SPREAD": "daily", "IG_SPREAD": "daily", "T10Y2Y": "daily",
            "T10YIE": "daily", "SAHM_RULE": "monthly", "UMCSENT": "monthly",
            "CPI_HEADLINE": "monthly", "CPI_CORE": "monthly", "TRIM_CPI_YOY": "monthly", "ICSA": "weekly"}


def strict_json(raw: bytes | str) -> dict:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("DUPLICATE_JSON_KEY")
            result[key] = value
        return result
    def bad(value):
        raise ValueError("NONFINITE_JSON_NUMBER")
    obj = json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)
    json.dumps(obj, allow_nan=False)
    if not isinstance(obj, dict):
        raise ValueError("JSON_OBJECT_REQUIRED")
    return obj


def json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
            + "\n").encode("utf-8")


@contextmanager
def read_snapshot(path: Path):
    """Existing DB only; SQLite read transaction, never bootstrap/migrate/collect."""
    path = Path(path).resolve(strict=True)
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        # Establish the snapshot before any supplied reader can observe another revision.
        con.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
        yield con
    finally:
        con.rollback()
        con.close()


def _rows(con, sql, params=()):
    cur = con.execute(sql, params)
    keys = [col[0] for col in cur.description]
    return [dict(zip(keys, row)) for row in cur.fetchall()]


def capture_inputs(con, *, today: str, history_days: int = 400) -> dict:
    """All DB consumers join this connection. Does not run the live regime engine."""
    if type(history_days) is not int or not 1 <= history_days <= 3660:
        raise ValueError("history_days must be 1..3660")
    from database import (load_authoritative_portfolio_snapshot,
                          load_latest_strategy_policy_snapshot, load_cash_ledger_evidence,
                          load_latest_strategy_cash_reconciliation, satellite_theme_map,
                          load_latest_user_investment_constraints, get_trade_revision)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    required = {"market_indicators", "indicator_meta", "portfolio_snapshot_meta",
                "portfolio_daily_state", "portfolio_holdings", "trades", "strategy_policy_snapshot"}
    if missing := required - tables:
        raise ValueError("MISSING_SCHEMA:" + ",".join(sorted(missing)))
    start = (date.fromisoformat(today) - timedelta(days=history_days)).isoformat()
    rows = _rows(con, """
        SELECT m.date AS materialization_date, m.keyword, m.value,
               i.source, i.source_series, i.observation_date, i.retrieved_at,
               i.run_id, i.fetch_status, i.derivation_version, i.inputs_json
        FROM market_indicators m LEFT JOIN indicator_meta i
          ON i.date=m.date AND i.keyword=m.keyword
        WHERE m.date>=? AND m.date<=?
        ORDER BY m.date DESC, m.keyword LIMIT ?
    """, (start, today, MAX_HISTORY_ROWS + 1))
    if len(rows) > MAX_HISTORY_ROWS:
        raise ValueError("HISTORY_ROW_LIMIT")
    runs = _rows(con, """SELECT run_id, materialization_date, status, finished_at
                         FROM collection_run WHERE materialization_date<=?
                         ORDER BY finished_at DESC LIMIT 10""", (today,)) if "collection_run" in tables else []
    macro = _rows(con, "SELECT * FROM regime_log WHERE date<=? ORDER BY date DESC LIMIT 1",
                  (today,)) if "regime_log" in tables else []
    from decision_journal import read_optional_events
    decisions = read_optional_events(con, date_from=start, date_to=today, limit=1000)
    evidence_items, evidence_bytes = [], 0
    from decision_evidence import read as read_evidence
    for event in decisions["events"]:
        if event.get("context_at_recording", {}).get("evidence"):
            evidence = read_evidence(con, event["event_id"])
            evidence_bytes += len(json_bytes(evidence))
            if evidence_bytes > 16_000_000:
                raise ValueError("EVIDENCE_EXPORT_SIZE_LIMIT: narrow the history period")
            evidence_items.append(evidence)
    return {
        "today": today, "history_start": start, "market_rows": rows, "collection_runs": runs,
        "trade_revision": get_trade_revision(con),
        "portfolio": load_authoritative_portfolio_snapshot(connection=con),
        "policy": load_latest_strategy_policy_snapshot(connection=con),
        "cash_evidence": load_cash_ledger_evidence(connection=con),
        "cash_reconciliation": load_latest_strategy_cash_reconciliation(connection=con),
        "user_constraints": load_latest_user_investment_constraints(connection=con),
        "satellite_themes": satellite_theme_map(con),
        "buffer_states": _rows(con, "SELECT * FROM hysteresis_state WHERE date<=? AND date>=?",
                               (today, start)) if "hysteresis_state" in tables else [],
        "stored_regime": macro[0] if macro else None,
        "decision_journal": decisions,
        "decision_evidence": {"state": "AVAILABLE" if evidence_items else "EMPTY", "items": evidence_items, "execution_authority": False},
    }


def indicator_evidence(row: dict, today: str, *, max_age: int | None, recorded_state=None) -> dict:
    value = finite_or_none(row.get("value"))
    observed = row.get("observation_date")
    reasons = []
    if value is None:
        reasons.append("MISSING_OR_NONFINITE_VALUE")
    if row.get("fetch_status") != "ok":
        reasons.append("LINEAGE_NOT_OK")
    if not row.get("source") or str(row["source"]).lower() == "unknown":
        reasons.append("SOURCE_UNKNOWN")
    try:
        a, z = date.fromisoformat(str(observed)), date.fromisoformat(today)
        if a > z:
            raise ValueError("future observation")
        # Existing non-price indicator contract counts weekdays, not publication lag as daily.
        weeks, remainder = divmod((z - a).days, 7)
        age = weeks * 5 + sum((a + timedelta(days=n)).weekday() < 5 for n in range(1, remainder + 1))
    except (TypeError, ValueError):
        age = None
        reasons.append("OBSERVATION_DATE_UNKNOWN_OR_INVALID")
    if max_age is None:
        reasons.append("FRESHNESS_LIMIT_UNSET")
    elif age is not None and age > max_age:
        reasons.append("STALE")
    if row["keyword"] not in UNITS:
        reasons.append("UNIT_UNREGISTERED")
    # Calendar freshness is not flatline/source authenticity certification.
    usable = not reasons
    return {
        "keyword": row["keyword"], "value": value, "unit": UNITS.get(row["keyword"]),
        "materialization_date": row.get("materialization_date"), "observation_date": observed,
        "retrieved_at": row.get("retrieved_at"), "available_at": None,
        "available_at_basis": "NOT_STORED_NO_BACKFILL",
        "source": row.get("source"), "source_series": row.get("source_series"),
        "run_id": row.get("run_id"), "fetch_status": row.get("fetch_status"),
        "derivation_version": row.get("derivation_version"), "inputs_json": row.get("inputs_json"),
        "cadence": CADENCES.get(row["keyword"], "UNREGISTERED"),
        "age_weekdays": age, "max_age_weekdays": max_age,
        "quality": "OK" if usable else "NA", "quality_reasons": reasons,
        "dependent_status": recorded_state["state"] if usable and recorded_state else "NA",
        "state_basis": "RECORDED_STATE_SAME_DATE" if usable and recorded_state else "NOT_VERIFIED",
        "recorded_state": recorded_state,
        "unit_verified": row["keyword"] in UNITS,
        "source_authenticity_verified": False, "flatline_check_performed": False,
    }


def market_text(rows: list[dict], *, history=False) -> bytes:
    lines = ["크로노스 시장 " + ("이력" if history else "현황"),
             "연구 참고 · 주문 권한 없음 · 클라우드 동기화 미확인",
             "NA는 미검증/누락/오래된 자료입니다. 정상·낮은 위험을 뜻하지 않습니다.",
             "저장일 | 지표 | 값 | 단위 | 관측일 | 확보 시각 | 품질 | 기록 상태 | 사유"]
    for row in rows:
        value = "NA" if row["value"] is None else f'{row["value"]:.6g}'
        lines.append(" | ".join(str(v or "미확인") for v in (
            row["materialization_date"], row["keyword"], value, row["unit"],
            row["observation_date"], row["retrieved_at"], row["quality"],
            row["dependent_status"], ",".join(row["quality_reasons"]) or "기준일 검사 통과")))
    return ("\n".join(lines) + "\n").encode("utf-8")


def portfolio_text(portfolio: dict) -> bytes:
    def number(value):
        return "미확인" if finite_or_none(value) is None else f"{float(value):,.4f}"
    lines = ["크로노스 포트폴리오 · 연구 참고 · 주문 권한 없음",
             "품질: " + portfolio["status"], "클라우드 동기화 미확인"]
    if portfolio["status"] == "OK":
        lines += ["정책: " + str(portfolio["policy_version"]),
                  "정책 기준일: " + str(portfolio["as_of_date"]),
                  "현금 포함 총 평가액(USD): " + number(portfolio["total_value_usd"]),
                  "USD 현금: " + number(portfolio["cash_value_usd"]),
                  "SGOV: " + number(portfolio["sgov_value_usd"]),
                  "CASH_EQUIV(현금+SGOV): " + number(portfolio["cash_equiv_value_usd"]),
                  "", "보유 | 현재(%) | 개별 목표(%)"]
        lines += [r["ticker"] + " | " + number(r["current_pct"]) + " | " +
                  (number(r["target_pct"]) if r["target_pct"] is not None else "개별 목표 없음")
                  for r in portfolio["holdings"]]
        lines += ["", "정책 버킷 | 현재(%) | 목표 | Hard Floor | Soft Min | Soft Max | Hard Cap | 유효 Cap | 검토 방향"]
        for row in portfolio["band_rows"]:
            lines.append(" | ".join([row["display_label"],
                          *[number(row.get(k)) for k in ("current_pct", "target_pct", "hard_floor_pct",
                            "soft_min_pct", "soft_max_pct", "hard_cap_pct", "effective_hard_cap_pct")],
                          str(row["status"]["label"])]))
        lines += ["QQQM과 위성은 하나의 성장 버킷입니다. 위성별 목표를 만들지 않습니다.",
                  "이 표의 검토 방향은 주문서가 아닙니다. 최신 판단 패킷과 사용자 확인이 필요합니다."]
    else:
        lines.append(str(portfolio.get("reason") or "현재 정책·회계 자료를 확인할 수 없습니다."))
    return ("\n".join(lines) + "\n").encode("utf-8")


def build_bundle(inputs: dict, *, created_at: str, code_revision: str,
                 reference_hashes: dict | None = None) -> dict[str, bytes]:
    from config import DATA_QUALITY, ADAPTIVE_GROWTH_POLICY
    from analyzers.cash_accounting import build_cash_accounting_for_market_values, overlay_cash_on_policy_snapshot
    from analyzers.portfolio_policy_view import project_portfolio_policy_evidence
    from analyzers.user_constraints import normalize_user_constraints
    from research_topics import TOPIC_VERSION, topic_options
    clock = datetime.fromisoformat(created_at)
    if clock.tzinfo is None:
        raise ValueError("created_at requires timezone")
    limits = {**DATA_QUALITY["critical"], **DATA_QUALITY["core"]}
    rows = inputs["market_rows"]
    latest_day = max((r["materialization_date"] for r in rows), default=None)
    by_keyword = {r["keyword"]: r for r in rows if r["materialization_date"] == latest_day}
    states = {(r["date"], r["indicator"]): r for r in inputs.get("buffer_states", [])}
    keys = sorted(set(r["keyword"] for r in rows) | (set(limits) - {"QQQ_PRICE"}))
    current = []
    for key in keys:
        row = by_keyword.get(key, {"keyword": key, "materialization_date": latest_day})
        evidence = indicator_evidence(row, inputs["today"], max_age=limits.get(key),
                                      recorded_state=states.get((latest_day, key)))
        # Last valid is a separate historical object; never becomes the missing current value.
        prior = None
        for past in rows:
            if past["keyword"] != key or past["materialization_date"] == latest_day:
                continue
            candidate = indicator_evidence(past, past["materialization_date"], max_age=limits.get(key))
            if candidate["quality"] == "OK":
                prior = candidate
                break
        evidence["last_valid"] = prior
        current.append(evidence)
    auth, policy = inputs["portfolio"], inputs.get("policy")
    if not policy:
        portfolio = {"status": "BLOCKED_POLICY_SNAPSHOT"}
    elif policy.get("policy_version") != ADAPTIVE_GROWTH_POLICY["policy_version"]:
        portfolio = {"status": "BLOCKED_POLICY_VERSION"}
    else:
        values = {r["ticker"]: r["market_value_usd"] for r in auth.get("daily_rows", [])
                  if finite_or_none(r.get("market_value_usd")) is not None}
        view = build_cash_accounting_for_market_values(values, portfolio_date=auth.get("date"),
                    evidence=inputs["cash_evidence"], reconciliation=inputs["cash_reconciliation"])
        view["portfolio"] = auth
        projected = overlay_cash_on_policy_snapshot(policy, view,
                    user_constraints=normalize_user_constraints(inputs["user_constraints"]),
                    satellite_theme_by_ticker=inputs["satellite_themes"])
        portfolio = project_portfolio_policy_evidence(auth.get("daily_rows", []), projected)
        portfolio["transition_plan"] = projected.get("transition_plan")
    portfolio.update({"schema_version": SCHEMA, "execution_authority": False,
                      "trade_revision": inputs["trade_revision"], "captured_at": created_at})
    market = {"schema_version": SCHEMA, "captured_at": created_at,
              "materialization_date": latest_day, "indicators": current,
              "production_policy": {"policy_version": policy.get("policy_version") if policy else None,
                                    "as_of_date": policy.get("as_of_date") if policy else None,
                                    "market_state": policy.get("market_state") if policy else None,
                                    "status": "STORED_SNAPSHOT_NOT_RECOMPUTED",
                                    "is_current_execution_state": False, "data_dependencies_verified": False},
              "macro_review": {"status": "STORED_NOT_RECOMPUTED", "observation": inputs.get("stored_regime")},
              "shadow_deployment": {"status": "NOT_EVALUATED", "execution_authority": False}}
    history = [indicator_evidence(r, r["materialization_date"], max_age=limits.get(r["keyword"]),
                recorded_state=states.get((r["materialization_date"], r["keyword"]))) for r in reversed(rows)]
    context = {"schema_version": SCHEMA, "execution_authority": False,
               "topic_version": TOPIC_VERSION, "topics": topic_options(),
               "purpose": "HISTORICAL_RESEARCH_CONTEXT", "latest_decision_packet_required_for_execution": True,
               "journal_default_counts": {"weekly": 1, "monthly": 1, "quarterly": 1},
               "policy_config": ADAPTIVE_GROWTH_POLICY, "semantic_completeness_verified": False}
    files = {"market.json": json_bytes(market), "portfolio.json": json_bytes(portfolio),
             "research_context.json": json_bytes(context),
             "market_history.jsonl": b"".join(json.dumps(r, ensure_ascii=False, allow_nan=False,
                                     sort_keys=True).encode("utf-8") + b"\n" for r in history)}
    files["decision_journal.json"] = json_bytes(inputs.get("decision_journal", {
        "state": "NOT_CAPTURED", "events": [], "execution_authority": False}))
    files["decision_evidence.json"] = json_bytes(inputs.get("decision_evidence", {"state": "NOT_CAPTURED", "items": [], "execution_authority": False}))
    files["market.txt"] = market_text(current)
    files["market_history.txt"] = market_text(history, history=True)
    files["portfolio.txt"] = portfolio_text(portfolio)
    files["research_context.txt"] = ("크로노스 연구 문맥 · 주문 권한 없음\n"
        "최신 주간·월간·분기 각 1개를 기본 참고합니다. 원문 전체 확인을 뜻하지 않습니다.\n"
        "생산 판단, 거시 검토, 그림자 배치를 분리합니다. 새 기회·배치 알고리즘은 이번 묶음에 없습니다.\n"
        "주제 사전: " + ", ".join(t["label"] for t in topic_options()) + "\n"
        "정책·설정·방법론의 버전과 해시는 manifest.json 및 research_context.json에 있습니다.\n"
        "공개 시각이 없는 자료는 미확인으로 보존하며 과거에 알고 있었다고 소급하지 않습니다.\n"
        "연구 결과로 주문하려면 최신 DecisionPacket·canonical plan과 사용자 승인이 필요합니다.\n"
        ).encode("utf-8")
    manifest = {"schema_version": SCHEMA, "created_at": created_at, "code_revision": code_revision,
                "snapshot": {"trade_revision": inputs["trade_revision"], "market_date": latest_day,
                             "portfolio_date": auth.get("date"), "policy_date": policy.get("as_of_date") if policy else None,
                             "history_start": inputs["history_start"], "collection_runs": inputs["collection_runs"]},
                "reference_hashes": reference_hashes or {}, "execution_authority": False,
                "publication": "LOCAL_ONLY", "cloud_synced": False,
                "files": {name: {"sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw)}
                          for name, raw in files.items()}}
    files["manifest.json"] = json_bytes(manifest)
    return files


def capture_current_bundle(*, history_days: int = 400, require_clean: bool = False) -> dict[str, bytes]:
    """Explicit user action only. No provider/collector/DDL or filesystem writes."""
    import subprocess
    from datetime import timezone
    from database import require_database_path, kst_today
    root = Path(__file__).resolve().parent
    references = ("config.py", "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md",
                  "docs/METHODOLOGY_DIGEST.md", "docs/THRESHOLDS.md")
    def reference_hashes():
        return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in references}
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, check=True, timeout=10,
                              capture_output=True, text=True).stdout.strip()
    hashes = reference_hashes()
    revision, dirty = git("rev-parse", "HEAD"), git("status", "--porcelain")
    if require_clean and dirty:
        raise ValueError("publish requires a clean committed checkout")
    captured_at = datetime.now(timezone.utc).isoformat()
    today = kst_today().isoformat()
    with read_snapshot(Path(require_database_path(write=False))) as con:
        inputs = capture_inputs(con, today=today, history_days=history_days)
    files = build_bundle(inputs, created_at=captured_at, code_revision=revision, reference_hashes=hashes)
    if hashes != reference_hashes() or revision != git("rev-parse", "HEAD") or today != kst_today().isoformat():
        raise ValueError("capture context changed; retry")
    manifest = strict_json(files["manifest.json"])
    manifest["working_tree_dirty"] = bool(dirty)
    files["manifest.json"] = json_bytes(manifest)
    return files


def bundle_zip(files: dict[str, bytes]) -> bytes:
    """In-memory download only; no local or cloud publication."""
    from io import BytesIO
    from zipfile import ZipFile, ZIP_DEFLATED
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
    return output.getvalue()


def publish_bundle(files: dict[str, bytes], output: Path) -> dict:
    """Explicit new-folder export; manifest is the completion marker, written last."""
    output = Path(output)
    if not output.is_absolute() or not output.parent.is_dir():
        raise ValueError("absolute output with an existing parent required")
    if output.is_symlink() or output.exists():
        raise FileExistsError("output must not exist")
    if getattr(output.parent, "is_junction", lambda: False)() or output.parent.is_symlink():
        raise ValueError("linked output parent forbidden")
    manifest = strict_json(files["manifest.json"])
    if manifest.get("schema_version") != SCHEMA or manifest.get("execution_authority") is not False:
        raise ValueError("invalid bundle manifest")
    if set(files) != set(manifest["files"]) | {"manifest.json"}:
        raise ValueError("manifest file set mismatch")
    for name, spec in manifest["files"].items():
        if Path(name).name != name or name in {".", ".."} or "/" in name or "\\" in name:
            raise ValueError("invalid bundle filename")
        if len(files[name]) != spec["size_bytes"] or hashlib.sha256(files[name]).hexdigest() != spec["sha256"]:
            raise ValueError("bundle hash mismatch")
    output.mkdir()  # atomic non-overwrite claim
    for name in manifest["files"]:
        with (output / name).open("xb") as f:
            f.write(files[name])
        if (output / name).read_bytes() != files[name]:
            raise ValueError("export readback mismatch; manifest absent")
    with (output / "manifest.json").open("xb") as f:
        f.write(files["manifest.json"])
    return {"status": "LOCAL_EXPORT_COMPLETE", "output": str(output), "cloud_synced": False}
