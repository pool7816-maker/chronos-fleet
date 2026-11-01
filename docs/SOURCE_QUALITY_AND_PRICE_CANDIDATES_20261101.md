# W07 원천·가격 재고와 기존 QQQ 연구 후보 대조

2026-11-01 KST · 기준 개발 bb91582 · 별도 codex/manual-indicator-automation-design.
기존 가격일 분류·수집 연결·연구 receipt 검증을 재사용하는 읽기 도구를 추가했다.
실제 가격 수집/백필·원본 날짜 복구·충돌 해결·신선도 수치 채택·운영 반영은 아니다.

## 1. 구현

- source_quality_review.py: 호출자 소유 snapshot과 read_at, 명시 후보 bytes의 순수 검토.
  annex_sources의 제한된 430일 materialization capture와 annex_price_provenance.classify_price,
  source_delivery_review의 값/완료 run 연결을 그대로 사용한다.
- 가격 재고 창은 마지막 완료 XNYS 세션부터 달력 365일이다. 기존 inventory와 같은 세션/분류를 검사한다.
  전체 계좌 보유 기간의 필요 가격 결손이나 원본 진위 인증으로 확장하지 않는다.
- 저장 가격일당 단일 행, 같은 값 반복, 값 충돌, 기본 형식이 유효한 가격일의 행 부재를 나눈다.
  각 행 ID·hash·원래 날짜/값, 각 세션의 연결 행 목록을 private 결과에 보존한다.
  충돌 시 최근 행 하나를 고르거나 반복 행을 삭제하지 않는다.
- 날짜 미확인 행은 값/입력일이 후보와 같아도 연결하지 않는다. 날짜·기록 당시 확보 시각을 생성하지 않는다.
- 선택 후보는 기존 qqq_retrospective_research의 계획/receipt·CSV/provider hash·가격 의미·시각·세션 검사를 재사용한다.
  그 연구 계산의 성과는 사용하지 않고 close와 provider_adjusted_close만 수치 진단에 쓴다.
- 정확한 수치 비교와 Python round(value, 2) 진단을 분리한다. 현재 수집기의 저장 반올림과 같은 숫자 연산이다.
  둘째 자리 일치도 저장 행의 원래 공급자/조정 방식·일자·정확성을 인증하거나 충돌을 해제하지 않는다.
- snapshot 열/행/용량·가격 행 ID/QQQ 정체성을 제한한다. 가격 schema 미지원은 공백 1년으로 표시하지 않는다.
  수집 근거 schema 부족도 실제 최신 값 부재와 구분한다.

inspect_source_quality.py는 명시 CLI다. 기본 DB resolver는 zero-arg 설치 계약을 따르며,
구 retired 경로는 명시 경로와 resolve 후 모두 차단한다. 기존 파일 mode=ro/query_only/BEGIN·rollback/close만 사용한다.
후보는 --candidate-directory와 --expected-receipt-sha256를 함께 지정해야 읽는다.
파일/폴더 junction·symlink를 거절하고 4개 고정 파일의 크기·읽기 전후 변경을 검사한다.
디렉터리 자동 탐색·공급자 API·acquire 실행·새 수집 lease는 없다.

기본 stdout은 집계/상태/hash이며 가격/개인 경로·원문을 출력하지 않는다. 실패도 고정된 안전 오류다.
상세 결과는 --write-review의 명시 private/ignored 새 파일에만 쓰며 기존 파일은 덮지 않는다.
Streamlit/API/상담의 소비 계약이나 화면은 이번에 바꾸지 않았다.

## 2. 실제 읽기 결과 — 2026-11-01 20:22 KST

운영 chronos.local.json의 DB 경로·PRODUCTION/PRIMARY/API_ONLY와 SSD 파일을 대조했다.
같은 query_only transaction에서 schema_migrations 1~14, total_changes=0을 확인했다.
SQL authorizer는 읽기/조회·table_info/transaction만 허용했고 소켓은 차단했다.

이미 보관된 main의 승인 receipt 80815c04… 폴더 4개 파일만 읽었다. 새 확보/다운로드는 없다.
295세션, 실제 확보 2026-10-04T12:53:08.043715+00:00을 그대로 유지하며 파일 hash 전후 일치를 확인했다.
아래 숫자는 이 snapshot/요청 창의 재고이며 미래 현재값·장기 보유 가격 요구량이 아니다.

