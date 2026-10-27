# 🚨 크로노스 함대 — 비상 최소 행동 규범 (인쇄용 1페이지)

> **2026-10-13 현행 권한 안내:** 아래 2026-07-04 매매 행동 규칙은 과거 기록이다.
> 현재 v2의 목표·밴드·매매 근거로 사용하지 않는다. 현재 CTA Hard Floor는 0%로,
> 아래 전 자산 5% 문구와 다르다. 현행 판단은 방법론 정본·최신 패킷/계획을 따른다.
> 서버 이전/복구의 구현 경계는 [플랫폼 기반 문서](PLATFORM_FOUNDATION.md)를 함께 읽는다.
> 아래 G 드라이브/기록자 이름을 새 서버에 자동 복제하지 않는다.

> **적용 조건**: 시스템 불능(DB 손상·PC 고장·수집 마비·판정 불신) 상태에서
> 시장 위기가 겹쳤을 때. 시스템이 정상이면 이 문서가 아니라 시스템을 따른다.
> 결재 v2026.07.04 / 복구 절차 v2026.07.26 Phase 31 정합 —
> 행동 규칙 4개 초과 금지 (위기 중 읽히는 길이가 요건).

---

## 이 4개만 지키면 파산은 없다

### 1. 생존 밴드 이하 매도 금지 — 어떤 이유로도
각 자산 **5% 미만으로 팔지 않는다** (RSSB 는 10%).
공포가 극에 달해도, 누가 뭐라 해도, 0순위 절대 헌법이 우선한다.

### 2. 레버리지(QLD) 신규 매수 금지 — 시스템 복구 전까지
"지금이 바닥"이라는 확신이 들수록 금지. 딥바이 격발 판단은
컷로스·신호등·시나리오 분류가 함께 있어야 안전하다 — 눈대중 격발은
시스템이 막아온 바로 그 실수다.

### 3. 적립은 SGOV 또는 RSSB 만
정기 적립일이 왔으면 거르지 말되, 판단이 필요한 배분(승자 보급/딥바이/
밴드 충전)은 하지 않는다. SGOV 파킹이 기본값 — 복구 후 시스템이 재배치한다.

### 4. "기억나는 룰" 재량 적용 금지
룰의 절반만 기억난 상태의 집행이 최악이다 (예: 매도 룰만 기억하고
휩소 필터를 잊는 경우). 위 1~3 외의 모든 행동은 복구 후 시스템으로.

---

## 안전 복구 절차

1. **쓰기 중지**: 지정 기록자 `DESKTOP-M39QKF4`에서 Streamlit·수동 수집을
   종료하고 작업 스케줄러 실행이 끝났는지 확인한다. 활성 lease나
   `chronos.db-journal/-wal/-shm`가 있으면 사라질 때까지 기다린다.
2. **공용 원장 확인**: Google Drive 동기화를 완료한다. 공용 DB를 찾지 못하면
   중단한다. 로컬 자동 폴백이나 `CHRONOS_ALLOW_LOCAL_DB=1`로 계속 운용하지 않는다.
3. **백업 검증**: `backups\`의 KEEP_ALL 보존 자료 중 복구 시점 직전 후보를 고르고,
   **백업본 자체를 먼저 검증**한다. 후보 파일을 `CHRONOS_DB_PATH`로 지정해
   `health_check.py`의 `quick_check`·스키마·최신일을 확인한다.
4. **원본 보존 후 복원**: 현재 `chronos.db`를 삭제하지 말고 시각이 붙은
   `chronos.failed_YYYYMMDD_HHMMSS.db`로 보존한 뒤, 검증된 백업을
   `chronos.db`로 복사한다. Google Drive 동기화 완료까지 기다린다.
5. **스키마 확인**: 환경변수를 원래대로 되돌리고 지정 기록자에서
   `migrate_db.py --status` → `migrate_db.py --plan`을 실행한다. pending이
   있을 때만 `migrate_db.py --apply`한다. 자동 downgrade와 lease 행 직접 삭제 금지.
6. **재개 검증**: `health_check.py` → `collect_all.py --source cli_manual` →
   `health_check.py` 순서로 모두 정상임을 확인한 뒤 Streamlit과 스케줄러를 재개한다.

```bat
cd D:\chronos-fleet
venv\Scripts\python.exe -X utf8 migrate_db.py --plan
venv\Scripts\python.exe -X utf8 health_check.py
venv\Scripts\python.exe -X utf8 collect_all.py --source cli_manual
```

- 인수인계 전문: 저장소 루트 `chronos_handover_*.md` (최신 버전)
- 새 PC 복구: 저장소 `README.md`

---
*인쇄해서 책상에. 이 문서가 필요한 날은 이 문서를 찾을 정신이 없는 날이다.*
