# ══════════════════════════════════════════════════════════════════════
# backtest_secular_bear.py — P24: S9 세속 약세장 리플레이 (2000~2002)
#
# 질문: "딥바이-컷로스 왕복 분쇄기" 가설 — §22 백테(2004~)와 시나리오 리플레이
# (2020/2022)가 못 본 다년 약세장에서 현행 룰 스택(§2-D 사다리 + 기어 변속 +
# §2-E 컷로스 + §4-A 모래시계 + 재격발)이 어떻게 움직이는가.
#
# ⚠️ 정직성 (설계 §2 — PHASE24_SECULAR_BEAR_REPLAY_DESIGN.md):
#   - 임계 하드코딩 금지 — 전부 config import (코드=SSOT §47)
#   - **룰 서브셋 근사**다: MOVE/SKEW/VIX3M/Indeed 미가용(2000~02 데이터 부재)
#     → §4-1/2/3·Layer 0 ③④ 미발동 가정 (낙관 편향 — 캡션 의무)
#   - 방어자산 뭉치 = VUSTX 프록시 (결재 — 관리선물 프록시 배제,
#     위기 알파 수확 크기는 참고치)
#   - 딥바이 매도 사다리는 STAGE_SELL 근사 (자산별 수익률 순 타깃 미재현)
#   - point-in-time: 종가 판정 → 익일 집행 없음(당일 종가 집행 근사)
#
# 사용 (사령관 PC — yfinance + FRED 키 필요):
#   python -X utf8 backtest_secular_bear.py                # S9 기본
#   python -X utf8 backtest_secular_bear.py --grid         # 최후탄창 6변형×3구간
# 하니스 로직 자체는 hermetic 테스트: tests/test_secular_bear.py
# ══════════════════════════════════════════════════════════════════════

import sys
from dataclasses import dataclass, field

import config


WINDOWS = {
    "S9_dotcom": ("2000-01-01", "2003-06-30"),
    "S1_covid":  ("2019-06-01", "2021-06-30"),
    "S2_2022":   ("2021-06-01", "2023-06-30"),
}

# ── P24-⑤ 탄창 재심사 라운드 — 아웃오브샘플 검증 구간 (결재 2026-07-04) ──
# S9/S1/S2 는 "경로 MDD 편익" 가설 형성에 사용됨(in-sample) → 재심사는
# 미사용 구간에서만. 기준(§12)은 OOS 실행 **전** 사전 결재 — 사후 이동 금지.
WINDOWS_OOS = {
    "O1_gfc":    ("2007-06-01", "2009-12-31"),   # 금융위기 -50%
    "O2_euro11": ("2011-01-01", "2012-06-30"),   # 유럽 재정위기 -16%
    "O3_1516":   ("2015-05-01", "2016-12-31"),   # 위안화/유가 쇼크
    "O4_2018":   ("2018-01-01", "2019-12-31"),   # Q4 급락 -23% + V자
}

# 사전 결재 채택 기준 (경로 MDD 축 — 2026-07-04 확정, OOS 실행 전):
#   1. OOS 4구간 R30 경로 MDD 개선 평균 ≥ +0.5%p
#   2. OOS 어느 구간도 최종 자산 비용 > 1.0%p 금지
#   3. OOS 어느 구간도 경로 MDD 악화 > 0.2%p 금지
#   → 3개 모두 충족 시에만 채택 검토(사령관 결재), 아니면 종결.
MDD_ROUND_CRITERIA = {"avg_mdd_gain_pp": 0.5, "max_final_cost_pp": 1.0,
                      "max_mdd_worsen_pp": 0.2}

# 최후 탄창 격자 (결재 2026-07-04 — 3×2, 세 구간 의무 병기)
RESERVE_GRID = [0.0, 0.2, 0.3]
RELEASE_GRID = ["sma200_weekly", "sma60_120_both"]

# 딥바이 매도 사다리 근사 (포트 대비 %p — §2-D 1/2/3단계 실탄 확보)
STAGE_SELL = {1: 0.10, 2: 0.15, 3: 0.15}

MONTHLY_CONTRIB = 1_000.0     # 월 정액 (비율 결과라 상수 취급)


