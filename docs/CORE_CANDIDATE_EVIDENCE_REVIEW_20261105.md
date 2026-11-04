# W11 코어 후보의 근거 결속·필수조건 검토

부재 중 계속 지시에 따른 세 번째 독립 후속이다. 방법론 정본·digest·THRESHOLDS와 config의
CORE_REPLACEMENT_POLICY, CORE_VEHICLE_REPLACEMENT_GUIDE를 대조했다. 역할/티커/목표/밴드·수치·권한은 바꾸지 않는다.

## 구현 범위

core_candidate_review.py는 명시 제공 원본 bytes와 선언 facts만 검사한다. 상위 입력 계약은
chronos.core_candidate_evidence.v1이며 같은 policy/source identity를 요구한다. 연구 ID·자료 구분·정본 역할 ID·
후보 티커·검토 시각·검토 계기·근거 목록·14개 facts를 받는다. 현행 티커를 새 후보로 등록하지 않는다.

근거는 안정 ID, 유형 코드, 상대 파일명, 실제 bytes SHA, 관측일·공개/확보 시각을 보존한다.
원본당 8MB·총 24MB·50개, 입력 1MB이며 중복/변형·미래 근거와 잘못된 타입은 거절한다.
원본 시각이나 fact 기준일을 모르더라도 null로 보존한다. 그 근거가 연결된 검사는 UNKNOWN이다.
파일 SHA 일치는 어느 파일인지 확인할 뿐 문서 내용·기관 진위·당시 공개·신선도·위기 독립성을 인증하지 않는다.

정본의 8개 정성 조건을 선언으로 연결한다: 미국 상장/일일 거래, 현재 브로커 접근,
역할 일치, 최신 설명서/SAI/보유/방법론 검토, 역할별 추가 검사, 조정가격/계보,
inner join/no ffill/상장 전 proxy 금지, 세금·집행/유동성 완전성이다.
정본 수치 6개는 AUM 100M달러·20일 평균 거래대금 1M달러/일·live 504거래일·OOS 252거래일·
독립 역할 위기 5건·live 위기 1건이다. 756일은 선호 관측으로 유지하며 새 최소조건으로 만들지 않는다.
OOS가 live보다 길거나 live 위기가 전체 위기보다 많은 모순은 거절한다.

값/근거가 없으면 UNKNOWN, 선언이 최소조건을 충족하면 DECLARED_PASS,
충족하지 않으면 DECLARED_FAIL이다. 확인된 0과 false는 미확인과 다르다.
정성 선언과 위기 건수를 문서 내용/ARA 재계산·독립성 심사 결과로 바꾸지 않는다.
기존 analyzers/asset_role_audit.py 원본 identity를 결속하며 그 결과는 ROLE_AUDIT_ARTIFACT로 참조할 수 있다.
이번 도구는 ARA를 다시 실행하거나 기존 결과를 덮지 않는다.

모든 선언이 충족돼도 PRELIMINARY다. 검토 개시/후보 등록/APPROVAL_READY·자동 교체·수량·주문은 만들지 않는다.
정본의 35/25/20/10/10 배점은 보이되 세부 조건별 자동 배점 규칙을 발명하지 않는다.
점수·현행 대비 우위·순위는 null이며 임의 score 입력도 거절한다.
같은 입력/비용의 전체 포트폴리오 비교, 원천/역할 검증, 실제 OOS/위기·126관측/두 분기말·
두 분기 연속 심사와 사용자 선택은 별도다. 비상 면제·역할 공석으로 자동 우회하지 않는다.

## 명시 오프라인 CLI

review_core_candidate.py --input <절대 JSON> --evidence-directory <절대 원본 폴더> --output <새 절대 JSON>.
원본 파일은 선택 폴더 내부의 상대 경로만 허용하며 traversal/외부 경로·링크/junction을 거절한다.
파일명/원문·비밀값을 오류 출력에 넣지 않는다. 새 결과만 fsync하고 기존 파일/부분 실패는 덮거나 지우지 않는다.
원본 PDF·문서·프로그램을 실행하지 않으며 DB/네트워크·생산 후보/정책 등록과 연결하지 않는다.
실제 연구 산출물은 기존 G:\내 드라이브\시장 상황 분석 계약을 따른다.

모든 facts는 {value, as_of_on, evidence_ids} 구조다. source 시각과 fact 기준일은 서로 별개다.
원본 목록의 kind는 OFFICIAL_PRODUCT_DOCUMENT, PRICE_SOURCE_RECEIPT, ROLE_AUDIT_ARTIFACT,
COST_REVIEW_ARTIFACT, DECLARED_REVIEW_NOTE 중 하나다. 실제 분류 내용은 별도 검토한다.
임의 문자열로 검토 계기/역할/상태를 추가하지 않으며 최근 수익률 열세만으로 검토를 시작하지 않는다.

## 검증·잔여

합성 근거로 경계값/0/unknown/false·7개 역할·변형/미래/순서·타입/중복·경로 탈출·기존 파일 보존과
모든 선언 충족 뒤에도 추천/점수/승인이 생기지 않음을 확인한다. 실제 후보나 상품 원본은 평가하지 않았다.
전체 compile/non-live 결과와 실제 배포는 이 묶음의 새 receipt와 private FINAL_RESULT.json을 따른다.
자동 세부 채점·비용/세금 포함 ARA-포트폴리오 비교·실제 공식 후보 자료 확보는 W11 잔여다.
이 도구 구현을 실제 후보 검토 완료·코어 교체 승인으로 올리지 않는다.
