import json
from pathlib import Path
import subprocess

import pytest

from advisor.contracts import AdvisorRequest, finalize_decision_packet
from advisor.context_envelope import build_context_envelope
from advisor.errors import AdvisorErrorCode
from advisor.model_policy import CODEX_SUBSCRIPTION_MODEL
from advisor.providers.codex_subscription import (
    CodexSubscriptionError,
    CodexSubscriptionProvider,
    _subscription_env,
    _validate_tax_basis_language,
    render_structured_response,
)


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "advisor" / "schemas" / "advisor_response_v3.json"


def _packet():
    return finalize_decision_packet(
        {
            "question": {"raw": "현재 상태"},
            "authority": {
                "production": {"policy_version": "legacy_v5"},
                "destination": {"policy_version": "adaptive_growth_v2"},
            },
            "data_quality": {"level": "ok"},
            "market": {"market_state": "Green"},
            "portfolio": {"cash": {"settled_available_usd": 224.17}},
            "tactics": {"catalog": [], "expected_ids": []},
            "transition": {"automatic_promotion": False},
            "execution": {"state": "READY"},
            "methodology": {},
            "research": {},
            "evidence": [],
        },
        built_at="2026-08-10T21:00:00+09:00",
        as_of="2026-08-09",
    )


def _response():
    packet = _packet()
    return {
        "explanation": "생산 권위와 목적지 검토 상태를 분리해 판단해야 합니다.",
        "packet_id": packet["identity"]["packet_id"],
        "evidence_refs": [f"packet:{packet['identity']['packet_id']}"],
        "uncertainties": [],
    }


def _envelope(packet):
    return build_context_envelope(
        selected_context="[방법론] 전체 선택 문맥",
        context_meta={
            "sections": [{"섹션": "방법론", "분량(자)": "14"}],
            "built_at": "2026-08-10T20:59:00+09:00",
            "fingerprint": "ctx-test",
        },
        visible_messages=[{"role": "user", "content": "이전 질문"}],
        current_question="현재 상태",
        packet_identity=packet["identity"],
        built_at="2026-08-10T21:00:00+09:00",
    )


def _request(request_id="req-1", *, effort="high", schema=None):
    packet = _packet()
    return AdvisorRequest(
        request_id,
        packet,
        "현재 상태",
        schema or json.loads(SCHEMA.read_text(encoding="utf-8")),
        30,
        context_envelope=_envelope(packet),
        model=CODEX_SUBSCRIPTION_MODEL,
        reasoning_effort=effort,
    )


class FakeRunner:
    def __init__(self, *, tool_type=None, login="Logged in using ChatGPT"):
        self.calls = []
        self.tool_type = tool_type
        self.login = login

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if command[-2:] == ["login", "status"]:
            return subprocess.CompletedProcess(command, 0, self.login, "")
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "codex-cli 1.2.3", "")
        events = [
            {"type": "thread.started", "thread_id": "thread-test"},
            {"type": "turn.started"},
        ]
        if self.tool_type:
            events.append({
                "type": "item.completed",
                "item": {"type": self.tool_type, "id": "unsafe"},
            })
        events.extend([
            {
                "type": "item.completed",
                "item": {
                    "type": "agent_message",
                    "text": json.dumps(_response(), ensure_ascii=False),
                },
            },
            {"type": "turn.completed", "usage": {"input_tokens": 100}},
        ])
        stdout = "\n".join(json.dumps(event, ensure_ascii=False) for event in events)
        return subprocess.CompletedProcess(command, 0, stdout, "progress")


def _provider(tmp_path, runner):
    binary = tmp_path / "codex.exe"
    binary.write_text("stub", encoding="utf-8")
    return CodexSubscriptionProvider(
        binary,
        runner=runner,
        env={"OPENAI_API_KEY": "must-not-leak", "PATH": "test"},
        schema_path=SCHEMA,
    )


def test_probe_accepts_only_chatgpt_login(tmp_path):
    ready = _provider(tmp_path, FakeRunner()).probe()
    assert ready.health.value == "READY"
    assert ready.auth_mode.value == "subscription_native"

    api_key = _provider(
        tmp_path, FakeRunner(login="Logged in using an API key"))
    assert api_key.probe().health.value == "POLICY_UNVERIFIED"


