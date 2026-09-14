# 크로노스 함대 — 개발·운용 인수인계서 현재 정본

> 고정 배포 파일명: `chronos_handover_v2026.08.02.md` — 코드·동기화 경로의 호환성을
> 위해 이름은 유지하고 제목과 본문을 현재 정본으로 갱신한다.
>
> 전면 재작성일: 2026-08-02 KST · 출처·입력·점검기·코드 정리: 2026-09-09 KST
>
> 코드 기준: Phase 99 비AI M1·딥바이 계산 화면 (전체 분리 미완료, Phase 96까지 배포 완료)
> 실응답 검증: Phase 87 응답 2·차단 1 이후 Phase 88 로컬 수정, 수정 후 실호출은 대기
>
> 운영 데이터 기준: 2026-09-10 새 수집·원가 대사 및 승인 WMT 분류 저장
>
> 문서 성격: 상세 투자방법론과 실제 주문 권한·데이터·DB·AI·운영 계약을 잇는 최상위 안내서

이 문서는 이전 인수인계서에 새 기록을 덧붙인 개정판이 아니다. 2026-07-19판
5,689줄 전체의 제목·본문·코드 덤프·완료 기록을 다시 분류하고, 현재 코드와
공용 DB 및 Phase 31~88 설계·감사를 대조해 새 전략 중심으로 다시 쓴 문서다.

과거 세부 이력은 Git과 `docs/PHASE*.md`에 보존한다. 이 문서에는 지금도 유효한
계약, 현재와 목적지의 차이, 안전하게 목적지로 이동하는 방법만 남긴다.

---

## 0. 가장 먼저 읽을 결론

### 0.1 지금 실제로 작동하는 것

| 구분 | 현재 상태 | 의미 |
|---|---|---|
| 생산 판단 정책 | `adaptive_growth_v2` | 오늘의 상태·밴드·전술·구조 전환 방향의 유일한 권위 |
| 현재 구조 | 영구 코어 50% + 상태별 성장·현금 50% | Green은 QLD 29% + QQQM·위성 11% + 현금 10% |
| 전환 단계 | `M1_POLICY_TRANSITION_LIVE` | v2 방향으로 승인형 구조 전환 중 |
| 자동 주문 권한 | OFF | 판단 권위와 자동 주문 권한을 분리하며 canonical 승인 주문만 허용 |
| 보관 정책 | `legacy_v5` | 역사 replay·회귀 감사 전용, 현재 fallback 아님 |
| 시장·전술·건강 | 동적 | 현재 전황 또는 최신 DecisionPacket이 권위 |
| 실제 실행 게이트·지시 | 동적 | 생산 정책과 질문 시점 데이터로 다시 계산 |
| 실제 자금 상태 | 동적 | 필요액·사용 가능 원장 현금·부족액·비용을 패킷에서 함께 확인 |
| 구조 전환 상태 | 동적 | v2 밴드 대비 Hard Cap·현금·성장 버킷 과제를 질문 시점 계산 |
| v2 계산기 | 현재 생산 방향·승인형 수량 | QQQM+위성 통합 밴드·적립·Hard Cap·40·30·30 MDD, 자동 주문 없음 |
| 채권 역할 판정 | Phase 61 연구 그림자 | 명목/실질/기대인플레 beta와 듀레이션 스트레스, 주문 권한 없음 |
| 단일 확인 관찰 | Green 유지·`SINGLE_CONFIRMATION_WATCH` | Layer 0 비활성·Layer 1 1점·Layer 2 비활성, 거래 권한 없음 |
| 딥바이 탄약 | 승인된 고정 cycle/hash | 검증 CASH_EQUIV+같은 plan의 승인 매도 순대금, 40/30/30 공통 분모 |
| 수치 수용 기준 | `UNSET` | M1 비차단, `FULLY_LIVE`·자동 주문 차단 |

### 0.2 해석 원칙

Phase 84에서 거품 계산의 실제 입력·원천 날짜·수집 이력을 해시로 추적한다.
원천 결손은 임의 보충하지 않고 저하 상태로 보존한다. ASK M1·딥바이 질문은 계산
전 짧은 구조화 폼에서 자금·현금 사용·모의 전제를 확인하며 실제 거래나 주문 승인이
아니다. 도달 불가 거래 탭은 제거했고 역사 재현 화면은 보존했다.
구독형 AI 실응답 3건 중 2건을 받았고 1건은 평단 검사로 차단됐다. Phase 85에서
별도 재현한 부정문 오탐을 수정했으며 전체 품질 합격으로 표시하지 않는다. QQQ 가격의
상위 신선도는 완료 미국 세션으로 판정하고 원천일·경과 세션을 따로 보존한다.
상세는 `docs/PHASE85_ADVISOR_GUARD_AND_PRICE_FRESHNESS.md`를 따른다.

Phase 86에서 이익수익률의 값·날짜 결속, RSP/SPY 파생 출처와 반복 수집의 3개월
기준월을 수정했다. QQQ 원천일은 9월 9일 밤 조회에서 9월 8일로 갱신됐다. 거품
월별 역사 입력의 출처 결손은 소급 보정하지 않는다. 9월 10일 07:41 새 수집에서
이익수익률·ERP·RSP/SPY 비율의 새 출처는 정상이고 3개월 기준월도 6월로 고정됨을
확인했다. 과거 기준월과 거품 역사 증거는 계속 NULL/degraded다.
읽기 전용 근거와 정리 후보의 실제 상태는 `docs/PHASE86_SOURCE_LINEAGE_MAINTENANCE.md`를 따른다.

Phase 87에서 사용자 승인 WMT 태그를 저장하고 정책까지 갱신했다. 입력 원가는
취득원가라는 사용자 확인을 보존하며 현재 수량·달러 평단의 앱 연결은 일치한다.
원화 기준점·역사 매수 부족분은 임의 보충하지 않는다. 외부 전송 범위 고지 후 사용자
계속 승인으로 AI 실제 3건을 재검증해 응답 2·차단 1을 확인했다. 권한 응답의 근거
경로 오류 1개와 차단 원인 세분화 검증은 남으므로 전체 품질 합격으로 표시하지 않는다.
과거 Excel 이관 코드와 값은 대조하되 원천일·빈티지 미확인은 유지한다.
상세는 `docs/PHASE87_APPROVED_OPERATIONS_VERIFICATION.md`를 따른다.

Phase 88에서 주문 방법론 누락, 요약의 운영 경고 소실, 잘못된 근거 경로의 통과를
수정했다. 보유 수량·기록 원가·확정 분류를 연결하고 관측일/저장일, 일지 절단,
거래 본문/건수와 문서 SHA를 맞췄다. 현재 상태·생산 정책·자동 주문의 명시 모순은
설명과 불확실성 모두 검사하되 전체 자연어 정확성 보증으로 표시하지 않는다.
운영 DB·원장·전략 수치·자동 주문은 불변이다. 수정 후 실응답과 원격/Drive 반영은
별도 승인 대기이며 상세는 `docs/PHASE88_ADVISOR_EVIDENCE_INTEGRITY.md`를 따른다.

1. **오늘의 실제 판단**은 `adaptive_growth_v2`와 실행 게이트가 결정한다.
2. **정확한 주문**은 최신 데이터와 canonical plan, 자금 출처·결제·비용·세금,
   사용자 승인을 모두 통과할 때만 허용한다.
3. `legacy_v5`는 과거 비교일 뿐 현재 방향·ASK·주문 근거로 사용하지 않는다.
4. 현재 보유가 v2 밴드를 벗어난 것은 구조 전환 과제이며, 구전략 유지 사유가 아니다.
5. AI는 `v2 현재 판단 → 구조 과제 → 가능한 자금 경로 → 승인 전 금지사항` 순서로 답한다.
6. 권한 계약이 깨지면 구전략으로 조용히 복귀하지 않고 `BLOCKED_POLICY_AUTHORITY`로 닫는다.

### 0.3 지금 사용자에게 필요한 일

- Phase 99에서 전략·전술 상단에 AI 없는 M1·딥바이 계산을 연결했다. 현금 잔액 재입력
  없이 사용 여부만 고르며 가정은 실제 체결/탄약/주문 승인이 아니다. 버튼에서 최신
  자료와 공통 비용·계산기·패킷/차단기를 사용하고 입력 변경 시 이전 결과를 숨긴다.
  작은 낙폭(-0.5%/-1%)이 100배로 해석되던 단위 오류도 공통 엔진에서 수정했다.
  Phase 97~99는 로컬 변경이며 원격 배포와 실제 AI 답변 검증은 아직이다.
  상세: `docs/PHASE99_STRATEGY_CALCULATOR_UI.md`.

- Phase 98에서 투자 일지·리뷰의 `외부 자료 보관` 탭으로 원문 저장/보관함을 이전했다.
  AI 실행 없이 기존 DB에 저장하며 새 원문/요약은 각 10만자까지 잘리지 않고 보관한다.
  초과하면 저장하지 않는다. 보관함은 50건씩 페이지를 나누고 저장된 본문 전체를 표시한다.
  과거 잘린 부분/출처 완전성이 복구됐다는 뜻은 아니다. 운영 원본은 변경하지 않았다.
  상세: `docs/PHASE98_EXTERNAL_SOURCE_ARCHIVE_UI.md`.

