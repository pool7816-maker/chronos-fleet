# Phase 23 (설계) — 반사실 그림자 원장 (Rule Attribution) — U1

> 작성: 2026-07-04 / 출처: `docs/STRATEGY_REVIEW_v2026.07.04.md` U1 (최우선 권고)
> 성격: **설계 박제** (구현 전 — 사령관 결재 23-⓪ 대기).
> 원칙: **신규 격발 룰 0** — 전부 관찰·기록·귀속. smart_split_log(20-②)와 동일 계보의
> 확장판. "시간이 자산" — 그림자 관찰 시계는 배포일부터 돌기 시작하므로 조기 착수 이득.

---

## 0. 업그레이드 시리즈 전체 착수 순서 (Phase 23~25 + 트리거 대기)

| 순서 | Phase | 내용 | 성격 | 추정 |
|---|---|---|---|---|
| 1 | **25 퀵윈** | DB 무결성·CI·비히클 모니터·종이 폴백·임계표 자동화 | 리스크 0, 각 반나절 | ~2.5일 분량 |
| 2 | **23 (본 문서)** | 반사실 그림자 원장 + 룰 P&L 귀속 | 관찰 인프라 (격발 0) | ~15h |
| 3 | **24** | S9 세속 약세장(2000~02) 리플레이 | 순수 연구 (운영 무변경) | ~16h |
| 트리거 | U3 모멘텀 3~6M + Phase 16 | smart_split_log 252일 축적 시점 (2027-04 예정) | 기존 설계 | — |
| 트리거 | U5 스코어카드 | Phase 23 데이터 2분기 축적 후 | §8 정량화 | — |
| 트리거 | U7 룰 일몰 | Phase 23 첫 연간 귀속 후 | 관례 명문화 | — |
| 결정 | U8 계좌 분리 | 사령관 계좌 데이터 제공 방식 결정 필요 | 별도 phase | — |

23을 24보다 먼저 두는 이유: 24는 과거 데이터 연구라 언제 해도 결과가 같지만,
23은 **미래 관찰**이라 하루 늦으면 증거 하루 손실.

---

## 1. 목표

> "룰 전체가 밥값을 하는가(거시), 어떤 룰이 하는가(미시)를 **실운영 데이터로** 측정."

- 거시층: **"룰 없는 크로노스"** 그림자 포트폴리오를 일별 병행 기록 → 실제 함대 vs
  그림자의 누적 성과 괴리 = **룰 체계 전체의 실측 알파**.
- 미시층: 룰 격발 1건마다 지시 편차(Δw)와 30/90 영업일 사후 상대성과를 귀속 →
  분기 "룰별 P&L 기여" 표 → **증거 기반 룰 가지치기** (W1 룰 스프롤 / W2 과최적화 /
  W8 강등 기준 부재 동시 해소).

비유: smart_split_log 가 "70/30 vs 스마트 적립" 1개 룰의 A/B 라면, Phase 23은
**룰 체계 전체의 A/B**다.

## 2. 사령관 결재 사항 (23-⓪)

> ✅ **결재 완료 (2026-07-04)**: 전 항목 권고안 채택 — ① B0+B1 병행 ② net flow
> 5영업일 롤링 ③ forward-only(소급 없음) ④ §5 분류표 승인 ⑤ 지평 30/90 영업일
> (180일은 필요 시 후속 ALTER — 첫 데이터 지연 방지).

| # | 항목 | 권고안 | 대안 |
|---|---|---|---|
| 1 | 그림자 기준선 | **B0 + B1 2종 병행** (아래 §3) | B1 단독 (테이블 절반) |
| 2 | 현금흐름 미러 | 일별 net flow = ΣBUY − ΣSELL (코어+SGOV, 위성 제외) | 수동 적립액 입력 |
| 3 | 소급 백필 | **하지 않음** — forward-only (배포일 = 관찰 D0) | experiments/ 소급 연구 별도 |
| 4 | rule_id 분류표 | §5 표 (~20종) 승인 | 항목 가감 |
| 5 | 귀속 지평 | 30/90 영업일 2종 | +180일 추가 |

