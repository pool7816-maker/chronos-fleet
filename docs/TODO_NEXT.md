# 크로노스 함대 — 남은 작업

> 최종 갱신: 2026-08-02 / 작업 브랜치 검증: **919 passed / 17 deselected**

## 현재 우선순위

1. Phase 40 `adaptive_growth_v1` 전환 입력 관문
   - 현재 생산은 `legacy_v5`, 새 정책은 `M0_DESIGN_SHADOW`·주문 권한 없음
   - 검토용 구조 전환안과 ASK 동적 권한 라우팅 구현 완료
   - CTA/QQQM 구조조건은 M1 초안의 선행조건이 아니라 실제 체결 뒤 M2 확인조건
   - 브로커 USD·KRW·결제가능액 입력과 원장 대사는 2026-08-01 완료
   - 현재 전환안은 `REVIEW_ONLY`, 자금은 `NEEDS_FUNDING_SOURCE`
   - 자금 출처 선택·사령관 승인 전 실매매·자동 승격은 계속 금지
2. 스마트 적립 v2 검증 기반 구축
   - 3/6/12개월 총수익률·SGOV 초과수익·63일 변동성·60일 상관의 as-of 계약
   - 최소 252영업일, 월말 가상판정 12회, no-lookahead/비용/회전율 관문
   - M0/M1에서는 실주문 연결 금지
3. ASK 주문 계산 비용 1회 입력
   - 실제 증권사 매매 수수료(bp), 최소 수수료(USD), 환전 스프레드(bp)
   - 확인 전에도 추정 수량은 보이지만 `REVIEW_REQUIRED_COSTS`로 유지
4. 사령관 위험헌법 입력
   - 최대 감내 포트폴리오 MDD
   - 최소 원화 비상생활비 개월
   - 연간 순투자·인출 예정액
   - 최대 주식 β·총노출
   - 미입력은 `None` 유지, 코드가 임의 한도를 만들지 않음
5. Phase 35 관찰
   - 그림자 90관측 + 룰별 측정 5에피소드 전 비중·밴드·룰 변경 금지
   - BUY는 데이터·보유·자금 출처가 모두 확인돼야 준비 버튼 활성
6. 선택 검증: Claude/Gemini 웹 검색을 각각 1회 실호출해 출처 각주 확인
   - 실패 시 오류가 제시하는 정확한 도구 버전만 레지스트리에서 정정

## 완료·종결

- Phase 44 실제 운용·새 전략 목적지 분리: 현행 `legacy_v5` 지시와 장기 목적지
  `adaptive_growth_v1`을 두 시간축으로 표시하고 정렬/비정렬을 자동 판정한다.
  영구 코어·상태 가변부 시각화, 17개 전술 단일 레지스트리, 성과 빠른 기간·표본
  게이트·그림자 관찰, ASK 두 시간축 답변을 구현했다. 후보 자동 승격·주문은 0.
  상세 `docs/PHASE44_STRATEGY_DESTINATION_UI.md`

- Phase 43 거래이력·성과·상태 설명 정합화: 2024-01-01부터의 거래원장 415행을
  전체 조회 가능하게 복구하고, 장기 거래원장 TWR와 최근 59거래일 스냅샷을
  분리했다. 전체·코어·위성, SPY/QQQ/NTSX/RPAR, 4분면 구성근거·다기간 지속성,
  VIX 기상 임계, 자산별 실제 밴드 경계, CASH 목표추적, ASK 생산 권위를
  검증 가능하게 표시했다. 상세 `docs/PHASE43_HISTORY_BENCHMARK_CLARITY.md`

- Phase 42 실사용 정합: 완료된 현금 대사 재입력 요구 제거, 성과 가용기간 기반
  선택 자동 활성, SAHM 월간 발표 대기 거짓 WARN 제거·복구 문구 정정,
  Claude Opus 5 공식 ID/실접근 확인, 밴드 퍼센트 최대 소수 둘째 자리 통일.
  상세 `docs/PHASE42_OPERATIONAL_POLISH.md`

