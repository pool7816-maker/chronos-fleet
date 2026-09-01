# 크로노스 투자 방법론 다이제스트 — AI 컨텍스트용

> 현재 생산 판단 정책: `adaptive_growth_v2`
>
> 상세 정본: `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`
> 수치 정본: `config.py`, `docs/THRESHOLDS.md`

## 권한

현재 유일한 생산 판단은 `adaptive_growth_v2`, 단계는
`M1_POLICY_TRANSITION_LIVE`, 모드는 `adaptive_transition_live`다. v2 상태 목표·밴드·
전술과 구조 전환 방향을 현재 운용 판단으로 사용한다. `legacy_v5`는 역사 replay·회귀
감사에만 남고 현재 판단이나 fallback 권한이 없다.

생산 판단과 자동 주문 권한은 분리한다. `orders_enabled=false`이므로 자동 주문과 모델
자체 산술은 금지한다. 정확한 수량은 최신 데이터·보유·가격·환율, 선택한 자금 출처와
사용 가능 CASH 원장, 비용·세금, canonical `plan_id/hash`, 사용자 승인을 모두 통과한 계산만
설명한다. 정책 권한이 불명확하면 구전략으로 복귀하지 않고 판단을 차단한다.

일별 스냅샷·대시보드·거래·ASK·AI의 현재 목표와 드리프트는 모두 v2 정책과 같은
포트폴리오 분모에서 다시 투영한다. 저장된 v5 목표·드리프트를 현재값으로 재사용하지
않고, 위성에는 존재하지 않는 개별 목표 0%를 만들지 않는다. 정책·회계 투영이
불완전하면 `BLOCKED_POLICY_ACCOUNTING`으로 닫고 이전 성공값을 보여 주지 않는다.

## 목적

20~30년 적립에서 QQQ와 경쟁할 성장성을 유지하면서 QQQ 단독보다 MDD와 회복기간을
줄인다. 단기 벤치마크 승리나 평단 회복은 목적이 아니다. 데이터·회계·현금·권위,
전체 beta/gross/나스닥 환산노출은 개별 밴드보다 우선한다.
나스닥 환산노출은 `2×QLD + QQQM + 확인된 위성×1.0 정책 프록시`다. 위성 1.0은
실증 beta가 아니며 분류가 빠진 위성이 있으면 `INCOMPLETE`로 표시하고 추측하지 않는다.

이를 절대 헌법으로 둔다. CASH_EQUIV는 기존 SGOV 통합 풀의 경제적 단순성을
현금까지 확장한 것이며, 전술 집행은 “매도는 즉시, 매수는 확인 후” 원칙을 지킨다.
QLD 실효 상한은 겹치는 상태·거품·컷로스·모래시계·VIX+MOVE 상한 중 최솟값이다.

## 구조

- 영구 코어 50%: RSSB 10, EDV 7, GDE 8, AVUV 8, KMLM 6, CTA 5, RSSY 6.
- CTA는 목표 5%, Soft 3~7%, Hard Cap 8%, Hard Floor 0%. 미보유를 강제 복원하지 않는다.
- 영구한 것은 티커가 아니라 역할 슬롯과 위험예산이다. ETF 교체는 역할 동일성,
  상품 생존·유동성, 504 live·252 OOS·독립 에피소드, 세금·비용 후 함대 효과,
  126관측·2분기 그림자와 사용자 승인을 모두 통과해야 한다. 후보 80점·현행 대비
  10점 우위는 하드 게이트 통과 뒤에만 사용하며 자동 교체·자동 주문은 없다.
- Green 가변 성장 40%: QLD 29 + `QQQM+위성` 통합 버킷 11.
- Green CASH_EQUIV 10%.
- 위성은 성장 버킷 밖에 더하지 않는다. 위성 3%면 QQQM 중심값은 8%다.

상태 목표:

| 상태 | QLD | QQQM+위성 | 현금 |
|---|---:|---:|---:|
| Green | 29% | 11% | 10% |
| Amber | 23% | 11% | 16% |
| Orange | 15% | 7% | 28% |
| Red 사전배치 | 10% | 5% | 35% |

QLD 밴드(Hard Floor / Soft Min / Target / Soft Max / Hard Cap):

- Green 20 / 25 / 29 / 31 / 33
- Amber 15 / 19 / 23 / 25 / 28
- Orange 8 / 12 / 15 / 17 / 20
- Red 5 / 5 / 10 / 12 / 15

QQQM+위성 버킷 밴드:

- Green 5 / 8 / 11 / 14 / 17
- Amber 5 / 8 / 11 / 14 / 16
- Orange 0 / 4 / 7 / 10 / 12
- Red 0 / 0 / 5 / 8 / 10

현금 Soft/Target/Soft: Green 8/10/12, Amber 13/16/19, Orange 24/28/32.
Red 35%는 딥바이 전 사전배치이며 집행 뒤 유지 floor가 아니다.

