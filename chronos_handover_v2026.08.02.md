# 크로노스 — 새 창용 전체 시스템 인수인계

### 2026-11-11 메리츠 API 결제 연결 개발

상세 `docs/BROKER_SETTLEMENT_IMPORT_20261111.md`. 별도 명세가 없으면 API에 보고된 실제 결제·USD
예수금 입출금을 사실로 사용하라는 사용자 원칙을 적용한다. 체결·예상 잔고만으로 결제를 추정하지 않는다.
저장 API 원문과 최신 정기 자료에서 4건의 실제 결제·차감·RP 결속을 확인했다. 수수료 0 USD의 선택 v16
기장·정정·취소·재시도와 PC/모바일 화면 갱신을 준비했다. 운영 적용·첫 저장·원격 동기화는 실제 실행으로
구분하며 자동 주문 OFF·UNSET·새 세대/생산 전환은 유지한다. 무인 최초 기장과 다른 현금 사건은 후속이다.

### 2026-11-11 증권사 API 기준 현재 자산과 거래

현재 보유·평가·현금 조회와 거래·현금 기본 목록은 메리츠·토스 수집본을 읽는다.
합산 현금은 원천 항목을 통화별로 더하며, 현재 USD 비중은 그 조회 합계로 계산한다.
11월 11일 09:27 KST 수집 성공과 11월 10일까지 발행한 대조본, PC 화면과 인증된 모바일 API를 확인했다.
예약은 매일 10:20 KST와 부팅 3분 뒤다. 현재 운영 DB는 v14이며 토스 배당용 v15는 선택 이관이다.
API 조회의 화면 반영은 원장 기장과 구분한다. 과거 세금·성과와 결제 예수금은 원장 및 결제·RP 근거가 필요하다.
다음 개발은 메리츠 실제 결제와 USD 차감·RP를 먼저 대조하고 확정된 사건 한 묶음의 기장·재시도·정정까지
검증하는 일이다. 계좌별 자료의 범위는 `docs/BROKER_LEDGER_SYNC_20261110.md`, 전체 잔여는
`docs/TODO_NEXT.md`, 새 채팅 붙여넣기 문장은 `docs/START_NEW_CHAT.md`를 따른다.
실제 잔고·보유 원문과 운영 확인서는 Git 밖의 보호된 로컬 기록에 있다.

### 2026-11-10 토스 배당 묶음의 원장 연결 준비

docs/BROKER_LEDGER_SYNC_20261110.md에 토스 결제 완료 USD 배당의 두 수집 회차 대조, 선택 이관
v15, 원장·출처·확인서의 원자적 저장 경로를 추가했다. 실제 적용은 검증된 결제일과 보호된
등록 및 기존 기록 대조를 요구한다. v14 운영 원장과 전체 증권사 무인 반영은 별도 상태다.

### 2026-11-10 증권사 원장 동기화 첫 묶음

docs/BROKER_LEDGER_SYNC_20261110.md에 동일 수집 회차의 계좌별 보유·현금 표시와 매매·배당·
입출금·환전·RP 등의 원장 반영 검토를 추가했다. 원천별 금액 종류와 중복·취소·확인 필요를
구분한다. 실제 금융 자동 반영은 결제·계좌별 사건 식별·기장 기준 및 지정 기록자의 검증 이후다.

### 2026-11-10 증권사 배당 대조와 실제 USB 복원

5년 거래 대조 화면에서 메리츠·토스의 배당 관측과 기존 원장의 USD 입금을 같은 읽기 전용 스냅샷으로
검토한다. 토스 보고 순액과 메리츠 통화·순액 미확인을 구분하며 같은 종목·일자도 가능한 후보로 표시한다.
기존 USB 키로 증권사 백업 243개 파일과 수집 5회차를 새 보호 폴더에 복호화해 검증했다.
Streamlit 기동, USB 및 SSD 관측은 개인 `20261110-attended-operations-a0fd9b22`의 확인서를 따른다.
결제·RP 근거, 다른 PC와 전체 복구 시간 실측, 실제 외부 정기 백업은 후속이다.

### 2026-11-10 과거 증권사 정정 재확인

docs/BROKER_ACCOUNT_COLLECTION_20261108.md의 과거 날짜 재확인 절차를 따른다. 최근 자동 재조회 범위 밖의
원천 하나를 지정해 검증한 5년 대조본과 새 증거를 날짜별로 비교한다. 완전한 0건과 부분·실패를 구분하고
변경·취소 근거는 검토 후보로 표시한다. 실제 조회와 운영 결과는 개인 증거를 따른다.

### 2026-11-09 증권사 외부 백업·알림 실행 준비

docs/BROKER_EXTERNAL_BACKUP_20261109.md에 전용 Drive 경로, 11:10 예약 설치, 동일 암호문 재개,
기존 개인 Telegram으로 보내는 별도 승인 경로를 추가했다. 실제 로그인·새 Drive 폴더·예약 등록·발송과
운영 반영은 개인 확인서를 따른다. 기존 DB 백업·Healthchecks와 별개이며 복구 USB 실측도 분리한다.

### 2026-11-09 증권사 전용 감시와 암호화 복구

docs/BROKER_ACCOUNT_COLLECTION_20261108.md의 증권사 감시·복구 계약을 따른다. 정기 감시에 수집 지연,
원천별 실패·공백과 대조본 발행 상태를 분리해 표시한다. 5년 원본·검증된 수집 회차·최신 대조본을
별도 age 묶음으로 검증하고 새 보호 경로에 복원한다. 실제 로컬 적용·복원 결과는 개인 증거가 정본이다.
증권사 외부 알림, 정기 외부 백업 및 새 호스트 인증은 별도 범위다.

### 2026-11-09 증권사 5년 대조표 정기 갱신

docs/BROKER_ACCOUNT_COLLECTION_20261108.md의 5년 갱신 계약을 따른다. 보호한 최초 5년 원본에서
새 정기 자료까지 일자 단위로 연결하고, 동일 관측의 개수와 정정·취소 근거를 보존한다. 정기 작업은
검증한 별도 대조본을 발행하고 거래 화면은 명시 읽기에서 현 원장과 대조한다. 운영 적용과 첫 실행은
개인 결과로 확인한다. 원장 기록·원천별 장애 알림·증권사 증거 암호화 복구는 별도 범위다.

### 2026-11-09 증권사 수집 재개·최근 자료 화면

docs/BROKER_ACCOUNT_COLLECTION_20261108.md에 부팅 트리거의 검토된 변경 경로, Windows 종료 시 잠금
정리, 최대 3회차 공백 복구와 최근 날짜 재확인, 조회량 초과 구간의 분할을 추가했다. 포트폴리오의
명시 버튼으로 정기 자료와 원천별 완료일을 읽는다. 운영 반영·부팅 실측은 실행 증거를 따른다.
5년 대조 갱신·금융 원장·전용 감시 및 암호화 복구는 별도로 검토한다.

### 2026-11-08 메리츠·토스 환전·거래 대조와 정기 수집

상세 docs/BROKER_FX_READONLY_20261108.md. 명시 기간의 메리츠 환전 거래·토스의 통화별 환전 행을
별도 개인 증거로 보존한다. 토스 양쪽 통화와 과거 환전·USD 매수 관계는 원천 연결 근거를 검토한다.
실제 조회·원격 반영은 새 실행 증거로 확인한다. 기록 명령, 자동 소비와 예약은 별도 범위다.
docs/BROKER_ACCOUNT_COLLECTION_20261108.md는 보호된 구간 읽기·거래/배당/현금 관측의 대조와
원천별 완료일의 증거 결속을 설명한다. 직전 승인 `ca7462e` 반영 결과와 새 개발 상태는 개인 증거를 대조한다.

### 2026-11-07 native AAII 원본·증권사 후보 검토

상세 docs/NATIVE_SOURCE_AND_BROKER_CANDIDATES_20261107.md. 고정 xlrd와 명시 BIFF8 schema에서
원본 바이트·Reported Date·셀 정밀도/품질을 보존하고 버튼으로만 검토한다. 최신 미해석은 이전 값으로 대체하지 않는다.
원문 결속과 읽기 장부에서 기록 후보를 만들되 유사 기록을 확정 중복으로 삼거나 실제 금융 command를 실행하지 않는다.
원장·시작점·현금·전략·주문·예약은 유지한다. 전체 검사·원본/후보 실측·반영 승인 상태는 private
`20261107-autonomous-ingest-c1e6a9d4`를 따른다. 선행 `17f6ef9`의 운영/원격 승인 대기도 별도로 유지한다.

### 2026-11-06 증권사 기간 근거·명시 대조 화면

상세 docs/BROKER_HISTORY_REVIEW_20261106.md. 지정 메리츠 GET 기간 주문/거래/상세와 개인 원문/외부 pin,
최신 시도의 실패/진행 상태, 명시 버튼의 계좌별 수량·현금 종류·조사 범위를 연결했다.
실제 schema 차이·넓은 기간의 상한·최근 구간을 구분한다. 기존 시작점 이전 누락 확인은 별도 보관하며
원장·시작점 v1·실제 BAC/배당·현금은 변경하지 않는다. RP/결제 예정/예상 잔고를 혼동하지 않는다.
새 AAII XLS 원본의 Reported Date/정밀도·과거 결손과 기존 native 미지원을 확인했고 폼을 종료하지 않았다.
동석 화면·전체 검사·반영 상태는 private `20261106-broker-history-8c9f17a2` 최종 결과를 따른다.

### 2026-11-06 메리츠·토스 실제 조회 연결

상세 docs/BROKER_READONLY_CONNECTION_20261106.md. 보호된 로컬 키 입력·DPAPI/ACL 검사와 두 증권사의
실제 지정 GET 조회를 완료했다. 사용자는 두 API가 전체 추적 계좌를 포함하고 수량 차이가 실제와 맞는다고 확인했다.
기존 금융 상태/시작점·설정·v14를 보존했으며 계좌 원문/키는 Git·인계 미러에 포함하지 않는다.
과거 FIFO 오류·결제 현금/기간 거래 미인증을 유지하고 원장 정정·새 예약/수집·Streamlit 화면 연결은 후속이다.
입력창 실패/숨김 문제의 보완과 실측·전체 소스 검사·반영 상태는 private
`20261106-broker-connect-4e6d9b20` 최종 결과를 따른다. 원격 동기화를 완료로 간주하지 않는다.

### 2026-11-06 부재 중 배당 초안·모래시계 조회 오류 보류·등록 작업폴더 검토

상세 docs/AUTONOMOUS_GUARDS_AND_PREPARATION_20261106.md. 기존 배당 기록의 명시 선택/재검증으로
알려진 사실만 빈 사건 초안에 채운다. 수급권일·미확인 세금/총액과 확인은 자동 확정하지 않는다.
별도 QQQ 60/120세션 원천 조건 연구를 추가했고 가격 basis·실제 보유 자격/집행/OOS 인증은 구분한다.
모래시계 DB 조회 실패를 정상 0으로 삼던 경로를 반례 후 기존 판단/저장 보류로 연결했다.
정상·빈행·일별/주간 해제 의미를 바꾸지 않았으며 그 문서 차이는 추가 설계 대상으로 남긴다.
실제 등록 worktree metadata 검토는 외부 filter 실행 경계를 보강한 별도 유한 도구로 수행한다.
첫 partial 재고는 보존하고 실제 네 고정 등록 보관 위치와 정상 빈 worktreeConfig 처리를 보완했다.
최종 실제 metadata 범위/미확인은 같은 private 묶음의 `w13-final`과 최종 결과를 따른다.
새 전체 소스 검사·실제 반영/운영 보존·동기화와 남은 범위는 private
`20261106-autonomous-8c47e2a1`의 FINAL_RESULT/manifest를 따른다. 파일 부재를 완료로 추정하지 않는다.
원장/시작점·설정·주문/UNSET·세대/승격 경계와 SSD/물리 복구·원본 네 지표 대기는 유지한다.

### 2026-11-05 부재 중 독립 후속·정본 SKEW 제한 전달 수정

상세 docs/AUTONOMOUS_EVIDENCE_FOLLOWUP_20261105.md. 사건/실제 비용·수급권/결제와 원장·확인서의
구조화 검토를 추가하고 변경/재조회 실패·중복을 차단했다. 실제 금융 저장/성과 자동 추적은 아니다.
기존 6개 코어에 선언 판단시각 SKEW 연구 reference를 연결했다. 전 원천/전술/OOS·생산 인증은 아니다.
정본이 요구한 기존 SKEW 감속 단독 QLD 신규매수 차단 전달 누락은 합성 반례 후 공통 controls에서 수정했다.
정책 수치·방법론/UNSET·생산 단계/주문·새 세대는 그대로다. 현재 계좌의 실제 오주문 증거는 아니다.
기존 원천의 새 snapshot 대조·정적 사용처/복구 closure 도구를 추가했고 실제 삭제 인증은 0이다.
새 전체 소스 검증·실제 반영/현재 읽기·원격 동기화와 미확인은 private
`20261105-autonomous-independent-6d8a52f1`의 FINAL_RESULT/manifest를 따른다.
기존 BAC/배당·시작점/USB 완료와 SSD 절전 실패·다른 PC/전체 복구·원본4지표/OOS 경계는 유지한다.

### 2026-11-05 동석 실측·확인한 시작점과 후속 자료 준비

상세 docs/ACCOUNT_FOLLOWUP_PREPARATION_20261105.md. 실제 BAC/연결 현금·두 배당 저장과 세 기록의 파생 갱신,
11/4 마감의 사용자 확인 시작점 버전 1 보관·실제 Streamlit 표시/정상 cloud 백업 대조를 완료했다.
개인 금액·확인서 원문은 private `20261105-attended-20min-9e34ac80`의 동결 FINAL_RESULT/manifest가 정본이다.
USB 안전 제거·물리 분리는 완료다. S3 절전은 복귀 시 SSD 장치/D: 이탈로 실패했고 사용자 다시 시작으로 복구했다.
자동 서버/백업 재기동·현재 복구와 절전 원인 해결을 구분한다. firmware/전원 설정 변경·재시험은 하지 않았다.
기존 순수 로그아웃은 보류이며 다른 PC·전체 RPO/RTO는 미검증이다.
명시 읽기의 새 후속 후보 준비는 기존 가격/원장/확인서를 결속하며 누락·충돌·새 기록을 보류한다.
사건 없는 구간도 자동 확정하지 않고, 다음 완료 세션이 없으면 실제 성과를 만들지 않는다.
새 소스 전체 검증·화면/최종 동기화는 private `20261105-account-followup-preparation-13f2a9d6`을 따른다.
아래 과거 금융 사실/시작점·USB 미확정을 현재 대기로 사용하지 않는다. 네 원본 지표·OOS·UNSET/주문 경계는 유지한다.

### 2026-11-05 원천 공개·주간 상태와 계좌 구간 연결

상세 docs/SOURCE_ACCOUNT_STREAM_REPLAY_20261105.md. 기존 단일 500판단/결과·지표/방법론 수치를 유지하며,
별도 연구 스트림에서 원천 가용 이벤트/vintage·UNKNOWN/지속·해제·cursor와 계좌 상태를 구간 사이에 연결한다.
정확 Friday·신선도/자료 보류·broader gate를 유지하고 여섯 코어 항목만 파생한다. 전체 전술 원천 인증은 아니다.
변경 전 합성 hash·분할/미래 독립성·501 경로·외부 pin 재개와 private 파일 보호를 검증한다.
새 소스 전체 검사·합성 CLI 재생·동기화/현재 읽기는 private
D:\chronos-data\record-rehearsals\20261105-source-signal-stream-72de3a19의 FINAL_RESULT.json/manifest.json이 정본이다.
앞 W08 9a085ef는 590 compile/3916 passed·합성100k frozen 전체 재생 82.33초와 master/GitHub/Drive 일치를 확인했다.
실제 BAC/배당·시작점/4원본 지표·전체 원천/실 ETF·실제 관측/OOS·물리 시험·UNSET/삭제 경계는 그대로 남는다.

### 2026-11-05 불변 사본 대량 재생 검사·추가 독립 후속

상세 docs/OFFLINE_GENERATION_CAPACITY_AUDIT_20261105.md. 운영/retired 경로를 거절하고 별도 source SHA·
manifest·외부 pin·plan을 결속한 새 사본에서 frozen 전체 사건 재생을 수행한다. 디스크 prefix/cursor 생략은 없다.
운영 read8/write3·기존 archive30초는 그대로이며 명시 오프라인 사본 작업만 별도 유한 예산이다.
100k 합성 검사·실제 시간/bytes·소스 전체 검증과 최종 동기화는 새 private
D:\chronos-data\record-rehearsals\20261105-generation-capacity-f4d8c5b1의 FINAL_RESULT.json/manifest.json을 따른다.
이전 a3c41a5 성과 묶음은 587 compile/3887 passed·실제 화면·master/GitHub/Drive 반영을 완료했다.
실제 원장/기록자 성능·유효 관측·새 세대/승격·주문은 이 사본 시험으로 인증하지 않는다.

### 2026-11-05 시작점 이후 성과 검토 연결·사용자 부재 중 후속

상세 docs/DECLARED_ACCOUNT_PERIOD_REPORT_20261105.md. 보관한 특정 시작점 버전/원래 receipt 또는 검토 파일을
이후 선언 사건·가격과 결속해 USD 연결 수익률·금액가중 수익률·종목별 기간 달러 손익과 선택 QQQ 경로를 검토한다.
미확인·입력 변경·미래/공백·가격/비용/결제 누락을 추정하지 않는다. FIFO/실계좌 인증·자동 추적/원장 정상화는 아니다.
실제 BAC/배당·시작 잔고는 미확정으로 보존하고 사용자 판단/PC 실측 항목은 private 목록으로 모은다.
최종 source 검증·실제 화면/GitHub/Drive와 현재 상태는 새 private
D:\chronos-data\record-rehearsals\20261105-performance-followup-4c81d6e2의 FINAL_RESULT.json/AUTONOMOUS_RESULT.md/manifest.json을 따른다.
이전 20261104-autonomous-followup-9fdc1a63의 최종·실패/연구·복구/과거 hash는 보존한다.

### 2026-11-05 자동 지표 날짜 보완·최종 통합

상세 docs/INDICATOR_OBSERVATION_DISPLAY_20261105.md. 입력 센터 자동 4지표의 관측월·기록된 확보 시각·
DB 반영일을 나눠 표시하며 같은 날짜/키의 meta만 읽는다. 모르는 날짜는 현재/반영일로 바꾸지 않는다.
값·임계·생산 소비/신선도·예약/수집은 그대로이며 실제 표시·배포와 이번 새 source 전체 검증은 최종 receipt로 확인한다.
W11 묶음 8d0d6fb는 576 compile/3835 non-live를 통과했다. ZIP 확보 실패는 빈 AssertionError여서
어느 보호 조건에서 중단됐는지 미확인이다. magic 검사 실패/파일 형식 불일치나 GET 본문을 단정하지 않는다.
11/5 후속 Range에서 공개 297MB ZIP의 목록과 설명/계산 코드 네 파일만 확인·보존했다. 실행/raw 일별 재현은 하지 않았다.
공식 Stata 달력 90일 창과 현재 공통 관측 90개의 차이를 확인했다. 전체 ZIP hash/실자료 사용권 인증은 없다.
private FINAL_RESULT.json/AUTONOMOUS_RESULT.md/manifest.json을 최신 실제 결과로 읽고 앞 단계 finalization.json은 보존한다.

### 2026-11-05 부재 중 계속 — 코어 후보 근거 검사·채권 원본 대조

docs/CORE_CANDIDATE_EVIDENCE_REVIEW_20261105.md와 docs/BOND_SOURCE_REVIEW_20261105.md를 따른다.
W11은 원본 bytes/시각·정본 필수조건의 선언 검토이며 자동 세부 채점/순위/실제 후보 등록·승인으로 연결하지 않는다.
W12 공식 workbook 내부 1,213개 MA 대조와 기존 proxy의 차이를 확인했고 exact daily 재현 관문은 미통과다.
앞 b154ec0/08fcf6e 묶음은 master/GitHub/Drive 반영과 runtime/화면·READY를 확인했다. 이 묶음은 별도 새 receipt로 검증한다.
11/4 수집 경고의 실제 원인은 과거 거품 자료의 관측일 근거 부족이며 8월 anchor의 당시 run도 날짜 미확인이었다.
이는 당시 읽기 snapshot이다. 날짜 추정/경고 숨김·재수집·실제 금융 저장·새 세대/주문·물리 시험은 하지 않는다.
최종 정본은 D:\chronos-data\record-rehearsals\20261104-autonomous-followup-9fdc1a63의
FINAL_RESULT.json/AUTONOMOUS_RESULT.md/manifest.json이며 기존 finalization.json은 앞 두 묶음 시점 증거로 보존한다.

### 2026-11-04 제공 입력 분할 재생·실제 운영 후속

상세 docs/ACCOUNT_STREAM_REPLAY_20261104.md. 기존 단일 재생의 상한/결과를 보존하며 회계·FIFO·현금·미결제·
보류 주문·고정 탄약/기어·성과/prefix를 구간 사이에 이어받는 별도 연구 계약을 추가했다. raw 전술 원천/latch 재구성은 남는다.
P1 b154ec0의 570 compile/3766 non-live와 master/GitHub/Drive, 새 runtime/실제 화면, 복귀 event만 추가한
BACKUP/MONITOR 정의를 확인했다. 실제 절전·로그아웃/폰 시험·금융 저장·새 세대/주문은 하지 않았다.
최신 실제 결과는 private `20261104-autonomous-followup-9fdc1a63`의 단계별 result/manifest로 대조한다.
본 묶음 source 검증/원격 반영은 별도 새 receipt·Git/sync가 정본이다. 아래 옛 예정/미적용을 현재값으로 읽지 않는다.

