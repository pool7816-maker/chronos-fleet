# Phase 110 — 월간 검토 자료와 ETF 읽기 경로 (1차 묶음)

구현일: 2026-10-01. 별도 `codex/review-bundle-v1` 브랜치에서 구현·검증한다.
이 문서는 구현 계약이며 운영 배포·수집·외부 전송·DB migration·주문 승인이 아니다.
최초 구현에서는 운영 DB/Drive 파일/별도 상담 배포 폴더를 변경하지 않았다.
2026-10-01 사용자 배포 승인 후 `57f0b9d`를 master에 fast-forward하고 GitHub push와
Drive 인수인계 미러 apply/check를 완료했다. 별도 상담 AGENTS는 이전 정본과 일치를 확인한 뒤
백업·원자 교체했다. 운영 DB는 읽기 전용 status로 버전 7/7을 확인했으며 변경하지 않았다.

## 사용할 수 있는 것

- 본체 **투자 일지·리뷰 → 월간 검토 자료 묶음 → 검토 자료 만들기**.
  사용자가 버튼을 눌렀을 때만 DB를 읽고 메모리에서 ZIP을 준비한다.
  만들기 실패 시 직전 성공 다운로드를 지운다. rerun은 재수집·재계산하지 않는다.
  생성 시각과 시장 저장일을 표시하며 다운로드는 사용자가 선택한다.
- ZIP에는 `manifest.json`, `market.json`, `market_history.jsonl`,
  `portfolio.json`, `research_context.json`, 네 종류의 사람용 TXT가 있다.
  일지/기업/ETF 원문 전체를 복사하거나 다른 AI로 자동 전송하지 않는다.
- 기존 MCP 14개를 유지하면서 `chronos_query_records(kind="ETF_ANALYSIS", ticker="QQQ", cadence="daily")`
  및 `chronos_read_record`로 ETF 연구 결과를 읽는다. ticker는 실제 자료의 것을 지정한다.
- 주제 코드 정본은 `research_topics.py`다. 판단/기간 변화/위험/행동/회고 외에
  기회, 배치, 과정·결과, 선택권, 단계·제약을 일지 발췌와 MCP 절 선택에서 함께 쓴다.
  기존 내부 별칭 current_assessment→assessment, action_conditions→actions를 보존한다.
  주·월·분기 기본 각 1개는 바꾸지 않는다.

## 자료 묶음 계약

`chronos.review_bundle.v1`는 **생성 시점의 연구 참고 자료**다.
정확한 주문은 여전히 최신 DecisionPacket·canonical plan·사용자 승인이 필요하다.

`review_bundle.read_snapshot`은 기존 DB를 `mode=ro`와 `query_only`로 열고 한
읽기 트랜잭션을 유지한다. 시장 값과 indicator_meta, 거래 revision, 권위 포트폴리오,
현금 원장/대사, 저장 정책, 사용자 제약, 위성 집중그룹이 같은 연결을 사용한다.
schema가 부족하면 생성 실패이며 DDL·bootstrap·migration·네트워크 폴백을 하지 않는다.
이력은 기본 400일, 최대 3660일/50000행이며 초과하면 실패한다.

포트폴리오는 기존 현금 회계와 공통 정책 투영을 재사용한다. 현금 포함 총액,
USD 현금·SGOV·CASH_EQUIV를 따로 표시한다. QQQM+위성 통합 버킷과 자산별
목표/Soft/Hard/유효 Cap/검토 방향은 정본 계산을 따른다. 위성별 가상 목표와
저장된 legacy 목표를 가져오지 않는다. 권위/dirty/회계 실패면 비중 표를 보류한다.

시장 값에는 저장일·관측일·확보 시각·원천/시리즈·단위·수집 run·파생 버전을 둔다.
공개 가능 시각은 DB에 없으므로 available_at=null이며 과거 최초 공개 시각을 소급하지 않는다.
최근 저장일의 누락 값은 null/NA로 표시하고, 마지막 유효 값은 별도 last_valid로 둔다.
현재 결측을 과거 값으로 채우지 않는다. 기록된 버퍼 상태는 값·lineage·기준일
검사를 통과하고 같은 저장일일 때만 종속 상태에 표시한다. SKEW 고정 임계를 다시 적용하지 않는다.

신선도 제한은 기존 DATA_QUALITY의 critical/core별 평일 허용 범위를 재사용한다.
등록되지 않은 지표의 한계·단위·주기는 UNSET/미확인으로 표시한다. 월간 샴 룰의
50평일 한계를 일간 한계로 바꾸지 않는다. 이는 기준일 검사이며 flatline/원천 진위/
전체 생산 데이터 품질 재검사 인증이 아니다. 선택 원천의 결측 때문에 다른 지표의
유효 근거를 모두 지우지 않는다. 생산 정책/거시 검토/그림자 배치를 별도 공간에 두며
저장 상태를 최신 실행 상태로 인증하지 않는다. 그림자 배치는 이번에 새 계산하지 않는다.

manifest는 코드 revision, 작업 폴더 수정 여부, 설정·방법론·다이제스트·임계표의 SHA256,
정책/포트폴리오/시장 기준일, 거래 revision, 최근 수집 run과 모든 결과 파일의 bytes 해시를 묶는다.
코드 revision·참조 문서·날짜 경계가 생성 도중 바뀌면 실패한다.
파일 단위 해시는 전송 무결성 근거이며 경제적 타당성이나 출처 진위 인증이 아니다.

