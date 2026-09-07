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
    family: str
    description: str


CONCENTRATION_GROUPS: tuple[TaxonomyOption, ...] = (
    TaxonomyOption(
        "AI_PLATFORM_INFRA", "AI 플랫폼·인프라", "기술",
        "AI 모델·컴퓨팅·대형 플랫폼처럼 AI 투자 사이클을 함께 받는 사업",
    ),
    TaxonomyOption(
        "CLOUD_CYBERSECURITY", "클라우드·사이버보안", "기술",
        "클라우드 서비스와 보안 지출이 주 수익원을 이루는 사업",
    ),
    TaxonomyOption(
        "SEMICONDUCTOR", "반도체", "기술",
        "반도체 설계·제조·장비·소재 수요에 직접 연결된 사업",
    ),
    TaxonomyOption(
        "ENTERPRISE_SOFTWARE", "기업용 소프트웨어", "기술",
        "기업의 소프트웨어 구독·업무 시스템 지출이 주 수익원인 사업",
    ),
    TaxonomyOption(
        "DIGITAL_ADS_COMMERCE", "디지털 광고·커머스", "커뮤니케이션",
        "광고·검색·소셜·온라인 상거래 트래픽의 영향을 크게 받는 사업",
    ),
    TaxonomyOption(
        "MEDIA_ENTERTAINMENT", "미디어·엔터테인먼트", "커뮤니케이션",
        "콘텐츠·스트리밍·게임·엔터테인먼트 소비가 주 수익원인 사업",
    ),
    TaxonomyOption(
        "TELECOM_NETWORKS", "통신·네트워크", "커뮤니케이션",
        "유무선 통신망·네트워크 장비·연결 서비스 수요에 연결된 사업",
    ),
    TaxonomyOption(
        "CONSUMER_PLATFORM", "소비자 플랫폼", "소비",
        "소비자 구독·마켓플레이스·네트워크 효과가 주 성장 동력인 사업",
    ),
    TaxonomyOption(
        "CONSUMER_STAPLES_RETAIL", "종합·식료품 소매", "소비",
        "식료품 중심 종합소매·대형마트·창고형 매장 유통이 중심인 사업",
    ),
    TaxonomyOption(
        "CONSUMER_STAPLES_BRANDS", "식품·생활용품 브랜드", "소비",
        "식품·음료·생활용품 같은 반복 구매 브랜드와 제조가 중심인 사업",
    ),
    TaxonomyOption(
        "CONSUMER_DISCRETIONARY", "경기소비재·브랜드 유통", "소비",
        "의류·명품·가전·외식 등 선택적 소비와 브랜드 수요가 중심인 사업",
    ),
    TaxonomyOption(
        "AUTOMOTIVE_MOBILITY", "자동차·모빌리티", "소비",
        "완성차·부품·전기차·이동 서비스 수요에 직접 연결된 사업",
    ),
    TaxonomyOption(
        "TRAVEL_LEISURE", "여행·레저", "소비",
        "항공여행·숙박·예약·레저 수요가 주 수익원인 사업",
    ),
    TaxonomyOption(
        "HEALTHCARE_ROBOTICS", "헬스케어·수술로봇", "헬스케어",
        "의료기기·수술로봇과 실제 시술량에 수익이 연결된 사업",
    ),
    TaxonomyOption(
        "BIOTECH_PHARMA", "바이오·제약", "헬스케어",
        "신약 개발·임상·의약품 판매가 가치와 위험의 중심인 사업",
    ),
    TaxonomyOption(
        "HEALTHCARE_SERVICES", "의료서비스·보험", "헬스케어",
        "병원·진단·유통·관리의료·보험 보상 체계가 중심인 사업",
    ),
    TaxonomyOption(
        "FINTECH_PAYMENTS", "핀테크·결제", "금융",
        "전자결제·카드·지갑·금융 소프트웨어 거래량에 연결된 사업",
    ),
    TaxonomyOption(
        "BANKING_CAPITAL_MARKETS", "은행·자본시장", "금융",
        "예대마진·신용·증권·자산관리·자본시장 활동이 중심인 사업",
    ),
    TaxonomyOption(
        "INSURANCE", "보험", "금융",
        "보험료·손해율·준비금·투자수익이 중심인 사업",
    ),
    TaxonomyOption(
        "INDUSTRIAL_AUTOMATION", "산업 자동화", "산업재",
        "공장 자동화·로봇·생산성 설비투자에 연결된 사업",
    ),
    TaxonomyOption(
        "TRANSPORT_LOGISTICS", "운송·물류", "산업재",
        "화물·택배·철도·운송망과 물동량에 연결된 사업",
    ),
    TaxonomyOption(
        "AEROSPACE_DEFENSE", "항공우주·방산", "산업재",
        "항공기·우주·국방 장비와 정부 조달 주기에 연결된 사업",
    ),
    TaxonomyOption(
        "ENERGY_CLIMATE", "에너지·기후기술", "자원·인프라",
        "재생에너지·저탄소 설비·에너지 전환 기술이 중심인 사업",
    ),
    TaxonomyOption(
        "TRADITIONAL_ENERGY", "석유·가스·정제", "자원·인프라",
        "석유·가스 생산·운송·정제와 에너지 가격에 직접 연결된 사업",
    ),
    TaxonomyOption(
        "UTILITIES_GRID", "유틸리티·전력망", "자원·인프라",
        "전력·가스 유틸리티와 송배전망·전력 수요가 중심인 사업",
    ),
    TaxonomyOption(
        "MATERIALS_MINING", "소재·광산", "자원·인프라",
        "금속·광물·화학·건축소재 가격과 생산 주기에 연결된 사업",
    ),
    TaxonomyOption(
        "REAL_ESTATE_REITS", "부동산·리츠", "자원·인프라",
        "임대료·점유율·부동산 가치와 금리 환경이 중심인 사업",
    ),
    TaxonomyOption(
        "OTHER_REVIEW", "기타·분류 재검토", "확인 필요",
        "임시 보존값입니다. 실제 집중그룹이 아니므로 4% 검사를 완료하지 않습니다.",
    ),
)

