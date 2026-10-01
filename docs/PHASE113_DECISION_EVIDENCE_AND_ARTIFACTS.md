# Phase 113 — 판단 당시 근거와 연구 자료 상담 연결

기준: 2026-10-01. codex/decision-evidence-v1 worktree 개발 및 사용자 승인 배포 완료.
운영 master/GitHub/Drive/상담 지침 반영과 승인 공용 DB 8→9 이관을 완료했다.
Phase 110~112 배포 및 공용 DB v8은 이전 시점 기록이며 최신 적용 증거는 문서 끝에 남긴다.

## 이번 범위

1. 사용자가 현재 판단 저장 때 별도 확인하면 동일 DB transaction에서 당시 입력·v2 계산·
   DecisionPacket·수량 계획(허용될 때만)의 ID/SHA를 묶는다.
2. 보관 입력으로 같은 정본 계산을 다시 실행해 패킷/계획 동일성을 대조한다.
3. Phase 112 연구 ZIP을 명시 보관하고 기존 14개 상담 도구의 query/read로 읽는다.

전략 임계값·레짐/기어/딥바이 규칙·생산 승격·주문·수집 원천은 변경하지 않는다.
사용자 판단 방향과 검토 시나리오는 별개다. 계획은 저장 시 계산하며, 사용자가 저장 전에
그 계산 결과를 읽었거나 그 계획대로 실제 거래했다는 인증이 아니다.

## 당시 근거 저장 계약

decision_journal.record_decision의 capture_evidence=True 확인만 새 근거를 저장한다.
기본 False, 과거 RETROSPECTIVE에는 현재 근거를 붙일 수 없다. 기존 판단 자동 백필도 없다.
지정 기록자/쓰기 허용 여부를 확인하고 기존 journal의 BEGIN IMMEDIATE 안에서 수행한다.

- decision_snapshot.capture_reads: ContextVar로 내부 database.get_connection 소비자를 같은
  transaction으로 연결한다. 기존 소비자의 close/context exit는 소유자 transaction을 닫지 않는다.
- SQLite authorizer로 쓰기/DDL/ATTACH/transaction·위험 PRAGMA·credential 조회를 거부한다.
  읽기 예외를 내부 계산기가 삼켜도 전체 캡처를 실패시키며 부분 근거를 저장하지 않는다.
- 실제 SQL·바인딩·열 이름·소비한 행만 source_readset으로 보존한다. 전체 DB 복제/모든 원천 조회
  인증은 아니다. 바이너리/비유한 값과 크기 초과는 차단한다.
- run_regime(save=False, allow_network_fallback=False), build_planning_context,
  build_operations_snapshot(include_collection_health=False) 및 저장 비용 환경을 읽는다.
  관측/확보 lineage가 있는 DB 행을 보존하되 미상 공표/vintage를 복원하지 않는다.
- REVIEW/ORDER/CONTRIBUTION/M1_TRANSITION/DEEP_BUY_SCENARIO는 안정 코드 선택지다.
  임의 질문에서 거래 의도를 자동 추론하지 않는다. 원문 판단은 자유 메모다.
  paired rebalance/FIFO 세금 계획의 근거 재현은 이 초기 묶음에 포함하지 않는다.
- 정본 조립기가 차단한 수량은 그대로 비워 둔다. 차단 전 숫자를 별도 복구하지 않는다.
- 코드/방법론 파일 해시를 전후 대조하고 한 근거는 UTF-8 8MB 이하로 제한한다.
  날짜 변경·계산/저장 실패는 부모 판단과 근거 모두 rollback한다.

기록 시점 DB snapshot만 atomic이다. 파일/OS 시각/실행 중 import 코드와 디스크 정합,
원천 진위·공개 시각·거래 이전 지식은 인증하지 않는다.
non_db_inputs_atomic=false, runtime_source_alignment_certified=false,
captured_packet_user_review_certified=false를 보존한다.
배포 후 새 앱/상담 연결에서 코드를 로드해야 하며 실제 런타임 QA는 별개다.

