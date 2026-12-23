# 크로노스 함대 — 역사·결정 색인

> 목적: 현재 정본을 비대하게 만들지 않으면서 과거 설계의 채택·기각·철회와
> 복구 경로를 한 곳에서 찾게 한다.
>
> 권위: 이 문서는 역사 색인이지 현재 전략의 수치 정본이 아니다. 현재 운용은
> `chronos_handover_v2026.08.02.md`, 코드, `docs/THRESHOLDS.md`를 따른다.

## 1. 상태 어휘

| 상태 | 의미 |
|---|---|
| 생산 | 현재 판정·표시·운영에서 사용 |
| 관찰 | 계산·기록하되 주문 권한 없음 |
| 정보성 | 설명·연구용이며 격발과 분리 |
| 후보 | 구현 또는 승격 전 설계 |
| 기각 | 검증을 통과하지 못해 생산 연결 금지 |
| 철회 | 잘못된 원천·전제 때문에 결과 전체를 권위에서 제외 |
| 완료 | 작업은 끝났지만 현재 사용 여부는 별도 권위로 판단 |

같은 Phase 번호가 서로 다른 연구에 재사용된 경우 이름까지 함께 본다. 특히
`Phase 31 위기 성격 연구`와 `Phase 31 운영 무결성`은 별개의 계열이다.

## Phase 84 — 출처·확인 입력·공급자 점검·미사용 코드 정리

- 날짜: 2026-09-09
- 문서: `docs/PHASE84_LINEAGE_INPUT_QA_CLEANUP.md`
- 상태: 출처/입력/코드 변경 구현, 실제 공급자 응답은 운영 요약 전송 승인 대기
- 복구: 삭제된 거래 화면 탭은 이전 master `91b40f7`의 `pages/04_trades.py`.
  역사 화면·계산 엔진은 보존. 운영 DB·전략·자동 주문 권한 변경 없음.

## Phase 68 — adaptive v2 생산 판단 전환

- 날짜: 2026-08-24
- 상태: 채택
- 설계서: `docs/PHASE68_ADAPTIVE_PRODUCTION_TRANSITION.md`
- 핵심: `adaptive_growth_v2`를 유일한 생산 판단으로 전환하고 `legacy_v5`는 역사
  replay·회귀 감사로 보관. 자동 주문은 OFF이며 canonical plan·자금 출처·결제·
  비용·세금·사용자 승인을 별도 관문으로 유지
- 데이터 감사: 운영 DB와 최근 수집은 핵심 판단 가능. 현재 보유의 RSSB·CTA·RSSY
  Hard Cap, QQQM+위성 전환선, CASH_EQUIV 목표 미달은 숨기지 않고 구조 전환 과제로 유지

## Phase 67 — 현금 원장과 주문용 결제현금 경계

- 현금 사건 원장과 브로커 잔고 감사를 분리하고 반복 주간 입력을 제거
- 이관 참조값이 사용자 확인이나 주문가능액 증명으로 보이는 오류 차단
- M0 구조 갭 초안과 canonical M1 주문 계산의 명칭·재원 선택 분리
- 문서: `docs/PHASE67_CASH_RECONCILIATION_EXECUTION_BOUNDARY.md`
- 상태: 생산 운영 경계. 전략 비중·밴드·주문 권한 변경 없음

## 2. 초기 기반과 Phase 8 이전

초기 v4.2~v4.8 계열은 다음 기반을 만들었다.

- 시장·포트폴리오 대시보드와 수동 입력
- Green/Amber/Orange/Red 레짐과 단계별 행동
- 거래 기록, 보유·현금, TWR 성과, 투자 일지
- 외부 AI 분석 컨텍스트와 API 연결
- QQQ SMA, VIX·MOVE·SKEW·put/call, 거시·노동 지표 수집
- 딥바이·컷로스·모래시계·버블 등 전략·전술의 초기 배선
- 데이터 지연, 미국장 시차, 결측과 실패를 구분하려는 운영 원칙

당시 전문은 현행 트리에서 제거했지만 Git에 봉인돼 있다. 문장·스키마 단위의
복구가 필요하면 `docs/archive/HANDOVER_LEGACY_MANIFEST_v2026.07.19.md`를 따른다.

## 3. Phase 8~13 — 상태·문서·AI 기반

### Phase 8 — 경제 4분면과 기간 스냅샷

- 성장·인플레 좌표, 일별 `period_snapshot`, 4분면 시각화 구축
- 거품 Composite Z와 동적 밴드 표시 기반 추가
- 상태: 생산/정보성 혼합. 현재 판정 정의는 현행 인수인계서 §5가 우선

### Phase 9 — 계층적 기간 문서

- 주·월·분기·연간 `period_document`와 누적 회고 엔진 구축
- 동일 데이터를 기간별로 재해석하고 AI 컨텍스트에 공급
- 상태: 생산 데이터 계열. 과거 UI 배치는 권위 아님

### Phase 10 — 포트폴리오 일별 상태

- `portfolio_daily_state`와 함대 시계열 구축
- 보유·가격·전략 상태를 일별 스냅샷으로 고정
- 상태: 생산 기반. 현재 권위 보유 계약은 현행 인수인계서 §8

### Phase 11 — 일지·리뷰 분리

- 투자 일지와 리뷰 결산을 별도 화면으로 분리
- Google Drive 시장 분석 reader 도입
- `trade_journal`, `broadcast_log`, `review_settlement`,
  `prediction_verdict` 제거
- 상태: 완료. 제거 테이블을 현재 스키마로 되살리지 않음

### Phase 12 — Annex D와 AI 상담

