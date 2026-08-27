# ══════════════════════════════════════════════════════════════════════
# analyzers/sma.py
#
# QQQ 이동평균선(SMA) 판정 모듈
# 20일선 3일 연속 안착 여부와 VIX 안정 보조 조건을 판정합니다.
#
# 사용법:
#   from analyzers.sma import check_qqq_sma
#   result = check_qqq_sma()
# ══════════════════════════════════════════════════════════════════════

import yfinance as yf
from config import QQQ_SMA_PERIOD, QQQ_CONSEC_REQUIRED, VIX_CRUSH_THRESHOLD


def check_qqq_sma() -> dict | None:
    """
    QQQ 20일선 안착 여부를 판정합니다.

    판정 기준:
        - 3일 연속 20일선 위에서 마감 → 🔵 안착 확정 (본대 1차 격발 조건)
        - VIX 25 이하 + 20일선 위 → VIX 안정 보조 표시(3일 안착을 우회하지 않음)
        - 안착 중이지만 미확정 → ⏳ 안착 진행 중
        - 20일선 아래 → ❌ 20일선 하회

    Returns:
        {
            "status"  : str,   # 판정 텍스트
            "consec"  : int,   # 연속 안착 일수
            "current" : float, # QQQ 현재가
            "sma20"   : float, # 20일 이동평균
            "diff_pct": float, # 현재가 vs SMA20 괴리율 (%)
            "vix"     : float, # 현재 VIX
        }
        또는 None (데이터 수집 실패 시)
    """
    print("\n[QQQ SMA 판정]")
    try:
        # SMA 계산을 위해 여유있게 60일치 수집
        qqq = yf.Ticker("QQQ")
        hist = qqq.history(period="60d")

        if hist.empty or len(hist) < QQQ_SMA_PERIOD:
            print("  데이터 부족")
            return None

        # v2026.06.16: NaN 행 제거 — yfinance 레이트리밋 시 최신 행 NaN →
        # current=nan → SMA 판정이 '20일선 하회'로 오판(기어/격발 사다리 오작동).
        closes  = hist["Close"].dropna()
        if len(closes) < QQQ_SMA_PERIOD:
            print("  데이터 부족 (NaN 제거 후)")
            return None
        current = float(closes.iloc[-1])

        # 20일 이동평균 계산
        sma20    = float(closes.iloc[-QQQ_SMA_PERIOD:].mean())
        diff_pct = round((current / sma20 - 1) * 100, 2)

        # 연속 안착 일수 계산 (최근부터 역순으로 탐색)
        consec = 0
        for i in range(len(closes) - 1, QQQ_SMA_PERIOD - 2, -1):
            window_sma = float(closes.iloc[i - QQQ_SMA_PERIOD + 1:i + 1].mean())
            if closes.iloc[i] > window_sma:
                consec += 1
            else:
                break  # 연속이 끊기면 탐색 종료

        # VIX 현재값 수집 (VIX 크러시 조건 체크용)
        vix_data = yf.Ticker("^VIX")
        vix_hist = vix_data.history(period="2d")
        vix      = float(vix_hist["Close"].iloc[-1]) if not vix_hist.empty else None

        # ── 판정 로직 ──────────────────────────
        above_sma = current > sma20

        # adaptive_growth_v2의 MAIN1은 SMA20 3일 안착이 원칙이다. VIX가 낮다는
        # 이유만으로 정상장에서도 매일 '즉시 격발'을 만들지 않고 보조 근거로만 쓴다.
        vix_stable = (
            vix is not None
            and vix <= VIX_CRUSH_THRESHOLD
            and above_sma
        )

        if consec >= QQQ_CONSEC_REQUIRED:
            status = f"🔵 안착 확정 ({consec}일 연속)"
        elif above_sma and consec > 0:
            status = f"⏳ 안착 진행 중 ({consec}/{QQQ_CONSEC_REQUIRED}일)"
            if vix_stable:
                status += f" · VIX 안정 {vix:.1f}"
        else:
            status = "❌ 20일선 하회"

        print(f"  QQQ: ${round(current, 2)}  SMA20: ${round(sma20, 2)}")
        print(f"  괴리: {diff_pct}%  연속: {consec}일  VIX: {vix}")
        print(f"  판정: {status}")

        return {
            "status":   status,
            "consec":   consec,
            "current":  round(current, 2),
            "sma20":    round(sma20, 2),
            "diff_pct": diff_pct,
            "vix":      round(vix, 2) if vix else None,
        }

    except Exception as e:
        print(f"  오류: {e}")
        return None


def check_qqq_sma60() -> dict | None:
    """
    QQQ 60일선 돌파 여부를 판정합니다.
    본대 2차 격발 조건 (VIX < 30 + 60일선 돌파) 확인용.

    Returns:
        {
            "current"   : float,
            "sma60"     : float,
            "above_sma60": bool,
            "diff_pct"  : float,
        }
        또는 None
    """
    try:
        qqq  = yf.Ticker("QQQ")
        hist = qqq.history(period="90d")

        if hist.empty or len(hist) < 60:
            return None

        closes  = hist["Close"].dropna()   # v2026.06.16: NaN 제거
        if len(closes) < 60:
            return None
        current = float(closes.iloc[-1])
        sma60   = float(closes.iloc[-60:].mean())

        return {
            "current":    round(current, 2),
            "sma60":      round(sma60, 2),
            "above_sma60": current > sma60,
            "diff_pct":   round((current / sma60 - 1) * 100, 2),
        }

    except Exception as e:
        print(f"  [SMA60] 오류: {e}")
        return None


# ── 단독 실행 테스트 ──────────────────────────
if __name__ == "__main__":
    result20 = check_qqq_sma()
    result60 = check_qqq_sma60()

    if result60:
        print(f"\n[60일선] ${result60['current']}  "
              f"SMA60: ${result60['sma60']}  "
              f"{'✅ 돌파' if result60['above_sma60'] else '❌ 하회'}")