def test_invoke_is_ephemeral_read_only_and_strips_api_keys(tmp_path):
    runner = FakeRunner()
    provider = _provider(tmp_path, runner)
    request = _request()

    response = provider.invoke(request)

    command, kwargs = runner.calls[-1]
    assert "--ephemeral" in command
    assert command[command.index("--sandbox") + 1] == "read-only"
    assert "--ignore-user-config" in command
    assert "--ignore-rules" in command
    assert "--strict-config" in command
    assert command[command.index("--model") + 1] == "gpt-5.6-sol"
    assert command[command.index("-c") + 1] == 'model_reasoning_effort="high"'
    assert "--json" in command
    assert command[-1] == "-"
    assert "complete request payload" in kwargs["input"]
    assert request.packet["identity"]["packet_id"] in kwargs["input"]
    assert '"decision_brief"' in kwargs["input"]
    assert '"decision_packet":{' not in kwargs["input"]
    assert "deterministic_facts" not in kwargs["input"]
    assert request.context_envelope["identity"]["envelope_id"] in kwargs["input"]
    assert "전체 선택 문맥" in kwargs["input"]
    assert "OPENAI_API_KEY" not in kwargs["env"]
    assert response.provider == "codex_subscription"
    assert response.model == "gpt-5.6-sol"
    assert response.usage["input_tokens"] == 100
    assert "생산 권위" in response.text
    assert "reasoning_effort=high" in response.warnings


def test_invoke_rejects_packet_identity_mismatch(tmp_path):
    class MismatchRunner(FakeRunner):
        def __call__(self, command, **kwargs):
            completed = super().__call__(command, **kwargs)
            if "exec" not in command:
                return completed
            events = [json.loads(line) for line in completed.stdout.splitlines()]
            for event in events:
                item = event.get("item") or {}
                if item.get("type") == "agent_message":
                    value = json.loads(item["text"])
                    value["packet_id"] = "dp_wrong"
                    item["text"] = json.dumps(value, ensure_ascii=False)
            return subprocess.CompletedProcess(
                command, 0,
                "\n".join(json.dumps(event, ensure_ascii=False) for event in events),
                "",
            )

    with pytest.raises(CodexSubscriptionError) as exc_info:
        _provider(tmp_path, MismatchRunner()).invoke(_request("req-mismatch"))
    assert exc_info.value.code is AdvisorErrorCode.FACT_MISMATCH


def test_invoke_rejects_numeric_order_claim_in_optional_explanation(tmp_path):
    class NumericClaimRunner(FakeRunner):
        def __call__(self, command, **kwargs):
            completed = super().__call__(command, **kwargs)
            if "exec" not in command:
                return completed
            events = [json.loads(line) for line in completed.stdout.splitlines()]
            for event in events:
                item = event.get("item") or {}
                if item.get("type") == "agent_message":
                    value = json.loads(item["text"])
                    value["explanation"] = "QLD 21주를 매도하면 됩니다."
                    item["text"] = json.dumps(value, ensure_ascii=False)
            return subprocess.CompletedProcess(
                command, 0,
                "\n".join(json.dumps(event, ensure_ascii=False) for event in events),
                "",
            )

    with pytest.raises(CodexSubscriptionError) as exc_info:
        _provider(tmp_path, NumericClaimRunner()).invoke(_request("req-number"))
    assert exc_info.value.code is AdvisorErrorCode.FACT_MISMATCH


@pytest.mark.parametrize("tool_type", [
    "command_execution", "file_change", "mcp_tool_call", "web_search",
])
def test_invoke_rejects_any_tool_activity(tmp_path, tool_type):
    provider = _provider(tmp_path, FakeRunner(tool_type=tool_type))
    request = _request("req-2")

    with pytest.raises(CodexSubscriptionError) as exc_info:
        provider.invoke(request)
    assert exc_info.value.code is AdvisorErrorCode.FORBIDDEN_ACTIVITY
    assert "forbidden tool activity" in (exc_info.value.technical_detail or "")


def test_subscription_environment_never_passes_provider_keys():
    clean = _subscription_env({
        "OPENAI_API_KEY": "a",
        "CODEX_API_KEY": "b",
        "ANTHROPIC_API_KEY": "c",
        "GEMINI_API_KEY": "d",
        "CHRONOS_DB_PATH": "secret-path",
        "PATH": "ok",
    })
    assert clean["PATH"] == "ok"
    assert all("KEY" not in key for key in clean)
    assert "CHRONOS_DB_PATH" not in clean


