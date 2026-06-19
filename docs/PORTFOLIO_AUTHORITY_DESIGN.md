# 포트폴리오 권위 데이터 모델 — 설계 (v2026.06.17)

> 발단: 코드리뷰 5건(매도 잔존/평단 불일치/AI None/DB락/FRED랙) → 외부 에이전트가
> "계산 성공 ≠ 권위 발행 성공, 불완전 결과가 정상 데이터를 덮지 않는다" 원칙의
> 정밀 설계 제시. 본 문서 = 그 설계 채택 + **기존 시스템 통합·right-size·누락 보강**.

---

## 0. 정직한 비교 (내 1차 설계 vs 외부 설계)

| 항목 | 내 1차 | 외부 설계 | 판정 |
|---|---|---|---|
| 매도 잔존 | DELETE→INSERT | **partial은 기존 행 미손상** | 외부 ✅ (내 DELETE→INSERT는 15시 partial이 09시 정상을 *파괴*하는 역결함) |
| 평단 | 이동평균 | **FIFO lot** | 외부 ✅ (기존 §양도차익 FIFO 세금계산과 정합 — 내 이동평균은 불일치) |
| 보유 폴백 | 미언급 | **목표비중 위장 제거** | 외부 ✅ (regime:191 — 리뷰 최대 버그, 내가 놓침) |
| DB 락 | `_conn()` 헬퍼 | **db_session(BEGIN IMMEDIATE)+예외 비삼킴** | 외부 ✅ |
| dirty 추적 | 없음 | **거래 변경 후 지시 보류** | 외부 ✅ |

→ **외부 설계를 골격으로 채택.** 아래는 그 위의 업그레이드.

## 1. 업그레이드 — 기존 시스템 통합 (병렬 신설 금지)
프로젝트 원칙(churn>이득 회피, §38.5)에 맞춰 **이미 있는 것에 얹는다**:
- **dirty/quality → 기존 `DATA_QUALITY` 게이트(Phase 19-①: ok/degraded/hold_new_buys/
  blocked)에 통합.** 새 `portfolio_quality` 독립 필드 만들지 말고 게이트의 한 입력으로.
- **FIFO lot → 기존 §양도차익 FIFO 세금계산(Phase 19-③)에 연결.** 같은 lot 결과 공유.
- **publish 모델 → 기존 `auto_snapshot_portfolio_state`(653ec89, 스케줄러 권위)를
  *확장*** (대체 아님). collect_all 이 이미 권위 작성자.
- **shared ai_context → fmt_num + 섹션 빌더 공유, 단 단일 render 강제 금지** (07 분석
  vs 09 chat 은 섹션 요구가 달라 과결합 위험 — 외부도 "필요 섹션만 선택" 인정).

## 2. 업그레이드 — right-size
- `portfolio_snapshot_meta`: 채택하되 **핵심 컬럼 우선**
  (date PK / status / published_at / dirty_since / missing_tickers / source).
  published_row_count·last_attempt_at·error 는 관측성 — 추가하되 필수 아님.
- **migrate_* 패턴 필수** (외부 설계 누락): 기존 DB 에 `migrate_portfolio_snapshot_meta`
  추가 (init_db 에서 호출). 신규 테이블은 항상 마이그 동반.

## 3. 업그레이드 — 외부 설계가 덜 짚은 것 (보강)
1. **`MAX(date)` 소비처 전수 라우팅**: `_get_current_holdings` 외에도 performance.py /
   05_comparison / daily_state 트래젝터리 등 `MAX(date)` 직접 조회가 다수.
   `load_authoritative_portfolio_snapshot()` 로 **전부** 라우팅해야 일부 경로가 stale
   안 남음. (안 하면 반쪽 수정)
2. **rebuild/backfill 정합**: 이번 세션 `rebuild_period_snapshots(force=True)` 와
   publish 모델의 "권위 날짜" 정의 일치 확인.
3. **over-sell 분리**: 보유 초과 SELL 은 *데이터 입력 오류*지 가격 결손이 아님.
   `partial`(가격 커버리지) 과 **별도 validation 오류**로 분리 (입력 시점 차단).
4. **비삼킴 파급**: `_save_regime_log` 성공 반환 → collect_all 이 *확인*해 실패 시
   성공 메시지 금지. run_regime(save=True) 의 **모든 호출자 감사** 필요(새 반환 처리).

## 4. 위험순 단계 (big-bang 금지 — 각 단계 독립 머지+테스트)

### Phase A — 영속 안전 핵심 (저~중위험, 최우선)
- `db_session(write=False)` 컨텍스트 매니저 + regime 25 connect → 라우팅(쓰기=write True).
- `_save_regime_log` 성공 반환 + collect_all 확인.
- `portfolio_snapshot_meta` + `migrate_*` + `publish_portfolio_snapshot()`
  (BEGIN IMMEDIATE, complete 만 DELETE→INSERT, partial/failed 는 기존 행 미손상 + 시도기록).
- `auto_snapshot` 이 publish 호출하도록 전환. **04_trades:754 페이지 자동저장 제거.**
- `_get_current_holdings` → 계약 변경({holdings,status,dirty,age,usable_for_actions}),
  **목표비중 폴백 제거**, 빈 포트폴리오 `{}` 그대로(위장 금지). DATA_QUALITY 게이트 연동.
