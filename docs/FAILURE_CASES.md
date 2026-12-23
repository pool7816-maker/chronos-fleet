# Chronos 실패·주의 사례

반복 시행착오를 줄이기 위한 짧은 기록이다. 모든 오류나 개별 실행을 누적하는 장부가 아니며, 미해결 과제의 추적은 [TODO_NEXT.md](TODO_NEXT.md), 상세 계약은 해당 기술 문서, 원본 증빙은 기존 보관 위치(`logs/validation/`, `docs/audits/`, `docs/evidence/`, 보호된 `D:\chronos-system\chronos-data\development-materials\`)에 연결한다.

아래 목록은 **실제 실패·운영/작업 시행착오**, **관측된 코드 문제(소스 문언 확인)**, **미확인 상태**를 구분한다. 코드 사례는 소스 문언을 확인한 기록이지 운영 데이터를 수정하거나 전체 실환경 시험으로 검증했다는 뜻이 아니며, 이 문서만으로 전체 코드 수정에 착수하지 않는다.

## 1. 실제 실패·운영 및 작업 시행착오

| 사례 | 증상·사실 | 교훈 및 관련 근거 |
| --- | --- | --- |
| 오래된 작업 사본의 지침 오인 | 등록된 109개 루트에서 `AGENTS.md` 11종, `CLAUDE.md` 59종 등 버전 차이가 확인됐다. | 작업 시작 시 현재 정본 위치와 배정 작업 사본을 먼저 구분한다. 역사 worktree는 일괄 삭제·편집하지 않는다. [CHRONOS_MAP.md](CHRONOS_MAP.md). |
| 모델·도구 적격성 검증의 반복 | 상세 개발 정책 B안 심사 과정에서 실제 검토 미실행·환경 불일치·반복 재감사가 이어졌다(잠정 8/9회, 2026-12-23 Claude 웹 회신 PASS_WITH_NOTES이나 실행 적격·정식 채택 미확정). | 제품명·형식 증빙을 성과와 혼동하지 않는다. 미구축 절차를 일상 개발 관문으로 삼지 않으며(E-01), 비차단 권고 하나 때문에 재감사를 반복하지 않는다(E-02), 효력 종료 문서 참조로 실제 기술 보호가 사라지거나 옛 절차가 부활하지 않도록 구분한다(E-03). 원본은 `chronos-data\development-materials\policy-review\` 역사 보관. |
| 운영 설치 환경에서 시험 거부 | `chronos.local.json`이나 상속된 `CHRONOS_*` 환경변수가 있는 상태에서 시험 시 `INSTALLED_PROFILE` / `AMBIENT_CHRONOS_ENV`로 차단된다. | 운영 설치 설정을 삭제하거나 worktree에 복사하지 않고, 미설정 개발 worktree와 깨끗한 시험 프로세스를 사용한다. [development_safety.py](../development_safety.py), [PLATFORM_DEVELOPMENT_ISOLATION.md](PLATFORM_DEVELOPMENT_ISOLATION.md). |
| 산출물 저장 위치 혼동 | Codex 대화별 C 드라이브 시각화 폴더(`C:\Users\Administrator\.codex\visualizations\...`)의 정책·심사 산출물이 Chronos 정본 보관 위치와 분리됐다. | 프로젝트 산출물은 지도에서 안내하는 실제 Chronos 위치에 보관한다. [CHRONOS_MAP.md](CHRONOS_MAP.md), [CHRONOS_STORAGE_LAYOUT.md](CHRONOS_STORAGE_LAYOUT.md). |
| 과거 설치 경로 잔존 | 2026-11-26 이전 경로(`D:\chronos-fleet`, `D:\chronos-data`, `D:\chronos-advisor`)가 문서와 일부 보조 코드에 남아 있었다. | 현재 설치 루트(`D:\chronos-system\...`) 기준으로 참조를 정리한다. 코드 경로 정리(`check_chronos_mcp_scope.py`, `generation_snapshot_audit.py`, `setup_broker_credentials.ps1` 등)는 별도 변경으로 추적한다. [CHRONOS_STORAGE_LAYOUT.md](CHRONOS_STORAGE_LAYOUT.md), [TODO_NEXT.md](TODO_NEXT.md). |
| 원장 경보의 허위 복구/재경보 | 이전 조사에서 12/21 수집본 교체 뒤 확인서 완성 전 복구 판정 및 재경보 발생이 관측됐다. | 해소 증거 없는 복구 전이가 발생할 수 있는 구조([broker_monitor.py](../broker_monitor.py) 182~195행, [server_notifications.py](../server_notifications.py) 436~456행). 실제 예외 처리 및 전면 개선은 기존 별도 HOLD 대상이다. [TODO_NEXT.md](TODO_NEXT.md). |
| 오래된 화면·역사 재현 코드와 현행 기능 혼동 | 구 `pages/01_dashboard.py`, `pages/05_comparison.py`, 격리된 `pages/06_backtest.py`가 저장소에 공존한다. | [config.py](../config.py)의 `APP_NAVIGATION`(1171~1200행)은 이들을 회귀·보관·격리 용도로 구분한다. 중복이라는 이유로 삭제하거나 현재 활성 메뉴에 복원하지 않는다. [PHASE81_RUNTIME_SAFETY_AND_BACKTEST_QUARANTINE.md](PHASE81_RUNTIME_SAFETY_AND_BACKTEST_QUARANTINE.md). |

## 2. 관측된 코드 문제 (소스 문언 확인 · 실환경 전체 영향 미확인)

| 사례 | 확인된 코드 위치·동작 | 교훈 및 미확인 상태 |
| --- | --- | --- |
| 금융 데이터 조회 오류를 정상 숫자로 반환 | [analyzers/exposure.py](../analyzers/exposure.py) 40~54행(`_load_cash_usd`): DB 조회 예외를 `0.0`으로 반환해 노출·탄약 계산에 전달한다. | 정상 0달러와 조회 실패를 구분해야 한다. **미확인:** 실제 금융 장애 발생 여부 및 USD 0.32 차이와의 관련성은 미확인. [TODO_NEXT.md](TODO_NEXT.md). |
| 미확인 전술을 정상 미발동으로 처리 | [analyzers/regime.py](../analyzers/regime.py) 132~153행(`_get_hysteresis` 예외 시 `"INACTIVE"` 반환), 968~974행(`skew is None` 시 `active=False` 반환), 4495~4497행(`SKEW_BRAKE` 상태 매핑). | 판단 불가(미확인)와 유효한 정상·해제를 구분해야 한다. **미확인:** 전체 실환경 파생 영향은 미검증. [TODO_NEXT.md](TODO_NEXT.md). |
| 주·월간 행동 조회 오류를 0건 처리 | [analyzers/period_analytics.py](../analyzers/period_analytics.py) 257~270행(`get_weekly_action_count`), 605~618행(`get_monthly_action_count`): 조회 예외 시 `0`을 반환한다. | 정상 0건과 조회 실패를 구분해야 한다. **미확인:** 실제 보고서·운영 화면 영향은 미검증. |
