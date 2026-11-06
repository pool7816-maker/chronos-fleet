"""Pure observational trade candidates; never a financial command or deduper.

The caller verifies the external source manifest and supplies a read-only ledger
snapshot. This module checks source-response hashes/row binding where available,
keeps order history separate from detail observations, and projects no native
order/account IDs or broker messages. No files, DB, credentials or network I/O.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import re

from record_taxonomy import TRADE_ACTIONS

CONTRACT = "chronos.broker_trade_candidates.v1"
MAX_LEDGER_ROWS, MAX_ORDER_ROWS, MAX_MATCH_IDS = 10000, 600, 100
QUANTITY_TOLERANCE = Decimal("0.00000001")
PRICE_TOLERANCE = Decimal("0.00000001")
GROSS_TOLERANCE = Decimal("0.0001")
LABELS = {
    **TRADE_ACTIONS,
    "REVIEW_REQUIRED": "검토 필요·자동 반영 안 함",
    "POSSIBLE_MATCH": "유사한 기존 기록 있음·동일 거래 미확정",
    "AMBIGUOUS_MATCH": "기존 기록과의 대응이 여러 가지임",
    "BLOCKED": "근거 미확인·반영 차단",
    "NO_EXECUTIONS": "체결 수량 있는 관측 없음",
    "ORDER_DATE_ONLY": "주문일 기준·실제 체결일 별도 확인",
    "SOURCE_PARTIAL": "원천 조회가 일부 미완료",
    "SOURCE_BYTES_UNAVAILABLE": "원천 응답 바이트 근거 미확보",
    "SOURCE_ROWS_UNBOUND": "원천 행과 응답의 결속 미확인",
    "HISTORY_SUMMARY_CONFLICT": "조회 요약과 자원 상태 불일치",
    "UNMAPPED_SYMBOL": "종목 식별자 매핑 미확인",
    "ORDER_ID_INVALID": "주문 식별자 형식 미확인",
    "ORDER_DAY_INVALID": "주문일 형식 미확인",
    "ORDER_OUTSIDE_SCOPE": "요청 기간 밖 주문",
    "FUTURE_ORDER_DAY": "검토 시점 뒤의 주문일",
    "ACTION_UNKNOWN": "매수·매도 구분 미확인",
    "EXECUTION_NUMBER_INVALID": "체결 수량·단가·금액 미확인",
    "GROSS_MISMATCH": "수량×평균단가와 체결금액 불일치",
    "CURRENCY_UNKNOWN": "통화 미확인",
    "CURRENCY_UNSUPPORTED": "USD 외 통화·원장 반영 별도 검토",
    "DUPLICATE_ORDER_IDENTITY": "같은 주문 식별자의 관측이 여러 개임",
    "CONFLICTING_ORDER_REVISIONS": "같은 주문 식별자의 관측 내용이 다름",
    "ORDER_REVISION_CHAIN": "정정·취소 연결관계 검토 필요",
    "ORDER_CANCELLED_REVIEW": "취소 주문의 체결·원주문 관계 검토 필요",
    "DETAILS_UNVERIFIED": "체결번호 보완 상세 미확인",
    "LEDGER_ROWS_UNUSABLE": "일부 기존 원장 행을 대조에 사용할 수 없음",
    "AMBIGUOUS_EXISTING_MATCH": "동일 조건의 기존 기록이 여러 개임",
    "SHARED_EXISTING_MATCH": "같은 기존 기록이 여러 관측 후보와 대응함",
    "MATCH_REFERENCES_TRUNCATED": "기존 기록 후보가 표시 상한을 넘음",
    "FEE_UNKNOWN": "수수료 미확인",
    "USER_DECLARED_FEE_FREE": "지정 기간의 수수료 무료·사용자 확인",
    "SETTLEMENT_UNKNOWN": "결제일·결제 상태 미확인",
    "FX_UNKNOWN": "원장 적용 환율 미확인",
    "CROSS_ENDPOINT_NON_ATOMIC": "주문·상세·원장 관측시각이 서로 다름",
}
_BLOCKING = frozenset({
    "SOURCE_PARTIAL", "SOURCE_BYTES_UNAVAILABLE", "SOURCE_ROWS_UNBOUND", "HISTORY_SUMMARY_CONFLICT",
    "UNMAPPED_SYMBOL", "ORDER_ID_INVALID", "ORDER_DAY_INVALID", "ORDER_OUTSIDE_SCOPE",
    "FUTURE_ORDER_DAY", "ACTION_UNKNOWN", "EXECUTION_NUMBER_INVALID", "GROSS_MISMATCH",
    "CURRENCY_UNKNOWN", "CURRENCY_UNSUPPORTED", "DUPLICATE_ORDER_IDENTITY",
    "CONFLICTING_ORDER_REVISIONS", "ORDER_CANCELLED_REVIEW", "DETAILS_UNVERIFIED",
    "LEDGER_ROWS_UNUSABLE", "MATCH_REFERENCES_TRUNCATED",
})


class BrokerCandidateError(ValueError):
    """Fixed safe codes only; never include a supplied value or exception."""


def _fail(code):
    raise BrokerCandidateError(code)


def _encode(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                          separators=(",", ":")).encode("utf-8")
    except (ValueError, TypeError, OverflowError):
        _fail("BROKER_CANDIDATE_SCHEMA")


def _digest(value):
    return hashlib.sha256(_encode(value)).hexdigest()


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        _fail("BROKER_CANDIDATE_SOURCE_PIN")
    return value.lower()


def _instant(value):
    try:
        if not isinstance(value, str) or len(value) > 48:
            raise ValueError()
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        _fail("BROKER_CANDIDATE_TIME")


def _day(value, *, compact=False):
    pattern = r"[0-9]{8}" if compact else r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError()
    return datetime.strptime(value, "%Y%m%d").date() if compact else date.fromisoformat(value)


def _number(value):
    if type(value) not in (str, int, float) or len(str(value)) > 128:
        raise ValueError()
    text = str(value)
    if isinstance(value, str) and not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text):
        raise ValueError()
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError() from None
    if not number.is_finite() or number.copy_abs() > Decimal("1e15"):
        raise ValueError()
    return number


def _close(left, right, tolerance):
    with localcontext() as context:
        context.prec = 256
        return (left-right).copy_abs() <= tolerance


def _gross_matches(quantity, price, gross):
    with localcontext() as context:
        context.prec = 256
        # Per-share average-price rounding and 4dp source gross resolution.
        tolerance = max(GROSS_TOLERANCE, quantity.copy_abs()*Decimal("0.000000005"))
        return (quantity*price-gross).copy_abs() <= tolerance


def _integer(value, *, zero=False):
    if type(value) not in (int, str) or not re.fullmatch(r"[0-9]{1,19}", str(value)):
        raise ValueError()
    number = int(value)
    if not (0 if zero else 1) <= number < 2**63:
        raise ValueError()
    return number


def _ticker(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9.^-]{0,20}", value) is not None


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _fail("BROKER_CANDIDATE_SOURCE_HASH")
        result[key] = value
    return result


def _source_resource(value, reviewed):
    if (not isinstance(value, dict) or value.get("status") not in ("COMPLETE", "PARTIAL", "FAILED")
            or not isinstance(value.get("rows"), list)):
        _fail("BROKER_CANDIDATE_HISTORY")
    issues = [] if value["status"] == "COMPLETE" else ["SOURCE_PARTIAL"]
    pages = value.get("raw_pages")
    if not isinstance(pages, list) or len(pages) > 20:
        return value["rows"], [*issues, "SOURCE_BYTES_UNAVAILABLE"]
    flattened, all_rows_present = [], True
    for page in pages:
        if not isinstance(page, dict):
            _fail("BROKER_CANDIDATE_HISTORY")
        if _instant(page.get("read_at")) > reviewed:
            _fail("BROKER_CANDIDATE_FUTURE_SOURCE")
        raw, supplied_hash = page.get("raw_body_utf8"), page.get("source_sha256")
        if raw is None and supplied_hash is None:
            issues.append("SOURCE_BYTES_UNAVAILABLE")
        else:
            if not isinstance(raw, str) or hashlib.sha256(raw.encode("utf-8")).hexdigest() != _sha(supplied_hash):
                _fail("BROKER_CANDIDATE_SOURCE_HASH")
            try:
                decoded = json.loads(raw.encode("utf-8"), object_pairs_hook=_pairs,
                    parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
            except (ValueError, TypeError):
                _fail("BROKER_CANDIDATE_SOURCE_HASH")
            if _encode(decoded) != _encode(page.get("data")):
                _fail("BROKER_CANDIDATE_SOURCE_HASH")
        body = page.get("data")
        if (page.get("http_status") != 200 or not isinstance(body,dict)
                or body.get("rsp_cd") not in ("5766","5762","5820","5822")
                or body.get("tr_cont") not in ("0","1")):
            issues.append("SOURCE_PARTIAL")
        elif value["status"] == "COMPLETE" and page is pages[-1] and (
                body.get("tr_cont") != "0" or body.get("rsp_cd") == "5762"):
            issues.append("HISTORY_SUMMARY_CONFLICT")
        rows = body.get("data") if isinstance(body, dict) else None
        if not isinstance(rows, list):
            all_rows_present = False
        else:
            flattened.extend(rows)
    expected = flattened if value["status"] == "COMPLETE" else flattened[:len(value["rows"])]
    if not all_rows_present or _encode(value["rows"]) != _encode(expected):
        issues.append("SOURCE_ROWS_UNBOUND")
    if value["rows"] and not pages:
        issues.append("SOURCE_BYTES_UNAVAILABLE")
    return value["rows"], sorted(set(issues))


def _ledger(value, reviewed):
    if not isinstance(value, dict) or not isinstance(value.get("rows"), list) or len(value["rows"]) > MAX_LEDGER_ROWS:
        _fail("BROKER_CANDIDATE_LEDGER")
    observed = _instant(value.get("observed_at"))
    if observed > reviewed:
        _fail("BROKER_CANDIDATE_FUTURE_SOURCE")
    index, invalid = defaultdict(list), 0
    ids = set()
    for row in value["rows"]:
        try:
            if not isinstance(row, dict):
                raise ValueError()
            ident = _integer(row.get("id"))
            if ident in ids:
                raise ValueError()
            ids.add(ident)
            day, symbol, action = _day(row.get("date")), row.get("ticker"), row.get("action")
            quantity, price = _number(row.get("quantity")), _number(row.get("price"))
            if not _ticker(symbol) or action not in TRADE_ACTIONS or quantity <= 0 or price <= 0:
                raise ValueError()
            index[(day.isoformat(), symbol, action)].append((ident, quantity, price))
        except (ValueError, TypeError):
            invalid += 1
    # Bind the supplied snapshot, including an optional owner state token, while
    # exposing only its digest and the possible local row references.
    return index, invalid, _digest(value)


def _fee_overlay(value, reviewed):
    if value is None:
        return None
    required = {"kind", "confirmed_at", "from_date", "to_date"}
    try:
        if (not isinstance(value, dict) or not required <= set(value) or set(value)-required-{"provider"}
                or value["kind"] != "USER_DECLARED_FEE_FREE" or value.get("provider", "MERITZ") != "MERITZ"):
            raise ValueError()
        start, end = _day(value["from_date"]), _day(value["to_date"])
        if start > end or end > reviewed.astimezone(timezone(timedelta(hours=9))).date():
            raise ValueError()
        if _instant(value["confirmed_at"]) > reviewed:
            raise ValueError()
    except (ValueError, TypeError):
        _fail("BROKER_CANDIDATE_FEE_CONFIRMATION")
    return start, end


def build_candidates(history, existing_trades, *, reviewed_at, source_manifest_sha256,
                     fee_confirmation=None, symbols=None):
    """Build review-only observations; a possible ledger match is not dedup proof.

    ``symbols`` is an explicit source-iscd -> canonical ticker mapping. No suffix
    is guessed. The external manifest's file binding remains the caller's duty;
    its pin and the exact supplied history digest bind these observations.
    """
    reviewed, manifest_pin = _instant(reviewed_at), _sha(source_manifest_sha256)
    if (not isinstance(history, dict) or history.get("contract") != "chronos.broker_meritz_history.v1"
            or history.get("provider") != "meritz" or not isinstance(history.get("resources"), dict)
            or len(_encode(history)) > 16_000_000):
        _fail("BROKER_CANDIDATE_HISTORY")
    if "source_manifest_sha256" in history and _sha(history["source_manifest_sha256"]) != manifest_pin:
        _fail("BROKER_CANDIDATE_SOURCE_PIN")
    try:
        scope = history["scope"]
        first, last = _day(scope["from_date"]), _day(scope["to_date"])
        if first > last or scope.get("orders_date_basis") != "ORDER_DATE":
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        _fail("BROKER_CANDIDATE_HISTORY")
    mapping = {} if symbols is None else symbols
    if (not isinstance(mapping, dict) or len(mapping) > 5000 or any(
            not isinstance(key,str) or not 1 <= len(key) <= 32 or any(ord(c)<32 for c in key)
            or not _ticker(value) for key,value in mapping.items())):
        _fail("BROKER_CANDIDATE_SYMBOLS")
    orders, source_issues = _source_resource(history["resources"].get("orders"), reviewed)
    details, detail_issues = _source_resource(history["resources"].get("details"), reviewed)
    source_issues = sorted(set([*source_issues, *detail_issues]))
    if len(orders)>MAX_ORDER_ROWS or len(details)>20000 or any(not isinstance(row,dict) for row in orders+details):
        _fail("BROKER_CANDIDATE_HISTORY")
    summary = history.get("summary")
    if (not isinstance(summary,dict) or summary.get("status") != "COMPLETE"):
        source_issues.append("SOURCE_PARTIAL")
    elif any(not isinstance(history["resources"].get(name),dict)
             or history["resources"][name].get("status") != "COMPLETE"
             for name in ("orders","transactions","details")):
        source_issues.append("HISTORY_SUMMARY_CONFLICT")
    ledger, invalid_ledger, ledger_hash = _ledger(existing_trades, reviewed)
    if invalid_ledger:
        source_issues.append("LEDGER_ROWS_UNUSABLE")
    fee_range = _fee_overlay(fee_confirmation, reviewed)
    history_hash = _digest(history)
    identity_counts, identity_contents = Counter(), defaultdict(set)
    detail_keys = set()
    for row in details:
        try:
            _integer(row.get("cntg_no"))  # Zero is still an unconfirmed execution identifier.
            if _number(row.get("cntg_dqty")) <= 0:
                continue
            detail_keys.add((_day(row.get("oder_date"),compact=True).isoformat(),_integer(row.get("oder_no")),
                            row.get("iscd"),row.get("crcd")))
        except (ValueError,TypeError):pass
    for row in orders:
        try:
            key=(_day(row.get("oder_date"),compact=True).isoformat(),_integer(row.get("oder_no")))
            identity_counts[key]+=1
            identity_contents[key].add(_digest(row))
        except (ValueError,TypeError):pass
    candidates, unfilled = [], 0
    today = reviewed.astimezone(timezone(timedelta(hours=9))).date()
    for index,row in enumerate(orders):
        missing = [*source_issues,"SETTLEMENT_UNKNOWN","FX_UNKNOWN","CROSS_ENDPOINT_NON_ATOMIC"]
        day, order_no, quantity, price, gross, action = None,None,None,None,None,None
        try:
            day = _day(row.get("oder_date"),compact=True)
            if not first<=day<=last:missing.append("ORDER_OUTSIDE_SCOPE")
            if day>today:missing.append("FUTURE_ORDER_DAY")
        except (ValueError,TypeError):missing.append("ORDER_DAY_INVALID")
        try:order_no=_integer(row.get("oder_no"))
        except (ValueError,TypeError):missing.append("ORDER_ID_INVALID")
        try:
            quantity,price,gross=(_number(row.get(name)) for name in ("cntg_dqty","cntg_crnc_prc","cntg_camt"))
            if quantity==0 and price==0 and gross==0:
                unfilled+=1
                continue
            if quantity<=0 or price<=0 or gross<=0:raise ValueError()
            # Average price is reported to eight decimals. Include half its
            # per-share quantum plus the gross amount's 4-decimal resolution.
            if not _gross_matches(quantity,price,gross):missing.append("GROSS_MISMATCH")
        except (ValueError,TypeError):
            missing.append("EXECUTION_NUMBER_INVALID")
            quantity=price=gross=None
        symbol = mapping.get(row.get("iscd")) if isinstance(row.get("iscd"),str) else None
        if symbol is None:missing.append("UNMAPPED_SYMBOL")
        if row.get("seln_byov_clcd") in ("1","2"):
            action={"1":"SELL","2":"BUY"}[row["seln_byov_clcd"]]
        else:missing.append("ACTION_UNKNOWN")
        currency=row.get("crcd")
        if not isinstance(currency,str) or not re.fullmatch(r"[A-Z]{3}",currency):
            currency=None;missing.append("CURRENCY_UNKNOWN")
        elif currency!="USD":missing.append("CURRENCY_UNSUPPORTED")
        correction=row.get("oder_rctf_cncl_cls_code")
        try:original=_integer(row.get("orgl_oder_no"),zero=True)
        except (ValueError,TypeError):original=None;missing.append("ORDER_REVISION_CHAIN")
        if original or correction!="0":missing.append("ORDER_REVISION_CHAIN")
        if correction=="2":missing.append("ORDER_CANCELLED_REVIEW")
        if day is not None and order_no is not None:
            key=(day.isoformat(),order_no)
            if identity_counts[key]>1:missing.append("DUPLICATE_ORDER_IDENTITY")
            if len(identity_contents[key])>1:missing.append("CONFLICTING_ORDER_REVISIONS")
            try:
                if _integer(row.get("cntg_no"),zero=True)==0 and (*key,row.get("iscd"),currency) not in detail_keys:
                    missing.append("DETAILS_UNVERIFIED")
            except (ValueError,TypeError):missing.append("DETAILS_UNVERIFIED")
        fee=None
        if fee_range and day is not None and fee_range[0]<=day<=fee_range[1] and currency=="USD":fee="0"
        else:missing.append("FEE_UNKNOWN")
        matches=[]
        if day is not None and symbol and action and quantity is not None:
            for ident,held_qty,held_price in ledger.get((day.isoformat(),symbol,action),[]):
                if _close(quantity,held_qty,QUANTITY_TOLERANCE) and _close(price,held_price,PRICE_TOLERANCE):
                    matches.append(ident)
        if len(matches)>MAX_MATCH_IDS:missing.append("MATCH_REFERENCES_TRUNCATED")
        if len(matches)>1:missing.append("AMBIGUOUS_EXISTING_MATCH")
        state="AMBIGUOUS_MATCH" if len(matches)>1 else "POSSIBLE_MATCH" if matches else "REVIEW_REQUIRED"
        if _BLOCKING.intersection(missing):state="BLOCKED"
        identity=_digest({"contract":CONTRACT,"provider":"MERITZ","manifest":manifest_pin,
            "history":history_hash,"order_day":day.isoformat() if day else None,
            "order_number":order_no,"occurrence":index})
        candidates.append({"observational_candidate_id":identity,"provider":"MERITZ","symbol":symbol,
            "order_day":day.isoformat() if day else None,"action":action,
            "quantity":format(quantity,"f") if quantity is not None else None,
            "average_price":format(price,"f") if price is not None else None,
            "gross_amount":format(gross,"f") if gross is not None else None,"currency":currency,
            "fee_usd":fee,"fee_basis":"USER_DECLARED_FEE_FREE" if fee is not None else None,
            "trade_date_basis":"ORDER_DATE_ONLY","settlement_date":None,"fx_rate":None,
            "state":state,"missing_codes":sorted(set(missing)),
            "possible_existing_trade_ids":sorted(matches)[:MAX_MATCH_IDS],
            "possible_existing_trade_count":len(matches)})
    shared=Counter(ident for item in candidates for ident in item["possible_existing_trade_ids"])
    for item in candidates:
        if any(shared[ident]>1 for ident in item["possible_existing_trade_ids"]):
            item["missing_codes"]=sorted({*item["missing_codes"],"SHARED_EXISTING_MATCH"})
            if item["state"]!="BLOCKED":item["state"]="AMBIGUOUS_MATCH"
    counts={"order_rows":len(orders),"candidates":len(candidates),"unfilled_excluded":unfilled,
        "blocked":sum(c["state"]=="BLOCKED" for c in candidates),
        "possible_matches":sum(c["state"]=="POSSIBLE_MATCH" for c in candidates),
        "ambiguous_matches":sum(c["state"]=="AMBIGUOUS_MATCH" for c in candidates),
        "unusable_ledger_rows":invalid_ledger}
    state="BLOCKED" if counts["blocked"] or source_issues else "REVIEW_REQUIRED" if candidates else "NO_EXECUTIONS"
    return {"contract":CONTRACT,"state":state,"reviewed_at":reviewed.isoformat(),
        "source_manifest_sha256":manifest_pin,"history_sha256":history_hash,"ledger_sha256":ledger_hash,
        "fee_confirmation_sha256":_digest(fee_confirmation) if fee_confirmation is not None else None,
        "symbol_mapping_sha256":_digest(mapping),
        "source_manifest_binding_certified":False,"candidates":candidates,"counts":counts,
        "source_issues":sorted(set(source_issues)),"financial_import_allowed":False,"canonical_write":False,
        "original_opening_changed":False,"db_writes":False,"execution_authority":False}
