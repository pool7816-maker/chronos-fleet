# 안정화 Phase 설계 — 권위 모델 완성 + 거래 원장 + 수집 파이프라인 (v2026.06.20)

> 발단: 2차 코드리뷰 8건(전량매도 부활 / stale 가격 complete / 거래·현금 비원자 /
> 수집 거짓성공 / FIFO 미통합 / None·NaN / 백업 / 파괴 스크립트) → 설계 2왕복 →
> **외부 보정 12건 반영 후 확정**. 본 문서가 구현 기준(single source).
> 헌법: 신호 유지·실행만 게이트 / 전략 무변경 / churn>이득 / 각 Phase 독립 커밋+회귀.

---

## 0. 핵심 불변식 (전 Phase가 지키고, 회귀가 못박음)
1. `complete` 는 **신선한 가격 ∧ 동일 거래 revision ∧ 행 정합** 모두 충족 시만 발행.
2. 현재 포트폴리오는 **권위 메타 날짜로만** 조회(데이터 테이블 MAX(date) 금지).
3. 주식 거래 + 자동 현금은 **한 그룹**으로 생성·수정·삭제.
4. **critical 저장 하나라도 실패 → 수집 비정상 종료**(exit code + 배치 보존).

## 1. 결정 확정 (사령관)
| 항목 | 결정 | 보정 |
|---|---|---|
| revision 동시성 | **채택** | revision 차이를 dirty의 진실로 직접 계산 |
| 세금 원장 통합 | **shadow 조건부 채택** | 기존 결과가 아니라 **증권사 자료**를 정답으로 |
| `collection_run` 테이블 | **보류** | `logs/collect_runs/*.json` + exit code 우선 |
| `price_asof` | **채택** | 구행을 date로 backfill 금지, NULL 정직 유지 |

## 2. 운영 정책 — 단일 writer (멀티 PC 대응, 코드 아님)
revision 은 **단일 SQLite 파일 내** 동시성만 보장. Google Drive 의 서로 다른 로컬
복사본 동시 수정은 못 막는다(같은 rev 가능). 따라서:
- **주 PC만 쓰기 허용** — 작업 스케줄러(`ChronosFleet_Collect`)도 주 PC 한 곳.
- 보조 PC는 기본 **읽기 전용**. 쓰기 전 Google Drive 동기화 완료 확인.
- 장기: 주 PC DB 원격 접속 또는 서버 DB 이전(분산 락보다 단일 writer 가 현실적).

---

## 실행 순서 (백업 먼저 — 마이그 보호)
**G-2a → E → E-2 → G → F → F-2a → F-2b → H**. E·F 는 절대 한 커밋에 안 섞음.

### 구현 현황
- ✅ **G-2a**(v2026.06.20): `shutil.copy2`→`backup_db.backup_db()`(sqlite API) 통일 +
  첫 쓰기 전 호출 + `PRAGMA integrity_check`(실패 즉시 중단) + `BACKUP_FAILURE_ABORT`
  (폴더쓰기 실패만 적용) + `backups/` 단일 경로. 회귀 7종(test_backup_unify). 297→304.
- ✅ **E**(v2026.06.20): `load_authoritative_portfolio_snapshot` 확장(발행/시도 분리 +
  daily_rows + row_count + integrity_ok). MAX(date) 소비처 **6곳** 권위날짜 라우팅
  (get_latest_portfolio_state·exposure·07·05·대시보드 2곳). 회귀 5종
  (test_authority_query_api). 304→309.
- ✅ **E-2**(v2026.06.20): 마이그 `migrate_price_asof`(portfolio_etf.price_asof +
  meta.price_asof/source_revision) + `migrate_trades_revision`(단일행 + INSERT/UPDATE/
  DELETE 트리거, except:pass 금지·적용 후 검증). 거래 revision **CAS**(publish
  expected_revision — 계산 중 변경 시 발행 거부·자기데드락 회피 partial). dirty =
  dirty_since OR source_revision≠current(앱 밖 SQL 변경 즉시 포착). 가격 staleness
  (PRICE_STALE_MAX_BDAYS=2 영업일 초과 → partial) + fetch_portfolio/yfinance asof 캡처.
  회귀 5종(test_price_freshness_revision). 309→314.
  · **보정**: "NULL price_asof=검증미완료" strict 모드는 **COALESCE(price_asof,date)**
    로 완화(구행 churn 회피 — date 폴백). price_asof 가 있으면 stale 적발은 그대로 작동
    (today 날짜 + 과거 asof = 캐시 stale 포착).
