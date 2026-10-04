# Phase128 — 방법론 현황 정비·새 창 인수인계

2026-10-05, 사용자 요청: 방법론 파일과 인수인계를 업데이트하고 새 창 시스템 부팅문을 만든다.
기준 배포는 Phase125~127 기능 d99f326 및 결과53380d4, 실제 공용 DB v11이다.
이번 작업은 문서 현황/역할/미검증 범위와 문서 참조의 정합 갱신이다.
전략·전술 수치, policy_version/revision, 단계, 신선도/acceptance, 주문 권한을 변경하지 않는다.
DB migration/원본 정정·수집·외부 AI/유료 API·새 shadow 발행/자동화·생산 활성화는 실행하지 않는다.

## 1. 갱신 내용

- 방법론 기준을 2026-10-05로 정리하고 본체 AI/ASK 활성 화면으로 읽히던 구문을 현재 별도 읽기 상담으로 정정했다.
- §8.1 정본 지속/해제 조건과 현재 생산 kernel/새 latch 미활성을 구분했다.
- §14.3 제공 입력/500프레임·롤링/묶음 제외/집행 민감도·승인 QQQ 소급 연구·ZIP의 증거 한계를 추가했다.
- §15.2 판단 원문/체결/과정·결과 평가, 같은 snapshot 참조와 과거 근거/동결 환경 보존을 정리했다.
- §16 현황 문서 정비와 전략 수치 개정의 변경 계약을 구분했다.
- §22~23 구현·실자료·새 이력/활성화 경계, 신선도/vintage·실제 기록 lease·남은 자료/결정을 명시했다.
- 다이제스트와 인수인계·TODO·실사용 안내·START_NEW_CHAT의 현재 범위를 함께 정리했다.
- CRWD/TMF와 기존 상담 종결 시험을 다시 요구하지 않는다.

## 2. 문서 참조와 동결 코드

이전 방법론 UTF-8/LF SHA256: 8F231BF356E47B54DD3E275A95F6AB8FBB95005D902457B85E93EA256E034A8D.
새 방법론 UTF-8/LF SHA256: 76C58C758AB5428744C58BB0A3F1141D8730D1E7731D29F8CCFFA8BF6E9A9A45.
config.py는 ADAPTIVE_GROWTH_POLICY.source_sha256 한 값만 갱신했다.
변경값을 원래 해시로 돌린 AST가 이전 config와 동일함을 확인한다. 정책 숫자/의미는 보존한다.
THRESHOLDS.md는 gen_threshold_table.py로 다시 생성하고 위 해시 외의 변경이 없음을 대조한다.

문서/코드 hash 갱신은 새 세션·근거·런타임 식별에 영향을 준다. 기존 저장 자료/ZIP이
현재 코드로 재생 거절되면 원본을 보존하고 해당 동결 환경 또는 새 판단 세션으로 검토한다.
과거 source/engine hash를 새 값으로 덮어써 현재 MATCH로 만들지 않는다.

기존 Phase127 runtime 20a217252e446cabab8a6adb49fd7034843f23c7728b4a90e28a67a35d1f6d2d 보존.
새 제안 generation: 0873dd4def46b00e7162b96cf20560d8aad9a171a9a210b537f2434fad1cc658.
새 제안 runtime: 690dbeea9dec5f94096f62d30ee6cb3ccb7a246475b05aab3b7b13cd719ce41d, 68파일.
로컬 logs/annex_generation_archives의 content-addressed 별도 보관이다.
limits={} UNSET·UNKNOWN 초기화·v1 외부 pin은 계보 anchor이며 실제 state seed가 아니다.
DB에 새 세대를 등록하거나 발행하지 않았다. 기존 v1 producer/rules와 외부 pin 재생을 읽기로 대조한다.

## 3. 새 창 부팅과 남은 범위

복사할 원문은 docs/START_NEW_CHAT.md의 구분선 아래다.
AGENTS→CLAUDE→최신 인수인계→TODO→방법론→실사용/이 문서 순으로 읽는다.
처음에는 읽기 파악만 하며 실제 경로·브랜치/수정 파일·sync 결과와 필요할 때 기존 DB snapshot을 확인한다.
최신 값과 과거 확인 시각을 분리하고 참조만 보인 항목·권한 때문에 읽지 못한 항목을 그대로 보고한다.

