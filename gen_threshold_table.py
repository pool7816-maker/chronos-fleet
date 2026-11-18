# ══════════════════════════════════════════════════════════════════════
# gen_threshold_table.py — P25-Q5 임계표 자동 생성 (코드=SSOT 의 문서 반영)
#
# config.py 의 룰/임계 상수를 markdown 표로 docs/THRESHOLDS.md 에 생성한다.
# §47류 "문서-코드 수동 정합" 작업의 영구 종결 장치 — 인수인계 §2 본문에는
# 표를 직접 넣지 않고(이력 보존 원칙) 이 파일을 참조한다.
#
# 사용법:
#   python -X utf8 gen_threshold_table.py          # docs/THRESHOLDS.md 생성
#   python -X utf8 gen_threshold_table.py --stdout # 화면 출력만
#
# ⚠️ 출력은 결정적(타임스탬프 없음) — 같은 config 이면 같은 파일.
#    health_check 는 실제 생성 결과와 문서 내용을 비교해 표류를 경고한다.
# ══════════════════════════════════════════════════════════════════════

import os
import sys

import config


_PRODUCTION_VERSION = str(config.LIVE_STRATEGY_POLICY["policy_version"])
_DESTINATION_VERSION = str(config.ADAPTIVE_GROWTH_POLICY["policy_version"])
_ARCHIVED_VERSION = str(config.LEGACY_STRATEGY_POLICY["policy_version"])


