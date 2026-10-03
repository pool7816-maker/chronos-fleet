# Phase 117 — 운영 원천 읽기·임시 상태 이력·판단 근거 연결

기준: 2026-10-02 KST. `codex/annex-source-journal` 개발 묶음.
2026-10-03 사용자 승인으로 Phase 115~117 기능 HEAD 21cb7e7을 master fast-forward·
GitHub push·Drive apply/check로 배포하고 3자 일치를 확인했다. 현재 코드 배포는 Phase 117 / 공용 DB v9다.
실행 중 앱/MCP의 새 코드 로드는 확인하지 않았다.
실제 수집·공용 DB DDL/저장·초기 상태 생성·운영 지속/해제 활성화는 수행하지 않았다.

## 이번 결과

운영 자료의 읽기 연결, 임시 DB의 불변 원장과 원자 발행, 패킷·계획·보관 판단 근거의
동일 참조 연결을 구현했다. 원천에서 다시 계산한 이력을 참조하며, 별도의 연구 상태가
현재 생산 방향·계좌/전술 계산·주문 권한을 대체하지 않는다.

| 파일 | 역할 |
|---|---|
| annex_sources.py | 한 읽기 transaction의 기존 지표/meta·QQQ 가격·최신 수집 원장 → 원천 batch·품질·측정값 |
| annex_journal_schema.py | 명시적으로 임시 DB에만 설치할 수 있는 네 테이블·불변/연결 guard |
| annex_journal.py | 읽기 후보, UNKNOWN부터 전체 재계산, source/head 비교 후 원자 발행 |
| annex_binding.py | 검증한 checkpoint/rules/batch/source/producer의 연구용 참조 |
| analyzers/execution_lineage.py / advisor/context_builder.py / advisor/contracts.py | 계획과 패킷의 참조 해시 결속·불일치 거절 |
| decision_evidence.py / decision_snapshot.py | 사용자 확인으로 저장하는 기존 근거의 같은 읽기 transaction에 참조 포함 |
| collect_all.py | 앞으로 기록하는 시작·종료 시각에 명시 시간대 포함; 실제 실행은 하지 않음 |

## 자료 연결과 판단 한계

capture_raw는 호출자가 연 한 transaction에서 고정 SELECT/PRAGMA table_info만 실행한다.
새 DB 연결·DDL·쓰기를 하지 않는다. 430일의 소비 범위, 지표/meta 각 9,000행·QQQ 가격
800행·batch 4 MB의 상한을 검사한다. 초과는 조용히 잘라 성공시키지 않는다.
기록은 고정 schema 목록과 실제 소비 행을 content hash로 묶는다.

지표 저장일을 관측일로 사용하지 않는다. indicator_meta의 실제 observation_date,
시간대 있는 retrieved_at, source/series/run_id/fetch_status를 확인한다. 최신 행의 근거가
잘못되면 이전 성공 행으로 폴백하지 않는다. 동일 관측일의 재수신은 한 관측으로 합치고,
같은 확보 시각의 다른 값·주간/완료 세션 공백을 확인한다.

ICSA 52주 저점과 4주 평균, Indeed 53개 주간 관측의 YoY, NFCI의 3주 발동/2주 해제,
VIX term의 5세션 발동/3세션 해제를 공통 임계값으로 계산한다. 중간 값은 마지막 상태를
보존한다. QQQ는 price_asof가 있는 완료 세션의 연속 365일 창·원시 평균 SMA120·5/10일
조건을 사용한다. 기존 DB의 가격 정밀도로 계산하며 원래 공급자의 더 높은 정밀도를
복원했다고 주장하지 않는다. 기간 부족은 GAP, 미완료·근거 오류는 FAILED다.
기존 flatline 정책을 해당 변동성 지표에 적용한다.

음수 Sahm은 정상적인 해제 근거가 될 수 있다. 운영 adapter와 Phase 115 연구 입력에서
Sahm의 불필요한 비음수 제한을 제거했다. HY의 비음수 제한과 발동/해제 숫자는 유지한다.

ICSA/Sahm의 신선도는 기존 DATA_QUALITY의 평일 기준을 사용한다. NFCI/Indeed에는
명시된 허용 경과 설정이 없어 기본 WEEKLY_AGE_POLICY_UNSET/FAILED로 남긴다.
weekly_age_limits의 명시 가정은 batch 안에 봉인되는 연구 입력이며 생산 설정이나
사용자 승인을 대신하지 않는다. 합성 검사의 14일은 승인 정책값이 아니다.
일일 위험 자료는 마지막 완료 XNYS 세션이 필요하다. 이 연구 경계의 엄격성을
기존 생산 신선도 허용값의 변경으로 해석하지 않는다.

