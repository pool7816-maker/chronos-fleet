# Phase 91 — 새 기업 분석 파일의 연결 검증과 기존 자료 보존

기준일: 2026-09-11 KST. 사용자는 별도 ChatGPT 기업 분석 프로젝트에서 파일을 생성한 뒤
직접 Google Drive에 저장한다고 확인했다. 이번 범위는 기존 자료를 참고 가능하게 유지하고,
WMT 원인 근거를 조사하며 **새 산출물부터** 기초파일 연결을 검증하는 것이다.

## 1. WMT·CRWD: 확인 사실과 아직 모르는 것

- WMT 예측 원본과 REV1의 `input_cardB_hash`는 모두
  `f02087e1bd3246a5fc4bf96a45da2090bc9d0f080c68dca1fe54644b91303a0f`다.
- 현재 로컬 미러 `WMT_cardB_20260828.json`의 파일 bytes SHA-256은
  `528924d940b9198c31e64b9cb1975f4c831f43c6122fad360334dc916add01e4`다.
  앞선 BOM·개행·JSON 정렬/들여쓰기 등 147가지 표현 대조에서도 일치하지 않았다.
- 기초일은 8월 28일로 일치하며 현재 결정·상태·모델 검토의 예측 ID는 REV1과 연결된다.
  이것은 기초파일 hash 일치나 분석 내용의 정확성을 뜻하지 않는다.
- Drive 폴더 목록은 WMT 파일 14개를 반환했다. 검색 결과는 JSON을 누락했으므로
  검색 결과만으로 파일 부재를 판정하지 않았다.
