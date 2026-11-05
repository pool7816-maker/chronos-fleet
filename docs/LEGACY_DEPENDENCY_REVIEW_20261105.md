# W13 — 재현 가능한 정적 의존성 검토

기존 [1차 재고](LEGACY_DEPENDENCY_INVENTORY_20261030.md)의 `rg` 결과를 삭제 허가로 해석하지 않고,
현재 선택 소스의 AST·문자열·실행 진입점·복구/frozen 경계를 다시 검토하는 도구를 추가했다.
`legacy_dependency_review.py`는 전달된 bytes만 분석하고 `inspect_legacy_dependencies.py`가 명시한
저장소의 **Git 추적 텍스트 파일**만 읽는다. 대상 소스 import/exec, 앱 로드, DB/설정 열기,
네트워크·예약/설치 변경·복구·삭제·이동은 하지 않는다.

## 분석 범위

- Python AST의 직접 import와 함수/클래스 내부 import, 상대 import와 존재하는 package initializer를
  구분한다. 조건 분기와 실행 여부를 증명하지 않으며 존재하는 후보를 보수적으로 포함한다.
- `importlib.import_module`/`__import__`의 literal 후보와 해석할 수 없는 동적 호출·파일 로더·
  문자열 평가를 나눈다. 별칭 shadowing·일반 데이터 흐름·동적 생성 경로는 해결하지 않는다.
- 대상 파일의 경로·모듈·basename과 `legacy_v5` 역사 표식을 찾되 원문 문자열은 결과에 넣지 않는다.
  문서/시험/설치·예약 소스/복구·보관 소스/셸 진입점의 출처를 표시한다. 분류는 파일명에 따른
  읽기 맥락이며 실제 설치·예약·런타임 소비의 인증이 아니다. basename과 문서 일치는 후보다.
- 두 frozen provider의 단일 literal `SEEDS`와 정적 import 그래프에서 현재 closure를 투영한다.
  파일 집합과 LF 정규화 SHA를 결속하지만 원래 runtime을 호출하지 않는다. 옛 capsule의 내용·
  source-at-capture·외부 pin·역사 복원 또는 실제 실행 결과를 인증하지 않는다.
- 원하면 `--manifest JSON_PATH FILE_SHA256`으로 독립 SHA를 지정한 frozen manifest metadata만
  선택할 수 있다. wrapper/payload hash·상대 파일명·member hash를 검사하고 해당 소스 파일은
  열지 않는다. DB/인증/토큰·private 원문이나 kit의 복원 검증은 지원하지 않는다.

추적 경로 수 2,000, 파일당 2MB, 전체 선택 bytes 40MB, 파일당 AST node 200,000,
결과 evidence 100,000, 선택 대상 100, 선택 manifest 16개/개당 2MB, 보고서 20MB로 제한한다.
Git 읽기는 호출당 10초다. 읽기 전후 HEAD·추적 경로 목록·선택 파일 bytes가 다르면 보고서를 만들지 않는다.
보고서에는 원본 bytes SHA와 LF SHA·분석 도구 SHA를 넣는다. 새 외부 출력 디렉터리만 배타 생성하며
기존 결과를 덮어쓰거나 삭제하지 않는다. 오류는 원문/비밀이 없는 코드로 반환한다.

## 실제 중간 재고

개인 증거는 `D:\chronos-data\record-rehearsals\20261105-autonomous-independent-6d8a52f1\w13`의
`dependency_review.json`과 `summary.json`이다. 2026-11-05 19:34 KST,
HEAD `1974ffaf39f68664c9af92aebf829bb87fa2f6ae`에서 추적 경로 887개 중 허용된 텍스트 소스
857개/8,979,688 bytes를 읽었다. 이 시점 다른 독립 작업의 **미추적 신규 파일은 포함하지 않는다**.
root의 최종 stage/commit 뒤 통합 소스 전체와 동일한 snapshot이라고 부르지 않는다.

선택 소스 SHA는 `3ffe2c96406b7cdc3c67226d526cc333a9bf0844584cdd0783ebbda605d588a2`,
보고서 SHA는 `d5c60ea6496deb67faf4bebfdc6f5cb27f1f09593db5dbd966e45e95b5b45cf4`다.
21개 대상에서 원문 없는 evidence 300개를 얻었다. 두 현재 정적 closure는 66/76개 파일이며
두 registry와 `source_imports.py`를 함께 포함한다. 이는 과거 보관본의 closure 검증 결과가 아니다.

`advisor/providers`의 진단/시험 import, `legacy_cash_rules`의 현재 직접 소비와
`link_legacy_cash`/정비 도구의 시험·문자열 진입점, 네 수동 지표 폼과 옛 페이지의
시험/문서 참조, backup/recovery/registry 직접 소비를 보존한다.
동적 literal의 선택 소스 밖 module 후보와 시험의 문자열 평가도 불명 evidence로 남긴다.
이번 실행은 private manifest를 선택하지 않았고 capsule/옛 worktree/설치 설정을 열지 않았다.

## 검증과 다음 선택

격리 시험은 지역/상대 import·package init, 동적 별칭/미해석 경로, 원문 미노출,
셸·설치/복구·역사 참조, 0참조/누락·parse 실패·중복 module, frozen SEEDS/변경,
선택 manifest의 pin/중복 키/변조·경로 이탈, 크기/수 제한, byte 변경, 추적 파일 한정 읽기,
동시 변경·hard link·기존 결과 덮어쓰기 차단을 다룬다. source 전체 compile/non-live와
최종 통합/배포 여부는 root가 생성하는 최종 receipt를 따른다.

다음은 정확히 선택한 삭제 후보별 대체 완료·소유권, 현재 CLI/설치/복구 소비,
필요한 private metadata와 옛 source-at-capture/역사 복원 의존성을 검토하는 일이다.
선택되지 않은 private 자료를 자동 순회하지 않는다. W04 공급/자동 소비가 끝나지 않은 네 폼을
이 검토로 제거할 수 없다. **참조 0도 삭제 허가가 아니며 즉시 삭제 가능 인증은 계속 0개다.**
