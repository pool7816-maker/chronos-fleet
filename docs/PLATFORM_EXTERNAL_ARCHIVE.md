# 외부 원문 보관 공통 입력 (W03)

2026-10-21. EXTERNAL_TEXT_ARCHIVE를 기존 명령 API와 PC·모바일 기록 화면에 연결한다.
기존 v12 3개 + 신규 v13 20개 = **일반 입력 23개 모두 구현**이다. 1cb4f39의 GitHub·Drive
승인 동기화는 완료됐으며 이번 시작 검사도 MATCH였다. 입력 구현 완료와 실제 운영 전환은 다르다.

## 저장 대상과 입력

기존 external_intelligence 테이블을 사용한다. 새 DB·DDL·이관·별도 파일 staging은 추가하지 않는다.
database.save_external_intelligence_in_transaction을 기존 Streamlit 저장과 공통 writer가 공유한다.
구 저장 함수의 bool 반환·기존 요약/문맥 저장·지정 기록자/읽기 전용 계약은 유지한다.

새 명령은 NEW 대상에 원문 한 건을 추가한다. required body는 stored_date/source/report_type/raw_text,
optional은 publication_at/source_ref다. 다른 필드·요약·충돌 판정·시장 문맥 주입은 거절한다.
출처/유형 정본은 external_intelligence.REPORT_SOURCES/REPORT_TYPES이며 화면도 같은 목록을 사용한다.
출처·유형 선택은 빈 값에서 시작한다. 과거 `기타` 별칭은 OTHER 필터와 표시에서만 지원하며,
알 수 없는 과거 출처·유형도 전체 목록/상세에서 그대로 읽을 수 있다. 과거 행을 변환하지 않는다.

보관일은 발행일이 아니다. 발행 시각은 명시 확인한 시간대 포함 ISO 시각만 받고, 화면의 날짜·시간
위젯은 한국 시간 KST라고 표시해 기기 시간대에 따라 바뀌지 않게 한다. 서버는 UTC로 정규화한
사용자 진술을 감사에 보존한다. 모르면 null이며 보관일/서버 저장 시각으로 채우지 않는다.
출처 참조는 선택 자유문이며 링크를 열거나 자료를 내려받지 않는다.

원문은 기존 MAX_REPORT_CHARS=100000의 Unicode 문자 수로 제한한다. 공백·줄바꿈·이모지와
붙여넣은 지시/HTML을 그대로 보존하며 실행·렌더링하지 않는다. 브라우저는 코드 포인트로 같은
길이를 세고 붙여넣기를 자르는 maxLength를 쓰지 않는다. 초과·빈 원문은 전체 거절하고 입력을 남긴다.

기존 일반 기록의 65536-byte 제한은 유지한다. 원문 명령/preview만 최대 1048576-byte 전송을 허용한다.
기존 v13 확인서의 262144자 SQL 한도는 변경하지 않는다. 본문 canonical JSON은 220000자 이내이며
제어문자 escape 등으로 넘으면 일부를 잘라 통과시키지 않는다. 최종 확인서 크기도 commit 전에 확인한다.

## 원자 저장과 과거 원문

본인/Origin/확인 헤더·명시 confirmed·공통 원장 token·schema/기록자·300초 ACK 계약을 재사용한다.
원문 행은 raw_text 전체와 빈 claude_summary/regime_snapshot, conflict_flag=0으로 추가한다.
0은 현재 시장 대조 성공이 아니다. 저장 직후 원문·metadata/빈 요약을 같은 transaction에서 다시 대조한다.
잘못된 trigger가 원문을 바꾸어도 전체 작업을 rollback한다. 수집·AI·정책/금융 파생은 실행하지 않는다.

원문은 불변 v13 receipt의 원래 request.body.raw_text에 전문 보존한다. before는 null이고 after 감사에는
행 ID, canonical 행 hash, 원문 UTF-8 SHA-256/문자·바이트 길이, 보관일·사용자 진술 발행/출처를 결속한다.
원문 행·원래 확인서·감사·NONE/complete effect·마지막 ACK 확인은 하나의 commit이다.
ACK/감사/확인서/effect 실패면 모두 rollback한다. 별도 파일 복사나 사후 원문 갱신은 없다.

정확 replay는 ACK 검사·추가 저장·파생 갱신 없이 원래 확인서를 반환한다. 같은 UUID로 내용을 바꾸면
거절한다. 금융 기록과 공통 미확인 요청 슬롯 한 개를 공유하며 응답 유실 뒤에는 기존 UUID/원문을
탭 sessionStorage에 보존해 GET 확인 또는 명시 재시도한다. 저장 공간 부족이면 POST 전에 멈춘다.
이는 영구 초안 저장이 아니며 탭을 닫거나 브라우저 자료를 지우면 미확인 요청을 잃을 수 있다.