남은 것은 한정 새 세대 기록 invocation/run/lease, 원천 신선도 수치 정책,
과거 원본/vintage와 공통 실 ETF·긴 일별/OOS/실제 관측, 사용자 실제 새 판단/선택 ZIP이다.
새 기록/자동화·생산 전환·추가 원천 확보·숫자 수용은 이번 문서 정비로 자동 승인되지 않는다.

## 4. 검증·정본 배포 경계

codex/system-readiness worktree에서 수정하며 Python 전체 compile과 비-live 전체 pytest 후 커밋한다.
방법론·해시·임계표 정합, config 한 값 외 의미 보존, DB 파일/행수 보존과 v1 pin을 대조한다.
실제 새 사용자의 판단/새 shadow를 생성하거나 외부 상담 시험을 반복하지 않는다.

최초 방법론/부팅문 요청은 로컬 문서 갱신이었고 aeb9f1b를 로컬 master에 반영했다.
2026-10-05 사용자가 “푸시하고 그 외 다른 것도 원격 동기화 안된게 있다면 동기화해”라고
명시 승인했다. 기존 GitHub/Drive53380d4와의 차이는 이 후속 승인에 따라 반영할 범위이며 승인 대기가 아니다.
격리 worktree 검증·커밋→master ff-only→GitHub push 성공→handover_sync --apply→--check로 종결한다.
최종 일치 여부는 실제 GitHub SHA와 지정 Drive 미러 해시를 조회한 검사 결과로 확인한다.
추가 점검에서 어드바이저 README의 옛 Phase107 문구가 남아 정본으로 갱신한다.
AGENTS와 MCP 설정은 정본과 일치하므로 연결/권한을 바꾸거나 외부 상담 시험을 반복하지 않는다.
현재 master에 포함된 작업 브랜치는 master push로 배포된다. pre-github-sync-20260728은
7월의 별도 보관 이력이며 이번 운영 배포에 합치거나 원격에 새로 공개하지 않는다.
Drive 미러를 로컬로 역복사하지 않는다. 정본 순서와 단일 기록자·DB 안전 계약은 그대로다.
비공개 승인 QQQ·기존/새 capsule·백업은 Git 제외이며 GitHub만으로 복원되지 않는다.


## 5. 최종 검증 결과

전체 Python compile441파일, 전체 pytest -m "not live_api" 2,694 passed / 17 deselected, 677.64초(11분17초).
위조 ZIP의 중복 input.json 거절 검사에서 예상 경고1개가 발생했다. 추가 실제 외부 API/상담 시험은 하지 않았다.
config AST는 source_sha256를 원래 값으로 되돌렸을 때 이전 코드와 동일했고 임계표 변경도 이 해시1개뿐이다.
방법론 source/hash·다이제스트·현재 권한·인계/부팅 계약 등 기존 소비자 검사를 포함한다.

2026-10-05 05:49 KST의 실제 v11 mode=ro/query_only·같은 BEGIN 읽기에서 v1 producer/rules 동일,
외부 sequence1 pin 87d31aee… 전체 재생, 새 방법론 입력의 M1 packet/plan 참조 동일·동결 재계산 MATCH를 확인했다.
DB 파일 SHA 118907e7cbabc8c326fae04cbd211428ed8349d38c63c3d5a65a60e3b71b2a8e와 이력/판단 행수는 전후 동일.
전체 pytest 종료 뒤에도 실제 DB 파일 SHA는 동일했다. 새 판단 저장/새 shadow 발행/원본 수정은 하지 않았다.
부팅문 필수 참조9파일/읽기 순서·현재/역사 구분·종결 항목/파악 권한을 확인했다.
비공개 근거: logs/phase128의 methodology_change.json, frozen_generation_proposal.json,
readonly_before/after.json, boot_document_check.json 및 logs/phase128_pytest_full.txt.
