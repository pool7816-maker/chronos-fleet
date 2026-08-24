# Phase 47-C — 구독형 AI용 Chronos 읽기 전용 MCP

기준일: 2026-08-10
상태: 구현 완료, 사용자 전역 미등록, `D:\chronos-advisor` 전용 프로젝트로 격리,
ASK–MCP ContextEnvelope 의미 동등성 적용. Phase 54의 현재 세션·범위 계약 반영

## 1. 무엇이 달라졌는가

Codex·Claude처럼 사용자가 이미 로그인한 AI 앱이 Chronos의 최신 판단을 직접 읽을
수 있는 로컬 MCP 서버를 추가했다. 이 경로는 OpenAI·Anthropic API 키를 사용하지
않고 질문별 API 과금을 만들지 않는다. AI 공급자가 달라져도 같은 DecisionPacket과
같은 결정론 주문 계산기를 사용한다.

MCP 연결은 전략을 바꾸지 않는다. `authority.production`이 현재 실전 전략이고,
`authority.destination`은 장기 전환 목적지다. `adaptive_live=false`인 동안 새 전략은
`REVIEW_ONLY`이며 AI가 임의로 승격할 수 없다. 데이터나 현금·스냅샷 게이트가
`BLOCKED_*`이면 신규 매수 추천도 함께 중단한다.

Chronos MCP는 사용자 전역 설정에 등록하지 않는다. Phase 54부터 전용 프로젝트가
시작한 MCP 프로세스에만 `CHRONOS_SCOPE_MODE=dedicated_project`를 주어 투자 질문을
접두어 없이 처리한다. `크로노스:` 접두어는 계속 허용되며, `크로노스 제외`·
`일반 질문`은 명시 opt-out이다. 다른 프로젝트에는 이 기본 작동이 적용되지 않는다.

## 2. 제공 도구

| 도구 | 용도 |
|---|---|
| `chronos_get_advisor_context` | 매 메시지 첫 호출. 같은 시점의 전체 DecisionPacket과 의미 동등 ContextEnvelope |
| `chronos_get_current_status` | 시장·보유·현금·활성 전술·전환·실행 상태 |
| `chronos_get_strategy_authority` | 생산/목적지 전략, 전환 단계와 승격 관문 |
| `chronos_get_decision_packet` | 질문별 전체 DecisionPacket; 주문 문장은 결정론 계산 포함 |
| `chronos_get_tactics` | 17개 전술 전체 또는 활성 전술과 근거 |
| `chronos_plan_order` | 단일 가상 주문의 환율·정수 수량·비용·현금·한도·사후 비중 |
| `chronos_plan_contribution` | 월 적립금의 전략 게이트·Step 0·70/30·파킹 계산 |
| `chronos_plan_paired_rebalance` | 승인 짝매도의 두 다리 계산. 선택 비교 목적지 입력 시 동일 스냅샷 단일 comparison plan |
| `chronos_plan_m1_transition` | 정책 우선 재원 축소·QQQM 확보, 선택 결제현금·신규자금·부족액과 명시 재원 대안 비교 |
| `chronos_plan_deep_buy_scenario` | MDD·최초 탄약·선발대 체결·20/60일선 확인의 딥바이 그림자 계산 |
| `chronos_explain_evidence` | 허용된 방법론·임계값·데이터·권위·현금·전환 근거 |

모든 도구는 MCP에 `readOnlyHint=true`, `destructiveHint=false`,
`idempotentHint=true`, `openWorldHint=false`로 등록된다. 임의 SQL, 파일 경로, 수집,
마이그레이션, DB write, 실제 주문 도구는 존재하지 않는다. 서버 프로세스는 기존
지정 기록자 여부와 별개로 모든 SQLite 연결에 `PRAGMA query_only=ON`을 강제한다.
하위 수집기의 진단 출력은 stderr로 보내 stdio JSON-RPC 스트림을 보호한다.

## 3. 설치와 연결

저장소 의존성을 설치한다.

```powershell
cd D:\chronos-fleet
venv\Scripts\python.exe -m pip install -r requirements.txt
```

서버 schema만 점검한다.

```powershell
venv\Scripts\python.exe -X utf8 check_chronos_mcp.py
```

실제 stdio 왕복과 운영 DB 읽기까지 점검한다.

```powershell
venv\Scripts\python.exe -X utf8 check_chronos_mcp.py --live
```

Codex는 사용자 전역 `~/.codex/config.toml`이 아니라 전용 프로젝트의
`D:\chronos-advisor\.codex\config.toml`만 사용한다. 재구성 원본은
[`config/chronos-advisor`](../config/chronos-advisor)이며, 독립 설정 예시는
[`config/mcp/chronos-codex.toml.example`](../config/mcp/chronos-codex.toml.example)이다.
Claude 호환 클라이언트는 설치 뒤
[`config/mcp/chronos-claude.json.example`](../config/mcp/chronos-claude.json.example)을
전용 프로젝트 범위로 연결한다.

설정 격리는 다음으로 점검한다.

```powershell
venv\Scripts\python.exe -X utf8 check_chronos_mcp_scope.py
```

`global_chronos_absent`, `project_chronos_enabled`, `tools_exact`,
`dedicated_scope_mode`, `model_pinned`, `activation_contract`,
`context_first_contract`가 모두 `true`여야 한다.

설정 뒤 AI 앱을 완전히 다시 시작하고 도구 목록에 `chronos_*` 11개가 나타나는지
확인한다. 이미 열린 대화는 새 MCP 서버를 자동 인식하지 않을 수 있으므로 새 작업에서
검사한다. Claude 실행 파일이 설치되지 않은 PC에서는 JSON 예시만 준비된 상태이며,
Claude 설치·로그인 뒤 같은 서버를 연결하면 된다. 로그인 자격증명을 Chronos가
읽거나 복사하지 않는다.

