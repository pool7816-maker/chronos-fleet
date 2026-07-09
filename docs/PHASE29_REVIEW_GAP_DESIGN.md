# Phase 29 (설계) — 코요리 Q2 분기 리뷰 격차 이식 (K0~K4)

> 작성: 2026-07-09 / 계기: 독립 CSV 시스템(코요리 CIO) 2026 Q2 분기 리뷰 대조 감사.
> 성격: **전부 정보성 — 신규 격발 룰 0, 자동 매매 연결 ❌, fail-open**(판정 실패 시
> 캡션 생략, 페이지 사망 금지 — R1 교훈).
> 대조 결론: 리뷰 개정 6건 중 3건은 크로노스에 기존 구현(캡 전용 원칙·내부 폭
> 계층·이벤트 윈도우), SKEW 145/멜트업 Top 트리거는 격발 룰이므로 백테 관문
> 미통과 시 채택 불가. 진짜 격차는 아래 K1~K4.

---

## K0 ✅ RSSB 비중 결정 — 기존 20% 유지 (사령관 결재 2026-07-09)

**코요리 Q2 리뷰의 "RSSB −5%p 집행 최종 비준"은 크로노스 미채택.**

- **사유 (사령관)**: 위성 비중이 있을 때/없을 때가 있어 실효 코어 비중이 이미
  변동한다 — 코어 목표까지 움직이면 위성 유무와 결합해 이중 변동. 코어 목표는
  안정 기준선으로 유지.
- config.PORTFOLIO_TICKERS **무변경** (RSSB weight 0.20 / min 0.16 / max 0.25).
- 근거 데이터(1Y 상관 0.957)는 무시가 아니라 **K2 자동 감시로 이관** — danger
  지속 시 분기 리뷰 결정란에 자동 등재되어 다음 판단의 근거 표가 된다.
- 코요리 시트와 크로노스의 목표 비중 불일치(코요리 RSSB 15~16→10~11%)는
  **크로노스가 정본** — 실계좌 리밸런싱은 크로노스 밴드 기준.

---

## K1 — 집행 원장 (미이행 지시 추적) ⭐ 1순위 (~4h)

**격차**: 코요리 리뷰의 핵심 진단 "패배 셋 모두 판단이 아닌 집행의 문제"
(RSSB 축소 3개월 미집행, '진입은 기계적·출구는 재량'). 크로노스도 동일 사각 —
action_log 에 지시는 쌓이나 **trades 로 이어졌는지 대조하는 회로가 없다**
(기어 매수 이행 확인만 예외).

**발견**: `rule_attribution` 테이블(P23)에 `executed INTEGER DEFAULT 0
-- action_log 대조 (후속 배선)` 컬럼이 이미 예비돼 있음 — **K1 = 이 컬럼의
후속 배선**. 신규 테이블 0, 스키마 변경 0.

### 설계
- **신규 모듈 `analyzers/execution_ledger.py`** (순수 판정 + UPDATE 1종):
  1. `match_executions(as_of, window_bd=5)` — status='open' AND
     action∈(BUY,SELL) AND executed=0 에피소드를 trades 와 대조:
     - 매칭: `fired_date ≤ trade.date ≤ last_seen + window_bd(영업일)`,
       동일 ticker + 동일 방향, `leg_type NOT IN ('DIVIDEND')` + CASH/AUTO_CASH
       행 제외 (reconcile_trades 와 동일 제외 규약). 수량/금액은 검증하지 않음
       (정보성 — 부분 집행도 이행으로 인정).
     - 매칭 시 `executed=1` UPDATE. **forward-only** — 과거 에피소드 소급 없음.
     - 추상 티커 매핑(config): `"방어자산"`(역VIX 수확) → 방어군 SELL 아무거나,
       `"수익권자산"`(위기알파 수확) → 코어 SELL 아무거나, `"SEMI"`/`"적립"` 류
       WATCH 는 대상 외 (Δw 없음 — RULE_TAXONOMY 규약 그대로).
  2. `pending_directives(as_of)` — 반환: rule_id/라벨/ticker/action/fired_date/
     경과 영업일/상태 3분류:
     - `pending`: 윈도 내 (배너 없음 — 기존 지시서 표시로 충분)
     - `overdue`: 윈도 초과 + 신호 지속 중 (last_seen 최근) → **빨간 배너**
     - `lapsed`: 신호 소멸(에피소드 종결)까지 미집행 → **미이행 박제** (기각을
       박제하는 정직성 원칙의 집행 버전)
  3. 영업일 계산은 `portfolio_state._bdays_between` 재사용 (R7 휴장일 제외).