@dataclass
class SimParams:
    """전 임계 config 파생 — 하드코딩 금지 계약의 실체."""
    mdd_l1: float = config.MDD_LEVELS["level1"]
    mdd_l2: float = config.MDD_LEVELS["level2"]
    mdd_l3: float = config.MDD_LEVELS["level3"]
    vix_caution: float = config.VIX_WEATHER["caution"]
    vix_gear_max: float = 30.0            # §2-D 본대 격발 VIX<30 (방법론 본문)
    vix_crush: float = config.VIX_CRUSH_THRESHOLD
    settle_days: int = config.QQQ_CONSEC_REQUIRED
    green_sahm: float = config.MACRO_LIGHT_RULES["green"]["sahm_max"]
    green_hy: float = config.MACRO_LIGHT_RULES["green"]["hy_max"]
    red_sahm: float = config.MACRO_LIGHT_RULES["red"]["sahm_min"]
    red_hy: float = config.MACRO_LIGHT_RULES["red"]["hy_min"]
    cut_t1: float = config.CUTLOSS_THRESHOLDS["peacetime"]["tier1"]
    cut_t2: float = config.CUTLOSS_THRESHOLDS["peacetime"]["tier2"]
    cut_floor: float = config.CUTLOSS_THRESHOLDS["peacetime"]["no_cut_below"]
    hg_mdd: float = config.HOURGLASS["trigger"]["mdd_min"]
    hg_days: int = config.HOURGLASS["trigger"]["sma200_months"] * 21
    hg_override: float = config.HOURGLASS["emergency_release_mdd"]
    refire_vix: float = config.REFIRING_RULE["second_trigger"]["vix_max"]
    qld_target: float = 0.20              # config PORTFOLIO_TICKERS QLD weight
    qld_er: float = 0.0095                # QLD 총보수 (합성 드래그)
    borrow_spread: float = 0.006          # 차입 스프레드 (민감도 스윕 대상)
    reserve_frac: float = 0.0             # 최후 탄창 변형
    reserve_release: str = "sma200_weekly"


@dataclass
class SimResult:
    variant: str
    final_total: float = 0.0
    static_total: float = 0.0             # B1 정적 대조군
    path_mdd: float = 0.0
    round_trips: int = 0                  # 투하→컷로스 왕복
    deployments: int = 0
    cutloss_events: int = 0
    hourglass_days: int = 0
    override_fired: bool = False
    sgov_min_after_deploy: float = 1e18
    events: list = field(default_factory=list)


def _sma(px: list, i: int, n: int) -> float | None:
    if i + 1 < n:
        return None
    return sum(px[i - n + 1:i + 1]) / n


