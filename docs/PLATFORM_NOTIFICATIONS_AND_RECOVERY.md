# 휴대폰 알림·계산 재개·전체 개인 자료 복구 준비

최신 2026-10-25 원래 v12 확인서의 선택 14 재개·PC 특수 도구·age/USB/KEEP_ALL은
`PLATFORM_RELEASE_READINESS.md`를 따른다. 아래 미지원·암호화 미구현은 당시 기록이다.

2026-10-21~22. `694fcef`의 사용자 승인 GitHub·Drive 동기화는 완료됐고 시작 검사도 MATCH였다.
이번은 현재 구현할 수 있는 후속 개발이다. 사용자는 텔레그램 수신을 선택했다. 실제 전송·외부 계정
등록·예약 설치·운영 DB/설정 전환·서버 재시작은 실행하지 않는다. 이 문서는 그 작업의 실행 승인이 아니다.

## 휴대폰 알림

`server_notifications.py`는 W04 관측기의 저장된 사건을 읽는 별도 단일 실행 worker다.
기본 CLI는 오프라인 plan이다. API의 `/operations` GET은 안전한 상태 집계만 읽으며 worker를 실행하지 않는다.
실제 전송은 보호된 설정의 enabled=true와 `--apply --enable-network`를 모두 요구한다.
텔레그램 개인 대화 한 곳만 지원하며 그룹/공개 채널·임의 URL·유료 broadcast는 허용하지 않는다.
전달 본문은 정본 장애 종류, 발생/복구, KST 시각, 사건 UUID뿐이다. 원장·금액·포지션·원문·owner/경로는 넣지 않는다.

- 전송 전 INFLIGHT를 fsync/원자 저장한다. 성공은 서비스가 같은 private chat의 message_id를 반환한 경우다.
  이는 휴대폰 수신·읽음 인증이 아니다. 타임아웃/5xx/잘못된 응답과 중단 뒤 INFLIGHT는 UNKNOWN이다.
  UNKNOWN/REJECTED는 자동 재전송하지 않는다. 429의 유효 retry_after만 60~86400초 뒤 재시도한다.
- 한 실행에 메시지 1건, 네트워크 시도 간 최소 60초를 유지한다. 사건 순서는 보존되며 동일 사건은 중복 전송하지 않는다.
  설정/수신자 변경은 기존 전송 이력의 결속이 달라지므로 차단한다. 이력 삭제로 해소하지 않는다.
- 경고는 기본 필터하고 critical 발생/복구와 관측기 미연결·180초 초과 중단을 통지 대상으로 삼는다.
  파일 손상/시각 역행/10,000건·8MiB 이력 한도는 원본을 보존하며 실패한다.
- 결과 불명은 사건 ID로 명시 ACKNOWLEDGE 또는 RETRY한다. RETRY는 중복 가능성 확인 flag를 추가로 요구한다.
  이 결정 자체는 오프라인이며 다음 worker에서만 전송된다. 서비스의 exactly-once를 보장하지 않는다.
- 관측 사건 500건 한도는 접수/사용자 확인/필터된 사건만 원자 보관한 **불변 전체 snapshot**을 먼저 생성·검증한 뒤
  활성 outbox에서 옮긴다. 기존 archive/전송 이력을 삭제하지 않는다. 저장 실패면 원래 활성 사건을 보존한다.
  실행 wrapper는 성공한 전달 주기 뒤 이 보관을 수행한다. 전송 이력의 장기 보존·정리 정책은 별도다.

외부 PC 꺼짐 감시는 별도 Healthchecks 계정에서 생성한 UUID를 선택 연결한다. `hc-ping.com/<uuid>`만 지원하며
본문/진단값 없이 HTTPS 정상 신호를 보낸다. 관측이 오래됐거나 critical/pending 문제·미확인 전송이 있으면 신호를 보류한다.
HTTP 200만으로 성공을 판정하지 않고 본문이 정확히 `OK`여야 한다. 서비스가 반환하는 not-found/rate-limit도 실패다.
Healthchecks 쪽의 1분 주기/3분 유예와 텔레그램 연동은 **검토 제안**이며 실제 저장/전송/전원 차단 검증 전 미인증이다.
이 감시는 가격·DB 내용·전체 수집 신선도 또는 5분 복구본의 독립 검증이 아니다. 실제 writer의 백업 수용 상태만 W04에서 읽는다.

