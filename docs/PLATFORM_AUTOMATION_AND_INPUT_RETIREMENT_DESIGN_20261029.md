# 운영 안정화·원본 지표 자동화·수동 입력 종료 설계

작성일: 2026-10-29 KST · 검토 기준 코드: `546ccb4` · 상태: **설계 초안 / 미구현**

2026-10-30 진행: W01/W02 첫 구현 뒤 W04/IA2 후보 기반을 구현했다.
[IA2 구현·실제 원본의 미확인 범위](MACRO_CANDIDATE_FOUNDATION_20261030.md)를 따른다.
아래 초안 표기는 10/29 시점이며 자동 수집·생산 전환·폼 종료 완료를 뜻하지 않는다.

후속 [IA3 부분 대조](AAII_SOURCE_REVIEW_20261030.md)는 PC 원본 접근 차단과 날짜/정밀도 차이를 확인했다.
원본 확보·자연 발표·운영 전환·폼 종료 조건은 계속 유지한다.

2026-11-01 [ISM·FMS 선택 원문 입력 보조](MONTHLY_SOURCE_INPUT_ASSISTANCE_20261101.md)를 구현했다.
같은 순수 검토를 Streamlit과 본인 API/PC·모바일에서 사용한다. 확인형 보조이며 무인 수집/폼 종료는 아니다.
공급경로 검토·운영 미적용·실제 원문 대조 잔여는 해당 기록을 따른다.

전체 잔여 과제의 순서·의존성·운영/연구 구분은
[통합 실행 설계](PLATFORM_INTEGRATED_REMAINING_WORK_DESIGN_20261029.md)를 따른다.
이 문서는 그중 W01/W02/W04/W13의 상세 명세이며 단계 코드는 `IA0~IA6`으로 구분한다.

이 문서는 사용자의 “구체 설계 시작, 자동 수집 가능하면 Streamlit 수동 입력 항목 삭제까지
포함” 요청을 구체화한다. 이번 작업에서 작성하는 것은 이 설계서다. 코드 구현, 실제 자료
수집·백필, DB/설정/예약 변경, 폼 삭제, 원격 배포를 수행한 것으로 해석하지 않는다.
대용량 전송·구 코드 조사와 이번 운영 장애를 함께 배치하되 지표 자동화의 세부 구현을 우선 명세한다.

## 1. 목표와 완료 모습

1. 운영 PC가 깨어 있는 동안 기존 서버·백업·감시가 자연 예약으로 지속된다.
2. 원본 지표를 자동으로 확보·검증할 수 있으면 사용자가 같은 수치를 다시 입력하지 않는다.
3. 자동 전환된 지표의 Streamlit 숫자·날짜·메모 입력 폼과 저장 버튼을 제거하고 조회 카드로 바꾼다.
4. 공통 PC·모바일 앱도 같은 상태를 사용해 중복 수동 입력 경로를 남기지 않는다.
5. 과거 수동 행, 메모, 감사, 확인서, 동결 판단 입력, ZIP/capsule/hash는 보존한다.
6. 자동 수집 실패를 오래된 수동 값·0·다른 지표로 감추지 않는다.

원본 수집 방식의 변경과 전략 지표의 교체는 다른 작업이다. AAII→VIX, ISM→CFNAI,
기관 현금비중→MMF 잔고 치환은 이번 원본 자동화 설계의 기본안에 포함하지 않는다.
그 경우에는 지표 정의·소비자·임계값·연구 검증·사용자 승인까지 별도 변경표가 필요하다.

자동 주문 OFF, `adaptive_growth_v2 / M1_POLICY_TRANSITION_LIVE`, 기존 수치와 `UNSET`,
새 generation/자동 shadow/생산 전환 경계, 300초 금융 기록 수용 gate는 유지한다.

## 2. 확인한 현재 코드와 설계 영향

| 현재 사실 | 확인 파일 | 설계에 미치는 영향 |
|---|---|---|
| 임금은 이미 `ATLANTA_WAGE`→`FRBATLWGT3MMAUMHWGO`로 자동 수집 | `config.py`, `collectors/fred.py` | `ATL_WAGE`라는 새 중복 키·수집기를 만들지 않음 |
| NY Empire·Philly Fed·CFNAI도 이미 자동 수집 | `config.py`, `pages/02_manual_input.py` | 원본 ISM과 구분하는 보조 지표로 유지 |
| 실제 수동 분류는 AAII·ISM 제조·ISM 서비스·BofA FMS 네 가지 | `manual_observations.py` | 자동 전환/폼 종료는 지표별로 수행 |
| AAII 판단 함수는 `manual_indicators`에서 최신 값을 조회 | `analyzers/regime.py:_get_manual`, `_judge_extreme_fear` | 수집기만 추가하면 판단은 계속 옛 수동 행을 읽으므로 공통 읽기 경로 전환 필수 |
| AAII와 VIX를 각각 검사하는 동시 극단공포 조건 | 방법론 §11, `config.py:EXTREME_FEAR`, `docs/THRESHOLDS.md` | VIX를 AAII 자리에 넣으면 독립 조건이 사라짐 |
| Streamlit 폼은 `save_manual` 직접 경로 사용 | `pages/02_manual_input.py`, `database.py` | 운영 `API_ONLY`에서 직접 쓰기 권한을 다시 열지 않음 |
| 새 앱/API에도 같은 네 지표의 조회·수정 기능이 있음 | `platform_ui_data.py`, `platform_observation_commands.py`, `web/src/ObservationCommands.tsx` | Streamlit만 정리하면 중복 입력 경로가 남음 |
| 수동 근거는 v13 불변 감사/확인서와 행 hash에 연결 | `platform_observation_commands.py`, `docs/PLATFORM_OBSERVATION_COMMANDS.md` | 자동 수집을 사용자 수동 확인서인 것처럼 저장하면 안 됨 |
| 자동 상태 패널은 저장 날짜를 표시 | `pages/02_manual_input.py:_market_latest` | 원천 관측기간·발표·확보·저장 날짜를 나누어 표시 |
| 지표 정의가 config 목록과 수동 사전에 중복 | `config.py:MANUAL_INDICATORS`, `manual_observations.py:INDICATORS` | 신규 사전은 단일 정본, 기존 인터페이스는 파생/호환 처리 |