QQQ portfolio_etf에는 실제 retrieved_at/run_id가 없다. 읽기 cutoff는 그때 DB에서
확보한 OPERATIONAL_KNOWN_AT만 의미한다. 원래 확보·공표·source vintage를 생성하지 않는다.
batch released_at/vintage는 NULL이다. 주간 원천의 공식 YoY 수정 계보나 historical
public availability/OOS 인증과 구분한다. 전달한 cutoff·DB 값 자체의 진위 인증은 아니다.

최신 수집 run의 시각/상태/누락과 critical source stage를 함께 읽는다. 최신 지표 meta가
다른 미완료 run에 속하면 SOURCE_RUN_NOT_CURRENT로 차단한다. 설명되지 않은 실패·
시간대 부재·원장 부재를 과거 성공으로 숨기지 않는다. indicators 성공과 알려진 계좌/
regime 발행 실패가 분리되어 있으면 관측한 core 신호는 보존한다. portfolio_etf 실패는
가격 쪽을 차단하며, 계좌 실패가 노동/신용 이력을 지우지 않는다. core 성공은 전체
계좌·전술 성공이나 주문 허가를 의미하지 않는다.

## 임시 저장소와 동시성

잠정 선택 번호 10은 MIGRATIONS에 등록하지 않았다. 현재 운영 schema 1~9 checksum과
실제 DB v9는 그대로다. apply_temporary/publish_temporary는 main DB가 메모리 또는
OS 임시 디렉터리의 파일이고, 공용 chronos-fleet-db나 추가 attached DB가 아닐 때만 동작한다.
기존 일반 운영·페이지·MCP·조회는 테이블을 생성하지 않는다.

네 테이블은 원천 record, batch, checkpoint, 조건부 head다. 불변 테이블에는 UPDATE,
DELETE뿐 아니라 INSERT OR REPLACE 우회를 막는 INSERT guard도 둔다. 참조/FK·sequence·
같은 규칙/시각 중복·head의 이전 hash와 다음 sequence 연결을 확인한다. guard SQL이
없거나 바뀌면 읽기도 거절한다. 운영 writer/lease 권한은 아직 연결하지 않았다.

prepare는 같은 snapshot의 head와 원천에서 후보만 만든다. publish_temporary는 자체
BEGIN IMMEDIATE에서 head·소비 원천 fingerprint를 다시 검사하고 네 테이블을 전부
커밋하거나 전부 rollback한다. source/head 변경, 잘못된 후보·규칙/코드 변경은 실패다.
동일 후보의 재시도는 기존 checkpoint를 반환하며 행/sequence를 늘리지 않는다.
더 늦은 cutoff의 실제 후보는 이전 hash를 참조하지만 주간/세션 확인 수는 원천의
서로 다른 관측만 센다. 같은 시각의 수정·역순은 기존 순수 계약대로 거절한다.

read_head는 자기 hash만 신뢰하지 않는다. 불변 record/batch의 인덱스와 원문 hash를
대조하고, 현재 같은 producer 코드·설정으로 모든 원천 측정과 checkpoint를 UNKNOWN부터
재계산한다. 이전 코드의 원장을 조용히 재해시/초기화하지 않는다. 규칙/producer 변경은
명시 변환·새 초기화 설계가 필요하다. 이번 임시 원장은 최대 500개 checkpoint다.
운영 장기 원장의 증분 검증·신뢰 anchor·보관/용량 관리는 후속이며, 기존 근거 캡처의
8 MB 읽기 상한을 넘는 이력은 실패로 닫는다.

## 패킷·계획·판단 근거 연결

참조 계약은 chronos.annex_shadow_reference.v1이다. 상태는 EMPTY/MATCH/BLOCKED_DATA/
SOURCE_CHANGED이며, checkpoint/rules/batch/source/producer hash·sequence·checkpoint 시각과
읽기 시각을 보존한다. 읽을 때 현재 원천/품질/측정과 head를 다시 대조한다. 조회는
checkpoint를 발행하거나 지속 기간을 증가시키지 않는다.

