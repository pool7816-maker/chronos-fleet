# 크로노스 플랫폼 — 기반 정비와 구현 순서

2026-10-13 · `codex/platform-foundation` · 첫 구현 묶음

## 사용자 결정

현재 Windows PC에서 공통 서버를 안정화한 뒤 별도 서버로 이전한다. PC와 모바일은 하나의 반응형
웹 앱을 사용하며 첫 모바일 검증 대상은 **삼성 Android**다. 브리핑·자산/성과·거래/현금/판단 기록·
운영 확인을 제공하고 AI 연구 질문은 별도 Codex 어드바이저에서 한다.
복구 목표는 **최근 기록 손실 5분 이내·복구 1시간 이내**다. 실제 백업/복구 시험 전에는 보장하지 않는다.

플랫폼 판올림과 전략 버전은 구분한다. 현재 전략명은 크로노스 적응형 성장 전략,
`adaptive_growth_v2` / `satellite_bucket_v2.1` / `M1_POLICY_TRANSITION_LIVE` /
`adaptive_transition_live`다. 자동 주문 OFF, 신선도/acceptance UNSET은 유지한다.

## 첫 묶음의 변경

### 운영 DB 권한

기존 `chronos.local.json` schema 1을 유지하고 schema 2의 `database_role`을 추가한다.
PRODUCTION은 명시 설치된 운영 정본, DEVELOPMENT는 격리 개발 DB다.
PRIMARY/READ_ONLY와 기록자 호스트 이름은 기존처럼 각각 검증한다.
schema 2는 폴더 이름과 무관하게 운영 정본을 지정하며 기존 내부 `mode=shared` 코드는 호환을 위해 유지한다.
DEVELOPMENT는 여전히 `CHRONOS_ALLOW_LOCAL_DB=1`이 필요하다. 설정 없는 기존 설치는 종전 계약을 따른다.

SQLite 연결은 기존 파일만 여는 URI `mode=rw` 또는 `mode=ro`를 쓴다. 확인 뒤 파일이 사라져도
빈 DB를 만들지 않는다. 보조/강제 읽기는 mode=ro와 query_only를 함께 적용한다.
설치기는 schema 2를 schema 1로 낮추거나 READ_ONLY를 PRIMARY로 자동 승격하지 않는다.
이번에는 실제 설정 생성·DB 이동·PRIMARY 변경·설치기/예약 실행을 하지 않는다. DB v11/이관 1~11도 보존한다.

### 반복 해석 비용

두 registry의 중복 AST 해석을 `source_imports.py`로 통합한다. 재사용 대상은 동일 source bytes와
package의 해석 결과뿐이다. 경로·전체 소스 읽기/hash·capsule 파일 목록·환경/패키지·descriptor·schema·
run/lease·입력/head 검사는 계속 수행한다. mtime/크기만으로 신뢰하지 않고 새 의존 파일도 다시 감지한다.

| 격리 fixture, 이 PC에서 각 3회 | 변경 전 | 변경 후 |
|---|---|---|
| descriptor 재호출 | 0.497~0.517초 | 0.133~0.143초 |
| 전체 publish 호출 | 4.395~4.544초 | 1.534~1.569초 |
| 쓰기 transaction | 2.270~2.313초 | 0.830~0.862초 |

차가운 첫 해석은 남는다. 합성 원장 표본이며 운영 대용량/장기 부하 보장은 아니다.
WRITE_SECONDS=3.0은 유지하고 기본 제한으로 쓰는 시험을 추가한다. lease 의미 시험의 명시 30초
deadline은 성능 인증과 구분한다. 과거 capsule/pin/ZIP 원문·hash와 생산 활성화 경계는 보존한다.

### 시험 결과 재사용

`validate_development.py`는 앱/DB를 import하지 않는 개발 도구다. 로그·receipt·compile 결과는 Git 제외
`logs/validation/<UTC-시각-ID>/`에 보관한다. worktree는 본체의 검증된 venv Python으로 실행한다.

```bat
venv\Scripts\python.exe -B -X utf8 validate_development.py --run focused tests/test_server_database_role.py
venv\Scripts\python.exe -B -X utf8 validate_development.py --run full
venv\Scripts\python.exe -B -X utf8 validate_development.py --check-receipt 로그폴더\receipt.json
```

