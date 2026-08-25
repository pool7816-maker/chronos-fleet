# Phase 76 — 인수인계 완전성·새 창 재개 감사

> 감사일: 2026-08-25 KST
> 범위: 현재 인수인계서, 개발 계약, TODO, 방법론, Phase 31~75 이력, 공용 DB,
> 크로노스 어드바이저, GitHub·Google Drive 인계 경계
> 전략·밴드·DB schema·자동 주문 권한 변경: 없음

## 1. 목적

새 Codex 창이 `chronos_handover_v2026.08.02.md` 하나를 먼저 읽어도 다음을 잘못
추측하지 않게 하는 것이 목적이다.

- 현재 생산 판단 정책과 자동 주문 권한의 차이
- v2 투자 논리·밴드·전술과 보관된 v5의 권한
- 현재 보유·현금·전환 과제와 동적 수치의 사용 한계
- 거래·현금·분류 입력이 포트폴리오·정책·ASK까지 연결되는 방식
- 앱 AI 상담과 전용 크로노스 어드바이저의 차이
- 공용 DB·수집·건강·복구·worktree·배포·Drive 미러 절차
- 완료 이력과 실제 남은 작업

파일명은 기존 `handover_sync.py`와 Drive 미러의 호환성을 위해 유지한다. 제목과
본문이 현재 정본이며 날짜가 박힌 파일명 자체를 현재 상태 날짜로 해석하지 않는다.

## 2. 발견된 표류

| 영역 | 발견 | 처분 |
|---|---|---|
| 머리말 | 코드 기준이 Phase 74에서 멈춤 | Phase 75와 이번 감사를 반영 |
| 검증선 | Phase 67의 279개·1,165개가 현재값처럼 남음 | Phase 75 기준선과 최종 Phase 76 검증으로 교체 |
| DB | migration 4/4로 설명 | 위성 메타데이터·전환 mode를 포함한 6/6으로 교체 |
| 스냅샷 | 2026-08-02 시장·현금·WARN | 2026-08-25 공용 DB 읽기 전용 재현으로 전면 교체 |
| AI 권한 | FULLY_LIVE 뒤 adaptive가 생산 권한을 얻는다는 과거 문장 | v2는 이미 M1 생산 판단, FULLY_LIVE는 자동 주문 권한임을 명시 |
| 어드바이저 | 11개 도구·일지 축약·transport 복구가 후반 이력에 흩어짐 | 핵심 운영 본문 §12에 흡수 |
| 입력 연결 | Phase 75 결과가 변경 이력에만 존재 | 원본/파생 성공·partial·회계 차단을 §0·§17에 흡수 |
| 새 창 | DB 자동 탐색 실패와 원격/Drive 드리프트 해석이 분산 | §0.4 재개 카드와 정확한 DB 환경변수 추가 |
| 근거 문서 | Phase 62·65·72·73 링크 누락 | 핵심 문서 목록과 역사 색인에 복구 |

## 3. 현재 정본과 운영 재현

### 3.1 정책·전략

- 생산 판단: `adaptive_growth_v2`
- 단계: `M1_POLICY_TRANSITION_LIVE`
- 실행: `MANUAL_GATED`
- 자동 주문: OFF
- 보관 정책: `legacy_v5 / ARCHIVED_REFERENCE`
- Green 구조: 영구 코어 50%, QLD 29%, QQQM+위성 11%, CASH_EQUIV 10%
- 위성: 개별 2%, 동일 집중그룹 4%, 별도 총량 상한 없음
- 채권 방어 overlay: `RESEARCH_SHADOW`, 실제 밴드·M1 미변경

방법론 정규화 SHA와 `config.py`·`THRESHOLDS.md`는
`8B5190C6F7051C1DEB3C0C149BEC6A8AF7A7F24AC3216D2170E3753DAC146082`로
일치한다.

### 3.2 공용 DB·수집·포트폴리오

