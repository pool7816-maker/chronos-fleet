# Phase 37 — 투자 방법론 마이그레이션 전수 감사

> 감사일: 2026-08-01
> 원문: `G:\내 드라이브\투자_방법론_버전_업데이트.txt`
> 원문 SHA-256: `218FFD47677CF892D2E325F1DDD0F9488BF30895A0CE27C196E35412FA68A033`
> 범위: 원문 157행 전체 + 현재 config/판정/action/ASK/운영 DB/테스트 대조

## 1. 결론

원문은 새로운 미적용 전략서라기보다 2026-05-01·05-22·05-26·05-27에
도입된 Phase 12~13 변경 이력이다. 현재 master에는 임계값·판정·화면·AI
컨텍스트의 대부분이 이미 존재한다. 따라서 전략 비중과 임계값을 다시
마이그레이션하지 않았다.

다만 판정 결과가 실제 `action_items`와 ASK 결정론적 주문 계산에 연결되지 않은
집행 공백을 확인했다. 이번 Phase 37은 수치를 바꾸지 않고 아래 배선만 복구한다.

- Crisis Type 3: MDD -30% 해제 전 위험자산 BUY 제거, 월 적립 100% SGOV 파킹
- Crisis Type 2: 추상 매도 대신 실제 보유한 GLD/TLT/EDV 후보 우선 지정,
  QQQ 선발대 집행 후 Green+SMA20 회복 시 본대 1차 3일 대기 단축
- §4-2 SKEW: QLD 신규 매수 차단, 월 적립 50% SGOV 파킹, QLD 1차 추세선
  SMA60→SMA20 강화
- §4-3 VIX+MOVE: 신규 발동 시 QLD 현 비중 50%를 한 번만 축소, 유지 중 중복매도
  금지, 월 적립 100% SGOV 파킹, MDD 전시 룰 우선
- 골든 시그널: 평범한 QQQ/QLD BUY를 SGOV 통합 풀 50%→QLD 지시로 대체
- Layer 0 경계 컷로스: 계산된 25/15 목표가 action/dashboard/ASK에서도
  30/20으로 되돌아가지 않도록 단일화
- ASK: `BLOCKED_STRATEGY`를 데이터 차단과 같은 상위 강제 결론으로 취급

자동 주문·자동 매도·자동 입금은 추가하지 않았다. 결과는 여전히 사령관이
검토하는 주문 준비 정보다.

## 2. 조항별 대조

| 원문 조항 | 기존 상태 | 감사 후 상태 | 판정 |
|---|---|---|---|
| Composite Z QLD 사전 캡 | config/분석/대시보드 가동 | 변경 없음 | 적용됨, 원백테 재현자료 없음 |
| Annex D Layer 0/1·4단계 | 수집·판정·로그·화면 가동 | 변경 없음 | 적용됨 |
| 컷로스 평시 30/20 ↔ 경계 25/15 | 판정값은 정확, action/UI 일부 30/20 고정 | 판정 목표값을 모든 소비처가 사용 | 보완 |
| VIX 단독 자동매도 금지 | VIX 기상도는 BUY 보류/WATCH 중심 | 변경 없음 | 정합 |
| §4-2 SKEW Divergence | 판정·표시는 존재 | QLD BUY/적립/컷로스에 강제 | 보완 |
| §4-3 VIX+MOVE | 상태·표시는 존재 | 1회 축소+파킹+우선순위 강제 | 보완 |
| §2-A 70/30 | 후보 계산·ASK 정수 수량 가동 | 방어 게이트 뒤에서만 실행 | 보완 |
| Crisis Type 1/2/3 | 분류·표시는 존재 | Type2 매도·본대 가속과 Type3 보류 강제 | 보완 |
| 골든 시그널 | 판정·표시는 존재 | SGOV 풀 50% QLD 지시로 강제 | 보완 |
| AI 답변 | 컨텍스트는 수신 | 일반 질문도 전략 차단문을 최상단 고정 | 보완 |

## 3. 증거 감사

### 3.1 재현 가능한 근거

