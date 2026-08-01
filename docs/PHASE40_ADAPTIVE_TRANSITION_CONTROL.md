# Phase 40 — adaptive 전환 제어 시작

## 결론

`adaptive_growth_v1`의 전환 작업은 시작했지만 실제 매매와 생산 승격은 계속
잠근다. 현재 생산은 `legacy_v5`다. 사용자가 먼저 CTA/QQQM을 임의 매매해야
전환안을 볼 수 있던 순환 조건을 제거하고, 다음 순서로 분리했다.

1. **M0 입력·증거 준비**: 데이터 품질, 보유, 현금, 결제가능액, 회계 분모 대사
2. **M1 검토용 구조 전환안**: CTA/QUAL/QQQM/코어 Floor/QLD Cap/CASH_EQUIV의
   필요한 방향과 추정 금액만 계산
3. **M2 실제 구조 확인**: 별도 승인·실제 체결 뒤 구조 조건을 다시 검증

따라서 CTA≤5%·QQQM 전환선은 M1 초안을 만드는 선행조건이 아니라 M2의
사후 확인조건이다.

## 안전 계약

- 전환안은 `review_only=true`, `orders_enabled=false`, `orders=[]`다.
- 수량·주문·자동 매매·DB 자동 승격을 만들지 않는다.
- 검토용 매수 필요액, 전환 매도 조달액, 결제가능 현금, 비용 전 부족액과
  `NEEDS_FUNDING_SOURCE`를 함께 계산한다. 비용 확인 전 금액은 pre-cost다.
- QQQM 초기 8% 전환선은 Orange 7.5%, Red 5% 상태 목표와 충돌하지 않도록
  `min(8%, 현재 상태 목표)`로 평가한다.
- 일일 M0 기록은 승인·검증 증거를 덮어쓰지 않고 최신 운영 진단과 전환안만
  별도 키로 갱신한다.

## ASK 권한 전환

ASK는 고정 문구가 아니라 매 질문 시 최신 정책 스냅샷과 migration 상태로
생산 권한을 다시 계산한다. 다음이 모두 참일 때만 `adaptive_growth_v1`을 생산
정책으로 본다.

- phase = `FULLY_LIVE`
- structure/momentum/execution/fully_live 플래그 모두 true
- 정책 스냅샷 mode = `adaptive_live`
- 정책 스냅샷 orders_enabled = true
- 정책 버전 일치

하나라도 불일치하면 `legacy_v5`로 fail-closed한다. 따라서 향후 정상 승격 뒤에는
다음 질문부터 새 전략 기준으로 답하고, 승격 미완료·상태 불일치·롤백 시에는
기존 전략으로 답한다.

## 현재 사용자 입력

최신 권위 포트폴리오 날짜와 같은 기준일로 다음 세 값을 수동 입력 허브에 한 번
입력해야 한다.

- 브로커 USD 현금
- 브로커 KRW 현금
- 결제완료·주문가능 USD

입력 후 다음 정기 수집이 전환안을 자동 재계산한다. 이 입력도 실매매나 생산
승격을 자동 실행하지 않는다.

## 검증

- Python 185파일 compile
- pytest `-m "not live_api"`: **882 passed / 17 deselected**
