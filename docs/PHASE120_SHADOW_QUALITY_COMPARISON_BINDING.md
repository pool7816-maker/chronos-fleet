# Phase 120 — 원천 품질·생산 비교·장기 판단 참조

기준: 2026-10-03 KST. Phase 119 승인 적용 후 후속 개발 브랜치에서 구현했다.
2026-10-04 사용자 승인으로 기능 `33004e3`의 master fast-forward·GitHub push·Drive apply/check를 완료했다.
이 문서는 향후 수집·생산 활성화의 실행 승인서가 아니다.

## 구현과 소비자

1. `annex_quality_report.py`는 같은 읽기 transaction에서 원천/관측/확보/수집 시각,
   현재 run 소속, 관측 빈도, 가격 price_asof/완료 XNYS 세션 공백과 v1 차단 원인을 분리한다.
   과거 시각·관측일·price_asof를 추정하거나 수정하지 않는다. NFCI/Indeed 신선도는 UNSET이다.
2. `annex_weekly_sampling.py`는 일별 IHLIDXUS의 정확한 금요일 53개를 52주 전 대비 연구 후보로 투영한다.
   America/Chicago 날짜·알려진 확보 시점·양수 값·실제 lineage를 확인하고, 누락/동시 상충값은 차단한다.
   나중에 확보한 명시 수정본이 앞선 상충을 해소할 수 있다. 이월/보간·유사 요일 대체는 없다.
   READY는 표본 선택 가능만 의미하며 신선도·당시 공표/수정 vintage·건강한 seed 인증이 아니다.
3. `annex_comparison.py`는 DB-only 생산 계산과 검증한 checkpoint를 동일 DB 읽기 snapshot에서 비교한다.
   canonical packet의 생산 정책/권위·품질을 대조한다. MATCH일 때만 SAME_STATE/DIFFERENT_STATE로 표시한다.
   shadow BLOCKED_DATA/SOURCE_CHANGED는 비교 불가이며 값 일치는 상태 정합 인증/생산 권위가 아니다.
4. `annex_long_binding.py`는 v10 전체 재생 후 source/rules/checkpoint/batch/producer/audit 해시와
   sequence/cutoff만 v2 참조로 붙인다. 기본 감사 예산 2초를 넘으면 UNAVAILABLE이며 검증되지 않은
   head를 반환하지 않는다. 미래 head·부분 schema·producer/guard 변경도 동일하게 실패를 표시한다.
   v10 이력이 있으면 임시 prototype으로 우회하지 않는다. v9의 schema 부재는 필드 없이 호환한다.
5. `decision_snapshot.py`의 같은 owner/authorizer 아래 전체 과거 재생을 검증하고 짧은 digest attestation을
   근거 readset에 남긴다. 과거 prefix를 매번 복제해 근거 8MB 한도를 소모하지 않는다.
   원천의 현재 행은 기존 query 기록을 유지한다. 오프라인 근거 replay는 저장 입력/계획의 재현이며
   현재 DB 전체 감사의 재실행이나 외부 trust anchor 인증으로 부르지 않는다.
6. `build_planning_context`의 기존 읽기 소비자에 v2 참조를 연결하고 기존 packet/plan validation과
   당시 근거 기록을 재사용한다. 근거 capture 안에서는 추가 연결 없이 owner가 명시 cutoff로 결속한다.
   일반 planning은 자체 read-only 연결에서 참조를 읽으므로 planning 전체의 원자 snapshot을 새로
   인증하지 않는다. 실제 사용자 판단 저장은 기존 명시 확인 경로를 그대로 따른다.

모든 새 출력의 production_connected/execution_authority/정합 인증은 false다.
수치 계산·생산 latch·전략 임계값·수량 차단·자동 주문·DB schema·기록자·예약 설정은 바꾸지 않았다.
참조가 plan/packet hash에 포함되므로 새 참조의 ID/hash는 이전 계획과 다를 수 있다. 이전 계획을
새 자료로 재사용하지 않는다. 구 근거는 당시 코드 fingerprint를 보존하며 새 코드로 동일성을 강제하지 않는다.
앱 로드/기본 계획 읽기에서 DDL·기록·백필·수집·네트워크를 실행하지 않는다.

