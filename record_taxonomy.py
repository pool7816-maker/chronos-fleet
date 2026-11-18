"""Shared stable classifications for legacy UI and the platform recorder."""
TRADE_ACTIONS = {"BUY": "매수", "SELL": "매도"}
BROKER_PROVIDERS = {"meritz": "메리츠", "toss": "토스"}
BROKER_FX_PAIRING_BASES = {
    "NATIVE_APPLICATION_AND_CASH": "환전 신청·현금 거래 대조",
    "UNPAIRED_SETTLED_CURRENCY_ROWS": "통화별 정산행 · 개별 환전 연결 미확인",
}
TRADE_TYPES = {
    "INVEST": "신규투자 — 입금한 돈 운용 (INVEST)",
    "REBAL": "비중조절 — 기존 자산 간 이동 (REBAL)",
    "REPLACE": "종목교체 — 역할 동일 종목 변경 (REPLACE)",
}
CASH_ADJUSTMENTS = {
    "RECONCILIATION": "잔고대사",
    "RECONCILIATION_EXTERNAL": "잔고대사·외부 입출금",
}
EXTERNAL_CASH_DIRECTIONS = {
    "DEPOSIT": "계좌 외부에서 입금 후 달러 환전",
    "WITHDRAWAL": "달러 매도 후 계좌 외부로 출금",
}
COMMAND_TYPES = {
    "ACCOUNT_STARTPOINT_DECLARE": "계좌 성과 시작점 후보 보관",
    "EXTERNAL_TEXT_ARCHIVE": "외부 원문 보관",
    "PERIOD_DOCUMENT_BUILD": "기간 결산 생성·재생성",
    "COMMANDER_NOTE_SET": "결산 사용자 메모",
    "MANUAL_OBSERVATION_SET": "수동 관측값·근거",
    "USER_CONSTRAINTS_SET": "개인 비용·위험 제약",
    "EXTERNAL_CASH_RECORD": "입금·출금",
    "AVAILABLE_CASH_CONFIRM": "사용 가능 현금 확인",
    "DIVIDEND_RECORD": "배당·분배금 입금",
    "BROKER_TOSS_DIVIDEND_DAY_IMPORT": "토스 배당 묶음",
    "BROKER_MERITZ_TRADE_IMPORT": "메리츠 결제 매매 기장",
    "BROKER_MERITZ_TRADE_REVISE": "메리츠 결제 매매 정정",
    "BROKER_MERITZ_TRADE_VOID": "메리츠 결제 매매 취소",
    "BROKER_TOSS_TRADE_IMPORT": "토스 결제 매매 기장",
    "BROKER_TOSS_TRADE_REVISE": "토스 결제 매매 정정",
    "BROKER_TOSS_TRADE_VOID": "토스 결제 매매 취소",
    "BROKER_FX_DAY_IMPORT": "환전 통화별 정산 기장",
    "BROKER_FX_DAY_REVISE": "환전 정산 기장 정정",
    "TRADE_GROUP_REVISE": "거래 그룹 정정",
    "TRADE_GROUP_VOID": "거래 그룹 취소",
    "SATELLITE_METADATA_SET": "위성 자산 분류",
    "SATELLITE_TRADE_RECORD": "위성 거래·분류 기록",
    "CHECKPOINT_SET": "보유·원가 기준점 설정",
    "CHECKPOINT_REMOVE": "보유·원가 기준점 삭제",
    "AMMO_CYCLE_OPEN": "딥바이 자금 사이클 생성",
    "AMMO_CYCLE_SUPPLEMENT": "딥바이 자금 보충 기록",
    "AMMO_CYCLE_CLOSE": "딥바이 자금 사이클 종료",
    "DECISION_TRADE_LINK": "판단·체결 연결 변경",
    "DECISION_REVIEW_RECORD": "판단 과정·결과 평가",
    "ACTION_NOTE_RECORD": "실행 여부·메모",
}
AMMO_CLOSE_REASONS = {"CYCLE_COMPLETED": "계획한 사이클 완료", "CYCLE_CANCELLED": "사이클 취소", "POLICY_RESET": "정책 검토로 사이클 종료"}
# Provenance for new narrative notes, never a user-selected tactical gear code.
USER_ACTION_NOTE_PREFIX = "chronos.user_action_note.v1:"
SATELLITE_STATUSES = {"CONFIRMED": "확인 완료", "UNCLASSIFIED": "미분류 · 확인 필요", "RETIRED": "분류 사용 종료"}

TRADE_LEG_LABELS = {"ASSET": "자산 체결", "AUTO_CASH": "연결 현금", "EXTERNAL_CASH": "외부 입출금", "DIVIDEND": "배당 순입금", "RECONCILIATION": "잔고 대사", "RECONCILIATION_EXTERNAL": "외부 입출금 대사"}
