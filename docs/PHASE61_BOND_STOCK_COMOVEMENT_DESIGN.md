# Phase 61 — 채권 방어 레짐 연구·연동 설계

2026-11-05 원본 대조: [W12 공식 원본/기존 proxy 차이](BOND_SOURCE_REVIEW_20261105.md).
아래는 구현 당시 설계/이력이며 현재 SPY·FRED 근사 계산을 공식 exact 재현으로 인증하지 않는다.
공식 일별 원천/lag·수익률/분기 라벨 대조가 남고, 이번 조사로 정책/목표/권한을 바꾸지 않는다.

> 상태: 구현된 연구 그림자 · 실제 주문 권한 없음
>
> 정책: `bond_defense_overlay_v1` / `RESEARCH_SHADOW` / `orders_enabled=false`
>
> 생산 정책: `legacy_v5` 유지 · 목적지: `adaptive_growth_v2` M0 유지

## 1. 결론

명목 국채를 항상 방어자산으로 간주하면 안 된다. 채권의 주식 헤지 역할은 인플레
충격, 실질금리 충격, 통화정책 반응의 조합에 따라 부호가 바뀐다. 그러나 주식-채권
beta만으로 EDV 비중을 결정하는 것도 위험하다. beta가 음수인 날이 많아도 금리의
수준이 빠르게 오르면 장기채 총수익은 크게 하락할 수 있기 때문이다.

따라서 시스템은 다음 두 질문을 분리한다.

1. 채권 수익이 주식과 반대로 움직이는가: 동행성/헤지 역할
2. 채권 자체 가격이 금리 상승으로 손상되는가: 듀레이션 스트레스

둘을 결합해 `DEFENSE_AVAILABLE`, `BASE_MIXED`, `DURATION_STRESS`,
`DEFENSE_IMPAIRED` 네 연구 상태를 만든다. 현재 v2의 실제 밴드는 바꾸지 않으며,
상태별 비중은 승격 전 그림자 목표다.

## 2. 연구 근거

### 2.1 핵심 논문