focused는 관련 파일/node만 검사하며 최종 전체 검증을 대신하지 않는다. full은 전체 Git 관리/새 비제외
Python compile 후 비 live_api pytest를 실행한다. 개인 PYTEST_ADDOPTS의 실패-cache/선택 옵션은 자식
실행에서 제외한다. 결과는 코드/문서/시험·설치 설정·Python/OS/패키지/날짜/관련 환경·로그 hash와 결속한다.
비밀값 원문은 포함하지 않는다. source text의 CRLF/LF는 기존 runtime처럼 LF로 정규화해 Git checkout의
줄바꿈만으로 같은 시험을 반복하지 않는다. binary/비공개 설치 설정은 실제 bytes를 결속한다.
실행 도중 소스/환경 변경은 통과로 인정하지 않는다. 실패가 나오면 첫 원인에서 중단해 진단하며,
최종 통과 실행에서는 전체 선택 시험을 모두 수행한다.
check는 같은 전체 성공 증거의 일치 여부만 읽으며 새 시험을 실행하지 않는다.
이는 운영 DB·계좌·실기기·외부 접속·주문 권한을 인증하는 token이 아니다.

## 정리·보존 경계

거래/현금·FIFO·기업행사·원가 checkpoint·정책 산술은 보존하고 API가 재사용한다. 정적 import에서
빠진 파일도 CLI/설치/복구/동적 참조/시험/동결 재생을 확인하기 전에는 삭제하지 않는다.
구 화면 3개는 비활성 상태를 유지하고, 과거 v5/v1은 재현 영역으로 보존한다.

`docs/EMERGENCY_PROTOCOL.md`의 2026-07-04 행동 규칙은 현행 v2 밴드의 정본이 아니다.
전 자산 5%와 현재 CTA Hard Floor 0%를 구분한다. 과거 원문은 보존하며 현재 권한은 방법론/정책과
최신 패킷·canonical plan을 따른다. 복구 중 옛 문구로 새로운 매매 지시를 만들지 않는다.

## 다음 구현과 실제 전환

1. 공통 snapshot 조회 API: 원장·현금·보유·정책·계획 일치, 오류/빈 보유/0원 구분.
2. 기록 API: 요청 ID/원장/저장 receipt의 원자성, PC·모바일 중복·충돌·단절·partial 처리.
   필요한 새 receipt schema는 별도 설계하며 기존 v11 이관을 반복하지 않는다.
3. PC/삼성 Android 브리핑: Chrome/삼성 인터넷, 기본 최근 1년·임의/6개월/1개월/연도별 성과,
   가격일/자료 부족 표시. 가상/부분 자료를 전체 계좌 인증 성과로 쓰지 않는다.
4. 개인 VPN/HTTPS/본인 권한, 앱·수집 무인 실행, 외부 백업 지연 5분 목표와 복구 1시간 목표 리허설.
   구 writer 중지 뒤 새 서버 단독 PRIMARY 전환. 새 거래 이후 옛 DB 덮어쓰기 롤백 금지.
5. 사용자 PC의 읽기 MCP가 인증된 서버 읽기 경계를 통해 같은 정본/선택 ZIP을 읽도록 연결.
6. 확보 원천 후보의 주기·기업행사·출처/vintage·이용 범위 검증, 상태를 잇는 장기 replay/OOS.

서버/PWA·VPN·서비스·새 백업·이전·원격 MCP는 이번 기반 묶음에서 가동하지 않는다.
운영 설정/DB 이동·예약·원격 push·새 generation/자동 shadow·생산/주문 활성화는 구체 범위의 후속 검토다.
현재 앱의 모든 인터페이스 8501 대기는 발견 기록이며 방화벽/실행 설정은 이번에 변경하지 않는다.

## 인계

공개 후보 `logs/rebuild_intake/20261013T103249Z`, 개인 연구 ZIP/원문·runtime archive·가격 캐시·백업과
이 채팅의 v0.4 설계/v0.5 검토·측정 JSON은 GitHub 밖 보관 목록에 포함한다.
현재 결과는 해당 source hash의 receipt를 따른다. 커밋 전 전체 compile/비-live 시험을 통과해야 한다.
GitHub/Drive 반영 여부는 최신 sync 검사로 확인하며 원격 반영은 별도 명시 승인 범위다.
