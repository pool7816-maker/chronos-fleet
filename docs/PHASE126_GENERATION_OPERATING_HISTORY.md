# Phase126 — 승인 QQQ 연구 확보·새 세대 운영 이력

최신 적용: 2026-10-05 Phase127 통합 d99f326 승인 배포·실제 DB v11 확장 완료.
아래는 개발 당시 범위이며 실제 새 세대 발행/자동 shadow/생산 활성화는 하지 않았다.
최신 실행 근거는 docs/PHASE127_INTEGRATED_READ_ONLY_USE_AND_RESEARCH.md §7을 따른다.

2026-10-04 KST. 기존 codex/system-readiness 통합 작업 브랜치에서 Phase125 e68a8bd를 이어 개발했다.
이번 사용자 '승인하고 다음 작업 시작'은 직전 제시한 고정 QQQ 연구 확보 계획의 승인과 후속 개발이다.
실제 추가 DB 이관·자동 shadow·생산 전환·외부 AI/유료 API·주문·원격 push의 신규 승인으로 확장하지 않는다.
CRWD/TMF I1은 완료·종결이며 잔여/증빙/같은 실제 원가 재검증을 다시 요구하지 않는다.

## 1. 실제 확보한 자료와 한계

- 승인 범위: Yahoo/yfinance QQQ, 2025-08-01~2026-10-02 포함, 295 XNYS 세션.
- 고정 계획 SHA: 317561cdb84e121db59ea5eedda10d44de3aa2fe3054b369b86227fa41fe75d6.
- 실제 확보: 2026-10-04T12:53:08.043715+00:00 (21:53:08 KST). USD/QQQ ETF·timezone·전체 세션·중복/NaN·분할 없음·SHA 검사 통과.
- receipt SHA: 80815c0419df5629b2c25367e89ed284195be70a72aa49d5aaac59cd5cd821fa.
- artifact SHA: ade3b2ad760dd0bf4a8f143efd48027935353550bf727c47aa02c4736a1d7be9.
- 보관: 작업 checkout의 logs/research_sources/<receipt SHA>/prices.csv·manifest.json·provider_normalized.json·acquisition.json.
  Git/Drive 문서에 가격/개인 원문을 올리지 않는다. 통합 배포 때 필요한 비공개 파일은 검증 후 정본 checkout으로 별도 보존한다.
- 22:02 KST 공용 DB 한 mode=ro/query_only transaction의 읽기 inventory에서 기존 183 누락 세션 모두 별도 연구 후보가 있다.
  기존 날짜 미확인 75행은 그대로이고 실제 DB 전후 SHA는 동일하다.
- raw HTTP·거래소 공식 원본·당시 실제 공표/vintage·원본 행 복구·역사 OOS는 인증하지 않는다.
  Yahoo 현재 확보한 retrospective 자료이며 price/분배금/조정종가 의미를 구분한다. 생산 가격 수집기의 조정 가격을 대체하지 않았다.
- 개인 확인 기록: logs/phase126/qqq_acquisition_verification.json.

## 2. 새 운영 이력 계약

기존 v1 annex_shadow_* 및 임시 ag_*와 분리된 agop_* 6테이블이다.
세대 descriptor는 계산 generation·생산자/규칙/정책·운영 저장 코드·UNKNOWN 초기화를 불변으로 묶는다.
동결 runtime manifest는 실제 정적 import 의존 폐쇄 집합과 Python/패키지 버전을 추가 결속한다.
같은 계산기라도 다른 운영 코드 세대의 batch/event/head는 별개다. 불변 raw record만 내용 주소로 재사용한다.

- annex_generation_schema.py: 선택 v11, 불변 세대/record/batch/event/publication, generation별 head와 링크/CAS trigger.
  기존 migration 1~10과 v1 테이블/trigger를 고치지 않는다. 기본/앱 로드에 DDL이 없다.
- annex_generation_history.py: raw를 batch에 중복 저장하지 않고 순서 있는 record 참조로 복원한다.
  읽기 transaction은 caller 소유, 모든 사건의 원천→계산→UNKNOWN 상태→event→publication→prefix를 재생한다.
  외부 pin으로 rewrite/truncation을 검사하며 DB 자기 hash를 외부 신뢰로 승격하지 않는다.
