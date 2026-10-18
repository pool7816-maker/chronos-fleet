# 개인 서버 시범 운영과 실제 전환

2026-10-14. PC·삼성 Android의 같은 브리핑을 먼저 **조회 전용**으로 가동한다.
거래·현금·판단 저장의 운영 전환과 로그아웃 후 무인 운영은 다음 승인 범위다.
본인 이메일·실제 HTTPS 주소·설치 증거·개인 DB 사본은 Git 제외 개인 설정/로그에 보관한다.

## 현재 설치와 구현

- 공식 Tailscale stable MSI의 공개 SHA256 및 Tailscale Inc. Authenticode Valid를 확인해 설치했다.
  설치 시점 1.104.1, Windows 서비스 Automatic/Running, 재부팅 요구 없음.
- 사용자가 PC와 삼성폰의 같은 계정 로그인 및 Serve 활성화를 직접 완료했다.
  태그 없는 본인 PC/Android 연결, VPN ForceDaemon=true를 확인했다.
- Tailscale Serve는 개인 HTTPS 443 → 127.0.0.1:8765다. 공개 Funnel은 설정하지 않았다.
  본인 identity를 검증하는 기존 API는 단일 worker/proxy_headers OFF/쓰기를 OFF로 실행한다.
  HTTPS health 200/no-store 및 인증 없는 localhost health 401을 확인했다.
  실제 삼성 화면/홈 설치/재접속 확인과 서비스 등록 결과는 개인 운영 receipt를 따른다.
- `server_runtime.py`는 기본 preflight만 한다. 기존 DB 실경로·같은 RO transaction의 schema/quick_check를
  검증하고 `--serve`에서만 포트를 연다. `CHRONOS_FORCE_READ_ONLY=1`은 해당 프로세스에만 적용한다.
  기존 schema 1 `chronos.server.local.json`의 writes_enabled는 **false만 허용**한다.
  2026-10-18 새 schema 2 명시 writer/추가 권한·백업 gate는 `docs/PLATFORM_RECORD_ADMISSION.md`를
  따른다. 기존 config/본체 DB 경로/host 설정은 변경하지 않는다.
- `setup_server_pilot.ps1`은 기본 plan이다. `-Apply`에서만 본인 Interactive/Limited/로그인 trigger
  `ChronosFleet_ServerPilot`을 등록한다. working directory와 절대 Python 경로를 고정하고,
  중복 IgnoreNew/제한된 재시작/실행 시간 제한 없음/숨김 실행을 사용한다. 기존 다른 작업은 덮어쓰지 않는다.
  설치가 자동 수집·서버 시작을 실행하지 않는다. 이 작업은 **로그인 세션용 시범 운영**이다.
- 기존 `ChronosFleet_Collect`는 유지한다. 확인 당시 Interactive/Highest, Ready, 최근 종료 0이었다.
  이미 완료한 API/UI `3169a6e`/`08d4b19` GitHub·Drive 승인을 새 승인 대기로 되돌리지 않는다.

`health.database_verified=false`는 transport 응답만 확인한다는 기존 계약이다. DB/시장 신선도·생산
Green·NO_CURRENT_GENERATION·새 판단 자료 차단·백업 상태를 이 200 응답으로 덮어쓰지 않는다.
VPN 서비스가 로그인 없이 돌아가도 API·Drive·수집의 무인 운영을 인증한 것은 아니다.

## 실행 설정과 시범 사용

정본 checkout의 Git 제외 `chronos.server.local.json`은 아래 6필드만 받는다.
schema_version=1, owner_login=본인 로그인, origin=해당 장치의 정확한 소문자 HTTPS *.ts.net origin,
port=8765, db_path=검토한 기존 운영 DB 절대 경로, writes_enabled=false.
tailnet/domain은 설치 후 실제 status에서 확인하고 다른 PC에 복제하지 않는다.
서버 설정 hash도 개발 검증 receipt에 결속하며 이메일 원문은 receipt에 복사하지 않는다.

```powershell
venv\Scripts\python.exe -B -X utf8 server_runtime.py
# 위 preflight 성공 후 명시 조회 서버 실행
venv\Scripts\python.exe -B -X utf8 server_runtime.py --serve
# 기본은 등록 계획; -Apply는 구체 설치 승인 범위에서만
.\setup_server_pilot.ps1
.\setup_server_pilot.ps1 -Apply
```

