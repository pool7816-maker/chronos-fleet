# 크로노스 함대 — 개발·운용 인수인계서 v2026.08.02

> 전면 재작성일: 2026-08-02 KST
>
> 코드 기준: 2026-08-22 Phase 61 채권 방어 레짐 연구 그림자까지 감사
>
> 운영 데이터 기준: 2026-08-14 22:36 KST 공용 DB 읽기 전용 건강검사
>
> 문서 성격: 상세 투자방법론과 실제 주문 권한·데이터·DB·운영 계약을 잇는 최상위 안내서

이 문서는 이전 인수인계서에 새 기록을 덧붙인 개정판이 아니다. 2026-07-19판
5,689줄 전체의 제목·본문·코드 덤프·완료 기록을 다시 분류하고, 현재 코드와
공용 DB 및 Phase 31~44 설계서를 대조해 새 전략 중심으로 다시 쓴 문서다.

과거 세부 이력은 Git과 `docs/PHASE*.md`에 보존한다. 이 문서에는 지금도 유효한
계약, 현재와 목적지의 차이, 안전하게 목적지로 이동하는 방법만 남긴다.

---

## 0. 가장 먼저 읽을 결론

### 0.1 지금 실제로 작동하는 것

| 구분 | 현재 상태 | 의미 |
|---|---|---|
| 실제 생산 정책 | `legacy_v5` | 오늘의 매매 판단과 실제 주문 게이트의 권위 |
| 장기 목적지 | `adaptive_growth_v2` | 영구 코어 50% + Green 성장 40% + 현금 10% |
| 후보 단계 | `M0_DESIGN_SHADOW` | 계산·표시·검토만 허용, 주문과 자동 승격 금지 |
| 후보 주문 권한 | OFF | 후보 밴드 이탈이 곧 주문 지시라는 뜻이 아님 |
| 시장·전술·건강 | 동적 | 현재 전황 또는 최신 DecisionPacket이 권위 |
| 실제 실행 게이트·지시 | 동적 | 생산 정책과 질문 시점 데이터로 다시 계산 |
| 실제 자금 상태 | 동적 | 필요액·결제가능 현금·부족액·비용을 패킷에서 함께 확인 |
| 전환 정렬 | 동적 | 생산 지시와 목적지 밴드의 질문 시점 비교 |
| 목적지 계산기 | Phase 57 그림자 | QQQM+위성 통합 밴드·적립·Hard Cap·40·30·30 MDD, 주문 권한 없음 |
| 채권 역할 판정 | Phase 61 연구 그림자 | 명목/실질/기대인플레 beta와 듀레이션 스트레스, 주문 권한 없음 |

### 0.2 해석 원칙

1. **오늘의 실제 주문**은 `legacy_v5`와 실행 게이트가 결정한다.
2. **장기 방향**은 `adaptive_growth_v2`가 결정한다.
3. 둘이 같은 방향이면 전환 정렬, 반대면 전환 비정렬로 표시한다.
4. 비정렬은 현행 지시를 자동 취소하지도, 후보 주문을 자동 만들지도 않는다.
5. AI는 반드시 `현재 실제 판단 → 새 전략 전환 방향 → 충돌과 다음 승인 단계`
   순서로 답한다.
6. 후보가 모든 승격 관문을 통과하면 같은 화면과 AI의 실제 권위가
   `adaptive_growth_v2`로 바뀐다. 그전에는 절대 바뀐 척하지 않는다.

### 0.3 지금 사용자에게 필요한 일

- 마지막 브로커 대사는 한 번의 저장으로 CASH 원장·포트폴리오·정책·ASK에 동시에
  반영됐다. 같은 차이를 현금 입금으로 다시 입력하지 않는다. 현금 사건 또는 화면이
  안내하는 5영업일 재확인 때만 갱신한다.
- 생산 정책의 매수 후보가 `NEEDS_FUNDING_SOURCE`이면 신규 적립, 승인된 짝매도,
  다음 적립까지 대기 중 하나를 사용자가 선택한다. 시스템은 자금을 임의로 만들거나
  자동 매도하지 않는다. 정확한 현재 수치는 최신 DecisionPacket을 확인한다.
- 새 전략 전환 매매는 아직 하지 않는다. CTA는 코어 목표 5%·Hard Cap 8%·Hard
  Floor 0%이며, QQQM은 위성과 합친 성장 버킷으로 판단한다. M1 검토안의 실제
  체결 뒤 M2에서 구조를 확인한다.
- 주문 비용은 매매 7bp, 최소 USD 0, 환전 7.5bp로 사용자가 확정했고 2026-08-11
  운영 DB 저장을 재확인했다. 위험헌법은
  MDD 전술 사다리, 계좌 외 비상생활비, 유동적 적립, 은퇴 전 인출 없음,
  beta·총노출·나스닥 관찰 전용이며 같은 날 의미 모드로 저장됐다. 값이 바뀔 때만
  다시 저장하고 최신 DecisionPacket에서 적용 여부를 확인한다.
- 새 전략 계산기는 구현됐지만 실제 주문 권한은 여전히 OFF다. ASK 목적지 그림자안은
  현재 주문이 아니며 생산 `legacy_v5` 실행안과 분리해서 읽는다.
- 주문형 ASK의 수량·비용·세금·사후비중·정렬은 로컬 계산이 완결 권위다. 기본
  질문은 Codex를 호출하지 않으며, 사용자가 심층 해설을 명시할 때만 단일 호출한다.
  실패해도 로컬 본문은 유지되고 동일 조건 자동 재시도는 하지 않는다.
- Phase 55에서 파킹 비중 0인 미사용 SGOV가 월 적립을 stale로 막던 오류를 제거했다.
  실제 배정 종목만 신선도를 검사하고, 차단 원인은 `stale_inputs`로 그대로 공개한다.
  adaptive 그림자·M1·딥바이에 저장 비용을 적용했으며 MDD·초기 탄약·선발대 체결·
  이평선 확인과 운용 전제를 canonical plan에 결속했다. 전략·밴드·권한은 그대로다.
- Phase 56에서 같은 QLD 매도의 CTA·QQQM 목적지를 동일 동결 입력으로 동시에
  계산하고 하나의 comparison plan/hash로 봉인한다. 대안별 수량·비용·잔여현금·
  정렬과 로컬 차이만 비교하며 한쪽이 stale이면 전부 보류한다. 모든 주문형 MCP
  답변에는 `hash_verified=true`를 포함한 검증 전문을 표시한다.

---

## 1. 문서와 정책의 권위

### 1.1 정본 우선순위

충돌 시 다음 순서로 판단한다.

1. 실행 코드와 버전 정책(`config.py`, 판정·게이트 모듈)
2. 공용 DB의 최신 권위 스냅샷과 migration 상태
3. `docs/THRESHOLDS.md` — 코드에서 자동 생성된 수치 임계 정본
4. `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` — 신전략 투자 논리·전략·전술의 상세 정본
5. 이 인수인계서 — 구현 상태·권한·DB·운영 계약의 정본
6. `docs/METHODOLOGY_DIGEST.md` — AI 주입용 신전략 압축본
7. Phase 설계서와 연구 보고서 — 결정 근거와 이력
8. 투자 일지·외부 AI 의견 — 독립 참고자료

일지나 외부 의견이 시스템과 다르면 평균 내거나 섞지 않고 `⚖️ 관점 차이`로
병기한다. 전략·밴드·주문·한도를 실제로 바꾸려면 코드 정본과 승격 절차를 바꿔야
한다.

### 1.2 수치와 설명을 분리하는 이유

이 문서는 장기간 읽을 수 있는 구조와 계약을 설명한다. 자주 바뀌는 임계값을
중복 기재하면 코드와 문서가 쉽게 어긋난다. 따라서 다음을 지킨다.

- 새 전략의 정책 비중·밴드는 버전 계약이므로 이 문서에도 명시한다.
- 현행 세부 격발 수치는 `docs/THRESHOLDS.md`를 정본으로 삼는다.
- 현재 시장·보유·현금 값에는 반드시 기준일을 붙인다.
- 과거 화면 수치나 완료 당시 테스트 수를 현재값처럼 재사용하지 않는다.

### 1.3 새 방법론 원천 봉인

`adaptive_growth_v2`의 승인된 정본은 다음 파일 하나다.

| 항목 | 봉인값 |
|---|---|
| 원천 | `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` |
| 정규화 UTF-8/LF SHA-256 | `344F1DC2FAA5BDDA66B5AB26CC0819CC41BE266F4E5C233269CD3610C861B666` |
| 핵심 결정 | 코어 50 · QLD 29 · QQQM+위성 11 · 현금 10 |
| 코드 봉인 | `config.py`의 `source_sha256` |

이전 `업데이트 예정 방법론.txt`는 `adaptive_growth_v1`의 역사적 원천으로만
보존한다. 먼저 전달됐던 `투자_방법론_버전_업데이트.txt`는 잘못된 원천이며 이를
기준으로 만든 Phase 37 변경·결론은 철회됐다.

역사 검증값은 `업데이트 예정 방법론.txt` SHA-256
`228614281C0E3BADA773CC06BF91A177A40F14EC108F50DAB03A47DE3E0E7CD7`,
2,648줄·80,989 bytes다. 이는 v1 이력 재현용이며 v2 수치 권위가 아니다.

방법론 원천이 바뀌면 파일 이름만 교체하지 않는다. 새 SHA, 새 정책 버전, 기존
스냅샷 재현 검사, 전환 영향표, 사용자 승인을 함께 남긴 뒤에만 생산 권한 승격을
검토한다. 해시가 맞지 않거나 원천이 둘 이상이면 자동 선택하지 않고 차단한다.

---

## 2. 시스템 개요와 장기 설계 철학

크로노스 함대는 단순 포트폴리오 조회기가 아니다. 다음 네 층을 분리한 개인 투자
운용 시스템이다.

| 층 | 질문 | 산출물 |
|---|---|---|
| 상태 | 지금 시장·데이터·보유가 어떤가 | 현재 전황, 건강 경보, 근거 |
| 전략 | 장기적으로 무엇을 보유할 것인가 | 영구 코어, 상태 가변부, 위성 |
| 전술 | 특정 상황에서 무엇을 겹쳐 적용할 것인가 | 컷로스, 딥바이, 모래시계 등 |
| 집행 | 지금 실제로 주문 가능한가 | 필요액, 현금, 부족액, 비용, 승인 |

장기 목표는 다음과 같다.

- 복수 자산의 역할을 유지하면서 성장 노출을 상태에 맞게 조절한다.
- 영구 코어와 가변부를 분리해 장기 뼈대가 단기 신호에 흔들리지 않게 한다.
- 현금성 자산을 하나의 경제적 풀로 보되 결제가능 현금은 집행 계층에서 분리한다.
- 신호와 주문 가능성을 분리해 데이터 오류나 자금 부족이 주문으로 번지지 않게 한다.
- 연구 결과를 바로 생산 규칙으로 승격하지 않고 OOS·그림자·비용·승인 관문을 둔다.
- 화면 로드는 조회만 하며 수집·쓰기·DDL·백필·네트워크를 일으키지 않는다.