현재 코드의 AAII 수동 최신값 조회에는 자체 만료 판정이 없고, 별도 health 점검은 14일을 사용한다.
따라서 새 resolver에 만료 차단을 추가하는 것은 단순 UI 정리가 아닌 **입력 품질 소비 변경**이다.
아래 단계에서 별도로 비교·검증하며, 현재 전략의 수용 기준을 임의 확정하지 않는다.

이 표는 확인한 핵심 경로다. 반사 호출·설치·역사 재생을 포함한 전체 삭제 안전성 인증은 아니다.

## 3. 원본별 수집 가능성과 폼 종료 결정

| 지표 / 유지할 키 | 원본 확보안 | 현재 설계 결정 | 수동 폼 종료 시점 |
|---|---|---|---|
| 임금 `ATLANTA_WAGE` | 기존 FRED 3개월 평균·비가중 중앙값 시리즈 유지 | 이미 자동. 단월/평균/가중 시리즈로 교체하지 않음 | 해당 수동 폼은 원래 없음. 상태 표시 개선만 |
| AAII `Bull-Bear Spread` | AAII 공식 주간 결과 또는 사용이 허용된 공식 다운로드 | 첫 자동화 후보. 익명 접근/이용 범위·실제 응답 형식은 수집기 사전 검증 대상 | 원본 검증·공통 소비 연결·자연 발표 비교 통과 후 `AUTO_PRIMARY` 전환과 같은 배포에서 제거 |
| `ISM_MANUFACTURING` | 허가된 원본 데이터 공급 API/파일 | 공급 경로·사용 범위 확인 전 `MANUAL` 유지 | 원본 공급 경로가 확보되고 동일 의미·시점 검증을 통과한 뒤 |
| `ISM_SERVICES` | 제조업과 같은 승인 공급 경로, 서비스업 시리즈를 별도 검증 | 제조업과 독립 전환 가능 | 해당 서비스업 원본의 검증 완료 뒤 |
| `BofA_FMS_CASH` | 사용자가 확보한 원본 보고서/허용된 공급 경로 | 공개 무료 공식 API를 확인하지 못함. 우선 확인형 입력 보조 | 원본 현금비중 자동 공급이 검증되거나 별도 지표 종료 변경이 승인된 뒤 |

### 원본 접근의 경계

- AAII 공식 공개 주간 결과와 회원용 전체 역사 자료는 구분한다. 로그인·유료 접근이 필요하면
  자동 가입·결제·세션 복사·접근 제한 우회를 하지 않는다. 공식 최신 관측 1건 확보와 역사 백필은 별도다.
- ISM 공식 이용조건에는 봇 등을 통한 자동 수집 제한이 있다. 현재 웹 페이지를 직접 긁거나
  비공식 API를 우회 호출하는 방식을 기본안으로 삼지 않는다. 허가된 공급 경로를 먼저 확인한다.
- DBnomics의 `ISM/pmi` 존재만으로 최신성·전체 범위·원본 이용 권한을 보증하지 않는다.
  본 조사에서는 페이지의 가져온 날짜와 API 접근 제약 때문에 운영 공급원으로 인증하지 않았다.
- NAAIM 공식 무료 페이지는 현재 3개월 지연을 명시한다. 무료 최신 대체재로 선정하지 않는다.
- `WRMFNS`는 소매 MMF 달러 잔고, AAII 자산배분은 개인 투자자 현금비중이다.
  BofA 기관 현금비중의 기존 3.5%/5% 조건에 넣지 않는다.

### 확인형 입력 보조

ISM/FMS는 사용자가 보관한 허용 원문을 **명시 선택**한 뒤 지표·대상월·발표일·값 후보·근거 위치를
로컬에서 추출할 수 있다. 첫 구현은 결정론 파서와 확인 화면으로 한정한다. 선택한 파일 SHA가
바뀌면 후보를 폐기한다. 모호한 복수 수치·현재/전월 혼동·단위 미확정은 저장하지 않는다.
사용자가 최종 수치를 확인한 뒤에만 기존 API의 감사·CAS·ACK 경계를 거쳐 저장한다.
외부 AI 전송이나 유료 API를 필요조건으로 만들지 않는다. 이 경로는 완전 자동으로 표시하지 않는다.

## 4. 중앙 지표 사전과 상태 전이 — 신규 코드 제안

제안 파일명은 미구현이며 최종 명칭은 구현 검토에서 확정한다.

`indicator_registry.py`를 분류·표시·수집 경로·입력 가능 여부의 단일 정본으로 둔다.

