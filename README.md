# 크로노스 함대 (chronos-fleet)

> 정식 전략명: **크로노스 적응형 성장 전략** (Chronos Adaptive Growth). 정책 식별자는 `adaptive_growth_v2`를 유지한다.

Python/Streamlit 기반 투자 포트폴리오 관리 시스템.
개인 1인용 프로젝트다. **주 PC를 교체할 때 이 저장소 하나로 본체와 어드바이저를 함께 설치**한다.
운영 DB는 주 PC의 `D:\chronos-system\chronos-data\db\chronos.db`다. 실제 적용 스키마 버전은
읽기 전용 조회와 [실행 결과](docs/BROKER_FULL_SYNC_20261111.md)·`schema_migrations.py`로 확인한다.
연구 자료는 지정 Google Drive(`G:\내 드라이브\Chronos-Cloud\크로노스 시장자료`)에서
읽으며 DB·투자자료·키는 GitHub에 올리지 않는다.

작업 위치·자료 탐색은 [시스템 지도](docs/CHRONOS_MAP.md), 공통 개발 방법은 [개발 기본 원칙](docs/CHRONOS_DEV_PRINCIPLES.md),
반복 주의 사례는 [실패 사례](docs/FAILURE_CASES.md), 새 개발 채팅 시작은 [시작 안내](docs/START_NEW_CHAT.md)를 사용한다.
전체 목적·설계·자료 위치·운영 경계는 [시스템 인수인계](chronos_handover_v2026.08.02.md),
실제 남은 작업은 [현재 TODO](docs/TODO_NEXT.md)를 확인한다.

---

## 1. 빠른 시작

### 새 주 PC로 이전

1. 기존 지정 기록자를 중지할 범위와 최신 검증 백업을 확인한다.
2. 새 Windows PC의 로컬 고정 저장소에 운영 사본을 복원하고 먼저 읽기 전용으로 검증한다.
3. 본체와 상담을 별도 폴더에 구성하고, 단독 기록자 전환과 서버·백업·감시·예약을 검증한다.

현재 복구 근거와 미검증 범위는 [운영 인계](docs/PLATFORM_HANDOVER_20261028.md) 및
[현재 TODO](docs/TODO_NEXT.md)를 따른다. 읽기 전용 이전 계획 도구는 `recovery_host_plan.py`다.

### 이미 설치된 PC

```bat
cd <레포 경로>            :: 데스크탑 D:\chronos-system\chronos-fleet  /  노트북 C:\chronos-fleet
venv\Scripts\activate
streamlit run app.py
```

브라우저가 안 열리면 터미널에 표시되는 `http://localhost:8501` 접속.

본체는 시장 모니터링·거래/현금·세금·계산기·일지 보관을 담당한다.
AI 상담·정밀분석·회고 해석은 별도 `D:\chronos-system\chronos-advisor` 프로젝트에서 요청한다.
Phase 106에서 본체 AI 메뉴/생성 호출을 제거했으며 기존 저장 기록은 유지한다.

---

## 2. 노트북 vs 데스크탑 (경로 차이)

| | 데스크탑 | 노트북 |
|---|---|---|
| 레포 | `D:\chronos-system\chronos-fleet` | `C:\chronos-fleet` |
| 운영 DB | `D:\chronos-system\chronos-data\db\chronos.db` | 지정 읽기 전용 경로 |

- **`run_collect.bat` 는 자기 위치 기준(`%~dp0`)으로 동작** → C/D 어디서 실행해도 됨. 경로 하드코딩 없음.
- 현재 운영 경로와 기록자는 Git 제외 `chronos.local.json`과 대조한다.
  현재 지정 기록자는 `DESKTOP-M39QKF4`다. 주 PC는 API_ONLY이며 보조 PC와 상담은 읽기 전용이다.
- `G:\내 드라이브\Chronos-Cloud\과거 보관\chronos-fleet-db\chronos.db`는 보존 원본이다. 재연결·역복사 금지.
- 계획된 기록자 교체 때만 `CHRONOS_WRITER_HOST`를 새 PC의 호스트명으로
  명시하고 `health_check.py`에서 일치를 확인한다. 양쪽에 동시에 같은 값을
  설정해 쓰기 권한을 주지 않는다.