def simulate(dates: list[str], qqq: list[float], vix: list[float],
             hy: list[float], sahm: list[float], ffr: list[float],
             spy: list[float] | None = None, rut: list[float] | None = None,
             dfn: list[float] | None = None,
             params: SimParams | None = None) -> SimResult:
    """룰 서브셋 상태기계 — 일별 종가. 전 배열 같은 길이(영업일 정렬).

    dfn: 방어자산 프록시(VUSTX). None 이면 무수익 가정(더 보수적).
    """
    p = params or SimParams()
    n = len(dates)
    res = SimResult(variant=f"R{p.reserve_frac:.0%}/{p.reserve_release}")

    # ── 포트폴리오 (USD) ──
    qld_v, qqq_v, dfn_v, sgov = 20.0, 0.0, 80.0, 0.0     # 초기 100
    st_qld, st_dfn = 20.0, 80.0                          # B1 정적 대조군
    reserve = 0.0                                        # 최후 탄창 격리분

    peak = qqq[0]
    stage_fired = {1: False, 2: False, 3: False}
    gear = "standby"          # standby/scout/main1/done
    settle = 0
    below200 = 0
    hourglass = False
    hg_overridden = False
    cut1_armed, cut2_armed = True, True
    deployed_once = False
    last_deploy_i = None
    firings = 0

    ev = res.events.append
    path_peak, path_mdd = 0.0, 0.0

    for i in range(n):
        px = qqq[i]
        peak = max(peak, px)
        # 52주 근사: 전고점 롤링 252일
        w_start = max(0, i - 251)
        peak252 = max(qqq[w_start:i + 1])
        mdd = px / peak252 - 1.0

        r_q = qqq[i] / qqq[i - 1] - 1.0 if i else 0.0
        drag = (p.qld_er + ffr[i] / 100.0 + p.borrow_spread) / 252.0 if i else 0.0
        r_qld = 2.0 * r_q - drag
        r_d = ((dfn[i] / dfn[i - 1] - 1.0) if (dfn and i) else 0.0)

        # 평가액 전진
        qld_v *= (1 + r_qld)
        qqq_v *= (1 + r_q)
        dfn_v *= (1 + r_d)
        st_qld *= (1 + r_qld)
        st_dfn *= (1 + r_d)

        sma20 = _sma(qqq, i, 20)
        sma60 = _sma(qqq, i, 60)
        sma120 = _sma(qqq, i, 120)
        sma200 = _sma(qqq, i, 200)

        below200 = below200 + 1 if (sma200 and px < sma200) else 0

        # ── 신호등 (샴+HY — Layer 0 미가용 낙관 가정) ──
        if sahm[i] >= p.red_sahm or hy[i] >= p.red_hy:
            light = "red"
        elif sahm[i] < p.green_sahm and hy[i] < p.green_hy:
            light = "green"
        else:
            light = "yellow"

        # ── 모래시계 + -30% 오버라이드 ──
        # 오버라이드 후에는 200일선 회복(새 사이클)까지 재발동 금지 —
        # 플래핑(ON→OVERRIDE→ON 무한 반복) 방지, §4-A Step 1 '해제 선언' 의도.
        if (not hourglass and not hg_overridden
                and mdd <= p.hg_mdd and below200 >= p.hg_days):
            hourglass = True
            ev((dates[i], "HOURGLASS_ON", round(mdd, 3)))
        if hourglass:
            res.hourglass_days += 1
            if mdd <= p.hg_override:
                hourglass = False
                hg_overridden = True
                res.override_fired = True
                ev((dates[i], "HG_OVERRIDE_-30", round(mdd, 3)))
        if sma200 and px > sma200:
            if hourglass:
                ev((dates[i], "HOURGLASS_OFF", round(mdd, 3)))
            hourglass = False
            hg_overridden = False          # 200일선 회복 = 새 사이클 재장전

        # ── 딥바이 매도 사다리 (실탄 확보 — DEF 뭉치에서) ──
        for lvl, thr in ((1, p.mdd_l1), (2, p.mdd_l2), (3, p.mdd_l3)):
            if mdd <= thr and not stage_fired[lvl]:
                stage_fired[lvl] = True
                total = qld_v + qqq_v + dfn_v + sgov + reserve
                amt = min(dfn_v, total * STAGE_SELL[lvl])
                dfn_v -= amt
                sgov += amt
                gear = "standby"          # 새 단계 = 기어 재장전
                settle = 0
                ev((dates[i], f"STAGE{lvl}_SELL", round(amt, 1)))
                # 최후 탄창 격리 — 실탄 확보 시점에만 (해제 후 재격리 금지,
                # "SGOV 통합 풀의 최종 R%" — 지속 재격리 플래핑 방지)
                if p.reserve_frac > 0:
                    want = (sgov + reserve) * p.reserve_frac
                    move = max(0.0, min(sgov, want - reserve))
                    sgov -= move
                    reserve += move

        deep_active = stage_fired[1] and mdd <= p.mdd_l1 * 0.5   # 해제 근사

        # 탄창 해제 조건
        if reserve > 0:
            if p.reserve_release == "sma200_weekly":
                release = sma200 is not None and px > sma200 and i % 5 == 4
            else:
                release = (sma60 and sma120 and px > sma60 and px > sma120)
            if release:
                sgov += reserve
                ev((dates[i], "RESERVE_RELEASE", round(reserve, 1)))
                reserve = 0.0

        # ── 2단 기어 변속 (매수 — 모래시계 중 금지) ──
        buys_allowed = deep_active and not hourglass and sgov > 0.01
        vix_ok = vix[i] < (p.refire_vix if firings >= 1 else p.vix_gear_max)
        crush = vix[i] <= p.vix_crush

        if sma20 and px > sma20:
            settle += 1
        else:
            settle = 0

        if buys_allowed:
            if gear == "standby" and light == "green":
                amt = sgov * 0.4
                sgov -= amt
                qqq_v += amt
                gear = "scout"
                ev((dates[i], "SCOUT_40", round(amt, 1)))
            # 재격발(2회차+)은 60일선 돌파 요구 (REFIRING_RULE — §22-B)
            if firings >= 1:
                refire_gate = bool(sma60 and px > sma60)
            else:
                refire_gate = settle >= p.settle_days or crush
            if gear in ("standby", "scout") and refire_gate and vix_ok:
                amt = sgov * 0.5
                sgov -= amt
                if light == "green":
                    qld_v += amt + qqq_v      # QQQ→QLD 스위칭 포함
                    qqq_v = 0.0
                else:
                    qqq_v += amt
                gear = "main1"
                res.deployments += 1
                deployed_once = True
                last_deploy_i = i
                firings += 1
                ev((dates[i], "MAIN1", round(amt, 1)))
            elif gear == "main1" and sma60 and px > sma60 and vix_ok:
                amt = sgov
                sgov = 0.0
                qld_v += amt + qqq_v
                qqq_v = 0.0
                gear = "done"
                res.deployments += 1
                last_deploy_i = i
                ev((dates[i], "MAIN2", round(amt, 1)))

        # ── §2-E 컷로스 (QQQ 이평선 → QLD 상한) ──
        total = qld_v + qqq_v + dfn_v + sgov + reserve
        qld_w = qld_v / total if total else 0.0
        if sma60 and px < sma60:
            if cut1_armed and qld_w > p.cut_floor and qld_w > p.cut_t1:
                cut = qld_v - total * p.cut_t1
                qld_v -= cut
                sgov += cut
                cut1_armed = False
                res.cutloss_events += 1
                if last_deploy_i is not None and i > last_deploy_i:
                    res.round_trips += 1
                gear = "standby"       # 재격발은 60일선+VIX (firings≥1 경로)
                ev((dates[i], "CUTLOSS_T1", round(cut, 1)))
        else:
            cut1_armed = True
        if sma120 and px < sma120:
            if cut2_armed and qld_w > p.cut_floor and qld_w > p.cut_t2:
                cut = qld_v - total * p.cut_t2
                if cut > 0:
                    qld_v -= cut
                    sgov += cut
                    res.cutloss_events += 1
                    if last_deploy_i is not None and i > last_deploy_i:
                        res.round_trips += 1
                    ev((dates[i], "CUTLOSS_T2", round(cut, 1)))
                cut2_armed = False
        else:
            cut2_armed = True

        # ── 월초 적립 ──
        if i and dates[i][:7] != dates[i - 1][:7]:
            if vix[i] >= p.vix_caution or hourglass or deep_active:
                sgov += MONTHLY_CONTRIB / 1000.0 * 1.0   # 정규화 단위
            else:
                qld_v += MONTHLY_CONTRIB / 1000.0 * p.qld_target
                dfn_v += MONTHLY_CONTRIB / 1000.0 * (1 - p.qld_target)
            st_qld += MONTHLY_CONTRIB / 1000.0 * p.qld_target
            st_dfn += MONTHLY_CONTRIB / 1000.0 * (1 - p.qld_target)

        # ── B1 정적 대조군 밴드 (QLD 15~40%) ──
        st_tot = st_qld + st_dfn
        if st_tot and not (0.15 <= st_qld / st_tot <= 0.40):
            st_qld = st_tot * p.qld_target
            st_dfn = st_tot * (1 - p.qld_target)

        if deployed_once:
            res.sgov_min_after_deploy = min(res.sgov_min_after_deploy, sgov)
        total = qld_v + qqq_v + dfn_v + sgov + reserve
        path_peak = max(path_peak, total)
        if path_peak:
            path_mdd = min(path_mdd, total / path_peak - 1.0)

    res.final_total = round(qld_v + qqq_v + dfn_v + sgov + reserve, 2)
    res.static_total = round(st_qld + st_dfn, 2)
    res.path_mdd = round(path_mdd, 4)
    return res


