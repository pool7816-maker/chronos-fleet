# Chronos 작업 안내

- 작업 시작 시 [CHRONOS_MAP.md](docs/CHRONOS_MAP.md)에서 작업 위치와 관련 자료를 찾는다.
- 공통 개발 방법은 [CHRONOS_DEV_PRINCIPLES.md](docs/CHRONOS_DEV_PRINCIPLES.md)를 따른다.
- 이번 요청에 필요한 기능·기술·운영 자료만 지도에서 찾아 읽고 작업을 진행한다.
- 오래된 worktree나 기존 채팅에서 작업을 이어갈 때도 과거 지침 대신 현행 본체(`D:\chronos-system\chronos-fleet`)의 [CHRONOS_MAP.md](docs/CHRONOS_MAP.md)와 [CHRONOS_DEV_PRINCIPLES.md](docs/CHRONOS_DEV_PRINCIPLES.md) 정본을 기준으로 한다.

실제 개발 요청을 받았다면 일반적인 읽기·수정·관련 시험·로컬 커밋까지 자율적으로 마무리한다. 새 채팅이라는 이유로 읽기 전용 대기, 전체 정책 전량 읽기, 문서 전용 변경에 대한 전체 Python 시험, 매 작업 `handover_sync.py --check`나 원격 동기화 반복 질문을 강제하지 않는다.

## 핵심 기술·운영 안전 경계

아래는 제품·금융·DB·운영 안전 계약이며 개발 문서 간소화로 해제되지 않는다. 세부 정본은 [CLAUDE.md](CLAUDE.md)와 [chronos_handover_v2026.08.02.md](chronos_handover_v2026.08.02.md)에 있다.

- **작업 사본과 격리:** 본체 `master`를 직접 편집하지 않고 별도 worktree 브랜치에서 작업한다(`--ff-only` 반영, merge commit 금지). 운영 DB·설정을 worktree에 복사하지 않으며, 테스트 격리 장치(`tests/conftest.py`, `development_safety.py`, [개발 격리](docs/PLATFORM_DEVELOPMENT_ISOLATION.md))를 우회하지 않는다.
- **DB·실행 안전:** 공용 DB는 지정 기록자·명시 migration·수집 lease 계약을 지키며, 앱 로드/rerun에서 DB write·DDL·수집·백필·네트워크를 발생시키지 않는다.
- **전략·입력 계약:** 전략·전술·판단 의미를 바꾸거나 평가할 때는 [INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md](docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md), `config.py`, [THRESHOLDS.md](docs/THRESHOLDS.md), [METHODOLOGY_DIGEST.md](docs/METHODOLOGY_DIGEST.md)를 대조한다. UI 분류·날짜·수치 입력 계약은 [PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md](docs/PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md)와 `tests/test_input_governance.py`를 따른다.
- **저장 위치:** 현재 설치 루트는 `D:\chronos-system`(본체 `chronos-fleet`, 작업 사본 `chronos-fleet-worktrees`, 상담 `chronos-advisor`, 보호 운영·개발 자료 `chronos-data`, 복구 참고 `chronos-backup-info`, 연구 `chronos-research`)이며 상세는 [CHRONOS_STORAGE_LAYOUT.md](docs/CHRONOS_STORAGE_LAYOUT.md)를 따른다. 기존 역사 worktree는 일괄 삭제·수정하지 않는다.

## 원격·Google Drive 동기화

원격·Drive 동기화 기준은 [CHRONOS_DEV_PRINCIPLES.md](docs/CHRONOS_DEV_PRINCIPLES.md)를 따른다. 일반 로컬 개발에는 원격 동기화를 강제하지 않으며, 공통 개발 문서가 변경되어 정본에 반영될 때 또는 동기화가 요청된 작업에서만 아래 안전 계약을 적용한다.

- 사용자가 코드·인계 문서 작업에 "Google Drive 승인", "구글 드라이브 승인" 또는 "Drive 동기화 승인"을 부여하면 그 작업의 GitHub push → Drive 반영·검사를 한 세트로 처리하며 같은 작업에서 GitHub 승인을 중복 질문하지 않는다(별도 새 작업의 상시 승인 아님).
- 정본 순서는 로컬 `master` → 실제 GitHub `origin/master` → Google Drive 미러(`인수인계\GitHub for Desktop` 인수인계서, `인수인계\chronos-fleet-common-docs` 공통 개발 문서)다. 인수인계서 갱신은 `handover_sync.py --apply` / `--check`로 3중 SHA 일치와 원자 교체를 확인하며, Drive 미러에서 저장소로 역복사하지 않는다.