---

## 3. 장기 목적지 — `adaptive_growth_v2`

### 3.1 전체 구조

| 블록 | Green 중심값 | 역할 |
|---|---:|---|
| 영구 코어 | 50% | 상태와 무관한 역할 분산 뼈대 |
| QLD | 29% | 주 성장 엔진 |
| QQQM+위성 통합 성장 버킷 | 11% | 1배수 성장과 제한된 위성 위험예산 |
| CASH_EQUIV | 10% | 평시에도 유지하는 재투입 탄약 |

위성은 11% 밖에 더하는 별도 블록이 아니다. 위성 3%면 QQQM 중심값은 8%다.

### 3.2 영구 코어 50%

| 자산 | 목표 | Soft 밴드 | Hard 밴드 | 역할 |
|---|---:|---:|---:|---|
| RSSB | 10% | 8~12% | 7~14% | 주식·국채 적층 기반 |
| EDV | 7% | 5.5~8.5% | 5~10% | 디플레·침체 완충 |
| GDE | 8% | 6~10% | 5~12% | 주식·금 복합 축 |
| AVUV | 8% | 6~10% | 5~12% | 소형가치 팩터 |
| KMLM | 6% | 4.5~7.5% | 4~9% | 추세추종 |
| CTA | 5% | 3~7% | 0~8% | 다른 추세 체계, 추가 검증 필요 |
| RSSY | 6% | 4.5~7.5% | 4~9% | 주식+선물 캐리 |

CTA는 목표가 있지만 Hard Floor가 0%다. 미보유를 이유로 긴급 복원이나 신규매수를
강제하지 않는다. 영구는 티커가 아니라 역할이며 무결성 실패 시 승인된 대체가 가능하다.

교체는 역할 동일성, 상품 생존·유동성, 504거래일 live·252거래일 OOS·독립
에피소드, 세금·비용 후 함대 효과, 126관측·2분기 그림자와 사용자 승인을 모두
통과해야 한다. 후보 80점·현행 대비 10점 우위는 하드 게이트 통과 뒤에만 사용한다.
구·신 구현체는 전환 중 합산해 같은 역할 밴드로 계산하며 자동 교체·자동 주문은 없다.
상세 정본은 `docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md`다.

### 3.3 상태별 가변 성장·현금 50%

| 상태 | QLD | QQQM+위성 | CASH_EQUIV | 합계 |
|---|---:|---:|---:|---:|
| Green | 29% | 11% | 10% | 50% |
| Amber | 23% | 11% | 16% | 50% |
| Orange | 15% | 7% | 28% | 50% |
| Red 사전배치 | 10% | 5% | 35% | 50% |

QLD 밴드의 Floor/Soft Min/Target/Soft Max/Cap은 Green 20/25/29/31/33,
Amber 15/19/23/25/28, Orange 8/12/15/17/20, Red 5/5/10/12/15다.
QQQM+위성 통합 밴드는 Green 5/8/11/14/17, Amber 5/8/11/14/16,
Orange 0/4/7/10/12, Red 0/0/5/8/10이다.

현금 Soft/목표/Soft는 Green 8/10/12, Amber 13/16/19, Orange 24/28/32다.
Red 35%는 딥바이 전 사전배치이며 교전 뒤 유지할 Hard Floor가 아니다.

### 3.4 위성과 현금

- 위성 개별 2%, 동일 테마·팩터 4%.
- 위성 총량은 Green 6%, Amber 4%, Orange 2%, Red 2%.
- Red 신규 위성 매수 금지.
- `CASH_EQUIV = SGOV + USD 현금 + 환산 KRW 현금`.
- 결제가능 USD는 전략 비중이 아니라 주문 가능액으로 따로 관리.

### 3.5 전술 정규화

QLD 실효 상한은 상태·거품·컷로스·모래시계·VIX+MOVE·전시 상한의 최솟값이다.
거품 상한은 33/30/27/24%, 컷로스는 25/15%, 모래시계는 10%다.
Reflation/Stagflation은 KMLM 9%, GDE 12%, 두 축 합계 19%의 허용 상한일 뿐
강제매수가 아니다. SKEW는 적립 50% 현금과 QLD 신규매수 차단만 유지한다.

딥바이는 최초 탄약 고정 분모의 QQQM 40% 선발대, SMA20 확인 뒤 QLD 30%,
SMA60 확인 뒤 QLD 30%다. Level3 즉시 올인은 없다. 교전 전 Red 상한과 별도로
교전 뒤 QQQM+위성 20%, QLD 32% 최대 허용 상한을 사용한다.

### 3.6 적립 후보

Green은 복원70/모멘텀30(21/9), Amber 70/15/현금15, Orange Hard Floor 최대30/
현금 최소70, Red 현금100이다. 현금이 상태 Soft Min 미만이면 Hard Floor 위반이
없는 범위에서 복원 예산보다 먼저 현금 Soft Min을 확보한다. M0/M1에서는 전부
그림자이며 실제 주문에 연결하지 않는다.

---

## 4. 현재 생산 브리지 — `legacy_v5`

### 4.1 현재 목표 구성

| 자산 | 목표 | 평시 밴드 | 새 전략에서의 위치 |
|---|---:|---:|---|
| QLD | 20% | 15~40% | 가변 성장, Green 목표 29% |
| RSSB | 20% | 16~25% | 영구 코어 목표 10% |
| EDV | 10% | 7~14% | 영구 코어 목표 7% |
| RSSY | 10% | 7~14% | 영구 코어 목표 6% |
| KMLM | 10% | 7~14% | 영구 코어 목표 6% |
| CTA | 10% | 7~14% | 영구 코어 목표 5%, Hard Floor 0% |
| GDE | 10% | 7~14% | 영구 코어 10% |
| AVUV | 10% | 7~14% | 영구 코어 10% |

`PORTFOLIO_TICKERS`는 후보 승격 전까지 이 생산 구성의 SSOT다. 다만 장기
설계의 정본으로 오해하면 안 된다.

### 4.2 현행 우선순위

1. 절대 생존·위성 cap·비히클 무결성
2. 거시 셧다운과 모래시계
3. VIX·공포 제어
4. MDD 전시 교전과 Crisis Type
5. 평시 밴드 복원과 적립

상위 룰은 하위 룰을 덮어쓴다. 실제 행동은 `regime.action_items`와
`strategy_controls`가 합성하며, 전략 화면의 전술 레지스트리는 설명용이다.

### 4.3 현행 적립과 리밸런싱

- Step 0: 평시 Min 미달 자산을 목표까지 먼저 충전한다.
- Step 1: 남은 신규 자금은 최근 1개월 수익률 1위 70%, 2위 30%로 보급한다.
- 전시·데이터 보류·현금 차단에서는 신규 위험자산 수량을 만들지 않는다.
- QLD는 평시 동적 상한까지 Let Run할 수 있다.
- MDD 전시가 시작되면 일반 리밸런싱 매수보다 딥바이 프로토콜이 우선한다.

### 4.4 딥바이와 Crisis Type

- MDD만으로 자동 매수하지 않는다. 보조 조건과 가격 확인을 함께 요구한다.
- 매도는 즉시, 매수는 확인 후라는 시간차를 둔다.
- 선발대는 QQQ 1배수, 본대는 추세 회복과 상태 조건에 따라 QQQ/QLD로 나눈다.
- Type 1 시스템성, Type 2 기술주 단독, Type 3 혼합을 분리한다.
- Type 3에서는 자동 해제 조건 전 위험자산 신규 매수를 막고 SGOV에 파킹한다.
- 골든 시그널은 위기 유형·낙폭·VIX 조건을 모두 요구하며 평시 저VIX만으로
  격발하지 않는다.

세부 임계와 행동 금액은 `docs/THRESHOLDS.md` 및 회귀 테스트가 정본이다.

### 4.5 유지되는 17개 전술

| 분류 | 전술 |
|---|---|
| 공격 전환 | 딥바이, 반격, 골든 시그널, 패닉 해소 |
| 위험 제한 | QLD 컷로스, 거품 제한, 휩소 필터, MOVE 밴드, SKEW 감속 |
| 위기 대응 | 모래시계, VIX+MOVE 복합, 위기 알파 |
| 거시 대응 | 인플레이션 특수 |
| 상대 강도 | 팩터 순환 |
| 수익 보호 | 역VIX 수확 |
| 기록·통제 | Yellow 탄약 스냅샷 |
| 세금 | 상시·연말 TLH |

일부 전술은 새 전략에서 유지·재해석·폐기될 수 있다. 그러나 후보 승격 전에는
현행 생산 행동에 계속 적용된다. AVUV↔QUAL 팩터 순환과 CTA 관련 규칙은 새 구조와
충돌 가능성이 높아 전환 시 명시적으로 재심사한다.

---

## 5. 시장 상태와 4분면

### 5.1 Green / Amber / Orange / Red

Annex D는 세 층을 합성한다.

| 층 | 역할 | 대표 입력 |
|---|---|---|
| Layer 0 | 6~10주 조기경보 | ICSA, NFCI leverage, VIX term, Indeed |
| Layer 1 | 확정판정 | Sahm, HY spread, MOVE, QQQ 120SMA |
| Layer 2 | 최종 가격 훼손 | QQQ 추세·MDD |

현재 코드 계약:

- Green: Layer 0 비활성, Layer 1 신호 없음
- Amber: Layer 0 활성, Layer 1 신호 없음
- Orange: Layer 0 활성 + Layer 1 score 1
- Red: Layer 1 score 2 이상 또는 가격층 훼손

화면은 상태 판정 근거와 구성지표를 펼쳐볼 수 있게 한다. Orange와 Red의 문서
설명이 과거 코드와 어긋났던 부분은 Phase 44에서 코드 기준으로 정정됐다.

### 5.2 경제 4분면

4분면은 성장축과 인플레이션축의 부호로 정한다.

| 4분면 | 성장 | 인플레이션 | 의미 |
|---|---:|---:|---|
| Q1 Reflation | + | + | 인플레 호황 |
| Q2 Goldilocks | + | - | 디스인플레 성장 |
| Q3 Deflation | - | - | 디플레 둔화 |
| Q4 Stagflation | - | + | 스태그플레이션 |

현재 판정은 최신값을 쓰고, 1주·1개월·분기 평균의 일치 여부를 지속성 확인으로
나란히 보여준다. 최신값은 빠르지만 노이즈에 약하고 장기 평균은 느리므로 두
방식을 대체 관계로 보지 않는다.

4분면은 현재 생산에서 정보성이다. 새 전략에서도 동적 cap의 보조·타이브레이커
후보이며, 단독 매수·매도 트리거로 쓰지 않는다.

### 5.3 VIX 시장 기상

