# 무인 실행 계정의 Windows 실행 정책 — 2026-10-27

사용자의 실제 이전 시작 지시에 따라 SSD 사본/설정 경로·구 DB retirement와 선택 12/13/14를 적용했다.
직전 일관 백업과 기존 53테이블의 내용/구조·이관 1~11을 보존했고 새 5테이블은 0행이다.
이 초기 단계의 실제 증거는 Git 제외 `logs/server_transition/20261027-live/`를 따른다.
아래 수정 소스 검증과 실제 무인 가동/주기 백업·복원·수집/감시·로그아웃/재부팅 인증은 별도다.

## 실제 실패와 수정 경계

LOCAL SERVICE의 읽기 설정/코드 접근과 로그 쓰기는 가능했지만 새 SERVER/BACKUP은 스크립트 진입 전에 종료했다.
실제 해당 신원 진단의 유효 정책은 Restricted였다. 같은 안전한 로컬 fixture의 기본 파일 실행은 거부됐고
명시 세션 정책을 준 파일 실행은 통과했다. 무인 예약을 비활성화해 같은 실패의 자동 반복을 멈췄다.
현재 SSD의 읽기 전용 임시 서버로 조회 가용성을 먼저 복구했으며 금융 저장은 OFF다.

새 무인 SERVER/COLLECTOR/BACKUP/MONITOR와 후속 알림 등록기는 고정된 보호 코드의 runner를
`powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File ...`로 시작한다.
진단 inspector도 같은 프로세스 한정 옵션을 명시하고 등록/감시는 정확한 인수를 서로 대조한다.
Windows PowerShell 5.1 inspector의 자식 모듈 경로는 해당 Windows 기본 Modules로 고정한다.
개발 부모/사용자 설정의 PowerShell 7 Security 모듈이 섞여 읽기 진단이 실패하는 경우를 방지한다.
코드 ACL의 서비스 쓰기 거부와 별도 로그/DB 권한, 신원/경로·기록자/lease/수집·백업 조건은 유지한다.
`Set-ExecutionPolicy`, 레지스트리·사용자/컴퓨터 정책 변경과 Group Policy 해제는 수행하지 않는다.
이 옵션은 해당 PowerShell/자식 세션에서만 유효하며 관리 Group Policy를 우회하지 않는다.

RemoteSigned는 인터넷 Zone 확인에 Windows shell을 사용할 수 있어 데스크톱 준비 전의 무인 기동에서
추가 의존성이 된다. 보호된 고정 앱 runner에는 명시 세션 Bypass를 쓰고 실제 부팅/로그아웃 검증을 별도로 한다.
외부 다운로드 파일을 일괄 Unblock하거나 임의 파일/명령을 작업 인수로 받지 않는다.

이미 만들어진 작업을 등록 도구가 덮어쓰지 않는다. 이번 실패 작업의 정의/상태를 보존한 뒤
이름·신원·기존 인수가 정확히 일치하고 Disabled인 해당 작업의 Action만 명시 갱신하고 다시 대조한다.
collector/monitor는 검증된 설치 조건에서 새로 등록한다. 정기 알림은 이번 실제 적용에 포함하지 않는다.

## 검증

운영 설치 파일이 생긴 뒤 기존 어드바이저 template 시험이 예시 cwd의 실제 D: 설치를 읽는 문제가 드러났다.
그 시험 모듈은 미설치 profile을 명시 격리하며, 실제 설치 검사는 기존 임시 profile 시험에서 계속 검증한다.
운영 설정을 시험에 복사하거나 설치 권위·DB 격리 guard를 낮추지 않는다.

작업·DB·OS 정책을 건드리지 않는 기본 plan/PowerShell parser 검사를 유지한다.
격리된 자식 환경에 Restricted를 상속하고 실제 plan의 runner 파일만 안전한 fixture로 바꿔
파일 실행 거부와 명시 bootstrap 성공을 대조한다. monitor inspector도 같은 자식 정책에서 확인한다.
변경 경로 집중 검사 뒤 소스를 고정해 전체 Python compile/비-live pytest를 수행한다.
같은 소스의 main fast-forward에는 receipt를 재사용한다. 실제 무인 계정·설치·복구 검증은 개인 운영 증거다.

공식 근거: [Microsoft PowerShell 실행 정책·세션 범위·데스크톱 shell 주의](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_execution_policies?view=powershell-5.1).
