# Phase 18 (설계) — 경기 사이클 동행축 + 방향성 derived + 국면 라벨러

> 작성: 2026-06-12 / 성격: **외부 조언 검증 + 구현 설계 박제** (구현 전).
> 출처: NH투자증권 경기 사이클 슬라이드(선행/동행/후행 시차 + 4국면 위험자산 행동)
>       에 대한 외부 AI 조언 — 갭 ①~④ + 제안 A~E.
> 전제: 헌법 유지 — 거시 지표 단독 매매 격발 금지, Layer 2 가격이 최종 트리거.
>       수집 → 정보성 표시 → 백테 검증 → 룰화 순서.

---

## 0. 외부 조언 사실관계 검증 (코드 대조 완료, 2026-06-12)

| 주장 | 판정 | 코드 근거 |
|---|---|---|
| 갭① 동행지표(산업생산/소매판매/가동률/수출입) 수집 전무 | ✅ 사실 | config FRED_INDICATORS 어디에도 INDPRO/RSAFS/TCU 없음. 성장축 입력 6종(CFNAI/NY/Philly/USSLIND/ICSA/임금) 전부 선행·서베이형 |
| 갭② 레벨 기반 임계 (방향성 부재) | ✅ 사실 | `period_analytics.py` PPIACO 주석 "Phase 9에서 YoY 변환 예정" — 시스템 스스로 인정한 부채. Phase 17 회색 카드(NFP/시간당임금/구리금)와 동일 원인 |
| 갭③ 회복 감지 미구현 (설계만 존재) | ✅ 사실 | `config.REGIME_PHASES` ① 초기회복 트리거가 문자열로만 존재. `analyzers/regime_phase.py` 미존재, REGIME_PHASES 사용처 0곳 |
| 갭④ Layer 0 × 임금 다이버전스 룰 부재 | ✅ 사실 | `regime.py`에 ATLANTA_WAGE/AVG_HOURLY_EARN 사용 0줄 (대시보드·4분면 점수·AI 컨텍스트만) |
| 제안E USSLIND 신선도 미점검 | ✅ 사실 | `health_check.check_freshness`는 VIX 날짜 1개만 체크. 지표별 stale 감지 없음. 성장 점수 가중 0.15라 조용히 썩어도 티 안 남 |

**외부 조언의 보정 필요 지점 3가지** (그대로 적용하면 안 되는 부분):

1. **"동행축이 통째로 비어있다"는 과장** — CFNAI는 85개 지표 합성으로
   생산·소득 카테고리를 *간접* 포함 (가중 0.25). 직접 동행 모니터링 부재는
   사실이므로 결론은 유효하나, "전무"가 아니라 "간접·월 1회·합성에 묻힘"이 정확.
2. **BOPGSTB(무역수지)는 제외 권장** — NBER 동행 4종 기준(고용/산업생산/
   실질판매/실질소득)에서 고용은 이미 5종 수집 중. 무역수지는 동행성 약하고
   월 노이즈가 커서 카드만 늘림. INDPRO/RSAFS/TCU 3종이 실속.
3. **제안 B·D의 숨은 선행 조건** — Layer 0 ICSA/NFCI/Indeed 판정이 주간
   시리즈를 일간 복제 행 위에서 윈도잉하는 기존 버그(`-52` 인덱스 = 52주가
   아니라 약 2.5개월). 제안 D(ICSA 고점 -20% 회복 신호)를 이 위에 얹으면
   같은 오류 상속. **주간 샘플링 헬퍼가 먼저다** (§18-④).
4. (추가 발견) **USSLIND 라벨 오기** — config 라벨 "경기선행지수(CB LEI)"는
   잘못. USSLIND는 필라델피아 연준 Leading Index (CB LEI는 FRED에 없음).

---

## 1. 채택 결정 요약

