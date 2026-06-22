# ══════════════════════════════════════════════════════════════════════
# numeric_utils.py — 중립 숫자 경계 헬퍼 (순수 stdlib — 계층 무관, 단위 테스트 가능)
#
# Cascade 내성 N1: NaN/inf 가 `is None` 가드를 우회해 "조용한 오판"으로 번지는 것을
# DB 읽기 경계에서 차단한다. 저수준(database.py)·고수준(analyzers/*) 양쪽이 같은
# 헬퍼를 쓰도록 의존 없는 leaf 모듈로 둔다(계층 역전 방지).
#   · ai_context.finite_or_none / database._finite 는 여기서 재-export → 기존 경로 보존.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math


def finite_or_none(v):
    """유한 숫자면 float, 아니면(None/NaN/inf/비수치) None."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def is_finite(v) -> bool:
    """유한 숫자 여부(Boolean). database._finite 호환."""
    return finite_or_none(v) is not None


def sanitize(v, sink: list | None = None, label: str = ""):
    """유한이면 float, 아니면 None 강등. **조용히 버리지 않기 위해** v 가 None 이 아닌데
    비유한(NaN/inf/garbage)이면 sink 에 {label, raw} 기록(invalid_numeric_inputs 누적용).

    None(이미 알려진 결측)은 기록하지 않는다 — '오염'이 아니라 '없음'이므로.
    """
    f = finite_or_none(v)
    if f is None and v is not None and sink is not None:
        sink.append({"label": label, "raw": repr(v)})
    return f
