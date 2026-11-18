# ══════════════════════════════════════════════════════════════════════
# 크로노스 함대 — 전체 설정 파일 (config.py)
#
# 이 파일 하나에서 시스템 전체 설정을 관리합니다.
# 새 지표 추가, BM 변경, 판정 기준 수정은 모두 여기서만 하면 됩니다.
#
# 변경 이력:
#   2026-04-03  [add] CORR_RULES / CORR_GROUP / PORTFOLIO_TICKERS 확정
#   2026-04-07  [add] v4.1 — 누락 항목 전부 추가
#               VIX_WEATHER / MOVE_THRESHOLDS / SAHM_THRESHOLDS
#               HY_THRESHOLDS / MACRO_LIGHT_RULES / QLD_CUTLOSS
#               REVERSE_VIX / SKEW_BRAKE / EXTREME_FEAR
#               REFIRING_RULE / SEMI_SIGNALS / FACTOR_ROTATION
#               HOURGLASS / GEAR_STATES / MACRO_THRESHOLDS
#               SENTIMENT_THRESHOLDS / REGIME_PHASES
#               MDD_LEVELS에 level_alert(-15%) 추가
#               FRED_INDICATORS에 신규 지표 8개 추가
# ══════════════════════════════════════════════════════════════════════

# ──────────────────────────────────────────────
# 시간대 설정
# ──────────────────────────────────────────────

from indicator_registry import existing_wage_config, legacy_manual_config

TIMEZONE = "Asia/Seoul"

# ──────────────────────────────────────────────
# 수집 백업 정책 (G-2a)
# ──────────────────────────────────────────────
# 백업 폴더 '쓰기' 실패 시 수집을 중단할지 여부.
#   False(기본): 폴더 쓰기 실패는 경고만 하고 수집 계속(백업이 데이터 수집을 막지 않음)
#   True       : 백업 폴더 쓰기 실패도 수집 중단
# ⚠️ DB 읽기/PRAGMA integrity_check 실패는 이 플래그와 무관하게 **항상 즉시 중단**
#    (손상 DB 위에 새 데이터를 쌓지 않는다).
BACKUP_FAILURE_ABORT = False

# 가격 신선도(E-2): 권위 스냅샷 발행 시 가격의 실제 종가일(price_asof)이 기준일 대비
# 이 영업일수를 넘으면 stale → 해당 종목 partial(미국 ETF 1일 지연 + 주말 여유 = 2).
# (오탐 확인 시 거래소 공휴일 캘린더 추가)
PRICE_STALE_MAX_BDAYS = 2

# DB 기록자 스탬프(P25-Q1): 수집(스케줄러 권위 쓰기) 종료 시 <DB>.writer.json 에
# 호스트를 남기고, health_check 가 "다른 PC가 이 분수 이내에 기록" 상태를 [WARN]
# (구글 드라이브 동기화 지연 중 양쪽 실행 → 파일 포크 조기 적발. 결재 2026-07-04).
DB_SYNC_GRACE_MIN = 30

# Phase 31-B: 운영 DB 단일 기록자 + 수집 lease.
# 환경변수 CHRONOS_WRITER_HOST로 계획된 PC 전환만 허용한다.
DEFAULT_WRITER_HOST = "DESKTOP-M39QKF4"
COLLECT_LEASE_TTL_SEC = 12 * 60

# 세금 추정 over_sell 허용오차(T1): 소수점 주식·반올림 잔량은 무시(ROUNDING_GAP),
# 임계 초과만 실질 초과매도(MATERIAL_OVER_SELL → 불확실 처리).
TAX_OVERSELL_ABS_QTY = 0.01      # 절대 수량(주)
TAX_OVERSELL_REL_QTY = 0.001     # 매도수량 대비 비율
TAX_OVERSELL_KRW     = 1000      # 초과분 원화 평가

# ──────────────────────────────────────────────
# FRED 자동 수집 지표
# keyword  : DB 저장 키 (영문, 공백 없이)
# series   : FRED 시리즈 ID
# limit    : 최근 몇 개 가져올지 (후행 지표는 5로 설정)
# label_kr : 한국어 이름 (화면 표시용)
# ──────────────────────────────────────────────

FRED_INDICATORS = [
    # ── 기존 지표 ─────────────────────────────
    {"keyword": "HY_SPREAD", "series": "BAMLH0A0HYM2",  "limit": 1, "label_kr": "하이일드 스프레드"},
    {"keyword": "IG_SPREAD", "series": "BAMLC0A0CM",    "limit": 1, "label_kr": "IG 스프레드"},
    {"keyword": "STLFSI4",   "series": "STLFSI4",        "limit": 1, "label_kr": "금융스트레스지수"},
    {"keyword": "SAHM_RULE", "series": "SAHMREALTIME",   "limit": 5, "label_kr": "샴 룰"},
    {"keyword": "T10Y2Y",    "series": "T10Y2Y",         "limit": 5, "label_kr": "장단기 금리차"},
    {"keyword": "T10YIE",    "series": "T10YIE",         "limit": 1, "label_kr": "기대인플레이션(10Y BEI)"},
    {"keyword": "UMCSENT",   "series": "UMCSENT",        "limit": 1, "label_kr": "소비자심리"},
    # ── v4.1 신규 1순위 ────────────────────────
    # v2026.05.22 Phase 12: ICSA limit 5 → 60 (52주 최저 비교 + 4주 MA 격발 룰)
    {"keyword": "ICSA",      "series": "ICSA",           "limit": 60, "label_kr": "주간 실업급여 청구"},
    {"keyword": "DFII10",    "series": "DFII10",         "limit": 1, "label_kr": "실질금리(10Y TIPS)"},
    {"keyword": "T5YIE",     "series": "T5YIE",          "limit": 1, "label_kr": "기대인플레이션(5Y BEI)"},
    {"keyword": "PPIACO",    "series": "PPIACO",         "limit": 1, "label_kr": "PPI (전체)"},
    {"keyword": "PCE", "series": "PCEPI", "limit": 1, "label_kr": "PCE 물가지수"},
    # ── v4.1 신규 2순위 ────────────────────────
    # ❌ TEDRATE 수집 중단 (v2026.06.13) — health_check 전 시리즈 신선도가 적발:
    #    최종 관측 2022-01-21 (LIBOR 폐지로 FRED TEDRATE 시리즈 중단, 1604일 전).
    #    격발 룰 미사용(표시 전용) + 금융스트레스(STLFSI4)가 신용 스트레스 대표.
    # {"keyword": "TEDRATE",   "series": "TEDRATE",        "limit": 1, "label_kr": "TED 스프레드"},
    # ❌ USSLIND 수집 중단 (v2026.06.13) — health_check FRED 관측 신선도가 적발:
    #    최종 관측 2020-02-01 (필라델피아 연준 발표 중단). 6년 묵은 값이
    #    성장 점수에 들어가던 것을 INDPRO_YOY 로 교체 (Phase 18-⓪ 설계 경로).
    # {"keyword": "USSLIND",   "series": "USSLIND",        "limit": 1, "label_kr": "미국 경기선행지수(필라델피아 연준)"},
    {"keyword": "M2SL",      "series": "M2SL",           "limit": 1, "label_kr": "M2 통화량"},
    # ── v2026.06.25 Type 2 선행 모니터 2층: 실물 capex 확인 (분기) ──
    # A679RC1Q027SBEA = Private fixed investment in information processing equipment & software
    # (명목·current-dollar). YoY=4분기 lag / QoQ 연율 derived 는 collect_all 에서 계산.
    # ⚠️ 정보성 — 격발 미연결. 실질(chained) 대응 시리즈는 백테 단계에서 확정.
    {"keyword": "CAPEX_INFO_EQUIP_SW", "series": "A679RC1Q027SBEA", "limit": 1, "label_kr": "정보처리 장비+SW 투자(명목·분기)"},
    # ── v4.7 Phase 7① 임금 인플레 (월간) ────────
    # FRBATLWGT3MMAUMHWGO = Atlanta Fed Wage Growth Tracker, 3M MA, Unweighted Median Hourly Wage Growth, Overall
    # 인플레-임금 나선 감지(MANUAL_RADAR_THRESHOLDS["ATLANTA_WAGE"].inflation_spiral=4.5) 자동 판정용
    existing_wage_config(),
    # P28-M4 (2026-07-05): Fed 순유동성 원천 3종 — NET_LIQUIDITY 파생용 (정보성)
    {"keyword": "FED_WALCL", "series": "WALCL", "limit": 1, "label_kr": "Fed 총자산 (백만$)"},
    {"keyword": "FED_TGA", "series": "WTREGEN", "limit": 1, "label_kr": "재무부 TGA (백만$)"},
    {"keyword": "FED_RRP", "series": "RRPONTSYD", "limit": 1, "label_kr": "역레포 RRP (십억$)"},
    # ── v4.7 Phase 7② 제조업 선행 트라이앵글 (월간) ──
    # ISM 공식치는 수동 입력 유지. 본 3종은 ISM 발표 1~2주 전 추세 사전 포착용 (Diffusion Index, 기준 0)
    # NY Fed Empire State: 매월 15일경 발표
    # Philly Fed Mfg:      매월 셋째 목요일 발표
    # CFNAI:               매월 약 25일 발표 (평균 성장 0 기준, -0.7 침체)
    {"keyword": "NY_FED_EMPIRE",  "series": "GACDISA066MSFRBNY",  "limit": 1, "label_kr": "NY Fed Empire State 제조업"},
    {"keyword": "PHILLY_FED_MFG", "series": "GACDFSA066MSFRBPHI", "limit": 1, "label_kr": "Philly Fed 제조업"},
    {"keyword": "CFNAI",          "series": "CFNAI",              "limit": 1, "label_kr": "Chicago Fed 국가활동지수"},
    # ── v2026.05.01 옵션 C 거품 Composite Z-score 원천 (분기 데이터) ──
    # NCBEILQ027S = Nonfinancial Corporate Equities (백만 달러)
    # GDP         = 미국 GDP (10억 달러)
    # Buffett Indicator = NCBEILQ027S / 1000 / GDP (derived, %)
    {"keyword": "NCBEILQ027S", "series": "NCBEILQ027S", "limit": 1, "label_kr": "Nonfin 기업 시가총액"},
    {"keyword": "GDP",         "series": "GDP",         "limit": 1, "label_kr": "미국 GDP"},
    # ── v2026.05.22 Phase 12 — Annex D Layer 0 조기경보 (4지표) ────────
    # ① ICSA: 위에 이미 정의됨 (limit 60 으로 확장)
    # ② NFCILEVERAGE: NFCI Leverage Subindex (Chicago Fed) — 신용/유동성 선행
    #    격발: > 0.0 (3주 연속), 해제: < -0.2 (2주 연속)
    {"keyword": "NFCI_LEVERAGE", "series": "NFCILEVERAGE", "limit": 12, "label_kr": "NFCI Leverage 신용 선행"},
    # ④ IHLIDXUS: Indeed Hiring Lab Job Postings Index — 고용 수요 선행
    #    격발: 전년 동기 대비 -10% 돌파, 해제: -5% 회복
    {"keyword": "INDEED_POSTINGS", "series": "IHLIDXUS", "limit": 60, "label_kr": "Indeed 고용 수요 지수"},
    # ③ VIX 텀스트럭처 (VIX3M/VIX) — Yahoo 에서 별도 수집 (MARKET_TICKERS)
    # ── v2026.06.06 고용/실업 핵심 5종 (월간, 발표일 쇼크 포착용) ──────
    #   기존 보유: ICSA(주간청구)/SAHM(실업률파생)/INDEED(수요)/ATLANTA_WAGE(임금)
    #   신규: NFP·실업률·시간당임금·JOLTS·연속청구 (BLS/JOLTS 발표일 반영)
    #   ※ 수집만 (레짐 판정 미연결) — AI 컨텍스트·대시보드 조회용
    {"keyword": "NONFARM_PAYROLL", "series": "PAYEMS",        "limit": 2, "label_kr": "비농업고용 총계(천명)"},
    {"keyword": "UNRATE",          "series": "UNRATE",        "limit": 2, "label_kr": "실업률(%)"},
    {"keyword": "AVG_HOURLY_EARN", "series": "CES0500000003", "limit": 2, "label_kr": "시간당 평균임금($)"},
    {"keyword": "JOLTS_OPENINGS",  "series": "JTSJOL",        "limit": 2, "label_kr": "JOLTS 구인건수(천건)"},
    {"keyword": "CONT_CLAIMS",     "series": "CCSA",          "limit": 5, "label_kr": "연속 실업급여 청구"},
    # ── Phase 18-① 동행지표 (NH 프레임 동행축 — 수집 + 카드, 레짐 룰 미연결) ──
    # NBER 동행 4종 중 고용은 위 5종이 커버 → 산업생산/실질판매/가동률 3종.
    # BOPGSTB(무역수지)는 동행성 약 + 노이즈 커서 제외 (Phase 18 설계 §1).
    {"keyword": "INDPRO", "series": "INDPRO", "limit": 2, "label_kr": "산업생산지수"},
    {"keyword": "RSAFS",  "series": "RSAFS",  "limit": 2, "label_kr": "소매판매(백만$)"},
    {"keyword": "TCU",    "series": "TCU",    "limit": 2, "label_kr": "설비가동률(%)"},
    # ── Phase 21-① 실현 인플레 (수집 + 카드, 룰 미연결 — 인플레 축 공백 메움) ──
    # 인플레 축이 기대(브레이크이븐)·투입가격뿐 → '지금 CPI 가 몇 %' 부재.
    # CPI/근원CPI 는 지수 → collect_all 5-F 에서 YoY 파생. 절사평균은 이미 YoY.
    {"keyword": "CPI_HEADLINE", "series": "CPIAUCSL",            "limit": 14, "label_kr": "헤드라인 CPI 지수"},
    {"keyword": "CPI_CORE",     "series": "CPILFESL",            "limit": 14, "label_kr": "근원 CPI 지수"},
    {"keyword": "TRIM_CPI_YOY", "series": "TRMMEANCPIM159SFRBCLE", "limit": 14, "label_kr": "Cleveland 절사평균 CPI YoY(%)"},
    # ── Phase 21-② 성장 실시간 (주간/나우캐스트 — 월간 서베이 보완, 룰 미연결) ──
    {"keyword": "WEI",         "series": "WEI",    "limit": 14, "label_kr": "주간 경제활동지수(%)"},
    {"keyword": "GDP_NOWCAST", "series": "STLENI", "limit": 14, "label_kr": "실질 GDP 나우캐스트(%)"},
]

