# W04 / IA3 부분 대조 — 실제 접근·날짜·정밀도

기준 개발 `812153e`, 2026-10-30 사용자 “다음 작업 시작” 후 진행했다.
**공식 웹 참고 자료는 대조했으나 PC의 무인 원본 수집 경로는 차단됐다. 자동 전환·폼 종료는 미완료다.**
이 결과는 [IA2 후보 기반](MACRO_CANDIDATE_FOUNDATION_20261030.md)의 후속이며,
전체 작업은 [통합 설계](PLATFORM_INTEGRATED_REMAINING_WORK_DESIGN_20261029.md)를 따른다.

## 1. 실제 요청과 자료 접근의 구분

| 확인 | 관찰 | 해석 |
|---|---|---|
| PC 익명 결과 페이지 GET | HTTP 403, 1회 | 기존 고정 origin/UA·TLS·시간 제한 경로로는 원본을 확보하지 못함 |
| 공식 안내의 sentiment.xls GET | HTTP 403, 별도 1회 | XLS bytes·native schema·원래 정밀도 미확인 |
| 웹 도구의 공식 main/past results·해설 | 최근 4주 날짜/비율 및 게시일 확인 | 웹 참고 대조이며 무인 collector 성공 증거가 아님 |
| 운영 수동 AAII 최근 5행 | mode=ro/query_only/같은 snapshot, 근거 상태 확인 | 원문·메모·인증/개인 자료를 Git에 복사하지 않음 |

같은 실패 요청을 반복하거나 UA 위장·로그인/쿠키·세션 복사·다른 IP/비공식 API로 우회하지 않았다.
공식 공개 Excel 링크 확인은 안내된 별도 원본 경로의 1회 검사이며, 차단 뒤 추가 자동 요청은 중단했다.
이 PC/시각/요청 방식의 관찰을 AAII의 모든 접근이 불가능하다는 결론으로 넓히지 않는다.

운영 설정 경로와 실제 DB 경로를 대조했다. DB v14 권위는 `schema_migrations`의 연속 1~14다.
`PRAGMA user_version`은 이 저장소의 migration 버전 권위가 아니므로 그 값으로 v0/미이관을 주장하지 않는다.
운영 DB·원장·설정·예약·기존 private 증거는 수정하지 않았다.

## 2. 새로 확인한 날짜 의미

공식 main은 최근 결과를 **Week Ending** 전체 날짜로 표시하며, 같은 비율이 past results의
연도 없는 Reported Date 행과 대응한다. 확인한 표본은 종료 주 2026-10-07/14/21/28의 4개다.
공식 자료는 목요일~수요일 ET 조사와 목요일 발표를 설명한다.
최신 종료 주는 10/28, 공식 해설 게시일은 10/29다. 이전 주는 10/21과 10/22다.
일반 일정·날짜를 실제 발표 시각으로 만들어 저장하지 않는다. publication_at은 미확인이다.

공식 해설의 게시일과 AAII의 별도 재게시 서비스 날짜도 다를 수 있다.
같은 숫자를 찾았다는 이유로 재게시 날짜를 원래 발표 시각으로 쓰지 않는다.
새 자연 발표를 연속 관측한 것은 아니므로 4주 참고 표본을 자연 발표 운영 대조 완료로 세지 않는다.

## 3. 수동 기준점과 반올림 문제

최근 5행은 이 단계에서 조회한 표본이다. 전체 수동 이력의 완전성 인증이 아니다.
기존 행의 기록일만으로 조사 종료일/발표일을 확정하지 않았다. 읽은 구조화 근거에서 원본 조사기간을
인증할 수 없었고, 원장 행·memo·provenance를 소급 수정하지 않았다.

표본 중 1건은 공식 해설 게시일과 기록일이 우연히 같아 가정하의 수치 대조를 할 수 있었다.
차이는 표시 비율의 반올림 한계 안이지만 **같은 기간·같은 원본·원래 정밀도의 일치 인증은 아니다.**
나머지 표본을 다른 조사 주에 임의 연결하지 않았다.

