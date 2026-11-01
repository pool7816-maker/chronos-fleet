"""Stable macro identities and compatibility projections. No I/O or activation."""
from dataclasses import dataclass
from types import MappingProxyType

INPUT_MODES = MappingProxyType({"MANUAL": "수동", "AUTO_CANDIDATE": "자동 원본 검증 중", "AUTO_PRIMARY": "자동"})
POLICY_REVISION = "macro_source_routes_20261030_v1"


@dataclass(frozen=True)
class Indicator:
    keyword: str
    label_kr: str
    unit: str
    frequency: str
    source_id: str
    source_series: str
    minimum: float
    maximum: float
    legacy_label: str
    legacy_unit: str
    description: str
    input_mode: str = "MANUAL"
    source_policy_revision: str = POLICY_REVISION
    freshness_max_days: int | None = None  # No new consumption TTL approved.
    release_policy: str | None = None  # No inferred calendar or release clock.
    local_excerpt_supported: bool = False

    def __post_init__(self):
        if self.input_mode not in INPUT_MODES:
            raise ValueError("Unknown indicator input mode")

    @property
    def new_manual_write_allowed(self):
        return self.keyword in HISTORICAL_MANUAL_KEYS and self.input_mode in ("MANUAL", "AUTO_CANDIDATE")


_SPECS = MappingProxyType({s.keyword: s for s in (
    Indicator("Bull-Bear Spread", "AAII 투자자 심리 (Bull-Bear)", "%p", "weekly", "AAII", "AAII_SENTIMENT",
              -100, 100, "AAII Bull-Bear Spread", "%", "AAII.com → Sentiment Survey → Bullish% - Bearish%"),
    Indicator("ISM_MANUFACTURING", "ISM 제조업 PMI", "지수", "monthly", "ISM", "MANUFACTURING_PMI",
              0, 100, "ISM 제조업 PMI", "지수", "ISM 공식 제조업 PMI 발표 일정·원본 확인. ismworld.org",
              local_excerpt_supported=True),
    Indicator("ISM_SERVICES", "ISM 서비스업 PMI", "지수", "monthly", "ISM", "SERVICES_PMI",
              0, 100, "ISM 서비스업 PMI", "지수", "ISM 공식 서비스업 PMI 발표 일정·원본 확인. ismworld.org",
              local_excerpt_supported=True),
    Indicator("BofA_FMS_CASH", "BofA FMS 현금 비중", "%", "monthly", "BOFA", "FMS_CASH",
              0, 20, "BofA FMS 현금 비중", "%", "BofA Global Research 원본의 발표일·대상월 확인",
              local_excerpt_supported=True),
    Indicator("ATLANTA_WAGE", "애틀란타 임금 추적기", "%", "monthly", "FRED", "FRBATLWGT3MMAUMHWGO",
              -100, 100, "애틀란타 임금 추적기", "%", "3개월 평균·비가중 중앙값·전체 근로자 임금 증가율",
              input_mode="AUTO_PRIMARY"),
)})
HISTORICAL_MANUAL_KEYS = ("Bull-Bear Spread", "ISM_MANUFACTURING", "ISM_SERVICES", "BofA_FMS_CASH")


def get_indicator(keyword):
    """Exact permanent keys only; no ticker/proxy/ambiguous alias substitution."""
    return _SPECS[keyword]


def indicators():
    return tuple(_SPECS.values())


def manual_validation_specs():
    """Historical API vocabulary stays available after future form retirement."""
    return {k: {"label": get_indicator(k).legacy_label, "unit": get_indicator(k).legacy_unit,
                "minimum": get_indicator(k).minimum, "maximum": get_indicator(k).maximum}
            for k in HISTORICAL_MANUAL_KEYS}


def editable_manual_specs():
    return {k: v for k, v in manual_validation_specs().items() if get_indicator(k).new_manual_write_allowed}


def legacy_manual_config():
    return [{"keyword": k, "label_kr": get_indicator(k).label_kr, "frequency": get_indicator(k).frequency,
             "description": get_indicator(k).description} for k in HISTORICAL_MANUAL_KEYS]


def existing_wage_config():
    s = get_indicator("ATLANTA_WAGE")
    return {"keyword": s.keyword, "series": s.source_series, "limit": 1, "label_kr": s.label_kr}