`CHRONOS_DB_PATH=G:\내 드라이브\chronos-fleet-db\chronos.db`를 명시한 읽기 전용
health 결과:

- quick_check ok, migration 6/6, 지정 기록자 일치, lease 없음
- 최근 수집 2026-08-25 11:52:54 `ok`, missing 0, fallback 0
- health OK 113 / WARN 4 / FAIL 0
- 총자산 $62,326.08, 시장 Green, Q1 Reflation, VIX 15.85, 활성 전술 없음
- RSSY·CTA Hard Cap 초과, QQQM+위성 Hard Floor 미달, 현금 Soft Min 미달
- RSSB·KMLM Soft Max 초과, EDV·GDE·AVUV·QLD 정상 밴드
- 현금 원장 $1,919.75. 마지막 대사 뒤 매매 현금 사건으로 주문용 결제현금은 한 번
  재확인 필요하지만 회계·방향 판단은 사용 가능

이 값은 감사 스냅샷이지 주문 수량이 아니다. 문서에 복사된 수치는 다음 거래·수집 뒤
낡으므로 최신 DecisionPacket과 canonical plan을 다시 만든다.

### 3.3 크로노스 어드바이저

실제 stdio live 점검 결과:

- 서버 `chronos-readonly` v1.11.0
- 읽기 전용 도구 11개
- packet identity와 동결 decision session 결속 정상
- 생산 정책 `adaptive_growth_v2`, 단계 `M1_POLICY_TRANSITION_LIVE`
- execution state READY
- balanced 일지는 예산에 따라 최신 주·월·분기 각 1개가 TRUNCATED였으나 계산
  권위와 세션은 보존

앱 AI 상담은 로컬 판정을 기본 완결하고 Codex 심층 해설만 선택 호출한다. 전용
`D:\chronos-advisor`는 접두어 없는 투자 질문을 Chronos로 처리하고 `일반 질문:` 또는
`크로노스 제외:`를 opt-out으로 쓴다. 둘 다 모델 자체 주문 산술과 유료 API silent
fallback을 허용하지 않는다.

## 4. 새 창 인계 경계

새 창은 `CLAUDE.md` → 인수인계서 → `docs/TODO_NEXT.md`를 읽고 다음을 확인한다.

1. `handover_sync.py --check`
2. Git branch·status·local/origin SHA
3. 정확한 `CHRONOS_DB_PATH`를 사용한 `health_check.py`
4. 전략 작업이면 v2 상세 방법론과 자동 임계표
5. 어드바이저 작업이면 `check_chronos_mcp.py --live`

감사 시작 시 로컬 master는 실제 GitHub와 Drive 미러보다 앞섰다. 이 작업은 원격 push
승인을 포함하지 않으므로 로컬 커밋 뒤에도 자동으로 3자 일체화됐다고 보고하지 않는다.
사용자가 push를 승인한 별도 작업에서만 local master fast-forward → GitHub push →
Drive apply → sync check 순서를 완료한다.

## 5. 문서 완전성 회귀 계약

`tests/test_handover_continuity.py`는 앞으로 다음을 막는다.

- 12개 활성 화면 이름 누락
- 현재 정책·단계·자동 주문 OFF·보관 정책 누락
- migration 6/6, Phase 75 연결 차단, MCP 11개 도구 누락
- Phase 62~76 핵심 근거 링크 누락
- 2026-08-02 스냅샷과 Phase 67 검증선의 현재값 복귀
- FULLY_LIVE와 생산 판단 권한의 재혼동

## 6. 최종 검증

- Python compile: **283개 통과**
- `pytest -m "not live_api"`: **1,202 passed / 17 deselected**
- `git diff --check`: **통과**
- 공용 DB health: OK 113 / WARN 4 / FAIL 0
- MCP stdio live: ok, 도구 11개

이번 Phase는 문서·검사·인계 경계만 바꾼다. 투자 비중, 밴드, 전술, DB schema,
DecisionPacket 계산식, 실제 주문과 자동 주문 권한은 바꾸지 않는다.
