# Chronos 시스템 지도

Chronos의 실제 위치, 기능별 연결, 역할별 참조 자료, 시험·실패 기록을 찾기 위한 길 안내다. 이 문서는 정책 본문이나 필수 읽기 목록이 아니며, 모델별 제한이나 고정 승인 절차를 두지 않는다. 공통 개발 방법은 [CHRONOS_DEV_PRINCIPLES.md](CHRONOS_DEV_PRINCIPLES.md)를 참고한다.

## 1. 위치와 정본 (로컬 · GitHub · Google Drive)

Windows 설치 루트 기준이다. 다른 PC에 복제할 때는 해당 설치 루트나 저장소 상대 경로로 같은 정본을 찾는다. 아래 표에서 **로컬 전용** 자료는 이 PC에서만 접근하며, **웹 접근 가능** 자료는 GitHub 또는 본인 Google Drive 계정에서 확인할 수 있다.

| 영역 | 접근 구분 | 로컬 위치 (Windows) | 웹·원격 접근 (GitHub / Drive) | 진입점·역할 |
| --- | --- | --- | --- | --- |
| 설치 루트 | 로컬 전용 | `D:\chronos-system` | 없음 | 아래 프로젝트·자료 루트 묶음(자체 Git 없음). 서로 다른 저장소와 목적을 섞지 않는다. |
| 본체 (코드·문서 정본) | 로컬 + 웹(GitHub) | `D:\chronos-system\chronos-fleet` | [GitHub 정본](https://github.com/pool7816-maker/chronos-fleet) (`master`) | [AGENTS.md](../AGENTS.md), [CLAUDE.md](../CLAUDE.md), [README.md](../README.md). 저장소 내 모든 상대 경로 문서의 단일 정본. |
| 공통 개발 문서 미러 | 로컬 마운트 + 웹(Drive) | `G:\내 드라이브\Chronos-Cloud\인수인계\chronos-fleet-common-docs` | [Drive 공통 문서 미러](https://drive.google.com/drive/folders/1W47H1HDjrSQRR8jmlQQpGgM2baHwt4RC) | 지도·기본 원칙·실패 사례·진입 안내 7종과 출처 커밋(`MIRROR_ORIGIN.txt`) 미러. 정본은 Git `master`. |
| 인수인계서 미러 | 로컬 마운트 + 웹(GitHub / Drive) | `G:\내 드라이브\Chronos-Cloud\인수인계\GitHub for Desktop\chronos_handover_v2026.08.02.md` | [GitHub 인수인계서](https://github.com/pool7816-maker/chronos-fleet/blob/master/chronos_handover_v2026.08.02.md) · 본인 Drive `내 드라이브\Chronos-Cloud\인수인계\GitHub for Desktop` | [chronos_handover_v2026.08.02.md](../chronos_handover_v2026.08.02.md) 배포 미러(`handover_sync.py` 갱신 대상). |
| 프로젝트 시장·연구 자료 | 로컬 마운트 + 웹(Drive) | `G:\내 드라이브\Chronos-Cloud\크로노스 시장자료` | 본인 Drive `내 드라이브\Chronos-Cloud\크로노스 시장자료` | 시장·전략 연구 원본과 분석 양식. 상세 구성은 [저장 위치 안내](CHRONOS_STORAGE_LAYOUT.md). 별도 개인 `시장 상황 분석`과 구분. |
| 본체 작업 사본 | 로컬 전용 | `D:\chronos-system\chronos-fleet-worktrees` | 없음(작업 브랜치 로컬 보관) | 브랜치별 개발·문서 작업 worktree. [개발 격리](PLATFORM_DEVELOPMENT_ISOLATION.md) 참조. 기존 역사 worktree는 보존하며, 오래된 worktree·기존 채팅 재개 시에도 과거 규칙 대신 현행 본체 정본([CHRONOS_MAP.md](CHRONOS_MAP.md), [CHRONOS_DEV_PRINCIPLES.md](CHRONOS_DEV_PRINCIPLES.md))을 참조한다. |
| 전략 연구 저장소 | 로컬 전용 | `D:\chronos-system\chronos-research` | 없음(로컬 Git 전용) | 독립 로컬 Git 연구 저장소(`RESEARCH_ONLY`). `README.md`, `HARNESS_VERIFICATION.md`, `DATA_CATALOG.csv`. |
| 투자 상담 (Advisor) | 로컬 전용 (배포 원본은 GitHub) | `D:\chronos-system\chronos-advisor` | 배포 원본: [config/chronos-advisor](https://github.com/pool7816-maker/chronos-fleet/tree/master/config/chronos-advisor) | 읽기 전용 상담 프로젝트(`AGENTS.md`, `README.md`). 본체 `chronos_mcp/` stdio 도구로 연결. |
| 보호된 운영·개발 자료 | 로컬 전용 | `D:\chronos-system\chronos-data` | 없음(비공개 로컬 보호) | 운영 DB(`db\chronos.db`), 브로커·복구 증거·인증 및 개발 자료(`development-materials\`, 과거 정책·심사 역사 자료는 `development-materials\policy-review\`). |
| 비상 복구 참고 | 로컬 전용 | `D:\chronos-system\chronos-backup-info` | 비공개 복구 전용(일반 개발 웹 접근 비대상) | 개인 비상 복구 안내 및 운영 메모. |
| Drive 운영 백업·과거 보관 | 로컬 마운트 + 비공개 Drive | `G:\내 드라이브\Chronos-Cloud\운영 백업`, `과거 보관` | 본인 비공개 Drive 전용(일반 공유·개발 미러 비대상) | 암호화 운영 백업과 퇴역 DB 보존본. 상세 위치·경계는 [저장 위치 안내](CHRONOS_STORAGE_LAYOUT.md). |
| 본체 Python 환경 | 로컬 전용 | `D:\chronos-system\chronos-fleet\venv\Scripts\python.exe` | 없음 | 본체 가상환경(작업 시 실제 환경 적합성 확인). |

보호된 원장·계좌·비밀키·백업 내용은 이 문서에 복제하지 않는다.

## 2. 큰 그림 (개념 흐름)

```text
시장·증권사 자료 → 수집 및 금융 원장·권위 데이터 → 판단 엔진 → 공통 결과 → PC / 모바일 / Advisor
```

이것은 개념 흐름이다. PC·PWA·Advisor가 반드시 동일한 단일 저장 패킷을 쓰는 것으로 확인되지는 않았다. 실제 기능별 호출 위치와 기준 시각·데이터 계약의 관계는 필요한 경우 코드에서 확인한다.

## 3. 핵심 안내 문서

- 개발 기본 원칙: [CHRONOS_DEV_PRINCIPLES.md](CHRONOS_DEV_PRINCIPLES.md)
- 실패·주의 사례: [FAILURE_CASES.md](FAILURE_CASES.md)
- 현재 작업·미해결: [TODO_NEXT.md](TODO_NEXT.md)
- 전체 시스템 기술·운용 인계: [chronos_handover_v2026.08.02.md](../chronos_handover_v2026.08.02.md)
- 새 채팅 시작 안내: [START_NEW_CHAT.md](START_NEW_CHAT.md)

## 4. 기능별 탐색 시작점

| 할 일 | 시작 위치 |
| --- | --- |
| 자료 수집 | `collectors/`, [collect_all.py](../collect_all.py), [collect_runtime.py](../collect_runtime.py), 증권사 수집 모듈([run_broker_collection.py](../run_broker_collection.py), [broker_collection_sources.py](../broker_collection_sources.py)) |
| 금융 원장·포트폴리오 | [database.py](../database.py), [schema_migrations.py](../schema_migrations.py), [broker_ledger_worker.py](../broker_ledger_worker.py), `analyzers/portfolio_state.py`, `analyzers/position_ledger.py`, `analyzers/cash_accounting.py`, `analyzers/mutation_sync.py` |
| 전략·전술·위험 판단 | `analyzers/`, [INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md](INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md), [config.py](../config.py), [strategy_registry.py](../strategy_registry.py), [THRESHOLDS.md](THRESHOLDS.md), [METHODOLOGY_DIGEST.md](METHODOLOGY_DIGEST.md) |
| 공통 운용 판단 | `analyzers/operations_console.py` (`build_operations_snapshot`), `analyzers/execution_planner.py`, 해당 판단 계약과 소비처 |
| PC 화면 / 모바일 | [app.py](../app.py), `pages/`, `ui/`, `web/`, [platform_api.py](../platform_api.py), [platform_api_core.py](../platform_api_core.py), [config.py](../config.py)의 `APP_NAVIGATION` |
| Advisor | 본체 `advisor/`, `chronos_mcp/`, 배포 원본 `config/chronos-advisor/`, 별도 `D:\chronos-system\chronos-advisor`의 `README.md`·`AGENTS.md` |
| 운영 감시·복구 | [broker_monitor.py](../broker_monitor.py), [server_notifications.py](../server_notifications.py), [health_check.py](../health_check.py), [backup_db.py](../backup_db.py), [EMERGENCY_PROTOCOL.md](EMERGENCY_PROTOCOL.md), [PLATFORM_NOTIFICATIONS_AND_RECOVERY.md](PLATFORM_NOTIFICATIONS_AND_RECOVERY.md), [PLATFORM_RECOVERY_REHEARSAL.md](PLATFORM_RECOVERY_REHEARSAL.md) |
| 연구·실험 | `D:\chronos-system\chronos-research`의 `README.md`, `HARNESS_VERIFICATION.md`, `DATA_CATALOG.csv`, `harness/`, `tests/`, `experiments/`, `reports/` |
| 시험·개발 격리 | 본체 `tests/`, [validate_development.py](../validate_development.py), [development_safety.py](../development_safety.py), `tests/conftest.py`, [PLATFORM_DEVELOPMENT_ISOLATION.md](PLATFORM_DEVELOPMENT_ISOLATION.md) |
| 저장·동기화 | [CHRONOS_STORAGE_LAYOUT.md](CHRONOS_STORAGE_LAYOUT.md), [handover_sync.py](../handover_sync.py) (동기화 기준은 [CHRONOS_DEV_PRINCIPLES.md](CHRONOS_DEV_PRINCIPLES.md)) |
| 현재 작업·미해결 | [TODO_NEXT.md](TODO_NEXT.md) 상단의 현재 상황, 관련 작업 인계 및 Git 커밋 기록 |
| 기존 결정·보관 | [HISTORY_INDEX.md](HISTORY_INDEX.md), `docs/archive/`, [CORE_GUARDRAILS.md](CORE_GUARDRAILS.md) (역사 보관), 관련 Phase·플랫폼 원본 문서 |
| 실패 사례 | [FAILURE_CASES.md](FAILURE_CASES.md) |
| 실제 시험·감사 증빙·역사 자료 | 본체 `logs/validation/`, `docs/audits/`, `docs/evidence/`, 보호된 `D:\chronos-system\chronos-data\development-materials\` (과거 정책·심사 이력은 `policy-review\`) |

## 5. 역할별 참조 안내

필요한 자료를 빠르게 찾기 위한 참고 묶음이며, 고정 읽기 순서나 모델 배정 규칙이 아니다.

| 역할·관점 | 주로 참고하는 자료 |
| --- | --- |
| 본체 개발·수정 | [CHRONOS_DEV_PRINCIPLES.md](CHRONOS_DEV_PRINCIPLES.md), [PLATFORM_DEVELOPMENT_ISOLATION.md](PLATFORM_DEVELOPMENT_ISOLATION.md), [인수인계서 §10.6 변경 영향표](../chronos_handover_v2026.08.02.md#106-변경-유형별-최소-영향-검사). 전략 변경 시 [방법론 정본](INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md), UI 입력 변경 시 [입력 분류 계약](PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md). |
| 검토·검증 | 변경 Diff·커밋 대상, [FAILURE_CASES.md](FAILURE_CASES.md), [PLATFORM_DEVELOPMENT_ISOLATION.md](PLATFORM_DEVELOPMENT_ISOLATION.md), 기존 증빙(`logs/validation/`, `docs/audits/`, `docs/evidence/`). |
| 현황 파악·인계·총괄 | [TODO_NEXT.md](TODO_NEXT.md) 상단, [인수인계서](../chronos_handover_v2026.08.02.md), [CHRONOS_STORAGE_LAYOUT.md](CHRONOS_STORAGE_LAYOUT.md), 보호된 현황 자료(`chronos-data\development-materials\`). |
| 전략 연구 | `chronos-research`의 `README.md`, `HARNESS_VERIFICATION.md`, `DATA_CATALOG.csv`. 필요 시 본체 [방법론 정본](INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md), [전략 수용 기준](STRATEGY_ACCEPTANCE_CRITERIA_V2.md). |
| 투자 상담 (Advisor) | `chronos-advisor`의 `AGENTS.md`, `README.md` (읽기 전용 MCP 14개 계약 유지). 배경 계약 필요 시 [인수인계서 §12](../chronos_handover_v2026.08.02.md#12-어드바이저의-자료-연결과-답변-계약). |

위 목록은 대표 진입점이며 필수 읽기 목록이 아니다. 기능별 위치나 연결 관계가 변할 때 해당 부분만 수정한다.
