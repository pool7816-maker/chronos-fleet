# Phase 116 — Annex D 상태 정합 설계와 검증된 계산 계약

기준: 2026-10-02 KST. codex/annex-state-contract 개발 묶음.
현재 master/GitHub/Drive 배포는 Phase 114다. Phase 115·116은 개발 브랜치이며 배포 전이다.
이번 범위는 검토 가능한 운영 설계와 순수 계산 계약이다. 새 상태의 생산 적용·DB 확장은 수행하지 않았다.

## 결정한 구조

발동 상태와 현재 자료의 사용 가능 여부를 분리한다.
자료가 끊겨도 마지막 확정 ACTIVE/INACTIVE는 보존한다. 현재 유효 상태는 UNKNOWN으로
표시하고 전체 판정은 BLOCKED_DATA로 닫는다. 새 정상 자료가 들어오면 보존 상태에서
계속 계산하며, 중간 값만으로 이전 발동을 해제하지 않는다.

Annex D 8개 신호의 코드·발동/해제 산술·상태 전이는 analyzers/annex_state.py로 모았다.
Phase 115는 이 공통 evaluate_predicate/reduce_latches를 소비한다.
운영 Layer 0/1의 실제 지속·해제 적용은 연결하지 않았다. 기존 운영 계산 의미는 유지한다.

| 개념 | 계약 |
|---|---|
| 저장 상태 latched | UNKNOWN / ACTIVE / INACTIVE; 마지막 확정 상태 |
| 현재 상태 effective | 자료 VALID이면 latched, MISSING/STALE/GAP/FAILED면 UNKNOWN |
| 초기화 | 모든 신호 UNKNOWN; 발동/해제 증거가 있어야 상태 확정 |
| 지속 기간 | 원천에서 계산한 서로 다른 주/완료 세션의 연속 수. 호출 횟수는 사용하지 않음 |
| 중간 값 | ACTIVE/INACTIVE/UNKNOWN 모두 직전 상태 유지 |
| 가격 위험 | 유효한 QQQ MDD를 기존 level2에 비교. 자료 차단과 구분 |
| 읽기 | 계산 후보 반환만 가능. 상태 저장·DDL·수집·네트워크 없음 |
| 반복 | 같은 시각·같은 입력은 같은 checkpoint 반환 |
| 수정 | 같은 시각의 다른 입력은 충돌. 더 늦은 실제 계산 사건으로만 새 이력 추가 |
| 역순·규칙 변경 | 거절. 기존 상태를 몰래 초기화하거나 과거 checkpoint를 덮어쓰지 않음 |

판정 가능한 8개 신호와 가격 자료가 모두 확보된 뒤 기존 4단계 정본 함수로 매핑한다.
Green의 단일 확인 관찰도 같은 정본으로 계산한다. 미확정/자료 부족은 Green이나 Red로
대체하지 않는다. 측정된 MDD는 price_layer에 남으며 전체 입력의 판정 가능 여부와 별개다.

## 정본 숫자와 비교 방향

방법론 §8.1·config.py·THRESHOLDS.md·METHODOLOGY_DIGEST.md를 대조했다.
숫자는 새로 정하지 않고 config에서 읽는다. ICSA 해제의 비교는 방법론의 엄격한
<240,000 AND +8% 미만을 따른다. config의 옛 주석 일부는 이하(≤)로 쓰여 있으므로
생산 연결 때 주석·설명도 이 계약에 맞춰 정리한다. 이번에는 설정을 수정하지 않았다.

SMA120은 아래 5개 완료 세션 발동·위 10개 완료 세션 해제다. 등호는 아래/위가
아니므로 연속 구간을 끊는다. 현재 collector의 반올림 평균·일일 붕괴 표시와 별도다.
SMA20/60·MDD 창·거품·탄약 cycle 등 다른 규칙의 의미를 이 변경에 섞지 않는다.
새 predicate의 입력은 이미 원천에서 산출한 ma4/저점/YoY/연속 수다. 이 순수 모듈만으로
원천 진위·기간 연속성·공표 시각을 인증하지 않는다. 그 책임은 자료 adapter에 남는다.

## 구현된 API와 증거 범위

- evaluate_predicate: 8개 신호의 구조화 측정값 → 발동/해제 bool.
- reduce_latches: 직전 상태와 predicate → 새 상태. 양쪽 동시 격발·임의 코드·자유문 거절.
- project: 이전 checkpoint와 새 snapshot → 메모리 계산 후보.
- replay_chain: UNKNOWN부터 snapshot을 재계산하여 저장 checkpoint 전부 대조.

snapshot 계약은 chronos.annex_state_inputs.v1이다.
rules_sha256/decision_at/source_sha256/source_available_at/quality/measurements/price_layer가 필요하다.
rules hash는 현재 Layer 0/1·MDD 값과 annex_d_persistence_v1 규칙 버전을 고정한다.
source_available_at은 소비 입력의 최대 확보 시각에 대한 선언이며 판단 시각보다 늦으면 거절한다.
VALID 자료가 있으면 확보 시각을 요구한다. 자료 없음에 임의의 원천 시각을 채우지 않는다.
원천 hash와 확보 시각 선언의 진위는 이 계약이 인증하지 않는다.

