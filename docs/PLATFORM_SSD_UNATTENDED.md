# SSD 이전·무인 실행·직접 Drive 백업 준비

2026-10-14 준비·2026-10-16 재개, `codex/ssd-cutover`. PC와 삼성폰의 새 브리핑은 같은 개인 HTTPS `/app/`다.
기존 `streamlit run app.py`는 전체 원장/세금/수정 등의 기존 본체를 연다. 현재 운영 DB는 Drive의 v11이며
구 기록 권한/예약과 조회 pilot는 유지한다. `f2a1d47` GitHub·Drive 동기화와 사용자 폰 접속 확인은 완료됐다.
아래 새 구현의 로컬 검증/실제 적용/원격 배포는 별도 receipt와 sync 결과를 따른다.

## 이번 구현과 실제 실행을 구분한다

- host 설정 schema 3의 `LEGACY`/`FROZEN`/`API_ONLY`를 추가했다. 구 schema 1/2/설정 없는 환경은 유지한다.
  FROZEN은 명시 migration 경계만 허용하고, API_ONLY는 API/collector/migration의 신뢰된 코드 경계만 허용한다.
  단순 환경변수로 쓰기를 부여하지 않는다. MCP/보조 호스트/프로세스 RO는 계속 우선한다.
  legacy UI는 API_ONLY/FROZEN에서 RO context로 묶으며 중첩 서비스 호출도 차단한다.
  이미 열린 connection/이전 코드 프로세스를 운영자가 중지하는 절차까지 대신하는 보안 경계는 아니다.
- `server_cutover.py`는 기본 plan이다. 원본/새 대상/호스트·Advisor·pilot·비밀 hash/이관 registry와
  연구 파일 및 빈 디렉터리를 묶는다. 명시 prepare는 정확히 검토한 FROZEN source 설정 아래 최신 RO
  snapshot/새 DB 복원·opaque secrets/연구 사본·각 SHA를 보존한다. 기존 DB/설정/연구를 덮어쓰지 않는다.
  이 도구는 프로세스 중지, 경로 활성화, retirement marker, v12 apply, 작업 등록을 자동 실행하지 않는다.
- `server_backup.py`는 현재 snapshot의 모든 table/schema 내용이 이전 검증 bundle과 같은 경우 DB 파일을
  재사용하고 새 capture manifest를 만든다. 과거 manifest/capture 시각/hash를 덮어쓰지 않는다.
- `drive_backup.py`는 명시 immutable upload → 별도 CLI의 provider ID/size/MD5 read-back → 해당 snapshot
  ACK 순서다. 손상/일부 전송/변경된 bundle은 ACK를 만들지 않는다. 명시 recover는 없는 새 폴더로만
  다운로드하고 SHA/integrity/FK/전 테이블을 확인하며 운영 DB나 경로를 활성화하지 않는다.
- `backup_cycle.py`는 단일 실행이다. source path·목적지·manifest/hash/capture가 같은 ACK만 보존한다.
  OS file lock/IgnoreNew로 중복 실행을 막고 실패하면 기존 ACK/로컬 bundle을 남긴다. 삭제·순환은 없다.
- `provision_server_storage.ps1`, `setup_server_unattended.ps1`은 기본 plan, 명시 Apply만 변경한다.
  새 private root의 Admins/System/LocalService 권한과 해당 서비스의 코드 쓰기 차단/별도 logs 쓰기를
  준비한다. 실제 권한·Python runtime·profile·네트워크 검증을 해야 하며 기존 저장소 전체의 다른
  사용자 권한을 지우지 않는다. LOCAL SERVICE는 공유 Windows 계정이지 전용 앱 보안 신원이 아니다.
- 새 작업은 LOCAL SERVICE(S-1-5-19)/ServiceAccount/Limited로 준비한다. SERVER는 startup/일별 기동 기회(IgnoreNew는 실행 중 서버를 재시작하지 않음),
  COLLECTOR는 09:00/15:00 KST, BACKUP은 2분 간격이다. 기존 예약이 Disabled인지 확인하고 새 작업을
  덮어쓰거나 등록 즉시 시작하지 않는다. FROZEN에서 수집은 거부하고 SERVER/백업만 허용한다.
  BACKUP은 전용 인증/경로 preflight 실패 시 등록하지 않아 실패 재시도 예약을 만들지 않는다.
  기존 앱의 신규 실행은 localhost를 기본으로 한다. 이미 실행 중인 앱 listener는 바뀌지 않는다.

이번 준비 단계에서는 실제 `D:\chronos-data\db\chronos.db` 생성·원본 retirement·v12·운영 경로/Advisor
변경·기존 예약 교체·운영 쓰기 활성화가 완료된 것으로 기록하지 않는다. 실제 상태는 개인 운영 receipt다.
LOCAL SERVICE의 일회성 격리 proof 작업은 합성 DB/사본 credential만 사용하며 실제 예약 교체와 구분한다.

