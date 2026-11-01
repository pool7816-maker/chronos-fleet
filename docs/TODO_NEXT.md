# 크로노스 — 현재 남은 작업

## 2026-11-01 W04 원문 입력 보조·W06 원본 없음 후속

[ISM·FMS 원문 입력 보조](MONTHLY_SOURCE_INPUT_ASSISTANCE_20261101.md)를 구현했다.
명시 선택 텍스트의 연도·월/현재값·단위/발췌 hash를 검토하고 확인 뒤 공통 앱 입력란에 적용한다.
기존 저장 preview/CAS/ACK/감사·receipt를 유지하며 Streamlit은 동일 검토만 제공한다.
허용 무인 공급·실제 원문/자연 발표 대조·자동 소비·네 수동 폼 종료·운영 반영은 남는다.
ISM 공식 자동 수집 제한, 공급자 가입/시리즈별 권한 미검증, BofA 무료 원본 API 미확인 범위를 구분한다.
AAII 403 재시도·외부/유료 API·DB/수집·예약·알림·배포는 실행하지 않았다.

최신 사용자 답변에 따라 증권사 실제 입출금·초기 잔고 **별도 원본 없음**을 반영한다.
아래 ‘보관 원본 대사/응답 전’은 이전 기록이다. 같은 보관 질문/파일명 검색을 반복하지 않는다.
과거 전체 계좌 성과 연결은 미검증·보류다. 향후 실제 보유·현금/관련 사실을 확정할 수 있는 기준일부터
성과를 쌓는 기능을 준비할 수 있으나 실제 기준점·원장 수정은 이번에 하지 않았다.

## 2026-10-30 W06 세 번째 묶음 — 자본 출처·QQQ 선언 원장 대조

[자본 출처와 QQQ 원장 비교](FUNDING_ORIGIN_AND_QQQ_COMPARISON_20261030.md)를 구현했다.
130행의 저장 메모는 매수분 역산 표식이었다. 과거 Git literal 242행 중 240행의 현재 자산 원장 일치는
임포트 경로 근거이며 실제 입금/초기 자본은 아니다. 5행 충돌과 생성기/원본은 미확인이다.
같은 초기 NAV·입출금 순서·평가일을 요구하는 순수 QQQ+현금 경로 비교/CLI·합성 예시를 추가했다.
100% 매수보유·같은 실거래 비용·실제 계좌 성과 인증은 아니며 운영 coverage는 BLOCKED다.
다음은 실제 입출금/초기 보유·현금 원본과 비용/배당/가격을 대사하고 검증 구간만 정상화하는 일이다.

## 2026-10-30 W06 두 번째 묶음 — 현금 대조·순수 USD 재생

[레거시 현금 대조와 명시 USD 계산](USD_ACCOUNT_REPLAY_20261030.md)을 구현했다.
실제 135행은 미확인 표식 130/충돌 5이며 같은 날짜·금액의 확정 연결 근거는 없다.
실제 원장은 변환하지 않았다. 비용·결제/미수금·배당 원천징수·분할·일말 외부 흐름의
순수 계산기/명시 CLI와 합성 예시는 준비됐으며 전체 계좌 지표/운영 coverage는 BLOCKED다.
다음은 기존 보관 원본의 초기 자본·135행 출처·비용/배당/가격 의미를 선택 대사하고
확정 입력으로 USD 구간과 같은 조건 QQQ를 연결하는 일이다. IRR/KRW/FIFO 기여·운영 연결도 남는다.

## 2026-10-30 W06/W07 첫 묶음 — 성과 근거 공통 점검

[계좌 성과 근거 재고](ACCOUNT_PERFORMANCE_COVERAGE_20261030.md)를 Streamlit·API/모바일·상담에 연결했다.
USD TWR/MWR·동일 흐름 QQQ·KRW·기여별 요구 근거를 표시하며 기존 참고 성과는 유지한다.
실제 RO 점검의 미분류 현금 135행과 가격일 미확인/충돌은 원본 대사 전이다. 추정 입력·분류 변경은 없다.
다음은 기존 근거에 따른 현금 분류 제안·초기 잔고/비용/기업행사 계약과 순수 USD 계좌 재생이다.
현재 전체 계좌 지표는 BLOCKED다. 운영 원장/수집/설정·배포·원격 동기화는 미적용이다.

## 2026-10-30 W04/IA3 실제 원본 부분 대조 — 접근 차단

[실제 원본/날짜·정밀도 대조](AAII_SOURCE_REVIEW_20261030.md)를 진행했다.
PC의 공식 결과 페이지·Excel 각 1회가 모두 403이었다. 웹 참고 자료의 4주 조사 종료일·게시일과
readonly 수동 5건을 대조했으나 무인 접근·원래 정밀도·기존 조사기간·다음 자연 발표는 미검증이다.
참고 검토 모듈은 전환을 허용하지 않는다. 네 수동 폼·MANUAL과 운영 DB/예약·배포는 유지한다.
다음은 허용 원본 경로/파일 확보와 자연 발표 대조다. 대기 중 W06/W07 개발은 별도로 가능하다.

## 2026-10-30 W04/IA2 후보 기반 — 운영 전환 전

[중앙 사전·공통 읽기·AAII 후보 기반](MACRO_CANDIDATE_FOUNDATION_20261030.md)을 구현했다.
네 수동 지표는 MANUAL이며 폼/새 수동 쓰기를 유지한다. 후보는 private 파일에만 보관한다.
실제 원본/기간·연도 확인, 자연 발표 대조·freshness·COLLECTOR 발행·자동 소비 전환과
같은 배포의 Streamlit/PC·모바일/API 폼 종료는 IA3/IA4 잔여다. 운영 수집·배포는 미실행이다.

## 2026-10-30 첫 구현 묶음 — 운영 미적용

W01 복귀 trigger/점검·hash 결속 갱신, W02 대용량 profile·불명 원격 대조를 별도 worktree에 구현했다.
[구현/검증·적용 경계](PLATFORM_RESUME_AND_LARGE_TRANSFER_20261030.md)와
[사용처/조건부 삭제 후보](LEGACY_DEPENDENCY_INVENTORY_20261030.md)를 따른다.
예약·전원·DB·수집·실제 전송·삭제·push/Drive 배포는 미실행이다.
실제 resume·전체 복구, W04 원본/후보 대조·수동 폼 종료와 다른 W03~W14 후속은 남는다.
전체 검증·로컬 커밋은 source/environment receipt와 실제 Git으로 확인한다.

## 2026-10-29 전체 잔여 과제 통합 재설계 — 초안

사용자 요청으로 기존 잔여와 새 운영·지표 자동화 과제를
[통합 실행 설계](PLATFORM_INTEGRATED_REMAINING_WORK_DESIGN_20261029.md)의 W01~W14로 연결했다.
이것은 계획 재배치이며 아래 완료/보류 이력을 변경하거나 새 작업을 실행한 기록이 아니다.
지표별 자동 수집과 Streamlit/PC·모바일 수동 입력 종료는
[상세 설계](PLATFORM_AUTOMATION_AND_INPUT_RETIREMENT_DESIGN_20261029.md)를 따른다.

권장 순서는 운영 복귀/전송 정식화·구 코드 조사 → 원본 지표 자동화·준비된 폼 종료 →
계좌 성과/원천·신선도 → 새 세대 한정 기록 → 긴 일별 재현·관측/OOS·수용 심사다.
전체 복구/다른 PC, 실제 금융 사실·선택 자료 사용은 필요한 환경·사실이 있을 때 병행한다.
코어 후보 평가·채권 방어 연구와 선택 정비도 통합안에 포함했다.
완료한 이관/연결/상담/복원·재부팅 시험을 다시 시작하지 않으며 순수 로그아웃 보류와 UNSET은 유지한다.
현재 초안은 별도 codex worktree 범위로, 구현·운영 적용·삭제·원격 배포 승인을 뜻하지 않는다.

## 최신 인계·실제 남은 작업 (2026-10-28)

상세 PLATFORM_HANDOVER_20261028.md, 붙여넣기 시작문 START_NEW_CHAT.md.
SSD/v14 이관·금융 기록 ON·LOCAL SERVICE 운영 5개·정기 cloud 백업/감시/알림은 완료다.
Healthchecks 외부 신호·공식 봇 DOWN/UP 폰 수신, 같은 Advisor 프로젝트의 새 상담 채팅 RO 도구 14개 노출,
1,922개 파일의 새 암호화 복구 왕복/USB 키 검증과 실제 재부팅 후 삼성 메뉴 정상도 확인했다.
이번 Advisor 확인은 도구 목록이며 DB/투자 자료 호출은 하지 않았다. 실제 금융 사실 저장도 별도다.
외부 계정·금융 활성화/같은 상담·수신/재부팅 시험을 다시 미완료로 올리지 않는다.

