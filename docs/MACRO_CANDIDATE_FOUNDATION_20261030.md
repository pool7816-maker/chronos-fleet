# W04 / IA2 — 중앙 지표 사전·공통 읽기·AAII 후보 기반

후속 [IA3 실제 원본 부분 대조](AAII_SOURCE_REVIEW_20261030.md)에서 PC HTTP 403과
웹의 조사 종료일/게시일을 확인했다. 아래 미조회 표기는 IA2 시점이며 자동화 완료가 아니다.

기준 개발 커밋 `2d40680`, 사용자 “작업 시작” 후 별도 codex worktree 구현.
이 묶음은 **검증 전 후보 기반**이다. AAII 운영 자동화·수동 폼 종료 완료가 아니다.
실제 운영 수집·백필·DB/설정/예약·생산 경로 전환·배포는 하지 않았다.
원래 [상세 설계](PLATFORM_AUTOMATION_AND_INPUT_RETIREMENT_DESIGN_20261029.md)의 IA2이며
전체 잔여는 [통합 설계](PLATFORM_INTEGRATED_REMAINING_WORK_DESIGN_20261029.md)를 따른다.

## 1. 구현과 영향

| 변경 | 구현 | 유지·한계 |
|---|---|---|
| 중앙 사전 | `indicator_registry.py`의 immutable 정의 5개, 안정 키/단위/원본/모드/revision/편집 허용 여부 | 네 수동 항목 모두 MANUAL. 기존 임금만 AUTO_PRIMARY로 설명하며 실제 FRED 수집 경로 유지 |
| 호환 투영 | config의 수동 메타데이터·임금 FRED 설정, `manual_observations.INDICATORS`를 중앙 사전에서 파생 | 기존 네 키·API 표시 단위/범위 유지. AAII의 새 정본 단위는 %p, 기존 API의 % 표기는 호환 보존 |
| 설명 정비 | 잘못 고정된 ISM 수요일/금요일·FMS 셋째 화요일 안내를 원본 일정 확인 문구로 변경 | 공식 휴일/DST 달력 구현이나 기존 Streamlit 날짜 helper 개선 완료가 아님 |
| 공통 읽기 | `indicator_observations.read_effective_observation` 및 regime의 기존 네 수동 키 연결 | 같은 caller connection, 기존 최신 date≤as_of/수동 값 선택 보존. 새 TTL을 정하지 않음 |
| 후보 파서 | `collectors/aaii.py`의 정확한 HTML 표·명시 CSV export 스키마 | native `sentiment.xls`는 미지원. 소스/파서/기간 대조 전 후보만 생성 |
| 명시 네트워크 | `collectors/aaii_transport.py`의 고정 AAII 공개 주소 worker | collect_all/앱/API/MCP/예약에 미연결. 실제 worker로 원본을 확보하지 않았음 |
| 후보 파일 | `aaii_candidate.py` 로컬 계획·NEW private artifact·SHA 재검증·참고 대조 | canonical market/manual/receipt 테이블에 쓰지 않고 파생 판단·자동 승격 없음 |

기존 네 수동 지표의 범위/임계·F&G≤20/Bull-Bear≤-30/VIX≥30과 Yellow SCOUT 의미는 같다.
자동 주문 OFF, UNSET, 새 generation·자동 shadow·생산 전환과 300초 ACK도 그대로다.
방법론 §11/13, config·digest·THRESHOLDS와 대조했다. VIX/CFNAI/MMF를 원본 키에 치환하지 않았다.

## 2. 읽기·역사 호환

- resolver는 연결·transaction·DDL·쓰기·후보 파일 읽기·fetch를 만들지 않는다.
- MANUAL/AUTO_CANDIDATE는 기존 수동 최신 값만 읽는다. 후보/market 행이 수동 권위를 덮지 않는다.
- 날짜는 `recorded_date`다. 관측/발표/확보 시각으로 올리지 않으며 구조화 근거는 기존 audit/receipt reader에 남는다.
  이 단계 resolver의 `provenance_state=NOT_LOADED`는 근거가 없다는 인증이 아니다.
- 기존 유한 숫자는 TTL/새 범위 검사를 추가하지 않고 사용한다. NULL/비수치/비유한 값은 usable=false다.
- 미래 AUTO_PRIMARY는 현재 `AUTO_ROUTE_NOT_ACTIVATED`로 닫는다. 옛 수동 값으로 fallback하지 않는다.
  기존 임금의 FRED 소비까지 새 resolver로 옮긴 것은 아니다.
- 옛 명시 alias 조회는 regime의 기존 SQL 경로를 보존했다. 새 입력/사전에서는 임의 별칭을 승인하지 않는다.
- editable 목록과 영구 역사 메타데이터를 분리했으나 이번에는 UI/API 새 쓰기/정확 replay 계약을 변경하지 않았다.
  IA4에서 UI·서버 gate·자동 소비·근거 캡처를 같은 전환 단위로 마무리한다.
- 새 모듈은 정적 import로 연결해 runtime/source closure가 추적할 수 있게 했다.
  과거 capsule·receipt·원문·kit·hash는 수정하지 않았다.

## 3. 실제 원본 확인 범위와 날짜 문제

