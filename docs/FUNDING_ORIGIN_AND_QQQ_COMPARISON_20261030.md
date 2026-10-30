# W06 세 번째 묶음 — 자본 출처와 QQQ 원장 대조

기준 개발 `732ccb0`. [순수 USD 재생](USD_ACCOUNT_REPLAY_20261030.md)의 후속이다.
**130행은 매수분 역산이라는 저장 표식을 확인했다. 실제 입금·초기 자본은 미검증이며 운영 성과는 BLOCKED다.**
새 코드는 명시한 두 원장의 자본/흐름/평가일 비교를 지원한다. 실제 QQQ 성과나 100% 매수보유 인증은 아니다.

## 1. 실제 자료 조사와 의미 구분

2026-10-30 **16:02 KST**에 운영 config와 SSD DB v14를 대조하고,
mode=ro/query_only/같은 snapshot에서 원장 438행·기준점/일별 자료 범위를 읽었다. 실제 DB 변경 0이다.
현재 source SHA는 직전 검토와 같았다. 원문·그룹·거래·현금·기준점을 정정하지 않았다.

| 관찰 | 결과 | 인정하는 범위 |
|---|---|---|
| 미분류 130행 메모 | `[과거기록복원] 주식 매수분 역산 입금`과 정확히 일치 | 역산 기록이라는 **저장 선언**. 실제 입금 증빙 아님 |
| 다른 미분류 5행 | 기존 교체/현금 표식 충돌 | 잔고 변경을 외부 입출금으로 추정하지 않음 |
| 현재 매수의 일별 USD 총액과 역산 CASH 수량 | 117/130행이 명시 오차 범위 내 일치 | 산술 관계만 확인. 생성 코드/실행/입금일 인증 아님 |
| 최초 기록일 이전/당일 기준점 | 0행 | 2024년 시작 보유·현금의 완전성 미검증 |
| 일별 상태 시작 | 2026-05-08 | 2024년 초기 자본 증거로 사용하지 않음 |

기존 세 regex의 의미는 유지하고 `legacy_cash_rules.RECONSTRUCTED_BUY_MEMO`를 추가했다.
`account_ledger_review.memo_hint`는 이를 `DERIVED_BUY_FUNDING_MARKER`로 구분한다.
어떤 표식도 실제 외부 입금 leg로 발행하지 않는다. 명시 외부 leg에 같은 역산 표식이 있으면 별도 충돌 수를 표시한다.
이전 130행 “미확인”은 당시 표식 규칙의 결과이며 이번 분류는 읽기 검토의 보강이다. 운영 leg_type은 그대로다.

## 2. 과거 임포트의 범위 — 실행하지 않는 AST 대조

Git의 삭제된 `import_trades.py`를 작업 트리로 복구하거나 실행하지 않았다.
blob bytes를 private 증거 폴더에만 보존하고 `RAW_TRADES`/`TICKER_MAP` literal만 `ast.literal_eval`로 읽었다.

| 구분 | 식별 |
|---|---|
| 최초 commit | `933a5d61f9a44da12d87393c178d307c838413e5` |
| 최초 Git blob | `3698884e04035649ce988acba0a3ce2e38a85888` |
| 최초 SHA-256 | `5ccc3ee23d310e68ab3478223ea4407df195cf2e8a6e41f8000c186ae9cf9764` |
| 후속 commit | `7b533afaa0a6f57104b82e9c94a17d5b407d1dd0` |
| 후속 blob / SHA-256 | `8f05a1b3f3d4a841b59fe23993d909f50606d67c` / `b5ba201089f2e012fb65f79366b78a77f6889e8c83985c066f294b0e922b3b48` |

두 버전의 선택 literal은 동일하다. 검토한 `import_all`의 종목 부분문자열 매핑,
구매/판매 방향, `quantity*price*fx` 원화 금액 해석만 순수 모듈에 명시했다.
`import_current_holdings`/`import_extra`나 commit 날짜를 과거 초기 자본·실행 시각의 근거로 사용하지 않는다.

- 역사 literal 242행 중 240행이 현재 자산 원장과 6개 필드의 정확한 multiset 대조로 일치한다.
- 2행의 버전 차이는 현재 원장의 오류 판정이나 과거값 복원 권위가 아니다.
  개별 금액/ID를 Git에 넣지 않고 종결한 CRWD/TMF 원가 상담을 다시 열지 않는다.
- 역사 매수 일별 USD 총액과 역산 CASH 수량은 116/130행이 오차 범위 내 같다.
  상대 오차 `1e-12`, 절대 USD 오차 `1e-8`의 **산술 대조**이며 실제 외부 자본 흐름이 아니다.
- 같은 역산 메모의 Git 전체 이력 문자열 검색에서는 생성 코드를 찾지 못했다.
  별도 일회성 코드/실행 이력까지 조사 완료한 것은 아니므로 생성기는 미확인이다.
