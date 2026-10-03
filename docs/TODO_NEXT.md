# 크로노스 — 현재 남은 작업

기준: 2026-10-04, Phase 110~121 승인 배포 완료 / Phase122 후속 설계·원칙 승인 / 공용 DB v10.
Phase119 기능 HEAD `4a514fa`의 master fast-forward·GitHub push·Drive apply/check를 완료했다.
2026-10-03 21:11~21:12 KST 승인 DB 9→10 이관과 초기 품질 차단 shadow 1건의 저장/전체 replay를 확인했다.
기존 41개 테이블 내용/구조·migration 1~9 보존, 백업/운영 integrity OK, 예약 Ready 복구를 확인했다.
기본 자동 shadow는 OFF이며 생산 판단/수량/주문 권한은 변경하지 않았다.
저장된 초기 shadow는 BLOCKED_DATA 진단이다. 현재 원천/참조/비교는 조회 시점의 자료로 다시 확인한다.
현재 기능·운영 상세는 `docs/PHASE119_BOUNDED_SHADOW_ROLLOUT.md`. 이전 Phase 문서는 당시 기록이다.
Phase 120 기능 `33004e3`의 master/GitHub/Drive 승인 배포를 완료했다.
10/04 09:00 자연 수집은 아직 대기이며 09:15 KST 한 번의 읽기 follow-up을 등록했다.
신선도·출처의 일정/관측일 검토 도구는 사용자 승인으로 기능 79f3208/설계 55a4b6c의
master fast-forward·GitHub push·Drive apply/check를 완료했다.
상세 `docs/PHASE121_SOURCE_RELEASE_FRESHNESS_REVIEW.md`.
사용자 결정·자료·실행 승인을 분리한 후속 설계는 `docs/PHASE122_REMAINING_WORK_DECISIONS_AND_DESIGN.md`다.
Phase122는 문서 설계다. D0 배포와 D1 미확정/차단·경보 분리 원칙을 승인받았고,
숫자 유예값은 UNSET이다. 후속 동결 재생·가격 출처 읽기 감사의 첫 묶음은
Phase123에서 개발·검증 완료했으며 새 코드 배포는 대기다.
상세 `docs/PHASE120_SHADOW_QUALITY_COMPARISON_BINDING.md`.
Phase 109 인수인계 재작성의 기존 완료·미검증 경계는 유지한다.
전체 지도: `chronos_handover_v2026.08.02.md`.
새 채팅 시작문: `docs/START_NEW_CHAT.md`.
전략 정본: `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`.

완료 이력을 다시 작업 목록으로 만들지 않는다. 과거 TODO 전체는 Git `fa36495`에 보존한다.
이 파일은 실행 승인이 아니다. 최신 DecisionPacket으로 현재 필요성을 확인하며,
문서에 복사된 과거 수치로 주문하지 않는다.

## 1. 현재 구현 완료 범위

- Phase 110: 한 DB 읽기 시점의 검토 자료 묶음/ZIP·공통 주제 사전·ETF 전용 읽기 경로.
  상세 `docs/PHASE110_REVIEW_BUNDLE_AND_ETF_READERS.md`. 임시 자료 검증 범위이며 운영 export/실제 ETF QA는 별도.
  `57f0b9d` master fast-forward·GitHub push·Drive 미러 apply/check 완료. 상담 AGENTS 백업·갱신 완료.
  실행 중 MCP의 새 코드 로드는 재연결 후 적용되며 실제 ETF QA·운영 export를 인증하지 않는다.
- Phase 111: 변경 불가 판단 원문, 실제 자산 거래의 연결/해제 이력, 과정·결과 독립 평가,
  구조화 입력, 같은 snapshot의 검토 ZIP, 기존 MCP query/read의 DECISION_EVENT 확장.
  상세 `docs/PHASE111_DECISION_EVENT_JOURNAL.md`. 버전 8은 선택 이관으로 버전 7의 기존 운영을 유지한다.
  `df05223` master fast-forward·GitHub push·Drive apply/check·상담 지침 백업/갱신 완료.
  사용자 별도 승인으로 운영 DB 7→8 적용 완료. 백업과 기존 37개 테이블 내용 대조 통과,
  이관 직후 새 판단 기록은 0개였으며 예약 수집 Ready로 복구했다. 실제 사용자 기록·운영 export·
  상담 재접속 시험은 별개다. 기존 기록 자동 백필은 하지 않는다.
