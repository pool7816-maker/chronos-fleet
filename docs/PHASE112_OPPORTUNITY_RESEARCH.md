# Phase 112 — 기회 관찰과 동일 조건 오프라인 연구 (3차 묶음)

2026-10-01 · `codex/research-experiments-v1` 구현·검증 뒤 사용자 승인 배포 완료.
문서 자체는 새 원천 수집·실자료 백테스트·전략 변경 승인이 아니다.

## 구현 목적과 권위

9월 월간 리뷰의 다섯 축(Trend/Breadth, Credit/Liquidity, Growth/Earnings,
Rates/Dollar, Volatility Structure)을 안정 코드와 한글 선택지로 기록한다.
축별 우호/중립/불리/미평가, 사용자/외부 문서 평가, 근거 ID·메모를 각각 보존한다.
기회 수준과 관찰용 배치 수준은 사용자 평가다. 네 축 우호만으로 강한 확장을
자동 선고하지 않는다. 지속기간·독립 에피소드·자동 임계값은 아직 UNSET이다.

관찰 → 원천 묶음 해시 → 방법론/코드 파일 해시 → 다섯 축 → 기회·관찰 배치 →
반증 조건을 하나의 관찰 ZIP에 고정한다. 지금 관찰은 서버의 실제 기록 시각으로
고정한다. 과거 복기는 HINDSIGHT이며 오늘 방법론을 과거 정책으로 인증하지 않는다.
ZIP 수정은 새 자료다. SHA는 보관 바이트의 연결을 검사하며 원천·시각 진위를 인증하지 않는다.
DB 판단 원장을 자동 채우거나 기존 판단·거래·일지를 고치지 않는다.

## 원천·Consumer Watch

원천 레지스트리는 연구 전용이며 운영 FRED 목록/수집 주기를 변경하지 않는다.
ACM 10년 기간 프리미엄, 기존 UMCSENT·JOLTS·ICSA, DFII10·T10YIE 및 사용자 문서
발췌를 받을 수 있다. 자동 다운로드/키/API/AI 호출은 없다.

