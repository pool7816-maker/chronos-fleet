# Phase 31 설계 — 단일 권위·쓰기 경계 복구

> 작성: 2026-07-25 / 계기: 코드·운영 DB 전수 감사에서 **로컬 DB 폴백이 실제
> 2026-07-18에 기록자로 동작한 흔적**과 UI 암묵 쓰기·위험 일회성 스크립트 적발.
>
> 성격: 투자 전략·임계·격발 룰 변경 0. 운영 정합성만 강화.
>
> 구현 원칙: big-bang 금지. 31-A~F를 각각 독립 커밋·전체 회귀한다.
> 적용은 의존성 순서인 **31-A → 31-D → 31-B → 31-C → 31-E → 31-F**를 따른다.
>
> 구현 상태(2026-07-27): **31-A~F 코드·문서·운영 롤아웃 완료**.
> master `7649e26`, 운영 `chronos.db` migration 2/2, 수동·스케줄러 수집,
> Streamlit 9페이지 무쓰기 smoke와 §11 게이트를 모두 통과했다.

---

## 0. 문제 정의와 실측 증거

### 0.1 공용 DB 단일 권위가 실제로 갈라진 흔적

현재 `database._find_db_path()`는 G/H/I 드라이브 후보가 없으면
`D:\chronos-fleet\data\chronos.db`로 조용히 폴백한다.

2026-07-25 읽기 전용 대조:

| 항목 | 공용 G: DB | 로컬 폴백 DB |
|---|---:|---:|
| `market_indicators` | 59,000 | 432 |
| `trades` | 413 | 250 |
| 거래 최신일 | 2026-07-21 | 2026-03-26 |
| `portfolio_snapshot_meta` 최신일 | 2026-07-25 | 2026-07-18 |
| writer stamp | 현재 PC 정상 | **2026-07-18 18:38:59** |

로컬 DB에는 2026-03-26 이후 수동 거래가 없어 현재 별도 거래 병합 필요성은
발견되지 않았다. 그러나 7월 18일 스냅샷·레짐은 낡은 원장을 사용했으므로,
**폴백이 다시 발생하면 권위 데이터 분기·오판이 재현된다.**

### 0.2 UI가 암묵적 기록자로 남아 있음

- `01_dashboard`: 세션 첫 로드 + 오늘 VIX 행 없음 → `collect_all()` 자동 실행.
- `01_dashboard`: 세션 첫 로드 → `backfill_period_snapshots()` 자동 실행.
- `04_trades`: rerun마다 `init_new_tables()` → CREATE/ALTER/DROP 마이그레이션.

Task Scheduler의 `MultipleInstancesPolicy=IgnoreNew`는 **스케줄러가 시작한 동일
작업만** 보호한다. Streamlit 프로세스·수동 CLI·다른 PC는 보호하지 못한다.

### 0.3 위험 스크립트

- 추적 파일 `check_holdings.py`: 실행 즉시 운영 `trades` DELETE + commit.
- ignored 파일 `fix_action.py`: 실행 즉시 운영 `action_log` INSERT + commit.
- 둘 다 `--apply`, DB identity, backup, revision/dirty, 감사 로그 계약이 없다.

### 0.4 운영 계약과 문서 표류

- 코드: 자동 수집 백업 60개 보관. 문서 일부: 10개 보관.
- 코드: UI 자동 수집/마이그레이션. 문서: 스케줄러 권위·UI 읽기 전용.
- `config.DB_PATH`는 로컬, `database.DB_PATH`는 공용 → health WARN 상시.

---

## 1. 범위와 비범위

### Phase 31 포함

1. 공용 DB 부재 시 fail-closed.
2. 수집 단일 실행 lease + 지정 기록자 정책.
3. 페이지 로드 시 암묵 쓰기 0.
4. 마이그레이션과 런타임 분리.
5. 위험 일회성 스크립트 제거/격리.
6. 회귀·운영 로그·문서 정합.

### Phase 31 비포함

- 투자 비중·임계·격발 룰 변경.
- 로컬 DB 데이터의 자동 병합 또는 자동 삭제.
- `market_indicators` 날짜 모델 전면 개편.
- AI 공급자 호출·프롬프트 통합.

후속 범위:

- **Phase 32**: 관측일/수집일 lineage + `ok/degraded/failed` 수집 계약.
- **Phase 33**: AI gateway + 방법론/프롬프트 SSOT.