# 생성 대상 레지스트리 — (섹션 제목, config 상수명, 한줄 설명)
# ⚠️ config 에 *_THRESHOLDS / *_RULES 등 룰 상수를 신설하면 여기에도 등록해야
#    한다 — tests/test_threshold_table.py 커버리지 가드가 누락을 적발한다.
REGISTRY = [
    ("§2-D MDD 딥바이 단계",            "MDD_LEVELS",
     "QQQ 52주 MDD 격발 사다리"),
    ("§3-A VIX 기상도",                 "VIX_WEATHER",
     "순항/경계/주의/태풍 (Layer 0 교차 판정)"),
    ("Annex D Layer 0 조기경보",        "LAYER0_THRESHOLDS",
     "ICSA/NFCI/VIX텀/Indeed — 2개 이상 활성"),
    ("Annex D Layer 1 확정판정",        "LAYER1_THRESHOLDS",
     "샴룰/HY/MOVE/QQQ_SMA120 — 2개 이상 Red"),
    ("§2-D Crisis Type 분류",           "CRISIS_TYPE_THRESHOLDS",
     "Type 1/2/3 판별 임계"),
    ("§2-E QLD 컷로스",                 "QLD_CUTLOSS",
     "평시 30/20 · 경계 25/15 (Layer 0 연동)"),
    ("컷로스 모드 임계",                 "CUTLOSS_THRESHOLDS",
     "peacetime/guarded 상한"),
    ("§4-1 MOVE 밴드 (RSSB 관리)",      "MOVE_THRESHOLDS",
     "105/115 — Layer 1 의 130과 독립"),
    ("샴룰 밴드",                        "SAHM_THRESHOLDS", ""),
    ("HY 스프레드 밴드",                 "HY_THRESHOLDS", ""),
    ("신호등 판정 (샴+HY)",              "MACRO_LIGHT_RULES",
     "Green/Yellow/Yellow심화/Red"),
    ("§4-2 SKEW Divergence",            "SKEW_DIVERGENCE",
     "SKEW≥150 + VIX<20, 3일 안착"),
    ("§4-3 VIX+MOVE Joint Defense",     "VIX_MOVE_JOINT",
     "VIX>30 + MOVE>115, 60일 파킹"),
    ("§2-B SKEW 감속",                  "SKEW_BRAKE",
     "155 감속 / 144 복귀 (적응형 재보정 §39)"),
    ("역 VIX 트리거",                    "REVERSE_VIX",
     "VIX>40 단독 or VIX>35+PC_EQUITY MA5"),
    ("극단 공포 합류",                   "EXTREME_FEAR",
     "F&G + Bull-Bear + VIX 동시"),
    ("패닉 해소 격발",                   "PANIC_RELEASE",
     "선행 패닉 전제 Bullish Re-entry"),
    ("위기 알파 골든 시그널",             "GOLDEN_SIGNAL",
     "VIX<26 + MDD<-10% + Type1·2"),
    ("재격발 규칙",                      "REFIRING_RULE", ""),
    ("§3-B 휩소 방지 필터",              "WHIPSAW_FILTER", ""),
    ("§4-A 모래시계",                    "HOURGLASS",
     "200일선 6개월 + MDD -20%"),
    ("인플레 특수 기동 (6-a/6-b)",       "INFLATION_SPECIAL",
     "KMLM/GDE 17→20% 확장"),
    ("§2-H 팩터 순환",                   "FACTOR_ROTATION",
     "AVUV↔QUAL (HY 4.5/4.0 + 모멘텀)"),
    ("준 숏 SEMI 신호",                  "SEMI_SIGNALS", ""),
    ("§2-A 적립 분배",                   "ACCUMULATION_SPLIT",
     "70/30 승자 보급"),
    ("스마트 적립 (관찰)",               "SMART_ACCUMULATION",
     "변동성 역가중 미리보기 — mode=momentum 고정"),
    ("§2-F 상시 TLH",                    "TLH_CONFIG", ""),
    ("§2-C#5 연말 TLH",                  "YEAR_END_TLH", ""),
    ("§2-D 위기 알파 모니터링",           "CRISIS_ALPHA", ""),
    ("시스템 스트레스 (22-A 정보성)",     "SYSTEMIC_STRESS_THRESHOLDS", ""),
    ("노동 악화 복합 (22-B 정보성)",      "LABOR_DETERIORATION", ""),
    ("기어 상태",                        "GEAR_STATES",
     "standby/scout/main (사이클 시효 GEAR_CYCLE_GRACE_DAYS)"),
    ("8-Phase 거시 임계",                "MACRO_THRESHOLDS", ""),
    ("심리 지표 임계",                    "SENTIMENT_THRESHOLDS", ""),
    ("실질 위험노출 계수 (19-②)",        "EXPOSURE_FACTORS",
     "실질β/듀레이션 — 정보성 카드"),
    ("데이터 신뢰도 게이트 (19-①)",      "DATA_QUALITY",
     "ok/degraded/hold_new_buys/blocked · QQQ 가격은 완료 XNYS 세션, 나머지는 평일 경과"),
    ("상관 판정 기준",                    "CORR_RULES", ""),
    ("비히클 건전성 (P25-Q3)",           "VEHICLE_MONITOR",
     "AUM/거래대금 월 1회 감시"),
    ("반사실 그림자 원장 (P23)",          "SHADOW_LEDGER",
     "B0/B1 그림자 + 귀속 지평 — 관찰 전용"),
    ("룰 계보 (P23)",                    "RULE_TAXONOMY",
     "rule_attribution.rule_id 단일 공급원"),
    ("집행 원장 (P29-K1)",               "EXECUTION_LEDGER",
     "지시↔trades 대조 — 매칭 윈도/추상 티커 (정보성)"),
    ("상관 판정 그룹 (P29-K2)",           "CORR_GROUP",
     "CORR_RULES 밴드 적용 그룹 — equity_core 는 판정 제외"),
    ("인플레 분열 캡션 (P29-K3)",         "INFLATION_SPLIT",
     "실현/기대 서브 점수 괴리 표시 전용 — 축 v2 불변"),
    ("평시 탄약 하한 (P29-K4)",           "AMMO_FLOOR",
     "정보성 캡션 — 전시/기어 진행 중 침묵"),
    ("집행 가능성 게이트 (Phase 35)",      "EXECUTION_FEASIBILITY",
     "데이터·보유·자금 출처 확인 — 관찰 전용, 자동 주문 없음"),
    ("포트폴리오 위험헌법 (Phase 35)",      "PORTFOLIO_RISK_POLICY",
     "None은 사령관 미결값 — 코드가 임의 보충하지 않음"),
    ("룰 재심사 관문 (Phase 35)",           "RULE_REVIEW_POLICY",
     "90관측+측정 5건 전 유지·강등·폐기 심사 금지"),
    (f"{_DESTINATION_VERSION} 생산 정책", "ADAPTIVE_GROWTH_POLICY",
     "현재 생산 판단 권위 — 승인형 전환 실운용, 자동 주문 권한 없음"),
    ("adaptive 실행 엔진 잠금 (Phase 49)",  "ADAPTIVE_RUNTIME_POLICY",
     "생산 판단 ON, canonical 승인형 계산 ON, 자동 주문 OFF, legacy 폴백 금지"),
    ("전략 수치 수용 관문 (Phase 78)", "STRATEGY_ACCEPTANCE_POLICY",
     "UNSET은 M1 비차단·FULLY_LIVE 차단, 코드가 임의 수치 보충 금지"),
    ("CASH 원장 단일 현금 권위 (Phase 80)", "CASH_RECONCILIATION_POLICY",
     "과거 브로커 참조는 감사용, 유효한 원장 USD가 사용 가능·포트폴리오 현금 권위"),
    ("비히클 생존 예외 (Phase 35)",         "VEHICLE_SURVIVAL_POLICY",
     "역할 생존·티커 교체 허용, 승인형·자동 교체 금지"),
    ("영구 코어 교체 관문 (Phase 60)",       "CORE_REPLACEMENT_POLICY",
     "역할 슬롯 보존·후보 증거·그림자·비용·사용자 승인, 자동 교체 금지"),
    ("단계별 코어 구조 개정 후보",            "CORE_TRANSITION_POLICY",
     "달력과 독립된 검토 진행률과 최종 밴드. 생산 판단과 주문 권한이 없는 설계안"),
    ("채권-주식 동행성 (Phase 61 연구 그림자)", "BOND_COMOVEMENT_POLICY",
     "90관측 beta·완료분기 3년 평활·듀레이션 스트레스, 주문 권한 없음"),
    ("거래량 확인 (PHASE30-T2)",          "VOLUME_CONFIRM",
     "QQQ robust z 정보성 — 격발 승격은 백테 관문 후"),
    ("위기 유형 CNC (PHASE31)",           "CRISIS_NATURE",
     "장기채 헤지 환경 — 정보성, 카드는 중복성 실측 후"),
    ("8-Phase 레짐 타깃 (LAYER2)",       "REGIME_PHASES",
     "정보성 — 반기 리뷰 (§22-D)"),
]

