# 기동 대기·별도 감시와 실제 적용 경계 (W04)

2026-10-21. 40d7622 일반 입력 23개 구현의 사용자 승인 GitHub·Drive 동기화는 완료됐고 시작 검사도 MATCH였다.
이번은 기동/감시 도구의 준비와 기존 조회 서버 가용성 복구다. 새 무인 예약·SSD/DB·기록 권한 전환은 아니다.

## 현재 PC에서 확인한 문제와 복구

ChronosFleet_ServerPilot은 로그인 세션용이며 최근 실행 로그에 공용 DB 경로 미탐색이 남아 있었다.
조사 시 서버 포트는 열려 있지 않았고, Tailscale 서비스는 Running/Auto였다. 수집 작업도 Interactive다.
현재 DB 경로가 다시 보이는 것을 확인한 뒤 기존 읽기 전용 preflight를 수행했다. schema v11,
optional 12/13 미적용·쓰기 OFF를 확인하고 정확한 기존 pilot 예약만 다시 실행했다.
이는 DB/개인 설정·예약 정의를 바꾸지 않은 조회 복구다. 재부팅/로그아웃/삼성 실기기 인증은 아니다.
실행 시각·health·설정 hash는 Git 제외 logs/server_startup/20261021의 개인 증거를 따른다.

## 기동 때 저장소가 늦게 준비되는 경우

server_runtime.py는 여전히 기본 읽기 preflight이며 --serve에서만 실행을 시작한다.
명시 --startup-wait-seconds 0..600은 설정된 기존 DB 파일의 준비만 기다린다. 두 runner는 300초를 전달한다.
지연은 1/2/4/8/15초의 상한을 가진 backoff다. 예산이 끝나면 실패 exit로 종료하고 스케줄러의 제한된
재시작 정책을 따른다. OS 파일 접근 자체가 멈추는 상황의 강제 종료/전체 무인 인증은 별도다.
존재하지 않는 DB를 만들거나 다른 경로로 폴백하지 않으며 기다리는 동안 schema/DB 검사를 반복하지 않는다.
잘못된 설정·명시 writer flag는 먼저 거절하고, 파일이 준비되면 기존 단일 RO preflight/권한 검사를 유지한다.

명시 serve는 logs/server_runtime_status.json에 STARTING/WAITING_STORAGE/FAILED/STOPPED를 원자 보관한다.
STARTING은 listen 성공 인증이 아니다. 실제 HTTP 응답을 별도로 확인한다. 진단 경로의 쓰기 권한도 필요하다.
uvicorn bind/import 실패는 실패 상태/exit로 남기며 자동 수집·DDL·주문·권한 변경은 실행하지 않는다.

## 실행 서버 식별과 별도 관측

실제 runner가 만든 instance UUID/시작 UTC/PID와 root·설정·중요 API 소스 hash를 /health에 주입한다.
코드 식별 범위는 server_lifecycle.IDENTITY_FILES의 5파일이며 전체 엔진·자료·배포 인증은 아니다.
기동 전후에 이 범위가 바뀌면 실행을 거절한다. 경로·owner 원문·인증값을 health 식별 정보에 넣지 않는다.
기존 health.database_verified=false는 유지한다. 기본 factory/import가 DB·파일 진단·포트·감시를 실행하지 않는다.

server_monitor.py 기본은 실행 계획뿐이다. --check는 관측만, --apply는 관측과 로컬 진단/알림 대기 이력 저장이다.
DB는 열지 않는다. 설정된 파일 가용성, localhost /health 한 번, Windows의 선택 예약과 VPN 서비스만 읽는다.
HTTP는 127.0.0.1 고정/2초 timeout/64KiB 제한이며 proxy·redirect·외부 URL을 쓰지 않는다.
대상 origin/owner는 기존 보호 설정에서만 읽고 UI/이력에 복사하지 않는다.

- 실행 코드/설정·쓰기 권한 불일치를 단순 성공 응답으로 가리지 않는다. 구 runner의 식별 정보 없음은
  RUNTIME_UPGRADE_PENDING이며 임의의 서버 종료·재시작으로 처리하지 않는다.
- Windows 감시는 선택 작업의 경로/신원·IgnoreNew/StartWhenAvailable, SERVER의 startup·제한 재시작,
  BACKUP/MONITOR의 startup·반복 조건을 대조한다. 구 예약과 새 예약 동시 활성화도 표시한다.
- 마지막 종료값과 Disabled/Running을 구분한다. 267011(아직 미실행)을 성공 인증으로 바꾸지 않는다.
  수집 자료의 최신성/시장·전략 상태나 모든 collector 스케줄 의미를 이 검사로 인증하지 않는다.
