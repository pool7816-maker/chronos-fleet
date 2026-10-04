# Phase 124 — 시스템 정비·새 세대 임시 이력·계좌 연구 확장

기준: 2026-10-04 KST. 사용자 '남은 작업들 1~6 순서대로 작업하고 총 시스템 정비 실사용 할 수 있도록' 요청으로 별도 codex/system-readiness에서 작업했다.
코드 배포 범위와 새 운영 DB/자동 shadow/생산 권한을 구분한다.
일반 수동 운용과 연구 도구의 실사용 정비다. 전체 v2 실자료 완성·생산 승격을 선언하지 않는다.

## 1. 요청한 여섯 묶음의 결과

| 묶음 | 이번 결과 | 완료하지 않은 경계 |
|---|---|---|
| 1 Phase123 배포 | 2e69ef422dcb5f225f4701cd27aaea5e1c4f0a0a master ff·GitHub push·Drive apply/check 완료 | 이 배포를 새 DB 이관 승인으로 쓰지 않음 |
| 2 관측일 결손 | 최신 입력/장기 계산에 선택된 과거 입력/3개월 기준점을 분리한 읽기 진단·화면 | 실제 과거 근거 결손은 미복구. 날짜를 추정해 채우지 않음 |
| 3 새 판단 세대 | 독립 6개 임시 테이블·raw/record/batch/checkpoint/publication/head·UNKNOWN 초기화·전체 재생·CAS/rollback·재수신 무증가 | OS temp/메모리 전용, 500사건 상한. 운영 migration/지정 기록자/lease 연동·100,000사건 성능은 미구현/미검증 |
| 4 원천/가격 | Indeed 정확한 금요일 53개를 새 세대에 연결. NFCI/Indeed/HY 공식 페이지의 확인 당시 날짜 대조. 연구 가격 파일 계약·공백 후보 보고 | 주간 신선도 숫자 UNSET. QQQ 75행 날짜 미확인/183세션 공백·원본 출처·실제 역사 파일 확보 미완료 |
| 5 판단 연결 | 실제 readonly source → 임시 세대 저장/전체 replay → 같은 snapshot의 생산 packet/M1 plan ID·hash 결속. 새 화면·기존 상담 query/read 경로의 새 연구 ZIP | 새 세대는 BLOCKED_DATA. 유효 shadow/지속 운영 발행·실행 중 상담 클라이언트의 실제 재연결은 인증하지 않음 |
| 6 전체 경로 확장 | 연구 현금/승인 가정 매도·T+1/T+2·SGOV·고정 탄약 종료/재개·Hard Cap/M1·FIFO·분할/분배금·환전·같은 조건 통제군·비용 민감도·기간 분리 | 전술 전체 원천/모멘텀·위성/거품/거시 통제 재구성, 롤링·ablation·체결 지연 민감도·실자료 OOS/실제 세금 미완료 |

실제 자료의 누락과 검증기간은 코드나 합성 표본으로 완성할 수 없다.
이 표의 '연구 계산 지원'은 '정본 전체 성과 인증' 또는 '현재 계좌 적용'과 다르다.

## 2. 자연 수집 확인은 종결

10/04 09:15 예정 한 번의 follow-up에서 13:12 KST 전후 readonly 점검을 수행했다.
09:00 정시 run 자체는 없었고, scheduler event 114의 놓친 시각 따라잡기 실행을 확인했다.
PC 중단 등 지연 원인의 전체 인과는 미검증이다.