개인 설정은 Git 밖 보호 폴더에 둔다. 예: `D:\chronos-data\credentials\notifications\config.json`.
파일과 부모의 ACL을 각각 검사하며 상속 해제된 Admins/System/LocalService만 허용한다.
JSON 필드는 schema_version=1, enabled(bool), telegram_token, telegram_chat_id(양의 정수 개인 대화 ID),
include_warnings(bool), heartbeat_uuid(UUID 또는 null)뿐이다. 키/대화 ID/UUID 원문을 채팅·Git·환경·명령행에 넣지 않는다.
보호 파일은 API 토큰을 포함하므로 일반 Drive 폴더나 공개 저장소에 복사하지 않는다.
저장소의 Git 제외 `chronos.notifications.local.json`에는 `{"credential_file":"보호 파일의 실제 절대 경로"}` 한 필드만 둔다.

연결할 때 사용자가 할 일은 텔레그램의 공식 BotFather에서 개인 봇을 생성하고 봇과 개인 대화를 시작하는 것이다.
실제 token/chat ID 확인·보호 파일 설치, 외부 감시 계정/알림 수신자 설정과 시험 전송은 별도 구체 작업이다.
token은 채팅으로 전달받지 않고 보호 파일에 직접 저장하거나 안전한 로컬 입력 절차로 다룬다.
`setup_server_notifications.ps1` 기본은 plan이며 명시 Apply에서만 LOCAL SERVICE·startup+1분·IgnoreNew로 등록한다.
PRIMARY/schema3/고정 로컬 저장소·KST·기존 동일 작업 없음·오프라인 설정 검사를 요구한다. 기존 작업을 덮어쓰거나 시작하지 않는다.
기동/재부팅/실제 최소 권한 네트워크·휴대폰 수신 확인은 별도다. 현재 조회 pilot에 예약을 설치하지 않았다.

## 원 기록과 분리한 계산 재개

`platform_effects.py`와 기록 화면의 '저장된 기록의 계산 갱신 복구'는 기존 v13 **공통 명령** 확인서를 대상으로 한다.
v12의 TRADE/CASH/DECISION 원래 확인서는 계속 기존 조회/동일 금융 요청 확인 경로를 쓴다. 이 재개 route의 대상으로
가짜 v13 확인서를 생성하거나 원래 v12 receipt를 변환하지 않는다. v12 파생 명시 재개는 별도 저장 계약 검토가 남는다.

GET effects는 불변 이력과 현재 개인 입력을 결속한 effect_token을 제공한다. 재개는 원 확인서 ID와 별도 retry UUID,
최신 원장 token·effect_token, confirmed=true가 필요하다. 기존 본인/Origin/JSON/확인 헤더·writer·v13·백업 ACK를 통과한다.
재개 UUID는 파생 작업 namespace이며 같은 principal에서 다른 원 확인서/본문으로 재사용할 수 없다.
금융 UUID namespace나 새 금융 사실을 생성하는 명령으로 취급하지 않는다.

원 확인서별 OS lock을 최초 자동 파생과 재개가 공유한다. 짧은 쓰기에서 pending claim을 저장한 뒤 현재 원장·가격으로
같은 기존 계산기를 실행한다. 원 거래 가격을 과거 receipt에서 다시 주입하거나 거래/현금·감사·원 확인서를 재작성하지 않는다.
PORTFOLIO/POLICY의 부분 결과를 각각 남긴다. 정책만 필요한 입력은 POLICY, NONE/완료 작업은 재개를 거절한다.
원장·현금/판단 head 및 수동 입력/개인 제약/위성 metadata 변경은 전후 검사를 통과해야 한다.
이는 모든 시장 원천·코드의 동결 재생 인증이 아니다. 실제 포트폴리오 발행의 기존 revision CAS도 유지한다.

재개 claim과 완료 이력은 기존 v13 append-only effect에 추가한다. 새 DDL/이관 서명 변경은 없다.
ACK/최종 이력 저장 실패면 claim은 pending으로 남고 원 금융 사실은 보존된다. 파생 계산은 여러 기존 transaction을
사용하므로 최종 ACK 실패가 이미 계산된 파생값까지 원자 취소한다고 주장하지 않는다.
같은 재개 UUID의 재호출은 이전 결과만 반환하며 계산을 다시 실행하지 않는다. 중단 후 새 시도는 상태 재조회·새 UUID·확인이 필요하다.