# ──────────────────────────────────────────────────────────────────────
# 라이브 러너 (사령관 PC — 네트워크)
# ──────────────────────────────────────────────────────────────────────

def _yf_close(ticker: str, start: str, end: str, retries: int = 2):
    """단일 티커 종가 시리즈 — 재시도 + tz 정규화. 실패 시 None (호출부 진단).

    yfinance 레이트리밋이 빈 DataFrame 으로 조용히 나타나는 사건(M1 전례)을
    소스별로 격리 — '어느 티커가 죽었는지' 를 반드시 말하게 한다.
    """
    import time
    import yfinance as yf
    last_err = "빈 응답"
    for attempt in range(retries + 1):
        try:
            h = yf.Ticker(ticker).history(start=start, end=end,
                                          auto_adjust=True)
            if h is not None and len(h) > 0:
                # 행은 있는데 Close 전부 NaN 인 유령 응답 방어 (레이트리밋 변종)
                s = h["Close"].dropna()
                if len(s) > 0:
                    s = s.copy()
                    s.index = s.index.tz_localize(None).normalize()
                    return s
                last_err = f"{len(h)}행 전부 Close NaN"
        except Exception as e:
            last_err = repr(e)[:120]
        if attempt < retries:
            time.sleep(5 * (attempt + 1))     # 레이트리밋 백오프
    print(f"  ⚠️ {ticker}: yfinance {retries + 1}회 실패 ({last_err})")
    return None


