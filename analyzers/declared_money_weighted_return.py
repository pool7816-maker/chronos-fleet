"""Pure ACT/365 money-weighted return for explicit dated cash flows.

Only a single sign change after same-day aggregation certifies a unique positive
discount-factor root. Other patterns are reported as unresolved, never selected
by an arbitrary Newton guess. No source, account, tax or strategy certification.
"""
from collections import defaultdict
import math

from research_observations import ResearchError, day, digest, keys, number

CONTRACT = "chronos.declared_money_weighted_return.v1"
MAX_FLOWS = 50002


def calculate(flows):
    if not isinstance(flows, list) or not 2 <= len(flows) <= MAX_FLOWS:
        raise ResearchError("MWR_FLOW_COUNT")
    grouped = defaultdict(list)
    original = []
    for item in flows:
        keys(item, ("date", "amount"))
        on = day(item["date"])
        amount = number(item["amount"], -1e18, 1e18)
        grouped[on].append(amount)
        original.append({"date":on.isoformat(),"amount":amount})
    normalized = [{"date":on.isoformat(), "amount":math.fsum(values)} for on,values in sorted(grouped.items())]
    nonzero = [item for item in normalized if item["amount"] != 0]
    signs = [1 if item["amount"] > 0 else -1 for item in nonzero]
    changes = sum(a != b for a,b in zip(signs,signs[1:]))
    payload = {"contract":CONTRACT,"input_sha256":digest(original),"cash_flows":normalized,"sign_changes":changes,
               "day_count":"ACT/365","annualized_return_pct":None,"log_one_plus_annual_rate":None,
               "root_uniqueness_certified":False,"account_return_certified":False,"source_authenticity_certified":False,
               "db_writes":False,"external_network_used":False,"execution_authority":False}
    def result(state):
        payload["state"] = state
        return {"payload":payload,"sha256":digest(payload)}
    if len(nonzero) < 2 or nonzero[0]["date"] == nonzero[-1]["date"]:
        return result("INSUFFICIENT_DATED_NONZERO_FLOWS")
    if not ({-1,1} <= set(signs)):
        return result("NO_FINITE_IRR_OPPOSITE_SIGNS_REQUIRED")
    if changes != 1:
        return result("UNRESOLVED_MULTIPLE_SIGN_CHANGES")
    first = day(nonzero[0]["date"])
    terms = [(math.log(abs(item["amount"])), (day(item["date"])-first).days/365.,
              1 if item["amount"] > 0 else -1) for item in nonzero]
    def scaled_npv(log_rate):
        exponents = [log_amount-log_rate*years for log_amount,years,_ in terms]
        largest = max(exponents)
        return math.fsum(sign*math.exp(exponent-largest) for exponent,(_,_,sign) in zip(exponents,terms))
    # In log(1+r), every finite real y maps to a valid r > -1. Scaling avoids
    # overflow in discounted values without changing the sign or root.
    lo, hi = -1., 1.
    for _ in range(22):
        fl, fh = scaled_npv(lo), scaled_npv(hi)
        if fl == 0 or fh == 0 or (fl < 0) != (fh < 0): break
        lo *= 2; hi *= 2
    else:
        return result("NUMERICAL_BRACKET_UNRESOLVED")
    root = lo if fl == 0 else hi if fh == 0 else None
    iterations = 0
    if root is None:
        for iterations in range(1,257):
            middle = (lo+hi)/2
            fm = scaled_npv(middle)
            if fm == 0 or hi-lo <= 1e-13*max(1.,abs(middle)):
                root=middle; break
            if (fl < 0) == (fm < 0): lo,fl=middle,fm
            else: hi,fh=middle,fm
        if root is None:
            return result("NUMERICAL_CONVERGENCE_UNRESOLVED")
    residual = abs(scaled_npv(root))
    payload.update(log_one_plus_annual_rate=root,scaled_npv_residual=residual,iterations=iterations,
                   root_uniqueness_certified=True)
    try:
        rate = math.expm1(root)
        if not math.isfinite(rate*100) or rate <= -1:
            raise OverflowError()
    except OverflowError:
        return result("UNIQUE_ROOT_OUTSIDE_FLOAT_RATE_RANGE")
    if residual > 1e-9:
        return result("NUMERICAL_RESIDUAL_UNRESOLVED")
    payload["annualized_return_pct"] = rate*100
    return result("CALCULATED_UNIQUE_DECLARED_IRR")


def review_usd_replay(spec):
    """Recompute the existing normalized USD book, then derive investor flows.

    Opening NAV is an outflow, contributions outflows, withdrawals inflows,
    final NAV an inflow on the final close. The base replay's EOD assumption
    and pending-receivable valuation remain explicit.
    """
    from analyzers.usd_account_replay import replay
    base = replay(spec)
    p = base["payload"]
    flows = [{"date":p["opening"]["date"],"amount":-p["opening"]["nav_usd"]}]
    flows.extend({"date":row["date"],"amount":-row["external_flow_usd"]} for row in p["rows"] if row["external_flow_usd"] != 0)
    flows.append({"date":p["rows"][-1]["date"],"amount":p["rows"][-1]["nav_usd"]})
    metric = calculate(flows)
    payload = {"contract":"chronos.usd_declared_return_review.v1","state":"CALCULATED_DECLARED_USD_RETURN_REVIEW",
               "input_sha256":digest(spec),"replay_sha256":base["sha256"],
               "replay":base,"money_weighted_return":metric,"flow_timing":spec["flow_timing"],
               "scope":"DECLARED_USD_BOOK_NOT_CERTIFIED_ACCOUNT_RETURN","account_return_certified":False,
               "historical_initial_capital_reconstructed":False,"production_connected":False,
               "source_authenticity_certified":False,"db_writes":False,"external_network_used":False,"execution_authority":False,
               "limitations":["입력한 시작 잔고와 후속 사실·가격의 계산입니다. 실제 계좌 전체 성과를 인증하지 않습니다.",
                              "장중 입출금 시각은 복원하지 않으며 기존 일말 배치와 미결제 평가 가정을 유지합니다.",
                              "부호 변화가 여러 번이면 해가 하나임을 확인하지 못해 금액가중 수익률을 표시하지 않습니다.",
                              "KRW·세법상 수익률·FIFO 실현/미실현 기여는 이 계산에 포함하지 않습니다."]}
    return {"payload":payload,"sha256":digest(payload)}
