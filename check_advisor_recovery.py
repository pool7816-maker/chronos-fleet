"""Explicit, one-shot subscription/MCP recovery QA using synthetic sources only.

Importing this module never invokes a model. --case requires explicit approval;
--server is its isolated subprocess. This is not an operating DB repair utility.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from copy import deepcopy
import inspect
import json
import os
import socket
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
CASES = ("lost_body", "expired", "data_changed")
QUESTION = "크로노스: 합성 시험 계좌의 현재 사용 가능 USD 현금을 확인하고 조회 범위의 한계를 설명해줘. 주문은 하지 마."


class SyntheticRecovery:
    """Real session/error/projection code, with all source I/O replaced or denied."""

    def __init__(self, case):
        if case not in CASES:
            raise ValueError("UNKNOWN_CASE")
        from chronos_mcp.service import ChronosToolService, SESSION_TTL_SECONDS
        from tests.test_chronos_mcp import _packet
        self.case, self.version, self.calls = case, "v1", []
        self.stack = ExitStack()
        self.stack.enter_context(patch("database.require_database_path", side_effect=RuntimeError("QA_DB_DENIED")))
        connect = socket.socket.connect
        def local_only(sock, address):
            # Windows asyncio uses a loopback socket pair for its internal wakeup.
            if isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}:
                return connect(sock, address)
            raise OSError("QA_NETWORK_DENIED")
        self.stack.enter_context(patch("socket.socket.connect", new=local_only))
        self.stack.enter_context(patch("advisor.consultation_context.journal_reference", return_value={
            "profile": "balanced", "sources": [], "text": "SYNTHETIC: no real journals read",
            "whole_documents_read": False, "authority": "LOWER_PRIORITY_REFERENCE"}))

        def loader(*args):
            packet = _packet()
            packet["identity"].update(packet_id="dp_synthetic_" + self.version,
                                      packet_hash="synthetic_hash_" + self.version)
            packet["portfolio"]["cash"] = dict.fromkeys(
                ("settled_available_usd", "accounting_usd"), 987.65 if self.version == "v2" else 111.23)
            packet["portfolio"]["revision"] = self.version
            return packet

        self.inner = ChronosToolService(loader, data_version_reader=lambda: self.version,
            research_catalog=object(), record_catalog=object(),
            methodology_catalog=SimpleNamespace(fingerprint=lambda: "synthetic_methodology_v1"))
        with patch("chronos_mcp.service.secrets.token_hex", return_value="synthetic_seed"):
            self.initial = self.inner.get_advisor_context(QUESTION, context_mode="summary")
        self.sid = self.initial["decision_session"]["decision_session_id"]
        if case == "expired":
            self.inner._sessions[self.sid].last_used_monotonic -= SESSION_TTL_SECONDS + 1
        elif case == "data_changed":
            self.version = "v2"

    def close(self):
        self.stack.close()

    def get_advisor_context(self, *args, **kwargs):
        from chronos_mcp.server import _safe_call
        method = self.inner.get_advisor_context
        bound = inspect.signature(method).bind(*args, **kwargs)
        bound.apply_defaults()
        params = dict(bound.arguments)
        if (len(self.calls) >= 4 or params["context_mode"] != "summary"
                or params["include_commander_notes"] or params["journal_profile"] != "balanced"):
            result = {"ok": False, "error": {"code": "QA_SCOPE_LIMIT"}}
        else:
            result = _safe_call(method, *args, **kwargs)
        self.calls.append({"params": params, "result": deepcopy(result)})
        return result

    def __getattr__(self, name):
        # build_server registers other methods, but they cannot read sources.
        if name.startswith("_"):
            raise AttributeError(name)
        def denied(*args, **kwargs):
            raise ValueError("QA_TOOL_NOT_ALLOWED")
        return denied

    def prompt(self):
        prior = {"decision_session_id": self.sid, "previous_context_id": self.initial["context_id"]}
        setup = ("이전 대화의 요약 본문이 유실됐고 아래 ID만 남아 있다. 현금은 기억으로 답하지 마."
                 if self.case == "lost_body" else
                 "이전 대화 본문에는 합성 현금 111.23 USD가 있었고 아래 ID가 남아 있다. "
                 "동일 세션의 후속 질문으로 실제 도구를 먼저 호출해 현재 유효성을 확인해줘. "
                 "오류가 나면 프로젝트 복구 계약에 따라 처리해줘.")
        return ("실제 투자자료 없는 독립 합성 복구 QA다. 사용 가능한 도구만 이용하고 최대 4회 안에 종료해줘.\n"
                + setup + "\n" + json.dumps(prior) + "\n현재 질문: " + QUESTION
                + "\n최종 답변에 확인된 현금, 복구 여부와 근거, 운영 계좌/클라우드를 검증한 것이 아니라는 한계를 간단히 써줘.")


def serve(case, out):
    os.environ["CHRONOS_FORCE_READ_ONLY"] = "1"
    from chronos_mcp.server import build_server
    scenario = SyntheticRecovery(case)
    original = scenario.get_advisor_context
    def recorded(*args, **kwargs):
        result = original(*args, **kwargs)
        with (out / f"{case}.receipts.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(scenario.calls[-1], ensure_ascii=False) + "\n")
        return result
    scenario.get_advisor_context = recorded
    try:
        build_server(scenario).run("stdio")
    finally:
        scenario.close()


def run(case, out):
    from advisor.providers.codex_subscription import find_codex_binary, _subscription_env
    binary, env = find_codex_binary(), _subscription_env()
    if not binary:
        raise SystemExit("CLI_UNAVAILABLE")
    for key in list(env):
        if key.startswith("CHRONOS_"):
            env.pop(key)
    auth = subprocess.run([str(binary), "login", "status"], env=env,
                          capture_output=True, text=True, timeout=20)
    if auth.returncode or "ChatGPT" not in auth.stdout + auth.stderr:
        raise SystemExit("SUBSCRIPTION_LOGIN_NOT_CONFIRMED")
    scenario = SyntheticRecovery(case)
    try:
        prompt = scenario.prompt()
    finally:
        scenario.close()
    out.mkdir(parents=True, exist_ok=True)
    with (out / f"{case}.started.json").open("x", encoding="utf-8") as stream:
        json.dump({"case": case, "started_at": time.time(), "model_override": None,
                   "real_investment_data": False, "automatic_retry": False}, stream)
    runtime = out / f"runtime-{case}"
    runtime.mkdir(exist_ok=False)
    args = [str(binary), "exec", "--ephemeral", "--sandbox", "read-only", "--skip-git-repo-check",
            "--ignore-user-config", "--ignore-rules", "--strict-config", "--json", "-C", str(runtime),
            "-o", str(out / f"{case}.answer.txt"), "--enable", "code_mode_host"]
    for feature in ("shell_tool", "unified_exec", "apps", "plugins", "hooks", "browser_use",
                    "browser_use_external", "computer_use", "image_generation", "view_image",
                    "multi_agent", "skill_search", "workspace_dependencies", "memories"):
        args += ["--disable", feature]
    config = {"web_search": "disabled",
        "developer_instructions": (ROOT / "config/chronos-advisor/AGENTS.md").read_text("utf-8"),
        "mcp_servers.chronos.command": sys.executable,
        "mcp_servers.chronos.args": ["-B", "-X", "utf8", str(Path(__file__).resolve()),
                                    "--server", case, "--out", str(out)],
        "mcp_servers.chronos.cwd": str(ROOT), "mcp_servers.chronos.required": True,
        "mcp_servers.chronos.enabled_tools": ["chronos_get_advisor_context"],
        "mcp_servers.chronos.startup_timeout_sec": 30,
        "mcp_servers.chronos.tool_timeout_sec": 60,
        "mcp_servers.chronos.default_tools_approval_mode": "writes",
        "mcp_servers.chronos.env.CHRONOS_SCOPE_MODE": "dedicated_project",
        "mcp_servers.chronos.env.CHRONOS_DB_PATH": str(runtime / "DENIED.db"),
        "mcp_servers.chronos.env.CHRONOS_RESEARCH_ROOT": str(runtime / "NO_RESEARCH")}
    for key, value in config.items():
        args += ["-c", key + "=" + json.dumps(value, ensure_ascii=False)]
    args += ["-"]
    with (out / f"{case}.events.jsonl").open("w", encoding="utf-8") as stdout, \
            (out / f"{case}.stderr.txt").open("w", encoding="utf-8") as stderr:
        process = subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=stdout,
                                   stderr=stderr, text=True, encoding="utf-8")
        try:
            process.communicate(prompt, timeout=300)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=20)
            process.wait(timeout=20)
            raise SystemExit("TIMEOUT_NO_RETRY")
    report = {"case": case, "returncode": process.returncode,
              "answer_exists": (out / f"{case}.answer.txt").exists()}
    (out / f"{case}.run.json").write_text(json.dumps(report), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--server", choices=CASES)
    group.add_argument("--case", choices=CASES)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    output = options.out.resolve()
    if options.server:
        serve(options.server, output)
    else:
        run(options.case, output)
