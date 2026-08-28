# Phase 79 — 투자 운용 헌장 운영 정합 개정

> 기준일: 2026-08-28 KST
> 상태: 완료
> 전략 권한 변화: 없음
> 자동 주문: OFF 유지

## 1. 목적

`docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`를 투자 체계 단독 감사에 쓸 수
있는 현재 정본으로 다시 읽고, 문서·화면·분석기가 서로 다른 전략을 설명하는 부분이
없는지 점검했다. 이번 작업은 v2의 목표 비중이나 밴드를 바꾸는 전략 개정이 아니라,
이미 승인된 v2 의미를 모든 소비자에 일치시키는 운영 정합 개정이다.

## 2. 감사에서 확인한 불일치

정적 실질 위험노출 카드의 ‘전략 목표’가 현재 생산 정책이 아니라 legacy
`PORTFOLIO_TICKERS` 목표를 사용하고 있었다. 그 결과 v2 Green의 현금 10%를 0%로,
나스닥 정책 프록시를 69%가 아닌 40%로 보여 줄 수 있었다. 일별 포트폴리오·ASK·M1은
이미 v2를 사용했으므로 주문 계산을 바꾼 오류는 아니지만, 사용자가 목표 위험을
잘못 읽게 만드는 표시·분석 정합 오류였다.

## 3. 반영 내용

1. 정적 위험노출 전략 목표를 `strategy_registry.production_weight_map_pct()`에서
   가져오도록 바꿨다.
2. v2 Green `CASH_EQUIV` 목표 10%를 전략 목표 노출에 명시적으로 포함했다.
3. 목표 나스닥 정책 프록시는 `2×QLD 29% + QQQM·위성 통합 11% = 69%`로 계산한다.
4. QQQM을 정적 노출 팩터 사전에 1배 주식·총노출 자산으로 명시해 현재 정책 목표가
   기본 폴백이나 ‘미등록 종목’ 경고에 의존하지 않게 했다.
5. 독립 방법론과 AI 다이제스트에 다음 운영 경계를 명시했다.
   - 현재 목표·드리프트는 v2 공통 포트폴리오 투영만 사용
   - 모든 Hard Cap 초과는 구조 위반으로 표시하되 즉시 축소 관문과 실제 주문은 분리
   - 낮은 VIX는 SMA20 3거래일 확인을 대체하지 않음
   - 앱에서 기록한 현금 사건은 한 번만 반영하며 브로커 대사를 중복 입력하지 않음
   - 오래된 결제현금 증거는 그 현금을 포함한 plan만 차단
6. 배포 후 실운용 건강검사에서 adaptive 정책 스냅샷이 존재할 때만 포트폴리오
   스냅샷을 중단시키는 지역 import shadow를 발견했다. 함수 상단의 공통 숫자 경계를
   사용하도록 수정하고 운영 DB와 같은 조건의 회귀검사를 추가했다.

## 4. 불변 사항

- 생산 판단 정책: `adaptive_growth_v2`
- 단계: `M1_POLICY_TRANSITION_LIVE`
- Green 구조: 영구 코어 50% + QLD 29% + QQQM·위성 11% + CASH_EQUIV 10%
- 위성: 개별 2%, 동일 집중그룹 4%, 별도 총량 상한 없음
- 자동 주문: OFF
- 실제 수량 권위: 최신 DecisionPacket의 검증된 canonical `plan_id/hash`
- DB schema와 사용자 승인 관문: 변경 없음

## 5. 회귀 계약

회귀검사는 정적 위험노출 목표가 현재 v2 Green과 현금을 사용하고, 독립 방법론의
SHA-256이 `config.py` 및 자동 임계표와 일치하며, 현재 정책 포트폴리오·Hard Cap·현금·
MAIN1 경계 문장이 빠지지 않는지 확인한다. 실제 시장·보유 수치는 문서에 고정하지 않고
질문 시점 DecisionPacket에서 다시 계산한다.

## 6. 완료 검증

- Python 288개 compile
- 비-live 회귀 1,216 passed / 17 deselected
- 방법론 정규화 UTF-8/LF SHA-256과 코드·자동 임계표 일치
- 정적 v2 Green 목표: CASH_EQUIV 10%, 나스닥 정책 프록시 69%, QQQM 미등록 경고 없음
- `git diff --check` 통과
- 실패했던 2026-08-28 09:03 수집 뒤 11:24 수동 복구와 11:36 실제 예약 수집에서
  포트폴리오 12/12·레짐·정책 단계 정상 완료, missing 0·fallback 0, 예약 종료코드 0
- 최종 실운용 건강상태: OK 114 / WARN 3 / FAIL 0
- 실제 MCP live: 읽기 전용 도구 11개, 2026-08-28 packet/session 결속, 생산
  `adaptive_growth_v2`, 단계 `M1_POLICY_TRANSITION_LIVE`, 데이터 품질 `ok`, 동일 세션
  전략 권위 조회 정상
- execution 일지 주·월·분기 각 1개가 `TRUNCATED`여도 계산 정책
  `CONTINUE_WITH_DECISION_PACKET`과 DecisionPacket 권위 유지