2026-08-10 현재 데스크톱 Codex 사용자 전역 설정에서는 `chronos`를 제거했고,
`D:\chronos-advisor` 전용 프로젝트에만 MCP·AGENTS 활성화 계약을 설치했다. 이 폴더를
Codex의 별도 로컬 프로젝트로 열고 앱을 완전히 재시작한 뒤 사용한다. 현재 열린 작업에는
새 범위가 소급 반영되지 않는다. 재시작 뒤 사이드바에 보이지 않으면 `프로젝트/폴더
열기`에서 `D:\chronos-advisor`를 한 번 선택한다.

## 4. 사용 예

- `현재 상태와 실전 전략/목적지 전략 차이를 알려줘.`
- `QLD 100만원을 보유 현금으로 사면 어떻게 돼?`
- `월 적립금 100만원을 지금 규칙으로 배분해줘.`
- `현재 활성 전술과 해제 근거를 설명해줘.`

`일반 질문: 파이썬 코드를 고쳐줘`, `크로노스 제외: QLD가 뭐야?`처럼 명시적으로
제외했거나 Chronos와 무관한 질문은 도구를 사용하지 않는다.

AI가 숫자를 설명할 때는 응답에 포함된 `packet_id`, `as_of`, 생산 전략, 전환 단계,
실행 상태를 함께 확인한다. 이전 대화의 숫자와 새 패킷이 다르면 새 패킷을 우선한다.

각 Chronos 메시지에서 AI는 `chronos_get_advisor_context`를 가장 먼저 한 번
호출한다. 이 도구는 한 번의 운영 DB 읽기로 다음을 묶는다.

- 실행 권위: 전체 DecisionPacket v1
- 설명 근거: 방법론·임계표, 최근 실체결 30건, 기본 일지 주간 3·월간 2·분기 1
- 의미 범위: 생산/목적지·전환, 데이터, 레짐, 보유·현금·밴드, 17개 전술, 실행 게이트
- 대화 방식: ASK는 ephemeral이므로 최근 6개를 봉투에 넣고, 네이티브 Codex는 현재
  채팅이 이력을 보유하므로 `native_client_session`으로 표시

문맥 예산에서 최신 주간·월간·분기 각 1개를 먼저 보존한 뒤 선택 일지와 사령관 메모를
오래된 순으로 제외한다. 포함·제외 파일과 사유를 ContextEnvelope에 남긴다.
DecisionPacket·방법론·최근 체결은 일지 때문에 제거하지 않으며, 누락된 필수 의미
범위나 packet ID 불일치는 `CHRONOS_UNAVAILABLE`로 닫힌다.

전체 첫 응답이 150,000자 전송 한도에 가까우면 `TRANSPORT_COMPACT`가 방법론·거래·
일지 원문만 줄이고 DecisionPacket과 고정 session을 보존한다. 그래도 큰 경우
`SESSION_BOOTSTRAP`이 최소 ContextEnvelope와 session ID를 먼저 반환하며, AI는 같은
세션으로 목적별 계산을 계속한다. 이는 DB 장애가 아니고 질문 재작성도 필요 없다.

네이티브 Codex 자체의 웹검색을 별도로 사용한 경우 그 결과는 이 번들 밖의
`RESEARCH_ONLY` 외부 정보다. 출처를 표시하고 DecisionPacket·밴드·현금·주문·전환
상태를 덮지 않는다. 웹검색 가능 여부는 클라이언트 기능·설정에 따르며 MCP가 자동으로
켜거나 대신 실행하지 않는다.

## 5. 장애와 복구

- `CHRONOS_UNAVAILABLE`: Google Drive 연결과 `CHRONOS_DB_PATH`를 확인한 뒤
  `check_chronos_mcp.py --live`를 다시 실행한다.
- `CHRONOS_OUTPUT_LIMIT`: DB 장애가 아니라 특정 도구 결과의 전송 크기 문제다. 같은
  고정 세션의 더 작은 허용 도구를 사용하며 누락 수치를 모델이 만들지 않는다.
- `CHRONOS_SCOPE_REQUIRED`: 전용 프로젝트 설정과 opt-out 표현을 확인한다.
- `DECISION_SESSION_REQUIRED`: 현재 메시지에서 컨텍스트를 먼저 다시 조회한다.
- `PLAN_LINEAGE_MISMATCH`: 수량을 폐기하고 새 판단 세션에서 재계산한다.
- `BLOCKED_DATA`: 수집·신선도 문제를 Chronos 시스템 상태 화면에서 복구한다. AI는
  신규 매수를 제안하지 않는다.
- `BLOCKED_CASH`: 브로커 현금·결제가능액 대사를 갱신한다.
- `NEEDS_FUNDING_SOURCE`: 신규 적립, 기존 현금, 짝매도, 다음 적립 대기 중 사용자가
  선택한다. MCP와 AI가 자동 매도를 만들지 않는다.
- 도구가 보이지 않음: `D:\chronos-advisor` 프로젝트인지 확인하고 앱을 완전히
  재시작한다. 일반 프로젝트에서 도구가 안 보이는 것은 정상이다.

## 6. 범위 밖

네이티브 MCP와 Streamlit ASK는 같은 DecisionPacket 실행 권위를 사용한다. 전송 방식은
다르다. ASK는 매 요청 새 ephemeral 세션에 ContextEnvelope를 보내고, 네이티브 앱은
현재 대화 세션을 유지하면서 매 메시지 새 기준 번들을 읽는다. 어느 경로도 실패 시
유료 API로 자동 전환하지 않는다.