| 순서 | 실제 잔여 | 범위·결정 |
|---|---|---|
| 다음 개발 A | 대용량 복구 전송 정식 개선 | private 한정 1Mi/idle 120초/600초로 성공. 정식 profile 분리·안전 진단/원격 대조 구현은 남음. 정기 DB 백업·300초 ACK 기준은 유지 |
| 다음 개발 B | 구 코드 사용처·삭제 후보 조사 | CLI/설치/복구/동적 경로·과거 replay/시험 참조까지 확인한 목록부터. 실제 삭제는 별도 |
| 사용자 마무리 | USB 안전 제거·물리 분리 | 마지막 확인 때 H: 연결 중. 물리 분리는 사용자 확인 필요 |
| 실사용 때 | 실제 새 금융 사실 저장·Advisor 자료 읽기 | 실제 기록/상담 때 해당 경로 확인. 가짜 원장/종결 상담 전수 재시험을 만들지 않음 |
| 보류 | 순수 로그아웃 유지 검증 | 사용자가 오늘 재부팅 확인으로 마무리 선택. 사전 30분/90표본은 실제 동작 전·사용자 부재 0. 임시 작업 Disabled |
| 이후 운영 | 회선·전원 장애/전체 손실 5분·복구 1시간/다른 물리 PC | 일정·환경·복구 절차를 정해 실측. 새 서버는 현재 v14/기록 활성화 기준으로 계획 검토 |
| 별도 기능·연구 | 계좌/종목 전체 성과·QQQ 비교, 원천/신선도·장기 OOS·새 세대 한정 기록 | 기간 선택 UI 구현 완료. 실제 원천·회계 근거/UNSET·생산 활성화 경계는 유지 |

이번 인수인계 정비를 다음 채팅에서 같은 작업으로 다시 시작하지 않는다. 원격 상태는 실제 sync로 확인한다.
새 문서 커밋 미push와 종결한 과거 승인을 구분한다. 아래 날짜별 섹션은 당시 기록으로 위 최신 완료/보류를 덮어쓰지 않는다.

## 금융 기록·정기 알림 승인 적용 후 (2026-10-27)

20213ae GitHub/Drive 동기화를 완료했고 사용자는 Drive 승인이 해당 GitHub push까지 포함한다고 명확히 했다.
실제 backup 장애/300초 이후 gate 503·복구·정기 Telegram 장애/복구 전송, 금융 기록 ON의 LOCAL SERVICE 서버/
본인 HTTPS/v14/최근 ACK READY를 확인했다. 삼성폰 기록 화면도 사용자 정상 확인이다. 실제 입력할 사실은 없어
시험 금융 기록은 만들지 않았다. 상세 `PLATFORM_APPROVED_OPERATIONS.md`. 자동 주문·전략/새 세대는 유지한다.

남은 운영 항목은 사용자 선택에 따라 다음 PC 접속 때 외부 감시 계정 연결·실제 로그아웃 검증,
Advisor 재연결/USB 물리 분리, 실제 새 기록이 생길 때 폰 저장 확인, 전체 RPO/RTO·다른 물리 PC 복구다.
새 활성화 설정·알림 이력/작업 정의의 암호화 복구 갱신은 개인 receipt 결과를 따른다.
금융 기록 활성화·정기 Telegram 승인을 다시 대기로 잡지 않는다. 구 화면의 참조 조사와 계좌 전체 성과/
원천/장기 OOS·새 세대는 별도 후속이며 불필요한 원장 시험·전체 코드 시험 반복이나 삭제를 하지 않는다.

## 운영 후속 확인·격리 기록 리허설 (2026-10-27)

8309873 승인 동기화, 실제 14:31 재부팅 후 자동 기동·회복과 15시 첫 새 SSD 수집/lease 반납,
주기 백업/감시·최신 ACK 및 구 G: 원본 보존을 확인했다. 이 항목을 다시 대기로 잡지 않는다.
선택 거품 지표의 기존 원천 증거 미확인은 별도 자료 과제이며 서버 이전 실패가 아니다.
새 사본에서 실제 API/모바일 화면의 저장 후 응답 유실/재접속·중복/오래된 화면 거절,
원 사실 보존/실제 파생 재개·backup capture 만료 차단을 검증한다. 상세 `PLATFORM_RECORD_REHEARSAL.md`.
모의 cloud/fixture 설치와 실제 삼성·운영 writer/전체 장애 인증은 구분한다.

남은 운영 순서는 실제 삼성 확인 → 로그아웃/회선·백업 장애 및 5분/1시간 복구 실측 →
검토 후 금융 기록 활성화다. 정기 Telegram/외부 PC 꺼짐 감시와 Advisor 재연결/USB 키 물리 분리,
다른 물리 서버 복구는 병행 후속이다. 새 봇 연결/첫 수집/소스 전체 시험을 새 결함 없이 반복하지 않는다.
계좌 전체 QQQ 성과·실사용 대체를 확인한 구 코드 정리·원천/장기 OOS·새 세대는 별도 후속이다.

## 실제 SSD/v14 초기 적용과 무인 실행 수정 (2026-10-27)

805f140 승인 동기화 뒤 사용자가 실제 이전을 시작하라고 지시했다. DB/설정은 D:\chronos-data\db\chronos.db로 이전,
원 G: DB 보존/retirement·Advisor RO/Drive 연구 root 유지, 선택 12~14의 기존 53테이블·이관 1~11 보존/새 5테이블 0을 확인했다.
무인 계정의 기본 Restricted 실행 거부를 안전한 fixture로 확인해 고정 runner/inspector의 프로세스 정책을 명시한다.
상세 `PLATFORM_UNATTENDED_EXECUTION_POLICY.md`. 실제 SERVER/BACKUP 실패 정의·원 로그를 보존하고 동일 실패를 반복하지 않는다.
검증된 수정 후 무인 조회/주기 백업·단독 수집/감시의 실제 가동·외부 복구를 확인한다. 결과는 Git 제외 운영 receipt다.
실제 로그아웃/재부팅·삼성 저장/단절과 손실 5분/복구 1시간 실측·금융 저장·정기 알림/외부 PC 꺼짐 감시는 후속이다.
새 물리 PC 인증·계좌 전체 QQQ 성과·구 코드 정리·원천/장기 OOS·새 세대/선택 자료는 별도 후속으로 유지한다.

## 실제 전환 사전 점검과 두 운영 경계 보완 (2026-10-27)

5519e40 승인 GitHub·Drive 동기화는 완료됐고 시작 MATCH를 확인했다. 상세 `PLATFORM_TRANSITION_PREFLIGHT.md`.
기존 백업 경로의 60개 자동 삭제를 공통 KEEP_ALL 기본으로 바꾸고 이름 충돌 시 기존 백업 보존을 보강한다.
사용자는 Drive에 새 연구 자료를 계속 저장한다. v2 KEEP_SOURCE plan으로 Drive live 경로/복구용 SSD 사본을 분리한다.
v1/hash는 보존하고 미연결 때 archive를 최신으로 자동 대체하지 않는다. 실제 개인 경로/시각/자료 delta는 Git 제외
logs/server_transition/20261027-preflight/의 검토안·plan을 따른다. 현재 main/실제 원격 적용은 receipt/sync 상태다.
다음은 기록·조회 중단 시간 확정 → 최신 plan 재대조 → 기존 writer 중지/FROZEN·SSD/Advisor·구 경로 보호 →
명시 12/13/14·읽기 서버/직접 백업부터 무인 적용 → 단독 수집/감시·폰 알림 → 실제 장애/복구 후 금융 기록 활성화다.
외부 PC 꺼짐 감시 계정·실제 재부팅/로그아웃은 해당 단계에서 준비한다. 기존 폰/봇 연결·소스 검증을 반복하지 않는다.

## 운영 전환 준비 묶음 1 (2026-10-25)

`b36cf42` 승인 GitHub·Drive 동기화와 시작 MATCH를 확인했다. 상세 `PLATFORM_RELEASE_READINESS.md`.
v12 원 확인서의 선택 14 별도 파생 재개, PC 특수 도구 plan/보호 증거·CSV 정비/backup/lease,
표준 age 암호화·USB 비밀키/서버 공개키 분리·암호문만 외부 전달/새 폴더 복호화 검증을 준비한다.
사용자는 H: USB와 KEEP_ALL을 선택했다. 실제 개인 실행 결과/범위는 Git 제외 logs/release_readiness/20261025/다.
옛 23개 입력·폰 접속/텔레그램 연결 시험·로컬 복구/동기화 대기를 반복하지 않는다.
운영 DB의 12/13/14 이관·SSD/Advisor 변경·예약 교체/정기 알림·서버 재시작/금융 저장은 이번에 실행하지 않는다.

다음 실제 묶음은 host plan·기록 중단 시간 확정 → 단독 writer/SSD·Advisor/구 경로 보호 → 명시 선택 이관 →
읽기 서버/직접 정기 백업·collector/감시/알림 무인 적용 → 재부팅/로그아웃·삼성 기록/단절과 외부 복구 실측이다.
새 PC는 실제 장비에서 별도 이전 검증한다. 손실 5분/복구 1시간은 전체 운영 실측 전 목표다.
계좌 전체 QQQ 성과·신선도/장기 원천/OOS·새 세대/실제 판단·선택 ZIP은 별도 후속으로 유지한다.
새 변경의 원격 push/Drive 동기화는 이번 커밋의 사용자 승인 후 종결한다.

## 실제 자료 복구 준비와 원문/파일 내용 고정 (2026-10-23)

`31fd2bf` 승인 GitHub·Drive 동기화는 완료됐다. 새 전용 텔레그램 봇 연결·승인한 시험 1회·삼성 메시지/푸시
수신은 개인 운영 기록으로 완료했으며 아래 예전 연결 대기를 반복하지 않는다. 정기 발송/무인 예약·외부 감시는 미적용이다.
새 kit schema 2는 검증 DB의 원문 테이블 역할과 실제 선택 파일·DB manifest bytes를 plan에 결속한다.
과거 v1/hash는 유지한다. `docs/PLATFORM_RECOVERY_REHEARSAL.md`와 개인 logs/recovery_rehearsal/의 실제 증거를 따른다.
현재 로컬 복구 준비와 운영 SSD/Advisor/기록 권한 전환, 과거 SQLite·Google native·암호화 외부 보존은 별개다.
다음은 정확한 호스트 전환/복구 검토, 무인 감시·알림/정기 ACK, 새 PC/재부팅·삼성 기록·5분/1시간 실측이다.
운영 DB·설정/예약·서버 재시작·이관/기록 활성화·전략/주문은 이 개발에서 변경하지 않는다.
새 원격 push는 이번 새 커밋의 사용자 승인 후 종결한다. 이전 승인/동기화와 연결 시험은 완료 기록이다.