| 항목 | 결정 | 근거 |
|---|---|---|
| E. USSLIND 점검 + 라벨 수정 | ✅ 즉시 (18-⓪) | 5분, 데이터 무결성. 성장점수 0.15 오염 가능성 |
| A. 동행 3종 수집 (BOPGSTB 제외) | ✅ 채택 (18-①) | config 3줄 + 카드. 리스크 0 (룰 미연결) |
| B. 방향성 derived 5종 | ✅ 채택 (18-②) | Phase 17 회색 해소 + 갭②. **FRED 히스토리로 즉시 계산 가능 — DB 축적 대기 불필요** (외부 조언보다 빠른 경로) |
| C. 사이클 국면 라벨러 | ✅ 채택, A+B 후 (18-③) | 정보성 카드 + AI 컨텍스트 한정. 매매 연결 ❌ |
| D. ICSA 회복 보조 신호 | ⏸️ 보류 (18-④) | 주간 샘플링 수정 + 2024~ 백테 선행. 설계만 박제 |

---

## 2. 단계별 설계

### 18-⓪ — USSLIND 가용성 점검 + 라벨 수정 (정비)

```bat
:: 사령관 PC에서 1회 (FRED는 원격 환경 네트워크 차단으로 미확인)
cd D:\chronos-fleet && venv\Scripts\activate
python -c "from collectors.fred import fetch_one; print(fetch_one('USSLIND', 5))"
```
- DB 최종 관측일 확인: `SELECT MAX(date), value FROM market_indicators WHERE keyword='USSLIND'`
- **stale(3개월+)이면**: 4분면 성장축에서 USSLIND(0.15) → 18-①의 INDPRO_YOY로
  교체 (동행축 자연 편입 — 제안 E의 교체안 그대로).
- 라벨 수정: `"경기선행지수(CB LEI)"` → `"미국 경기선행지수(필라델피아 연준)"`.
- (후속) health_check에 핵심 지표별 신선도 체크 추가 후보: USSLIND/CFNAI/
  ATLANTA_WAGE/INDEED_POSTINGS — 발표 주기 + 유예일 초과 시 WARN.

### 18-① — 동행지표 3종 수집 (갭①)

`config.FRED_INDICATORS` 추가 (기존 고용 5종 패턴 그대로):
```python
# ── Phase 18-① 동행지표 (NH 프레임 동행축 — 수집 + 카드, 레짐 룰 미연결) ──
{"keyword": "INDPRO", "series": "INDPRO", "limit": 14, "label_kr": "산업생산지수"},
{"keyword": "RSAFS",  "series": "RSAFS",  "limit": 14, "label_kr": "소매판매(백만$)"},
{"keyword": "TCU",    "series": "TCU",    "limit": 14, "label_kr": "설비가동률(%)"},
```
- limit 14: 18-②의 YoY 계산용 (월간 13개월 + 여유 1).
- Phase 17 거시 보조지표 expander에 "🏭 동행지표" 행 추가.
  INDPRO/RSAFS는 레벨이라 **회색 + "YoY 필요"** — 18-② 전까지 Phase 17 관례 따름.
  TCU만 레벨 의미 있음: 정상 77~80 / <75 침체권 / >82 과열 (st 색상 부여).

### 18-② — 방향성 derived 5종 (갭② + Phase 17 회색 해소)

**핵심 설계 결정**: DB 축적을 기다리지 않고 **수집 시점에 FRED 관측 이력에서
직접 계산**한다. `collectors/fred.py`에 헬퍼 1개 신설:
```python
def fetch_observations(series_id: str, limit: int = 14) -> list[tuple[str, float]]:
    """(date, value) 최신순 리스트 — fetch_one과 동일 엔드포인트/재시도/필터."""
```
`collect_all` 5-C(Buffett derived) 뒤에 5-E 블록 추가 — 산출 5종을
`fred_data` dict에 넣으면 기존 `save_indicators` 경로로 자동 저장:

