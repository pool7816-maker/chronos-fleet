# Phase 31-G — health 신호대잡음 감사

> 감사일: 2026-07-27 KST
> 범위: 운영 진단의 정확도만 개선. 투자 전략·비중·임계·격발 룰 변경 0.

## 1. 결론

경고 10건을 원인별로 재검증한 결과, 데이터 장애가 아닌 **정상 발표주기 또는
중복 진단 오탐 6건**, 문서 mtime 오탐 1건, 실제 경고 3건으로 분리됐다.

- FRED 원천에서 계산한 M2·CAPEX 파생값은 값 동결 검사를 중복 수행하지 않는다.
  원천 관측일 신선도 검사가 단일 권위다.
- 분기 GDP·CAPEX는 220일, 분기 기업이익은 260일, 월간 M2는 95일의
  운영 유예를 적용한다.
- `docs/THRESHOLDS.md`는 파일 수정시각이 아니라 현재 config에서 결정적으로
  생성한 내용과 정확히 비교한다.
- 위험한 일회성 스크립트는 계속 WARN, 단순 조회 스크립트는 정보성 OK로
  구분한다.

## 2. 스케줄러 복구 실행 실측

2026-07-26 11:34부터 2026-07-27 20:18까지 PC가 절전 상태였고, 20:20
로그온 뒤 작업의 `AtLogOn + PT5M` 계약에 따라 20:24:42 수집이 시작됐다.

- run id: `6215a0b40c164edf909aa641b84363ac`
- source: `scheduler`
- lease: acquired
- duration: 48.6초
- exit code: 0
- 주요 단계: indicators 98 / portfolio_etf 15 /
  portfolio_snapshot 12 / regime 1, 모두 정상
- 완료 뒤 missed runs 0, 다음 실행 2026-07-28 09:00

따라서 3회 누락 표시는 스케줄러 결함이 아니라 절전 중 발생한 과거 트리거였고,
로그온 복구 실행은 설계대로 동작했다.

## 3. 발표주기 감사

| 계열 | 기존 경고 | 운영 계약 | 근거 |
|---|---|---:|---|
| M2SL 파생 3종 | 75일 값 동결 | 원천 검사만, 95일 | 월간 발표 + 휴일·지연 여유 |
| GDP | 200일 관측 노후 | 220일 | 다음 분기 GDP 발표 일정 반영 |
| A679 CAPEX | 원천 200일 + 파생 중복 | 원천 220일 | 분기 GDP 상세표 발표 일정 반영 |
| NCBEILQ027S | 200일 관측 노후 | 260일 | Z.1 분기 발표 일정 반영 |

운영 유예는 “오래돼도 정상”으로 무제한 허용하는 값이 아니다. 정상적인 다음
발표가 지나도 갱신되지 않으면 다시 WARN이 발생하도록 상한을 유지한다.

공식 확인처:

- BEA 뉴스 발표 일정: <https://www.bea.gov/news/schedule/>
- FRED GDP: <https://fred.stlouisfed.org/series/GDP>
- FRED 민간 비주거 고정투자: <https://fred.stlouisfed.org/series/A679RC1Q027SBEA>
- FRED M2: <https://fred.stlouisfed.org/series/M2SL>
- Federal Reserve Z.1 발표 일정:
  <https://www.federalreserve.gov/releases/z1/release-dates.htm>
- FRED 비금융기업 이익: <https://fred.stlouisfed.org/series/NCBEILQ027S>

## 4. 경고 전후

| 구분 | 감사 전 | 코드 반영 뒤 worktree 실측 |
|---|---:|---:|
| OK | 97 | 103 |
| WARN | 10 | 2 |
| FAIL | 0 | 0 |

worktree에는 master의 사용자 로컬 스크립트가 없으므로 WARN 2건만 보인다.
master 병합 뒤 예상 WARN은 다음 3건이다.

1. RSSB 상관 경고 — 실제 포트폴리오 관찰 신호이므로 유지
2. KMLM 상관 경고 — 실제 포트폴리오 관찰 신호이므로 유지
3. `fix_action.py` — 운영 DB를 직접 바꿀 수 있는 사용자 로컬 스크립트이므로 유지

`check_move.py`는 읽기 전용 확인 스크립트라 정보성 OK로 분류한다. 두 사용자
파일은 수정·삭제하지 않는다.

## 5. 회귀 방지

- 원천 파생 지표 5종의 장기 동일값이 중복 WARN을 내지 않는지 고정
- FRED 계열별 cadence 값 고정
- 실제 `docs/THRESHOLDS.md`가 현재 config 생성물과 같은지 매 테스트에서 확인
- 위험/조회 로컬 스크립트 분류 고정

다음 단계는 Phase 32의 관측일/수집일 lineage 및 단계별
`ok/degraded/failed` 상태 계약이다.