- Git 자료에 증권사 임포트 표기가 있어도 원본 CSV/Excel·증권사 응답 진위를 입증하지 않는다.

`analyzers/historical_trade_origin.py`는 source SHA 일치, source 1MB/AST 노드 한도,
literal 10,000행·정확한 타입/날짜/양수 수치·종목 매핑을 검증한다.
동적 할당·중복 literal·실행식은 거부하며 과거 소스를 import/exec하지 않는다.

## 3. 원본 파일 검색의 한계

프로젝트·Git·선택 개인 증거/파일 목록에서 원본 후보를 찾았다.
기존 Phase87의 역사 import 노트북은 거시 지표 이관 검토였으므로 입출금 근거로 재사용하지 않았다.
Google Drive 연결 도구는 파일 내용 fetch 없이 metadata만 검색했다.
`토스`/`입출금` full-text metadata 검색은 인계 문서 등 잡음·다음 page가 있어 전체 검색 완료로 보지 않는다.
이어 `입출금`, `잔고증명`, `거래내역`, `거래내역서`, `토스증권` **파일명** OR 필터는 결과 0·다음 page 없음이었다.
이 특정 파일명 범위에서 원본을 확인하지 못했으며 다른 이름/위치의 원본 부재를 단정하지 않는다.
원본 보관 위치를 사용자에게 문의했으며 응답 전까지 미확인으로 유지한다.
Drive 쓰기·투자 원문 업로드·캡슐 복호화·USB/구 G: DB 접근은 하지 않았다.

## 4. 같은 자본·흐름·평가일의 QQQ 원장 비교

`analyzers/usd_account_comparison.py`는 기존 USD 순수 재생기로 두 입력을 각각 검증한 뒤 대조한다.
초기 NAV는 절대 USD 오차 `1e-8` 내 동일해야 한다. 초기 종가일·세션 날짜/개수,
각 날짜의 입금/출금 방향·금액·순서도 같아야 한다. 같은 순입금 합계만으로는 통과하지 않는다.

QQQ 기준 원장은 QQQ+선언한 잔여 현금만 지원한다. 초기 미결제는 없고,
기준 매매 가격은 제공한 QQQ 종가와 일치해야 한다. 정수/분수 단위 가정을 명시하며 정수 정책 위반을 거부한다.
초기 QQQ 수량이 0인 현금 전용 경로, 다른 종목·다른 평가일·자본·흐름은 QQQ 비교로 표시하지 않는다.

결과는 같은 날짜의 NAV/연결 지수, 제공 경로 수익률 차이(%p), 최종 NAV 차이,
각 원장의 비용·분배금 합과 입력/결과 SHA다. 별도 입력의 실제/가정 비용은 서로 다를 수 있으며
`equal_cost_policy_certified=false`, `benchmark_buy_hold_certified=false`를 유지한다.
이것은 **선언 QQQ+현금 경로 대조**다. 100% QQQ 매수보유·최적 재투자·자동 매도 규칙을 생성/인증하지 않는다.
`account_return_certified=false`와 source 진위/완전성 한계도 유지한다. 운영 화면·coverage는 연결하지 않았다.

`replay_usd_account.py <입력> --compare-qqq --write-report <새 private JSON>`으로만 명시 계산한다.
CLI 입력 4MB, 새 파일 배타 생성, 기본 출력 상태/hash/세션 수 및 private/ignored 경로 계약을 유지한다.
`examples/usd_account_pair_synthetic.json`은 합성 3세션 예시이며 운영 사실이나 투자 성과가 아니다.
`inspect_account_ledger.py`는 선택 `--import-source`와 `--expected-import-sha256`를 함께 받아
같은 RO 원장과 AST 숫자 대조를 상세 private 보고서에 추가한다. 기본 출력에는 원문/금액을 넣지 않는다.

## 5. 검증·보존·다음 범위

실제 투영/과거 source bytes·대조 결과는 `D:\chronos-data\record-rehearsals\20261030-funding-origin-7b16ab82`에 보존한다.
오프라인 재현은 동결 소스·원장 투영·literal 입력과 별도 합성 QQQ 입력만 사용하며 DB/network를 차단한다.
이전 증거·ZIP/hash·private 원문은 변경하지 않는다. 소스 작업 트리도 인계 전 full receipt와 대조한다.
전체 Python compile·`pytest -m "not live_api"` 통과 후 별도 개발 브랜치에 커밋한다.
운영 DB/설정/수집/예약/알림·전략/UNSET/세대·자동 주문·master/원격 동기화는 변경하지 않는다.

남은 실제 연결은 초기 보유/현금과 **실제** 입출금 원본, 비용·배당 수급권/지급일·비조정 가격을 대사하는 일이다.
역산 130행을 그 원본으로 대체하지 않는다. 검증한 구간에서만 정상화와 실제 QQQ 기준 정책/비용을 결속한다.
IRR/KRW/FIFO 기여와 원본 없는 과거 구간은 계속 미검증으로 남긴다.
