# 기존 입력 보존과 공통 명령 설계 (W02)

2026-11-04 [Streamlit 독립 후속](AUTONOMOUS_FOLLOWUP_20261104.md): 새 매매/현금/수동4지표와 기존 정정/배당을
본인 HTTPS에 연결하고 나머지 직접 쓰기는 기존 공통 화면으로 안내한다. ACCOUNT_STARTPOINT_DECLARE는 기존 v13
감사/receipt의 후보 버전 보관만 추가한다(scope NONE). 일반 명령은 기존 23개+새 후보 보관 1개이며,
이 추가가 실제 잔고·성과 추적·주문 권한을 만들지 않는다. 아래 23개 표기는 10/21 구현 당시 기준이다.

2026-10-25 PC 특수 도구의 검토/명시 CLI와 원래 v12 확인서의 선택 14 재개는
`PLATFORM_RELEASE_READINESS.md`를 따른다. API_ONLY에서 옛 쓰기 버튼을 사용하지 않는다.

2026-10-21 · W02 전체 입력 계약과 W03 진행 범위다. 현금 첫 3개는 `PLATFORM_CASH_COMMANDS.md`, 추가 관리 6개는 `PLATFORM_PORTFOLIO_COMMANDS.md`, 자금·실행 메모 4개는 `PLATFORM_AMMO_COMMANDS.md`, 판단 연결·평가 2개는 `PLATFORM_DECISION_COMMANDS.md`, 수동 관측/개인 제약 2개는 `PLATFORM_OBSERVATION_COMMANDS.md`, 기간 결산/사용자 메모 2개는 `PLATFORM_PERIOD_COMMANDS.md`, 외부 원문 보관 1개는 `PLATFORM_EXTERNAL_ARCHIVE.md`를 따른다.
기계 목록 `PLATFORM_INPUT_CONTRACTS.json`은 기존 v12 3개·신규 v13 20개·선택 v15 배당 묶음과 실제 UI 호출을 구분한다.
운영 schema/금융 기록 활성화는 변경하지 않는다. 아래 전체 대상 계약 중 미구현 부분은 계속 후속 설계다.
기존 계산·회계·분류 정본을 재사용하며 전략/전술/ASK 의미·수치·승인·주문 권한은 바꾸지 않는다.

## 확인한 입력 공백

현재 API `TRADE/CASH/DECISION`은 준비된 기능이다. 운영 v11에서 기록 활성화가 끝났다는 뜻은 아니다.
특히 `CASH`는 **전략 현금 잔고 대사**이며 독립 입출금이나 사용 가능 현금 확정을 모두 대체하지 않는다.
현재 메뉴는 `config.APP_NAVIGATION`이다. 예전 dashboard/comparison의 호출도 보관 코드로 식별한다.

| 명령 | 기존 서비스·입력 | 목표 화면 / 처리 |
|---|---|---|
| TRADE | create_trade_group, 자산+자동 CASH+명시 신규입금 | App, 기존 v12 API 유지 |
| CASH | save_strategy_cash_reconciliation_in_transaction | App, 기존 잔고 대사 유지 |
| DECISION | record_decision_in_transaction, correction_of 포함 | App, 정정도 새 판단 사건 |
| TRADE_GROUP_REVISE / VOID | update_trade / delete_trade | PC 관리 우선, 전체 leg·전후 감사 |
| EXTERNAL_CASH_RECORD | create_trade_group의 EXTERNAL_CASH | App, 독립 입출금·실제 환전 금액 |
| AVAILABLE_CASH_CONFIRM | save_available_cash_balance_and_sync | App, 전략 현금 대사와 구분 |
| DIVIDEND_RECORD | save_dividend | App, 실제 순입금만 CASH에 1회 반영 |
| SATELLITE_METADATA_SET | upsert_satellite_asset_metadata | PC 관리+App 구조화 분류 |
| SATELLITE_TRADE_RECORD | 거래+선택한 위성 분류 | PC 관리, 둘 다 같은 commit |
| CHECKPOINT_SET / REMOVE | position_checkpoint.set/delete_checkpoint | PC 관리, 보유 수량·USD 평단·KRW 세금원가 구분 |
| AMMO_CYCLE_OPEN / SUPPLEMENT / CLOSE | save_deep_buy_ammo_cycle / add_deep_buy_ammo_event / close_deep_buy_ammo_cycle | PC 관리, 기존 승인·활성 사이클 조건 유지 |
| ACTION_NOTE_RECORD | save_action_log | PC 관리, 실행 여부의 사용자 기록, 주문 증거 아님 |
| DECISION_TRADE_LINK | change_trade_link | App 상세, 연결/해제 이력과 당시 trade snapshot |
| DECISION_REVIEW_RECORD | record_review | App 상세, 과정·결과 평가와 근거 기간 |
| MANUAL_OBSERVATION_SET | save_manual | PC/App 자료 관리, v13 불변 감사의 구조화 근거 adapter |
| USER_CONSTRAINTS_SET | save_user_investment_constraints | PC 관리, 사용자 비용·제약의 명시 확인 |
| PERIOD_DOCUMENT_BUILD | snapshot_engine.build_*_document | PC 관리, 자동 영역 생성/재생성·메모 보존 |
| COMMANDER_NOTE_SET | update_commander_note | App, 문서 자동 영역과 별도 CAS |
| EXTERNAL_TEXT_ARCHIVE | save_external_intelligence | PC 자료 관리, 원문 보관만·AI 호출 없음 |