- Phase 41 운용 콘솔·적응형 포트폴리오 UI: 현재 전황과 전략·전술 분리,
  명시적 왼쪽 메뉴, 영구 코어·상태 가변부·위성·구체제 잔여 구조와 자산별
  soft/hard 밴드, 12개 리스크 감시, 구조화 health·안전 복구 화면을 구현했다.
  페이지 로드 무쓰기·무DDL·무수집·무네트워크와 adaptive M0 주문 OFF를 유지했다.
  상세 `docs/PHASE41_OPERATIONS_CONSOLE_DESIGN.md`

- Phase 40 전환 제어 시작: M0 운영 증거와 M2 구조조건 분리, 검토용 M1 구조
  전환안, 상태별 QQQM 전환선, 승인 증거 보존, 대시보드·수동입력 상태 표시,
  ASK 동적 생산 권한 fail-closed 라우팅. 실제 주문·자동 승격 0. 상세
  `docs/PHASE40_ADAPTIVE_TRANSITION_CONTROL.md`

- Phase 39 생산 안전·M0 회계 강건화: Type 2/3·§4-2·§4-3·골든의 채택된
  행동 연결 복구, 경계 컷로스 25/15 및 중복 SELL 정정, ASK 전략/음수현금 게이트,
  월 적립 SGOV 파킹, 브로커 현금 3종 원자 대사, 현금 포함 동일 분모, migration
  상태 보존, 대시보드/ASK/health M0 가시성, 중첩 quarantine 점검. 생산은
  `legacy_v5`, adaptive 주문·자동 승격 0. 상세
  `docs/PHASE39_PRODUCTION_SAFETY_M0_HARDENING.md`

- Phase 38 M0 기반: 잘못 지정된 이전 방법론 기반 Phase 37을 이력 보존 방식으로
  철회. 올바른 2,648줄 문서/SHA를 기준으로 `adaptive_growth_v1` 버전 상수,
  독립 policy adapter, CASH_EQUIV 단일 풀, migration 4 정책 원장,
  수집 그림자 스냅샷, ASK 정책 권한 분리를 구현. 공용 DB migration 4와 첫
  Green/M0 스냅샷 적용 완료. 생산 비중·주문 변경 0

- Phase 31 단일 권위·쓰기 경계 복구: 완료
- Phase 31-G health 신호대잡음 정비: 완료
- Phase 32 lineage·수집 3상태·공용 DB migration 3: 완료
- 위기유형 CNC: 직교율 86.3%이나 2022 DoD 실패 → 카드·격발 승격 **기각**
- Phase 33 DHH: 하방 베타·적중률 재설계와 독립 에피소드 OOS 반증 완료.
  OOS 커버리지 33.3%, IMPAIRED 0건, 기존 상관 대비 증분 미입증 → 생산 승격
  **기각**, 연구 코드만 보존
- Phase 34 ARA: Stage A~D 완료. QLD·AVUV·SGOV `ROLE_OK`,
  KMLM·CTA `NOT_REDUNDANT`(위기 역할 표본 부족), RSSB·RSSY·GDE
  `PRELIMINARY`. 비중·밴드·격발 변경 0
- Phase 35 집행 가능성·포트폴리오 위험예산:
  방향 신호/주문 가능성 분리, 현금 부족 자금출처 요구, 위험예산 그림자,
  룰 재심사 90관측+5건, 역할 생존/티커 교체 예외. 자동 주문·비중 변경 0
- Phase 36 ASK 집행 계산·데이터 게이트:
  MOVE/VIX3M 1행 최신가 폐기 오류 수정, observation_date 신선도 정본화,
  blocked 적립 강제 보류, QLD 원화 가상주문·월 적립 Step 0→1 정수 계산,
  비용·자금·상한·사후 비중, 15분/원천변경 컨텍스트 자동 갱신, 다중 턴 이력 복구
  - 2026-07-29 19:33 첫 수집 완료: MOVE/VIX3M age 1, stale critical 0,
    `BLOCKED_DATA` 해제. SAHM_RULE 단일 지연으로 `degraded`(매수 차단 아님)
- GitHub Actions Linux CI 격리성 복구:
  공용 Drive DB가 없는 환경의 수집 경계 테스트 2종을 `temp_db`로 격리하고,
  유지보수 파일 목록 비교를 정렬해 Windows/Linux 순서 차이를 제거