# ──────────────────────────────────────────────
# Yahoo Finance 시장 지표 티커
# ──────────────────────────────────────────────

MARKET_TICKERS = [
    {"keyword": "VIX",     "ticker": "^VIX",     "label_kr": "공포지수"},
    # v2026.05.22 Phase 12 — Annex D Layer 0 ③ VIX 텀스트럭처용
    # 격발: VIX3M / VIX < 1.00 (5거래일 연속 역전)
    {"keyword": "VIX3M",   "ticker": "^VIX3M",   "label_kr": "VIX 3개월 (텀스트럭처)"},
    {"keyword": "VXN",     "ticker": "^VXN",     "label_kr": "나스닥 변동성"},
    {"keyword": "MOVE",    "ticker": "^MOVE",    "label_kr": "국채 변동성"},
    {"keyword": "TNX",     "ticker": "^TNX",     "label_kr": "미국 10년물"},
    {"keyword": "NDX",     "ticker": "^NDX",     "label_kr": "나스닥 100"},
    {"keyword": "INX",     "ticker": "^GSPC",    "label_kr": "S&P 500"},
    {"keyword": "RUT",     "ticker": "^RUT",     "label_kr": "러셀 2000"},
    # v2026.05.27 Phase 13 — Crisis Type Classifier 용
    {"keyword": "IWM",     "ticker": "IWM",      "label_kr": "Russell 2000 ETF (시나리오 판별)"},
    {"keyword": "AGG",     "ticker": "AGG",      "label_kr": "총채권 ETF (시나리오 후속)"},
    {"keyword": "SOXX",    "ticker": "SOXX",     "label_kr": "필라델피아 반도체"},
    {"keyword": "USD/KRW", "ticker": "KRW=X",    "label_kr": "원달러 환율"},
    {"keyword": "DXY",     "ticker": "DX-Y.NYB", "label_kr": "달러 인덱스"},
    {"keyword": "GLD",     "ticker": "GLD",      "label_kr": "금 ETF"},
    {"keyword": "CPER",    "ticker": "CPER",     "label_kr": "구리 ETF"},
    {"keyword": "TLT",     "ticker": "TLT",      "label_kr": "장기채 ETF"},
    {"keyword": "WTI",     "ticker": "CL=F",     "label_kr": "국제유가"},
    {"keyword": "HYG",     "ticker": "HYG",      "label_kr": "하이일드 채권"},
]

# 63일 롤링 상관(vs SPY)에서 제외하는 티커 — corr_63d 는 '방어자산 역할 이탈'
# 탐지용(KMLM/CTA/EDV 등이 SPY와 동조하면 방어 실패). 주식 베타(QQQ/QLD/RSP)는
# SPY와 trivially 고상관이라 무의미, 현금성(SGOV)은 변동성≈0 → 상관 정의 불가,
# SPY 자신은 벤치마크. 대시보드는 이들을 'N/A' 가 아니라 '해당없음'으로 표시.
CORR_BENCHMARK_EXCLUDED = ("QQQ", "SPY", "RSP", "QLD", "SGOV", "CASH")

# ──────────────────────────────────────────────
# 포트폴리오 ETF (v5.0 구성 + 참고용)
# weight : 목표 비중 (0~1). 0이면 모니터링만
# ──────────────────────────────────────────────

PORTFOLIO_TICKERS = [
    # ── v4.8 옵션 B-① 자산별 정적 밴드 + 동적 룰 ────────────────
    # min/max: 평시 정상 밴드 (인수인계 §1 핵심 포트폴리오 표)
    # survival: §0 절대 헌법 #1 절대 생존 5% (RSSB만 10%)
    # max_inflation_pre: §INFLATION_SPECIAL 6-a 사전 경보 (T10YIE>2.5% AND WTI 1M>+15%)
    # max_inflation_full: §INFLATION_SPECIAL 6-b 본 발동 (SPY+TLT 1M↓ AND GLD/KMLM 1M+)
    # max_hourglass: §HOURGLASS 모래시계 활성 시 RSSY 15% / QLD 15%
    # fallback: P25-Q3 폐지·유동성 위기 시 대체 후보 (결재 2026-07-04 —
    #           health_check 비히클 모니터 표시용, 자동 매매 연결 ❌)
    {"ticker": "QLD",  "weight": 0.20, "min": 0.15, "max": 0.40,
     "max_hourglass": 0.15, "survival": 0.05, "label_kr": "나스닥 2x 레버리지"},
    {"ticker": "RSSB", "weight": 0.20, "min": 0.16, "max": 0.25,
     "survival": 0.10, "label_kr": "주식+채권 스태킹",
     "fallback": "NTSX + 채권 보완"},
    {"ticker": "EDV",  "weight": 0.10, "min": 0.07, "max": 0.14,
     "survival": 0.05, "label_kr": "초장기 국채", "fallback": "ZROZ"},
    {"ticker": "RSSY", "weight": 0.10, "min": 0.07, "max": 0.14,
     "max_hourglass": 0.15, "survival": 0.05, "label_kr": "캐리",
     "fallback": "제거 + RSSB 증액"},
    {"ticker": "KMLM", "weight": 0.10, "min": 0.07, "max": 0.14,
     "max_inflation_pre": 0.17, "max_inflation_full": 0.20,
     "survival": 0.05, "label_kr": "추세추종", "fallback": "CTA 일원화"},
    {"ticker": "CTA",  "weight": 0.10, "min": 0.07, "max": 0.14,
     "survival": 0.05, "label_kr": "추세추종+캐리", "fallback": "KMLM 일원화"},
    {"ticker": "GDE",  "weight": 0.10, "min": 0.07, "max": 0.14,
     "max_inflation_pre": 0.17, "max_inflation_full": 0.20,
     "survival": 0.05, "label_kr": "주식+금",
     "fallback": "GLD+SPY 9:9 수동 스태킹"},
    {"ticker": "AVUV", "weight": 0.10, "min": 0.07, "max": 0.14,
     "survival": 0.05, "label_kr": "소형가치주",
     "fallback": "DFSV (2순위 VBR)"},
    # 모니터링 전용 (비중 0)
    {"ticker": "QQQ",  "weight": 0.00, "label_kr": "나스닥 100"},
    {"ticker": "QQQM",  "weight": 0.00, "label_kr": "나스닥 1배수 (QQQ 대체용)"},    
    {"ticker": "SPY",  "weight": 0.00, "label_kr": "S&P500"},
    {"ticker": "RSP",  "weight": 0.00, "label_kr": "동일가중 S&P500"},
    {"ticker": "SGOV", "weight": 0.00, "label_kr": "단기채 (파킹)"},
    # RSST: 2026-05-05 SELL 162주 → CTA 교체 완료. PORTFOLIO_TICKERS에서 제거.
    # 과거 portfolio_etf 누적 데이터는 보존됨. trades에 매도 기록 그대로.
    {"ticker": "QUAL", "weight": 0.00, "label_kr": "대형우량주"},
]

# ──────────────────────────────────────────────
# Phase 68 — adaptive_growth_v2 생산 전환
# ──────────────────────────────────────────────
# PORTFOLIO_TICKERS와 legacy_v5는 역사 replay·비교용으로 보존한다. 현재 판단 권위와
# 밴드의 SSOT는 ADAPTIVE_GROWTH_POLICY다. 정책 생산 권위와 자동 주문 권한은 분리한다.
LEGACY_STRATEGY_POLICY = {
    "policy_version": "legacy_v5",
    "display_name_kr": "기존 전략 v5",
    "mode": "archived_reference",
}

# CASH 거래원장은 포트폴리오 USD 현금과 실제 사용 가능 USD의 단일 권위다.
# 과거 브로커 묶음은 원장 보정 이력과 참고 신선도에만 쓰며 현재 현금을 차단하지
# 않는다. 정확한 주문은 이 원장 재원을 명시 선택한 canonical plan과 사용자 승인을
# 계속 요구한다.
CASH_RECONCILIATION_POLICY = {
    # 과거 브로커 참조를 오래된 참고값으로 표시하는 기준. 실행 차단값이 아니다.
    "carry_forward_max_business_days": 5,
    # 장기간 참조값을 갱신하지 않았음을 알려 주는 비차단 감사 알림.
    "audit_reminder_business_days": 20,
    # 소수주·환율 역산에서 생기는 센트 미만 누적 오차만 허용한다.
    "ledger_tolerance_usd": 0.05,
    # 브로커 입력은 센트 단위 권위값이다. 반 센트 미만만 부동소수점 잡음으로 본다.
    "ledger_adjustment_epsilon_usd": 0.005,
    # 자동 반영은 계속하되 큰 조정은 누락 매매·배당 가능성을 화면에서 경고한다.
    "material_adjustment_usd": 10.0,
}

ADAPTIVE_GROWTH_POLICY = {
    "policy_version": "adaptive_growth_v2",
    "display_name_kr": "크로노스 적응형 성장 전략",
    "long_term_direction_kr": "현재 생산 전략 구조로 승인형 단계 전환",
    # v2.1: 위성은 별도 총량 봉투가 아니라 QQQM과 상태별 성장 버킷을 완전히
    # 공유한다. 정책 이름은 아직 M0인 v2 목적지를 유지하고, 감사용 revision으로
    # 의미 변경을 구분한다.
    "policy_revision": "satellite_bucket_v2.1",
    "mode": "adaptive_transition_live",
    "migration_phase": "M1_POLICY_TRANSITION_LIVE",
    "orders_enabled": False,
    # docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md의 UTF-8/LF 정규화 SHA-256.
    # 문서 확정 뒤 테스트가 실제 해시와 대조한다.
    "source_sha256": "C17E4B01739844B1D4BF45732C7AE3DAE19F6151CFBB2CA058A399758E0237E0",
    "permanent_core": {
        "RSSB": {"target": 0.10, "soft_min": 0.08, "soft_max": 0.12,
                 "hard_floor": 0.07, "hard_cap": 0.14},
        "EDV":  {"target": 0.07, "soft_min": 0.055, "soft_max": 0.085,
                 "hard_floor": 0.05, "hard_cap": 0.10},
        "GDE":  {"target": 0.08, "soft_min": 0.06, "soft_max": 0.10,
                 "hard_floor": 0.05, "hard_cap": 0.12},
        "AVUV": {"target": 0.08, "soft_min": 0.06, "soft_max": 0.10,
                 "hard_floor": 0.05, "hard_cap": 0.12},
        "KMLM": {"target": 0.06, "soft_min": 0.045, "soft_max": 0.075,
                 "hard_floor": 0.04, "hard_cap": 0.09},
        # CTA는 상관구조 검증이 더 필요한 분산 축이다. 목표는 두되 강제 복원
        # 플로어는 두지 않아 전환 중 신규매수를 요구하지 않는다.
        "CTA":  {"target": 0.05, "soft_min": 0.03, "soft_max": 0.07,
                 "hard_floor": 0.00, "hard_cap": 0.08,
                 "research_required": True},
        "RSSY": {"target": 0.06, "soft_min": 0.045, "soft_max": 0.075,
                 "hard_floor": 0.04, "hard_cap": 0.09},
    },
    "growth_by_state": {
        "Green": {
            "QLD": {"target": 0.29, "soft_min": 0.25, "soft_max": 0.31,
                    "hard_floor": 0.20, "hard_cap": 0.33},
            # QQQM 자체 밴드가 아니라 QQQM+위성의 통합 성장 버킷 밴드다.
            "QQQM": {"target": 0.11, "soft_min": 0.08, "soft_max": 0.14,
                     "hard_floor": 0.05, "hard_cap": 0.17,
                     "includes_satellites": True},
            "CASH_EQUIV": {"target": 0.10, "soft_min": 0.08,
                           "soft_max": 0.12},
        },
        "Amber": {
            "QLD": {"target": 0.23, "soft_min": 0.19, "soft_max": 0.25,
                    "hard_floor": 0.15, "hard_cap": 0.28},
            "QQQM": {"target": 0.11, "soft_min": 0.08, "soft_max": 0.14,
                     "hard_floor": 0.05, "hard_cap": 0.16,
                     "includes_satellites": True},
            "CASH_EQUIV": {"target": 0.16, "soft_min": 0.13,
                           "soft_max": 0.19},
        },
        "Orange": {
            "QLD": {"target": 0.15, "soft_min": 0.12, "soft_max": 0.17,
                    "hard_floor": 0.08, "hard_cap": 0.20},
            "QQQM": {"target": 0.07, "soft_min": 0.04, "soft_max": 0.10,
                     "hard_floor": 0.00, "hard_cap": 0.12,
                     "includes_satellites": True},
            "CASH_EQUIV": {"target": 0.28, "soft_min": 0.24,
                           "soft_max": 0.32},
        },
        "Red": {
            "QLD": {"target": 0.10, "soft_min": 0.05, "soft_max": 0.12,
                    "hard_floor": 0.05, "hard_cap": 0.15},
            "QQQM": {"target": 0.05, "soft_min": 0.00, "soft_max": 0.08,
                     "hard_floor": 0.00, "hard_cap": 0.10,
                     "includes_satellites": True},
            # 사전배치 목표이며 딥바이 집행 뒤 유지해야 하는 hard floor가 아니다.
            "CASH_EQUIV": {"target": 0.35, "preposition_only": True},
        },
    },
    "dynamic_caps": {
        "bubble_qld": {
            "정상": 0.33,
            "주의": 0.30,
            "위험": 0.27,
            "거품정점": 0.24,
        },
        "quadrant": {
            "Reflation": {"KMLM": 0.09, "GDE": 0.12},
            "Stagflation": {"KMLM": 0.09, "GDE": 0.12},
            "Deflation": {"EDV": 0.10},
        },
        "inflation_group_cap": 0.19,
    },
    "satellite": {
        "included_in_growth_bucket": True,
        "default_name_cap": 0.02,
        "same_theme_cap": 0.04,
        "new_buys_by_state": {
            "Green": True, "Amber": True, "Orange": True, "Red": False,
        },
    },
    "legacy_sleeve": {
        "QUAL": {"production_target": 0.00, "new_buys": False},
    },
    "tactical_overrides": {
        "cutloss_qld_caps": {"cutloss_1": 0.25, "cutloss_2": 0.15},
        "hourglass_qld_cap": 0.10,
        "vix_move_reduce_fraction": 0.50,
        "inflation_group": ("KMLM", "GDE"),
        "reverse_vix_max_sale_fraction_of_position": 0.15,
        "skew": {"contribution_cash_fraction": 0.50,
                 "block_qld_buys": True, "sma20_tightening": False},
    },
    "cash_equiv": {
        "components": ("SGOV", "USD_CASH", "KRW_CASH"),
        "purpose_subaccounts": False,
        "settlement_is_execution_only": True,
    },
    "accumulation": {
        "Green": {
            "mode": "NORMAL", "restore": 0.70, "momentum": 0.30,
            "cash_equiv": 0.00, "hard_cap_restore_fraction": 1.00,
            "hard_cap_restore_stages": ("hard_floor", "soft_min", "target"),
            "crisis_override": False,
            "criteria_kr": (
                "Layer 0 비활성 + Layer 1 확정 전 — 1점이면 단일 확인 관찰"
            ),
        },
        "Amber": {
            "mode": "NORMAL", "restore": 0.70, "momentum": 0.15,
            "cash_equiv": 0.15, "hard_cap_restore_fraction": 0.50,
            "hard_cap_restore_stages": ("hard_floor", "soft_min"),
            "crisis_override": False,
            "criteria_kr": "Layer 0 활성 + Layer 1 점수 0 — 조기경보",
        },
        "Orange": {"hard_floor_restore_max": 0.30, "momentum": 0.00,
                   "cash_equiv_min": 0.70, "mode": "DEFENSIVE",
                   "hard_cap_restore_fraction": 0.30,
                   "hard_cap_restore_stages": ("hard_floor",),
                   "crisis_override": True,
                   "criteria_kr": "Layer 0 활성 + Layer 1 점수 1 — 경계"},
        "Red": {
            "mode": "RED_PREPOSITION", "restore": 0.00, "momentum": 0.00,
            "cash_equiv": 1.00, "hard_cap_restore_fraction": 0.00,
            "hard_cap_restore_stages": (), "crisis_override": True,
            "criteria_kr": "Layer 1 점수 2 이상 또는 Layer 2 가격 훼손 — 전시",
        },
        "minimum_history_bd": 252,
        "minimum_virtual_months": 12,
    },
    "promotion_gates": {
        "target_band_replay": True,
        "golden_tests": True,
        "minimum_shadow_months": 3,
        "minimum_virtual_decisions": 12,
        "no_lookahead": True,
        "no_major_conflicts": True,
        "commander_approval": True,
    },
}

