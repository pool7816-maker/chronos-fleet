# Phase 119 — 결함 수정·운영 연결·좁은 shadow 적용

기준: 2026-10-03 KST. 사용자 승인 순서: 결함/연결 검증 → 코드 배포 → 백업/DB 9→10 → 좁은 shadow.
이 문서의 개발 설명 자체가 향후 수집·생산 상태 전환·주문 승인으로 이어지지 않는다.
승인 적용을 완료했고 아래 운영 기록에 실제 결과를 남겼다. Phase 118 사전 검토는 당시 결과로 보존한다.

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

2026-10-03 21:11~21:12 KST에 아래 순서로 완료했다.

1. 기능 HEAD `4a514faac0da06a627812a68ae8ecadfa7804863`을 master fast-forward·GitHub push·
   Drive apply/check로 배포했다. Phase 118 장기 원장/선택 migration과 Phase 119 수정이 함께 포함됐다.
2. PRIMARY·운영 앱/MCP/수집 프로세스 없음·lease 0·sidecar 없음·다음 예약 10/04 09:00을
   새로 확인했다. 예약 `ChronosFleet_Collect`를 일시 비활성화하고 status→plan→apply로 이관했다.
3. 백업/실제 DB의 기존 41개 테이블 모든 행의 순서 독립 hash/개수, 기존 schema 객체 전체,
   migration 1~9 전체 행을 대조해 보존을 확인했다. 이관 직후 새 다섯 테이블은 0행이었다.
   실제 DB는 v10/10·pending/issue 없음, 백업/이관 전후 실제 DB integrity OK다.
4. 새 수집 없이 실제 원천 SHA를 preview와 대조한 후 별도 진단 사건/유효 lease로 1건 저장했다.
   과거 naive run 문자열을 수정하지 않았다. 기존 41개 내용/schema/이관 metadata는 적용 후에도 동일하다.
5. checkpoint/batch/publication/head 각 1행, 원천 중복 제거 record 2,884행이다.
   cutoff `2026-10-03T21:11:48.369139+09:00`, `BLOCKED_DATA`, production_connected=false,
   execution_authority=false. 전체 replay와 발행 receipt가 동일하고 별도 보관 pin 대조도 통과했다.
6. lease 0·journal/wal/shm 없음, 예약 Enabled=true/Ready로 복구했고 마지막 실행/결과는
   여전히 10/03 15:00:01/0, 다음 예약은 10/04 09:00이다. 새 외부 수집은 실행하지 않았다.

이관 백업: `G:\내 드라이브\chronos-fleet-db\backups\chronos_20261003_211143.db`.
별도 보존 v9 복구점: `G:\내 드라이브\chronos-fleet-db\migration_archives\phase119_v9_20261003_211141.db`.
진단 직전 v10/0행 백업: `G:\내 드라이브\chronos-fleet-db\backups\chronos_20261003_211147.db`.
기존 keep=60으로 정리될 가장 오래된 두 파일도 migration_archives에 해시 대조 후 보존했다.
진단 작업 전체(사전 preview·백업·lease/발행/해제 포함)는 약 1.39초였다. write lock만의 시간이 아니다.
로컬 비공개 운영 결과: `D:\chronos-fleet\logs\phase119_rollout\20261003_211141_result.json`.
개별 원문 행을 외부로 export하지 않았고 위 로그에는 요약/감사 hash만 남긴다.

외부 감사 pin은 이 기록과 별도 로컬 로그에 보관한다. DB에서 자기 hash를 읽어 자동으로 신뢰하지 않는다.

```json
{"sequence":1,"sha256":"87d31aee7f84ee5567f7cad154ee85cd0935721ab33253d3c6dcc2c360bf6511"}
```

## 현재 차단과 실제 남은 작업

실제 저장 snapshot의 8개 신호 품질은 모두 FAILED다. 최신 run의 naive 시각,
관측/meta/가격 lineage 결손·비세션 관측, NFCI/Indeed 주간 신선도 기준 UNSET이 진단에 남는다.
이는 현재 생산 시장 색상이나 전체 health 판정이 아니다. 초기 진단 1건을 유효한 시장 seed로 부르지 않는다.

- 다음 자연 예약 run에서 aware 시각/lineage를 읽기 확인하고 품질 차단 원인을 분리한다.
  과거 시각/관측일 보정은 하지 않는다. NFCI/Indeed의 실제 신선도 정책은 정본/자료 검토와 결정이 필요하다.
- 읽기 전용 생산 판단과 shadow의 차이 비교, v10 장기 참조/compact evidence와 packet/plan 소비자 연결.
  명시 완료 hook은 구현됐지만 기본 자동 기록은 OFF다. 지속 기록 선택은 후속 운영 범위다.
- 실제 근거가 충분한 UNKNOWN 초기화/지속·해제 확인, 장기 디스크/성능·영속 anchor/producer 전환,
  실제 OOS는 미검증이다. Drive 클라우드 동기화 완료·다른 PC 상태·새 앱/상담 UI 로드는 인증하지 않았다.
- 생산 latch/regime 활성화는 이후 증거/consumer 검증과 별도 승인을 거친다. 자동 주문 OFF를 유지한다.