- Layer 0/1 조기경보, 4단계 신호등, ASK 대화 화면 도입
- 컨텍스트 계층과 일지 참조를 분리
- 상태: 생산 기반. 주문 답변의 최신 안전 계약은 Phase 36·39·40

### Phase 13 — Crisis Type와 겹치는 전술

- Crisis Type 분류, §4-2/§4-3, 골든 시그널, SKEW divergence 구축
- 70/30 적립 원칙과 위기별 행동 연결
- 상태: `legacy_v5` 생산 브리지의 일부. 장기 목적지 자체는 Phase 38 이후가 우선

## 4. Phase 14~20 — 운영 경화와 가시성

### Phase 14 — 운영 기반 정비

- 백업, health check, 모델 레지스트리, 판정 순수함수 분리, 골든·스키마 테스트
- 핵심 원칙: 정비가 투자 룰 판정을 몰래 바꾸지 않음
- 문서: `docs/PHASE14_HARDENING_PLAN.md`
- 상태: 생산 기반

### Phase 15 — 성과와 위성 자산

- 함대 성과 리포트, 위성 가격 자동 인식, 고용지표 보강
- 미국 ETF의 한국시간 1일 시차와 무거래일 0수익 처리 명시
- 문서: `docs/PHASE15_PERF_REPORT_PLAN.md`
- 상태: 생산 기반. 성과 권위의 최신 계약은 Phase 43

### Phase 16 — 스마트 적립

- 모멘텀·변동성·상관관계 기반 적립 배분을 설계
- 표본·승격 관문 부족으로 자동 주문에 연결하지 않음
- 문서: `docs/PHASE16_SMART_ACCUMULATION_DESIGN.md`
- 상태: 후보/관찰

### Phase 17 — 대시보드 정리

- 핵심 판정과 상세 거시·노동 지표를 접기 구조로 재배치
- 판정 로직과 DB는 건드리지 않는 UI 정리
- 문서: `docs/PHASE17_DASHBOARD_CLEANUP_DESIGN.md`
- 상태: 완료, 이후 Phase 41~44 UI가 최신

### Phase 18 — 경기 사이클 동행축

- 선행·동행·후행 3축 다수결로 회복/성장/둔화/침체 라벨 제공
- ICSA 회복 신호의 직접 격발 연결은 채택하지 않음
- 문서: `docs/PHASE18_CYCLE_COINCIDENT_DESIGN.md`
- 상태: 정보성

### Phase 19 — 데이터 신뢰와 위험노출

- 데이터 신뢰도 게이트, 실질 위험노출, 시스템 전수 감사
- 화면의 경고와 실제 주문 제한을 분리
- 문서: `docs/PHASE19_RISK_VISIBILITY_DESIGN.md`
- 상태: 생산 기반

### Phase 20 — 시나리오 리플레이와 신선도

- Scenario Replay, 동적 노출, 관찰 로그, 데이터 신선도 4층 구축
- 스케줄러를 앱 세션이 아닌 지속 실행 경로로 이동
- 문서: `docs/PHASE20_SCENARIO_REPLAY_DESIGN.md`
- 상태: 생산/연구 혼합

## 5. Phase 21~30 — 지표·계좌·실사용 검증

### Phase 21 — 실현 인플레 축

- 인플레 축을 보강하고 시계열·임계 정합을 검증
- 문서: `docs/PHASE21_REALIZED_INFLATION_DESIGN.md`
- 상태: 생산 기반

### Phase 22·22A — 미사용 지표와 금융스트레스

- 수집만 하던 지표의 실제 소비처를 감사
- STLFSI 기반 Systemic 확증과 노동 보조 신호는 유용성을 검토했으나 자동 격발
  승격은 기각 또는 정보성으로 제한
- 문서: `docs/PHASE22_UNUSED_INDICATOR_ACTIVATION_DESIGN.md`,
  `docs/PHASE22A_SYSTEMIC_STRESS_DESIGN.md`
- 상태: 정보성/기각

### Phase 23 — 룰 귀속

- B0 보유, B1 밴드, 실제 운용의 반사실 그림자 원장 구축
- 룰별 에피소드 효과는 근사치이며 최소 관측 전 판정 금지
- 문서: `docs/PHASE23_RULE_ATTRIBUTION_DESIGN.md`
- 상태: 관찰

### Phase 24 — 세속 약세장 리플레이

- 2000~2002 S9 리플레이로 새 카트리지와 방어 규칙 검증
- 자동 룰 추가는 기각; 모래시계 등 기존 구조의 보존 근거만 남김
- 문서: `docs/PHASE24_SECULAR_BEAR_REPLAY_DESIGN.md`
- 상태: 연구 완료/신규 승격 기각

### Phase 25 — 가드레일 퀵윈

- CI, 임계 자동 문서, 비상 프로토콜, 회귀·정합 검사를 강화
- 문서: `docs/PHASE25_GUARDRAIL_QUICKWINS_DESIGN.md`
- 상태: 생산 기반

### Phase 26 — 계좌 분리 추적

- 연금저축·IRP·ISA 분리 모델을 설계
- 복잡성과 현재 필요를 대조해 생산 계좌 권위로 승격하지 않음
- 문서: `docs/PHASE26_ACCOUNT_TRACKING_DESIGN.md`
- 상태: 후보/기각

### Phase 27 — 실사용 강건화

- 현금, 배당, split, 휴장일, 음수 현금·미수 표시 등 현실 예외 처리
- 문서: `docs/PHASE27_REAL_WORLD_ROBUSTNESS_DESIGN.md`
- 상태: 생산 기반

### Phase 28 — 상용 시스템 격차

