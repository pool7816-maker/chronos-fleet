# 2026-10-28 개발·운영 인수인계

2026-10-28 확인 당시의 운영 기록이다. 최신 개발 시작문과 진행 순서는
[새 채팅 시작문](START_NEW_CHAT.md)과 [현재 남은 작업](TODO_NEXT.md)을 따른다.
아래의 작업폴더·시각·완료 상태는 당시 증거이며 새 채팅에서 실제 현재 상태를 확인한다.
이번 변경은 인수인계 문서 정비다. 아래 후속 개발·구 코드 삭제·새 운영 변경은 실행하지 않았다.

## 1. 정본·경로·역할

| 대상 | 경로·계약 |
|---|---|
| 본체·공통 엔진·문서 | D:\chronos-fleet의 로컬 master |
| 현재 개발 worktree | C:\Users\Administrator\.codex\worktrees\platform-release-readiness\chronos-fleet; 문서 브랜치 codex/handover-20261028 |
| 어드바이저 | 기존 D:\chronos-advisor. 선별 자료 읽기·상담, 쓰기/수집/이관/주문 없음 |
| 운영 DB | D:\chronos-data\db\chronos.db, v14. chronos.local.json과 대조 |
| 구 DB | G:\내 드라이브\chronos-fleet-db\chronos.db는 보존/retired. 재접속·역복사 금지 |
| 새 연구 자료의 계속 저장 위치 | G:\내 드라이브\시장 상황 분석. 미연결을 낡은 SSD 사본으로 자동 대체하지 않음 |
| 정기 DB 백업 | D:\chronos-data\backups. 전용 Drive 직접 전송·ACK, KEEP_ALL |
| 복구 USB | H:\Chronos-Recovery-Key-20261025. 비밀키 원문 출력·PC/Git/클라우드 복사 금지 |

PC와 삼성 Android는 같은 개인 HTTPS /app/으로 브리핑·거래/현금/판단 기록·운영 상태를 사용한다.
실제 origin/owner는 Git 제외 chronos.server.local.json에서 확인한다. 폰은 Tailscale Connected가 필요하다.
기존 Streamlit은 원장·세금·조회/다운로드 보조이며 API_ONLY에서 직접 금융 쓰기를 다시 열지 않는다.

정식 명칭은 **크로노스 적응형 성장 전략**(Chronos Adaptive Growth)이다.
정책 adaptive_growth_v2 / M1_POLICY_TRANSITION_LIVE / adaptive_transition_live, 자동 주문 OFF를 유지한다.
새 generation 발행·자동 shadow·생산 전환과 전략 수치·신선도/acceptance UNSET은 변경하지 않았다.

## 2. 완료한 작업 — 새 결함 없이 반복하지 않기

- SSD/v14 이전·선택 이관 12~14와 기존 자료/구조·이관 1~11 보존은 완료했다.
  새 5테이블 0행은 초기 전환 당시 기록이며 현재 행 수로 재사용하지 않는다.
- host schema 3 / PRODUCTION / PRIMARY / API_ONLY, server schema 2 / writes_enabled=true다.
  최근 300초 cloud snapshot ACK가 없으면 새 금융 저장을 차단한다. 금융 사실과 계산 반영은 구분한다.
- SERVER/BACKUP/COLLECTOR/MONITOR/Notifications 5개 운영 작업은 LOCAL SERVICE다.
  백업 2분, 감시·알림 1분, 수집 09:00/15:00 KST, 서버 무인 기동이다.
  구 ChronosFleet_Collect/ChronosFleet_ServerPilot은 Disabled다.
- 실제 백업 중단/300초 만료의 새 기록 gate 503·새 ACK 후 복구와, 격리 사본의 응답 유실·중복 방지·
  재접속/파생 재개 검증은 완료했다. 운영 원장에 가짜 거래·현금·판단을 넣지 않았다.
