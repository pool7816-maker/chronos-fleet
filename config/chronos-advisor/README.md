# 크로노스 어드바이저

이 폴더를 Codex에서 별도의 로컬 프로젝트로 열어 사용한다. 일반 Codex 프로젝트에는
Chronos MCP가 노출되지 않는다.

## 권장 구성

- 프로젝트 소스: `D:\chronos-advisor` 하나만 사용
- 추가하지 않음: `D:\chronos-fleet`, `D:\chronos-fleet-worktrees`, Google Drive 전체
- 코드 변경은 별도의 `D:\chronos-fleet` 개발 프로젝트에서 수행
- 운영 DB와 일지는 읽기 전용 MCP가 필요한 범위만 선별

## 사용 절차

1. Codex에서 `D:\chronos-advisor`를 연다.
2. `/mcp`에서 `chronos` 연결과 읽기 전용 도구 **11개**를 확인한다.
3. 투자 시스템 질문은 접두어 없이 질문한다. `크로노스:` 접두어도 계속 허용된다.
4. Chronos를 쓰지 않을 질문은 `일반 질문:` 또는 `크로노스 제외:`로 시작한다.
5. 주문·전환 답변에서는 `decision_session_id`, `packet_id`, `plan_id`, `plan_hash`와
   `hash_verified=true`를 확인한다.

예시:

- `현재 실전 전략과 목적지 전략 차이를 알려줘.`
- `QLD 100만원을 보유 현금으로 사면 어떻게 돼?`
- `월 적립금 100만원을 현재 규칙으로 배분해줘.`
- `QQQ MDD -20%이고 QQQM 선발대는 체결했어. 20일선 3거래일 안착 확인,
  가용자금 100만원으로 딥바이 그림자를 계산해줘.`
- `외부 자료도 찾아서 현재 판정과 따로 비교해줘.`
- `QLD를 25%까지 줄일 때 CTA 매수안과 QQQM 매수안을 같은 기준으로 비교해줘.`
- `일반 질문: 파이썬 dataclass가 뭐야?`

이 프로젝트의 MCP는 읽기 전용이다. 실제 주문이나 DB 변경은 할 수 없다. 각 Chronos
질문에서는 `chronos_get_advisor_context`가 먼저 호출되고, 그때 고정된 단일 판단
세션 안에서만 추가 계산이 허용된다.

주문형 답변의 `운용 전제`에는 시장 상태·경제 4분면·Crisis·활성 전술·기준일·
데이터 게이트가 표시되어야 한다. `STALE_EXECUTION_INPUTS`이면 수량 대신 계산 계획의
`stale_inputs`에 기록된 실제 원인과 복구 조건을 확인한다.

대안 비교는 과거 답변 숫자를 빼서 만들지 않는다. 동일 동결 세션에서 두 목적지를
한 번에 계산한 `PAIRED_REBALANCE_COMPARISON`과 하나의 `plan_id/hash`가 있어야 한다.
모든 주문형 답변 마지막 줄에는 도구가 준 `검증: hash_verified=true ...` 전문이
표시되어야 한다.

M1 질문은 전용 `M1_TRANSITION` 계산기만 사용한다. 답변에서 실제 `plan.kind`, 전체
Hard Cap 우선순위, 결제현금 실제 사용액·사후 잔액, QQQM+위성 사후 통합 비중을
확인한다. 같은 전환의 후속 질문은 직전 동결 판단 세션을 이어 쓴다.

프로젝트 기본값은 `gpt-5.6-sol`·추론 `high`다. Codex 클라이언트에서 명시적으로
다른 모델을 선택하면 실제 적용 모델이 우선하므로 답변 표시값을 확인한다.
