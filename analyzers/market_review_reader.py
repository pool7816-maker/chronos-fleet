# ══════════════════════════════════════════════════════════════════════
# analyzers/market_review_reader.py
#
# 크로노스 함대 — 사령관 시장 분석 폴더 read-only 로더
#
# 목적:
#   사용자가 G 드라이브에 직접 작성한 일별/주간/월간/분기 리뷰를
#   파일로 저장된 그대로 시스템에 가져와 표시·AI 컨텍스트 주입.
#
# 구조 (G:/내 드라이브/시장 상황 분석/):
#   00. 시장 분석 폼/          (양식)
#   YYYY/                      연도 폴더 (v2026.07.09 사령관 드라이브 재편)
#     YYYY년_N분기_분기리뷰.md      (분기 리뷰 — 연도 폴더 직속)
#     YYYY.MM/                 월별 폴더
#       YYYY년 M월 N주차.txt|docx    (주간 리뷰)
#       YYYY년_M월_월간리뷰.docx     (월간 리뷰)
#       N 주차/                       (일별 리뷰 폴더)
#         YYYY년 M월 DD일.txt|docx
#   (구 배치 — 루트 직속 YYYY.MM — 도 병행 지원)
#
# 멀티 PC 호환:
#   Windows G/H/I 드라이브 + macOS Cloud Storage + Linux WSL 자동 탐색.
#   미연결 시 graceful skip (find_* 함수 None 반환).
#
# 인코딩:
#   .txt 는 UTF-8 우선, 실패 시 CP949 fallback.
#   .docx 는 zipfile + xml.etree (의존성 없음).
#
# 사용:
#   from analyzers.market_review_reader import (
#       find_daily_review, find_weekly_review,
#       find_monthly_review, find_quarterly_review,
#       MARKET_REVIEW_ROOT,
#   )
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations
import os
import glob
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from typing import Optional


# ──────────────────────────────────────────────────────────────────────
# 멀티 PC 폴더 자동 탐색
# ──────────────────────────────────────────────────────────────────────

def _find_market_review_root() -> Optional[str]:
    """
    OS·드라이브 다양성 대응 — 시장 상황 분석 폴더 자동 탐색.

    Returns:
        절대 경로 str 또는 None (미연결).
    """
    from host_config import configured
    installed = configured("research_root", "CHRONOS_RESEARCH_ROOT")
    if installed:
        return installed if os.path.isdir(installed) else None
    candidates = [
        # Windows — Google Drive 기본
        r"G:\내 드라이브\시장 상황 분석",
        r"G:\My Drive\시장 상황 분석",
        r"H:\내 드라이브\시장 상황 분석",
        r"H:\My Drive\시장 상황 분석",
        r"I:\내 드라이브\시장 상황 분석",
        r"I:\My Drive\시장 상황 분석",
        r"J:\내 드라이브\시장 상황 분석",
        r"J:\My Drive\시장 상황 분석",
    ]

    # macOS — Cloud Storage 경로 (사용자 ID 다양)
    home = os.path.expanduser("~")
    mac_patterns = [
        os.path.join(home, "Library", "CloudStorage",
                     "GoogleDrive-*", "My Drive", "시장 상황 분석"),
        os.path.join(home, "Library", "CloudStorage",
                     "GoogleDrive-*", "내 드라이브", "시장 상황 분석"),
        os.path.join(home, "Google Drive", "My Drive", "시장 상황 분석"),
        os.path.join(home, "Google Drive", "내 드라이브", "시장 상황 분석"),
    ]

    # Linux/WSL
    linux_paths = [
        "/mnt/g/내 드라이브/시장 상황 분석",
        "/mnt/g/My Drive/시장 상황 분석",
        "/mnt/h/내 드라이브/시장 상황 분석",
        "/mnt/h/My Drive/시장 상황 분석",
    ]

    # 1) Windows + Linux 정확 매칭
    for p in candidates + linux_paths:
        if os.path.isdir(p):
            return p

    # 2) macOS glob 매칭
    for pat in mac_patterns:
        for match in glob.glob(pat):
            if os.path.isdir(match):
                return match

    return None


# 모듈 로드 시 1회 탐색 (캐시)
MARKET_REVIEW_ROOT: Optional[str] = _find_market_review_root()


