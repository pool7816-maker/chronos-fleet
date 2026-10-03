# Phase 118 — 실제 DB 확장·shadow 적용 전 검토

> 이 문서는 Phase 118 개발·사전 검토 당시 기록이다. 이후 결함 수정·코드 배포·실제 v10 이관·
> 차단 진단 1건 적용은 `docs/PHASE119_BOUNDED_SHADOW_ROLLOUT.md`에서 완료했다. 옛 미완료 표기를 현재로 재사용하지 않는다.

기준: 2026-10-03 20:31~20:37 KST. 사용자 요청은 영향/실제 적용 가능성 확인이다.
실제 DB 이관·shadow 저장·수집·설정/예약 변경·코드 배포는 실행하지 않았다.
검토 대상 개발 코드 f73d924, 현재 승인 배포 정본 506640a(Phase 117), 실제 DB v9다.

## 판정

DB v9→10 확장은 실제 DB의 메모리 복제 리허설을 통과했다. 새 코드 배포/구 프로세스 종료·
백업/예약 쓰기 중지·명시 이관/내용 대조 조건으로 적용할 수 있다. shadow 운영은 아직 보류한다.
정상 수집을 거절하는 writer 시간 순서 결함을 새로 재현했고, 실제 자료 품질/초기화·
완료 run/같은 lease 안의 hook·장기 잠금/heartbeat 확인이 남는다. 생산 latch 전환도 미승인이다.

## 실제 자료를 사용한 격리 리허설

공용 DB를 mode=ro/query_only로 열어 SQLite backup API로 메모리에만 복제했다.
복제본에 migration 10과 해당 metadata 행을 적용했다. 개인 DB/원문을 파일로 export하거나
외부 AI에 전송하지 않았다. stdout에는 요약·품질/진단만 출력했다.

- 기존 41개 테이블(변경 대상 schema_migrations 제외)의 모든 행을 순서 독립 hash/개수로 대조: 일치.
- 기존 schema 객체의 type/table/SQL: 모두 보존.
- 기존 schema_migrations 1~9의 전체 행: 보존.
- 새 annex_shadow_* 다섯 테이블: 0행.
- 복제본 이관 전후 integrity: OK, 새 코드 schema status v10/10·pending/issue 없음.
- 같은 실제 자료의 복제본에서 shadow 1개 저장·전체 replay: 일치, 기존 41개 내용/1~9 행 보존·integrity OK.
- production_connected=false, execution_authority=false. 실제 공용 DB의 shadow 행은 생성하지 않음.

메모리 DDL은 약 1 ms, 실제 자료 후보는 약 41 ms, 첫 shadow 발행+감사는 약 151 ms였다.
이는 메모리/한 사건의 측정이며 Drive 디스크·클라우드 동기화·장기 이력/부하 시간을 인증하지 않는다.
첫 리허설에서는 integrity_check가 초기화한 빈 SQLite TEMP schema 때문에 strict 임시 연결
guard가 거절했다. 무결성 검사는 별도 연결에서 수행하고 fresh main-only 연결로 리허설을 완료했다.

## 영향과 적용 조건

| 구분 | 실제 영향/확인 |
|---|---|
| DB 확장 | 새 다섯 테이블·관련 index/trigger·migration 10 행 추가. 기존 거래/현금/가격/일지/세금/상태 원장 변경 없음이 복제본에서 확인됨 |
| 구 코드 | 배포된 1~9 registry로 같은 v10 복제본을 읽으면 unknown applied migration: 10으로 compatible=false. 구 앱/MCP/수집 프로세스를 남기면 조회·계산/수집 진입이 막힐 수 있음 |
| shadow 저장 | 새 원장과 DB/백업/Drive 자료량 증가, SQLite 쓰기 잠금 사용. 기존 생산 상태/계획/밴드/주문에 자동 반영되지 않음 |
| 생산 지속/해제 연결 | 현재 미연결. 이후 활성화는 상태 체류·Green/Red·기어/성장/현금 판단에 영향을 줄 수 있어 별도 검토/승인 필요 |
| 백업 | 현재 backup 60개. 이관 도구의 기존 keep=60 계약은 새 백업 생성 후 가장 오래된 백업을 정리할 수 있음. 중요 이전 복구점의 별도 보존 필요성을 이관 전에 확인 |

20:37 읽기에서 이 PC PRIMARY=true, collect_lease 0행, 실제 적용 버전 9, shadow 테이블 0개였다.
예약 ChronosFleet_Collect는 Enabled=true/Ready, 마지막 15:00 실행 결과 0, 다음 예약 10/04 09:00이었다.
검사 시 일치하는 Python/앱/MCP 프로세스는 열거되지 않았다. 이 시점 결과를 향후 이관 창의
정지 확인으로 재사용하지 않는다. DB 약 17.3 MiB, journal/wal/shm 없음이었다.
Drive 클라우드 동기화 완료·다른 PC 상태는 이번에 검증하지 않았다.

