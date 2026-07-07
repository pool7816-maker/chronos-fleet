# 시스템 전수 감사 v2026.07.05 (사령관 지시 "전수 감사 시작")

> 범위: collectors 전체 / pages 9종 / analyzers 잔여 / 판정↔테스트 매트릭스.
> (regime·database·shadow 는 §36 + 2026-07-04 세션에서 기감사.)

## 수정 완료 (즉시 조치 2건)
| # | 발견 | 조치 |
|---|---|---|
| A-1 | **FRED api_key 로그 노출** — requests 예외 str()에 전체 URL 포함 → print/run log | `_redact` 마스킹 5지점 |
| A-2 | `_qqq_sma200_consec_below_days` QQQ 전 이력 fetchall (DB 성장 비례 악화) | LIMIT 260 (의미 보존 — 소비처 ≥126/==0 뿐) |

## ⭐ 최대 발견 (A-3) — 판정 테스트 공백 5종
run_regime 출력 키 기준 E2E/직접 테스트 **모두 부재**:
- `_judge_reverse_vix` (역 VIX — 생존밴드까지 매도 확장, **격발 룰**)
- `_judge_extreme_fear` (극단 공포 합류 — Yellow→Green 예외, **격발 룰**)
- `_judge_ammo_snapshot` (Yellow 심화 20:40:40 스냅샷, **격발 연관**)
- `_judge_year_end_tlh` / `_judge_crisis_alpha` (세금·정보성)
→ 극단 국면(VIX>40, F&G≤20)에서만 발동하는 룰들이라 실전에서 첫 검증되는 구조.
→ ✅ **핀 12종 작성 완료 (2026-07-05, tests/test_judge_gaps.py — 첫 실행 전부 통과, 5개 판정 모두 방법론 일치 확인)**.
나머지 23종 judge 는 직접(13) 또는 출력 키 E2E(10) 커버 확인.

## 통과 판정
- **collectors**: timeout/재시도/'.'필터/dropna/키마스킹(A-1 후) 완비. yahoo
  per-ticker ~30회/run 은 레이트리밋 원천이나 기존 완화책으로 수용(관찰).
- **pages**: §38 읽기전용 계약 준수 — 쓰기 전부 사용자 트리거(버튼/체크박스+
  세션 가드), `run_regime(save=True)` 잔존 0, evaluate_regime 1회/rerun.
- **analyzers 잔여**: 커넥션 try/finally 정상, 0-나눗셈 가드 확인
  (period_analytics total_weight / portfolio_state total_value), ai_context DB 미접속.
- **관찰(비조치)**: regime 헬퍼 커넥션 ~30회/판정 — DB-first 캐시로 핫패스 기최적화,
  리팩토링 리스크 > 이득. 실측 저하 시에만 재론.
