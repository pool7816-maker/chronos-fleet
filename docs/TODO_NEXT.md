# 크로노스 함대 — 다음 작업

> 전면 정리: 2026-08-02 · 공급자 중립 AI 참모: 2026-08-10 ·
> adaptive 그림자 실행 엔진·ASK/수집 실패 가시성·실행 계보: 2026-08-11 ·
> 크로노스 어드바이저 네이티브 경화: 2026-08-14 · adaptive v2 설계·화면 정비: 2026-08-15 ·
> 위성·QQQM 통합 버킷 v2.1·표준 분류 UI: 2026-08-23 · 입력 분류 거버넌스·
> 현재 권한/구전략 잔재 정합·동적 정책 배선·현금 실행 경계·v2 생산 전환·
> 어드바이저 컨텍스트 정합·완료 세션 신선도·M1 재원 정렬·거래 즉시 포트폴리오
> 동기화·수집 저하 표시·전 시스템 연결 및 거짓 성공 감사·인수인계 완전성 감사·
> 독립 투자 운용 헌장 통합 감사·레짐 단일 확인 관찰·딥바이 고정 탄약 v2·전략 권한
> 경계 감사·현재 정책 포트폴리오 투영·예약 수집 실경로 감사·투자 운용 헌장 운영
> 정합 개정·CASH 원장 단일 권위·현금 저장 런타임 안전·백테스트 격리:
> 2026-09-02 · 위성 산업군 확장·WMT 분류·추천 명시 확인: 2026-09-07 ·
> 실사용 감사 오류 수정·AI/회계/입력/수집/출처 경계: 2026-09-08 ·
> 실제 출처 추적·ASK 확인 폼·구독 점검기·도달 불가 코드 정리: 2026-09-09 ·
> 새 수집의 출처 연결·3개월 기준월 정합·정리 후보 검증·어드바이저 근거 연결 수정: 2026-09-10
>
> 상세 정본: `chronos_handover_v2026.08.02.md`
> 신전략 방법론 정본: `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`
> 원칙: 완료 이력과 과거 실행 명령을 TODO로 다시 적지 않는다.

## 현재 상태

- Phase 106: 사용자 승인으로 본체 AI 상담·정밀분석 메뉴 및 일지 AI 회고 생성 제거.
  활성 메뉴 9개. 상담은 별도 어드바이저, 세금·계산기·원문/메모 보관은 본체에 유지.
  compile335·비-live1,861 passed / 17 deselected, 운영 9개 화면/앱 진입점 및 MCP14개 연결 통과.
  Phase 97~105는 배포 완료, Phase 106 원격 반영은 별도 승인 대기.
  아래 이전 Phase의 메뉴 유지/미배포 문구는 해당 시점 기록이다.

- 생산 판단 정책: `adaptive_growth_v2`
- 보관 정책: `legacy_v5` — 역사 replay·회귀 감사 전용
- 목적지 revision: `satellite_bucket_v2.1` — 위성 별도 총량 상한 없이 개별 2%,
  동일 집중그룹 4%, QQQM+위성 통합 상태 밴드 사용
- 전환 단계: `M1_POLICY_TRANSITION_LIVE`
- 자동 주문: OFF — canonical 계산과 사용자 승인형 수동 전환만 허용
- 현재 Layer 0은 1/4점이지만 비활성, Layer 1은 0/4점으로 비활성이라 Green을
  유지하고 `SINGLE_CONFIRMATION_WATCH`도 비활성이다.
- 딥바이 40/30/30은 승인된 `deep_buy_ammo_cycle`의 고정 분모·cycle/hash만 사용한다.
  스냅샷이 없으면 수량은 `NEEDS_AMMO_SNAPSHOT`으로 차단한다.
- 전략 수치 수용 기준은 `UNSET`이다. M1은 계속하지만 `FULLY_LIVE`와 자동 주문은
  `docs/STRATEGY_ACCEPTANCE_CRITERIA_V2.md`의 기준 확정·검증·사용자 승인 전 차단한다.
- 최신 정책·포트폴리오·시장·건강상태와 실제 지시는 ASK가 질문마다 만드는
  `DecisionPacket v1` 또는 현재 전황 화면을 정본으로 삼는다. 이 TODO의 금액·비중을
  매매 입력으로 사용하지 않는다.
- v2 밴드·상태별 적립·Hard Cap 매도금·위성·MDD와 구조 전환 방향이 현재 생산
  판단이다. 보관된 v5 결과는 접힌 역사 참고에만 남고 ASK·계산기의 현재 권위가 아니다.
- 일별 포트폴리오 스냅샷, 대시보드, 거래·현금 기록, ASK, AI 정밀 분석은 공통 v2
  정책 투영을 사용한다. 저장된 v5 목표·드리프트를 현재 값처럼 재사용하지 않으며,
  QQQM은 위성과 합친 상태별 성장 버킷으로 표시한다. 위성 개별 종목에는 0% 목표를
  만들지 않고 개별 2%·동일 집중그룹 4% 한도만 적용한다.
- 정적 위험노출의 전략 목표도 v2 Green을 사용한다. 목표 CASH_EQUIV는 10%, 나스닥
  정책 프록시는 `2×29 + 11 = 69%`이며 legacy 구성표의 현금 0%·나스닥 40%를 현재
  목표처럼 표시하지 않는다.
- 낮은 VIX는 딥바이 MAIN1의 보조 증거이지 즉시 격발 조건이 아니다. QQQ가 SMA20
  위에서 3거래일 연속 안착하기 전에는 `안착 진행 중` 관찰만 표시한다.
- 현재 보유구조 미정렬은 전환 과제이지 구전략 유지 사유가 아니다. 다만 자동 주문은
  열지 않으며 최신 DecisionPacket과 canonical plan, 자금 출처, 사용자 승인 전에는
  실제 수량을 집행하지 않는다.
- 전 앱의 분류·유형·상태·그룹·태그는 정본 선택 UI를 사용한다. 자유문은 메모·일지·
  질문·검색·티커·외부 문서 ID 등 필요한 곳만 허용하며 정적 검사로 재유입을 막는다.
- 별도 어드바이저는 공통 현재 권한 계약을 사용한다. 본체 AI 화면은 제거했다. 프롬프트에
  과거 전략 숫자를 복제하지 않고 DecisionPacket/DecisionBrief와 canonical plan만
  실행 사실로 사용한다. v5 화면은 생산 브리지가 아니라 보관된 역사 비교로 표시한다.
- 정책명·전환 단계·생산/목적지 자산·벤치마크·상태 목록은 `config.py`와
  `strategy_registry.py`에서 파생한다. 화면별 목록 복제를 금지하며 변이 테스트가
  향후 정책 변경의 동시 반영을 검증한다.
- 기존 위성 4종 `CRWD`, `GOOGL`, `ISRG`, `NVDA`의 집중그룹·위험 노출은
  `CONFIRMED`다. WMT도 2026-09-10 사용자 승인으로 `종합·식료품 소매`와
  이커머스·옴니채널 / 소비 경기 / 공급망·지정학 / 환율 태그를 확정했다.
  정책 파생 갱신은 complete이며 거래·원가·현금·보유수량은 변경하지 않았다.
- 거래·현금·보유 기준점의 저장·수정·삭제는 직전 complete 가격과 실제 체결가로
  전체 원장을 즉시 재생한다. 성공하면 같은 작업 안에서 포트폴리오에 반영하고,
  증거가 부족하면 거래는 보존한 채 반영 대기와 다음 정기 수집 복구를 명시한다.
