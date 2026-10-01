# Phase 114 — v2 동결 입력·기간별 연구 원장 기반

기준: 2026-10-01. 기능 커밋 bae7fab 승인 배포 완료.
master fast-forward → GitHub push → Drive 미러 apply/check를 완료했다.
로컬 HEAD/실제 원격 SHA와 인수인계 SHA-256 일치를 확인했다. DB v9는 그대로이며 이관하지 않았다.
실제 연구 자료 사용·실행 중 앱의 코드 로드는 이번 배포 검증에 포함하지 않는다.

## 목적과 증거 범위

여러 시점의 입력·정책 판단·고정 수량·모의 체결·보유·현금을 연결하는 첫 기반이다.
v2_replay.py는 같은 정본 함수로 Green/Amber/Orange/Red, v2 적립 복원,
고정 탄약 40/30/30의 검토 계획을 계산한다. replay_v2_path.py는 파일 입력·기본 dry-run과
명시 연구 묶음 보관/재계산 검증만 제공한다. 활성 메뉴나 기존 격리 백테스트를 변경하지 않는다.

**현재 결과는 FROZEN_FEATURES_V2_CASH_BUY_PATH_FOUNDATION이다.**
제공된 최종 신호·확인 플래그로 기간 경로를 재생하며 원천 자료에서 신호·지속일·hysteresis를
다시 계산한 것이 아니다. 완전한 v2 통제군, 과거 공개 자료 인증, 실제 계좌/세금 성과,
정책 승격·주문 권한으로 표시하지 않는다. 현재 생산 전략·수치·UNSET 수용 기준은 변경하지 않는다.

## 입력 계약

정본 contract는 chronos.v2_path_foundation.v1이다. 알 수 없는 필드·불안정 코드·불완전
가격 grid·소수/음수 보유·비유한 값은 차단한다. 파일 입력은 중복 JSON 키도 거부한다.

| 필드 | 계약 |
|---|---|
| engine_identity | 현재 policy/revision·정책값·런타임값·MDD 사다리·소스/방법론 SHA 일치. 호출자는 v2_replay.engine_identity()로 명시 고정 |
| data_kind | SYNTHETIC 또는 PROVIDED_FROZEN_INPUTS. 제공 자료도 진위/공개 시각 인증으로 승격하지 않음 |
| execution_model | NEXT_SESSION_LIMIT_CASH_ONLY |
| price_semantics | UNADJUSTED_USD_NO_CORPORATE_ACTIONS. 분할/배당 없는 제한 구간의 원시 USD 가격·정수 수량 |
| initial | cash_usd와 positions. 현재 v2 역할 자산 및 명시 지원 SGOV만 허용. 위성·구체제·KRW 입력은 후속 |
| costs | commission_bps·minimum_commission_usd. USD 이미 확보 전제이며 환전비용/세금/슬리피지 인증 없음 |
| frames | 1~500개. decision_at·execution_at·decision_prices·execution_prices·signals·signal_source·contribution_usd·ammo_approval |
| decision_prices | 종목별 value와 관측/공표/확보 시각·vintage·source_ref. 마지막 완료 XNYS 세션의 가격만 허용 |
| signals | layer0_active·layer1_score·qqq_mdd·sma20_confirmed·sma60_confirmed·economic_quadrant·qld_cap_pct·risk_buys_blocked·blocked_buy_tickers·contribution_park_fraction·data_ready |
| signal_source | 제공된 최종 feature bundle의 관측/공표/확보 시각·vintage·source_ref. 개별 원천/지속 조건을 재생했다는 인증 아님 |
| contribution_usd | 그 판단 시점에 이미 확보됐다고 명시한 연구 USD 흐름. 원장 자동 입금이나 미래 적립 예상이 아님 |
| ammo_approval | null 또는 cycle_id. 명시 연구 교전 가정이며 실제 사용자 주문 승인/운영 cycle 등록이 아님 |

