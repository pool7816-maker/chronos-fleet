# Phase 115 — 원천 이력·지속 조건 재현과 운영/방법론 차이 감사

기준: 2026-10-01. codex/v2-signal-history 개발 묶음. 운영 배포는 별도 승인 범위다.
배포된 기반은 Phase 114 기능 bae7fab·DB v9다. DB 이관·앱/상담 지침 변경은 없다.

## 제공하는 기능

v2_signal_replay.py는 제공된 원천 관측을 공표·실제 확보 순서로 처리한다.
운영 Layer 0는 analyzers/regime_source_kernels.py의 순수 계산을 공유하며,
기존 analyzers/regime.py의 DB 조회·주간 샘플링·fallback·발동 판정 의미는 보존한다.
Layer 1와 4단계 상태는 기존 순수 정본 함수를 호출한다.

동시에 방법론 §8.1의 발동/해제 상태를 별도 연구 이력으로 계산한다.
두 상태·신호별 차이·그 사이 전환·선택 원천 hash를 함께 보여준다.
방법론 경로는 생산 판단이나 배포된 운영 엔진의 대체 권위가 아니다.

현재 결과 범위는 DECLARED_SOURCES_RUNTIME_CORE_AND_METHODOLOGY_AUDIT다.
runtime_core는 동일 정본 산술에 제공 원천을 넣은 연구 계산이다. 실제 DB의 저장일/가격
조정 방식·flatline·전체 데이터 품질·전술·런타임 로드 상태가 동일함을 인증하지 않는다.

## 발견한 구현 차이

| 신호 | 현재 운영 계산 | 방법론 연구 상태 |
|---|---|---|
| ICSA·NFCI·VIX term·Indeed | 조회 시 발동 조건을 재평가; Layer 0 해제 latch 없음 | 발동 후 별도 해제 조건까지 유지 |
| Sahm·HY·MOVE | 현재 값이 발동 임계 이상인지 판정 | 발동 후 0.30/5.0/110 미만에서 해제 |
| QQQ SMA120 | collector가 하루의 price > rounded SMA 여부로 붕괴 문자열 저장; Layer 1은 그 문자열에 반응 | 아래 5거래일 발동·위 10거래일 해제 |

해제 숫자는 config.py와 THRESHOLDS.md에 있으나 위 운영 경로가 소비하지 않는다.
합성 HY/MOVE 발동→중간 값 사례에서 운영 Green/방법론 Red 차이를 재현했다.
SMA120의 첫 하향과 회복 1~9일도 서로 다를 수 있다.
이 차이를 운영에서 수정하려면 상태 초기화·저장·재계산/단순 조회 경계와 생산 효과를
먼저 설계·검토해야 한다. 이번 변경에서 운영의 지속/해제 의미를 바꾸지 않았다.
MDD의 regime 365일 창과 collector 252관측, collector 이동평균 반올림도
서로 다른 계산 경로이며 하나의 전체 생산 일치로 포장하지 않는다.

## 입력 계약

contract는 chronos.v2_signal_sources.v1이다. 필드는 다음과 같다.

- engine_identity: 기존 정책/코드 hash + 로드된 Layer 0/1 임계 사전 hash.
- data_kind: SYNTHETIC 또는 PROVIDED_FROZEN_INPUTS.
- availability_model: RELEASED_AND_RETRIEVED_BY_CUTOFF.
- state_initialization: UNKNOWN_UNTIL_THRESHOLD_EVIDENCE.
- max_observation_age_days: ICSA/NFCI_LEVERAGE/INDEED_POSTINGS/SAHM_RULE 각각의
  명시 연구 허용 나이(달력 일수, 정수 0~365). 운영 DATA_QUALITY의 대체값이 아니다.
- records: 원천 행 0~10,000개. 전체 입력 4 MB 이내.
- decision_at: 과거의 timezone-aware 판단 시각 1~500개, 엄격한 증가 순서.

