# Phase 20 (설계) — Scenario Replay + 동적 노출 + 데이터 계보·관찰 로그

> 작성: 2026-06-13 / 성격: **외부 조언 3차 검증 후 채택안 설계 박제**.
> **구현 완료 (2026-06-13)**: 20-① `92bafde`(시나리오 7종 **첫 실행 전부 통과**
> — 현 룰 상호작용 정합 확인) / ②⑤ `65a4e93` / ③④ `0ff963f` — 153 passed.
> **20-⓪ 사령관 확정 (2026-06-13)**: 경계 불안정(임계 ±1.5%p) 시 골든 시그널
> 차단 = 본대 가속 금지, Type 3 준용. 선발대(MDD 사다리)는 무영향. S8 핀 고정.
> 핵심 전환: "이제 적은 시장이 아니라 시스템 복잡도" (조언 진단 동의 — v2026.06.13
> 전수 점검 15건이 실증). 신규 격발 룰 0 — 전부 검증 체계·가시화·기록.
> 외부 조언 평가 전문: 2026-06-13 세션. 채택/기각 매핑은 §0.

---

## 0. 외부 조언 3차 채택/기각 매핑

| 조언 | 판정 | Phase 20 |
|---|---|---|
| 1순위 Scenario Replay Test | ✅ 채택 — 최우선 | 20-① |
| 4순위 스마트 적립 관찰 로그 | ✅ 채택 — 승격 (시간이 자산) | 20-② |
| 3순위 실현 β 동적화 | ✅ 채택 — 축소판 (SPY β + 방어자산 역할 이탈) | 20-③ |
| 2순위 관측/발표/수집일 스키마 분리 | ⚠️ 축소 채택 — FRED 전 시리즈 신선도 자동 점검 | 20-④ |
| 5순위 무효 룰 탐지 | ⚠️ 부분 — 분기 분류 가이드만 (자동 판정은 토글 백테 인프라 필요) | 20-⑤ |
| D. 경계 불안정 → 행동 감속 연결 | ⬜ 사령관 결정란 (19-⑤b와 동일 사안 — 외부 조언도 동의) | 20-⓪ 후보 |
| 6순위 실행 가능성 점수 | ❌ 기각 | — |
| 7순위 rules.yaml 단일 공급원 | ❌ 현 단계 기각 (장기 후보 기록) | — |
| E. 세금·환율 평시 감속 룰화 | ❌ 보류 — §2 본문 영역 + TLH 는 이미 세금 룰로 작동 중 | — |

**기각 사유 박제**:
- 실행 점수(A/B/C): Crisis 확률화와 동일 병 — 임의 가중 합성 등급. 구성 요소(게이트
  레벨/세금 4줄/환율 구간/액션 구분)가 이미 지시서에 개별 표시됨. 정보 추가 0.
- rules.yaml: config.py 가 이미 룰 상수 단일 공급원. "§2 본문 = 사령관 직접"은 의도된
  거버넌스. yaml 파생 체계 = 대규모 리팩토링 + 새 버그 표면 — "적은 복잡도" 진단과 모순.
- 스키마 3날짜 전면 분리: 월간·주간 FRED 는 18-②/④a 가 이미 관측일 행 backfill,
  일간 시리즈의 수집일≈관측일+1 은 설계 수용된 지연. 잔여 표면적은 "신선도 미점검
  FRED 시리즈"뿐 → 20-④가 1/10 비용으로 동일 효과.
- 조언의 사실 오류 정정: "세금 미반영" — §2-F 상시 TLH + §2-C#5 연말 TLH 가 이미
  세금 격발 룰 (FIFO). 표시 전용인 것은 컷로스·딥바이 맥락뿐 (조언 스스로 옳다고 한 부분).

---

## 20-① Scenario Replay E2E 슈트 (최우선)

> "수익률 백테"가 아니라 "룰이 의도대로 움직이는가". 전수 점검 15건의 제도화.
> 전례: test_regime_golden (calm 1종 E2E 핀) — 이를 위기 시나리오로 확장.

### 설계

**신규 `tests/test_scenario_replay.py`** — 시나리오 빌더 + 기대값 핀 테이블.

```python
def _build_scenario(db, *, vix_series, move_series, skew_series, hy, qqq_mdd,
                     spy_prices=None, iwm_series=None, qqq_spy_30d=None,
                     sahm=0.1, hysteresis=None, action_log=None,
                     regime_log_mdd=None, stale=None): ...
    # conftest DBHelper 재사용 — 시리즈/etf/기어/게이트 입력 일괄 시딩
```

