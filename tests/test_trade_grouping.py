# ══════════════════════════════════════════════════════════════════════
# tests/test_trade_grouping.py — F 거래·현금 그룹화 (불변식 3)
#
# 주식 거래 + 자동현금은 한 그룹으로 생성·수정·삭제.
#   · create_trade_group: 같은 group_id 원자 저장(3-leg 지원)
#   · delete_trade: 그룹 전체 삭제(같은 날 같은 금액 2건도 정확히 1그룹만)
#   · update_trade(ASSET): 짝 AUTO_CASH/EXTERNAL_CASH 원자 재계산
#   · 레거시(group 없음) 삭제: 짝 자동현금 1건만(중복 다중삭제 방지)
# ══════════════════════════════════════════════════════════════════════

import pytest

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


@pytest.mark.parametrize(
    ("leg_index", "field", "bad"),
    [
        (0, "quantity", 0.0),
        (0, "quantity", -1.0),
        (0, "quantity", float("nan")),
        (0, "price", 0.0),
        (0, "price", float("inf")),
        (0, "amount_krw", -1.0),
        (0, "amount_krw", float("nan")),
    ],
)
def test_create_group_rejects_invalid_numeric_legs(
        temp_db, leg_index, field, bad):
    legs = _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000)
    legs[leg_index][field] = bad
    with temp_db.conn() as con:
        with pytest.raises(ValueError, match="finite|positive|non-negative"):
            db.create_trade_group(con, legs)
    assert _count(temp_db) == 0


@pytest.mark.parametrize(("field", "bad"), [
    ("ticker", "USD"),
    ("price", 2.0),
])
def test_create_group_enforces_cash_leg_ticker_and_unit_price(
        temp_db, field, bad):
    legs = _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000)
    legs[1][field] = bad
    with temp_db.conn() as con:
        with pytest.raises(ValueError, match="ticker=CASH and price=1.0"):
            db.create_trade_group(con, legs)
    assert _count(temp_db) == 0


def test_create_standalone_external_cash_enforces_cash_invariants(temp_db):
    leg = {
        "date": "2026-06-19", "ticker": "QLD", "action": "BUY",
        "quantity": 100.0, "price": 1.0, "amount_krw": 130_000,
        "memo": "invalid", "leg_type": "EXTERNAL_CASH",
    }
    with temp_db.conn() as con:
        with pytest.raises(ValueError, match="ticker=CASH and price=1.0"):
            db.create_trade_group(con, [leg])
    assert _count(temp_db) == 0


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


def test_linked_external_cash_cannot_delete_the_asset_group(temp_db):
    legs = _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000)
    legs.append({
        "date": "2026-06-19", "ticker": "CASH", "action": "BUY",
        "quantity": 900.0, "price": 1.0, "amount_krw": 1_170_000,
        "memo": "[현금]입금", "leg_type": "EXTERNAL_CASH",
    })
    with temp_db.conn() as con:
        gid = db.create_trade_group(con, legs)
        con.commit()
        external_id = con.execute(
            "SELECT rowid FROM trades "
            "WHERE trade_group_id=? AND leg_type='EXTERNAL_CASH'",
            (gid,),
        ).fetchone()[0]
        asset_id = con.execute(
            "SELECT rowid FROM trades "
            "WHERE trade_group_id=? AND leg_type='ASSET'",
            (gid,),
        ).fetchone()[0]

    assert db.delete_trade(external_id) is False
    assert _count(temp_db, "WHERE trade_group_id=?", (gid,)) == 3
    assert db.delete_trade(asset_id) is True
    assert _count(temp_db, "WHERE trade_group_id=?", (gid,)) == 0


def test_standalone_external_cash_remains_deletable(temp_db):
    with temp_db.conn() as con:
        gid = db.create_trade_group(con, [{
            "date": "2026-06-19", "ticker": "CASH", "action": "BUY",
            "quantity": 100.0, "price": 1.0, "amount_krw": 130_000,
            "memo": "[현금]입금", "leg_type": "EXTERNAL_CASH",
        }])
        con.commit()
        row_id = con.execute(
            "SELECT rowid FROM trades WHERE trade_group_id=?", (gid,)
        ).fetchone()[0]
    assert db.delete_trade(row_id) is True
    assert _count(temp_db) == 0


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