@pytest.mark.parametrize("bad_field", ["reference", "explanation", "uncertainties"])
def test_invoke_rejects_missing_sources_and_status_contradictions(tmp_path, monkeypatch, bad_field):
    value = _response()
    if bad_field == "reference":
        value["evidence_refs"].append("decision_brief.strategy_acceptance")
    elif bad_field == "explanation":
        value["explanation"] = "현재 시장은 Red입니다."
    else:
        value["uncertainties"] = ["현재 시장은 Red입니다."]
    monkeypatch.setattr(__name__ + "._response", lambda: value)
    with pytest.raises(CodexSubscriptionError) as exc_info:
        _provider(tmp_path, FakeRunner()).invoke(_request())
    assert exc_info.value.code is AdvisorErrorCode.FACT_MISMATCH
    assert "response." in exc_info.value.technical_detail


def test_invoke_rejects_schema_drift_before_exec(tmp_path):
    runner = FakeRunner()
    provider = _provider(tmp_path, runner)
    request = _request("req-schema", schema={"type": "object"})

    with pytest.raises(CodexSubscriptionError) as exc_info:
        provider.invoke(request)
    assert exc_info.value.code is AdvisorErrorCode.OUTPUT_SCHEMA_CHANGED
    assert "does not match v3 contract" in (exc_info.value.technical_detail or "")

    assert not any("exec" in command for command, _kwargs in runner.calls)


def test_invoke_passes_max_effort_for_high_stakes_request(tmp_path):
    runner = FakeRunner()
    response = _provider(tmp_path, runner).invoke(
        _request("req-max", effort="max"))

    command, _kwargs = runner.calls[-1]
    assert command[command.index("-c") + 1] == 'model_reasoning_effort="max"'
    assert "reasoning_effort=max" in response.warnings


def test_invoke_fails_closed_without_context_envelope(tmp_path):
    provider = _provider(tmp_path, FakeRunner())
    packet = _packet()
    request = AdvisorRequest(
        "req-no-context",
        packet,
        "현재",
        json.loads(SCHEMA.read_text(encoding="utf-8")),
        30,
        model=CODEX_SUBSCRIPTION_MODEL,
        reasoning_effort="high",
    )

    with pytest.raises(CodexSubscriptionError) as exc_info:
        provider.invoke(request)
    assert exc_info.value.code is AdvisorErrorCode.CONTEXT_INCOMPLETE


def test_timeout_reports_progress_and_never_retries(tmp_path):
    class TimeoutRunner(FakeRunner):
        def __call__(self, command, **kwargs):
            if "exec" not in command:
                return super().__call__(command, **kwargs)
            self.calls.append((command, kwargs))
            partial = '\n'.join([
                json.dumps({"type": "thread.started", "thread_id": "t"}),
                json.dumps({"type": "turn.started"}),
            ])
            raise subprocess.TimeoutExpired(command, 30, output=partial)

    runner = TimeoutRunner()
    with pytest.raises(CodexSubscriptionError) as exc_info:
        _provider(tmp_path, runner).invoke(_request("req-timeout"))
    assert exc_info.value.code is AdvisorErrorCode.TIMEOUT
    assert "last_event=turn.started" in (exc_info.value.technical_detail or "")
    assert "automatic_retry=false" in (exc_info.value.technical_detail or "")
    assert sum("exec" in command for command, _ in runner.calls) == 1


def test_incomplete_basis_blocks_profit_and_average_cost_assertions():
    packet = {"execution": {"plan": {"tax_basis_evidence": {
        "status": "PARTIAL", "current_profit_claim_allowed": False,
        "average_cost_claim_allowed": False,
    }}}}
    with pytest.raises(CodexSubscriptionError) as profit:
        _validate_tax_basis_language({"explanation": "CTA는 현재 수익 중입니다."}, packet)
    assert profit.value.code is AdvisorErrorCode.FACT_MISMATCH
    with pytest.raises(CodexSubscriptionError) as average:
        _validate_tax_basis_language({"explanation": "추가 매수하면 평단이 낮아집니다."}, packet)
    assert average.value.code is AdvisorErrorCode.FACT_MISMATCH


@pytest.mark.parametrize("text", [
    "취득원가가 불완전하므로 추가 매수가 평단을 낮춘다고 단정할 수 없습니다.",
    "추가 매수하면 평균 단가가 올라간다고 확인할 수 없습니다.",
    "평단이 낮아지는지는 아직 판단할 수 없습니다.",
    "현재 수익 중인지는 확인할 수 없습니다.",
    "지금 수익권이라고 볼 수 없습니다.",
    "현재 이익 중이라는 주장은 보류합니다.",
    "추가 매수의 평균단가 영향을 주장할 수 없습니다.",
    "취득원가 자료가 없어 평단 변화는 확인할 수 없습니다.",
])
@pytest.mark.parametrize("field", ["explanation", "uncertainties"])
def test_basis_guard_allows_explicit_uncertainty(text, field):
    value = {"explanation": text if field == "explanation" else "근거 부족입니다.",
             "uncertainties": [text] if field == "uncertainties" else []}
    _validate_tax_basis_language(value, {"execution": {"plan": None}})