## 휴대폰 알림·계산 재개·전체 개인 자료 복구 준비 (2026-10-21~22)

`694fcef`의 사용자 승인 GitHub·Drive 동기화는 완료됐고 이번 시작 검사도 MATCH였다.
텔레그램 선택에 따라 진단 사건 전달 worker·불명 자동 재전송 금지·순서/중복·429/감시 중단·외부 생존 신호와
원자 사건 보관/상태 집계를 준비했다. 기존 v13 공통 명령의 금융 사실과 분리한 파생 재개·부분 scope/GET 확인,
검증 DB 백업+7역할 개인 자료의 로컬 NEW kit/복원을 구현한다. 상세 `docs/PLATFORM_NOTIFICATIONS_AND_RECOVERY.md`.
구현/합성 검증과 실제 알림 수신/개인 자산 완전성·전체 복구 인증은 다르다. 운영 DB/설정/예약·서버/실제 기록 권한은 보존한다.

실제 남은 순서는 다음과 같다.
1. 텔레그램 보호 token/개인 chat ID·외부 감시 계정/수신 설정을 연결하고 제한 시험/휴대폰 수신 확인.
2. v12 원래 3개 receipt의 파생 명시 재개 저장 계약과 특수 도구 진입점·전체 입력 대체 범위 확인.
3. 실제 개인 자산 경로 목록/누락·정기 cloud ACK, 전송/백업 보존·용량·개인 kit 외부 암호화/키 분리와 전체 복구.
4. 정확한 host plan의 SSD/Advisor/구 writer 중지·명시 v12·13·SERVER/수집/백업/감시/알림 무인 적용.
5. 삼성 실제 저장·단절/재접속, 로그아웃/재부팅·전원/회선 장애, 새 PC·손실 5분/복구 1시간 실측 후 기록 활성화.
6. 기능 대체/복구 사용처를 확인한 기존 코드 정리, 계좌 전체 QQQ 성과·원천/장기 OOS·새 세대 한정 기록은 별도 후속.

새 커밋의 원격 반영은 해당 커밋의 별도 사용자 승인 후 종결한다. 아래 옛 승인 대기/23개 입력 미구현 표기는 당시 기록이다.

## W04 기동 대기·별도 감시 준비와 기존 조회 복구 (2026-10-21)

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

## W03 외부 원문 보관 · 일반 입력 23개 구현 (2026-10-21)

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

## W03 기간 결산·사용자 메모 2개 (2026-10-21)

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

## W03 수동 관측·개인 비용/위험 제약 2개 (2026-10-21)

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

## W03 판단·체결 연결과 복기 평가 2개 (2026-10-21)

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

## W03 자금 사이클·실행 메모 4개 (2026-10-20)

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

## W03 원장·위성·보유 기준점 관리 6개 (2026-10-20)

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

## 2026-10-20 W03 현금 명령 첫 구현

`603dce7` 개발 격리/설계의 GitHub·Drive 동기화는 완료됐고 이번 시작 sync도 MATCH였다.
독립 입출금·오늘 사용 가능 현금·배당 순입금을 새 명령 API/PC·모바일 폼에 연결한다.
구/신 요청 UUID 공통 확인, 전후 감사/확인서 원자 commit, 별도 pending/partial effect와
선택 13을 준비한다. v12 SQL/서명·과거 자료와 운영 DB/설정/예약/조회 프로세스는 보존한다.
선택 13은 임시 시험에만 적용했다. 실제 운영 전환·금융 기록 활성화·5분/1시간 인증은 미실행이다.
상세 `docs/PLATFORM_CASH_COMMANDS.md`. JSON 입력 목록은 기존 v12 3개/신규 v13 3개/후속 17개다.
다음 W03은 그룹 정정/취소·위성 분류/거래·보유 기준점부터 나머지 17개 adapter/관리 화면을 완성한다.
원천/결산/원문의 근거·문서 이력과 명시 파생 재개/다중 scope, 전체 입력 전환 검토도 남는다.
W04 기동/감시·W05 휴대폰 알림·W06 전체 private 복구는 후속이다. 새 코드 원격 반영은 이번 커밋 승인 범위다.

## 2026-10-20 개발 격리·기존 입력 보존 계약

`3d78999`의 GitHub·Drive 동기화는 완료 상태이며 이번 시작 검사도 MATCH였다.
W01은 설치 profile/상속 CHRONOS 환경·의존성 차이를 시험 전에 차단하고, SQLite 연결/ATTACH를
임시 저장소로 제한한다. source receipt v2와 설치 설정 일치를 별도로 확인한다.
W02는 기존 화면의 관련 호출 33쌍·명령 23개(기존 v12 3개/후속 20개)를 목록화했다.
상세 `docs/PLATFORM_DEVELOPMENT_ISOLATION.md`, `docs/PLATFORM_INPUT_PORTING.md`와 JSON 계약.
기존 CASH는 잔고 대사이며 독립 입출금/사용 가능 현금 확정은 별도 보존 대상이다.
다음 W03은 누락 명령의 transaction adapter·구/신 receipt 충돌/감사 저장·PC 관리/App 폼이다.
후속 schema의 정확 SQL/번호·배당 근거·manual provenance·생성 문서 이력은 아직 설계 단계다.
v12 SQL/서명과 운영 DB/설정/예약/조회 서버·현재 입력은 변경하지 않는다. 알림·SSD·무인 운영·
실제 정기 백업/전체 복구·모바일 기록 활성화는 별도 후속이며 5분/1시간 목표는 미인증이다.
새 코드의 원격 반영은 이번 커밋에 대한 사용자 승인 후 종결한다. 아래 옛 승인 대기는 당시 기록이다.

## 2026-10-18 새 기록 서버·5분 백업 수용 경계 준비

`34459fe`까지 GitHub·Drive 동기화와 전용 Google 인증/제한 계정 시험은 완료 기록이다.
상세 최신 구현/미실행 경계는 `docs/PLATFORM_RECORD_ADMISSION.md`를 따른다.
capture 기준 300초 ACK/manifest/host/DB/schema 결속, 새 저장 전·commit 전 차단과 원장/receipt
동시 rollback, 지연 중 정확 replay/GET 확인, schema 2 + 명시 flag의 writer runner를 준비했다.
화면은 새 저장과 동일 요청 재시도를 구분한다. 독립 pytest 임시 경로로 제한에 따른 재시도를 줄인다.
실제 운영 G: v11/기존 입력·예약/조회 config는 유지했다. 생산 전략/세대/shadow/주문 활성화가 아니다.
다음은 legacy 수정·metadata/판단 연결 대체 범위 확정 → 최신 plan/SSD·private 자산·Advisor RO·구 DB
retirement/선택 v12 → 제한 계정 무인·실제 ACK/전체 복구·삼성 검증 → 운영 기록 전환이다.
5분/1시간 목표는 미인증이며 새 소스 원격 반영은 이번 새 커밋의 별도 승인 범위다.
아래 과거 단계의 인증/배포 대기는 해당 작성 당시 기록으로 구분한다.

## 2026-10-17 전용 인증 연결 준비 보정

`b0b78a7` SSD·무인 백업 준비 구현은 사용자 승인으로 로컬/GitHub/Drive 동기화를 완료했다.
실제 전용 인증 준비에서 PowerShell 7의 모듈 경로를 상속한 Windows PowerShell 5.1 권한 검사가
Security 모듈을 로드하지 못했다. ACL 정책을 유지하고 해당 자식 프로세스만 일치하는 Windows
기본 모듈 경로를 사용하도록 보정하며 실제 보호/상속 폴더 회귀 검증을 추가한다.
인증 교환의 invalid_client는 Drive의 Sensitive/non-password client_secret 필드를 임의 obscure한
형식 오류로 구분했다. 원래 값은 보호된 private 파일에만 저장하고 명령행·환경·출력에는 넣지 않는다.
실패한 준비 파일/로그는 보존하며 신규 보호 폴더에서 전용 인증을 검증한다.
본인 전용 앱·drive.file·desktop client 등록과 JSON 저장은 운영 기록으로 구분한다. 초기 게시 버튼
제약은 사용자 승인한 별도 공개 소개·정책·사용조건 세 페이지 등록 후 프로덕션 UI로 전환했다.
공개물은 안내뿐이며 포지션/원칙/DB/인증/운영 이메일은 포함하지 않는다. 실제 전용 token·provider ACK·
복원 검증은 개인 운영 receipt를 따른다. 테스트 상태의 인증을 장기 백업으로 켜지 않는다.
새 수정 커밋의 원격 반영은 별도 승인이다.
운영 DB/v12/예약/금융 기록 활성화는 여전히 미실행이다. 아래 이전 준비 단계의 승인은 완료 기록이다.

## 2026-10-14 SSD·무인 백업 준비 이후

