# Phase 41 — 운용 콘솔·적응형 포트폴리오 UI 상세 설계

> 상태: 설계 확정안 / 구현 전
>
> 기준일: 2026-08-01
>
> 선행 계약: Phase 31 읽기·쓰기 경계, Phase 32 lineage, Phase 36 실행 게이트,
> Phase 38~40 `adaptive_growth_v1` M0 전환 제어

## 1. 결론

현재 단일 전황판에 섞여 있는 시장 상태, 전략 설명, 매매 지시, 포트폴리오 목표,
데이터 진단을 다음 네 가지 사용 목적에 따라 분리한다.

1. `현재 전황`: 지금 무슨 상황인지 확인
2. `전략·전술`: 그 상황에서 어떤 정책·밴드·중첩 규칙이 적용되는지 확인
3. `포트폴리오`: 실제 보유가 영구 코어·상태 가변부·위성·구체제 잔여 구조에
   어떻게 놓여 있는지 확인
4. `시스템 상태·복구`: 데이터·DB·수집·동기화 문제를 발견하고 안전한 해결 경로로 이동

대시보드 페이지는 더 이상 매수·매도 지시나 목표비중을 직접 생성하지 않는다.
전략·전술 페이지는 권한 상태를 항상 먼저 표시하며, `adaptive_growth_v1`이
`FULLY_LIVE`가 되기 전에는 새 정책의 모든 행동을 `검토용`으로 표시한다.

## 2. 목적과 비목적

### 2.1 목적

- 첫 화면에서 10초 안에 시장 상태, 딥바이 상태, 데이터 신뢰도, 활성 위험을 파악한다.
- Green/Amber/Orange/Red 각각의 목표·밴드·적립 규칙을 클릭해 확인한다.
- 둘 이상의 위험 전술이 겹치면 해당 전술판을 모두 자동으로 펼친다.
- 최종 실효 밴드가 어떤 규칙 때문에 좁아졌는지 계산 경로를 노출한다.
- 새 포트폴리오 구조 `영구 60 + 가변 35 + 위성 0~5`를 실제 비중과 같은
  현금 포함 분모로 비교한다.
- 오래되거나 누락·정체·손상된 데이터가 어떤 판단을 제한하는지 보여준다.
- 사용자가 해결 가능한 문제에는 바로가기 또는 명시적 복구 버튼을 제공한다.
- 전체 페이지 로드 경로는 계속 읽기 전용이다.

### 2.2 비목적

- Phase 41 자체에서 전략 임계, 자산 목표, 밴드, 격발 조건을 변경하지 않는다.
- `adaptive_growth_v1`을 자동 승격하지 않는다.
- 검토 금액을 주문으로 변환하거나 자동 매매를 만들지 않는다.
- 페이지 로드 중 수집, 백필, DDL, DB 쓰기, 네트워크 호출을 하지 않는다.
- DB 복원, migration, writer 이전을 단일 무확인 버튼으로 제공하지 않는다.
- 보기 좋은 종합점수 하나로 치명적 오류를 숨기지 않는다.

## 3. 반드시 분리할 다섯 층

| 층 | 질문 | 값의 수 | 주문 영향 |
|---|---|---:|---|
| 경제 배경 | 어떤 거시 환경인가 | 1개 | 직접 영향 없음 |
| 시장 상태 | 기본 가변부를 어떻게 둘 것인가 | 정확히 1개 | 기본 밴드 선택 |
| 중첩 전술 | 추가 제한·딥바이·위기 규칙이 발동했나 | 0개 이상 | 밴드·상한을 좁힐 수 있음 |
| 실행 상태 | 지금 행동을 내도 되는가 | 정확히 1개 | 최종 허가·보류 |
| 시스템 건강 | 데이터·DB·운영 기반이 정상인가 | 발견 항목 0개 이상 | 실행 상태의 근거 |

### 3.1 경제 배경

- 4분면과 8-Phase는 설명과 보조 캡 조정의 근거다.
- 경제 배경을 Green/Amber/Orange/Red와 같은 색·명칭으로 표시하지 않는다.
- 경제 배경만으로 BUY/SELL을 만들지 않는다.

### 3.2 시장 상태

- 허용값은 `Green`, `Amber`, `Orange`, `Red`다.
- 기존 Annex D의 `yellow`는 Amber, `yellow_deep`은 Orange로 정규화한다.
- 항상 하나만 활성이다.
- 데이터 차단을 Red로 바꾸지 않는다.

### 3.3 중첩 전술

중첩 전술은 서로 배타적이지 않다.

- 딥바이 1·2·3단계
- 반격
- 컷로스 1·2차
- 거품 주의·위험·정점
- 모래시계
- VIX+MOVE 복합
- 인플레이션 특수
- 위기 알파
- 세금·환율 제약
- 전환·자금 제약

### 3.4 실행 상태

UI 표준 어휘는 다음과 같다. 내부 기존 값은 변경하지 않고 화면 모델에서 매핑한다.