- 최근 선택 원천 수집이 `degraded`이면 원시 JSON 대신 한글 원천 목록과 영향을
  표시한다. 다음 예약 수집이 `ok`면 자동 해제되므로 일시 누락에 수동 수집을 반복하지
  않는다.
- 활성 입력은 원본 commit 성공과 포트폴리오·정책 파생 갱신 성공을 분리해 표시한다.
  거래·현금·배당·기준점·대사는 공통 동기화 경로를 사용하고, 위성 분류와 비용·
  위험헌법은 정책 전환안만 즉시 갱신한다. 파생 실패는 `partial` 또는
  `BLOCKED_POLICY_ACCOUNTING`으로 노출하며 이전 수량을 재사용하지 않는다.
- 2026-09-01 감사 스냅샷은 Green·데이터 실행 게이트 READY다. 15:00 예약 수집은
  반환코드 0으로 완료됐고 새 Operational 로그가 시작·완료·반환코드를 기록했다.
  16:25 수동 재수집도 run `324d5a35`, 누락 0·fallback 0·전체 단계 `ok`로 끝났으며
  새 FRED 키로 전 원천을 실제 수집했다. 최종 health는 OK 107 / WARN 4 / FAIL 0이다.
- 2026-09-07 19:27 KST 최종 읽기 전용 health는 OK 106 / WARN 5 / FAIL 0이다.
  15:03 자동 수집은 런타임·전체 단계 `ok`, 누락 0·fallback 0이며 새 FRED 키로 전
  시리즈 관측도 정상이다. Bull-Bear Spread 18일 경과, RSSB·KMLM 장기 상관, 월간
  비히클 캐시 부재, 구조 준비 미충족만 경고로 남는다. 경고만으로 수동 재수집·매매를
  반복하지 않고 각 갱신·증거 축적 과제로 추적한다.
- Phase 80에서 CASH 원장 USD `$1,940.4113807`을 실제 사용 가능 USD와 포트폴리오
  USD 현금의 단일 권위로 통합했다. 화면·정책·M1은 센트 표시 `$1,940.41`로 일치하고,
  과거 브로커 USD·KRW 묶음은 감사 참조일 뿐 현재 자금이나 주문가능액을 차단하거나
  활성 분모에 더하지 않는다.
- Phase 81에서 현금 저장 뒤 삭제된 `as_of` 변수를 참조하던 커밋 후 UI 오류를
  제거했다. CASH 원본 커밋과 같은 날짜 스냅샷 재가중을 분리하고 DB가 반환한 실제
  저장일로 공통 서비스가 파생값을 갱신한다. 날짜·revision 불일치나 파생 실패는
  원장을 보존한 채 전체 재발행 또는 `partial`로 처리한다.
- 백테스트 연구실은 현금 이중계상·시가평가 누락·고정 탄약 위반과 기본 비중 90%·
  현금 제거가 확인돼 활성 11개 화면에서 제외했다. 생산 딥바이와 canonical plan은
  정상이며, 순수 백테스트 엔진의 자본 보존·no-lookahead 회귀 전에는 복구하지 않는다.
- Phase 82에서 위성 주 집중그룹을 7개 분야의 27개 실제 산업과 재검토 임시값,
  총 28개 선택지로 확장하고 위험 태그를 34개로 정리했다. 목록은 한글 분야·설명을
  표시하며 추천은 별도 버튼으로 선택란에만 불러온다. `OTHER_REVIEW`는 더 이상 4%
  검사 완료 증거가 아니다.

### Phase 83 후속 — 오류 재발 방지 이후의 범위

- 회계·기준점 동시성·ASK 현금 전달·위성 폼 상태·키 노출·중복 수집 오류를 수정했다.
  검증과 보류 범위는 `docs/PHASE83_AUDIT_ERROR_FIXES.md`에 정리했다.
- Phase 84에서 BUBBLE_Z 실제 사용 값·입력 관측일·수집 이력·계산 창을 동결하고
  해시로 추적한다. 기존 원천 결손은 계속 `NULL/degraded`이며 운영 과거 행은 손대지 않았다.
- TLH 후보·절세액은 검증된 보유 원가 계산기 전까지 보류한다. 자연어 조건을
  구조화 확인 UI로 옮긴 ASK M1·딥바이는 계산 전 질문별 폼을 사용한다. 도달 불가
  거래 탭 526줄은 삭제했고 역사 회귀용 화면은 보존했다.
- 후속 사용자 승인으로 실제 공급자 질문 3건 중 2건을 받았고 1건은 평단 검사로
  차단됐다. Phase 85에서 부정문 오탐·불확실성 필드 단정·차단 표시를 수정했다.
  자동 `PASS_IDENTITY_ONLY`와 내용 품질 검토는 다르며 수정 후 9월 10일 추가 검증
  결과는 아래 Phase 87 항목을 따른다.
- Phase 85에서 QQQ 상위 신선도를 완료 미국 거래세션으로 교정했다. 9월 9일 밤
  읽기 조회에서 실제 가격 기준일도 9월 8일로 갱신돼 가격 갱신 확인은 완료했다.
- Phase 86에서 이익수익률의 표시값·차트 날짜 결속, RSP/SPY 합성 행의 출처 가로채기,
  파생 입력 일부 날짜만으로 관측일을 만드는 오류, 같은 달 반복 수집의 3개월 기준월
  이동을 수정했다. Phase 87에서 9월 10일 07:41 새 수집의 적용을 확인했다.
  이익수익률·ERP·RSP/SPY 비율의 출처는 정상이며 과거 출처를 소급 보충하지 않는다.
- 거품 계산의 선택 월별 관측일 결손은 Buffett·NDX/SPY·ERP 각 64/67, RSP/SPY 변화율
  64/64였다. 단순 재수집으로 역사 결손이 사라지거나 전체 출처가 정상화되지는 않는다.
- 9월 10일 외부 전송 범위를 고지한 뒤 사용자 계속 승인으로 실제 구독 답변 3건을
  재검증했다. 권한·시장 질문 2건은 PASS_IDENTITY_ONLY, 전술 질문 1건은 FACT_MISMATCH로
  폐기됐다. 권한 답변의 존재하지 않는 근거 경로 1개를 찾았으며 차단 원문의 미보존으로
  실제 오답/guard 오탐 여부는 확정하지 못했다. 전체 품질 합격이 아니다. 원시 일지·
  전체 거래내역·키·유료 API·자동 재시도는 제외했고 추가 실호출은 하지 않는다.
- 상세: `docs/PHASE85_ADVISOR_GUARD_AND_PRICE_FRESHNESS.md`,
  `docs/PHASE86_SOURCE_LINEAGE_MAINTENANCE.md`.
- Phase 82~87의 GitHub·Drive 반영은 9월 10일 사용자가 승인했다. 검증·커밋·master
  fast-forward 뒤 push → handover_sync apply → check 순서로 종결한다.
- Phase 87: 입력 원가는 사용자 확인에 따라 취득원가로 취급하며 재입력을 요구하지
  않는다. 현재 보유 13종의 수량·달러 평단은 화면과 일치한다. CRWD 원화 기준점,
  TMF 과거 매수 부족분과 더 오래된 미완전 원가는 증권사 자료 확인 전 보존한다.
  상세 개인 원장·답변 자료는 Git 추적 및 Drive 인수인계 미러에서 제외한다.