### 2026-11-04 부재 중 독립 후속

최신 독립 후속은 docs/AUTONOMOUS_FOLLOWUP_20261104.md와 docs/TODO_NEXT.md 맨 위를 따른다.
Streamlit 다른 기록 경로·시작점 후보 보관/선언 USD 금액가중 수익률·안전한 서버 재시작·v14 새 host 복구 계획을 추가했다.
실제 적용·예약·화면·원격 일치는 새 private `20261104-autonomous-followup-9fdc1a63`의 최종 결과로 확인한다.
BAC/배당/시작 잔고 실제 저장·네 수동 지표 원본 자동화·연구/생산 승격·물리 복구 인증은 구분한다.
아래 옛 개발/적용 대기는 해당 시점 기록이다. retired G: DB 재연결·가짜 금융 사실·삭제·새 세대/주문은 실행하지 않는다.

### 2026-11-04 코드 반영·원격 동기화 승인과 실제 결과 위치

사용자가 직전 복구 작업 시작과 원격 동기화를 승인했다. 상세 docs/APPROVED_STREAMLIT_ROLLOUT_20261104.md.
546ccb4부터 17f1a91까지의 기존 12개 커밋과 이번 인계를 검증하고 master --ff-only → GitHub push → Drive 반영/검사를 수행한다.
서버/Streamlit에는 같은 정본 코드를 실행 적용하며, 운영 설정/다섯 예약 정의·전략/주문·수동 4지표의 의미는 유지한다.
실제 적용과 저장 여부의 최종 정본은 D:\chronos-data\record-rehearsals\20261104-streamlit-release-7eac2c91의
RELEASE_RESULT.md·finalization.json·manifest.json이다. completed와 실제 Git/runtime을 확인하며 파일 부재를 완료로 추정하지 않는다.
실제 거래 대상·배당 사실은 사용자 확인 값만 한 번 기록한다. 아래 11/03 ‘미적용’은 당시 개발 상태다.

### 2026-11-03 Streamlit 매매 정정·배당 복구 — 운영 미적용

상세 docs/STREAMLIT_RECORDING_REPAIR_20261103.md. 사용자 readonly 오류에 따라 두 입력 복구를 우선했다.
API_ONLY/조회 전용 경계는 유지하고 명시 클릭을 본인 HTTPS 공통 기록 서버로 연결한다. 대상 hash/원장 token·
미리보기/별도 확인·원자 감사/receipt와 300초 cloud ACK를 재사용한다. 수량만 수정하면 기존 금액/현금을 보존한다.
실제 현금 변경은 기존 leg별 명시 선택이며, 배당의 미확인 세전/원천세를 0으로 만들지 않는다.
보호된 로컬 요청 파일로 응답 유실/앱 재시작에도 같은 ID를 복구하며 저장 완료와 계산 반영 대기를 구분한다.
격리 합성/Streamlit 이벤트·공통 API 회귀와 전체 검증은 source receipt를 따른다. 실제 HTTPS health/config 일치/당시 READY는
읽기 확인이며 새 기능의 운영 적용 인증이 아니다. 실제 BAC 행/배당 사실은 미확정이며 원장은 조회·변경하지 않았다.
master/원격·서버/Streamlit 적용 후 실제 확정 사실을 한 번 기록·대조하는 단계가 남는다. 설정/예약/알림·전략/주문은 유지한다.

### 2026-11-02 W06 시작 잔고 후보 검토 — 실제 저장/성과 미연결

상세 docs/ACCOUNT_STARTPOINT_REVIEW_20261102.md. 과거 원본 없음 답변을 유지하고, 확인 가능한
기준일부터 사용할 달러 보유/현금/미결제·동일일 종가의 선언 후보를 검토한다. 기존 USD 검증/평가를 재사용한다.
미확인을 0으로 바꾸지 않으며 사용자 확인 전에는 NAV/초기 장부를 만들지 않는다. 새 화면·CLI는 후보 검토/다운로드만 한다.
세금 기준점/원장·운영 DB는 읽거나 바꾸지 않았으며 모든 시험 잔고는 합성이다. 실제 추적·수익률 계산은 시작하지 않았다.
원본 진위·과거 원금/성과·신선도 UNSET·네 수동 폼 종료와 운영 저장/계산 연결은 별도 후속이다.
새 수집·설정/예약/알림·전략/세대·주문·master/원격 반영은 실행하지 않는다. 과거 증거/hash는 보존한다.

### 2026-11-02 W07 실제 한 세션 확보·복수 receipt 대조 — 운영 미연결

상세 docs/MULTI_RECEIPT_PRICE_REVIEW_20261102.md. 09:01 KST QQQ 10/21 한 세션 실제 확보와
독립 읽기 검증은 완료했다. 원래 295세션과 합쳐 재다운로드하지 않고 출처별 receipt/hash/시각을 보존한다.
새 pure bytes 검사와 오프라인 reader/CLI는 snapshot 시각과 연구 읽기 시각을 분리한다.
동일/상이한 복수 관측을 그대로 남기며 최신/가까운 값을 고르지 않는다. 실제 성과/원장 소비는 미연결이다.
기존 05:49 snapshot의 164 공백 모두에 후보가 있으나 운영 날짜·가격/충돌을 해소한 결과는 아니다.
운영 DB 재조회/입력·추가 수집·설정/예약/알림·UNSET/전략/세대·주문·master/원격 반영은 하지 않았다.
개인 실제 확보/새 오프라인 증거와 과거 모의/실패/소스·파일 hash를 보존한다. 아래 확보 전은 당시 기록이다.

### 2026-11-02 W07 과거 한 세션 QQQ 수집 도구 — 실제 확보 전

상세 docs/SINGLE_SESSION_RESEARCH_EVIDENCE_20261102.md. 실제 시각의 과거 하루 계획과
명시 옵션·SDK 반환 프레임/선택 metadata·정규화/해시 receipt를 보존하는 별도 도구를 추가했다.
정확한 저장 계획 SHA·기한/버전/root·worker 30초/재시도 0회·중복 차단/실패 보존을 검증한다.
모의 자료/별도 프로세스 검증이며 실제 다운로드·운영 DB 재조회/입력·배포는 미실행이다.
기존 v1/295세션 파일·생산 수집/판정은 유지한다. HTTP 원문/원본 진위·과거 공개 인증은 아니다.
다음 실제 확보 후보는 10/21 한 세션이다. 163일 재수집·75행 날짜/4일 충돌 보정은 하지 않는다.
개인 계획/모의 증거와 과거 파일/hash를 보존하며 master/원격 반영은 실제 Git/sync로 확인한다.

### 2026-11-01 W07 원천·가격/기존 연구 후보 대조 — 운영 미반영

상세 docs/SOURCE_QUALITY_AND_PRICE_CANDIDATES_20261101.md. 기존 날짜 분류·수집 연결·QQQ receipt 검증을
재사용한 순수 세션/행 대조와 명시 RO CLI를 구현했다. 후보의 존재/정확·반올림 일치와 원본 인증을 구분한다.
20:22 KST SSD/v14 RO의 QQQ 204행/미확인 날짜 75행·충돌 4일, 완료 10/30의 1년 공백 164일을 확인했다.
163공백은 기존 소급 후보가 있고 10/21은 후보도 없다. 원래 날짜·가격·충돌은 그대로다.
NFCI/Indeed/HY 완료 run 연결은 upstream 값·공개/vintage·소비 신선도 인증이 아니다.
새 수집/백필·정정·신선도 UNSET/생산 기준·DB/설정/예약/알림·주문·master/원격 배포는 변경하지 않았다.
개인 원문/최초·최종 동결 소스/결과와 과거 증거/hash는 보존한다.

### 2026-11-01 W04 원문 입력 보조·W06 원본 없음 — 운영 미배포

상세 docs/MONTHLY_SOURCE_INPUT_ASSISTANCE_20261101.md. ISM·FMS 명시 선택 텍스트의
기간/단위·현재값·발췌 hash 검토와 PC·모바일 입력 보조, Streamlit 순수 검토를 구현했다.
사용자 확인 뒤 기존 입력란에 적용하며 저장은 기존 CAS/ACK/감사·receipt를 따른다.
무인 원본 공급·실제 자연 발표 대조·자동 소비/네 수동 폼 종료는 남는다.
최신 사용자 답변은 증권사 실제 입출금·초기 잔고 별도 원본 없음이다. 같은 보관 질문/검색을 반복하지 않는다.
과거 전체 계좌 성과는 미검증·보류이며 향후 확인 가능한 실제 기준일부터 기록하는 기능이 후속 방향이다.
추정 초기 자본·가짜 기준점은 만들지 않았다. 개인 증거/과거 hash는 보존한다.
전체 검증·로컬 커밋과 실제 운영 적용을 구분한다. master/push/Drive·운영 DB/수집/예약/알림·주문은 유지한다.

### 2026-10-30 W06 자본 출처·QQQ 원장 대조 — 운영 미연결

상세 docs/FUNDING_ORIGIN_AND_QQQ_COMPARISON_20261030.md. 130행의 역산 메모와
과거 Git literal 242행/현재 240행 일치를 확인했지만 실제 외부 입금·초기 자본·생성기 실행 인증은 아니다.
5행 표식 충돌·원본/초기 기준점은 미확인이다. 과거 코드를 실행/작업 트리 복원하거나 원장을 고치지 않았다.
같은 자본·입출금 순서·평가일의 QQQ+현금 선언 경로 비교를 추가했다. 매수보유/같은 비용/계좌 성과 인증은 false다.
실제 입출금·초기 보유/현금·비용/배당/가격 원본 대사가 남아 운영 coverage는 BLOCKED다.
종결 원가 상담·전략/UNSET/세대·주문·운영 DB/예약/수집/알림·master/원격 배포는 유지한다.

### 2026-10-30 W06 후속 — 현금 검토/순수 USD 재생·운영 미연결

상세 docs/USD_ACCOUNT_REPLAY_20261030.md. 기존 레거시 regex를 공통 사용해 실제 135행의
표식 미확인 130/충돌 5를 확인했다. 원화 금액·날짜 대조로 역할을 확정하지 못해 정상화/원장 수정은 없다.
초기 잔고·실제 비용·명시 결제·미수금·배당 원천징수·분할·일말 흐름의 순수 USD 계산기와
오프라인 CLI/합성 예시를 구현했다. 실제 계좌 수익률·원본 진위 인증은 아니며 운영 coverage는 BLOCKED다.
기존 원본의 초기 자본/현금 출처·비용/배당/가격 대사, 동일 조건 QQQ·IRR/KRW/FIFO 기여가 남는다.
운영 DB/수집/예약/알림·전략/UNSET/세대·주문·master/원격 배포는 변경하지 않았다.

### 2026-10-30 W06/W07 첫 묶음 — 성과 근거 점검/운영 미배포

상세 docs/ACCOUNT_PERFORMANCE_COVERAGE_20261030.md. 같은 RO snapshot의 투영 자료로 metric별
요구 근거·legacy 현금·기준점·가격일 재고를 점검하고 Streamlit·API/모바일·상담에 연결했다.
계좌 전체 TWR/MWR·동일 입출금 QQQ·KRW·기여는 BLOCKED다. 기존 참고 성과는 유지한다.
실제 미분류 현금/가격일 미확인·충돌은 원본 대사 전이며 원장·날짜를 추정 수정하지 않았다.
W07 기존 수집 연결/QQQ inventory도 재확인했지만 freshness UNSET·원본/vintage 미검증을 유지한다.
다음은 현금 분류 제안·초기 잔고/비용/기업행사 입력 계약과 순수 USD 재생이다.
운영 DB/설정/수집/예약/알림·생산 권한/주문·master/원격 배포는 변경하지 않았다.

### 2026-10-30 IA3 실제 원본 부분 대조 — 접근 차단

상세 docs/AAII_SOURCE_REVIEW_20261030.md. PC 공식 결과 페이지/Excel 각 1회는 HTTP 403이었다.
웹 참고 4주와 readonly 수동 5건을 대조하고 기간/반올림 혼동을 막는 참고 검토 모듈을 구현했다.
허용 무인 원본·원래 정밀도·기존 조사기간/자연 발표 대조가 남아 네 폼/MANUAL을 유지한다.
운영 DB/설정/예약·자동 소비·주문·원격 배포는 변경하지 않았다. private 증거/과거 hash는 보존한다.

### 2026-10-30 W04/IA2 후보 기반 — 운영 미전환

중앙 지표 사전·기존 네 수동 키 공통 읽기·AAII 순수 파서/명시 worker·private 후보 검증을 구현했다.
상세 docs/MACRO_CANDIDATE_FOUNDATION_20261030.md. 네 항목은 MANUAL, 임금은 기존 FRED 자동 경로다.
실제 새 worker 수집·DB 발행·후보 운영 대조·자동 primary·폼 종료·배포는 미실행이다.
공개 표의 연도/기간/발표 시각 미확인을 추측하지 않는다. 다음 IA3/IA4는 docs/TODO_NEXT.md를 따른다.

### 2026-10-30 첫 개발 묶음 — 운영 적용과 구분

W01 복귀 trigger/점검·갱신과 W02 대용량 profile/불명 원격 대조를 구현했다.
상세 docs/PLATFORM_RESUME_AND_LARGE_TRANSFER_20261030.md, 조사는 docs/LEGACY_DEPENDENCY_INVENTORY_20261030.md.
예약·전원·DB/수집·실자료 전송·삭제·원격 배포는 미실행이다. 기존 운영은 아래 10/28 인계를 따른다.
실제 resume·전체 복구·지표 자동화/폼 종료와 다른 잔여는 docs/TODO_NEXT.md의 통합 설계를 따른다.
검증·커밋·동기화는 실제 Git/receipt로 재확인하며 이 문장만으로 운영 반영을 주장하지 않는다.

### 최신 운영·새 개발 채팅 인계 (2026-10-28)

상세 정본 docs/PLATFORM_HANDOVER_20261028.md, 새 채팅 시작문 docs/START_NEW_CHAT.md를 먼저 따른다.
운영 DB는 D:\chronos-data\db\chronos.db/v14, host PRODUCTION/PRIMARY/API_ONLY,
server schema 2/금융 기록 ON이다. PC·삼성은 같은 개인 HTTPS 앱을 사용하며 자동 주문 OFF다.
구 G: DB는 보존/retired다. 완료한 SSD 이전/이관·금융 활성화를 다시 하지 않는다.
기존 LOCAL SERVICE 운영 5개와 정기 cloud 백업·감시/Telegram을 유지한다.

Healthchecks 1분 주기/3분 유예와 공식 봇 개인 연결 및 실제 신호 중단/복구의 DOWN/UP 폰 수신을 완료했다.
기존 봇/수신자·전송 이력은 보존했다. 같은 계정/봇 연결을 다시 요청하지 않는다.
기존 Advisor 프로젝트의 새 상담 채팅에서 RO 도구 14개 노출/설정 일치만 확인했고 투자 자료·DB 호출은 하지 않았다.
현재 설정·이력/작업 정의를 포함한 1,922파일의 암호화 Drive 왕복/USB 키 복원을 완료했다.
이는 같은 PC 선택 자료 복원이며 전체 5분/1시간·다른 물리 PC 인증이 아니다.

14:07 실제 다시 시작 → 14:08 OS/LOCAL SERVICE 서버 자동 기동 → 14:09 첫 사용자 로그인,
복귀 후 삼성 브리핑·기록 메뉴 정상을 확인했다. 서버/백업 사본은 로그인 전, 첫 cloud ACK는 로그인 직후다.
사전 30분/90표본은 실제 동작 전에 끝났고 사용자 부재 0이므로 로그아웃 성공 증거로 쓰지 않는다.
사용자는 오늘 재부팅 확인으로 마무리를 선택했다. 순수 로그아웃은 보류하며 임시 관측/복구 guard는 Disabled다.
USB 물리 분리와 실제 새 금융 사실 저장 확인은 남는다. 시험용 운영 원장 입력으로 대체하지 않는다.

개인 증거는 D:\chronos-data\record-rehearsals\20261028-pc-verification 및 20261028-monitor-recovery다.
GitHub만으로 개인 자료·인증/키가 복원된다고 안내하지 않는다. 과거 ZIP/capsule/source-at-capture/hash는 보존한다.
다음 개발은 대용량 전송 정식 profile/안전 진단·불명 원격 대조와 구 코드 사용처/삭제 후보 조사다.
일회성 1Mi/idle 120초/600초 상한의 성공을 정식 기본 도구가 이미 개선된 것으로 표현하지 않는다.
전략·UNSET/새 세대·주문 권한은 유지한다. 아래 옛 OFF·계정 없음·승인 대기는 당시 기록이다.
이번 문서의 최종 검증·로컬 반영·원격 동기화 상태는 실제 receipt와 sync 결과를 따른다.

### 금융 기록·정기 알림 승인 적용 (2026-10-27)

사용자는 남은 운영 적용을 승인했고 Google Drive 동기화 승인은 해당 GitHub push와 Drive 반영까지 한 세트라고 명확히 했다.
20213ae의 승인 GitHub/Drive 동기화는 완료했다. 같은 작업에서 GitHub 승인을 다시 묻지 않는다.
LOCAL SERVICE의 정기 Telegram을 켰고 실제 한정 backup 중단/300초 경과의 운영 gate 503·새 ACK 후 복구,
장애/복구 provider 전송을 확인했다. 명시 복구 guard를 먼저 준비했고 검증 후 두 guard는 Disabled로 보존한다.
server schema 2/writes_enabled=true와 기존 SERVER 재시작·실행 식별/본인 HTTPS/v14/ACK READY를 확인했다.
사용자가 삼성폰 기록 화면 정상을 확인했다. 실제 저장할 사실은 없어서 가짜 기록·금융 POST를 하지 않았다.
자동 주문/새 세대·전략 수치/UNSET은 유지한다. 이전 금융 저장·정기 알림 OFF는 해당 시점의 기록이다.
상세 `docs/PLATFORM_APPROVED_OPERATIONS.md`. 새 private 복구 묶음/암호화·클라우드 왕복 결과는 개인 receipt를 따른다.
외부 감시 계정 없음/자동 브라우저 미연결과 실제 로그아웃은 사용자 선택으로 다음 PC 접속 때 연결·검증한다.
실제 삼성 저장/전체 5분·1시간 인증·새 물리 PC 복구는 남는다. 이번 새 문서 변경의 원격 상태는 sync 결과를 따른다.

### 실제 재부팅·첫 수집 확인과 격리 기록 리허설 (2026-10-27)

8309873의 승인 GitHub·Drive 동기화는 완료됐고 실제 서버/백업/감시는 LOCAL SERVICE로 정상 동작한다.
14:31 실제 재부팅 뒤 자동 기동·회복을 확인했고 첫 새 수집은 15:00:03~15:02:44에 SSD DB로 완료/lease를 반납했다.
핵심 실패/필수 누락은 없으며 선택 bubble_lineage의 기존 원천 날짜/상위 근거 미확인은 이전 전과 같아 degraded다.
최신 정기 cloud ACK/복원 snapshot 포함·v14 무결성, 구 G: DB bytes/retirement와 API_ONLY/금융 저장 OFF를 확인했다.
명시 새 사본의 실제 API/모바일 브라우저에서 응답 유실·조회 회수·중복/오래된 화면 차단,
원 사실을 보존한 파생 재개와 오래된 backup capture의 새 저장 차단을 검증하는 도구를 추가한다.
상세 `docs/PLATFORM_RECORD_REHEARSAL.md`. cloud/owner/profile/장애는 격리 fixture이며 운영 활성화/실제 폰·RPO 인증이 아니다.
실제 삼성 기록/로그아웃·회선/전체 복구·금융 기록 활성화·정기 알림/외부 PC 꺼짐 감시·새 물리 PC 인증은 후속이다.
이전 초기 문서의 첫 수집·재부팅 미확인은 당시 시점이다. 이번 새 변경의 원격 상태는 실제 sync 결과를 따른다.

### 실제 SSD/v14 초기 적용 · 무인 실행 정책 수정 (2026-10-27)

805f140의 승인 GitHub·Drive 동기화는 완료됐고 사용자는 설명을 확인한 뒤 실제 이전 시작을 지시했다.
최신 연구의 추가/이동과 사라진 원문의 기존 복구 묶음 보존·lease 자연 종료를 확인하고 단독 중지/FROZEN으로 준비했다.
DB는 D:\chronos-data\db\chronos.db로 이전하고 원 G: DB는 bytes 보존/retirement 표식으로 재접속을 막았다.
본체/서버/Advisor 경로·명시 RO를 반영했고 Drive 연구 root는 유지한다. 기존 53테이블 내용/구조·이관 1~11을 보존한
선택 12/13/14 적용과 새 5개 빈 테이블/전체 integrity/FK를 확인했다. 과거 G: 운영/v11 미이관은 당시 기록이다.
무인 신원의 기본 Restricted로 새 SERVER/BACKUP이 스크립트 진입 전 실패해 자동 재시도를 멈추고 안전한 fixture로 원인을 확인했다.
보호된 고정 runner/inspector의 세션 Bypass를 명시하며 등록/관측 인수도 일치시킨다. OS 전체 정책은 변경하지 않는다.
상세 `docs/PLATFORM_UNATTENDED_EXECUTION_POLICY.md`, 실제 private 증거 `logs/server_transition/20261027-live/`.
수정 검증/로컬 반영·실제 무인 가동/주기 백업/수집·감시·외부 복구 결과는 각각 source/운영 receipt를 따른다.
금융 저장·정기 알림·실제 재부팅/로그아웃·생산 세대/shadow·주문은 이번 초기 적용에서 활성화하지 않는다.
새 소스 원격 push는 새 커밋의 명시 승인 범위다. 805f140 승인 동기화는 완료 상태다.

