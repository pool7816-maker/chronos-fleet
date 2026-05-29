# Phase 14 — 운영 기반 정비 (Hardening) 작업 계획서

> 작성: 2026-05-30 / 기준 문서: chronos_handover_v2026.05.27.md
> 목적: **새 기능 추가가 아니라**, Phase 13까지 구현된 시스템을 노트북·데스크탑 어디서든
> 안전하게 오래 굴러가게 만드는 정비. (총보고서 + 코드 검증 기반)

## 절대 원칙 (모든 단계 공통)
- ❌ 투자 룰 판정 결과를 바꾸지 않는다 (14-④ 골든 테스트로 동치 증명).
- ❌ 기존 DB 데이터 삭제 금지. `migrate_drop_deprecated_tables()` 외 임의 DROP 금지.
- ✅ G드라이브 단일 DB 작업 전 **반드시 백업**(14-⓪).
- ✅ 노트북 `C:\chronos-fleet` + 데스크탑 `D:\chronos-fleet` 둘 다 동작 기준.
- ✅ 각 배치마다 py_compile + 스모크 검증 → worktree 커밋 → master `--ff-only` 머지.
- 커밋: `feat(v2026.05.30-Phase14-⓪~⑩): 한글` / `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`

---

## 검증된 문제 (코드 대조 완료)

| # | 문제 | 근거 (worktree 기준) | 심각도 |
|---|---|---|---|
| 1 | bat 경로 하드코딩 + 로그 폐기 | `run_collect.bat:2` `cd /d D:\...` + `> nul 2>&1` | 노트북 실행 실패 |
| 2 | **mdd_52w 마이그 미호출 (실버그)** | CREATE TABLE `database.py:70-91` 누락 / INSERT `:194` 사용 / `migrate_portfolio_etf()` `:1271` 정의만, init 체인 `:595-601`에 없음 | 새 DB 저장 실패 |
| 3 | run_regime 조회+저장 혼합 | `regime.py:3492` → `save_hysteresis :3905` + `_save_regime_log :3908` 무조건 / AI 호출 `09_ask.py:67`, `07_ai_analysis.py:122` | 불필요 DB 쓰기 경합 |
| 4 | AI 모델 ID 3중 복제 | `_GEMINI_ID_MAP`/`_MODEL_OPTIONS` 가 07/08/09 동일 중복 | 변경 누락 위험 |
| 5 | DB 연결 산재 | `sqlite3.connect` 직접: `regime.py` 21곳·`01_dashboard.py` 4곳 | lock/timeout |
| 6 | 死코드 (DROP 테이블 참조) | `database.py` `save_broadcast :1515`/`upsert_settlement :1585`/`trade_journal CRUD :1475`/`migrate_broadcast_log :1334`/`migrate_review_settlement :1349` | 호출 시 에러 |
| 7 | 대형 파일 | `regime.py` ~3700 / `01_dashboard.py` ~2800 / `database.py` ~1900 | 수정 위험 |
| 8 | 테스트 외부 API 의존 | `tests/`에 `test_collectors.py`만, 룰 테스트 0 | 회귀 미탐지 |

---

## 실행 순서 (배치 단위 — 안전 → 위험)

### 배치 A — 무위험 Quick-Win (1 커밋)
**14-⓪ DB 백업 도구** `backup_db.py` (신규)
- DB_PATH → `chronos-fleet-db/backups/chronos_YYYYMMDD_HHMMSS.db` 복사, 최근 N개만 유지.
- 모든 마이그/수집 전 1회 실행 권장. health_check에서도 호출.
- 검증: 실행 후 백업 파일 생성 확인.

**14-① mdd_52w 마이그 안정화** `database.py`
- (a) CREATE TABLE `portfolio_etf`에 `mdd_52w REAL` 추가 (`:88` corr_252d 다음).
- (b) init_new_tables 마이그 체인(`:601` 뒤)에 `migrate_portfolio_etf()` 추가.
- 검증: 임시 새 DB → `init_db()` → `PRAGMA table_info(portfolio_etf)`에 mdd_52w 존재 / 기존 DB no-op 확인.
- 리스크: 없음 (ADD COLUMN IF 형태, 멱등).

