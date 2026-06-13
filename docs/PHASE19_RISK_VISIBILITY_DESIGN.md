# Phase 19 (설계) — 데이터 신뢰도 게이트 + 실질 위험노출 가시화

> 작성: 2026-06-12 / 성격: **외부 조언 2차(취약점 B~G) 검증 후 채택안 설계 박제**.
> **구현 완료 (2026-06-12)**: 19-① `7dd5ff4` / ② `ebb5ad1` / ③ `b94f27b` /
> ④ `72ae609` / ⑤ `beed173` — pytest 131 passed. 결정란 2개는 기본값 적용
> (⑤b 캡션만 / EXPOSURE_FACTORS 설계 수치) — 사령관 조정 가능.
> 원칙: "추가가 아니라 압축·검증·위험노출 가시화" (조언 §4와 합의) — 신규 격발 룰 0,
> 전부 ①안전장치 ②가시화 ③정보성. 격발/매도/비중 룰 무변경.
> 외부 조언 평가 전문은 2026-06-12 세션 기록 참조. 채택/기각 매핑은 §0.

---

## 0. 외부 조언(취약점 B~G + 5순위) 채택/기각 매핑

| 조언 | 판정 | Phase 19 |
|---|---|---|
| F. 데이터 신뢰도 게이트 | ✅ 채택 (최우선 승격) | 19-① |
| B. 실질 위험노출 대시보드 | ✅ 1단계만 채택 (팩터 기반) | 19-② |
| 4순위. 지시서 세금·환율 표시 | ✅ 채택 | 19-③ |
| C/1순위. Phase 16 즉시 구현 | ⚠️ 수정 채택 — **정보성 미리보기만** | 19-④ |
| D. MDD 52주 착시 | ⚠️ 보조 지표만 (룰 변경은 백테 후) | 19-⑤a |
| E/5순위. Crisis Type 확률화 | ❌ 확률 출력 기각 → **경계 불안정 캡션**으로 대체 | 19-⑤b |
| G. 환율 집행 속도 조절 | ⚠️ §5 상태 카드만 (승격은 사령관 §5 영역) | 19-⑤c |
| 2순위. 룰 감사 | ⚠️ 발동 통계만 ("제거 시 성과"는 룰별 백테 인프라 부재) | 19-⑤d |
| B 스트레스 MDD (2000/2008) | ❌ 보류 — QLD(2006)/RSSB(2022) 상장 전, 전부 프록시 가정 | — |
| 추가하면 안 되는 것 (조언 §4) | ✅ 전면 동의 — Phase 18-④ 기각과 일치 | — |

**기각 사유 박제**: Crisis Type 확률 출력("Type2 65%/Type3 30%")은 백테 0회인 임의
가중치를 확률로 포장하는 가짜 정밀성. 현행 하드 룰은 20년 백테 검증(Mixed 6회 100%
실패 등) — 검증 안 된 부드러운 룰 < 검증된 딱딱한 룰.

---

## 19-① 데이터 신뢰도 게이트 (조언 F — 최우선)

> "신호가 발동했다"보다 먼저 "이 신호를 믿어도 되는가". 룰 무변경 안전장치.

### 설계

**신규 `_assess_data_quality()` (analyzers/regime.py)** — run_regime 초입에서 호출,
결과를 result dict `data_quality` 키로 포함 (regime_log 저장 X — 표시용).

```python
# config.py
DATA_QUALITY = {
    # CRITICAL — 가격·변동성 (격발 룰의 직접 입력). 초과 시 'blocked'
    "critical": {                      # keyword: 최대 허용 영업일 경과
        "VIX": 2, "MOVE": 2,           # market_indicators 수집행 기준
        "QQQ_PRICE": 2,                # portfolio_etf QQQ 최신 행 기준
    },
    # CORE — 룰 입력 보조. 1개 stale → 'degraded' / 2개+ → 'hold_new_buys'
    "core": {
        "SKEW": 3, "HY_SPREAD": 4, "PC_EQUITY": 4,
        "SAHM_RULE": 40, "ICSA": 12,   # 월간/주간 발표 주기 + 유예
    },
}
```

