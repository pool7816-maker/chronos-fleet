# 새 개발 채팅 시작문 — 2026-11-26

아래 구분선부터 새 대화에 붙여 넣는다.

---

크로노스 개발을 이어갈게. 새 작업 폴더는 `D:\chronos-system\chronos-fleet`, 별도 읽기 상담은 `D:\chronos-system\chronos-advisor`야. 지금은 파악 단계니까 읽기 전용으로 시작해줘.

`AGENTS.md` → `CLAUDE.md` → `chronos_handover_v2026.08.02.md` → `docs/TODO_NEXT.md` → `docs/PLATFORM_HANDOVER_20261028.md` → `docs/START_NEW_CHAT.md` 순서로 읽어. 저장 위치와 이전 결과는 `docs/CHRONOS_STORAGE_LAYOUT.md`도 확인해. 날짜가 지난 문서의 경로·수치·보류 여부는 당시 기록으로 봐.

실제 작업 경로·브랜치·HEAD·수정 파일을 확인한 뒤 본체에서 `venv\Scripts\python.exe -B -X utf8 handover_sync.py --check`를 실행해. 최신 GitHub·Drive 상태는 검사 결과로 확인해. Drive 미러를 정본으로 역복사하지 마. 새 채팅 시작문은 GitHub push나 Drive 미러 갱신 승인이 아니야.

운영 DB는 `D:\chronos-system\chronos-data\db\chronos.db`야. 이전 때 v18을 확인했고 실제 경로는 `chronos.local.json`과 대조해. DB를 열 땐 `mode=ro`와 `PRAGMA query_only=ON`을 써. `G:\내 드라이브\Chronos-Cloud\과거 보관\chronos-fleet-db\chronos.db`는 보존 원본이야. 신규 worktree는 `D:\chronos-system\chronos-fleet-worktrees`, 연구 자료는 `G:\내 드라이브\Chronos-Cloud\크로노스 시장자료`를 써. 별도 사용자 `시장 상황 분석`과 `D:\chronos-cal` 및 캘린더 출력은 제외해.

운영 폴더 이전, 예약 9개 재연결, 서버 응답, Advisor 읽기 전용 설정, 새 DB 경로의 Drive 백업과 후속 자동 백업은 확인했어. 완료한 복원·USB 분리·재부팅·폰 알림과 같은 시험을 반복하지 마. 통과한 전수 검증은 확인서를 사용해. 이전 C 사본 정리는 `D:\chronos-system\chronos-backup-info\이전 후 남은 경로.txt`를 참고하고, 실제 존재와 이후 편집 여부만 확인해.

11월 26일 일반 전송 불명 15건은 재전송 없이 확인 처리했고 12:35:53 KST 정기 Healthchecks 신호 수락을 확인했어. 새 텔레그램 알림의 콘텐츠 보호는 해제했고 테스트 전송은 수락됐어. 증권사 전송 불명 9건은 보류야.

다음 증권사 확인은 토스 첫 환전 조회 실패와 원문 누락 9일, 증권사 전용 백업의 로컬 패키지 구성 실패를 우선 봐. 26일 절전 복귀와 일일 예약의 종료일 발행은 11월 25일까지야. 11월 24일 결제 메리츠 1건은 절전 복귀 실행에서 처음 자동 기장됐고 해당 건의 정책 파생은 부분 상태야. 이미 기장한 매수 건은 다시 기장하지 마. 증권사 예약은 매일 10:20 KST와 부팅·절전 복귀 3분 뒤야. 후속은 `docs/TODO_NEXT.md` 맨 위를 봐.

데일리 리뷰와 종료한 AAII 주간 예약은 제외해. 비밀키·토큰·계좌 원문·개인 증거는 보호된 로컬에 둬. 자동 주문 OFF, UNSET, 새 generation·shadow·생산 전환 경계를 유지해. 이번에는 코드·DB·설정 변경, 수집·백필, 외부 전송, 삭제, 배포, 주문, 전원·예약·알림 변경의 실행 승인이 없어.

읽은 뒤 현재 동기화, 완료·보류·미검증 범위, 우선 진행할 한 묶음을 간단히 보고해줘. 실제 실행은 그다음에 지시할게.
