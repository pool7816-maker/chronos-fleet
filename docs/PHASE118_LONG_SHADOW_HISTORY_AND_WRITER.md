# Phase 118 — 장기 shadow 이력·검증 anchor·명시 기록자

> 이 문서는 Phase 118 개발·사전 검토 당시 기록이다. 이후 결함 수정·코드 배포·실제 v10 이관·
> 차단 진단 1건 적용은 `docs/PHASE119_BOUNDED_SHADOW_ROLLOUT.md`에서 완료했다. 옛 미완료 표기를 현재로 재사용하지 않는다.

기준: 2026-10-03 KST. 별도 `codex/annex-history-writer` 개발 묶음, 배포 전.
승인된 Phase 115~117을 기능 HEAD `21cb7e7`과 배포 기록 `506640a`로 master fast-forward·
GitHub push·Drive apply/check 완료했고 세 정본 일치를 확인했다. 현재 운영 코드 배포는 Phase 117이다.
당일 배포 코드 기준 실제 공용 DB 읽기 전용 status는 v9/9·pending/issue 없음이다.
새 개발 코드 기준으로도 같은 DB는 v9/10·optional pending 10만 있고 compatible=true/issue 없음이었다.
DB 버전은 실제로 v9이며 변경하지 않았다. 이 문서는 v10 적용 승인이 아니다.

## 결과와 자료 흐름

원천 batch → 중복을 제거한 불변 record/참조 batch → checkpoint → 발행 provenance → CAS head다.
장기 이력을 한 사건씩 UNKNOWN부터 재계산하고, 별도 보관한 이전 감사 hash로 prefix를 대조한다.
지정 기록자는 같은 DB의 완료된 수집 run과 아직 유효한 lease를 확인해 원자 저장한다.
상태는 SHADOW_ONLY이며 생산 레짐/밴드/수량/주문을 바꾸지 않는다.

| 파일 | 역할 |
|---|---|
| annex_history_schema.py | 선택 migration 10의 정규화된 다섯 테이블·불변/참조/head guard |
| annex_history.py | 참조에서 원문 재구성, 순차 전체 replay, 외부 감사 pin, 동일 연결 검증 cursor, 원자 발행 |
| annex_writer.py | 동일 대상·PRIMARY·완료 run·소유자/TTL·등록 schema를 확인하는 명시 shadow 기록자 |
| audit_annex_history.py | 명시 DB의 읽기 전용 감사, 요약 receipt 출력/명시 새 파일 보관 |
| schema_migrations.py | 1~9 checksum 보존, 선택 10 추가; v9 일반 운영 호환 |
| tests/test_annex_history_writer.py | 합성/임시 DB의 장기·변조·경쟁·기록자/이관 검사 |

## 저장 형식과 용량

`annex_shadow_record/batch/checkpoint/head/publication`을 사용한다. Phase 117의 OS temp 전용
`annex_source_* / annex_state_*` prototype과 테이블·trigger 이름을 분리했다. prototype을
운영 이력으로 자동 복사·신뢰하거나 덮어쓰지 않는다. Phase 117 당시 잠정 10번을 이번 코드에서
운영용 선택 migration 10으로 구체화했으며, 기존 prototype 자체를 등록한 것은 아니다.

record는 종류와 원본 행의 content hash로 중복을 제거한다. 저장 batch에는 raw 전체를 반복하지
않고 순서가 고정된 record hash와 파생 snapshot/diagnostics/producer를 보관한다.
읽기는 참조에서 같은 raw를 복원한 뒤 `annex_sources.validate_batch`로 원본 Phase 117 batch와
측정을 재생성한다. 누락·종류/순서/열 수·원문/index hash·producer 변경은 실패로 닫는다.

모든 불변 테이블은 UPDATE/DELETE/REPLACE를 차단한다. FK OFF에서도 batch record,
checkpoint 이전 sequence/batch, publication checkpoint, head 최초/다음 연결 guard가 동작한다.
head만 이전 SHA와 sequence를 비교한 조건부 갱신을 허용한다. guard SQL 변경 시 읽기도 거절한다.

한 batch 4 MB, 최대 19,002개 record, schema/event 상한 100,000개다. 100,000개 실측 성능을
인증한 것은 아니다. 전체 replay는 checkpoint cursor를 순회하고 한 batch씩 복원해 검증하며,
전체 payload 목록이나 무제한 batch cache를 쌓지 않는다. 감사 receipt의 byte 수는 UTF-8
논리 payload 합계이며 실제 디스크 점유/최대 RAM 측정값이 아니다.

