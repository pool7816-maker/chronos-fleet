# ══════════════════════════════════════════════════════════════════════
# 크로노스 함대 — 전체 설정 파일 (config.py)
#
# 이 파일 하나에서 시스템 전체 설정을 관리합니다.
# 새 지표 추가, BM 변경, 판정 기준 수정은 모두 여기서만 하면 됩니다.
#
# 변경 이력:
#   2026-04-03  [add] CORR_RULES — 자산별 SPY 상관계수 판정 기준 추가
#               [add] CORR_GROUP — 티커별 그룹 매핑 추가
#               [add] PORTFOLIO_TICKERS — RSSY weight=0.10 유지 확정
#                     (63일 -0.788 독립성 확인, 252일 모니터링 대상 등록)
# ══════════════════════════════════════════════════════════════════════

import os

# ──────────────────────────────────────────────
# 경로 설정
# ──────────────────────────────────────────────

# 프로젝트 루트 경로 (이 파일 기준 자동 계산)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 데이터 저장 경로
DATA_DIR = os.path.join(BASE_DIR, "data")

# SQLite DB 파일 경로
DB_PATH = os.path.join(DATA_DIR, "chronos.db")

# ──────────────────────────────────────────────
# API 키
# ──────────────────────────────────────────────

FRED_API_KEY = "781ade29cc42321776d8baae93768d2e"

# ──────────────────────────────────────────────
# 시간대 설정
# ──────────────────────────────────────────────

TIMEZONE = "Asia/Seoul"

# ──────────────────────────────────────────────
# FRED 자동 수집 지표
# keyword  : DB 저장 키 (영문, 공백 없이)
# series   : FRED 시리즈 ID
# limit    : 최근 몇 개 가져올지 (후행 지표는 5로 설정)
# label_kr : 한국어 이름 (화면 표시용)
# ──────────────────────────────────────────────

FRED_INDICATORS = [
    {"keyword": "HY_SPREAD",  "series": "BAMLH0A0HYM2", "limit": 1, "label_kr": "하이일드 스프레드"},
    {"keyword": "IG_SPREAD",  "series": "BAMLC0A0CM",   "limit": 1, "label_kr": "IG 스프레드"},
    {"keyword": "STLFSI4",    "series": "STLFSI4",       "limit": 1, "label_kr": "금융스트레스지수"},
    {"keyword": "SAHM_RULE",  "series": "SAHMREALTIME",  "limit": 5, "label_kr": "샴 룰"},
    {"keyword": "T10Y2Y",     "series": "T10Y2Y",        "limit": 5, "label_kr": "장단기 금리차"},
    {"keyword": "T10YIE",     "series": "T10YIE",        "limit": 1, "label_kr": "기대인플레이션"},
    {"keyword": "UMCSENT",    "series": "UMCSENT",       "limit": 1, "label_kr": "소비자심리"},
]

# ──────────────────────────────────────────────
# Yahoo Finance 시장 지표 티커
# keyword  : DB 저장 키
# ticker   : Yahoo Finance 티커
# label_kr : 한국어 이름
# ──────────────────────────────────────────────

MARKET_TICKERS = [
    {"keyword": "VIX",     "ticker": "^VIX",     "label_kr": "공포지수"},
    {"keyword": "VXN",     "ticker": "^VXN",     "label_kr": "나스닥 변동성"},
    {"keyword": "MOVE",    "ticker": "^MOVE",    "label_kr": "국채 변동성"},
    {"keyword": "TNX",     "ticker": "^TNX",     "label_kr": "미국 10년물"},
    {"keyword": "NDX",     "ticker": "^NDX",     "label_kr": "나스닥 100"},
    {"keyword": "INX",     "ticker": "^GSPC",    "label_kr": "S&P 500"},
    {"keyword": "RUT",     "ticker": "^RUT",     "label_kr": "러셀 2000"},
    {"keyword": "SOXX",    "ticker": "SOXX",     "label_kr": "필라델피아 반도체"},
    {"keyword": "USD/KRW", "ticker": "KRW=X",    "label_kr": "원달러 환율"},
    {"keyword": "DXY",     "ticker": "DX-Y.NYB", "label_kr": "달러 인덱스"},
    {"keyword": "GLD",     "ticker": "GLD",      "label_kr": "금 ETF"},
    {"keyword": "CPER",    "ticker": "CPER",     "label_kr": "구리 ETF"},
    {"keyword": "TLT",     "ticker": "TLT",      "label_kr": "장기채 ETF"},
    {"keyword": "WTI",     "ticker": "CL=F",     "label_kr": "국제유가"},
    {"keyword": "HYG",     "ticker": "HYG",      "label_kr": "하이일드 채권"},
]