`f2a1d47` GitHub·Drive 동기화와 사용자 삼성폰 접속 확인은 완료됐다. 옛 승인 대기를 다시 남은 작업으로 잡지 않는다.
새 준비 구현은 `docs/PLATFORM_SSD_UNATTENDED.md`다. 설치 schema 3 FROZEN/API_ONLY, plan 결속 신규 SSD
사본·연구/비밀 hash 보존, 직접 Drive immutable 전달/ACK·새 폴더 복원, LOCAL SERVICE 무인 작업을 준비했다.
현재 운영 v11/Drive 경로/구 예약/pilot는 유지하며 실제 SSD/v12/Advisor 경로/무인 운영 활성화는 미실행이다.
Google 시험 연결은 업로드/다운로드·내용 검증을 확인했다. 공식 공용 OAuth의 2026 종료 공지 때문에 전용
desktop client/In production 확인이 필요하다. 내장 Cloud 로그인 반복은 일반 브라우저를 이용한다.
10월 16일 확장프로그램으로 Chrome 연결과 본인 프로젝트를 확인하여 Cloud 설정을 재개했다.
전용 client/동의·publishing 상태/실제 외부 검증의 최신 실행 결과는 개인 운영 receipt로 구분한다.
다음은 그 전용 인증 → 구 writer 중지·보관/새 최신 snapshot·SSD/Advisor·retirement → 명시 optional v12 →
제한 계정 SERVER/백업·collector 단독 전환/로그아웃·재부팅 → private 자산 전체 복구·5분 ACK 감시/보존
정책과 legacy 입력 대체 기능 확인 → 모바일 기록 활성화다. 운영 주문/새 generation/shadow는 포함하지 않는다.
새 코드 원격 반영은 이 묶음의 새 커밋에 한정한 사용자 승인을 따른다. 아래 pilot 이전의 미실행/대기는 당시 기록이다.

## 2026-10-14 개인 서버 조회 시범 운영과 다음 전환

공식 검증 Tailscale·본인 PC/삼성 연결·Serve 개인 HTTPS와 읽기 전용 pilot를 준비/가동했다.
상세 `docs/PLATFORM_SERVER_OPERATIONS.md`. 개인 config와 실제 실행/폰 확인은 운영 receipt에 보관한다.
새 백업/복원은 RO snapshot·전 테이블/구조·SHA를 검증하며 기존 파일을 덮어쓰거나 오래된 백업을 삭제하지 않는다.
실제 운영 DB의 분리 사본 53테이블/1~11 보존과 사본 optional v12/receipt 0을 확인했다. 운영 v11은 유지한다.
다음은 구 writer 중지 범위 확정 → 새 최신 백업/SSD 운영 경로 → host/Advisor 경로 → 승인 optional v12 →
동시 legacy 기록 통제 → 별도 운영 계정/무인 실행·외부 전달 ACK/보존 정책·5분/1시간 리허설 → 기록 활성화다.
폰 화면 확인과 홈 설치/회선 전환, 재부팅/로그아웃, UPS/BIOS 복구를 각각 구분해 확인한다.
로그인용 pilot 예약과 기존 수집 예약은 단독 무인 서버 인증이 아니다. 자동 주문/새 세대/shadow 활성화는 제외한다.
`08d4b19` UI GitHub·Drive 승인은 완료됐다. 이번 새로운 운영 도구의 원격 반영은 별도 승인 범위다.
아래 이전 UI/API의 배포 대기 문구는 해당 커밋 작성 당시 기록이며 다시 남은 승인으로 잡지 않는다.

## 2026-10-14 브리핑 UI 구현과 운영 전환

PC·삼성 Android 공통 5화면/API 연결과 명시 기록·중복/충돌/재접속을 구현했다.
상세 `docs/PLATFORM_BRIEFING_UI.md`. 기본 최근 1년/6개월/1개월/임의/연도별, 요청/관측 구간,
종목별 보유분 평가손익과 계좌 전체 성과 검증 대기·참고 곡선을 구분한다.
25개 화면 배치/8개 상호작용과 읽기 전용 실제 자료 연결을 확인했고 금융 저장은 격리 시험으로 검증했다.
다음은 본인 VPN/HTTPS·삼성 실기기 설치/재접속, 구 writer 전환 범위, 선택 v12 승인 이관,
단독 PRIMARY/수집 무인 실행·백업 5분/복구 1시간 리허설·새 서버 이전이다.
기존 본체의 전체 원장/수정·세금·위성 metadata·판단 연결/리뷰는 유지한다.
어드바이저 원격 읽기·원천 후보 검증·계좌 전체 장기 성과/OOS는 별도 후속이다.
실제 운영 DB v11/현재 예약/설정·자동 주문 OFF와 과거 동결 hash를 보존했다.
`3169a6e` API 동기화는 완료됐으며 새 UI 동기화는 별도 승인 범위다.
아래 이전 API/기반 작업의 후속·대기 문구는 해당 묶음 당시 기록으로 구분한다.

## 2026-10-14 공통 API 구현과 다음 작업

공통 조회·중복 방지/충돌 확인 기록 API를 구현했다. 상세 `docs/PLATFORM_API.md`.
현재 운영 DB v11/예약/설정/구 앱은 보존한다. 새 선택 v12 기록 receipt 이관과 실제 listener/기록 API는
활성화하지 않았다. 실제 공용 DB 조회는 mode=ro/query_only의 같은 transaction으로 확인했다.
후속 우선순위는 PC·삼성 Android 공통 브리핑 UI: 저장 확인/단절/partial/충돌·명시 기록·종목별 성과·
최근 1년 기본/6개월/1개월/임의/연도별·요청 기간과 실제 자료 구간·부족/기준일 표시다.
그 뒤 본인 VPN/HTTPS·legacy writer 전환·선택 v12 승인 이관·단독 무인 실행·백업/복구/서버 이전을 진행한다.
어드바이저 원격 읽기 연결·기확보 원천 후보 검증·장기 replay/OOS는 후속으로 남는다.
목표 손실 5분/복구 1시간은 실제 리허설 전 미인증이다. 새 세대/생산/shadow/주문 활성화는 포함하지 않는다.
`d038e71`과 `44da5e9`의 GitHub·Drive 승인 동기화는 완료됐으며 이번 시작 sync는 MATCH였다.
아래 미실행 문구는 이전 커밋 작성 당시 상태다. 이번 API 배포는 새 승인 범위로 구분한다.

## 2026-10-13 플랫폼 기반 정비와 다음 구현

사용자가 권장 방향의 개발 착수를 승인했다. 삼성 Android, 최근 기록 손실 5분 이내·복구 1시간 이내가
운영 설계 목표다. `codex/platform-foundation`의 역할별 DB 권한·기존 파일 연결·내용 기준 import 해석
재사용·검증 receipt를 따른다. 상세 `docs/PLATFORM_FOUNDATION.md`.
합성 writer의 3회 비교에서 쓰기 transaction은 2.270~2.313초에서 0.830~0.862초로 줄었다.
기본 제한 3초는 유지하며 대용량 운영/실제 발행 인증으로 바꾸지 않는다.
실제 설정/DB 이동/예약/서비스/원격 반영은 하지 않았다. 최종 검증은 해당 source의 receipt를 따른다.
다음은 공통 snapshot 조회/중복 방지 기록 API → PC·삼성 Android 브리핑 → 개인 접속/무인 실행/복구/이전이다.
원천 후보는 기존 확보본부터 검증하고 신선도/acceptance 수치를 임의 확정하지 않는다.
이 개발 승인도 새 generation·자동 shadow·생산 전환·자동 주문 승인으로 확대하지 않는다.

아래 명칭·성과 기간 묶음은 앞선 완료 기록이며 현재 플랫폼 작업과 배포 상태를 구분한다.

2026-10-13 사용자 요청 정비: 정식 전략명은 **크로노스 적응형 성장 전략**이다.
성과 기간은 최근 1년 기본, 최근 6개월/1개월·임의 시작/종료일·연도별·전체 자료를 제공한다.
연도는 기준일에 따라 자동 추가하며 현재 연도는 연초부터 기준일까지다.
요청 기간과 실제 공통 자료 구간을 구분하며 짧은 자료를 1년 검증으로 표시하지 않는다.
현재 작업의 로컬 검증/반영과 원격 배포 상태는 §명칭·성과 기간 정비 및 실제 sync 검사에 따른다.
기존 2026-10-05 원격 동기화 완료 기록과 이번 신규 변경의 배포 상태를 구분한다.
검증: Python 444파일 compile 통과 · pytest -m "not live_api" 2,704 passed / live_api 17 제외.
시안은 32개 화면 폭/기간 배치와 6개 상호작용을 확인했으며 가상 자료를 사용했다.
구현 브랜치는 `codex/formal-strategy-periods`이며 이번 새 변경의 원격 push/Drive apply는 미실행이다.

