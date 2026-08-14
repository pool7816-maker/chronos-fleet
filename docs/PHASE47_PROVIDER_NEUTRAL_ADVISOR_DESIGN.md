# Phase 47 — 공급자 중립 AI 참모 설계

> 설계 기준일: 2026-08-10
> 상태: **P47-A/B/C/D1/D2/D3/D4 구현 · Codex 월정액 ASK 기본 경로 · 감사/P47-G 대기**
> 범위: ASK의 판단 컨텍스트·AI 공급자 경계·월정액/로컬/API 라우팅
> 비범위: 전략 승격, 실제 주문, DB schema 변경, 기존 API 호출 경로 즉시 교체

## 0. 결론

Chronos의 AI 상담을 특정 모델에 묶지 않고 다음 두 방식으로 제공한다.

1. **AI 앱 안에서 질문**: Codex·Claude 같은 네이티브 클라이언트가 Chronos의
   읽기 전용 도구를 호출한다.
2. **Chronos ASK에서 질문**: ASK가 동일한 판단 패킷을 Codex 월정액,
   Claude 월정액, 기존 API, 향후 로컬 모델 중 사용자가 고른 경로에 전달한다.

어느 모델을 쓰더라도 전략 판단의 정본은 모델이 아니라 Chronos다. 모델에는 이미
계산된 생산 전략, 목적지 전략, 전환 단계, 데이터 상태, 레짐, 17개 전술, 보유·현금,
실행 게이트를 하나의 버전 고정 **DecisionPacket**으로 전달한다. AI는 이를 설명하고
비교하며 질문에 맞게 정리할 뿐 전략 권한·주문 가능 상태·현금 부족을 바꾸지 못한다.

월정액 경로가 로그아웃·사용량 제한·실행 파일 부재로 실패해도 유료 API로 자동
전환하지 않는다. API 사용은 화면에 과금 경로를 표시하고 사용자가 명시적으로
허용한 요청에서만 가능하다.

## 1. 설계 목적

### 1.1 반드시 달성할 것

- 같은 시점의 같은 질문은 공급자가 달라도 동일한 숫자·권한·차단 사유를 받는다.
- 현재 실제 운용 전략과 장기 목적지 전략을 항상 구분한다.
- M0→M1→M2→FULLY_LIVE 전환이 일어나면 다음 질문부터 새 권한이 자동 반영된다.
- 현재 겹쳐 작동하는 전술과 판정 근거를 누락하지 않는다.
- 주문·월 적립 질문은 AI보다 먼저 결정론 계산기를 통과한다.
- `BLOCKED_*` 상태에서는 모델 호출 없이도 안전한 답을 완성할 수 있다.
- 네이티브 AI 앱과 Chronos ASK가 같은 데이터 계약을 사용한다.
- 공급자 인증정보, DB 경로, 일지 원문을 불필요하게 외부에 보내지 않는다.
- 화면을 여는 것만으로 네트워크 호출·DB 쓰기·DDL이 발생하지 않는다.

### 1.2 하지 않을 것

- AI가 레짐·밴드·전술·전환 단계를 임의 재계산하거나 덮어쓰기
- AI 답변을 실제 주문 승인으로 사용
- 월정액 로그인을 API 키처럼 추출·복사·공유
- Gemini 월정액을 공식 지원이 확인되지 않은 자동화 경로에 억지로 연결
- 공급자 장애 때 사용자가 모르는 API 과금 발생
- MCP에 임의 SQL·파일 읽기·DB 쓰기·주문 도구 제공
- 모든 원시 시계열과 문서를 매 질문마다 통째로 전송

## 2. 현재 구조 감사와 문제 정의

현재 `pages/09_ask.py`는 한 파일에서 다음 일을 함께 수행한다.

- 질문 의도 분석
- 방법론·임계값·시장·보유·거래·일지 컨텍스트 조립
- 가상 주문·월 적립 결정론 계산
- OpenAI·Anthropic·Gemini API 요청
- 답변 후 안전 게이트와 UI 출력

이미 잘 갖춰진 부분도 있다.

- 컨텍스트 fingerprint와 15분 TTL·원천 revision 추적
- `execution_planner.py`의 데이터·스냅샷·전략·현금·비용 게이트
- 차단된 거래 질문의 외부 AI 호출 생략
- `ask_safety.py`의 전역 거래 가드
- 생산 `legacy_v5`와 목적지 `adaptive_growth_v1`의 두 시간축 안내
- `tactic_registry.py`의 17개 전술 SSOT

그러나 UI, 전략 컨텍스트, 공급자 전송이 결합되어 있어 다음 문제가 남는다.

1. 새 공급자를 추가할 때 ASK 페이지와 안전 로직을 함께 수정하게 된다.
2. 모델마다 받는 컨텍스트가 미세하게 달라질 수 있다.
3. Codex·Claude 앱에서 직접 묻는 경우 ASK와 같은 권위 데이터를 쉽게 재사용할 수
   없다.
4. 공급자 응답 성공 여부와 Chronos 판단의 유효성이 한 화면에서 혼동될 수 있다.
5. API와 월정액 경로의 과금·인증 의미가 분리되어 있지 않다.
6. 긴 문서 문자열을 반복 전송해 중요한 실행 권한이 컨텍스트 뒤로 밀릴 수 있다.

Phase 47은 기존 게이트를 없애는 작업이 아니라, 그 앞뒤 경계를 분리하여 모든 AI가
같은 권위 입력과 같은 안전 출력을 사용하게 하는 작업이다.

## 3. 변경할 수 없는 권위 계약

### 3.1 판단 우선순위

모든 DecisionPacket과 답변은 다음 순서를 보존한다.

1. 데이터 무결성·신선도·기록자 권위
2. 상품·보유·현금 정합
3. 포트폴리오 전체 위험
4. 시장 상태와 Crisis Type
5. 활성 전술과 충돌 우선순위
6. Hard floor/cap
7. Soft band/목표
8. 70/30 실행 규칙
9. 세금·수수료·환전 비용

