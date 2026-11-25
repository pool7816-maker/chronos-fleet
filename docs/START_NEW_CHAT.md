# 새 개발 채팅 시작문 — 2026-11-26

아래 구분선부터 새 대화에 붙여 넣는다.

---

크로노스 개발을 이어갈게. 새 작업 폴더는 `D:\chronos-system\chronos-fleet`, 별도 읽기 상담은 `D:\chronos-system\chronos-advisor`야. 지금은 파악 단계니까 읽기 전용으로 시작해줘.

`AGENTS.md` → `CLAUDE.md` → `chronos_handover_v2026.08.02.md` → `docs/TODO_NEXT.md` → `docs/PLATFORM_HANDOVER_20261028.md` → `docs/START_NEW_CHAT.md` 순서로 읽어. 저장 위치와 이전 결과는 `docs/CHRONOS_STORAGE_LAYOUT.md`도 확인해. 날짜가 지난 문서의 경로·수치·보류 여부는 당시 기록으로 봐.

실제 작업 경로·브랜치·HEAD·수정 파일을 확인한 뒤 본체에서 `venv\Scripts\python.exe -B -X utf8 handover_sync.py --check`를 실행해. 마지막 확인 때 GitHub는 `a43514f`까지였고, 운영 경로 이전과 새 인계는 로컬에 있어. Drive 미러를 정본으로 역복사하지 마. 이번 메시지는 GitHub push나 Drive 미러 갱신 승인이 아니야.

운영 DB는 `D:\chronos-system\chronos-data\db\chronos.db`야. 이전 때 v18을 확인했고 실제 경로는 `chronos.local.json`과 대조해. DB를 열 땐 `mode=ro`와 `PRAGMA query_only=ON`을 써. `G:\내 드라이브\Chronos-Cloud\과거 보관\chronos-fleet-db\chronos.db`는 보존 원본이야. 신규 worktree는 `D:\chronos-system\chronos-fleet-worktrees`, 연구 자료는 `G:\내 드라이브\Chronos-Cloud\크로노스 시장자료`를 써. 별도 사용자 `시장 상황 분석`과 `D:\chronos-cal` 및 캘린더 출력은 제외해.

운영 폴더 이전, 예약 9개 재연결, 서버 응답, Advisor 읽기 전용 설정, 새 DB 경로의 Drive 백업과 후속 자동 백업은 확인했어. 완료한 복원·USB 분리·재부팅·폰 알림과 같은 시험을 반복하지 마. 통과한 전수 검증은 확인서를 사용해. 이전 C 사본 정리는 `D:\chronos-system\chronos-backup-info\이전 후 남은 경로.txt`를 참고하고, 실제 존재와 이후 편집 여부만 확인해.

우선 이전 후 첫 증권사 정기 예약의 수집·종료일 발행·자동 기장 결과를 읽어. 증권사 수집은 매일 10:20 KST와 부팅·절전 복귀 3분 뒤야. 작업 시점에 새 실행이 없으면 마지막 발행과 다음 예약을 알려줘. 11월 25일 10:20 실행은 일부 완료이며 종료 이력은 11월 24일까지야. 11월 24일 결제분 메리츠 USD 매수 1건의 실제 자동 기장과 토스 조회 실패·원문 8일 누락의 회복 여부를 먼저 확인해. 메리츠 11월 20일 결제 3건은 이미 자동 기장됐어. API가 실제 결제와 USD 차감을 증명하면 사용하고, 체결이나 예상 잔고만으로 추정하지 마. 불명 알림은 현재 상태를 읽고 자동 재전송하지 마. 후속은 `docs/TODO_NEXT.md` 맨 위를 봐.

데일리 리뷰와 종료한 AAII 주간 예약은 제외해. 비밀키·토큰·계좌 원문·개인 증거는 보호된 로컬에 둬. 자동 주문 OFF, UNSET, 새 generation·shadow·생산 전환 경계를 유지해. 이번에는 코드·DB·설정 변경, 수집·백필, 외부 전송, 삭제, 배포, 주문, 전원·예약·알림 변경의 실행 승인이 없어.

읽은 뒤 현재 동기화, 완료·보류·미검증 범위, 우선 진행할 한 묶음을 간단히 보고해줘. 실제 실행은 그다음에 지시할게.
