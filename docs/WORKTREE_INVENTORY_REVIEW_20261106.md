# W13 — 등록 worktree·로컬 branch 읽기 전용 재고

앞 [정적 소스 의존성 검토](LEGACY_DEPENDENCY_REVIEW_20261105.md)에 더해 실제 등록된 Git worktree의
상태를 확인하는 별도 도구를 추가한다. 기존 source/closure 검토·원래 hash는 변경하지 않는다.
`inspect_worktree_inventory.py`는 명시 선택한 `D:\chronos-fleet`의 `git worktree list --porcelain -z`에
등록된 경로만 읽는다. 본체와 다음 네 고정 보관 위치의 하위만 허용한다:
`C:\Users\Administrator\.codex\worktrees`, `D:\chronos-fleet\.worktrees`,
`D:\chronos-fleet\.claude\worktrees`, `D:\chronos-fleet-worktrees`.
다른 경로는 존재 여부를 검사하기 전 거절하며, 추가 위치도 실제 등록 경로 외에는 탐색하지 않는다.
디렉터리 자동 탐색·옛 source/DB/인증·설정 원문/캡슐 내부 읽기, 네트워크·remote 조회,
삭제·정리·이동·checkout·ref/설정/예약 변경을 하지 않는다.

## 관측 계약

- Git 전용 잠금 비활성화(`--no-optional-locks`, `GIT_OPTIONAL_LOCKS=0`)와 fsmonitor/untracked cache/
  preload index 비활성화를 명시한다. Git 환경의 다른 경로·설정 주입을 제거하고 global/system
  설정을 사용하지 않는다. 로컬 Git metadata/config는 Git 자체가 해석하며 원문을 결과로 내보내지 않는다.
- 별도 합성 반례에서 Git `status`도 local clean filter를 실행할 수 있음을 확인했다. 따라서 status 전후
  local/worktree config의 **키 이름만** `--no-includes --name-only --get-regexp .`로 읽는다. filter·include/조건부 include·
  외부 callback 관련 키가 하나라도 있으면 사용 여부를 추정하지 않고 status를 거절한다. 값/명령 원문은
  읽기 결과나 ledger에 저장하지 않는다. global/system attributes·pager를 비활성화하고
  `GIT_NO_LAZY_FETCH=1`로 partial clone의 암묵적 lazy fetch를 막는다. Git locale은 C로 고정한다.
  config 키 집합이 status 전후 달라져도 차단한다. 이 경계 검사는 동시에 설정을 바꾸는 악의적 프로세스를
  OS 수준으로 격리하는 기능은 아니다.
  활성 worktreeConfig에 파일이 없는 정상 경우는 빈 scope의 query exit 1로만 구분한다.
  `--list`의 파일 부재 exit 128을 광범위하게 허용하지 않으며 권한/형식 등 다른 오류는 계속 차단한다.
- 각 worktree의 실제 top/gitdir/common-dir를 검사한다. 경로의 symlink/junction, 허용 범위 이탈,
  다른 저장소로의 `.git` redirect는 검토하지 않는다. 각 위치 검사는 존재하는 상위 경로도 확인한다.
- HEAD·symbolic branch와 등록값을 대조한다. local branch의 commit과 master 포함/병합 관계를
  로컬 Git graph에서 읽고 detached HEAD는 고정 SHA로 별도 대조한다. remote ref는 조회하지 않는다.
- `status --porcelain=v1 -z --untracked-files=normal --ignore-submodules=all`만 사용한다.
  rename 쌍·충돌·추적 변경·미추적 entry를 구분하되 파일명은 hash/집계만 보관한다.
  `normal`의 미추적 디렉터리 entry 수는 전체 파일 수가 아니다. ignored 내용·submodule 내부는 미검증이다.
  global 설정/attributes를 억제한 관측이므로 원래 사용자 Git의 autocrlf/filter 변환과 다른 dirty
  후보가 더 표시될 수 있다. 이를 실제 내용 수정·정리 필요성으로 확정하지 않는다.
- 등록 lock/prunable, 실제 Git lock, 누락·권한 거절·명령 실패·출력 초과·timeout을 분리한다.
  lock/prunable의 자유문 이유와 Git stderr는 내보내지 않는다. 개인 설정은 존재 여부 metadata만 확인한다.
- 등록 목록·HEAD/branch 및 local ref 집합을 마지막에 다시 대조한다. 달라지면 전체 snapshot을
  차단 상태로 보존한다. status 이후 파일 수정이나 중간에 변경했다 되돌린 경우까지 검출한 것은 아니다.

한도는 worktree 100개, local branch 200개, status entry 10,000개, Git stdout 1MB/호출,
stderr 64KB/호출, 호출당 3초·전체 작업 예산 120초·최대 1,000호출이다. 중단 시 프로세스 종료/pipe 회수도
한정된 대기만 사용한다. 일부 경로가 보류되면 나머지 관측을 partial로 표시하며 미검토를 clean으로 만들지 않는다.

## 결과와 검증

새 외부 증거 디렉터리만 배타 생성한다. `worktree_inventory.json`은 등록 경로/branch·SHA와
명령 ledger를 담는 private 상세이고 `summary.json`/CLI 출력은 집계·SHA·고정 오류 코드만 담는다.
분석 도구의 두 파일 SHA를 결속한다. **병합·clean은 소유권/ignored 자료/복구·캡슐 의존성이나
대체 완료를 증명하지 않으며 즉시 삭제 가능 인증은 항상 0개다.**

실제 검토는 root와 읽기 시점을 조율한 뒤 한 번 실행한다. 11/6 새 증거 위치는
`D:\chronos-data\record-rehearsals\20261106-autonomous-8c47e2a1\w13`이며 실제 결과는 해당
`summary.json`과 원래 보고서가 정본이다. 이 문서의 구현 계획만으로 실행 완료를 추정하지 않는다.
전체 소스 compile/non-live·최종 통합과 배포/동기화는 root의 새 최종 receipt를 따른다.

첫 실제 재고는 71개 중 4개만 검토되고 58개 경로 제외·9개 Git 실패로 남았으며 원래 보고서를 보존했다.
9개의 원인은 활성 worktreeConfig의 정상 파일 부재에 대한 `--list` 실패로 확인했다.
위 고정 위치/빈 설정 처리를 반영한 최종 재고는 private `w13-final`에 별도로 보관한다.
최종 결과를 첫 partial 보고서에 역기입하지 않는다. 도구만 바뀌는 후속은 운영 API/UI 재시작 대상이 아니다.

격리 시험은 disposable Git 저장소와 합성 bytes만 사용한다. 현재 원본 worktree의 index/refs는
시험으로 변경하지 않는다. ancestry·미추적/설정 존재·rename·누락·허용 경로·lock·권한/timeout·
출력/개수 한도·branch 변경·다른 Git 위치·결과 덮어쓰기 차단과 원문 미노출을 검증한다.
