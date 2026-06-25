# ══════════════════════════════════════════════════════════════════════
# analyzers/bond_vol_proxy.py — M3-lite: ^MOVE 미수집 시 거친 채권변동성 추정 (정보성)
#
# 백테(backtest_move_proxy, 2002~2026)에서 ^TNX 실현변동성 프록시는 **트리거 부적합**
# 판명(MOVE≥115 적중 0.53 = 동전던지기, 극단 ±30~50 오차) → 격발에 절대 안 씀.
# 단 r=0.83 이라 '평온/주의/높음' **거친 구간 구분**엔 충분 → ^MOVE 깜깜이 때 참고용.
#
# ⚠️ 정보성 한정 — §4-3/MOVE 밴드 격발은 ^MOVE 신선할 때만(M1). 이 추정은 표시 보조.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

from numeric_utils import finite_or_none
from backtest_move_proxy import realized_vol_bp, PROXY_WINDOW

# 백테 OLS 보정 (2002~2026, R²=0.69): MOVE ≈ CAL_A + CAL_B·proxy(bp)
CAL_A = 20.40
CAL_B = 0.785

# 거친 버킷(MOVE 척도) — 정밀 임계 아님(극단 오차 ±30~50)
BUCKET_CALM = 95.0     # < 평온
BUCKET_HIGH = 120.0    # ≥ 높음 (그 사이 주의)


def estimate_bond_vol(con=None) -> dict | None:
    """market_indicators TNX 최근 이력으로 채권변동성 거친 추정(정보성).

    Returns {proxy_move, bucket, label} 또는 None(데이터 부족). ^MOVE 신선 시 미사용.
    """
    from database import get_connection
    own = con is None
    if own:
        con = get_connection()
    try:
        rows = con.execute(
            "SELECT value FROM market_indicators WHERE keyword='TNX' AND value IS NOT NULL "
            "ORDER BY date DESC LIMIT ?", (PROXY_WINDOW + 6,)).fetchall()
    finally:
        if own:
            con.close()
    vals = [f for f in (finite_or_none(r[0]) for r in rows) if f is not None]
    if len(vals) < PROXY_WINDOW + 1:           # 실현변동성 1점 산출 최소치
        return None
    vals = list(reversed(vals))                # 최신순 → 시간 오름차순
    pv = realized_vol_bp(vals, PROXY_WINDOW)
    if not pv:
        return None
    proxy_move = round(CAL_A + CAL_B * pv[-1], 1)
    if proxy_move < BUCKET_CALM:
        bucket, emoji = "평온", "🟢"
    elif proxy_move < BUCKET_HIGH:
        bucket, emoji = "주의", "🟡"
    else:
        bucket, emoji = "높음", "🔴"
    return {
        "proxy_move": proxy_move,
        "bucket": bucket,
        "label": (f"{emoji} 채권 변동성 추정: {bucket} (~{proxy_move:.0f}, "
                  f"^TNX 실현변동성 기반 · 격발 부적합·참고)"),
    }