| UI 상태 | 의미 |
|---|---|
| `READY` | 생산 정책 기준 행동 계산 가능 |
| `REVIEW_ONLY` | 검토안은 보이지만 주문 권한 없음 |
| `HOLD_NEW_BUYS` | 신규 매수만 보류, 상태 관찰은 유효 |
| `BLOCKED_DATA` | 핵심 데이터 문제로 위험자산 행동 차단 |
| `BLOCKED_PORTFOLIO` | 보유·현금·분모 대사 문제로 비중 행동 차단 |
| `BLOCKED_AUTHORITY` | 정책 권한·migration 불일치로 행동 차단 |

### 3.5 시스템 건강

수집 실행의 정본 상태 `ok/degraded/failed`는 그대로 보존한다. 화면 심각도는
문제 영향에 따라 별도로 다음처럼 표시한다.

| 심각도 | 표시 | 의미 |
|---|---|---|
| 정상 | `OK` | 조치 불필요 |
| 안내 | `NOTICE` | 발표 전·휴장·선택 입력 등 정상 예외 |
| 확인 | `WARN` | 품질 저하가 있으나 현재 핵심 행동 차단 없음 |
| 제한 | `LIMIT` | 일부 행동 또는 일부 페이지 수치 사용 제한 |
| 차단 | `BLOCKED` | 매매 판단에 필요한 데이터·권위 사용 불가 |
| 무결성 | `INTEGRITY` | DB·스키마·정책 불변식 문제, 통제 절차 필요 |

색만으로 구분하지 않고 항상 아이콘과 상태명을 함께 표시한다.

## 4. 정보 구조와 왼쪽 메뉴

`st.navigation`으로 메뉴 제목과 순서를 명시적으로 관리한다. 실제 파일명은 초기
구현에서 유지해 Git 이력과 링크 파손을 줄인다.

### 오늘의 운용

1. `📡 현재 전황`
2. `🧭 전략·전술`
3. `💼 포트폴리오`
4. `💬 AI 상담`

### 실행·기록

5. `🧾 거래·현금 기록`
6. `🔧 입력·대사 센터`
7. `📓 투자 일지·리뷰`

### 분석·연구

8. `📈 시장·전략 이력`
9. `🔬 AI 정밀 분석`
10. `🧪 백테스트 연구실`

### 시스템

11. `🩺 시스템 상태·복구`

### 4.1 기존 페이지 매핑

| 기존 파일 | 새 메뉴 제목 | 책임 변경 |
|---|---|---|
| `pages/01_dashboard.py` | 현재 전황 | 행동·목표 제거, 현재 상태 전용 |
| 신규 | 전략·전술 | 상태별 전략, 중첩 전술, 권한, 검토 지시 |
| `pages/05_comparison.py` | 포트폴리오 | 새 구조·밴드 SSOT로 교체 |
| `pages/09_ask.py` | AI 상담 | 자유 질문·가상 주문·월 적립 상담 |
| `pages/04_trades.py` | 거래·현금 기록 | 입력·거래원장 전용, 포트폴리오 중복 제거 |
| `pages/02_manual_input.py` | 입력·대사 센터 | 수동 지표·브로커 현금·대사 전용 |
| `pages/08_review_journal.py` | 투자 일지·리뷰 | 기능 유지, 공통 헤더 적용 |
| `pages/03_history.py` | 시장·전략 이력 | 현재 대시보드의 주·월·분기·연간 이력 흡수 |
| `pages/07_ai_analysis.py` | AI 정밀 분석 | 정형 분석 도구임을 명시 |
| `pages/06_backtest.py` | 백테스트 연구실 | 생산 전략과 연구 결과 권한 분리 |
| 신규 | 시스템 상태·복구 | 건강 진단·영향·복구 경로 |

### 4.2 전역 셸

`app.py`는 페이지 제목을 직접 그리지 않고 다음만 담당한다.

- `st.set_page_config` 1회
- 명시적 페이지 등록과 섹션 순서
- 사이드바 시스템 건강 요약
- 공통 기준 시각·정책 권한 띠
- 선택 페이지 실행

하위 페이지의 `st.set_page_config`는 제거한다. 페이지별 중복 CSS와 중복 상태
조회는 공통 UI 모듈로 이동한다.

## 5. 공통 읽기 모델

페이지가 각각 `regime`, 정책, 보유, 건강 상태를 다시 해석하지 않도록 단일 읽기
모델을 만든다.

### 5.1 `OperationsConsoleSnapshot`

```text
schema_version
generated_at_kst
source_as_of
  market
  portfolio
  policy
  cash
  collection
authority
  production_policy_version
  candidate_policy_version
  migration_phase
  adaptive_live
  orders_enabled
market_context
  economic_quadrant
  cycle_phase
  market_state
  vix_weather
  qqq_mdd
  deep_buy_stage
  crisis_type
  active_overlays[]
execution
  state
  reasons[]
  actions_usable
portfolio
  total_value_usd
  accounting_valid
  structure_blocks[]
  asset_bands[]
  transition
health
  highest_severity
  counts
  findings[]
ui
  state_signature
  default_open_panels[]
```

### 5.2 원천 우선순위

