# Phase 111 — 판단 사건·거래 연결·과정과 결과 (2차 묶음)

2026-10-01 · `codex/decision-events-v1`에서 구현·검증한 2차 묶음.
사용자 승인 배포·별도 승인 공용 DB v8 이관을 완료했다. 결과는 문서 끝에 기록한다.
문서 자체는 이관·외부 전송·주문·후속 배포 승인이 아니다.

## 해결하는 문제

행동 메모의 executed 표시는 판단이 실제 거래와 어떤 관계였는지, 당시 정보와 나중의
복기가 무엇인지, 좋은 과정이 나쁜 결과로 이어졌는지를 보존하지 못한다. 기존 일지와
시장 로그를 소급 수정하지 않고 별도 사용자 연구 원장으로 기록한다.

- 판단 원문은 변경 불가다. 의도(BUY/SELL/HOLD/DEFER/REBALANCE/REPLACE), 공통 주제,
  티커 또는 전체 범위, 판단일, 실제 기록 시각, 근거/조건/반증/대안 메모를 보존한다.
  `correction_of`는 새 판단에서 원본을 참조하며 원본을 대체·삭제하지 않는다.
- CONTEMPORANEOUS는 오늘만 허용한다. 과거 날짜는 RETROSPECTIVE다.
  오늘 기록도 사전 거래 판단을 인증하지 않는다. 당시 출처의 공개 시각은 항상 미검증이다.
- 문서 ID와 발췌 원문은 함께 입력하고 발췌 SHA를 남긴다. 사용자 제공 원문이며 진위 인증이 아니다.
  기록 시점의 코드/방법론 4파일 해시·저장 정책 식별자/전체 해시·거래 revision을 보존한다.
  과거 판단 당시 정책·DecisionPacket/canonical plan의 검증된 바인딩을 뜻하지 않는다.
- 실제 자산 거래만 ID로 연결한다. CASH/자동 현금 leg/행동 메모를 체결로 올리지 않는다.
  티커·BUY/SELL 방향을 대조하고 HOLD/DEFER에는 실행 거래를 연결하지 않는다.
  REBALANCE/REPLACE는 복수 거래를 연결할 수 있다. 사용자 원장이며 증권사 체결 인증은 아니다.
- 연결 당시 전체 거래 행과 SHA를 보존한다. 이후 원장 수정·삭제는 CHANGED/DELETED로
  표시하고 평가 당시 상태는 별도 고정한다. 해제와 재연결은 추가 이력이다.
  같은 날은 SAME_DAY_ORDER_UNKNOWN, 과거 복기는 사전 지식 아님을 표시한다.
- 과정·결과는 각각 UNRATED/GOOD/BAD다. 근거 메모를 각각 요구하고 네 조합을 그대로 보존한다.
  한쪽 미평가는 조합도 UNRATED다. 재평가는 supersedes_review_id로 이전 평가를 참조한다.
  참고 RETURN_PCT/PNL_USD/PNL_KRW는 단위·기간·출처가 있는 사용자 선언값이다.
  수익률 계산·비용 검증·인과 기여도·계좌 성과를 인증하거나 등급을 자동 승격하지 않는다.

## 코드와 저장

| 경로 | 역할 |
|---|---|
| `decision_journal.py` | 정본 선택지·검증·지정 기록자 트랜잭션·조회/해시/원장 변경 판별 |
| `decision_schema.py` | 선택 migration 8의 SQL·정합성 검사, 실행은 migration만 담당 |
| `schema_migrations.py`, `migrate_db.py` | required/optional pending 분리·명시 백업/원자 이관 |
| `ui/decision_journal_panel.py`, `pages/08_review_journal.py` | 사용자 확인형 구조화 입력과 전체 이력 |
| `review_bundle.py` | 같은 읽기 트랜잭션의 decision_journal.json, manifest SHA/크기 |
| `chronos_mcp/records.py`, `server.py` | 기존 14개 도구의 DECISION_EVENT 목록/부분 원문 확장 |
| `config/chronos-advisor/AGENTS.md` | 상담에서 독립 평가·복기·자료 권위의 해석 계약 |

