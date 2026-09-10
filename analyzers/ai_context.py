# ══════════════════════════════════════════════════════════════════════
# analyzers/ai_context.py — H: AI/UI 숫자 경계 공통화 (순수 함수 — 단위 테스트 가능)
#
# None/NaN/inf 를 f-string 에 직접 넣어 크래시하던 것을 차단하고, yfinance 마지막
# 종가 로딩(dropna+price_asof)을 한 곳으로 통일한다.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math

# N1: finite_or_none 은 중립 leaf 모듈 numeric_utils 로 이전.
# 기존 `from analyzers.ai_context import finite_or_none` 경로 보존을 위해 재-export.
from numeric_utils import finite_or_none  # noqa: F401


def fmt_number(v, spec: str = "", suffix: str = "", default: str = "N/A") -> str:
    """None/NaN/inf 안전 포맷. 유한 숫자만 format(spec)+suffix, 아니면 default.

    예: fmt_number(3.14159, ".1f", "%") -> "3.1%" / fmt_number(None, ".1f", "%") -> "N/A"
    """
    f = finite_or_none(v)
    if f is None:
        return default
    try:
        return format(f, spec) + suffix
    except (ValueError, TypeError):
        return f"{f}{suffix}"


def format_trade_records(records: list[dict]) -> str:
    """Render exactly the selected rows; text and display counts have one authority."""
    if not records:
        return "[매매 기록] 체결 이력 없음 (trades 비어 있음)"
    parts = [
        f"=== 최근 매매 기록 (실체결 최신 {len(records)}건, 최신순) ===",
        "(현금 원장·자동 동기화 제외 / [배당]=분배금 입금 / 수량·단가는 체결 기준)",
    ]
    for row in records:
        line = (
            f"- {row.get('날짜', '?')} | {row.get('티커', '?')} | "
            f"{row.get('방향', '?')} | {row.get('수량', '?')} @ {row.get('단가', '?')}"
        )
        if row.get("메모"):
            line += f" | {row['메모']}"
        parts.append(line)
    return "\n".join(parts)


def build_trades_context(n_trades: int = 30) -> tuple[str, list[dict]]:
    """최근 매매 기록 AI 컨텍스트 (v2026.07.12 — 09_ask '매매' 주입).

    자산 실체결 최신 N건 — 현금 원장(CASH 티커)·자동현금동기화(AUTO_CASH leg)
    제외, 배당(DIVIDEND leg)은 [배당] 표기로 포함 (매매 판단 맥락에 유의미).
    반환: (컨텍스트 텍스트, 표시용 레코드 목록) — 레코드는 UI 가시화 표에 사용.
    """
    try:
        from database import get_connection, kst_today
        con = get_connection()
        try:
            rows = con.execute(
                """SELECT date, ticker, action, quantity, price,
                          COALESCE(leg_type, ''), COALESCE(memo, '')
                   FROM trades
                   WHERE ticker != 'CASH'
                     AND date<=?
                     AND COALESCE(leg_type, '') != 'AUTO_CASH'
                   ORDER BY date DESC, id DESC LIMIT ?""",
                (kst_today().isoformat(), int(n_trades))).fetchall()
        finally:
            con.close()
    except Exception as e:
        return f"[매매 기록 로드 실패: {e}]", []
    if not rows:
        return "[매매 기록] 체결 이력 없음 (trades 비어 있음)", []

    records: list[dict] = []
    for d, t, a, q, p, leg, memo in rows:
        tag = " [배당]" if leg == "DIVIDEND" else ""
        q_s = fmt_number(q, "g", default="?")
        p_s = ("$" + fmt_number(p, ",.2f", default="?")) \
            if finite_or_none(p) is not None else "?"
        records.append({"날짜": str(d)[:10], "티커": t, "방향": a + tag,
                        "수량": q_s, "단가": p_s, "메모": (memo or "")[:40]})
    return format_trade_records(records), records


def apply_context_budget(blocks: list[dict], fixed_chars: int,
                          budget_chars: int) -> tuple[list[dict], list[dict]]:
    """AI 컨텍스트 예산 집행 (v2026.07.16 — 09_ask 입력 한도 방어).

    총량(fixed + 블록 합)이 예산을 넘으면 drop_rank **오름차순**(낮을수록
    먼저 제외)으로 블록을 제거해 예산 이하로 맞춘다. kept 는 원래 순서 유지.

    blocks: [{"drop_rank": tuple, "text": str, ...}]
      drop_rank 규약(09_ask 일지): (종류 우선순위, -최신순 인덱스) —
      일별(0)→주간(1)→월간(2)→분기(3) 순으로, 각 종류 안에서 오래된 것 먼저.
    반환: (kept, dropped)
    """
    total = fixed_chars + sum(len(b.get("text") or "") for b in blocks)
    if total <= budget_chars or not blocks:
        return list(blocks), []
    overflow = total - budget_chars
    order = sorted(range(len(blocks)),
                   key=lambda i: blocks[i].get("drop_rank", (0, 0)))
    dropped_idx: set[int] = set()
    dropped: list[dict] = []          # 제외 순서(오래된 순) 그대로 — 고지용
    freed = 0
    for i in order:
        if freed >= overflow:
            break
        dropped_idx.add(i)
        dropped.append(blocks[i])
        freed += len(blocks[i].get("text") or "")
    kept = [b for i, b in enumerate(blocks) if i not in dropped_idx]
    return kept, dropped


def format_etf_perf(ticker: str, row: dict | None) -> str:
    """ETF 수익률 1줄 컨텍스트 — 값이 None/NaN 이어도 예외 없이 생성(N/A)."""
    row = row or {}
    return (f"- {ticker}: 1M {fmt_number(row.get('ret_1m'), '.1f', '%')} / "
            f"MDD {fmt_number(row.get('mdd_52w'), '.1f', '%')}")


def safe_last_close(ticker: str, period: str = "5d"):
    """yfinance 마지막 **유효** 종가 + 실제 종가일. dropna+nan 가드.

    Returns (price, asof) — 실패 시 (None, None). 04/05/portfolio_state 공용 로더.
    """
    try:
        import yfinance as yf
        hist = yf.Ticker(ticker).history(period=period)
        if not hist.empty:
            closes = hist["Close"].dropna()
            if not closes.empty:
                v = float(closes.iloc[-1])
                if math.isfinite(v) and v > 0:      # S2: 0·음수 차단
                    return v, closes.index[-1].strftime("%Y-%m-%d")
    except Exception:
        pass
    return None, None
