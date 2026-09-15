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


# ── v2026.07.09: 분기 리뷰 월 폴더 탐색 (독스트링-코드 불일치 수정 핀) ──

def test_quarterly_found_in_month_folder(tmp_path, monkeypatch):
    """분기말 월 폴더(YYYY.MM)에 넣은 분기 리뷰도 찾아야 한다."""
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", str(tmp_path))
    mdir = tmp_path / "2026.07"
    mdir.mkdir()
    (mdir / "2026년 2분기리뷰.txt").write_text("Q2 회고", encoding="utf-8")
    rv = mr.find_quarterly_review(2026, 2)
    assert rv is not None and rv["content"] == "Q2 회고"
    assert rv["quarter"] == 2
    # list_recent_quarterlies 도 같은 경로로 발견
    assert mr.list_recent_quarterlies(n=1) == [(2026, 2)]


def test_quarterly_latest_revision_overrides_folder_priority(tmp_path, monkeypatch):
    """Phase 102: 폴더 우선순위보다 동일 기간의 최신 수정본을 우선한다."""
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", str(tmp_path))
    (tmp_path / "2026년 2분기리뷰.txt").write_text("root본", encoding="utf-8")
    mdir = tmp_path / "2026.06"
    mdir.mkdir()
    (mdir / "2026년 2분기리뷰.txt").write_text("월폴더본", encoding="utf-8")
    os.utime(tmp_path / "2026년 2분기리뷰.txt", (100, 100))
    os.utime(mdir / "2026년 2분기리뷰.txt", (200, 200))
    rv = mr.find_quarterly_review(2026, 2)
    assert rv is not None and rv["content"] == "월폴더본"
    os.utime(tmp_path / "2026년 2분기리뷰.txt", (300, 300))
    rv = mr.find_quarterly_review(2026, 2)
    assert rv is not None and rv["content"] == "root본"


def test_quarterly_none_when_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", str(tmp_path))
    (tmp_path / "2026.07").mkdir()
    assert mr.find_quarterly_review(2026, 3) is None


# ── v2026.07.09b: 연도 폴더 배치 (사령관 드라이브 재편 실측 재현) ──
# 실측 구조: ROOT/2026/2026.07/… + ROOT/2026/2026년_2분기_분기리뷰.md

def _seed_new_layout(tmp_path):
    y = tmp_path / "2026"
    m = y / "2026.07"
    m.mkdir(parents=True)
    (m / "2026년 7월 1주차.txt").write_text("주간 W1", encoding="utf-8")
    (m / "2026년_7월_월간리뷰.txt").write_text("월간 7월", encoding="utf-8")
    (y / "2026년_2분기_분기리뷰.md").write_text("코요리 Q2", encoding="utf-8")
    (tmp_path / "00. 시장 분석 폼").mkdir()          # 비연도 폴더 무시 확인
    return tmp_path


def test_year_layer_layout_discovery(tmp_path, monkeypatch):
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", str(_seed_new_layout(tmp_path)))
    assert mr.list_available_years() == [2026]
    assert mr.list_available_weeklies(2026, 7) == [1]
    wv = mr.find_weekly_review_by_month(2026, 7, 1)
    assert wv and wv["content"] == "주간 W1"
    mv = mr.find_monthly_review(2026, 7)
    assert mv and mv["content"] == "월간 7월"
    assert mr.list_recent_weeklies(n=2) == [(2026, 7, 1)]


def test_quarterly_in_year_folder_actual_filename(tmp_path, monkeypatch):
    """실사용 파일명(YYYY년_N분기_분기리뷰.md) + 연도 폴더 위치 발견."""
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", str(_seed_new_layout(tmp_path)))
    rv = mr.find_quarterly_review(2026, 2)
    assert rv is not None and rv["content"] == "코요리 Q2"
    assert mr.list_recent_quarterlies(n=1) == [(2026, 2)]