501개 품질 차단 합성 사건에서 재현 batch 합계가 기존 근거 캡처의 8 MB를 넘는 경우를 검증했다.
정규화 event 저장 합계는 그 이하이고 동일 record를 재사용했다. 이는 장기 저장/replay 계약의
검사이며 실제 501일 관측·건전한 장기 원천·OOS 증거가 아니다. 전체 record 저장량은 event byte
합계에 포함하지 않는다. 실제 장기 데이터/디스크/처리시간 측정은 후속이다.

## anchor와 신뢰 경계

전체 감사는 source부터 각 상태를 UNKNOWN에서 재계산한다. receipt에는 규칙/producer,
sequence, checkpoint/batch, publication까지 포함한 누적 prefix SHA와 논리 byte 수가 남는다.
caller가 이전의 신뢰된 감사에서 별도로 보관한 `sequence/sha256` pin을 전달하면 그 위치의
receipt를 대조한다. pin 이후의 확장은 허용하고 절단·재작성은 거절한다. pin을 쓰더라도
그 이전 모든 사건을 재검증한다. DB 안의 자기 hash를 자동으로 읽어 trust anchor로 삼지 않는다.

`VerifiedCursor`는 실제 같은 SQLite connection에서 완료한 전체 감사로만 발급한다.
직렬화된 receipt/dict나 다른 connection은 검증 권한으로 사용할 수 없다. 동일한 producer,
정확한 schema와 head, local total_changes/data_version/schema_version이 유지된 경우에만
검증한 prefix를 재사용한다. 자기 발행의 성공 commit만 누적 receipt를 확장하며 전체 감사와
동일 hash를 얻는다. 다른 연결의 쓰기, 같은 연결의 별도 쓰기/rollback, schema/producer 변화는
토큰을 폐기하고 명시 전체 감사를 요구한다. 조용히 초기화하거나 이전 상태를 재봉인하지 않는다.

commit 직후 다른 연결이 쓰면 토큰을 갱신하지 않는다. optional cache 갱신 실패를 성공 저장의
rollback이라고 반환하지 않는다. 실패 transaction은 cursor를 확장하지 않으며 local change
counter가 변했으면 재검증해야 한다. 현재 endpoint pin만 cursor와 직접 대조하며, 다른 이전
pin의 추가 인증은 전체 감사로 수행한다.

이 capability는 신뢰된 Python 실행과 정상 SQLite 연결/변경 카운터의 경계다. 임의의 Python
코드·관리자 메모리/파일 조작을 막는 cryptographic credential이 아니다. receipt의 원천 hash와
자기 봉인된 기록자 이름은 공개 원천 진위·과거 공표/vintage·외부 역사 인증을 만들지 않는다.
프로세스 재시작 후 자동 복원되는 durable 신뢰 anchor/producer 변환은 아직 구현하지 않았다.

## 기록자·lease·이관 경계

`publish_shadow`는 호출자가 이미 보유한 `collect_lease.LeaseToken`을 요구한다. 자체적으로
lease를 취득하거나 새 connection·DDL·수집·백필을 실행하지 않는다. 자체 BEGIN IMMEDIATE에서
처음과 commit 직전에 다음 조건을 확인한다.

- resolve된 운영 대상과 열린 main DB 경로가 같고 추가 attached DB가 없음.
- 기존 PRIMARY/read-only 계약을 통과한 현재 host와 token host/pid가 일치.
- migration 10이 정본 name/checksum으로 적용됐고 전체 적용 schema가 compatible.
- 같은 DB의 lease owner/run/source/acquired_at가 token과 일치, heartbeat가 미래가 아니며 TTL 미만.
- 최신 finished collection run이 token run이고 source/host/pid/db_path/lease_status도 같은 기록자임.
- run 시작/종료·cutoff·현재 시각이 aware이고 순서/현재 materialization 일자가 맞음.
- 원천 fingerprint/이전 head가 후보와 같고 같은 producer로 재생성한 checkpoint가 일치.

모두 만족하면 source/batch/checkpoint/publication/head를 함께 commit한다. head/source drift,
후보 변조, lease 만료/소유권 상실, schema 오류는 전부 rollback이다. 같은 후보 재시도는 추가
행/sequence 없이 기존 checkpoint를 반환한다. local-dev 예외는 OS temp의 test source만 허용한다.
실제 shared PC 계약은 OS temp 안에 만든 격리 `chronos-fleet-db` 경로에서도 검사했다.

