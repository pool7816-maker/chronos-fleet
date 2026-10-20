# 원장·위성·보유 기준점 관리 (W03 두 번째 묶음)

2026-10-20. `3c17308` 현금 3개의 승인 동기화 이후 추가 6개를 구현한다.
전체 23개 중 기존 v12 3개와 신규 v13 9개가 구현 상태이며 **11개는 후속**이다.
운영 DB 이관·서버 재시작·설정/예약 변경·실제 금융 저장 활성화는 하지 않는다.

## 구현한 명령과 대상

| 명령 | 대상·본문 | 영향 |
|---|---|---|
| TRADE_GROUP_REVISE | TRADE_GROUP의 trade_group_id 또는 LEGACY_TRADE의 trade_id. 기존 TRADE 본문+reason | 자산/자동 현금/선택 외부 입금의 전체 정정 |
| TRADE_GROUP_VOID | 같은 typed target, reason | 전체 그룹 취소, 감사/과거 확인서 보존 |
| SATELLITE_METADATA_SET | TICKER의 ticker. 집중그룹·태그 배열·분류 상태 명시 | 기존 분류 변경 이력+정책 파생 |
| SATELLITE_TRADE_RECORD | NEW. trade/metadata/expected_metadata_sha256 | 실제 위성 체결·선택 분류를 같은 commit |
| CHECKPOINT_SET | TICKER_DATE의 ticker/as_of_date. quantity, 선택 cost_usd/cost_krw/note | 보유·세금 기준점과 revision/dirty |
| CHECKPOINT_REMOVE | 같은 typed target, ticker/as_of_date/reason | 기준점 삭제, 전후 감사는 보존 |

분류의 classification_status는 record_taxonomy.SATELLITE_STATUSES 정본 선택이다.
집중그룹/위험 태그는 satellite_taxonomy 정본과 해당 티커의 기존 비표준 선택지만 허용한다.
새 임의 분류는 거절하며 기존 비표준 값은 자동 표준화·삭제하지 않는다. 미분류도 명시 선택이다.
정책 자산 제외 집합은 strategy_registry.destination_strategic_tickers에서 파생한다.
위성 저장은 기업 가치 평가나 주문 승인이 아니다. 실제 체결은 한도 이탈/분류 미완료여도 기록한다.
SATELLITE_TRADE_RECORD는 trade_type=SATELLITE/new_deposit=false이며 입금은 현금 명령으로 별도 기록한다.

## 조회·서버 계산 preview·저장

- `GET /api/v1/manage/trades`: 티커/시작일/종료일/offset, 날짜·ID 내림차순, 최대 50개 사건.
  그룹 대표마다 전체 leg를 포함한다. 전체 일치 건수/다음 offset을 반환하고 자동 전 원장 덤프는 없다.
- `GET /api/v1/manage/target`: kind와 해당 typed key만. 원시 저장 내용+그 hash+원장 상태 token.
  분류 대상은 기존 값/한글 라벨을 포함한 선택지도 반환한다. 임의 SQL/DB 경로는 받지 않는다.
- `POST /api/v1/command-preview`: command/target/body/expected_state_token/expected_target_sha256.
  **RO/query_only 단일 transaction**으로 동일 입력의 변경 전후를 계산한다. 기록자·백업 gate와
  쓰기 OFF에 의존하지 않는 조회 기능이며 이 경로에서 DML/DDL/파생/수집을 호출하지 않는다.
  본인 localhost proxy/Host와 정확한 Origin/JSON/확인 헤더는 여전히 필요하다.
- `POST /api/v1/commands`: preview의 동일 필드+contract_version=1/UUID/confirmed=true.
  원장 token과 typed target hash를 다시 대조한다. NEW는 target hash=null이며 위성 거래는
  별도 expected_metadata_sha256로 기존 분류까지 결속한다. 다른 화면의 분류 변경도 409다.

PC와 삼성 공통 기록 화면의 접힌 **원장·위성·보유 기준점 관리**에서 종류와 대상을 직접 선택한다.
그룹 조회 목록에서 대상을 선택하거나 티커/기준일을 조회한 뒤 입력한다. 서버가 계산한 전후 내용을
함께 표시하고 별도 확인 체크 후 저장한다. 원래 요청의 확인서/effects 조회·단절 복구는 기존과 같다.
하나의 RecordClient와 현재 탭 미확인 요청 슬롯을 공유해 일반 입력과 관리 입력의 중복 요청을 막는다.
분류가 변경되거나 대상이 사라지면 조회·preview·확인을 다시 요구한다. 자동 POST 반복은 없다.

