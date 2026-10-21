"""The four manual forms' stable vocabulary; no collection or policy arithmetic."""
import math
from datetime import datetime, timezone

INDICATORS = {
    "Bull-Bear Spread": {"label": "AAII Bull-Bear Spread", "unit": "%", "minimum": -100, "maximum": 100},
    "ISM_MANUFACTURING": {"label": "ISM 제조업 PMI", "unit": "지수", "minimum": 0, "maximum": 100},
    "ISM_SERVICES": {"label": "ISM 서비스업 PMI", "unit": "지수", "minimum": 0, "maximum": 100},
    "BofA_FMS_CASH": {"label": "BofA FMS 현금 비중", "unit": "%", "minimum": 0, "maximum": 20},
}


def validate_value(keyword, value):
    if not isinstance(keyword, str) or keyword not in INDICATORS:
        raise ValueError("현재 수동 입력 지표를 선택하세요.")
    spec = INDICATORS[keyword]
    if type(value) not in (int, float) or not math.isfinite(value) or not spec["minimum"] <= value <= spec["maximum"]:
        raise ValueError(f'{spec["label"]}: {spec["minimum"]} ~ {spec["maximum"]} {spec["unit"]} 범위를 확인하세요.')
    return float(value)


def provenance(value, day):
    """User-declared evidence only; unknown fields stay null, never inferred from recording time."""
    import re
    from database import validate_kst_iso_date
    from platform_api_core import _fields, _memo
    _fields(value, ("observation_date", "publication_at", "retrieved_at", "source_ref", "unknown_reason"))
    result = dict(value)
    obs = result["observation_date"]
    if obs is not None:
        validate_kst_iso_date(obs, field_name="manual observation date")
        if obs > day:
            raise ValueError("관측일은 기록 기준일보다 늦을 수 없습니다.")
    times = {}
    for key in ("publication_at", "retrieved_at"):
        raw = result[key]
        if raw is None:
            continue
        if not isinstance(raw, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:\d{2})", raw):
            raise ValueError("발표·확보 시각에는 시간대가 있는 ISO 시각이 필요합니다.")
        instant = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if instant.utcoffset() is None or instant > datetime.now(timezone.utc):
            raise ValueError("발표·확보 시각을 확인하세요. 미래 시각은 저장할 수 없습니다.")
        times[key] = instant
        result[key] = instant.astimezone(timezone.utc).isoformat()
    if len(times) == 2 and times["publication_at"] > times["retrieved_at"]:
        raise ValueError("확보 시각은 발표 시각보다 빠를 수 없습니다.")
    for key in ("source_ref", "unknown_reason"):
        result[key] = _memo(result[key]) if result[key] is not None else None
        if result[key] == "":
            result[key] = None
    if any(result[key] is None for key in ("observation_date", "publication_at", "retrieved_at", "source_ref")) and not result["unknown_reason"]:
        raise ValueError("미확인 근거가 있으면 확인하지 못한 이유를 남겨주세요.")
    return result
