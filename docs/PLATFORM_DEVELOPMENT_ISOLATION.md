# 개발·운영 DB 격리 (W01)

2026-10-20 · 운영 DB/설정/예약/서버 활성화를 변경하지 않는 개발 보호다.

## 차단 원인과 적용 범위

설치 설정이 있으면 database.require_database_target은 테스트가 바꾼 DB_PATH보다 설치 경로를 우선한다.
이는 올바른 운영 계약이다. 테스트 편의를 위해 그 우선순위를 뒤집지 않는다.
대신 별도 미설정 개발 worktree에서 시험하고, 테스트 수집 전 설치 설정/환경을 차단한다.
기존 시험이 운영 DB를 수정했다는 관측 증거는 없다. 이번에는 잘못된 경로의 연결 가능성을 예방했다.

- development_safety.preflight: chronos.local.json이 있으면 schema/역할에 관계없이 거절한다.
  읽을 수 없는 링크/설정도 통과시키지 않는다. 운영 설정을 지우라는 의미가 아니다.
- 비어 있지 않은 CHRONOS_* 환경을 상속하면 거절한다. 별도 깨끗한 개발 프로세스를 사용한다.
  원래 사용자/시스템 환경을 자동 삭제하거나 운영 인증을 복사하지 않는다.
- validate_development는 pinned Python requirements 누락/버전 차이를 compile/pytest 전에 분류한다.
  자동 설치·네트워크·외부 AI 호출·실패 후 전체 검증 자동 재시도는 없다.
- tests/conftest는 test module import 전에 같은 preflight와 SQLite sandbox를 설치한다.
  일반 pytest 직접 실행에도 적용한다. 설치 profile은 개별 임시 fixture에서만 생성한다.
- 기본 DB alias/Drive 후보/local fallback은 시험별 미생성 임시 대상으로 격리한다.
  temp_db는 init/migration 전 최종 resolved path가 자신이 만든 DB인지 확인한다.
- SQLite audit hook은 일반 경로/file URI의 temp 밖 연결을 차단한다. symlink의 실제 대상을 확인한다.
  ATTACH도 연결 authorizer와 함께 검증하며 앱 authorizer를 유지한다. 바인딩된 ATTACH 파일명은
  SQLite가 검증 시 제공하지 않아 거절한다. 격리 fixture의 ATTACH는 escape한 literal 경로를 쓴다.
- 시스템 temp를 거절하는 저장소 계약 시험은 새 빈 sibling fixture 디렉터리 하나만 scope 안에서 허용한다.
  checkout ROOT를 속이거나 상위 디렉터리 전체를 허용하지 않는다.

이 장치는 신뢰된 Python 시험의 실수 방지다. 악의적 코드/임의 native SQLite/자식 프로그램·외부 계정까지
OS 차원으로 격리하는 sandbox는 아니다. 운영의 제한 계정/ACL·비밀 분리는 별도 계약을 계속 따른다.
운영 파일을 test temp 안에 배치하거나 hardlink로 끌어오는 설치는 지원하지 않는다.

## 실행과 증거

개발 worktree에서 본체의 검증된 venv Python으로 실행한다. 아래 경로의 WORKTREE는 실제 생성 경로다.

```powershell
Set-Location WORKTREE
& D:\chronos-system\chronos-fleet\venv\Scripts\python.exe -B -X utf8 validate_development.py --preflight
& D:\chronos-system\chronos-fleet\venv\Scripts\python.exe -B -X utf8 validate_development.py --run focused tests/test_development_safety.py
& D:\chronos-system\chronos-fleet\venv\Scripts\python.exe -B -X utf8 validate_development.py --run full
```

운영 host profile/인증/DB를 복사해서 receipt를 맞추지 않는다. private server config의 hash가 다른 경우
소스 검증과 운영 RO preflight를 각각 증거로 남긴다. source receipt를 운영 권한 증명으로 사용하지 않는다.
check-receipt는 valid_source_receipt와 installation_settings_match/isolation_matches를 따로 표시한다.
운영 private 설정이 다르면 소스 검증이 일치해도 valid_full_receipt는 false다. 설정을 복사하거나
전체 시험을 운영 checkout에서 다시 돌려 이 차이를 지우지 않는다.
focused와 full은 실제 변경 영향에 따라 선택한다([CHRONOS_DEV_PRINCIPLES.md](CHRONOS_DEV_PRINCIPLES.md)). full은 전체 Python compile + pytest -m "not live_api"이며, 전체 회귀가 필요한 변경에서 마지막 소스/문서를 고정한 뒤 한 번 실행한다.
개인 PYTEST_ADDOPTS를 자식에서 제거하고 실행별 외부 OS temp와 TMP/TEMP를 일치시킨다.
이 경로는 이전 연구 temp guard의 제약을 유지한다. repo/logs 안으로 임시 DB를 되돌리지 않는다.

v2 receipt는 소스/설치·server 설정 hash, 환경/패키지/날짜, 격리 profile, 의존성 사전점검,
compile·pytest 결과/로그 hash를 결속한다. 기존 v1 receipt는 보존하되 새 full로 재사용하지 않는다.
check-receipt는 같은 소스·환경·개인 설정·로그의 full receipt를 검증하는 도구이며, focused 결과는 전체 회귀 검증과 구분해 기록한다.
날짜/환경/설정이 바뀌면 일치하지 않을 수 있다. 운영 확인과 코드 시험의 증거를 섞어 통과로 표시하지 않는다.

| 실패 | 다음 조치 |
|---|---|
| INSTALLED_PROFILE / AMBIENT_CHRONOS_ENV | 미설정 별도 worktree/프로세스 확인. 운영 profile 삭제 금지 |
| DEPENDENCY | 누락/버전 차이 확인. 동의 없는 설치나 같은 전체 시험 반복 금지 |
| TEMP/권한·경로 | 단일 실패 로그와 해당 fixture만 확인. 운영 경로로 우회 금지 |
| assertion 실패 | 관련 focused로 원인 수정 후 변경 영향에 맞는 검증(필요 시 최종 소스 고정·full) |
| 외부 인증/API | non-live 시험에서 실제 호출하지 않음. 외부 환경 상태와 코드 결함 구분 |

실패한 receipt/로그는 보존한다. 범위를 줄여 원인을 확인하고 변경된 최종 소스에 필요한 검증만 수행한다.
입력 보존·후속 command/schema 설계는 PLATFORM_INPUT_PORTING.md를 따른다.