- 테스트: 같은날 종목제거 / 빈 포트 / 09 성공→15 partial 미손상 / 락 rollback / 저장실패 전파.

### Phase B — FIFO 포지션 원장 (중위험)
- `analyzers/position_ledger.py`: Lot/Position, `build_positions(trades, as_of)` — date,id
  순, BUY=lot 추가, SELL=FIFO 차감, 청산=lot 제거, 재매수=새 lot, 초과SELL=validation 오류.
- 공용화: portfolio_state:34 / 04_trades:641 / 05_comparison:55 / regime TLH:1613.
  §양도차익 세금계산은 같은 lot 결과 소비.
- 테스트: 불균등 매수 / 부분매도 / 청산·재매수 / 초과매도 / 실현손익.

### Phase C — AI 컨텍스트 + 품질 UX (저위험)
- `analyzers/ai_context.py`: `fmt_num(v,spec,suffix,missing)` (None/NaN/0 분리) +
  섹션 빌더. 07/09 공유, 섹션 선택. 09 None 크래시(qqq_mdd/inflation) 해소.
- dirty/partial/stale 시 비중 기반 지시 보류 + 사유 노출(DATA_QUALITY 연동).
- 테스트: 순수 컨텍스트 빌더 결측 전조합 + 기존 소스스캔 유지.

### Phase D — FRED cadence (저위험, 독립)
- `_FRED_CADENCE_OVERRIDE` 시리즈별 발표랙(월간+랙 ~95). (선택: FRED_INDICATORS freq 메타.)

## 5. 권고

### 구현 현황 (v2026.06.17)
- ✅ **Phase A 완결** (A-1~6b, 8커밋): db_session+busy_timeout 통일 / 권위 발행 모델
  (partial 미손상) / auto_snapshot 전환·페이지 자동저장 제거 / 목표비중 폴백 제거 /
  _save_regime_log 비삼킴 / save_trade+트랜잭션 dirty / **보유 게이트**(dirty 시
  적립·비중 지시 보류, 신호 유지).
- ✅ **Phase B 핵심**: position_ledger FIFO 엔진 + 4소비처(portfolio_state·regime TLH·
  04_trades·05_comparison) 통일. 세금계산은 이미 올바른 FIFO라 미변경(선택 DRY 후속).
- ✅ **Phase C** (v2026.06.19): 07/09 AI 컨텍스트 게이트 "보류" 노출
  (스냅샷 dirty/stale 시 비중·적립 실행 지시만 보류, 신호 유지). 09 None 크래시
  (qqq_mdd/inflation) 가드는 본 세션 선행 처리. shared ai_context.py(fmt_num)는
  과결합 위험 대비 이득 작아 보류(선택 후속).
- ✅ **Phase D** (v2026.06.19): `_FRED_CADENCE_OVERRIDE` 느린 월간 6종 95일
  (PCE/JOLTS/CFNAI/RSAFS/UMCSENT/M2SL) — 76일 거짓 WARN 제거.
- ⬜ DATA_QUALITY 게이트 완전 합성 — 선택 후속(현 보유 게이트로 안전가치 확보됨).
- ✅ **2차 코드리뷰 경화(v2026.06.19)** — Phase A 완결 선언 전 발견된 불변식 누수 4건:
  - ① **전량 매도 계약 단절**: `auto_snapshot` 보유 0 시 조기 return → `publish([],[])`로
    빈 complete 발행(dirty 해제). `_get_current_holdings` 의 `portfolio_holdings`
    MAX(date) 직접 조회 폐기 → `load_authoritative` 단일 경로(게이트/보유값 일원화).
  - ② **dirty 뒤 BUY/SELL 누출**: 게이트 태깅을 `current_pct` 만 → **모든 BUY/SELL**
    포함(3단계 풀베팅 등 current_pct 없는 실행 지시도 보류). WATCH·신호는 유지.
  - ③ **FIFO 오류 무시**: `build_positions().errors` 를 소비처에서 확인 — 권위는 partial
    기록, TLH unavailable, 04/05 페이지 경고.
  - ④ **AI None 크래시**: 09 qqq_mdd(`or 0`) + 4분면 inflation None 가드.
  - 테스트 +4(`test_authority_invariants.py`: 전량매도·dirty위기 BUY/SELL 0·over_sell partial·None가드).
- 테스트 189 → **297**.
Phase A(안전 핵심)부터. **목표비중 폴백 제거 + partial 미손상**이 실질 안전가치 최대.
A→B→C→D 각 독립 커밋·전체 회귀(266+). 브랜치는 지정 `claude/gallant-allen-cj8j3p`
(worktree 분리 불요 — 본 환경 단일 브랜치 워크플로우).

### 결정란 (사령관)
- ⬜ FIFO vs 이동평균 (권고 FIFO — 기존 세금계산 정합)
- ⬜ snapshot_meta 컬럼 범위 (핵심 6 vs 풀 9)
- ⬜ dirty 시 보류 범위 (비중 기반 지시만 vs 적립 포함)
