"""Explicit read-only memo evidence review. No writer or automatic normalization."""
from collections import Counter
from datetime import date
import hashlib
import json
import math

from legacy_cash_rules import AUTO_RE, INTERNAL_RE, DEPOSIT_RE, RECONSTRUCTED_BUY_MEMO
from record_taxonomy import TRADE_LEG_LABELS

CONTRACT = "chronos.account_ledger_review.v1"
MAX_ROWS = 50_000
MAX_BYTES = 8_000_000
COLUMNS = ("rowid", "date", "ticker", "action", "quantity", "price", "amount_krw", "trade_group_id", "leg_type", "memo")
HINTS = {"INTERNAL_AUTO_MARKER": "자동 현금 표식", "INTERNAL_MARKER": "내부 이동 표식",
         "DERIVED_BUY_FUNDING_MARKER": "매수분 역산 기록 표식",
         "EXTERNAL_MARKER": "외부 입출금 표식", "CONFLICTING_MARKERS": "서로 충돌하는 표식",
         "UNKNOWN": "분류 근거 미확인"}


class LedgerReviewError(ValueError):
    pass


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _hash(value):
    return hashlib.sha256(_encode(value)).hexdigest()


def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def memo_hint(memo):
    if memo == RECONSTRUCTED_BUY_MEMO:
        return "DERIVED_BUY_FUNDING_MARKER"
    internal, external = bool(INTERNAL_RE.search(memo)), bool(DEPOSIT_RE.search(memo))
    if internal and external:
        return "CONFLICTING_MARKERS"
    if AUTO_RE.search(memo):
        return "INTERNAL_AUTO_MARKER"
    if internal:
        return "INTERNAL_MARKER"
    return "EXTERNAL_MARKER" if external else "UNKNOWN"


def capture(con):
    if not con.in_transaction:
        raise LedgerReviewError("LEDGER_REVIEW_OWNER_TRANSACTION_REQUIRED")
    columns = "+".join(f"COALESCE(length({c}),0)" for c in COLUMNS)
    count, size = con.execute(f"SELECT COUNT(*),COALESCE(SUM({columns}),0) FROM trades").fetchone()
    if count > MAX_ROWS or size > MAX_BYTES:
        raise LedgerReviewError("LEDGER_REVIEW_SOURCE_LIMIT")
    rows = [list(r) for r in con.execute(f"SELECT {','.join(COLUMNS)} FROM trades ORDER BY rowid LIMIT ?", (MAX_ROWS+1,))]
    return rows