| 화면 값 | 정본 |
|---|---|
| 경제·레짐·전술 신호 | `evaluate_regime(save=False)` |
| 새 정책 밴드·전환안 | 최신 `strategy_policy_snapshot` |
| 정책 권한 | `resolve_strategy_authority()` |
| 실제 보유·총액 | 최신 권위 포트폴리오 스냅샷 |
| 현금성 | SGOV + USD 현금 + 환산 KRW 현금 |
| 결제 가능액 | 브로커 결제완료 USD 입력 |
| 수집 상태 | `collection_run` + `collection_stage` |
| 지표 관측일 | `indicator_meta.observation_date` |
| 확보 시각 | `indicator_meta.retrieved_at` |
| DB·스키마·writer | 기존 health 검사와 migration 검사 |

약한 폴백을 강한 정본처럼 표시하지 않는다. 폴백 사용 시 `source_status`와
영향을 표시한다.

### 5.3 페이지 로드 안전 계약

- 공통 모델 생성은 DB 조회만 허용한다.
- `save=False` 판정을 사용한다.
- 수집, 백필, migration, DDL, 파일 복구, 네트워크 호출을 하지 않는다.
- 오류는 빈 정상값으로 숨기지 않고 `HealthFinding`으로 변환한다.
- 공통 모델 전체 실패 시 마지막 값을 정상처럼 보여주지 않고 페이지 상단을
  `BLOCKED`로 전환한다.

## 6. 현재 전황 페이지

### 6.1 페이지 질문

> 지금 시장·포트폴리오·데이터가 어떤 상태인가?

이 페이지는 `무엇을 사거나 팔 것인가`에 답하지 않는다.

### 6.2 기본 화면

첫 스크롤 안에 다음을 표시한다.

1. 기준일과 데이터 신뢰도
2. 시장 상태 대형 카드
3. 경제 배경·VIX 기상·QQQ MDD·딥바이 단계·위기 유형
4. 활성 중첩 신호 수
5. 포트폴리오 구조 상태 요약
6. 시스템 문제 요약과 복구 바로가기

```text
2026-08-01 15:12 KST 기준   데이터: WARN 1 · 차단 0

[Green] [순항] [딥바이 대기] [위기 평시] [활성 위험 0]

포트폴리오 구조: 코어 정상 · 가변부 부족 · 위성 정상 · legacy 잔여
시스템: 확인할 문제 1건                         [상세·복구]
```

### 6.3 남기는 상세판

- `실질 위험노출`
- `리스크 감시 상세`
- `거시 보조지표`
- `원시 시장자료`

상세판은 현재값, 상태, 기준일만 보여준다. 목표비중·매수·매도·복귀 수량은
전략·전술 또는 포트폴리오 페이지로 이동한다.

### 6.4 제거·이동 대상

| 현재 요소 | 이동 위치 |
|---|---|
| 다음 행동 | 전략·전술 |
| 임박 격발 상세 | 전략·전술 |
| QLD 실효 상한 계산 | 전략·전술·포트폴리오 |
| Annex D 전체 전략 설명 | 전략·전술 |
| 70/30 적립 지시 | 전략·전술 |
| 딥바이 자금 투입 계획 | 전략·전술 |
| 팩터 순환·모래시계 행동 | 전략·전술 |
| ETF 목표비중 | 포트폴리오 |
| 주·월·분기·연간 탭 | 시장·전략 이력 |

### 6.5 화면 간 이동

- 밴드 이탈 요약을 누르면 포트폴리오의 해당 자산으로 이동한다.
- 딥바이·거품·컷로스 배지를 누르면 전략·전술의 해당 전술판으로 이동한다.
- 시스템 경고를 누르면 상태·복구의 해당 finding으로 이동한다.

## 7. 전략·전술 페이지

### 7.1 페이지 질문

> 현재 상태에서 어떤 전략이 적용되고, 다른 상황에서는 무엇이 달라지는가?

### 7.2 최상단 권한판

권한판은 접을 수 없다.

```text
실제 집행: legacy_v5
새 정책: adaptive_growth_v1 / M0_DESIGN_SHADOW
새 정책 주문: OFF
표시 모드: 전환 검토
```

`adaptive_live=false`이면 새 정책 행동에 `검토용`, 금액에 `pre-cost`, 버튼에
`주문 아님`을 표시한다. 생산 정책과 후보 정책의 행동을 같은 목록에 섞지 않는다.

### 7.3 대전략 구조

- 영구 코어 60%
- 상태 가변부 35%
- 위성 0~5%
- 구체제 잔여는 전환 오버레이로 별도 표시

영구 코어와 가변부는 색·영역을 고정한다. 시장 상태가 바뀌어도 영구 코어가
움직이는 것처럼 보이지 않게 한다.

### 7.4 상태별 전략판

항상 네 개를 제공하며 현재 상태만 기본으로 펼친다.

| 상태 | QLD | QQQM | CASH_EQUIV |
|---|---:|---:|---:|
| Green | 25% | 10% | 0% |
| Amber | 20% | 10% | 5% |
| Orange | 12.5% | 7.5% | 15% |
| Red | 10% | 5% | 20% 사전배치 |

각 전략판은 동일한 순서를 사용한다.

1. 발동 근거와 현재 수치
2. 진입·해제 조건
3. 영구 코어 운용
4. QLD·QQQM·CASH_EQUIV 목표와 soft/hard 밴드
5. 신규 적립금 배분
6. 기존 보유 처리
7. 허용 행동
8. 금지 행동
9. 중첩 전술 우선순위
10. 원천 기준일과 품질