- 지정 DB 경로가 누락되거나 모호하면 중단하고 설치 설정과 저장소 상태를 확인한다. 로컬 자동 폴백 금지.
- `CHRONOS_ALLOW_LOCAL_DB=1`은 격리된 테스트/local-dev 전용이다. 운영 수집,
  매매 입력, 마이그레이션에는 사용하지 않는다.
- 스키마 변경은 `migrate_db.py --plan`과 검증 백업을 거쳐 명시 적용한다.
  기존 백업은 KEEP_ALL로 보존하며, 선택 v16은 `--only 16`으로 v15와 분리한다.

---

## 3. 시스템 점검 (문제 생기면 제일 먼저)

```bat
venv\Scripts\python.exe -X utf8 health_check.py
```

`[OK]/[WARN]/[FAIL]` 로 출력. **FAIL 이 있으면 그 줄부터 해결**.

| 항목 | 의미 |
|---|---|
| Repo / DB path | 현재 레포·DB 위치 |
| DB 해상 mode/source/candidate | shared 1개인지, 모호하거나 미연결인지 |
| 지정 기록자 / 수집 lease | 현재 PC 쓰기 권한과 중복 수집 여부 |
| secrets / API 키 | FRED(수집 필수), 본체 AI 키 불필요 |
| DB 스키마 | migration 버전/checksum과 필수 테이블·컬럼 |
| 수집 실행 / lineage | 최근 run 상태·누락 키·원천 관측일·비정상 단계 |
| 최근 수집일(VIX) | 며칠 전 데이터인지 |

---

## 4. secrets.json (API 키)

위치는 현재 설치 설정의 운영 DB 폴더다.

```json
{
  "FRED_API_KEY": "..."
}
```

- `FRED_API_KEY` 없으면 매일 수집 불가. 별도 어드바이저는 클라이언트의 연결을 사용한다.
  기존 AI 키가 저장되어 있어도 본체 화면에서 사용하지 않으며 임의로 삭제하지 않는다.

---

## 5. 매일 자동 수집

- 스크립트: `run_collect.bat` (→ `collect_runtime.py`가 import 전 상태를 기록한 뒤
  `collect_all.py` 실행, 로그는 `logs\collect_log.txt`)
- 현재 시장 수집 작업은 `ChronosFleet_Unattended_COLLECTOR`(09:00 + 15:00 KST + StartWhenAvailable)다.
  증권사는 `ChronosFleet_BrokerEvidence_Daily`로 매일 10:20 KST 및 부팅·절전 복귀 3분 뒤에 수집한다.
  옛 `ChronosFleet_Collect`/`ChronosFleet_ServerPilot`은 Disabled다.
- 스케줄러와 수동 수집은 지정 기록자 PC에서만 실행된다.
- 수동 실행: `run_collect.bat` 더블클릭 또는
  `venv\Scripts\python.exe -X utf8 collect_runtime.py --source cli_manual`.
- 같은 DB의 수집은 lease로 한 번에 하나만 허용한다. 중복 실행은 종료 코드 3으로
  거부되며, stale lease는 12분 TTL 뒤 자동 회복한다. 원인 확인 전 행을 직접
  삭제하지 않는다.
- Streamlit 페이지 단순 로드/rerun은 수집·백필·마이그레이션·가격 네트워크
  호출을 하지 않는다. 대시보드의 `🔄 지금 업데이트`는 기록자 PC의 명시적
  수집 버튼이다.
- 수집은 `ok/degraded/failed`로 기록된다. 일부 소스 누락이나 선택 단계 실패는
  `degraded`로 계속 실행하되 health에서 경고하고, critical 실패만 exit 1이다.
- 지표의 수집일·실제 관측일·확보 시각은 각각
  `market_indicators.date` / `indicator_meta.observation_date` /
  `indicator_meta.retrieved_at`으로 분리된다.

---

## 6. DB 스키마 변경

Phase 111의 판단 기록 기능은 선택 migration 8이다. 버전 7은 기존 운영과 호환되고
새 판단 저장/조회만 이관 후 활성화된다. `--status`의 compatible=true와 pending 8은
함께 나올 수 있다. `--plan`의 required/optional pending을 구분하고 실제 공용 DB 적용은
별도 승인 후 진행한다. 앱 로드가 선택 기능을 자동 이관하지 않는다.
설계·시험·적용 이력: `docs/PHASE111_DECISION_EVENT_JOURNAL.md`.
2026-10-01 당시 주 PC에서는 승인 후 `df05223` 코드 배포와 공용 DB 버전 8 이관을 완료했다.
다른 설치의 DB 이관은 자동 실행하지 않는다.

