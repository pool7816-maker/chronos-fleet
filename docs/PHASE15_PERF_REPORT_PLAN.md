# Phase 15 — 함대 성과 리포트 (QuantStats) 작업 계획서

> 작성: 2026-06-01 / 기준: Tier 1 업그레이드 (QuantStats)
> 목적: 이미 보유한 portfolio_daily_state 를 표준 성과 리포트(누적곡선/MDD/
>       월별 히트맵/Sharpe 등 + SPY·QQQ 벤치마크)로 변환. **운영 룰 무수정.**

## 0. 정찰로 확인된 사실 (설계 제약)

| 사실 | 근거 | 설계 영향 |
|---|---|---|
| portfolio_daily_state 25일치 (2026-05-08~06-01) | DB 조회 | Sharpe 등은 ~11월 신뢰. 곡선·비교는 지금 의미 |
| 주말 daily_ret_pct=0.0 | QLD 시계열 | **거래일 필터 필수** (0 수익일 제거 or 영업일만) |
| 자산별 행만 존재, 포트폴리오 전체 일별수익 컬럼 없음 | 스키마 | Σ(weight×ret) **합성 필요** |
| portfolio_etf 가격은 2026-04-03부터만 (56일) | DB 조회 | DB만으론 백필 불가 → yfinance 필요 |
| 위성 4종 실재 (CRWD/GOOGL/ISRG/NVDA, is_satellite=1) | DB 조회 | 위성 포함/제외 토글 필요 (가설 아닌 현실) |
| trades 35개 티커 들고남 (2024~, 전략 3~4회 대전환) | trades 조회 | **종목교체는 일상** → 티커 비의존 설계 필수 |

## 1. 핵심 설계 원칙 (종목교체·위성 대응)

사령관님 질문 "위성/종목교체 시 뭐가 필요한가"에 대한 답:

**① 티커에 의존하지 않는다 (가장 중요).**
- 리포트는 개별 티커가 아니라 **포트폴리오 전체 일별 수익률 1개 시계열**로 계산.
- `daily_portfolio_return = Σ(weight_pct_i × daily_ret_pct_i) / 100` (그날 존재하는 자산 전체 합산).
- → QLD가 SPXL로 바뀌든, 위성이 NVDA→AMD로 바뀌든 **수익률 합성은 동일하게 동작**. 티커 목록 하드코딩 0.

**② 위성/코어 분리는 is_satellite 플래그로 (이미 존재).**
- 3가지 뷰 토글: `전체 / 코어만(is_satellite=0) / 위성만(is_satellite=1)`.
- 종목이 바뀌어도 플래그만 맞으면 자동 분류.

**③ 가중치 합이 100%가 아닌 날 정규화.**
- 현금(SGOV)·미배치분 때문에 Σweight ≠ 100 가능 → 합성 시 정규화 옵션.

**④ 데이터 길이 자동 게이팅.**
- 지표마다 최소 거래일 요구치 미달 시 "⚠️ N일 (목표 M일)" 경고, 충족 시 자동 노출.

## 2. 작업 단계

### 15-① analyzers/performance.py (신규) — 데이터 준비 계층
- `load_fleet_returns(scope="all"|"core"|"satellite", normalize=True) -> pd.Series`
  - portfolio_daily_state 읽어 일별 포트폴리오 수익률 시계열 반환.
  - 주말/0수익일 처리: 영업일(거래 가격 변동 있는 날)만. (전 자산 ret=0인 날 = 비거래일 제거)
  - 티커 비의존: 그날 존재하는 ticker 전부 weight×ret 합산.
- `load_benchmark_returns(ticker) -> pd.Series`
  - portfolio_etf 의 SPY/QQQ 종가 → 일별 수익률. (2026-04-03~ 보유분)
  - 부족 구간은 None (백필은 15-④ 옵션).
- `align(fleet, *benchmarks) -> pd.DataFrame` — 날짜 교집합 정렬.
- 순수 함수 + DB 읽기 전용 (쓰기 0). pytest 가능.

### 15-② pages/05_comparison.py 또는 06_backtest.py 에 "📊 성과 리포트" 섹션
- scope 토글(전체/코어/위성) + 벤치마크 선택(SPY/QQQ/둘다, 기본 둘다).
- 1차 화면(지금 의미 있음):
  - **누적수익 곡선**: 함대 vs SPY vs QQQ (rebase=100).
  - 기간 총수익 / 현재 MDD metric.
- 2차(데이터 게이팅):
  - QuantStats `qs.reports.metrics()` 표 — 길이 충족 지표만.
  - 충족 시 월별 히트맵·롤링 변동성.
- 게이팅 헬퍼: `_enough(days, need)` → 경고 캡션.

### 15-③ requirements + 의존성
- `quantstats` 설치 (pip). 미설치 시 페이지에서 친절 안내 + 곡선은 자체 plotly 로 폴백(quantstats 없이도 누적곡선은 보이게).
- ⚠️ quantstats 는 의존성이 다소 무거움(matplotlib 등) → 설치 실패 대비 폴백 필수.

### 15-④ (옵션) 과거 백필 — analyzers/backfill_daily_state.py
- **DB 가격이 2026-04-03부터뿐** → 그 이전은 yfinance 재조회 필요.
- `trades` 역산으로 일별 보유수량 재구성 + yfinance 종가 → 과거 portfolio_daily_state INSERT.
- ⚠️ 난점(정직히): ① 평단가/위성 역산 정확도, ② 35개 티커 상장폐지·합병 가격 공백,
  ③ 2024년 3배 레버리지(TMF/TQQQ/SOXL) 시절은 현 전략과 무관 → **백필 시작점을 2026-03(코어 전환) 이후로 제한 권장**.
- 별도 1회성 스크립트로 격리. 운영 경로 무영향. **15-① ~ ③ 먼저, 백필은 마지막.**

### 15-⑤ 테스트 tests/test_performance.py
- 합성 수익률 정확성(고정 fixture: 2자산 weight×ret → 기대 포트폴리오 수익).
- 티커 교체 시나리오(A자산 사라지고 B 등장) → 합성 안 깨짐.
- scope 필터(core/satellite) 정확성.
- 비거래일(전 자산 0) 제거 확인.
- 외부 API 무관 (temp_db fixture 재사용).

## 3. 권장 순서 & 일정 감각
```
지금: 15-① → 15-② 1차(곡선) → 15-③ 폴백 → 15-⑤ 테스트  (코어, 1회 작업)
      └ 곡선·비교는 25일치로도 즉시 의미.
자동: 매일 수집이 데이터 축적 → 7월 MDD / 8월 히트맵·변동성 / 11월 Sharpe 자동 활성.
옵션: 15-④ 백필 (2026-03 이후만) — 데이터 더 빨리 확보하고 싶을 때.
```

## 4. 지표별 신뢰 시점 (사령관 참고)
| 지표 | 신뢰 시점(현재 25일 기준) |
|---|---|
| 누적곡선·vs SPY/QQQ | 지금 |
| MDD | ~2026-07 |
| 월별 히트맵·롤링변동성 | ~2026-08 |
| Sharpe/Sortino/Calmar | ~2026-11 |
| 알파/베타 회귀 | ~2027-05 |

## 5. 절대 원칙
- 운영 룰(regime/action_items) 무수정. 리포트는 **읽기 전용**.
- 티커 하드코딩 금지 (종목교체 대응). is_satellite 플래그만 신뢰.
- quantstats 설치 실패해도 누적곡선은 폴백으로 보이게.
- 백필은 운영 경로와 격리된 1회성 스크립트.