| # | 시나리오 | 핵심 입력 (합성) | 기대 핀 (run_regime 출력) |
|---|---|---|---|
| S1 | 2020 COVID형 광범위 급락 | VIX 65↑ 3일 / MOVE 140↑ 3일 / QQQ MDD -28% / SPY·IWM -30% | priority 2 / Type1_Systemic / §4-3 active / 게이트 ok / 딥바이 BUY 지시 존재 |
| S2 | 2022 금리상승 약세 | MOVE 132 / HY 5.2 / TLT 1M -8% / QQQ -22%, SPY -19%, IWM -18% / 60일선 붕괴 | priority 1 / Type1 / SEMI 신호3 발동 / MOVE 밴드 trigger / 컷로스 1차 SELL QLD |
| S3 | TechSolo | QQQ -16% / SPY -5% / IWM -6% / QQQ-SPY 30d -5% | Type2_TechSolo / 라벨에 "GLD·TLT 우선 매도 + QQQ 가속" |
| S4 | Mixed (가장 위험) | QQQ -12% / SPY -7% / IWM -8% / 30d -1% | Type3_Mixed / 매수 보류 라벨 / 골든 시그널 0 |
| S5 | stale 데이터 | S1 입력 + VIX 최신 행 5영업일 전 | data_quality blocked / **지시는 생성 유지** + 라벨 / 요약용 게이트 메시지 |
| S6 | 기어 잔존 (구사이클) | 평시 + 60일 전 regime_log 위기 + action_log main_qld + 반격 조건 | gear standby (시효) — test_gear_cycle 의 E2E 승격판 |
| S7 | 경계 불안정 | SPY MDD -9.3% / QQQ -12% / 30d -1% | Type3 + boundary_alert True + detail 에 SPY |

- 핀 원칙 (골든과 동일): **현재 동작을 고정** — 이후 어떤 리팩토링도 이 7종을 그대로
  통과해야 함. 기대값이 "방법론과 다름"이 발견되면 핀 수정이 아니라 버그 티켓.
- 시딩 주의 (이번 세션 교훈 반영): 영업일 시딩(`_dates_desc`) / set_qqq_mdd 로 yfinance
  차단 / §4-3·SKEW 는 3일 안착 시리즈 / IWM 은 market_indicators 경로(90d86a3 폴백 검증 겸용).
- 확장 여지: 실데이터 리플레이(yfinance 2020/2022 구간)는 `live_api` 마커로 2차 —
  hermetic 7종이 우선.

### 검증
- 신규 ~7 테스트 + 빌더. 기존 141개와 합산 150± 목표. 각 시나리오는 출력 dict 의
  **여러 키를 동시에** 검증 (룰 충돌 정합이 목적이므로 단일 키 검증 금지).

---

## 20-② 스마트 적립 관찰 로그

> 2027-04 모드 전환 판단의 증거를 **오늘부터** 축적. 현재 미리보기는 계산 후 휘발.

- **신규 테이블** `smart_split_log` (database.init_new_tables 멱등 추가):
  ```sql
  CREATE TABLE IF NOT EXISTS smart_split_log (
      date TEXT UNIQUE,          -- 일별 1행 UPSERT
      base_rank1 TEXT, base_rank2 TEXT,        -- 현행 70/30
      smart_rank1 TEXT, smart_w1 REAL,
      smart_rank2 TEXT, smart_w2 REAL,
      corr_r1_r2 REAL, differs INTEGER, note TEXT
  );
  ```
- 기록 시점: `run_regime(save=True)` 저장 블록 — smart_split_preview available 시
  UPSERT (save=False 읽기 경로는 쓰기 없음 — Phase 14-⑤ 유지).
- 노출: 분기 period_document 에 1줄 통계 — "관찰 N일 / 2위 상이 X% / 평균 w1 Y%"
  (`compute_rule_activation_stats` 패턴). 대시보드 추가 카드 없음 (복잡도 통제).
- 2027-04 비교 대상 4종(현행/역가중/상관페널티/통합)은 이 로그 + portfolio_etf 가격으로
  사후 재구성 가능 — 별도 저장 불필요.

---

## 20-③ 실현 노출 동적화 (조언 C 축소판)

> "설계상 방어자산"과 "최근 실제 방어자산"의 구분. 신규 수집 0 — 기존 데이터 재활용.