Phase 112 승인 배포 완료: 투자 일지의 기회 관찰·동일 조건 오프라인 비교 연구.
제공 자료·연구 일정을 해시 ZIP으로 보관하며 DB/생산 전략을 수정하지 않는다.
실제 v2 전체 재현·원천 진위·계좌 성과는 미인증이다.
사용법/배포·미검증 범위: `docs/PHASE112_OPPORTUNITY_RESEARCH.md`.
후속 우선순위와 승인 범위는 `docs/TODO_NEXT.md` §1.1을 따른다.

앱과 수집은 스키마를 자동 변경하지 않는다. 새 코드 적용 전 지정 기록자 PC에서
아래 순서로 확인한다.

```bat
venv\Scripts\python.exe -X utf8 migrate_db.py --status
venv\Scripts\python.exe -X utf8 migrate_db.py --plan
venv\Scripts\python.exe -X utf8 migrate_db.py --apply
venv\Scripts\python.exe -X utf8 health_check.py
```

- `--status`와 `--plan`은 읽기 전용이고, DDL은 `--apply`에서만 실행된다.
- `--apply`는 무결성 검사와 sqlite 백업에 성공한 뒤 한 트랜잭션으로 적용한다.
- 보조 PC에서는 `--apply`가 거부된다. 스키마 downgrade는 자동 수행하지 않는다.

---

## 7. DB 백업

```bat
venv\Scripts\python.exe -X utf8 backup_db.py        :: KEEP_ALL, 삭제 없이 보관
```

- 저장 위치: 현재 지정 DB 옆 `backups\chronos_YYYYMMDD_HHMMSS_ffffff_UUID.db`.
- 수동·수집·이관·정비의 기본은 **KEEP_ALL(삭제 없이 보관)**이다. 과거 최근 60개 정책은 종료했다.
  양수 `keep`는 삭제가 있는 과거 명시 정비 인터페이스이므로 별도 삭제 승인 없이 호출하지 않는다.
  같은 시각에도 새 파일만 만들며 이전 백업을 덮어쓰지 않는다. 새 정기 외부 백업은 별도 보호 디렉터리다.
- **마이그레이션·대량 변경 전 1회 실행 필수**. 파일 복사 대신 SQLite backup
  API를 사용하므로 일관된 스냅샷을 만든다.

---

## 8. 개발/검증

```bat
:: 문법 검사
venv\Scripts\python.exe -X utf8 -m py_compile <파일>

:: 룰/스키마 회귀 테스트 (외부 API 무관 — 네트워크 불필요)
venv\Scripts\python.exe -X utf8 -m pytest -m "not live_api" -q

:: 외부 API 포함 전체 테스트 (네트워크 필요)
venv\Scripts\python.exe -X utf8 -m pytest -q
```

- 별도 어드바이저의 모델은 클라이언트에서 선택한다. `ai_models.py`는 구 공급자 점검 호환용이다.
- 일지 토큰/비용 측정: `python -X utf8 measure_reviews.py [--rate <단가>]`

### 8.1 Codex·Claude 구독 앱에서 Chronos 조회

Phase 47-C의 로컬 MCP 서버는 API 키 없이 사용자가 로그인한 네이티브 AI 앱에
Chronos DecisionPacket과 가상 주문 계산을 읽기 전용으로 제공한다.
사용자 전역에는 등록하지 않고 `D:\chronos-system\chronos-advisor` 전용 프로젝트에서만 노출한다.
이 전용 프로젝트의 Chronos 투자 질문은 접두어 없이 기본 처리한다. `크로노스 제외`나
`일반 질문`을 명시하면 도구를 사용하지 않는다.

```bat
venv\Scripts\python.exe -X utf8 check_chronos_mcp.py
venv\Scripts\python.exe -X utf8 check_chronos_mcp.py --live
venv\Scripts\python.exe -X utf8 check_chronos_mcp_scope.py
```

도구는 컨텍스트·현재 상태·전략 권위·전체 패킷·17개 전술·단일 주문·월 적립·
짝매도·M1 전환·딥바이·근거 조회 11개에 자료 목록/본문·투자환경 조회 3개를 더한
총 14개다. DB 연결은 서버 프로세스에서
`query_only`로 강제하며 수집·migration·실제 주문 기능은 없다. 연결 예시와 장애
복구는 `docs/PHASE47_READONLY_MCP.md`를 본다.