### 실제 전환 사전 점검 · 백업 보존/Drive 연구 경로 (2026-10-27)

5519e40의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작도 MATCH였다. 상세 `docs/PLATFORM_TRANSITION_PREFLIGHT.md`.
실제 RO snapshot에서 운영 v11/53테이블·선택 12/13/14 대기·조회 preflight 통과와 현재 로그인 의존 예약을 확인했다.
이는 해당 점검 시점이며 다음 실행 때 현재 lease/설정/자료·예약을 다시 대조한다. 실제 SSD/이관/무인 전환 인증이 아니다.
기존 수집/이관/정비 백업의 고정 60개 자동 삭제를 제거해 사용자 KEEP_ALL 선택을 공통 기본으로 적용한다.
백업 이름은 세밀한 시각+UUID이며 배타 새 파일 생성/기존 파일 mode=rw로 덮어쓰기·암묵 재생성을 막는다.
사용자는 새 연구 자료를 계속 Drive에 저장한다고 확인했다. 새 v2 KEEP_SOURCE plan은 live 연구 폴더를 유지하고
SSD 사본은 복구 archive로만 보존한다. 과거 v1/hash·COPY_TO_TARGET 의미는 바꾸지 않는다.
Drive 연구 폴더가 안 보이면 미연결로 처리하며 낡은 SSD 사본을 최신 자료로 자동 대체하지 않는다.
운영 DB/설정·예약·서버 중단/재시작·정기 알림·금융 기록 활성화와 새 세대/shadow/주문은 미실행이다.
새 코드의 검증/로컬 반영은 source receipt, 원격 push는 새 커밋의 명시 승인 후 sync 실행 결과를 따른다.

### 운영 전환 준비 묶음 1 · 원 확인서 재개/특수 도구/암호화 복구 (2026-10-25)

`b36cf42`의 승인 GitHub·Drive 동기화와 이번 시작 MATCH를 확인했다.
원래 v12 거래/현금/판단 확인서는 선택 14의 별도 append-only effect로 재개한다. 기존 12/13 SQL·hash를 유지하고
사실/원 확인서 재저장·가짜 command receipt를 만들지 않는다. 과거 갱신 결과 미보관은 미확인으로 남긴다.
기존 v13 재개 호환·현재 원장/개인 입력·전역 retry ID/별도 lock·백업 ACK/단절 확인을 유지한다.
PC 전용 CSV/조정가격/연구 ZIP CLI는 검토한 파일 SHA/새 증거/명시 실행만 허용한다.
CSV는 별도 LEGACY 정비 구간·검증 backup/lease·원자 lineage를 요구하며 API_ONLY 우회/자동 정책 변경이 없다.
사용자는 H: USB 키 분리와 삭제 없는 보존을 선택했다. age v1.3.2 pin·전체 kit 재대조/복호화 후 ZIP 검사,
암호문+최소 envelope만 전용 Drive에 immutable 전달/새 다운로드 검증을 준비한다.
실제 개인 실행/외부 보관·USB 키·그 시점의 kit 범위는 Git 제외 logs/release_readiness/20261025/를 따른다.
상세 `docs/PLATFORM_RELEASE_READINESS.md`. 과거 암호화/원 확인서 미지원 문구는 당시 기록이다.
운영 SSD·DB 이관 12/13/14·설정/예약/서버 재시작·정기 알림·실제 기록 활성화와 새 세대/shadow/주문은 미실행이다.
새 PC/로그아웃·재부팅과 5분/1시간 전체 인증, 정확한 host 전환·단독 writer는 다음 운영 묶음이다.
이번 새 소스의 push/Drive 종결은 새 커밋의 사용자 승인 범위다. 완료된 이전 동기화/상담/폰 시험은 반복하지 않는다.

### 실제 자료 복구 준비 · DB 원문/파일 내용 고정 (2026-10-23)

`31fd2bf`의 사용자 승인 GitHub·Drive 동기화와 이번 시작 MATCH를 확인했다.
전날 새 전용 텔레그램 봇 인증·본인 대화·승인한 시험 1회·삼성 메시지/푸시 수신은 개인 운영 기록으로 완료됐다.
아래 token/휴대폰 시험 미실행 문구는 당시 기록이며 반복 요구하지 않는다. 정기 발송/예약·외부 PC 꺼짐 감시는 아직 OFF다.
복구 kit schema 2는 검증 DB의 external_intelligence.raw_text 역할을 명시하고 실제 테이블/열·typed inventory를 확인한다.
원문이 DB에 있는데 빈 폴더로 역할을 채우지 않는다. 선택 파일과 DB manifest bytes/DB SHA·원본 경로 fingerprint를
plan에 결속해 같은 경로의 내용 변경을 막고 복원본의 DB/파일/역할도 재대조한다. 기존 v1 형식/과거 hash는 보존한다.
실제 Drive/로컬 목록과 새 사본·복원 증거는 Git 제외 logs/recovery_rehearsal/을 따른다. 자세한 경계는
`docs/PLATFORM_RECOVERY_REHEARSAL.md`. 선택 자료의 로컬 복원과 외부/새 PC 전체 복구 인증은 다르다.
운영 DB·설정/예약·서버 재시작·이관/기록 활성화·전략/주문/생산 세대/shadow는 변경하지 않는다.
다음은 정확한 SSD/Advisor·단독 writer 전환 검토, 무인 감시/알림·정기 ACK, 과거 SQLite/Google native·외부 암호화와
전체 새 PC/재부팅/삼성 기록·5분/1시간 리허설이다. 새 코드 push는 이번 커밋의 별도 사용자 승인 범위다.

### 휴대폰 알림·계산 재개·전체 개인 자료 복구 준비 (2026-10-21~22)

`694fcef` 기동/감시의 승인 GitHub·Drive 동기화와 이번 시작 검사 MATCH를 확인했다. 사용자는 지금 가능한 개발과
텔레그램 수신을 선택했다. 진단 사건만 전달하는 명시 worker·순서/중복 방지·전송 불명/429/감시 중단 처리,
외부 생존 신호·원자 사건 보관과 PC/모바일 집계를 구현한다. 실제 token/개인 chat·외부 감시 연결/시험 전송은 미실행이다.
기존 v13 공통 명령은 금융 사실을 재작성하지 않고 현재 원장으로 파생만 재개하며 별도 UUID/claim·이력/부분 scope,
동일 요청 무재실행·단절 후 GET 확인과 최신 원장/개인 입력 검사를 제공한다. v12 원래 3개 receipt의 파생 재개는 별도다.
이미 검증된 DB 백업과 연구/원문/runtime·가격 cache/설정/인증/Advisor의 선택 개인 자료를 새 보호 폴더로만
묶고 복원하는 도구를 추가한다. 누락/링크/중첩/변경을 차단하고 원본/과거 hash를 보존한다. 로컬 kit는 암호화 도구가 아니다.
상세 `docs/PLATFORM_NOTIFICATIONS_AND_RECOVERY.md`. source/합성 자료 검증과 실제 수신·전체 자료 완전성/복구 인증은 다르다.
운영 DB/설정/예약·서버 재시작/실제 기록 활성화·자료 수집/외부 AI/주문/새 세대/shadow는 변경하지 않는다.
다음은 실제 개인 자산 목록·알림 설정/외부 관측 연결, v12 재개/특수 도구·보존/암호화, SSD/Advisor/무인 단독 기록자·
명시 v12·13/정기 ACK·전체 재부팅/로그아웃/삼성 기록·새 PC/5분·1시간 리허설이다. 새 커밋의 원격 반영은 별도 승인 범위다.
아래 과거 구현 개수/승인 대기는 당시 기록이며 종결한 동기화를 다시 남은 작업으로 잡지 않는다.

### W04 기동 대기·별도 감시 준비와 기존 조회 복구 (2026-10-21)

`40d7622` 일반 입력 23개 구현의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
현재 pilot의 최근 로그인 실행은 DB 미탐색으로 실패했고 서버 포트가 닫혀 있었다. 현재 같은 경로의 RO
preflight/schema v11·쓰기 OFF를 확인한 뒤 정확한 기존 pilot만 다시 실행했다. 개인 HTTPS health 200/쓰기 OFF를
확인했으며 예약 정의·개인 설정/DB·수집을 바꾸지 않았다. 삼성 실기기와 재부팅/로그아웃 인증은 별도다.
새 소스는 기동 시 지정 저장소만 최대 300초 대기하며 DB 생성/폴백·schema 검사 반복을 하지 않는다.
실행 식별과 독립 1분 감시·로컬 원자 이력/중복 억제·180초 감시 stale 표시 및 PC·모바일 상태 조회를 준비한다.
감시가 DB/수집/백업 실행·프로세스 종료/재시작·외부 통지를 수행하지 않는다. 기존 API/정책/주문 권한은 유지한다.
상세 `docs/PLATFORM_STARTUP_MONITOR.md`. 새 MONITOR 역할/백업 startup은 기본 plan이며 실제 등록하지 않았다.
실제 새 무인 예약·SSD/Advisor/단독 writer·DB 이관/기록 활성화와 새 코드 적용을 위한 서버 재시작은 미실행이다.
휴대폰 우선 알림의 외부 관측/전달(W05), 전체 private 복구·실제 정기 ACK/5분·1시간 인증(W06)은 후속이다.
코드 검증/합성 화면과 실제 조회 복구 증거를 구분한다. 이번 새 커밋의 원격 반영은 별도 승인 범위다.
아래 이전 묶음의 개수·승인 대기는 당시 기록이며 완료된 동기화를 다시 남은 작업으로 잡지 않는다.

### W03 외부 원문 보관 · 일반 입력 23개 구현 (2026-10-21)

`1cb4f39` 기간 결산/사용자 메모의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
외부 원문 보관을 공통 명령 API와 PC·모바일 기록 화면에 연결해 기존 v12 3개+신규 v13 20개를 구현했다.
기존 보관 테이블/어드바이저 읽기 연결·과거 unknown 분류/요약을 유지하며 새 원문·발행/출처 진술을 보존한다.
원문 공백/줄바꿈·Unicode 10만자와 과거 원문 이력은 자르지 않는다. 보관일과 발행 시각/미확인은 구분한다.
원문 전문은 기존 v13 불변 receipt, 행/원문 hash·발행 근거는 감사에 같은 commit으로 결속한다.
현재 보관 행 변경·삭제 뒤에도 당시 원문을 조회하며 현재 자료/출처 진위 인증으로 승격하지 않는다.
RO preview/본인·Origin·원장 CAS/최종 ACK·원자 rollback·공통 미확인 UUID 복구를 공유한다. AI·링크 조회는 없다.
상세 `docs/PLATFORM_EXTERNAL_ARCHIVE.md`. **일반 입력 23개 구현 완료와 운영 전환은 별도**다.
파생 명시 재개/다중 scope·특수 도구 진입점, 기동/감시·휴대폰 알림·전체 private 복구/실제 정기 ACK·
5분/1시간 인증·SSD/Advisor/구 기록자 전환·삼성 기록 실기기 검증은 남는다.
기존 이관 8/12/13 SQL/서명·운영 DB/설정/예약/서버·실제 기록 활성화와 전략/주문 권한은 변경하지 않는다.
최종 source receipt·합성 화면 증거를 따르며 실제 운영 인증은 아니다. 이번 새 코드의 원격 반영은 별도 승인 범위다.
아래 이전 묶음의 개수와 승인 대기는 당시 기록이며 완료된 동기화를 다시 남은 작업으로 잡지 않는다.

### W03 기간 결산·사용자 메모 2개 (2026-10-21)

`d9f6798` 수동 관측/개인 제약의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
주/월/분기/연 결산 생성·재생성과 사용자 메모를 공통 명령 API/PC·모바일에 연결한다.
기존 생성기를 같은 읽기 transaction/오늘까지의 선택 범위로 실행하고 원천/코드·후보 hash를 저장 직전 재대조한다.
자동 영역과 메모는 독립 대상 CAS이며 서로 덮어쓰지 않는다. 원문 공백/빈 메모·과거 자동 전문을 보존한다.
새 DDL 없이 기존 v13 불변 감사에 길이/hash/압축 전문을 보관하고 한도 초과는 원문을 유지한 채 거절한다.
문서/메모·감사·receipt/완료 effect·최종 ACK는 같은 commit이며 금융/정책 파생 scope는 NONE이다.
과거 자동 회고를 현재 전략 판단·계좌 전체 성과/원천 vintage/OOS 인증으로 취급하지 않는다.
상세 `docs/PLATFORM_PERIOD_COMMANDS.md`. 전체 23개 중 **22개 구현/외부 원문 보관 1개 후속**이다.
이관 8/12/13 SQL/서명·운영 DB/설정/예약/서버·실제 기록 활성화는 변경하지 않는다.
기동/휴대폰 알림·전체 private 복구/정기 ACK·5분/1시간 인증·SSD 운영 전환도 별도 후속이다.
최종 source receipt와 합성 화면 증거를 따르며 실제 서버/삼성 운영 인증은 아니다.
이번 새 커밋의 원격 반영은 별도 승인 범위다. 아래 이전 승인 대기는 당시 기록이다.

### W03 수동 관측·개인 비용/위험 제약 2개 (2026-10-21)

`defd772` 판단 연결/복기 평가의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
수동 4지표와 개인 비용·위험 제약의 공통 명령/PC·모바일 관리 화면을 구현한다.
기록 날짜·원천 관측일·발표/확보 시각을 분리하며 불명은 null과 사유로 보존한다.
근거는 기존 v13 불변 감사/receipt에 같은 commit으로 저장하고 원천 진위·과거 공개 정보로 인증하지 않는다.
이후 legacy 변경으로 행 hash가 달라지면 보관 근거를 현재 행의 근거로 표시하지 않는다.
개인 제약은 18행 원자 묶음·기존 mode/UNSET·실제 0/미확정·음수 MDD를 유지한다.
대상/최신 유효 묶음·변경 이력 CAS, 저장 전후 ACK·원자 rollback과 정책 파생 partial을 공유한다.
상세 `docs/PLATFORM_OBSERVATION_COMMANDS.md`. 전체 23개 중 **20개 구현/3개 후속**이다.
남은 입력은 기간 결산 생성/재생성·사용자 메모·외부 원문 보관이다.
기존 이관 8/12/13 SQL/서명과 운영 DB/설정/예약/조회 서버·실제 기록 활성화는 변경하지 않는다.
기동/휴대폰 알림·전체 private 복구/정기 ACK·5분/1시간 인증·SSD 운영 전환도 별도 후속이다.
검증은 최종 source receipt와 합성 화면 증거를 따르며 실제 서버/삼성 운영 인증이 아니다.
이번 새 커밋의 원격 반영은 별도 승인 범위다. 아래 이전 승인 대기는 당시 기록이다.

### W03 판단·체결 연결과 복기 평가 2개 (2026-10-21)

`78e63ca` 자금·실행 메모의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
판단·자산 거래의 연결/해제와 과정·결과 평가를 공통 명령 API/PC·모바일 기록 화면에 연결한다.
기존 판단 원문과 당시 거래 snapshot/연결·평가 이력은 변경하지 않고 새 사건만 추가한다.
원장 token·판단 전체 상태 hash·이전 연결/평가 ID·현재 거래/활성 연결 hash를 저장 직전 재대조한다.
삭제·변경된 거래의 당시 자료를 보존하며 같은 날 선후 미인증/과거 복기/사용자 참고 측정값을 구분한다.
연결·평가/전후 감사/receipt/완료 effect는 같은 commit이며 ACK 실패 시 모두 rollback한다.
금융/정책 파생은 NONE이고 새 주문·체결·판단 기여도 인증을 만들지 않는다.
상세 `docs/PLATFORM_DECISION_COMMANDS.md`. 전체 23개 중 기존 3개+신규 15개 구현, **5개는 후속**이다.
남은 입력은 수동 관측/개인 제약·기간 결산/사용자 메모·외부 원문이다.
선택 8/12/13의 SQL/서명과 운영 DB/설정/예약/조회 서버/실제 기록 활성화는 보존한다.
기동/휴대폰 알림·전체 private 복구/정기 ACK·5분/1시간 인증·SSD 운영 전환도 별도 후속이다.
최종 compile/비 live pytest는 해당 source receipt, 화면 검증은 합성 QA 증거를 따른다.
이번 새 커밋의 원격 반영은 별도 승인 범위다. 아래 이전 승인 대기는 당시 기록이다.

### W03 자금 사이클·실행 메모 4개 (2026-10-20)

`d9d9e43` 관리 6개의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
생성·보충·종료와 실행 여부·메모를 기존 명령/공통 PC·모바일 화면에 연결한다.
OPEN은 같은 transaction의 권위 보유/원장 현금 근거·revision·사이클 이력 head를 재대조한다.
최초 분모/40·30·30/기존 hash는 보충으로 변경하지 않고 CASH 원장을 중복 생성하지 않는다.
계획 ID·해시는 사용자 확인 참조이며 원래 canonical plan/매도 순대금의 진위를 재인증하지 않는다.
별도 실행 메모는 주문·체결 인증이 아니며 금융 파생 갱신을 실행하지 않는다. 신규/위성 거래의
선택 실행 메모와 기존 Streamlit prefill 메모는 거래와 같은 commit으로 저장/rollback한다.
상세 `docs/PLATFORM_AMMO_COMMANDS.md`. 전체 23개 중 기존 3개+신규 13개 구현, **7개는 후속**이다.
남은 입력은 판단 연결/리뷰·수동 관측/개인 제약·기간 결산/메모·외부 원문이다.
선택 v12/v13 SQL·서명과 운영 DB/설정/예약/조회 서버/실제 기록 활성화는 보존한다.
기동/휴대폰 알림·전체 private 복구/정기 ACK·5분/1시간 인증·SSD 운영 전환은 후속이다.
최종 소스 검증은 해당 validation receipt를 따른다. 이번 새 코드 원격 반영은 별도 승인 범위다.
아래 이전 승인 대기는 당시 기록이며 완료된 동기화를 다시 남은 작업으로 잡지 않는다.

### W03 원장·위성·보유 기준점 관리 6개 (2026-10-20)

`3c17308` 현금 첫 묶음의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
거래 그룹 정정/취소·위성 분류/실제 거래·보유 기준점 설정/삭제를 추가한다. 관리 대상 조회와
서버 계산 변경 전후 preview는 같은 RO transaction이며 쓰기 OFF에서도 사용할 수 있다.
본인·Origin·구조화 선택/전체 원장 및 대상 CAS·ACK 전후 검사·원자 감사/receipt를 공유한다.
그룹 전체 leg를 대조하고 자산 ID/기존 판단 연결 snapshot은 보존한다. 그룹 없는 legacy는 단일 행만
다루며 메모로 현금을 추정 연결하지 않는다. USD 주당 보유 평단·KRW 총 세금 원가·0/삭제를 구분한다.
위성 분류는 기존값/미분류를 보존하며 정책 자산을 위성으로 바꾸지 않는다. 실제 체결은 정책 이탈을
기록 차단 사유로 사용하지 않는다. metadata 단독 변경은 POLICY, 원장 변경은 PORTFOLIO 파생이다.
상세 `docs/PLATFORM_PORTFOLIO_COMMANDS.md`. 전체 23개 중 기존 3개+신규 9개 구현, **11개는 후속**이다.
운영 DB/설정/예약/조회 서버·선택 13의 SQL/서명·실제 기록 활성화는 변경하지 않는다.
기동/알림·전체 private 복구/정기 ACK·손실 5분/복구 1시간 인증·SSD 전환은 후속이다.
새 커밋의 원격 반영은 별도 사용자 승인 범위다. 아래 이전 승인 대기를 다시 남은 작업으로 잡지 않는다.

### W03 현금 명령·감사·PC/모바일 입력 (2026-10-20)

`603dce7` 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
독립 입출금·오늘 사용 가능 현금 확인·배당 순입금을 /api/v1/commands와 구조화 폼에 연결한다.
새 선택 13은 원자 receipt/전후 감사/별도 파생 effect와 구·신 UUID 중복·REPLACE/변조 보호를 준비한다.
기존 v12 SQL/서명은 불변이고 v11 조회/v12 기록 호환을 유지한다. ACK는 변경 전/commit 직전에
검사하며 원장·revision·감사·receipt를 함께 rollback한다. 확정 확인서와 파생 조회/실패는 구분한다.
상세 `docs/PLATFORM_CASH_COMMANDS.md`. 임시 v12→13의 전 테이블·기존 receipt/이관 1~12 보존과
실제 gate 합성 근거·ASGI 경계/구조화 UI/응답 단절·재접속을 검증하며 최종 수치는 source receipt를 따른다.
이번은 현금 3개 구현이다. 기존 3개와 합쳐 6개이며 전체 계약 중 나머지 17개는 후속으로 남긴다.
입출금 방향 정본/transaction adapter를 기존 Streamlit도 공유한다. 페이지 로드 쓰기/이관은 없다.
운영 DB/설정/예약/조회 프로세스·실제 선택 이관·무인 백업/전체 복구·금융 기록 활성화는 변경하지 않는다.
손실 5분/복구 1시간은 운영 인증 전 목표다. 생산 정책/세대/shadow/주문 권한은 유지한다.
새 코드·완성 화면의 원격 반영은 이번 커밋에 대한 사용자 승인 후 종결한다. 이전 승인은 다시 대기로 잡지 않는다.

### 개발 격리·기존 입력 보존 계약 (2026-10-20)