- GitHub 병렬 이력 통합: 전체 회귀 통과 후 master 동기화
- 위험 임시 파일: `logs/quarantine`으로 격리·실행 차단 완료
- 로컬·GitHub·Google Drive 인수인계서: 3자 검사·원자 미러 도구와 기본
  작업 계약으로 통합

## 과거 세션 기록

> 아래 내용은 결정 근거 보관용 과거 스냅샷이다. 적힌 merge/push 명령과
> “즉시 확인” 항목을 현재 TODO로 다시 실행하지 않는다.

> **2026-07-19 후반 완료** (인수인계 §54 박제 — AI 참모 모델·추론·웹검색):
> 모델 최신화(Fable 5 추가/Sonnet 4.6 제거, Gemini 3.6 Flash·Pro 미출시,
> 라벨 정리) → 추론 강도 5단(none~xhigh) + 모드(standard/pro, **OpenAI Responses
> API 이관**) → 토큰 기본 16K+자동상향 → **웹 검색 옵트인 3공급자**(외부정보 격리
> 규율) → rate limit 자동 재시도. OpenAI 웹검색·추론 실검증 ✅. 639→654.

> **2026-07-19 완료** (인수인계 §51 박제 — PHASE30 백찬규 강의 외부 제안 이식):
> 제안 검증(격차 3건 사실 / Protocol 02/03 부재·리플레이 재활용 불가 정정) →
> T1 위성 1등 체크리스트(§31.10+04_trades 캡션) → **T2 QQQ 거래량 robust z**
> (`analyzers/volume_confirm.py` 로그+중앙값/MAD — 만기 스파이크 불변 핀 /
> QQQ_VOL_Z·QQQ_RV20 일별 수집 / 대시보드 격발 현황판 캡션 — **격발 무연결**,
> 승격 관문 4조 사전 박제) → T3 룰 통계 월별 축(동월 표본≥3 유보 라벨) →
> **VRP 보류**(VXN−RV20 ↔ VIX_TERM_RATIO 일치율 실측 후 재결재).
> 설계서: docs/PHASE30_TECHNICAL_SIGNAL_DESIGN.md. 630→639.

> **2026-07-09 저녁~07-16 완료** (인수인계 §50 박제 — AI 참모 대개편 ①~⑩ +
> ChatGPT 확장): 일지 참조 가시화(🔍 사전/📄 사후 상세+전문 뷰어) → 드라이브
> 재편 대응(연도 폴더·언더스코어·분기 실파일명 — **코요리 리뷰 자동 편입**) →
> 늦은 마운트 자기 치유 → 절단 머리+결론부 보존/상한 재보정(주간 28K) →
> **방법론 2층 주입**(METHODOLOGY_DIGEST+THRESHOLDS — 4번째 체크박스) →
> QLD 상한 사다리 특수 표 2종(자산 밴드/거품 Z 티어 + 실효 상한=min 명문) →
> **일지 위계 '⚖️ 관점 차이'**(정본=크로노스, 실사용 검증 합격) → 매매
> 컨텍스트(실체결 N건, 5번째 체크박스) → **총예산 150K자 자동 감축** +
> **ChatGPT 5.6 Luna/Sol**(openai 공급자, list_openai_models 스모크 ✅).
> health 새 기준선 **OK=97 / WARN=4** (OPENAI 키 표시 +1). 601→630.

> **2026-07-05~09 완료** (인수인계 §49 박제): 전수 감사(A-1 FRED 키 마스킹 +
> A-3 judge 핀 12종) → P27 실사용 강건화(R1 미수 크래시·R2 배당 §2-G·R4 분할
> 감지·R7 휴장일) → P28 상용 격차(M1 텔레그램 전환 푸시·M4 순유동성·M2 CSV
> 대사·M3 이벤트 캘린더 — M5/M6/M7 비채택 종결, Phase 26 폐기) → 정비(orphan
> 10종 삭제·PC_INDEX 종결·FOMC 반자동·health_check OK=93/WARN=1) →
> **P29 코요리 Q2 리뷰 격차 이식** (K0 RSSB 20% 유지 결재 / K1 집행 원장
> [미이행 빨간 배너] / K2 상관 배선 [RSSB 0.957 자동 적발 + 축소 후보 자동
> 등재] / K3 인플레 분열 캡션 / K4 평시 탄약 하한 — 채택 불가 4건 박제,
> 신규 격발 룰 0). 설계서: docs/PHASE29_REVIEW_GAP_DESIGN.md. 536→601.