- 2026-09-14 사용자 승인으로 Phase 96 커밋 `3c394de`까지 GitHub·Drive 미러를 갱신했고
  외부 `D:\chronos-advisor`의 설정·지침·안내문을 백업 후 배포했다. scope/14개 도구 읽기
  검사를 통과했다. 새 설정을 쓰려면 어드바이저 프로젝트의 MCP 연결을 재시작하고 새
  상담을 시작한다. 기존 앱 세션의 자동 재연결이나 실제 AI 답변 품질은 검증하지 않았다.
- Phase 97의 세금 자료 조회는 거래·현금 기록 화면으로 이전했다. AI 키 없이 연도를
  선택하고 버튼으로 조회하며 기존 원가 미확정·TLH 보류 계약을 유지한다. AI 메뉴는
  아직 제거하지 않았다. 상세: `docs/PHASE97_DEPLOYMENT_AND_TAX_UI.md`.

- Phase 96에서 운영 판단 생성 전후의 투자환경 원본·거래 revision을 고정하고 이후
  조회/계산에서 변경을 차단한다. 입력 변경 시 새 판단 세션으로 재조회한다. 원본 전후
  일치 검사이며 DB 전체 단일 시점·모든 계산 입력 동일성 인증은 아니다. 운영 원장·
  전략·주문 권한은 불변이다. 상세: `docs/PHASE96_ADVISOR_PROFILE_SOURCE_BINDING.md`.

- Phase 95에서 명시 가격 조회 버튼의 로컬 보관과 어드바이저 읽기를 연결했다.
  성과 화면의 `장기 성과 가격 불러오기·보관`을 누를 때만 가격을 확보/저장한다.
  실제 다운로드는 아직 미실행이며 미보관 차단만 실제 연결로 확인했다. 보유 기준점
  영향은 차단하고 성공도 투자자산 재생 참고로 제한한다. 계좌 전체 성과 인증이 아니다.
  본체 11개 메뉴·14개 도구 유지, 외부 설치본·GitHub·Drive 배포는 미실행이다.
  상세: `docs/PHASE95_ADVISOR_ADJUSTED_PRICE_SNAPSHOT.md`.

- 최신 원가 확인: TMF는 현재 남은 전체 취득원가로 이해했으나 현재 보유 수량이
  필요하다. CRWD도 전달한 원금의 총액/단가를 확인한 뒤 기록과 대사한다.
  확인 전 원장·수량·세금용 원가를 임의로 바꾸지 않는다.

- 위성 `CRWD`, `GOOGL`, `ISRG`, `NVDA`의 집중그룹·위험 노출은 2026-08-24
  운영 DB에서 모두 `CONFIRMED`다. 외부 기업평가 문서 연결은 선택 사항이며 현재
  거래·집중그룹 판정을 막지 않는다.
- WMT는 2026-09-10 사용자 승인으로 `종합·식료품 소매`와 옴니채널·소비 경기·
  공급망·환율 태그가 CONFIRMED다. 이미 저장된 주 산업군을 보존하고 누락 태그만
  추가했으며 정책 파생 갱신도 complete다. 실제 거래·원가·현금·보유수량은 그대로다.
- CASH 거래원장 USD가 실제 사용 가능 USD와 포트폴리오 USD 현금의 단일 권위다.
  과거 브로커 묶음은 감사 참조일 뿐 현재값이 아니다. 잔액을 직접 맞출 때는
  거래·현금 기록 화면의 `실제 사용 가능 USD` 한 값만 입력하며 차이는 원장 감사
  행으로 한 번 반영한다.
- v2 구조 전환안이 `NEEDS_FUNDING_SOURCE`이면 신규 적립, 승인된 짝매도,
  다음 적립까지 대기 중 하나를 사용자가 선택한다. 시스템은 자금을 임의로 만들거나
  자동 매도하지 않는다. 정확한 현재 수치는 최신 DecisionPacket을 확인한다.
- 사용자가 승인하기 전 자동 전환 매매는 하지 않는다. CTA는 코어 목표 5%·Hard
  Cap 8%·Hard Floor 0%이며, QQQM은 위성과 합친 성장 버킷으로 판단한다. M1 canonical
  안의 실제 체결 뒤 M2에서 구조를 확인한다.
- 주문 비용은 매매 7bp, 최소 USD 0, 환전 7.5bp로 사용자가 확정했고 2026-08-11
  운영 DB 저장을 재확인했다. 위험헌법은
  MDD 전술 사다리, 계좌 외 비상생활비, 유동적 적립, 은퇴 전 인출 없음,
  beta·총노출·나스닥 관찰 전용이며 같은 날 의미 모드로 저장됐다. 값이 바뀔 때만
  다시 저장하고 최신 DecisionPacket에서 적용 여부를 확인한다.
- v2 계산기는 현재 생산 방향을 계산하지만 자동 주문 권한은 OFF다. ASK가 표시하는
  방향·검토안은 plan ID/hash와 사용자 승인 전에는 실제 주문이 아니다.
- 주문형 ASK의 수량·비용·세금·사후비중·정렬은 로컬 계산이 완결 권위다. 기본
  질문은 Codex를 호출하지 않으며, 사용자가 심층 해설을 명시할 때만 단일 호출한다.
  실패해도 로컬 본문은 유지되고 동일 조건 자동 재시도는 하지 않는다.
- Phase 55에서 파킹 비중 0인 미사용 SGOV가 월 적립을 stale로 막던 오류를 제거했다.
  실제 배정 종목만 신선도를 검사하고, 차단 원인은 `stale_inputs`로 그대로 공개한다.
  adaptive 그림자·M1·딥바이에 저장 비용을 적용했으며 MDD·초기 탄약·선발대 체결·
  이평선 확인과 운용 전제를 canonical plan에 결속했다. 전략·밴드·권한은 그대로다.
- Phase 72에서 성공한 수량 계획에도 판단시각·마지막 완료 XNYS 세션·포트폴리오와
  실제 사용 가격의 관측일·경과세션·허용세션을 봉인한다. M1은 즉시 Hard Cap 축소
  검토의 첫 분할 재원을 CTA보다 먼저 선택하며, 명시 재원 비교는 같은 plan/hash의
  `bridge_alternatives`로만 수행한다. 자동 주문은 계속 OFF다.
- Phase 73에서 첫 네이티브 문맥이 150,000자 전송 한도에 가까우면 DecisionPacket과
  고정 세션은 보존하고 설명용 방법론·거래·일지만 `TRANSPORT_COMPACT`로 줄인다.
  극단적 크기도 `SESSION_BOOTSTRAP`의 session ID로 M1 계산을 계속하며 출력 한도를
  DB 장애로 잘못 안내하지 않는다. canonical plan 전문은 한 곳만 전송한다.
- Phase 74에서 거래·현금·보유 기준점 저장·수정·삭제 뒤 전체 원장을 즉시 재생해
  포트폴리오를 같은 사용자 작업 안에서 갱신한다. 직전 complete 가격과 체결가만
  사용하고 네트워크는 호출하지 않는다. 증거 부족이면 거래는 보존하고 반영 대기와
  다음 수집 복구를 명시한다. 수집 일부 저하는 원시 JSON 대신 한글 원천 목록으로
  표시하며 다음 성공 수집에서 자동 해제한다.
- Phase 75에서 활성 12개 화면의 입력→DB→포트폴리오→정책/M1→ASK 연결을 전수
  감사했다. 원본 commit 성공과 파생 갱신 성공을 분리하고, 파생 실패는 `partial` 또는
  `BLOCKED_POLICY_ACCOUNTING`으로 드러낸다. 배당·위성 분류·비용·위험헌법까지 실제
  소비처에 연결하며 이전 성공값으로 정상인 척하지 않는다.
- Phase 78에서 Layer 1 단독 1점을 Green의 단일 확인 관찰로 명시하고 거래 권한을
  부여하지 않았다. 딥바이 최초 분모를 검증된 CASH_EQUIV와 같은 canonical plan의
  승인 매도 순대금으로 고정하고, 사용 가능 원장 현금 중복과 이후 적립·배당의 분모 확대를
  막았다. 40/30/30은 같은 cycle/hash를 쓰며 스냅샷이 없으면
  `NEEDS_AMMO_SNAPSHOT`으로 수량을 차단한다. 추가 자금은 별도 승인
  `SUPPLEMENTAL_AMMO` 사건이다. v1·구 Yellow 탄약·팩터 순환은 보관 권한으로
  내렸고, 확인된 위성을 나스닥 정책 프록시에 포함했다. 수치 수용 기준은 `UNSET`으로
  남겨 M1은 유지하고 `FULLY_LIVE`만 차단한다.
- Phase 79에서 독립 투자 운용 헌장을 현재 v2 정책 투영·Hard Cap·현금·MAIN1 계약과
  다시 맞췄다. 정적 실질 위험노출의 전략 목표가 legacy 구성표를 읽던 누출을 제거해
  v2 Green 목표 현금 10%·나스닥 정책 프록시 69%를 사용하고 QQQM 팩터를 명시했다.
  배포 후 건강감사에서 adaptive 정책 행이 있을 때만 수집을 중단시키던 지역 import
  shadow도 제거하고 실제 공용 DB 수집으로 복구를 확인했다. 목표 비중·밴드·자동 주문
  권한은 바꾸지 않았다.
- Phase 80에서 2026-08-24 이관 참조 `$224.34`가 현재 브로커 잔고처럼 보이던 혼선을
  제거했다. 8월 25일 매도 자동현금과 8월 31일 CTA 배당까지 반영한 CASH 원장을
  사용 가능·포트폴리오 USD의 단일 권위로 통합하고, 활성 편집을 한 금액·한 화면으로
  줄였다. 자동 주문은 계속 OFF이며 실제 주문은 재원 선택·canonical plan·사용자
  승인을 그대로 요구한다.