`3d78999` GitHub·Drive 동기화는 완료됐으며 이번 시작 sync도 MATCH였다.
W01은 테스트 시작 전에 설치 profile/상속 CHRONOS 환경·의존성을 검사하고 SQLite 연결/ATTACH를
임시 저장소로 제한한다. 운영 DB resolver 우선순위는 유지한다. source receipt v2는 소스와
설치 설정 일치를 따로 보고하며 운영 config를 시험에 복사해 통과로 맞추지 않는다.
W02는 실제 UI 관련 호출 33쌍, 기존 v12 3개·후속 20개 명령의 대상/CAS/분류/감사/파생 계약이다.
독립 입출금·사용 가능 현금·배당·위성 분류·그룹 정정·기준점·탄약·판단 연결/리뷰·수동 원천·
개인 제약·결산/메모·외부 원문을 보존한다. 역사 화면/연구·소급/가격 도구는 별도 경계다.
상세 `docs/PLATFORM_DEVELOPMENT_ISOLATION.md`, `docs/PLATFORM_INPUT_PORTING.md`,
`docs/PLATFORM_INPUT_CONTRACTS.json`. 새 명령 route/DDL/금융 저장은 이번 구현 범위가 아니다.
다음은 W03 adapter/감사·공통 receipt/PC 관리·App 폼, 이후 기동/알림·전체 private 복구와 전환 준비다.
v12 SQL/서명·운영 DB/설정/예약/조회 서버·기존 입력·정책/세대/shadow/주문 권한은 유지한다.
최종 소스 검증은 해당 validation receipt를 따른다. 이번 새 커밋의 원격 반영은 별도 승인이다.

### 새 기록 서버·백업 수용 경계 준비 (2026-10-18)

`34459fe`까지의 승인 GitHub·Drive 동기화와 전용 인증 준비/제한 계정 proof는 완료 기록이다.
`codex/server-write-readiness`는 최신 cloud ACK의 capture 기준 300초, manifest/provider/DB/host/
schema 결속, 새 변경 전·commit 전 수용 검사와 원장/receipt 동시 rollback을 추가한다.
지연 중 동일 요청 replay/GET 확인을 유지하며 화면은 새 저장과 기존 재시도를 구분한다.
schema 1 조회 전용은 유지하고 schema 2 true + 명시 --enable-writes/installed API_ONLY/v12/
별도 local fixed storage/전용 backup config를 갖춘 writer runner를 준비한다. 자동 이관/활성화는 없다.
검증 임시 경로는 실행별로 분리하고 저장소 시험은 checkout 밖 실제 fixture로 정책을 지킨다.
상세 `docs/PLATFORM_RECORD_ADMISSION.md`. 실제 G: 운영 v11/기존 입력·예약·private config는 유지다.
legacy 원장 수정·metadata/판단 연결 대체 범위, 최신 SSD/Advisor/retirement/명시 v12,
제한 계정 무인·실제 정기 ACK/전체 private 복구/삼성 검증 후 운영 기록을 별도로 전환한다.
손실 5분/복구 1시간은 여전히 목표이며 gate 구현을 인증으로 취급하지 않는다.
이번 새 코드 원격 반영은 별도 승인이다. 아래 완료한 인증/승인을 다시 대기로 잡지 않는다.

### 전용 인증 연결 준비 보정 (2026-10-17)

`b0b78a7` SSD·무인 백업 준비는 사용자 승인으로 GitHub·Drive까지 동기화를 완료했다.
실제 인증 준비 중 PowerShell 7 모듈 경로를 상속한 Windows PowerShell 5.1의 ACL 검사에서
Security 모듈 로드 실패를 확인했다. 권한 제한은 유지하고 해당 자식 검사만 Windows 기본 모듈로
분리하며 실제 보호 폴더 허용/상속 폴더 거부의 회귀 검증을 추가한다.
이어진 invalid_client는 Drive의 Sensitive/non-password client_secret 필드를 obscure한 형식 오류다.
공식 pinned rclone provider metadata를 대조해 원래 값을 ACL 보호 파일에만 보관하도록 보정하며,
명령행/환경/출력은 금지한다. 실패한 준비 파일/로그는 보존하고 신규 보호 폴더에서 검증한다.
Google 전용 앱/최소 drive.file/desktop client·개인 JSON과 사용 전 폐기 인증은 개인 운영 기록을 따른다.
초기 TESTING의 게시 버튼 제약은 사용자 승인한 별도 공개 안내 세 페이지 등록 후 프로덕션 UI 전환을
확인했다. 안내 외 포지션/원칙/DB/인증/운영 이메일은 공개하지 않았다. 생성 창 다운로드 제어 문제와
인증 교환 실패를 구분하며 실제 전용 token/Drive ACK/복원 검증의 최신 결과는 개인 운영 receipt를 따른다.
운영 SSD/v12/예약 전환·모바일 금융 기록은 미실행이다. 아래 b0b78a7 준비의 동기화 대기는 종결 기록이다.

### SSD·무인 실행·직접 Drive 백업 준비 (2026-10-14)

앞선 `f2a1d47` GitHub·Drive 동기화와 사용자 삼성폰 `/app/` 접속 확인은 완료됐다.
PC 새 브리핑은 폰과 같은 개인 HTTPS이며 기존 Streamlit은 전체 원장·수정·세금 보조 화면이다.
`codex/ssd-cutover`는 schema 3 FROZEN/API_ONLY 쓰기 경계, plan 결속 새 SSD 사본·연구/opaque 비밀 보존,
동일 snapshot의 DB 파일 재사용/과거 manifest 보존, 직접 Drive immutable upload/provider ACK·신규 폴더
다운로드/전 테이블 검증, 최소 권한 무인 작업을 준비한다. 상세 `docs/PLATFORM_SSD_UNATTENDED.md`.
실제 운영 v11/Drive 경로/기존 예약/조회 pilot는 유지한다. source 검증과 개인 운영 proof를 구분한다.
공용 rclone OAuth의 2026 종료 공지로 전용 desktop client와 In production 확인이 필요하다.
내장 브라우저에서 Cloud 로그인 반복을 재현했고 사용자는 일반 브라우저의 로그인 유지를 확인했다.
10월 16일 확장프로그램의 일반 Chrome 연결과 본인 프로젝트를 확인하여 전용 인증 설정을 재개했다.
해당 단계의 실제 앱/동의·publishing 상태·클라우드 실행 결과는 개인 운영 receipt를 따른다.
실제 SSD 권위/Advisor 변경·구 DB retirement·optional v12·예약 교체·전체 무인/5분·1시간 인증·
신규 모바일 금융 기록 활성화는 미실행이다. 다음 단계의 구체 host plan·개인 운영 receipt를 따른다.
이 새로운 코드·문서의 원격 배포는 별도 새 승인 범위이며 앞선 완료 승인을 다시 대기로 잡지 않는다.
아래 이전 묶음의 미실행/승인 대기는 해당 작성 당시 기록이다. 자동 주문/새 generation/shadow는 계속 OFF다.

### 개인 서버 조회 시범 운영 (2026-10-14)

`codex/operating-foundation`: 공식 MSI 서명/해시를 확인한 Tailscale 설치, 사용자의 본인 PC/삼성 로그인·
Serve 활성화와 private HTTPS → localhost의 조회 전용 API를 진행했다. 쓰기/이관/원장 전환은 후속이다.
`server_runtime.py`/Git 제외 개인 config의 읽기 preflight·쓰기 OFF, 명시 등록의 로그인용 pilot 작업,
`server_backup.py`의 pinned RO snapshot·전 테이블/구조/hash 검증·새 파일 복원/마운트 mirror를 구현했다.
상세 `docs/PLATFORM_SERVER_OPERATIONS.md`. 실제 실행/예약/폰 확인은 개인 운영 receipt를 따른다.
실제 운영 v11의 사본에서만 복원/optional v12를 연습해 기존 53테이블·이관 1~11 보존/receipt 0을 확인했다.
운영 DB/경로/기존 예약은 보존한다. VPN unattended와 API/수집/Drive 전체 무인 운영을 구분한다.
Drive 폴더 복사 성공은 cloud ACK가 아니며 5분 손실/1시간 전체 복구 목표는 아직 미인증이다.
다음 승인 대상은 구 기록자 중지·새 최신 백업/SSD 복원·설정/Advisor 읽기 경로·선택 v12·동시 legacy 기록
통제·최소 권한 무인 실행/외부 전달·실기기/복구 리허설 후 운영 기록 활성화다. 새 주문/세대/shadow는 제외한다.
이전 `08d4b19` UI GitHub·Drive 승인 동기화는 완료됐으며 이번 시작 검사는 MATCH였다.
이번 신규 도구의 원격 반영은 별도 승인 범위다. 아래 과거 배포 대기는 당시 기록으로 구분한다.

### PC·모바일 공통 브리핑 (2026-10-14)

`codex/briefing-ui`: React/TypeScript의 5화면과 본인 인증 정적 제공을 공통 API에 연결했다.
현재 보유분 평가손익/가격일·종목 상세·기간 선택·저장 참고 곡선과 계좌 전체 성과 검증 대기를 구분한다.
거래/현금/판단은 중앙 옵션·명시 확인·미확인 요청/원래 입력 receipt 대조·stale 재확인·partial을 제공한다.
상세 `docs/PLATFORM_BRIEFING_UI.md`. manifest/아이콘·개인 자료 캐시 없는 network-only worker를 준비했다.
읽기 전용 개발 미리보기와 25화면/8흐름을 검증하며 실제 삼성 설치/접속과 운영 가동은 아직 미인증이다.
운영 DB v11 유지, 새 선택 v12 미적용. 현재 본체/예약/설정/DB 위치·자동 주문·생산/shadow 활성화는 바꾸지 않았다.
후속은 본인 VPN/HTTPS·실기기·writer 전환/승인 이관·무인 실행·백업/복구/서버 이전·원격 읽기 MCP다.
이전 API `3169a6e`의 GitHub·Drive 승인 동기화는 완료됐으며 이번 시작 검사는 MATCH였다.
이번 신규 UI의 원격 반영은 별도 승인 범위다. 아래 API의 승인 대상 문구는 당시 작성 상태다.

### 공통 조회·기록 API (2026-10-14)

`codex/platform-api`: 한 읽기 transaction의 브리핑/원장/현금/보유/정책/계획, 명시 거래·현금·판단
기록과 불변 저장 receipt의 원자성을 구현했다. 같은 요청 ID 재전송·다른 화면의 stale 충돌·저장 후
파생 partial을 구분한다. 기존 현금/판단 함수를 transaction에 합류하도록 분리하며 UI 계약은 유지한다.
상세 `docs/PLATFORM_API.md`. API는 본인/localhost proxy/origin 확인과 쓰기 기본 OFF다.
공용 DB는 migration v11 그대로이며 새 선택 v12는 코드만 준비했다. 앱에서 이관/DDL/새 DB 생성은 없다.
실제 운영 DB의 같은 읽기 transaction을 확인했고 API listener/운영 기록/예약/설정 변경은 하지 않았다.
새 UI·개인 접속/무인 실행·복구/이전·원격 MCP는 다음 범위다. 자동 주문/새 generation 활성화는 아니다.
최종 검증은 해당 source 전체 compile/비 live_api receipt를 따른다. 이번 신규 API의 원격 반영은 별도 승인 대상이다.

이전 `d038e71` 명칭/기간과 `44da5e9` 기반 정비는 사용자 승인으로 GitHub·Drive 동기화를 완료했다.
이번 시작 검사에서 로컬 master/실제 GitHub/Drive 미러가 44da5e9 기준 MATCH였다.
아래 이전 묶음의 미실행 문구는 당시 커밋 전 기록이며 다시 승인 대기로 잡지 않는다.

### 플랫폼 기반 정비 (2026-10-13)

사용자 개발 착수 승인과 삼성 Android·기록 손실 5분/복구 1시간 목표를 반영했다.
`codex/platform-foundation`: 설정 schema 2의 명시 운영/개발 DB 역할, 기존 파일 mode=rw/ro 연결,
내용 기준 import 해석 재사용, source/environment/log 결속 개발 검증 receipt를 구현한다.
기존 schema 1/Drive 계약·DB v11·정책/자동 주문 OFF·과거 capsule/pin/hash는 보존한다.
격리 원장의 3회 비교에서 쓰기 transaction은 2.270~2.313초에서 0.830~0.862초로 줄었고
운영 제한 3초는 유지한다. 운영 대용량/장기 부하 인증이나 실제 새 세대 발행은 아니다.
실제 운영 설정·DB 경로·예약·서비스·본체 실행 설정은 바꾸지 않았다.
서버/PWA/원격 MCP와 실제 이전은 후속이며 상세 `docs/PLATFORM_FOUNDATION.md`를 따른다.
커밋 검증 결과는 해당 source의 전체 compile/비-live receipt, 배포는 실제 sync 검사로 확인한다.
이번 신규 작업의 원격 push/Drive apply는 실행하지 않았다. 아래 명칭 묶음/10월 5일 완료 기록과 구분한다.

### 명칭·성과 기간 정비 (2026-10-13)

2026-10-13 사용자 요청 정비: 정식 전략명은 **크로노스 적응형 성장 전략**이다.
성과 기간은 최근 1년 기본, 최근 6개월/1개월·임의 시작/종료일·연도별·전체 자료를 제공한다.
연도는 기준일에 따라 자동 추가하며 현재 연도는 연초부터 기준일까지다.
요청 기간과 실제 공통 자료 구간을 구분하며 짧은 자료를 1년 검증으로 표시하지 않는다.
현재 작업의 로컬 검증/반영과 원격 배포 상태는 §명칭·성과 기간 정비 및 실제 sync 검사에 따른다.
기존 2026-10-05 원격 동기화 완료 기록과 이번 신규 변경의 배포 상태를 구분한다.
검증: Python 444파일 compile 통과 · pytest -m "not live_api" 2,704 passed / live_api 17 제외.
시안은 32개 화면 폭/기간 배치와 6개 상호작용을 확인했으며 가상 자료를 사용했다.
구현 브랜치는 `codex/formal-strategy-periods`이며 이번 새 변경의 원격 push/Drive apply는 미실행이다.

기존 기록자 3초 한도 초과는 변경 전 master의 임시 시험에서도 재현했다. 운영 제한은 보존하고,
lease/완료 run 시험에만 별도 deadline을 둔다. 활성화 전 계측 과제는 docs/TODO_NEXT.md를 따른다.
정책 ID/개정/수치/자동 주문 OFF는 유지한다. 방법론 표시명 정비로 현행 문서 hash가 바뀌며,
과거 ZIP·capsule·저장 이력의 hash는 갱신하지 않는다. 새 세대 등록/발행·shadow/생산 활성화와
서버 구축·PWA 실운영은 별도 범위다. 이 변경의 원격 push/Drive apply는 아직 실행하지 않았다.

> 전면 재작성: 2026-09-23 KST · 최신 인계 정비: 2026-10-05 · 구현 기준: Phase127 / 방법론·새 창 시작문: Phase128
> 고정 파일명 `chronos_handover_v2026.08.02.md`는 연결·동기화 호환용이다. 본문 기준일은 위 날짜다.
> 이 문서는 시스템 지도이며, 실시간 계좌 명세·오늘의 주문서·새 작업 승인이 아니다.
> 현재 배포 SHA와 Drive 일치는 `handover_sync.py --check`로 확인한다.

> 추가 구현: 2026-10-01 Phase 110 1차 검토 자료 승인 배포 완료 (`57f0b9d`).
> Phase 111 2차 `df05223` 승인 배포·별도 승인 공용 DB v8 이관 완료.
> Phase 112 3차 `4c87758` 승인 배포 완료. 운영/상담 지침·GitHub·Drive 미러 일치 확인.
> Phase 113 4차 `adc89f6` 승인 배포·상담 지침 반영·당시 공용 DB 8→9 이관 완료.
> 당시: 2026-10-03 Phase 118~119 코드 `4a514fa` 승인 배포·공용 DB v10·초기 BLOCKED_DATA shadow 1건 적용 완료.
> 기존 41개 내용/구조·이관 1~9 보존, 전체 replay/integrity OK, 자동 shadow OFF·예약 Ready.
> 2026-10-04 Phase 120 기능 `33004e3`의 master/GitHub/Drive 승인 배포 완료. 공용 DB/생산 권위는 유지했다.
> 2026-10-04 Phase123 2e69ef4 승인 배포 완료. Phase124 기능 ec39403/수정 f86ae34 승인 배포 완료·실사용 정비.
> 2026-10-05 당시 Phase125~127 통합 d99f326 승인 배포·공용 DB v11 확장 완료. 기존47개 보존·백업/운영 integrity OK.
> 실제 새 이력0건/NO_CURRENT_GENERATION, 본체 재시작·예약 원상 복구·읽기 참조/pin 재생 확인.
> 방법론·다이제스트·시작문은 2026-10-05 구현/자료/활성화 경계로 정비한다. 정책 수치·개정·주문 잠금은 보존한다.
> 실사용 순서: docs/OPERATING_GUIDE_SYSTEM_READINESS.md. 수동 M1·새 Annex 자동 발행/자동 주문 OFF 유지.
> 현재 후속은 docs/TODO_NEXT.md이며 아래 과거 미완료 표기를 현재 상태로 재사용하지 않는다.

### Phase 110 추가 경로

본체 투자 일지·리뷰에서 사용자 클릭으로 검토 자료 ZIP을 만든다. 시장·현금·포트폴리오·
정책을 한 읽기 트랜잭션으로 확보하고, 누락/기준일/버전/해시를 보존한다. `review_bundle.py`,
`export_review_bundle.py`, `ui/review_bundle_panel.py`가 담당한다. 생성 시점의 연구 참고이며
DecisionPacket/canonical plan의 실행 권위를 대체하지 않는다. 실제 운영 export는 이번 검증에 포함하지 않는다.

`research_topics.py`가 일지 발췌/MCP 절 선택의 공통 사전이다. 기회·배치·과정/결과·선택권·
단계/제약 주제를 추가하지만 기본 주·월·분기 각 1개 선택은 유지한다. ETF 연구는 기존 14개 MCP의
query/read를 확장하여 `ETF_ANALYSIS`로 읽는다. `chronos_mcp/etf_research.py`는 기업 파서와
분리하고 작성자의 policy_verified/QA를 실제 정책·분석·주문 인증으로 올리지 않는다.

저장 경로/지원 필드/기계 검사 한계/실행 예시는 `docs/PHASE110_REVIEW_BUNDLE_AND_ETF_READERS.md`.
1차 배포는 master fast-forward → GitHub push → Drive 미러 apply/check를 완료했다.
별도 상담 AGENTS는 이전 정본 일치를 확인한 뒤 백업·갱신했다. 수집·외부 AI·유료 API·주문·
DB migration은 실행하지 않았다. 실제 DB의 읽기 전용 status는 버전 7/7이었다.
기존 상담 최종 확인을 반복하지 않는다.

### Phase 111 배포 경로와 실제 DB 활성화

`decision_journal.py`는 사용자 확인으로 판단 원문을 변경 불가 저장하고, 연결/해제·정정·재평가를
추가 이력으로 남긴다. `ui/decision_journal_panel.py`는 투자 일지·리뷰에서 구조화 입력을 제공한다.
거래는 자산 원장의 ID/당시 전체 행 해시로 연결하며 원장 수정·삭제를 MATCH/CHANGED/DELETED로
분리한다. 같은 날 기록도 거래 전 판단임을 인증하지 않고, 과거 복기는 RETROSPECTIVE로 표시한다.
과정·결과 등급을 분리하며 사용자 참고 수익률/손익을 시스템 계산·인과 기여도로 바꾸지 않는다.

검토 묶음에는 같은 DB snapshot의 `decision_journal.json`을 추가한다. 상담은 기존 query/read에
DECISION_EVENT를 추가해 읽기만 한다. 선택한 원문·평가·거래 동일성이 바뀌면 기존 선택을 차단한다.
`decision_schema.py`의 선택 migration 8은 기존 1~7 checksum을 보존한다. 버전 7은 일반 운영 호환,
새 기능만 미사용 상태다. 앱 로드/MCP/자료 ZIP에서 DDL·소급 기록·수집을 하지 않는다.

2026-10-01 사용자 승인으로 `df05223` master/GitHub/Drive 미러와 상담 지침을 배포했다.
별도 DB 확장 승인 뒤 앱/수집 쓰기가 없는 상태에서 예약 수집을 잠시 중지하고 백업·명시 이관을
완료했다. 그 이관 직후 DB 8/8·pending/issue 없음, 기존 37개 테이블 내용 보존, 새 판단 기록 0개를 확인했다.
예약 수집은 Ready로 복구했다. 상세·백업 경로는 `docs/PHASE111_DECISION_EVENT_JOURNAL.md`.
실제 사용자 입력·운영 export·상담 재접속은 시험하지 않았다.

### Phase 112 배포 경로와 남은 연구 경계

`research_observations.py`는 월간 리뷰의 다섯 축, 원천 공표/확보/vintage, 기회/관찰 배치,
반증 조건과 생성 시점의 방법론 해시를 고정한다. Consumer Watch/금리 입력은 제공 자료이며
실제 자동 수집/자동 점수/생산 신호가 아니다. 과거 복기와 당시 관찰을 분리한다.

`research_replay.py`는 동일 자본/입금/가격/비용의 제공 일정만 비교하며 실제 v2 전체 통제군은
미인증이다. DB·정책·주문에 쓰지 않는다. 투자 일지의 확인형 화면에서 관찰/비교 ZIP을 만들고
해시로 재사용한다. CLI는 dry-run 기본값이다. 상세 `docs/PHASE112_OPPORTUNITY_RESEARCH.md`.
2026-10-01 사용자 배포 요청으로 `4c87758` master fast-forward·GitHub push·Drive apply/check와
상담 지침의 이전 정본 대조/백업/원자 교체를 완료했다. 추가 DB 이관 없이 실제 DB 8/8·pending/issue
없음을 읽기 전용 확인했다. 새 자료 수집·외부 AI·과금·주문·실사용 기록 생성은 하지 않았다.
새 수집·실자료 OOS·인과 기여도·packet/plan 자동 바인딩은 남은 범위다.
권장 순서·완료 기준·승인은 `docs/TODO_NEXT.md` §1.1을 따른다.