---

## 2. 절대 불변식

| ID | 불변식 | 실패 시 행동 |
|---|---|---|
| I1 | 운영 쓰기는 공용 DB 하나에만 수행 | 쓰기 전 중단 |
| I2 | 공용 DB 경로가 없거나 모호하면 로컬 자동 폴백 금지 | `DatabaseUnavailable` |
| I3 | 페이지 단순 로드/rerun은 네트워크·DDL·DB write 0 | 읽기 전용 오류 배너 |
| I4 | 같은 DB에 수집 writer는 한 번에 1개 | 두 번째 실행 거부 |
| I5 | 스키마 변경은 명시적 migration 명령에서만 | 앱은 버전 불일치 표시 |
| I6 | 삭제·보정 스크립트는 `--apply` 없이는 write 0 | dry report |
| I7 | 실패/partial은 기존 complete 권위 스냅샷을 훼손하지 않음 | 현행 계약 유지 |
| I8 | 모든 수집 실행은 source/host/pid/run_id를 남김 | 로그 실패는 WARN |
| I9 | 전략 판단 결과는 Phase 31 전후 동일 | 골든/E2E 완전 동일 |

---

## 3. 목표 아키텍처

```text
Task Scheduler / 수동 CLI / UI 명시 버튼
                 │
                 ▼
        collect_entry(source=...)
                 │
        ┌────────┴────────┐
        │ DB 경로 검증    │  shared 없음/모호 → STOP
        │ 지정 writer 검증│  primary host 아님 → STOP
        │ writer lease    │  활성 실행 있음 → STOP
        └────────┬────────┘
                 ▼
          collect_all 본문
                 │
                 ▼
      shared chronos.db 단일 발행

Streamlit 단순 page load
        │
        ├─ schema version/read health 확인
        └─ 조회만 수행 (수집/백필/마이그레이션 없음)
```

---

## 4. 31-A — DB 경로 fail-closed

### 4.1 해상 규칙

신규 순수 함수:

```python
@dataclass(frozen=True)
class DatabaseTarget:
    path: str
    mode: Literal["shared", "local_dev"]
    source: Literal["env", "drive_scan", "local_opt_in"]

class DatabaseUnavailable(RuntimeError): ...
class AmbiguousDatabasePath(RuntimeError): ...

def resolve_database_target(
    explicit_path: str | None = None,
    allow_local: bool = False,
) -> DatabaseTarget:
    ...
```

우선순위:

1. `CHRONOS_DB_PATH`가 있으면 그 경로를 사용하되 부모 디렉터리와 DB 파일 존재 확인.
2. 없으면 기존 G/H/I `내 드라이브`/`My Drive` 후보 검색.
3. 유효 후보 1개면 shared 확정.
4. 후보 0개면 `DatabaseUnavailable`.
5. 후보 2개 이상이면 `AmbiguousDatabasePath` — 임의 첫 후보 선택 금지.
6. 로컬은 `CHRONOS_ALLOW_LOCAL_DB=1` **명시 시에만** 허용.

### 4.2 import-safe 실패와 단계적 변경

DB가 없다는 이유로 `import database` 자체가 실패하면 health check와 Streamlit의
친절한 오류 화면도 실행할 수 없다. 따라서 **경로 발견은 import-safe, 연결은
fail-closed**로 분리한다.

```python
def get_database_status() -> DatabaseStatus:
    """파일 생성/DB 연결 없이 후보와 오류 상태만 반환."""

def require_database_target(*, write: bool = False) -> DatabaseTarget:
    """사용 가능한 단일 target이 아니면 typed error."""
```

31-A 한 커밋 안에서:

- shared 후보가 없을 때 `data/chronos.db`를 반환하지 않는다.
- `get_connection()`은 `require_database_target()` 검증 후에만 SQLite 연결.
- shared 부모를 `os.makedirs()`로 생성하지 않는다.
- `config.DB_PATH`는 제거하고 모든 권위를 `database`로 통일.
- 운영 코드의 직접 `sqlite3.connect(DB_PATH)`를 `get_connection()`으로 치환.
- `DB_PATH`는 테스트 monkeypatch 호환용 deprecated alias로만 잠시 유지하며,
  신규 운영 코드가 직접 소비하지 못하도록 정적 테스트를 둔다.

