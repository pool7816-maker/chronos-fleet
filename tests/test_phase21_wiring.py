# ══════════════════════════════════════════════════════════════════════
# tests/test_phase21_wiring.py — 실현 인플레 축 배선 사슬 회귀
#
# Phase 21 derived 가 5개 소비처(collect_all _DERIVED / 대시보드 카드 /
# health_check 신선도 skip / 07 AI 컨텍스트 / backfill source)에 모두
# 연결됐는지 못박는다. "config 엔 넣었는데 derived 엔 빠뜨림" 부류 회귀 방지.
# (소스 텍스트 대조 — import 불가한 로컬 구조 포함이라 파일 스캔)
# ══════════════════════════════════════════════════════════════════════

import os

import health_check as hc
from config import FRED_INDICATORS

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
        return f.read()


# 신규 derived → (source keyword)
_DERIVED = {
    "CPI_YOY": "CPI_HEADLINE", "CORE_CPI_YOY": "CPI_CORE",
    "PCE_YOY": "PCE", "PPIACO_YOY": "PPIACO",
}
# 신규 원시 FRED → series
_RAW = {
    "CPI_HEADLINE": "CPIAUCSL", "CPI_CORE": "CPILFESL",
    "TRIM_CPI_YOY": "TRMMEANCPIM159SFRBCLE",
    "WEI": "WEI", "GDP_NOWCAST": "STLENI",
}


def test_raw_series_registered_in_config():
    cfg = {x["keyword"]: x["series"] for x in FRED_INDICATORS}
    for kw, series in _RAW.items():
        assert cfg.get(kw) == series, f"{kw} config 미등록/오ID"


def test_derived_fully_wired_chain():
    """derived 4종이 전 소비처에 연결 — 하나라도 끊기면 화면 N/A / 신선도 오격발."""
    collect = _read("collect_all.py")
    dash = _read("pages/01_dashboard.py")
    ai = _read("pages/07_ai_analysis.py")
    hc_src = _read("health_check.py")
    bf = collect.split("_BF_KEYWORDS")[1].split("]")[0]   # _BF_KEYWORDS 리스트
    # _backfill_derived 는 check_value_cadence 내부 지역변수 → 소스 대조
    skip_block = hc_src.split("_backfill_derived = {")[1].split("}")[0]
    for kw, src in _DERIVED.items():
        # collect_all _DERIVED 에 (derived, source) 둘 다
        assert f'"{kw}"' in collect and f'"{src}"' in collect, f"{kw} collect_all 미배선"
        # backfill source 가 관측 fetch 대상
        assert f'"{src}"' in bf, f"{src} _BF_KEYWORDS 누락 → derived 입력 없음"
        # 대시보드 카드
        assert f'_g("{kw}")' in dash, f"{kw} 대시보드 카드 미연결"
        # 신선도 거짓양성 방지 (backfill derived skip)
        assert f'"{kw}"' in skip_block, f"{kw} value-cadence skip 누락 → 오격발"
        # AI 컨텍스트
        assert f'"{kw}"' in ai, f"{kw} 07 AI 컨텍스트 미노출"


def test_fred_freshness_covers_new_series():
    """신규 원시 FRED 5종이 관측 신선도 자동 점검에 포함 + 주간 오버라이드."""
    tmap = {t[0]: t[2] for t in hc._freshness_targets()}
    for series in _RAW.values():
        assert series in tmap, f"{series} FRED 신선도 미포함"
    assert tmap["WEI"] == 21          # WEI 주간 / STLENI 는 월간(80)


def test_slow_monthly_fred_cadence_95():
    """Phase D: 느린 월간(월초 기준일+발표 랙 ~6주)은 95일 — 76일 거짓 WARN 제거."""
    tmap = {t[0]: t[2] for t in hc._freshness_targets()}
    for series in ("PCEPI", "JTSJOL", "CFNAI", "RSAFS", "UMCSENT", "M2SL"):
        assert tmap.get(series) == 95, f"{series} cadence {tmap.get(series)} != 95"


def test_realized_inflation_card_present():
    """대시보드에 실현 인플레/성장 실시간 카드 섹션 존재."""
    dash = _read("pages/01_dashboard.py")
    assert "🔥 실현 인플레" in dash
    assert "📡 성장 실시간" in dash
    # v2026.06.16 Phase 21-④b: 인플레 축 재설계 완료 — 21-③ '고착 과대평가' 경고는
    # 폐기되고, 축이 실현 CPI/PCE YoY 를 반영한다는 캡션으로 교체됨.
    assert "Phase 21-④b" in dash and "CPI/PCE YoY" in dash
