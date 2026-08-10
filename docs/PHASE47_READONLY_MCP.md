# Phase 47-C — 구독형 AI용 Chronos 읽기 전용 MCP

기준일: 2026-08-10
상태: 구현 완료, 이 PC Codex 등록 완료·앱 재시작 필요, Claude는 설치 후 연결

## 1. 무엇이 달라졌는가

Codex·Claude처럼 사용자가 이미 로그인한 AI 앱이 Chronos의 최신 판단을 직접 읽을
수 있는 로컬 MCP 서버를 추가했다. 이 경로는 OpenAI·Anthropic API 키를 사용하지
않고 질문별 API 과금을 만들지 않는다. AI 공급자가 달라져도 같은 DecisionPacket과
같은 결정론 주문 계산기를 사용한다.

MCP 연결은 전략을 바꾸지 않는다. `authority.production`이 현재 실전 전략이고,
`authority.destination`은 장기 전환 목적지다. `adaptive_live=false`인 동안 새 전략은
`REVIEW_ONLY`이며 AI가 임의로 승격할 수 없다. 데이터나 현금·스냅샷 게이트가
`BLOCKED_*`이면 신규 매수 추천도 함께 중단한다.

## 2. 제공 도구

| 도구 | 용도 |
|---|---|
| `chronos_get_current_status` | 시장·보유·현금·활성 전술·전환·실행 상태 |
| `chronos_get_strategy_authority` | 생산/목적지 전략, 전환 단계와 승격 관문 |
| `chronos_get_decision_packet` | 질문별 전체 DecisionPacket; 주문 문장은 결정론 계산 포함 |
| `chronos_get_tactics` | 17개 전술 전체 또는 활성 전술과 근거 |
| `chronos_plan_order` | 단일 가상 주문의 환율·정수 수량·비용·현금·한도·사후 비중 |
| `chronos_plan_contribution` | 월 적립금의 전략 게이트·Step 0·70/30·파킹 계산 |
| `chronos_explain_evidence` | 허용된 방법론·임계값·데이터·권위·현금·전환 근거 |

모든 도구는 MCP에 `readOnlyHint=true`, `destructiveHint=false`,
`idempotentHint=true`, `openWorldHint=false`로 등록된다. 임의 SQL, 파일 경로, 수집,
마이그레이션, DB write, 실제 주문 도구는 존재하지 않는다. 서버 프로세스는 기존
지정 기록자 여부와 별개로 모든 SQLite 연결에 `PRAGMA query_only=ON`을 강제한다.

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

Codex는 [`config/mcp/chronos-codex.toml.example`](../config/mcp/chronos-codex.toml.example),
Claude 호환 클라이언트는
[`config/mcp/chronos-claude.json.example`](../config/mcp/chronos-claude.json.example)을
사용한다. 기존 사용자 설정 전체를 교체하지 말고 `chronos` 블록만 병합한다. DB
위치가 다르면 `CHRONOS_DB_PATH`만 실제 절대경로로 바꾼다.

설정 뒤 AI 앱을 완전히 다시 시작하고 도구 목록에 `chronos_*` 7개가 나타나는지
확인한다. 이미 열린 대화는 새 MCP 서버를 자동 인식하지 않을 수 있으므로 새 작업에서
검사한다. Claude 실행 파일이 설치되지 않은 PC에서는 JSON 예시만 준비된 상태이며,
Claude 설치·로그인 뒤 같은 서버를 연결하면 된다. 로그인 자격증명을 Chronos가
읽거나 복사하지 않는다.

2026-08-10 현재 데스크톱 Codex 사용자 설정에는 `chronos` 서버가 등록되어 있고
TOML 재파싱까지 통과했다. 현재 열린 작업에는 소급 주입되지 않으므로 앱을 완전히
재시작한 뒤 새 작업에서 7개 도구 노출을 확인한다.

## 4. 사용 예

- “Chronos 현재 상태와 실전 전략/목적지 전략 차이를 알려줘.”
- “QLD 100만원을 보유 현금으로 사면 수량·부족액·사후 비중이 어떻게 돼?”
- “월 적립금 100만원을 지금 규칙으로 배분해줘.”
- “현재 활성 전술과 각각의 발동·해제 근거를 설명해줘.”
- “데이터 차단이면 매수를 제안하지 말고 복구 조건만 알려줘.”

AI가 숫자를 설명할 때는 응답에 포함된 `packet_id`, `as_of`, 생산 전략, 전환 단계,
실행 상태를 함께 확인한다. 이전 대화의 숫자와 새 패킷이 다르면 새 패킷을 우선한다.

## 5. 장애와 복구

- `CHRONOS_UNAVAILABLE`: Google Drive 연결과 `CHRONOS_DB_PATH`를 확인한 뒤
  `check_chronos_mcp.py --live`를 다시 실행한다.
- `BLOCKED_DATA`: 수집·신선도 문제를 Chronos 시스템 상태 화면에서 복구한다. AI는
  신규 매수를 제안하지 않는다.
- `BLOCKED_CASH`: 브로커 현금·결제가능액 대사를 갱신한다.
- `NEEDS_FUNDING_SOURCE`: 신규 적립, 기존 현금, 짝매도, 다음 적립 대기 중 사용자가
  선택한다. MCP와 AI가 자동 매도를 만들지 않는다.
- 도구가 보이지 않음: 클라이언트 설정 병합 여부를 확인하고 앱을 완전히 재시작한다.

## 6. 범위 밖

Phase 47-C는 네이티브 AI 앱에서 Chronos를 읽는 경로다. Streamlit ASK 안에서 Codex나
Claude 구독 세션을 호출하는 standalone CLI/SDK adapter는 다음 단계다. 이 후속 작업도
동일 DecisionPacket을 사용하며, 실패 시 API로 자동 전환하지 않는다.
