"""Portable, standard-library-only link sealing for NEW company forecast exports.

No API, DB, Drive access, import-time I/O, old-file repair, or investment calculation.
Upload this file to the research-producing ChatGPT project; call publish_new only
after preparing a new, unfrozen Card C draft from the final Card B file.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

CONTRACT = "chronos.card_b_link.v1"
ALGORITHM = "SHA256_FILE_BYTES"
MAX_BYTES = 2_000_000
KST = timezone(timedelta(hours=9))


def _pairs(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError("DUPLICATE_JSON_KEY")
        obj[key] = value
    return obj


def parse_json(raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise ValueError("FILE_SIZE_LIMIT")
    def reject_constant(_):
        raise ValueError("NONFINITE_JSON_NUMBER")
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_pairs, parse_constant=reject_constant)
    if not isinstance(obj, dict):
        raise ValueError("JSON_OBJECT_REQUIRED")
    # Also reject overflowing finite numeric tokens such as 1e999.
    json.dumps(obj, allow_nan=False)
    return obj


def _read(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("INPUT_MUST_BE_BOUNDED_REGULAR_FILE")
    with path.open("rb") as source:
        raw = source.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("FILE_SIZE_LIMIT")
    return raw


def _ticker(obj: dict) -> str:
    ticker = obj.get("ticker")
    if not isinstance(ticker, str) or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", ticker):
        raise ValueError("EXPLICIT_TICKER_REQUIRED")
    return ticker


def _day(value) -> str:
    if not isinstance(value, str):
        raise ValueError("EXPLICIT_ANALYSIS_DATE_REQUIRED")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value).isoformat()
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("TIMESTAMP_TIMEZONE_REQUIRED")
    return parsed.astimezone(KST).date().isoformat()


def card_b_day(obj: dict) -> str:
    days = {_day(obj[key]) for key in ("last_analyzed_at", "analysis_as_of", "analysis_date", "as_of_date") if obj.get(key) is not None}
    if len(days) != 1:
        raise ValueError("CARD_B_DATE_MISSING_OR_CONFLICTING")
    return next(iter(days))


def verify_link(card_b_raw: bytes, card_c: dict, card_b_name: str) -> dict:
    """Check an explicit v1 reference. This is NOT semantic QA or a signature."""
    ref = card_c.get("input_cardB_ref")
    if not isinstance(ref, dict) or ref.get("contract") != CONTRACT or ref.get("algorithm") != ALGORITHM:
        raise ValueError("UNSUPPORTED_LINK_CONTRACT")
    obj = parse_json(card_b_raw)
    digest = hashlib.sha256(card_b_raw).hexdigest()
    if (ref.get("filename") != card_b_name
            or not re.fullmatch(r"[A-Za-z0-9_.-]+\.json", card_b_name)
            or Path(card_b_name).name != card_b_name):
        raise ValueError("LINK_FILENAME_MISMATCH_OR_UNSAFE")
    if ref.get("sha256") != digest or card_c.get("input_cardB_hash") != digest:
        raise ValueError("LINK_HASH_MISMATCH")
    if ref.get("size_bytes") != len(card_b_raw) or type(ref.get("size_bytes")) is not int:
        raise ValueError("LINK_SIZE_MISMATCH")
    if ref.get("ticker") != _ticker(obj) or _ticker(card_c) != _ticker(obj):
        raise ValueError("LINK_TICKER_MISMATCH")
    if ref.get("analysis_date") != card_b_day(obj) or card_c.get("cardB_last_analyzed_at") != card_b_day(obj):
        raise ValueError("LINK_DATE_MISMATCH")
    if card_b_day(obj) > _day(card_c.get("forecast_as_of")):
        raise ValueError("CARD_B_AFTER_FORECAST")
    return {"state": "LINK_VERIFIED", "contract": CONTRACT, "algorithm": ALGORITHM,
            "sha256": digest, "semantic_qa_verified": False,
            "producer_authenticity_verified": False, "execution_authority": False}


def publish_new(card_b_path: str | Path, draft_path: str | Path,
                output_dir: str | Path, *, confirm_new: bool = False,
                now: datetime | None = None) -> dict:
    """Explicit new-export boundary; never modifies inputs or an existing directory.

    A caller can lie about draft status; no program can prove that a model used an
    input during reasoning. We certify final export linkage only, not that claim.
    """
    if confirm_new is not True:
        raise ValueError("EXPLICIT_NEW_EXPORT_CONFIRMATION_REQUIRED")
    b_path, c_path, out = Path(card_b_path), Path(draft_path), Path(output_dir)
    if out.exists():
        raise ValueError("OUTPUT_DIRECTORY_MUST_NOT_EXIST")
    b_raw, c_raw = _read(b_path), _read(c_path)
    b, draft = parse_json(b_raw), parse_json(c_raw)
    ticker, b_date = _ticker(b), card_b_day(b)
    if _ticker(draft) != ticker:
        raise ValueError("TICKER_MISMATCH")
    clock = now or datetime.now(KST)
    if clock.tzinfo is None:
        raise ValueError("CLOCK_TIMEZONE_REQUIRED")
    forecast_day = _day(draft.get("forecast_as_of"))
    if forecast_day != clock.astimezone(KST).date().isoformat() or b_date > forecast_day:
        raise ValueError("NEW_FORECAST_MUST_BE_TODAY_NO_BACKDATED_SEALING")
    if (draft.get("frozen") not in (None, False) or draft.get("frozen_at")
            or draft.get("input_cardB_hash") or draft.get("input_cardB_ref")
            or str(draft.get("forecast_status") or "").upper() not in ("", "DRAFT")):
        raise ValueError("EXISTING_OR_FROZEN_FORECAST_MUST_NOT_BE_RESEALED")
    forecast_id = draft.get("forecast_id")
    if not isinstance(forecast_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", forecast_id):
        raise ValueError("NEW_FORECAST_ID_REQUIRED")
    if not re.fullmatch(re.escape(ticker) + r"_cardB_" + b_date.replace("-", "") + r"(?:_[A-Za-z0-9.-]+)?\.json", b_path.name):
        raise ValueError("DATED_CARD_B_FILENAME_REQUIRED")
    c_name = f"{ticker}_cardC_FROZEN_{forecast_day.replace('-', '')}_{forecast_id}.json"
    digest = hashlib.sha256(b_raw).hexdigest()
    sealed = dict(draft)
    sealed.update(frozen=True, frozen_at=clock.isoformat(), forecast_status="FROZEN",
                  cardB_last_analyzed_at=b_date, input_cardB_hash=digest,
                  input_cardB_ref={"contract": CONTRACT, "algorithm": ALGORITHM,
                                   "filename": b_path.name, "sha256": digest,
                                   "size_bytes": len(b_raw), "ticker": ticker,
                                   "analysis_date": b_date})
    c_output = (json.dumps(sealed, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if len(c_output) > MAX_BYTES:
        raise ValueError("OUTPUT_SIZE_LIMIT")
    verify_link(b_raw, sealed, b_path.name)
    # Re-read inputs immediately before export; do not combine a concurrently edited draft.
    if _read(b_path) != b_raw or _read(c_path) != c_raw:
        raise ValueError("INPUT_CHANGED_DURING_EXPORT")
    out.mkdir()  # exclusive; no parent creation, replacement, or recursive deletion
    marker = out / "INCOMPLETE_DO_NOT_UPLOAD.txt"
    marker.write_text("Export has not completed. Do not upload this folder.\n", encoding="utf-8")
    for name, raw in ((b_path.name, b_raw), (c_name, c_output)):
        with (out / name).open("xb") as target:
            target.write(raw)
    verified = verify_link(_read(out / b_path.name), parse_json(_read(out / c_name)), b_path.name)
    marker.unlink()  # only our own marker in the newly created output directory
    return {**verified, "card_b": str(out / b_path.name), "card_c": str(out / c_name),
            "forecast_id": forecast_id, "scope": "FINAL_EXPORT_LINK_NOT_HISTORICAL_INPUT_PROOF"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--card-b", type=Path, required=True)
    parser.add_argument("--card-c", type=Path, required=True)
    parser.add_argument("--publish-new", type=Path, help="explicit NEW draft export into a nonexistent directory")
    args = parser.parse_args()
    if args.publish_new is not None:
        result = publish_new(args.card_b, args.card_c, args.publish_new, confirm_new=True)
    else:
        result = verify_link(_read(args.card_b), parse_json(_read(args.card_c)), args.card_b.name)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
