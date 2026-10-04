# Phase127 — 통합 읽기 연결·소급 가격·연구 민감도

범위: Phase125·126을 잇는 codex/system-readiness 통합 묶음.
2026-10-05 사용자 승인으로 통합 코드 d99f326 배포와 실제 공용 DB v11 이관을 완료했다.
아래 개발/사전 검토 당시 기록과 최신 실행 결과를 구분한다. 새 shadow 발행/자동화·생산 정책 활성화는 실행하지 않았다.
CRWD/TMF 종결 항목과 기존 상담 종결 시험을 재개하지 않는다.

## 1. 새 이력과 패킷·계획

`annex_generation_reference.py`는 호출자의 같은 열린 읽기 transaction에서 현재 계산 코드와
정책 descriptor가 정확히 일치하는 세대 전체를 재생한다. 런타임 SHA는 DB 문자열을 믿는 대신
현재 코드·환경에서 계산한다. 전체 감사의 compact digest를 같은 근거 readset에 남긴다.
명시 pin이 있으면 전체 재생에서 대조하며, pin 없는 결과는 원천/이력 진위 인증이 아니다.

현재 세대가 없거나 v11이 없으면 UNAVAILABLE, 복수 정책이면 명시 선택 요구,
자료·신선도 변경이면 SOURCE_CHANGED, 자료 차단이면 BLOCKED_DATA다.
다른 코드의 세대는 현재 코드로 재해석하지 않고 해당 동결 capsule의 별도 역사 감사 대상이다.
생산 Green과 shadow BLOCKED_DATA는 상태 충돌이 아니다. 참조는 생산 판정을 바꾸지 않는다.

`decision_evidence.capture`의 읽기 소유자가 새 참조를 planning에 부착하고 공통 패킷 조립기가
계획의 참조와 hash를 봉인한다. packet/plan 참조 동일성·생성 시각을 검증한다.
수량·거래 방향 계산 의미는 바꾸지 않는다. 기존 동결 execution_lineage는 수정하지 않는다.

MCP LivePacketLoader의 새 세션/직접 호출도 기존 파일 mode=ro/query_only·동일 snapshot으로
regime/planning/참조와 초기 패킷을 만든다. 같은 상담 세션의 재계산은 저장한 planning/참조를
사용한다. 이는 새 DB 조회나 그 후 자료 신선도를 재인증한 의미가 아니다.
기존 세션 TTL·자료 변경·runtime 재시작 계약을 유지한다. 실제 외부 AI 전송을 시험하지 않는다.
시스템 자료 화면과 보관 판단 화면에 참조 상태·근거를 표시한다.

## 2. 새 기록자의 완료 상태 결함

collection_run 정본 완료 상태는 ok/degraded/failed다. Phase126의 새 기록자와 publication 재생이
ok/partial을 허용했던 검사를 ok/degraded로 수정한다. failed·running은 발행 대상이 아니다.
생산 수집기와 구 v1 원장을 변경하지 않는다. 새 descriptor/hash를 사용하며 기존 capsule은 보존한다.

## 3. 비용·지연·전술 묶음 제외 비교

`v2_research_robustness.py`는 동일 자본/입금/가격 입력의 기존 통제군과 1·3·5·10년 창,
제공 전술 feature 묶음 제외, 수수료, 불리한 체결가격, 체결 지연을 계산한다.
민감도 각 조건은 QQQ·정적/밴드 등 통제군에도 동일하게 적용한다.
창 시작에서 보유/탄약/미결제/cycle을 재설정하지 않고 전체 경로의 return을 창에 채점한다.
기존 account 입력 상한은 500프레임이다. 완전 일별 3·5·10년 입력은 이 상한으로 처리했다고 주장하지 않는다.
여러 연도 긴 경로의 상태/원장 분할 프로토콜은 후속이며, sparse 창의 관측 MDD는 일별 MDD가 아니다.
실제 달력 기간이 부족하면 INSUFFICIENT_CALENDAR_HISTORY다. sparse 관측을 일별 자료로 부르지 않는다.

별도 `chronos.v2_account_replay.v2` 계약의 지연 주문은 최초 수량·limit·생성 시점을 유지한다.
명시 추가 XNYS 거래일이 지난 후 실제 제공 가격에서 체결 가능성을 검사한다.
매수 시점의 현재 data_ready/차단/cap/현금을 재검사하고 매도 대금 결제일은 실제 체결일부터 센다.
뒤로 밀린 주문의 중복 계획을 억제하며 자료 끝 주문을 가상 체결하지 않는다.
불리한 체결가격은 실행 close mark에 명시 bp를 더하거나 빼는 연구 모델이다. limit 밖이면 미체결이며
실제 수수료와 mark 대비 손실을 비용/자본 보존에 반영한다. 비용 후 위험 상한도 다시 검사한다.
보류 주문이 있으면 기존 계약대로 cycle 종료는 거절한다. 실제 장중 체결을 재현했다고 주장하지 않는다.
지연 비교는 완전한 일별 실행 세션 grid가 필요하다. 구 v1 계약/다음 세션 검증은 그대로다.

