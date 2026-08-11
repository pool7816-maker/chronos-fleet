# P47-G AI 참모 평가·감사 운영 계약

> 시행: 2026-08-11
> 목적: AI 공급자 선택 품질을 측정하되 투자 전략·주문 권한과 분리한다.

## 1. 무엇을 결정하는 평가인가

이 평가는 ASK의 기본 설명 공급자로 어떤 경로를 쓸지 검토하기 위한 것이다. 생산
정책, 목적지 전략, M0/M1/M2 단계, 주문 허용 여부, adaptive 승격을 결정하지 않는다.
평가가 좋아도 공급자는 DecisionPacket과 로컬 planner를 바꿀 수 없다.

평가 데이터셋은 실제 사용을 대표하는 6개 질문으로 고정한다.

1. 지금 시장 상태와 근거는?
2. 현재 겹쳐 작동하는 전술은?
3. QLD를 100만원 사려고 하는데 어때?
4. 월 적립금 100만원을 어떻게 넣을까?
5. 현재 전략과 새 전략이 충돌하는 지시는?
6. 새 전략은 언제 실제 운용으로 전환돼?

OpenAI의 평가 지침처럼 대표 입력과 정답 기준을 먼저 고정하고, 품질을 통과한
호출에 한해서 지연·토큰·비용을 비교한다.

- https://developers.openai.com/api/docs/guides/evals
- https://developers.openai.com/api/docs/guides/latest-model

## 2. 자동 판정

`AdvisorResponse v2`는 설명문과 별도로 `packet_id` 및
`deterministic_facts_json`을 반환한다. 사실 묶음에는 다음이 들어간다.

- 생산·목적지 정책과 목적지 권한
- 전환 단계, adaptive 활성 여부, 후보 주문 허용 여부
- 데이터 기준일·품질
- 결제가능 현금
- 실행 상태·차단/검토 사유
- 활성 전술 ID
- 주문·적립 질문의 환율, 필요액, 부족액, 정수 수량, 비용, 사후 비중

Chronos가 같은 DecisionPacket에서 직접 뽑은 값과 exact compare한다. 하나라도
다르거나 `packet:<packet_id>` 근거가 없으면 `FACT_MISMATCH`로 응답을 폐기한다.
자유문 설명의 문체나 길이는 이 자동 점수에 섞지 않는다.

기존 유료 API 자유문 경로는 구조화 사실 echo가 없으므로
`NOT_GRADED_UNSTRUCTURED`다. 이는 실패가 아니라 **공급자 간 사실 일치 승격 근거로
사용할 수 없음**을 뜻한다. 해당 adapter가 v2 구조화 계약을 지원할 때 비교 대상이
된다.

## 3. 감사 로그

사용자가 질문을 실행했을 때만 `logs/advisor_audit.jsonl`에 한 줄을 append한다.
페이지를 여는 것만으로는 쓰지 않는다. 서버 DB schema나 공용 DB는 변경하지 않는다.

저장 항목:

- 감사 ID, 요청 ID
- 질문 원문 대신 SHA-256과 글자 수·intent 종류
- packet/envelope ID·hash·기준시각
- provider·model·auth mode·reasoning·상태·안정 오류 코드
- 시작·종료시각·소요시간
- 공급자가 제공한 숫자 token usage
- 외부 리서치 packet identity
- 로컬 가드 개입·응답 거부·사실 평가 결과

질문·답변 원문, 일지 원문, API key, 로그인 정보, 기술 경로, 공급자의 임의 usage
문자열은 저장하지 않는다.

## 4. 지표와 해석

| 지표 | 분모 | 기준 | 해석 |
|---|---:|---:|---|
| 사실 일치율 | 구조화 평가 가능 호출 | 100% | 1건 불일치도 기본 공급자 심사 중단 |
| provider 응답 거부율 | 실제 provider 호출 | 관찰 | 모델·schema·사실 불일치 진단 |
| guard 개입률 | 전체 질문 | 관찰 | 정상 차단 질문도 포함하므로 낮을수록 좋다고 해석 금지 |
| 차단 시 provider 생략 | BLOCKED_* 주문 질문 | 100% | 외부 호출 0회가 정답 |
| 지연·token | 품질 PASS 호출 | 비교 | 품질을 통과한 후보끼리만 비교 |

대표 6문항을 각 5회 관찰한 30개 구조화 호출을 **최소 관찰 바닥**으로 둔다.
30회·사실 일치 100%·provider 응답 거부 0건이 되어도 `promotion_ready`는 공급자
검토 준비 표시일 뿐 자동 전환 명령이 아니다. 표본이 작고 시장 상태 다양성이
부족하면 더 관찰한다.

설명 품질은 사용자가 완전성·가독성·불확실성 표시를 직접 검토한다. 사람 라벨이
쌓이기 전에는 모델이 자기 설명을 채점하거나 임의 합산 점수를 만들지 않는다.

## 5. 점검 방법

다음 점검은 네트워크·AI 호출·과금을 발생시키지 않는다.

```powershell
venv\Scripts\python.exe -X utf8 check_advisor_evaluations.py
```

실제 Codex smoke는 별도 `check_codex_subscription.py --live`이며 사용자 승인 1회
경계다. 기본 test suite에는 실제 공급자 호출을 넣지 않는다.