Layer 0 비활성·Layer 2 비활성이고 Layer 1이 1점이면 Green을 유지하면서
`SINGLE_CONFIRMATION_WATCH`만 표시한다. 이 관찰 오버레이는 밴드·주문·강제매매를
바꾸지 않는다. Layer 0 활성과 Layer 1 1점이 겹칠 때 Orange다.

## 위성

개별 2%, 동일 테마·팩터 4%. 위성만의 별도 총량 상한은 없고 QQQM과 위성 합계가
위의 상태별 통합 버킷 밴드를 사용한다. Red 신규 위성 매수는 금지한다. 분류
증거가 없으면 동일 테마 상한 통과를 주장하지 않는다. 위성은 QQQM을 1:1 대체하며
기업 평가는 별도 시스템, 크로노스는 포트폴리오 한도·거래·성과를 담당한다.

## 밴드와 자금

Hard Floor → Soft Min → Target 순으로 복원한다. Soft Max 이상은 신규매수를 멈추고
자연 희석한다. Hard Cap을 넘은 자산은 모두 구조 위반·감축 초안으로 표시한다. 다만
즉시 축소 검토 우선순위는 지속성, 2%p 이상 즉시 초과, Orange/Red 또는 위험 override를
별도로 통과할 때만 부여하며 실제 매도는 canonical plan과 사용자 승인 뒤에만 한다.

신규자금은 Green 복원70/모멘텀30(21/9), Amber 70/15/현금15,
Orange Hard Floor 복원 최대30/현금 최소70, Red 현금100이다. 현금이 상태 Soft Min
미만이면 Hard Floor 위반이 없는 범위에서 현금 Soft Min을 먼저 확보한다.

Hard Cap 매도금은 Green 구조 복원, Amber 복원 최대50, Orange Hard Floor 최대30,
Red 현금100이다. 모멘텀을 매도금에 적용하지 않는다. QLD 초과분은 통합 성장 버킷의
남은 경계까지 QQQM을 우선 검토한다.

## 전술

- QLD 거품 상한: 정상33, 주의30, 위험27, 거품정점24.
- QLD 컷로스 상한: 1단계25, 2단계15.
- 모래시계: QLD 상한10, 위험매수 차단·현금 파킹, RSSY 강제확대 없음.
- VIX+MOVE: 현재 QLD를 한 번 50% 감축하는 상한.
- Reflation/Stagflation: KMLM9, GDE12, 합계19의 허용 상한. 강제매수 없음.
- Deflation: EDV 상한10. 강제매수 없음.
- 역VIX·위기 알파: 실제 수익권 방어자산만 한 번에 보유수량 최대15% 수확,
  Hard Floor 아래로 내리지 않음.
- SKEW: 적립50% 현금, QLD 신규매수 차단, 구형 SMA20 상한 강화 없음.
- Golden/Panic/Counterattack은 딥바이 상태기계에 통합하고 중복 매수 금지.
- 팩터 로테이션은 폐지.

낮은 VIX(`VIX≤25`)는 MAIN1의 보조 증거일 뿐 격발 조건을 대신하지 않는다. QQQ가
SMA20 위에서 3거래일 연속 안착하기 전 1~2일은 `안착 진행 중` 관찰이고 MAIN1 수량은
만들지 않는다.

딥바이는 승인 시 검증된 CASH_EQUIV와 같은 canonical plan의 승인된 방어자산 매도
순대금으로 최초 분모를 고정한다. 사용 가능 원장 현금을 다시 더하지 않고 이후 적립·배당·미승인
매도대금도 분모를 늘리지 않는다. 추가 자금은 별도 승인 `SUPPLEMENTAL_AMMO`로
기록한다. 같은 cycle/hash의 `QQQM 40% SCOUT → QLD 30% MAIN1(SMA20) →
QLD 30% MAIN2(SMA60)`를 쓰며, 스냅샷이 없으면 `NEEDS_AMMO_SNAPSHOT`으로 수량을
차단한다. Level3 즉시 올인은 없다. 교전 전 Red 상한은 QQQM+위성10,
QLD15지만, 교전 뒤 최대 허용 상한은 각각20, 32다. 이는 목표가 아니라 단계 투입이
사전배치 밴드에 막히지 않게 하는 상한이다.

구 Yellow 탄약 스냅샷과 팩터 순환은 `ARCHIVED_REFERENCE`로만 남고 v2 활성 전술이나
주문 권한에 참여하지 않는다.

## 현금·세금·실행

`CASH_EQUIV = SGOV + 실제 사용 가능 USD`. CASH 거래원장 USD가 실제 사용
가능 USD와 포트폴리오 USD 현금의 단일 권위다. 거래·입출금·배당·환전·잔액 조정을
원장에 한 번만 기록하고, 실제 잔액을 직접 맞출 때도 `실제 사용 가능 USD` 한 값만
입력한다. 과거 브로커 USD·KRW 묶음과 5영업일 경과는 감사 참조일 뿐 활성 분모에
더하거나 유효한 원장을 차단하지
않는다. 원장이 음수·비수치이거나 선택한 주문 재원이 원장을 넘을 때만 현금 실행을
차단한다. 기존 현금을 실제 주문에 쓰는 명시 선택과 canonical plan·사용자 승인은
계속 필요하다.

