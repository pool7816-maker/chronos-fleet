# ══════════════════════════════════════════════════════════════════════
# tests/test_trade_grouping.py — F 거래·현금 그룹화 (불변식 3)
#
# 주식 거래 + 자동현금은 한 그룹으로 생성·수정·삭제.
#   · create_trade_group: 같은 group_id 원자 저장(3-leg 지원)
#   · delete_trade: 그룹 전체 삭제(같은 날 같은 금액 2건도 정확히 1그룹만)
#   · update_trade(ASSET): 짝 AUTO_CASH 재계산
#   · 레거시(group 없음) 삭제: 짝 자동현금 1건만(중복 다중삭제 방지)
# ══════════════════════════════════════════════════════════════════════

import database as db


def _legs(date_str, ticker, qty, price, amt_krw, with_cash=True):
    legs = [{"date": date_str, "ticker": ticker, "action": "BUY",
             "quantity": qty, "price": price, "amount_krw": amt_krw,
             "memo": "[INVEST]", "leg_type": "ASSET"}]
    if with_cash:
        legs.append({"date": date_str, "ticker": "CASH", "action": "SELL",
                     "quantity": qty * price, "price": 1.0, "amount_krw": amt_krw,
                     "memo": "[자동현금동기화]", "leg_type": "AUTO_CASH"})
    return legs


def _count(temp_db, where="", params=()):
    with temp_db.conn() as c:
        return c.execute(f"SELECT COUNT(*) FROM trades {where}", params).fetchone()[0]


def test_reconciliation_audit_leg_cannot_be_edited_or_deleted(temp_db):
    with temp_db.conn() as con:
        cur = con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,leg_type) "
            "VALUES('2026-08-09','CASH','BUY',0.07,1.0,NULL,'[잔고대사]',"
            "'RECONCILIATION')")
        trade_id = cur.lastrowid
    assert db.update_trade(
        trade_id, "2026-08-09", "BUY", "CASH", 1.0, 1.0, 0.0, "tamper") is False
    assert db.delete_trade(trade_id) is False
    assert _count(temp_db, "WHERE rowid=?", (trade_id,)) == 1


# ── create_trade_group: 원자 + 같은 group_id ─────────────────────
def test_create_group_shares_id(temp_db):
    with temp_db.conn() as c:
        gid = db.create_trade_group(c, _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000))
        c.commit()
    with temp_db.conn() as c:
        rows = c.execute("SELECT ticker, leg_type, trade_group_id FROM trades "
                         "WHERE trade_group_id=?", (gid,)).fetchall()
    assert len(rows) == 2
    assert {r[0] for r in rows} == {"QLD", "CASH"}
    assert {r[1] for r in rows} == {"ASSET", "AUTO_CASH"}
    assert all(r[2] == gid for r in rows)


def test_create_group_three_legs(temp_db):
    legs = _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000)
    legs.append({"date": "2026-06-19", "ticker": "CASH", "action": "BUY",
                 "quantity": 900.0, "price": 1.0, "amount_krw": 1_170_000,
                 "memo": "[현금]입금", "leg_type": "EXTERNAL_CASH"})
    with temp_db.conn() as c:
        gid = db.create_trade_group(c, legs)
        c.commit()
    assert _count(temp_db, "WHERE trade_group_id=?", (gid,)) == 3


# ── delete_trade: 그룹 전체 + 같은날/금액 2건 격리 ───────────────
def test_delete_group_removes_whole_group_only(temp_db):
    with temp_db.conn() as c:
        # 같은 날·같은 금액 2건(독립 그룹) — 레거시 버그(둘 다 삭제) 회귀 방지
        db.create_trade_group(c, _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000))
        db.create_trade_group(c, _legs("2026-06-19", "RSSB", 10, 90.0, 1_170_000))
        c.commit()
    assert _count(temp_db) == 4
    # QLD 자산행 rowid 로 삭제 → 그 그룹(QLD+자동현금)만 사라짐
    with temp_db.conn() as c:
        qld_rid = c.execute("SELECT rowid FROM trades WHERE ticker='QLD'").fetchone()[0]
    assert db.delete_trade(qld_rid) is True
    assert _count(temp_db) == 2                       # RSSB 그룹은 보존
    assert _count(temp_db, "WHERE ticker='RSSB'") == 1
    assert _count(temp_db, "WHERE ticker='QLD'") == 0