- VIX 20 미만: 순항
- 20~26: Layer 0 활성일 때 경계, 아니면 순항 유지
- 26~38: 주의
- 38~48: 태풍
- 48 이상: 비상
- 반격: 선행 VIX 경보와 QQQ 추세 회복 조건을 따로 충족해야 함

VIX 단독 급등은 자동 매도 명령이 아니다. MOVE·Layer 1·MDD 등 선언된 결합
조건이 필요하다.

---

## 6. 주문 권한과 실행 안전

### 6.1 신호와 주문은 다르다

```text
전략 방향
  → 데이터 품질 게이트
  → 권위 보유 스냅샷 게이트
  → 전략 허용 게이트
  → 현금·자금 출처 게이트
  → 비용·환율·정수 수량 계산
  → 사용자 승인
  → 실제 체결 기록
```

방향이 BUY여도 현금이 없으면 `NEEDS_FUNDING_SOURCE`가 된다. 시스템은 매수
의견을 숨기지 않되 주문 가능한 척하지 않는다.

### 6.2 주요 실행 상태

| 상태 | 의미 | AI 행동 |
|---|---|---|
| `READY` | 데이터·보유 판단 가능 | 실제 정책 판단 설명 가능 |
| `BLOCKED_DATA` | 핵심 데이터 불가 | 모든 신규 매수·적립 수량 보류 |
| `HOLD_NEW_BUYS` | 데이터 제한 | 신규 매수만 보류, 기존 상태 설명 |
| `BLOCKED_PORTFOLIO` | 권위 보유 불가 | 비중 기반 지시 보류 |
| `BLOCKED_STRATEGY` | 상위 전략이 불허 | 위험자산 주문 수량 금지 |
| `BLOCKED_CASH` | 음수 현금·미수 대사 실패 | 신규 매수·적립 보류 |
| `NEEDS_FUNDING_SOURCE` | 현금 부족 | 신규 적립·짝매도·대기 선택지 제시 |
| `REVIEW_REQUIRED_COSTS` | 비용 미확정 | 추정값임을 표시, 주문 확정 금지 |

### 6.3 가상 주문 계산

“QLD 100만원 사려는데?” 같은 질문에는 다음을 함께 계산한다.

- 적용 정책과 현재 허용 여부
- 기준 시각과 데이터 신선도
- KRW→USD 환율과 환전 스프레드
- 매매 수수료와 최소 수수료
- 정수 수량, 미사용 잔액
- 매수 전·후 비중
- 자산 밴드와 동적 상한
- 필요 현금, 결제가능 현금, 부족액
- 가능한 자금 출처

비용 입력이 없으면 수량은 추정값이다. 실제 증권사 수수료(bp), 최소 수수료,
환전 스프레드는 사용자가 한 번 확정해야 한다.

“QLD를 25%까지 줄이고 그 매도금으로 CTA를 추가 매수한 뒤 반등하면 정리”처럼
두 자산이 결합된 질문은 `PAIRED_REBALANCE`로 계산한다. 정수 매도·매수 수량,
각 수수료, 잔여현금, 양쪽 사후비중, 현재 FIFO 기반 가상 세금, 조건부 재매도까지의
현재가 기준 회전비용을 함께 표시한다. CTA는 v2 영구 코어지만 목표 5%, Soft Max
7%, Hard Cap 8%, Hard Floor 0%이므로 단순 평단 낮추기 매수는 밴드·전환 정렬을
별도로 검토한다. 미래 반등 청산은 가격·시점이 없으므로 주문 수량으로 확정하지 않는다.

### 6.4 월 적립 질문

“100만원을 어떻게 넣을까?”에도 동일한 데이터·현금·전략 게이트를 적용한다.
현행 생산에서는 Step 0→Step 1을 따르고, 새 전략 v2는 목적지 방향으로만 설명한다.
후보가 생산 승격된 뒤에는 새 상태별 적립 규칙이 실제 계산의 권위를 얻는다.

### 6.5 ASK의 답변 형식

후보가 아직 비생산인 동안:

1. **현재 실제 판단** — `legacy_v5`와 실제 게이트
2. **새 전략 전환 방향** — `adaptive_growth_v2`의 목적지와 거리
3. **충돌·다음 단계** — 무엇이 비정렬이고 어떤 승인·입력이 필요한가

후보가 완전 승격되면 1번의 권위가 자동으로 새 정책으로 바뀌고 2번은 별도
“미래 후보”가 아니라 실제 상태 밴드 설명이 된다.

AI의 문장은 로컬 계산기의 실행 상태보다 상위 권한을 가질 수 없다.

---

## 7. 전환 단계와 승격 관문

### 7.1 단계

| 단계 | 목적 | 주문 |
|---|---|---|
| M0 | 데이터·보유·현금·회계 증거 수집, 그림자 정책 | 금지 |
| M1 | 사용자 검토용 구조 전환안 | 금지, 금액 방향만 |
| M2 | 승인·체결 뒤 구조조건 확인 | 실제 체결은 별도 승인 |
| FULLY_LIVE | 새 정책을 생산 권위로 승격 | 명시 권한 안에서 허용 |

자동 phase advance는 없다.

### 7.2 M0 회계 관문

- 포트폴리오 기준일 존재
- 보유 수량·평가액 대사
- USD·KRW·결제가능 USD가 같은 기준일의 원자 묶음
- USD 현금과 거래원장 대사
- 음수·NaN·환율 결측 없음
- ETF와 현금을 포함한 동일 총자산 분모

### 7.3 구조 관문

- CTA ≤ 목적지 Hard Cap 8%
- QQQM+위성 통합 버킷 ≥ 현재 상태의 전환 floor
- 영구 코어 hard floor·cap 준수
- QLD 실효 cap 준수
- 위성 합계 ≤ 상태별 상한(Green 6/Amber 4/Orange 2/Red 2%)
- QUAL = 0%

CTA·성장 버킷 조건은 체결 전 M1 입력을 막는 조건이 아니라 M2 사후 구조 확인이다.

### 7.4 증거 관문

- 목표·밴드 replay와 golden tests
- 최소 252영업일 가격 이력
- 월말 가상결정 최소 12회
- no-lookahead 검증
- 비용·회전율·세후 영향
- 위험조정 성과와 기존 전략 대비 주요 충돌 없음
- 월말 구조 준비 2회 연속
- 사용자 최종 승인

### 7.5 실제 권한 전환 조건

다음이 모두 참일 때만 adaptive가 생산 권한을 얻는다.

- phase = `FULLY_LIVE`
- `structure_ready`
- `momentum_ready`
- `execution_ready`
- `fully_live`
- 스냅샷 mode = `adaptive_live`
- `orders_enabled = true`
- 정책 버전 일치

하나라도 거짓이면 `legacy_v5`로 fail-closed한다.

---

## 8. 포트폴리오·현금 회계

### 8.1 권위 보유

- `portfolio_snapshot_meta`가 완전한 발행 단위를 정의한다.
- partial·dirty·stale 스냅샷은 이전 완전 스냅샷을 파괴하지 않는다.
- 비중 기반 매수·매도는 권위 스냅샷이 usable일 때만 허용한다.
- `portfolio_holdings`는 지정 수집 경로가 저장하며 페이지를 열어야 생기는 데이터가
  아니다.

### 8.2 거래원장

- `trades`는 2024-01-01부터 보존된다.
- 자동 현금 짝행과 사용자 체결을 구분한다.
- `trade_group_id`와 `leg_type`으로 매수·매도·현금·배당을 한 거래군으로 묶는다.
- 브로커 잔고 차이는 `RECONCILIATION` 또는 `RECONCILIATION_EXTERNAL` 감사 행으로
  자동 기록하며 직접 수정·삭제하지 않는다.
- FIFO 포지션 원장과 세금 계산은 추정치이며 증권사 원장 대사가 상위다.
- 분할·병합 기준점은 그 이전 로트를 새 epoch로 교체한다. USD 평단만 확인된
  기준점은 달러 손익만 계산하며, 원화 총취득원가가 없으면 원화 손익·세금은
  보류한다.

### 8.3 현금 대사 갱신 조건

다음 중 하나면 다시 입력한다.

- 입출금·배당·환전·매매 현금 짝행 발생
- 미결제 주문 또는 결제가능 현금 변화
- 원장과 브로커 현금이 $0.05를 초과해 불일치
- 마지막 브로커 확인 뒤 5영업일 초과

가격만 갱신된 새 포트폴리오 스냅샷, 단순 페이지 새로고침, 전략 설명 확인은
재입력 사유가 아니다. 현금 사건은 같은 날짜라도 저장 시각이 대사 시각보다
늦으면 즉시 무효화한다.

브로커 잔고 저장 시 USD 원장 차이, 기존 시장가 기준 포트폴리오 비중, 그림자
정책 CASH_EQUIV와 전환 자금을 즉시 함께 맞춘다. 사용자는 차이 금액을 다시
입력하지 않는다. 이자·수수료·소액 차이는 `RECONCILIATION`으로 성과에 남기고,
신규 투자금·외부 인출은 `RECONCILIATION_EXTERNAL`로 TWR 외부 현금흐름에만
분리한다.

---

## 9. 성과와 연구 증거

### 9.1 성과 화면의 두 계열

| 계열 | 원천 | 용도 | 현재 한계 |
|---|---|---|---|
| 장기 운용 성과 | 거래원장 재생 TWR | 실제 거래 시작 이후 비교 | 미배치 현금·세금·수수료 미포함 |
| 최근 위험·수익 | `portfolio_daily_state` | 전체·코어·위성 구성 분석 | 2026-05-08 이후만 존재 |

장기 원장은 휴일 거래를 다음 미국 거래일로 매핑하고 미래 가격 역채움은 하지
않는다. 최근 스냅샷은 1년·6개월·3개월 버튼이 실제로 다른 구간을 만들 때만
활성화한다.

벤치마크는 SPY, QQQ, NTSX, RPAR를 선택할 수 있다. 함대 곡선은 굵은 실선,
벤치마크는 점선으로 표시하며 누적수익률, 연환산 변동성, MDD, 함대 대비 %p,
관측일과 표본 신뢰도를 함께 보여준다.

### 9.2 Phase 33 DHH 결론

- EDV 방어 헤지 신호의 증분 예측력을 독립 에피소드 OOS로 검증했다.
- OOS 커버리지와 손상 탐지 표본이 부족했고 기존 `corr_63d` 대비 증분이 없었다.
- 생산 승격은 기각했다.
- 이는 EDV 자산 자체의 실패나 매도 판정이 아니다.

### 9.3 Phase 34 자산 역할 감사

자산은 역할 충실도, 함대 증분가치, 중복성을 분리해 평가한다.

| 자산 | 현재 증거 상태 |
|---|---|
| QLD, AVUV, SGOV | 지정 역할 `ROLE_OK` |
| KMLM, CTA | `NOT_REDUNDANT`, 위기 역할 표본 부족 |
| RSSB, RSSY, GDE | `PRELIMINARY` |

`PRELIMINARY`와 `INSUFFICIENT`는 실패가 아니다. 연구 결과만으로 비중·밴드·격발을
자동 변경하지 않는다.