# 역할 구조 자체를 바꾸는 별도 설계안이다. 단계는 전체 변경분의 진행률이며 달력과 무관하다.
# reviewed_stages는 버전 관리로 검토한 단계의 이력이다. 화면의 가정 선택은 이를 갱신하지 않는다.
CORE_TRANSITION_POLICY = {
    "candidate_version": "adaptive_growth_core_b1_v1",
    "base_policy_version": "adaptive_growth_v2",
    "base_policy_revision": "satellite_bucket_v2.1",
    "authority": "PLANNING_ONLY",
    "orders_enabled": False,
    "stage_percentages": (0, 25, 50, 75, 100),
    "max_step_pct": 25,
    "reviewed_stages": (0,),
    "tech_solo_harvest_ticker": "SCHD",
    "bond_research_targets": {
        "DEFENSE_AVAILABLE": {"RSSB": 0.11, "EDV": 0.09, "KMLM": 0.06},
        "BASE_MIXED": {"RSSB": 0.10, "EDV": 0.07, "KMLM": 0.09},
        "DURATION_STRESS": {"RSSB": 0.09, "EDV": 0.055, "KMLM": 0.115},
        "DEFENSE_IMPAIRED": {"RSSB": 0.08, "EDV": 0.05, "KMLM": 0.13},
    },
    "target_core": {
        **{ticker: ADAPTIVE_GROWTH_POLICY["permanent_core"][ticker].copy()
           for ticker in ("RSSB", "EDV", "AVUV", "RSSY")},
        "KMLM": {"target": 0.09, "soft_min": 0.07, "soft_max": 0.11,
                 "hard_floor": 0.06, "hard_cap": 0.13},
        "SCHD": {"target": 0.10, "soft_min": 0.08, "soft_max": 0.12,
                 "hard_floor": 0.07, "hard_cap": 0.14},
    },
}

# 현재 생산 판단 정책. adaptive_growth_v2의 목표·밴드·전술이 화면과 ASK의 유일한
# 운용 권위다. 다만 orders_enabled=False이므로 정수 수량은 canonical 계산기,
# 최신 데이터·사용 가능 CASH 원장·세금/비용 게이트와 사용자 승인을 별도로 통과해야 한다.
LIVE_STRATEGY_POLICY = {
    "policy_version": ADAPTIVE_GROWTH_POLICY["policy_version"],
    "display_name_kr": ADAPTIVE_GROWTH_POLICY["display_name_kr"],
    "mode": ADAPTIVE_GROWTH_POLICY["mode"],
    "execution_mode": "manual_gated_transition",
    "orders_enabled": False,
}

# 전략 전환 단계의 코드·표시명 정본. 화면마다 M1/M2 이름을 따로 적으면 DB의
# 실제 단계 코드가 바뀌었을 때 라벨만 과거 상태로 남을 수 있으므로 한 곳에서
# 파생한다. aliases는 과거 원장 값을 읽기 위한 표시 호환이며 새 저장값이 아니다.
STRATEGY_MIGRATION_POLICY = {
    "default_phase": "M0_DESIGN_SHADOW",
    "production_transition_phase": "M1_POLICY_TRANSITION_LIVE",
    "fully_live_phase": "FULLY_LIVE",
    "phases": (
        {"code": "M0_DESIGN_SHADOW", "label_kr": "M0 · 그림자 검증"},
        {"code": "M1_TRANSITION_PLAN", "label_kr": "M1 · 재원·수량 전환안 검토"},
        {"code": "M1_POLICY_TRANSITION_LIVE", "label_kr": f"M1 · {ADAPTIVE_GROWTH_POLICY['display_name_kr']} 전환 실운용"},
        {"code": "M2_STRUCTURE_READY", "label_kr": "M2 · 구조 준비 확인"},
        {"code": "M3_MOMENTUM_SHADOW", "label_kr": "M3 · 모멘텀 그림자 검증"},
        {"code": "M4_EXECUTION_READY", "label_kr": "M4 · 집행 준비 확인"},
        {"code": "FULLY_LIVE", "label_kr": "실전 운용"},
    ),
    "aliases": {
        "M1_REVIEW": "M1_TRANSITION_PLAN",
        "M2_STRUCTURE_CONFIRMATION": "M2_STRUCTURE_READY",
    },
}

# FULLY_LIVE 승격의 수치 성공 기준. 아직 사용자가 확정하지 않은 숫자를 코드가
# 대신 만들지 않는다. UNSET은 현재 M1 수동 승인형 생산 판단을 막지 않지만,
# 장기 증거를 해석해 FULLY_LIVE로 승격하는 관문은 명시적으로 닫는다.
STRATEGY_ACCEPTANCE_POLICY = {
    "schema_version": "strategy_acceptance.v1",
    "status": "UNSET",
    "blocks_phase": "FULLY_LIVE",
    "blocks_m1_transition": False,
    "criteria": {
        "minimum_evaluation_years": None,
        "minimum_rolling_windows": None,
        "qqq_relative_cagr_floor_pct_points": None,
        "minimum_mdd_improvement_pct_points": None,
        "maximum_recovery_extension_months": None,
        "maximum_annual_turnover_pct": None,
    },
    "requires_cost_and_tax_sensitivity": True,
    "requires_out_of_sample_evidence": True,
    "requires_commander_approval": True,
}

# Phase 61 — Campbell·Pflueger·Viceira 채권-주식 동행성 연구 오버레이.
# 이 정책은 adaptive_growth_v2의 생산 밴드나 주문 권위를 바꾸지 않는다. 공식
# 재현식으로 채권의 현재 역할을 관찰하고, 별도 승격 전까지 연구용 목표만 제시한다.
BOND_COMOVEMENT_POLICY = {
    "policy_version": "bond_defense_overlay_v1",
    "authority": "RESEARCH_SHADOW",
    "orders_enabled": False,
    "stock_ticker": "SPY",
    "fred_series": {
        "nominal_yield": "DGS10",
        "real_yield": "DFII10",
        "inflation_expectation": "T10YIE",
    },
    "history_period": "5y",
    "history_limit": 1400,
    "duration_years": 10.0,
    "rolling_window_observations": 90,
    "minimum_window_observations": 90,
    "structural_quarters": 12,
    "minimum_structural_quarters": 6,
    # 0 부근의 추정 잡음으로 상태가 뒤집히지 않도록 완충대를 둔다.
    "beta_defensive_max": -0.05,
    "beta_risky_min": 0.05,
    "component_risky_min": 0.02,
    "nowcast_conflict_buffer": 0.05,
    "direct_real_reconciliation_warn": 0.15,
    "duration_stress": {
        "real_yield_change_63d_caution_pp": 0.25,
        "real_yield_change_63d_severe_pp": 0.50,
        "move_caution": 105.0,
        "move_severe": 115.0,
        "tlt_1m_loss_caution_pct": -3.0,
    },
    # RSSB+EDV+GDE+KMLM 합계는 언제나 31%다. AVUV 8%+CTA 5%+RSSY 6%를
    # 더하면 영구 코어 50%가 유지된다. 모두 기존 v2 hard band 안의 연구 목표다.
    "research_targets": {
        "DEFENSE_AVAILABLE": {"RSSB": 0.11, "EDV": 0.09,
                              "GDE": 0.06, "KMLM": 0.05},
        "BASE_MIXED": {"RSSB": 0.10, "EDV": 0.07,
                       "GDE": 0.08, "KMLM": 0.06},
        "DURATION_STRESS": {"RSSB": 0.09, "EDV": 0.055,
                            "GDE": 0.09, "KMLM": 0.075},
        "DEFENSE_IMPAIRED": {"RSSB": 0.08, "EDV": 0.05,
                             "GDE": 0.10, "KMLM": 0.08},
    },
    "promotion": {
        "minimum_shadow_days": 252,
        "requires_incremental_oos_win": True,
        "requires_user_approval": True,
        "automatic_promotion": False,
    },
}

# adaptive_growth_v2 실행 엔진 권한. 그림자 계산은 허용하지만 실제 생산 주문
# 라우팅은 replay·증거·사용자 승격을 마치기 전까지 별도 잠금한다. DB의 phase나
# snapshot 플래그만 바꿔 이 잠금을 우회할 수 없다.
ADAPTIVE_RUNTIME_POLICY = {
    "shadow_engine_enabled": True,
    # 목표·밴드·전술은 생산 판단에 사용한다. 자동 주문 실행은 별도 잠금이다.
    "production_transition_enabled": True,
    "manual_gated_execution_enabled": True,
    "live_execution_enabled": False,
    "planner_version": "adaptive_shadow_v2",
    "legacy_fallback_when_selected": False,
    "factor_rotation_enabled": False,
    "deep_buy": {
        # 최초 교전 탄약을 고정 분모로 삼아 QQQM 40% → QLD 30% → QLD 30%로
        # 나눈다. 실제 수량은 데이터·현금·승인 게이트를 통과해야 한다.
        "scout_ticker": "QQQM",
        "main_ticker": "QLD",
        "scout_fraction": 0.40,
        "main1_fraction_after_sma20": 0.30,
        "main2_fraction_after_sma60": 0.30,
        "level3_immediate_all_in": False,
        # Red의 평시/사전배치 밴드와 교전 뒤 허용 상한은 의도적으로 분리한다.
        "engaged_wartime_caps": {"QLD": 0.32, "QQQM": 0.20},
        "initial_capital_denominator_fixed": True,
    },
    "hard_cap_persistence": {
        "month_end_streak": 2,
        "immediate_excess_pct_points": 2.0,
        "natural_dilution_max_months": 2,
    },
}

# ──────────────────────────────────────────────
# P23: 반사실 그림자 원장 (결재 2026-07-04 — 관찰 전용, 신규 격발 룰 0)
# ──────────────────────────────────────────────
# "룰 없는 크로노스" 그림자 2종을 일별 병행 기록 → 룰 체계 전체의 실측 알파.
# B0_hold: 적립=목표비중 매수, 매도/리밸 없음 (완전 무개입 하한 대조군)
# B1_band: B0 + 밴드(min/max) 이탈 시 목표비중 복귀 (룰 없는 크로노스)
SHADOW_LEDGER = {
    "variants":       ("B0_hold", "B1_band"),
    "flow_delay_bd":  5,    # 현금흐름 미러 지연(영업일) — TLH/리밸 왕복 상쇄 창
    "stale_max_bd":   2,    # 가격 이월 허용 영업일 — 초과 시 그 날 발행 차단(N2 계약)
    "horizons_bd":    (30, 90),   # 룰 귀속 지평 (영업일)
    "episode_gap_bd": 7,    # 같은 룰 무발동 이 영업일 초과 후 재격발 = 새 에피소드
}

