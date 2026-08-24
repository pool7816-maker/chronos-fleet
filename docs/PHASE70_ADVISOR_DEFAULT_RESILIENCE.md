# Phase 70 — 어드바이저 기본 복원력·위성 근거 배선

> 적용일: 2026-08-24 KST  
> 범위: 읽기 전용 MCP·ContextEnvelope·M1/적립/전환 위성 근거  
> 전략·밴드·DB·자동 주문 권한 변화: 없음

## 1. 실사용 답변 감사

동일 동결 세션의 답변에서 생산 정책 `adaptive_growth_v2`, 보관 정책 `legacy_v5`,
`M1_TRANSITION` 계보, RSSY 즉시 검토와 RSSB·CTA 자연 희석 관찰, 결제현금 선택과
실사용 분리, QLD→CTA Hard Cap 차단, QLD→QQQM 비교 방향은 계산기 결과와 일치했다.

다음 두 항목은 수정이 필요했다.

1. 운영 DB에는 CRWD·GOOGL·ISRG·NVDA의 집중그룹이 모두 확정돼 있지만 M1 통합 성장
   버킷이 그 정본 사전을 전달받지 않아 `INCOMPLETE`로 잘못 표시했다.
2. 같은 동결 시장·보유라도 질문별 결과 패킷 크기와 `execution`/`balanced` 일지
   프로필이 달라 한 호출은 `TRUNCATED`, 다음 호출은 `FULL`일 수 있다. 기존 출력은
   이 상태의 적용 범위를 명시하지 않아 앞선 계산의 일지 상태를 소급해 바꾼 것처럼
   보일 수 있었다.

## 2. 수정 계약

- M1, 짝매도 비교, 신규 적립 그림자, Hard Cap 그림자, 운용 콘솔의 adaptive 판단이
  모두 `satellite_theme_by_ticker` 정본 사전을 소비한다.
- M1 `integrated_growth_bucket`은 매매 전·후 집중그룹 증거 상태, 미분류 티커,
  그룹별 비중, 위반 목록을 canonical 필드로 제공한다. 모델이 이를 추정하지 않는다.
- `journal_delivery`는 현재 호출의 결과 패킷 ID, 프로필, 상태, 전송/예산 문자수,
  포함·축약·제외 수를 한 묶음으로 제공한다.
- 일지 상태의 범위는 `CURRENT_CONTEXT_CALL_ONLY`다. 다른 질문 호출의 상태를 현재
  호출 상태로 덮어쓰지 않는다.
- 일지가 `TRUNCATED` 또는 `METADATA_ONLY`여도 실행 권위인 DecisionPacket과
  canonical plan은 계속 사용한다. `user_instruction_required=false`이므로 사용자가
  질문마다 계산 계속 문구를 반복할 필요가 없다.

## 3. 실데이터 확인

운영 DB 읽기 전용 재현에서 위성 집중그룹은 다음처럼 완전하게 전달됐다.

- AI 플랫폼·인프라: GOOGL, NVDA
- 클라우드·사이버보안: CRWD
- 헬스케어·로보틱스: ISRG

M1 결과는 `satellite_theme_evidence=AVAILABLE`, 미분류 0개를 반환했다. 일지 전달
요약은 계산 계속 정책과 사용자 반복 문구 불필요 상태를 함께 반환했다. 실제 주문,
DB 쓰기, 전략 승격은 수행하지 않았다.

## 4. 사용 규칙

사용자는 평소 질문만 하면 된다. 일지 상태를 확인하고 싶을 때만 “이번 호출의 일지
프로필과 축약 상태도 보여줘”라고 요청한다. 이 문장은 계산을 살리기 위한 주문이
아니라 표시 범위를 늘리는 선택 요청이다.