## 새로 재현한 결함 — shadow 운영 전 수정 필요

collect_all은 collection_run.started_at를 기록한 뒤 collection_lease를 취득한다.
그러나 annex_writer._writer_guard는 lease.acquired_at <= run.started_at를 요구한다.
초가 넘어가거나 lease 대기가 생기면 정상 run도 ANNEX_WRITER_RUN_UNFINISHED_OR_FUTURE로 거절된다.

정본 schema가 적용된 완전 격리 test DB에서 정상 시작 09:00:00 → lease 획득 09:00:01 →
완료 09:01:00을 재현했다. 다른 기록자/run/schema/source 조건은 맞았지만 같은 오류로 거절됐고
shadow 행은 0개였다. 이전 2,436개 회귀 통과는 이 경우를 검증한 결과가 아니다.

수정 방향은 시도 시작과 lease 획득/실제 수집 시작의 의미를 정합시키는 것이다.
현 수집 계약에 맞는 시간 순서를 비교하거나 실제 실행 시작 시각을 명시 분리해야 한다.
시간을 추정 보정하거나 임의 유예 초를 넣어 숨기지 않는다. 초 경계·lease 대기·만료·완료 이전
획득·역순·미래 시각 회귀를 추가하고 전체 검사 후 실제 shadow를 적용한다. 이번 검토에서는 코드를 수정하지 않았다.

## 현재 원천으로는 shadow 판단 미준비

20:31 복제 snapshot의 최신 run은 10/03 15:00:05~15:02:28, degraded, missing_keys=[]이며
두 시각 모두 timezone이 없는 문자열이었다. 소비 범위는 지표 1,678/meta 1,001/QQQ 가격 176/run 1/stage 27행.
strict adapter는 8개 신호 모두 FAILED, shadow 상태 BLOCKED_DATA를 반환했다.
이는 생산 시장 색상·health 판정이 아니다.

원천 관측/meta/가격 기준일 결손과 일일 비세션 관측, NFCI/Indeed 신선도 기준 UNSET도 남아 있다.
새로 배포된 수집기는 앞으로 aware 시각을 기록하도록 수정돼 있지만 최신 run은 그 배포 전 자료다.
다음 정상 예약 run의 실제 aware 형식을 확인해야 한다. 과거 문자열을 KST로 추정 수정하지 않는다.

DB 확장만으로 초기 상태가 확정되거나 자동 shadow가 발행되지 않는다. 현재 collect_all hook은
미연결이고 publish_shadow는 완료한 바로 그 run·host/pid·아직 보유 중인 lease를 요구한다.
과거 run에 새 임의 lease를 붙여 현재 운영 shadow로 만들 수 없다. 진단 저장과 유효한 판단
초기화를 분리하며 UNKNOWN에서 충분한 발동/해제 근거가 있는 신호만 확정해야 한다.

## 장기 잠금·후속 검증

shadow의 BEGIN IMMEDIATE 안에서 전체 이력을 다시 감사하면 heartbeat의 별도 쓰기 연결과
충돌할 수 있다. 격리 DB에서도 다른 BEGIN IMMEDIATE는 database is locked로 거절됐다.
현재 연결 대기 30초, heartbeat 간격 최대 60초다. 기존 guard는 heartbeat 오류를 수집 실패로
전파하므로 장기 shadow 검사 실패가 기존 수집의 완료 상태를 오염시키지 않도록 연결해야 한다.

전체 검증을 쓰기 잠금 밖에서 수행하고 같은 연결의 VerifiedCursor를 재대조/짧게 발행하는
경계, stale cursor 재검증/재시도, 독립 shadow 실패 표시, heartbeat 경쟁을 실제 크기의 장기
표본에서 검증해야 한다. 이전 501개 합성 용량 검사는 이 전체 운영 결합을 인증하지 않는다.
새 producer가 이전 이력을 거절하는 계약도 있으므로 코드/규칙 업데이트 시 명시 전환 설계가 필요하다.

현재 안전한 순서는 시간 순서 결함 수정·hook/잠금 검사 → 코드 배포/프로세스 갱신 →
승인 백업/DB 확장 → 원천 품질/초기화 근거 확인 → 좁은 승인 shadow 기록/차이 비교다.
shadow 자체를 생산 상태·주문 권한으로 승격하지 않는다. 이번에는 검토 기록만 남겼다.