- ✅ **G**(v2026.06.20): `save_indicators/save_portfolio/save_qqq_sma` 행수 반환 +
  예외 전파(삼킴 제거). `StageResult(ok/degraded/failed/skipped)`/`CollectResult` —
  critical(indicators·ETF·snapshot·regime) failed/skipped → `collect_ok=False` →
  `sys.exit(1)`. **ETF 실패 → snapshot·regime dependency_failed skip**. regime
  save_ok=False 도 critical 실패로 전파. `run_collect.bat exit /b %RC%`.
  단계 이력 `logs/collect_runs/*.json`(collection_run 테이블 보류). 회귀 8종
  (test_collect_pipeline). 314→322.
- ✅ **F**(v2026.06.20): 마이그 `migrate_trades_grouping`(trade_group_id/leg_type
  ASSET·AUTO_CASH·EXTERNAL_CASH). `create_trade_group(con, legs)` 원자 저장(3-leg).
  `delete_trade` 그룹 전체 삭제(레거시는 짝 1건만 — 중복 다중삭제 차단). `update_trade`
  ASSET 수정 시 AUTO_CASH 재계산. 04_trades 3폼 → 그룹 API + **AUTO_CASH UI 편집/삭제
  잠금**. 05 TWR memo 정규식 → **leg_type='EXTERNAL_CASH'**(레거시 NULL 은 memo 폴백).
  `link_legacy_cash.py --dry/--apply`(유일 매칭만 연결·모호는 legacy_unlinked 보고).
  회귀 6종(test_trade_grouping). 322→328.
- ✅ **F-2a**(v2026.06.20): position_ledger 확장 — 입력검증(BUY/SELL만·양수 finite
  수량/가격·CASH 오action → errors, 무음 skip 폐기) + KRW lot(`price_krw`) +
  `RealizedEvent`(USD+KRW) + `tax_available`(오류 없음 ∧ KRW 완전). **07:775 순매매대금
  오류 → 기존 FIFO `_calc_realized_gains` 로 즉시 교체**(화면 "추정치·세무신고용 아님").
  `tax_shadow_diff.py`(신규 vs 기존 연도별 차이 진단 — 어느 쪽도 핀 고정 안 함).
  회귀 5종(test_tax_ledger 손계산 USD+KRW·검증·초과매도). 328→333.
  · **신규 원장은 shadow** — 소비처 미전환.
- ❎ **F-2b**(불필요 결론, v2026.06.20): shadow 대조 결과 차이(2024 −8,307/2025 −796/
  2026 −57,152원)는 전부 **과거 보정 orphan SELL(over_sell, 6종 QQQ·SOXL·SQQQ·TMF·TQQQ·TSLA)** 때문. 실제
  세금은 **증권사 양도소득 자료가 법적 정답**(앱은 추정치), 07 실손해 버그는 F-2a 에서
  이미 정정, 현재 보유·현금은 클램핑으로 정확 → **두 FIFO DRY 통합 가치 < churn**
  (법적 민감 코드). **세금 소비처 전환 스킵 확정.**
- ✅ **over_sell 비치명 정정**(v2026.06.20): ③ 경화가 실데이터(상존 over_sell)에서
  일별 complete 스냅샷을 영영 막던 과작동 정정. over_sell 은 현재 보유 무손상(클램핑)
  → 경고만·발행 계속(auto_snapshot/TLH). invalid_action/quantity/price 등 치명만 보류.
  세금 `tax_available` 은 그대로 False(증권사 대조 영역). 회귀 +1(339).
- ✅ **H**(v2026.06.20): `analyzers/ai_context.py` 신설 — `finite_or_none`/`fmt_number`
  (None/NaN/inf 무예외)/`format_etf_perf`/`safe_last_close`(dropna+asof 공용 quote loader).
  07:273 ETF 수익률·09:240 함대 손익 None/NaN 크래시 → fmt_number. 04/05 위성 yfinance
  NaN 미필터 → safe_last_close. portfolio_state._get_yfinance_price 도 통일.
  회귀 5종(test_ai_context). 333→338.
  · **right-size**: 07/09 전체 컨텍스트 빌더 통째 이전은 churn>이득 → 공용 primitive
    추출 + 크래시 지점 적용으로 한정(단위 테스트 가능성 확보). dirty/stale 보류는 Phase C 게이트.