- 경과일 = **영업일 기준** (latest row date → today, 주말 제외 — v2026.06.12 정합
  수정과 동일 규칙). 미국 휴장 고려해 CRITICAL 2영업일 (KST 1일 지연 정상 흡수).
- 레벨: `ok` → `degraded`(core 1개) → `hold_new_buys`(core 2개+) → `blocked`(critical 1개+).

### 행동 통합 (자동 차단이 아니라 **수동 확인 강제**)

- `blocked`: 매매 지시서 **최상단 빨간 배너** "🚫 가격 데이터 {n}영업일 경과 —
  아래 지시는 stale 데이터 기반. 집행 전 수동 확인 필수" + 현황 요약 카드
  🎯다음행동을 게이트 메시지로 교체. **지시 자체는 생성·표시 유지.**
  - 근거: 자동 생성 금지 시 컷로스 SELL까지 침묵 — stale 국면에서 더 위험.
    §5 "최종 결정은 캡틴"과 정합. (조언의 '생성 금지'를 의도 보존·방식 수정)
- `hold_new_buys`: 지시서 상단 🟠 배너 "신규 매수 보류 권고 (stale: {목록})".
- `degraded`: 🟡 캡션 1줄.
- DB 충돌 감지는 보류 — busy_timeout(Phase 14-⑦) + backup_db 가 현행 방어.
  G드라이브 mtime 역행 감지는 후속 검토 항목으로만 기록.

### 검증
- temp_db 시딩 테스트: fresh→ok / VIX 3영업일 전→blocked / SAHM 50일→degraded /
  SAHM+ICSA stale→hold_new_buys. 기존 골든 무수정 통과 (action_items 불변).

---

## 19-② 실질 위험노출 카드 (조언 B — 1단계)

> "QLD 20%니까 괜찮다"가 아니라 "실질 주식 β가 지금 몇인가". 모델 가정 명시 필수.

### 설계

**신규 `analyzers/exposure.py`** — portfolio_daily_state 최신 비중 × config 팩터.

```python
# config.py — 자산별 노출 팩터 (⚠️ 모델 가정 — ETF 구조 기반 정적 추정치)
EXPOSURE_FACTORS = {
    #          주식β   gross  듀레이션(yr)  금    추세   현금
    "QLD":  {"beta": 2.0, "gross": 2.0, "dur": 0,  "gold": 0, "trend": 0, "cash": 0},
    "RSSB": {"beta": 1.0, "gross": 2.0, "dur": 6,  "gold": 0, "trend": 0, "cash": 0},
    "RSSY": {"beta": 1.0, "gross": 2.0, "dur": 0,  "gold": 0, "trend": 0, "cash": 0},
    "GDE":  {"beta": 0.9, "gross": 1.8, "dur": 0,  "gold": 0.9, "trend": 0, "cash": 0},
    "EDV":  {"beta": 0.0, "gross": 1.0, "dur": 24, "gold": 0, "trend": 0, "cash": 0},
    "KMLM": {"beta": 0.0, "gross": 1.0, "dur": 0,  "gold": 0, "trend": 1.0, "cash": 0},
    "CTA":  {"beta": 0.0, "gross": 1.0, "dur": 0,  "gold": 0, "trend": 1.0, "cash": 0},
    "AVUV": {"beta": 1.1, "gross": 1.0, "dur": 0,  "gold": 0, "trend": 0, "cash": 0},
    "SGOV": {"beta": 0.0, "gross": 1.0, "dur": 0.1,"gold": 0, "trend": 0, "cash": 1.0},
    "_DEFAULT": {"beta": 1.0, "gross": 1.0, ...},   # 미등록 위성 = 주식 1.0 (보수적)
}
```

- `compute_exposure()` → {"equity_beta": Σwᵢβᵢ, "gross": Σwᵢgᵢ,
  "duration_yr": Σwᵢdᵢ, "gold_pct", "trend_pct", "cash_pct", "asof": date}.
  티커 비의존: 미등록 티커는 `_DEFAULT` (위성 개별주 β1.0 보수 가정 — 캡션 명시).
