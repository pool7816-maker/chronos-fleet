# ══════════════════════════════════════════════════════════════════════
# tests/test_ai_context_keys.py — 07 AI 컨텍스트 키 배선 회귀 (v2026.06.16)
#
# 발견(코드리뷰): 07 전황 문구가 indic.get('NFP_3M_CHG') 등 derived 를 출력하나
# _get_latest_indicators 조회 목록에 없어 영구 N/A. → "컨텍스트가 쓰는 모든
# indic 키는 조회 목록(market keywords ∪ manual 4종)에 있어야 한다"를 못박는다.
# (Streamlit 페이지는 import 시 UI 실행되므로 소스 텍스트 스캔 — test_phase21_wiring 패턴)
# ══════════════════════════════════════════════════════════════════════

import os
import re

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
        return f.read()


def test_07_context_keys_all_queried():
    """indic.get('KEY') 로 출력하는 키가 전부 조회 목록에 있어야 N/A 회귀 방지."""
    src = _read("pages/07_ai_analysis.py")
    # market 조회 목록: keywords = [ ... ]
    kw_block = src.split("keywords = [", 1)[1].split("]", 1)[0]
    market = set(re.findall(r'"([^"]+)"', kw_block))
    # 수동 입력 목록 (manual_indicators 조회)
    man_block = src.split("# 수동 입력 지표", 1)[1].split("]", 1)[0]
    manual = set(re.findall(r'"([^"]+)"', man_block))
    listed = market | manual
    # 전황 문구에서 쓰는 키
    used = set(re.findall(r"""indic\.get\(['"]([^'"]+)['"]""", src))

    missing = used - listed
    assert not missing, f"07 컨텍스트가 조회 안 하는 키 출력(→N/A): {sorted(missing)}"


def test_07_phase18_derived_present():
    """리뷰에서 누락 지적된 Phase 18 derived 5종이 조회 목록에 있는지 명시 못박기."""
    kw_block = _read("pages/07_ai_analysis.py").split("keywords = [", 1)[1].split("]", 1)[0]
    market = set(re.findall(r'"([^"]+)"', kw_block))
    for kw in ("NFP_3M_CHG", "WAGE_YOY", "INDPRO_YOY", "RSAFS_YOY", "TCU"):
        assert kw in market, f"{kw} 조회 목록 누락"


def test_07_no_deprecated_phase_refs():
    """폐기/제거 지표(ICSA 회복·CB LEI)가 8-Phase 프롬프트에 남아있지 않아야."""
    src = _read("pages/07_ai_analysis.py")
    assert "ICSA 고점-20%" not in src
    assert "CB LEI" not in src