### 7.5 중첩 전술판

활성 전술은 상태별 전략판 바로 아래에 모두 펼친다. 비활성 전술은 `전체 상황
미리보기`에서 클릭해 확인한다. 미리보기에는 `가상 상황 · 실제 지시 아님`을
고정 표시한다.

### 7.6 자동 펼침 규칙

`default_open_panels`는 다음으로 계산한다.

1. 현재 시장 상태판 1개
2. 활성 중첩 전술판 전부
3. 실행 상태가 READY가 아니면 실행 게이트판
4. migration이 FULLY_LIVE가 아니고 전환안에 행동·자금 문제가 있으면 전환판

상태 서명은 다음 필드로 만든다.

```text
as_of_date
market_state
sorted(active_overlay_ids)
execution_state
production_policy_version
migration_phase
transition_funding_state
```

서명이 바뀌면 자동 펼침 상태를 다시 설정한다. 같은 서명 안에서는 사용자가
수동으로 연 상태를 유지한다. UI 열림 상태를 DB에 기록하지 않는다.

### 7.7 중첩 우선순위와 충돌

1. 무결성·정책 권한 차단
2. 데이터·보유·현금 실행 차단
3. 전시·위기 행동 제한
4. 동적 상한·컷로스·모래시계·VIX+MOVE 제한
5. 시장 상태 기본 밴드
6. 적립 배분

상한은 허용된 제한 중 최솟값, 하한은 허용된 복원 하한 중 최댓값을 사용한다.
하한이 상한보다 커지는 모순이 생기면 임의 절충하지 않고
`BLOCKED_AUTHORITY: POLICY_CONFLICT`로 표시한다.

### 7.8 밴드 행동 어휘

| 현재 위치 | 표시 |
|---|---|
| Hard Floor 아래 | 긴급 복원 |
| Hard Floor~Soft Min | 복원 우선 |
| Soft Min~Soft Max | 정상 유지 |
| Soft Max~Hard Cap | 신규 매수 중지 |
| Hard Cap 위 | 감축 검토 |
| 값·분모 불가 | 데이터 부족 |

M0~M4에서는 위 어휘 앞에 `검토:`를 붙이고 주문 수량을 만들지 않는다.

## 8. 포트폴리오 페이지

### 8.1 페이지 질문

> 실제 보유가 새 구조와 현재 상태 밴드 안에서 제 역할을 하고 있는가?

### 8.2 분모와 그룹 계약

- 총액 분모는 자산 평가액 + USD 현금 + 환산 KRW 현금이다.
- CASH_EQUIV는 SGOV + USD 현금 + 환산 KRW 현금이다.
- 위성에는 CASH_EQUIV를 다시 포함하지 않는다.
- 영구 코어, 상태 가변부, 위성, legacy 잔여가 실제 총액 100%에 대사돼야 한다.
- 대사 실패 시 비중 차이 금액과 매수·매도 방향을 숨기고 오류를 표시한다.

### 8.3 상단 요약

- 총자산
- 영구 코어 현재/60%
- 상태 가변부 현재/현재 상태 35%
- 위성 현재/5% 상한
- legacy 잔여
- soft/hard 이탈 수
- 가격·보유·정책 기준일

### 8.4 구조 막대

현재 구조와 목표 구조를 같은 축으로 비교한다.

```text
현재 | 영구 | 가변 | 위성 | legacy |
목표 | 영구 60 | 가변 35 | 위성 0~5 | legacy 0 |
```

위성이 5% 미만일 때 남는 공간은 별도의 영구 목표로 이중 계산하지 않는다.
필요 시 `위성 여유`로 표시하고 CASH_EQUIV의 실제 상태 목표와 구분한다.

### 8.5 자산 밴드 레일

각 행은 다음 정보를 갖는다.

```text
자산 / 구조 블록 / 현재 비중 / Hard Floor / Soft Min / Target /
Soft Max / Hard Cap / 실효 Cap / 상태 / 차이 금액 / 기준일
```

- QLD는 상태별 밴드와 실효 상한의 제한 출처를 모두 표시한다.
- 영구 코어는 각 자산 고유 밴드를 사용한다.
- CASH_EQUIV는 목표와 사전배치 여부를 표시한다.
- CTA·QUAL은 legacy 전환 행으로 분리한다.
- 모니터링 전용 티커는 목표 0% 자산처럼 표시하지 않는다.

### 8.6 페이지 탭

1. `구조·밴드` — 기본
2. `성과·벤치마크`
3. `분산·위험노출`
4. `현금·배당·세금`
5. `새 전략 전환`

### 8.7 정책 표시 모드

- M0~M4: 기본은 `새 시스템 전환 검토`, 상단에 실제 생산 권한을 고정 표시한다.
- 별도 탭에서 `현행 legacy 참고`를 볼 수 있으나 adaptive 표와 섞지 않는다.
- FULLY_LIVE: adaptive가 기본·실전이 되고 legacy는 보관 영역으로 이동한다.

## 9. 데이터 신선도와 품질 모델

### 9.1 데이터 상태 어휘