## 선택 DB 버전 9

decision_evidence_schema.py는 선택 migration 9의 정본이다.
기존 1~8 SQL/checksum을 바꾸지 않고 decision_evidence 테이블·검색 index·parent/수정/삭제 거부
trigger만 추가한다. event_id는 부모 판단당 하나다. JSON·SHA·packet_id·plan_id·실제 기록 시각을 저장한다.
부모 event context의 참조 SHA/ID와 자식 근거를 읽기 때 함께 대조한다.

DB v8은 일반 운영과 기존 판단 기능이 계속 호환된다. 새 근거 기능만 승인 이관 후 활성화한다.
앱 로드/MCP/query/export는 DDL을 실행하지 않는다. 과거 v8 승인은 v9 허가가 아니다.

운영 이관 승인 시: 쓰기/수집 없는 경계 확보 → 기존 예약 상태 보존/필요 시 중지 →
명시 backup → 기존 migration status/plan/apply → 기존 테이블 내용 대조 →
v9 guard/상태 확인 → 예약 원상 복구. 기존 거래·시장·정책 행은 수정하지 않는다.
v9 뒤 v8만 아는 구코드로 돌리면 unknown migration으로 차단될 수 있어 코드 rollback은 별도 검토한다.
DB 행 삭제/다운그레이드를 제공하지 않는다.

## 읽기·검토 ZIP과 재현

- DECISION_EVENT는 기존 판단 이력과 작은 근거 참조를 읽는다.
- DECISION_EVIDENCE는 선택 v9에서만 당시 근거를 읽으며 판단일/ticker 필터를 쓴다.
  최대 100건의 metadata, 원문은 기존 part 분할. 선택 후 DB/거래 revision 변경은 재조회한다.
- 같은 읽기 snapshot의 검토 ZIP에 decision_evidence.json을 추가한다.
  전체 근거 16MB 초과는 기간 축소를 요구하며 원문을 조용히 절단하지 않는다.
- 화면 원문 다운로드/명시 재계산은 DB 쓰기·원천 수집·외부 AI를 호출하지 않는다.
- 재계산은 저장 regime/planning/operations/request/built_at을 같은 해시의 계산기로 조립한다.
  파일 해시 변경 시 ENGINE_OR_METHOD_CHANGED로 차단한다. MATCH/MISMATCH는 계산 동일성이다.

결과는 FROZEN_INPUT_CANONICAL_PLAN_PARITY다. 여러 기간 레짐/기어/cycle을 재생한 v2 전체 통제군,
장기 계좌 성과·OOS·인과 기여도·원천 진위 인증으로 올리지 않는다.

## 연구 ZIP 보관과 상담 읽기

- 화면 업로드와 별도 확인/보관만 publish_artifact를 호출한다.
  DB/정책/거래를 쓰지 않으며 지정 기록자·읽기 전용 환경 계약을 확인한다.
- 이 설치의 고정 비공개 logs/research_artifacts/<원문SHA256>.zip에 보관한다.
  Git 제외 자료다. 사용자 임의 출력 경로/MCP 경로 인자는 없다.
- 기존 Phase 112 4/6개 고정 member만 받는다. 중복·다른 파일·경로·symlink·암호화·24MB 초과 거부,
  manifest/입력/관찰/결과 SHA와 chain을 대조한다. 추출하지 않는다.
- 보관 때 결과를 같은 오프라인 연구 계산기로 재계산하여 일치 여부를 확인한다.
  tempfile flush/fsync와 같은 volume의 원자 hard-link claim으로 기존 원문을 덮어쓰지 않는다.
- chronos_mcp/artifacts.py는 고정 폴더만 읽는다. 최대 100 ZIP/전체 64MB 초과는 실패한다.
  metadata 목록 후 선택한 원문 part만 반환한다. 새 파일/변경/삭제/mtime 변경은 재선정한다.
