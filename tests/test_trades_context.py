# ══════════════════════════════════════════════════════════════════════
# tests/test_trades_context.py — 매매 기록 AI 컨텍스트 핀 (v2026.07.12)
#
# 09_ask '매매' 주입의 빌더(ai_context.build_trades_context) 계약:
# 최신순 N건 / 현금 원장·AUTO_CASH 제외 / 배당 [배당] 표기 / 빈 DB 안내.
# ══════════════════════════════════════════════════════════════════════

from analyzers.ai_context import build_trades_context


def _add(db, d, ticker, action, qty=10, price=100.0, leg=None, memo=""):
    with db.conn() as c:
        c.execute(
            "INSERT INTO trades (date, ticker, action, quantity, price, "
            "amount_krw, memo, leg_type) VALUES (?,?,?,?,?,0,?,?)",
            (d, ticker, action, qty, price, memo, leg))


def test_latest_first_and_limit(temp_db):
    _add(temp_db, "2026-07-01", "QLD", "BUY")
    _add(temp_db, "2026-07-03", "AVUV", "SELL")
    _add(temp_db, "2026-07-05", "EDV", "BUY")
    text, recs = build_trades_context(2)
    assert len(recs) == 2
    assert recs[0]["날짜"] == "2026-07-05" and recs[0]["티커"] == "EDV"
    assert recs[1]["날짜"] == "2026-07-03"          # 최신순, N 제한
    assert "실체결 최신 2건" in text and "2026-07-01" not in text


def test_cash_and_auto_cash_excluded(temp_db):
    _add(temp_db, "2026-07-01", "CASH", "BUY")              # 현금 원장
    _add(temp_db, "2026-07-02", "QLD", "BUY", leg="AUTO_CASH")  # 자동 동기화
    _add(temp_db, "2026-07-03", "QLD", "BUY")
    text, recs = build_trades_context(10)
    assert len(recs) == 1 and recs[0]["티커"] == "QLD"
    assert "CASH" not in text


def test_dividend_tagged(temp_db):
    _add(temp_db, "2026-07-02", "KMLM", "BUY", leg="DIVIDEND",
         memo="[배당] KMLM 분배금")
    _, recs = build_trades_context(5)
    assert recs[0]["방향"] == "BUY [배당]"


def test_empty_trades_message(temp_db):
    text, recs = build_trades_context(10)
    assert recs == [] and "체결 이력 없음" in text


def test_memo_and_price_format(temp_db):
    _add(temp_db, "2026-07-05", "QLD", "SELL", qty=12, price=98.5,
         memo="컷로스 1차 집행")
    text, recs = build_trades_context(5)
    assert "12 @ $98.50" in text and "컷로스 1차 집행" in text
    assert recs[0]["단가"] == "$98.50"
