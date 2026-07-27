# ══════════════════════════════════════════════════════════════════════
# tests/test_threshold_table.py — P25-Q5 임계표 자동 생성
#
# 핵심 가드: config 에 룰 상수(*_THRESHOLDS/*_RULES/*_SIGNAL 류 dict)를
# 신설하고 REGISTRY 등록을 잊으면 여기서 적발 — "문서-코드 수동 정합"
# 재발 방지 장치의 자기 검증.
# ══════════════════════════════════════════════════════════════════════

import os
import config
import health_check as hc
from gen_threshold_table import REGISTRY, SCALARS, build_markdown


def test_build_deterministic():
    """같은 config → 같은 출력 (타임스탬프 없음)."""
    assert build_markdown() == build_markdown()


def test_registry_covers_rule_dicts():
    """config 의 룰 성격 dict 상수가 전부 REGISTRY 에 있는지 (누락 가드)."""
    registered = {name for _, name, _ in REGISTRY}
    suffixes = ("_THRESHOLDS", "_RULES", "_RULE", "_SIGNAL", "_SIGNALS",
                "_LEVELS", "_FILTER", "_BRAKE")
    missing = [
        name for name, val in vars(config).items()
        if name.isupper() and isinstance(val, dict)
        and name.endswith(suffixes) and name not in registered
    ]
    assert not missing, (
        f"REGISTRY 미등록 룰 상수: {missing} — gen_threshold_table.py 에 추가 필요")


def test_registry_names_exist_in_config():
    """레지스트리의 죽은 참조 방지 (config 에서 상수 제거 시 적발)."""
    dead = [name for _, name, _ in REGISTRY
            if not isinstance(getattr(config, name, None), dict)]
    dead += [n for n in SCALARS if not hasattr(config, n)]
    assert not dead, f"config 에 없는 레지스트리 항목: {dead}"


def test_markdown_reflects_config_values():
    """배선 검증: 생성물에 실제 config 값 포함 (VIX caution / SKEW 트리거)."""
    md = build_markdown()
    assert f"| caution | {config.VIX_WEATHER['caution']} |" in md
    assert "VIX_WEATHER" in md and "SKEW_BRAKE" in md
    assert "직접 수정 금지" in md            # 헤더 경고


def test_markdown_special_tables():
    """v2026.07.12: 자산 밴드 + 거품 Z→QLD 상한 특수 표 (AI 참모 공백 적발분)."""
    md = build_markdown()
    # 자산 밴드 — QLD 평시 max 40% / 모래시계 15% / 생존선 5%
    assert "PORTFOLIO_TICKERS" in md
    assert "| QLD | 20% | 15% | 40% | 15% |" in md
    # 거품 Z 티어 — bubble_zscore SSOT 그대로
    assert "ZSCORE_TIERS_B" in md
    assert "| 0.65 | 주의 | 38% |" in md
    assert "| ∞ | 거품정점 | 30% |" in md
    assert "실효 상한 = min(" in md          # 사다리 규칙 명문


def test_flatten_nested():
    from gen_threshold_table import _flatten
    rows = dict(_flatten({"a": {"b": 1, "c": {"d": 2.5}}, "e": [1, 2]}))
    assert rows["a.b"] == "1"
    assert rows["a.c.d"] == "2.5"
    assert rows["e"] == "`[1, 2]`"


# ── health_check 내용 정합 ──────────────────────────────────────────

def _run_counts(fn, *args):
    before = dict(hc._counts)
    fn(*args)
    return {k: hc._counts[k] - before[k] for k in before}


def _fake_repo(tmp_path, doc_text: str | None):
    """config.py와 선택적 THRESHOLDS.md가 있는 가짜 repo."""
    (tmp_path / "docs").mkdir()
    cfg = tmp_path / "config.py"
    cfg.write_text("# fake", encoding="utf-8")
    if doc_text is not None:
        doc = tmp_path / "docs" / "THRESHOLDS.md"
        doc.write_text(doc_text, encoding="utf-8")
    return str(tmp_path)


def test_doc_fresh_ok(tmp_path):
    """문서 내용이 현재 생성 결과와 같으면 mtime과 무관하게 OK."""
    expected = "# generated"
    d = _run_counts(hc.check_thresholds_doc,
                    _fake_repo(tmp_path, expected), expected)
    assert d["WARN"] == 0 and d["OK"] == 1


def test_doc_stale_warn(tmp_path):
    """문서 내용이 현재 생성 결과와 다르면 WARN."""
    d = _run_counts(hc.check_thresholds_doc,
                    _fake_repo(tmp_path, "# stale"), "# generated")
    assert d["WARN"] == 1


def test_doc_missing_warn(tmp_path):
    d = _run_counts(hc.check_thresholds_doc,
                    _fake_repo(tmp_path, None), "# generated")
    assert d["WARN"] == 1


def test_committed_threshold_doc_matches_current_config():
    """실제 저장소 생성물이 현재 config 정본과 정확히 일치해야 한다."""
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = _run_counts(hc.check_thresholds_doc, repo)
    assert d["WARN"] == 0 and d["OK"] == 1


# ── v2026.07.12: AI 컨텍스트용 방법론 다이제스트 (09_ask '방법론' 주입) ──

def test_methodology_digest_exists_with_anchors():
    """다이제스트 실존 + 핵심 앵커 — 09_ask 가 임계표와 함께 주입하는 파일."""
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(repo, "docs", "METHODOLOGY_DIGEST.md")
    assert os.path.exists(path), "docs/METHODOLOGY_DIGEST.md 없음"
    with open(path, encoding="utf-8") as f:
        txt = f.read()
    assert 2_000 < len(txt) < 12_000          # 주입 상한(12K) 내 실질 분량
    for anchor in ("절대 헌법", "딥바이", "컷로스", "SGOV 통합 풀",
                   "THRESHOLDS.md", "매도는 즉시, 매수는 확인 후",
                   "관점 차이", "실효 상한"):   # 일지 위계 + QLD 사다리
        assert anchor in txt, f"다이제스트 핵심 앵커 누락: {anchor}"
