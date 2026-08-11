# Phase 49 — adaptive_growth_v1 결정론적 그림자 실행 엔진

> 구현일: 2026-08-11  
> 생산 정책: `legacy_v5`  
> 목적지 정책: `adaptive_growth_v1`  
> 권한: `REVIEW_ONLY`, 실제 주문 OFF

## 1. 목적

방법론 문서에만 있던 신전략을 계산 가능한 별도 엔진으로 만들되, 증거와 사용자
승격 전에는 실제 주문에 연결하지 않는다. 정책 플래그가 잘못 켜져도 구전략
계산기로 조용히 폴백하지 않고 `BLOCKED_POLICY_ENGINE`으로 닫는다.

## 2. 구현 범위

`analyzers/adaptive_engine.py`가 다음을 같은 권위 스냅샷에서 순수 계산한다.

- Green/Amber/Orange/Red 상태 밴드와 승인된 4분면 동적 Hard Cap
- QLD 거품·컷로스·전술 실효상한의 최솟값
- 신규자금의 Hard Floor → Soft Min → Target 상대 미달률 복원
- Green 70/21/9, Amber 70/15/15, Orange 최대 30/최소 70,
  Red 정상 적립 0/현금성 100
- Hard Floor 미달 시 모멘텀 중단과 신규자금 100% 긴급 복원
- 3/6/12개월 SGOV 초과 위험조정 모멘텀과 252영업일·12가상월·
  no-lookahead·비용 증거 관문
- QLD와 QQQM을 하나의 나스닥 버킷으로 취급하고 QLD 독립 순위 제외
- Hard Cap 월말 2회, 2%p 즉시 검토, Orange/Red·위험예산 위반 즉시 검토
- Hard Cap 매도는 Target이 아니라 Soft Max까지만, 총자산 2% 초과 매도는
  2개월 분할 표시
- QLD 초과분은 상태가 허용하는 복원 경계까지 QQQM에 우선 이동해 레버리지 감속
- 매도금은 상태별 구조 복원·현금성으로만 배치하고 모멘텀 추격 금지
- 위성 전체 5%, 개별 기본 2% 상한과 초과 축소 검토액
- MDD -10/-15/-20/-30 사다리, QQQM 40% 선발대와 확인 후 QLD 60% 본대
- `adaptive_growth_v1`에서 AVUV↔QUAL 팩터 순환 폐지, CTA·QUAL 정상 신규자금 금지

월말 Hard Cap 지속성은 새 테이블을 만들지 않고 완료된 달의 마지막
`strategy_policy_snapshot`을 읽어 파생한다. 진행 중인 달은 연속 월수에 넣지 않는다.

## 3. ASK와 DecisionPacket

ASK의 실제 `execution.plan`은 현재 생산 `legacy_v5`만 계산한다. 동시에
`authority.destination.question_plan`에는 같은 주문·적립 질문을 신전략으로 계산한
그림자 판정을 넣는다.

- 주문 질문: 목적지 Soft Max·Hard Cap·위성 2/5%·CTA/QUAL 제외 판정
- 적립 질문: 환전 스프레드를 반영한 USD 금액과 상태별 복원·모멘텀·현금성 배치
- 신 모멘텀 증거가 준비되지 않으면 기존 1개월 순위를 재사용하지 않고 해당 몫을
  `CASH_EQUIV`에 둔다.
- 그림자 결과는 항상 `review_only=true`, `orders_enabled=false`이며 정수 수량이나
  executable 주문을 만들지 않는다.

데이터가 차단되면 생산·목적지 신규 매수 모두 보류한다. 전략 권한 조회가 실패하면
생산 이름이 기본값 `legacy_v5`로 보이더라도 주문 라우터는
`BLOCKED_POLICY_AUTHORITY`로 닫힌다.

## 4. 사용자 위험헌법 의미 모드

숫자를 억지로 만들지 않도록 각 항목에 의미 모드를 저장한다.

- beta·총노출·나스닥: `FIXED_LIMIT` 또는 `OBSERVATION_ONLY`
- MDD: `FIXED_LIMIT`, `OBSERVATION_ONLY`, `TACTICAL_LADDER`
- 생활비: `INTERNAL_ACCOUNT` 또는 `EXTERNAL_RESERVE`
- 적립: `FIXED_PLAN` 또는 `FLEXIBLE`
- 인출: `FIXED_PLAN` 또는 `NONE_PLANNED`

사용자가 밝힌 현재 의도는 “계좌 외 비상생활비”, “유동적 적립”, “은퇴 전 인출
없음”, “MDD 고정 손절 한도보다 -10/-15/-20/-30 전술 사다리”다. UI와 DB는 이
의미를 숫자 0이나 임의 상한과 구분할 수 있다. 기존 숫자 행은 하위 호환으로 읽되,
새 저장부터 의미 모드 7개를 함께 보존한다.

## 5. 승격 잠금

`config.ADAPTIVE_RUNTIME_POLICY`는 그림자와 live 권한을 분리한다.

- `shadow_engine_enabled=true`
- `live_execution_enabled=false`
- `legacy_fallback_when_selected=false`
- `factor_rotation_enabled=false`

DB의 phase, `adaptive_live`, `orders_enabled`만 변경해 이 잠금을 우회할 수 없다.
live 승격에는 기존 구조·모멘텀·집행·최종 승인 관문 외에 이 코드 잠금의 별도 변경과
회귀검증이 필요하다.

## 6. 검증 계약

회귀 테스트는 다음을 고정한다.

- flag-only adaptive 승격과 권한 조회 실패의 fail-closed
- 상태·4분면 밴드, Hard Floor 복원, Green/Orange/Red 적립
- Hard Cap 지속성·즉시 예외·2개월 분할·QLD→QQQM 우선 이동
- 위성 2/5% 상한
- QQQM 선발대, 확인 후 QLD 본대, -30% 즉시 QLD 몰빵 금지
- QLD 모멘텀 중복 제외와 증거 관문
- 신전략 팩터 순환 폐지
- ASK 질문별 목적지 그림자 판정
- 위험헌법 의미 모드의 DB 왕복과 미정값 처리

## 7. 아직 하지 않는 것

- 실제 비중·보유·현금을 변경하지 않는다.
- 실제 주문·자동 매도·자동 적립·짝매도를 만들지 않는다.
- 부족한 252영업일·12가상월 증거를 거짓으로 채우지 않는다.
- `FULLY_LIVE`나 adaptive 주문 권한을 자동 승격하지 않는다.
- 사용자의 현재 의미 모드를 운영 DB에 쓰는 일은 검증된 코드가 master에 반영된 뒤
  명시적 저장 경계에서 수행한다.

다음 운영 단계는 실제 DB에 의미 모드를 한 번 저장하고, M1 전환안을 최신 비용·
현금·세금으로 재계산해 사용자가 자금 출처를 검토하는 것이다. 장기 단계는 월말
그림자 결정을 축적해 복원-only 기준과 비교한 뒤 adaptive 승격을 심사하는 것이다.
