# 새 개발 채팅 시작문 — 2026-11-18

구분선 아래를 기존 크로노스 본체 프로젝트의 새 개발 채팅에 붙여 넣는다.

---

기존 크로노스 개발을 이어가는 새 채팅이야. 본체는 `D:\chronos-system\chronos-fleet`, 별도 읽기
상담 프로젝트는 `D:\chronos-system\chronos-advisor`야. 지금은 파악 단계니까 읽기 전용으로 시작해줘.

아래 파일을 순서대로 읽어.

1. AGENTS.md
2. CLAUDE.md
3. chronos_handover_v2026.08.02.md
4. docs/TODO_NEXT.md
5. docs/PLATFORM_HANDOVER_20261028.md
6. docs/START_NEW_CHAT.md

11월 18일 환전 연결은 `docs/BROKER_FX_CASH_20261118.md`와
`D:\chronos-system\chronos-data\record-rehearsals\20261115-cash-events-b719c46d\result.json`을 먼저 확인해.
선택 v18·환전 최초일 11월 15일·실제 서버/등록/첫 실행/백업/원격 반영은 결과 항목별로 구분해.
과거 환전은 재생 검증일 뿐 재기장하지 않았고 통화별 정산을 기존 USD 잔액/외부 입금으로 합산하지 마.
메리츠 근거 탐색 64회 보강은 실제 4건 검증/보류 0이었어. 과거 448행과 확인서를 보존해.
메리츠 배당·이자/RP·내외부 이체·기업행사·전체 성과/원화 세금은 남아 있어.

인수인계서와 TODO의 맨 위가 최신 범위이고, 10월 28일 문서와 아래 날짜별 항목은 당시 기록이야.
작업 위치는 `docs/CHRONOS_STORAGE_LAYOUT.md`와 실제 설치 설정을 대조해.
크로노스 작업 루트는 `D:\chronos-system`과 `내 드라이브\Chronos-Cloud`야.
11월 15일 재개는 `docs/RESTART_CATCHUP_20261115.md`와 보호 실행 결과를 먼저 확인해.
과거 불명 알림은 사용자 승인으로 재전송 없이 확인 처리했고, 절전 복귀 3분 수집도 승인했어.
시장자료 날짜 공백과 증권사 이력의 이어받기를 보강했으며 실제 운영 적용은 확인서 항목별로 구분해.
데일리 리뷰는 확인에서 제외하고 이전 복원·USB·재부팅·폰 시험을 반복하지 마.
11월 12일 후속은 `docs/FINANCIAL_COMPLETION_20261112.md`와 그 항목별 보호 실행 결과를 먼저 확인해.
증권사 별도 Drive·11:10 예약·진단 알림을 연결했고 토스 매매 선택 v17과 메리츠 USD 비용 소비를 확장해.
실제 v17·등록·서버 적용은 결과에서 확인하고, 새 적격 실거래가 없는 양성 기장 미검증을 보존해.
실제 CWD·branch·HEAD·수정 파일을 보고, 본체에서
`venv\Scripts\python.exe -B -X utf8 handover_sync.py --check`로 로컬 master·실제 GitHub·Drive 인수인계서
일치를 재확인해. Drive는 배포 미러야. 문서를 역복사하거나 운영 설정을 worktree에 복사하지 마.

운영 DB는 `D:\chronos-system\chronos-data\db\chronos.db`야. 메리츠 선택 v16의 실제 결제 4건·연결 8행과
기존 440행을 보존한 448행, 재시도·파생 완료를 확인했어. 이어진 선택 v15·토스 미래 배당 등록과
전체 동기화의 최신 적용 여부는 `docs/BROKER_FULL_SYNC_20261111.md`의 실행 결과 및 실제 schema로 확인해.
`chronos.local.json`의 경로와 대조하고
필요한 DB 읽기는 기존 파일을 `mode=ro` 및 `query_only`로 열어. 보존 원본
`G:\내 드라이브\Chronos-Cloud\과거 보관\chronos-fleet-db\chronos.db`는 재연결하거나 역복사하지 마.
새 연구 자료는 `G:\내 드라이브\Chronos-Cloud\크로노스 시장자료`에 저장해.

