"""Pure paired-book comparison. Enforces equal capital/flows/valuation dates.

QQQ plus declared residual cash is an explicit reference path, not an inferred
100% buy-and-hold strategy or evidence of equal realized transaction costs.
"""
import math

from analyzers.usd_account_replay import replay
from research_observations import ResearchError, digest, encode, keys

CONTRACT = "chronos.usd_account_comparison.v1"
ASSUMPTIONS = {"execution": "QQQ_DECLARED_CLOSE_FILLS", "costs": "EXPLICIT_PER_BOOK_NOT_EQUAL_COST_CERTIFICATION"}


def _flows(frame):
    return [(e["kind"], e["amount_usd"]) for e in frame["events"] if e["kind"] in ("DEPOSIT", "WITHDRAWAL")]


def compare(spec):
    keys(spec, ("contract", "account", "qqq", "benchmark_policy", "assumptions"))
    if spec["contract"] != CONTRACT or spec["benchmark_policy"] != "DECLARED_QQQ_AND_CASH_PATH":
        raise ResearchError("QQQ_COMPARISON_CONTRACT")
    assumptions = spec["assumptions"]
    keys(assumptions, (*ASSUMPTIONS, "qqq_units"))
    if any(assumptions[k] != v for k, v in ASSUMPTIONS.items()) or assumptions["qqq_units"] not in ("WHOLE", "FRACTIONAL"):
        raise ResearchError("QQQ_COMPARISON_ASSUMPTIONS")
    try:
        size = len(encode(spec))
    except (ValueError, TypeError):
        raise ResearchError("QQQ_COMPARISON_JSON") from None
    if size > 8_000_000:
        raise ResearchError("QQQ_COMPARISON_SIZE")
    account, benchmark = spec["account"], spec["qqq"]
    # Each book validates all events/fees/prices before any comparison is released.
    actual, reference = replay(account), replay(benchmark)
    ap, bp = actual["payload"], reference["payload"]
    if account["initial"]["date"] != benchmark["initial"]["date"] or [r["date"] for r in ap["rows"]] != [r["date"] for r in bp["rows"]]:
        raise ResearchError("QQQ_VALUATION_GRID_MISMATCH")
    if not math.isclose(ap["opening"]["nav_usd"], bp["opening"]["nav_usd"], rel_tol=0., abs_tol=1e-8):
        raise ResearchError("QQQ_INITIAL_CAPITAL_MISMATCH")
    initial = benchmark["initial"]
    if (set(initial["positions"]) != {"QQQ"} or initial["positions"]["QQQ"] <= 0
            or set(initial["prices"]) != {"QQQ"} or initial["pending"]):
        raise ResearchError("QQQ_REFERENCE_OPENING_BOOK")
    for account_frame, benchmark_frame in zip(account["sessions"], benchmark["sessions"]):
        if _flows(account_frame) != _flows(benchmark_frame):
            raise ResearchError("QQQ_EXTERNAL_FLOW_MISMATCH")
        if set(benchmark_frame["prices"]) != {"QQQ"}:
            raise ResearchError("QQQ_REFERENCE_PRICE_SCOPE")
        for event in benchmark_frame["events"]:
            if "ticker" in event and event["ticker"] != "QQQ":
                raise ResearchError("QQQ_REFERENCE_ASSET_SCOPE")
            if event["kind"] in ("BUY", "SELL") and event["price_usd"] != benchmark_frame["prices"]["QQQ"]:
                raise ResearchError("QQQ_DECLARED_CLOSE_FILL_MISMATCH")
            if assumptions["qqq_units"] == "WHOLE" and "quantity" in event and not float(event["quantity"]).is_integer():
                raise ResearchError("QQQ_WHOLE_UNIT_POLICY")
    if assumptions["qqq_units"] == "WHOLE" and any(not float(r["positions"].get("QQQ", 0)).is_integer() for r in [{"positions": initial["positions"]}, *bp["rows"]]):
        raise ResearchError("QQQ_WHOLE_UNIT_POLICY")
    aligned = [{"date": a["date"], "account_nav_usd": a["nav_usd"], "qqq_nav_usd": b["nav_usd"],
                "account_index_base_100": a["linked_index_base_100"], "qqq_index_base_100": b["linked_index_base_100"],
                "external_flow_usd": a["external_flow_usd"]} for a, b in zip(ap["rows"], bp["rows"])]
    payload = {"contract": CONTRACT, "state": "CALCULATED_DECLARED_PAIRED_BOOKS", "input_sha256": digest(spec),
               "scope": "SAME_CAPITAL_FLOW_GRID_QQQ_DECLARED_BOOK_NOT_CERTIFIED_BENCHMARK",
               "benchmark_policy": spec["benchmark_policy"], "assumptions": dict(assumptions),
               "initial_capital_tolerance_usd": 1e-8, "rows": aligned,
               "account_result_sha256": actual["sha256"], "qqq_result_sha256": reference["sha256"],
               "account_return_pct": ap["linked_return_pct"], "qqq_reference_return_pct": bp["linked_return_pct"],
               "return_difference_pp": ap["linked_return_pct"] - bp["linked_return_pct"],
               "ending_nav_difference_usd": ap["rows"][-1]["nav_usd"] - bp["rows"][-1]["nav_usd"],
               "account_costs_and_distributions": ap["costs_and_distributions"],
               "qqq_costs_and_distributions": bp["costs_and_distributions"],
               "account_return_certified": False, "benchmark_buy_hold_certified": False,
               "equal_cost_policy_certified": False, "source_authenticity_verified": False,
               "db_writes": False, "execution_authority": False, "external_network_used": False,
               "limitations": ["같은 초기 자본·외부 입출금·평가일을 대조한 선언 원장의 비교입니다.",
                               "QQQ와 선언한 잔여 현금 경로이며 QQQ 100% 매수보유나 자동 재투자 정책을 인증하지 않습니다.",
                               "각 원장의 명시 비용을 포함하지만 같은 실거래 비용 조건을 입증하지 않습니다.",
                               "일말 외부 흐름 가정과 제공 가격·기업행사·결제 입력의 진위/완전성 한계를 상속합니다."]}
    return {"payload": payload, "sha256": digest(payload)}
