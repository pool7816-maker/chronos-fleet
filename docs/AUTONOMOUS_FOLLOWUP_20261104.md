# 2026-11-04 부재 중 진행 가능한 후속 작업

사용자는 PC 앞에서 직접 확인할 일을 제외한 잔여 작업 진행을 요청했다. 시작 기준은 승인 배포된
`82db961`이다. 이번 작업은 같은 Streamlit 기록 복구와 기존 잔여 개발의 후속이다.
실제 BAC 정정 범위·배당 사실·시작 잔고를 추정하거나 시험 금융 사실을 운영 DB에 넣지 않는다.

## Streamlit의 나머지 기록 경로

API_ONLY에서 기존 로컬 DB 쓰기를 열지 않고 다음을 기존 본인 HTTPS 기록 서버에 연결한다.

| 입력 | 경로와 확인 |
|---|---|
| 새 포트폴리오 매매 | 기존 v12 TRADE, 새 읽기 전용 record-preview. 실제 수수료·환율·매수/매도·유형은 미입력/미선택으로 시작 |
| 외부 입출금·사용 가능 현금 | 기존 v13 명령과 공통 preview. 실제 입출금과 잔고 대사를 구분 |
| 기존 수동 4지표 | 기존 MANUAL_OBSERVATION_SET. 기록일·관측일·발표/확보 시각·출처와 미확인 사유를 분리 |
| 매매 정정·배당 | 기존 배포 기능 보존. 수량만 정정하면 원화·현금 leg 원값을 보존 |
| 위성·분류·보유/원가 기준점·탄약 | 기존 공통 기록 화면으로 안내. API_ONLY의 옛 직접 저장 폼은 노출하지 않음 |
| 개인 제약·판단/연결/평가·원문·결산/메모 | 기존 공통 기록 화면으로 안내. 저장 자료 조회는 유지 |
| 역사 지표/CSV·수집 실행 | API_ONLY의 직접 쓰기 버튼을 비활성화하고 PC 정비 경계 안내. 실제 수집/백필 미실행 |

저장 전 대상/상태 확인·미리보기·기본 해제 확인, 보호된 요청 파일·같은 UUID의 확인서 복구와
기존 백업 gate를 공유한다. v12와 v13의 원래 envelope/receipt를 구분한다. 앱 로드/rerun에서 HTTP·DDL·저장은 없다.
수수료 0은 사용자가 확인한 실제 0이며 설정값 추정으로 바꾸지 않는다. 외부 신규 입금 확인도 기본 해제다.
발표/확보 날짜만 입력하고 시각을 비운 경우 이를 몰래 버리지 않고 완성 또는 함께 비우도록 안내한다.
검증된 저장 확인 뒤 읽기 캐시를 폐기한다. 저장 성공과 계산 반영 대기는 분리한다.

네 수동 지표의 원본 자동화는 완료되지 않았다. 임금은 기존 FRED 경로를 유지하며 AAII 공식 403,
ISM 허용 공급 경로·BofA 원본/라이선스와 자연 발표 대조가 남는다. 같은 403/계정·보유 원본 질문을 반복하지 않는다.
VIX·CFNAI·MMF를 원본이나 같은 임계값의 지표로 치환하거나 네 폼을 삭제하지 않는다.

## W06 시작점 보관과 금액가중 수익률

`ACCOUNT_STARTPOINT_DECLARE`는 기존 v13 append-only 감사/receipt에 확인된 시작점 후보·원문 해시 참조·
검토 시각/결과 hash·버전/이전 요청 ID를 원자 보관한다. 새 테이블/이관은 없다. scope NONE이다.
1시간 안의 완전한 검토 후보만 받으며 미확인 잔고나 달라진 검토는 거절한다. 실제 잔고가 없으면 보관하지 않는다.
기존 거래·현금·보유·세금 기준점과 생산 계산을 변경하지 않는다. 최근 25개 버전을 조회하며 이전 확인서도 보존한다.
근거 파일 내용 자체는 보관하지 않으므로 파일 SHA를 원본 보존·진위 인증으로 표시하지 않는다.