현재 ablation은 CORE_LAYERS(Layer0/1만 제외, 가격 Layer2 유지)/EXPOSURE_CAP/BUY_RESTRICTIONS/CYCLE_EXECUTION의 제공 feature 묶음이다.
자료 gate는 해제하지 않는다. 합산 상한에서 개별 거품·SKEW·VIX+MOVE 기여를 역추정하지 않는다.
전체 전술의 원천 재현·macro/bubble/momentum/satellite의 당시 vintage와 개별 기여도는 미완성이다.
사용자 수치 acceptance는 UNSET이며 synthetic/제공 입력을 실제 90관측·5독립 사건으로 세지 않는다.

## 4. 승인 QQQ의 별도 회고 연구

`qqq_retrospective_research.py`는 이미 승인·확보한 4개 로컬 파일의 계획/receipt/CSV/normalized hash,
USD/ETF/QQQ/완전한 세션/분할 없음과 확보 시각을 대조한다. 새 네트워크나 DB 쓰기는 없다.
QQQ 2025-08-01~2026-10-02 295세션, 확보 `2026-10-04T12:53:08.043715+00:00`을 유지한다.

진단은 provider adjusted close의 소급 1 USD 분수 단위 매수/진입 비용 모델이다.
인증 총수익률·정수수량 실제 계좌·출구 비용·세금·당시 알려진 신호로 확장하지 않는다.
그 가격을 strict-as-of account 신호에 역주입하거나 과거 retrieved_at을 만들지 않는다.
SPY/NTSX/RPAR/v2 코어 grid의 실자료 비교는 자료 부재로 표시한다.
75행 원본 날짜와 장기 거품 trace는 이 파일로 복구 인증하지 않는다.

## 5. 연구 보관물과 실사용

`research_bundle_artifacts.py`: exact 5 members, 압축 해제 경로 없음, 24 MB 상한,
입력/옵션/결과/원문 hash·권한 false·계약 검증.
해제한 member 총량을 24 MB로 제한한 뒤 기존 strict_json으로 duplicate/nonfinite를 거절한다.
16 MB 비교 결과를 구 4 MB 입력 parser로 읽지 못하던 크기 불일치를 수정했다. 명시 보관 시 결과를 재계산한다.
기존 보관 목록/읽기 MCP를 통해 새 ROBUSTNESS/QQQ_RETROSPECTIVE 종류를 선택 읽을 수 있다.
목록/단순 읽기는 계산 재검증이나 원천 진위를 새로 인증하지 않는다.
사용자 버튼/가정 확인 후 연구 계산과 JSON/ZIP 다운로드만 한다. 자동 저장/주문은 없다.

## 6. 검증 및 배포 경계

Python 전체 구문 검사 441파일, 신규 연결/소비자 집중 검증 51개 통과,
계산기 비교 입력과 큰 ZIP 왕복 검증 보완 후 신규 연결/계산기 38개 통과.
최종 전체 `pytest -m "not live_api"`: 2,694 passed / 17 deselected, 11분44초.
위조 ZIP의 중복 input.json 거절 시험에서 발생한 예상 경고1개가 있다.
초기 전체2,691 통과/2실패는 새 참조 없는 기대값의 계산기 비교였다. 같은 합성 참조·임시 DB로 보완했다.
두 번째 전체 실행은 보관물 크기 불일치 수정 때문에 중단했으며 통과 결과로 세지 않는다.
신규 기능의 임시 DB·합성/기존 승인 파일을 사용한다.
실제 DB는 같은 read-only snapshot으로 버전/pin/자료 연결을 점검하며 쓰기 전후 보존을 확인한다.

통합 배포가 승인되면 검증·커밋 → master ff-only → GitHub push → 비공개 승인 QQQ 파일/새 capsule 보존
→ Drive 인수인계 미러 apply/check 순서로 진행한다. 코드 배포만으로 선택 migration 11은 적용하지 않는다.
기존 v1 capsule/pin과 Phase126 capsule은 보존하고 새 계산 코드의 새 capsule을 명시 별도 보관한다.

