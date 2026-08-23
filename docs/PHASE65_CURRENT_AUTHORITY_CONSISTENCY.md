# Phase 65 — 현재 권한·구전략 잔재 정합 감사

> 기준일: 2026-08-24 KST  
> 범위: 활성 화면, AI 프롬프트, 자동 임계표, 인수인계, 현재 생산/목적지 표기  
> 비범위: `legacy_v5` 생산 철거, `adaptive_growth_v2` 승격, 주문·DB schema 변경

## 1. 결론

`legacy_v5` 자체는 아직 실제 생산 권한이므로 제거 대상이 아니다. 문제는 그 규칙을
현재 장기 목적지 또는 모든 AI 질문의 고정 정본처럼 재사용하던 경로였다. 감사에서
실제 충돌 네 종류를 확인했다.

1. `AI 정밀 분석`이 2026-05-27 고정 프롬프트와 v5 목표 비중을 공통 정본처럼 사용
2. `AI 상담`이 DecisionPacket 위에 과거 Crisis Type·70/30 문장을 다시 고정
3. 투자일지 AI 회고가 방법론 기준을 2026-05-22로 고정
4. 인수인계서의 v2 원천 SHA, GDE·AVUV 목적지 비중, 위험헌법 저장 상태가 현재
   코드·TODO와 불일치

## 2. 수정 원칙

- AI 프롬프트에는 전략 숫자를 복제하지 않는다.
- 실행 사실은 질문 시점 `DecisionPacket`, 공급자 축약은 `DecisionBrief`가 담당한다.
- 생산 `legacy_v5`와 목적지 `adaptive_growth_v2`를 항상 별도 시간축으로 표시한다.
- exact 수량·수수료·환전·사후 비중은 검증된 canonical plan만 설명한다.
- 차단·stale·패킷 생성 실패를 정상으로 보이지 않는다.
- 구전략 화면과 백테스트는 삭제하지 않고 `생산 브리지 비교 기준`으로 표시한다.
- 역사 문서와 코드 주석의 과거 버전 표시는 재현 근거이므로 현행 권위로 노출되지
  않는 한 보존한다.

## 3. 구현

### 3.1 공통 AI 권한 계약

`advisor/prompt_policy.py`가 생산/목적지 버전을 `config.py`에서 읽어 공통 프롬프트를
만든다. ASK, AI 정밀 분석, 투자일지 회고가 이를 재사용한다. 세 화면에 오래된 비중과
전술 수치를 따로 적지 않는다.

### 3.2 AI 정밀 분석

- 버튼을 누른 시점의 regime·planning context로 `DecisionPacket`을 만든다.
- 외부 공급자에는 검증된 최소 `DecisionBrief`를 보낸다.
- 패킷 생성 실패는 `DECISION_PACKET_BUILD_FAILED`로 드러내고 실행 판단을 보류한다.
- 딥바이 시뮬레이션은 공통 `DEEP_BUY_SCENARIO` 계산기로 정수 수량·비용을 만들고
  모델은 그 plan만 설명한다.
- 이 화면은 연구·회고용이며 일반 주문 계산은 `AI 상담`으로 보낸다.

### 3.3 문서·표시

- `THRESHOLDS.md`에 생산 브리지와 목적지 설정이 함께 있다는 범례를 자동 생성한다.
- v5 백테스트·시장 라벨을 `현재 최종 전략`이 아니라 `legacy_v5 생산 브리지`로
  표시한다.
- 인수인계의 정규화 방법론 SHA와 v2 GDE·AVUV 목표를 코드에 맞추고 이미 저장된
  위험헌법을 다시 입력하라는 오래된 지시를 제거한다.

## 4. 불변 계약

- 실제 생산 정책: `legacy_v5`
- 장기 목적지: `adaptive_growth_v2`
- 단계: `M0_DESIGN_SHADOW`
- 후보 주문: OFF
- 자동 승격·자동 주문·DB migration: 없음

## 5. 재발 방지

회귀 검사는 다음을 확인한다.

- 공통 프롬프트의 정책 버전이 config와 일치
- 구버전 고정 목표·잘못된 AVUV↔RSP 문구 재유입 금지
- AI 정밀 분석의 DecisionBrief·로컬 딥바이 계산기 연결
- 인수인계의 방법론 SHA·GDE/AVUV 목적지 목표·위험헌법 상태 정합
- 자동 임계표의 생산/목적지 권한 범례 존재

검증 결과: Python 277개 compile, `pytest -m "not live_api"` 1,155 passed / 17
deselected, `git diff --check` 통과.
