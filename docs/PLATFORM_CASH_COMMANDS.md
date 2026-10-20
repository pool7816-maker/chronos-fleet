# 현금 명령 API·PC/모바일 입력 (W03 첫 묶음)

2026-10-20. W02의 23개 중 기존 v12 3개를 보존하고 새 현금 3개를 구현했다.
이 문서는 현금 첫 묶음의 구현 기록이다. 이후 관리 6개는 `PLATFORM_PORTFOLIO_COMMANDS.md`에 구현했으며 탄약·판단 연결/리뷰·원천·제약·문서/원문 등 **11개는 후속**이다.
운영 DB/설정/예약/조회 프로세스는 전환하지 않는다. 선택 이관 13은 임시 DB 시험에만 적용한다.
이 묶음의 코드·완성 화면 배포와 운영 기록 활성화는 구분한다.

## 세 가지 실제 입력

| 명령 | 입력·의미 | 기존 엔진 연결 |
|---|---|---|
| EXTERNAL_CASH_RECORD | date/direction/amount_usd/fx_rate, 선택 amount_krw/memo. 계좌 외부 입출금 사건 1개 | create_trade_group의 CASH/EXTERNAL_CASH. KRW 생략 시 환산, 입력 시 기존 1%/0.01 USD 대사 조건 유지 |
| AVAILABLE_CASH_CONFIRM | as_of_date/available_cash_usd/adjustment_type, 선택 memo. 오늘 잔액과 원장의 차이만 조정 | save_strategy_cash_reconciliation_in_transaction 재사용. KST 오늘만 허용·0 허용 |
| DIVIDEND_RECORD | date/source_ticker/net_cash_usd/fx_rate, 선택 gross_usd/withholding_usd/source_ref/memo | 실제 순입금만 CASH BUY/DIVIDEND. 총배당·원천세는 감사/확인서에 별도 보존 |

총배당·세금은 모두 미확인(null)이거나 둘 다 유한한 값이어야 한다. 알 수 없는 세금을 0으로 채우지 않는다.
알려졌다면 gross-withholding=net을 1e-8 USD 범위로 대사한다. 두 번째 세금 차감을 만들지 않는다.
모든 새 금액/수량은 bool/NaN/Infinity를 거절한다. 미래 날짜·알 수 없는 필드/종류도 거절한다.

record_taxonomy의 COMMAND_TYPES/EXTERNAL_CASH_DIRECTIONS를 서버 옵션과 선택 위젯이 공유한다.
기존 Streamlit 입출금도 같은 방향 코드/한글 라벨과 transaction adapter를 사용하며 기본 선택을 확정하지 않는다.
기존 배당 wrapper는 새 in_transaction 함수를 재사용한다. 앱 로드에서 쓰기/이관/네트워크는 없다.
원래 /records의 CASH·TRADE·DECISION 본문/확인서 계약은 유지한다. CASH와 신규 잔액 확인을 혼동하지 않는다.

## 명시 요청과 확인서

새 POST는 `/api/v1/commands`다. 기존 `/api/v1/records`와 같은 본인/localhost proxy/Host/Origin/
JSON/확인 헤더를 검사하며 writes 기본 OFF다. 신뢰된 writer runner와 새 300초 백업 근거가 필요하다.
클라이언트는 DB 경로·SQL·임의 leg를 보낼 수 없다.

```json
{
  "contract_version": 1,
  "command": "EXTERNAL_CASH_RECORD",
  "request_id": "고유 UUID",
  "target": {"kind": "NEW"},
  "expected_state_token": "조회 snapshot의 원장 확인 hash",
  "expected_target_sha256": null,
  "confirmed": true,
  "body": {"date": "YYYY-MM-DD", "direction": "DEPOSIT", "amount_usd": 100, "fx_rate": 1350}
}
```

이것은 형식 설명이며 실행 요청이 아니다. 현금 세 명령은 NEW만 지원한다. 추가 관리 명령의 typed target은 별도 관리 문서를 따른다.
같은 principal/UUID를 구·신 확인서 양쪽에서 검사한다. 다른 내용·다른 경로 재사용은 409이며
정확 replay는 사실/파생 갱신을 다시 쓰지 않는다. 늦은 백업 중에도 기존 확인서 조회를 유지한다.
정책 FROZEN/서버 쓰기 OFF를 POST replay가 우회하지는 않는다. 이때 확인은 GET을 사용한다.

