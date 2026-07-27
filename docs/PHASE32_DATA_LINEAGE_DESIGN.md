# Phase 32 — 데이터 lineage·수집 상태 정직화

> 작성: 2026-07-27
> 범위: 데이터 관측성·수집 실패 표현만 강화. 투자 전략·비중·임계·격발 룰 변경 0.

## 1. 문제 정의

기존 `market_indicators.date`는 서로 다른 의미를 함께 가졌다.

- 매일 최신값을 복제한 행에서는 시스템 수집일
- FRED 월간·분기 이력 backfill에서는 경제 관측일

또한 `save_indicators()`가 1행 이상 저장하면 `indicators=ok`였기 때문에 일부
소스 누락을 성공으로 표시할 수 있었다. JSON 실행 로그는 있었지만 DB에서 최근
실행·단계·누락 키를 직접 질의할 수 없었다.

## 2. 불변식

1. 기존 `market_indicators` 읽기 API와 PK는 바꾸지 않는다.
2. `date`, `observation_date`, `retrieved_at`을 서로 대체하지 않는다.
3. 알 수 없는 관측일은 오늘 날짜로 채우지 않고 `NULL`로 남긴다.
4. 값과 lineage는 같은 transaction에서 저장한다.
5. lineage를 갱신하지 않은 레거시 값 쓰기는 이전 meta를 자동 무효화한다.
6. 상태 어휘는 `ok / degraded / failed` 세 가지뿐이다.
7. 일부 누락은 `degraded`, critical 전체 실패는 `failed`다.
8. `degraded`는 exit 0으로 운영을 계속하되 health에서 숨기지 않는다.
9. JSON run log는 DB 장애 시 비상 경로로 유지하고 DB 원장을 추가한다.

## 3. Additive 스키마 — migration 3

### `indicator_meta`

`market_indicators(date, keyword)`와 같은 키로 출처·관측일을 보관한다.
값이 meta 없이 INSERT/UPDATE/DELETE되면 trigger가 기존 meta를 제거하고,
lineage-aware 저장은 값 UPSERT 직후 같은 transaction에서 새 meta를 쓴다.
과거 행의 실제 `retrieved_at/run_id`는 복원할 수 없으므로 migration에서 거짓
소급 backfill을 하지 않는다. lineage는 migration 이후 수집부터 전진 축적한다.

| 컬럼 | 의미 |
|---|---|
| `date` | 시스템 materialization 날짜 |
| `keyword` | 기존 지표 키 |
| `source` | fred/yahoo/cboe/derived 등 |
| `source_series` | FRED series ID·Yahoo ticker·파생 입력 |
| `observation_date` | 원천 경제 관측일 또는 실제 종가일 |
| `retrieved_at` | 실제 확보 시각(시간대 포함) |
| `run_id` | 값을 만든 수집 실행 |
| `fetch_status` | ok/degraded/failed |
| `derivation_version` | 파생 공식 버전 |
| `inputs_json` | 파생 입력 키 |

### `collection_run`

실행별 source/host/pid/lease/시작·종료/exit code와 다음을 기록한다.

- `status`
- `missing_keys_json`
- `fallback_keys_json`
- `source_asof_json`
- critical 오류 요약

### `collection_stage`

실행의 각 fetch·저장·판정·문서·내보내기 단계를 `ok/degraded/failed`,
critical 여부, 저장 행수, 오류와 함께 기록한다.

## 4. 상태 전이

| 상황 | 단계 | 실행 | 프로세스 종료 |
|---|---|---|---:|
| 전부 확보·저장 | ok | ok | 0 |
| 일부 키 누락 | degraded | degraded | 0 |
| optional 단계 예외 | failed | degraded | 0 |
| critical 소스 전체 실패 | failed | failed | 1 |
| critical 저장·의존 단계 실패 | failed | failed | 1 |

기존 `skipped`는 제거한다. critical dependency 미실행은 `failed`, optional
dependency 미실행은 `degraded`로 기록한다.

포트폴리오 수집 범위는 단계 책임에 맞춰 분리한다. `fetch_portfolio`의 누락
계약은 config 코어 자산만 대상으로 하고, 거래에서 발견한 위성 자산은
`portfolio_snapshot` 단계가 수집·검증한다. 전체 추적 목록을 코어 collector의
expected 목록으로 사용해 위성을 거짓 누락 처리하지 않는다.

## 5. 관측일 규칙

- FRED: 값을 받은 동일 API 응답의 최신 observation `date`
- Yahoo: 실제 마지막 유효 종가일
- FRED/Yahoo 파생: 입력 중 가장 오래된 관측일을 보수적으로 사용
- FRED 관측 이력 backfill: 행의 `date` 자체가 관측일
- 당일 스냅샷형 CBOE/Fear & Greed: materialization 날짜
- 원천이 기준일을 제공하지 않는 경우: `NULL` 유지
- 출처 레지스트리 누락: `source=unknown`, `degraded`; 오늘로 위장 금지

## 6. 쓰기 경계 보강

감사 중 자동 gap backfill이 섹션 7의 백업보다 먼저 DB를 쓸 수 있는 경로를
발견했다. 백업·integrity check를 수집 본문 첫 단계로 이동해 backfill을 포함한
모든 데이터 쓰기보다 먼저 수행한다.

기존에 예외를 출력만 하던 다음 단계도 수집 원장에 편입한다.

- put/call history
- period snapshot
- period documents
- CSV export

## 7. Health 계약

health check는 최근 `collection_run`을 읽어 다음을 표시한다.

- 최근 실행 상태와 exit code
- missing/fallback 키 수
- 최근 run의 lineage 행수·관측일 확인 행수·unknown source 수
- 비정상 stage 목록

`failed` 실행은 FAIL, `degraded`·누락·unknown lineage는 WARN이다.

## 8. 롤아웃

1. 전체 회귀와 migration 격리 테스트
2. master fast-forward
3. `backup_db.py`
4. `migrate_db.py --status`
5. `migrate_db.py --plan`
6. `migrate_db.py --apply`
7. 수동 collect 1회
8. `collection_run/collection_stage/indicator_meta` 실측
9. health check
10. 다음 스케줄러 실행 관찰

## 9. 수용 기준

- migration 3 적용·재적용 멱등
- 잘못된 status는 DB CHECK가 거부
- lineage 저장 실패 시 값 저장도 rollback
- FRED 값·관측일 추가 네트워크 요청 0
- 부분 누락이 `degraded`와 `missing_keys`에 동시 기록
- 미등록 출처가 오늘 관측일로 위장되지 않음
- 외부 API 제외 전체 회귀 통과
- 전략·비중·임계·격발 룰 diff 0

구현 검증 결과:

- Python 추적 파일 160개 compile
- pytest `739 passed / 17 deselected`
- 운영 DB 복사본: migration 2→3, integrity ok, 기존
  `market_indicators` 59,204행 보존
- 신규 테이블 3개·lineage 무효화 trigger 3개 확인

운영 롤아웃 결과(2026-07-27):

- 변경 전·migration 내부·수집 전 SQLite backup 완료
- 공용 DB migration 2→3 적용, schema 3/3·integrity ok
- 첫 수집에서 위성 3종을 코어 누락으로 세던 범위 오탐 발견·수정
- 보정 후 최신 run: `degraded`, exit 0, 실제 누락은 `MOVE/VIX3M` 2종
- lineage 858행, 관측일 확인 855행, `source=unknown` 0행
- health `OK=105 / WARN=6 / FAIL=0`
- 다음 자동 스케줄러 실행에서 `MOVE/VIX3M` 원천 회복 여부를 계속 관찰