연구·특수 도구도 삭제 대상이 아니다. 다음 기능은 모바일 메뉴에서 제외하고 별도 경계를 유지한다.

- `pages/03_history.py`의 수동 CSV 소급: 명시 backfill 도구. 일반 관측값 저장과 다른 작업/권한/lineage다.
- `pages/05_performance.py`의 장기 가격 조회·save_snapshot: 외부 조회 동의와 로컬 참고 cache 보관.
  계좌 성과 검증이나 생산 가격 채택으로 승격하지 않는다.
- `ui/research_experiment_panel.py`의 publish_artifact: 비공개 연구 ZIP 원문 보관. 과거 hash 유지.
- 검토 ZIP 생성·오프라인 연구 계산·세금 추정·전체 원장 검색은 조회/다운로드 경계다.
- `01_dashboard.py`의 update_ammo_snapshot_krw는 현재 메뉴 밖의 역사 경로다. 새 탄약 명령에 연결하지 않는다.

API_ONLY 전환 전에 보존 대상 입력은 App 또는 **PC 관리 화면**으로 대체되어야 한다.
특수 도구도 승인된 별도 진입점과 백업/권한을 확인한다. 기존 Streamlit이 조회 전용이 된 뒤
그 버튼으로 계속 저장할 수 있다고 안내하지 않는다. 미대체 기능이 있으면 운영 전환을 보류한다.

## 공통 envelope와 검증

새 `/api/v1/commands`는 현금 3개·관리 6개·자금 사이클/실행 메모 4개·판단 연결/평가 2개·수동 관측/개인 제약 2개·기간 결산/사용자 메모 2개·외부 원문 1개에 구현했다. 관리 대상/RO preview와 CAS는 `PLATFORM_PORTFOLIO_COMMANDS.md`를 따른다. 일반 입력 23개 구현이며 실제 운영 전환 완료는 아니다.
기존 `/api/v1/records` v12 envelope/오류/receipt를 바꾸지 않는다.

| 필드 | 계약 |
|---|---|
| contract_version | 정수 1. 지원하지 않는 버전 거절 |
| command | JSON 목록의 안정 코드. 분류명/자유문/알 수 없는 값 거절 |
| request_id | UUID. 본인 principal과 함께 구·신 receipt 공통 namespace |
| target | NEW 또는 명령별 typed key; trade_group_id, ticker+as_of_date, event_id, cycle_id, period_type+period_key |
| expected_state_token | 기존 원장 전체 상태 CAS. 기존 v12 token의 의미 유지 |
| expected_target_sha256 | NEW는 null, 기존 대상은 같은 snapshot의 canonical 전후 감사 대상 hash |
| confirmed | 정확히 true인 사용자 확인. 추천값·브라우저 기본값으로 대체하지 않음 |
| body | JSON 목록의 필수 필드+아래 선택 필드만. 모르는 필드 거절 |