checkpoint 계약은 chronos.annex_state_checkpoint.v1이다.
입력 hash·이전 checkpoint hash·sequence·규칙 hash·마지막/현재 상태·품질·전환을 보존한다.
scope=DESIGN_RESEARCH_ONLY, production_connected=false, execution_authority=false다.
자기 hash가 맞는 상태를 신뢰해서는 안 된다. 원천부터 replay_chain으로 대조한 이력이나,
향후 지정 기록자가 발행한 검증된 저장소 checkpoint만 이전 상태의 권위로 사용한다.
현재 replay_chain은 입력 4 MB/최대 500건의 설계 검증 도구다. 운영 장기 원장의
구간 검증·신뢰 anchor·보관 정책은 저장 adapter 구현 때 따로 검증한다.

Phase 115는 공통 산술·단순 상태 전이만 연결했다. source 품질별 project lifecycle·
운영 DB adapter/기록자 연결은 아직 없다. 완전한 운영 상태 재현이나 승격 인증이 아니다.
코드/규칙 hash가 변경된 옛 연구 자료를 자동 재해시하거나 다시 저장하지 않는다.

## 실제 코드 대조에서 확인한 저장·조회 문제

database.save_hysteresis는 UNIQUE(date,indicator)의 UPSERT이며 같은 날 값을 덮어쓴다.
triggered_at을 COALESCE로 보존하지만 입력 hash·규칙 버전·수정 사건·연속 기간의 원천
참조가 없다. Annex D를 기존 VIX 등 legacy 상태 키에 덧붙이는 것으로 정합을 해결하지 않는다.

schema_migrations의 indicator_meta에는 observation_date/retrieved_at/run_id/fetch_status가 있다.
released_at·정식 source vintage는 별도 필드가 없다. market_indicators.date는 저장일이다.
과거 저장일을 관측일로 쓰거나 공표/vintage를 소급 생성하는 adapter는 금지한다.
이번에 읽은 것은 저장 코드·schema 정의이며 실제 운영 DB의 전체 lineage를 검사한 것은 아니다.

get_regime_at은 오늘의 저장 로그가 없을 때 기본 run_regime()을 호출했다.
기본 save=True여서 조회가 쓰기로 이어질 수 있었다. 현재 활성 소비자는 이번 검색에서
확인되지 않았으나, 작업 브랜치에서는 evaluate_regime()의 DB-only·save=False 경로로 수정했다.
오늘의 기준도 공통 kst_today로 통일했다. 저장된 과거 자료는 재계산하지 않고 반환한다.
이 수정은 production 지속·해제 적용과 독립된 조회 안전 보완이며 아직 배포되지 않았다.

## 운영 저장 설계 — 미구현

새 저장소는 별도 namespace로 분리한다. 기존 schema 1~9의 checksum·거래·현금·가격·
기존 hysteresis/regime_log는 보존한다. 후속 선택 migration의 잠정 번호는 10이며
현재 MIGRATIONS에 등록하지 않았다. 앱 로드/MCP/일반 계산에서 테이블을 생성하지 않는다.

| 잠정 테이블 | 저장 내용과 제약 |
|---|---|
| annex_source_record | 소비한 원본 행/기존 meta/가격 기준일·실제 확보 근거·행 hash. content hash 키, 수정/삭제 금지 |
| annex_source_batch | 순서가 고정된 원천 hash 목록·파생 측정값·품질·producer hash. batch hash 키, 원문 재계산 가능 |
| annex_state_checkpoint | 입력/batch/이전 hash·규칙 hash·sequence·cutoff·상태·품질. append only, 같은 규칙/sequence와 사건 중복 거절 |
| annex_state_head | 규칙별 마지막 checkpoint hash/sequence. 이전 head를 비교한 조건부 갱신만 허용 |

불변 record/batch/checkpoint에는 UPDATE/DELETE 거절 trigger를 두고 FK·unique/index를 검증한다.
head만 변경할 수 있다. 허용된 migration/복원 경계를 제외한 기존 이력 수정은 없다.
같은 관측의 재수신은 별도 확보 사실로 보존할 수 있으나 주/거래일 확인 수는 늘리지 않는다.

현재 값을 읽은 한 snapshot에서 원천/품질/batch와 이전 head를 확보하고 순수 후보를 만든다.
지정 기록자가 명시 transaction을 열어 head와 원천 fingerprint가 그대로인지 다시 확인한 뒤
record/batch/checkpoint/head를 원자 발행한다. writer 불일치·head/source drift·중복 사건 충돌은
전체 rollback이다. source가 달라지면 새 snapshot에서 재계산하며 과거 후보를 밀어 넣지 않는다.

core checkpoint 발행은 포트폴리오 성공 여부와 분리한다. source가 유효하면 계좌 파생이
실패해도 관측한 core 이력을 잃지 않는다. source 실패/결손도 품질이 차단된 진단 checkpoint로
남긴다. 전체 regime authority는 그 checkpoint hash를 참조하고, 기존 hysteresis/regime_log
원자 저장 경계에서 head/source 동일성과 나머지 계산 gate를 확인한 뒤 따로 발행한다.
전체 판정 실패가 core 원천 이력을 지우지 않으며, core 성공이 계좌/전술 성공을 대신하지 않는다.