def is_available() -> bool:
    """폴더 연결 여부 확인.

    v2026.07.09: ROOT 가 None 이면 매 호출 재탐색(자기 치유) — Streamlit 이
    Google Drive 마운트보다 먼저 뜨면 모듈 로드 시 1회 캐시가 프로세스
    수명 내내 '미연결'로 남던 문제. 성공 후에는 기존 캐시 유지.
    """
    global MARKET_REVIEW_ROOT
    if MARKET_REVIEW_ROOT is None:
        MARKET_REVIEW_ROOT = _find_market_review_root()
    return MARKET_REVIEW_ROOT is not None


def refresh_root() -> Optional[str]:
    """드라이브 동적 변경 시 재탐색."""
    global MARKET_REVIEW_ROOT
    MARKET_REVIEW_ROOT = _find_market_review_root()
    return MARKET_REVIEW_ROOT


# ──────────────────────────────────────────────────────────────────────
# 파일 read 헬퍼
# ──────────────────────────────────────────────────────────────────────

def _read_text_file(path: str) -> Optional[str]:
    """txt 파일 읽기 — UTF-8 → CP949 fallback."""
    if not os.path.isfile(path):
        return None
    for enc in ("utf-8", "utf-8-sig", "cp949", "euc-kr"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read()
        except (UnicodeDecodeError, UnicodeError):
            continue
        except Exception:
            return None
    return None


def _read_docx_file(path: str) -> Optional[str]:
    """
    .docx 텍스트 추출 — zipfile + XML 파싱 (의존성 X).

    Word .docx 는 zip 안 word/document.xml 에 본문이 있고,
    텍스트 노드는 <w:t> 엘리먼트 안에 들어있다.
    """
    if not os.path.isfile(path):
        return None
    try:
        with zipfile.ZipFile(path) as z:
            with z.open("word/document.xml") as f:
                tree = ET.parse(f)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        # <w:t> 본문 텍스트 + <w:tab/> 탭 + <w:br/> 줄바꿈 처리
        paragraphs = []
        for para in tree.iter("{%s}p" % ns["w"]):
            texts = []
            for elt in para.iter():
                tag = elt.tag.split("}", 1)[-1]
                if tag == "t" and elt.text:
                    texts.append(elt.text)
                elif tag == "tab":
                    texts.append("\t")
                elif tag == "br":
                    texts.append("\n")
            paragraphs.append("".join(texts))
        return "\n".join(paragraphs)
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        return None
    except Exception:
        return None


def _read_any(path: str) -> Optional[str]:
    """확장자 자동 분기."""
    if not path:
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md"):
        return _read_text_file(path)
    if ext == ".docx":
        return _read_docx_file(path)
    return None


def _file_meta(path: str) -> dict:
    """파일 메타 정보."""
    if not os.path.isfile(path):
        return {"path": path, "exists": False}
    try:
        stat = os.stat(path)
        return {
            "path":     path,
            "exists":   True,
            "size":     stat.st_size,
            "mtime":    stat.st_mtime,
            "ext":      os.path.splitext(path)[1].lower(),
            "basename": os.path.basename(path),
        }
    except Exception:
        return {"path": path, "exists": False}


# ──────────────────────────────────────────────────────────────────────
# 일별/주간/월간 리뷰 매칭
# ──────────────────────────────────────────────────────────────────────

def _month_folder(year: int, month: int) -> Optional[str]:
    """월 폴더(YYYY.MM) 경로 해석 — 두 배치 지원.

    v2026.07.09 사령관 드라이브 재편: 월 폴더가 연도 폴더(YYYY/) 하위로 이동.
      ① {ROOT}/{YYYY}/{YYYY.MM}  (신 — 연도 폴더 하위, 우선)
      ② {ROOT}/{YYYY.MM}         (구 — 루트 직속, 과거 이력 호환)
    """
    if not MARKET_REVIEW_ROOT:
        return None
    name = f"{year}.{month:02d}"
    for p in (os.path.join(MARKET_REVIEW_ROOT, str(year), name),
              os.path.join(MARKET_REVIEW_ROOT, name)):
        if os.path.isdir(p):
            return p
    return None


def _candidate_files(folder: str, base_name: str) -> list[str]:
    """
    folder 안에서 base_name 으로 시작하는 .txt 또는 .docx 파일 후보.
    공백/언더스코어 차이 + 대소문자 무시.
    """
    if not os.path.isdir(folder):
        return []
    out = []
    base_norm = base_name.replace(" ", "").replace("_", "").lower()
    for f in os.listdir(folder):
        if f.startswith("~$") or "방송" in f:  # 방송은 별도 명시 조회만 허용
            continue
        ext = os.path.splitext(f)[1].lower()
        if ext not in (".txt", ".docx", ".md"):
            continue
        f_norm = os.path.splitext(f)[0].replace(" ", "").replace("_", "").lower()
        if base_norm in f_norm:
            out.append(os.path.join(folder, f))
    # v2026.06.27: 같은 기간에 여러 파일(.txt/.docx·수정본·Drive 충돌사본)이 있어도
    # find_*[0] 이 **가장 최근 수정본**을 읽도록 mtime 내림차순 정렬(최신값 보장).
    def _mtime(p):
        try:
            return os.path.getmtime(p)
        except OSError:
            return 0.0
    out.sort(key=_mtime, reverse=True)
    return out


def find_daily_review(d: date) -> Optional[dict]:
    """
    일별 리뷰 탐색.

    경로 패턴: {ROOT}/{YYYY.MM}/{N 주차}/{YYYY년 M월 DD일.txt|docx}

    Args:
        d : 대상 날짜 (date 객체)

    Returns:
        {
          "date": "YYYY-MM-DD",
          "path": str,
          "content": str,
          "ext": ".txt" | ".docx",
          "size": int,
        }
        또는 None (없거나 G드라이브 미연결).
    """
    if not MARKET_REVIEW_ROOT:
        return None

    month_folder = _month_folder(d.year, d.month)
    if not month_folder:
        return None

    # base name (주간 폴더 이름은 'N 주차' 형태이고 어느 주차인지 모르므로 모두 검색)
    base_name = f"{d.year}년 {d.month}월 {d.day:02d}일"
    base_alt = f"{d.year}년 {d.month}월 {d.day}일"  # day 1자리 ('일' 앞)
    found_path = None

    # 모든 N 주차 폴더 순회
    try:
        subdirs = [s for s in os.listdir(month_folder)
                   if os.path.isdir(os.path.join(month_folder, s))
                   and "주차" in s]
    except Exception:
        subdirs = []

    for subdir in subdirs:
        cand_dir = os.path.join(month_folder, subdir)
        for base in (base_name, base_alt):
            files = _candidate_files(cand_dir, base)
            # 같은 날짜의 방송 요약은 시장 분석 원문을 대체하지 않는다.
            files = [p for p in files if "방송" not in os.path.basename(p)]
            if files:
                found_path = files[0]
                break
        if found_path:
            break

    # 주차 폴더 미사용 케이스: 월 폴더 직속에 일별 파일
    if not found_path:
        for base in (base_name, base_alt):
            files = _candidate_files(month_folder, base)
            files = [p for p in files if "방송" not in os.path.basename(p)]
            if files:
                found_path = files[0]
                break

    if not found_path:
        return None

    content = _read_any(found_path)
    if content is None:
        return None

    meta = _file_meta(found_path)
    return {
        "date":    d.isoformat(),
        "path":    found_path,
        "content": content,
        "ext":     meta.get("ext"),
        "size":    meta.get("size"),
    }


def _iso_week_to_kor_week(d: date) -> int:
    """
    ISO 주차 → 한글 폴더 'N 주차' 매핑.

    사용자 폴더 명명은 한 달 안에서 자체 1~5주차로 매겨짐:
      그 달 1일이 속한 주가 1주차 (월요일이 그 달이든 아니든).

    여기서 d.day 기준으로 단순 추정:
      day 1~7 → 1주차
      day 8~14 → 2주차
      ...
    하지만 실제 폴더는 토/일 기준이 다를 수 있어 정확하지 않음.
    → 호출 측에서 1~6주차 모두 시도 권장.
    """
    return (d.day - 1) // 7 + 1


def find_weekly_review(year: int, kor_week: int) -> Optional[dict]:
    """
    주간 리뷰 탐색.

    경로 패턴: {ROOT}/{YYYY.MM}/{YYYY년 M월 N주차.txt|docx}

    주의: 사용자 폴더 명명은 ISO 주차가 아닌 '월 내 1~5주차'.
    호출 측에서 month 정보와 함께 사용.

    Args:
        year     : 연도
        kor_week : 월 내 주차 (1~6)

    Returns:
        find_daily_review 와 동일 dict 형식.
    """
    if not MARKET_REVIEW_ROOT:
        return None

    # year만으론 월을 알 수 없음 → 사용자 폴더 명명 한정
    # 모든 월 폴더 순회 (year 일치)
    found = None
    for m in range(1, 13):
        month_folder = _month_folder(year, m)
        if not month_folder:
            continue
        # 주간 파일 명: "YYYY년 M월 N주차.txt|docx"
        base = f"{year}년 {m}월 {kor_week}주차"
        files = _candidate_files(month_folder, base)
        if files:
            found = (files[0], m)
            break

    if not found:
        return None

    path, month = found
    content = _read_any(path)
    if content is None:
        return None

    meta = _file_meta(path)
    return {
        "year":     year,
        "month":    month,
        "kor_week": kor_week,
        "path":     path,
        "content":  content,
        "ext":      meta.get("ext"),
        "size":     meta.get("size"),
    }


def find_weekly_review_by_month(year: int, month: int,
                                 kor_week: int) -> Optional[dict]:
    """
    주간 리뷰 탐색 (월 명시 — 정확 매칭).

    Returns: find_weekly_review 와 동일 형식.
    """
    if not MARKET_REVIEW_ROOT:
        return None
    month_folder = _month_folder(year, month)
    if not month_folder:
        return None
    base = f"{year}년 {month}월 {kor_week}주차"
    files = _candidate_files(month_folder, base)
    if not files:
        return None
    path = files[0]
    content = _read_any(path)
    if content is None:
        return None
    meta = _file_meta(path)
    return {
        "year":     year,
        "month":    month,
        "kor_week": kor_week,
        "path":     path,
        "content":  content,
        "ext":      meta.get("ext"),
        "size":     meta.get("size"),
    }


def _monthly_review_candidates(year: int, month: int) -> list[str]:
    """목록 탐색은 원문을 읽지 않는다."""
    folder = _month_folder(year, month)
    return _candidate_files(folder, "월간리뷰") if folder else []


def find_monthly_review(year: int, month: int) -> Optional[dict]:
    """
    월간 리뷰 탐색.

    경로 패턴:
      {ROOT}/{YYYY.MM}/{YYYY년_M월_월간리뷰.txt|docx}
      {ROOT}/{YYYY.MM}/{YYYY년 M월 월간리뷰.txt|docx}  (공백 변형)

    Returns:
        find_daily_review 와 동일 형식.
    """
    if not MARKET_REVIEW_ROOT:
        return None
    month_folder = _month_folder(year, month)
    if not month_folder:
        return None

    files = _monthly_review_candidates(year, month)
    if files:
        path = files[0]
        content = _read_any(path)
        if content is not None:
            meta = _file_meta(path)
            return {"year": year, "month": month, "path": path,
                    "content": content, "ext": meta.get("ext"), "size": meta.get("size")}
    return None


def _quarterly_review_candidates(year: int, quarter: int) -> list[str]:
    """
    분기 리뷰 탐색 (선택 기능 — 사용자가 작성 시).

    경로 후보:
      {ROOT}/{YYYY.MM}/{YYYY년 Q분기리뷰.txt|docx}
      {ROOT}/{YYYY년 Q분기리뷰.txt|docx} (root 직속)

    Returns: 원문을 읽지 않은 경로 목록, 모든 지원 배치에서 수정시각 내림차순.
    """
    if not MARKET_REVIEW_ROOT:
        return []
    bases = [
        f"{year}년 {quarter}분기리뷰",
        f"{year}년_{quarter}분기리뷰",
        f"{year}년 Q{quarter} 리뷰",
        f"{year}년 {quarter}분기 리뷰",
        # 실사용 파일명 (드라이브 실측 2026-07-09: 2026년_2분기_분기리뷰.md)
        f"{year}년_{quarter}분기_분기리뷰",
    ]
    # 탐색 폴더: root 직속 → 연도 폴더(YYYY/ — 실사용 위치) → 월 폴더 순회
    # (v2026.07.09 수정: 독스트링의 '월 폴더 후보'가 코드에 미구현이던 것 —
    #  분기말 월 폴더에 넣은 분기 리뷰를 못 찾던 결함 + 연도 폴더 배치 지원)
    folders = [MARKET_REVIEW_ROOT,
               os.path.join(MARKET_REVIEW_ROOT, str(year))]
    folders += [p for m in range(12, 0, -1)
                if (p := _month_folder(year, m))]
    paths = {path for folder in folders for base in bases
             for path in _candidate_files(folder, base)}
    return sorted(paths, key=lambda p: (os.path.getmtime(p), p), reverse=True)


def find_quarterly_review(year: int, quarter: int) -> Optional[dict]:
    """최신 수정본 하나만 읽는다. 읽기 실패 시 오래된 사본으로 대체하지 않는다."""
    files = _quarterly_review_candidates(year, quarter)
    if files:
        path = files[0]
        content = _read_any(path)
        if content is not None:
            meta = _file_meta(path)
            return {"year": year, "quarter": quarter, "path": path,
                    "content": content, "ext": meta.get("ext"), "size": meta.get("size")}
    return None


def clip_text_preserve_tail(text: str, cap: int,
                             head_ratio: float = 0.6) -> str:
    """안전 상한 절단 — 초과 시 머리+꼬리 보존 (v2026.07.12).

    기존 head-only 절단(text[:cap])은 문서 말미를 통째로 버렸는데,
    실측 리뷰 구조(코요리 포함)는 결론·사령관 보고·시스템 업데이트가
    전부 후반부에 온다 → 초과분은 '중간'을 생략하고 앞 60% + 뒤 40%를
    보존, 생략 사실을 마커로 AI 에게 고지한다. cap 이하는 무손실 통과.
    """
    if len(text) <= cap:
        return text
    head = int(cap * head_ratio)
    tail = cap - head
    omitted = len(text) - cap
    return (text[:head]
            + f"\n\n[... 중간 {omitted:,}자 생략 (안전 상한 {cap:,}자 초과 — "
              f"앞 {head:,}자 + 결론부 뒤 {tail:,}자 보존) ...]\n\n"
            + text[-tail:])


# ──────────────────────────────────────────────────────────────────────
# 리스트 조회 (UI 셀렉터/타임라인용)
# ──────────────────────────────────────────────────────────────────────

def list_available_dailies(year: int, month: int) -> list[date]:
    """해당 월 일별 리뷰 작성된 날짜 리스트 (date 객체 오름차순)."""
    month_folder = _month_folder(year, month)
    if not month_folder:
        return []

    # v2026.07.12: 구분자 공백/언더스코어 모두 허용 (7월부터 '_' 명명 실측)
    pattern = re.compile(rf"{year}년[\s_]*{month}월[\s_]*(\d{{1,2}})일")
    found_days: set[int] = set()
    for root, _, files in os.walk(month_folder):
        for f in files:
            if f.startswith("~$"):
                continue
            ext = os.path.splitext(f)[1].lower()
            if ext not in (".txt", ".docx", ".md"):
                continue
            m = pattern.search(os.path.splitext(f)[0])
            if m:
                try:
                    day = int(m.group(1))
                    if 1 <= day <= 31:
                        found_days.add(day)
                except ValueError:
                    pass

    out = []
    for day in sorted(found_days):
        try:
            out.append(date(year, month, day))
        except ValueError:
            pass
    return out


def list_available_weeklies(year: int, month: int) -> list[int]:
    """해당 월 주간 리뷰 작성된 주차 리스트 (1~6)."""
    month_folder = _month_folder(year, month)
    if not month_folder:
        return []
    # v2026.07.12: 구분자 공백/언더스코어 모두 허용 (2026년_7월_2주차.md 실측 —
    # 파일 매칭(_candidate_files)은 이미 무구분자 정규화라 목록 정규식만 병목)
    pattern = re.compile(rf"{year}년[\s_]*{month}월[\s_]*(\d)주차")
    found = set()
    for f in os.listdir(month_folder):
        if f.startswith("~$") or "방송" in f:
            continue
        ext = os.path.splitext(f)[1].lower()
        if ext not in (".txt", ".docx", ".md"):
            continue
        m = pattern.search(os.path.splitext(f)[0])
        if m:
            try:
                w = int(m.group(1))
                if 1 <= w <= 6:
                    found.add(w)
            except ValueError:
                pass
    return sorted(found)


def list_available_monthlies(year: int) -> list[int]:
    """해당 연도 월간 리뷰 작성된 월 리스트 (1~12)."""
    if not MARKET_REVIEW_ROOT:
        return []
    found = set()
    for m in range(1, 13):
        if _monthly_review_candidates(year, m):
            found.add(m)
    return sorted(found)


def list_available_years() -> list[int]:
    """월 폴더가 존재하는 연도 리스트 (오름차순) — 두 배치 지원.

    ① 루트 직속 YYYY.MM (구) ② 연도 폴더 YYYY/ 내부에 YYYY.MM (신).
    """
    if not MARKET_REVIEW_ROOT:
        return []
    pat_month = re.compile(r"^(\d{4})\.\d{2}$")
    pat_year = re.compile(r"^(\d{4})$")
    years = set()
    try:
        for d in os.listdir(MARKET_REVIEW_ROOT):
            full = os.path.join(MARKET_REVIEW_ROOT, d)
            if not os.path.isdir(full):
                match = re.match(r"^(\d{4})년", d)
                if match and "방송" not in d and os.path.splitext(d)[1].lower() in (".txt", ".md", ".docx"):
                    years.add(int(match.group(1)))
                continue
            m = pat_month.match(d)
            if m:
                years.add(int(m.group(1)))
                continue
            y = pat_year.match(d)
            if y:
                # 연도 폴더 — 내부에 YYYY.MM 월 폴더가 실존할 때만 인정 (오탐 방지)
                try:
                    if any(pat_month.match(s)
                           and os.path.isdir(os.path.join(full, s))
                           for s in os.listdir(full)) or any(
                               _quarterly_review_candidates(int(y.group(1)), q)
                               for q in (1, 2, 3, 4)):
                        years.add(int(y.group(1)))
                except Exception:
                    pass
    except Exception:
        pass
    return sorted(years)


# ──────────────────────────────────────────────────────────────────────
# v2026.05.22 Phase 12-C 보강 — 최근 N개 리뷰 시계열 헬퍼
# AI 참모 (09_ask.py) 컨텍스트 세분화용
# ──────────────────────────────────────────────────────────────────────

def list_recent_weeklies(n: int = 4) -> list[tuple[int, int, int]]:
    """
    최근 N개 주간 리뷰 — (year, month, kor_week) 리스트.
    최신부터 역순 (가장 최근이 [0]).

    Args:
        n : 가져올 최대 주차 개수

    Returns:
        [(year, month, kor_week), ...] — 최신부터 역순
    """
    if not MARKET_REVIEW_ROOT:
        return []
    out: list[tuple[int, int, int]] = []
    years = sorted(list_available_years(), reverse=True)
    for y in years:
        # 각 연도의 월별 리뷰를 12월→1월 역순으로
        for m in range(12, 0, -1):
            weeks = list_available_weeklies(y, m)
            # 같은 월 내에서도 큰 주차부터 (최신 우선)
            for w in sorted(weeks, reverse=True):
                out.append((y, m, w))
                if len(out) >= n:
                    return out
    return out


def list_recent_monthlies(n: int = 3) -> list[tuple[int, int]]:
    """최근 N개 월간 리뷰 — (year, month) 리스트, 최신부터 역순."""
    if not MARKET_REVIEW_ROOT:
        return []
    out: list[tuple[int, int]] = []
    years = sorted(list_available_years(), reverse=True)
    for y in years:
        months = sorted(list_available_monthlies(y), reverse=True)
        for m in months:
            out.append((y, m))
            if len(out) >= n:
                return out
    return out


def list_recent_quarterlies(n: int = 1) -> list[tuple[int, int]]:
    """
    최근 N개 분기 리뷰 — (year, quarter) 리스트, 최신부터 역순.
    find_quarterly_review() 가 root 직속 파일을 탐색하므로
    여기서는 단순 시도식 (year × quarter 매트릭스 탐색).
    """
    if not MARKET_REVIEW_ROOT:
        return []
    out: list[tuple[int, int]] = []
    years = sorted(list_available_years(), reverse=True)
    for y in years:
        for q in (4, 3, 2, 1):
            if _quarterly_review_candidates(y, q):
                out.append((y, q))
                if len(out) >= n:
                    return out
    return out


# ──────────────────────────────────────────────────────────────────────
# 단독 실행 — 스모크 테스트
# ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"ROOT: {MARKET_REVIEW_ROOT}")
    print(f"available: {is_available()}")
    print(f"years: {list_available_years()}")
    if is_available():
        print(f"\n2026-05 일별 리뷰: {list_available_dailies(2026, 5)}")
        print(f"2026-05 주간 리뷰: {list_available_weeklies(2026, 5)}")
        print(f"2026 월간 리뷰: {list_available_monthlies(2026)}")

        d = date(2026, 5, 8)
        rv = find_daily_review(d)
        if rv:
            print(f"\n[일별] {rv['path']}")
            print(f"  size={rv['size']} ext={rv['ext']}")
            print(f"  preview: {rv['content'][:200]}")

        rv_m = find_monthly_review(2026, 4)
        if rv_m:
            print(f"\n[월간 2026-04] {rv_m['path']}")
            print(f"  size={rv_m['size']} ext={rv_m['ext']}")
            print(f"  preview: {rv_m['content'][:300]}")
