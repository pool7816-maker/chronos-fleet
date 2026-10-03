# Phase 121 — 발표 일정·관측 빈도·원천 출처 검토

기준 2026-10-04 KST. Phase120 `33004e3` 승인 배포 후 사용자 요청의 신선도·출처 보완 개발이다.
별도 codex/source-release-review에서 개발했다. 2026-10-04 사용자 승인으로 배포를 완료했다.
생산 정책 적용은 별도 범위다.
다음 자연 수집 확인은 09:15에 이 채팅의 한 번의 읽기 follow-up으로 남겼다.

## 구현

`annex_freshness_review.py`와 `review_annex_freshness.py`는 명시 선택한 공개 근거 파일과
같은 DB 읽기 snapshot의 최신 meta를 대조한다. 기본 생산/앱/MCP/수집에 자동 연결하지 않는다.

- NFCI는 공식 달력의 발표 예정시각과 해당 주간 관측일을 별도로 보존한다.
  Eastern DST·휴일의 목요일 일정과 주간 Friday 의미를 검사한다. 단순 수요일 산술이나
  임의 14일 유예를 쓰지 않는다. 중간 주간 row 누락은 거절하고, 다음 달력 row가 없으면 coverage unavailable로 닫는다.
- 일정상 새 release 시각이 지나면 오래된 확인 페이지를 최신이라고 재사용하지 않는다.
  schedule expectation not confirmed 상태로 출처를 재확인하게 한다. 일정이 실제 발행 receipt는 아니다.
- Indeed는 Daily,7-Day 관측과 WEEKLY refresh를 분리한다. 확인한 페이지보다 로컬 날짜가
  뒤처진 경우와 더 새로운 로컬 자료에 비해 페이지 확인이 오래된 경우를 구분한다.
  공식 다음 발표시각은 없는 상태로 보존한다. 날짜 일치는 값 일치·현재 upstream 확인 인증이 아니다.
- metadata source=fred/정확한 series/run ID/성공 fetch/aware 확보 시각을 확인한다.
  이름이 비슷한 NFCI와 NFCILEVERAGE를 바꿔 쓰지 않는다. 미래/알 수 없는 meta는 차단한다.
  run ID 존재를 검사하되 실제 run/stage의 전체 완료·시각 결속은 이 도구가 인증하지 않는다.
  그 확인은 Phase120 진단과 다음 자연 run 후속에서 따로 수행한다.
- 근거 known_at보다 이른 과거 시점의 사용을 거절한다. 근거는 공개 페이지를 읽은 사람이
  선택·기록한 사실이며 공식 서버 원문 hash·서명/당시 vintage 증거로 부르지 않는다.
- CLI는 evidence 파일을 명시해야 하며 64KB 제한·중복/유한 JSON 검사를 한다.
  mode=ro/query_only/BEGIN만 사용하고 없던 DB나 보고서/원장을 만들지 않는다. 네트워크는 없다.

모든 출력은 SOURCE_DATE_REVIEW_ONLY이고 freshness_policy_status=UNSET,
release_delay_grace_seconds=null, production_connected/execution_authority/원천/값/당시 공표 인증=false다.
config.DATA_QUALITY·전략/전술·주간 v1 계산/producer identity·이력·수집/예약·DB schema를 보존했다.

## 공식 근거 — 오늘 읽은 범위

