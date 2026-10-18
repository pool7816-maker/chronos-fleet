# 크로노스 공통 조회·기록 API

2026-10-14 · `codex/platform-api` · PC/삼성 Android 공통 앱의 서버 경계

## 구현과 운영 적용

본체 엔진·원장을 재사용하는 API를 구현한다. 브리핑을 한 DB 읽기 시점으로 묶고 실제 체결·USD 현금
대사·사용자 판단과 저장 확인서를 함께 저장한다. 별도 Codex 어드바이저의 14개 읽기 도구는 유지하며,
이 API를 통한 원격 연결은 후속 작업이다. AI 질문·연구 발행·주문은 API에 없다.

현재 공용 DB는 **v11**이다. 새 **선택 migration 12 `platform_record_receipts`**는 코드만 준비하며,
앱 import·factory·조회·요청 실패에서 이관/DDL/새 DB 생성이 발생하지 않는다. v11의 조회는 계속
가능하고 기록 API는 `OPTIONAL_MIGRATION_REQUIRED`로 닫힌다. 기존 migration 1~11 서명은 보존한다.

공통 Python 서비스는 `platform_api_core.py`, ASGI 전송은 `platform_api.py`다. 기존 설치에 있는
Starlette 1.6.0/uvicorn 0.52.1을 사용해 현재 venv에 패키지를 설치하지 않는다.
새 서버용 `requirements-platform.txt`는 별도 환경에서 설치/재현할 추가 의존성 정본이다.
기존 Streamlit/예약/설정/DB 위치/PRIMARY와 포트 개방을 이번 구현에서 변경하지 않는다.

## 읽기

| 경로 | 의미 |
|---|---|
| `GET /api/v1/health` | 인증된 API 응답 가능 여부; DB/수집/복구 목표 인증 아님 |
| `GET /api/v1/briefing` | 같은 transaction의 패킷·저장 정책·권위 보유·최근 원장/판단·기록 확인값 |
| `GET /api/v1/receipts/{request_id}` | 본인 요청의 불변 저장 확인서; 응답 단절 후 저장 여부 확인 |
| `POST /api/v1/records` | 명시 확인한 TRADE/CASH/DECISION 신규 기록 |

조회는 실제 기존 파일 `mode=ro` + query_only + BEGIN으로 시작한다. 기존 `capture_reads`의 빌린 연결을
엔진·현금·포트폴리오·정책·계획 소비자가 함께 쓴다. `run_regime(save=False,
allow_network_fallback=False)`와 기존 계획/DecisionPacket 및 Annex reference를 사용한다.
예외를 삼킨 구 소비자도 capture 실패 시 전체 응답을 정상 0원/빈 보유로 바꾸지 않는다.

`atomic_database_snapshot=true`는 DB 시점 일치만 의미한다. 시장의 현재 가격·모든 원천의 신선도·실제
계좌 일치·연간 성과나 새 generation 승인을 보증하지 않는다. 기존 패킷의 차단/부분/누락과
NO_CURRENT_GENERATION을 보존한다. 원장 최근 100행/판단 100건의 초과는 PARTIAL/truncated로 표시한다.
최초 앱의 추가 탐색/성과 페이지 조회는 다음 UI 단계에서 만들며 전체 계좌 검증 성과를 추정하지 않는다.

## 저장·중복·충돌

요청은 UUID `request_id`, 안정 코드 `operation`, 조회에서 받은 `expected_state_token`, 명시
`confirmed=true`, 구조화 `body`를 포함한다. 날짜·금액·수량·실제 수수료·환율은 전용 입력을 사용한다.
TRADE 분류는 `record_taxonomy.TRADE_TYPES`, 현금 대사는 `CASH_ADJUSTMENTS`, 판단은 기존
decision_journal/research_topics 사전과 같다. 자유문은 티커·메모·판단 근거/원문에만 쓴다.

지정 기록자 확인 뒤 BEGIN IMMEDIATE 안에서 다음을 수행한다.

1. 같은 인증 principal/요청 ID의 기존 확인서를 먼저 검증한다. 같은 본문이면 날짜가 바뀌거나
   원장이 전진해도 기존 확인서를 반환한다. 다른 본문이면 REQUEST_ID_REUSED로 닫는다.
2. 신규 요청만 원장 revision·현금 확인 묶음·판단 head를 대조한다. 다른 PC/화면의 기록이 있으면
   STALE_RECORD_STATE로 보류하며 새 조회 후 내용을 다시 확인한다. 가격 수집만으로 이 확인값을
   바꾸지 않는다. 추천/오래된 폼을 자동 확정하지 않는다.
3. 기존 transaction-aware 기록 함수를 호출한다. 거래 자산+자동현금+명시 신규입금 leg, 현금 대사
   묶음, 판단 기록과 receipt를 한 번에 commit한다. 실패하면 모두 rollback한다.

receipt 키는 `(principal,request_id)`다. UPDATE/DELETE 금지 trigger와 JSON/hash 검증을 둔다.
이것은 DB 자체 서명/외부 보관 인증이 아니며 지정 기록자·백업/접속 권한을 대신하지 않는다.
같은 내용의 실제 거래 두 건은 서로 다른 ID로 각각 기록할 수 있다. body hash로 실제 거래를 합치지 않는다.