### 8.2 별도 어드바이저와 구 공급자 점검 도구

현재 상담은 `D:\chronos-system\chronos-advisor`에서 진행하며 본체의 AI 메뉴·공급자 선택은 제거됐다.
투자환경·방법론·거래·필요한 최신 일지를 읽기 전용 도구로 참조한다.
설정·원본 폴더를 이번 UI 분리 때문에 옮길 필요는 없다. 코드 적용 후에는
MCP를 재연결하고 새 상담을 시작한다.

아래 CLI는 구 ASK 공급자 어댑터를 점검하기 위해 보존한 개발 도구다.
네이티브 상담의 필수 실행 절차가 아니며 `--live`는 실제 자료를 외부 모델에 보내므로
전송 범위와 사용자 승인을 먼저 확인해야 한다. 자동 실행하지 않는다.

```bat
:: 설치·ChatGPT 로그인 상태만 확인
venv\Scripts\python.exe -X utf8 check_codex_subscription.py

:: 최신 DecisionPacket으로 실제 월정액 구조화 호출 1회
venv\Scripts\python.exe -X utf8 check_codex_subscription.py --live
```

### 8.3 로컬·GitHub·Google Drive 인수인계서 동기화

정본은 Git으로 추적되는 로컬 `master`와 실제 GitHub `origin/master`다.
Google Drive의 `chronos_handover_v2026.08.02.md`는 그 정본의 미러다.

```bat
:: 읽기 전용 3자 일치 검사
venv\Scripts\python.exe -X utf8 handover_sync.py --check

:: master fast-forward와 GitHub push 성공 후에만 Drive 미러 갱신
venv\Scripts\python.exe -X utf8 handover_sync.py --apply
venv\Scripts\python.exe -X utf8 handover_sync.py --check
```

- `--apply`는 현재 브랜치가 깨끗한 `master`이고 로컬 HEAD, 로컬
  `origin/master` ref, 실제 GitHub 원격 SHA가 모두 같아야 실행된다.
- Drive 인수인계서 대상은 `G:\내 드라이브\Chronos-Cloud\인수인계\GitHub for Desktop`(또는 기존 경로 설정)에서 단 하나만
  찾아야 한다. 여러 후보가 보이면 `CHRONOS_HANDOVER_MIRROR`로 정확한 파일을
  지정한다.
- 동기화 기준은 [CHRONOS_DEV_PRINCIPLES.md](docs/CHRONOS_DEV_PRINCIPLES.md)를 따른다.
  일반 로컬 개발에는 원격 동기화를 강제하지 않으며, 공통 개발 문서가 변경되어 정본에 반영된 경우
  GitHub와 `G:\내 드라이브\Chronos-Cloud\인수인계\chronos-fleet-common-docs` 미러(인수인계서 변경 시 `handover_sync.py` 포함)를 함께 갱신한다.
- Drive에서 로컬로 자동 역복사하지 않는다. 서로 다르면 Git 이력을 먼저
  통합·검증하고 push가 성공한 뒤 Drive를 갱신한다.

---

## 9. 문제 발생 체크리스트

1. **앱이 안 켜짐** → `health_check.py` 실행 → FAIL 항목 확인.
2. **AI 상담 연결 불가** → 별도 어드바이저의 MCP 연결·설치 격리 점검. 본체 AI 키 추가로 해결하지 않음.
3. **데이터가 오래됨** → `run_collect.bat` 수동 실행 → `logs\collect_log.txt` 확인.
4. **`database is locked` / 중복 수집 거부** → 활성 수집과 lease를 확인하고
   끝날 때까지 대기한다. lease 행을 직접 삭제하지 않는다.
5. **보조 PC에서 쓰기 오류** → 정상 보호 동작이다. 지정 기록자 PC에서 입력한다.
6. **DB 미연결/후보 모호** → `chronos.local.json`의 운영 경로와 고정 저장소 상태를 확인한다.
7. **스키마 불일치** → `migrate_db.py --plan`으로 확인하고 지정 기록자에서 승인된 이관만 적용한다.
8. **DB 손상 의심** → 앱·수집을 중지하고
   `docs\EMERGENCY_PROTOCOL.md`의 검증·복원 순서를 따른다. 최신 파일을 검증 없이
   덮어쓰지 않는다.

---

