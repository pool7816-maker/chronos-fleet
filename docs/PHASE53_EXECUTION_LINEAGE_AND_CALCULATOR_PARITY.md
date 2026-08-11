# Phase 53 — 실행 기준일 계보와 ASK/MCP 계산기 동등화

## 결론

수집 성공 여부와 투자 판단 기준일을 분리하고, 거래 수량을 만들 수 있는 입력인지
미국 거래일 기준으로 다시 판정한다. ASK와 네이티브 Chronos MCP는 짝매도·M1·
딥바이를 같은 결정론 함수로 계산하며 AI 모델 자체 산술은 실행 권위가 아니다.

## 기준일 계약

모든 DecisionPacket은 `time_basis`에 판정 생성, 마지막 성공 수집, 시장 관측,
포트폴리오 스냅샷, 종목별 가격 관측, 현금 대사, 정책 기준일을 별도 보존한다.
최근 수집 성공은 최근 시장 관측이나 포트폴리오 최신성을 대신하지 않는다.

## 거래 신선도

포트폴리오 또는 계산 대상 종목 가격이 XNYS 정규 세션 기준 허용 범위를 넘으면
`STALE_EXECUTION_INPUTS`다. 방향·복구조건 설명은 허용하지만 정수 수량, 수수료,
세금, 사후비중은 생성하지 않는다. 토·일요일과 미국 휴장일은 경과 세션에서 제외한다.

현재 보유가 0주여서 보유 스냅샷에 가격이 없는 목적지 자산은 `portfolio_etf`의
종목별 최신 가격을 보완한다. 보완 가격의 관측일을 종목별로 남기며 오늘 날짜로
위장하지 않는다.

## 계산기 동등화

MCP 읽기 전용 도구는 11개다. 추가된 계산기는 다음과 같다.

- `chronos_plan_paired_rebalance`
- `chronos_plan_m1_transition`
- `chronos_plan_deep_buy_scenario`

M1은 CTA 5% 검토 축소, QQQM 8% 구조 확보, 신규자금, 비용 후 부족액을 단계별로
표시한다. 딥바이는 MDD 지시의 선발대/본대 규칙을 가상 수량으로만 투영한다. 모두
`REVIEW_ONLY`, `orders_enabled=false`이며 실제 주문이나 전략 승격을 하지 않는다.

계산 결과는 정규화된 입력과 기준일을 해시한 `plan_id`·`plan_hash`를 갖는다. 같은
식별자가 아닌 결과를 AI가 합치거나 자체 산술로 보완할 수 없다.

## 연속 매매 세션

첫 질문이 주문·적립·짝매도·M1·부족액·딥바이면 관련 티커, 비중, 신규자금, 부족액,
MDD 표현이 이어지는 동안 같은 `trade_session_id`를 유지한다. 초기화 버튼은 이
세션도 지운다. 매 턴 최신 DecisionPacket과 계산 계획을 다시 만든다.

## 세금·평단 언어 안전

FIFO 가상 매도 결과와 브로커 전체 포지션 평단은 다른 증거다. 패킷은
`tax_basis_evidence`를 `COMPLETE / PARTIAL / UNAVAILABLE`로 정규화한다. 브로커 평단과
전체 로트가 결속되지 않으면 AI는 현재 수익 여부나 추가매수 후 평단 방향을 단정할
수 없다. 위반한 구독형 Codex 설명은 `FACT_MISMATCH`로 폐기한다.

## 실패 처리와 검증

- 수집 import 이전 실패도 런타임 상태 파일에 남고 DB 과거 성공이 덮지 못한다.
- 기본 `health_check.py`는 비히클 월 캐시가 없다고 yfinance를 무제한 호출하지 않는다.
  네트워크 갱신은 `CHRONOS_HEALTH_ALLOW_NETWORK=1`로 명시한 경우만 수행한다.
- Codex TIMEOUT은 자동 재시도하거나 유료 API로 자동 전환하지 않는다.
- Python 265개 compile
- `pytest -m "not live_api"`: 1082 passed, 17 deselected
- 실제 공용 DB 읽기 전용 검증: QQQM 0주 목적지 가격 관측일 보완, M1 두 단계와
  비용 후 부족액·plan ID 생성 확인