## Google 전용 인증: 일반 브라우저에서 준비

승인한 임시 rclone Google login의 시험 자료 업로드/재다운로드는 확인했다. 공식 rclone의 공용
Google OAuth client가 2026년에 종료된다는 공지를 확인했으므로 무인 운영은 전용 desktop client가 필요하다.
직접 Drive 백업은 `drive.file` 및 이 앱이 만든 전용 폴더에 한정하며 전체 Drive scope/공유 변경/삭제를 쓰지 않는다.
앱이 달라지면 drive.file에서 보이는 파일도 달라지므로 임시 공용 client의 시험 폴더를 생산 폴더로 재사용하지 않는다.

Codex 내장 브라우저에서 Cloud 로그인 후 다시 로그인 페이지로 돌아가는 현상을 확인했다.
사용자는 일반 브라우저에서 로그인이 유지된다고 확인했다. 정확한 cookie/Google 정책 원인은 미확정이다.
10월 14일 내장 탭을 닫고 일반 Chrome 창 조작도 안전 검사에서 중단했다. 10월 16일 사용자가 확장프로그램을
설치하여 Chrome 연결·본인 백업 프로젝트를 확인하고 Cloud 설정을 재개했다. 추가 native 창 조작을 요구하지 않는다.
cookie/token 복사·인증 보호 해제·기존 AI 프로젝트 인증 재사용은 하지 않는다.