- John Y. Campbell, Carolin Pflueger, Luis M. Viceira,
  [Bond-Stock Comovements](https://campbell.scholars.harvard.edu/sites/g/files/omnuum5881/files/2026-02/CampbellPfluegerViceira_ARFE_20260206.pdf)
- [NBER Working Paper 34323](https://www.nber.org/papers/w34323)
- [저자 공식 재현 자료](https://cpflueger.github.io/carolinpflueger_repository/Figures_data_20260522.xlsx)
- Carolin Pflueger,
  [Back to the 1980s or Not? The Drivers of Inflation and Real Risks in Treasury Bonds](https://cpflueger.github.io/carolinpflueger_repository/Pflueger1980s_20250206.pdf)

논문과 공식 자료에서 확인한 운용 함의는 다음과 같다.

- bond-stock beta가 음수이면 채권이 주식 하락의 헤지로 작동하고, 양수이면 같은
  위험자산처럼 움직인다.
- 명목 beta는 실질금리 구성요소와 기대인플레 구성요소로 분해할 수 있다.
- 공급 충격의 변동성과 공격적인 인플레 대응 통화정책이 함께 존재할 때 1980년대형
  양의 동행성이 강화된다. 어느 한쪽만으로는 충분하지 않다.
- beta는 시장이 예상하는 미래 충격 조합을 반영하므로 현재 CPI 한 점과 동일하지 않다.
- 위험회피는 beta의 절댓값과 flight-to-safety를 키울 수 있으나 부호를 단독 결정하지
  않는다.
- 팬데믹 뒤에는 먼저 실질 구성요소가 양으로 바뀌고, 기대인플레 구성요소의 지속적
  양전환은 더 늦게 나타났다. 따라서 `실질 훼손`과 `완전 무력화`를 구분해야 한다.

## 3. 현재 proxy 계산식 — 공식 exact 재현 미인증

### 3.1 일별 수익률

공통 관측일에서만 계산한다. FRED 휴일 결측을 전일 값으로 채우지 않는다.

```text
stock_return_pct(t) = 100 × (SPY(t) / SPY(t-1) - 1)
bond_return_pct(t)  = -10 × (yield_pct(t) - yield_pct(t-1))
```

10년 명목금리는 DGS10, 10년 실질금리는 DFII10, 10년 기대인플레는 T10YIE를 쓴다.
90개 공통관측 창에서 절편을 포함한 OLS를 계산하고 HC1 robust 표준오차를 남긴다.

```text
bond_return_pct = alpha + beta × stock_return_pct + error
```

### 3.2 구조 판정과 nowcast

- nowcast: 최신 90공통관측 beta
- 구조 판정: 완료 분기 말 beta의 후행 12분기 평균
- 최소 구조 관측: 완료 분기 6개
- 현재 미완료 분기 값은 구조 평균에 넣지 않고 nowcast로만 사용
- 구조와 nowcast 부호가 완충대 밖에서 충돌하면 `BASE_MIXED`로 보수화

계산에 사용하는 실질 구성요소 분해는 다음 식이다.

```text
real_component_beta = nominal_beta - inflation_expectation_beta
```

DFII10을 직접 사용한 real beta는 교차검증 값이다. 두 값의 차이가 0.15를 넘으면
건강 경고를 낸다.

## 4. 상태 판정

0 부근 추정 잡음을 피하기 위해 명목 beta에 ±0.05 완충대를, 구성요소에 +0.02
양전환 기준을 둔다.

| 동행성 상태 | 구조 조건 | 해석 |
|---|---|---|
| `DEFENSIVE_CONFIRMED` | 명목 beta ≤ -0.05 | 주식 하락 헤지 가능 |
| `REAL_RATE_IMPAIRED` | 명목 ≥ +0.05, 실질 ≥ +0.02, 인플레 미양전환 | 실질금리/정책 충격이 채권 방어력 약화 |
| `INFLATION_IMPAIRED` | 명목 ≥ +0.05, 인플레 ≥ +0.02 | 인플레 충격이 주식·채권을 함께 압박 |
| `FULLY_IMPAIRED` | 명목 ≥ +0.05, 실질·인플레 모두 ≥ +0.02 | 1980년대형 위험 동행에 가까움 |
| `MIXED_TRANSITION` | 그 외 | 0 부근 또는 전환 중 |

듀레이션 스트레스는 별도로 판정한다.

| 단계 | 조건 |
|---|---|
| 정상 | 아래 조건 없음 |
| 주의 | 실질금리 63일 +0.25%p, MOVE 105 이상, TLT 1개월 -3% 이하 중 하나 |
| 심각 | 실질금리 63일 +0.50%p 또는 MOVE 115 이상이면서 TLT 1개월 음수 |

최종 연구 상태는 다음과 같다.

- `DEFENSE_AVAILABLE`: 방어 beta 확인 + 듀레이션 정상
- `DURATION_STRESS`: 실질 구성요소 양전환 또는 가격 스트레스 주의/심각
- `DEFENSE_IMPAIRED`: 기대인플레 구성요소가 포함된 양의 동행성
- `BASE_MIXED`: 0 부근, 구조/nowcast 충돌, 기타 불확실 상태
- `BLOCKED_DATA`: 최신 성공 표지나 필수 지표 부족

## 5. 상태별 연구 목표

조정 대상은 채권·인플레·추세 방어 역할과 직접 연결된 RSSB, EDV, GDE, KMLM이다.
AVUV 8%, CTA 5%, RSSY 6%는 이 오버레이에서 고정한다.

| 최종 상태 | RSSB | EDV | GDE | KMLM | 네 자산 합계 | 영구 코어 합계 |
|---|---:|---:|---:|---:|---:|---:|
| 방어 가능 | 11% | 9% | 6% | 5% | 31% | 50% |
| 혼합·전환 | 10% | 7% | 8% | 6% | 31% | 50% |
| 듀레이션 압박 | 9% | 5.5% | 9% | 7.5% | 31% | 50% |
| 방어 무력화 | 8% | 5% | 10% | 8% | 31% | 50% |

설계 제약:

- 모든 목표가 adaptive v2의 기존 Hard Floor/Cap 안에 있다.
- GDE+KMLM은 최대 18%로 기존 인플레 그룹 상한 19%를 넘지 않는다.
- RSSB의 주식 적층과 GDE의 주식 적층이 있어 단순 채권↔현금 교환으로 만들지 않는다.
- EDV는 방어 가능 상태에서도 Hard Cap 10% 아래 9%까지만 둔다.
- CTA의 검증 상태와 Hard Floor 0%는 이 오버레이가 변경하지 않는다.
- QLD·QQQM+위성·현금의 Green/Amber/Orange/Red 상태표도 변경하지 않는다.

## 6. 2026-08-22 구현 검증 시점 결과

DB에 쓰지 않은 실제 수집 경로 검증에서 공통 관측일은 2026-08-20이었다.

| 지표 | 값 |
|---|---:|
| 명목 beta 90일 | +0.287 |
| 명목 beta 완료분기 3년 | +0.104 |
| 실질 구성요소 완료분기 3년 | +0.120 |
| 기대인플레 구성요소 완료분기 3년 | -0.017 |
| 실질금리 63거래일 변화 | +0.22%p |
| 공통 수준 관측 수 | 1,245 |
| 완료 분기 수 | 12 |

판정은 `REAL_RATE_IMPAIRED → DURATION_STRESS`다. 기대인플레 구성요소의 구조
평균이 아직 음수이므로 `FULLY_IMPAIRED`나 `DEFENSE_IMPAIRED`로 부르지 않는다.
그림자 목표는 RSSB 9%, EDV 5.5%, GDE 9%, KMLM 7.5%다. 이 숫자는 현재 주문
지시가 아니며 새 데이터 수집 때 다시 계산된다.

## 7. 시스템 연결과 실패 계약

### 수집

- Yahoo SPY 5년 종가
- FRED DGS10, DFII10, T10YIE 각 최대 1,400관측
- 계산 성공 시 beta·분기수·실질금리 변화·재현 차이를 `market_indicators`에 저장
- 모든 행은 `indicator_meta`에 원천, 실제 관측일, run ID, 재현 버전을 저장
- 실패 시 그날 `BOND_REGIME_DATA_READY=0`을 저장하고 collection stage를
  `degraded`로 기록

마지막 항목 때문에 전날 성공 beta가 오늘 성공처럼 보일 수 없다.

### 화면·AI

- 전략·전술 화면: 현재 채권 역할, 세 구성 beta, 듀레이션 스트레스, 연구 목표 표시
- 시스템 건강: 이력 없음, 최신 수집 실패, ready와 필수행 불일치를 WARN
- OperationsSnapshot과 DecisionPacket: 같은 `bond_defense_regime` 객체 전달
- ASK/Codex: 설명은 가능하지만 `authority=RESEARCH_SHADOW`, `orders_enabled=false`
- canonical M1과 주문 계산기는 기존 v2 목표를 계속 사용

## 8. 기존 연구와의 관계

- Phase 31 위기유형 CNC는 2022 DoD 검증을 통과하지 못해 생산 승격되지 않았다.
- Phase 33 DHH는 corr63 대비 독립 OOS 개선을 증명하지 못해 생산 승격되지 않았다.
- Phase 61은 두 결과를 성공으로 재해석하지 않는다. 공식 장기 금리·주식 자료로
  별도의 동행성 분해를 관찰하고, 기존 MOVE/corr 신호보다 나은지 다시 비교한다.
- beta 상태만으로 매도하거나 EDV를 강제 복원하지 않는다.

## 9. 승격 관문

다음을 모두 통과하기 전 실제 v2 정책을 바꾸지 않는다.

1. 공식 workbook의 역사 시점에 대한 자동 재현 오차 검사
2. 252거래일 이상 그림자 기록
3. 인플레·디플레·정책 충격의 서로 다른 독립 에피소드
4. 정적 v2와 기존 corr63/MOVE를 상대로 한 no-lookahead walk-forward/OOS
5. 수수료·세금·회전율 포함 뒤 MDD·회복기간·적립식 성장의 비열화 없음
6. 목표표·밴드·AI·화면 golden replay
7. 사용자의 명시 승인과 새 목적지 정책 버전

자동 승격은 금지한다. 관문 실패 시 연구 오버레이를 유지·수정·폐기할 뿐 현재
주문 권위를 바꾸지 않는다.