기준: 2026-10-05 05:18 KST, Phase125~127 기능 d99f326 승인 배포 완료 / 공용 DB v11.
방법론/요약·새 창 인계 정비는 Phase128. 전략 숫자/권한은 보존한다.
2026-10-05 사용자가 GitHub push와 관련 동기화를 명시 승인했다. 원격 반영 승인 대기는 해소됐으며
최신 master·실제 GitHub·지정 Drive 미러의 일치는 handover_sync.py --check의 실행 결과를 따른다.
새 창에는 docs/START_NEW_CHAT.md와 docs/PHASE128_METHODOLOGY_AND_NEW_CHAT_HANDOVER.md를 함께 사용한다.
기존 47개 내용·구조·sequence·이관 1~10 보존과 새 6개 빈 테이블, 백업/운영 integrity OK를 확인했다.
예약 정의·Enabled/Ready 복구, 본체 재시작/응답 정상, 실제 읽기 packet/plan/MCP 동일 참조·v1 외부 pin 일치.
새 세대 등록/발행·자동 shadow·생산 활성화는 실행하지 않았다. 상세 Phase127의 실제 승인 배포 결과를 따른다.
실사용 안내: docs/OPERATING_GUIDE_SYSTEM_READINESS.md. Phase124의 구현/실자료/운영 권한 경계는
docs/PHASE124_SYSTEM_READINESS_AND_ACCOUNT_REPLAY.md. 여섯 작업을 전체 실자료 완성으로 표시하지 않는다.
Phase119 기능 HEAD `4a514fa`의 master fast-forward·GitHub push·Drive apply/check를 완료했다.
2026-10-03 21:11~21:12 KST 승인 DB 9→10 이관과 초기 품질 차단 shadow 1건의 저장/전체 replay를 확인했다.
기존 41개 테이블 내용/구조·migration 1~9 보존, 백업/운영 integrity OK, 예약 Ready 복구를 확인했다.
기본 새 Annex 자동 발행은 OFF이며 생산 판단/수량/주문 권한은 변경하지 않았다.
저장된 초기 shadow는 BLOCKED_DATA 진단이다. 현재 원천/참조/비교는 조회 시점의 자료로 다시 확인한다.
현재 기능·운영 상세는 `docs/PHASE119_BOUNDED_SHADOW_ROLLOUT.md`. 이전 Phase 문서는 당시 기록이다.
Phase 120 기능 `33004e3`의 master/GitHub/Drive 승인 배포를 완료했다.
10/04 자연 수집의 한 번 확인은 종결했다. 09:00 정시 run은 없었으며 12:55:12→12:56:02 KST
scheduler 따라잡기 run 303b4c3e2a694b4d9c4aa04cb8a75a87의 aware 시각·원천/meta 결속을 확인했다.
critical 원천 실패/누락은 없고 optional 과거 bubble lineage 결손은 남는다. 다음 수집을 강제하지 않았다.
신선도·출처의 일정/관측일 검토 도구는 사용자 승인으로 기능 79f3208/설계 55a4b6c의
master fast-forward·GitHub push·Drive apply/check를 완료했다.
상세 `docs/PHASE121_SOURCE_RELEASE_FRESHNESS_REVIEW.md`.
사용자 결정·자료·실행 승인을 분리한 후속 설계는 `docs/PHASE122_REMAINING_WORK_DECISIONS_AND_DESIGN.md`다.
Phase122는 문서 설계다. D0 배포와 D1 미확정/차단·경보 분리 원칙을 승인받았고,
숫자 유예값은 UNSET이다. 후속 동결 재생·가격 출처 읽기 감사의 첫 묶음은
Phase123에서 개발·검증했으며 2e69ef4의 master ff·GitHub push·Drive apply/check를 완료했다.
Phase124의 독립 임시 세대·금요일 adapter·자료 화면·계좌 연구/상담 ZIP 연결과 종목 순서 수정 배포를 완료했다.
15:00:02~15:02:48 KST 자연 run 0e9cae8f1c874e6e8ee16bf9976f2bb6 완료·critical stage 모두 ok,
bubble lineage degraded·관측일 미확인 2개는 기존 과거 근거 부족이다.
15:23 수정 배포 코드의 실제 readonly/임시 재생/packet·plan·v1 pin·새 화면 무오류와 DB 무변경을 확인했다.
상세 `docs/PHASE120_SHADOW_QUALITY_COMPARISON_BINDING.md`.
Phase 109 인수인계 재작성의 기존 완료·미검증 경계는 유지한다.
전체 지도: `chronos_handover_v2026.08.02.md`.
새 채팅 시작문: `docs/START_NEW_CHAT.md`.
전략 정본: `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`.

완료 이력을 다시 작업 목록으로 만들지 않는다. 과거 TODO 전체는 Git `fa36495`에 보존한다.
이 파일은 실행 승인이 아니다. 최신 DecisionPacket으로 현재 필요성을 확인하며,
문서에 복사된 과거 수치로 주문하지 않는다.

## 1. 현재 구현 완료 범위

- Phase 110: 한 DB 읽기 시점의 검토 자료 묶음/ZIP·공통 주제 사전·ETF 전용 읽기 경로.
  상세 `docs/PHASE110_REVIEW_BUNDLE_AND_ETF_READERS.md`. 임시 자료 검증 범위이며 운영 export/실제 ETF QA는 별도.
  `57f0b9d` master fast-forward·GitHub push·Drive 미러 apply/check 완료. 상담 AGENTS 백업·갱신 완료.
  실행 중 MCP의 새 코드 로드는 재연결 후 적용되며 실제 ETF QA·운영 export를 인증하지 않는다.
- Phase 111: 변경 불가 판단 원문, 실제 자산 거래의 연결/해제 이력, 과정·결과 독립 평가,
  구조화 입력, 같은 snapshot의 검토 ZIP, 기존 MCP query/read의 DECISION_EVENT 확장.
  상세 `docs/PHASE111_DECISION_EVENT_JOURNAL.md`. 버전 8은 선택 이관으로 버전 7의 기존 운영을 유지한다.
  `df05223` master fast-forward·GitHub push·Drive apply/check·상담 지침 백업/갱신 완료.
  사용자 별도 승인으로 운영 DB 7→8 적용 완료. 백업과 기존 37개 테이블 내용 대조 통과,
  이관 직후 새 판단 기록은 0개였으며 예약 수집 Ready로 복구했다. 실제 사용자 기록·운영 export·
  상담 재접속 시험은 별개다. 기존 기록 자동 백필은 하지 않는다.
- Phase 112: 다섯 축·원천/vintage·Consumer Watch/금리 자료 관찰·사용자 기회/배치 평가,
  제공 일정의 동일 자본/입금/비용 오프라인 비교·해시 ZIP·확인형 화면/CLI 개발.
  `4c87758` master fast-forward·GitHub push·Drive apply/check 완료. 상담 지침 백업/갱신 완료.
  상세 `docs/PHASE112_OPPORTUNITY_RESEARCH.md`. DB 8/8·pending/issue 없음을 읽기 전용 확인했다.
  정식 v2 전체 통제군·기여도·원천 실제 수집·OOS 에피소드·자동 packet/plan 바인딩은 후속이다.
  과거 자료를 현재 신호로 바꾸거나 연구 결과로 생산 임계값을 정하지 않는다.

- 생산 판단 `adaptive_growth_v2`, `M1_POLICY_TRANSITION_LIVE`, 사용자 승인형 수동 운용·자동 주문 OFF.
- CASH 원장 USD를 실제 사용 가능 USD/포트폴리오 현금으로 단일화, 거래 저장 후 공통 파생 갱신.
- 본체 AI 메뉴/AI 회고 생성 제거, 활성 9개 메뉴. 세금·비AI 계산기·기존 자료 유지.
- 별도 어드바이저 읽기 전용 MCP 14개. 저장 투자환경·거래·정책·선별 일지/기업/시장 원문 연결.
- 기본 주간/월간/분기 1·1·1 발췌, 새 월·자료 수정 재탐색, 일반 상담 요약·본문 전송 생략·재수신.
- 모델은 클라이언트 선택. 상담 MCP가 DB를 수정하거나 자동 주문하지 않음.
- 신규 기업 파일 연결 검증, WMT 분류 확정. 과거 해시 경고/세금 원가 미확정은 별도 보존.
- 최종 상담의 세션 유지/본문 재수신 보고 검토와 합성 실제 만료/변경 복구 시험은 종결.
- 개인 주 PC 이전 설치기·공통 PC 설정·명시 예약 등록·상담 폴더 생성 구현.
- 새 창용 인수인계·참조 지도·짧은 시작문 전면 정리. 배포 여부는 실제 sync 검사로 확인.

완료한 상담 시험을 새 창마다 다시 요구하지 않는다.
새 결함·연결 변경·사용자 요청이 있을 때만 범위를 정해 재검증한다.
추가 모델/실자료 시험은 외부로 보내는 범위·횟수 승인을 먼저 받는다.
유료 API는 별도 과금 동의가 있을 때만 호출하며 silent fallback 금지.
옛 “Codex 비대화형 세션에 전송” 경로는 진단/역사 범위이며 기본 운영 TODO가 아니다.

## 1.1 Phase 113 승인 배포와 적용 경계

당시 DB snapshot의 입력·v2 계산·packet/plan ID/SHA 보관, 저장 입력의 canonical 계획 해시 재현,
고정 비공개 연구 ZIP 보관/기존 MCP query/read 연결을 개발·승인 배포했다.
상세 `docs/PHASE113_DECISION_EVIDENCE_AND_ARTIFACTS.md`.
기능 커밋 `adc89f6`을 master fast-forward·GitHub push·Drive apply/check로 반영했다.
실제 상담 AGENTS는 이전 정본의 내용·줄바꿈 차이를 대조한 뒤 백업·원자 교체했으며 새 정본과 일치한다.

2026-10-01 22:17~22:19 KST에 승인 DB 8→9 이관을 완료했다. 지정 기록자·앱/수집 중지 경계·
lease/sidecar 없음 확인 후 예약 수집을 일시 비활성화하고 명시 migration의 자동 백업을 사용했다.
백업 `G:\내 드라이브\chronos-fleet-db\backups\chronos_20261001_221729.db`는 이관 전 DB와 대조했다.
기존 40개 테이블의 내용·기존 schema/sequence·migration 1~8 행이 보존됐고 백업/운영 integrity는 OK다.
DB 9/9·pending/issue 없음, 근거 기능 capability=true, 검증 시 새 근거 행 0개를 확인했다.
예약 수집은 원래 Enabled=true/Ready로 복구했다. 사용자 판단이나 가짜 근거를 생성하지 않았다.