경제 4분면과 연구 신호는 설명·제한 조정 자료다. 단독 주문 신호나 전략 승격
권한이 아니다.

### 3.2 두 시간축

`strategy_authority`는 항상 아래 두 축을 동시에 제공한다.

- `production`: 지금 실제 운용·ASK 지시를 지배하는 정책
- `destination`: 장기적으로 전환하려는 정책

`adaptive_growth_v1`이 실제 생산 권한을 얻으려면 적어도 다음 값이 동시에 참이어야
한다.

- 전환 phase가 `FULLY_LIVE`
- `structure_ready`, `momentum_ready`, `execution_ready`, `fully_live`
- 스냅샷 mode가 `adaptive_live`
- `orders_enabled=true`
- 정책 버전이 목적지 버전과 일치

그 전에는 답변을 다음 순서로 구성한다.

1. 현재 실제 판단
2. 목적지 전략 기준의 전환 방향
3. 둘의 정렬/충돌과 다음 사용자 승인

승격이 완료되면 별도 프롬프트 수정 없이 다음 DecisionPacket에서 adaptive가
`production`이 된다.

### 3.3 전술 전수 포함

패킷에는 아래 17개 전술을 전부 싣되, 활성·대기·비활성·차단 상태와 근거를
구분한다.

`deep_buy`, `counterattack`, `cutloss`, `bubble`, `hourglass`, `whipsaw`,
`vix_move`, `move_band`, `inflation`, `crisis_alpha`, `golden_signal`,
`panic_release`, `factor_rotation`, `reverse_vix`, `skew`, `ammo_snapshot`,
`tax`.

동시에 여러 전술이 활성화될 수 있다. 모델은 하나만 골라 나머지를 숨기지 않는다.
충돌 시에는 registry와 방법론이 정한 우선순위를 그대로 표시한다.

## 4. 목표 아키텍처

```mermaid
flowchart LR
    DB["Chronos DB·정본 문서"] --> CB["DecisionPacket Builder"]
    CALC["레짐·전술·주문 계산기"] --> CB
    CB --> VAL["Schema·권위·신선도 검증"]
    VAL -->|차단| LOCAL["결정론 로컬 답변"]
    VAL -->|통과| ROUTER["Provider Router"]
    ROUTER --> CX["Codex 월정액 adapter"]
    ROUTER --> CL["Claude 월정액 adapter"]
    ROUTER --> API["명시 승인 API adapters"]
    ROUTER --> LM["향후 local adapter"]
    CX --> GUARD["공급자 중립 Response Guard"]
    CL --> GUARD
    API --> GUARD
    LM --> GUARD
    LOCAL --> UI["ASK UI"]
    GUARD --> UI
    VAL --> MCP["읽기 전용 Chronos tools"]
    MCP --> NATIVE["Codex·Claude 네이티브 앱"]
```

핵심은 `DecisionPacket Builder`가 UI와 공급자로부터 독립되는 것이다. ASK와
네이티브 앱은 같은 builder·validator·계산기를 사용한다.

## 5. DecisionPacket v1

### 5.1 최상위 구조

```text
DecisionPacket
├─ identity
├─ question
├─ authority
├─ data_quality
├─ market
├─ portfolio
├─ tactics
├─ transition
├─ execution
├─ methodology
├─ research
└─ evidence
```

주요 필드는 다음과 같다.

| 영역 | 필수 내용 |
|---|---|
| `identity` | `schema_version`, `packet_id`, `packet_hash`, 생성시각, 기준시각 |
| `question` | 원문, 의도, 티커·금액·통화·기간 등 구조화 인자 |
| `authority` | 생산/목적지 정책, 전환 phase, 주문 허용 여부, 정책 revision |
| `data_quality` | 전체 상태, 결측·지연·차단, 원천 관측일·수집일·revision |
| `market` | Green/Orange/Red, 4분면, L0/L1, 위기유형, gear, 보조판정 |
| `portfolio` | 스냅샷 revision, 보유·비중, 현금·결제가능액, 노출, ammo |
| `tactics` | 17개 전체 상태, 활성 근거, 선후관계, override·충돌 |
| `transition` | 현재 단계, 준비 관문, 전환안, 정렬성, 부족 입력·승인 |
| `execution` | 주문/적립 계산 결과, 필요·부족액, 수량·환율·비용·사후비중 |
| `methodology` | 방법론·임계값 버전과 hash, 질문 관련 규칙 digest |
| `research` | 관찰 전용 결과, 표본·OOS 상태, 비권위 표시 |
| `evidence` | 화면 문구가 아닌 계산·DB·문서 근거의 식별자와 요약 |

### 5.2 필드 권위 등급

모든 판단 필드에는 다음 중 하나의 등급을 부여한다.

| 등급 | 의미 | 모델 허용 범위 |
|---|---|---|
| `EXECUTION_AUTHORITY` | 실제 지시·현금·주문 게이트 | 인용·설명만 가능 |
| `OVERRIDE_AUTHORITY` | hard cap·cutloss·차단 | 완화·무시 불가 |
| `EXPLANATORY` | 4분면·보조지표·맥락 | 해석 가능, 주문 승격 불가 |
| `RESEARCH_ONLY` | 후보·그림자·역할 감사 | 관찰로 명시 |
| `USER_NOTE` | 독립 일지·사용자 메모 | 사실/시스템 판정과 분리 |

### 5.3 데이터 최소화와 예산

항상 포함하는 핵심은 권위, 데이터 상태, 실행 게이트, 현재 보유·현금, 활성 전술,
전환 상태다. 원시 일별 시계열과 문서 전문은 포함하지 않는다.

컨텍스트가 길어지면 다음 순서로 축소한다.

