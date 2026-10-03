# Phase 119 — 결함 수정·운영 연결·좁은 shadow 적용

기준: 2026-10-03 KST. 사용자 승인 순서: 결함/연결 검증 → 코드 배포 → 백업/DB 9→10 → 좁은 shadow.
이 문서의 개발 설명 자체가 향후 수집·생산 상태 전환·주문 승인으로 이어지지 않는다.
실제 적용 결과는 아래 운영 기록에 실행 후 추가한다. Phase 118 사전 검토는 당시 결과로 보존한다.

## 구현

- 정상 시도 시작 ≤ lease 획득 ≤ 수집 완료 ≤ 판단 cutoff ≤ 현재 시각을 확인한다.
  초 경계·lease 대기/역순/미래/만료를 검사하며 과거 시각을 보정하지 않는다.
- `collect_all(..., shadow=True)`를 명시 선택하면 완료 run log 저장 후 같은 lease 안에서
  발행한다. 기본 False이며 앱/CLI/예약 호출자의 현재 설정을 자동 변경하지 않는다.
  선택 shadow 실패는 결과의 `annex_shadow.status=DEFERRED`로 분리하고 기존 수집 결과/원장을 보존한다.
  치명 수집 예외에는 hook을 실행하지 않는다. 원장의 run ID/host/pid/시간/lease provenance를 검증한다.
- `annex_shadow_runtime.py`: 전체 replay와 후보 생성을 읽기 transaction에서 수행한다.
  같은 연결의 VerifiedCursor로 쓰기 직전 schema/head/source/producer 변경을 거절한다.
  읽기 8초·쓰기 3초·lock 대기 250ms, Python 시한/SQLite progress interrupt를 함께 사용한다.
  시한 초과/heartbeat에 의한 stale/경쟁은 보류한다. 오래된 prefix 재사용·무제한 재시도는 없다.
  100,000개 이력의 운영 성능 인증은 아니며 길어진 이력은 한도를 넘어 보류될 수 있다.
- `apply_annex_shadow.py`: 기본 읽기 preview, `--apply --expected-source-sha256 <preview 값>`에서만
  PRIMARY/schema/원천 대조·백업·독점 lease를 거쳐 초기 BLOCKED_DATA 진단 1건을 저장한다.
  기존 수집 run ID와 다른 `shadow-diagnostic-*` 사건을 사용하고 publication에는 원래
  source_run_id도 따로 남긴다. 과거 수집 run을 새 lease 소유자로 가장하지 않는다.
  cutoff는 실제 진단 시각이며 naive 과거 시각/미달 품질을 그대로 보존한다.
  이미 head가 있거나 건강한 상태를 이 경로로 초기화하려 하면 거절한다. 수집/네트워크/DDL은 없다.
- v10 이력 저장과 감사만 연결된다. Phase 117 prototype 기반 packet/evidence의 장기 이력 전환,
  현재 생산 비교 화면/리포트, 최종 생산 latch/regime 연결은 별도 후속이다.

## 검증 범위

등록된 임시 DB와 실제 collect lease로 정상 시간 순서, 끝난 run/같은 lease hook, 선택 실패의
수집 원장 보존, 감사가 write lock 밖에서 실행됨, heartbeat 경쟁/stale cursor,
쓰기 시한/SQLite interruption 전체 rollback, 기본 preview 무쓰기, 진단/원천 run 분리를 확인한다.
합성 데이터의 주간 14일 기준은 테스트 가정이며 운영 NFCI/Indeed 정책에 반영하지 않는다.
기존 Phase 118의 501 사건/8MB 초과 streaming replay와 migration 1~9 checksum 보존 검사를 유지한다.

전체 Python compile 387개·비-live 2,458 passed / 17 deselected(257.01초),
관련 focused 검사 74개(기존 52+신규 22)가 통과했다.

## 운영 기록

실제 배포/이관/1건 적용 결과는 실행 후 기록한다. 현재 개발 검증 중이다.