쓰기 전 본인 identity/Origin·JSON·확인 헤더·capability·기록자/정책·schema·300초 ACK를 검증한다.
명령+target+expected 값+본문+확인을 canonical JSON으로 hash한다. principal은 인증 계층에서 가져온다.
형식 오류 400, 요청 ID 재사용/낡은 대상 409, 지원 schema/백업 차단 503을 기존 API 오류 의미와 맞춘다.
같은 요청의 정확 replay는 **추가 쓰기/파생 재시도 없이** 원래 확인서를 반환한다.
서버 저장 결과 불명 때 같은 UUID로 조회/재시도한다. 임의 UUID 재발급은 자동 중복 기록 위험이 있다.

### 본문·정본 사전

기계 목록의 required_body는 설계 필수 필드다. 다음 선택 필드·교차 검증을 함께 구현한다.

- 공통 memo는 실제 자유문이다. 금액/수량/환율은 유한한 수·명시 단위, 날짜는 ISO/KST 전용 위젯이다.
  과거 날짜와 작성/확보 시각을 합치지 않는다. 미래 원장 날짜 거절은 기존 validator 재사용이다.
- TRADE/REVISE: record_taxonomy.TRADE_TYPES와 기존 BUY/SELL. fee_usd, new_deposit로 CASH leg를
  서버가 생성하며 클라이언트가 임의 leg를 전송하지 않는다. 외부 입금 여부 변경도 전체 그룹 preview에 표시한다.
- EXTERNAL_CASH_RECORD: direction은 DEPOSIT/WITHDRAWAL 안정 코드와 한글 라벨을 정본에 추가한다.
  USD/KRW와 실제 fx의 대사 허용 조건은 기존 원장 검증을 재사용한다. KRW 생략 시 서버가 환산한다. 환전과 배당을 외부 입금으로 위장하지 않는다.
- CASH/AVAILABLE_CASH_CONFIRM: record_taxonomy.CASH_ADJUSTMENTS 재사용. 후자는 기존 서비스가
  현재 KST 날짜를 사용하므로 as_of_date가 오늘인지 확인하며 과거 수치를 오늘 값으로 자동 저장하지 않는다.
- DIVIDEND_RECORD: net_cash_usd>0, 선택 gross_usd/withholding_usd/source_ref/memo.
  gross·세금이 없으면 null로 보존하고 추정 복구하지 않는다. 있으면 gross-withholding=net 대사.
  현행 save_dividend는 금액·memo만 저장하므로 추가 근거의 구조화 보존 adapter가 필요하다.
- SATELLITE_METADATA_SET: satellite_taxonomy의 group/risk tag와 기존 classification status 검증.
  risk_exposure_tags는 배열. 선택 external_evaluation_ref/asof, classification_status, change_note.
  SATELLITE_TRADE_RECORD의 trade/metadata는 이 계약을 중첩한다. 추천 분류의 자동 확정은 금지한다.
- CHECKPOINT_SET: 선택 cost_usd/cost_krw/note, source는 서버의 명시 사용자 기록 코드.
  quantity=0과 기준점 삭제는 다른 사건이다. REMOVE/VOID/REVISE는 사유 필수다.
- AMMO: 기존 snapshot hash/portfolio revision/활성 사이클 검증을 재사용한다. 보충은
  SUPPLEMENTAL_AMMO로 고정하며 임의 TRANCHE_RECORDED나 주문을 실행하지 않는다.
  OPEN은 서버 후보 snapshot·expected_portfolio_revision·expected_cycle_head_sha256와 명시 approved=true가 필요하다. 현금 근거는 저장 직전 재계산한다. source_plan_id/hash는 함께 선택. CLOSE는 CYCLE_COMPLETED/CYCLE_CANCELLED/POLICY_RESET 사전으로
  한 곳에 모은다. 종료/승인/기록 시각은 서버 기록이며 정책 전환 권한을 부여하지 않는다.
- ACTION_NOTE_RECORD: executed는 bool. 선택 reason/memo. 거래와 함께 입력하면 별도 사후 commit으로
  유실시키지 않고 같은 transaction에 묶는다. 신규 거래·위성 거래의 선택 action_note와 legacy prefill에 적용한다.
- DECISION: 기존 decision_journal.INTENTIONS/TIMINGS, research_topics.topic_options 재사용.
  선택 ticker/condition/invalidation/alternative/source_ref/source_excerpt/correction_of 그대로 유지.