- annex_generation.py: 공개 batch의 정체성 검사는 유지한다. 운영 전체 재생은 검증된 불변 descriptor의 내부 계산기를
  사용하고 전체 재생 전후 코드/세대를 다시 확인한다. 주간 숫자 정책은 현재 운영에서 UNSET이다.
- VerifiedCursor: 최초/재시작에는 전체 replay. 같은 실제 connection의 프로세스 내부 능력만 재사용한다.
  타 connection 쓰기·local 쓰기/rollback(수집 원천 쓰기 포함)·schema/코드 변경·head 이동에는 stale이며 디스크 cursor를 믿지 않는다.
  전체 replay에서 검증한 과거 외부 prefix pin 하나와 최신 receipt만 재사용하며 미확인 pin은 재감사를 요구한다.
  최초 재생은 쓰기 잠금 밖, 기록은 source 재캡처·head CAS·두 번 guard·commit 직전 정체성/시간 검사 후 원자 commit한다.
  같은 raw/의미 재수신은 no-op이고 지속 주수/세션을 증가시키지 않는다.
  commit 뒤 선택적 cursor 갱신 실패를 DB rollback으로 잘못 보고하지 않는다.
- annex_generation_writer.py: 등록 v11·지정 primary writer/정확한 DB·같은 완료 run의 살아 있는 collect lease,
  실제 동결 capsule·최초 replay를 요구한다. lease를 새로 얻거나 migration/수집을 대신 실행하지 않는다.
  완료 ok/partial run의 품질 차단도 이력으로 남길 수 있으나 생산 사용 가능 증거로 바꾸지 않는다.
- annex_generation_runtime.py / runner.py: 외부 manifest+pin으로 지정된 동결 generation만 새 -I -S -B 프로세스에서 재생한다.
  기존 DB mode=ro/query_only, SQL authorizer·쓰기/네트워크 거부·코드/환경/로드 경로 전후 검사를 수행한다.
  현재 checkout의 바뀐 계산기를 사용하지 않으며 부족한 환경/변조/예산 초과는 unavailable이다.
- annex_generation_archive.py: dry-run 기본, 정확한 manifest와 apply 시에만 logs/annex_generation_archives에
  별도 비공개 소스 capsule을 검증 후 원자 보관한다. DB/인증키/개인 JSON은 복사하지 않는다.

read 전체 재생 기본 예산 8초, write 잠금 작업 기본 3초, 격리 runner 호출은 외부 timeout이 함께 제한한다.
DB 저장 상한 100,000은 실제 최대 용량/성능 인증이 아니다. 합성 501건과 제한된 source payload의 검증만 주장한다.
실제 장기 자료 전체 재생의 비용/환경이 부족하면 차단한다. hash-only prefix 생략이나 500→100000 단순 확대로 통과시키지 않는다.
운영 장기 실자료/새 소비자·packet·plan 연결·기록 hook은 다음 검증이며 이 단계의 자동 연결을 주장하지 않는다.

미설정 정책의 실제 동결 제안도 별도 파일로 보존했다(실제 DB generation 생성 없음).
- generation SHA: b9624890de244cf9bdaf8bda3b7dce247c4dc7e57fe2e323cd0ccfd6b517cec4.
- runtime manifest SHA: 45b8aa73f92d5860144757e8fa2a69760c1a237f403e98f6ac06f90a73af3fb3.
- 저장: logs/annex_generation_archives/<runtime SHA>/, 제안 기록 logs/phase126/frozen_generation_proposal.json.
- 기존 v1 외부 sequence 1 pin을 lineage anchor로만 기록했으며 상태 seed로 복사하지 않았다.

## 3. 실제 v10 읽기·메모리 v11 영향 검사

2026-10-04T13:12:21.646434+00:00 (22:12 KST).
공용 DB를 같은 읽기 snapshot에서만 열고 메모리 복제에만 DDL/등록을 적용했다.

- 실제 DB v10은 호환, 선택 v11 pending, required pending/issue 없음.
- 기존 47개 테이블의 내용 hash·schema/trigger와 migration 1~10 모두 보존.
- 메모리 v11에는 빈 agop_* 6테이블, integrity_check OK, pending 없음.
- 중간 DDL 이후 rollback이 기존 내용/schema를 그대로 보존.
- 실제 DB 전후 SHA 동일. 기존 v1 외부 sequence 1 감사 pin
  87d31aee7f84ee5567f7cad154ee85cd0935721ab33253d3c6dcc2c360bf6511 재생 일치.