## 그룹·이력·기준점의 의미

그룹 정정은 정확히 한 ASSET/한 AUTO_CASH/선택 한 EXTERNAL_CASH를 검증하고 전체를 갱신한다.
정정한 수수료/환율/입금 여부로 현금 leg를 다시 계산한다. 기존 자산 ID와 연결 현금 ID는 보존하며,
명시 외부 입금 leg만 필요에 따라 추가/제거한다. 기존 수수료 입력 초깃값은 원장 현금에서 환산한
참고값이며 사용자가 확인해야 한다. 실제 0을 허용하고 설정 수수료로 자동 대체하지 않는다.
구조가 모호한 그룹과 잔고 대사 조정행은 거절한다. 대사는 새 현금 대사로 정정한다.
단독 외부 현금 사건은 취소 가능하며 금액 정정은 취소 후 해당 현금 폼으로 새로 기록한다.

그룹 없는 legacy는 명시 선택한 행 hash로 해당 행만 처리한다. 비슷한 메모/날짜/금액의 현금을
추정 합치지 않는다. 단일 자산행 정정에는 fee=0/new_deposit=false가 필요하며 연결 현금을 만들지 않는다.
기존 legacy Streamlit의 역사 호환 동작과 이 명시 관리 계약은 구분한다.
과거 decision_trade_link의 당시 거래 snapshot·판단 원문·이전 receipt는 수정/삭제하지 않는다.
현재 거래가 바뀌거나 삭제되면 기존 판단 조회는 원장 불일치/소실을 표시하는 기존 계약을 유지한다.

보유 기준점의 cost_usd는 **주당 보유 평단 USD**, cost_krw는 **총 세금 원가 KRW**다.
둘을 환산해 추정 채우지 않는다. 미확인은 null, 실제 확인한 0은 0으로 보존한다.
quantity=0의 오염 종료 기준점과 기준점 삭제는 다른 사건이다. source는 기존 명시 수동 기록 코드 manual이다.
checkpoint adapter는 owning transaction에 합류하며 legacy set/delete wrapper도 같은 adapter를 사용한다.

## 원자성·호환·검증 범위

선택 13의 기존 테이블/SQL/서명, 선택 12의 원래 receipt/서명은 수정하지 않는다. 새 이관은 없다.
운영 v11 조회·기존 v12 기록·v13 신규 명령 capability를 구분한다. 앱 로드/preview에 이관은 없다.
새 명령은 writer transaction에서 사실·revision/dirty·전후 감사·receipt·pending effect를 함께 저장한다.
시작과 commit 직전 ACK를 검사하며 실패는 전체 rollback이다. 정확 replay는 원래 확인서를 반환한다.
metadata 단독은 POLICY, 나머지는 PORTFOLIO(보유→정책) 파생이다. 실제 체결 가격만 명시 전달하고
네트워크를 호출하지 않는다. 갱신 실패는 원본 저장을 취소하지 않고 pending/partial로 남긴다.

임시 DB의 정상/대상 CAS/재생/전후 감사·ACK 만료/실패 rollback·그룹 leg 재계산과 ID·판단 이력
보존·분류 동시 실패·기준점 0/null·legacy 격리와 RO preview/ASGI 권한을 검증한다.
PC/모바일 배치·명시 확인·미확인 요청 복구는 합성 자료와 가로챈 금융 POST로 확인한다.
최종 compile/비-live pytest·브라우저 결과는 해당 source/private 검증 receipt를 따른다.
실제 삼성 저장, 운영 부하, RPO 5분/RTO 1시간, 무인 기동과 전체 private 복구 인증은 별도다.

후속 11개는 탄약 cycle 3개·실행 메모·판단 연결/리뷰·수동 관측·개인 제약·결산 문서·사령관 메모·외부 원문이다.
명시 파생 재개/다중 scope와 남은 입력 대체, W04 기동/감시·W05 폰 알림·W06 전체 복구를 이어간다.
이 조건과 SSD/Advisor 읽기 경로·정기 cloud ACK가 갖춰지기 전에는 운영 금융 입력을 전환하지 않는다.
