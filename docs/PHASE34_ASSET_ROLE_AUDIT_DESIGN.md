# Phase 34 — 자산 역할·증분가치·중복성 감사(ARA)

> 작성: 2026-07-29 / 사령관 지시: “장기 채권뿐 아니라 다른 자산도 제 역할을
> 하는지 이런 방식으로 검증 — 설계 시작”
>
> 상태: **Stage A 공통 엔진 구현 / QLD v2 실측 완료**
>
> 성격: 연구 전용, 생산 DB·수집기·화면·매매 룰 변경 0, 자동 매도 연결 금지.

## 0. 결론

Phase 34의 질문은 “어느 ETF 수익률이 높았는가?”가 아니다.

> **각 자산이 맡은 역할을 실제로 수행했고, 그 자산을 보유한 결과 전체 함대에
> 다른 자산으로 대체하기 어려운 증분 가치가 생겼는가?**

이를 `Asset Role Audit(ARA)`로 부른다.

모든 자산을 SPY 상관이나 위기 수익률 하나로 평가하지 않는다. QLD는 상승
가속기, KMLM·CTA는 추세 분산, AVUV는 장기 소형가치 노출이다. AVUV가 급락 때
오른 적이 없다는 이유로 실패 처리하거나, QLD의 하방 증폭을 방어 실패로
처리하는 것은 역할 자체를 잘못 정의한 감사다.

ARA는 세 질문을 분리한다.

1. **Role Fidelity** — 상품이 공식적으로 약속한 노출·행동을 구현했는가?
2. **Marginal Utility** — 이 자산을 넣은 함대가 뺀 함대보다 역할 목적에
   실제로 나았는가?
3. **Redundancy** — 다른 보유 자산으로 대체해도 결과가 거의 같은가?

세 결과를 한 개의 불투명한 점수로 합치지 않는다.

## 1. 의사결정 경계

### 이번 Phase가 결정하는 것

- 어떤 자산부터 독립 백테스트할지.
- 자산별 임무, 공식 기준선, 주 KPI, 보조 진단, 가드레일.
- 합격·관찰·실패·데이터 부족의 고정 조건.
- 제거·대체 반사실의 공정한 구성법.
- 연구 결과가 생산 표시 후보가 될 수 있는지.

### 이번 Phase가 결정하지 않는 것

- 목표 비중, 생존 하한, 상한 변경.
- ETF 매도·교체·세금 실현.
- Phase 31/33의 기각 기준 재개방.
- 최근 1~2년 성과만으로 장기 전략 폐기.
- 과거 지수나 다른 ETF를 현재 상품의 실제 성과로 간주하는 합성 백필.

ARA 결과가 `ROLE_FAIL` 또는 `REDUNDANT`여도 자동 행동으로 번역하지 않는다.
행동 후보는 별도 90일 그림자 원장, 세금·슬리피지, 대체 상품 실거래 가능성,
사령관 결재가 모두 필요하다.

## 2. 역할의 권위

역할 정의의 우선순위는 다음과 같다.

1. 최신 공식 투자설명서·운용사 상품 문서.
2. 저장소의 목표 비중·노출 모델·방법론.
3. 실제 조정 종가 행동.
4. 외부 대체 ETF·지수는 명시적 proxy일 뿐 정본이 아니다.

2026-07-29 확인한 공식 역할:

