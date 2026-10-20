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
}