- **호출 지점**: collect_all.py 스테이지 (shadow_ledger 다음, non-critical —
  실패해도 수집 사망 금지).
- **UI**:
  - `01_dashboard` 최상단: overdue ≥1 → `st.error` "🚨 미이행 지시 N건 (최장
    K영업일): §룰라벨 — TICKER SELL" (코요리 '데일리 빨간 플래그' 이식).
  - `05_comparison` 그림자 섹션 하단: 룰 발동 대비 집행률 표 (분기 룰 재판
    표의 '집행' 열 준비물 — Q3 회고 때 코요리 리뷰와 나란히 검증).
- **config**: `EXECUTION_LEDGER = {"match_window_bd": 5, "banner_max": 3,
  "abstract_sell_groups": {"방어자산": [...], "수익권자산": "CORE"}}`
- **핀 (~8종)**: BUY/SELL 매칭, 방향 불일치 비매칭, 윈도 초과 overdue, 신호
  소멸 lapsed, DIVIDEND/CASH 제외, 추상 티커 매핑, 휴장일 낀 윈도, 기존
  에피소드 회귀 무영향.

---

## K2 — CORR_RULES 배선 (상관 자동 판정) ⭐ 2순위 (~2.5h)

**격차**: `config.CORR_RULES`(2026-04-03 확정)가 **정의만 되고 어디에도 배선
안 됨** (임계표 등재가 유일한 참조). 252일 롤링 상관은 매일
`portfolio_etf.corr_252d` 에 수집 중인데 판정 없이 차트 표시만 — 코요리가
수동 리뷰로 잡은 RSSB 1Y 0.957 을 크로노스는 자동 적발 못 했다.

### 설계
- **health_check 신규 섹션 `check_correlation_health(db_path)`** (DB 읽기만,
  네트워크 무관, 매 실행):
  - 대상: CORR_GROUP 등재 자산 중 보유분. EDV(regime_dependent)는 판정 제외
    — 수치만 정보성 표시 (config 주석 규약 그대로).
  - 최신 corr_252d → CORR_RULES 밴드 판정:
    - stacking: ≥0.90 danger → **[WARN] "축소 검토 구간"** / 0.85~0.90 caution
      → [OK]ⓘ / <0.40 danger_lo → [WARN] (스태킹이 주식과 디커플 = 상품 변질)
    - alternative: ≥0.40 → [WARN] / 0.20~0.40 caution → [OK]ⓘ
  - **지속성 판정 (코요리 '2분기 연속 자동 등재' 이식)**: 분기말(3·6·9·12월
    말 ±5영업일 마지막 행) corr_252d 를 이력에서 직접 산출 — 신규 테이블 불요.
    2분기 연속 caution 이상 → [WARN] "**축소 후보 자동 등재** — 분기 리뷰
    결정란 대상".
  - **1Y 단독 격발 금지 (코요리 KMLM/GLD 원칙)**: corr_63d 가 정상 밴드면
    WARN 문구에 "(단기 3M {x:.2f} 정상 — 1Y 단독, 관찰 우선)" 병기.
  - 데이터 부족(< 2분기 이력) 시 침묵 (검정불가 게이트).
- **05_comparison** 상관 차트 아래 동일 판정 라인 (health_check 의 순수 함수
  `_corr_verdict()` 를 페이지가 import — 이중 구현 금지).
