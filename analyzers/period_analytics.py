# ══════════════════════════════════════════════════════════════════════
# analyzers/period_analytics.py
#
# 크로노스 함대 — 시간대별 시계열 집계 분석 모듈 (v4.8 Phase 8-②)
#
# 목적: market_indicators / regime_log / portfolio_etf / action_log 등
#       누적 DB 데이터를 주간/월간/분기/연간 단위로 집계하여 4분면 시각화·
#       회고 평가의 기반 데이터로 제공.
#
# 사용법:
#   from analyzers.period_analytics import (
#       get_iso_week, get_week_range,
#       get_weekly_indicator_avg, get_weekly_regime_distribution,
#       get_weekly_portfolio_return, get_8week_indicator_series,
#       get_weekly_summary,
#   )
#
# Phase 8 흐름:
#   8-② 주간 탭 (현재) — 본 모듈 + 01_dashboard with tab_week:
#   8-③ 월간 탭        — get_monthly_* 함수 추가
#   8-⑤ 4분면          — compute_growth_score / compute_inflation_score 추가
# ══════════════════════════════════════════════════════════════════════

from datetime import date, datetime, timedelta
from typing import Optional
from uuid import uuid4
from numeric_utils import finite_or_none  # N1: 읽기 경계 NaN/inf 차단
from database import get_connection, kst_today


# ──────────────────────────────────────────────────────────────────────
# ISO 주차 헬퍼
# ──────────────────────────────────────────────────────────────────────

def get_iso_week(d: date) -> tuple[int, int]:
    """date 객체 → (ISO year, ISO week)
    ※ 12월 말일이 익년 W01 일 수도 있음 (ISO 표준)"""
    iso = d.isocalendar()
    return (iso[0], iso[1])


def get_week_range(year: int, week: int) -> tuple[date, date]:
    """ISO (year, week) → (월요일, 일요일) 날짜 범위"""
    # ISO week 1: 1월 4일이 포함된 주
    jan4 = date(year, 1, 4)
    jan4_iso = jan4.isocalendar()
    # 1월 4일이 속한 주의 월요일
    week1_monday = jan4 - timedelta(days=jan4_iso[2] - 1)
    target_monday = week1_monday + timedelta(weeks=week - 1)
    target_sunday = target_monday + timedelta(days=6)
    return (target_monday, target_sunday)


def get_prev_week(year: int, week: int) -> tuple[int, int]:
    """직전 ISO 주차 반환"""
    monday, _ = get_week_range(year, week)
    prev_monday = monday - timedelta(days=7)
    return get_iso_week(prev_monday)


# ──────────────────────────────────────────────────────────────────────
# 주간 지표 집계
# ──────────────────────────────────────────────────────────────────────

def get_weekly_indicator_avg(
    year: int,
    week: int,
    keywords: Optional[list[str]] = None,
) -> dict:
    """
    market_indicators 테이블에서 해당 ISO 주의 키워드별 평균/최소/최대 반환.

    Args:
        year, week : ISO 주차
        keywords   : 조회할 키워드 리스트 (None이면 전체)

    Returns:
        {keyword: {"avg": float, "min": float, "max": float, "n": int}}
    """
    monday, sunday = get_week_range(year, week)
    start_str = monday.isoformat()
    end_str = sunday.isoformat()

    con = get_connection()
    try:
        if keywords:
            placeholders = ",".join(["?"] * len(keywords))
            sql = f"""
                SELECT keyword, AVG(value), MIN(value), MAX(value), COUNT(*)
                FROM market_indicators
                WHERE date >= ? AND date <= ? AND keyword IN ({placeholders})
                GROUP BY keyword
            """
            params = [start_str, end_str] + list(keywords)
        else:
            sql = """
                SELECT keyword, AVG(value), MIN(value), MAX(value), COUNT(*)
                FROM market_indicators
                WHERE date >= ? AND date <= ?
                GROUP BY keyword
            """
            params = [start_str, end_str]
        rows = con.execute(sql, params).fetchall()
        return {
            row[0]: {"avg": row[1], "min": row[2], "max": row[3], "n": row[4]}
            for row in rows
        }
    except Exception as e:
        print(f"[period_analytics] get_weekly_indicator_avg 오류: {e}")
        return {}
    finally:
        con.close()