**14-② bat 환경독립화** `run_collect.bat`
- `cd /d "%~dp0"`, `if not exist logs mkdir logs`, `venv` 존재 시 activate, stdout/stderr를 `logs\collect_log.txt`에 append.
- 검증: 데스크탑 D에서 실행 + (가능 시) 노트북 C 경로 가정 검토 + 로그 생성 확인.

**14-③ health_check.py** (신규, ROI 최고)
- 출력: repo 경로 / DB 경로·존재 / secrets.json·키 3종(FRED/ANTHROPIC/GEMINI) / 필수 테이블·컬럼 / 최근 수집일(market_indicators VIX) / logs 폴더 / G드라이브 vs 로컬 fallback.
- `[OK]/[WARN]/[FAIL]` 사람이 읽는 포맷. exit code로 CI 활용 가능.
- 검증: 데스크탑 실행, WARN/FAIL이 명확한지.

→ **머지 게이트 A**: py_compile 통과 + health_check 정상 출력 → master ff-merge.

---

### 배치 B — 테스트 토대 (1 커밋, 14-⑤ 이전 필수)
**14-④ 룰 회귀 테스트 + 스키마 테스트** `tests/` (신규)
- `tests/conftest.py`: 임시 sqlite + fixture(고정 지표값) 헬퍼, `pytest.ini`에 `live_api` marker.
- `test_database_schema.py`: 새 DB `init_db()` 후 필수 테이블/컬럼(특히 `portfolio_etf.mdd_52w`, regime_log Phase12/13 컬럼, scenario_log) 존재.
- `test_regime_golden.py`: **고정 입력 → `run_regime()`(또는 추출 함수) 결과 dict 스냅샷** = 14-⑤ 분리 전후 동치 증명용 골든.
- `test_regime_phase13.py`: Crisis Type 1/2/3, §4-2 SKEW, §4-3 VIX+MOVE, 골든 시그널, 패닉 해소, 70/30 코어8 후보.
- `test_regime_layer0.py`: Layer0/1 점수 + Annex D Green/Amber/Orange/Red.
- 외부 API 무의존 (`pytest -m "not live_api"`로 통과).
- 검증: `python -m pytest tests/ -m "not live_api" -v` 전부 통과.
- 리스크: 없음 (테스트만 추가). **이 배치가 C의 안전핀.**

→ **머지 게이트 B**: 테스트 통과 → master ff-merge.

---

### 배치 C — 구조 정비 (테스트 게이트 통과 후, 2 커밋)
**14-⑤ run_regime 읽기/쓰기 분리** `regime.py` + 호출부
- `evaluate_regime() -> dict`: 판정만 (기존 run_regime 본문 이동, 저장 호출 제외).
- `run_regime(save: bool = True)`: `result = evaluate_regime()` 후 `save`시에만 `save_hysteresis`+`_save_regime_log`.
- 호출부 교체: AI 컨텍스트 `07_ai_analysis.py:122`, `09_ask.py:67` → `run_regime(save=False)`. 수집/대시보드 메인 = `save=True` 유지.
- 검증: 14-④ 골든 스냅샷 **동일** / `save=False` 전후 regime_log·hysteresis row 수 불변 / `save=True` 오늘 로그 갱신 정상.
- 리스크: **높음** (룰 엔진) → 골든 테스트로 동치 강제.

**14-⑥ AI 모델/호출 중앙화** `ai_models.py` (신규) + 07/08/09
- `AI_MODELS` 딕셔너리: key→{provider, api_id, label}. **값은 현재 코드에서 추출**(claude-opus-4-7 / claude-sonnet-4-6 / gemini-3.5-flash / gemini-3.1-pro-preview). ⚠️ 보고서 예시 ID 복붙 금지.
- 공통 호출 `call_ai(model_key, ...)` + 키 없을 때 친절 메시지 + HTTP 오류 원문 일부 노출.
- 07/08/09의 `_MODEL_OPTIONS`/`_GEMINI_ID_MAP`/`_GEMINI_MODELS` 제거 → import 통일.
- 검증: 세 페이지 동일 모델 목록 / 키 유무에 따른 동적 노출 / 한 곳 수정이 3페이지 반영.
- 리스크: 중 (UI 동작). 모델 동작 회귀는 수동 1회 호출로 확인.

