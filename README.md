# 크로노스 함대 (chronos-fleet)

Python/Streamlit 기반 투자 포트폴리오 관리 시스템.
이 문서는 **새 PC에서 10분 내 복구**를 목표로 한다. (Phase 14 정비)

---

## 1. 빠른 시작

```bat
cd <레포 경로>            :: 데스크탑 D:\chronos-fleet  /  노트북 C:\chronos-fleet
venv\Scripts\activate
streamlit run app.py
```

브라우저가 안 열리면 터미널에 표시되는 `http://localhost:8501` 접속.

---

## 2. 노트북 vs 데스크탑 (경로 차이)

| | 데스크탑 | 노트북 |
|---|---|---|
| 레포 | `D:\chronos-fleet` | `C:\chronos-fleet` |
| 공용 DB | `G:\내 드라이브\chronos-fleet-db\chronos.db` (둘 다 동일) | 〃 |

- **`run_collect.bat` 는 자기 위치 기준(`%~dp0`)으로 동작** → C/D 어디서 실행해도 됨. 경로 하드코딩 없음.
- DB 는 Google Drive 동기화이므로 **두 PC 동시에 쓰기 금지** (수집/대시보드 충돌 시 백업으로 복구).
- G드라이브 미연결 PC 는 자동으로 로컬 `data\chronos.db` 로 fallback (← 다른 PC 와 분리되니 주의). `health_check.py` 가 경고로 알려줌.

---

## 3. 시스템 점검 (문제 생기면 제일 먼저)

```bat
venv\Scripts\python.exe -X utf8 health_check.py
```

`[OK]/[WARN]/[FAIL]` 로 출력. **FAIL 이 있으면 그 줄부터 해결**.

| 항목 | 의미 |
|---|---|
| Repo / DB path | 현재 레포·DB 위치 |
| DB 위치: Google Drive vs 로컬 fallback | 로컬이면 다른 PC 와 DB 분리됨 |
| secrets / API 키 | FRED(수집 필수) / ANTHROPIC / GEMINI |
| DB 스키마 | 필수 테이블·컬럼(mdd_52w 등) 존재 |
| 최근 수집일(VIX) | 며칠 전 데이터인지 |

---

## 4. secrets.json (API 키)

위치: **DB 와 같은 폴더** = `G:\내 드라이브\chronos-fleet-db\secrets.json`

```json
{
  "FRED_API_KEY": "...",
  "ANTHROPIC_API_KEY": "...",
  "GEMINI_API_KEY": "..."
}
```

- `FRED_API_KEY` 없으면 매일 수집 불가. `ANTHROPIC/GEMINI` 는 해당 AI 만 비활성(앱은 동작).

---

## 5. 매일 자동 수집

- 스크립트: `run_collect.bat` (→ `collect_all.py` 실행, 로그는 `logs\collect_log.txt`)
- 스케줄러: Windows 작업 스케줄러 `ChronosFleet_Collect` (09:00 + 15:00 KST + 로그온 시 + 놓치면 따라잡기)
- 수동 실행: `run_collect.bat` 더블클릭 또는 터미널에서 실행.

---

## 6. DB 백업

```bat
venv\Scripts\python.exe -X utf8 backup_db.py        :: 최근 10개 유지
```

- 저장 위치: `G:\내 드라이브\chronos-fleet-db\backups\chronos_YYYYMMDD_HHMMSS.db`
- **마이그레이션·대량 변경 전 1회 실행 권장**.

---

## 7. 개발/검증

```bat
:: 문법 검사
venv\Scripts\python.exe -X utf8 -m py_compile <파일>

:: 룰/스키마 회귀 테스트 (외부 API 무관 — 네트워크 불필요)
venv\Scripts\python.exe -X utf8 -m pytest -m "not live_api" -q

:: 외부 API 포함 전체 테스트 (네트워크 필요)
venv\Scripts\python.exe -X utf8 -m pytest -q
```

- AI 모델 ID 변경은 **`ai_models.py` 한 곳만** 수정.
- 일지 토큰/비용 측정: `python -X utf8 measure_reviews.py [--rate <단가>]`

---

## 8. 문제 발생 체크리스트

1. **앱이 안 켜짐** → `health_check.py` 실행 → FAIL 항목 확인.
2. **AI 분석 비활성** → secrets.json 의 ANTHROPIC/GEMINI 키 확인.
3. **데이터가 오래됨** → `run_collect.bat` 수동 실행 → `logs\collect_log.txt` 확인.
4. **`database is locked`** → 다른 PC/창에서 DB 쓰는 중인지 확인 (busy_timeout 30초 자동 대기).
5. **DB 손상 의심** → `backups\` 최신 파일을 `chronos.db` 로 복사.
6. **노트북에서 DB 가 비어 보임** → G드라이브 동기화 완료 대기 (health_check 의 'Google Drive' 표시 확인).

---

## 9. 주요 구조

- `app.py` — 진입점 / `pages/01~09_*.py` — 사이드바 페이지
- `analyzers/regime.py` — 레짐 판정 엔진 (`run_regime(save=True/False)`)
- `database.py` — SQLite 스키마·CRUD / `config.py` — 임계값 상수
- `ai_models.py` — AI 모델 레지스트리 / `collect_all.py` — 일일 수집
- 개발 규칙·히스토리: **`CLAUDE.md`** 참조