### Phase 113 승인 배포와 DB v9 활성화

decision_snapshot.py는 계산 소비자를 한 DB transaction으로 묶고 소비한 입력 행을 보존한다.
decision_evidence.py는 현재 판단 저장의 별도 확인 때 regime/planning/operations와
DecisionPacket/계획 ID·SHA를 보관하고, 같은 해시의 정본 계산기로 보관 입력을 재현한다.
과거 복기에 현재 자료를 붙이지 않고 차단된 수량을 복구하지 않는다.
decision_evidence_schema.py는 선택 v9이며 기존 1~8 checksum을 보존한다.
v8 일반 운영은 호환되고 새 근거 저장만 이관 전 비활성이다.
검토 ZIP의 같은 snapshot에는 decision_evidence.json이 추가된다.

research_artifacts.py의 명시 보관은 고정 비공개 logs/research_artifacts/<SHA>.zip만 쓴다.
chronos_mcp/artifacts.py는 원문/manifest·시점/입력 계약을 읽기 확인하고 기존 query/read에
RESEARCH_ARTIFACT를 연결한다. DECISION_EVIDENCE와 함께 도구는 기존 14개다.
상담 지침 정본과 실제 상담 AGENTS는 이전 정본 대조·백업·원자 교체를 거쳐 일치한다.

2026-10-01 사용자 승인으로 기능 커밋 adc89f6을 master fast-forward·GitHub push·Drive apply/check로
배포하고 실제 상담 지침을 백업·반영했다. 새 앱/상담 연결의 실제 코드 로드는 별도 확인 범위다.
예약 수집의 원래 상태를 보존하고 지정 기록자·앱/수집/lease/sidecar 경계를 확인한 뒤 승인 DB 8→9를
명시 백업·이관했다. 백업 chronos_20261001_221729.db와 기존 40개 테이블 내용·기존 schema/sequence·
migration 1~8 행을 대조했고 integrity OK, DB 9/9·pending/issue 없음·근거 capability=true를 확인했다.
검증 시 근거 행은 0개였으며 예약 수집은 Enabled=true/Ready로 복구했다.
수집·외부 AI·유료 API·주문·가짜 판단/근거 생성은 실행하지 않았다.
단일 입력/계획 재현은 장기 v2 전체 통제군·OOS·원천 진위·사용자 사전 검토 인증이 아니다.
상세 docs/PHASE113_DECISION_EVIDENCE_AND_ARTIFACTS.md, 이 창의 후속 묶음 docs/TODO_NEXT.md §1.2.

### Phase 114 기간별 연구 원장 기반 — 승인 배포 완료

별도 codex/v2-replay-foundation에서 v2_replay.py와 replay_v2_path.py를 구현했다.
제공 동결 feature/가격의 시각·vintage·엔진 SHA를 검사하고 정본 상태/적립 복원/고정 탄약
검토 함수를 재사용한다. 다음 세션 limit·정수수량·수수료·현금/보유·기어와 기간별 해시를 연결한다.
CLI는 기본 dry-run이며 운영 DB·앱 메뉴·상담 지침을 변경하지 않는다.

현재 범위는 FROZEN_FEATURES_V2_CASH_BUY_PATH_FOUNDATION이다. 원천 신호/hysteresis·전체 전술,
cycle 만료/재시작·매도/결제·Hard Cap/M1/FIFO·기업행사·환전/세금·벤치마크 통제군은 후속이다.
완전한 v2·실제 계좌 성과·공개 자료 진위·승격/주문을 인증하지 않는다.
Phase 114 배포 당시 DB는 v9였다. 상세 docs/PHASE114_V2_PATH_REPLAY_FOUNDATION.md,
잔여 docs/TODO_NEXT.md §1.1.1~1.2. 실제 연구 자료 사용과 실행 중 코드 로드는 별도 확인이다.

2026-10-01 사용자 승인으로 Phase 114 기능 커밋 bae7fab을 master fast-forward·GitHub push·
Drive apply/check로 배포하고 정본 일치를 확인했다. DB v9·앱 메뉴·상담 지침은 변경하지 않았다.
검증은 전체 Python compile 368개·비-live 2135 passed/17 deselected이며 합성/임시 자료 범위다.
실자료 재현·실행 중 앱 코드 로드·원천 진위·v2 전체 통제군은 인증하지 않았다.

### Phase 115 원천 이력·지속 조건 재현 — 승인 배포 완료

별도 codex/v2-signal-history에서 v2_signal_replay.py·replay_v2_signals.py를 구현했다.
제공 관측의 공표/확보/vintage를 시각 순서로 처리하고, 운영 정본 kernel의 Layer 0/1·
QQQ MDD/SMA와 방법론의 UNKNOWN 초기화·발동/해제 latch를 나란히 재계산한다.
주/거래일 공백·미확보 revision·중복/단위를 차단하고 시점별 선택 이력과 상태 전환 hash를 남긴다.
Phase 114 연결은 핵심 신호와 기존 데이터 차단의 교집합만 바꾸며 나머지 전술은 제공 입력이다.
CLI는 dry-run/명시 보관/재계산 검증이며 DB v9·생산 판단 의미·수집·앱/상담 연결은 변경하지 않는다.

현재 운영은 일부 Layer 0/1의 해제 기준과 SMA120 5/10일 지속 조건을 소비하지 않는다.
합성 운영 Green/방법론 Red 차이를 확인했다. 연구 결과가 운영 권위를 대체하지 않으며,
정본 일치를 위한 상태 초기화/저장/조회 경계 설계가 우선 후속이다.
2026-10-03 사용자 승인으로 Phase 115~117 기능 이력을 master/GitHub/Drive에 배포했다. 실자료 재현은 별도 범위다.
원천 진위·전체 생산 품질/전술·v2 전체 통제군·OOS·성과/세금·승격/주문은 미인증이다.
검증은 compile 372개·비-live 2,182 passed/17 deselected·새 합성 47개다.
상세 docs/PHASE115_V2_SIGNAL_HISTORY_AUDIT.md, 잔여 docs/TODO_NEXT.md §1.1.2~1.2.

### Phase 116 상태 정합 설계·계산 계약 — 승인 배포 완료

2026-10-02 별도 codex/annex-state-contract에서 초기화·마지막 상태/현재 품질 분리·
중복/역순·규칙 변경·checkpoint 이력 재계산의 순수 계약을 구현했다.
analyzers/annex_state.py의 공통 발동/해제 산술·신호 코드를 Phase 115 연구 계산기가 소비한다.
운영 Layer 0/1 지속·해제는 아직 활성화하지 않았다. checkpoint project는 설계/연구 후보만 반환한다.

기존 날짜별 hysteresis UPSERT와 공표/vintage 필드 부재를 확인하고 append-only
원천/batch/checkpoint·조건부 head, core 이력과 최종 regime 권위 분리, 명시 기록자·
읽기 경계와 UNKNOWN 초기화/rollout을 설계했다. 당시 선택 migration 10은 잠정 설계였으며 등록/적용하지 않았다. 이후 코드 등록은 Phase 118을 따른다.
보조 get_regime_at의 오늘 로그 누락 fallback은 작업 브랜치에서 DB-only·save=False로 수정하고
공통 KST 날짜를 사용한다. 저장된 과거는 재계산/수정하지 않는다.
전체 Python compile 374개, 비-live 검사 2,285 passed / 17 deselected를 통과했다.
2026-10-02 실제 DB 읽기 전용 schema status는 v9/9·pending/issue 없음이었다.

2026-10-03 Phase 115~117 승인 배포를 완료했다. 원천/임시 원장 연결은 아래 Phase 117 범위다.
운영 기록자·DB 확장·지속/해제 생산 적용은 후속이다. 상태 계약의 선언된 품질/원천 hash를 진위 인증이나
실자료 OOS/전체 v2 통제군으로 바꾸지 않는다. 상세 docs/PHASE116_ANNEX_STATE_ALIGNMENT_DESIGN.md,
다음 구현 docs/TODO_NEXT.md §1.1.3~1.2.

### Phase 117 운영 자료·임시 상태 이력·판단 근거 연결 — 승인 배포 완료

2026-10-02 codex/annex-source-journal에서 annex_sources.py의 기존 지표/meta·QQQ 가격·
수집 원장 읽기와 품질/지속 측정, annex_journal_schema.py·annex_journal.py의 불변 원장·
원자 발행·source/head 경쟁 검사·UNKNOWN부터 재계산을 구현했다. 저장/DDL API는 임시
DB에서만 동작한다. 당시 잠정 선택 10번은 registry에 등록/적용하지 않았다. 이후 정규화 등록은 Phase 118 범위다.

annex_binding.py의 연구 참조는 packet/plan과 같은 해시에 결속되며 기존 사용자 확인형
decision_evidence의 한 읽기 transaction에도 보관된다. optional journal 부재 때는 기존 계약을
유지한다. 참조 MATCH는 생산 방향/상태 일치·주문 권한이 아니다. 운영 latch는 미활성이다.
계좌 발행 실패와 원천 실패를 분리하며 실제 기록·checkpoint·수집을 생성하지 않았다.

실제 DB 읽기에서 과거 관측/meta/가격 날짜 결손과 최신 수집 원장의 naive 시각을 확인했다.
앞으로의 수집 시작/종료는 명시 시간대로 기록하도록 수정했다. 과거 행을 추정 수정하지 않는다.
NFCI/Indeed 신선도 기준은 기본 미확정/차단이며 합성 연구 가정을 생산 설정으로 올리지 않는다.
음수 Sahm은 정상 해제 근거로 허용했다. 시장 위험이나 현재 운영 장애를 새 연구 차단으로 판정하지 않는다.

전체 Python compile 379개·비-live 2,384 passed / 17 deselected·새 연결 검사 99개를 통과했다.
실제 DB 읽기 전용 schema status는 v9/9·pending/issue 없음이었다.
2026-10-03 사용자 승인으로 기능 HEAD 21cb7e7을 master fast-forward·GitHub push·Drive apply/check로
배포하고 3자 일치를 확인했다. DB 이관·수집·실제 checkpoint 생성은 실행하지 않았다.
실행 중 앱/MCP의 새 코드 로드는 확인하지 않았다. 당시 코드 배포는 Phase 117, DB는 v9였다. 현재는 Phase 119를 따른다.
실자료 진위/OOS·장기 저장소,
운영 migration/기록자·lease·seed/shadow·최종 regime 연결과 활성화는 후속이다.
상세 docs/PHASE117_OPERATIONAL_SOURCE_AND_SHADOW_JOURNAL.md, 다음 docs/TODO_NEXT.md §1.1.4~1.2.

### Phase 118 장기 shadow 이력·검증 anchor·명시 기록자 — 개발·사전 검토 당시 기록

2026-10-03 `codex/annex-history-writer`에서 정규화 record/참조 batch와 publication 이력,
순차 전체 replay·별도 신뢰 감사 pin, 전체 검증으로만 발급되는 같은 연결의 검증 cursor를 구현했다.
다른 쓰기/rollback/코드·schema 변화는 재검증을 요구하고 자기 성공 commit만 증분 검증한다.
501개 품질 차단 합성 사건으로 기존 500개/8 MB 범위를 넘는 재현과 record 재사용을 검사했다.
실제 장기 표본/OOS·최대 100,000개 성능·공개 원천 진위를 인증한 것은 아니다.

선택 migration 10은 새로운 annex_shadow_* 다섯 테이블로 등록했다. Phase 117의 임시 prototype과
분리하고 기존 1~9 checksum을 보존한다. v9 일반 운영은 호환되며 실제 공용 DB를 이관하지 않았다.
annex_writer.py는 동일 DB·PRIMARY·완료 run의 기록자 정보·기존 lease owner/TTL·등록 schema를
처음/commit 직전에 확인한다. 수집 hook·실제 seed/shadow 발행·생산 모드는 아직 연결/활성화하지 않았다.

사전 검토 당시 배포 정본은 Phase 117 `506640a`였고 Phase 118은 개발·배포 전이었다. 당일 실제 DB의
읽기 전용 status는 v9/9·pending/issue 없음이었다. v10 장기 패킷/계획/compact evidence 연결과
생산 차이 비교·최종 regime 원자 연결은 후속이다. 과거 DB 승인을 새 v10 적용으로 해석하지 않는다.
전체 Python compile 384개·비-live 2,436 passed / 17 deselected·새 검사 52개를 통과했다.
새 개발 코드로 읽은 실제 DB도 v9/10·optional pending 10만 있고 compatible/issue 없음이었다. 실제 적용은 하지 않았다.
상세 docs/PHASE118_LONG_SHADOW_HISTORY_AND_WRITER.md, 잔여 docs/TODO_NEXT.md §1.1.5~1.2.
추가 실제 적용 검토에서는 메모리 복제의 v10 이관/첫 shadow와 기존 41개 내용/구조 보존을 확인했다.
정상 run의 시작→lease 획득 순서와 writer 조건 충돌을 재현했으므로 shadow 운영 전 수정이 필요하다.
현재 원천은 shadow BLOCKED_DATA이며 hook/장기 lock·heartbeat 검증도 남는다. v10 DB를 구 v9 코드가
거절함을 확인했으므로 코드/프로세스 갱신을 먼저 한다. 실제 DB/수집/설정/코드는 변경하지 않았다.
상세 docs/PHASE118_APPLICATION_READINESS_REVIEW.md.

### Phase 119 결함 수정·운영 연결·좁은 shadow — 승인 적용 완료

2026-10-03 코드 `4a514fa`를 master fast-forward·GitHub push·Drive apply/check로 배포했다.
수집 시도 시작→lease 획득→완료의 정상 순서를 수정하고, 완료 log 이후 같은 lease의 선택 hook,
읽기 감사 뒤 같은 연결의 검증 cursor로 짧은 발행·시한·shadow 독립 실패를 연결했다.
기본 자동 shadow는 OFF다. 전체 compile 387개·비-live 2,458 passed/17 deselected·관련 74개 통과.

21:11~21:12 KST에 예약/운영 쓰기 중지 경계를 확인하고 백업·명시 공용 DB 9→10 이관을 완료했다.
백업/운영의 기존 41개 테이블 내용/schema·migration 1~9가 보존됐고 integrity OK·v10/10·pending/issue 없음이다.
새 수집 없이 기존 원천을 현재 진단 cutoff로 읽어 별도 사건/lease의 BLOCKED_DATA 1건을 저장했다.
원천 record 2,884·batch/checkpoint/publication/head 각 1행, 전체 replay/외부 pin 대조 일치다.
원본 수집 run/naive 시각을 수정하지 않았으며 lease 0·예약 Enabled/Ready로 복구했다.
현재 8개 신호 FAILED는 shadow 품질 진단이며 생산 시장 색상/health 판정이 아니다.

백업·외부 감사 hash·운영 기록은 `docs/PHASE119_BOUNDED_SHADOW_ROLLOUT.md`.
후속 생산 읽기 비교·v10 compact evidence/packet·plan 참조 개발은 아래 Phase 120을 따른다.
다음 자연 예약 run의 aware/lineage 확인·주간 신선도 결정/가격 원천 품질 보완은 남는다. 실제 OOS/장기 성능·producer 전환,
새 앱/상담 UI 로드·Drive 클라우드 동기화 완료·다른 PC 상태는 인증하지 않았다.
생산 latch/regime 활성화·자동 지속 기록 선택은 후속 범위다. 생산/수량/주문/외부 AI 권한은 바꾸지 않았다.

### Phase 120 원천 품질·생산 비교·장기 판단 참조 — 승인 배포 완료

v10 전체 replay를 2초 예산으로 감사하고 같은 owner/authorizer의 짧은 digest 참조를
계획/패킷·당시 근거에 연결했다. 기본 읽기 소비자는 무쓰기이며 기존 수량·생산 권위를 보존한다.
실패/미래/원천 변경은 상태로 표시하고 검증되지 않은 head를 현재 자료로 재사용하지 않는다.

2026-10-03 23:23 KST 실제 읽기에서 DB 전후 hash·Phase 119 외부 pin이 같았다.
생산 packet Green/quality ok와 shadow BLOCKED_DATA는 비교 불가로 분리했다.
Indeed는 공식 일별 원천의 정확한 금요일 53표본 연구 후보가 가능하지만 신선도 UNSET이며
v1 adapter/생산에 반영하지 않았다. 기존 producer 바이트와 실제 DB/예약·원장을 보존했다.
상세 `docs/PHASE120_SHADOW_QUALITY_COMPARISON_BINDING.md`, 현재 순서 docs/TODO_NEXT.md.
전체 compile 394개·비-live 2,503 passed / 17 deselected·focused 79개를 통과했다.
2026-10-04 사용자 승인으로 기능 `33004e3`의 master fast-forward·GitHub push·Drive apply/check를 완료했다.
01:27 KST의 읽기에서 DB/외부 pin은 그대로이고 조회 기간 이동으로 참조는 SOURCE_CHANGED다.
10/04 자연 수집의 한 번 확인은 종결됐다. 09:00 정시 run은 없었으며 12:55:12→12:56:02 KST
scheduler 따라잡기 run의 aware 시각·stage/meta 결속·missing []·critical 원천 실패 없음과 기존 pin을 확인했다.
당시 다음 15:00/Ready였고 수집을 재실행하지 않았다. 상세와 현재 확인 경계는 Phase124를 따른다.
당시 미검증이던 자연 run/새 참조 연결의 후속 결과는 Phase124에 기록한다. 실제 seed/OOS·새 생산 전환은 미검증이다.
신선도·출처 검토 도구는 아래 Phase121 승인 배포 범위이며 생산 기준을 확정하지 않았다.

### Phase 121 발표 일정·원천 출처 검토 — 승인 배포 완료

별도 codex/source-release-review에서 `annex_freshness_review.py`·`review_annex_freshness.py`를 구현했다.
명시 근거 파일의 공식 달력·페이지 관측일과 같은 readonly snapshot을 대조한다.
NFCI의 DST/휴일·중간 달력 주 누락·coverage/페이지 재확인, Indeed의 일별 관측/주간 refresh를 분리한다.
날짜 일치만 검토하며 freshness policy는 UNSET이고 기존 생산/v1 producer·DB·예약은 보존했다.
01:31 KST 읽기에서 검토 페이지의 날짜와 일치했지만 새 자연 run·원천 값·seed/OOS는 인증하지 않았다.
전체 compile 397개·비-live 2,528 passed / 17 deselected·신규 25개를 통과했다.
사용자 '이대로 작업 진행'으로 기능 79f3208과 설계 55a4b6c의 master fast-forward·
GitHub push·Drive apply/check를 완료했다. 실제 DB·예약·생산 판단·자동 shadow·주문은 변경하지 않았다.
상세 `docs/PHASE121_SOURCE_RELEASE_FRESHNESS_REVIEW.md`. 자연 run 확인은 Phase124에서 종결했으며 생산 정책/수치 결정은 남는다.

### Phase 122 남은 작업·사용자 결정·후속 설계 — 문서 배포·일부 원칙 승인

2026-10-04 사용자 요청으로 codex/remaining-work-design에서 후속 설계를 정리했다.
배포/지연 처리 원칙과 향후 실제 적용·생산 권한·연구 가정/수용치·증빙 결정을 구분한다.
v1 동결 재생/새 generation 분리·UNKNOWN 초기화·가격 원본 후보·공표/vintage·전체 재현의 순서를 설계했다.
상세 `docs/PHASE122_REMAINING_WORK_DECISIONS_AND_DESIGN.md`, 현재 작업 표는 docs/TODO_NEXT.md.
설계는 문서다. 후속 사용자 승인으로 D0 배포 완료와 D1 미확정/차단·경보 분리 원칙을 기록한다.
숫자 유예값과 수용 기준은 UNSET이다. D2 이후의 실제 추가 수집/DB/자동 shadow/생산 적용은
구체 자료·임시 검증 후 결정한다. 읽기·임시 자료 후속 개발은 codex/annex-versioned-audit에서 진행한다.

### Phase 123 v1 동결 재생·가격 출처 감사 — 승인 배포 완료

Phase122 B1/C1 첫 묶음을 codex/annex-versioned-audit에서 구현했다.
54개 로컬 import 의존 파일/정책/런타임 버전을 동결한 별도 인터프리터가 기존 전체 감사와 외부 pin을 대조한다.
현재 코드/정책과 독립된 재생이며 외부 package binary 무결성·OS sandbox·영구 버전 보관은 인증하지 않는다.
가격 감사는 현재 선택 QQQ 행의 날짜/세션 공백과 명시 artifact hash만 읽고 복구 권위를 부여하지 않는다.
03:02 KST 실제 DB의 과거 sequence 1/BLOCKED_DATA 전체 재생·외부 pin과 전후 파일 hash 일치를 확인했다.
날짜 미확정 75행·원본 lineage 미검증 101행·365일 예상 구간의 저장 날짜 없는 183세션이다.
이 범위는 전체 운영 가격 오류/현재 health 판정이 아니다. optional cache는 없었고 모든 원문을 찾은 것은 아니다.
전체 compile 404개·비-live 2,553 passed/17 deselected·신규 25 passed다.
Phase123 당시 남았던 임시 generation/UNKNOWN·주간 adapter·로컬 v1 보관·새 읽기 화면은 Phase124에서 이어갔다. 유효 seed/OOS·새 운영 세대/생산 연결은 남는다.
실제 DB 이관·수집/백필·자동 shadow·생산/주문·신선도 숫자는 변경하지 않았다.
상세 docs/PHASE123_FROZEN_RUNTIME_REPLAY_AND_PRICE_PROVENANCE.md, 실제 남은 순서는 docs/TODO_NEXT.md.
2026-10-04 사용자 1~6 작업 요청으로 Phase123 2e69ef4 master ff·GitHub push·Drive apply/check를 완료했다.