브라우저는 미확인 재개 요청 1개를 별도 sessionStorage에 보관한다. 손상/보관 실패 시 새 POST를 막는다.
연결 단절 시 `GET /receipts/{id}/effects/retries/{retry_id}`로 먼저 확인할 수 있으며 쓰기 OFF에서도 본인 조회는 가능하다.
서버 요청 근거 전체가 원래 body와 일치해야 미확인 요청을 해제한다. 자동 재시도는 없고 같은 ID의 명시 재시도만 제공한다.
앱이 닫혀 세션 보관이 사라지는 경우와 서버의 영속 claim을 구분한다. 실제 기록 활성화·삼성 실기기 인증은 미실행이다.

## 전체 개인 자료 복구 도구

`recovery_kit.py`는 이미 일관 검증한 DB **백업 묶음**과 명시한 개인 파일을 새 로컬 폴더에 모으고 새 폴더에만 복원한다.
실제 운영 SQLite main 파일을 raw copy하지 않는다. 연구·원문·runtime/capsule·가격 cache·설정·인증·Advisor의
7개 정본 역할을 모두 명시해야 한다. 각 역할은 하나 이상의 별도 파일/폴더로 지정하며 역할만 붙였다고 전체 목록 완전성이 인증되지는 않는다.
링크/junction/hardlink·경로 중첩·누락·일반 자산으로 선택한 SQLite 파일은 거절한다. 별도 SQLite 자산에는 일관 백업 계약이 필요하다.

기존 config는 schema_version=1, database_manifest=검증된 백업 manifest 절대 경로, assets=[{role,path},...]다.
2026-10-23 새 schema 2의 DB 원문 역할/내용 고정과 과거 v1 보존은
`docs/PLATFORM_RECOVERY_REHEARSAL.md`를 따른다. 실제 DB 보관 원문을 별도 빈 폴더로 대신하지 않는다.
role은 RESEARCH/ORIGINAL_TEXT/RUNTIME_ARCHIVE/PRICE_CACHE/CONFIG/CREDENTIALS/ADVISOR 안정 코드다.
개인 config/실제 경로 목록과 kit는 Git 밖 보호 저장소에 둔다. 전체 kit에는 복호화된 인증이 포함될 수 있어
현재 도구는 **로컬 전용**이다. 외부 보관은 별도 암호화·키 분리·복구 검증을 준비한 뒤 연결한다.

기본은 조회/plan이다. 실제 묶음 생성은 reviewed plan SHA와 Apply, 복원은 독립 보관한 kit manifest SHA와 Apply를 요구한다.
대상은 기존 보호 부모 아래 존재하지 않는 새 경로다. 원본과 기존 파일을 덮어쓰지 않고 자동 삭제하지 않는다.
원본 전후·사본의 파일/빈 디렉터리/길이/SHA와 DB 전체 inventory를 확인한 뒤 마지막에 kit manifest를 발행한다.
중간 실패는 불완전 폴더를 보존하며 성공 manifest를 만들지 않는다. 복원도 원본/복원본을 대조하고 별도 proof를 남긴다.
이 SHA는 훼손 검출이며 서명 인증이 아니다. 독립 선택 hash 없이 임의 manifest를 믿고 복원하지 않는다.
설정/인증은 opaque 사본으로만 복원한다. 실제 설치 경로 교체·writer 승격·MCP 연결·예약·migration·서비스 시작은 하지 않는다.
합성 사본 검증과 5분/1시간 실제 전체 복구 인증을 구분하며 activated/cloud_verified/full_restore_certified는 false다.

## 다음 실제 작업과 검증

알림 연결용 token/개인 chat ID·외부 감시 계정과 알림 수신 설정, 개인 자산 역할별 실제 경로 목록이 필요하다.
코드 검증은 격리 DB/파일·가짜 서비스 응답/시계·합성 브라우저만 사용한다. 전체 compile/non-live pytest와
Node/build·반응형/상호작용 증거는 마지막 source receipt와 개인 logs를 따른다. 같은 소스를 main에 옮겨 전체 시험을 반복하지 않는다.
소스 동기화와 실제 서버 재시작·SSD/무인/DB v12·13·기록 활성화·실제 재부팅/로그아웃·새 PC 복구는 별도 경계다.
기존 자동 주문 OFF·새 세대/shadow 미활성화·방법론/UNSET·과거 자료 hash는 보존한다.

공식 근거: [Telegram sendMessage와 응답 계약](https://core.telegram.org/bots/api#sendmessage),
[Telegram retry_after](https://core.telegram.org/bots/api#responseparameters),
[Healthchecks ping 응답과 본문](https://healthchecks.io/docs/http_api/).
