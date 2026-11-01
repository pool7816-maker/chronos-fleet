# ISM·FMS 원문 입력 보조 — 2026-11-01

기준 개발 커밋 b9bda3e, 같은 codex/manual-indicator-automation-design worktree의 W04 후속이다.
명시 선택한 원문의 월간 현재값을 검토하고 기존 수동 입력을 돕는다.
자동 원본 수집·공급자 이용 권한 인증·AUTO_PRIMARY 전환·수동 폼 종료·운영 배포는 아니다.

## 1. 공급경로 재검토

2026-11-01 공식 문서의 공개 설명을 읽었다. 공급자 계정·키·실제 데이터 API는 사용하지 않았다.

| 대상 | 확인한 공식 근거 | 현재 판정 |
|---|---|---|
| ISM 제조·서비스 | [ISM 이용조건](https://www.ismworld.org/footer/terms-of-use/) §2.2의 자동 수집 제한 | 공식 웹 페이지의 무인 긁기를 구현하지 않음. 허가된 공급경로가 필요 |
| 공급자 API 후보 | [Trading Economics 인증 설명](https://docs.tradingeconomics.com/get_started/)은 플랜 가입과 키를 안내하며 [가격 안내](https://tradingeconomics.com/api/pricing.aspx)는 유료 플랜을 제시 | API라는 경로는 존재하나 사용자 계약·두 ISM 시리즈의 실제 제공/시점/이용 범위는 미검증. 가입·결제·API 호출 없음 |
| BofA FMS | [BofA Global Research 공식 소개](https://business.bofa.com/en-us/content/global-research-about.html)는 고객용 독점 연구와 월간 Global Fund Manager Survey를 설명 | 이 공개 설명에서 무료 원본 수치 API는 확인하지 못함. 모든 공급자의 API 부재를 증명한 것은 아님 |

AAII의 기존 403과 공식 보유 원본 없음은 이전 조사 결과다. 같은 요청·보관 여부 질문을 반복하지 않았다.
VIX/CFNAI/MMF를 원본 지표의 기존 키로 치환하지 않는다. 임금의 기존 FRED 자동 경로는 유지한다.
원문 입력 보조도 사용자가 이용할 수 있는 원문을 선택하는 경로이며 공급자 이용 권한을 대신 인증하지 않는다.

## 2. 순수 검토 계약

manual_source_review.py의 chronos.manual_source_review.v1은 다음 입력만 받는다.

- 중앙 사전의 정확한 ISM_MANUFACTURING / ISM_SERVICES / BofA_FMS_CASH 키
- 사용자가 선택한 텍스트, 그 UTF-8 bytes의 SHA256, 명시 선택한 YYYY-MM
- 호출자가 전달하는 현재 기준일. 순수 함수는 파일·시계·DB·네트워크를 읽지 않음

원문 최대 32,768 bytes, 400줄, 줄당 2,000자다. 제어 문자·잘못된 Unicode·해시 불일치·미래 대상월은 거절한다.
PMI 헤드라인 또는 현금 비중의 현재값 문장과 ISM / BofA Global Fund Manager Survey 표기가 필요하다.
지표 앞 또는 공백으로 끊기지 않은 직전 두 줄의 명시 연도·월만 사용한다.
사용자가 고른 월로 원문에 없는 연도·기간을 채우지 않는다. 일자가 있는 발표일을 대상월로 바꾸지 않는다.

예상/전월/순비중/응답자 비율 문장, 제조·서비스 혼동, S&P/지역 FMS 혼동, 여러 기간·후보,
퍼센트포인트와 퍼센트의 혼동을 적용 가능한 후보로 만들지 않는다.
영문 registered/was/colon 및 일부 한글 현재값 표기만 지원한다. 범용 자연어·PDF·이미지/OCR·HTML 파서는 아니다.
지원하지 않는 표현은 직접 입력으로 남는다. 숫자 크기로 단위를 추측하거나 0~1을 백분율로 변환하지 않는다.

단일 후보에는 수치·단위·대상월·원문 행·관련 발췌·해시를 결속한다.
정확 관측일·발표·확보 시각은 null이고 원천 진위 인증은 false다.
전체 원문을 보관/인증한 결과가 아니며 선택 텍스트 해시는 원본 PDF/보고서 파일 해시와 다르다.

다음은 모두 **합성 검증 문장**이며 실제 발표 수치로 사용하지 않는다.

```text
October 2026 ISM Manufacturing PMI: 48.9
```

```text
October 2026 BofA Global Fund Manager Survey
Average cash balances fell to 4.2% from 4.3%.
```

## 3. PC·모바일과 Streamlit

공통 앱의 수동 관측값 관리에서 대상/기록일 조회 후 원문 입력 보조를 연다.
사용자가 대상월·원문을 입력하고 분석 버튼을 눌러야 요청한다. 로드/rerun/조회에 수집·쓰기는 없다.
후보가 보여도 기존 수치를 바로 바꾸지 않는다. 대상월·현재값·단위 확인을 체크하고 적용해야 입력란에 넣는다.
원문 변경 시 후보·체크·기존 저장 preview를 폐기한다. 이전 저장 행의 관측/발표/확보 시각은 새 월간 값에 승계하지 않는다.
대상월은 기존 기록 기준일의 월 이후를 선택할 수 없으며, 월말을 가짜 관측일로 생성하지 않는다.

발췌·월·해시·후보 수치는 기존 provenance.source_ref에 사용자 선택 근거로 넣는다.
기존 provenance.unknown_reason에 정확 날짜/시각·진위 미인증을 남기며 사용자가 알려진 근거를 직접 보완할 수 있다.
이후 기존 변경 전후 preview → 사용자 확인 → CAS/ACK/원자 감사·receipt 저장 경로를 사용한다.
원문 분석이나 후보 적용은 저장이 아니며 새 writer·별도 DB 테이블/이관은 추가하지 않았다.
기존 USER_DECLARED_NOT_SOURCE_VERIFIED 의미와 정확 UUID replay를 보존한다.

POST /api/v1/manual-source-preview는 본인 proxy 신원·loopback·Host·같은 Origin·JSON·확인 헤더를 검사한다.
일반 요청과 같은 65,536 bytes/10초 수신 한도·중복 JSON/비유한 상수 거절·no-store를 공유한다.
조회성 검토라 writes_enabled=false에서도 허용하지만 금융 저장 권한을 만들거나 ACK를 호출하지 않는다.
분석은 본인 서버 내부이며 외부 API/AI·파일 경로·DB 접근은 없다. 선택 원문은 브라우저 저장소에 보관하지 않는다.
실제 수동 저장을 사용자가 확인한 뒤에는 기존 미확인 요청 복구 계약이 적용된다.

Streamlit에는 동일 순수 검토 패널을 추가했다. 지표/월 추천값은 자동 선택하지 않는다.
API_ONLY를 따라 분석·표시만 하고 금융 쓰기를 추가하지 않는다. 저장은 공통 앱의 같은 보조/기존 기록 경로를 안내한다.
네 수동 폼은 유지하며 ‘영구 수동/자동화 불가’ 문구를 ‘원본 자동화 검증 전 수동 유지’로 정리했다.

## 4. 증권사 원본 없음 반영

최신 사용자 답변은 실제 입출금·초기 잔고 증권사 **별도 원본 없음**이다.
이는 사용자 보고이며 전체 경로에 원본이 없다는 독립 증명은 아니다. 같은 보관 여부/파일명 검색을 반복하지 않는다.
과거 역산 입금 130행·충돌 5행, Git literal 일치는 실제 외부 흐름·초기 자본으로 정규화하지 않는다.
과거 전체 계좌 성과는 미검증·운영 연결 보류다.
향후 실제 날짜의 보유/현금·이후 흐름/비용 등이 확인될 때 그 기준일부터 성과를 쌓는 기능이 후속 방향이다.
이번에는 실제 기준점·금융 사실을 만들거나 기존 원장을 정정하지 않았다.
기존 private 추가 기록·실패/검증 receipt·manifest/hash는 그대로 보존한다.

## 5. 검증과 잔여

순수 parser의 기간/단위/예상·과거/복수 후보/해시·크기 경계, I/O 차단을 검사한다.
본인·Origin/JSON·쓰기 OFF 검토와 기존 감사/정확 replay의 연결은 임시 fixture만 사용한다.
Streamlit 명시 분석과 PC/모바일 합성 UI의 확인 전 적용 차단·원문 변경 무효화·레이아웃을 확인한다.
웹 검사 47개와 빌드를 통과했다. 합성 UI는 320/390/1360px에서 가로 넘침 없이 표시됐으며,
각 화면의 명시 분석·저장 전 preview만 호출했다. 운영 요청/금융 저장 POST는 0이었다.
화면 증거는 logs/manual-source-ui/runs/2026-11-01T10-55-33-612Z에 보관했다.
최종 전체 Python compile·비 live pytest는 동일 최종 소스/환경의 logs/validation receipt가 정본이다.

실제 사용자 원문·새 자연 발표의 정밀도/기간 대조는 아직 없다. 원본 무인 공급·COLLECTOR 발행·공통 자동 소비·
지표별 AUTO_PRIMARY와 양쪽 UI/API의 일반 수동 저장 종료는 후속이다.
W01 예약 적용·W02 실제 운영 적용·W07 원천 품질도 별도 잔여이며 이 변경은 그 운영 권한을 실행하지 않았다.
전체 검증 후 로컬 커밋까지만 진행한다. master/push/Drive 반영·운영 서버/예약/수집/알림은 미적용이다.