실제 공용 DB의 읽기 전용 REVIEW 캡처·메모리 재계산 MATCH는 개발 단계에서 확인한 범위다.
새 앱/상담 연결의 코드 로드, 사용자 실제 판단 저장, 수량 계획·운영 ZIP/ETF 읽기 확인은 별개다.
단일 보관 입력의 계획 재현을 장기 v2 전체 통제군으로 부르지 않는다.

## 1.1.1 Phase 114 기간별 재현 기반 — 승인 배포 완료

동결 feature/가격의 시각·vintage·엔진 hash 계약, 같은 v2 정본의 상태/적립 복원/고정 탄약
검토 계산, 다음 세션 limit·정수수량·수수료·현금/보유·기어의 hash-linked 연구 원장을 구현했다.
CLI는 기본 dry-run이며 명시 보관/재계산 검증만 지원한다. 운영 DB·앱 메뉴·상담 지침은 변경하지 않는다.
상세 `docs/PHASE114_V2_PATH_REPLAY_FOUNDATION.md`.

원천 신호/지속일/hysteresis·전체 전술 재계산, cycle 만료/재시작·SGOV/방어 매도/결제 재원,
Hard Cap/M1/FIFO·분할/분배금·환전/세금과 동일 조건 벤치마크 비교는 아직 남는다.
제공 feature의 기간별 재현을 v2 전체 통제군·실제 계좌/세금 성과·공개 시각 인증으로 부르지 않는다.
원천 신호·이력 상태의 연구 계산 확장은 Phase 115에서 개발했다. 배포 여부와 전체 범위는 다음 절을 따른다.

## 1.1.2 Phase 115 원천·지속 조건 재현 — 승인 배포 완료

제공 원천의 시점/vintage·주/거래일 연속성·UNKNOWN latch·상태 이력과
운영 kernel/방법론 해제 기준 차이를 재계산한다. Phase 114에는 핵심 6개 신호를 연결하되
기존 제공 데이터 차단은 보존하고 다른 전술은 제공 입력으로 표시한다.
상세 docs/PHASE115_V2_SIGNAL_HISTORY_AUDIT.md. DB v9·생산 의미·앱/상담 지침은 변경하지 않았다.
CLI dry-run/명시 보관/재계산은 임시/합성 검사 범위이며 새 계약을 MCP/ZIP에 자동 노출하지 않는다.

새 발견: 일부 Layer 0/1 해제 latch와 SMA120 5/10일 지속 조건을 실제 운영이 소비하지 않는다.
운영/방법론 정합과 초기화·저장·읽기 경계 설계는 Phase 116에서 개발했다.
읽기 원천 adapter·임시 저장소 구현/검증은 Phase 117에서 완료했다. 운영 기록자/생산 연결은 후속이다.
현재 연구에서 두 경로의 차이를 보여주며 운영 판단을 자동 변경하지 않는다.
그 이후 전체 전술/탄약 cycle·매도/결제·Hard Cap/M1/FIFO·기업행사·환전/세금·벤치마크로 확장한다.
실제 source/vintage 선택·수집·원가 근거·실자료 OOS는 사용자 자료/승인이 필요한 범위다.
Phase 115 개발/배포로 UNSET 기준·FULLY_LIVE·자동 주문을 바꾸거나 전체 v2 통제군을 인증하지 않는다.

## 1.1.3 Phase 116 상태 정합 설계·계산 계약 — 승인 배포 완료

공통 신호 코드/발동·해제 산술/상태 전이를 Phase 115에 연결하고, 마지막 확정 상태와
현재 자료 품질을 분리한 checkpoint prototype을 구현했다. UNKNOWN 초기화·중복/역순·
규칙 변경·원천 확보 시각·이력 위조 재계산을 검증한다. 운영에는 새 latch를 활성화하지 않았다.
보조 과거 조회의 오늘 로그 누락 fallback은 DB-only·save=False와 KST 기준으로 수정했다.
상세 docs/PHASE116_ANNEX_STATE_ALIGNMENT_DESIGN.md.

원천 record/batch/checkpoint append-only·head 조건부 갱신·core/최종 regime 권위 분리,
읽기 무쓰기·seed/품질/rollout 설계를 완료했다. 임시 구현과 연구 참조 연결은 Phase 117에서 진행했다.
운영 DB schema/명시 기록자 코드는 Phase 118에서 개발했다. 생산 상태 연결은 미구현이다.
Phase 116 당시 잠정 선택 migration 10은 미등록이었으며 이후 코드 등록은 Phase 118을 따른다. 공표/vintage 부재를 추정 생성하지 않는다.

위 개발 묶음은 Phase 117의 읽기 adapter·임시 불변 원장·연구 참조 결속으로 구현했다.
실제 수집/공용 DB 이관·seed·생산 모드 전환은 해당 구현과 초기화 근거를 검토한 뒤
필요한 승인 범위로 진행한다. 실제 장기 표본/OOS는 별도 자료다.

## 1.1.4 Phase 117 원천·임시 원장·판단 참조 연결 — 승인 배포 완료

기존 운영 DB의 지표/meta·가격·최신 수집 원장을 한 snapshot에서 읽고 관측별 측정/품질을
계산한다. 실제 read-only 연결 확인에서 관측/meta/가격 날짜 결손과 naive 수집 시각을 드러냈다.
NFCI/Indeed 신선도 기준은 기본 미확정/차단이다. 앞으로의 수집 시각만 aware로 변경했고
음수 Sahm의 정상 해제 근거를 허용했다. 과거 DB 행을 수정하거나 새 수집을 실행하지 않았다.

불변 source/batch/checkpoint·CAS head와 전체 이력 재계산, 동일 후보 무증가·역순/규칙/자료
변경 거절·원자 rollback을 임시 DB에서 구현했다. DDL/기록은 OS temp/메모리에만 허용하며
Phase 117 당시 잠정 migration 10은 미등록이었다. Phase 118의 별도 정규화 schema 등록도 기존 1~9 계약을 보존한다.

같은 checkpoint/rules/batch/source/producer 참조를 canonical plan/packet과 사용자 확인형
근거에 연결한다. 연구 provenance이며 생산 상태/수량/gate나 권한을 변경하지 않는다.
상세 docs/PHASE117_OPERATIONAL_SOURCE_AND_SHADOW_JOURNAL.md.
전체 compile 379개·비-live 2,384 passed / 17 deselected·새 연결 검사 99개를 통과했다.

**장기 이력 검증/용량·신뢰 anchor와 운영 선택 migration/지정 기록자·lease API**는 Phase 118에서 개발했다.
완료 run/같은 lease의 명시 hook과 초기 차단 진단 발행은 Phase 119에서 완료했다.
다음 구현은 원천 품질 확인·현재 생산 차이 비교·v10 장기 참조/compact evidence → 최종 regime 연결이다.
NFCI/Indeed 신선도 기준·원천 공백 처리·seed 근거 결정이 필요하다. 코드 배포/공용 DB 확장,
실제 수집/shadow 생성·지속/해제 생산 적용은 필요한 승인 범위를 구분한다.

## 1.1.5 Phase 118 장기 shadow 이력·검증 anchor·명시 기록자 — 승인 배포 완료

정규화 원천 record/참조 batch·publication/CAS head·전체 replay·외부 감사 pin·같은 연결의
VerifiedCursor와 선택 migration 10/명시 기록자 API를 구현했다. 합성 501 사건/8MB 초과
replay와 migration 1~9 checksum 보존을 검사했다. 최대 100,000개 실측 성능/OOS 인증은 아니다.
전체 compile 384개·비-live 2,436 passed / 17 deselected·집중 검사 52개는 당시 검증 기록이다.
상세 `docs/PHASE118_LONG_SHADOW_HISTORY_AND_WRITER.md`.
사전 실제 복제 검토의 시간 순서 결함/적용 보류는 `docs/PHASE118_APPLICATION_READINESS_REVIEW.md`에
보존했다. 해당 결함과 운영 연결은 Phase 119에서 수정/검증하고 실제 v10 확장·초기 진단을 완료했다.
이 문서의 옛 미배포/v9/보류를 현재 상태로 취급하지 않는다.

## 1.1.6 Phase 119 결함 수정·운영 연결·좁은 shadow — 승인 적용 완료

시도 시작→lease 획득→완료 순서를 수정하고, 완료 log 이후 같은 lease의 선택 hook·감사 밖의
짧은 쓰기/시한/독립 실패를 구현했다. 전체 compile 387개·비-live 2,458 passed/17 deselected,
관련 검사 74개를 통과했다. 코드 `4a514fa`를 배포한 뒤 실제 v9→10 이관과 초기 차단 진단 1건을 적용했다.
기존 41개 내용/schema·이관 1~9 보존, 전체 replay/외부 pin 대조·integrity OK, lease 0·예약 Ready다.
원천 2,884 record, batch/checkpoint/publication/head 각 1행이다. 자동 기록 OFF·생산/주문 미연결이다.
상세 백업/감사 hash/승인 적용 기록: `docs/PHASE119_BOUNDED_SHADOW_ROLLOUT.md`.