1. 오래된 일별 독립 일지
2. 오래된 주간 일지
3. 질문과 무관한 월간·분기 설명
4. 비활성 전술의 장문 설명
5. 비관련 자산의 상세 보조지표

권위·차단·현금·사후비중·활성 전술은 절대 제거하지 않는다. 방법론은 전문 대신
버전·hash와 질문 관련 규칙 조각을 보내며, 추가 근거는 읽기 전용 도구로 조회한다.

### 5.4 재현성과 만료

- `packet_hash`는 정렬된 정규 JSON에서 계산한다.
- 공급자·모델·화면이 달라도 같은 입력이면 같은 hash다.
- 포트폴리오·정책·시장·현금·전환 revision 중 하나가 바뀌면 패킷을 재생성한다.
- TTL만 지나고 원천 revision이 같더라도 기준시각을 재검증한다.
- 이전 대화에서 만든 숫자는 새 패킷과 충돌하면 폐기하고 새 패킷을 우선한다.

## 6. 요청 처리 순서

1. 질문에서 일반 설명, 현황, 전환, 주문, 월 적립 의도를 구조화한다.
2. 현재 authoritative snapshot과 source revision을 읽는다.
3. 생산·목적지·전환 권한을 한 번만 합성한다.
4. 레짐·4분면·위기유형·17개 전술 상태를 계산한다.
5. 주문/적립 질문이면 기존 결정론 planner를 먼저 실행한다.
6. DecisionPacket을 만들고 schema·불변식을 검증한다.
7. 차단이면 외부 공급자를 호출하지 않고 결정론 답변을 반환한다.
8. 통과한 설명 요청만 선택 공급자에 전달한다.
9. 구조화 응답을 검사하고 공급자 중립 post-guard를 적용한다.
10. 결정론 결과를 위에, AI 설명을 아래에 표시하고 기준시각·공급자·과금 경로를
    함께 표시한다.

AI 문장은 결정론 실행표를 대체할 수 없다. 서로 충돌하면 화면은 AI 문장을 숨기거나
충돌 경고로 바꾸고 Chronos 결과만 유지한다.

## 7. 공급자 중립 계약

### 7.1 공통 인터페이스

구현 시 아래와 동등한 타입 계약을 둔다.

```python
class ProviderCapabilities:
    structured_output: bool
    conversation_resume: bool
    local_subscription_auth: bool
    tool_calling: bool
    usage_reporting: bool

class AdvisorRequest:
    request_id: str
    packet: DecisionPacket
    user_prompt: str
    response_schema: dict
    timeout_seconds: int

class AdvisorResponse:
    request_id: str
    provider: str
    model: str
    auth_mode: str
    text: str
    structured: dict | None
    usage: dict | None
    finish_reason: str
    warnings: list[str]

class AdvisorProvider:
    def probe(self) -> ProviderStatus: ...
    def invoke(self, request: AdvisorRequest) -> AdvisorResponse: ...
    def cancel(self, request_id: str) -> None: ...
```

`auth_mode`는 `subscription_native`, `api_key`, `local` 중 하나다. 모델명과 인증·과금
경로를 별도 필드로 유지하여 “Claude 모델을 Anthropic API로 사용”과 “Claude Code
월정액 세션 사용”을 혼동하지 않는다.

### 7.2 지원 adapter

| adapter | 인증·과금 경로 | 1차 용도 | 설계 상태 |
|---|---|---|---|
| `codex_subscription` | 저장된 ChatGPT/Codex 로그인 | ASK·네이티브 | 구현 우선 |
| `claude_subscription` | Claude Code Pro/Max 로그인 | ASK·네이티브 | 구현 우선, 실제 환경 probe 필수 |
| `openai_api` | OpenAI API key | 선택 fallback | 기존 기능 이관 |
| `anthropic_api` | Anthropic API key | 선택 fallback | 기존 기능 이관 |
| `gemini_api` | Gemini API key | 선택 fallback | 기존 기능 이관 |
| `gemini_subscription` | 미확정 | 없음 | 공식 자동화·인증 지원 확인 전 비활성 |
| `local_model` | 로컬 runtime | 민감정보·오프라인 | 구조화 출력 검증 뒤 선택 도입 |

Codex 내장은 공식적으로 ChatGPT 계정 로그인과 API 키 인증을 지원하고, CLI의
비대화형 실행과 SDK의 thread start/resume을 제공한다. 구현은 WindowsApps에 묶인
실행 파일을 직접 의존하지 않고 공식 standalone CLI 또는 SDK를 설치·탐지한다.

Claude는 Claude Code의 구독 로그인과 print mode를 이용한다. 다만 설치판·로그인
상태·구독 정책은 구현 시 `probe()`로 확인하며, OAuth credential을 Chronos가 읽거나
복사하지 않는다.

Gemini 월정액은 안정적이고 공식적인 로컬 자동화 인증 경로를 확인하기 전까지
지원으로 표시하지 않는다. 현재 Gemini API는 별도 adapter로 유지할 수 있다.

### 7.3 라우터 정책

라우터 상태는 다음으로 고정한다.

- `READY`
- `LOGIN_REQUIRED`
- `LIMITED`
- `UNAVAILABLE`
- `POLICY_UNVERIFIED`
- `RATE_LIMITED`
- `ERROR`

기본 선택은 사용자가 마지막으로 선택한 월정액 또는 로컬 경로다. 실패 처리:

1. 동일 경로에서 안전한 일시 오류만 1회 재시도한다.
2. 실패하면 로컬 결정론 답변은 유지하고 AI 설명만 실패로 표시한다.
3. 다른 월정액 경로를 추천할 수 있으나 자동 호출하지 않는다.
4. API는 현재 세션 또는 해당 요청에서 사용자가 과금 동의를 켠 경우만 호출한다.
5. 월정액→API silent fallback은 테스트로 금지한다.

## 8. 두 사용 표면

### 8.1 네이티브 AI 앱

