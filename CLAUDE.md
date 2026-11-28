# 크로노스 함대 — 개발 컨텍스트

개발·감사 착수 전에 [공통 개발 Guardrails](docs/CORE_GUARDRAILS.md)를 읽고 승인된 적용 상태를 확인한다. 최초 효력 전에는 기존 v3.4 품질·승인 계약을 따른다. 효력 확인 후에는 위험도 분류, 모델·effort 선택, 감사 증빙과 계획·완료·보류 보고에 공통 지침을 적용한다.

### 2026-11-26 운영 경로 이전

운영 본체와 읽기 상담은 `D:\chronos-system\chronos-fleet`, `D:\chronos-system\chronos-advisor`다.
운영 DB와 보호 자료는 같은 루트의 `chronos-data`에 둔다. Drive 연구 위치는
`G:\내 드라이브\Chronos-Cloud\크로노스 시장자료`다. 기존에 기록한 서식과 운영 경로는
당시의 증거로 읽고, 현재 설치는 `docs/CHRONOS_STORAGE_LAYOUT.md`와 인수인계서 맨 위를 따른다.

### 2026-11-18 환전 통화별 정산 연결

최신 범위는 `docs/BROKER_FX_CASH_20261118.md`와 보호된 `20261115-cash-events-b719c46d/result.json`을 따른다.
선택 v18의 불변 환전 원장·PC/모바일 검토·수집 후 최초 기장을 연결한다. 메리츠 신청/현금 대조와
토스의 결제 순액을 보존하며 임의 환전 짝·외부 입금·현재 잔액·주식 원화 원가를 만들지 않는다.
18일 실제 원문 검토는 메리츠 6건/12행·토스 91일/194행과 17일 환전 없음이었다.
실제 적용·첫 적격 신규 기장·검사·백업·원격 반영은 위 결과의 항목별 상태로 확인한다.
메리츠 최근 수집 탐색을 64회로 맞춘 읽기는 4건 검증/보류 0이었다. 기존 448행을 재기장하지 않는다.
메리츠 배당·이자/RP·내외부 이체·기업행사·시작점 v2와 전체 성과/원화 세금은 계속 남아 있다.
15일 완료된 복구/예약/백업 결과는 이전 문서의 보호 확인서를 유지한다. 데일리 리뷰와 완료 시험은 반복하지 않는다.

> 정식 전략명: **크로노스 적응형 성장 전략** (Chronos Adaptive Growth). 정책 식별자는 `adaptive_growth_v2`를 유지한다.

## 프로젝트 개요
- Python/Streamlit 1.55 기반 투자 포트폴리오 관리 시스템
- 구현 상태·운용 인수인계: 저장소 `chronos_handover_v2026.08.02.md`
- 새 개발 채팅 붙여넣기 시작문: `docs/START_NEW_CHAT.md`
- 최신 방법론/인계 정비: `docs/PHASE128_METHODOLOGY_AND_NEW_CHAT_HANDOVER.md`.
  Phase127 실제 DB v11·미발행 새 세대·전략 수치 보존·문서 해시/과거 동결 보관 경계를 구분한다.
- 신전략 투자 논리·전략·전술 상세 정본:
  `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`
- DB (운영): `D:\chronos-system\chronos-data\db\chronos.db` (이전 시점 v18).
  토스 배당 선택 v15 및 최신 적용 상태는 `docs/BROKER_FULL_SYNC_20261111.md`의 실행 결과와 실제 schema를 따른다.
  `G:\내 드라이브\Chronos-Cloud\과거 보관\chronos-fleet-db\chronos.db`는 원본 보존/retired이며
  운영 경로로 재접속하지 않는다.

## 실행 환경

- 2026-11-15 재가동·누락 날짜·알림: `docs/RESTART_CATCHUP_20261115.md`.
  증권사 종료 이력·13일 시장자료 보충을 확인하고 내부 날짜 구멍·긴 회고 요청·남은 이력 재시도를 보강한다.
  불명 알림은 사용자 승인으로 재전송 없이 확인 처리했다. 절전 복귀 3분 수집도 승인받았다.
  실제 새 예약·서버·금융 v17과 등록·새 수집은 보호 실행 결과를 따른다. 데일리 리뷰는 제외한다.

- 2026-11-12 금융/백업 후속: `docs/FINANCIAL_COMPLETION_20261112.md`.
  증권사 전용 암호화 Drive 왕복·11:10 예약·별도 진단 알림을 연결했다.
  메리츠 실제 USD 비용 소비와 토스 고유 주문/실제 결제의 선택 v17을 확장한다.
  운영 schema·새 등록·서버·검사·원격 상태는 해당 보호 실행 결과로 확인한다. 기존 448행·4건을 재기장하지 않는다.

- 2026-11-11 전체 동기화 확인/확장: `docs/BROKER_FULL_SYNC_20261111.md`.
  메리츠 4건/연결 8행의 실제 기장·동일 요청 재시도·원장 448행을 확인했다.
  당일 조회·토스 주문 관측·모바일 전체 페이지·범위/기장 상태·미확인 유형/실패 감시와
  토스 배당의 향후 자동 기장을 연결한다. 이번 작업은 GitHub push+Drive 미러 승인을 받았다.
  실제 새 적용·선택 v15·예약 재시도 정책과 복구 보존은 위 문서의 보호된 결과를 확인한다.

- 2026-11-11 현재 운영 인계: `docs/START_NEW_CHAT.md`, `docs/TODO_NEXT.md` 및
  `docs/BROKER_LEDGER_SYNC_20261110.md`. PC와 모바일의 현재 계좌·거래 목록은
  메리츠·토스 수집 자료를 읽는다. v16의 첫 묶음 이후 남은 원장·결제 검증은 이어간다.

- 2026-10-28 당시 운영 검증 기록: docs/PLATFORM_HANDOVER_20261028.md.
  Healthchecks 60초/180초 유예·공식 봇 DOWN/UP 폰 수신, 같은 Advisor 프로젝트의 새 상담 채팅 RO 도구 14개 노출,
  새 1,922파일 암호화 Drive 왕복/USB 키 복원과 실제 재부팅 후 삼성 메뉴 정상을 확인했다.
  Advisor 자료 조회는 하지 않았다. 서버/백업 사본은 로그인 전, 첫 cloud ACK는 로그인 직후다.
  순수 로그아웃은 사용자 선택으로 보류했고 임시 관측/한정 복구 작업은 Disabled다.
  USB 물리 분리·실제 금융 사실 저장·전체 RPO/RTO/새 물리 PC는 남는다.
  private 대용량 전송은 성공했으나 정식 도구 개선·구 코드 참조/삭제 후보 조사가 다음 개발이다.
  아래 문서의 외부 계정/Advisor 재연결·복구 갱신 대기는 당시 기록으로 구분한다.

- 2026-10-27 승인 운영 적용: `docs/PLATFORM_APPROVED_OPERATIONS.md`.
  금융 기록 ON/schema 2·실제 LOCAL SERVICE 서버/최근 ACK READY와 정기 Telegram을 적용했다.
  실제 backup 중단/300초 경과의 gate 503·복구 및 장애/복구 전송을 확인했고 삼성 기록 화면은 사용자 정상 확인이다.
  지금 실제 저장할 사실은 없어 운영 시험 입력을 하지 않았다. 자동 주문/새 세대·전략 수치는 그대로다.
  외부 감시 계정 연결과 실제 로그아웃은 사용자 선택으로 다음 PC 접속 때 진행한다.
  코드·인계 문서의 Google Drive 승인은 해당 GitHub push+Drive 반영/검사를 포함한다.

- 2026-10-27 운영 후속 확인·격리 기록 리허설: `docs/PLATFORM_RECORD_REHEARSAL.md`.
  실제 14:31 재부팅 후 자동 서버/백업/감시 기동, 15시 첫 SSD 수집·lease 반납/최신 ACK를 확인했다.
  선택 원천 증거의 기존 degraded는 유지한다. 새 보호 사본의 실제 API/모바일 화면에서
  응답 유실/중복 방지·파생 재개·백업 만료 차단을 검증한다. 실제 금융 저장·알림 활성화,
  삼성 실기기 기록·로그아웃/회선 장애·5분/1시간 전체 복구와 새 물리 PC 인증은 별도다.

- 2026-10-27 실제 SSD/선택 12~14 초기 적용과 무인 시작 수정: `docs/PLATFORM_UNATTENDED_EXECUTION_POLICY.md`.
  기존 53테이블/이관 1~11 보존·새 5테이블 0행, Drive 연구 root 유지와 구 DB retirement를 확인했다.
  무인 신원의 기본 Restricted로 파일 실행이 막혀 보호된 고정 runner/inspector의 세션 옵션을 명시한다.
  OS 정책·금융 기록·정기 알림/재부팅·주문은 변경하지 않는다. 실제 무인 후속 결과는 개인 운영 receipt를 따른다.

- 2026-10-27 전환 사전 점검: `docs/PLATFORM_TRANSITION_PREFLIGHT.md`.
  5519e40 승인 GitHub·Drive 일치를 재확인했다. KEEP_ALL을 기존 수집/이관/정비 백업까지 통일하고
  새 이름·배타 생성으로 이전 백업 덮어쓰기를 막는다. 사용자는 새 연구 자료를 계속 Drive에 저장한다.
  새 v2 KEEP_SOURCE 전환 계획은 연구 원본 경로를 유지하고 SSD 사본은 복구용으로만 보존한다.
  실제 설정/DB/예약·서버와 금융 기록 활성화는 별도 중단 시간·실행 계획의 적용 결과를 따른다.