- 상세 운영 결과: `docs/PHASE87_APPROVED_OPERATIONS_VERIFICATION.md`.
- 과거 거품 자료: 최초 이관 Git 코드의 5계열 295개 값은 정확히 일치했다. 변화율
  33개 차이는 최대 0.02%p이며 현재 공식과 대조했다. 별도 2026-05-05 행은 원 이관
  +2.18%와 현재 기준월 재계산 -6.02%가 다르나 최신 거품 월별 입력에 선택되지 않는다.
  이관 경로 확인과 관측일 검증을 분리한 읽기 전용 기록을 보존하고 운영 값을 덮어쓰지 않는다.

## P0 — 다음 실제 입력

### 본체·어드바이저 분리 — 구현 진행 중 (2026-09-11)

- 1차 구현: Drive 연구 자료 목록/원문 읽기 2개 추가, MCP 13개. 시장/방송 구분,
  월을 넘는 기업/구 개정 탐색, SHA·세션·번호 고정, DOCX/구 기업 배치 호환.
- 1차 검증: Python 313개 compile, 비-live 1,599 passed / 17 deselected. 운영 health
  FAIL 0; 직전 FRED 선택 원천 누락과 테스트 임시 파일 경고 등은 분리해서 추적한다.
- 실제 worktree 연결: 일별 9/10·9/9·9/8, WMT 8/28 REV1, CRWD 9/4 확인.
  LOCAL_MIRROR이며 클라우드 최신 보증이나 실응답 내용 QA가 아니다.
- 2차 구현: 저장 투자환경·거래/메모/기간 회고, 기업의 명시 JSON 참조·기초 hash·예측 ID
  검사. MCP 14개, 실제 원장 426행·저장 메모 3건·기간 회고 32건 목록/부분 조회 정상.
  WMT 기초 hash는 현재 원본과 미일치(생산 hash 형식 미확인), CRWD는 hash 미제공이다.
- 2차 최종 검증: Python 317개 compile, 비-live 1,637 passed / 17 deselected,
  배포 정본 scope·14개 schema·실제 stdio 재검증 통과. 원본·금융 계산·주문 권한 불변.
- Phase 91: 새 기업 분석의 bytes SHA·파일명·크기·티커·날짜 명시 연결을 생성/자동 검사한다.
  기존 파일은 그대로 참고하며 원본 hash를 소급 수정하지 않는다. Python 319개 compile,
  비-live 1,666 passed / 17 deselected, 실제 읽기 stdio 14개 검증 통과.
- 사용자 1회 설정은 적용했다고 확인받았다. 9/12 실제 GOOGL 새 ZIP의 연결 검증과
  Drive 로컬 미러 7파일 bytes 일치를 확인했다. 클라우드 목록/크기도 일치하지만
  클라우드 원본 bytes 재검증·분석 내용 정확성 보증은 아니다. 보고된 수치 근거 불일치는
  별도 참고 사항으로 보존하며 사용자 요청에 따라 추가 분석 보완을 멈추고 분리를 재개한다.
- WMT 추가 조사: Drive에 조회 가능한 이전 버전은 없고 현재 폼의 실제 hash 계산 규칙도
  찾지 못했다. 정확한 원인은 미확인이다. 당시 ChatGPT 원본 묶음/계산 코드가 있으면 대조한다.
  상세: `docs/PHASE91_RESEARCH_EXPORT_INTEGRITY.md`.
- Phase 92: 방법론 4문서의 절 목록/원문을 기존 도구에 연결했다. 6,000자 부분 조회,
  파일/묶음 SHA·세션 고정·변경 차단을 적용한다. 현재 패킷/주문 계산 권위는 바꾸지 않는다.
  Python 321개 compile, 비-live 1,686 passed / 17 deselected, 실제 stdio 159절 목록과
  4문서 첫 절 읽기 통과. 전체 분리 완료나 AI 실응답 품질 보증은 아니다.
  상세: `docs/PHASE92_ADVISOR_METHODOLOGY_RECORDS.md`.
- Phase 93: 저장 외부 분석 조회를 연결하고, Drive 개인 리뷰는 기존 시장 자료 도구를
  재사용한다. 전 기간 방송 분리·루트 직속 분기/Q분기명 누락을 보완했다. 실제 외부
  보관함은 0건이며 저장 2,000자 한계는 숨기지 않는다. 상세:
  `docs/PHASE93_ADVISOR_EXTERNAL_AND_REVIEWS.md`.
  최종 compile 321개, 비-live 1,711 passed / 17 deselected, 실제 읽기 연결 통과.
- Phase 94: 연간 양도손익 내부 추정·저장 스냅샷 성과·과거 시장/행동 기록을 기존
  읽기 도구에 연결했다. 실제 2026년 추정은 원가 미확정 2건으로 PARTIAL, 스냅샷 성과
  88일·시장 판단 149행·행동 메모 13행을 확인했다. 장기 계좌 성과는 아직 미지원이다.
  compile 321개, 비-live 1,723 passed / 17 deselected, 실제 stdio 네 종류 읽기 통과.
  상세: `docs/PHASE94_ADVISOR_ACCOUNTING_AND_HISTORY.md`.
- Phase 95: 명시 가격 버튼의 로컬 보관과 TRADE_PERFORMANCE 읽기 연결을 완료했다.
  실제 확보 시각·해시·기간을 보존하며 보유 기준점 영향은 차단한다. 성공도 투자자산
  재생 참고일 뿐 계좌 전체 성과가 아니다. compile 323개, 비-live 1,740 passed /
  17 deselected. 실제 stdio는 가격 미보관 차단을 확인했으며 외부 가격 다운로드는 미실행이다.
  상세: `docs/PHASE95_ADVISOR_ADJUSTED_PRICE_SNAPSHOT.md`.
- 실제 가격 연결 확인: 사용자가 성과 화면에서 `장기 성과 가격 불러오기·보관`을 누른 뒤
  확보 시각/범위와 실제 보고서를 재검증한다. 기준점·기업행동을 반영하는 완전한 장기
  계좌 성과는 별도 검증/개선 범위이며 현재 완료로 표시하지 않는다.
- Phase 96: 투자환경 원본의 판단 생성 전후 SHA·거래 revision을 대조하고 이후 조회와
  계산 도중 변경을 차단한다. 최초 조회 전 변경·새 불완전 묶음·개별 메모·중복 원본을
  검사한다. DB 전체 단일 시점과 모든 계산 입력 동일성 인증은 별도 미완료 범위다.
  compile 323개, 비-live 1,754 passed / 17 deselected, 관련/문서 112 passed.
  운영 stdio 14개와 새 프로필 결속 상태 반환 확인. 운영 원장/설정 쓰기·AI 호출 없음.
  상세: `docs/PHASE96_ADVISOR_PROFILE_SOURCE_BINDING.md`.
- 다음: 기업 출처 추가 검증 → 비AI 기능 이전 → 설치 지침/모델 중립화 → 승인된 실응답 검증.
- 당시에는 위 조건 전까지 본체 11개 메뉴를 유지했다. 후속 승인된 Phase 106에서 9개로 분리했다.
- 배포 완료(2026-09-14): Phase 96 `3c394de`까지 GitHub·Drive 미러와 외부
  `D:\chronos-advisor` 설정/지침/안내문을 갱신했다. 전역 격리·14개 도구·운영 읽기 통과.
  기존 앱 연결 재시작/새 상담과 실제 자연어 답변 품질 검증은 별도다. 모델 기본값은 보존했다.