- 텔레그램 상태 전환, 유동성, 거래 대사, FOMC 등 실용 격차 검토
- 비용 대비 가치가 낮거나 중복되는 제안은 기각
- 문서: `docs/PHASE28_COMMERCIAL_GAP_DESIGN.md`
- 상태: 선택 생산/기각 혼합

### Phase 29 — 리뷰 격차

- 실행 원장, 상관관계, 탄약 상태 등 분기 리뷰용 정보 보강
- 신규 격발 룰 없이 정보성으로 제한
- 문서: `docs/PHASE29_REVIEW_GAP_DESIGN.md`
- 상태: 정보성

### Phase 30 — 기술 신호

- 거래량 robust z 등 기술 신호의 증분가치 검토
- 전략 격발에는 연결하지 않고 보조 정보로 유지
- 문서: `docs/PHASE30_TECHNICAL_SIGNAL_DESIGN.md`
- 상태: 정보성

## 6. Phase 31~37 — 권위 복구와 실행 안전

### Phase 31 — 위기 성격 제3축 연구

- 디플레/인플레 위기 성격 분류의 증분가치를 검토
- 현행 생산 권위로 자동 승격하지 않음
- 문서: `docs/PHASE31_CRISIS_NATURE_DESIGN.md`
- 상태: 연구/기각

### Phase 31 — 운영 무결성

- 공용 DB fail-closed, 지정 기록자, 보조 PC `query_only`, 수집 lease,
  명시 migration, UI 무쓰기 계약 확립
- 문서: `docs/PHASE31_OPERATIONAL_INTEGRITY_DESIGN.md`
- 상태: 생산 핵심 계약

### Phase 31-G — health 신호대잡음

- 절전·지연·실패를 구분하고 중복 경고를 줄임
- 문서: `docs/PHASE31G_HEALTH_SIGNAL_AUDIT.md`
- 상태: 생산 기반

### Phase 32 — 데이터 lineage

- 관측일, 확보 시각, materialization 날짜를 분리
- 수집 run/stage를 `ok/degraded/failed`로 고정
- 문서: `docs/PHASE32_DATA_LINEAGE_DESIGN.md`
- 상태: 생산 핵심 계약

### Phase 33 — 장기채 DHH

- EDV 장기채 하방 헤지 건강도를 OOS로 검증
- 증분효과가 승격 기준을 충족하지 않아 생산 승격 기각
- 문서: `docs/PHASE33_DURATION_HEDGE_HEALTH_DESIGN.md`
- 상태: 연구 완료/기각

### Phase 34 — 자산 역할 감사

- QLD, KMLM/CTA, SGOV 등 전체·위성·증분 역할을 감사
- 자동 비중 변경 없이 역할과 중복을 기록
- 문서: `docs/PHASE34_ASSET_ROLE_AUDIT_DESIGN.md`
- 상태: 연구 완료

### Phase 35 — 위험예산과 집행 가능성

- 방향 신호와 실제 집행 가능성을 분리
- 필요액·가용 현금·부족액·자금 선택지를 계산하되 자동 매도·주문 없음
- 문서: `docs/PHASE35_PORTFOLIO_RISK_BUDGET_DESIGN.md`
- 상태: 생산/관찰

### Phase 36 — ASK 실행 계획

- 가상 주문, 월 적립, 환율·정수 수량·수수료·매수 후 비중 계산
- 데이터·현금·한도 게이트와 `BLOCKED_DATA` 신규 매수 보류를 AI 전체에 적용
- 문서: `docs/PHASE36_ASK_EXECUTION_PLANNER_DESIGN.md`
- 상태: 생산 안전 계약

### Phase 37 — 잘못된 방법론 원천 사건

- 철회된 `투자_방법론_버전_업데이트.txt`를 원천으로 한 변경은 전부 권위에서 제외
- 이후 올바른 `업데이트 예정 방법론.txt`를 SHA로 봉인해 재설계
- 상태: 철회. Phase 37 결론을 현재 전략 근거로 재사용 금지

## 7. Phase 38~44 — 새 전략 목적지와 운용 UI

### Phase 38 — `adaptive_growth_v1` M0

- 올바른 2,648줄 원천을 기준으로 영구 코어·상태 가변부·위성 구조 구축
- 기존 생산과 분리된 그림자 정책·migration 상태 추가
- 문서: `docs/PHASE38_ADAPTIVE_GROWTH_MIGRATION.md`
- 상태: M0 설계 그림자, 주문 권한 없음

### Phase 39 — 생산 안전과 회계

- Phase 37 철회 과정에서 함께 빠진 기존 생산 행동만 복구
- 현금·배당·ASK fail-closed와 M0 회계 관문 강화
- 문서: `docs/PHASE39_PRODUCTION_SAFETY_M0_HARDENING.md`
- 상태: 생산 안전 계약

### Phase 40 — 전환 제어

- M0→M1→M2 전환 상태와 단계별 권한 라우팅 구축
- 자동 승격·자동 주문 없이 사용자 승인과 체결 확인을 요구
- 문서: `docs/PHASE40_ADAPTIVE_TRANSITION_CONTROL.md`
- 상태: 생산 제어, 전략은 전환 중

### Phase 41 — 운용 콘솔

- 현재 상태, 전략·전술, 포트폴리오, 건강 화면을 책임별로 분리
- 문서: `docs/PHASE41_OPERATIONS_CONSOLE_DESIGN.md`
- 상태: 구현 완료. 세부 UI는 Phase 42~44가 최신

### Phase 42 — 실사용 UI 정합

- 현금 대사 UX, SAHM cadence, Claude Opus 5 모델 표기, 밴드 소수점·현금 표시 정리
- 문서: `docs/PHASE42_OPERATIONAL_POLISH.md`
- 상태: 생산