- Phase 112: 다섯 축·원천/vintage·Consumer Watch/금리 자료 관찰·사용자 기회/배치 평가,
  제공 일정의 동일 자본/입금/비용 오프라인 비교·해시 ZIP·확인형 화면/CLI 개발.
  `4c87758` master fast-forward·GitHub push·Drive apply/check 완료. 상담 지침 백업/갱신 완료.
  상세 `docs/PHASE112_OPPORTUNITY_RESEARCH.md`. DB 8/8·pending/issue 없음을 읽기 전용 확인했다.
  정식 v2 전체 통제군·기여도·원천 실제 수집·OOS 에피소드·자동 packet/plan 바인딩은 후속이다.
  과거 자료를 현재 신호로 바꾸거나 연구 결과로 생산 임계값을 정하지 않는다.

- 생산 판단 `adaptive_growth_v2`, `M1_POLICY_TRANSITION_LIVE`, 사용자 승인형 수동 운용·자동 주문 OFF.
- CASH 원장 USD를 실제 사용 가능 USD/포트폴리오 현금으로 단일화, 거래 저장 후 공통 파생 갱신.
- 본체 AI 메뉴/AI 회고 생성 제거, 활성 9개 메뉴. 세금·비AI 계산기·기존 자료 유지.
- 별도 어드바이저 읽기 전용 MCP 14개. 저장 투자환경·거래·정책·선별 일지/기업/시장 원문 연결.
- 기본 주간/월간/분기 1·1·1 발췌, 새 월·자료 수정 재탐색, 일반 상담 요약·본문 전송 생략·재수신.
- 모델은 클라이언트 선택. 상담 MCP가 DB를 수정하거나 자동 주문하지 않음.
- 신규 기업 파일 연결 검증, WMT 분류 확정. 과거 해시 경고/세금 원가 미확정은 별도 보존.
- 최종 상담의 세션 유지/본문 재수신 보고 검토와 합성 실제 만료/변경 복구 시험은 종결.
- 개인 주 PC 이전 설치기·공통 PC 설정·명시 예약 등록·상담 폴더 생성 구현.
- 새 창용 인수인계·참조 지도·짧은 시작문 전면 정리. 배포 여부는 실제 sync 검사로 확인.

완료한 상담 시험을 새 창마다 다시 요구하지 않는다.
새 결함·연결 변경·사용자 요청이 있을 때만 범위를 정해 재검증한다.
추가 모델/실자료 시험은 외부로 보내는 범위·횟수 승인을 먼저 받는다.
유료 API는 별도 과금 동의가 있을 때만 호출하며 silent fallback 금지.
옛 “Codex 비대화형 세션에 전송” 경로는 진단/역사 범위이며 기본 운영 TODO가 아니다.

## 1.1 Phase 113 승인 배포와 적용 경계

당시 DB snapshot의 입력·v2 계산·packet/plan ID/SHA 보관, 저장 입력의 canonical 계획 해시 재현,
고정 비공개 연구 ZIP 보관/기존 MCP query/read 연결을 개발·승인 배포했다.
상세 `docs/PHASE113_DECISION_EVIDENCE_AND_ARTIFACTS.md`.
기능 커밋 `adc89f6`을 master fast-forward·GitHub push·Drive apply/check로 반영했다.
실제 상담 AGENTS는 이전 정본의 내용·줄바꿈 차이를 대조한 뒤 백업·원자 교체했으며 새 정본과 일치한다.

2026-10-01 22:17~22:19 KST에 승인 DB 8→9 이관을 완료했다. 지정 기록자·앱/수집 중지 경계·
lease/sidecar 없음 확인 후 예약 수집을 일시 비활성화하고 명시 migration의 자동 백업을 사용했다.
백업 `G:\내 드라이브\chronos-fleet-db\backups\chronos_20261001_221729.db`는 이관 전 DB와 대조했다.
기존 40개 테이블의 내용·기존 schema/sequence·migration 1~8 행이 보존됐고 백업/운영 integrity는 OK다.
DB 9/9·pending/issue 없음, 근거 기능 capability=true, 검증 시 새 근거 행 0개를 확인했다.
예약 수집은 원래 Enabled=true/Ready로 복구했다. 사용자 판단이나 가짜 근거를 생성하지 않았다.

