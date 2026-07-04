# ══════════════════════════════════════════════════════════════════════
# tests/test_db_integrity.py — P25-Q1 DB 무결성 감시 3종
#
# ① PRAGMA quick_check (부패 적발) ② 기록자 스탬프 교차 (멀티 PC Drive
# 포크 조기 적발) ③ 저널 잔존물. _writer_stamp_verdict 는 순수 함수로 직접,
# check_db_integrity 는 _counts 증가분으로 검증.
# ══════════════════════════════════════════════════════════════════════

import json
import os
import sqlite3
from datetime import datetime, timedelta

import health_check as hc
from database import record_writer_stamp, writer_stamp_path


_NOW = datetime(2026, 7, 4, 10, 0, 0)


def _stamp(host, minutes_ago):
    return {"hostname": host,
            "written_at": (_NOW - timedelta(minutes=minutes_ago))
            .strftime("%Y-%m-%d %H:%M:%S")}


def _run_counts(fn, *args):
    """health_check 전역 _counts 의 증가분만 반환."""
    before = dict(hc._counts)
    fn(*args)
    return {k: hc._counts[k] - before[k] for k in before}


# ── _writer_stamp_verdict (순수 함수) ────────────────────────────────

def test_verdict_no_stamp_ok():
    level, _ = hc._writer_stamp_verdict(None, _NOW, "DESKTOP", 30)
    assert level == "ok"


def test_verdict_same_host_ok():
    level, _ = hc._writer_stamp_verdict(_stamp("DESKTOP", 5), _NOW, "DESKTOP", 30)
    assert level == "ok"


def test_verdict_other_host_recent_warn():
    """다른 PC 가 10분 전 기록 → 동기화 미완 가능성 [WARN]."""
    level, msg = hc._writer_stamp_verdict(_stamp("LAPTOP", 10), _NOW, "DESKTOP", 30)
    assert level == "warn"
    assert "LAPTOP" in msg


def test_verdict_other_host_old_ok():
    """다른 PC 지만 3시간 전 → 동기화 여유 충분 [OK]."""
    level, _ = hc._writer_stamp_verdict(_stamp("LAPTOP", 180), _NOW, "DESKTOP", 30)
    assert level == "ok"


def test_verdict_future_timestamp_warn():
    """미래 시각(시계 왜곡/방금 기록) → 보수적으로 [WARN]."""
    level, _ = hc._writer_stamp_verdict(_stamp("LAPTOP", -20), _NOW, "DESKTOP", 30)
    assert level == "warn"


def test_verdict_bad_timestamp_warn():
    bad = {"hostname": "LAPTOP", "written_at": "언젠가"}
    level, _ = hc._writer_stamp_verdict(bad, _NOW, "DESKTOP", 30)
    assert level == "warn"


# ── check_db_integrity (파일 기반) ───────────────────────────────────

def _make_db(tmp_path, name="x.db"):
    p = str(tmp_path / name)
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE t (a INTEGER)")
    con.commit()
    con.close()
    return p


def test_integrity_healthy_db(tmp_path):
    """정상 DB + 스탬프 없음 + 저널 없음 → FAIL 0."""
    diff = _run_counts(hc.check_db_integrity, _make_db(tmp_path))
    assert diff["FAIL"] == 0
    assert diff["OK"] >= 3        # quick_check + 스탬프없음 + 저널없음


def test_integrity_corrupt_db(tmp_path):
    """SQLite 헤더 파손 → quick_check 경로에서 [FAIL]."""
    p = str(tmp_path / "bad.db")
    with open(p, "wb") as f:
        f.write(b"NOT A SQLITE FILE" * 100)
    diff = _run_counts(hc.check_db_integrity, p)
    assert diff["FAIL"] >= 1


def test_integrity_journal_residue(tmp_path):
    """-journal 잔존물 → [WARN]."""
    p = _make_db(tmp_path)
    open(p + "-journal", "wb").close()
    diff = _run_counts(hc.check_db_integrity, p)
    assert diff["WARN"] >= 1


def test_integrity_missing_db():
    diff = _run_counts(hc.check_db_integrity, "/no/such/chronos.db")
    assert diff["WARN"] >= 1 and diff["FAIL"] == 0


# ── record_writer_stamp ──────────────────────────────────────────────

def test_record_writer_stamp_roundtrip(tmp_path):
    """스탬프 기록 → hostname/written_at/db_size 필드 존재 + 원자적 교체."""
    p = _make_db(tmp_path)
    record_writer_stamp(p)
    spath = writer_stamp_path(p)
    assert os.path.exists(spath)
    assert not os.path.exists(spath + ".tmp")      # tmp 잔존 없음
    with open(spath, encoding="utf-8") as f:
        stamp = json.load(f)
    assert stamp["hostname"]
    assert stamp["db_size"] and stamp["db_size"] > 0
    datetime.strptime(stamp["written_at"], "%Y-%m-%d %H:%M:%S")  # 파싱 가능


def test_stamp_then_verdict_integration(tmp_path):
    """기록 직후 같은 호스트 판정 = ok (배선 정합)."""
    import socket
    p = _make_db(tmp_path)
    record_writer_stamp(p)
    with open(writer_stamp_path(p), encoding="utf-8") as f:
        stamp = json.load(f)
    level, _ = hc._writer_stamp_verdict(
        stamp, datetime.now(), socket.gethostname(), 30)
    assert level == "ok"
