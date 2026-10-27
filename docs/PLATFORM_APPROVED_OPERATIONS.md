# 승인된 금융 기록·정기 알림 운영 적용 — 2026-10-27

사용자는 남은 운영 적용을 승인했고, 코드·인계 문서의 Google Drive 승인은 GitHub push와
Drive 반영/검사까지 한 세트라고 명확히 정했다. 같은 작업의 GitHub 승인을 다시 요청하지 않는다.
해당 표현의 범위를 AGENTS.md에 기록했다. 별도 새 작업의 무제한 push나 개인 자료 공개 승인은 아니다.

## 실제 적용 결과

- 20213ae의 GitHub push → Drive apply → check를 완료했다. 이전 승인 대기는 종결이다.
- 기존 전용 Telegram 설정은 token/수신자를 유지하고 enabled만 true로 바꿨다.
  ChronosFleet_Notifications는 LOCAL SERVICE/ServiceAccount/Limited, startup+1분, IgnoreNew다.
- 승인된 한정 백업 장애 검증에서 BACKUP을 잠시 중지했고 기존 실행은 자연 종료시켰다.
  먼저 SYSTEM의 고정 1회 자동 복구 작업을 등록해 agent 중단에 대비했다.
- 실제 cloud snapshot이 300초를 넘자 운영 DB의 query_only transaction에서 실제 BackupGate.require_ready가
  BACKUP_NOT_READY/503을 반환했다. total_changes=0이며 금융 POST를 하지 않았다.
  백업 재개/새 ACK 후 같은 실제 gate가 READY로 복구됐고 장애/복구 알림 2건을 provider가 수락했다.
- 실제 server config를 schema 2/writes_enabled=true로 변경하고 기존 SERVER 작업만 짧게 재시작했다.
  별도의 1회 읽기 전용 설정 복구 작업을 먼저 준비했다. DB 복원/이관이나 금융 사실 rollback은 없다.
- 새 LOCAL SERVICE 서버의 runtime/config/code 식별, HTTPS/briefing 200, v14/입력 기능·최근 ACK READY를 확인했다.
  활성화 직후 신규 기록 5테이블은 0행이었다. 자동 주문은 OFF다.
- 사용자가 삼성폰의 기록 화면 정상을 확인했고 지금 저장할 실제 사실은 없다고 답했다.
  가짜 거래·현금이나 시험용 운영 판단은 저장하지 않았다. 실제 폰 저장 완료 인증과 구분한다.
- 두 한정 복구 작업은 정상 확인 뒤 Disabled로 남겼다. 검사 정의/원 설정/실패 및 운영 근거를 삭제하지 않는다.

현재 실행 작업은 SERVER/BACKUP/COLLECTOR/MONITOR/Notifications 5개이며 모두 LOCAL SERVICE다.
구 Collect/ServerPilot은 Disabled를 유지한다. 재부팅 자동 기동과 첫 새 SSD 수집은 앞서 실제 확인한 완료 항목이다.

## 실사용과 운영 경계

PC와 삼성폰의 새 브리핑/입력은 같은 개인 HTTPS `/app/`을 사용한다. 폰의 Tailscale은 Connected가 필요하다.
기존 Streamlit은 전체 원장·세금·읽기/다운로드 보조 화면이며 API_ONLY에 따라 기존 직접 금융 쓰기는 계속 차단된다.
기록 기능 ON은 자동 주문·새 세대 발행·shadow 생산 연결이나 전략 수치/UNSET 변경을 의미하지 않는다.

새 기록은 현재 원장/대상 확인값, 같은 Origin/본인 identity, 명시 사용자 확인과 최근 300초 cloud ACK를 요구한다.
백업 지연에는 새 저장만 차단하고 원래 저장 확인서/동일 요청 확인은 유지한다. 실제 입력이 생기면
성공 확인서와 계산 갱신 결과를 구분하고, 불명 요청은 같은 ID로 확인한다. 임의 재입력하지 않는다.

이번 장애 검증은 백업 작업의 중단·gate 차단/회복과 실제 provider 전송의 확인이다.
전체 PC/OS·회선 장애에서 손실 5분/복구 1시간을 인증하거나 미래 SLA를 보증하지 않는다.
provider ACCEPTED는 실제 휴대폰 팝업·읽음 인증이 아니다. 기존 1회 폰 수신 확인은 과거 완료 기록으로 유지한다.

## 복구 자료 보존

활성화된 host/server/알림 설정, 현재 5개 작업 정의와 observer/delivery 상태·이력을 새 복구 묶음에 포함한다.
observer→delivery의 기존 lock 순서로 짧은 상태 snapshot을 만들고 원래 경로로의 복구 map을 보존한다.
계속 갱신되는 OAuth 파일도 보호된 snapshot으로 복사해 review/pack 중 token refresh와 충돌하지 않게 한다.
Drive 연구 자료는 별도 새 NTFS archive로 bytes/hash를 대조하며 live 연구 root와 이전 archive는 유지한다.
DriveFS의 st_nlink=0은 기존 research_manifest staging 계약으로 읽고, 새 로컬 사본에는 엄격한 recovery inventory를 적용한다.
hardlink guard를 낮추거나 live source를 복구 archive로 대체하지 않는다.

새 암호문+최소 envelope만 전용 Drive로 보존하고 새 다운로드/USB 키 복호화/전체 inventory를 대조한다.
원래 kit/ZIP/capsule·해시·키와 이전 암호문은 유지한다. 실제 업로드/복원 결과·새 SHA는 개인 운영 receipt가 정본이다.
현재/과거 복구 파일의 운영 설정 상태가 다르므로 오래된 kit를 최신 활성화 상태라고 부르지 않는다.
복원은 NEW 출력만 사용하며 운영 DB·설정을 자동 설치하지 않는다. 다른 물리 PC의 host/경로/단독 writer 승격은 별도다.

## 사용자가 다음 PC 접속 때 할 일

1. 외부 전원 차단 감시용 Healthchecks 계정 연결. 사용자는 기존 계정이 없고 다음 PC 접속 때 연결한다고 정했다.
   이번에는 자동 브라우저 연결을 사용할 수 없어 가입/지속 권한/새 약관 동의를 진행하지 않았다.
2. 실제 Windows 로그아웃 검증. 사용자 선택으로 다음 PC 접속 때 한다.
   현재 Codex/도구도 대화형 세션 1이어서 로그아웃하면 이 실행 연결이 끝난다. 재부팅을 반복할 필요는 없다.
3. Advisor 클라이언트 재연결/필요할 때 실제 사용 확인, 복구 USB의 안전 제거·물리 분리 보관.
4. 처음 실제 기록할 사실이 생길 때 삼성폰 저장/확인서 확인. 시험 거래·현금으로 운영 원장을 오염시키지 않는다.

실제 새 물리 서버/전체 RPO·RTO 인증, 원천 증거/신선도·장기 일별/OOS·계좌 전체 QQQ 성과,
사용처·복구 필요를 확인한 구 코드 정리는 별도다. 완료된 상담/봇 연결/첫 수집·같은 소스 시험을 반복하지 않는다.
새 코드/문서의 종결은 별도 worktree 검증 → main ff-only → 승인된 GitHub/Drive 동기화 순서다.
