# 판단·체결 연결과 복기 평가 (W03 네 번째 묶음)

2026-10-21. `78e63ca` 승인 동기화 이후 2개 명령을 추가한다.
전체 23개 중 기존 v12 3개·신규 v13 15개 구현, 후속 5개다. 구현과 운영 활성화는 구분한다.

## 화면과 의미

PC/삼성 공통 앱 기록의 **판단·체결 연결과 복기 평가**에서 종류 선택 → 판단 조회·선택 →
연결/평가 입력 → 서버 변경 전후 확인 → 별도 확인 후 저장한다. 목록은 50건 단위로 탐색한다.
기존 판단 원문과 기록 시각, 연결 당시 거래, 현재 원장 동일성, 최근 평가와 이전 이력을 표시한다.
화면의 이전 상세 이력은 최근 최대 20건이며 전체 저장 이력을 삭제하거나 요약으로 덮어쓰지 않는다.

| 명령 | 본문·검증 | 결과 |
|---|---|---|
| DECISION_TRADE_LINK | DECISION_EVENT 대상. event_id/trade_id/operation/expected_link_id, LINK는 expected_trade_sha256, UNLINK는 이유 memo | 기존 연결을 변경하지 않고 연결/해제 사건 추가 |
| DECISION_REVIEW_RECORD | 같은 대상. event_id/review_date/expected_review_id/expected_links_sha256, 과정·결과 평가/근거, 선택 측정값·기간·source_ref | 이전 평가를 보존하는 새 평가 |

연결 처리 선택은 decision_journal.LINK_OPERATIONS, 평가/측정 종류는 기존 GRADES/METRICS를
서버 옵션으로 공유한다. 새 화면은 추천 거래·등급·측정값을 자동 확정하지 않는다.
UNRATED/정량값 없음도 사용자가 명시 선택하며 실제 0·손실 음수와 미확인을 구분한다.
정량값 없음으로 바꾸면 숨겨진 이전 측정값/기간을 전송하지 않는다.

현금행·대사행은 연결 후보가 아니다. 사용자 자산 원장의 티커/방향/날짜와 판단 의미를
기존 서비스가 다시 검증한다. HOLD/DEFER의 실행 연결, 티커/방향 불일치, 지금 기록한 판단에
과거 거래 소급 연결은 기존대로 거절한다. 같은 날짜는 SAME_DAY_ORDER_UNKNOWN이며,
과거 판단 복기는 사전 지식 인증이 아니다. 연결/해제는 실제 거래를 추가·정정·삭제하지 않는다.
원장이 바뀌거나 삭제돼도 당시 snapshot은 남고 CHANGED/DELETED가 표시된다.
삭제된 거래도 활성 연결을 선택해 해제 이력을 남길 수 있다.

과정과 결과는 따로 평가한다. GOOD/BAD에는 각 근거 메모가 필요하다. 참고 정량값은 유한한 값,
판단일 ≤ 측정 시작 ≤ 측정 종료 ≤ 평가일 ≤ 오늘과 근거 문서를 검증한다.
사용자 선언 참고값이며 계좌 성과 계산·판단 기여도·브로커 체결·주문 허가를 인증하지 않는다.
기존 CONTEMPORANEOUS/RETROSPECTIVE, 당시 기록 시각과 사용자 선언 날짜를 합치지 않는다.

## 조회·preview·저장

- `GET /api/v1/manage/decisions`: ticker/start/end/offset. 판단 요약 50건, 전체 일치 수와 다음 offset.
- `GET /api/v1/manage/decision-trades`: event_id와 같은 필터, 자산 거래 50건과 서버가 계산한 원문 hash.
- `GET /api/v1/manage/target?kind=DECISION_EVENT&event_id=...`: 같은 RO transaction의 단일 판단,
  원문/연결·평가 전체 상태 hash, 원장 token과 현재 활성 연결 hash.
- 기존 `POST /api/v1/command-preview`에서 같은 규칙을 RO/query_only transaction으로 검증한다.
  본인/Host/Origin/JSON/확인 헤더는 필요하며 쓰기 OFF에서도 이 조회는 가능하다.
- 기존 `POST /api/v1/commands`가 v13/writer/300초 ACK를 통과해야 실제 저장한다.

대상 hash는 원문·연결·평가 전체 이력과 현재 연결 거래의 동일성을 결속한다. 원장 token이
그대로인 legacy 연결/평가 변경도 거절한다. 본문 대상 ID, 이전 연결/평가 ID와 활성 연결 hash도
별도로 대조한다. 조회 뒤 변경 시 새로운 조회·preview·확인을 요구하며 자동 재시도하지 않는다.

## 원자성·이력·호환

decision_journal의 순수 prepare와 owning transaction adapter를 legacy wrapper/새 API가 공유한다.
판단 부속 사건·전후 감사·receipt·scope NONE/NOT_REQUIRED 완료 effect는 같은 commit이다.
ACK 마지막 검사나 receipt/감사 실패 시 전부 rollback한다. 금융·정책 파생 갱신은 실행하지 않는다.
원래 판단/연결/평가 행과 hash는 다시 쓰지 않으며 같은 요청의 정확 replay는 원래 확인서를 반환한다.
응답 단절·새로고침 후에는 공유 미확인 요청 1개를 보존하고 GET 확인부터 한다.
새 요청의 명확한 JOURNAL_UNAVAILABLE 거절은 해제하지만 이전 응답 단절의 불확실성은 유지한다.

v13 감사 262144자 제한을 지키기 위해 전체 역사 원문을 매번 복제하지 않는다. 전후 감사는
원본 사건 hash·연결/평가 이력 hash/개수·활성 연결 hash·해당 연결 또는 최근 평가를 결속한다.
원문과 전체 연결 당시 snapshot/평가 당시 연결은 기존 immutable journal에 보존된다.
감사의 최근 평가는 평가 당시 연결을 hash/개수로 참조하며 데이터 자체의 진위를 인증하지 않는다.
긴 이력도 조용히 잘라 저장하지 않으며 기존 journal 한도/무결성 검사 실패는 명시 오류다.

선택 이관 8/12/13의 SQL·서명과 기존 v12 request/receipt 계약은 불변이다. 새 DDL/이관은 없다.
운영 DB/설정/예약/조회 서버·금융 기록 활성화/생산 전략·세대·shadow·주문은 변경하지 않는다.
시험 DB의 RO/원자 rollback/낡은 상태/긴 이력/과거 보존·인증과 합성 브라우저 검증은 source
receipt와 logs/decision_commands에 보관한다. 삼성 실제 기록과 무인 복구 인증은 후속이다.
남은 입력 5개는 수동 관측/개인 제약·기간 결산/사용자 메모·외부 원문이다.