⚠️ 결재 #3 근거: 소급 재구성은 trades 35티커·전략 3~4회 대전환 이력 때문에
"당시 룰이 지시했을 것"의 정직한 복원이 불가능(사후 해석 오염). smart_split_log 와
동일하게 **앞으로만 정직하게 쌓는다.**

## 3. 그림자 기준선 정의 (거시층)

```
B0_hold — 완전 무개입 대조군:
  적립 유입 시 config 목표비중(PORTFOLIO_TICKERS.weight)대로 매수. 매도 영원히 없음.
  리밸런싱 없음. → "아무것도 안 했으면"의 하한 대조군.

B1_band — 룰 없는 크로노스 (정직한 대조군):
  B0 + 밴드(min/max) 이탈 시 목표비중 복귀 리밸런싱만.
  VIX 기상도/딥바이/컷로스/거품 상한/기어/70·30 전부 없음.
  → 실제 함대와의 괴리 = "§2~§4 전술 룰 체계"의 순기여.
```

- 두 그림자 모두 실제 함대와 **같은 날, 같은 금액**의 현금흐름을 받는다 (§4).
- 가격은 `portfolio_etf`/`portfolio_daily_state` 경로 재사용 — **yfinance 재호출 금지**
  (이중 진실 금지, 신선도 게이트 일원화).
- 위성/QUAL 제외 — 코어 8자산 + SGOV 만. (FACTOR_ROT 귀속은 미시층에서 처리.)

## 4. 현금흐름 미러

```
inflow(d) = Σ BUY 금액(d) − Σ SELL 금액(d)     # trades, 코어 8 + SGOV
  > 0  → 신규 적립으로 간주, 그림자에 동일 USD 투입 (목표비중 배분)
  ≤ 0  → 내부 회전(리밸런싱/딥바이/TLH 왕복)으로 간주, 그림자 무동작
```

- 근거: 내부 회전은 SELL→BUY 가 상쇄되어 net ≈ 0 (수수료 오차 무시 수준).
  TLH 왕복(매도 후 당일/익일 재매수)도 이틀 창에서 상쇄 — **5영업일 롤링 net** 으로
  스무딩해 왕복 잔차 흡수 (구현 상수 `SHADOW_FLOW_WINDOW = 5`).
- 인출(실제 순유출) 발생 시: 그림자도 동일 USD 를 현재 비중 비례로 매도.
- 검증 테스트: "순수 리밸런싱 왕복 시나리오에서 그림자 flow = 0" 핀 (§8).

## 5. rule_id 분류표 (미시층 계보)

`_build_action_items` 산출 항목에 `rule_id` 키 추가 (기존 소비처는 미지의 키를
무시하므로 **무파괴 확장**). 분류표는 config `RULE_TAXONOMY` 에 단일 공급원으로:

| rule_id | § | 대표 액션 |
|---|---|---|
| QLD_CUTLOSS_1 / _2 | §2-E | QLD SELL 40→30(25)/→20(15) |
| BUBBLE_CAP | §2-E | QLD 상한 매도 → SPY |
| VIX_MOVE_JOINT | §4-3 | QLD 50% 축소 |
| SKEW_DIV | §4-2 | QLD 신규 중단·적립 50% 파킹 |
| SKEW_BRAKE | §2-B | 투입 50% 감속 |
| HOURGLASS | §4-A | QLD→RSSY 5%p + 매수 중지 |
| MOVE_OVERRIDE | §4-1 | RSSB 20→15 |
| FACTOR_ROT | §2-H | AVUV↔QUAL 스위칭 |
| DEEPBUY_SELL_L1/L2/L3 | §2-D | 타깃 자산 매도 (단계별) |
| GEAR_SCOUT / GEAR_MAIN1 / GEAR_MAIN2 | §2-D | QQQ 40% / QLD 1·2차 투하 |
| GOLDEN / PANIC_RELEASE | §2-D/§1 | 본대 가속 / 재진입 |
| REVERSE_VIX | §2-D | 생존밴드까지 추가 매도 |
| TLH / YE_TLH | §2-F/§2-C#5 | 손실 확정 왕복 |
| INFL_SPECIAL | 6-a/b | KMLM/GDE 17→20% |
| DUAL_MOM | §3-A | 적립 50% 파킹 |
| WHIPSAW | §3-B | 적립 SGOV 재시작 |
| ACCUM_7030 | §2-A | (관찰 전용 — smart_split_log 와 연결) |

