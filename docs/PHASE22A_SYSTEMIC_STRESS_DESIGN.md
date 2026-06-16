# Phase 22-A (설계) — STLFSI4 금융스트레스 → Crisis Type 1 시스템 리스크 확증

> 작성: 2026-06-16 / 성격: 수집-전용 지표(STLFSI4) 활용 설계. 헌법: 수집 →
> **정보성** → 백테 → 룰화. 본 문서는 정보성 착수 + 백테/룰화 설계까지.
> 발단: 사령관 — "미활용 중 최고가치(22-A) 설계 시작".

---

## 0. 현황과 갭

### 현재 Crisis Type Classifier (`regime._classify_crisis_type`, §2-D)
QQQ MDD ≤ -10% 격발 후 **가격(MDD)만으로** 3분류:
| Type | 판정 | 행동 |
|---|---|---|
| **1 Systemic** | SPY MDD < -10% **AND** IWM MDD < -10% | 정상 격발(딥바이) |
| **2 TechSolo** | QQQ<-15% + SPY>-10% + QQQ/SPY 30d<-3% | GLD·TLT 우선매도 + QQQ 가속 |
| **3 Mixed** | 위 둘 다 미충족 | 매수 보류 + SGOV 100% |

### 갭 (🔴 구조적)
- **"Systemic"을 가격으로만 판정.** 그러나 'systemic = 금융 시스템(신용·유동성·
  자금조달) 스트레스'는 가격 MDD 와 별개 축이다.
  - 가격은 깊은데 시스템 멀쩡 = **밸류에이션 조정**(2022형) — 진성 시스템위기 아님.
  - 시스템 스트레스가 가격 폭락 **선행**(2008 신용경색이 주가 하락 선도) 가능.
- **STLFSI4 는 시스템 리스크 직접 측정**(18개 시장변수 합성: 금리·스프레드·변동성)
  인데 **수집만 되고 Crisis Type 에 미연결**. BUFFER 패널 정보성으로만 표시.
- 즉 Type 1 판정에 **독립 확증축이 빠져 있음** → 22-A 가 메움.

---

## 1. STLFSI4 성격·임계 (고정 유지 — 적응형 ❌)

- **표준화 지수**: 0 = 정상 금융환경, 단위 = 표준편차(σ). 양수=스트레스↑.
- **물리적 절대 의미** → `analyze_thresholds._KEEP_FIXED` 등재됨. 분위수 적응형으로
  normalize 하면 위기 수준이 '새 정상'이 돼 경보가 꺼짐(개구리 삶기) → **고정 유지.**
- 역사 수준(참고, 백테로 확정): GFC 2008 ≈ +5~6σ / COVID 2020 ≈ +5σ /
  Euro 2011 ≈ +1.5σ / 2018Q4·2022 ≈ +1σ / SVB 2023 ≈ +0.5~1σ. **현재 -0.87**(평온).
- 확증 임계 후보: **+1.0σ(주: 분명한 스트레스) / +0.5σ(민감)** — 백테로 calibrate.
  (BUFFER 패널 기존 임계 경계 1.0/위험 2.0 과 정합.)

---

## 2. 단계별 설계 (헌법 — 정보성부터)

### 22-A-① 정보성 (무위험 — 즉시 착수 가능, 룰 미연결)
**가격 Crisis Type 에 '시스템 스트레스 확증' 보조축을 표시만 한다. 분류·행동 무변경.**

신규 헬퍼 `_systemic_stress(crisis_type, stlfsi4)` → dict:
| 상황 | 표시 | 의미 |
|---|---|---|
| Type 1 격발 + STLFSI4 ≥ +1.0 | ✅ **금융스트레스 확증** | 진성 시스템 위기(고확신) |
| Type 1 격발 + STLFSI4 < +0.5 | ⚠️ **확증 부재** | 가격은 시스템급이나 스트레스 낮음 → 밸류 조정 의심 |
| 미격발(가격 평온) + STLFSI4 ≥ +1.0 | 🟡 **선행 경보** | 가격 전 시스템 스트레스 상승 — Layer 0 보조 후보 |
| 그 외 | 🟢 시스템 평온 | — |

- 통합점: `_classify_crisis_type` 반환 dict 에 `"systemic_stress"` 키 추가
  (STLFSI4 = `_get("STLFSI4")`). 분류 로직(type) 자체는 **한 글자도 안 바꿈**.
