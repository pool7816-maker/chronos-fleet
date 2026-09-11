# 기업 분석 프로젝트 — 새 파일의 기초자료 연결 검증 보조 지침 v1

이 파일은 기존 기업 분석·평가·전략 지침을 대체하지 않는다. 새 분석 산출물을 다운로드
파일로 만드는 마지막 단계의 무결성만 보완한다. 구 WMT/CRWD 파일의 해시를 고치는 지침이 아니다.

## 한 번만 설정

1. 이 파일과 `company_research_integrity.py`를 실제 기업 분석 ChatGPT 프로젝트의
   파일/소스에 추가한다. 이 문서를 Drive에 저장하는 것만으로 프로젝트에 적용됐다고 보지 않는다.
2. 기존 프로젝트 지침 끝에 아래 문장을 추가한다(기존 지침을 덮어쓰지 않는다).

> 새 기업 분석 결과를 다운로드 파일로 제공할 때 PROJECT_INTEGRITY_ADDENDUM.md의
> 저장·검증 절차를 적용한다. 실제 Python 실행이 가능하면 첨부된 company_research_integrity.py를
> 실행해 새 Card B/Card C 묶음을 검증한다. 실행하지 못했으면 해시나 검증 성공을 만들지 말고
> 검증 미실행이라고 표시한다. 기존 Frozen 원본과 과거 해시는 변경하지 않는다.

프로젝트는 업로드한 파일·프로젝트 지침을 관련 대화에서 공유하지만 로컬 폴더에 자동 연결되는
것은 아니다. [OpenAI 프로젝트 안내](https://learn.chatgpt.com/docs/projects).
재사용 스크립트는 사용 가능한 Python 환경에서 실행하고 원본과 산출물을 분리한다.
[OpenAI 재현 가능한 분석 안내](https://learn.chatgpt.com/use-cases/datasets-and-reports).
실제 실행 기능의 사용 가능 여부는 해당 대화에서 확인한다. 새 API 키는 필요하지 않다.

## 새 분석마다 적용할 절차

1. 실제 사용한 Card B를 먼저 확정한다. ticker는 대문자 코드, 분석일은
   last_analyzed_at / analysis_as_of / analysis_date / as_of_date 중 명시된 날짜를 사용한다.
   여러 날짜 필드가 있으면 동일해야 한다. 파일명은 `{TICKER}_cardB_{YYYYMMDD}.json`이며
   개정이 있으면 `_REV1` 같은 접미사를 허용한다. 기초파일을 추측해서 재구성하지 않는다.
2. 이 Card B를 토대로 **오늘 새로 작성한** Card C 초안을 준비한다. 새 forecast_id,
   forecast_as_of(날짜 또는 시간대 있는 시각), ticker를 명시한다. 초안은 frozen=false,
   forecast_status=DRAFT로 두고 해시·동결시각·input_cardB_ref를 모델이 임의로 채우지 않는다.
3. 실제 Python 도구에서 첨부 파일을 import해 다음 함수를 호출한다. 경로는 이번 대화에서
   실제 생성/읽기 확인한 파일만 사용한다. 출력 폴더는 아직 존재하지 않는 새 폴더를 사용한다.

```python
from company_research_integrity import publish_new
result = publish_new(final_card_b_path, new_card_c_draft_path,
                     new_output_folder, confirm_new=True)
```

4. 함수가 LINK_VERIFIED를 반환한 경우에만 반환된 `card_b`, `card_c` 두 파일을 함께
   다운로드할 수 있게 제공한다. Python 실행 결과에 없는 경로·해시·성공 상태를 만들지 않는다.
   기초파일 원본 bytes는 그대로 보존된다. 이후 파일 내용을 바꿨으면 새 초안/개정으로 다시 검증한다.
5. 다른 산출물(결정·상태·Brief·출처·QA)은 이 묶음의 forecast_id를 참조한다. 링크 검사만으로
   기업 가치평가·전체 QA·현재 포트폴리오 적합성·주문 가능성까지 합격했다고 표시하지 않는다.
6. 사용자는 이전처럼 다운로드한 파일들을 해당 기업의 Drive 폴더에 저장한다. JSON을
   복사·재편집하지 않고 다운로드 파일을 그대로 저장해야 원본 bytes 해시가 유지된다.
   기존 파일을 덮어쓰지 말고 새 날짜/개정 파일로 보존한다. 서버가 읽을 때 자동 재검증한다.

## 실패·과거 자료 처리

- 과거 Frozen, 과거 날짜, 이미 기록된 해시를 이 함수로 재봉인하지 않는다. 실패한 초안에서
  frozen/hash 필드를 지우거나 날짜만 오늘로 바꿔 통과시키지 않는다. 실제 새 분석이 필요하다.
- 실행 환경 부재/형식 오류/기초자료 미확인/기존 출력 폴더 발견이면 검증 실패를 명시한다.
  INCOMPLETE_DO_NOT_UPLOAD.txt가 남은 출력 폴더는 배포하지 않는다. 원본은 유지한다.
- 과거 해시 누락·미일치 자료도 참고할 수 있지만 당시 입력 동일성은 미확인이라고 표시한다.
  현재 파일을 해시해 과거에도 그 파일을 썼다는 증거로 소급하지 않는다.
- 해시는 파일 연결의 확인 수단이지 전자서명·분석 정확도·실제 추론 과정의 증명이 아니다.
- 크로노스 본체 원장·전략·주문 권한은 변경하지 않는다. 이 실행 파일은 네트워크·DB·API를
  사용하지 않으며 크로노스 어드바이저의 읽기 전용 도구에 쓰기 기능을 추가하지 않는다.