# 룰 계보 단일 공급원 — rule_attribution.rule_id 는 여기 키만 허용.
# 분류는 analyzers/shadow_portfolio.classify_rule_id (action_items 사후 태깅 —
# regime.py 무손상). WATCH 류는 Δw 없이 발동 횟수만 집계.
RULE_TAXONOMY = {
    "QLD_CUTLOSS_1":  "§2-E 컷로스 1차 (QQQ 60일선 붕괴)",
    "QLD_CUTLOSS_2":  "§2-E 컷로스 2차 (QQQ 120일선 붕괴)",
    "QLD_HARD_CAP":   "§2-E QLD 실효 상한 복귀 (거품 Z/모래시계/컷로스 min)",
    "REVERSE_VIX":    "역 VIX 오버슈팅 수확",
    "SEMI_SIGNAL":    "준 숏 SEMI 신호 (§22-C)",
    "SKEW_BRAKE":     "§2-B SKEW 감속",
    "MOVE_OVERRIDE":  "§4-1 MOVE 밴드 (RSSB 관리)",
    "HOURGLASS":      "§4-A 모래시계 (발동·해제 포함)",
    "FACTOR_ROT":     "§2-H 팩터 순환 AVUV↔QUAL",
    "DEEPBUY_SELL":   "§2-D 타깃 매도 (위기 알파 수확)",
    "GEAR_SCOUT":     "§2-D 선발대 (매도금 40% QQQ)",
    "GEAR_MAIN1":     "§2-D 본대 1차 격발",
    "GEAR_MAIN2":     "§2-D 본대 2차 격발",
    "BAND_REBALANCE": "§2-C #2 평시 밴드 복귀 (§4순위)",
    "VIX_STORM":      "§3-A VIX 태풍 신규 매수 중지 (정보성)",
}

# ──────────────────────────────────────────────
# P29-K1: 집행 원장 (결재 2026-07-09 — 정보성, 신규 격발 룰 0)
# ──────────────────────────────────────────────
# rule_attribution.executed 예비 컬럼(P23)의 후속 배선. BUY/SELL 에피소드를
# trades 와 대조해 이행 여부를 기록하고, 미이행을 overdue(신호 지속)/
# lapsed(신호 소멸까지 미집행 — 박제)로 분류. 자동 매매 연결 ❌.
# 코요리 Q2 리뷰 '집행 격차'(RSSB 3개월 미집행) 이식 — PHASE29 §K1.
EXECUTION_LEDGER = {
    "match_window_bd": 5,     # 지시 발행 후 이행 인정 영업일 (US 휴장 제외)
    "banner_max":      3,     # 대시보드 빨간 배너 최대 표기 건수
    # 추상 티커 → 실물 매칭 (reason 에 실물 티커가 없는 지시):
    #   리스트 = 그룹 중 아무 티커나 방향 일치 매매 시 이행 인정
    #   "CORE" = PORTFOLIO_TICKERS weight>0 전체
    "abstract_tickers": {
        "방어자산":   ["EDV", "KMLM", "CTA", "GDE"],
        "수익권자산": "CORE",
    },
}

# ──────────────────────────────────────────────
# Phase 35: 집행 가능성·포트폴리오 위험예산 (관찰 전용)
# ──────────────────────────────────────────────
# BUY/SELL 신호의 방향 판단과 "실제로 주문 가능한가"를 분리한다.
# 데이터·보유 스냅샷·자금 출처가 모두 확인되기 전에는 준비 버튼을 열지 않는다.
# 신규 매매 룰이나 자동 주문이 아니며, 계산 결과는 action_items 의 보조 메타데이터다.
EXECUTION_FEASIBILITY = {
    "block_all_levels": ("blocked",),
    "block_buy_levels": ("hold_new_buys",),
    "cash_epsilon_usd": 1.0,
    "automatic_paired_sell": False,
    "automatic_new_deposit": False,
}

# Phase 36: ASK 가상주문·월 적립 계산 가정.
# 수수료/환전 스프레드는 증권사별로 달라 임의 확정하지 않는다. configured=False면
# 계산은 정수 수량까지 제공하되 REVIEW_REQUIRED_COSTS(추정)로 남긴다.
ORDER_PLANNER = {
    "fractional_shares": False,
    "commission_bps": 0.0,
    "minimum_commission_usd": 0.0,
    "fx_spread_bps": 0.0,
    "costs_configured": False,
    "context_ttl_minutes": 15,
    "max_portfolio_age_trading_sessions": 1,
    "max_price_age_trading_sessions": 1,
}

# 사령관의 손실 감내도·원화 생활부채를 코드가 추측하지 않도록 미결값은 None으로
# 둔다. 값이 채워져도 최소 90관측·룰별 측정 5건 전에는 표시만 하며 매매 미연결.
PORTFOLIO_RISK_POLICY = {
    "observation_only": True,
    "max_equity_beta": None,
    "max_gross_exposure": None,
    "max_portfolio_mdd_pct": None,
    "max_nasdaq_equivalent_pct": None,
    "min_krw_emergency_months": None,
    "annual_net_contribution_krw": None,
    "annual_withdrawal_krw": None,
}

RULE_REVIEW_POLICY = {
    "min_shadow_observations": 90,
    "min_measured_episodes": 5,
    "automatic_rule_retirement": False,
}

# §0 생존선은 역할 노출을 보존하는 계약이지 실패한 ETF 티커를 영구 보유하는
# 계약이 아니다. 비히클 FAIL이면 해당 티커 0%와 승인형 대체를 허용하되 자동
# 교체는 금지한다.
VEHICLE_SURVIVAL_POLICY = {
    "preserve_role_not_ticker": True,
    "vehicle_fail_allows_ticker_zero": True,
    "replacement_requires_approval": True,
    "automatic_replacement": False,
}

# Phase 60 — 영구 코어 역할 슬롯의 ETF 교체 거버넌스.
# 이 값은 연구·승인 관문이며 실제 주문이나 자동 교체를 만들지 않는다.
CORE_REPLACEMENT_POLICY = {
    "authority": "RESEARCH_ONLY",
    "automatic_replacement": False,
    "role_slots": {
        "global_equity_treasury_stack": "RSSB",
        "long_treasury_convexity": "EDV",
        "us_equity_gold_stack": "GDE",
        "us_small_value": "AVUV",
        "trend_following_primary": "KMLM",
        "trend_diversifier_secondary": "CTA",
        "equity_futures_carry": "RSSY",
    },
    "review_cadence": {
        "vehicle_health": "monthly",
        "role_fidelity": "quarterly",
        "candidate_universe": "annual",
        "structural_event": "immediate",
    },
    "review_triggers": {
        "use_vehicle_monitor_aum_and_volume": True,
        "role_fail_consecutive_quarters": 2,
        "expense_ratio_gap_review_bps": 35,
        "structural_event_immediate": True,
        "single_period_underperformance": False,
    },
    "candidate_hard_gates": {
        "us_listed_daily_liquidity": True,
        "role_mandate_match": True,
        "prospectus_and_methodology_review": True,
        "data_lineage_and_adjusted_returns": True,
        "aum_min_musd": 100,
        "dollar_volume_20d_min_musd": 1,
        "live_history_min_days": 504,
        "long_evidence_preferred_days": 756,
        "oos_min_days": 252,
        "independent_role_episodes_min": 5,
        "live_stress_episode_min": 1,
        "tax_cost_liquidity_complete": True,
    },
    "decision_thresholds": {
        "candidate_score_min": 80,
        "score_advantage_min": 10,
        "major_objectives_improved_min": 2,
        "max_cagr_deterioration_pct_points": 0.5,
        "max_mdd_deterioration_pct_points": 1.0,
        "net_annual_advantage_min_bps": 25,
        "switching_cost_payback_max_months": 36,
        "consecutive_quarterly_passes": 2,
    },
    "score_weights": {
        "role_fidelity": 35,
        "portfolio_contribution": 25,
        "vehicle_durability_operations": 20,
        "cost_implementation": 10,
        "evidence_governance": 10,
    },
    "shadow_and_migration": {
        "shadow_min_observations": 126,
        "shadow_min_quarter_ends": 2,
        "max_role_fraction_per_review": 0.25,
        "combined_old_new_weight_uses_role_band": True,
        "new_buys_to_incumbent_freeze_first": True,
        "user_approval_required": True,
        "emergency_role_vacancy_may_hold_cash": True,
        "post_migration_review_days": 63,
    },
}

# ──────────────────────────────────────────────
# P29-K3: 인플레 실현/기대 분열 캡션 (결재 2026-07-09 — 표시 전용)
# ──────────────────────────────────────────────
# 인플레 축 v2(백테 확정 r=+0.85)는 불변 — 서브그룹(-1~+1) 분해 '표시'만.
# |실현 − 기대| ≥ divergence_min 이면 4분면 카드에 '분열 체제' 캡션.
INFLATION_SPLIT = {
    "divergence_min": 0.6,    # -1~+1 서브 점수 스케일 기준
}

# ──────────────────────────────────────────────
# P29-K4: 평시 탄약 하한 캡션 (결재 2026-07-09 — 정보성)
# ──────────────────────────────────────────────
# 코요리 'SGOV 5~7% 상시 버퍼'의 크로노스식 번역 — 격발 룰 아님, 캡션 전용.
# §2-B 통합 풀에 하한 명문은 없음(명문화는 방법론 개정 사항). 딥바이/기어
# 진행 중 탄약 소진은 정상이므로 '평시(MDD 1단계 미발동 + standby)' 한정.
AMMO_FLOOR = {
    "min_pct": 0.05,          # 평시 탄약(SGOV+달러현금) 하한 5%
}

# ──────────────────────────────────────────────
# P28-M3: 주요 이벤트 캘린더 (정보성 — 지시서 위 캡션, 격발 미연결)
# ──────────────────────────────────────────────
# NFP(매월 첫 금요일)·CPI(대략 매월 10~13일)는 규칙 기반 자동 근사.
# FOMC 는 8회/년 수동 기입 (연 1회 갱신 — Fed 홈페이지 일정 확인).
# 반자동 운영: 완전 자동(Fed 사이트 스크래핑)은 취약해 비채택 — 연 1회 기입,
# 소진 임박(잔여 <60일) 시 health_check 가 자동 [WARN] 으로 알림.
# 날짜 = 회의 2일차(현지). 성명 발표는 KST 익일 새벽 3~4시.
MACRO_EVENTS_FOMC = [
    "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09",   # 2026 하반기
]

# R7 (2026-07-08): 미국 증시 휴장일 — 연 1회 갱신 (NYSE 캘린더).
# 영업일 계산(가격 신선도 price_asof 가드)이 휴장 낀 주 오탐하지 않도록.
US_MARKET_HOLIDAYS = {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03",
    "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07",
    "2026-11-26", "2026-12-25",
}
MACRO_EVENT_CPI_DAY = 12   # CPI 발표 근사일 (매월 — ±2일 표시)

# ──────────────────────────────────────────────
# P25-Q3: 비히클(펀드) 건전성 모니터 (결재 2026-07-04)
# ──────────────────────────────────────────────
# 코어 8 중 목표 위기(2000/2008/2020) 실존 이력이 있는 펀드는 QLD/EDV/AVUV 뿐.
# 신생 스태킹 ETF·단일 매니저 펀드의 폐지/유동성 리스크를 월 1회 감시.
# 정보성 — 격발 미연결. WARN/FAIL 은 health_check 출력만.
VEHICLE_MONITOR = {
    "aum_warn_musd":    50,    # AUM $50M 미달 → [WARN]
    "aum_fail_musd":    25,    # AUM $25M 미달 → [FAIL] (폐지 리스크 실질화)
    "volume_warn_musd": 0.5,   # 20일 평균 거래대금 $0.5M/일 미달 → [WARN]
}

# 자산별 SPY 롤링 상관계수 판정 기준
CORR_RULES = {
    "stacking": {
        "normal":    (0.40, 0.85),
        "caution":   (0.85, 0.90),
        "danger_hi": 0.90,
        "danger_lo": 0.40,
    },
    "alternative": {
        "normal_max": 0.20,
        "caution":    (0.20, 0.40),
        "danger_hi":  0.40,
    },
    "regime_dependent": {
        "note": "레짐 판단 필요 — 단순 수치 기준 없음"
    },
}

# P29-K2 (결재 2026-07-09) 판정 그룹 정정:
#   RSSY: alternative → stacking (주식 100%+캐리 스태킹 — 정상 ≤0.20 밴드는
#         상시 오탐. stacking 0.40~0.85 정상이 상품 구조 정합)
#   QLD/AVUV: stacking → equity_core (주식 본대 — 고상관이 정상, 판정 제외)
#   RSST: 제거 (2026-05-05 CTA 교체 완료 — 죽은 티커)
CORR_GROUP = {
    "RSSB": "stacking",
    "GDE":  "stacking",
    "RSSY": "stacking",
    "KMLM": "alternative",
    "CTA":  "alternative",
    "EDV":  "regime_dependent",
    "QLD":  "equity_core",
    "AVUV": "equity_core",
}

# ──────────────────────────────────────────────
# BM (벤치마크) 설정
# ──────────────────────────────────────────────