- 기존 전용 Telegram의 인증·개인 수신자·실기기 연결은 완료했다. 같은 봇 생성/토큰 입력·수신 시험을 반복하지 않는다.
- CRWD 분할 기준 원가·TMF 과거 매입 누락과 기존 상담 종결 시험은 닫힌 항목이다.

### 외부 장애 감시

Healthchecks 무료 계정의 기존 기본 항목 하나를 '크로노스 운영 신호'로 정비했다.
주기 60초/유예 180초다. 서버·백업·감시/전달 상태가 정상일 때만 본문 없는 HTTPS 신호를 보낸다.
신호 중단 원인에는 PC 꺼짐·회선·서비스 문제가 포함될 수 있다. 투자 자료나 진단 본문은 보내지 않는다.
사용자가 공식 HealthchecksBot의 개인 연결을 완료했으며 기존 크로노스 봇 토큰을 서비스에 넘기지 않았다.

기존 config의 heartbeat_uuid와 검토 binding만 전환하고 토큰·수신자·전송 이력 4건을 보존했다.
이력 삭제나 binding 검사 해제로 연결하지 않는다. 토큰·대화 ID·UUID 원문은 채팅/Git에 넣지 않는다.
실제 신호 중단 시험에서 12:19 up→down, 12:20 down→up과 이메일/Telegram Delivered를 확인했다.
사용자가 DOWN/UP 메시지를 폰에서 확인했고 표시된 중단은 37초였다.
휴대폰 팝업·읽음은 별도 명시 확인이 없어 인증하지 않는다. 실제 PC 전원 차단 시험과도 구분한다.
정기 알림은 재개됐으며 한정 ChronosFleet_HeartbeatRecovery_20261028은 Disabled로 보존한다.

### 어드바이저

새 프로젝트를 만들지 않았다. 기존 D:\chronos-advisor에 승인한 새 실사용 상담 채팅
01a1808d-1afb-7063-8006-e47b6f8cd195를 만들었다. 그 채팅에서 실제 노출 RO 도구 14개와 설정 허용 목록
일치를 확인했다. 도구 실행·DB/투자/연구 자료 조회는 하지 않았다. 도구 목록과 실제 자료 접근 인증을 구분한다.
필요한 실제 상담 때 최신 문맥을 읽으며 종결된 상담 전수 시험은 반복하지 않는다.

## 3. 재부팅 완료와 로그아웃 보류

2026-10-28 14:07:50 다시 시작 요청 → 14:08:18 OS 시작 → 14:08:37 LOCAL SERVICE/세션 0 서버 시작 →
14:09:28 첫 사용자 로그인을 확인했다. 백업 사본은 14:08:40, 첫 cloud ACK는 14:09:33이다.
서버/사본 생성은 로그인 전이지만 cloud ACK까지 로그인 전에 완료됐다고 판정하지 않는다.
사용자가 복귀 후 삼성폰 Tailscale/브리핑·기록 메뉴 정상을 확인했다. 실제 금융 저장 시험은 하지 않았다.

사전 관측은 12:44~13:14의 30분/90표본으로 정상 종료됐고 사용자 부재 표본은 0이다.
실제 14:07 동작을 포함하지 않으므로 순수 로그아웃 성공 증거로 사용하지 않는다.
사용자는 **오늘은 재부팅 확인으로 마무리**를 선택했다. 순수 로그아웃 유지 검증은 보류다.
ChronosFleet_LogoffProof_20261028과 한정 복구 guard는 Disabled다. 자동으로 다시 시작하지 않는다.
나중에 일정이 정해지면 새 제한 관측을 준비하고 이전 stop marker/출력을 덮어쓰지 않는다.
마지막 확인 때 H:는 연결 중이었다. 안전 제거·물리 분리 보관은 사용자 확인이 필요한 잔여다.

## 4. Git 밖의 개인 증거·복구 위치

GitHub만으로 개인 자료·인증·키가 복원되지 않는다. 아래 파일은 필요한 부분만 읽고 인증 원문을 출력하지 않는다.

