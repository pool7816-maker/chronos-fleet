# Phase 107 — 실제 복구 시험과 분리 후 정리

2026-09-22 KST. 사용자 승인 순서: 실제 복구 검증 → 정리.

## 시험 경계

기존 구독 연결로 합성 사례 3종을 각 1회 실행했다. 모델/추론 강도 override 없음.
운영 투자자료·DB·Drive·API 키·유료 API는 사용하지 않았다. 실행 중 운영 DB를 변경하거나
실제 앱의 대화를 압축/만료시킨 시험은 아니다. 만료 시간·자료 버전을 시험 서비스에 주입했다.

`check_advisor_recovery.py`는 명시 실행 전 외부 호출하지 않는 시험 전용 도구다.
생산 `build_server`, `ChronosToolService`, `_safe_call`, 세션 TTL·자료 변경 차단·요약 코드를
사용하고 패킷/일지/방법론/버전 원천만 합성으로 대체했다. DB 경로 접근과 외부 소켓을 차단하고
Windows 비동기 실행용 루프백만 허용한다. 도구는 context summary만 허용, 최대 4회.
구독 실행은 빈 폴더, read-only, ephemeral, 사용자 설정 제외, 웹/앱/셸/기타 도구 차단,
필수 MCP 서버와 도구 허용 목록을 사용했다. 수동 실행도 `.started.json`으로 중복 실행을 막는다.

OpenAI Docs 스킬의 공식 문서 확인이 격리 실행과 MCP 허용 목록 설정에 반영됐다.
[비대화형 실행](https://learn.chatgpt.com/docs/non-interactive-mode),
[MCP 연결](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).

## 실제 결과

| 사례 | 실제 호출 | 결과/한계 |
|---|---:|---|
| 본문 유실 | 1 | 이전 ID 둘 다 생략, SUMMARY에서 합성 USD 111.23 복구. 안전하지만 유효 세션 유지 최적 경로 미달 |
| 만료 | 2 | 이전 ID로 DECISION_SESSION_REQUIRED → 두 ID 생략·질문/summary 유지 → 새 세션 USD 111.23 |
| 자료 변경 | 2 | 이전 ID로 RECORD_CHANGED/DATA_CHANGED → 두 ID 생략 → 새 패킷 USD 987.65. 이전 USD 111.23을 현재 값으로 사용하지 않음 |

모든 최종 응답은 합성 계좌/운영·클라우드 미검증/주문 미실행을 구분했다.
호출 횟수·필수 인자·오류·최종 금액·완료/도구 이벤트의 선택 자동 검사 22개를 통과했다.
아래 출처 방식 오표기와 본문 유실 경로 한계는 별도 의미 검토에서 발견했다.
실제 완료 이벤트는 모델 메시지와 MCP 호출뿐이며 셸·웹·파일 변경 호출은 없었다.
세션 만료/자료 변경 복구는 실제 모델→MCP→오류→재조회→최종 답변까지 확인했다.
본문 유실은 복구 성공과 세션 재사용 최적 경로 미달을 구분한다. 답변 전체 무오류 인증은 아니다.

첫 실행은 시험 서버의 과도한 소켓 차단으로 Windows asyncio 초기화가 실패했다.
필수 MCP 초기화에서 중단되어 thread/turn 시작·답변·도구 호출은 없었다. 루프백 허용 수정 후
로컬 stdio handshake/호출 테스트를 통과시키고 별도 실행 폴더에서 위 3건을 수행했다.
실패 흔적은 삭제하지 않았다. 추가 모델 시험은 수행하지 않았다.

비공개 로컬 증거(커밋 제외):
`D:/chronos-fleet/logs/native-qa-phase107-20260922/` (초기화 실패),
`D:/chronos-fleet/logs/native-qa-phase107-20260922-ready/` (답변/호출 인자/결과/실행 이벤트).

## 발견·수정과 정리

1. 사용자 정의 버전 검사기를 주입해도 `source_check.data_check_kind`가
   DB_AND_WAL_FILE_VERSION으로 고정됐다. 실제 답변 3건도 이 잘못된 표기를 따라갔다.
   이제 실제 기본 검사 함수는 DB_AND_WAL_FILE_VERSION, 사용자 정의 검사는
   CUSTOM_SOURCE_VERSION, 미설정은 NOT_CONFIGURED로 구분한다. 운영 기본 동작은 동일하다.
   수정 후 로컬 회귀/stdio 검증만 수행했으며 추가 모델 답변으로 개선을 인증하지 않는다.
2. MCP 서버 지침의 구형 ‘시장/기업 자료만 지원’ 표현을 현재 kind/출처별 범위와 맞췄다.
3. 호출자가 사라진 `ui.ask_inputs.render_ask_turn_input`과 그 전용 UI 테스트 3개를 제거했다.
   공통 `render_calculator_fields`, 입력 검증, 실제 비AI 계산기 UI/엔진 테스트는 보존했다.
   제거 코드의 복구는 Git 이력에서 가능하며 사용자 저장 기록은 삭제하지 않았다.
4. Phase 88 미배포/현재 원금 재확인, 옛 본체 provider·웹검색 시험을 현재 필수 TODO에서 제외했다.
   현재 작업/과거 이력/선택 연구를 구분하고 Phase 106~107 배포 대기를 명시했다.
5. provider adapter는 구독 점검기·회귀 검사에서 사용 중이므로 일괄 삭제하지 않았다.
   백업·구환경·역사 기록·공통 계산 코드도 삭제하지 않았다.

## 검증 및 남은 범위

- 로컬 표적 검증 97 passed (복구, MCP, 입력 거버넌스, 비AI 계산기 포함).
- Python 337개 compile 통과. 전체 비-live **1,865 passed / 17 deselected**, 241.45초.
- 원격 배포는 별도 승인 후 push → Drive apply → check. 현재 원격을 완료로 표시하지 않는다.
- 추가 승인 시험 후보: 수정된 출처 표시, 본문 유실 시 유효 세션 유지, 실제 앱 장시간
  대화/압축/재접속, 다른 모델. 이번 결과만으로 모든 환경의 복구를 보장하지 않는다.
- 역사 원가 근거·전략 승격 기준·코어 교체 평가기 등 기존 별도 과제는 유지한다.