- **예상 변동성**: performance.load_fleet_returns 63d 연율 변동성 — Phase 15
  게이팅(`MIN_DAYS["volatility"]=63`) 재사용, 미충족 시 "데이터 부족(~8월)".
- 스트레스 MDD: **이번 단계 제외** (§0 기각 사유).

### UI
- 현황 요약 카드에 1줄 추가: `실질 주식β 1.07 · 총노출 1.46x · 듀레이션 2.8yr · 탄약 9%`
- 상세 6카드는 그룹 2(행동&격발) 아래 expander **"⚖️ 실질 위험노출 (모델 가정)"**
  [접힘] — Phase 17 접기 원칙 유지. 캡션: "정적 팩터 추정 — 격발 룰 미연결".

### 검증
- 순수 함수 테스트: 합성 비중 → β/gross/dur 합산, 미등록 티커 _DEFAULT 폴백,
  QLD 40% 시 β≥1.3 시나리오.

---

## 19-③ 매매 지시서 세금·환율 컨텍스트 (조언 4순위)

> "전략상 맞지만 세후로도 맞는가". 표시만 — 지시 내용 무변경.

### 설계 (01_dashboard 표시 계층 — regime 무변경)

매매 지시서 헤더 바로 아래 캡션 박스 4줄:
```
💰 올해 실현 양도차익: $X,XXX (₩Y,YYY,YYY / 공제 250만 잔여 ₩Z)   ← _calc_realized_gains(year) 재사용
🧾 SELL 지시 예상 실현손익: QLD +$XXX (전량 기준 — 부분 매도 시 비례)  ← portfolio_daily_state pnl_usd × 매도비중
💱 USD/KRW: 1,520 (z +1.70 → §5 분할 환전 구간)                      ← USDKRW_ZSCORE + §5 구간 매핑
⚠️ 12월 매도는 연말 TLH 패널(§2-C #5)과 교차 확인
```
- §5 구간 매핑: |z|<1 정상 / 1~1.5 주의 / 1.5~2 분할 환전 / ≥2 환전 보류·기존 달러 우선
  (방법론 §5 의사결정 보조 그대로 — 집행 룰 아님, 라벨만).
- SELL 항목별 캡션: `예상 실현손익 ≈ pnl_pct × 매도 금액` (환산 KRW 병기).
- 세율 22%/공제 250만원은 config `TAX_KR` 상수 재사용 (기존 TLH 상수 확인 후 통합).

### 검증
- 표시 계층이라 자동 테스트 최소 — `_calc_realized_gains` 기존 테스트 유지,
  §5 구간 매핑 함수만 단위 테스트.

---

## 19-④ 스마트 적립 미리보기 (조언 C/1순위 — 수정 채택)

> Phase 16 설계(§33 A+B)를 구현하되 **mode="momentum" 현행 고정 + 정보성 미리보기**.
> 252일 데이터 축적(≈2027-04) 후 실측 괴리 보고 전환 결정 — 룰 전환은 별도 Phase.

### 설계

```python
# config.py
SMART_ACCUMULATION = {
    "mode": "momentum",      # 현행 고정 (전환은 백테 후 사령관 결정)
    "vol_window": 63, "corr_window": 60, "lambda_corr": 1.0,
    "min_days": 60,          # 미만 시 미리보기 미표시
}
```

**신규 `_compute_smart_split_preview(holdings)` (regime.py)** — §33 설계 그대로:
1. 후보 = 기존 `_compute_accumulation_split` 와 동일 (코어 8, Max 도달 제외)
2. 1위 = 모멘텀 1위 (현행 동일)
3. 2위 = `adjusted = ret_1m − λ × max(0, corr(1위, 후보, 60d)) × ret_1m_scale`
   — corr 은 portfolio_etf 일별 가격 → 수익률 (자산 간, SPY 기준 corr_63d 재사용 불가)
4. 비율 = 1/vol_63d 역가중 정규화 (70/30 고정 대신)
5. 반환에 현행 70/30 과의 **괴리** 포함