각 행은 series/unit/observation_date/value/observed_at/released_at/retrieved_at/
vintage/source_ref를 모두 요구한다. 시각 순서는 관측≤공표≤확보≤현재다.
각 판단은 그 시각까지 공표되고 확보된 vintage만 읽는다. 이는 개인이 확보한 자료 모델이며
공표 시각만으로 대중 공개/접근 가능을 인증하거나 당시에 확보했다고 소급하지 않는다.
최신 공표 시각·확보 시각 순으로 같은 관측일의 수정본을 선택한다.
동일 vintage 재행·동일 공표/확보 시각 충돌·같은 주/월의 다른 관측일을 차단한다.

| series | 빈도 | unit |
|---|---|---|
| QQQ_PRICE | 완료 XNYS 세션 | USD_UNADJUSTED_CLOSE |
| VIX·VIX3M·MOVE | 완료 XNYS 세션 | INDEX |
| HY_SPREAD | 완료 XNYS 세션 | PERCENT |
| SAHM_RULE | 월별 | PERCENT_POINT |
| ICSA | 주별 | PERSONS_SA |
| NFCI_LEVERAGE·INDEED_POSTINGS | 주별 | INDEX |

가격/일별 지표는 제공 관측 시각이 세션 폐장 이후여야 하고 관측일과 일치해야 한다.
일별 최신 값은 마지막 완료 세션이어야 한다. 가격은 분할·분배금 처리 없는 연구 범위다.
외부 자료에 실제 공표/확보/vintage가 없으면 채워 넣지 않는다. 현재 DB의 materialization
날짜를 원천 관측일로 바꾸는 자동 adapter·과거 backfill은 제공하지 않는다.

## 지속 조건과 상태 이력

주간 관측은 정확히 연속된 7일 간격을 센다. 같은 값의 일별 복제/반복 조회·revision은
주수를 추가하지 않는다. 거래일은 기존 XNYS 세션 달력을 쓰며 휴장일은 건너뛰고
누락된 실제 거래일은 확인 구간을 끊는다. 수정본은 도착 시점 이후 계산에만 반영한다.
새 vintage가 과거 행을 고쳐도 앞선 판단 row/hash를 다시 쓰지 않는다.

방법론 latch는 모두 UNKNOWN에서 시작한다. 확보된 이력의 발동 또는 해제 증거가
생겼을 때만 ACTIVE/INACTIVE로 바뀐다. 임의 INACTIVE seed를 넣지 않는다.
ICSA는 연속 52주, Indeed는 53주 기준을 요구하며 NFCI는 연속 주수로 계산한다.
QQQ는 완전한 365일 세션 창을 확보한 뒤 SMA20/60/120과 연속 일수를 계산한다.
MDD는 regime과 같은 365일 고점 대비 소수 비율/4자리 반올림이다.
SMA 지속 일수는 최근 최대 10세션 확인 창에서 계산하며 장기 안착 전체 일수 보고가 아니다.
QQQ SMA20/60은 analyzers/sma.py와 같이 반올림 전 평균으로 비교한다.
SMA20은 config의 QQQ_CONSEC_REQUIRED(현재 3세션), SMA60 상향+VIX<30을 연구 원장에 전달한다.
SMA120의 운영 경로만 collector의 2자리 반올림 평균을 사용하며 방법론 경로는 원 평균을 쓴다.

자료 누락·오래된 최신 값·주/세션 공백은 coverage_issues에 남기고 BLOCKED_DATA로 표시한다.
이를 위험 상태 Red나 정상 Green으로 채우지 않는다.
방법론 상태가 미초기화면 그 경로도 BLOCKED_DATA다. 운영/방법론 차이 여부와 자료 차단은
서로 구분한다. complete coverage는 전체 생산 데이터 품질 검사나 source 진위 인증이 아니다.