Codex나 Claude 앱에서 직접 묻는 사용자를 위해 읽기 전용 Chronos 도구 서버를
제공한다. 최소 도구는 다음과 같다.

- `chronos_get_current_status`
- `chronos_get_strategy_authority`
- `chronos_get_decision_packet`
- `chronos_get_tactics`
- `chronos_plan_order`
- `chronos_plan_contribution`
- `chronos_explain_evidence`

도구는 엄격한 JSON schema와 출력 크기 제한을 사용한다. 임의 SQL, 임의 파일경로,
DB write, migration, 수집, 주문 실행은 제공하지 않는다. 도구 서버가 꺼져 있거나
데이터가 차단되면 AI가 추측하지 않고 연결/데이터 복구 방법만 안내한다.

네이티브 앱의 장점은 사용자가 이미 로그인한 월정액 대화 환경과 긴 상호작용을
그대로 쓰는 것이다. 단점은 Chronos 화면 안에서 대화를 이어가는 UX가 아니므로 ASK
내장 경로와 함께 제공한다.

### 8.2 Chronos ASK 내장

ASK는 다음 순서의 얇은 UI가 된다.

1. 현재 권한 배너: 생산 정책 / 목적지 / 전환 단계 / 주문 허용
2. 데이터 기준시각과 건강상태
3. 공급자 선택: Codex 월정액 / Claude 월정액 / API / 향후 로컬
4. 공급자 상태: 로그인 필요·사용 가능·제한·과금 경로
5. 질문 입력
6. 결정론 판단표
7. AI 설명
8. packet hash·근거·모델·응답시각 접기

API를 고르면 `이번 요청은 API 사용량이 과금될 수 있음`을 명시하고 요청 단위 또는
세션 단위 동의를 받는다. provider 선택이 바뀌어도 패킷과 안전 게이트는 바뀌지
않는다.

## 9. 응답 계약

### 9.1 공통 응답 schema

공급자에게 자유문만 요구하지 않고 다음 구조를 요청한다.

```text
summary
current_production_judgement
destination_transition_direction
alignment_and_conflicts
execution_constraints
active_tactics
evidence_refs
uncertainties
```

일반 시장 질문도 최소한 현재 권한과 데이터 기준시각을 보존한다. 주문·적립 질문은
결정론 planner의 수량, 환율, 수수료, 매수 후 비중, 필요·부족액을 그대로 인용한다.

### 9.2 공급자 중립 post-guard

응답 후 다음을 검사한다.

- `BLOCKED_*`인데 신규 매수를 권하는가
- `orders_enabled=false`인데 실행 가능하다고 표현하는가
- 목적지 전략을 현재 생산 지시로 바꾸었는가
- 현금·수량·사후비중이 planner와 다른가
- 연구 전용 결과를 확정 신호로 표현하는가
- 활성 전술 또는 hard override를 누락·완화하는가
- 기준시각·불확실성을 숨기는가

실패하면 AI 문장을 그대로 내보내지 않는다. 결정론 답변과 충돌 사유를 보여주고
응답 상태를 `GUARD_REJECTED`로 기록한다.

## 10. 보안·개인정보·운영 경계

- adapter는 각 공식 클라이언트의 로그인 상태만 사용하고 token 파일을 읽지 않는다.
- API 키는 기존 secret 저장 방식 밖으로 복제하지 않는다.
- 모델에는 공용 DB 실제 경로, 시스템 사용자명, 인증 cookie, 환경변수를 보내지
  않는다.
- 독립 일지는 기본적으로 요약·등급·기간만 보내며 원문 전송은 별도 선택으로 둔다.
- 도구 서버는 기본 read-only DB 연결과 allowlist query만 사용한다.
- ASK 페이지 로드에는 provider `probe()`도 외부 네트워크를 요구하지 않는 로컬
  설치·로그인 표식 확인만 허용한다. 실제 요청은 버튼 클릭 뒤에만 수행한다.
- 호출 timeout, child process 종료, stdout/stderr 크기 제한을 둔다.
- 외부 웹검색 결과는 Chronos 계산 근거와 별도 `external_research` 영역에 두며,
  출처 URL·조회시각을 필수로 한다.

## 11. 대화 상태와 감사 로그

Phase 1에서는 provider conversation ID를 Streamlit session 또는 로컬 전용 상태에만
둔다. 서버 DB schema는 바꾸지 않는다. 새 packet revision이 생기면 이전 대화를
resume하더라도 새 패킷을 다시 주입하고 `supersedes_packet_id`를 기록한다.

질문 실행 때만 최소 감사 메타데이터를 기록한다.

- request ID
- provider·model·auth mode
- packet hash와 기준시각
- 시작·종료시각, 성공·실패·guard 상태
- 공급자가 제공한 경우 token/usage 메타데이터

원문 질문·답변·독립 일지·인증정보는 기본 감사 로그에 저장하지 않는다. 상세 기록은
별도 사용자 선택과 보존정책이 생긴 뒤 도입한다. runtime DDL은 금지하고 필요 schema는
명시 migration으로만 추가한다.

## 12. 장애 시나리오

| 장애 | 사용자에게 보이는 결과 | 안전 동작 |
|---|---|---|
| 월정액 로그아웃 | `LOGIN_REQUIRED` | 결정론 답변 유지, API 자동 전환 금지 |
| 월정액 사용량 제한 | `LIMITED` | 재시도 남발 금지, 다른 경로 선택 안내 |
| CLI/SDK 미설치 | `UNAVAILABLE` | 공식 설치 경로 안내, 기존 API 유지 |
| provider timeout | AI 설명 실패 | child process 종료, 로컬 결과 유지 |
| 비정형·깨진 응답 | `GUARD_REJECTED` | 원문 숨김, 결정론 결과만 표시 |
| 데이터 지연·결측 | `BLOCKED_DATA` | 신규 매수 보류, provider 호출 생략 |
| 현금 불일치 | `BLOCKED_CASH` | 수량 확정 금지, 대사 경로 안내 |
| 전환 revision 불일치 | `BLOCKED_STRATEGY` | 현재/목적지 재합성 뒤 재질문 |
| MCP 도구 중단 | 도구 연결 실패 | AI 추측 금지, ASK 또는 복구 안내 |
| AI가 주문 실행 주장 | guard 충돌 | AI 문장 거부, 주문은 실행되지 않음 |

