"""위성 자산의 표준 집중그룹·위험노출 분류와 화면용 집계.

DB는 안정적인 영문 코드를 저장하고 Streamlit 화면은 한글 라벨을 표시한다.
알 수 없는 기존 값은 자동으로 버리지 않고 그대로 보존해 사용자가 표준값으로
교체할 수 있게 한다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class TaxonomyOption:
    code: str
    label: str


CONCENTRATION_GROUPS: tuple[TaxonomyOption, ...] = (
    TaxonomyOption("AI_PLATFORM_INFRA", "AI 플랫폼·인프라"),
    TaxonomyOption("CLOUD_CYBERSECURITY", "클라우드·사이버보안"),
    TaxonomyOption("HEALTHCARE_ROBOTICS", "헬스케어·수술로봇"),
    TaxonomyOption("SEMICONDUCTOR", "반도체"),
    TaxonomyOption("ENTERPRISE_SOFTWARE", "기업용 소프트웨어"),
    TaxonomyOption("DIGITAL_ADS_COMMERCE", "디지털 광고·커머스"),
    TaxonomyOption("FINTECH_PAYMENTS", "핀테크·결제"),
    TaxonomyOption("CONSUMER_PLATFORM", "소비자 플랫폼"),
    TaxonomyOption("BIOTECH_PHARMA", "바이오·제약"),
    TaxonomyOption("INDUSTRIAL_AUTOMATION", "산업 자동화"),
    TaxonomyOption("ENERGY_CLIMATE", "에너지·기후기술"),
    TaxonomyOption("OTHER_REVIEW", "기타·분류 재검토"),
)

RISK_EXPOSURE_TAGS: tuple[TaxonomyOption, ...] = (
    TaxonomyOption("AI", "AI·인공지능"),
    TaxonomyOption("MEGACAP_TECH", "대형 기술주"),
    TaxonomyOption("NASDAQ_BETA", "나스닥·기술주 베타"),
    TaxonomyOption("GROWTH_DURATION", "성장주·금리 민감"),
    TaxonomyOption("CLOUD_SOFTWARE", "클라우드·SaaS"),
    TaxonomyOption("CYBERSECURITY", "사이버보안"),
    TaxonomyOption("SEMICONDUCTOR", "반도체"),
    TaxonomyOption("DATA_CENTER_CAPEX", "데이터센터 설비투자"),
    TaxonomyOption("DIGITAL_ADS", "디지털 광고"),
    TaxonomyOption("ENTERPRISE_IT", "기업 IT 지출"),
    TaxonomyOption("MEDTECH", "헬스케어·의료기기"),
    TaxonomyOption("SURGICAL_ROBOTICS", "수술로봇"),
    TaxonomyOption("PROCEDURE_VOLUME", "의료 시술량"),
    TaxonomyOption("REGULATORY", "규제·반독점"),
    TaxonomyOption("SUPPLY_CHAIN", "공급망·지정학"),
    TaxonomyOption("CONSUMER_CYCLE", "소비 경기"),
    TaxonomyOption("FX", "환율"),
    TaxonomyOption("HIGH_VOLATILITY", "고변동성·유동성"),
)


RECOMMENDED_CLASSIFICATIONS: dict[str, dict[str, object]] = {
    "CRWD": {
        "group": "CLOUD_CYBERSECURITY",
        "risk_tags": ("CYBERSECURITY", "CLOUD_SOFTWARE", "ENTERPRISE_IT", "GROWTH_DURATION", "AI"),
    },
    "GOOGL": {
        "group": "AI_PLATFORM_INFRA",
        "risk_tags": ("AI", "MEGACAP_TECH", "DIGITAL_ADS", "CLOUD_SOFTWARE", "REGULATORY", "GROWTH_DURATION"),
    },
    "ISRG": {
        "group": "HEALTHCARE_ROBOTICS",
        "risk_tags": ("MEDTECH", "SURGICAL_ROBOTICS", "PROCEDURE_VOLUME", "GROWTH_DURATION"),
    },
    "NVDA": {
        "group": "AI_PLATFORM_INFRA",
        "risk_tags": ("AI", "SEMICONDUCTOR", "DATA_CENTER_CAPEX", "MEGACAP_TECH", "SUPPLY_CHAIN", "GROWTH_DURATION"),
    },
}

_GROUP_BY_CODE = {item.code: item for item in CONCENTRATION_GROUPS}
_GROUP_CODE_BY_LABEL = {item.label: item.code for item in CONCENTRATION_GROUPS}
_RISK_BY_CODE = {item.code: item for item in RISK_EXPOSURE_TAGS}
_RISK_CODE_BY_LABEL = {item.label: item.code for item in RISK_EXPOSURE_TAGS}


def recommended_classification(ticker: str) -> dict[str, object]:
    """알려진 현재 위성의 사용자 확인용 추천 분류를 반환한다."""
    value = RECOMMENDED_CLASSIFICATIONS.get(str(ticker or "").strip().upper()) or {}
    return {
        "group": str(value.get("group") or ""),
        "risk_tags": list(value.get("risk_tags") or ()),
    }


def canonical_group_code(value: object) -> str:
    raw = " ".join(str(value or "").split())
    if raw in _GROUP_BY_CODE:
        return raw
    return _GROUP_CODE_BY_LABEL.get(raw, raw)


def concentration_group_label(value: object) -> str:
    code = canonical_group_code(value)
    if not code:
        return "미분류 · 확인 필요"
    item = _GROUP_BY_CODE.get(code)
    return item.label if item else f"기존 분류 · {code}"


def concentration_group_options(current: object = "") -> list[str]:
    """미분류 + 표준값 + 알 수 없는 기존값을 손실 없이 선택지로 제공한다."""
    current_code = canonical_group_code(current)
    options = [""] + [item.code for item in CONCENTRATION_GROUPS]
    if current_code and current_code not in options:
        options.append(current_code)
    return options


def concentration_group_option_label(value: object) -> str:
    code = canonical_group_code(value)
    if not code:
        return "선택 필요"
    item = _GROUP_BY_CODE.get(code)
    return item.label if item else f"기존값 · {code} (표준화 필요)"


def canonical_risk_tag(value: object) -> str:
    raw = " ".join(str(value or "").split())
    if raw in _RISK_BY_CODE:
        return raw
    return _RISK_CODE_BY_LABEL.get(raw, raw)


def canonical_risk_tags(values: Iterable[object] | None) -> list[str]:
    tags = {canonical_risk_tag(value) for value in (values or ())}
    return sorted(tag for tag in tags if tag)


def risk_tag_options(current: Iterable[object] | None = None) -> list[str]:
    options = [item.code for item in RISK_EXPOSURE_TAGS]
    for tag in canonical_risk_tags(current):
        if tag not in options:
            options.append(tag)
    return options


def risk_tag_label(value: object) -> str:
    code = canonical_risk_tag(value)
    item = _RISK_BY_CODE.get(code)
    return item.label if item else f"기존 태그 · {code}"


def risk_tags_display(values: Iterable[object] | None) -> str:
    labels = [risk_tag_label(value) for value in canonical_risk_tags(values)]
    return " · ".join(labels) if labels else "—"


def build_satellite_group_view(
    *,
    weights_pct: Mapping[str, object],
    metadata_rows: Sequence[Mapping[str, object]],
    satellite_tickers: Iterable[str],
    individual_cap_pct: float = 2.0,
    group_cap_pct: float = 4.0,
) -> dict[str, object]:
    """현재 위성 보유를 집중그룹별로 묶어 화면·검사 공통 구조로 반환한다."""
    normalized_weights = {
        str(ticker).strip().upper(): float(weight or 0.0)
        for ticker, weight in weights_pct.items()
    }
    metadata = {
        str(row.get("ticker") or "").strip().upper(): row
        for row in metadata_rows
        if str(row.get("ticker") or "").strip()
    }
    positions: list[dict[str, object]] = []
    for ticker in sorted({str(value).strip().upper() for value in satellite_tickers if str(value).strip()}):
        weight = normalized_weights.get(ticker, 0.0)
        if weight <= 1e-9:
            continue
        row = metadata.get(ticker) or {}
        raw_group = canonical_group_code(row.get("concentration_group"))
        confirmed = row.get("classification_status") == "CONFIRMED" and bool(raw_group)
        group_key = raw_group if confirmed else "__UNCLASSIFIED__"
        positions.append({
            "ticker": ticker,
            "weight_pct": weight,
            "group_key": group_key,
            "group_label": concentration_group_label(raw_group) if confirmed else "미분류 · 확인 필요",
            "classification_status": "CONFIRMED" if confirmed else "UNCLASSIFIED",
            "risk_tags": canonical_risk_tags(row.get("risk_exposure_tags") or []),
            "risk_tags_display": risk_tags_display(row.get("risk_exposure_tags") or []),
            "individual_cap_pct": individual_cap_pct,
            "individual_headroom_pct": individual_cap_pct - weight,
            "individual_status": "초과" if weight > individual_cap_pct + 1e-9 else "정상",
            "external_evaluation_ref": str(row.get("external_evaluation_ref") or ""),
            "external_evaluation_asof": str(row.get("external_evaluation_asof") or ""),
        })

    grouped: dict[str, list[dict[str, object]]] = {}
    for position in positions:
        grouped.setdefault(str(position["group_key"]), []).append(position)

    groups: list[dict[str, object]] = []
    for key, members in grouped.items():
        weight = sum(float(member["weight_pct"]) for member in members)
        is_unclassified = key == "__UNCLASSIFIED__"
        status = "미분류" if is_unclassified else (
            "초과" if weight > group_cap_pct + 1e-9 else "정상"
        )
        groups.append({
            "group_key": key,
            "group_label": str(members[0]["group_label"]),
            "weight_pct": weight,
            "group_cap_pct": None if is_unclassified else group_cap_pct,
            "group_headroom_pct": None if is_unclassified else group_cap_pct - weight,
            "status": status,
            "tickers": [str(member["ticker"]) for member in members],
            "positions": members,
        })
    status_order = {"초과": 0, "미분류": 1, "정상": 2}
    groups.sort(key=lambda row: (
        status_order.get(str(row["status"]), 9),
        -float(row["weight_pct"]),
        str(row["group_label"]),
    ))

    return {
        "total_pct": sum(float(position["weight_pct"]) for position in positions),
        "positions": positions,
        "groups": groups,
        "unclassified_tickers": [
            str(position["ticker"]) for position in positions
            if position["classification_status"] != "CONFIRMED"
        ],
        "individual_breaches": [
            str(position["ticker"]) for position in positions
            if position["individual_status"] == "초과"
        ],
        "group_breaches": [
            str(group["group_key"]) for group in groups if group["status"] == "초과"
        ],
        "individual_cap_pct": individual_cap_pct,
        "group_cap_pct": group_cap_pct,
    }