## 6. DB 스키마 (신규 3종)

```sql
CREATE TABLE IF NOT EXISTS shadow_portfolio_state (
    date              TEXT NOT NULL,
    variant           TEXT NOT NULL CHECK(variant IN ('B0_hold','B1_band')),
    ticker            TEXT NOT NULL,
    shares            REAL,
    price             REAL,               -- portfolio_etf 재사용 (재호출 금지)
    market_value_usd  REAL,
    weight_pct        REAL,
    stale_price       INTEGER DEFAULT 0,  -- 전일가 이월 시 1 (fail-closed 계약)
    created_at        TEXT DEFAULT (datetime('now','localtime')),
    UNIQUE(date, variant, ticker)
);

CREATE TABLE IF NOT EXISTS shadow_cashflow_log (
    date            TEXT NOT NULL,
    variant         TEXT NOT NULL,
    inflow_usd      REAL,                 -- 5영업일 롤링 net (음수 = 인출 미러)
    allocation_json TEXT,                 -- {"QLD": 123.4, ...} 배분 내역
    UNIQUE(date, variant)
);

CREATE TABLE IF NOT EXISTS rule_attribution (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    fired_date      TEXT NOT NULL,
    rule_id         TEXT NOT NULL,        -- config RULE_TAXONOMY 키
    action          TEXT,                 -- BUY / SELL / WATCH / HOLD
    ticker          TEXT,
    delta_weight_pct REAL,                -- 지시 편차 (+매수 / −매도, NAV %p)
    replaced_ticker TEXT DEFAULT 'SGOV',  -- 편차 반대편 (대부분 SGOV)
    executed        INTEGER DEFAULT 0,    -- action_log 이행 대조
    pnl_30d_pctp    REAL,                 -- Δw × (r_ticker − r_replaced), NAV %p
    pnl_90d_pctp    REAL,
    status          TEXT DEFAULT 'open',  -- open / measured_30 / measured_90
    created_at      TEXT DEFAULT (datetime('now','localtime')),
    UNIQUE(fired_date, rule_id, ticker)
);
```

⚠️ **귀속 수식의 정직성 캡션 (대시보드·회고 표기 의무)**:
`pnl = Δw × (r_asset − r_replaced)` 는 **1차 근사**다 — 격발 후 경로 재구성(후속 룰
연쇄, 부분 이행)이 아니라 "그 지시 조각의 단독 상대성과". WATCH/감속류(Δw 산정
불가)는 귀속 제외하고 발동 횟수만 집계. 미이행(executed=0)은 **지시 성과**와
**이행 성과**를 분리 집계 (사령관 행동 편향 데이터 — 중기 목표 "행동 편향 패턴"과
직결).

## 7. 모듈·배선

### 신규 `analyzers/shadow_portfolio.py` (streamlit-free)
```python
def step_shadow(target_date: str | None = None, verbose: bool = False) -> dict:
    """B0/B1 그림자 1일 전진. collect_all 권위 스테이지에서 호출.
    1) 전일 shadow_portfolio_state 로드 (없으면 D0 초기화 — 실제 함대 시가총액으로 시딩)
    2) 당일 가격: portfolio_etf → 결측 시 전일가 이월 + stale_price=1
       (연속 stale > PRICE_STALE_MAX_BDAYS → 그 날 발행 차단 — cascade N2 계약 준수)
    3) 5영업일 롤링 net flow 산출 → 양수면 목표비중 배분 매수 기록
    4) B1: 밴드 이탈 검사 → 목표비중 복귀 리밸런싱
    5) UPSERT + 발행 성공 여부 반환
    """

def mature_attributions(target_date: str | None = None) -> dict:
    """rule_attribution open 레코드 중 30/90 영업일 경과분의 pnl 채움.
    가격은 portfolio_etf as-of 조회 (no-lookahead: fired_date 이후 가격만)."""
```