실제 공용 DB의 읽기 전용 REVIEW 캡처·메모리 재계산 MATCH는 개발 단계에서 확인한 범위다.
새 앱/상담 연결의 코드 로드, 사용자 실제 판단 저장, 수량 계획·운영 ZIP/ETF 읽기 확인은 별개다.
단일 보관 입력의 계획 재현을 장기 v2 전체 통제군으로 부르지 않는다.

## 1.1.1 Phase 114 기간별 재현 기반 — 승인 배포 완료

동결 feature/가격의 시각·vintage·엔진 hash 계약, 같은 v2 정본의 상태/적립 복원/고정 탄약
검토 계산, 다음 세션 limit·정수수량·수수료·현금/보유·기어의 hash-linked 연구 원장을 구현했다.
CLI는 기본 dry-run이며 명시 보관/재계산 검증만 지원한다. 운영 DB·앱 메뉴·상담 지침은 변경하지 않는다.
상세 `docs/PHASE114_V2_PATH_REPLAY_FOUNDATION.md`.

원천 신호/지속일/hysteresis·전체 전술 재계산, cycle 만료/재시작·SGOV/방어 매도/결제 재원,
Hard Cap/M1/FIFO·분할/분배금·환전/세금과 동일 조건 벤치마크 비교는 아직 남는다.
제공 feature의 기간별 재현을 v2 전체 통제군·실제 계좌/세금 성과·공개 시각 인증으로 부르지 않는다.
원천 신호·이력 상태의 연구 계산 확장은 Phase 115에서 개발했다. 배포 여부와 전체 범위는 다음 절을 따른다.

## 1.1.2 Phase 115 원천·지속 조건 재현 — 승인 배포 완료

제공 원천의 시점/vintage·주/거래일 연속성·UNKNOWN latch·상태 이력과
운영 kernel/방법론 해제 기준 차이를 재계산한다. Phase 114에는 핵심 6개 신호를 연결하되
기존 제공 데이터 차단은 보존하고 다른 전술은 제공 입력으로 표시한다.
상세 docs/PHASE115_V2_SIGNAL_HISTORY_AUDIT.md. DB v9·생산 의미·앱/상담 지침은 변경하지 않았다.
CLI dry-run/명시 보관/재계산은 임시/합성 검사 범위이며 새 계약을 MCP/ZIP에 자동 노출하지 않는다.

새 발견: 일부 Layer 0/1 해제 latch와 SMA120 5/10일 지속 조건을 실제 운영이 소비하지 않는다.
운영/방법론 정합과 초기화·저장·읽기 경계 설계는 Phase 116에서 개발했다.
읽기 원천 adapter·임시 저장소 구현/검증은 Phase 117에서 완료했다. 운영 기록자/생산 연결은 후속이다.
현재 연구에서 두 경로의 차이를 보여주며 운영 판단을 자동 변경하지 않는다.
그 이후 전체 전술/탄약 cycle·매도/결제·Hard Cap/M1/FIFO·기업행사·환전/세금·벤치마크로 확장한다.
실제 source/vintage 선택·수집·원가 근거·실자료 OOS는 사용자 자료/승인이 필요한 범위다.
Phase 115 개발/배포로 UNSET 기준·FULLY_LIVE·자동 주문을 바꾸거나 전체 v2 통제군을 인증하지 않는다.

## 1.1.3 Phase 116 상태 정합 설계·계산 계약 — 승인 배포 완료

공통 신호 코드/발동·해제 산술/상태 전이를 Phase 115에 연결하고, 마지막 확정 상태와
현재 자료 품질을 분리한 checkpoint prototype을 구현했다. UNKNOWN 초기화·중복/역순·
규칙 변경·원천 확보 시각·이력 위조 재계산을 검증한다. 운영에는 새 latch를 활성화하지 않았다.
보조 과거 조회의 오늘 로그 누락 fallback은 DB-only·save=False와 KST 기준으로 수정했다.
상세 docs/PHASE116_ANNEX_STATE_ALIGNMENT_DESIGN.md.