- Phase 97: 세금 자료 확인을 거래·현금 화면으로 이전했다. AI 키 없이 연도 선택/명시
  버튼으로 기존 엔진을 사용하며 원가 미확정·TLH 보류를 보존한다. 이 후속 변경은 로컬
  검증 범위이며 위 Phase 96 배포와 구분한다. 상세: `docs/PHASE97_DEPLOYMENT_AND_TAX_UI.md`.
  compile 325개, 비-live 1,759 passed / 17 deselected, 관련 화면 53 passed.
- Phase 98: 일지 화면에 AI 없는 원문 저장/보관함을 연결했다. 새 원문/요약 각 10만자,
  시장 문맥 10만자 한도를 초과하면 전체 저장을 거부한다. 과거 2,000/500자 무음 절단은
  새 저장에서 제거했으며 과거 파일은 보존한다. 기존 500자 미리보기는 저장 본문 전체
  조회로 바꾸고 50건 목록을 전체 건수·페이지로 분리했다. 관련 연결 검사 100 passed.
  compile 328개, 비-live 1,773 passed / 17 deselected, API 키 없는 전체 일지 페이지 시험 통과.
  상세: `docs/PHASE98_EXTERNAL_SOURCE_ARCHIVE_UI.md`.
- Phase 99: 전략·전술에 AI 없는 M1·딥바이 구조화 계산을 연결했다. 공통 입력·DB-only
  로더·저장 비용·계산 엔진·패킷/차단기를 사용하고 입력 변경 시 이전 결과를 숨긴다.
  명시 낙폭 -0.5%/-1%를 -50%/-100%로 오해하던 기존 단위 오류도 수정했다.
  상세: `docs/PHASE99_STRATEGY_CALCULATOR_UI.md`. Phase 97~99는 아직 로컬 변경이다.
  compile 331개, 비-live 1,793 passed / 17 deselected, 실제 운영 DB 강제 읽기 전용 계산 2종 통과.
- Phase 100: 별도 어드바이저 설치 설정/안내·일반/최소 문맥의 고정 모델 표시를 제거했다.
  모델/추론 선택은 클라이언트 권위이며 MCP는 확인 불가를 보존한다. 기존 본체 API 경로는
  변경하지 않았다. 상세: `docs/PHASE100_CLIENT_MANAGED_ADVISOR_MODEL.md`.
  compile 331개, 비-live 1,793 passed / 17 deselected, 실제 stdio 14개와 설치 격리 점검 통과.
  외부 로컬 어드바이저 3개 파일은 백업 후 갱신했으며 새 상담/MCP 재연결은 필요하다.
- Phase 101: 승인된 구독 실응답 5건(실제자료 시험 3건 중 설정 차단 2·종합 성공 1,
  합성 12사례 일괄 1건·일반 번역 1건)을 검증했다. 종합 7도구 동일 세션·영수증 검사
  20개와 수동 핵심 대조 통과, 집중 회귀 235 passed. compile 331개와 전체 비-live
  1,793 passed / 17 deselected도 통과했다. 운영 코드/데이터 쓰기 없음.
  상세: `docs/PHASE101_NATIVE_ADVISOR_RESPONSE_QA.md`.
- Phase 102: 기본 일지 1-1-1, 방송 오선택·제외 원문 읽기 제거, 새 달/수정본 재탐색,
  방법론 변경 세션 차단과 코드 변경 재시작 요구를 구현했다. 외부 원문 2천자 저장
  절단은 이미 Phase 98에서 제거됐으며 신규 최대 10만자 보존을 유지한다.
  compile 333개, 비-live 1,808 passed / 17 deselected, 설치 지침 2개 백업/갱신 완료.
  현재 실행 중인 상담에는 새 지침을 강제 주입하지 않으며 새 상담/MCP 재연결이 필요하다.
  상세: `docs/PHASE102_ADVISOR_CONTEXT_FRESHNESS.md`.
- Phase 103: 딥바이 상한 우선순위/사후 수량 검사, 핵심 절 일지 발췌, 기본 compact와
  일반 응답 지침 간소화. 실제 응답3건(현재1·월간 비교1·합성4사례 일괄1), 선택 주장과
  호출 범위 검사29/29 통과. 전체 의미/다중 모델 보증은 아니다.
  compile335개·전체 비-live1,845 passed / 17 deselected 통과.
  상세: `docs/PHASE103_ADVISOR_CAP_AND_JOURNAL_QA.md`.
- Phase 104: 일반 상담 투영·확인된 후속 문맥 재사용·주제별 일지 절 조회 구현.
  compile338·전체1,868 passed / 17 deselected. 실제 수정 경로 summary 응답1건의 선택 검사16개 통과.
  첫 실험의 구경로 오실행은 새 구현 성공에서 제외했다. 동일 세션 문자 수 전체105,693→summary43,289,
  변경 없는 후속1,418. 실제 토큰/과금 절감률로 일반화하지 않는다. 원본·주문 검증 계약은 보존한다.
  상세: `docs/PHASE104_ADVISOR_CONTEXT_EFFICIENCY.md`.
- Phase 105: 사용자 실제4문답에서 후속3회 UNCHANGED_REFERENCE, 월간6절/5,707자,
  제외 원문·주문 계산 추가 호출 없음 확인. 합성 예외10개와 복구 안내 보완.
  합성 구독1건/6사례는 대응 방향 일치, 재조회 예시의 필수 인자 누락은 E2E 성공과 구분한다.
  사용자 승인으로 Phase 97~105 배포를 진행하며 실제 push/apply/check 성공 여부는 인계 결과를 따른다.
  상세: `docs/PHASE105_ADVISOR_RECOVERY_QA.md`.
- Phase 106: 후속 사용자 승인으로 AI 메뉴/회고 생성 호출 제거를 진행했다.
  기존 기록/공통 계산기/MCP는 보존하며 상세는 `docs/PHASE106_CORE_ADVISOR_SEPARATION.md`.
- 남음: 실제 대화 압축·만료·자료 변경 복구 E2E와 다른 모델 검증.
  UI 분리 성공을 실응답 전체 동등성 보증으로 보지 않는다. 추가 실전송과 원격 반영은 별도 승인.
- 기존 잘린 원문은 복구됐다고 표시하지 않는다. 지정 폴더 밖 개인 자료는 별도 경로 확인이 필요하다.
- 상세 보존 지도·한계·안전 계약: `docs/PHASE89_ADVISOR_SEPARATION_FOUNDATION.md`.
- 2차 검증·원본 확인 필요사항: `docs/PHASE90_ADVISOR_HISTORY_AND_LINEAGE.md`.

### Phase 88 이후 — 수정 검증·확인 대기

- 완료: 주문 방법론·운영 경고 전달, 허구 근거 경로/명시 상태 모순 차단,
  보유 수량·기록 원가·분류 연결, 지표 관측일 분리, 일지 절단·거래 건수·SHA 정합.
  UI는 제한된 자동검사를 전체 답변 사실 검증으로 표시하지 않는다.
- 다음: 수정 후 실제 어드바이저 답변의 내용 QA. 실전송은 범위 고지와 승인 후에만
  실행하며 이번에는 로컬 모의 응답과 실제 DB/Drive 읽기 조립만 검증했다.
