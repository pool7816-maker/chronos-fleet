"""Bounded AST-literal review of an explicit historical import, never execution.

Literal agreement traces an import representation, not broker truth, initial
capital, deposit timing, the execution of a script, or authority to undo changes.
"""
import ast
from collections import Counter, defaultdict
import hashlib
import math
import re

from research_observations import ResearchError, day, digest, number
from analyzers.account_ledger_review import COLUMNS, review
from legacy_cash_rules import RECONSTRUCTED_BUY_MEMO

CONTRACT = "chronos.historical_trade_origin.v1"
MAX_SOURCE_BYTES, MAX_ROWS = 1_000_000, 10_000


def parse_import_literals(source, expected_sha256):
    if (not isinstance(source, bytes) or len(source) > MAX_SOURCE_BYTES
            or not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
            or hashlib.sha256(source).hexdigest() != expected_sha256):
        raise ResearchError("ORIGIN_SOURCE_HASH_OR_SIZE")
    try:
        tree = ast.parse(source.decode("utf-8-sig"))
        if sum(1 for _ in ast.walk(tree)) > 50_000:
            raise ValueError()
        literals = {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in ("RAW_TRADES", "TICKER_MAP"):
                        if target.id in literals:
                            raise ValueError()
                        literals[target.id] = ast.literal_eval(node.value)
        raw, mapping = literals["RAW_TRADES"], literals["TICKER_MAP"]
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ROWS or not isinstance(mapping, dict) or len(mapping) > 500:
            raise ValueError()
        if any(not isinstance(k, str) or not k or len(k) > 100 or not isinstance(v, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", v) for k, v in mapping.items()):
            raise ValueError()
    except (SyntaxError, UnicodeError, ValueError, KeyError, TypeError, RecursionError):
        raise ResearchError("ORIGIN_LITERAL_CONTRACT") from None
    records = []
    for index, raw_row in enumerate(raw, 1):
        if not isinstance(raw_row, (list, tuple)) or len(raw_row) != 6:
            raise ResearchError("ORIGIN_ROW_CONTRACT")
        date, name, action, quantity, price, fx = raw_row
        day(date)
        if not isinstance(name, str) or len(name) > 200 or action not in ("구매", "판매"):
            raise ResearchError("ORIGIN_ROW_CONTRACT")
        ticker = next((v for k, v in mapping.items() if k in name), name)
        if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker):
            raise ResearchError("ORIGIN_TICKER_MAPPING")
        q, p, f = number(quantity, 1e-12, 1e12), number(price, 1e-12, 1e12), number(fx, 1e-12, 1e8)
        amount = number(q * p * f, 1e-12, 1e18)
        records.append({"source_row": index, "date": date, "ticker": ticker,
                        "action": "BUY" if action == "구매" else "SELL",
                        "quantity": q, "price": p, "amount_krw": amount})
    return {"contract": CONTRACT, "source_sha256": expected_sha256, "records": records,
            "interpretation": "REVIEWED_LEGACY_IMPORT_ALL_LITERAL_LAYOUT",
            "legacy_code_executed": False, "broker_original_verified": False}


def compare(source, expected_sha256, ledger_rows, end):
    parsed = parse_import_literals(source, expected_sha256)
    ledger_review = review(ledger_rows, end)
    invalid = set(ledger_review["invalid_row_ids"])
    current = [dict(zip(COLUMNS, r)) for r in ledger_rows if r[0] not in invalid and r[1] <= end]
    historical = [r for r in parsed["records"] if r["date"] <= end]
    assets = [r for r in current if r["ticker"] != "CASH"]
    fields = ("date", "ticker", "action", "quantity", "price", "amount_krw")
    existing = Counter(tuple(r[k] for k in fields) for r in assets)
    matched = 0
    for row in historical:
        key = tuple(row[k] for k in fields)
        if existing[key]:
            existing[key] -= 1
            matched += 1
    reconstructed = [r for r in current if r["ticker"] == "CASH" and r["memo"] == RECONSTRUCTED_BUY_MEMO]
    sums = {}
    for name, rows in (("current", assets), ("historical", historical)):
        daily = defaultdict(list)
        for row in rows:
            if row["action"] == "BUY":
                daily[row["date"]].append(row["quantity"] * row["price"])
        sums[name] = {d: math.fsum(v) for d, v in daily.items()}
    # Only arithmetic diagnostics: no new cash records or source-role promotion.
    relations = {name: {"daily_buy_gross_equal_within_tolerance": sum(
        r["date"] in daily and math.isclose(daily[r["date"]], r["quantity"], rel_tol=1e-12, abs_tol=1e-8)
        for r in reconstructed), "daily_buy_date_count": len(daily)} for name, daily in sums.items()}
    return {"contract": CONTRACT, "end": end, "state": "IMPORT_REPRESENTATION_REVIEW_ONLY",
            "historical_source_sha256": parsed["source_sha256"], "ledger_source_sha256": ledger_review["source_sha256"],
            "historical_rows": len(historical), "historical_rows_matching_current_exactly": matched,
            "historical_rows_not_matching_current_exactly": len(historical)-matched,
            "current_asset_rows": len(assets), "reconstructed_cash_rows": len(reconstructed),
            "daily_arithmetic_relations": relations,
            "arithmetic_tolerance": {"relative": 1e-12, "absolute_usd": 1e-8},
            "broker_original_verified": False, "initial_capital_verified": False,
            "deposit_timing_verified": False, "reconstruction_generator_identified": False,
            "db_writes": False, "normalization_authorized": False,
            "limitations": ["Git literal과 일치해도 증권사 원본의 진위나 완전성, 해당 스크립트 실행 이력은 입증되지 않습니다.",
                            "현재값과 다른 과거 숫자를 정정 권위로 사용하거나 종결한 원가 대사를 다시 열지 않습니다.",
                            "매수 총액과 역산 현금의 산술 관계는 실제 외부 입금·입금일·초기 자본을 입증하지 않습니다."]}
