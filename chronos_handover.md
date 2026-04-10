# 크로노스 함대 — 개발 인수인계 문서 v4.2
> 새 대화창에서 바로 작업을 이어갈 수 있도록 작성된 완전한 인수인계 문서입니다.
> v4.2 변경: 전황판 버그 수정 전체 반영 + gear_state 추적 시스템 신설 + 매매달력 연동 개선 + 04_trades 재설계 계획 추가
> v4.3 변경: 04_trades 매매유형 시스템 + 05_comparison TWR BM + 현금 저장 버튼 + yahoo/database 동적 티커 + Claude 작동 원칙 추가
> 마지막 업데이트: 2026-04-10

---

## 목차
1. [프로젝트 개요](#1-프로젝트-개요)
2. [투자 방법론 완전 요약 (Strategy + Tactics)](#2-투자-방법론-완전-요약)
3. [현재 파일 구조와 역할](#3-현재-파일-구조와-역할)
4. [데이터 흐름도](#4-데이터-흐름도)
5. [DB 테이블 스키마 명세](#5-db-테이블-스키마-명세)
6. [전체 설계도 (7페이지)](#6-전체-설계도-7페이지)
7. [환경 설정 재현 방법](#7-환경-설정-재현-방법)
8. [자주 쓰는 명령어 모음](#8-자주-쓰는-명령어-모음)
9. [config.py 수정 가이드](#9-configpy-수정-가이드)
10. [API 키 관리 방법](#10-api-키-관리-방법)
11. [코드 작성 원칙](#11-코드-작성-원칙)
12. [모듈화 구조 원칙](#12-모듈화-구조-원칙)
13. [테스트 코드 작성 원칙](#13-테스트-코드-작성-원칙)
14. [Git 버전 관리 방식](#14-git-버전-관리-방식)
15. [리팩토링 원칙](#15-리팩토링-원칙)
16. [Streamlit 코딩 규칙](#16-streamlit-코딩-규칙)
17. [주석 규칙](#17-주석-규칙)
18. [알려진 제약사항과 주의사항](#18-알려진-제약사항과-주의사항)
19. [커밋 메시지 규칙](#19-커밋-메시지-규칙)
20. [작업 완료 현황](#20-작업-완료-현황)
21. [다음 작업 우선순위](#21-다음-작업-우선순위)
22. [백테스트 결론 및 설계 결정사항 (2026년 4월)](#22-백테스트-결론-및-설계-결정사항)
23. [8-Phase 레짐 연동 설계 (LAYER2)](#23-8-phase-레짐-연동-설계)

---

## 1. 프로젝트 개요

### 설계 철학
```
01~06 페이지: 숫자와 룰 기반 전투 교범 (기계적, 불변)
07 페이지:    외부 지성 융합 참모 회의실 (AI 검증, 보조)
핵심 원칙:    "기계적 방아쇠는 시스템이 당기되, 레이더 해상도는 외부 지성으로 높인다"
              Fact(시스템 지표) vs Narrative(외부 인사이트) 철저 분리
              절대 헌법(0~4순위 룰)은 어떤 외부 정보로도 훼손 불가
```

### 목적
구글 시트 + GAS로 운영 중인 크로노스 함대 투자 시스템을 Python + Streamlit으로 확장합니다.
GAS는 텔레그램 실시간 알림 전용으로 유지하고, Streamlit은 시각화·분석·AI 분석 역할을 담당합니다.

### 크로노스 함대 — 단기·중기·장기 목표

단기 목표 (2026년 내)

"전투 교범을 완성하고, 매일 사령부가 작동하게 한다"
7개 페이지를 모두 구현하여 데이터 수집부터 AI 분석까지 하나의 흐름으로 연결한다. 매매 기록·투자 일지·외부 지성 검증이 자동으로 축적되며, 어떤 컴퓨터에서도 GitHub와 구글 드라이브만으로 즉시 작전을 재개할 수 있는 완전한 시스템을 완성한다.

핵심 체크리스트:
 7페이지 전부 구현 완료
 격발 단계 현황판 (현재 위치 한눈에 파악)
 이행 체크박스 → 매매 달력 자동 연동
 투자 일지 + 정기 리뷰 시스템 가동
 정보 장교실 (Bloomberg·MacroCompass 검증)
 구글 드라이브 자동 백업 + CSV 내보내기
 새 컴퓨터에서 10분 안에 시작 가능한 환경

중기 목표 (2027~2028년)

"시스템이 스스로 학습하고, 사령관은 판단만 한다"
레짐 판정 엔진이 4사분면(성장·인플레이션 방향)과 변동성 표면(VIX Term Structure)을 반영해 더 정교해진다. 각 자산의 변동성을 역가중한 동적 비중 조정이 고정 비중을 보조하고, 칼마 비율 실시간 모니터링으로 전략 자체의 건강 상태를 감시한다. 매매 일지와 AI 리뷰가 2년간 축적되어 사령관 본인의 행동 편향 패턴이 데이터로 드러나기 시작한다.

장기 목표 (2029년 이후)

"개인이 운용하는 가장 정교한 올웨더 시스템. 브리지워터의 철학, AQR의 팩터, 소로스의 재귀성 감지를 한국 투자자 현실에 맞게 융합한 나만의 원칙 체계를 완성한다"

### 핵심 포트폴리오 (v5.0)
| 티커 | 비중 | 역할 | 밴드(Min/Max) |
|------|------|------|---------------|
| QLD  | 20%  | 나스닥 2x 레버리지 (주력 엔진) | 15% / 40% |
| RSSB | 20%  | 주식+채권 스태킹 (글로벌 뼈대) | 16% / 25% |
| EDV  | 10%  | 초장기 국채 (딥바이 탄약) | 7% / 14% |
| CTA  | 10%  | 추세추종+캐리 (전천후 중추) | 7% / 14% |
| KMLM | 10%  | 추세추종 (특수 별동대) | 7% / 14% (인플레 20%) |
| RSSY | 10%  | 캐리 (보급 기지) | 7% / 14% (침체기 15%) |
| GDE  | 10%  | 주식+금 (스태그 방어) | 7% / 14% (인플레 20%) |
| AVUV | 10%  | 소형가치주 (팩터 기동대) | 7% / 14% |
| 위성 | 0~5% | 개별주/코인 (Fun) | 0% / 5% Hard Cap |

### 현재 실제 보유 현황 (2026-04-03 기준)
| 티커 | 수량 | 평균매수가 | 현재가 | 현재비중 | 목표비중 | 비고 |
|------|------|-----------|--------|---------|---------|------|
| QLD  | 139주 | $71.54 | $62.60 | 17.31% | 20% | |
| RSSB | 332주 | $29.23 | $27.53 | 18.18% | 20% | |
| EDV  | 71주  | $67.34 | $64.74 | 9.14%  | 10% | |
| RSST | 162주 | $30.30 | $28.80 | 9.28%  | 10% | CTA로 교체 예정 |
| KMLM | 174주 | $27.69 | $28.34 | 9.81%  | 10% | |
| RSSY | 263주 | $21.88 | $22.69 | 11.87% | 10% | |
| GDE  | 66주  | $72.11 | $63.13 | 8.29%  | 10% | |
| AVUV | 44주  | $104.98| $111.42| 9.75%  | 10% | |
| SGOV | 10주  | $98.32 | $100.43| 2.00%  | 0%  | 파킹 실탄 |
| CRWD | 1.82주| $438.79| $399.12| 1.45%  | 0.5%| 위성 |
| ISRG | 1주   | $450.80| $452.07| 0.90%  | 0.5%| 위성 |
| GOOGL| 2.25주| $266.39| $295.77| 1.32%  | 3%  | 위성 |
| NVDA | 2주   | $182.31| $177.39| 0.71%  | 1%  | 위성 |

> ⚠️ RSST는 현재 보유 중이나 v5.0 목표에서 제외. CTA로 교체 예정.

### GitHub 저장소
- URL: https://github.com/pool7816-maker/chronos-fleet.git
- 기본 브랜치: master
- 데스크탑 로컬 경로: D:\chronos-fleet
- 노트북 로컬 경로: C:\chronos-fleet

### DB 경로 (구글 드라이브 공유)
- 구글 드라이브: `G:\내 드라이브\chronos-fleet-db\chronos.db`
- 드라이브 문자는 컴퓨터마다 다를 수 있음 (G/H/I 자동 탐색)
- `database.py`의 `_find_db_path()` 함수가 자동 탐색
- 구글 드라이브 못 찾으면 로컬 `data/chronos.db`로 fallback

### 역할 분담
```
GAS (구글 시트)              Python + Streamlit
─────────────────────        ──────────────────────────
실시간 데이터 수집 (30분)    시각화·분석·과거기록
텔레그램 격발 알림           백테스트·BM 비교
기존 시스템 유지             AI 분석 (Claude API)
                             매매 달력·세금 계산
                             레짐 판정 엔진 (regime.py)
                             매매 지시서 생성
                             투자 일지·리뷰
                             외부 지성 융합 (정보 장교실)
```

---

## 2. 투자 방법론 완전 요약 (Strategy + Tactics)

> ⚠️ 이 섹션은 원본 투자 방법론(Strategy + Tactics 문서)의 핵심 룰을 코드 구현에 필요한 수준으로 정리한 것입니다. 원본의 모든 룰 번호(§1~§8, Annex D)를 병기하여 추적 가능하게 합니다.

### §1. 규칙 우선순위 체계 (0~4순위)

시스템의 모든 의사결정은 아래 우선순위를 준수합니다. 상위 룰이 발동되면 하위 룰은 즉각 덮어쓰기(Override)됩니다.

```
👑 0순위 — 절대 헌법 (Absolute Constitution)
  1. 절대 생존 원칙 (Survival 5% Rule): 어떤 극단적 위기에서도 각 자산을 0%로 만들지 않는다. 최소 5% 보존.
  2. 위성 통제 룰 (Satellite Hard Cap): 위성(Fun) 계좌 비율 전체 자산의 5% 초과 불가.

🚨 1순위 — 거시 및 침체 통제 (Macro & Stagnation Override)
  1. 모래시계 규칙: QQQ 200일선 하향 6개월 이상 지속 시 모든 매수 중지, SGOV 파킹.
     (단, QQQ MDD -30% 진입 시 딥바이 프로토콜로 강제 전환)
  2. 거시 경제 셧다운 필터: QQQ MDD -20% 이하 + Annex D Yellow/Red Light 시 모든 레버리지 즉시 매수 보류.

🌪️ 2순위 — 공포 제어 (Panic Control)
  1. VIX 30 이상 돌파 시 모든 신규 매수 중지, SGOV 파킹.
     예외: Annex D Green Light 시 선발대(매도금 40%, QQQ 1배수) 즉시 허용.
  2. 이후 QQQ 20일선 3일 안착 + VIX 조건 충족 시 신호등 등급에 따라 분기 집행.

⚔️ 3순위 — 전술 교전 (Combat Protocol)
  1. QQQ MDD -10% 돌파 시 평시 밴드 리밸런싱 중단, 전시 체제 전환.
  2. 위기 성격(인플레/디플레 등) 식별 → 수익권 타깃 자산 분할 매도(Double Tap) → 실탄 확보.
  충돌 해결: MOVE Override와 딥바이가 동시 발동 시 MDD 교전 수칙 최우선 적용.

⚖️ 4순위 — 평시 유지 (Peacetime Maintenance)
  1. 각 자산 밴드 이탈 시 즉각 리밸런싱.
  2. [동적 밴드 축소] QLD 30% 돌파 대세 상승장 시, 나머지 자산 Min 7% 강제 매수 중지 (생존 5% 유지).
```

### §2. 핵심 행동 프로토콜

#### §2-A. 적립 (Accumulation)
```
1. 세액공제 우선: 연금저축+IRP 합산 900만원/연 → 월 75만원 최우선 배정
2. 잔여 전액 → 제1전단(일반 계좌)

3. 일반 계좌 적립 규칙 (평시 VIX < config VIX_WEATHER["caution"] 미만):
   [Step 0 — 밴드 미달 우선 충전]
     적립금 투입 전 8개 자산 비중 점검 → Min 이하 이탈 자산 우선 충전
     미달 자산 복수 시 Target 대비 괴리율 큰 순서로 배분
   [Step 1 — 승자 독식 보급]
     Step 0 충전 후 잔여 적립금 → 최근 1개월 수익률 1위 자산에 전액 투입
     Max 도달 시 2순위로 넘김
   ※ VIX가 VIX_WEATHER["caution"](현재 25) 이상 시 Step 0·1 즉각 중지
```

#### §2-B. 자본 투사 및 집행 (Capital Projection)
```
등급별 투입 속도 (포트 대비 %):
  Light  (10% 미만):   즉시 일괄 투입
  Medium (10~30%):     3개월 분할 (월 33%)
  Heavy  (30% 이상):   6개월 분할 (월 16%)

⚠️ SKEW 감속 장치 (Medium/Heavy 전용):
  SKEW ≥ 145 → 해당 월 투입분 50% 축소, 축소분 SGOV 비축
  SKEW < 130 복귀 시 정상 복귀, 비축분 다음 투입에 합산
  ※ MDD -20% 가속 진입 옵션 발동 시 SKEW 감속 즉시 무효화

SGOV 통합 풀: 분할 대기금, 딥바이 실탄, 모래시계 비축금, 듀얼 모멘텀 파킹금 등
  모든 대기 자금을 하나의 SGOV 풀로 관리. 격발 시 총 잔고 기준 비율 계산.

가속 진입 옵션: QQQ MDD -20%(2단계) 진입 시 분할 대기금 전액 SGOV 합산 → 딥바이 투입
```

#### §2-C. 리밸런싱 (Rebalancing)
```
1. QLD 방임 (Let run): 평시 40%까지 매도 없음
2. 평시 트리거 리밸런싱: 밴드 이탈 시 즉각 리밸런싱
3. 준전시 자본 통제: VIX 20 돌파 시 §3-A 듀얼 모멘텀 룰 우선
4. 전시 통제권 전환: QQQ MDD -10% 시 리밸런싱 매수 전면 중지, 딥바이만 허용
5. 연말 세금 추수: 매년 12월 20일경 평가손실 종목 매도 후 즉시 재매수
```

#### §2-D. 통합 딥바이 프로토콜 — "크로노스의 창"

> ⚠️ 이 프로토콜은 2026년 4월 MDD 백테스트(627개 조합, QQQ 20년) 결론을 반영하여 업그레이드되었습니다.
> 핵심 변경: (1) -15% 경보 단계 신설 (2) 위기 알파 수확 타이밍 원칙 추가 (3) 4단계(-40%) 삭제, 3단계에 흡수

```
작전 구역: 오직 제1전단(일반 계좌) 내에서만 수행
MDD 산출: 미국 정규장 마감 종가 기준 (현재가 - 52주 고가) / 52주 고가 * 100

[전술 원칙] "매도는 즉시, 매수는 확인 후 (Sell Immediately, Buy on Confirmation)"
  매도와 매수 사이에 반드시 SGOV 파킹을 통한 시차(Time Gap)가 존재

[사전 행동] 적군 식별 및 타깃 지정:
  MDD 경보 시 수익률 데이터 확인 → 수익권(+) 자산을 수익률 상위 순서로 타깃 지정
  수익권 자산 없을 시 손실률 최소 자산(Least Red Asset)을 타깃으로 지정
  
  시나리오 A (디플레/시스템 위기): 주식 폭락 + 금리 급락 → EDV, RSSB 수익권
  시나리오 B (인플레/스태그):     금/원자재 폭등 + 주식·채권 하락 → GDE, KMLM 수익권
  시나리오 C (빅테크 버블 붕괴):  나스닥 폭락 + 중소형주 방어 → AVUV/QUAL 수익권
  시나리오 D (횡보/복합 하락):    뚜렷한 추세 없이 혼조 → RSSY, CTA 수익권
  ※ 시나리오는 참고 분류. 실제 타깃은 반드시 수익률 데이터 기준 확정.
```

##### 교전 수칙 통합 매트릭스 (Defcon Levels — v4.0 백테스트 반영)

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 🚨 1단계: QQQ MDD -10% ~ -14.9%                                       │
│                                                                        │
│ [매도] 1순위 수익 자산 Min 10%까지 매도 → 전액 SGOV                     │
│   ⚠️ 위기 알파 보존 원칙: 방어 자산(KMLM/EDV/CTA)이 아직 위기 알파를   │
│   충분히 터뜨리지 않은 상태(-10% 시점)에서는 이들의 매도를 자제.        │
│   수익률이 +인 비방어 자산(RSSB, GDE, AVUV, RSSY 등)을 우선 타깃.      │
│                                                                        │
│ [매수] 선발대 + 본대 2단 기어 변속 (아래 공통 프로토콜 적용)            │
├─────────────────────────────────────────────────────────────────────────┤
│ ⚡ 경보: QQQ MDD -15% (v4.0 신설 — 상태 알림용 Flag)                     │
│                                                                        │
│ [기존 행동 유지 및 모니터링 추가]:
⚠️ 주의: 이 단계 도달 시 '매수/매도 없음'의 의미는 신규 룰이 없다는 뜻이며, 1단계(-10%)에서 이미 발동한 밴드 매도 및 분할 매수 룰은 절대 중단시키지 않고 백그라운드에서 계속 진행(유지).
동시에 아래 항목에 대한 감시 체계를 가동한다:                                    │
│   (1) KMLM, CTA, EDV의 1M/3M 수익률 확인 — 위기 알파 발현 여부 체크    │
│   (2) SGOV 통합 풀 잔고 확인                                           │
│   (3) 2단계 격발 조건(Annex D, 이평선) 사전 점검                       │
│   (4) 역 VIX 트리거(VIX>40 or VIX>35+PC_EQUITY MA5≥0.85) 근접 여부    │
│   (5) QLD 컷로스 발동 여부 확인 (60일선/120일선 하향 돌파 상태)         │
├─────────────────────────────────────────────────────────────────────────┤
│ 🔥 2단계: QQQ MDD -20% 돌파                                            │
│                                                                        │
│ [매도] 1·2순위 자산 Min 7%(RSSB 16%)까지 매도                           │
│   ⚠️ 위기 알파 수확: -20% 시점은 방어 자산(KMLM/CTA/EDV)이 위기 알파를│
│   터뜨려 +10~20% 수익권인 구간. 가장 비싼 가격에 매도하여 실탄 극대화. │
│   백테스트 결론: 이 시점에서 방어 자산을 파는 것이 수학적 최적점.       │
│                                                                        │
│ [매수] 선발대 + 본대 2단 기어 변속 (아래 공통 프로토콜 적용)            │
│   Annex D 가속 룰: Green Light 확정 시 20일선 3일 안착 즉시              │
│                     SGOV 60% 전체 QLD 일괄 투하 (60일선 불요)            │
├─────────────────────────────────────────────────────────────────────────┤
│ ☠️ 3단계: QQQ MDD -30% ~ (기존 4단계 흡수)                              │
│                                                                        │
│ [매도] 타깃 자산 절대 생존 밴드 5%(RSSB 10%)까지 매도                   │
│   MDD -30% 이상 진입 시: 타깃의 40%를 즉시 수확, 60%는 위기 알파 추가  │
│   상승 대기. 이후 고점 대비 -5% 하락 시 대기분도 즉시 SGOV 대피.       │
│                                                                        │
│ [매수] 모래시계 제약 즉시 해제(Override). SGOV 전량 딥바이 투하.         │
│   ※ 기존 4단계(-40%)는 삭제. 백테스트 결론: QQQ 기준 -40% 도달은       │
│   20년간 GFC(2008) 1회만 발동. 10% 비중이 20년간 잠자므로 3단계에 흡수. │
└─────────────────────────────────────────────────────────────────────────┘
```

##### 2단 기어 변속 (Gear-Shift 40:60) — 전 단계 공통

```
[전술 원칙] "떨어지는 칼날은 방패(QQQ 1배수)로 막고, 추세가 회복되면 창(QLD 2배수)으로 찌른다"

🛡️ 선발대 (매도금의 40%) — Annex D 신호등 판독:

  🟢 Green Light (샴룰 < 0.25 AND HY < 3.5%):
    선발대: 매도금의 40% → QQQ(1배수) 즉시 VWAP 매수. 60% SGOV 파킹.
    본대 1차: 20일선 3일 안착 + VIX 45↓ → SGOV 절반 QLD(2배수) 투하 + 보유 QQQ→QLD 스위칭.
    본대 2차: 60일선 돌파 + VIX 30↓ → 잔여 SGOV 전량 QLD(2배수) 최종 투하.

  🟡 Yellow Light (샴룰 0.25~0.5 OR HY 3.5%~5.0%):
    선발대: 없음. 100% SGOV 파킹.
    본대 1차: 20일선 3일 안착 + VIX 45↓ → SGOV 절반 QQQ(1배수) 투하.
    본대 2차: 60일선 돌파 + VIX 30↓ + Yellow 해소 → QQQ→QLD 스위칭 + 잔여 SGOV QLD 투하.

  🟡 Yellow 심화 (HY 5.0%~6.0% AND 샴룰 < 0.5):
    선발대: **[초기 실탄 총액]**의 20%만 QQQ(1배수) 매수 (기존 40%에서 축소). 나머지 80%는 SGOV 파킹.
    본대 1차: 20일선 3일 안착 + VIX 45↓ → **[초기 실탄 총액]**의 40%를 QQQ(1배수) 투하. (이 시점 SGOV 잔액은 40% 남음)
    본대 2차: 60일선 돌파 + VIX 30↓ + Yellow 해소 → 보유 QQQ→QLD 스위칭 + **[초기 실탄 총액]**의 나머지 40%(잔여 SGOV 전량) QLD 최종 투하.
    무기: Yellow Light 룰 동일 (QQQ → Yellow 해소 후 QLD)
    논리: HY 5~6%는 수급 발작일 수도, 진짜 침체 초입일 수도 있는 회색지대.
          선발대를 절반으로 줄여 위험을 제한하되, 완전 차단은 하지 않음.
          축소된 20%p는 본대 1차·2차 격발 시 각 10%p씩 추가하여 회수.
     ※ 주의: 코딩 시 비율 계산의 꼬임을 방지하기 위해, 이 단계의 모든 투입 기준점은 '현재 SGOV 잔고'가 아닌 '최초 자산을 매도하여 확보한 실탄 총액'으로 고정하여 20:40:40 분할을 강제.     
  
  🔴 Red Light (샴룰 ≥ 0.5 OR HY ≥ 6.0%):
    선발대: 없음. 100% SGOV 파킹.
    본대 1차: 60일선 돌파 + VIX 30↓ → SGOV 절반 QQQ(1배수) 투하. (20일선으로는 격발 불가)
    본대 2차: Red 해소(샴룰 < 0.5 AND HY < 6.0%) 확인 후 QQQ→QLD 스위칭 + 잔여 SGOV QLD 투하.

  ⚠️ 충돌 원칙: 두 지표가 다른 신호 시 항상 더 보수적 등급 적용.

🔥 극단 공포 합류 예외 (Extreme Fear Convergence Override):
  발동: F&G ≤ 20 AND Bull-Bear ≤ -30 AND VIX ≥ 30 — 세 조건 동시 충족
  행동: Yellow Light를 Green Light와 동일 취급 → 선발대(40%) QQQ 즉시 매수 허용
  제한: 선발대(40%)에만 적용. 본대(60%)는 기존 Yellow 룰 유지. Red Light 시 미적용.

⚡ VIX 크러시 예외 (Rule 3):
  QQQ 이평선 돌파 시점에 VIX ≤ 25 급락 → 3일 안착 대기 무시, 즉각 해당 트랜치 투하.

🚨 실탄 징발 (Rule 4):
  목표 실탄 부족 시 차순위 자산(Least Red) 비중을 깎아 딥바이 할당량 충족.
  최소 실탄 확보 쿼터: 2단계 진입 시 계좌의 10% / 3단계 진입 시 계좌의 20%.

🔒 전시 매수 금지 (Rule 5):
  전시(MDD -10% 이하)에서 RSSY·AVUV가 Min(7%) 이탈해도 물타기 금지.
  CTA·KMLM은 딥바이 타깃으로 활용 가능하나 물타기(하한 복귀 매수)는 동일 금지.
  모든 화력은 QQQ, QLD, SGOV 3가지에만 독점 집중.
```

##### 역 VIX 트리거 — 오버슈팅 수확 (선택 사항)
```
발동 (택일):
  (A) VIX > 40 (단독)
  (B) VIX > 35 AND PC_EQUITY 5일 MA ≥ 0.85

실행: 각 단계별 매도 밴드 제한 무시, 자산을 10~20% 더 과감하게 매도 → 전액 SGOV
논리: 극단치에서 방어 자산의 오버슈팅(위기 알파)이 최고점 → 최고가 매도 기회
```

##### 주문 집행 프로토콜 (§2-D-1)
```
1. 선발대 강습 (MDD 도달 당일):
   자산 매도: VWAP 주문으로 평균가 수익 확정
   Green Light: 매도금 40% → QQQ LOC 또는 장마감 시장가 즉시 매수. 60% SGOV 지정가.
   Yellow/Red: 100% SGOV 파킹. 이후 등급별 격발 조건에 따라 집행.

2. 본대 투입 (2단 기어 변속):
   격발 조건 달성 확실시 되는 날 장마감 LOC 또는 익일 시가 시장가.
   1차 격발: SGOV 잔량의 절반 / 2차 격발: 남은 SGOV 전량
```

##### 컷로스 vs 딥바이 충돌 해결 (v3.1에 누락 — v4.0 복원)
```
QQQ 60일/120일선 하향 돌파(컷로스 조건)와 MDD -10%(교전 수칙)가 동시 발생 시, 시스템은 반드시 아래 순서(Step 1~3)대로 락다운(Lock-down) 처리:
  Step 1. [매도 최우선]: QLD 컷로스(30% 또는 20%로 비중 축소) 매도 주문을 최우선으로 집행.
  Step 2. [잔고 동기화]: Step 1 매도 체결로 인해 증가한 SGOV 총 잔고를 시스템 메모리(통합 풀 잔고)에 즉시 업데이트.
  Step 3. [딥바이 실행]: 업데이트된 최종 SGOV 통합 잔고와 남은 자산 비중을 기준으로, MDD 딥바이 프로토콜(타깃 자산 매도 및 40:60 딥바이 투하)을 이어서 수행.
  논리: 레버리지의 하락 가속을 먼저 끊어낸 후 딥바이 진행이 생존에 유리
```

#### §2-E. 재량 오버레이 — QLD 컷로스 룰 (v3.1에 누락 — v4.0 복원)
```
QLD의 폭주와 제어 (QQQ 이평선 기준):
  Let Run (40%): QQQ가 60일선 위 → 상한선까지 확장 허용

  1차 경보 (QQQ 60일선 하향 돌파 종가): 비중 40% → 30%로 축소
  2차 경보 (QQQ 120일선 하향 돌파 종가): 비중 30% → 20%로 추가 축소
  
  ⚠️ 미적용 조건: QLD 현재 비중이 이미 20% 이하면 컷로스 미적용
  (목적: 과팽창 거품 제거. 저비중 상태에서 추가 매도 방지)

위성(Fun): 5% Hard Cap. 초과 즉시 매도 → 본대(QLD) 귀속.
```

#### §2-F. 상시 세금 추수 (Opportunistic TLH)
```
실행: 연중 상시
트리거: 특정 자산의 평가 손실액 > max(포트 총액의 0.5%, 250만원)
행동: 즉시 전량 매도 → 실현 손실 확정 → 당일/익일 동일 수량 재매수
⚠️ 전시(MDD -10% 이상) 중 전면 중단. 전시 매도는 딥바이 실탄 확보 목적만.
```

#### §2-G. KMLM 특별 세금 통제
```
금융소득 종합과세 한도(현행 2,000만원) 초과 방지
KMLM 연말 특별 분배금(거대 배당) 모니터링 → Max 10% 엄격 관리
필요시 배당락일 전 전량 매도 후 재매수(양도차익 변환) 병행
```

#### §2-H. 팩터 순환 기동 AVUV ↔ QUAL (v3.1에 누락 — v4.0 복원)
```
측정 주기: 매월 마지막 영업일 (월 1회)

[우량주 대피 룰] (AND 조건):
  조건 1: HY스프레드 ≥ 4.5%
  조건 2: 최근 3M AND 6M 누적 수익률 모두 AVUV < SPY
  행동: AVUV 전량 매도 → QUAL 10% 스위칭
⚠️ 외부 엔진(LAYER 2 / 8-Phase 등) 충돌 방지 강제 룰 (Override):
만약 외부 매크로 판독 엔진이 침체 국면(⑦,⑧) 등으로 AVUV 진입을 지시하더라도, 본 시스템의 '우량주 대피 룰(HY스프레드 ≥ 4.5%)'이 발동된 상태라면 시스템은 외부 지시를 전면 무시(Override)하고 QUAL을 강제 매수 및 유지. (신용 경색 리스크 방어가 외부 시그널보다 최우선)

[소형주 진격 룰] (AND 조건):
  조건 1: HY스프레드 < 4.0%
  조건 2: 최근 3M AND 6M 누적 수익률 모두 AVUV > SPY
  조건 3: RSP/SPY 비율 최근 3M 상승
  행동: QUAL 전량 매도 → AVUV 10% 재진입

예외: 스위칭 후 최소 2개월 포지션 유지 (역스위칭 방지)
회색지대: HY 4.0~4.5% 또는 모멘텀 엇갈림 시 현 포지션 유지
⚠️ 전시(MDD -10% 이상) 중 신규 스위칭 중단. 보유 포지션 현상 유지.
```

### §3. 시장 레짐 및 VIX 최상위 통제

#### §3-A. VIX 기반 기상도 (v3.1에 누락 — v4.0 복원)
```
🟢 순항 (VIX < 25): 
  평시 적립 (승자독식 + 밴드 미달 우선 충전)
  QLD 40%까지 매도 없이 Let Run

🟡 경계 (VIX 25~35) — 전시 대비 태세 전환:
  승자독식 중단 → 듀얼 모멘텀 자본 통제:
    1. 신규 자본: 1위 자산 식별 → 
       [조건 A] 1위 자산이 20일선 위: 50% 1위 자산 매수 / 50% SGOV 파킹
       [조건 B] 1위 자산도 20일선 아래: 100% SGOV 전액 파킹
    2. 내부 자본: Max 이탈 리밸런싱 매도금 → 전액 SGOV 귀속 (재매수 금지)

🔴 태풍 (VIX 35 이상):
  원칙적 신규 매수 중지.
  딥바이 발동 중:
    Green Light → 선발대(40% QQQ 1배수) 즉시 허용
    Yellow Light → 100% SGOV → 20일선 3일 안착 후 40% QQQ
    Red Light → 100% SGOV

🔵 반격 (QQQ 20일/60일 돌파 + VIX 하락):
  태풍 국면 비축 SGOV → 2단 기어 변속 룰에 따라 분할 스위칭
```

#### §3-B. 휩소(Whipsaw) 방지 필터
```
QLD 매수 후 데드캣 바운스 발생 시:
  이미 발사된 QLD는 Hold. 다시 VIX 태풍 룰(VIX_WEATHER["danger"] 이상, 현재 35) 적용하여 다음 달부터 SGOV 비축 재시작.
  (Double Tap 분할 매수와 VIX 통제의 조화)
```

### §4. 리스크 가드레일

#### §4-A. 모래시계 규칙 (Stagnation Defense)
```
발동 (AND):
  1. QQQ MDD 2단계(-20%) 이상 발동 상태
  2. QQQ 200일선 하향 6개월 경과

실행 (투트랙):
  1. 내부: QLD 비중 5%p 감축(20%→15%), 자금으로 RSSY 15%로 증액
     (현재 비중 이미 15% 미만이면 추가 매도 없음)
  2. 외부: VIX 무관 모든 딥바이 QLD 진입 잠정 중단. 적립금+보너스 100% SGOV 비축.

해제: QQQ 주간 종가 200일선 상향 돌파 안착
  → RSSY 임시 5% 원복 매도 + SGOV 전량 QLD 융단 폭격 + 평시 규칙 복귀

병행 통제 (모래시계 + MDD):
  모래시계 작동 중이어도 MDD 1·2단계 경보 시 자산 매도(실탄 확보)는 정상 집행
  단, 매수(QQQ 투입)는 전면 보류 → SGOV에 묶어둠
  MDD -30% 이하(3단계) 진입 시 모래시계 즉시 해제 → SGOV 전량 딥바이 투입
```

#### §4-1. MOVE Override — 채권 시장 발작 제어
```
MOVE < 105: 안정. RSSB 정상 운용.
MOVE 105~115: 경계. RSSB 적립 제외. 현 비중 유지. 115 돌파 모니터링.
MOVE ≥ 115 AND TLT 1M 마이너스: 발동 → RSSB 20%→15% 즉시 축소.
  (RSSB 이미 20% 미만이면 추가 매도 없이 적립 제외로 대체)
  ※ MOVE 115+ 이지만 TLT 플러스(디플레 위기)면 미발동

확보 5% 자본 이동 — 위기 성격 연동:
  인플레/스태그 (SPY·TLT 동반↓ + GLD·KMLM+):
    DXY 1M 양수(달러 강세): KMLM 우선
    DXY 1M 음수(달러 약세): GDE 우선
  디플레/금융위기 (주식↓ + 금리↓ + TLT+):
    EDV 또는 RSSB 중 1M 수익률 상위
  횡보/복합 (전 자산 혼조):
    RSSY 1M + 확인 후 투입. 마이너스면 SGOV.
  판정 불명확: 전액 SGOV.

해제: MOVE < 100 → 피신 자금 전량 매도 → RSSB 20% 원상 복구
```

#### 인플레/스태그 특수 기동 (GDE/KMLM 밴드 확장)
```
6-a. 사전 경보:
  조건: T10YIE > 2.5% AND WTI 1M > +15% (선행 감지 강화)
  행동: GDE/KMLM 상한선 14% → 17%로 사전 확장 준비 (승자독식/듀얼 모멘텀 시 17% 허용)
  해제: T10YIE ≤ 2.3% OR WTI 1M ≤ +5%
  히스테리시스: 발동 중이면 해제 조건 충족까지 17% 유지

6-b. 본 발동:
  식별: SPY AND TLT 1M 동반 하락 AND GLD 또는 KMLM 1M 플러스
  행동: 해당 자산 상한선 → 20% 일시 확장
  청산: 비중 20% 도달 또는 고점 대비 -5% 하락 → 즉시 10%까지 매도 → QLD 저가 매수 재원
  ※ 6-a와 6-b는 독립적. 6-a 발동 중 6-b 추가 충족 시 17%→20% 즉시 격상.
```

#### 국면 식별의 수치화
```
인플레/스태그 식별: 최근 20거래일 기준 SPY AND TLT 모두 마이너스 AND GLD 또는 KMLM 플러스
국면 세분화 (구리/금 비율 보조):
  비율 상승: 실물 수요 잔존 → 스태그 → GDE/KMLM 우선
  비율 하락: 실물 수요 붕괴 → 디플레/침체 → EDV/RSSB 우선
```

### §5. 환율 정책 (FX Policy)
```
역할: 자동 실행 아닌 의사결정 보조
z-score = (현재 USD/KRW - 5년 평균) / 5년 표준편차
과강세(-2σ) 또는 과약세(+2σ) 시 적립금 분할 집행 제안 가능. 최종 결정은 캡틴.
```

### Annex D: 통합 자본 순환 대시보드 (거시 경제 셧다운 필터)

```
🔍 2대 핵심 지표:

  샴 룰 (Sahm Rule):
    < 0.1:   정상 → Green
    0.1~0.25: 주의 → Green 유지, 모니터링
    0.25~0.49: 경계 → HY 교차 판정 필수 (HY < 4.0% → Green / HY ≥ 4.0% → Yellow)
    ≥ 0.5:   침체 확정 → Red 단독 발동

  하이일드 스프레드 (HY Spread):
    < 3.5%:      안정 → Green
    3.5%~4.5%:   주의 → Yellow (샴룰 교차 판정)
    4.5%~5.9%: 경계 → Yellow 심화 (주의 요구)
    ≥ 6.0%: 위험 → Red 단독 발동 (극단적 신용 경색)

📡 보조 확인: T10Y2Y (장단기 금리차)
  샴룰 0.25~0.5 + T10Y2Y 최근 6M 내 역전→정상화 전환 이력 → 판독 주기 월간→주간 격상

🔔 조기 경보: UMCSENT (미시간 소비자심리)
  < 55 시 판독 주기 월간→주간 격상. ≥ 60 복귀 시 월간 원상.
  단독으로 매매 행동 트리거 없음.

📊 기관 심리: BofA FMS 현금 비중
  ≥ 5.0%: 역발상 매수 신호권 (샴룰 회색지대에서 Green 쪽 판정 보조)
  4.0~5.0%: 중립
  3.5~4.0%: 과열 접근 → 모니터링
  < 3.5%: 기관 과열 → 시장 고점 경계 감도 상향
  단독 매매 트리거 없음. 월간 레짐 점검 시 참조.

🛑 행동 프로토콜:
  MDD -20% 이하 진입 시 Annex D 신호등 → §2-D의 Green/Yellow/Red Light 적용
  🚀 가속 투하 (Green 확정): 20일선 3일 안착 즉시 SGOV 60% 전체 QLD 일괄 투하
  🔴 제동 (Yellow/Red): §2-D의 등급별 프로토콜 그대로 적용
```

### §8. 시스템 건전성 검토 프로토콜
```
주기: 매 분기 분기 리뷰 작성 완료 후 의무 수행
  1. 백테스팅: 지난 분기 시장 움직임을 현행 룰에 적용 → 실제 행동과 비교
  2. 블랙 스완 시뮬레이션: VIX 100 + -20% 폭락 시 긴급 프로토콜 정상 작동 여부
  3. 장기 횡보 시뮬레이션: 1년 박스권 시 레짐 판정의 적합성
  4. 규칙 적합성: 너무 민감/둔감한 매개변수 검토
  5. 최종 결론: 유지/수정/업그레이드 결정
```

---

## 3. 현재 파일 구조와 역할

```
D:\chronos-fleet\  (또는 C:\chronos-fleet\)
│
├── config.py                  ← ★ 핵심 설정 파일. 지표·BM·판정기준·밴드·MDD 레벨 모두 여기서 관리
├── database.py                ← SQLite DB 초기화·저장·조회 함수 모음 + 구글 드라이브 경로 탐색
├── collect_all.py             ← 전체 수집 통합 실행 (--dry 옵션 지원)
├── app.py                     ← ★ Streamlit 진입점 ✅
├── import_trades.py           ← 과거 거래내역 일괄 임포트 스크립트 (249건 완료)
├── check_holdings.py          ← 현재 보유수량 확인 유틸리티
├── requirements.txt           ← pip 설치 목록 (미생성 — 우선순위 1)
├── collect_indicators.py      ← 레거시 (보존용, 사용 안 함)
│
├── collectors/                ← 데이터 수집 모듈
│   ├── __init__.py
│   ├── fred.py                ← FRED API 수집 ✅ (신규 지표 ICSA/DFII10/T5YIE/PPIACO/PCE 추가 예정)
│   ├── yahoo.py               ← Yahoo Finance 수집 ✅
│   ├── cboe.py                ← CBOE 풋콜비율·SKEW ✅
│   └── fear_greed.py          ← CNN Fear&Greed ✅
│
├── analyzers/
│   ├── __init__.py
│   ├── sma.py                 ← QQQ 20일선·60일선 안착 판정 ✅
│   └── regime.py              ← ★ 레짐 판정 엔진 ✅ (2단 기어 변속·컷로스·VIX 기상도 반영 필요)
│
├── pages/
│   ├── 01_dashboard.py        ← 현재 전황판 ✅ (격발 단계·기어 상태·VIX 기상도 등 추가 필요)
│   ├── 02_manual_input.py     ← 수동 입력 허브 ✅
│   ├── 03_history.py          ← 과거기록+투자일지 ✅ (Tab1~5)
│   ├── 04_trades.py           ← 매매 달력 + 세금 계산 ✅
│   ├── 05_comparison.py       ← 포트폴리오 현황 + BM 비교 ✅
│   ├── 06_backtest.py         ← 백테스트 ✅ (Tab1~3, yfinance+공통시작일)
│   ├── 07_ai_analysis.py      ← AI분석+정보장교실 ✅ (Claude API, 5종버튼)
│
├── tests/
│   ├── __init__.py
│   └── test_collectors.py     ← 자동화 테스트 17개 ✅
│
├── data/                      ← .gitignore 대상
│   └── chronos.db             ← SQLite DB (구글 드라이브 공유)
│
├── .gitignore
└── venv/
```

---

## 4. 데이터 흐름도

```
[외부 데이터 소스]
  FRED API          → collectors/fred.py       ┐
  Yahoo Finance     → collectors/yahoo.py      ├→ collect_all.py → database.py → chronos.db
  CBOE CDN          → collectors/cboe.py       ┤    ↓ (매일 자동 백업)
  feargreedmeter    → collectors/fear_greed.py ┘  구글 드라이브 backup/
  수동 입력          → pages/02_manual_input.py → database.py → chronos.db
  외부 리포트 (복붙) → pages/07_ai_analysis.py → external_intelligence 테이블

[DB → analyzers → Streamlit 페이지]
  chronos.db
    ├── market_indicators       → regime.py → regime_log 저장
    ├── portfolio_etf           → 01_dashboard (ETF 현황)
    ├── qqq_sma                 → 01_dashboard (격발 판정)
    ├── put_call_history        → 01_dashboard, 03_history
    ├── hysteresis_state        → 01_dashboard (경보 요약)
    ├── trades                  → 04_trades (매매달력·세금)
    ├── portfolio_holdings      → 05_comparison (비중 비교)
    ├── action_log              → 07_ai_analysis (월간 리뷰)
    ├── regime_log              → 01_dashboard, 03_history, 07_ai
    ├── manual_indicators       → 01_dashboard, 03_history
    ├── trade_journal           → 03_history (투자 일지), 07_ai (월간 리뷰)
    └── external_intelligence   → 07_ai_analysis (정보 장교실 아카이브)

[구글 드라이브 공유 구조]
  chronos-fleet-db/
    ├── chronos.db              ← 메인 DB (모든 컴퓨터 공유)
    ├── secrets.json            ← API 키 (FRED + Anthropic)
    ├── config_override.json    ← 컴퓨터별 설정
    ├── backup/                 ← 일별 자동 백업 30일 보관
    ├── export/                 ← CSV 자동 내보내기 (엑셀 호환)
    └── logs/                   ← 수집 로그 누적
```

---

## 5. DB 테이블 스키마 명세

**DB 위치:** 구글 드라이브 `chronos-fleet-db/chronos.db`
**자동 탐색:** `database.py`의 `_find_db_path()` 함수

### market_indicators (시장 지표)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INTEGER PK | 자동증가 |
| date | TEXT | 날짜 (YYYY-MM-DD) |
| keyword | TEXT | 지표 키 (VIX, HY_SPREAD 등) |
| value | REAL | 지표값 |
| created_at | TEXT | 저장 시각 |
- UNIQUE(date, keyword)

### portfolio_etf (포트폴리오 ETF)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT | 날짜 |
| ticker | TEXT | 티커 |
| price | REAL | 현재가 |
| ret_1m/3m/6m | REAL | 기간별 수익률 (%) |
| sma20/60/120/200 | REAL | 이동평균선 값 |
| sma20_st/60_st/120_st/200_st | TEXT | SMA 상태 텍스트 |
| corr_21d/63d/252d | REAL | SPY 대비 롤링 상관계수 |
| mdd_52w | REAL | 52주 고점 대비 MDD (%) |
- UNIQUE(date, ticker)

### qqq_sma (QQQ SMA 판정)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT UNIQUE | 날짜 |
| current | REAL | QQQ 현재가 |
| sma20 | REAL | 20일 이동평균 |
| diff_pct | REAL | 괴리율 (%) |
| consec_days | INTEGER | 연속 안착 일수 |
| status | TEXT | 판정 결과 텍스트 |

### put_call_history
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT UNIQUE | 날짜 |
| pc_total | REAL | 전체 풋콜 비율 |
| pc_equity | REAL | 주식 풋콜 비율 |
| pc_index | REAL | 지수 풋콜 비율 |
| skew | REAL | SKEW 지수 |

### trades (매매 기록)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT | 매매 날짜 |
| ticker | TEXT | 티커 |
| action | TEXT | BUY / SELL |
| quantity | REAL | 수량 |
| price | REAL | 매매가 (USD) |
| amount_krw | REAL | 원화 금액 |
| memo | TEXT | 메모 |
- 현재 249건 저장 (2024-04-08 ~ 2026-03-26)

### manual_indicators (수동 입력 지표)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT | 입력 날짜 |
| keyword | TEXT | 지표 키 |
| value | REAL | 입력값 |
| memo | TEXT | 메모 |
- UNIQUE(date, keyword)

### portfolio_holdings (현재 보유 비중)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT | 입력 날짜 |
| ticker | TEXT | 티커 |
| weight_pct | REAL | 현재 비중 (%) |
| amount_krw | REAL | 원화 평가금액 |
| memo | TEXT | 메모 |
- UNIQUE(date, ticker)

### regime_log (레짐 판정 기록)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT UNIQUE | 날짜 |
| priority | INTEGER | 발동 룰 순위 (0~4) |
| label | TEXT | 🟢/🟡/🟠/🔴 레이블 |
| active_rule | TEXT | 발동 중인 룰 설명 |
| qqq_mdd | REAL | QQQ MDD (%) |
| vix | REAL | VIX 값 |
| vix_ma5 | REAL | VIX 5일 이동평균 |
| vix_weather | TEXT | 순항/경계/태풍 (v4.0 추가) |
| move | REAL | MOVE 채권 변동성 |
| hy_spread | REAL | HY 스프레드 (%) |
| ig_spread | REAL | IG 스프레드 (%) |
| sahm | REAL | 샴룰 값 |
| real_rate | REAL | 실질금리 (TNX-T10YIE) |
| t10y2y | REAL | 장단기 금리차 |
| tnx | REAL | 미국 10년물 금리 |
| skew | REAL | SKEW 지수 |
| pc_equity | REAL | 주식 풋콜비율 |
| fear_greed | REAL | CNN Fear&Greed |
| usdkrw_zscore | REAL | 원달러 Z-Score |
| qqq_sma20_status | TEXT | QQQ 20일선 판정 |
| qqq_sma60_status | TEXT | QQQ 60일선 판정 |
| macro_light | TEXT | green / yellow / red |
| gear_state | TEXT | standby/scout_qqq/main_qqq/main_qld (v4.0 추가) |
| action_items | TEXT | JSON 매매 지시서 |

### action_log (매매 지시 이행 기록)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT | 날짜 |
| suggested_action | TEXT | 시스템 권장 행동 |
| executed | INTEGER | 1=실행 / 0=미실행 |
| reason | TEXT | 미실행 사유 |
| memo | TEXT | 메모 |

### hysteresis_state (히스테리시스 상태)
| 컬럼 | 타입 | 설명 |
|------|------|------|
| date | TEXT | 날짜 |
| indicator | TEXT | 지표 키워드 |
| state | TEXT | ACTIVE / INACTIVE |
| triggered_at | TEXT | 최초 발동 날짜 |
- UNIQUE(date, indicator)

### trade_journal (투자 일지) ← 미생성
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INTEGER PK | 자동증가 |
| date | TEXT | 날짜 |
| ticker | TEXT | 연관 티커 (NULL=시장 전반) |
| review_type | TEXT | trade/monthly/quarterly/semi/annual |
| intent | TEXT | 매매 의도 |
| expected | TEXT | 예상 효과 |
| market_context | TEXT | JSON 자동 스냅샷 |
| actual_result | TEXT | 나중에 채우는 실제 결과 |
| error_found | TEXT | 발견된 오류/실수 |
| lesson | TEXT | 교훈 |
| created_at | TEXT | 생성 시각 |
| updated_at | TEXT | 수정 시각 |

### external_intelligence (외부 지성 기록) ← 미생성
| 컬럼 | 타입 | 설명 |
|------|------|------|
| id | INTEGER PK | 자동증가 |
| date | TEXT | 날짜 |
| source | TEXT | Bloomberg/MacroCompass/Chartstorm/기타 |
| report_type | TEXT | daily/weekly/monthly |
| raw_text | TEXT | 원문 붙여넣기 |
| claude_summary | TEXT | Claude 대조 분석 결과 |
| conflict_flag | INTEGER | 0=일치, 1=충돌 |
| conflict_reason | TEXT | 충돌 이유 |
| watch_indicators | TEXT | JSON 예의주시 지표 |
| satellite_idea | TEXT | 위성 계좌 아이디어 |
| regime_snapshot | TEXT | 당시 레짐 JSON 자동 기록 |
| created_at | TEXT | 생성 시각 |

---

## 6. 전체 설계도 (7페이지)

| 페이지 | 파일 | 핵심 기능 | 구현 상태 |
|--------|------|-----------|-----------| 
| 1. 현재 전황판 | 01_dashboard.py | DEFCON·기어상태·VIX기상도·격발단계·딥바이게이지·매매지시서·지표카드·ETF현황 | ✅ 부분완료 |
| 2. 수동 입력 허브 | 02_manual_input.py | Bull-Bear·ISM·FMS 입력 | ✅ 완료 |
| 3. 과거 기록 + 투자 일지 | 03_history.py | 지표트렌드·레짐히트맵·상관계수·투자일지·정기리뷰 | ❌ 미구현 |
| 4. 매매 달력 | 04_trades.py | 매매입력·비중역산·세금계산(연도별)·TLH게이지 | ✅ 완료 |
| 5. BM 성과 비교 | 05_comparison.py | 현재비중 vs 목표비중·BM비교·상관계수차트 | ✅ 완료 |
| 6. 백테스트 | 06_backtest.py | 비중슬라이더·성과지표·딥바이룰시뮬·백테스트결론 | ❌ 미구현 |
| 7. AI 분석 + 정보 장교실 | 07_ai_analysis.py | 분석버튼5종·Bloomberg융합·거시검증·지성아카이브 | ❌ 미구현 |

### 01_dashboard.py 전체 설계 (v4.0 최종)

**① DEFCON 상태판**
```
🟠 주의 — VIX/거시 경보
3순위 — VIX 급등 또는 거시 red
QQQ MDD: -7.75% | VIX: 23.87 | 거시 신호등: 🟢 Green
```

**② VIX 기상도 배너 (v4.0 신설)**
```
🟡 경계 (VIX 23.87) — 듀얼 모멘텀 자본 통제 중
적립 룰: 1위 KMLM(20일선 위) → 50% KMLM / 50% SGOV
```

**③ 현재 기어 상태 (v4.0 신설)**
```
⚙️ 기어: 대기(Standby)
선발대 QQQ: 미보유 | 본대 SGOV: ₩1,200,000 | QLD 투하: 미집행
```

**④ 격발 단계 현황판**
```
📍 현재 격발 위치
─────────────────────────────────────────────────────
1단계 (-10%) 20일선 3일 안착  ❌ 미완료 (현재 0/3일)
⚡ 경보 (-15%) 위기 알파 모니터링 ⏳ 미도달
2단계 (-20%) 방어자산 수확 + 본대 ⏳ 1단계 후 판정
3단계 (-30%) 전면 투하           ⏳ 2단계 후 판정
극단 공포 즉시 격발  F&G:19✅ BB≤-30:❌ VIX≥30:❌ → 미발동
```

**⑤ 딥바이 게이지**
```
QQQ MDD 현재: -7.75%
[████████░░░░░░░░░░░░] -10% 까지 -2.25% 남음
[░░░░░░░░░░░░░░░░░░░░] -15% 경보까지 -7.25% 남음
[░░░░░░░░░░░░░░░░░░░░] -20% 까지 -12.25% 남음
[░░░░░░░░░░░░░░░░░░░░] -30% 까지 -22.25% 남음
```

**⑥ 위기 알파 현황 (v4.0 신설)**
```
🛡️ 방어 자산 위기 알파 현황
KMLM: 1M +3.77% | 3M +8.09% | 매도 준비: ⏳ -15% 이후
CTA:  1M +1.11% | 3M +10.23%| 매도 준비: ⏳ -15% 이후  
EDV:  1M -5.15% | 3M -0.77% | 매도 준비: ❌ 수익권 아님
```

**⑦ 딥바이 탄약 현황**
```
🛡️ 딥바이 탄약
EDV: 9.14% / 목표 10% / 최대허용 14%
SGOV: 2.00% (파킹 실탄 $1,004)
```

**⑧ 히스테리시스 경보 요약**
```
⚠️ ACTIVE (4/11): VIX · COPPER_GOLD · TNX · USDKRW
```

**⑨ 다음 행동까지 남은 조건**
```
다음 행동까지:
└ 20일선 안착 D+1 필요 (현재 0/3일)
└ VIX caution(25) 이하: ✅ (23.87)
```

**⑩ 준 숏 SEMI 신호 현황**
```
신호1 (VIX>40+QQQ60일선↓→KMLM Max20%): ❌
신호2 (샴룰≥0.5→GDE·KMLM Max25%):      ❌
신호3 (MOVE≥130+HY≥5%→RSSB축소):       ❌
```

**⑪ 역 VIX 트리거 상태 (v4.0 신설)**
```
역 VIX: VIX 23.87 (40↑ 미달) | PC_EQUITY MA5: 0.72 (0.85↑ 미달) → 미발동
```

**⑫ QLD 컷로스 상태 (v4.0 신설)**
```
QLD 컷로스: QQQ 60일선 위 ✅ | 120일선 위 ✅ | 현재 비중 17.31% (20% 이하 → 미적용)
```

**⑬ 매매 지시서 + 이행 체크박스**
```
🟡 [WATCH] QQQ — VIX 급등 구간. QQQ SMA 안착 확인 후 행동  [이행]
```

**⑭ 시장 지표 카드**: VIX·MOVE·HY_SPREAD·샴룰·Fear&Greed·TNX

**⑮ 격발 판정 배너**: QQQ SMA 20일선 3일 연속 안착 상태

**⑯ 포트폴리오 ETF 테이블** (그룹별)

---

### 03_history.py 전체 설계 (미구현)

```
Tab 1: 지표 트렌드
Tab 2: 레짐 히스토리
Tab 3: 상관계수 트렌드
Tab 4: 투자 일지 (매매 일지 + 정기 리뷰)
Tab 5: CSV 소급 입력
```

### 06_backtest.py 전체 설계 (미구현)

```
Tab 1: 전략 백테스트 (비중 슬라이더 + 성과지표)
Tab 2: 딥바이 룰 시뮬레이션 (MDD 트리거·트랜치·격발 방식 비교)
Tab 3: 백테스트 결론 요약 (읽기 전용 — 2026.04 결론 표시)
```

### 07_ai_analysis.py 전체 설계 (미구현)

```
Tab 1: 시스템 분석 버튼 5종
  ① 현재 전황 분석 ② 매매 타이밍 점검 ③ 월간 매매 리뷰 ④ 딥바이 시뮬 ⑤ 세금 최적화
Tab 2: 통합 정보 장교실
  Sub 1: 일일 현실 점검 (Bloomberg)
  Sub 2: 심층 거시 검증 (MacroCompass/Chartstorm)
  Sub 3: 외부 지성 아카이브
```

---

## 7. 환경 설정 재현 방법

### 현재 환경
- 데스크탑: Python 3.13.12, D:\chronos-fleet, 구글 드라이브 G:
- 노트북: Python 3.13.12, C:\chronos-fleet, 구글 드라이브 G:

### 새 PC에서 처음 시작할 때
```bash
# 1. Python 설치 (3.12.10 권장) — "Add Python to PATH" 체크 필수
# 2. Git 설치
# 3. 구글 드라이브 데스크탑 앱 설치 + 동기화 완료 대기
# 4. GitHub 클론
git clone https://github.com/pool7816-maker/chronos-fleet.git
cd chronos-fleet
# 5. 가상환경 + 라이브러리
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
# 6. DB 경로 확인
python -c "from database import DB_PATH; print(DB_PATH)"
# 7. 실행
streamlit run app.py
```

### 기존 PC에서 작업 이어받을 때
```bash
cd D:\chronos-fleet
venv\Scripts\activate
git pull
streamlit run app.py
```

---

## 8. 자주 쓰는 명령어 모음

```bash
# ── 매일 작업 시작 ──
cd D:\chronos-fleet && venv\Scripts\activate && git pull

# ── 데이터 수집 ──
python collect_all.py            # 전체 수집 + DB 저장
python collect_all.py --dry      # DB 저장 없이 수집만

# ── 개별 모듈 테스트 ──
python -m collectors.fred
python -m collectors.yahoo
python -m collectors.cboe
python -m collectors.fear_greed
python -m analyzers.sma
python -m analyzers.regime

# ── 자동화 테스트 ──
python -m pytest tests/ -v

# ── Streamlit 실행 ──
streamlit run app.py

# ── Git 관리 ──
git status && git add . && git commit -m "feat: 기능 설명" && git push
```

---

## 9. config.py 수정 가이드

**원칙: 지표 추가·변경은 config.py에서만 합니다. 다른 파일 수정 불필요.**

### config.py에 포함되어야 할 항목 (v4.0 기준)

```python
# ── 포트폴리오 ──
PORTFOLIO_TICKERS = [...]          # 티커·비중·역할·Min·Max 밴드
MDD_LEVELS = {
    "level1": -0.10,               # 1단계
    "alert_15": -0.15,             # 경보 (매수/매도 없음) — v4.0 신설
    "level2": -0.20,               # 2단계
    "level3": -0.30,               # 3단계 (기존 4단계 흡수)
}
TRANCHE_RATIOS = [0.40, 0.35, 0.25]  # 3단계 트랜치 비율

# ── QLD 컷로스 ── (v4.0 신설)
QLD_CUTLOSS = {
    "sma60_target": 0.30,          # 60일선 하향 → 30%
    "sma120_target": 0.20,         # 120일선 하향 → 20%
    "min_apply_weight": 0.20,      # 현재 비중 20% 이하면 미적용
}

# ── 역 VIX 트리거 ── (v4.0 신설)
REVERSE_VIX = {
    "vix_solo": 40,                # VIX 단독
    "vix_combo": 35,               # VIX + PC 복합
    "pc_equity_ma5": 0.85,         # PC_EQUITY 5일 MA 임계
}

# ── SKEW 감속 ── (v4.0 신설)
SKEW_BRAKE = {
    "trigger": 145,                # ≥ 145 발동
    "release": 130,                # < 130 해제
    "reduction": 0.50,             # 50% 축소
}

# ── 세금 ──
TAX_RATE = 0.22
TAX_DEDUCTION = 2_500_000

# ── 극단 공포 합류 ── (v4.0 신설)
EXTREME_FEAR = {
    "fear_greed": 20,
    "bull_bear": -30,
    "vix": 30,
}

# ── 팩터 순환 ── (v4.0 신설)
FACTOR_ROTATION = {
    "hy_retreat": 4.5,             # 우량주 대피 HY 임계
    "hy_advance": 4.0,             # 소형주 진격 HY 임계
    "hold_months": 2,              # 최소 보유 기간
}

MOVE_OVERRIDE = {
    "monitor": 105,
    "caution": 115,
    "release": 100,
    "rssb_reduce_to": 0.15,
}

# ── 인플레 특수 기동 ──
INFLATION_SPECIAL = {
    "t10yie_trigger": 2.5,
    "wti_1m_trigger": 0.15,
    "t10yie_release": 2.3,
    "wti_1m_release": 0.05,
    "pre_expand": 0.17,
    "full_expand": 0.20,
}

# ── 모래시계 ──
HOURGLASS = {
    "sma200_below_months": 6,
    "qld_reduce": 0.05,
    "rssy_increase_to": 0.15,
    "override_mdd": -0.30,
}

# ── VIX 기상도 (18년 백테스트 최적화 반영) ──
VIX_WEATHER = {
    "calm": 18,                    # < 18: 완벽한 순항
    "caution": 25,                 # 18~25: 경계 (듀얼 모멘텀)
    "danger": 35,                  # 25~35: 위험 구간 진입
    "storm": 45,                   # ≥ 45: 극단 패닉 (극단 공포 예외 격발)
}

# ── Annex D 거시 신호등 (백테스트 최적화 반영) ──
ANNEX_D = {
    "sahm_caution": 0.10,          # 주의
    "sahm_green": 0.25,            # 경계 (기존 0.3에서 하향)
    "sahm_yellow": 0.40,           # 황색 경보
    "sahm_red": 0.50,              # 침체 확정
    "hy_green": 3.5,               # 안정 (기존 4.0에서 하향)
    "hy_yellow": 4.5,
    "hy_deep_yellow": 5.0,         # Yellow 심화 (선발대 20% 축소)
    "hy_red": 6.0,                 # 극단 위험 (기존 5.0에서 상향)
}

# ── 시장 심리 & 변동성 임계값 (신규 추가) ──
SENTIMENT_THRESHOLDS = {
    "move_caution": 105,           # MOVE 채권 발작 경계
    "move_trigger": 115,           # MOVE 방어 룰 실제 발동 (기존 120에서 하향)
    "move_extreme": 140,           # MOVE 극단
    "skew_danger": 140,            # SKEW 위험 (기관 헤징 적극화)
    "skew_extreme": 155,           # SKEW 극단
    "fear_greed_buy": 15,          # F&G 15 이하 역발상 매수 신호권
    "aaii_bull_bear_buy": -30,     # AAII -30 이하 극단 비관 (역발상)
}

# ── LAYER 2: 8-Phase 거시 선행 지표 (신규 추가) ──
MACRO_THRESHOLDS = {
    "icsa_caution": 230_000,       # 실업급여 230K: 노동 둔화 주의
    "icsa_warning": 270_000,       # 실업급여 270K: 경계
    "icsa_red": 320_000,           # 실업급여 320K: 침체 임박
    "icsa_recession": 400_000,     # 실업급여 400K: 침체 확정
    "dfii10_warning": 1.0,         # 실질금리 1%: 성장주 압박 시작
    "dfii10_danger": 2.0,          # 실질금리 2%: 밸류에이션 붕괴 위험 (Phase 5)
    "t5yie_danger": 2.7,           # 5년 기대인플레 2.7%: 인플레 고착화 위험
    "ppiaco_warning": 4.0,         # PPI YoY 4%: 인플레 초입 선행 포착
    "ted_spread_danger": 1.0,      # TED 1.0%: 금융 위기 선행
}
```


---

## 10. API 키 관리 방법

### 현재 상태 (임시)
config.py에 FRED API 키 하드코딩 중.

### 목표 상태 (secrets.json 분리)
```python
def _load_secrets():
    secrets_path = os.path.join(os.path.dirname(DB_PATH), "secrets.json")
    if os.path.exists(secrets_path):
        with open(secrets_path, encoding="utf-8") as f:
            return json.load(f)
    return {}
```

```json
{
  "FRED_API_KEY": "781ade29cc42321776d8baae93768d2e",
  "ANTHROPIC_API_KEY": "sk-ant-..."
}
```

---

## 11. 코드 작성 원칙

1. **config.py 중앙 관리**: 모든 임계값·티커·판정기준은 config.py에서만 정의
2. **에러 처리 일관성**: 수집 실패 시 None 반환, 절대 프로그램 중단 없음
3. **DB UPSERT**: INSERT OR REPLACE 또는 ON CONFLICT DO UPDATE 사용
4. **타입 힌트**: 함수 시그니처에 타입 힌트 필수
5. **단일 책임**: 함수 하나가 하나의 역할만
6. **하드코딩 금지**: 숫자·문자열 직접 사용 금지, 반드시 config.py 변수 참조
7. **철학 수호**: 외부 정보가 0~4순위 룰을 변경하는 코드 절대 금지

### Claude 작동 원칙 (필독)
- 통코드 출력 금지. 수정 위치(원문 일부)와 수정 문구만 제공할 것
- 이 대화창에서 하지 않은 수정은 Claude가 모를 수 있음
- 통코드 쓰려 할 때는 반드시 해당 파일을 먼저 올려달라고 요청한 후 확인하고 수정 위치/문구만 제공
- 파일 업로드 시 CRLF 인코딩으로 grep 오탐 가능 — 실제 화면 동작을 우선 신뢰할 것

---

## 12. 모듈화 구조 원칙

```python
# regime.py 반환 딕셔너리 구조 (v4.0 확장)
{
    "date": str,
    "priority": int,          # 0~4
    "label": str,             # 🟢/🟡/🟠/🔴
    "active_rule": str,
    "qqq_mdd": float,
    "vix": float,
    "vix_weather": str,       # calm/caution/danger/storm (v4.0 — 4단계)
    "macro_light": str,       # green/yellow/red
    "gear_state": str,        # standby/scout_qqq/main_qqq/main_qld (v4.0)
    "action_items": list,     # 매매 지시서 리스트
    "hysteresis": dict,
    # ...모든 지표값
}

# action_items 개별 항목 구조 (v4.0 확장)
{
    "action": str,            # BUY/SELL/WATCH/HOLD/ALERT
    "ticker": str,
    "weapon": str,            # QQQ/QLD/SGOV (v4.0 — 기어 변속 반영)
    "target_pct": float,
    "current_pct": float,
    "reason": str,
}
```

---


## 13. 테스트 코드 작성 원칙

- 테스트 파일: `tests/test_collectors.py`
- 현재 17개 테스트 전부 통과
- 실행: `python -m pytest tests/ -v`
- 새 collector 추가 시 반드시 테스트 추가

---

## 14. Git 버전 관리 방식

- 브랜치 전략: master 직접 커밋
- data/ 폴더는 .gitignore — DB 파일 절대 커밋 금지
- secrets.json, config_override.json도 .gitignore 추가 필요

---

## 15. 리팩토링 원칙

- [ ] config.py에 하드코딩된 값이 없는가?
- [ ] 함수 하나가 하나의 역할만 하는가?
- [ ] 에러 처리가 일관되게 되어 있는가?
- [ ] 주석이 최신 코드를 반영하는가?
- [ ] 테스트가 여전히 통과하는가?
- [ ] 외부 정보가 룰을 변경하는 로직이 없는가?

---

## 16. Streamlit 코딩 규칙

### 데이터 업데이트 3종 구조
```python
from streamlit_autorefresh import st_autorefresh

# 방법 3: 30분 자동 갱신
st_autorefresh(interval=30 * 60 * 1000, key="page_refresh")

# 방법 2: 앱 시작 시 자동 1회 수집
if "initialized" not in st.session_state:
    with st.spinner("초기 데이터 수집 중..."):
        collect_all()
    st.session_state.initialized = True

# 방법 1: 수동 업데이트 버튼
if st.button("🔄 지금 업데이트"):
    with st.spinner("데이터 수집 중..."):
        collect_all()
    st.cache_data.clear()
    st.rerun()
```

### load_latest 반환값 변환 필수
```python
# load_latest()는 [(keyword, value, date), ...] 리스트 반환
# 반드시 딕셔너리로 변환 후 사용
indicators = {row[0]: row[1] for row in load_latest("market_indicators")}
vix = indicators.get("VIX")
```

### 페이지 간 데이터 전달 (session_state)
```python
# 01_dashboard.py — 이행 체크박스 클릭 시
st.session_state["trade_prefill"] = {
    "ticker": ticker,
    "action": action,
    "regime_label": regime["label"],
    "vix": regime["vix"],
    "qqq_mdd": regime["qqq_mdd"],
}
st.switch_page("pages/04_trades.py")

# 04_trades.py — 받아서 자동 채움
prefill = st.session_state.get("trade_prefill", {})
```

### 캐싱 규칙
```python
@st.cache_data(ttl=600)
def get_latest_indicators():
    return load_latest()

st.cache_data.clear()  # 수동 업데이트 후 캐시 무효화
```

### 에러 처리
```python
data = load_latest()
if not data:
    st.warning("데이터가 없습니다. 업데이트 버튼을 눌러주세요.")
    st.stop()
```

---

## 17. 주석 규칙

### 파일 헤더
```python
# ══════════════════════════════════════════════════════════════════════
# 파일명.py
#
# 한 줄 설명
#
# 사용법:
#   from module import function
#   result = function()
# ══════════════════════════════════════════════════════════════════════
```

### 함수 docstring
```python
def function_name(arg1: type) -> return_type:
    """
    함수가 하는 일을 한 문장으로 설명.

    Args:
        arg1 : 설명

    Returns:
        반환값 설명 또는 None (실패 시)
    """
```

---

## 18. 알려진 제약사항과 주의사항

### 실행 방법
```bash
python -m collectors.fred       # ✅ 올바름
python collectors/fred.py       # ❌ ModuleNotFoundError
```

### 데이터 관련
- FRED 데이터 지연: 실제 발표일보다 1~2일 늦게 반영
- Yahoo Finance 장외: 한국 기준 오전 6시~오후 10시에는 전일 종가
- CBOE 풋콜: 당일 데이터는 한국 기준 익일 오전 6~7시 이후 사용 가능
- SGOV 20선 하회: 변동성 거의 없어 정상적으로 하회로 나올 수 있음
- 252일 상관계수: 2년치 데이터 필요. 신규 ETF는 None 가능
- WTI 이상값 필터: 선물 롤오버 시 $20 미만/$200 초과 자동 제외

### 세금 계산
- 연도별 리셋: 한국 해외주식 양도세는 매년 1월 1일 리셋
- 04_trades에서 연도 선택 드롭다운으로 해당 연도만 조회
- FIFO 방식으로 원가 계산
- 기준: 250만원 공제, 22% 세율

### 메리츠 계좌 TMF 처리
- 토스증권에서 주식이전 후 2026-03-11 594주 전량 매도
- DB에 평균단가 보정 매수(452.22주 @ $44.58)로 처리
- import_trades.py의 import_extra()에 반영됨

### DB 공유
- 구글 드라이브 동기화: 동시에 두 컴퓨터에서 쓰면 충돌 위험
- 한 번에 한 컴퓨터에서만 사용
- 드라이브 문자 다를 수 있음: _find_db_path()가 G/H/I 자동 탐색

### Streamlit
- 사용자 인터랙션마다 전체 스크립트 재실행
- session_state 없이 만들면 페이지 이동마다 초기화
- use_container_width → width 변경 예정 (현재 경고만 뜸, 기능 영향 없음)

### gear_state 주의사항
- gear_state는 action_log.memo의 키워드([scout]/[main_qqq]/[main_qld])로 판정
- 이행 체크박스만 누르고 04_trades에서 저장 안 하면 gear_state 미업데이트
- 반드시 매매 달력에서 💾 저장까지 완료해야 gear_state 전환됨
- 다음 딥바이 사이클 시작 전 QQQ MDD가 -10% 위로 복귀하면 자동 standby 리셋
- 수동 리셋 필요 시: fix_action.py로 직접 action_log 수정 (fix_action.py는 .gitignore 등록됨)
- VIX 히스테리시스 퇴출 기준: exit 18 (현재 21.04 → 약 3포인트 하락 필요)

### 백테스트
- vectorbt, bt 라이브러리 미사용 확정
- Pandas 이벤트 드리븐 방식으로 직접 작성
- 모든 룰 파라미터는 config.py에서 관리

### API 키 관리
- Anthropic API 키: secrets.json ANTHROPIC_API_KEY
  하루 1회 데일리 리뷰 기준 월 $0.03~0.05 (Haiku 4.5 기준, 사실상 무료)
  신규 가입 시 $5 무료 크레딧 = Haiku 기준 약 5,000회 호출
- Gemini API 키: secrets.json GEMINI_API_KEY (다음 세션 연동 예정)
- ⚠️ API 키는 절대 git에 올리지 말 것 (.gitignore에 secrets.json 등록됨)
- ⚠️ API 키를 채팅창에 붙여넣지 말 것 — 노출 즉시 console에서 폐기 후 재발급

---

## 19. 커밋 메시지 규칙

| type | 사용 시점 |
|------|-----------|
| feat | 새 기능 추가 |
| fix | 버그 수정 |
| refactor | 기능 변경 없는 코드 구조 개선 |
| test | 테스트 코드 추가·수정 |
| docs | 문서 수정 |
| chore | 설정 파일, 라이브러리 변경 |

---

## 20. 작업 완료 현황 (v4.2 기준)

### 완료 ✅ (2026-04-08)
| requirements.txt | 생성 완료 |
| secrets.json | G:\내 드라이브\chronos-fleet-db\secrets.json |
| config.py v4.1 | VIX기상도/SEMI신호/역VIX/극단공포/모래시계 등 전체 반영 |
| regime.py v4.0 | gear_state/vix_weather/SEMI/컷로스/역VIX/-15%경보 |
| collectors/fred.py | ICSA/DFII10/T5YIE/PPIACO/PCE/TEDRATE/USSLIND/M2SL 16개 |
| 01_dashboard.py v4.0 | VIX기상도/기어/위기알파/딥바이게이지/SEMI/역VIX/체크박스 |
| pages/03_history.py | Tab1~5 완성 (지표트렌드/레짐/상관계수/투자일지/CSV) |
| pages/06_backtest.py | Tab1~3 완성 (전략백테스트/딥바이시뮬/결론) |
| pages/07_ai_analysis.py | Tab1~2 완성 (5종분석버튼/정보장교실) |
| trade_journal 테이블 | 03_history.py 첫 로드 시 자동 생성 |
| external_intelligence 테이블 | 07_ai_analysis.py 첫 로드 시 자동 생성 |
| hysteresis_state 테이블 | ICSA/T5YIE BUFFER_INDICATORS 추가 완료 |
| Windows 작업 스케줄러 | ChronosFleet_Collect 매일 09:00 KST 자동 실행 |
| 과거 데이터 소급 | 2026-03-23~04-08, 57개 키워드 DB 저장 완료 |
| Anthropic API 연동 | secrets.json ANTHROPIC_API_KEY, get_anthropic_key() |

### 완료 ✅ (2026-04-09 추가 — v4.2)
| regime.py v4.1 | sma20_days result 포함 / FEAR_GREED→GRID 키 수정 |
| regime.py v4.1 | active_rule 문구 분기 (counterattack/storm/caution) |
| regime.py v4.1 | _get_gear_state() action_log 기반 추적으로 전면 교체 |
| regime.py v4.1 | _build_action_items() gear_state/sma20_days 파라미터 추가 |
| regime.py v4.1 | MDD -10% 복귀 시 gear_state 자동 standby 리셋 |
| regime.py v4.1 | 선발대/본대1차/본대2차 분기 매매 지시서 생성 |
| 01_dashboard.py v4.1 | consec = regime.get("qqq_sma20_days") 직접 읽기 |
| 01_dashboard.py v4.1 | 히스테리시스 경보에 현재 수치 표시 (VIX(21.04) 형식) |
| 01_dashboard.py v4.1 | BUY/SELL 체크박스 → "준비" 버튼 + 매매달력 이동으로 변경 |
| 01_dashboard.py v4.1 | SMA 격발 판정 텍스트 consec 기반으로 수정 |
| 01_dashboard.py v4.1 | 극단공포 조건 표시 개선 (F&G:31 ❌(≤20 필요) 형식) |
| 04_trades.py v4.1 | gear_memo 저장으로 gear_state 자동 업데이트 연동 |

### 완료 ✅ (2026-04-10 — v4.3)
| 05_comparison.py | 그룹별 현황판 (CASH_TICKERS/LEGACY_TICKERS/PORT_SET 분리) |
| 05_comparison.py | 현금 섹션 달러현금 DB 역산 + 💾 저장 버튼 |
| 05_comparison.py | BM 비교 TWR 방식 전면 교체 + 기간 필터 + 커스텀 날짜 |
| 04_trades.py | 매매유형 드롭다운 (INVEST/REBAL/REPLACE) 필수 선택 |
| 04_trades.py | 매매 기록 필터 확장 (INVEST/REBAL/REPLACE) |
| 04_trades.py | CASH 티커 입금/출금 표시 (_display_action) |
| database.py | get_active_tickers() 추가 |
| database.py | save_portfolio() 하드코딩 제거 → portfolio_data.items() |
| collect_all.py | 동적 티커 병합 + fetch_portfolio(tickers=target_tickers) |
| yahoo.py | fetch_portfolio(tickers=None) 파라미터 수용 |
| regime.py | counterattack 국면 standby 리셋 보류 로직 추가 |
| 01_dashboard.py | SGOV 통합 풀 (SGOV+달러현금) 탄약 표시 추가 |

### 미완성 ❌
| DB 자동 백업 | collect_all.py에 백업 로직 미추가 |
| CSV 자동 내보내기 | 구글 드라이브 export/ 미구현 |
| Gemini API 연동 | 07_ai_analysis.py에 추가 예정 |
| BM 적립식 미러링 | CASH 입금 기준 BM 매수, [INVEST]/[REBAL]/[REPLACE] 태그 제외 로직 |
| 기존 매매기록 소급 태그 | 기존 BUY/SELL에 [INVEST] 태그 일괄 추가 (약 20건) |
| 03_history.py 재설계 | 투자일지 탭 → 04_trades로 이전 후 탭 정리 |

### gear_state 추적 시스템 구조 (v4.2 신설)상태값: "standby" / "scout_qqq" / "main_qqq" / "main_qld"판정 기준 (_get_gear_state):
action_log.memo에서 키워드 탐색
[scout]    → scout_qqq  (선발대 완료)
[main_qqq] → main_qqq   (본대 1차 완료)
[main_qld] → main_qld   (본대 2차 완료)
QQQ MDD > -10% → standby 자동 리셋키워드 저장 경로:
01_dashboard.py 체크박스 → session_state["trade_prefill"]["gear_memo"]
04_trades.py 저장 버튼 → action_log에 gear_memo 기록


---

## 21. 다음 작업 우선순위

### Step 1 — BM 적립식 미러링 완성 (최우선)

CASH 입금 기준 BM 매수, 태그 기반 제외 로직:
- `_calc_bm_curve` 교체: CASH 티커 BUY 날짜/금액으로 BM 매수
- [INVEST]/[REBAL]/[REPLACE] 태그 있는 매매는 BM 미러링 제외
- 기존 매매기록 소급: DB에서 CASH 입금 외 전체 BUY/SELL에 [INVEST] 태그 일괄 추가 (약 20건)

---

### Step 2 — 03_history.py 재설계

투자일지 탭 제거 후 탭 구성 (투자일지는 04_trades로 이전 완료):
📅 과거 기록 (03_history.py)
├── Tab1: 📈 지표 트렌드
├── Tab2: 🗺️ 레짐 히스토리
├── Tab3: 🔗 상관계수 트렌드
└── Tab4: 📥 CSV 소급 입력

---

### Step 3 — DB 자동 백업

collect_all.py 마지막에 추가:
```python
import shutil
backup_path = os.path.join(os.path.dirname(DB_PATH), f"backup/chronos_{today}.db")
os.makedirs(os.path.dirname(backup_path), exist_ok=True)
shutil.copy2(DB_PATH, backup_path)
```

---

### Step 4 — 07_ai_analysis.py Gemini 추가

- Gemini API 키: secrets.json에 GEMINI_API_KEY 추가
- 모델 선택: Claude Haiku/Sonnet + Gemini Flash/Pro
- 교차 검증: 두 AI 동시 호출 → 결과 비교

---

### Step 5 — CSV 자동 내보내기

구글 드라이브 export/ 폴더에 매일 자동 저장:
- market_indicators.csv
- regime_log.csv
- trades.csv

---

### Step 6 — 향후 추가 검토 항목 (사령관 판단)

아래는 시스템 완성도를 높이기 위해 추가 검토가 필요한 항목들이다.

**① 적립 지시서 자동화**
현재 매매 지시서는 딥바이/격발 중심. 매월 적립일에 Step0(밴드 미달 충전) → Step1(승자독식) 순서를 자동 계산해서 "이번 달 적립 지시서"로 표시하는 기능 미구현 상태.

**② 연금저축/IRP/ISA 계좌 분리 추적**
현재 trades는 단일 계좌 기준. 세액공제 한도(연 900만원) 소진율, 계좌별 비중, ISA 만기 추적을 별도 섹션으로 추가 필요.

**③ AVDV 편입 최종 결정**
AVUV 5% + AVDV 5% 분할 검토 중. 편입 결정 시 config.py PORTFOLIO_TICKERS 수정 + 포트폴리오 목표비중 재조정 필요.

**④ RSST → CTA 교체 실행**
현재 RSST 보유 중(9.28%). CTA 매수 타이밍 결정 후 04_trades에 기록 + portfolio_holdings 업데이트 필요.

**⑤ 텔레그램 알림 — gear_state 연동**
GAS 코요리 봇이 현재 격발 조건(VIX/MDD)만 알림. gear_state 변경 시 "선발대 완료 → 본대 1차 격발 조건 진입" 알림을 Python에서 텔레그램으로 직접 발송하는 기능 추가 검토.

**⑥ 월간 리뷰 자동화**
07_ai_analysis.py의 "월간 매매 리뷰" 버튼이 해당 월 trades + regime_log + 투자일지를 자동으로 수집해서 Claude에게 전달하는 구조. 현재 버튼만 있고 실제 데이터 수집 로직 미구현

---


## 22. 백테스트 결론 및 설계 결정사항 (2026년 4월)

### A. MDD 딥바이 단계 최적화 백테스트 (627개 조합, QQQ 20년)

**결론:**
1. -10%를 1단계로 유지하는 것이 22년 데이터에서 일관되게 최적 (Sharpe 0.79, Calmar 0.44)
2. 3단계(-10/-20/-30)가 4단계(-10/-20/-30/-40)보다 약간 우위 (-40% 발동 20년간 1회)
3. -15%를 "경보 단계"로 삽입하면 위기 알파 수확 타이밍을 최적화
4. 위기 알파 수확의 핵심: -10%에서 방어 자산을 팔면 안 됨 (아직 안 터짐), -15~20%에서 가장 비쌈

### B. 재격발 규칙
- 1차 격발 후 재이탈 시 2차 격발은 60일선 돌파+VIX<30 (4:1 시나리오 우위)
- F&G≤20 AND VIX≥45 극단 공포 동시 시 20일선 재안착 예외 허용

### C. 준 숏 SEMI 신호
- 신호1: VIX>40+QQQ60일선 하향 → KMLM Max 20%
- 신호2: 샴룰≥0.5 → GDE+KMLM Max 25%
- 신호3: MOVE≥130+HY≥5% → RSSB 10%축소·EDV Max 20%
- 제로 기회비용 확인 (강세장에서 발동 없음)

### D. 기타
- LAYER2 동적 배분: 반기 1회 리뷰로 축소
- 4트랜치 이상 CAGR 하락 (V자 회복 구간 기회비용)
- AVDV 검토 중: AVUV 5% + AVDV 5% 분할 제안

---

## 23. 8-Phase 레짐 연동 설계 (LAYER2)

> ⚠️ 이 기능은 7페이지 완성 후 도입. 현재는 설계만 확정.
> analyzers/regime_phase.py 엔진에 아래의 State Machine 로직과 배열이 그대로 이식되어야 합니다.

### 8-Phase 진입 조건 및 액션 플랜 (REGIME_PHASES 딕셔너리 구조)

**① 초기 회복 (Early Recovery)**
- 진입 조건: ISM 제조 49→51 반등 OR ICSA 고점 대비 -20% 하락 OR QQQ 200일선 상향
- 타깃 비중: QLD 25% / RSSB 18% / EDV 7% / CTA 10% / KMLM 7% / RSSY 8% / GDE 8% / AVUV 17%
- 전술: 공포가 짙은 저점 직후. 방어 자산(EDV, KMLM)을 최소화하고 QLD와 소형가치주(AVUV)로 회복 알파 극대화.

**② 순항 확장 (Cruising Bull)**
- 진입 조건: VIX 15~20 유지 AND HY 3~4% 안정 AND 샴룰 < 0.1
- 타깃 비중: QLD 20% / RSSB 20% / EDV 10% / CTA 10% / KMLM 10% / RSSY 10% / GDE 10% / AVUV 10%
- 전술: 평시 기준. 승자 독식 적립 룰 정상 작동.

**③ 과열 경계 (Overheating Warning)**
- 진입 조건: AAII Bull-Bear +30% 이상 AND BofA 현금 3.5% 이하 (개인+기관 동시 낙관)
- 타깃 비중: QLD 20% / RSSB 18% / EDV 8% / CTA 10% / KMLM 13% / RSSY 10% / GDE 13% / AVUV 8%
- 전술: KMLM/GDE 선제 확대로 인플레 보험료 사전 납부.

**④ 인플레 초입 (Inflation Early)**
- 진입 조건: PPI 4% 돌파 OR WTI 1M +10~15% OR TLT·SPY 동반 1M 마이너스
- 타깃 비중: QLD 15% / RSSB 17% / EDV 6% / CTA 12% / KMLM 15% / RSSY 10% / GDE 15% / AVUV 10%
- 전술: 채권/주식 동반 약세 시작. GDE/KMLM 본격 확대.

**⑤ 인플레 심화 (Inflation Entrenched)**
- 진입 조건: 실질금리(DFII10) 2.0% 돌파 OR BEI 2.7% 이상 OR MOVE 115 발동
- 타깃 비중: QLD 12% / RSSB 12% / EDV 5% / CTA 13% / KMLM 20% / RSSY 10% / GDE 20% / AVUV 8%
- 전술: 실질금리 급등으로 성장주 압박 극심. QLD 축소 및 KMLM/GDE Max(20%) 투입. EDV는 5% 생존만 유지.

**⑥ 스태그 초입 (Stagflation Early) - [2026.04 현재 국면]**
- 진입 조건: WTI +15% 충격 AND ISM 제조 50~53 둔화 경계 (단, HY는 3~4%로 안정)
- 타깃 비중: QLD 15% / RSSB 15% / EDV 8% / CTA 12% / KMLM 18% / RSSY 12% / GDE 15% / AVUV 5%
- 전술: 진짜 침체가 아닌 공급발 수급 발작. QLD 축소, KMLM/GDE 방어, RSSY 횡보 캐리 확보.

**⑦ 스태그 심화 (Stagflation Deep)**
- 진입 조건: 실업급여(ICSA) 280K 이상 AND HY 4.0% 이상 동반 발생 AND ISM 47 이하
- 타깃 비중: QLD 10% / RSSB 10% / EDV 8% / CTA 15% / KMLM 20% / RSSY 12% / GDE 18% / AVUV 7%
- 전술: 가장 어려운 구간. KMLM·GDE·CTA 삼각 방어망 구축. QLD 생존선(10%)까지 후퇴.

**⑧ 침체 확정 (Deflation/Recession)**
- 진입 조건: 샴룰 0.5 이상 AND HY 5.0% 이상 AND CB LEI 6개월 연속 하락
- 타깃 비중: QLD 10% / RSSB 12% / EDV 20% / CTA 15% / KMLM 12% / RSSY 8% / GDE 12% / AVUV 11%
- 전술: EDV 풀매수(20%) 대기. 추후 채권 폭등분으로 QLD 딥바이 실탄 공급.

### 수동 입력 지표 (Manual Radar) 임계값 명세
02_manual_input.py 와 07_ai_analysis.py 에서 시스템 보조(월간/분기 리뷰)로 사용할 임계값입니다.
- **신용카드 연체율 (분기):** 3.5% (소비 둔화 경계) / 5.0% (소비 위기 ⑦,⑧ 국면)
- **Buffett Indicator (분기):** 180% 이상 (시장 과열 극단. ③ 국면 진입 교차 검증)
- **Atlanta Fed 임금 상승률 (월간):** 4.5% 이상 (구조적 인플레-임금 나선. ④,⑤ 국면 확증)
- **NFIB 소기업 낙관지수 (월간):** 90~95 (둔화) / 90 이하 (위축. ⑥,⑦ 국면 선행)

---

*이 문서를 새 대화창에 첨부하면 바로 이어서 작업할 수 있습니다.*
*GitHub: https://github.com/pool7816-maker/chronos-fleet*