- 입력 확인: TMF는 현재 남은 총취득원가 의미를 보존하되 현재 보유 수량이 필요하다.
  CRWD의 사용자 원금도 총액/단가 의미를 확인한 뒤 기록과 대사한다. 임의 원장 수정 없음.
- 배포: Phase 87까지의 승인과 분리해 Phase 88 push/Drive 반영은 새 명시 승인을 받는다.
- 상세 수정·검증·한계: `docs/PHASE88_ADVISOR_EVIDENCE_INTEGRITY.md`.

### WMT 위성 분류 — 확인·저장 완료

2026-09-10 사용자 승인으로 아래 분류를 운영 DB에 저장하고 정책 갱신까지 확인했다.

- 주 집중그룹: `종합·식료품 소매`
- 보조 태그: `이커머스·옴니채널`, `소비 경기`, `공급망·지정학`, `환율`

저장된 주 산업군은 보존하고 누락 보조 태그만 추가했다. 사전 백업과 동시 변경 검사를
거쳤으며 현재 유효 상태는 CONFIRMED다. 이 분류 확정은 매매·자동 주문 승인이 아니다.

### 1. 사용 가능 현금 — CASH 원장 단일 권위, 한 금액 자동 정합

거래·배당·입출금·잔액 조정이 반영된 CASH 거래원장 USD가 실제 사용 가능 USD와
포트폴리오 USD 현금의 같은 값이다. 과거 브로커 묶음은 보정 이력의 감사 참조일
뿐 현재 권위가 아니다.

실제 잔액과 원장이 다를 때만 거래·현금 기록의 `실제 사용 가능 USD` 한 값을
갱신한다.

- 입력값과 원장 차이는 저장 시 delta 감사 행으로 자동 조정
- 차이가 있을 때만 계좌 안 변동과 새 입금·계좌 밖 출금을 구조화 선택
- 같은 차이를 별도 현금 입출금으로 다시 기록하지 않음

원장이 유효한 0 이상이면 과거 참조의 불일치·시간 경과만으로 재입력하지 않는다.
실제 주문에는 CASH 원장 재원의 명시 선택과 canonical plan·사용자 승인이 계속
필요하다.

### 2. v2 구조 전환의 실제 자금 출처 결정

v2 전환·복원 후보가 나타나면 최신 DecisionPacket의 `execution.plan`에 있는
필요액·사용 가능 원장 현금·부족액·비용·사후비중을 함께 확인한다. 자금 선택지는 신규
적립 / 승인된 짝매도 / 다음 적립까지 대기다.

v2의 Hard Cap 초과 축소, 현금·통합 성장 버킷 복원을 같은 기준으로 비교한다.
시스템은 자동 입금·짝매도·주문을 만들지 않으며 사용자가 자금 경로와 최종 주문을
승인한다.

## P1 — 전환 준비

### 3. 주문 비용 — 사용자 값 확정·운영 DB 저장 완료

사용자가 확정한 값은 다음과 같다.

- 매매 수수료 7bp
- 최소 수수료 USD 0
- 환전 스프레드 7.5bp

2026-08-11 운영 DB에 원자 묶음으로 저장됐고 읽기 전용 재검사에서
`costs_configured=true`를 확인했다. 저장값은 ASK 주문 계산과 M1 전환안에 공통
적용된다. 값이 바뀔 때만 입력·대사 센터에서 다시 저장한다.

### 4. 구조 갭 초안과 M1 주문 계산 — 경계 구현 완료, 사령관 검토 대기

구조 방향은 정책 사전의 모든 영구 코어 Hard Cap을 매번 순회해 초과 자산을
Soft Max까지 축소 검토하고, QQQM+위성 통합 성장 버킷을 현재 상태의 전환 floor
이상으로 확보하는 것이다. 즉시 Hard Cap 축소 검토 자산의 첫 분할 재원을 CTA보다
먼저 선택하며, 사용자가 요구한 재원 대안은 같은 M1 plan 안에서 비교한다. 관찰 중인
Hard Cap 위반은 자동 매도 재원으로 승격하지 않는다.
전략·전술 화면은 `STRUCTURE_GAP_DRAFT`로 현재 비중·목표 차이·매도재원·미충족
  구조 갭을 보여 준다. 이는 정수 수량이나 의무 신규 입금액이 아니다. 기존 원장 현금은
사용자가 M1 계산기에서 선택한 경우에만 포함한다. 문서에 복사된 과거 수치로 주문하지
않고 질문 시점의 최신 DecisionPacket과 canonical plan을 사용한다.

실제 `M1_TRANSITION` 계산에서 자금 출처와 세금·비용을 확인한다. 기존 현금은
유효한 CASH 원장 범위에서만 선택한다. 모든 영구 코어 Hard Cap과
QQQM+위성≥상태 전환 floor는 M1 입력 선행조건이 아니라 승인·체결 뒤 M2에서
확인할 구조조건이다. 위성은 QQQM 목표에 추가하지 않는다.

### 5. 사용자 위험헌법 — 의미 확정·운영 DB 저장 완료

- 포트폴리오 MDD: 고정 손절 숫자보다 -10/-15/-20/-30 전술 사다리
- 비상생활비: 이 계좌 밖에 별도 보유
- 연간 적립: 유동적
- 연간 인출: 은퇴 전 없음
- 주식 beta·총노출·나스닥 환산노출: 임의 상한을 만들지 않고 관찰 전용

2026-08-11 운영 DB에 `TACTICAL_LADDER`, `EXTERNAL_RESERVE`, `FLEXIBLE`,
`NONE_PLANNED`, `OBSERVATION_ONLY`로 저장됐다. 숫자 0이나 임의 한도로 바꾸지 않는다.
저장 상태는 주문이나 전략 단계를 자동 승인하지 않는다.

### 6. 공급자 중립 AI 참모 구현

`docs/PHASE47_PROVIDER_NEUTRAL_ADVISOR_DESIGN.md`에 구현 계약을 확정했고
P47-A/B/C/D1/D2/D3/D4와 API 명시 동의 UI를 완료했다.

- 완료: ASK의 API provider·response guard를 UI에서 분리, 기존 API 동작 유지
- 완료: 생산/목적지/전환/17개 전술/현금/실행 게이트 DecisionPacket v1
- 완료: ASK 기본 경로에서 질문마다 패킷을 생성·검증하고 저장된 ChatGPT 로그인의
  Codex 비대화형 세션에 전송
- 완료: Codex·Claude 네이티브 앱용 읽기 전용 Chronos MCP 11개 도구와 stdio 점검기
- 완료: 사용자 전역 MCP 제거, 전용 `D:\chronos-advisor` 프로젝트 격리. Phase 54에서
  이 프로젝트 MCP에만 `dedicated_project` 범위를 부여해 접두어 없는 Chronos 질문을
  허용하고 `크로노스 제외`·일반 질문 opt-out 유지
- 완료: Codex provider 상태·인증 경로 표시, 빈 임시 폴더·read-only·ephemeral 실행,
  구조화 응답과 도구 사용 거부, 실패 시 API silent fallback 금지
- 완료: ContextEnvelope v2의 packet ID·hash 결속과 누락·변조 fail-closed. 모든
  Codex 질문은 최신 DecisionBrief·방법론 다이제스트·짧은 최근 대화만 사용하며
  원시 일지·전체 거래·중복 시스템 문맥은 공급자에 보내지 않음