| 사전 필드 | 계약 |
|---|---|
| `keyword`, `label_kr` | 기존 안정 키·한글 표시명 유지 |
| `unit`, `frequency` | AAII는 percentage points, ISM은 지수, FMS·임금은 각각 정해진 비율 단위 |
| `source_id`, `source_series` | 공급자와 정확한 시리즈. 다른 원본을 같은 키로 대체하지 않음 |
| `input_mode` | `MANUAL` / `AUTO_CANDIDATE` / `AUTO_PRIMARY` |
| `source_policy_revision` | 경로·정의·신선도·소비자 선택의 버전. 값 자체의 revision과 구분 |
| `release_policy` | 원천 달력·시간대와 확인된 유예 정책. 미확정은 미확정 상태 유지 |
| `new_manual_write_allowed` | 새 수동 저장 허용 여부. 과거 조회/정확 replay 허용과 분리 |

상태 전이는 다음 순서다.

1. `MANUAL`: 현재 수동 행이 권위. 자동 원본을 소비하지 않는다.
2. `AUTO_CANDIDATE`: 자동 원본은 별도 후보로 확보·대조한다. 생산 판단은 현행 경로를 유지한다.
3. `AUTO_PRIMARY`: 검증한 자동 관측만 현재 읽기의 권위가 된다. 일반 수동 폼과 새 수동 저장을 종료한다.

`AUTO_PRIMARY` 승격은 원본 파서 성공만으로 자동 실행하지 않는다. 확인한 데이터·소비자 비교 결과를
근거로 지표별 전환을 결정한다. 장애 시 `MANUAL`로 조용히 자동 복귀하지 않는다.
모드 선택 UI가 필요하면 정본 코드+한글 선택 위젯을 사용하며 추천값을 자동 확정하지 않는다.

`config.py:MANUAL_INDICATORS`와 `manual_observations.INDICATORS`를 단순 삭제하지 않는다.
역사 코드가 필요로 하는 메타데이터/검증 스펙은 호환 투영으로 제공하고, **현재 편집 가능 목록**은
별도 함수로 파생한다. 삭제된 입력 항목과 삭제된 도메인 키를 혼동하지 않는다.

## 5. 자동 원본의 확보·파싱 계약

### AAII 첫 어댑터

제안: `collectors/aaii.py`의 순수 파서와 명시 네트워크 어댑터를 분리한다.

- 허용한 공식 HTTPS origin/경로만 사용한다. 리다이렉트는 허용 origin을 다시 검사한다.
- HTML/공식 파일을 구분하고 로그인 화면·오류 문서·예상 밖 MIME·과대 응답을 거절한다.
- Bullish/Neutral/Bearish와 조사 대상 주를 같은 발표 행에서 읽는다. 첫 숫자/첫 표를 추정 선택하지 않는다.
- 각 비율 0~100, 합계의 반올림 일관성, 결측·중복 주·미래 기간·역순·표제/열 변형을 검사한다.
  합계 허용 오차는 원천 표기 정밀도로부터 도출하고 검증 사양으로 명시한다.
- 비율을 0~1로 제공하는 파일은 명시된 스키마에 따라서만 한 번 변환한다. 값 크기로 단위를 추측하지 않는다.
- Bull-Bear는 두 비율의 차이이며 저장 수치의 의미는 `%p`다. 기존 -30/30과 비교할 숫자 스케일을 유지한다.
- 조사 종료일, 실제 발표 시각, 확보 시각을 구분한다. 웹 페이지 날짜를 자동으로 발표 시각으로 올리지 않는다.
- 발표 시각 미확인은 null+사유로 기록한다. 과거 관측을 “당시 공개된 값”으로 소급 인증하지 않는다.
- 요청은 명시 worker에서만 수행한다. 제안 시작 상한: 연결 5초·응답 대기 15초·전체 시도 30초,
  최대 1회 재시도·전체 어댑터 60초. 이 수치는 구현 전 부하/플랫폼 예산 검사로 확정할 운영 후보다.
- 401/403/차단/형식 변형은 우회나 반복 요청으로 해결하지 않는다. 실패 종류만 안전하게 기록한다.

신규 요청을 하루마다 전체 역사 파일로 반복하지 않는다. 마지막 검증 관측과 원천의 최신 발표 주를
비교해 같은 발표는 재사용하고, 지연/수정도 새 관측 revision으로 분리한다.
기존 09:00/15:00 수집 기회를 재사용하는 안을 우선 검토하며 별도 예약은 기본으로 추가하지 않는다.
발표 직후 시간 내 확보 보장은 별도 서비스 수준 결정이며 최초 구현이 보장하지 않는다.

### 수집 위치

정상 자동 수집은 기존 `COLLECTOR` 신원·지정 기록자·동일 DB lease 안에 통합한다.
`fetch_aaii`는 선택 원천 단계로 분리하고, 선택 원천 실패를 전체 수집의 critical 실패로 올리지 않는다.
네트워크와 파싱을 먼저 완료하고 짧은 저장 transaction으로 값/출처를 함께 쓴다.
lease 재확인·기존 collector heartbeat/예산을 지킨다. UI/조회 API/MCP import에서 fetch·DDL는 0이다.

후보 검증 단계는 운영 collector에 연결하지 않는다. 합성 fixture→허용 공개 원본의 한정 읽기→
비공개 후보 대조→운영 연결 순서로 진행하며 실제 운영 수집 연결은 별도 실행 범위다.