## 실제 읽기 확인 — 23:23 KST의 제한된 snapshot

네트워크를 차단한 실행에서 공용 DB를 mode=ro/query_only로 읽었다. 전후 파일 SHA-256이 같다.
외부 Phase 119 pin 전체 재생 일치·기존 producer 파일 바이트 일치·lease 0을 확인했다.
원천 2,884행과 checkpoint/batch/publication/head 각 1행을 유지했다. 새 shadow/판단 저장은 없다.

- 수집 최신 run은 여전히 10/03 15:00의 과거 naive 시각이다. 다음 자연 예약 run의 aware 시각은 미검증이다.
- 생성한 생산 packet은 Green/quality ok, 장기 shadow는 BLOCKED_DATA였다.
  결과는 NOT_COMPARABLE_BLOCKED_DATA이며 실제 전략 차이 또는 상태 불일치라고 확정하지 않는다.
- QQQ 1년 완료 세션 비교에서 price_asof 불명/무효 75행, 미확보 세션 183개를 표시했다.
  이는 shadow adapter 범위의 lineage/coverage이며 전체 계좌·생산 가격이 모두 틀렸다는 판정이 아니다.
- Indeed 정확한 금요일 표본 53개는 2025-09-19~2026-09-18, 후보 YoY 약 +0.848%다.
  최신 관측이 9/18인 것은 공식 원천에서 읽은 최신 관측과 맞지만, 운영 신선도 정책은 아직 UNSET이다.
  이 후보를 현재 v1 shadow/생산 값에 넣거나 정상 seed로 승격하지 않았다.
- 근거 source readset 1,467,948 bytes, 전체 읽기·별도 pin 감사 약 1.357초였다.
  한 head의 읽기 결과이며 최대 100,000 사건 성능 인증은 아니다.

파일 SHA: `8e4f9e1b4c987aa27a7150cd76f295661eeb4a34d3c10ec9a6571984f0810826`.
감사 pin: `87d31aee7f84ee5567f7cad154ee85cd0935721ab33253d3c6dcc2c360bf6511` / sequence 1.
개별 원문 없이 요약을 로컬 비추적 logs/phase120_readonly/20261003T142311Z.json에 보관했다.
운영 실제 값은 위 시점의 결과이며 다음 세션에서 현재값으로 복사하지 않는다.

## 공식 원천과 정책 경계