| derived 키 | 원천 | 계산 | 임계(카드 색상) |
|---|---|---|---|
| `INDPRO_YOY` | INDPRO | (최신/12개월 전 −1)×100 | <0 수축🔴 / 0~1 주의🟡 / ≥1 정상🟢 |
| `RSAFS_YOY` | RSAFS | 동일 | <0🔴 / 0~2🟡 / ≥2🟢 (명목이라 인플레만큼 가산) |
| `NFP_3M_CHG` | NONFARM_PAYROLL | 최근 3개 월증분 평균(천명) | <0🔴 / 0~100🟡 / ≥100🟢 |
| `WAGE_YOY` | AVG_HOURLY_EARN | YoY % | >4.5🔴(나선) / 4.0~4.5🟡 / 3.0~4.0🟢 / <3.0🟡(둔화) |
| `COPPER_GOLD_3M_CHG` | COPPER_GOLD_RATIO | 3개월 변화율 % (`_get_monthly_history` 재사용 — RSP_SPY_3M_CHANGE 패턴) | 방향 표시만 |
- NFP/임금은 FRED 재조회 없이 기존 키에 limit만 2→14 상향해 같은 응답에서 계산.
- Phase 17 노동시장 카드의 회색 3종(NFP/시간당임금/구리금)을 derived 값으로
  교체 → 색상 판정 활성화. 원본 레벨은 sub 텍스트로 강등.
- 검증: `tests/test_collectors.py`에 YoY/3M 계산 단위 테스트 (관측 리스트 주입,
  API 모킹 — live_api 마커 불필요).

### 18-③ — 경기 사이클 국면 라벨러 (갭③④, NH 프레임 이식)

신규 `analyzers/cycle_phase.py` (소형, DB 읽기 전용):
```
축별 방향 판정 (월간 시계열 3M 추세, _get_monthly_history 재사용):
  선행축: Layer 0 활성수(역방향) + CFNAI 추세 + NY/Philly 평균 추세 + T10Y2Y
  동행축: INDPRO_YOY + RSAFS_YOY + TCU 추세        ← 18-①② 산출물
  후행축: WAGE_YOY 추세 + NFP_3M_CHG + UNRATE 추세(역)
  각 축 = 구성 지표 방향 다수결 → ↑ / ↓ / 혼조

classify_cycle_phase(lead, coin, lag):
  lead↑ + coin↓혼조 + lag↓ → 회복   (선행만 먼저 턴)
  3축 모두 ↑               → 성장
  lead↓ + lag↑             → 둔화   ★ 갭④ 다이버전스 내장
                                      (+ WAGE_YOY≥4.5 시 "스태그형 둔화" 부기)
  3축 모두 ↓               → 침체
  그 외                    → 혼조 (판정 보류 — 무리한 라벨링 금지)
```
- **출력 한정 (헌법 4 준수)**: ① 01_dashboard 4분면 카드 옆 보조 카드
  (국면 + 축별 화살표 + "4분면과 불일치 시 ⚠️ 표시" — 불일치 자체가 경보 신호)
  ② 07_ai_analysis / 09_ask 컨텍스트 자동 주입. **매매 격발 연결 ❌.**
- regime.py 무수정 — run_regime 결과에 미포함 (대시보드/AI 페이지에서 직접 호출).
- 검증: 룰 단위 테스트 (축 방향 조합 → 국면) + 2026-04 폭락 구간 수동 대조.

### 18-④ — ICSA 회복 보조 신호 (④a/④b/④c 구현 완료 2026-06-12 — 룰화만 보류)

1. ✅ **④a 선행 ①**: `_get_weekly_history` (ISO 주별 최신값 샘플링) 신설 +
   `_judge_layer0_icsa`(4주MA·52주최저) / `_judge_layer0_nfci`(연속 주수) /
   `_judge_layer0_indeed`(-53 = 진짜 52주 전) 교체. collect_all 5-F 에
   ICSA/NFCI 주간 60점 + Indeed 400점 관측 이력 backfill. 백테 임계의
   주간 단위 의도 복원 (커밋 `852c60d`).
2. ✅ **④b 백테 도구**: `backtest_icsa_recovery.py` — 에피소드 추출 +
   QQQ +60/+120d 전방 수익률 + 2024~/전체 요약 + 오격발률 40% 판정.
   ⚠️ 구현 중 발견·보정: 스파이크 *진입* 시점(고점 즉시 갱신 + MA 지연)
   오격발 → **MA 비상승 가드** 추가 (커밋 `018a9ec`).
   **실행은 사령관 PC**: `python -X utf8 backtest_icsa_recovery.py`
