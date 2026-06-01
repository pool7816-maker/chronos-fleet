# 크로노스 함대 — 외부 프로젝트 업그레이드 로드맵 (Tier 2~4)

> 작성: 2026-06-01 / 출처: 외부 조언 객관 평가 + WebSearch 검증
> 성격: **미래 설계도 박제** (지금 구현 ❌). 세션이 끊겨도 살아남는 외부 기억.
> Tier 1 (QuantStats 성과 리포트) = `docs/PHASE15_PERF_REPORT_PLAN.md` 에 별도 상세.

## 전제 — 사령관 시스템의 검증된 제약
- 월적립 + 레짐판정 (고빈도/분봉 아님), 코어 8자산 + 위성 일부.
- **초보 단독 유지보수** → 무거운 의존성·비결정적 디버깅이 최대 적.
- trades 35티커 들고남, 전략 3~4회 대전환 (종목교체는 일상).
- 이미 Opus 4.8 / Gemini 최상위 모델 사용 중.
- **핵심 원칙: 운영 경로(operational) ↔ 연구 경로(research) 분리.**
  연구 도구는 `experiments/` 격리, 검증된 개념만 손으로 운영 코드에 이식.
  외부 라이브러리 import 전에 항상 "개념만 빌릴 수 있나?" 먼저 질문.

---

## ⭐ Tier 2 — pysystemtrade (개념만 차용)

- **무엇**: Rob Carver(전 AHL PM) 의 시스템 트레이딩 오픈소스 + 책 *Systematic Trading*.
- **링크(정정됨)**: `https://github.com/pst-group/pysystemtrade`
  ⚠️ 2026-01 `robcarver17` → `pst-group` 조직 이전(유지보수자 Andy Geach). 구주소 쓰지 말 것.
- **착수 시점**: Phase 15 이후, **`_compute_accumulation_split`(현재 70/30 고정)을 변동성가중으로 진화시킬 때.**
  - 근거: 인수인계 문서 91줄에 사령관이 이미 "각 자산 변동성 역가중 동적 비중"을 로드맵으로 명시.
- **차용 대상**: Volatility Targeting 수식 (자산별 변동성 역수로 비중 배분 → 변동성 균등화).
  - 개념: `weight_i ∝ target_vol / realized_vol_i`, 그다음 정규화.
  - 사령관 코어 8자산의 daily_ret로 realized_vol(예: 20~60일 표준편차×√252) 계산 → 70/30을 변동성가중 70/30 또는 완전 vol-parity로.
- **장점**: KMLM/CTA 추세추종 + 위기알파와 동일 계보. **책이 코드보다 학습에 좋음.**
- **단점/위험**: 선물 중심 → 코드 직접 이식 부적합(ETF엔 안 맞음). **import 금지, 수식·개념만.**
- **착수 트리거**: "70/30 고정이 불만족스럽다 / 변동성 큰 자산이 과대 배분된다" 느낄 때.

## ⚠️ Tier 3 — Riskfolio-Lib / vectorbt (연구 경로 격리)

### Riskfolio-Lib
- **무엇**: 포트폴리오 최적화 라이브러리 (HRP, Risk Parity, HERC 등).
- **링크**: `https://github.com/dcajasn/Riskfolio-Lib`
- **용도**: 올웨더 뼈대(RSSB/EDV/GDE/KMLM/CTA…)에 **"만약 HRP/Risk Parity 였다면?"** 백테스트 비교.
- **방식**: `experiments/riskfolio_compare.py` (신규, 격리). 06_backtest 옆에서 1회성 비교만.
  **운영 비중 산출에 직접 연결 ❌** (재량 오버레이 철학과 충돌).
- **장점**: 비중 결정의 정량적 2nd opinion. **단점**: 결과 과신 금지(과거최적화), 의존성.

### vectorbt
- **무엇**: 벡터화 백테스트 엔진 (Numba). WebSearch 검증: 2025 속도 1위, 단 학습곡선 가파름.
- **링크**: `https://github.com/polakowo/vectorbt`
- **착수 트리거**: **현재 custom pandas 백테스트(06_backtest)가 느려질 때만.** 지금은 불필요.
- **단점**: 추상화 진입장벽 높음 → 초보 단독 운영엔 부담. 느려지기 전엔 손대지 말 것.

## 🔴 Tier 4 — TradingAgents (멀티 에이전트, 큰 베팅)

- **무엇**: LLM 다중 에이전트 금융 트레이딩 프레임워크 (LangGraph 기반).
- **링크**: `https://github.com/TauricResearch/TradingAgents` (논문 arXiv:2412.20138)
- **CrewAI 대체**: 이전 조언의 "CrewAI로 장교 토론 직접 구현"보다 이게 더 적합
  (이미 fundamental/sentiment/technical 분석가 + 리스크 토론 + 의사결정 로그 내장, **Anthropic 지원**).
- **매핑**: 09_ask "AI 참모" → 다중 장교 토론 (거시 vs 추세 vs 리스크 장교 → 참모장 종합).
  사령관 "정보 장교실" 비유와 1:1 대응 + 의사결정 로그가 일지 철학과 호환.
- **장점**: 단일 LLM보다 다관점 교차검증. 의사결정 근거 추적.
- **단점/위험 (3가지, 중요)**:
  ① **AI 비용 N배** — 에이전트마다 호출 (방금 토큰 비용 신경 쓴 그 부분이 몇 배로).
  ② LangGraph 의존성 + **비결정적 디버깅** → 초보 단독 운영엔 무겁다.
  ③ 논문 "성능 우월"은 백테스트 결과 → 실거래 일반화 주의.
- **착수 조건**: 09_ask 가 충분히 안정 + 비용 증가를 사령관이 감수 결정한 뒤.
  먼저 **코드를 읽어 패턴만 참고**, 통합은 그 다음.

---

## 🚫 비추천 (현 국면·규모 부적합)
- **Qlib (MS)**: 일·분봉 알파 팩터 대량 랭킹용 → 월적립+레짐과 철학 불일치. ROI 낮음.
- **FinGPT**: 이미 Opus 4.8/Gemini 사용 → 자체 파인튜닝은 하향 이동 + 운영 부담.
- **OpenBB 전면 통합**: collectors 이미 동작 → 거대 의존성 교체는 정비 무효화.
  (단, 신규 지표 1~2개 *조회 참고*용으론 OK.)

## 권장 착수 순서 (시점 트리거 기반)
```
1. [지금] Tier 1 QuantStats 성과 리포트       ← Phase 15 (별도 계획서)
2. [70/30 손볼 때] Tier 2 pysystemtrade 변동성가중 개념
3. [호기심/검증] Tier 3 Riskfolio HRP 비교 (experiments/ 격리)
4. [백테스트 느려지면] Tier 3 vectorbt 교체
5. [09_ask 안정+비용 결정] Tier 4 TradingAgents 다중 장교
```

## 참고 — 큐레이션 목록
- `https://github.com/wangzhe3224/awesome-systematic-trading` (시스템 트레이딩 도구 모음)