- DECISION_TRADE_LINK: LINK/UNLINK 사전; LINK는 expected_trade_sha256, UNLINK는 memo 필수.
  기존 expected_link_id·시간 순서/방향/티커/과거 복기 표시를 유지한다.
- DECISION_REVIEW_RECORD: 기존 GRADES/METRICS, 선택 process/outcome_grade/note, metric/value,
  measurement_start/end, source_ref. NONE일 때 정량값 없음, 측정 범위와 링크 hash CAS 유지.
- MANUAL_OBSERVATION_SET: keyword는 현재 수동 4개 폼의 정본 사전에 모은다. provenance는
  observation_date/publication_at/retrieved_at/source_ref/unknown_reason의 구조화 객체다.
  불명 시 null을 보존한다. 기존 값과 근거를 공통 transaction adapter/v13 감사에 묶는다. legacy 날짜를 관측일·발표/확보 시각으로 추정하지 않는다.
- USER_CONSTRAINTS_SET: user_constraints의 COST_FIELDS/RISK_FIELDS/RISK_MODE_OPTIONS 재사용.
  선택 memo. UNSET은 그대로 유지하며 개인 위험한도 확정과 전략 acceptance 개정을 혼동하지 않는다.
- PERIOD_DOCUMENT_BUILD: weekly/monthly/quarterly/yearly 안정 코드와 유효 period_key,
  regenerate bool. 기존 build 함수는 save=False/선택 as_of_date로 같은 snapshot에서 계산한다. 소비 입력/코드와 후보 내용 hash를 다시 확인한 뒤 같은 commit으로 저장한다.
  COMMANDER_NOTE_SET은 PERIOD_NOTE 대상의 note와 expected_target_sha256로 사용자 메모 영역만 대조한다. 자동 생성 변경은 사용자 메모를 덮어쓰지 않는다.
- EXTERNAL_TEXT_ARCHIVE: external_intelligence.REPORT_SOURCES/REPORT_TYPES/MAX_REPORT_CHARS 재사용.
  stored_date는 발표일이 아니다. 선택 publication_at/source_ref는 별도 사용자 진술이며 AI 요약을 생성하지 않는다. 기존 v13 불변 receipt의 원문 전문/감사 결속과 원본 비교 조회를 사용한다.

새 사전은 W03에서 정본에 추가하고 소비자/별칭/입력 정적 감사를 함께 검증한다.
이번 설계 JSON은 런타임의 분류 사전이나 서버 측 validation 구현을 대신하지 않는다.

## 원자 저장과 그룹 정정

1. BEGIN IMMEDIATE와 지정 기록자 transaction을 하나만 연다. 구·신 receipt를 먼저 조회한다.
2. 신규일 때 ACK/권한/schema, 원장 token, 대상 hash를 확인한다.
3. 그룹/대상 before를 같은 transaction에서 읽는다. 명령 사실·revision/dirty·after·감사·receipt를 저장한다.
4. commit 직전 ACK를 재확인한다. 실패는 사실·감사·receipt·revision을 모두 rollback한다.
5. commit 뒤 기존 mutation_sync의 portfolio/policy 파생 갱신을 수행한다. 실패는 저장 취소가 아니라 partial이다.

기존 자체 commit/db_session wrapper를 이 transaction 안에서 그대로 호출하지 않는다.
W03에서 `*_in_transaction(con, ...)` adapter를 추출하고 legacy wrapper도 그 함수를 사용한다.
deep_buy/metadata처럼 이미 con을 받는 함수는 재사용하되 오류/승인 계약은 유지한다.

정정/취소는 ASSET/AUTO_CASH/EXTERNAL_CASH 전체를 preview하고 그룹 단위로 다룬다.
그룹 없는 legacy 행은 명시 preview와 그 행 hash로만 처리하며 memo로 유사 행을 추정해 합치지 않는다.
불명확한 연결은 거절한다. 변경된 수량/수수료/입금 여부에 맞춰 자동 leg를 다시 계산한다.
과거 decision_trade_link의 trade snapshot은 수정/삭제하지 않는다. 현재 원장과 달라졌음을 표시하고
새 연결/리뷰 CAS에서 낡은 선택을 거절한다. 보유/세금/현금 파생의 변경 범위를 사용자에게 표시한다.