**후속 개발**의 현재 생산 읽기 비교·v10 장기 참조/compact evidence/packet·plan 연결은 Phase 120에서
구현했다. 실제 23:23 KST 읽기는 기존 차단 shadow와 생산 Green을 비교 불가로 분리하고 DB를 보존했다.
남은 범위는 다음 자연 예약 run의 aware/lineage 확인·NFCI/Indeed 신선도 결정·
원천/가격 근거 보완·새 producer 전환 설계다. Indeed 금요일 투영은 연구 후보이며 v1에 채택하지 않았다.
초기 1건은 BLOCKED_DATA 진단이며 유효 seed/실제 OOS 인증이 아니다. 자동 지속 기록 선택,
최종 latch/regime 생산 연결과 활성화는 후속 검증/승인 범위다. 새 수집·외부 AI·주문을 실행하지 않았다.

## 1.1.7 Phase 120 원천 품질·생산 비교·장기 판단 참조 — 승인 배포 완료

같은 snapshot의 읽기 진단/생산 비교와 장기 replay의 compact v2 참조를 구현했다.
정확한 Indeed 금요일 53표본은 연구 후보로만 분리하고 UNSET/기존 v1 producer를 보존한다.
전체 compile 394개·비-live 2,503 passed / 17 deselected·focused 79개 통과다.
생산/수량/주문·실제 DB·예약은 변경하지 않았다. 실제 v10 읽기·기존 외부 pin·DB 전후 hash 일치다.
검증 결과/한계/필요한 운영 결정은 `docs/PHASE120_SHADOW_QUALITY_COMPARISON_BINDING.md`를 따른다.
새 앱/MCP 코드 로드·후속 자연 run·건강한 shadow/seed·생산 정합은 아직 인증하지 않았다.

## 1.1.8 Phase 121 발표 일정·원천 출처 검토 — 승인 배포 완료

명시 선택한 공개 일정/페이지 사실과 같은 readonly DB snapshot의 관측일을 대조하는 별도 CLI를 구현했다.
NFCI의 Eastern DST·휴일·달력 누락/만료와 오래된 페이지를 구분하고, Indeed의 일별 관측/주간 갱신을 분리한다.
01:31 KST 실제 읽기에서 확인한 관측일은 검토한 페이지 날짜와 일치했고 DB hash는 보존됐다.
날짜 일치는 원천 값·현재 upstream·과거 공표·실제 run 전체 결속 인증이 아니다.
기존 v1 producer와 DATA_QUALITY는 보존했고 신선도 정책은 UNSET·생산 연결은 OFF다.
전체 compile 397개·비-live 2,528 passed / 17 deselected·신규 25개를 통과했다.
79f3208 기능과 55a4b6c 설계의 master fast-forward·GitHub push·Drive apply/check 완료다.
자연 run 확인·운영 유예값·가격 원본 근거/producer 전환·실제 seed/OOS가 남는다.
상세 `docs/PHASE121_SOURCE_RELEASE_FRESHNESS_REVIEW.md`.

## 1.1.9 Phase 123 v1 동결 재생·가격 출처 감사 — 승인 배포 완료

별도 codex/annex-versioned-audit의 첫 묶음이다. 상세 docs/PHASE123_FROZEN_RUNTIME_REPLAY_AND_PRICE_PROVENANCE.md.
기존 v1/정책을 보존하면서 54개 로컬 의존 파일과 런타임 버전을 동결한 별도 읽기 runner,
전체 이력 감사/외부 pin 및 현재 QQQ 날짜·세션 공백/명시 파일 hash 목록을 구현했다.
03:02 KST 실제 v1 sequence 1 전체 재생·Phase119 외부 pin 일치와 실제 DB 전후 hash 동일을 확인했다.
그 이력은 과거 BLOCKED_DATA이며 현재 생산 health가 아니다.
shadow adapter 선택 범위의 price_asof 미확정 75행·날짜는 있으나 원본 lineage 미검증 101행,
2025-10-02~2026-10-02 예상 구간의 저장 날짜 없는 183세션을 확인했다. 원문 정정/백필은 하지 않았다.
전체 compile 404개·비-live 2,553 passed/17 deselected·신규 focused 25 passed다.
2e69ef4의 master ff·GitHub push·Drive apply/check를 완료했다.
당시 남았던 임시 generation/UNKNOWN·주간 adapter·로컬 v1 보관/새 화면은 Phase124로 이어졌다.
유효 seed·새 운영 세대/지속 writer·전체 실자료 OOS는 아직 완성되지 않았다.
새 DB/수집/유예값/자동 shadow/생산 연결은 적용하지 않았다.

## 1.1.10 Phase124 현재 정비 범위

현재와 과거 lineage 분리·공식 페이지의 확인 당시 날짜 대조·QQQ 연구 파일 계약을 구현했다.
새 판단은 6개 임시 테이블의 불변 세대/원천/이력/발행·CAS/rollback·UNKNOWN에서 재생하며 v10은 유지한다.
14:19 readonly 실제 입력의 임시 저장/전체 replay와 같은 snapshot의 생산 packet/M1 plan 참조를 확인했다.
현재 새 후보는 BLOCKED_DATA다. 원본 v1 외부 pin과 동결 54파일 archive의 전체 재생을 다시 대조했다.
실제 DB total_changes=0·전후 SHA 동일이다.

매도·결제·SGOV·고정 탄약 종료/재개·Hard Cap/M1·FIFO·분할/분배금·환전 연구 원장,
원천 핵심 신호/지속 상태 연결·같은 자본 통제군·비용 민감도·기간 분리를 확장했다.
일지·리뷰의 확인형 화면/입력·재생 ZIP과 기존 상담의 ACCOUNT_PATH_RESEARCH 읽기를 연결했다.
추가 원천 원문 다운로드·과거 행 정정·운영 세대 DB 이관/발행·새 생산 연결은 하지 않았다.
Python compile 424개·전체 비-live 2,607 passed / 17 deselected·관련 회귀 81 passed·독립 프로세스 재생 포함 연구 검사 26 passed를 통과했다.
15:00 KST 실제 readonly DB의 새 상태/연구/일지 화면 오류 0·177개 연결 mode=ro/query_only·파일 SHA 동일을 확인했다.
기능 ec39403/수정 f86ae34의 master ff·GitHub push·Drive apply/check를 완료했다.
현재 PC 본체 http://127.0.0.1:8501 health 200·새 화면을 확인했다.
새 프로세스의 합성 ZIP 재생/기존 상담 자료 query/read 통과. 실제 상담 클라이언트 재연결은 미검증이다.
완료한 일회성 자연 수집 확인 heartbeat만 삭제했다. 실제 수집 예약은 유지했다.

### 기록자 시간 제한 시험 관찰 (2026-10-13)

전체 회귀 시험에서 v11 기록자 임시 DB 시험 2개가 `AGOP_BUDGET_EXCEEDED`로 실패했다.
변경 전 master의 lease/만료 시험에서도 동일 실패를 재현했다. 이 PC의 반복 동결 자료·환경
검사가 기본 쓰기 예산 3초를 초과했다. 실제 운영 DB 기록자 실행·계측은 수행하지 않았다.
lease 정체성/만료·원자적 rollback 및 completed-run 적격성 시험은 명시 시험 deadline 30초로
분리했다. 운영 `WRITE_SECONDS=3.0`와 시간 초과 거부는 유지한다. 새 세대 기록자 활성화 전
실제 설치 환경에서 검사 비용·짧은 쓰기 경계를 계측/검토해야 한다. 시간 제한의 임의 상향이나
과거 capsule/manifest/pin 갱신으로 해소하지 않는다.

## 1.2 실제로 남은 작업

2026-10-04 후속 개발: [Phase125](PHASE125_SOURCE_DELIVERY_AND_CLOSED_ITEMS.md).
CRWD/TMF I1은 사용자 완료 확인으로 종결하여 아래 잔여에서 제외했다.
같은 수집의 값·확보 시각/발표 근거 검토와 기본 dry-run QQQ 자료 확보 도구를 개발했다.
후속 사용자 승인으로 QQQ 2025-08-01~2026-10-02 295세션의 별도 Yahoo 연구 자료를 실제 확보했다.
[Phase126](PHASE126_GENERATION_OPERATING_HISTORY.md): 183 누락 세션의 연구 후보 대조·새 세대 정규화 이력/동결 재생/선택 v11·명시 lease 기록자를 개발했다.
[Phase127](PHASE127_INTEGRATED_READ_ONLY_USE_AND_RESEARCH.md): 새 세대의 같은 snapshot 전체 감사 참조를 판단 근거·packet/plan·MCP 초기 읽기·자료 화면으로 연결했다.
제공 입력의 롤링/전술 묶음 제외/동일 비용·지연 통제군과 QQQ 확보 파일의 별도 소급 연구·안전한 ZIP 읽기를 개발했다.
전체 전술 원천·장기 실자료·실제 사용자 새 판단 저장을 인증한 의미는 아니다.
Phase127 검증: Python441파일/전체2,694통과·17 live_api 제외. 기능 코드는 이 검증 이후 변경하지 않았다.
통합 d99f326의 master ff-only·GitHub push·Drive apply/check와 실제 DB v10→11 승인 이관을 완료했다.
기존 47개 내용/구조·sequence·이관 1~10 보존, 새 6개 빈 테이블, 검증 백업과 이전 60개 백업 보존을 확인했다.
05:18 KST 새 M1 packet/plan·초기/후속 MCP 참조 동일·동결 재계산 MATCH·v1 외부 pin 재생을 확인했다.
현재 새 참조는 NO_CURRENT_GENERATION이다. 실제 새 세대 등록/발행·자동 shadow·생산 전환은 별도다.
표의 가격 공백은 2026-10-04 21:37 읽기 snapshot이다. 다음 현재값은 다시 조회한다.

