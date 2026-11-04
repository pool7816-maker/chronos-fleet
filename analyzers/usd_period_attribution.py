"""Declared USD period P&L by security, distinct from FIFO/tax or return attribution."""
import math

from analyzers.usd_account_replay import replay
from research_observations import ResearchError, digest

CONTRACT = "chronos.usd_period_pnl_attribution.v1"


def calculate(spec):
    """Revalidate the complete book before attributing any declared dollar P&L.

    Period P&L = ending market value - opening market value + sales - buys
    - trade fees + gross distributions - withholding. Opening receivables and
    payables are opening capital, not new income when they settle.
    """
    result = replay(spec)
    return _from_validated_replay(spec, result)


def _from_validated_replay(spec, result):
    initial, frames = spec["initial"], spec["sessions"]
    body, records, account_costs = result["payload"], {}, []

    def record(ticker):
        if ticker not in records:
            records[ticker] = {"ticker": ticker, "opening_market_value_usd": 0.,
                               "ending_market_value_usd": 0., "purchases_usd": [],
                               "sales_usd": [], "trade_fees_usd": [],
                               "gross_distributions_usd": [], "withholding_usd": []}
        return records[ticker]

    for ticker, quantity in initial["positions"].items():
        if quantity > 0:
            record(ticker)["opening_market_value_usd"] = quantity * initial["prices"][ticker]
    for frame in frames:
        for event in frame["events"]:
            kind = event["kind"]
            if kind in ("BUY", "SELL"):
                row = record(event["ticker"])
                row["purchases_usd" if kind == "BUY" else "sales_usd"].append(event["quantity"] * event["price_usd"])
                row["trade_fees_usd"].append(event["fee_usd"])
            elif kind == "DIVIDEND":
                row = record(event["ticker"])
                row["gross_distributions_usd"].append(event["gross_usd"])
                row["withholding_usd"].append(event["withholding_usd"])
            elif kind in ("FEE", "TAX"):
                account_costs.append(event["amount_usd"])
    for ticker, quantity in body["rows"][-1]["positions"].items():
        if quantity > 0:
            record(ticker)["ending_market_value_usd"] = quantity * frames[-1]["prices"][ticker]
    rows = []
    for ticker in sorted(records):
        row = {key: math.fsum(value) if isinstance(value, list) else value
               for key, value in records[ticker].items()}
        row["net_period_pnl_usd"] = math.fsum([
            row["ending_market_value_usd"], -row["opening_market_value_usd"],
            row["sales_usd"], -row["purchases_usd"], -row["trade_fees_usd"],
            row["gross_distributions_usd"], -row["withholding_usd"]])
        rows.append(row)
    unallocated = -math.fsum(account_costs)
    attributed = math.fsum([*(r["net_period_pnl_usd"] for r in rows), unallocated])
    residual = attributed - body["net_investment_pnl_usd"]
    # This is floating-point reconciliation, never a strategy acceptance rule.
    if not math.isclose(attributed, body["net_investment_pnl_usd"], rel_tol=1e-10, abs_tol=1e-7):
        raise ResearchError("USD_ATTRIBUTION_NUMERIC_RECONCILIATION")
    payload = {"contract": CONTRACT, "state": "RECONCILED_DECLARED_PERIOD_PNL",
               "input_sha256": digest(spec), "replay_sha256": result["sha256"],
               "from_date": initial["date"], "through_date": frames[-1]["date"],
               "securities": rows, "unallocated_account_cost_pnl_usd": unallocated,
               "attributed_net_pnl_usd": attributed, "account_net_pnl_usd": body["net_investment_pnl_usd"],
               "reconciliation_residual_usd": residual,
               "numeric_tolerance": {"absolute_usd": 1e-7, "relative": 1e-10},
               "scope": "USD_DOLLAR_PNL_SINCE_DECLARED_OPENING_NOT_FIFO_OR_RETURN_CONTRIBUTION",
               "fifo_or_tax_basis_certified": False, "security_return_pct_calculated": False,
               "account_return_certified": False, "source_authenticity_certified": False,
               "db_writes": False, "external_network_used": False, "execution_authority": False,
               "limitations": ["시작 잔고의 평가액부터 발생한 달러 손익입니다. 과거 매입원가·FIFO 실현손익이 아닙니다.",
                               "종목별 손익률·시간가중 기여도는 계산하지 않습니다.",
                               "별도 수수료·세금은 종목에 임의 배분하지 않으며 외부 입출금은 손익에서 제외합니다.",
                               "배당은 수급권 발생일에 인식하며 미결제 금액의 결제는 손익을 다시 만들지 않습니다."]}
    return {"payload": payload, "sha256": digest(payload)}