---
## 구현 완료 요약 (v2026.06.20)
불변식 4 전부 가동, G-2a→E→E-2→G→F→F-2a→H 머지 완료. 테스트 263 → **339**.
**남은 단 하나**: F-2b(증권사 실현손익 대조 후 세금 소비처 전환) — 사령관 선행 작업.

### G-2a — 백업 통일 (최우선, 마이그 전 안전망)
- `collect_all._backup_db` 의 `shutil.copy2` 제거 → **`backup_db.backup_db()`**(sqlite
  backup API)를 **첫 쓰기 전** 호출. 직후 `PRAGMA integrity_check`.
- `backup/` · `backups/` **한 경로로 통일**.
- 실패 처리 분기:
  - **DB 읽기/`integrity_check` 실패 → 즉시 수집 중단**(손상 DB 위 작업 금지).
  - **백업 폴더 쓰기 실패만** `config.BACKUP_FAILURE_ABORT`(기본 False)로 continue/abort.
- 회귀: collect 소스에 `shutil.copy2(DB_PATH` 부재 + `backup_db(` 호출 / integrity 실패 시 중단.

### E — 권위 조회 단일 API (불변식 2)
기존 `load_authoritative_portfolio_snapshot()` **확장**(병렬 신설 금지). 외부 `_state`
API 를 흡수 + **발행/시도 분리**:
```python
load_authoritative_portfolio_snapshot() -> {
  found, date, dirty, row_count, holdings, daily_rows, price_asof, integrity_ok,
  published_status,      # published_at IS NOT NULL 중 최신
  latest_attempt_status, # last_attempt_at 기준 최신 (D+1 partial 노출)
}
```
- 메타 두 건 분리 조회: published(발행 최신) + latest_attempt(시도 최신). D complete
  후 D+1 partial 도 화면에 보이게.
- `portfolio_snapshot_meta.date` 먼저 → 그 날짜 행만. 빈 complete = `found=True,
  row_count=0, daily_rows=[], holdings={}`.
- `integrity_ok`: meta.published_row_count == 실제 daily 행수 == holdings ticker 집합.
- **소비처 4곳 교체**(holdings/state 만, portfolio_etf 가격 MAX(date)는 유지):
  `get_latest_portfolio_state`(MAX(date) 폐기) / `exposure` / `07_ai_analysis` /
  `05_comparison`. `regime._get_current_holdings` 도 통일.
- 회귀 E: D1 보유 → D2 빈 complete → 4 소비처 전부 빈 포트(부활 0) / integrity 불일치 감지 /
  D complete + D+1 partial 동시 노출.

### E-2 — 가격 신선도 + revision CAS (불변식 1)
**스키마(마이그 동반, except:pass 금지 — 적용 후 `PRAGMA table_info`·트리거 검증)**:
- `portfolio_etf.price_asof TEXT` — yfinance **실제 마지막 유효 종가일**. **구행 NULL 유지**
  (date 로 backfill 금지). 차트는 NULL 시 date 폴백 허용, **신규 발행은 NULL=검증
  미완료**로 처리(최초 신규 수집 후 정상 발행 전환).
- `portfolio_snapshot_meta.price_asof TEXT`(= 보유 중 `min_price_asof`) / `source_revision INTEGER`.
- `trades_revision(id INTEGER PK CHECK(id=1), rev INTEGER)` 단일행 + trades
  **INSERT/UPDATE/DELETE 트리거**로 rev 증가(앱 밖 SQL 변경도 즉시 포착).

**dirty 의 진실(보정 ①)**:
```python
dirty = (meta.dirty_since is not None) or (meta.source_revision != current_trade_revision)
```
권위 조회가 현재 rev 와 발행 rev 를 비교 → 불일치면 dirty(앱 밖 변경 즉시 반영).

**가격 신선도**:
- `_get_yfinance_price`/collect 가 `history().dropna()` **인덱스 날짜**를 price_asof 로 기록.
  None/NaN/≤0 → 실패. `_get_current_prices` → 가격별 asof 반환.
- worst asof 가 `config.PRICE_STALE_MAX_BDAYS`(**우선 2영업일**, 주말=직전 미국 거래일,
  공휴일 근사 → 오탐 시 거래소 캘린더 추가) 초과 → 해당 ticker `missing` → partial.

