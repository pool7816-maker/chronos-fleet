# 새 개발 채팅 시작문

> 정식 전략명: **크로노스 적응형 성장 전략** (Chronos Adaptive Growth). 정책 식별자는 `adaptive_growth_v2`를 유지한다.

아래 구분선 아래 내용을 새 채팅의 첫 메시지로 붙여 넣는다.
현재 PC의 경로다. 새 PC에서는 실제 설치 경로로 바꾼다.
일반 투자 상담이 아닌 **시스템 개발·운영 인수인계**용이다.

---

크로노스 시스템을 이어갈 새 채팅이야. 우선 읽기 전용으로 부팅·파악해줘.

본체·공통 엔진·문서 정본은 `D:\chronos-fleet`, 별도 읽기 상담 프로젝트는 `D:\chronos-advisor`야.
공용 DB는 `G:\내 드라이브\chronos-fleet-db\chronos.db`이며 실제 경로는 `chronos.local.json`과 대조해줘.
본체는 시장 수집·거래/현금·세금 추정·일지·전략 계산을 담당하고 어드바이저는 선택 자료를 읽어 상담만 해.

먼저 본체의 다음 파일을 순서대로 읽어줘.

1. `AGENTS.md`
2. `CLAUDE.md`
3. `chronos_handover_v2026.08.02.md` — 호환 파일명, 2026-09-23 전면 재작성 후 2026-10-05 정비본
4. `docs/TODO_NEXT.md`
5. `docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md`
6. `docs/OPERATING_GUIDE_SYSTEM_READINESS.md`와 `docs/PHASE128_METHODOLOGY_AND_NEW_CHAT_HANDOVER.md`

전략/전술을 평가·변경할 때는 방법론을 `config.py`, `docs/METHODOLOGY_DIGEST.md`,
자동 생성 `docs/THRESHOLDS.md`와 먼저 대조해줘. 최신 인계 기록과 과거 Phase 당시 기록을 구분해줘.

2026-10-05 확인 기록: Phase125~127 기능 d99f326 승인 배포, 당시 종결53380d4, 공용 DB v11.
그 뒤 Phase128 방법론/인계 정비와 사용자 원격 동기화 승인까지 반영했다.
과거의 원격 반영 승인 대기를 남은 작업으로 다시 잡지 말고 최신 일치는 아래 sync 검사로 확인해줘.
기존47개 자료/구조와 이관1~10 보존, 새 이력6테이블 추가·행0, 백업/운영 무결성 확인, 본체/예약 복구 완료.
정식 전략명은 크로노스 적응형 성장 전략이며, 현재 정책은 adaptive_growth_v2 / M1_POLICY_TRANSITION_LIVE / adaptive_transition_live, 자동 주문 OFF야.
새 generation 등록/발행·자동 shadow·지속/해제의 생산 전환은 아직 실행하지 않았어.
NO_CURRENT_GENERATION은 그 사유이며 생산 Green과 shadow 차단/자료 변경을 곧바로 충돌로 보지 마.

방법론은 구현/자료/활성화 경계로 정비했고 전략 수치·개정·신선도/acceptance UNSET은 유지했어.
문서 hash 변경으로 세션/근거/runtime이 달라질 수 있으니 과거 ZIP·capsule은 보존하고 hash를 덮어쓰지 마.
승인 QQQ295세션은 별도 소급 가격 연구이며 원본 날짜·당시 공개 시각·장기 OOS를 복구 인증한 자료가 아니야.
비공개 연구 파일·capsule·백업은 GitHub만으로 복원되지 않으니 인계 경로를 확인해줘.

가능한 범위에서 실제 경로·브랜치/수정 파일과 `handover_sync.py --check`를 확인해줘.
로컬 master·실제 GitHub·Drive 미러의 일치/배포 대기는 실행 결과대로 보고하고 자동 역복사하지 마.
DB가 필요하면 기존 파일 mode=ro/query_only의 같은 읽기 transaction을 쓰고 새 DB를 만들지 마.
현재 원천/가격/run/자료 상태는 필요할 때 최신 패킷과 자료에서 조회하고 과거 수치·옛 health를 현재값으로 쓰지 마.
자료를 읽지 않았거나 권한 때문에 검증하지 못한 항목은 명확히 밝혀줘.

CRWD 분할 기준 원가·TMF 과거 매입 누락과 기존 상담 최종 확인은 종결됐어.
새 결함·연결 변경 없이 같은 시험을 반복하지 마. 완료된 DB 확장/배포도 다시 하지 마.

지금은 파악 단계이므로 코드/DB/설정 변경, 수집/백필, 외부 AI 전송, 유료 API,
주문, 삭제, 배포, shadow 발행/자동화·생산 활성화는 하지 마.
과거 승인·명령 예시는 이번 실행 승인으로 이어지지 않아.

파악 후 역할 분리·자료 흐름·구현/미검증 범위, 실제 남은 작업과 필요한 자료/내 판단을 간결하게 정리해줘.
다음 후보는 새 세대 한정 기록 경계, 원천 신선도 정책, 장기 원천/일별/OOS, 사용자 실제 판단·선택 ZIP이야.
그 다음 작업은 내가 정할게.
