# 격리 복사본의 실제 기록·단절 리허설

2026-10-27. 운영 SSD/v14 전환, 실제 재부팅 후 자동 기동과 첫 자연 예약 수집을 확인했다.
새 도구는 운영 금융 기록을 켜기 전에 현재 자료의 **새 사본**과 실제 API/화면을 함께 검증한다.
운영 설정·DB·예약·서버·실제 금융 저장·알림·주문을 변경하지 않는다.

## 실행 경계

- `rehearse_platform_records.py` 기본은 검증된 기존 backup manifest와 새 목적지의 읽기 plan이다.
  `--apply`에서만 새 보호 폴더에 코드/정적 화면과 DB를 복원한다. 기존 폴더·파일을 덮어쓰지 않는다.
- 목적지는 checkout, 원 운영 DB 디렉터리, backup 디렉터리 밖이어야 한다. 경로 링크/정션을 거절한다.
  Windows 부모는 상속이 차단된 Admins/System/LocalService 전용 ACL을 먼저 확인한다.
- 코드 사본은 Git 추적 파일의 허용 형식만 복사한다. 개인 설정·DB·secrets와 전용 Drive/봇 인증은 복사하지 않는다.
  운영 profile을 개발 시험에 복사하지 않고, 사본 DB에만 결속한 **명시 fixture profile**을 만든다.
- 이 profile의 PRODUCTION/PRIMARY/API_ONLY 값은 기존 guard를 그대로 시험하기 위한 격리 fixture다.
  marker의 `fixture_profile_only=true`, `production_activation=false`로 운영 설치와 구분한다.
  `server_runtime`의 실제 운영 writer 기동 인증을 대신하지 않는다.
- worker는 새 사본 checkout/marker/코드 hash/DB 경로가 모두 일치할 때만 시작한다. 본체에서 worker 인수를 주면 거절한다.
- SQLite 연결/ATTACH는 사본 폴더 밖을 차단하고, 비-loopback 연결·운영 포트·자식 프로그램을 차단한다.
  시작 전에 실제 차단 여부를 검사한다. 신뢰된 코드의 실수 방지이며 악성 native 코드의 OS sandbox는 아니다.
- 임의의 빈 loopback 포트만 사용한다. 고정 8765/8501 포트·운영 Tailscale 주소를 사용하지 않는다.
  fixture proxy가 local Origin을 확인한 뒤 고정 시험 owner/HTTPS Origin을 전달한다. 실제 API의 본인/확인 검사는 유지된다.
- cloud provider ID/MD5 응답은 로컬 fixture다. **새 실제 클라우드 업로드·RPO 인증이 아니다.**
  `BackupGate`의 경로/host/schema/manifest 결속과 capture 300초 검사를 실제 코드로 수행한다.
- 만료 근거와 파생 1회 실패는 이 사본에서만 주입한다. OS 시간·운영 backup·전역 함수/환경을 변경하지 않는다.
- worker는 명시 stop과 최대 30분 수명으로 종료한다. 사본·실패·검증 근거는 삭제하지 않는다.

## 재사용 순서

작업 브랜치에서 새 도구를 포함한 검토 소스를 stage하고, 개인 보호 저장소를 지정한다.
백업은 실제 DB/전체 typed inventory/해시 검증을 통과해야 한다. 원 운영 DB를 시험용으로 직접 열지 않는다.

```powershell
& D:\chronos-fleet\venv\Scripts\python.exe -B -X utf8 rehearse_platform_records.py --backup-manifest <기존manifest절대경로> --destination <새보호폴더절대경로>
```

검토한 같은 인수에 `--apply`를 추가해 새 사본을 만든다. 사본의 도구를 `--serve-fixture <사본의rehearsal.json>`으로
실행한다. background 실행은 숨김 창을 사용하고 stdout/stderr도 해당 보호 폴더에 보관한다.
ready.json의 포트/nonce는 로컬 제어용이며 채팅·Git·환경변수로 노출할 필요가 없다.