- **선결 결재 2건 (config 정정)**:
  1. **RSSY 그룹 정정: alternative → stacking** — RSSY 는 주식 100%+캐리
     스태킹 상품이라 alternative 밴드(정상 ≤0.20)로 판정하면 첫날부터 상시
     오탐. stacking 밴드(0.40~0.85 정상)가 상품 구조에 정합.
  2. **RSST 항목 제거** — 2026-05-05 CTA 교체 완료된 죽은 티커 (§37류 잔재).
- **핀 (~6종)**: danger/caution/normal 경계값, 2분기 연속 등재, 1Y 단독 병기
  문구, 이력 부족 침묵, alternative 그룹, RSSY 그룹 정정 반영.

---

## K3 — 인플레 실현/기대 분열 캡션 (~2h)

**격차**: 코요리 Q2 의 지배 구도 "실현(CPI 4.2%) hot vs 기대(T10YIE 2.25)
cold 분열 체제"가 크로노스 4분면에선 혼합 점수 하나로 뭉개진다. 축 자체는
백테 확정(v2, r=+0.85)이므로 **불변** — 분해 표시만 추가.

### 설계
- `INDICATOR_SCORE_RULES` 인플레 축 지표에 메타 키 `"subgroup"` 추가
  (스코어링 로직은 무시하는 순수 태그 — 기존 점수 계산 무영향):
  - `realized`: CPI_YOY / PCE_YOY / PPIACO_YOY
  - `expected`: T5YIE / T10YIE
  - WTI_1M(투입 충격)/DFII10(실질금리)/ATLANTA_WAGE(양축)는 태그 없음 = 분해
    제외 (명시적).
- **`analyzers/period_analytics.py` 신규 순수 함수
  `decompose_inflation_axis(values) -> dict`**: 기존 스코어링 재사용, 서브그룹
  내 가중 재정규화 점수 2개(-1~+1) + `divergence = realized − expected`.
  - `|divergence| ≥ 0.6` → 분열 라벨 ("실현 hot·기대 cold" / 역방향).
  - 어느 서브그룹이든 지표 전멸 시 None (fail-open).
- **UI**: `01_dashboard` 4분면 카드 캡션 1줄 —
  "🌡️ 인플레 분해: 실현 +0.72 / 기대 −0.15 → **분열 체제**(실현 hot·기대
  cold) — 사분면 라벨은 혼합 점수 기준". 정합 시: "실현/기대 정합 (Δ0.21)".
- **config**: `INFLATION_SPLIT = {"divergence_min": 0.6}` (정보성 캡션 전용
  주석 필수).
- **핀 (~5종)**: 분열 시나리오 합성값, 정합 시나리오, 결측 재정규화, 인플레
  축 subgroup 태그 무결성, **기존 축 점수 회귀 불변** (Phase 21-④b 핀 보강).

---

## K4 — 평시 탄약 하한 캡션 (선택, ~1h)

**격차**: 코요리 "SGOV 5~7% 상시 버퍼 제도화"의 크로노스식 번역. §2-B 통합
풀은 하한 명문이 없음 — 5월 코요리 복기("현금 0% = 기동력 제로")가 실증한
관측 공백. 단 크로노스 탄약은 딥바이 때 **소진되는 게 정상**이므로 상시
하한은 오탐 — **평시 한정** 캡션.

### 설계
- **`analyzers/exposure.py` 신규 순수 함수
  `ammo_floor_verdict(cash_pct, qqq_mdd, gear_state)`**:
  - 평시 정의: `qqq_mdd > MDD 1단계(-10%)` AND `gear_state == "standby"`
    (딥바이 사이클 비활성).
  - 평시 AND `cash_pct < AMMO_FLOOR["min_pct"]` → 🟡 "평시 탄약 {x:.1f}% < 5%
    — 기동력 저하 (§2-B 통합 풀)". 미수(음수)면 R1 미수 문구 병기.
  - **딥바이 활성/기어 진행 중이면 무조건 침묵** (탄약 소진 = 정상 작동).