### 9.4 Phase 61 채권 방어 레짐

- Campbell·Pflueger·Viceira 공식 재현식의 90공통관측 bond-stock beta와 완료 분기
  후행 12분기 평균을 계산한다.
- 명목 beta를 실질·기대인플레 구성요소로 나누고, DFII10 직접 beta로 교차검증한다.
- beta가 음수여도 금리 상승으로 EDV가 손실 날 수 있으므로 실질금리 63일 변화,
  MOVE, TLT 1개월 수익률을 별도 듀레이션 스트레스 축으로 둔다.
- 방어 가능/혼합/듀레이션 압박/방어 무력화별 RSSB·EDV·GDE·KMLM 연구 목표는
  네 자산 합계31%와 영구 코어50%, 기존 Hard band를 보존한다.
- 수집 실패일에는 `BOND_REGIME_DATA_READY=0`을 저장해 과거 성공값 재사용을 차단한다.
- 전략 화면과 DecisionPacket은 같은 판정을 읽지만 `RESEARCH_SHADOW`라 실제 v2
  밴드·M1·주문 수량은 바꾸지 않는다.
- 2026-08-22 DB 무쓰기 실경로 검증값은 관측일 2026-08-20, 명목 beta 90일
  +0.287, 완료분기3년 +0.104, 실질 구성요소 +0.120, 기대인플레 구성요소 -0.017로
  `REAL_RATE_IMPAIRED → DURATION_STRESS`였다. 새 수집 때 동적으로 바뀐다.

공식 자료, 정확한 상태표, 실패 계약과 승격 관문은
`docs/PHASE61_BOND_STOCK_COMOVEMENT_DESIGN.md`가 정본이다. 최소 252거래일 그림자,
기존 corr63/MOVE 대비 독립 OOS 개선, 사용자 승인과 새 정책 버전 전에는 실제
목표로 승격하지 않는다.

### 9.5 연구 데이터 계약

- 조정가격
- 날짜 inner join
- forward-fill 금지
- 상장 전 proxy 역채움 금지
- 시간순 개발/OOS 분리
- 독립 에피소드
- 입력 manifest와 SHA
- 초기 자산가치 1.0을 포함한 MDD
- 기각 결과도 이유와 함께 보존

수집 → 정보성 → 백테스트 → 그림자 → 승격의 순서를 바꾸지 않는다.

### 9.6 그림자·룰 관찰

- B0_hold: 적립만 목표 비중 매수, 리밸런싱 없음
- B1_band: B0 + 밴드 이탈 복귀
- 실제−B1로 전체 룰 체계의 증분 효과를 관찰
- 룰별 에피소드 30/90일 귀속은 1차 근사치
- 그림자 90관측과 룰별 측정 5건 전 유지·강등·폐기 판정 금지

---

## 10. 데이터·DB 아키텍처

### 10.1 공용 DB

- 운영 DB: `G:\내 드라이브\chronos-fleet-db\chronos.db`
- 기본 지정 기록자: `DESKTOP-M39QKF4`
- DB 후보가 없거나 둘 이상이면 fail-closed
- 운영에서 로컬 자동 폴백 금지
- 보조 PC 연결은 SQLite `query_only`
- 수집 lease는 DB당 하나, TTL 12분

`CHRONOS_ALLOW_LOCAL_DB=1`은 격리 테스트와 local-dev 전용이다.

### 10.2 데이터 lineage

| 필드 | 의미 |
|---|---|
| `market_indicators.date` | 로컬 materialization 날짜 |
| `indicator_meta.observation_date` | 실제 원천 관측일 |
| `indicator_meta.retrieved_at` | 확보 시각 |
| `collection_run` | 수집 전체 실행 상태 |
| `collection_stage` | 단계별 상태 |

알 수 없는 관측일을 오늘로 채우지 않는다. `NULL`과 `degraded`가 정직한 값이다.
값과 lineage는 같은 트랜잭션으로 저장한다.

수집 상태 어휘는 `ok/degraded/failed`다. 선택 소스 누락은 degraded로 계속될 수
있지만 critical 실패는 exit 1이다.

### 10.3 schema migration

현재 공용 DB는 migration 4/4다.

1. current schema 채택
2. 수집 lease
3. data lineage와 collection run/stage
4. adaptive 정책 스냅샷과 migration 상태

앱과 수집 런타임은 schema를 자동 변경하지 않는다.

```bat
venv\Scripts\python.exe -X utf8 migrate_db.py --status
venv\Scripts\python.exe -X utf8 migrate_db.py --plan
venv\Scripts\python.exe -X utf8 migrate_db.py --apply
venv\Scripts\python.exe -X utf8 health_check.py
```

`--apply`는 지정 기록자, schema preflight, 무결성 검사, 백업 성공 뒤에만 한
트랜잭션으로 수행한다.

### 10.4 활성 데이터군

| 데이터군 | 핵심 테이블 |
|---|---|
| 시장·가격 | `market_indicators`, `indicator_meta`, `portfolio_etf`, `qqq_sma`, `put_call_history` |
| 포트폴리오·거래 | `trades`, `portfolio_holdings`, `portfolio_snapshot_meta`, `portfolio_daily_state` |
| 판정·행동 | `regime_log`, `action_log`, `hysteresis_state`, `scenario_log`, `early_warning_log` |
| 관찰·연구 | `shadow_portfolio_state`, `shadow_cashflow_log`, `rule_attribution`, `smart_split_log` |
| 전략 전환 | `strategy_policy_snapshot`, `strategy_migration_state` |
| 운영 | `schema_migrations`, `collect_lease`, `collection_run`, `collection_stage` |

옛 문서에 있던 `trade_journal`, `broadcast_log`, `review_settlement`,
`prediction_verdict`는 이미 제거됐다. 현재 schema처럼 설명하지 않는다.

### 10.5 쓰기 경계

- 페이지 단순 로드/rerun: DB write 0, DDL 0, 수집 0, 백필 0, 네트워크 0
- 명시 입력 버튼: 해당 폼의 원자 저장만 허용
- `지금 업데이트`: 지정 기록자의 명시 수집
- 장기 가격 조회: 개인정보 안내 뒤 사용자 버튼에서만 외부 조회
- 위험 일회성 도구: 기본 dry-run + `--apply` + writer/schema/backup preflight

### 10.6 모듈 책임과 변경 영향

| 책임 | 주 정본·모듈 | 함께 확인할 소비처 |
|---|---|---|
| 정책 버전·비중·밴드 | `config.py`, `analyzers/policy_adapter.py`, `analyzers/strategy_transition.py` | 전략·포트폴리오 UI, ASK, 정책 스냅샷, 전환 상태 |
| 생산 판정·행동 | `analyzers/regime.py`, 전략 제어·집행 계획 모듈 | action log, 활성 전술, 알림, AI 컨텍스트 |
| 운용 읽기 모델 | `analyzers/operations_console.py`, `analyzers/tactic_registry.py`, 패널 활성화/UI 모듈 | 현재 전황, 전략·전술, 포트폴리오, 시스템 상태 |
| 수집·lineage | `collect_all.py`, `collectors/`, `database.py` | health, 신선도 게이트, 기간 문서, 전략 판정 |
| 보유·현금·세금 | `analyzers/portfolio_state.py`, 포지션 원장·기준점·세금 모듈 | 거래 입력, 집행 가능성, 성과, ASK |
| 성과·벤치마크 | `analyzers/performance.py`, `analyzers/snapshot_engine.py`, 성과 페이지 | 거래원장 TWR, 일별 스냅샷, 벤치마크 교집합 |
| AI 모델·상담 | `ai_models.py`, `ai_context.py`, ASK 안전·계획 모듈, AI 페이지 | 모델 ID, 세 시간축, 데이터·현금·한도 게이트 |
| 스키마·복구·동기화 | `schema_migrations.py`, `migrate_db.py`, `health_check.py`, `backup_db.py`, `handover_sync.py` | 공용 DB, GitHub, Drive 미러, 복구 절차 |

변경 유형별 최소 영향 검사는 다음과 같다.

- 정책 비중·밴드: 두 정책 버전, 합계·상하한, 전환 단계, UI, ASK, 스냅샷 replay
- 지표·임계: 수집 source, observation date, 결측 처리, 판정 소비처, 임계 자동 문서
- DB 컬럼·테이블: 명시 migration, checksum, writer/query-only, 백업·복원, 테스트 fixture
- 페이지·메뉴: `app.py`, 화면 책임, 로드 무쓰기·무네트워크, 현재/목적지 시간축
- AI 모델·프롬프트: 단일 모델 레지스트리, 공급자 호출, 세 시간축, 차단 게이트
- 현금·거래 의미: 브로커 대사, 결제완료액, 배당·수수료·환율, TWR·세금 소비처

한 파일만 고치면 끝난다고 가정하지 않는다. 위 표의 소비처를 검색하고, 수치
정본과 설명 정본이 함께 움직였는지 회귀 테스트로 확인한다.

---

## 11. 화면 구조

### 11.1 사이드바 순서

1. 현재 전황
2. 전략·전술
3. 포트폴리오
4. AI 상담
5. 거래·현금 기록
6. 입력·대사 센터
7. 투자 일지·리뷰
8. 시장·전략 이력
9. AI 정밀 분석
10. 백테스트 연구실
11. 성과·벤치마크
12. 시스템 상태·복구

### 11.2 화면별 책임

| 화면 | 책임 | 하지 않는 일 |
|---|---|---|
| 현재 전황 | 현재 상태·Green/Amber/Orange/Red·활성 전술·건강 요약 | 전략 지시를 장문으로 반복하지 않음 |
| 전략·전술 | 실제 지시와 장기 목적지, 정렬/비정렬, 상태별 운용 | 후보를 실제 주문으로 승격하지 않음 |
| 포트폴리오 | 실제 구조, 영구/가변/위성/구체제, 밴드 | 상태 설명을 중복하지 않음 |
| AI 상담 | 질문별 실행 가능한 답변과 세 시간축 | 로컬 게이트를 우회하지 않음 |
| 성과·벤치마크 | 장기 원장과 최근 스냅샷, 관찰 증거 | 짧은 표본을 장기 성과로 과장하지 않음 |
| 시스템 상태·복구 | 원인·영향·복구 경로 | 페이지 로드만으로 수리하지 않음 |

상태·전술이 둘 이상 겹치면 관련 패널을 모두 자동으로 연다. 사용되지 않는 전략
설명은 접어두되, 활성 상태와 근거는 위에 노출한다.

---

## 12. AI 모델과 컨텍스트

### 12.1 모델 정본

`ai_models.py`가 모델 ID, 공급자, 표시 이름의 단일 레지스트리다. 현재 기본
Claude 정밀 모델은 공식 API ID `claude-opus-5`다. OpenAI, Anthropic, Gemini
키는 공용 DB 폴더의 `secrets.json`에서 읽는다.

모델 이름을 화면별로 따로 하드코딩하지 않는다.

