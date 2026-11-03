# Streamlit 매매 정정·배당의 공통 기록 경로

2026-11-03. 별도 codex worktree 구현이며 운영 반영·실제 금융 저장은 아직 하지 않았다.
사용자가 localhost:8501에서 BAC 실제 3주를 0.3주로 잘못 기록한 수량을 고치지 못했고,
새 배당도 `attempt to write a readonly database`로 실패했다고 보고했다.
보고 당시 8501 프로세스/정확한 BAC 행·배당 종목/금액은 확정하지 않았다.

현재 설치는 schema 3 / PRIMARY / PRODUCTION / API_ONLY이며 Streamlit의 직접 쓰기는 잠겨 있다.
구 버튼의 직접 update_trade/save_dividend 호출이 이 경계와 충돌한다. DB 파일 속성·ACL을 풀거나
LEGACY로 전환하지 않고, 명시 클릭을 기존 본인 인증 공통 API에 연결한다.

## 연결과 화면

- API_ONLY의 거래 관리에 ‘기록 서버에서 이 거래 확인 → 변경 전후 미리보기 → 별도 확인 → 한 번 저장’을 제공한다.
  선택한 서버 원문과 대상 hash/원장 token에 결속하며, 오래된 선택을 최신 값에 몰래 덮어씌우지 않는다.
- 배당은 실수령 USD와 실제 적용 환율을 비어 있는 숫자 입력에서 받는다. 세전 배당·원천세는
  둘 다 아는 경우만 함께 입력한다. 미확인은 0으로 만들지 않는다. 별도의 실제 배당을 BAC로 추정하지 않는다.
- 기존 LEGACY 설치의 역사 경로는 유지한다. API_ONLY에서 직접 로컬 writer scope나 재계산을 실행하지 않는다.
  다른 기존 Streamlit 쓰기 버튼의 공통 경로 점검은 P1 후속이며 이번 두 기능의 복구와 구분한다.
- 날짜·종목·매수/매도 구조 변경과 취소는 기존 공통 브리핑의 원장 관리를 사용한다.
  이번 Streamlit 정정 화면은 수량·단가·원화 금액·메모와 명시 선택한 기존 연결 현금에 한정한다.

`streamlit_recording.py`는 이 checkout의 host/server 설정에서 동일 DB·PRIMARY/API_ONLY·지정 호스트를 확인한다.
명시 FORCE_READ_ONLY는 존중하며 다른 checkout의 운영 설정을 자동 복사하지 않는다.
실효 localhost listener와 WebSocket Host/Origin, CORS/XSRF 보호를 확인한 뒤 기존 개인 HTTPS로만 요청한다.
서버 health의 runtime config hash도 현재 설정과 대조한다. 설치 설정/연결은 자동 변경하지 않는다.
선택 대상과 미리보기에도 해당 설치 binding을 보관해, 확인 도중 다른 DB/본인/서버 설정으로 바뀌면 새 요청을 만들기 전 차단한다.