| 상태 | 의미 |
|---|---|
| `NOT_DUE` | 휴장·발표 전·주기 미도래 |
| `OK` | 기대 주기 안에서 정상 |
| `LATE` | 유예 범위를 막 넘었으나 제한 전 |
| `STALE` | 허용 기간 초과 |
| `FLATLINE` | 날짜는 새롭지만 값이 비정상적으로 고정 |
| `MISSING` | 필수 값 또는 최근 파티션 없음 |
| `INVALID` | NaN·inf·범위·형식 오류 |
| `CONFLICT` | 중복 원천·분모·정책 값 불일치 |
| `UNKNOWN` | lineage 또는 판정 근거 부족 |

### 9.2 시간 기준

- KST 화면 시각과 원천 시간대를 구분한다.
- 일간 시장가격은 최근 미국 개장일 기준 영업일 나이를 사용한다.
- 한국·미국 주말과 등록된 휴장일을 지연으로 세지 않는다.
- 주간·월간·분기 자료는 관측일과 발표 cadence를 사용한다.
- materialization 날짜가 오늘이어도 `observation_date`가 오래되면 오래된 값이다.
- `retrieved_at`은 수집 성공 여부를 설명할 뿐 관측일을 대체하지 않는다.
- 값 정체는 기존 cadence·flatline 계약을 재사용한다.

### 9.3 영향 분류

각 finding은 `impact_scope`를 가진다.

- `DISPLAY_ONLY`
- `MACRO_CONTEXT`
- `STATE_CLASSIFICATION`
- `BAND_CALCULATION`
- `PORTFOLIO_WEIGHT`
- `NEW_BUYS`
- `ALL_ACTIONS`
- `AI_ONLY`
- `SYNC_ONLY`

경고의 심각도는 오래된 일수만이 아니라 핵심도와 영향 범위를 함께 사용한다.

### 9.4 `HealthFinding`

```text
finding_id
category
severity
status
title
summary
detected_at_kst
source_name
observation_date
retrieved_at
expected_cadence
age_business_days
impact_scope[]
execution_effect
likely_cause
repair_action_id
verification_rule
details
```

### 9.5 전역 표시

종합 숫자 점수는 만들지 않는다. 가장 높은 심각도와 건수를 표시한다.

```text
정상 91 · 확인 3 · 제한 1 · 차단 0
```

차단 1건은 정상 100건에 의해 희석되지 않는다.

## 10. 시스템 상태·복구 페이지

### 10.1 페이지 질문

> 무엇이 고장났고, 무엇에 영향을 주며, 내가 어떻게 안전하게 고칠 수 있는가?

### 10.2 분류

- 시장·가격
- 거시·수동 지표
- 포트폴리오·현금·세금
- 수집 실행·스케줄러
- DB·스키마·writer·lease
- 정책 스냅샷·migration
- AI 공급자
- Google Drive·GitHub·로컬 동기화

### 10.3 카드 내용

모든 비정상 카드는 다음을 포함한다.

1. 무엇이 실패했는가
2. 마지막 정상 기준일
3. 왜 중요한가
4. 어떤 화면·행동이 제한되는가
5. 가장 가능성 높은 원인
6. 사용자가 할 수 있는 최소 해결책
7. 해결 후 어떤 조건으로 정상 판정되는가

### 10.4 복구 행동 등급

| 등급 | 동작 | 예시 |
|---|---|---|
| `NAVIGATE` | 다른 안전한 입력 화면으로 이동 | 현금 입력, 수동 지표 입력 |
| `SAFE_EXPLICIT` | 사용자가 누르면 기존 안전 경계 안에서 실행 | 지금 수집, 다시 검사, 폴더 재탐색 |
| `GUIDED` | 절차와 사전 점검을 보여주고 사용자가 실행 | 스케줄러 상태 확인, API 키 설정 |
| `CONTROLLED` | 앱에서 직접 실행하지 않음 | migration, DB 복원, writer 이전 |
| `EXTERNAL_WAIT` | 정상적인 외부 대기·재시도 시점 안내 | 휴장, 발표 전, 공급자 장애 |

### 10.5 안전한 버튼 계약

`지금 수집`은 다음을 모두 만족할 때만 활성화한다.

- 지정 writer PC
- 공용 DB 경로 단일 확정
- schema 호환
- 활성 lease 충돌 없음
- 사용자의 명시적 클릭

실행 결과는 `collection_run`과 `collection_stage`를 다시 읽어 검증한다. 단순히
프로세스 종료 코드 0만으로 성공 표시하지 않는다.

### 10.6 통제 작업

다음 작업은 한 번 클릭으로 실행하지 않는다.

- DB restore
- schema migration apply
- writer host 이전
- 공용 DB 파일 교체
- Git push
- Drive 인수인계 미러 적용

해당 finding은 읽기 전용 preflight, 영향, 백업 존재 여부, 공식 절차 링크를
표시한다.

### 10.7 페이지 로드와 네트워크

기본 건강 요약은 DB·파일 메타데이터만 조회한다. 차량 AUM, 외부 API, GitHub
원격 SHA처럼 네트워크가 필요한 검사는 `전체 외부 점검` 버튼 뒤에서만 실행한다.

### 10.8 검사 레지스트리

