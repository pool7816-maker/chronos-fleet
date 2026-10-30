# 운영 복귀·대용량 복구 전송 — 첫 구현 묶음

기준 master `546ccb4`, 별도 `codex/manual-indicator-automation-design` worktree.
2026-10-30 사용자 “작업시작” 후 W01/W02와 W13 첫 조사를 구현했다.
**운영 예약·절전·실자료 전송·삭제·원격 배포는 미실행이다.**
전체 잔여는 [통합 설계](PLATFORM_INTEGRATED_REMAINING_WORK_DESIGN_20261029.md),
지표 후속은 [입력 종료 설계](PLATFORM_AUTOMATION_AND_INPUT_RETIREMENT_DESIGN_20261029.md)를 따른다.

## W01 — 확인된 공백

2026-10-30 OS/TaskScheduler 보존 이벤트를 읽기 대조했다. 아래는 **10/29 사건**이며 현재 health가 아니다.

| 단계 | KST·근거 |
|---|---|
| 절전 | 07:41:32, Kernel-Power 42 |
| 시각 보정 | 11:20:44, Kernel-General 1. 이전 시스템 시각 07:41:38 |
| 기존 감시 종료 | 11:20:46, TaskScheduler 201 |
| 복귀 이벤트 | 11:20:46, Power-Troubleshooter 1 |
| 다음 감시·백업 시작 | 11:26:44, TaskScheduler 100/200 |
| 실행 중 추가 백업 요청 무시 | 11:26:51, TaskScheduler 322 |
| 백업 작업 종료 | 11:27:00, TaskScheduler 201 |

약 6분의 시작 공백과 시각 보정은 확인했다. 시각 보정이 단독 원인이라는 근거와 절전 요청자의 의도는
미확정이다. capture/ACK·알림 전송과 OS 종료 시각은 구분한다. 원래 작업에 없던 복귀 구독 보완과
실제 지연 해소 인증은 별개다.

## 복귀 정의·점검·갱신

- 공통 `unattended_task_contract.ps1`은 BACKUP/MONITOR에만 System의
  `Microsoft-Windows-Power-Troubleshooter` EventID 1, 10초 지연 구독을 정의한다.
  지연은 네트워크 준비를 보장하는 시간이 아니다.
- 기존 부팅·2분/1분 반복, LOCAL SERVICE/Limited, IgnoreNew, StartWhenAvailable,
  WakeToRun=false를 유지한다. 서버·수집·알림의 복귀 실행은 추가하지 않는다.
- 새 설치는 이 정의를 포함한다. 기존 작업은 `-AddResumeTrigger`의 읽기 계획에서 얻은
  `-ExpectedTaskSha256`과 `-Apply`가 모두 있어야 trigger만 갱신한다.
  READY이면 hash 확인 뒤 무변경 종료한다. 재등록·시작·중지·서버 재시작은 없다.
- 점검기는 기존 정의 PENDING, 정확한 구독 READY, 잘못된/중복/disabled/경계 시각이 있는 구독
  INVALID를 구분한다. 기존 정의를 바로 TASK_MISMATCH로 만들지 않으며 READY는 실제 복귀 인증이 아니다.
  WakeToRun·중복 실행 정책 이탈도 결속 실패다.

후속 운영 적용은 배포 상태·개인 ACL·예약을 다시 확인하고 기존 두 작업 XML을 private 새 증거 경로에
보존한 뒤 각 계획 hash로 수행한다. 사후 XML에서 event trigger만 추가됐는지, 신원·실행 경로·기존
일정·설정 보존을 대조한다. OS compare-and-swap은 없으므로 다른 예약 편집을 겹치지 않는다.
사후 대조 실패 시 자동 재시도/되돌림을 하지 않는다. 복구는 보존 XML과 현재 정의 검토 후 해당
trigger만 명시 제거한다. 건강한 서버 재시작·봇 재연결/수신 시험은 필요하지 않다.

실제 절전은 복구 수단·제한된 관측 일정을 갖춘 별도 실행이다. wake→dispatch→감시→capture→ACK→
기록 수용을 각각 측정한다. 절전 중 백업 공백은 이 trigger로 없어지지 않는다.
상시 가동/절전 정책·전체 RPO/RTO·순수 로그아웃 보류와 300초 ACK/감시 stale 기준은 남는다.

