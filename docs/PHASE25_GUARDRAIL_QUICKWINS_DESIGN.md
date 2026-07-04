# Phase 25 (설계) — 가드레일 퀵윈 5종 (Q1~Q5)

> 작성: 2026-07-04 / 출처: `docs/STRATEGY_REVIEW_v2026.07.04.md` S1·S4·S5·U4·U6
> 성격: **설계 박제**. 각 항목 반나절 이하, 상호 독립 (어느 것부터든, 부분 채택 가능).
> 원칙: 신규 격발 룰 0 — 전부 감시([WARN]/[FAIL])·인프라·문서.
> 권고 착수 순서: Q2(CI, 이후 모든 작업의 안전망) → Q1(DB) → Q3(비히클) → Q4 → Q5.

---

## Q1. DB 무결성 감시 — Drive SQLite 포크/부패 조기 적발 (S1)

**문제**: 구글 드라이브 위 SQLite + 2 PC. 단일 기록자(스케줄러 권위)로 쓰기 경합은
해소됐으나, **동기화 지연 중 양쪽 실행 → 파일 포크**는 감지 장치가 없다.
backup 10세대로 복구는 가능 — 공백은 "감지".

**설계** (`health_check.py` 점검 3종 추가):
1. `PRAGMA quick_check` — 부패 시 [FAIL] (수집 전 단계에서, backup_db 직후).
2. **기록자 lockfile**: `chronos.db.writer.json` (DB 옆) — 스케줄러 권위 저장 성공 시
   `{hostname, timestamp, db_size}` 기록. health_check 는 직전 기록 호스트 ≠ 현재
   호스트인데 **타임스탬프 간격 < 동기화 여유(기본 30분)** 이면 [WARN]
   ("다른 PC가 방금 기록 — Drive 동기화 완료 확인 후 실행").
3. `-wal`/`-shm` 잔존 + mtime 이 DB 본체보다 오래 새것이면 [WARN] (비정상 종료 흔적).

**테스트**: 부패 DB 픽스처 → FAIL / 타 호스트 30분 내 기록 → WARN / 정상 → OK.
**추정**: 3h.

---

## Q2. CI — GitHub Actions 회귀 안전망 (S4)

**전제 확인 완료**: 테스트는 hermetic (conftest `temp_db` 가 임시 SQLite 로
DB_PATH 패치, `pytest -m "not live_api"` 는 네트워크 무관) → CI 즉시 가능.

**설계** (`.github/workflows/tests.yml` 신규):
```yaml
name: tests
on: [push, pull_request]
jobs:
  pytest:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r requirements.txt
      - run: python -m pytest -m "not live_api" -q
```
⚠️ 확인 사항: requirements.txt 에 streamlit 등 무거운 의존 포함 — CI 시간이 길면
`requirements-ci.txt` 분리는 후속 (첫 버전은 그대로 — 단순 우선).
**막는 사고**: "로컬에서 pytest 안 돌리고 커밋" 경로 + 새 PC 환경 재현성 상시 검증.
**추정**: 1h (첫 그린런 확인 포함).

---

## Q3. 비히클 리스크 모니터 — 코어 8자산 건전성 (U4)

**문제**: 코어 8 중 목표 위기(2000/2008/2020)를 실제로 겪은 펀드는 QLD/EDV/AVUV 뿐.
신생 스태킹 ETF(RSSB'23/RSSY'24/GDE'22/CTA'22)·단일 매니저(KMLM/CTA)의
**폐지·유동성 리스크를 아무도 안 보고 있다** (RSST→CTA 교체를 이미 겪었음에도).

**설계**:
1. config `PORTFOLIO_TICKERS` 에 필드 2종 추가 (무파괴):
   `"aum_floor_musd": 50` (미달 [WARN], 절반(25) 미달 [FAIL]) / `"fallback": "대체후보"`
   — ✅ **대체 후보 결재 완료 (2026-07-04)**:

   | 코어 | fallback (1순위) | 비고 |
   |---|---|---|
   | RSSB | NTSX + 채권 보완 | 스태킹 계열 유일 대체 — 완전 동등물 없음 |
   | RSSY | 제거 + RSSB 증액 | 캐리 단독 대체물 부재 — 무리하게 채우지 않음 |
   | GDE | GLD+SPY 수동 스태킹 (9:9) | 수동이지만 정확한 복제 |
   | CTA | KMLM 일원화 | 추세추종 상호 백업 |
   | KMLM | CTA 일원화 | 〃 |
   | EDV | ZROZ | STRIPS — 듀레이션 최근접 |
   | AVUV | DFSV (2순위 VBR) | 팩터 근접 우선, 유동성 차선 |
   | QLD | (없음) | AUM 수십억 달러 — 폐지 리스크 사실상 0 |