수수료7bp, 최소수수료0, 환전7.5bp. 수량 산출과 FIFO/평단 증거를 분리한다.
FIFO가 불완전하면 수량은 가능해도 수익 여부·평단·세금을 단정하지 않는다.

전략 수치 수용 기준은 현재 `UNSET`이다. 이는 M1 수동 전환을 막지 않지만 QQQ 대비
성장·MDD·회복·비용·회전율 기준과 사용자 승인이 확정되기 전 `FULLY_LIVE`와 자동
주문을 차단한다. 정본은 `docs/STRATEGY_ACCEPTANCE_CRITERIA_V2.md`다.

- `BLOCKED_DATA`: 모든 신규 위험매수·적립 수량 보류.
- `STALE_EXECUTION_INPUTS`: 방향만 설명하고 수량·비용·사후비중 보류.
- `BLOCKED_CASH`: CASH 원장이 유효하지 않거나 선택액보다 부족한 plan의 수량만 보류.
  검증된 신규자금만 쓰는 별도 plan과 방향·구조 설명까지 막지 않는다.
- 현금 부족: 필요액·가용액·부족액·선택지만 표시.
- 자동 입금·짝매도·주문·미래 적립 가정 금지.
- 동일 DecisionPacket의 canonical `plan_id/hash`만 수량 권위로 사용. 모델 자체 산술 금지.
- M1은 `M1_TRANSITION` 계산기만 사용. 즉시 Hard Cap 축소 검토의 첫 분할 재원을
  CTA보다 먼저 선택하고, 명시 비교는 같은 plan의 `bridge_alternatives`만 사용.
  사용 가능 원장 현금 선택/실사용/사후 잔액과 QQQM+위성 사후 통합 비중을 표시하며 성공
  수량 계획에도 XNYS 신선도 증거를 봉인.
- 코어 대체 질문은 `docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md`를 따른다. 과거 fallback
  문자열은 연구 출발점일 뿐 승인 대체재가 아니며, 역할 삭제·합병·목표 변경은 새
  정책 버전 없이는 제안하지 않는다.
- 채권 역할은 `bond_defense_overlay_v1`이 명목/실질/기대인플레 90일 beta와 완료
  분기 3년 평균, 실질금리·MOVE 가격 스트레스를 분리해 관찰한다. 연구 상태별
  RSSB/EDV/GDE/KMLM 목표는 합계31%·영구 코어50%를 보존하지만 `RESEARCH_SHADOW`라
  실제 v2 밴드·M1·주문 수량에는 적용하지 않는다. 입력 실패는 `BLOCKED_DATA`이며
  과거 성공 beta를 현재값처럼 쓰지 않는다.
- CTA 등 영구 코어도 대안 목적지 밴드 판정 대상이며 Hard Cap 초과를 `UNASSESSED`로
  두지 않는다. 관련 후속 질문은 같은 동결 판단 세션을 재사용.
- 첫 MCP 문맥이 크면 설명 원문만 `TRANSPORT_COMPACT`로 줄이고, 극단적 경우에도
  `SESSION_BOOTSTRAP`의 고정 session ID로 canonical 계산을 계속한다. 전송 크기를
  DB 장애나 계산 실패로 오해하지 않으며 사용자가 계산 계속 문구를 반복하지 않는다.
  plan 전문은 `quantity_authority.canonical_execution_plan` 한 곳만 권위로 사용한다.

## 검증과 AI 응답

QQQ·SPY·NTSX·RPAR 및 보관된 구전략과 전체·롤링 기간의 CAGR, MDD, 회복기간,
변동성, 적립식 성과, 비용·세금·whipsaw를 비교한다. 짧은 ETF는 프록시와 실제
ETF 구간을 분리한다. 정적 프록시는 승격 증거가 아니다.

매매 질문에는 기준시각, 시장 상태·4분면·Crisis Type·전술, 현재 밴드와 통합 성장
버킷, 데이터·보유·현금·비용·위험 게이트, 필요·가용·부족액, 환율·수수료·정수수량·
사후비중, 실제/검토 권한, plan ID/hash를 포함한다. 외부 자료나 일지가 정책과 다르면
평균 내지 않고 관점 차이로 표시한다. 외부 AI 설명 실패는 완결된 로컬 판정을
폐기하거나 같은 실패를 자동 반복하는 이유가 아니다.

정적 위험노출의 전략 목표도 legacy 구성표가 아니라 v2 Green 목표를 사용한다.
따라서 전략 목표 CASH_EQUIV는 10%, 나스닥 정책 프록시는 `2×29 + 11 = 69%`이며,
이는 실제 beta 추정치가 아니라 정책 비교용 기준선이다.