각 row는 이전 row hash·선택한 각 시계열의 전체 이력 hash/count/첫 날짜/최신 관측 hash·
상태 전환·두 경로를 보존한다. 원천 전체 행은 입력 spec에 있어 재계산할 수 있다.
보관된 자기 hash만 맞는 위조 결과는 입력부터 전부 재계산하여 거절한다.

## Phase 114 연결과 CLI

replay_with_path는 같은 판단 시각/data_kind의 기존 기간 원장 입력에 핵심 6개 필드를 연결한다.
Layer 0/1/MDD/SMA20/SMA60을 재계산하고 data_ready는 원천 coverage와 기존 제공 gate를
모두 통과해야 한다. 원천이 충분하다는 이유로 더 넓은 제공 데이터 차단을 해제하지 않는다.
나머지 경제 4분면·QLD cap·위험/종목 매수 차단·파킹·탄약 승인 가정은 제공 입력으로 유지한다.
결과에 tactical_features=PROVIDED_FROZEN_INPUTS를 명시한다.
집계 signal_source는 계산 trace의 참조이며 실제 단일 원천 공표 인증이 아니다.

replay_v2_signals.py는 기본 dry-run이다. --output만으로 저장하지 않고 --apply와 함께
지정해야 한다. 기존 파일을 덮어쓰지 않고 같은 볼륨에 원자 보관한다.
--verify는 원천과 선택 path_spec에서 다시 계산해 bundle 전체를 대조한다.
결과가 더 크면 4 MB 제한에서 명시 실패한다.

```bat
D:\chronos-fleet\venv\Scripts\python.exe -X utf8 replay_v2_signals.py --input source.json
D:\chronos-fleet\venv\Scripts\python.exe -X utf8 replay_v2_signals.py --input source.json --path-input path.json
D:\chronos-fleet\venv\Scripts\python.exe -X utf8 replay_v2_signals.py --input source.json --output signal-bundle.json --apply
D:\chronos-fleet\venv\Scripts\python.exe -X utf8 replay_v2_signals.py --input signal-bundle.json --verify
```

이번 파일 추가·kernel 분리로 엔진 source hash가 달라진다. 기존 Phase 114 동결 입력은
새 엔진에서 hash 불일치로 차단될 수 있다. 기존 원본의 재현은 그 엔진 revision에서 하고,
새 비교는 새 입력으로 명시 생성한다. 보관된 연구·판단 근거를 자동 재해시/덮어쓰지 않는다.

코드는 네트워크/DB/수집/생산 기록을 쓰지 않는다. 기존 RESEARCH_ARTIFACT/ZIP/MCP에
새 계약을 자동 등록하지 않는다. DB v9·자동 주문 OFF·생산 임계값은 유지한다.

## 검증과 남은 범위

새 합성 검사 47개는 공표/확보 시점·revision prefix 불변·누락/중복/단위·미초기화·
주/거래일 지속과 해제·운영 kernel/골든·기존 차단 유지·Phase 114 연결·위조 재계산·
CLI dry-run/보관/재검증/덮어쓰기 금지·fresh process DB/네트워크/쓰기 차단을 다룬다.
최종 전체 Python compile 372개·pytest -m "not live_api" 2,182 passed/17 deselected
(249.19초)·git diff --check를 통과했다. 실제 사용자 자료나 운영 DB/수집/주문 실행 검증은 아니다.

남은 우선순위는 운영 발동/해제·SMA120 지속의 정본 일치 설계와 초기 상태 이관 경계다.
그 다음 전체 전술의 source 재계산, cycle 만료/재시작·SGOV/방어 매도/결제·Hard Cap/M1/
FIFO·기업행사·환전/세금·동일 조건 벤치마크 통제군으로 확장한다.
실제 vintage/원천 선택과 수집 실행·실자료 OOS는 별도 자료/승인 범위다.
생산 승격·UNSET 기준·자동 주문이나 연구의 인과 기여도를 인증하지 않는다.