2. `health_check.py` **월 1회** 점검 (`check_vehicle_health`, 매월 첫 실행일):
   yfinance `fund_data`/info 로 totalAssets + 20일 평균 거래대금 조회 →
   임계 미달 시 [WARN/FAIL] + fallback 후보 표시. 조회 실패는 [WARN]("확인 불가")
   — fail-closed 아님 (정보성 감시라 수집 차단 금지).
3. 대시보드 노출 없음 — health_check 결과만 (Phase 17 "패널 다이어트" 방향 유지).

**테스트**: 임계 미달 mock → WARN / fallback 필드 스키마 가드.
**추정**: 3h.

---

## Q4. 사령관 실격 프로토콜 — 종이 1페이지 (U6)

**문제**: 시스템 불능(DB 포크·PC 고장·수집 마비) + 위기 **동시** 발생 시 따를 최소
규범이 없다. 비용 0 의 꼬리 위험 보험.

**설계** (`docs/EMERGENCY_PROTOCOL.md` — A4 1장, 인쇄 전제, 규칙 4개만):
```
🚨 시스템 불능 시 최소 행동 규범 (이것만 지키면 파산 없음)
1. 생존 밴드(각 5%, RSSB 10%) 이하 매도 금지 — 어떤 이유로도.
2. 레버리지(QLD) 신규 매수 금지 — 시스템 복구 전까지.
3. 적립은 SGOV 또는 RSSB 만 — 판단이 필요한 배분 금지.
4. 신규 룰 판단 금지 — "기억나는 룰" 재량 적용이 최악 (복구 후 시스템으로).
+ 복구 절차 3줄: backup 복원 명령어 / health_check / 최신 인수인계 위치
```
⚠️ 내용은 §0~§4 에서 파생하되 **1페이지 초과 금지** — 위기 중 읽을 수 있는 길이가
요건. 사령관 결재 후 확정·인쇄.
**추정**: 1h.

---

## Q5. 임계표 자동 생성 — 문서-코드 표류 영구 종결 (S5)

**문제**: §47 이 수동 정합이었다 (§2 본문 구 임계 2+1건 손교체). config 가 SSOT 인데
문서 갱신이 사람 손 → 같은 계열 작업이 재발할 구조.

**설계** (`gen_threshold_table.py` 신규, 수동 실행 도구):
1. config 의 격발 상수 dict (VIX_WEATHER/LAYER0·1_THRESHOLDS/QLD_CUTLOSS/SKEW_BRAKE/
   MOVE_THRESHOLDS/HOURGLASS/…) → markdown 표 stdout + `docs/THRESHOLDS.md` 생성.
   적응형(롤링 분위수) 항목은 "적응형 — 기준일 계산값" 으로 표기.
2. 인수인계서 §2 본문에는 표를 직접 삽입하지 않고 (이력 보존 원칙 §47.1 존중)
   "현재 유효 임계는 `docs/THRESHOLDS.md`(자동 생성) 참조" 각주 1줄만 추가.
3. health_check 에 THRESHOLDS.md mtime vs config.py mtime 비교 → config 가 더
   새로우면 [WARN] "임계표 재생성 필요" (재생성 자체는 수동 — 자동 커밋 없음).

**테스트**: 표 생성 결정론 + 주요 dict 누락 가드 (RULE 상수 신설 시 표 미등록 적발).
**추정**: 3h.

---

## 전체 요약

| # | 항목 | 막는 사고 | 추정 |
|---|---|---|---|
| Q1 | DB 무결성 3종 | Drive 포크·부패 무감지 | 3h |
| Q2 | GitHub Actions CI | 테스트 미실행 커밋 회귀 | 1h |
| Q3 | 비히클 모니터 | ETF 폐지 통보를 뉴스로 아는 사태 | 3h |
| Q4 | 종이 프로토콜 | 시스템+위기 동시 불능 시 재량 폭주 | 1h |
| Q5 | 임계표 자동화 | §47류 수동 정합 재발 | 3h |

합계 ~11h.

> ✅ **결재 완료 (2026-07-04)**: Q3 fallback 표(§Q3) + AUM floor 50/25 M USD /
> Q4 문안 초안 4규칙 그대로 확정 (규칙 5 추가 금지 — 1페이지가 요건) /
> Q1 동기화 여유 30분.