페이지는 `get_database_status()`로 `공용 DB 연결 필요/경로 모호` 배너를 그릴 수
있고, 실제 조회·쓰기 시점에는 typed error로 중단한다. 즉 module import나 앱
홈은 살아 있으나 임의 로컬 DB는 생성되지 않는다.

### 4.3 로컬 폴백 DB 처리

자동 삭제·자동 병합 금지.

신규 읽기 전용 도구 후보:

```text
python reconcile_local_fallback.py
```

출력:

- shared/local DB 크기·해시·테이블 행 수·MAX(date)
- shared에 없는 local trade ID/거래 내용
- local에만 있는 수동 입력
- 결론: `NO_USER_DATA_TO_MERGE` / `REVIEW_REQUIRED`

`--apply`는 Phase 31에서 제공하지 않는다. 현재 실측은
`NO_RECENT_LOCAL_TRADES`이므로 구현 완료 뒤 파일을 `quarantine/`으로 수동 이동한다.

### 4.4 31-A 수용 기준

- G/H/I 미마운트 + local DB 존재 상황에서 `collect_all`이 **첫 write 전** 실패.
- local DB mtime/hash 불변.
- 명시적 `CHRONOS_ALLOW_LOCAL_DB=1` 테스트에서만 temp local DB 허용.
- 0개/1개/2개 후보 분기 핀.
- `config.DB_PATH` 직접 소비 0.
- 운영 코드의 직접 `sqlite3.connect(DB_PATH)` 0.
- DB 미탐색 상태에서도 `import database`와 `health_check` 진단 실행 가능.

---

## 5. 31-B — 지정 기록자 + 수집 lease

### 5.1 지정 기록자 정책

Google Drive의 SQLite는 각 PC 로컬 캐시 파일이므로 SQLite lock만으로 교차 PC
동기화 충돌을 완전히 막을 수 없다. 따라서 **동시성 기술보다 기록자 정책이 우선**이다.

권고 기본값:

```text
CHRONOS_WRITER_HOST=DESKTOP-M39QKF4
```

- primary host: 자동/수동 수집 가능.
- secondary host: 공용 DB 연결 자체가 SQLite `PRAGMA query_only=ON`으로
  강제되어 수집뿐 아니라 누락된 UI/유틸 쓰기도 거부.
- writer 전환은 환경 설정을 명시 변경한 뒤 health check 확인.
- `--force-writer` 같은 즉석 우회는 제공하지 않는다. 잘못된 이중 writer가 더 위험하다.

### 5.2 동일 DB lease

신규 테이블:

```sql
CREATE TABLE collect_lease (
    lease_name    TEXT PRIMARY KEY,
    owner_id      TEXT NOT NULL,
    hostname      TEXT NOT NULL,
    pid           INTEGER NOT NULL,
    run_id        TEXT NOT NULL,
    source        TEXT NOT NULL,
    acquired_at   TEXT NOT NULL,
    heartbeat_at  TEXT NOT NULL,
    expires_at    TEXT NOT NULL
);
```

획득:

1. `BEGIN IMMEDIATE`.
2. 기존 lease 없음 또는 `expires_at < now`면 UPSERT.
3. 활성 lease면 `CollectionAlreadyRunning`.
4. owner가 일치할 때만 heartbeat/release.

정책:

- TTL 12분: Task Scheduler 실행 제한 10분 + 여유 2분.
- 주요 수집 구간마다 heartbeat.
- 정상/예외 모두 `finally` release.
- 프로세스 강제 종료 시 TTL 만료 후 다음 실행이 회복.

### 5.3 실행 source와 종료 상태

호출자는 반드시 source를 전달:

```text
scheduler
dashboard_manual
cli_manual
test
```

run log 필수 필드:

```json
{
  "run_id": "uuid",
  "source": "scheduler",
  "hostname": "DESKTOP-M39QKF4",
  "pid": 1234,
  "db_path": "...",
  "lease": "acquired|rejected|stale_recovered"
}
```

중복 실행 CLI 종료 코드는 `3`으로 구분한다. Streamlit 명시 버튼은 예외 대신
"이미 수집 중" 안내를 표시한다.

### 5.4 31-B 수용 기준

