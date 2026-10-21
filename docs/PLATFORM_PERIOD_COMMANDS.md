# 기간 결산과 사용자 메모 공통 입력 (W03)

2026-10-21. PERIOD_DOCUMENT_BUILD와 COMMANDER_NOTE_SET를 기존 명령 API/PC·모바일 기록 화면에 연결한다.
전체 입력 23개 중 기존 v12 3개 + 신규 v13 19개 = **22개 구현/외부 원문 보관 1개 후속**이다.
이전 d9f6798의 승인 GitHub·Drive 동기화는 완료됐다.

## 역할과 기간

기간 분류 정본은 period_document_store.PERIOD_TYPES의 weekly/monthly/quarterly/yearly와 한글 라벨이다.
기간 키는 날짜 위젯에서 만들며 서버도 ISO 주차/월/분기/연도와 실제 날짜 범위를 검증한다.
존재하지 않는 ISO 53주차·0주·잘못된 월/분기·별칭·아직 시작하지 않은 기간은 거절한다.
일별은 기존 저장 호환 범위이며 새 공통 결산 명령의 선택 단위가 아니다.

기존 snapshot_engine의 계산·자동 회고를 재사용한다. API는 save=False와 명시 as_of_date로
오늘 KST까지 읽으며 진행 중인 기간을 완결 기간으로 표시하지 않는다.
기존 직접 호출은 선택 인자를 생략했을 때 종전 기간 범위를 유지한다.
원천 스냅샷 수와 실제 처음/마지막 저장 날짜를 보여주며 원천 없는 날짜를 채우지 않는다.
빈 자료 결산도 부족 상태를 표시하고 사용자가 명시 확인한 경우만 저장한다.

이 자동 회고에는 과거 계산 방식·참고 통계가 포함돼 있다. **현재 생산 전략 판단·주문 승인·
계좌 전체 성과/QQQ 비교·장기 OOS 인증으로 사용하지 않는다.**
전략 수치·전술·신선도/acceptance UNSET·정책/생산 세대 권한은 변경하지 않는다.

## 같은 입력과 독립적인 변경 확인

GET /api/v1/manage/target의 PERIOD는 자동 필드/행 ID/자동 생성 이력 head를 결속한다.
PERIOD_NOTE는 메모 원문/행 ID/메모 이력 head만 결속한다.
공통 원장 token도 계속 확인한다. 자동 영역 변경이 메모 선택을 무효화하거나,
메모 변경이 현재 기간 자동 영역을 덮어쓰도록 섞지 않는다.
삭제 후 재생성·같은 값의 추가 API 이력은 행 ID/이력 head로 구분한다.

현재 문서와 생성 후보를 같은 RO transaction에서 조회한다.
decision_snapshot.capture_read_segment는 기존 snapshot을 빌리거나 기록자의 동일 transaction에
읽기 authorizer를 설치한다. 내부 helper가 별도 연결을 열거나 소유 transaction을 닫지 않는다.
읽기 오류를 legacy helper가 삼켜도 failed capture는 실패로 남는다.

expected_input_revision은 소비한 SQL/매개변수/컬럼·행 수/행 hash, KST 조회 기준일,
핵심 생성 코드/requirements hash·Python 버전에 결속된 64자리 hash다.
expected_document_sha256은 생성 후보의 자동 내용 hash이며 저장시각은 제외한다.
조회·preview·저장 직전에 재계산해 달라지면 STALE_PERIOD_INPUTS로 닫는다.
DB의 data_version이나 거래 revision 하나로 전체 결산 입력을 대체하지 않는다.

이는 실제 소비한 입력의 동일성 확인이며 원천 전문을 별도 동결한 연구 capsule은 아니다.
보관 결과와 입력 식별 근거를 보존하지만 GitHub/감사 hash만으로 과거 원천·vintage를 복원한다고 말하지 않는다.
이전 기간의 비교 자료를 현재 자료로 다시 인증하지 않는다.

## 원자 저장과 이력 보존

database의 기존 두 저장 경로에서 transaction adapter를 추출해 legacy와 공통 writer가 공유한다.
자동 생성/재생성은 commander_note를 건드리지 않고, 메모 저장은 자동 필드를 건드리지 않는다.
저장 직후에도 메모 보존을 확인하며 잘못된 trigger가 메모를 바꾸면 전체 작업을 rollback한다.
없는 문서의 메모 UPDATE 0행을 저장 성공으로 표시하지 않는다.
메모의 공백/줄바꿈을 그대로 보존하고 공란으로 비우기도 별도 확인한다.

