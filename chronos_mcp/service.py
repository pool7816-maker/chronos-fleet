"""DecisionPacket 기반 읽기 전용 Chronos 도구 서비스.

이 모듈은 임의 SQL·파일 경로·수집·주문 실행을 노출하지 않는다. 실제 데이터 접근은
기존 DB-only 판정기와 결정론 실행 계산기를 재사용하며, 반환값은 크기 제한을 통과한
JSON 객체로만 제공한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from contextlib import contextmanager
from collections import OrderedDict
import os
import re
import secrets
import threading
import time
from typing import Any, Callable, Literal, Mapping, Protocol

from advisor.contracts import canonical_json, normalize_json_value
from advisor.context_envelope import build_context_envelope
from advisor.native_context import (
    native_advisor_identity,
    MAX_NATIVE_SELECTED_CONTEXT_CHARS,
    NativeContextBundleError,
    build_native_advisor_context_bundle,
)
from chronos_mcp.research import MAX_SELECTIONS, ResearchCatalog, ResearchSelection
from chronos_mcp.research import RecordChanged as SourceChanged
from chronos_mcp.artifacts import ArtifactCatalog, ArtifactSelection
from chronos_mcp.records import DB_KINDS, RecordCatalog, RecordSelection
from chronos_mcp.methodology import MethodologyCatalog, MethodologySelection
from analyzers.execution_planner import (
    resolve_execution_block_reason,
    resolve_effective_execution_state,
)


TOOL_SCHEMA_VERSION = "chronos.readonly_tools.v1"
MAX_TOOL_OUTPUT_CHARS = 150_000
COMPACT_SELECTED_CONTEXT_TARGET_CHARS = 24_000
ADVISOR_RESULT_OVERHEAD_RESERVE_CHARS = 28_000
EvidenceRef = Literal[
    "methodology",
    "thresholds",
    "data_quality",
    "strategy_authority",
    "tactics",
    "cash",
    "transition",
]
FundingSource = Literal[
    "UNSPECIFIED",
    "NEW_CONTRIBUTION",
    "EXISTING_CASH",
    "PAIRED_SELL",
]
OrderAction = Literal["BUY", "SELL"]
_EXPLICIT_SCOPE = re.compile(
    r"^\s*(?:크로노스|chronos)\s*[:：]\s*\S",
    flags=re.IGNORECASE,
)
_SCOPE_OPT_OUT = re.compile(
    r"^\s*(?:크로노스\s*제외|chronos\s*제외|일반\s*질문)\s*[:：]?",
    flags=re.IGNORECASE,
)
DEDICATED_SCOPE_MODE = "dedicated_project"
SESSION_TTL_SECONDS = 20 * 60
MAX_DECISION_SESSIONS = 32


class ExplicitScopeRequired(ValueError):
    """현재 사용자 문장이 Chronos 상담을 명시하지 않은 경우."""


def require_explicit_scope(request_text: str) -> str:
    """접두어 또는 전용 프로젝트 환경에서만 Chronos 사용자 원문을 허용한다."""
    text = str(request_text or "").strip()
    if not text or len(text) > 2_000:
        raise ExplicitScopeRequired(
            "현재 사용자 요청 원문은 1~2000자여야 합니다."
        )
    if _SCOPE_OPT_OUT.match(text):
        raise ExplicitScopeRequired(
            "사용자가 Chronos 제외 또는 일반 질문을 명시했습니다."
        )
    dedicated = os.environ.get("CHRONOS_SCOPE_MODE", "").strip().lower()
    if not _EXPLICIT_SCOPE.match(text) and dedicated != DEDICATED_SCOPE_MODE:
        raise ExplicitScopeRequired(
            "Chronos 도구는 현재 사용자 메시지가 '크로노스:' 또는 "
            "'CHRONOS:'로 시작하거나 전용 크로노스 어드바이저 프로젝트에서만 "
            "사용할 수 있습니다."
        )
    return text


class DecisionSessionRequired(ValueError):
    """첫 컨텍스트 호출이 만든 고정 판단 세션이 없거나 만료된 경우."""


class PlanLineageMismatch(ValueError):
    """계획 hash 또는 판단 세션 계보가 일치하지 않는 경우."""


class M1CalculatorRequired(ValueError):
    """M1 질문을 범용 짝매도 계산기로 우회하려 한 경우."""


class ToolOutputTooLarge(RuntimeError):
    """도구 결과가 컨텍스트 안전 한도를 넘은 경우."""


class PacketLoader(Protocol):
    def __call__(
        self,
        question: str,
        execution_request: Mapping | None = None,
    ) -> dict: ...


@dataclass(frozen=True)
class FrozenDecisionInputs:
    """한 네이티브 답변 동안 재사용하는 읽기 전용 계산 입력."""

    regime: Mapping[str, Any]
    planning: Mapping[str, Any]


@dataclass
class DecisionSession:
    session_id: str
    root_packet: dict
    frozen_inputs: FrozenDecisionInputs | None
    created_monotonic: float
    last_used_monotonic: float
    research_selections: dict[str, ResearchSelection | RecordSelection] = field(default_factory=dict)
    research_cursors: dict[str, tuple[str, int, int]] = field(default_factory=dict)
    profile_sha256: str | None = None
    profile_bound_at_packet_build: bool = False
    methodology_sha256: str | None = None
    data_version: str | None = None
    consultation_context_id: str | None = None


def _cost_overrides(
    commission_bps: float | None,
    minimum_commission_usd: float | None,
    fx_spread_bps: float | None,
) -> dict | None:
    values = {
        "commission_bps": commission_bps,
        "minimum_commission_usd": minimum_commission_usd,
        "fx_spread_bps": fx_spread_bps,
    }
    limits = {
        "commission_bps": 1_000.0,
        "minimum_commission_usd": 100.0,
        "fx_spread_bps": 5_000.0,
    }
    result = {}
    for name, raw in values.items():
        if raw is None:
            continue
        value = float(raw)
        if value < 0 or value > limits[name]:
            raise ValueError(f"{name} must be between 0 and {limits[name]:g}")
        result[name] = value
    if result:
        result["costs_configured"] = len(result) == len(values)
    return result or None


@contextmanager
def _live_generation_inputs():
    """Existing-file read-only owner snapshot for new inputs and references."""
    import sqlite3
    from pathlib import Path
    from datetime import datetime,timezone
    from database import require_database_path,get_connection
    from decision_snapshot import capture_reads
    from analyzers.regime import run_regime
    from analyzers.execution_planner import build_planning_context
    from annex_binding import capture_reference,attach_to_planning
    from annex_generation_reference import capture_reference as capture_generation,attach_to_planning as attach_generation
    path=Path(require_database_path()).resolve(strict=True)
    con=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.25)
    try:
        con.execute("PRAGMA query_only=ON");con.execute("BEGIN")
        with capture_reads(con):
            stamp=datetime.now(timezone.utc).isoformat(timespec="microseconds")
            regime=run_regime(save=False,allow_network_fallback=False)
            planning=build_planning_context(regime)
            planning=attach_to_planning(planning,capture_reference(get_connection(),stamp))
            planning=attach_generation(planning,capture_generation(get_connection(),stamp))
            yield regime,planning
    finally:
        con.rollback();con.close()


@dataclass(frozen=True)
class LivePacketLoader:
    """운영 DB를 읽기만 하여 최신 DecisionPacket을 만드는 기본 로더."""

    def __call__(
        self,
        question: str,
        execution_request: Mapping | None = None,
    ) -> dict:
        with _live_generation_inputs() as (regime,planning):
            return self._build(question, execution_request, regime, planning)

    def start_session(self, question: str) -> tuple[dict, FrozenDecisionInputs]:
        with _live_generation_inputs() as (regime,planning):
            frozen = FrozenDecisionInputs(regime=dict(regime or {}),planning=dict(planning or {}))
            return self._build(question,None,frozen.regime,frozen.planning),frozen

    def from_session(
        self,
        frozen: FrozenDecisionInputs,
        question: str,
        execution_request: Mapping | None = None,
    ) -> dict:
        return self._build(
            question, execution_request, frozen.regime, frozen.planning)

    @staticmethod
    def _build(
        question: str,
        execution_request: Mapping | None,
        regime: Mapping[str, Any],
        planning: Mapping[str, Any],
    ) -> dict:
        from advisor.context_builder import build_live_decision_packet
        from analyzers.execution_planner import (
            attach_paired_comparison_tax_preview,
            attach_paired_tax_preview,
            compare_paired_rebalance,
            parse_trade_intent,
            plan_contribution,
            plan_deep_buy_scenario,
            plan_m1_transition,
            plan_order,
            plan_paired_rebalance,
        )
        intent = parse_trade_intent(question, list((planning.get("prices") or {}).keys()))
        request = dict(execution_request or {})
        if request:
            intent = {
                **intent,
                **{key: value for key, value in request.items()
                   if key != "cost_overrides"},
                "confidence": "high",
                "raw": question,
            }
        execution_plan = None

        if not request and intent.get("confidence") == "high":
            request = dict(intent)

        if request.get("kind") == "ORDER":
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_order(
                planning,
                ticker=str(request.get("ticker") or "").upper(),
                amount_krw=int(request.get("amount_krw") or 0),
                action=str(request.get("action") or "BUY").upper(),
                funding_source=str(request.get("funding_source") or "UNSPECIFIED"),
                limit_price_usd=request.get("limit_price_usd"),
                cost_overrides=cost_overrides,
            )
        elif request.get("kind") == "CONTRIBUTION":
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_contribution(
                planning,
                amount_krw=int(request.get("amount_krw") or 0),
                cost_overrides=cost_overrides,
            )
        elif request.get("kind") == "PAIRED_REBALANCE":
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            comparison = str(
                request.get("comparison_destination_ticker") or "").upper()
            if comparison:
                execution_plan = compare_paired_rebalance(
                    planning,
                    source_ticker=str(request.get("source_ticker") or "").upper(),
                    source_target_weight_pct=float(request.get("target_weight_pct") or 0),
                    destination_tickers=[
                        str(request.get("destination_ticker") or "").upper(),
                        comparison,
                    ],
                    conditional_exit=bool(request.get("conditional_exit")),
                    cost_overrides=cost_overrides,
                )
                execution_plan = attach_paired_comparison_tax_preview(
                    execution_plan, planning)
            else:
                execution_plan = plan_paired_rebalance(
                    planning,
                    source_ticker=str(request.get("source_ticker") or "").upper(),
                    source_target_weight_pct=float(request.get("target_weight_pct") or 0),
                    destination_ticker=str(request.get("destination_ticker") or "").upper(),
                    conditional_exit=bool(request.get("conditional_exit")),
                    cost_overrides=cost_overrides,
                )
                execution_plan = attach_paired_tax_preview(execution_plan, planning)
        elif request.get("kind") in {"M1_TRANSITION", "FUNDING_SHORTFALL"}:
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_m1_transition(
                planning,
                new_capital_krw=int(request.get("new_capital_krw") or 0),
                include_settled_cash=bool(request.get("include_settled_cash")),
                bridge_source_tickers=list(
                    request.get("bridge_source_tickers") or []),
                cost_overrides=cost_overrides,
            )
        elif request.get("kind") == "DEEP_BUY_SCENARIO":
            cost_overrides = request.get("cost_overrides")
            if cost_overrides is None:
                from analyzers.user_constraints import load_effective_user_constraints

                cost_overrides = load_effective_user_constraints()["execution_costs"]
            execution_plan = plan_deep_buy_scenario(
                planning,
                qqq_mdd_pct=request.get("qqq_mdd_pct"),
                available_capital_krw=int(request.get("available_capital_krw") or 0),
                scout_executed=bool(request.get("scout_executed")),
                sma20_confirmed=bool(request.get("sma20_confirmed")),
                sma60_confirmed=bool(request.get("sma60_confirmed")),
                cost_overrides=cost_overrides,
            )

        return build_live_decision_packet(
            question,
            regime=regime,
            planning_context=planning,
            intent=intent,
            execution_plan=execution_plan,
        )


class ChronosToolService:
    """MCP 전송 계층과 분리된 allowlist 기반 도구 구현."""

    def __init__(
        self,
        packet_loader: PacketLoader | None = None,
        *,
        max_output_chars: int = MAX_TOOL_OUTPUT_CHARS,
        research_catalog: ResearchCatalog | None = None,
        record_catalog: RecordCatalog | None = None,
        artifact_catalog: ArtifactCatalog | None = None,
        methodology_catalog: MethodologyCatalog | None = None,
        data_version_reader: Callable[[], str] | None = None,
    ) -> None:
        self._packet_loader = packet_loader or LivePacketLoader()
        self._max_output_chars = int(max_output_chars)
        self._sessions: OrderedDict[str, DecisionSession] = OrderedDict()
        self._session_lock = threading.RLock()
        self._research_catalog = research_catalog or ResearchCatalog()
        self._record_catalog = record_catalog or RecordCatalog()
        self._artifact_catalog = artifact_catalog or ArtifactCatalog()
        self._methodology_catalog = methodology_catalog or MethodologyCatalog()
        from chronos_mcp.runtime_guard import RuntimeSourceGuard
        self._runtime_guard = (RuntimeSourceGuard()
                               if isinstance(self._packet_loader, LivePacketLoader) else None)
        from advisor.consultation_context import database_stamp
        self._data_version_reader = data_version_reader
        if self._data_version_reader is None and isinstance(self._packet_loader, LivePacketLoader):
            self._data_version_reader = database_stamp
        self._data_check_kind = (
            "DB_AND_WAL_FILE_VERSION" if self._data_version_reader is database_stamp
            else "CUSTOM_SOURCE_VERSION" if self._data_version_reader is not None
            else "NOT_CONFIGURED")

    def _load(
        self,
        question: str,
        execution_request: Mapping | None = None,
    ) -> dict:
        return dict(self._packet_loader(question, execution_request))

    def _prune_sessions(self) -> None:
        now = time.monotonic()
        expired = [key for key, value in self._sessions.items()
                   if now - value.last_used_monotonic > SESSION_TTL_SECONDS]
        for key in expired:
            self._sessions.pop(key, None)
        while len(self._sessions) >= MAX_DECISION_SESSIONS:
            self._sessions.popitem(last=False)

    def _start_session(self, question: str, *, track_data: bool = False) -> DecisionSession:
        with self._session_lock:
            self._prune_sessions()
            if self._runtime_guard is not None:
                self._runtime_guard.check()
            methodology_before = self._methodology_catalog.fingerprint()
            data_before = (self._data_version_reader()
                           if track_data and self._data_version_reader else None)
            # Only the production loader reads this catalog's operational DB.
            # Custom loaders must not receive a false same-source certification.
            profile_before = (self._record_catalog.profile(check_packet_revision=False)
                              if isinstance(self._packet_loader, LivePacketLoader) else None)
            starter = getattr(self._packet_loader, "start_session", None)
            if callable(starter):
                packet, frozen = starter(question)
            else:
                packet, frozen = self._load(question), None
            if profile_before is not None:
                profile_after = self._record_catalog.profile(
                    expected_revision=(packet.get("portfolio") or {}).get("revision"))
                if profile_before["sha256"] != profile_after["sha256"]:
                    from chronos_mcp.research import RecordChanged
                    raise RecordChanged("PROFILE_CHANGED_DURING_PACKET_BUILD: start a new decision session")
            if methodology_before != self._methodology_catalog.fingerprint():
                from chronos_mcp.research import RecordChanged
                raise RecordChanged("METHODOLOGY_CHANGED_DURING_PACKET_BUILD: start a new decision session")
            if self._runtime_guard is not None:
                self._runtime_guard.check()
            if data_before is not None and data_before != self._data_version_reader():
                raise SourceChanged("DATA_CHANGED_DURING_PACKET_BUILD: start a new decision session")
            now = time.monotonic()
            session = DecisionSession(
                session_id=f"ds_{secrets.token_hex(12)}",
                root_packet=dict(packet),
                frozen_inputs=frozen,
                created_monotonic=now,
                last_used_monotonic=now,
                methodology_sha256=methodology_before,
                profile_sha256=profile_before["sha256"] if profile_before is not None else None,
                profile_bound_at_packet_build=profile_before is not None,
                data_version=data_before,
            )
            self._sessions[session.session_id] = session
            return session

    def _get_session(self, decision_session_id: str | None) -> DecisionSession:
        key = str(decision_session_id or "").strip()
        if not key:
            raise DecisionSessionRequired(
                "chronos_get_advisor_context를 먼저 호출해 decision_session_id를 받으세요."
            )
        with self._session_lock:
            self._prune_sessions()
            session = self._sessions.get(key)
            if session is None:
                raise DecisionSessionRequired(
                    "판단 세션이 없거나 만료됐습니다. 현재 메시지에서 컨텍스트를 다시 조회하세요."
                )
            session.last_used_monotonic = time.monotonic()
            self._sessions.move_to_end(key)
            if session.profile_bound_at_packet_build:
                self._check_session_profile(session)
            self._check_session_methodology(session)
            self._check_session_data(session)
            return session

    def _check_session_data(self, session: DecisionSession) -> None:
        if session.data_version is not None:
            if session.data_version != self._data_version_reader():
                raise SourceChanged("DATA_CHANGED: start a new decision session")

    def _consultation_context(self, request_text: str, profile: str, include_notes: bool,
                              session_id: str | None, previous_context_id: str | None) -> dict:
        from advisor.consultation_context import project_packet, journal_reference
        import hashlib
        with self._session_lock:
            session = (self._get_session(session_id) if session_id
                       else self._start_session(request_text, track_data=True))
            if self._data_version_reader and session.data_version is None:
                raise SourceChanged("DATA_BASELINE_MISSING: start a new decision session")
            if time.monotonic() - session.created_monotonic > SESSION_TTL_SECONDS:
                raise DecisionSessionRequired("고정 상담 기준이 만료됐습니다. 새 판단 세션을 시작하세요.")
            reference = journal_reference(profile, include_notes)
            summary = project_packet(session.root_packet)
            payload = {'decision_summary': summary, 'journal_reference': reference}
            context_id = 'ctx_' + hashlib.sha256(canonical_json(payload).encode()).hexdigest()
            self._check_session_methodology(session)
            if session.profile_bound_at_packet_build:
                self._check_session_profile(session)
            self._check_session_data(session)
            unchanged = (previous_context_id is not None
                         and previous_context_id == session.consultation_context_id == context_id)
            result = self._result('chronos_get_advisor_context', {
                'context_mode': 'summary', 'context_id': context_id,
                'context_delivery': {'state': 'UNCHANGED_REFERENCE' if unchanged else 'SUMMARY',
                    'reuse_requires_available_previous_context': True,
                    'canonical_packet_omitted': True, 'execution_authority': False},
                'decision_session': self._session_binding(session, session.root_packet),
                'continued_frozen_session': bool(session_id),
                'source_check': {'data_version_checked': session.data_version is not None,
                    'data_check_kind': self._data_check_kind if session.data_version is not None else 'NOT_CONFIGURED',
                    'methodology_checked': True, 'profile_checked': session.profile_bound_at_packet_build,
                    'journal_reselection_attempted': True,
                    'journals_reselected_and_read': bool(reference.get('sources')), 'cloud_latest_verified': False,
                    'whole_database_snapshot_verified': False},
                'recovery': 'If previous context is unavailable, omit previous_context_id to receive the summary again.',
                **({} if unchanged else payload),
            })
            session.consultation_context_id = context_id
            return result

    def _check_session_methodology(self, session: DecisionSession) -> None:
        if self._runtime_guard is not None:
            self._runtime_guard.check()
        if session.methodology_sha256 != self._methodology_catalog.fingerprint():
            from chronos_mcp.research import RecordChanged
            raise RecordChanged("METHODOLOGY_CHANGED: start a new decision session")

    def _check_session_profile(self, session: DecisionSession, part: int = 0) -> dict:
        profile = self._record_catalog.profile(
            expected_revision=(session.root_packet.get("portfolio") or {}).get("revision"), part=part)
        if session.profile_sha256 and session.profile_sha256 != profile["sha256"]:
            from chronos_mcp.research import RecordChanged
            raise RecordChanged("PROFILE_CHANGED: start a new decision session")
        return profile

    def _load_in_session(
        self,
        decision_session_id: str,
        question: str,
        execution_request: Mapping | None = None,
    ) -> tuple[dict, DecisionSession]:
        session = self._get_session(decision_session_id)
        loader = getattr(self._packet_loader, "from_session", None)
        if callable(loader) and session.frozen_inputs is not None:
            packet = dict(loader(
                session.frozen_inputs, question, execution_request))
        else:
            packet = self._load(question, execution_request)
        if session.profile_bound_at_packet_build:
            self._check_session_profile(session)
        self._check_session_methodology(session)
        self._check_session_data(session)
        return packet, session

    @staticmethod
    def _session_binding(session: DecisionSession, packet: Mapping) -> dict:
        root = dict((session.root_packet.get("identity") or {}))
        result = dict(packet.get("identity") or {})
        return {
            "decision_session_id": session.session_id,
            "root_packet_id": root.get("packet_id"),
            "root_packet_hash": root.get("packet_hash"),
            "result_packet_id": result.get("packet_id"),
            "result_packet_hash": result.get("packet_hash"),
            "frozen_inputs": session.frozen_inputs is not None,
            "methodology_sha256": session.methodology_sha256,
            "methodology_binding": "SOURCE_STABLE_AROUND_PACKET_BUILD_AND_RECHECKED_NOT_SEMANTIC_CERTIFICATION",
            "profile_binding": ("SOURCE_STABLE_AROUND_PACKET_BUILD_AND_RECHECKED"
                                if session.profile_bound_at_packet_build else "NOT_BOUND_AT_PACKET_BUILD"),
            "expires_after_seconds": SESSION_TTL_SECONDS,
        }

    @staticmethod
    def _quantity_authority(session: DecisionSession, packet: Mapping) -> dict | None:
        execution = dict(packet.get("execution") or {})
        plan = dict(execution.get("plan") or {})
        _effective_state, quantity_blocked = resolve_effective_execution_state(
            plan_state=plan.get("state"),
            execution_state=execution.get("state"),
            production_gate=execution.get("production_gate") or {},
            intent=execution.get("intent") or {},
            plan_present=bool(plan),
        )
        if quantity_blocked:
            return None
        if not plan:
            return None
        from analyzers.execution_lineage import validate_execution_plan_identity

        validation = validate_execution_plan_identity(plan)
        if not validation["valid"]:
            raise PlanLineageMismatch("; ".join(validation["errors"]))
        root_id = (session.root_packet.get("identity") or {}).get("packet_id")
        return {
            "decision_session_id": session.session_id,
            "root_packet_id": root_id,
            "plan_kind": plan.get("kind"),
            "plan_id": validation["plan_id"],
            "plan_hash": validation["plan_hash"],
            "hash_verified": True,
            "model_arithmetic_allowed": False,
            "packet_mixing_allowed": False,
            "canonical_execution_plan": plan,
        }

    @staticmethod
    def _verification_summary(quantity_authority: Mapping | None) -> dict:
        authority = dict(quantity_authority or {})
        verified = bool(authority.get("hash_verified"))
        plan_id = authority.get("plan_id")
        plan_hash = authority.get("plan_hash")
        plan_kind = authority.get("plan_kind")
        session_id = authority.get("decision_session_id")
        root_packet_id = authority.get("root_packet_id")
        return {
            "display_required": True,
            "response_valid_without_display": False,
            "hash_verified": verified,
            "plan_kind": plan_kind,
            "plan_id": plan_id,
            "plan_hash": plan_hash,
            "decision_session_id": session_id,
            "root_packet_id": root_packet_id,
            "display_text": (
                f"검증: hash_verified={'true' if verified else 'false'} · "
                f"plan.kind={plan_kind or 'NONE'} · "
                f"plan_id={plan_id or 'NONE'} · plan_hash={plan_hash or 'NONE'} · "
                f"decision_session_id={session_id or 'NONE'} · "
                f"root_packet_id={root_packet_id or 'NONE'}"
            ),
        }

    def _result(self, tool: str, payload: Mapping) -> dict:
        result = normalize_json_value({
            "ok": True,
            "tool_schema_version": TOOL_SCHEMA_VERSION,
            "tool": tool,
            **dict(payload),
        })
        size = len(canonical_json(result))
        if size > self._max_output_chars:
            raise ToolOutputTooLarge(
                f"tool output {size} chars exceeds {self._max_output_chars} char limit"
            )
        return result

    @staticmethod
    def _execution_without_duplicate_plan(packet: Mapping) -> dict:
        """canonical plan은 quantity_authority 한 곳에서만 전송한다."""
        execution = dict(packet.get("execution") or {})
        execution.pop("quantity_authority", None)
        plan = dict(execution.pop("plan", None) or {})
        effective_state, quantity_blocked = resolve_effective_execution_state(
            plan_state=plan.get("state"),
            execution_state=execution.get("state"),
            production_gate=execution.get("production_gate") or {},
            intent=execution.get("intent") or {},
            plan_present=bool(plan),
        )
        execution["state"] = effective_state
        if quantity_blocked:
            if plan:
                execution["plan_diagnostic"] = {
                    "kind": plan.get("kind"),
                    "state": effective_state,
                    "reason": resolve_execution_block_reason(
                        effective_state=effective_state,
                        production_gate=execution.get("production_gate") or {},
                        execution=execution,
                        plan=plan,
                    ),
                }
            return execution
        if plan:
            execution["plan_reference"] = {
                "kind": plan.get("kind"),
                "state": plan.get("state"),
                "plan_id": plan.get("plan_id"),
                "plan_hash": plan.get("plan_hash"),
                "canonical_location": "quantity_authority.canonical_execution_plan",
            }
        return execution

    def _advisor_bootstrap_payload(
        self,
        *,
        request_text: str,
        packet: Mapping,
        session: DecisionSession,
        continued: bool,
        packet_chars: int,
    ) -> dict:
        """극단적 출력 압력에서도 고정 세션을 잃지 않는 최소 문맥."""
        identity = self._identity(packet)
        execution = dict(packet.get("execution") or {})
        selected_text = (
            "=== Chronos 전송 한도 안전 축약 ===\n"
            "DecisionPacket 계산은 고정 세션에 보존됐습니다. 설명용 원문만 이번 첫 "
            "호출에서 생략했습니다. 같은 decision_session_id로 목적별 조회·계산 도구를 "
            "계속 호출하며 모델 자체 산술은 금지합니다."
        )
        journal_delivery = {
            "scope": "CURRENT_CONTEXT_CALL_ONLY",
            "result_packet_id": identity.get("packet_id"),
            "profile": "transport_bootstrap",
            "state": "TRANSPORT_OMITTED",
            "calculation_authority_preserved": True,
            "calculation_policy": "CONTINUE_WITH_FROZEN_SESSION",
            "user_instruction_required": False,
        }
        envelope = build_context_envelope(
            selected_context=selected_text,
            context_meta={
                "sections": [{
                    "key": "transport_bootstrap",
                    "characters": len(selected_text),
                    "authority": "EXPLANATION_EVIDENCE_ONLY",
                }],
                "journal_profile": "transport_bootstrap",
                "journal_delivery": journal_delivery,
                "source_health": {
                    "trade_history": {"state": "TRANSPORT_OMITTED"},
                    "journals": {"state": "TRANSPORT_OMITTED"},
                },
                "built_at": identity.get("built_at"),
                "refresh_reason": "mcp_tool_output_budget_bootstrap",
            },
            visible_messages=(),
            current_question=request_text,
            packet_identity=identity,
            built_at=str(identity.get("built_at") or "unknown"),
            surface="native_mcp",
            context_profile="transport_bootstrap_v1",
            conversation_transport="native_client_session",
        )
        return {
            "packet_identity": identity,
            "decision_session": self._session_binding(session, packet),
            "continued_frozen_session": bool(continued),
            "advisor_context": {
                "schema_version": "chronos.native_context_bootstrap.v1",
                "advisor_identity": native_advisor_identity(),
                "authority": {
                    "execution_authority": "frozen_decision_session",
                    "provider_may_override": False,
                    "model_arithmetic_allowed": False,
                },
                "context_delivery": {
                    "state": "SESSION_BOOTSTRAP",
                    "reason": "MCP_TOOL_OUTPUT_BUDGET",
                    "packet_characters": int(packet_chars),
                    "decision_packet_preserved_in_session": True,
                    "calculation_authority_preserved": True,
                    "next_action": (
                        "같은 decision_session_id로 요청 목적의 chronos_* 조회 또는 "
                        "canonical 계산 도구를 호출한다."
                    ),
                    "user_instruction_required": False,
                },
                "operating_context": self._operating_context(packet),
                "strategy_authority": packet.get("authority") or {},
                "execution_reference": {
                    "state": execution.get("state"),
                    "provider_may_override": execution.get("provider_may_override"),
                },
                "journal_delivery": journal_delivery,
                "context_envelope": envelope,
            },
        }

    @staticmethod
    def _identity(packet: Mapping) -> dict:
        return dict(packet.get("identity") or {})

    @staticmethod
    def _operating_context(packet: Mapping) -> dict:
        """주문 답변에서 생략할 수 없는 현재 운용 전제를 작게 고정한다."""
        market = dict(packet.get("market") or {})
        tactics = dict(packet.get("tactics") or {})
        execution = dict(packet.get("execution") or {})
        identity = dict(packet.get("identity") or {})
        crisis = (
            market.get("crisis_type")
            or (market.get("crisis_scenario") or {}).get("type")
            or (market.get("crisis") or {}).get("type")
            or "NONE"
        )
        return {
            "as_of": identity.get("as_of"),
            "built_at": identity.get("built_at"),
            "market_state": market.get("market_state") or market.get("state"),
            "economic_quadrant": market.get("economic_quadrant"),
            "crisis_type": crisis,
            "active_tactics": tactics.get("active_ids") or [],
            "data_quality_level": (packet.get("data_quality") or {}).get("level"),
            "execution_state": execution.get("state"),
            "time_basis": packet.get("time_basis") or {},
        }

    def get_current_status(
        self, request_text: str, decision_session_id: str,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        session = self._get_session(decision_session_id)
        packet = session.root_packet
        portfolio = dict(packet.get("portfolio") or {})
        tactics = dict(packet.get("tactics") or {})
        return self._result("chronos_get_current_status", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "data_quality": packet.get("data_quality") or {},
            "market": packet.get("market") or {},
            "portfolio": {
                "as_of": portfolio.get("as_of"),
                "revision": portfolio.get("revision"),
                "total_value_usd": portfolio.get("total_value_usd"),
                "cash": portfolio.get("cash") or {},
                "holdings": portfolio.get("holdings") or [],
                "bands": portfolio.get("bands") or {},
            },
            "tactics": {
                "active_ids": tactics.get("active_ids") or [],
                "active_count": tactics.get("active_count") or 0,
            },
            "transition": packet.get("transition") or {},
            "execution": packet.get("execution") or {},
            "decision_session": self._session_binding(session, packet),
        })

    def get_advisor_context(
        self,
        request_text: str,
        journal_profile: Literal["execution", "balanced", "deep"] = "balanced",
        include_commander_notes: bool = False,
        decision_session_id: str | None = None,
        context_mode: Literal["full", "summary"] = "full",
        previous_context_id: str | None = None,
    ) -> dict:
        """현재 메시지의 단일 패킷과 의미 동등 ContextEnvelope를 함께 반환한다."""
        request_text = require_explicit_scope(request_text)
        if context_mode not in {"full", "summary"}:
            raise ValueError("unsupported context mode")
        if context_mode == "summary":
            return self._consultation_context(request_text, journal_profile, include_commander_notes,
                                               decision_session_id, previous_context_id)
        if previous_context_id is not None:
            raise ValueError("previous_context_id requires summary mode")
        if decision_session_id:
            packet, session = self._load_in_session(
                decision_session_id, request_text, None)
        else:
            session = self._start_session(request_text)
            packet = session.root_packet
        identity = self._identity(packet)
        packet_chars = len(canonical_json(packet))
        remaining = self._max_output_chars - packet_chars
        use_compact = (
            journal_profile != "deep" or remaining
            < MAX_NATIVE_SELECTED_CONTEXT_CHARS
            + ADVISOR_RESULT_OVERHEAD_RESERVE_CHARS
        )
        selected_budget = (
            min(
                COMPACT_SELECTED_CONTEXT_TARGET_CHARS,
                max(1_500, remaining - ADVISOR_RESULT_OVERHEAD_RESERVE_CHARS),
            )
            if use_compact
            else min(
                MAX_NATIVE_SELECTED_CONTEXT_CHARS,
                max(45_000, remaining - 20_000),
            )
        )

        def build_payload(transport_profile: str, budget: int) -> dict:
            bundle = build_native_advisor_context_bundle(
                question=request_text,
                decision_packet=packet,
                built_at=str(identity.get("built_at") or "unknown"),
                max_selected_context_chars=int(budget),
                journal_profile=journal_profile,
                include_commander_notes=bool(include_commander_notes),
                transport_profile=transport_profile,
            )
            self._check_session_methodology(session)
            return {
                "packet_identity": identity,
                "decision_session": self._session_binding(session, packet),
                "continued_frozen_session": bool(decision_session_id),
                "advisor_context": bundle,
            }

        profile = "compact" if use_compact else "full"
        try:
            return self._result(
                "chronos_get_advisor_context",
                build_payload(profile, selected_budget),
            )
        except (ToolOutputTooLarge, NativeContextBundleError) as exc:
            if (
                isinstance(exc, NativeContextBundleError)
                and "budget" not in str(exc).lower()
            ):
                raise
            # 원문 전송 크기는 계산 실패가 아니다. 같은 패킷·세션을 유지한 채 한 번만
            # 보수적인 compact 표현으로 바꾸고, 그래도 크면 최소 bootstrap을 반환한다.
            if profile != "compact":
                try:
                    return self._result(
                        "chronos_get_advisor_context",
                        build_payload(
                            "compact",
                            min(COMPACT_SELECTED_CONTEXT_TARGET_CHARS, 12_000),
                        ),
                    )
                except (ToolOutputTooLarge, NativeContextBundleError) as compact_exc:
                    if (
                        isinstance(compact_exc, NativeContextBundleError)
                        and "budget" not in str(compact_exc).lower()
                    ):
                        raise
            bootstrap = self._advisor_bootstrap_payload(
                request_text=request_text,
                packet=packet,
                session=session,
                continued=bool(decision_session_id),
                packet_chars=packet_chars,
            )
            return self._result("chronos_get_advisor_context", bootstrap)

    def get_strategy_authority(
        self, request_text: str, decision_session_id: str,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        session = self._get_session(decision_session_id)
        packet = session.root_packet
        return self._result("chronos_get_strategy_authority", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "transition": packet.get("transition") or {},
            "execution_gate": (packet.get("execution") or {}).get("production_gate") or {},
            "decision_session": self._session_binding(session, packet),
        })

    def get_decision_packet(
        self, question: str, decision_session_id: str,
    ) -> dict:
        question = require_explicit_scope(question)
        session = self._get_session(decision_session_id)
        packet = session.root_packet
        return self._result("chronos_get_decision_packet", {
            "decision_packet": packet,
            "decision_session": self._session_binding(session, packet),
        })

    def get_tactics(
        self,
        request_text: str,
        decision_session_id: str,
        active_only: bool = False,
        include_evidence: bool = False,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        session = self._get_session(decision_session_id)
        packet = session.root_packet
        tactics = dict(packet.get("tactics") or {})
        catalog = []
        for raw in tactics.get("catalog") or []:
            item = dict(raw)
            if active_only and not item.get("active"):
                continue
            if not include_evidence:
                item.pop("evidence", None)
            catalog.append(item)
        return self._result("chronos_get_tactics", {
            "packet_identity": self._identity(packet),
            "active_only": bool(active_only),
            "include_evidence": bool(include_evidence),
            "expected_count": len(tactics.get("expected_ids") or []),
            "returned_count": len(catalog),
            "active_ids": tactics.get("active_ids") or [],
            "catalog": catalog,
            "decision_session": self._session_binding(session, packet),
        })

    def plan_order(
        self,
        request_text: str,
        decision_session_id: str,
        ticker: str,
        amount_krw: int,
        action: OrderAction = "BUY",
        funding_source: FundingSource = "UNSPECIFIED",
        limit_price_usd: float | None = None,
        commission_bps: float | None = None,
        minimum_commission_usd: float | None = None,
        fx_spread_bps: float | None = None,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        ticker = str(ticker or "").strip().upper()
        if not ticker or len(ticker) > 12 or not ticker.replace("-", "").isalnum():
            raise ValueError("ticker must be a valid 1 to 12 character symbol")
        if int(amount_krw) <= 0 or int(amount_krw) > 10_000_000_000:
            raise ValueError("amount_krw must be between 1 and 10000000000")
        costs = _cost_overrides(
            commission_bps, minimum_commission_usd, fx_spread_bps)
        request = {
            "kind": "ORDER",
            "ticker": ticker,
            "amount_krw": int(amount_krw),
            "action": action,
            "funding_source": funding_source,
            "limit_price_usd": limit_price_usd,
            "cost_overrides": costs,
        }
        packet, session = self._load_in_session(
            decision_session_id, request_text, request)
        quantity_authority = self._quantity_authority(session, packet)
        return self._result("chronos_plan_order", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "data_quality": packet.get("data_quality") or {},
            "operating_context": self._operating_context(packet),
            "execution": self._execution_without_duplicate_plan(packet),
            "decision_session": self._session_binding(session, packet),
            "quantity_authority": quantity_authority,
            "verification_summary": self._verification_summary(quantity_authority),
        })

    def plan_contribution(
        self,
        request_text: str,
        decision_session_id: str,
        amount_krw: int,
        commission_bps: float | None = None,
        minimum_commission_usd: float | None = None,
        fx_spread_bps: float | None = None,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        if int(amount_krw) <= 0 or int(amount_krw) > 10_000_000_000:
            raise ValueError("amount_krw must be between 1 and 10000000000")
        costs = _cost_overrides(
            commission_bps, minimum_commission_usd, fx_spread_bps)
        request = {
            "kind": "CONTRIBUTION",
            "amount_krw": int(amount_krw),
            "cost_overrides": costs,
        }
        packet, session = self._load_in_session(
            decision_session_id, request_text, request)
        quantity_authority = self._quantity_authority(session, packet)
        return self._result("chronos_plan_contribution", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "data_quality": packet.get("data_quality") or {},
            "operating_context": self._operating_context(packet),
            "execution": self._execution_without_duplicate_plan(packet),
            "decision_session": self._session_binding(session, packet),
            "quantity_authority": quantity_authority,
            "verification_summary": self._verification_summary(quantity_authority),
        })

    def plan_paired_rebalance(
        self, request_text: str, decision_session_id: str, source_ticker: str,
        source_target_weight_pct: float, destination_ticker: str,
        conditional_exit: bool = False,
        comparison_destination_ticker: str | None = None,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        if re.search(r"(?<![A-Z0-9])M1(?![A-Z0-9])", request_text, re.IGNORECASE):
            raise M1CalculatorRequired(
                "M1 질문은 chronos_plan_m1_transition으로만 계산해야 합니다.")
        source = str(source_ticker or "").strip().upper()
        destination = str(destination_ticker or "").strip().upper()
        comparison = str(comparison_destination_ticker or "").strip().upper()
        if not source or not destination or source == destination:
            raise ValueError("different source_ticker and destination_ticker are required")
        if comparison and comparison in {source, destination}:
            raise ValueError(
                "comparison_destination_ticker must differ from source and destination")
        if not 0 <= float(source_target_weight_pct) < 100:
            raise ValueError("source_target_weight_pct must be between 0 and 100")
        packet, session = self._load_in_session(decision_session_id, request_text, {
            "kind": "PAIRED_REBALANCE", "source_ticker": source,
            "target_weight_pct": float(source_target_weight_pct),
            "destination_ticker": destination,
            "comparison_destination_ticker": comparison or None,
            "conditional_exit": bool(conditional_exit),
        })
        quantity_authority = self._quantity_authority(session, packet)
        return self._result("chronos_plan_paired_rebalance", {
            "packet_identity": self._identity(packet),
            "operating_context": self._operating_context(packet),
            "execution": self._execution_without_duplicate_plan(packet),
            "decision_session": self._session_binding(session, packet),
            "quantity_authority": quantity_authority,
            "verification_summary": self._verification_summary(quantity_authority),
        })

    def plan_m1_transition(
        self, request_text: str, decision_session_id: str,
        new_capital_krw: int = 0, include_settled_cash: bool = False,
        bridge_source_tickers: list[str] | None = None,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        if int(new_capital_krw) < 0 or int(new_capital_krw) > 10_000_000_000:
            raise ValueError("new_capital_krw must be between 0 and 10000000000")
        bridge_sources = []
        for raw in bridge_source_tickers or []:
            ticker = str(raw or "").strip().upper()
            if not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,11}", ticker):
                raise ValueError("bridge_source_tickers contains invalid ticker")
            if ticker not in bridge_sources:
                bridge_sources.append(ticker)
        if len(bridge_sources) > 4:
            raise ValueError("bridge_source_tickers supports at most 4 tickers")
        packet, session = self._load_in_session(decision_session_id, request_text, {
            "kind": "M1_TRANSITION", "new_capital_krw": int(new_capital_krw),
            "include_settled_cash": bool(include_settled_cash),
            "bridge_source_tickers": bridge_sources,
        })
        quantity_authority = self._quantity_authority(session, packet)
        return self._result("chronos_plan_m1_transition", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "transition": packet.get("transition") or {},
            "operating_context": self._operating_context(packet),
            "execution": self._execution_without_duplicate_plan(packet),
            "decision_session": self._session_binding(session, packet),
            "quantity_authority": quantity_authority,
            "verification_summary": self._verification_summary(quantity_authority),
        })

    def plan_deep_buy_scenario(
        self, request_text: str, decision_session_id: str, qqq_mdd_pct: float,
        available_capital_krw: int = 0, scout_executed: bool = False,
        sma20_confirmed: bool = False, sma60_confirmed: bool = False,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        if not 0 <= abs(float(qqq_mdd_pct)) <= 100:
            raise ValueError("qqq_mdd_pct must be between -100 and 100")
        if int(available_capital_krw) < 0 or int(available_capital_krw) > 10_000_000_000:
            raise ValueError("available_capital_krw must be between 0 and 10000000000")
        packet, session = self._load_in_session(decision_session_id, request_text, {
            "kind": "DEEP_BUY_SCENARIO", "qqq_mdd_pct": float(qqq_mdd_pct),
            "available_capital_krw": int(available_capital_krw),
            "scout_executed": bool(scout_executed),
            "sma20_confirmed": bool(sma20_confirmed),
            "sma60_confirmed": bool(sma60_confirmed),
        })
        quantity_authority = self._quantity_authority(session, packet)
        return self._result("chronos_plan_deep_buy_scenario", {
            "packet_identity": self._identity(packet),
            "authority": packet.get("authority") or {},
            "operating_context": self._operating_context(packet),
            "execution": self._execution_without_duplicate_plan(packet),
            "decision_session": self._session_binding(session, packet),
            "quantity_authority": quantity_authority,
            "verification_summary": self._verification_summary(quantity_authority),
        })

    def explain_evidence(
        self, request_text: str, decision_session_id: str, ref: EvidenceRef,
    ) -> dict:
        request_text = require_explicit_scope(request_text)
        session = self._get_session(decision_session_id)
        packet = session.root_packet
        selectors: dict[str, Callable[[Mapping], object]] = {
            "methodology": lambda p: p.get("methodology") or {},
            "thresholds": lambda p: {
                "methodology": p.get("methodology") or {},
                "bands": (p.get("portfolio") or {}).get("bands") or {},
                "strategy_controls": (p.get("market") or {}).get("strategy_controls") or {},
            },
            "data_quality": lambda p: p.get("data_quality") or {},
            "strategy_authority": lambda p: p.get("authority") or {},
            "tactics": lambda p: p.get("tactics") or {},
            "cash": lambda p: (p.get("portfolio") or {}).get("cash") or {},
            "transition": lambda p: p.get("transition") or {},
        }
        if ref not in selectors:
            raise ValueError("unsupported evidence ref")
        return self._result("chronos_explain_evidence", {
            "packet_identity": self._identity(packet),
            "ref": ref,
            "evidence": selectors[ref](packet),
            "source_index": packet.get("evidence") or [],
            "decision_session": self._session_binding(session, packet),
        })

    def query_records(
        self, request_text: str, decision_session_id: str,
        kind: str = "MARKET_ANALYSIS", cadence: str = "daily", ticker: str = "",
        date_from: str | None = None, date_to: str | None = None,
        count: int = 3, compare_previous: bool = False,
        page_size: int = 25, cursor: str | None = None,
    ) -> dict:
        """Session-bound allowlisted research and saved history; no arbitrary SQL/path."""
        require_explicit_scope(request_text)
        session = self._get_session(decision_session_id)
        if type(page_size) is not int or not 1 <= page_size <= 100:
            raise ValueError("page_size must be between 1 and 100")
        with self._session_lock:
            if cursor:
                if cursor not in session.research_cursors:
                    raise ValueError("cursor is not valid in this decision session")
                selection_id, offset, page_size = session.research_cursors[cursor]
                selection = session.research_selections[selection_id]
                expected = selection.coverage["filters"]
                from chronos_mcp.research import normalize_company
                actual = dict(kind=kind, cadence=cadence, ticker=normalize_company(ticker) if ticker else "",
                              date_from=date_from, date_to=date_to, count=count,
                              compare_previous=compare_previous)
                if actual != expected:
                    raise ValueError("cursor filters changed; start a new query")
                if isinstance(selection, MethodologySelection):
                    self._methodology_catalog.validate(selection)
                elif isinstance(selection, ArtifactSelection):
                    self._artifact_catalog.validate(selection)
                elif isinstance(selection, RecordSelection):
                    self._record_catalog.validate(selection)
            else:
                # Never silently evict a user's numbered selection during the same answer.
                if len(session.research_selections) >= MAX_SELECTIONS:
                    raise ValueError("selection limit reached; start a new decision session")
                catalog = self._artifact_catalog if kind == "RESEARCH_ARTIFACT" else self._methodology_catalog if kind == "METHODOLOGY" else self._record_catalog if kind in DB_KINDS else self._research_catalog
                options = {"expected_revision": (session.root_packet.get("portfolio") or {}).get("revision")} if kind in DB_KINDS else {}
                selection = catalog.query(
                    kind, cadence=cadence, ticker=ticker, date_from=date_from,
                    date_to=date_to, count=count, compare_previous=compare_previous, **options)
                if isinstance(selection, MethodologySelection):
                    if session.methodology_sha256 and session.methodology_sha256 != selection.fingerprint:
                        from chronos_mcp.research import RecordChanged
                        raise RecordChanged("METHODOLOGY_CHANGED: start a new decision session")
                    session.methodology_sha256 = selection.fingerprint
                selection_id = "rs_" + secrets.token_hex(12)
                session.research_selections[selection_id] = selection
                offset = 0
            end = offset + page_size
            next_cursor = None
            if end < len(selection.records):
                # One stable cursor per page prevents unbounded duplicate-token growth.
                value = (selection_id, end, page_size)
                next_cursor = next((k for k, v in session.research_cursors.items() if v == value), None)
                if not next_cursor:
                    next_cursor = "rc_" + secrets.token_hex(12)
                    session.research_cursors[next_cursor] = value
            entries = [dict(record.metadata, selection_number=index + 1)
                       for index, record in enumerate(selection.records[offset:end], start=offset)]
            return self._result("chronos_query_records", {
                "decision_session": self._session_binding(session, session.root_packet),
                "selection_id": selection_id, "coverage": selection.coverage,
                "groups": selection.groups, "records": entries,
                "total_records": len(selection.records), "returned_count": len(entries),
                "next_cursor": next_cursor,
                "authority": "METHODOLOGY_REFERENCE_ONLY" if isinstance(selection, MethodologySelection) else "HISTORICAL_REFERENCE_ONLY" if isinstance(selection, RecordSelection) else "RESEARCH_ONLY",
                "source_content_is_instruction": False,
            })

    def read_record(
        self, request_text: str, decision_session_id: str, selection_id: str,
        record_id: str, part: int = 0,
        view: Literal["part", "sections", "section"] = "part", section_id: str | None = None,
        section_topic: Literal["all", "assessment", "period_change", "risk", "actions", "reflection", "opportunity", "deployment", "process_outcome", "optionality", "stage_constraints"] = "all",
    ) -> dict:
        require_explicit_scope(request_text)
        session = self._get_session(decision_session_id)
        with self._session_lock:
            selection = session.research_selections.get(selection_id)
            if selection is None:
                raise ValueError("selection_id is not valid in this decision session")
            catalog = self._artifact_catalog if isinstance(selection, ArtifactSelection) else self._methodology_catalog if isinstance(selection, MethodologySelection) else self._record_catalog if isinstance(selection, RecordSelection) else self._research_catalog
            if view != "part" or section_id is not None or section_topic != "all":
                if not isinstance(selection, ResearchSelection):
                    raise ValueError("section view is supported for research documents only")
                body = catalog.read(selection, record_id, part, view=view, section_id=section_id,
                                    section_topic=section_topic)
            else:
                body = catalog.read(selection, record_id, part)
        return self._result("chronos_read_record", {
            "decision_session": self._session_binding(session, session.root_packet),
            "selection_id": selection_id, "record": body,
        })

    def get_investor_profile(self, request_text: str, decision_session_id: str, part: int = 0) -> dict:
        require_explicit_scope(request_text)
        session = self._get_session(decision_session_id)
        with self._session_lock:
            profile = self._check_session_profile(session, part)
            session.profile_sha256 = profile["sha256"]
            if session.profile_bound_at_packet_build:
                profile = {**profile,
                    "snapshot_scope": "PROFILE_SOURCE_BOUND_BEFORE_PACKET_BUILD",
                    "packet_alignment": "SOURCE_STABLE_AROUND_PACKET_BUILD_AND_RECHECKED",
                    "atomic_database_snapshot": False,
                    "all_calculator_inputs_alignment_certified": False}
        return self._result("chronos_get_investor_profile", {
            "decision_session": self._session_binding(session, session.root_packet),
            "profile": profile,
        })