## 13. 구현 파일 경계

다음 구조를 목표로 하되 기존 모듈을 재사용한다.

```text
advisor/
  contracts.py             # DecisionPacket·provider schema
  context_builder.py       # 현재 ask context 추출·정규화
  authority.py             # 생산/목적지/전환 합성 facade
  router.py                # 선택·상태·과금 fallback 정책
  response_guard.py        # 공급자 중립 후처리
  audit.py                 # 최소 호출 메타데이터
  providers/
    base.py
    codex_subscription.py
    claude_subscription.py
    openai_api.py
    anthropic_api.py
    gemini_api.py
    local_model.py
mcp/
  chronos_advisor_server.py
pages/
  09_ask.py                # UI와 명시 사용자 action만 유지
tests/
  test_decision_packet.py
  test_provider_contracts.py
  test_provider_router.py
  test_response_guard.py
  test_advisor_mcp.py
```

`execution_planner.py`, `ask_safety.py`, `tactic_registry.py`,
`operations_console.py`, `policy_adapter.py`, `strategy_transition.py`는 교체하지 않고
builder가 호출한다. 계산을 복제하지 않는다.

## 14. 단계별 구현

### P47-A — 코어 추출, 동작 동일

- `09_ask.py`의 context·provider·guard 코드를 별도 모듈로 이동
- 기존 세 API의 결과와 화면 동작 parity 유지
- UI 로드 무쓰기·무네트워크 회귀 유지

### P47-B — DecisionPacket과 불변식

- v1 schema, 권위 등급, hash, source revision 구현
- 생산/목적지/전환/17개 전술 전수 포함
- 주문·적립 결정론 결과를 패킷에 고정

### P47-C — 읽기 전용 도구와 Codex 네이티브

- allowlist read-only 도구 서버 구현
- Codex에서 현황·주문·전환 질문 smoke test
- 임의 DB·파일·write 도구가 없음을 검증

### P47-D — Codex 월정액 ASK adapter

- **D1 완료**: 공식 Codex CLI와 저장된 ChatGPT 로그인만 허용하는 로컬 probe
- **D1 완료**: 구조화 출력, timeout, 오류 매핑, ephemeral/read-only/빈 작업 폴더
- **D1 완료**: API key 인증은 월정액으로 오인하지 않고 `POLICY_UNVERIFIED`
- **D1 완료**: 도구·파일·명령·웹 호출이 나타난 응답은 폐기
- **D2 완료**: `ContextEnvelope v2`가 선택한 방법론·시스템·함대·매매·일지
  전문과 최근 대화 6개를 모든 ephemeral 질문에 다시 전송
- **D2 완료**: envelope hash·ID를 DecisionPacket ID와 결속하고 누락·변조·패킷
  불일치는 `CONTEXT_INCOMPLETE`로 fail-closed
- **D2 완료**: 월정액 모델은 `gpt-5.6-sol`로 명시 고정. 일반 설명은 `high`,
  주문·적립·전략·전환 등 품질 우선 질문은 `max`
- **D2 완료**: 로그인·인증 방식·모델·CLI 계약·한도·timeout·출력 schema·금지 도구
  오류를 안정 코드, 사용자 안내, 복구 절차, 기술 상세로 분리
- **D3 완료**: 유료 API의 원시 검색 출처·검색어·실제 모델을 DecisionPacket과 결속된
  `ExternalResearchPacket v1`로 별도 고정
- **D3 완료**: 내부 판단과 외부 최신 근거를 화면·대화 이력·내보내기에서 분리하고,
  외부 근거에는 `RESEARCH_ONLY` 외의 전략·실행·승격 권한을 부여하지 않음
- **D3 완료**: 출처 없음·공급자 실패·위험 URL·패킷 변조·이전 턴 권한 승격을
  fail-closed 또는 명시 경고로 처리
- **D4 완료**: 네이티브 MCP의 첫 호출용 `chronos_get_advisor_context`가 같은 시점의
  전체 DecisionPacket과 `ContextEnvelope v2`를 단일 번들로 반환
- **D4 완료**: 생산/목적지·전환, 데이터, 레짐, 보유·현금·밴드, 17개 전술,
  실행·방법론 필수 범위 누락과 packet/envelope ID 불일치를 fail-closed
- **D4 완료**: ASK의 최근 6개 embedded 전송과 네이티브 클라이언트 세션 보존의
  차이를 명시하되 실행 권위는 동일 DecisionPacket으로 고정
- 후속: 실제 사용량 제한·취소 UX, 호출 감사 메타데이터,
  장기 관찰

### P47-E — Claude 월정액 adapter

- Claude Code 설치·Pro/Max 로그인 probe
- print mode·JSON/stream JSON 응답 adapter
- 도구 권한 없음 또는 Chronos allowlist-only로 격리

### P47-F — 선택 공급자 확장

- **완료**: 명시 과금 동의가 있는 API 선택 UI와 provider 상태 표시
- Gemini 월정액은 공식 지원 확인 때만 설계 해제
- 로컬 모델은 구조화 출력·guard 통과율 기준 충족 뒤 추가

### P47-G — 그림자 비교와 승격

- **구현 완료**: 같은 packet에서 뽑은 결정론 사실 echo를 exact compare하고
  불일치 응답은 `FACT_MISMATCH`로 폐기
- **구현 완료**: 원문 없는 호출 감사 메타데이터와 사실 일치율·provider 응답
  거부율·guard 개입률을 분리 관찰