기존 `health_check.py`의 stdout 문구를 UI가 파싱하지 않는다. 검사마다 다음
메타데이터를 가진 공통 레지스트리를 만든다.

```text
check_id
category
safe_on_page_load
requires_network
requires_primary_writer
default_impact_scope
run() -> list[HealthFinding]
```

- CLI는 레지스트리 전체를 실행해 현재 OK/WARN/FAIL 요약을 유지한다.
- UI 기본 로드는 `safe_on_page_load=true`, `requires_network=false`만 실행한다.
- 외부 검사는 사용자 버튼 뒤에서 별도 실행하고 기본 건강 상태와 시각적으로 구분한다.
- 같은 신선도·무결성 임계를 CLI와 UI에 복제하지 않는다.

### 10.9 문제별 기본 복구 경로

| 문제 | 영향 | 기본 동작 | 완료 검증 |
|---|---|---|---|
| 최근 수집 지연 | 상태·밴드 | 지금 수집 | 최신 run과 핵심 stage 확인 |
| 최근 수집 failed | 전체 또는 일부 | 실패 stage·로그 표시 후 재수집 | 새 run이 ok/degraded인지 확인 |
| 핵심 가격 stale/flatline | ALL_ACTIONS | 재수집·원천 상태 확인 | observation/값 변화 확인 |
| 수동 지표 기한 초과 | MACRO_CONTEXT | 입력·대사 센터로 이동 | 새 기준일 행 확인 |
| 보유 snapshot dirty/stale | PORTFOLIO_WEIGHT | 거래 확인 후 재수집 | complete·fresh·integrity 확인 |
| 현금·결제 대사 불일치 | NEW_BUYS | 현금 입력으로 이동 | 원장 차이 허용오차 확인 |
| 정책 snapshot 지연 | BAND_CALCULATION | 재수집 | 기준일·정책 SHA 확인 |
| 정책 권한 불일치 | ALL_ACTIONS | 통제 절차 안내 | phase·flag·mode·orders 일치 |
| schema migration 필요 | 전체 앱 | plan/apply 공식 절차 안내 | expected version 일치 |
| DB integrity 실패 | 전체 앱 | 비상 복구 문서 안내 | backup·integrity_check 확인 |
| writer/lease 충돌 | 쓰기 작업 | 현재 writer·lease 표시 | 단일 writer·유효 lease 확인 |
| Drive 폴더 미탐색 | 리뷰 문서 | 폴더 재탐색 | 정본 경로 단일 확인 |
| Git/Drive 드리프트 | SYNC_ONLY | 동기화 preflight 안내 | local/origin/Drive hash 일치 |
| AI 키·공급자 실패 | AI_ONLY | 설정 안내·스모크 재시도 | 선택 공급자 실호출 성공 |

`degraded`는 자동으로 모든 행동을 차단하지 않는다. finding의 영향 범위와 기존
실행 게이트가 차단 여부를 결정한다.

## 11. 다른 페이지 정리

### 11.1 거래·현금 기록

- 매매 입력, 현금 입출금, 위성 거래, 기준점 보정, 거래 수정·삭제를 유지한다.
- 현재 비중·성과·세금 요약의 포트폴리오 중복은 새 포트폴리오로 이동한다.
- 위험한 수정·삭제는 기존 확인 절차를 유지한다.

### 11.2 입력·대사 센터

- 브로커 USD·KRW·결제가능 USD
- AAII·ISM·FMS 등 수동 자료
- 대사 결과와 기준일
- 이력 페이지의 CSV 소급 입력을 이곳으로 이동
- 자동 수집 상태 상세는 시스템 상태·복구로 이동

### 11.3 시장·전략 이력

- 지표 트렌드
- 상태 전환 이력
- 상관 이력
- 전황판의 주간·월간·분기·연간 요약
- `어제와 달라진 것`의 장기 탐색

### 11.4 AI 상담과 AI 정밀 분석

- AI 상담: 자유 질문, 가상 주문, 월 적립 계획, 현재 컨텍스트
- AI 정밀 분석: 정형화된 전황·타이밍·월간 리뷰·딥바이·세금 분석
- 두 페이지 모두 같은 `OperationsConsoleSnapshot`과 정책 권한을 사용한다.
- BLOCKED_DATA·BLOCKED_PORTFOLIO이면 모든 공급자에 같은 강제 결론을 전달한다.

### 11.5 백테스트 연구실

- 연구 결과가 생산 룰인지 관찰 전용인지 배지로 표시한다.
- adaptive 후보와 legacy 백테스트를 같은 곡선 이름으로 섞지 않는다.
- 연구 실행은 페이지 로드가 아니라 사용자 버튼 경계에서만 허용한다.

## 12. 공통 시각 디자인

### 12.1 원칙

- 요약 우선, 상세 후순위
- 한 카드에 하나의 판단
- 긴 문장보다 짧은 상태명과 직접 라벨
- 같은 개념은 모든 페이지에서 같은 색·아이콘·숫자 형식
- 색 외에도 텍스트와 위치로 상태를 전달
- 표는 조회·대조가 필요한 경우에만 사용

### 12.2 색 역할