- 같은 temp DB에 동시 수집 2개 → 1개만 본문 진입.
- 활성 lease 탈취 금지.
- 만료 lease 회복.
- 비-owner release 금지.
- primary host 불일치 시 DB write 0.
- 예외 발생 뒤 lease release 또는 TTL 회복.

---

## 6. 31-C — UI 쓰기 경계 복구

### 6.1 `01_dashboard`

삭제:

- 세션 첫 로드 자동 `collect_all()`.
- 세션 첫 로드 자동 `backfill_period_snapshots()`.

대체:

- 최신 수집일·스냅샷일 표시.
- 오래됐으면 상단 WARN과 명시적 `🔄 지금 업데이트` 버튼.
- 버튼은 primary host에서만 활성.
- backfill은 별도 유지보수 expander의 명시 버튼 또는 CLI로 이동.
- 수집 source=`dashboard_manual`.

주말/휴장일:

- 단순 페이지 로드로 당일 날짜의 중복 가격/지표 생성 금지.
- 명시 수집 시에도 price_asof와 run date를 구분하는 현 계약 유지.

### 6.2 `04_trades`

삭제:

```python
init_new_tables()
```

대체:

```python
schema = check_schema_compatibility()
if not schema.compatible:
    st.error("DB 스키마 업데이트 필요 — migrate_db.py 실행")
    st.stop()
```

`check_schema_compatibility()`는 SELECT/PRAGMA 읽기만 수행한다.

### 6.3 다른 페이지 전수 감사

페이지 로드 허용:

- SELECT/PRAGMA read.
- 사용자가 누른 저장/수정/삭제/수집 버튼 이후 write.

페이지 로드 금지:

- 수집 API 호출.
- DB schema 변경.
- 백필/rebuild.
- 자동 action_log/holdings 저장.

### 6.4 31-C 수용 기준

- Streamlit AppTest로 9개 페이지 smoke.
- 모든 write 함수·network collector monkeypatch를 "호출 시 실패"로 두어도 페이지 로드 성공.
- 페이지 로드 전후 temp DB `total_changes=0`, schema hash 불변.
- 명시 버튼 테스트에서는 기대 write만 1회.

---

## 7. 31-D — 마이그레이션과 런타임 분리

### 7.1 문제

현재 `init_new_tables()`는:

- 신규 테이블 CREATE
- ALTER 컬럼
- 인덱스
- deprecated DROP
- 여러 `except Exception: pass`

를 한 번에 수행한다. 페이지 rerun에서 호출되며, duplicate-column 외의 lock/I/O 오류도
성공처럼 삼킬 수 있다.

### 7.2 목표

신규 테이블:

```sql
CREATE TABLE schema_migrations (
    version      INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    checksum     TEXT NOT NULL,
    applied_at   TEXT NOT NULL,
    app_version  TEXT
);
```

명령:

```text
python migrate_db.py --status
python migrate_db.py --plan
python migrate_db.py --apply
```

`--apply` 계약:

1. shared DB + primary writer 확인.
2. sqlite backup API 백업.
3. `PRAGMA integrity_check`.
4. 미적용 migration만 순서대로 실행.
5. 기대 가능한 SQLite 오류만 명시 처리.
6. 그 외 예외 rollback + 비정상 종료.
7. 적용 후 schema/quick_check 확인.

런타임:

- 앱/수집은 기대 schema version을 읽기만 한다.
- 낮으면 친절한 오류와 실행 명령 표시.
- 앱이 자동 migration하지 않는다.

### 7.3 기존 fresh install

`init_db()`의 역할을 분리:

```text
bootstrap_db.py  # 빈 DB 생성 전용
migrate_db.py    # 기존/신규 DB 공통 스키마 적용
```

운영에서 빈 로컬 DB 자동 생성은 금지한다.

### 7.4 31-D 수용 기준

- 같은 migration 2회 → 두 번째 no-op.
- 중간 실패 → 해당 migration 전체 rollback.
- checksum 변경 감지.
- 페이지/수집 시작이 migration을 실행하지 않음.
- 기존 운영 DB의 schema는 migration 전후 의미 동일.

---

## 8. 31-E — 위험 스크립트 정리

### 8.1 즉시 정리

- `check_holdings.py` 저장소에서 삭제. 과거 보정 이력은 Git에 이미 보존.
- `fix_action.py`는 ignored 사용자 파일이므로 자동 삭제하지 않고 health WARN 대상.
- `check_move.py`는 read-only이나 untracked 임시 파일 — 정식 진단 도구로 승격하거나
  작업 후 제거를 사용자가 결정.