**revision CAS(낙관적 락, 보정 ① 자기잠금 회피)**:
- auto_snapshot 시작 시 `rev0` 기억. publish 트랜잭션 안에서 `rev_now` 재조회 →
  `rev_now != rev0` 면 **발행 거부**. partial 기록은 **publish 트랜잭션 롤백·종료 후**
  새 연결로(또는 같은 con 으로 commit 전) — BEGIN IMMEDIATE 자기 데드락 금지.
  성공 시 `meta.source_revision = rev0`.
- 회귀 E-2: 과거 가격만 → partial·dirty 유지 / 계산 중 rev 변경 → 발행 거부 /
  앱 밖 DELETE 후 즉시 dirty=True.

### G — 수집 파이프라인 (불변식 4)
```python
StageResult(name, status, critical, rows_written, error)   # status: ok|degraded|failed|skipped
CollectResult(ok, stages)
```
- `save_indicators/save_portfolio/save_qqq_sma` **예외 전파 + 저장행수 반환**.
- critical = 지표·ETF·권위 스냅샷·regime. optional = 누적문서·CSV.
- **의존성**: ETF 저장 failed 면 snapshot·regime 은 실행 말고 `skipped(dependency_failed)`.
- critical failed/skipped → `sys.exit(1)`. `run_collect.bat`: `set RC=%errorlevel%` →
  `exit /b %RC%`(echo 뒤).
- 단계 이력은 **`logs/collect_runs/<ts>.json`**(DB 장애도 기록 가능). `collection_run`
  테이블은 후순위.
- 회귀 G: critical 실패 시 collect·bat 모두 비정상 종료 / ETF 실패 시 snapshot skip.

### F — 거래·현금 그룹화 (불변식 3)
**스키마(마이그)**: `trades.trade_group_id TEXT`, `trades.leg_type TEXT`
(ASSET / AUTO_CASH / EXTERNAL_CASH).
- **`create_trade_group(con, legs)`** — 가변 leg(자산+자동현금+신규입금 **3-leg** 지원),
  같은 group_id 원자 저장. `update_trade_group()` — 수량·가격·날짜·action 변경 시
  AUTO_CASH 재계산. `delete_trade_group()` — 그룹만 삭제(date+amount LIKE 폐기).
- `04_trades` 6곳 → 그룹 API. **AUTO_CASH UI 편집/삭제 잠금**(주식 행 통해서만).
- **TWR**(`05_comparison`): memo 정규식 → **`leg_type='EXTERNAL_CASH'` 만** 외부현금흐름.
- 레거시: 같은 날·금액·CASH·`[자동현금동기화]` 후보가 **유일할 때만** 자동 연결,
  모호하면 `legacy_unlinked` 보고(삭제 금지). `link_legacy_cash.py --dry/--apply`.
- 회귀 F: 같은날 같은금액 2건 중 1건만 삭제 / 수정 시 현금 정합 / 3-leg / 레거시 unlinked.

### F-2a — 세금 신규 원장 shadow 검증 (전환 전)
`position_ledger` 확장:
- action `BUY/SELL` 만, ticker·ISO날짜·**양수 finite** 수량/가격 검증, CASH 잘못된
  action 도 error(무음 skip 폐기). lot 에 **USD+KRW 원가** 동시. 매도별
  `RealizedEvent(date, ticker, qty, realized_krw, realized_usd)`. 초과매도 → 세금 `unavailable`.
  정렬 `date, id`.
- **검증(보정 ③ — 기존 결과에 핀 금지)**:
  1. 손계산 합성 거래 테스트(불균등·부분·청산·재매수·초과·수수료).
  2. **증권사 실현손익 자료(연도·티커별) 대조** = 정답.
  3. 신규 vs 기존 `_calc_realized_gains` **차이 진단 출력**.
  4. 차이 원인 해소 후 전환.
- 이 단계에선 **즉시 조치만**: `07_ai_analysis:775` 순매매대금(`SELL-BUY amount_krw`) 오류를
  기존 공용 헬퍼(`regime._calc_realized_gains`)로 교체. 신규 RealizedEvent 는 **shadow**.
  화면 항상 **"세무신고용 아닌 추정치"**.

### F-2b — 세금 소비처 전환 (증권사 대조 통과 후)
- 증권사 대조 일치 확인 후 `regime._calc_realized_gains` / `04_trades:954` / `07` 독립
  계산 제거 → **신규 원장 단일 소비**. 미통과 시 shadow 유지·보고.