## 6. 저장·출처·복구 계약

### 초기안: 기존 v14 스키마 재사용

`AUTO_CANDIDATE`의 원문/파싱 결과는 private 후보 artifact에만 둔다. 일반 `load_latest` 등으로
생산 입력에 새는 것을 막기 위해 후보 수치를 canonical market 행이나 수동 행에 섞어 저장하지 않는다.
이후 아래 전환 절차의 검증된 첫 자동 관측 발행과 후보 수집을 구분한다.

- 자동 primary 값은 기존 `market_indicators`와 `indicator_meta`에 저장한다.
  AAII도 기존 안정 키 `Bull-Bear Spread`를 유지하되 수동 테이블과 혼동하지 않는다.
- `date`는 materialization 기준일이다. 원천 조사 주/대상월은 `observation_date` 및 구조화 근거에 둔다.
- `source`, `source_series`, `retrieved_at`, `run_id`, `fetch_status`, `derivation_version`을 원자 저장한다.
- `inputs_json`에는 raw SHA, 파서 버전, 원천 기간, 단위, 발표 시각/미확인 사유,
  공급 경로 revision, 후보/검증 역할, 변환 입력을 보관한다. 사용자 메모에 JSON을 끼워 넣지 않는다.
- 단일 날짜/키 projection은 수정 이력 전체를 보관하는 저장소가 아니다.
  같은 날짜 원문 수정도 검증 원문/manifest를 새 hash로 보존한 후 현재 참조만 갱신한다.

원문/manifest 제안 위치: `logs/indicator_sources/<source_id>/<sha256>/`의 새 불변 파일.
경로 탈출·심볼릭 링크·부분 파일·같은 이름 덮어쓰기를 차단하고 고정 크기 제한을 적용한다.
원문 저장 성공 후 DB가 실패하면 미참조 파일을 보존한다. 정리 목적으로 즉시 삭제하지 않는다.
현재 DB/공통 snapshot에서 필요한 판단 입력과 출처 hash를 읽으며 과거 raw 파일을 임의 경로로 열지 않는다.

처음에는 새 migration을 요구하지 않는 안을 우선한다. 완전한 append-only 발표 revision 원장이
필요해지면 별도 설계·명시 migration으로 다룬다. 앱 시작 시 테이블을 자동 생성하지 않는다.

### 복구 연결

새 근거 보관 경로와 중앙 경로 선택 revision이 실제 운영에 생기면 기존 private kit의 선택 자산에
반영하고 선택 원문·DB 참조의 일치/누락 검사를 추가한다. 키·인증은 기존 보호 경로를 유지한다.
이번 설계나 이후 문서 커밋에 맞춰 과거 kit/source-at-capture/hash를 갱신하지 않는다.
완료한 1,922파일 복원은 다시 수행할 선행 시험이 아니다. 새로 추가된 자료 범위만 검증한다.

## 7. 공통 읽기와 생산 연결

제안 `indicator_observations.py`:

`read_effective_observation(connection, keyword, as_of, purpose)`는 **호출자의 같은 읽기 transaction**으로
경로 선택과 관측을 반환한다. 새 연결·쓰기·외부 fetch를 만들지 않는다.

반환 계약은 값, 단위, 원천 기간, 발표/확보 시각, 근거 SHA, 선택 경로 revision,
현재 사용 가능 여부와 사유, 과거/후보 여부를 포함한다.

| 경로 | 조회·사용 규칙 |
|---|---|
| `MANUAL` | 현행 수동 값/미확인 근거 의미를 보존. 신규 품질 차단은 별도 변경으로 검토 |
| `AUTO_CANDIDATE` | 생산 결과는 수동 기준. 자동값과 차이·시점만 비교 |
| `AUTO_PRIMARY` 정상 | 승인한 정의·기간·품질을 만족하는 자동 관측 사용 |
| 최신 fetch만 실패 | 직전 검증 관측이 승인한 신선도 범위 안이면 그 관측과 실패 상태를 함께 제공 |
| 만료/변형/미확인 | 값 사용 불가와 이유를 반환. 임의 0·다른 지표·낡은 수동 행으로 대체하지 않음 |

AAII 연결 대상은 `_get_manual`의 해당 소비자, 극단공포 조건, 패킷/설명용 문맥과 조회 카드다.
공통 패킷/증거 캡처에 선택 값·출처·경로 revision이 포함돼 같은 snapshot에서 재현돼야 한다.
기존 임계 `F&G≤20 / Bull-Bear≤-30 / VIX≥30`과 Yellow SCOUT 한정 의미는 보존한다.
자동 원본으로 만료된 AAII 입력이 사용 불가이면 AAII 조건은 미충족/미확인으로 표시한다.
이 사유만으로 시장을 Red로 바꾸거나 전체 신규 주문을 막는 새 규칙을 만들지 않는다.

14일은 현재 health의 경고 기준이며 자동 primary의 확정된 생산 TTL이 아니다.
발표 일정/관측기간에 근거한 신선도 규칙과 경고/소비 차단의 구분을 구현 전에 확정한다.
후보 단계에서는 같은 입력의 기존 결과와 차이를 보고하고 생산 전환을 실행하지 않는다.

기존 DB/WAL 자료 변경과 runtime source guard를 재사용하되 새 module이 동결 runtime/capsule·
source fingerprint에 포함되는지 확인한다. 과거 캡처의 SQL/행·runtime/hash는 그대로 보존한다.
현재 수집기로 옛 자료를 다시 받아 과거 판단을 재현했다고 표시하지 않는다.