삼성폰은 Tailscale을 켠 뒤 같은 origin의 `/app/`를 Chrome에서 연다. 홈·종목·성과의 기준일/부족 표시를
확인하고 홈 화면 설치와 Wi-Fi↔모바일 재접속을 별도로 확인한다. 로컬 8765 직접 주소는 사용하지 않는다.
기록 화면은 이 시범 운영에서 저장 불가를 표시한다. 운영 기록을 시험 입력하지 않는다.
중지는 본인 pilot 작업/확인된 Python 프로세스만 대상으로 하고, 수집이나 다른 서버를 함께 종료하지 않는다.

## 백업·복원 도구

`server_backup.py` 기본은 읽기 상태 조회다. `--backup`/`--restore`도 기본 plan이며 `--apply`만 새 파일을 만든다.
원본은 기존 파일 mode=ro/query_only/BEGIN으로 snapshot을 고정한다. SQLite backup API로 새 DB를 만들고
integrity/foreign_key 검사, schema SQL hash, **모든 테이블**의 typed row multiset hash/행 수를 대조한다.
중복 행·BLOB·NULL·real/integer·NOCASE·sequence·이관 checksum을 보존한다.
백업의 SHA256와 capture/검증 시각을 전용 manifest에 보관한다. UUID/마이크로초 이름으로 충돌을 피한다.
실패·중단 파일은 보존하되 유효 manifest가 없으면 복구 후보로 인정하지 않는다.

- 복원은 **없는 새 파일**만 허용한다. 기존 파일/SQLite sidecar가 있으면 중지한다.
  운영 파일 교체·config 전환·migration·서비스 시작을 함께 수행하지 않는다.
- mirror는 기존 별도 디렉터리에 배타적으로 복사·재검증한다. 마운트 경로가 없으면 만들지 않고 실패한다.
  `mounted_copy_verified=true`는 로컬 마운트의 검증이며 **cloud_verified=false**를 유지한다.
- status는 검증된 최신 bundle의 snapshot 나이를 표시한다. 파일 mtime/전송 시각으로 capture 시각을
  새롭게 만들지 않는다. 새 손상 manifest는 별도로 표시하고 그 전 정상 후보를 찾는다.
- 자동 삭제/순환/기존 백업 정리는 하지 않는다. 기존 backup_db의 60개 계약도 바꾸지 않는다.
  2분 반복은 하루 약 720개이므로 기존 60개 도구를 그대로 재사용해 오래된 복구 시점을 지우면 안 된다.

```powershell
# 실제 절대 경로를 선택한 뒤 실행; 경로 이름으로 운영 승인을 추론하지 않는다.
venv\Scripts\python.exe -B -X utf8 server_backup.py --backup-dir D:\chronos-data\backups
venv\Scripts\python.exe -B -X utf8 server_backup.py --backup-dir D:\chronos-data\backups --backup
# 명시 승인 범위의 새 백업 생성
venv\Scripts\python.exe -B -X utf8 server_backup.py --backup-dir D:\chronos-data\backups --backup --apply
# 선택한 manifest를 새 파일에 복원 계획/검사; --apply가 실제 새 사본 생성
venv\Scripts\python.exe -B -X utf8 server_backup.py --backup-dir D:\chronos-data\backups --restore D:\chronos-data\backups\선택.json --destination D:\chronos-data\restore\선택.db
```

설치 당시 실제 운영 v11의 일관 사본과 새 복원 파일을 검사했다. 원본 53테이블의 content/objects,
이관 1~11을 보존하며 사본에서만 optional v12 적용/새 receipt 행 0을 확인했다.
백업 약 4.3초, 복원 파일 검사 약 0.9초(선행 bundle 검사 포함 CLI 약 3초), 사본 이관/검증 약 1.3초였다.
새 서버·로그아웃·재부팅·클라우드 재다운로드·전체 서비스 복구 시간과 구분한다.
이는 운영 v11 이관을 반복한 것이 아니며 실제 운영 DB에는 v12를 적용하지 않았다.
별도 격리 WAL 시험은 main 파일 밖에 commit된 원장까지 백업하는지 확인한다.
manifest와 내용 hash는 훼손 탐지용으로, 공격자가 DB/manifest 둘 다 다시 쓸 수 있는 경우의 서명 인증이 아니다.

## 실제 전환의 구체 대상

제안 운영 DB는 `D:\chronos-data\db\chronos.db`, 로컬 백업은 `D:\chronos-data\backups`다.
현재 D는 Fanxiang S790 NVMe SSD임을 확인했다. 지금 이 경로의 운영 DB를 만들거나 설정을 바꾸지 않았다.
Git 밖 연구 ZIP·원문·runtime/generation archive·가격 cache·환경/비밀·설치 config·선택 capsule 목록을
별도 이전 manifest로 보존해야 한다. GitHub clone만으로 전체 시스템 복원을 인증하지 않는다.