def get_weekly_regime_distribution(year: int, week: int) -> dict:
    """
    regime_log에서 해당 ISO 주의 라벨 빈도, VIX 평균, MDD 평균 등 집계.

    Returns:
        {
            "label_freq": {"🟢 평시 순항": 5, ...},
            "vix_avg": float, "vix_min": float, "vix_max": float,
            "mdd_avg": float, "mdd_min": float,
            "macro_light_freq": {"green": 5, ...},
            "n_days": int
        }
    """
    monday, sunday = get_week_range(year, week)
    start_str = monday.isoformat()
    end_str = sunday.isoformat()

    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, label, vix, qqq_mdd, macro_light, vix_weather, gear_state
            FROM regime_log
            WHERE date >= ? AND date <= ?
            ORDER BY date
        """, (start_str, end_str)).fetchall()

        if not rows:
            return {
                "label_freq": {}, "vix_avg": None, "vix_min": None, "vix_max": None,
                "mdd_avg": None, "mdd_min": None, "macro_light_freq": {},
                "vix_weather_freq": {}, "gear_state_freq": {}, "n_days": 0,
            }

        label_freq = {}
        macro_freq = {}
        weather_freq = {}
        gear_freq = {}
        vix_vals = []
        mdd_vals = []
        for r in rows:
            _, label, vix, mdd, macro, weather, gear = r
            label_freq[label] = label_freq.get(label, 0) + 1
            if macro:
                macro_freq[macro] = macro_freq.get(macro, 0) + 1
            if weather:
                weather_freq[weather] = weather_freq.get(weather, 0) + 1
            if gear:
                gear_freq[gear] = gear_freq.get(gear, 0) + 1
            if vix is not None:
                vix_vals.append(vix)
            if mdd is not None:
                mdd_vals.append(mdd)

        return {
            "label_freq": label_freq,
            "vix_avg": sum(vix_vals) / len(vix_vals) if vix_vals else None,
            "vix_min": min(vix_vals) if vix_vals else None,
            "vix_max": max(vix_vals) if vix_vals else None,
            "mdd_avg": sum(mdd_vals) / len(mdd_vals) if mdd_vals else None,
            "mdd_min": min(mdd_vals) if mdd_vals else None,
            "macro_light_freq": macro_freq,
            "vix_weather_freq": weather_freq,
            "gear_state_freq": gear_freq,
            "n_days": len(rows),
        }
    except Exception as e:
        print(f"[period_analytics] get_weekly_regime_distribution 오류: {e}")
        return {"label_freq": {}, "n_days": 0}
    finally:
        con.close()


def get_weekly_portfolio_return(
    year: int,
    week: int,
    tickers: Optional[list[str]] = None,
) -> dict:
    """
    portfolio_etf 테이블에서 해당 ISO 주의 티커별 시작가/종료가/수익률.

    Returns:
        {ticker: {"start_price": float, "end_price": float,
                  "return_pct": float, "mdd_avg": float}}
    """
    monday, sunday = get_week_range(year, week)
    start_str = monday.isoformat()
    end_str = sunday.isoformat()

    con = get_connection()
    try:
        if tickers:
            placeholders = ",".join(["?"] * len(tickers))
            sql = f"""
                SELECT ticker, date, price, mdd_52w
                FROM portfolio_etf
                WHERE date >= ? AND date <= ? AND ticker IN ({placeholders})
                ORDER BY ticker, date
            """
            params = [start_str, end_str] + list(tickers)
        else:
            sql = """
                SELECT ticker, date, price, mdd_52w
                FROM portfolio_etf
                WHERE date >= ? AND date <= ?
                ORDER BY ticker, date
            """
            params = [start_str, end_str]
        rows = con.execute(sql, params).fetchall()

        result: dict = {}
        for ticker, dt, price, mdd in rows:
            entry = result.setdefault(ticker, {"prices": [], "mdds": []})
            if price is not None:
                entry["prices"].append((dt, price))
            if mdd is not None:
                entry["mdds"].append(mdd)

        out = {}
        for ticker, ent in result.items():
            prices = ent["prices"]
            mdds = ent["mdds"]
            if not prices:
                continue
            prices.sort()
            start_p = prices[0][1]
            end_p = prices[-1][1]
            ret = (end_p / start_p - 1) * 100 if start_p else None
            out[ticker] = {
                "start_price": start_p,
                "end_price": end_p,
                "return_pct": ret,
                "mdd_avg": sum(mdds) / len(mdds) if mdds else None,
                "n_days": len(prices),
            }
        return out
    except Exception as e:
        print(f"[period_analytics] get_weekly_portfolio_return 오류: {e}")
        return {}
    finally:
        con.close()


def get_weekly_action_count(year: int, week: int) -> int | None:
    """action_log에서 해당 ISO 주의 이행 건수 (executed=1). 조회 오류 시 None."""
    monday, sunday = get_week_range(year, week)
    con = None
    try:
        con = get_connection()
        row = con.execute("""
            SELECT COUNT(*) FROM action_log
            WHERE date >= ? AND date <= ? AND executed = 1
        """, (monday.isoformat(), sunday.isoformat())).fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    except Exception:
        return None
    finally:
        if con is not None:
            con.close()


# ──────────────────────────────────────────────────────────────────────
# 8주 시계열
# ──────────────────────────────────────────────────────────────────────

def get_8week_indicator_series(
    end_year: int,
    end_week: int,
    keywords: list[str],
) -> list[dict]:
    """
    end_year-end_week 까지 직전 8주의 키워드별 평균 시계열.

    Returns:
        [
          {"week": "2026-W10", "monday": "2026-03-02",
           "VIX": 18.5, "HY_SPREAD": 2.9, ...},
          ...
          (총 8주, 최신이 마지막)
        ]
    """
    out = []
    cur_y, cur_w = end_year, end_week
    weeks = []
    for _ in range(8):
        weeks.append((cur_y, cur_w))
        cur_y, cur_w = get_prev_week(cur_y, cur_w)
    weeks.reverse()  # 오래된 → 최신

    for y, w in weeks:
        avg_data = get_weekly_indicator_avg(y, w, keywords)
        monday, _ = get_week_range(y, w)
        row = {"week": f"{y}-W{w:02d}", "monday": monday.isoformat()}
        for kw in keywords:
            d = avg_data.get(kw)
            row[kw] = d["avg"] if d else None
        out.append(row)
    return out


# ──────────────────────────────────────────────────────────────────────
# 통합 요약 (주간 탭 메인 진입점)
# ──────────────────────────────────────────────────────────────────────

def get_weekly_summary(
    year: int,
    week: int,
    prev_compare: bool = True,
) -> dict:
    """
    주간 탭의 모든 정보를 한 번에 수집하여 반환.

    Args:
        year, week    : ISO 주차
        prev_compare  : True 시 직전 주 비교 데이터 포함

    Returns:
        {
            "year": int, "week": int,
            "monday": "YYYY-MM-DD", "sunday": "YYYY-MM-DD",
            "indicators": {keyword: {avg, min, max, n}},
            "regime": {label_freq, vix_avg, ...},
            "portfolio": {ticker: {start, end, return_pct}},
            "action_count": int,
            "n_days_indicators": int,
            "prev": {...} 또는 None,  # prev_compare=True 시
            "delta_indicators": {keyword: {abs_delta, pct_delta}},
        }
    """
    monday, sunday = get_week_range(year, week)

    # 주요 지표만 빠르게 (8주 차트와 통일)
    main_keywords = [
        "VIX", "MOVE", "HY_SPREAD", "SAHM_RULE",
        "TNX", "T10YIE", "DFII10", "T5YIE",
        "GRID",  # Fear & Greed
        "ATLANTA_WAGE", "NY_FED_EMPIRE", "PHILLY_FED_MFG", "CFNAI",
    ]

    indicators = get_weekly_indicator_avg(year, week, main_keywords)
    regime = get_weekly_regime_distribution(year, week)
    portfolio = get_weekly_portfolio_return(year, week)
    action_count = get_weekly_action_count(year, week)

    summary = {
        "year": year,
        "week": week,
        "label": f"{year}-W{week:02d}",
        "monday": monday.isoformat(),
        "sunday": sunday.isoformat(),
        "indicators": indicators,
        "regime": regime,
        "portfolio": portfolio,
        "action_count": action_count,
        "action_count_status": "UNAVAILABLE" if action_count is None else "OK",
        "n_days_indicators": max(
            (d.get("n", 0) for d in indicators.values()), default=0
        ),
    }

    if prev_compare:
        py, pw = get_prev_week(year, week)
        prev_indicators = get_weekly_indicator_avg(py, pw, main_keywords)
        prev_regime = get_weekly_regime_distribution(py, pw)

        summary["prev"] = {
            "year": py, "week": pw,
            "label": f"{py}-W{pw:02d}",
            "indicators": prev_indicators,
            "regime": prev_regime,
        }

        # delta 계산
        delta = {}
        for kw, this in indicators.items():
            prev = prev_indicators.get(kw)
            if not prev or this["avg"] is None or prev["avg"] is None:
                continue
            abs_d = this["avg"] - prev["avg"]
            pct_d = abs_d / prev["avg"] * 100 if prev["avg"] else None
            delta[kw] = {"abs": abs_d, "pct": pct_d}
        summary["delta_indicators"] = delta

    return summary


# ──────────────────────────────────────────────────────────────────────
# 월간 — Phase 8-③
# ──────────────────────────────────────────────────────────────────────

def get_month_range(year: int, month: int) -> tuple[date, date]:
    """year-month 의 (1일, 마지막 일) 반환"""
    first = date(year, month, 1)
    if month == 12:
        next_first = date(year + 1, 1, 1)
    else:
        next_first = date(year, month + 1, 1)
    last = next_first - timedelta(days=1)
    return (first, last)


def get_prev_month(year: int, month: int) -> tuple[int, int]:
    """직전 월 반환"""
    if month == 1:
        return (year - 1, 12)
    return (year, month - 1)


def get_iso_weeks_in_month(year: int, month: int) -> list[tuple[int, int]]:
    """year-month 안에 포함된 ISO 주차 리스트 (월요일이 그 달에 속한 주 기준)
    예: 2026-04 → [(2026, 14), (2026, 15), (2026, 16), (2026, 17), (2026, 18)]"""
    first, last = get_month_range(year, month)
    weeks = []
    seen = set()
    d = first
    while d <= last:
        iso_y, iso_w = get_iso_week(d)
        # 그 ISO 주의 월요일이 month에 속해야 포함
        monday, _ = get_week_range(iso_y, iso_w)
        if monday.month == month and monday.year == year:
            key = (iso_y, iso_w)
            if key not in seen:
                seen.add(key)
                weeks.append(key)
        d += timedelta(days=1)
    return weeks


def get_monthly_indicator_avg(
    year: int,
    month: int,
    keywords: Optional[list[str]] = None,
) -> dict:
    """월간 지표 평균 — 주간 함수와 동일 패턴"""
    first, last = get_month_range(year, month)
    start_str = first.isoformat()
    end_str = last.isoformat()

    con = get_connection()
    try:
        if keywords:
            placeholders = ",".join(["?"] * len(keywords))
            sql = f"""
                SELECT keyword, AVG(value), MIN(value), MAX(value), COUNT(*)
                FROM market_indicators
                WHERE date >= ? AND date <= ? AND keyword IN ({placeholders})
                GROUP BY keyword
            """
            params = [start_str, end_str] + list(keywords)
        else:
            sql = """
                SELECT keyword, AVG(value), MIN(value), MAX(value), COUNT(*)
                FROM market_indicators
                WHERE date >= ? AND date <= ?
                GROUP BY keyword
            """
            params = [start_str, end_str]
        rows = con.execute(sql, params).fetchall()
        return {
            row[0]: {"avg": row[1], "min": row[2], "max": row[3], "n": row[4]}
            for row in rows
        }
    except Exception as e:
        print(f"[period_analytics] get_monthly_indicator_avg 오류: {e}")
        return {}
    finally:
        con.close()


def get_monthly_regime_distribution(year: int, month: int) -> dict:
    """월간 레짐 라벨 빈도 — 주간 함수와 동일 패턴"""
    first, last = get_month_range(year, month)
    start_str = first.isoformat()
    end_str = last.isoformat()

    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, label, vix, qqq_mdd, macro_light, vix_weather, gear_state
            FROM regime_log
            WHERE date >= ? AND date <= ?
            ORDER BY date
        """, (start_str, end_str)).fetchall()

        if not rows:
            return {
                "label_freq": {}, "vix_avg": None, "vix_min": None, "vix_max": None,
                "mdd_avg": None, "mdd_min": None, "macro_light_freq": {},
                "vix_weather_freq": {}, "gear_state_freq": {}, "n_days": 0,
            }

        label_freq = {}
        macro_freq = {}
        weather_freq = {}
        gear_freq = {}
        vix_vals = []
        mdd_vals = []
        for r in rows:
            _, label, vix, mdd, macro, weather, gear = r
            label_freq[label] = label_freq.get(label, 0) + 1
            if macro:
                macro_freq[macro] = macro_freq.get(macro, 0) + 1
            if weather:
                weather_freq[weather] = weather_freq.get(weather, 0) + 1
            if gear:
                gear_freq[gear] = gear_freq.get(gear, 0) + 1
            if vix is not None:
                vix_vals.append(vix)
            if mdd is not None:
                mdd_vals.append(mdd)

        return {
            "label_freq": label_freq,
            "vix_avg": sum(vix_vals) / len(vix_vals) if vix_vals else None,
            "vix_min": min(vix_vals) if vix_vals else None,
            "vix_max": max(vix_vals) if vix_vals else None,
            "mdd_avg": sum(mdd_vals) / len(mdd_vals) if mdd_vals else None,
            "mdd_min": min(mdd_vals) if mdd_vals else None,
            "macro_light_freq": macro_freq,
            "vix_weather_freq": weather_freq,
            "gear_state_freq": gear_freq,
            "n_days": len(rows),
        }
    except Exception as e:
        print(f"[period_analytics] get_monthly_regime_distribution 오류: {e}")
        return {"label_freq": {}, "n_days": 0}
    finally:
        con.close()


