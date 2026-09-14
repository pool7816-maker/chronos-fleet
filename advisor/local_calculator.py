"""Structured, local-only entry to the same read-only advisor calculators."""
from __future__ import annotations

from advisor.ask_inputs import CALCULATOR_CHOICES, confirm_calculator_inputs, confirmation_summary


def calculate_strategy_review(kind: str, values: dict) -> dict:
    """Validate explicit inputs before reading sources; never call a provider."""
    if kind not in CALCULATOR_CHOICES:
        raise ValueError("unsupported strategy calculator")
    question = CALCULATOR_CHOICES[kind]
    intent = confirm_calculator_inputs({"kind": kind}, question, values)

    # The existing MCP loader uses DB-only regime/planning inputs and saved costs.
    # No server, connection, model request or operational write is started here.
    from chronos_mcp.service import LivePacketLoader
    from advisor.response_guard import finalize_provider_reply

    packet = LivePacketLoader()(question, intent)
    execution = packet["execution"]
    response = finalize_provider_reply(
        "", None, execution.get("plan"), provider_called=False, execution=execution)
    if not response.text:
        raise ValueError("calculator returned no guarded result")
    quantity = execution.get("quantity_authority") or {}
    return {
        "text": response.text,
        "confirmation": confirmation_summary(intent),
        "blocked": response.rejected,
        "identity": packet["identity"],
        "plan_id": quantity.get("plan_id"),
        "plan_hash": quantity.get("plan_hash"),
    }
