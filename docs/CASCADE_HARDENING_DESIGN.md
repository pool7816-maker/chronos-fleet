# Cascade 내성 강화 설계서 (구현 보류 — 검토/박제용)

> **구현 완료 (2026-06-22) — 전체 411 passed.** N1~N5 전 단계 구현·검증 완료.
> 커밋: N1 `246ff58` · N2 `fe6ea4b` · N3 `d181fed` · N4 `6889b4b` · N5(적대적 통합).
> 신규 테스트: test_cascade_n1_finite(7)·n2_finite(5)·n3_failclosed(4)·n4_collect(6)·n5_adversarial(5).
> 신규 모듈: numeric_utils.py(중립 leaf). 정상 입력 동작 불변(골든 마스터 회귀 0).


> 단일 데이터 1개가 어긋났을 때 전체 판정·집계가 통째로 무너지던(=세금 over_sell 케이스와
> 동형) cascade를 막는다. **핵심 계약**: "NaN을 None으로 바꾸는 것"이 목적이 아니라,
> **"그 None 때문에 어떤 행동까지 중단할 것인가"를 계약으로 박는 것**이 목적이다.
> sanitize는 fail-**open**(오류를 숨기고 불완전 판정을 정상처럼 제공)으로 끝나면 안 되고,
> action에 영향 주는 경로는 fail-**closed**(불완전하면 그 행동을 멈추고 가시화)여야 한다.

## 0. 등급 체계 — 결측/오염의 영향도별 계약

모든 sanitize 지점은 아래 3등급 중 하나의 **행동 계약**에 묶인다. "조용히 버리기"는 금지 —
버린 사실은 반드시 `invalid_numeric_inputs`로 data quality + run log에 남긴다.

| 등급 | 정의 | 행동 계약 |
|---|---|---|
| **informational** | 표시/회고 전용. 매매·권위 저장과 무관 | 해당 패널만 `degraded`. 집계·문서는 계속. 값은 None/NULL 강등 + 기록 |
| **action_affecting** | `action_items`(BUY/SELL) 또는 히스테리시스 입력 | 보수적 스키마형 기본값으로 강등 → **위험 회피 방향**(매수 보류/안전). `actions_usable=False`. `save=True`면 **권위 regime 저장 실패**. collect는 **exit 1** |
| **authoritative_input** | 좌표·총평가 등 누적 문서의 1차 피드 | 발행 **차단**(쓰지 않음, 기존 정상값 보존). 오염 day/row를 `excluded_days`/`invalid_rows`로 노출 → 문서가 "완전한 데이터"로 위장 못 함 |

선례(이미 올바른 패턴): `regime.py:4426` `bubble_layer1` 폴백은 `None`이 아니라
`{qld_max:0.40, tier:"오류", ...}` **스키마형 보수 기본값**을 반환한다 — action_affecting
default factory의 템플릿.

---

## N1 — 중립 finite 헬퍼 + 모든 DB 읽기 경계 + data quality

### N1-a 계층 정리 (선결)
- 현재 `finite_or_none`은 `analyzers/ai_context.py:13`에 있어, `database.py`가 이를 import하면
  **계층 역전**(저수준 DB가 고수준 analyzer 의존).
- **설계**: 중립 모듈 `numeric_utils.py` 신설 — `finite_or_none`, `_finite`(Boolean),
  그리고 기록형 `sanitize(v, *, sink:list|None, label:str)`(비유한이면 None 반환 + `sink`에
  `{label, raw}` append)를 둔다. `ai_context.finite_or_none`/`database._finite`는 거기서
  **재-export**(기존 import 경로 불변 → 회귀 0).

### N1-b 읽기 경계 sanitize (전 경로)
NaN/inf가 `is None` 가드를 우회해 "조용한 오판"으로 나타나는 진입점 전부를 막는다.

| 위치 | 현재 | 설계 |
|---|---|---|
| `regime.py:74` `_get_latest` | `[float(row[0]) ...]` | finite 필터 통과분만. 비유한은 None 강등(LIMIT 1이면 `_get`→None) |
| `regime.py:2144` `_calc_qqq_mdd` 1차 DB 경로 | `float(row[1])` | `v==v` finite 가드(yfinance 경로는 이미 가드됨) |
| `period_analytics.py:1078` `_get_latest_value` | `row[0] if row else None` | `finite_or_none(row[0])` |
| `period_analytics.py:1098` `_get_avg_value` | `row[0]`(SQLite AVG) | `finite_or_none(row[0])` — 저장된 NaN 텍스트 오염 차단 |
| `period_analytics.py:1051` `_score_value` | `if value is None` | **`if finite_or_none(value) is None: return None`** ★최고구간 오분류 차단 |
| `portfolio_state.py:104,114` 전일가/고점 | finite 미검증 | 반환값 `finite_or_none` |