# 스칼라 단독 상수 (표 하단 한 줄씩)
SCALARS = [
    "QQQ_SMA_PERIOD", "QQQ_CONSEC_REQUIRED", "VIX_CRUSH_THRESHOLD",
    "GEAR_CYCLE_GRACE_DAYS", "PRICE_STALE_MAX_BDAYS", "DB_SYNC_GRACE_MIN",
    "TAX_RATE", "TAX_DEDUCTION", "DIVIDEND_TAX_LIMIT_KRW",
    # 달력 상수 (연 1회 수동 갱신 — health_check 가 소진/신선도 감시)
    "MACRO_EVENTS_FOMC", "MACRO_EVENT_CPI_DAY", "US_MARKET_HOLIDAYS",
]


def _fmt(v) -> str:
    """값 → 셀 문자열. 리스트/튜플은 압축 repr, set 은 정렬(결정성)."""
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, (set, frozenset)):
        return "`" + repr(sorted(v)) + "`"
    if isinstance(v, (list, tuple)):
        return "`" + repr(v) + "`"
    return str(v)


def _flatten(d: dict, prefix: str = "") -> list[tuple[str, str]]:
    """중첩 dict → (점 경로, 값) 행. 결정적 순서(삽입 순서 유지)."""
    rows = []
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            rows.extend(_flatten(v, key + "."))
        else:
            rows.append((key, _fmt(v)))
    return rows