# ──────────────────────────────────────────────
# 포트폴리오 ETF (v5.0 구성 + 참고용)
# weight : 목표 비중 (0~1). 0이면 모니터링만
# label_kr : 한국어 이름
# ──────────────────────────────────────────────

PORTFOLIO_TICKERS = [
    {"ticker": "QLD",  "weight": 0.20, "label_kr": "나스닥 2x 레버리지"},
    {"ticker": "RSSB", "weight": 0.20, "label_kr": "주식+채권 스태킹"},
    {"ticker": "EDV",  "weight": 0.10, "label_kr": "초장기 국채"},
    {"ticker": "RSSY", "weight": 0.10, "label_kr": "캐리"},
    {"ticker": "KMLM", "weight": 0.10, "label_kr": "추세추종"},
    {"ticker": "CTA",  "weight": 0.10, "label_kr": "추세추종+캐리"},
    {"ticker": "GDE",  "weight": 0.10, "label_kr": "주식+금"},
    {"ticker": "AVUV", "weight": 0.10, "label_kr": "소형가치주"},
    # 모니터링 전용 (비중 0)
    {"ticker": "QQQ",  "weight": 0.00, "label_kr": "나스닥 100"},
    {"ticker": "SPY",  "weight": 0.00, "label_kr": "S&P500"},
    {"ticker": "RSP",  "weight": 0.00, "label_kr": "동일가중 S&P500"},
    {"ticker": "SGOV", "weight": 0.00, "label_kr": "단기채 (파킹)"},
    {"ticker": "RSST", "weight": 0.00, "label_kr": "주식+추세추종 (구 보유)"},
    {"ticker": "QUAL", "weight": 0.00, "label_kr": "대형우량주"},
]

# 자산별 SPY 롤링 상관계수 판정 기준
CORR_RULES = {
    "stacking": {   # RSSB, GDE, RSST — 주식 내장형 (스태킹 구조)
        "normal":   (0.40, 0.85),
        "caution":  (0.85, 0.90),   # 초과 시 경계
        "danger_hi": 0.90,
        "danger_lo": 0.40,
    },
    "alternative": {  # KMLM, RSSY, CTA — 순수 대체
        "normal_max": 0.20,
        "caution":    (0.20, 0.40),
        "danger_hi":  0.40,
    },
    "regime_dependent": {  # EDV
        "note": "레짐 판단 필요 — 단순 수치 기준 없음"
    },
}

# 티커별 그룹 매핑
CORR_GROUP = {
    "RSSB": "stacking",
    "GDE":  "stacking",
    "RSST": "stacking",   # ← 추가. S&P500 100% + MF 100% 스태킹 자산
    "KMLM": "alternative",
    "RSSY": "alternative",
    "CTA":  "alternative",
    "EDV":  "regime_dependent",
    "QLD":  "stacking",   # 레버리지 주식, 참고용
    "AVUV": "stacking",   # 소형가치, 참고용
}

# ──────────────────────────────────────────────
# BM (벤치마크) 설정
# name     : BM 이름
# tickers  : 티커와 비중 딕셔너리
# label_kr : 설명
# ──────────────────────────────────────────────

BENCHMARKS = [
    {
        "name": "SPY_BM",
        "tickers": {"SPY": 1.0},
        "label_kr": "적립식 S&P500 (SPY 100%)",
        "color": "#378ADD",   # 차트 색상
    },
    {
        "name": "QQQ_BM",
        "tickers": {"QQQ": 1.0},
        "label_kr": "적립식 나스닥 (QQQ 100%)",
        "color": "#1D9E75",
    },
    {
        "name": "6040_BM",
        "tickers": {"SPY": 0.6, "TLT": 0.4},
        "label_kr": "60/40 전통 분산 (SPY 60 + TLT 40)",
        "color": "#BA7517",
    },
]