| 순서 | 잔여 | 먼저 준비/검증할 것 | 자료·사용자 결정 |
|---|---|---|---|
| 1 | 가격/과거 원본 근거 | 승인 Yahoo 연구 파일 295세션/기존 183 결손의 후보 확보 완료. 원본 날짜 미확인 75행·장기 bubble trace의 원본 근거는 미해결 | 별도 소급 QQQ 연구/ZIP 연결은 Phase127 구현. 추가 원천·당시 vintage는 필요하며 기존 날짜 정정을 인증하지 않음 |
| 2 | 주간/HY 신선도 정책 | 발표 일정/실제 최신 관측일/현재 run 확보를 대조. 공식 최신값과 같지만 gate가 막는 원인을 별도 보고 | 숫자/발표 기반 정책은 근거 후 확정. 현재 UNSET/차단을 임의 정상화하지 않음 |
| 3 | 새 세대의 실제 한정 기록 | Phase126~127 코드·실제 DB v11 이관/기존 47개 보존 완료. 새 68파일 capsule은 로컬 보관했고 실제 새 이력은 0건 | 완료된 같은 run/live lease의 한정 발행 범위(D2), 자동 shadow와 생산 전환(D3)은 각각 후속 결정. 실제 장기 용량은 별도 검증 |
| 4 | 전술 전체 원천·장기 검증 | Phase127 제공 feature 묶음 제외·경로 보존 롤링·동일 비용/불리한 가격/지연 통제군 구현. 전체 원천 전술·500프레임 초과 긴 일별 경로·공통 실 ETF 기간은 후속 | 원천/vintage·기간·연구 집행 가정(D4). 실제 90관측/5독립 episode·OOS·수용 기준(D5) |
| 5 | 새 기능 실사용·상담 연결 | Phase127 같은 owner snapshot 전체 재생 참조·packet/plan hash·MCP 초기 읽기/새 ZIP 소비자 연결. 실제 새 판단 저장/선택 ZIP의 사용 확인은 별도 | 실제 새 기능 사용/ZIP 선택(D6). 종결된 상담 시험은 반복하지 않음 |
| 병행 | 사용자 실제 새 기능 사용 | 새 앱의 새 화면, 선택 ZIP/ETF의 해당 필드만 확인 | 실제 판단 내용·ZIP 보관 선택(D6). 외부 AI 전송·기존 종결 상담 시험 재실행을 포함하지 않음 |

지금 사용할 수 있는 기존 수동 운용·자료 점검·제공 입력의 연구 계산과,
새 지속 판단의 생산 활성화/전체 실자료 성과 인증을 구분한다.
완료한 통합 배포·DB v11 이관·기존 상담 종결 시험은 다시 요구하지 않는다.

## 1.3 남은 작업의 결정 시점과 구현 설계

상세 `docs/PHASE122_REMAINING_WORK_DECISIONS_AND_DESIGN.md`.
Phase121 코드 배포(D0)는 완료했고 자료 지연 시 미확정/차단·경보를 분리하는 원칙(D1)을 승인받았다.
D1 숫자 유예값은 UNSET이며 현재 생산 정책에 새 값을 적용하지 않았다.
실제 추가 수집/복구/DB 확장(D2), 자동 shadow 기록과 생산 전환(D3)은 범위·근거·검증 결과를 준비한 뒤 결정한다.
연구 자본/기간/집행 가정(D4)과 성과 허용치(D5)는 입력표·실제 비교/OOS 보고 후 확정한다.
I1(CRWD 분할 기준 원가·TMF 과거 매입 누락)은 2026-10-04 사용자가 완료를 확인하여 종결했다.
앞으로 잔여 작업·증빙 요청·재검증 대상으로 다시 올리지 않는다. 새 실사용 사례/ZIP 선택(D6)만 해당 작업 때 필요한 부분을 받는다.

기술 설계 순서는 자연 run/읽기 연결 → v1 버전 보존·임시 generation → 원천/가격 후보·주간 adapter →
한정 shadow/지속 기록 → 같은 snapshot의 생산 전환 검토다.
전체 v2 신호/전술·현금/매도/결제/cycle·회계/FIFO/기업행사·동일 조건 비교/연구 관문은
순수 계산/임시 자료로 나눠 개발하고 원천 없는 실제 기간의 완성 판정은 보류한다.
Phase122 문서 작성으로 신선도/수치 UNSET·생산 권한·DB·예약을 바꾸지 않았다.

## 2. 실제 주 PC를 바꿀 때 필요한 확인

안내: `docs/MAIN_PC_MIGRATION.md`, 검증 범위: `docs/PHASE108_MAIN_PC_INSTALLATION.md`.

1. 기존 PC 수집/앱/예약 중지, 백업, Drive 동기화 완료.
2. 새 PC 본인 로그인, 로컬 자료/키 연결, 설치기 경로/PRIMARY 확인.
3. 상담 프로젝트 신뢰·MCP 연결, 선택한 예약 등록과 첫 실제 수집 결과 확인.
4. 필요하면 Git 제외 과거 가격 캐시 등 개인 부속자료를 별도로 이전.

아직 실제 다른 물리 PC의 로그인·신뢰·실제 예약 첫 수집은 시험하지 않았다.
현재 PC를 다시 설치하거나 다른 PC를 임의 승격할 필요는 없다.
GitHub만 받아서 개인 로그인·키·자료까지 자동 복원된다고 말하지 않는다.

## 3. 종결 항목 — 역사 원가 재요청 금지

2026-10-04 사용자 최신 확인으로 CRWD 분할 기준 원가와 TMF 과거 매입 누락은 완료·종결했다.
향후 인계·잔여 작업·사용자 판단 목록에 다시 포함하거나 증빙/동일 시험을 반복 요청하지 않는다.
이는 사용자 완료 확인을 기록한 것이며 이번 개발에서 DB를 수정하거나 세금 신고를 새로 인증한 의미는 아니다.
다른 새 결함이 실제로 발견되면 그 결함의 근거와 영향만 별도로 보고한다.

## 4. 시간이 필요한 전략 증거 — 현재 상담의 장애 아님

정본: `docs/STRATEGY_ACCEPTANCE_CRITERIA_V2.md`.

- 스마트 적립: 252영업일·12가상월 등 정본 관문에 맞는 관측과 비용 포함 성과.
- 그림자·룰: 90관측·독립 에피소드, 룰별 최소 5건 등 실제 순기여.
- 승격: 월말 구조 준비 2회, structure/momentum/execution 준비, 수치 수용 기준과 사용자 승인.
- 현재 수치 기준 `UNSET`을 임의로 보충하지 않는다. M1은 유지하지만 FULLY_LIVE/자동 주문은 열지 않는다.

과거 문서의 관측 수나 경고를 오늘 값으로 복사하지 않는다.
현재 구조 전환·현금/성장 버킷 과제는 최신 패킷과 canonical plan으로 별도 사용자 검토한다.

## 5. 별도 구현·연구 과제

### 코어 교체 평가기

`docs/CORE_VEHICLE_REPLACEMENT_GUIDE.md`의 계약은 있으나 완성된 자동 후보 평가기로 간주하지 않는다.
ARA/월간 건강을 역할 ID로 통합하고, 후보 공식 근거·기준일·SHA·하드 게이트·면제 사유,
126관측/2분기 비교·결정론 점수·사용자 승인형 전환을 별도 설계/구현한다.
과거 fallback 문자열은 승인된 대체재가 아니다.

### 채권 방어 연구

`docs/PHASE61_BOND_STOCK_COMOVEMENT_DESIGN.md`의 연구 그림자는 연결돼 있다.
공식 역사 계산 대조, 비용 포함 walk-forward/OOS, 252거래일·인플레/디플레 에피소드,
세금/회전율/회복기간 비교가 별도 남는다. 새 정책 버전·사용자 승인 없이 생산 목표를 바꾸지 않는다.

## 6. 선택 정비 — 필요성이 생겼을 때만

- 추가 모델/실제 앱 장기 압축·재접속 검증: 모든 환경 인증은 아니지만 기존 상담 완료를 취소하지 않음.
- 실질 GDP 나우캐스트 소비처/장기 원천 적합성: 현재 오류라는 증거 없이 교체·반복 수집하지 않음.
- 구 venv·worktree·호환 provider·역사 화면: 사용처·복구 필요 확인 후 삭제 범위 승인.
- 검증되지 않은 백테스트: 자본 보존·현금·no-lookahead·cycle 검사 전 활성 메뉴 복구 금지.
- 완전한 계좌 성과/세금 인증: 기존 부분 참고 계산의 한계를 별도 프로젝트 범위 없이 확장하지 않음.
- 오래된 기업 파일 연결 경고: 원본 증거가 생기면 조사하되 과거 Frozen의 해시를 소급 교정하지 않음.

## 7. 새 세션의 종료 기준

먼저 최신 상태와 이번 요청을 확인한다.
파악 요청이면 요약·미확인·다음 선택을 보고하고 멈춘다.
수정 요청이면 승인 범위 수정·검증·결과를 보고한다.
배포 승인까지 있을 때만 커밋/fast-forward/push/Drive 동기화를 정식 절차로 완료한다.
완료한 시험을 이유 없이 반복하거나 선택 연구를 필수 복구로 바꾸지 않는다.
