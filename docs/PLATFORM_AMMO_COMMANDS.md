# 자금 사이클과 실행 메모 (W03 세 번째 묶음)

2026-10-20. `d9d9e43` 승인 동기화 이후 자금 3개와 실행 메모 1개를 추가한다.
전체 23개 중 기존 v12 3개·신규 v13 13개 구현, 후속 7개다. 기능 구현과 운영 활성화는 구분한다.

## 사용자 흐름

PC/삼성 공통 앱의 기록 관리에서 종류 선택 → 기록 기준 조회 → 입력 → 서버 변경 전후 확인 →
별도 확인 후 저장한다. 신규 거래·위성 거래에는 선택 실행 메모도 같은 요청으로 묶는다.
초기 분모 승인/보충 승인·종료 사유·실행 여부는 자동 선택하지 않는다. 종료 사유는
record_taxonomy.AMMO_CLOSE_REASONS의 안정 코드/한글 라벨을 legacy 화면과 공통으로 사용한다.
실행 내용은 자유 원문, 날짜/금액/실행 여부는 구조화 입력이다.

| 명령 | 검증과 결과 |
|---|---|
| AMMO_CYCLE_OPEN | NEW, 서버 candidate snapshot·expected_portfolio_revision·expected_cycle_head_sha256·approved=true. 최초 CASH_EQUIV와 사용자 승인 매도 순대금의 고정 분모 |
| AMMO_CYCLE_SUPPLEMENT | AMMO_CYCLE와 전체 대상 hash, amount_usd>0·approved=true. SUPPLEMENTAL_AMMO 사건만 추가 |
| AMMO_CYCLE_CLOSE | AMMO_CYCLE와 전체 대상 hash, 정본 종료 사유. 종료 시각은 서버 기록 |
| ACTION_NOTE_RECORD | NEW, date/suggested_action/executed(bool), 선택 reason/memo. 원문과 직접 확인한 실행 여부 |

`GET /api/v1/manage/ammo`는 RO/query_only 같은 transaction에서 활성 cycle/events·대상 hash·원장 token·
사이클 이력 head와 생성 후보를 반환한다. 후보 계산 불가 시 이유를 표시하고 저장 폼을 열지 않는다.
선택 query는 defensive_sale_net_usd/source_plan_id/source_plan_hash뿐이다. 실제 저장은 기존
명령 endpoint와 본인/Origin/JSON/확인/선택 이관13/writer/ACK 계약을 공유한다.
preview는 기존 read-only POST 경계를 그대로 사용하며 사실·이관·파생을 발생시키지 않는다.

## 금액과 근거 경계

방법론 §10·config·digest·THRESHOLDS의 기존 계약과 대조했으며 전략 수치나 acceptance/신선도 정책을
개정하지 않는다. 현재 권위 보유가 found/not dirty/integrity/revision 일치를 통과해야 한다.
cash_accounting의 같은 연결 원장/현금 대사/현금성 자산 계산을 재사용하며 사용 가능·결제 CASH를
현금성 자산 분모에 다시 더하지 않는다. 승인 직전 현금/보유 근거 전체 hash를 재계산한다.
원장 token이 그대로인 가격/보유 메타 변경과 생성→종료 사이클 이력 변경도 거절한다.
브라우저 JSON의 whole-number 표현은 금액 float 정규화 후 기존 snapshot hash와 대조한다.

최초 배분은 SCOUT 40%/MAIN1 30%/MAIN2 30%로 유지한다. 이후 보충은 최초 금액·hash·배분 분모를
바꾸지 않는다. 이 화면은 실제 CASH 입금·방어자산 매도·TRANCHE_RECORDED·주문을 만들지 않는다.
실제 원장 사실은 별도 거래/입출금 폼으로 기록한다. 같은 ID로 이미 존재한 cycle 재사용도 거절한다.

매도 순대금을 포함할 때 계획 ID와 64자리 hash를 함께 요구하지만 이는 **사용자 확인 참조**다.
원래 canonical plan의 진위·당시 사용자 매도 승인·순대금 산출을 이 adapter가 재인증하지 않는다.
evidence의 USER_APPROVED_REFERENCE_NOT_RECOMPUTED와 화면 문구로 이 한계를 남긴다.
최초 snapshot 무결성이 깨진 활성 cycle은 보충을 막고 명시 종료를 통한 정리만 허용한다.
새 주문·생산 허가나 자동 전략 전환으로 승격하지 않는다.

## 저장·복구·호환

자금 변경은 기존 v13 transaction 안에서 사실/전후 감사/receipt/정책 pending effect를 함께 commit한다.
ACK 마지막 검사 실패 또는 확인서 실패면 전부 rollback한다. commit 뒤 정책 갱신 실패는 저장 성공과
partial 상태를 분리하며 정확 replay/GET 복구는 추가 저장이나 갱신을 하지 않는다.
ACTION_NOTE_RECORD는 action_log rowid와 원문을 감사/receipt에 결속한다. 금융 파생은 NONE이며
NOT_REQUIRED/complete effect도 같은 commit이다. 실행함 표시는 사용자 기록으로만 취급한다.
새 API 메모는 USER_NOTE 출처를 receipt에 기록하고 action_log.reason에 정본 provenance prefix를
붙인다. 사용자 reason 원문은 receipt/감사에 보존한다. 기존 기어 reader는 이 출처를 LIMIT 전에
제외해 원문의 '본대 2차'/'BUY QQQ' 같은 문구가 기어로 승격되거나 기존 이행을 밀어내지 않게 한다.
기존 legacy prefill/이행의 저장값·기어 해석과 과거 행은 그대로 유지한다. 기존 통계의 사용자 이행
건수에는 executed 값의 원래 의미대로 포함되며 브로커 체결 인증으로 바뀌지 않는다.

기존 TRADE와 SATELLITE_TRADE_RECORD.trade의 선택 action_note는 체결일과 동일하고 executed=true만
허용한다. 메모 실패 시 거래/현금 leg/metadata/dirty/revision/receipt도 rollback한다.
legacy Streamlit prefill의 사후 독립 저장을 제거하고 같은 transaction adapter를 사용한다.
v12와 v13의 DDL/서명은 불변이며 새 이관은 없다. 과거 request/receipt/hash는 재작성하지 않는다.
현재 탭의 미확인 요청 슬롯과 응답 단절→GET 확인→동일 요청 명시 재시도 흐름을 공통 사용한다.

## 검증과 다음 단계

시험 DB에서 최초 분모/보충·close·잘못된 금액/근거·낡은 상태/대상·이력 ABA·ACK/receipt rollback·
정확 replay·실행 여부 false·주문 권한 없음·거래/메모 원자성·인증/쓰기 OFF preview를 확인한다.
최종 Python 전체 compile/비 live pytest 증거는 validation receipt, UI 합성 브라우저 검증/Node 시험은
개인 logs/ammo_commands에 보존한다. UI 합성 검증은 운영 DB 저장·삼성 실제 입력 인증을 대체하지 않는다.

남은 입력 7개는 판단 연결/리뷰, 수동 관측/개인 제약, 기간 결산/사용자 메모, 외부 원문이다.
운영 DB/설정/예약/조회 프로세스·실제 선택 이관/기록 활성화는 변경하지 않는다.
기동/휴대폰 알림·전체 private 복구·정기 cloud ACK·손실 5분/복구 1시간 인증과 SSD 전환도 후속이다.
