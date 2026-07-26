# ══════════════════════════════════════════════════════════════════════
# backfill_indicator_history.py — 드리프트 지표 다년치 히스토리 백필 (Phase A)
#
# 발단: 사령관 — 고정 임계 적응형 전환 검토. 그런데 market_indicators 일별
#       수집이 ~2026-04 부터라 분포가 2.5개월뿐 → "최근 N년" 적응형 불가.
#       이 스크립트가 드리프트 지표 5종을 **라이브와 동일 출처**로 다년치 소급
#       채운다. 채운 뒤 analyze_thresholds.py 가 진짜 다년 분위수를 산출.
#
# 안전: INSERT OR IGNORE — UNIQUE(date,keyword) 라 **기존 라이브 행은 절대
#       덮어쓰지 않고** 과거 빈 날짜만 prepend. latest 값·다른 룰 영향 0.
#       출처가 라이브와 동일(SKEW=CBOE CSV / TNX=^TNX / COPPER_GOLD=HG/GC /
#       UMCSENT·T5YIE=FRED)이라 스케일 일치.
#
# 사용 (사령관 PC — 네트워크 필요):
#   cd D:\chronos-fleet && venv\Scripts\activate
#   python -X utf8 backfill_indicator_history.py          # 미리보기(쓰기 0)
#   python -X utf8 backfill_indicator_history.py --apply  # 백업 후 실제 백필
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import sys


# ── 순수 파서 (네트워크/DB 무관 — pytest 대상) ─────────────────────────

def to_iso(mdy: str) -> str | None:
    """'MM/DD/YYYY' → 'YYYY-MM-DD'. 형식 불일치면 None."""
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})", mdy.strip())
    if not m:
        return None
    mm, dd, yyyy = m.groups()
    return f"{yyyy}-{mm}-{dd}"


def parse_cboe_skew(csv_text: str) -> list[tuple[str, float]]:
    """CBOE SKEW_History.csv 전문 → [(iso_date, value)] (fetch_skew 와 동일 규약:
    날짜행만, value=parts[1], round 2). 헤더/주석행은 정규식으로 제외."""
    out = []
    for line in csv_text.strip().split("\n"):
        if not re.match(r"^\d{2}/\d{2}/\d{4}", line.strip()):
            continue
        parts = line.split(",")
        iso = to_iso(parts[0])
        if iso is None or len(parts) < 2:
            continue
        try:
            out.append((iso, round(float(parts[1]), 2)))
        except ValueError:
            continue
    return out


def ratio_series(copper: dict, gold: dict) -> list[tuple[str, float]]:
    """{date: close} 두 개 → 공통일 구리/금 비율 [(date, ratio)] (live 와 동일
    round 6, gold>0). COPPER_GOLD_RATIO 백필용."""
    out = []
    for d in sorted(set(copper) & set(gold)):
        g = gold[d]
        if g and g > 0:
            out.append((d, round(copper[d] / g, 6)))
    return out


def rolling_zscore(series: list[tuple[str, float]], window: int
                   ) -> list[tuple[str, float]]:
    """날짜 오름차순 [(date, value)] → 트레일링 window z-score [(date, z)].
    라이브 USDKRW_ZSCORE 와 동일 규약: sample std(ddof=1), std=0 구간 skip,
    round 4. USDKRW_ZSCORE 백필용 (z 가 다년에선 ~0 으로 평균회귀함을 가시화)."""
    out = []
    vals = [v for _, v in series]
    for i in range(window - 1, len(vals)):
        w = vals[i - window + 1:i + 1]
        m = sum(w) / window
        sd = (sum((x - m) ** 2 for x in w) / (window - 1)) ** 0.5
        if sd > 0:
            out.append((series[i][0], round((vals[i] - m) / sd, 4)))
    return out


# ── DB / 네트워크 (실행부) ─────────────────────────────────────────────

def _existing_min(keyword: str):
    """해당 keyword 의 (현재 최소일, 행수). 백필 효과 비교용."""
    from database import get_connection
    con = get_connection()
    try:
        row = con.execute(
            "SELECT MIN(date), COUNT(*) FROM market_indicators WHERE keyword=?",
            (keyword,),
        ).fetchone()
        return (row[0], row[1] if row else 0)
    except Exception:
        return (None, 0)
    finally:
        con.close()


def _insert_ignore(keyword: str, rows: list[tuple[str, float]], dry: bool) -> int:
    """INSERT OR IGNORE — 기존 (date,keyword) 는 보존, 새 날짜만 추가. 추가 건수."""
    rows = [(d, v) for d, v in rows if d and v is not None]
    if dry or not rows:
        # dry: 기존에 없는 날짜 수만 추정
        from database import get_connection
        con = get_connection()
        try:
            have = {r[0] for r in con.execute(
                "SELECT date FROM market_indicators WHERE keyword=?", (keyword,)
            ).fetchall()}
        finally:
            con.close()
        return sum(1 for d, _ in rows if d not in have)
    from database import get_connection
    con = get_connection()
    try:
        cur = con.executemany(
            "INSERT OR IGNORE INTO market_indicators(date, keyword, value) "
            "VALUES (?, ?, ?)", [(d, keyword, v) for d, v in rows],
        )
        con.commit()
        return cur.rowcount
    finally:
        con.close()