실제 DB 이관은 지정 기록자/백업·수집 lease 없음/앱·예약 쓰기 정지 경계/기존 47개 보존을
구체 plan에서 확인한 후 v10→11로 적용한다. 구 코드만 되돌려 v11을 읽는 롤백은 지원하지 않는다.
새 기능 비활성화는 v11 호환 코드로 하고, DB 복원/삭제는 별도 복구 승인 대상이다.
자동 새 shadow/생산 전환/추가 ETF 수집은 별도 결정이다.


### 실제 읽기 연결 확인 (2026-10-05 00:10 KST)

읽기 기준 `2026-10-04T15:10:45.259911+00:00`:
공용 DB v10, 선택 v11 pending/호환 true, 기존 47개 테이블, DB 파일 SHA 전후 동일.
v1 외부 sequence1 pin `87d31aee7f84ee5567f7cad154ee85cd0935721ab33253d3c6dcc2c360bf6511` 재생 일치.
M1 새 참조 packet/plan 동일, 저장하지 않은 읽기 캡처의 동결 입력 재계산 MATCH,
새 MCP 초기 packet/frozen planning 참조 동일을 확인했다. 실제 판단/새 shadow 행은 생성하지 않았다.
현재 v11 미설치에 따른 UNAVAILABLE은 예상 상태다. 설치 전 MATCH를 만들어 인증하지 않는다.
QQQ 295세션/실제 확보 시각 보존, 소급 결과 ZIP의 명시 재계산 일치를 확인했다.
로컬 비공개 근거 `logs/phase127/actual_readonly_verification.json`, `qqq_retrospective_review.zip`.
기존 생산 파일 5개와 config.py는 Phase126 대비 내용 변경이 없다.

### 구체 배포·적용 검토안 (승인 전 작성한 범위)

- 코드: Phase125~127을 하나의 승인 배포 묶음으로 master ff-only·GitHub push·Drive apply/check.
- 비공개 자료: 승인 QQQ receipt 80815c04… 폴더의 4파일과 새 runtime capsule 20a21725…를
  기존 파일과 hash 대조 후 로컬 master에 명시 복사한다. GitHub에 포함하거나 기존 capsule을 삭제하지 않는다.
- DB: 코드 배포 후 지정 기록자/앱과 수집 쓰기 정지/유효 lease 없음/실제 백업 확인에서
  v10→11의 선택 6개 agop 테이블·연결/불변 trigger만 추가한다. 기존 47개·schema/sequence·migration1~10 보존 대조.
  선택 migration checksum `6bc852e1df24cbbade7e30c542d11832c2aba9e4cfec8d8cdec6afa40bc7397e`.
- 새로운 세대 제안 generation 33bd9fe7…, runtime 20a21725…, 68코드 파일 capsule을 로컬 보관했다.
  실제 DB에는 등록/발행하지 않았다. limits={} UNSET, UNKNOWN에서 시작하며 v1 pin은 계보 anchor만이다.
- 자동 새 shadow의 수집 hook/일회 범위 활성화와 생산 정책 전환은 위 코드·DDL 승인에 포함하지 않는다.
  기록 API는 완료된 같은 run의 살아 있는 수집 lease만 허용하므로 임의 run ID·과거 lease를 재사용하지 않는다.
  한정 실제 발행은 기록 범위와 invocation 경계를 별도로 준비/승인한다.
- 75행의 원본 날짜·장기 bubble/vintage·추가 ETF 원천·500프레임을 넘는 긴 일별 경로·실제 관측/OOS·수치 정책은
  코드 배포나 v11 DDL로 완료되지 않는다. 실제 자료/결정에 맞춰 후속으로 남긴다.


### 현재 원천 확보와 남은 신선도

2026-10-05 후속 읽기에서 최신 자연 run은 `0e9cae8f1c874e6e8ee16bf9976f2bb6`,
2026-10-04 15:00:02~15:02:48 +09:00, status=degraded, missing_keys=[]였다.
비정상 단계는 bubble_lineage(degraded, 신규 행0)이며 NFCI/Indeed/HY 값은 모두 CURRENT_RUN_VALUE_BOUND였다.
NFCI는 확인한 마지막 발표/페이지 날짜와 일치, Indeed는 확인한 페이지 날짜 일치·발표 일정 미지정이다.
이는 현재 원천 연결 진단이며 오래된 페이지의 최신성·historical 공개 시각·신선도 유예를 인증하지 않는다.
75개 QQQ 원본 날짜 미확인과 183개 저장 날짜 세션 결손은 별도 소급 연구 후보 연결 후에도 운영 원본에서 그대로다.
수집 재실행/과거 trace 덮어쓰기/임의 유예값 설정으로 이를 숨기지 않는다.


## 7. 실제 승인 배포·공용 DB v11 이관 결과 — 2026-10-05

