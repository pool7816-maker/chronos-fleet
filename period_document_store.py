"""Stable period vocabulary and bounded, lossless document history within v13 JSON audit."""
import base64
from datetime import date
import hashlib
import json
import re
import zlib

PERIOD_TYPES = {"weekly": "주간", "monthly": "월간", "quarterly": "분기", "yearly": "연간"}
MAX_DOCUMENT_BYTES = 2_000_000
MAX_ARCHIVE_CHARS = 180_000


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def period_range(kind, key):
    from analyzers.period_analytics import get_month_range, get_quarter_range, get_year_range
    if not isinstance(kind, str) or kind not in PERIOD_TYPES or not isinstance(key, str):
        raise ValueError("주·월·분기·연 기간을 선택하세요.")
    pattern = {"weekly": r"(\d{4})-W(\d{2})", "monthly": r"(\d{4})-(\d{2})",
               "quarterly": r"(\d{4})-Q([1-4])", "yearly": r"(\d{4})"}[kind]
    m = re.fullmatch(pattern, key)
    if not m or not 1900 <= int(m[1]) <= 9998:
        raise ValueError("유효한 기간을 선택하세요.")
    year = int(m[1])
    if kind == "weekly":
        start = date.fromisocalendar(year, int(m[2]), 1)
        end = date.fromisocalendar(year, int(m[2]), 7)
    elif kind == "monthly":
        start, end = get_month_range(year, int(m[2]))
    elif kind == "quarterly":
        start, end = get_quarter_range(year, int(m[2]))
    else:
        start, end = get_year_range(year)
    return start, end


def pack(value):
    raw = canonical(value).encode("utf-8")
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise ValueError("결산 원문이 보존 한도를 넘습니다. 원문을 보존한 별도 검토가 필요합니다.")
    encoded = base64.b64encode(zlib.compress(raw, level=6)).decode("ascii")
    if len(encoded) > MAX_ARCHIVE_CHARS:
        raise ValueError("결산 이력이 감사 저장 한도를 넘습니다. 내용을 잘라 저장하지 않습니다.")
    return {"contract": "chronos.period_archive.v1", "encoding": "ZLIB_BASE64_UTF8_JSON",
            "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "data": encoded}


def unpack(archive):
    try:
        if (set(archive) != {"contract", "encoding", "size_bytes", "sha256", "data"}
                or archive["contract"] != "chronos.period_archive.v1" or archive["encoding"] != "ZLIB_BASE64_UTF8_JSON"
                or type(archive["size_bytes"]) is not int or not 0 <= archive["size_bytes"] <= MAX_DOCUMENT_BYTES
                or not isinstance(archive["data"], str) or len(archive["data"]) > MAX_ARCHIVE_CHARS):
            raise ValueError("archive")
        encoded = base64.b64decode(archive["data"], validate=True)
        decoder = zlib.decompressobj()
        raw = decoder.decompress(encoded, MAX_DOCUMENT_BYTES + 1)
        if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
                or len(raw) != archive["size_bytes"] or hashlib.sha256(raw).hexdigest() != archive["sha256"]):
            raise ValueError("archive content")
        value = json.loads(raw.decode("utf-8"))
        if canonical(value).encode("utf-8") != raw:
            raise ValueError("noncanonical archive")
        return value
    except (ValueError, TypeError, KeyError, zlib.error, UnicodeError) as exc:
        raise ValueError("보관한 결산 원문의 무결성을 확인할 수 없습니다.") from exc