## W02 — 유한 전송 profile

private 성공 스크립트의 1Mi/120초 idle 조건도 대조했다. 기존 약 236MB 암호문 재생성/전송은 없었다.

| 범위 | idle / 프로세스 상한 | 청크 |
|---|---|---|
| 정기 DB 백업·기본 periodic | 30 / 90초 | 기존 기본값 |
| 명시 recovery_large의 암호문 copy | 120 / 600초 | 1Mi |
| envelope copy·모든 metadata | 30 / 90초 | 기존 기본값 |

connect 10초, 재시도 1회 설정, 검증 binary·전용 인증/root, immutable/checksum/TLS 기본을 유지한다.
vault upload/download에서 `--transfer-profile recovery_large`를 명시 선택하며 `--apply`가 필요하다.
기본 periodic·정기 worker·DB ACK 시간을 바꾸지 않는다. 평문·키·수집·주문 경로는 추가하지 않는다.

매 helper 실행은 SHA와 RCLONE 환경 override를 검사한다. 안전 진단은 단계·profile·실패 코드·timeout
종류·종료 코드·알려진 크기/경과 시간이다. stderr·전체 명령·계정·토큰·private locator는 출력/cause로
전파하지 않는다. 프로세스 timeout은 PROCESS, helper timeout 문구는 CONNECT_OR_IDLE로 분류한다.
문구만으로 connect/idle을 더 세밀하게 인증하지 않는다. download 실패 크기는 null일 수 있다.

## 불명 업로드·다운로드

1. 독립 envelope SHA와 암호문 SHA/크기를 검증하고 **두 원격 객체 모두** 대조한 뒤 쓰기를 결정한다.
2. 성공한 빈 목록만 부재다. 실패/형식 오류는 UNKNOWN이다. 중복 이름·디렉터리·누락 hash·불일치는 중단한다.
3. 단일 ID/크기/provider MD5가 일치하면 copy를 생략한다. 부재만 immutable/checksum copy한다.
   응답 유실/실패 뒤 내부 재전송 루프는 없다. 명시 재호출도 같은 암호문·원격 대조부터 시작한다.
4. copy 뒤와 묶음 마지막에 ID/크기/MD5 및 로컬 SHA를 재검사한다. 재사용 객체도 같은 검증을 받는다.
5. download는 NEW 보호 경로만 쓴다. 작은 envelope의 독립 SHA 확인 뒤 암호문을 받는다.
   전후 ID/크기/MD5·암호문 SHA/크기를 확인한다. 실패/부분 출력은 보존하고 자동 삭제·덮어쓰지 않는다.

조회와 copy 사이 공급자 동시 변경을 잠그지는 못한다. 전용 root에 동시 업로더를 두지 않고 사후
중복/ID 변경이면 중단한다. 전송 검증은 복호화·전체 복원·운영 활성화 인증이 아니다.

## 검증·후속

fixture로 상한·안전 진단·응답 유실 재호출·중복/부분 객체·envelope 충돌·로컬/원격 변경·download SHA,
정의 변조·중복 event·정확 query를 검사한다. 실제 task mutation·네트워크·운영 DB 접근은 없다.
최종 전체 Python compile 및 `pytest -m "not live_api"`는 동일 소스/환경의
`logs/validation/*/receipt.json`을 따른다. 실패 receipt도 보존한다.

W13은 [의존성 조사](LEGACY_DEPENDENCY_INVENTORY_20261030.md)를 따른다. 즉시 삭제 인증은 0개다.
다음 W04 중앙 사전/공통 읽기·AAII 후보 파서와 원본/자연 발표 대조가 끝나기 전 수동 폼을 제거하거나
대체 지표를 원본 키에 넣지 않는다. 다른 잔여는 통합 설계에서 관리한다.

공식 계약: [Microsoft event 구독](https://learn.microsoft.com/en-us/windows/win32/taskschd/eventtrigger-subscription),
[Set-ScheduledTask](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/set-scheduledtask),
[rclone lsjson](https://rclone.org/commands/rclone_lsjson/), [Drive 청크](https://rclone.org/drive/#drive-chunk-size).