> ★ `_score_value`(1047): NaN이면 `nan<t`가 전부 False → **마지막 `scores[3]`(최고 구간)**으로
> 떨어져 유한 점수로 합산 → `save_period_snapshot` 차단도 통과. **N2만으로 못 막는 상류 누수**라
> 반드시 N1에서 차단.

### N1-c data quality 강화
- `regime.py:3153` `_assess_data_quality`: 최신 **날짜**뿐 아니라 최신 **값**의 finite 여부도 점검.
  비유한 지표 목록을 결과에 포함.
- sanitize sink(`invalid_numeric_inputs`)를 data quality dict와 run log에 전파 → "무엇을 왜
  버렸는가"가 항상 추적 가능.

**테스트(N1)**: `market_indicators.value=NaN` 주입 → `_get`/`_get_latest_value` None,
`_score_value(nan,...)` None(최고구간 아님), data quality에 해당 keyword 노출, 정상값 불변.

---

## N2 — period_snapshot 발행 차단 + BUBBLE_Z + 누적 집계 complete-day 정책

period_snapshot은 누적 문서의 1차 피드(authoritative_input) → 한 번 오염되면 매일
`rebuild_recent`가 빨아들여 다수 문서를 지속 감염(자기증식).

### N2-a 발행측 차단
- `database.py:1054` `save_period_snapshot`: `growth/inflation` 비유한 → `return False`(보류,
  기존 None 동작과 동일). `vix/move/hy/bubble_z/bubble_qld_max`는 비유한 시 **NULL 강등 저장**.

### N2-b BUBBLE_Z 동기 저장 누수 차단 (★ #2만으로 못 막던 지점)
- `period_analytics.py:1815`의 BUBBLE_Z `INSERT`는 `save_period_snapshot`(1824) **이전**에
  실행 → `bz` finite 검사를 INSERT 직전에 추가. 비유한이면 **동기 저장 생략 + 기록**.

### N2-c 누적 집계 read측 2차 방어 + complete-day 정책 (`snapshot_engine.py`)
- `_safe_avg`/`_safe_max`(58,65): 필터를 `finite_or_none` 기준으로.
- `_first_non_none`/`_last_non_none`(621,627): **finite 기준으로 교체** — 현재는 `growth_end`,
  `bubble_z_end` 등에 NaN 잔존.
- `weight_end`/`drift_end`/`pnl_pct_end`(snapshot_engine:165,168,169): 마지막 행 원값을 그대로
  쓰므로 각각 `finite_or_none` sanitize.
- **`_aggregate_fleet_state`(96) 총평가 정책 — 자산평균과 함대총평가를 분리**:
  - 자산별 평균(weights/drifts/rets/mdds): 해당 **값만** 제외 가능(부분 격리 OK).
  - 일별 **함대 총평가**: 그날 **한 종목이라도 비유한이면 그 날짜 전체 제외**. (오염 종목만 빼면
    총평가 과소계상 → "잘못된 정상값". 132-136 누적 로직 교체.)
  - **시작/종료 평가액**: 가장 가까운 **complete day**(전 종목 유한) 사용.
  - 반환값에 **`excluded_days`, `invalid_rows`** 포함 → 누적 문서가 완전 데이터로 위장 못 함.

**테스트(N2)**: `save_period_snapshot(growth=nan)`→False·`bubble_z=inf`→NULL; BUBBLE_Z=nan→
market_indicators 미기록; 한 종목 mv=NaN인 day가 총평가에서 제외되고 `excluded_days`에 노출;
`_last_non_none`가 NaN 건너뜀.

---

## N3 — judge 등급표 + action fail-closed + degraded 저장 정책

`regime.py:4441~4478` — `factor_rotation`, `hourglass`, `whipsaw`, `move_band`,
`inflation_special`, `bubble_layer1`은 전부 `_build_action_items`(4463) **입력** = action_affecting.
`default=None`으로 계속하면 (a) 후속 dict 접근 재예외, (b) 위험 지시 조용한 누락,
(c) 불완전 regime의 권위 저장 — 세 가지 모두 fail-open 사고.

