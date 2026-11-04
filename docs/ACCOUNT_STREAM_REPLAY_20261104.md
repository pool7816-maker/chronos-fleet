# W09 제공 입력 계좌 경로의 분할·재개

부재 중 독립 후속의 두 번째 묶음이다. [기록·운영/복구 묶음](AUTONOMOUS_FOLLOWUP_20261104.md)과 구분한다.
변경 전 방법론 정본 전체·다이제스트·임계표와 config의 v2/실행 잠금/코어·채권 연구 관문을 대조했다.
정책 수치·방법론 source hash·UNSET·주문 잠금은 변경하지 않는다.

## 기존 결과와 새 계약

기존 `v2_account_replay.replay`의 v1/v2 입력 500프레임/4MB 제한과 공개 결과 계약을 유지한다.
같은 내부 회계 단계를 분리한 `_run`이 별도 research stream adapter에서만 continuation을 받는다.
리팩터 전 합성 고정 탄약/미결제/지연 사례 3개의 전체 입력·결과를 보존하고 원래 결과/hash를 대조한다.
그 비교의 고정 engine identity mock은 회계 회귀 시험 전용이며 실제 과거 source 재인증/우회 경로가 아니다.
기존 capsule/외부 pin/과거 hash는 수정하지 않는다. 실제 옛 자료는 해당 동결 환경에서 재현한다.

새 header/checkpoint/result는 각각 별도 v1 계약이다. chunk는 최대 256프레임, 전체는 최대 10,000프레임,
header 2MB·chunk/checkpoint 4MB다. 큰 단일 JSON 결과를 만드는 대신 JSONL 입력과 새 chunk/체크포인트 파일로 보관한다.
기존 단일 실행 상한이나 writer 3초 예산을 늘리지 않는다. 이 규모는 운영 100,000사건 인증이 아니다.

## 경계를 넘어 보존하는 상태

- 실제 계산된 현금, FIFO lot/원가 미확인, 매도·배당 미수금과 결제일.
- 보류 주문의 원래 수량·한도가·생성/가능일과 중복 억제.
- 고정 탄약 snapshot/hash·cycle·spent·완료 tranche·기어. 이후 적립으로 최초 분모를 늘리지 않음.
- 누적 외부 흐름·비용·직전 NAV·최초 NAV·전체 index·corporate action/cycle 사용 이력.
- 이전 row hash·입력 prefix hash·header/engine identity와 진행 index·이전 실행 시각.

새 chunk에서 자본·FIFO·미결제·주문·탄약·기어를 재초기화하지 않는다. 입력·가격 grid·연속 순서·as-of·
현금/수량/비용·사후 control·자본 보존 검사를 기존 엔진으로 다시 수행한다. 중복/역순·prefix 변형·소스 변경은 중단한다.
마지막 자료 뒤의 보류 주문을 가상 미래에 체결하지 않는다.

시작점·chunk 분할 수와 무관하게 동일 입력의 row chain·최종 checkpoint·결과 hash가 일치해야 한다.
합성 501개 연속 세션을 bounded chunk로 처리하며 기존 단일 실행 501 거절도 유지한다.
sparse 제공 입력은 SPARSE_PROVIDED_SESSIONS로 표시하고 긴 일별 MDD/역사로 표시하지 않는다.

## 명시 CLI와 실패 보존

`replay_v2_account_stream.py --input <절대 JSONL> --output-directory <새 private 폴더>`를 사용한다.
첫 줄은 header, 이후 각 줄은 start_index/frames/events다. 각 읽기와 출력 크기를 제한한다.
결과·row chunk·checkpoint와 각 bytes/SHA manifest를 NEW로 보관한다. 기존 경로는 덮거나 지우지 않는다.
중단 시 failure와 마지막 완결 checkpoint를 보존한다. 다른 새 출력 폴더에서 이어갈 때는
`--resume-checkpoint`, 외부에 보존한 `--expected-checkpoint-sha256`, `--expected-prefix-sha256`가 모두 필요하다.
원래 header/코드·환경과 prefix가 바뀌면 이어가지 않는다. self-hash만으로 원천 진위나 승인 권한을 만들지 않는다.
실제 연구 자료는 기존 `G:\내 드라이브\시장 상황 분석` 계약을 유지한다. 이번 검증 자료는 합성이며 운영 DB/수집과 연결하지 않는다.

## 남은 W09와 연구 경계

이번 단계는 **제공 feature 회계 경로의 상태 연결**이다. raw Layer0/1·거시·거품·모멘텀·개별 전술의 원천/지속 latch
재구성은 별도이며 NOT_IMPLEMENTED_SUPPLIED_FEATURES로 명시한다. 합산 QLD cap에서 개별 전술 기여를 역추정하지 않는다.
공통 실제 ETF/가격·분배/기업행사·당시 공개/vintage·전술별 source coverage·전체 원천 통제군/장기 OOS·새 shadow 발행은 남는다.
합성 501세션이나 반복 재개를 실제 관측/독립 에피소드·90/126/252관문으로 세지 않는다. 자동 주문·생산 전환은 없다.

## 실제 운영 후속에서 발견한 포트 조회

11/04 본인 HTTPS는 정상인데 설치된 Windows provider의 Listen 필터가 실제 PID의 포트를 누락했다.
미수정 도구는 계획 단계에서 중단했고 서버를 건드리지 않았다. 실패/원래 관측을 보존한다.
현재 inspector는 전체 TCP 표에서 해당 포트의 양수 PID 소유자만 중복 제거해 본인 health PID·실행 파일/시작 시각과 대조한다.
원래 TCP State 값은 따로 보존하며 null/다른 enum을 Listen으로 바꿔 쓰지 않는다. 조회 실패는 빈 포트로 해석하지 않는다.
이 검사로 P1의 검증된 정본 runtime을 갱신하고 단독 실행·새 코드/설정·READY를 확인했다. 확인한 정확 handle만 종료했다.
상세 plan/source SHA·처리 단계·결과는 같은 private 후속 폴더의 `runtime-maintenance`와 `operating-controller-source`다.

P1의 BACKUP/MONITOR 복귀 정의는 새 CIM schema factory로 실제 적용했고 XML에서 event 1개 추가만 확인했다.
다른 세 작업·WakeToRun·신원/반복 설정은 보존했다. 읽기 감시 issues는 비어 있다. 실제 절전/로그아웃·폰 수신 시험은 하지 않았다.
화면에서 매매/수동4지표 빈 기본값·공통 경로·시작점 없음의 본인 읽기를 확인했고 금융 사실을 저장하지 않았다.
화면 안내도 새 입력 경로에 맞추며, 규칙 기반 예상 발표일을 실제 공식 발표일로 표시하지 않는다.

## 검증과 다음 인계

짧은 단일/여러 분할의 같은 hash, 미결제·탄약·split/dividend·지연, 원문 변형/순서·자료 끝·중단/NEW 재개,
501세션/기존 상한 유지·sparse 표시와 실제 TCP adapter의 실패/State 보존을 검증한다.
전체 compile/non-live 검사는 이 묶음의 새 source/environment receipt를 따른다. 이전 P1 receipt를 새 코드 검증으로 재사용하지 않는다.
실제 개인 결과 정본은 `D:\chronos-data\record-rehearsals\20261104-autonomous-followup-9fdc1a63`의 단계별 result/manifest다.