- 기존 query/read에 RESEARCH_ARTIFACT를 추가하며 도구 14개를 유지한다.
  cadence 기본값/all, count/compare_previous/ticker는 생략한다.
  date_from/date_to는 UTC 로컬 파일 보관일이며 관측일/공표일/사용자 recorded_at과 다르다.
- 읽기 때 해시/입력 계약을 재확인하지만 결과를 재계산하지 않는다.
  result_calculation_verified_on_read=false를 표시한다. SHA는 동일성이지 서명·진위 인증이 아니다.
- 상담은 필요 자료를 명시 선택해 읽는다. 기록·계획·ZIP이 최신 DecisionPacket을 대체하지 않는다.

개발 검사에서는 실제 상담 AGENTS를 변경하지 않았다. 이후 승인 배포에서 canonical template의
새 읽기 안내를 이전 정본 대조·백업·교체했다. 새 클라이언트의 실제 로드 확인은 별개다.

## 실제 남은 작업

- 사용자 실제 판단·선택 ETF·검토/연구 ZIP·새 상담 연결의 좁은 실사용 확인.
  가짜 운영 판단/자동 백필/기존 종결 상담 QA 반복은 하지 않는다.
- 현재 v2 전체 기간 통제군: 동일 자료/자본/입금/비용/시점 및 레짐·기어·ammo cycle·현금 계획.
- 실제 공개 원천·공표/확보/vintage 연결, 자료 선택과 새 수집 승인.
- 사전 연구 기준·축 독립성·반증/과잉 방어/재진입 에피소드·OOS/롤링/FX/세금 민감도.
  최소 관측/독립 에피소드와 UNSET 수용 기준을 임의 확정하지 않는다.
- paired/FIFO 세금 근거 캡처 확장은 필요한 사용자 사례와 별도 범위가 있을 때 구현한다.

## 개발 검증

임시 SQLite/합성 ZIP만 사용한다. 동일 snapshot/스레드 격리·금지 SQL·삼켜진 오류·크기 제한,
선택 v9/기존 checksum·원자 rollback·immutable guard·과거 복기 차단·날짜 변경,
실제 DB-only 계산 경로/오프라인 해시 재현·원문 export·MCP 기존 14개 도구·ZIP 재계산/변조,
목록 변경/고정 경로/날짜 계약·확인형 UI·입력 governance를 검증한다.
운영 DB 쓰기·실자료 생성·수집·AI 전송·유료 호출·주문·배포는 이번 개발 검사에 포함하지 않는다.


## 2026-10-01 운영 입력 읽기 전용 점검

실제 공용 DB를 SQLite mode=ro/query_only/BEGIN으로 열고 새 REVIEW 캡처를 메모리에서만 실행했다.
네트워크 연결을 차단한 프로세스이며 부모 판단/근거 행·파일을 저장하지 않았다.
입력 조회 234회/소비 행 5,979개, 근거 JSON 1,432,592 bytes였으며 저장 입력의 패킷 재계산 MATCH를 확인했다.
이 수량은 해당 점검 시점의 개발 증거이고 최신 시장/현금/관측 수를 대신하지 않는다.
REVIEW이므로 plan_id는 없었다. 실제 사용자 판단 저장/수량 계획 검토·ZIP 운영 export·상담 재접속 QA는 별개다.

운영 master/GitHub/Drive 동기화는 c592ead에서 PASS, 실제 DB status는 8/8 compatible/pending·issue 없음이었다.
실제 상담 AGENTS SHA는 84625478a39e1b5c49adb5f0c43fee32dd5a766aba25a00a8fe92db705b309b9로 이전 정본 그대로다.
이 문단은 개발 검사 당시의 증거다. 이후 배포·DB v9 적용은 아래 승인 배포 기록을 따른다.


## 최종 개발 검사