원천 record/batch/checkpoint append-only·head 조건부 갱신·core/최종 regime 권위 분리,
읽기 무쓰기·seed/품질/rollout 설계를 완료했다. 임시 구현과 연구 참조 연결은 Phase 117에서 진행했다.
운영 DB schema/명시 기록자 코드는 Phase 118에서 개발했다. 생산 상태 연결은 미구현이다.
Phase 116 당시 잠정 선택 migration 10은 미등록이었으며 이후 코드 등록은 Phase 118을 따른다. 공표/vintage 부재를 추정 생성하지 않는다.

위 개발 묶음은 Phase 117의 읽기 adapter·임시 불변 원장·연구 참조 결속으로 구현했다.
실제 수집/공용 DB 이관·seed·생산 모드 전환은 해당 구현과 초기화 근거를 검토한 뒤
필요한 승인 범위로 진행한다. 실제 장기 표본/OOS는 별도 자료다.

## 1.1.4 Phase 117 원천·임시 원장·판단 참조 연결 — 승인 배포 완료

기존 운영 DB의 지표/meta·가격·최신 수집 원장을 한 snapshot에서 읽고 관측별 측정/품질을
계산한다. 실제 read-only 연결 확인에서 관측/meta/가격 날짜 결손과 naive 수집 시각을 드러냈다.
NFCI/Indeed 신선도 기준은 기본 미확정/차단이다. 앞으로의 수집 시각만 aware로 변경했고
음수 Sahm의 정상 해제 근거를 허용했다. 과거 DB 행을 수정하거나 새 수집을 실행하지 않았다.

불변 source/batch/checkpoint·CAS head와 전체 이력 재계산, 동일 후보 무증가·역순/규칙/자료
변경 거절·원자 rollback을 임시 DB에서 구현했다. DDL/기록은 OS temp/메모리에만 허용하며
Phase 117 당시 잠정 migration 10은 미등록이었다. Phase 118의 별도 정규화 schema 등록도 기존 1~9 계약을 보존한다.

같은 checkpoint/rules/batch/source/producer 참조를 canonical plan/packet과 사용자 확인형
근거에 연결한다. 연구 provenance이며 생산 상태/수량/gate나 권한을 변경하지 않는다.
상세 docs/PHASE117_OPERATIONAL_SOURCE_AND_SHADOW_JOURNAL.md.
전체 compile 379개·비-live 2,384 passed / 17 deselected·새 연결 검사 99개를 통과했다.

**장기 이력 검증/용량·신뢰 anchor와 운영 선택 migration/지정 기록자·lease API**는 Phase 118에서 개발했다.
완료 run/같은 lease의 명시 hook과 초기 차단 진단 발행은 Phase 119에서 완료했다.
다음 구현은 원천 품질 확인·현재 생산 차이 비교·v10 장기 참조/compact evidence → 최종 regime 연결이다.
NFCI/Indeed 신선도 기준·원천 공백 처리·seed 근거 결정이 필요하다. 코드 배포/공용 DB 확장,
실제 수집/shadow 생성·지속/해제 생산 적용은 필요한 승인 범위를 구분한다.

## 1.1.5 Phase 118 장기 shadow 이력·검증 anchor·명시 기록자 — 승인 배포 완료

정규화 원천 record/참조 batch·publication/CAS head·전체 replay·외부 감사 pin·같은 연결의
VerifiedCursor와 선택 migration 10/명시 기록자 API를 구현했다. 합성 501 사건/8MB 초과
replay와 migration 1~9 checksum 보존을 검사했다. 최대 100,000개 실측 성능/OOS 인증은 아니다.
전체 compile 384개·비-live 2,436 passed / 17 deselected·집중 검사 52개는 당시 검증 기록이다.
상세 `docs/PHASE118_LONG_SHADOW_HISTORY_AND_WRITER.md`.
사전 실제 복제 검토의 시간 순서 결함/적용 보류는 `docs/PHASE118_APPLICATION_READINESS_REVIEW.md`에
보존했다. 해당 결함과 운영 연결은 Phase 119에서 수정/검증하고 실제 v10 확장·초기 진단을 완료했다.
이 문서의 옛 미배포/v9/보류를 현재 상태로 취급하지 않는다.