- Phase 81에서 현금 커밋 뒤 삭제된 `as_of` 변수를 참조해 UI만 실패하던 경로를
  수정했다. CASH 원본 커밋과 같은 날짜 스냅샷 재가중을 분리하고 DB가 반환한 실제
  저장일을 공통 mutation 서비스가 사용한다. 날짜·revision 불일치나 파생 실패는
  원장을 보존한 채 전체 재발행 또는 `partial`로 표시한다. 자본 이중계상·시가평가 누락·고정 탄약
  위반과 현금 제거가 확인된 백테스트 연구실은 활성 메뉴에서 격리했다. 생산 딥바이
  40/30/30과 canonical plan, 전략·밴드·자동 주문 OFF는 변경하지 않았다.
- Phase 82에서 위성 주 집중그룹을 7개 분야의 27개 실제 산업과 재검토 임시값,
  총 28개 선택지로 확장하고 보조 위험 태그를 34개로 정리했다. 저장값과 추천값을
  분리하고 명시적인 추천 불러오기 뒤 최종 저장을 요구한다. `OTHER_REVIEW`는 4% 검사
  완료 증거가 아니며 전략·밴드·DB schema·자동 주문 권한은 바꾸지 않았다. Python
  294개 compile, 비-live 1,357 passed·17 deselected로 검증했다.
- Phase 56에서 같은 QLD 매도의 CTA·QQQM 목적지를 동일 동결 입력으로 동시에
  계산하고 하나의 comparison plan/hash로 봉인한다. 대안별 수량·비용·잔여현금·
  정렬과 로컬 차이만 비교하며 한쪽이 stale이면 전부 보류한다. 모든 주문형 MCP
  답변에는 `hash_verified=true`를 포함한 검증 전문을 표시한다.

- Phase 83에서 잘못된 현금의 정상 0원 처리, 기준점 동시 변경 뒤 이전 수량 발행,
  자연어 부정·미확인 오인, ASK M1 현금 선택 누락, 위성 두 폼의 예전 분류 재저장,
  AI 오류의 키 노출과 중복 수집의 거짓 실패를 수정했다. 원가 없는 TLH는 로컬
  세금 자료 확인으로 바꾸고 후보·절세액·수량은 보류한다. BUBBLE_Z 새 값에는
  출처를 원자 기록하되 입력 관측일 미확인은 `NULL/degraded`로 유지한다.
  상세 검증과 남은 범위는 `docs/PHASE83_AUDIT_ERROR_FIXES.md`를 따른다.

### 0.4 새 창 재개 카드

이 절만 먼저 읽으면 새 Codex 창에서 작업 위치와 권한을 잘못 잡지 않을 수 있다.

| 항목 | 현재 정본 |
|---|---|
| 개발 저장소 | `D:\chronos-fleet`의 Git 추적 `master` |
| 기능 작업 위치 | `D:\chronos-fleet\.worktrees\codex-*` 또는 별도 `codex/*` worktree |
| 네이티브 상담 프로젝트 | `D:\chronos-advisor` — 읽기 전용 Chronos MCP 전용 |
| 운영 DB | `G:\내 드라이브\chronos-fleet-db\chronos.db` |
| 상세 전략 | `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` |
| 다음 작업 | `docs/TODO_NEXT.md` |
| 현재 판단 권위 | `adaptive_growth_v2 / M1_POLICY_TRANSITION_LIVE / MANUAL_GATED` |
| 자동 주문 | OFF |

새 창의 첫 순서는 다음과 같다.

```bat
cd D:\chronos-fleet
venv\Scripts\python.exe -X utf8 handover_sync.py --check
git status
git branch --show-current
set CHRONOS_DB_PATH=G:\내 드라이브\chronos-fleet-db\chronos.db
venv\Scripts\python.exe -X utf8 health_check.py
```

PowerShell에서는 `set` 대신
`$env:CHRONOS_DB_PATH='G:\내 드라이브\chronos-fleet-db\chronos.db'`를 사용한다.
DB 자동 탐색이 실패해도 이 정확한 파일이 실제로 존재하면 경로를 명시해 다시 검사한다.
경로를 명시해도 파일이 없으면 Google Drive 연결 문제이므로 로컬 DB로 폴백하지 않는다.

2026-09-07 Phase 82 작업 시작 전 로컬 `master`·실제 `origin/master`·Drive 미러는
`46a5356`에서 일치했다. 이후 변경도 `handover_sync.py --check`로 다시 확인하며,
GitHub push 성공 전 Drive 미러를 먼저 덮어쓰거나 Drive 문서를 저장소로 역복사하지
않는다.

시장·보유·현금·실행 수치는 동적이다. §15의 값은 감사 재현용 스냅샷이며 실제 매매에는
현재 전황 또는 새 DecisionPacket과 canonical plan만 사용한다.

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

### 1.2 독립 방법론과 기계 임계표의 역할

인수인계서는 개발·DB·AI·운영을 잇고, 투자 방법론 정본은 투자 체계 자체를 한 파일로
검증할 수 있게 한다. 따라서 다음을 지킨다.

- 새 전략의 정책 비중·밴드는 버전 계약이므로 이 문서에도 명시한다.
- 현행 세부 격발 수치와 생산 효과도 독립 방법론에 명시한다. 자동 생성
  `docs/THRESHOLDS.md`는 코드와의 기계 대조·역사 탐지기 감사를 위한 보조 표다.
- 현재 시장·보유·현금 값에는 반드시 기준일을 붙인다.
- 과거 화면 수치나 완료 당시 테스트 수를 현재값처럼 재사용하지 않는다.

### 1.3 새 방법론 원천 봉인

`adaptive_growth_v2`의 승인된 정본은 다음 파일 하나다.

| 항목 | 봉인값 |
|---|---|
| 원천 | `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` |
| 정규화 UTF-8/LF SHA-256 | `B5279796F3C80AF489ACBD3AA0B1FB3321ABDB1D502172D09215237C2A00C51A` |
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
- 현금성 자산을 하나의 경제적 풀로 보고 CASH 원장 USD를 사용 가능·포트폴리오
  현금의 같은 값으로 쓴다. 실제 주문 사용 여부만 집행 계층에서 명시 선택한다.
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
- 위성만의 별도 총량 상한은 없으며 QQQM과 합산해 위 표의 상태별 통합 버킷
  Floor/Soft/Target/Cap을 사용한다.
- Red 신규 위성 매수 금지.
- 기업 평가는 별도 시스템이 담당한다. 크로노스는 주 집중그룹과 선택적 외부 평가
  참조만 보관하고 개별·테마·통합 버킷·현금·비용·사후비중을 통제한다.
- `CASH_EQUIV = SGOV + USD 현금 + 환산 KRW 현금`.
- CASH 원장 USD가 사용 가능 USD이자 포트폴리오 USD다. 주문 재원 선택 시 다시
  더하지 않는다.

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
없는 범위에서 복원 예산보다 먼저 현금 Soft Min을 확보한다. M1에서는 이 규칙이
현재 생산 방향이며, 정수 주문은 canonical 계산과 사용자 승인 뒤에만 연결한다.

---

## 4. 보관된 역사 비교 — `legacy_v5`

### 4.1 과거 목표 구성

| 자산 | 목표 | 평시 밴드 | 새 전략에서의 위치 |
|---|---:|---:|---|
| QLD | 20% | 15~40% | 가변 성장, Green 목표 29% |
| RSSB | 20% | 16~25% | 영구 코어 목표 10% |
| EDV | 10% | 7~14% | 영구 코어 목표 7% |
| RSSY | 10% | 7~14% | 영구 코어 목표 6% |
| KMLM | 10% | 7~14% | 영구 코어 목표 6% |
| CTA | 10% | 7~14% | 영구 코어 목표 5%, Hard Floor 0% |
| GDE | 10% | 7~14% | 영구 코어 목표 8% |
| AVUV | 10% | 7~14% | 영구 코어 목표 8% |

`PORTFOLIO_TICKERS`는 역사 replay와 일부 관측 호환을 위해 보존한다. 현재 목표·밴드의
SSOT는 `ADAPTIVE_GROWTH_POLICY`이며 이 표로 현재 매매 방향을 만들지 않는다.

### 4.2 보존 이유와 사용 제한

1. 절대 생존·위성 개별·집중그룹·통합 성장 버킷·비히클 무결성
2. 거시 셧다운과 모래시계
3. VIX·공포 제어
4. MDD 전시 교전과 Crisis Type
5. 평시 밴드 복원과 적립

이 우선순위와 아래 적립 규칙은 과거 성과 재현·회귀 비교에만 사용한다. 실제 행동은
v2 밴드와 현재 적용 가능한 전술, `strategy_controls`가 합성한다.

### 4.3 과거 적립과 리밸런싱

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

전술은 v2 레지스트리에서 `destination_enabled`와 적용 의미가 확인된 항목만 현재
판단에 쓴다. AVUV↔QUAL 팩터 순환 등 구전략 전용 항목은 화면에 보관 표시만 하고
생산 판단에는 적용하지 않는다.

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
- 필요 현금, 사용 가능 원장 현금, 부족액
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
v2의 상태별 적립·현금 우선순위가 현재 계산 권위다. 다만 정확한 수량은 최신
canonical plan과 사용자 승인 없이 만들지 않는다.

