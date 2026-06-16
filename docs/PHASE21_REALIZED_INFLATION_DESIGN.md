# Phase 21 (설계) — 실현 인플레 축 보강 + 시계열 검증 정합 (v2026.06.15)

> 작성: 2026-06-15 / 성격: **실시간 물가 지표 조사 + 시계열 검증 감사 후 설계 박제** (구현 전).
> 발단: 사령관 — "Truflation 등 실시간 물가 지표 + 현재 지표 중 시계열 검증 대상 확인".
> 전제: 헌법 — 수집 → 정보성 → 백테 → 룰화. 4분면 점수 변경(룰 영향)은 백테 후.
> 무료 FRED 우선 (기존 파이프라인) — Truflation 유료 API 는 후순위.

---

## 0. 감사 결과 (코드 대조, 2026-06-15)

| 발견 | 판정 | 근거 |
|---|---|---|
| **인플레 축에 실현 소비자물가율 0%** | 🔴 구조적 공백 | 가중 1.00 전부 기대(T5YIE 0.25/T10YIE 0.20)·투입가격(PPIACO 0.20/WTI 0.15)·실질금리(DFII10 0.10)·임금(ATL 0.10). "지금 CPI 가 몇 %" 없음 |
| **PPIACO 레벨 오용** | 🔴 사실상 고장 | 절대 지수(240/260/280) — PPI 단조 증가 → 현재 292 → 임계가 영구히 "고인플레" 버킷 고착. 인플레율과 무관해짐. 주석 "Phase 9 YoY 변환 예정" 미이행 |
| **PCE 수집만, 점수 미반영** | 🟠 | PCEPI 레벨 수집(`config:59`) 하나 INDICATOR_SCORE_RULES 부재 |
| **CPI 미수집** | 🟠 | CPIAUCSL/근원CPI 없음 |
| WTI 레벨(60/80/100) | 🟡 | 1M 변화율(이미 WTI_1M 계산 중)이 인플레 충격 신호로 더 깨끗 |
| ICSA 4분면 raw 레벨 | 🟡 경미 | Layer 0 은 4주MA+52주최저(시계열) 정상, 4분면 점수만 레벨 |

**시계열 정상(변경 불요)**: T5YIE·T10YIE·DFII10(%), CFNAI·NY/Philly(0중심 표준화), INDPRO_YOY(Phase 18 완료), ATLANTA_WAGE(임금증가율).

---

## 1. 신규 지표 (무료 FRED — 검증된 시리즈 ID)

| keyword | FRED series | 성격 | 비고 |
|---|---|---|---|
| `CPI_HEADLINE` | `CPIAUCSL` | 헤드라인 CPI 지수 → **CPI_YOY 파생** | 실현 인플레 핵심 |
| `CPI_CORE` | `CPILFESL` | 근원 CPI 지수 → **CORE_CPI_YOY 파생** | 식품·에너지 제외 |
| `TRIM_CPI_YOY` | `TRMMEANCPIM159SFRBCLE` | Cleveland 16% 절사평균 CPI **YoY(이미 %)** | core PCE 보다 예측력↑(연준 연구). 파생 불요 |
| (기존) `PCE` | `PCEPI` | → **PCE_YOY 파생** | 이미 수집 중, 점수 편입만 |
| `WEI` | `WEI` | 주간 경제활동지수(%) | 성장 축 주간 실시간 (월간 서베이 보완) |
| `GDP_NOWCAST` | `STLENI` | 실질 GDP 나우캐스트(%) | 성장 축 실시간 |

- **Truflation / Cleveland 일별 나우캐스트**: 후순위(§6). 유료/별도 API — FRED 월간분으로 80% 커버.

---

## 2. 단계별 설계 (헌법 준수 — 정보성부터)

### 21-⓪ PPIACO 진단 + PPIACO_YOY 병행 (정보성 — 점수 무변경)
- PPIACO_YOY 파생 신설(collect_all 5-F, `yoy_series` 재사용). **현행 레벨 점수는 유지**.
- 대시보드 거시 카드에 PPIACO_YOY 병기 → "현행 레벨 vs YoY" 비교 가시화.
- 점수 전환은 21-④(백테 후). 4분면 좌표 영향 0.

### 21-① 실현 인플레 수집 4종 (정보성 — 룰 미연결)
- config FRED_INDICATORS: `CPI_HEADLINE`(CPIAUCSL, limit 14) `CPI_CORE`(CPILFESL, 14)
  `TRIM_CPI_YOY`(TRMMEANCPIM159SFRBCLE, 14).
- collect_all 5-F derived: `CPI_YOY` `CORE_CPI_YOY` `PCE_YOY` (`yoy_series` — INDPRO_YOY 패턴 동일).
- 대시보드 거시 종합에 "🔥 실현 인플레" 카드 행: CPI/근원CPI/절사평균/PCE YoY + 임계 색상
  (정상 2~3% / 주의 3~4% / 위험 ≥4% — 표준값, 룰 미연결 명시).