- `GET /api/v1/receipts/{UUID}`: v12/v13 모두 원래 immutable 확인서를 반환한다.
- `GET /api/v1/receipts/{UUID}/effects`: v13의 최신 파생 상태. 다른 본인 범위의 요청은 찾을 수 없다.
- 저장 확인서와 파생 상태 조회를 분리한다. 확인서가 검증된 뒤 effects 조회가 실패해도 금융 저장을
  실패로 뒤집거나 POST를 자동 반복하지 않는다. pending/partial로 상태 확인을 남긴다.

## 원자 저장과 선택 이관 13

원장·CASH 참조/dirty/revision·전후 감사·receipt·초기 pending effect를 같은 지정 기록자
BEGIN IMMEDIATE transaction에 저장한다. 변경 전과 commit 직전에 backup gate를 검사한다.
만료/근거 누락/원장 CAS 실패는 모두 rollback한다. commit 뒤 기존 포트폴리오+정책 파생 서비스를
호출하고 별도 effect를 append한다. 실패는 이미 저장한 원장을 보존하고 partial로 표시한다.
실행 중 종료로 최종 effect가 없으면 초기 pending이 남는다. 명시 파생 재개 명령은 후속이다.

선택 migration 13은 아래 세 테이블과 자체 보호 trigger를 추가한다. v12 SQL/서명은 수정하지 않는다.

- platform_command_receipt: principal/UUID, 원 요청/응답 hash, target/CAS, 최초 검증한 admission 근거 hash.
- platform_command_audit: 같은 요청의 현금 전후 상태·당일 확인 묶음·신규 사실, 본문/hash·사유.
- platform_command_effect: 요청별 순번, scope/상태/시각·결과/hash. 현재 scope는 PORTFOLIO로
  기존 비중+정책 파생 서비스의 합성 결과를 뜻한다. 전체 17개 명령의 다중 scope 구현은 후속이다.

기본 foreign_keys/recursive_triggers가 OFF인 연결에서도 부모 receipt 없이 감사/effect를 저장할 수 없고,
UPDATE/DELETE/INSERT OR REPLACE로 확인서·감사·effect를 덮어쓸 수 없다. v13 소유 trigger가
구 v12 확인서의 REPLACE와 구·신 UUID 중복도 막는다. 추가 trigger와 기존 v12 signature는 별개다.
이 보호는 앱/DB 계약이며 관리자 권한을 가진 악의적 파일 조작의 암호학적 인증은 아니다.

실제 BackupGate는 검증한 ACK/manifest/DB/schema hash·capture 시각을 신뢰된 명령 계층에 반환한다.
상태/health 기본 응답은 그 private 근거를 내보내지 않는다. 금융 확인서에는 근거 내용 대신 hash를 보존한다.
v13을 적용하면 schema hash가 달라지므로 실제 전환에는 새 schema의 검증된 백업이 필요하다.
v11 조회와 v12 기존 기록 호환은 유지하고 새 명령은 v13이 없으면 저장을 차단한다.

## 화면·검증·후속

PC/삼성 Android 공통 기록 화면에 세 구조화 폼, 사전 선택·내용 확인·명시 확인 후 저장을 연결한다.
종류/입출금/대사 유형은 정본 옵션이며 날짜·금액은 전용 필드다. 미확인 배당 근거는 확인 화면에도
미확인으로 표시한다. 새 명령 capability가 없으면 preview는 가능하고 저장은 보류한다.
미확인 요청 하나만 현재 탭 sessionStorage에 남기며, 원래 envelope를 복제 보존해 화면 편집과 분리한다.
재접속은 같은 UUID와 경로를 쓰고, 원장/계좌 snapshot을 브라우저에 저장하지 않는다.

관련 격리 검증: 세 명령/실제 gate 근거·원자 rollback·CAS·구/신 UUID 충돌·불변 이력/REPLACE·
파생 저장 실패와 pending·선택 13 실패 rollback/기존 전 테이블 및 이관 1~12 보존·ASGI 인증 경계.
화면은 합성 자료의 320/390/736/1024/1360px 15배치와 명시 확인/0 잔액/미확인 배당/단절·
새로고침·GET 복구/연결 준비 중 차단을 검사한다. 브라우저 POST는 시험 응답으로만 가로채고
localhost QA 서버 자체는 POST를 거절한다. 실제 삼성 접속/저장·운영 RPO/RTO 인증과 구분한다.

전체 source 검증은 해당 receipt를 따른다. 운영 전환은 남은 입력 범위·SSD/Advisor RO·단독 무인
실행·실제 정기 ACK/전체 private 복구를 확인한 뒤 별도 실행한다. 자동 주문/세대/shadow 활성화는 없다.
