# 크로노스 함대 — 에이전트 기본 계약

이 저장소에서 작업하기 전 `CLAUDE.md`, 최신
`chronos_handover_v2026.08.02.md`, `docs/TODO_NEXT.md`를 먼저 읽는다.
세부 전략·DB·운영 안전 계약은 `CLAUDE.md`와 인수인계서가 정본이다.

## 변경 작업

- 기능·수정은 별도 `codex/*` worktree 브랜치에서 구현한다.
- Python 전체 compile과 `pytest -m "not live_api"`를 통과시킨 뒤 커밋한다.
- 메인 `master`에는 `--ff-only`로만 반영하며 직접 편집·merge commit을 만들지 않는다.
- 원격 push는 사용자가 명시적으로 요청하거나 승인한 작업에서만 한다.
- 공용 DB는 지정 기록자·명시 migration·수집 lease 계약을 지킨다. 앱 로드에서
  쓰기·DDL·수집·백필·네트워크를 발생시키지 않는다.
- 전략·전술·ASK 의미를 변경하거나 평가하는 작업은
  `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`를 먼저 읽고,
  `config.py`·`docs/THRESHOLDS.md`·`docs/METHODOLOGY_DIGEST.md`와 함께 대조한다.

## 로컬·GitHub·Google Drive 3자 동기화

정본 순서는 다음과 같다.

1. Git으로 추적되는 로컬 `master`
2. 실제 GitHub `origin/master`
3. Google Drive의 인수인계서 미러

세션 시작과 인계 전에는 다음 검사로 드리프트를 확인한다.

```bat
venv\Scripts\python.exe -X utf8 handover_sync.py --check
```

코드·문서 변경으로 인수인계서가 바뀌고 사용자가 push를 승인한 경우 반드시
다음 순서로 종결한다.

1. worktree 검증·커밋
2. 로컬 `master` fast-forward
3. `git push origin master` 성공 확인
4. `handover_sync.py --apply`
5. `handover_sync.py --check`

`--apply`는 추적 파일이 깨끗한 `master`이고 로컬 HEAD, `origin/master` 추적 ref,
실제 GitHub 원격 SHA가 모두 같을 때만 Drive 파일을 원자적으로 교체한다.
경로 미탐색·복수 후보·해시 불일치는 실패로 취급한다.

Drive 파일을 저장소로 자동 역복사하지 않는다. Drive는 배포 미러이므로 충돌이
있으면 먼저 Git 이력을 통합·검증하고, GitHub push가 성공한 뒤 Drive를 갱신한다.