BENCHMARKS = [
    # ① 가장 보편적 기준선 — 모든 전략의 공통어
    {"name": "SPY_BM",  "tickers": {"SPY": 1.0},   "label_kr": "S&P500 (SPY 100%)",         "color": "#378ADD"},
    # ② 성장주 기회비용 — QLD·QQQM 성장 엔진과 직접 비교
    {"name": "QQQ_BM",  "tickers": {"QQQ": 1.0},   "label_kr": "나스닥100 (QQQ 100%)",      "color": "#8A61A8"},
    # ③ 레버리지 + 자동 리밸런싱 단순 전략 — "방어 자산 다양성이 얼마나 유리한가?" 측정
    #    NTSX: S&P500 90% + 국채선물 60% = 총 150% 익스포져 (WisdomTree, 2018-09 상장)
    {"name": "NTSX_BM", "tickers": {"NTSX": 1.0},  "label_kr": "NTSX (90/60 효율 레버리지)", "color": "#1D9E75"},
    # ④ 올웨더 리스크패리티 — 철학 동일, 2022년 -22.8% vs 이 전략 방어력 직접 비교
    #    RPAR: 무레버리지 리스크패리티 (Simplify, 2019-12 상장)
    {"name": "RPAR_BM", "tickers": {"RPAR": 1.0},  "label_kr": "RPAR (올웨더 리스크패리티)", "color": "#BA7517"},
]

# ──────────────────────────────────────────────
# 히스테리시스 버퍼 판정 기준
# direction : "above" (올라갈수록 위험) / "below" (내려갈수록 위험)
# tiers     : enter=진입 기준, exit=탈출 기준
# ──────────────────────────────────────────────