| 위치 | 정본 증거 |
|---|---|
| D:\chronos-data\record-rehearsals\20261028-pc-verification | PC동석_운영검증_결과.md, reboot-followup-complete.json, reboot-os-events.json, logoff-sample-audit.json, external-monitor-complete.json, advisor-client-verified.json |
| D:\chronos-data\record-rehearsals\20261028-monitor-recovery | private-cloud-recovery-verified.json, usb-reference-verified.json, recovery-config.json, source-at-capture.json |
| D:\chronos-data\operations-guards\20261028-heartbeat | 보호된 고정 자동 재개 guard·결속/수동 복구 기록. 작업 Disabled |
| D:\chronos-data\record-rehearsals\20261027-activation | 금융 기록·정기 알림 적용/실제 백업 gate 및 이전 암호화 복구 기록 |
| D:\chronos-data\record-rehearsals\20261027-final | 격리 기록/단절 리허설. 이전 승인 대기 기록은 후속 적용 전의 역사 |
| D:\chronos-fleet\logs\server_transition\20261027-live | 실제 SSD/v14 이전·원본 보존/retirement·무인 전환 증거 |

2026-10-28 새 복구 묶음은 선택 자산 39개/파일 1,922개, DB v14 사본과 현재 금융 기록·알림·외부 heartbeat
설정/결속 이력 및 운영 작업 정의 5개를 포함한다. 암호문+최소 envelope만 전용 Drive에 올린 뒤
새 다운로드·USB 키 복호화·전체 파일/DB 검증을 완료했다. 평문/비밀키 업로드나 운영 복원은 없다.
정확한 암호문 이름·SHA/원격 객체는 machine receipt가 정본이다.

DB 사본은 2026-10-28 12:26:54 KST이며 정기 DB 백업은 따로 계속 갱신한다.
연구 사본은 기존 2026-10-27 동결 선택 자료로, 오늘 Drive 전체 최신 인증이 아니다.
source-at-capture는 ad2b280이다. 이후 문서 커밋에 맞춰 과거 기록을 덮어쓰지 않는다.
USB에 새 참조/envelope 원본 bytes/source map 3개를 추가 검증했고 이전 키·메타데이터는 보존했다.
같은 PC 선택 자료 복원과 전체 손실 5분/복구 1시간·다른 물리 PC 인증은 구분한다.

## 5. 다음 개발의 구체적인 출발점

### A. 대용량 복구 전송 정식화

drive_backup._run은 idle 30초/프로세스 90초이며 recovery_vault.deliver/retrieve도 기본으로 이를 재사용한다.
약 236MB 암호문은 기본 경로에서 실패했고 정확한 원격 조회에는 해당 파일이 보이지 않았다.
프로세스 제한만 늘린 뒤에도 약 32.82초의 통신 timeout을 확인했다.
같은 암호문을 재생성하지 않고 선택 전송에만 **1Mi 업로드 청크/idle 120초/프로세스 600초 상한**을 적용해
업로드·다운로드·복원을 완료했다. 성공 증거는 위 private 폴더의 resume-existing-cipher-chunked.py다.
**정식 도구의 기본 동작은 아직 수정하지 않았다.** 실패 근거/기존 암호문도 보존한다.

다음 구현에서는 작은 정기 DB 백업과 선택 대용량 전송의 명시된 유한 profile을 분리한다.
원본/대상·SHA 결속, 고정 검증 rclone/전용 root/scope, immutable/checksum/TLS를 유지한다.
실패 단계·timeout 종류·종료 코드·크기/경과 시간만 안전하게 기록하고 raw stderr/계정/키는 출력하지 않는다.
불명 업로드는 같은 원격 객체의 ID/크기/hash부터 대조하며 자동 중복 전송·삭제하지 않는다.
모의 runner의 의미 있는 timeout/불일치/기존 객체/성공 검사 후 최종 전체 검증을 한 번 수행한다.
실자료 왕복·같은 실패·같은 암호화/복원 전체를 이유 없이 반복하지 않는다.
정기 기록 수용의 300초 ACK, 거래 원자성·생산 코드의 제한을 느슨하게 바꾸지 않는다.

