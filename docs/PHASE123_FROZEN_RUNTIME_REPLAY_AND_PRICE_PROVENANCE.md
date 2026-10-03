# Phase 123 — v1 동결 재생과 가격 출처 읽기 감사

기준: 2026-10-04 KST. Phase122 설계의 B1 및 C1 첫 구현 묶음이다.
사용자 '이대로 작업 진행' 범위에서 별도 codex/annex-versioned-audit에 구현했다.
개발·검증 완료이며 이 묶음의 새 코드 배포는 아직 대기다.
현재 배포 정본은 Phase121 기능/Phase122 설계와 배포 기록의 59e24d3이다.
운영 DB 이관·추가 수집·백필·자동 shadow·생산 연결은 실행하지 않았다.

## 1. 완료 범위와 기존 경로 보존

| 파일 | 역할 |
|---|---|
| annex_runtime_registry.py | v1 재생에 필요한 로컬 import 폐쇄 집합, 정책/producer 및 Python·패키지 버전을 manifest로 묶고 검증 |
| annex_archived_runner.py | 동결된 소스 안에서 별도 인터프리터로 기존 전체 이력 감사와 외부 pin 대조 |
| audit_annex_runtime.py | 명시 plan/freeze/verify/audit CLI. freeze는 기본 dry-run, --apply는 새 OS 임시 폴더에만 생성 |
| annex_price_provenance.py | 같은 소유 읽기 transaction의 QQQ 날짜/가격 품질·세션 공백과 명시 파일의 hash 목록 |
| inspect_annex_price_provenance.py | mode=ro/query_only/BEGIN 읽기 CLI. 자료를 수집·정정·보관하지 않음 |
| tests/test_annex_runtime_registry.py, tests/test_annex_price_provenance.py | 정상/차단 재생, 변조/권한/시간/누락, DB 무쓰기·무생성 검사 |

기존 v1 producer 5개 파일과 config.py는 Phase120 33004e3 대비 Git 차이가 없다.
annex_history와 기존 writer/collector/앱/MCP도 편집하지 않았다.
현재 config/import를 수정하면서 예전 producer를 가장하는 전환은 없다.
수치 신선도·성능 수용 기준은 UNSET이다.

이번 manifest의 engine은 ANNEX_V1뿐이다. 새 generation 원장/producer·주간 adapter를 구현한 것으로 부르지 않는다.
기존 v10 head/payload/audit/hash를 다시 쓰지 않았고 새 DB 테이블·migration 번호도 등록하지 않았다.

## 2. 동결 재생의 계약과 한계

- 로컬 계산/정책의 정적 import와 package initializer를 포함한다. 실제 probe는 54개 파일이다.
  줄바꿈을 LF로 정규화한 SHA를 사용하며 기존 v1 producer identity와 일치해야 한다.
  DB·키·개인 JSON·로그는 capsule로 복사하지 않는다.
- manifest hash는 호출자가 별도 신뢰 근거로 명시한다. manifest 자신이 발행 권위를 증명하지 않는다.
  코드/manifest 변경, 추가 파일, symlink/경로 이탈, 런타임 버전 불일치는 거절한다.
- -I -S -B의 새 인터프리터가 capsule의 동결 runner를 실행한다.
  현재 checkout·사용자 site·.pth 시작 로딩은 사용하지 않고 필요한 설치 package 경로만 명시한다.
  자식 환경에는 API 키/계좌 설정을 전달하지 않는다.
- Python 감사 hook은 파일 쓰기/삭제/디렉터리 생성, subprocess, 연결/송신/DNS, 다른 SQLite 연결을 거절한다.
  연결한 DB는 mode=ro/query_only 및 읽기 SQL authorizer를 사용한다.
  재생 전후 코드/런타임과 로드된 module 경로를 확인하고 오류/초과는 UNAVAILABLE다.
- 설치 package는 이름/버전과 허용 로드 경로를 검사한다. 외부 binary hash·무결성이나 OS sandbox를 인증하지 않는다.
  package_binary_integrity_certified=false다. 검토된 v1 archive를 실행하기 위한 좁은 계약이며 임의 코드를 신뢰하는 장치가 아니다.
- 기존 전체 감사는 원문 재계산과 chain/checkpoint를 검사하고 명시된 별도 외부 pin과 대조한다.
  짧은 digest만 확인하고 전체 감사를 생략하지 않는다.
- 기본 전체 예산은 2초, 허용 명시 범위는 0.05~30초다. 준비/검증/자식 실행/후검증 시간을 포함하며
  반환 시 예산 초과도 거절한다. manifest/코드/출력은 크기가 제한된다.
  모든 운영 환경에서 기본 예산을 충족하거나 최대 100,000 사건을 처리한다고 인증하지 않는다.
