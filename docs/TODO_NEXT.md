# 크로노스 함대 — 남은 작업 (다음 세션 이어가기용)

> 최종 갱신: 2026-06-16 / 브랜치: `claude/gallant-allen-cj8j3p` / 테스트: 203 passed
> **이 파일 + 인수인계서(docs/handover/chronos_handover_v2026.06.13.md)만 보면 이어서 작업 가능.**
> 핵심: 코드 미완료 작업 거의 없음. 대부분 "사령관 결정" 또는 "시간/검증 대기".

---

## 🔴 즉시 확인 (이번 세션 직후 — 사령관 PC)

1. **yfinance NaN 수정 검증** (`ac64bb5`) — collect_all 재실행 후:
   - `[레짐 판정 저장] ✅` 뜨는지 (이전엔 NaN으로 크래시 → regime_log 결손)
   - SPY/QLD/RSSB 등 가격이 `$nan` 아닌 실값으로 채워지는지 (레이트리밋 풀렸으면)
   - 일부 nan 남아도 이제 "미확보 처리"로 깔끔히 skip + 15:00 수집이 회복
   ```
   git fetch origin claude/gallant-allen-cj8j3p
   git merge origin/claude/gallant-allen-cj8j3p --ff-only
   .\venv\Scripts\python.exe -X utf8 collect_all.py
   ```

---

## 🔵 사령관 결정 대기 (전부 무해한 기본값으로 운용 중 — 안 정해도 정상)

| # | 항목 | 현재 | 결정하면 | 출처 |
|---|---|---|---|---|
| 1 | **Phase 21-④b 인플레 축 룰화** | 21-④a **정보성+백테 완료**(그림자 v2 + backtest_inflation_axis.py + 대시보드 비교). 생산 4분면은 현행 레벨 그대로 | 사령관 PC 에서 `backtest_inflation_axis.py` 실행 → false-high율 확인 → 가중 확정 → INDICATOR_SCORE_RULES 인플레 v2 교체 + period_snapshot 재계산 + 시나리오 핀 재고정 | PHASE21 §6 |
| 2 | **18-④ ICSA 회복 룰화 폐기 확정** | 🌱 정보성 안전 유지 | 백테 기각 권고 → "폐기" 마킹만 (or 보류 유지) | PHASE18 §18-④ |
| 3 | **EXPOSURE_FACTORS 수치 승인** | 기본값(AVUV β1.1/RSSB dur 6yr/GDE 0.9) | 감각과 다르면 config 한 줄 조정 | PHASE19 결정란 |
| 4 | **WTI 레벨 → WTI_1M 전환** | 인플레 축에 레벨로 | 인플레 충격 신호로 개선 (소규모 룰 변경) | PHASE21 결정란 |
| 5 | **Truflation/Cleveland 일별 나우캐스트** | FRED 월간분으로 80% 커버 | 일별 실시간 원하면 유료/통합 (후순위) | PHASE21 §1 |

---

## 🟡 선택 정비 (무해 — 급하지 않음)

| 항목 | 비고 |
|---|---|
| **orphan 키워드 9종 DB 정리** | ATL_WAGE/BEI_SPREAD/TNX_MONTHEND/TEDRATE/USSLIND + market_indicators 의 ISM·Bull-Bear·BofA 옛 복사본. 읽기 미사용·무해. 백업 후 DELETE 스크립트 |
| **PC_INDEX 값 정체 (69일)** | 풋콜 지수만 정체 (PC_EQUITY/PC_TOTAL 은 정상 변동). CBOE 수집 경로 확인 — 격발 미사용이라 경미 |
| **period_document NoneType 포맷 취약** | 06-16 nan 때 weekly/monthly 문서 생성이 None 하나에 전체 크래시. nan 근본수정으로 트리거는 막혔으나, _build_summary_markdown 의 :.1f 포맷 None 가드가 근본 견고화 (선택) |
| **yfinance 레이트리밋 완화** | nan 빈도 줄이려면 호출 간 지연 or nan 티커 재시도. 09/15 이중 수집 + 견고화로 충분 — 선택 |
| **인수인계서 §39 박제** | Phase 21 + yfinance nan 수정 (다음 인수인계 갱신 시) |

---


## 🆕 2026-06-16 추가 (이번 점검)

- ✅ **Phase 21-④a 완료 (정보성+백테, 룰화 미적용)**: `INFLATION_AXIS_V2` 그림자
  스펙 + `compute_inflation_score_v2()` + `backtest_inflation_axis.py`(현행 vs v2
  false-high율/부호불일치/실현CPI 정합) + 대시보드 "현행 vs 제안 v2" 비교 +
  테스트 14종(drift-guard 로 생산 4분면 레벨 그대로·시나리오 핀 무수정 입증).
  → 다음은 **21-④b 룰화**(위 표 #1): 사령관이 백테 실행·검토 후 가중 확정.
- ✅ **시계열 갭/NaN 견고화 완료**: fetch_history/위성/sma/qqq_mdd dropna +
  QQQ_SPY_30D None가드 + holdings nan제외. "30일 전 가격 결손" → 크래시 없음
  (인덱스 조회는 len 가드 + 유효행만 → degraded지 crash 아님). `b4ef428` 외
- 🔵 **Phase 22 (수집-전용 지표 활용)** 설계 박제 — docs/PHASE22_*.md:
  - 완전 orphan: HY_IG_SPREAD/VXN/SOXX/RUT/AGG (카드조차 없음) → 정보성 카드 or 정리
  - 룰화 후보(백테 선행): STLFSI4 시스템리스크 확증 / 노동시장 악화 복합(§29-B마) /
    실현인플레 축(21-④) / 성장 실시간(WEI·나우캐스트)
  - 결정란: §1 orphan 카드화 / 22-A STLFSI4 / 22-B 노동 복합 착수 여부
- 🟡 _get_tlt_1m rows[21] 갭 드리프트 (degraded, 경미 — guarded 소비처)

## ⏳ 시간이 자동 해소 (작업 아님)

- 스마트 적립 미리보기 표시 (가격 60일 ~6월말)
- 실현β·63d 변동성 카드 (~8월, Phase 15 게이팅)
- Phase 16 적립 모드 전환 백테 (가격 252일 ~2027-04)

---

## 📌 이번 세션(2026-06-13~16) 완료 요약 (참고)

- **Phase 18~21** 전부 구현 (경기사이클/위험노출/시나리오리플레이/실현인플레)
- **데이터 신선도 4층** (FRED관측/flatline/value-cadence/manual) + 적대적 배선 검증 11종
- **아키텍처 정합**: 8종 테이블 영속을 UI 의존 → 스케줄러 권위 (대시보드 읽기 전용)
- **버그 ~24건 수정**: gear 사이클/IWM Type1/거품 정식/USSLIND·TED 사망/yfinance nan 등
- 테스트 65 → **188**
- 설계 문서: PHASE18~21 + SYSTEM_AUDIT + handover §35~38

## 핵심 원칙 (잊지 말 것)
- **헌법**: 신규 지표는 수집 → 정보성 → 백테 → 룰화. 4분면 점수 변경은 백테 후.
- **아키텍처**: 스케줄러(collect_all 09/15시)=영속 권위 / 대시보드=조회·승인·메모.
- **신선도**: DB 날짜는 항상 '오늘'이라 죽은 값은 value-cadence/FRED관측으로만 잡힘.
- **§2 방법론 본문 교체는 사령관 직접** (config/코드는 보조).