### H — UI·AI 경계 (None/NaN 공통화)
- 공용 `analyzers/ai_context.py`: `finite_or_none(v)` + `fmt_number(v, default="N/A")`.
  None/NaN/inf **직접 f-string 포맷 금지**. 07/09 컨텍스트 빌더 이전(**단위 테스트 가능**).
- 공용 quote loader `safe_last_close(ticker)`(dropna+price_asof) → 04·05·portfolio_state 재사용.
- dirty/stale 시 AI 에 과거 비중을 "현재"로 주지 않고 **보류 사유만**(Phase C 게이트 + 권위 API 연동).
- 회귀 H: fmt None/NaN/inf 무예외 / 컨텍스트 전 숫자 None 이어도 생성 성공 / quote NaN 필터.

---

## 필수 회귀 테스트 (총괄)
- D1 보유 → D2 빈 complete 후 **모든 소비처 빈 포트** 반환.
- 과거 가격만 존재 → **partial·dirty 유지**(complete 발행 안 됨).
- 계산 중 **trade revision 변경 → 발행 거부**(trade_revision_changed).
- **앱 밖 SQL 변경 후 즉시 dirty=True**(트리거 rev).
- 같은 날 같은 금액 2건 중 **1건만 정확 삭제** / 수정 시 자동현금 갱신 / 3-leg.
- 잘못된 action·음수·NaN·초과매도 **차단**.
- critical 저장 실패 시 `collect_all` 과 `.bat` **모두 비정상 종료**.
- AI 컨텍스트 전 숫자 None/NaN 이어도 **예외 없음**.
- 세금: 손계산 합성 일치 + 증권사 대조 + 신/구 차이 진단.

## 마이그레이션 안전 규칙
- 광범위 `except: pass` 금지. 적용 후 `PRAGMA table_info` + 트리거 존재 검증.
- 신규 테이블/컬럼/트리거는 항상 `migrate_*` 동반(init_db 호출). 기존 행 하위호환.

## 비전환 / 보류 (churn>이득)
- `collection_run` 테이블(JSON 우선) / 세금 전면 전환(증권사 대조 전) /
  거래소 공휴일 캘린더(2영업일 오탐 확인 후) / 서버 DB 이전(장기).

---
# 2차 경화 — 데이터 성공/실패/사용가능 계약 (S1~S4, v2026.06.21)

> 3차 리뷰 7건(부분스냅샷 거짓성공 / integrity 누락통과 / over_sell 과대허용 /
> regime 의존성 ETF만 / 0·음수가격 발행 / over_sell 세금숫자 / CRUD 연결누수) →
> 외부 4커밋 계획과 조합. **전략·룰 무변경, 데이터 계약만 강화.** 4 독립 커밋.

## 정직 비교 (외부 4커밋 계획이 내 7건 플랜보다 강한 점 — 수용)
| 항목 | 내 플랜 | 외부 계획 | 판정 |
|---|---|---|---|
| 무결성 | 조회측 integrity_ok만 | **발행 전 validate + 조회측** 이중 | 외부 ✅(나쁜 complete 자체를 안 씀) |
| over_sell | cutoff 날짜(config) | **ledger_exception 승인 테이블(trade_id)** | 외부 ✅(신규 타이핑오류 정밀 차단·감사) |
| 가격검증 | snapshot 1곳 | **Yahoo→위성→snapshot→publish 4중** | 외부 ✅(방어 심층) |
| S4 | db_session·없는row False | **+ AUTO_CASH 정확 1행·레거시 모호 삭제금지·leg 검증** | 외부 ✅ |
| status | complete/empty/partial/… | **empty=complete+saved0 단순화** | 외부 ✅ |

## right-size (외부 계획에 내가 보강/축소)
- 발행측 validate ↔ 조회측 integrity 는 **공용 헬퍼 `_validate_snapshot_rows(daily, holdings)`**
  하나로 — 두 경로 조건 드리프트 방지.
- `ledger_exception` 채택하되 **4컬럼 최소 유지**, dry-run 보고서 1회 승인 후 운영 무개입.
- **인수인계 TQQQ/SOXL 표기 → dry-run 실제 ticker(6종)로 정정**(외부 지적 반영).

---

## S1 — 수집 상태·의존성 계약  (collect_all / portfolio_state / database)  ✅ v2026.06.21 (339→344)
- `auto_snapshot_portfolio_state()` 모든 반환에 **`status`**: `complete`(빈 포트=complete·saved0
  포함) / `partial` / `failed` / `trade_revision_changed`.