### 8.2 일회성 수정 스크립트 표준

write 가능한 유지보수 도구는 공통 계약을 따른다.

```text
기본 dry-run
--apply 필수
적용 대상 행과 기대 행 수 출력
shared DB + primary writer 검증
적용 전 backup
BEGIN IMMEDIATE
revision/dirty/감사 로그 갱신
적용 후 검증
```

파일명도 행동을 드러낸다:

```text
check_*       읽기 전용만
repair_*      기본 dry-run, --apply 필요
migrate_*     schema migration runner를 통해서만
```

### 8.3 정적 안전 테스트

top-level AST 검사:

- 프로젝트 루트 `check_*.py`에 top-level `execute(DELETE|UPDATE|INSERT)` 금지.
- write SQL 파일은 `if __name__ == "__main__"` + `--apply` 파서 필요.
- 직접 `sqlite3.connect(DB_PATH)` 신규 추가 금지.

---

## 9. 31-F — 관측성·CI·문서 정합

### 9.1 health check

신규 점검:

- DB mode = shared/local_dev.
- shared candidate 0/1/2개.
- primary writer host 일치.
- active/stale collect lease.
- ignored 위험 스크립트 존재.
- schema version/checksum.
- 로컬 폴백 DB 존재 시 크기·mtime와 "사용 금지/대조 도구" 안내.

### 9.2 CI

기존 Linux Python 3.12 전체 회귀 유지.

추가 최소 job:

```text
windows-latest / Python 3.13
  - 추적 Python 전 파일 py_compile
  - DB resolver/lease/migration/UI/maintenance/docs smoke 핵심 subset
```

전체 654개를 두 플랫폼 모두 돌리는 것은 시간 대비 이득을 보고 후속 결정.

### 9.3 문서 갱신

동시에 갱신:

- README: DB fail-closed, writer host, migration 명령.
- AGENTS/CLAUDE: UI 무쓰기·worktree·검증 절차.
- 인수인계 §DB 경로/스케줄러/백업: 실제 60개 보관 정합.
- EMERGENCY_PROTOCOL: shared DB 부재 시 로컬 실행 금지.

---

## 10. 구현 순서와 커밋 경계

아래 순서는 알파벳순이 아니라 **의존성 순서**다. `collect_lease`를 ad-hoc
CREATE하지 않도록 migration 기반(31-D)을 writer lease(31-B)보다 먼저 세운다.

### 31-A DB fail-closed

```text
fix(v2026.07.25-Phase31-A): 공용 DB 부재 시 로컬 폴백 차단
```

- resolver + typed error
- config DB_PATH 제거
- 로컬 DB 대조 도구(read-only)
- 테스트

### 31-D migration runner

```text
feat(v2026.07.25-Phase31-D): 스키마 migration을 런타임에서 분리
```

- schema_migrations
- status/plan/apply
- init/bootstrap 분리
- rollback/checksum 테스트

### 31-B writer/lease

```text
feat(v2026.07.25-Phase31-B): 지정 기록자·수집 lease 도입
```

- writer host
- collect_lease
- source/run_id 로그
- 동시성 테스트

### 31-C UI 무쓰기

```text
fix(v2026.07.25-Phase31-C): 페이지 로드 암묵 수집·백필·DDL 제거
```

- dashboard 자동 수집/백필 제거
- explicit manual source
- trades init 제거
- AppTest smoke

### 31-E 위험 스크립트

```text
chore(v2026.07.25-Phase31-E): 운영 DB 즉시 수정 스크립트 제거
```

- check_holdings 제거
- static safety test
- health WARN

### 31-F 문서·CI

```text
docs(v2026.07.25-Phase31-F): 단일 권위 운영·복구 절차 정합
```

- Windows 3.13 smoke
- 문서/인수인계

각 커밋 공통:

```text
python -m py_compile <변경 파일>
pytest -m "not live_api"
git diff --check
```

Phase 31 전체가 아니라 **각 커밋의 수용 기준과 전체 회귀가 통과한 뒤** 다음 단계로
간다. master 반영 시에는 검증된 연속 커밋을 한 번에 `--ff-only` 병합한다.

---

## 11. 롤아웃·복구