- [WMT 기초파일](https://drive.google.com/file/d/1fvoeV_axuw0sybYvoTeRT1LX2TliOeO6/view),
  예측 원본(`15T30VARRMV12m20K5gj3mDI1YSPn4NMm`), REV1
  (`1KWDT8oieDWLv5y3RkvbelVybUgBA4rul`), 포인터
  (`1Hwa1U46ltSGd8pr_YYLHQkTmIrFNww7i`)의 버전 조회는 각각 현재 1개,
  `previousRevisionId=null`이었다. 조회 가능한 이전 입력 파일은 찾지 못했다.
  수정 시각만으로 업로드 전후 편집 순서를 추정하지 않는다.
- 연결 도구의 기초파일 버전 본문 읽기는 JSON MIME 미지원 오류였다. 클라우드 원본
  bytes의 SHA를 별도로 확인했다고 주장하지 않는다. 이전 버전이 조회되지 않는다고
  파일이 한 번도 바뀌지 않았다는 뜻도 아니다.
- 현재 `01. 기업 분석 폼`의 v2.5.3 Markdown 검색에서는 Forecast 지침의
  `"input_cardB_hash": ""` 자리만 확인됐으며 해시 알고리즘·실제 파일 계산·최종 저장 순서의
  명시 규칙을 찾지 못했다. 이는 **재발 방지 규칙의 공백**이지 WMT 불일치의 원인 확정은 아니다.
- CRWD는 기초파일이 있지만 최신 예측파일에 해시가 없다. 이전 분석 참조와 현재 예측 ID
  연결은 별도 검사한다. 기존 날짜 모호성·QA 상태 경고도 보존한다.

정확한 WMT 원인을 더 밝히려면 당시 ChatGPT에서 받은 원본 묶음이나 실제 해시 계산 코드가
필요하다. 과거 다른 입력, 다른 계산 범위/직렬화, 잘못 기록된 해시 중 하나로 단정하지 않는다.
기존 WMT·CRWD 파일·해시·Drive 폼은 변경하지 않았다.

## 2. 구현한 최소 연결 계약

`company_research_integrity.py`는 표준 Python만 사용하는 독립 파일이다. API·네트워크·DB
접근과 import 시 쓰기가 없으며 어드바이저 도구로 노출하지 않는다.

- 기본 CLI는 검증만 수행한다. `publish_new(..., confirm_new=True)` 또는
  `--publish-new`가 명시적 새 파일 생성 경계다.
- 실제 오늘(KST)의 새 미동결 초안만 받는다. 과거 날짜·동결 파일·이미 해시/참조가 있는
  파일을 재봉인하지 않으며 입력 파일과 기존 출력 폴더를 덮어쓰지 않는다.
- 기초파일 원본 bytes를 새 폴더에 그대로 복사한다. 새 예측파일에는
  `chronos.card_b_link.v1` / `SHA256_FILE_BYTES`, 정확한 파일명·크기·SHA·티커·기준일을
  `input_cardB_ref`로 기록하고 기존 `input_cardB_hash`에도 같은 SHA를 넣는다.
- 중복 JSON 키·비유한 수·날짜 충돌·티커 차이·입력 변경·기존 출력 폴더를 거부한다.
  실패 시 새 폴더의 `INCOMPLETE_DO_NOT_UPLOAD.txt`를 남기며 원본은 보존한다.
- 출력된 두 파일을 다시 읽어 검증한 뒤에만 `LINK_VERIFIED`를 반환한다.
- 읽기 카탈로그는 명시 참조를 이미 발견한 후보 안에서만 찾고 원본 bytes를 다시 검사한다.
  성공은 `DECLARED_LINK_VERIFIED`, 불일치는 `DECLARED_LINK_INVALID`다. 미지원 계약이나
  잘못된 새 참조를 기존 hash 검사로 우회해 성공시키지 않는다.
- 조회 후 연결된 파일이 바뀌면 본문 읽기도 `RECORD_CHANGED`로 닫는다. 기존 파일은
  hash 미검증/미제공 경고와 참고 가능 상태를 유지한다.

**검증 범위는 최종 산출물의 기초파일 연결뿐이다.** 해시는 전자서명, 모델이 실제 추론에
사용했다는 증명, 재무 계산·전망·전체 출처 QA 또는 주문 권한이 아니다. 묶음은 계속
`PARTIAL`이며 원문 QA 자기보고를 검증 성공으로 승격하지 않는다. 날짜/필드를 바꿔 과거
분석을 새 초안이라고 속이는 호출자까지 프로그램이 입증할 수는 없다.

## 3. 사용자가 한 번 적용할 부분 — 아직 미설정

실제 기업 분석 ChatGPT 프로젝트에 다음 두 파일을 추가한다.

1. `company_research_integrity.py`
2. `config/company-research/PROJECT_INTEGRITY_ADDENDUM.md`

보조 지침의 「한 번만 설정」 문장을 기존 프로젝트 지침 끝에 덧붙인다. 기존 기업 분석
지침을 교체하지 않는다. 이후 실제 Python 실행 결과가 있을 때만 검증 성공을 표시하고,
다운로드한 파일은 이전처럼 Drive 기업 폴더에 그대로 저장한다. 새 API 키는 필요 없다.

이번에는 프로젝트 설정을 직접 변경하거나 사용자의 다음 실제 생성 결과까지 검증하지
않았다. 지침 파일을 Drive에 저장하는 것만으로 적용 완료가 되지 않는다. 프로젝트 자료와
지침의 역할은 [OpenAI 안내](https://learn.chatgpt.com/docs/projects), Python 재사용과
원본/산출물 분리는 [재현 가능한 분석 안내](https://learn.chatgpt.com/use-cases/datasets-and-reports)를
참고했다. 실제 Python 실행 가능 여부는 해당 프로젝트 대화에서 확인해야 한다.

## 4. 검증 결과와 배포 경계

- Python 전체 compile: **319개 통과**.
- `pytest -m "not live_api"`: **1,666 passed / 17 deselected**.
- 생성 도구·연결·카탈로그 집중 회귀: **76 passed**. 새 산출물→실제 카탈로그 자동 연결,
  이후 파일 변경, 구 자료 참고 유지, 잘못된 명시 계약의 우회 차단을 포함한다.
- 실제 읽기 전용 stdio: **14개 도구, 패킷 결속 정상**. 시장 3개 AVAILABLE,
  WMT 선택 10개와 CRWD 선택 11개의 첫 본문 부분을 읽었다. 기업 묶음 PARTIAL,
  WMT hash 미검증·CRWD hash 미제공 및 기존 날짜/QA 경고를 그대로 확인했다.
  전체 문서 의미 검증이나 실제 AI 답변 품질 검증은 아니다.
- 투자 수치·회계·운영 DB·전략·주문 권한·본체 메뉴는 변경하지 않았다.
- 로컬 구현 단계다. 외부 `D:\chronos-advisor` 설치, 실제 ChatGPT 생산 프로젝트 설정,
  GitHub push와 Drive 인수인계 미러 갱신은 하지 않았다.
- 전체 분리의 방법론/개인 일지/외부 저장 분석/세금·성과·시점 정합·비AI 기능 이전과
  설치 후 실응답 검증은 `docs/TODO_NEXT.md`의 후속 범위다.