## 8. Streamlit 수동 입력 폼 제거 — 명시 포함 범위

`pages/02_manual_input.py` 전체 페이지를 삭제하지 않는다. 현금 요약, 개인 비용·위험헌법,
전환 조회, 다른 입력 기능은 별도 소비자다.

### 지표별 전환

| 상태 | 일반 화면 | 저장 경로 |
|---|---|---|
| 수동 | 현행 지표의 구조화 입력/상태 | 현재 운영에서는 공통 기록 앱의 API 경계 사용. Streamlit 직접 쓰기를 다시 열지 않음 |
| 자동 검증 중 | 현행 사용 경로 + 읽기 전용 대조 카드 | 자동 후보의 production 저장/사용은 비활성 |
| 자동 전환 완료 | **숫자·날짜·메모 입력 폼과 submit 버튼 제거**, 원본값/상태 카드 | 일반 수동 저장 없음 |
| 자동 전환 후 장애 | 마지막 검증 관측, 원천 기간, 지연·확인 필요 사유 | 숨은 직접 입력 폼을 자동으로 열지 않음 |

자동 카드에는 값·단위·원천 대상 주/월·발표/확보 시각·출처·검증/갱신 상태를 보여준다.
내부 hash/정책 코드/transport 옵션을 일반 사용 흐름에 늘어놓지 않는다.
UI 상태는 중앙 안정 코드와 한글 라벨로 제공하고 페이지별 자유문 목록을 복제하지 않는다.
예: `CURRENT` 정상, `AWAITING_RELEASE` 새 발표 대기, `DELAYED` 갱신 지연,
`REVIEW_REQUIRED` 확인 필요, `ARCHIVED` 보관 자료. 실제 소비 가능 여부는 별도 근거를 사용한다.

첫 종료 대상은 원본 검증과 소비 연결이 완료된 **AAII 한 항목**이다.
ISM/FMS는 각각 준비된 뒤 동일 구조로 종료한다. 전부 준비되기 전 네 폼을 일괄 삭제하지 않는다.
임금은 이미 자동이므로 없던 임금 수동 폼을 삭제했다고 보고하지 않는다.

네 항목이 모두 종료되면 `_save_manual_value`, 전용 form/session/toast 코드, 발표일 helper 등은
실제 남은 호출처를 검사한 뒤 정리한다. 공용 사용자 제약·현금·역사 reader까지 묶어 삭제하지 않는다.
`MANUAL_INDICATORS`라는 이름의 사전 자체를 제거해 과거 키 해석을 깨지 않게 한다.

### 삭제 완료 검증

- 자동 primary 항목의 number/date/text 입력과 submit이 실제 위젯 트리에 없음.
- 카드/근거/원천 날짜 조회는 유지되고 페이지 진입·rerun의 DB write/DDL/네트워크는 0.
- 남은 수동 항목·사용자 제약·현금 요약과 활성 메뉴 9개가 동작함.
- 원본 실패/지연 화면에서 입력 폼이 다시 나타나거나 낡은 값이 “정상”으로 승격되지 않음.

## 9. PC·모바일 앱/API와 역사 호환

- `platform_ui_data.form_options`는 지표 전체 메타데이터와 현재 편집 가능 목록을 분리한다.
  자동 primary는 새 수동 입력 선택지에서 제외하고 조회·보관 이력에는 계속 표시한다.
- `web/src/ObservationCommands.tsx`는 선택 가능한 수동 항목만 렌더링한다.
  항목 0개면 해당 입력 종류를 일반 메뉴에서 제거하되 개인 제약 입력은 유지한다.
- 모든 입력 경로는 같은 registry를 사용한다. UI 숨김만으로 저장 권한을 통제하지 않는다.
- 서버는 자동 primary에 대한 **새** `MANUAL_OBSERVATION_SET`을 명확한 오류로 거절한다.
  경로 revision 전환 뒤 낡은 preview도 최종 저장 단계에서 다시 검사한다.
- `INDICATOR_DATE` 역사 조회, 기존 대상 키 검증, 저장 확인서 GET, 감사/행 hash 해석은 유지한다.
- 기존 UUID·본문의 정확 replay는 기존 확인서를 반환한다. 새 권한 검사 때문에 원래 확인서를
  잃거나, replay를 새 저장으로 재실행하지 않는다. 같은 UUID의 다른 본문은 기존대로 거절한다.
- `platform_commands.execute`의 기존 확인서 조회 이전에 변동하는 “편집 가능 지표” 목록을
  적용하지 않는다. 스키마/역사 키 검증과 새 쓰기 허용을 분리한다.
- 새 preview/target snapshot에는 선택 경로 revision을 결속하고 최종 저장에서 재대조한다.
  이미 보관된 확인서·감사의 원래 JSON/hash는 새 필드로 재작성하지 않는다.
- 자동 수집은 수동 명령을 가짜 사용자로 호출하지 않으며 `USER_DECLARED_NOT_SOURCE_VERIFIED`
  감사와 자동 원본 검증을 섞지 않는다. 기존 금융 ACK/원자 저장·파생 재개 계약은 유지한다.

권한 있는 별도 정비/롤백이 필요하면 검토한 경로 revision 전환으로 수행한다.
일반 화면에 “비상용 숨은 수동 폼”을 상시 남겨 자동/수동이 경쟁하도록 하지 않는다.