- 07:58:14→07:59:03 KST: df0bf7a921f0480b8c337405680cae5c.
- 최신 12:55:12→12:56:02 KST: 303b4c3e2a694b4d9c4aa04cb8a75a87, scheduler/degraded, missing [].
- 중복 트리거 event 322는 진행 중 실행 때문에 건너뛰었다. 작업 스케줄러 마지막 트리거 12:55:18을 실제 run 시작으로 취급하지 않는다.
- 마지막 결과 0, Enabled/Ready·다음 15:00을 당시 읽기로 확인했다.
- critical 원천 실패 없음. optional bubble lineage의 과거 근거 결손이 남는다.
- 최신 지표별 meta 119개는 최신 run에 결속됐고 관측일 미확인 2개는 BUBBLE_Z/RSP_SPY_3M_CHANGE다.
- aware 시작≤종료≤읽기 시각과 실제 관측일/확보 시각을 대조했다.
- 생산 Green/품질 ok와 기존 shadow의 SOURCE_CHANGED/BLOCKED_DATA를 상태 충돌로 판정하지 않았다.

14:19 KST의 별도 현재 읽기에서도 최신 run은 위 12:55 run이었다.
수집을 다시 실행하거나 예약을 변경하지 않았다. 이 기록은 매일 운영 감시 승인이 아니다.

## 3. 현재와 과거의 근거를 구분한다

14:06 KST의 저장 계산 trace 진단:

| 자료 | 최신 관측일 | 선택된 과거 근거 부족 |
|---|---|---|
| Buffett | 2026-04-01 | 67개 과거 입력 중 64 |
| NDX/SPY | 2026-10-02 | 67개 중 64 |
| ERP | 2026-10-02 | 67개 중 66 |
| RSP/SPY 3개월 | 미확인 | 64개 중 64 |

RSP/SPY의 현재 원천은 10/02로 확인되지만 2026-07-31 기준점 관측일/출처 근거가 없다.
현재 확보가 성공해도 과거 기준점을 검증하지 못하면 파생 값의 날짜를 확인 완료로 올리지 않는다.
QQQ 선택 구간은 2025-10-02~2026-10-02, 날짜 미확인 75행/저장 날짜 없는 183세션이다.
14:06 읽기의 날짜는 있으나 원본 lineage 미검증 행은 102개였다. Phase123 당시 101개는 당시 수치다.

공식 페이지는 2026-10-04 14:21:13 KST에 확인했다.