### 완료 결과 (2026-07-27)

- master: `7649e26`
- migration: 2/2 적용
- 백업 보존: 60개
- 수동 수집: exit code 0
- 스케줄러 복구 수집: exit code 0, missed runs 0
- Streamlit 9페이지 공용 DB smoke: 단순 로드 전후 DB hash 불변
- health: Phase 31-G 반영 전 `FAIL=0`, 상세 신호대잡음 감사는
  `docs/PHASE31G_HEALTH_SIGNAL_AUDIT.md`

### 사전

1. 공용 DB sqlite backup.
2. quick_check.
3. 현재 writer stamp/스케줄러 상태 기록.
4. 로컬 폴백 DB read-only 대조 보고서 저장.

### 적용

1. 작업 브랜치에서 31-A → 31-D → 31-B → 31-C → 31-E → 31-F 순차 구현.
2. `migrate_db.py --plan`.
3. `migrate_db.py --apply`.
4. health check.
5. 수동 collect 1회(source=cli_manual).
6. Streamlit 9페이지 smoke.
7. 스케줄러 다음 실행 확인.

### 복구

- 코드 문제: 이전 master 커밋으로 복구.
- migration: additive 우선. schema downgrade 자동 수행 금지.
- DB 문제: 적용 직전 sqlite backup 복원.
- stale lease: TTL 12분 자동 회복. 원인 확인 전 임의 행 삭제 금지.
- 로컬 폴백 DB: Phase 31 완료 전 삭제 금지.

---

## 12. 후속 Phase 32 — 데이터 lineage·수집 정직화

Phase 31과 분리하는 이유: DB 권위 경계를 먼저 고정하지 않으면 lineage를 어느 DB에
쓸지부터 불명확하다.

설계 방향:

```sql
CREATE TABLE indicator_meta (
    date                TEXT NOT NULL,
    keyword             TEXT NOT NULL,
    source              TEXT,
    source_series       TEXT,
    observation_date    TEXT,
    retrieved_at        TEXT,
    run_id              TEXT,
    fetch_status        TEXT,
    derivation_version  TEXT,
    inputs_json         TEXT,
    PRIMARY KEY(date, keyword)
);
```

핵심:

- 기존 `market_indicators` 소비 API 유지 — additive meta.
- `date`(시스템 materialization), `observation_date`(경제 관측 기준일),
  `retrieved_at`(실제 확보 시각) 분리.
- freshness = 오늘 fetch 성공 여부 + 관측 cadence + flatline을 각각 판정.
- run 결과 = `ok / degraded / failed`.
- `missing_keys`, `fallback_keys`, `source_asof` 기록.
- GDP/NCBE/CAPEX 분기 시작일을 발표 중단으로 오인하는 거짓 WARN 제거.

---

## 13. 후속 Phase 33 — AI gateway·방법론 SSOT

Phase 31과 분리하는 이유: AI는 격발 권한이 없고, DB 권위 수정보다 우선순위가 낮다.

설계 방향:

- `ai_gateway.py`: OpenAI/Claude/Gemini 요청·retry·timeout·파싱 단일화.
- `ai_prompt_builder.py`: METHODOLOGY_DIGEST + THRESHOLDS + 선택 context 조립.
- 07/08/09는 동일 gateway와 방법론 정본 사용.
- 모델·티커·비중·임계를 프롬프트에 수기 복제 금지.
- 현재 오류인 `AVUV↔RSP`를 `AVUV↔QUAL` 정본으로 자동 교정.
- mocked API contract + prompt invariant 테스트.

---

## 14. 결재 기본값

| 항목 | 권고 기본값 |
|---|---|
| 자동 수집 primary writer | `DESKTOP-M39QKF4` |
| secondary PC | read-only |
| 대시보드 자동 수집 | 제거 |
| 대시보드 명시 수집 버튼 | primary에서만 유지 |
| 로컬 DB 자동 폴백 | 금지 |
| local dev DB | 환경변수 명시 시만 |
| 로컬 폴백 DB 처리 | 대조 후 quarantine, 자동 삭제 금지 |
| 수집 lease TTL | 12분 |
| 자동 migration | 금지 |
| 신규 전략 룰 | Phase 31~33 동안 0 |

이 기본값은 사용자의 추가 결재가 없어도 가장 보수적으로 구현 가능한 방향이다.