RISK_EXPOSURE_TAGS: tuple[TaxonomyOption, ...] = (
    TaxonomyOption("AI", "AI·인공지능", "기술", "AI 투자·도입 사이클"),
    TaxonomyOption("MEGACAP_TECH", "대형 기술주", "기술", "대형 기술주 공통 수급"),
    TaxonomyOption("NASDAQ_BETA", "나스닥·기술주 베타", "기술", "나스닥 성장주 방향성"),
    TaxonomyOption("GROWTH_DURATION", "성장주·금리 민감", "시장", "장기 성장가치와 금리"),
    TaxonomyOption("CLOUD_SOFTWARE", "클라우드·SaaS", "기술", "클라우드 구독 지출"),
    TaxonomyOption("CYBERSECURITY", "사이버보안", "기술", "보안 예산과 위협 환경"),
    TaxonomyOption("SEMICONDUCTOR", "반도체", "기술", "반도체 업황과 공급"),
    TaxonomyOption("DATA_CENTER_CAPEX", "데이터센터 설비투자", "기술", "클라우드 설비투자"),
    TaxonomyOption("DIGITAL_ADS", "디지털 광고", "커뮤니케이션", "광고 경기와 트래픽"),
    TaxonomyOption("ENTERPRISE_IT", "기업 IT 지출", "기술", "기업 기술예산"),
    TaxonomyOption("MEDTECH", "헬스케어·의료기기", "헬스케어", "의료기기 수요"),
    TaxonomyOption("SURGICAL_ROBOTICS", "수술로봇", "헬스케어", "로봇 수술 채택"),
    TaxonomyOption("PROCEDURE_VOLUME", "의료 시술량", "헬스케어", "병원 시술 회복·증가"),
    TaxonomyOption("CLINICAL_TRIALS", "임상·신약개발", "헬스케어", "임상 결과와 승인"),
    TaxonomyOption(
        "HEALTHCARE_REIMBURSEMENT", "의료수가·보험보상", "헬스케어",
        "수가·보상정책 변화",
    ),
    TaxonomyOption("CONSUMER_STAPLES", "생활필수품 수요", "소비", "식품·필수품 반복 구매"),
    TaxonomyOption("MASS_RETAIL", "대형마트·회원제 유통", "소비", "대형 유통 채널 경쟁"),
    TaxonomyOption(
        "ECOMMERCE_OMNICHANNEL", "이커머스·옴니채널", "소비",
        "온라인 주문과 점포·배송망 통합",
    ),
    TaxonomyOption("CONSUMER_CYCLE", "소비 경기", "소비", "가계 지출과 경기"),
    TaxonomyOption("TRAVEL_DEMAND", "여행·레저 수요", "소비", "여행·숙박·레저 지출"),
    TaxonomyOption("CREDIT_CYCLE", "신용 사이클", "금융", "대손·신용수요 변화"),
    TaxonomyOption("INTEREST_RATES", "금리·예대마진", "금융", "금리 수준과 곡선"),
    TaxonomyOption("INDUSTRIAL_CAPEX", "산업 설비투자", "산업재", "기업 설비투자 주기"),
    TaxonomyOption("DEFENSE_SPENDING", "국방 지출", "산업재", "정부 국방예산·조달"),
    TaxonomyOption("ENERGY_PRICES", "에너지 가격", "자원", "석유·가스·전력 가격"),
    TaxonomyOption("COMMODITY_PRICES", "원자재 가격", "자원", "금속·농산물·투입가격"),
    TaxonomyOption("POWER_DEMAND", "전력 수요·전력망", "자원", "전력 수요와 망 투자"),
    TaxonomyOption("REAL_ESTATE_CYCLE", "부동산 사이클", "자원", "임대료·점유율·자산가치"),
    TaxonomyOption("REGULATORY", "규제·반독점", "공통", "정책·규제·법 집행"),
    TaxonomyOption("SUPPLY_CHAIN", "공급망·지정학", "공통", "조달·물류·지정학 차질"),
    TaxonomyOption("FX", "환율", "공통", "외화 실적 환산과 조달비"),
    TaxonomyOption(
        "INTERNATIONAL_REVENUE", "해외 매출", "공통",
        "복수 국가의 수요·정책 노출",
    ),
    TaxonomyOption("LABOR_COST", "인건비·인력운영", "공통", "임금·채용·인력 생산성"),
    TaxonomyOption("HIGH_VOLATILITY", "고변동성·유동성", "시장", "가격 변동성과 거래 유동성"),
)