- 완료: Codex 월정액 모델 `gpt-5.6-sol` 명시 고정, 기본 `high`, 사용자가 심층
  해설을 명시할 때만 `max`, 적용값 화면·감사 메타데이터 표시
- 완료: 안정 오류 코드와 사용자용 원인·영향·복구 경로, 기술 상세 분리
- 완료: 기존 API는 요청별 별도 과금 동의가 있을 때만 호출
- 완료: 외부 검색 출처·검색어·실제 모델을 DecisionPacket에 결속한
  ExternalResearchPacket v1과 내부 판단/외부 사실 분리 UI
- 완료: 외부 근거를 `RESEARCH_ONLY`로 고정하고 출처 없음·공급자 실패·위험 URL·
  변조·이전 턴 권한 승격을 명시 경고 또는 fail-closed 처리
- 완료: 매 Chronos 메시지의 첫 호출에서 같은 시점 DecisionPacket과
  ContextEnvelope를 묶고 ASK 의미 범위·packet ID·문맥 예산을 검증
- 완료: 원문을 저장하지 않는 ASK 호출 감사 JSONL, 마지막 감사 ID 표시. 수치·주문
  사실은 로컬 렌더러가 전담하고 Codex는 정성 설명·packet ID만 반환. 숫자 주문 주장을
  섞거나 packet ID가 다르면 응답 폐기
- 완료: QLD 목표비중 매도금으로 CTA를 사는 유형의 `PAIRED_REBALANCE`를 정수
  두 다리·수수료·FIFO 세금·사후비중으로 계산하고 adaptive 비정렬을 별도 차단
- 완료: 주문·적립·짝매매는 기본적으로 로컬 판정으로 완결하고, 사용자가 심층 해설을
  명시할 때만 Codex를 단일 호출. TIMEOUT 등 같은 실패 자동 재시도와 API 자동 전환 금지
- 완료: Codex 실패는 부분 JSONL 진행상태와 함께 기록하고 같은 응답 계약의 최근 실패
  뒤 30분 회로 차단. CLI 로그인 READY만으로 실제 상담 정상이라고 표시하지 않음
- 완료: 자동 수집은 `venv\Scripts\python.exe`를 직접 사용하고 import 전부터
  `logs/collect_runtime_status.json`에 running/ok/failed를 원자 기록. 최근 런타임 실패·
  장기 정체가 DB의 과거 성공 행에 가려지지 않도록 건강상태 BLOCKED/INTEGRITY 우선
- 완료: 판정 생성·수집 성공·시장·포트폴리오·종목별 가격·현금·정책 기준일 분리,
  판단 시각 현재 폐장이 끝난 마지막 XNYS 세션까지 거래일 경과를 계산하고 허용 범위
  초과 시 `STALE_EXECUTION_INPUTS`로 수량 계산 차단. KST 날짜 선행·미국 장중을
  가짜 지연 세션으로 세지 않음
- 완료: 성공한 수량 계획에도 판단시각·완료 XNYS 세션·포트폴리오/가격 관측일·
  경과세션·허용세션을 canonical `execution_freshness`로 봉인
- 완료: M1 재원을 고정 CTA가 아니라 즉시 Hard Cap 우선순위에서 동적으로 선택하고,
  명시적인 RSSY·CTA 등 재원 대안을 같은 M1 plan/hash 안에서 비교
- 완료: 첫 네이티브 문맥이 150,000자 전송 한도를 넘기 전에 설명 근거만
  `TRANSPORT_COMPACT`로 축약하고, 극단적 경우 `SESSION_BOOTSTRAP`으로 고정 세션을
  반환해 M1 계산을 계속. `CHRONOS_OUTPUT_LIMIT`을 DB 장애와 분리하고 plan 전문 중복 제거
- 완료: 짝매도·신규자금 M1·딥바이의 ASK/MCP 공통 계산기와 `plan_id`·hash 결속,
  관련 후속 질문의 연속 매매 세션
- 완료: FIFO/브로커 평단 증거 상태가 불완전할 때 수익·평단 방향 단정 금지
- 완료: 전용 프로젝트 설정·scope 검사기·live 검사기를 실제 읽기 전용 MCP 11개와
  동기화했다. 당시 고정 모델 표시 계약은 Phase 100의 클라이언트 선택/미확인 표시로 대체했다.
- 완료: 네이티브 첫 호출이 만든 `decision_session_id`에 regime·planning context를
  동결하고 모든 추가 계산이 같은 세션을 재사용. plan ID/hash 재검증 실패와 다른
  패킷 수량 혼합은 `PLAN_LINEAGE_MISMATCH`로 차단
- 완료: M1 재원에 사용자가 선택한 결제완료 현금을 별도 포함하고 CTA 순대금·신규
  자금과 구분. 보유수량 증거와 FIFO·평단·세금원가 증거를 독립 상태로 표시
- 완료: Phase 102 네이티브 일지 모든 프로필 `1-1-1`. 최신 주·월·분기
  각 1개 우선 보존, 포함·해시·절단량 공개, 데일리/이전 기간/사령관 메모 명시 요청만 조회
- 완료: 미사용 SGOV가 적립안을 막던 false stale 제거. 실제 배정 종목만 거래일
  신선도를 검사하고 차단 시 `stale_inputs`를 보존
- 완료: adaptive 질문 그림자·M1·딥바이에 저장된 7bp/최소 USD 0/환전 7.5bp 적용,
  현물·실효환율 분리
- 완료: 딥바이 자연어의 MDD·초기 탄약·QQQM 선발대 체결·20/60일선 확인을
  canonical plan에 결속하고 모든 계산 도구에 운용 전제 요약 추가
- 완료: CTA안·QQQM안 같은 짝매매 목적지 대안을 동일 동결 세션의 단일
  `PAIRED_REBALANCE_COMPARISON` plan으로 계산. 대안 하나가 stale이면 부분 수량도
  제거하고, 과거 plan 숫자 혼합 없이 로컬 차이만 제공
- 완료: 모든 주문형 MCP 결과에 복사 필수 `verification_summary.display_text`를 추가해
  `hash_verified=true`·plan/session/root packet 식별자 누락을 응답 계약 위반으로 표시
- 완료: M1 질문을 `M1_TRANSITION` 계산기로 강제하고 실제 `plan.kind`, 전체 Hard Cap
  우선순위, 사용 가능 원장 현금 선택/실사용/사후잔액, QQQM+위성 사후 통합 비중을 canonical
  필드로 제공. 영구 코어 목적지 밴드 판정과 관련 후속 질문 동결 세션 재사용,
  일지·거래 주입 건강 상태를 추가
- 완료: 긴 M1·짝매도 질문에서 최신 주·월·분기 원문 예약량이 예산을 넘더라도
  `TRUNCATED`·`METADATA_ONLY`로 낮춰 DecisionPacket·고정 세션·canonical plan을
  보존. `BLOCKED_CASH`의 원장 정정/원장 현금 제외 재계산 경로와 현금 차단 중 전체
  Hard Cap 구조·즉시·관찰 분류를 제공
- 관찰 중: 구조화 평가 가능 실사용 30회까지 사실 일치율·provider 응답 거부율·
  guard 개입률 축적. 유료 API 자유문은 v2 adapter 전까지 비교 승격 근거에서 제외
- 2026-08-28 감사: 네이티브 MCP 11개 live와 패킷 결속은 정상이다. 앱 provider의
  기존 감사 원장은 2026-08-11 TIMEOUT 5건·graded 0건뿐이므로 현재 연결 실패로
  해석하지 않되 provider 승격 근거로도 사용하지 않는다.