def _fetch(window: tuple[str, str]):
    """yfinance + FRED 정렬 입력 (QQQ 영업일 기준 ffill).

    필수: QQQ/^VIX + FRED 3종 — 실패 시 원인 명시 RuntimeError.
    선택: SPY/^RUT/VUSTX — 실패해도 진행 (VUSTX 미가용이면 방어뭉치
    무수익 보수 가정으로 강등, 캡션 출력).
    """
    import pandas as pd
    from database import get_fred_key
    from fredapi import Fred

    start, end = window
    required = ("QQQ", "^VIX")
    optional = ("SPY", "^RUT", "VUSTX")
    px, missing = {}, []
    for tk in required + optional:
        s = _yf_close(tk, start, end)
        if s is None:
            missing.append(tk)
        else:
            px[tk] = s
    fatal = [t for t in required if t in missing]
    if fatal:
        raise RuntimeError(
            f"필수 시세 실패: {fatal} — yfinance 레이트리밋 가능성 큼. "
            f"몇 분 후 재시도 (수집 09/15시와 겹치면 회피)")

    fred = Fred(api_key=get_fred_key())

    def _fred(sid: str):
        ser = fred.get_series(sid, observation_start=start)
        if ser is None or len(ser.dropna()) == 0:
            raise RuntimeError(f"FRED {sid} 빈 응답 — API 키/네트워크 확인")
        ser = ser.dropna()
        ser.index = pd.to_datetime(ser.index).normalize()
        return ser

    fr = {sid: _fred(sid)
          for sid in ("BAMLH0A0HYM2", "SAHMREALTIME", "FEDFUNDS")}

    # ── HY 이력 축소 대응 (2026-07 적발: ICE BofA 시리즈가 FRED 에서
    #    최근 ~3년만 제공 — observation_start 무시가 아니라 이력 자체 부재).
    #    윈도 미커버 시 BAA10Y(무디스 Baa−10Y, 1986~ 일별)를 중첩 구간
    #    선형 회귀로 보정한 프록시 사용. ⚠️ 보정은 최근 관계를 과거에 적용
    #    하는 근사 — point-in-time 아님, 캡션 의무. ──
    hy = fr["BAMLH0A0HYM2"]
    if hy.index.min() > pd.Timestamp(start) + pd.Timedelta(days=45):
        import numpy as np
        baa = _fred("BAA10Y")
        ov = pd.concat([hy.rename("hy"), baa.rename("baa")], axis=1).dropna()
        if len(ov) < 100:
            raise RuntimeError(
                f"HY 이력 {hy.index.min().date()}~ 뿐 + BAA10Y 중첩 "
                f"{len(ov)}일 (<100) — 보정 불가")
        b, a = np.polyfit(ov["baa"], ov["hy"], 1)
        r = float(ov["hy"].corr(ov["baa"]))
        fr["BAMLH0A0HYM2"] = (a + b * baa).clip(lower=0.0)
        print(f"  ⚠️ HY 프록시: BAMLH0A0HYM2 이력 {hy.index.min().date()}~ 만 "
              f"제공 → BAA10Y 선형 보정 (중첩 {len(ov)}일, r={r:.2f}, "
              f"HY≈{a:.2f}+{b:.2f}×BAA10Y) — 신호등 판정 근사")

    # 소스별 가시성 — 병합 실패 시 어느 소스가 범인인지 즉시 판별
    for tk, s in px.items():
        print(f"    {tk:14s}: {len(s):5d}행 "
              f"{s.index[0].date()} ~ {s.index[-1].date()}")
    for sid, s in fr.items():
        print(f"    {sid:14s}: {len(s):5d}행 "
              f"{s.index[0].date()} ~ {s.index[-1].date()}")

    idx = px["QQQ"].index
    df = pd.DataFrame({"qqq": px["QQQ"]})
    df["vix"] = px["^VIX"].reindex(idx, method="ffill")
    for col, tk in (("spy", "SPY"), ("rut", "^RUT"), ("dfn", "VUSTX")):
        if tk in px:
            df[col] = px[tk].reindex(idx, method="ffill")
    for col, sid in (("hy", "BAMLH0A0HYM2"), ("sahm", "SAHMREALTIME"),
                     ("ffr", "FEDFUNDS")):
        df[col] = fr[sid].reindex(idx, method="ffill")

    core = ["qqq", "vix", "hy", "sahm", "ffr"]
    n_raw = len(df)
    nonnull = {c: int(df[c].notna().sum()) for c in df.columns}   # dropna 전!
    df[core] = df[core].ffill()
    df = df.dropna(subset=core)
    if len(df) < 250:
        raise RuntimeError(
            f"정렬 후 {len(df)}행 (원시 {n_raw}행, <250 — SMA 형성 불가). "
            f"컬럼별 유효값: {nonnull} — 유효 0/극소인 컬럼이 범인 "
            f"(위 소스별 행수·기간과 대조)")
    if missing:
        print(f"  ⚠️ 선택 소스 미가용(계속 진행): {missing}"
              + (" — 방어뭉치 무수익 보수 가정" if "VUSTX" in missing else ""))
    dates = [d.strftime("%Y-%m-%d") for d in df.index]
    return dates, df