11월 11일 확인한 운영 코드 `722c67a`부터 현재 보유·현금·평가액·전략의 조회 비중과 거래 기본 목록은
메리츠·토스 API 수집본을 사용해. Streamlit과 인증된 모바일 경로를 확인했어. 수집 작업
`ChronosFleet_BrokerEvidence_Daily`는 10:20 KST 및 부팅 3분 뒤 실행돼. 첫 연결 묶음의 21:43 KST
실수집이 성공했고, 그다음 당일 조회·토스 주문 GET·모바일 전체 페이지·실패 재시도/기장 경고를 확장해.
기존 작업의 `--include-current-day`와 실패 후 3분 간격 최대 3회 정책은 보호된 새 적용 결과를 확인해.
거래 조회와 기존 금융 원장, 통화별 조회 합계와 실제 결제 예수금은 서로 다른 증거를 써.
현재 숫자는 과거 기록에서 복사하지 말고 최근 수집·발행·모니터와 화면을 확인해.

별도 결제 명세가 없으므로 API에서 실제 결제·USD 예수금 이동이 확인되면 그 사실을 사용해.
체결·예상 잔고만으로 결제를 추정하지 마. 새 API 연결의 4건 대조·격리 사본 검증과 실제 적용은
위 최신 문서와 보호된 실행 결과로 구분해. 완료된 첫 묶음을 다시 기장하지 마.
다음 우선 작업은 전체 동기화의 보호 결과로 당일/종료일·수집/금융 기장 범위를 확인한 뒤 남은 결제 예외를 검증하는 일이야.
기존 원장·시작점 중복을 대조하고 정정·취소는 실제 근거가 있는 경우에만 진행해.
그다음 환전 양 통화·입출금·내부 이체·메리츠 배당·RP 이자·토스 매매를 이어가.
토스 미래 배당 등록은 11월 11일부터 실제 결제·순입금·보고 환율·중복 검증을 요구해. 적격 배당이 아직
없다면 실제 저장까지 인증하지 마. 11월 4일 마감 시작점 v2와 전체 성과·세금은
결제 현금·RP·비용·보유 근거가 남아 있어. USD 예수금 매수에 없던 적용 환율을 만들어 내지 마.

완료한 SSD 이전·BAC와 배당 실제 기록·서버 재부팅·폰 Healthchecks DOWN/UP·USB 복원과 물리 분리는
같은 시험을 반복하지 마. Advisor의 기존 14개 도구 노출 확인은 실제 투자자료 조회와 구분해.
순수 로그아웃은 보류했고, S3 복귀에서 SSD가 사라진 원인, 다른 물리 PC·전체 RPO/RTO, 증권사 전용 외부
백업·알림은 남았어. AAII 회원 원본 주간 예약은 종료했어. 연구·비교의 풋콜비율·VIX는 기존
수집 자료를 읽어. 나머지는 `docs/TODO_NEXT.md` 맨 위를 봐.

개인 증거는 `D:\chronos-data\record-rehearsals` 아래에서 필요한 항목만 확인해.
- `20261111-broker-current-portfolio-cd6ef4ce`의 `runtime-verified.json`, `mobile-restart/result.json`
- `20261110-broker-dividend-import-02b47b80`의 `installed-readonly.json`과 환전·결제 대조 결과
- `20261110-attended-operations-a0fd9b22` 및 10월 28일 운영 증거는 해당 범위를 확인할 때 사용
- `20261111-api-settlement-live-3fc9f878/result.json` — 메리츠 첫 실제 묶음 완료
- `20261111-complete-sync-17a4c9e3/result.json` — 전체 동기화 확장·토스 미래 등록·재시도·원격 상태
- `20261112-financial-completion-24c53c3a/result.json` — 비용·토스 매매·외부 백업·알림 후속의 항목별 실제 결과

비밀키·토큰·계좌 원문·인증 원문은 출력하거나 Git/일반 Drive에 복사하지 마.
이전 ZIP·capsule·복구본·실패 증거와 hash는 보존해. 읽지 못한 항목은 미확인으로 알려줘.
전략을 평가·변경할 때는 방법론 정본과 `config.py`, `docs/THRESHOLDS.md`, `docs/METHODOLOGY_DIGEST.md`를
먼저 대조해. 자동 주문 OFF, UNSET, 새 generation·자동 shadow·생산 전환 경계를 지켜.

첫 메시지는 코드·DB·설정 변경, 수집·백필, 투자자료 외부 전송, 유료 API, 주문, 삭제, 배포, 전원·예약·
알림 변경의 실행 승인이 아니야. ‘Google Drive 승인’은 지정 작업의 GitHub push → Drive 반영·검사 승인이고
다른 작업에 이어지지 않아. 이미 통과한 전수 검사를 되풀이하기보다 이번에 바뀐 경로와 실제 결과를 확인해.

읽기 후 실제 동기화 상태, 완료·보류·미검증 범위, 다음 한 묶음의 구체 계획을 간결하게 보고해줘.
그다음 실행은 내가 지시할게.
