# Phase 97 — 승인 배포와 비AI 세금 조회 이전

기준일: 2026-09-14.

## Phase 96까지 배포 완료

사용자의 `배포하고 다음 작업 시작` 승인으로 기존 검증 커밋 `3c394de`까지 배포했다.
master push 성공 뒤 handover_sync apply/check를 순서대로 실행했고 로컬/실제 GitHub SHA와
로컬/Drive 인수인계 해시가 일치했다. 원격은 `pool7816-maker/chronos-fleet`의 master다.
Drive는 지정 G드라이브 미러 파일의 읽기 대조이며 별도 클라우드 bytes 재조회 인증은 아니다.

외부 `D:\chronos-advisor`의 AGENTS.md, README.md, .codex/config.toml 세 파일만
검증된 정본으로 교체했다. 기존 파일은 Git 제외 폴더
`logs/advisor-deploy-20260914-013836-959`에 백업했다. 별도 기업 분석 스크립트와 기타 파일,
모델/추론 설정값, 전역 Codex 설정은 보존했다. scope 검사 전체와 14개 도구의 실제 운영
stdio 읽기가 통과했다. 실제 자연어 AI 응답/유료 API 호출은 하지 않았다.
설치된 TOML의 실제 command/args/cwd/env로 별도 stdio 서버를 시작해 도구 allowlist 14개,
접두어 없는 전용 프로젝트 질문, 새 투자환경 결속 상태 반환도 검증했다.

OpenAI Docs에서 프로젝트별 .codex/config.toml, 도구 allowlist와 writes 승인 모드를 확인해
프로젝트 격리를 유지했다. 기존 앱 연결은 자동 재시작하지 않았으므로 사용자 프로젝트에서
MCP 연결을 재시작하고 새 상담으로 확인한다.
[공식 MCP 설정 안내](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)

## 다음 작업: 세금 자료 확인의 비AI 이전

기존 세금 확인은 API 호출이 없는 기능인데도 AI 정밀 분석의 API 키 검사 뒤에 있었다.
AI 키가 없으면 페이지가 중단되어 세금 자료에도 접근할 수 없었다.

세금 조회를 `ui/tax_review_panel.py`로 분리해 거래·현금 화면 상단에 연결했다. 연도는
숫자 위젯으로 선택하며 미래 연도는 허용하지 않는다. 명시 버튼 클릭 때만 기존
`_calc_realized_gains`와 `render_tax_review`를 호출한다. 페이지 로드/연도 변경에는 세금
원장 조회·계산이 없다. DB schema 확인은 기존 거래 화면 계약을 유지한다.

AI 화면의 중복 세금 실행을 제거하고 API 키 확인 앞에 이전 위치 링크를 배치했다.
계산식·세금/공제 수치·원가 해석은 변경하지 않았다. 부분 추정·확인 불가·TLH 보류는
그대로이며, 예외를 세금 0원으로 표시하지 않는다. 실제 원장 저장/수정은 하지 않았다.
화면 클릭 회귀는 임시 가짜 계산기를 사용했으며 운영 세금 원장을 변조하지 않았다.

## 검증

- 관련 화면/기존 오류/입력 거버넌스: 53 passed.
- AI 키 조회 금지, 단순 로드/연도 변경 무조회, 명시 클릭과 선택 연도 전달, 부분 원가,
  계산 실패/UNAVAILABLE, 구 화면 중복 제거와 이동 링크를 검사했다.
- 전체 Python compile 325개, 비-live 1,759 passed / 17 deselected, 문서/scope/입력 20 passed.

## 남은 범위

외부 원문 입력/보관함의 일지 이전과 새 저장의 2,000자 무음 절단 제거,
M1·딥바이 구조화 계산 UI 이전, 모델 중립화, 승인된 실제 답변 검증이 남는다.
본체 AI 메뉴 2개와 회고 생성 호출은 아직 제거하지 않았다. Phase 97 후속 코드는
Phase 96 배포 후 시작한 로컬 구현으로, 이번 최초 배포 완료 범위와 구분한다.