### N3-a judge 등급표 + default factory
각 judge를 등급으로 분류하고, **실패 시 스키마형 보수 기본값**(임의 None 금지)을 반환.

| judge | 등급 | 실패 기본값(보수=위험회피) |
|---|---|---|
| `factor_rotation` | action_affecting | `{switch_needed:False, current_position 유지, reason:"판정실패-유지"}` |
| `inflation_special` | action_affecting | 발동 안 함(특수 매수/매도 0) |
| `hourglass`/`whipsaw`/`move_band` | action_affecting | 중립(밴드/필터 미발동 → 추가 행동 0) |
| `bubble_layer1` | action_affecting | `{qld_max:0.40,...}`(기존 4426 선례 그대로) |
| (표시 전용 패널들) | informational | 패널만 degraded |

### N3-b fail-closed 계약
- `_safe(name, grade, fn, default_factory)`로 감싸 실패 시 default + `_degraded.append((name,grade))`.
- **action_affecting이 하나라도 degraded면**:
  - `_build_action_items`는 보수 기본값으로 호출되어 **BUY/SELL을 추가하지 않음**(위험회피).
  - 결과 dict에 `actions_usable=False` + `degraded_judges`.
  - `save=True`(권위 저장)면 **regime 권위 저장 거부**(불완전 판정을 정식 로그로 박제 금지).
  - collect 파이프라인에서 호출된 경우 해당 stage failed → **exit 1**.
- informational degraded는 저장 허용 + 패널에 ⚠️.
- `_build_action_items`는 보수 기본값 스키마를 **KeyError 없이** 수용하도록 입력 계약 점검.

### N3-c 호출부
- `01_dashboard.py:1047`/`09_ask.py:70` `evaluate_regime` 호출을 try/except + `actions_usable`/
  `degraded_judges` 배너로(07은 이미 폴백 보유 — 패턴 재사용).

**테스트(N3)**: `_judge_factor_rotation` monkeypatch raise → run_regime 미사망 +
`actions_usable=False` + action_items에 신규 BUY/SELL 없음 + `save=True`에서 권위 저장 거부.
informational judge raise → 저장은 되되 degraded 노출. 정상 입력 골든 마스터 불변.

---

## N4 — collect_all 제어흐름 분리 + 항상 남는 run log + aux→regime 의존성

### N4-a sys.exit를 함수 밖으로 (★ Streamlit 종료 사고 방지)
- `collect_all()`(320)은 CLI(758) **그리고 Streamlit 수동 업데이트**(`01_dashboard.py:1017,1036`)에서
  호출됨. 내부 `sys.exit(1)`은 Streamlit 프로세스까지 죽임.
- **설계**:
  ```
  collect_all()  → 성공 결과 dict 반환 | 치명 시 CollectionFatalError 발생 (exit 호출 금지)
  CLI __main__   → except CollectionFatalError → collect_ok=False 로그 → sys.exit(1)
  Streamlit      → except → st.error(...) → 프로세스 유지
  ```

### N4-b 항상 남는 run log (계약 일치)
- `_write_run_log(today, result: CollectResult)`(80) 계약에 맞게 — `StageResult` 직접 전달 금지.
- `_cr = CollectResult()`를 **수집 시작 전**(현재 598 → 상단으로) 생성하고, fetch 섹션(355~376)을
  포함한 본문 전체를 감싼 뒤 **`finally: _write_run_log(today, _cr)`**로 예외 여부와 무관하게
  항상 기록. fetch 실패도 `_cr`에 stage로 박혀 run log에 남음(현재는 프레임 밖이라 사일런트 사망).

### N4-c `_mi_rows`는 noncritical 아님 (SKEW·PC_EQUITY = regime 입력)
- `collect_all.py:620` SKEW/PC_EQUITY 보조 저장은 히스테리시스·매매 판정 입력 →
  저장 실패 후 stale 값으로 regime 저장은 금지.
- **설계**: 해당 stage를 `critical` 또는 최소 `affects_regime=True` 의존성으로 연결:
  ```
  market_indicators_aux 쓰기 실패
    → snapshot stage: 계속 가능
    → regime stage:   dependency_failed (stale SKEW/PC 위 저장 차단)
    → 전체 수집:       exit 1
  ```
  (`CollectResult.run/skip`(55,67) 의존 게이트 패턴 재사용 — snapshot이 `_ind∧_etf`,
  regime이 `+_snap`에 더해 `+_aux`까지 요구.)