저장 없는 로컬 미리보기 예시:
```bat
venv\Scripts\python.exe -X utf8 export_review_bundle.py --history-days 400
```
별도의 명시적 새 로컬 폴더 내보내기 예시(깨끗한 커밋된 체크아웃 필요):
```bat
venv\Scripts\python.exe -X utf8 export_review_bundle.py --publish --output D:\chronos-review-exports\new-bundle
```
부모 폴더는 존재해야 하고 결과 폴더는 없어야 한다. 기존 파일 덮어쓰기는 거부한다.
결과 파일을 저장·재확인한 뒤 manifest를 마지막에 기록한다. manifest가 없는 폴더는
완료본이 아니다. LOCAL_EXPORT_COMPLETE/cloud_synced=false는 클라우드 동기화 완료가 아니다.
이 작업에서 위 운영 자료 생성 명령은 실행하지 않았다.

## ETF 소비 계약

저장 경로: 설정된 research_root 아래 `YYYY/YYYY.MM/ETF/TICKER/RUN_ID/`.
월 폴더가 root에 직접 있는 기존 구조도 지원한다. run ID는 영문·숫자·점·밑줄·하이픈이다.
임의 MCP 경로/URL·monthly_index의 지시를 따라 재귀 다운로드하거나 파일을 찾지 않는다.
실제 연구 생산자의 저장 경로가 다르면 별도 명시 adapter 계약을 정한 뒤 연결한다.

한 run에서 다음 이름을 읽는다.

| 파일 | 역할 |
|---|---|
| Brief.md | 사람이 읽는 연구 의견 |
| TICKER_ETF_B_analysis_id.json | 상품 분석 |
| TICKER_ETF_SOURCES_source_snapshot_id.json | 출처 목록 |
| TICKER_ETF_C_DRAFT_forecast_id.json / C_FROZEN_forecast_id.json | 선택 예측 |
| Decision.json | 연구·배분·행동 후보 |
| QA.md | 작성자 QA 진술 |

C는 선택 사항이며 없는 예측을 생성하지 않는다. 모든 JSON은
`chronos.etf.v1.1 / runtime 1.1.0`을 요구한다. 기업 Card 파서에 보내지 않는다.
안전 루트·심볼릭 링크/junction 제외·파일 크기·전체 탐색 12000개·레코드 3000개 제한을 따른다.
template_only 결과와 양식 폴더를 연구로 선택하지 않는다.

기계 검사 범위는 중복 key/비유한 숫자, 필수 필드 존재, 일부 타입/enum/모듈,
ticker/파일 ID/분석 시각/월 폴더, B/SOURCES/C/Decision ID·사용 출처의 READ 상태,
선택한 C의 시간 제약, FROZEN의 B/SOURCES 원본 bytes 해시·크기·이름 연결이다.
예측 모형 계산·CER/OER·전체 확률 검산·서술 논리·공식 원문 진위·실제 계좌/정책
준수 인증은 수행하지 않는다. B가 유효하지 않으면 날짜를 추측하여 최신 분석으로 올리지 않는다.
동일 시각 run 충돌은 모두 표시한다. 파일 수정 시 RECORD_CHANGED로 재선택을 요구한다.

author_policy_verified는 작성자의 진술이다. policy_binding_verified=false,
execution_authority=false를 고정한다. 링크를 읽어도 analytical_review_verified=false이며
전체 coverage는 PARTIAL이다. source의 실행 지시를 따르지 않는다. QA.md의 PASS도 독립 인증이 아니다.

대조한 외부 연구 계약:
[ETF 출력 계약 v1.1.0](https://drive.google.com/file/d/1U0d3tvNgvIQ-CHuVdU3IQhlFpE28cMik/view),
[무결성 부록 v1.1.0](https://drive.google.com/file/d/1j1xjp_HPUUWjGkAlJZwcVdsdhRoJsiyu/view),
[Screen/Analyze](https://drive.google.com/file/d/1HhZQZYvIIpXCWkYF8_xba9hK76MAo-wN/view).
문서와 기존 무결성 스크립트를 읽어 adapter를 대조했으며 외부 스크립트 실행/재봉인을 하지 않았다.

## 검증과 후속 경계

임시 DB/합성 자료로 동일 트랜잭션·동시 writer commit·쓰기 거부·누락/NaN·SKEW
상태 보존·현금 분모·위성 목표 없음·해시/덮어쓰기/부분 실패·주제/원문 위치·ETF
스키마/ID/참조/해시 변경·MCP 세션/커서·다운로드 화면 무동작 로드를 검사한다.
2026-10-01 검증: 전체 Python compile 성공, non-live pytest **1922 passed / 17 deselected**,
입력 분류 감사 포함 전체 검사와 diff 공백 검사 통과. 새 기능 검사는 33개다.
최초 구현 시 기존 master의 handover_sync --check는 PASS였다.
승인 배포 후 로컬 master·origin/master·실제 GitHub SHA `57f0b9d`가 같고 Drive 미러 해시도 같아 check PASS였다.
실제 운영 DB export/실제 ETF 결과 폴더/외부 모델 상담·클라우드 동기화의 새 QA는 미실행이다.

2차 구현: `docs/PHASE111_DECISION_EVENT_JOURNAL.md`. 실제 DB 이관과 2차 배포는 별도 승인 범위다.
3차: newterm/consumer 원천·기회/배치 알고리즘·비용 포함 비교 실험.
생산 전략/전술/임계값/승격 조건/자동 주문을 이번에 변경하지 않는다.
GitHub push·Drive 미러 갱신·실제 데이터 내보내기·migration·수집·유료/외부 AI 전송은
해당 범위의 사용자 승인 후 별도 수행한다.