BUFFER_INDICATORS = [
    {
        "keyword": "VIX", "label_kr": "공포지수", "direction": "above",
        "tiers": [
            {"label": "🔴 위험", "enter": 30, "exit": 27},
            {"label": "🟡 주의", "enter": 20, "exit": 18},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "MOVE", "label_kr": "국채변동성", "direction": "above",
        "tiers": [
            {"label": "🔴 급등", "enter": 140, "exit": 125},
            {"label": "🟡 주의", "enter": 120, "exit": 110},
        ],
        "normal": "🟢 정상"
    },
    {
        # v2026.06.16: 적응형(롤링 3년 분위수) — SKEW 구조적 상향으로 고정 130/145 가
        # 상시 경보(3년 97.7%)였음. 분위수 기반이라 레짐 따라 자가 보정.
        # tiers 는 데이터 부족(<252일) 시 고정 fallback 용으로 유지.
        "keyword": "SKEW", "label_kr": "블랙스완", "direction": "above",
        "adaptive": True,
        "tiers": [
            {"label": "🔴 위험", "enter": 145, "exit": 140},
            {"label": "🟡 주의", "enter": 130, "exit": 125},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "SAHM_RULE", "label_kr": "샴 룰", "direction": "above",
        "tiers": [
            {"label": "🔴 침체", "enter": 0.50, "exit": 0.43},
            {"label": "🟡 경계", "enter": 0.30, "exit": 0.25},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "COPPER_GOLD_RATIO", "label_kr": "구리/금 비율", "direction": "below",
        "tiers": [
            {"label": "🔴 위축", "enter": 0.0010, "exit": 0.0012},
            {"label": "🟡 둔화", "enter": 0.0013, "exit": 0.0015},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "HY_SPREAD", "label_kr": "HY 스프레드", "direction": "above",
        "tiers": [
            {"label": "🔴 위험", "enter": 5.0, "exit": 4.5},
            {"label": "🟡 주의", "enter": 4.0, "exit": 3.7},
        ],
        "normal": "🟢 정상"
    },
    {
        # v2026.06.16: 적응형 — 소비심리 구조적 침체로 고정 55/60 이 상시 경보
        # (3년 82.1%). 현재 49.8 은 3년 최저권이라 적응형도 ACTIVE 지만, 회복 시 자동 해제.
        "keyword": "UMCSENT", "label_kr": "소비자심리", "direction": "below",
        "adaptive": True,
        "tiers": [
            {"label": "🔴 위축", "enter": 55, "exit": 58},
            {"label": "🟡 둔화", "enter": 60, "exit": 63},
        ],
        "normal": "🟢 정상"
    },
    {
        # v2026.06.16: 적응형 — higher-for-longer 금리 레짐으로 고정 4.0/4.5 가
        # 상시 경보(3년 86.7%). 분위수 기반이면 '최근 3년 대비 상위' 로 재프레이밍.
        "keyword": "TNX", "label_kr": "10년물 금리", "direction": "above",
        "adaptive": True,
        "tiers": [
            {"label": "🔴 위험", "enter": 4.5, "exit": 4.3},
            {"label": "🟡 주의", "enter": 4.0, "exit": 3.8},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "USDKRW_ZSCORE", "label_kr": "환율 Z-Score", "direction": "above",
        "tiers": [
            {"label": "🔴 위험",     "enter": 2.0, "exit": 1.7},
            {"label": "🟡 주의",     "enter": 1.5, "exit": 1.2},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "PC_EQUITY", "label_kr": "주식 풋콜", "direction": "above",
        "tiers": [
            {"label": "🔴 극단공포", "enter": 0.90, "exit": 0.85},
            {"label": "🟡 비관",     "enter": 0.75, "exit": 0.70},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "STLFSI4", "label_kr": "금융스트레스", "direction": "above",
        "tiers": [
            {"label": "🔴 위험", "enter": 2.0, "exit": 1.5},
            {"label": "🟡 경계", "enter": 1.0, "exit": 0.7},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "ICSA", "label_kr": "주간 실업급여 청구", "direction": "above",
        "tiers": [
            {"label": "🔴 위험",  "enter": 280000, "exit": 265000},
            {"label": "🟡 주의",  "enter": 260000, "exit": 245000},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "T5YIE", "label_kr": "5Y 기대인플레이션", "direction": "above",
        "tiers": [
            {"label": "🔴 위험",  "enter": 2.8, "exit": 2.6},
            {"label": "🟡 주의",  "enter": 2.5, "exit": 2.3},
        ],
        "normal": "🟢 정상"
    },
]

# ──────────────────────────────────────────────
# 수동 입력 지표 정의
# ──────────────────────────────────────────────

MANUAL_INDICATORS = legacy_manual_config()

# ──────────────────────────────────────────────
# QQQ SMA 격발 판정 설정
# ──────────────────────────────────────────────

QQQ_SMA_PERIOD      = 20   # 이동평균 기간 (일)
QQQ_CONSEC_REQUIRED = 3    # 연속 안착 필요 일수
VIX_CRUSH_THRESHOLD = 25   # VIX 크러시 즉시 격발 기준 (§3-A)

# ── PHASE30-T2: QQQ 거래량 확인 (정보성 — 격발 무연결) ─────────────
# 20일선 안착의 거래량 동반 여부 보조 표시. 로그 변환 + 중앙값/MAD robust z
# — 옵션 만기·리밸런싱 데이 스파이크가 기준선을 오염시키지 않게 한다.
# ⚠️ §2-D 격발 필터 승격은 독립 백테 + OOS 관문 통과 후에만
#    (docs/PHASE30_TECHNICAL_SIGNAL_DESIGN.md 관문 4조).
VOLUME_CONFIRM = {
    "window":    60,     # robust z 기준선 (당일 제외 직전 거래일 수)
    "min_obs":   40,     # 유효 표본 미달 시 산출 포기 (None)
    "confirm_z": 1.0,    # z ≥ +1.0 → 🟢 확인 동반 (돌파 신뢰 보조)
    "hollow_z":  -0.5,   # z ≤ -0.5 → 🟡 거래량 공백 (가짜 돌파 주의)
}

# ── PHASE31: 위기 유형(CNC) 헤지 환경 판정 — 정보성, 격발 무연결 ────
# 코요리 KIP-E16-A 제3축(디플레형 vs 인플레형 위기 → 장기채가 헤지냐 함정이냐).
# 자동 트리거 3종(기수집 데이터)만 — 격발 승격은 독립 백테 + OOS 관문 후.
# ⚠️ 대시보드 카드는 중복성 실측(직교율≥30%) 통과 후에만 배선
#    (docs/PHASE31_CRISIS_NATURE_DESIGN.md 중복성 기준).
CRISIS_NATURE = {
    "change_window_bd": 21,     # ①③ MoM 변화율 관측 윈도(≈1개월 거래일)
    "corr_window_bd":   63,     # ⑤ 금-실질금리 상관 윈도(≈3개월)
    "gold_decouple_corr": 0.0,  # corr(GLD,DFII10) > 0 → 디커플 점등(정상은 음)
    "inflationary_min_lights": 2,  # 3 자동 트리거 중 2+ → INFLATIONARY
    "deflationary_max_lights": 0,  # 0 점등 → DEFLATIONARY (그 외 1 → MIXED)
}

# ──────────────────────────────────────────────
# MDD 프로토콜 기준 (§2-D)
# v4.1: level_alert(-15%) 경보 단계 신설
# ──────────────────────────────────────────────

MDD_LEVELS = {
    "level1":      -0.10,   # -10%: 1단계 — 전시체제, 수익 자산 Min까지 매도
    "level_alert": -0.15,   # -15%: 경보 단계 (v4.0 신설) — 매수/매도 없음, 위기 알파 모니터링
    "level2":      -0.20,   # -20%: 2단계 — 방어 자산 위기 알파 수확 + 본대 투하
    "level3":      -0.30,   # -30%: 3단계 — 모래시계 해제, SGOV 전량 딥바이 투하
}

# v2026.06.13 — gear_state 사이클 시효 (일).
# 마지막 MDD≤-10% 일로부터 이 기간이 지나면 반격(counterattack) 국면이어도
# 과거 사이클의 격발 이력([scout]/[main_*])을 부활시키지 않는다.
# (4월 딥바이 완료 → 6월 반격에서 두 달 전 main_qld 가 부활하던 문제 +
#  다음 새 위기 1일차에 낡은 이력으로 격발 사다리를 건너뛰는 위험 방지)
GEAR_CYCLE_GRACE_DAYS = 30

# ──────────────────────────────────────────────
# 세금 설정
# ──────────────────────────────────────────────

TAX_RATE      = 0.22        # 해외주식 양도세율 22%
DIVIDEND_TAX_LIMIT_KRW = 20_000_000  # §2-G 금융소득 종합과세 한도 (R2 배당 감시)
TAX_DEDUCTION = 2_500_000   # 기본공제 250만원 (원)

# ──────────────────────────────────────────────
# Phase 19-② 자산별 실질 노출 팩터 (v2026.06.12)
# ⚠️ 모델 가정 — ETF 구조 기반 정적 추정치 (격발 룰 미연결, 가시화 전용)
#   beta  : 주식시장 베타 기여 (QLD 2x / GDE 0.9 / AVUV 소형가치 1.1)
#   gross : 총노출 (스태킹 ETF = 2.0)
#   dur   : 채권 듀레이션 기여 (년 — EDV 초장기 24 / RSSB 내 채권 6)
#   gold/trend/cash : 해당 성격 노출 비중
# ──────────────────────────────────────────────
EXPOSURE_FACTORS = {
    "QLD":  {"beta": 2.0, "gross": 2.0, "dur": 0.0,  "gold": 0.0, "trend": 0.0, "cash": 0.0},
    "QQQM": {"beta": 1.0, "gross": 1.0, "dur": 0.0,  "gold": 0.0, "trend": 0.0, "cash": 0.0},
    "RSSB": {"beta": 1.0, "gross": 2.0, "dur": 6.0,  "gold": 0.0, "trend": 0.0, "cash": 0.0},
    "RSSY": {"beta": 1.0, "gross": 2.0, "dur": 0.0,  "gold": 0.0, "trend": 0.0, "cash": 0.0},
    "GDE":  {"beta": 0.9, "gross": 1.8, "dur": 0.0,  "gold": 0.9, "trend": 0.0, "cash": 0.0},
    "EDV":  {"beta": 0.0, "gross": 1.0, "dur": 24.0, "gold": 0.0, "trend": 0.0, "cash": 0.0},
    "KMLM": {"beta": 0.0, "gross": 1.0, "dur": 0.0,  "gold": 0.0, "trend": 1.0, "cash": 0.0},
    "CTA":  {"beta": 0.0, "gross": 1.0, "dur": 0.0,  "gold": 0.0, "trend": 1.0, "cash": 0.0},
    "AVUV": {"beta": 1.1, "gross": 1.0, "dur": 0.0,  "gold": 0.0, "trend": 0.0, "cash": 0.0},
    "SGOV": {"beta": 0.0, "gross": 1.0, "dur": 0.1,  "gold": 0.0, "trend": 0.0, "cash": 1.0},
    # 미등록 티커(위성 개별주 등) 폴백 — 주식 β 1.0 보수 가정
    "_DEFAULT": {"beta": 1.0, "gross": 1.0, "dur": 0.0, "gold": 0.0, "trend": 0.0, "cash": 0.0},
}

# ──────────────────────────────────────────────
# Phase 19-① 데이터 신뢰도 게이트 (v2026.06.12)
# "신호 발동" 전에 "이 신호를 믿어도 되는가" — 자동 차단이 아니라
# 수동 확인 강제 (컷로스 SELL 침묵 위험 회피, §5 최종 결정은 캡틴).
# 값 = 원천 기준 최대 허용 경과. QQQ 가격은 완료 XNYS 세션, 나머지는 평일(주말 제외).
# ──────────────────────────────────────────────
DATA_QUALITY = {
    # CRITICAL — 가격·변동성 (격발 룰 직접 입력). 1개라도 초과 → 'blocked'
    "critical": {
        "VIX": 2, "MOVE": 2,            # market_indicators 수집행 기준
        "QQQ_PRICE": 2,                 # QQQ 원천 관측일 → 마지막 완료 XNYS 세션
        "VIX3M": 2,                     # v2026.06.25 — ^VIX3M(MOVE 동일 독점지수
                                        # stale 클래스). Layer 0 vix_term 입력.
    },
    # CORE — 룰 입력 보조. 1개 stale → 'degraded' / 2개 이상 → 'hold_new_buys'
    "core": {
        "SKEW": 3, "HY_SPREAD": 4, "PC_EQUITY": 4,
        # SAHMREALTIME 관측일은 월초이고 다음 값은 익월 고용보고서 뒤 갱신된다.
        # 40bd는 보고서 직전 정상 대기를 stale로 오판하므로 50bd로 정합화.
        "SAHM_RULE": 50, "ICSA": 12,    # 월간/주간 발표 주기 + 유예
    },
    # v2026.06.13 — 값 정체(flatline) 감지: 매 영업일 변해야 정상인 일간
    # 가격·변동성 지표가 N영업일 연속 '완전 동일값'이면 수집 정체로 간주.
    # (MOVE 사건: ^MOVE 가 yfinance 에서 갱신 안 돼 69.45 고정 — 날짜는
    #  매일 신선하나 값이 죽어 채권 발작 격발이 무력화. USSLIND 와 동일 클래스)
    # 주간/월간 지표(ICSA/SAHM 등)는 같은 값 복제가 정상이라 제외.
    # v2026.06.25 — critical-tier(VIX/MOVE/VIX3M) flatline 은 _assess_data_quality
    #  에서 'blocked' 격상(stale 값이 today 로 저장돼 날짜게이트 무력화되는 사각지대).
    #  PC_EQUITY(CBOE 스크랩 — 47일 stale 전례) 값-동결 방어 추가(core → degraded).
    "flatline_days": 4,
    # QQQ_SPY_30D_CHANGE(v2026.06.25): Crisis Type 2 판별 입력(일간 derived) — 동결 시
    #  Crisis 오분류 위험 → core 동결 감시(degraded).
    "flatline_watch": ["VIX", "MOVE", "TLT", "SKEW", "VIX3M", "PC_EQUITY",
                       "QQQ_SPY_30D_CHANGE"],
}

# ──────────────────────────────────────────────
# v4.7 Phase 4-①: 상시 세금 추수 (Opportunistic TLH) §2-F
# ──────────────────────────────────────────────
# 트리거: 특정 자산 평가 손실 > max(포트 총액 × threshold_pct, threshold_krw_floor)
# 전시 중단: QQQ MDD <= war_mdd
# ──────────────────────────────────────────────

TLH_CONFIG = {
    "threshold_pct":       0.005,       # 포트 총액 × 0.5%
    "threshold_krw_floor": 2_500_000,   # 250만원 (연 기본공제와 동일)
    "war_mdd":             -0.10,        # -10%: 전시 진입 → TLH 중단
    "exclude_tickers":     ("CASH", "SGOV"),  # 현금/파킹은 손실 개념 불성립
}

# ──────────────────────────────────────────────
# v4.7 Phase 4-⑤: 연말 리밸런싱·세금 추수 알림 (§2-C #5)
# ──────────────────────────────────────────────
# 활성화: 매년 12월 (alert_month)
# 권장 실행일: 12월 20일 (recommended_day)   — §2-C #5 "12월 20일경 매도 후 재매수"
# 최종 마감일: 12월 31일 (final_day)          — 한국 해외주식 양도세 과세연도 마감
# 한국은 wash-sale 규정 없음. 매도-재매수 즉시 가능. 단 미국 IRS wash-sale 30일은
# 미국 거주자/시민에게만 적용. 한국 거주자는 day-trade로 TLH 실현 가능.
# ──────────────────────────────────────────────

YEAR_END_TLH = {
    "alert_month":     12,   # 12월 진입 시 알림 활성
    "recommended_day": 20,   # 12월 20일 권장 실행일 (§2-C #5)
    "final_day":       31,   # 12월 31일 최종 마감
}

# ──────────────────────────────────────────────
# v4.7 Phase 5-①: 위기 알파 모니터링 (§2-D -15% 경보 단계)
# ──────────────────────────────────────────────
# 방어 자산 3종(KMLM / CTA / EDV)의 1M·3M 수익률을 감시해
# 위기 알파(defensive asset 초과수익) 발현 시점을 식별한다.
#
# 매도 준비 단계 (QQQ MDD 구간별):
#   평시         (MDD > -10%)        : "평시 — 매도 금지"
#   1단계 경계    (-10% ≥ MDD > -15%) : "위기 알파 보존 — 1M 수익권 아니면 타깃 제외"
#   1.5단계 경보  (-15% ≥ MDD > -20%) : "매도 준비 — 최적 수확 타이밍 임박"
#   2단계 태풍    (-20% ≥ MDD > -30%) : "🔥 매도 격발 — 최고가 수확 구간"
#   3단계 폭풍    (MDD ≤ -30%)        : "✅ 수확 완료 권장 — 타깃 60% 이탈"
# ──────────────────────────────────────────────

CRISIS_ALPHA = {
    "tickers": ["KMLM", "CTA", "EDV"],      # 방어 자산 3종
    "alpha_threshold_1m": 0.0,              # 1M 수익률 > 0 → 수익권 (매도 후보)
    "alpha_threshold_3m": 5.0,              # 3M 수익률 ≥ 5% → 강한 알파 발현
}

# ──────────────────────────────────────────────
# Streamlit 페이지 설정
# ──────────────────────────────────────────────

# 현재 앱 메뉴의 단일 진실. ``app.py``는 이 레지스트리만 렌더링한다.
# 예전 ``01_dashboard.py``·``05_comparison.py``와 검증 대기 중인
# ``06_backtest.py``는 회귀 감사용 보관 코드이며 현재 운용 메뉴나 제3의
# 네비게이션 설정에 다시 연결하지 않는다.
APP_NAVIGATION = (
    {
        "section": "오늘의 운용",
        "pages": (
            {"id": "current_status", "title": "현재 전황", "icon": "📡",
             "file": "pages/01_current_status.py", "default": True},
            {"id": "strategy_tactics", "title": "전략·전술", "icon": "🧭",
             "file": "pages/01_strategy_tactics.py"},
            {"id": "portfolio", "title": "포트폴리오", "icon": "💼",
             "file": "pages/01_portfolio.py"},
        ),
    },
    {
        "section": "실행·기록",
        "pages": (
            {"id": "trades", "title": "거래·현금 기록", "icon": "🧾",
             "file": "pages/04_trades.py"},
            {"id": "manual_input", "title": "입력·대사 센터", "icon": "🔧",
             "file": "pages/02_manual_input.py"},
            {"id": "review_journal", "title": "투자 일지·리뷰", "icon": "📓",
             "file": "pages/08_review_journal.py"},
        ),
    },
    {
        "section": "분석·연구",
        "pages": (
            {"id": "history", "title": "시장·전략 이력", "icon": "📈",
             "file": "pages/03_history.py"},
            {"id": "performance", "title": "성과·벤치마크", "icon": "📊",
             "file": "pages/05_performance.py"},
        ),
    },
    {
        "section": "시스템",
        "pages": (
            {"id": "system_health", "title": "시스템 상태·복구", "icon": "🩺",
             "file": "pages/10_system_health.py"},
        ),
    },
)

# 기존 조회자·검사기용 평면 뷰. 이 목록도 위 정본에서만 생성한다.
PAGES = [
    {**page, "section": group["section"], "label": f"{page['icon']} {page['title']}"}
    for group in APP_NAVIGATION
    for page in group["pages"]
]

# ──────────────────────────────────────────────
# 파생 지표 판정 기준
# ──────────────────────────────────────────────

DERIVED_INDICATORS = [
    {
        "keyword": "REAL_RATE",
        "label_kr": "실질금리 (TNX - T10YIE)",
        "description": "10년 명목금리 - 기대인플레이션. 주식 할인율 압력",
        "tiers": [
            {"label": "🔴 위험", "min": 2.5,  "max": None},
            {"label": "🟡 주의", "min": 1.5,  "max": 2.5},
            {"label": "🟢 중립", "min": 0.0,  "max": 1.5},
            {"label": "🟢 완화", "min": None, "max": 0.0},
        ],
    },
    {
        "keyword": "HY_IG_SPREAD",
        "label_kr": "HY-IG 스프레드 (정크 프리미엄)",
        "description": "HY 스프레드 - IG 스프레드. 스트레스 진원지 파악",
        "tiers": [
            {"label": "🔴 위험", "min": 3.5,  "max": None},
            {"label": "🟡 경계", "min": 2.5,  "max": 3.5},
            {"label": "🟢 정상", "min": None, "max": 2.5},
        ],
    },
    {
        "keyword": "RSP_SPY_RATIO",
        "label_kr": "RSP/SPY 시장내부",
        "description": "동일가중/시가총액가중 비율. 대형주 쏠림 감지",
        "tiers": [
            {"label": "🔴 붕괴위험", "min": None, "max": 27.5},
            {"label": "🟡 쏠림주의", "min": 27.5,  "max": 28.83},
            {"label": "🟢 건강",     "min": 28.83, "max": None},
        ],
    },
]

# ──────────────────────────────────────────────
# 환율 / VIX MA 설정
# ──────────────────────────────────────────────

USDKRW_ZSCORE_WINDOW = 252   # 1년(252 거래일) 기준
VIX_MA_PERIOD        = 5     # VIX 5일 평균


# ══════════════════════════════════════════════════════════════════════
# ★ v4.1 신규 추가 항목들
# ══════════════════════════════════════════════════════════════════════

# ──────────────────────────────────────────────
# VIX 기상도 (§3-A)
# regime.py의 vix_weather 판정에 사용
# ──────────────────────────────────────────────

VIX_WEATHER = {
    # v2026.05.22 임계값 상향 + v2026.05.27 caution 28→26 추가 하향
    # (백테 R7 그리드 서치: VIX<26~27 + Layer 0 교차 시 최적)
    # 🟢 순항: VIX < 20 — 평시 적립, QLD 40% Let Run
    "cruise":  20,
    # 🟡 경계: VIX 20~26 — Layer 0 활성 시에만 듀얼 모멘텀 격발
    "caution": 26,
    # 🟠 주의: VIX 26~38 — 전시 대비 (단독 자동 매도 금지, AND 조건 필요)
    "danger":  38,
    # 🔴 태풍: VIX ≥ 38 — 정보 알림만 (단독 매도 금지)
    # 🚨 비상: VIX ≥ 48 — 딥바이 프로토콜 강제 검토
    "emergency": 48,
    # 🔵 반격: QQQ 20일/60일 돌파 + VIX 하락 → regime.py에서 자동 판정
}

# ──────────────────────────────────────────────
# v2026.05.22 Phase 12 — Annex D Layer 0 (조기경보) 임계값
# ──────────────────────────────────────────────

LAYER0_THRESHOLDS = {
    # ① ICSA (주간 신규 실업수당) — 4주 MA 기준
    "icsa": {
        "trigger_pct": 0.15,      # 52주 최저 대비 +15% (격발)
        "trigger_abs": 260_000,   # AND 절대값 ≥ 260K
        "release_pct": 0.08,      # 52주 최저 대비 +8% 이하 (해제)
        "release_abs": 240_000,   # AND 절대값 ≤ 240K
        # v2026.06.16: recovery_drop_pct(회복 신호) 폐기 — 백테 기각(오격발). 삭제.
    },
    # ② NFCI Leverage (Chicago Fed)
    "nfci_leverage": {
        "trigger":          0.0,   # > 0.0 (3주 연속)
        "trigger_weeks":    3,
        "release":         -0.2,   # < -0.2 (2주 연속)
        "release_weeks":    2,
    },
    # ③ VIX 텀스트럭처 (VIX3M / VIX)
    "vix_term": {
        "trigger":      1.00,      # < 1.00 (5거래일 연속 역전)
        "trigger_days": 5,
        "release":      1.05,      # > 1.05 (3거래일 연속)
        "release_days": 3,
    },
    # ④ Indeed Job Postings — 전년 동기 대비
    "indeed": {
        "trigger_yoy": -0.10,      # YoY -10% 돌파
        "release_yoy": -0.05,      # YoY -5% 회복
    },
    # 활성 기준: 4지표 중 2개 이상 격발 → Layer 0 활성
    "active_threshold": 2,
}

# ──────────────────────────────────────────────
# v2026.05.22 Phase 12 — Annex D Layer 1 (확정판정) 임계값
# ──────────────────────────────────────────────

LAYER1_THRESHOLDS = {
    # ① Sahm Rule (기존 유지)
    "sahm":     {"trigger": 0.50, "release": 0.30},
    # ② HY Spread (기존 유지)
    "hy":       {"trigger": 6.0,  "release": 5.0},
    # ③ MOVE Index — Layer 1 전용 (§4-1 RSSB 관리 임계값과 독립)
    "move":     {"trigger": 130,  "release": 110},
    # ④ QQQ vs 120일 SMA — 5거래일 연속 하향 격발 / 10거래일 회복
    "qqq_sma120": {"trigger_days": 5, "release_days": 10},
    # 활성 기준: 4지표 중 2개 이상 격발 → Layer 1 활성
    "active_threshold": 2,
}

# ──────────────────────────────────────────────
# v2026.05.22 Phase 12 — §2-E 컷로스 조건부 임계값
# ──────────────────────────────────────────────

# ──────────────────────────────────────────────
# v2026.05.27 Phase 13 — Crisis Type Classifier
# ──────────────────────────────────────────────

CRISIS_TYPE_THRESHOLDS = {
    "qqq_mdd_trigger": -0.10,       # 격발 진입 (전 시나리오 공통)
    # Type 1 (Systemic): 광범위 위기
    "type1_spy_mdd":   -0.10,
    "type1_iwm_mdd":   -0.10,
    # Type 2 (TechSolo): 빅테크 단독 + QQQ/SPY 30d 비율 -3%
    "type2_qqq_mdd":   -0.15,
    "type2_spy_mdd_max": -0.10,     # SPY MDD > -10% (즉 -10% 미만)
    "type2_qqq_spy_30d": -0.03,
    # Type 3 = 위 둘 다 미충족 (Mixed, 가장 위험 — 매수 보류)
    # Phase 20-⓪ (v2026.06.13 사령관 확정): 임계 ±margin 이내 = 분류 불안정
    # → 본대 가속 금지 (골든 시그널 차단, Type 3 준용). 분류 자체는 하드 룰 유지.
    "boundary_margin": 0.015,
}

# v2026.06.16 Phase 22-A — STLFSI4 시스템 리스크 확증 (정보성, 룰 미연결)
# STLFSI4 = 세인트루이스 금융스트레스지수(18개 시장변수 합성, 표준화: 0=정상, 단위 σ).
# 가격 기반 Crisis Type 1(Systemic)을 '금융 시스템 스트레스' 측면에서 확증/반증.
# 표준화 지수라 고정 임계 유지(analyze_thresholds._KEEP_FIXED 정합 — 적응형 ❌).
SYSTEMIC_STRESS_THRESHOLDS = {
    "confirm": 1.0,   # ≥ +1.0σ: 분명한 금융스트레스 (Type1 확증 / 가격평온 시 선행경보)
    "low":     0.5,   # < +0.5σ: 스트레스 낮음 (Type1 인데 확증 부재 → 밸류 조정 의심)
}

# v2026.06.16 Phase 22-B — 노동시장 악화 복합 (정보성, 룰 미연결)
# 노동 4종 현재값으로 '악화 조건' 카운트 → SAHM(침체 확정)보다 이른 둔화 포착 목적.
# 임계는 대시보드 카드와 동일(표준값). 룰화는 backtest_labor_deterioration 후 결정.
LABOR_DETERIORATION = {
    "nfp_3m_weak":      100,        # NFP 3M 평균증분 < 100천 (둔화)
    "unrate_elevated":  4.5,        # 실업률 ≥ 4.5%
    "jolts_weak":       7000,       # JOLTS 구인 < 7000천
    "cont_claims_high": 1_900_000,  # 연속 실업청구 ≥ 1.9M
    "warn_count":       2,          # ≥2 조건 → 🟡 주의
    "alert_count":      3,          # ≥3 조건 → 🔴 악화
}

# v2026.05.27 — §4-2 SKEW Divergence Auto-Action
# v2026.06.16: SKEW 구조적 상향(다년 중앙 144 / p75 150 / p90 159) 반영 재보정.
#   기존 트리거 140 은 중앙값(144) 아래라 'SKEW≥140'이 상시 참 → VIX<20 이면
#   사실상 영구 발동(적립 throttle). p75≈150 으로 상향 — SKEW_BRAKE(155, p85)보다
#   살짝 민감(§4-2 는 VIX<20 게이트가 있어 더 이른 다이버전스 경보 역할).
# ※ §4-2 는 _count_settled_days(SKEW≥trigger) 기반(상태 머신 아님) — skew_release/
#   vix_release 는 미사용(vestigial). 발동 해소는 SKEW<trigger 로 settle 카운트 리셋.
SKEW_DIVERGENCE = {
    "skew_trigger":  150,           # SKEW ≥ 150 (다년 p75 — 구 140)
    "vix_max":       20,            # VIX < 20
    "settle_days":   3,             # 3일 안착
    "skew_release":  130,           # (미사용 — settle 기반)
    "vix_release":   25,            # (미사용)
}

# v2026.05.27 — §4-3 VIX + MOVE Joint Defense
VIX_MOVE_JOINT = {
    "vix_trigger":   30,
    "move_trigger":  115,
    "settle_days":   3,
    "auto_release_days": 60,        # 60일 후 자동 해제
    "vix_early_release":  25,
    "move_early_release": 110,
    "qld_reduce_pct": 0.50,         # QLD 비중 50% 축소
}

# v2026.05.27 — 패닉 해소 격발 (Bullish Re-entry)
# v2026.06.10 보강: "선행 패닉" 전제 추가 — 패닉이 없던 평시 오격발 방지.
#   패닉 해소는 직전에 패닉(고VIX 또는 깊은 MDD)이 있었다가 풀릴 때만 의미.
PANIC_RELEASE = {
    "vix_threshold":     26,
    "settle_days":       3,         # 3일 안착
    "fast_track_mdd":    -0.10,     # MDD < -10% 시 즉시 격발 (대기 불요)
    # ── 선행 패닉 전제 (둘 중 하나라도 충족해야 격발) ──
    "prior_vix_spike":   26,        # 최근 lookback 내 VIX ≥ 26 (패닉 있었음)
    "prior_mdd":         -0.10,     # 또는 QQQ MDD ≤ -10% (현재 낙폭 상태)
    "prior_lookback":    20,        # 선행 패닉 탐색 영업일 수
}

# v2026.05.27 — 위기 알파 골든 시그널
GOLDEN_SIGNAL = {
    "vix_max":       26,
    "mdd_max":       -0.10,
    "qld_inject_pct": 0.50,         # SGOV 풀 50% QLD 즉시 투하
    "allowed_types": ("Type1_Systemic", "Type2_TechSolo"),
}

# v2026.05.27 — §2-A Step 1 70/30 분산
ACCUMULATION_SPLIT = {
    "rank1_pct": 0.70,
    "rank2_pct": 0.30,
}

# Phase 19-④ (v2026.06.12) — 스마트 적립 미리보기 (Phase 16 §33 A+B 구현)
# ⚠️ mode="momentum" 고정 — 현행 70/30 룰 무변경, 정보성 미리보기 전용.
#    전환은 가격 데이터 252일 축적(≈2027-04) 후 실측 괴리 검토 + 사령관 결정.
SMART_ACCUMULATION = {
    "mode":        "momentum",   # 현행 고정 (preview 만 계산)
    "vol_window":  63,           # 변동성 역가중 윈도우 (거래일)
    "corr_window": 60,           # 1위와의 상관 윈도우 (거래일)
    "lambda_corr": 3.0,          # 상관 페널티 강도 (%p — Phase 16 설계 원안)
    "min_days":    60,           # 미만 시 미리보기 미표시
}

CUTLOSS_THRESHOLDS = {
    # 평시 모드 (Annex D 신호등 = Green): QQQ 60/120일선 컷로스
    "peacetime": {
        "tier1": 0.30,    # 60일선 하향: QLD 40% → 30%
        "tier2": 0.20,    # 120일선 하향: 30% → 20%
        "no_cut_below": 0.20,    # 이미 20% 이하면 미적용
    },
    # 경계 모드 (Annex D 신호등 = Amber/Orange, Layer 0 활성): 강화
    "guarded": {
        "tier1": 0.25,    # 60일선 하향: 40% → 25% (강화)
        "tier2": 0.15,    # 120일선 하향: 25% → 15% (강화)
        "no_cut_below": 0.15,    # 이미 15% 이하면 미적용
    },
}

# ──────────────────────────────────────────────
# MOVE 임계값 세분화 (§4-1)
# ──────────────────────────────────────────────

MOVE_THRESHOLDS = {
    # §4-1 MOVE Override — 채권 시장 발작 제어
    "release":  100,   # 이하 복귀 시: 전체 해제 → RSSB 20% 원상 복구
    "stable":   105,   # 미만: 안정. RSSB 정상 운용
    "caution":  115,   # 105~115: 경계. RSSB 적립 제외 (매도 없음)
    "trigger":  115,   # 이상 + TLT 1M<0: RSSB 20%→15% 즉시 축소
    "extreme":  140,   # 이상: 극단. SEMI 신호3 연동
    # RSSB 축소 목표 비중
    "rssb_target_on_trigger": 15.0,    # trigger 시 목표 비중 (%)
    "rssb_target_normal":     20.0,    # 해제 후 원상 비중 (%)
}

# ──────────────────────────────────────────────
# 샴룰 세분화 (Annex D)
# ──────────────────────────────────────────────

SAHM_THRESHOLDS = {
    "normal":    0.10,   # 미만: 정상 → Green
    "watch":     0.25,   # 미만: 주의 → Green 유지, 모니터링
    "caution":   0.50,   # 미만: 경계 → HY 교차 판정 필수
    "recession": 0.50,   # 이상: 침체 확정 → Red 단독 발동
}

# ──────────────────────────────────────────────
# HY 스프레드 세분화 (Annex D + §2-D)
# ──────────────────────────────────────────────

HY_THRESHOLDS = {
    "stable":  3.5,   # 미만: 안정 → Green
    "watch":   4.5,   # 미만: 주의 → Yellow (샴룰 교차 판정)
    "caution": 5.0,   # 미만: 경계 → Yellow 심화 (선발대 40%→20%)
    "danger":  6.0,   # 이상: 위험 → Red 단독 발동
}

# ──────────────────────────────────────────────
# Annex D 거시 신호등 (macro_light) 판정 규칙
# ──────────────────────────────────────────────

MACRO_LIGHT_RULES = {
    "green": {
        "sahm_max": 0.25,
        "hy_max":   3.5,
        "desc": "샴룰 < 0.25 AND HY < 3.5%",
    },
    "yellow": {
        "sahm_range": (0.25, 0.50),
        "hy_range":   (3.5,  6.0),
        "desc": "샴룰 0.25~0.5 OR HY 3.5~6.0%",
    },
    "yellow_deep": {
        "hy_range":   (5.0, 6.0),
        "sahm_max":   0.50,
        "desc": "HY 5.0~6.0% AND 샴룰 < 0.5 → 선발대 40%→20%",
        "scout_pct":  0.20,   # 선발대 비율 축소 (40%→20%)
    },
    "red": {
        "sahm_min": 0.50,
        "hy_min":   6.0,
        "desc": "샴룰 ≥ 0.5 OR HY ≥ 6.0% → Red 단독 발동",
    },
}

# ──────────────────────────────────────────────
# QLD 컷로스 룰 (§2-E)
# ──────────────────────────────────────────────

QLD_CUTLOSS = {
    # QQQ 60일선 하향 돌파 종가 → 1차 축소
    "trigger_sma60":   {"from_pct": 40.0, "to_pct": 30.0},
    # QQQ 120일선 하향 돌파 종가 → 2차 축소
    "trigger_sma120":  {"from_pct": 30.0, "to_pct": 20.0},
    # 현재 비중 ≤ 20%이면 컷로스 미적용
    "min_apply_pct":   20.0,
    # Let Run 상한: QQQ 60일선 위 → 40%까지 확장 허용
    "let_run_max_pct": 40.0,
}

# ──────────────────────────────────────────────
# 역 VIX 트리거 — 오버슈팅 수확 (§2-D)
# ──────────────────────────────────────────────

REVERSE_VIX = {
    "vix_solo":       40,    # 조건A: VIX > 40 단독
    "vix_combo":      35,    # 조건B: VIX > 35
    "pc_equity_ma5":  0.85,  #         + PC_EQUITY 5일 MA ≥ 0.85
    "extra_sell_pct": 15.0,  # 추가 매도 기준 % (10~20% 중간값)
}

# ──────────────────────────────────────────────
# SKEW 감속 장치 (§2-B)
# ──────────────────────────────────────────────

# v2026.06.16: SKEW 구조적 상향(다년 중앙 144 / p90 159) 반영 재보정.
# 기존 트리거145/해제130 은 트리거가 절반(중앙)에서 걸리고 해제130 은 3년간 2.3%만
# 닿아 '상시 발동'이었음. backfill_indicator_history + analyze_thresholds 다년 분포
# 근거: 트리거 155(≈p85 — 정말 이례적일 때만) / 해제 144(중앙 — 평상 복귀 시 해제).
SKEW_BRAKE = {
    "trigger":        155,   # SKEW ≥ 155 → 해당 월 투입분 50% 축소
    "release":        144,   # SKEW < 144 복귀 시 정상 복귀, 비축분 합산
    "reduction_rate": 0.50,  # 투입분 축소 비율 (50%)
    # MDD -20% 가속 진입 시 SKEW 감속 즉시 무효화
}

# ──────────────────────────────────────────────
# 극단 공포 합류 예외 (§2-D)
# 세 조건 동시 충족 → Yellow Light를 Green Light 취급
# 선발대(40%)에만 적용. Red Light 시 미적용.
# ──────────────────────────────────────────────

EXTREME_FEAR = {
    "fear_greed_max": 20,    # F&G ≤ 20
    "bull_bear_max":  -30,   # Bull-Bear ≤ -30%
    "vix_min":        30,    # VIX ≥ 30
}

# ──────────────────────────────────────────────
# 재격발 규칙 (백테스트 결론 §22-B)
# ──────────────────────────────────────────────

REFIRING_RULE = {
    # 1차 격발 후 재이탈 시 2차 격발 조건
    "second_trigger": {
        "sma":     60,   # QQQ 60일선 돌파 필요
        "vix_max": 30,   # VIX < 30
    },
    # 극단 공포 예외: F&G ≤ 20 AND VIX ≥ 45 → 20일선 재안착 허용
    "extreme_exception": {
        "fear_greed_max": 20,
        "vix_min":        45,
    },
}

# ──────────────────────────────────────────────
# 준 숏 SEMI 신호 (백테스트 결론 §22-C)
# ──────────────────────────────────────────────

SEMI_SIGNALS = {
    "signal1": {
        "vix_min":      40,     # VIX > 40 (35→40 상향)
        "qqq_sma":      60,     # QQQ 60일선 하향
        "kmlm_max":     0.20,   # KMLM 최대 비중
        "label": "신호1 — VIX>40+QQQ60일선↓ → KMLM Max20%",
    },
    "signal2": {
        "sahm_min":      0.50,  # 샴룰 ≥ 0.5
        "gde_kmlm_max":  0.25,  # GDE+KMLM 합산 최대
        "label": "신호2 — 샴룰≥0.5 → GDE+KMLM Max25%",
    },
    "signal3": {
        "move_min":    130,     # MOVE ≥ 130
        "hy_min":      5.0,     # HY ≥ 5%
        "rssb_reduce": 0.10,    # RSSB 축소 비중
        "edv_max":     0.20,    # EDV 최대 비중
        "label": "신호3 — MOVE≥130+HY≥5% → RSSB10%축소+EDV Max20%",
    },
}

# ──────────────────────────────────────────────
# 팩터 순환 기동 — AVUV ↔ QUAL (§2-H)
# ──────────────────────────────────────────────

FACTOR_ROTATION = {
    "qual_entry": {
        "hy_min":              4.5,  # HY ≥ 4.5%
        "avuv_underperform_m": 3,    # 3M AVUV < SPY
        "avuv_underperform_m2": 6,   # AND 6M AVUV < SPY
        "action": "AVUV → QUAL 스위칭",
    },
    "avuv_entry": {
        "hy_max":              4.0,  # HY < 4.0%
        "avuv_outperform_m":   3,    # 3M AVUV > SPY
        "avuv_outperform_m2":  6,    # AND 6M AVUV > SPY
        "rsp_spy_rising_m":    3,    # RSP/SPY 3M 상승
        "action": "QUAL → AVUV 재진입",
    },
    "min_hold_months":  2,      # 스위칭 후 최소 유지 기간
    "gray_zone_hy_min": 4.0,    # 회색지대 하한
    "gray_zone_hy_max": 4.5,    # 회색지대 상한
}

# ──────────────────────────────────────────────
# 인플레 특수 기동 (§INFLATION_SPECIAL — v4.8 옵션 B-③)
# 6-a 사전 경보: T10YIE > 2.5% AND WTI 1M > +15% → KMLM/GDE 14→17%
# 6-b 본 발동:   SPY+TLT 1M 동반 하락 + (GLD or KMLM) 1M 양수 → 14→20%
# 청산: 비중 20% 도달 또는 고점 -5% 하락 → 즉시 10%까지 매도
# ──────────────────────────────────────────────

INFLATION_SPECIAL = {
    "t10yie_trigger": 2.5,    # 6-a: T10YIE % 임계
    "wti_1m_trigger": 0.15,   # 6-a: WTI 1M decimal +15%
    "t10yie_release": 2.3,    # 해제: T10YIE 하향
    "wti_1m_release": 0.05,   # 해제: WTI 1M 하향
    "pre_expand":     0.17,   # 6-a 적용 시 KMLM/GDE 상한
    "full_expand":    0.20,   # 6-b 적용 시 KMLM/GDE 상한
}

# ──────────────────────────────────────────────
# 모래시계 규칙 (§4-A)
# ──────────────────────────────────────────────

HOURGLASS = {
    "trigger": {
        "mdd_min":       -0.20,   # QQQ MDD 2단계(-20%) 이상
        "sma200_months": 6,       # QQQ 200일선 하향 6개월 경과
    },
    "action_internal": {
        "qld_reduce":    0.05,    # QLD 5%p 감축 (20%→15%)
        "qld_min_apply": 0.15,    # 현재 비중 15% 미만이면 미적용
        "rssy_increase": 0.15,    # RSSY 15%로 증액
    },
    "release": {
        "desc": "QQQ 주간 종가 200일선 상향 돌파 안착",
        "action": "RSSY 5% 원복 매도 + SGOV 전량 QLD 융단 폭격 + 평시 복귀",
    },
    "emergency_release_mdd": -0.30,   # 3단계(-30%) 진입 시 즉시 해제
}

# ──────────────────────────────────────────────
# 휩소(Whipsaw) 방지 필터 (§3-B)
# QLD 매수 후 데드캣 바운스 발생 → VIX 태풍 룰 재적용
# ──────────────────────────────────────────────

WHIPSAW_FILTER = {
    "trigger": {
        # 발동 조건 (AND):
        # 1. 직전 gear_state가 main_qqq 또는 main_qld (QLD/QQQ 본대 투하 완료)
        # 2. VIX가 caution(35) 이하로 내려갔다가 다시 caution(35) 돌파 재진입
        "vix_reentry":  35,   # VIX ≥ 35 재진입 (VIX_WEATHER["caution"])
        "gear_required": ["scout_qqq", "main_qqq", "main_qld"],  # 직전 본대 투하 이력 필요
    },
    "release": {
        # 해제 조건 (AND):
        # 1. VIX < 35 복귀
        # 2. QQQ 20일선 안착 (≥ QQQ_CONSEC_REQUIRED = 3일)
        "vix_max":     35,
        "sma20_days":  3,
    },
    # 발동 시 효과:
    # - 기존 QLD/QQQ 포지션은 Hold (강제 매도 없음)
    # - 다음 적립 집행 → SGOV 파킹으로 전환 (월중 발생도 즉시 적용)
}

# ──────────────────────────────────────────────
# 기어 상태 정의 (§2-D 2단 기어 변속)
# regime.py의 gear_state 필드에 저장
# ──────────────────────────────────────────────

GEAR_STATES = {
    "standby":   "⚙️ 대기(Standby)  — 딥바이 미발동 평시",
    "scout_qqq": "🛡️ 선발대(Scout)  — QQQ 1배수 매수 완료, 본대 대기",
    "main_qqq":  "⚔️ 본대1차(Main1) — SGOV 절반 QQQ 투하 완료",
    "main_qld":  "🚀 본대2차(Main2) — 잔여 SGOV QLD 최종 투하 완료",
}

# ──────────────────────────────────────────────
# 거시 지표 임계값 (MACRO_THRESHOLDS)
# 8-Phase 레짐 연동 및 07_ai_analysis 참조용
# ──────────────────────────────────────────────

MACRO_THRESHOLDS = {
    "ICSA": {
        "normal":  230,   # 미만: 정상 (천 명)
        "caution": 260,   # 이상: 주의
        "danger":  280,   # 이상: 스태그 심화 ⑦ 선행
    },
    "DFII10": {
        "loose":   0.0,   # 미만: 완화
        "neutral": 1.5,   # 미만: 중립
        "tight":   2.0,   # 이상: 인플레 심화 ⑤ 진입 조건
    },
    "PPIACO": {
        "normal":  2.0,   # 미만: 정상 (전년비 %)
        "caution": 4.0,   # 이상: 인플레 초입 ④ 진입 조건
        "danger":  6.0,   # 이상: 인플레 심화 ⑤
    },
    "T10YIE": {
        "anchor":  2.5,   # 이하: 인플레 통제
        "caution": 2.7,   # 이상: ⑤ 보조 조건
        "danger":  3.0,   # 이상: 위험
    },
    "T5YIE": {
        "anchor":  2.3,
        "caution": 2.5,
        "danger":  2.8,
    },
    "T10Y2Y": {
        "inversion": 0.0,   # 미만: 역전 (침체 선행)
        "normal":    0.5,   # 이상: 정상화
    },
    # ❌ USSLIND — 발표 중단 (최종 관측 2020-02, v2026.06.13 수집 제외)
    # "USSLIND": {"consecutive_decline_months": 6},
}

# ──────────────────────────────────────────────
# 심리·수급 지표 임계값 (SENTIMENT_THRESHOLDS)
# 02_manual_input 및 07_ai_analysis 참조용
# ──────────────────────────────────────────────

SENTIMENT_THRESHOLDS = {
    "BULL_BEAR": {
        "extreme_bull":  30,    # 이상: 과열 경계 ③
        "extreme_bear": -30,    # 이하: 극단공포 합류 예외 조건
    },
    "BofA_FMS_CASH": {
        "contrarian_buy": 5.0,   # 이상: 역발상 매수 신호
        "neutral_lo":     4.0,
        "neutral_hi":     5.0,
        "overheating":    3.5,   # 이하: 기관 과열
    },
    "ISM_MANUFACTURING": {
        "expansion":   50.0,
        "contraction": 47.0,   # 이하: ⑥⑦ 선행
        "recession":   44.0,
    },
    "ISM_SERVICES": {
        "expansion":   50.0,
        "contraction": 47.0,
    },
    # ── v4.7 Phase7② 제조업 선행 트라이앵글 (FRED 자동 수집) ──
    # ISM 발표 전 1~2주에 추세 사전 포착. Diffusion Index — 0 기준 (>0 확장)
    "NY_FED_EMPIRE": {
        "contraction":  0.0,    # 미만: 수축 (ISM <50 선행 후보)
        "shock":      -10.0,    # 이하: 급락 충격 (8-Phase ⑥ 진입 후보)
        "expansion":  +10.0,    # 이상: 강한 확장 (8-Phase ① 후보)
    },
    "PHILLY_FED_MFG": {
        "contraction":  0.0,
        "shock":      -10.0,
        "expansion":  +10.0,
    },
    "CFNAI": {
        "recession":  -0.70,    # 이하: 침체 확정 신호 (3M MA 기준 통상 사용치)
        "below_avg":   0.00,    # 미만: 평균 이하 성장
        "above_avg":  +0.30,    # 이상: 평균 이상 성장 (확장 가속)
    },
    "CREDIT_CARD_DELINQUENCY": {
        "caution": 3.5,   # 이상: 소비 둔화 경계 (분기)
        "danger":  5.0,   # 이상: 소비 위기 ⑦⑧
    },
    "BUFFETT_INDICATOR": {
        "overvalued": 180,   # 이상: 과열 극단 ③ 교차 검증 (분기)
    },
    "ATLANTA_WAGE": {
        "inflation_spiral": 4.5,   # 이상: 인플레-임금 나선 ④⑤ 확증 (월간)
    },
    "NFIB": {
        "slowdown":    95,   # 이하: 둔화 ⑥⑦ 선행 (월간)
        "contraction": 90,
    },
    "UMCSENT": {
        "danger": 55,   # 미만: 판독 주기 주간 격상
        "normal": 60,   # 이상: 월간 복귀
    },
}

# ──────────────────────────────────────────────
# 8-Phase 레짐 목표 비중 (LAYER2)
# analyzers/regime_phase.py 엔진에서 사용
# 7페이지 완성 후 도입 예정
# ──────────────────────────────────────────────

REGIME_PHASES = {
    "early_recovery": {
        "label":    "① 초기 회복 (Early Recovery)",
        "weights":  {"QLD": 0.25, "RSSB": 0.18, "EDV": 0.07,
                     "CTA": 0.10, "KMLM": 0.07, "RSSY": 0.08,
                     "GDE": 0.08, "AVUV": 0.17},
        "triggers": ["ISM 제조 49→51 반등", "INDPRO_YOY 반등", "QQQ 200일선 상향"],
    },
    "cruising_bull": {
        "label":    "② 순항 확장 (Cruising Bull)",
        "weights":  {"QLD": 0.20, "RSSB": 0.20, "EDV": 0.10,
                     "CTA": 0.10, "KMLM": 0.10, "RSSY": 0.10,
                     "GDE": 0.10, "AVUV": 0.10},
        "triggers": ["VIX 15~20", "HY 3~4%", "샴룰 < 0.1"],
    },
    "overheating_warning": {
        "label":    "③ 과열 경계 (Overheating Warning)",
        "weights":  {"QLD": 0.20, "RSSB": 0.18, "EDV": 0.08,
                     "CTA": 0.10, "KMLM": 0.13, "RSSY": 0.10,
                     "GDE": 0.13, "AVUV": 0.08},
        "triggers": ["AAII Bull-Bear +30% 이상", "BofA FMS 현금 3.5% 이하"],
    },
    "inflation_early": {
        "label":    "④ 인플레 초입 (Inflation Early)",
        "weights":  {"QLD": 0.15, "RSSB": 0.17, "EDV": 0.06,
                     "CTA": 0.12, "KMLM": 0.15, "RSSY": 0.10,
                     "GDE": 0.15, "AVUV": 0.10},
        "triggers": ["PPI 4% 돌파", "WTI 1M +10~15%", "TLT·SPY 동반 1M 마이너스"],
    },
    "inflation_entrenched": {
        "label":    "⑤ 인플레 심화 (Inflation Entrenched)",
        "weights":  {"QLD": 0.12, "RSSB": 0.12, "EDV": 0.05,
                     "CTA": 0.13, "KMLM": 0.20, "RSSY": 0.10,
                     "GDE": 0.20, "AVUV": 0.08},
        "triggers": ["DFII10 2.0% 돌파", "BEI 2.7% 이상", "MOVE 115 발동"],
    },
    "stagflation_early": {
        "label":    "⑥ 스태그 초입 (Stagflation Early) ← 2026.04 현재",
        "weights":  {"QLD": 0.15, "RSSB": 0.15, "EDV": 0.08,
                     "CTA": 0.12, "KMLM": 0.18, "RSSY": 0.12,
                     "GDE": 0.15, "AVUV": 0.05},
        "triggers": ["WTI +15% 충격", "ISM 제조 50~53 둔화", "HY 3~4% 안정"],
    },
    "stagflation_deep": {
        "label":    "⑦ 스태그 심화 (Stagflation Deep)",
        "weights":  {"QLD": 0.10, "RSSB": 0.10, "EDV": 0.08,
                     "CTA": 0.15, "KMLM": 0.20, "RSSY": 0.12,
                     "GDE": 0.18, "AVUV": 0.07},
        "triggers": ["ICSA 280K 이상", "HY 4.0% 이상", "ISM 47 이하"],
    },
    "recession": {
        "label":    "⑧ 침체 확정 (Deflation/Recession)",
        "weights":  {"QLD": 0.10, "RSSB": 0.12, "EDV": 0.20,
                     "CTA": 0.15, "KMLM": 0.12, "RSSY": 0.08,
                     "GDE": 0.12, "AVUV": 0.11},
        "triggers": ["샴룰 0.5 이상", "HY 5.0% 이상", "INDPRO_YOY 음수 지속"],
    },
}