### D0 초기화 결정
그림자 시작 잔고 = **배포일 실제 함대 평가액과 동일 USD, 목표비중 배분**.
(실제 보유를 복제하지 않음 — "그날 룰 없이 새로 시작했다면"이 대조군 정의.)

### 배선 (전부 기존 스테이지 패턴 재사용)
- `collect_all.py`: `_do_snapshot`(함대 스냅샷) 직후 스테이지 2개 추가 —
  `_do_shadow()` (non-critical), `_do_attribution_mature()` (non-critical).
  run log 에 스테이지 결과 포함 (§46 관측성 계약).
- `analyzers/regime.py`: `_build_action_items` 항목에 `rule_id` 부여 +
  `run_regime(save=True)` 경로에서 actionable 항목(Δw 산정 가능)을
  `rule_attribution` INSERT (UNIQUE 로 중복 격발 흡수 — 같은 룰 지속 발동 시
  최초 격발일만 기록, 해제 후 재격발은 신규 행).
- `pages/05_comparison.py`: 성과 리포트에 실제 vs B0/B1 누적곡선 1개 추가
  (performance.py `load_fleet_returns` 패턴 재사용 — shadow 버전 로더).
- `analyzers/snapshot_engine.py`: 분기 문서에 "룰 P&L 기여" 표 주입 —
  **검정불가 게이트**: rule_id 당 measured n < 5 → "표본 부족" 라벨 (수치 미표시),
  전체 괴리곡선은 126일 미만 → "관찰 축적 중" (performance.py `enough` 재사용).

## 8. 테스트 계획 (23-⑤)

| 테스트 | 핀 |
|---|---|
| 그림자 결정론 골든 | 같은 입력 2회 실행 = 동일 상태 (UPSERT 멱등) |
| 현금흐름 미러 | 리밸런싱 왕복(SELL 100 + BUY 100) → flow 0 / TLH 이틀 왕복 → 5일 창 내 상쇄 |
| no-lookahead | step_shadow(D) 가 D+1 가격 접근 시 실패하는 as-of 쿼리 검증 |
| stale fail-closed | 가격 결측 1일 = 이월+마킹 / 연속 초과 = 발행 차단 (N2 계약) |
| 귀속 수식 핀 | Δw=−5%p, r_QLD=−10%, r_SGOV=+0.4% → pnl_30d=+0.52%p (컷로스가 벌었다) |
| 이행 분리 | executed=0 건이 이행 성과 집계에서 제외되는지 |
| E2E | 시나리오 리플레이(S1~S8) 실행 시 rule_attribution 행 생성 + rule_id 정합 |
| 스키마 | test_database_schema 확장 3테이블 |

## 9. 작업 분해·추정

| 서브 | 내용 | 추정 |
|---|---|---|
| 23-⓪ | 사령관 결재 5건 (§2) | — |
| 23-① | 스키마 3종 + shadow_portfolio.py (B0/B1 엔진 + D0 초기화) | 4h |
| 23-② | 현금흐름 미러 (5일 롤링 net) + collect_all 배선 2스테이지 | 3h |
| 23-③ | RULE_TAXONOMY + action_items rule_id + rule_attribution 기록/성숙 배치 | 3h |
| 23-④ | 05_comparison 곡선 + 분기 문서 룰 P&L 표 (게이트 포함) | 3h |
| 23-⑤ | 테스트 8종 (§8) | 3h |

합계 ~16h. 산출물이 사령관에게 처음 보이는 시점: 배포 +1일(그림자 곡선),
+30영업일(첫 귀속), +1분기(첫 룰 P&L 표).

## 10. 하지 않는 것 (경계 명시)

- ❌ 그림자 성과로 **자동 룰 토글/강등** — 판단은 분기 리뷰에서 사령관. (U7 룰 일몰
  정책의 입력 데이터일 뿐, 격발 체계와 완전 분리.)
- ❌ 소급 백필 (결재 #3) / ❌ 룰 조합별 완전 반사실 시뮬레이션 (경로 폭발 —
  1차 근사 + 거시 괴리 2층으로 충분, 필요 시 Phase 24 하니스에서 특정 룰만 심층).
- ❌ 위성·QUAL 그림자 편입 (FACTOR_ROT 는 미시층 귀속으로만).