- Green/Amber/Orange/Red: 시장 상태 전용
- 파랑·보라: 정책·연구·검토 상태
- 노랑·주황·빨강: 시스템 확인·제한·차단
- 회색: 비활성·미도래·해당 없음
- 수익·손실 색은 시장 상태 색과 혼동하지 않게 별도 토큰 사용

### 12.3 공통 구성요소

- `AuthorityStrip`
- `AsOfBadge`
- `HealthSummary`
- `MarketStateHero`
- `StructureBar`
- `BandRail`
- `OverlayCard`
- `RepairCard`
- `ImpactBadge`
- `ReviewOnlyWatermark`
- `WhatChangedCard`

### 12.4 반응형 기준

- 넓은 화면: 핵심 카드 4~6열
- 중간 화면: 2~3열
- 좁은 화면: 1열
- 밴드 레일은 좁은 화면에서 수치 표 + 상태 배지로 대체
- 상세 표는 기본 행 수를 제한하고 펼치기로 전체 표시

## 13. 구현 파일 계획

### 신규

- `analyzers/operations_console.py` — 공통 읽기 모델 조립
- `analyzers/system_health.py` — 구조화된 건강 finding
- `analyzers/panel_activation.py` — 활성판·상태 서명 계산
- `ui/app_shell.py` — 메뉴·전역 상태 띠
- `ui/console_components.py` — 공통 카드·배지·밴드 레일
- `pages/01_strategy_tactics.py` — 전략·전술
- `pages/10_system_health.py` — 시스템 상태·복구
- `tests/test_operations_console.py`
- `tests/test_panel_activation.py`
- `tests/test_system_health_view.py`
- `tests/test_navigation_contract.py`

### 변경

- `app.py` — 명시적 navigation과 공통 셸
- `pages/01_dashboard.py` — 상태 전용으로 축소
- `pages/05_comparison.py` — adaptive 구조·밴드 포트폴리오로 교체
- `pages/04_trades.py` — 포트폴리오 중복 제거
- `pages/02_manual_input.py` — 입력·대사 역할 정리
- `pages/03_history.py` — 기간별 전황 이력 흡수
- `pages/07_ai_analysis.py`, `pages/09_ask.py` — 공통 권한 모델 소비
- `health_check.py` — CLI 출력과 UI가 공유할 구조화된 검사 결과 사용

### 13.1 의존성

첫 구현에서는 새 외부 UI 라이브러리를 추가하지 않는다. Streamlit과 기존
Plotly로 구현한다. 스타일을 위해 신뢰할 수 없는 원격 CSS·JS를 불러오지 않는다.

## 14. 구현 순서

### Phase 41-A — 공통 셸·메뉴

- 명시적 navigation
- 페이지 이름·순서
- 공통 권한·기준일 띠
- 하위 페이지 `set_page_config` 정리

### Phase 41-B — 읽기 모델·건강 모델

- 공통 스냅샷
- 구조화된 finding
- 신선도·영향·심각도 매핑
- 로드 무쓰기·무네트워크 핀

### Phase 41-C — 현재 전황 분리

- 행동·목표 제거
- 상태 요약과 네 상세판 유지
- 활성 신호·문제 바로가기
- 기간 이력 이동

### Phase 41-D — 전략·전술

- 권한판
- 네 시장 상태판
- 중첩 전술판
- 자동 펼침
- 밴드·실효 상한 설명
- 전환·자금판

### Phase 41-E — 포트폴리오

- 현금 포함 단일 분모
- 60/35/0~5/legacy 구조
- 자산별 band rail
- 성과·위험·현금·전환 탭
- legacy/adaptive 시각 격리

### Phase 41-F — 시스템 상태·복구

- 전역 문제 요약
- 상세 finding
- 안전 등급별 복구 동선
- 수집 후 자동 재검증

### Phase 41-G — 주변 페이지 정리

- 거래·입력·이력 중복 이동
- AI 페이지 권한 통일
- 백테스트 연구 배지
- 공통 시각 토큰 적용

## 15. 테스트 행렬

### 15.1 상태·중첩

| 사례 | 기본으로 열려야 하는 판 |
|---|---|
| Green 평시 | Green |
| Amber + 거품 주의 | Amber, 거품 |
| Orange + 딥바이 1 | Orange, 딥바이 |
| Red + 컷로스 2 + VIX/MOVE | Red, 컷로스, VIX/MOVE |
| Green + BLOCKED_DATA | Green, 실행 게이트 |
| Green + M0 자금 부족 | Green, 전환·자금 |

### 15.2 신선도

- 금요일 값이 주말에 stale로 오판되지 않는다.
- 미국 휴장 다음 날 가격이 지연으로 오판되지 않는다.
- materialization은 오늘이지만 observation_date가 오래된 값을 적발한다.
- 날짜는 새롭지만 동일값이 임계 기간 고정된 flatline을 적발한다.
- 월간 자료의 정상 발표 대기를 `NOT_DUE`로 표시한다.
- 핵심 1개 stale은 BLOCKED, 보조 1개 stale은 WARN으로 분리한다.

### 15.3 포트폴리오