### 12.2 컨텍스트 계층과 프로필

- 최신 생산 정책과 후보 권한
- 현재 전황·행동·실행 게이트
- 권위 포트폴리오와 현금 대사
- 방법론 다이제스트 + 자동 생성 임계표
- 최근 거래원장
- 선택한 투자 일지
- 사용자가 허용한 외부 웹 자료

컨텍스트는 기준 시각을 표시한다. 15분이 지나거나 원천 스냅샷이 바뀌면 자동
재생성한다. 대화 다중 턴 이력은 유지하되 오래된 시스템 컨텍스트를 답변 권위로
재사용하지 않는다.

모든 Codex 질문은 검증된 `ProviderDecisionBrief v1`, 최신 방법론 다이제스트와
최근 대화 최대 4개만 사용한다. 전체 DecisionPacket은 로컬 정본으로 남기고 원시
일지·전체 거래내역·전체 임계표·대형 전술 catalog·중복 시스템/실행 문맥은 제외한다.
주문·적립·다중 매매는 기본적으로 로컬 계산으로 완결한다. 사용자가 `Codex 심층 해설`
을 켠 경우에만 한 번 호출하며, TIMEOUT·형식 변화·금지 활동은 동일 조건으로 자동
재시도하지 않는다. 최근 실패는 같은 응답 계약에 대해 30분 회로 차단으로 표시하고
CLI 로그인 READY와 실제 응답 성공을 구분한다. 유료 API로 자동 전환하지 않는다.

`AdvisorResponse v3`에서 AI는 정성 설명·packet ID·근거 식별자·불확실성만 반환한다.
수량·비용·비중·세금 등 결정론 수치는 로컬 렌더러만 출력하며 AI가 숫자 주문 주장을
재서술하거나 packet ID가 다르면 응답을 폐기한다.

외부 웹 자료는 시스템 정본과 분리해 출처를 달고, 룰을 자동 덮어쓰지 않는다.

---

## 13. 일상 운영과 복구

### 13.1 실행

```bat
cd D:\chronos-fleet
venv\Scripts\activate
streamlit run app.py
```

### 13.2 수집

- Windows 작업 스케줄러 `ChronosFleet_Collect`
- 09:00, 15:00 KST, 로그온 시, 놓친 작업 따라잡기
- 수동: `run_collect.bat` 또는 `venv\Scripts\python.exe -X utf8 collect_runtime.py --source cli_manual`
- `run_collect.bat`은 활성화 스크립트나 PATH를 쓰지 않고 정확한
  `venv\Scripts\python.exe`를 직접 실행한다.
- import 이전부터 `logs\collect_runtime_status.json`에 최신 시도의
  `running/ok/failed`를 원자 기록한다. 이 파일의 최근 실패·30분 초과 running·30시간
  초과 무실행은 과거 DB 성공보다 우선해 건강상태를 제한 또는 차단한다.
- 로그: `logs\collect_log.txt`, 비상 실행 원장 `logs\collect_runs\*.json`

### 13.3 건강 검사

```bat
venv\Scripts\python.exe -X utf8 health_check.py
```

FAIL부터 해결한다. WARN은 원인과 소비처 영향을 확인한다. 공식 발표주기가 긴
월간·분기 지표를 단순 “일수 오래됨”으로 오판하지 않는다.

### 13.4 백업과 복원

```bat
venv\Scripts\python.exe -X utf8 backup_db.py
```

- SQLite backup API 사용
- 최근 60개 보존
- 복원 전 백업본 자체를 먼저 `quick_check`로 검증
- 복원 절차는 `docs/EMERGENCY_PROTOCOL.md` 정본
- 운영 DB 파일을 탐색기에서 덮어쓰지 않는다

### 13.5 새 PC 복구

`README.md`의 10분 복구 순서를 따른다. 핵심은 저장소와 공용 DB의 역할을
혼동하지 않는 것이다. 코드·문서 정본은 Git, 운영 데이터 정본은 공용 SQLite다.

---

## 14. 개발·검증·배포 계약

### 14.1 변경 작업

1. `codex/*` worktree 브랜치에서 구현
2. 관련 단위·통합 테스트 추가
3. Python 전체 compile
4. `pytest -m "not live_api"`
5. 의도한 파일만 커밋
6. 메인 `master`로 `--ff-only`
7. 승인된 경우 GitHub push
8. Drive 인수인계 미러 갱신과 재검사

master에서 직접 편집하거나 merge commit을 만들지 않는다. dirty worktree의
사용자 변경을 삭제하거나 덮어쓰지 않는다.

### 14.2 필수 검증

```bat
venv\Scripts\python.exe -B -X utf8 -m py_compile <모든 Python 파일>
venv\Scripts\python.exe -X utf8 -m pytest -m "not live_api" -q
git diff --check
```

UI 변경은 핵심 페이지 실제 DB 렌더와 페이지 로드 무쓰기·무네트워크 계약도
확인한다.

이 전면 재작성 변경은 Python 203개 compile과 비-live 회귀
**920 passed / 17 deselected**를 통과했다.

### 14.3 3자 동기화

정본 순서:

1. Git 추적 로컬 `master`
2. 실제 GitHub `origin/master`
3. Google Drive `chronos_handover_v2026.08.02.md` 미러

```bat
venv\Scripts\python.exe -X utf8 handover_sync.py --check
```

문서가 바뀌고 push가 승인된 경우:

1. worktree 검증·커밋
2. 로컬 master fast-forward
3. `git push origin master`
4. `handover_sync.py --apply`
5. `handover_sync.py --check`

`--apply`는 깨끗한 master, 로컬 HEAD, 추적 ref, 실제 원격 SHA가 모두 같을 때만
Drive 파일을 검증된 임시 파일로 원자 교체한다. Drive를 저장소로 자동 역복사하지
않는다.

---

## 15. 2026-08-02 실제 스냅샷

> 이 절은 영구 방법론이 아니라 2026-08-02 14:02 KST의 관찰값이다.

### 15.1 시장

| 항목 | 값 |
|---|---|
| 시장 상태 | Green |
| 경제 4분면 | Q1 — 인플레 호황(Reflation) |
| 성장축 | +1.395 |
| 인플레이션축 | +1.306 |
| VIX | 15.99, 순항 |
| QQQ MDD | -7.69% |
| Layer 0 | 1/4, 비활성 |
| 기어 | standby |
| Crisis Type | 평시 |
| 활성 전술 | 없음 |

### 15.2 후보 구조 관찰

2026-08-02의 v1 비중 표는 v2 목적지의 현재 구조를 설명하지 못하므로 주문·전환
입력에서 제외했다. 현재 구조는 포트폴리오 화면 또는 최신 DecisionPacket의
영구 코어, QLD, `QQQM+위성`, CASH_EQUIV를 동일 총자산 분모로 사용한다. 후보
주문 권한이 꺼져 있으므로 밴드 이탈은 자동 매수·매도 명령이 아니다.

### 15.3 전환 준비

구조 검토 기준:

- CTA ≤ 목적지 Hard Cap 8% (목표 5%, Hard Floor 0%)
- QQQM+위성 ≥ Green 전환 floor 8%

현금·결제가능액의 유효성은 마지막 브로커 대사와 이후 현금 사건, 5영업일 시효로
동적으로 판단한다. 현재 상태는 거래·현금 기록 또는 최신 DecisionPacket을 확인한다.

검토용 M1 방향:

- CTA가 Soft Max 7%를 넘으면 목표 5% 축소 검토
- QQQM+위성 통합 버킷을 Green 전환 floor 8% 이상으로 검토 확보
- 현재 비중·매도재원·필요액·부족액·상태는 최신 패킷에서 재계산
- 후보 주문은 사용자 승인 전 0개

이는 주문서가 아니다. 최신 현금 대사, 비용, 자금 출처, 사용자 승인이 필요하다.

### 15.4 시스템 건강

- DB `PRAGMA quick_check`: ok
- schema migration 4/4
- 최근 수집: 2026-08-02 14:02, status ok, missing 0, fallback 0
- 지정 기록자 일치, 활성 lease 없음
- 백업 60개 존재
- FAIL 0
- 2026-08-09 `venv`를 Python 3.14.3으로 재구성하고 Streamlit health 200 및
  Streamlit 1.55.0·Pandas 2.3.3·NumPy 2.4.4 import를 확인했다. 삭제된 Python
  3.13을 가리키던 구환경은 `venv-py313-broken-20260809`로 보존한다.
- Phase 47-D1 기준 Python 235개 compile과 비실 API 전체 987개가 통과했고 17개
  `live_api` 테스트는 기본 suite에서 제외됐다. 저장된 ChatGPT 로그인은 공식 Codex
  CLI에서 확인했으며 동일한 ephemeral/read-only/schema 옵션의 실제 구조화 호출도
  성공했다.
  ASK·패킷·라우터·응답 가드·전체 페이지 무쓰기 핵심 회귀 42개도 별도 통과했다.
  정식 Drive DB를 지정한 실데이터 패킷과 Streamlit health 200도 확인했다.
  Python 3.14에서 pytest가 결과 출력 뒤 종료를 지연하는
  현상은 테스트 러너 정비 항목이며 앱 런타임에는 영향이 없다.
- Phase 50 기준 전체 Python compile과 비실 API 1,057개가 통과했고 17개
  `live_api` 테스트는 제외했다. 다중 매매·축약 프로필·TIMEOUT 재시도·FIFO
  가상세금·감사 메타데이터 집중 회귀 62개도 통과했다. 실제 공급자 호출·과금·DB
  쓰기는 하지 않았다.
- Phase 51 기준 Python 258개 compile, 집중 회귀 47개, 비실 API 전체 1,061개가
  통과했고 `live_api` 17개는 제외했다. 주문형 로컬 완결, 최소 공급자 투영,
  추론·timeout 분리, payload 감사, 세금·비용·기준일 표현을 검증했다. 실제 공급자
  호출·과금·DB 쓰기는 하지 않았다.
- Phase 52는 자동 수집 런타임 원장, 과거 성공 은폐 방지, ASK 단일 호출·회로 차단,
  정성 설명 v3와 숫자 주장 거부를 추가했다. Python 262개 compile과 비실 API
  1,074개가 통과했고 `live_api` 17개는 제외했다. 실제 공급자 호출·과금·운영 DB
  쓰기는 하지 않았다.
- Phase 53은 판정·수집·시장·포트폴리오·종목가격·현금·정책 기준일을 분리하고,
  XNYS 신선도 게이트·ASK/MCP 11개 도구·짝매도/M1/딥바이 공통 계산·plan ID·
  세금/평단 발언 제한을 추가했다. Python 265개 compile과 비실 API 1,081개가
  통과했고 `live_api` 17개는 제외했다. 이후 health 외부조회 정체 회귀를 추가해
  최종 비실 API 1,082개가 통과했다. 공용 DB는 읽기 전용으로 QQQM 0주 가격
  보완과 M1 부족액 계산만 검증했으며 공급자 호출·과금·운영 DB 쓰기는 하지 않았다.