| 재고/대조 | 관측 | 해석 |
|---|---|---|
| 가격 재고 창 | 2025-10-30~완료 세션 2026-10-30, 252세션 | XNYS 완료 달력 기준 |
| 캡처한 저장 QQQ | 204행 | materialization capture 범위의 행 수 |
| 날짜 기본 형식 | 알려진 날짜 129행 / 미확인 75행 | 알려진 날짜도 원본·vintage 미인증 |
| 창 안 유효 가격일 | 단일 행 63일 / 같은 값 반복 21일 / 값 충돌 4일 | 반복/충돌은 미해결 상태 보존 |
| 유효 저장 날짜 행 없는 세션 | 164일 | 선택 연구 후보가 있는 163일과 후보도 없는 1일로 분리 |
| 후보도 없는 공백 | 2026-10-21 | 추가 확보/원본 검토 후보. 자동 수집/입력 승인 아님 |
| 저장·연구 겹침 | 69일 | 정확 수치 일치 1일, 값 또는 표현 차이 68일 |
| 둘째 자리 close 진단 | 69일 중 일부 저장 값 일치 68일 / 모든 저장 값 일치 64일 | 4일 충돌을 자동 해제하지 않음. 값 차이를 오류로 단정하지 않음 |
| adjusted close 둘째 자리 진단 | 일부 저장 값 일치 9일 | 원래 조정 방식 인증 아님 |
| 후보 범위 밖 | 20세션 | 기존 후보의 종료일 10/02 이후; 19일은 저장 날짜 행이 있고 1일은 없음 |
| NFCI/Indeed/HY | 완료 run의 값·관측일 연결 확인 | 공개 원문 값·최초 공표·vintage·현재 freshness 허용 인증 아님 |

원래 75행의 날짜·4일 충돌은 그대로다. 68일의 반올림 일치는 진단이며 가격을 교정한 결과가 아니다.
NFCI/Indeed 신선도 UNSET과 기존 HY·생산 기준은 바꾸지 않았다. 계좌 성과 coverage도 BLOCKED를 유지한다.
당시 공개/vintage·거래소 원문/브로커 원본·장기 bubble trace는 이번에 읽거나 인증하지 않았다.

## 3. 개인 증거와 재현

D:\chronos-data\record-rehearsals\20261101-source-quality-937c9027에 저장한다.
source-input.json, candidate-input.json, inspection.json이 같은 snapshot/기존 후보 원문이다.
최초 정확 수치 검토 source-quality-review.json과 반올림 진단 추가 source-quality-review-v2.json을 함께 보존한다.
둘은 같은 고정 입력·시각에 서로 다른 동결 소스로 만든 결과이며, 새 운영 DB를 반복 조회한 것이 아니다.
source-at-first-review / source-at-final-review, 독립 프로세스 재현·노트북·manifest가 내용을 결속한다.
처음 소켓 차단을 stdlib URI/ssl 초기화 전에 걸어 DB 접속 전 중단한 실패도 inspection에 구분했다.
인증 원문·설정 원문·USB 키는 복사하지 않았으며 기존 연구 파일/이전 증거/hash는 변경하지 않았다.

## 4. 검증과 다음 범위

관련 검사는 기존 inventory와의 창/분류 일치, 정확/반올림 비교와 의미 미인증,
미확인 날짜/충돌 보존, 후보 파일·receipt/시간/해시·변조·누락/크기/redirect,
schema/입력 한도·소유 transaction·CLI 읽기/안전 오류/기본 stdout·배타 출력으로 구성한다.
마지막 전체 compile·비 live pytest는 최종 소스/환경의 logs/validation receipt가 정본이다.
웹 소스/산출물은 변경하지 않았으며 동일 웹 전체 시험을 반복하지 않는다.

다음은 10/21 한 세션, 4일 충돌·75행 원래 날짜/가격 의미를 구분한 좁은 추가 근거 계획이다.
163일 후보가 있다는 이유로 운영 원본 날짜를 역채우거나 기존 값을 교체하지 않는다.
추가 수집/백필·원본 정정은 각각 원본 보존/실행 범위가 정해진 별도 작업이다.
공급자 최신 공개 근거/값·vintage와 신선도 정책의 미확정도 별도 검토한다.
전체 검증 후 로컬 커밋까지 진행한다. master/push/Drive·DB/설정/예약/알림·주문은 미적용이다.