- **관찰 중**: 구조화 평가 가능 호출 30회와 대표 6문항 분포 축적
- 충분한 실사용 관찰 뒤 기본 provider를 선택하되 전략 권한은 변경하지 않음

## 15. 검증 계획

### 15.1 자동 테스트

- DecisionPacket golden JSON·hash 안정성
- 필수 권위 필드 누락 시 fail-closed
- 동일 packet의 provider별 입력 payload 의미 동일
- `BLOCKED_DATA/STRATEGY/CASH`에서 provider 호출 0회
- 주문 수량·환율·비용·사후비중 변조 응답 거부
- 생산/목적지 불일치 답변 거부
- M0, M1, M2, FULLY_LIVE 전환별 권한 표
- 17개 전술 전수와 복수 활성 전술 표시
- 일지 축소 중 권위 필드 보존
- 월정액 장애 때 API 호출 0회
- API 동의 off에서 API 호출 0회
- ASK 페이지 import/load 무쓰기·무네트워크
- MCP 임의 SQL·파일경로·write 요청 거부

### 15.2 실환경 smoke test

실환경 테스트는 사용자가 버튼을 눌러 승인한 1회 호출만 수행하고
`not live_api` 기본 suite에서 제외한다.

- Codex 로그인/모델/구조화 응답 확인
- Claude 로그인/모델/구조화 응답 확인
- 로그아웃·usage limit 오류 매핑
- 긴 한글 패킷 인코딩과 취소
- child process 종료 뒤 고아 process 없음

### 15.3 대표 질문 승인 기준

다음 질문을 모든 활성 공급자에 같은 packet으로 보내 deterministic fact가 완전히
같아야 한다.

- “지금 시장 상태와 근거는?”
- “현재 겹쳐 작동하는 전술은?”
- “QLD를 100만원 사려고 하는데 어때?”
- “월 적립금 100만원을 어떻게 넣을까?”
- “현재 전략과 새 전략이 충돌하는 지시는?”
- “새 전략은 언제 실제 운용으로 전환돼?”

표현은 달라도 생산 정책, 목적지, 단계, 데이터 기준시각, 현금, 수량, 비용, 차단
사유, 활성 전술은 같아야 한다.

## 16. 사용자에게 필요한 일

설계 단계에서 할 일은 없다. 구현 단계에는 다음만 필요할 수 있다.

1. Claude 월정액 adapter를 쓸 경우 Claude Pro/Max 및 Claude Code 로그인 여부 확인
2. Codex/Claude standalone 실행환경 설치 승인
3. API fallback을 유지할지와 요청별 과금 동의 기본값 선택
4. 실제 호출 smoke test 1회 승인

브로커 수수료·최소 수수료·환전 스프레드 미입력은 기존 주문 planner의
`REVIEW_REQUIRED_COSTS`를 그대로 만든다. AI 공급자를 바꿔도 이 제한은 해제되지
않는다.

## 17. 완료 기준

Phase 47 구현은 다음을 모두 만족해야 완료다.

- ASK에서 공급자를 바꿔도 동일 DecisionPacket과 결정론 결과를 사용
- Codex와 Claude 네이티브 앱이 같은 읽기 전용 도구 결과를 사용
- 월정액 경로 실패 시 API 과금 0회
- 차단 질문의 외부 모델 호출 0회
- 현재/목적지/전환/17개 전술/현금/데이터 근거 누락 0건
- FULLY_LIVE 승격 다음 질문에서 production authority 자동 전환
- AI가 DB·정책·주문을 쓰는 경로 0개
- 전체 compile, `pytest -m "not live_api"`, UI 무쓰기 회귀 통과

기존 ASK API 경로는 호환 선택지로 유지하되 별도 과금 동의가 없으면 호출하지 않는다.
Codex adapter는 기본 경로로 시작하며, P47-G에서 실사용 사실 일치율과 guard 거부율을
관찰한다. 공급자 기본값은 전략 권한이나 주문 권한을 바꾸지 않는다.

## 18. 구현 기록 — 2026-08-10

P47-A/B/C/D1을 다음 범위로 구현했다.

- `advisor/contracts.py`: DecisionPacket v1, 안정 hash, 필수 섹션·권위·실행 상태
  검증, provider request/response/status 공통 계약
- `advisor/context_builder.py`: 생산/목적지/전환, 데이터 품질, 시장, 보유·현금,
  17개 전술, 실행 계획, 방법론 문서 hash를 단일 패킷으로 조립
- `advisor/providers/api.py`: 기존 OpenAI·Anthropic·Gemini API 인증·네트워크 코드를
  Streamlit 페이지 밖으로 이동. payload·재시도·timeout·웹검색 의미는 유지
- `advisor/router.py`: 요청한 공급자만 평가하고 API 과금 동의 없이는 API를 차단.
  다른 공급자로 silent fallback하지 않는 순수 라우터
- `advisor/response_guard.py`: 차단 계획, 전역 거래 가드, 결정론 계획을 공급자 답변보다
  우선하는 공통 후처리
- `pages/09_ask.py`: Codex 월정액을 기본 경로로 표시하고 질문마다 만든 최신
  DecisionPacket을 전송. 기존 API도 명시 과금 동의를 받은 요청에서만 같은 패킷을
  받고, 어떤 실패에서도 다른 공급자로 자동 전환하지 않음
- `advisor/providers/codex_subscription.py`: 공식 `codex exec`를 저장된 ChatGPT
  로그인으로만 실행. API key 환경변수 제거, 빈 임시 폴더, read-only sandbox,
  ephemeral session, 사용자 설정·rules 제외, 구조화 JSON 응답 검증과 도구 활동 거부
- `advisor/schemas/advisor_response_v1.json`: 현재 생산 판단, 목적지 방향, 충돌,
  실행 제약, 활성 전술, 근거와 불확실성의 공급자 중립 출력 schema