## 1.1.6 Phase 119 결함 수정·운영 연결·좁은 shadow — 승인 적용 완료

시도 시작→lease 획득→완료 순서를 수정하고, 완료 log 이후 같은 lease의 선택 hook·감사 밖의
짧은 쓰기/시한/독립 실패를 구현했다. 전체 compile 387개·비-live 2,458 passed/17 deselected,
관련 검사 74개를 통과했다. 코드 `4a514fa`를 배포한 뒤 실제 v9→10 이관과 초기 차단 진단 1건을 적용했다.
기존 41개 내용/schema·이관 1~9 보존, 전체 replay/외부 pin 대조·integrity OK, lease 0·예약 Ready다.
원천 2,884 record, batch/checkpoint/publication/head 각 1행이다. 자동 기록 OFF·생산/주문 미연결이다.
상세 백업/감사 hash/승인 적용 기록: `docs/PHASE119_BOUNDED_SHADOW_ROLLOUT.md`.

**후속 개발**의 현재 생산 읽기 비교·v10 장기 참조/compact evidence/packet·plan 연결은 Phase 120에서
구현했다. 실제 23:23 KST 읽기는 기존 차단 shadow와 생산 Green을 비교 불가로 분리하고 DB를 보존했다.
남은 범위는 다음 자연 예약 run의 aware/lineage 확인·NFCI/Indeed 신선도 결정·
원천/가격 근거 보완·새 producer 전환 설계다. Indeed 금요일 투영은 연구 후보이며 v1에 채택하지 않았다.
초기 1건은 BLOCKED_DATA 진단이며 유효 seed/실제 OOS 인증이 아니다. 자동 지속 기록 선택,
최종 latch/regime 생산 연결과 활성화는 후속 검증/승인 범위다. 새 수집·외부 AI·주문을 실행하지 않았다.


## 1.1.7 Phase 120 원천 품질·생산 비교·장기 판단 참조 — 승인 배포 완료

같은 snapshot의 읽기 진단/생산 비교와 장기 replay의 compact v2 참조를 구현했다.
정확한 Indeed 금요일 53표본은 연구 후보로만 분리하고 UNSET/기존 v1 producer를 보존한다.
전체 compile 394개·비-live 2,503 passed / 17 deselected·focused 79개 통과다.
생산/수량/주문·실제 DB·예약은 변경하지 않았다. 실제 v10 읽기·기존 외부 pin·DB 전후 hash 일치다.
검증 결과/한계/필요한 운영 결정은 `docs/PHASE120_SHADOW_QUALITY_COMPARISON_BINDING.md`를 따른다.
새 앱/MCP 코드 로드·후속 자연 run·건강한 shadow/seed·생산 정합은 아직 인증하지 않았다.

## 1.1.8 Phase 121 발표 일정·원천 출처 검토 — 승인 배포 완료

명시 선택한 공개 일정/페이지 사실과 같은 readonly DB snapshot의 관측일을 대조하는 별도 CLI를 구현했다.
NFCI의 Eastern DST·휴일·달력 누락/만료와 오래된 페이지를 구분하고, Indeed의 일별 관측/주간 갱신을 분리한다.
01:31 KST 실제 읽기에서 확인한 관측일은 검토한 페이지 날짜와 일치했고 DB hash는 보존됐다.
날짜 일치는 원천 값·현재 upstream·과거 공표·실제 run 전체 결속 인증이 아니다.
기존 v1 producer와 DATA_QUALITY는 보존했고 신선도 정책은 UNSET·생산 연결은 OFF다.
전체 compile 397개·비-live 2,528 passed / 17 deselected·신규 25개를 통과했다.
79f3208 기능과 55a4b6c 설계의 master fast-forward·GitHub push·Drive apply/check 완료다.
자연 run 확인·운영 유예값·가격 원본 근거/producer 전환·실제 seed/OOS가 남는다.
상세 `docs/PHASE121_SOURCE_RELEASE_FRESHNESS_REVIEW.md`.

## 1.1.9 Phase 123 v1 동결 재생·가격 출처 감사 — 개발·검증 완료, 배포 대기