- `_do_snapshot`: status≠complete → **raise**(critical 실패).
- `save_indicators`/`save_portfolio`: **실제 저장 행수 반환**, critical 0행 → 실패.
- 의존 체인 **indicators → ETF → snapshot → regime** 고정. 앞 단계 실패 → 뒤 단계
  `dependency_failed` skip + 최종 `exit 1`.
- 회귀: partial/CAS거부/DB실패 → exit1 / 빈 complete → exit0 / indicators·ETF 0행 → 실패 /
  snapshot 실패 후 regime 미실행.

## S2 — 권위 무결성 + 가격 검증  (database / regime / yahoo / ai_context / portfolio_state)  ✅ v2026.06.21 (344→349)
- **발행 전 `_validate_snapshot_rows`**(publish 내부): daily·holdings ticker 집합 **정확 일치**,
  중복·빈 ticker 없음, `published_row_count==len(daily)==len(holdings)`, 가격·수량·비중
  **유한**, 보유가 **>0**, 빈 포트는 **양쪽 0행만** 허용. 실패 → 기존 complete 보존 +
  `record_snapshot_attempt(..., "failed")`.
- **조회측 `integrity_ok`** = 같은 헬퍼. `holdings_snapshot_status()` 차단 조건:
  `integrity_ok=False ∨ dirty ∨ stale ∨ 발행없음`.
- **가격 `math.isfinite(p) and p>0` 4중**: ① Yahoo 수집 경계 ② 위성 로더(safe_last_close)
  ③ snapshot bad_set ④ publish 최종. 0·음수·NaN·inf → partial + `missing_tickers` 기록.
- 회귀: daily=1·holdings=0 → integrity False·usable False / 가격 0·음수 → partial.

## S3 — 승인형 over_sell + 세금 unavailable  (database / portfolio_state / regime / 01 / 07)  ✅ v2026.06.21 (349→355)
> ⚠️ **머지 후 필수 1회**: `approve_oversell.py --dry` → 검토 → `--apply`.
>   (미실행 시 기존 over_sell 이 미승인 → 일별 스냅샷이 partial 로 막힘)
- 신규 테이블 **`ledger_exception(trade_id, reason, approved_at, note, PK(trade_id,reason))`**
  + `migrate_*`. FIFO over_sell 오류에 **`trade_id`(오프닝 SELL rowid)** 포함.
- snapshot/TLH: over_sell 중 **승인(ledger_exception 존재)된 것만 비치명**, 신규·미승인 →
  **partial 차단**.
- 기존 over_sell **dry-run 보고서**(`approve_oversell.py --dry/--apply`) → 명시 승인.
  인수인계 ticker 표기 실제값으로 정정.
- **세금은 승인 무관 `tax_available=False` 유지**(증권사가 정답).
- 세금 표시: 원장 오류 or KRW lot 불완전 → 숫자 숨김 + "앱 산출 불가, 증권사 양도소득 자료
  확인". 계산 가능 시만 추정치. **AI 컨텍스트도 숫자 대신 `unavailable`**.
- 회귀: 신규 over_sell → partial / 승인된 과거 → 발행 / tax_available False 표시·컨텍스트.

## S4 — 거래 CRUD 트랜잭션 경화  (database)  ✅ v2026.06.21 (355→360)
- `delete_trade`·`update_trade` → **`db_session(write=True)`**(자동 rollback/close).
- 없는 row → **False**. action·수량·가격·leg_type 검증 후에만 변경.
- ASSET 수정 시 짝 **AUTO_CASH 정확히 1행** 확인(아니면 보고/중단).
- 레거시 현금 후보 **다수면 임의 LIMIT 1 삭제 금지**(자산만 삭제·모호 보고).
- 거래 변경 + dirty/revision 갱신 **같은 트랜잭션**.
- 회귀: 없는 row→False / 레거시 다중후보 삭제금지 / ASSET 수정 AUTO_CASH 1행.

## 커밋 순서 & 완료 기준
`S1 → S2 → S3 → S4`, 각 `py_compile` + 신규 적대적 테스트 + `pytest -m "not live_api"`
통과 후 master `--ff-only`. **완료 기준 = 기존 339 통과 + 위 실패 경로가 실제 exit1·
행동 차단되는 것까지** 회귀로 입증.