def run_window(name: str, grid: bool) -> list[SimResult]:
    return run_window_named(WINDOWS[name], grid)


def run_mdd_round() -> int:
    """P24-⑤ 탄창 재심사 — OOS 4구간 × 6변형, 경로 MDD 축 기준 자동 대조."""
    print("═" * 70)
    print("  P24-⑤ 탄창 재심사 (경로 MDD 축 — OOS 전용, 기준 사전 결재)")
    print(f"  기준: 평균 MDD 개선 ≥ +{MDD_ROUND_CRITERIA['avg_mdd_gain_pp']}%p / "
          f"최종 비용 ≤ {MDD_ROUND_CRITERIA['max_final_cost_pp']}%p / "
          f"MDD 악화 ≤ {MDD_ROUND_CRITERIA['max_mdd_worsen_pp']}%p")
    print("═" * 70)
    # 변형별 OOS 집계: {variant: [(win, d_final_pp, d_mdd_pp)]}
    agg: dict = {}
    for name, win in WINDOWS_OOS.items():
        print(f"\n── {name} {win} " + "─" * 30)
        try:
            results = run_window_named(win, grid=True)
        except Exception as e:
            print(f"  ❌ 실패: {e}")
            return 1
        base = next(r for r in results if r.variant.startswith("R0%"))
        for r in results:
            d_final = round(r.final_total - base.final_total, 2)
            d_mdd = round((r.path_mdd - base.path_mdd) * 100, 2)  # +면 MDD 개선
            print(f"  [{r.variant}] 최종 {r.final_total:,.1f} "
                  f"(Δ{d_final:+.1f}) | 경로MDD {r.path_mdd:.1%} "
                  f"(Δ{d_mdd:+.2f}%p) | 왕복 {r.round_trips}")
            if not r.variant.startswith("R0%"):
                agg.setdefault(r.variant, []).append((name, d_final, d_mdd))

    print("\n" + "═" * 70)
    print("  기준 대조 (변형별 — OOS 4구간)")
    c = MDD_ROUND_CRITERIA
    any_pass = False
    for variant, rows in agg.items():
        avg_gain = sum(d for _, _, d in rows) / len(rows)
        worst_cost = min(df for _, df, _ in rows)          # 음수 = 비용
        worst_worsen = min(d for _, _, d in rows)          # 음수 = MDD 악화
        ok1 = avg_gain >= c["avg_mdd_gain_pp"]
        ok2 = worst_cost >= -c["max_final_cost_pp"]
        ok3 = worst_worsen >= -c["max_mdd_worsen_pp"]
        verdict = "✅ 채택 검토 (사령관 결재)" if (ok1 and ok2 and ok3) \
            else "❌ 미충족 → 종결"
        any_pass = any_pass or (ok1 and ok2 and ok3)
        print(f"  [{variant}] MDD개선 평균 {avg_gain:+.2f}%p"
              f"({'✅' if ok1 else '❌'}) | 최악 최종비용 {worst_cost:+.2f}%p"
              f"({'✅' if ok2 else '❌'}) | 최악 MDD악화 {worst_worsen:+.2f}%p"
              f"({'✅' if ok3 else '❌'}) → {verdict}")
    if not any_pass:
        print("  → 전 변형 미충족: 탄창 룰 최종 기각 (경로 MDD 축 포함, 정보성 박제)")
    return 0


