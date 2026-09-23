# 통합 설치 구조 — 개인 주 PC 이전형

2026-09-23 · 기존 조회 전용 PC 추가 설계를 사용자 요청에 따라 대체했다.

## 결정

**GitHub 저장소 하나 → SETUP_CHRONOS.cmd → 새 주 PC에서 본체·상담·수집 사용.**

여러 사용자·여러 기록자 배포, 별도 advisor 저장소, Docker, 원격 서버, 플러그인,
자동 업데이트 서비스를 추가하지 않는다. 핵심 흐름은 본인 주 PC 교체 하나다.

```text
선택한 로컬 위치/
  chronos-fleet/                    GitHub 저장소 하나
    SETUP_CHRONOS.cmd               초기 설치·갱신
    START_CHRONOS.cmd               본체 실행
    setup_chronos.py                계획·설치·점검·관리 파일 복구
    setup_windows.ps1              프로세스 검사·예약 수집 등록
    host_config.py                 PC 설정 공통 로더
    chronos.local.json             이 PC 경로/기록자, Git 제외
    venv/                          이 PC에서 생성, Git 제외
    config/chronos-advisor/         상담 지침·설정 정본
    requirements-windows.txt        Windows 전이 의존성 추가 고정
  chronos-advisor/                  생성된 상담 프로젝트, 코드 엔진 복제 없음
    AGENTS.md / README.md / .codex/config.toml

기존 Drive/
  chronos-fleet-db/chronos.db / secrets.json / backups/
  시장 상황 분석/
```

기존 D:·G: 폴더는 이동하지 않는다. 새 설치는 다른 로컬 경로도 가능하다.
DB·자료 경로는 한 곳에서 정하고 본체/수집/일지/MCP가 같이 읽는다. 기존 환경변수와
설정이 충돌하면 차단한다. 설정 없는 기존 PC는 현행 기록자 계약을 유지한다.

## 단순화한 이전 절차

1. 기존 PC 앱·수집 종료와 예약 중지, DB 백업, Drive 동기화 완료.
2. 새 PC의 Python 3.14 x64·Drive·Codex 설치/본인 로그인, GitHub 복제.
3. 설치 화면에서 경로 확인, `MAIN`으로 이전 완료 확인. 새 PC 이름을 기록자로 설정.
4. 마지막 `y/N`으로 09:00·15:00 KST·로그온 예약 수집 등록 선택.
5. 본체 실행, Codex에서 상담 폴더를 열고 프로젝트 신뢰/MCP 확인.

설치 적용 전 DB 무결성/schema·의존성·실제 MCP 연결/14개 도구를 검사한다.
DB·연구 원문·키를 변경하지 않고, 설치 중 수집/AI 호출/migration은 하지 않는다.
예약 활성화 후의 수집은 명시 승인 범위다. SQLite lease는 Drive 사본 간 분산 잠금이
아니므로 구 PC 중지 확인만큼은 1인용이어도 필요하다.

## 실패와 완료의 경계

기본 CLI는 계획만 출력하고 `--wizard`/`--apply`와 이전 확인 후 설치한다.
빈 DB/로컬 자동 대체 금지, 알 수 없는 기존 파일 덮어쓰기 금지, 해시로 계획 변경 감지.
관리 파일만 백업·복구하며 중단 표식은 `--recover`로 처리한다. DB/venv/예약은 자동 롤백하지 않는다.
동명 예약 작업의 소유자/실행 경로가 다르면 덮어쓰지 않는다.

환경 준비·로컬 자료 연결·클라이언트 신뢰·예약 등록·첫 실제 수집은 서로 다른 확인이다.
키 존재는 FRED 인증 성공이 아니며 로컬 Drive 읽기는 클라우드 최신 인증이 아니다.
현재 PC의 새 venv 재현과 합성 시험만으로 다른 실제 PC의 로그인/스케줄러까지 성공했다고 말하지 않는다.
종료 기준은 전체 비-live 회귀, 설치 합성 실패/복구 검사, 새 환경 패키지 정합과 MCP 연결이다.
기존 상담 답변 검증을 새 모델별 반복 시험으로 다시 열지 않는다.

이전안의 별도 `run_chronos.py`, `config/installation.json`, 해시 잠금 생성기 등은
이번 1인용 범위에 추가하지 않았다. 기존 본체/수집/MCP 진입점에서 공통 설정을 읽는다.
`requirements-windows.txt`는 버전 고정이며 배포 파일 해시 잠금이라고 주장하지 않는다.

OpenAI Docs 스킬의 [공식 MCP 설정](https://learn.chatgpt.com/docs/extend/mcp?surface=cli)을
따라 프로젝트별 설정만 생성하고 전역 설정·모델 선택·로그인 토큰은 건드리지 않는다.

사용 안내: [주 PC 이전](MAIN_PC_MIGRATION.md). 새 창용 전체 인수인계 전면 개편은 별도 후속 작업이다.