## 10. 자산 교체할 때

**위성(개별주·소액 ETF) 추가/교체**: 할 일 없음. `04 매매` 페이지에 매매만 기록하면
다음날부터 성과 리포트에 자동 반영 (가격·수익률 자동 수집).

**코어 자산 교체**는 현재 생산 정책과 보관된 역사 정책을 구분한다.

- `adaptive_growth_v2`가 현재 생산 판단 정책이며 M1 수동 승인형 전환만 허용되고
  자동 주문은 꺼져 있다.
- 현재 코어 변경은 `ADAPTIVE_GROWTH_POLICY`의 새 정책 버전,
  replay·golden tests, 그림자 관찰, 전환 계획, 사용자 승인이 필요하다.
- `legacy_v5`와 `PORTFOLIO_TICKERS`의 목표·밴드는 역사 replay·회귀 감사 전용이며
  현재 판단이나 fallback의 권위가 아니다.
- 한 정책만 바꾸면 UI·ASK·전환 정렬이 어긋나므로 “한 줄 수정으로 끝”으로
  취급하지 않는다.

현행 생산 정책에 등록하는 형식:
```python
{"ticker": "NEW", "weight": 0.10, "min": 0.07, "max": 0.14,
 "survival": 0.05, "label_kr": "한글 설명"},
```
- 현행 `weight` 합계는 1.0(=100%)을 유지한다.
- **등록 안 하면** 그 자산은 "위성"으로 처리됨 → 성과는 보이지만 70/30 적립·밴드 같은
  전략 판정에선 빠짐. 주력으로 쓸 거면 반드시 등록.
- 변경 전후 두 정책의 목적과 승격 상태를 인수인계서와 방법론 다이제스트에 함께
  기록한다.
- 참고: 미국장이라 한국 월요일엔 전일(금) 가격이 잡혀 그날 수익률 0 으로 보일 수 있음 →
  화요일에 정상화 (정상 동작, 성과 리포트가 자동 보정).

---

## 11. 주요 구조

- `app.py` — 진입점 / 현재 전황·전략·포트폴리오·운영·연구 9개 페이지 라우팅
- `analyzers/operations_console.py` — 실제 생산과 장기 목적지를 합성한 읽기 모델
- `analyzers/tactic_registry.py` — 17개 전술 설명 단일 레지스트리
- `analyzers/policy_adapter.py` / `strategy_transition.py` — adaptive 정책·전환 계획
- `analyzers/regime.py` — 레짐 판정 엔진 (`run_regime(save=True/False)`)
- `database.py` — 공용 DB fail-closed 해상·보조 PC 강제 읽기 전용·CRUD
- `schema_migrations.py` / `migrate_db.py` — 명시적 스키마 버전 관리
- `collect_lease.py` — 지정 기록자와 단일 수집 lease
- `indicator_meta` — 지표별 출처·관측일·파생 입력 lineage
- `collection_run` / `collection_stage` — 수집 실행·단계 3상태 원장
- `config.py` — 임계값·운영 상수
- `ai_models.py` — 구 공급자 점검 호환용 모델 레지스트리 / `collect_all.py` — 일일 수집
- `docs/CHRONOS_MAP.md` — Chronos 전체 위치·기능별 진입점·역할별 참조 지도
- `docs/CHRONOS_DEV_PRINCIPLES.md` — 간결한 공통 개발 기본 원칙
- `docs/FAILURE_CASES.md` — 반복 방지를 위한 실패·주의 사례
- `docs/HISTORY_INDEX.md` — 초기 기반~최신까지의 채택·기각·철회와 근거 문서 색인
- `docs/archive/HANDOVER_LEGACY_MANIFEST_v2026.07.19.md` — 구 인수인계서 원문 복구 봉인
- `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md` — 목표·자료·신호·밴드·전략·전술·행동·검증·과최적화 감사를 한 파일에 담은 독립 투자 운용 헌장
- `docs/METHODOLOGY_DIGEST.md` — 위 완전본에서 파생된 AI용 압축 컨텍스트
- 시스템 지도·개발 원칙: **`docs/CHRONOS_MAP.md`** · **`docs/CHRONOS_DEV_PRINCIPLES.md`**, 기술 컨텍스트: **`CLAUDE.md`**, 투자방법론 정본:
  **`docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`**, 구현·운용 정본:
  **`chronos_handover_v2026.08.02.md`** 참조