scope=TEMP_SHADOW_REFERENCE_ONLY, execution_authority=false, production_connected=false,
production_state_alignment_certified=false다. MATCH는 임시 연구 원장과 소비 자료의
정합이며 생산 레짐 일치·실행 허가가 아니다. 자기 봉인된 참조 하나만으로 DB 출처를
인증하지 않는다. 기존 생산 상태·계좌/전술 gate·수량을 바꾸지 않는다.

attach_to_planning은 명시 참조를 planning에 추가한다. 정본 plan 봉인은 이를 plan hash에
포함하고 패킷 조립은 같은 참조를 packet hash에 포함한다. 이미 봉인된 계획에 다른
참조를 붙여 재봉인하지 않는다. packet/plan의 불일치나 참조의 권한 승격·미래 시각은 거절한다.

기존 decision_evidence의 명시 저장은 같은 capture_reads transaction에서 optional journal을
읽어 planning/packet에 함께 고정한다. source readset에도 이 조회가 남는다. 선택 schema가
없으면 참조 필드를 추가하지 않으며 기존 계획/패킷 계약을 유지한다. 저장된 입력을
메모리에서 다시 계산할 때 같은 참조·packet/plan hash를 대조하고 DB/네트워크에 연결하지 않는다.
실제 사용자 기록을 생성하지 않았다. 기본 앱/MCP의 자동 조회에 임시 journal을 붙이는
활성화 플래그나 새로운 도구/UI는 만들지 않았다.

## 실제 읽기 확인과 발견한 보완점

2026-10-02 10:10/10:22 KST에 실제 공용 DB를 mode=ro/query_only/BEGIN으로 읽었다.
지표 1,671행·meta 994행·QQQ 가격 175행·최신 run 1개/stage 27개가 소비 범위에서 읽혔다.
원천을 저장·전송하거나 실제 checkpoint를 생성하지 않았다. 마지막 읽기 전용 schema status는
현재/예상 v9/9·pending/issue 없음이었다. 전체 DB lineage의 진위나
무결성을 검증한 결과가 아니며 현재 운영 레짐/시장 위험을 판정한 것도 아니다.

최신 run은 09:13:34~09:14:33의 시간대 없는 문자열·degraded·missing_keys=[]였다.
실패 critical stage는 없었다. 현행 writer가 host naive 시각으로 기록하는 코드와 대조했다.
새 strict adapter는 시간대를 추정하지 않아 이 입력을 차단한다. 미래 기록만 명시 시간대
ISO로 변경하고 기간 계산도 aware 시각으로 맞췄다. 과거 행·원장을 소급 수정하지 않는다.
배포 후 실제 새 수집 원장의 형식 확인은 별도 운영 범위다. 이번에는 수집을 실행하지 않았다.

과거 지표/meta·QQQ price_asof 누락과 세션 부적합도 확인했다. 해당 누락·연속 기간 부족과
NFCI/Indeed 신선도 기준 미확정은 원천/운영 적용 전에 보완해야 한다. 새 연구 adapter의
차단을 현재 생산 시스템 장애나 Red로 부르지 않는다. 공표/vintage를 추정 생성하지 않는다.

## 검증과 후속

최종 전체 Python compile 379개, `pytest -m "not live_api" -q`
2,384 passed / 17 deselected를 확인했다(212.23초). 새 연결 검사 99개가 포함된다.
검사에는 원천 누락/미래/naive 확보·재수신·주/세션 공백·flatline·가격 기준일, core/계좌
실패 분리, immutability/REPLACE·schema 변조·위조 재계산·rollback·두 SQLite 연결의 경쟁,
반복 조회 무쓰기, 기존 v9/migration checksum 보존, 패킷/계획 결속과 보관 근거의 실제
격리 계산/메모리 재현을 포함한다.

다음 개발은 운영용 선택 migration/지정 기록자·수집 lease 경계, 명시 seed/shadow 발행,
현재 생산과의 차이 비교·최종 regime 원자 발행/읽기 연결이다. 임시 원장 상한과 근거
캡처 용량에 맞는 장기 이력 검증/anchor도 실제 운영 저장소 전에 구현해야 한다.
NFCI/Indeed 신선도 기준과 원천 공백 처리, 초기화 증거를 먼저 결정한다.

코드 배포·공용 DB 확장·실제 shadow 생성/수집·생산 지속/해제 적용은 각각 필요한 승인
범위로 진행한다. Phase 111/113의 과거 DB 승인으로 잠정 10번을 적용하지 않는다.
UNSET 연구 수용 기준·FULLY_LIVE·자동 주문·사용자 기록·외부 AI/유료 API·실자료 OOS는 별개다.