TRADE는 실제 체결가·수수료(실제 0 허용)·확인 환율로 기존 ASSET/AUTO_CASH leg를 만든다.
정책 이탈/분류 미완료 종목의 실제 체결도 연구 판단/주문 권한과 분리한다. 위성 metadata 입력은 기존
화면을 유지하며 새 UI 단계에서 연결한다. CASH는 기존 사용 가능 USD 단일 값 대사 계약을 재사용한다.
DECISION은 기존 append-only/과거 복기/정정·지식 시각 계약을 재사용하고 현재 근거 capture를 자동 추가하지 않는다.
이번 API는 신규 기록만 제공하며 삭제/수정/거래 연결/리뷰·오프라인 자동 큐는 제공하지 않는다.

원장+receipt commit 후 포트폴리오/정책 파생 갱신을 별도로 시도한다. 파생 실패여도
`receipt.saved=true`와 `refresh.status=partial`을 함께 알린다. 같은 요청 재전송은 파생 갱신도
다시 수행하지 않는다. 불변 receipt의 PENDING_REFRESH는 commit 당시 상태다. 이후 현재 파생 상태는
새 briefing의 dirty/revision/패킷을 따른다. commit 직후 프로세스 종료도 저장 확인서로 복구하며,
파생 갱신 재개/명시 재계산 UI는 후속 운영 단계에서 연결한다.
404는 이 요청의 확인서가 없다는 뜻이며 신규 ID로 자동 재입력하지 않는다. 같은 ID 재시도는 안전하게
직렬화한다. 요청 body와 ID는 사용자가 결과를 확인할 때까지 유지하되 재접속 때 자동 저장하지 않는다.

## 접속 경계

factory 기본은 접속 미설정·writes OFF다. 명시 설정은 본인 로그인과 정확한 HTTPS origin만 받는다.
Tailscale Serve의 신원 헤더는 즉시 peer가 loopback이고 Host/본인 로그인과 일치할 때만 읽는다.
실행 진입점은 127.0.0.1, 단일 worker, proxy_headers OFF이며 access log에 개인 요청을 남기지 않는다.
로컬의 다른 신뢰된 프로세스가 헤더를 만들 수 있으므로 전용 서버의 계정/프로세스 경계도 필요하다.
태그 장치·공개 Funnel·다른 공유 사용자·LAN 직접 접속을 본인으로 인정하지 않는다.

금융 POST는 writes 명시 ON + 정확한 Origin + application/json + X-Chronos-Confirm: record를
모두 요구한다. CORS/cookie 세션을 추가하지 않으므로 브라우저의 다른 사이트가 금융 POST를
만들 수 없다. 인증은 모든 경로에 적용하고 중복 신원/Host/Origin 헤더는 거절한다.
JSON 중복 필드·NaN·64KiB 초과·입력 수신 10초 초과는 거절한다. 성공/오류/404/405 모두 no-store,
nosniff·frame 금지이며 오류 응답에 SQL/경로/비밀/stack을 노출하지 않는다.

이 경계는 설치된 VPN/실제 TLS/외부 접속 검증을 대신하지 않는다. 운영은 다음 단계에서 설치·실기기
인증 실패/성공·로그아웃/재부팅·복구 목표를 확인한다. API/브라우저의 개인 서버 전송과 외부 시장/AI
다운로드를 구분하며 API 조회는 후자를 수행하지 않는다.

근거: [Starlette applications](https://starlette.dev/applications/),
[Starlette routing](https://starlette.dev/routing/),
[Tailscale Serve 신원 헤더/localhost 계약](https://tailscale.com/docs/features/tailscale-serve#identity-headers).
일반 권장과 이번 구현/격리 시험을 실제 설치 인증으로 혼동하지 않는다.

## 운영 적용 전 최종 확인 대상

2026-10-18 새 저장 수용 정책/명시 writer runner와 현재 운영 미전환의 최신 경계는
`docs/PLATFORM_RECORD_ADMISSION.md`다. 새 transport 저장은 backup gate 생략 시 거절한다.
별도 `platform_api.py --enable-writes` 대신 검토된 `server_runtime.py`의 명시 writer 경계를 사용한다.

1. PC/삼성 Android UI가 저장 확인·충돌·partial·통신 단절·조회 부족을 표시하는지 확인.
2. legacy 기록자와 새 기록 API의 동시 사용을 중지/통제하는 구체 전환 범위 확정.
3. 선택 v12 이관: 기존 v11 실경로/PRIMARY 확인 → 일관 백업과 SHA 보관 → 이관 plan → 명시 승인
   후 apply → 1~11 보존/새 receipt 행 0/무결성 확인. 이번 작업에서 실행하지 않는다.
4. 운영 입력 이후에는 receipt 없는 구 버전 writer로 돌아가지 않는다. 신규 원장/receipt를 보존하며
   이전 DB를 덮어쓰거나 운영 기록 후 schema를 낮추는 rollback은 금지한다.
5. VPN/HTTPS·단독 writer·무인 실행·복구 지연 5분/복구 1시간 리허설 후 서비스 전환.

## 검증 증거

격리 SQLite의 동일 요청 동시 저장·서로 다른 요청의 stale 충돌·receipt 실패/commit 실패 rollback·
partial 후 재전송·본인별 확인서·v11 미이관/기존 checksum 보존·새 DB 생성 차단·같은 읽기 시점·
실제 빈 DB 엔진의 네트워크 fallback 차단을 시험한다. ASGI 요청으로 인증/CSRF/입력 제한/오류를
검증하며 실제 listener나 운영 파일을 쓰지 않는다. 최종 전체 compile/비 live_api 결과는 해당 source의
`logs/validation/.../receipt.json`을 따른다. 동일 source/env 증거가 유효하면 main 반영 뒤 반복하지 않는다.