관찰 WARN:

- 실질 GDP 나우캐스트 원천 지연/중단 의심 — 성장 점수 입력 여부와 대체 검토
- RSSB 1년 SPY 상관 +0.961 — 단기 3개월은 정상, 관찰 우선
- KMLM 1년 SPY 상관 +0.750 — 단기 3개월은 음(-0.25), 관찰 우선
- adaptive 구조·M1 현금 관문 미충족
- `logs/quarantine/check_move.py` 정리 검토

WARN만으로 자동 매도하거나 전략을 바꾸지 않는다.

---

## 16. 남은 작업과 결정

### 16.1 우선순위

1. 현금 사건 또는 5영업일 재확인 안내 때 최신 현금·결제 대사
2. 확정 비용과 위험헌법 의미 모드를 운영 DB에 한 번 저장하고 패킷 적용 확인
3. 비용 후 M1 전환안의 자금 출처와 사용자 승인 여부 결정
4. 스마트 적립 v2의 252영업일·12가상월 증거 축적
5. 그림자 90관측·룰별 5에피소드 축적
6. 월말 구조 준비 2회 연속과 최종 승격 검토

### 16.2 사용자 위험헌법 의미 확정·저장 대기

사용자가 다음 의미를 확정했다.

- MDD는 고정 손절 상한이 아니라 -10/-15/-20/-30 전술 사다리
- 비상생활비는 이 투자계좌 밖에 별도 보유
- 연간 적립은 유동적, 은퇴 전 인출 계획 없음
- 주식 beta·총노출·나스닥 환산노출은 임의 상한 없이 관찰 전용

Phase 49는 이를 숫자 0이나 임의 상한이 아니라 `TACTICAL_LADDER`,
`EXTERNAL_RESERVE`, `FLEXIBLE`, `NONE_PLANNED`, `OBSERVATION_ONLY` 의미 모드로
저장한다. 검증된 코드가 master에 반영된 뒤 운영 DB에 한 번 저장해야 한다. 저장은
`READY_FOR_COMMANDER_REVIEW`를 뜻할 뿐 주문·M1 승격·M2 확인을 자동 실행하지
않는다. 세부 계약은 `docs/PHASE48_USER_CONSTRAINTS_M1_REVIEW.md`와
`docs/PHASE49_ADAPTIVE_SHADOW_EXECUTION_ENGINE.md`를 함께 따른다.

### 16.3 선택 정비

- 실질 GDP 나우캐스트의 활성 소비처 확인 후 원천 교체 또는 명시적 비활성
- `logs/quarantine/check_move.py`를 정식 도구로 승격하거나 보존 이유 기록 후 정리
- Claude/Gemini 웹검색 실제 호출 각 1회와 출처 각주 확인
- 증권사 대조 전 세금 FIFO 레거시 예외를 생산 판단에 사용하지 않기
- 새 Python 3.14 앱을 충분히 관찰한 뒤 `venv-py313-broken-20260809` 복구본 정리
- Python 3.14 pytest가 100% 결과 출력 뒤 종료를 지연하는 원인 점검

### 16.4 공급자 중립 AI 참모

2026-08-10 `docs/PHASE47_PROVIDER_NEUTRAL_ADVISOR_DESIGN.md`에 상세 설계를
확정하고 P47-A/B/C/D1/D2/D3/D4를 구현했다. ASK 기본 경로는 저장된 ChatGPT 로그인을 쓰는
Codex 월정액이며 기존 API는 명시적인 요청별 과금 동의가 있을 때만 선택할 수 있다.

구현 목표는 Chronos가 생산 전략, 목적지 전략, 전환 단계, 데이터 상태, 레짐,
17개 전술, 보유·현금과 결정론 실행 게이트를 DecisionPacket으로 확정하고, Codex·
Claude·Gemini API·향후 로컬 모델은 같은 패킷을 설명하게 만드는 것이다. Codex와
Claude는 네이티브 앱의 읽기 전용 Chronos 도구와 ASK 내 월정액 adapter 두 경로를
제공한다. 월정액 실패 시 유료 API로 자동 전환하지 않으며 API는 명시 과금 동의가
있는 요청에서만 사용한다. Gemini 월정액은 공식 자동화 인증 지원 확인 전 비활성이다.

새 전략 전환 권한은 공급자가 아니라 기존 Phase 40 관문이 계속 결정한다. 전환 전
답변은 현재 실제 판단→목적지 방향→충돌/승인 순서를 지키고, `FULLY_LIVE` 승격 뒤
다음 패킷부터 adaptive가 production 권한을 자동 획득한다. 어느 단계에서도 AI에 DB
쓰기·정책 변경·주문 실행 권한을 주지 않는다.

P47-A/B/C/D1/D2/D3/D4의 현재 생산 상태:

- 기존 OpenAI·Anthropic·Gemini API 호출을 `advisor/providers/api.py`로 분리
- 차단·전역 거래·계획 우선순위를 `advisor/response_guard.py`로 단일화
- DecisionPacket v1이 생산/목적지/전환, 데이터, 시장, 보유·현금, 17개 전술,
  결정론 계획과 방법론 hash를 병행 생성
- ASK는 질문마다 최신 패킷을 만들고 기본 Codex 경로에 전송하며 packet ID·기준일·
  공급자·인증/과금 경로·전송 상태를 표시
- `codex exec`는 ChatGPT 로그인만 READY로 인정하고 API key 인증은 월정액으로
  오인하지 않음
- 빈 임시 폴더, read-only sandbox, ephemeral thread, 사용자 설정·rules 제외,
  구조화 출력 schema를 사용하고 명령·파일·MCP·웹 활동이 나타난 응답은 폐기
- 차단 질문은 외부 공급자 호출 0회, Codex 실패 때 API 자동 전환 0회
- 모든 Codex 질문은 ContextEnvelope v2로 packet ID와 hash를 결속한다. 원시 일지·
  전체 거래 대신 최신 DecisionBrief·방법론 다이제스트·짧은 최근 대화만 전송
- Codex 모델은 `gpt-5.6-sol`로 명시 고정하며 기본 `high`, 사용자가 심층 해설을
  명시한 경우만 `max`. 실제 적용값을 화면과 호출 메타데이터에 표시
- CLI·로그인·인증·모델·한도·timeout·schema·금지 도구 오류는 안정 코드와 원인·
  복구 절차로 표시하며 기술 상세와 분리
- 유료 API 외부 조사는 원시 검색 출처·검색어·실제 모델을 DecisionPacket에 결속한
  `ExternalResearchPacket v1`로 저장하고 내부 판단과 별도 패널에 표시
- 외부 근거는 `RESEARCH_ONLY`이며 전략·주문·승격·게이트 우회 권한이 없다. 출처
  없음·공급자 실패·위험 URL·패킷 변조·이전 턴 권한 승격을 구분해 닫는다
- Codex 월정액 경로의 도구·웹 금지는 유지하며, 외부 조사는 요청별 과금 동의가 있는
  API 경로에서만 실행한다
- D3 검증: Python 241개 compile, 비실 API 1006개 통과·17개 제외

P47-C/D4에서 네이티브 AI 앱용 로컬 MCP 서버와 ASK 의미 동등 문맥을 구현했고,
Phase 54에서 전용 프로젝트의 실제 도구·세션·수량 권위를 경화했다.

- 공식 `mcp==2.0.0` SDK의 stdio 서버와 11개 `chronos_*` 읽기 전용 도구
- 매 `크로노스:` 메시지 첫 호출용 `chronos_get_advisor_context`가 한 번의 DB 읽기로
  전체 DecisionPacket과 ContextEnvelope를 묶고 packet ID·필수 의미 범위를 검증
- D4 검증: Python 243개 compile, 비실 API 1010개 통과·17개 제외, MCP 1.2.0
  실제 stdio·운영 DB·Google Drive 읽기 smoke 통과
- 현재 상태, 전략 권위, 전체 DecisionPacket, 17개 전술, 단일 주문, 월 적립,
  allowlist 근거 조회
- 모든 도구의 read-only/non-destructive/idempotent/closed-world 주석과 최대 출력
  150,000자 제한
- 서버 프로세스의 `CHRONOS_FORCE_READ_ONLY=1`과 SQLite `query_only` 이중 방어
- 임의 SQL·파일경로·수집·migration·실주문 도구 없음
- Codex TOML, Claude JSON 연결 예시와 `check_chronos_mcp.py --live` stdio 점검기
- 사용자 전역 Codex 설정에서는 `chronos`를 제거하고 `D:\chronos-advisor` 전용
  프로젝트에만 등록했다. Phase 54부터 이 프로젝트의 투자 질문은 접두어 없이
  기본 작동하며 `크로노스 제외`·`일반 질문`을 명시 opt-out으로 사용한다. 다른
  프로젝트와 전역 설정에는 도구가 개입하지 않는다
- 기존 수집기의 진단 출력은 MCP JSON-RPC 표준 출력을 오염시키지 않도록 stderr로
  격리한다. DB 장애도 프로토콜 파손 대신 구조화된 `CHRONOS_UNAVAILABLE`로 닫힌다
- `check_chronos_mcp_scope.py`가 전역 미등록·전용 프로젝트·도구 allowlist·AGENTS
  활성화 계약을 함께 검증한다. Claude 실행 파일은 아직 없음
- 첫 컨텍스트 호출은 `decision_session_id`와 동결된 regime·planning context를 만들고
  모든 추가 계산은 같은 세션을 재사용한다. 수량은 plan ID/hash를 재검증한
  `canonical_execution_plan`만 권위이며 다른 패킷 혼합과 모델 자체 산술은 금지한다
- 네이티브 일지는 기본 주간 3·월간 2·분기 1을 제한 길이로 참고하며 최신 각 1개를
  먼저 보존한다. 포함·제외·SHA·절단량을 공개하고 사령관 메모는 선택 포함한다

P47-G에서 ASK 호출 감사와 사실 일치 평가를 추가했고 Phase 52에서 응답 역할을
정성 설명으로 축소했다.

- AdvisorResponse v3는 정성 설명·packet ID·근거 식별자·불확실성만 반환한다.
  수치 사실은 로컬 렌더러가 전담하며 AI가 수량·비용·비중 등의 숫자 주장을 섞거나
  packet ID가 다르면 `FACT_MISMATCH`로 폐기한다. v2 사실 echo 평가는 과거 감사
  호환용으로만 남는다.
- 질문 실행 뒤에만 ignored `logs/advisor_audit.jsonl`에 원문 없는 감사 행을 남긴다.
  질문·답변·일지·인증정보는 저장하지 않고 해시, packet/envelope identity,
  provider/model/auth, 시간, 숫자 usage, 가드·평가만 기록한다
- 대표 6문항 각 5회인 구조화 호출 30회를 최소 관찰 바닥으로 둔다. 사실 일치 100%와
  응답 거부 0건이어도 기본 provider 검토 준비일 뿐 전략·주문·adaptive 권한을
  자동 변경하지 않는다