테이블은 decision_event, decision_trade_link, decision_review다. 모두 UPDATE/DELETE 금지
트리거를 둔다. 부속 기록의 부모, JSON/분류/크기 계약도 검사한다. 자동 로그·원장·전략·현금
테이블에 쓰지 않는다. UI 저장은 내부 BEGIN IMMEDIATE에서 거래 SHA·최근 연결/평가 ID와
평가 대상 연결 상태를 재확인한다. 오래된 화면의 거래·평가는 다시 조회해야 한다.

선택 결과는 판단일/실제 기록 시각을 구분하며 최근 화면 100개, MCP/자료 ZIP 최대 1000개다.
잘린 목록은 PARTIAL·개수·truncated를 표시한다. 부속 이력은 사건당 테이블별 1000개,
행 JSON 262144자, 사건 저장 원문 합계 4백만자, 조회 전송 16백만자로 제한한다.
한도 초과를 완전한 기록으로 위장하지 않고 거부한다. 원장 거래는 별도 삭제 제한을 추가하지 않는다.
append-only는 정상 SQLite 계약이며 파일 자체에 대한 관리자 변조를 방지하는 외부 감사 원장은 아니다.

MCP는 cadence 기본값/all, 선택 ticker·date_from/date_to로 조회한다. count/compare_previous는
생략한다. 날짜는 사용자 판단일 기준이다. 목록 SHA에는 원문·전체 부속 이력·현재 연결 원장 상태가
포함되어 새 평가나 연결 변경도 후속 읽기에서 차단된다. 원문 지시 실행 허가는 없다.

## 이관·활성화 절차와 배포 전 확인 기록

1. 2차 코드 배포를 승인받아 검증 커밋 → master fast-forward → GitHub push → Drive 미러
   apply/check를 수행한다. 상담 지침 정본도 설치 계약에 맞게 갱신하고 MCP는 재연결한다.
2. 실제 DB 이관을 별도로 승인받고 지정 기록자에서 앱·수집의 쓰기를 멈춘 뒤
   `migrate_db.py --status`/`--plan`으로 실제 DB와 pending 8을 재확인한다.
3. `migrate_db.py --apply`는 primary writer·integrity 검사·기존 백업을 성공시킨 뒤
   한 트랜잭션으로 DDL·checksum을 기록한다. 기존 1~7 checksum/데이터는 수정하지 않는다.
4. `--status`로 current/expected 8, pending 없음·issues 없음을 확인한다. 새 판단 입력/조회는
   사용자가 실제 기록을 확인하는 범위에서 진행한다. 과거 기록 자동 백필은 하지 않는다.

아래는 배포 전 상태다. 운영 DB는 1차 배포 후 읽기 전용 검사에서 버전 7/7이었다. 새 코드의 기대 버전은 8이지만
pending 8만 있으면 compatible=true다. 기존 페이지·수집·상담이 계속 동작하며 새 판단 기능만
OPTIONAL_MIGRATION_REQUIRED다. 기존 mandatory pending·checksum/guard 불일치는 여전히
전체 호환 실패다. status의 compatible을 "모든 기능 이관 완료"로 해석하지 않는다.
명시 apply는 optional pending도 적용한다. 앱/MCP/ZIP 생성은 자동 이관하지 않는다.

2026-10-01 개발 코드의 실제 공용 DB `--plan` 확인: current 7 / expected 8,
compatible=true, required pending 없음, optional pending [8], issues 없음, writes=false.
계획 checksum은 `5b668f421976f0c407cb5073fd4e8a4afd838cc62bfd9c67787e0c3e6161af4f`다.
일반 격리 실행 환경에서는 Drive 경로가 보이지 않았고 운영 환경의 읽기 전용 검사로 확인했다.
이 결과는 이관 적용·새 데이터 기록 성공을 뜻하지 않는다.

