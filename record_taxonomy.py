"""Shared stable classifications for legacy UI and the platform recorder."""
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
    "EXTERNAL_CASH_RECORD": "입금·출금",
    "AVAILABLE_CASH_CONFIRM": "사용 가능 현금 확인",
    "DIVIDEND_RECORD": "배당·분배금 입금",
    "TRADE_GROUP_REVISE": "거래 그룹 정정",
    "TRADE_GROUP_VOID": "거래 그룹 취소",
    "SATELLITE_METADATA_SET": "위성 자산 분류",
    "SATELLITE_TRADE_RECORD": "위성 거래·분류 기록",
    "CHECKPOINT_SET": "보유·원가 기준점 설정",
    "CHECKPOINT_REMOVE": "보유·원가 기준점 삭제",
}
SATELLITE_STATUSES = {"CONFIRMED": "확인 완료", "UNCLASSIFIED": "미분류 · 확인 필요", "RETIRED": "분류 사용 종료"}

TRADE_LEG_LABELS = {"ASSET": "자산 체결", "AUTO_CASH": "연결 현금", "EXTERNAL_CASH": "외부 입출금", "DIVIDEND": "배당 순입금", "RECONCILIATION": "잔고 대사", "RECONCILIATION_EXTERNAL": "외부 입출금 대사"}