def get_monthly_portfolio_return(
    year: int,
    month: int,
    tickers: Optional[list[str]] = None,
) -> dict:
    """월간 포트폴리오 수익률 — 주간 함수와 동일 패턴"""
    first, last = get_month_range(year, month)
    start_str = first.isoformat()
    end_str = last.isoformat()

    con = get_connection()
    try:
        if tickers:
            placeholders = ",".join(["?"] * len(tickers))
            sql = f"""
                SELECT ticker, date, price, mdd_52w
                FROM portfolio_etf
                WHERE date >= ? AND date <= ? AND ticker IN ({placeholders})
                ORDER BY ticker, date
            """
            params = [start_str, end_str] + list(tickers)
        else:
            sql = """
                SELECT ticker, date, price, mdd_52w
                FROM portfolio_etf
                WHERE date >= ? AND date <= ?
                ORDER BY ticker, date
            """
            params = [start_str, end_str]
        rows = con.execute(sql, params).fetchall()

        result: dict = {}
        for ticker, dt, price, mdd in rows:
            entry = result.setdefault(ticker, {"prices": [], "mdds": []})
            if price is not None:
                entry["prices"].append((dt, price))
            if mdd is not None:
                entry["mdds"].append(mdd)

        out = {}
        for ticker, ent in result.items():
            prices = ent["prices"]
            mdds = ent["mdds"]
            if not prices:
                continue
            prices.sort()
            start_p = prices[0][1]
            end_p = prices[-1][1]
            ret = (end_p / start_p - 1) * 100 if start_p else None
            out[ticker] = {
                "start_price": start_p,
                "end_price": end_p,
                "return_pct": ret,
                "mdd_avg": sum(mdds) / len(mdds) if mdds else None,
                "n_days": len(prices),
            }
        return out
    except Exception as e:
        print(f"[period_analytics] get_monthly_portfolio_return 오류: {e}")
        return {}
    finally:
        con.close()


def get_monthly_action_count(year: int, month: int) -> int | None:
    """월간 매매 지시 이행 건수. 정상 0건은 0, DB 조회 오류는 None을 반환한다."""
    first, last = get_month_range(year, month)
    con = None
    try:
        con = get_connection()
        row = con.execute("""
            SELECT COUNT(*) FROM action_log
            WHERE date >= ? AND date <= ? AND executed = 1
        """, (first.isoformat(), last.isoformat())).fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    except Exception:
        return None
    finally:
        if con is not None:
            con.close()


def get_12month_indicator_series(
    end_year: int,
    end_month: int,
    keywords: list[str],
) -> list[dict]:
    """end_year-end_month까지 직전 12개월 시계열 (오래된 → 최신)"""
    out = []
    months = []
    cur_y, cur_m = end_year, end_month
    for _ in range(12):
        months.append((cur_y, cur_m))
        cur_y, cur_m = get_prev_month(cur_y, cur_m)
    months.reverse()

    for y, m in months:
        avg_data = get_monthly_indicator_avg(y, m, keywords)
        first, _ = get_month_range(y, m)
        row = {"month": f"{y}-{m:02d}", "first": first.isoformat()}
        for kw in keywords:
            d = avg_data.get(kw)
            row[kw] = d["avg"] if d else None
        out.append(row)
    return out


def get_monthly_summary(
    year: int,
    month: int,
    prev_compare: bool = True,
) -> dict:
    """월간 탭의 모든 정보를 한 번에 수집 — 주간 summary와 동일 패턴"""
    first, last = get_month_range(year, month)

    main_keywords = [
        "VIX", "MOVE", "HY_SPREAD", "SAHM_RULE",
        "TNX", "T10YIE", "DFII10", "T5YIE",
        "GRID",
        "ATLANTA_WAGE", "NY_FED_EMPIRE", "PHILLY_FED_MFG", "CFNAI",
    ]

    indicators = get_monthly_indicator_avg(year, month, main_keywords)
    regime = get_monthly_regime_distribution(year, month)
    portfolio = get_monthly_portfolio_return(year, month)
    action_count = get_monthly_action_count(year, month)
    iso_weeks = get_iso_weeks_in_month(year, month)

    summary = {
        "year": year,
        "month": month,
        "label": f"{year}-{month:02d}",
        "first": first.isoformat(),
        "last": last.isoformat(),
        "iso_weeks": iso_weeks,
        "iso_week_labels": [f"{y}-W{w:02d}" for y, w in iso_weeks],
        "indicators": indicators,
        "regime": regime,
        "portfolio": portfolio,
        "action_count": action_count,
        "action_count_status": "UNAVAILABLE" if action_count is None else "OK",
        "n_days_indicators": max(
            (d.get("n", 0) for d in indicators.values()), default=0
        ),
    }

    if prev_compare:
        py, pm = get_prev_month(year, month)
        prev_indicators = get_monthly_indicator_avg(py, pm, main_keywords)
        prev_regime = get_monthly_regime_distribution(py, pm)

        summary["prev"] = {
            "year": py, "month": pm,
            "label": f"{py}-{pm:02d}",
            "indicators": prev_indicators,
            "regime": prev_regime,
        }

        delta = {}
        for kw, this in indicators.items():
            prev = prev_indicators.get(kw)
            if not prev or this["avg"] is None or prev["avg"] is None:
                continue
            abs_d = this["avg"] - prev["avg"]
            pct_d = abs_d / prev["avg"] * 100 if prev["avg"] else None
            delta[kw] = {"abs": abs_d, "pct": pct_d}
        summary["delta_indicators"] = delta

    return summary


# ──────────────────────────────────────────────────────────────────────
# 분기/연간 — Phase 8-④ (경량 진척도 위주, Phase 9-⑥⑦에서 본격 확장)
# ──────────────────────────────────────────────────────────────────────

def get_quarter_range(year: int, quarter: int) -> tuple[date, date]:
    """year-Q (1~4) 의 (시작일, 종료일)"""
    start_month = (quarter - 1) * 3 + 1
    end_month = start_month + 2
    first = date(year, start_month, 1)
    if end_month == 12:
        next_first = date(year + 1, 1, 1)
    else:
        next_first = date(year, end_month + 1, 1)
    last = next_first - timedelta(days=1)
    return (first, last)