- 개인 확인 기록: logs/phase126/memory_migration_and_v1_pin.json.

전체 회귀 종료 후 같은 읽기 snapshot에서 기존 47개 테이블의 내용 hash를 다시 대조했고 모두 같았다.
기록: logs/phase126/final_db_preservation.json. 실제 DB는 계속 v10·선택 v11 pending이다.
이 검사는 실제 DB v11 적용이나 실제 새 generation 발행을 뜻하지 않는다.
코드 등록 migration11 checksum: 6bc852e1df24cbbade7e30c542d11832c2aba9e4cfec8d8cdec6afa40bc7397e.

## 4. 검증

전체 Python compile 436개 통과. 최초 집중 검증 27개 통과 후 batch 세대 격리·선택 이관·영구 archive 검사를 추가했다.
최종 전체 비-live 회귀 **2,676 passed / 17 deselected**, 10분 27초. Python 전체 compile **436개** 통과.
예상된 중복 ZIP entry 음성 검사 경고 1건. 새 운영 이력 회귀 32개가 포함된다.
최초 전체 2,674개 통과 후 외부 prefix pin 재사용의 불필요한 차단을 수정하여 최종 전체를 다시 검증했다.
새 generation 분리/UNKNOWN·동일 자료 no-op·불변/replace·외부 pin/절단·schema/코드 변조·source/head 충돌·stale cursor·
restart 전체 감사·짧은 lock의 replay 없음·실제 계약 임시 lease/precommit 만료 rollback·격리된 동결 버전 선택을 검사한다.
501 합성 사건은 논리 replay 8MB 초과/정규화 event 8MB 미만·record 재사용·read 무쓰기/8초 내 완료 검사다.
전체 실제 장기 이력/100,000 성능·패키지 바이너리 무결성·OS 격리 인증은 아니다.

## 5. 실제 적용 전 구체 승인안과 회복

통합 코드 검증/배포 순서는 AGENTS의 worktree commit→master --ff-only→승인 push→Drive apply/check다.
이번에 master/GitHub/Drive/실제 DB/예약을 수정하지 않았다.

D2 후속의 실제 DB v10→11은 위 checksum의 선택 이관만 대상이다.
기존 거래/가격/원가/일지/설정의 내용이나 v1 hash를 수정하지 않고 빈 6테이블과 1개 migration 등록 행을 추가한다.
구체 실행 때 현재 status/plan·write 권한·수집 lease/다음 실행·Drive 상태를 다시 읽고 기존 backup 계약으로 백업한다.
22:25 KST 읽기에서 기존 ChronosFleet_Collect의 마지막 실행은 10/04 15:00:01·결과 0, 다음은 10/05 09:00 KST였다.
예약을 바꾸거나 수집을 실행하지 않았다. 이 당시 결과를 후속 실행 시각의 현재 상태로 재사용하지 않는다.
실패하면 열린 transaction을 rollback한다. 성공 후 기존 47테이블/1~10 등록·무결성·새 빈 테이블을 다시 대조한다.

v11 DB는 구 v10까지 아는 코드와 future-schema 계약이 다르므로 과거 코드만 되돌리는 회복은 하지 않는다.
새 경로와 자동 기록을 꺼도 v11 호환 reader는 유지하고 append-only 이력을 보존한다.
복원 파일 교체·삭제·head 되감기는 별도의 구체 장애 복구 승인 대상이다.
초기 한정 shadow 발행, 그 뒤 자동 새 shadow 지속 기록(D3), 그 뒤 생산 판단 연결(D3)은 각각 별도 범위다.
현재 이력 쓰기 API만 준비했으며 수집/앱 hook·새 shadow·생산·주문은 활성화하지 않았다.

다음 독립 개발은 확보한 연구 가격의 원천 통제/롤링·ablation/체결 지연 검증과
새 generation 이력→판단 packet/plan→새 소비자/읽기 상담의 같은 snapshot 연결이다.
실제 90관측/5독립 episode·해당 252거래일 gate·수용 기준 UNSET을 완료로 바꾸지 않는다.