> **2026-07-04 업그레이드 시리즈 완료** (설계+구현 — 신규 격발 룰 0):
> 종합 진단 `docs/STRATEGY_REVIEW_v2026.07.04.md` (강점 9·약점 W1~W9·U1~U8) →
> **P25 퀵윈 Q1~Q5**(CI + DB 무결성 3종/writer 스탬프 + 비히클 AUM 모니터·fallback
> + `docs/EMERGENCY_PROTOCOL.md` + 임계표 자동생성 `gen_threshold_table.py`) →
> **P23 반사실 그림자 원장**(B0/B1 그림자 + 현금흐름 미러 + RULE_TAXONOMY 귀속
> 30/90d + 05_comparison 곡선 + 분기 룰 P&L — `analyzers/shadow_portfolio.py`) →
> **P24 S9 하니스**(`backtest_secular_bear.py` — 왕복 분쇄기 검증 + 최후탄창 3×2).
> 설계서: docs/PHASE23·24·25_*_DESIGN.md (결재값 박제 완료). 376→534.

## 🔴 즉시 확인 (2026-07-19 후반 — AI 참모 모델·추론·웹검색, 사령관 PC)

**검증 완료(실호출 ✅)** — 이번 세션에서 확인된 것:
- OpenAI(Luna) 추론 effort **high·xhigh** + mode **pro** ✅ / Claude(Opus) **adaptive
  xhigh** ✅ / Gemini Flash `gemini-3.6-flash` 스모크 ✅.
- **OpenAI 웹 검색 ✅** — 실뉴스 검색 + 🌐 외부 출처 각주 + 격리 자기명시 확인.
- 토큰 16K 기본 + high/xhigh 자동상향(24K/32K), rate limit 자동 1회 재시도.

**남은 검증(선택 — 실호출 1회씩)**:
- **Claude/Gemini 웹 검색**: 각 모델 + 🌐 ON + "어제 나스닥 왜?" → 출처 각주 달리면
  확정. Claude 도구 타입 `web_search_20250305`(추정) 오류 시 → 에러 문구의 정확한
  버전으로 `ai_models.py` `WEB_SEARCH_TOOL_CLAUDE` 한 줄 정정.

**운용 원칙(rate limit 회피)**: 뉴스=🌐 ON + effort high / 시스템 상담=🌐 OFF +
effort medium. TPM(200K/분) 초과 시 자동 재시도 후에도 지속되면 요청 경량화
(웹 OFF·강도 낮춤·방법론 체크 잠깐 OFF) 또는 30~60s 대기. 근본 상향은 OpenAI
사용 티어(누적 결제액 기반).

## 🔴 즉시 확인 (2026-07-19 후반 — 참모 격차 보수 머지, 사령관 PC)

```
git fetch origin claude/investment-strategy-analysis-tudzkd
git merge origin/claude/investment-strategy-analysis-tudzkd --ff-only
git push origin master
```
- Streamlit **완전 재시작** → 💬 AI 참모 🗑️ 초기화(캐시) → 질문 후 📄 주입
  상세에서 시스템 섹션에 [기어/격발 진행]/[집행 원장 🚨]/[실질 위험노출]/
  [보조 판정 상태]/[세금·환율]/[히스테리시스]/[거래량 확인] 신규 블록 확인.
- ✅ 검증 합격 (2026-07-19): 참모가 RSSB BUY 미이행 최우선 + 딥바이 남은 %p +
  실질 노출/탄약 구분 인용 — 수치 오류 0 (인수인계 §51.7 박제).
- (같이 포함) 거래량 verdict 방향 중립화 정정(`507f561`) — 하회 중 급증은
  "매도 압력일 수 있음"으로 표시.