## 10. 발표일·신선도와 설명 정비

- AAII는 조사 대상 주와 목요일 발표 시점을 구분하고 `America/New_York`의 DST를 처리한다.
  실제 발표 시각을 확인하지 못하면 정각을 만들어 저장하지 않는다.
- ISM의 공식 일정은 제조업 첫 영업일, 서비스업 셋째 영업일이다.
  `config.py`의 수요일/금요일 설명과 UI의 단순 월~금 helper를 실제 공식 일정과 대조해 정비한다.
  미국 공휴일을 한국 달력 또는 NYSE 거래일만으로 무조건 추정하지 않는다.
- FMS의 “셋째 화요일”을 미검증 확정 달력으로 쓰지 않는다. 확인한 발표 사실/대상월을 사용한다.
- 자동 패널에서 오늘 수집됐다는 이유만으로 월간 관측이 오늘 발표된 것처럼 표시하지 않는다.
- CFNAI 단월과 `CFNAIMA3`의 3개월 평균을 구분한다. 현재 -0.7 관련 설명/소비의 일관성은
  별도 영향 조사 대상이며 이번에 시리즈나 생산 수치를 조용히 교체하지 않는다.
- health의 네 수동 키 점검은 편집 경로에 맞춰 분기한다. 자동 primary에 “수동 입력 누락”을
  계속 표시하지 않고 원천 기준 신선도를 검사한다.

## 11. 절전·복귀 지연 안정화 묶음

2026-10-29 운영 읽기 점검에서 절전 구간과 복귀 후 예약 재개 지연을 관찰했다.
현행 운영 작업 5개의 `StartWhenAvailable=True`, `WakeToRun=False`를 확인했다.
유휴 절전 제한은 이미 0이었다. 절전 요청의 실제 사용자/의도와 재개 지연의 세부 원인은 미확정이다.

1. 제한된 OS/TaskScheduler 이벤트로 절전 요청, wake, task dispatch, 첫 monitor,
   snapshot capture, cloud ACK, 실제 새 기록 수용 시각을 구분한 타임라인을 만든다.
2. 상시 가동 운영과 의도적 절전 허용을 구분해 전원 운영안을 결정한다.
   유휴 절전을 다시 0으로 설정하는 것만으로 수동/앱 절전 요청이 해결됐다고 하지 않는다.
3. 코드 후보는 **기존 BACKUP/MONITOR 작업에 검증된 resume 이벤트 trigger 추가**다.
   이벤트 중복·현재 실행 중이면 `IgnoreNew`/기존 lock으로 겹침을 막는다.
4. `WakeToRun`은 주기마다 PC를 깨우는 전원 정책을 수반하므로 자동으로 켜지 않는다.
   resume 이벤트 trigger와 동일 기능으로 설명하지 않는다.
5. 알림 worker는 감시·ACK 확인 뒤 기존 outbox를 처리한다. 지연 사건의 발생/복구와
   실제 전달 시각을 구분하되 기존 token/수신자·binding·이력은 보존한다.
6. 서버가 건강하면 재시작하지 않는다. resume 처리에서 DB 이관·수집/백필을 임의 실행하지 않는다.
7. `setup_server_unattended.ps1`, `inspect_server_environment.ps1`, 관련 계약 시험을 같이 수정한다.
   새 trigger를 inspector가 잘못된 정의로 판정하지 않도록 정확히 검증한다.

검증은 XML/모의 이벤트와 중복 dispatch부터 시작한다. 실제 절전 재현은 이번 관찰에 대한 새 범위로
일정/복구 수단을 갖춘 뒤 수행한다. 완료한 재부팅·Telegram·로그아웃 보류를 재시험으로 대체하지 않는다.
300초 gate와 기존 감시 stale 기준은 유지한다. 전체 RPO/RTO 인증과 구분한다.

## 12. 대용량 복구 전송 정식화 묶음

| profile | 대상 | 제안 상한 |
|---|---|---|
| 기존 정기 DB 백업 | 기존 짧은 주기 전송 | 현행 idle 30초 / 프로세스 90초 유지 |
| 명시 선택 대용량 복구 | 기존 암호문+최소 envelope | 검증된 일회성 조건을 정식화: 1Mi 청크 / idle 120초 / copy 600초 |
| 원격 메타데이터 조회 | 정확 객체 stat/hash | 짧은 별도 상한 유지. 대용량 copy 예산을 모든 명령에 전파하지 않음 |

`drive_backup.py`의 검증 runner를 재사용하는 유한 profile factory를 만들고,
`recovery_vault.deliver/retrieve`의 기본/명시 profile 연결을 구분한다.
호출자가 임의 rclone 인수·무한 timeout·root/scope override를 전달하는 통로는 만들지 않는다.

실패 단계, wall/idle/connect timeout 종류, 종료 코드, 크기, 경과 시간만 안전하게 기록한다.
raw stderr·계정·인증·토큰·전체 private 원격 locator는 UI/Git에 출력하지 않는다.
불명 업로드는 기존 객체 ID·크기·provider hash와 고정 local SHA를 먼저 대조한다.
일치→재전송 생략 후 전체 근거 재검증, 불일치/복수→중단, 부재→명시 재시도 검토다.
같은 암호문을 보존하며 자동 재암호화·중복 전송·삭제로 문제를 덮지 않는다.