후속 전환 순서는 다음과 같다. 자동으로 원본을 역복사하거나 옛 DB를 덮어쓰지 않는다.

1. 구 Streamlit의 기록 기능·수동 collector·현재 수집 예약을 중지하는 정확한 대상/시간대를 확인한다.
   collector 진행/유효 lease가 있으면 종료를 기다린다. TTL 원인을 보지 않고 lease를 지우지 않는다.
2. 중지 시점의 **새 일관 백업**을 생성·검증하고 신규 SSD 경로에 복원한다. 이번 연습 사본은 현재
   원장의 권위가 아니므로 그대로 생산 전환에 쓰지 않는다. 원본 Drive DB·기존 백업·구 설정을 보존한다.
3. host config schema2/PRODUCTION/PRIMARY/실제 writer_host/동일 DB·연구·Advisor 읽기 경로를 검토해
   하나의 서버만 기록자로 지정한다. optional v12 plan과 이관 전 백업/1~11 보존 검사 뒤 승인 apply한다.
4. 기존 receipt 없는 writer의 동시 사용을 통제한다. 거래/현금/판단 신규 저장은 새 API를 통해서만
   수용하고, 기존 전체 원장 조회·세금·metadata/판단 연결·수정 기능의 운영 권한을 따로 점검한다.
   새 기록 뒤에는 원장/receipt를 보존하며 옛 DB 덮어쓰기/schema downgrade로 돌아가지 않는다.
5. 로컬 전용 최소 권한 운영 계정의 무인 실행·로그아웃·재부팅·예약 수집·단일 writer/collector,
   외부 복구본 최신성과 복원 리허설을 확인한 뒤 조회 runner와 구분된 운영 writer를 활성화한다.
   Windows S4U는 network/암호화 파일 접근 제약이 있어 인터넷 수집·Drive를 포함한 무인 실행의
   검증을 대신하지 않는다. 사용자 비밀번호를 채팅/코드/평문 설정에 받지 않는다.

**5분 손실/1시간 복구는 목표이며 미인증이다.** 로컬 2분 backup + 검증된 PC 밖 전달/ACK + 나이 감시가
필요하다. Drive Desktop은 로그인 세션에 의존하므로 현재 G 폴더 전달만으로 이를 달성했다고 표시하지 않는다.
반복 적용 전 변경 없는 snapshot의 중복 저장 방지, 시간별/일별 보존·용량/권한/전송 실패 보존 정책과
별도 계정의 업로드/복구 경로를 확정한다. UPS·BIOS 전원 복구·회선 장애·예약 재실행도 실기기 미검증이다.

현재 자동 주문 OFF, 기존 adaptive_growth_v2/M1_POLICY_TRANSITION_LIVE/adaptive_transition_live,
방법론 수치/UNSET·새 generation/shadow 생산 미활성화 경계를 유지한다.
외부 시장 자료 다운로드·AI 전송·유료 API·새 수집/백필을 서버 설치 작업에 함께 실행하지 않는다.

## 검증·인계

관련 격리 시험은 원본 불변/누락 파일 생성 차단/WAL/전 테이블 복원/충돌/sidecar/손상 SHA·inventory·경로/
중단 파일/만료 시각/오프라인 mirror, pilot config 엄격성/쓰기 불가/DB 경로 결속을 확인한다.
PowerShell parser와 기본 plan, 전체 Python compile/비 live_api 시험은 최종 source receipt를 따른다.
같은 source/env/private config receipt는 main fast-forward 뒤 재사용하고 같은 전체 시험을 다시 돌리지 않는다.
시범 listener·task·VPN·삼성 실제 확인은 개인 `logs/server_operations/.../release-receipt.json`으로 구분한다.
새 코드 GitHub push/Drive 인계서는 별도 사용자 승인 범위다. 승인받은 이전 UI 동기화는 이미 완료했다.

공식 근거: [Windows 설치](https://tailscale.com/docs/install/windows),
[Serve의 identity/localhost 경계](https://tailscale.com/docs/features/tailscale-serve#identity-headers),
[Tailscale CLI unattended](https://tailscale.com/docs/reference/tailscale-cli),
[SQLite online backup](https://www.sqlite.org/backup.html),
[Windows task 실행 신원](https://learn.microsoft.com/en-us/windows/win32/taskschd/security-contexts-for-running-tasks),
[S4U 실행 제한](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/ne-taskschd-task_logon_type).
