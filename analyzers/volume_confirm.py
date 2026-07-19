# ══════════════════════════════════════════════════════════════════════
# analyzers/volume_confirm.py — PHASE30-T2 QQQ 거래량 확인 + RV20 (정보성)
#
# §2-D 본대 격발("20일선 3일 안착")의 거래량 동반 여부 보조 표시.
# 순수 함수만 — 수집·DB 무관 (hermetic 테스트 대상). 격발 판정 무연결.
#
# robust z 를 쓰는 이유: 거래량은 옵션 만기(쿼드러플 위칭)·지수 리밸런싱
# 데이에 구조적 스파이크가 있어 평균/표준편차 기반 z 는 기준선이 오염된다.
# 로그 변환 + 중앙값/MAD 는 소수 스파이크에 불변(테스트로 핀 고정).
#
# realized_vol_20d_pct 는 VRP 보류분(설계서 참조)의 선행 준비물 — 기록만.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math

from config import VOLUME_CONFIRM

# MAD → 표준편차 환산 계수 (정규분포 가정 관례값)
_MAD_SCALE = 1.4826


def log_volume_robust_z(volumes: list[float] | None,
                        window: int | None = None,
                        min_obs: int | None = None) -> float | None:
    """마지막 거래량의 robust z (시간 오름차순 입력, 마지막이 당일).

    기준선 = 당일 제외 직전 window 개의 log(volume) 중앙값/MAD.
    유효 표본 < min_obs 또는 MAD=0(동결 시계열) 이면 None — 죽은 데이터에
    z 를 만들지 않는다 (value-cadence 점검과 같은 정신).
    """
    window = VOLUME_CONFIRM["window"] if window is None else window
    min_obs = VOLUME_CONFIRM["min_obs"] if min_obs is None else min_obs
    if not volumes or len(volumes) < 2:
        return None
    try:
        today = float(volumes[-1])
    except (TypeError, ValueError):
        return None
    if not math.isfinite(today) or today <= 0:
        return None
    base = []
    for v in volumes[-(window + 1):-1]:          # 당일 제외 직전 window 개
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f) and f > 0:
            base.append(math.log(f))
    if len(base) < min_obs:
        return None
    med = _median(base)
    mad = _median([abs(x - med) for x in base])
    if mad <= 0:
        return None
    return round((math.log(today) - med) / (_MAD_SCALE * mad), 2)


def realized_vol_20d_pct(closes: list[float] | None,
                         window: int = 20) -> float | None:
    """최근 window(20) 일간 로그수익률 표준편차의 연율화(%) — QQQ RV20.

    VRP 보류분 준비물: VXN(수집 중)−RV20 스프레드는 DB 에서 사후 계산 가능.
    표본은 수익률 window 개(종가 window+1 개) 필요, ddof=1.
    """
    if not closes or len(closes) < window + 1:
        return None
    rets = []
    for a, b in zip(closes[-(window + 1):-1], closes[-window:]):
        try:
            fa, fb = float(a), float(b)
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(fa) and math.isfinite(fb)) or fa <= 0 or fb <= 0:
            return None
        rets.append(math.log(fb / fa))
    n = len(rets)
    if n < 2:
        return None
    mean = sum(rets) / n
    var = sum((r - mean) ** 2 for r in rets) / (n - 1)
    return round(math.sqrt(var) * math.sqrt(252) * 100, 2)


def volume_z_verdict(z: float | None) -> tuple[str, str] | None:
    """z → (아이콘, 라벨). 정보성 3계층 — None 이면 None (캡션 생략 경로).

    v2026.07.19 첫 가동 정정: 라벨은 **방향 중립**(거래량 크기만) — "돌파
    신뢰" 류 상승 문맥 해석은 표시 지점에서 20일선 안착 여부와 결합해야
    한다 (하회 중 급증은 매도 압력 쪽 신호 — 첫 실전 출력에서 적발).
    """
    if z is None:
        return None
    if z >= VOLUME_CONFIRM["confirm_z"]:
        return ("🟢", "거래량 급증")
    if z <= VOLUME_CONFIRM["hollow_z"]:
        return ("🟡", "거래량 공백")
    return ("⚪", "보통")


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0