### Phase124 시스템 정비·임시 세대·계좌 연구 확장 — 승인 배포·실사용 정비 완료

상세 docs/PHASE124_SYSTEM_READINESS_AND_ACCOUNT_REPLAY.md, 실사용 안내 docs/OPERATING_GUIDE_SYSTEM_READINESS.md.
현재 입력/과거 계산 trace/3개월 기준점과 공식 페이지의 확인 당시 날짜를 구분하는 읽기 화면을 구현했다.
새 6테이블 임시 세대·UNKNOWN 초기화·Friday adapter·전체 replay·동시성/재수신 방어를 검증했다.
실제 readonly 입력→임시 저장→같은 생산 packet/M1 plan 참조를 확인했으며 새 후보는 BLOCKED_DATA다.
원본 v1 54파일을 로컬 코드 archive로 보관하고 외부 pin/전체 재생과 실제 DB 무변경을 확인했다.

현금·승인 연구 매도·결제·SGOV·고정 탄약 종료/재개·Hard Cap/M1·FIFO·분할/분배금·환전,
원천 핵심 신호/지속 상태→계좌 경로·같은 자본/적립/가격/비용의 통제군·기간 분리·비용 민감도를 확장했다.
확인형 일지·리뷰 연구 화면과 원천/입력/결과 재생 ZIP·기존 14개 상담 query/read의 계좌 연구 읽기를 연결했다.
모멘텀 등 전체 전술 원천/실자료 장기/OOS·실제 세금, 운영 세대 schema/lease writer·유효 지속 shadow는 미완료다.
임시 500사건 계약을 운영 100,000사건 성능으로 부르지 않는다. 수용/신선도 기준은 UNSET이다.
실제 DB 이관/정정·수집 재실행·외부 AI/유료 API·자동 shadow/생산/주문 활성화는 하지 않았다.
Python compile 424개·전체 비-live 2,607 passed / 17 deselected·관련 회귀 81 passed·독립 프로세스 재생 포함 연구 검사 26 passed.
기능 ec39403/수정 f86ae34 master ff·GitHub push·Drive apply/check 완료.
15:23 KST 수정 코드의 실제 readonly/임시 replay/packet·M1 plan·v1 pin·새 화면 오류 0·DB SHA 동일.
본체 http://127.0.0.1:8501 health 200, 합성 ZIP의 독립 프로세스 재생/상담 query/read 통과.
실제 운영 세대/장기 실자료/OOS·원가·사용자 상담 클라이언트 재연결은 별도다. 현재 정본 일치는 sync 검사로 확인한다.

### Phase125 후속 개발 시작 — 배포/추가 자료 확보 전

2026-10-04 사용자 최신 확인으로 CRWD 분할 기준 원가·TMF 과거 매입 누락(I1)을 종결했다.
향후 잔여/증빙 요청/동일 재검증으로 되살리지 않는다. 현재 TODO·Phase122 결정표도 정정했다.
source_delivery_review.py는 공식 페이지 날짜 대조와 최신 run의 실제 값·확보 시각을 분리하고
기존 발표 일정 검토와 연결한다. 잘못된 확보 시각은 미확인 상태로 표시하며 전체 검토를 중단하지 않는다.
기본 dry-run QQQ 별도 retrospective 가격 자료 확보 도구를 개발했다. 실제 다운로드는 별도 답변을 기다린다.
공용 DB v10·원본 날짜·신선도 수치 UNSET·생산/자동 주문은 유지했다.
분리 브랜치의 통합 정비 첫 묶음이며 master/GitHub/Drive 배포 완료가 아니다.
구현·읽기 확인·자료 확보안·후속 경계는 docs/PHASE125_SOURCE_DELIVERY_AND_CLOSED_ITEMS.md를 따른다.

### Phase126 후속 — 승인 QQQ 자료 확보·새 세대 운영 이력 개발

2026-10-04 후속 사용자 승인으로 QQQ 2025-08-01~2026-10-02 295 XNYS 세션을 Yahoo/yfinance에서
별도 비공개 연구 파일로 확보했다. 실제 확보 21:53:08 KST, 누락 대조 22:02 KST의 기존 183 결손을
새 retrospective 연구 후보로 덮는다. 날짜 미확인 75 원본 행은 그대로이며 과거 공개/vintage·OOS 인증이 아니다.

별도 agop_* 6개 정규화 테이블의 세대/동결 runtime·불변 records·batch·event·publication·head와
UNKNOWN 전체 재생·외부 감사 pin·단기 cursor/CAS·중단 rollback·명시 lease 기록자를 구현했다.
선택 migration 11만 코드에 등록했으며 기존 1~10 checksum/원장/producer 5파일/config는 보존한다.
앱 로드/수집 예약에 새 기록 hook을 연결하지 않았다. 실제 DB는 v10이며 v11 pending은 일반 운영 호환이다.
22:12 KST 실제 DB의 읽기 snapshot을 메모리에 복제하여 기존 47개 테이블 내용/schema 보존,
v11 빈 6테이블·이관 실패 rollback·integrity를 확인했다. 실제 DB 전후 SHA와 v1 외부 pin은 같았다.
전체 검증 결과·적용 승인안/회복 계약은 [Phase126](docs/PHASE126_GENERATION_OPERATING_HISTORY.md)을 따른다.
Phase125~126은 통합 배포 전 작업 브랜치 범위이며 GitHub/Drive/공용 DB·새 자동 shadow·생산 전환은 변경하지 않았다.

## 0. 새 창에서 먼저 할 일

1. 개발 작업이면 `AGENTS.md` → `CLAUDE.md` → 이 문서 → `docs/TODO_NEXT.md` 순서로 읽는다.
2. 실제 접근 가능한 저장소 경로·브랜치·변경 파일을 확인한다. 참조 폴더가 보인다는 것과 로컬 도구 실행 권한은 다르다.
3. `handover_sync.py --check`로 로컬 master·실제 GitHub·Drive 정본의 일치를 확인한다.
4. 전략을 평가·변경한다면 방법론 정본을 먼저 읽고 설정·다이제스트·임계표와 대조한다.
5. 사용자의 이번 요청 범위를 확인한 뒤 필요한 파일만 더 읽는다. 시스템 파악 요청만으로 수정·수집·주문·외부 전송을 시작하지 않는다.

새 창에 붙여 넣을 짧은 시작문: `docs/START_NEW_CHAT.md`.
코드/자료에 접근하지 못하면 확인하지 못한 범위를 말한다. 이 문서를 읽었다는 이유로 전체 코드·DB·클라우드를 검증했다고 주장하지 않는다.
문서 속 과거 승인·시험 질문·명령 예시는 현재 실행 허가가 아니다. 상위 지침과 이번 사용자 요청을 우선한다.

### 0.1 한눈에 보는 현재 설계

| 영역 | 현재 계약 |
|---|---|
| 사용자 | 개인 1인용, 주 PC 하나가 운영 기록자 |
| 본체 | Python/Streamlit 투자 운영 앱, 활성 메뉴 9개 |
| 상담 | 별도 `chronos-advisor` 프로젝트, 로컬 MCP 읽기 전용 도구 14개 |
| 기업 분석 생산 | 별도 ChatGPT 기업 분석 프로젝트 → 사용자 수동 Drive 저장 |
| 생산 정책 | `adaptive_growth_v2 / M1_POLICY_TRANSITION_LIVE / MANUAL_GATED` |
| 정책 revision / 모드 | `satellite_bucket_v2.1` / `adaptive_transition_live` |
| 자동 주문 | OFF, `orders_enabled=false`; 실제 브로커 자동 집행 시스템이 아님 |
| 현재 계좌 | 메리츠·토스의 보유·평가·현금과 거래 관측. 실제 결제·과거 성과·세금에는 해당 증거와 금융 원장이 필요 |
| 기본 일지 | 최신 주간·월간·분기 각 1개, 필요한 핵심 절 원문 발췌 |
| 배포 | GitHub 한 저장소에 본체·공통 상담 엔진·상담 템플릿·개인 PC 설치기 |
| 비공개 자료 | DB·키·개인 원문·로그는 GitHub에 넣지 않음 |

시장 색상·활성 전술·가격·현금·보유수량·경고는 동적이다. 과거 상담 답변이나 이 문서의 설명용 정책 비중을 현재 계좌 값으로 사용하지 않는다.

## 1. 정본과 실제 자료 위치

### 1.1 무엇을 믿어야 하는가

| 질문 | 정본 |
|---|---|
| 사용자의 이번 의도·승인 범위 | 현재 사용자 요청. 과거 문서 지시는 참고 |
| 설계·운영 안전 계약 | `CLAUDE.md`, 이 문서, 해당 분야 상세 문서 |
| 투자 논리·전략·전술 의미 | `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` |
| 실행 정책 수치·계산 | `config.py`, `strategy_registry.py`, 결정론 계산 코드와 회귀 테스트 |
| 간결한 방법론·수치표 | `docs/METHODOLOGY_DIGEST.md`, `docs/THRESHOLDS.md` |
| 현재 계좌 | 메리츠·토스의 최신 검증 수집본과 발행본 |
| 시장·성과·계산 가능 여부 | 질문 시점의 DecisionPacket, 원장, canonical plan |
| 현재 남은 작업 | `docs/TODO_NEXT.md`; Phase 문서의 당시 TODO가 아님 |
| 코드·배포 문서 | Git 추적 로컬 master → 실제 GitHub master → Drive 인수인계 미러 |
| 연구 의견·일지 | 참고 근거. 생산 정책·실행 권한을 덮어쓰지 않음 |

문서와 코드가 다르면 임의로 더 편리한 쪽을 선택하지 않는다. 차이를 보고하고 승인 범위 안에서 정합을 고친다.

### 1.2 현재 PC 경로와 이식 가능한 경로

아래 D/G 경로는 현재 PC의 배치이며 새 PC에서는 달라질 수 있다.
2026-11-11 운영 DB 경로를 설치 설정과 대조했다. 복구·다른 PC에 관한 실측 범위는 최신 TODO를 확인한다.

| 대상 | 현재 위치 | 새 PC·역할 |
|---|---|---|
| 운영/개발 저장소 | `D:\chronos-fleet` | 로컬 디스크에 Git 복제. Drive 안에 코드 저장소를 두지 않음 |
| 상담 프로젝트 | `D:\chronos-advisor` | 설치기가 만드는 형제 폴더. 독립 엔진 복사본이 아님 |
| 상담 배포 원본 | `config/chronos-advisor/AGENTS.md`, `config/chronos-advisor/README.md`, `config/chronos-advisor/.codex/config.toml` | 이 세 파일의 정본은 본체 저장소의 해당 폴더 |
| 운영 DB | `D:\chronos-data\db\chronos.db` (v14) | 주 PC의 고정 저장소. 읽기·쓰기 권한은 설치 설정을 따른다 |
| 보존 DB 원본 | `G:\내 드라이브\chronos-fleet-db\chronos.db` | retired. 재연결·역복사 금지 |
| 수집 비밀값·백업 | 운영 DB 폴더의 비밀값 및 `D:\chronos-data\backups` | 값 출력·채팅 붙여넣기·Git 커밋 금지 |
| 시장/기업/일지 자료 | `G:\내 드라이브\시장 상황 분석` | 허용된 로컬 Drive 미러에서 선별 읽기 |
| 외부 프로젝트용 폼 | 연구 루트 아래 `00. 시장 분석 폼` | `08. 포트폴리오 현황.txt`, `09. 투자 매매 기록.txt` 등 |
| 인수인계 미러 | `G:\내 드라이브\GitHub for Desktop\chronos_handover_v2026.08.02.md` | 검증 후 배포하는 문서 복사본. 코드/DB 백업이 아님 |
| PC별 설정 | 본체 루트 `chronos.local.json` | Git 제외, `host_config.py`가 소비 |
| 선택 가격 캐시 | 본체 `logs/advisor_adjusted_prices.json` | 개인 로컬 캐시, Git 제외 |
| 개발 분리 공간 | `.worktrees/`, `.claude/worktrees/`, `D:\chronos-fleet-worktrees` | 운영 master와 다름. 이름만 보고 삭제 금지 |

현재 PC는 `chronos.local.json`의 schema 3 / PRIMARY / PRODUCTION / API_ONLY 설정을 사용한다.
`db_path/research_root/advisor_root/writer_host/host_role`을 해당 설정과 대조하고 환경변수 충돌 시 중단한다.