- 다음 1: 최신 패킷에서 정책 우선 매도 순대금·선택한 결제완료 현금·신규자금을 분리한
  M1 전환안을 사용자가 검토. 실제 체결·adaptive 승격은 여전히 별도 승인
- 장기: 증거 축적 뒤 adaptive 승격 심사
- 선택: Claude Code 설치·구독 로그인이 준비되면 P47-E adapter 구현

Gemini 월정액은 공식 자동화·인증 지원이 확인되기 전 비활성이다. 공급자 변경은
전략 승격이나 실제 주문 권한을 바꾸지 않는다.

## P2 — 시간이 필요한 증거

### 7. 스마트 적립 v2

- 최소 252영업일 가격 이력
- 월말 가상결정 최소 12회
- 3/6/12개월 총수익률과 SGOV 초과수익
- 63일 변동성, 60일 상관
- no-lookahead, 비용, 회전율, 위험조정 성과

3/6/12개월 SGOV 초과 위험조정 점수, QLD 중복 제외, 1위 21%·2위 9%와 증거
관문은 Phase 49 그림자 엔진에 구현됐다. 최소 증거가 부족하면 모멘텀 몫은
`CASH_EQUIV`이며 실주문으로 승격하지 않는다.

M0/M1에서는 실주문과 연결하지 않는다.

### 8. 그림자·룰 관찰

- 그림자 최소 90관측
- 룰별 측정 에피소드 최소 5건
- B0/B1 대비 실제 룰 순기여
- 집행률과 미이행 원인

관문을 통과해도 자동 채택·폐기하지 않는다.

### 9. 승격 준비

- 목표·밴드 replay
- golden tests
- 주요 충돌 없음
- 월말 구조 준비 2회 연속
- `structure_ready`, `momentum_ready`, `execution_ready`
- 사용자 최종 승인
- QQQ 대비 성장·MDD·회복기간·비용·회전율의 수치 수용 기준 확정과 검증

모두 충족하기 전 `FULLY_LIVE`, `adaptive_live`, `orders_enabled=true`로 바꾸지 않는다.

현재 수치 수용 기준은 `UNSET`이다. 이 미결값은 현재 M1 수동 전환을 막지 않으며,
시스템이 임의 숫자로 보충하지 않는다.

### 9.1 영구 코어 구현체 교체 — 가이드 확정, 평가기 대기

`docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md`와 `CORE_REPLACEMENT_POLICY`에 역할 슬롯,
검토 계기, 후보 하드 게이트, 역할별 검사, 100점 비교, 그림자·승인·단계 전환 계약을
확정했다. 현행 티커·목표·밴드·주문 권한은 바꾸지 않았다.

후속 구현은 다음 순서다.

1. 기존 Phase 34 ARA와 월간 비히클 건강검사를 역할 ID 기준 단일 평가 패킷으로 결합
2. 후보 등록·공식 문서 기준일·입력 SHA·하드 게이트·면제 사유 저장
3. 126관측·2분기 그림자 비교와 점수 산출을 결정론적 엔진으로 구현
4. 포트폴리오/시스템 화면과 ASK에 현행·후보·미통과 관문·재심사일 표시
5. `APPROVAL_READY` 뒤에만 사용자 승인형 전환 plan 생성

평가기 구현 전까지 과거 `PORTFOLIO_TICKERS.fallback` 문자열은 비상 연구 출발점일
뿐 승인된 대체재가 아니다. 모델이 임의로 후보 점수·교체 수량을 만들지 않는다.

사용자가 요청한 후보 자산 탐색과 평가기 구현은 Phase 61 채권 레짐 작업과 섞지 않고
향후 과제로 유지한다.

### 9.2 채권 방어 레짐 — 계산·수집·화면·AI 연결 완료, 승격 증거 축적

Campbell·Pflueger·Viceira 공식 재현식의 90공통관측 beta, 완료 분기 후행 12분기
평균, 명목/실질/기대인플레 분해와 실질금리·MOVE 듀레이션 스트레스를
`bond_defense_overlay_v1` 연구 그림자로 구현했다. 수집 실패일은
`BOND_REGIME_DATA_READY=0`을 저장해 과거 성공값 재사용을 차단한다. 전략 화면과
DecisionPacket은 같은 판정과 연구 목표를 읽는다.

남은 승격 연구:

1. 공식 재현 workbook의 역사 시점과 계산값 자동 대조
2. 정적 v2 및 기존 corr63/MOVE 대비 비용 포함 walk-forward/OOS 검증
3. 252거래일 그림자와 서로 다른 인플레·디플레 에피소드 축적
4. 회전율·세금·MDD·회복기간·적립식 결과가 나빠지지 않는지 확인
5. 사용자 승인과 새 정책 버전으로만 실제 밴드에 승격

현재는 자동 승격·실주문·v2 목표 변경이 모두 금지다.

## P3 — 선택 정비

### 10. 실질 GDP 나우캐스트

2026-08-25 cadence health는 정상이며 현재 오류나 반복 수집 사유가 아니다. 선택
정비로 실제 성장 점수 소비처와 장기 원천 적합성을 확인한 뒤 필요할 때만 다음 중
하나를 선택한다.

- 공식 대체 원천으로 교체
- 정보성으로 격하
- 사용하지 않는다면 명시적 비활성

원천이 불명확한 값을 오늘 날짜로 덮어쓰지 않는다.

### 11. 관찰 경보

- RSSB 1년 SPY 상관 +0.961, 단기 3개월은 정상
- KMLM 1년 SPY 상관 +0.750, 단기 3개월은 음(-0.25)

장기 단일 경보만으로 매도하지 않는다. 분기 지속성과 Phase 34 역할 감사를 함께
본다.

### 12. 로컬 정리

- `logs/quarantine/check_move.py`는 Phase 86 조회에서 이미 없었다. 실제 남은 계약
  백업·비활성 스크립트와 역사 회귀 화면은 보존한다. 이번 작업의 파일 삭제는 없다.
- Claude/Gemini 웹검색: 각 1회 실제 호출과 출처 각주 확인
- CRWD 2026-07-16 매도는 2026-07-08 분할 기준점으로 USD 손익 +$99.24까지
  복구했다. 정확한 원화 손익·세금이 필요하면 증권사 기준 분할 후 4주 전체의
  원화 총취득원가를 기준점에 입력한다. 입력 전에는 원화 손익을 보류한다.
- 9월 10일 원가 대사: 기존 달러 평단은 취득원가라는 사용자 확인을 보존한다.
  CRWD 입력 평단은 과거 매수 가중평균의 분할 환산값과 센트 미만 차이로 부합한다.
  잔여 FIFO와의 차이를 입력 오류로 단정하거나 자동 수정하지 않는다. TMF 과거
  매도 수량 부족분도 확인 대상이다. 기존 초과매도 승인 15건은 세금 원가 복구가 아니다.
- 전체 health가 과거 worktree의 테스트용 가짜 파일도 유지보수 위험으로 집계한다.
  운영 루트 위험 파일과 구분해 보고하고 이름만 보고 사용자 파일을 삭제하지 않는다.