별도 순수 `analyzers/declared_money_weighted_return.py`는 실제 계좌 인증과 분리해 선언 USD 장부의
ACT/365 금액가중 수익률을 계산한다. 기존 USD 재생을 다시 검증한 뒤 초기 NAV/입출금/말일 NAV를 사용한다.
같은 날 흐름은 합산하고, 부호 변화가 여러 번이면 해의 유일성을 인증하지 못해 수익률을 반환하지 않는다.
로그 할인율의 구간 탐색으로 임의 시작 추정치·무한값/가짜 0%를 피한다. 원래 재생 v1/hash는 변경하지 않는다.
기존 CLI의 `--money-weighted`에서 새 private 보고서를 만들며 `--compare-qqq`와 동시에 선택하지 않는다.
365일/비정기 흐름의 정의와 공개 예제는 [Microsoft XIRR 공식 문서](https://support.microsoft.com/en-us/excel/functions/xirr-function?nochrome=true)를 대조했다.
실제 계좌 전체 성과·KRW·세법상 성과·FIFO 기여 인증과 운영 성과 연결은 남는다.

## W01 서버 종료·절전 복귀

이전 배포에서 Stop-ScheduledTask 뒤 Python 자식이 남아 포트 충돌한 실제 실패를 보존했다.
새 `server_maintenance.py`는 검토한 기존 SERVER 작업·설정/소스·본인 health·localhost listener·
PID/시작 FILETIME/실행 파일/인수와 선택 venv launcher를 고정한다. 작업 중지 뒤 남은 정확한 프로세스
handle만 종료하고, 다른 서버가 없을 때 기존 작업을 한 번 시작한다. 새 코드/설정/단독 서버/READY를 재대조한다.
PID 재사용·드리프트·기한 초과·다른 프로세스는 중단한다. 작업 재등록/설정 변경·자동 재시도는 없다.
기본은 계획이며 15분 안의 정확 plan SHA와 새 private 증거 디렉터리가 있어야 적용한다.

절전 복귀 갱신의 첫 실제 시도는 client-only CIM 인스턴스에 기반 MSFT_TaskTrigger 형식 정보가 없어
Set-ScheduledTask 인자 검증에서 거절됐다. BACKUP/MONITOR XML은 변경 전 그대로임을 확인했다.
factory가 실제 로컬 CIM schema의 상속을 읽어 인스턴스를 만들도록 수정하고, 등록 없이 실제 형식 검사를 추가했다.
재적용은 검증된 master에서 새 hash-bound 계획으로 한다. 기존 부팅/반복·신원·WakeToRun은 보존한다.
READY는 정의 확인이며 실제 절전/복귀 지연 개선 인증이 아니다. 순수 로그아웃은 계속 사용자 보류다.

## W03 v14 새 PC 복구 계획

초기 v11/v12 SSD 이전 도구를 재실행하거나 숫자만 14로 바꾸지 않는다. 별도 `recovery_host_plan.py`가
선택 immutable backup의 SHA·typed 전체 inventory·무결성·v1~v14 이관 registry를 읽기 검증한다.
새 host/경로는 원격 장비의 명시 descriptor이며 이 PC의 해당 경로를 열거나 복원하지 않는다.
제안 profile은 기존 writer host를 유지한 READ_ONLY/FROZEN뿐이다. 연구 live root는 기존 Drive 계약을 유지한다.
기존 PC fence·최종 사본·새 PC ACL/인증/자료·ACK/무인 작업·단독 writer 인계·RPO/RTO는 각각 UNVERIFIED다.
activation plan은 없으며 설정 설치/실제 이전·새 물리 PC 인증은 수행하지 않는다.

## W13 의존성과 다음 경계

새 API_ONLY 분기 뒤에도 LEGACY 폼과 관련 시험·역사/복구 소비자가 남는다. 수동 4지표도 원본 대체가 닫히지 않았다.
이전 [의존성 조사](LEGACY_DEPENDENCY_INVENTORY_20261030.md)의 private capsule/옛 worktree 전수 미확인은 유지한다.
즉시 삭제 가능 인증은 여전히 0개다. 개인 ZIP/capsule/복구본/실패와 hash·retired DB는 보존한다.

W02 대용량 정식 profile은 배포된 구현을 유지한다. 새 실자료 필요 없이 큰 왕복 시험을 반복하지 않는다.
W07의 원래 295+1 가격 파일·날짜/충돌·vintage/신선도 UNSET은 그대로다. 연구 후보를 운영 원본으로 올리지 않는다.
W08 실제 한정 발행/기록자 계측, W09 긴 상태 연결/전체 전술, W10 관측/OOS와 수치 결정,
W11/W12 코어·채권 연구는 전체 통합 설계의 별도 잔여다. 이번 기록 복구가 그 연구의 완료 증거는 아니다.

## 검증과 실제 결과

격리 SQLite/인증 ASGI·실제 Streamlit 이벤트·순수 계산·모의 프로세스/예약 fixture로 검증한다.
전체 Python compile과 non-live pytest, 소스/환경 receipt를 만든 뒤 별도 브랜치 커밋 → master ff-only →
승인된 같은 작업의 GitHub push → Drive apply/check 순서로 종결한다. 금융 실제 저장과 배포는 별개다.

이번 실제 검사/실패·예약 XML/정의 변경·runtime/화면·최종 실행 결과의 정본은 Git 밖
`D:\chronos-data\record-rehearsals\20261104-autonomous-followup-9fdc1a63`이다.
최종 result/manifest와 확인 기록이 없는 단계는 완료로 세지 않는다. 실제 BAC 정정 범위·배당/시작 잔고,
USB 물리 분리·순수 로그아웃·새 PC·전체 RPO/RTO는 사용자/실자료 의존 항목으로 남긴다.
