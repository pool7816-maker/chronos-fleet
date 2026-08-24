# Phase 73 — 어드바이저 전송 예산과 고정 세션 보존

> 기준일: 2026-08-25 KST  
> 범위: 읽기 전용 MCP 첫 문맥·canonical plan 전송  
> 전략·밴드·DB·자동 주문 권한 변경: 없음

## 1. 실사용 장애

M1 재원 비교 질문의 첫 `chronos_get_advisor_context` 결과가 150,000자 MCP 도구
한도를 넘었다. 기존 서버는 이를 일반 `CHRONOS_UNAVAILABLE`로 바꾸어 DB 장애처럼
안내했고, 이미 메모리에 생성된 고정 `decision_session_id`도 사용자에게 전달하지
않았다. 계산 실패가 아니라 설명용 방법론·거래·일지 원문과 큰 DecisionPacket을 한
응답에 묶은 전송 실패였다.

## 2. 수정 계약

1. DecisionPacket 크기와 남은 도구 예산을 첫 호출에서 먼저 계산한다.
2. 예산이 좁으면 `TRANSPORT_COMPACT`로 전환한다. DecisionPacket과 고정 세션은
   그대로 두고 낮은 권위의 방법론·거래·일지 원문만 축약한다.
3. compact 결과도 한도를 넘는 극단적 경우 `SESSION_BOOTSTRAP`을 반환한다. 최소
   ContextEnvelope, packet identity, 고정 session ID를 먼저 전달하고 같은 세션의
   목적별 `chronos_*` 계산을 계속한다.
4. 사용자가 질문을 다시 쓰거나 “계산 계속” 문구를 넣을 필요가 없다.
5. 남은 도구의 실제 출력 초과는 `CHRONOS_OUTPUT_LIMIT`으로 분리한다. DB·데이터 장애
   `CHRONOS_UNAVAILABLE`과 혼동하지 않는다.
6. 주문 계산 응답은 canonical plan을
   `quantity_authority.canonical_execution_plan`에 한 번만 담는다.
   `execution.plan_reference`는 kind·ID·hash 위치만 가리켜 같은 plan 전문의 중복 전송을
   제거한다.

## 3. 안전성

- compact/bootstrap은 실행 권위나 입력을 다시 계산하지 않는 전송 표현이다.
- packet/session 계보, plan hash 검증, 모델 자체 산술 금지, 자동 주문 OFF는 유지된다.
- 설명 원문 축약은 계산 보류 사유가 아니다.
- 필수 의미 범위나 packet identity가 실제로 깨진 경우는 계속 fail-closed다.

## 4. 검증

- 큰 패킷은 첫 호출 전에 compact 표현을 선택한다.
- compact 설명도 한도를 넘으면 세션 bootstrap이 반환되고 같은 session ID로 M1
  canonical plan을 계산할 수 있다.
- compact에서 거래 원문·건수 축약은 `TRUNCATED`, 전송 상태는
  `TRANSPORT_COMPACT`로 공개된다.
- 임의 도구 결과 초과는 `CHRONOS_OUTPUT_LIMIT`이며 DB 복구를 잘못 안내하지 않는다.
- 계산 응답에는 canonical plan 전문이 한 번만 존재한다.
