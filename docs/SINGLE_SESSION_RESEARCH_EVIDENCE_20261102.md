# W07 과거 한 세션 QQQ 연구 수집 도구

2026-11-02 KST · 기준 개발 dd7d65b · 별도 codex/manual-indicator-automation-design.
과거 하루를 실제 검토 시각으로 지정하고 요청 옵션·SDK 반환 프레임을 보존하는 도구를 추가했다.
실제 공급자 호출, 운영 DB 조회/입력·백필, 가격일 복구·충돌 해결, 운영 반영은 하지 않았다.

## 1. 기존 계획과 이번 범위

개인 20261102-price-evidence-plan-6f01b6a0의 05:49 KST RO 점검은 전날과 같은 분류였다.
1년 창의 공백 164일 중 기존 연구 후보가 있는 163일은 재수집하지 않는다.
후보도 없는 2026-10-21 QQQ 한 세션만 추가 확보 대상으로 계획했다.
75행의 원래 가격일과 4일 충돌은 미해결이다. 입력일/숫자 일치로 보정하지 않는다.
이 수치는 앞선 snapshot 결과이며 이번 도구 개발에서 운영 DB를 다시 조회한 결과가 아니다.

기존 v1 계획은 종료일=최신 완료 세션을 요구하므로 실제 현재 시각의 과거 하루 요청을 거절한다.
기존 v1 형식/295세션 파일·SHA·확보 시각과 생산 수집기의 호출 옵션은 그대로 보존한다.
검토 시각을 과거로 꾸미거나 불필요한 기간을 넓히는 대신 별도 도구/파일 형식을 추가했다.

## 2. 실행·보존 계약

- research_session_acquisition.py: import/plan/dry-run/inspect는 외부 요청·DB 연결을 하지 않는다.
  완료 XNYS 한 세션, 최근 600달력일, QQQ만 허용한다. 검토 시각은 실제 시각이며 1시간 유효하다.
  절대 연구 root·근거 context SHA·설치 SDK 버전·요청 옵션을 계획 SHA에 결속한다.
- prepare_qqq_session.py: 기본은 계획 검토다. 실행하려면 저장한 계획과 정확한 SHA를 함께 지정한다.
  --session과 --apply 조합, 저장한 계획의 root/시각/근거 덮어쓰기는 거절한다.
  계획/보고서는 기존 private 배타 출력기를 사용한다. stdout에는 가격·개인 경로·원문을 내보내지 않는다.
- 새 실행은 root가 이미 존재하고 redirect가 없을 때 root/qqq-session-evidence/계획SHA에 배타 생성한다.
  운영에서 사용할 연구 root는 기존 G:\내 드라이브\시장 상황 분석이다. 자동 대체 root는 없다.
  같은 계획의 완료본은 읽기 재검사 후 재사용한다. 진행 중/실패/변조된 시도는 자동 재수집하지 않는다.
  새 계획은 새 시도이며 새 실행 판단이 필요하다. 기존 실패/자료는 삭제하지 않는다.
- research_session_worker.py: 별도 -I 프로세스가 요청 bytes SHA·계획·경로·생성 소스·버전/기한을 먼저 검사한다.
  worker 제한은 30초이며 제한 초과 시 종료한다. 자동 worker 재시도는 0회다.
  SDK의 명시 history 호출 1회와 해당 요청의 캐시 metadata 접근 1회를 기록한다.
  공개 metadata getter는 최근 5일/1시간봉을 추가 요청할 수 있어 호출하지 않는다.
  버전 결속된 내부 캐시가 없거나 구조가 달라지면 getter 대체 없이 거절한다.
  timezone/cookie 등 SDK 내부 보조 HTTP 요청 수는 미인증이다.
  SDK 출력/예외 원문은 저장하지 않는다. 쿠키/캐시는 기기 로컬 임시 폴더에 남고 연구 폴더로 복사하지 않는다.

요청은 start=지정일/end=다음 달력일(배타), interval=1d이며 auto_adjust=False,
back_adjust=False, repair=False, actions=True, keepna=True, rounding=False,
prepost=False, timeout=10, raise_errors=True를 모두 명시한다.
[공식 SDK 문서](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html)의 옵션과
설치된 1.2.0을 대조했다. 새 연구 옵션을 과거 저장 행의 실제 실행 옵션으로 간주하지 않는다.

## 3. 파일과 확인의 의미

