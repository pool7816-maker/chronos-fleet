# W07 서로 다른 가격 receipt의 오프라인 대조

2026-11-02 KST · 기준 코드 49efb9c · codex/manual-indicator-automation-design.
기존 295세션과 실제 새 한 세션을 원래 파일/형식/확보 시각/receipt 그대로 함께 읽는 기능을 추가했다.
추가 다운로드·운영 DB 조회/입력·가격일/값 보정·자동 소비/배포는 하지 않았다.

## 1. 실제 확보가 끝난 자료

앞선 SINGLE_SESSION_RESEARCH_EVIDENCE_20261102.md의 ‘실제 확보 전’은 도구 개발 시점 기록이다.
그 뒤 사용자 작업 지시로 2026-11-02 09:01:33 KST에 QQQ 2026-10-21 한 세션을 실제 확보했다.
receipt 29d442f7…/plan 7a091e39…의 7개 파일은 기존 G: 시장 상황 분석/qqq-session-evidence에 있다.
별도 보존본과 소켓/DB/공급자 import를 막은 독립 검사에서 원래 파일/정규화가 일치했다.
상세 개인 증거는 D:\chronos-data\record-rehearsals\20261102-qqq-single-session-94c2a8d7이다.
동일 하루나 기존 295세션을 다시 수집하지 않는다. 원래 소스·시각·파일/hash는 덮어쓰지 않는다.

## 2. 구현과 읽기 경계

- research_session_acquisition.inspect_files는 7개 고정 파일 bytes의 순수 검사를 분리한 함수다.
  기존 inspect_artifact는 같은 경로/폴더 정체성 검사를 한 뒤 이 함수를 호출한다.
  반환 결과/receipt/파일 형식과 수집 옵션은 바뀌지 않는다. 새로운 수집 실행도 없다.
  현재 코드 hash가 달라져도 기존 receipt의 원래 producer hash를 현재 hash로 바꾸지 않는다.
- price_evidence_review는 명시 선택한 LEGACY_QQQ_RESEARCH_V1/SINGLE_SESSION_QQQ_V1만 읽는다.
  출처는 최대 8개, packet은 32MB, 각 파일은 기존 형식 한도 이내다. 자동 탐색/SDK/DB 연결은 없다.
  절대 디렉터리와 정확한 receipt SHA, 새 형식은 plan SHA도 필요하다. redirect·누락·변조는 거절한다.
  동일 receipt/plan 출처를 중복 지정하면 거절한다. 새 합성 receipt나 연속 시계열 파일을 만들지 않는다.
- 기존 v1 receipt/CSV/provider 검증과 새 프레임/metadata/JSON/CSV 재생을 그대로 재사용한다.
  이 reader에서는 v1 계획의 JSON 논리값/숫자 타입도 추가 확인한다. v1 파일/계획 자체는 수정하지 않는다.
  출처별 file/input/receipt/plan SHA, 원래 확보/검토 시각과 기록된 요청 옵션을 남긴다.
  구 v1의 일부 계획 옵션과 새 형식의 명시 history 옵션을 구분한다. 구 자료에 없는 호출 추적/버전을 추정하지 않는다.
- inspect_price_evidence.py는 기존 snapshot 파일과 정준 내용 SHA, snapshot 시각, source-specs 파일을 요구한다.
  선택한 파일만 읽고 기존 private 배타 출력기에 상세 결과를 쓴다. stdout에는 집계/시각/hash만 나온다.
  운영 DB resolver/수집기·acquire 호출이 없으며 페이지/API/MCP에 연결하지 않는다.

## 3. 시각과 값의 의미

snapshot_at은 저장 행을 관측한 원래 snapshot 시각이고 evidence_read_at은 연구 파일을 읽는 별도 시각이다.
후자는 전자보다 빠를 수 없고 각 자료의 실제 확보 시각보다도 빠를 수 없다.
새 자료를 원래 snapshot 시각에 검증하려고 날짜를 과거로 꾸미거나 확보 시각을 덮지 않는다.
각 관측은 known_at/known_after_snapshot을 가진다. 확보가 snapshot 이전이어도 당시 공개/vintage 인증은 아니다.