- 2026-10-25 운영 전환 준비 묶음 1: `docs/PLATFORM_RELEASE_READINESS.md`.
  v12 원 확인서의 별도 선택 14 파생 재개·PC 특수 도구의 명시 plan/정비 경계,
  age 암호화/USB 비밀키·서버 공개키 분리/전용 Drive 왕복과 KEEP_ALL을 준비한다.
  b36cf42 승인 동기화는 완료됐다. 실제 개인 증거와 무인/SSD/선택 이관/기록 활성화를 구분한다.
  아래 옛 v12 재개 미지원·암호화 미구현은 당시 기록이다. 이번 새 변경 push는 별도 승인 범위다.

- 2026-10-23 실제 자료 복구 준비: `docs/PLATFORM_RECOVERY_REHEARSAL.md`.
  새 kit schema 2의 검증 DB 원문 역할과 파일 내용/DB manifest에 결속한 plan·복원 대조를 추가한다.
  과거 v1 형식/hash는 유지한다. 전날 개인 텔레그램 시험/삼성 수신은 완료 기록이며 정기 발송은 OFF다.
  Drive 실제 자료 목록·새 로컬 복구 증거와 운영 SSD/예약/기록 권한 전환·외부 복구 인증은 구분한다.

- 2026-10-21~22 휴대폰 알림/계산 재개/개인 자료 복구: `docs/PLATFORM_NOTIFICATIONS_AND_RECOVERY.md`.
  사용자는 텔레그램을 선택했다. 진단만 전달하는 명시 worker·불명 자동 재전송 금지·외부 생존 신호,
  기존 v13 공통 명령의 금융 사실과 분리한 파생 재개·부분 결과와 전체 개인 파일 NEW 복원 도구를 준비한다.
  v12 원래 3개 기록의 파생 재개 저장 계약, 실제 알림 연결/전송·보존/암호화와 전체 운영 인증은 별도다.
  `694fcef`의 GitHub·Drive 승인 동기화는 완료됐다. 새 무인 예약/DB/설정·서버 재시작/기록 권한은 변경하지 않는다.

- 2026-10-21 W04 기동/감시: `docs/PLATFORM_STARTUP_MONITOR.md`.
  기동 저장소 bounded wait, 실행 식별·별도 로컬 관측/알림 대기 이력·감시 stale/PC·모바일 표시를 준비한다.
  기존 로그인 pilot의 DB 가용성 실패를 확인해 같은 읽기 설정/기존 예약만 재실행하고 private HTTPS를 확인했다.
  새 무인 등록/설정·DB/수집·기록 권한 변경과 새 코드 재시작 적용·폰 알림/전체 복구 인증은 별도다.
  `40d7622` 승인 동기화는 완료됐다. 아래 묶음의 승인 대기는 당시 기록이다.

- 2026-10-21 W03 외부 원문 보관 1개: `docs/PLATFORM_EXTERNAL_ARCHIVE.md`.
  기존 테이블/어드바이저 읽기를 유지하고 v13 불변 receipt에 원문 전문·감사 근거를 원자 보존한다.
  기존 v12 3개+신규 v13 20개로 일반 입력 23개를 구현했다. `1cb4f39` 승인 동기화는 완료됐다.
  기동/휴대폰 알림·파생 명시 재개/특수 도구·전체 private 복구/정기 ACK·실제 운영 전환은 후속이다.
  운영 DB/설정/예약/서버·실제 기록 활성화와 전략/생산 세대·주문 권한은 변경하지 않는다.
  아래 과거 개수와 승인 대기는 해당 묶음 당시 기록이다.

- 2026-10-21 W03 기간 결산/사용자 메모 2개: `docs/PLATFORM_PERIOD_COMMANDS.md`.
  같은 입력·코드/후보 hash 재대조와 자동/메모 독립 CAS·기존 v13 원문 감사/원자 receipt를 구현한다.
  전체 23개 중 22개 구현/외부 원문 1개 후속이다. `d9f6798` 승인 동기화는 완료됐고 아래 개수는 당시 기록이다.
  운영 DB/설정/예약/서버·실제 기록 활성화와 전략/생산 세대·주문 권한은 변경하지 않는다.

- 2026-10-21 W03 수동 관측/개인 제약 2개: `docs/PLATFORM_OBSERVATION_COMMANDS.md`.
  기존 v13 감사에 구조화 근거를 결속하고 미확정/UNSET·당시 시각·기존 비용/위험 의미를 보존한다.
  전체 23개 중 20개 구현/3개 후속이다. `defd772` 승인 동기화는 완료됐으며 아래 개수는 당시 기록이다.
  운영 DB/설정/예약/서버·실제 기록 활성화와 전략 승격/주문 권한은 변경하지 않는다.

- 2026-10-21 W03 판단 연결/복기 평가 2개: `docs/PLATFORM_DECISION_COMMANDS.md`.
  원문·당시 거래/연결·평가 이력을 보존하고 RO preview/대상 CAS/원자 감사·receipt를 공유한다.
  전체 23개 중 18개 구현/5개 후속이다. 아래 개수는 해당 묶음 당시 기록이다.
  `78e63ca` 승인 동기화는 완료됐고 운영 DB/설정/예약/실제 기록 활성화는 변경하지 않는다.

- 2026-10-20 W03 자금 사이클/실행 메모 4개: `docs/PLATFORM_AMMO_COMMANDS.md`.
  서버 현금 근거 재대조·최초 분모 고정·보충 분리·명시 종료/실행 여부와 원자 거래 메모를 구현한다.
  전체 23개 중 16개 구현/7개 후속이다. 아래 이전 묶음의 개수는 당시 기록이다.
  `d9d9e43` 승인 동기화는 완료됐고 운영 DB/설정/예약/기록 활성화는 변경하지 않는다.

- 2026-10-20 W03 추가 관리 6개: `docs/PLATFORM_PORTFOLIO_COMMANDS.md`.
  그룹 정정/취소·위성 분류/거래·기준점 설정/삭제의 RO preview/대상 CAS/감사·PC/모바일 관리를 구현한다.
  v12/v13 SQL·서명/운영 v11/설정/예약/실제 기록 활성화는 보존한다. 전체 23개 중 12개 구현/11개 후속이다.

- 2026-10-20 W03 현금 3개 명령/감사·확인서/PC·모바일 폼: `docs/PLATFORM_CASH_COMMANDS.md`.
  새 선택 이관 13은 코드/임시 DB 검증이며 운영에는 미적용이다. v12 원래 SQL/서명은 유지한다.
  운영 v11 조회/기존 v12 기록 호환, 신규 명령의 v13/ACK 차단과 쓰기 OFF를 구분한다.
  나머지 17개 입력 대체·운영 전환·무인/정기 백업/전체 복구는 후속이다.

- 2026-10-20 개발 격리/입력 이관 설계: `docs/PLATFORM_DEVELOPMENT_ISOLATION.md`,
  `docs/PLATFORM_INPUT_PORTING.md`. 설치 profile/상속 CHRONOS 환경은 시험 시작 전 차단한다.
  임시 DB/fixture만 허용하며 운영 경로 권위는 유지한다. 새 명령은 설계이며 route/DDL는 추가하지 않는다.
  소스 시험 증거와 운영 설정/RO 확인 증거를 구분하고 운영 config를 복사해 receipt를 맞추지 않는다.

- 2026-10-18 기록 수용 준비/실제 운영 미전환의 최신 계약: `docs/PLATFORM_RECORD_ADMISSION.md`.
  기존 schema 1 조회 config/운영 v11은 유지한다. 새 schema 2 명시 writer와 300초 cloud ACK gate는
  구현 준비이며, 아래 pilot의 쓰기 OFF 설명과 구분한다. 5분/1시간 운영 인증은 별도다.