- 구환경 `venv-py313-broken-20260809`는 약 584.4 MiB이며 조회한 예약 수집·실행
  프로세스에서 사용하지 않았다. 복구 필요성·외부 수동 참조 확인 후 삭제 범위를 승인한다.
  최근 전체 pytest는 정상 종료했으므로 과거 종료 지연은 재발할 때만 별도 진단한다.

## 완료·보존 위치

| 계열 | 결론 | 상세 문서 |
|---|---|---|
| Phase 31~32 | DB 권위·쓰기 경계·lineage 완료 | `docs/PHASE31_*`, `docs/PHASE32_*` |
| Phase 33 | DHH 생산 승격 기각 | `docs/PHASE33_*` |
| Phase 34 | 자산 역할 감사 완료, 자동 변경 0 | `docs/PHASE34_*` |
| Phase 35~36 | 집행·ASK 게이트 완료 | `docs/PHASE35_*`, `docs/PHASE36_*` |
| Phase 38~40 | adaptive M0와 전환 제어 완료 | `docs/PHASE38_*`~`PHASE40_*` |
| Phase 41~44 | 운용 UI·성과·두 시간축 완료 | `docs/PHASE41_*`~`PHASE44_*` |
| Phase 45~47 | 현금 정합·단일입력 생산화, 공급자 중립 참모 설계 | 인수인계서 §8·§19, `docs/PHASE46_*`, `docs/PHASE47_*` |
| Phase 49 | adaptive 결정론적 그림자 실행 엔진·ASK 목적지 모의판정·위험 의미 모드 | `docs/PHASE49_ADAPTIVE_SHADOW_EXECUTION_ENGINE.md` |
| Phase 66 | 정책명·단계·종목·벤치마크·모델의 동적 정본 배선과 변이 회귀 감사 | `docs/PHASE66_DYNAMIC_POLICY_WIRING_AUDIT.md` |
| Phase 67 | 현금 사건 원장·브로커 잔고 감사·주문용 결제현금 경계 분리 | `docs/PHASE67_CASH_RECONCILIATION_EXECUTION_BOUNDARY.md` |
| Phase 68 | adaptive v2 생산 판단 전환·v5 역사 보관 | `docs/PHASE68_ADAPTIVE_PRODUCTION_TRANSITION.md` |
| Phase 69 | 어드바이저 일지 예산·현금 차단·Hard Cap 설명 정합 | `docs/PHASE69_ADVISOR_CONTEXT_INTEGRITY.md` |
| Phase 70 | 일지 계산 계속 기본계약·호출별 상태·위성 집중그룹 배선 | `docs/PHASE70_ADVISOR_DEFAULT_RESILIENCE.md` |
| Phase 71 | XNYS 완료 세션 신선도·일지 REDUCED·stale 중 구조판정 보존 | `docs/PHASE71_MARKET_SESSION_FRESHNESS.md` |
| Phase 72 | 성공 계획 신선도 증거·M1 정책 우선 재원·동일 plan 재원 비교 | `docs/PHASE72_ADVISOR_PLAN_EVIDENCE.md` |
| Phase 73 | 첫 문맥 전송 예산·compact/bootstrap 고정 세션·plan 단일 전송 | `docs/PHASE73_ADVISOR_TRANSPORT_BUDGET.md` |
| Phase 74 | 거래 직후 권위 포트폴리오 즉시 재발행·수집 저하 원천 가독성 | `docs/PHASE74_TRADE_PORTFOLIO_IMMEDIATE_SYNC.md` |
| Phase 75 | 활성 입력→DB→포트폴리오→정책→ASK 연결·거짓 성공·내비게이션 단일 정본 감사 | `docs/PHASE75_SYSTEM_CONNECTION_AUDIT.md` |
| Phase 76 | 인수인계 전체 본문·현재 DB·AI·동기화·새 창 재개 정보 완전성 감사 | `docs/PHASE76_HANDOVER_COMPLETENESS_AUDIT.md` |
| Phase 77 | 투자 목표·자료·신호·전략·전술·행동·검증·과최적화 위험을 독립 방법론 한 파일로 통합 | `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` |
| Phase 78 | Green 단일 확인 관찰, v2 고정 탄약 cycle/hash·보충 탄약 분리, v1/구전술 보관 권한, 위성 포함 나스닥 정책 프록시, FULLY_LIVE 수치 수용 관문 | `docs/PHASE78_STRATEGY_AUTHORITY_AMMO_AUDIT.md` |
| Phase 79 | 독립 투자 운용 헌장의 현재 정책·Hard Cap·현금·MAIN1 의미, v2 Green 위험노출 목표, adaptive 정책 행이 있는 수집 실경로를 재감사·교정 | `docs/PHASE79_INVESTMENT_METHODOLOGY_OPERATIONAL_ALIGNMENT.md` |
| Phase 80 | CASH 원장 USD를 실제 사용 가능·포트폴리오 현금의 단일 권위로 통합하고 한 금액·한 편집 경로로 단순화 | `docs/PHASE80_CASH_LEDGER_SINGLE_AUTHORITY.md` |
| Phase 81 | 현금 커밋 후 UI 실패를 저장·동기화 서비스와 버튼 회귀로 수정하고 검증되지 않은 백테스트를 활성 메뉴에서 격리 | `docs/PHASE81_RUNTIME_SAFETY_AND_BACKTEST_QUARANTINE.md` |
| Phase 82 | 위성 산업군·위험 태그 확장, WMT 종합·식료품 소매 권고, 추천 자동확정과 재검토 임시값의 거짓 확인 차단 | `docs/PHASE82_SATELLITE_TAXONOMY_EXPANSION.md` |
| Phase 83 | 실사용 감사 오류의 회계·입력·AI·수집·출처 경계 수정과 보수적 보류 | `docs/PHASE83_AUDIT_ERROR_FIXES.md` |
| Phase 84 | 실제 출처 추적·ASK 확인 입력·구독 점검기·도달 불가 코드 정리 | `docs/PHASE84_LINEAGE_INPUT_QA_CLEANUP.md` |
| Phase 85 | 평단 부정문 오탐·QQQ 완료 세션·차단 표시 교정 | `docs/PHASE85_ADVISOR_GUARD_AND_PRICE_FRESHNESS.md` |
| Phase 86 | 이익수익률·RSP/SPY 출처 연결·고정 기준월·정리 후보 확인 | `docs/PHASE86_SOURCE_LINEAGE_MAINTENANCE.md` |
| Phase 87 | 새 수집 검증·승인 WMT 확정·원가 대사·실전송 승인 경계·배포 인계 | `docs/PHASE87_APPROVED_OPERATIONS_VERIFICATION.md` |
| Phase 88 | 방법론·운영 경고·보유 근거 연결, 제한된 상태/출처 검사, 일지·거래·날짜·SHA 정합 | `docs/PHASE88_ADVISOR_EVIDENCE_INTEGRITY.md` |

과거 Phase 1~13의 흐름은 `docs/HISTORY_INDEX.md`에서 먼저 찾고, 정확한 구 문장이
필요할 때만 `docs/archive/HANDOVER_LEGACY_MANIFEST_v2026.07.19.md`가 봉인한 Git
원문을 읽는다. Phase 14~44는 역사 색인과 각 Phase 설계서가 연결한다. 이 파일에는
다시 실행해야 할 작업만 둔다.

## 다음 세션 시작 순서

1. `CLAUDE.md`
2. `chronos_handover_v2026.08.02.md`
3. 이 파일
4. `handover_sync.py --check`
5. `git status`
6. `health_check.py`