1. **함대 실현 β (63d)**: `exposure.realized_beta_63d()` —
   `performance.load_fleet_returns` × `load_benchmark_returns("SPY")` 공통일 정렬 →
   β = cov/var. Phase 15 게이팅(63일) 재사용 — **~8월부터 표시**, 그 전 "축적 중".
   expander 에 "실현 β(63d)" + 설계 β와 차이 ≥0.3 시 "⚠️ 설계와 괴리" 캡션.
2. **방어자산 역할 이탈 (즉시 가능)**: portfolio_etf.corr_63d (vs SPY — 이미 수집 중)
   재활용 — KMLM/CTA/EDV 의 corr_63d > +0.6 이면 expander 에
   "⚠️ {티커} 역할 이탈 — 최근 63d SPY 상관 +0.xx (설계: 비상관 방어)" 캡션.
   현재 실측: KMLM +0.60 / CTA +0.22 / EDV -0.49 → KMLM 이 경계선 (첫날부터 유용).
- TLT/GLD/DXY 다중 β는 기각 (과투자) — 필요해지면 후속.

---

## 20-④ FRED 관측 신선도 전 시리즈 자동 점검 (조언 B 실속판)

- health_check `_FRED_FRESHNESS_TARGETS` 정적 4종 → **config.FRED_INDICATORS 전체
  자동 순회** (~30 시리즈, 수동 실행이라 API 부담 무관).
- 허용 경과일: 기본 75일(월간) + 오버라이드 dict —
  주간(ICSA/NFCI_LEVERAGE/CCSA): 21 / 일간(HY/IG/T10Y2Y/T10YIE/T5YIE/DFII10/STLFSI4/TEDRATE): 12 /
  분기(GDP/NCBEILQ027S): 150 / Indeed(IHLIDXUS): 30.
- 산출: USSLIND 형 사고(발표 중단이 수집 성공으로 위장)의 잔여 표면적 전체 소거.
  WARN 시 "성장/인플레 점수 입력 여부"도 같이 표기 (INDICATOR_SCORE_RULES 대조).

---

## 20-⑤ 분기 룰 분류 가이드 (조언 5순위 부분)

- 분기 period_document 의 룰 발동 통계표 아래 고정 가이드 부착:
  ```
  분류 가이드 (사령관 분기 리뷰용):
    자주 발동 + 유효       → 유지
    자주 발동 + 무효(휩소) → 임계값 수정 검토
    미발동 + 생존 보험     → 유지 (§4-3, 컷로스 2차, SEMI 등)
    미발동 + 의미 불명     → 제거 후보
    충돌 잦음              → 우선순위 재정의
  ```
- "성과 기여" 자동 판정은 룰별 토글 백테 인프라 필요 — 기각 유지 (§0).

---

## 구현 순서·영향 반경

| 순서 | 작업 | 파일 | 룰 영향 |
|---|---|---|---|
| 20-① | 시나리오 7종 E2E | tests/test_scenario_replay.py | 없음 (검증 전용) |
| 20-② | 관찰 로그 | database 마이그 + regime save 블록 + snapshot_engine 1줄 | 없음 (기록) |
| 20-③ | 실현 β + 역할 이탈 | exposure.py + expander 캡션 | 없음 (표시) |
| 20-④ | 신선도 자동화 | health_check.py | 없음 (점검) |
| 20-⑤ | 분류 가이드 | snapshot_engine 캡션 | 없음 (문서) |

- 각 단계 독립 커밋 / py_compile + pytest 전체 통과. 기존 골든·시나리오 핀 무수정.
- **헌법 체크**: 신규 격발 룰 0 / 신규 수집 0 (20-④는 점검만) / AI 트리거 승격 없음.
- **결정란 (사령관)**:
  ✅ 20-⓪ — Crisis 경계 불안정 시 "본대 가속 금지 (Type 3 준용)" 룰화
     **확정·구현 완료 (2026-06-13, `ef0d63a`)** — `_judge_golden_signal(boundary_alert)`
     가 임계 ±1.5%p 근접 시 골든 시그널(본대 가속) 차단. 선발대 무영향. S8 핀 고정.
     (19-⑤b 동일 사안, 외부 조언 3차도 동의. 보수 방향 — 확정 시 S7 핀에 반영)
  ⬜ rules.yaml — 장기 후보로만 기록 (현 단계 기각)