# ── update_trade(ASSET) → 짝 AUTO_CASH 재계산 ────────────────────
def test_update_asset_recomputes_autocash(temp_db):
    with temp_db.conn() as c:
        gid = db.create_trade_group(c, _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000))
        c.commit()
    with temp_db.conn() as c:
        rid = c.execute("SELECT rowid FROM trades WHERE ticker='QLD'").fetchone()[0]
    # 수량 10→20, 단가 90→100, 원화 갱신
    assert db.update_trade(rid, "2026-06-19", "BUY", "QLD", 20, 100.0,
                           2_600_000, "[INVEST] 증액") is True
    with temp_db.conn() as c:
        cash = c.execute("SELECT action, quantity, amount_krw FROM trades "
                         "WHERE trade_group_id=? AND leg_type='AUTO_CASH'",
                         (gid,)).fetchone()
    assert cash[0] == "SELL"                # BUY 자산 → 현금 SELL(차감)
    assert abs(cash[1] - 20 * 100.0) < 1e-6  # 수량 재계산 = qty×price
    assert abs(cash[2] - 2_600_000) < 1e-6   # 원화 재계산


def test_update_asset_preserves_original_fee_and_fx_in_autocash(temp_db):
    with temp_db.conn() as c:
        gid = db.create_trade_group(c, [
            {"date": "2026-06-19", "ticker": "QLD", "action": "BUY",
             "quantity": 10, "price": 90.0, "amount_krw": 1_170_000,
             "memo": "[INVEST]", "leg_type": "ASSET"},
            {"date": "2026-06-19", "ticker": "CASH", "action": "SELL",
             "quantity": 900.07, "price": 1.0, "amount_krw": 1_170_091,
             "memo": "[자동현금동기화]", "leg_type": "AUTO_CASH"},
        ])
        c.commit()
        rid = c.execute("SELECT rowid FROM trades WHERE ticker='QLD'").fetchone()[0]

    assert db.update_trade(
        rid, "2026-06-20", "BUY", "QLD", 20, 100.0,
        2_600_000, "[INVEST] 수정",
    ) is True
    with temp_db.conn() as c:
        cash = c.execute(
            "SELECT quantity, amount_krw FROM trades "
            "WHERE trade_group_id=? AND leg_type='AUTO_CASH'",
            (gid,),
        ).fetchone()
    assert abs(cash[0] - 2000.07) < 1e-8
    assert abs(cash[1] - 2_600_091) < 1e-6


# ── S4 레거시 삭제: 유일 후보만 삭제 / 모호(다수)면 자동현금 미삭제 ──────
def test_legacy_delete_unique_cash_pair(temp_db):
    with temp_db.conn() as c:
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                  "VALUES('2026-06-19','CASH','SELL',900,1.0,1170000,'[자동현금동기화]')")
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                  "VALUES('2026-06-19','QLD','BUY',10,90.0,1170000,'[INVEST]')")
        c.commit()
        qld_rid = c.execute("SELECT rowid FROM trades WHERE ticker='QLD'").fetchone()[0]
    assert db.delete_trade(qld_rid) is True
    assert _count(temp_db, "WHERE ticker='CASH'") == 0   # 유일 후보 → 삭제
    assert _count(temp_db, "WHERE ticker='QLD'") == 0


def test_legacy_delete_ambiguous_keeps_cash(temp_db):
    """S4: 같은 날·금액 자동현금 2건(모호) → 임의 삭제 금지(자산만 삭제)."""
    with temp_db.conn() as c:
        for _ in range(2):
            c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                      "VALUES('2026-06-19','CASH','SELL',900,1.0,1170000,'[자동현금동기화]')")
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                  "VALUES('2026-06-19','QLD','BUY',10,90.0,1170000,'[INVEST]')")
        c.commit()
        qld_rid = c.execute("SELECT rowid FROM trades WHERE ticker='QLD'").fetchone()[0]
    assert db.delete_trade(qld_rid) is True
    assert _count(temp_db, "WHERE ticker='CASH'") == 2   # 모호 → 현금 보존
    assert _count(temp_db, "WHERE ticker='QLD'") == 0


