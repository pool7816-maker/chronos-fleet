# ══════════════════════════════════════════════════════════════════════
# tests/test_market_review_latest.py — 일지 로더 '최신값' 보장
#
# 같은 기간에 파일이 여러 개(.txt/.docx·수정본·Drive 충돌사본)면 find_*[0] 이
# 가장 최근 수정본을 읽어야 한다(AI 컨텍스트가 옛 버전 안 읽도록). _candidate_files
# 가 mtime 내림차순으로 정렬되는지 검증. G드라이브 무관(tmp_path).
# ══════════════════════════════════════════════════════════════════════

import os
import time

from analyzers import market_review_reader as mr


def test_candidate_files_latest_mtime_first(tmp_path):
    base = "2026년 5월 월간리뷰"
    old = tmp_path / "2026년 5월 월간리뷰.txt"
    new = tmp_path / "2026년 5월 월간리뷰 (수정).docx"   # 같은 base + 수정 사본
    old.write_text("old", encoding="utf-8")
    new.write_text("new", encoding="utf-8")
    t = time.time()
    os.utime(str(old), (t - 5000, t - 5000))            # old 가 오래된 mtime
    os.utime(str(new), (t, t))                          # new 가 최신

    cands = mr._candidate_files(str(tmp_path), base)
    assert len(cands) == 2
    assert cands[0].endswith("(수정).docx")             # 최신 수정본이 [0]


def test_candidate_files_ignores_temp_and_nonmatch(tmp_path):
    (tmp_path / "~$2026년 5월 월간리뷰.docx").write_text("tmp", encoding="utf-8")
    (tmp_path / "다른 파일.txt").write_text("x", encoding="utf-8")
    (tmp_path / "2026년 5월 월간리뷰.txt").write_text("real", encoding="utf-8")
    cands = mr._candidate_files(str(tmp_path), "2026년 5월 월간리뷰")
    assert len(cands) == 1 and cands[0].endswith("월간리뷰.txt")  # ~$ 임시·비매칭 제외


def test_candidate_files_empty_when_no_folder(tmp_path):
    assert mr._candidate_files(str(tmp_path / "없는폴더"), "x") == []