def test_legacy_root_layout_still_works(tmp_path, monkeypatch):
    """구 배치(루트 직속 YYYY.MM) 병행 지원 — 과거 이력 회귀 방지."""
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", str(tmp_path))
    m = tmp_path / "2026.05"
    m.mkdir()
    (m / "2026년 5월 3주차.txt").write_text("구배치 W3", encoding="utf-8")
    assert mr.list_available_years() == [2026]
    wv = mr.find_weekly_review_by_month(2026, 5, 3)
    assert wv and wv["content"] == "구배치 W3"


# ── v2026.07.12: 언더스코어 파일명 (7월부터 '_' 명명 전환 실측) ──

def test_underscore_weekly_and_daily_names(tmp_path, monkeypatch):
    """2026년_7월_2주차.md 처럼 '_' 구분 파일명도 목록·읽기 모두 인식."""
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", str(tmp_path))
    m = tmp_path / "2026" / "2026.07"
    (m / "2주차").mkdir(parents=True)
    (m / "2026년_7월_1주차.md").write_text("W1 언더스코어", encoding="utf-8")
    (m / "2026년_7월_2주차.md").write_text("W2 언더스코어", encoding="utf-8")
    (m / "2주차" / "2026년_7월_10일.md").write_text("D10", encoding="utf-8")

    assert mr.list_available_weeklies(2026, 7) == [1, 2]
    assert mr.list_recent_weeklies(n=1) == [(2026, 7, 2)]   # 최신이 [0]
    wv = mr.find_weekly_review_by_month(2026, 7, 2)
    assert wv and wv["content"] == "W2 언더스코어"
    from datetime import date as _d
    assert _d(2026, 7, 10) in mr.list_available_dailies(2026, 7)
    dv = mr.find_daily_review(_d(2026, 7, 10))
    assert dv and dv["content"] == "D10"


# ── v2026.07.12: 절단 방식 — 머리+꼬리 보존 (결론부 유실 방지) ──

def test_clip_under_cap_lossless():
    assert mr.clip_text_preserve_tail("짧은 리뷰", 100) == "짧은 리뷰"


def test_clip_over_cap_preserves_head_and_tail():
    text = ("서두판정" + "중" * 30_000 + "말미결론")
    out = mr.clip_text_preserve_tail(text, 1_000)
    assert out.startswith("서두판정")          # 머리 보존
    assert out.endswith("말미결론")            # 결론부(꼬리) 보존 — 기존엔 유실
    assert "중간" in out and "생략" in out     # 생략 고지 마커
    # 본문 보존량 = cap (마커 제외) — 앞 60% + 뒤 40%
    assert out.index("생략") < len(out) * 0.8


def test_clip_ratio_split():
    text = "A" * 600 + "B" * 9_000 + "C" * 400
    out = mr.clip_text_preserve_tail(text, 1_000, head_ratio=0.6)
    assert out[:600] == "A" * 600              # 앞 60% = A 구간 그대로
    assert out[-400:] == "C" * 400             # 뒤 40% = C 구간 그대로


# ── v2026.07.09: 늦은 마운트 자기 치유 (Streamlit 이 드라이브보다 먼저 뜸) ──

def test_is_available_self_heals_late_mount(tmp_path, monkeypatch):
    """모듈 로드 시 미연결(None)이어도 is_available() 호출 시 재탐색."""
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", None)
    monkeypatch.setattr(mr, "_find_market_review_root", lambda: str(tmp_path))
    assert mr.is_available() is True
    assert mr.MARKET_REVIEW_ROOT == str(tmp_path)   # 이후 find_* 도 치유된 ROOT 사용


def test_is_available_false_when_truly_unmounted(monkeypatch):
    monkeypatch.setattr(mr, "MARKET_REVIEW_ROOT", None)
    monkeypatch.setattr(mr, "_find_market_review_root", lambda: None)
    assert mr.is_available() is False