- 현재 config, 판정 함수, action 합성, ASK 주문 계산과 회귀 테스트
- 운영 DB에 ICSA, NFCI_LEVERAGE, INDEED_POSTINGS, VIX3M,
  VIX_TERM_RATIO, SKEW, MOVE, QQQ_SPY_30D_CHANGE 데이터가 존재함
- Git 이력상 Phase 12/13 도입 커밋과 후속 경화 이력이 존재함

### 3.2 재현 불가능한 근거

원문이 출처로 적은 `whipsaw_validation/`과 `whipsaw_validation_v3/` 폴더,
원시 입력 manifest, 실행 코드, 기간별 거래 원장, 비용 가정이 저장소와 Drive에서
발견되지 않았다. 그러므로 원문의 수익률·Sharpe·MDD·오탐률 수치는 현재 코드로
독립 재현되지 않는다. 숫자를 거짓으로 재인증하지 않고 **legacy evidence**로
분류한다.

원문 31행의 “Layer 0 네 지표 모두 FRED이며 2000년 이전 데이터 확보 가능” 주장도
그대로 성립하지 않는다.

- Indeed Job Postings(FRED IHLIDXUS)는 2020년부터다:
  https://fred.stlouisfed.org/series/IHLIDXUS
- Cboe VIX3M의 최초 값은 2009년 9월이며 FRED 계열이 아니다:
  https://cdn.cboe.com/api/global/us_indices/governance/Volatility_Index_Methodology_Selected_SPX_Target_Expected_Volatility_Term_Indices.pdf
- NFCI Leverage는 1971년부터 제공된다:
  https://fred.stlouisfed.org/data/NFCILEVERAGE

따라서 “30년 Layer 0 백테스트”가 있었다면 Indeed/VIX3M을 대체한 proxy 또는
부분기간 설계가 있었어야 한다. 그 정의가 없는 현재 상태에서는 숫자만으로
임계값을 재최적화하면 안 된다.

## 4. 변경하지 않은 항목과 이유

- 70/30 비율, Crisis 임계, SKEW/VIX/MOVE 임계, 30/20·25/15 컷로스 수치:
  원백테 입력과 거래 원장이 없어 재최적화하지 않음
- Bubble Stage B의 rotation 부호와 부분 5년 창: 기존 Google Apps Script 호환과
  과거 보정에 연결된 모델 사양이므로 원근거 회수 전 변경 금지
- 자산 비중·밴드: Phase 35의 90관측·룰별 5에피소드 관문 전 변경 금지

## 5. 운영 계약

1. 데이터/보유/판정 게이트가 먼저다.
2. 그 다음 전략 게이트(Type3, §4-2, §4-3, 모래시계, 전시 우선순위)를 적용한다.
3. 월 적립은 남은 위험예산에만 Step 0→Step 1 70/30을 적용하고, 방어분은
   별도 `STRATEGY_PARK` SGOV 주문으로 표시한다.
4. SGOV 가격이 없어 정수 수량을 만들지 못하면 파킹을 완료로 위장하지 않고
   `REVIEW_REQUIRED_PARKING`으로 남긴다.
5. VIX+MOVE 절반 축소는 전환일 1회만 생성한다. 상태 유지 중 반복 반감하지 않는다.
6. Type 3 매도는 유지하되 신규 위험자산 BUY는 -30% 해제 전 만들지 않는다.

## 6. 남은 증거 회수

사령관이 원본 `whipsaw_validation*` 폴더 또는 백테스트 산출물 묶음을 보유했다면
저장소 밖 원본을 보존한 채 manifest/SHA를 만들고, 기간·가격형식·비용·proxy·
신호 시차를 확인한 후 재실행한다. 회수하지 못하면 현재 임계값은 “기존 승인값”으로
운용하되, 원문 성과 숫자를 신규 변경의 근거로 재사용하지 않는다.

## 7. 롤백

Phase 37은 DB migration과 전략 수치 변경이 없다. 문제 발생 시 해당 Git 커밋을
되돌리면 되며 운영 DB 복원은 필요 없다. 롤백 시 Type3/§4-2/§4-3/골든 신호는
다시 표시 전용으로 후퇴하므로 ASK에서 수동 보류가 필요하다.

최종 검증: Python 182파일 compile, pytest `848 passed / 17 deselected`.