별도 codex/annex-versioned-audit의 첫 묶음이다. 상세 docs/PHASE123_FROZEN_RUNTIME_REPLAY_AND_PRICE_PROVENANCE.md.
기존 v1/정책을 보존하면서 54개 로컬 의존 파일과 런타임 버전을 동결한 별도 읽기 runner,
전체 이력 감사/외부 pin 및 현재 QQQ 날짜·세션 공백/명시 파일 hash 목록을 구현했다.
03:02 KST 실제 v1 sequence 1 전체 재생·Phase119 외부 pin 일치와 실제 DB 전후 hash 동일을 확인했다.
그 이력은 과거 BLOCKED_DATA이며 현재 생산 health가 아니다.
shadow adapter 선택 범위의 price_asof 미확정 75행·날짜는 있으나 원본 lineage 미검증 101행,
2025-10-02~2026-10-02 예상 구간의 저장 날짜 없는 183세션을 확인했다. 원문 정정/백필은 하지 않았다.
전체 compile 404개·비-live 2,553 passed/17 deselected·신규 focused 25 passed다.
별도 generation 임시 원장/UNKNOWN 초기화·주간 원천 adapter·영구 runtime 보관/실제 앱 로드는 아직 남는다.
새 DB/수집/유예값/자동 shadow/생산 연결은 적용하지 않았다.

## 1.2 이 창에서 이어갈 수 있는 작업 묶음