3. ✅ **④c 정보성 표시**: `_judge_icsa_recovery` — Layer 0 매트릭스 🌱 행 +
   09_ask 컨텍스트. **score/기어 미연결, "백테 전" 명시** (커밋 `f610290`).
4. ⏸️ **룰화 (잔여)**: ④b 백테 결과(오격발률 ≤ 40%) 확인 후 사령관 결정 —
   딥바이 격발 중 신호 활성 시 기어 변속(scout→main) 한 박자 가속 보조.
   격발 자체는 Layer 2 가격 유지.

#### ④ 백테 1차 결과 (2026-06-12 사령관 PC 실행 — ICSA 1968~2026, 에피소드 173회)

- **형식 기준 통과**: 1999~ n=72, +60d 승률 62.5% / 평균 +1.78% / 오격발률
  37.5% ≤ 40% → 도구 출력 "✅ 채택 후보".
- **그러나 단순 채택 비권장 (정직 해석)**:
  ① 무조건부 QQQ 60거래일 보유 베이스라인(역사 승률 ~65~70%, 평균 ~+2.5%)
  대비 **엣지 없음** — 신호가 '좋은 때'를 골라준다는 증거 약함.
  ② **양극화**: 노동發 침체(2009/2020)는 +12~23% 강세, **테크 주도 약세장
  (2002: -25%대 연속 / 2022 초반: -24%)은 역효과** — ICSA는 노동지표라
  "노동 멀쩡 + 주가 폭락" 국면에서 회복 신호가 무의미. Crisis Type
  Classifier 존재 이유와 정확히 일치.
  ③ 2024~ 표본 n=1 — 설계 요구 표본으로는 판단 불가.
- **권고 경로**: 채택한다면 **Crisis Type 1 (Systemic) 한정** 가속 보조로
  조건부 룰화 (2002/2022형은 Type 2/Mixed 에서 자동 배제). 결정 전
  수정판 스크립트(MDD≤-10% 딥바이 맥락 분리 집계 추가)로 재확인.
- 도구 보정 (2026-06-12): ① 1968~1997 에피소드가 QQQ 상장(1999-03) 첫
  거래일 수익률로 오매핑되던 표시 버그 수정 (요약 통계는 무영향)
  ② 격발 시점 QQQ MDD 컬럼 + "딥바이 맥락(MDD≤-10%)" 요약 추가.
- 참고: 2026-05-16 시작 에피소드가 **현재 진행 중** (ICSA 4wMA 203K vs
  52주 고점 259K) — 대시보드 🌱 행이 🔵 표시 중일 것.

---

## 3. 구현 순서 + 영향 반경

| 순서 | 작업 | 파일 | 룰 영향 |
|---|---|---|---|
| 18-⓪ | USSLIND 점검·라벨 | config 1줄 (+교체 시 period_analytics 1블록) | 성장점수 무결성 |
| 18-① | 동행 3종 수집 | config 3줄 + 01_dashboard 카드 | 없음 (정보성) |
| 18-② | derived 5종 | fred.py 헬퍼 + collect_all 5-E + 카드 색상 + 테스트 | 없음 (정보성) |
| 18-③ | 국면 라벨러 | analyzers/cycle_phase.py 신규 + 카드 + AI 컨텍스트 + 테스트 | 없음 (정보성) |
| 18-④ | 보류 | (Layer 0 주간 샘플링은 별도 fix로 선행 가능) | 룰 거동 변경 — 백테 필수 |

- 각 단계 독립 커밋 / py_compile + pytest -m "not live_api" / 기존 골든 무수정 통과.
- NH 프레임의 "둔화 분할매수" 자체는 **불채택** — 딥바이 3트랜치 + Crisis Type
  Classifier가 이미 상위 호환 (가격 확인 + Type 3 회피). 이식 대상은
  레이더(동행축·방향성·국면 라벨)이지 트리거가 아니다.
