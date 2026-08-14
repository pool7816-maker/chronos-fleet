# Phase 54 — 크로노스 어드바이저 네이티브 안전 경화

기준일: 2026-08-14  
상태: 구현·비실 API 회귀검사 완료, 운영 DB/Drive 읽기 전용 확인  
전략·주문 권한 변화: 없음

## 1. 목적

전용 Codex 프로젝트의 네이티브 상담을 ASK와 같은 계산 권위에 연결하되, 서로 다른
시점의 패킷 수량 혼합과 모델 자체 산술을 차단한다. 상담 편의 때문에 전략 권한,
DB 쓰기, 수집, 실제 주문 권한을 넓히지 않는다.

## 2. 프로젝트 경계

- 표시명은 `크로노스 어드바이저`, 실제 경로는 `D:\chronos-advisor`다.
- 프로젝트 소스는 해당 폴더 하나다. `D:\chronos-fleet`,
  `D:\chronos-fleet-worktrees`, Google Drive 전체를 추가하지 않는다.
- 운영 코드·DB·일지는 읽기 전용 MCP가 allowlist 도구를 통해 필요한 범위만 읽는다.
- 코드 변경은 별도 `D:\chronos-fleet` 개발 프로젝트와 `codex/*` worktree에서 한다.

## 3. MCP 도구와 범위

프로젝트 허용 도구는 서버와 같은 11개다. Phase 53 계산기 3개를 전용 프로젝트
설정·검사기·문서에도 추가했다.

- 상태·권위·패킷·전술·근거 6개
- 단일주문·적립·짝매도·M1·딥바이 계산 5개

`CHRONOS_SCOPE_MODE=dedicated_project`는 이 프로젝트가 시작한 MCP 프로세스에서만
접두어 없는 Chronos 질문을 허용한다. `크로노스 제외`·`일반 질문`은 명시 opt-out이며,
사용자 전역 MCP는 계속 금지한다.

## 4. 단일 판단 세션

각 Chronos 메시지는 `chronos_get_advisor_context`를 먼저 한 번 호출한다. 서버는
20분·최대 32개 한도의 `decision_session_id`를 만들고 다음 입력을 동결한다.

- regime 결과
- planning context
- 루트 DecisionPacket identity
- 시장·포트폴리오·종목가격·현금·정책 기준일

모든 보조 조회는 루트 패킷을 읽고, 모든 계산기는 같은 동결 planning context를
재사용한다. 세션이 없거나 만료되면 `DECISION_SESSION_REQUIRED`로 닫힌다.

## 5. 수량 권위

모든 실행 계획은 본문에서 다시 계산한 SHA-256과 `plan_id`를 검증한다. 성공한
결과만 다음 필드를 제공한다.

- `decision_session_id`
- 루트 `packet_id`
- `plan_id` / `plan_hash`
- `hash_verified=true`
- `canonical_execution_plan`
- `model_arithmetic_allowed=false`
- `packet_mixing_allowed=false`

검증 실패는 `PLAN_LINEAGE_MISMATCH`이며 수량 설명을 중단한다. 네이티브 자유문장의
숫자는 권위가 아니다. 계산 수치는 canonical plan에서 그대로 옮길 때만 유효하다.

## 6. M1 재원과 증거 분리

M1은 CTA 순매도대금·기존 결제완료 현금·신규자금을 각각 표시한다. 기존 현금은
`include_settled_cash=true`로 사용자가 선택했을 때만 포함하며, 현금 대사가 유효하지
않으면 `BLOCKED_CASH`다. 기존 현금은 이미 총자산 분모에 있으므로 목표 총자산에
다시 더하지 않는다.

보유수량·가격 증거(`quantity_evidence`)와 FIFO·평단·세금원가
(`tax_basis_evidence`)는 독립 상태다. FIFO가 불완전해도 수량 증거가 완전하면 수량,
대금, 사후비중을 계산할 수 있지만 실현손익·평단 방향은 단정하지 않는다.

## 7. 일지 정책

네이티브 기본 프로필은 최신 주간 3·월간 2·분기 1의 `balanced`다.

| 프로필 | 주간 | 월간 | 분기 | 용도 |
|---|---:|---:|---:|---|
| execution | 1 | 1 | 1 | 주문·수량 검토 |
| balanced | 3 | 2 | 1 | 기본 전략 상담 |
| deep | 4 | 3 | 2 | 심층 방법론 검토 |

원문 전체 대신 앞·결론부를 보존한 제한 길이 근거를 전송한다. 최신 주·월·분기 각
1개를 예산에서 먼저 보존하고, 선택·제외 파일, 원문/전송 글자 수, SHA-256, 제외
사유를 ContextEnvelope에 기록한다. 일지 결손은 숨기지 않는다. 앱 사령관 메모는
`include_commander_notes=true`일 때만 최근 기간 문서에서 제한적으로 포함한다.

## 8. 모델 표시

프로젝트 기본 모델은 `gpt-5.6-sol`, 기본 추론은 `high`다. 이는 프로젝트 기본값이며
클라이언트의 명시 선택이 우선할 수 있으므로 답변에서는 기본값과 실제 적용값을
구분한다. 새 모델을 자동 승격하지 않고 별도 회귀평가와 사용자 승인 뒤 변경한다.

## 9. 검증

- Python 265개 compile 통과
- 집중 회귀 39개 통과
- `pytest -m "not live_api"`: 1,090개 통과·17개 제외
- 운영 DB/Drive stdio live: 도구 11개, 단일 세션, 일지 주간 3·월간 2·분기 1 확인
- 운영 DB의 비용·위험헌법 저장 상태를 읽기 전용 확인
- 변경 전 로컬 master·GitHub·Drive 인수인계 미러 SHA 일치 확인

실제 주문, adaptive 승격, DB 쓰기, 수집, 자동 모델 업데이트는 수행하지 않았다.