인증은 [Tailscale Serve의 identity headers](https://tailscale.com/docs/features/tailscale-serve)를 재사용한다.
클라이언트가 본인 identity 헤더를 만들어 localhost API에 보내지 않는다. 인증정보 입력란도 추가하지 않는다.
TLS 검증, 정확한 Origin/JSON/확인 헤더, 리다이렉트 금지·환경 proxy/netrc 무시·응답 크기/시간 제한을 적용한다.
API의 본인·Host·Origin 검사와 300초 cloud ACK gate는 그대로다. 앱 import/로드/rerun의 HTTP/쓰기/DDL은 없다.

## 수량만 정정할 때의 보존

기존 TRADE_GROUP_REVISE에 명시 부분 정정을 추가했다. 기존 전체 거래 본문은 계속 지원한다.

```
body = {"changes": {"quantity": 3.0}, "reason": "실제 체결 수량 정정"}
```

수량 외 필드·원화 총액·메모 원문·기존 현금을 그대로 보존한다. 수량 변경으로 실제 입금을 자동 생성/증액하지 않는다.
원래 단가·총액이 이미 맞는 사례에서 원화 금액을 10배로 만들지 않는다. LEGACY_TRADE는 선택한 행만 정정하며
메모·날짜가 비슷한 현금/수수료를 추측 연결하지 않는다. 같은 ID의 원장과 변경 전후 감사·receipt가 한 transaction에 저장된다.

실제 현금도 잘못 기록된 경우만 cash_changes에서 존재하는 AUTO_CASH/EXTERNAL_CASH 각각의 quantity/amount_krw를
명시한다. 자동 입금 동반 그룹의 동일 USD 제약 등 기존 그룹 검증을 그대로 통과해야 한다. 누락·모호한 그룹은 거절한다.
실제 입금 증거 없이 외부 입금 금액을 추정하지 않는다. 과거 판단 연결 snapshot·기존 receipt는 보존한다.

배당 preview는 최종 저장과 같은 순수 검증을 공유한다. 새 이관/DDL 없이 net cash만 DIVIDEND로 한 번 저장하며,
세전/원천세·외부 근거는 기존 공통 감사/확인서에서 보존한다.

## 응답 유실과 확인서

명시 저장 직전에 보호된 DB 상위 데이터 폴더의 `streamlit-recording`에 원래 요청과 binding/hash를 배타 생성·flush한다.
금융 POST보다 먼저 남기며 인증 원문이나 전체 계좌 snapshot은 보관하지 않는다. 요청/결과 파일은 덮어쓰거나 삭제하지 않는다.
앱 재시작/새 탭에도 미확인 요청이 있으면 새 요청을 막는다. 같은 요청 번호·같은 내용의 확인서 조회/명시 재전송만 허용한다.
다른 탭이 이전 요청을 완료하고 새 요청을 남긴 경우, 복구 화면에 표시한 원래 내용과 다르면 조회/재전송부터 차단한다.
잘못된 파일·다른 설치 binding·중단된 잠금은 자동 지우지 않고 확인 대기로 닫는다.

확인서는 요청 번호·원래 전체 입력·request hash를 대조한 뒤 저장 완료로 표시한다.
파생 조회 실패는 ‘원장 저장 완료·계산 반영 대기’이며 다시 금융 저장하지 않는다.
로컬 결과 파일 마무리 실패도 이미 검증된 저장 완료를 실패로 바꾸지 않는다. 미확인 원본은 계속 남긴다.
입력/대상 변경은 preview와 확인을 무효화한다. 동일 입력의 저장 성공 후에는 별도 새 실제 사건 시작을 명시해야 한다.

## 검증·실제 적용 경계

격리 schema 3 / PRODUCTION / PRIMARY / API_ONLY DB와 인증 ASGI에서 두 명령을 검증한다.
합성 BAC 0.3→3의 단일행/그룹·금액/현금/ID 보존, 감사/원자성·최종 CAS·백업 거절과 실제 Streamlit 이벤트를 검사한다.
배당 미확인/실제 0 원천세·잘못된 환율/금액·수신 유실/새 client 복구·동일 ID 재전송·partial·손상된 원본을 포함한다.
페이지 로드/rerun I/O 금지, TLS/인증 헤더 비위조·local UI/실행 서버 binding도 확인한다.
최종 전체 compile/비-live pytest와 기존 웹 client 회귀 결과는 source/environment receipt를 따른다.

실제 개인 HTTPS health는 본인 인증 200·이 설치 config hash 일치·당시 backup READY를 읽기 확인했다.
이것은 새 기능의 운영 배포/실제 금융 저장 시험이 아니다. 실제 BAC·배당 원장/예약/알림/설정·API 서비스는 변경하지 않았다.

다음은 새 코드의 승인된 운영 반영 후 정확한 BAC 대상/단가·금액/현금 변경 전후와 실제 배당 사실을 확인하고,
사용자가 확정한 실제 사건만 해당 공통 경로로 기록·대조하는 일이다. 운영 원장에 합성 거래를 넣지 않는다.
master/GitHub/Drive 반영과 서버/Streamlit 실행 적용은 별도 범위로 확인한다. 기존 원본·실패·capsule/hash는 보존한다.

나머지 순서: 다른 Streamlit 기록 경로 → 시작점 저장/성과 연결 → 원본 4지표 자동화/폼 종료 →
이미 구현한 복귀/대용량 전송의 운영 적용·전체 복구 → 원천/신선도/세대·장기 연구 → 의존성 확인 후 구 코드 정리.
완료 이관/연결/재부팅/기존 복구·QQQ 확보는 반복하지 않고, 순수 로그아웃 보류·UNSET·자동 주문 OFF를 유지한다.

개인 검증 증거는 `D:\chronos-data\record-rehearsals\20261103-streamlit-recording-repair-0e4d2f91`에 보관한다.
중단/실패 검사와 당시 소스를 보존하고 최종 source/receipt/커밋은 finalization.json·manifest.json으로 대조한다.
새 요청 보관함은 같은 PC의 앱 재시작 복구 범위다. 미래 요청 파일의 전체 손실 복구를 과거 1,922파일 capsule로 인증하지 않는다.