def run_window_named(win: tuple[str, str], grid: bool) -> list[SimResult]:
    """윈도 튜플 직접 실행 (run_window 의 이름 비의존 버전)."""
    dates, df = _fetch(win)
    print(f"  데이터: {len(dates)}영업일 ({dates[0]} ~ {dates[-1]})")
    dfn = None
    if "dfn" in df.columns and not df["dfn"].isna().any():
        dfn = list(df["dfn"])
    combos = ([(r, m) for r in RESERVE_GRID for m in RELEASE_GRID]
              if grid else [(0.0, "sma200_weekly")])
    out = []
    for r, m in combos:
        p = SimParams(reserve_frac=r, reserve_release=m)
        out.append(simulate(dates, list(df["qqq"]), list(df["vix"]),
                            list(df["hy"]), list(df["sahm"]), list(df["ffr"]),
                            dfn=dfn, params=p))
    return out


def main() -> int:
    if "--mdd-round" in sys.argv:
        return run_mdd_round()
    grid = "--grid" in sys.argv
    print("═" * 70)
    print("  P24 — S9 세속 약세장 리플레이 (룰 서브셋 근사 — 캡션 필독)")
    print("  ⚠️ MOVE/SKEW/Layer0③④ 미가용 → §4-1/2/3 미발동 낙관 가정")
    print("  ⚠️ 딥바이 매도 = STAGE_SELL 근사 / 방어뭉치 = VUSTX 프록시")
    print("═" * 70)
    for name in (WINDOWS if grid else ["S9_dotcom"]):
        print(f"\n── {name} {WINDOWS[name]} " + "─" * 30)
        try:
            for res in run_window(name, grid):
                ratio = (res.final_total / res.static_total * 100
                         if res.static_total else 0)
                print(f"  [{res.variant}] 최종 {res.final_total:,.1f} "
                      f"(정적 대비 {ratio:.0f}%) | 경로MDD {res.path_mdd:.1%} "
                      f"| 왕복 {res.round_trips} | 투하 {res.deployments} "
                      f"| 컷로스 {res.cutloss_events} "
                      f"| 모래시계 {res.hourglass_days}일"
                      f"{' | -30%오버라이드' if res.override_fired else ''}")
        except Exception as e:
            print(f"  ❌ 데이터 로드/실행 실패: {e} — FRED 키/네트워크 확인")
            return 1
    print("\n채택 기준 (결재 2026-07-04 — 사후 이동 금지):")
    print("  1. S9 현행(R0%): 왕복 ≥3 AND 최종 < 정적 70%")
    print("  2. 최적 변형: S9 개선 ≥ +10%p")
    print("  3. 동일 변형 S1+S2 기회비용 합 ≤ 3%p")
    return 0


if __name__ == "__main__":
    sys.exit(main())