### Phase 43 — 이력과 성과

- 2024년 이후 거래원장 복구, 장기 원장과 최근 일별 스냅샷 분리
- SPY·QQQ 외 위험균형 벤치마크와 기간 선택 정합
- 문서: `docs/PHASE43_HISTORY_BENCHMARK_CLARITY.md`
- 상태: 생산. 표본 교집합 한계는 화면에 명시

### Phase 44 — 실제 운용과 목적지 분리

- `legacy_v5` 실제 생산과 `adaptive_growth_v1` 장기 목적지를 두 시간축으로 표시
- 영구/가변/위성 구분, 17개 전술 SSOT, 장기적으로 새 전략을 향하는 AI 답변 정렬
- 문서: `docs/PHASE44_STRATEGY_DESTINATION_UI.md`
- 상태: 생산 UI·M0 목적지 표시, 자동 승격 없음

### Phase 45 — 현금 사건·기업행동 정합

- 가격 스냅샷과 현금 사건을 분리해 무사건 현금 대사를 5영업일 이월
- CASH_EQUIV 금액 표시와 기업행동 기준점 기반 세금 상세 단일화
- 상태: 생산

### Phase 46 — 브로커 현금 단일 입력

- 브로커 잔고 저장 한 번으로 CASH 원장 delta·포트폴리오 비중·정책을 즉시 동기화
- 성과형 잔고 보정과 외부 입출금을 분리하고 대사 감사 행을 잠금
- 문서: `docs/PHASE46_CASH_SINGLE_ENTRY_RECONCILIATION.md`
- 상태: 생산

### Phase 47 — 공급자 중립 AI 참모 설계

- ASK와 네이티브 AI 앱이 공유할 DecisionPacket, 읽기 전용 Chronos 도구,
  Codex·Claude 월정액/API/local adapter 경계를 설계
- 생산/목적지/전환/17개 전술/현금/실행 게이트는 Chronos가 확정하고 AI는
  설명만 담당하도록 권한을 고정
- 월정액 실패 시 유료 API silent fallback 금지, Gemini 월정액은 공식 지원 확인 전
  비활성
- 문서: `docs/PHASE47_PROVIDER_NEUTRAL_ADVISOR_DESIGN.md`
- 상태: P47-A/B/C/D/G와 Phase 50~54 후속 경화 완료. 월정액 ASK와 읽기 전용 MCP
  연결, 전략·주문·DB schema 권한 변경 없음

### Phase 48 — 사용자 비용·위험헌법과 M1 검토안

- 실제 증권사 비용과 사용자 위험·자금 한도를 날짜별 원자 묶음으로 저장
- ASK·위험예산·M1 전환안·DecisionPacket이 같은 값을 읽도록 통합
- QLD 2배를 반영한 나스닥 환산노출과 비용 후 전환 부족액 표시
- 문서: `docs/PHASE48_USER_CONSTRAINTS_M1_REVIEW.md`
- 상태: 입력·계산·표시 생산. 2026-08-11 비용·위험 의미 모드 저장 확인,
  주문·자동 단계 승격 없음

### Phase 49~53 — adaptive 그림자 실행과 계산기 동등화

- 목적지 밴드·적립·Hard Cap·위성·MDD 그림자 엔진, 주문형 로컬 완결,
  수집 실패 원장, 실행 기준일 계보와 ASK/MCP 11개 계산기 동등화
- plan ID/hash, XNYS 신선도, 연속 매매 세션, 불완전 FIFO·평단 언어 제한
- 문서: `docs/PHASE49_ADAPTIVE_SHADOW_EXECUTION_ENGINE.md`,
  `docs/PHASE53_EXECUTION_LINEAGE_AND_CALCULATOR_PARITY.md`
- 상태: 생산 안전·그림자 계산. adaptive 주문 권한 없음

### Phase 54 — 크로노스 어드바이저 네이티브 안전 경화

- 전용 프로젝트 11개 도구 정합, 접두어 없는 프로젝트 한정 기본 작동
- Phase 55~56: 실전 계산 false stale·비용·딥바이 가정 교정, 동일 스냅샷 대안
  비교와 주문형 hash 검증 표시
- 동결 판단 세션과 canonical plan hash 검증, 다른 패킷 수량 혼합·모델 산술 차단
- M1 결제현금 선택 재원, FIFO/수량 증거 분리, 일지 3-2-1과 제외 내역 공개
- 문서: `docs/PHASE54_NATIVE_ADVISOR_HARDENING.md`
- 상태: 생산 상담 안전. 실제 주문·adaptive 승격·DB 쓰기 없음

### Phase 57 — adaptive_growth_v2 50·40·10 목적지

- 영구 코어50, Green QLD29, QQQM+위성 통합11, 현금10으로 목적지 재설계
- CTA Hard Floor0, 위성 상태 상한과 1:1 대체, 딥바이40·30·30/교전 상한
- 정책·계산기·화면·AI 문맥·방법론을 같은 버전으로 동기화
- 문서: `docs/PHASE57_ADAPTIVE_GROWTH_V2_50_40_10.md`,
  `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`
- 상태: M0 그림자·REVIEW_ONLY. 생산 `legacy_v5`, 주문 권한 없음

### Phase 58 — 운용 화면 정합·가독성 정비

- 실제 화면의 잘린 내부 코드, 고정 전술 개수, 성장·현금 색상 충돌, CTA·현금의
  잘못된 Hard 경계 표현과 중복 거시표를 정비
- 실제 생산 전술과 v2 적용 범위, 현재·목표·차이, 발표주기 신선도와 원시 lineage를
  분리해 표시