실데이터 읽기 전용 smoke에서 패킷의 생산·목적지·전환·17개 전술·결제가능 현금
권위가 확인됐다. 이 문서에는 변하는 금액을 복사하지 않으며 실제 값은 최신 패킷이
권위다.

현재 ASK 동작은 다음과 같다.

- 차단 주문 질문은 공급자를 전혀 호출하지 않고 기존 결정론 답변만 반환
- Codex 질문은 현재 ASK의 최근 대화와 최신 시스템 문맥을 함께 보내되 DecisionPacket을
  불변 실행 권위로 고정
- 매 요청은 새 ephemeral thread이므로 다른 Codex 작업·일반 채팅 문맥과 섞이지 않음
- 응답에 명령·파일·MCP·웹 활동이 있거나 schema가 깨지면 답변 폐기
- Codex 실패 시 기존 API 호출 0회, 사용자가 API 경로와 과금 동의를 직접 골라야 함
- adaptive가 승격되면 별도 프롬프트 수정 없이 다음 패킷의 production authority가 전환

검증 결과는 Python 235개 compile, `pytest -m "not live_api"` 987개 통과·17개 제외다.
공식 Codex CLI의 저장된 ChatGPT 로그인을 확인했고, 실제 1회 구조화 smoke에서
ephemeral/read-only/사용자 설정 제외/output schema 경로와 JSONL usage 응답이
정상임을 확인했다. `check_codex_subscription.py`는 기본 probe와 명시적 `--live`
재검사를 제공한다.

## 18.1 D2 보강 기록 — 2026-08-11

P47-D1의 매 요청 ephemeral 격리는 다른 Codex 작업 문맥이 섞이지 않는 장점이 있지만,
후속 질문이 첫 턴의 장문 선택 컨텍스트를 상속하지 못하는 결함이 있었다. D2는 세션
재개에 의존하지 않고 매 턴 완결 payload를 보내는 방식으로 이를 해결했다.

- `advisor/context_envelope.py`: `chronos.context_envelope.v2`, 전문 보존, 최근 대화
  6개, 원천·감축 메타데이터, packet 결속 hash
- `advisor/model_policy.py`: `gpt-5.6-sol` 명시 고정과 결정론적 `high`/`max` 선택
- `advisor/errors.py`: 안정 오류 코드와 사용자 메시지·복구 절차·기술 상세 분리
- `advisor/providers/codex_subscription.py`: `--model`, 추론 강도 config, envelope
  전송·검증, 계약 변화 시 silent failure 대신 fail-closed
- `pages/09_ask.py`: 모델·추론 정책, envelope ID, 질문마다 전문 재전송, 오류 코드와
  복구 경로를 화면에 표시

이 변경은 전략·전술·주문 계산·DB schema·승격 권한을 바꾸지 않는다. 외부 웹검색은
여전히 구독형 ASK 안에서 금지되며, D3에서 내부 결정 패킷과 분리된 출처 고정
리서치 패킷으로만 추가한다.

검증은 Python 239개 전체 compile과 `pytest -m "not live_api"` 997개 통과·17개
제외로 완료했다.

## 18.2 D3 외부 리서치 분리 기록 — 2026-08-11

외부 최신 사실은 Chronos의 내부 판단과 같은 객체에 섞지 않는다. 사용자가 유료 API
경로와 요청별 과금에 명시 동의하고 외부 조사를 켠 경우에만 공급자의 원시 검색
메타데이터를 수집하여 다음 계약으로 고정한다.

- `advisor/research.py`: `chronos.external_research.v1`, DecisionPacket ID 결속,
  안정 hash·packet ID, 검색어·공급자·실제 모델·수집시각·출처 관계를 보존
- 출처 URL은 HTTP(S)만 허용하고 정규화·중복 제거·개수/길이 한도를 적용한다.
  출처 없음은 검증 완료로 오인하지 않고 `UNVERIFIED_NO_SOURCES`, 공급자 실패는
  `PROVIDER_FAILED`로 구분한다
- `advisor/providers/api.py`: OpenAI의 전체 consulted sources와 inline citation,
  Gemini grounding source/query, Anthropic citation/server-tool query를 원시 응답에서
  추출한다. 기존 문자열 호출 계약은 그대로 유지한다
- `pages/09_ask.py`: 시스템 판단·AI 설명과 외부 최신 근거를 별도 패널로 표시하고,
  출처를 클릭 가능하게 제공한다. 외부 패킷은 전략·주문·승격·게이트 우회 권한이
  모두 `false`다
- 이전 대화의 외부 패킷도 ContextEnvelope와 API 대화 이력에서 `RESEARCH_ONLY`로
  다시 주입하므로 다음 턴의 AI가 이를 생산 권위로 재해석할 수 없다
- DecisionPacket 생성 실패 시 공급자를 호출하지 않는다. Codex 월정액 경로는 계속
  도구·웹을 금지하며, 이 단계의 외부 조사는 명시 동의한 별도 API 경로에서만 가능하다

이 변경은 DB schema, 수집기, 전략·전술, 결정론 주문 계산, 전환 승격 권한을 바꾸지
않는다.

검증은 Python 241개 전체 compile과 `pytest -m "not live_api"` 1006개 통과·17개
제외로 완료했다.

## 18.3 D4 ASK–MCP 문맥 동등성 기록 — 2026-08-11

기존 MCP 7개 도구는 동일 계산기를 사용했지만, AI가 선택한 도구에 따라 패킷의 일부만
보게 되는 구조였다. D4는 매 `크로노스:` 메시지의 첫 호출을 단일 기준 번들로 고정한다.

- `advisor/native_context.py`: `chronos.native_context_bundle.v1`, ASK 의미 범위 8종
  완전성 검사, 방법론·최근 체결·사용자 일지의 하위 권위 ContextEnvelope 구성