- [New York Fed ACM](https://www.newyorkfed.org/research/data_indicators/term-premia-tabs):
  일별/월말 모형 추정치다. fitted yield의 기대 단기금리/기간 프리미엄 분해와
  관측 10년 금리의 설명은 구분한다. Fed 기대·기대 물가·기간 프리미엄을 임의
  가산 등식으로 만들거나 실질금리/BEI와 중복 합산하지 않는다.
- [FRED UMCSENT](https://fred.stlouisfed.org/series/UMCSENT):
  1966년 1분기=100, 비계절조정 월간 지수다. 원천 요청으로 한 달 지연된다.
  Conference Board Consumer Confidence와 별개이며 유료/라이선스 원천을 대체했다고 표시하지 않는다.
- [FRED JTSJOL](https://fred.stlouisfed.org/series/JTSJOL):
  계절조정 비농업 구인 수준, 천 건 단위이며 수정될 수 있다. 내부 안정 코드는 기존 JOLTS다.
- 기존 realized/expected inflation split 계산은 변경하지 않았다. SCE/Conference Board
  새 수집과 자동 Consumer Watch 점수는 후속 근거·승인 범위다.

관측일·공표 시각·실제 확보 시각·vintage를 모두 보존한다. 미상 공개 시각/vintage,
cutoff 이후 공표·확보·관측이면 당시 정보 조건에서 제외한다. 나중에 받은
수정 자료를 예전 공개 시각만으로 사용 가능하게 만들지 않는다. 선언 조건을
충족해도 진위/point-in-time/축 독립성은 미인증이다.

## 비교 계산의 정직한 범위

`research_replay.py`는 **제공된 연구 일정**을 비교한다. CONTROL 하나와 기회 후보,
정적/밴드/벤치마크 일정 중 총 2~12개를 같은 가격 표·최초 자본·입금·비용으로 계산한다.
STATIC/BAND 표시는 사용자가 제공한 일정의 역할이며 엔진이 해당 정책을 생성/검증했다는 뜻이 아니다.
기존 legacy shadow_portfolio를 현재 v2 통제군으로 사용하지 않는다.
모든 결과의 production_comparator_certified=false다.

- USD의 소수 조정가격 연구 단위다. 실제 주식 수량/배당 별도 입금/주문 계획이 아니다.
- 입금은 각 세션 시작에 동일 적용한다. 음수 출금·다른 시점 현금흐름은 지원하지 않는다.
- 모든 세션의 모든 티커 가격이 있어야 한다. 결측 보간·미래 체결·공매도·차입·프록시 자동 대체는 없다.
- 일정의 판단/정보 cutoff는 이전 세션 종가 이전이어야 하며 실행은 다음 세션 종가다.
  최초 배치는 첫 종가 이전 판단만 허용한다. 제공 시각의 진위·모형 사후 최적화 여부는 미인증이다.
- 목표 비중 합계는 1 이하다. 나머지는 무이자 USD 현금이다.
  비용 차감 후 NAV를 풀어 매수 과다·음수 현금을 막고 매도/매수 양쪽 거래액에
  commission/slippage를 적용한다. 최초 배치도 회전율·비용에 포함한다.
- TWR은 시작 입금을 제거한 세션 수익률을 연결한다. 낙폭/수중 기간은 같은 TWR 지수 기준이다.
  수중 기간은 거래 세션 수이며 마지막 미회복을 따로 표시한다. 미회복을 회복 완료로 바꾸지 않는다.
- TWR 차이·MDD 감소폭·총수익 부족분·양의 기준 수익 부족분·비용 차이를 보고한다.
  후회 비용의 인과 기여도나 놓친 기회의 개수는 아니다.
- OOS 시작일과 방법 고정 시각을 대조하고 지표를 별도 계산한다.
  조건을 충족해도 DECLARED_UNVERIFIED이며 사전 등록 진위를 인증하지 않는다.
- 환전·세금·결제·체결 단위·시장 충격·IRR·rolling 3/5/10년은 지원하지 않는다.
  재진입 지연/False Defense는 에피소드·사전 기준이 없어 NOT_MEASURED/UNSET이다.
  자동 승격이나 생산 수용 기준의 숫자 확정은 없다.

이 비교는 현재 v2의 레짐/기어/딥바이 cycle/현금/세금/매매계획 전체 재현이 아니다.
정식 v2 통제군은 당시 canonical 입력/판단/plan과 원천 vintage를 고정한 replay가
추가로 필요하다. 그 없이 연구 일정을 완전한 v2나 비용 후 계좌 성과로 인증하지 않는다.
방법론의 최소 90관측·5독립 에피소드와 `STRATEGY_ACCEPTANCE_CRITERIA_V2.md`의
UNSET·OOS·민감도 요구는 그대로 유지한다.

## 화면과 보관

투자 일지·리뷰의 **기회 관찰 · 오프라인 비교 연구**에서 사용자가 원천 JSON을 제공한다.
선택 위젯으로 축·기회·배치를 확인하고 버튼을 누른 뒤 관찰 ZIP을 다운로드한다.
비교 JSON은 별도 확인 버튼 후 계산한다. 파일/폼을 바꾸면 이전 선택의 다운로드가 숨겨진다.
페이지 로드/import/rerun에서는 DB/DDL/수집/네트워크/파일 저장/연구 계산이 없다.

이전 관찰 ZIP을 다시 제공하고 비교 JSON의 observation_sha256에 관찰 해시를 지정하면
원천·관찰·비교 입력·결과를 한 ZIP에 연결한다. 현재 관찰을 미래에 받은 가격과 비교할 때도
기존 시각을 유지한다. 현재 관찰보다 앞선 판단에 연결하면 거부한다.
HINDSIGHT 연결은 탐색 비교로 표시하며 과거의 사전 신호로 바꾸지 않는다.
이전 ZIP은 해시뿐 아니라 분류·근거 ID·시각 조건·파생 필드를 다시 계산해 검사한다.
임의 파일 경로로 추출하지 않는다. DB/MCP 자동 색인·과거 백필은 하지 않는다.

`run_research_experiment.py`는 로컬 비교 CLI다. 기본 dry-run이며 실제 ZIP은
`--output <새 파일> --apply`에서만 생성한다. 기존 파일을 덮어쓰지 않는다.
관찰 연결은 `--observation-zip <이전 관찰 ZIP>`을 추가한다.
개발 도구 실행의 예시이며 외부 수집·실제 주문 승인으로 이어지지 않는다.

## 파일 계약

UTF-8 JSON(중복 키·비유한 숫자·4MB 초과 거부). 원천은 최대 수치 500개/문서 50개다.
관찰 ZIP은 펼친 파일 총량도 4MB 제한이며 허용 파일 네 개만 읽는다.

원천 예시의 수치는 **합성 예시**다. 공표·확보·vintage는 실제 근거로 입력하고 미상은 null로 보존한다.

```json
{
  "contract": "chronos.research_sources.v1",
  "records": [{
    "series": "UMCSENT", "value": 80,
    "observed_on": "2020-01-01",
    "released_at": null, "retrieved_at": "2020-03-01T00:00:00+00:00",
    "vintage": null, "source_ref": "SYNTHETIC_EXAMPLE",
    "evidence_excerpt": "합성 입력 예시이며 실제 시장 수치가 아님"
  }],
  "documents": []
}
```

문서는 source_ref/observed_on/released_at/retrieved_at/vintage/evidence_excerpt만 받는다.
수치 series/value를 임의로 붙이지 않는다. 단위·빈도는 정본 레지스트리에서 파생한다.
외부 분류 입력 JSON은 정본 코드로 검증하며 임의 자연어를 신호로 해석하지 않는다.

비교 JSON 계약은 화면의 **합성 비교 예시** 다운로드가 정본 실행 예시다.
currency=USD, price_semantics=ADJUSTED_CLOSE_RESEARCH, initial_cash,
costs(commission_bps/slippage_bps), prices(date/close_at/prices),
flows(세션 날짜→양의 입금), price_source(reference/retrieved_at/vintage),
oos_start(null 또는 최초 이후 실제 세션), strategies가 필요하다.
전략별 id/label/role/definition/frozen_at/evidence_ref와
schedule(execute_on/decided_at/information_cutoff/weights)를 요구한다.
관찰 연결 때만 observation_sha256을 추가한다. 임의 추가 필드는 거부한다.

## 코드 지도와 확인 범위

| 파일 | 역할 |
|---|---|
| research_observations.py | 분류·연구 원천 계약·시점 조건·관찰/재검증·방법론 해시 |
| research_replay.py | 제공 일정의 자본/현금/비용·시점 검증과 순수 비교 |
| research_artifacts.py | 메모리 ZIP/manifest·관찰 ZIP 재사용·합성 예시 |
| ui/research_experiment_panel.py | 확인형 관찰·비교·다운로드, 자동 쓰기 없음 |
| run_research_experiment.py | dry-run/명시 신규 ZIP CLI |
| tests/test_research_experiments.py | 합성 자료로 시점/비용/보존/연결/화면 회귀 검증 |

실제 월간 리뷰의 기간 프리미엄/Consumer Watch/기회 축 부분과 공식 원천 설명을 대조했다.
Drive 문서 내용·과거 수치를 Git fixture나 현재 시장 판단으로 복사하지 않았다.
원천 실제 데이터 수집, 역사 vintage 확보, 현재 v2 전체 통제군, 실자료 OOS/독립 에피소드,
실제 앱 사용·상담 MCP 자동 연구 자료 연결은 미실행·미검증이다.
신규 원천 수집/전략 의미 변경/생산 승격은 별도 구체적 근거와 승인 범위다.

최종 검사: Python **358개 compile 통과**, 비-live pytest **2,038 passed / 17 deselected**.
새 연구 기능 검사는 **63개**다. 시점/자료 누락/중복·구조화 코드·비용 후 자본 보존·
동일 입금 TWR·매도/매수 비용·OOS 분리·보관 해시/수정·CLI dry-run/덮어쓰기 거부·
무동작 화면 로드·확인형 계산/기록·입력 변경 후 이전 결과 차단을 합성 자료로 검증했다.
위 검증은 합성 자료 개발 검사다. 실제 운영 v2 전체 재현 결과를 생성하지 않았다.


## 2026-10-01 승인 배포 확인

사용자의 “배포하고 남은 작업 정리” 요청에 따라 다음을 완료했다.

- 검증된 기능 커밋 `4c87758ccf5db36172c39c28adfb46bc8a00d9b4` master fast-forward·GitHub push 성공.
- 해당 기능 배포의 Drive apply/check PASS, 인수인계 SHA256:
  `70DA50BF3ACBFE5DB58A09B7234F646A81CBDAC315A25DBF4E5ED1D092EAA259`.
  후속 잔여 작업 문서 반영 시 미러는 새 문서 SHA로 재갱신하며 현재 값은 sync check를 따른다.
- 실제 상담 AGENTS는 이전 정본과 대조한 뒤 백업하고 원자 교체했다.
  백업 `D:\chronos-advisor\.deployment-backups\AGENTS.before-phase112.6a02b36be26d.md`.
  현재 지침 SHA256 `84625478a39e1b5c49adb5f0c43fee32dd5a766aba25a00a8fe92db705b309b9`.
- 실제 공용 DB status는 current/expected 8/8, compatible=true, pending/issue 없음이다.
  추가 DB migration/데이터 생성은 필요하지 않았으며 실행하지 않았다.
- 상담 프로세스/대화는 강제 재시작하지 않았다. 새 지침·코드의 클라이언트 반영/실자료 기능 QA,
  운영 ZIP export·신규 원천 수집·실자료 OOS는 미실행이다. 기존 종결 상담 시험은 반복하지 않았다.
- 실제 남은 작업과 권장 순서는 `docs/TODO_NEXT.md` §1.1을 정본으로 따른다.