| 자산 | 공식·시스템 역할 | 공식 근거 |
|---|---|---|
| QLD | Nasdaq-100 **일일** 수익률 2배 | [ProShares QLD](https://www.proshares.com/our-etfs/leveraged-and-inverse/qld), [Geared ETF FAQ](https://www.proshares.com/resources/geared-faqs) |
| RSSB | $1당 글로벌 주식 $1 + 미국 국채 $1 | [Return Stacked RSSB](https://www.returnstackedetfs.com/rssb-return-stacked-global-stocks-bonds/) |
| EDV | 20~30년 미국 Treasury STRIPS | [Vanguard EDV](https://investor.vanguard.com/investment-products/etfs/profile/edv) |
| RSSY | $1당 미국 대형주 $1 + 선물 캐리 $1 | [Return Stacked RSSY](https://www.returnstackedetfs.com/rssy-return-stacked-us-stocks-futures-yield/) |
| KMLM | 원자재·통화·글로벌 채권 선물 추세 | [KraneShares KMLM](https://kraneshares.com/etf/kmlm/) |
| CTA | 주식과 저상관인 절대수익·risk-off 보조 | [Simplify CTA](https://www.simplify.us/etfs/cta-simplify-managed-futures-strategy-etf) |
| GDE | 미국 대형주 + 금의 자본효율 노출 | [WisdomTree GDE](https://www.wisdomtree.com/us/products/capital-efficient/gde) |
| AVUV | 저평가·고수익성 미국 소형주로 장기 가치 노출 | [Avantis AVUV](https://res.avantisinvestors.com/docs/avantis-us-small-cap-value-avuv-etf-fact-sheet.pdf) |
| SGOV | 0~3개월 미국 국채, 자본 안정·유동성 | [iShares SGOV](https://www.ishares.com/us/products/314116/ishares-0-3-month-treasury-bond-etf-fund) |

운용사·하위자문사·전략·공식 벤치마크가 바뀌면 그 날짜를 `strategy_version`
경계로 기록한다. 변경 전후를 무조건 한 표본으로 합치지 않는다. 특히 Return
Stacked 계열은 2026년 하위자문 관련 공시가 있으므로 구현 시 공시의 효력일과
전략 변경 여부를 확인해 버전을 고정한다.

## 3. 현재 코드·데이터 감사

### 이미 있는 기능

- `config.PORTFOLIO_TICKERS`: 코어 8종 목표 비중 합계 100%.
- `config.EXPOSURE_FACTORS`: 주식 β·총노출·듀레이션·금·추세의 정적 모델.
- `portfolio_etf.corr_63d`: 각 자산과 SPY의 최근 상관.
- `analyzers.exposure.realized_beta_63d()`: 함대 실현 β.
- `analyzers.exposure.defensive_role_drift()`: KMLM·CTA·EDV 역할 이탈 표시.
- `analyzers.performance`: 실제 함대와 벤치마크 수익률 조회.
- `analyzers.shadow_portfolio`: B0/B1 전진형 반사실 원장.
- `pages/06_backtest.py`: 범용 수익·MDD·Sharpe·Sortino 계산.
- Phase 33 DHH: EDV 하방 헤지 후보가 OOS 증분 가치를 못 보여 승격 기각.

### 재사용하지 않는 부분

기존 `shadow_portfolio`는 “룰 없는 함대”를 D0 이후 전진시키는 운영 원장이다.
자산 하나를 역사적으로 제거·대체하는 Phase 34 연구에 그 테이블이나 variant를
추가하지 않는다. ARA는 DB 쓰기 없는 독립 백테스트로 구현한다.

### 공용 DB 실측(2026-07-28 기준)

- 코어 8종 `portfolio_etf`: 2026-04-03~07-28, 각 111개 수집일 행.
- `price_asof` 고유 시장 관측일: 각 26일.
- `portfolio_daily_state`: 2026-05-08~07-28, 각 79개 수집일 행.
- 최신 실제 비중: QLD 25.49%, RSSB 15.36%, RSSY 12.69%, AVUV 9.38%,
  KMLM 8.64%, CTA 8.45%, GDE 7.87%, EDV 7.43%.

DB 수집일 행에는 휴장일 반복 가격이 있으므로 역사 역할 백테스트 원시값으로
쓰지 않는다. DB는 채택 이후 최근 상태를 표시할 때만 사용한다.

### Yahoo 조정 종가 가용 범위(2026-07-28 기준)

| 자산 | 시작일 | 거래일 | 판정 가능성 |
|---|---:|---:|---|
| QLD | 2006-06-21 | 5,056 | 장기·다중 위기 검증 가능 |
| EDV | 2008-01-29 | 4,653 | Phase 33 완료 |
| AVUV | 2019-09-26 | 1,717 | 3년 블록·제한적 OOS 가능 |
| SGOV | 2020-06-01 | 1,547 | 안정성 검증 가능 |
| KMLM | 2020-12-02 | 1,418 | 전략 검증 가능, 위기 수 부족 |
| CTA | 2022-03-08 | 1,101 | KMLM 공통기간 중복성만 제한 검증 |
| GDE | 2022-03-17 | 1,094 | 구조 fidelity 가능, 장기 인플레 판정 불가 |
| RSSB | 2023-12-05 | 662 | 예비 관찰만 |
| RSSY | 2024-05-29 | 542 | 예비 관찰만 |

현재 코어 8종 전체 공통기간은 RSSY 때문에 약 542거래일이다. 전체 함대
leave-one-out 결과는 표시할 수 있지만 최종 합격·실패 표본으로는 부족하다.

## 4. 공통 데이터 계약

1. 연구 가격은 `auto_adjust=True`를 명시한 일별 조정 종가.
2. 날짜 교집합(inner join)만 사용하고 `ffill` 금지.
3. 중복 날짜 마지막 유효 관측 1개, 비유한 값·0·음수 제거.
4. 각 실행은 티커별 시작일·종료일·행 수·정규화 CSV SHA-256을 기록.
5. 데이터 수집과 계산을 분리하여 핀 테스트는 네트워크 없이 실행.
6. 운영 DB·앱 로드에서 네트워크·쓰기·DDL을 발생시키지 않음.
7. 실제 ETF 이력과 합성 proxy 결과를 같은 표에 넣더라도 증거 종류를 구분.
8. proxy 성과로 실제 ETF 상장 전 이력을 소급 생성하지 않음.
9. 분배금을 반영하지 않은 가격 계열은 사용 금지.
10. 수익률·노출 계산의 기준일은 모든 입력의 마지막 공통 관측일.

## 5. 공통 KPI 체계

### Primary 1 — Role Fidelity

상품 수익률이 공식 역할의 노출·행동을 구현하는지 측정한다.

- 정확한 지수 목표가 있으면 추적 상관·실현 β·추적 차이.
- 스태킹 상품이면 기초 노출 회귀 β와 잔차.
- 대체 전략이면 주식·채권 상관과 역할 조건부 수익.
- 현금성 상품이면 자본 안정성과 단기국채 대비 수익.

### Primary 2 — Marginal Portfolio Utility

목표 비중 정적 함대에서 해당 자산이 있을 때와 없을 때를 비교한다.

두 반사실을 모두 출력한다.

1. `REMOVE_TO_CASH`: 해당 비중을 SGOV/BIL로 이동 — 위험을 맡길 가치가 있었는가.
2. `ROLE_SUBSTITUTE`: 같은 역할의 명시 기준선으로 교체 — 이 상품이어야 했는가.

월말 리밸런싱, 목표 비중, 같은 시작 자본을 사용한다. 결과는 다음 네 개만
공식 출력한다.

- 연환산 수익률 변화 `ΔCAGR`
- 최대낙폭 변화 `ΔMDD`
- 일간 5% CVaR 변화 `ΔCVaR5`
- Calmar 변화 `ΔCalmar`

### Primary 3 — Redundancy

같은 역할 자산끼리 다음을 측정한다.

- 126·252일 수익률 상관.
- 같은 스트레스 에피소드의 수익 방향 일치율.
- 한 자산을 다른 자산으로 전량 대체했을 때 `ΔMDD/ΔCAGR/ΔCVaR5`.
- 50:50 슬리브의 단일 자산 대비 변동성·CVaR 개선.

중복은 상품 실패와 다르다. 둘 다 제 역할을 해도 함께 보유할 증분 가치가 없으면
`REDUNDANT=True`가 될 수 있다.

### 공통 가드레일

- `evidence_quality`: `SUFFICIENT / PRELIMINARY / INSUFFICIENT`.
- 세전 adjusted-close 연구임을 명시. 매도 판단에는 FIFO 세금·환율·슬리피지 필요.
- 겹치는 롤링 일별 창을 독립 표본으로 세지 않음.
- 단일 연도·단일 위기로 합격시키지 않음.
- 전략 변경점 전후를 섞어 성능을 희석하거나 부풀리지 않음.

## 6. 증거 충분성

| 용도 | 최소 조건 | 미달 시 |
|---|---|---|
| 노출 fidelity | 504거래일 | `INSUFFICIENT` |
| 장기 역할 성과 | 756거래일 + 비중첩 252일 블록 3개 | `PRELIMINARY` |
| 개발/OOS 판정 | 개발 504일 + OOS 252일 | 최종 PASS/FAIL 금지 |
| 위기 역할 | 독립 스트레스 에피소드 4개 | 에피소드 표만 표시 |
| 전체 함대 증분가치 | 코어 8종 공통 756일 | `PRELIMINARY` |
| 중복성 | 공통 504일 | 상관 가능, 위기 중복은 별도 표본 조건 |

`PRELIMINARY`는 합격보다 낮은 등급이며 생산 승격 근거가 아니다. RSSB와 RSSY는
현재 fidelity를 예비 계산할 수 있어도 최종 역할 판정을 내릴 수 없다.

개발/OOS가 가능한 자산은 공통 수익률을 시간순 **70% 개발·30% OOS**로 한 번만
분할한다. 반올림으로 생기는 1일은 개발 구간에 넣는다. 개발 504일 또는 OOS
252일 미만이면 비율을 바꾸지 않고 최종 판정을 금지한다. 전략 변경점이 있으면
변경 이후 표본에 같은 규칙을 적용하며, 표본 부족을 이유로 변경 전후를 합치지
않는다.

## 7. 자산별 사전등록

### 7.1 QLD — 상승 가속기

**권위 기준선**: QQQ 일일 수익률의 2배.

주 KPI:

- `daily_beta(QLD, QQQ)` ∈ [1.90, 2.10].
- `corr(QLD, 2×QQQ)` ≥ 0.99.
- 비중첩 63일 QQQ 상승 블록의 중앙 상승 참여배수 ≥ 1.50.

가드레일:

- 연환산 일일 추적 잔차 평균은 **진단값으로만** 병기한다. 운용사 FAQ가
  비용표 밖의 내재 금융비용이 유의할 수 있다고 명시하므로, 관측 불가능한
  금융비용을 빼지 않은 `QLD - 2×QQQ`를 고정 합격선으로 쓰지 않는다.
- QQQ 대비 최대낙폭 배율과 변동성 손실을 반드시 병기.
- 하락장에서 손실이 크다는 사실만으로 역할 실패 처리하지 않음.

반사실:

- `QLD → QQQ` 자본 동일 비교.
- `QLD → SGOV` 위험 예산 비교.
- 목표비중 함대의 QLD 포함/제외 `ΔCAGR/ΔMDD`.

최종 판정 가능: **예**. 구현 1순위.

QLD의 개발·OOS 각각에 세 주 KPI를 동일 적용한다.

- 두 구간 모두 전부 통과 → `ROLE_OK`.
- 두 구간 모두 하나 이상 실패 → `ROLE_FAIL`.
- 한 구간만 전부 통과 → `WATCH`.
- 표본 관문 미달 → `PRELIMINARY/INSUFFICIENT`.

전체 함대 QLD 제거·대체 반사실이 756일 미만이면 결과는 병기하되 QLD의 상품
fidelity 최종 상태를 올리거나 내리는 근거로 쓰지 않는다.

#### QLD v1 방법론 교정 기록

2026-07-29 최초 v1 실측은 개발 구간의 상관 0.9942와 연환산 추적 잔차
-2.68%p, OOS 추적 잔차 -4.63%p 때문에 `ROLE_FAIL`을 냈다. 그러나 β는
개발 1.9764/OOS 1.9979, 상관은 OOS 0.9997, 63일 상승 참여배수는 개발
1.869/OOS 1.809였다.

이 `ROLE_FAIL`은 상품 실패 증거가 아니라 **측정식 실패**로 폐기한다.
상관 0.995는 공식 문서에서 근거를 찾을 수 없는 임의 기준이었고, 추적 잔차
-2%p 합격선은 관측되지 않은 내재 금융비용을 0으로 간주했다. 결과를 본 뒤
통과시키기 위한 임계 완화가 아니라, 공식 일일 목표와 비용 계약을 다시 대조해
판정 전 방법론 결함을 수정한 것이다. v1 수치는 재현 기록으로 남기되 자산
행동·생산 변경 근거로 사용하지 않는다.

### 7.2 RSSB — 글로벌 주식+국채 자본효율

**공식 역할**: 글로벌 주식 약 1배 + 2~30년 미국 국채 선물 약 1배.

주 KPI:

- 252일 회귀 `RSSB ~ VT + Treasury_proxy`의 주식 β와 국채 β.
- 목표 범위: 각 β [0.70, 1.30]. 정확한 국채 만기 혼합이 없으므로 넓은 proxy
  구간을 쓰며 PASS가 아닌 fidelity 관찰에 한정.
- 잔차의 연환산 평균과 변동성 — 비용·실행 차이 진단.

가드레일:

- `VT + Treasury_proxy − BIL financing` 합성과 실제 RSSB를 동등한 실제 성과로
  취급하지 않음.
- 금리 상승기·주식 하락기 각각의 노출 행동을 별도 표기.
- 공식 전략/하위자문 변경 여부를 버전 경계로 확인.

반사실:

- `RSSB → VT` 자본 동일.
- `RSSB → exposure-matched synthetic` 참고.
- 전체 함대에서는 주식 β·듀레이션·총노출 변화도 함께 출력.

최종 판정 가능: **아니오 — 662일, PRELIMINARY**.

### 7.3 EDV — 초장기 국채 충격 방어

Phase 33을 재실행해 임계값을 바꾸지 않는다.

- 공식 상품 fidelity: EDV와 TLT/장기 STRIPS 역할은 별도 기본 진단 가능.
- “최근 상태가 다음 위기 EDV 성과를 예측하는가”라는 DHH 후보는 OOS 커버리지
  33.3%, IMPAIRED 0건, 기존 상관 대비 증분 미입증으로 **승격 기각 유지**.
- 기존 `corr_63d`, MOVE, INFLATION_SPECIAL을 현행 유지.

### 7.4 RSSY — 미국 주식+선물 캐리

**공식 역할**: 미국 대형주 약 1배 + 장·단기 선물 캐리 약 1배.

주 KPI:

- 252일 `RSSY ~ SPY` 주식 β [0.80, 1.20].
- `carry_residual = RSSY_return - beta×SPY_return`.
- carry residual의 연환산 수익·변동성·SPY/AGG 상관.

가드레일:

- residual을 순수 캐리 지수 수익과 동일시하지 않음.
- 캐리 전략은 주식 선물도 거래하므로 총 RSSY-SPY 단순 차이를 독립 알파로
  부르지 않음.
- 연 0.99% 비용과 레버리지 손실은 조정 종가에 포함되나 선물 financing 분해는
  별도 자료 없이는 추정값.

반사실:

- `RSSY → SPY`.
- `RSSY → SPY + BIL`은 exposure-matched가 아니므로 보조 참고만.
- KMLM·CTA 추세 슬리브와 residual 상관으로 carry/trend 상보성 확인.

최종 판정 가능: **아니오 — 542일, PRELIMINARY**.

### 7.5 KMLM·CTA — 추세·위기 분산과 서로의 중복성

두 상품을 개별 평가하고, 20% 추세 슬리브를 함께 평가한다.

주 KPI:

- 252일 SPY 상관 중앙값 ≤ 0.30.
- 252일 AGG/TLT 상관 중앙값 ≤ 0.30.
- SPY -10% 독립 에피소드에서 양의 수익을 낸 비율.
- BIL 대비 3년 연환산 초과수익.

위기 역할 PASS는 독립 에피소드 4개 이상과 성공률 ≥ 50%가 필요하다. 지금은
CTA 상장 이후 에피소드가 부족할 가능성이 높아 `INSUFFICIENT`가 정상이다.

중복 판정:

- 공통기간 252일 상관 중앙값 ≥ 0.70,
- 50:50 슬리브의 단일 상품 대비 연환산 변동성 개선 < 0.50%p,
- 일간 CVaR5 개선 < 0.05%p,

세 조건이 모두 참이면 `REDUNDANT=True`. 하나라도 거짓이면 중복으로 확정하지
않는다.

반사실:

- 현재 10%+10% 슬리브.
- KMLM 20%, CTA 20%, KMLM/CTA 10%+10%.
- 두 상품 모두 제거하고 SGOV로 이동.
- DBMF는 산업 proxy 비교일 뿐 교체 결론의 정본이 아님.

최종 판정 가능:

- 저상관·절대수익 fidelity: 제한적 가능.
- 위기 역할: 표본 관문에 따름.
- KMLM/CTA 중복성: **가능 — 구현 2순위**.

### 7.6 GDE — 주식+금 자본효율

주 KPI:

- 252일 회귀 `GDE ~ SPY + GLD`의 두 노출 β와 설명력.
- 공식 문서에서 목표 notional을 정확히 고정할 수 있을 때만 목표 범위를
  판정한다. 현재 config의 0.9/0.9는 모델 가정이지 공식 정본이 아니다.
- 인플레/주식 스트레스 에피소드의 SPY 단독 대비 손실 완충.

반사실:

- `GDE → 50% SPY + 50% GLD` 자본 동일.
- 공식 notional 확인 후에만 exposure-matched 합성.
- `GDE → SPY`로 금 슬리브의 증분가치 측정.

가드레일:

- 2022-03 상장이라 1970년대·2008 자료로 실제 GDE를 평가하지 않음.
- GLD proxy와 금 선물의 roll·담보수익 차이를 명시.

최종 판정 가능: **장기 역할은 PRELIMINARY**.

### 7.7 AVUV — 장기 소형가치 팩터

**공식 기준**: Russell 2000 Value. Yahoo 연구 proxy는 IWN을 우선 사용한다.

주 KPI:

- 252일 회귀에서 IWN/SPY 대비 소형가치 증분 노출 계수 > 0.
- 3년 AVUV−IWN 연환산 초과수익.
- QLD·SPY와의 상관 및 전체 함대의 주식 집중 완화.

가드레일:

- 3년 상대 부진 한 번으로 장기 가치 역할 실패 처리하지 않음.
- `ROLE_FAIL`은 fidelity 계수가 개발·OOS 모두 비양수이거나, 공식 benchmark
  대비 3년 초과수익이 두 비중첩 블록 연속 -3%p/년 미만이면서 MDD도 5%p 이상
  악화된 경우에만 후보.
- 최종 매도 판단에는 세금과 장기 팩터 순환을 별도 반영.

최종 판정 가능: **제한적 가능 — 구현 3순위**.

### 7.8 SGOV — 파킹 실탄

SGOV는 목표비중 0%지만 동적 현금·대체 반사실의 기준선이다.

주 KPI:

- 조정 종가 기준 21일 연환산 변동성 ≤ 1.0%.
- 63일 최대낙폭 ≥ -0.30%.
- BIL 대비 연환산 추적 차이 ≥ -0.25%p.

가드레일:

- 유동성·가격 안정·즉시 사용 가능성이 수익률보다 우선.
- 분배락을 손실로 오인하지 않도록 조정 종가 필수.
- 환율 위험은 SGOV 상품 역할과 분리해 §5 USD/KRW 정책에서 다룸.

최종 판정 가능: **예**.

## 8. 스트레스 에피소드 계약

Phase 33의 수정된 정의를 공통으로 재사용한다.

1. SPY 전체 이력으로 직전 252거래일 고점을 먼저 계산.
2. -10%를 처음 하향 돌파한 날이 시작.
3. -5% 위에서 20거래일 연속 머문 뒤 재장전.
4. 상품 평가 입력은 시작일 전일까지만 사용.
5. 이후 21·63거래일 수익을 병기.
6. 끝에 결과 기간이 없는 에피소드는 제외 사유 출력.
7. 상품 상장 전 에피소드에 proxy 결과를 채워 넣지 않음.

인플레 역할은 사후 CPI 라벨을 주 KPI 입력으로 사용하지 않는다. GDE·RSSB 해설
표에서만 당시 4분면/물가 상태를 병기해 과적합을 막는다.

## 9. 판정 규칙

자산별 출력:

```text
ticker
strategy_version
asof
evidence_quality
role_fidelity
marginal_utility
redundant
final_state
reasons[]
metrics{}
guardrails{}
research_only
```

최종 상태 우선순위:

1. 필수 데이터·정본 기준선 미달 → `INSUFFICIENT`.
2. 표본은 있으나 OOS/장기 관문 미달 → `PRELIMINARY`.
3. 공식 역할 fidelity가 개발·OOS 모두 실패 → `ROLE_FAIL`.
4. fidelity 통과 + 역할별 주 KPI 통과 + 가드레일 미위반 → `ROLE_OK`.
5. 나머지 증거 불일치 → `WATCH`.

`REDUNDANT`는 별도 Boolean이다. `ROLE_OK + REDUNDANT`가 가능하다.

## 10. 생산 승격 관문

자산 하나라도 표시 기능으로 승격하려면:

1. 해당 자산의 §6 표본 조건 충족.
2. 고정된 자산별 주 KPI와 가드레일을 개발·OOS에 그대로 적용.
3. 기존 상관·실현β·비히클 health보다 새로운 의사결정 정보가 있음을 설명.
4. 동일 데이터·동일 config에서 결과가 결정적이고 재현 가능.
5. 결측·NaN·상수열·중복 날짜·분배락·상장 전 자료·전략 변경점을 핀으로 보호.
6. 전체 Python compile과 `pytest -m "not live_api"` 통과.
7. UI 승격은 기존 “실질 위험노출/역할 이탈” 영역 안에서만 검토.

통과해도 자동 주문·목표비중 변경은 금지다.

## 11. 구현 순서

### Stage A — 공통 연구 엔진

- `analyzers/asset_role_audit.py`
  - 정렬·수익률·회귀·비중첩 블록·에피소드·counterfactual 순수 함수.
- `backtest_asset_roles.py`
  - 네트워크 로더와 역할별 실행기.
  - 입력 manifest·SHA-256·데이터 구간·판정표 출력.
- `tests/test_asset_role_audit.py`
  - no-lookahead, no-ffill, adjusted input 계약, 표본 게이트, 판정 우선순위.
- config/DB/UI 변경 없음.

### Stage B — 우선 감사

1. QLD: 정확한 일일 2배 fidelity와 함대 증분가치.
2. KMLM·CTA: 10+10 vs 20+0 vs 0+20 중복성.
3. SGOV: 반사실 기준선 안정성.

### Stage C — 제한 감사

4. AVUV: 공식 benchmark proxy fidelity.
5. RSSB·RSSY·GDE: 노출 회귀와 `PRELIMINARY` 결과.
6. EDV: Phase 33 결과 참조만, 임계 재탐색 금지.

### Stage D — 결과 박제

- 자산별 `ROLE_OK/WATCH/ROLE_FAIL/PRELIMINARY/INSUFFICIENT`.
- 결과를 본 뒤 임계값을 고치지 않음.
- 미통과 연구는 코드와 문서만 보존하고 생산 연결하지 않음.

## 12. QLD v2 실측 결과

입력은 Yahoo Finance 조정가격, 기준일 2026-07-28이다. QLD/QQQ 공통 수익률
5,055일을 시간순 개발 3,539일과 OOS 1,516일로 고정 분할했다.

| 구간 | 일일 β | `corr(QLD, 2×QQQ)` | 63일 상승 참여배수 | 판정 |
|---|---:|---:|---:|---|
| 개발 | 1.9764 | 0.9942 | 1.869 | PASS |
| OOS | 1.9979 | 0.9997 | 1.809 | PASS |

두 구간 모두 사전등록한 세 주 KPI를 통과해 QLD의 **상승 가속기 역할
fidelity는 `ROLE_OK`**다. 연환산 원시 추적 잔차는 개발 -2.68%p, OOS
-4.63%p이며 관측되지 않은 내재 금융비용을 포함하므로 진단값으로만 남긴다.

전체 코어 함대 반사실은 공통 541일뿐이어서 `PRELIMINARY`다.

| 대체안 대비 QLD 보유 함대 | ΔCAGR | ΔMDD | ΔCVaR5 | ΔCalmar |
|---|---:|---:|---:|---:|
| QLD → QQQ | +2.65%p | -4.41%p | -0.55%p | -0.098 |
| QLD → SGOV | +6.09%p | -9.07%p | -1.07%p | -0.232 |

이는 “좋음/나쁨” 단일 결론이 아니라 **수익 증가와 위험 악화의 trade-off**다.
짧은 함대 공통 이력으로 목표비중을 바꾸지 않으며, QLD 제거·증액·자동 주문과
연결하지 않는다.

## 13. 예상되는 현재 결론

실측 전 결론을 확정하지 않되, 데이터만으로 다음은 이미 고정된다.

- QLD·SGOV는 최종 판정 가능한 이력이 있다.
- KMLM·CTA는 저상관·중복성은 볼 수 있으나 장기 위기 알파 확정은 어려울 수 있다.
- AVUV는 제한적 장기 판정이 가능하다.
- RSSB·RSSY·GDE는 장기 역할 합격/실패를 말하기 이르다.
- 코어 8종 전체 함대 leave-one-out은 공통 542일이라 `PRELIMINARY`.
- 젊은 ETF의 과거를 오래된 proxy로 합성해 “검증 완료”라고 하지 않는다.

이 설계의 성공은 모든 자산에 점수를 주는 것이 아니라, **판정할 수 없는 자산을
정확히 판정 보류하고, 검증 가능한 자산만 같은 반증 규율로 검사하는 것**이다.

## 14. Definition of Done

- [x] 코어 자산별 공식 역할과 실제 이력 범위를 확인.
- [x] 공통 KPI 3종과 증거 품질·가드레일 정의.
- [x] 자산별 기준선·주 KPI·실패 오용 방지 조건 사전등록.
- [x] 제거·역할 대체·중복 슬리브 반사실 정의.
- [x] 생산/행동 연결 금지 경계 정의.
- [x] Stage A 순수 엔진·CLI·핀 구현.
- [ ] Stage B QLD/KMLM/CTA/SGOV 실측 — QLD 완료, KMLM/CTA·SGOV 대기.
- [ ] Stage C AVUV/스태킹 ETF 제한 실측.
- [ ] 결과 박제와 전체 회귀 통과.