### 2차 경화 완료 (v2026.06.21)
S1~S4 전부 머지. 테스트 339 → **360**. 4 데이터 계약(상태/무결성/승인형 over_sell/CRUD) 가동.
⚠️ 머지 후 1회: `approve_oversell.py --apply`(과거 15건/6종 승인 — QQQ·SOXL·SQQQ·TMF·TQQQ·TSLA).

---
# 세금 추정 정직화 (T1~T2, v2026.06.21)

> 발단: S3의 전역 `tax_available`이 과거 6종 over_sell 때문에 **모든 연도·종목 숫자를
> 숨김**. 사령관 "대략이라도 올해 손익 보고 싶다" + 외부 조언(로트·매도조각·basis epoch).

- ✅ **T1**(`analyzers/tax_estimator.py` 신설): `build_tax_estimate(year, trades, checkpoints)`.
  - 로트별 `cost_quality`(EXACT/DERIVED[AUTO_CASH 복원]/UNKNOWN), 매도 **조각 분할**
    (known/unknown-cost/over_sell), over_sell **carry-forward** + **basis checkpoint(T3) epoch
    종료**. 미세 잔량은 `_material_oversell`(abs/rel/KRW 허용오차)로 ROUNDING_GAP 무시.
  - 결과 `TaxEstimate(status, known_gain/upper_gain/unresolved_proceeds/coverage/affected/issues)`.
    status = COMPLETE/PARTIAL/UNAVAILABLE. position_ledger 보유엔진 무관(독립 도메인).
  - 회귀 10종(test_tax_estimator): 부분 over_sell 분할·매수누락 미도달=known·일부소비 부분
    unknown·매도누락 미래무오염·zero체크포인트 clean·체크포인트없으면 partial·소수점 rounding·
    **다른 종목/연도 비전파**·정렬 결정성.
- ✅ **T2**(표시 전환): `_calc_realized_gains` → tax_estimator 위임(레거시 dict 호환 +
  tax_status/known/upper/coverage/affected 추가). 대시보드·07 **숨김 폐기 → "확실분 +
  (상한형/계산범위/경고)"**. 07 AI 에 구조화 경고(상한형을 확정 손익으로 표현 금지).
- ✅ **T3**(v2026.06.21): `position_checkpoint` 테이블(보유0/취득원가) + `analyzers/
  position_checkpoint.py`(set/load/delete/list) + 04_trades "📋 보유 기준점(증권사 보정)"
  UI. 엔진 연동 — zero=오염 종료, opening=누락 매수 복원. 회귀 3종(test_position_checkpoint). 370→373.
- ✅ **T4**(v2026.06.21): `_fx_for_date` — 매매/현금/위성 폼의 날짜를 폼 밖으로 빼고 환율
  기본값을 **거래일 USD/KRW**(date<=거래일 최신)로 자동 갱신 + 날짜 keyed 위젯. backdated
  거래가 오늘 환율로 박히던 함정 해소. 회귀 3종 소스스캔(test_trade_fx_wiring). 373→376.
- 테스트 360 → **376**(T1 10 + T3 3 + T4 3).


---
# P2 — 통합 보유 기준점 (보유·평단·세금 한 번에 교정, v2026.06.21)

> 발단: 사령관 "내 실제 보유(수량·평단)가 trades 역산과 다를 때 임의로 고치는 기능".
> 기존 T3 position_checkpoint(세금만)를 **현재 보유(build_positions)까지 확장**.

- `position_checkpoint.cost_usd` 컬럼 추가(평단 USD/주) + set/load/list 반영.
- `build_positions(trades, as_of, **checkpoints**)`: 체크포인트 날짜에 종목 FIFO **리셋**
  + (수량, cost_usd) 시작 로트 주입. **체크포인트 이전 over_sell 은 superseded → 억제**,
  이후 over_sell 은 유지(실제 오류). 현재보유 소비처 4곳(portfolio_state 스냅샷·regime TLH·
  04·05)에 checkpoints 전달.
- 04_trades "📋 보유 기준점" 폼에 **평단(USD/주)** 필드 추가(취득원가₩는 세금용 선택).
- 효과: "TQQQ 5주 @ $80 (기준일)" 한 번 입력 → 보유·평단·비중·over_sell·세금 **전부 교정**.
- 회귀 4종(test_position_checkpoint build_positions: opening/blend/zero/post-oversell). 380→384.
