"""Synthetic excerpts only; no actual monthly observation is collected or saved."""
from datetime import date
import hashlib
import json
import socket
import sqlite3

import pytest

from manual_source_review import MAX_TEXT_BYTES, review_excerpt, supported_indicators

DAY = date(2026, 11, 1)
MFG = "ISM_MANUFACTURING"
SVC = "ISM_SERVICES"
FMS = "BofA_FMS_CASH"
TEXT = "October 2026 ISM Manufacturing PMI: 48.9"


def body(text=TEXT, keyword=MFG, month="2026-10"):
    return {"keyword": keyword, "text": text, "observation_month": month,
            "expected_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


@pytest.mark.parametrize("keyword,text,value", [
    (MFG, TEXT, 48.9),
    (SVC, "October 2026 ISM Services PMI: 52.4", 52.4),
    (MFG, "October 2026 ISM report\nThe October Manufacturing PMI® registered 48.9 percent, up from 48.5.", 48.9),
    (SVC, "October 2026 ISM report\nServices PMI was 52.4 percent.", 52.4),
    (FMS, "October 2026 BofA Global Fund Manager Survey\nAverage cash balances fell to 4.2% from 4.3%.", 4.2),
    (FMS, "2026년 10월 BofA 글로벌 펀드매니저 설문\n평균 현금 비중: 4.2%", 4.2),
    (MFG, "2026년 10월 ISM 제조업 PMI: 48.9", 48.9),
    (SVC, "2026-10 ISM 서비스업 PMI는 52.4", 52.4),
    (FMS, "October 2026 Bank of America Global FMS\nCash levels stood at 4.2 percent.", 4.2),
])
def test_current_clause_exact_month_and_value(keyword, text, value):
    result = review_excerpt(body(text, keyword), as_of=DAY)
    assert result["state"] == "CANDIDATE"
    candidate = result["candidate"]
    assert candidate["value"] == value and candidate["observation_month"] == "2026-10"
    assert all(candidate[k] is None for k in ("observation_date", "publication_at", "retrieved_at"))
    assert result["source_sha256"] in candidate["source_ref"]
    assert text.splitlines()[-1] in candidate["evidence_text"]
    assert result == review_excerpt(body(text, keyword), as_of=DAY)
    assert all(result[k] is False for k in ("source_authenticity_verified", "automatic_collection",
                                           "database_used", "database_written", "external_network_used"))


@pytest.mark.parametrize("text,keyword,state", [
    ("ISM Manufacturing PMI: 48.9", MFG, "PERIOD_REQUIRED"),
    ("October ISM Manufacturing PMI: 48.9", MFG, "PERIOD_REQUIRED"),
    ("September 2026 ISM Manufacturing PMI: 48.9", MFG, "PERIOD_MISMATCH"),
    ("October 2026 ISM report\nThe September Manufacturing PMI registered 48.9 percent.", MFG, "PERIOD_MISMATCH"),
    ("October 2026 and September 2026 ISM Manufacturing PMI: 48.9", MFG, "PERIOD_MISMATCH"),
    ("October 2026 Manufacturing PMI: 48.9", MFG, "SOURCE_REQUIRED"),
    ("October 2026 ISM and S&P Manufacturing PMI: 48.9", MFG, "SOURCE_REQUIRED"),
    ("October 2026 BofA Fund Manager Survey\nCash balances: 4.2%", FMS, "SOURCE_REQUIRED"),
    ("October 2026 BofA Global Fund Manager Survey\nCash balances: 25.1%", FMS, "VALUE_INVALID"),
    ("October 2026 BofA Global FMS\nCash balances: 0.042", FMS, "VALUE_INVALID"),
    ("October 2026 BofA Global FMS\nCash balances: 4.2%p", FMS, "VALUE_INVALID"),
    ("October 2026 ISM Manufacturing PMI: 101", MFG, "VALUE_INVALID"),
    ("October 2026 ISM Manufacturing PMI: 48.9 percentage points", MFG, "VALUE_INVALID"),
    ("October 2026 ISM Manufacturing PMI forecast: 48.9", MFG, "NO_MATCH"),
    ("October 2026 ISM Manufacturing PMI: 48.9 expected", MFG, "NO_MATCH"),
    ("October 2026 ISM Manufacturing Employment Index: 48.9", MFG, "NO_MATCH"),
    ("October 2026 ISM Services PMI: 52.4", MFG, "NO_MATCH"),
    ("2026-10-01 ISM Manufacturing PMI: 48.9", MFG, "PERIOD_REQUIRED"),
    ("2026년 10월 1일 ISM 제조업 PMI: 48.9", MFG, "PERIOD_REQUIRED"),
    ("October 2026 ISM report\n\nManufacturing PMI: 48.9", MFG, "SOURCE_REQUIRED"),
    (TEXT + "\n" + TEXT, MFG, "AMBIGUOUS"),
    (TEXT + "\nSeptember 2026 ISM Manufacturing PMI: 48.5", MFG, "PERIOD_MISMATCH"),
    ("October 2026 BofA Global FMS\nCash levels: 4.2% in September", FMS, "PERIOD_MISMATCH"),
    ("October 2026 BofA Global FMS\nNet cash allocation: 20%", FMS, "NO_MATCH"),
    ("October 2026 BofA Global FMS\nCash allocation: 10% of respondents", FMS, "NO_MATCH"),
    ("October 2026 ISM forecast\nManufacturing PMI: 48.9", MFG, "NO_MATCH"),
    ("October 2026 ISM Manufacturing PMI: 48.9 / 49.0", MFG, "VALUE_INVALID"),
    ("October 2026 BofA Global FMS\nCash balances: 4.2% or 4.3%", FMS, "VALUE_INVALID"),
    ("October 2026 ISM Non-Manufacturing PMI: 52.4", MFG, "NO_MATCH"),
    ("October 2026 ISM Non Manufacturing PMI: 52.4", MFG, "NO_MATCH"),
])
def test_ambiguity_forecast_unit_prior_and_date_fail_closed(text, keyword, state):
    result = review_excerpt(body(text, keyword), as_of=DAY)
    assert result["state"] == state and result["candidate"] is None


@pytest.mark.parametrize("changes", [
    {"keyword": "Bull-Bear Spread"}, {"keyword": "ATLANTA_WAGE"}, {"keyword": []},
    {"observation_month": "2026-12"}, {"observation_month": "2026-1"},
    {"observation_month": "2026-10-01"}, {"observation_month": None},
    {"text": TEXT + " changed"}, {"expected_sha256": "0" * 64},
    {"expected_sha256": None}, {"text": None}, {"extra": "arbitrary"},
])
def test_changed_source_or_invalid_request_rejected(changes):
    with pytest.raises(ValueError):
        review_excerpt({**body(), **changes}, as_of=DAY)


@pytest.mark.parametrize("text", [" ", "x" * (MAX_TEXT_BYTES + 1), "한" * 12000,
                                        "x\n" * 401, "x" * 2001, TEXT + "\x00", "\ud800"],
                         ids=["empty", "chars", "utf8-bytes", "lines", "line-length", "control", "surrogate"])
def test_source_resource_and_unicode_bounds(text):
    value = {**body(), "text": text}
    with pytest.raises(ValueError):
        review_excerpt(value, as_of=DAY)


def test_pure_review_opens_neither_database_nor_socket(monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("source input assistance must not perform I/O")
    monkeypatch.setattr(socket, "socket", forbid)
    monkeypatch.setattr(sqlite3, "connect", forbid)
    assert review_excerpt(body(), as_of=DAY)["candidate"]["value"] == 48.9
    assert {s.keyword for s in supported_indicators()} == {MFG, SVC, FMS}


def test_api_preview_needs_owner_and_origin_but_not_db_writer_or_ack(monkeypatch):
    import database
    from platform_api import AccessPolicy, create_app
    from tests.test_platform_api import OWNER, ORIGIN, asgi, write_headers
    def forbid(*args, **kwargs):
        pytest.fail("preview must not access DB or gate")
    monkeypatch.setattr(database, "get_connection", forbid)
    monkeypatch.setattr(sqlite3, "connect", forbid)
    app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=False)
    path = "/api/v1/manual-source-preview"
    raw = json.dumps(body()).encode()
    status, headers, data = asgi(app, path, "POST", write_headers(), raw)
    assert status == 200 and json.loads(data)["state"] == "CANDIDATE"
    assert headers[b"cache-control"] == b"no-store"
    assert asgi(app, path, "POST", [], raw)[0] == 401
    for missing in (b"origin", b"content-type", b"x-chronos-confirm"):
        assert asgi(app, path, "POST", [h for h in write_headers() if h[0] != missing], raw)[0] == 403
    assert asgi(app, path, "POST", write_headers(), b'{"text":1,"text":2}')[0] == 422
    assert asgi(app, path, "POST", write_headers(), b'{"text":NaN}')[0] == 422
    assert asgi(app, path, "POST", write_headers(), b"x" * 65537)[0] == 413
    assert asgi(app, path, "POST", write_headers(), json.dumps({**body(), "expected_sha256": "0"*64}).encode())[0] == 422


def test_user_selected_evidence_survives_existing_audit_and_exact_replay(temp_db, monkeypatch):
    import database
    import analyzers.mutation_sync as sync
    from tests.test_platform_observation_commands import example, save
    monkeypatch.setattr(sync, "synchronize_policy_dependents", lambda: {"status": "complete"})
    candidate = review_excerpt(body(), as_of=DAY)["candidate"]
    request = example(keyword=MFG, value=candidate["value"], provenance={k: candidate[k] for k in
        ("observation_date", "publication_at", "retrieved_at", "source_ref", "unknown_reason")})
    # example's default target is AAII; use the actual selected key and fresh target CAS.
    from tests.test_platform_portfolio_commands import request as make_request
    target = {**request["target"], "keyword": MFG}
    request = make_request("MANUAL_OBSERVATION_SET", target, request["body"])
    first = save(request)
    assert first["receipt"]["saved"] and save(request)["replayed"]
    import platform_portfolio_commands as manage
    result = manage.read_target(target)["value"]
    assert result["rows"][0]["value"] == 48.9
    assert result["provenance"]["source_ref"] == candidate["source_ref"]
    assert result["provenance"]["observation_date"] is None
    assert result["provenance_state"] == "USER_DECLARED_NOT_SOURCE_VERIFIED"


def test_streamlit_explicit_preview_has_no_default_selection_or_saving(monkeypatch):
    from streamlit.testing.v1 import AppTest
    def forbid(*args, **kwargs):
        pytest.fail("preview UI must not connect to a DB")
    monkeypatch.setattr(sqlite3, "connect", forbid)
    app = AppTest.from_string("from datetime import date\nfrom ui.manual_source_review_panel import render_manual_source_review\nrender_manual_source_review(date(2026,11,1))").run()
    assert not app.exception and app.selectbox[0].value is None and app.date_input[0].value is None
    app.selectbox[0].set_value(MFG)
    app.date_input[0].set_value(date(2026, 10, 15))
    app.text_area[0].set_value(TEXT)
    app.button[0].click().run()
    assert not app.exception and app.metric[0].value == "48.9 지수"
    assert len(app.button) == 1  # Analysis only; the API_ONLY writer stays in the shared app.