### 21-② 성장 실시간 2종 (정보성)
- config: `WEI`(WEI, limit 14) `GDP_NOWCAST`(STLENI, 14).
- 거시 카드 "🏭 동행지표" 옆 또는 신규 행. WEI <0 둔화 / STLENI 음수 침체 신호(룰 미연결).

### 21-③ 정보성 비교 패널 (검증 기간)
- 인플레 패널에 "현행 인플레 점수(레벨 기반) vs 실현 인플레 종합(CPI/PCE/Trim YoY 평균)"
  나란히. 괴리 ≥ 임계 시 "⚠️ 레벨 점수 왜곡 가능" 캡션 → PPIACO 고착 가시화.
- 이 단계가 21-④ 전환의 백테/판단 근거.

### 21-④ 인플레 축 재설계 (룰 변경 — 백테 + 사령관 결정 후, 설계만)
- **방향**(가중 정확치는 백테·사령관 영역): 기대 편중 완화 + 실현 편입.
  ```
  현행: T5YIE .25 / T10YIE .20 / PPIACO(레벨) .20 / WTI(레벨) .15 / DFII10 .10 / ATL .10
  제안: CPI_YOY .20 / PCE_YOY .10  (실현 신설)
        T5YIE .15 / T10YIE .10     (기대 축소)
        PPIACO_YOY .10 / WTI_1M .10 / DFII10 .05 / ATL .10
  ```
- ⚠️ 4분면 좌표·8-Phase 매핑 변동 → period_snapshot 과거 재계산 영향. 백테 필수.
- TRIM_CPI_YOY 는 CPI_YOY 교차검증용 정보성 유지(점수 중복 회피).

---

## 3. 인프라 재사용 (Phase 18 — 신규 모듈 0)

| 필요 | 기존 자산 |
|---|---|
| 관측 이력 fetch | `collectors.fred.fetch_observations` |
| YoY 파생 | `collectors.fred.yoy_series` (TRIM_CPI 는 이미 YoY 라 불요) |
| 월간 추세 | `analyzers.bubble_zscore._get_monthly_history` |
| 관측일 backfill | collect_all 5-F `cycle_history_rows` 패턴 |
| 임계 다년 검증 | fetch_observations(limit 大) — 거품 Z 5년 백필 전례 |

→ 각 지표 = config 1줄 + collect_all 5-F ~5줄 + 카드 1행 + 테스트. INDPRO_YOY 와 동형.

---

## 4. 신선도 시스템 정합 (이번 세션 산물과 충돌 방지)

신규 월간 derived(CPI_YOY/CORE_CPI_YOY/PCE_YOY/PPIACO_YOY)는 **backfill 왜곡 대상** →
반드시 `health_check._backfill_derived` skip 셋에 추가 (value-cadence 거짓양성 방지).
신규 FRED 원시(CPIAUCSL 등)는 FRED 신선도(20-④ 전 시리즈 자동)가 자동 커버.
WEI/STLENI 는 주간/주간성 → `_CAD_WEEKLY_KW` 또는 기본 처리 확인.

---

## 5. 구현 순서·리스크

| 순서 | 작업 | 룰 영향 | 리스크 | 상태 |
|---|---|---|---|---|
| 21-⓪ | PPIACO_YOY 병행 | 없음 | 0 | ✅ `d57423a` |
| 21-① | 실현 인플레 4종 수집·카드 | 없음 | 0 (정보성) | ✅ `d57423a` |
| 21-② | WEI/STLENI 수집·카드 | 없음 | 0 | ✅ `d57423a` |
| 21-③ | 비교 캡션(실현 종합 vs PPIACO 고착) | 없음 | 0 | ✅ `d57423a` |
| 21-④a | **그림자 점수 v2 + 백테 하니스** (정보성) | 없음 | 0 (생산 비침투) | ✅ |
| 21-④b | 인플레 축 **룰화**(4분면 편입) | **있음** | 4분면 변동 (역사 재계산) | ✅ 본 세션 (백테 r −0.12→+0.85, 사령관 승인) |

**구현 메모 (`d57423a`)**: 신규 derived 키 = PCE_YOY/PPIACO_YOY/CPI_YOY/CORE_CPI_YOY
(health_check _backfill_derived skip 등록 완료). 신규 FRED 원시 = CPIAUCSL/CPILFESL/
TRMMEANCPIM159SFRBCLE/WEI/STLENI (FRED 신선도 자동 커버, WEI/STLENI 주간 21일).
07 AI 컨텍스트 PPIACO 레벨 → PPI YoY 교체 + 실현 인플레/성장 실시간 노출.
첫 collect_all 1회 실행 후 카드값 채워짐 (관측 backfill 즉시 가용).

- 21-⓪~③ 은 무료 FRED + 기존 인프라 + 정보성 → 안전. 한 번에 진행 가능.
- 21-④ 만 룰 변경 → 21-③ 비교 데이터 축적 후 별도 결정.
- 각 단계 py_compile + pytest, 신선도 skip 등록, 시나리오 핀 무수정 통과.