### UI
💰 적립 지시서 카드 아래 1줄:
`🧪 스마트 미리보기(정보성·미적용): 1위 QLD 43% / 2위 EDV 57% — 현행과 2위 상이 (RSSB→EDV, corr 0.98 회피)`
데이터 < 60일 → `🧪 미리보기: 가격 이력 부족 (52/60일)`.

### 검증
- 합성 가격 시계열: 고변동 1위 → 역가중으로 비중 축소 / corr 0.95 후보 → 2위 탈락.
- **골든 동치 테스트**: 기존 `_compute_accumulation_split` 출력 무변경 확인.

---

## 19-⑤ 정보성 묶음 (저비용 4건)

| | 설계 | 룰 영향 |
|---|---|---|
| **a. 3년 고점 MDD** (조언 D) | collect_all: `fetch_history("QQQ", "3y")` → `QQQ_MDD_3Y` market_indicators 저장. 격발 현황판 캡션 "52주 -8.3% / 3년 고점 -12.1%" + 두 값 괴리 ≥5%p 시 "⚠️ 52주 기준점 하락 착시 주의" | 없음 (격발은 52주 유지 — 변경은 백테 후) |
| **b. Crisis Type 경계 불안정** (조언 E 대체) | `_classify_crisis_type` 반환에 `boundary_alert` 추가: 각 임계(MDD -10/-15%, 30d -3%)와 거리 ≤1.5%p 면 True + 항목 명시. 대시보드 Crisis 카드에 "⚠️ 분류 불안정 — SPY MDD -9.8% (Type1 경계 0.2%p)" 캡션 | 없음 (분류·행동 무변경. "불안정 시 본대 가속 금지" 룰화는 결정란 ⬜) |
| **c. §5 환율 상태 카드** (조언 G) | 19-③ 의 §5 구간 매핑 재사용 — 거시 종합 카드의 원/달러 sub 를 "§5: 분할 환전 구간" 라벨로 보강 | 없음 (§5 자체가 의사결정 보조) |
| **d. 룰 발동 통계** (조언 2순위 부분) | `snapshot_engine.compute_rule_activation_stats(quarter)` — hysteresis_state ACTIVE 일수 + 전환 횟수 / regime_log 격발 컬럼 합계 → 분기 period_document 표 1개 추가. "제거 시 성과 변화"는 인프라 부재로 제외 | 없음 |

---

## 구현 순서·검증·커밋

| 순서 | 작업 | 파일 | 신규 테스트 |
|---|---|---|---|
| 19-① | 신뢰도 게이트 | config + regime + 01_dashboard 배너 | 레벨 전이 4 + 골든 무수정 |
| 19-② | 실질 노출 | config 팩터 + analyzers/exposure.py + 카드 | 합산/폴백 3~4 |
| 19-③ | 세금·환율 표시 | 01_dashboard (+ §5 매핑 헬퍼) | 매핑 1~2 |
| 19-④ | 스마트 미리보기 | config + regime preview + 카드 | 역가중/상관/골든 동치 3~4 |
| 19-⑤ | 정보성 4건 | collect_all/regime/snapshot_engine/카드 | a·b·d 각 1~2 |

- 각 단계 독립 커밋, py_compile + `pytest -m "not live_api"` 전체 통과 후 다음 단계.
- **헌법 체크**: 격발/매도/비중 룰 변경 0. 19-①만 표시 우선순위에 개입(보수 방향 —
  수동 확인 강제). AI 트리거 승격 없음. 지표 신규 수집 1건(QQQ_MDD_3Y, 파생).
- 결정란 (사령관): ✅ 19-⑤b "분류 불안정 시 본대 가속 금지" 룰화 — **확정·구현
    완료 (2026-06-13, `ef0d63a` = Phase 20-⓪).** 캡션 표시를 넘어 골든 시그널 차단 룰화.
  ⬜ EXPOSURE_FACTORS 추정치 승인 (특히 AVUV β1.1 / RSSB 듀레이션 6yr) — 기본값 운용 중