- 문서: `docs/PHASE58_OPERATIONS_UI_READABILITY.md`
- 상태: 표시 계층 정비. 전략·밴드·주문·DB 권한 변화 없음

### Phase 59 — 어드바이저 전환 우선순위·계산 계보 정합

- M1 전용 계산기 강제, plan.kind·결제현금 실사용·사후현금·통합 성장 버킷 제공
- 전체 Hard Cap 우선순위와 CTA 선택 브리지 분리, 모든 영구 코어 목적지 정렬 판정
- 관련 후속 질문 동결 세션 재사용, 일지·거래 주입 건강 상태 공개
- 문서: `docs/PHASE59_ADVISOR_TRANSITION_INTEGRITY.md`
- 상태: 읽기 전용 상담 정합 보강. 전략·밴드·주문·DB 권한 변화 없음

### Phase 60 — 영구 코어 역할 슬롯·교체 거버넌스

- 영구 코어를 티커가 아닌 역할 슬롯으로 정의하고 정상·긴급 교체 관문 확정
- 후보 탐색·평가기는 향후 과제로 분리, 자동 교체·주문 금지
- 문서: `docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md`
- 상태: 가이드 완료. 현행 티커·목표·밴드 변화 없음

### Phase 61 — 채권-주식 동행성 연구 오버레이

- Campbell·Pflueger·Viceira 공식 90관측 beta와 완료 분기 3년 구조 평균 재현
- 명목/실질/기대인플레 구성요소와 듀레이션 가격 스트레스를 분리
- 채권 방어 가능·혼합·듀레이션 압박·방어 무력화별 코어 연구 목표를 화면과
  DecisionPacket에 연결하고 최신 수집 실패 시 과거 성공값 사용 차단
- 문서: `docs/PHASE61_BOND_STOCK_COMOVEMENT_DESIGN.md`
- 상태: `RESEARCH_SHADOW`. 실제 v2 밴드·M1·주문 권한 변화 없음

### Phase 62 — 위성·QQQM 통합 버킷 v2.1

- 위성 5%와 상태별 6/4/2/2 총량 상한 폐기
- 개별 2%·동일 집중그룹 4%만 독립 Hard Cap으로 유지
- QQQM+모든 위성이 상태별 통합 성장 버킷을 완전히 공유
- 위성 메타데이터·변경 이력, 수수료 반영 현금 leg, 정본 분모 UI
- 기업 평가는 별도 시스템, 크로노스는 포트폴리오 한도·거래·성과만 담당
- 문서: `docs/PHASE62_SATELLITE_BUCKET_V21.md`
- 상태: 목적지 M0 revision. 생산 `legacy_v5`·후보 주문 OFF 유지

### Phase 63 — 위성 표준 분류·그룹별 포트폴리오 화면

- 거래 입력을 포트폴리오 매매 → 위성 매매 → 현금 입출금 순서로 정렬
- 자유문 집중그룹·위험 태그를 안정 코드/한글 선택 UI로 표준화
- 기존 비표준 값은 보존하고 현재 미분류 종목에는 사용자 확인용 추천 초깃값 제공
- 포트폴리오에서 집중그룹 합계·4% 잔여·개별 2%·미분류·위험 노출을 함께 표시
- 문서: `docs/PHASE63_SATELLITE_CLASSIFICATION_UI.md`
- 상태: 화면·분류 사전 구현. 전략·밴드·주문 권한 변화 없음

### Phase 64 — 입력 분류 거버넌스

- 전 앱 자유문 위젯을 감사하고 메모·일지·검색·티커·외부 문서 ID만 자유문으로 유지
- 위성 외부 평가 기준일과 거래 수정일을 날짜 전용 위젯·ISO 저장으로 표준화
- 분류·유형·상태·그룹·태그·날짜 자유문 재유입을 AST 정적 검사로 차단
- 도메인 taxonomy 단일 정본, 한글 라벨, 추천 비자동확정, 기존값 보존 계약을 개발
  지침에 고정
- 문서: `docs/PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md`
- 상태: UI·개발 계약 구현. 전략·밴드·주문·DB schema 권한 변화 없음

### Phase 65 — 현재 권한·구전략 잔재 정합

- AI 상담·AI 정밀 분석·투자일지 회고의 구버전 고정 프롬프트를 공통 권한 계약으로 통합
- AI 정밀 분석에 질문 시점 DecisionBrief와 canonical 딥바이 계산을 연결
- v5 화면은 생산 브리지로, v2는 장기 목적지로 범위를 명시
- 인수인계의 방법론 SHA·GDE/AVUV 목적지 목표·위험헌법 완료 상태 정정
- 문서: `docs/PHASE65_CURRENT_AUTHORITY_CONSISTENCY.md`
- 상태: 권한·표시·문서 정합 보강. 전략·밴드·주문·DB 권한 변화 없음

### Phase 66 — 동적 정책 배선·하드코딩 감사

- 정책명·전환 단계·생산/목적지 자산·벤치마크·상태 목록을 중앙 정본에서 파생
- 화면·ASK·실행계획·백테스트가 정책 변경을 따르는지 변이 테스트로 검증
- 비활성 구화면과 역사 재현용 상수는 실행 권한과 분리해 명시
- 문서: `docs/PHASE66_DYNAMIC_POLICY_WIRING_AUDIT.md`
- 상태: 정책 소비자 배선·회귀 방지 구현. 전략·밴드·주문·DB 권한 변화 없음

### Phase 67 — 현금 대사·주문용 결제현금 경계

- 현금 사건 원장과 브로커 잔고 감사를 분리하고 반복 입력 제거
- 이관 참조값은 회계에는 사용하되 주문가능액 증거로 자동 승격하지 않음
- 문서: `docs/PHASE67_CASH_RECONCILIATION_EXECUTION_BOUNDARY.md`
- 상태: 실행 증거 경계 구현. 전략·밴드·자동 주문 권한 변화 없음