def test_update_sell_below_implied_fee_rolls_back_entire_group(temp_db):
    with temp_db.conn() as con:
        gid = db.create_trade_group(con, [
            {"date": "2026-06-19", "ticker": "QLD", "action": "SELL",
             "quantity": 10.0, "price": 100.0, "amount_krw": 1_300_000.0,
             "memo": "sale", "leg_type": "ASSET"},
            {"date": "2026-06-19", "ticker": "CASH", "action": "BUY",
             "quantity": 990.0, "price": 1.0, "amount_krw": 1_287_000.0,
             "memo": "cash after fee", "leg_type": "AUTO_CASH"},
        ])
        asset_id = con.execute(
            "SELECT rowid FROM trades WHERE trade_group_id=? AND leg_type='ASSET'",
            (gid,),
        ).fetchone()[0]
        before = con.execute(
            "SELECT leg_type,date,action,ticker,quantity,price,amount_krw,memo "
            "FROM trades WHERE trade_group_id=? ORDER BY rowid", (gid,),
        ).fetchall()

    # 기존 내재 수수료 10 USD보다 작은 총매도액(5 USD)은 현금 leg를
    # 양수로 만들 수 없으므로 자산 행까지 포함해 전체 수정이 취소되어야 한다.
    assert db.update_trade(
        asset_id, "2026-06-20", "SELL", "QLD", 0.05, 100.0,
        6_500.0, "too small",
    ) is False
    with temp_db.conn() as con:
        after = con.execute(
            "SELECT leg_type,date,action,ticker,quantity,price,amount_krw,memo "
            "FROM trades WHERE trade_group_id=? ORDER BY rowid", (gid,),
        ).fetchall()
    assert after == before


def test_update_three_leg_buy_keeps_deposit_and_autocash_coherent(temp_db):
    legs = _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000)
    legs.append({
        "date": "2026-06-19", "ticker": "CASH", "action": "BUY",
        "quantity": 900.0, "price": 1.0, "amount_krw": 1_170_000,
        "memo": "[현금]입금", "leg_type": "EXTERNAL_CASH",
    })
    with temp_db.conn() as con:
        gid = db.create_trade_group(con, legs)
        con.commit()
        asset_id = con.execute(
            "SELECT rowid FROM trades WHERE trade_group_id=? AND leg_type='ASSET'",
            (gid,),
        ).fetchone()[0]

    assert db.update_trade(
        asset_id, "2026-06-20", "BUY", "QQQM", 20, 100.0,
        2_600_000, "[INVEST] 증액",
    ) is True
    with temp_db.conn() as con:
        rows = con.execute(
            "SELECT leg_type,date,action,quantity,amount_krw FROM trades "
            "WHERE trade_group_id=? ORDER BY leg_type",
            (gid,),
        ).fetchall()
    by_type = {row[0]: row[1:] for row in rows}
    assert by_type["ASSET"][:2] == ("2026-06-20", "BUY")
    assert by_type["AUTO_CASH"][:2] == ("2026-06-20", "SELL")
    assert by_type["EXTERNAL_CASH"][:2] == ("2026-06-20", "BUY")
    assert by_type["AUTO_CASH"][2:] == by_type["EXTERNAL_CASH"][2:]