### 6.5 ASK의 답변 형식

1. **v2 현재 판단** — 상태·밴드·전술·데이터 게이트
2. **구조 전환 과제** — Hard Cap, 성장 버킷, 현금 목표와 우선순위
3. **실행 조건** — 필요·가용·부족액, 자금 경로, canonical plan과 사용자 승인

보관된 v5는 사용자가 역사 비교를 명시한 경우에만 별도 참고로 설명한다.

AI의 문장은 로컬 계산기의 실행 상태보다 상위 권한을 가질 수 없다.

---

## 7. 전환 단계와 승격 관문

### 7.1 단계

| 단계 | 목적 | 주문 |
|---|---|---|
| M0 | 데이터·보유·현금·회계 증거 수집, 그림자 정책 | 금지 |
| M1 정책 전환 실운용 | v2를 현재 판단 권위로 사용하고 구조 전환 | 자동 주문 금지, canonical 승인형 수동 주문만 |
| M2 | 승인·체결 뒤 구조조건 확인 | 실제 체결은 별도 승인 |
| FULLY_LIVE | 자동 집행까지 별도 승격 | 명시 권한 안에서 허용 |

자동 phase advance는 없다.

### 7.2 M0 회계 관문

- 포트폴리오 기준일 존재
- 보유 수량·평가액 대사
- 유효한 0 이상 CASH 거래원장 USD
- 사용 가능 USD와 포트폴리오 USD가 같은 원장 값
- 음수·NaN·환율 결측 없음
- ETF와 현금을 포함한 동일 총자산 분모

### 7.3 구조 관문

- CTA ≤ 목적지 Hard Cap 8%
- QQQM+위성 통합 버킷 ≥ 현재 상태의 전환 floor
- 영구 코어 hard floor·cap 준수
- QLD 실효 cap 준수
- QQQM+위성 통합 버킷 ≤ 현재 상태 Hard Cap
- 위성 개별 ≤ 2%, 확인된 동일 집중그룹 합계 ≤ 4%
- 위성 보유가 있으면 모든 주 집중그룹 분류가 확인됨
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

### 7.5 자동 주문 권한 전환 조건

adaptive는 M1에서 이미 생산 판단 권한을 가진다. 다음이 모두 참일 때만 자동 주문
권한을 추가로 얻는다.

- phase = `FULLY_LIVE`
- `structure_ready`
- `momentum_ready`
- `execution_ready`
- `fully_live`
- 스냅샷 mode = `adaptive_live`
- `orders_enabled = true`
- 정책 버전 일치

하나라도 거짓이면 v2 생산 판단은 유지하되 자동 주문을 잠근다. v2 정책 스냅샷 자체가
불일치하면 `legacy_v5`로 폴백하지 않고 `BLOCKED_POLICY_AUTHORITY`로 닫는다.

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
- 거래·현금·보유 기준점의 명시적 변경이 성공하면 직전 complete 가격과 실제 체결가로
  전체 원장을 즉시 재생해 권위 포트폴리오를 다시 발행한다. 재호출해도 단순 증감하지
  않아 중복 반영되지 않으며 이 경로는 네트워크를 사용하지 않는다.
- 새 보유 가격 등 필수 증거가 부족하거나 동시 거래 revision이 바뀌면 원 거래는
  보존하고 권위 스냅샷은 dirty/partial로 남긴다. 거래 저장 성공과 화면 반영 대기를
  분리해 표시하고 다음 정기 수집이 복구한다.

### 8.3 CASH 원장 단일 현금 권위

현금 입출금·환전·배당·매매는 거래·현금 기록에 사건으로 한 번 입력한다. 그 결과인
CASH 거래원장 USD를 실제 사용 가능 USD와 포트폴리오 USD 현금에 함께 사용한다.
과거 브로커 현금 묶음은 원장 보정의 감사 참조일 뿐 현재값이나 주문가능액 권위가
아니다.

실제 잔액과 원장이 다를 때는 거래·현금 기록 화면에서 `실제 사용 가능 USD` 한 값을
입력한다. 차이는 `RECONCILIATION` 또는 `RECONCILIATION_EXTERNAL` 감사 행으로
자동 기록되며 같은 차이를 다시 입출금으로 입력하지 않는다. 과거 참조의 불일치와
단순 시간 경과는 원장을 무효화하지 않는다. 음수·비수치 원장만 fail-closed 한다.

기존 원장 현금을 실제 주문에 쓰는 것은 자동이 아니다. `M1_TRANSITION`에서 재원을
명시 선택하고 최신 가격·보유·비용·세금·plan ID/hash와 사용자 승인을 모두 통과해야
한다. 상세 계약은 `docs/PHASE80_CASH_LEDGER_SINGLE_AUTHORITY.md`다.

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

`degraded` 상세는 화면 경계에서 안정 코드·한글 원천명·수집 단계 목록으로
구조화한다. 다음 예약 수집이 `ok`면 최신 실행 원장이 교체해 경고가 자동 해제된다.
한 번의 선택 원천 누락에는 같은 수동 수집을 반복 권고하지 않으며, 연속 누락이나
별도 제한·차단이 있을 때만 수동 복구를 검토한다.

### 10.3 schema migration

현재 공용 DB는 migration 7/7이다. Phase 78 적용 전 백업
`backups/chronos_20260827_224620.db`를 생성한 뒤 탄약 사이클·사건 테이블을 추가했다.

1. current schema 채택
2. 수집 lease
3. data lineage와 collection run/stage
4. adaptive 정책 스냅샷과 migration 상태
5. 위성 자산 집중그룹·위험 노출 메타데이터와 변경 이력
6. adaptive 생산 전환 mode와 보관 정책 권한 분리
7. v2 딥바이 고정 탄약 cycle/hash와 보충·tranche 사건 계보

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
| 전략 전환·위성 분류 | `strategy_policy_snapshot`, `strategy_migration_state`, `satellite_asset_metadata`, `satellite_asset_metadata_history` |
| 딥바이 탄약 계보 | `deep_buy_ammo_cycle`, `deep_buy_ammo_event` |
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
- 현금·거래 의미: CASH 원장 단일 권위, 잔액 조정, 배당·수수료·환율, TWR·세금 소비처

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
10. 성과·벤치마크
11. 시스템 상태·복구

백테스트 연구실은 Phase 81에서 회계·시가평가 위반과 체결 불변조건 미검증이 확인돼
`APP_NAVIGATION`에서 격리했다. `/backtest` 직접 주소도 활성 화면을 열지 않는다.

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
Claude 정밀 모델은 공식 API ID `claude-opus-5`다. 크로노스 어드바이저의 프로젝트
기본값은 `gpt-5.6-sol`·추론 `high`이고, 사용자가 클라이언트에서 다른 모델을 직접
고르면 실제 선택값이 우선하므로 답변 표시값을 확인한다. OpenAI, Anthropic, Gemini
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

앱의 AI 상담은 검증된 `ProviderDecisionBrief v1`, 최신 방법론 다이제스트와 최근
대화 최대 4개만 선택 전송한다. 전체 DecisionPacket은 로컬 정본으로 남기고 주문·적립·
다중 매매는 로컬 계산으로 완결한다. 사용자가 `Codex 심층 해설`을 켠 경우에만 한 번
호출하며 TIMEOUT·형식 변화·금지 활동을 같은 조건으로 자동 재시도하지 않는다. 최근
실패는 같은 응답 계약에 대해 30분 회로 차단으로 표시하고 CLI 로그인 READY와 실제
응답 성공을 구분한다. 유료 API로 자동 전환하지 않는다.

네이티브 `D:\chronos-advisor` 프로젝트는 질문마다
`chronos_get_advisor_context`를 먼저 호출해 DecisionPacket·ContextEnvelope와 동결
`decision_session_id`를 만든다. 기본 일지 프로필은 주간3·월간2·분기1을 선택하되
최신 각 1개를 먼저 보존한다. 예산이 좁으면 `REDUCED`·`TRUNCATED`·
`METADATA_ONLY`로 낮추고 계산은 계속한다. 사용자가 “일지가 길어도 계산 계속”을
반복할 필요가 없다. 전송 한도에 가까우면 `TRANSPORT_COMPACT`, 극단적 크기면
`SESSION_BOOTSTRAP`으로 같은 세션을 먼저 보존한다.

`AdvisorResponse v3`에서 AI는 정성 설명·packet ID·근거 식별자·불확실성만 반환한다.
수량·비용·비중·세금 등 결정론 수치는 로컬 렌더러만 출력하며 AI가 숫자 주문 주장을
재서술하거나 packet ID가 다르면 응답을 폐기한다.

외부 웹 자료는 시스템 정본과 분리해 출처를 달고, 룰을 자동 덮어쓰지 않는다.

### 12.3 크로노스 어드바이저의 읽기 전용 도구 14개

1. `chronos_get_advisor_context`
2. `chronos_get_current_status`
3. `chronos_get_strategy_authority`
4. `chronos_get_decision_packet`
5. `chronos_get_tactics`
6. `chronos_plan_order`
7. `chronos_plan_contribution`
8. `chronos_plan_paired_rebalance`
9. `chronos_plan_m1_transition`
10. `chronos_plan_deep_buy_scenario`
11. `chronos_explain_evidence`
12. `chronos_query_records` — Drive 시장/기업 분석·거래·저장 메모·기간 회고 목록
13. `chronos_read_record` — 같은 세션/선택 ID의 SHA 고정 원문 부분 조회
14. `chronos_get_investor_profile` — 저장 비용·위험헌법·메모와 확정/기본/미입력 구분