새 DDL/선택 이관 없이 기존 v13 불변 감사에 이전/이후 자동 필드의 원문을 손실 없이 보존한다.
원문은 canonical UTF-8 JSON, SHA-256/원문 길이와 ZLIB_BASE64_UTF8_JSON 봉인으로 저장한다.
암호화가 아니며 기존 본인 인증/DB 권한·백업 경계 안의 자료다.
원문 2,000,000 bytes, 압축 후 base64 180,000자와 v13 감사 한도를 적용한다.
기존 문서도 저장 전에 같은 한도를 검사하며 넘으면 덮어쓰거나 잘라서 통과시키지 않는다.
별도 파일 staging·고아 파일·새 백업 경로는 만들지 않는다. 표준 전체 DB 백업에 감사 원문도 포함된다.

메모 감사는 이전/이후 원문과 행 ID를 보존한다. 현재 투영/불변 감사/receipt/완료 effect와
최종 cloud ACK 확인은 같은 commit이며 어느 하나라도 실패하면 모두 rollback한다.
생성 문서를 commit 뒤 따로 갱신하지 않으므로 파생 scope는 NONE/NOT_REQUIRED다.
금융 원장·포트폴리오·정책·수집·외부 AI를 새로 실행하지 않는다.
정확 replay는 생성이나 파생을 재시도하지 않고 원래 확인서를 반환한다.

## 이력 조회와 화면

GET /api/v1/manage/period-history는 본인/기간에 속한 API 이력을 최대 20건씩 안정된 순서로 조회한다.
GET /api/v1/manage/period-history-entry는 원래 receipt·전후 감사 hash와 기간/본인을 대조한다.
압축 전문의 길이·hash·canonical 형식·압축 끝/추가 데이터·해제 한도를 확인한 뒤 전후 내용을 반환한다.
이력은 당시 자료로 표시하며 현재 문서를 되돌리거나 과거 hash를 수정하는 기능은 없다.
legacy 전체 변경 이력을 소급 복구한 뜻은 아니다.

기록 화면의 접힌 관리 영역에서 처리 종류·기간 단위·해당 날짜를 선택한다.
재생성은 별도 체크, 최종 저장은 변경 전후와 자료 부족 여부의 별도 확인이 필요하다.
원천/대상 변화는 선택과 확인을 무효화한다. 메모 비우기도 명시적으로 확인한다.
과거 자동 본문은 안전한 일반 텍스트로 보이며 링크·HTML·외부 자료를 자동 실행하지 않는다.
확인되지 않은 이력 본문은 화면에 표시하지 않는다.
브리핑 첫 화면·성과 기간·어드바이저 역할은 유지한다.

공통 미확인 요청 한 개와 원래 UUID/본문/대상/입력 hash를 탭에만 보존한다.
응답 유실 뒤 GET 확인 또는 명시 재시도하며 새로운 UUID로 자동 재생성하지 않는다.
기존 미확인 요청이 commit됐다면 source가 바뀌어도 먼저 원래 receipt를 반환한다.
미저장으로 확인된 STALE_PERIOD_INPUTS는 재조회로 넘어가며 나중 인증 실패만으로 불명 저장을 지우지 않는다.

## 검증과 운영 경계

임시 DB의 실제 네 기간 builder, RO preview/단일 snapshot, 독립 CAS, 원문 공백/빈 메모,
행 ID/자료 변경·후보 hash·ACK/감사/receipt rollback, 메모 보존 trigger,
큰 이전 결산·비압축성 한도 거절·변조/압축 폭탄·본인/기간/페이지 경계를 검증한다.
합성 브라우저에서 폭 320/390/736/1024/1360의 생성/메모/preview와
재생성 확인·과거 이력·source 충돌·단절 후 GET 복구·빈 자료/선택 이관 차단을 검증한다.
최종 전체 Python compile/비 live_api pytest와 source receipt가 최종 소스 검증이다.

운영 DB 열기·이관·설정/예약·서버 재시작·실제 기록 활성화는 실행하지 않는다.
이관 8/12/13 SQL/서명과 과거 capsule/자료는 보존한다.
운영 기동/휴대폰 알림·전체 private 복구/정기 ACK·손실 5분/복구 1시간·SSD 전환은 별도 후속이다.