- **인수인계서 v2026.07.19 개정** (파일명 변경 — 구 07.16 → 07.19):
  `Copy-Item "D:\chronos-fleet\chronos_handover_v2026.07.19.md" "G:\내 드라이브\GitHub for Desktop\" -Force`
  (구 chronos_handover_v2026.07.16.md 드라이브본 삭제는 선택)

## 🔴 즉시 확인 (2026-07-19 — PHASE30 머지, 사령관 PC)

```
git fetch origin claude/investment-strategy-analysis-tudzkd
git merge origin/claude/investment-strategy-analysis-tudzkd --ff-only
.\venv\Scripts\python.exe -X utf8 -m pytest -m "not live_api" -q
.\venv\Scripts\python.exe -X utf8 collect_all.py
git push origin master
```
- collect_all 출력에 `QQQ 거래량 z (robust)` + `QQQ 20일 실현변동성` 신규 2줄 확인.
- Streamlit **완전 재시작**(모듈 캐시) → 대시보드 격발 현황판 "1차 장전" 아래
  🔎 거래량 확인 캡션 / 04_trades 위성 섹션 🥇 체크 캡션 확인.
- health_check: QQQ_VOL_Z/QQQ_RV20 는 첫 수집 전이라 일시 WARN 가능 — 수집
  1회 후 소멸이 정상.
- 인수인계서 드라이브 최신화:
  `Copy-Item "D:\chronos-fleet\chronos_handover_v2026.07.19.md" "G:\내 드라이브\GitHub for Desktop\" -Force`

## 🔴 즉시 확인 (2026-07-16 — 참모⑨⑩+문서 머지, 사령관 PC)

```
git fetch origin claude/investment-strategy-analysis-tudzkd
git merge origin/claude/investment-strategy-analysis-tudzkd --ff-only
git push origin master
```
- Streamlit **완전 재시작**(Ctrl+C — 모듈 캐시) → AI 참모 🗑️ 초기화 →
  🔍(매매 30건+일지 표) / 질문 후 📄(섹션 구성·전문 뷰어·예산 감축 표) 확인.
- 인수인계서 드라이브 최신화:
  `Copy-Item "D:\chronos-fleet\chronos_handover_v2026.07.19.md" "G:\내 드라이브\GitHub for Desktop\" -Force`
  (구 07.09본 삭제는 선택)
- **Bull-Bear 주간 입력** (마지막 7/2 — 2주 경과, 곧 신선도 WARN).
- (선택) METHODOLOGY_DIGEST.md 검수 / gpt-5.6-terra 등록 여부.

## 🔴 즉시 확인 (2026-07-09 — P29 머지, 사령관 PC) — ✅ 완료 (첫 가동 실측 §49.6)

```
git fetch origin claude/investment-strategy-analysis-tudzkd
git merge origin/claude/investment-strategy-analysis-tudzkd --ff-only
.\venv\Scripts\python.exe -X utf8 -m pytest -m "not live_api" -q
.\venv\Scripts\python.exe -X utf8 health_check.py
git push origin master
```
- health_check 에 "자산 상관 판정" 신규 섹션 — **RSSB 1Y ~0.957 즉시 WARN 정상**
  (코요리 수동 적발의 자동화). 총 WARN 2건(설계상 DB_PATH + RSSB)이 목표 상태.
- '2분기 연속 자동 등재'는 분기말 상관 이력 2개 필요 — 9월말부터 본격 활성.
- 집행 원장 대조는 다음 collect_all 부터 자동. 컷로스/딥바이 지시 5영업일
  미집행 시 대시보드 최상단 빨간 배너.
- Streamlit 재시작 + Ctrl+Shift+R: 4분면 카드 🌡️ 인플레 분해 캡션 확인.

## 🔴 즉시 확인 (2026-07-04 이후 — 사령관 PC)

1. **머지 + 첫 수집** (D0 그림자 시딩 자동):
   ```
   git fetch origin claude/investment-strategy-analysis-tudzkd
   git merge origin/claude/investment-strategy-analysis-tudzkd --ff-only
   .\venv\Scripts\python.exe -X utf8 collect_all.py     # [P23 그림자 원장] D0 시딩 확인
   .\venv\Scripts\python.exe -X utf8 health_check.py    # Q1/Q3/Q5 신규 점검 첫 실행
   ```