→ **머지 게이트 C**: 골든 동치 + 테스트 + 수동 AI 1회 → master ff-merge.

---

### 배치 D — DB 안정성 (1 커밋)
**14-⑦ 연결 옵션 + 인덱스** `database.py` (+ 점진적 호출부)
- `get_connection()`: `os.makedirs(dirname, exist_ok=True)` + `sqlite3.connect(DB_PATH, timeout=30)` + `PRAGMA busy_timeout=30000`.
- 인덱스: `idx_market_indicators_keyword_date`, `idx_portfolio_etf_ticker_date`, `idx_regime_log_date` (IF NOT EXISTS).
- 직접 `sqlite3.connect`는 **한꺼번에 바꾸지 않음** — 핵심 경로(수집/대시보드 메인)부터 점진 통일.
- ⚠️ WAL 보류 (G드라이브 동기화 충돌 위험). busy_timeout은 **동일 PC 동시성만** 해결 — 교차 PC sync 충돌은 14-⓪ 백업으로 방어.
- 검증: collect + 대시보드 동시 조회 시 lock 감소 / 인덱스 생성 확인.
- 리스크: 중 (PRAGMA/인덱스 멱등이라 낮음).

→ **머지 게이트 D**.

---

### 배치 E — 레거시 정리 (1 커밋)
**14-⑧ 死코드 격리** `database.py` → `database_legacy.py`
- 대상: `save_broadcast`/`update_broadcast`/`delete_broadcast`(`:1515~`), `upsert_settlement`(`:1585~`), `trade_journal` CRUD(`:1475~`), `migrate_broadcast_log`(`:1334`), `migrate_review_settlement`(`:1349`).
- **선행 검증**: `rg "save_broadcast|upsert_settlement|trade_journal|broadcast_log|review_settlement"` 로 pages/analyzers 호출 0 확인 → 호출 없으면 `database_legacy.py`로 이동(안전) 또는 삭제.
- `migrate_drop_deprecated_tables()`는 **유지**(현 운영 정리 로직).
- 검증: 앱/수집 import 오류 0 / 테스트 통과.
- 리스크: 낮음 (이미 死코드).

→ **머지 게이트 E**.

---

### 배치 F — 대형 파일 분할 (조건부 보류)
**14-⑨ 분할** — ⚠️ **기본 보류.** "줄 수"만으로 하지 않음.
- 14-④ 테스트가 충분히 쌓이고, 실제 수정 통증이 생길 때만 착수.
- 착수 시 후보: `regime.py`→core/layer0/crisis/actions/persistence, `database.py`→db/schema·migrations·repositories, `01_dashboard.py`→panels/annex_d/phase13.
- 단독 유지보수 환경에선 과분할이 오히려 해 → 보류를 기본값으로.

---

### 배치 G — 문서 (1 커밋)
**14-⑩ 문서 갱신** `CLAUDE.md` + `README.md`(신규) + 인수인계
- 노트북 C / 데스크탑 D 경로 차이, bat는 자기 위치 기준, 작업 스케줄러 설정, `health_check.py`·`backup_db.py` 사용법, DB 경로 탐색·secrets.json 위치, 문제 발생 체크리스트.
- 목표: 새 PC에서 10분 내 복구.

---

## 최종 완료 기준 (DoD)
- [ ] run_collect.bat가 C/D 어디서나 동작, `logs\collect_log.txt` 자동 생성.
- [ ] 새 DB에서 `portfolio_etf.mdd_52w` 자동 생성.
- [ ] health_check.py가 상태를 명확히 출력.
- [ ] AI 컨텍스트 조회(save=False) 시 DB 로그 미저장.
- [ ] AI 모델 목록 한 곳 관리.
- [ ] 룰 테스트가 외부 API 없이 통과 + 골든 동치 유지.
- [ ] 문서에 새 PC 복구 절차 반영.
- [ ] 백업 도구 존재.

## 권장 진행 방식
- 배치 A부터 순차. 각 배치 = 독립 커밋 + 머지 게이트 통과 후 master ff-merge.
- 배치 C(14-⑤/⑥)는 배치 B(테스트) 통과가 **전제**.
- 배치 F는 명시 요청 시에만.