- [NFCILEVERAGE](https://fred.stlouisfed.org/series/NFCILEVERAGE): 당시 최신 관측 09/25, 페이지 갱신 09/30 07:34 CDT, 다음 발표일 10/07.
- [IHLIDXUS](https://fred.stlouisfed.org/series/IHLIDXUS): 당시 최신 관측 09/18, 페이지 갱신 09/23 11:15 CDT, 다음 발표일 미제공.
- [BAMLH0A0HYM2](https://fred.stlouisfed.org/series/BAMLH0A0HYM2): 당시 최신 관측 10/01, 페이지 갱신 10/02 09:12 CDT, 다음 발표일 10/05.
- [Nasdaq QQQ 역사 페이지](https://www.nasdaq.com/market-activity/etf/qqq/historical)는 읽은 페이지에 데이터가 제공되지 않았다. 역사 CSV 확보/가격 인증으로 세지 않는다.

로컬 관측일과 일치한 것은 날짜 대조다. 공식 원천 숫자·과거 실제 공개 시각·자료 원본 무결성을 확인한 것은 아니다.
HY 최신 공개일이 로컬과 같아도 strict 세션 gate의 STALE을 자동 VALID로 바꾸지 않는다.
반복 수집 권고와 원천 발표 대기를 구분하며 숫자 유예값은 UNSET이다.
동결 사실은 SOURCE_PAGE_EVIDENCE_20261004.json이며 자동 최신값으로 재사용하지 않는다.

## 4. 새 세대와 원본 이력 보존

annex_generation.py의 세대 ID는 계산기·의존 manifest·규칙·명시 연구 policy·v1 anchor를 묶는다.
기존 v1 상태를 복사하지 않고 UNKNOWN에서 원천 측정에 의해 발동/해제를 판단한다.
정확한 금요일 53주 Indeed 투영을 사용하며 목요일 대체/ffill/관측일 추정을 하지 않는다.
동일 raw와 동일 산술/품질의 재조회는 head/사건 수를 늘리지 않는다. 순번 자체를 실제 관측 수로 세지 않는다.
원천/세대/head/후보 변조·역순·동시 이동·불완전 publication은 거절/rollback한다.
기존 v10 테이블·migration 1~10·생산 head와 숫자 설정은 건드리지 않았다.

Phase123 시점의 54파일 v1 capsule을 명시 로컬 전용 보관했다.
외부 신뢰 manifest: 0086cdb358a1c5355f5c9723ae0e602faa0639862a545dacb95db7025dc31178.
원본 archive가 현재 코드보다 먼저 보존됐으므로 수정된 helper/의존 파일로 과거를 재해석하지 않는다.
보관 대상은 코드와 manifest뿐이며 DB·비밀·사용자 자료는 capsule에 포함하지 않는다.
외부 package binary/OS 격리 보안 인증은 제공하지 않는다.

14:19 실제 임시 저장/전체 replay/생산 packet·M1 plan 결속을 확인했다.
raw SHA 38f9ed9d0fc146f28d86a726fe73219fe0ab7d6df899f7b4c3c5c92feb723b23.
해당 개발 snapshot의 packet dp_a1d8dbcda2c7214a와 plan_a24e5ba3568db21d를 결속했다.
새 참조 BLOCKED_DATA, 비교 NOT_COMPARABLE_BLOCKED_DATA다. 생산 packet/plan을 수정하지 않았다.
v1 외부 pin sequence 1 / 87d31aee7f84ee5567f7cad154ee85cd0935721ab33253d3c6dcc2c360bf6511과
checkpoint d9b20fe06139bd6075b5b7f0a2d0340dadd39842998201da7522e4d733f0b4bc가 보존됐다.
기존 DB mode=ro/query_only/owner transaction, total_changes=0·전후 파일 SHA 동일이다.
위 세대·packet ID는 개발 당시 입력의 기록이며 이후 파일 변화/배포의 현재 ID로 재사용하지 않는다.

## 5. 연구 원장·같은 조건 비교

v2_account_replay.py는 기존 canonical 적립/Hard Cap/M1/딥바이 계획을 순수 연구 원장에 적용한다.

- 매도 순대금은 미결제 채권으로 남고 지정 세션 후 한 번만 사용 가능 현금으로 옮긴다.
- SGOV는 현금 동등물에 한 번 포함되고 매도/결제 없이 사용 가능 현금으로 쓰지 않는다.
- 최초 탄약은 승인 연구 가정 시 고정한다. 후속 적립/분배금/평가액으로 분모를 키우지 않는다.
- 종료/재개는 명시 연구 사건이며 cycle ID 재사용·동시 cycle·미결제 매도 재원 seed를 거절한다.
- 주문 정수 수량/limit은 결정 시 고정한다. 미래 가격이 수량이나 결정 참조를 키우지 않는다.
- 매도 FIFO는 취득 시각 순서. 원가 또는 환율 미확인 때 실제 세금/손익을 추정하지 않는다.
- 분할은 수량·단위 원가를 함께 조정하고 fractional cash-in-lieu에는 명시 가격이 필요하다.
- 분배금은 ex-date 보유의 gross/원천징수/지급일을 별도 처리한다. 조정 종가와 이중 계상하지 않는다.
- 원화 적립은 제공 환율/스프레드에 의한 연구 환전이다. 실제 계좌 환율 인증이 아니다.
- M1 짝매도 후 같은 회차의 미결제 매수는 보류하고 한 번의 제한된 후속 검사를 수행한다.
- 실제 체결 경로와 비용 전후 자본 보존, 음수 현금/초과 매도/중복 대기 주문을 검사한다.

v2_account_sources.py는 제공한 시점/vintage 기록에서 핵심 6개 feature와 지속/해제 연구 상태를 재구성한다.
Indeed 일별 원문을 남기고 정확한 Friday만 투영한다. NFCI 비-Friday는 거절한다.
미래 원천을 포함한 전체 파일 hash를 현재 결정 참조로 쓰지 않으며 당시 선택된 기록/상태의 hash를 사용한다.
경제 국면·거품/위성/모멘텀 등 나머지 전술 통제는 제공 동결 입력으로 표시한다.

v2_research_campaign.py는 동일 시작 현금·적립·가격·비용·결제·기업행사 조건으로
주 QQQ, 정적 v2, 밴드 v2, 제공 전술 v2와 보조 SPY/NTSX/RPAR를 비교한다.
QQQ 가격이 없으면 QQQM 등으로 대체하지 않는다. 실제 ETF/역할 proxy 기간을 자동 혼합하지 않는다.
비용 민감도·기간 분리·제공 에피소드 비중복을 지원하며 사전등록 진위/독립성은 인증하지 않는다.
TWR·관측 MDD·수중 관측 수·회전율·현금 비중·장기 입력의 IRR/CAGR 산술을 보고한다.
간헐적 결정 자료는 SPARSE_DECISIONS_ONLY이며 실제 일별 MDD/최대 회복 세션으로 부르지 않는다.
90 실제 관측/5 독립 에피소드·수용 기준은 미검증/UNSET, promotion_eligible=false다.

## 6. 실사용 진입점

- 시스템 상태·복구 → 자료 연결·새 판단 준비 상태: 로컬 읽기/출처/공백/확인 당시 공식 날짜.
- 일지·리뷰 → 기간별 원장·동일 자본 비교: 합성 예시/동결 입력·선택 원천·확인형 계산/다운로드.
- 원천 포함 ZIP은 입력/원천/결과 hash와 재계산을 검사한다. 운영 DB에 저장하지 않는다.
- 기존 '상담용 연구 ZIP 보관'은 명시 확인 후 새 계좌 ZIP도 같은 비공개 보관함에 저장한다.
- 기존 상담 query/read 14개 경로를 재사용한다. 새 ZIP은 ACCOUNT_PATH_RESEARCH로 구분하며 생산 계산기를 대체하지 않는다.
- 실행 중 상담 MCP는 코드 변경 후 RUNTIME_RESTART_REQUIRED를 따르며 재연결 전 새 코드 로드 인증을 하지 않는다.
- 새 앱의 로컬 계산/UI와 상담 자료 읽기 계약 검사만 수행한다. 기존 종결 상담 본문/외부 AI 시험은 반복하지 않는다.

읽기 진단 inspect_system_readiness.py는 기본 운영 파일 읽기·메모리 후보다.
--publish-temp는 명시 새 OS-temp 이력만 생성한다. 원래 운영 DB 복제/쓰기/이관/발행은 하지 않는다.
replay_v2_account.py는 제공 입력만 계산하며 --write-report/--write-account-zip은 새 파일의 명시 보관이다.
입력/분류 선택은 정본 안정 코드·한글 라벨과 확인형 위젯을 사용한다.

## 7. 검증·배포와 실제 잔여

검증 결과는 이 문서의 최종 배포 기록과 TODO_NEXT.md에 기록한다.
초기 기능 검증은 Python compile 424개·전체 비-live 2,606 passed / 17 deselected (398.78초)·관련 회귀 81 passed.
종목 순서 수정 후 최종 검증은 Python compile 424개·전체 비-live 2,607 passed / 17 deselected (419.37초)·관련 연구 검사 26 passed다.
전체 검사에서 신규 ZIP 중복 거절 시험의 의도된 duplicate-name 경고 1개가 있다.
기존 연구 UI의 네 건 회귀는 새 화면을 일지 페이지의 별도 구성요소로 연결해 해결했다.
기존 테스트를 약화하지 않았으며 수정 후 전체 검사를 통과했다.
15:00 KST 실제 DB의 health/new research/journal 페이지 AppTest 오류 0, 177개 연결을 mode=ro/query_only로 강제했다.
시험에서 네트워크를 차단했으며 전후 DB 파일 SHA 동일을 확인했다. 운영 서버의 사용자 쓰기 권한은 이 시험과 별도다.
한 번의 자연 수집 확인이 종결되어 해당 heartbeat만 삭제했다. 실제 수집 예약은 변경하지 않았다.
실제 readonly/temp/v1 외부 pin 검사는 위의 시점 범위다.

배포 절차: worktree 검증·커밋 → master ff-only → 승인 GitHub push → Drive apply/check.
같은 Python 코드의 검사 결과는 문서 배포 영수증 변경으로 반복하지 않는다.
공용 DB v10·M1 수동 운용·새 Annex 자동 발행/자동 주문 OFF·신선도/수용 기준 UNSET을 보존한다.

실제 미완료는 가격/원본 자료 확보, 주간 및 HY 발표 기반 신선도 정책 확정,
운영 세대 schema/lease 기록자·수용 가능한 감사 예산 구현과 별도 적용,
자동 shadow/생산 전환 검토, 전체 전술 원천/모멘텀 재구성·장기 실자료/OOS·원가 증빙이다.
합성 연구 도구 배포로 위 관문을 완료로 표시하지 않는다.

## 8. 승인 배포 및 실제 실사용 검증

기능 ec394035ff1828e0402e09f9c11ca090bccae461을 master ff-only·GitHub push·Drive apply/check로 배포했다.
당시 로컬/GitHub SHA 일치와 인수인계 E2F52E44A5F562C52A87E80C285F734DE1AB70A015C13F5C251504025DDBC226 일치를 확인했다.
그 후 별도 실행 환경의 연구 ZIP 재생에서 비결정적 종목 순서 결함을 발견했다.
연구 종목/보유/명시 매도 목록 순서를 고정하고 서로 다른 PYTHONHASHSEED의 새 프로세스에서
ZIP bytes/hash와 전체 통제군 비교 hash가 같은지 검사를 추가했다. 생산 산술/주문 엔진은 변경하지 않았다.
수정의 관련 검사 26개와 전체 비-live 2,607 passed / 17 deselected, Python compile 424개를 통과했다.
실제 수정 배포와 새 프로세스 검증의 최종 기록은 아래에 이어 기록한다.

15:04:52 KST 배포 코드 실제 readonly → 새 OS-temp generation 저장/전체 replay → 같은 입력 packet/M1 참조 확인:

- 최신 자연 run 0e9cae8f1c874e6e8ee16bf9976f2bb6: 15:00:02~15:02:48 KST, scheduler/degraded·exit 0.
- missing/fallback []·critical stage 모두 ok. bubble_lineage만 기존 과거 근거 부족으로 degraded.
- 오늘 materialization의 meta 119개 모두 같은 run에 결속. 확보 시각 유효, BUBBLE_Z/RSP_SPY_3M_CHANGE 관측일 미확인 2개 보존.
  동일 run에 결속된 전체 역사 meta 876개를 오늘 지표 개수로 해석하지 않는다.
- scheduler 마지막 trigger 15:00:01, 결과 0·다음 10/05 09:00. 실제 run 시작과 trigger를 구분했다.
- 임시 이력 full replay, packet dp_08ff3793fbf41634 / plan_9f8c456e185875f4 결속. 생산 Green·새 판단 BLOCKED_DATA.
- 해당 코드 snapshot의 참조는 NOT_COMPARABLE_BLOCKED_DATA. 이후 수정본의 현재 ID로 재사용하지 않는다.
- 공용 DB total_changes=0, 전후 SHA 103637a49071703faaeeee7730648709233d8a61374ff82d0476e02e8000cdd0 동일.
- QQQ 날짜 미확인 75행·날짜 원본 미검증 102행·필요 세션 누락 183개. 결손은 그대로 보존했다.
- v1 archive를 본체 logs/annex_runtime_archives/0086cdb358a1c5355f5c9723ae0e602faa0639862a545dacb95db7025dc31178에 명시 보관.
  별도 읽기 runner에서 기존 sequence 1 pin·checkpoint 전체 재생 일치, 코드 12개 로드를 확인했다.
- 세대/packet/plan·감사 보고: logs/phase124_deployed_readonly_20261004T060501.json.
- 15:05:26 새 프로세스의 실제 DB health/research/journal AppTest 오류 0·177개 mode=ro/query_only 연결.
  네트워크 차단·DB SHA 동일, logs/phase124_real_ui_20261004T060526.json.
- 로컬 본체 서버 http://127.0.0.1:8501 시작·health HTTP 200 확인. 새 화면과 연구 예시를 사용할 진입점이다.
  상담 클라이언트의 실제 재연결이나 외부 모델 응답 인증은 포함하지 않는다.

위 검증은 시점과 코드 snapshot의 읽기 증거다. 자연 수집을 재실행하거나 자료를 정정하지 않았다.

## 9. 최종 수정 배포·실사용 종결

수정 기능 f86ae340b53ea76bc6c57d3c2bb5b19c272d2fe4의 master ff-only·GitHub push·Drive apply/check를 완료했다.
당시 인수인계 DB29D1ADD7504B5F364A929FEAF265A217C4D82FC41E2F6938CD6956EB3F1F45 일치를 확인했다.
아래 운영 기록을 추가한 문서 커밋에는 동일 Python 코드의 최종 compile 424개·2,607 passed / 17 deselected 결과를 적용한다.
생산의 동결 5개 producer 파일·config는 33004e3 대비 diff 없음, 본체/연구 UI의 변경만 승인 경로로 배포했다.

- 15:23:26 KST 수정 배포 코드 실제 source → 새 temp 이력 full replay → packet dp_243853a75ad49f24 / plan_70a07847dd8b9379 참조 확인.
- 같은 snapshot 비교는 NOT_COMPARABLE_BLOCKED_DATA. 생산 Green과 새 자료 차단을 상태 충돌로 판정하지 않았다.
- 전후 DB SHA 동일·total_changes=0. v1 외부 pin과 원본 checkpoint 일치, 운영 head/테이블 변경 없음.
- 최종 readonly 증거: D:\chronos-fleet\logs\phase124_deployed_readonly_20261004T062335.json.
- 15:23:29 KST health/research/journal 실제 DB 화면 오류 0·177개 mode=ro/query_only 연결·네트워크 차단·DB 무변경.
- 화면 증거: D:\chronos-fleet\logs\phase124_real_ui_20261004T062329.json.
- 수정 후 이번 작업에서 시작했던 서버만 새 프로세스로 다시 시작했다. 다른 실행 중 앱/상담/수집 프로세스는 종료하지 않았다.
  localhost:8501 health HTTP 200. 상담 클라이언트 재연결은 사용자의 실제 클라이언트에서 필요할 때 수행한다.
- 15:24:28 KST CLI 계좌/같은 자본 비교와 새 PYTHONHASHSEED 프로세스의 ZIP full replay·기존 상담 query/read를 확인했다.
  예시: D:\chronos-fleet\logs\research_examples\phase124_final_20261004T062426. SYNTHETIC_input/account_result/comparison JSON과 계좌 ZIP, verification.json이다.
  합성 기능 표본이며 실제 성과/사전등록/OOS가 아니다. 실제 상담 보관함에 자동 발행하지 않았다.
- 수정 전 재현 실패 예시 원문은 개발 근거로 별도 보존/표시했다. 현재 검증된 연구 결과로 쓰지 않는다.

**실사용 정비 완료 범위**: 기존 수동 운용, 새 자료 읽기 화면, 제공 입력의 계좌/통제군 연구 계산과 ZIP 보관·읽기 계약.
**전체 완성으로 표시하지 않는 잔여**: 과거 원본/QQQ 역사 자료, 숫자 신선도 정책, 새 운영 세대 schema/지정 기록자/lease와 감사 예산,
전체 전술 원천·롤링/ablation/체결 지연 민감도와 실자료 장기/OOS, 증빙 부족 실제 세금.
자동 주문과 새 Annex 판단 자동 발행/생산 연결은 활성화하지 않았다. 기존 정책 비교용 shadow의 정기 수집 기록은 별개다.