publication은 checkpoint/batch와 당시 owner/host/pid/run/source/acquired/published 시각을
불변 보존하며 scope=SHADOW_ONLY, production_connected=false, execution_authority=false다.
core 품질이 막힌 진단도 완료 run에 근거해 저장할 수 있다. 품질 차단이 Red나 생산 정상이라는
뜻은 아니다. 계좌 발행 실패와 원천 품질의 분리는 기존 adapter 계약을 따른다.

선택 migration 10은 코드만 등록했다. v9에는 optional pending 10으로 표시되고 일반 운영은
호환이다. 앱/MCP 로드에서는 이관하지 않는다. 기존 1~9 checksum을 배포 정본과 대조했으며
임시 v9→10에서 기존 migration 행을 보존하고 새 다섯 테이블이 빈 상태인 것을 확인했다.
DDL 중간 실패는 metadata/DDL 전체 rollback이다. 실제 공유 DB의 백업/이관/내용 대조는 하지 않았다.
과거 Phase 111/113의 DB 승인으로 이번 v10을 적용하지 않는다.

## 실제 연결과 다음 작업

현재 `collect_all`은 본문 종료 후 finally에서 run 원장을 완료한 뒤 lease를 반환한다.
shadow 기록자는 이 완료 원장 이후·같은 lease 안에서 호출해야 한다. 이번에는 API 경계를
구현했으며 자동 수집 hook, seed 화면/명령, 실제 shadow 초기화/발행은 연결/실행하지 않았다.
직접 자료를 읽는 감사 CLI는 default DB를 자동 선택하지 않으며 명시 path에서 mode=ro/query_only
한 transaction을 사용한다. 기본값은 요약 receipt 출력이며 `--write-receipt`는 명시 새 파일만
만들고 기존 파일을 덮어쓰지 않는다. 원천 raw를 요약 output으로 내보내지 않는다.

Phase 117의 prototype packet/plan/evidence 참조는 그 범위에서 유지된다. v10 장기 원장을
기존 자동 consumer에 연결한 것으로 간주하지 않는다. 8 MB 근거 readset 제한을 늘리거나
전체 장기 이력을 패킷에 복사하지 않았다. 다음 묶음에서 같은 snapshot의 장기 검증 receipt와
현재 source/checkpoint 참조, compact evidence 및 생산 경로 차이를 명시적으로 결속해야 한다.

권장 순서:

1. 이 Phase 118 개발 결과의 코드 배포.
2. 별도 승인된 실제 v9→10 백업/명시 이관·기존 테이블 내용/metadata·빈 신규 테이블 대조.
3. NFCI/Indeed 신선도 기준과 원천 관측/meta/가격 공백 처리·초기화 근거 확정. 14일 합성 가정을
   생산 정책으로 올리지 않음. 원래 공표/vintage·과거 naive 시각을 추정 생성하지 않음.
4. 완료 run/lease 경계의 명시 seed/shadow 발행과 현재 생산 차이 비교, v10 장기 packet/plan/
   compact evidence 읽기 연결을 임시 자료부터 검증. 실제 기록/수집은 필요한 승인 이후.
5. 검토된 초기화·shadow 증거로 최종 regime 원자 발행/consumer를 연결하고 별도 승인 뒤
   지속/해제 생산 모드 활성화. UNSET/FULLY_LIVE/자동 주문은 해당 승인으로 바꾸지 않음.

## 검증

새 집중 검사 52개 통과. 전체 Python compile 384개 통과. 최종 전체
`pytest -m "not live_api" -q`는 2,436 passed / 17 deselected로 통과했다(247.49초). 사용자 판단·실제 checkpoint·수집·외부 AI·유료 API·
주문·공용 DB 이관·실행 중 앱/MCP 코드 로드·기존 종결 상담 시험은 이번 검증에 포함하지 않았다.


## 추가 적용 검토 — 2026-10-03

실제 DB 메모리 복제에서 v10 이관과 첫 shadow의 기존 41개 내용/구조/1~9 이력 보존·replay를 확인했다.
그러나 run 시작→lease 획득 순서와 writer 조건의 충돌을 재현했다. 현재 실제 자료도 shadow
BLOCKED_DATA이며 hook/장기 lock·heartbeat 결합은 미검증이다. shadow 운영은 이 보완 전 보류한다.
실제 코드/DB/수집은 변경하지 않았다. 상세 `docs/PHASE118_APPLICATION_READINESS_REVIEW.md`.