2026-10-30 웹 도구에서 AAII 공식 past results의 `Reported Date / Bullish / Neutral / Bearish` 표와
공식 `sentiment.xls` 다운로드 링크를 확인했다. 메인 설문 주소는 웹 도구에서 403이 있었고,
Excel 링크는 도구의 지원 형식 제한으로 읽지 못했다. 공개 표 읽기와 새 worker의 지속 성공은 구분한다.
실제 XLS bytes/스키마·무인 접근·이용 범위 인증은 아직이다.

공개 표 날짜는 `Oct 28`처럼 연도가 생략돼 있었다. 수집 시각/저작권 연도로 이를 채우지 않는다.
파서는 연도 없는 행에 명시 `reported_year`를 요구하고 CALLER_ASSERTED_YEAR로 표시한다.
연말→연초를 자동 역산하지 않는다. 전체 날짜가 있는 스키마는 원문 날짜를 사용한다.
`Reported Date`가 조사 종료일/발표일이라는 근거도 별도로 확인해야 한다.
지금은 observation_date/publication_at=null과 미확인 사유를 남긴다. 날짜와 숫자가 수동 행과 같아도
`compare_reference`는 REVIEW_REQUIRED/parity_certified=false다. 차이는 참고 숫자일 뿐이다.

## 4. 파서·전송·파일 안전성

- HTML은 정확한 제목·열 순서·단일 표를 요구한다. CSV는 명시 export이며 원본 XLS 자동 지원으로 표현하지 않는다.
- 2MiB/2,600행 상한, 0~100, 열/행 변형·중복/역순/미래 날짜·로그인/오류 문서를 검사한다.
- percent/fraction 단위를 명시한다. 크기로 추측하지 않는다. fraction은 소수 정밀도 표기가 필요하다.
  합계 허용 오차는 원래 표기 자릿수별 반올림 오차의 합이다. Bullish-Bearish는 Decimal 계산 후 %p로 반환한다.
- 네트워크는 공식 HTTPS origin/경로 한 곳만 허용한다. 같은 주소 redirect도 최대 1회다.
  다른 origin/경로/query/HTTP·로그인·403/429를 우회하거나 브라우저 세션/쿠키/인증을 복사하지 않는다.
- 연결 5초, 응답/읽기 최대 15초, I/O deadline 30초다. DNS/TLS가 OS 내부에서 지연될 수 있어
  별도 worker에 프로세스 timeout 40초를 둔다. 자동 재시도는 없다. TLS 검증을 끄지 않는다.
- 실패는 허용한 코드만 전달하고 raw body/stderr·명령·인증 원문을 오류에 싣지 않는다.
- 기본 CLI는 pin된 로컬 파일의 읽기 계획이다. `--fetch`는 `--apply`·HTML/percent·명시 연도가 필요하다.
  --apply 출력은 checkout의 ignored `logs/indicator_sources/AAII_CANDIDATE/` 아래 NEW private 경로로 제한한다.
- 파일 묶음은 source.bin/candidate.json/manifest.json이다. 독립 manifest SHA, 각 파일 SHA/크기,
  현재 파서의 재계산 일치와 링크/새 경로를 검사한다. 부분/실패 자료·기존 출력은 덮거나 자동 삭제하지 않는다.
  이 단계는 같은 parser/policy 버전의 후보 검증이며 미래 버전의 자동 재해석·역사 인증 기능은 아니다.

로컬 계획 예시: `aaii_candidate.py --source-file <절대 원본 경로> --expected-source-sha256 <검증 SHA> --retrieved-at <확보 ISO 시각> --schema HTML_REPORTED_V1 --reported-year <원문과 대조한 연도>`.
이 명령만으로 네트워크·artifact 저장·DB 발행을 하지 않는다. CSV export는 schema/scale을 명시한다.

## 5. 검증과 다음 완료 조건

신규 시험은 중앙 사전/별칭/호환 투영, 같은 readonly transaction, 기존 날짜 선택·TTL 보존,
후보 무영향·미승인 primary 차단, 합계/단위/날짜 변형, 원본/후보 변조, SHA 복원,
redirect/403/크기/부분 응답/프로세스 timeout, import 무쓰기·무연결·설정 무조회 등을 검사한다.
최종 전체 compile과 `pytest -m "not live_api"` 결과는 동일 source/environment의
`logs/validation/*/receipt.json`을 따른다. 실제 투자 자료·운영 DB·무인 worker 원본 수집 시험은 하지 않았다.

다음 IA3/IA4 조건은 **미완료**다.

1. 허용된 실제 원본과 native/HTML 형식·연도/조사기간/발표 시각 근거를 확정한다.
2. 최근·이전 원본 및 다음 자연 발표에서 후보의 날짜/단위/숫자·실패/지연·수정을 대조한다.
3. 기존 소비와 같은 입력 비교, 승인 freshness, 근거 캡처·실패 정책·복구 범위를 확정한다.
4. 지정 COLLECTOR/lease의 원자 발행, 검증된 첫 관측, 자동 consumer 전환을 준비한다.
5. 같은 배포에서 Streamlit·PC/모바일 폼·서버 새 수동 쓰기를 종료하고 역사·UUID replay는 보존한다.

ISM 두 항목·FMS는 허용된 원본 경로부터 별도로 확정한다. 임금은 이미 자동이며 삭제할 수동 폼이 없었다.

원본 참고: [AAII 공식 결과](https://www.aaii.com/sentimentsurvey/sent_results),
[공식 다운로드 안내](https://aaiiweb.atlassian.net/wiki/spaces/APS/pages/156663829/Sentiment+Survey),
[AAII 이용조건](https://www.aaii.com/privacy/tos).