- 대시보드 Crisis Type 패널에 한 줄: "시스템 스트레스: STLFSI4 X.XX — {라벨}".
- regime_log 저장/시나리오 핀 무영향(보조 표시 필드).

### 22-A-② 백테 (룰화 전 필수)
신규 `backtest_systemic_stress.py` (backtest_* 패턴, 순수 core + main):
- STLFSI4 관측 이력(FRED, fetch_observations) + SPY/IWM/QQQ MDD 이력(yfinance).
- 각 날짜: 가격 Crisis Type 재현 + STLFSI4. 집계:
  1. **확증율**: 가격 Type 1 격발 구간에서 STLFSI4 ≥ 임계였던 비율 (2008/2020 표본).
  2. **선행 분석**: STLFSI4 ≥ 임계인데 가격 Type 1 미격발 → 선행 신호였나
     vs 오격발(2011/2018/2023 SVB)? 선행 리드타임 분포.
  3. **임계 calibrate**: +0.5 / +1.0 / +1.5 별 확증율·오격발율 표.
- 출력으로 사령관이 확증 임계 확정 + 룰 연결 여부 판단.

### 22-A-③ 룰화 (백테 + 사령관 결정 후 — 설계만)
옵션(택1 또는 조합, 백테 후 확정):
- **(a) Type 1 확신 가중**: Type 1 + STLFSI4 확증 → 딥바이 정상 / Type 1 + 확증부재
  → 가속 보류(Type 3 준용 경계). ⚠️ 분류 하드룰 변경이라 신중.
- **(b) Layer 0 보조 격발**: STLFSI4 ≥ 임계 → Annex D Layer 0 조기경보 1점 추가
  (매수 감속만, 자산 매도 ❌). 가장 보수적·안전.
- (a)는 매매 행동 직접 변경, (b)는 감속만 → **(b) 선권고**.

---

## 3. 인프라 재사용 (신규 모듈 최소)
| 필요 | 기존 자산 |
|---|---|
| STLFSI4 현재값 | `regime._get("STLFSI4")` (이미 수집·BUFFER) |
| STLFSI4 이력(백테) | `collectors.fred.fetch_observations("STLFSI4", limit 大)` |
| MDD 이력(백테) | yfinance + `_calc_mdd_52w` 패턴(backtest_inflation 류) |
| 다년 백필(선택) | `backfill_indicator_history.py` 에 STLFSI4 추가 가능 |
| 표류 점검 | STLFSI4 는 _KEEP_FIXED — health_check 표류 자동 스킵(정합) |

→ 22-A-① = 헬퍼 1개 + 대시보드 1줄 + 테스트. 격발 룰 변경 0.

## 4. 헌법·리스크
- ① 정보성은 분류·행동·regime_log·시나리오 핀 **무변경** → 무위험.
- 룰화(③)는 백테 + 사령관 결정 후. STLFSI4 임계는 **고정**(표준화 지수라 정당).
- 신규 격발 룰 즉시 추가 ❌.

## 7. 22-A-① 구현 메모 (완료 — 정보성, 룰 미연결)

- `config.SYSTEMIC_STRESS_THRESHOLDS` = {confirm 1.0, low 0.5} (고정 — 표준화 지수).
- `regime._systemic_stress(crisis_type, stlfsi4)` → {value, state, label}.
  state: confirmed/partial/unconfirmed/lead_warning/elevated/calm/unknown.
- `_classify_crisis_type` 양쪽 return 에 `"systemic_stress"` 키 부착(STLFSI4=_get).
  **분류(type)·행동·regime_log·시나리오 핀 무변경** — 테스트로 입증(239 passed,
  scenario S1~S8 무수정 통과).
- 대시보드 Crisis Type 패널에 한 줄(확증/선행경보 시 warning, 평온 시 caption).
- 테스트 `test_systemic_stress` 10종(전 state + 분류기 부착).
- 다음: ② 백테(backtest_systemic_stress.py) — 확증율/선행분석/임계 calibrate.

### 결정란 (사령관)
- ✅ 22-A-① 정보성 착수 (완료 — 본 세션)
- ⬜ ② 백테 착수 여부 (확증 임계 +1.0 vs +0.5 calibrate)
- ⬜ ③ 룰화 방식 (b)Layer0 보조 격발(선권고) vs (a)Type1 확신가중 (백테 후)