# ──────────────────────────────────────────────
# 히스테리시스 버퍼 판정 기준
# keyword   : DB 저장 키 (시장 지표와 동일)
# direction : "above" = 올라갈수록 위험 / "below" = 내려갈수록 위험
# tiers     : 판정 단계 (enter=진입 기준, exit=탈출 기준)
# normal    : 정상 판정 텍스트
# label_kr  : 한국어 이름
# ──────────────────────────────────────────────

BUFFER_INDICATORS = [
    {
        "keyword": "VIX", "label_kr": "공포지수", "direction": "above",
        "tiers": [
            {"label": "🔴 위험",  "enter": 30, "exit": 27},
            {"label": "🟡 주의",  "enter": 20, "exit": 18},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "MOVE", "label_kr": "국채변동성", "direction": "above",
        "tiers": [
            {"label": "🔴 급등",  "enter": 140, "exit": 125},
            {"label": "🟡 주의",  "enter": 120, "exit": 110},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "SKEW", "label_kr": "블랙스완", "direction": "above",
        "tiers": [
            {"label": "🔴 위험",  "enter": 145, "exit": 140},
            {"label": "🟡 주의",  "enter": 130, "exit": 125},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "SAHM_RULE", "label_kr": "샴 룰", "direction": "above",
        "tiers": [
            {"label": "🔴 침체",  "enter": 0.50, "exit": 0.43},
            {"label": "🟡 경계",  "enter": 0.30, "exit": 0.25},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "COPPER_GOLD_RATIO", "label_kr": "구리/금 비율", "direction": "below",
        "tiers": [
            {"label": "🔴 위축",  "enter": 0.0010, "exit": 0.0012},
            {"label": "🟡 둔화",  "enter": 0.0013, "exit": 0.0015},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "HY_SPREAD", "label_kr": "HY 스프레드", "direction": "above",
        "tiers": [
            {"label": "🔴 위험",  "enter": 5.0, "exit": 4.5},
            {"label": "🟡 주의",  "enter": 4.0, "exit": 3.7},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "UMCSENT", "label_kr": "소비자심리", "direction": "below",
        "tiers": [
            {"label": "🔴 위축",  "enter": 55, "exit": 58},
            {"label": "🟡 둔화",  "enter": 60, "exit": 63},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "TNX", "label_kr": "10년물 금리", "direction": "above",
        "tiers": [
            {"label": "🔴 위험",  "enter": 4.5, "exit": 4.3},
            {"label": "🟡 주의",  "enter": 4.0, "exit": 3.8},
        ],
        "normal": "🟢 정상"
    },
    {
        "keyword": "USDKRW_ZSCORE", "label_kr": "환율 Z-Score", "direction": "above",
        "tiers": [
            {"label": "🔴 위험",  "enter": 2.0, "exit": 1.7},
            {"label": "🟡 주의",  "enter": 1.5, "exit": 1.2},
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
            {"label": "🔴 위험",  "enter": 2.0, "exit": 1.5},
            {"label": "🟡 경계",  "enter": 1.0, "exit": 0.7},
        ],
        "normal": "🟢 정상"
    },
]

# ──────────────────────────────────────────────
# 수동 입력 지표 정의
# keyword      : DB 저장 키
# label_kr     : 화면 표시 이름
# frequency    : "weekly" 또는 "monthly"
# description  : 입력 안내 문구
# ──────────────────────────────────────────────

MANUAL_INDICATORS = [
    {
        "keyword": "Bull-Bear Spread",
        "label_kr": "AAII 투자자 심리 (Bull-Bear)",
        "frequency": "weekly",
        "description": "AAII.com → Sentiment Survey → Bullish% - Bearish%",
    },
    {
        "keyword": "ISM 제조업 PMI",
        "label_kr": "ISM 제조업 PMI",
        "frequency": "monthly",
        "description": "매월 첫째 주 수요일 발표. ismworld.org",
    },
    {
        "keyword": "ISM_SERVICES",
        "label_kr": "ISM 서비스업 PMI",
        "frequency": "monthly",
        "description": "매월 첫째 주 금요일 발표. ismworld.org",
    },
    {
        "keyword": "BofA_FMS_CASH",
        "label_kr": "BofA FMS 현금 비중",
        "frequency": "monthly",
        "description": "매월 셋째 주 화요일 발표. BofA Global Research",
    },
]

# ──────────────────────────────────────────────
# QQQ SMA 격발 판정 설정
# ──────────────────────────────────────────────

QQQ_SMA_PERIOD = 20          # 이동평균 기간 (일)
QQQ_CONSEC_REQUIRED = 3      # 연속 안착 필요 일수
VIX_CRUSH_THRESHOLD = 25     # VIX 크러시 즉시 격발 기준

# ──────────────────────────────────────────────
# MDD 프로토콜 기준
# ──────────────────────────────────────────────

MDD_LEVELS = {
    "level1": -0.10,   # -10%: Level 1 전시체제
    "level2": -0.20,   # -20%: Level 2
    "level3": -0.30,   # -30%: Level 3
    "level4": -0.40,   # -40%: Level 4 (최대 딥바이)
}

# ──────────────────────────────────────────────
# 세금 설정
# ──────────────────────────────────────────────

TAX_RATE = 0.22              # 해외주식 양도세율 22%
TAX_DEDUCTION = 2_500_000   # 기본공제 250만원 (원)

# ──────────────────────────────────────────────
# Streamlit 페이지 설정
# 페이지 순서 변경이나 추가는 여기서만 수정하면 됩니다.
# ──────────────────────────────────────────────

PAGES = [
    {"id": "dashboard",   "label": "📊 현재 전황판",          "file": "pages/01_dashboard.py"},
    {"id": "manual_input","label": "✏️ 수동 입력",            "file": "pages/02_manual_input.py"},
    {"id": "history",     "label": "📅 과거 기록",            "file": "pages/03_history.py"},
    {"id": "trades",      "label": "💼 매매 달력",            "file": "pages/04_trades.py"},
    {"id": "comparison",  "label": "⚖️ BM 성과 비교",         "file": "pages/05_comparison.py"},
    {"id": "backtest",    "label": "🧪 백테스트",             "file": "pages/06_backtest.py"},
    {"id": "ai_analysis", "label": "🤖 AI 분석",              "file": "pages/07_ai_analysis.py"},
]


# ──────────────────────────────────────────────
# 파생 지표 판정 기준
# (자동 계산되는 지표 — FRED·Yahoo 조합)
# ──────────────────────────────────────────────

DERIVED_INDICATORS = [
    {
        "keyword": "REAL_RATE",
        "label_kr": "실질금리 (TNX - T10YIE)",
        "description": "10년 명목금리 - 기대인플레이션. 주식 할인율 압력",
        "tiers": [
            {"label": "🔴 위험",  "min": 2.5,  "max": None},
            {"label": "🟡 주의",  "min": 1.5,  "max": 2.5},
            {"label": "🟢 중립",  "min": 0.0,  "max": 1.5},
            {"label": "🟢 완화",  "min": None, "max": 0.0},
        ],
    },
    {
        "keyword": "HY_IG_SPREAD",
        "label_kr": "HY-IG 스프레드 (정크 프리미엄)",
        "description": "HY 스프레드 - IG 스프레드. 스트레스 진원지 파악",
        "tiers": [
            {"label": "🔴 위험",  "min": 3.5,  "max": None},
            {"label": "🟡 경계",  "min": 2.5,  "max": 3.5},
            {"label": "🟢 정상",  "min": None, "max": 2.5},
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
# 환율 Z-Score 계산 설정
# 과거 N일 평균/표준편차 기준으로 현재 환율 위치 계산
# ──────────────────────────────────────────────

USDKRW_ZSCORE_WINDOW = 252   # 1년(252 거래일) 기준

# ──────────────────────────────────────────────
# VIX 이동평균 설정
# ──────────────────────────────────────────────

VIX_MA_PERIOD = 5   # VIX 5일 평균