다음 표는 Phase 121 승인 배포 이후 실제 미구현/미검증 범위다. 완료한 배포·DB 이관·기존 상담 최종 확인은 재작업하지 않는다.
개발은 별도 codex/* worktree·임시 DB/합성 자료에서 구현하고 비-live 검사로 검증할 수 있다.
표의 개발 가능 범위는 다음 작업 선택을 위한 정리이며 새 기능의 구현·배포 승인을 대신하지 않는다.

| 순서 | 작업 묶음 | 이 창에서 구현·검증할 범위 | 실제 완성에 필요한 자료·결정 |
|---|---|---|---|
| 우선 | shadow 품질·차이·장기 참조 | Phase 120 배포 이후 자연 run 시각/lineage 확인·공식 일정/확인한 관측일 검토·새 producer 전환 설계 | 주간 신선도 정책·원천 근거/공백 처리 결정. 자동 지속 기록·생산 latch 활성화는 별도 범위 |
| 1 | 현재 v2 전체 기간 재현·통제군 | 동결 입력/시점 계약 → 레짐·기어·승인 탄약 cycle·현금/매매 계획의 순차 재현 → 동일 자본·입금·가격·비용의 비교. 자본 보존·미래 자료 차단·정본 계획 대조를 임시 자료로 검증 | 당시 가격·원천 vintage·기준 자본/입금·명시 연구 집행 가정과 자료 선택. 제공 일정/legacy shadow를 완전한 v2로 부르지 않음 |
| 2 | 연구 기준·검증 도구 | 구조화 사전등록, 축 독립성·지속기간·반증·과잉 방어/재진입 에피소드, 롤링/OOS·비용/환전/세금 민감도 계산과 실패 구간 보고. 미확정 기준은 미확정으로 표시 | 사용자 연구 정의·수용 기준 결정, 실제 90관측·5독립 에피소드 등 정본 증거. 합성 검사로 실제 표본/OOS를 인증하지 않음 |
| 3 | 공식 연구 원천 연결 | ACM/Consumer Watch 등 원천별 adapter·관측/공표/확보/vintage·수정/누락 계약과 fixture 검사. 이미 허용된 원천의 코드·오프라인 parser 검토 | 실제 원천/접근 권한·자료 선택. 새 수집 실행은 별도 승인, 유료/라이선스 원천은 접근·과금 동의 |
| 4 | 짝매매·FIFO 세금 근거 확장 | 현재 당시 근거에 빠진 paired/FIFO 입력·계획 연결과 동일 입력 재현, 원가/수수료 품질 차단 및 읽기/ZIP/UI 검사 | 실제 사용자 사례·확인된 원가 증빙. 증빙 부족분을 추정 저장하거나 세금 완전 인증하지 않음 |
| 병행 | 새 기능의 좁은 실사용 확인 | 사용자가 선택한 ETF·검토/연구 ZIP의 읽기·해시/시점 대조, 새 앱/상담 연결에서 새 자료 경로 확인 | 실제 판단 저장에는 사용자 내용·확인이 필요. ZIP 보관은 사용자 선택/확인, 외부 AI 시험은 전송 범위·횟수 승인. 기존 종결 시험 반복 없음 |

입력·연구 원장 기반과 원천 감사·상태 계약·임시 저장 연결은 Phase 114~117 승인 배포 범위다.
장기 이력/운영 기록자는 Phase 118~119 승인 배포·실제 초기 진단 적용 범위다. Phase 120의 품질 진단·생산 읽기 비교·장기 참조 개발 이후에는 **자연 run 확인·정책/원천 근거 결정**이 우선이다. 전체 v2 비교는 여러 단계로 나누고,
공식 원천/vintage가 없는 구간은 미검증으로 남긴다. 2번은 계산 도구와 기준 확정을 분리하고,
3번은 연결 코드와 실제 수집을 분리해 개발할 수 있다. 실사용 확인은 선택 자료가 준비되는 만큼 병행한다.

코어 교체 평가기·채권 방어 OOS는 §5의 별도 연구 과제다. 원가 증빙은 §3,
실제 PC 이전은 §2의 조건이 생겼을 때만 진행한다. 자료량·장기 관측은 구현으로 대체할 수 없다.
현재 v2 전체 replay·실자료 OOS·원천 진위·인과 기여도는 아직 인증하지 않았다.
생산 임계값·UNSET 수용 기준·FULLY_LIVE 승격·자동 주문은 이번 배포로 변경하지 않았다.

## 1.3 남은 작업의 결정 시점과 구현 설계

상세 `docs/PHASE122_REMAINING_WORK_DECISIONS_AND_DESIGN.md`.
Phase121 코드 배포(D0)는 완료했고 자료 지연 시 미확정/차단·경보를 분리하는 원칙(D1)을 승인받았다.
D1 숫자 유예값은 UNSET이며 현재 생산 정책에 새 값을 적용하지 않았다.
실제 추가 수집/복구/DB 확장(D2), 자동 shadow 기록과 생산 전환(D3)은 범위·근거·검증 결과를 준비한 뒤 결정한다.
연구 자본/기간/집행 가정(D4)과 성과 허용치(D5)는 입력표·실제 비교/OOS 보고 후 확정한다.
역사 원가 증빙(I1)과 새 실사용 사례/ZIP 선택(D6)은 해당 작업 때 필요한 부분만 받는다.

기술 설계 순서는 자연 run/읽기 연결 → v1 버전 보존·임시 generation → 원천/가격 후보·주간 adapter →
한정 shadow/지속 기록 → 같은 snapshot의 생산 전환 검토다.
전체 v2 신호/전술·현금/매도/결제/cycle·회계/FIFO/기업행사·동일 조건 비교/연구 관문은
순수 계산/임시 자료로 나눠 개발하고 원천 없는 실제 기간의 완성 판정은 보류한다.
Phase122 문서 작성으로 신선도/수치 UNSET·생산 권한·DB·예약을 바꾸지 않았다.

## 2. 실제 주 PC를 바꿀 때 필요한 확인

안내: `docs/MAIN_PC_MIGRATION.md`, 검증 범위: `docs/PHASE108_MAIN_PC_INSTALLATION.md`.

1. 기존 PC 수집/앱/예약 중지, 백업, Drive 동기화 완료.
2. 새 PC 본인 로그인, 로컬 자료/키 연결, 설치기 경로/PRIMARY 확인.
3. 상담 프로젝트 신뢰·MCP 연결, 선택한 예약 등록과 첫 실제 수집 결과 확인.
4. 필요하면 Git 제외 과거 가격 캐시 등 개인 부속자료를 별도로 이전.

아직 실제 다른 물리 PC의 로그인·신뢰·실제 예약 첫 수집은 시험하지 않았다.
현재 PC를 다시 설치하거나 다른 PC를 임의 승격할 필요는 없다.
GitHub만 받아서 개인 로그인·키·자료까지 자동 복원된다고 말하지 않는다.

## 3. 사용자 증권사 근거가 필요한 역사 원가

- CRWD: 분할 기준점의 원화 총취득원가.
- TMF: 과거 매도에 대응하는 매수 부족분.
- 기타 오래된 원가 결손은 실제 세금 계산의 품질 표시로 확인한 뒤 필요한 증빙만 요청.

이미 확인한 현재 투자 원금/기존 취득원가 의미를 다시 묻거나 자동 수정하지 않는다.
사용자 확인 이력의 TMF 40.01 USD·CRWD 109.7 USD는 당시 잔여 전체 원금이며 주당 단가가 아니다.
초과매도 승인이나 달러 원가 확인으로 원화 세금 원가가 복구됐다고 표시하지 않는다.
증빙을 받은 뒤에만 입력·migration/대사 범위를 정하고 승인된 원본 변경을 한다.

## 4. 시간이 필요한 전략 증거 — 현재 상담의 장애 아님

정본: `docs/STRATEGY_ACCEPTANCE_CRITERIA_V2.md`.

- 스마트 적립: 252영업일·12가상월 등 정본 관문에 맞는 관측과 비용 포함 성과.
- 그림자·룰: 90관측·독립 에피소드, 룰별 최소 5건 등 실제 순기여.
- 승격: 월말 구조 준비 2회, structure/momentum/execution 준비, 수치 수용 기준과 사용자 승인.
- 현재 수치 기준 `UNSET`을 임의로 보충하지 않는다. M1은 유지하지만 FULLY_LIVE/자동 주문은 열지 않는다.

과거 문서의 관측 수나 경고를 오늘 값으로 복사하지 않는다.
현재 구조 전환·현금/성장 버킷 과제는 최신 패킷과 canonical plan으로 별도 사용자 검토한다.

## 5. 별도 구현·연구 과제

### 코어 교체 평가기

`docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md`의 계약은 있으나 완성된 자동 후보 평가기로 간주하지 않는다.
ARA/월간 건강을 역할 ID로 통합하고, 후보 공식 근거·기준일·SHA·하드 게이트·면제 사유,
126관측/2분기 비교·결정론 점수·사용자 승인형 전환을 별도 설계/구현한다.
과거 fallback 문자열은 승인된 대체재가 아니다.

### 채권 방어 연구

`docs/PHASE61_BOND_STOCK_COMOVEMENT_DESIGN.md`의 연구 그림자는 연결돼 있다.
공식 역사 계산 대조, 비용 포함 walk-forward/OOS, 252거래일·인플레/디플레 에피소드,
세금/회전율/회복기간 비교가 별도 남는다. 새 정책 버전·사용자 승인 없이 생산 목표를 바꾸지 않는다.

## 6. 선택 정비 — 필요성이 생겼을 때만

- 추가 모델/실제 앱 장기 압축·재접속 검증: 모든 환경 인증은 아니지만 기존 상담 완료를 취소하지 않음.
- 실질 GDP 나우캐스트 소비처/장기 원천 적합성: 현재 오류라는 증거 없이 교체·반복 수집하지 않음.
- 구 venv·worktree·호환 provider·역사 화면: 사용처·복구 필요 확인 후 삭제 범위 승인.
- 검증되지 않은 백테스트: 자본 보존·현금·no-lookahead·cycle 검사 전 활성 메뉴 복구 금지.
- 완전한 계좌 성과/세금 인증: 기존 부분 참고 계산의 한계를 별도 프로젝트 범위 없이 확장하지 않음.
- 오래된 기업 파일 연결 경고: 원본 증거가 생기면 조사하되 과거 Frozen의 해시를 소급 교정하지 않음.

## 7. 새 세션의 종료 기준

먼저 최신 상태와 이번 요청을 확인한다.
파악 요청이면 요약·미확인·다음 선택을 보고하고 멈춘다.
수정 요청이면 승인 범위 수정·검증·결과를 보고한다.
배포 승인까지 있을 때만 커밋/fast-forward/push/Drive 동기화를 정식 절차로 완료한다.
완료한 시험을 이유 없이 반복하거나 선택 연구를 필수 복구로 바꾸지 않는다.