def review(rows, end):
    try:
        cutoff = date.fromisoformat(end)
        if cutoff.isoformat() != end:
            raise ValueError()
        if (not isinstance(rows, list) or len(rows) > MAX_ROWS
                or any(not isinstance(r, list) or len(r) != len(COLUMNS) for r in rows)
                or any(v is not None and type(v) not in (str, int, float) for r in rows for v in r)
                or len(_encode(rows)) > MAX_BYTES):
            raise ValueError()
    except (ValueError, TypeError):
        raise LedgerReviewError("LEDGER_REVIEW_CONTRACT") from None
    seen, items, invalid = set(), [], []
    for row in rows:
        item = dict(zip(COLUMNS, row))
        rid = item["rowid"]
        if type(rid) is not int or rid <= 0 or rid in seen:
            raise LedgerReviewError("LEDGER_REVIEW_ROW_ID")
        seen.add(rid)
        try:
            day = date.fromisoformat(item["date"])
            if day.isoformat() != item["date"] or item["action"] not in ("BUY", "SELL"):
                raise ValueError()
            if not isinstance(item["ticker"], str) or not item["ticker"] or not _positive(item["quantity"]) or not _positive(item["price"]):
                raise ValueError()
            if item["memo"] is not None and not isinstance(item["memo"], str):
                raise ValueError()
        except (ValueError, TypeError):
            invalid.append(rid)
            continue
        if day <= cutoff:
            items.append(item)
    claimed = {r["trade_group_id"] for r in items if r["leg_type"] == "AUTO_CASH" and r["trade_group_id"]}
    assets = [r for r in items if r["ticker"] != "CASH" and r["leg_type"] in (None, "", "ASSET")
              and r["trade_group_id"] not in claimed]
    cash = [r for r in items if r["ticker"] == "CASH" and r["leg_type"] in (None, "")]
    asset_index, cash_keys = {}, Counter()
    for row in assets:
        if _positive(row["amount_krw"]):
            asset_index.setdefault((row["date"], row["amount_krw"], row["action"]), []).append(row["rowid"])
    for row in cash:
        if (not row["trade_group_id"] and _positive(row["amount_krw"])
                and memo_hint(row["memo"] or "") in ("INTERNAL_AUTO_MARKER", "INTERNAL_MARKER")):
            cash_keys[(row["date"], row["amount_krw"], "SELL" if row["action"] == "BUY" else "BUY")] += 1
    proposals = []
    for row in cash:
        hint = memo_hint(row["memo"] or "")
        matches = []
        pair_key = None
        if (hint in ("INTERNAL_AUTO_MARKER", "INTERNAL_MARKER") and _positive(row["amount_krw"])
                and not row["trade_group_id"]):
            pair_key = (row["date"], row["amount_krw"], "SELL" if row["action"] == "BUY" else "BUY")
            matches = asset_index.get(pair_key, [])
        pair_state = ("EXISTING_GROUP_UNREVIEWED" if row["trade_group_id"] else
                      "UNIQUE_MUTUAL_CANDIDATE" if len(matches) == 1 and cash_keys[pair_key] == 1 else
                      "AMBIGUOUS_CANDIDATES" if matches else "NO_PAIR_EVIDENCE")
        same = asset_index.get((row["date"], row["amount_krw"], row["action"]), []) if _positive(row["amount_krw"]) else []
        opposite = asset_index.get((row["date"], row["amount_krw"], "SELL" if row["action"] == "BUY" else "BUY"), []) if _positive(row["amount_krw"]) else []
        proposals.append({"row_id": row["rowid"], "date": row["date"], "row_sha256": _hash([row[c] for c in COLUMNS]),
                          "hint": hint, "label": HINTS[hint], "candidate_asset_rows": matches[:20],
                          "candidate_asset_row_count": len(matches), "candidate_preview_truncated": len(matches) > 20,
                          "pair_state": pair_state,
                          "same_direction_asset_count": len(same), "opposite_direction_asset_count": len(opposite),
                          "same_direction_preview_rows": same[:20], "opposite_direction_preview_rows": opposite[:20],
                          "state": "REVIEW_REQUIRED", "operating_classification_changed": False})
    return {"contract": CONTRACT, "end": end, "state": "REVIEW_REQUIRED", "source_sha256": _hash(rows),
            "rows_through_end": len(items), "unclassified_cash_rows": len(cash),
            "hint_counts": dict(sorted(Counter(p["hint"] for p in proposals).items())),
            "pair_counts": dict(sorted(Counter(p["pair_state"] for p in proposals).items())),
            "empty_legacy_cash_memos": sum(not (r["memo"] or "").strip() for r in cash),
            "reconstructed_cash_marker_rows": sum(r["ticker"] == "CASH" and r["memo"] == RECONSTRUCTED_BUY_MEMO for r in items),
            "reconstructed_marker_on_explicit_external_rows": sum(r["ticker"] == "CASH" and r["memo"] == RECONSTRUCTED_BUY_MEMO and r["leg_type"] in ("EXTERNAL_CASH", "RECONCILIATION_EXTERNAL") for r in items),
            "economic_match_summary": {"same_direction_only": sum(p["same_direction_asset_count"] > 0 and not p["opposite_direction_asset_count"] for p in proposals),
                                       "opposite_direction_only": sum(p["opposite_direction_asset_count"] > 0 and not p["same_direction_asset_count"] for p in proposals),
                                       "both_directions": sum(p["same_direction_asset_count"] > 0 and p["opposite_direction_asset_count"] > 0 for p in proposals),
                                       "neither_direction": sum(not p["same_direction_asset_count"] and not p["opposite_direction_asset_count"] for p in proposals)},
            "unrecognized_explicit_leg_rows": sum(r["leg_type"] not in (None, "") and r["leg_type"] not in TRADE_LEG_LABELS for r in items),
            "invalid_row_ids": invalid, "proposals": proposals,
            "source_rules": {"auto": AUTO_RE.pattern, "internal": INTERNAL_RE.pattern, "external": DEPOSIT_RE.pattern,
                             "derived_buy_funding_exact_memo": RECONSTRUCTED_BUY_MEMO},
            "db_writes": False, "normalization_authorized": False, "account_return_certified": False,
            "limitations": ["메모 표식은 원문 근거 검토 후보이며 실제 입출금·내부 정산을 확정하지 않습니다.",
                            "매수분 역산 기록 표식은 실제 외부 입금 증빙이 아닙니다. 생성 코드·실행 이력·원래 입금일도 별도 확인 전입니다.",
                            "같은 날짜·원화 금액·반대 방향의 유일 후보도 수수료·결제·생성 이력 대사 전입니다.",
                            "같은 방향/반대 방향의 금액 일치는 메모와 독립된 대조 단서이며 입출금·내부 정산 역할을 확정하지 않습니다.",
                            "기존 그룹과 명시 leg를 수정하지 않으며 초기 잔고나 누락 사건을 합성하지 않습니다."]}