이후 legacy 경로에서 현재 행이 수정·삭제돼도 불변 확인서의 원문은 남는다. 현재 행과 보관 당시 행을
대조해 MATCH/CHANGED/MISSING을 구분한다. 새 API에 정정·삭제·복원 기능을 추가하지 않는다.
기존 legacy 자료 전체의 변경 이력을 소급 복원하거나 과거에 잘린 원문을 복구한 뜻은 아니다.

## 조회·화면·어드바이저

- GET /api/v1/manage/external-archive: CURRENT/ORIGINAL 정본 범위, 보관일 시작/종료·출처·유형 필터,
  최대 50건의 안정된 순서와 다음 offset. 목록에는 원문을 포함하지 않는다.
- CURRENT는 date/id 내림차순의 기존 행이며 unknown 과거 분류도 숨기지 않는다.
- ORIGINAL은 본인 principal의 API 보관 확인서 이력이다. 현재 행이 없어도 조회할 수 있다.
- GET /api/v1/manage/external-entry: 양자택일 record_id 또는 request_id. 동일 RO/query_only transaction에서
  읽으며 원래 receipt·감사 hash와 보관 원문/행 hash를 대조한다. 오류·다른 본인의 원문은 반환하지 않는다.

과거 행의 raw/summary/context 합계 200만자 또는 UTF-8 합계 800만바이트 초과는 조회를 거절한다.
큰 과거 행의 일부를 전문처럼 반환하지 않는다. 원본 참조 대조도 과대 현재 행을 무제한 읽지 않는다.
JSON/SQL hash는 로컬 자료 동일성 검사이며 작성자 진위·암호화·외부 공인 서명이 아니다.

기록 화면의 접힌 `외부 자료 원문 보관`에서 선택·원문 확인·별도 최종 확인 후 저장한다.
현재 보관 내용과 보관 당시 원문을 분리하고, 과거 AI 요약/충돌 표시는 현재 검증 결과가 아니라고 표시한다.
본문은 일반 텍스트이며 HTML·링크·원문 속 지시를 실행하지 않는다. 연구/AI 요청 메뉴를 만들지 않는다.
모든 조회는 본인 인증·no-store 경계이며 자료 목록/원문을 장기 브라우저 캐시에 남기지 않는다.

기존 어드바이저 EXTERNAL_ANALYSIS는 같은 테이블의 새 원문을 기존 부분 조회로 읽을 수 있다.
어드바이저의 기존 데이터 의미/도구/선택 기준은 변경하지 않는다. 새 발행 근거·불변 원문 비교 화면을
기존 MCP가 자동 주입한다고 주장하지 않는다. 선택 상담과 실제 원문 보관은 별도 사용자 작업이다.

## 백업·검증·운영 경계

원문/불변 확인서/감사는 기존 전체 DB 백업에 포함되므로 새 private 파일 백업 루트가 필요하지 않다.
임시 DB에서 현재 행을 삭제한 뒤 표준 백업→새 파일 복원을 수행하고 보관 당시 원문을 재대조한다.
이는 전체 private 자산 복구·Drive cloud ACK·RPO 5분/RTO 1시간의 운영 인증은 아니다.

임시 DB에서 Unicode/최대 길이·원문 보존, 읽기 전용 preview, 동일 UUID replay/변경 거절,
ACK·감사·receipt/effect·원문 trigger 실패 원자 rollback, v11/v12 읽기 호환·자동 이관 없음,
과거 unknown 분류·원문/요약·페이지/필터, 증거 변조 차단, 표준 백업 복원·기존 MCP 연결을 검증한다.
합성 브라우저에서 폭 320/390/736/1024/1360의 입력/preview/현재/원본 20개 배치와
최종 확인·HTML 비실행·과거 분리·필터·응답 유실 후 GET 복구·저장 차단을 검증한다.
최종 전체 compile/비 live_api pytest 및 해당 source receipt가 최종 소스 검증이다.

운영 DB 열기·이전·v12/v13 적용·개인 설정/예약·서버 재시작·실제 기록 활성화는 실행하지 않는다.
기존 이관 8/12/13 SQL/서명과 config/방법론/임계·과거 capsule/hash는 보존한다.
W03 일반 입력 23개 구현 이후에도 파생 명시 재개/여러 scope, 연구·특수 도구의 승인 진입점,
기동/감시·휴대폰 알림·전체 private 복구/실제 정기 ACK·SSD/Advisor/구 기록자 전환과 삼성 실기기
기록/재접속 검증은 후속이다. 자동 주문·생산 세대/shadow 권한은 변경하지 않는다.