- 기존 유료 API 자유문은 `NOT_GRADED_UNSTRUCTURED`다. v2 adapter 전에는 공급자 간
  사실 일치 승격 근거가 아니다
- P47-G 검증: Python 248개 compile, 비실 API 1019개 통과·17개 제외. 실제 공급자
  호출·과금 없음

Phase 50에서 복합 매매와 장문 TIMEOUT 경로를 처음 분리했고, 당시 자동 재시도는
Phase 52에서 폐기했다.

- `QLD 목표비중 매도 → 그 순대금으로 CTA 매수 → 반등 시 조건부 정리`를
  `PAIRED_REBALANCE`로 파싱하고 정수 수량·수수료·사후비중·FIFO 세금 계산
- 생산 정책 정렬과 adaptive 목적지 정렬을 분리해 CTA·QUAL 신규매수 비정렬 표시
- 주문형 질문의 원시 일지·전체 거래 원문을 기본 제외하는 16K 이하 설명 프로필
- 주문형 축약 문맥과 API fallback·주문 권한 변화 없음

Phase 51에서 로컬 판정과 공급자 설명의 실패 영역을 분리했다.

- 주문형 로컬 계획을 완결 답변으로 고정하고 Codex를 선택적 보충 설명으로 격리
- 전체 패킷 대신 packet/hash에 결속된 최소 투영 전송
- 실행계획·질문 중복을 제거하고 선택 문맥과 전체 payload 크기를 별도 표시·감사
- 로컬 계산 주문은 `high`; 당시 자동 재시도 정책은 Phase 52에서 제거
- timeout도 공급자 시도·거부로 정직하게 평가하되 로컬 주문 판정은 폐기하지 않음
- 다중 매매 본문에 두 정책의 각 다리 정렬, 비정렬 결론, 세금 추정 상태, 스프레드·
  슬리피지 한계와 포트폴리오·가격 기준일을 명시

Phase 52에서 반복 실패와 거짓 정상 표시를 닫았다.

- 주문·적립·짝매매는 기본 로컬 완결, 심층 해설을 명시할 때만 Codex 단일 호출
- 모든 Codex 문맥은 12~16K 이하 최신 요약으로 제한하고 전체 일지·거래 원문 제외
- TIMEOUT의 마지막 JSONL 이벤트를 기술 상세에 남기고 동일 조건 자동 재시도 금지
- 같은 응답 계약의 최근 실패 뒤 30분 회로 차단; 로그인 READY와 실제 성공 분리
- 자동 수집은 정확한 venv 직접 실행, import 전 런타임 상태 원장 기록
- 최근 수집 실패·장기 정체는 과거 DB 성공보다 우선해 BLOCKED/INTEGRITY 표시

네이티브 앱의 MCP 경로는 전용 `D:\chronos-advisor` 프로젝트에서 접두어 없이도
Chronos 투자 질문을 기본 처리하는 별도 표면이다. 명시적 opt-out은 `크로노스 제외`와
`일반 질문`이다. ASK 내 Codex 경로는 이와 달리 질문 버튼이 새 ephemeral
세션을 직접 만들므로 다른 Codex 작업·일반 채팅 문맥과 섞이지 않는다. 후속 질문도
각 턴에 질문형태에 맞는 ContextEnvelope를 다시 받으므로 첫 턴 문맥에 암묵적으로
의존하지 않는다. 다음 우선순위는 P47-G 실사용 평가 축적이다. 남은 P47-E는
Claude Code 설치·구독 로그인이 준비됐을 때의 선택 adapter이며, P47-G는 실사용
사실 일치율·설명 품질·guard 거부율 관찰이다. Gemini 월정액은 공식 지원 확인 전
비활성이다.

---

## 17. 알려진 한계와 실패 방지

| 위험 | 현재 방어 | 남은 주의 |
|---|---|---|
| 후보를 실제 전략으로 오인 | 권한 strip, REVIEW_ONLY, ASK 3단 답변 | 수동 외부 주문은 시스템이 막지 못함 |
| 현금 0·이중입력 | 원자 대사, 자동 원장 delta, 사건 기반 5일 이월 | 차이의 성과/외부입출금 분류 |
| 기업행동 전 원가로 거짓 손익 | 분할 기준점 단일 FIFO, USD/KRW 품질 분리 | 원화 총취득원가는 증권사 자료 필요 |
| 짧은 성과표본 과장 | 기간 비활성, 관측일·표본 표시 | 장기 TWR도 계좌 총수익률은 아님 |
| 최신 수집일과 원천 관측일 혼동 | 판정·수집·시장·포트폴리오·종목가격·현금·정책 기준일 분리 | 공식 cadence 해석 필요 |
| 오래된 가격으로 그럴듯한 수량 생성 | XNYS 거래일 신선도와 `STALE_EXECUTION_INPUTS` | 방향 설명과 주문 계산을 혼동 금지 |
| 수동 health가 외부 비히클 조회에서 정체 | 기본 캐시 전용, 네트워크는 명시 opt-in | 월 캐시 갱신 시 외부 장애를 WARN으로 분리 |
| 단일 상관 경보로 매도 | 장·단기 병기, 관찰 우선 | 구조 감사와 역할 이탈을 혼동 금지 |
| 연구 과적합 | OOS·독립 에피소드·SHA | 표본 성숙까지 시간 필요 |
| 페이지가 DB를 바꿈 | UI 무쓰기 회귀 계약 | 명시 버튼은 실제 쓰기이므로 주의 |
| 다중 PC 동시 수집 | 지정 기록자 + lease + query_only | 기록자 이전은 계획적으로 수행 |
| Drive 문서가 정본을 역전 | Git 우선, SHA 검증 미러 | 수동 복사본을 정본으로 편집 금지 |
| AI 공급자별 사실·과금 표류 | Phase 47 공통 패킷·응답 guard, Codex 월정액 기본 경로, API 명시 동의 | P47-G 실사용 사실 일치율·guard 거부율 관찰 |
| ASK와 네이티브 AI 수량 불일치 | 공통 계산기, 동결 판단 세션, plan ID·hash 재검증, canonical plan | 세션·plan ID가 다르면 수량 비교·혼합 금지 |
| 불완전 원가로 수익·평단 단정 | 세금·평단 증거 COMPLETE/PARTIAL/UNAVAILABLE와 언어 guard | 증권사 전체 평단은 별도 확인 |
| 장문 ASK·복합 주문이 TIMEOUT 또는 구일지에 오염 | 주문형 로컬 완결, 압축 최신 문맥, 단일 호출·회로 차단 | 심층 해설은 사용자가 필요할 때만 켬 |
| AI 도구가 운영 DB를 변경 | MCP read-only 주석 + 프로세스 강제 `query_only` | 클라이언트에는 쓰기·수집·주문 도구를 추가하지 않음 |
| 일반 질문을 투자 질문으로 오해 | 전역 MCP 제거 + 전용 프로젝트 한정 기본 작동 + `크로노스 제외`/일반 질문 opt-out | 프로젝트 밖에는 MCP를 등록하지 않음 |

---

## 18. 구 인수인계서 전수 감사 처분

2026-07-19판의 모든 대분류를 다음 원칙으로 처리했다.

| 구 문서 영역 | 처분 | 새 문서 위치·이유 |
|---|---|---|
| 머리말 v4.2~Phase 이력 20여 줄 | 삭제·압축 | §19 변경 이력. 현재 상태와 무관한 누적 배너 제거 |
| §0 절대 헌법 | 수정 보존 | §2~§4. 티커 영구보존이 아닌 역할 생존으로 정정 |
| §1 v5 포트폴리오 | 현재 브리지로 격하 | §4. 장기 방법론과 혼동 방지 |
| §2~§5 상세 전술 | 요약 보존 | §4~§6. 세부 수치는 THRESHOLDS로 단일화 |
| Annex D | 수정 보존 | §5. Orange/Red 코드 계약과 일치시킴 |
| 시나리오 의사코드 | 삭제 | 실제 코드와 회귀 테스트를 정본으로 사용 |
| 시스템 건전성 프로토콜 | 보완 | §9, §13, §14. 자동 health·그림자 관문 반영 |
| 아키텍처·DB 설명 | 전면 갱신 | §10. Phase31~40 권위·lineage·migration 반영 |
| 제거된 DB 테이블 설명 | 삭제 | Git 이력 보존, 활성 schema 오인 방지 |
| 페이지 구조 | 전면 갱신 | §11. Phase41~44 메뉴와 책임 반영 |
| config.py 전체 코드 덤프 | 삭제 | 코드와 THRESHOLDS가 정본, 복제 표류 방지 |
| 운영 명령 반복 | 통합 | §13~§14. 한 번만, 현재 경계로 기재 |
| 과거 “즉시 실행” 명령 | 삭제 | 이미 완료된 명령 재실행 위험 제거 |
| Phase별 완료 일지 | 압축·링크 | §19 및 개별 `docs/PHASE*.md` |
| Phase33~34 연구 결과 | 보존·명확화 | §9. 자산 실패와 신호 기각 분리 |
| Phase38 잘못된 원천 사건 | 결정만 보존 | §19. 잘못된 문서는 권위에서 제외 |
| Phase39~40 전환 안전 | 확대 | §6~§8. 현재 핵심 운영 계약 |
| Phase41~44 UI 개선 | 현재 구조에 통합 | §0, §11, §15 |
| 오래된 테스트 수·health 기준선 | 삭제 | 현재 검증 결과만 §15에 기재 |
| 수동 Drive Copy-Item 지시 | 삭제 | 검증된 `handover_sync.py` 계약으로 대체 |

이번 재작성에서 의도적으로 하지 않은 것:

- 과거의 모든 문장을 새 파일에 다시 복사
- 폐기 설계를 “참고”라는 이름으로 현재 방법론 옆에 유지
- 코드 덤프를 문서 정본으로 만들기
- 후보 밴드를 현재 주문 지시로 승격
- 2026-08-02 관찰값을 영구 규칙으로 고정

---

## 19. 압축 변경 이력과 근거 문서

### 19.1 현재 전환 계열

- Phase 38: 올바른 원천 문서 SHA를 기준으로 `adaptive_growth_v1` M0 구축,
  잘못 반영된 Phase 37 철회
- Phase 39: 현행 생산 행동 복구, 현금 회계·ASK fail-closed 강화
- Phase 40: M0→M1→M2 전환 제어, 동적 AI 권한 라우팅
- Phase 41: 현재 전황·전략·포트폴리오·건강 화면 분리
- Phase 42: 현금 대사 UX, SAHM cadence, Opus 5, 밴드 표시 정합
- Phase 43: 2024년 거래원장, 장기/최근 성과 분리, 벤치마크 복구
- Phase 44: 실제 생산과 새 전략 목적지의 두 시간축, 전환 정렬, 17개 전술 SSOT
- Phase 45: 현금 대사의 사건 기반 5영업일 이월, 거래 화면 잔고 대사, CASH_EQUIV
  금액 표시, 분할 기준점 기반 단일 세금 상세