관측 ≤ 공표 ≤ 확보 ≤ 판단을 검사한다. 가격 관측 세션은 판단 당시 마지막 완료 세션이어야 한다.
다음 체결은 그 뒤 첫 완료 XNYS 세션이며, 다음 판단은 이전 체결 뒤여야 한다.
미래 체결 데이터는 거부한다. 모든 시각은 timezone을 포함해야 한다.
같은 종목 grid를 계속 요구하며 결측을 전일 값으로 채우거나 상장 전 proxy로 복원하지 않는다.
집계 feature의 출처 시각 선언을 검사할 뿐, 원천 자료의 진위·개정 이력·당시 실제 지식을 인증하지 않는다.

소스 SHA는 LF 정규화한 소스/방법론 파일을 사용해 worktree와 Windows 배포의 줄바꿈 차이를
허용한다. 디스크 파일과 실제 import 런타임의 완전 일치 인증은 false다.
전체 입력·결과/보관 묶음은 각각 4MB 제한이며 초과 시 기간 축소를 요구한다.

## 판단·현금·기어 재현

- Annex D 정본 _judge_annex_d_4tier로 제공 Layer 0/1·QQQ MDD의 상태를 조립한다.
  data_ready=false는 별도 BLOCKED_DATA이고 Red가 아니다.
- 일반 적립은 plan_contribution_shadow의 v2 Hard Floor/Soft Min/목표 복원 경로다.
  모멘텀은 미검증으로 계속 꺼져 있으며 해당 몫은 현금으로 남긴다.
- CASH_EQUIV는 보유 SGOV 평가액+단일 연구 USD 현금이다. 현금을 따로 다시 더하지 않는다.
  연구 CASH_EQUIV 배분은 실제 USD 현금으로 남기며 SGOV를 자동 매수하지 않는다.
- 적립 복원 후보는 동일 티커의 stage를 합쳐 정본 정수수량/수수료 도구로 계산한다.
  반올림된 여러 배분의 합이 입금 예산을 넘어 기존 현금을 쓰지 않도록 공통 예산을 제한한다.
  이 적립 투영을 현재 production CONTRIBUTION 계산기와의 전체 수량 parity로 인증하지 않는다.
- 명시 연구 교전 시 build_ammo_snapshot으로 최초 현금성 분모를 고정한다.
  방어자산 매도 순대금은 이 기반에서 지원하지 않는다. 최초 한 cycle만 허용하고 중간 확대/재승인을 거부한다.
- plan_deep_buy_scenario/plan hash 검증을 재사용한다. 입력은 RESEARCH_LEDGER이며 실제
  보유·현금/정책 권한·사용자 승인 인증이 아니다. 생성 결과의 실제 실행 권한은 항상 false다.
- 동일 cycle/hash의 SCOUT→MAIN1→MAIN2를 모의 체결 성공 때만 진행한다.
  미체결·현금 부족·상한 차단은 다음 기어를 열지 않는다. 남은 tranche는 다시 검토할 수 있지만
  완료 tranche를 중복 집행하지 않는다.
- cycle 시작 시점 및 유지 중 새 적립금은 현금으로 남긴다. 초기 분모를 키우거나 같은 자금을
  일반 복원과 딥바이에 중복 배정하지 않는다. 이는 이 제한 연구 모델의 가정이며 생산 적립 규칙 변경이 아니다.
- SGOV를 분모에는 포함하지만 자동 매도/즉시 현금화를 하지 않는다. 실제 연구 USD가 부족하면 차단한다.
  결제 지연, SGOV 환매·매도 재원, supplemental ammo, cycle 만료·리셋은 후속이다.

## 체결과 보존

판단 때의 가격으로 정수수량과 매수 limit를 고정한다. 다음 세션 제공 가격이 limit보다 높으면
미체결이며, 낮아져도 미래 가격을 보고 수량을 늘리지 않는다. 실제 시장 체결을 인증하는 모델이 아니다.
체결 후보의 비용·현금과 사후 상한을 재검사하며 초과하면 그 주문을 보류한다.
딥바이는 QLD와 QQQM+위성 버킷의 두 상한을 함께 재검사하고 체결 시점에 수량을 사후 최적화하지 않는다.