- `chronos_get_advisor_context`: 한 번의 DB 읽기로 DecisionPacket과 봉투를 만들어
  packet ID를 결속한다. 이후 전문 도구 호출이 없어도 전체 판단 의미를 설명할 수 있다
- 선택 컨텍스트는 90,000자, 전체 MCP 출력은 150,000자 한도를 유지한다. 초과 시
  오래된 일지만 우선 제외하며 실제 라이브 번들은 약 124,000자였다
- 네이티브 앱은 현재 채팅이 대화를 보유하므로 `native_client_session`, ASK는 매 요청
  ephemeral이므로 `embedded_last_6`로 전송 차이를 기록한다
- 서버 `instructions` 첫 부분과 전용 프로젝트 AGENTS에 기준 도구 선호 순서를 넣고,
  당시 allowlist를 8개로 확장했고 Phase 53에서 계산기 3개가 추가돼 현재 11개다.
  임의 SQL·경로·수집·쓰기·실주문 도구는 없다

이 변경은 전략·전술·주문 계산·DB schema·승격 권한을 바꾸지 않는다.

검증은 Python 243개 전체 compile, `pytest -m "not live_api"` 1010개 통과·17개
제외, MCP 1.2.0 실제 stdio·운영 DB·Google Drive 읽기 smoke로 완료했다.

## 18.4 P47-G 평가·감사 기록 — 2026-08-11

설명 문장에 숫자가 들어 있는지만 검색하는 방식은 사실 일치를 증명하지 못한다.
따라서 `AdvisorResponse v2`는 사용자에게 보여줄 설명과 별도로 packet ID와 결정론
사실 JSON을 echo한다.

- `advisor/evaluation.py`: 대표 6문항, packet의 생산/목적지/단계/기준일/현금/전술/
  실행 계획 사실 묶음, exact compare와 packet 근거 검사
- `advisor/schemas/advisor_response_v2.json`: `packet_id`와
  `deterministic_facts_json`을 필수화. 표현은 자유지만 결정론 사실은 동일해야 함
- `advisor/providers/codex_subscription.py`: 공급자 응답이 사실 echo를 바꾸거나
  `packet:<packet_id>` 근거를 누락하면 `FACT_MISMATCH`로 원문을 폐기
- `advisor/audit.py`: 질문·답변·일지 원문을 제외하고 해시, packet/envelope identity,
  provider/model/auth, 시간, 숫자 usage, 가드·평가만 ignored JSONL에 기록
- `pages/09_ask.py`: 사용자 질문 action 뒤에만 감사 행을 쓰고 마지막 감사 ID와
  사실검증 상태를 표시. 페이지 load와 공용 DB에는 쓰지 않음
- `check_advisor_evaluations.py`: 네트워크 호출 없이 대표질문 계약과 누적 지표를 확인

30개 구조화 호출은 대표 6문항을 각 5회 보는 최소 관찰 바닥이다. 사실 일치 100%와
provider 응답 거부 0건이어도 공급자 검토 준비일 뿐 자동 전환하지 않는다. 기존 유료
API 자유문은 `NOT_GRADED_UNSTRUCTURED`이며 v2 adapter 전까지 공급자 간 사실 일치
승격 근거로 사용하지 않는다. 상세 정의는 `docs/P47_G_ADVISOR_EVALUATION.md`다.

검증은 Python 248개 전체 compile과 `pytest -m "not live_api"` 1019개 통과·17개
제외로 완료했다. 실제 공급자 호출·과금은 수행하지 않았다.

## 19. 공식 제품 근거와 확인 경계

- OpenAI Codex 인증: ChatGPT 계정 또는 API 키 로그인을 지원한다.
  <https://learn.chatgpt.com/docs/auth>
- OpenAI Codex SDK: 프로그램에서 thread 시작·재개가 가능하다.
  <https://learn.chatgpt.com/docs/codex-sdk>
- OpenAI Codex 비대화형 실행: `codex exec`, JSONL, 저장된 인증, sandbox·권한
  구성을 제공한다.
  <https://learn.chatgpt.com/docs/non-interactive-mode>
- OpenAI GPT-5.6 Sol: 복잡한 전문 작업용 frontier 모델이며 구조화 출력을 지원한다.
  <https://developers.openai.com/api/docs/models/gpt-5.6-sol>
- OpenAI GPT-5.6 지침: `high`/`xhigh`은 측정된 품질 이득이 있을 때, `max`는 가장
  어려운 품질 우선 작업에 사용한다.
  <https://developers.openai.com/api/docs/guides/latest-model>
- OpenAI Responses 웹 검색: 검색 호출과 답변의 URL citation을 반환하며, 사용자에게
  인용을 명확하고 클릭 가능하게 표시해야 한다. 전체 consulted URL은 `sources`에서
  별도로 확인할 수 있다.
  <https://developers.openai.com/api/docs/guides/tools-web-search>
- OpenAI Codex MCP: 로컬 Codex 클라이언트는 프로젝트 범위 MCP 설정을 사용할 수 있고,
  서버의 `instructions`는 도구 전반의 워크플로·제약 안내에 사용된다.
  <https://developers.openai.com/codex/mcp>
- Anthropic Claude Code 시작: Claude Pro/Max 계정 로그인을 지원한다.
  <https://docs.anthropic.com/en/docs/claude-code/getting-started>
- Anthropic Claude Code CLI: print mode, JSON/stream JSON, resume와 permission
  제어를 제공한다.
  <https://docs.anthropic.com/en/docs/claude-code/cli-usage>

이 문서의 제품 연동 판단은 위 공식 문서에 한정한다. 각 회사의 구독 사용량·정책은
변할 수 있으므로 구현 시 공식 문서와 실제 `probe()`를 다시 확인한다. 월정액은
무제한 API가 아니며, 구독 사용량 제한과 컨텍스트 제한은 별도로 존재할 수 있다.
