# Phase 56 — 동일 스냅샷 매매 대안 비교와 검증 표시

상태: 구현 완료. MCP 도구 수는 11개를 유지하며 전략·밴드·DB·실제 주문 권한은
변경하지 않는다.

## 목적

이전 답변의 CTA안과 다음 답변의 QQQM안을 서로 다른 packet/plan에서 빼서 비교하면
계보 혼합이 된다. Phase 56은 같은 매도 조건과 동결 입력에서 두 목적지를 동시에
계산하고 결과 전체를 하나의 canonical comparison plan으로 봉인한다.

## 계약

- `chronos_plan_paired_rebalance`의 선택 입력
  `comparison_destination_ticker`를 사용한다.
- 결과 종류는 `PAIRED_REBALANCE_COMPARISON`이다.
- `alternatives`에는 각 목적지의 정수 수량·수수료·잔여현금·사후비중·정책 정렬을
  담는다.
- `shared_source_sale`은 공통 매도 수량·대금·FIFO 가상세금 근거를 한 번만 정한다.
- `deltas_vs_first`는 로컬 계산기가 수수료·잔여현금·매수대금·비중변화 차이를
  계산한다. AI 자체 산술은 금지한다.
- 상위 `orders`는 비어 있고 `selected_alternative=None`이다. 비교는 선택이나 주문이
  아니다.
- 어느 대안이라도 stale·차단·입력 부족이면 완성된 다른 대안의 부분 수량까지
  제거하고 비교 전체를 보류한다.
- 상위 비교 결과 전체가 하나의 `plan_id`·`plan_hash`를 갖는다.

## 답변 검증 표시

모든 주문형 MCP 결과는 `verification_summary`를 반환한다. AI는
`verification_summary.display_text`를 답변 마지막에 그대로 복사해야 한다.
여기에는 `hash_verified`, `plan_id`, `plan_hash`, `decision_session_id`,
`root_packet_id`가 들어간다. 생략된 답변은 계산이 맞더라도 응답 계약상 불완전하다.

Streamlit ASK도 비교 자연어와 후속 `CTA 대신 QQQM`을 같은 매매 세션에 결속하며,
로컬 결과에 plan hash 검증을 표시한다.