각 세션은 모든 출처의 Close/Adj Close/배당/분할을 따로 보존한다. 겹침은 단일/복수 동일/복수 상이로 나눈다.
동일 값도 출처를 합쳐 없애지 않고, 값이 다르면 차이가 난 필드를 남긴다. 최신값/가까운값을 자동 선택하지 않는다.
Close가 같고 Adj Close만 다른 경우도 별도 관측으로 남는다. 서로 다른 확보 시각의 조정값 차이를 오류로 단정하지 않는다.
원래 저장 값과의 정확/둘째 자리 진단도 출처별로 계산하며 기존 미확인 날짜/반복/충돌을 해결하지 않는다.

source_quality_review의 원래 가격 분류/365일 창·행 hash·수집 연결을 재사용한다.
스냅샷의 가격 schema가 없으면 전체 1년을 공백으로 만들지 않는다. 창 밖 연구 자료도 따로 센다.
연구 후보 존재는 저장 원본 날짜 복구나 실제 보유 기간/계좌 성과에 필요한 가격의 완전성 인증이 아니다.
HTTP 원문/공급자 서명·원본 진위/당시 공개·vintage, freshness UNSET/생산 권한은 그대로 미인증이다.

## 4. 기존 snapshot의 실제 오프라인 대조

D:\chronos-data\record-rehearsals\20261102-multi-price-evidence-26e91c4a에 기록한다.
원래 snapshot은 2026-11-02 05:49:48 KST의 고정 파일이며 source SHA bcfce46f…를 대조했다.
완료 10/30까지 1년 창의 252세션·당시 QQQ 204행에 대해 기존 두 자료를 명시 선택했다.
이번에 운영 DB를 다시 읽은 현재 재고가 아니다. 실제 자료 읽기 시각과 원래 snapshot 시각을 별도로 기록한다.

| 대조 | 결과 | 범위 |
|---|---|---|
| 선택 출처/가격 행 | 2개 / 295+1=296행 | 확보 시각과 원래 receipt가 서로 다름 |
| 당시 저장 가격일 공백 | 164세션 | 운영 원장을 채우지 않았으므로 그대로 |
| 그 공백에 연구 후보 있음/없음 | 164 / 0 | 이전 163에 새 10/21 한 세션이 더해짐 |
| 저장 행/분류/수집 연결 | 이전 결과와 일치 | 75행 미확인 날짜·4일 충돌은 당시 상태 보존 |
| 연구 자료끼리 창 안 값 차이 | 0세션 | 실제 두 자료의 날짜 범위가 겹치지 않음. 가짜 overlap은 시험에서 검증 |

164 공백에 후보가 있다는 결과는 252세션 전부에 연구 가격이 있거나 운영 공백이 해소됐다는 뜻이 아니다.
새 한 세션은 snapshot보다 나중에 확보한 사실이 명시된다. 연구 결과를 과거 입력/OOS로 승격하지 않는다.

## 5. 검증·남은 범위

관련 81개 검사는 합성 프레임/가짜 SDK·임시 파일로 통과했다. pure bytes/폴더 검사의 결과 일치,
논리값 타입·7개 파일 변조·정확한 pin·시간 역전·중복 출처/한도/redirect·schema 부족을 검사한다.
같은 Close/상이한 Adj Close, 동등한 복수 관측 보존, 원래 행/날짜/전달 결과 불변·순서 불변,
기본 stdout/배타 출력과 별도 프로세스의 DB·소켓/공급자 import 차단도 확인한다.
마지막 전체 compile·비 live pytest는 최종 소스/환경과 결속된 logs/validation receipt를 따른다.
같은 웹 시험/실제 provider 호출을 반복하지 않는다. 개인 packet/동결 소스/재현 결과/hash는 별도 보존한다.

남은 원본 날짜/가격 의미·실제 입출금/초기 자본·공개/vintage·신선도 정책과 수동 폼 종료는 각각 별도 근거가 필요하다.
새 도구가 있다는 이유로 기존 네 수동 폼·UNSET/전략/새 세대·자동 shadow/주문을 바꾸지 않는다.
추가 수집·운영 DB/설정/예약/알림·실제 원장·master/push/Drive 인계 미러 반영은 이번 묶음에 포함하지 않는다.