공식 표가 각 비율을 소수 첫째 자리로 표시하면 각 성분 오차의 한계는 0.05%p,
두 성분의 차이에는 보수적인 0.10%p 한계가 있다. 이는 필요 범위 검사이지 실제 오차 추정이 아니다.
범위 안이라는 이유로 exact parity나 통계적 허용 임계값을 승인하지 않는다.
웹의 반올림된 값으로 더 정밀한 기존 기록을 덮지 않는다. XLS 원래 정밀도는 접근 차단으로 미확인이다.

## 4. 구현·검증

`aaii_source_review.py`는 네트워크/DB/파일 I/O 없는 참고 대조 모듈이다.

- 명시 종료 주·게시일, 표본의 중복/역순/미래일·비율 합계·단위를 검사한다.
- 서버의 현재 행과 일치하는 사용자 선언 조사기간과 단순 기록일/게시일 일치를 구분한다.
- 기존 감사 상태가 CURRENT_ROW_CHANGED이면 선언 기간으로 승격하지 않는다.
- Decimal로 표시 spread와 성분별 반올림 한계를 계산한다. exact parity는 항상 미인증이다.
- 실제 PC 접근 증거와 웹 검토 전사를 분리하고, 차단·자연 발표/원래 정밀도·freshness 잔여를 반환한다.
- 모든 결과는 참고 검토다. 자동 전환 허용·canonical write는 false이며 운영 모드/임계/주문을 바꾸지 않는다.

새 시험은 시각 추정/날짜 혼동, 반올림 범위의 과잉 해석, 변조된 감사 상태, 비율/날짜/HTTP 증거 오류를 다룬다.
최종 전체 compile 및 `pytest -m "not live_api"`는 동일 source/environment의 validation receipt를 따른다.
실제 원본 요청 2건과 readonly 대조 증거는 별도의 private 운영 검증 기록이며 합성 pytest로 대체하지 않는다.

## 5. 개인 증거·재현과 잔여

새 전용 증거는 `D:\chronos-data\record-rehearsals\20261030-aaii-candidate-*`에 보존한다.
부모 폴더 ACL은 바꾸지 않았고 새 증거 폴더에만 보호 ACL을 적용했다.
요청 코드/응답 상태, migration 권위 확인, 수동 읽기 표본, WEB_REVIEWED_TRANSCRIPTION 4주,
source-review/summary JSON, 재현 Python과 `source-review.ipynb`를 보관한다.
웹 전사를 HTTP 다운로드 원문으로 표시하지 않으며 실패한 원본의 SHA를 만들어내지 않는다.
과거 ZIP/capsule/kit/hash와 실패 증거를 덮거나 삭제하지 않는다.

남은 조건:

1. 허용된 기계 판독 원본 경로 또는 사용자가 적법하게 확보한 공식 파일 경로 확정.
   계정/유료 구독·메일 신규 등록·새 공급자 계약을 자동으로 만들지 않는다.
2. 실제 원본의 native schema·정밀도와 과거 수동 조사기간 근거 대조.
3. 다음 자연 발표의 후보 확보·지연/실패·수정 확인과 freshness 결정.
4. COLLECTOR/lease 발행·자동 consumer/근거 캡처/복구 범위 검증 후 같은 배포에서 UI/API 입력 종료.

이 대기 동안 W06/W07의 계좌 성과/원천 근거 작업은 독립적으로 진행할 수 있다.
완료한 이관·봇 연결/수신·기존 상담·재부팅·같은 복원 시험을 다시 열지 않는다.

원본: [AAII 설문·조사 방법](https://www.aaii.com/sentimentsurvey),
[과거 결과](https://www.aaii.com/sentimentsurvey/sent_results),
[10/29 공식 해설](https://www.aaii.com/latest/article/559345-aaii-sentiment-survey-pessimism-drops),
[10/22 공식 해설](https://www.aaii.com/latest/article/556561-aaii-sentiment-survey-pessimism-pushes-on),
[10/08 공식 해설](https://www.aaii.com/latest/article/550906-aaii-sentiment-survey-pessimism-plummets).
