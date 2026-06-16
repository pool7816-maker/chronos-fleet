# ══════════════════════════════════════════════════════════════════════
# tests/test_cosmetic_fixes.py — v2026.06.16 표시 정합 (저위험 cosmetic)
#   ① 63d 상관 제외 집합이 수집(yahoo)·표시(dashboard) 단일 출처인지
#   ② 거품 Z 범례가 단계 임계를 [0]<[1]<[2] 로 찍으므로 오름차순인지 +
#      단계 A(proxy) ≠ 단계 B(Z) (범례 정합의 전제)
# (외부 API 무관 — 상수/순서 검사)
# ══════════════════════════════════════════════════════════════════════

from config import CORR_BENCHMARK_EXCLUDED
from analyzers.bubble_zscore import ZSCORE_TIERS, PROXY_TIERS


def test_corr_excluded_members():
    """주식 베타·현금·벤치마크 — corr_63d 무의미 → '해당없음' 표시 대상."""
    for t in ("QQQ", "SPY", "RSP", "QLD", "SGOV"):
        assert t in CORR_BENCHMARK_EXCLUDED


def test_collection_and_display_share_source():
    """yahoo(수집)와 dashboard(표시)가 같은 제외 집합을 써야 드리프트 없음."""
    import collectors.yahoo as y
    assert y.CORR_BENCHMARK_EXCLUDED is CORR_BENCHMARK_EXCLUDED


def test_bubble_tiers_ascending_and_distinct():
    """범례는 tiers[0..2] 의 임계를 순서대로 찍는다 → 오름차순 필수.
    단계 B(Z) 와 단계 A(proxy) 임계가 달라야 범례 정합이 의미 있음."""
    for tiers in (ZSCORE_TIERS, PROXY_TIERS):
        cuts = [t[0] for t in tiers[:3]]
        assert cuts == sorted(cuts)
    assert ZSCORE_TIERS[1][0] != PROXY_TIERS[1][0]   # 0.65 vs 0.30