### Phase 68 — adaptive v2 생산 판단 전환

- `adaptive_growth_v2`를 유일한 생산 판단으로 전환하고 v5를 역사 보관
- 보유구조 미정렬과 자동 주문 OFF를 유지한 채 승인형 M1 전환으로 분리
- 문서: `docs/PHASE68_ADAPTIVE_PRODUCTION_TRANSITION.md`
- 상태: 생산 판단 전환 완료. 실제 체결·자동 주문 승격은 별도

### Phase 69 — 어드바이저 컨텍스트·차단 설명 정합

- 최신 주·월·분기 일지가 예산을 넘으면 축약하고 DecisionPacket·세션·계획은 보존
- 현금 차단 복구 경로와 Hard Cap 구조 위반/즉시 검토/관찰 분류를 구조화
- 문서: `docs/PHASE69_ADVISOR_CONTEXT_INTEGRITY.md`
- 상태: 읽기 전용 상담 정합 보강. 전략·밴드·DB·자동 주문 권한 변화 없음

### Phase 70 — 어드바이저 기본 복원력·위성 근거 배선

- 일지 축약 시 계산 계속을 사용자 반복 문구가 아닌 기본 계약으로 고정
- 호출별 결과 패킷·프로필·축약 상태를 `journal_delivery`로 분리해 소급 오해 방지
- M1·적립·Hard Cap·운용 콘솔에 위성 집중그룹 정본 사전을 일관되게 전달
- 문서: `docs/PHASE70_ADVISOR_DEFAULT_RESILIENCE.md`
- 상태: 읽기 전용 상담 근거 정합 보강. 전략·밴드·DB·자동 주문 권한 변화 없음

### Phase 71 — 미국 완료 세션 기준 실행 신선도

- KST 판단일을 그대로 세던 false stale을 폐장 완료 XNYS 세션 기준으로 교체
- 일지 일부 예산 제외는 `OK`가 아닌 `REDUCED`로 표시하되 계산 권위는 보존
- 가격이 stale이어도 Hard Cap 우선순위 등 가격 독립 M1 구조 판단은 계속 제공
- 문서: `docs/PHASE71_MARKET_SESSION_FRESHNESS.md`
- 상태: 실행 입력·설명 상태 정합 보강. 전략·밴드·DB·자동 주문 권한 변화 없음

### Phase 72 — 성공 계획 증거와 M1 정책 우선 재원

- 성공한 canonical 수량 계획에도 XNYS 판단시각·관측일·경과/허용 세션을 봉인
- M1 고정 CTA 브리지를 즉시 Hard Cap 우선 재원으로 동적 정렬하고 동일 plan 안의
  재원 대안 비교를 지원
- 문서: `docs/PHASE72_ADVISOR_PLAN_EVIDENCE.md`
- 상태: 실행 입력·설명 상태 정합 보강. 전략·밴드·DB·자동 주문 권한 변화 없음

### Phase 73 — 어드바이저 전송 예산과 고정 세션 보존

- 150,000자 첫 문맥 한도에서 설명 원문만 compact하고 DecisionPacket·세션은 보존
- 극단적 크기도 session bootstrap으로 canonical 계산을 계속하며 DB 장애와 분리
- 계산 결과의 canonical plan 전문 중복을 제거하고 단일 수량 권위를 유지
- 문서: `docs/PHASE73_ADVISOR_TRANSPORT_BUDGET.md`
- 상태: MCP 전송 복원력 보강. 전략·밴드·DB·자동 주문 권한 변화 없음

### Phase 74 — 거래·포트폴리오 즉시 정합과 수집 경고 가독성

- 거래·현금·보유 기준점 변경 뒤 직전 complete 가격과 체결가로 전체 원장을 즉시
  재생해 다음 정기 수집까지 보유 화면이 지연되던 구조를 제거
- 단순 증감이 아닌 원장 전체 재생, 거래 revision CAS, 가격 증거 부족 시 dirty 유지로
  중복 반영과 거짓 정상 방지
- 수집 `degraded`의 이중 JSON을 한글 원천 목록·영향·자동 재평가 경로로 표시
- 문서: `docs/PHASE74_TRADE_PORTFOLIO_IMMEDIATE_SYNC.md`
- 상태: 운영 정합·가독성 보강. 전략·밴드·DB schema·자동 주문 권한 변화 없음

### Phase 75 — 전 시스템 연결·실사용 실패 감사

- 활성 12개 화면의 입력→DB→포트폴리오→정책/M1→ASK 연결을 공통
  동기화 계층으로 정리
- 원본 commit과 파생 갱신 성공을 분리해 거짓 성공·조용한 실패를 제거
- 회계→정책 연결 실패를 `BLOCKED_POLICY_ACCOUNTING`으로 DecisionPacket까지
  전파하고 이전 수량 재사용을 차단
- 문서: `docs/PHASE75_SYSTEM_CONNECTION_AUDIT.md`
- 상태: 운영 연결·가시성 보강. 전략·밴드·DB schema·자동 주문 권한 변화 없음

### Phase 76 — 인수인계 완전성·새 창 재개 감사

- 인수인계 본문을 당시 6/6 공용 DB, 코드, Phase 31~75 정본과 전체 재대조
- 오래된 스냅샷·검증선·AI 권한 문장을 제거하고 현재 포트폴리오·현금 증거·MCP 11개·
  Phase 75 연결 계약을 본문에 흡수