def build_markdown() -> str:
    out = [
        "# 크로노스 함대 — 유효 임계값 표 (자동 생성)",
        "",
        "> ⚠️ **이 파일은 `gen_threshold_table.py` 가 config.py 에서 생성한다 — "
        "직접 수정 금지.**",
        "> 코드(config.py)가 단일 진실원천(§47). 인수인계서 §2 본문과 다르면 "
        "이 표가 맞다.",
        "> 적응형 지표(SKEW/TNX/UMCSENT 등 BUFFER 계열)는 런타임 롤링 3년 "
        "분위수가 기본 임계를 덮어쓴다 (§39 — 여기 값은 base).",
        f"> **권한 범위:** 현재 생산 판단과 목표 구조는 `{_PRODUCTION_VERSION}`다. "
        f"`PORTFOLIO_TICKERS`는 보관된 `{_ARCHIVED_VERSION}` 역사 replay 표이며 "
        "현재 주문 권한이 없다. 어느 숫자도 정책 권한·DecisionPacket·canonical "
        "plan·사용자 승인 없이 정수 주문으로 해석하지 않는다.",
        "",
    ]
    for title, name, desc in REGISTRY:
        val = getattr(config, name, None)
        out.append(f"## {title} — `{name}`")
        if desc:
            out.append(f"*{desc}*")
        out.append("")
        if not isinstance(val, dict):
            out.append(f"⚠️ config 에 `{name}` dict 없음 — 레지스트리 정리 필요")
            out.append("")
            continue
        out.append("| 키 | 값 |")
        out.append("|---|---|")
        for k, v in _flatten(val):
            out.append(f"| {k} | {v} |")
        out.append("")

    # ── 특수 표 ① 자산별 밴드·특수 캡 (PORTFOLIO_TICKERS 코어 — list 라 별도 렌더) ──
    # v2026.07.12: QLD '각 상황별 상한' 질문(AI 참모)이 임계표 공백 적발 —
    # 평시 max(Let Run 상한)·모래시계 캡·인플레 특수 캡·생존선을 표로 박제.
    out.append(
        "## 보관된 구전략 자산별 밴드·특수 캡 — `PORTFOLIO_TICKERS` "
        f"(`{_ARCHIVED_VERSION}`)"
    )
    out.append("*역사 replay·회귀 감사 전용이며 현재 생산·주문 권한 없음. weight=과거 목표 / min·max=과거 평시 밴드 / survival=§0 절대 생존선 / "
               "특수 캡(모래시계·인플레)은 해당 룰 활성 시 max 를 대체*")
    out.append("")
    out.append("| 티커 | 목표 | min | max | 모래시계 max | 인플레 6-a | 인플레 6-b | 생존선 |")
    out.append("|---|---|---|---|---|---|---|---|")
    for t in config.PORTFOLIO_TICKERS:
        if not t.get("weight"):
            continue

        def _pct(key, _t=t):
            v = _t.get(key)
            return f"{v * 100:.0f}%" if isinstance(v, (int, float)) else "—"

        out.append(f"| {t['ticker']} | {_pct('weight')} | {_pct('min')} | "
                   f"{_pct('max')} | {_pct('max_hourglass')} | "
                   f"{_pct('max_inflation_pre')} | {_pct('max_inflation_full')} | "
                   f"{_pct('survival')} |")
    out.append("")

    # ── 특수 표 ② §2-E 거품 Z → QLD 상한 (SSOT = analyzers/bubble_zscore) ──
    try:
        from analyzers.bubble_zscore import ZSCORE_TIERS_B
        out.append("## §2-E 거품 Z → QLD 상한 — `ZSCORE_TIERS_B` (정식 단계 B)")
        out.append("*매월 1일 정식 Z 값이 QLD 실효 상한을 결정 (일별 변동 미적용 — 옵션 D). "
                   "실효 상한 = min(평시 max, 거품 캡, 모래시계 캡, 컷로스 to_pct, §4-3 축소)*")
        out.append("")
        out.append("| Composite Z (미만) | 단계 | QLD 상한 |")
        out.append("|---|---|---|")
        for thr, tier, qmax, _emoji in ZSCORE_TIERS_B:
            thr_s = "∞" if thr == float("inf") else f"{thr:g}"
            out.append(f"| {thr_s} | {tier} | {qmax * 100:.0f}% |")
        out.append("")
    except Exception as e:
        out.append(f"⚠️ 거품 Z 티어 로드 실패: {e}")
        out.append("")

    out.append("## 스칼라 상수")
    out.append("")
    out.append("| 상수 | 값 |")
    out.append("|---|---|")
    for name in SCALARS:
        out.append(f"| {name} | {_fmt(getattr(config, name, '⚠️ 없음'))} |")
    out.append("")
    return "\n".join(out)


def main() -> int:
    md = build_markdown()
    if "--stdout" in sys.argv:
        print(md)
        return 0
    repo = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(repo, "docs", "THRESHOLDS.md")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    print(f"[gen_threshold_table] 생성 완료: {path} "
          f"({len(REGISTRY)}표 + 스칼라 {len(SCALARS)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