def test_update_three_leg_buy_to_sell_is_rejected_without_partial_change(temp_db):
    legs = _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000)
    legs.append({
        "date": "2026-06-19", "ticker": "CASH", "action": "BUY",
        "quantity": 900.0, "price": 1.0, "amount_krw": 1_170_000,
        "memo": "[현금]입금", "leg_type": "EXTERNAL_CASH",
    })
    with temp_db.conn() as con:
        gid = db.create_trade_group(con, legs)
        con.commit()
        asset_id = con.execute(
            "SELECT rowid FROM trades WHERE trade_group_id=? AND leg_type='ASSET'",
            (gid,),
        ).fetchone()[0]

    assert db.update_trade(
        asset_id, "2026-06-20", "SELL", "QLD", 10, 95.0,
        1_235_000, "[INVEST] 잘못된 방향 수정",
    ) is False
    with temp_db.conn() as con:
        rows = con.execute(
            "SELECT leg_type,date,action,quantity FROM trades "
            "WHERE trade_group_id=? ORDER BY leg_type",
            (gid,),
        ).fetchall()
    assert rows == [
        ("ASSET", "2026-06-19", "BUY", 10.0),
        ("AUTO_CASH", "2026-06-19", "SELL", 900.0),
        ("EXTERNAL_CASH", "2026-06-19", "BUY", 900.0),
    ]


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
    """AUTO_CASH leg가 2행이면 수정 전체를 거부해 부분 변경을 남기지 않는다."""
    with temp_db.conn() as c:
        gid = db.create_trade_group(c, _legs("2026-06-19", "QLD", 10, 90.0, 1_170_000))
        # 같은 그룹에 AUTO_CASH 한 행 더 강제 삽입(비정상 상태 모사)
        c.execute("INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,"
                  "trade_group_id,leg_type) VALUES('2026-06-19','CASH','SELL',900,1.0,"
                  "1170000,'[자동현금동기화]',?, 'AUTO_CASH')", (gid,))
        c.commit()
        rid = c.execute("SELECT rowid FROM trades WHERE ticker='QLD'").fetchone()[0]
    assert db.update_trade(
        rid, "2026-06-19", "BUY", "QLD", 20, 100.0, 2_600_000, "x") is False
    # 자산과 AUTO_CASH 모두 원래 값 유지.
    with temp_db.conn() as c:
        asset_qty = c.execute(
            "SELECT quantity FROM trades WHERE rowid=?", (rid,)).fetchone()[0]
        qtys = [r[0] for r in c.execute(
            "SELECT quantity FROM trades WHERE trade_group_id=? AND leg_type='AUTO_CASH'", (gid,)).fetchall()]
    assert asset_qty == 10
    assert all(abs(q - 900) < 1e-6 for q in qtys)


@pytest.mark.parametrize("bad_leg_type", [None, "LEGACY_ASSET"])
def test_grouped_unknown_leg_type_cannot_be_partially_updated(
        temp_db, bad_leg_type):
    gid = "legacy-partial-group"
    with temp_db.conn() as con:
        cur = con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,"
            "trade_group_id,leg_type) VALUES(?,?,?,?,?,?,?,?,?)",
            ("2026-06-19", "QLD", "BUY", 10.0, 90.0, 1_170_000,
             "legacy", gid, bad_leg_type),
        )
        asset_id = cur.lastrowid
        con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,"
            "trade_group_id,leg_type) VALUES(?,?,?,?,?,?,?,?,?)",
            ("2026-06-19", "CASH", "SELL", 900.0, 1.0, 1_170_000,
             "cash", gid, "AUTO_CASH"),
        )

    assert db.update_trade(
        asset_id, "2026-06-20", "BUY", "QLD", 20, 100.0,
        2_600_000, "changed",
    ) is False
    with temp_db.conn() as con:
        rows = con.execute(
            "SELECT ticker,date,quantity FROM trades "
            "WHERE trade_group_id=? ORDER BY rowid", (gid,)
        ).fetchall()
    assert rows == [
        ("QLD", "2026-06-19", 10.0),
        ("CASH", "2026-06-19", 900.0),
    ]