검증 대상: wall/idle timeout, 부분 업로드, 이미 있는 일치/불일치 객체,
local 변경, envelope 변경, size/hash 불일치, 성공 read-back, 정기 profile 비변경.
이미 성공한 같은 236MB 암호문 왕복 전체를 기본 필수 시험으로 반복하지 않는다.

## 13. 실제 삭제 후보 조사 묶음

산출물은 `경로/심볼 → 활성 UI·API → CLI/설치/예약 → 복구 → 시험 → 과거 replay/capsule →
보존 근거/정리 후보 → 대체 확인 → 위험/검증` 표다. 정적 import 0만으로 후보를 확정하지 않는다.

이번 입력 종료와 연결된 첫 조사 대상은 네 Streamlit 폼의 전용 helper·분류 중복·옛 안내다.
기존 `advisor/` 공통 엔진, provider 호환, 구전략 replay, `manual_indicators` 공용 테이블,
사용자 제약/현금 기록은 이름만 보고 묶어 삭제하지 않는다.
현재·과거 worktree도 별도 소유/복구 의존성이 있으므로 이 조사로 강제 정리하지 않는다.

실제 삭제는 해당 지표의 대체 경로·역사 호환·사용처 검증이 닫힌 범위로만 후속 진행한다.

## 14. 변경 영향표와 의미 있는 검증

| 변경 | 대상/새 제안 | 핵심 검증 |
|---|---|---|
| 중앙 사전 | 제안 `indicator_registry.py`, 기존 config/수동 사전 | 키/별칭 중복 없음, 역사 키 보존, 모드별 편집 목록 |
| 원본 확보 | 제안 `collectors/aaii.py`, `collect_all.py` | 같은 발표 행/단위/기간, 차단/변형/timeout, 선택 stage/lease, import I/O 0 |
| 값·근거 저장 | 기존 market/meta, 제안 private artifact 저장 | 값·lineage 원자성, 실패 rollback, 같은 날 수정 근거 보존, 링크/경로 탈출 차단 |
| 공통 소비 | 제안 `indicator_observations.py`, regime/문맥/패킷/health | 같은 transaction, 후보 무영향, AAII 원본 동등 입력, 만료/결손 fail-closed, 전략 수치 불변 |
| Streamlit 종료 | `pages/02_manual_input.py`와 관련 UI | 자동 폼의 실제 부재, 대조/조회 유지, 다른 입력 보존, load/rerun 무쓰기·무네트워크 |
| PC·모바일/API | `platform_ui_data.py`, `platform_observation_commands.py`, `platform_commands.py`, `web/src/ObservationCommands.tsx` | 새 수동 쓰기 거절, 낡은 preview 차단, 기존 receipt GET/정확 replay·UUID 충돌 보존 |
| 동결/복구 | `decision_snapshot.py` 소비자·runtime fingerprint/캡처·kit inventory | 새 의존 포함, 과거 hash 불변, 자료 변경 세션 차단, 새 근거의 사본 복원 |
| 운영 resume | setup/inspector/기존 workers | XML 정의 일치, 중복 trigger/lock, ACK 전 저장 차단, 건강한 서버 무재시작 |
| 전송 profile | `drive_backup.py`, `recovery_vault.py` | 정기 예산 유지, 큰 copy만 상한 확대, 불명 원격 대조·중복 방지 |

관련 기존 시험: `tests/test_platform_observation_commands.py`, `tests/test_platform_ui_data.py`,
`tests/test_input_governance.py`, `tests/test_native_context.py`, `tests/test_fred_resilience.py`,
`tests/test_unattended_contract.py`, `tests/test_server_notifications.py`,
`tests/test_drive_backup.py`, `tests/test_recovery_vault.py`.
새 원본 파서·공통 읽기·폼 종료 회귀 시험은 실패 조건을 중심으로 추가한다.

운영 설정·DB·인증을 개발 worktree에 복사하지 않는다. 임시 fixture/SQLite 격리에서 먼저 검증한다.
각 구현 묶음은 마지막 소스를 고정한 뒤 전체 Python compile + `pytest -m "not live_api"`를 통과하고
커밋한다. 동일 source/environment receipt를 재사용해 master 반영 후 전체 시험을 중복하지 않는다.
이번 초안에는 실행 코드 변경이 없어 전체 시험/운영 재시험을 실행하지 않는다.

## 15. 실행 순서와 각 묶음의 종료 기준

| 순서 | 묶음 | 완료 기준 | 운영/삭제 경계 |
|---|---|---|---|
| IA0 | 이번 설계 | 소비 경로·source 상태·폼 종료 조건·검증/복구 계획을 검토 가능 문서로 작성 | 이 문서만. 실제 코드/운영/삭제 미실행 |
| IA1 | 운영 복귀 설계 보강·전송 profile | 실제 지연 원인 범위를 더 좁히고 profile/진단을 fixture로 구현·검증 | 예약·전원 적용/실자료 전송은 분리 |
| IA2 | 중앙 사전·공통 읽기·AAII 파서 | `MANUAL` 기본 결과 보존, 합성/한정 원본 비교, 기존 기록·권한 호환 | 아직 폼 제거/생산 소비 전환 안 함 |
| IA3 | AAII 후보 운영 대조 | 최근 정식 발표 및 이전 발표의 원본/파서 결과 대조, 다음 자연 발표 주기의 후보 확보 확인, 실패/지연·범위 검증 | 기간을 임의 축소해 “안정 자동화” 선언하지 않음 |
| IA4 | AAII 전환 + 입력 폼 종료 | 같은 입력의 판단 비교·신선도 결정, Streamlit/PC·모바일/API 새 쓰기 종료·역사 호환 통과 | 전환과 폼 제거를 같은 검토/배포 단위로 수행 |
| IA5 | ISM/FMS 경로별 후속 | 허가된 원본 공급 또는 확인형 입력 보조 검증 | 완전 자동인 지표만 IA3/IA4 조건으로 폼 종료 |
| IA6 | 구 코드 정리 | 전용 helper/중복의 전 소비자·복구/시험 참조 종료 근거 | 검토한 코드 범위만 삭제, 개인 자료·과거 hash 보존 |