| 파일 | 보존/검사 |
|---|---|
| request.json | 정확한 계획과 생성 소스 파일 SHA |
| frame.json | SDK 반환 직후, metadata 접근 전 원래 열/타입/시간대/ISO 인덱스·숫자 |
| metadata.json | symbol/currency/instrumentType/exchangeTimezoneName/dataGranularity 5필드만 |
| normalized.json, prices.csv | 검증된 한 세션의 Close/Adj Close/배당/분할, 별도 close CSV |
| receipt.json | 실제 시작/반환/확보 시각, 옵션 결속, 파일 SHA, 호출 범위와 미인증 플래그 |
| complete.json | 모든 검증/파일 기록 후 마지막 생성하는 receipt 결속 표식 |
| failure.json | 실패 시 고정된 분류만 추가. 이미 받은 파일/실패본은 보존 |

frame은 HTTP 응답 원문이 아니라 SDK가 반환한 프레임이다. float.hex/int 문자열로 숫자를 보존하고
정규화 전 bytes를 hash한다. 프레임의 구조가 지원되지 않으면 안전하게 거절하며 무조건 보존을 보장하지 않는다.
빈/중복/다른 세션·시간대/통화/일봉 불명, 누락 열·비유한 값·0 이하 가격·지원하지 않는 분할은 거절한다.
이미 받은 프레임이 지원 형식이면 metadata 오류/값 검증 실패에도 남긴다. 채움/보간·날짜 추정은 없다.

검사기는 고정 파일의 크기/읽기 전후 변경·redirect·정해진 JSON bytes·파일 SHA·시간 순서를 검사한다.
원래 프레임에서 정규화를 다시 계산하고 저장 JSON/CSV와 대조한다. 외부 receipt SHA 고정도 지원한다.
이것은 내부 일관성 검사다. 공급자 인증 서명·HTTP 원문·당시 공개/vintage·원래 저장 행의 날짜/조정 방식을
인증하지 않는다. source_authenticity/original_row_repair/historical_public_availability는 false다.
새 형식은 기존 295세션 receipt 소비기에 자동 연결하지 않는다. DB 쓰기·생산 판단/주문 권한도 없다.

## 4. 검증·인계와 다음 묶음

관련 검사 53개는 합성 프레임/가짜 SDK와 임시 파일만 사용해 통과했다.
계획 기한/버전/정확한 hash, 숫자/날짜/누락, 기존 v1 수치 일치, 실패 원문 차단,
7개 파일 변조·재해시 정규화 조작, 제한 초과 종료, 중복 실행, CLI와 별도 프로세스를 검사한다.
첫 검사의 JSON 공백 변조 누락과 추가 검사의 예외 유형 기대 실패 로그도 보존한다.
논리값/숫자의 JSON 타입까지 계획 hash에 결속하고 metadata getter 우회를 금지한다.
이 보완 전 중단한 전체 검사 2개도 별도 보존한다. 실제 공급자를 호출해 실패한 기록은 아니다.
전체 compile·비 live pytest의 최종 증거는 동결 소스/환경과 결속된 logs/validation receipt를 따른다.
웹 소스/산출물·운영 수집기를 수정하지 않았으며 같은 웹 전체 시험은 반복하지 않는다.

개인 증거는 D:\chronos-data\record-rehearsals\20261102-single-session-tool-a83dfb21이다.
동결 소스로 DB/소켓을 차단한 별도 가짜 SDK worker를 재현했다. 모의 가격은 실제 금융 사실이 아니다.
실제 root를 지정하는 dry plan은 실행 승인이 아니며 기한 만료 뒤 실제 작업에서는 새로 검토해야 한다.
과거 계획의 inspection.prior_attempt에 남은 전날 실패는 기존 inspection-correction.json을 따른다.
이번 작업의 새 장애나 재조회 실패로 옮겨 적지 않는다.

다음 실제 자료 작업은 별도 지시에 따라 최신 범위/코드·버전/root를 대조하고 새 계획을 검토한 뒤
QQQ 10/21 한 세션만 확보·독립 읽기 검증하는 것이다. 새 결과가 있어도 운영 입력/원본 날짜 복구는 별도다.
4일 충돌·75행 날짜, 원천 공개/vintage·NFCI/Indeed freshness UNSET, W06 실제 초기 자본/입출금 미검증은 유지한다.
W04 네 수동 폼은 허용 원본 공급/자동 소비 전환까지 유지한다. 다른 W01~W14 잔여는 통합 설계를 따른다.
로컬 검증/커밋과 master 반영·GitHub/Drive 배포를 구분한다. 이번에는 후자를 실행하지 않는다.