별도 설치된 Playwright/Edge에서 `node web/tests/record-rehearsal.cjs <사본폴더절대경로>`를 명시 실행한다.
자동 패키지 설치·실제 폰 제어·운영 접속을 하지 않는다. 사본 proof의 nonce/contract가 일치하지 않으면 POST 전에 거절한다.
완료하면 nonce 헤더로 해당 사본의 `/__rehearsal/stop`에만 명시 요청하고 stopped.json/포트 종료를 확인한다.

## 검증하는 흐름

1. touch/mobile 390px 화면에서 실제 거래를 사본에 commit한 뒤 HTTP 응답만 버린다.
2. 새로고침/저장 확인 GET으로 같은 receipt를 회수하고 자동 POST·중복 거래가 없음을 확인한다.
3. offline/reconnect 후 같은 미확인 요청을 유지하며 임의 재저장하지 않는다.
4. 원 사실/receipt를 유지한 채 실패한 파생을 명시 재개하고 실제 엔진의 갱신 결과를 읽는다.
5. 사본 backup capture를 오래된 근거로 만들어 새 현금 저장 차단·행 수 보존을 확인한다.
   같은 원 요청 재조회/동일 replay는 성공하고, ID를 재사용한 다른 내용은 충돌해야 한다.
6. 새 fixture 근거 뒤 명시 현금 0 저장과 판단 기록, 오래된 화면 token 거절을 확인한다.
7. 마지막 무결성·거래/receipt/이력 증분과 격리 차단 결과를 보관한다. 화면의 저장 성공 응답을 모의하지 않는다.

browser-result.json은 성공/단계/행 수/오류/파생 결과만 보관하며 계좌 값·원문·인증값을 출력하지 않는다.
이번 실제 자료 사본의 파생 재개는 complete였다. 사본 자료/기간에 따라 partial일 수 있으며 이를 성공으로 바꾸지 않는다.
처음 작성한 browser harness는 성공 표시의 CSS 선택자 오류로 마지막 대기에서 실패했다. 저장/API 오류가 아님을
행 수/receipt로 확인하고 선택자만 수정했다. 실패 사본·로그를 보존하며 전체 Python 시험을 이 문제 때문에 반복하지 않았다.

## 현재 운영에서 별도로 확인한 사항

- 로컬 master·실제 GitHub·Drive의 8309873 일치를 시작 검사로 확인했다.
- 14:31 실제 재부팅 뒤 새 LOCAL SERVICE 서버·백업·감시가 자동 기동했고 현재 정상이다.
  부팅 초기 감시의 일시 API_UNAVAILABLE은 다음 관측에 회복했다. 로그인 없이 유지/로그아웃의 전체 인증은 아니다.
- 첫 새 수집은 15:00:03~15:02:44, exit 0/lease 반납/SSD DB 결속이다.
  선택 bubble_lineage의 기존 관측일/상위 원천 미확인은 이전 전과 같아 degraded로 유지한다.
- 최신 정기 ACK와 snapshot 검증/해당 수집 포함을 확인했다. 구 G: DB bytes와 retirement는 보존됐다.
- 실제 삼성폰 기록·회선 장애/5분·1시간 전체 복구·정기 Telegram/외부 PC 꺼짐 감시,
  새 물리 PC 인증과 실제 금융 기록 활성화는 남는다. 이번 사본 시험으로 이를 완료 처리하지 않는다.
- 새 연구는 Drive live root를 계속 쓰고, Advisor는 강제 RO다. USB 비밀키의 물리 분리 보관은 별도 사용자 행동이다.

새 도구의 source 검증은 `validate_development.py`의 focused 및 최종 전체 compile/비-live pytest receipt를 따른다.
실제 개인 사본·브라우저/운영 확인 증거는 Git 밖 보호 폴더에 보존하며 GitHub/공개 문서에 복사하지 않는다.
