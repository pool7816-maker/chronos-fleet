# 크로노스 함대 — 에이전트 기본 계약

이 저장소에서 작업하기 전 `CLAUDE.md`, 최신
`chronos_handover_v2026.08.02.md`, `docs/TODO_NEXT.md`를 먼저 읽는다.
세부 전략·DB·운영 안전 계약은 `CLAUDE.md`와 인수인계서가 정본이다.

개발·감사 착수 전에 [공통 개발 Guardrails](docs/CORE_GUARDRAILS.md)를 읽고 승인된 적용 상태를 확인한다. 최초 효력 전에는 기존 v3.4 품질·승인 계약을 따른다. 효력 확인 후에는 위험도 분류, 모델·effort 선택, 감사 증빙과 계획·완료·보류 보고에 공통 지침을 적용한다.

## 변경 작업

- 기능·수정은 별도 `codex/*` worktree 브랜치에서 구현한다.
- Python 전체 compile과 `pytest -m "not live_api"`를 통과시킨 뒤 커밋한다.
- 메인 `master`에는 `--ff-only`로만 반영하며 직접 편집·merge commit을 만들지 않는다.
- 원격 push는 사용자가 명시적으로 요청하거나 승인한 작업에서만 한다.
- 사용자가 코드·인계 문서 작업에 대해 "Google Drive 승인", "구글 드라이브 승인" 또는
  "Drive 동기화 승인"이라고 하면 그 작업의 GitHub push → Drive 반영·검사까지
  한 세트로 승인한 뜻으로 해석한다.
  같은 작업에서 GitHub 승인을 중복 요청하지 않는다. 이는 별도 새 작업의 상시 push 승인은 아니다.
- 공용 DB는 지정 기록자·명시 migration·수집 lease 계약을 지킨다. 앱 로드에서
  쓰기·DDL·수집·백필·네트워크를 발생시키지 않는다.
- 전략·전술·ASK 의미를 변경하거나 평가하는 작업은
  `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`를 먼저 읽고,
  `config.py`·`docs/THRESHOLDS.md`·`docs/METHODOLOGY_DIGEST.md`와 함께 대조한다.

## 작업 폴더와 저장 위치

- 이 PC의 운영 루트는 `D:\chronos-system`이다. 그 아래 `chronos-fleet`과
  `chronos-advisor`를 각 프로젝트로 열고, 새 Git worktree는 `chronos-fleet-worktrees`,
  보호된 운영·검증 자료는 `chronos-data`, 개인 복구 안내는 `chronos-backup-info`에 둔다.
- 새 작업은 새 루트 아래의 역할 폴더에서 시작한다. 이전에 등록한 worktree는
  별도로 목록을 확인하며, 새 작업 위치로 재사용하지 않는다.
- Google Drive의 크로노스 루트는 동일 계정 내 `내 드라이브\Chronos-Cloud`다.
  새 연구·원본은 `크로노스 시장자료`에 두고, 인수인계는
  `인수인계\GitHub for Desktop` 아래 지정 미러를 사용한다. 내 드라이브 바로 아래의
  `시장 상황 분석`은 사용자 자료로 보관·감사 범위에서 제외한다. 암호화된 운영 백업은
  등록된 기존 폴더 ID에 쓴다.
- 현재 경로와 이전 상태는 `docs/CHRONOS_STORAGE_LAYOUT.md`에서 확인한다. 경로가 일부만
  바뀌었거나 대상이 여러 개이면 임의 폴더에 새 정본을 만들기 전에 등록된 위치를 확인한다.
  격리 테스트의 임시 파일은 기존 validation 도구가 관리한다.

## 입력·분류 UI 계약

- 분류·유형·상태·그룹·태그·단계·등급은 자유문으로 받지 않는다. 도메인 정본
  taxonomy의 안정 코드와 한글 라벨을 `selectbox`·`radio`·`multiselect`로 제공한다.
- 날짜·금액·수량·비율은 전용 구조화 위젯을 사용한다. 자유문은 메모·비고·일지·
  질문·원문·검색·티커·외부 문서 ID처럼 실제 자유도가 필요한 입력에만 쓴다.
- 새 선택지를 페이지마다 복제하지 않는다. 정본 사전과 중복·별칭·소비자 테스트를
  함께 수정한다. 추천 초깃값은 사용자 확인 전 자동 확정하지 않는다.
- 필요한 자유문 예외에는 `input-governance: allow-free-text`와 이유를 코드 가까이에
  남긴다. `tests/test_input_governance.py`의 전 앱 정적 감사를 통과해야 한다.
- 상세 계약은 `docs/PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md`를 따른다.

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