[Chicago Fed 달력](https://www.chicagofed.org/research/data/data-release-calendar)은 9/30 발표에
9/25 종료 주, 10/7 발표에 10/2 종료 주를 명시한다. 10/15는 휴일로 목요일인 일정이다.
[FRED NFCILEVERAGE](https://fred.stlouisfed.org/series/NFCILEVERAGE)에서 확인한 최신 관측은 9/25다.

[FRED IHLIDXUS](https://fred.stlouisfed.org/series/IHLIDXUS)에서 확인한 최신 관측은 9/18,
페이지 갱신은 9/23, 다음 발표일은 Not Available이다. 일별 관측 빈도는 매일 공개 갱신을 의미하지 않는다.
[Indeed Hiring Lab README](https://github.com/hiring-lab/job_postings_tracker)는 일별 시계열을
매주 갱신하고 역사 값이 수정될 수 있다고 설명한다. 제공자 CSV를 내려받거나 생산 원천으로 교체하지 않았다.

`docs/evidence/SOURCE_RELEASE_REVIEW_20261004.json`은 위에서 필요한 일정/관측일만 고른
수동 검토 입력이다. 알려진 확보 시각과 출처 URL은 포함하지만 지표 값·원문 계좌 행을 포함하지 않는다.
자동 신뢰/기본 파일 로딩은 없고 만료된 달력이나 페이지는 새 확인이 필요하다.

## 실제 DB 읽기 결과 — 01:31 KST

네트워크 차단·readonly 실행에서 파일 전후 hash가 동일했다.
NFCI 9/25는 검토한 현재 일정/페이지 날짜와 일치했다. Indeed 9/18도 검토한 페이지 날짜와 일치했다.
이는 최신 수집의 성공·전역 생산 health·healthy shadow 인증이 아니다. 자연 09:00 run은 아직 전이다.

당시 DB SHA: `8e4f9e1b4c987aa27a7150cd76f295661eeb4a34d3c10ec9a6571984f0810826`.
원천 선택 SHA: `e63a26dfca958958ab95eff7935a24d7712a167ccf14940b6791b3ccce9c280a`.
검토 입력 SHA: `f530c608eb831e88f74e8cae1e393463629bf7faf3a738844cbd53f30f6f1653`.
검토 출력 SHA: `ae5719c833d44f1c6f342408c2c882673a5cb51e149163b4d13ad9b097f2bbe8`.
같은 입력/정본 코드의 확인 시각이 바뀌면 출력 hash도 바뀐다.

## 정책·가격 출처 보완 설계

1. 자연 run의 aware 시작/완료와 meta/run 결속을 먼저 확인한다. 과거 naive 문자열은 보존한다.
2. NFCI는 실제 official release calendar를 확인해 expected observation을 선택한다.
   발표 예정과 FRED 확보 지연/누락을 따로 보여주고 운영 유예값은 별도 결정한다.
3. Indeed는 일별 원천에서 정확한 금요일 53개 연구 투영을 검증하되, upstream 갱신/지연과
   주간 측정 시점·release/vintage를 분리한다. 페이지 최신값 일치만으로 신선도 UNSET을 해제하지 않는다.
4. QQQ price_asof 결손은 materialization 날짜·인접 가격·오늘 종가로 채우지 않는다.
   같은 ticker/가격 체계(조정/비조정)/실제 거래세션/확보시각의 원본 근거가 있는 범위만
   별도 복구 후보로 다룬다. 원천 이력 확보/백필 실행·사용자 원가 자료는 별도 작업 범위다.
5. 생산 반영 전에 v1 producer 구현/정책의 재생을 보존하는 버전 registry와 명시 전환을 설계한다.
   기존 파일의 hash를 새 값으로 덮거나 구 producer identity를 가장하지 않는다.
   과거 전체 감사+별도 anchor, 새 generation의 UNKNOWN 초기화/bridge, rollback/같은 snapshot
   packet·plan 참조를 검증해야 한다. 현재 단일 v10 head에 다른 producer를 억지로 발행하지 않는다.
6. 충분한 원천·seed·비교/지속/해제 증거와 해당 활성화 승인을 확보한 뒤 생산 latch를 검토한다.
   이번 도구는 자동 shadow·정상 seed·생산 regime·주문을 활성화하지 않는다.

## 검증

전체 Python compile 397개와 비-live 2,528 passed / 17 deselected를 통과했다.
신규 25개 검사에는 발표 경계·DST·휴일·달력 중간 누락/만료·미래 근거/잘못된 meta·
같은 소유 transaction·임시 DB 파일 무쓰기/없는 DB 무생성이 포함된다.
기존 v1 생산자 파일/정책의 33004e3 대비 Git 차이가 없음을 확인했다.
예약 후속은 실제 자연 수집 결과를 아직 인증하지 않는다. 외부 앱/MCP 새 로드나 과거 상담 시험은 반복하지 않았다.

Phase120 배포 기록 정본은 `170b6a425b14dc74b4c1090af776af06b6e41af8`이다.
그 시점 인수인계 local/Drive hash는 `1BA53C25D8037F43CCF24EA683BE3BE0900053489F272FB5746A12DD394C495B`였다.
이후 사용자 '이대로 작업 진행' 승인으로 기능 79f3208과 Phase122 설계 55a4b6c를
로컬 master에 fast-forward하고 GitHub push·Drive apply/check를 완료했다.
배포 HEAD 55a4b6ccc670da5df9492d09b15417a62d1cf21c에서 인수인계 local/Drive SHA는
3F03BAE5A267BBBD97E44891BA2C43EBA7286996F4FEAE895E8C42C858EDB6C8였다.
정본 파일의 깨끗한 배포와 세 곳 일치를 확인한 기록이며, 실제 앱/MCP 새 코드 로드 인증은 아니다.
DB·예약·신선도 유예값·생산 판단·자동 shadow·주문은 변경하지 않았다.
10/04 09:00 자연 run과 09:15 읽기 후속은 이 배포 확인 시각에 아직 미래다.