- Python venv: `D:\chronos-system\chronos-fleet\venv\Scripts\`
- 앱 실행: 운영 본체의 `START_CHRONOS.cmd`
- py_compile 검증: `D:/chronos-system/chronos-fleet/venv/Scripts/python.exe -X utf8 -m py_compile <file>`
- 매일 자동 수집: Windows 작업 스케줄러 `ChronosFleet_Unattended_COLLECTOR` (09:00 + 15:00 KST + StartWhenAvailable).
  구 `ChronosFleet_Collect`/`ChronosFleet_ServerPilot`은 2026-10-27 전환 후 Disabled다.

## 2026-10-14 SSD·무인 백업 준비

- 최신 범위/전용 Google 인증/실제 전환 순서: `docs/PLATFORM_SSD_UNATTENDED.md`.
- 앞선 `f2a1d47` GitHub·Drive 동기화와 사용자 삼성폰 접속 확인은 완료됐다.
- schema 3 FROZEN/API_ONLY의 DB 쓰기 통제, 승인 plan 결속 새 SSD 사본·연구/비밀 보존,
  immutable Drive provider ACK/새 폴더 재다운로드·검증, 무인 LOCAL SERVICE 작업을 준비한다.
- 실제 운영 v11·Drive 경로/기존 예약·조회 pilot는 유지한다. 새로운 host 설정·경로·v12·
  운영 기록 활성화/예약 교체와 전용 OAuth/5분·1시간 전체 인증은 실제 운영 receipt로 구분한다.
- PC 새 브리핑은 폰과 같은 개인 HTTPS다. 기존 Streamlit 명령은 전체 원장·수정·세금 보조 화면이다.

## 2026-10-14 개인 서버 조회 시범 운영

- 현재 설치/실제 전환 계약: `docs/PLATFORM_SERVER_OPERATIONS.md`.
- 공식 서명/해시 확인 Tailscale, 본인 PC/삼성 로그인·Serve 활성화, private HTTPS → localhost 읽기 API.
- `server_runtime.py`는 기본 읽기 preflight, 명시 serve의 쓰기 OFF/프로세스 RO. 개인 server config는 Git 제외.
- `setup_server_pilot.ps1`은 명시 등록의 Interactive/Limited 시범 작업이다. 무인 운영/로그아웃 인증과 구분한다.
- `server_backup.py`: RO snapshot/SQLite backup/전체 typed table hash·schema/무결성 확인, 새 파일만 복원.
  자동 삭제/구 DB 교체/이관/수집은 없다. Drive 마운트 복사와 실제 cloud ACK를 구분한다.
- 실제 v11 사본 복원과 사본 optional v12의 원본 53테이블·1~11 보존/receipt 0을 검증했다.
  운영 v11/DB 경로/본체 예약은 유지한다. SSD 전환·writer/무인 실행·외부 RPO는 구체 후속 승인 범위다.
- 구현 검증은 source receipt, 실제 pilot/삼성 확인/예약 상태는 개인 운영 receipt를 따른다.
- 이전 UI `08d4b19`의 GitHub·Drive 승인 동기화는 완료됐다.

## 2026-10-14 PC·모바일 브리핑 UI

- 현재 UI/검증/운영 전환: `docs/PLATFORM_BRIEFING_UI.md`, 소스 `web/`, 배포 파일 `web/dist/`.
- 본인 인증 `/app/` + 공통 API. 반응형 5화면, 구조화 기록/원래 입력 receipt 확인, 저장 참고 성과/계좌 인증 대기 분리.
- Node 개발 의존성은 별도이며 기존 Python venv를 바꾸지 않는다. 운영 실행에는 정적 dist를 쓴다.
- snapshot/개인 원장을 브라우저에 캐시하지 않는다. 미확인 요청 1개만 현재 탭 sessionStorage에 보관한다.
- 삼성 실기기/HTTPS/무인 실행/승인 v12/복구·이전은 후속. 공용 DB v11·구 앱/예약·권한은 보존한다.

## 2026-10-14 공통 조회·기록 API

- 구현/접속/중복·충돌/partial·운영 전환: `docs/PLATFORM_API.md`.
- `platform_api_core.py`: 기존 파일 RO 단일 snapshot, 지정 기록자 transaction의 사실+receipt 원자 commit.
- `platform_api.py`: localhost 본인 proxy identity/정확한 Origin/JSON/확인 헤더, writes 기본 OFF. import/factory I/O 없음.
- 공용 DB v11 유지. 새 optional migration 12는 승인 전 미적용이며 조회 호환·기록 차단을 유지한다.
- 구 UI의 현금/판단 쓰기 계약은 유지하고 신뢰된 서버 기록자의 transaction 합류 함수를 공유한다.
- 신규 기록 뒤 구 DB 덮어쓰기/schema 낮추기 금지. PC/삼성 Android UI·서비스/복구/이전·원격 MCP는 후속.

## 2026-10-13 플랫폼 기반 정비

- 구현/후속 경계: `docs/PLATFORM_FOUNDATION.md`. 삼성 Android, 기록 손실 5분/복구 1시간 목표.
- schema 2의 PRODUCTION/DEVELOPMENT DB 역할은 경로 이름과 분리한다. 기존 schema 1/Drive 계약은 유지한다.
- 기존 파일 mode=rw/ro와 지정 기록자·query_only를 적용한다. 실제 설정·DB 위치·예약은 이번에 바꾸지 않는다.
- 동일 bytes의 import 해석만 재사용하며 소스/hash·환경·lease·schema 검사는 계속 수행한다.
- 관련 시험/최종 전체 검증과 결속 receipt는 `validate_development.py`를 사용한다. 전체 검증 중 소스를 편집하지 않는다.
- 서버/PWA/원격 MCP·실제 이전·새 generation/주문 활성화는 이번 기반 묶음의 완료 범위가 아니다.

## Phase 108 개인 주 PC 이전

- GitHub 저장소 하나에서 `SETUP_CHRONOS.cmd`로 본체/어드바이저를 함께 준비한다.
- `chronos.local.json`은 Git 제외 PC 경로/기록자 설정이다. DB/수집/연구/일지 소비자가
  함께 읽으며 기존 환경변수 충돌은 차단한다. 설정 없는 기존 환경은 종전 계약 유지.
- 새 설치는 구 PC 중지·백업·Drive 동기화의 명시 확인 후 해당 호스트를 PRIMARY로 설정한다.
  MCP는 항상 읽기 전용이다. 자동 수집 등록도 별도 명시 선택이며 설치 중 수집/AI/migration은 없다.
- 안내 `docs/MAIN_PC_MIGRATION.md`, 검증 `docs/PHASE108_MAIN_PC_INSTALLATION.md`.
- Phase 106~107 배포와 9월 22일 실제 같은 세션 본문 재수신 검증은 완료했다.
  아래 역사 항목의 배포 대기/세션 재사용 미달은 당시 기록이며 현재 필수 잔여 작업이 아니다.

## Phase 31 운영 권위 계약 ⭐

- 공용 DB 후보가 없거나 둘 이상이면 fail-closed. **로컬 자동 폴백 금지**.
  `CHRONOS_ALLOW_LOCAL_DB=1`은 temp/local-dev 테스트 전용이다.
- 기본 지정 기록자: `DESKTOP-M39QKF4`. 계획된 전환만
  `CHRONOS_WRITER_HOST`로 수행한다. 보조 PC의 공용 DB 연결은 SQLite
  `query_only`로 강제된다.
- 수집은 `collect_lease`로 DB당 1개만 허용한다. stale lease는 TTL 12분 뒤
  자동 회복하며 원인 확인 전 직접 삭제하지 않는다.
- **페이지 단순 로드/rerun은 DB write·DDL·수집·백필·네트워크 0**.
  사용자가 누르는 입력/수집 버튼만 명시적 작업 경계다.
- 앱/수집 런타임에서 migration 금지. 지정 기록자에서
  `migrate_db.py --status` → `migrate_db.py --plan` →
  `migrate_db.py --apply` 순서로만 수행한다.
- 수동/자동 sqlite 백업의 현재 기본은 **KEEP_ALL(삭제 없이 보관)**이다. 과거 최근 **60개** 정책은 종료했다.
  수집/이관/정비도 같은 기본을 쓰며 양수 keep의 삭제 정비는 별도 승인이 필요하다. DB 복원은
  `docs/EMERGENCY_PROTOCOL.md`의 검증 절차를 따른다.
- 운영 DB를 직접 수정하는 일회성 스크립트는 기본 dry-run +
  `--apply` + writer/schema/backup preflight 계약이 필수다.

## Phase 32 데이터 lineage 계약 ⭐

- `market_indicators.date`는 materialization 날짜다. 실제 원천 기준일은
  `indicator_meta.observation_date`, 확보 시각은 `retrieved_at`을 사용한다.
- 알 수 없는 관측일을 오늘로 채우지 않는다. `NULL`과 `degraded`가 정답이다.
- 값과 lineage는 같은 transaction으로 저장하며, meta 없는 레거시 값 갱신은
  무효화 trigger가 오래된 meta를 제거한다.
- 수집 상태 어휘는 `ok/degraded/failed`만 사용한다. 일부 누락·optional 실패는
  degraded(exit 0), critical 실패는 failed(exit 1)다.
- 실행·단계 원장은 `collection_run/collection_stage`, 비상 로그는
  `logs/collect_runs/*.json`이다. 과거 lineage는 거짓 소급 생성하지 않는다.
- 최근 `degraded` 수집은 원천 누락을 한글 목록으로 표시하고 다음 예약 수집에서
  자동 재평가한다. 한 번의 선택 원천 누락에 같은 수동 수집을 반복 권고하지 않는다.

## Phase 74 거래·포트폴리오 즉시 정합 계약 ⭐

- 사용자가 거래·현금·보유 기준점을 명시적으로 저장·수정·삭제하면 같은 작업 경계에서
  전체 원장을 재생해 권위 포트폴리오를 즉시 재발행한다.
- 직전 complete 가격과 실제 체결가만 사용하며 네트워크를 호출하지 않는다. 단순
  증감이 아니라 전체 재생이므로 재호출에도 같은 거래가 두 번 반영되지 않는다.
- 가격 증거 부족·동시 거래 revision 변경·계산 오류면 원 거래는 보존하고 dirty를
  유지한다. 화면은 거래 저장 성공과 포트폴리오 반영 대기를 분리하며 다음 정기
  수집이 복구한다.

## Phase 75 전 시스템 연결 계약 ⭐

- 거래·위성·현금·배당·보유 기준점·브로커 대사는 공통 mutation sync를 거쳐
  포트폴리오를 재발행하고 정책/M1 파생을 갱신한다.
- 위성 분류와 비용·위험헌법처럼 보유수량을 바꾸지 않는 입력도 정책 전환안을 즉시
  갱신한다. 원본 저장 성공과 파생 갱신 성공은 별도 상태다.
- 파생 실패는 원본 사건을 지우지 않고 `partial`로 표시한다. 회계→정책 오버레이가
  실패하면 `BLOCKED_POLICY_ACCOUNTING`으로 닫고 이전 수량·계획을 재사용하지 않는다.
- `config.py`의 `APP_NAVIGATION`이 기본 메뉴 5개와 화면에서 연결하는 등록 경로 4개를 관리한다.
  구 대시보드·비교 화면은 회귀 감사 경로에서 사용한다.
- 상세 계약은 `docs/PHASE75_SYSTEM_CONNECTION_AUDIT.md`를 따른다.

## Phase 64 입력 분류 거버넌스 ⭐

- 분류·유형·상태·그룹·태그·단계·등급은 도메인 taxonomy의 안정 코드/한글 라벨과
  선택 위젯을 사용한다. 날짜·금액·수량·비율도 전용 위젯으로 받는다.
- 자유문은 메모·비고·일지·질문·원문·검색·티커·외부 문서 ID처럼 실제 자유도가
  필요한 곳에만 허용하며 판단 코드의 권위로 파싱하지 않는다.
- 기존 비표준 값은 보존하고 사용자 선택 때 표준화한다. 추천은 자동 확정이 아니다.
- 예외는 `input-governance: allow-free-text`와 사유를 명시하고
  `tests/test_input_governance.py` 전 앱 정적 감사를 통과해야 한다.

## Phase 68 현재 권한·AI 프롬프트 계약 ⭐

- AI 프롬프트에 전략 비중·밴드·전술 숫자를 복제하지 않는다. 실행 사실은 질문 시점
  `DecisionPacket`, 설명용 공급자 투영은 `DecisionBrief`, 수치 문서는 자동 생성
  `THRESHOLDS.md`가 담당한다.
- AI 상담은 별도 `D:\chronos-advisor`에서 수행한다. 본체 AI 상담·정밀 분석 화면과
  일지 AI 회고 생성은 Phase 106에서 제거했다. 공통 패킷/계산기/MCP와
  `advisor/prompt_policy.py`는 보존한다. 현재 생산 판단은 `adaptive_growth_v2`다. `legacy_v5`는 역사
  replay·회귀 감사용이며 현재 방향이나 주문 근거로 섞지 않는다.
- 모델 자체 주문 산술은 금지한다. 정확한 수량·비용·사후 비중은 plan ID/hash가
  검증된 canonical plan만 설명한다. 패킷 생성 실패와 stale 입력은 정상으로 표시하지
  않는다.
- 생산 판단과 주문 권한을 분리한다. `M1_POLICY_TRANSITION_LIVE`에서는 v2 방향과
  밴드가 현재 권위지만 자동 주문은 OFF다. 정확한 주문은 최신 데이터와 canonical
  plan ID/hash, 자금 출처·결제·비용·세금·사용자 승인을 모두 통과해야 한다.
- 구전략 구현은 역사 재현에 필요한 동안 보존하되 현재 생산, 목적지 또는 fallback으로
  표기·사용하지 않는다. v2 권한 계약이 깨지면 구전략으로 복귀하지 않고 차단한다.

## Phase 66 동적 정책 배선 계약 ⭐

- 밴드·전술·수수료 같은 승인 정책값은 `config.py`에 명시하되 정책명·전환 단계·
  종목 목록·벤치마크·모델 ID를 화면과 계산기에 다시 복제하지 않는다.
- 생산/목적지 자산, 위성 제외 집합, 정책·단계 표시명, 벤치마크 소비자는
  `strategy_registry.py`와 각 도메인 정본에서 파생한다.
- 단순 수치·종목·벤치마크 추가는 변이 테스트로 소비자 연동을 입증한다. QLD·QQQM·
  CASH의 의미 구조나 자산 역할을 바꾸는 일은 자동 일반화하지 않고 새 정책 버전과
  계산 어댑터를 요구한다.
- 상세 감사와 의도적으로 남긴 상수는
  `docs/PHASE66_DYNAMIC_POLICY_WIRING_AUDIT.md`를 따른다.

## Phase 80 CASH 원장과 현재 증권사 현금 조회 ⭐

- 현재 계좌 화면은 메리츠·토스가 보고한 보유·현금과 통화별 조회 합계를 표시한다.
  메리츠 외화 잔고와 토스 주문 가능 금액의 합계는 관측치이며, 결제 예수금·RP는 별도 근거가 필요하다.
- CASH 거래원장은 금융 사건과 회계·성과 재생의 근거다. 거래·배당·입출금·잔액 조정을
  한 번만 기록한다. 조회 잔고의 차이를 금융 사건으로 자동 생성할 수 없다.
- 수동 대사는 거래·현금 기록의 `실제 사용 가능 USD` 편집에서 검토한다. 계좌 안 변동과
  외부 입출금은 감사 행의 다른 유형으로 기록한다.
- 기존 현금을 실제 주문에 쓰려면 canonical `M1_TRANSITION`에서 재원을 명시 선택하고
  최신 가격·보유·비용·세금·plan ID/hash·사용자 승인을 계속 통과해야 한다.
- 상세 계약은 `docs/PHASE80_CASH_LEDGER_SINGLE_AUTHORITY.md`를 따른다.

## Phase 81 런타임 안전·백테스트 격리 ⭐

- 사용 가능 현금 저장은 DB가 반환한 실제 `as_of_date`로 파생 갱신하며, 원본 CASH·
  수동 묶음 커밋과 같은 날짜 스냅샷 재가중을 분리한다. 날짜·revision 불일치나 파생
  실패는 원장을 보존하고 공통 mutation 서비스가 전체 재발행 또는 `partial`로 닫는다.
- 검증되지 않은 `pages/06_backtest.py`는 활성 메뉴에 등록하지 않는다. 딥바이 인라인
  계산은 제거했으며 자본 보존·현금·체결 시점·cycle 상태기계를 순수 엔진으로 입증하기
  전에는 다시 노출하지 않는다.
- 생산 딥바이 40/30/30과 승인된 탄약 cycle/hash, 전략 목표·밴드·자동 주문 OFF는
  그대로다. 상세는 `docs/PHASE81_RUNTIME_SAFETY_AND_BACKTEST_QUARANTINE.md`를 따른다.

## Phase 68 adaptive v2 생산 판단 전환 ⭐

- `adaptive_growth_v2`가 현재 상태·밴드·전술·구조 전환 방향의 유일한 생산 권위다.
  `legacy_v5`는 역사 replay·회귀 감사에만 사용하며 현재 fallback이 아니다.
- 현재 단계는 `M1_POLICY_TRANSITION_LIVE`, 자동 주문은 OFF다. 보유구조 미정렬은
  숨기지 않고 v2 전환 과제로 표시한다.
- 정확한 주문은 최신 DecisionPacket과 canonical plan ID/hash, 선택한 자금 출처,
  결제 증거, 비용·세금, 사용자 승인을 모두 통과해야 한다. FULLY_LIVE 플래그를
  임의로 채우지 않는다.
- 상세 계약은 `docs/PHASE68_ADAPTIVE_PRODUCTION_TRANSITION.md`를 따른다.

## Phase 33·34 연구 증거 계약 ⭐

- Phase 33 DHH는 기존 `corr_63d` 대비 증분 예측력을 입증하지 못해 생산 승격
  기각. 이는 EDV 자산 자체의 실패·매도 판정이 아니다.
- 자산 역할 감사(ARA)는 역할 충실도·함대 증분가치·중복성을 분리하고, 사전
  지정 역할이 아닌 기준으로 평가하지 않는다.
- 연구 상태는 `ROLE_OK/WATCH/ROLE_FAIL/PRELIMINARY/INSUFFICIENT`를 구분한다.
  연구 상태만으로 매도·교체·비중·밴드·격발을 자동 변경하지 않는다.
- 조정가격, inner join, no ffill, 상장 전 proxy 역채움 금지, 시간순 OOS,
  독립 에피소드, 실제 입력 snapshot/SHA가 기본 재현 계약이다.
- 현재 결론: QLD·AVUV·SGOV `ROLE_OK`; KMLM·CTA `NOT_REDUNDANT`이나 위기
  역할 표본 부족; RSSB·RSSY·GDE `PRELIMINARY`. 생산 전략·임계 변경 0.

## 로컬·GitHub·Google Drive 3자 동기화 계약 ⭐

- Git으로 추적되는 로컬 `master`와 실제 GitHub `origin/master`가 코드·문서
  정본이다. Google Drive 인수인계서는 검증된 정본의 배포 미러다.
- 세션 시작과 인계 전 `handover_sync.py --check`로 브랜치, 추적 파일 변경,
  실제 GitHub SHA, Drive 파일 SHA-256을 함께 확인한다.
- 사용자가 push를 승인한 변경은 `master` fast-forward → GitHub push 성공 →
  `handover_sync.py --apply` → `--check` 순서로 종결한다.
- `--apply`는 깨끗한 `master`와 로컬/추적 ref/실제 원격 SHA 3중 일치가
  확인될 때만 Drive 파일을 같은 폴더의 검증된 임시 파일로 원자 교체한다.
- Drive 경로가 없거나 G/H/I 후보가 둘 이상이면 fail-closed. 필요할 때만
  `CHRONOS_HANDOVER_MIRROR`에 정확한 대상 파일 경로를 지정한다.
- Drive 파일을 저장소로 자동 역복사하지 않는다. 충돌 시 Git 이력을 먼저
  통합·검증하고 GitHub가 확정된 뒤 Drive 미러를 갱신한다.

## 표준 업데이트 워크플로우 ⭐

**신규 기능·수정은 항상 Codex worktree 브랜치에서 작업 → 메인 master 로 fast-forward 머지.**

### 단계
1. **작업 브랜치 (worktree) 에서 구현**
   - 커밋 메시지: `feat(v2026.05.X-PhaseY①): 한글 설명`
   - 실제 공동 작업자가 없으면 `Co-Authored-By` 푸터를 만들지 않는다.
   - 검증: py_compile + `pytest -m "not live_api"` (외부 API 무관 룰/스키마) 후 커밋

2. **머지 전 체크**
   - `cd D:\chronos-fleet && git log --oneline -3` (master 포인터 확인)
   - `cd <worktree> && git log --oneline -3` (feature 브랜치 선두 확인)
   - `git merge-base --is-ancestor <master-HEAD> <feature-HEAD>` → fast-forward 가능 확인
   - 메인 저장소 `git status` 에 충돌 가능 변경 없는지 확인

3. **Fast-forward 머지 (master 직행)**
   ```bash
   cd D:\chronos-fleet
   git merge <worktree-branch> --ff-only
   ```
   - ⚠️ 반드시 `--ff-only` 사용 (merge commit 생성 금지)
   - 충돌 시 worktree 에서 rebase 후 재시도

4. **사용자 검증**
   - Streamlit 재시작 + 브라우저 Ctrl+Shift+R
   - 문제 시 변경 범위와 Git 이력을 먼저 확인한 뒤 안전한 역커밋을 만든다.
     사용자 변경이 있는 작업 폴더에 `git reset --hard`를 사용하지 않는다.

5. **승인된 원격 배포·인계**
   - `git push origin master`
   - `venv\Scripts\python.exe -X utf8 handover_sync.py --apply`
   - `venv\Scripts\python.exe -X utf8 handover_sync.py --check`
   - 세 명령이 모두 성공해야 로컬·GitHub·Drive 일체화 완료로 보고한다.

### 하지 말 것
- ❌ master 에서 직접 편집/커밋
- ❌ `--no-ff` 머지 (히스토리 지저분해짐)
- ❌ 원격 push (`git push`) — 사용자가 명시적으로 요청할 때만
- ❌ worktree 삭제 전 머지 확인 누락

### 최근 히스토리 참고
- Phase 107 — 격리 합성 자료의 실제 구독/MCP 복구 3건. 만료·자료 변경 복구 통과,
  본문 유실은 안전한 새 세션 복구지만 유효 세션 재사용은 미달. 사용자 정의 소스 검사의
  DB/WAL 오표기 수정(추가 실응답 미실행), 미사용 상담 폼·과거 TODO 정리.
  Phase 106~107 원격 배포 대기. `docs/PHASE107_RECOVERY_E2E_AND_CLEANUP.md`.
- Phase 106 — 본체 AI 상담·정밀분석 화면/일지 AI 생성 제거, 활성 메뉴 9개.
  세금·계산기·원문/기존 기록·어드바이저 읽기 연결 보존. API 키 부재는 본체 장애가 아님.
  원격 배포는 별도 승인 대기. 상세: `docs/PHASE106_CORE_ADVISOR_SEPARATION.md`.
- Phase 105 — 사용자 실제 4문답의 동일 세션/후속 재사용·월간6절 조회 검증. 합성 예외10개,
  만료 복구 ID 제거/현재 질문 유지 안내 보완. 합성 실응답6사례는 방향 확인만 통과,
  실제 예외 E2E/다중 모델·AI 메뉴 제거는 미완료. `docs/PHASE105_ADVISOR_RECOVERY_QA.md`.
- Phase 104 — 일반 상담 summary, 자료 검사 후 후속 문맥 재전송 생략, 주제별 일지 절 조회.
  원본 패킷/주문 검증 보존. compile338·전체1,868 passed, 수정 경로 실응답1건의 선택 검사16통과.
  실제 다중 턴/다중 모델·원격 반영은 남음. 상세: `docs/PHASE104_ADVISOR_CONTEXT_EFFICIENCY.md`.
- Phase 103 — 딥바이 교전 상한이 전술 제한/위성 차감을 지우던 오류와 사후 상한
  검사 누락 수정. 기본 일지1/1/1 핵심 절 발췌·현재/월간 비교/합성4사례 실응답 검증.
  문맥 비용 추가 최적화는 Phase 104, 후속 대화/다중 모델은 미완료.
  상세: `docs/PHASE103_ADVISOR_CAP_AND_JOURNAL_QA.md`.
- Phase 102 — 기본 일지를 최신 주·월·분기 각 1개로 축소, 방송 오선택/과거 원문
  불필요 읽기 제거. 방법론 변경 세션 차단과 계산 코드 변경 재시작 요구 추가.
  상세: `docs/PHASE102_ADVISOR_CONTEXT_FRESHNESS.md`.
- Phase 101 — 실제자료 종합 상담의 7도구 동일 세션·계산/출처 대조, 합성 예외 12개,
  일반 질문 격리를 검증했다. 시험 설정 차단 2건을 성공과 구분하고 문맥 비용·후속 대화/
  다중 모델 검증을 남겼다. 상세: `docs/PHASE101_NATIVE_ADVISOR_RESPONSE_QA.md`.
- Phase 100 — 별도 어드바이저 모델/추론 고정을 제거하고 클라이언트 선택에 맡긴다.
  MCP는 실제 모델을 추정하지 않으며 본체 API 경로는 보존한다. 실제 답변 검증은 전송
  동의/증거 확인과 분리. 상세: `docs/PHASE100_CLIENT_MANAGED_ADVISOR_MODEL.md`.
- Phase 99 — 전략 화면에서 AI 없는 M1·딥바이 구조화 계산. 공통 입력/DB-only 로더/
  계산 엔진/패킷/차단기 재사용, 명시 클릭만 계산하며 원장 쓰기 없음. 명시 낙폭 -0.5%를
  -50%로 오해하던 단위 오류 수정. 상세: `docs/PHASE99_STRATEGY_CALCULATOR_UI.md`.
- Phase 98 — 외부 원문 저장/보관함을 일지 화면으로 이전. AI 없이 원문만 저장하고
  2,000/500자 무음 절단을 명시 크기 한도·전체 저장/조회로 교체했다. 과거 자료 보존,
  제공자/분석 진위 인증 아님. 상세: `docs/PHASE98_EXTERNAL_SOURCE_ARCHIVE_UI.md`.
- Phase 97 — Phase 96까지 사용자 승인 GitHub/Drive·외부 어드바이저 설치 배포 완료.
  비AI 이전 1차로 세금 자료 확인을 거래 화면에 옮겼다. API 키 불필요, 명시 클릭만
  기존 엔진 조회, 미확정 원가/실패 표시 보존. 상세: `docs/PHASE97_DEPLOYMENT_AND_TAX_UI.md`.
- Phase 96 — 운영 판단 생성 전후에 투자환경 원본·거래 revision을 결속하고 후속 도구와
  계산에서 변경을 차단한다. 불완전 새 묶음·개별 메모·중복 입력도 검사한다. DB 전체
  단일 시점/모든 계산 입력 인증과 구분한다. 상세: `docs/PHASE96_ADVISOR_PROFILE_SOURCE_BINDING.md`.
- Phase 95 — 명시 가격 조회 버튼에서 로컬 조정가격을 원자 보관하고 기존 읽기 도구로
  투자자산 원장 재생을 제공한다. 실제 확보 시각·파일 SHA 보존, 자동 다운로드/DB 쓰기 없음.
  보유 기준점 영향은 차단하며 성공도 PARTIAL_REFERENCE로 계좌 수익률과 구분한다.
  상세: `docs/PHASE95_ADVISOR_ADJUSTED_PRICE_SNAPSHOT.md`.
- Phase 94 — 기존 세금/성과 엔진의 읽기 전용 보고서와 과거 시장 판단/행동 메모 연결.
  확정 세액·실제 계좌 TWR 아님, 원가 미확정/스냅샷 계산 한계 보존. 장기 조정가격은
  본체의 별도 사용자 승인 다운로드에 의존하므로 자동 조회하지 않는다.
  상세: `docs/PHASE94_ADVISOR_ACCOUNTING_AND_HISTORY.md`.
- Phase 93 — 저장 외부 원문/과거 AI 요약 조회, 저장 완전성 미확인 표시. 개인 Drive
  리뷰는 기존 조회를 재사용하며 전 기간 방송 분리·루트 분기/Q분기명 누락 보완.
  보관함 0건과 실제 일/주/월/분기 원문 연결 확인, 외부 설치/원격 배포는 미실행.
  상세: `docs/PHASE93_ADVISOR_EXTERNAL_AND_REVIEWS.md`.
- Phase 92 — 기존 14개 도구에 방법론 4문서의 절 단위 목록/원문 조회를 연결.
  파일/묶음 SHA·세션 고정, 임의 경로/쓰기 금지. 패킷 시점 동일성은 미인증이며
  현재 실행 권위를 대체하지 않는다. 외부 설치·원격 배포·AI 메뉴 제거는 아직 미실행.
  상세: `docs/PHASE92_ADVISOR_METHODOLOGY_RECORDS.md`.
- Phase 91 — 새 기업 분석의 최종 파일 bytes 연결 검증 도구·ChatGPT 프로젝트 보조
  지침과 읽기 자동 검증 추가. 구 WMT/CRWD 원본 보존, WMT 정확한 불일치 원인은 미확인.
  기업 분석 프로젝트 설정은 사용자 적용 확인, GOOGL 새 파일 연결 검증 완료.
  어드바이저 설치·원격 배포는 미완료. 전체 의미 QA/주문 권한이 아니다.
  상세: `docs/PHASE91_RESEARCH_EXPORT_INTEGRITY.md`.
- Phase 90 — 분리 2차. 저장 투자환경·거래·사령관 메모·기간 회고를 읽기 전용으로
  연결해 MCP 14개. DB revision·행 SHA·부분 조회, 기업의 명시 참조·기초 hash·예측 ID
  검사 추가. WMT 기초 hash 미검증과 CRWD hash 미제공을 보존하며 전체 분리/AI 메뉴
  제거·외부 배포는 미완료. 상세: `docs/PHASE90_ADVISOR_HISTORY_AND_LINEAGE.md`.
- Phase 89 — 본체·어드바이저 분리 1차. 지정 Drive 미러의 연구 목록/원문 읽기 도구를
  추가해 MCP 13개, SHA·세션·번호 고정·시장/방송 구분·구 배치/DOCX 호환을 구현.
  기업 의존성/DB 상세 조회/비AI UI 이전/실응답 QA는 남아 있으며 본체 메뉴 11개 유지.
  외부 설치본·GitHub·Drive 배포 미실행. 상세: `docs/PHASE89_ADVISOR_SEPARATION_FOUNDATION.md`.
- Phase 88 — 주문 방법론 누락·운영 경고 소실·허구 근거 경로 통과 수정. 설명/불확실성의
  명시 상태 모순만 제한 검사하며 전체 의미 검증으로 표시하지 않음. 보유 수량·기록 평단·
  저장 분류 연결, 지표 관측일/저장일 분리, 일지 절단·거래 건수·문서 SHA 정합.
  운영 DB·원장·전략·자동 주문 불변, 실호출/원격 반영은 별도 승인 (2026-09-10).
  상세: `docs/PHASE88_ADVISOR_EVIDENCE_INTEGRITY.md`.
- Phase 87 — 9월 10일 새 수집의 정상 출처와 역사 degraded 보존 확인. 승인 WMT 태그를
  백업 후 저장하고 정책 갱신 완료, 보유·현금·취득원가 불변. 입력 원가 대사 완료,
  CRWD 원화 기준점·TMF 역사 원가 확인은 사용자에게 인계. 범위 고지 후 승인된 실제
  AI 재검증은 응답 2·차단 1, 근거 경로 오류 1개로 전체 합격 보류. 과거 Excel 이관
  출처와 관측일 검증을 분리 기록. GitHub·Drive 배포는 사용자 승인 (2026-09-10)
- Phase 86 — 새 수집의 이익수익률 값·날짜 결속, RSP/SPY 합성 행 출처 가로채기와
  반복 수집의 3개월 기준월 이동을 교정. 불완전 파생 날짜는 NULL/degraded 보존,
  과거 출처·운영 DB·전략 수치·자동 주문 불변. 정리 후보는 조사만 수행 (2026-09-10)
- Phase 85 — 실응답 3건(응답 2·차단 1) 이후 평단 부정문 오탐·불확실성 필드
  검사를 수정하고 QQQ 상위 신선도를 완료 XNYS 세션으로 통일. 로컬 차단 사유를
  응답 앞에 표시하며 운영 값·전략 수치·자동 주문은 변경하지 않음 (2026-09-09)
- Phase 84 — 거품 실제 입력·원천 날짜·수집 이력 해시 추적, ASK M1/딥바이 질문별
  확인 폼, 구독 점검기 v3 정합, 도달 불가 거래 탭 526줄 정리. 운영 요약의
  외부 전송은 후속 승인으로 3건 점검했고 실응답 결과·오탐 수정은 Phase 85 참고.
  DB·전략·주문 권한 불변 (2026-09-09)
- Phase 83 — 현금 무효화·기준점 revision·자연어 부정·ASK 현금 전달·위성 폼
  동기화·AI 키 마스킹·중복 수집 상태 보존을 수정. 원가 없는 TLH와 관측일 없는
  BUBBLE_Z 정상 승격은 보류. 운영 DB·schema·전략·자동 주문 권한 불변 (2026-09-08)
- Phase 81 — 현금 저장 뒤 삭제된 날짜 변수를 참조해 커밋 후 화면만 실패하던 경로를
  공통 저장·동기화 서비스와 실제 버튼 회귀로 수정. 자본 이중계상·시가평가 누락·
  현금 제거가 확인된 백테스트 UI를 활성 메뉴에서 격리 (2026-09-02)
- Phase 80 — 8월 24일 이관 참조 브로커 USD $224.34가 현재값처럼 보이던 혼선을
  제거하고, 거래·매도·배당이 반영된 CASH 원장 USD를 실제 사용 가능 현금과
  포트폴리오 현금의 단일 권위로 통합. 활성 입력을 한 금액·한 경로로 단순화하고
  수집·실시간·정책·Advisor가 공통 현금 회계를 사용 (2026-09-01)
- Phase 79 — 독립 투자 운용 헌장을 현재 v2 정책 투영·Hard Cap·사건 기반 현금 대사·
  MAIN1 계약과 재대조. 정적 위험노출 목표의 legacy 누출을 제거해 v2 Green 현금 10%·
  나스닥 정책 프록시 69%로 통합하고, adaptive 정책 행이 있을 때 수집을 중단시키던
  지역 import shadow도 제거. 전략 수치·DB schema·자동주문 권한 불변 (2026-08-28)
- Phase 78 — Green 단일 확인 관찰, 고정 딥바이 탄약 cycle/hash, v1·구전술 보관 권한,
  위성 포함 나스닥 정책 프록시와 FULLY_LIVE 수치 수용 관문을 구현. 후속 운영 연결에서
  v5 목표·위성 0%·저VIX MAIN1 누출 제거 (2026-08-28)
- Phase 76 — 인수인계 본문을 현재 코드·6/6 공용 DB·Phase 31~75 정본과 재대조.
  새 창 재개 카드, 최신 v2 포트폴리오·현금 증거·MCP 11개·Phase 75 연결 계약을
  본문에 흡수하고 오래된 스냅샷·검증선·AI 권한 문장을 제거 (2026-08-25)
- Phase 75 — 활성 12개 화면의 입력→DB→포트폴리오→정책/M1→ASK 연결을 전수 감사.
  공통 mutation sync, 원본/파생 성공 분리, `BLOCKED_POLICY_ACCOUNTING`, 보조 문맥
  누락 표시와 `APP_NAVIGATION` 단일 정본을 확립. 전략·밴드·DB schema·자동주문 권한
  불변 (2026-08-25)
- Phase 74 — 거래·현금·기준점 변경 뒤 직전 complete 가격과 실제 체결가로 전체
  원장을 즉시 재생해 권위 포트폴리오를 발행. 중복 반영·동시 revision·가격 증거
  부족을 fail-closed하고 수집 저하를 한글 원천·영향으로 표시 (2026-08-25)
- Phase 73 — 네이티브 첫 문맥이 150K 도구 전송 예산에 가까우면 설명 원문만
  `TRANSPORT_COMPACT`로 축약하고, 극단적 크기도 `SESSION_BOOTSTRAP`으로 고정 세션을
  먼저 반환해 같은 session의 canonical 계산을 계속. 출력 초과를 DB 장애와 분리하고
  plan 전문 중복 제거. 전략·밴드·DB·자동주문 권한 불변 (2026-08-25)
- Phase 72 — 성공한 canonical 수량 계획에도 XNYS 판단시각·관측일·경과/허용
  세션을 봉인. M1 고정 CTA 재원을 즉시 Hard Cap 정책 우선 재원으로 동적 정렬하고
  명시 재원 대안을 같은 plan/hash에서 비교. 전략 목표·밴드·DB·자동주문 권한 불변
  (2026-08-25)
- Phase 67 — 매주 반복하던 현금 확인을 운용 절차에서 제거하고 CASH 사건 원장과
  주문용 결제현금 증명을 분리. 이관 참조값의 실행 증명 승격을 차단하고 M0 구조 갭
  초안과 canonical M1 재원·수량 계산을 구분 (2026-08-24)
- Phase 66 — 정책명·전환 단계·생산/목적지 자산·벤치마크·상태 목록의 소비자별
  복제를 제거하고 중앙 정책 레지스트리와 변이 테스트로 연결. 향후 정책값 변경 때
  화면·ASK·계산기·연구 화면이 함께 바뀌도록 경계 강화. 전략·주문·DB 권한 불변
  (2026-08-24)
- Phase 65 — AI 3개 화면의 구버전 고정 프롬프트를 현재 공통 권한 계약으로 통합하고
  AI 정밀 분석에 DecisionBrief·로컬 딥바이 계산을 연결. 인수인계 SHA·v2 목표·완료
  상태와 생산 브리지 표기를 현재 정본에 맞춤. 전략·주문·DB 권한 불변 (2026-08-24)
- Phase 64 — 전 앱 자유문 입력 감사, 외부 평가 기준일·거래 수정일을 날짜 위젯으로
  표준화하고 분류·유형·상태·그룹·태그 재유입을 막는 정적 검사·개발 계약 확립.
  전략·주문·schema 변경 0 (2026-08-24)
- Phase 62 — 위성 별도 5%·상태별 6/4/2/2 총량 상한을 폐기하고 개별 2%·동일
  집중그룹 4%만 유지. QQQM+모든 위성은 상태별 통합 성장 버킷을 완전히 공유하며,
  기업 평가는 별도 시스템, 크로노스는 한도·거래·성과를 담당 (2026-08-23)
- Phase 60 — 영구 코어를 7개 역할 슬롯으로 정의하고 정상·긴급 ETF 교체의 검토
  계기, 후보 하드 게이트, 역할별 검사, 100점 비교, 그림자·승인·단계 전환 계약을
  확정. 자동 교체·주문과 현행 티커·목표·밴드·권한 변경 없음 (2026-08-22)
- Phase 59 — M1 질문을 전용 `M1_TRANSITION` 계산기로 강제하고 전체 Hard Cap
  우선순위와 당시 CTA 선택 브리지를 분리. 실제 plan.kind, 결제현금 실사용·사후현금,
  QQQM+위성 사후 통합 비중, 영구 코어 목적지 정렬, 관련 후속 질문 동결 세션,
  일지·거래 주입 건강 상태를 추가. 전략·밴드·주문·DB 권한 불변 (2026-08-15)
- Phase 58 — 실제 화면 기반 운용 UI 정합 정비: 내부 코드 잘림과 영문 전환표를
  사용자 의미로 번역, 구조 막대 색·소형 블록 겹침·동적 전술 개수·거시/원시표
  중복을 수정하고 CTA·CASH의 존재하지 않는 Hard 경계 표시를 제거. 전략·밴드·
  주문·DB 권한 불변. 후속 화면에서 새 전략 전환 검토를 기본 상단으로 옮기고
  기존 v5 지시는 접힌 감사 참고로 보존했으며 종목별 밴드를 독립 카드로 구분
  (2026-08-15)
- Phase 56 — 동일 동결 입력에서 짝매매 목적지 두 개를 하나의 canonical comparison
  plan으로 계산, 대안별 수량·비용·정렬과 로컬 차이 제공, 부분 stale fail-closed,
  주문형 `verification_summary` 전문 표시 계약. MCP 11개·전략·DB·권한 불변
  (2026-08-14)
- Phase 55 — 미사용 SGOV가 월 적립을 stale로 막던 오류 제거, 실제 배정 종목 기준
  신선도와 정확한 `stale_inputs` 보존, 저장 비용의 adaptive/M1/딥바이 적용, 딥바이
  자연어 가정·운용 전제의 plan 결속. 전략·밴드·주문·DB 권한 불변 (2026-08-14)
- Phase 54 — `크로노스 어드바이저` 전용 프로젝트 MCP 11개 정합, 프로젝트 한정
  접두어 없는 기본 작동, 동결 판단 세션과 canonical plan hash 검증, M1 결제현금
  선택 재원, FIFO/수량 증거 분리, 일지 1-1-1·축약 공개·사령관 메모 명시 선택 포함.
  전략·주문·DB 권한 불변 (2026-08-14)
- Phase 53 — 판정·수집·시장·포트폴리오·종목가격·현금·정책 기준일 분리,
  XNYS 거래일 `STALE_EXECUTION_INPUTS`, 0주 목적지 가격 보완. ASK/MCP 11개 도구가
  짝매도·신규자금 M1·딥바이를 공통 계산하고 plan ID·연속 매매 세션·불완전
  FIFO/평단 발언 제한 적용. 실제 주문·adaptive 권한·DB 쓰기 불변 (2026-08-11)
- Phase 52 — 자동 수집을 정확한 `venv`와 stdlib 런처로 고정하고 import 이전 실패도
  별도 런타임 원장에 기록. 최근 실패·정체가 DB 과거 성공에 가려지지 않음. ASK는
  주문형 로컬 완결을 기본으로 하고 Codex 단일 호출·30분 회로 차단·정성 설명 v3를
  적용해 동일 TIMEOUT 자동 반복과 수치 재서술을 금지 (2026-08-11)
- Phase 51 — ASK 주문형 로컬 판정을 완결 답변으로 고정하고 Codex를 선택적 보충
  설명으로 격리. Phase 52에서 자동 재시도는 폐기하고 단일 호출·회로 차단으로 대체.
  모델·전략·주문·DB 변경 없음 (2026-08-11)
- Phase 50 — ASK `PAIRED_REBALANCE` 다중 매매 해석, 목표비중 정수 매도·매도금
  정수 매수·수수료·FIFO 세금·사후비중·생산/목적지 정렬 계산. 당시 자동 복구는
  Phase 52에서 제거. 자동 주문·API fallback·adaptive 권한 변경 없음 (2026-08-11)
- Phase 57 — `adaptive_growth_v2` 목적지 재설계: 영구 코어 50%, Green QLD 29%,
  QQQM+위성 통합 성장 버킷 11%, 현금 10%, 상태별 50% 가변부, 위성 개별·테마 상한,
  CTA Hard Floor 0%, 딥바이 40·30·30과 교전 상한을 그림자 엔진·UI·ASK에 동기화.
  생산 `legacy_v5`와 주문 권한은 변경하지 않음 (2026-08-15)
- Phase 49 — `adaptive_growth_v1` 결정론적 그림자 실행 엔진: 상태·4분면 밴드,
  신규자금, Hard Cap 지속성·매도금, 위성 2/5%, QQQM→QLD MDD 사다리, 모멘텀
  증거 관문, ASK 질문별 목적지 모의판정과 위험헌법 의미 모드. 실제 주문은
  `legacy_v5`, adaptive live 잠금·legacy silent fallback 차단 유지 (2026-08-11)
- Phase 47-D4 — 네이티브 MCP 첫 호출용 전체 DecisionPacket+ContextEnvelope 번들,
  ASK 의미 범위 8종·packet ID 결속·90K/150K 문맥 예산, 네이티브 세션/ASK ephemeral
  대화 전송 차이 명시. 당시 읽기 전용 도구 8개(Phase 53에서 11개), 전략·주문·DB 불변 (2026-08-11)
- Phase 47-D3 — 유료 API의 원시 검색 출처·검색어·실제 모델을 DecisionPacket과 결속한
  ExternalResearchPacket v1, 내부 판단/외부 근거 분리 UI, `RESEARCH_ONLY` 권한과
  출처 없음·공급자 실패·위험 URL·변조·이전 턴 승격 방어. Codex 웹 금지와 전략·주문·
  DB 불변 유지 (2026-08-11)
- Phase 47-D2 — ContextEnvelope v2로 ephemeral 후속 질문마다 선택 컨텍스트 전문과
  최근 대화를 재전송하고 packet hash 결속. Codex 월정액은 `gpt-5.6-sol` 명시 고정,
  일반 `high`/당시 주문·전략 `max`, 안정 오류 코드·복구 UX 추가. Phase 51에서
  로컬 계산 주문만 `high`로 분리. 전략·주문·DB 변경 없음
  (2026-08-11)
- Phase 47-A/B — API provider·공통 응답 가드를 ASK UI에서 분리하고 생산/목적지/
  전환/17개 전술/현금/실행 게이트 DecisionPacket v1을 그림자로 병행 생성.
  기존 프롬프트에는 미전송, 월정액/MCP 미연결, 전략·주문·schema 변경 없음
  (2026-08-10)
- Phase 46 — 브로커 잔고 저장 한 번으로 CASH 원장 delta 자동 조정, 외부 입출금과
  성과형 잔고 보정 분리, 포트폴리오 비중·그림자 정책 즉시 갱신, 감사 행 잠금
  (2026-08-09)
- Phase 45 — 일일 가격 스냅샷과 현금 사건을 분리한 5영업일 대사 이월,
  거래·현금 기록에 잔고/직접 대사 통합, CASH_EQUIV 금액 표시, 기업행동 기준점과
  세금 상세 계산 단일화, Python 3.14.3 실행환경 복구 (2026-08-09)
- Phase 44 — `legacy_v5` 실제 지시와 `adaptive_growth_v1` 장기 목적지를 분리,
  현행 행동의 전환 정렬/비정렬 표시, 영구/가변 구조 시각화, 17개 전술 SSOT,
  성과 기간·표본 게이트·그림자 관찰, ASK 두 시간축 답변. 전략·주문·schema 변경 0
  (2026-08-02)
- Phase 43 — 2024년 거래원장 복구 표시, 장기 TWR와 최근 스냅샷 성과 분리,
  전체·코어·위성 범위와 SPY/QQQ/NTSX/RPAR 비교, 4분면·VIX 근거 공개,
  자산별 동적 밴드·CASH 목표추적·ASK 권위 가시화. 전략·주문·schema 변경 0
  (2026-08-01)
- Phase 42 — 현금 대사 완료 상태 UX, 성과 기간 가용성, SAHM 월간 cadence,
  Claude Opus 5, 밴드 소수 표기를 실사용 정합화. 전략·주문·schema 변경 0
  (2026-08-01)
- Phase 38 — 잘못된 이전 방법론 반영을 역커밋하고 올바른 2,648줄 원천으로
  `adaptive_growth_v1` M0 그림자 정책·CASH_EQUIV·migration 4 원장 구축.
  생산은 `legacy_v5`, 주문·비중 변경 0 (2026-08-01)
- Phase 34 — 전 코어 역할 감사: AVUV 포함 Stage C 완료, 젊은 스태킹 ETF는
  PRELIMINARY 고정, 자산 변경 없이 연구 증거 계약 확립 (2026-07-29)
- Phase 33 — EDV DHH 증분 신호 OOS 반증, 생산 승격 기각 (2026-07-28)
- Phase 32 — 관측일/수집일 lineage + 수집 실행·단계 3상태 원장 +
  meta 없는 값 갱신 자동 무효화 (2026-07-27)
- Phase 31-G — health 신호대잡음 정비: 원천 파생값 중복 경고 제거 +
  공식 발표주기 기반 FRED cadence + 임계표 내용 정합 검사 (2026-07-27)
- Phase 31 — 공용 DB fail-closed + 명시 migration + 지정 기록자/수집 lease +
  UI 단순 로드 무쓰기 + 위험 스크립트 격리 + Windows 3.13 안전 smoke (2026-07-26)
- `653ec89` 영속 스케줄러 이전 — 대시보드 읽기 전용 + holdings 자동 저장 (8종 UI의존 해소) (2026-06-13)
- `77cb4ed` 신선도 4층 배선 적대적 검증 (통합 테스트 11종 — 명목 아님 입증)
- `e87930c` 데이터 신선도 4층 완성 — value-cadence + manual + flatline 점검 + _frozen_days 정정 (2026-06-13)
- `f6602d7` TED 스프레드 발표 중단 적발·제거 (20-④ 전 시리즈 자동 점검 성과)
- `ef0d63a` Phase 20-⓪ — 경계 불안정 시 골든(본대 가속) 차단 확정 + 버그 헌팅 3건 (TLT 1M/MA5 주말)
- `0ff963f` Phase 20-③④ — 동적 노출(실현β/역할이탈) + FRED 신선도 전 시리즈 (2026-06-13)
- `65a4e93` Phase 20-②⑤ — 스마트 적립 관찰 로그(smart_split_log) + 분기 룰 분류 가이드
- `92bafde` Phase 20-① — Scenario Replay E2E 7종 (tests/test_scenario_replay.py — 핀 고정)
- `d1d71c4` USSLIND 발표 중단 적발(관측 2020-02) → 성장축 INDPRO_YOY 교체 (2026-06-13)
- `3572099` gear_state 사이클 경계 (GEAR_CYCLE_GRACE_DAYS=30 — 과거 이력 부활 방지)
- `ec84406` 거품 Z 룰 기준 정식(매월 1일) 정합 + `90d86a3` IWM MDD 폴백 (Crisis Type 1 복원)
- `beed173` Phase 19-⑤ — 정보성 4건 (3년 MDD/Crisis 경계 불안정/§5 환율/룰 발동 통계) (2026-06-12)
- `72ae609` Phase 19-④ — 스마트 적립 미리보기 (변동성 역가중+상관 페널티, 정보성 — 70/30 무변경)
- `b94f27b` Phase 19-③ — 매매 지시서 세금·환율 컨텍스트 (FIFO 양도차익 + §5 구간)
- `ebb5ad1` Phase 19-② — 실질 위험노출 카드 (EXPOSURE_FACTORS — 실질β/총노출/듀레이션/탄약)
- `7dd5ff4` Phase 19-① — 데이터 신뢰도 게이트 (ok/degraded/hold_new_buys/blocked — 수동 확인 강제)
- `f610290` Phase 18-④c — ICSA 회복 신호 정보성 표시 (백테 전, score 미연결) (2026-06-12)
- `018a9ec` Phase 18-④b — backtest_icsa_recovery.py (MA 비상승 가드 포함)
- `852c60d` Phase 18-④a — Layer 0 주간 윈도잉 수정 (_get_weekly_history, 백테 의도 복원)
- `9b2f065` Phase 18-③ — 경기 사이클 국면 라벨러 cycle_phase.py (NH 프레임) (2026-06-12)
- `1c84b33` Phase 18-② — 방향성 derived 5종 + FRED 관측 이력 backfill
- `86a8a95` Phase 18-① — 동행지표 3종 수집 (INDPRO/RSAFS/TCU)
- `fca605f` Phase 18-⓪ — FRED 관측 신선도 점검 + USSLIND 라벨 수정
- `2e1662c` 연속일 카운트 영업일 정합 + §4-3 60일 파킹 상태 추적 (2026-06-12)
- `5f36d9b` Phase 14-⑧ — 死코드 제거 (broadcast/settlement/journal CRUD) (2026-05-30)
- `0688052` Phase 14-⑦ — DB busy_timeout=30000 + 조회 인덱스 3종
- `d73c214` Phase 14-⑥ — AI 모델 단일 레지스트리 ai_models.py (+ Gemini 잘림/Opus 4.8)
- `cf28056` Phase 14-⑤ — run_regime(save=False) 읽기/쓰기 분리
- `3ff1974` Phase 14-B — 룰 회귀+스키마 테스트 (pytest -m "not live_api")
- `8da83fc` Phase 14-A — backup_db/health_check/mdd_52w 마이그/bat 환경독립
- `935cde9` Phase 13-⑧ — AI 컨텍스트 + SYSTEM_PROMPT v2026.05.27 (2026-05-27)
- `06ddbb6` Phase 13-⑦ — Streamlit Crisis Type + §4-2/§4-3 + 골든 + 70/30
- `a4b0b07` Phase 13-② — Crisis Type Classifier + scenario_log DB
- `9c5404f` Phase 13-① — IWM/AGG + QQQ/SPY 30d derived + 임계 6종
- `b0fd934` Phase 12-⑧ — pages/09_ask.py 신규 💬 AI 참모 (2026-05-22)
- `1a2fa7f` Phase 11 — 투자일지/리뷰결산 신규 페이지 (2026-05-08)

## 커밋 메시지

변경 목적과 범위를 짧고 사실적으로 적는다. 예:

```text
docs(v2026.08.02): 인수인계 연속성 색인과 복구 봉인 추가
```

실제로 작업하지 않은 사람·모델을 `Co-Authored-By`로 만들지 않는다. Phase 번호는
공식 설계 계열에 속할 때만 사용하고, 번호가 충돌하면 주제명을 함께 적는다.

## 현재 모듈 책임

- `config.py` — 현행·목적지 정책 버전, 비중·밴드, 임계·운영 상수
- `analyzers/policy_adapter.py` / `analyzers/strategy_transition.py` —
  `adaptive_growth_v2` 읽기 모델과 M0→M1→M2 전환 제어
- `analyzers/regime.py` — 생산 레짐 판정과 행동 생성
- `analyzers/operations_console.py` — 현재 생산과 장기 목적지를 합성한 운용 읽기 모델
- `analyzers/tactic_registry.py` — 17개 전술 설명 단일 정본
- `analyzers/portfolio_state.py`와 포지션 원장·세금 모듈 — 보유·현금·성과 입력,
  명시적 거래 뒤 네트워크 없는 즉시 권위 재발행
- `analyzers/performance.py` / `analyzers/snapshot_engine.py` — 장기 원장·최근 스냅샷 성과
- `analyzers/ai_context.py` / `advisor/` / `chronos_mcp/` — 공통 컨텍스트·계산·읽기 전용 상담
- `ai_models.py` / `advisor/providers/` — 기존 공급자 진단·회귀 호환, 활성 본체 AI 화면 아님
- `database.py` / `schema_migrations.py` / `migrate_db.py` — 공용 DB 권위와 명시 migration
- `collect_all.py` / `collectors/` / `collect_lease.py` — 수집·lineage·단일 기록자
- `health_check.py` / `backup_db.py` / `handover_sync.py` — 점검·복구·3자 동기화

정확한 변경 영향표는 `chronos_handover_v2026.08.02.md` §10.6을 따른다.
전략·전술·ASK 의미를 바꾸는 작업은
`docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`와 AI용
`docs/METHODOLOGY_DIGEST.md`의 정합도 함께 확인한다.

## 자산·정책 변경 계약

위성 매매는 거래원장에 기록하면 가격·성과 계열이 자동 인식할 수 있다. 그러나
코어 또는 상태 가변부의 정식 편입·교체는 한 줄짜리 티커 등록이 아니다. 반드시
다음을 함께 검토한다.

1. `adaptive_growth_v2` 현재 생산 정책을 바꾸는지, 보관된 `legacy_v5` 역사 비교만
   바꾸는지
2. 정책 버전, 목표·soft/hard 밴드, 합계와 상하한
3. 역할 분류(영구/가변/위성/구체제)와 전환 단계
4. 전략·포트폴리오 UI, ASK, 집행 가능성, 정책 스냅샷 소비처
5. replay·회귀 검사와 사용자 승인

현재 정책은 `M1_POLICY_TRANSITION_LIVE / adaptive_transition_live / orders OFF`다.
v2가 현재 판단 권한을 가지지만 코드 등록만으로 자동 주문 권한을 주지 않는다.

## DB 계약과 역사

메리츠 API 결제 연결의 새 개발 계약은 `docs/BROKER_SETTLEMENT_IMPORT_20261111.md`다.
별도 명세 대신 API 실제 결제·예수금 이동을 사용하라는 사용자 원칙을 지킨다.
선택 v16의 첫 실제 기장은 완료했다. 전체 동기화의 후속 계약은 `docs/BROKER_FULL_SYNC_20261111.md`다.

활성 테이블·migration 정본은 현재 인수인계서 §10과 `schema_migrations.py`다.
이번 세션 부팅 때 운영 DB는 v14였다. 메리츠 선택 v16의 실제 적용·현재 버전은 위 실행 결과와
읽기 전용 schema 조회로 확인한다. 이번 미래 자동 기장 준비의 선택 v15는 명시 적용 결과를 확인한다.
Phase125~127 당시 공용 DB는 migration v11이었고 기존 1~10과 새 이력 6테이블을
보존했다. 새 세대 발행은 별도 검증·승인 대상이다.
`trade_journal`, `broadcast_log`, `review_settlement`, `prediction_verdict`는 제거된
레거시이며 자동 생성하지 않는다. 앱 로드에서 DB write·DDL·수집·백필·네트워크를
발생시키지 않는다.

완료·기각·철회 이력은 `docs/HISTORY_INDEX.md`에서 찾는다. Phase 1~13의 정확한
구 문서가 필요하면 `docs/archive/HANDOVER_LEGACY_MANIFEST_v2026.07.19.md`의 Git
복구 경로를 사용한다. 구 문서의 TODO·비중·페이지·명령은 현행 권위가 아니다.

## 페이지 구조 (사이드바 순서)

1. 오늘
2. 보유·거래
3. 전략·연구
4. 성과
5. 관리

거래·현금 기록, 입력·대사 센터, 투자 일지·리뷰, 시장·전략 이력은 관련 화면의
링크로 연결한다. 기존 등록 경로를 유지한다.

페이지 추가·이름 변경 시 `app.py`, 인수인계서 §11, 이 목록과 페이지 smoke test를
함께 갱신한다.