IA3의 발표 비교는 데이터 운영 확인이다. 전략의 90관측/OOS·수용 기준 `UNSET`을 채우거나
새 generation/자동 shadow를 활성화하는 근거가 아니다. 원본 접근이 막히면 해당 항목은 미확인으로 남긴다.
새 봇·계정·Advisor·종결 상담 시험을 이 묶음의 선행조건으로 재요청하지 않는다.

## 16. 전환·복구와 승인 단위

- 구현은 별도 `codex/*` worktree, 검증 뒤 커밋, master에는 `--ff-only`를 따른다.
- 운영 전환 전 현재 지표 경로 revision, 최신 검증 관측·근거·기존 수동 행을 읽기 대조한다.
- 전환 사전조건을 만족한 첫 자동 관측은 명시된 기록 중단/lease 경계에서 기존 COLLECTOR
  저장 계약으로 발행한다. 이때까지 생산 선택은 수동으로 유지하며 승인된 발행 근거를 따로 남긴다.
  후보 수집을 canonical 저장으로 조기 승격하거나 API가 임시로 COLLECTOR 권한을 얻도록 하지 않는다.
- 발행 값/lineage/hash를 확인한 뒤 source 경로 전환과 UI/소비자 코드를 함께 적용한다.
  구 프로세스는 자동 hot reload를 가정하지 않고 기존 서버/MCP의 코드 갱신 경계를 검토한다.
  이 전환에는 실제 DB 발행·필요한 서버 갱신의 명시 실행 범위가 필요하며 이번 초안에서는 수행하지 않는다.
- 새 consumer 배포와 UI 종료는 같은 버전으로 묶어 “버튼만 없어지고 값은 안 들어오는” 상태를 막는다.
- 장애 복구는 검토한 source 경로 revision의 명시 역전환 또는 검증 코드 역커밋으로 한다.
  운영 DB를 과거 사본으로 덮거나 자동값을 수동 행에 역복사하지 않는다.
- 역전환에서도 과거/자동 관측은 보존하며, 수동 재개가 필요하면 당시 기록 권한과 근거를 재검토한다.
- 원격 push/Drive 반영은 해당 작업의 명시 승인 후 수행한다.
  “Google Drive 승인”은 해당 GitHub push→Drive apply/check 한 세트이며 다른 작업의 상시 승인이 아니다.
- 순수 로그아웃 보류, USB 물리 분리, 실제 금융 사실 저장, 전체 RPO/RTO/다른 물리 PC 검증은 별도 잔여다.
  새 지표 수집 성공으로 운영 전체 복구 인증을 대신하지 않는다.

## 17. 원천과 로컬 계약

아래 공개 자료는 2026-10-29 확인한 근거이며 접근/정책은 구현 시 재확인한다.
페이지 조회는 익명 수집기의 지속 성공이나 원본 사용 권한 전체 인증이 아니다.

- [FRED: 임금 3개월 평균의 정확한 시리즈](https://fred.stlouisfed.org/series/FRBATLWGT3MMAUMHWGO)
- [AAII: 공식 주간 조사](https://www.aaii.com/sentimentsurvey)
- [AAII: 공식 역사 자료 다운로드 안내](https://aaiiweb.atlassian.net/wiki/spaces/APS/pages/156663829/Sentiment+Survey)
- [ISM: 공식 발표 일정과 보고서](https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/)
- [ISM: 이용조건 2.2](https://www.ismworld.org/footer/terms-of-use/)
- [BofA: 기관 월간 FMS 설명과 고객 연구 접근](https://business.bofa.com/en-us/content/global-research-about.html)
- [NAAIM: 공식 공개 데이터 지연 안내](https://naaim.org/programs/naaim-exposure-index/)
- [Chicago Fed: CFNAI 정의·발표](https://www.chicagofed.org/research/data/cfnai/current-data)
- [FRED: 소매 MMF 잔고의 정의/단위](https://fred.stlouisfed.org/series/WRMFNS)
- [DBnomics: ISM/pmi 목록](https://db.nomics.world/ISM/pmi)

로컬 정본: `AGENTS.md`, `CLAUDE.md`, `chronos_handover_v2026.08.02.md`,
`docs/TODO_NEXT.md`, `docs/PLATFORM_HANDOVER_20261028.md`,
`docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` §11/13,
`docs/METHODOLOGY_DIGEST.md`, `docs/THRESHOLDS.md`,
`docs/PLATFORM_OBSERVATION_COMMANDS.md`, `docs/PLATFORM_DEVELOPMENT_ISOLATION.md`.

개인 인증 원문·식별자·private receipt/hash·운영 DB 행 자체를 이 설계서에 옮기지 않는다.