- Tailscale Running/Auto와 Windows KST를 확인한다. VPN 인증·DNS·Serve 경로의 실제 종단 연결은 별도다.
- writer health의 backup admission도 읽지만, readonly 설정에는 금융 저장이나 백업 요구를 임의로 켜지 않는다.

관측기는 start/stop/register/restart/migration·백업 실행·외부 통지를 하지 않는다. 프로세스가 멈춰도
다른 프로세스/포트를 추정해서 종료하지 않는다. 복구 조치는 정확한 대상과 운영 승인 절차를 따른다.

## 이력·중복 방지와 감시 자체의 실패

logs/server_monitor/state.json 한 파일에 현재 관측·활성 문제·확인 횟수·알림 대기 사건을 같이 원자 저장한다.
API 무응답은 연속 두 관측 후 발생 사건, 정상 복구는 복구 사건 한 번을 만든다. 같은 상태는 이력을 반복하지 않는다.
OS file lock은 동시 관측을 막는다. 재실행해도 이전 이력과 카운터를 읽으며 시각 역행·손상/불완전 파일을
초기 상태로 덮어쓰지 않는다. 교체 실패 시 이전 상태와 실패 임시 파일을 보존한다.
사건 500개/파일 2MiB 한도를 넘으면 기존 근거를 지우지 않고 실패한다. 알림 전달/확인·장기 보관 정책은 W05 후속이다.
로컬 대기 이력은 휴대폰에 전달된 알림이 아니다. 포지션/금액·원문·원격 계정 정보는 이 사건에 넣지 않는다.

GET /api/v1/operations는 본인 인증/no-store로 저장된 감시의 안전한 필드만 읽는다. worker를 실행하지 않는다.
180초 초과/미래 시각/파일 없음/형식 오류는 각각 STALE/UNAVAILABLE/INVALID로 표시한다.
원래 config/명령행/owner/대기 사건 전문은 반환하지 않는다. 읽기만으로 새 파일을 만들지 않는다.
PC·모바일 운영 확인 화면은 최근 감시 결과를 표시하며, 다시 읽기 역시 GET 한 번이다.
조회 실패·모순·오래된 성공 응답을 새 정상 표시로 유지하지 않는다. 구 서버의 새 route 미적용도 준비 중으로 표시한다.

## 무인 예약 준비와 실제 적용

setup_server_unattended.ps1의 새 MONITOR 역할은 startup+1분 간격으로 준비한다. BACKUP에도 startup을 추가했다.
SERVER는 startup+일별 **기동 기회**이며 IgnoreNew는 이미 실행 중인 서버를 종료해 재시작하는 기능이 아니다.
기존 세 역할과 같은 LOCAL SERVICE/ServiceAccount/Limited/명시 Apply·정확한 경로·중복 IgnoreNew 계약을 따른다.
Apply도 등록 즉시 실행하거나 기존 작업을 덮어쓰지 않는다. monitor의 check는 DB를 열지 않고 등록 사전 검사를 한다.
현재 Drive DB/pilot를 이 신원으로 억지 전환하지 않는다. 검토된 schema 3 PRIMARY/고정 로컬 저장소·ACL·구 예약
중지와 실제 새 작업 read-back을 먼저 충족해야 한다. 이번에는 그 Apply/등록·설정 변경을 실행하지 않는다.

전원 완전 차단/Windows·네트워크·감시기 자체 장애 중에는 같은 PC의 worker가 휴대폰 통지를 보낼 수 없다.
휴대폰 우선 알림은 다음 W05에서 별도 외부 관찰/전달 경계와 사용자 승인을 구체화한다.
W06 전체 private 자료 복원·실제 정기 cloud ACK·5분/1시간 리허설·SSD/Advisor/단독 writer 전환도 남는다.

## 검증

임시 파일/가짜 시계·HTTP/Windows 관측으로 bounded wait/DB 미생성, flag·bind 실패,
실행 식별/권한/예약 충돌·구 runner 구분, 두 관측/중복 억제/복구·재실행, 손상/역행/한도/원자 교체 실패를 검증한다.
PowerShell parser·네 역할의 기본 계획은 실제 등록 없이 검사한다. 합성 브라우저에서 5폭×5상태의 화면과
단일 GET/갱신·모순/실패·비공개 필드 미노출을 검사한다. 최종 전체 compile/비 live_api source receipt를 따르며
같은 소스를 master ff 뒤 재사용한다. 실제 무인/폰/정기 ACK와 코드 시험 증거를 섞지 않는다.

공식 근거: [Windows startup/logon/반복 trigger](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtasktrigger),
[IgnoreNew의 의미](https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-multipleinstances).