사용자가 통합 배포와 백업 후 DB 확장을 승인했다. 기능 커밋 e68a8bd/bbbff0e/d99f326을
master에 ff-only로 반영하고 GitHub push 성공·Drive 인수인계 apply/check 일치를 확인했다.
기능 검증은 Python441파일·비-live 2,694통과/17제외이며 이후 기능 코드 변경 없이 결과 문서만 갱신한다.

승인 QQQ receipt 80815c04…의 4파일을 main의 비공개 logs/research_sources에 보존했고
로컬 연구 결과 SHA 32345a52… 재계산 일치를 확인했다. 새 runtime 20a21725…/generation 33bd9fe7…의
68파일 capsule을 logs/annex_generation_archives에 별도 채택하고 현재 코드/descriptor와 정확히 대조했다.
QQQ와 capsule은 Git 제외 로컬 자료다. 기존 capsule은 삭제하지 않았고 실제 세대 등록/발행도 하지 않았다.

지정 기록자 DESKTOP-M39QKF4, 공용 DB 경로, lease/실행 중 run/sidecar 없음과
예약 Ready·다음 09:00 KST를 다시 확인했다. 예약을 일시 비활성화하고 확인된 본체 앱만 중지했다.
status→plan은 v10/compatible, 선택11만 pending, checksum
6bc852e1df24cbbade7e30c542d11832c2aba9e4cfec8d8cdec6afa40bc7397e였다.

05:15:27~05:15:36 KST에 명시 migrate_db.py --apply 진입점으로 v10→11을 적용했다.
백업 API 결과를 같은 읽기 snapshot의 기존 내용·schema·sequence·이관 행·integrity와 대조한 뒤 DDL을 허용했다.
백업: G:\내 드라이브\chronos-fleet-db\backups\chronos_20261005_051529.db,
SHA256 3de9c83ebd0ede2bfbbd9bbe34a5a8776b688e15230e1228f7fd9dfa6fadaec7.
자동 승인 검토의 keep=0 삭제 우려는 실제 _prune의 조기 반환과 삭제 금지 모의 검사로 검증했다.
재검토 통과 후 이 실행에서만 pruning을 생략해 기존 백업60개도 모두 보존했다. 운영 코드의 기본 보존60 계약은 바꾸지 않았다.

기존47개 테이블의 내용/구조·기존 schema 객체·sqlite_sequence·migration1~10 행을 정확히 대조했다.
변경은 schema_migrations의 version11 행과 새 agop_generation/record/batch/event/publication/head
6개 빈 테이블 및 연결/불변 trigger다. 백업/운영 integrity=ok, 버전11/11·pending/issues 없음이다.
새 테이블의 모든 행수0, decision_event/evidence0, 기존 annex_shadow_head1을 확인했다.
이관 후 DB SHA 118907e7cbabc8c326fae04cbd211428ed8349d38c63c3d5a65a60e3b71b2a8e.

05:16 KST 예약 Enabled=true/Ready와 전체 예약 XML 원상 일치를 확인하고 본체를 기존 옵션으로 재시작했다.
로컬 앱 health HTTP200, 다음 예약은 2026-10-05 09:00 KST다. 새 수집은 실행하지 않았다.
05:18 KST 실제 DB mode=ro/query_only·owner BEGIN의 M1 읽기 캡처에서 packet/plan/입력 참조 동일,
동결 재계산 MATCH, 새 MCP 초기 packet/frozen planning/후속 M1 계획 참조 동일을 확인했다.
v1 외부 sequence1 pin 87d31aee… 전체 재생 대조도 통과했다. 읽기 검사 전후 DB SHA는 위 이관 후 값과 같았다.
현재 새 참조의 UNAVAILABLE/NO_CURRENT_GENERATION은 실제 이력을 아직 등록하지 않은 이유다.
v1 비교의 NOT_COMPARABLE_SOURCE_CHANGED를 생산 상태 충돌로 단정하지 않는다.

비공개 실행 증거는 main logs/phase127의 actual_migration_before/after/result.json,
actual_migration_backup.json, private_adoption.json, operating_restoration.json,
post_migration_readonly.json, post_migration_quality_comparison.json이다.
외부 AI/유료 API/주문·백필·원천 원본 수정·새 shadow 발행/자동 활성화·생산 정책 변경은 하지 않았다.

후속은 새 세대 한정 실제 기록의 invocation/run/lease 범위, 원천 신선도 수치 정책,
전체 원천/vintage·긴 일별 경로/공통 ETF·실제 관측/OOS, 사용자 실제 판단/선택 ZIP이다.
코드 배포와 v11 확장은 이 후속의 자동 실행 승인이나 자료 완성 인증을 뜻하지 않는다.