매수마다 동일 체결 가격의 평가액을 사용해 체결 전 NAV = 체결 후 NAV + 수수료를 검증한다.
모든 기간에서 현금은 음수가 아니며 수량은 정수다. 가격 변화 손익·명시 흐름·매매 비용을 섞지 않는다.
각 row는 입력/판단 SHA, 이전 row SHA, 체결/보유/현금과 보존 대조를 포함한다.
최종 결과 SHA만 맞춘 조작도 verify_result의 실제 재계산 대조에서 차단한다.

이 기반에는 매도·Hard Cap 축소/M1 재원·FIFO·세금·환전·분배금/분할·결제 지연·
원천 기반 전체 전술 재계산·기어 만료/새 cycle·벤치마크 동일 조건 비교가 없다.
수익률/CAGR/MDD·OOS 성과 표도 이 묶음에서 생성하거나 인증하지 않는다.

## 실행 경계

기본 dry-run은 입력 파일·정본 파일 읽기와 메모리 계산만 하며 파일/DB/네트워크 쓰기가 없다.

```bat
venv\Scripts\python.exe -X utf8 replay_v2_path.py --input 선택한_동결입력.json
venv\Scripts\python.exe -X utf8 replay_v2_path.py --input 선택한_동결입력.json --output 선택한_연구묶음.json --apply
venv\Scripts\python.exe -X utf8 replay_v2_path.py --input 선택한_연구묶음.json --verify
```

--output만 지정하면 보관하지 않는다. --apply에는 --output이 필요하다.
기존 파일을 덮어쓰지 않고 같은 volume의 임시 파일 flush/fsync·hard-link claim으로 원자 보관한다.
보관은 성공했지만 임시 파일 정리가 실패하면 writes=true와 cleanup_warning을 구분해 보고한다.
코드가 바뀐 보관 입력은 임의 재봉인하지 않고 ENGINE_CHANGED로 차단한다.

새 JSON 묶음은 Phase 112 4/6-member ZIP이 아니다. 현재 RESEARCH_ARTIFACT 상담 보관/reader로
자동 연결하지 않는다. DB schema·상담 지침·앱 메뉴를 바꾸지 않는다.
문서의 실행 예시는 실제 자료 선택·보관·수집·배포 승인으로 이어지지 않는다.

## 다음 완료 단계

1. 각 원천의 당시 관측/공표/확보/vintage와 지속일/hysteresis를 순수 입력으로 재계산.
2. 실제 정본 기어 만료·cycle 재시작·승인 재원·SGOV 매도/결제·Hard Cap/M1/짝매매/FIFO 경로.
3. 분할/분배금·환전/세금·체결 지연을 넣고 동일 자본/흐름/가격/비용의 통제군 비교.
4. 자료 선택 후 실제 역사 parity·벤치마크·OOS/롤링/민감도. 사용자 수용 기준은 UNSET 유지.

## 검증

임시 자료의 시간/자료 누락·입력 코드·불변 분모·현금/정수수량·기어 진행·한도·
limit 미체결/가격 gap·수수료·해시 재계산·명시 보관/덮어쓰기 거부를 검사한다.
새 프로세스 import와 dry-run에서도 sqlite 연결·네트워크 연결을 차단하여 검사한다.
운영 DB·사용자 실제 기록·수집·외부 AI·유료 호출·주문·배포는 이 개발 검사 범위가 아니다.


최종 Python 368개 compile 통과, pytest -m "not live_api" 2,135 passed / 17 deselected.
새 경로 검사는 44개이며 임시/합성 자료만 사용했다. git diff --check도 통과했다.
운영 DB 및 master/GitHub/Drive·실제 상담 지침을 변경하지 않은 worktree 개발 검사다.
