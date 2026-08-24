# Phase 69 — 어드바이저 컨텍스트·차단 설명 정합

> 적용일: 2026-08-24 KST  
> 범위: 읽기 전용 MCP·ContextEnvelope·M1 설명 계약  
> 전략·밴드·DB·자동 주문 권한 변화: 없음

## 1. 발견된 문제

실사용에서 최신 주간·월간·분기 일지의 원문 예약량이 남은 컨텍스트 예산보다 크면
`INVALID_INPUT`으로 첫 호출 전체가 실패했다. DecisionPacket은 일지와 별도 실행
권위인데도 보조자료 길이 때문에 패킷·고정 세션·canonical plan을 받지 못했다.

결제현금은 날짜가 최신이어도 `MIGRATED_REFERENCE`이면 실제 주문 재원 증거가 아니다.
기존 차단은 안전했지만 한 번 재확인과 현금 제외 재계산 경로가 구조화되지 않아 날짜
노후화 문제처럼 보였다. 또한 현금 차단으로 M1이 조기 종료하면 현재 Hard Cap 구조
위반 목록까지 빠지는 문제가 있었다.

## 2. 수정 계약

- 오래된 선택 일지를 먼저 제외한다.
- 최신 주간·월간·분기 각 1개는 참조를 유지하되 예산에 따라 `FULL`, `TRUNCATED`,
  `METADATA_ONLY`로 낮춘다.
- 축약 상태·건수·원문/전송 문자수·해시를 ContextEnvelope에 남긴다.
- 일지 축약은 DecisionPacket·고정 세션·canonical plan 폐기 사유가 아니다.
- `BLOCKED_CASH`에서는 알려진 원장/브로커 현금, 확인 출처, 사용자 확인 여부와
  `기존 현금을 쓸 때 한 번 재확인` / `현금 제외 재계산` 두 경로를 제공한다.
- 현금 때문에 수량은 차단해도 모든 구조 Hard Cap 위반, 즉시 축소 검토, 자연 희석
  관찰은 계속 계산해 숨기지 않는다.

## 3. Hard Cap 용어

| 필드 | 의미 |
|---|---|
| `structural_hard_cap_breaches` | 현재 Hard Cap을 넘은 모든 자산 |
| `immediate_hard_cap_actions` | 지속성·2%p 초과·위기 관문을 통과한 즉시 축소 검토 |
| `watched_hard_cap_breaches` | 구조 위반이나 즉시 관문 전인 신규매수 중지·자연 희석 관찰 |

현재 운영 스냅샷 재현에서는 RSSY·CTA·RSSB가 구조 위반이고, RSSY가 즉시 검토,
CTA·RSSB가 관찰로 분리됐다. 이는 스냅샷 의존 결과이며 문서 수치를 주문에 쓰지 않는다.

## 4. 검증

- 실제 실패 크기의 M1 질문 패킷에서 최신 주·월·분기 1개씩을 `TRUNCATED`로 남기고
  패킷·세션을 정상 생성했다.
- QLD→CTA 질문은 일지 오류 없이 `PAIRED_REBALANCE`를 만들고 CTA 목적지
  `DIVERGENT_HARD_CAP`을 유지했다.
- M1은 `M1_TRANSITION`, 단일 plan ID/hash, 전체 구조/즉시/관찰 분류를 반환했다.
- 결제현금 포함 계획은 `MIGRATED_REFERENCE`를 자동 승격하지 않고 수량을 차단했다.
- 실제 주문과 DB 쓰기는 수행하지 않았다.