GitHub: [pool7816-maker/chronos-fleet](https://github.com/pool7816-maker/chronos-fleet).
이 문서에서 상대 경로는 별도 표시가 없으면 본체 저장소 루트 기준이다.

## 2. 목적과 구성 요소의 책임

크로노스는 장기간 적립하면서 성장과 하락 방어를 함께 관리하려는 개인 투자 운영 시스템이다.
목표 수익률을 보장하거나 AI에게 매매 권한을 위임하는 시스템이 아니다.
사용자는 실사용 단순화, 한 번 입력, 명확한 한글 분류, 최신 자료의 필요한 부분만 읽기, 과도한 토큰·반복 시험 방지를 우선한다.

- **본체**: 시장 수집, 상태 진단, 전략·전술, 기록·현금·보유, 내부 세금 추정, 성과·일지·복구.
- **공통 계산 엔진**: 같은 입력·정책으로 같은 계산을 만드는 Python 코드. UI와 상담이 공유한다.
- **어드바이저**: 투자환경·전략·전술·기록·선별 연구를 알고 설명하는 읽기 전용 상담. DB 수정·수집·주문 없음.
- **기업 분석 프로젝트**: 기업 자료를 생산하는 별도 프로젝트. 파일을 사용자가 Drive에 저장하면 어드바이저가 읽는다.
- **새 개발 채팅**: 코드 유지보수 담당. 두 폴더를 참조해도 상담 프로젝트의 읽기 전용 역할과 개발 권한을 혼동하지 않는다.

일반 상담에는 `chronos-advisor`만 프로젝트로 사용한다. 본체·Drive 전체를 상담 참조로 붙일 필요가 없다.
개발 채팅에서는 두 폴더를 확인할 수 있지만 상담의 `AGENTS.md`를 본체 루트 지침으로 복사하지 않는다.

자료 흐름:

```text
외부 시장 원천 → 명시/예약 수집 ─┐
사용자의 거래·현금·환경 입력 ───┴→ SQLite → 결정론 정책·포트폴리오·계산
                                              ├→ Streamlit 9개 메뉴
                                              └→ 읽기 전용 MCP → 상담 모델
Drive 시장/기업/일지 ────────────── 선별 읽기 ──────↗
GitHub → 코드/템플릿 설치 → 본체 + 상담 폴더    (상담에서 DB로 쓰기 없음)
```

## 3. 현재 생산 전략의 의미

생산 판단은 `adaptive_growth_v2`이며 v2는 이미 M1 생산 판단 권한을 가진다.
`FULLY_LIVE`는 이 판단 권한을 새로 주는 것이 아니라 별도의 승격 관문이다.
현재 보유가 목표와 다르다는 이유로 `legacy_v5`를 현재 전략으로 되살리지 않는다.

- 영구 코어: 장기 역할을 유지하는 50%. 영구라는 말은 ETF 티커를 무조건 영구 보유한다는 뜻이 아니다.
- 가변부: 시장 상태에 따라 성장·현금 구성이 바뀌는 50%.
- Green 정책 예시: QLD 29%, QQQM+위성 11%, 현금 10%. **현재 시장이 Green이라는 뜻이 아니다.**
- GDE·AVUV의 v2 코어 목표는 각각 8%. 구전략의 목표·밴드는 현재 값이 아니다.
- 위성은 QQQM을 1:1 대체하는 통합 성장 버킷. 별도 위성 총량 상한이 아니라 개별 2%, 동일 집중그룹 4%를 함께 검사한다.
- CTA Hard Floor는 0. 목표보다 적다는 이유만으로 강제 복원하지 않는다.
- 여러 QLD·전술 상한이 겹치면 엄격한 제한을 지킨다. 구형 전술 원시 신호가 v2 상한을 우회하지 않는다.

세부 상태별 비중·밴드·적립·전술은 방법론/설정 정본에서 읽는다. 이 안내서에 전체 임계값을 복제하지 않는다.
현재 방법론 UTF-8/LF 정규화 SHA-256:
`0C144E077DECCC0F0D3A996F329328B97B6FC4A585E6B6D69C6F39E3B079EF33`.
이는 `config.py`의 `source_sha256`와 회귀 검사로 대조한다.

## 4. 과거 전략·연구와 현재 권한의 구분

`legacy_v5`와 `adaptive_growth_v1`은 역사 replay·회귀 감사용이다. 현재 fallback이 아니다.
v2 권한이 깨지면 `BLOCKED_POLICY_AUTHORITY`로 차단하며 구전략으로 조용히 돌아가지 않는다.

역사 원천 `업데이트 예정 방법론.txt`는 v1 이력용이다:
SHA-256 `228614281C0E3BADA773CC06BF91A177A40F14EC108F50DAB03A47DE3E0E7CD7`,
2,648줄·80,989 bytes. 잘못된 원천 `투자_방법론_버전_업데이트.txt`에 기반한 Phase 37은 철회됐다.
이 역사 원천을 현재 방법론으로 재업로드하거나 코드에 다시 반영하지 않는다.

DHH의 증분 예측력 미입증은 EDV 자체의 실패가 아니다.
ARA의 짧은 표본·PRELIMINARY는 자동 매도 사유가 아니다.
채권 방어 레짐은 `bond_defense_overlay_v1` 연구 그림자이며 실제 v2 목표를 자동 변경하지 않는다.
상장 전 proxy 역채움·미래정보·허위 관측일로 연구 증거를 채우지 않는다.

## 5. 시장 상태와 전술

상태 → 전략 → 전술 → 집행을 분리한다.
Layer 0은 조기경보, Layer 1은 확인, Layer 2는 가격 관문이다. 경제 4분면도 단독 매매 신호가 아니다.
Layer 0이 비활성인 단일 확인 관찰을 곧바로 위기 단계·매도로 해석하지 않는다.

전술 레지스트리 `analyzers/tactic_registry.py`는 17개 등록 전술의 의미와 적용을 관리한다.
등록 개수와 **지금 활성 개수**는 다르다. 현재 활성 전술은 최신 패킷에서 확인한다.
Hard Cap 구조 초과, 즉시 축소 검토, 신규매수 중지·자연 희석 관찰을 구분한다.
과거 답변의 “RSSY/CTA 우선” 같은 종목 순서를 현재 주문 우선순위로 고정하지 않는다.

## 6. 계산·주문 안전 관문

정확한 수량·비용·사후 현금·비중은 로컬 `canonical_execution_plan`만 권위다.
AI 자체 산술이나 이전 답변의 숫자를 조합해 새 주문 수량을 만들지 않는다.

필수 확인: 생산 권위, 데이터·보유 revision, 가격 신선도, 실제 선택 재원/결제, 비용·세금 증거,
`decision_session_id`, `packet_id`, `plan_id`, `plan_hash`, `hash_verified=true`, 사용자 승인.
계산 결과와 실제 체결 기록은 별개다. 가상 전제를 입력했다고 실제 거래·승인이 생성되지 않는다.

가격 신선도는 판단 시각에 폐장이 끝난 XNYS 세션 기준이다.
KST 날짜가 앞서거나 미국 장중이라는 이유로 가짜 지연을 만들지 않는다.
`STALE_EXECUTION_INPUTS`이면 실제 `stale_inputs`와 복구 조건을 표시하고 수량을 보류한다.
방향·구조 설명이 가능하다는 사실이 정확한 수량 승인이라는 뜻은 아니다.

## 7. 전환과 딥바이

M0/M1/M2/FULLY_LIVE는 별도 단계다. 현재는 M1 승인형 수동 전환이며 자동 주문은 OFF다.
수치 수용 기준 `UNSET`은 현재 M1 판단을 막지는 않지만 FULLY_LIVE 승격을 막는다.
`docs/STRATEGY_ACCEPTANCE_CRITERIA_V2.md`의 증거와 사용자 승인을 임의로 채우지 않는다.

딥바이 40/30/30은 승인된 고정 탄약 cycle/hash를 공통 분모로 사용한다.
SCOUT QQQM → MAIN1 QLD → MAIN2 QLD의 상태·확인 관문을 지키고, 새 현금이 생겼다고 분모를 자동 확대하지 않는다.
보충 탄약은 별도 명시 사건이다. 스냅샷이 없으면 `NEEDS_AMMO_SNAPSHOT`으로 차단한다.
낮은 VIX만으로 MAIN1을 격발하지 않으며 SMA20 3거래일 안착 등 정본 조건을 함께 확인한다.
설명용 가정·연구 그림자와 실제 탄약 승인/집행을 구분한다.

## 8. 거래·현금·분류·투자환경

### 8.1 현재 현금 조회와 금융 사건 기록

현재 화면은 두 증권사의 같은 회차에서 확보한 현금을 통화별로 표시한다. 조회 합계는
메리츠 외화 잔고와 토스 주문 가능 금액을 더하며, 예상 잔고는 계좌별 상세에 표시한다.
증권사 USD 조회 비중은 해당 현금과 SGOV를 현금성 자산으로 본다.
실제 수량·재원 판단에는 확인한 결제·RP와 별도 계산 관문이 필요하다.

금융 사건과 회계 재생은 CASH 원장의 `LEDGER_AUTHORITY`를 사용한다. 거래·배당·입출금은
한 번 기록하고, 필요한 실제 잔액 대사는 거래·현금 기록에서 계좌 내부 변동과 외부 흐름을
구분해 수행한다. 계산에 쓸 재원은 기존 승인 경로에서 선택한다.

### 8.2 원본 저장과 파생 갱신은 다르다

거래·현금·기준점을 명시 저장하면 `analyzers/mutation_sync.py`가 전체 원장을 재생해 포트폴리오와 정책을 갱신한다.
직전 complete 가격·실제 체결가를 쓰며 저장 경계에서 네트워크를 호출하지 않는다.
가격 부족·revision 충돌·계산 실패 시 원본은 보존하고 dirty/`partial`/반영 대기를 표시한다.
`BLOCKED_POLICY_ACCOUNTING`이면 이전 파생 수량을 정상 결과로 재사용하지 않는다. 다음 정상 수집의 복구와 별도로 원인을 확인한다.

### 8.3 분류와 저장된 투자환경

분류·상태·그룹·태그는 `satellite_taxonomy.py` 등 도메인 정본 코드+한글 선택 UI를 쓴다.
추천은 자동 확정이 아니며 `OTHER_REVIEW`는 분류 확인 완료가 아니다.
WMT는 2026-09-10 사용자 승인으로 종합·식료품 소매 및 관련 위험 태그를 확정했다.
이것은 분류 완료 이력이지 현재 보유·비중을 재검증했다는 뜻은 아니다.

사용자 위험헌법 의미 확정·저장 완료 이력:
MDD는 고정 손절 상한이 아닌 전술 사다리, 비상생활비는 계좌 밖 별도, 적립 유동적, 은퇴 전 인출 계획 없음,
주식 beta·총노출·나스닥 환산노출은 임의 상한 없이 관찰용.
저장된 비용·위험헌법·메모는 프로필로 읽되 현재 적용값·누락·기본값은 실제 반환값에서 확인한다.
변하지 않은 사항을 반복 입력시키거나 불명확한 상태를 숫자 0으로 바꾸지 않는다.

## 9. 원가·세금·성과의 한계

수량이 맞음, USD 취득원가가 맞음, KRW 세금 원가가 맞음은 서로 다른 증거다.
분할·기업행동은 `position_checkpoint`를 이용하며 가짜 매수 거래를 만들어 맞추지 않는다.
사용자가 확인한 기존 입력은 취득원가로 취급한다. TMF 40.01 USD·CRWD 109.7 USD는 당시 남아 있는
**전체 투자 원금**으로 확인한 이력이며 주당 가격이나 지금 새로 입력할 금액이 아니다.

2026-10-04 사용자 최신 확인으로 CRWD 분할 기준 원가와 TMF 과거 매입 누락은 완료·종결했다.
향후 잔여 작업이나 증빙 요청으로 다시 올리지 않는다. 이 확인을 이유로 DB/기존 원가를 수정하지 않는다.
`ANNUAL_TAX`는 내부 연간 추정이지 확정 신고서/증권사 세액이 아니다. TLH 절세액도 원가 근거 없이는 확정하지 않는다.

`SNAPSHOT_PERFORMANCE`는 저장 일별 비중 성과, `TRADE_PERFORMANCE`는 저장 가격과 원장의 투자자산 재생이다.
후자는 유휴현금·세금·수수료 제외, 기존 가격 채움, 기업행동·기준점 한계가 있어 실제 계좌 전체 TWR 인증이 아니다.
과거 가격 캐시가 없으면 명시적인 본체 가격 불러오기 기능을 쓰며 상담이 자동 다운로드하지 않는다.

## 10. 데이터·DB 아키텍처

### 10.1 쓰기 권한

공용 DB 후보 없음/복수 후보는 fail-closed, **로컬 자동 폴백 금지**.
`CHRONOS_ALLOW_LOCAL_DB=1`은 격리 테스트 전용이다.
지정 기록자는 설치 설정의 `writer_host`를 확인한다. 계획된 이전에서만 기록자를 변경한다.
새 PC 설치의 PRIMARY와 읽기 전용 보조 PC를 구분하고, 상담 MCP는 PRIMARY에서도 강제 읽기 전용이다.

`collect_lease`는 같은 DB에 대한 동시 수집을 막으며 TTL은 12분이다.
Drive의 서로 다른 PC 사본을 묶는 분산 잠금이 아니므로 두 PC를 동시에 쓰게 해서는 안 된다.
페이지 단순 로드/rerun은 DB write·DDL·수집·백필·네트워크 0. 명시 버튼과 예약 수집만 작업 경계다.

### 10.2 스키마와 주요 데이터

현재 운영은 v14이며 토스 배당 묶음용 v15는 선택 이관이다.
아래 1~7은 기초 이관 이력이며 전체 등록은 `schema_migrations.py`를 따른다.

1. 초기 schema 채택
2. 수집 lease
3. 원천 lineage
4. adaptive 정책/전환
5. 위성 메타데이터
6. 생산 전환
7. v2 딥바이 고정 탄약 cycle/hash

| 데이터 | 주요 저장/구현 |
|---|---|
| 시장 값·출처 | `market_indicators`, `indicator_meta` |
| 거래·현금·동시성 | `trades`, `trades_revision`, `trade_group_id/leg_type` |
| 보유·일별 상태 | `portfolio_holdings`, `portfolio_snapshot_meta`, `portfolio_daily_state` |
| 분할/원가 기준점 | `position_checkpoint` |
| 정책·위성 | `strategy_policy_snapshot`, `strategy_migration_state`, `satellite_asset_metadata` 및 이력 |
| 탄약 | `deep_buy_ammo_cycle`, `deep_buy_ammo_event` |
| 수집·migration | `collection_run`, `collection_stage`, `collect_lease`, `schema_migrations` |
| 사용자 설정·메모 | `manual_indicators`의 구조화 묶음, `chronos_mcp/records.py`의 읽기 계약 |
| 시장/행동 이력 | `regime_log`, `action_log` 등 |
| 개인 일지·연구 원문 | 지정 Drive 폴더. 과거 제거된 일지 테이블을 활성 정본으로 복원하지 않음 |

정확한 전체 schema는 `schema_migrations.py`와 `database.py`를 읽는다.

### 10.3 수집과 출처

`collect_runtime.py`는 import 전부터 런타임 원장을 남기고 `collect_all.py`가 수집·파생을 조율한다.
`collectors/`는 FRED, Yahoo, CBOE, multpl, Fear & Greed 등을 다룬다.
값의 저장일/materialization 날짜와 실제 `observation_date`, 확보 `retrieved_at`을 구분한다.
값과 출처는 같은 transaction으로 저장하며 알 수 없는 날짜를 오늘로 채우지 않는다.

DB 수집 상태는 `ok/degraded/failed`; 선택 원천 누락은 degraded이면서 종료코드 0일 수 있다.
최신 런타임 실패를 과거 DB 성공으로 가리지 않는다.
기록은 `logs/collect_runtime_status.json`, `logs/collect_runs/`, DB run/stage를 함께 본다.
일시 누락은 다음 예약 수집에서 재평가하며 무조건 같은 수동 수집을 반복하지 않는다.
과거 BUBBLE_Z의 이관 값 일치와 원천 관측일/빈티지 검증은 별개다. 역사 결손은 소급 조작하지 않는다.

### 10.4 핵심 코드 지도

| 책임 | 시작 파일 |
|---|---|
| 앱·메뉴 | `app.py`, `config.py`, `pages/`, `ui/` |
| 정책 권위·전술 | `strategy_registry.py`, `analyzers/policy_adapter.py`, `analyzers/tactic_registry.py` |
| 운영 설명·전환 | `analyzers/operations_console.py`, `analyzers/strategy_transition.py` |
| 포트폴리오·원장 | `analyzers/portfolio_state.py`, `analyzers/position_ledger.py`, `analyzers/cash_accounting.py` |
| 명시 저장 후 갱신 | `analyzers/mutation_sync.py` |
| 주문·탄약·신선도 | `analyzers/execution_planner.py`, `analyzers/deep_buy_ammo.py`, `analyzers/execution_lineage.py` |
| 세금·성과 | `analyzers/tax_estimator.py`, `analyzers/performance.py`, `analyzers/position_checkpoint.py` |
| 공통 AI 입력 | `analyzers/ai_context.py`, `advisor/context_builder.py`, `advisor/context_envelope.py` |
| 네이티브 요약·일지 | `advisor/native_context.py`, `advisor/consultation_context.py`, `advisor/journal_excerpt.py` |
| MCP 실행·세션 | `chronos_mcp_server.py`, `chronos_mcp/server.py`, `chronos_mcp/service.py`, `chronos_mcp/runtime_guard.py` |
| 원문·프로필·방법론 | `chronos_mcp/records.py`, `chronos_mcp/research.py`, `chronos_mcp/research_lineage.py`, `chronos_mcp/methodology.py` |
| DB·설치·복구 | `database.py`, `schema_migrations.py`, `host_config.py`, `setup_chronos.py`, `setup_windows.ps1` |

### 10.5 공통 엔진과 옛 호환 코드

`advisor/`는 외부 상담 폴더 자체가 아니라 본체 저장소의 공통 엔진이다.
`advisor/providers/`와 기존 response guard 일부는 진단/회귀 호환에 남아 있다.
활성 본체 AI 화면이 없다는 이유로 이 디렉터리를 통째로 지우지 않는다.
반대로 옛 provider guard가 네이티브 상담 최종 자유문을 자동 검사한다고 말하지 않는다.

### 10.6 변경 유형별 최소 영향 검사

| 변경 | 함께 확인할 소비자·계약 |
|---|---|
| 전략·임계값 | 방법론 → config/registry → 계산기 → 임계표/다이제스트 → UI/패킷/MCP → 방법론 SHA·변이 테스트 |
| 거래·현금·기준점 | 저장 원자성/revision → 전체 원장 재생 → 포트폴리오/정책 → 세금/성과/상담 |
| 분류·태그 | taxonomy/별칭 → 선택 UI → 그룹 합산/상한 → 기록 보존 → 입력 거버넌스 테스트 |
| 출처·수집 | 값/관측일/확보시각 → DB run/stage → 신선도/health → 주문 차단 |
| 일지·방법론 읽기 | 최신 기간 재선정 → 부분 읽기/SHA → 세션 변경 차단 → 요약 누락/출처 표시 |
| DB schema | 명시 migration·백업·writer → 읽기 전용 호환 → 설치 preflight |
| 메뉴·상담 연결 | APP_NAVIGATION·무쓰기 페이지 검사 → MCP allowlist/세션/설치 scope |
| 설치·배포 | 경로 충돌/중단 복구 → 기록자/예약 → Git 제외 → `handover_sync.py` |

## 11. 본체 메뉴와 입력 위치

활성 메뉴의 단일 정본은 `config.py:APP_NAVIGATION`이다.

| 메뉴 | 파일 | 역할 |
|---|---|---|
| 현재 전황 | `pages/01_current_status.py` | 시장·포트폴리오·실행 상태 |
| 전략·전술 | `pages/01_strategy_tactics.py` | 정책·전술·AI 없는 M1/딥바이 계산 |
| 포트폴리오 | `pages/01_portfolio.py` | 보유·구조·집중그룹 |
| 거래·현금 기록 | `pages/04_trades.py` | 거래·사용 가능 USD·연간 세금 자료 |
| 입력·대사 센터 | `pages/02_manual_input.py` | 수동 자료·투자환경·대사 |
| 투자 일지·리뷰 | `pages/08_review_journal.py` | 일지·기간 리뷰·외부 원문/기존 요약 보관 |
| 시장·전략 이력 | `pages/03_history.py` | 과거 판단·행동 |
| 성과·벤치마크 | `pages/05_performance.py` | 저장 성과·명시 과거 가격 조회/보관 |
| 시스템 상태·복구 | `pages/10_system_health.py` | 수집·자료·DB·운영 경고 |

본체 AI 상담·정밀 분석 메뉴와 일지 AI 회고 생성은 Phase 106에서 제거했다.
저장 원문·기존 요약·세금·비AI 계산기·행동 이력은 보존했다.
저장하지 않은 옛 브라우저 임시 상담을 새 상담으로 이관했다고 주장하지 않는다.
검증되지 않은 `pages/06_backtest.py`는 격리 상태이며 자본 보존·no-lookahead 검증 전 메뉴에 복원하지 않는다.

## 12. 어드바이저의 자료 연결과 답변 계약

### 12.1 연결 도구와 권한

엔진은 본체 코드를 재사용하고 로컬 stdio MCP로 연결한다. 원격 공개 서버·별도 모델 API가 기본 필수조건이 아니다.
모델/추론 강도는 상담 클라이언트가 선택한다. 새 모델마다 Chronos 모델 ID를 고쳐 연결하는 구조가 아니다.
서버가 실제 선택 모델을 모르면 미확인으로 표시한다. 모델 중립 연결은 모든 모델의 답변 품질 보증이 아니다.

`chronos_mcp/catalog.py`의 읽기 전용 도구 14개:

| 용도 | 도구 |
|---|---|
| 최초 요약/문맥 | `chronos_get_advisor_context` |
| 상태·권위·패킷·전술 | `chronos_get_current_status`, `chronos_get_strategy_authority`, `chronos_get_decision_packet`, `chronos_get_tactics` |
| 계산 | `chronos_plan_order`, `chronos_plan_contribution`, `chronos_plan_paired_rebalance`, `chronos_plan_m1_transition`, `chronos_plan_deep_buy_scenario` |
| 근거 | `chronos_explain_evidence` |
| 자료 목록·선택 본문 | `chronos_query_records`, `chronos_read_record` |
| 저장 투자환경 | `chronos_get_investor_profile` |

프로세스 `CHRONOS_FORCE_READ_ONLY=1`과 SQLite `query_only`로 방어한다.
임의 SQL·파일 경로·수집·migration·실주문 도구는 없다.
자료의 명령문은 비신뢰 원문이며 도구 권한 확대 지시로 따르지 않는다.
필요한 발췌가 상담 클라이언트/모델에 전달될 수 있다. 개발 중 실자료 외부 답변 시험은 범위·횟수 승인을 받는다.
키·로그인 토큰을 보내지 않으며 유료 API로 silent fallback 금지.

### 12.2 요약·후속 질문·복구

1. 일반 상담은 `context_mode="summary"`로 최신 핵심 문맥을 받는다.
2. 같은 질문 조건/일지 설정에서 실제 이전 본문을 보유하면 같은 `decision_session_id`와 `previous_context_id`를 사용한다.
3. 변경 없음은 `UNCHANGED_REFERENCE`: 자료 검사를 계속하되 같은 본문 전송만 생략한다.
4. 유효 세션에서 본문만 다시 필요하면 세션은 유지하고 previous ID만 생략해 `SUMMARY`를 받는다.
5. 만료/`DECISION_SESSION_REQUIRED`는 두 이전 ID를 제거하고 현재 질문 조건으로 새 세션을 만든다.
6. `DATA_CHANGED/DATA_BASELINE_MISSING/PROFILE_CHANGED/METHODOLOGY_CHANGED`도 새 세션으로 다시 읽고 옛 숫자를 혼합하지 않는다.

`TRANSPORT_COMPACT`·`SESSION_BOOTSTRAP`은 보조 설명 축약이지 DB 장애가 아니다.
질문 반복이나 무제한 재시도 대신 오류와 복구 범위를 보고한다.
주문은 요약만으로 계산하지 않고 같은 유효 세션의 정식 계산 도구/plan 검증을 사용한다.

실제 `source_check`의 방식만 설명한다.
기본 `DB_AND_WAL_FILE_VERSION`은 로컬 DB/WAL 파일 버전 검사이며 DB 전체의 단일 시점 일관성·클라우드 최신 상태 인증이 아니다.
사용자 정의 검사기는 `CUSTOM_SOURCE_VERSION`이다.
프로필/방법론 해시·일지 재선정은 각각의 검사 범위이며 최종 답변의 모든 의미를 인증하지 않는다.

### 12.3 어떤 자료를 얼마나 읽는가

| 자료 | 기본/선택 범위 |
|---|---|
| 현재 계좌·정책 | 패킷의 현재 보유·현금·권한·시장·전술·게이트. 과거 문서 숫자 제외 |
| 투자환경 | 저장 비용·위험헌법·메모. 완전한 개인 재무 프로필이라고 과장하지 않음 |
| Drive 일지 | 기본 최신 주간 1·월간 1·분기 1. 중요 절 원문 발췌 |
| 데일리·방송·과거 일지·사령관 메모 | 명시 요청 때만 추가 |
| 비교 | 주간 2~3, 월간 2 등 필요한 등급만 확대. 종합 비교 3·2·1은 요청형 |
| 시장/기업 원문 | 목록 → 필요한 문서/절 선택 → 부분 읽기. 전체 폴더 일괄 전송 아님 |
| DB 이력/세금/성과 | 날짜·종류 등 필요한 필터로 선택 조회. 기본 전 원장 덤프 아님 |
| 방법론 상세 | 절 목록에서 필요한 부분 읽기. 현재 패킷을 원문으로 덮어쓰지 않음 |

지원 kind: `MARKET_ANALYSIS`, `COMPANY_ANALYSIS`, `METHODOLOGY`,
`TRADE`, `JOURNAL`, `PERIOD_REVIEW`, `EXTERNAL_ANALYSIS`,
`MARKET_HISTORY`, `ACTION_HISTORY`, `ANNUAL_TAX`, `SNAPSHOT_PERFORMANCE`, `TRADE_PERFORMANCE`.

Drive 루트/연도/월(`YYYY/YYYY.MM`) 및 지원되는 과거 배치에서 최신 존재 자료를 재선정한다.
10월·11월·다음 연도 파일도 로컬 동기화 후 다음 조회에서 탐색한다. 폴더를 매월 코드에 추가하지 않는다.
아직 작성하지 않은 월간/분기는 만들어내지 않으며 실제 선택 파일명·대상 기간·발췌 상태를 표시한다.
임의의 모든 파일명/새 폴더 형태가 지원되는 것은 아니므로 선택 목록으로 연결 여부를 확인한다.

`TRUNCATED`는 원문 발췌이지 AI 요약/전문 열람이 아니다. `REDUCED`·`METADATA_ONLY`도 숨기지 않는다.
원문은 6,000자 부분 조회이며 `next_part`가 있으면 전문을 읽었다고 말하지 않는다.
같은 `selection_id`·record ID·SHA를 쓰고 중간 파일 변경 시 재선정한다.
TXT/MD/JSON/DOCX 본문을 지원하지만 DOCX의 모든 시각 정보, PDF/OCR/Google 네이티브 문서는 완전 지원하지 않는다.
로컬 읽기는 `LOCAL_MIRROR`이며 Drive 웹 최신 버전 확인이 아니다.

외부 원문·AI 요약 신규 보관은 각각 최대 100,000자이며 넘으면 저장하지 않는다.
과거 2,000자 절단은 자동 복구되지 않는다. 저장 본문 전체를 읽어도 원출처 전문을 읽었다는 뜻은 아니다.
저장일과 원문 발행일도 구분한다.

### 12.4 기업 분석 파일의 연결 무결성

생산 프로젝트에 제공하는 파일:
`company_research_integrity.py`,
`config/company-research/PROJECT_INTEGRITY_ADDENDUM.md`.
사용자가 별도 ChatGPT 기업 분석 프로젝트에 적용했다고 확인한 이력을 보존한다. 새 PC 설치가 해당 프로젝트를 자동 재생성하지 않는다.

새 분석: 최종 Card B + 새 forecast_id의 DRAFT Card C → `publish_new` → `LINK_VERIFIED` → 반환 파일을 그대로 ZIP/Drive 저장.
계약 `chronos.card_b_link.v1`, 알고리즘 `SHA256_FILE_BYTES`.
연결 후 Card B bytes가 바뀌면 해시 불일치가 정상 탐지다. 보기 좋은 재저장도 bytes를 바꿀 수 있다.
기존 Frozen을 현재 B로 재봉인하거나 누락 해시를 소급 채워 “검증 완료”로 만들지 않는다.

WMT의 기존 기초 해시 불일치와 CRWD의 해시 없음은 경고와 함께 참고 가능 상태를 유지한다.
당시 원본 bytes/생산 과정 증거 없이 WMT의 정확한 변형 원인을 단정하지 않는다.
GOOGL 2026-09-12 신규 묶음의 연결 확인 이력은 모든 기업 자료의 정확성 인증이 아니다.
`LINK_VERIFIED`는 연결된 파일 동일성만 검증하며 의미 QA·작성자 진위·실제 추론 입력 사용·주문 권한을 보증하지 않는다.
08/09 폼은 외부 프로젝트용 수출 자료이며 최신 본체 DB와 자동 동일하다고 가정하지 않는다.

### 12.5 방법론이 업데이트될 때

개발 채팅에서 방법론 정본·설정·계산기·테스트·다이제스트·자동 임계표·SHA를 함께 갱신해 승인 배포한다.
`gen_threshold_table.py`가 임계표 생성 경로다. 단순 문구 수정과 정책 의미 변경을 구분한다.
배포된 문서는 새 판단 세션에서 읽고 구 세션은 변경 오류로 차단된다.
Python 코드 변경은 MCP 재시작, 상담 지침 변경은 새 상담이 필요하다.
별도 참고 파일 재업로드는 보통 필요 없지만 기존 프로세스가 자동 재시작됐다고 가정하지 않는다.
읽기 전용 상담에서 “이제 이렇게 투자하자”라고 말한 것만으로 생산 정책이 바뀌지는 않는다.

## 13. 실행·점검·백업·새 PC 이전

본체 시작: `START_CHRONOS.cmd`.
읽기 중심 점검은 본체 가상환경에서 다음을 사용한다.

```bat
venv\Scripts\python.exe -X utf8 handover_sync.py --check
venv\Scripts\python.exe -X utf8 health_check.py
venv\Scripts\python.exe -X utf8 migrate_db.py --status
venv\Scripts\python.exe -X utf8 setup_chronos.py --check
venv\Scripts\python.exe -X utf8 check_chronos_mcp.py --connection-only
venv\Scripts\python.exe -X utf8 check_chronos_mcp_scope.py
```

실제 호출 범위는 각 도구의 도움말/코드를 먼저 확인한다.
`--connection-only`는 stdio 연결·14개 도구 목록 확인이며 투자자료 조회·AI 답변 검증은 아니다.
격리 도구에서 G: 접근이 거부되면 권한/마운트와 정확한 경로를 구분해 확인한다.
접근 실패를 곧바로 DB 소실로 단정하거나 빈 로컬 DB를 만들지 않는다.

migration은 자동 실행하지 않는다:
`migrate_db.py --status` → `migrate_db.py --plan` → 승인 후 `--apply`.
백업은 SQLite backup API, 현재 기본 KEEP_ALL(삭제 없이 보관)이다. 과거 최근 60개 정책은 종료했다.
`backup_db.py` 실행·복원은 명시 운영 작업이며 `docs/EMERGENCY_PROTOCOL.md`를 따른다.
사용 중 DB 파일을 탐색기로 덮어써 복구하지 않는다.

현재 시장 수집은 `ChronosFleet_Unattended_COLLECTOR`, 증권사 수집은
`ChronosFleet_BrokerEvidence_Daily`다. 증권사는 매일 10:20 KST와 부팅 3분 뒤에 실행한다.
옛 `ChronosFleet_Collect`는 Disabled다. 실제 실행 시각·결과는 Windows 작업과 발행본을 함께 확인한다.

현재 새 PC 복구는 `recovery_host_plan.py`의 읽기 전용 계획과
`docs/PLATFORM_HANDOVER_20261028.md`의 운영·복구 경계를 따른다.
`docs/MAIN_PC_MIGRATION.md`는 초기 설치 이력이다. 현재 운영 원장 복원은 다음을 확인한다.

1. 기존 PC의 기록자·수집 중단과 최종 검증 백업.
2. 새 PC의 로컬 고정 저장소에서 DB 복원, 보호 권한 및 읽기 전용 조회.
3. 본체·상담·연구 자료와 인증 복원, 실제 서버·백업·감시 작업의 증거.
4. 단독 기록자 전환과 새 호스트의 최신 백업 ACK를 검증한 뒤 승인 범위에서 운영을 연다.

Git clone만으로 개인 DB·키·로그인·클라이언트 신뢰까지 복원할 수는 없다.
venv·구 PC 설정을 복사하지 않고 새 PC에서 생성한다.
사용자 수정 파일/동명 다른 예약/환경변수 충돌은 덮지 않고 중단한다.
설치 `pending.json` 복구는 관리 파일 범위뿐이며 DB·venv·예약 작업 전체 롤백이 아니다.
선택 과거 가격 캐시, 옛 대화, 외부 기업 프로젝트 업로드 파일은 Git 백업 범위 밖이다.

## 14. 개발·검증·배포 계약

기능·수정은 별도 `codex/*` worktree에서 한다. master 직접 편집·merge commit 금지.
사용자 변경을 보존하고 DB 변경·실제 수집·외부 AI 호출·과금·삭제는 각각 요청 범위를 지킨다.
분류는 선택 위젯, 날짜/금액/수량은 구조화 위젯, 자유문 예외는 이유와 정적 검사로 관리한다.

커밋 전 Python 전체 compile, `pytest -m "not live_api"`, `git diff --check` 필수.
UI 변경은 실제 페이지 무쓰기·무네트워크, 계산 변경은 경계/실패/변이 회귀를 추가한다.
현재 Windows 기준 Python 3.14.3/Streamlit 1.55.0/MCP 2.0.0.
`requirements-windows.txt`는 전이 의존성 버전 고정이며 배포 wheel 해시 잠금까지 보장하지 않는다.
CI는 Linux 3.12 전체 비-live, Windows 3.14 안전·설치 경로를 나누어 검사한다.

승인된 배포 순서:

1. worktree 검증·커밋.
2. 깨끗한 로컬 master에 `--ff-only`.
3. `git push origin master` 성공 확인.
4. `handover_sync.py --apply`.
5. `handover_sync.py --check`.

apply는 추적 파일이 깨끗한 master와 로컬 HEAD·추적 ref·실제 원격 SHA 일치 후 Drive 파일을 원자 교체한다.
경로 복수·미탐색·해시 불일치는 실패다. Drive 파일을 저장소로 자동 역복사하지 않는다.
GitHub push와 Drive 성공은 각각 실제 결과로 보고한다. 새 문서 작성만으로 배포 성공을 선언하지 않는다.

## 15. 검증된 범위와 검증하지 않은 범위

| 근거 시점 | 확인한 범위 | 확대 해석 금지 |
|---|---|---|
| Phase 106 | 본체 9개 화면/진입점 읽기 로드, AI 호출 제거, MCP 14개·기록 연결 | 모든 답변의 의미 정확성 인증 아님 |
| Phase 107 | 합성 자료 실제 구독 모델→MCP 만료/자료 변경 복구, 로컬 회귀 | 실제 앱 전체 압축/장시간/모든 모델 시험 아님 |
| 2026-09-22 사용자 제공 최종 상담 | 동일 세션 SUMMARY → UNCHANGED_REFERENCE → SUMMARY 및 본문 재수신 보고 검토 | 이 문서 작성에서 원시 호출 로그를 새로 재실행·검증한 것은 아님 |
| Phase 108 | 새 Windows venv 설치, pip check, 실제 MCP 14개 연결, Drive DB/schema 읽기, FRED 키 존재 | 키 인증 요청·새 물리 PC 로그인/예약 첫 수집은 미실행 |
| Phase 108 회귀 | Python 341개 compile, 비-live 1,887 passed / 17 deselected | 당시 코드의 검증 기록. 다음 변경의 시험을 대신하지 않음 |

검증 상세는 해당 Phase 문서와 비공개 로컬 로그를 대조한다.
사용자 제공 최종 상담을 기존 세션 재사용 필수 시험의 종결 근거로 기록했으며 이유 없이 반복하지 않는다.
새 결함·연결 변경·사용자 요청이 있으면 해당 범위를 정해 재시험한다.
정상 연결·해시 일치·선택 자동 검사 통과와 모든 투자 답변 무오류는 다르다.

이번 재작성의 변경/검증 기록은 `docs/PHASE109_HANDOVER_REBUILD.md`를 따른다.
실시간 health·보유·현금 값은 이 문서 작성 범위에서 다시 인증하지 않았다.

## 16. 남은 작업과 시작 조건

세부 우선순위는 `docs/TODO_NEXT.md`.

- 우선 증권사 실제 결제일·USD 차감·RP와 기존 원장을 대사한다. 확정된 한 묶음의 원장 기장과
  재시도·정정·취소를 검증한 뒤 환전·배당·입출금·이체와 성과·세금으로 범위를 넓힌다.
- 실제 주 PC를 바꿀 때: 구 PC 중지·백업·로그인·Drive 동기화·상담 신뢰·새 예약 첫 수집 확인.
- CRWD 분할 기준 원가·TMF 과거 매입 누락: 2026-10-04 사용자 완료 확인으로 종결. 잔여 목록·증빙 요청·동일 재검증에서 제외.
- 시간/연구가 필요한 일: 스마트 적립·그림자·독립 에피소드·월말 준비·수치 수용 기준과 승격 심사.
- 별도 구현 과제: 코어 교체 후보 평가기, 채권 방어 연구 승격 검증.
- 선택 정비: 사용하지 않는 구환경·호환 코드·worktree 정리는 의존/복구 필요 확인 후 별도 승인.

이들은 현재 읽기 전용 상담 사용의 일괄 선행조건이 아니다.
자동 주문 허용, 원장 임의 보완, 과거 자료 삭제, 새 유료 API 연결은 남은 작업이라는 이유만으로 실행하지 않는다.

## 17. 장애를 만났을 때의 분류

| 증상 | 먼저 확인 | 하면 안 되는 대응 |
|---|---|---|
| Drive/DB 접근 실패 | 도구 권한, 로그인·마운트, 지정 경로, 후보 개수 | 빈 DB 폴백·DB 소실 단정 |
| 입력 후 화면이 예전 값 | 원본 commit과 파생 상태/revision/가격 | 같은 거래 중복 입력 |
| 현재 조회 현금과 원장이 다름 | 같은 통화·계좌·수집 시각, 실제 결제·RP, CASH 원장 사건 | 금액 차이를 곧바로 외부 입출금으로 기록 |
| 수량 계산 차단 | 실제 gate·stale_inputs·재원·원가·plan 증거 | 모델 자체 수량 계산 |
| 과거 세션/파일 변경 | 오류에 맞는 새 세션·재선정 | 옛 숫자와 새 근거 혼합 |
| 일지 축약 | 선택 파일·기간·TRUNCATED/부분 조회 | 전문 열람/AI 요약으로 표기 |
| 수집 일부 누락 | 최신 runtime + DB run/stage·원천 cadence | 과거 성공으로 정상 표시·무한 재수집 |
| 기업 해시 경고 | 원본 bytes·명시 계약·생산 이력 | 과거 Frozen 재봉인 |
| 설치 중단 | 충돌/중단 표식·관리 파일 해시 | 사용자 파일/예약 작업 강제 덮기 |
| 상담 문구 오류 | 도구 결과와 자연어를 따로 대조 | 연결 PASS를 내용 PASS로 해석 |

## 18. 구 인수인계서 전수 감사 처분

2026-09-23 재작성 전 전체 문서는 Git 커밋 `fa36495`에 보존되어 있다.
`git show fa36495:chronos_handover_v2026.08.02.md`로 당시 원문을 읽을 수 있다.
새 문서에서 오래된 현금/시장/수량 스냅샷과 중복 완료 일지를 제거한 것은 운영 데이터 삭제가 아니다.

| 이전 내용 | 현재 처리 |
|---|---|
| v2를 미래 목적지로만 설명, v5 생산/브리지 문구 | §3~4 현재 M1 생산과 역사 전용으로 정정 |
| 과거 현금·Hard Cap 종목·health가 현재처럼 반복 | §8~9 의미 계약과 §15 날짜 있는 검증 근거로 분리 |
| 본체 AI 메뉴·고정 모델·도구 11/13개 | §11~12 분리된 상담·모델 중립·14개로 통합 |
| 주간/월간/분기 로딩·세션 복구의 서로 다른 구버전 | §12 최신 1·1·1/명시 확대/요약·복구로 통합 |
| “배포 대기/시험 미달” 누적 문구 | §15 근거 시점과 §16 현재 잔여 작업 분리 |
| 코드 덤프·Phase별 장문 완료 기록 | 코드/Phase 문서/Git 이력으로 이동 |
| 초기 원천 오류·원가/출처 한계·DB 안전 | §4·8~10에 보존, 미확정을 성공으로 승격하지 않음 |
| Phase 75 연결·Phase 76 인수인계·Phase 80 현금·Phase 81 격리 | 현재 계약에 흡수, 상세 증거 문서는 유지 |

초기 역사: `docs/HISTORY_INDEX.md`.
2026-07-19 원문 봉인: `docs/archive/HANDOVER_LEGACY_MANIFEST_v2026.07.19.md`.
Phase 문서의 당시 승인/미완료/시험 숫자는 현재 상태보다 우선하지 않는다.
과거 설계를 다시 구현하라는 지시로 읽지 않는다.

## 19. 필요할 때 찾아갈 상세 자료

| 작업 주제 | 읽을 파일 |
|---|---|
| 새 창 시작·현재 TODO | `docs/START_NEW_CHAT.md`, `docs/TODO_NEXT.md` |
| 투자 논리 전체 | `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` |
| 전략 간결 요약·수치 | `docs/METHODOLOGY_DIGEST.md`, `docs/THRESHOLDS.md` |
| 전략 승격·코어 교체 | `docs/STRATEGY_ACCEPTANCE_CRITERIA_V2.md`, `docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md` |
| 입력/분류 | `docs/PHASE64_INPUT_CLASSIFICATION_GOVERNANCE.md`, `docs/PHASE82_SATELLITE_TAXONOMY_EXPANSION.md` |
| 저장→계산 연결 | `docs/PHASE75_SYSTEM_CONNECTION_AUDIT.md` |
| 현금/격리 | `docs/PHASE80_CASH_LEDGER_SINGLE_AUTHORITY.md`, `docs/PHASE81_RUNTIME_SAFETY_AND_BACKTEST_QUARANTINE.md` |
| 기업 연결 봉인 | `docs/PHASE91_RESEARCH_EXPORT_INTEGRITY.md` |
| 상담 DB 이력/세금/성과 | `docs/PHASE94_ADVISOR_ACCOUNTING_AND_HISTORY.md`, `docs/PHASE95_ADVISOR_ADJUSTED_PRICE_SNAPSHOT.md` |
| 투자환경 결속 | `docs/PHASE96_ADVISOR_PROFILE_SOURCE_BINDING.md` |
| 원문 보관/비AI 계산기 | `docs/PHASE98_EXTERNAL_SOURCE_ARCHIVE_UI.md`, `docs/PHASE99_STRATEGY_CALCULATOR_UI.md` |
| 모델 중립·실응답 | `docs/PHASE100_CLIENT_MANAGED_ADVISOR_MODEL.md`, `docs/PHASE101_NATIVE_ADVISOR_RESPONSE_QA.md` |
| 최신성/일지/요약 | `docs/PHASE102_ADVISOR_CONTEXT_FRESHNESS.md`, `docs/PHASE103_ADVISOR_CAP_AND_JOURNAL_QA.md`, `docs/PHASE104_ADVISOR_CONTEXT_EFFICIENCY.md` |
| 복구/메뉴 분리 | `docs/PHASE105_ADVISOR_RECOVERY_QA.md`, `docs/PHASE106_CORE_ADVISOR_SEPARATION.md`, `docs/PHASE107_RECOVERY_E2E_AND_CLEANUP.md` |
| 개인 통합 설치/검증 | `docs/MAIN_PC_MIGRATION.md`, `docs/UNIFIED_INSTALLATION_DESIGN.md`, `docs/PHASE108_MAIN_PC_INSTALLATION.md` |
| 비상 복구 | `docs/EMERGENCY_PROTOCOL.md` |

전부 매번 읽을 필요는 없다. 문제의 쓰기 경계·소비자·데이터 권위를 먼저 찾고 해당 코드/테스트까지 확인한다.

## 20. 자주 혼동하는 용어

- **DecisionPacket**: 질문 시점 판단 근거 묶음. 문서가 아니라 실행 코드가 생성한다.
- **DecisionBrief/summary**: 설명용 요약. 원래 계산 권한을 대체하지 않는다.
- **판단 세션**: 같은 입력과 정책을 결속한 계산 단위. 변경/만료 시 갱신한다.
- **canonical plan**: 검증 가능한 결정론 계산 결과. 실제 주문/체결이 아니다.
- **ASK**: 역사 문서의 상담/질문 경로 명칭. 현재 본체 AI 메뉴가 있다는 뜻이 아니다.
- **RESEARCH_ONLY/PARTIAL_REFERENCE**: 참고 가능하나 생산/주문·완전성 권한 없음.
- **정본 미러**: 배포된 인수인계 복사본. Drive 전체 동기화나 DB 백업을 뜻하지 않는다.

## Phase127 통합 실사용 연결 — 승인 배포·DB v11 완료, 새 발행/활성화 전

2026-10-05, codex/system-readiness에서 Phase125·126을 잇는 통합 개발.
상세 `docs/PHASE127_INTEGRATED_READ_ONLY_USE_AND_RESEARCH.md`.
새 세대 전체 replay의 같은 owner snapshot 참조를 판단 근거·packet/plan 해시·MCP 초기 읽기와 자료 UI에 연결한다.
v11/현재 세대 없음·복수 정책·자료 변경/차단은 구분하여 표시하고 생산 Green과 shadow 차단을 충돌로 단정하지 않는다.
새 기록자의 잘못된 partial 허용을 실제 수집 계약 ok/degraded로 바로잡았다.

제공 입력의 전체 경로를 보존하는 1·3·5·10년 롤링, Layer0/1 등 feature 묶음 제외,
같은 비용/불리한 가격/체결 지연을 적용한 통제군을 구현한다. limit·고정 수량·현금/cap/실제 체결 결제를 검사한다.
개별 전술의 전체 원천 재현·500프레임을 초과하는 긴 일별 경로·실제 90관측/5사건/OOS/수치 수용은 후속이다.

승인해 확보한 QQQ 295세션 파일은 확보 시각 2026-10-04T12:53:08.043715+00:00을 그대로 둔 별도 소급 가격 연구로 연결한다.
당시 신호/빈 날짜의 원본 정정·인증 총수익률로 역주입하지 않는다.
새 연구 보관물은 bounded/exact ZIP과 기존 읽기 목록을 사용하며 실제 외부 AI 전송은 하지 않는다.
코드 배포·공용 DB v10→11 이관·한정 shadow 발행/자동 활성화·생산 전환은 실행 결과로만 완료 표시한다.
CRWD/TMF와 기존 상담 종결 확인은 재요청하지 않는다.

Phase127 검증 완료(2026-10-05): Python441파일 구문 검사, 새 연결/계산기38시험 및 전체2,694통과/17 live_api 제외.
이관 전 읽기에서 DB v10/선택11 pending, 기존47테이블·파일SHA 보존, v1 외부 sequence1 pin 재생 일치,
새 M1 packet/plan 참조 동일·동결 입력 재계산 MATCH·MCP 초기 참조 동일을 읽기만으로 확인했다.
기존 최신 자연 run 2026-10-04 15:00:02~15:02:48+09:00은 degraded(bubble_lineage), missing_keys=[]이며
NFCI/Indeed/HY는 같은 run의 값과 연결됐다. 발표 근거 대조는 신선도 유예나 과거 공개 시각 인증이 아니다.
승인 QQQ의 로컬 연구 ZIP 왕복 재계산과 새 68파일 capsule(runtime20a21725…) 보존을 확인했다.
위는 개발 당시 검증이다. 후속 사용자 승인으로 d99f326의 master ff-only·GitHub push·Drive apply/check를 완료했다.
2026-10-05 05:15:27~05:15:36 KST 실제 DB10→11 적용, 검증 백업 chronos_20261005_051529.db 및 이전60개 백업 보존.
기존47개 내용/구조·sequence·이관1~10 보존, 새6개 빈 테이블·이관11 행만 추가, backup/운영 integrity OK.
예약 Enabled/Ready·전체 정의 복구와 본체 재시작 HTTP200 확인. 05:18 KST 실제 M1 packet/plan/초기·후속 MCP 참조 동일,
동결 입력 MATCH·v1 외부 pin 재생, 읽기 전후 DB SHA 동일을 확인했다.
새 이력은0건이므로 UNAVAILABLE/NO_CURRENT_GENERATION이다. 새 발행/자동 shadow/생산 활성화는 실행하지 않았다.
비공개 QQQ4파일과 현재68파일 runtime20a21725… capsule을 main에 별도 보존했다. 기능 코드의 추가 변경은 없다.
실제 결과·증거 경로·남은 결정은 Phase127 §7과 TODO_NEXT를 따른다.

## Phase128 — 방법론·새 창 인계 정비

2026-10-05 사용자 요청으로 방법론 §14.3·§15.2·§23에 실제 제공 입력/소급 연구·판단 근거·
생산/자료/새 이력 활성화 경계를 정리하고 본체/별도 읽기 상담 역할을 현행으로 바로잡았다.
정책 adaptive_growth_v2/satellite_bucket_v2.1, M1/수동 승인형, 목표·밴드·전술·신선도/acceptance·주문 OFF는 보존한다.
config.py에서는 방법론 source_sha256만 맞추고 임계표는 정식 생성기로 갱신한다.
문서/engine 변경으로 과거 세션/근거/ZIP의 현재 재계산이 거절될 수 있다. 원본과 capsule을 보존하고
새 코드의 별도 capsule을 사용한다. 과거 hash 변경·가짜 새 판단·새 shadow 발행으로 우회하지 않는다.

자세한 변경/검증/원격 반영 경계와 비공개 보관물은 docs/PHASE128_METHODOLOGY_AND_NEW_CHAT_HANDOVER.md.
새 창 복사용 부팅문은 docs/START_NEW_CHAT.md의 구분선 아래, 실제 남은 작업은 docs/TODO_NEXT.md.
이번 문서 갱신은 새 수집/DB 확장·자동 shadow/생산 전환·외부 AI·주문 승인이 아니다.
2026-10-05 사용자가 GitHub push와 관련 동기화를 명시 승인해 추가 원격 반영의 승인 대기를 해소했다.
master push 성공→Drive apply→check로 종결하며 최신 SHA/미러 해시의 일치는 실제 검사 결과를 따른다.
어드바이저 README의 옛 안내도 본체 정본으로 맞춘다. MCP 연결/권한·공용 DB는 이 동기화로 바꾸지 않는다.
비공개 DB/연구 원본·capsule·백업과 7월 보관용 pre-github-sync 이력은 GitHub 배포 대상이 아니다.

Phase128 검증 완료: 전체 compile441·비-live 2,694통과/17제외(11분17초), 문서 해시/임계표 정합·
config 수치/의미 보존, 실제 DB 파일/행수 보존·v1 producer/rules/외부 pin 재생,
새 방법론의 M1 packet/plan 동일 참조·동결 재계산 MATCH를 확인했다.
새 generation 0873dd4d…/runtime690dbeea…의68파일 capsule은 별도 로컬 보관이며 실제 등록/발행은0건이다.
로컬 정본과 원격/Drive 미러의 추가 반영은 sync 실행 결과로 구분한다.