## 기록자·조회·사용자 입력 연결

collect_all의 원천 저장 시도 이후에 지정 기록자/수집 lease 안에서 core 발행 단계를 둔다.
실패한 run의 품질도 참조하며 과거 성공 자료를 새 성공으로 취급하지 않는다.
최신 source와 head가 일치하지 않으면 읽기 결과는 BLOCKED_DATA/상태 반영 대기다.
페이지 rerun·MCP·evaluate_regime은 계산 후보를 보여줄 수 있지만 head를 갱신하지 않는다.

거래/현금/위성 변경의 mutation sync는 이미 발행된 같은 core checkpoint를 참조해 계좌·
정책만 재투영한다. 포트폴리오 revision 변경으로 신용/노동 신호의 지속 기간을 늘리지 않는다.
DecisionPacket·canonical plan·저장 판단 근거는 같은 checkpoint hash/규칙/batch를 결속한다.
조회 도중 head/source/정책이 바뀌면 차단한다. 상담은 읽기만 한다.

연결 수정 대상은 collect_all.py, analyzers/regime.py, database.py/선택 schema 모듈,
policy_adapter 및 계좌 정책 투영, decision_snapshot/decision_evidence, packet/plan reader다.
consumer 전체 목록은 실제 adapter 구현 때 호출 그래프/변이 검사로 확정한다.
현재 해당 운영/상담 연결을 모두 검증했다고 주장하지 않는다.

## 초기화와 rollout

1. current 운영과 독립된 shadow adapter에서 확보된 원천·실제 관측일·완료 세션을 동결한다.
2. 처음은 UNKNOWN이며 현재 발동/해제 증거 또는 검증 가능한 이력으로만 초기화한다.
   옛 VIX 상태·과거 Green·저장된 layer 점수·문서의 옛 승인을 seed로 쓰지 않는다.
3. 과거 자료로 초기화할 경우 RETROSPECTIVE_INITIALIZATION을 명시하고 원천/수정/
   누락 한계를 보존한다. 이를 당시 실제 운영 판단·공개 vintage 인증으로 부르지 않는다.
4. 초기 상태 미확정·자료 공백이면 persistent 모드 전환을 보류한다. 전부 INACTIVE로
   채우는 수동 shortcut은 기본 설계에 없다.
5. 운영 원천의 '확보되어 알고 있는 값' 보관은 OPERATIONAL_KNOWN_AT이다.
   원래 공표 시각/vintage가 없으면 NULL로 남긴다. 정식 historical release/vintage/OOS와 분리한다.
6. 실제 schema status/backup/기존 내용 대조와 명시 migration 적용 후 checkpoint 발행을
   좁게 확인한다. 코드 배포·DB 확장·지속/해제 생산 적용은 승인 범위를 구분한다.
7. shadow 비교에서 seed/결손·역순·동일 주 재수신·수정·동시성·조회 무쓰기와 packet/plan
   연결을 확인한 다음 persistent Annex 모드를 생산에 연결한다. 자동 주문 OFF는 유지한다.

새 mode/설정은 아직 추가하지 않았다. 생산 활성화는 기존 목표·밴드 숫자 변경과 별개지만
상태 체류·Green/Red·기어·자금 배분에 실제 영향을 주므로 그 영향까지 검토한 뒤 승인받는다.
실제 shadow 비교 기간이나 수용 수치를 이번 문서에서 임의 확정하지 않는다.
FULLY_LIVE·UNSET 연구 기준·탄약 cycle 재승인·본체 주문·외부 AI/수집 승인을 만들지 않는다.

## 검증과 다음 구현 묶음

새 상태/조회 검사 103개: 임계 경계값·20개 상태/가격 조합의 정본 일치·자료 품질별
마지막 상태 보존·미초기화·100회 재계산·중복/역순·원천 확보 시각·규칙 변경·위조 이력·
fresh process의 DB/네트워크/쓰기 차단과 오늘/과거 조회 무쓰기를 확인했다.
기존 Phase 115 원천 검사 47개도 통과했다. 최종 전체 Python compile 374개와
`pytest -m "not live_api" -q` 2,285 passed / 17 deselected를 확인했다(178.16초).
2026-10-02 실제 공용 DB의 읽기 전용 schema status는 현재/예상 v9/9,
pending/issue 없음이었다. 실제 원천 이력·품질 전체를 검증한 결과는 아니다.

다음 구현은 **읽기 전용 운영 원천 adapter/품질 투영 → 임시 DB에서 선택 schema/불변 저장/CAS →
packet/plan/evidence의 checkpoint 연결**이다. 먼저 source/meta 누락을 명시하는 adapter부터
개발한다. 실제 DB 이관·shadow 자료 생성·원천 수집·생산 모드 전환은 해당 결과를 검토한 후
필요한 범위의 승인을 적용한다. 이미 끝난 상담 시험을 반복하지 않는다.