def get_current_quarter(d: date) -> tuple[int, int]:
    """date → (year, quarter)"""
    return (d.year, (d.month - 1) // 3 + 1)


def get_prev_quarter(year: int, quarter: int) -> tuple[int, int]:
    if quarter == 1:
        return (year - 1, 4)
    return (year, quarter - 1)


def get_year_range(year: int) -> tuple[date, date]:
    return (date(year, 1, 1), date(year, 12, 31))


def get_period_progress(start: date, end: date, today: Optional[date] = None) -> dict:
    """기간 진척도 (오늘 기준 %)
    Returns: {"days_total", "days_elapsed", "days_remaining", "progress_pct"}"""
    today = today or date.today()
    total = (end - start).days + 1
    if today < start:
        elapsed = 0
    elif today > end:
        elapsed = total
    else:
        elapsed = (today - start).days + 1
    return {
        "days_total": total,
        "days_elapsed": elapsed,
        "days_remaining": max(0, total - elapsed),
        "progress_pct": (elapsed / total * 100) if total else 0,
    }


def get_quarter_summary(year: int, quarter: int) -> dict:
    """분기 통합 — Phase 9-⑥에서 본격 확장 예정.
    현재는 진척도 + 누적 데이터 일수 + 포함 월 리스트 + 부분 지표 평균."""
    first, last = get_quarter_range(year, quarter)
    progress = get_period_progress(first, last)

    # 포함 월 리스트
    months = []
    cur_y, cur_m = year, (quarter - 1) * 3 + 1
    for _ in range(3):
        months.append((cur_y, cur_m))
        cur_m += 1
        if cur_m == 13:
            cur_m = 1
            cur_y += 1

    main_keywords = ["VIX", "MOVE", "HY_SPREAD", "SAHM_RULE", "GRID",
                     "TNX", "T10YIE", "ATLANTA_WAGE", "CFNAI"]

    # 분기 전체 평균 (현재까지 누적분만)
    con = get_connection()
    indicators = {}
    n_days_total = 0
    try:
        placeholders = ",".join(["?"] * len(main_keywords))
        rows = con.execute(
            f"""
            SELECT keyword, AVG(value), MIN(value), MAX(value), COUNT(*)
            FROM market_indicators
            WHERE date >= ? AND date <= ? AND keyword IN ({placeholders})
            GROUP BY keyword
            """,
            [first.isoformat(), last.isoformat()] + main_keywords,
        ).fetchall()
        indicators = {
            r[0]: {"avg": r[1], "min": r[2], "max": r[3], "n": r[4]}
            for r in rows
        }
        n_days_total = max((d["n"] for d in indicators.values()), default=0)
    except Exception as e:
        print(f"[period_analytics] get_quarter_summary indicators 오류: {e}")
    finally:
        con.close()

    # 레짐 라벨 카운트 (분기 전체)
    regime = get_quarterly_regime_distribution(year, quarter)

    return {
        "year": year,
        "quarter": quarter,
        "label": f"{year}-Q{quarter}",
        "first": first.isoformat(),
        "last": last.isoformat(),
        "months": [f"{y}-{m:02d}" for y, m in months],
        "progress": progress,
        "indicators": indicators,
        "n_days_indicators": n_days_total,
        "regime": regime,
    }


def get_quarterly_regime_distribution(year: int, quarter: int) -> dict:
    """분기 레짐 라벨 빈도"""
    first, last = get_quarter_range(year, quarter)
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT label, macro_light, vix_weather, gear_state, vix, qqq_mdd
            FROM regime_log
            WHERE date >= ? AND date <= ?
        """, (first.isoformat(), last.isoformat())).fetchall()
        if not rows:
            return {"label_freq": {}, "n_days": 0}

        label_freq = {}
        macro_freq = {}
        weather_freq = {}
        gear_freq = {}
        vix_vals = []
        mdd_vals = []
        for label, macro, weather, gear, vix, mdd in rows:
            label_freq[label] = label_freq.get(label, 0) + 1
            if macro:
                macro_freq[macro] = macro_freq.get(macro, 0) + 1
            if weather:
                weather_freq[weather] = weather_freq.get(weather, 0) + 1
            if gear:
                gear_freq[gear] = gear_freq.get(gear, 0) + 1
            if vix is not None:
                vix_vals.append(vix)
            if mdd is not None:
                mdd_vals.append(mdd)

        return {
            "label_freq": label_freq,
            "macro_light_freq": macro_freq,
            "vix_weather_freq": weather_freq,
            "gear_state_freq": gear_freq,
            "vix_avg": sum(vix_vals) / len(vix_vals) if vix_vals else None,
            "vix_max": max(vix_vals) if vix_vals else None,
            "mdd_min": min(mdd_vals) if mdd_vals else None,
            "n_days": len(rows),
        }
    except Exception:
        return {"label_freq": {}, "n_days": 0}
    finally:
        con.close()


def get_year_summary(year: int) -> dict:
    """연간 통합 — Phase 9-⑦에서 본격 확장 예정.
    현재는 YTD 진척도 + 4분기 진행 상태 + 누적 일수."""
    first, last = get_year_range(year)
    progress = get_period_progress(first, last)

    # 4분기 각 진척도
    quarters = []
    today = date.today()
    for q in range(1, 5):
        q_first, q_last = get_quarter_range(year, q)
        q_prog = get_period_progress(q_first, q_last, today)
        # 분기별 누적 데이터 일수 (간단)
        con = get_connection()
        try:
            row = con.execute("""
                SELECT COUNT(DISTINCT date) FROM market_indicators
                WHERE date >= ? AND date <= ?
            """, (q_first.isoformat(), q_last.isoformat())).fetchone()
            q_n_days = row[0] if row else 0
        except Exception:
            q_n_days = 0
        finally:
            con.close()

        quarters.append({
            "quarter": q,
            "label": f"{year}-Q{q}",
            "first": q_first.isoformat(),
            "last": q_last.isoformat(),
            "progress_pct": q_prog["progress_pct"],
            "n_days_data": q_n_days,
            "status": (
                "complete" if q_prog["progress_pct"] >= 100 else
                ("active" if q_prog["progress_pct"] > 0 else "future")
            ),
        })

    # 연간 누적 데이터
    con = get_connection()
    try:
        ytd_row = con.execute("""
            SELECT COUNT(DISTINCT date) FROM market_indicators
            WHERE date >= ? AND date <= ?
        """, (first.isoformat(), last.isoformat())).fetchone()
        ytd_days = ytd_row[0] if ytd_row else 0

        regime_row = con.execute("""
            SELECT COUNT(*) FROM regime_log
            WHERE date >= ? AND date <= ?
        """, (first.isoformat(), last.isoformat())).fetchone()
        regime_days = regime_row[0] if regime_row else 0

        action_row = con.execute("""
            SELECT COUNT(*) FROM action_log
            WHERE date >= ? AND date <= ? AND executed = 1
        """, (first.isoformat(), last.isoformat())).fetchone()
        action_count = action_row[0] if action_row else 0
    except Exception:
        ytd_days = regime_days = action_count = 0
    finally:
        con.close()

    return {
        "year": year,
        "label": str(year),
        "first": first.isoformat(),
        "last": last.isoformat(),
        "progress": progress,
        "quarters": quarters,
        "ytd_data_days": ytd_days,
        "ytd_regime_days": regime_days,
        "ytd_action_count": action_count,
    }


# ──────────────────────────────────────────────────────────────────────
# 4분면 판단 시스템 — Phase 8-⑤
#
# 모델: All Weather 2축 (성장 × 인플레) + 다층 시각화 + 8-Phase 매핑
# 가중치 초안: 백테스트 §22 + Claude/Gemini 합의 (3개월 검증 → 6개월 보강)
# ──────────────────────────────────────────────────────────────────────

# 각 지표별 점수 매핑 룰 — 단순 임계값 분기 (-1.0 ~ +1.0)
# Phase 9 진입 시 12개월 z-score 정규화로 보강 예정
INDICATOR_SCORE_RULES = {
    # ── 성장 축 ─────────────────────────────────
    "CFNAI": {
        "axis": "growth", "weight": 0.25, "inverse": False,
        "thresholds": [-0.7, 0.0, 0.3],   # 침체 / 평균이하 / 평균 / 가속
        "scores":     [-1.0, -0.4, +0.3, +1.0],
    },
    "NY_FED_EMPIRE": {
        "axis": "growth", "weight": 0.15, "inverse": False,
        "thresholds": [-10.0, 0.0, 10.0],
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    "PHILLY_FED_MFG": {
        "axis": "growth", "weight": 0.15, "inverse": False,
        "thresholds": [-10.0, 0.0, 10.0],
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    # v2026.06.13: USSLIND(발표 중단 — 최종 관측 2020-02, health_check 적발)
    # → INDPRO_YOY 교체. 성장축에 동행지표 직접 편입 (Phase 18-⓪ 설계 경로)
    "INDPRO_YOY": {
        "axis": "growth", "weight": 0.15, "inverse": False,
        "thresholds": [0.0, 1.0, 2.5],    # 산업생산 YoY %: <0 수축 / 완만 / 정상 / 강한 확장
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    "ICSA": {
        "axis": "growth", "weight": 0.20, "inverse": True,  # 실업급여 ↑ = 성장 ↓
        "thresholds": [220_000, 270_000, 320_000],
        "scores":     [+1.0, +0.3, -0.3, -1.0],   # inverse 적용된 결과
    },

    # ── 인플레 축 (v2026.06.16 Phase 21-④b 재설계 — 룰화) ────────────────
    # 백테(backtest_inflation_axis.py, 940개월 1948~2026): 현행 레벨 기반 축은
    # 실현 CPI_YoY 와 r=-0.12(무관/약역상관), 재설계 v2 는 r=+0.85. PPIACO/WTI
    # 를 '지수 절대값'으로 점수화하면 물가의 *변화율*을 측정 못 해 1970~80년대
    # 대인플레를 '저인플레'로, 현재 지수 래칫업을 '고인플레'로 오판하던 결함 정정.
    # → 실현 인플레(CPI/PCE YoY) 편입 + PPIACO 레벨→YoY · WTI 레벨→1M 충격.
    #   (이전 레벨 스펙은 backtest_inflation_axis.OLD_INFLATION_SPEC 에 동결 보존)
    # 실현 인플레 (신설 — '지금 물가가 몇 %' 직접 측정)
    # P29-K3: subgroup 태그는 실현/기대 분해 표시 전용 메타 — 점수 계산 무영향.
    "CPI_YOY": {
        "axis": "inflation", "weight": 0.20, "inverse": False,
        "subgroup": "realized",
        "thresholds": [2.0, 3.0, 4.0],
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    "PCE_YOY": {
        "axis": "inflation", "weight": 0.10, "inverse": False,
        "subgroup": "realized",
        "thresholds": [2.0, 2.5, 3.5],    # 연준 목표 2% 중심
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    # 기대 인플레 (브레이크이븐 — 가중 축소 0.45→0.25)
    "T5YIE": {
        "axis": "inflation", "weight": 0.15, "inverse": False,
        "subgroup": "expected",
        "thresholds": [1.5, 2.0, 2.7],
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    "T10YIE": {
        "axis": "inflation", "weight": 0.10, "inverse": False,
        "subgroup": "expected",
        "thresholds": [1.5, 2.0, 2.7],
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    # 투입가격 (PPIACO 레벨→YoY 전환[고착 해소], WTI 레벨→1M decimal 충격)
    "PPIACO_YOY": {
        "axis": "inflation", "weight": 0.10, "inverse": False,
        "subgroup": "realized",
        "thresholds": [0.0, 3.0, 6.0],
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    "WTI_1M": {
        "axis": "inflation", "weight": 0.05, "inverse": False,
        "thresholds": [-0.05, 0.05, 0.15],   # decimal (0.15 = +15% MoM)
        "scores":     [-1.0, -0.3, +0.3, +1.0],
    },
    "DFII10": {
        "axis": "inflation", "weight": 0.05, "inverse": True,  # 실질금리 ↑ = 디스인플레
        "thresholds": [0.5, 1.5, 2.5],
        "scores":     [+1.0, +0.3, -0.3, -1.0],
    },

    # ── 양축 동시 (임금) ─────────────────────────
    "ATLANTA_WAGE": {
        "axis": "both",
        "weight_growth": 0.10, "weight_inflation": 0.10, "inverse": False,
        # 4.5%+ 인플레-임금 나선 / 3.0% 미만 임금 둔화 = 성장 약화
        "thresholds": [3.0, 4.0, 4.5],
        # 성장축: 임금↑ = 성장↑ (적정 범위까지)
        "scores_growth":    [-0.5, +0.2, +0.5, 0.0],   # 4.5%+ 과열은 중립
        # 인플레축: 임금↑ = 인플레↑
        "scores_inflation": [-0.3, 0.0, +0.5, +1.0],
    },
}


# v2026.06.16 Phase 21-④b: 그림자 스펙(INFLATION_AXIS_V2)·compute_inflation_score_v2
# 는 룰화로 INDICATOR_SCORE_RULES 에 승격되며 제거됨. '현행(레벨) vs 제안(v2)'
# 비교 도구는 backtest_inflation_axis.py(OLD_INFLATION_SPEC 동결) 에 보존.


def _score_value(value, thresholds, scores):
    """값을 임계 구간 점수로 매핑.
    thresholds=[t1, t2, t3] / scores=[s0, s1, s2, s3]
    value < t1: s0 / t1<=value<t2: s1 / t2<=value<t3: s2 / value>=t3: s3"""
    # N1: NaN 은 `nan<t` 가 전부 False → 마지막 scores[3](최고 구간)으로 둔갑.
    # 비유한은 None 으로 강등(점수 미산출) — 조용한 최고구간 오분류 차단.
    if finite_or_none(value) is None:
        return None
    if value < thresholds[0]:
        return scores[0]
    if value < thresholds[1]:
        return scores[1]
    if value < thresholds[2]:
        return scores[2]
    return scores[3]


def _get_latest_value(keyword: str, target_date: Optional[str] = None) -> Optional[float]:
    """market_indicators에서 keyword의 최신값 (target_date 이전 가장 최근)"""
    con = get_connection()
    try:
        if target_date:
            row = con.execute("""
                SELECT value FROM market_indicators
                WHERE keyword=? AND date <= ?
                ORDER BY date DESC LIMIT 1
            """, (keyword, target_date)).fetchone()
        else:
            row = con.execute("""
                SELECT value FROM market_indicators
                WHERE keyword=? AND date<=?
                ORDER BY date DESC LIMIT 1
            """, (keyword, kst_today().isoformat())).fetchone()
        return finite_or_none(row[0]) if row else None   # N1: 비유한 강등
    except Exception:
        return None
    finally:
        con.close()


def _get_avg_value(keyword: str, start_date: str, end_date: str) -> Optional[float]:
    """market_indicators에서 keyword의 기간 평균 (영업일 행만).

    v2026.06.13: 주말 복제 행 제외 — 금요일 값이 주간 평균에서 3/7 가중되던
    왜곡 수정 (주간/월간 기간 통계 — 정보성).
    """
    con = get_connection()
    try:
        row = con.execute("""
            SELECT AVG(value) FROM market_indicators
            WHERE keyword=? AND date >= ? AND date <= ?
              AND strftime('%w', date) NOT IN ('0','6')
        """, (keyword, start_date, end_date)).fetchone()
        return finite_or_none(row[0]) if row else None   # N1: AVG 결과 비유한 강등
    except Exception:
        return None
    finally:
        con.close()


def compute_growth_score(
    target_date: Optional[str] = None,
    period_avg: Optional[tuple[str, str]] = None,
) -> dict:
    """
    성장 점수 계산.
    - target_date 단일 시점 (latest <= target_date)
    - period_avg=(start, end) 기간 평균 — 주간/월간/분기/연간 전용

    Returns: {"score": float -3~+3, "components": [{kw, value, score, weight}, ...]}
    """
    components = []
    weighted_sum = 0.0
    total_weight = 0.0

    for kw, rule in INDICATOR_SCORE_RULES.items():
        axis = rule.get("axis")
        if axis not in ("growth", "both"):
            continue

        weight = rule.get("weight") if axis == "growth" else rule.get("weight_growth")
        if not weight:
            continue

        if period_avg:
            value = _get_avg_value(kw, period_avg[0], period_avg[1])
        else:
            value = _get_latest_value(kw, target_date)

        if value is None:
            continue

        if axis == "both":
            score = _score_value(value, rule["thresholds"], rule["scores_growth"])
        else:
            score = _score_value(value, rule["thresholds"], rule["scores"])

        if score is None:
            continue

        weighted_sum += score * weight
        total_weight += weight
        components.append({
            "keyword": kw, "value": value, "score": score, "weight": weight,
        })

    if total_weight == 0:
        return {"score": None, "components": components, "n_used": 0}

    # -1~+1 스케일 → -3~+3 으로 확장
    score_norm = weighted_sum / total_weight * 3.0
    return {
        "score": score_norm,
        "components": components,
        "n_used": len(components),
    }


def compute_inflation_score(
    target_date: Optional[str] = None,
    period_avg: Optional[tuple[str, str]] = None,
) -> dict:
    """인플레 점수 계산 — compute_growth_score와 동일 패턴"""
    components = []
    weighted_sum = 0.0
    total_weight = 0.0

    for kw, rule in INDICATOR_SCORE_RULES.items():
        axis = rule.get("axis")
        if axis not in ("inflation", "both"):
            continue

        weight = rule.get("weight") if axis == "inflation" else rule.get("weight_inflation")
        if not weight:
            continue

        if period_avg:
            value = _get_avg_value(kw, period_avg[0], period_avg[1])
        else:
            value = _get_latest_value(kw, target_date)

        if value is None:
            continue

        if axis == "both":
            score = _score_value(value, rule["thresholds"], rule["scores_inflation"])
        else:
            score = _score_value(value, rule["thresholds"], rule["scores"])

        if score is None:
            continue

        weighted_sum += score * weight
        total_weight += weight
        components.append({
            "keyword": kw, "value": value, "score": score, "weight": weight,
        })

    if total_weight == 0:
        return {"score": None, "components": components, "n_used": 0}

    score_norm = weighted_sum / total_weight * 3.0
    return {
        "score": score_norm,
        "components": components,
        "n_used": len(components),
    }


def decompose_inflation_axis(inflation_result: dict | None) -> Optional[dict]:
    """P29-K3: 인플레 축 실현/기대 서브그룹 분해 (표시 전용 — 축 점수 불변).

    코요리 Q2 '실현 hot vs 기대 cold 분열 체제'가 혼합 점수 하나로 뭉개지는
    것을 가시화. compute_inflation_score 의 components 를 subgroup 태그
    (realized: CPI/PCE/PPIACO YoY, expected: T5YIE/T10YIE)별 가중 재정규화.
    서브 점수는 -1~+1 (혼합 축 -3~+3 과 다른 스케일 — 캡션에 명시).
    어느 한쪽 서브그룹 지표 전멸 시 None (fail-open — 캡션 생략).
    """
    comps = (inflation_result or {}).get("components") or []
    acc = {"realized": [0.0, 0.0], "expected": [0.0, 0.0]}   # [가중합, 가중치합]
    for c in comps:
        g = INDICATOR_SCORE_RULES.get(c.get("keyword"), {}).get("subgroup")
        if g in acc:
            acc[g][0] += c["score"] * c["weight"]
            acc[g][1] += c["weight"]
    if not (acc["realized"][1] > 0 and acc["expected"][1] > 0):
        return None
    realized = acc["realized"][0] / acc["realized"][1]
    expected = acc["expected"][0] / acc["expected"][1]
    divergence = realized - expected
    try:
        from config import INFLATION_SPLIT
        min_div = INFLATION_SPLIT["divergence_min"]
    except Exception:
        min_div = 0.6
    split = abs(divergence) >= min_div
    label = None
    if split:
        label = "실현 hot · 기대 cold" if divergence > 0 else "기대 hot · 실현 cold"
    return {
        "realized": round(realized, 3), "expected": round(expected, 3),
        "divergence": round(divergence, 3), "split": split, "label": label,
    }


def map_to_quadrant(growth: Optional[float], inflation: Optional[float]) -> Optional[str]:
    """성장 + 인플레 점수 → Q1/Q2/Q3/Q4"""
    if growth is None or inflation is None:
        return None
    if growth > 0 and inflation > 0:
        return "Q1"   # 인플레 호황
    if growth > 0 and inflation <= 0:
        return "Q2"   # Goldilocks
    if growth <= 0 and inflation <= 0:
        return "Q3"   # 침체
    return "Q4"        # 스태그


# 4분면 → 8-Phase 후보 (인수인계 §24.4 매핑)
QUADRANT_TO_PHASE = {
    "Q1": ["③ 과열 경계", "④ 인플레 초입", "⑥ 스태그 초입"],
    "Q2": ["① 초기 회복", "② 순항 확장 (Goldilocks)"],
    "Q3": ["⑧ 침체 확정"],
    "Q4": ["⑤ 인플레 심화", "⑦ 스태그 심화"],
}

QUADRANT_LABEL = {
    "Q1": "Q1 — 인플레 호황 (Reflation)",
    "Q2": "Q2 — 디스인플레 호황 (Goldilocks)",
    "Q3": "Q3 — 디플레/침체",
    "Q4": "Q4 — 스태그플레이션",
}


def map_quadrant_to_phase(quadrant: str, vix: Optional[float] = None,
                            hy: Optional[float] = None) -> dict:
    """4분면 + VIX/HY로 가장 가능성 높은 8-Phase 후보 좁히기"""
    candidates = QUADRANT_TO_PHASE.get(quadrant, [])
    primary = candidates[0] if candidates else None

    # VIX/HY 기반 보정 (단순 휴리스틱)
    if quadrant == "Q1" and hy is not None:
        # HY 안정이면 ③ 과열 / HY 상승이면 ④⑥
        if hy < 3.5:
            primary = "③ 과열 경계"
        elif hy < 4.5:
            primary = "④ 인플레 초입"
        else:
            primary = "⑥ 스태그 초입"
    elif quadrant == "Q2":
        # VIX 낮으면 ② 순항, 높으면 ① 회복 (이전 위기 직후)
        if vix is not None and vix < 18:
            primary = "② 순항 확장 (Goldilocks)"
        else:
            primary = "① 초기 회복"
    elif quadrant == "Q4" and hy is not None:
        if hy >= 4.5:
            primary = "⑦ 스태그 심화"
        else:
            primary = "⑤ 인플레 심화"

    return {"primary": primary, "candidates": candidates}


def compute_projected_quadrant(growth_now: Optional[float],
                                 inflation_now: Optional[float],
                                 layer0: Optional[dict] = None) -> dict:
    """
    (v2026.05.22 Phase 12-⑤) Annex D Layer 0 활성 시 6~10주 후 예상 좌표 추정.

    Layer 0 각 지표가 격발되면 성장 축에 음(-) 패널티 적용:
      ICSA   격발 → -0.4
      NFCI   격발 → -0.3 (신용 경색 → 성장 둔화)
      VIX 텀 격발 → -0.2 (시장 위험 회피 → 활동 둔화)
      Indeed 격발 → -0.4
    인플레 축은 영향 적음 (-0.1 미세 적용)

    Args:
        growth_now    : 현재 성장 점수
        inflation_now : 현재 인플레 점수
        layer0        : _judge_layer0_early_warning() 결과 dict (or None)

    Returns:
        {
          "growth_proj":    float | None,
          "inflation_proj": float | None,
          "quadrant_proj":  str | None,
          "delta_growth":   float,
          "delta_inflation": float,
          "applied":        bool,        # Layer 0 활성 여부
          "weeks_ahead":    int,         # 6~10 (대표 8)
          "reason":         str,
        }
    """
    if growth_now is None or inflation_now is None:
        return {"growth_proj": None, "inflation_proj": None, "quadrant_proj": None,
                 "delta_growth": 0, "delta_inflation": 0, "applied": False,
                 "weeks_ahead": 8, "reason": "현재 좌표 없음"}

    if not layer0 or not layer0.get("active"):
        return {"growth_proj": growth_now, "inflation_proj": inflation_now,
                 "quadrant_proj": map_to_quadrant(growth_now, inflation_now),
                 "delta_growth": 0, "delta_inflation": 0, "applied": False,
                 "weeks_ahead": 8,
                 "reason": "Layer 0 비활성 — 추세 유지 예상"}

    # 각 지표별 패널티 적용
    dg = 0.0
    di = 0.0
    reasons = []
    if layer0.get("icsa", {}).get("triggered"):
        dg -= 0.4
        reasons.append("ICSA 노동↓")
    if layer0.get("nfci", {}).get("triggered"):
        dg -= 0.3
        reasons.append("NFCI 신용경색")
    if layer0.get("vix_term", {}).get("triggered"):
        dg -= 0.2
        di -= 0.1
        reasons.append("VIX텀 위험회피")
    if layer0.get("indeed", {}).get("triggered"):
        dg -= 0.4
        reasons.append("Indeed 고용↓")

    growth_proj = round(max(-3.0, min(3.0, growth_now + dg)), 4)
    inflation_proj = round(max(-3.0, min(3.0, inflation_now + di)), 4)
    return {
        "growth_proj":    growth_proj,
        "inflation_proj": inflation_proj,
        "quadrant_proj":  map_to_quadrant(growth_proj, inflation_proj),
        "delta_growth":   round(dg, 4),
        "delta_inflation": round(di, 4),
        "applied":        True,
        "weeks_ahead":    8,
        "reason":         "6~10주 후 예상: " + " + ".join(reasons) if reasons else "Layer 0 격발 없음",
    }


def get_quadrant_snapshot(
    target_date: Optional[str] = None,
    period_avg: Optional[tuple[str, str]] = None,
    period_label: str = "현재",
) -> dict:
    """4분면 좌표 + 8-Phase + 시각화 + 선행 좌표 (v2026.05.22 Phase 12-⑤)"""
    g = compute_growth_score(target_date, period_avg)
    i = compute_inflation_score(target_date, period_avg)

    growth = g["score"]
    inflation = i["score"]
    quadrant = map_to_quadrant(growth, inflation) if growth is not None and inflation is not None else None

    # VIX/MOVE/HY (시각화 부속 정보)
    if period_avg:
        vix = _get_avg_value("VIX", *period_avg)
        move = _get_avg_value("MOVE", *period_avg)
        hy = _get_avg_value("HY_SPREAD", *period_avg)
    else:
        vix = _get_latest_value("VIX", target_date)
        move = _get_latest_value("MOVE", target_date)
        hy = _get_latest_value("HY_SPREAD", target_date)

    # VIX 기상도 분류 — config.VIX_WEATHER 정식 임계 사용
    # (v2026.06.12 수정: Phase 12-④ 임계 상향 때 이 함수만 구식 18/25/35 로
    #  남아 요약 카드(순항)와 4분면 점 색상(경계)이 어긋나던 버그)
    vix_weather = None
    if vix is not None:
        from config import VIX_WEATHER as _VW
        if vix < _VW["cruise"]:       vix_weather = "cruise"
        elif vix < _VW["caution"]:    vix_weather = "caution"
        elif vix < _VW["danger"]:     vix_weather = "danger"
        elif vix < _VW["emergency"]:  vix_weather = "storm"
        else:                         vix_weather = "emergency"

    # 변동성 강도 (VIX × MOVE 정규화 — 0.5 ~ 3.0 범위)
    vol_strength = None
    if vix is not None and move is not None:
        # 평시 VIX 18 / MOVE 80 기준
        vol_strength = ((vix / 18.0) ** 0.5 + (move / 80.0) ** 0.5) / 2

    # 신용 환경 (HY 기준)
    credit_state = None
    if hy is not None:
        if hy < 3.5:    credit_state = "green"
        elif hy < 4.5:  credit_state = "yellow"
        elif hy < 6.0:  credit_state = "yellow_deep"
        else:           credit_state = "red"

    # 8-Phase 매핑
    phase_info = map_quadrant_to_phase(quadrant, vix, hy) if quadrant else {"primary": None, "candidates": []}

    # (v2026.05.22 Phase 12-⑤) Layer 0 기반 선행 좌표 + VIX 텀 inversion
    layer0_info = None
    projected = None
    vix3m_val = None
    vix_term_inverted = False
    try:
        from analyzers.regime import _judge_layer0_early_warning
        layer0_info = _judge_layer0_early_warning()
        projected = compute_projected_quadrant(growth, inflation, layer0_info)
        # VIX 텀 inversion 마커 (점 크기 보조)
        if layer0_info.get("vix_term", {}).get("triggered"):
            vix_term_inverted = True
        vix3m_val = layer0_info.get("vix_term", {}).get("value")
    except Exception:
        pass

    return {
        "label": period_label,
        "growth": growth,
        "inflation": inflation,
        "quadrant": quadrant,
        "quadrant_label": QUADRANT_LABEL.get(quadrant, "데이터 부족") if quadrant else "데이터 부족",
        "phase_primary": phase_info["primary"],
        "phase_candidates": phase_info["candidates"],
        "vix": vix,
        "move": move,
        "hy": hy,
        "vix_weather": vix_weather,
        "vol_strength": vol_strength,
        "credit_state": credit_state,
        "components_growth": g["components"],
        "components_inflation": i["components"],
        "n_growth": g["n_used"],
        "n_inflation": i["n_used"],
        # ── (v2026.05.22 Phase 12-⑤) 선행지표 통합 ──
        "layer0":               layer0_info,        # Annex D Layer 0 매트릭스
        "projected":            projected,          # 선행 좌표 (6~10주 후 예상)
        "vix_term_inverted":    vix_term_inverted,  # VIX 텀 역전 마커
        "vix3m":                vix3m_val,
    }


# ──────────────────────────────────────────────────────────────────────
# Phase 8-⑧ — 12주 궤적 + 추세 속도 + 분면 경계 임박 알림
# ──────────────────────────────────────────────────────────────────────

def backfill_period_snapshots(start_date: str | None = None,
                                end_date: str | None = None,
                                verbose: bool = False,
                                force: bool = False) -> dict:
    """
    period_snapshot 누락 일자를 회고 채우기.

    Phase 8-⑥ 가동 전(2026-05-06 이전) 데이터는 누적되지 않음.
    이 함수가 regime_log 가용 날짜를 순회하여 그 시점 좌표를
    소급 계산 → period_snapshot 저장.

    Args:
        start_date / end_date : 'YYYY-MM-DD' 또는 None(regime_log 전체)
        force : True 면 **기존 스냅샷도 재계산·덮어쓰기** (룰 변경 후 4분면 좌표
                전량 재산출용 — v2026.06.16 Phase 21-④b 인플레 축 재설계).
                ⚠️ get_quadrant_snapshot 은 bubble_z 를 산출하지 않으므로
                덮어쓰기 시 **기존 bubble_z/tier/qld_max 를 재주입해 보존**한다
                (그렇지 않으면 ON CONFLICT 로 NULL 덮어쓰기 → 거품 이력 소실).

    Returns:
        {"filled": int, "skipped": int, "errors": int, "dates": list}
    """
    from database import (
        list_regime_dates, load_period_snapshots,
        save_period_snapshot,
    )

    # 가용 regime_log 날짜
    all_dates = list_regime_dates(start_date, end_date)
    if not all_dates:
        return {"filled": 0, "skipped": 0, "errors": 0, "dates": []}

    # 기존 스냅샷 — 일반 모드: skip 대상 / force 모드: bubble 보존 소스
    existing_rows = load_period_snapshots(
        start_date=all_dates[-1] if start_date is None else start_date,
        end_date=all_dates[0] if end_date is None else end_date,
    )
    existing_by_date = {r["date"]: r for r in existing_rows}
    existing_dates = set() if force else set(existing_by_date)

    filled = 0
    skipped = 0
    errors = 0
    filled_dates = []
    for d in sorted(all_dates):     # 오래된 → 최신
        if d in existing_dates:
            skipped += 1
            continue
        try:
            snap = get_quadrant_snapshot(target_date=d, period_label=d)
            if snap.get("growth") is None or snap.get("inflation") is None:
                errors += 1
                if verbose:
                    print(f"  [backfill] {d}: 좌표 미산출 (skip)")
                continue
            # force 재계산: 기존 거품 캐시 재주입 (UPSERT NULL 덮어쓰기 방지)
            if force:
                _ex = existing_by_date.get(d)
                if _ex and _ex.get("bubble_z") is not None:
                    snap["bubble_layer1"] = {
                        "composite": _ex.get("bubble_z"),
                        "tier":      _ex.get("bubble_tier"),
                        "qld_max":   _ex.get("bubble_qld_max"),
                    }
            if save_period_snapshot(d, snap):
                filled += 1
                filled_dates.append(d)
                if verbose:
                    print(f"  [backfill] {d}: ({snap['growth']:+.2f}, "
                          f"{snap['inflation']:+.2f}) {snap['quadrant']}")
            else:
                errors += 1
        except Exception as e:
            errors += 1
            if verbose:
                print(f"  [backfill] {d}: 오류 {e}")

    return {"filled": filled, "skipped": skipped, "errors": errors,
            "dates": filled_dates}


def compute_velocity(snapshots: list[dict]) -> dict:
    """
    4분면 좌표 시계열에서 추세 속도(Velocity) 계산.

    Args:
        snapshots : [{"date", "growth_score", "inflation_score"}, ...] 시간 오름차순

    Returns:
        {
            "avg_distance":  float | None,   # 단계 간 평균 이동 거리
            "last_distance": float | None,   # 직전 → 최신 이동 거리
            "state":         "insufficient" | "consolidation" | "normal" | "rapid",
            "direction":     str,            # 동/북/남동/... 8방위
        }
    """
    import math

    if not snapshots or len(snapshots) < 2:
        return {"avg_distance": None, "last_distance": None,
                "state": "insufficient", "direction": "—"}

    deltas = []
    for i in range(1, len(snapshots)):
        prev = snapshots[i-1]
        cur = snapshots[i]
        pg, pi = prev.get("growth_score"), prev.get("inflation_score")
        cg, ci = cur.get("growth_score"), cur.get("inflation_score")
        if None in (pg, pi, cg, ci):
            continue
        dx = cg - pg
        dy = ci - pi
        deltas.append((dx, dy, math.hypot(dx, dy)))

    if not deltas:
        return {"avg_distance": None, "last_distance": None,
                "state": "insufficient", "direction": "—"}

    avg = sum(d[2] for d in deltas) / len(deltas)
    last = deltas[-1][2]

    # 분류 (인수인계 §24 기준)
    if avg < 0.3:
        state = "consolidation"
    elif avg < 1.0:
        state = "normal"
    else:
        state = "rapid"

    # 최근 이동 방향 (마지막 단계 기준)
    last_dx, last_dy, _ = deltas[-1]
    direction = _classify_direction(last_dx, last_dy)

    return {
        "avg_distance":  avg,
        "last_distance": last,
        "state":         state,
        "direction":     direction,
    }


def _classify_direction(dx: float, dy: float) -> str:
    """8방위 분류"""
    import math
    if dx == 0 and dy == 0:
        return "정지"
    angle = math.degrees(math.atan2(dy, dx))
    # angle: 동=0 / 북=90 / 서=±180 / 남=-90
    if -22.5 <= angle < 22.5:
        return "동 (성장 가속)"
    if 22.5 <= angle < 67.5:
        return "북동 (성장+인플레↑)"
    if 67.5 <= angle < 112.5:
        return "북 (인플레 가속)"
    if 112.5 <= angle < 157.5:
        return "북서 (성장↓ + 인플레↑)"
    if angle >= 157.5 or angle < -157.5:
        return "서 (성장 둔화)"
    if -157.5 <= angle < -112.5:
        return "남서 (성장↓ + 디스인플레)"
    if -112.5 <= angle < -67.5:
        return "남 (디스인플레)"
    if -67.5 <= angle < -22.5:
        return "남동 (성장↑ + 디스인플레)"
    return "—"


def detect_boundary_proximity(growth: float, inflation: float,
                                threshold: float = 0.3) -> dict:
    """
    분면 경계 임박 감지 (좌표 절댓값이 임계 이하).

    Returns:
        {
            "near": bool,
            "axis": "growth" | "inflation" | "both" | None,
            "message": str,
        }
    """
    if growth is None or inflation is None:
        return {"near": False, "axis": None, "message": "데이터 부족"}

    near_g = abs(growth) < threshold
    near_i = abs(inflation) < threshold

    if not near_g and not near_i:
        return {"near": False, "axis": None,
                "message": f"분면 중심 안정 (G={growth:+.2f}, I={inflation:+.2f})"}

    if near_g and near_i:
        return {"near": True, "axis": "both",
                "message": f"⚠️ 분면 교차점 임박 (G={growth:+.2f}, I={inflation:+.2f})"}

    if near_g:
        direction = "북↔남" if inflation > 0 else "남↔북"
        return {"near": True, "axis": "growth",
                "message": f"⚠️ 성장축 경계 임박 (G={growth:+.2f}) — 분면 전환 가능"}

    return {"near": True, "axis": "inflation",
            "message": f"⚠️ 인플레축 경계 임박 (I={inflation:+.2f}) — 분면 전환 가능"}


def get_trajectory(weeks: int = 12) -> list[dict]:
    """
    최근 weeks 주의 4분면 좌표 시계열을 일별로 반환.

    Returns:
        [{"date", "growth_score", "inflation_score", "quadrant",
          "vix_weather", "vol_strength", "credit_state"}, ...]
        시간 오름차순 (오래된 → 최신)
    """
    from database import load_period_snapshots
    today = date.today()
    start = (today - timedelta(weeks=weeks)).isoformat()
    return load_period_snapshots(start_date=start, end_date=today.isoformat())


# ──────────────────────────────────────────────────────────────────────
# Phase 8-⑥ — 일별 스냅샷 자동 생성 (collect_all 통합용)
# ──────────────────────────────────────────────────────────────────────

def ensure_first_of_month_snapshot(verbose: bool = True) -> dict:
    """
    매월 1일 period_snapshot이 누락된 경우 회고 생성.
    PC가 1일에 꺼져 있어 정식 BUBBLE_Z 갱신 누락된 케이스 보강.

    Returns:
        {"created": bool, "date": str, "growth": float, ...}
    """
    from database import get_connection, save_period_snapshot

    today = kst_today()
    if today.day == 1:
        return {"created": False, "reason": "today is 1st — generate_daily_snapshot이 처리"}

    first_of_month = today.replace(day=1).isoformat()

    # 이미 1일 row가 있는지 확인
    con = get_connection()
    try:
        row = con.execute(
            "SELECT date FROM period_snapshot WHERE date=?",
            (first_of_month,),
        ).fetchone()
    except Exception:
        row = None
    finally:
        con.close()

    if row:
        return {"created": False, "reason": f"{first_of_month} 이미 존재"}

    # 1일 시점 4분면 좌표 회고 계산
    snap = get_quadrant_snapshot(target_date=first_of_month,
                                  period_label=first_of_month)
    if snap.get("growth") is None or snap.get("inflation") is None:
        return {"created": False, "reason": "데이터 부족 — 회고 좌표 미산출"}

    # 현재 시점 계산기를 과거 1일 관측처럼 저장하지 않는다.
    snap["bubble_layer1"] = None

    if save_period_snapshot(first_of_month, snap):
        if verbose:
            print(f"\n[매월 1일 보강] {first_of_month} period_snapshot 회고 생성 완료")
            bub = snap.get("bubble_layer1") or {}
            bz = bub.get("composite") if isinstance(bub, dict) else None
            print(f"  좌표: ({snap['growth']:+.2f}, {snap['inflation']:+.2f}) "
                  f"→ {snap['quadrant']}"
                  + (f" / bubble_z={bz:+.3f}" if bz is not None else ""))
        return {"created": True, "date": first_of_month,
                "growth": snap["growth"], "inflation": snap["inflation"],
                "quadrant": snap["quadrant"]}
    return {"created": False, "reason": "save 실패"}


def sync_bubble_z_to_market_indicators(verbose: bool = True) -> int:
    """
    (v2026.05.01-Phase10A) period_snapshot.bubble_z 를 market_indicators 에 일괄 동기.
    1회 실행 권장 — 그 이후로는 generate_daily_snapshot 가 자동 동기.

    Returns:
        동기화된 행 수
    """
    from database import get_connection as _gc, save_market_indicator_rows
    con = _gc()
    try:
        rows = con.execute("""
            SELECT p.date, p.bubble_z FROM period_snapshot p
            WHERE p.bubble_z IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM market_indicators m
                WHERE m.date=p.date AND m.keyword='BUBBLE_Z'
            ) ORDER BY p.date ASC
        """).fetchall()
        n = 0
        # 누락 값만 수입한다. 과거 행/출처를 재작성하거나 원천 관측일을 추정하지 않는다.
        valid_rows = [(d, "BUBBLE_Z", finite_or_none(bz)) for d, bz in rows
                      if finite_or_none(bz) is not None]
        n = save_market_indicator_rows(
            valid_rows,
            run_id=f"period_legacy_import_{uuid4().hex}",
            lineage={"BUBBLE_Z": {
                "source": "legacy_period_snapshot",
                "source_series": "period_snapshot.bubble_z",
                "observation_date": None,
                "fetch_status": "degraded",
                "derivation_version": "legacy_cache_import_v1",
                "inputs_json": {"limitation": "original input lineage unavailable"},
            }},
        )
        if verbose:
            print(f"[Phase10A] BUBBLE_Z market_indicators 동기화: {n}건")
        return n
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        if verbose:
            print(f"[Phase10A] 동기화 실패: {e}")
        return 0
    finally:
        con.close()


def generate_daily_snapshot(target_date: Optional[str] = None,
                             verbose: bool = True, *, run_id: str | None = None) -> dict:
    """
    target_date(없으면 오늘) 시점의 4분면 좌표를 계산하여
    period_snapshot 테이블에 UPSERT 저장.

    Phase 8-⑧ 12주 궤적 시각화의 데이터 원천.
    collect_all.py 매일 09:00 KST 실행 시 호출.

    Args:
        target_date : 'YYYY-MM-DD' 또는 None(오늘)
        verbose     : True면 진행 메시지 출력

    Returns:
        {"saved": bool, "date": str, "growth": float, "inflation": float,
         "quadrant": str, "phase_primary": str}
    """
    from database import save_period_snapshot

    today = target_date or kst_today().isoformat()

    if verbose:
        print(f"\n[period_snapshot] {today} 4분면 좌표 자동 스냅샷")

    # latest 좌표 (target_date 이전 가장 최근 데이터 기준)
    snap = get_quadrant_snapshot(target_date=today, period_label=today)

    if snap.get("growth") is None or snap.get("inflation") is None:
        if verbose:
            print(f"  ⚠️ 좌표 미산출 — 성장 {snap['n_growth']}/인플레 {snap['n_inflation']}개")
        return {"saved": False, "date": today, "growth": None,
                "inflation": None, "quadrant": None, "phase_primary": None}

    # (v2026.05.01) 거품 Layer 1 결과 함께 캐시 저장
    try:
        from analyzers.bubble_zscore import judge_bubble_layer1
        snap["bubble_layer1"] = (
            judge_bubble_layer1(include_lineage=True)
            if today == kst_today().isoformat() else None)
    except Exception as _be:
        snap["bubble_layer1"] = None
        if verbose:
            print(f"  ⚠️ 거품 판정 실패: {_be}")

    # (v2026.05.01-Phase10A) BUBBLE_Z 를 market_indicators 동기 저장
    # 일관된 시계열 조회 가능 (다른 keyword 와 동일 인터페이스)
    try:
        bub = snap.get("bubble_layer1") or {}
        # N2-b: 이 INSERT 는 save_period_snapshot 보다 먼저 실행 → 발행측 차단(N2-a)이
        # 못 막는 상류 누수. 비유한 bz 는 동기 저장 생략(market_indicators 오염 차단).
        bz = finite_or_none(bub.get("composite")) if isinstance(bub, dict) else None
        if bz is not None:
            from database import save_market_indicator_rows
            save_market_indicator_rows(
                [(today, "BUBBLE_Z", bz)],
                run_id=run_id or f"period_snapshot_{uuid4().hex}",
                lineage={"BUBBLE_Z": bub.get("lineage") or {
                    "source": "derived_bubble_layer1",
                    "source_series": "analyzers.bubble_zscore.judge_bubble_layer1",
                    # Conservative compatibility for a result without a trace.
                    "observation_date": None,
                    "fetch_status": "degraded",
                    "derivation_version": f"bubble_layer1_stage_{bub.get('stage', 'unknown')}_v1",
                    "inputs_json": {
                        "components": bub.get("components") or [],
                        "n_used": bub.get("n_used"),
                        "limitation": "input observation dates not emitted by calculator",
                    },
                }},
            )
    except Exception as _bzs:
        if verbose:
            print(f"  ⚠️ BUBBLE_Z market_indicators 동기화 실패: {_bzs}")
        raise

    ok = save_period_snapshot(today, snap)
    if verbose and ok:
        bub = snap.get("bubble_layer1") or {}
        bubble_z = bub.get("composite") if isinstance(bub, dict) else None
        bubble_tier = bub.get("tier") if isinstance(bub, dict) else None
        bz_str = (f" / 거품 {bubble_tier} Z={bubble_z:+.3f}"
                  if bubble_z is not None else "")
        print(f"  ✅ 저장: ({snap['growth']:+.2f}, {snap['inflation']:+.2f}) "
              f"→ {snap['quadrant']} / {snap['phase_primary']}{bz_str}")
    elif verbose:
        print(f"  ❌ 저장 실패")

    return {
        "saved":         ok,
        "date":          today,
        "growth":        snap["growth"],
        "inflation":     snap["inflation"],
        "quadrant":      snap["quadrant"],
        "phase_primary": snap["phase_primary"],
        "bubble_lineage_status": (bub.get("lineage") or {}).get("fetch_status", "degraded"),
        "bubble_lineage_issues": (bub.get("lineage_summary") or {}).get("issues") or [],
    }


# ──────────────────────────────────────────────────────────────────────
# 단독 실행 테스트 (스모크)
# ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    today = date.today()
    print(f"=== 월간 함수 스모크 (현재 월) ===")
    y, m = today.year, today.month
    ms = get_monthly_summary(y, m, prev_compare=True)
    print(f"  월: {ms['label']} ({ms['first']} ~ {ms['last']})")
    print(f"  ISO 주차: {ms['iso_week_labels']}")
    print(f"  데이터 일수: {ms['n_days_indicators']}")
    print(f"  레짐 일수: {ms['regime']['n_days']}")
    print(f"  격발: {'미확인(조회 오류)' if ms['action_count'] is None else str(ms['action_count']) + '건'}")
    if "delta_indicators" in ms:
        print(f"  delta vs 직전월({ms['prev']['label']}):")
        for kw, d in list(ms["delta_indicators"].items())[:5]:
            print(f"    {kw}: {d['abs']:+.2f}")

    print()
    today = date.today()
    y, w = get_iso_week(today)
    print(f"=== 주간 함수 스모크 ===")
    print(f"오늘 = {today} → ISO {y}-W{w:02d}")
    monday, sunday = get_week_range(y, w)
    print(f"주간 범위: {monday} ~ {sunday}")

    print("\n=== 이번 주 지표 평균 (VIX/HY/SAHM) ===")
    avg = get_weekly_indicator_avg(y, w, ["VIX", "HY_SPREAD", "SAHM_RULE"])
    for kw, d in avg.items():
        print(f"  {kw}: avg={d['avg']:.2f} (n={d['n']}, min={d['min']:.2f}, max={d['max']:.2f})")

    print("\n=== 이번 주 레짐 분포 ===")
    reg = get_weekly_regime_distribution(y, w)
    print(f"  n_days = {reg['n_days']}")
    print(f"  label_freq: {reg['label_freq']}")
    print(f"  VIX avg = {reg['vix_avg']}")

    print("\n=== 8주 VIX 시계열 ===")
    series = get_8week_indicator_series(y, w, ["VIX", "HY_SPREAD"])
    for row in series:
        v = f"{row['VIX']:.2f}" if row['VIX'] is not None else "N/A"
        h = f"{row['HY_SPREAD']:.2f}" if row['HY_SPREAD'] is not None else "N/A"
        print(f"  {row['week']} ({row['monday']}): VIX={v}, HY={h}")

    print("\n=== 통합 주간 요약 ===")
    s = get_weekly_summary(y, w)
    print(f"  주: {s['label']} ({s['monday']} ~ {s['sunday']})")
    print(f"  지표 n_days: {s['n_days_indicators']}")
    print(f"  레짐 n_days: {s['regime']['n_days']}")
    print(f"  격발: {'미확인(조회 오류)' if s['action_count'] is None else str(s['action_count']) + '건'}")
    if "delta_indicators" in s:
        print(f"  delta vs 직전주({s['prev']['label']}):")
        for kw, d in s["delta_indicators"].items():
            print(f"    {kw}: {d['abs']:+.2f} ({d['pct']:+.1f}%)")