2. **GitHub Actions 첫 그린런 확인** (push 후 Actions 탭 — pytest not live_api)
3. ✅ **EMERGENCY_PROTOCOL 인쇄 완료 (2026-07-08)** — Q4 완결
4. ✅ **P24 S9 실행 완료 (2026-07-04)** — **최후 탄창 미채택 / 분쇄기 가설 기각**
   (S9 왕복 1·정적 대비 114%). 상세·한계: PHASE24 설계서 §11 / 인수인계 §48.6.

## 🔵 사령관 결정 대기 (신규 — 2026-07-04)

| # | 항목 | 내용 |
|---|---|---|
| A | ✅ **모래시계 — 현상 유지 확정** (2026-07-04 사령관) | 재설계 안 함. S9b run_regime 핀 2종이 현행 상호작용을 회귀로 보호. 공식 기록은 §4-A 실증 주석(문안 반영 대기) |
| B | ❌ **U8/Phase 26 폐기 (2026-07-08 사령관)** | ISA 미사용 확정 — 설계서 보존, 필요 시 §3 재활성 |

## 🔴 즉시 (2026-07-04 후반 — 사령관 PC)

5. ✅ **P24-⑤ 탄창 재심사 OOS 완료 (2026-07-04)** — 전 변형 기준 미충족 → **양 축 최종 기각·종결** (PHASE24 §12). ~~실행~~ (경로 MDD 축 — 기준 사전 결재 완료, PHASE24 §12):
   ```
   git fetch origin claude/investment-strategy-analysis-tudzkd
   git merge origin/claude/investment-strategy-analysis-tudzkd --ff-only
   .\venv\Scripts\python.exe -X utf8 backtest_secular_bear.py --mdd-round
   ```
   → 출력의 자동 기준 대조 결과를 세션에 붙여넣기 (채택 검토 or 최종 기각 박제)

## 🟡 다음 세션 후보

- ✅ **Phase 28 권고분 구현 완료 (2026-07-05)** — M1 텔레그램 전환 푸시(secrets TELEGRAM_BOT_TOKEN/CHAT_ID 기입 필요 — **노출 사고로 토큰 재발급 후**) + M4 순유동성 + M2 대사 도구 + M3 이벤트 캡션(FOMC 일정은 config MACRO_EVENTS_FOMC 사령관 기입)
- ✅ **Phase 27 권고분 구현 완료 (2026-07-05)** — R1 현금 음수 + R2 배당 기록(§2-G 카드) + R3/R6 캡션 + R4 분할 감지. 잔여: R5(Phase 26 통합)·R7(보류)

- ✅ **감사 A-3 완료 (2026-07-05)** — 판정 공백 5종 핀 12개 (test_judge_gaps.py, 전부 통과 — 방법론 일치 확인)

- ✅ 24-④ S9b run_regime 핀 2종 완료 (2026-07-04 후반 — 무력화+대조, 첫 실행 통과)
- ✅ **경미 정비 일괄 완료 (2026-07-08)** — GDP_NOWCAST 허용 120(관측일 분기앵커) / M2·CAPEX cadence override / orphan 9종 정리 스크립트(`cleanup_orphan_keywords.py` — **사령관 PC 1회 실행**: dry 확인 후 --apply) + R7 휴장일 + FOMC 기입·리마인더



> **2026-06-20 안정화 시리즈 완료** (인수인계 §41 — 4 불변식): G-2a 백업 sqlite +
> E 권위 단일조회 + E-2 price_asof/revision CAS + G 수집 실패전파(exit code) +
> F 거래그룹(leg_type) + F-2a 세금 FIFO USD+KRW(shadow) + H None/NaN 공통화. 297→339.
> **2차 경화 S1~S4**(상태계약/무결성+가격4중/승인형 over_sell/CRUD db_session) — 3차 리뷰 7건 닫음. 339→360.
> **세금 정직화 T1~T4**(tax_estimator 로트·매도조각 / 확실분+상한형 표시 / position_checkpoint 증권사 보정 / 거래일 환율). 360→**376**.
> ⚠️ **F-2b 대기**: tax_shadow_diff over_sell 15건/6종(QQQ·SOXL·SQQQ·TMF·TQQQ·TSLA) → **증권사 대조·데이터 정정**
>   후 세금 소비처 전환(그 전 금지). `link_legacy_cash --apply` 완료.