### B. 구 코드 정리는 조사·목록부터

정적 import 부재만으로 삭제하지 않는다. CLI·설치·복구·동적 경로·시험·과거 replay/capsule 참조를 함께
확인해 보존/정리 후보·근거·영향 목록을 만든다. 실제 삭제는 검토한 범위로 별도 진행한다.
자료·원장·복구본·키·과거 hash는 유지한다. 현재 primary worktree는 archive 거절 이력이 있어 같은 archive를
재시도하거나 강제 삭제하지 않는다.

### C. 사용자·자료가 필요한 이후 범위

- 실제 금융 사실이 생길 때 삼성 저장 확인서/계산 반영 확인. 시험 거래·현금을 만들지 않는다.
- 순수 로그아웃/회선·전원 장애와 전체 RPO/RTO/다른 물리 서버 복구는 일정·환경을 정한 뒤 실측.
- 새 서버는 현재 v14/기록 활성화·최신 원장/단독 writer 기준으로 검토.
  server_cutover.make_plan의 현행 source 허용은 v11/v12이므로 초기 SSD 계획을 그대로 재실행하지 않는다.
- 성과 기간 선택(최근 1년 기본·6개월·1개월·임의·연도별)은 구현 완료.
  계좌/종목 전체 기간 성과·QQQ 비교의 완전성은 거래·입출금·배당·비용·환율·기업행사·가격 근거의 별도 검증.
- 원천 신선도 정책·공개/vintage·장기 일별/OOS·새 세대 한정 기록·생산 활성화는 별도 연구/승인 경계.

## 6. 새 채팅의 실행·검증·동기화 경계

> 역사 기록 안내(2026-12-23): 아래 §6은 2026-10-28 당시의 부팅·동기화·경로(`D:\chronos-fleet`) 기준 기록이다. 현행 일반 개발의 시작·로컬 커밋·경로·동기화 안내는 [CHRONOS_MAP.md](CHRONOS_MAP.md), [CHRONOS_DEV_PRINCIPLES.md](CHRONOS_DEV_PRINCIPLES.md), [CHRONOS_STORAGE_LAYOUT.md](CHRONOS_STORAGE_LAYOUT.md)를 따른다(요청된 원격·Drive 동기화 시 `handover_sync.py` 안전 보호는 유지).

AGENTS → CLAUDE → 호환 파일명 인수인계서 → TODO → 이 문서/새 시작문을 먼저 읽는다.
읽기 전용 부팅으로 현재 CWD/branch/HEAD/수정 파일과 실제 D:\chronos-fleet master를 대조한다.
운영 config를 개발 worktree에 복사하지 않는다. 필요 DB 읽기는 기존 파일 mode=ro/query_only의 같은
transaction을 쓰고 빈 DB를 만들지 않는다. 과거 health/가격/원천 수치를 현재값으로 쓰지 않는다.

이번 문서의 최종 검증/커밋·반영 상태는 실제 Git과 logs/validation receipt가 정본이다.
과거 ad2b280의 512 Python/3,318 passed·17 live_api 제외는 해당 소스 당시 증거이며 새 변경을 자동 면제하지 않는다.
통과 후 동일 source/environment receipt를 확인해 재사용하고 master fast-forward 뒤 전체 검사를 중복 실행하지 않는다.
이번 인수인계 정비를 다음 채팅에서 같은 작업으로 다시 시작하지 않는다.

원격 push는 해당 작업의 명시 승인 후에만 한다. 'Google Drive 승인/구글 드라이브 승인/Drive 동기화 승인'은
그 작업의 GitHub push → Drive apply/check 한 세트이며 별도 새 작업의 상시 승인이 아니다.
현재 로컬/실제 GitHub/Drive 일치는 handover_sync.py --check로 보고한다.
새 로컬 커밋 미push를 완료한 동기화라고 표시하거나, 이미 종결한 과거 승인을 되살리지 않는다.
Drive 문서를 저장소로 자동 역복사하지 않는다.