- capsule 생성은 OS 임시 폴더의 새 경로에 한정하며 기존 경로를 덮거나 삭제하지 않는다.
  임시 capsule의 존재는 장기 버전 보관·운영 registry 등록·생산 adoption 인증이 아니다.

자료 품질 차단으로 regime 계산 분기를 실행하지 않는 정상 v1 이력도 감사할 수 있다.
그 분기에서 실행되지 않은 module의 로드를 필수로 요구하지 않는다. 폐쇄 집합의 파일 hash 검증은 유지한다.

## 3. 가격 출처 감사의 계약과 한계

원본 v1 adapter가 읽는 portfolio_etf QQQ 범위만 조사한다.
유한 양수 가격·알 수 없는 price_asof·거래 세션 여부·완료 세션/행 materialization 이후 날짜를 구분한다.
예상 가격 기준은 USD_UNADJUSTED_CLOSE지만 저장된 행의 실제 기준을 인증하지 않는다.
가격 수치/보유량 대신 행 ID·저장 날짜·행 SHA·미검증 상태를 출력한다.

최근 완료 XNYS 세션부터 365일 전까지의 세션 목록과 저장 날짜를 대조한다.
누락 거래일과 같은 날짜의 반복 행 수를 표시하며 반복을 임의 중복 삭제 대상으로 분류하지 않는다.
missing 값/날짜를 인접 값·materialization 날짜·오늘 종가로 채우지 않는다.

명시한 최대 16개 로컬 JSON/CSV/Parquet 파일은 파일별 최대 32MB의 hash/크기/읽기 안정성만 검사한다.
파일 내용은 아직 parser로 읽지 않는다. UNREVIEWED_ARTIFACT_ONLY이며 원본 행 lineage·당시 공표·수정 권위를 인증하지 않는다.
공유 가격 오류 전수 검사, 조정/비조정 변환, 원본 복구 후보 인증이나 백필 실행 도구가 아니다.

## 4. 실제 읽기 결과 — 2026-10-04 03:02 KST

실제 G:\내 드라이브\chronos-fleet-db\chronos.db를 읽었다.
동결 이력 재생과 현재 가격 감사는 각각의 읽기 transaction이며 하나의 snapshot이라고 합쳐 말하지 않는다.
파일 전후 SHA가 같았고 DB 이력/원문은 수정하지 않았다.

| 항목 | 결과 |
|---|---|
| 저장 v1 전체 재생 | sequence 1, 외부 Phase119 pin과 audit SHA 일치 |
| 저장 이력의 상태 | BLOCKED_DATA. 과거 진단 이력이며 현재 생산 health 인증 아님 |
| 동결 로컬 파일 / 실제 로드 | 54개 / 차단 분기에서 12개 |
| 전체 재생 실측 | 1.608876초, 이 probe의 명시 예산 10초 |
| 가격 스키마 | 확인 가능한 schema |
| price_asof 미확정/잘못된 행 | 75개 |
| 날짜는 확인되나 가격 체계/원본 lineage 미검증 행 | 101개 |
| 예상 기간 | 2025-10-02~2026-10-02 완료 세션 |
| 저장 날짜가 없는 세션 | 183개, 누락 목록 처음 2025-10-02 / 마지막 2026-09-23 |
| 명시 optional cache | D:\chronos-fleet\logs\advisor_adjusted_prices.json 없음. 본문은 읽지 않음 |
| 최신 수집 run 읽기 | 10/03 materialization, run 9af677f108a6414592441820d4a04f02, degraded |
| run 시각 문자열 | 2026-10-03 15:00:05~15:02:28, 기존 naive 기록 |
| 10/04 09:00 자연 run | 아직 미래. aware 완료/lineage 미검증 |

위 행/세션 수는 shadow adapter 읽기 범위다. 전체 운영 가격이 틀렸다고 판정하지 않는다.
다른 모든 캐시/Drive 원문을 검색한 것으로 부르지 않는다.
가격 날짜가 있는 행도 당시 확보/공표·가격 기준의 원본 증거가 부족하므로 복구 인증은 false다.

검증 hash:

- DB 전후: 8e4f9e1b4c987aa27a7150cd76f295661eeb4a34d3c10ec9a6571984f0810826
- runtime manifest: 0086cdb358a1c5355f5c9723ae0e602faa0639862a545dacb95db7025dc31178
- 외부 pin 및 replay audit: 87d31aee7f84ee5567f7cad154ee85cd0935721ab33253d3c6dcc2c360bf6511
- checkpoint: d9b20fe06139bd6075b5b7f0a2d0340dadd39842998201da7522e4d733f0b4bc
- 재생 보고서: 6ad9d2433a9798cc8e5ec93ecdef6b88d28a3e1f67b747ec067653621748dc92
- 현재 가격 선택 원천: e63a26dfca958958ab95eff7935a24d7712a167ccf14940b6791b3ccce9c280a
- 가격 감사 보고서: 748f8fbdaf8e96cd1674050361c5fb5d7c616821f51f808049bf0303db24d1a3

비공개 행 목록과 실행 결과는 Git 제외 D:\chronos-fleet\logs\phase123_readonly에만 두었다.
임시 capsule은 OS 임시 폴더에 남겨 두었으며 이 작업에서 삭제하지 않았다.

## 5. 검증

- 전체 Python compile 404개.
- pytest -m "not live_api": 2,553 passed / 17 deselected, 269.47초.
- 신규 focused: 25 passed, 29.14초.
- 임시 DB의 정상 및 BLOCKED_DATA 재생, 부모 현재 정책/producer 변경과의 독립성을 검사했다.
- 다른 외부 pin/코드/manifest/추가 파일/경로/로드/런타임 거절, 시간 예산과 파일/네트워크/새 DB 쓰기 차단을 검사했다.
- 가격 값/날짜/세션/미래/원천 스키마 및 명시 artifact 한계, 동일 소유 읽기 transaction,
  임시 DB 파일 불변/없는 DB 무생성·freeze 기본 dry-run을 검사했다.
- 실제 probe는 위 1개 과거 이력과 현재 선택 자료에 한정된다.
  큰 history 성능·메모리, 장기 보관/다른 PC, 실제 앱/MCP 새 코드 로드·기존 상담 종결 시험은 인증하지 않았다.

## 6. 다음 작업과 구체 결정 시점

1. 등록된 10/04 09:15 읽기 후속으로 09:00 자연 run의 aware 완료/stage/meta를 확인한다.
   수동 수집으로 앞당기거나 예약을 수정하지 않는다.
2. B2: 별도 generation의 임시 원장·UNKNOWN 초기화/bridge·동시성/실패 보존을 구현한다.
   v1 상태를 새 seed로 복사하지 않는다. 새 계산 버전의 실제 계약이 없는 dummy producer를 운영에 넣지 않는다.
3. C1 후속: 위 183세션/75행의 필요한 ticker/가격 기준/출처/run/확보시각 필드를 좁힌다.
   기존 원본에 대한 parser/증거 대조와 오늘 새로 받을 역사 시계열을 별도 연구 경로로 설계한다.
   같은 ticker 값이나 조정가격 cache의 존재만으로 옛 원문 정정을 승인하지 않는다.
4. C2: NFCILEVERAGE/IHLIDXUS의 주간 adapter·당시 확보/retrospective/vintage 범위를 새 버전에만 연결한다.
   부족한 금요일을 ffill하거나 v1 source/quality policy를 수정하지 않는다.
5. D2의 실제 자료 수집/복구/DB 확대는 원천·기간·필드·비용·대상/백업/임시 비교가 준비된 뒤 결정한다.
   이번 감사로 새 provider나 유료/API 호출을 선택·승인한 것은 아니다.
6. D3 자동 shadow 기록과 이후 생산 판단 연결은 별도 단계다.
   유효 seed·같은 snapshot 비교·재생/롤백 검증 후 결정한다. 신선도 숫자/연구 수용 기준·생산 latch/주문은 현재 그대로다.

전체 v2 기간 재현·현금/결제/FIFO·동일 조건 비교/OOS는
[Phase122](PHASE122_REMAINING_WORK_DECISIONS_AND_DESIGN.md)의 D 설계를 따른다.
이번 첫 구현 묶음이 전체 후속 설계의 완성은 아니다.

## 7. 배포 영향과 회복 범위

새 Python 7개와 문서만 추가/수정한 별도 도구다. 기본 앱 로드·수집·MCP에는 연결하지 않는다.
배포하더라도 실제 DB 쓰기/DDL/수집·네트워크·자동 shadow·생산 연결은 발생하지 않는다.
명시 CLI freeze --apply만 새 OS 임시 capsule을 만든다. audit의 자식 출력용 임시 파일도 OS 임시 영역이다.
문제가 생기면 신규 도구 호출을 중단한다. 운영 DB 되감기/수집 재실행·원문 삭제로 회복하지 않는다.
추후 운영 registry/영구 capsule 보관·새 generation schema/자동 소비자 연결은 별도 변경/검증 범위다.
