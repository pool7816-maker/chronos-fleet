# 크로노스 폴더 정리와 이전 순서

2026-11-26 운영 이전을 마쳤다. 서버, 예약 9개, 새 DB 경로의 Drive 백업, Advisor의
전용 읽기 설정을 확인했다. C에 남은 이전 사본은 보호된 경로 목록과 실제 존재
여부만 대조한다. 사용자 시장 자료와 캘린더는 이전 범위에서 제외한다.

설치가 기존 경로에 있으면 기존 운영 경로를 사용한다. 설치를 새 루트로 옮길 때는
아래 순서로 경로를 재연결하고 같은 자료를 읽는지 확인한다.
새 위치에서는 보호된 구 절대경로를 새 물리 경로로 해석한다. 원문·확인서의
기존 바이트와 해시를 보존하고, 운영 DB의 새 위치는 새 백업 확인서로 검증한다.

## D 드라이브

| 현재 | 이동 후 | 내용 |
| --- | --- | --- |
| `D:\chronos-fleet` | `D:\chronos-system\chronos-fleet` | 본체 Git 정본, 설치 설정, 실행 환경 |
| `D:\chronos-advisor` | `D:\chronos-system\chronos-advisor` | 독립 읽기 상담 프로젝트 |
| `D:\chronos-data` | `D:\chronos-system\chronos-data` | 운영 DB, 수집 원문·상태, 보호 설정과 인증, 복구 확인서 |
| `D:\chronos-fleet-worktrees` | `D:\chronos-system\chronos-fleet-worktrees` | 별도 브랜치의 개발·검사 공간 |
| `D:\chronos-backup-info` | `D:\chronos-system\chronos-backup-info` | 개인 복구 안내와 운영 메모 |

운영 DB는 새 경로에서도 `chronos-data\db\chronos.db`다. `chronos-data` 안의
`broker-collection-state`, `broker-collection-evidence`, `broker-backup`, `credentials`,
각 원장 등록·검토 폴더와 백업은 기존 구성을 유지한다. 개인 복구 안내와 비밀 자료는
접근 권한을 유지하고 D 드라이브의 보호된 폴더에 보관한다.

## Google Drive

새 최상위 폴더는 기존 계정의 `내 드라이브\Chronos-Cloud`다. Windows에서는 현재
`G:\내 드라이브\Chronos-Cloud`에 해당한다.

| 현재 폴더 | `Chronos-Cloud` 아래 이동 위치 | 역할 |
| --- | --- | --- |
| 기존 크로노스 연구 자료 | `크로노스 시장자료` | 연구 자료와 분석 양식 |
| `GitHub for Desktop` | `인수인계\GitHub for Desktop` | 인수인계와 문서 미러 |
| `chronos-broker-recovery-desktop-m39qkf4-06ddb8ae935a4bfdbdeeed90139c932b` | `운영 백업\<기존 폴더명>` | 증권사 전용 암호화 복구 |
| `chronos-server-backups-desktop-m39qkf4-a2d82355c58f446fae12c73f6abccaad` | `운영 백업\<기존 폴더명>` | 서버 암호화 복구 |
| `chronos-server-backups-desktop-m39qkf4-20261014-2f79b891` | `과거 보관\<기존 폴더명>` | 초기 서버 백업 보존 |
| `chronos-fleet-db` | `과거 보관\chronos-fleet-db` | 예전 SQLite 원본과 과거 자료 |