[FRED IHLIDXUS](https://fred.stlouisfed.org/series/IHLIDXUS)는 Daily, 7-Day 원천이다.
[FRED NFCILEVERAGE](https://fred.stlouisfed.org/series/NFCILEVERAGE)는 Weekly, Ending Friday다.
[Chicago Fed NFCI](https://www.chicagofed.org/research/data/nfci/about)는 주간 업데이트 성격을 설명한다.
따라서 일별 Indeed를 연속 주간 원천처럼 읽거나 단순 유예일 확대로 통과시키지 않는다.

기존 v1 producer의 계산 파일/정책 hash를 보존했다. 주간 투영을 실제 adapter에 채택하려면
새 producer 버전, 기존 v1 이력과의 명시 전환/감사·초기화 계약이 먼저 필요하다.
주간 신선도 값은 source release/지연·당시 확보 근거를 확인한 뒤 정책으로 결정해야 한다.
공표/vintage 없는 구간의 당시 사용 가능성을 오늘 확보 시각으로 대신하지 않는다.

## 검증과 후속 순서

전체 Python compile 394개·비-live 2,503 passed / 17 deselected(284.93초),
신규 검사 45개·당시 근거 연결 포함 focused 79개가 통과했다.
신규 검사: 날짜 경계/수정·공백, 전체 과거 8MB 초과의 compact capture, 동일 owner/authorizer,
변조·예산·부분 schema·미래 차단, 생산 비교/기존 수량 차단/계획 참조·오프라인 근거 재현,
읽기 CLI 무쓰기·파일 부재·보고서 덮어쓰기 거절을 포함한다.

다음 순서:

1. 승인 코드 배포는 2026-10-04 완료했다. 공용 DB 확장은 하지 않았다.
2. 다음 자연 예약 run 이후 aware/lineage를 읽기 확인한다. 이번 개발이 새 수집을 앞당기지 않는다.
3. NFCI/Indeed 신선도와 원천/가격 공백 처리 근거를 결정하고 버전별 producer 전환을 설계한다.
   실제 자료 보완/수집·백필·유효 seed·자동 지속 shadow 기록은 해당 범위의 확인/승인이 필요하다.
4. 새 원천과 대응 shadow가 확보되면 같은 snapshot 비교를 다시 수행하고, 새 앱/MCP에서 짧은
   참조가 실제 노출되는지 확인한다. 기존 종결 상담 시험 전체를 반복하지 않는다.
5. 실제 지속/해제·장기 성능/독립 anchor/OOS 증거를 확보한 뒤 최종 생산 latch/regime 연결을 검토한다.
   이번 개발은 생산 상태/승격/FULLY_LIVE/자동 주문 활성화 근거가 아니다.

이 다음 전체 v2 기간 재현·연구 기준 도구·공식 원천 adapter·paired/FIFO 근거 확장은 TODO §1.2의
별도 순서를 따른다. 실자료/수용 기준 부족분을 합성 검사로 완료 처리하지 않는다.


## 승인 배포·다음 자연 수집 대기 — 2026-10-04

기능 `33004e38a008f1b5651268408ad07b425b640752`를 배포했다. 당시 GitHub/local HEAD 일치,
인수인계 local/Drive SHA `83BDB280ABAC6C471BA05859CCC0FFCF7EB086A4F58CA9051C3125E227DAF37F`를 확인했다.
아래 결과를 반영한 문서 커밋/최종 미러 hash는 `handover_sync.py --check`로 확인한다.
코드가 승인된 그대로여서 앞선 전체 compile 394개·비-live 2,503개 결과를 배포 검증으로 유지했다.

01:27 KST의 배포된 읽기 진단은 기존 DB 파일 hash/Phase119 외부 pin 일치였다.
최신 실제 run은 여전히 10/03 15:00이며 naive 과거 시각은 보존됐다. 새 수집은 아직 발생하지 않았다.
기존 source SHA `6f0d1b4d...`와 현재 선택 SHA `e63a26df...`가 달랐다. 실제 파일은 동일하며
KST 날짜 이동에 따른 기간 조회에서 지표/meta가 각 1행 제외된 차이임을 읽기 대조했다.
현재 참조는 SOURCE_CHANGED·비교는 NOT_COMPARABLE_SOURCE_CHANGED다. 저장 이력 위조나
생산 시장 색상 변경으로 해석하지 않는다. 새 snapshot을 임의 발행하지 않았다.

예약 수집은 Enabled/Ready, 마지막 10/03 15:00:01/result 0, 다음 10/04 09:00이다.
다음 자연 run의 aware/lineage 확인은 아직 미검증이다. 이 채팅에 09:15 KST 한 번의
읽기 follow-up을 등록했다. 앱/PC가 실행 가능한 상태여야 로컬 확인이 이루어진다.
기존 ChronosFleet_Collect 시각·옵션을 변경하거나 실행하지 않았다.

신선도·출처 보완은 별도 codex/source-release-review 개발 브랜치에서 이어간다.
공식 일정/확인한 최신 페이지의 관측일을 분리하는 검토이며 DATA_QUALITY/기존 v1 producer를
수정하지 않는다. 발표일정은 실제 공표 receipt가 아니고, 날짜 일치가 값·원천 진위 인증은 아니다.

Phase121의 분리된 읽기 검토 도구를 개발 브랜치에 구현했다. 배포 전이며 정책 UNSET을 보존한다.
상세 `docs/PHASE121_SOURCE_RELEASE_FRESHNESS_REVIEW.md`.
