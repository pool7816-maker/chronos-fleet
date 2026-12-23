# Chronos 작업 안내 (개발 컨텍스트)

- 작업 시작 시 [CHRONOS_MAP.md](docs/CHRONOS_MAP.md)에서 작업 위치와 관련 자료를 찾는다.
- 공통 개발 방법은 [CHRONOS_DEV_PRINCIPLES.md](docs/CHRONOS_DEV_PRINCIPLES.md)를 따른다.
- 이번 요청에 필요한 기능·기술·운영 자료만 지도에서 찾아 읽고 작업을 진행한다.
- 오래된 worktree나 기존 채팅에서 작업을 이어갈 때도 과거 지침이 아니라 현행 본체(`D:\chronos-system\chronos-fleet`)의 [CHRONOS_MAP.md](docs/CHRONOS_MAP.md)와 [CHRONOS_DEV_PRINCIPLES.md](docs/CHRONOS_DEV_PRINCIPLES.md) 정본을 참조한다.

일반 개발 요청은 필요한 읽기·수정·관련 시험·로컬 커밋까지 자율적으로 수행한다. 과거 상세 개발 정책([CORE_GUARDRAILS.md](docs/CORE_GUARDRAILS.md), v3.5 r3 및 미적용 B안)은 2026-12-23 캡틴 결정으로 상시 규칙에서 제외하고 역사 자료로 보관한다.

## 핵심 기술·운영 계약 요약

상세 기술 계약·모듈 책임·이력은 [chronos_handover_v2026.08.02.md](chronos_handover_v2026.08.02.md), [TODO_NEXT.md](docs/TODO_NEXT.md), [HISTORY_INDEX.md](docs/HISTORY_INDEX.md), [CHRONOS_STORAGE_LAYOUT.md](docs/CHRONOS_STORAGE_LAYOUT.md), [FAILURE_CASES.md](docs/FAILURE_CASES.md)를 참조한다.

- **전략 정본과 권한:** 정식 전략명은 **크로노스 적응형 성장 전략**(Chronos Adaptive Growth)이며 투자 논리 정본은 [INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md](docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md)다. 현재 생산 판단은 `M1_POLICY_TRANSITION_LIVE / adaptive_transition_live / orders OFF`이며 `legacy_v5`는 역사 replay·회귀 감사 전용이다. 코어 자산 편입·교체는 정책 버전·밴드·역할·소비처·승인을 함께 검토한다.
- **운영 DB와 백업 계약:** 운영 DB는 `D:\chronos-system\chronos-data\db\chronos.db`이며 실제 경로·버전은 `chronos.local.json`과 읽기 전용 조회로 확인한다(역사 기준: Phase125~127 당시 공용 DB는 migration v11이었고 이후 선택 이관은 `schema_migrations.py`와 실제 schema를 따른다). 공용 DB 후보가 없거나 복수이면 fail-closed이며 **로컬 자동 폴백 금지**. 스키마 변경은 지정 기록자에서 `migrate_db.py --plan` 검토와 검증 백업 뒤 명시 적용한다. DB 백업 기본은 **KEEP_ALL**(삭제 없이 보관)이다.
- **UI·실행 경계:** **페이지 단순 로드/rerun은 DB write·DDL·수집·백필·네트워크 0**을 유지한다. AI 상담은 별도 읽기 전용 `D:\chronos-system\chronos-advisor` 프로젝트(MCP 14개)에서 수행한다. 입력 분류 계약은 [PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md](docs/PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md), 개발·시험 격리는 [PLATFORM_DEVELOPMENT_ISOLATION.md](docs/PLATFORM_DEVELOPMENT_ISOLATION.md)를 따른다.
- **로컬 커밋과 원격 동기화:** 별도 worktree에서 수정·관련 시험·로컬 커밋을 마무리한다. 원격 push와 Drive 미러 동기화 기준은 [CHRONOS_DEV_PRINCIPLES.md](docs/CHRONOS_DEV_PRINCIPLES.md)를 따르며, Drive 미러를 저장소로 역복사하지 않는다.

## 페이지 구조 (사이드바 순서)

1. 오늘
2. 보유·거래
3. 전략·연구
4. 성과
5. 관리

거래·현금 기록, 입력·대사 센터, 투자 일지·리뷰, 시장·전략 이력은 관련 화면의 링크로 연결한다(`config.py:APP_NAVIGATION` 단일 정본). 구 `01_dashboard.py`·`05_comparison.py`·격리된 `06_backtest.py`는 회귀·보관 용도로 유지하며 활성 메뉴에 연결하지 않는다.