`chronos-fleet-db`에는 인증 관련 가능성이 있는 파일도 보여 보존 폴더의 접근 범위를 먼저
확인한다. 원문을 열거나 공유 링크를 만들 필요는 없다. DB 파일은 퇴역본으로 표시하고
복구·설치의 운영 DB 후보에 추가하지 않는다. 활성 백업 폴더는 같은 내 드라이브에서
Google Drive 웹의 이동 기능으로 폴더 자체를 옮긴다. 기존 폴더 ID·계정·이름을 보존하고,
대상 부모의 권한과 백업 확인서를 점검한다.
[Google Drive 폴더 이동 문서](https://developers.google.com/workspace/drive/api/guides/folder)

### 크로노스 시장자료 안에서의 정리

크로노스용 폴더는 원래 폴더 ID를 유지해 재배치하고 `크로노스 시장자료`로 등록했다.
내 드라이브의 사용자 `시장 상황 분석`은 정리 대상에서 제외한다.
원천 묶음 안의 파일과 검증서는 기존 이름과 상대 경로를 유지한다.

- 루트에 `00. 시장 분석 폼`~`03. 영상 분석 폼`, `2025`, `2026`, `qqq-session-evidence`
  폴더를 둔다. 날짜별 연구와 기존 수집의 상대 경로를 보존한다.
- `원천 보관\AAII`에 `AAII_공식원본_20261106`과 `AAII-주간원본`을 각각 보관한다.
  주간 예약은 폐기됐으므로 기존 원본의 보관 위치다.
- `전략 연구\채권`에 다섯 `chronos-bond-*` 묶음, `전략 연구\코어`에
  `chronos-core-evidence-check-20261105-58d2a710` 묶음을 둔다.
- `운영 참고`에 날짜별 연결·누락 검토, 통합설계, 적용 체크리스트와 최상위의
  `Chronos_Dual_Agent_Workflow_v3.1.md`를 둔다. 이동 직전 자동화나 저장된 링크가
  특정 하위 경로를 사용하면 해당 경로를 먼저 재연결한다.

## 수동 이동 순서

1. **준비.** 새 최상위 폴더를 만들고, 현재 DB·보호 저장소의 백업 확인서를 읽는다.
   주 프로젝트의 깨끗한 상태와 작업 트리 목록을 남긴다. 보호된 위치에 활성 예약
   정의와 실제 이전 대상 설정의 사본을 보관한다. `chronos-backup-info`는 정본과
   예약의 참조가 확인되지 않은 별도 자료이므로 먼저 옮길 수 있다.
2. **Drive에서 운영과 무관한 묶음부터.** 기존 계정 안에서 초기 백업과 연구 원본의
   보관 위치를 준비한다. 현재 연구 루트, 미러, 두 활성 백업 폴더는 아래 전환 시점에
   하나씩 옮긴다. 인수인계 미러가 이동하면 `CHRONOS_HANDOVER_MIRROR`를 새 파일
  전체 경로인 `G:\내 드라이브\Chronos-Cloud\인수인계\GitHub for Desktop\chronos_handover_v2026.08.02.md`로
  지정한 뒤 `handover_sync.py --check`를 실행한다.
3. **운영 창을 확보한다.** 실행 중인 작업을 먼저 마치고 PC 앱·Advisor·서버와 관련
   자동 시작을 중지한다. 현재 활성 9개는 모두 `ChronosFleet_`으로 시작한다.
   `Unattended_SERVER`, `Unattended_BACKUP`, `Unattended_COLLECTOR`,
   `Unattended_COLLECTOR_Resume`, `Unattended_MONITOR`, `Notifications`,
   `BrokerEvidence_Daily`, `BrokerEvidence_Resume`, `BrokerRecovery_Backup_Daily`다.
   등록된 실행 사용자, 권한, 일정, 장애 시 재시도 설정을 사전에 기록한다. 되돌릴 때는
   시작을 정지한 상태에서 실제 폴더와 경로 설정·예약 정의를 같은 시점의 상태로 되돌린다.
4. **경로 전환을 준비한 뒤 폴더 단위로 이동한다.** 본체·운영 데이터의 절대 경로를
   가진 실행 코드와 예약부터 준비한다. 점검 대상은 `broker_service_storage.py`의 보호
   저장소, 증권사 인증·원장 등록·검토 저장소, 증권사 예약 등록·재개 스크립트다.
   `chronos.local.json`의 `db_path`·`advisor_root`·`research_root`,
   서버와 백업의 DB/저장 위치, 수집의 발행 원본 경로, Advisor의 `.codex/config.toml`과
   바탕화면 시작 바로가기를 새 물리 경로에 맞춘다. 보호 파일은 기존 ACL을 유지한다.
   해당 저장소 검사는 접합점·심볼릭 링크를 거부한다. 수집 발행 설정은 이전 발행본과
   해시로 결속돼 있으므로 보호된 발행 계획을 다시 검증한다. 과거 확인서는 보존한다.
5. **Git과 실행 환경을 복구한다.** 본체와 함께 옮긴 별도 작업 트리는 새 본체에서
   `git worktree repair`에 실제 이동한 각 경로를 넘겨 연결한다. 기존 외부 작업 트리와
   미커밋 변경을 별도 검토한다. 새 경로에 Python 가상환경을 재구성하고 Codex 본체와
   상담 프로젝트, GitHub Desktop의 로컬 저장소 경로를 각각 새 위치로 연다.
   [Git 작업 트리 복구](https://git-scm.com/docs/git-worktree)
   [Python 가상환경 이동](https://docs.python.org/3/library/venv.html)
6. **확인 후 자동 작업을 재개한다.** 본체 상태와 작업 트리, 운영 DB의 읽기 전용
   무결성과 스키마, Advisor의 전용 읽기, PC·모바일 조회, LOCAL SERVICE의 보호 폴더
   접근, 활성 Drive 백업의 기존 폴더 ID/최신 ACK를 비교한다. 기록 권한은 새 DB
   경로에 결속된 백업 확인서가 나온 뒤 검증한다. 연구 설치 경로
   `chronos.local.json`의 `research_root`와 미러 환경변수를 새 위치로 확인한다.
   예약의 실행 파일·인자·작업 폴더가 모두 새 경로를 가리키면 원래 켜져 있던 예약을
   복구한다. 최초 정상 수집·발행과 백업 확인서를 확인한 뒤 이전 완료로 기록한다.

작업 정리 중에 새 임의 폴더가 필요해 보이면 본체는 기존에 승인된 작업 트리 폴더,
보호된 확인서는 운영 데이터 아래 해당 역할 폴더, 연구 원본은 설치된
`크로노스 시장자료` 루트부터 확인한다. Windows가 관리하는 시험 임시 폴더는
기존 격리 검사 도구에서만 사용한다.