일반 Chrome/Edge의 [Google Cloud Console](https://console.cloud.google.com/)에서 본인 백업 계정으로:

1. 기존 AI 프로젝트 대신 새 프로젝트 이름 `Chronos Backup`을 만든다. 결제 계정·VM·유료 서비스를 신청하지 않는다.
2. API 및 서비스의 라이브러리에서 **Google Drive API**를 사용 설정한다.
3. **Google Auth Platform**(또는 OAuth 동의 화면)에서 앱 이름 `Chronos Backup`, 본인 지원/연락 이메일,
   개인 Gmail에 맞는 External을 선택한다. 데이터 액세스는
   `https://www.googleapis.com/auth/drive.file`만 선택한다.
4. Clients/사용자 인증 정보에서 **OAuth 클라이언트 ID → 데스크톱 앱**, 이름 `Chronos Backup Windows`를 만든다.
   생성·약관·권한의 최종 화면은 내용을 제시하고 해당 단계에서 사용자 결정을 받는다.
5. JSON을 이 PC에 저장한다. 비밀번호·인증번호·client secret·refresh token·JSON 본문을 채팅/GitHub에 보내지 않는다.
   수동 저장 시 작업자에게 **저장된 로컬 파일 경로만** 알려준다. 브라우저 도구가 받은 파일도 로컬에 보호하여
   `setup_drive_credentials.py`에서만 읽으며 본문·secret을 출력하지 않는다.
6. 실제 무인 운영 전 Audience/대상에서 **In production** 상태를 확인한다. External/Testing의 refresh token은
   이 Drive scope에서 7일로 제한되므로 테스트 상태의 인증을 장기 운영 인증으로 표시하지 않는다.
   OAuth의 publishing 상태는 크로노스의 전략/새 세대/주문 생산 활성화와 별개다. 권한 철회/만료는 계속 실패로 처리한다.

도구는 기본 로컬 plan이다. 명시 prepare는 사전 보호한 **새 credential 파일**만 만든다. Drive의
client_secret은 Sensitive/non-password 필드이므로 원래 값을 보호된 private 파일에만 저장한다.
임의 obscure는 invalid_client를 일으킨다. 명령행·환경·도구 출력에는 secret을 넣지 않는다.
Windows PowerShell 5.1 ACL 검사는 상위 PowerShell 버전의 모듈을 상속하지 않고 해당 자식의 Windows
기본 모듈만 사용한다. 별도 login은 일반 브라우저의 본인 동의 화면을 한 번 열고 private 로그/PID를 남긴다.
별도 finalize는 앱이 만든 폴더의 유일한 provider ID를 읽어 고정한다. 폴더 설정 변경 시
`config_refresh_token=false`를 적용하여 불필요한 로그인 반복을 막는다. 기존 공용 token/원장을 바꾸지 않는다.
앱 publishing 상태와 계정 선택은 사용자 확인 사항이며 로컬 JSON만으로 자동 인증하지 않는다.
실제 API/앱/클라이언트/사용자 동의/외부 전달·복원 상태는 개인 운영 receipt로 남긴다. 이 코드 문서나 이전의
합성 DB 시험을 운영 인증의 완료 증거로 사용하지 않는다.

## 실제 SSD 전환의 검토 대상

새 DB `D:\chronos-data\db\chronos.db`, 연구 `D:\chronos-data\research`, 로컬 backup
`D:\chronos-data\backups`, private credential `D:\chronos-data\credentials`를 제안한다.
실제 원본/이전 파일 목록과 config before/after는 저장된 host 전용 plan을 따른다. 원본이 바뀌면 plan을 다시 검토한다.

1. 기존 Streamlit/수동 collector/`ChronosFleet_Collect`/`ChronosFleet_ServerPilot`의 정확한 프로세스·예약을
   보관하고 해당 writer를 중지한다. 진행 중 collection/lease는 완료를 기다리며 삭제하지 않는다.
2. plan에 있는 `frozen_source_settings`를 원자적으로 설치한다. 중지 전 열린 구 코드/connection을 남기지 않는다.
   새 private SSD 저장소의 ACL을 provision/read-back한 뒤 명시 prepare로 새 일관 사본을 만든다.
3. prepared proof/전체 DB/비밀 및 연구 hash를 다시 확인한다. `frozen_target_settings`와 pilot db_path 변경,
   Advisor `.codex/config.toml`의 옛 DB/research env 제거 및 FORCE_READ_ONLY를 한 묶음으로 검토·원본 보관한다.
   Advisor를 재연결한다. 구 DB에는 별도 `.retired.json` marker를 **새로** 두어 최신 엔진의 구 경로 재접속을
   차단한다. 원본 DB 자체는 보관하고 자동 redirect/역복사를 하지 않는다.
4. v12는 status/plan → 최신 이관 전 backup → 명시 apply → 기존 1~11/모든 원장·구조 보존/receipt 0 검사다.
   앱 로드나 SSD 복사에서 migration하지 않는다. 이미 v12인 사본에 이관을 반복하지 않는다.
5. SERVER/백업을 먼저 무인 신원으로 검증하고 collector 전환 및 API_ONLY는 별도 정확한 운영 순서로 진행한다.
   schema 1 조회 runner는 계속 writes OFF다. 새 명시 writer/300초 ACK 수용 정책과 화면은
   `docs/PLATFORM_RECORD_ADMISSION.md`에 준비했다. 실제 운영 증거와 원본 수정·metadata/판단
   연결의 대체 기능을 정하기 전 모바일 신규 저장을 활성화하지 않는다.

실패 시 신규 산출물과 원본을 남기고 FROZEN으로 조사한다. 새 금융 기록이 생긴 뒤 옛 DB/스키마로
되돌아가는 것을 복구로 취급하지 않는다. 다음 PC에서는 새 host plan/venv/본인 Tailscale 장치와 origin·
개인 인증을 재검토하고 기존 PC의 writer/collector 중지를 증명한 뒤 단 하나만 PRIMARY로 전환한다.

## 남은 운영 인증과 검증 재사용

5분 손실/1시간 복구는 아직 목표다. 시험 DB의 클라우드 round-trip 및 제한 계정 proof는 각각 개인
`logs/ssd_cutover/`에 보관한다. 실제 원장·연구/원문 ZIP·capsule/runtime archive·가격 cache·비밀/config·
새 PC 환경까지 복원하는 리허설, 별도 보존/용량 정책, 5분 ACK 감시, 로그인 종료/재부팅/실제 정기
수집·UPS/BIOS 전원 복귀는 후속이다. 같은 PC의 다른 디스크와 Drive mount 복사는 PC 밖 전달 인증이 아니다.

코드 검증은 `validate_development.py --run full`의 source/environment/config 결속 receipt를 따른다.
먼저 실패 원인을 분류하고 해당 시험을 확인한 뒤 소스를 고정하여 전체 compile/비 live_api 시험을 실행한다.
같은 최종 source/env/config는 master ff 뒤 receipt를 재사용한다. OS/DB 경로 변경은 별도의 실제 운영
검사로 남기며 이전 소스 receipt가 새 운영 환경까지 인증한다고 주장하지 않는다.
개인 credential/백업/proof는 Git에 넣지 않는다. 원격 배포는 새 커밋의 명시 승인 후 push→mirror apply→check다.
자동 주문·새 generation·shadow·방법론 수치/UNSET은 이 서버 작업의 활성화 대상이 아니다.

근거: [rclone 전용 client 안내](https://rclone.org/drive/#making-your-own-client-id),
[Drive 파일 단위 scope](https://developers.google.com/workspace/drive/api/guides/api-specific-auth),
[Google refresh token 만료/Testing 제한](https://developers.google.com/identity/protocols/oauth2/),
[내장 브라우저의 별도 프로필](https://learn.chatgpt.com/docs/browser),
[Windows 서비스 실행 신원](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtaskprincipal).

최신 W04 기동 대기·MONITOR 역할/백업 startup·별도 로컬 감시/실제 적용 경계는 `PLATFORM_STARTUP_MONITOR.md`를 따른다.