REVIEW_ONLY_GROUP_CODES = frozenset({"OTHER_REVIEW"})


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
    "WMT": {
        "group": "CONSUMER_STAPLES_RETAIL",
        "risk_tags": (
            "ECOMMERCE_OMNICHANNEL", "CONSUMER_CYCLE", "SUPPLY_CHAIN", "FX",
        ),
        "rationale": (
            "식료품 비중이 큰 종합소매가 주 사업이고, 창고형 회원제와 점포·온라인 "
            "옴니채널은 같은 소매 손익 구조 안의 핵심 채널입니다."
        ),
        "source_label": "Walmart Q2 FY2027 Form 10-Q",
        "source_url": (
            "https://www.sec.gov/Archives/edgar/data/104169/"
            "000010416926000154/wmt-20260731.htm"
        ),
    },
}

_GROUP_BY_CODE = {item.code: item for item in CONCENTRATION_GROUPS}
_GROUP_CODE_BY_LABEL = {item.label: item.code for item in CONCENTRATION_GROUPS}
_RISK_BY_CODE = {item.code: item for item in RISK_EXPOSURE_TAGS}
_RISK_CODE_BY_LABEL = {item.label: item.code for item in RISK_EXPOSURE_TAGS}


def recommended_classification(ticker: str) -> dict[str, object]:
    """등록 종목의 사용자 확인용 추천 분류를 반환한다.

    추천은 선택 UI를 돕는 참고값이며 저장·확정 권한은 갖지 않는다.
    """
    value = RECOMMENDED_CLASSIFICATIONS.get(str(ticker or "").strip().upper()) or {}
    return {
        "group": str(value.get("group") or ""),
        "risk_tags": list(value.get("risk_tags") or ()),
        "rationale": str(value.get("rationale") or ""),
        "source_label": str(value.get("source_label") or ""),
        "source_url": str(value.get("source_url") or ""),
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


def concentration_group_description(value: object) -> str:
    code = canonical_group_code(value)
    if not code:
        return "매출·이익을 가장 크게 움직이는 산업 하나를 선택하세요."
    item = _GROUP_BY_CODE.get(code)
    return item.description if item else "기존 분류값입니다. 표준 산업군으로 재검토하세요."


def is_concentration_group_evidence(value: object) -> bool:
    """동일 집중그룹 4% 검사에 쓸 수 있는 실제 그룹인지 반환한다."""
    code = canonical_group_code(value)
    return bool(code) and code not in REVIEW_ONLY_GROUP_CODES


def concentration_group_options(
    current: object = "", recommended: object = ""
) -> list[str]:
    """미분류 + 추천 + 표준값 + 기존값을 손실 없이 선택지로 제공한다."""
    current_code = canonical_group_code(current)
    recommended_code = canonical_group_code(recommended)
    options = [""]
    if recommended_code in _GROUP_BY_CODE:
        options.append(recommended_code)
    options.extend(
        item.code for item in CONCENTRATION_GROUPS if item.code not in options
    )
    if current_code and current_code not in options:
        options.append(current_code)
    return options


def concentration_group_option_label(value: object) -> str:
    code = canonical_group_code(value)
    if not code:
        return "선택 필요 · 주 수익원 기준"
    item = _GROUP_BY_CODE.get(code)
    return (
        f"{item.family} 〉 {item.label}"
        if item else f"기존값 · {code} (표준화 필요)"
    )


def canonical_risk_tag(value: object) -> str:
    raw = " ".join(str(value or "").split())
    if raw in _RISK_BY_CODE:
        return raw
    return _RISK_CODE_BY_LABEL.get(raw, raw)


def canonical_risk_tags(values: Iterable[object] | None) -> list[str]:
    tags = {canonical_risk_tag(value) for value in (values or ())}
    return sorted(tag for tag in tags if tag)


def risk_tag_options(
    current: Iterable[object] | None = None,
    recommended: Iterable[object] | None = None,
) -> list[str]:
    recommended_tags = canonical_risk_tags(recommended)
    options = list(recommended_tags)
    options.extend(
        item.code for item in RISK_EXPOSURE_TAGS if item.code not in options
    )
    for tag in canonical_risk_tags(current):
        if tag not in options:
            options.append(tag)
    return options


def risk_tag_label(value: object) -> str:
    code = canonical_risk_tag(value)
    item = _RISK_BY_CODE.get(code)
    return item.label if item else f"기존 태그 · {code}"


def risk_tag_option_label(value: object) -> str:
    code = canonical_risk_tag(value)
    item = _RISK_BY_CODE.get(code)
    return (
        f"{item.family} 〉 {item.label}"
        if item else f"기존 태그 · {code}"
    )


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
        review_pending = raw_group in REVIEW_ONLY_GROUP_CODES
        confirmed = (
            row.get("classification_status") == "CONFIRMED"
            and is_concentration_group_evidence(raw_group)
        )
        group_key = (
            raw_group if confirmed
            else "__REVIEW_REQUIRED__" if review_pending
            else "__UNCLASSIFIED__"
        )
        positions.append({
            "ticker": ticker,
            "weight_pct": weight,
            "group_key": group_key,
            "group_label": (
                concentration_group_label(raw_group)
                if confirmed or review_pending else "미분류 · 확인 필요"
            ),
            "classification_status": "CONFIRMED" if confirmed else "UNCLASSIFIED",
            "classification_issue": (
                "REVIEW_PLACEHOLDER" if review_pending
                else "MISSING_OR_UNCONFIRMED" if not confirmed
                else ""
            ),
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
        is_unclassified = key in {"__UNCLASSIFIED__", "__REVIEW_REQUIRED__"}
        status = "재검토" if key == "__REVIEW_REQUIRED__" else "미분류" if is_unclassified else (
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
    status_order = {"초과": 0, "재검토": 1, "미분류": 2, "정상": 3}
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
        "review_tickers": [
            str(position["ticker"]) for position in positions
            if position["classification_issue"] == "REVIEW_PLACEHOLDER"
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
