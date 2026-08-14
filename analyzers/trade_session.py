"""ASK의 후속 질문을 같은 결정론적 매매 검토 세션에 보수적으로 결속한다."""

from __future__ import annotations

import hashlib
import re
from typing import Mapping

from analyzers.execution_planner import parse_trade_intent


TRADE_KINDS = {
    "ORDER", "CONTRIBUTION", "PAIRED_REBALANCE", "M1_TRANSITION",
    "FUNDING_SHORTFALL", "DEEP_BUY_SCENARIO",
}


def resolve_trade_session(
    text: str, *, previous: Mapping | None = None,
    known_tickers: list[str] | None = None,
) -> tuple[dict, dict | None]:
    intent = parse_trade_intent(text, known_tickers)
    prior = dict(previous or {})
    related = bool(re.search(
        r"비중|신규\s*자금|새\s*돈|부족액|짝\s*매도|전환|M1|딥\s*바이|MDD|"
        r"CTA|QQQM|QLD|RSSB|EDV|KMLM|RSSY|GDE|AVUV", str(text or ""), re.IGNORECASE))
    comparison_followup = bool(
        prior
        and prior.get("kind") == "PAIRED_REBALANCE"
        and related
        and re.search(r"대신|비교|차이", str(text or ""))
    )
    if comparison_followup:
        previous_intent = dict(prior.get("last_intent") or {})
        mentions = list(intent.get("ticker_mentions") or [])
        source = str(previous_intent.get("source_ticker") or "").upper()
        prior_destination = str(
            previous_intent.get("destination_ticker") or "").upper()
        new_destination = next(
            (ticker for ticker in reversed(mentions)
             if ticker not in {source, prior_destination}), None)
        intent = {
            **previous_intent,
            "kind": "PAIRED_REBALANCE",
            "source_ticker": source or None,
            "destination_ticker": prior_destination or None,
            "comparison_destination_ticker": new_destination,
            "ticker_mentions": list(dict.fromkeys(
                [source, prior_destination, *mentions])),
            "confidence": "session",
            "raw": text,
            "continued_from_session": prior.get("session_id"),
        }
    elif not intent.get("kind") and prior and related:
        previous_intent = dict(prior.get("last_intent") or {})
        mentions = list(intent.get("ticker_mentions") or [])
        overlay = {
            key: value for key, value in intent.items()
            if value is not None and value != [] and key != "kind"
        }
        intent = {
            **previous_intent,
            **overlay,
            "kind": prior.get("kind"),
            "ticker_mentions": mentions or prior.get("tickers") or [],
            "confidence": "session",
            "raw": text,
            "continued_from_session": prior.get("session_id"),
        }
    if intent.get("kind") not in TRADE_KINDS:
        return intent, None
    tickers = list(dict.fromkeys(
        [*(prior.get("tickers") or []), *(intent.get("ticker_mentions") or [])]))
    seed = prior.get("session_id") or hashlib.sha256(
        str(text or "").encode("utf-8")).hexdigest()[:16]
    session = {
        "session_id": str(seed) if str(seed).startswith("trade_") else f"trade_{seed}",
        "kind": intent.get("kind"),
        "tickers": tickers,
        "turn_count": int(prior.get("turn_count") or 0) + 1,
        "last_intent": intent,
        "active": True,
    }
    intent["trade_session_id"] = session["session_id"]
    return intent, session
