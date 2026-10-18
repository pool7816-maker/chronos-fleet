# 기록 서버 전환 전 준비 — 2026-10-18

이번 구현은 운영 활성화가 아니다. 현재 G: 운영 DB v11, 기존 Streamlit 기록/수집 예약과
schema 1 조회 서버 설정은 유지한다. `34459fe`까지의 GitHub·Drive 승인 동기화와 전용 Google
인증 준비는 완료 기록이다. 과거 인증 실패/승인 대기를 새 남은 작업으로 잡지 않는다.

## 새 기록 수용 경계

`record_admission.py`는 보호된 로컬 backup 디렉터리의 최신 `ack_chronos_*.json`과 연결 manifest를
읽는다. Drive 재로그인/네트워크/수집/전체 DB hash 계산은 매 요청에서 하지 않는다.
ACK는 기존 `drive_backup.upload`가 provider ID/크기/MD5를 read-back하고 전체 bundle을 검증한 뒤
`backup_cycle`이 저장하는 **신뢰된 로컬 증거**다. 원격 서명이나 실시간 Drive 연결 인증은 아니다.
해당 디렉터리의 OS ACL/단독 backup writer가 전제다. 관리자가 위조한 파일을 방어하는 계약이 아니다.

- snapshot `captured_at`부터 현재까지 **300초 이하**일 때만 새 TRADE/CASH/DECISION을 수용한다.
  새 업로드/ACK 시각으로 오래된 snapshot의 나이를 다시 시작하지 않는다.
- manifest SHA256, DB SHA256, 실제 DB 경로/기록 host/Drive 폴더, provider 두 객체/manifest MD5,
  capture ≤ local verify ≤ cloud ACK ≤ 현재 시각을 대조한다. 미래/naive 시각·중복 JSON 필드·변조·
  누락·손상·새로운 불완전 ACK는 차단한다. 최신 실패 근거를 옛 성공으로 감추지 않는다.
- 새 저장 transaction의 실제 SQLite handle 경로와 installed PRIMARY/PRODUCTION/API_ONLY 및
  snapshot schema hash를 다시 대조한다. 이관 전 v11 snapshot으로 v12 기록을 수용하지 않는다.
- 새 원장 변경 전과 receipt 삽입 후 commit 직전에 검사한다. 중간에 만료되면 원장/receipt/수정
  revision을 함께 rollback하고 `BACKUP_NOT_READY` 503을 반환한다. 직후 commit의 OS 지연을
  0으로 만들거나 향후 장애에서 기록 손실이 없음을 보증하지 않는다.
- 이미 commit된 동일 요청 ID/본문은 gate보다 먼저 기존 receipt를 반환한다. 내용이 다른 같은
  ID는 계속 충돌이다. GET 저장 확인은 백업 지연 중에도 가능하며 파생 계산을 재시도하지 않는다.
- 새 API factory에서 gate를 생략하면 새 저장은 차단된다. installed API_ONLY의 core 호출도
  guard 생략 시 차단한다. 기존 LEGACY core/Streamlit 경계는 이번 작업에서 전환하지 않는다.

health의 `write_admission`은 설정 ON과 새 저장 가능 여부를 구분한다. 화면은 지연 사유를 표시하고
새 저장을 보류하되 기존 요청 확인/동일 재시도는 남긴다. 최초의 명백한 백업 거절은 미확인 요청을
남기지 않는다. 이미 응답을 잃은 요청은 후속 거절만으로 지우지 않는다. 자동 재저장은 없다.

## 명시 writer runner

기존 server config schema 1은 계속 writes false만 허용하고 프로세스를 RO로 실행한다.
새 schema 2는 동일 필드의 boolean `writes_enabled`를 허용한다. true 설정 **그리고** CLI
`--enable-writes`가 함께 있어야 writer preflight/serve를 수행한다. config 경로를 바꾸는 것만으로
host authority를 만들 수 없다. 별도 installed schema 3 PRIMARY/PRODUCTION/API_ONLY,
정확한 writer host/DB, 코드 폴더 밖의 local fixed 저장소, 실제 호환 v12, backup-cycle source와
pinned 전용 delivery config가 필요하다. FORCE_READ_ONLY를 제거/무시하지 않는다.

기본 CLI는 계속 읽기 preflight다. `--serve`에서만 localhost/단일 worker로 연다.
ACK가 없거나 지연돼도 조건을 갖춘 서버는 조회/복구 확인을 제공하고 새 저장만 보류할 수 있다.
`platform_api.py --enable-writes` 단독 우회 CLI는 거절한다. 무인 SERVER 등록/실행 도구는 검토된
server config가 true일 때만 새 명시 flag를 전달하고 같은 preflight를 통과해야 한다.
기존 로그인용 pilot/실제 예약은 교체하지 않았다. 앱 import/factory에서 DDL/쓰기/네트워크는 없다.

## 운영 전 남은 일

1. 기존 전체 원장 수정·위성 metadata·판단 연결/리뷰 기능의 입력 대체 범위를 결정한다.
   API_ONLY는 Streamlit 입력을 잠그므로 새 기능 준비만으로 지금 전환하지 않는다.
2. 최신 host-specific plan과 quiesce/backup/SSD/연구·private 자산 보존/Advisor RO/구 DB retirement를
   한 묶음으로 검토한다. 선택 v12는 명시 migration으로만 실행하고 기존 1~11/원장 보존을 확인한다.
3. 제한 계정 백업/단독 collector·SERVER, 실제 정기 ACK 지연/복구, 로그아웃/재부팅/기동 시점의
   저장소 가용성, 삼성 재접속/저장 확인, 보존·디스크 용량, 전체 private 자산 복원/새 PC 리허설을 확인한다.
4. 그 근거와 구체 변경 목록을 검토한 후 운영 기록을 켠다. 새 세대/shadow/주문은 별도이며 OFF 유지다.

이 gate는 백업 지연 중 새 기록 수용을 제한한다. **손실 5분/복구 1시간 달성 인증은 아니다.**
이미 마지막 ACK 후 저장된 기록은 다음 백업이 실패하면 위험 구간에 남는다. snapshot/업로드 시간,
OS/시계/저장소/클라우드 지연과 실제 장애 시 복원 결과는 별도 운영 리허설에서 확인한다.

## 개발 검증

격리 SQLite/ASGI로 capture 나이 경계·근거 변조·schema 불일치·권한·guard 누락·만료 rollback·
정확 replay/ID 충돌·HTTP 지연/복구를 시험한다. Node 시험은 새 저장/동일 재시도/미확인 요청 보존을
확인한다. 실제 금융 POST/운영 migration/클라우드 전송을 시험으로 사용하지 않는다.
`validate_development.py`는 저장소 밖 시스템 임시 영역에 실행별 전용 폴더를 새로 만들어 자식 TMP/TEMP와
그 안의 독립 `--basetemp`를 함께 지정한다. 기존 pytest 공용 폴더의 권한/잔여물과 분리하고 연구 DB의
작업 폴더 금지·임시 경로 검사도 지킨다. OS 전체 환경은 바꾸지 않는다. 저장소 계획 시험은
실제 checkout 밖의 격리 디렉터리를 쓰므로 임시 경로 정책을 낮추거나 ROOT를 우회하지 않는다.
최종 source/environment/config 결속 전체 compile/비 live_api receipt를 master ff 후 재사용한다.
새 코드 원격 push는 사용자 승인 후 GitHub → Drive apply → check 순서다.