Phase 89~90에서 12~14번과 배포 설정 정본을 추가했다. 외부 설치본은 별도 배포 전까지
기존 11개이며 본체 AI 메뉴도 유지한다. 로컬 연구 미러는 클라우드 최신성 증명이
아니다. 기업의 명시 JSON 참조·기초 hash·예측 ID는 제한 검증하지만 전체 묶음은 PARTIAL이다.
WMT 기초 hash는 현재 원본과 다르며 생산 해시 형식 미확인, CRWD 기초 hash는 미제공이다.
프로필은 최초 조회 때 별도 고정하며 거래 revision만 패킷과 대조한다. 지정 폴더 밖 개인
자료·장기 계좌 성과·실응답 동등성 QA가 남아 있다. 상세는
`docs/PHASE89_ADVISOR_SEPARATION_FOUNDATION.md`,
`docs/PHASE90_ADVISOR_HISTORY_AND_LINEAGE.md`를 따른다.

Phase 91은 새 기업 분석용 독립 Python 생성 보조 도구와 읽기 카탈로그의 명시 연결 검사를
추가한다. 파일 bytes SHA·정확한 파일명·크기·티커·기준일을 함께 확인하고, 과거 동결 파일을
재봉인하지 않는다. 기존 WMT/CRWD 자료는 경고와 함께 참고 가능하게 보존했다. Drive에서
조회 가능한 WMT 이전 버전이 없어 불일치의 정확한 원인은 여전히 미확인이다. 사용자는 실제
기업 분석 ChatGPT 프로젝트에 실행 파일과 보조 지침을 추가했다고 확인했다. 9/12 GOOGL의
새 ZIP 연결과 Drive 로컬 미러 7파일 bytes 일치도 확인했다. 전체 의미 QA는 별개이며
사용자 요청으로 개별 분석 보완을 멈추고 분리 구현을 재개했다.
Phase 91 전체 compile 319개·비-live 1,666 passed / 17 deselected, 실제 읽기 도구 14개를
검증했다. hash 일치는 최종 파일 연결만 입증하며 전체 의미 QA/주문 권한이 아니다. 상세와
설정 안내는 `docs/PHASE91_RESEARCH_EXPORT_INTEGRITY.md`를 따른다.

Phase 92는 기존 목록/원문 도구에 METHODOLOGY를 추가해 운용 헌장·다이제스트·임계값·
코어 교체 지침의 절을 읽는다. 원문 줄·파일 SHA·묶음 SHA·선택 세션을 보존하고 어느
문서라도 변경되면 새 세션을 요구한다. 패킷 생성 시점과 문서 묶음의 동일성은 미인증이며
현재 상태·현금·수량을 원문으로 대체하지 않는다. MCP는 14개, 본체 메뉴는 11개 유지.
상세: `docs/PHASE92_ADVISOR_METHODOLOGY_RECORDS.md`.

Phase 93은 EXTERNAL_ANALYSIS로 저장 원문·과거 AI 요약·당시 충돌 판단을 구분한다.
저장일을 원출처 발표일로 승격하지 않으며 기존 저장 2,000자 제한의 절단 가능성을 표시한다.
실제 보관함은 0건으로 연결 실패와 구분했다. 개인 Drive 리뷰는 MARKET_ANALYSIS의
일/주/월/분기 조회를 재사용하고 방송을 전 기간에서 분리했다. 루트 직속 분기 리뷰와
Q분기명도 지원한다. 선택 기간과 미선택 건수, 본문 부분 조회를 함께 설명한다.
별도 DB/폴더 재편 없이 원본을 보존했으며 MCP 14개·본체 메뉴 11개 유지, 외부 설치·
원격 배포·AI 실응답 검증은 미실행이다. 상세:
`docs/PHASE93_ADVISOR_EXTERNAL_AND_REVIEWS.md`.

Phase 94는 기존 14개 도구에 ANNUAL_TAX/SNAPSHOT_PERFORMANCE/MARKET_HISTORY/
ACTION_HISTORY 조회 종류를 추가한다. 세금은 모든 거래·기준점을 같은 읽기 transaction에서
기존 엔진에 넣는 연간 양도손익 내부 추정이며 확정 세액/신고서가 아니다. 성과는 저장
스냅샷 가중 수익률이며 장기 계좌 TWR이 아니다. 기간·입력/결과 SHA·원가 불확실성을
보존하고 과거 행동 실행 플래그를 체결 증거로 쓰지 않는다. 장기 조정가격 다운로드,
운영 DB 쓰기·원가 보정·외부 설치/원격 배포는 실행하지 않았다. 상세:
`docs/PHASE94_ADVISOR_ACCOUNTING_AND_HISTORY.md`.

임의 SQL·파일 경로·수집·migration·DB 쓰기·실주문 도구는 없다. M1 질문은 9번,
짝매도 대안 비교는 8번의 단일 comparison plan, 딥바이는 10번만 수량 권위로 쓴다.
모든 수량 답변은 같은 session의 `plan_id/hash`와 `hash_verified=true`가 있어야 한다.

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

새 터미널·격리 환경에서 Drive 자동 탐색이 되지 않으면 먼저 다음처럼 정식 DB를
명시한다. 이 경로 없이 나온 “DB 없음” 결과를 운영 DB 장애로 확정하지 않는다.

```powershell
$env:CHRONOS_DB_PATH='G:\내 드라이브\chronos-fleet-db\chronos.db'
venv\Scripts\python.exe -X utf8 health_check.py
```

수집 일부 저하의 원천 목록이 보이더라도 최신 예약 수집이 정상으로 끝났다면 경고는
자동으로 사라진다. 같은 원천이 반복 누락되지 않는 한 사용자가 앱을 켤 때마다
재수집할 필요는 없다.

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

현재 Phase 81 런타임 안전 감사 기준 Python **294개 compile**과 비-live 회귀
**1,350 passed / 17 deselected** 및 `git diff --check`를 통과했다. 통합 방법론의
해시·정책 상수·자동 임계표·인수인계 연결도 회귀검사로 봉인했다. 과거 Phase별
수치는 아래 이력 재현용이며 현재 검증 기준선으로 사용하지 않는다.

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

## 15. 2026-09-01 실제 검증 스냅샷

> 이 절은 영구 방법론이나 주문서가 아니라 2026-09-01 공용 DB의 읽기
> 전용 재현값이다. 다음 수집·거래·현금 사건 뒤에는 최신 패킷으로 다시 계산한다.

### 15.1 시장·권한

| 항목 | 값 |
|---|---|
| 시장 상태 | Green |
| 경제 4분면 | Q1 — 인플레 호황(Reflation) |
| VIX | 14.92 |
| Layer 0 / Layer 1 | 1 / 4 · 0 / 4, 단일 확인 관찰 미발동 |
| Crisis Type | 평시 |
| 활성 전술 | 없음 |
| 생산 판단 | `adaptive_growth_v2`, `PRODUCTION_TRANSITION` |
| 전환 단계 | `M1_POLICY_TRANSITION_LIVE` |
| 실행 방식 | `MANUAL_GATED`, 자동 주문 OFF |
| 실행 데이터 게이트 | `READY` |

### 15.2 권위 포트폴리오와 v2 밴드

총자산은 **$62,999.27**, 기준일은 2026-09-01이다.

| 자산·버킷 | 현재 | v2 목표 | 상태 |
|---|---:|---:|---|
| RSSB | 13.40% | 10% | Soft Max 초과, 신규매수 중지·자연 희석 |
| EDV | 6.78% | 7% | 정상 밴드 |
| GDE | 8.31% | 8% | 정상 밴드 |
| AVUV | 8.73% | 8% | 정상 밴드 |
| KMLM | 8.26% | 6% | Soft Max 초과, 신규매수 중지·자연 희석 |
| CTA | 8.39% | 5% | Hard Cap 8% 초과, 감축 검토 |
| RSSY | 11.02% | 6% | Hard Cap 9% 초과, 감축 검토 |
| QLD | 27.22% | 29% | Green 정상 밴드 |
| QQQM+위성 | 4.81% | 11% | Hard Floor 5% 미달, 전환 floor 8% 복원 과제 |
| CASH_EQUIV | 3.08% · $1,940.41 | 10% | Soft Min 8% 미달, 복원 과제 |

위성 4.81%는 ISRG 1.79%, GOOGL 1.21%, CRWD 1.10%, NVDA 0.70%이며 모두 개별
2% 이내다. 집중그룹 증거는 `AVAILABLE`, 미분류 0, 동일 집중그룹 4% 위반 0이다.
QQQM은 0%이므로 통합 버킷 전부가 현재 위성이다.

일별 스냅샷·대시보드·거래·ASK·AI는 현재 v2 정책 투영을 공통 사용한다. DB에 남은
v5 목표·드리프트를 현재 값처럼 재사용하지 않으며, 위성에는 존재하지 않는 0% 목표를
만들지 않는다.

정적 실질 위험노출의 전략 목표도 v2 Green을 사용한다. 목표 CASH_EQUIV는 10%,
나스닥 정책 프록시는 `2×QLD 29 + QQQM·위성 11 = 69%`다. 이는 현재 보유 beta의
실증 추정치가 아니라 정책 목표 비교선이다.

### 15.3 현금·전환 판단