> **2026-06-17~19 세션 완료 요약** (인수인계 §40 박제됨 — 포트폴리오 권위 데이터 모델):
> - Phase A: db_session(예외 비삼킴) + 권위 발행 모델(partial 미손상) + 목표비중 폴백
>   제거 + `_save_regime_log` 성공확인 + save_trade 트랜잭션 dirty + **보유 게이트**
>   (스냅샷 dirty/stale 시 비중·적립 실행만 보류, 신호 유지).
> - Phase B: FIFO `position_ledger` 엔진 + 4소비처 통일(세금계산은 이미 FIFO라 미변경).
> - Phase C: 07/09 AI 컨텍스트 gated 노출. Phase D: FRED cadence 월간 6종 95일.
> - **2차 리뷰 경화(§40.7)**: 전량매도 계약단절·dirty 뒤 BUY/SELL 누출·FIFO 오류 무시·
>   AI None 크래시 4건 차단 + 회귀 4종(`test_authority_invariants.py`).
> - 설계 전문 `docs/PORTFOLIO_AUTHORITY_DESIGN.md`. 테스트 263 → **297**.

> **2026-06-16~17 세션 완료 요약** (인수인계 §39 박제됨):
> - 인플레 축 21-④b 룰화(r −0.12→+0.85) / 22-A STLFSI4 정보성(③ 골든보류 백테 기각)
> - 18-④ ICSA 회복 **폐기 확정** / 22-B 노동복합 정보성(백테→단독룰화 부적합·정보성 종결)
> - cosmetic(거품 Z 범례·63d N/A) / 인수인계 §39 추가.
> - ⚠️ **사령관 직접**: §2 본문 SKEW 임계 2건(§2-B 155/144, §4-2 150) — 인수인계 §39.8.

> **2026-06-16 후반 — 고정 임계 적응형 전환 완료** (사령관 "현실적 수치 재보정" 요청):
> - 신규 도구: `analyze_thresholds.py`(고착률 점검) · `backfill_indicator_history.py`
>   (SKEW/TNX/COPPER_GOLD/UMCSENT/T5YIE/USDKRW_ZSCORE 다년치 백필 — 사령관 PC 실행 완료)
> - B1 적응형: BUFFER 패널 SKEW/TNX/UMCSENT → 롤링 3년 분위수(자가보정). B2: SKEW_BRAKE
>   트리거 155/해제 144. B3: USDKRW z 정상 확인(버그 아님) + 히스토리 백필.
> - **§4-2 SKEW 다이버전스** 트리거 140→150(다년 p75, SKEW_BRAKE와 같은 구조적 고착
>   잔여분 — 적립 throttle 상시 발동). health_check 표류점검에 §4-2 발동율 편입.
> - health_check 에 `check_threshold_drift` 편입 — 고정 임계 표류 시 자동 [WARN].
>   → **앞으로 임계 재보정은 시스템이 먼저 알림** (수동 점검 불요).
> - 사령관 PC 1회: `rebuild_period_snapshots.py`(인플레 축 21-④b) + `backfill_indicator_history.py` 실행 완료.

> **이 파일 + 인수인계서(chronos_handover_v2026.07.19.md (저장소 루트))만 보면 이어서 작업 가능.**
> 핵심: 코드 미완료 작업 거의 없음. 대부분 "사령관 결정" 또는 "시간/검증 대기".

---

## 🔴 즉시 확인 (이번 세션 직후 — 사령관 PC)

