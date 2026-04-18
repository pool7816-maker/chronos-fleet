# 크로노스 함대 — 개발 컨텍스트

## 프로젝트 개요
- Python/Streamlit 1.55 기반 투자 포트폴리오 관리 시스템
- 방법론: `G:\내 드라이브\GitHub for Desktop\chronos_handover_v4_6.md`
- DB (공용): `G:\내 드라이브\chronos-fleet-db\chronos.db`

## 실행 환경
- Python venv: `D:\chronos-fleet\venv\Scripts\`
- 앱 실행: `cd D:\chronos-fleet && venv\Scripts\activate && streamlit run app.py`
- py_compile 검증: `D:/chronos-fleet/venv/Scripts/python.exe -X utf8 -m py_compile <file>`

## 표준 업데이트 워크플로우 ⭐

**신규 기능·수정은 항상 Claude Code worktree 브랜치에서 작업 → 메인 master 로 fast-forward 머지.**

### 단계
1. **작업 브랜치 (worktree) 에서 구현**
   - 커밋 메시지: `feat(v4.X-PhaseY①): 한글 설명`
   - 푸터: `Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>`
   - 검증: py_compile + 스모크 테스트 (DB/scenario) 후 커밋

2. **머지 전 체크**
   - `cd D:\chronos-fleet && git log --oneline -3` (master 포인터 확인)
   - `cd <worktree> && git log --oneline -3` (feature 브랜치 선두 확인)
   - `git merge-base --is-ancestor <master-HEAD> <feature-HEAD>` → fast-forward 가능 확인
   - 메인 저장소 `git status` 에 충돌 가능 변경 없는지 확인

3. **Fast-forward 머지 (master 직행)**
   ```bash
   cd D:\chronos-fleet
   git merge <worktree-branch> --ff-only
   ```
   - ⚠️ 반드시 `--ff-only` 사용 (merge commit 생성 금지)
   - 충돌 시 worktree 에서 rebase 후 재시도

4. **사용자 검증**
   - Streamlit 재시작 + 브라우저 Ctrl+Shift+R
   - 문제 시 되돌리기: `git reset --hard <이전-master-커밋>`

### 하지 말 것
- ❌ master 에서 직접 편집/커밋
- ❌ `--no-ff` 머지 (히스토리 지저분해짐)
- ❌ 원격 push (`git push`) — 사용자가 명시적으로 요청할 때만
- ❌ worktree 삭제 전 머지 확인 누락

### 최근 히스토리 참고
- `0635d34` (Phase 2 이전 마지막 master)
- `fcad18a` Phase 2-⑤ 외부 시각 아카이브 — 2026-04-19 master 반영 완료

## 커밋 메시지 관례 (Korean)
```
feat(v4.7-Phase2⑤): 일간 일지 PART 9 외부 시각 아카이브 broadcast_log 연동

- FORM_LABELS["daily"] 에 PART 9 "📺 외부 시각 아카이브" 추가
- _render_broadcast_archive(date): 당일 broadcast_log read-only expander
- 레거시 호환: pad 로직으로 자동 처리

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
```

## 주요 파일
- `config.py` — 임계값·룰 상수 (MOVE_THRESHOLDS, WHIPSAW_FILTER, SKEW_BRAKE 등)
- `database.py` — SQLite 스키마·CRUD (DB_PATH, init_new_tables, migrate_*)
- `analyzers/regime.py` — 레짐 판정·action_items 생성 (analyze, _judge_*, _build_action_items)
- `pages/01_dashboard.py` — 메인 전황판 UI
- `pages/04_trades.py` — 매매/일지/결산 탭

## DB 테이블
- `regime_log`, `action_log`, `trade_journal`, `broadcast_log`, `review_settlement`
- `hysteresis_state`, `ammo_snapshot`, `factor_position`, `portfolio_etf`, `market_indicators`
