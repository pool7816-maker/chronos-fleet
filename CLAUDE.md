# 크로노스 함대 — 개발 컨텍스트

## 프로젝트 개요
- Python/Streamlit 1.55 기반 투자 포트폴리오 관리 시스템
- 방법론/인수인계: 저장소 `chronos_handover_v2026.08.02.md`
- DB (공용): `G:\내 드라이브\chronos-fleet-db\chronos.db`

## 실행 환경
- Python venv: `D:\chronos-fleet\venv\Scripts\`
- 앱 실행: `cd D:\chronos-fleet && venv\Scripts\activate && streamlit run app.py`
- py_compile 검증: `D:/chronos-fleet/venv/Scripts/python.exe -X utf8 -m py_compile <file>`
- 매일 자동 수집: Windows 작업 스케줄러 `ChronosFleet_Collect` (09:00 + 15:00 KST + AtLogOn + StartWhenAvailable)

## Phase 31 운영 권위 계약 ⭐

- 공용 DB 후보가 없거나 둘 이상이면 fail-closed. **로컬 자동 폴백 금지**.
  `CHRONOS_ALLOW_LOCAL_DB=1`은 temp/local-dev 테스트 전용이다.
- 기본 지정 기록자: `DESKTOP-M39QKF4`. 계획된 전환만
  `CHRONOS_WRITER_HOST`로 수행한다. 보조 PC의 공용 DB 연결은 SQLite
  `query_only`로 강제된다.
- 수집은 `collect_lease`로 DB당 1개만 허용한다. stale lease는 TTL 12분 뒤
  자동 회복하며 원인 확인 전 직접 삭제하지 않는다.
- **페이지 단순 로드/rerun은 DB write·DDL·수집·백필·네트워크 0**.
  사용자가 누르는 입력/수집 버튼만 명시적 작업 경계다.
- 앱/수집 런타임에서 migration 금지. 지정 기록자에서
  `migrate_db.py --status` → `migrate_db.py --plan` →
  `migrate_db.py --apply` 순서로만 수행한다.
- 수동/자동 sqlite 백업은 모두 최근 **60개** 보관. DB 복원은
  `docs/EMERGENCY_PROTOCOL.md`의 검증 절차를 따른다.
- 운영 DB를 직접 수정하는 일회성 스크립트는 기본 dry-run +
  `--apply` + writer/schema/backup preflight 계약이 필수다.

## Phase 32 데이터 lineage 계약 ⭐

- `market_indicators.date`는 materialization 날짜다. 실제 원천 기준일은
  `indicator_meta.observation_date`, 확보 시각은 `retrieved_at`을 사용한다.
- 알 수 없는 관측일을 오늘로 채우지 않는다. `NULL`과 `degraded`가 정답이다.
- 값과 lineage는 같은 transaction으로 저장하며, meta 없는 레거시 값 갱신은
  무효화 trigger가 오래된 meta를 제거한다.
- 수집 상태 어휘는 `ok/degraded/failed`만 사용한다. 일부 누락·optional 실패는
  degraded(exit 0), critical 실패는 failed(exit 1)다.
- 실행·단계 원장은 `collection_run/collection_stage`, 비상 로그는
  `logs/collect_runs/*.json`이다. 과거 lineage는 거짓 소급 생성하지 않는다.

## Phase 33·34 연구 증거 계약 ⭐

- Phase 33 DHH는 기존 `corr_63d` 대비 증분 예측력을 입증하지 못해 생산 승격
  기각. 이는 EDV 자산 자체의 실패·매도 판정이 아니다.
- 자산 역할 감사(ARA)는 역할 충실도·함대 증분가치·중복성을 분리하고, 사전
  지정 역할이 아닌 기준으로 평가하지 않는다.
- 연구 상태는 `ROLE_OK/WATCH/ROLE_FAIL/PRELIMINARY/INSUFFICIENT`를 구분한다.
  연구 상태만으로 매도·교체·비중·밴드·격발을 자동 변경하지 않는다.
- 조정가격, inner join, no ffill, 상장 전 proxy 역채움 금지, 시간순 OOS,
  독립 에피소드, 실제 입력 snapshot/SHA가 기본 재현 계약이다.
- 현재 결론: QLD·AVUV·SGOV `ROLE_OK`; KMLM·CTA `NOT_REDUNDANT`이나 위기
  역할 표본 부족; RSSB·RSSY·GDE `PRELIMINARY`. 생산 전략·임계 변경 0.

## 로컬·GitHub·Google Drive 3자 동기화 계약 ⭐

- Git으로 추적되는 로컬 `master`와 실제 GitHub `origin/master`가 코드·문서
  정본이다. Google Drive 인수인계서는 검증된 정본의 배포 미러다.
- 세션 시작과 인계 전 `handover_sync.py --check`로 브랜치, 추적 파일 변경,
  실제 GitHub SHA, Drive 파일 SHA-256을 함께 확인한다.
- 사용자가 push를 승인한 변경은 `master` fast-forward → GitHub push 성공 →
  `handover_sync.py --apply` → `--check` 순서로 종결한다.
- `--apply`는 깨끗한 `master`와 로컬/추적 ref/실제 원격 SHA 3중 일치가
  확인될 때만 Drive 파일을 같은 폴더의 검증된 임시 파일로 원자 교체한다.
- Drive 경로가 없거나 G/H/I 후보가 둘 이상이면 fail-closed. 필요할 때만
  `CHRONOS_HANDOVER_MIRROR`에 정확한 대상 파일 경로를 지정한다.
- Drive 파일을 저장소로 자동 역복사하지 않는다. 충돌 시 Git 이력을 먼저
  통합·검증하고 GitHub가 확정된 뒤 Drive 미러를 갱신한다.

## 표준 업데이트 워크플로우 ⭐

**신규 기능·수정은 항상 Codex worktree 브랜치에서 작업 → 메인 master 로 fast-forward 머지.**

### 단계
1. **작업 브랜치 (worktree) 에서 구현**
   - 커밋 메시지: `feat(v2026.05.X-PhaseY①): 한글 설명`
   - 푸터: `Co-Authored-By: Codex Opus 4.8 <noreply@anthropic.com>`
   - 검증: py_compile + `pytest -m "not live_api"` (외부 API 무관 룰/스키마) 후 커밋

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
   - 문제 시 변경 범위와 Git 이력을 먼저 확인한 뒤 안전한 역커밋을 만든다.
     사용자 변경이 있는 작업 폴더에 `git reset --hard`를 사용하지 않는다.

5. **승인된 원격 배포·인계**
   - `git push origin master`
   - `venv\Scripts\python.exe -X utf8 handover_sync.py --apply`
   - `venv\Scripts\python.exe -X utf8 handover_sync.py --check`
   - 세 명령이 모두 성공해야 로컬·GitHub·Drive 일체화 완료로 보고한다.

### 하지 말 것
- ❌ master 에서 직접 편집/커밋
- ❌ `--no-ff` 머지 (히스토리 지저분해짐)
- ❌ 원격 push (`git push`) — 사용자가 명시적으로 요청할 때만
- ❌ worktree 삭제 전 머지 확인 누락

### 최근 히스토리 참고
- Phase 44 — `legacy_v5` 실제 지시와 `adaptive_growth_v1` 장기 목적지를 분리,
  현행 행동의 전환 정렬/비정렬 표시, 영구/가변 구조 시각화, 17개 전술 SSOT,
  성과 기간·표본 게이트·그림자 관찰, ASK 두 시간축 답변. 전략·주문·schema 변경 0
  (2026-08-02)
- Phase 43 — 2024년 거래원장 복구 표시, 장기 TWR와 최근 스냅샷 성과 분리,
  전체·코어·위성 범위와 SPY/QQQ/NTSX/RPAR 비교, 4분면·VIX 근거 공개,
  자산별 동적 밴드·CASH 목표추적·ASK 권위 가시화. 전략·주문·schema 변경 0
  (2026-08-01)
- Phase 42 — 현금 대사 완료 상태 UX, 성과 기간 가용성, SAHM 월간 cadence,
  Claude Opus 5, 밴드 소수 표기를 실사용 정합화. 전략·주문·schema 변경 0
  (2026-08-01)
- Phase 38 — 잘못된 이전 방법론 반영을 역커밋하고 올바른 2,648줄 원천으로
  `adaptive_growth_v1` M0 그림자 정책·CASH_EQUIV·migration 4 원장 구축.
  생산은 `legacy_v5`, 주문·비중 변경 0 (2026-08-01)
- Phase 34 — 전 코어 역할 감사: AVUV 포함 Stage C 완료, 젊은 스태킹 ETF는
  PRELIMINARY 고정, 자산 변경 없이 연구 증거 계약 확립 (2026-07-29)
- Phase 33 — EDV DHH 증분 신호 OOS 반증, 생산 승격 기각 (2026-07-28)
- Phase 32 — 관측일/수집일 lineage + 수집 실행·단계 3상태 원장 +
  meta 없는 값 갱신 자동 무효화 (2026-07-27)
- Phase 31-G — health 신호대잡음 정비: 원천 파생값 중복 경고 제거 +
  공식 발표주기 기반 FRED cadence + 임계표 내용 정합 검사 (2026-07-27)
- Phase 31 — 공용 DB fail-closed + 명시 migration + 지정 기록자/수집 lease +
  UI 단순 로드 무쓰기 + 위험 스크립트 격리 + Windows 3.13 안전 smoke (2026-07-26)
- `653ec89` 영속 스케줄러 이전 — 대시보드 읽기 전용 + holdings 자동 저장 (8종 UI의존 해소) (2026-06-13)
- `77cb4ed` 신선도 4층 배선 적대적 검증 (통합 테스트 11종 — 명목 아님 입증)
- `e87930c` 데이터 신선도 4층 완성 — value-cadence + manual + flatline 점검 + _frozen_days 정정 (2026-06-13)
- `f6602d7` TED 스프레드 발표 중단 적발·제거 (20-④ 전 시리즈 자동 점검 성과)
- `ef0d63a` Phase 20-⓪ — 경계 불안정 시 골든(본대 가속) 차단 확정 + 버그 헌팅 3건 (TLT 1M/MA5 주말)
- `0ff963f` Phase 20-③④ — 동적 노출(실현β/역할이탈) + FRED 신선도 전 시리즈 (2026-06-13)
- `65a4e93` Phase 20-②⑤ — 스마트 적립 관찰 로그(smart_split_log) + 분기 룰 분류 가이드
- `92bafde` Phase 20-① — Scenario Replay E2E 7종 (tests/test_scenario_replay.py — 핀 고정)
- `d1d71c4` USSLIND 발표 중단 적발(관측 2020-02) → 성장축 INDPRO_YOY 교체 (2026-06-13)
- `3572099` gear_state 사이클 경계 (GEAR_CYCLE_GRACE_DAYS=30 — 과거 이력 부활 방지)
- `ec84406` 거품 Z 룰 기준 정식(매월 1일) 정합 + `90d86a3` IWM MDD 폴백 (Crisis Type 1 복원)
- `beed173` Phase 19-⑤ — 정보성 4건 (3년 MDD/Crisis 경계 불안정/§5 환율/룰 발동 통계) (2026-06-12)
- `72ae609` Phase 19-④ — 스마트 적립 미리보기 (변동성 역가중+상관 페널티, 정보성 — 70/30 무변경)
- `b94f27b` Phase 19-③ — 매매 지시서 세금·환율 컨텍스트 (FIFO 양도차익 + §5 구간)
- `ebb5ad1` Phase 19-② — 실질 위험노출 카드 (EXPOSURE_FACTORS — 실질β/총노출/듀레이션/탄약)
- `7dd5ff4` Phase 19-① — 데이터 신뢰도 게이트 (ok/degraded/hold_new_buys/blocked — 수동 확인 강제)
- `f610290` Phase 18-④c — ICSA 회복 신호 정보성 표시 (백테 전, score 미연결) (2026-06-12)
- `018a9ec` Phase 18-④b — backtest_icsa_recovery.py (MA 비상승 가드 포함)
- `852c60d` Phase 18-④a — Layer 0 주간 윈도잉 수정 (_get_weekly_history, 백테 의도 복원)
- `9b2f065` Phase 18-③ — 경기 사이클 국면 라벨러 cycle_phase.py (NH 프레임) (2026-06-12)
- `1c84b33` Phase 18-② — 방향성 derived 5종 + FRED 관측 이력 backfill
- `86a8a95` Phase 18-① — 동행지표 3종 수집 (INDPRO/RSAFS/TCU)
- `fca605f` Phase 18-⓪ — FRED 관측 신선도 점검 + USSLIND 라벨 수정
- `2e1662c` 연속일 카운트 영업일 정합 + §4-3 60일 파킹 상태 추적 (2026-06-12)
- `5f36d9b` Phase 14-⑧ — 死코드 제거 (broadcast/settlement/journal CRUD) (2026-05-30)
- `0688052` Phase 14-⑦ — DB busy_timeout=30000 + 조회 인덱스 3종
- `d73c214` Phase 14-⑥ — AI 모델 단일 레지스트리 ai_models.py (+ Gemini 잘림/Opus 4.8)
- `cf28056` Phase 14-⑤ — run_regime(save=False) 읽기/쓰기 분리
- `3ff1974` Phase 14-B — 룰 회귀+스키마 테스트 (pytest -m "not live_api")
- `8da83fc` Phase 14-A — backup_db/health_check/mdd_52w 마이그/bat 환경독립
- `935cde9` Phase 13-⑧ — AI 컨텍스트 + SYSTEM_PROMPT v2026.05.27 (2026-05-27)
- `06ddbb6` Phase 13-⑦ — Streamlit Crisis Type + §4-2/§4-3 + 골든 + 70/30
- `a4b0b07` Phase 13-② — Crisis Type Classifier + scenario_log DB
- `9c5404f` Phase 13-① — IWM/AGG + QQQ/SPY 30d derived + 임계 6종
- `b0fd934` Phase 12-⑧ — pages/09_ask.py 신규 💬 AI 참모 (2026-05-22)
- `1a2fa7f` Phase 11 — 투자일지/리뷰결산 신규 페이지 (2026-05-08)

## 커밋 메시지 관례 (Korean)
```
feat(v2026.05.08-Phase11): 투자일지/리뷰결산 신규 페이지 + 매매달력 정리

- pages/08_review_journal.py 신규 (📓 투자일지 + 📊 리뷰결산 두 탭)
- analyzers/market_review_reader.py — G드라이브 멀티 PC reader
- 04_trades 5탭 → 2탭 단순화 (-1990줄)
- DROP TABLE: trade_journal/broadcast_log/review_settlement/prediction_verdict

Co-Authored-By: Codex Opus 4.8 <noreply@anthropic.com>
```

## 주요 파일
- `config.py` — 임계값·룰 상수 (MOVE_THRESHOLDS, WHIPSAW_FILTER, SKEW_BRAKE, INFLATION_SPECIAL, BUBBLE_LAYER1)
- `ai_models.py` — **Phase 14-⑥ AI 모델 단일 레지스트리** (AI_MODELS provider/api_id/label + Gemini 호출 헬퍼). 모델 ID 변경은 여기 한 곳만.
- `health_check.py` — **Phase 14-③ 시스템 점검** (경로/secrets/스키마/신선도 [OK/WARN/FAIL])
- `backup_db.py` — DB 백업 (sqlite backup API, backups/ 최근 60개 유지)
- `measure_reviews.py` — **Phase 14 일지 절단·토큰·비용 측정** (count_tokens)
- `database.py` — 공용 DB fail-closed 해상 + secondary query_only + SQLite CRUD
- `schema_migrations.py` / `migrate_db.py` — 명시적 version/checksum migration
  (v3: indicator lineage + collection run/stage, v4: adaptive 정책 원장)
- `collect_lease.py` — 지정 기록자 + 단일 수집 lease
- `analyzers/regime.py` — 레짐 판정·action_items 생성 (run_regime(save=True/False), evaluate_regime, _judge_*, _build_action_items)
- `analyzers/period_analytics.py` — 4분면 좌표 + period_snapshot 일별 (Phase 8)
- `analyzers/cycle_phase.py` — **Phase 18-③ 경기 사이클 국면 라벨러** (선행/동행/후행 3축 추세 다수결 → 회복/성장/둔화/침체. 정보성 — 매매 연결 ❌)
- `analyzers/bubble_zscore.py` — §2-E Layer 1 거품 Composite Z-score (옵션 D)
- `analyzers/snapshot_engine.py` — Phase 9 누적 문서 엔진 (compute_period_aggregate, build_*_document, rebuild_recent)
- `analyzers/portfolio_state.py` — Phase 10-B 함대 일별 자동 스냅샷 (auto_snapshot_portfolio_state)
- `analyzers/market_review_reader.py` — Phase 11 G드라이브 멀티 PC reader
- `pages/01_dashboard.py` — 메인 전황판 UI (5탭 + 4분면 + Annex D 4단계 패널 + 선행 좌표)
- `pages/04_trades.py` — 매매달력 (2탭: 매매 입력 + 포트폴리오 현황 + 함대 시계열)
- `pages/07_ai_analysis.py` — AI 분석 (Opus 5/Fable 5/Gemini 3.6/ChatGPT + Layer 0/1 자동 컨텍스트, ai_models 사용)
- `pages/08_review_journal.py` — Phase 11 (투자일지 + 리뷰결산)
- `pages/09_ask.py` — **Phase 12-⑧ 신규 💬 AI 참모 chat-style** (multi-turn + 일지 자동 컨텍스트, _JOURNAL_CAP 전문 포함)
- `collect_all.py` — 매일 09/15 KST 지정 기록자 수집 + lease + 3상태 stage 원장 +
  indicator lineage + period_snapshot/portfolio_daily_state/period_document

## DB 테이블 (활성)
- `regime_log`, `action_log`, `hysteresis_state`, `ammo_snapshot`, `factor_position`
- `market_indicators`, `portfolio_etf`, `qqq_sma`, `put_call_history`
- `manual_indicators`, `portfolio_holdings`, `trades`
- **`period_snapshot`** (일별 4분면 + 거품), **`period_document`** (주/월/분기/연간 누적 회고)
- **`portfolio_daily_state`** (일별 함대 자동 스냅샷)
- **`early_warning_log`** (Phase 12 — Layer 0 조기경보 일별)
- **`scenario_log`** (Phase 13 — Crisis Type 진입/전환 이력)
- **`indicator_meta`** (Phase 32 — 지표 source/관측일/확보시각/run/파생 입력)
- **`collection_run`**, **`collection_stage`** (Phase 32 — 수집 실행·단계 3상태 원장)
- **`strategy_policy_snapshot`**, **`strategy_migration_state`** (Phase 38 —
  adaptive_growth_v1 M0 그림자 정책·전환 상태, 주문 권한 없음)
- `external_intelligence` (미사용)

## 자산 교체 운영 절차 ⭐ (Phase 15)
**위성 추가/교체**: 작업 0. trades 에 매매만 기록하면 매일 수집이 자동 인식
→ yfinance 가격을 portfolio_etf 에 저장(`portfolio_state.auto_snapshot`) → 익일부터
daily_ret·성과리포트 자동. (config 코어가 아닌 티커는 전부 위성 자동 분류.)

**코어 자산 교체** (예: QLD → 다른 ETF): **`config.PORTFOLIO_TICKERS` 에 한 줄 등록**이 전부.
```python
{"ticker": "NEW", "weight": 0.10, "min": 0.07, "max": 0.14,
 "survival": 0.05, "label_kr": "설명"},   # weight 합 = 1.0 유지
```
- 등록 안 하면: 코드는 안 깨지나 **위성으로 강등** → 가격·성과는 나오되 70/30 적립·밴드 등
  **전략 로직에서 누락**. 정식 편입하려면 반드시 등록.
- 성과 리포트(`analyzers/performance.py`)·daily_state 는 **티커 비의존**이라 코드 수정 불필요.
- ⚠️ 미국 ETF 는 한국시간 기준 1일 지연(월요일 종가 → 화요일 새벽 반영). daily_ret=0 인
  월/일요일은 정상 (성과리포트가 0 자동 필터). 버그 아님.

## regime_log 신규 컬럼
**Phase 12 (v2026.05.22)**: `layer0_score / layer1_score / light_4tier / amber_first_seen / cutloss_mode`
**Phase 13 (v2026.05.27)**: `scenario_type / panic_release / golden_signal / skew_divergence / vix_move_joint`

## DROP된 테이블 (Phase 11)
- ❌ `trade_journal` — G드라이브 시장 분석 폴더로 대체
- ❌ `broadcast_log` — 사용자 미사용 의도
- ❌ `review_settlement` — period_document.commander_note 로 대체
- ❌ `prediction_verdict` — broadcast_log 종속

## 페이지 구조 (사이드바 순서)
1. `dashboard` — 5탭 (현재/주간/월간/분기/연간 + 4분면 + 누적 회고)
2. `manual input` — 수동 입력 허브
3. `history` — 과거 기록
4. `trades` — 매매달력 2탭 (매매 입력 + 포트폴리오 현황 + 함대 시계열)
5. `comparison` — 포트폴리오 vs BM
6. `backtest` — 백테스트
7. `ai analysis` — AI 분석 (Claude/Gemini 4모델 + fleet_state 자동 컨텍스트)
8. **`review journal`** — Phase 11 (📓 투자일지 + 📊 리뷰결산)
9. **`ask`** — **Phase 12-⑧ 신규 💬 AI 참모** (chat-style multi-turn + 시스템/함대/일지 자동 컨텍스트)