## 6. 21-④a 구현 메모 (본 세션 — 정보성 + 백테, 룰화 미적용)

헌법 준수: **생산 4분면 점수(INDICATOR_SCORE_RULES)·period_snapshot·regime 무변경.**
시나리오 리플레이 핀(test_scenario_replay) 무수정 통과로 비침투 입증.

| 산출물 | 위치 | 성격 |
|---|---|---|
| 제안 축 스펙 `INFLATION_AXIS_V2` | `analyzers/period_analytics.py` (INDICATOR_SCORE_RULES 바로 아래) | 정보성/백테 전용 그림자 스펙. 사령관이 백테 후 가중·임계 조정하는 단일 출처 |
| 그림자 점수 `compute_inflation_score_v2()` | 동 파일 | 현행과 동일 정규화로 v2 점수 별도 산출 (DB 읽기 전용) |
| 백테 하니스 `backtest_inflation_axis.py` | 레포 루트 | 순수 core(pytest) + main()(FRED). false-high율 / 부호 불일치 / 실현 CPI 정합 |
| 대시보드 그림자 비교 | `pages/01_dashboard.py` 실현 인플레 패널 | "현행 vs 제안 v2" 점수 + 부호 상이 시 4분면 전환 후보 경고 (룰 미연결 명시) |
| 테스트 14종 | `tests/test_phase21_inflation_axis_v2.py` | 논제 입증 + drift-guard(생산 레벨 그대로 + OLD_SPEC 일치) + graceful |

**제안 v2 기본 가중(PHASE21 §2-④, 정규화 전 합 0.90):** CPI_YOY .20 / PCE_YOY .10 /
T5YIE .15 / T10YIE .10 / PPIACO_YOY .10 / WTI_1M .10(decimal) / DFII10 .05 / ATL .10.
임계는 실현 인플레 표준(CPI [2/3/4], PCE [2/2.5/3.5]) — 백테로 재검 대상.

## 7. 21-④b 룰화 메모 (본 세션 — 인플레 축 v2 생산 승격)

**백테 결과(사령관 PC, 940개월 1948~2026):** 현행(레벨) r=**−0.12** vs 제안 v2 r=**+0.85**
(실현 CPI_YoY 정합). 부호 불일치 45.6%. → 사령관 승인 → 룰화 착수.
false-high(1.4%)는 PPIACO 레벨이 ≥260 진입한 2021+ 에만 잡혀 희석된 좁은 지표였고,
**상관계수가 결정 근거**(레벨 점수는 1970~80 대인플레를 '저인플레'로 오판).

| 변경 | 위치 | 내용 |
|---|---|---|
| 생산 인플레 축 교체 | `INDICATOR_SCORE_RULES` (period_analytics) | PPIACO/WTI **레벨 제거** + CPI_YOY .20 / PCE_YOY .10 / PPIACO_YOY .10 / WTI_1M .05(decimal) 편입, T5YIE .25→.15 / T10YIE .20→.10 / DFII10 .10→.05. ATL(both) 불변 |
| 그림자 제거 | period_analytics | `INFLATION_AXIS_V2`·`compute_inflation_score_v2` 삭제(생산이 곧 v2) |
| 역사 재계산 | `backfill_period_snapshots(force=True)` + `rebuild_period_snapshots.py` | period_snapshot 4분면 전량 재산출 — **bubble_z 재주입 보존** |
| 백테 스펙 분리 | `backtest_inflation_axis.py` | OLD=레거시(레벨) 동결, NEW=생산 일치(드리프트 가드) |
| 대시보드 | 실현 인플레 패널 | 그림자 비교 제거, "축 반영 중(21-④b)" 캡션 |
| 테스트 | `test_phase21_inflation_axis_v2.py`(16종)+wiring | 고착 제거·실현 추종·생산=NEW·성장축 불변 |

**확정 가중(정규화 전 합 0.85):** CPI_YOY .20 / PCE_YOY .10 / T5YIE .15 / T10YIE .10 /
PPIACO_YOY .10 / WTI_1M .05 / DFII10 .05 / ATL .10. 임계 CPI [2/3/4]·PCE [2/2.5/3.5].

**사령관 PC 1회 실행 (룰화 반영):**
```
git pull → python -X utf8 backup_db.py
python -X utf8 rebuild_period_snapshots.py --dry   # 분면 전환 미리보기
python -X utf8 rebuild_period_snapshots.py         # 실제 재계산 (거품 보존)
```
라이브 4분면(대시보드)·향후 일별 스냅샷(collect_all)은 자동 v2. **재계산은 과거 history 뿐.**
시나리오 리플레이 핀 무영향(regime 인플레 점수 미소비) — 테스트로 확인.

### 결정란 (사령관 — 남은 항목)
- ✅ 21-④b 인플레 축 룰화 (완료 — 본 세션)
- ⬜ Truflation/Cleveland 일별 나우캐스트 도입 (유료/통합비용 vs FRED 월간 충분)
- ⬜ 가중·임계 미세조정 (운용 관찰 후 — 기본 확정값으로 가동 중)