최종 Python 365개 compile 통과, pytest -m "not live_api" 2,091 passed / 17 deselected.
새 Phase 113 검사는 53개이며 기존 비-live 검사를 포함한다. git diff --check도 통과했다.
실제 DB를 새 코드의 읽기 전용 migration plan으로 확인한 결과는 current 8/expected 9,
compatible=true, required pending 없음, optional pending [9], issues 없음, writes=false다.
선택 v9 SQL checksum은 5c567a5851a78bc319ff94682bbd9eb489523895366c62c07bed22f69cd9bc2a다.
당시 근거 읽기는 부모 판단 전체 SHA/검색 필드·시각/revision과 자식 ID/SHA를 함께 검증한다.
위 개발 검사에서는 코드 배포·실제 DB 이관·사용자 판단 생성·실자료 ZIP 보관·새 상담 클라이언트 시험을 수행하지 않았다.

## 2026-10-01 승인 배포와 DB 8→9 적용

- 기능 커밋 `adc89f6bd605b4500481b5829d337ccbead0e345`을 깨끗한 master에 fast-forward하고
  GitHub push·Drive 인수인계 미러 apply/check PASS를 확인했다.
- 실제 상담 AGENTS는 이전 배포 정본의 CRLF/LF 차이만 있음을 확인했다. 원본 백업은
  `D:\chronos-advisor\.deployment-backups\AGENTS.before-phase113.20261001_221535.md`다.
  새 정본과 원자 교체 후 SHA `29a3e0bab7d35c1ed5ea9eb2d41f304ebb969385395eb693681df3cf7dbfb950` 일치를 확인했다.
- 지정 기록자 `DESKTOP-M39QKF4`, 앱/수집 프로세스·활성 lease·SQLite sidecar 없음을 확인하고
  예약 `ChronosFleet_Collect`의 Enabled=true 상태를 보존해 일시 비활성화했다.
- 명시 `migrate_db.py --apply`의 자동 백업은
  `G:\내 드라이브\chronos-fleet-db\backups\chronos_20261001_221729.db`다.
  기존 모듈의 최근 60개 보관 정책에 따라 오래된 백업 1개를 정리했으며 운영 DB 행은 삭제하지 않았다.
- 이관 전 메모리 snapshot ↔ 백업, 백업 ↔ 이관 후 DB를 대조했다. 기존 40개 테이블은
  schema_migrations의 기존 1~8 행을 포함하며, 각 행의 타입/값을 해시로 비교해 내용 보존을 확인했다.
  기존 schema/sequence도 동일하다. 새 v9 근거 테이블·index/immutable guard와 migration 9 행을 추가했다.
- 백업 버전 8·운영 버전 9, 양쪽 integrity OK, 운영 9/9·pending/issue 없음,
  v9 checksum 일치·근거 capability=true·검증 시 근거 0행을 확인했다.
- 검증 보조 코드가 capability 반환형을 잘못 가정해 처음 후검사 출력은 중단됐지만,
  이관은 이미 성공했고 finally에서 예약을 복구했다. DDL을 반복하지 않고 읽기 전용으로
  백업/기존 내용/guard/활성 상태를 다시 대조하여 22:19 KST에 후검사를 완료했다.
- 예약은 Enabled=true/Ready로 복구했다. 비공개 해시 대조 영수증은
  `D:\chronos-fleet\logs\deployments\phase113_db9_20261001_221729.json`에 보관했다.

실제 사용자 판단 저장·수량 계획의 사전 사용자 검토·운영 ZIP/선택 ETF 읽기·새 상담 연결 QA는
인증하지 않았다. 추가 수집·외부 AI·유료 호출·주문·가짜 판단/근거 생성은 실행하지 않았다.
이 창에서 이어갈 개발 묶음과 자료/승인 경계는 `docs/TODO_NEXT.md` §1.2에 정리했다.
배포 기록·후속 목록 반영 후에도 Python 365개 compile과 비-live 검사 2,091 passed / 17 deselected를 확인했다.