- Phase 46: 브로커 잔고 단일 입력으로 CASH 원장·포트폴리오·정책 즉시 동기화,
  성과형/외부입출금 조정 분리, 감사 행 잠금
- Phase 47-A/B: 생산/목적지/전환/17개 전술/실행 게이트 DecisionPacket v1,
  API provider와 공통 응답 guard 분리, ASK 그림자 생성. 기존 프롬프트·전략·주문·
  schema 변경 없음
- Phase 47-C/D4: Codex·Claude 네이티브 앱용 읽기 전용 MCP 기반, SQLite
  `query_only`, 출력 한도, fail-closed 오류, 전용 프로젝트 격리와 명시 접두어,
  첫 호출 DecisionPacket+ContextEnvelope 의미 동등 번들, Codex/Claude 연결 예시와
  stdio live 점검
- Phase 47-D1: ASK의 Codex ChatGPT 로그인 경로, ephemeral/read-only 구조화 실행,
  provider 상태·과금 표시, 도구 활동 응답 폐기, API 요청별 명시 동의와 silent
  fallback 금지
- Phase 47-D2/D3: ContextEnvelope v2의 매 턴 전문 재전송·packet 결속, 모델·추론
  정책·안정 오류 코드, ExternalResearchPacket v1과 내부 판단/외부 근거 분리,
  `RESEARCH_ONLY` 권한·출처 검증. 전략·주문·DB 변경 없음
- Phase 47-G: 당시 AdvisorResponse v2 사실 echo와 원문 없는 호출 감사, 대표 6문항
  관찰 계약. v2 공급자 응답 계약은 Phase 52의 정성 설명 v3로 대체됐고 과거 감사
  호환용 평가만 유지
- Phase 50: `PAIRED_REBALANCE` 정수 두 다리·비용·FIFO 세금·전환 정렬 계산,
  주문형 축약 문맥. 당시 TIMEOUT 자동 복구는 Phase 52에서 폐기
- Phase 51: 주문형 로컬 판정 완결, Codex 보충 설명 격리, 검증된 최소 공급자 투영,
  `high` 주문 추론·payload·부분 실패 감사. Phase 52에서 자동 재시도 폐기
- Phase 52: 수집 import 이전 런타임 원장·과거 성공 은폐 차단, ASK 로컬 기본 완결,
  정성 설명 v3·단일 호출·30분 회로 차단. 전략·주문·DB 불변
- Phase 53: 판정·수집·시장·포트폴리오·종목별 가격·현금·정책 기준일 계보,
  XNYS 거래일 `STALE_EXECUTION_INPUTS`, 0주 목적지 가격 보완, 읽기 전용 MCP 11개,
  짝매도·M1·딥바이 공통 계산기와 plan ID·연속 매매 세션, 불완전 FIFO/평단 발언 제한
- Phase 54: `크로노스 어드바이저` 전용 프로젝트 도구 11개 정합, 프로젝트 한정
  접두어 없는 기본 작동, 동결 `decision_session_id`, plan ID/hash 재검증과 canonical
  수량 권위, M1 결제현금 선택 재원, FIFO/수량 증거 분리, 일지 3-2-1·제외 공개·
  사령관 메모 선택 포함. 전략·주문·DB 권한 변화 없음
- Phase 55: 월 적립 false stale 제거, 정확한 stale 원인 보존, 저장 비용의 목적지
  그림자·M1·딥바이 적용, 딥바이 가정과 운용 전제의 canonical plan 결속. 전략·밴드·
  주문·DB 권한 변화 없음
- Phase 56: 동일 매도 목적지 대안을 단일 canonical comparison plan으로 계산,
  대안 stale 시 부분 수량 제거, 필수 hash 검증 표시. MCP 11개·전략·밴드·DB·
  주문 권한 변화 없음
- Phase 57: `adaptive_growth_v2` 목적지 정책. 코어50, Green QLD29,
  QQQM+위성11, 현금10과 상태별 50% 가변부, 위성 상태 상한·1:1 대체,
  CTA Hard Floor0, 딥바이40·30·30/교전 상한을 그림자 엔진·화면·AI 문맥에 동기화.
  생산 `legacy_v5`와 주문 권한은 유지
- Phase 58: 실제 화면의 고정 전술 개수, 구조 색상·소형 블록 겹침, 내부 코드 잘림,
  CTA·현금 Hard 경계 오표시, 거시표 중복과 영문 전환표를 정비. 기존 생산 전술과
  v2 적용 범위, 현재·목표·차이, 발표주기 신선도와 원시 lineage를 분리해 표시.
  후속 조정으로 종목별 밴드를 독립 카드로 묶고 새 전략 전환 검토를 전략 화면
  상단에 배치했으며 기존 v5 지시는 접힌 감사 참고로 보존. 전략·밴드·주문·DB
  권한 변화 없음
- Phase 59: M1 질문을 `M1_TRANSITION` 계산기로 강제하고 실제 plan.kind, 전체
  Hard Cap 우선순위, 결제현금 선택/실사용/사후현금, QQQM+위성 사후 통합 비중을
  canonical plan에 추가. CTA 등 모든 영구 코어 목적지 정렬과 M2 전체 코어 Hard
  Cap 검사를 적용하고 관련 후속 질문은 같은 동결 세션을 재사용. 일지·거래 주입
  건강 상태를 공개. 전략·밴드·주문·DB 권한 변화 없음
- Phase 60: 영구 코어를 ETF 티커가 아닌 7개 역할 슬롯으로 정의하고 정상·긴급
  교체의 검토 계기, 후보 하드 게이트, 역할별 검사, 100점 비교, 그림자·사용자 승인·
  단계 전환 계약을 확정. 과거 fallback은 연구 출발점으로 격하하고 자동 교체·주문은
  계속 금지. 현행 티커·목표·밴드·생산/목적지 권한·DB 변화 없음
- Phase 61: 공식 90관측 bond-stock beta, 완료 분기 3년 구조 평균, 실질·기대인플레
  분해와 듀레이션 스트레스를 연구 그림자로 수집·건강·전략 화면·DecisionPacket에
  연결. 상태별 RSSB/EDV/GDE/KMLM 연구 목표는 코어50과 기존 Hard band를 보존한다.
  과거 성공값 재사용을 fail-closed하고 실제 v2 목표·M1·주문 권한은 변경하지 않음

### 19.2 기반 안전 계열

- Phase 31: 공용 DB fail-closed, 지정 기록자, 수집 lease, 명시 migration,
  UI 무쓰기
- Phase 32: observation date lineage, 수집 run/stage 3상태
- Phase 33: DHH OOS 반증과 생산 승격 기각
- Phase 34: 자산 역할 감사
- Phase 35: 방향 신호와 집행 가능성 분리, 위험예산 그림자
- Phase 36: ASK 가상주문·월 적립·신선도·현금·비용 게이트

### 19.3 핵심 문서

- `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`
- `docs/PHASE57_ADAPTIVE_GROWTH_V2_50_40_10.md`
- `docs/PHASE58_OPERATIONS_UI_READABILITY.md`
- `docs/PHASE59_ADVISOR_TRANSITION_INTEGRITY.md`
- `docs/PHASE61_BOND_STOCK_COMOVEMENT_DESIGN.md`
- `docs/PHASE38_ADAPTIVE_GROWTH_MIGRATION.md`
- `docs/PHASE39_PRODUCTION_SAFETY_M0_HARDENING.md`
- `docs/PHASE40_ADAPTIVE_TRANSITION_CONTROL.md`
- `docs/PHASE41_OPERATIONS_CONSOLE_DESIGN.md`
- `docs/PHASE42_OPERATIONAL_POLISH.md`
- `docs/PHASE43_HISTORY_BENCHMARK_CLARITY.md`
- `docs/PHASE44_STRATEGY_DESTINATION_UI.md`
- `docs/PHASE46_CASH_SINGLE_ENTRY_RECONCILIATION.md`
- `docs/PHASE47_PROVIDER_NEUTRAL_ADVISOR_DESIGN.md`
- `docs/PHASE47_READONLY_MCP.md`
- `docs/P47_G_ADVISOR_EVALUATION.md`
- `docs/PHASE50_ASK_MULTILEG_LATENCY_GUARD.md`
- `docs/PHASE51_ASK_LOCAL_COMPLETE_PROVIDER_RESILIENCE.md`
- `docs/PHASE53_EXECUTION_LINEAGE_AND_CALCULATOR_PARITY.md`
- `docs/PHASE54_NATIVE_ADVISOR_HARDENING.md`
- `docs/METHODOLOGY_DIGEST.md`
- `docs/THRESHOLDS.md`
- `docs/TODO_NEXT.md`
- `docs/EMERGENCY_PROTOCOL.md`
- `docs/PORTFOLIO_AUTHORITY_DESIGN.md`
- `docs/STRATEGY_REVIEW_v2026.07.04.md`
- `docs/HISTORY_INDEX.md` — 초기 기반부터 Phase 47까지 채택·기각·철회 색인
- `docs/archive/HANDOVER_LEGACY_MANIFEST_v2026.07.19.md` — 구 전문 Git 복구 봉인

### 19.4 재개 체크리스트

새 작업을 시작할 때:

1. `CLAUDE.md`
2. 이 인수인계서
3. `docs/TODO_NEXT.md`
4. `handover_sync.py --check`
5. `git status`와 현재 branch
6. `health_check.py`
7. 전략·전술·ASK 작업이면 `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`
8. 작업에 필요한 Phase 설계서

Phase 1~13의 정확한 과거 문장·구조가 필요하면 역사 색인에서 범위를 확인한 뒤
legacy 매니페스트가 봉인한 Git 객체를 읽는다. 구 문서를 현재 정본 위에 복원하거나
구 TODO를 재실행하지 않는다.

이 순서만 따르면 과거의 완료 명령이나 폐기 설계를 새 TODO로 오인하지 않는다.

---

## 20. 용어

| 용어 | 뜻 |
|---|---|
| 생산 정책 | 지금 실제 판단·주문 게이트에 권한이 있는 정책 |
| 후보 정책 | 계산·표시·검증 중이나 주문 권한이 없는 정책 |
| 영구 코어 | 상태가 바뀌어도 장기 역할을 유지하는 50% |
| 상태 가변부 | 시장 상태에 따라 성장·현금 구성이 바뀌는 50% |
| 전환 정렬 | 현행 행동이 후보 목표와의 거리를 줄임 |
| 전환 비정렬 | 현행 행동이 후보 목표와의 거리를 늘림 |
| CASH_EQUIV | SGOV + USD 현금 + 환산 KRW 현금 |
| 결제가능 현금 | 지금 주문에 사용할 수 있는 실행 계층 현금 |
| 권위 스냅샷 | 완전성·기준일·발행 상태가 검증된 보유 데이터 |
| 그림자 | 기록·비교만 하고 주문을 만들지 않는 계산 |
| fail-closed | 불확실하면 위험 행동을 허용하지 않는 기본값 |