@pytest.mark.parametrize("text", [
    "추가 매수로 평단이 낮아집니다.",
    "평단은 올라가지 않습니다.",
    "현재 수익 중입니다.",
    "현재 수익 중이지만 세금은 확인할 수 없습니다.",
    "현재 수익 중이고 평단이 낮아지는지는 확인할 수 없습니다.",
    "현재 수익 중인 것은 맞으며 평단이 낮아지는지는 확인할 수 없습니다.",
    "현재 수익 중이며 세금이 정확하다고 단정할 수 없습니다.",
    "평단이 낮아졌으며 세금이 정확하다고 단정할 수 없습니다.",
    "현재 수익 중인 자료가 있다는 사실은 확인할 수 없습니다.",
    "평단이 낮아진 사실과 현재 수익 중인지는 확인할 수 없습니다.",
    "현재 수익 중인지는 알 수 없습니다. 추가 매수로 평단이 낮아집니다.",
    "평단이 낮아진다고 단정할 수 없습니다. 지금 수익권입니다.",
    "평단이 낮아진다고 단정할 수 없습니다, 하지만 현재 수익 중입니다.",
    "평단이 낮아진다고 단정할 수 없는 것은 아닙니다.",
    "평단이 낮아지지 않는 것은 아닙니다.",
    "현재 수익 중이라고 단정할 수 없지만 평단은 개선됩니다.",
])
@pytest.mark.parametrize("field", ["explanation", "uncertainties"])
def test_basis_guard_still_rejects_assertions_and_mixed_clauses(text, field):
    value = {"explanation": text if field == "explanation" else "근거 부족입니다.",
             "uncertainties": [text] if field == "uncertainties" else []}
    with pytest.raises(CodexSubscriptionError) as caught:
        _validate_tax_basis_language(value, {"execution": {"plan": None}})
    assert caught.value.code is AdvisorErrorCode.FACT_MISMATCH


def test_basis_guard_honors_independent_explicit_claim_permissions():
    packet = {"execution": {"plan": {"tax_basis_evidence": {
        "current_profit_claim_allowed": True, "average_cost_claim_allowed": False,
    }}}}
    _validate_tax_basis_language({"explanation": "현재 수익 중입니다."}, packet)
    with pytest.raises(CodexSubscriptionError):
        _validate_tax_basis_language({"explanation": "평단은 낮아집니다."}, packet)


def test_invoke_accepts_cautious_average_cost_disclaimer_once(tmp_path):
    class CautiousRunner(FakeRunner):
        def __call__(self, command, **kwargs):
            completed = super().__call__(command, **kwargs)
            if "exec" not in command:
                return completed
            events = [json.loads(line) for line in completed.stdout.splitlines()]
            for event in events:
                item = event.get("item") or {}
                if item.get("type") == "agent_message":
                    value = json.loads(item["text"])
                    value["explanation"] = (
                        "취득원가가 불완전하므로 추가 매수가 평단을 낮춘다고 단정할 수 없습니다.")
                    item["text"] = json.dumps(value, ensure_ascii=False)
            return subprocess.CompletedProcess(command, 0,
                "\n".join(json.dumps(event) for event in events), "")

    runner = CautiousRunner()
    response = _provider(tmp_path, runner).invoke(_request())
    assert "단정할 수 없습니다" in response.text
    assert sum("exec" in command for command, _ in runner.calls) == 1


@pytest.mark.parametrize("state", ["BLOCKED_DATA", "BLOCKED_POLICY_ACCOUNTING",
                                  "STALE_EXECUTION_INPUTS"])
def test_rendered_block_notice_precedes_model_explanation(state):
    value = _response()
    value["explanation"] = "시장 상태는 Green입니다."
    packet = {"execution": {
        "state": "READY", "plan": None,
        "production_gate": {"state": state, "actions_usable": True,
                            "reasons": ["가격 기준일 확인 필요"]},
    }}
    rendered = render_structured_response(value, packet)
    assert rendered.startswith("현재 주문 수량 계산은 보류 중입니다.")
    assert rendered.index("가격 기준일 확인 필요") < rendered.index("시장 상태는 Green")
    assert value["explanation"] == "시장 상태는 Green입니다."


def test_rendered_ready_explanation_does_not_invent_a_block_or_approval():
    rendered = render_structured_response(_response(), _packet())
    assert rendered.startswith(_response()["explanation"])
    assert "주문 수량 계산은 보류" not in rendered