- **UI**: `01_dashboard` 실질 위험노출 카드 + `05_comparison` 현금 섹션.
- **config**: `AMMO_FLOOR = {"min_pct": 0.05}` — "정보성 캡션 전용, 격발 룰
  아님, §2-B 하한 명문화는 방법론 개정 사항" 주석.
- **핀 (~4종)**: 평시+부족 warn / 평시+충분 침묵 / 딥바이 활성 침묵 /
  미수 음수 문구.

---

## 채택 불가 판정 (박제 — 재론 방지)

| 코요리 제안 | 판정 | 사유 |
|---|---|---|
| SKEW 145 + VIX<20 3일 → 컷로스 60→20일 SMA 자동 타이트닝 | ❌ 백테 관문 | 신규 격발 룰. 크로노스 SKEW 임계는 적응형 분위수(§39, 현 150) — 고정 145 채택은 사전 결재 기준 백테(S9 식 in-sample+OOS) 통과 필수. 탄창 룰 OOS 소멸 전례로 사전 확률 낮음. 원하면 별도 라운드 |
| 멜트업 Top 3방향 매도 트리거 | ❌ 설계 불일치 + 데이터 부재 | 크로노스는 Top 예측 매도 안 함(캡+컷로스가 무예측 처리). NFP 서프라이즈 축은 컨센서스 데이터가 FRED 에 없어 구현 불가 |
| 시나리오 트리 제4축(AI/레버리지) | ❌ 방법론 외 | 크로노스는 시나리오 트리 미사용. 6/23형 청산은 VIX/MOVE/SKEW/MDD 반응 경로가 커버 — 리뷰 자신의 결론("알파는 예측 아닌 규율")과 정합 |
| 실현/기대 '기대 우선' 축 재설계 | ❌ 백테 기확정 | 인플레 축 v2 혼합 가중은 940개월 백테로 확정(r=+0.85) — 재설계 아닌 K3 분해 표시로 대체 |

---

## 구현 순서·검증·결재란

**순서**: K1 → K2 → K3 → K4 (독립적 — 개별 커밋). 총 ~9.5h.
**검증**: 각 항목 py_compile + 신규 핀 (~23종, 570 → ~593) + 골든/리플레이
회귀. UI 는 fail-open 수동 확인 1회.

| # | 항목 | 결재 |
|---|---|---|
| 0 | ✅ K0 RSSB 20% 유지 (2026-07-09 사령관 결재 — 본 문서로 박제) | 확정 |
| 1 | ✅ K1 집행 원장 (2026-07-09 구현) — analyzers/execution_ledger.py + collect_all 스테이지 + 대시보드 배너 + 05 집행률 표. 핀 10종 | 완료 |
| 2 | ✅ K2 상관 배선 (2026-07-09 구현) — health_check check_correlation_health + 2분기 연속 자동 등재. RSSY→stacking + RSST 제거 + **QLD/AVUV→equity_core**(주식 본대 — 고상관 정상, 같은 오탐 방지 원리로 구현 중 확장). 핀 9종 | 완료 |
| 3 | ✅ K3 인플레 분열 캡션 (2026-07-09 구현) — subgroup 태그 + decompose_inflation_axis + 4분면 카드 캡션 (축 v2 가중 회귀 핀 포함). 핀 7종 | 완료 |
| 4 | ✅ K4 평시 탄약 하한 캡션 (2026-07-09 구현) — exposure.ammo_floor_verdict + 대시보드/현금 섹션. 전시·기어 침묵 핀 포함 5종 | 완료 |

**구현 합계 (2026-07-09)**: 신규 핀 31종 (570 → 601). 전 항목 정보성 — 신규
격발 룰 0, 자동 매매 연결 ❌, fail-open. 임계표에 신규 상수 4종 등재
(EXECUTION_LEDGER/CORR_GROUP/INFLATION_SPLIT/AMMO_FLOOR).
