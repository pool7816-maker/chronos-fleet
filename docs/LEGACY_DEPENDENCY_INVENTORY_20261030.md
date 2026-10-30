# 구 코드 사용처·삭제 후보 1차 조사

기준 `546ccb4`와 W01/W02 worktree. 삭제·DB 정비·과거 hash 수정·worktree 정리는 수행하지 않았다.
추적 소스의 직접/지역 import·문자열·CLI·설치/예약·시험·메뉴, 복구 inventory·frozen closure를 읽었다.
**개인 복구본/모든 capsule 내부·옛 worktree의 변경/소유권은 전수 감사하지 않았다.**
검색 결과 없음만으로 삭제를 확정하지 않는다. 조건부 후보도 역사/복구와 대체 완료 증거가 필요하다.

| 대상 | 확인된 실제 사용·시험 | 복구/역사 경계와 판정 |
|---|---|---|
| 입력 센터 네 거시 폼 | 활성 페이지 AAII/ISM 2종/FMS 저장 4곳 | 자동 primary 미전환. 원본별 발행/공통 소비·API/역사 호환 후 해당 폼만 조건부 제거 |
| `pages/02_manual_input.py` `_save_manual_value`, `_latest` | 4폼이 직접 호출 | 마지막 호출과 대체가 닫힌 뒤 심볼별 조건부 삭제 |
| `_next_release_*`, `_nth_business_day_of_month`, `_nth_weekday_of_month` | AAII/ISM/FMS 안내, nth weekday는 FMS 사용 | 중앙 달력·공휴일/DST 대체 검증 필요. 현재 미사용 아님 |
| `_market_latest` | 임금·지역 연은·CFNAI 자동 패널 | 유지. 수동 helper와 묶어 삭제 불가 |
| `manual_observations.py` / `manual_indicators` | UI/API 사전·regime·health·MCP records·cash/profile | receipt·관측·제약/현금·migration·복구 DB 공유. 역사 키/테이블 보존 |
| `platform_observation_commands.py` | target·row hash·새 기록, 공통 명령/API/UI | 이전 UUID/body replay·receipt 조회 보존. 자동 항목의 새 명령만 후속 차단 |
| `advisor/providers/*` | `check_codex_subscription.py`, `check_advisor_recovery.py`, provider/API/근거/smoke 시험 import | 진단 CLI가 남음. private advisor 복구 전수 미확인. 전체 삭제 근거 없음 |
| 공통 `advisor/`, `chronos_mcp/` | 읽기·증거·계산, setup_chronos 관리 템플릿 | ADVISOR 복구 역할. 본체 AI 폼 제거를 엔진 폐기로 해석하지 않음 |
| 옛 dashboard/comparison 페이지 | 메뉴 제외. comparison은 integration/future-event/trade-panel/UI-write 감사 대상 | 격리 보존·조건부 정리 후보. 시험 의도 이전·private capsule/역사 복원 확인 필요 |
| `pages/06_backtest.py` | 메뉴 제외. backtest/current-authority/dynamic-policy/nav 시험 | 자본/현금/체결/cycle 검증 전 재노출 금지. W09 이후에도 삭제 영향 별도 검토 |
| `legacy_v5` 참조 | config/policy_adapter 설명·옛 비교/백테스트·수집 누출 방지 주석 | 역사 replay·회귀 비교 보존. 문자열 일괄 삭제·현재 fallback 재연결 금지 |
| `link_legacy_cash.py` / `legacy_cash_rules.py` | 독립 dry/apply CLI·trade_grouping/maintenance 시험·새 account_ledger_review의 공통 regex | 실제 적용 없이 규칙만 공통 사용. 거래 그룹 복원/정비 필요성 감사 전 유지·실행 금지 |
| 삭제 이력의 `import_trades.py` | 새 historical_trade_origin의 명시 SHA/AST literal 대조 | private blob bytes만 보관. 작업 트리 복원·import/exec·과거값 회귀 금지; 원본/초기 자본 인증 아님 |
| `cleanup_orphan_keywords.py` | CLI·phase28/maintenance 시험 | 미래 자동 키와 중첩 가능. 새 원본 경로 충돌 조사 전 유지·자동 실행 금지 |
| `reconcile_local_fallback.py` | 독립 대조 CLI·db_resolution 시험 | 비교/복구 지원 필요성 확인 전 유지. retired DB 재연결 허가 아님 |
| annex runtime registry/generation runtime·archived runners | import closure·manifest 파일 집합 검증 | source-at-capture/frozen 코드·SHA 보존. 옛 bundle/pin/hash 불변 |
| recovery kit/vault·drive backup | DB/개인 inventory·복호화·전송 CLI/시험 | CONFIG/CREDENTIALS/ADVISOR/RUNTIME_ARCHIVE 역할, NEW/KEEP_ALL. 실패/이전 자료도 유지 |
| 옛 worktree/branch | Git에서 본체·현 worktree·기존 인계·과거 checkout 존재 확인 | 미반영 변경·소유·복원 참조 미확인. 기존 archive 거절 반복/강제 정리 금지 |

다음 삭제 검토는 지표별 대체 완료 → 현재 호출/CLI/설치/예약/시험 재확인 → 선택 private
kit/capsule/source-at-capture 및 복원 경로 대조 → Git/보관 복원 경로·새 closure/회귀 검증 순이다.
미확인은 그대로 남기며 과거 원문/SQL/서명/hash를 덮지 않는다. 확정된 심볼만 후속 삭제한다.
운영 원장·연구·인증·복구본은 코드 정리 대상이 아니다.

**즉시 삭제 가능 인증은 0개**다. 가장 이른 조건부 후보는 W04 완료 후의 개별 수동 폼/전용 helper다.