**테스트(N4)**: collect_all 내부 강제 예외 → CollectionFatalError 전파(프로세스 미종료),
run log에 fetch_failed stage 기록; aux 쓰기 실패 → regime dependency_failed + exit 1;
Streamlit 호출 시뮬레이션에서 st.error 경로(프로세스 유지) 검증.

---

## N5 — 적대적 테스트 (명목 아님 입증)

| 영역 | 시나리오 |
|---|---|
| SQLite NaN/inf 왕복 | `market_indicators`/`portfolio_daily_state`에 NaN·inf 텍스트 저장 후 전 읽기 경계가 None 강등 + 기록하는지 |
| `_score_value` 오분류 | NaN 지표가 최고구간(scores[3])으로 둔갑하지 않고 None 되는지 |
| judge fail-closed | action_affecting judge 예외 시 BUY/SELL 미발생 + `actions_usable=False` + 권위 저장 거부 |
| 누적 complete-day | 한 종목 NaN day가 총평가에서 통째 제외 + `excluded_days` 노출(과소계상 아님) |
| CLI vs Streamlit | 동일 치명 예외가 CLI는 exit 1, Streamlit은 프로세스 유지 |
| run log 항상성 | fetch 단계(백업 이전) 예외도 run log에 남는지 |
| data quality 전파 | `invalid_numeric_inputs`가 data quality + run log 양쪽에 나타나는지 |

---

## 시퀀싱 & 회귀 안전성

| 순서 | 범위 | 리스크 | 게이트 |
|---|---|---|---|
| **N1** | 중립 헬퍼 + 읽기 경계 + data quality | 매우 낮음(순수함수) | 단위 NaN 주입 |
| **N2** | 발행 차단 + BUBBLE_Z + complete-day 집계 | 낮음(집계 의미 검증) | 골든 문서 불변 |
| **N3** | judge 등급표 + action fail-closed | 중간(action 계약 경계) | 골든 마스터 + 권위 저장 거부 |
| **N4** | collect wrapper + run log + aux 의존성 | 중간(제어흐름) | 수집 스모크(CLI/Streamlit) |
| **N5** | 적대적 테스트 | — | 전 단계 회귀 검증 |

- 정상 입력에서는 **바이트 단위 동작 불변** → `test_regime_golden.py` 등 기존 384 테스트 회귀 0.
- 신규 헬퍼는 중립 모듈 1개(`numeric_utils.py`)로 한정, 기존 import 경로는 재-export로 보존.
- 워크트리 브랜치 → master fast-forward 관례. N1~N5 단계별 분리 커밋.

---

## 부록 — 변경 지점 색인 (검증된 file:line)

- `numeric_utils.py` (신설) ← `ai_context.py:13` finite_or_none / `database.py:1826` _finite 통합·재-export
- `regime.py`: 74 `_get_latest`, 79 `_get`, 84 `_get_ma5`, 2144 `_calc_qqq_mdd`, 3153 `_assess_data_quality`,
  4422–4431 bubble 폴백(선례), 4441–4478 judges→`_build_action_items`
- `period_analytics.py`: 1047 `_score_value`★, 1062 `_get_latest_value`, 1085 `_get_avg_value`,
  1761 `generate_daily_snapshot`, 1803–1822 BUBBLE_Z 동기 저장(★1824 save_period_snapshot 이전)
- `database.py`: 1054 `save_period_snapshot`, 1826 `_finite`, 1833 `validate_snapshot_rows`(선례)
- `snapshot_engine.py`: 58/65 `_safe_avg`/`_safe_max`, 96–203 `_aggregate_fleet_state`(132–143 총평가),
  621/627 `_first_non_none`/`_last_non_none`, 165/168/169 weight/drift/pnl end
- `collect_all.py`: 320 `collect_all`(758 CLI / `01_dashboard.py:1017,1036` Streamlit),
  80 `_write_run_log(CollectResult)`, 43/52/55/67 StageResult/CollectResult/run/skip, 598 `_cr` 생성, 620 `_mi_rows`
- `portfolio_state.py`: 104 `_get_prev_price`, 114 `_get_peak_252d`