0. **Phase 21-④b 인플레 축 룰화 — 역사 4분면 재계산 1회** (룰 변경됨):
   ```
   git pull
   .\venv\Scripts\python.exe -X utf8 backup_db.py
   .\venv\Scripts\python.exe -X utf8 rebuild_period_snapshots.py --dry   # 미리보기
   .\venv\Scripts\python.exe -X utf8 rebuild_period_snapshots.py         # 실제 재계산
   ```
   - 약 절반 달의 인플레 부호 이동 → 4분면/8-Phase 라벨 변경(의도된 정정). 거품 z 보존.
   - 라이브 4분면(대시보드)·향후 일별 스냅샷은 자동 v2 — **과거 history 만 재계산 필요**.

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
| 1 | ✅ **Phase 21-④b 인플레 축 룰화 완료** (본 세션) | 백테 r −0.12→+0.85 → 사령관 승인 → 생산 축 v2 교체. **남은 건 PC 재계산 1회(🔴 0번)** | — | PHASE21 §7 |
| 2 | ✅ **18-④ ICSA 회복 폐기 확정** (v2026.06.16) | 백테 기각 → 정보성 표시·`_judge_icsa_recovery`·config 제거, 백테 도구만 보존 | — | PHASE18 §18-④ |
| 3 | **EXPOSURE_FACTORS 수치 승인** | 기본값(AVUV β1.1/RSSB dur 6yr/GDE 0.9) | 감각과 다르면 config 한 줄 조정 | PHASE19 결정란 |
| 4 | ✅ **WTI 레벨 → WTI_1M 전환** (Phase 21-④b 룰화에 포함 완료) | 인플레 축 v2 가 WTI_1M(1M 충격) 채택·레벨 제거 — 별도 결정 불요 | — | PHASE21 결정란 |
| 5 | **Truflation/Cleveland 일별 나우캐스트** | FRED 월간분으로 80% 커버 | 일별 실시간 원하면 유료/통합 (후순위) | PHASE21 §1 |

---

## 🟡 선택 정비 (무해 — 급하지 않음)

| 항목 | 비고 |
|---|---|
| ✅ **orphan 키워드 DB 정리** (2026-07-08 완료) | `cleanup_orphan_keywords.py --apply` 로 9종 181행 삭제(백업 보존). PC_INDEX 도 orphan 편입(10종) — 재적용 1회 필요 |
| ✅ **PC_INDEX 값 정체** (2026-07-09 종결) | 원인 확정: market_indicators 쪽은 활성 기록자 없는 레거시 행(정본 = put_call_history, 격발 입력은 PC_EQUITY 뿐). orphan 목록 편입 + cadence 감시 제외 — `--apply` 1회로 행 삭제 |
| **period_document NoneType 포맷 취약** | 06-16 nan 때 weekly/monthly 문서 생성이 None 하나에 전체 크래시. nan 근본수정으로 트리거는 막혔으나, _build_summary_markdown 의 :.1f 포맷 None 가드가 근본 견고화 (선택) |
| **yfinance 레이트리밋 완화** | nan 빈도 줄이려면 호출 간 지연 or nan 티커 재시도. 09/15 이중 수집 + 견고화로 충분 — 선택 |
| **인수인계서 §39 박제** | Phase 21 + yfinance nan 수정 (다음 인수인계 갱신 시) |

---


## 🆕 2026-06-16 추가 (이번 점검)

- ✅ **Phase 21-④b 인플레 축 룰화 완료 (본 세션)**: 백테 결과(r −0.12→+0.85,
  사령관 승인) → 생산 `INDICATOR_SCORE_RULES` 인플레 축을 v2 로 교체(PPIACO/WTI
  레벨 제거 + CPI/PCE YoY·PPIACO_YOY·WTI_1M 편입). 그림자(`INFLATION_AXIS_V2`/
  `compute_inflation_score_v2`) 제거. `backfill_period_snapshots(force=True)` +
  `rebuild_period_snapshots.py`(거품 z 보존). 백테 OLD=레거시 동결/NEW=생산 일치.
  대시보드 그림자 비교 제거. 테스트 16종(고착 제거·실현 추종·생산=NEW·성장축 불변).
  **남은 사령관 작업: PC 에서 rebuild 1회(🔴 0번) — 과거 4분면 재계산.**
- ✅ **Phase 21-④a (정보성+백테)**: 그림자 v2 + backtest_inflation_axis.py 로
  근거 축적(위 21-④b 의 선행 단계 — 헌법 수집→정보성→백테→룰화 완주).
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