def _fetch_yf_closes(ticker: str) -> dict:
    """yfinance 종가 전체 → {iso_date: close}. NaN 제외."""
    import yfinance as yf
    hist = yf.Ticker(ticker).history(period="max")
    closes = hist["Close"].dropna()
    return {d.strftime("%Y-%m-%d"): float(v) for d, v in closes.items()}


def _backfill_one(keyword: str, rows: list[tuple[str, float]], dry: bool) -> None:
    old_min, old_n = _existing_min(keyword)
    added = _insert_ignore(keyword, rows, dry)
    new_min = min((d for d, _ in rows), default=old_min)
    if old_min and new_min:
        new_min = min(old_min, new_min)
    tag = "추가 예정" if dry else "추가됨"
    print(f"  {keyword:18s}: {len(rows):>5}개 수집 → {added:>5}개 {tag} "
          f"(기존 {old_n}행, 최소일 {old_min} → {new_min})")


def main(argv: list[str]) -> int:
    apply = "--apply" in argv
    dry = not apply
    if apply:
        from maintenance_guard import prepare_maintenance_apply
        preflight = prepare_maintenance_apply("backfill_indicator_history")
        print(f"[사전 백업] {preflight.backup_path}")
    print("═" * 70)
    print("  드리프트 지표 다년치 백필 (Phase A)" + ("  [DRY — 쓰기 0]" if dry else ""))
    print("  출처 라이브 동일 · INSERT OR IGNORE (기존행 보존)")
    print("═" * 70)

    import requests
    from collectors.fred import fetch_observations

    # 1) SKEW — CBOE SKEW_History.csv (라이브와 동일 CSV, 전 기간)
    try:
        url = ("https://cdn.cboe.com/api/global/us_indices/daily_prices/"
               "SKEW_History.csv")
        txt = requests.get(url, timeout=15).text
        _backfill_one("SKEW", parse_cboe_skew(txt), dry)
    except Exception as e:
        print(f"  SKEW 실패: {e}")

    # 2) TNX — yfinance ^TNX (라이브와 동일 티커)
    try:
        tnx = _fetch_yf_closes("^TNX")
        _backfill_one("TNX", [(d, round(v, 4)) for d, v in tnx.items()], dry)
    except Exception as e:
        print(f"  TNX 실패: {e}")

    # 3) COPPER_GOLD_RATIO — HG=F / GC=F (라이브 동일 공식 round 6)
    try:
        cu = _fetch_yf_closes("HG=F")
        au = _fetch_yf_closes("GC=F")
        _backfill_one("COPPER_GOLD_RATIO", ratio_series(cu, au), dry)
    except Exception as e:
        print(f"  COPPER_GOLD_RATIO 실패: {e}")

    # 3-b) SOXX_SPY_RATIO — SOXX / SPY (라이브 동일 공식 round 4) — Type 2 선행
    #      모니터 1층(반도체 리더십). 백필 후 collect_all 1회면 3M/6M 변화율 산출.
    try:
        soxx = _fetch_yf_closes("SOXX")
        spy = _fetch_yf_closes("SPY")
        _sx_rows = [(d, round(soxx[d] / spy[d], 4))
                    for d in sorted(set(soxx) & set(spy)) if spy[d] and spy[d] > 0]
        _backfill_one("SOXX_SPY_RATIO", _sx_rows, dry)
    except Exception as e:
        print(f"  SOXX_SPY_RATIO 실패: {e}")

    # 4) UMCSENT, 5) T5YIE — FRED (라이브와 동일 시리즈)
    for kw in ("UMCSENT", "T5YIE"):
        try:
            obs = fetch_observations(kw, limit=8000)   # 최신순 [(date,val)]
            _backfill_one(kw, obs, dry)
        except Exception as e:
            print(f"  {kw} 실패: {e}")

    # 6) USDKRW_ZSCORE — KRW=X 다년치로 252일 롤링 z 재계산 (라이브 동일 윈도우).
    #    버그 아님(z=1.45 는 KRW 실제 약세 반영) — 다년 context 확보용 백필.
    try:
        from config import USDKRW_ZSCORE_WINDOW
        krw = _fetch_yf_closes("KRW=X")
        series = sorted(krw.items())                   # 날짜 오름차순
        _backfill_one("USDKRW_ZSCORE",
                      rolling_zscore(series, USDKRW_ZSCORE_WINDOW), dry)
    except Exception as e:
        print(f"  USDKRW_ZSCORE 실패: {e}")

    print("\n※ 완료 후 analyze_thresholds.py 재실행 → 진짜 다년 분위수로 적응형 설계.")
    if dry:
        print("  (DRY-RUN — 실제 적용은 --apply 필요)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