- 로컬/GitHub/Drive 드리프트와 새 창의 정확한 재개·DB 경로 지정 절차를 명시
- 문서: `docs/PHASE76_HANDOVER_COMPLETENESS_AUDIT.md`
- 상태: 문서 정본·재개 안전성 보강. 전략·밴드·DB schema·자동 주문 권한 변화 없음

### Phase 77 — 독립 투자 운용 헌장·전략·전술 통합 감사

- 기존 v2 방법론 정본을 계좌 전제부터 반증·과최적화 감사까지 독립적으로 읽히는
  투자 운영체계 문서로 확장
- Layer 0·1·2, 4분면 입력, 17개 전술, MDD 기어, 현금·세금·AI·canonical plan,
  증거 등급과 상황별 행동을 한 파일에 통합
- 구형 탐지기의 역사 숫자와 v2 생산 행동의 권한을 분리해 구전략 우회 해석을 방지
- 상태: 문서·검증 정본 보강. 전략 수치·DB schema·자동 주문 권한 변화 없음

### Phase 78 — 전략 권한·딥바이 탄약·레짐 경계 감사

- Layer 1 단독 1점을 Green 단일 확인 관찰로 표시하되 거래·밴드 권한은 부여하지 않음
- 딥바이 40/30/30을 검증 CASH_EQUIV+같은 plan의 승인 매도 순대금으로 고정하고
  cycle/hash, 별도 보충 탄약, 스냅샷 미존재 수량 차단을 구현
- v1·구 Yellow 탄약·팩터 순환을 보관 권한으로 내리고 확인된 위성을 나스닥 정책
  프록시에 포함
- 수치 수용 기준을 `UNSET`으로 명시해 M1은 유지하고 FULLY_LIVE만 차단
- 후속 운영 연결 감사에서 일별 스냅샷·대시보드·거래·ASK·AI가 공통 v2 정책 투영을
  쓰도록 통합하고, 위성 0% 목표와 v5 목표·드리프트 누출을 차단
- 저VIX만으로 MAIN1을 즉시 격발하던 표현을 제거하고 SMA20 3거래일 연속 안착 계약을
  실제 판정과 화면 문구에 일치시킴
- 문서: `docs/PHASE78_STRATEGY_AUTHORITY_AMMO_AUDIT.md`
- 상태: schema v7·실행 계보·어드바이저 문맥 보강. 자동 주문 권한 변화 없음

### Phase 79 — 투자 운용 헌장 운영 정합 개정

- 독립 방법론을 현재 v2 정책 투영, 모든 Hard Cap 구조 위반과 즉시 축소 관문의 분리,
  사건 기반 현금 대사, MAIN1 SMA20 3거래일 확인 계약까지 다시 감사
- 정적 위험노출의 전략 목표가 legacy 구성표를 읽어 현금 0%·나스닥 정책 프록시
  40%로 표시되던 누출을 제거하고 v2 Green 현금 10%·나스닥 정책 프록시 69%로 통합.
  QQQM도 정적 팩터 사전에 명시해 기본 폴백 경고를 제거
- 후속 live 감사에서 adaptive 정책 스냅샷이 존재할 때 포트폴리오 수집을 중단시키던
  지역 import shadow를 제거하고 같은 조건 회귀와 공용 DB 복구 수집으로 봉인
- 문서: `docs/PHASE79_INVESTMENT_METHODOLOGY_OPERATIONAL_ALIGNMENT.md`
- 상태: 문서·표시 정합 수정. v2 목표·밴드·DB schema·자동 주문 권한 변화 없음

### Phase 80 — CASH 원장 단일 현금 권위

- 오래된 이관 참조 브로커 USD가 현재값처럼 보이던 원인을 공용 DB 사건 계보로 확정
- CASH 거래원장 USD를 실제 사용 가능 USD와 포트폴리오 USD 현금의 단일 권위로 통합
- 활성 입력을 `실제 사용 가능 USD` 한 금액·거래 화면 한 경로로 줄이고 과거 브로커
  묶음은 감사 참조로 격하
- 수집·실시간·정책·Advisor가 공통 현금 회계를 사용하도록 중복 계산 제거
- 문서: `docs/PHASE80_CASH_LEDGER_SINGLE_AUTHORITY.md`
- 상태: 현금 의미·UI·하류 배선 단순화. DB schema·자동 주문 권한 변화 없음

### Phase 81 — 현금 런타임 안전·백테스트 격리

- 현금 원장 커밋 뒤 UI가 삭제된 날짜 변수를 참조해 실패하던 미보고 부분 성공을
  실제 저장일 반환과 공통 mutation 서비스로 수정
- 저장 성공과 파생 `partial`을 분리하고 실제 Streamlit 버튼 클릭 회귀 추가
- 자본 이중계상·시가평가 누락·고정 탄약 위반과 현금 10% 제거가 확인된 백테스트를
  활성 메뉴에서 격리하고 잘못된 딥바이 인라인 계산 제거
- 문서: `docs/PHASE81_RUNTIME_SAFETY_AND_BACKTEST_QUARANTINE.md`
- 상태: 런타임·UI 안전 수정. 전략 목표·밴드·DB schema·자동 주문 권한 변화 없음

### Phase 82 — 위성 산업군 확장·WMT 분류·추천 명시 확인

- 날짜: 2026-09-07
- 위성 주 집중그룹을 7개 분야·27개 실제 산업과 재검토 임시값으로 확장하고 보조
  위험 태그를 34개로 정리
- WMT는 최신 공식 공시를 근거로 `종합·식료품 소매`를 권고하고 옴니채널·소비 경기·
  공급망·환율을 보조 노출로 제시
