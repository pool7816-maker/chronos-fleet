# Phase 38 — adaptive_growth_v1 마이그레이션 재설계

## 1. 권위 원천과 정정

- 유일한 입력 문서: `업데이트 예정 방법론.txt`
- SHA-256: `228614281C0E3BADA773CC06BF91A177A40F14EC108F50DAB03A47DE3E0E7CD7`
- 전수 범위: 2,648줄, 80,989바이트
- 직전 `투자_방법론_버전_업데이트.txt` 기반 Phase 37 변경은 잘못된 입력으로
  판정하여 역커밋한다. 그 문서의 결론·감사표·추가 배선은 새 설계의 근거로
  사용하지 않는다.

문서 내부에서도 7-1~7-3의 목적별 SGOV 하위계정 제안과 2,440줄 이후 최종
정정이 충돌한다. 문서가 “이전 보고서의 복잡한 현금 구분을 전부 교체”하고 삭제할
변수를 명시했으므로 후행 정정을 우선한다. 최종 계약은 목적별 하위계정 없는
`CASH_EQUIV` 단일 풀이다.

## 2. 채택한 목표 구조

### 영구 코어 60%

| 자산 | 목표 | Soft | Hard |
|---|---:|---:|---:|
| RSSB | 15% | 11~19% | 10~20% |
| EDV | 7.5% | 5.5~9.5% | 5~10.5% |
| KMLM | 7.5% | 5.5~9.5% | 5~10.5% |
| RSSY | 10% | 7~13% | 5~14% |
| GDE | 10% | 7~13% | 5~14% |
| AVUV | 10% | 7~13% | 5~14% |

### 상태변수 성장 블록 35%

| 상태 | QLD | QQQM | CASH_EQUIV |
|---|---:|---:|---:|
| Green | 25% | 10% | 0% |
| Amber | 20% | 10% | 5% |
| Orange | 12.5% | 7.5% | 15% |
| Red 사전배치 | 10% | 5% | 20% |

- 위성은 0~5%, 종목 기본 상한 2%다. 미사용분은 일반 CASH_EQUIV다.
- CTA는 신규 매수를 중단하는 Legacy Sleeve다. 전환 중 최대 5% 허용은 즉시
  강제매도 지시가 아니다.
- QUAL 생산 목표는 0이며 AVUV↔QUAL 순환은 새 정책에서 폐기 후보지만, 과거
  기록은 보존한다.
- QLD 실효 상한은 상태·거품·컷로스·모래시계·VIX+MOVE·전시 상한의 최솟값이다.
- 4분면은 직접 매매하지 않고 환경·임시 상한·동률 해소에만 사용한다.

## 3. 현금 계약

`CASH_EQUIV = SGOV 평가액 + USD 현금 + 환산 KRW 현금`

- 전략 계층에서는 하나의 자산으로 계산해 현금 목표를 이중 충전하지 않는다.
- 세금·위기·마이그레이션·위성 목적별 하위계정을 만들지 않는다.
- 미결제 금액도 전략 자산에는 포함하되, 실행 계층의
  `settled_cash_available`에서만 주문 가능 여부를 제한한다.
- Red 20%는 교전 전 사전배치 목표이지 딥바이 이후의 Hard Floor가 아니다.
- 데이터 차단은 시장 Red가 아니다. 시장 상태와 실행 가능 상태를 분리한다.

## 4. 적용 방식: 기존 생산과 새 정책의 병행

현재 생산 정책은 `legacy_v5`로 유지한다. `adaptive_growth_v1`은
`M0_DESIGN_SHADOW`이며 다음이 강제된다.

- `mode = adaptive_shadow`
- `orders_enabled = false`
- 실제 주문 배열은 항상 빈 값
- `PORTFOLIO_TICKERS`와 기존 Crisis/MDD/ASK 집행 결과 변경 없음
- 새 목표·밴드·CASH_EQUIV·구조준비 조건만 독립 계산·기록
- 구조 준비조건을 충족해도 자동 단계 승격 없음

이는 문서의 “새 정책 어댑터 계층”, “M0 실주문 없음”, “과거 이력 비재작성”,
“소프트 롤백은 adaptive_shadow” 계약을 동시에 만족한다.

## 5. 구현된 M0 기반

- `config.ADAPTIVE_GROWTH_POLICY`: 버전된 목표·밴드·상태·캡·전환·승격 관문
- `analyzers/policy_adapter.py`: 시장상태 정규화, CASH_EQUIV 통합,
  QLD 실효상한, STRUCTURE_READY 후보 진단, 주문 불가 정책 스냅샷
- schema migration 4:
  - `strategy_policy_snapshot`
  - `strategy_migration_state`
- 지정 기록자 수집 성공 뒤 `strategy_policy_shadow`를 non-critical 단계로 기록
- ASK 방법론·시스템 프롬프트에 `legacy_v5`와 그림자 후보의 권한 분리
- 자동 임계표에 adaptive 정책 수치 포함

## 6. 아직 생산 승격하지 않은 항목

다음은 문서에 정의됐지만 M0에서 실거래에 연결하지 않는다.

- 상태 엔진의 새 Green/Amber/Orange/Red 조건으로 생산 판정 교체
- QQQ 위기 선발대를 QQQM으로 교체
- CTA 단계 매도 및 QUAL 제거 주문
- M1 구조 전환 실제 주문
- 3/6/12개월 SGOV 초과수익/실현변동성 z-score 모멘텀
- Green 70/30, Amber 70/15/15, Orange/Red 적립 v2 생산 적용
- 동적 4분면 상한과 만료 후 매도
- Hard Cap 2개월 지속/즉시 초과 매도
- `MOMENTUM_READY`, `EXECUTION_READY`, `FULLY_LIVE` 승격

## 7. 다음 관문

1. M0 스냅샷·가상판정 무결성 확인
2. 보유·현금·결제가능액 대사 입력 확정
3. 목표·밴드 시나리오 리플레이와 골든 테스트
4. 252영업일 데이터와 월말 가상 결정 12회 축적
5. no-lookahead, 거래비용, 회전율, 복원-only 대비 위험조정성과 검증
6. 구조 준비조건 2회 연속 월말 충족
7. 별도 사령관 승인 뒤 M1/M3/M4 순차 승격

달력이나 2028년은 관문을 대체하지 않는다. 위기가 오면 기존 Crisis Type·MDD가
통제권을 가지며 전환을 따라잡기 위해 밀린 금액을 일괄 집행하지 않는다.

검증 기준선: Python 182파일 compile, pytest `845 passed / 17 deselected`.

## 8. 첫 운영 상태

- 2026-08-01 공용 DB migration 4 적용·백업·4/4 compatibility 확인 완료
- 같은 날 지정 기록자 수집으로 첫 `adaptive_growth_v1` 스냅샷 기록 완료
- 상태: Green / M0 / adaptive_shadow / orders disabled
- STRUCTURE_READY 미충족: CTA≤5%, QQQM≥8%, 현금 대사, 결제가능액 대사
- readiness·momentum·execution·fully_live 플래그는 모두 0