@pytest.mark.parametrize(
    ("ticker", "price"), [("QLD", 1.0), ("CASH", 2.0)],
)
def test_standalone_cash_event_cannot_be_edited_into_non_cash_leg(
    temp_db, ticker, price,
):
    with temp_db.conn() as con:
        gid = db.create_trade_group(con, [{
            "date": "2026-06-19", "ticker": "CASH", "action": "BUY",
            "quantity": 100.0, "price": 1.0, "amount_krw": 130_000.0,
            "memo": "deposit", "leg_type": "EXTERNAL_CASH",
        }])
        trade_id = con.execute(
            "SELECT rowid FROM trades WHERE trade_group_id=?", (gid,)
        ).fetchone()[0]

    assert db.update_trade(
        trade_id, "2026-06-19", "BUY", ticker, 100.0, price,
        130_000.0, "tampered",
    ) is False
    with temp_db.conn() as con:
        row = con.execute(
            "SELECT ticker,price,quantity FROM trades WHERE rowid=?", (trade_id,)
        ).fetchone()
    assert row == ("CASH", 1.0, 100.0)


def test_legacy_security_trade_cannot_be_retyped_as_cash(temp_db):
    with temp_db.conn() as con:
        cur = con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price,amount_krw) "
            "VALUES('2026-06-19','QLD','BUY',1.0,90.0,117000.0)"
        )
        trade_id = cur.lastrowid
    assert db.update_trade(
        trade_id, "2026-06-19", "BUY", "CASH", 1.0, 1.0,
        117000.0, "tampered",
    ) is False


@pytest.mark.parametrize(
    ("action", "ticker", "price"),
    [("SELL", "CASH", 1.0), ("BUY", "QLD", 1.0), ("BUY", "CASH", 2.0)],
)
def test_dividend_cash_leg_preserves_cash_and_income_direction(
    temp_db, action, ticker, price,
):
    with temp_db.conn() as con:
        cur = con.execute(
            "INSERT INTO trades(date,ticker,action,quantity,price,amount_krw,memo,leg_type) "
            "VALUES('2026-06-19','CASH','BUY',100.0,1.0,130000.0,'[배당] QLD','DIVIDEND')"
        )
        trade_id = cur.lastrowid

    assert db.update_trade(
        trade_id, "2026-06-19", action, ticker, 100.0, price,
        130000.0, "tampered",
    ) is False
    with temp_db.conn() as con:
        row = con.execute(
            "SELECT action,ticker,price,quantity FROM trades WHERE rowid=?",
            (trade_id,),
        ).fetchone()
    assert row == ("BUY", "CASH", 1.0, 100.0)


def test_cash_ledger_reconciliation_uses_locked_current_balance(temp_db):
    today = db.kst_today().isoformat()
    with temp_db.conn() as con:
        db.create_trade_group(con, [{
            "date": today, "ticker": "CASH", "action": "BUY",
            "quantity": 100.0, "price": 1.0, "amount_krw": 130_000.0,
            "memo": "initial", "leg_type": "EXTERNAL_CASH",
        }])
    # 화면이 100을 읽은 직후 다른 탭이 25를 더 기록한 상황을 모사한다.
    with temp_db.conn() as con:
        db.create_trade_group(con, [{
            "date": today, "ticker": "CASH", "action": "BUY",
            "quantity": 25.0, "price": 1.0, "amount_krw": 32_500.0,
            "memo": "concurrent", "leg_type": "EXTERNAL_CASH",
        }])

    result = db.reconcile_cash_ledger_balance(
        today, target_cash_usd=110.0, fx_rate=1300.0, memo="test")

    assert result["ledger_before_usd"] == 125.0
    assert result["ledger_adjustment_usd"] == -15.0
    assert result["ledger_after_usd"] == 110.0
    with temp_db.conn() as con:
        balance = con.execute(
            "SELECT SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END) "
            "FROM trades WHERE ticker='CASH' AND date<=?", (today,),
        ).fetchone()[0]
        adjustment = con.execute(
            "SELECT action,quantity,leg_type FROM trades "
            "WHERE trade_group_id=?", (result["trade_group_id"],),
        ).fetchone()
    assert balance == 110.0
    assert adjustment == ("SELL", 15.0, "RECONCILIATION")