2026-09-01 감사에서 CASH 원장은 `$1,940.4113807`로 확인됐다. 이는 2026-08-24
기준 `$224.34`에 2026-08-25 RSSB·RSSY 매도 자동현금 `$930.0475107`과
`$765.3638700`, 2026-08-31 CTA 배당 `$20.66`이 더해진 값이다. 과거
`$224.34`는 `MIGRATED_REFERENCE`였고 현재 브로커 잔고가 아니었다.

Phase 80 이후 이 CASH 원장 USD가 실제 사용 가능 USD와 포트폴리오 USD 현금의
단일 권위이며 정상 판정은 `LEDGER_AUTHORITY`다. 과거 브로커 참조 차이와 5영업일
경과는 현재 현금을 차단하지 않는다.
실제 주문에는 이 재원의 명시 선택, 최신 canonical plan과 사용자 승인이 계속 필요하다.

현재 구조 우선순위는 다음과 같다.

1. CTA와 RSSY의 Hard Cap 초과를 Soft Max 방향으로 감축 검토.
2. QQQM+위성 통합 버킷을 Green 전환 floor 8% 이상으로 복원 검토.
3. CASH_EQUIV를 Green Soft Min 8%, 장기 목표 10% 방향으로 복원.
4. RSSB·KMLM Soft Max 초과는 신규매수 중지·자연 희석 관찰.

현재 `STRUCTURE_GAP_DRAFT`는 QQQM $2,011.75 복원, CTA $876.54와 RSSY
$2,220.63 감축, 현금 $4,359.49 복원을 검토한다. 비용 전 필요액 $6,371.24와 검토
매도대금 $3,097.17의 차이는 $3,274.07이며 아직 비용을 포함하지 않은 방향성 초안이다.
실제 수량·수수료·세금·사후현금은 최신
`M1_TRANSITION` plan에서 자금 출처와 사용 가능 원장 현금 사용 여부를 선택해 다시 계산한다.

### 15.4 시스템·어드바이저 건강

- 2026-09-07 19:27 KST 후속 읽기 전용 health는 **OK 106 / WARN 5 / FAIL 0**다.
  15:03 자동 수집은 런타임·전체 단계 `ok`, 누락 0·fallback 0이며 새 FRED 키로 전
  시리즈 관측도 정상이다. Bull-Bear Spread 18일 경과, RSSB·KMLM 장기 상관,
  월간 비히클 캐시 부재와 구조 준비 미충족만 경고로 남는다.
- 아래 건강 상태는 2026-09-01 15:00 예약 수집과 16:25 수동 재수집의 후속 연결 감사 결과다.
- DB `PRAGMA quick_check`: ok, schema migration **7/7**, 지정 기록자 일치, lease 없음.
- Windows 예약 작업 `ChronosFleet_Collect`의 마지막 실행은 2026-09-01 15:00:01 KST,
  종료코드 0이며 15:06:09 완료됐다. Operational 로그는 시작·동작·완료 사건과 반환코드
  0을 기록했고 누락 실행은 0이다.
- 최신 수동 수집 런타임과 DB run `324d5a35`는 모두 `ok`, 누락 0, fallback 0,
  전체 단계 정상으로 끝났다. 새 `FRED_API_KEY`로 전 FRED 원천도 실제 수집됐다.
- FAIL 0. 전체 health는 **OK 107 / WARN 4 / FAIL 0**.
- WARN은 RSSB·KMLM 장기 상관 관찰, 이번 달 비히클 캐시 미갱신, 구조 준비 미충족이다.
  WARN만으로 자동 매도하거나 전략을 바꾸지 않는다.
- 채권 방어 연구 입력 정상: 명목 beta 90일 +0.279, 완료분기 3년 +0.104.
- MCP stdio live: `chronos-readonly` v1.11.0, 읽기 전용 도구 11개, 2026-08-28
  packet `dp_5ecba51ec7f38786`와 동결 session `ds_06ec2993bdef450d642cbc22` 결속
  정상, 생산 `adaptive_growth_v2`, 단계 `M1_POLICY_TRANSITION_LIVE`, 데이터 품질 `ok`,
  `actions_usable=true`다. 같은 세션의 전략 권위 후속 조회도 정상이다.
- live 점검의 execution 일지는 예산에 따라 최신 주·월·분기 각 1개가
  `TRUNCATED`였지만 DecisionPacket·동결 세션·계산 권위는 유지됐다. 이는 정상 축약이며
  계산 정책은 `CONTINUE_WITH_DECISION_PACKET`이다. 사용자가 계산 계속 문구를 붙일
  필요가 없다.
- 앱 provider 누적 평가 파일은 2026-08-11의 TIMEOUT 거부 5건·구조화 graded 0건이다.
  현재 native MCP live 실패는 아니지만 provider 승격·품질 통계 근거로도 쓰지 않는다.

---

## 16. 남은 작업과 결정

### 16.1 우선순위

1. WMT 분류는 9월 10일 저장·정책 반영 완료. 실제 어드바이저 재검증에서 찾은 근거
   경로 오류와 차단 원인 진단을 후속 개선 대상으로 둠. CRWD 원화 기준점과 TMF
   과거 매수 부족분은 증권사 확인 전 원가·세금 완료로 승격하지 않음
2. 최신 M1 구조 갭을 보고 RSSY 우선 축소 검토, 성장 버킷·현금 복원, 자금 출처와
   사용자 승인 여부 결정
3. 스마트 적립 v2의 252영업일·12가상월 증거 축적
4. 그림자 90관측·룰별 5에피소드 축적
5. 월말 구조 준비 2회 연속과 최종 승격 검토

### 16.2 사용자 위험헌법 의미 확정·저장 완료

사용자가 다음 의미를 확정했다.

- MDD는 고정 손절 상한이 아니라 -10/-15/-20/-30 전술 사다리
- 비상생활비는 이 투자계좌 밖에 별도 보유
- 연간 적립은 유동적, 은퇴 전 인출 계획 없음
- 주식 beta·총노출·나스닥 환산노출은 임의 상한 없이 관찰 전용

2026-08-11 이를 숫자 0이나 임의 상한이 아니라 `TACTICAL_LADDER`,
`EXTERNAL_RESERVE`, `FLEXIBLE`, `NONE_PLANNED`, `OBSERVATION_ONLY` 의미 모드로
운영 DB에 저장했고 비용 설정과 함께 패킷 적용을 확인했다. 저장은
`READY_FOR_COMMANDER_REVIEW`를 뜻할 뿐 주문·M1 승격·M2 확인을 자동 실행하지
않는다. 값이나 의미가 바뀔 때만 다시 저장한다. 세부 계약은
`docs/PHASE48_USER_CONSTRAINTS_M1_REVIEW.md`와
`docs/PHASE49_ADAPTIVE_SHADOW_EXECUTION_ENGINE.md`를 함께 따른다.

### 16.3 선택 정비

- 실질 GDP 나우캐스트는 현재 cadence health가 정상이다. 활성 소비처와 장기 원천
  적합성 검토는 선택 정비로 남기되 현재 오류나 수동 재수집 사유로 표시하지 않음
- `logs/quarantine/check_move.py`는 Phase 86에서 이미 없음을 확인. 남은 계약 백업·비활성 스크립트는 보존
- Claude/Gemini 웹검색 실제 호출 각 1회와 출처 각주 확인
- 증권사 대조 전 세금 FIFO 레거시 예외를 생산 판단에 사용하지 않기
- 새 Python 3.14 앱을 충분히 관찰한 뒤 `venv-py313-broken-20260809` 복구본 정리
- 최근 전체 pytest는 정상 종료. 과거의 100% 출력 후 종료 지연은 재발 시에만 진단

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

전략 권한은 공급자가 아니라 정책·전환 관문이 결정한다. `adaptive_growth_v2`는 이미
`M1_POLICY_TRANSITION_LIVE`의 생산 판단 권한을 가진다. `FULLY_LIVE`는 이 판단 권한을
새로 주는 단계가 아니라, 구조·모멘텀·집행·사용자 승인 뒤 자동 주문 권한을 별도로
여는 단계다. 어느 단계에서도 설명 AI에 DB 쓰기·정책 변경·주문 실행 권한을 주지
않는다. 즉 v2는 이미 M1 생산 판단이고, FULLY_LIVE는 자동 주문 승격이다.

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
- Phase 88부터 실제 브리프/봉투에 존재하는 근거 경로와 설명/불확실성의 일부 명시
  상태 모순도 검사한다. `PASS_IDENTITY_ONLY`는 전체 내용의 참/거짓을 보증하지 않으며
  `semantic_accuracy_verified=false`와 제한된 검사 범위를 함께 표시한다.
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
| 입력은 저장됐지만 파생 화면이 예전 상태 | 공통 mutation sync와 즉시 원장 재생, 원본/파생 성공 분리 | `partial` 또는 `BLOCKED_POLICY_ACCOUNTING`이면 이전 수량 재사용 금지 |
| 긴 첫 문맥을 DB 장애로 오해 | `TRANSPORT_COMPACT`·`SESSION_BOOTSTRAP`·`CHRONOS_OUTPUT_LIMIT` 분리 | 같은 session ID로 목적별 계산을 계속하고 질문 반복 금지 |
| 격리 터미널에서 Drive DB 자동 탐색 실패 | 정확한 `CHRONOS_DB_PATH` 명시 후 재검사 | 명시 경로도 없으면 로컬 폴백 없이 Drive 연결 복구 |
| 검증되지 않은 백테스트가 거짓 수익·전략 비교 표시 | 활성 메뉴 격리, 잘못된 딥바이 계산 제거, 행동 회귀 | 자본 보존·현금·no-lookahead·cycle 검증 전 재등록 금지 |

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
  QQQM+위성11, 현금10과 상태별 50% 가변부, 위성 개별·테마 상한과 1:1 대체,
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
- Phase 62: 위성 5%와 상태별 6/4/2/2 총량 상한을 폐기하고 개별 2%·동일
  집중그룹 4%만 독립 Hard Cap으로 유지. QQQM+모든 위성이 상태별 성장 버킷을
  완전히 공유한다. 위성 메타데이터·변경 이력과 수수료 반영 현금 leg를 추가하고
  기업 평가는 별도 시스템에 유지. 생산 `legacy_v5`·후보 주문 OFF는 변경하지 않음