## 후속 명시 이관의 저장 설계

v12의 SQL/서명/TRADE·CASH·DECISION CHECK/append-only trigger/기존 response는 불변이다.
현재 registry에는 선택 13의 명령 receipt/감사/effect를 추가했다. 실제 운영에는 미적용이다.
아래 전체 범용 설계 중 현금 3개 구현/제한은 PLATFORM_CASH_COMMANDS.md를 따르며 후속 번호는 다시 확인한다.

| 새 저장소 후보 | 키·필수 내용 | 불변/원자 계약 |
|---|---|---|
| platform_command_receipt | PK(principal,request_id), command, request_sha256, recorded_at, target_json, expected_state_token, response_json+sha256, admission_evidence_sha256 | 사실과 같은 commit, UPDATE/DELETE 거절 |
| platform_command_audit | PK(principal,request_id,sequence), object_type/key, before_json/hash, after_json/hash, reason, source refs | receipt FK, 전후 canonical JSON/hash 대사, 삭제 후에도 감사 보존 |
| platform_command_effect | PK(principal,request_id,attempt_no), scope, status, recorded_at, result_json/hash | 별도 append-only, pending/complete/partial; 원래 receipt를 덮어쓰지 않음 |

선택 13은 구 receipt와 새 receipt 양쪽 insert의 상호 중복을 거절하는 **새 이관 소유 trigger**를 구현한다.
이는 v12 원래 SQL/서명을 수정하는 것과 구분한다. BEGIN IMMEDIATE·기존 PK와 함께 다른 경로에서도
같은 principal/request_id를 두 테이블에 중복 저장하지 못하게 한다. 기존 principal별 UUID 재사용 계약을 유지한다.
공통 GET은 양쪽 원래 확인서를 반환하고 `/receipts/{UUID}/effects`에서 v13의 최신 effect를 조회한다.
정확 replay는 원래 응답을 유지한다.
파생 재개는 별도 UUID·원래 receipt ID를 가진 명시 관리 명령으로 설계하며 금융 사실을 다시 쓰지 않는다.
여러 파생 scope의 부분 성공도 각각 기록한다. 응답 유실/종료로 pending이면 상태를 보존하고 확인 대상으로 남긴다.

현재 결산과 외부 텍스트는 기존 v13 안에 길이/hash/전문을 보관하므로 별도 파일 staging이 없다.
향후 첨부 파일은 durable private staging·DB 결속/백업·고아 점검을 별도로 설계하며 자동 삭제하지 않는다.
수동 provenance와 배당 추가 근거는 기존 v13 감사/receipt에 결속했다. 생성 결산은 기존 v13 감사에 길이/hash/손실 없는 압축 원문으로 보존한다. 외부 원문은 기존 v13 불변 확인서에 전문 보존하며 별도 첨부 저장소는 후속 설계다.
첨부 저장소의 정확한 SQL/한도/자료 변환·백업은 아직 후속 설계다. 일반 입력 구현과 운영 무인/전체 복구 인증을 구분한다.

## W03 검증·운영 전환 조건

- 명령별 정상/정확 replay/UUID 충돌/낡은 token/대상 hash, transaction 중단·ACK 만료 rollback.
- 그룹 정정과 신규입금 leg, 배당 중복, metadata 동시 실패, checkpoint 영향, 판단 연결/리뷰 이력.
- old/new receipt 양방향 충돌·조회·append-only, 파생 partial/명시 재개·다중 scope/재시작.
- 원천 근거 null/날짜 구분, 사용자 메모 보존, 연구/특수 도구의 명시 권한·private 자산 백업.
- PC 관리·삼성 구조화 폼, 변경 전후 preview/명시 확인/단절 후 확인. 정적 taxonomy 감사.
- 운영 전환은 이 입력 대체 범위와 SSD/Advisor RO/무인·실제 ACK·전체 복구 조건을 함께 충족한 뒤 별도 실행한다.

전체 원장 검색은 날짜/티커/leg/그룹의 안정 필터·정렬과 최대 50건 페이지, 세금은 기존 추정기를 재사용한다.
성과 기간 UI는 기존 최근 1년 기본/6개월/1개월/임의/연도별을 유지한다. 계좌 전체 성과와 QQQ 동일 기준 검증은 W11이다.