- 구조 블록 현재 합계가 허용 오차 안에서 100%다.
- CASH_EQUIV와 위성을 이중 계산하지 않는다.
- Green/Amber/Orange/Red 변경 시 QLD·QQQM·CASH 목표가 정확히 바뀐다.
- 자산별 soft/hard 밴드가 config와 일치한다.
- QLD 실효 상한은 활성 제한의 최솟값이다.
- 분모 대사 실패 시 차이 금액·검토 매수를 표시하지 않는다.
- 모니터링 전용 티커를 목표 0% 이탈로 표시하지 않는다.

### 15.4 권한

- M0~M4 adaptive 행동은 REVIEW_ONLY이고 주문은 비어 있다.
- FULLY_LIVE 계약 하나라도 실패하면 legacy로 fail-closed한다.
- ASK·전략 페이지·포트폴리오가 같은 생산 정책을 표시한다.
- 데이터 차단이 시장 상태 Red로 변환되지 않는다.

### 15.5 복구

- 페이지 로드만으로 DB write·DDL·수집·네트워크 0이다.
- read-only PC에서 수집 버튼이 비활성이다.
- 활성 lease가 있으면 중복 수집을 시작하지 않는다.
- 수집 성공 후 collection_run/stage를 다시 읽어 정상 여부를 확인한다.
- migration·복원·push·Drive 적용은 앱에서 즉시 실행되지 않는다.

### 15.6 시각·운용

- 기본 화면은 클릭 없이 핵심 상태를 설명한다.
- 1440px, 1024px, 좁은 화면에서 핵심 카드와 밴드를 확인한다.
- 각 상세판의 빈 데이터·오류 상태가 크래시 없이 설명된다.
- 전황에서 전략 지시 문구가 노출되지 않는다.
- adaptive와 legacy가 같은 표·행동 목록에 섞이지 않는다.

## 16. 완료 조건

- Python 전체 compile 통과
- `pytest -m "not live_api"` 통과
- Streamlit 실제 실행 스모크
- 현재 전황, 전략·전술, 포트폴리오, 시스템 상태 페이지 직접 확인
- 실제 DB를 사용한 읽기 경로에서 숫자 대사
- 로드 무쓰기·무네트워크 회귀 테스트
- 현재 활성 상태 자동 펼침과 복합 상태 테스트
- `health_check.py` CLI 결과와 UI finding의 핵심 판정 일치
- 추적 파일 clean 상태에서 커밋
- 사용자 승인 후에만 master fast-forward, GitHub push, Drive mirror 적용

## 17. 구현 전 고정 결정

다음은 추가 사용자 결정 없이 구현한다.

- 새 메뉴명은 `전략·전술`, `시스템 상태·복구`를 사용한다.
- 현재 전황은 상태 전용으로 만든다.
- 포트폴리오는 adaptive 전환 검토를 기본으로 하되 권한 경고를 고정한다.
- 상태판은 현재 상태 1개, 중첩 전술 0개 이상을 자동으로 펼친다.
- 데이터 심각도는 종합점수 없이 최고 심각도와 건수로 표시한다.
- 안전한 명시 작업만 버튼으로 제공한다.
- 기존 전략 상수·격발·주문 권한은 Phase 41에서 변경하지 않는다.

## 18. 구현 중 중단해야 하는 조건

다음이 발견되면 UI가 임의 판단하지 않고 설계를 다시 검토한다.

- 방법론 문서와 `ADAPTIVE_GROWTH_POLICY` 밴드 불일치
- 동일 화면 값에 둘 이상의 권위 원천이 있고 우선순위를 결정할 수 없음
- core hard floor와 동적 cap이 모순됨
- 포트폴리오 구조 합계가 현금 포함 분모와 대사되지 않음
- health UI를 위해 앱 로드 쓰기·DDL·네트워크가 필요함
- 복구 버튼이 기존 writer·lease·backup 계약을 우회해야 함

## 19. 구현 결과 (2026-08-01)

- 명시적 메뉴를 `오늘의 운용 / 실행·기록 / 분석·연구 / 시스템`으로 재편했다.
- 현재 전황은 Green·4분면·기상·MDD·딥바이·위기·중첩 전술과 12개 리스크
  감시를 상태 전용으로 표시하며, 행동 판단은 전략·전술로 분리했다.
- 전략·전술은 Green/Amber/Orange/Red와 중첩 전술·전환/자금 게이트를 자동
  활성화하고, 생산 `legacy_v5`와 후보 `adaptive_growth_v1` 권한을 분리했다.
- 포트폴리오는 영구 코어·상태 가변부·위성·구체제 잔여와 자산별 soft/hard
  밴드를 표시한다. 실제 2026-08-01 구조 합계는 허용 오차 안에서 100%였다.
- 시스템 상태·복구는 데이터·포트폴리오·정책·수집 문제를 심각도/영향/복구
  경로로 보여주며, 수집만 writer·활성 lease 조건 아래 명시 버튼으로 허용한다.
- Streamlit 등록 메뉴 문맥 5개 화면 렌더링, Python 200파일 compile,
  `pytest -m "not live_api"` **901 passed / 17 deselected**를 통과했다.
- 전략 상수·격발·주문 권한·DB schema는 변경하지 않았다. 새 정책은 계속
  `M0_DESIGN_SHADOW / REVIEW_ONLY / orders OFF`다.