- 추천을 저장 기본값에서 분리해 명시적인 불러오기와 최종 저장을 요구
- `OTHER_REVIEW`는 기존값을 보존하되 4% 집중도 검사 완료 증거로 사용하지 않음
- 공식 한글 라벨과 표준 코드가 M1·구조 준비에서도 같은 4% 버킷으로 합쳐지도록 정규화
- 문서: `docs/PHASE82_SATELLITE_TAXONOMY_EXPANSION.md`
- 상태: 생산 UI·분류 안전 수정. 전략·밴드·DB schema·자동 주문 권한 변경 없음

### Phase 83 — 실사용 감사 오류 수정

- 날짜: 2026-09-08
- 잘못된 CASH 무효화, 기준점과 스냅샷 revision 결속, 자연어 부정·미확인 방어,
  ASK M1 현금 선택 전달, 위성 두 폼의 저장 분류 동기화
- 공급자 오류·수집 로그 키 마스킹, 중복 수집 상태 보존, 원가 없는 TLH 보류
- BUBBLE_Z 값/출처 원자 저장과 현재 계산의 과거 소급 차단. 실제 입력 관측일은
  아직 미확인이므로 NULL/degraded 유지
- 문서: `docs/PHASE83_AUDIT_ERROR_FIXES.md`
- 상태: 오류 재발 방지. 운영 DB·schema·전략 수치·자동 주문 권한 변경 없음

## 8. Phase 85~128 및 이후 운영·문서 전환 이력

### Phase 85~128 — 상담 정합·분리·플랫폼·세대 연구

- Phase 85~108: 실응답 오탐·출처 정비·본체/어드바이저 분리·주 PC 통합 설치. 각 Phase 상세는 `docs/PHASE85_*.md`~`docs/PHASE108_*.md` 및 `chronos_handover_v2026.08.02.md` §19 참조.
- Phase 109~128: 인수인계 재작성·판단 기록·기회 관찰 연구·세대 이력·방법론/새 창 정비. 상세는 `docs/PHASE109_*.md`~`docs/PHASE128_*.md` 및 `docs/TODO_NEXT.md` 참조.
- 2026-10-13~11-26 플랫폼·증권사·운영 이전: `docs/PLATFORM_*.md`, `docs/BROKER_*.md`, `docs/CHRONOS_STORAGE_LAYOUT.md`, `chronos_handover_v2026.08.02.md` 상단 날짜별 기록 참조.

### 2026-12-23 — 개발 문서 간소화 및 지도 통합

- 날짜: 2026-12-23
- 상태: 채택(개발 운영 문서 전환)
- 핵심: 기존 상세 개발 운영 정책(v3.5 r3, `docs/CORE_GUARDRAILS.md`)과 미적용 B안 개정 후보(최신 후보 SHA-256 `e02c98d634b2ce8735f3171f637113bee72329534daf5a463efa1a3dc9a2c45a`, 잠정 심사 8/9회, 2026-12-23 Claude 웹 회신 PASS_WITH_NOTES이나 실행 적격·정식 채택 미확정)을 상시 개발 규칙에서 제외하고 역사 자료로 보관했다.
- 현행 정본: `docs/CHRONOS_MAP.md`(지도), `docs/CHRONOS_DEV_PRINCIPLES.md`(한 페이지 개발 원칙), `docs/FAILURE_CASES.md`(실패·주의 사례)로 통합하고, `AGENTS.md`·`CLAUDE.md`·`docs/START_NEW_CHAT.md`를 간결한 진입 안내로 정리했다.
- 보관 위치: 과거 정책·심사 산출물은 해시를 유지한 채 `D:\chronos-system\chronos-data\development-materials\policy-review\`에 보관한다(보관은 승인이나 효력 부여가 아님).
- 불변 경계: 투자 Production Policy(`adaptive_growth_v2` / `M1_POLICY_TRANSITION_LIVE` / 자동 주문 OFF), 원장·운영 DB·보안·백업/복구·Advisor 읽기 전용 계약 및 기존 HOLD는 해제하지 않는다.

## 9. 주제별 빠른 탐색

| 바꾸려는 것 | 먼저 볼 역사 | 현재 권위 |
|---|---|---|
| 전략 비중·밴드 | Phase 13, 33~40, 44 | 인수인계서 §3~7, `config.py` |
| 시장 지표·레짐 | Phase 8, 18~22, 30~32 | 인수인계서 §5·§10, `analyzers/regime.py` |
| 보유·현금·세금 | Phase 10, 15, 26~29, 35, 39, 45~46, 67, 74~81 | 인수인계서 §8, 포트폴리오·원장 모듈 |
| AI 상담·모델 | Phase 12, 14, 35~36, 39~42, 44, 47, 50~54, 69~78, 85~107 | 인수인계서 §6·§12, Phase 47·54 설계, `ai_models.py`, `advisor/`, `chronos_mcp/` |
| 화면·성과 | Phase 15, 17, 19, 41~44, 58, 74~76, 81 | 인수인계서 §9·§11, `app.py` |
| DB·수집·복구 | Phase 14, 20, 25, 27~32, 39, 74~78, 81, 108~128 | 인수인계서 §10·§13~14 |

## 10. 이력이 문서에 없을 때

1. 현재 정본과 `docs/TODO_NEXT.md`에서 현행 상태를 먼저 확인한다.
2. 이 색인에서 관련 Phase와 상태를 찾는다.
3. Phase 14 이후는 대응 설계서를 읽는다.
4. Phase 1~13 또는 정확한 과거 문장이 필요하면 legacy 매니페스트의 Git 객체를
   읽는다.
5. 그래도 코드와 문서가 다르면 코드를 검증하고 문서 drift로 기록한다. 임의로
   과거 계약을 되살리지 않는다.