- Phase 63: 거래 입력을 포트폴리오 매매→위성 매매→현금 입출금으로 재배치하고,
  위성 주 집중그룹·위험 노출을 표준 코드/한글 선택 UI로 통일. 기존 비표준 값은
  보존하며 포트폴리오에서 그룹 합계·4% 잔여·개별 2%·미분류를 함께 표시.
  분류 추천은 사용자 확인용이며 전략·밴드·주문·DB 권한 변화 없음
- Phase 64: 전 앱의 자유문 입력을 감사해 메모·일지·질문·검색·티커·외부 문서 ID만
  필요한 자유문으로 유지. 위성 외부 평가 기준일과 거래 수정일은 날짜 위젯·ISO
  저장으로 표준화하고 분류·유형·상태·그룹·태그·날짜의 자유문 재유입은 AST 검사로
  차단. 도메인 taxonomy 단일 정본·한글 라벨·추천 비자동확정·기존값 보존을 개발
  계약으로 확립. 전략·밴드·주문·DB schema 권한 변화 없음
- Phase 65: AI 상담·AI 정밀 분석·투자일지 회고의 고정 구버전 프롬프트를 제거하고
  공통 권한 계약과 DecisionPacket/DecisionBrief에 연결. 딥바이 정밀 분석은 로컬
  canonical 계산만 설명하도록 제한하고, 생산 `legacy_v5`와 목적지
  `adaptive_growth_v2`의 화면·임계표 범위를 명시. 인수인계의 방법론 SHA·GDE/AVUV
  목적지 8%·위험헌법 완료 상태를 현재 정본과 동기화. 전략·밴드·주문·DB 권한 변화 없음
- Phase 66: 정책명·전환 단계·생산/목적지 종목·위성 제외 집합·AI 모델·성과
  벤치마크·백테스트 기준의 화면별 복제값을 정본 레지스트리 파생으로 교체하고,
  종목·단계·벤치마크·밴드 변이 회귀를 추가. 구 대시보드의 위기 알파 종목 불일치와
  SGOV 고정가격도 제거. 전략·밴드·주문·DB schema·권한 변화 없음
- Phase 67: 현금 사건 원장과 브로커 잔고 감사를 분리하고 주간 반복 입력을 제거.
  이관 참조값은 주문가능액 증명으로 승격하지 않으며, M0 구조 갭 초안은 기존
  결제현금을 자동 소비하지 않는다. 실제 재원·정수 수량은 canonical M1 계산기에서
  사용자가 선택. 전략·밴드·주문 권한 변화 없음
- Phase 68: 전 시스템 권한·데이터·계산·UI·AI·DB를 재감사하고 순환 전환 구조를
  제거. `adaptive_growth_v2`를 `M1_POLICY_TRANSITION_LIVE`의 유일한 생산 판단으로
  전환하고 `legacy_v5`는 역사 replay·회귀 감사로 보관. 현재 보유구조 미정렬과
  FULLY_LIVE 증거 부족을 숨기지 않으며 자동 주문은 계속 OFF. v2 canonical 계산,
  자금 출처·결제·비용·세금·사용자 승인을 실제 주문의 별도 관문으로 유지. 후속
  전환 감사에서 CTA만 축소하던 구조 초안을 제거하고 정책 사전의 모든 영구 코어
  Hard Cap을 동적으로 순회해 RSSB·CTA·RSSY 같은 동시 초과를 함께 표시하도록 보강
- Phase 69: 실사용 긴 질문에서 최신 주·월·분기 일지 원문 예약이 컨텍스트 예산을
  넘으면 첫 호출 전체가 실패하던 문제를 수정. 보조 일지는 `TRUNCATED` 또는
  `METADATA_ONLY`로 낮추되 DecisionPacket·고정 세션·canonical plan을 보존한다.
  `BLOCKED_CASH`에는 이관 참조값의 증거 상태와 한 번 재확인/결제현금 제외 재계산
  경로를 구조화하고, 수량이 차단돼도 모든 Hard Cap 구조 위반·즉시 검토·자연 희석
  관찰을 계속 제공. 전략·밴드·DB·자동 주문 권한 변화 없음
- Phase 70: 실사용 답변을 재감사해 M1 통합 성장 버킷이 운영 DB의 확정 위성
  집중그룹을 전달받지 못하던 배선을 수정. M1·짝매도·적립·Hard Cap·운용 콘솔이
  동일 정본 분류를 소비하고 증거 상태·미분류·그룹 비중을 canonical 필드로 제공한다.
  일지 상태는 호출별 결과 패킷·프로필·예산과 함께 `journal_delivery`로 표시하며,
  축약 시 계산 계속은 사용자 반복 문구가 아닌 기본 계약이다. 전략·밴드·DB·자동
  주문 권한 변화 없음
- Phase 71: KST 판단 날짜를 XNYS 세션 경과의 끝점으로 사용해 미국 장중에도 금요일
  종가를 2세션 지연으로 오판하던 false stale을 수정했다. timezone 있는 판단 시각은
  뉴욕 현지 폐장 완료 세션으로 변환하고, 포트폴리오 KST 스냅샷은 미래 세션으로
  세지 않는다. 선택 일지 일부가 예산 제외되면 `REDUCED`로 표시하되 계산은 계속하며,
  가격 stale 차단 중에도 Hard Cap 우선순위와 현재 통합 성장 버킷 같은 가격 독립 M1
  구조 근거를 보존한다. 전략·밴드·DB·자동 주문 권한 변화 없음
- Phase 72: 어드바이저 스트레스 대화 18턴을 감사해 성공 계획에서 신선도 근거가
  사라지던 결함과, RSSY 즉시 축소 우선이라고 설명하면서 수량은 CTA로 고정하던
  불일치를 수정했다. 모든 성공 수량 plan에 완료 세션·관측일·경과/허용 세션을
  보존하고, M1 기본 재원을 즉시 Hard Cap 우선순위에서 동적으로 선택한다. 사용자가
  재원 비교를 요청하면 기존 11개 도구를 유지한 채 같은 M1 plan의
  `bridge_source_tickers/bridge_alternatives`로 비교한다. 전략 목표·밴드·DB·자동
  주문 권한 변화 없음
- Phase 73: 실사용 M1 비교 첫 호출이 150K 전송 한도를 넘어 고정 세션까지 잃던
  문제를 수정했다. packet 크기에 따라 설명 근거만 compact하고, 극단적 경우에도
  session bootstrap을 반환해 같은 동결 입력의 canonical 계산을 계속한다. 출력 한도는
  `CHRONOS_OUTPUT_LIMIT`으로 DB 장애와 분리하고 plan 전문 중복 전송을 제거했다.
  전략·밴드·DB·자동 주문 권한 변화 없음
- Phase 74: 2026-08-25 매도는 거래원장에 11:34 KST 저장됐지만 11:52 KST 정기
  수집까지 포트폴리오 화면 반영이 늦던 구조를 수정했다. 거래·현금·기준점 변경 뒤
  전체 원장을 네트워크 없이 즉시 재생하고, 중복 반영·동시 revision·가격 증거 부족을
  fail-closed로 처리한다. 같은 날 일시 FRED 5개 누락을 원시 JSON으로 노출하던 건강
  화면은 한글 원천 목록·영향·다음 예약 수집 자동 해제 경로로 바꿨다. 최신 11:52
  수집은 `ok`, missing 0, fallback 0이며 RSSB 272주·RSSY 269주가 권위 포트폴리오에
  반영됐다. 전략·밴드·DB schema·자동 주문 권한 변화 없음
- Phase 75: 활성 12개 화면의 입력→DB→포트폴리오→정책/M1→ASK 연결을 전수
  감사했다. 거래·위성·현금·배당·기준점·브로커 대사는 공통 동기화 계층을 사용하고,
  위성 분류와 비용·위험헌법도 정책 전환안을 즉시 갱신한다. 수동 지표·전술 로그·
  외부 지성 저장은 실제 commit 성공일 때만 성공을 표시한다. 회계→정책 오버레이가
  실패하면 `BLOCKED_POLICY_ACCOUNTING`을 화면과 DecisionPacket에 우선 적용하며,
  ASK 보조 문맥 누락도 더는 숨기지 않는다. 내비게이션은 `APP_NAVIGATION` 단일
  정본에서 파생하고 구 대시보드·비교 화면은 활성 경로에서 제외했다. 상세는
  `docs/PHASE75_SYSTEM_CONNECTION_AUDIT.md`. 전략·밴드·DB schema·자동 주문 권한 변화 없음