# ── 레거시 연결 스크립트: 유일 매칭만 연결, 모호는 보고 ──────────
def test_legacy_linker_links_unique_and_reports_ambiguous(temp_db):
    import link_legacy_cash as llc
    with temp_db.conn() as c:
        # 유일 매칭(QLD ↔ 자동현금 1건)
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                  "VALUES('2026-06-18','QLD','BUY',10,90,900000,'[INVEST]')")
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                  "VALUES('2026-06-18','CASH','SELL',900,1.0,900000,'[자동현금동기화]')")
        # 외부 입금
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                  "VALUES('2026-06-18','CASH','BUY',500,1.0,650000,'[현금] 입금')")
        # 모호(RSSB ↔ 같은 날·금액 자동현금 2건)
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                  "VALUES('2026-06-19','RSSB','BUY',5,80,400000,'[INVEST]')")
        for _ in range(2):
            c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo) "
                      "VALUES('2026-06-19','CASH','SELL',400,1.0,400000,'[자동현금동기화]')")
        c.commit()

    res = llc.link_legacy_cash(apply=True)
    assert res["linked_pairs"] == 1                  # QLD ↔ 자동현금 유일 매칭
    assert res["external_cash"] == 1                 # [현금] 입금
    assert len(res["ambiguous_unlinked"]) == 1       # RSSB 모호 → 보고만
    with temp_db.conn() as c:
        qld_leg = c.execute("SELECT leg_type FROM trades WHERE ticker='QLD'").fetchone()[0]
        rssb_leg = c.execute("SELECT leg_type FROM trades WHERE ticker='RSSB'").fetchone()[0]
        ext = c.execute("SELECT leg_type FROM trades WHERE memo LIKE '%[현금] 입금%'").fetchone()[0]
    assert qld_leg == "ASSET" and ext == "EXTERNAL_CASH"
    assert rssb_leg == "ASSET"                        # 자산엔 leg 부여(자체 그룹)


# ── S4 CRUD 위생: 없는 row / 잘못된 입력 / AUTO_CASH 1행 보장 ──────
def test_delete_nonexistent_returns_false(temp_db):
    assert db.delete_trade(999999) is False


def test_update_nonexistent_returns_false(temp_db):
    assert db.update_trade(999999, "2026-06-19", "BUY", "QLD", 1, 90.0, 1000, "x") is False


def test_update_rejects_invalid_input(temp_db):
    with temp_db.conn() as c:
        gid = db.create_trade_group(c, _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000))
        c.commit()
        rid = c.execute("SELECT rowid FROM trades WHERE ticker='QLD'").fetchone()[0]
    assert db.update_trade(rid, "2026-06-19", "DIVIDEND", "QLD", 10, 90.0, 1000, "x") is False  # 잘못된 action
    assert db.update_trade(rid, "2026-06-19", "BUY", "QLD", -5, 90.0, 1000, "x") is False        # 음수 수량
    assert db.update_trade(rid, "2026-06-19", "BUY", "QLD", 10, 0.0, 1000, "x") is False         # 0 가격
    # 원본 불변(거부됨)
    with temp_db.conn() as c:
        row = c.execute("SELECT action, quantity, price FROM trades WHERE rowid=?", (rid,)).fetchone()
    assert row == ("BUY", 10, 90.0)


def test_update_asset_recompute_requires_single_autocash(temp_db):
    """AUTO_CASH leg 가 2행이면(비정상) 현금 재계산 생략 — 임의 다중수정 금지."""
    with temp_db.conn() as c:
        gid = db.create_trade_group(c, _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000))
        # 같은 그룹에 AUTO_CASH 한 행 더 강제 삽입(비정상 상태 모사)
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,"
                  "trade_group_id,leg_type) VALUES('2026-06-19','CASH','SELL',900,1.0,"
                  "1170000,'[자동현금동기화]',?, 'AUTO_CASH')", (gid,))
        c.commit()
        rid = c.execute("SELECT rowid FROM trades WHERE ticker='QLD'").fetchone()[0]
    assert db.update_trade(rid, "2026-06-19", "BUY", "QLD", 20, 100.0, 2_600_000, "x") is True
    # AUTO_CASH 2행 모두 원래 수량(900) 유지 — 재계산 생략됨
    with temp_db.conn() as c:
        qtys = [r[0] for r in c.execute(
            "SELECT quantity FROM trades WHERE trade_group_id=? AND leg_type='AUTO_CASH'", (gid,)).fetchall()]
    assert all(abs(q - 900) < 1e-6 for q in qtys)