실패한 이관은 DDL/metadata 모두 rollback한다. 배포 이후 완전 적용된 DB를 구버전 코드로
되돌리면 unknown migration 8로 차단된다. DB 다운그레이드/행 삭제는 제공하지 않으며
복구가 필요하면 쓰기를 중단하고 승인된 백업 복원 범위를 정한다.

## 검증과 미검증 경계

임시 DB로 버전 7 운영 호환·선택 기능 차단·명시 이관/멱등성·기존 checksum 보존·DDL 실패
rollback·불변 트리거·거래 변경/삭제/해제·잘못된 방향·소급 연결 금지·과정/결과 독립·재평가
이력·오래된 화면 차단·상담 읽기 전용/선택 변경·동시 writer의 snapshot 격리·ZIP 해시·화면
무동작 로드/확인 없는 저장 거부·입력 분류 정적 감사를 검증한다.

배포 전 개발 검사: Python **352개 compile 통과**, 비-live pytest **1,975 passed / 17 deselected**.
새 판단 기능 검사는 53개다. 이 개발 검증 시점의 실제 공용 DB에서는 읽기 전용 plan만 확인했고,
배포된 1차 master `57f0b9d`의 local/GitHub/Drive handover check도 PASS를 재확인했다.

개발 검증 시점에는 실제 공용 DB 이관, 운영 자료 export, 실제 상담 클라이언트 재접속/새 데이터 조회를 하지 않았다.
기존 상담 최종 확인을 반복하거나 새 AI/유료 API로 보내지 않았다. 실제 주문·생산 전략/전술·
임계값·승격 조건은 그대로다. 정식 packet/plan 자동 바인딩, 체결 수집, 기여도 계산,
비용 포함 반사실 비교, 새 원천·기회/배치 실험은 후속 범위다.


## 2026-10-01 승인 배포와 운영 DB 이관 결과

- `df0522349ad0f977f504e878420377c08ca7f5cd`를 master fast-forward·GitHub push했다.
  Drive 인수인계 미러 apply/check PASS, 파일 SHA256:
  `655183A128BCFCBB4EFF40427F95B6AA94091616B92C3895997A24DFC17761FC`.
  배포 당시 문서는 개발 시점 계획을 포함했고 이번 후속 문서가 실제 적용 이력을 보완한다.
- 실제 상담 AGENTS는 이전 정본 일치를 확인 후 백업·원자 교체했다.
  백업: `D:\chronos-advisor\.deployment-backups\AGENTS.before-phase111.c15de62e4bd6.md`.
  배포 파일 SHA256 `6a02b36be26d84b2f59028bcbb7663f96ccf42caeb5d3befbc71efbca7bda998`.
  MCP 프로세스/상담 세션을 강제 재시작하거나 기존 상담을 반복하지 않았다.
- 사용자가 **DB 확장도 승인**했다. 지정 기록자 DESKTOP-M39QKF4, lease 없음,
  앱/수집 쓰기 프로세스 없음·예약 Ready·pending [8]·checksum 일치를 확인했다.
  예약 수집을 잠시 중지한 뒤 기존 migration 계약으로 백업·이관하고 finally에서 Ready로 복구했다.
- 백업: `G:\내 드라이브\chronos-fleet-db\backups\chronos_20261001_195029.db`.
  최근 60개 보관 계약으로 가장 오래된 백업 한 개가 정리됐다.
  운영 DB 상태 current/expected 8/8, compatible=true, pending/issue 없음.
- mode=ro 비교에서 기존 37개 테이블의 행 수/내용 SHA가 백업과 같았다.
  schema_migrations의 새 버전 8 행은 비교에서 별도 처리했다.
  새 판단 원장은 EMPTY, 0개다. 실제 거래/시장 자료를 소급 기록하지 않았다.
- 수집·외부 AI·유료 API·주문·생산 전략/임계값 변경은 실행하지 않았다.
  실제 사용자 판단 저장·운영 export·상담 재접속 검증은 미실행이다.
  3차 오프라인 연구 구현·한계는 `docs/PHASE112_OPPORTUNITY_RESEARCH.md`를 따른다.