- Phase 76: 인수인계 전체 본문을 코드·공용 DB·Phase 31~75 정본과 재대조했다.
  오래된 Phase 67 검증선·migration 4/4·8월 2일 스냅샷·과거 AI 권한 문장을 제거하고,
  새 창 재개 카드·당시 6/6 DB·v2 포트폴리오·현금 증거·MCP 11개·Phase 75 연결 계약을
  본문에 흡수했다. 상세는 `docs/PHASE76_HANDOVER_COMPLETENESS_AUDIT.md`
- Phase 77: 기존 방법론 정본을 869줄 독립 투자 운용 헌장으로 확장했다. 계좌 전제,
  목적·반증조건, 50/40/10 구조와 모든 밴드, Layer 0·1·2, 경제 4분면 입력,
  17개 전술의 v2 생산 효과, MDD 상태기계, 현금·세금·AI·canonical plan 계약,
  현재 증거 등급, 과최적화·모델 위험, 상황별 플레이북과 검증 질문을 한 파일에
  통합했다. 구형 탐지기의 15/20% 목표가 v2 Hard Cap을 우회하지 못하도록 원시
  신호와 생산 행동의 권한 경계를 명시했다. 전략 수치·DB schema·자동 주문 권한은
  변경하지 않았다.
- Phase 78: Green 단일 확인 관찰, 고정 딥바이 탄약 cycle/hash와 별도 보충 사건,
  v1·구전술 보관 권한, 확인된 위성의 나스닥 정책 프록시, 수치 수용 기준 `UNSET`의
  FULLY_LIVE 차단을 구현했다. schema v7에 탄약 사이클·사건 테이블을 추가했으며
  M1 생산 판단과 자동 주문 OFF는 유지했다. 후속 운영 연결 감사에서는
  일별 스냅샷·대시보드·거래·ASK·AI를 공통 v2 정책 투영으로 통합해 v5 목표·드리프트와
  위성 0% 목표 누출을 막고, 저VIX가 SMA20 3거래일 안착 없이 MAIN1을 즉시 격발하던
  표현도 제거했다. 상세는
  `docs/PHASE78_STRATEGY_AUTHORITY_AMMO_AUDIT.md`다.
- Phase 79: 독립 투자 운용 헌장을 현재 정책 포트폴리오 투영·모든 Hard Cap 구조
  위반과 즉시 축소 관문의 분리·사건 기반 현금 대사·MAIN1 SMA20 3일 계약으로 다시
  감사했다. 정적 위험노출 목표의 legacy 누출을 제거해 v2 Green 현금 10%·나스닥
  정책 프록시 69%로 통합하고 QQQM 팩터를 명시했다. 후속 live 감사에서 adaptive
  정책 행이 있을 때의 수집 지역 import shadow를 제거하고 실제 수집 복구를 확인했다. 상세는
  `docs/PHASE79_INVESTMENT_METHODOLOGY_OPERATIONAL_ALIGNMENT.md`다.
- Phase 80: CASH 거래원장 USD를 사용 가능 USD와 포트폴리오 USD 현금의 단일
  권위로 통합했다. 과거 브로커 묶음은 감사 참조로 내리고, 활성 편집을 한 금액·
  한 화면으로 줄였으며 수집과 실시간 화면의 현금 계산을 공통 빌더로 통합했다.
  상세는 `docs/PHASE80_CASH_LEDGER_SINGLE_AUTHORITY.md`다.
- Phase 81: 현금 저장 결과에 실제 `as_of_date`를 봉인하고 공통 서비스가 같은 날짜로
  포트폴리오·정책 파생값을 갱신하게 해 커밋 후 UI `NameError`와 미보고 부분 성공을
  제거했다. 완전 성공·파생 부분 실패를 실제 버튼 클릭 회귀로 검증한다. 자본
  이중계상·시가평가 누락·남은 현금 기준 40/30/30·현금 제거가 확인된 백테스트는
  잘못된 딥바이 인라인 계산을 삭제하고 `APP_NAVIGATION`에서 제외했다. 상세는
  `docs/PHASE81_RUNTIME_SAFETY_AND_BACKTEST_QUARANTINE.md`다.
- Phase 82: 위성 산업군을 기술 편중 목록에서 7개 분야·27개 실제 산업과 재검토
  임시값으로 넓히고 태그를 34개로 확장했다. 추천이 거래 저장만으로 자동 확정되던
  경로를 제거하고, DB의 공식 한글 라벨과 표준 코드가 M1·구조 준비에서 같은 4%
  버킷으로 합쳐지게 했다. `OTHER_REVIEW`는 미분류 증거로 처리한다. WMT는 최신
  공시를 근거로 `종합·식료품 소매`를 권고하지만 운영 DB는 사용자 확인 전 자동
  수정하지 않는다. 상세는 `docs/PHASE82_SATELLITE_TAXONOMY_EXPANSION.md`다.

- Phase 83: 회계·기준점 revision·자연어 조건·ASK M1 재원·위성 폼 상태·AI 오류
  비밀값·원가 없는 TLH·중복 수집 상태·BUBBLE_Z 출처를 회귀로 보강했다. 실제
  데이터 수정·기능 정리·전략 수치 변경과 원격 배포는 포함하지 않았다. 상세는
  `docs/PHASE83_AUDIT_ERROR_FIXES.md`다.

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
- `docs/STRATEGY_ACCEPTANCE_CRITERIA_V2.md`
- `docs/PHASE78_STRATEGY_AUTHORITY_AMMO_AUDIT.md`
- `docs/PHASE57_ADAPTIVE_GROWTH_V2_50_40_10.md`
- `docs/PHASE58_OPERATIONS_UI_READABILITY.md`
- `docs/PHASE59_ADVISOR_TRANSITION_INTEGRITY.md`
- `docs/PHASE61_BOND_STOCK_COMOVEMENT_DESIGN.md`
- `docs/PHASE62_SATELLITE_BUCKET_V21.md`
- `docs/PHASE63_SATELLITE_CLASSIFICATION_UI.md`
- `docs/PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md`
- `docs/PHASE65_CURRENT_AUTHORITY_CONSISTENCY.md`
- `docs/PHASE66_DYNAMIC_POLICY_WIRING_AUDIT.md`
- `docs/PHASE67_CASH_RECONCILIATION_EXECUTION_BOUNDARY.md`
- `docs/PHASE80_CASH_LEDGER_SINGLE_AUTHORITY.md`
- `docs/PHASE81_RUNTIME_SAFETY_AND_BACKTEST_QUARANTINE.md`
- `docs/PHASE82_SATELLITE_TAXONOMY_EXPANSION.md`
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
- `docs/PHASE68_ADAPTIVE_PRODUCTION_TRANSITION.md`
- `docs/PHASE69_ADVISOR_CONTEXT_INTEGRITY.md`
- `docs/PHASE70_ADVISOR_DEFAULT_RESILIENCE.md`
- `docs/PHASE71_MARKET_SESSION_FRESHNESS.md`
- `docs/PHASE72_ADVISOR_PLAN_EVIDENCE.md`
- `docs/PHASE73_ADVISOR_TRANSPORT_BUDGET.md`
- `docs/PHASE74_TRADE_PORTFOLIO_IMMEDIATE_SYNC.md`
- `docs/PHASE75_SYSTEM_CONNECTION_AUDIT.md`
- `docs/PHASE76_HANDOVER_COMPLETENESS_AUDIT.md`
- `docs/PHASE84_LINEAGE_INPUT_QA_CLEANUP.md` — 출처·ASK 확인 입력·실응답 승인·코드 정리
- `docs/PHASE88_ADVISOR_EVIDENCE_INTEGRITY.md` — 실제 입력 연결·제한된 응답 검사·절단/건수/날짜 정합
- `docs/HISTORY_INDEX.md` — 초기 기반부터 Phase 84까지 채택·기각·철회 색인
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
9. 어드바이저 작업이면 `check_chronos_mcp.py --live`와 전용 프로젝트 scope 확인

Phase 1~13의 정확한 과거 문장·구조가 필요하면 역사 색인에서 범위를 확인한 뒤
legacy 매니페스트가 봉인한 Git 객체를 읽는다. 구 문서를 현재 정본 위에 복원하거나
구 TODO를 재실행하지 않는다.

이 순서만 따르면 과거의 완료 명령이나 폐기 설계를 새 TODO로 오인하지 않는다.

---

## 20. 용어

| 용어 | 뜻 |
|---|---|
| 생산 판단 정책 | 현재 상태·밴드·전술·전환 방향에 권한이 있는 정책 |
| 자동 주문 권한 | 생산 판단과 별도로 모든 증거·승인을 통과해야 열리는 권한 |
| 보관 정책 | 역사 replay·회귀 감사만 가능하고 현재 판단·fallback 권한이 없는 정책 |
| 영구 코어 | 상태가 바뀌어도 장기 역할을 유지하는 50% |
| 상태 가변부 | 시장 상태에 따라 성장·현금 구성이 바뀌는 50% |
| 구조 전환 | 현재 보유를 v2 상태별 밴드와 현금·성장 버킷 구조로 옮기는 승인형 과정 |
| CASH_EQUIV | SGOV + USD 현금 + 환산 KRW 현금 |
| 사용 가능 현금 | CASH 거래원장 USD와 같은 값. 주문 재원으로 명시 선택하며 다시 더하지 않음 |
| 권위 스냅샷 | 완전성·기준일·발행 상태가 검증된 보유 데이터 |
| 그림자 | 기록·비교만 하고 주문을 만들지 않는 계산 |
| fail-closed | 불확실하면 위험 행동을 허용하지 않는 기본값 |
